"""Markdown text editor with a context menu to insert laudo macros (image, image_group, table…)."""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtGui import QContextMenuEvent, QTextCursor
from PySide6.QtWidgets import QInputDialog, QMenu, QPlainTextEdit, QWidget

_MENU_TEXT_MAX = 60
_MAX_COLUMNS = 6
_DEFAULT_COLUMNS = 2
_LINE_MARKER_RE = re.compile(r"^\s*(?:#{1,6}|[-*+])\s+")


@dataclass(frozen=True)
class PicItem:
    refname: str
    group: str  # "" for pictures directly in fotos/
    caption: str = ""


@dataclass
class InsertSources:
    """What the insert menus offer; each callable is evaluated when the menu opens."""

    pics: Callable[[], list[PicItem]] = field(default=lambda: [])
    tables: Callable[[], tuple[list[str], str | None]] = field(default=lambda: ([], None))
    variables: Callable[[], list[str]] = field(default=lambda: [])


def load_pics(project: Path) -> list[PicItem]:
    """Pictures of ``fotos/`` with group and caption (no thumbnails are generated)."""
    from .. import db
    from ..images import fotos_dir, list_images

    fotos = fotos_dir(project)
    images = list_images(project)
    if not images:
        return []
    infos = db.get_pic_infos(project)
    items = []
    for img in images:
        rel = img.relative_to(fotos).parent
        group = "" if rel == Path(".") else rel.as_posix()
        items.append(PicItem(img.stem, group, infos.get(img.stem, db.PicInfo()).caption))
    items.sort(key=lambda p: (p.group, p.refname))
    return items


def load_tables(project: Path) -> tuple[list[str], str | None]:
    """Titles of the tables in ``tabelas.docx``, or an explanation of why there are none."""
    from ..globals.table_func import TABLES_FILENAME, find_tables_file, table_titles

    try:
        path = find_tables_file(project)
        if path is None:
            return [], f"{TABLES_FILENAME} não existe (use Editar tabelas)"
        titles = table_titles(path)
    except Exception as e:  # noqa: BLE001 - a broken file must not break the menu
        return [], f"erro ao ler {TABLES_FILENAME}: {e}"
    return (titles, None) if titles else ([], f"nenhuma tabela com título em {TABLES_FILENAME}")


def _short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= _MENU_TEXT_MAX else text[: _MENU_TEXT_MAX - 1] + "…"


def _placeholder(menu: QMenu, text: str) -> None:
    action = menu.addAction(text)
    action.setEnabled(False)


class MarkdownEdit(QPlainTextEdit):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.sources = InsertSources()

    # ------------------------------------------------------------ editing helpers
    def insert_line(self, text: str) -> None:
        """Insert ``text`` alone on a line: replaces a blank current line, else goes below it."""
        cursor = self.textCursor()
        cursor.clearSelection()
        cursor.beginEditBlock()
        if cursor.block().text().strip():
            cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
            cursor.insertText("\n" + text)
        else:
            cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
            cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText(text)
        cursor.endEditBlock()
        self.setTextCursor(cursor)

    def insert_inline(self, text: str) -> None:
        self.textCursor().insertText(text)

    def wrap_selection(self, marker: str) -> None:
        cursor = self.textCursor()
        selected = cursor.selectedText()
        cursor.insertText(f"{marker}{selected}{marker}")
        if not selected:
            cursor.movePosition(QTextCursor.MoveOperation.Left, n=len(marker))
            self.setTextCursor(cursor)

    def set_line_prefix(self, prefix: str) -> None:
        """Replace the heading/list marker of every selected line with ``prefix`` ("" removes it)."""
        cursor = self.textCursor()
        doc = self.document()
        first = doc.findBlock(cursor.selectionStart())
        last = doc.findBlock(cursor.selectionEnd())
        cursor.beginEditBlock()
        block = first
        while block.isValid():
            line = QTextCursor(block)
            line.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
            line.insertText(prefix + _LINE_MARKER_RE.sub("", block.text(), count=1))
            if block == last:
                break
            block = block.next()
        cursor.endEditBlock()

    # ------------------------------------------------------------ context menu
    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        if not self.textCursor().hasSelection():
            self.setTextCursor(self.cursorForPosition(event.pos()))
        menu = self.createStandardContextMenu(event.pos())
        menu.addSeparator()
        self.add_insert_menus(menu)
        menu.exec(event.globalPos())
        menu.deleteLater()

    def add_insert_menus(self, menu: QMenu) -> None:
        pics = self.sources.pics()
        self._pics_menu(menu.addMenu("Inserir &imagem"), pics, lambda p: self.insert_line(f"image({p.refname})"))
        self._groups_menu(menu.addMenu("Inserir &grupo de imagens"), pics)
        self._tables_menu(menu.addMenu("Inserir &tabela"))
        self._pics_menu(menu.addMenu("&Citar foto"), pics, lambda p: self.insert_inline(f"${{{p.refname}}}"))
        self._variables_menu(menu.addMenu("Inserir &variável"))
        self._format_menu(menu.addMenu("&Formatação"))

    def _pics_menu(self, menu: QMenu, pics: list[PicItem], insert: Callable[[PicItem], None]) -> None:
        if not pics:
            _placeholder(menu, "nenhuma foto em fotos/")
            return
        submenus: dict[str, QMenu] = {}
        for pic in pics:
            target = menu
            if pic.group:
                if pic.group not in submenus:
                    submenus[pic.group] = menu.addMenu(pic.group)
                target = submenus[pic.group]
            label = pic.refname + (f" — {pic.caption}" if pic.caption else "")
            action = target.addAction(_short(label))
            action.setToolTip(pic.caption)
            action.triggered.connect(lambda _c=False, p=pic: insert(p))

    def _groups_menu(self, menu: QMenu, pics: list[PicItem]) -> None:
        counts: dict[str, int] = {}
        for pic in pics:
            if pic.group:
                counts[pic.group] = counts.get(pic.group, 0) + 1
        if not counts:
            _placeholder(menu, "nenhum grupo (subpasta de fotos/)")
            return
        for group, count in counts.items():
            action = menu.addAction(f"{group} ({count} foto{'s' if count > 1 else ''})")
            action.triggered.connect(lambda _c=False, g=group: self._insert_group(g))

    def _insert_group(self, group: str) -> None:
        cols, ok = QInputDialog.getInt(
            self, "Inserir grupo de imagens", f"Colunas para o grupo '{group}':",
            _DEFAULT_COLUMNS, 1, _MAX_COLUMNS,
        )
        if ok:
            self.insert_line(f"image_group({group}, {cols})")

    def _tables_menu(self, menu: QMenu) -> None:
        titles, reason = self.sources.tables()
        if not titles:
            _placeholder(menu, reason or "nenhuma tabela")
            return
        for title in titles:
            action = menu.addAction(_short(title))
            action.triggered.connect(lambda _c=False, t=title: self.insert_line(f"table({t})"))

    def _variables_menu(self, menu: QMenu) -> None:
        names = self.sources.variables()
        if not names:
            _placeholder(menu, "nenhuma variável no laudo")
            return
        for name in names:
            action = menu.addAction(name)
            action.triggered.connect(lambda _c=False, n=name: self.insert_inline(f"{{{{ {n} }}}}"))

    def _format_menu(self, menu: QMenu) -> None:
        for level in (1, 2, 3):
            prefix = "#" * level + " "
            menu.addAction(f"Título {level}", lambda p=prefix: self.set_line_prefix(p))
        menu.addAction("Texto normal (sem título/lista)", lambda: self.set_line_prefix(""))
        menu.addSeparator()
        menu.addAction("Negrito", lambda: self.wrap_selection("**"))
        menu.addAction("Itálico", lambda: self.wrap_selection("*"))
        menu.addAction("Item de lista", lambda: self.set_line_prefix("- "))
        menu.addSeparator()
        menu.addAction("Seção [[nome]]…", self._insert_section)

    def _insert_section(self) -> None:
        name, ok = QInputDialog.getText(
            self, "Inserir seção", "Nome da seção (vira a variável usada no modelo):"
        )
        name = "_".join(name.split())
        if ok and name:
            self.insert_line(f"[[{name}]]")
