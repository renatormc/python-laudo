import os
import subprocess
import sys
from pathlib import Path

import pytest

from laudo.config import Config, save_config
from laudo.project_files import (
    ProjectFileError,
    context_folder,
    copy_model_to_project,
    list_templates,
    markdown_name_error,
    model_files,
    read_context_txt,
    read_template_name,
    save_project_as_model,
    text_variable,
    variable_name_error,
    write_context_txt,
)


def test_write_context_txt_keeps_comments_and_order(tmp_path: Path):
    (tmp_path / "context.txt").write_text(
        "# cabeçalho\nautor=Fulano\n\ntitulo = Velho\nremover = x\n# fim\n", encoding="utf-8"
    )
    write_context_txt(tmp_path, {"autor": "Fulano", "titulo": "Novo", "extra": "1"})
    assert (tmp_path / "context.txt").read_text(encoding="utf-8") == (
        "# cabeçalho\nautor=Fulano\n\ntitulo = Novo\n# fim\nextra = 1\n"
    )
    assert read_context_txt(tmp_path) == {"autor": "Fulano", "titulo": "Novo", "extra": "1"}


def test_write_context_txt_creates_file(tmp_path: Path):
    write_context_txt(tmp_path, {"a": "1"})
    assert (tmp_path / "context.txt").read_text(encoding="utf-8") == "a = 1\n"


def test_read_context_txt_skips_comments(tmp_path: Path):
    (tmp_path / "context.txt").write_text("# a = b\nc = d\n", encoding="utf-8")
    assert read_context_txt(tmp_path) == {"c": "d"}


def test_variable_name_error():
    assert variable_name_error("data_pericia") is None
    assert variable_name_error("introdução") is None
    assert variable_name_error("") is not None
    assert variable_name_error("1abc") is not None
    assert variable_name_error("pics") is not None


def test_markdown_name_error(tmp_path: Path):
    (tmp_path / "exame local.md").write_text("", encoding="utf-8")
    assert markdown_name_error(tmp_path, "conclusao") is None
    assert "Já existe" in (markdown_name_error(tmp_path, "Exame Local") or "")
    assert "exame_local" in (markdown_name_error(tmp_path, "exame_local") or "")
    assert markdown_name_error(tmp_path, "a/b") is not None
    assert markdown_name_error(tmp_path, "2026") is not None
    current = tmp_path / "exame local.md"
    assert markdown_name_error(tmp_path, "exame_local", current) is None
    assert text_variable(current) == "exame_local"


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
    assert [p.name for p in model_files("local")] == ["context.txt", "laudo.md"]

    project = tmp_path / "caso"
    project.mkdir()
    (project / "laudo.md").write_text("meu texto", encoding="utf-8")
    copied = copy_model_to_project("local", project, overwrite=False)
    assert [p.name for p in copied] == ["context.txt"]
    assert (project / "laudo.md").read_text(encoding="utf-8") == "meu texto"
    assert read_template_name(project) == "local"

    copy_model_to_project("local", project)
    assert (project / "laudo.md").read_text(encoding="utf-8") == "texto do modelo"
    assert not (project / "template.docx").exists()


def test_save_project_as_model(tmp_path: Path):
    templates = _setup_models(tmp_path)
    project = tmp_path / "caso"
    (project / "context").mkdir(parents=True)
    (project / "context" / "novo.md").write_text("novo", encoding="utf-8")
    (project / "context" / "context.txt").write_text("b = 2\n", encoding="utf-8")
    (project / "context" / "dados.json").write_text("{}", encoding="utf-8")

    copied = save_project_as_model(project, "outro")
    assert sorted(p.name for p in copied) == ["context.txt", "novo.md"]
    assert (templates / "outro" / "novo.md").read_text(encoding="utf-8") == "novo"
    assert not (templates / "outro" / "dados.json").exists()

    with pytest.raises(ProjectFileError, match="inválido"):
        save_project_as_model(project, "../fora")


def test_cli_init_copies_model_files(tmp_path: Path):
    _setup_models(tmp_path)
    project = tmp_path / "caso"
    project.mkdir()
    result = subprocess.run(
        [sys.executable, "-m", "laudo", "init", "local", "--dir", str(project)],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert (project / "laudo.md").read_text(encoding="utf-8") == "texto do modelo"
    assert read_template_name(project) == "local"


def test_cli_gui_missing_path(tmp_path: Path):
    result = subprocess.run(
        [sys.executable, "-m", "laudo", "gui", str(tmp_path / "nada")],
        capture_output=True, text=True,
    )
    assert result.returncode == 1
    assert "não encontrado" in result.stderr


@pytest.fixture
def qapp(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.environ.get("QT_QPA_PLATFORM", "offscreen"))
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_project_editor_edits_files(tmp_path: Path, qapp):
    from laudo.gui.project_editor import ProjectEditor

    (tmp_path / "context.txt").write_text("# vars\nautor = Fulano\n", encoding="utf-8")
    (tmp_path / "b.md").write_text("texto b\n", encoding="utf-8")
    (tmp_path / "a.md").write_text("texto a\n", encoding="utf-8")

    editor = ProjectEditor()
    editor.load(tmp_path)
    qapp.processEvents()
    assert not editor.is_dirty()
    assert [e.path.name for e in editor._entries] == ["a.md", "b.md"]
    assert editor.text_page.title.text() == "a.md"

    editor.text_page.editor.appendPlainText("mais")
    editor.vars_form.add_row("titulo", "Exame")
    assert editor.modified_files() == ["context.txt", "a.md"]

    saved = editor.save_all()
    assert {p.name for p in saved} == {"context.txt", "a.md"}
    assert not editor.is_dirty()
    assert (tmp_path / "a.md").read_text(encoding="utf-8") == "texto a\n\nmais"
    assert (tmp_path / "context.txt").read_text(encoding="utf-8") == "# vars\nautor = Fulano\ntitulo = Exame\n"

    editor.vars_form.add_row("1x", "y")
    with pytest.raises(ProjectFileError):
        editor.save_all()


def test_project_editor_follows_disk(tmp_path: Path, qapp):
    from laudo.gui.project_editor import ProjectEditor

    (tmp_path / "a.md").write_text("v1", encoding="utf-8")
    editor = ProjectEditor()
    editor.load(tmp_path)

    (tmp_path / "novo.md").write_text("x", encoding="utf-8")
    (tmp_path / "a.md").write_text("v2", encoding="utf-8")
    editor._sync_files()
    editor._on_file_changed(str(tmp_path / "a.md"))
    assert [e.path.name for e in editor._entries] == ["a.md", "novo.md"]
    assert editor._entries[0].document.toPlainText() == "v2"
    assert not editor.is_dirty()

    (tmp_path / "novo.md").unlink()
    editor._sync_files()
    assert [e.path.name for e in editor._entries] == ["a.md"]
