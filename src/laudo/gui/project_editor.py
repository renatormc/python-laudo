"""Editor for the project's ``.lau`` file: the variables as a form and each ``.md`` text in a markdown editor.

The side list mirrors the archive: texts created, renamed or deleted outside the program show up
automatically (QFileSystemWatcher), and unmodified texts are reloaded when changed on disk. The
working copy of an AI session (``ai.work_dir``) is watched too and synced with the archive.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEvent, QFile, QFileSystemWatcher, QObject, QPoint, QSize, QTimer, Qt, Signal
from PySide6.QtGui import QFont, QFontDatabase, QKeySequence, QShortcut, QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextDocumentLayout,
    QPlainTextEdit,
    QSplitter,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..ai import sync_session, work_dir
from ..config import Config
from ..errors import LaudoError
from ..lau_file import CONFLICTS_PREFIX, JSON_SUFFIX, MD_SUFFIX, VARIABLES_JSON, LauFile, ProjectFileError, decode, display_name, lau_path
from ..project_files import (
    markdown_name_error,
    text_variable,
)
from ..variables import Variable, parse_variables, render_variables
from . import theme
from .markdown_editor import InsertSources, MarkdownEdit, load_pics, load_tables
from .markdown_highlighter import MarkdownHighlighter
from .variables_form import VariablesForm

_VARS_ROW = 0
_HEADER_ROW = 1
_FIRST_TEXT_ROW = 2


def _fixed_font() -> QFont:
    return QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)


def default_editor_font() -> QFont:
    font = _fixed_font()
    if font.pointSize() <= 0:
        font.setPointSize(10)
    return font


def editor_font(config: Config) -> QFont:
    base = default_editor_font()
    family = config.editor_font.strip()
    font = QFont(family) if family else QFont(base)
    size = config.editor_font_size if config.editor_font_size > 0 else base.pointSize()
    if size > 0:
        font.setPointSize(size)
    return font


def _usage(name: str) -> str:
    """How the template uses the file ``name``."""
    variable = text_variable(name)
    if name.lower().endswith(JSON_SUFFIX):
        return f"Dados em JSON. No modelo e nos textos: a variável {variable}"
    return f"No modelo: {{{{p {variable}|markdown }}}}"


def _split_name(name: str, default_suffix: str) -> tuple[str, str]:
    """``(stem, suffix)`` of a typed file name; ``.md`` and ``.json`` are recognized."""
    for suffix in (MD_SUFFIX, JSON_SUFFIX):
        if name.lower().endswith(suffix):
            return name[: -len(suffix)], suffix
    return name, default_suffix


# ---------------------------------------------------------------- markdown page
@dataclass
class _MdEntry:
    name: str  # file name in the .lau file, e.g. intro.md
    document: QTextDocument
    highlighter: MarkdownHighlighter
    saved_text: str  # content last seen in the .lau file


class _TextPage(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.title = QLabel()
        theme.set_role(self.title, "title")
        self.hint = QLabel()
        theme.set_role(self.hint, "muted")
        self.hint.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.editor = MarkdownEdit()
        self.editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self._blank = QTextDocument(self)
        self._blank.setDocumentLayout(QPlainTextDocumentLayout(self._blank))
        self._font_timer = QTimer(self)
        self._font_timer.setSingleShot(True)
        self._font_timer.timeout.connect(lambda: self.set_editor_font(self._font))
        self.set_editor_font(default_editor_font())
        self.editor.installEventFilter(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 0, 0, 0)
        layout.addWidget(self.title)
        layout.addWidget(self.hint)
        layout.addWidget(self.editor, 1)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """When the style sheet changes (another theme), Qt gives the editor back the font it had when
        first shown: put the chosen one again, after Qt is done."""
        if watched is self.editor and event.type() == QEvent.Type.FontChange:
            font = self.editor.font()
            if (font.family(), font.pointSize()) != (self._font.family(), self._font.pointSize()):
                self._font_timer.start(0)
        return super().eventFilter(watched, event)

    def set_editor_font(self, font: QFont) -> None:
        self._font = QFont(font)
        self.editor.setFont(font)
        self._blank.setDefaultFont(font)
        self.editor.setTabStopDistance(4 * self.editor.fontMetrics().horizontalAdvance(" "))

    def show_entry(self, entry: _MdEntry | None) -> None:
        if entry is None:
            self.editor.setDocument(self._blank)
            return
        self.title.setText(display_name(entry.name))
        self.hint.setText(_usage(entry.name))
        self.editor.setDocument(entry.document)


# ---------------------------------------------------------------- editor
class ProjectEditor(QWidget):
    """Edits the variables and the ``.md`` texts of a project; ``save_all()`` writes the modified ones."""

    dirty_changed = Signal()
    message = Signal(str)
    notice = Signal(str)  # worth keeping on screen (shown in a dialog)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._project: Path | None = None
        self._entries: list[_MdEntry] = []
        self._editor_font = default_editor_font()
        self._vars_dirty = False
        self._vars_on_disk: dict[str, Variable] = {}
        self._watcher = QFileSystemWatcher(self)
        self._watcher.directoryChanged.connect(lambda _p: self._on_disk_changed())
        self._watcher.fileChanged.connect(lambda _p: self._on_disk_changed())

        self.list = QListWidget()
        self.list.setIconSize(QSize(17, 17))
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._show_context_menu)
        self.list.currentRowChanged.connect(self._on_row_changed)
        self.list.itemDoubleClicked.connect(lambda _i: self.rename_text())

        buttons = QHBoxLayout()
        buttons.setSpacing(2)
        for icon, tip, slot in (
            ("plus", "Novo texto (Ctrl+N)", self.new_text),
            ("trash", "Excluir texto (Del) — vai para a lixeira", self.delete_text),
            ("pencil", "Renomear texto (F2)", self.rename_text),
        ):
            btn = QToolButton()
            btn.setIcon(theme.icon(icon, "muted"))
            theme.set_role(btn, "flat")
            btn.setToolTip(tip)
            btn.clicked.connect(slot)
            buttons.addWidget(btn)
        buttons.addStretch(1)

        side = QWidget()
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(0, 0, 0, 0)
        side_layout.addWidget(self.list, 1)
        side_layout.addLayout(buttons)

        theme.notifier.changed.connect(self._on_theme_changed)
        self.vars_form = VariablesForm()
        self.vars_form.changed.connect(self._on_vars_changed)
        self.text_page = _TextPage()
        self.pages = QStackedWidget()
        self.pages.addWidget(self.vars_form)
        self.pages.addWidget(self.text_page)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(side)
        splitter.addWidget(self.pages)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([220, 700])
        splitter.setHandleWidth(8)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(splitter)

        QShortcut(QKeySequence("F2"), self, self.rename_text, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence.StandardKey.Delete, self.list, self.delete_text, context=Qt.ShortcutContext.WidgetShortcut)

    # ------------------------------------------------------------ state
    def set_editor_font(self, font: QFont) -> None:
        """Apply ``font`` to the markdown editor and to every open ``.md`` document."""
        self._editor_font = QFont(font)
        self.text_page.set_editor_font(self._editor_font)
        for entry in self._entries:
            entry.document.setDefaultFont(self._editor_font)

    def current_text(self) -> str | None:
        """Name of the ``.md`` text shown in the editor (None when "Variáveis" is selected)."""
        entry = self._current_entry()
        return entry.name if entry is not None else None

    def text_names(self) -> list[str]:
        """Names of the files (``.md`` and ``.json``) listed in the editor."""
        return [e.name for e in self._entries]

    def open_text(self, name: str, line: int | None = None, find: str = "") -> str:
        """Show the text ``name`` (e.g. ``intro.md``), scrolled to ``line`` (1-based) and/or with the
        first occurrence of ``find`` (after that line) selected. Raises LaudoError when not found."""
        if self._project is None:
            raise LaudoError("Nenhum laudo aberto.")
        self._sync_files()
        file_name = Path(name).name
        if not file_name.lower().endswith((MD_SUFFIX, JSON_SUFFIX)):
            file_name += MD_SUFFIX
        row = self._row_of(file_name)
        if row is None:
            names = ", ".join(self.text_names()) or "nenhum"
            raise LaudoError(f"Texto não encontrado: {name}. Disponíveis: {names}.")
        self.list.setCurrentRow(row)
        editor = self.text_page.editor
        document = editor.document()
        cursor = QTextCursor(document)
        if line is not None:
            block = document.findBlockByNumber(max(0, min(line - 1, document.blockCount() - 1)))
            cursor = QTextCursor(block)
        if find:
            found = document.find(find, cursor)
            if found.isNull():
                found = document.find(find)
            if found.isNull():
                raise LaudoError(f"Trecho não encontrado em {file_name}: {find!r}")
            cursor = found
        editor.setTextCursor(cursor)
        editor.centerCursor()
        editor.setFocus()
        return file_name

    def modified_files(self) -> list[str]:
        names = [VARIABLES_JSON] if self._vars_dirty else []
        names += [e.name for e in self._entries if e.document.isModified()]
        return names

    def is_dirty(self) -> bool:
        return bool(self.modified_files())

    def load(self, project: Path, select: str | None = None) -> None:
        """Show the texts and variables of the ``.lau`` file ``project``; unsaved changes are discarded."""
        project = lau_path(project)
        self.close_project()
        self._project = project
        self._tidy(LauFile.absorb_old_state)
        self._tidy(LauFile.close_documents)  # left by a window that did not close properly
        self.text_page.editor.sources = InsertSources(
            pics=lambda: load_pics(project),
            tables=lambda: load_tables(project),
            variables=self.vars_form.names,
        )
        self._sync_files()
        row = _VARS_ROW
        if select is not None:
            row = self._row_of(select) or row
        elif self._entries:
            row = _FIRST_TEXT_ROW
        self.list.setCurrentRow(row)
        self._on_row_changed(row)
        self.dirty_changed.emit()

    def close_project(self) -> None:
        """Empty the editor; unsaved changes are discarded."""
        self._tidy(LauFile.close_documents)
        self._project = None
        self.text_page.show_entry(None)
        for entry in self._entries:
            entry.document.deleteLater()
        self._entries = []
        self.list.blockSignals(True)
        self.list.clear()
        self.list.blockSignals(False)
        self._set_vars({})
        watched = self._watcher.files() + self._watcher.directories()
        if watched:
            self._watcher.removePaths(watched)
        self.dirty_changed.emit()

    def _tidy(self, action: Callable[[LauFile], None]) -> None:
        """Housekeeping, which must not keep a laudo from opening or closing."""
        if self._project is None or not self._project.is_file():
            return
        try:
            action(LauFile(self._project))
        except (LaudoError, OSError) as e:
            self.message.emit(str(e))

    def reload_from_disk(self, discard: bool = False) -> None:
        """Sync with the files on disk now; ``discard`` drops unsaved edits so they are reloaded too."""
        if self._project is None:
            return
        if discard:
            for entry in self._entries:
                if entry.document.isModified():
                    entry.document.setPlainText(entry.saved_text)
                    entry.document.setModified(False)
            self._set_vars(self._vars_on_disk)
        self._sync_files()
        self._refresh_labels()
        self.dirty_changed.emit()

    def _set_vars(self, variables: dict[str, Variable]) -> None:
        self._vars_on_disk = variables
        self.vars_form.set_variables(variables)
        self._vars_dirty = False

    def save_all(self) -> list[str]:
        """Write everything modified and return the names; raises ProjectFileError for invalid
        variable names (nothing is written) and unreadable archives."""
        if self._project is None:
            return []
        if self.is_dirty():
            self._require_file()
        changes: dict[str, str | bytes | None] = {}
        variables: dict[str, Variable] | None = None
        if self._vars_dirty:
            variables = self.vars_form.variables()
            changes[VARIABLES_JSON] = render_variables(variables)
        modified = [e for e in self._entries if e.document.isModified()]
        changes.update({e.name: e.document.toPlainText() for e in modified})
        if changes:
            self._write(changes)
        if variables is not None:
            self._vars_on_disk = variables
            self._vars_dirty = False
        for entry in modified:
            entry.saved_text = entry.document.toPlainText()
            entry.document.setModified(False)
        self._watch()
        self._refresh_labels()
        self.dirty_changed.emit()
        return list(changes)

    def _write(self, changes: dict[str, str | bytes | None]) -> None:
        """Update the ``.lau`` file (and the copy of a running AI session)."""
        assert self._project is not None
        self._require_file()
        LauFile(self._project).update(changes)
        self._sync_session()

    def _require_file(self) -> None:
        """Writing after the file was moved would create another one, without captions and template."""
        if self._project is not None and not self._project.is_file():
            raise ProjectFileError(
                f"O arquivo {self._project} não existe mais. Se ele foi movido ou renomeado, volte-o ao lugar "
                "para salvar as alterações, ou abra-o no novo local."
            )

    def _on_vars_changed(self) -> None:
        self._vars_dirty = True
        self._refresh_labels()
        self.dirty_changed.emit()

    def _make_entry(self, name: str, text: str) -> _MdEntry:
        document = QTextDocument(self)
        document.setDocumentLayout(QPlainTextDocumentLayout(document))
        document.setDefaultFont(self._editor_font)
        document.setPlainText(text)
        document.setModified(False)
        highlighter = MarkdownHighlighter(document, dark=theme.is_dark())
        # Not contentsChanged: the highlighter's re-coloring also emits it.
        document.modificationChanged.connect(self._on_modification_changed)
        return _MdEntry(name, document, highlighter, text)

    def _on_modification_changed(self, _modified: bool) -> None:
        self._refresh_labels()
        self.dirty_changed.emit()

    # ------------------------------------------------------------ disk sync
    def _watch(self) -> None:
        if self._project is None:
            return
        store = LauFile(self._project)
        candidates = [store.folder, store.path]
        for copies in (work_dir(self._project), store.documents_dir):
            if copies.is_dir():
                candidates += [copies, *(p for p in copies.iterdir() if p.suffix in (".md", ".txt", ".json", ".docx"))]
        wanted = {str(p) for p in candidates if p.exists()}
        current = set(self._watcher.files()) | set(self._watcher.directories())
        if current - wanted:
            self._watcher.removePaths(sorted(current - wanted))
        if wanted - current:
            self._watcher.addPaths(sorted(wanted - current))

    def _on_disk_changed(self) -> None:
        try:
            self._sync_files()
        except (LaudoError, OSError) as e:
            self.message.emit(str(e))
            self._watch()  # a replaced file drops out of the watcher

    def _sync_session(self) -> None:
        assert self._project is not None
        conflicts = sync_session(self._project)
        if conflicts:
            self.notice.emit(
                f"{', '.join(map(display_name, conflicts))}: alterado ao mesmo tempo pela IA e fora dela. Ficou a versão da IA; "
                f"a outra está dentro do {self._project.name}, em {CONFLICTS_PREFIX}."
            )

    def _sync_documents(self) -> None:
        """Take what was saved in Word (template.docx, tabelas.docx) into the ``.lau`` file."""
        assert self._project is not None
        try:
            result = LauFile(self._project).sync_documents()
        except (ProjectFileError, OSError) as e:
            self.message.emit(str(e))  # e.g. locked by Word; must not hold back the texts
            return
        if result.updated:
            self.message.emit(f"{', '.join(result.updated)}: alterações guardadas no {self._project.name}.")
        if result.conflicts:
            self.notice.emit(
                f"{', '.join(result.conflicts)}: alterado também dentro do {self._project.name}. Ficou a versão editada; "
                f"a outra está dentro dele, em {CONFLICTS_PREFIX}."
            )

    def _sync_files(self) -> None:
        """Match the entries and variables with the ``.lau`` file (modified ones are kept)."""
        if self._project is None:
            return
        self._require_file()
        self._sync_session()
        self._sync_documents()
        on_disk = {n: decode(data, errors="replace") for n, data in LauFile(self._project).read_all().items()}
        variables = parse_variables(on_disk.pop(VARIABLES_JSON, ""))
        kept: list[_MdEntry] = []
        changed = False
        for entry in self._entries:
            if entry.name in on_disk or entry.document.isModified():
                kept.append(entry)
            else:
                if self.text_page.editor.document() is entry.document:
                    self.text_page.show_entry(None)
                entry.document.deleteLater()
                changed = True
        known = {e.name for e in kept}
        for name, text in on_disk.items():
            if name not in known:
                kept.append(self._make_entry(name, text))
                changed = True
        kept.sort(key=lambda e: e.name.lower())
        self._entries = kept
        for entry in kept:
            if entry.name in on_disk:
                self._reload_if_changed(entry, on_disk[entry.name])
        if changed or self.list.count() == 0:
            self._rebuild_list()
        if variables != self._vars_on_disk:
            if not self._vars_dirty:
                self._set_vars(variables)
            else:
                self._vars_on_disk = variables  # warn only once
                self.message.emit("As variáveis foram alteradas fora do laudo; ao salvar, valem as do formulário.")
        self._watch()

    def _reload_if_changed(self, entry: _MdEntry, text: str) -> None:
        """Reload an unmodified text that changed on disk; warn when it has unsaved edits."""
        if text == entry.saved_text:
            return
        entry.saved_text = text
        if text == entry.document.toPlainText():
            return
        if entry.document.isModified():
            self.message.emit(f"{display_name(entry.name)} foi alterado fora do laudo; ao salvar, a versão do editor o substituirá.")
        else:
            entry.document.setPlainText(text)
            entry.document.setModified(False)
            self.message.emit(f"{display_name(entry.name)} recarregado (alterado fora do laudo).")

    def _on_theme_changed(self) -> None:
        for entry in self._entries:
            entry.highlighter.set_dark(theme.is_dark())

    # ------------------------------------------------------------ list
    def _rebuild_list(self) -> None:
        current = self._current_entry()
        current_row = self.list.currentRow()
        self.list.blockSignals(True)
        self.list.clear()
        vars_item = QListWidgetItem(theme.icon("vars", "muted"), "Variáveis")
        self.list.addItem(vars_item)
        header = QListWidgetItem("TEXTOS")
        header.setFlags(Qt.ItemFlag.NoItemFlags)
        small = header.font()
        small.setPointSizeF(max(small.pointSizeF() * 0.85, 6))
        small.setBold(True)
        small.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.6)
        header.setFont(small)
        self.list.addItem(header)
        file_icon = theme.icon("text", "muted")
        for entry in self._entries:
            item = QListWidgetItem(file_icon, display_name(entry.name))
            item.setToolTip(_usage(entry.name))
            self.list.addItem(item)
        if not self._entries:
            empty = QListWidgetItem("nenhum texto — clique em +")
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(empty)
        self._refresh_labels()
        row = self._row_of(current.name) if current is not None else None
        if row is None:
            row = current_row if current_row in (_VARS_ROW,) else _VARS_ROW
        self.list.setCurrentRow(row)
        self.list.blockSignals(False)
        self._on_row_changed(row)

    def _refresh_labels(self) -> None:
        if self.list.count() == 0:
            return
        self.list.item(_VARS_ROW).setText("Variáveis *" if self._vars_dirty else "Variáveis")
        for i, entry in enumerate(self._entries):
            item = self.list.item(_FIRST_TEXT_ROW + i)
            if item is not None:
                item.setText(display_name(entry.name) + (" *" if entry.document.isModified() else ""))

    def _row_of(self, name: str) -> int | None:
        for i, entry in enumerate(self._entries):
            if entry.name == name:
                return _FIRST_TEXT_ROW + i
        return None

    def _current_entry(self) -> _MdEntry | None:
        index = self.list.currentRow() - _FIRST_TEXT_ROW
        return self._entries[index] if 0 <= index < len(self._entries) else None

    def _on_row_changed(self, row: int) -> None:
        if row == _VARS_ROW:
            self.pages.setCurrentWidget(self.vars_form)
            return
        entry = self._current_entry()
        if entry is None:
            return
        self.text_page.show_entry(entry)
        self.pages.setCurrentWidget(self.text_page)

    def _show_context_menu(self, pos: QPoint) -> None:
        menu = QMenu(self)
        menu.addAction("Novo texto", self.new_text)
        if self._current_entry() is not None:
            menu.addAction("Renomear", self.rename_text)
            menu.addAction("Excluir", self.delete_text)
        menu.exec(self.list.mapToGlobal(pos))

    def _ask_name(self, title: str, current: str | None = None) -> str | None:
        """Ask for a file name; ``current`` is the one being renamed (which keeps its extension)."""
        stem, suffix = _split_name(current or "", MD_SUFFIX)
        while True:
            text, ok = QInputDialog.getText(
                self, title, "Nome (espaços viram _ na variável usada no modelo):", text=stem
            )
            if not ok:
                return None
            stem, typed_suffix = _split_name(text.strip(), suffix)
            if current is None:
                suffix = typed_suffix
            if f"{stem}{suffix}" == current:
                return None
            error = markdown_name_error(self.text_names(), stem, current, suffix)
            if error is None:
                return f"{stem}{suffix}"
            QMessageBox.warning(self, title, error)

    def new_text(self) -> None:
        if self._project is None:
            return
        name = self._ask_name("Novo texto")
        if name is None:
            return
        try:
            self._write({name: "{}\n" if name.endswith(JSON_SUFFIX) else ""})
            self._sync_files()
        except (LaudoError, OSError) as e:
            QMessageBox.critical(self, "Novo texto", str(e))
            return
        row = self._row_of(name)
        if row is not None:
            self.list.setCurrentRow(row)
        self.text_page.editor.setFocus()

    def rename_text(self) -> None:
        entry = self._current_entry()
        if entry is None or self._project is None:
            return
        target = self._ask_name("Renomear texto", entry.name)
        if target is None:
            return
        try:
            content = LauFile(self._project).read_all().get(entry.name)
            if content is not None:
                self._write({entry.name: None, target: content})
        except (LaudoError, OSError) as e:
            QMessageBox.critical(self, "Renomear texto", str(e))
            return
        entry.name = target
        self._entries.sort(key=lambda e: e.name.lower())
        self._rebuild_list()
        self.list.setCurrentRow(self._row_of(target) or _VARS_ROW)
        self._watch()
        self.message.emit(
            f"Renomeado para {display_name(target)}. {_usage(target)}"
        )

    def delete_text(self) -> None:
        entry = self._current_entry()
        if entry is None or self._project is None:
            return
        answer = QMessageBox.question(
            self, "Excluir texto", f"Mover {display_name(entry.name)!r} para a lixeira?"
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            content = LauFile(self._project).read_all().get(entry.name)
            if content is not None:
                if not self._copy_to_trash(entry.name, content):
                    answer = QMessageBox.question(
                        self, "Excluir texto",
                        f"Não foi possível mover {display_name(entry.name)!r} para a lixeira. Apagar definitivamente?",
                    )
                    if answer != QMessageBox.StandardButton.Yes:
                        return
                self._write({entry.name: None})
        except (LaudoError, OSError) as e:
            QMessageBox.critical(self, "Excluir texto", str(e))
            return
        entry.document.setModified(False)  # lets _sync_files drop it
        self._on_disk_changed()
        self.dirty_changed.emit()

    def _copy_to_trash(self, name: str, content: bytes) -> bool:
        """Send a copy of a text of the ``.lau`` file to the system trash, from where it can be recovered."""
        assert self._project is not None
        store = LauFile(self._project)
        path = store.state_dir() / "excluidos" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        moved = QFile.moveToTrash(str(path))
        path.unlink(missing_ok=True)
        store.prune_workspace()
        return bool(moved)

    def select_variables(self) -> None:
        self.list.setCurrentRow(_VARS_ROW)
