"""Behavior of the packaged program (PyInstaller / AppImage), simulated."""

import os
import sys
from pathlib import Path

import pytest

from laudo import frozen


@pytest.fixture
def appimage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    mount = tmp_path / "mount"
    exe = mount / "usr" / "lib" / "laudo" / "laudo"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    image = tmp_path / "laudo.AppImage"
    image.write_text("")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setenv("APPDIR", str(mount))
    monkeypatch.setenv("APPIMAGE", str(image))
    return image


def test_gui_command_from_source():
    assert frozen.gui_command()[1:] == ["-m", "laudo"]


def test_gui_command_uses_the_appimage_file(appimage: Path):
    assert frozen.gui_command() == [str(appimage)]


def test_appimage_variables_of_another_program_are_ignored(appimage: Path, tmp_path: Path, monkeypatch):
    monkeypatch.setenv("APPDIR", str(tmp_path / "terminal"))
    assert frozen.executable() == Path(sys.executable)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux loader variables")
def test_restore_environment(appimage: Path, monkeypatch):
    monkeypatch.setenv("LD_LIBRARY_PATH", "/mount/_internal")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/opt/lib")
    monkeypatch.setenv("QT_PLUGIN_PATH", "/mount/plugins")
    frozen.restore_environment()
    assert os.environ["LD_LIBRARY_PATH"] == "/opt/lib"
    assert "LD_LIBRARY_PATH_ORIG" not in os.environ and "QT_PLUGIN_PATH" not in os.environ
