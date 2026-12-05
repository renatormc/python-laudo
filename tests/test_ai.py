import sys
from pathlib import Path

import pytest
from PIL import Image

from laudo.ai import (
    AI_PRESETS,
    FIRST_PROMPT,
    INSTRUCTIONS_FILE,
    SYSTEM_NOTE,
    build_command,
    build_instructions,
    check_protected,
    check_session,
    command_template,
    has_backup,
    restore_backup,
    run_session_here,
    target_files,
)
from laudo.config import Config
from laudo.errors import LaudoError

TEXT = """\
[[exame]]
Conforme Foto ${sala}, a porta estava aberta em {{ data }}.

image(sala)

image_group(externo, 2)

table(Valores)
"""

# Each fake agent edits the files the way a real one would.
AGENTS = {
    "prose": "p.write_text(p.read_text(encoding='utf-8').replace('estava aberta', 'encontrava-se aberta'), encoding='utf-8')",
    "breaks": "p.write_text(p.read_text(encoding='utf-8').replace('${sala}', '1').replace('image(sala)\\n', ''), encoding='utf-8')",
    "other": "(p.parent / 'outro.md').write_text('mudou', encoding='utf-8')",
    "noop": "pass",
}


def _agent(tmp_path: Path, kind: str) -> Config:
    script = tmp_path / f"agent_{kind}.py"
    script.write_text(
        "import sys\nfrom pathlib import Path\n"
        f"assert sys.argv[1] == {SYSTEM_NOTE!r} and sys.argv[2] == {FIRST_PROMPT!r}\n"
        "p = Path('laudo.md')\n"
        f"{AGENTS[kind]}\n",
        encoding="utf-8",
    )
    return Config(ai_command=f'"{sys.executable}" "{script}" {{system}} {{prompt}}')


@pytest.fixture
def project(tmp_path: Path) -> Path:
    folder = tmp_path / "proj"
    (folder / "fotos" / "externo").mkdir(parents=True)
    Image.new("RGB", (10, 10)).save(folder / "fotos" / "sala.png")
    Image.new("RGB", (10, 10)).save(folder / "fotos" / "externo" / "fachada.png")
    (folder / "laudo.md").write_text(TEXT, encoding="utf-8")
    (folder / "outro.md").write_text("Outro texto.", encoding="utf-8")
    return folder


def test_check_protected_ignores_prose_changes() -> None:
    assert check_protected(TEXT, TEXT.replace("porta", "janela")) == []


def test_check_protected_reports_changes() -> None:
    edited = TEXT.replace("${sala}", "1").replace("image_group(externo, 2)", "image_group(externo, 3)")
    problems = check_protected(TEXT, edited)
    assert "removido: referência ${sala}" in problems
    assert "removido: macro image_group(externo, 2)" in problems
    assert "adicionado: macro image_group(externo, 3)" in problems


def test_check_protected_sections_variables_and_tables() -> None:
    edited = TEXT.replace("[[exame]]", "[[exames]]").replace("{{ data }}", "hoje").replace("table(Valores)", "")
    problems = check_protected(TEXT, edited)
    assert "removido: seção [[exame]]" in problems
    assert "removido: variável {{ data }}" in problems
    assert "removido: macro table(Valores)" in problems


def test_build_instructions(project: Path) -> None:
    text = build_instructions(project, [project / "laudo.md"])
    assert "- `laudo.md`" in text and "outro.md" not in text
    assert "image_group" in text and "${" in text
    assert "fachada, sala" in text and "externo" in text
    assert "Pedido inicial" not in text
    assert "## Pedido inicial\n\nRevise." in build_instructions(project, [project / "laudo.md"], "Revise.")


def test_prompts_are_single_line_ascii() -> None:
    for text in (FIRST_PROMPT, SYSTEM_NOTE):
        assert text.isascii() and "\n" not in text and '"' not in text
    assert INSTRUCTIONS_FILE.as_posix() in FIRST_PROMPT


def test_target_files(project: Path) -> None:
    assert [p.name for p in target_files(project)] == ["laudo.md", "outro.md"]
    assert [p.name for p in target_files(project, [Path("laudo")])] == ["laudo.md"]
    with pytest.raises(LaudoError, match="não encontrado"):
        target_files(project, [Path("nada.md")])


def test_command_template() -> None:
    assert command_template(Config(ai_tool="opencode")) == AI_PRESETS["opencode"]
    assert command_template(Config(ai_tool="opencode", ai_command="x {prompt}")) == "x {prompt}"
    with pytest.raises(LaudoError, match="desconhecida"):
        command_template(Config(ai_tool="nada"))


def test_build_command() -> None:
    cmd = build_command(f'"{sys.executable}" --sys {{system}} -c {{prompt}}', "hello", "note")
    assert Path(cmd[0]).samefile(sys.executable)
    assert cmd[1:] == ["--sys", "note", "-c", "hello"]
    assert build_command(f'"{sys.executable}"', "hello")[1:] == ["hello"]
    with pytest.raises(LaudoError, match="não encontrado"):
        build_command("programa-que-nao-existe-123 {prompt}")


def test_session_prose_edit_is_kept_and_can_be_undone(project: Path, tmp_path: Path) -> None:
    assert run_session_here(project, [Path("laudo.md")], config=_agent(tmp_path, "prose")) == 0
    assert (project / INSTRUCTIONS_FILE).is_file()
    result = check_session(project)
    assert [p.name for p in result.changed] == ["laudo.md"]
    assert result.problems == []
    assert "intactas" in result.summary()

    assert [p.name for p in restore_backup(project)] == ["laudo.md"]
    assert (project / "laudo.md").read_text(encoding="utf-8") == TEXT
    assert not has_backup(project)


def test_session_reports_broken_markup(project: Path, tmp_path: Path) -> None:
    run_session_here(project, None, config=_agent(tmp_path, "breaks"))
    result = check_session(project)
    assert "laudo.md: removido: referência ${sala}" in result.problems
    assert "laudo.md: removido: macro image(sala)" in result.problems
    assert "ATENÇÃO" in result.summary()


def test_session_reports_files_out_of_scope(project: Path, tmp_path: Path) -> None:
    run_session_here(project, [Path("laudo.md")], config=_agent(tmp_path, "other"))
    assert check_session(project).problems == ["outro.md: arquivo alterado, mas não fazia parte da sessão"]


def test_session_without_changes(project: Path, tmp_path: Path) -> None:
    run_session_here(project, None, config=_agent(tmp_path, "noop"))
    result = check_session(project)
    assert result.changed == [] and "Nenhum" in result.summary()


def test_check_and_undo_need_a_session(project: Path) -> None:
    with pytest.raises(LaudoError, match="Nenhuma sessão"):
        check_session(project)
    with pytest.raises(LaudoError, match="desfazer"):
        restore_backup(project)
