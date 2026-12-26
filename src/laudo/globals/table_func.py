from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from laudo.lau_file import TABLES_DOCX, LauFile, lau_path, project_dir
from laudo.custom_types import RenderEnv
from laudo.errors import TableNotFoundError
from laudo.subdoc import new_subdoc

if TYPE_CHECKING:
    from docxtpl import Subdoc
    from lxml.etree import _Element  # type: ignore[import-untyped]

TABLES_FILENAME = TABLES_DOCX


def tables_candidates(workdir: Path) -> list[Path]:
    """Where ``tabelas.docx`` is looked for, in order."""
    lau = lau_path(workdir)
    if lau.is_dir():
        return [LauFile(lau).data_dir / TABLES_FILENAME]
    folder = project_dir(lau)
    return [lau, folder / TABLES_FILENAME, folder / "context" / TABLES_FILENAME]


def find_tables_file(workdir: Path) -> Path | None:
    """``tabelas.docx`` of the project (the synced copy of the ``.lau`` entry, or a loose file)."""
    return LauFile(workdir).document_path(TABLES_FILENAME)


def table_title(tbl: _Element) -> str:
    """Title set in Word under Table Properties > Alt Text > Title (``w:tblCaption``)."""
    caption = tbl.find(f"{qn('w:tblPr')}/{qn('w:tblCaption')}")
    return (caption.get(qn("w:val")) or "").strip() if caption is not None else ""


def table_titles(path: Path) -> list[str]:
    """Titles of the top-level tables of ``path``, in order (untitled tables skipped)."""
    body = Document(str(path)).element.body
    return [t for t in (table_title(tbl) for tbl in body.iterchildren(qn("w:tbl"))) if t]


def _key(name: str) -> str:
    return " ".join(name.split()).casefold()


class TableFunc:
    """``{{p table("nome") }}`` (alias ``tabela``): copy the table titled ``nome`` from ``tabelas.docx``."""

    def __init__(self, renv: RenderEnv, *, workdir: Path):
        self.renv = renv
        self.workdir = workdir
        self._source: Path | None = None
        self._titles: dict[str, int] | None = None

    def _find_source(self) -> Path:
        if self._source is None:
            found = find_tables_file(self.workdir)
            if found is None:
                candidates = tables_candidates(self.workdir)
                raise TableNotFoundError(
                    f"table(...): arquivo {TABLES_FILENAME} não encontrado. Locais procurados:\n"
                    + "\n".join(f"  - {p}" for p in candidates)
                )
            self._source = found
        return self._source

    def _index(self, source: Path) -> dict[str, int]:
        """Map normalized title -> position among the top-level tables (read once per render)."""
        if self._titles is None:
            titles: dict[str, int] = {}
            duplicates: set[str] = set()
            body = Document(str(source)).element.body
            for i, tbl in enumerate(body.iterchildren(qn("w:tbl"))):
                title = table_title(tbl)
                if not title:
                    continue
                if _key(title) in titles:
                    duplicates.add(title)
                titles.setdefault(_key(title), i)
            if duplicates:
                raise TableNotFoundError(
                    f"{source.name}: mais de uma tabela com o título: {', '.join(sorted(duplicates))}."
                )
            self._titles = titles
        return self._titles

    def _not_found(self, name: str, source: Path) -> TableNotFoundError:
        titles = table_titles(source)
        hint = (
            f"Títulos disponíveis: {', '.join(titles)}."
            if titles
            else "Nenhuma tabela do arquivo tem título (Propriedades da Tabela → Texto Alt → Título)."
        )
        return TableNotFoundError(f"Tabela '{name}' usada em table({name}) não encontrada em {source.name}. {hint}")

    def __call__(self, name: str, space: bool = True) -> Subdoc:
        """``space`` adds an empty paragraph before and after the table.

        The ``{{p ...}}`` tag replaces its paragraph, and markdown text has no
        spacing between paragraphs, so without it the table sticks to the text.
        """
        source = self._find_source()
        position = self._index(source).get(_key(str(name)))
        if position is None:
            raise self._not_found(str(name), source)

        # A fresh copy holding only the wanted table: docxtpl's Subdoc then brings
        # along its styles, numbering and images when it is inserted.
        doc = Document(str(source))
        body = doc.element.body
        tables = list(body.iterchildren(qn("w:tbl")))
        keep = tables[position]
        for child in list(body):
            if child is not keep and child.tag != qn("w:sectPr"):
                body.remove(child)
        if space:
            keep.addprevious(OxmlElement("w:p"))
            keep.addnext(OxmlElement("w:p"))
        temp_path = self.renv.temp_folder / f"{uuid4().hex}.docx"
        doc.save(str(temp_path))
        return new_subdoc(self.renv.tpl, temp_path)


EXAMPLE_TABLE_TITLE = "Exemplo"
_NEW_FILE_HINT = (
    "Monte aqui as tabelas do laudo. Dê um título a cada uma (botão direito na tabela → "
    "Propriedades da Tabela → Texto Alt → Título) e insira no texto escrevendo, sozinho na linha, "
    "table(título). Só as tabelas são copiadas para o laudo; este texto pode ficar ou ser apagado."
)


def create_tables_file(dest: Path, template: Path | None) -> Path:
    """Create ``dest`` with the styles, numbering and page setup of ``template`` but none of its content.

    Headers/footers are dropped (they often hold template tags) and an example table titled
    ``EXAMPLE_TABLE_TITLE`` is added so the title mechanism is visible.
    """
    doc = Document(str(template)) if template is not None else Document()
    body = doc.element.body
    for child in list(body):
        if child.tag != qn("w:sectPr"):
            body.remove(child)
    sect_pr = body.find(qn("w:sectPr"))
    if sect_pr is not None:
        for tag in ("w:headerReference", "w:footerReference", "w:titlePg"):
            for ref in sect_pr.findall(qn(tag)):
                sect_pr.remove(ref)

    doc.add_paragraph(_NEW_FILE_HINT)
    table = doc.add_table(rows=2, cols=2)
    for style in ("Table Grid", "Tabela com grade"):
        try:
            table.style = style
            break
        except KeyError:
            continue
    for cell, text in zip(table._cells, ("Coluna 1", "Coluna 2", "valor", "valor")):
        cell.text = text
    caption = OxmlElement("w:tblCaption")
    caption.set(qn("w:val"), EXAMPLE_TABLE_TITLE)
    table._tbl.tblPr.append(caption)

    dest.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(dest))
    return dest
