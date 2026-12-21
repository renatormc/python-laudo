from pathlib import Path

import pytest
from docx import Document

from laudo.core import gen_laudo
from laudo.errors import LaudoError
from laudo.lau_file import LauFile
from laudo.project_files import write_variables
from laudo.variables import Variable, from_text, make_variable, parse_variables, render_variables, to_text


@pytest.mark.parametrize(("kind", "text", "value"), [
    ("texto", " 007 ", "007"),
    ("inteiro", "-12", -12),
    ("inteiro", "1.234", 1234),
    ("inteiro", "", ""),
    ("decimal", "1.234,5", 1234.5),
    ("decimal", "10.5", 10.5),
    ("data", "02/12/2026", "02/12/2026"),
    ("logico", "Sim", True),
    ("lista", "a\n\n b ", ["a", "b"]),
    ("json", '{"a": [1, null]}', {"a": [1, None]}),
])
def test_from_text(kind: str, text: str, value: object) -> None:
    result = from_text(kind, text)
    assert result == value and type(result) is type(value)
    variable = Variable(kind, result)
    assert from_text(kind, to_text(variable)) == value  # what the form shows reads back the same
    assert parse_variables(render_variables({"v": variable})) == {"v": variable}


@pytest.mark.parametrize(("kind", "text"), [
    ("inteiro", "1,5"), ("inteiro", "x"), ("decimal", "nan"), ("decimal", "1.234"),
    ("data", "31/02/2026"), ("data", "2026-12-02"), ("json", "{"),
])
def test_from_text_rejects(kind: str, text: str) -> None:
    with pytest.raises(ValueError):
        from_text(kind, text)


def test_plain_json_values_get_their_natural_type() -> None:
    text = '{"a": "x", "b": 1, "c": 1.5, "d": true, "e": ["x"], "f": [1], "g": "l1\\nl2", "h": {"valor": 1}}'
    kinds = {name: v.kind for name, v in parse_variables(text).items()}
    assert kinds == {
        "a": "texto", "b": "inteiro", "c": "decimal", "d": "logico", "e": "lista", "f": "json",
        "g": "texto_longo", "h": "json",
    }
    # a type that does not match the value is corrected
    assert parse_variables('{"a": {"tipo": "inteiro", "valor": "x"}}') == {"a": Variable("texto", "x")}


def test_invalid_files() -> None:
    for text in ("{", "[1]"):
        with pytest.raises(LaudoError, match="variaveis.json"):
            parse_variables(text)
    with pytest.raises(LaudoError, match="Valor de variável inválido"):
        render_variables({"a": Variable("json", object())})  # type: ignore[arg-type]


def test_new_values_keep_the_type_when_they_fit() -> None:
    date = Variable("data", "", "dia do exame")
    assert make_variable("02/12/2026", date) == Variable("data", "02/12/2026", "dia do exame")
    assert make_variable("amanhã", date) == Variable("texto", "amanhã", "dia do exame")


def test_lists_in_templates(tmp_path: Path) -> None:
    write_variables(tmp_path, {"nomes": Variable("lista", ["Ana", "Rui"]), "outro": Variable("texto", "Eva, Ivo")})
    template = Document()
    template.add_paragraph("{{ nomes }}")
    template.add_paragraph("{{ str_list(nomes, outro)|join('+') }}")
    template.add_paragraph("{{ a }}")
    template.save(str(tmp_path / "template.docx"))
    LauFile(tmp_path).update({"a.md": "{{ nomes }}"})
    gen_laudo(tmp_path, tmp_path / "x.docx")
    assert [p.text for p in Document(str(tmp_path / "x.docx")).paragraphs] == ["Ana, Rui", "Ana+Rui+Eva+Ivo", "Ana, Rui"]
