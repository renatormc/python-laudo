import os
import subprocess
import sys
from pathlib import Path

from .errors import LaudoError


def open_file(path: Path) -> None:
    """Open ``path`` with the operating system's default application."""
    try:
        if sys.platform == "win32":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        raise LaudoError(f"Não foi possível abrir {path}: {e}") from e
