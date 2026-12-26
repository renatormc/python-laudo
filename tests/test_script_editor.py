from pathlib import Path

import pytest

from laudo.lau_file import LauFile


@pytest.fixture
def qapp(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_indentation(qapp) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from laudo.gui.script_editor import ScriptEdit

    editor = ScriptEdit()
    QTest.keyClicks(editor, "if x:")
    QTest.keyClick(editor, Qt.Key.Key_Return)
    QTest.keyClicks(editor, "a")
    QTest.keyClick(editor, Qt.Key.Key_Return)
    QTest.keyClicks(editor, "b")
    assert editor.toPlainText() == "if x:\n    a\n    b"
    editor.selectAll()
    QTest.keyClick(editor, Qt.Key.Key_Tab)
    assert editor.toPlainText() == "    if x:\n        a\n        b"
    QTest.keyClick(editor, Qt.Key.Key_Backtab)
    QTest.keyClick(editor, Qt.Key.Key_Backtab)
    assert editor.toPlainText() == "if x:\na\nb"
    editor.undo()
    assert editor.toPlainText() == "if x:\n    a\n    b"


def test_highlighter(qapp) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtGui import QTextDocument

    from laudo.gui.script_editor import PythonHighlighter

    document = QTextDocument()
    document.setPlainText('x = "a # b"  # "nota"\n"""um\nif 1\n""" ; if\n')
    highlighter = PythonHighlighter(document)
    highlighter.rehighlight()

    def color(line: int, column: int) -> str:
        for r in document.findBlockByNumber(line).layout().formats():
            if r.start <= column < r.start + r.length:
                return r.format.foreground().color().name()
        return ""

    string, comment, word = "#2e7d32", "#757575", "#6a1b9a"
    assert color(0, 7) == string and color(0, 15) == comment and color(0, 0) == ""
    assert color(1, 4) == string and color(2, 0) == string and color(3, 0) == string and color(3, 6) == word


def test_scripts_in_the_window(qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtWidgets import QInputDialog, QMessageBox

    from laudo.gui import project_editor
    from laudo.gui.main_window import MainWindow

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(QMessageBox, "question", lambda *_a: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(project_editor.QFile, "moveToTrash", lambda _p: True)
    store = LauFile.create_folder(tmp_path / "caso")
    store.update({"z.md": "z"})
    window = MainWindow(store.folder)
    editor = window.editor

    def rows() -> list[str]:
        return [editor.list.item(i).text() for i in range(editor.list.count())]

    try:
        assert rows() == ["Variáveis", "TEXTOS", "z"]
        monkeypatch.setattr(QInputDialog, "getText", lambda *_a, text="": ("importar", True))
        window.new_script_action.trigger()  # the extension is optional
        assert rows() == ["Variáveis", "TEXTOS", "z", "SCRIPTS", "importar.py"]
        assert editor.pages.currentWidget() is editor.script_page and "variaveis.json" in editor.script_page.editor.toPlainText()

        monkeypatch.setattr(QInputDialog, "getText", lambda *_a, text="": ("util.py", True))
        editor.new_script()
        assert editor.current_text() == "util.py" and rows()[-2:] == ["importar.py", "util.py"]
        editor.script_page.editor.selectAll()
        editor.script_page.editor.insertPlainText("A = 1")
        assert rows()[-1] == "util.py *" and window._save()
        assert store.read_scripts()["util.py"] == b"A = 1"

        monkeypatch.setattr(QInputDialog, "getText", lambda *_a, text="": ("ajuda.py", True))
        editor.rename_text()
        assert rows()[-2:] == ["ajuda.py", "importar.py"]
        assert editor.current_text() == "ajuda.py" and store.read_scripts()["ajuda.py"] == b"A = 1"
        editor.delete_text()
        assert list(store.read_scripts()) == ["importar.py"]

        (store.data_dir / "importar.py").write_text("# de fora\n", encoding="utf-8")
        editor.reload_from_disk()
        editor.open_text("importar.py")
        assert editor.script_page.editor.toPlainText() == "# de fora\n"

        store.update({"z.md": None})
        editor.reload_from_disk()
        assert rows() == ["Variáveis", "TEXTOS", "nenhum texto — clique em +", "SCRIPTS", "importar.py"]
        assert editor.current_text() == "importar.py"
    finally:
        window.close()


def test_window_hides_the_files_of_the_previous_version(qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    from laudo.gui.main_window import MainWindow

    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "caso"
    (folder / "laudo").mkdir(parents=True)
    (folder / "laudo/legendas.json").write_text("{}")
    (folder / "a.md").write_text("a")
    (folder / "preprocess.py").write_text("1")
    notices: list[str] = []
    monkeypatch.setattr(MainWindow, "_notify", lambda _w, _t, text: notices.append(text))
    window = MainWindow(folder)
    try:
        assert window._project_path == folder and [p.name for p in folder.iterdir()] == [".laudo"]
        assert window.editor.text_names() == ["a.md"] and ".laudo/variaveis.json" in notices[0] and "não roda mais" in notices[0]
        window._open_path(folder / ".laudo")  # chosen by mistake
        assert window._project_path == folder and len(notices) == 1
    finally:
        window.close()
