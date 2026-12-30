import os
from pathlib import Path

import pytest


@pytest.fixture
def qapp(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.environ.get("QT_QPA_PLATFORM", "offscreen"))
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _palette(dark: bool):
    from PySide6.QtGui import QColor, QPalette

    return QPalette(QColor("#202020" if dark else "#f0f0f0"))  # Qt derives the other colors


def test_icons(qapp) -> None:
    from laudo.gui import theme

    for path in theme.ICONS_DIR.glob("*.svg"):
        assert not theme.icon(path.stem).isNull()


def test_look_of_the_system_is_kept(qapp, tmp_path: Path) -> None:
    from PySide6.QtGui import QPalette

    from laudo.gui import theme
    from laudo.gui.main_window import MainWindow
    from laudo.lau_file import LauFile

    lau = LauFile.create_folder(tmp_path / "caso")
    lau.update({"a.md": "# Título\n"})
    before, style = QPalette(qapp.palette()), qapp.style().objectName()
    qapp.setPalette(_palette(dark=False))
    window = MainWindow(lau.path)

    def heading() -> str:
        block = window.editor._entries[0].document.firstBlock()
        ranges = block.layout().formats()  # keeps the objects below alive
        char_format = ranges[0].format
        return char_format.foreground().color().name()

    try:
        window.show()
        qapp.processEvents()
        assert not qapp.styleSheet() and qapp.style().objectName() == style
        add, item = window.editor.vars_form.add_btn, window.editor.list.item(0)
        light_heading, light_icon = heading(), add.icon().cacheKey()
        assert light_icon == theme.icon("plus").cacheKey()

        qapp.setPalette(_palette(dark=True))  # the system changes its colors
        qapp.processEvents()
        assert theme.is_dark()
        assert add.icon().cacheKey() == theme.icon("plus").cacheKey() != light_icon
        assert item.icon().cacheKey() == theme.icon("vars").cacheKey()
        assert heading() != light_heading
        assert not window.editor.is_dirty()  # coloring again is not an edit
    finally:
        window.mcp_server.stop()
        window.close()
        qapp.setPalette(before)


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
