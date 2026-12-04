import subprocess
import sys
from pathlib import Path


def test_cli_help():
    result = subprocess.run(
        [sys.executable, "-m", "laudo", "--help"],
        capture_output=True, text=True,
    )
    assert result.returncode == 0
    assert "usage:" in result.stdout
    assert "install" in result.stdout
    assert "gen" in result.stdout
    assert "captions" in result.stdout


def test_cli_converts_docx(sample_project: Path):
    result = subprocess.run(
        [sys.executable, "-m", "laudo", "gen"],
        capture_output=True, text=True,
        cwd=str(sample_project),
    )
    assert result.returncode == 0
    assert "Generated:" in result.stdout
    output = sample_project / "laudo.docx"
    assert output.is_file()
    assert output.stat().st_size > 0


def test_cli_debug_shows_context(sample_project: Path):
    result = subprocess.run(
        [sys.executable, "-m", "laudo", "gen", "--debug"],
        capture_output=True, text=True,
        cwd=str(sample_project),
    )
    assert result.returncode == 0
    assert "--- context ---" in result.stdout
    assert "intro" in result.stdout
    assert "chapter_1" in result.stdout


def test_cli_converts_with_dir_flag(sample_project: Path):
    result = subprocess.run(
        [sys.executable, "-m", "laudo", "gen", "--dir", str(sample_project)],
        capture_output=True, text=True,
    )
    assert result.returncode == 0
    assert "Generated:" in result.stdout
    output = sample_project / "laudo.docx"
    assert output.is_file()
    assert output.stat().st_size > 0


def test_cli_install():
    result = subprocess.run(
        [sys.executable, "-m", "laudo", "install"],
        capture_output=True, text=True,
    )
    assert result.returncode == 0
    assert "Installed" in result.stdout


def test_cli_pos_edit_then_compile(sample_project: Path):
    from docx import Document

    template = Document()
    template.add_paragraph("${Foto|sala} Sala")
    template.add_paragraph("Ver foto ${sala}.")
    template.save(str(sample_project / "template.docx"))

    gen = subprocess.run(
        [sys.executable, "-m", "laudo", "gen", "--pos-edit"],
        capture_output=True, text=True, cwd=str(sample_project),
    )
    assert gen.returncode == 0, gen.stderr
    generated = [p.text for p in Document(str(sample_project / "laudo.docx")).paragraphs]
    assert "${Foto|sala} Sala" in generated

    comp = subprocess.run(
        [sys.executable, "-m", "laudo", "compile"],
        capture_output=True, text=True, cwd=str(sample_project),
    )
    assert comp.returncode == 0, comp.stderr
    assert "Compiled:" in comp.stdout
    final = [p.text for p in Document(str(sample_project / "laudo-final.docx")).paragraphs]
    assert "Foto 1 Sala" in final
    assert "Ver foto 1." in final
    # the editable source keeps its markers
    assert "${Foto|sala} Sala" in [p.text for p in Document(str(sample_project / "laudo.docx")).paragraphs]


def test_cli_compile_missing_source(tmp_path: Path):
    result = subprocess.run(
        [sys.executable, "-m", "laudo", "compile"],
        capture_output=True, text=True, cwd=str(tmp_path),
    )
    assert result.returncode == 1
    assert "pós-edição" in result.stderr
