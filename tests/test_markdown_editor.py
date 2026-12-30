import os
from pathlib import Path

import pytest
from docx import Document
from PIL import Image

from laudo import db
from laudo.core import _replace_pos_vars


@pytest.fixture
def qapp(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.environ.get("QT_QPA_PLATFORM", "offscreen"))
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def edit(qapp):
    from laudo.gui.markdown_editor import MarkdownEdit

    return MarkdownEdit()


def _cursor_at(edit, block: int, column: int = 0) -> None:
    from PySide6.QtGui import QTextCursor

    cursor = QTextCursor(edit.document().findBlockByNumber(block))
    cursor.movePosition(QTextCursor.MoveOperation.Right, n=column)
    edit.setTextCursor(cursor)


def test_insert_line_goes_below_text_or_replaces_blank(edit):
    edit.setPlainText("Texto\n\nFim")
    _cursor_at(edit, 0, 2)
    edit.insert_line("image(sala)")
    assert edit.toPlainText() == "Texto\nimage(sala)\n\nFim"
    _cursor_at(edit, 2)
    edit.insert_line("table(Valores)")
    assert edit.toPlainText() == "Texto\nimage(sala)\ntable(Valores)\nFim"
    # every inserted macro is recognized by the generator (alone on its line)
    assert _replace_pos_vars(edit.toPlainText())[1] == 2


def test_insert_line_is_one_undo_step(edit):
    edit.setPlainText("Texto")
    _cursor_at(edit, 0)
    edit.insert_line("image(sala)")
    edit.undo()
    assert edit.toPlainText() == "Texto"


def test_formatting(edit):
    from PySide6.QtGui import QTextCursor

    edit.setPlainText("## antigo\n- item\ntexto")
    cursor = edit.textCursor()
    cursor.setPosition(0)
    cursor.movePosition(QTextCursor.MoveOperation.End, QTextCursor.MoveMode.KeepAnchor)
    edit.setTextCursor(cursor)
    edit.set_line_prefix("# ")
    assert edit.toPlainText() == "# antigo\n# item\n# texto"
    edit.set_line_prefix("")
    assert edit.toPlainText() == "antigo\nitem\ntexto"

    edit.setPlainText("-5 graus")
    _cursor_at(edit, 0)
    edit.set_line_prefix("- ")
    assert edit.toPlainText() == "- -5 graus"

    edit.setPlainText("palavra")
    cursor = edit.textCursor()
    cursor.setPosition(0)
    cursor.movePosition(QTextCursor.MoveOperation.EndOfWord, QTextCursor.MoveMode.KeepAnchor)
    edit.setTextCursor(cursor)
    edit.wrap_selection("**")
    assert edit.toPlainText() == "**palavra**"


def _project_with_pics(tmp_path: Path) -> Path:
    fotos = tmp_path / "fotos"
    (fotos / "local").mkdir(parents=True)
    Image.new("RGB", (10, 10)).save(fotos / "porta.jpg")
    Image.new("RGB", (10, 10)).save(fotos / "local" / "sala.jpg")
    Image.new("RGB", (10, 10)).save(fotos / "local" / "cozinha.jpg")
    db.set_captions([("sala", "Vista da sala")], tmp_path)
    return tmp_path


def test_load_pics(tmp_path: Path):
    from laudo.gui.markdown_editor import PicItem, load_pics

    project = _project_with_pics(tmp_path)
    assert load_pics(project) == [
        PicItem("porta", ""),
        PicItem("cozinha", "local"),
        PicItem("sala", "local", "Vista da sala"),
    ]
    assert not (project / ".laudo" / "thumbs").exists()  # no thumbnails generated
    assert load_pics(tmp_path / "vazio") == []


def test_load_tables(tmp_path: Path):
    from laudo.globals.table_func import create_tables_file
    from laudo.gui.markdown_editor import load_tables

    titles, reason = load_tables(tmp_path)
    assert titles == [] and "não existe" in (reason or "")
    Document().save(str(tmp_path / "tabelas.docx"))
    assert "nenhuma tabela com título" in (load_tables(tmp_path)[1] or "")
    create_tables_file(tmp_path / "tabelas.docx", None)
    assert load_tables(tmp_path) == (["Exemplo"], None)


def _actions(menu) -> dict[str, object]:
    """Menu text -> action, recursively flattened with ' > '.

    Submenus are found among the menu's children: QAction.menu() hands the wrapper's
    ownership to Python in PySide6, which deletes menus and actions when collected.
    """
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMenu

    submenus = {sub.title(): sub for sub in menu.findChildren(QMenu, options=Qt.FindChildOption.FindDirectChildrenOnly)}
    out: dict[str, object] = {}
    for action in menu.actions():
        if action.isSeparator():
            continue
        sub = submenus.get(action.text())
        if sub is not None:
            for key, value in _actions(sub).items():
                out[f"{action.text()} > {key}"] = value
        else:
            out[action.text()] = action
    return out


def test_insert_menus(edit, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from PySide6.QtWidgets import QInputDialog, QMenu

    from laudo.globals.table_func import create_tables_file
    from laudo.gui.markdown_editor import InsertSources, load_pics, load_tables

    project = _project_with_pics(tmp_path)
    create_tables_file(project / "tabelas.docx", None)
    edit.sources = InsertSources(
        pics=lambda: load_pics(project), tables=lambda: load_tables(project), variables=lambda: ["requisitante"],
    )
    menu = QMenu()
    edit.add_insert_menus(menu)
    actions = _actions(menu)
    assert "Inserir &imagem > local > sala — Vista da sala" in actions
    assert "Inserir &grupo de imagens > local (2 fotos)" in actions

    edit.setPlainText("")
    actions["Inserir &imagem > porta"].trigger()
    monkeypatch.setattr(QInputDialog, "getInt", lambda *a, **k: (3, True))
    actions["Inserir &grupo de imagens > local (2 fotos)"].trigger()
    actions["Inserir &tabela > Exemplo"].trigger()
    assert edit.toPlainText() == "image(porta)\nimage_group(local, 3)\ntable(Exemplo)"

    edit.setPlainText("Ver ")
    _cursor_at(edit, 0, 4)
    actions["&Citar foto > local > sala — Vista da sala"].trigger()
    edit.insert_inline(" e ")
    actions["Inserir &variável > requisitante"].trigger()
    assert edit.toPlainText() == "Ver ${sala} e {{ requisitante }}"


def test_insert_menus_placeholders(edit):
    from PySide6.QtWidgets import QMenu

    menu = QMenu()
    edit.add_insert_menus(menu)
    actions = _actions(menu)
    assert not actions["Inserir &imagem > nenhuma foto no laudo"].isEnabled()
    assert not actions["Inserir &variável > nenhuma variável no laudo"].isEnabled()


def test_editor_font_applied_in_window_and_settings_dialog(qapp, tmp_path: Path):
    from PySide6.QtGui import QFontDatabase

    from laudo.config import Config, load_config, save_config
    from laudo.gui.main_window import MainWindow
    from laudo.gui.project_editor import editor_font
    from laudo.gui.settings_dialog import SettingsDialog
    from laudo.lau_file import LauFile

    LauFile(tmp_path).update({"a.md": "Texto A\n", "b.md": "Texto B\n"})

    # Opening SettingsDialog with defaults and saving without touching font keeps defaults
    dlg = SettingsDialog(Config(), tmp_path)
    dlg._save()
    assert load_config() == Config()

    families = [f for f in QFontDatabase.families() if f != dlg.font_combo.currentText()]
    chosen_family = families[0] if families else "Georgia"

    # Changing font family and size in SettingsDialog saves them; reset button restores defaults
    dlg = SettingsDialog(Config(), tmp_path)
    assert not dlg.font_reset_btn.isEnabled()
    if families:
        dlg.font_combo.setCurrentFont(editor_font(Config(editor_font=chosen_family)))
    else:
        dlg.font_combo.setEditText(chosen_family)
    dlg.font_size_spin.setValue(16)
    assert dlg.font_reset_btn.isEnabled()
    dlg._save()
    saved = load_config()
    assert saved.editor_font == chosen_family
    assert saved.editor_font_size == 16

    dlg2 = SettingsDialog(saved, tmp_path)
    assert dlg2.font_reset_btn.isEnabled()
    dlg2._reset_font()
    assert not dlg2.font_reset_btn.isEnabled()
    dlg2._save()
    assert load_config() == Config()

    # MainWindow loads configured font on startup and updates open documents live
    save_config(Config(editor_font=chosen_family, editor_font_size=17))
    LauFile.create_folder(tmp_path / "caso")
    window = MainWindow(tmp_path / "caso")
    try:
        assert window.editor.text_page.editor.font().pointSize() == 17
        for entry in window.editor._entries:
            assert entry.document.defaultFont().pointSize() == 17

        window._apply_editor_font(Config(editor_font=chosen_family, editor_font_size=13))
        assert window.editor.text_page.editor.font().pointSize() == 13
        for entry in window.editor._entries:
            assert entry.document.defaultFont().pointSize() == 13
    finally:
        window.mcp_server.stop()
        window.close()
