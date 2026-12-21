import os

import pytest


@pytest.fixture
def qapp(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.environ.get("QT_QPA_PLATFORM", "offscreen"))
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("dark", [False, True])
def test_theme_applies(qapp, dark: bool) -> None:
    from laudo.gui import theme

    try:
        theme.apply_theme(qapp, dark=dark)
        assert theme.colors() is (theme.DARK if dark else theme.LIGHT)
        assert "$" not in qapp.styleSheet()
        for path in theme.ICONS_DIR.glob("*.svg"):
            assert not theme.icon(path.stem).isNull()
    finally:
        qapp.setStyleSheet("")


@pytest.mark.parametrize("size", [9, 13, 18])
def test_settings_texts_are_not_cut(qapp, size: int) -> None:
    from PySide6.QtGui import QFont

    from laudo.config import Config
    from laudo.gui.settings_dialog import SettingsDialog
    from laudo.gui.theme import WrapLabel

    before = QFont(qapp.font())
    font = QFont(before)
    font.setPointSize(size)
    qapp.setFont(font)
    try:
        dialog = SettingsDialog(Config(), None)
        dialog.show()

        def check() -> None:
            for _ in range(5):
                qapp.processEvents()
            for label in dialog.findChildren(WrapLabel):
                assert label.height() >= label.heightForWidth(label.width()), label.text()

        check()
        dialog.ai_command_edit.setText("agente")  # another text
        check()
        dialog.resize(dialog.minimumSizeHint())
        check()
        dialog.close()
    finally:
        qapp.setFont(before)
