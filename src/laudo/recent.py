"""Recently opened ``.lau`` files ("Abrir recentes"), in ``~/.config/laudo/recentes.json``.

The list is only a convenience: an unreadable or unwritable file never raises.
"""

import json
import os
from contextlib import suppress
from pathlib import Path

from .config import config_path

MAX_RECENT = 10


def _recent_path() -> Path:
    return config_path().with_name("recentes.json")


def _key(path: Path) -> str:
    return os.path.normcase(path.absolute())


def _write(paths: list[Path]) -> None:
    target = _recent_path()
    tmp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    with suppress(OSError):
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps([str(p) for p in paths], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, target)


def recent_files() -> list[Path]:
    """Most recent first; may include files that do not exist anymore."""
    try:
        data = json.loads(_recent_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [Path(p) for p in data if isinstance(p, str) and p][:MAX_RECENT] if isinstance(data, list) else []


def add_recent(path: Path) -> None:
    others = [p for p in recent_files() if _key(p) != _key(path)]
    _write([path.absolute(), *others][:MAX_RECENT])


def remove_recent(path: Path) -> None:
    _write([p for p in recent_files() if _key(p) != _key(path)])


def clear_recent() -> None:
    _write([])
