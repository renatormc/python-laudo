import os
import sys
import time
from pathlib import Path

import pytest


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.setenv("QT_QPA_PLATFORM", os.environ.get("QT_QPA_PLATFORM", "offscreen"))
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _wait(app, condition, timeout: float = 15.0) -> bool:  # type: ignore[no-untyped-def]
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if condition():
            return True
        time.sleep(0.02)
    return False


def _screen_text(widget) -> str:  # type: ignore[no-untyped-def]
    return "\n".join(widget.vt.display)


def test_runs_program_and_echoes_input(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from laudo.gui.terminal_widget import TerminalWidget

    widget = TerminalWidget()
    widget.resize(700, 300)
    finished: list[bool] = []
    widget.finished.connect(lambda: finished.append(True))
    script = "import os; print('\\x1b[31mola\\x1b[0m', os.getcwd()); print('lido:', input())"
    widget.start([sys.executable, "-c", script], tmp_path)
    assert widget.is_running()
    assert _wait(app, lambda: "ola" in _screen_text(widget))
    assert tmp_path.name in _screen_text(widget)
    widget._send("abc\r")
    assert _wait(app, lambda: bool(finished))
    assert "lido: abc" in _screen_text(widget)
    assert not widget.is_running()
    widget.grab()  # paints without errors


def test_stop_kills_program(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from laudo.gui.terminal_widget import TerminalWidget

    widget = TerminalWidget()
    widget.start([sys.executable, "-c", "import time; time.sleep(60)"], tmp_path)
    assert widget.is_running()
    widget.stop()
    assert not widget.is_running()
