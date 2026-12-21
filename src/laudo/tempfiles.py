"""Temporary folder of this process, for files that can always be made again (thumbnails and
reduced photos, documents extracted from the ``.lau`` file to be read)."""

import atexit
import os
import shutil
import tempfile
import threading
from pathlib import Path

_lock = threading.Lock()
_dirs: dict[int, Path] = {}  # by process id: a forked process gets its own


def temp_dir() -> Path:
    """Created on first use, deleted when the process ends."""
    pid = os.getpid()
    with _lock:
        if pid not in _dirs:
            _dirs[pid] = Path(tempfile.mkdtemp(prefix="laudo-"))
        return _dirs[pid]


@atexit.register
def _cleanup() -> None:
    path = _dirs.pop(os.getpid(), None)
    if path is not None:
        shutil.rmtree(path, ignore_errors=True)
