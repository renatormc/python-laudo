"""Running from the packaged program (PyInstaller; an AppImage on Linux) instead of a Python installation."""

import os
import sys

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
