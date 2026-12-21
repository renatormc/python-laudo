import sys
from pathlib import Path

from laudo.desktop import _desktop_quote, _remove_old_menus, install_desktop


def test_install_linux(isolated_home: Path, monkeypatch):
    if not sys.platform.startswith("linux"):
        return
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    share = isolated_home / ".local" / "share"
    old_menus = [share / p for p in (
        "kio/servicemenus/laudo.desktop", "nemo/actions/laudo.nemo_action", "nautilus/scripts/Abrir no laudo",
    )]
    for old in old_menus:
        old.parent.mkdir(parents=True)
        old.write_text("context menu of an older version", encoding="utf-8")
    install_desktop()
    assert not any(old.exists() for old in old_menus)
    app = share / "applications" / "laudo.desktop"
    app_entry = app.read_text(encoding="utf-8")
    assert "-m laudo %f\n" in app_entry and "MimeType=application/x-laudo;" in app_entry
    assert "Categories=Office;" in app_entry  # shows in the application menu
    mime = share / "mime" / "packages" / "laudo.xml"
    assert 'glob pattern="*.lau"' in mime.read_text(encoding="utf-8")
    icon = share / "icons" / "hicolor" / "256x256" / "mimetypes" / "application-x-laudo.png"
    assert icon.is_file()

    install_desktop(remove=True)
    assert not app.exists() and not mime.exists() and not icon.exists()


def test_old_context_menus_are_removed(isolated_home: Path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(isolated_home))
    old = isolated_home / "nautilus-python" / "extensions" / "laudo_menu.py"
    old.parent.mkdir(parents=True)
    old.write_text("", encoding="utf-8")
    other = old.with_name("outro.py")
    other.write_text("", encoding="utf-8")
    _remove_old_menus()
    assert not old.exists() and other.exists()


def test_windows_file_type_has_no_menu_label(monkeypatch):
    """Against a fake registry, starting from what an older version installed."""
    import contextlib
    import types

    from laudo import desktop

    base = r"Software\Classes\laudo.lau"
    old_folder_menu = r"Software\Classes\Directory\shell\laudo"
    keys: dict[str, dict[str, str]] = {
        rf"{base}\shell\open": {"": "Abrir no laudo", "Icon": "laudo.ico"},
        old_folder_menu: {"": "Abrir no laudo"},
    }

    def delete(container: dict, name: str) -> None:
        if name not in container:
            raise FileNotFoundError(name)
        del container[name]

    monkeypatch.setitem(sys.modules, "winreg", types.SimpleNamespace(
        HKEY_CURRENT_USER=None, REG_SZ=1,
        CreateKey=lambda _root, name: contextlib.nullcontext(keys.setdefault(name, {})),
        SetValueEx=lambda key, name, _r, _t, value: key.__setitem__(name or "", value),
        DeleteValue=delete,
        DeleteKey=lambda _root, name: delete(keys, name),
    ))
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(desktop, "_windows_icon", lambda: "laudo.ico")
    monkeypatch.setattr(desktop, "_notify_shell", lambda: None)

    for _ in range(2):  # upgrade, then a repeated installation
        desktop._install_windows_file_type(remove=False)
        assert keys[r"Software\Classes\.lau"] == {"": "laudo.lau"}
        assert keys[rf"{base}\shell\open\command"][""].endswith('-m laudo "%1"')
        assert keys[rf"{base}\shell\open"] == {} and old_folder_menu not in keys
    desktop._install_windows_file_type(remove=True)
    assert keys == {}


def test_desktop_quote():
    assert _desktop_quote("/usr/bin/python") == "/usr/bin/python"
    assert _desktop_quote("/a b/python") == '"/a b/python"'
    assert _desktop_quote("/a$b") == '"/a\\\\$b"'
    assert _desktop_quote("/50%") == "/50%%"
