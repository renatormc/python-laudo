import os
import sys
import json
import zipfile
import time
from pathlib import Path

import pytest
from PIL import Image

from laudo.config import Config, save_config
from laudo.lau_file import LauFile, ProjectFileError, context_folder
from laudo.variables import Variable
from laudo.project_files import (
    copy_model_to_project,
    existing_model_files,
    list_templates,
    markdown_name_error,
    model_files,
    model_text_names,
    read_variables,
    read_template_name,
    save_project_as_model,
    text_variable,
    variable_name_error,
    write_variables,
)


def test_variables_are_written_as_typed_json(tmp_path: Path):
    write_variables(tmp_path, {"n": Variable("inteiro", 2, "colunas"), "d": Variable("data", "")})
    text = LauFile(tmp_path).read_text("variaveis.json") or ""
    assert json.loads(text) == {
        "n": {"tipo": "inteiro", "valor": 2, "descricao": "colunas"}, "d": {"tipo": "data", "valor": ""},
    }
    assert read_variables(tmp_path) == {"n": Variable("inteiro", 2, "colunas"), "d": Variable("data", "")}


def test_context_txt_is_converted(tmp_path: Path):
    path = tmp_path / "caso.lau"
    old = "# cabeçalho\n\n# código do caso\ncod = 007\nvazia =\n"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("context.txt", old)
    expected = {"cod": Variable("texto", "007", "código do caso"), "vazia": Variable()}
    assert read_variables(path) == expected
    LauFile(path).update({"a.md": "x"})  # any write converts the file, keeping the original
    with zipfile.ZipFile(path) as zf:
        assert sorted(zf.namelist()) == ["a.md", "laudo/antigo/context.txt", "variaveis.json"]
    assert read_variables(path) == expected
    assert LauFile(path).read_state("laudo/antigo/") == {"context.txt": old.encode()}
    LauFile(path).update({"a.md": "y"})
    assert list(LauFile(path).read_state("laudo/antigo/")) == ["context.txt"]
    assert not (tmp_path / ".laudo").exists()


def test_variable_name_error():
    assert variable_name_error("data_pericia") is None
    assert variable_name_error("introdução") is None
    assert variable_name_error("") is not None
    assert variable_name_error("1abc") is not None
    assert variable_name_error("pics") is not None


def test_markdown_name_error():
    names = ["exame local.md"]
    assert markdown_name_error(names, "conclusao") is None
    assert "Já existe" in (markdown_name_error(names, "Exame Local") or "")
    assert "exame_local" in (markdown_name_error(names, "exame_local") or "")
    assert markdown_name_error(names, "a/b") is not None
    assert markdown_name_error(names, "2026") is not None
    assert markdown_name_error(names, "exame_local", "exame local.md") is None
    assert ".md" not in (markdown_name_error(names, "exame local") or "")
    assert text_variable("exame local.md") == "exame_local"


def test_context_folder(tmp_path: Path):
    assert context_folder(tmp_path) == tmp_path
    (tmp_path / "context").mkdir()
    assert context_folder(tmp_path) == tmp_path / "context"


def _setup_models(tmp_path: Path) -> Path:
    templates = tmp_path / "modelos"
    model = templates / "local"
    model.mkdir(parents=True)
    (model / "template.docx").write_bytes(b"docx")
    (model / "laudo.md").write_text("texto do modelo", encoding="utf-8")
    (model / "context.txt").write_text("a = 1\n", encoding="utf-8")
    (templates / "vazio").mkdir()
    save_config(Config(templates_folder=str(templates)))
    return templates


def test_models_need_templates_folder():
    with pytest.raises(ProjectFileError, match="não configurada"):
        list_templates()


def test_copy_model_to_project(tmp_path: Path):
    _setup_models(tmp_path)
    assert list_templates() == ["local", "vazio"]
    assert model_files("local") == ["laudo.md", "variaveis.json"]

    project = tmp_path / "caso"
    project.mkdir()
    store = LauFile(project)
    store.update({"laudo.md": "meu texto"})
    (tmp_path / "modelos" / "local" / "dados.json").write_text("[]", encoding="utf-8")
    assert existing_model_files("local", project) == ["laudo.md"]
    assert copy_model_to_project("local", project, overwrite=False) == ["dados.json", "variaveis.json"]
    assert store.read_text("laudo.md") == "meu texto"
    assert read_template_name(project) == "local"
    assert store.read_text("dados.json") == "[]"

    copy_model_to_project("local", project)
    assert store.read_text("laudo.md") == "texto do modelo"
    assert not (project / "template.docx").exists() and not (project / "laudo.md").exists()


def test_save_project_as_model(tmp_path: Path):
    templates = _setup_models(tmp_path)
    project = tmp_path / "caso"
    project.mkdir()
    LauFile(project).update({"novo.md": "novo", "context.txt": "b = 2\n"})
    (project / "dados.json").write_text("{}", encoding="utf-8")

    assert save_project_as_model(project, "outro") == ["novo.md", "variaveis.json"]
    assert LauFile(templates / "outro").read_text("novo.md") == "novo"
    assert not (templates / "outro" / "dados.json").exists()
    assert model_files("outro") == ["novo.md", "variaveis.json"]
    assert model_text_names("outro") == ["novo.md", "variaveis.json"]
    assert model_text_names("inexistente") == []

    # a shared model that still has loose files stays that way
    save_project_as_model(project, "local")
    assert (templates / "local" / "novo.md").read_text(encoding="utf-8") == "novo"
    assert (templates / "local" / "laudo.md").is_file()
    assert not (templates / "local" / "context.zip").exists()

    with pytest.raises(ProjectFileError, match="inválido"):
        save_project_as_model(project, "../fora")


def test_copy_model_files(tmp_path: Path):
    _setup_models(tmp_path)
    project = tmp_path / "caso.lau"
    LauFile(project).create()
    copy_model_to_project("local", project)
    assert LauFile(project).read_text("laudo.md") == "texto do modelo"


@pytest.fixture
def qapp(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.environ.get("QT_QPA_PLATFORM", "offscreen"))
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_project_editor_edits_files(tmp_path: Path, qapp):
    from laudo.gui.project_editor import ProjectEditor

    store = LauFile(tmp_path)
    store.update({"context.txt": "# vars\nautor = Fulano\n", "b.md": "texto b\n", "a.md": "texto a\n"})

    editor = ProjectEditor()
    editor.load(tmp_path)
    qapp.processEvents()
    assert not editor.is_dirty()
    assert editor.text_names() == ["a.md", "b.md"]
    assert editor.text_page.title.text() == "a"  # the extension is internal
    assert [editor.list.item(i).text() for i in (2, 3)] == ["a", "b"]
    assert editor.vars_form.names() == ["autor"]

    editor.text_page.editor.appendPlainText("mais")
    editor.vars_form.add_row("titulo", Variable("texto", "Exame"))
    assert editor.modified_files() == ["variaveis.json", "a.md"]

    assert editor.save_all() == ["variaveis.json", "a.md"]
    assert not editor.is_dirty()
    assert store.read_text("a.md") == "texto a\n\nmais"
    assert store.read_text("b.md") == "texto b\n"
    assert read_variables(tmp_path) == {
        "autor": Variable("texto", "Fulano", "vars"), "titulo": Variable("texto", "Exame"),
    }

    editor.vars_form.add_row("1x", Variable("texto", "y"))
    with pytest.raises(ProjectFileError):
        editor.save_all()


def _wait(qapp, condition) -> None:
    end = time.monotonic() + 10
    while not condition() and time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.01)
    assert condition()


def test_project_editor_follows_disk(tmp_path: Path, qapp):
    from laudo.gui.project_editor import ProjectEditor

    store = LauFile(tmp_path)
    store.update({"a.md": "v1"})
    editor = ProjectEditor()
    editor.load(tmp_path)

    # through the real file watcher, twice: replacing the zip must not drop it from the watcher
    store.update({"a.md": "v2", "novo.md": "x", "context.txt": "k = v\n"})
    _wait(qapp, lambda: editor.text_names() == ["a.md", "novo.md"])
    assert editor._entries[0].document.toPlainText() == "v2"
    assert editor.vars_form.names() == ["k"]
    assert not editor.is_dirty()
    store.update({"novo.md": None})
    _wait(qapp, lambda: editor.text_names() == ["a.md"])

    editor.text_page.editor.setPlainText("descartar")
    editor._entries[0].document.setModified(True)
    editor.reload_from_disk(discard=True)
    assert editor._entries[0].document.toPlainText() == "v2" and not editor.is_dirty()


def test_project_editor_follows_ai_session(tmp_path: Path, qapp):
    from laudo.ai import prepare_session, work_dir
    from laudo.gui.project_editor import ProjectEditor

    store = LauFile(tmp_path)
    store.update({"a.md": "v1"})
    editor = ProjectEditor()
    editor.load(tmp_path)
    prepare_session(tmp_path, config=Config(ai_command=f'"{sys.executable}" {{prompt}}'))
    editor.reload_from_disk()
    work = work_dir(tmp_path) / "a.md"

    work.write_text("da IA", encoding="utf-8")
    _wait(qapp, lambda: editor._entries[0].document.toPlainText() == "da IA")
    assert store.read_text("a.md") == "da IA"

    editor.text_page.editor.appendPlainText("do perito")
    editor.save_all()
    assert work.read_text(encoding="utf-8") == "da IA\ndo perito"


def test_project_editor_new_rename_delete(tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch):
    from PySide6.QtWidgets import QMessageBox

    from laudo.gui.project_editor import ProjectEditor

    store = LauFile(tmp_path)
    store.update({"a.md": "x"})
    editor = ProjectEditor()
    editor.load(tmp_path)

    monkeypatch.setattr(editor, "_ask_name", lambda *_a: "b.md")
    editor.new_text()
    assert store.text_names() == ["a.md", "b.md"] and editor.current_text() == "b.md"
    monkeypatch.setattr(editor, "_ask_name", lambda *_a: "c d.md")
    editor.rename_text()
    assert store.text_names() == ["a.md", "c d.md"] and editor.current_text() == "c d.md"

    monkeypatch.setattr(QMessageBox, "question", lambda *_a: QMessageBox.StandardButton.Yes)
    trashed: list[tuple[str, bytes]] = []
    monkeypatch.setattr(editor, "_copy_to_trash", lambda name, data: trashed.append((name, data)) or True)
    editor.delete_text()
    assert store.text_names() == ["a.md"] == editor.text_names()
    assert trashed == [("c d.md", b"")]


def test_window_documents_open_from_the_zip(tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch):
    from docx import Document
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QMessageBox

    from laudo.gui.main_window import MainWindow

    Document().save(str(tmp_path / "template.docx"))
    lau = LauFile(tmp_path / "caso.lau")
    lau.create()
    opened: list[Path] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(Path(url.toLocalFile())) or True)
    monkeypatch.setattr(QMessageBox, "question", lambda *_a: QMessageBox.StandardButton.Yes)
    window = MainWindow(lau.path)
    try:
        window._on_edit_tables()  # does not exist yet: created inside context.zip
        window._on_edit_template()
        assert [p.name for p in opened] == ["tabelas.docx", "template.docx"]
        assert all(p.parent == lau.documents_dir for p in opened)
        assert not (tmp_path / "tabelas.docx").exists() and not (tmp_path / "template.docx").exists()

        # what is saved in Word reaches the zip through the watcher
        doc = Document(str(opened[1]))
        doc.add_paragraph("editado no Word")
        doc.save(str(opened[1]))
        expected = opened[1].read_bytes()

        def in_zip() -> bytes:
            import zipfile

            with zipfile.ZipFile(lau.path) as zf:
                return zf.read("template.docx")

        _wait(qapp, lambda: in_zip() == expected)
    finally:
        window.agent_api.stop()
        window.close()


def test_window_opens_lau_files(tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch):
    from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

    from laudo.gui.main_window import MainWindow

    yes, asked, errors = QMessageBox.StandardButton.Yes, [], []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: asked.append(a[2]) or yes)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a: errors.append(a[2]))
    monkeypatch.setattr(QMessageBox, "information", lambda *a: errors.append(a[2]))
    empty = tmp_path / "vazia"
    empty.mkdir()
    (empty / "LEIAME.md").write_text("nada a ver", encoding="utf-8")
    monkeypatch.chdir(empty)
    window = MainWindow()  # started from the applications menu: opens nothing, asks nothing
    try:
        assert window._project_path is None and asked == [] and not window.editor.isEnabled()
        window._on_gen()
        assert "Nenhum laudo aberto" in errors.pop()

        # new file, next to its photos
        case = tmp_path / "caso"
        (case / "fotos").mkdir(parents=True)
        Image.new("RGB", (10, 10)).save(case / "fotos" / "sala.png")
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a, **_k: (str(case / "a"), ""))
        window._on_new_lau()
        assert window._project_path == case / "a.lau" and window.editor.isEnabled()
        assert [p.refname for p in window.editor.text_page.editor.sources.pics()] == ["sala"]
        assert "a.lau" in window.windowTitle()
        assert "Movê-las" in asked[-1] and LauFile(case / "a.lau").has_photos_inside()
        assert not (case / "fotos").exists()
        window._on_new_lau()  # never overwrites
        assert "Já existe" in errors.pop()

        # several files in the folder: asks which one
        LauFile(case / "b.lau").create()
        LauFile(case / "b.lau").update({"b.md": "B", "dados.json": "{}"})
        monkeypatch.setattr(QInputDialog, "getItem", lambda *_a: ("b.lau", True))
        window._open_path(case)
        assert window.editor.text_names() == ["b.md", "dados.json"]

        # moved while open: saving must not create another, incomplete, file
        window.editor.text_page.editor.setPlainText("mudou")
        window.editor._entries[0].document.setModified(True)
        (case / "b.lau").rename(tmp_path / "b.lau")
        with pytest.raises(ProjectFileError, match="não existe mais"):
            window.editor.save_all()
        assert window.editor.is_dirty() and not (case / "b.lau").exists()

        # older project: converted after asking
        old = tmp_path / "antigo"
        old.mkdir()
        (old / "laudo.md").write_text("texto", encoding="utf-8")
        (old / "fotos").mkdir()
        Image.new("RGB", (10, 10)).save(old / "fotos" / "sala.png")
        window._open_path(old)
        assert "formato antigo" in asked[-2] and "Movê-las" in asked[-1]
        assert LauFile(old / "antigo.lau").has_photos_inside() and not (old / "fotos").exists()
        assert window._project_path == old / "antigo.lau" and window.editor.text_names() == ["laudo.md"]
        assert not (old / "laudo.md").exists()

        (tmp_path / "ruim.lau").write_bytes(b"x")
        window._open_path(tmp_path / "ruim.lau")
        assert "ruim.lau" in errors.pop() and window._project_path is None
    finally:
        window.agent_api.stop()
        window.close()


def test_variables_form_types(qapp):
    from laudo.gui.variables_form import VariablesForm

    form = VariablesForm()
    form.set_variables({"pessoas": Variable("texto", "Ana, Rui", "quem estava"), "n": Variable("texto", "2")})
    pessoas, n = form._rows
    pessoas.set_kind("lista")
    n.set_kind("inteiro")
    ok = form.add_row("ok")
    ok.set_kind("logico")
    ok.bool_combo.setCurrentText("Sim")
    form.add_row("quando", Variable("data", ""))
    form.add_row()  # blank rows are ignored
    assert form.variables() == {
        "pessoas": Variable("lista", ["Ana", "Rui"], "quem estava"),
        "n": Variable("inteiro", 2),
        "ok": Variable("logico", True),
        "quando": Variable("data", ""),
    }
    assert pessoas.multi_edit.isVisibleTo(pessoas) and not pessoas.line_edit.isVisibleTo(pessoas)
    pessoas.set_kind("texto")
    assert pessoas.variable().value == "Ana, Rui"
    n.line_edit.setText("dois")
    with pytest.raises(ProjectFileError, match="n: Não é um número inteiro"):
        form.variables()


def test_variables_form_modes(qapp):
    from laudo.gui.variables_form import VariablesForm

    form = VariablesForm()
    form.set_variables({"n": Variable("inteiro", 2, "quantos")})
    row = form._rows[0]

    def shown() -> list[bool]:
        widgets = (row.name_label, row.line_edit, row.note, row.name_edit, row.kind_combo, form.add_btn)
        return [w.isVisibleTo(form) for w in widgets]

    assert form.fill_btn.isChecked() and shown() == [True, True, True, False, False, False]
    row.line_edit.setText("3")
    form.edit_btn.click()
    assert shown() == [False, True, True, True, True, True]
    row.name_edit.setText("total")
    blank = form.add_row()
    form.fill_btn.click()
    assert shown() == [True, True, True, False, False, False]
    assert row.name_label.text() == "total" and not blank.isVisibleTo(form)
    assert form.variables() == {"total": Variable("inteiro", 3, "quantos")}

    row.name_edit.setText("1x")  # a wrong name can only be fixed in the edit mode
    with pytest.raises(ProjectFileError):
        form.variables()
    assert form.edit_btn.isChecked() and row.name_edit.isVisibleTo(form)


def test_window_leaves_only_the_lau_file(tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch):
    from docx import Document
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    from laudo.gui.main_window import MainWindow

    lau = LauFile(tmp_path / "caso.lau")
    docx = tmp_path / "x.docx"
    Document().save(str(docx))
    lau.update({"a.md": "x", "template.docx": docx.read_bytes()})
    docx.unlink()
    old = tmp_path / ".laudo" / "contexto-antigo" / "context.txt"
    old.parent.mkdir(parents=True)
    old.write_text("a = 1", encoding="utf-8")
    opened: list[Path] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(Path(QUrl.toLocalFile(url))) or True)
    window = MainWindow(lau.path)
    assert [p.name for p in tmp_path.iterdir()] == ["caso.lau"]
    window._on_edit_template()
    assert opened == [lau.documents_dir / "template.docx"] and opened[0].is_file()
    document = Document(str(opened[0]))
    document.add_paragraph("editado")
    document.save(str(opened[0]))
    window.close()  # takes the last changes
    assert [p.name for p in tmp_path.iterdir()] == ["caso.lau"]
    current = lau.document_path("template.docx")
    assert current is not None and Document(str(current)).paragraphs[-1].text == "editado"


def test_gui_import_template(tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    from docx import Document
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    from laudo.gui.main_window import MainWindow

    source = tmp_path / "Meu modelo.docx"
    store = LauFile(tmp_path / "caso.lau")
    store.update({"a.md": "x"})
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(source), ""))
    answers = [QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes]
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: answers.pop(0))
    window = MainWindow(store.path)
    try:
        for text, expected in (("v1", "v1"), ("v2", "v1"), ("v3", "v3")):  # new, refused, replaced
            doc = Document()
            doc.add_paragraph(text)
            doc.save(str(source))
            window._on_import_template()
            path = store.document_path("template.docx")
            assert path is not None and Document(str(path)).paragraphs[0].text == expected
        assert answers == []
    finally:
        window.agent_api.stop()
        window.close()


def test_gui_open_recent(tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtWidgets import QMessageBox

    from laudo.gui.main_window import MainWindow
    from laudo.recent import MAX_RECENT, add_recent, recent_files

    a, b = tmp_path / "a & b.lau", tmp_path / "b.lau"
    LauFile(a).create()
    LauFile(b).create()
    asked: list[str] = []
    monkeypatch.setattr(QMessageBox, "question", lambda *x: asked.append(x[2]) or QMessageBox.StandardButton.Yes)
    window = MainWindow(a)

    def labels() -> list[str]:
        window._fill_recent_menu()
        return [x.text() for x in window.recent_menu.actions() if not x.isSeparator()]

    try:
        assert labels() == ["Nenhum laudo recente"]  # the open one is not offered
        window._open_path(b)
        assert recent_files() == [b, a]
        assert labels() == [f"a && b.lau  —  {tmp_path}", "Limpar lista"]
        window.recent_menu.actions()[0].trigger()
        assert window._project_path == a and recent_files() == [a, b]

        b.unlink()
        window._open_recent(b)
        assert "não foi encontrado" in asked[-1]
        assert window._project_path == a and recent_files() == [a]

        for i in range(MAX_RECENT + 3):
            add_recent(tmp_path / f"{i}.lau")
        assert len(recent_files()) == MAX_RECENT
        labels()
        window.recent_menu.actions()[-1].trigger()
        assert recent_files() == []
    finally:
        window.agent_api.stop()
        window.close()


def test_gui_close_laudo_and_welcome_recent(tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtWidgets import QMessageBox

    from laudo.gui.main_window import MainWindow
    from laudo.recent import recent_files

    a, b = tmp_path / "a.lau", tmp_path / "b.lau"
    LauFile(a).create()
    LauFile(a).update({"intro.md": "um"})
    LauFile(b).create()
    answer = QMessageBox.StandardButton.Cancel
    monkeypatch.setattr(QMessageBox, "question", lambda *_x: answer)
    empty = tmp_path / "vazia"
    empty.mkdir()
    monkeypatch.chdir(empty)
    window = MainWindow()

    def names() -> list[str]:
        return [window.recent_list.item(i).text().splitlines()[0] for i in range(window.recent_list.count())]

    try:
        assert names() == [] and window.recent_box.isHidden() and not window.close_action.isEnabled()
        window._open_path(b)
        window._open_path(a)
        assert window.pages.currentIndex() == 1 and window.close_action.isEnabled()

        window.editor.open_text("intro.md")
        window.editor.text_page.editor.insertPlainText("dois ")
        window.close_action.trigger()  # cancelled
        assert window._project_path == a and window.editor.is_dirty()
        answer = QMessageBox.StandardButton.Save
        window.close_action.trigger()
        assert b"dois" in LauFile(a).read_all()["intro.md"]
        assert window._project_path is None and window.pages.currentIndex() == 0
        assert not window.close_action.isEnabled()
        assert names() == ["a", "b"] and not window.recent_box.isHidden()

        window.recent_list.itemClicked.emit(window.recent_list.item(1))
        qapp.processEvents()
        assert window._project_path == b
        window.close_action.trigger()

        a.unlink()
        answer = QMessageBox.StandardButton.Yes
        window.recent_list.itemClicked.emit(window.recent_list.item(1))
        qapp.processEvents()
        assert names() == ["b"] and recent_files() == [b]
        window._clear_recent()
        assert names() == [] and window.recent_box.isHidden()
    finally:
        window.agent_api.stop()
        window.close()


def test_gui_close_laudo_asks_about_captions(tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from PySide6.QtWidgets import QMessageBox

    from laudo.gui.main_window import MainWindow

    LauFile(tmp_path / "a.lau").create()
    answer = QMessageBox.StandardButton.Cancel
    monkeypatch.setattr(QMessageBox, "question", lambda *_x: answer)
    calls: list[str] = []
    window = MainWindow(tmp_path / "a.lau")
    window._image_editor = SimpleNamespace(  # type: ignore[assignment]
        modified_names=lambda: ["sala"], save_changes=lambda: calls.append("save"), close=lambda: calls.append("close"),
    )
    try:
        window.close_action.trigger()
        assert calls == [] and window._project_path is not None
        answer = QMessageBox.StandardButton.Save
        window.close_action.trigger()
        assert calls == ["save", "close"] and window._project_path is None
    finally:
        window._image_editor = None
        window.agent_api.stop()
        window.close()


def test_recent_list_ignores_a_broken_file(isolated_home: Path, tmp_path: Path) -> None:
    from laudo.recent import add_recent, recent_files

    stored = isolated_home / ".config" / "laudo" / "recentes.json"
    stored.parent.mkdir(parents=True)
    stored.write_text("{quebrado", encoding="utf-8")
    assert recent_files() == []
    add_recent(tmp_path / "a.lau")
    assert recent_files() == [tmp_path / "a.lau"]


def test_gui_edit_template_offers_to_add_a_missing_one(tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    from docx import Document
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    from laudo.gui.main_window import MainWindow

    source = tmp_path / "Meu modelo.docx"
    doc = Document()
    doc.add_paragraph("importado")
    doc.save(str(source))
    opened: list[Path] = []
    picked = [""]
    click = [""]
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(Path(url.toLocalFile())) or True)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (picked[0], ""))
    monkeypatch.setattr(QMessageBox, "exec", lambda _box: 0)
    monkeypatch.setattr(
        QMessageBox, "clickedButton", lambda box: next((b for b in box.buttons() if b.text() == click[0]), None)
    )

    def run(name: str, button: str, file: str = "") -> LauFile:
        store = LauFile(tmp_path / name)
        store.create()
        click[0], picked[0] = button, file
        window = MainWindow(store.path)
        try:
            window._on_edit_template()
        finally:
            window.agent_api.stop()
            window.close()
        return store

    for button in ("", "Importar…"):  # cancelled in the message, then in the file dialog
        store = run(f"cancelado{len(button)}.lau", button)
        assert opened == [] and store.document_path("template.docx") is None

    store = run("branco.lau", "Criar em branco")
    path = store.document_path("template.docx")
    assert path is not None and [p.text for p in Document(str(path)).paragraphs] == []
    assert opened.pop() == store.documents_dir / "template.docx"

    store = run("importado.lau", "Importar…", str(source))
    path = store.document_path("template.docx")
    assert path is not None and Document(str(path)).paragraphs[0].text == "importado"
    assert opened.pop() == store.documents_dir / "template.docx"


def test_gui_save_first_model(tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    """With an empty templates folder, the name of the first model can be typed."""
    from PySide6.QtWidgets import QInputDialog, QMessageBox

    from laudo.gui.main_window import MainWindow

    models = tmp_path / "modelos"
    models.mkdir()
    save_config(Config(templates_folder=str(models)))
    store = LauFile(tmp_path / "caso.lau")
    store.update({"a.md": "x"})
    offered: list[list[str]] = []
    told: list[str] = []
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a: offered.append(list(a[3])) or ("local", True))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: told.append(a[2]))
    window = MainWindow(store.path)
    try:
        window._on_new_from_model()  # nothing to choose from
        assert offered == [] and "não tem nenhum modelo" in told.pop()
        window._on_save_as_model()
        assert offered == [[]] and "atualizado" in told.pop()
        assert model_text_names("local") == ["a.md"]
    finally:
        window.agent_api.stop()
        window.close()


def test_gui_open_folder(tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    from laudo.gui.main_window import MainWindow

    store = LauFile(tmp_path / "caso.lau")
    store.create()
    opened: list[Path] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(Path(QUrl.toLocalFile(url))) or True)
    window = MainWindow(store.path)
    try:
        window.open_folder_action.trigger()
        assert opened == [tmp_path]
    finally:
        window.agent_api.stop()
        window.close()


def test_missing_path_is_reported(qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from PySide6.QtWidgets import QMessageBox

    from laudo.gui.main_window import MainWindow

    shown: list[str] = []
    monkeypatch.setattr(QMessageBox, "critical", lambda _parent, _title, text: shown.append(text))
    window = MainWindow(tmp_path / "nada.lau")
    try:
        assert "não encontrado" in shown[0] and window._project_path is None
        assert not list(tmp_path.iterdir())
    finally:
        window.close()
