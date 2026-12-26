"""File operations on ``fotos/``: rename photos, move them between groups, manage groups.

A photo is known by its file name everywhere (caption, ``image(sala)``, ``${sala}``), and a group by
its folder (``image_group(local, 2)``), so renaming also updates the captions and texts of every
``.lau`` file that shares the folder. References written in the ``template.docx`` are not touched.
Everything is validated first; a failure in the middle puts the files back.

The photos are inside the ``.lau`` file, unless there is a ``fotos/`` folder in use next to it
(``import_photos``, ``export_photos``). When they are inside, the paths
given and returned here are those of its working copy, and every change is saved to the file.
"""

import re
import shutil
import uuid
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from contextlib import suppress
from pathlib import Path

from . import db
from .core import IMAGE_GROUP_RE, IMAGE_RE
from .errors import LaudoError
from .images import fotos_dir, is_image, list_images
from .lau_file import (
    CAPTIONS_ENTRY,
    PHOTOS_MARKER,
    LauFile,
    dump_captions,
    file_crc,
    is_ambiguous,
    project_dir,
    projects_in,
    sync_to_disk,
    write_lock,
)

_REFERENCE_RE = re.compile(r"\$\{(?:([^{}|\n]*)\|)?([^{}|\n]*)\}")
# File systems forbid some; the others would end the name in image(...), image_group(...) and ${...}.
_FORBIDDEN = '/\\:*?"<>|,(){}'

type _Changes = dict[str, str | bytes | None]


# ---------------------------------------------------------------- names
def photo_name_error(name: str) -> str | None:
    """Why a photo (or folder of ``fotos/``) cannot be called ``name``, or None."""
    if not name.strip():
        return "O nome não pode ficar vazio."
    if name != name.strip() or name.startswith(".") or name.endswith("."):
        return f"Nome inválido: {name!r} (não pode começar ou terminar com espaço ou ponto)."
    bad = sorted({c for c in name if c in _FORBIDDEN or not c.isprintable()})
    if bad:
        return f"Nome inválido: {name!r} (não use {' '.join(bad)})."
    return None


def group_name_error(group: str) -> str | None:
    """Same for a group; ``a/b`` is a group inside another."""
    return next((e for e in map(photo_name_error, group.split("/")) if e), None)


def group_of(path: Path, project: Path) -> str:
    parent = path.relative_to(fotos_dir(project)).parent
    return "" if parent == Path(".") else parent.as_posix()


def list_groups(project: Path) -> list[str]:
    """Every subfolder of ``fotos/``, including the empty ones."""
    fotos = fotos_dir(project)
    folders = (p.relative_to(fotos) for p in fotos.rglob("*") if p.is_dir())
    return sorted(p.as_posix() for p in folders if not any(part.startswith(".") for part in p.parts))


def rename_errors(project: Path, names: Mapping[Path, str]) -> dict[Path, str]:
    """Problems of renaming each photo to its new name."""
    others = {p.stem.casefold() for p in list_images(project) if p not in names}
    wanted = Counter(name.casefold() for name in names.values())
    errors: dict[Path, str] = {}
    for path, name in names.items():
        if name == path.stem:
            continue
        error = photo_name_error(name)
        if error is None and wanted[name.casefold()] > 1:
            error = f"Nome repetido: {name!r}."
        if error is None and name.casefold() in others:
            error = f"Já existe outra foto com o nome {name!r}."
        if error:
            errors[path] = error
    return errors


# ---------------------------------------------------------------- texts and captions
def _replace_group(pattern: re.Pattern[str], text: str, names: Callable[[str], str]) -> str:
    """Apply ``names`` to the first group of each match."""
    def sub(m: re.Match[str]) -> str:
        start, end = (i - m.start() for i in m.span(1))
        return m.group(0)[:start] + names(m.group(1)) + m.group(0)[end:]

    return pattern.sub(sub, text)


def _rename_in_text(text: str, names: Mapping[str, str], labels: Mapping[str, str]) -> str:
    text = _replace_group(IMAGE_RE, text, lambda name: names.get(name, name))

    def reference(m: re.Match[str]) -> str:
        label, name = m.group(1), m.group(2)
        # ${Tabela|sala} is a table that happens to have the name of a photo
        if name not in names or (label is not None and label != labels[name]):
            return m.group(0)
        return f"${{{label}|{names[name]}}}" if label is not None else f"${{{names[name]}}}"

    return _REFERENCE_RE.sub(reference, text)


def _inside(project: Path) -> LauFile | None:
    """The ``.lau`` file, when it holds the photos."""
    if is_ambiguous(project):
        return None
    store = LauFile(project)
    return store if store.has_photos_inside() else None


def _ensure_file(project: Path) -> None:
    """Create the ``.lau`` file that will hold the photos, unless the project uses a ``fotos/`` folder."""
    if is_ambiguous(project):
        return
    store = LauFile(project)
    if not store.is_packed and not store.outside_photos_dir.is_dir():
        store.update({})


def _projects(project: Path) -> list[LauFile]:
    """The laudos that use the photos of ``project``."""
    inside = _inside(project)
    if inside is not None:
        return [inside]
    stores = [LauFile(p) for p in projects_in(project_dir(project))]
    return [s for s in stores if not s.has_photos_inside()] or [LauFile(project)]


def _text_changes(store: LauFile, edit: Callable[[str], str]) -> _Changes:
    changes: _Changes = {}
    for name, text in store.read_texts().items():
        edited = edit(text)
        if edited != text:
            changes[name] = edited
    return changes


def _rename_changes(store: LauFile, names: Mapping[str, str], still_used: set[str]) -> _Changes:
    """What renaming the photos changes in ``store``. ``still_used``: names that another photo
    (same name, other folder) keeps, with its caption and references."""
    infos = db.get_pic_infos(store.path)
    result = {name: info for name, info in infos.items() if name not in names or name in still_used}
    for old, new in names.items():
        result.pop(new, None)  # caption of a photo that no longer exists
        if old in infos:
            result[new] = infos[old]
    labels = {old: infos.get(old, db.PicInfo()).label or db.DEFAULT_LABEL for old in names}
    moved = {old: new for old, new in names.items() if old not in still_used}
    changes = _text_changes(store, lambda text: _rename_in_text(text, moved, labels))
    if result != infos:
        changes[CAPTIONS_ENTRY] = dump_captions(
            {name: {"caption": i.caption, "label": i.label} for name, i in result.items()}
        )
    return changes


# ---------------------------------------------------------------- files
def _rename_files(moves: Mapping[Path, Path]) -> None:
    """Rename all or nothing, through temporary names (``a`` ↔ ``b``, ``sala`` → ``Sala``)."""
    done: list[tuple[Path, Path]] = []

    def rename(src: Path, dest: Path) -> None:
        src.rename(dest)
        done.append((src, dest))

    temporary = {src: src.with_name(f".{uuid.uuid4().hex}{src.suffix}") for src in moves}
    try:
        for src, tmp in temporary.items():
            rename(src, tmp)
        for src, dest in moves.items():
            if dest.exists():  # rename() would replace it on Linux
                raise FileExistsError(f"Já existe {dest.name}")
            rename(temporary[src], dest)
    except OSError as e:
        for src, dest in reversed(done):
            dest.rename(src)
        raise LaudoError(f"Não foi possível renomear ou mover as fotos; nada foi alterado: {e}") from e


def _apply(moves: Mapping[Path, Path], changes: list[tuple[LauFile, _Changes]]) -> None:
    """Rename the files and update the ``.lau`` files; undo what was done if something fails."""
    _rename_files(moves)
    written: list[tuple[LauFile, _Changes]] = []
    try:
        for store, change in changes:
            if store.has_photos_inside():
                store.save_photos(change)  # the only one: nothing else to undo
                continue
            if not change:
                continue
            before: _Changes = {n: store.read_text(n) for n in change if n != CAPTIONS_ENTRY}
            if CAPTIONS_ENTRY in change:
                before[CAPTIONS_ENTRY] = store.read_internal(CAPTIONS_ENTRY)
            store.update(change)
            written.append((store, before))
    except (LaudoError, OSError) as e:
        for store, before in written:
            store.update(before)
        _rename_files({dest: src for src, dest in moves.items()})
        raise LaudoError(f"Não foi possível atualizar o laudo; nada foi alterado: {e}") from e


# ---------------------------------------------------------------- operations
def rename_photos(project: Path, names: Mapping[Path, str]) -> dict[Path, str]:
    """Rename photos (``{file: new name, without extension}``), with their captions and references.
    Returns the arguments of the opposite operation."""
    errors = rename_errors(project, names)
    if errors:
        raise LaudoError("\n".join(dict.fromkeys(errors.values())))
    moves = {path: path.with_name(name + path.suffix) for path, name in names.items() if name != path.stem}
    if not moves:
        return {}
    still_used = {p.stem for p in list_images(project) if p not in moves}
    by_name = {path.stem: dest.stem for path, dest in moves.items()}
    with write_lock:
        changes = [(store, _rename_changes(store, by_name, still_used)) for store in _projects(project)]
        _apply(moves, changes)
    return {dest: path.stem for path, dest in moves.items()}


def move_photos(project: Path, groups: Mapping[Path, str]) -> dict[Path, str]:
    """Move photos to groups (``{file: group}``, ``""`` for ``fotos/`` itself), which are created if
    needed. Returns the arguments of the opposite operation."""
    fotos = fotos_dir(project)
    moves: dict[Path, Path] = {}
    taken = {p for p in list_images(project) if p not in groups}
    for path, group in groups.items():
        error = group_name_error(group) if group else None
        if error:
            raise LaudoError(error)
        dest = fotos / group / path.name
        if dest in taken or (dest != path and dest.exists()):
            raise LaudoError(f"Já existe {path.name} em {group or 'fotos/'}. Renomeie uma das fotos antes.")
        taken.add(dest)
        if dest != path:
            moves[path] = dest
    for dest in moves.values():
        dest.parent.mkdir(parents=True, exist_ok=True)
    before = {dest: group_of(path, project) for path, dest in moves.items()}
    with write_lock:
        _apply(moves, [(store, {}) for store in _projects(project)])
    return before


def create_group(project: Path, group: str) -> None:
    error = group_name_error(group)
    if error:
        raise LaudoError(error)
    _ensure_file(project)
    path = fotos_dir(project) / group
    if path.exists():
        raise LaudoError(f"Já existe o grupo {group!r}.")
    path.mkdir(parents=True)
    _save(project)


def rename_group(project: Path, old: str, new: str) -> None:
    """Rename a group, with the groups inside it, updating ``image_group(...)`` in the texts."""
    error = group_name_error(new)
    if error:
        raise LaudoError(error)
    fotos = fotos_dir(project)
    src, dest = fotos / old, fotos / new
    if not old or not src.is_dir():
        raise LaudoError(f"Grupo não encontrado: {old!r}.")
    if new == old:
        return
    if new.startswith(f"{old}/"):
        raise LaudoError("Um grupo não pode ir para dentro dele mesmo.")
    if dest.exists() and not dest.samefile(src):
        raise LaudoError(f"Já existe o grupo {new!r}. Para juntar os dois, mova as fotos.")

    def rename(group: str) -> str:
        inside = group == old or group.startswith(f"{old}/")
        return new + group[len(old):] if inside else group

    with write_lock:
        changes = [
            (store, _text_changes(store, lambda text: _replace_group(IMAGE_GROUP_RE, text, rename)))
            for store in _projects(project)
        ]
        dest.parent.mkdir(parents=True, exist_ok=True)
        _apply({src: dest}, changes)


def delete_group(project: Path, group: str) -> None:
    """Remove an empty group."""
    path = fotos_dir(project) / group
    if not group or not path.is_dir():
        raise LaudoError(f"Grupo não encontrado: {group!r}.")
    if any(path.iterdir()):
        raise LaudoError(f"O grupo {group!r} não está vazio. Mova as fotos dele para outro grupo antes.")
    path.rmdir()
    _save(project)


def _save(project: Path) -> None:
    store = _inside(project)
    if store is not None:
        store.save_photos()


def _free_name(name: str, taken: set[str]) -> str:
    """``name`` without the characters that a photo name cannot have, and not in ``taken``."""
    name = "".join("_" if c in _FORBIDDEN or not c.isprintable() else c for c in name).strip(" .") or "foto"
    result, n = name, 2
    while result.casefold() in taken:
        result, n = f"{name}_{n}", n + 1
    return result


def add_photos(project: Path, files: Iterable[Path], group: str = "") -> list[Path]:
    """Copy image files to a group. Invalid characters in their names become ``_``, and repeated
    names get a number (``sala_2``)."""
    files = list(files)
    error = group_name_error(group) if group else None
    bad = [f.name for f in files if not is_image(f)]
    if bad:
        error = f"Não são imagens aceitas pelo laudo: {', '.join(bad[:10])}."
    if error:
        raise LaudoError(error)
    with write_lock:
        _ensure_file(project)
        folder = fotos_dir(project) / group
        folder.mkdir(parents=True, exist_ok=True)
        taken = {p.stem.casefold() for p in list_images(project)}
        added: list[Path] = []
        try:
            for file in files:
                dest = folder / (_free_name(file.stem, taken) + file.suffix)
                taken.add(dest.stem.casefold())
                added.append(dest)
                shutil.copy2(file, dest)
            _save(project)
        except (LaudoError, OSError) as e:
            for dest in added:
                dest.unlink(missing_ok=True)
            raise LaudoError(f"Não foi possível adicionar as fotos: {e}") from e
        return added


def remove_photos(project: Path, paths: Iterable[Path], trash: Callable[[Path], bool]) -> None:
    """Remove photos. ``trash`` sends a file to the system trash, returning False when it cannot; the
    ones that could not be sent stay. Captions are kept, in case a photo is brought back."""
    store = _inside(project)
    failed: list[str] = []
    with write_lock:
        if store is None:
            failed = [p.name for p in paths if not trash(p)]
        else:
            folder = store.state_dir() / "excluidos"  # the trash refuses files of the temporary folder
            folder.mkdir(parents=True, exist_ok=True)
            for path in paths:
                copy = folder / path.name
                shutil.copy2(path, copy)
                if trash(copy):
                    path.unlink()
                else:
                    failed.append(path.name)
                copy.unlink(missing_ok=True)
            store.prune_workspace()
            store.save_photos()
    if failed:
        raise LaudoError(f"Não foi possível mover para a lixeira: {', '.join(failed)}.")


# ---------------------------------------------------------------- inside or outside the .lau file
def photos_inside(project: Path) -> bool:
    return _inside(project) is not None


def shares_folder(project: Path) -> list[str]:
    """Names of the other laudos that use the same ``fotos/`` folder."""
    this = LauFile(project)
    others = (LauFile(p) for p in projects_in(this.folder) if p != this.path)
    return [o.path.name for o in others if not o.has_photos_inside()]


def import_photos(project: Path) -> list[Path]:
    """Move the photos of the ``fotos/`` folder into the ``.lau`` file, which starts to use them.

    The originals are only deleted after being read back from the file. When other ``.lau`` files use
    the folder, it is theirs too and stays as it is. Returns originals that could not be deleted."""
    store = LauFile(project)
    if store.is_folder:
        raise LaudoError("Num laudo em pasta, as fotos ficam sempre na pasta fotos/.")
    with write_lock:
        fotos = store.outside_photos_dir
        if store.has_photos_inside() and store.read_internal(PHOTOS_MARKER) is None:
            store.save_photos()  # inside by default: from now on, even if a fotos/ folder appears
            return []
        images = [] if store.has_photos_inside() else list_images(store.path)
        entries: dict[str, Path | None] = {f"{g}/": None for g in list_groups(store.path)}
        entries |= {p.relative_to(fotos).as_posix(): p for p in images}
        keep = bool(shares_folder(project))
        store.store_photos(entries)
        if keep:
            return []
        failed: list[Path] = []
        for path in images:
            try:
                path.unlink()
            except OSError:  # e.g. open in another program, on Windows
                failed.append(path)
        _remove_empty_folders(fotos)
    return failed


def _remove_empty_folders(folder: Path) -> None:
    for path in [*sorted((p for p in folder.rglob("*") if p.is_dir()), reverse=True), folder]:
        with suppress(OSError):  # it has files that are not photos
            path.rmdir()


def _photo_files(folder: Path) -> dict[str, tuple[int, int]]:
    found = (p for p in folder.rglob("*") if is_image(p))
    return {p.relative_to(folder).as_posix(): (p.stat().st_size, file_crc(p)) for p in found}


def copy_verified(source: Path, dest: Path) -> None:
    """Copy a folder to ``dest``, and make sure that it reached the disk."""
    shutil.copytree(source, dest)
    if _photo_files(source) != _photo_files(dest):
        raise LaudoError(f"Falha ao conferir as fotos copiadas para {dest}.")
    for path in dest.rglob("*"):
        if path.is_file():
            sync_to_disk(path)


def export_photos(project: Path) -> Path | None:
    """Move the photos out of the ``.lau`` file, to the ``fotos/`` folder next to it, which the laudo
    starts to use. If there are other photos in that folder they are not mixed: it is renamed, and
    its new path is returned."""
    store = LauFile(project)
    with write_lock:
        if not store.has_photos_inside():
            raise LaudoError("As fotos deste laudo já estão na pasta fotos/.")
        source, dest = store.photos_dir(), store.outside_photos_dir
        there = _photo_files(dest)
        if there and there == _photo_files(source):
            store.drop_photos()
            return None
        old: Path | None = None
        staging = dest.with_name(f".fotos-{uuid.uuid4().hex[:8]}")
        try:
            copy_verified(source, staging)
            files = [p.relative_to(staging) for p in staging.rglob("*") if p.is_file()]
            if there or any((dest / f).exists() for f in files):
                others = shares_folder(project)
                if others:
                    raise LaudoError(
                        f"A pasta fotos/ tem outras fotos, usadas por {', '.join(others)}. "
                        "Leve este .lau para outra pasta antes de tirar as fotos dele."
                    )
                free, n = dest.with_name("fotos-antigas"), 2
                while free.exists():
                    free, n = dest.with_name(f"fotos-antigas-{n}"), n + 1
                dest.rename(free)
                old = free
            if dest.exists():  # no photos there, only other files: they stay
                for folder in (p for p in staging.rglob("*") if p.is_dir()):
                    (dest / folder.relative_to(staging)).mkdir(parents=True, exist_ok=True)
                for file in files:
                    (staging / file).rename(dest / file)
            else:
                staging.rename(dest)
            store.drop_photos()
        except OSError as e:
            raise LaudoError(f"Não foi possível mover as fotos para {dest}; elas continuam no .lau: {e}") from e
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        return old
