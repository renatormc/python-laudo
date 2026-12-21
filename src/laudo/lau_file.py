"""The ``.lau`` file: a plain zip with everything of a laudo; the photos are inside it or next to it.

Entries: the texts (``.md``), ``variaveis.json`` (variables), other ``.json`` data, ``template.docx``,
``tabelas.docx`` and, under ``laudo/``, the photo captions and the name of the shared model. A
folder may hold several ``.lau`` files.

The photos are in ``fotos/``: the folder next to the ``.lau`` file, or, when the user chooses so
(``PHOTOS_MARKER``), entries of the archive. ``photos_dir()`` hides the difference: for photos inside,
it is a temporary copy, kept up to date with the archive, and ``save_photos()`` writes it back.
Photos are streamed, never part of the entries in memory.

Functions across the package take a *project*: the path of a ``.lau`` file, or a folder with a
single one (``lau_path``). ``LauFile`` reads and writes the entries by name. Every write replaces
the whole archive atomically (temp file + rename), so readers never see a partial zip.

Word needs real files, so documents open for edition get a copy under ``state_dir()`` (``editable_document``).
``sync_documents`` carries what is saved there back into the ``.lau`` file, and refreshes the copy
when the archive changes. A document missing from the archive is still looked for loose.

Older projects are folders with loose files and no ``.lau``. They are still read; the first write
(or ``pack_loose``) creates ``<folder name>.lau`` with everything, and the originals are
deleted (those whose format changed are kept in ``laudo/antigo/``, in the file).
"""

import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import threading
import time
import zipfile
import zlib
from collections.abc import Callable, Iterable, Mapping
from contextlib import closing, suppress
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath

from .errors import LaudoError
from .tempfiles import temp_dir
from .variables import parse_context_txt, render_variables

LAU_SUFFIX = ".lau"
VARIABLES_JSON = "variaveis.json"
CONTEXT_TXT = "context.txt"  # older format of the variables, converted when read (upgrade_variables)
MD_SUFFIX = ".md"
JSON_SUFFIX = ".json"
TEMPLATE_DOCX = "template.docx"
TABLES_DOCX = "tabelas.docx"
DOCUMENTS = (TEMPLATE_DOCX, TABLES_DOCX)
CAPTIONS_ENTRY = "laudo/legendas.json"
MODEL_ENTRY = "laudo/modelo.txt"
PHOTOS_PREFIX = "fotos/"
PHOTOS_MARKER = "laudo/fotos-internas.txt"  # the photos of the laudo are the ones in the archive
_MARKER_TEXT = "As fotos deste laudo estão dentro deste arquivo, em fotos/.\n"
_INTERNAL = (CAPTIONS_ENTRY, MODEL_ENTRY)
_STATE_PREFIX = "laudo/"  # everything that is not a file of the user
CONFLICTS_PREFIX = "laudo/conflitos/"  # versions replaced when both sides of a sync changed
OLD_FILES_PREFIX = "laudo/antigo/"  # originals of what was converted from older formats
_WORKSPACE = Path(".laudo")
_OLD_MODEL_REF = Path(".laudo") / ".template"
_OLD_CAPTIONS = Path(".laudo") / "pics.sqlite"
_OLD_ZIP = "context.zip"  # short-lived predecessor of the .lau file

# Serializes read-modify-write cycles within this process.
write_lock = threading.RLock()


class ProjectFileError(LaudoError):
    """Invalid name, missing templates folder or similar problem with project files."""


# ---------------------------------------------------------------- project paths
def is_lau(path: Path) -> bool:
    return path.suffix.lower() == LAU_SUFFIX and not path.is_dir()


def project_dir(project: Path) -> Path:
    """The folder of a project (where ``fotos/`` is), given its ``.lau`` file or the folder itself."""
    return project.parent if is_lau(project) else project


def find_lau_files(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if is_lau(p) and not p.name.startswith("."))


def lau_path(project: Path) -> Path:
    """The ``.lau`` file of ``project``. For a folder: its only ``.lau`` file, or, when it has none,
    ``<folder name>.lau`` (which does not exist yet)."""
    if is_lau(project):
        return project
    found = find_lau_files(project)
    if len(found) > 1:
        raise ProjectFileError(
            f"Há mais de um arquivo .lau em {project}: {', '.join(p.name for p in found)}. Informe qual usar."
        )
    return found[0] if found else project / f"{project.resolve().name or 'laudo'}{LAU_SUFFIX}"


def existing_project(project: str | Path) -> Path:
    """``project`` as a Path; raises when the folder, or the folder of the ``.lau`` file, does not exist."""
    path = Path(project)
    if not project_dir(path).is_dir():
        raise LaudoError(f"Pasta não encontrada: {project_dir(path)}")
    return path


def context_folder(folder: Path) -> Path:
    """Where the loose files of an older project are (``context/`` when it exists)."""
    sub = folder / "context"
    return sub if sub.is_dir() else folder


def is_context_name(name: str) -> bool:
    """Whether ``name`` is a text, the variables or data (a top-level ``.md``, ``context.txt`` or ``.json``)."""
    if "/" in name or "\\" in name or name.startswith("."):
        return False
    return name == CONTEXT_TXT or name.lower().endswith((MD_SUFFIX, JSON_SUFFIX))


def is_text_name(name: str) -> bool:
    return is_context_name(name) and name.lower().endswith(MD_SUFFIX)


def display_name(name: str) -> str:
    """``name`` as shown to the user: the ``.md`` of the texts is an internal detail."""
    if name == VARIABLES_JSON:
        return "variáveis"
    return name[: -len(MD_SUFFIX)] if is_text_name(name) else name


def upgrade_variables(entries: Mapping[str, bytes]) -> dict[str, bytes]:
    """``entries`` with ``context.txt`` turned into ``variaveis.json`` (which wins when both exist)."""
    result = dict(entries)
    old = result.pop(CONTEXT_TXT, None)
    if old is not None and VARIABLES_JSON not in result:
        try:
            text = decode(old)
        except UnicodeDecodeError as e:
            raise ProjectFileError(f"{CONTEXT_TXT} não está em UTF-8. Salve-o novamente com essa codificação.") from e
        result[VARIABLES_JSON] = render_variables(parse_context_txt(text)).encode("utf-8")
    return result


def entry_names(names: Iterable[str]) -> dict[str, str]:
    """``{name in the archive: entry name}`` of the files of a ``.lau``.

    People also make the file by hand, zipping the project folder or its ``context/``: files inside
    ``context/``, or inside a single folder with everything, count as being at the root."""
    files = [n for n in names if not n.endswith("/")]

    def known(name: str) -> bool:
        return is_context_name(name) or name in DOCUMENTS

    result = {n: n for n in files}
    root = files[0].partition("/")[0] + "/" if files else ""
    if root != "context/" and all(n.startswith(root) for n in files):
        inner = {n: n.removeprefix(root) for n in files if n not in _INTERNAL}
        if any(known(n.removeprefix("context/")) for n in inner.values()):
            result |= inner
    taken = set(result.values())
    for original, name in result.items():
        short = name.removeprefix("context/")
        if short != name and known(short) and short not in taken:
            result[original] = short
    return result


def read_loose(folder: Path) -> dict[str, bytes]:
    """The texts, variables and data directly in ``folder``."""
    if not folder.is_dir():
        return {}
    return {p.name: p.read_bytes() for p in sorted(folder.iterdir()) if is_context_name(p.name) and p.is_file()}


def decode(data: bytes, *, errors: str = "strict") -> str:
    """UTF-8 text with ``\\n`` line ends (what ``Path.read_text`` would return)."""
    return data.decode("utf-8", errors=errors).replace("\r\n", "\n").replace("\r", "\n")


def digest(data: bytes | None) -> str | None:
    return None if data is None else hashlib.sha256(data).hexdigest()


def _is_open_elsewhere(path: Path) -> bool:
    """Whether Word or LibreOffice has ``path`` open (their lock files; Word drops up to 2 letters)."""
    locks = [f".~lock.{path.name}#", *(f"~${path.name[n:]}" for n in range(3))]
    return any((path.parent / lock).exists() for lock in locks)


def _old_captions(folder: Path) -> dict[str, dict[str, str]]:
    """Captions of ``.laudo/pics.sqlite``, where they were kept before the ``.lau`` file."""
    path = folder / _OLD_CAPTIONS
    if not path.is_file():
        return {}
    try:
        with closing(sqlite3.connect(str(path))) as conn:
            columns = {row[1] for row in conn.execute("PRAGMA table_info(pics)")}
            if not columns:
                return {}
            label = "label" if "label" in columns else "''"
            rows = conn.execute(f"SELECT filename, caption, {label} FROM pics").fetchall()
    except sqlite3.Error as e:
        raise ProjectFileError(f"Não foi possível ler as legendas em {path}: {e}") from e
    return {name: {"caption": caption, "label": lbl} for name, caption, lbl in rows}


def dump_captions(captions: Mapping[str, Mapping[str, str]]) -> bytes:
    return json.dumps(captions, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")


@dataclass
class DocumentSync:
    updated: list[str] = field(default_factory=list)  # edited copies taken into the .lau file
    conflicts: list[str] = field(default_factory=list)  # also changed in the .lau file meanwhile


@dataclass
class _PhotoCopy:
    """What is known about the photos of a ``.lau`` file in this process."""

    folder: Path  # working copy, only used when the photos are inside
    key: object = None  # state of the .lau file when it was last looked at
    inside: bool = False
    files: dict[str, tuple[int, int]] = field(default_factory=dict)  # copied entries: (CRC, size)


_photo_copies: dict[Path, _PhotoCopy] = {}


def file_crc(path: Path) -> int:
    crc = 0
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            crc = zlib.crc32(chunk, crc)
    return crc


def sync_to_disk(path: Path) -> None:
    """Make sure the content is on the disk, before deleting another copy of it."""
    with path.open("r+b") as f:
        os.fsync(f.fileno())


def _is_safe(name: str) -> bool:
    """Whether a photo entry can be extracted without leaving its folder."""
    parts = PurePosixPath(name).parts
    return ".." not in parts and not any(c in name for c in '\\:')


def _set_photo_time(path: Path, info: zipfile.ZipInfo) -> None:
    """Date of the entry. The CRC goes in the fraction of a second, so that caches keyed by date and
    size (``images``) never take one photo for another."""
    with suppress(ValueError, OSError, OverflowError):
        seconds = int(datetime(*info.date_time).timestamp())
        os.utime(path, ns=(seconds * 10**9 + info.CRC % 10**9,) * 2)


def _replace(src: Path, dest: Path) -> None:
    """``os.replace``, insisting a little: on Windows it fails while someone is reading ``dest``."""
    for _ in range(20):
        try:
            os.replace(src, dest)
            return
        except PermissionError:
            if os.name != "nt":
                raise
            time.sleep(0.05)
    os.replace(src, dest)


class LauFile:
    """The ``.lau`` file of ``project`` (the file itself, or a folder with a single one).

    ``shared_model=True`` is for the folders of shared models, which only keep texts, variables and
    data in the archive: their ``.docx`` files always stay loose.
    """

    def __init__(self, project: Path, *, shared_model: bool = False) -> None:
        self.path = lau_path(project)
        self.folder = self.path.parent
        self._shared_model = shared_model
        self._documents = () if shared_model else DOCUMENTS

    @property
    def is_packed(self) -> bool:
        """Whether the ``.lau`` file exists."""
        return self.path.is_file()

    def create(self) -> None:
        """Create an empty ``.lau`` file, that takes nothing from an older project in the same folder."""
        if self.path.exists():
            raise ProjectFileError(f"Já existe o arquivo {self.path}.")
        self._write_zip({VARIABLES_JSON: b"{}\n", CAPTIONS_ENTRY: dump_captions({}), MODEL_ENTRY: b""})

    # ------------------------------------------------------------ state next to the file
    def state_dir(self) -> Path:
        """Working files of this ``.lau``, which only exist while documents are open in Word or an AI
        session is running. The name is plain ASCII without spaces: it goes in command lines."""
        slug = re.sub(r"[^A-Za-z0-9]+", "-", self.path.stem).strip("-")[:30] or "laudo"
        return self.folder / _WORKSPACE / f"{slug}-{hashlib.sha256(self.path.name.encode()).hexdigest()[:6]}"

    @property
    def documents_dir(self) -> Path:
        return self.state_dir() / "documentos"

    def prune_workspace(self) -> None:
        """Remove the working folders that are empty."""
        state = self.state_dir()
        for path in (self.documents_dir, state / "excluidos", state, self.folder / _WORKSPACE):
            with suppress(OSError):
                path.rmdir()

    # ------------------------------------------------------------ older projects
    def _is_alone(self) -> bool:
        """Whether no other ``.lau`` file shares the folder (and so its loose files)."""
        return all(p.name == self.path.name for p in find_lau_files(self.folder))

    def loose_document(self, name: str) -> Path | None:
        """``name`` (``template.docx``/``tabelas.docx``) loose in the folder, if any."""
        candidates = [self.folder / name]
        if name == TABLES_DOCX:
            candidates.append(self.folder / "context" / name)
        return next((p for p in candidates if p.is_file()), None)

    def loose_files(self) -> dict[str, Path]:
        """Loose files that belong in the ``.lau``. Documents open in Word are left where they are:
        moving them would make the user save to a file laudo no longer reads."""
        source = context_folder(self.folder)
        paths = {name: source / name for name in read_loose(source)}
        for name in self._documents:
            document = self.loose_document(name)
            if document is not None and not _is_open_elsewhere(document):
                paths[name] = document
        return paths

    def _old_project(self) -> tuple[dict[str, bytes], list[Path]]:
        """Entries of a project without ``.lau`` file, and the files they came from."""
        if not self._is_alone():
            return {}, []
        old_zip = self.folder / _OLD_ZIP
        entries: dict[str, bytes] = {}
        loose = self.loose_files()
        if old_zip.is_file():
            entries = self._read_zip(source=old_zip)
            loose = {n: p for n, p in loose.items() if n not in entries and not is_text_name(n) and n != CONTEXT_TXT}
        entries |= {name: path.read_bytes() for name, path in loose.items()}
        return entries, [*loose.values(), *([old_zip] if old_zip.is_file() else [])]

    def has_old_project(self) -> bool:
        """Whether the folder is a project from before the ``.lau`` file (and has none)."""
        return not self.is_packed and bool(self._old_project()[0] or self._old_internal())

    def _old_internal(self) -> dict[str, bytes]:
        """Captions and model name of a project without ``.lau`` file ."""
        if self._shared_model or not self._is_alone():
            return {}
        result: dict[str, bytes] = {}
        captions = _old_captions(self.folder)
        if captions:
            result[CAPTIONS_ENTRY] = dump_captions(captions)
        ref = self.folder / _OLD_MODEL_REF
        if ref.is_file():
            result[MODEL_ENTRY] = ref.read_bytes()
        return result

    # ------------------------------------------------------------ read
    def _read_zip(
        self, wanted: Callable[[str], bool] = lambda _name: True, *, source: Path | None = None
    ) -> dict[str, bytes]:
        """The ``wanted`` entries of the archive (default: all, including those laudo does not use),
        except the photos (``source``, an older archive, has none of its own: everything is read)."""
        path = source or self.path
        try:
            with zipfile.ZipFile(path) as zf:
                names = entry_names(zf.namelist())
                return {name: zf.read(original) for original, name in names.items()
                        if wanted(name) and (source is not None or not name.startswith(PHOTOS_PREFIX))}
        except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError) as e:
            raise ProjectFileError(f"Não foi possível ler {path}: arquivo inválido ou protegido ({e}).") from e

    def read_all(self) -> dict[str, bytes]:
        """``{file name: content}`` of the texts, ``variaveis.json`` and ``.json`` data, sorted by name."""
        if not self.is_packed:
            entries = {n: data for n, data in self._old_project()[0].items() if is_context_name(n)}
        else:
            entries = self._read_zip(is_context_name)
        return dict(sorted(upgrade_variables(entries).items()))

    def names(self) -> list[str]:
        return list(self.read_all())

    def text_names(self) -> list[str]:
        """Names of the ``.md`` texts, sorted."""
        return [n for n in self.names() if is_text_name(n)]

    def read_texts(self) -> dict[str, str]:
        """``{file name: text}`` of the ``.md`` texts."""
        return {n: self._decode(n, data) for n, data in self.read_all().items() if is_text_name(n)}

    def read_text(self, name: str) -> str | None:
        """Content of ``name``, or None when it does not exist."""
        data = self.read_all().get(name)
        return None if data is None else self._decode(name, data)

    def read_data(self) -> dict[str, str]:
        """``{file name: content}`` of the ``.json`` data files; loose ones not in the archive are included."""
        loose = read_loose(context_folder(self.folder))
        files = {n: data for n, data in {**loose, **self.read_all()}.items() if n.lower().endswith(JSON_SUFFIX)}
        files.pop(VARIABLES_JSON, None)
        return {n: self._decode(n, data) for n, data in sorted(files.items())}

    def read_internal(self, name: str) -> bytes | None:
        """Captions or model name (``CAPTIONS_ENTRY``/``MODEL_ENTRY``)."""
        data = self._read_zip(lambda n: n == name).get(name) if self.is_packed else None
        return data if data is not None else self._old_internal().get(name)

    def read_state(self, prefix: str) -> dict[str, bytes]:
        """Internal entries under ``prefix`` (``laudo/.../``), by name without it."""
        if not self.is_packed:
            return {}
        return {n.removeprefix(prefix): data for n, data in self._read_zip(lambda n: n.startswith(prefix)).items()}

    def _decode(self, name: str, data: bytes) -> str:
        try:
            return decode(data)
        except UnicodeDecodeError as e:
            raise ProjectFileError(f"{display_name(name)!r} não está em UTF-8. Salve-o novamente com essa codificação.") from e

    # ------------------------------------------------------------ write
    def update(self, changes: Mapping[str, str | bytes | None]) -> None:
        """Write (or, with None, delete) entries in one go, keeping the others.
        ``context.txt`` is accepted for the variables, and stored as ``variaveis.json``."""
        for name in changes:
            if not is_context_name(name) and name not in self._documents and not name.startswith(_STATE_PREFIX):
                raise ProjectFileError(f"Nome inválido no arquivo .lau: {name!r}")
        self._update(changes, {})

    def _update(
        self, changes: Mapping[str, str | bytes | None], originals: Mapping[Path, str],
        photos: Mapping[str, Path | None] | None = None,
    ) -> None:
        """``update``; ``photos`` is as in ``_write_zip``; ``originals`` (``{path: name}``) are files whose content is now in the ``.lau``
        file, as an entry or in ``OLD_FILES_PREFIX``: they are deleted at the end."""
        with write_lock:
            old_variables: bytes | None = None
            originals = dict(originals)
            if self.is_packed:
                entries = self._read_zip()
                old_variables = entries.get(CONTEXT_TXT)
            else:
                entries, sources = self._old_project()
                originals |= {path: path.name for path in sources}
            entries = {**self._old_internal(), **upgrade_variables(entries)}
            if not self._shared_model:
                old_state = (self.folder / _OLD_CAPTIONS, self.folder / _OLD_MODEL_REF)
                originals |= {path: path.name for path in old_state if path.is_file()}
            data = {n: c.encode("utf-8") if isinstance(c, str) else c for n, c in changes.items()}
            written = upgrade_variables({n: c for n, c in data.items() if c is not None})
            for name in data.keys() - written.keys():
                if data[name] is None:
                    entries.pop(VARIABLES_JSON if name == CONTEXT_TXT else name, None)
            entries.update(written)
            if old_variables is not None:  # the conversion drops some comments
                self._archive(entries, CONTEXT_TXT, old_variables)
            if not self._is_alone():
                originals = {}  # the other .lau files of the folder may still use them
            for path, name in originals.items():
                content = path.read_bytes()
                if content != entries.get(name) and content != entries.get(MODEL_ENTRY):
                    self._archive(entries, name, content)
            self._write_zip(entries, photos)
            if originals:
                if self._read_zip() != {n: c for n, c in entries.items() if not n.startswith(PHOTOS_PREFIX)}:
                    raise ProjectFileError(f"Falha ao conferir {self.path}; os arquivos originais foram mantidos.")
                for path in originals:
                    with suppress(OSError):  # in use: harmless, the .lau file wins
                        path.unlink()
                self.prune_workspace()

    @staticmethod
    def _archive(entries: dict[str, bytes], name: str, data: bytes) -> None:
        """Keep ``data`` in ``OLD_FILES_PREFIX``, without replacing another version of ``name``."""
        path = Path(name)
        target, n = OLD_FILES_PREFIX + name, 2
        while entries.get(target, data) != data:
            target = OLD_FILES_PREFIX + path.with_name(f"{path.stem}-{n}{path.suffix}").as_posix()
            n += 1
        entries[target] = data

    def pack_loose(self) -> list[str]:
        """Bring the loose files of the folder into the ``.lau`` file (creating it, or replacing
        entries with the same name); returns their names."""
        with write_lock:
            if not self.is_packed:
                names = sorted(n for n in self._old_project()[0] if n not in _INTERNAL)
                if names or self._old_internal():
                    self.update({})
            else:
                loose = self.loose_files()
                names = sorted(loose)
                if loose:
                    self._update({n: p.read_bytes() for n, p in loose.items()}, {p: n for n, p in loose.items()})
            self.absorb_old_state()
            return names

    def absorb_old_state(self) -> None:
        """Bring what earlier versions kept in ``.laudo/`` into the ``.lau`` file (no-op otherwise)."""
        with write_lock:
            base = self.folder / _WORKSPACE
            if self._shared_model or not self.is_packed or not base.is_dir():
                return
            shutil.rmtree(base / "thumbs", ignore_errors=True)  # only a cache
            originals = {
                path: path.relative_to(root).as_posix()
                for folder, root in [*((d, d) for d in base.glob("contexto-antigo*")), (base / "ai", base)]
                for path in sorted(folder.rglob("*")) if path.is_file()
            }
            if originals or (base / _OLD_CAPTIONS.name).is_file() or (base / _OLD_MODEL_REF.name).is_file():
                self._update({}, originals)
            for folder in [*base.glob("contexto-antigo*"), base / "ai"]:
                for path in sorted((p for p in folder.rglob("*") if p.is_dir()), reverse=True):
                    with suppress(OSError):
                        path.rmdir()
                with suppress(OSError):
                    folder.rmdir()
            self.prune_workspace()

    def _write_zip(self, entries: Mapping[str, bytes], photos: Mapping[str, Path | None] | None = None) -> None:
        """Write the archive with ``entries`` and ``photos`` (``{entry name: file}``, None for a
        folder); by default, the photos that are already there."""
        tmp = self.folder / f".{self.path.name}.{os.getpid()}.tmp"
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as zf:
                for name, data in entries.items():
                    # .docx files are already compressed
                    zf.writestr(name, data, zipfile.ZIP_STORED if name in DOCUMENTS else None)
                if photos is None:
                    self._copy_photos(zf, set(entries))
                else:
                    for name, path in photos.items():
                        if path is None:
                            zf.mkdir(name)
                        else:
                            zf.write(path, name, zipfile.ZIP_STORED)  # images are already compressed
            if photos is not None:
                sync_to_disk(tmp)  # the originals may be deleted next
            if self.path.exists():
                shutil.copymode(self.path, tmp)
            _replace(tmp, self.path)
        finally:
            tmp.unlink(missing_ok=True)

    # ------------------------------------------------------------ photos
    @staticmethod
    def _photo_infos(zf: zipfile.ZipFile) -> dict[str, zipfile.ZipInfo]:
        """Photos (and other files) in ``fotos/`` and its subfolders (``fotos/local/``)."""
        names = entry_names(zf.namelist())
        names |= {n: n for n in zf.namelist() if n.endswith("/") and n != PHOTOS_PREFIX}
        return {name: zf.getinfo(n) for n, name in names.items() if name.startswith(PHOTOS_PREFIX)}

    def _copy_photos(self, dest: zipfile.ZipFile, taken: set[str]) -> None:
        if not self.path.is_file():
            return
        with zipfile.ZipFile(self.path) as zf:
            for name, info in self._photo_infos(zf).items():
                if name in taken:
                    continue
                if name.endswith("/"):
                    dest.mkdir(name)
                    continue
                new = zipfile.ZipInfo(name, info.date_time)
                new.external_attr, new.file_size = info.external_attr, info.file_size
                with zf.open(info) as src, dest.open(new, "w") as out:
                    shutil.copyfileobj(src, out, 1 << 20)

    @property
    def outside_photos_dir(self) -> Path:
        return self.folder / "fotos"

    def has_photos_inside(self) -> bool:
        """Whether the photos of this laudo are the ones in the ``.lau`` file."""
        return self._photo_copy().inside

    def photos_dir(self) -> Path:
        """The folder with the photos. When they are inside the ``.lau`` file it is a temporary copy:
        changes made there only last after ``save_photos()``."""
        copy = self._photo_copy()
        return copy.folder if copy.inside else self.outside_photos_dir

    def _photo_copy(self) -> _PhotoCopy:
        """The state of the photos, brought up to date with the ``.lau`` file."""
        with write_lock:
            base = temp_dir() / "fotos-internas"
            path = self.path.resolve()
            copy = _photo_copies.get(path)
            if copy is None or not copy.folder.is_relative_to(base):  # (a forked process has another base)
                copy = _PhotoCopy(base / hashlib.sha256(str(path).encode()).hexdigest()[:16] / "fotos")
                _photo_copies[path] = copy
            if not self.is_packed:
                copy.key, copy.inside = None, False
                return copy
            stat = self.path.stat()
            outside = self.outside_photos_dir.is_dir()
            key = (stat.st_mtime_ns, stat.st_size, stat.st_ino, outside)
            if copy.key == key:
                return copy
            try:
                with zipfile.ZipFile(self.path) as zf:
                    infos = self._photo_infos(zf)
                    # A file zipped by hand has no marker: its photos are used when there are no others.
                    copy.inside = PHOTOS_MARKER in zf.namelist() or (
                        not outside and any(not n.endswith("/") for n in infos)
                    )
                    if copy.inside:
                        self._extract_photos(zf, infos, copy)
            except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError) as e:
                raise ProjectFileError(f"Não foi possível ler {self.path}: arquivo inválido ou protegido ({e}).") from e
            copy.key = key
            return copy

    @staticmethod
    def _extract_photos(zf: zipfile.ZipFile, infos: Mapping[str, zipfile.ZipInfo], copy: _PhotoCopy) -> None:
        """Make the working copy equal to the archive, writing only what changed."""
        copy.folder.mkdir(parents=True, exist_ok=True)
        wanted = {n: i for n, i in infos.items() if _is_safe(n)}
        files = {copy.folder.parent / n: (n, i) for n, i in wanted.items() if not n.endswith("/")}
        folders = {copy.folder, *(copy.folder.parent / n for n in wanted if n.endswith("/"))}
        for path in files:
            folders.update(p for p in path.parents if p.is_relative_to(copy.folder))
        for path in sorted(copy.folder.rglob("*"), reverse=True):  # contents before their folder
            if path.is_dir():
                if path not in folders:
                    path.rmdir()
            elif path not in files:
                path.unlink()
        for folder in folders:
            folder.mkdir(parents=True, exist_ok=True)
        for path, (name, info) in files.items():
            if copy.files.get(name) == (info.CRC, info.file_size) and path.is_file():
                continue
            tmp = path.with_name(f".{path.name}.tmp")
            with zf.open(info) as src, tmp.open("wb") as out:
                shutil.copyfileobj(src, out, 1 << 20)
            _set_photo_time(tmp, info)
            _replace(tmp, path)
        copy.files = {n: (i.CRC, i.file_size) for n, i in wanted.items() if not n.endswith("/")}

    def save_photos(self, changes: Mapping[str, str | bytes | None] | None = None) -> None:
        """Write the working copy of the photos back to the ``.lau`` file, along with ``changes`` to
        other entries. When it fails, the copy goes back to what is in the file."""
        with write_lock:
            copy = _photo_copies[self.path.resolve()]
            photos: dict[str, Path | None] = {}
            for path in sorted(copy.folder.rglob("*")):
                name = path.relative_to(copy.folder.parent).as_posix()
                photos[name + "/" if path.is_dir() else name] = None if path.is_dir() else path
            copy.key, copy.files = None, {}  # checked again on the next use
            self._write_photos(photos, changes or {})
            with zipfile.ZipFile(self.path) as zf:
                copy.files = {n: (i.CRC, i.file_size) for n, i in self._photo_infos(zf).items() if not n.endswith("/")}

    def _write_photos(self, photos: Mapping[str, Path | None], changes: Mapping[str, str | bytes | None]) -> None:
        with zipfile.ZipFile(self.path) as zf:
            unsafe = [n for n in self._photo_infos(zf) if not _is_safe(n)]
        if unsafe:
            raise ProjectFileError(f"O arquivo .lau tem fotos com nomes inválidos: {', '.join(unsafe[:5])}.")
        self._update({**changes, PHOTOS_MARKER: _MARKER_TEXT}, {}, photos)

    def store_photos(self, photos: Mapping[str, Path | None]) -> None:
        """Use ``photos`` (``{name in fotos/: file}``, or a folder as ``{"local/": None}``) as the
        photos of the laudo, inside the ``.lau`` file. Photos that were in the file without being
        used (see ``has_photos_inside``) stay, or go to ``CONFLICTS_PREFIX`` when replaced."""
        with write_lock:
            if self.has_photos_inside():
                raise ProjectFileError("As fotos deste laudo já estão dentro do arquivo .lau.")
            if not self.is_packed:
                self.update({})
            new = {PHOTOS_PREFIX + n: path for n, path in photos.items()}
            changes: dict[str, str | bytes | None] = {}
            unused: dict[str, Path | None] = {}
            before = temp_dir() / "fotos-antes"
            with zipfile.ZipFile(self.path) as zf:
                for name, info in self._photo_infos(zf).items():
                    path = new.get(name)
                    if path is not None and file_crc(path) != info.CRC:
                        changes[CONFLICTS_PREFIX + name] = zf.read(info)
                    elif name not in new and _is_safe(name):
                        unused[name] = None if name.endswith("/") else before / name
                        if not name.endswith("/"):
                            self._write_copy(before / name, zf.read(info))
            self._write_photos({**unused, **new}, changes)
            self._photo_copies_reset()
            try:
                self._check_photos(new)
            except (LaudoError, OSError, zipfile.BadZipFile) as e:
                self._update({PHOTOS_MARKER: None}, {}, unused)
                raise ProjectFileError(f"Falha ao conferir as fotos em {self.path}. Os originais foram mantidos. ({e})") from e
            finally:
                shutil.rmtree(before, ignore_errors=True)

    def _check_photos(self, photos: Mapping[str, Path | None]) -> None:
        """Read the photos back from the ``.lau`` file: the originals may be deleted afterwards."""
        with zipfile.ZipFile(self.path) as zf:
            infos = self._photo_infos(zf)
            for name, path in photos.items():
                if path is None:
                    continue
                with zf.open(infos[name]) as src:
                    while src.read(1 << 20):  # checks the CRC of the entry at the end
                        pass
                if infos[name].CRC != file_crc(path):
                    raise ProjectFileError(f"{name} está diferente do original")

    def drop_photos(self) -> None:
        """Go back to the ``fotos/`` folder next to the file, removing the photos from the ``.lau``."""
        with write_lock:
            self._update({PHOTOS_MARKER: None}, {}, {})
            self._photo_copies_reset()

    def _photo_copies_reset(self) -> None:
        copy = _photo_copies.pop(self.path.resolve(), None)
        if copy is not None:
            shutil.rmtree(copy.folder, ignore_errors=True)

    # ------------------------------------------------------------ documents
    def document_path(self, name: str) -> Path | None:
        """A file with the current ``name`` (``template.docx``/``tabelas.docx``), to be read: the copy
        open in Word, else a temporary one, else the loose file."""
        with write_lock:
            self.sync_documents()
            data = self._read_zip(lambda n: n == name).get(name) if self.is_packed else None
            if data is None:
                return self.loose_document(name)
            path = self.documents_dir / name
            if not path.is_file():
                path = temp_dir() / "documentos" / str(digest(data))[:16] / name
                if not path.is_file():
                    self._write_copy(path, data)
            return path

    def editable_document(self, name: str) -> Path | None:
        """A copy of ``name`` to open in Word, whose changes come back to the ``.lau`` file
        (``sync_documents``) until ``close_documents``. A loose document is packed first."""
        with write_lock:
            loose = self.loose_document(name)
            if loose is not None and not _is_open_elsewhere(loose):
                if not self.is_packed:
                    self.update({})
                elif not self._read_zip(lambda n: n == name):
                    self._update({name: loose.read_bytes()}, {loose: name})
            self.sync_documents()
            data = self._read_zip(lambda n: n == name).get(name) if self.is_packed else None
            if data is None:
                return self.loose_document(name)
            path = self.documents_dir / name
            if not path.is_file():
                self._write_copy(path, data)
                self._save_documents_state({**self._documents_state(), name: digest(data)})
            return path

    def import_document(self, name: str, source: Path) -> None:
        """Put a copy of ``source`` in the ``.lau`` file as ``name`` (``template.docx``/``tabelas.docx``),
        replacing the current one. Refused while the current one is open in Word."""
        if not source.is_file():
            raise ProjectFileError(f"Arquivo não encontrado: {source}")
        if source.suffix.lower() != ".docx" or not zipfile.is_zipfile(source):
            raise ProjectFileError(f"Não é um documento .docx: {source}")
        data = source.read_bytes()
        with write_lock:
            copy = self.documents_dir / name
            if copy.is_file() and _is_open_elsewhere(copy):
                raise ProjectFileError(f"O {name} deste laudo está aberto no Word/LibreOffice. Feche-o e tente de novo.")
            self.sync_documents()
            self.update({name: data})
            if copy.is_file():
                self._write_copy(copy, data)
                self._save_documents_state({**self._documents_state(), name: digest(data)})

    def close_documents(self) -> None:
        """Take the last changes and remove the copies that are not open in Word anymore."""
        with write_lock:
            if not self.is_packed or not self.documents_dir.is_dir():
                return
            self.sync_documents()
            state = self._documents_state()
            for name in self._documents:
                path = self.documents_dir / name
                if path.is_file() and not _is_open_elsewhere(path) and digest(path.read_bytes()) == state.get(name):
                    with suppress(OSError):
                        path.unlink()
            if not any((self.documents_dir / name).is_file() for name in self._documents):
                self._documents_state_file().unlink(missing_ok=True)
            self.prune_workspace()

    def sync_documents(self) -> DocumentSync:
        """Bring documents edited in ``documents_dir`` into the ``.lau`` file, and refresh the
        copies whose entry changed. When both changed, the edited copy wins and the other version is
        kept in ``CONFLICTS_PREFIX``."""
        result = DocumentSync()
        with write_lock:
            copies = [n for n in self._documents if (self.documents_dir / n).is_file()]
            if not copies or not self.is_packed:
                return result
            state = self._documents_state()
            packed = self._read_zip(lambda n: n in copies)
            changes: dict[str, str | bytes | None] = {}
            new_state = dict(state)
            for name in copies:
                path = self.documents_dir / name
                try:
                    ours = path.read_bytes()
                except PermissionError as e:
                    raise ProjectFileError(f"{name} está bloqueado por outro programa. Feche-o e tente de novo.") from e
                theirs, last = packed.get(name), state.get(name)
                if ours != theirs:
                    if digest(ours) == last:
                        if theirs is None:
                            continue  # removed from the .lau file: the copy is simply not used
                        self._write_copy(path, theirs)
                        ours = theirs
                    elif not zipfile.is_zipfile(io.BytesIO(ours)):
                        continue  # still being saved
                    else:
                        if theirs is not None and digest(theirs) != last:
                            changes[CONFLICTS_PREFIX + name] = theirs
                            result.conflicts.append(name)
                        changes[name] = ours
                        result.updated.append(name)
                new_state[name] = digest(ours)
            if changes:
                self.update(changes)
            if new_state != state:
                self._save_documents_state(new_state)
        return result

    def _documents_state_file(self) -> Path:
        return self.documents_dir / ".sincronizado.json"

    def _documents_state(self) -> dict[str, object]:
        """Hash of each document at the last sync."""
        path = self._documents_state_file()
        if not path.is_file():
            return {}
        raw: object = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}

    def _save_documents_state(self, state: Mapping[str, object]) -> None:
        self._write_copy(self._documents_state_file(), json.dumps(state).encode("utf-8"))

    def _write_copy(self, path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        try:
            tmp.write_bytes(data)
            _replace(tmp, path)
        except PermissionError as e:
            raise ProjectFileError(f"Não foi possível gravar {path} ({e}). Se estiver aberto em outro programa, feche-o.") from e
        finally:
            tmp.unlink(missing_ok=True)
