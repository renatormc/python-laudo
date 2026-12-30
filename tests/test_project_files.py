import os
import shutil
import sys
import json
import zipfile
import time
from pathlib import Path

import pytest
from PIL import Image

from laudo.config import Config, save_config
from laudo.lau_file import LauFile, ProjectFileError, context_folder, dump_captions
from laudo.variables import Variable
from laudo.project_files import (
    create_from_model,
    list_models,
    list_templates,
    markdown_name_error,
    read_variables,
    read_template_name,
    has_case_data,
    save_project_as_model,
    saved_model_names,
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


def test_create_from_model(tmp_path: Path):
    templates = _setup_models(tmp_path)
    assert list_templates() == list_models() == ["local", "vazio"]
    (templates / "local" / "dados.json").write_text("[]", encoding="utf-8")
    (templates / "local" / "tarefa.py").write_text("1", encoding="utf-8")
    (templates / "local" / "leia.txt").write_text("do modelo", encoding="utf-8")

    project = tmp_path / "caso"
    assert create_from_model("local", project) == ["dados.json", "laudo.md", "leia.txt", "tarefa.py", "variaveis.json"]
    store = LauFile(project)
    assert store.read_text("laudo.md") == "texto do modelo" and list(store.read_scripts()) == ["tarefa.py"]
    assert read_template_name(project) == "local" and store.loose_document("template.docx") is None

    with pytest.raises(ProjectFileError, match="já tem um laudo"):
        create_from_model("local", project)
    with pytest.raises(ProjectFileError, match="não encontrado"):
        create_from_model("inexistente", tmp_path / "outro")
    assert not (tmp_path / "outro").exists()

    ready = tmp_path / "pronta"  # what is in the folder is kept
    (ready / "fotos").mkdir(parents=True)
    (ready / "leia.txt").write_text("meu", encoding="utf-8")
    assert "leia.txt" not in create_from_model("local", ready)
    assert (ready / "leia.txt").read_text(encoding="utf-8") == "meu"


def test_create_from_a_laudo(tmp_path: Path):
    """A laudo in the templates folder, packed or not, is a model, with its photos, but without the generated documents."""
    from laudo import convert

    templates = _setup_models(tmp_path)
    source = LauFile.create_folder(templates / "pronto")
    captions = dump_captions({"sala": {"caption": "Sala"}})
    source.update({"laudo/legendas.json": captions, "a.md": "A", "tarefa.py": "1", "template.docx": b"T", "tabelas.docx": b"B", "variaveis.json": '{"x": {"valor": "1"}}'})
    (source.folder / "fotos").mkdir()
    Image.new("RGB", (10, 10)).save(source.folder / "fotos" / "sala.png")
    (source.folder / "laudo.docx").write_bytes(b"gerado")
    lau = templates / "exemplo.lau"
    convert.pack(source.folder, lau)
    before = lau.read_bytes()
    assert list_models() == ["exemplo.lau", "local", "pronto", "vazio"] and "exemplo.lau" not in list_templates()

    for name in ("exemplo.lau", "pronto"):
        project = tmp_path / f"caso {name}"[:9]
        assert create_from_model(name, project) == [
            "a.md", "fotos", "tabelas.docx", "tarefa.py", "template.docx", "variaveis.json"]
        assert (project / ".laudo/template.docx").read_bytes() == b"T"
        assert sorted(p.name for p in project.iterdir()) == [".laudo", "fotos"] and read_template_name(project) is None
        assert (project / "fotos/sala.png").is_file() and LauFile(project).read_internal("laudo/legendas.json") == captions

    ready = tmp_path / "pronta"  # the photos of the case are not mixed with those of the model
    (ready / "fotos").mkdir(parents=True)
    assert "fotos" not in create_from_model("exemplo.lau", ready) and not list((ready / "fotos").iterdir())
    assert lau.read_bytes() == before and not (templates / ".laudo").exists()


def test_save_project_as_model(tmp_path: Path):
    """Always a .lau that works alone; what is of the case only goes if asked."""
    templates = _setup_models(tmp_path)
    project = tmp_path / "caso"
    create_from_model("local", project)  # its template is the shared one
    LauFile(project).update({"dados.json": "[1]", "tarefa.py": "1", "laudo/legendas.json": dump_captions({"sala": {"caption": "S"}})})
    assert has_case_data(project)
    (project / "fotos").mkdir()
    Image.new("RGB", (10, 10)).save(project / "fotos" / "sala.png")
    (project / "laudo.docx").write_bytes(b"gerado")

    assert save_project_as_model(project, "outro") == templates / "outro.lau"
    model = LauFile(templates / "outro.lau")
    assert model.names() == ["laudo.md", "variaveis.json"] and list(model.read_scripts()) == ["tarefa.py"]
    assert not list(model.photos_dir().rglob("*.png")) and b"sala" not in (model.read_internal("laudo/legendas.json") or b"")
    assert "template.docx" in create_from_model("outro.lau", tmp_path / "novo")
    assert (tmp_path / "novo/.laudo/template.docx").read_bytes() == b"docx"

    # replaced as a whole; the old one is only taken away when the new one is ready
    LauFile(project).update({"laudo.md": None, "b.md": "B"})
    before, discarded = model.path.read_bytes(), []
    with pytest.raises(ProjectFileError, match="lixeira"):
        save_project_as_model(project, "outro.lau", discard=lambda _p: False)
    assert model.path.read_bytes() == before
    save_project_as_model(project, "outro.lau", case_data=True, discard=lambda p: not discarded.append(p))
    assert discarded == [templates / "outro.lau"]
    assert LauFile(templates / "outro.lau").names() == ["b.md", "dados.json", "variaveis.json"]
    assert "fotos" in create_from_model("outro.lau", tmp_path / "com fotos")
    assert (tmp_path / "com fotos/fotos/sala.png").is_file()

    # a model in a subfolder is not changed
    save_project_as_model(project, "local")
    assert (templates / "local/laudo.md").is_file() and not (templates / "local/b.md").exists()
    assert saved_model_names() == ["local", "outro", "vazio"]
    assert sorted(p.name for p in templates.iterdir()) == ["local", "local.lau", "outro.lau", "vazio"]
    for name in ("../fora", "", ".lau", "a/b"):
        with pytest.raises(ProjectFileError, match="inválido"):
            save_project_as_model(project, name)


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


def test_window_opens_the_documents_of_the_folder(tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch):
    from docx import Document
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QMessageBox

    from laudo.gui.main_window import MainWindow

    folder = tmp_path / "caso"
    folder.mkdir()
    Document().save(str(folder / "template.docx"))
    LauFile.create_folder(folder)
    opened: list[Path] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(Path(url.toLocalFile())) or True)
    monkeypatch.setattr(QMessageBox, "question", lambda *_a: QMessageBox.StandardButton.Yes)
    window = MainWindow(folder)
    try:
        window._on_edit_tables()  # does not exist yet: created
        window._on_edit_template()
        assert opened == [folder / ".laudo/tabelas.docx", folder / ".laudo/template.docx"] and all(p.is_file() for p in opened)
        assert not (folder / "template.docx").exists()
    finally:
        window.mcp_server.stop()
        window.close()


def test_window_opens_laudos(tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch):
    from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

    from laudo.gui import main_window

    yes, asked, errors = QMessageBox.StandardButton.Yes, [], []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: asked.append(a[2]) or yes)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a: errors.append(a[2]))
    monkeypatch.setattr(QMessageBox, "information", lambda *a: errors.append(a[2]))
    monkeypatch.setattr(main_window, "_to_trash", main_window._delete)
    empty = tmp_path / "vazia"
    empty.mkdir()
    (empty / "LEIAME.md").write_text("nada a ver", encoding="utf-8")
    monkeypatch.chdir(empty)
    monkeypatch.setenv("HOME", str(empty))
    monkeypatch.setenv("USERPROFILE", str(empty))
    window = main_window.MainWindow()  # started from the applications menu: opens nothing, asks nothing
    try:
        assert window._project_path is None and asked == [] and not window.editor.isEnabled()
        window._on_gen()
        assert "Nenhum laudo aberto" in errors.pop()

        # new laudo, in a folder that already has photos
        case = tmp_path / "caso"
        (case / "fotos").mkdir(parents=True)
        Image.new("RGB", (10, 10)).save(case / "fotos" / "sala.png")
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a, **_k: (str(case), ""))
        window._on_new_lau()
        assert window._project_path == case and window.editor.isEnabled() and asked == []
        assert [p.refname for p in window.editor.text_page.editor.sources.pics()] == ["sala"]
        assert "caso" in window.windowTitle()
        window._on_new_lau()  # never overwrites
        assert "já tem um laudo" in errors.pop()

        # several .lau files in the folder: asks which one, and unpacks it
        stored = tmp_path / "guardados"
        stored.mkdir()
        LauFile(stored / "a.lau").create()
        LauFile(stored / "b.lau").create()
        LauFile(stored / "b.lau").update({"b.md": "B", "dados.json": "{}"})
        monkeypatch.setattr(QInputDialog, "getItem", lambda *_a: ("b.lau", True))
        window._open_path(stored)
        assert "descompactado" in asked[-1] and window._project_path == stored / "b"
        assert window.editor.text_names() == ["b.md", "dados.json"] and not (stored / "b.lau").exists()

        # moved while open: saving must not create another, incomplete, laudo
        window.editor.text_page.editor.setPlainText("mudou")
        window.editor._entries[0].document.setModified(True)
        (stored / "b").rename(tmp_path / "b")
        with pytest.raises(ProjectFileError, match="não existe mais"):
            window.editor.save_all()
        assert window.editor.is_dirty() and not (stored / "b").exists()

        # older project: converted in the same folder after asking
        old = tmp_path / "antigo"
        (old / "context").mkdir(parents=True)
        (old / "context" / "laudo.md").write_text("texto", encoding="utf-8")
        (old / "context" / "context.txt").write_text("a = 1", encoding="utf-8")
        (old / "fotos").mkdir()
        Image.new("RGB", (10, 10)).save(old / "fotos" / "sala.png")
        window._open_path(old)
        assert "versão anterior" in asked[-1] and not errors
        assert window._project_path == old and window.editor.text_names() == ["laudo.md"]
        assert (old / ".laudo/laudo.md").is_file() and (old / "fotos" / "sala.png").is_file()
        assert (old / ".laudo/interno/antigo/context.txt").is_file() and not list(old.glob("*.lau"))

        (tmp_path / "ruim.lau").write_bytes(b"x")
        window._open_path(tmp_path / "ruim.lau")
        assert "ruim.lau" in errors.pop() and window._project_path == old and not (tmp_path / "ruim").exists()
    finally:
        window.mcp_server.stop()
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


def test_unpack_takes_the_sessions_of_earlier_versions(tmp_path: Path) -> None:
    """They edited the .lau, with copies in .laudo/ next to it."""
    from docx import Document

    from laudo import convert

    lau = LauFile(tmp_path / "caso.lau")
    Document().save(str(tmp_path / "x.docx"))
    lau.update({"a.md": "x", "template.docx": (tmp_path / "x.docx").read_bytes()})
    copy = lau.editable_document("template.docx")
    assert copy is not None and ".laudo" in copy.parts
    document = Document(str(copy))
    document.add_paragraph("editado")
    document.save(str(copy))
    old = tmp_path / ".laudo" / "contexto-antigo" / "context.txt"
    old.parent.mkdir(parents=True)
    old.write_text("a = 1", encoding="utf-8")
    convert.unpack(lau.path, tmp_path / "caso")
    assert Document(str(tmp_path / "caso" / ".laudo/template.docx")).paragraphs[-1].text == "editado"
    assert not (tmp_path / ".laudo").exists() and (tmp_path / "caso/.laudo/interno/antigo/context.txt").is_file()


def test_gui_import_template(tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    from docx import Document
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    from laudo.gui.main_window import MainWindow

    source = tmp_path / "Meu modelo.docx"
    store = LauFile.create_folder(tmp_path / "caso")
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
        window.mcp_server.stop()
        window.close()


def test_gui_open_recent(tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtWidgets import QMessageBox

    from laudo.gui.main_window import MainWindow
    from laudo.recent import MAX_RECENT, add_recent, recent_files

    a, b = tmp_path / "a & b", tmp_path / "b"
    LauFile.create_folder(a)
    LauFile.create_folder(b)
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
        assert labels() == [f"a && b  —  {tmp_path}", "Limpar lista"]
        window.recent_menu.actions()[0].trigger()
        assert window._project_path == a and recent_files() == [a, b]

        shutil.rmtree(b)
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
        window.mcp_server.stop()
        window.close()


def test_gui_close_laudo_and_welcome_recent(tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtWidgets import QMessageBox

    from laudo.gui.main_window import MainWindow
    from laudo.recent import recent_files

    a, b = tmp_path / "a", tmp_path / "b"
    LauFile.create_folder(a)
    LauFile(a).update({"intro.md": "um"})
    LauFile.create_folder(b)
    answer = QMessageBox.StandardButton.Cancel
    monkeypatch.setattr(QMessageBox, "question", lambda *_x: answer)
    empty = tmp_path / "vazia"
    empty.mkdir()
    monkeypatch.chdir(empty)
    monkeypatch.setenv("HOME", str(empty))
    monkeypatch.setenv("USERPROFILE", str(empty))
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

        shutil.rmtree(a)
        answer = QMessageBox.StandardButton.Yes
        window.recent_list.itemClicked.emit(window.recent_list.item(1))
        qapp.processEvents()
        assert names() == ["b"] and recent_files() == [b]
        window._clear_recent()
        assert names() == [] and window.recent_box.isHidden()
    finally:
        window.mcp_server.stop()
        window.close()


def test_gui_close_laudo_asks_about_captions(tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from PySide6.QtWidgets import QMessageBox

    from laudo.gui.main_window import MainWindow

    LauFile.create_folder(tmp_path / "a")
    answer = QMessageBox.StandardButton.Cancel
    monkeypatch.setattr(QMessageBox, "question", lambda *_x: answer)
    calls: list[str] = []
    window = MainWindow(tmp_path / "a")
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
        window.mcp_server.stop()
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
        store = LauFile.create_folder(tmp_path / name)
        click[0], picked[0] = button, file
        window = MainWindow(store.path)
        try:
            window._on_edit_template()
        finally:
            window.mcp_server.stop()
            window.close()
        return store

    for button in ("", "Importar…"):  # cancelled in the message, then in the file dialog
        store = run(f"cancelado{len(button)}", button)
        assert opened == [] and store.document_path("template.docx") is None

    store = run("branco", "Criar em branco")
    path = store.document_path("template.docx")
    assert path is not None and [p.text for p in Document(str(path)).paragraphs] == []
    assert opened.pop() == store.folder / ".laudo/template.docx"

    store = run("importado", "Importar…", str(source))
    path = store.document_path("template.docx")
    assert path is not None and Document(str(path)).paragraphs[0].text == "importado"
    assert opened.pop() == store.folder / ".laudo/template.docx"


def test_gui_offers_a_laudo_inside_the_current_folder(tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtWidgets import QInputDialog, QMessageBox

    from laudo.gui.main_window import MainWindow

    _setup_models(tmp_path)
    folder = tmp_path / "casos"
    folder.mkdir()
    (folder / "notas.md").write_text("x", encoding="utf-8")
    monkeypatch.chdir(folder)
    asked: list[str] = []
    told: list[str] = []
    choice, names = "", ["laudo"]

    def click(box: QMessageBox) -> int:
        asked.append(box.text())
        button = next((b for b in box.buttons() if b.text() == choice), box.button(QMessageBox.StandardButton.Cancel))
        button.click()
        return 0

    monkeypatch.setattr(QMessageBox, "exec", click)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: told.append(a[2]))
    monkeypatch.setattr(QInputDialog, "getItem", lambda *_a: ("local", True))
    monkeypatch.setattr(QInputDialog, "getText", lambda *_a, text="": (names.pop(0), True) if names else ("", False))

    def start(path: Path | None = None) -> tuple[Path | None, list[str]]:
        monkeypatch.chdir(folder)
        window = MainWindow(path)
        try:
            return window._project_path, window.editor.text_names() if window._project_path else []
        finally:
            window.mcp_server.stop()
            window.close()

    assert start() == (None, []) and "em uma subpasta?" in asked[-1]
    choice = "Em branco"
    assert start() == (folder / "laudo", [])
    choice, names = "A partir de modelo…", ["a/b", "laudo", "do modelo"]
    assert start(folder) == (folder / "do modelo", ["laudo.md"])
    assert "Nome inválido" in told[0] and "já tem um laudo" in told[1]
    assert start() == (None, []) and len(asked) == 4  # gave up when asked for the name
    # the folder itself is not touched
    assert sorted(p.name for p in folder.iterdir()) == ["do modelo", "laudo", "notas.md"]


def test_gui_new_from_model(tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    """Asks for the model, then for the place; the laudo that was open is not changed."""
    from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

    from laudo.gui.main_window import MainWindow

    monkeypatch.setenv("HOME", str(tmp_path))  # the default folder: does not offer to create a laudo
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    _setup_models(tmp_path)
    monkeypatch.chdir(tmp_path)
    steps: list[object] = []
    model, place = ("local", True), str(tmp_path / "novo")
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a: steps.append(list(a[3])) or model)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a, **_k: steps.append("local") or (place, ""))
    errors: list[str] = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *a: errors.append(a[2]))
    window = MainWindow()
    try:
        assert window._project_path is None and window.new_model_action.isEnabled()
        window.new_model_action.trigger()  # with no laudo open
        assert steps == [["local", "vazio"], "local"] and window._project_path == tmp_path / "novo"
        assert window.editor.text_names() == ["laudo.md"]
        window.new_model_action.trigger()
        assert "já tem um laudo" in errors.pop() and window._project_path == tmp_path / "novo"
        steps.clear()
        model = ("", False)
        window.new_model_action.trigger()  # cancelled: the place is not asked
        assert steps == [["local", "vazio"]]
        model, place = ("local", True), ""
        window.new_model_action.trigger()
        assert window._project_path == tmp_path / "novo" and not errors
    finally:
        window.mcp_server.stop()
        window.close()


def test_gui_save_first_model(tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    """With an empty templates folder, the name of the first model can be typed."""
    from PySide6.QtWidgets import QInputDialog, QMessageBox

    from laudo.gui import main_window
    from laudo.gui.main_window import MainWindow

    models = tmp_path / "modelos"
    models.mkdir()
    save_config(Config(templates_folder=str(models)))
    store = LauFile.create_folder(tmp_path / "caso")
    store.update({"a.md": "x"})
    offered: list[list[str]] = []
    told: list[str] = []
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a: offered.append(list(a[3])) or ("local", True))
    boxes: list[QMessageBox] = []

    def accept(box: QMessageBox) -> int:
        boxes.append(box)
        next(b for b in box.buttons() if b.text() in ("Salvar", "Substituir")).click()
        return 0

    monkeypatch.setattr(QMessageBox, "exec", accept)
    monkeypatch.setattr(main_window, "_to_trash", main_window._delete)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: told.append(a[2]))
    window = MainWindow(store.path)
    try:
        window.new_model_action.trigger()  # nothing to choose from
        assert offered == [] and "não tem nenhum modelo" in told.pop()
        window._on_save_as_model()
        assert offered == [[]] and "local.lau" in told.pop() and boxes[-1].checkBox() is None
        assert LauFile(models / "local.lau").names() == ["a.md", "variaveis.json"]
        store.update({"dados.json": "[]"})
        window._on_save_as_model()
        assert offered[-1] == ["local"] and "lixeira" in boxes[-1].text() and boxes[-1].checkBox() is not None
        assert [p.name for p in models.iterdir()] == ["local.lau"]
    finally:
        window.mcp_server.stop()
        window.close()


def test_gui_open_folder(tmp_path: Path, qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    from laudo.gui.main_window import MainWindow

    store = LauFile.create_folder(tmp_path / "caso")
    opened: list[Path] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(Path(QUrl.toLocalFile(url))) or True)
    window = MainWindow(store.path)
    try:
        window.open_folder_action.trigger()
        assert opened == [store.folder]
    finally:
        window.mcp_server.stop()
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
