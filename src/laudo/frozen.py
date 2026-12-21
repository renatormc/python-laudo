"""Running from the packaged program (PyInstaller; an AppImage on Linux) instead of a Python installation."""

import os
import sys
from pathlib import Path

# Set by PyInstaller for the program itself; they would break the programs it starts (LibreOffice, Word,
# the AI agent, anything opened with xdg-open) by making them load the libraries and Qt plugins of laudo.
_QT_VARIABLES = ("QT_PLUGIN_PATH", "QML2_IMPORT_PATH")


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def restore_environment() -> None:
    """Undo the environment changes of the packaging, so child processes do not inherit them.

    The running process is not affected: the dynamic loader reads ``LD_LIBRARY_PATH`` only at startup,
    and Qt finds its plugins relative to the PySide6 folder.
    """
    if not is_frozen():
        return
    for name in _QT_VARIABLES:
        os.environ.pop(name, None)
    if sys.platform.startswith("linux"):
        original = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
        if original:
            os.environ["LD_LIBRARY_PATH"] = original
        else:
            os.environ.pop("LD_LIBRARY_PATH", None)
        os.environ.pop("ARGV0", None)  # AppImage runtime; zsh would use it as the name of its commands


def executable() -> Path:
    """The file the user runs: the ``.AppImage`` (its contents are in a temporary mount) or the executable."""
    exe = Path(sys.executable)
    appimage, appdir = os.environ.get("APPIMAGE"), os.environ.get("APPDIR")
    # The variables may also come from another AppImage that started this process (e.g. a terminal).
    if appimage and appdir and exe.resolve().is_relative_to(Path(appdir).resolve()):
        return Path(appimage)
    return exe


def gui_command() -> list[str]:
    """Command line that opens the window without a terminal; a ``.lau`` path may be appended."""
    if is_frozen():
        return [str(executable())]
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    return [str(pythonw if pythonw.is_file() else exe), "-m", "laudo"]
