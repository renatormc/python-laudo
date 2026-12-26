import io
import urllib.error
from types import SimpleNamespace

import pytest

from laudo import updates
from laudo.errors import LaudoError


def refs(*names: str) -> bytes:
    """List of references as GitHub sends it (git smart HTTP protocol)."""
    lines = "".join(f"003e{'a' * 40} {name}\n" for name in names)
    return f"001e# service=git-upload-pack\n0000015a{'a' * 40} HEAD\0multi_ack agent=git/x\n{lines}0000".encode()


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch):
    """Fake answer of GitHub: set ``.refs`` or ``.error``."""
    answer = SimpleNamespace(refs=b"", error=None)

    def urlopen(*_args, **_kwargs):
        if answer.error:
            raise answer.error
        return io.BytesIO(answer.refs)

    monkeypatch.setattr(updates.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(updates, "current_version", lambda: "0.6.0")
    return answer


@pytest.mark.parametrize("new, old, expected", [
    ("0.10.0", "0.9.0", True), ("1.0", "0.9.9", True), ("0.6.0", "0.6.0", False), ("0.6", "0.6.0", False),
    ("0.5.9", "0.6.0", False), ("abc", "0.6.0", False),
])
def test_is_newer(new: str, old: str, expected: bool):
    assert updates.is_newer(new, old) is expected


@pytest.mark.parametrize("names, expected", [
    (("refs/heads/main", "refs/tags/v0.10.0", "refs/tags/v0.10.0^{}", "refs/tags/v0.9.0"), "0.10.0"),
    (("refs/tags/v0.6.0",), None),
    (("refs/heads/v9.0", "refs/tags/v9.0-beta", "refs/tags/teste"), None),
    ((), None),
])
def test_check(github, names: tuple[str, ...], expected: str | None):
    github.refs = refs(*names)
    assert updates.check() == expected


def test_check_offline(github):
    github.error = urllib.error.URLError("sem rede")
    with pytest.raises(LaudoError, match="sem rede"):
        updates.check()


def test_window_tells_about_updates(github, monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    widgets = pytest.importorskip("PySide6.QtWidgets")
    from laudo.gui.main_window import MainWindow

    app = widgets.QApplication.instance() or widgets.QApplication([])
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))  # the default folder: does not offer to create a laudo
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    window = MainWindow()

    def check() -> str:
        window._on_check_updates()
        window._pool.waitForDone(5000)
        app.processEvents()
        [box] = [b for b in window.findChildren(widgets.QMessageBox) if b.isVisible()]
        text = box.text()
        box.close()
        app.processEvents()
        assert window.update_action.isEnabled() and not window._workers
        return text

    try:
        github.refs = refs("refs/tags/v0.7.0")
        assert updates.install_command("0.7.0") in check()
        github.refs = refs("refs/tags/v0.6.0")
        assert "mais recente" in check()
        github.error = urllib.error.URLError("sem rede")
        assert "sem rede" in check()
    finally:
        window.close()
