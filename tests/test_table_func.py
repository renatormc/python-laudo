import io
import zipfile
from pathlib import Path

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from laudo.core import gen_laudo
from laudo.lau_file import LauFile
from laudo.core import _replace_pos_vars
from laudo.errors import TableNotFoundError


def _add_titled_table(doc, title: str, rows: list[list[str]]) -> None:
    table = doc.add_table(rows=len(rows), cols=len(rows[0]))
    table.style = "Table Grid"
    for r, row in enumerate(rows):
        for c, text in enumerate(row):
            table.cell(r, c).text = text
    caption = OxmlElement("w:tblCaption")
    caption.set(qn("w:val"), title)
    table._tbl.tblPr.append(caption)


def _save(doc, folder: Path, name: str) -> None:
    buf = io.BytesIO()
    doc.save(buf)
    LauFile(folder).update({name: buf.getvalue()})


@pytest.fixture
def tables_project(sample_project: Path) -> Path:
    doc = Document()
    doc.add_paragraph("texto que não deve ser copiado")
    _add_titled_table(doc, "Valores", [["Item", "Valor"], ["A", "10"]])
    doc.add_paragraph("outro texto")
    _add_titled_table(doc, "Pessoas envolvidas", [["Nome"], ["Fulano"]])
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "sem título"
    _save(doc, sample_project, "tabelas.docx")
    return sample_project


def _write_template(folder: Path, *paragraphs: str) -> None:
    doc = Document()
    for text in paragraphs:
        doc.add_paragraph(text)
    _save(doc, folder, "template.docx")


def _tables_text(path: Path) -> list[list[list[str]]]:
    return [[[c.text for c in row.cells] for row in t.rows] for t in Document(str(path)).tables]


def test_tabela_copies_only_the_titled_table(tables_project: Path):
    _write_template(tables_project, "Antes", '{{p tabela("Valores") }}', "Depois")
    out = gen_laudo(tables_project, tables_project / "laudo.docx")

    assert _tables_text(out) == [[["Item", "Valor"], ["A", "10"]]]
    texts = [p.text for p in Document(str(out)).paragraphs]
    assert "Antes" in texts and "Depois" in texts
    assert "texto que não deve ser copiado" not in texts
    etree.fromstring(zipfile.ZipFile(out).read("word/document.xml"))


def test_tabela_title_is_case_and_space_insensitive(tables_project: Path):
    _write_template(tables_project, '{{p tabela("  pessoas   ENVOLVIDAS ") }}')
    out = gen_laudo(tables_project, tables_project / "laudo.docx")
    assert _tables_text(out) == [[["Nome"], ["Fulano"]]]


@pytest.mark.parametrize("macro", ["table", "tabela"])
def test_table_macro_in_markdown(tables_project: Path, macro: str):
    md = f"Veja:\n\n{macro}(Valores)\n\nimage(logo)\n\n{macro}(Pessoas envolvidas)\n\nFim."
    LauFile(tables_project).update({"intro.md": md})
    _write_template(tables_project, "{{p intro|markdown }}")
    out = gen_laudo(tables_project, tables_project / "laudo.docx")
    tables = _tables_text(out)
    assert [["Item", "Valor"], ["A", "10"]] in tables
    assert [["Nome"], ["Fulano"]] in tables
    texts = [p.text for p in Document(str(out)).paragraphs]
    assert not any("table(" in t or "tabela(" in t for t in texts)


def test_table_global_in_template(tables_project: Path):
    _write_template(tables_project, '{{p table("Valores") }}')
    out = gen_laudo(tables_project, tables_project / "laudo.docx")
    assert _tables_text(out) == [[["Item", "Valor"], ["A", "10"]]]


def test_replace_pos_vars_table():
    expected = ("x\n{{p table('Pessoas envolvidas') }}\ny", 1)
    assert _replace_pos_vars("x\ntable( Pessoas envolvidas )\ny") == expected
    assert _replace_pos_vars("x\ntabela( Pessoas envolvidas )\ny") == expected
    assert _replace_pos_vars("a tabela(s) abaixo e a table(s)") == ("a tabela(s) abaixo e a table(s)", 0)


def test_tabela_unknown_title_lists_available(tables_project: Path):
    _write_template(tables_project, '{{p tabela("Inexistente") }}')
    with pytest.raises(TableNotFoundError, match="Valores, Pessoas envolvidas"):
        gen_laudo(tables_project, tables_project / "laudo.docx")


def test_tabela_without_file(sample_project: Path):
    _write_template(sample_project, '{{p tabela("Valores") }}')
    with pytest.raises(TableNotFoundError, match="tabelas.docx não encontrado"):
        gen_laudo(sample_project, sample_project / "laudo.docx")


def test_tabela_duplicate_titles(sample_project: Path):
    doc = Document()
    _add_titled_table(doc, "X", [["1"]])
    _add_titled_table(doc, "x", [["2"]])
    _save(doc, sample_project, "tabelas.docx")
    _write_template(sample_project, '{{p tabela("X") }}')
    with pytest.raises(TableNotFoundError, match="mais de uma tabela"):
        gen_laudo(sample_project, sample_project / "laudo.docx")


def _body_layout(path: Path) -> list[str]:
    """Top-level body items: 'TABLE' or the paragraph text."""
    body = Document(str(path)).element.body
    return ["TABLE" if el.tag == qn("w:tbl") else "".join(el.xpath(".//w:t/text()")) for el in body if el.tag in (qn("w:p"), qn("w:tbl"))]


def test_table_has_blank_line_before_and_after(tables_project: Path):
    LauFile(tables_project).update({"intro.md": "Texto acima.\n\ntable(Valores)\n\nTexto abaixo."})
    _write_template(tables_project, "{{p intro|markdown }}")
    out = gen_laudo(tables_project, tables_project / "laudo.docx")
    layout = _body_layout(out)
    i = layout.index("TABLE")
    assert layout[i - 2 : i + 3] == ["Texto acima.", "", "TABLE", "", "Texto abaixo."]


def test_table_space_false(tables_project: Path):
    _write_template(tables_project, "Antes", '{{p table("Valores", space=False) }}', "Depois")
    out = gen_laudo(tables_project, tables_project / "laudo.docx")
    assert _body_layout(out) == ["Antes", "TABLE", "Depois"]


def _template_with_style_and_header(path: Path) -> None:
    from docx.enum.style import WD_STYLE_TYPE

    doc = Document()
    style = doc.styles.add_style("Estilo Laudo", WD_STYLE_TYPE.PARAGRAPH)
    style.font.bold = True
    doc.sections[0].header.paragraphs[0].text = "{{ numero_laudo }}"
    doc.sections[0].left_margin = 1270000
    doc.add_paragraph("{{p laudo|markdown }}", style="Estilo Laudo")
    doc.save(str(path))


def test_create_tables_file_copies_template_styles(tmp_path: Path):
    from laudo.globals.table_func import EXAMPLE_TABLE_TITLE, create_tables_file, table_title

    template = tmp_path / "template.docx"
    _template_with_style_and_header(template)
    dest = create_tables_file(tmp_path / "tabelas.docx", template)

    doc = Document(str(dest))
    assert "Estilo Laudo" in [s.name for s in doc.styles]
    assert doc.sections[0].left_margin == 1270000
    assert not any("{{" in p.text for p in doc.paragraphs)
    sect_pr = doc.element.body.find(qn("w:sectPr"))
    assert sect_pr.find(qn("w:headerReference")) is None
    tables = list(doc.element.body.iterchildren(qn("w:tbl")))
    assert [table_title(t) for t in tables] == [EXAMPLE_TABLE_TITLE]
    assert doc.tables[0].style.name == "Table Grid"


def test_create_tables_file_without_template(tmp_path: Path):
    from laudo.globals.table_func import create_tables_file, find_tables_file

    create_tables_file(tmp_path / "tabelas.docx", None)
    assert find_tables_file(tmp_path) == tmp_path / "tabelas.docx"


def test_created_tables_file_works_with_table_macro(sample_project: Path):
    from laudo.globals.table_func import create_tables_file

    create_tables_file(sample_project / "tabelas.docx", None)  # loose: used while not in context.zip
    LauFile(sample_project).update({"intro.md": "Veja:\n\ntable(Exemplo)\n"})
    _write_template(sample_project, "{{p intro|markdown }}")
    out = gen_laudo(sample_project, sample_project / "laudo.docx")
    assert _tables_text(out) == [[["Coluna 1", "Coluna 2"], ["valor", "valor"]]]
