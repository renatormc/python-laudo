import sys
import urllib.error
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from laudo import updates
from laudo.config import Config
from laudo.errors import LaudoError


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch):
    """Fake answer of GitHub: set ``.url`` (where latest redirects to) or ``.error``."""
    import contextlib

    answer = SimpleNamespace(url="", error=None)

    def urlopen(*_args, **_kwargs):
        if answer.error:
            raise answer.error
        return contextlib.nullcontext(answer)

    monkeypatch.setattr(updates.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(updates, "current_version", lambda: "0.6.0")
    return answer


@pytest.mark.parametrize("new, old, expected", [
    ("0.10.0", "0.9.0", True), ("v1.0", "0.9.9", True), ("0.6.0", "0.6.0", False), ("0.6", "0.6.0", False),
    ("0.5.9", "0.6.0", False), ("abc", "0.6.0", False),
])
def test_is_newer(new: str, old: str, expected: bool):
    assert updates.is_newer(new, old) is expected


def test_check(github):
    base = "https://github.com/renatormc/python-laudo/releases"
    for url, expected in ((f"{base}/tag/v0.7.0", "0.7.0"), (f"{base}/tag/v0.6.0", None), (base, None)):
        github.url = url
        assert updates.check() == expected


def test_check_offline(github, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    github.error = urllib.error.URLError("sem rede")
    with pytest.raises(LaudoError, match="sem rede"):
        updates.check()
    assert updates.automatic_check_due()  # not counted: tries again next time


def test_automatic_check_once_a_day(github, monkeypatch):
    assert not updates.automatic_check_due()  # running from source
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert updates.automatic_check_due()
    assert not updates.automatic_check_due(Config(check_updates=False))
    updates.check()
    assert not updates.automatic_check_due()
    updates.ignore_version("0.7.0")
    assert updates.is_ignored("0.7.0") and not updates.automatic_check_due()
    updates._save_state(verificado=(datetime.now() - timedelta(days=2)).isoformat())
    assert updates.automatic_check_due()


def test_window_tells_about_updates(github, monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    widgets = pytest.importorskip("PySide6.QtWidgets")
    from laudo.gui.main_window import MainWindow

    app = widgets.QApplication.instance() or widgets.QApplication([])
    monkeypatch.chdir(tmp_path)
    window = MainWindow()

    def check(automatic: bool) -> list[str]:
        window._check_updates(automatic)
        window._pool.waitForDone(5000)
        app.processEvents()
        boxes = [b for b in window.findChildren(widgets.QMessageBox) if b.isVisible()]
        texts = [b.text() for b in boxes]
        for box in boxes:
            box.close()
        app.processEvents()
        assert window.update_action.isEnabled() and not window._workers
        return texts

    try:
        github.url = "https://github.com/x/releases/tag/v0.7.0"
        assert "0.7.0" in check(automatic=True)[0]
        updates.ignore_version("0.7.0")
        assert check(automatic=True) == []
        assert "0.7.0" in check(automatic=False)[0]
        github.error = urllib.error.URLError("sem rede")
        assert check(automatic=True) == []
        assert "sem rede" in check(automatic=False)[0]
    finally:
        window.close()
