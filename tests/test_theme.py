import os
from pathlib import Path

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
        theme.apply_theme(qapp, "escuro" if dark else "claro")
        assert theme.colors() is (theme.DARK if dark else theme.LIGHT)
        assert "$" not in qapp.styleSheet()
        for path in theme.ICONS_DIR.glob("*.svg"):
            assert not theme.icon(path.stem).isNull()
    finally:
        theme.apply_theme(qapp, "claro")
        qapp.setStyleSheet("")


def test_theme_changes_with_the_window_open(qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtWidgets import QDialog

    from laudo.config import Config, load_config
    from laudo.gui import theme
    from laudo.gui.main_window import MainWindow
    from laudo.gui.settings_dialog import SettingsDialog
    from laudo.lau_file import LauFile

    lau = LauFile(tmp_path / "caso.lau")
    lau.update({"a.md": "# Título\n"})
    theme.apply_theme(qapp, "claro")
    window = MainWindow(lau.path)

    def choose_dark(dialog: SettingsDialog) -> int:
        dialog.theme_combo.setCurrentIndex(dialog.theme_combo.findData("escuro"))
        dialog._save()
        return QDialog.DialogCode.Accepted

    def heading() -> str:
        block = window.editor._entries[0].document.firstBlock()
        ranges = block.layout().formats()  # keeps the objects below alive
        char_format = ranges[0].format
        return char_format.foreground().color().name()

    try:
        qapp.processEvents()
        add, before = window.editor.vars_form.add_btn, heading()
        item = window.editor.list.item(0)
        assert add.icon().cacheKey() == theme.icon("plus").cacheKey()
        window.show()  # Qt keeps the font of this moment and brings it back with a new style sheet
        window.editor.list.setCurrentRow(2)
        qapp.processEvents()
        window._apply_editor_font(Config(editor_font="Georgia", editor_font_size=17))
        for mode in ("escuro", "claro"):
            theme.apply_theme(qapp, mode)
            qapp.processEvents()
            document = window.editor._entries[0].document
            for font in (window.editor.text_page.editor.font(), document.defaultFont()):
                assert (font.family(), font.pointSize()) == ("Georgia", 17)
        monkeypatch.setattr(SettingsDialog, "exec", choose_dark)
        window._on_settings()
        assert load_config().theme == "escuro" and theme.is_dark()
        assert add.icon().cacheKey() == theme.icon("plus").cacheKey()
        assert item.icon().cacheKey() == theme.icon("vars", "muted").cacheKey()
        assert heading() != before
        assert not window.editor.is_dirty()  # coloring again is not an edit
    finally:
        window.agent_api.stop()
        window.close()
        theme.apply_theme(qapp, "claro")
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
