import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path


_DB_NAME = "pics.sqlite"
DEFAULT_LABEL = "Foto"
_SCHEMA = """
CREATE TABLE IF NOT EXISTS pics (
    filename TEXT PRIMARY KEY,
    caption TEXT NOT NULL DEFAULT '',
    original_size INTEGER NOT NULL DEFAULT 1,
    include INTEGER NOT NULL DEFAULT 1,
    label TEXT NOT NULL DEFAULT ''
)
"""
_UPSERT = """
INSERT INTO pics (filename, caption, original_size, include)
VALUES (?, ?, 1, 1)
ON CONFLICT(filename) DO UPDATE SET caption = excluded.caption
"""
_UPSERT_INFO = """
INSERT INTO pics (filename, caption, label, original_size, include)
VALUES (?, ?, ?, 1, 1)
ON CONFLICT(filename) DO UPDATE SET caption = excluded.caption, label = excluded.label
"""


@dataclass(frozen=True)
class PicInfo:
    caption: str = ""
    label: str = ""  # empty means DEFAULT_LABEL


def db_path(folder: Path | None = None) -> Path:
    return (folder or Path.cwd()) / ".laudo" / _DB_NAME


_db_path = db_path


def normalize_label(text: str) -> str:
    """Store the default label as empty so it keeps following DEFAULT_LABEL."""
    text = text.strip()
    return "" if text == DEFAULT_LABEL else text


def _migrate(conn: sqlite3.Connection) -> None:
    """Add columns missing from databases created by older versions."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(pics)")}
    if "label" not in columns:
        conn.execute("ALTER TABLE pics ADD COLUMN label TEXT NOT NULL DEFAULT ''")
        conn.commit()


@contextmanager
def _connect(folder: Path | None = None) -> Iterator[sqlite3.Connection]:
    path = _db_path(folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(str(path))) as conn:
        conn.execute(_SCHEMA)
        _migrate(conn)
        with conn:  # commits on success, rolls back on error
            yield conn


def get_captions(folder: Path | None = None) -> dict[str, str]:
    """Return every stored caption in a single query (refname -> caption)."""
    if not _db_path(folder).is_file():
        return {}
    with _connect(folder) as conn:
        return dict(conn.execute("SELECT filename, caption FROM pics"))


def get_pic_infos(folder: Path | None = None) -> dict[str, PicInfo]:
    """Return caption and label of every stored image in a single query."""
    if not _db_path(folder).is_file():
        return {}
    with _connect(folder) as conn:
        rows = conn.execute("SELECT filename, caption, label FROM pics")
        return {name: PicInfo(caption, label) for name, caption, label in rows}


def set_pic_infos(infos: Iterable[tuple[str, PicInfo]], folder: Path | None = None) -> None:
    """Upsert caption and label of several images in one transaction."""
    with _connect(folder) as conn:
        conn.executemany(_UPSERT_INFO, ((name, i.caption, i.label) for name, i in infos))


def get_caption(filename: str, folder: Path | None = None) -> str:
    with _connect(folder) as conn:
        row = conn.execute("SELECT caption FROM pics WHERE filename = ?", (filename,)).fetchone()
    return row[0] if row else ""


def set_captions(captions: Iterable[tuple[str, str]], folder: Path | None = None) -> None:
    """Upsert several (filename, caption) pairs in one transaction."""
    with _connect(folder) as conn:
        conn.executemany(_UPSERT, captions)


def set_caption(filename: str, caption: str, folder: Path | None = None) -> None:
    set_captions([(filename, caption)], folder)


def clear_caption(filename: str, folder: Path | None = None) -> None:
    set_caption(filename, "", folder)


def has_caption(filename: str, folder: Path | None = None) -> bool:
    return bool(get_caption(filename, folder))
