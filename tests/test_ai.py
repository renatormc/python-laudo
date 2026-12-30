import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from laudo.ai import (
    AI_PRESETS,
    first_prompt,
    instructions_file,
    system_note,
    build_command,
    build_instructions,
    check_protected,
    check_session,
    command_template,
    has_backup,
    restore_backup,
    sync_session,
    prepare_session,
    work_dir,
    end_session,
    target_files,
)
from laudo.config import Config
from laudo.lau_file import CONFLICTS_PREFIX, LauFile, project_dir
from laudo.errors import LaudoError

def _run_session(project: Path, files: list[Path] | None, *, config: Config) -> int:
    """What the window does, without the terminal."""
    command = prepare_session(project, files, config=config)
    code = subprocess.run(command.argv, cwd=project_dir(project.resolve())).returncode
    sync_session(project)
    return code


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
        f"assert 'instrucoes.md apply' in sys.argv[1] and 'instrucoes.md now' in sys.argv[2]\n"
        "p = next(Path('.laudo').glob('*/ai/textos/laudo.md'))\n"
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
    LauFile(folder).update({"laudo.md": TEXT, "outro.md": "Outro texto."})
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
    text = build_instructions(project, ["laudo.md"])
    assert "/ai/textos/laudo.md`" in text and "outro.md" not in text
    assert "image_group" in text and "${" in text
    assert "fachada, sala" in text and "externo" in text
    assert "Pedido inicial" not in text
    assert "## Pedido inicial\n\nRevise." in build_instructions(project, ["laudo.md"], "Revise.")


def test_prompts_are_single_line_ascii(tmp_path: Path) -> None:
    lau = tmp_path / 'Laudo nº 12 – perícia.lau'
    for text in (first_prompt(lau), system_note(lau)):
        assert text.isascii() and "\n" not in text and '"' not in text
    assert instructions_file(lau).relative_to(tmp_path).as_posix() in first_prompt(lau)


def test_target_files(project: Path) -> None:
    assert target_files(project) == ["laudo.md", "outro.md"]
    assert target_files(project, [Path("laudo")]) == ["laudo.md"]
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
    assert build_command(f'"{sys.executable}"', "hello", "note")[1:] == ["hello"]
    with pytest.raises(LaudoError, match="não encontrado"):
        build_command("programa-que-nao-existe-123 {prompt}", "hello", "note")
    extra = {"{mcp_config}": "c.json", "{mcp_url}": "http://u"}
    cmd = build_command(f'"{sys.executable}" --mcp {{mcp_config}} --url={{mcp_url}}', "hello", "note", extra)
    assert cmd[1:] == ["--mcp", "c.json", "--url=http://u", "hello"]


def test_session_prose_edit_is_kept_and_can_be_undone(project: Path, tmp_path: Path) -> None:
    assert _run_session(project, [Path("laudo.md")], config=_agent(tmp_path, "prose")) == 0
    assert instructions_file(project).is_file()
    end_session(project)
    assert not (project / ".laudo").exists()  # the backup is in the .lau file
    result = check_session(project)
    assert result.changed == ["laudo.md"]
    assert result.problems == []
    assert "encontrava-se" in (LauFile(project).read_text("laudo.md") or "")
    assert "intactas" in result.summary()

    assert restore_backup(project) == ["laudo.md"]
    assert LauFile(project).read_text("laudo.md") == TEXT
    assert not has_backup(project)


def test_session_reports_broken_markup(project: Path, tmp_path: Path) -> None:
    _run_session(project, None, config=_agent(tmp_path, "breaks"))
    result = check_session(project)
    assert "laudo: removido: referência ${sala}" in result.problems
    assert "laudo: removido: macro image(sala)" in result.problems
    assert "ATENÇÃO" in result.summary()


def test_session_reports_files_out_of_scope(project: Path, tmp_path: Path) -> None:
    _run_session(project, [Path("laudo.md")], config=_agent(tmp_path, "other"))
    assert check_session(project).problems == ["outro: alterado, mas não fazia parte da sessão"]


def test_session_without_changes(project: Path, tmp_path: Path) -> None:
    _run_session(project, None, config=_agent(tmp_path, "noop"))
    result = check_session(project)
    assert result.changed == [] and "Nenhum" in result.summary()


def test_check_and_undo_need_a_session(project: Path) -> None:
    with pytest.raises(LaudoError, match="Nenhuma sessão"):
        check_session(project)
    with pytest.raises(LaudoError, match="desfazer"):
        restore_backup(project)


def _start(project: Path, tmp_path: Path) -> tuple[Path, LauFile]:
    prepare_session(project, config=_agent(tmp_path, "noop"))
    return work_dir(project), LauFile(project)


def test_sync_goes_both_ways(project: Path, tmp_path: Path) -> None:
    work, store = _start(project, tmp_path)
    before = store.path.stat().st_mtime_ns
    assert sync_session(project) == []
    assert store.path.stat().st_mtime_ns == before  # nothing to do: nothing written

    (work / "outro.md").write_text("da IA", encoding="utf-8")
    store.update({"laudo.md": "do perito", "novo.md": "criado na janela"})
    assert sync_session(project) == []
    assert store.read_text("outro.md") == "da IA"
    assert (work / "laudo.md").read_text(encoding="utf-8") == "do perito"
    assert (work / "novo.md").is_file()

    store.update({"novo.md": None})
    (work / "outro.md").unlink()
    assert sync_session(project) == []
    assert not (work / "novo.md").exists()
    assert store.text_names() == ["laudo.md"]
    assert restore_backup(project) == ["laudo.md", "outro.md"]
    assert (work / "outro.md").read_text(encoding="utf-8") == "Outro texto."


def test_sync_conflict_keeps_both_versions(project: Path, tmp_path: Path) -> None:
    work, store = _start(project, tmp_path)
    (work / "outro.md").write_text("da IA", encoding="utf-8")
    store.update({"outro.md": "do perito"})
    assert sync_session(project) == ["outro.md"]
    assert store.read_text("outro.md") == "da IA"
    assert store.read_state(CONFLICTS_PREFIX) == {"outro.md": b"do perito"}
    assert any("fora da sessão" in p for p in check_session(project).problems)


def test_session_in_older_project_packs_on_first_change(tmp_path: Path) -> None:
    project = tmp_path / "antigo"
    project.mkdir()
    (project / "laudo.md").write_text(TEXT, encoding="utf-8")
    _run_session(project, None, config=_agent(tmp_path, "prose"))
    assert check_session(project).changed == ["laudo.md"]
    assert "encontrava-se" in (LauFile(project).read_text("laudo.md") or "")
    assert not (project / "laudo.md").exists()
