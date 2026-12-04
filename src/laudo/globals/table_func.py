from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from laudo.custom_types import RenderEnv
from laudo.errors import TableNotFoundError
from laudo.subdoc import new_subdoc

if TYPE_CHECKING:
    from docxtpl import Subdoc
    from lxml.etree import _Element  # type: ignore[import-untyped]

TABLES_FILENAME = "tabelas.docx"


def table_title(tbl: _Element) -> str:
    """Title set in Word under Table Properties > Alt Text > Title (``w:tblCaption``)."""
    caption = tbl.find(f"{qn('w:tblPr')}/{qn('w:tblCaption')}")
    return (caption.get(qn("w:val")) or "").strip() if caption is not None else ""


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
            candidates = [self.workdir / TABLES_FILENAME, self.workdir / "context" / TABLES_FILENAME]
            found = next((p for p in candidates if p.is_file()), None)
            if found is None:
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
        body = Document(str(source)).element.body
        titles = [t for t in (table_title(tbl) for tbl in body.iterchildren(qn("w:tbl"))) if t]
        hint = (
            f"Títulos disponíveis: {', '.join(titles)}."
            if titles
            else "Nenhuma tabela do arquivo tem título (Propriedades da Tabela → Texto Alt → Título)."
        )
        return TableNotFoundError(f"Tabela '{name}' usada em table({name}) não encontrada em {source}. {hint}")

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
