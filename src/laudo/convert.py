"""Conversion between a ``.lau`` file and an unpacked folder (``lau_file.is_folder_project``).

``unpack`` and ``pack`` write a new laudo, check it against the original and never touch the original;
a failure leaves nothing behind. The caller then trashes the original, so that a laudo goes back and
forth between ``caso.lau`` (stored) and ``caso/`` (being edited), see ``other_format``. The ``.lau`` has the
whole folder, including what is not part of the laudo (documents for ``subdoc``, generated documents), except Python virtual environments.
"""

import shutil
import uuid
import zipfile
from collections.abc import Iterable
from pathlib import Path

from .lau_file import (
    CAPTIONS_ENTRY,
    CONFLICTS_PREFIX,
    CONTEXT_TXT,
    DATA_DIR,
    DOCUMENTS,
    HIDDEN_MARKER,
    LAU_SUFFIX,
    PACKED_MARKER,
    PHOTOS_MARKER,
    PHOTOS_PREFIX,
    VARIABLES_JSON,
    LauFile,
    ProjectFileError,
    disk_name,
    dump_captions,
    entry_from_disk,
    entry_names,
    find_lau_files,
    is_context_name,
    is_folder_project,
    is_lau,
    is_open_elsewhere,
    is_script_name,
    is_visible_layout,
    make_hidden,
    sync_to_disk,
    upgrade_variables,
    walk,
    write_lock,
)
from .ai import end_session
from .errors import LaudoError
from .photos import copy_verified

_OWN_FOLDERS = ("fotos", DATA_DIR)
_RESERVED = ("fotos", "laudo", "pasta")  # names in the archive that something in .laudo/ cannot have


def other_format(project: Path) -> Path:
    """Where the laudo goes when converted: same place and name, ``caso.lau`` <-> ``caso/``."""
    return project.with_suffix("") if is_lau(project) else project.with_name(project.name + LAU_SUFFIX)


def _require_closed(store: LauFile) -> None:
    """A document open in Word would go on being saved to the original."""
    names = store.open_documents()
    if names:
        raise ProjectFileError(f"Feche no Word/LibreOffice antes de converter: {', '.join(names)}.")


def _require_not_open(paths: Iterable[Path]) -> None:
    names = [p.name for p in paths if is_open_elsewhere(p)]
    if names:
        raise ProjectFileError(f"Feche no Word/LibreOffice antes de converter: {', '.join(names)}.")


def _conflicts(dest: Path, entries: Iterable[str]) -> list[str]:
    """What is already in ``dest`` and would be replaced by the laudo, or become part of it."""
    own = {*DOCUMENTS, *_OWN_FOLDERS, "context", *(n.split("/")[0].casefold() for n in entries)}
    return sorted(p.name for p in dest.iterdir() if is_context_name(p.name) or p.name.casefold() in own)


def _move_into(source: Path, dest: Path) -> None:
    """Move what is in ``source`` to the existing folder ``dest``, all or nothing."""
    done: list[Path] = []
    try:
        # .laudo/ is what makes the folder a laudo: only when the rest is there
        for path in sorted(source.iterdir(), key=lambda p: p.name == DATA_DIR):
            path.rename(dest / path.name)
            done.append(path)
    except OSError:
        for path in done:
            (dest / path.name).rename(path)
        raise


def _restore_executables(lau: Path, folder: Path, hidden: bool) -> None:
    with zipfile.ZipFile(lau) as zf:
        for original, name in entry_names(zf.namelist()).items():
            path, bits = folder / _on_disk(name, hidden), (zf.getinfo(original).external_attr >> 16) & 0o111
            if bits and path.is_file():
                path.chmod(path.stat().st_mode | bits)


def _on_disk(name: str, hidden: bool) -> str:
    """Where the entry ``name`` goes in the folder. Archives without ``HIDDEN_MARKER`` do not tell what was
    visible: it is what laudo does not know."""
    known = is_context_name(name) or name in DOCUMENTS or is_script_name(name)
    return disk_name(name) if hidden or known or name.startswith("laudo/") else name


def _unpacked_entries(store: LauFile) -> dict[str, bytes]:
    """``{path in the folder: content}`` of everything the ``.lau`` file uses except the photos, including
    what is loose next to it."""
    entries = store._read_zip()
    hidden = entries.pop(HIDDEN_MARKER, None) is not None
    if CONTEXT_TXT in entries:
        LauFile._archive(entries, CONTEXT_TXT, entries[CONTEXT_TXT])
    entries = upgrade_variables(entries)
    for name, text in store.read_data().items():
        entries.setdefault(name, text.encode("utf-8"))
    for name in DOCUMENTS:
        loose = store.loose_document(name)
        if name not in entries and loose is not None:
            entries[name] = loose.read_bytes()
    entries.pop(PHOTOS_MARKER, None)
    entries.pop(PACKED_MARKER, None)
    entries.setdefault(CAPTIONS_ENTRY, dump_captions({}))
    entries.setdefault(VARIABLES_JSON, b"{}\n")
    if not store.has_photos_inside():  # photos in the file that a fotos/ folder replaced
        with zipfile.ZipFile(store.path) as zf:
            for name, info in store._photo_infos(zf).items():
                if not name.endswith("/"):
                    entries[CONFLICTS_PREFIX + name] = zf.read(info)
    result = {_on_disk(name, hidden): data for name, data in entries.items()}
    unsafe = [n for n in [*entries, *result] if not store.is_safe_name(n)]
    if unsafe:
        raise ProjectFileError(f"O arquivo .lau tem nomes inválidos: {', '.join(unsafe[:5])}.")
    return result


def unpack(project: Path, dest: Path) -> list[str]:
    """Write the ``.lau`` file ``project`` as the folder ``dest``, with a copy of its photos.
    The folder may exist, if nothing in it gets mixed with the laudo. For a ``.lau`` that is not a whole folder (earlier versions), returns the ``.docx``
    files next to it, which were not copied: the template may insert them with ``subdoc``."""
    store = LauFile(project)
    if store.is_folder:
        raise ProjectFileError("Este laudo já está em uma pasta.")
    if not store.is_packed:
        raise ProjectFileError(f"Arquivo não encontrado: {store.path}")
    if dest.exists() and not dest.is_dir():
        raise ProjectFileError(f"Já existe um arquivo {dest}.")
    if is_folder_project(dest) or is_visible_layout(dest):
        raise ProjectFileError(f"A pasta {dest} já tem outro laudo. Renomeie um dos dois antes.")
    with write_lock:
        _require_closed(store)
        # What earlier versions, which edited the .lau, may have left in .laudo/ next to it.
        store.absorb_old_state()
        store.close_documents()
        end_session(store.path)
        whole = any(store.read_internal(marker) is not None for marker in (PACKED_MARKER, HIDDEN_MARKER))
        hidden = store.read_internal(HIDDEN_MARKER) is not None
        entries = _unpacked_entries(store)
        conflicts = _conflicts(dest, entries) if dest.is_dir() else []
        if conflicts:
            raise ProjectFileError(
                f"A pasta {dest} já existe e tem arquivos que se misturariam com os do laudo: "
                f"{', '.join(conflicts[:10])}. Renomeie-a ou tire-os de lá antes."
            )
        staging = dest.with_name(f".{dest.name}-{uuid.uuid4().hex[:8]}")
        try:
            staging.mkdir(parents=True)
            for name, data in entries.items():
                path = staging / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                sync_to_disk(path)
            # At the end: names that differ only by case are the same file on some systems.
            changed = [n for n, data in entries.items() if (staging / n).read_bytes() != data]
            if changed:
                raise ProjectFileError(f"Falha ao conferir os arquivos copiados: {', '.join(changed[:5])}.")
            _restore_executables(store.path, staging, hidden)
            make_hidden(staging / DATA_DIR)
            fotos = store.photos_dir()
            if fotos.is_dir():
                copy_verified(fotos, staging / "fotos")
            if dest.is_dir():
                _move_into(staging, dest)
            else:
                staging.rename(dest)
        except (OSError, shutil.Error) as e:
            raise LaudoError(f"Não foi possível criar a pasta {dest}; o arquivo .lau não foi alterado: {e}") from e
        finally:
            shutil.rmtree(staging, ignore_errors=True)
    return [] if whole else sorted(
        p.name for p in store.folder.glob("*.docx")
        if p.name not in DOCUMENTS and not p.name.startswith((".", "~$"))
    )


def upgrade_folder(folder: Path) -> None:
    """Turn an older project (loose files, or in ``context/``, and ``.laudo/``) into an unpacked laudo, in the
    same folder. What changed format is kept in ``.laudo/interno/antigo/``."""
    store = LauFile(folder)
    with write_lock:
        if store.is_packed or not store.has_old_project():
            raise ProjectFileError(f"Não há um laudo de versão anterior em {folder}.")
        _require_not_open(path for name in DOCUMENTS if (path := store.loose_document(name)) is not None)
        store.pack_loose()  # checks the copy before deleting the originals
        entries = _unpacked_entries(store)
        try:
            for name in sorted(entries, key=lambda n: n == disk_name(CAPTIONS_ENTRY)):
                path = store.folder / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(entries[name])
                sync_to_disk(path)
        except OSError as e:
            raise LaudoError(f"Não foi possível converter {folder}: {e}\n\nO laudo está todo em {store.path}.") from e
        make_hidden(store.folder / DATA_DIR)
        store.path.unlink()


def hide_files(folder: Path) -> None:
    """Move the files of an unpacked laudo of when they were visible (``is_visible_layout``) to ``.laudo/``,
    all or nothing."""
    with write_lock:
        if not is_visible_layout(folder):
            raise ProjectFileError(f"Não há um laudo de versão anterior em {folder}.")
        _require_not_open(folder / name for name in DOCUMENTS)
        has_program = (folder / "preprocess.py").is_file()  # what that version ran; other .py files may be modules of it
        found = [
            p.name for p in sorted(folder.iterdir())
            if p.is_file() and (is_context_name(p.name) or p.name in DOCUMENTS or (has_program and is_script_name(p.name)))
        ]
        moves = [(folder / name, folder / disk_name(name)) for name in found]
        moves.append((folder / "laudo", folder / disk_name("laudo/")))  # last: what makes the folder a laudo
        taken = [dest.name for _source, dest in moves if dest.exists()]
        if taken:
            raise ProjectFileError(f"A pasta {folder / DATA_DIR} já tem: {', '.join(taken[:5])}. Tire-os de lá antes.")
        done: list[tuple[Path, Path]] = []
        try:
            (folder / DATA_DIR).mkdir(exist_ok=True)
            make_hidden(folder / DATA_DIR)
            for source, dest in moves:
                source.rename(dest)
                done.append((source, dest))
        except OSError as e:
            for source, dest in reversed(done):
                dest.rename(source)
            raise LaudoError(f"Não foi possível converter {folder}; nada foi alterado: {e}") from e


def _other_files(store: LauFile, entries: Iterable[str]) -> dict[str, Path | None]:
    """The photos and everything else in the folder that is not in ``entries``, except working files."""
    known = set(entries)
    found: dict[str, Path | None] = {}
    fotos = store.photos_dir()  # apart, since it may be a link to another place
    for root, prefix in ((fotos, PHOTOS_PREFIX), (store.folder, "")):
        for path in walk(root) if root.is_dir() else []:
            place = prefix + path.relative_to(root).as_posix()
            name = entry_from_disk(place)
            if name is None or name in known or name in found or (not prefix and place.split("/")[0] == "fotos"):
                continue
            if place.startswith(f"{DATA_DIR}/") and place.split("/")[1] in _RESERVED:
                raise ProjectFileError(f"O nome {place.split('/')[1]} é reservado. Renomeie-o na pasta {DATA_DIR} do laudo.")
            if path.name.startswith((".~lock.", "~$")):
                continue  # of documents open in Word or LibreOffice
            if path.is_dir():
                if path.is_symlink():
                    raise ProjectFileError(f"{place} é um atalho para outra pasta e não pode ser compactado. Tire-o de lá antes.")
                if prefix:
                    found[name + "/"] = None  # a group without photos
            elif path.is_file():
                found[name] = path
    return found


def pack(project: Path, dest: Path) -> None:
    """Write the folder ``project`` as the new file ``dest``, with everything in it but virtual environments."""
    store = LauFile(project)
    if not store.is_folder:
        raise ProjectFileError("Este laudo já está em um arquivo .lau.")
    if dest.suffix.lower() != LAU_SUFFIX:
        raise ProjectFileError(f"O arquivo precisa ter a extensão {LAU_SUFFIX}: {dest.name}")
    if dest.exists():
        raise ProjectFileError(f"Já existe {dest}. Renomeie um dos dois antes.")
    if dest.resolve().is_relative_to(store.folder.resolve()):
        raise ProjectFileError("Escolha um lugar fora da pasta do laudo para o arquivo .lau.")
    others = find_lau_files(store.folder)
    if others:
        raise ProjectFileError(
            f"A pasta tem outros laudos: {', '.join(p.name for p in others[:5])}. Leve-os para outro lugar antes."
        )
    with write_lock:
        _require_closed(store)
        entries = store._read_zip()
        try:
            files = _other_files(store, entries)
            if CONTEXT_TXT in entries:
                LauFile._archive(entries, CONTEXT_TXT, entries[CONTEXT_TXT])
            entries = upgrade_variables(entries)
            entries.setdefault(CAPTIONS_ENTRY, dump_captions({}))
            entries.setdefault(VARIABLES_JSON, b"{}\n")
            unsafe = [n for n in [*entries, *files] if not store.is_safe_name(n)]
            if unsafe:
                raise ProjectFileError(f"Renomeie antes estes arquivos, que têm nomes inválidos: {', '.join(unsafe[:5])}.")
            LauFile(dest).write_new(entries, files)
        except (OSError, zipfile.BadZipFile) as e:
            raise LaudoError(f"Não foi possível criar {dest}; a pasta do laudo não foi alterada: {e}") from e
