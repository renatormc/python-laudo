"""File manager context menu ("Abrir no laudo") for KDE Plasma (Dolphin) and Windows Explorer.

The entry runs ``<python> -m laudo gui --dir <folder>`` directly, so no terminal is opened
(on Windows ``pythonw.exe`` is used for the same reason).
"""

import os
import sys
from pathlib import Path

from .config import config_path
from .errors import LaudoError

MENU_LABEL = "Abrir no laudo"
_ICON_PNG = Path(__file__).parent / "gui" / "assets" / "icon.png"
_DESKTOP_NAME = "laudo.desktop"
_WIN_KEY = "laudo"
# Right-click on a folder, and on the empty area inside an open folder.
_WIN_PARENTS = (r"Software\Classes\Directory\shell", r"Software\Classes\Directory\Background\shell")


def _desktop_quote(arg: str) -> str:
    """Quote an argument for a .desktop ``Exec`` key (spec: "Exec key" quoting rules)."""
    arg = arg.replace("%", "%%")
    if arg and not any(c in arg for c in ' \t\n"\'\\><~|&;$*?#()`'):
        return arg
    escaped = "".join("\\" + c if c in '"`$\\' else c for c in arg)
    # The whole value is also a .desktop string, where a backslash must itself be escaped.
    return '"' + escaped.replace("\\", "\\\\") + '"'


def kde_service_menu_dir() -> Path:
    data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    if os.environ.get("KDE_SESSION_VERSION") == "5":
        return data_home / "kservices5" / "ServiceMenus"
    return data_home / "kio" / "servicemenus"


def kde_service_menu(python: str) -> str:
    exec_line = " ".join(_desktop_quote(a) for a in (python, "-m", "laudo", "gui", "--dir")) + " %f"
    return (
        "[Desktop Entry]\n"
        "Type=Service\n"
        "MimeType=inode/directory;\n"
        "Actions=openLaudo;\n"
        "X-KDE-Priority=TopLevel\n"
        "\n"
        "[Desktop Action openLaudo]\n"
        f"Name={MENU_LABEL}\n"
        f"Icon={_ICON_PNG}\n"
        f"Exec={exec_line}\n"
    )


def _install_kde(remove: bool) -> Path:
    path = kde_service_menu_dir() / _DESKTOP_NAME
    if remove:
        path.unlink(missing_ok=True)
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(kde_service_menu(sys.executable), encoding="utf-8")
    # Plasma 6 ignores service menus that are not executable.
    path.chmod(path.stat().st_mode | 0o111)
    return path


def _windows_python() -> str:
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    return str(pythonw if pythonw.is_file() else exe)


def _windows_icon() -> str:
    from PIL import Image

    ico = config_path().parent / "laudo.ico"
    ico.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(_ICON_PNG) as img:
        img.save(ico, sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])
    return str(ico)


def _install_windows(remove: bool) -> str:
    if sys.platform != "win32":  # also tells mypy to skip winreg on other platforms
        raise LaudoError("Menu de contexto do Windows só pode ser instalado no Windows.")
    import winreg

    if remove:
        for parent in _WIN_PARENTS:
            for sub in (rf"{parent}\{_WIN_KEY}\command", rf"{parent}\{_WIN_KEY}"):
                try:
                    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, sub)
                except FileNotFoundError:
                    pass
        return r"HKEY_CURRENT_USER\Software\Classes\Directory"

    command = f'"{_windows_python()}" -m laudo gui --dir "%V"'
    icon = _windows_icon()
    for parent in _WIN_PARENTS:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{parent}\{_WIN_KEY}") as key:
            winreg.SetValueEx(key, None, 0, winreg.REG_SZ, MENU_LABEL)
            winreg.SetValueEx(key, "Icon", 0, winreg.REG_SZ, icon)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{parent}\{_WIN_KEY}\command") as key:
            winreg.SetValueEx(key, None, 0, winreg.REG_SZ, command)
    return r"HKEY_CURRENT_USER\Software\Classes\Directory"


def install_context_menu(remove: bool = False) -> str:
    """Add (or remove) the context menu entry; return where it was written."""
    if sys.platform == "win32":
        return _install_windows(remove)
    if sys.platform.startswith("linux"):
        return str(_install_kde(remove))
    raise LaudoError(f"Menu de contexto não suportado neste sistema ({sys.platform}): use KDE Plasma ou Windows.")
