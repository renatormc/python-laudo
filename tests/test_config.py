from pathlib import Path

import pytest
from docx import Document

from laudo.config import (
    Config,
    config_path,
    default_compile_paths,
    default_output,
    load_config,
    output_stem,
    save_config,
)
from laudo.errors import LaudoError
from laudo.template import get_template


def test_config_lives_in_user_home(isolated_home: Path):
    assert config_path() == isolated_home / ".config" / "laudo" / "config.json"


def test_defaults_without_file():
    config = load_config()
    assert config == Config()
    assert config.templates_path is None


def test_legacy_env_var_used_when_no_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("LAUDOS_TEMPLATES_FOLDER", str(tmp_path))
    assert load_config().templates_path == tmp_path


def test_save_and_load_roundtrip(tmp_path: Path):
    save_config(Config(templates_folder=str(tmp_path), output_name="laudo-{pasta}"))
    assert load_config() == Config(templates_folder=str(tmp_path), output_name="laudo-{pasta}")


def test_invalid_json_raises():
    config_path().parent.mkdir(parents=True)
    config_path().write_text("{nope", encoding="utf-8")
    with pytest.raises(LaudoError, match="configuração inválido"):
        load_config()


def test_output_name_with_folder_placeholder(tmp_path: Path):
    folder = tmp_path / "caso 123"
    folder.mkdir()
    config = Config(output_name="laudo-{pasta}.docx")
    assert output_stem(folder, config) == "laudo-caso 123"
    assert default_output(folder, pdf=True, config=config) == folder / "laudo-caso 123.pdf"
    assert default_compile_paths(folder, pdf=False, config=config) == (
        folder / "laudo-caso 123.docx",
        folder / "laudo-caso 123-final.docx",
    )


@pytest.mark.parametrize("name", ["", "   ", "a/b", "x:y", ".docx"])
def test_invalid_output_names_rejected(name: str):
    with pytest.raises(LaudoError):
        save_config(Config(output_name=name))


def test_templates_folder_from_config(tmp_path: Path):
    templates = tmp_path / "modelos"
    (templates / "pericia").mkdir(parents=True)
    Document().save(str(templates / "pericia" / "template.docx"))
    work = tmp_path / "work"
    (work / ".laudo").mkdir(parents=True)
    (work / ".laudo" / ".template").write_text("pericia\n", encoding="utf-8")
    save_config(Config(templates_folder=str(templates)))
    assert get_template("template", work) == templates / "pericia" / "template.docx"


def test_open_after_gen_roundtrip():
    assert load_config().open_after_gen is False
    save_config(Config(open_after_gen=True))
    assert load_config().open_after_gen is True


@pytest.mark.parametrize(("raw", "expected"), [("true", True), ("Sim", True), ("1", True), ("false", False), ("não", False), (True, True)])
def test_parse_bool_values(raw: object, expected: bool):
    from laudo.config import parse_value

    assert parse_value("open_after_gen", raw) is expected


def test_parse_bool_invalid():
    from laudo.config import parse_value

    with pytest.raises(LaudoError):
        parse_value("open_after_gen", "talvez")


def test_theme_config():
    from laudo.config import parse_value

    assert Config().theme == "sistema"
    assert parse_value("theme", "Escuro") == "escuro" and parse_value("theme", "") == "sistema"
    with pytest.raises(LaudoError, match="Tema inválido"):
        parse_value("theme", "azul")
    with pytest.raises(LaudoError):
        save_config(Config(theme="azul"))


def test_editor_font_config_and_validation():
    from laudo.config import parse_value

    assert parse_value("editor_font_size", "14") == 14
    assert parse_value("editor_font_size", "") == 0
    assert parse_value("editor_font_size", 0) == 0

    for bad in ("abc", "-1", "5", "73", True):
        with pytest.raises(LaudoError):
            parse_value("editor_font_size", bad)
    with pytest.raises(LaudoError):
        save_config(Config(editor_font_size=100))

    save_config(Config(editor_font="Georgia", editor_font_size=15))
    cfg = load_config()
    assert cfg.editor_font == "Georgia" and cfg.editor_font_size == 15
