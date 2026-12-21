"""Desktop integration (Ferramentas → "Integrar ao sistema…") for Linux and Windows.

- ``.lau`` files open in laudo with a double click: shared MIME type / Windows file association;
- application menu entry: freedesktop ``.desktop`` file / Windows Start Menu shortcut.

Older versions also added "Abrir no laudo" to context menus: installing and removing delete those entries.

Everything runs ``frozen.gui_command()`` directly, so no terminal is opened: the packaged program
(the ``.AppImage`` file, ``laudo.exe``) or ``<python> -m laudo`` (``pythonw.exe`` on Windows).
"""

import os
import sys
from pathlib import Path

from .config import config_path
from .errors import LaudoError
from .frozen import gui_command

_ICON_PNG = Path(__file__).parent / "gui" / "assets" / "icon.png"
_DESKTOP_NAME = "laudo.desktop"
MIME_TYPE = "application/x-laudo"
# Folder context menu of older versions, only removed.
_WIN_OLD_KEYS = (r"Software\Classes\Directory\shell\laudo", r"Software\Classes\Directory\Background\shell\laudo")


def _desktop_quote(arg: str) -> str:
    """Quote an argument for a .desktop ``Exec`` key (spec: "Exec key" quoting rules)."""
    arg = arg.replace("%", "%%")
    if arg and not any(c in arg for c in ' \t\n"\'\\><~|&;$*?#()`'):
        return arg
    escaped = "".join("\\" + c if c in '"`$\\' else c for c in arg)
    # The whole value is also a .desktop string, where a backslash must itself be escaped.
    return '"' + escaped.replace("\\", "\\\\") + '"'


def _data_home_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def _remove_old_menus() -> None:
    """Delete the file manager context menus installed by older versions."""
    data_home = _data_home_dir()
    for old in (
        data_home / "kio" / "servicemenus" / "laudo.desktop",
        data_home / "kservices5" / "ServiceMenus" / "laudo.desktop",
        data_home / "nemo" / "actions" / "laudo.nemo_action",
        data_home / "nemo" / "actions" / "laudo-here.nemo_action",
        data_home / "nautilus-python" / "extensions" / "laudo_menu.py",
        data_home / "nautilus" / "scripts" / "Abrir no laudo",
    ):
        old.unlink(missing_ok=True)


def _windows_icon() -> str:
    from PIL import Image

    ico = config_path().parent / "laudo.ico"
    ico.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(_ICON_PNG) as img:
        img.save(ico, sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])
    return str(ico)


_WIN_EXTENSION = r"Software\Classes\.lau"
_WIN_FILE_CLASS = "laudo.lau"


def _install_windows_file_type(remove: bool) -> str:
    """Open ``.lau`` files with laudo: double click (per-user association)."""
    if sys.platform != "win32":
        raise LaudoError("A associação de arquivos do Windows só pode ser instalada no Windows.")
    import winreg

    root = winreg.HKEY_CURRENT_USER
    for old in _WIN_OLD_KEYS:
        for key_name in (rf"{old}\command", old):
            try:
                winreg.DeleteKey(root, key_name)
            except FileNotFoundError:
                pass
    file_class = rf"Software\Classes\{_WIN_FILE_CLASS}"
    if remove:
        subkeys = (r"\shell\open\command", r"\shell\open", r"\shell", r"\DefaultIcon", "")
        for key_name in (*(file_class + sub for sub in subkeys), _WIN_EXTENSION):
            try:
                winreg.DeleteKey(root, key_name)
            except OSError:
                pass  # missing, or with subkeys of other programs
    else:
        program, *args = gui_command()
        values = {
            _WIN_EXTENSION: _WIN_FILE_CLASS,
            file_class: "Laudo",
            rf"{file_class}\DefaultIcon": _windows_icon(),
            rf"{file_class}\shell\open\command": " ".join([f'"{program}"', *args, '"%1"']),
        }
        for key_name, value in values.items():
            with winreg.CreateKey(root, key_name) as key:
                winreg.SetValueEx(key, None, 0, winreg.REG_SZ, value)
        with winreg.CreateKey(root, rf"{file_class}\shell\open") as key:
            for value_name in ("", "Icon"):  # "Abrir no laudo" label and icon of older versions
                try:
                    winreg.DeleteValue(key, value_name)
                except FileNotFoundError:
                    pass
    _notify_shell()
    return rf"HKEY_CURRENT_USER\{_WIN_EXTENSION}"


def _notify_shell() -> None:
    """Tell Windows Explorer that a file association changed."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)  # SHCNE_ASSOCCHANGED


# ---------------------------------------------------------------- application menu entry
# Same name as QGuiApplication.desktopFileName(), so the taskbar matches windows to the entry.
APP_ID = "laudo"
_APP_DESKTOP_NAME = f"{APP_ID}.desktop"
_START_MENU_LINK = "Laudo.lnk"


def mime_package() -> str:
    """shared-mime-info definition of ``.lau`` files."""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">\n'
        f'  <mime-type type="{MIME_TYPE}">\n'
        "    <comment>Laudo</comment>\n"
        '    <sub-class-of type="application/zip"/>\n'
        '    <glob pattern="*.lau"/>\n'
        "  </mime-type>\n"
        "</mime-info>\n"
    )


def _save_file_icon(dest: Path) -> None:
    from PIL import Image

    with Image.open(_ICON_PNG) as img:
        img.resize((256, 256)).save(dest)


def _install_mime(remove: bool) -> Path:
    mime_dir = _data_home_dir() / "mime"
    package = mime_dir / "packages" / "laudo.xml"
    # Icon of the files: by default its name is the MIME type with "-" for "/".
    icon = _data_home_dir() / "icons" / "hicolor" / "256x256" / "mimetypes" / f"{MIME_TYPE.replace('/', '-')}.png"
    if remove:
        package.unlink(missing_ok=True)
        icon.unlink(missing_ok=True)
    else:
        icon.parent.mkdir(parents=True, exist_ok=True)
        _save_file_icon(icon)
        package.parent.mkdir(parents=True, exist_ok=True)
        package.write_text(mime_package(), encoding="utf-8")
    if mime_dir.is_dir():
        _run_quiet("update-mime-database", str(mime_dir))
    return package


def app_desktop_entry(command: list[str], icon: Path) -> str:
    exec_line = " ".join(_desktop_quote(a) for a in command) + " %f"
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Laudo\n"
        "Comment=Editor de laudos\n"
        f"Icon={icon}\n"
        f"Exec={exec_line}\n"
        "Terminal=false\n"
        f"MimeType={MIME_TYPE};\n"
        "Categories=Office;\n"
        "Keywords=laudo;perícia;relatório;docx;\n"
        f"StartupWMClass={APP_ID}\n"
    )


def _run_quiet(*cmd: str) -> None:
    import shutil
    import subprocess

    if shutil.which(cmd[0]):
        subprocess.run(cmd, capture_output=True, check=False)


def _install_xdg_app(remove: bool) -> Path:
    """Application menu entry (freedesktop ``.desktop`` file)."""
    apps_dir = _data_home_dir() / "applications"
    desktop = apps_dir / _APP_DESKTOP_NAME
    # A copy: the files of an AppImage are only there while it runs.
    icon = _data_home_dir() / "icons" / "hicolor" / "256x256" / "apps" / f"{APP_ID}.png"
    if remove:
        desktop.unlink(missing_ok=True)
        icon.unlink(missing_ok=True)
    else:
        icon.parent.mkdir(parents=True, exist_ok=True)
        _save_file_icon(icon)
        apps_dir.mkdir(parents=True, exist_ok=True)
        desktop.write_text(app_desktop_entry(gui_command(), icon), encoding="utf-8")
    _run_quiet("update-desktop-database", str(apps_dir))
    return desktop


def _start_menu_link() -> Path:
    appdata = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    return appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / _START_MENU_LINK


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _install_start_menu(remove: bool) -> Path:
    import subprocess

    link = _start_menu_link()
    if remove:
        link.unlink(missing_ok=True)
        return link
    link.parent.mkdir(parents=True, exist_ok=True)
    program, *args = gui_command()
    script = "; ".join([
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut(" + _ps_quote(str(link)) + ")",
        "$s.TargetPath = " + _ps_quote(program),
        "$s.Arguments = " + _ps_quote(" ".join(args)),
        "$s.WorkingDirectory = " + _ps_quote(str(Path.home())),
        "$s.IconLocation = " + _ps_quote(_windows_icon()),
        "$s.Description = 'Editor de laudos'",
        "$s.Save()",
    ])
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        raise LaudoError(f"Não foi possível criar o atalho no Menu Iniciar: {result.stderr.strip()}")
    return link


def install_desktop(remove: bool = False) -> list[str]:
    """Install (or remove) the ``.lau`` file type and the app menu entry; return what was written."""
    if sys.platform == "win32":
        return [_install_windows_file_type(remove), str(_install_start_menu(remove))]
    if sys.platform.startswith("linux"):
        _remove_old_menus()
        return [str(_install_mime(remove)), str(_install_xdg_app(remove))]
    raise LaudoError(f"Integração com o sistema não suportada ({sys.platform}): use Linux ou Windows.")
