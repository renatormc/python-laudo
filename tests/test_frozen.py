"""Behavior of the packaged program (PyInstaller / AppImage), simulated."""

import os
import sys

import pytest

from laudo import frozen


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux loader variables")
def test_restore_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/mount/_internal")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/opt/lib")
    monkeypatch.setenv("QT_PLUGIN_PATH", "/mount/plugins")
    frozen.restore_environment()
    assert os.environ["LD_LIBRARY_PATH"] == "/opt/lib"
    assert "LD_LIBRARY_PATH_ORIG" not in os.environ and "QT_PLUGIN_PATH" not in os.environ


@pytest.mark.parametrize("packaged", [False, True])
def test_taskbar_id_only_from_source(packaged: bool, monkeypatch: pytest.MonkeyPatch):
    """With an ID of its own, the installed program had no icon in the Windows taskbar."""
    import ctypes
    from unittest.mock import MagicMock

    from laudo.gui import main_window

    windll = MagicMock()
    monkeypatch.setattr(ctypes, "windll", windll, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "frozen", packaged, raising=False)
    main_window._set_windows_app_id()
    assert windll.shell32.SetCurrentProcessExplicitAppUserModelID.called is not packaged
