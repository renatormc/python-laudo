"""Editor of a laudo: the variables as a form, each ``.md`` text in a markdown editor and the Python
scripts in a code editor.

The side list mirrors the archive: texts created, renamed or deleted outside the program show up
automatically (QFileSystemWatcher), and unmodified texts are reloaded when changed on disk. The
working copy of an AI session (``ai.work_dir``) is watched too and synced with the archive.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEvent, QFile, QFileSystemWatcher, QPoint, QSize, Qt, Signal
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
    QPushButton,
    QSplitter,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..ai import sync_session, work_dir
from ..config import Config
from ..errors import LaudoError
from ..lau_file import (
    CONFLICTS_PREFIX,
    JSON_SUFFIX,
    MD_SUFFIX,
    SCRIPT_SUFFIX,
    VARIABLES_JSON,
    LauFile,
    ProjectFileError,
    decode,
    disk_name,
    display_name,
    is_script_name,
    lau_path,
    project_exists,
)
from ..project_files import (
    markdown_name_error,
    text_variable,
)
from ..scripts import NEW_SCRIPT, script_name_error
from ..variables import Variable, parse_variables, render_variables
from . import theme
from .markdown_editor import InsertSources, MarkdownEdit, load_pics, load_tables
from .markdown_highlighter import MarkdownHighlighter
from .script_editor import PythonHighlighter, ScriptEdit
from .variables_form import VariablesForm

_VARS_ROW = 0
_NAME_ROLE = Qt.ItemDataRole.UserRole  # in the list: name of the file of the row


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
    if is_script_name(name):
        return "Só roda quando você clica em Executar, na pasta do laudo (os arquivos do laudo ficam em .laudo/)"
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


# ---------------------------------------------------------------- text and script pages
@dataclass
class _Entry:
    name: str  # entry of the laudo, e.g. intro.md or importar.py
    document: QTextDocument
    highlighter: MarkdownHighlighter | PythonHighlighter
    saved_text: str  # content last seen in the .lau file


def _order(entry: _Entry) -> tuple[bool, str]:
    """Texts, then scripts."""
    return is_script_name(entry.name), entry.name.lower()


class _TextPage[E: QPlainTextEdit](QWidget):
    def __init__(self, editor: E, parent: QWidget | None = None):
        super().__init__(parent)
        self.title = QLabel()
        theme.set_role(self.title, "title")
        self.hint = QLabel()
        theme.set_role(self.hint, "muted")
        self.hint.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.editor = editor
        self._blank = QTextDocument(self)
        self._blank.setDocumentLayout(QPlainTextDocumentLayout(self._blank))
        self.set_editor_font(default_editor_font())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 0, 0, 0)
        self.header = QHBoxLayout()
        self.header.addWidget(self.title, 1)
        layout.addLayout(self.header)
        layout.addWidget(self.hint)
        layout.addWidget(self.editor, 1)

    def set_editor_font(self, font: QFont) -> None:
        self.editor.setFont(font)
        self._blank.setDefaultFont(font)
        self.editor.setTabStopDistance(4 * self.editor.fontMetrics().horizontalAdvance(" "))

    def show_entry(self, entry: _Entry | None) -> None:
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
    run_requested = Signal(str)  # run this script now

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._project: Path | None = None
        self._entries: list[_Entry] = []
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
            btn.setIcon(theme.icon(icon))
            btn.setAutoRaise(True)
            btn.setToolTip(tip)
            btn.clicked.connect(slot)
            buttons.addWidget(btn)
        buttons.addStretch(1)

        side = QWidget()
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(0, 0, 0, 0)
        side_layout.addWidget(self.list, 1)
        side_layout.addLayout(buttons)

        self.vars_form = VariablesForm()
        self.vars_form.changed.connect(self._on_vars_changed)
        markdown = MarkdownEdit()
        markdown.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.text_page = _TextPage(markdown)
        self.script_page = _TextPage(ScriptEdit())
        run_btn = QPushButton(theme.icon("gen"), "Executar")
        run_btn.setToolTip("Salva e executa este script (Shift+F5)")
        run_btn.clicked.connect(self._request_run)
        self.script_page.header.addWidget(run_btn)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.vars_form)
        self.pages.addWidget(self.text_page)
        self.pages.addWidget(self.script_page)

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
        """Apply ``font`` to the editors and to every open document."""
        self._editor_font = QFont(font)
        self.text_page.set_editor_font(self._editor_font)
        self.script_page.set_editor_font(self._editor_font)
        for entry in self._entries:
            entry.document.setDefaultFont(self._editor_font)

    def current_text(self) -> str | None:
        """Name of the text or script shown in the editor (None when "Variáveis" is selected)."""
        entry = self._current_entry()
        return entry.name if entry is not None else None

    def text_names(self) -> list[str]:
        """Names of the files (``.md`` and ``.json``) listed in the editor."""
        return [e.name for e in self._entries if not is_script_name(e.name)]

    def script_names(self) -> list[str]:
        """Names of the Python scripts."""
        return [e.name for e in self._entries if is_script_name(e.name)]

    def open_text(self, name: str, line: int | None = None, find: str = "") -> str:
        """Show the text or script ``name`` (e.g. ``intro.md``), scrolled to ``line`` (1-based) and/or with the
        first occurrence of ``find`` (after that line) selected. Raises LaudoError when not found."""
        if self._project is None:
            raise LaudoError("Nenhum laudo aberto.")
        self._sync_files()
        file_name = name
        if not is_script_name(name):
            file_name = Path(name).name
            if not file_name.lower().endswith((MD_SUFFIX, JSON_SUFFIX)):
                file_name += MD_SUFFIX
        row = self._row_of(file_name)
        if row is None:
            names = ", ".join(e.name for e in self._entries) or "nenhum"
            raise LaudoError(f"Texto não encontrado: {name}. Disponíveis: {names}.")
        self.list.setCurrentRow(row)
        editor = (self.script_page if is_script_name(file_name) else self.text_page).editor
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
        elif self.text_names():
            row = self._row_of(self.text_names()[0]) or row
        self.list.setCurrentRow(row)
        self._on_row_changed(row)
        self.dirty_changed.emit()

    def close_project(self) -> None:
        """Empty the editor; unsaved changes are discarded."""
        self._tidy(LauFile.close_documents)
        self._project = None
        self.text_page.show_entry(None)
        self.script_page.show_entry(None)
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
        if self._project is None or not project_exists(self._project):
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
        if self._project is not None and not project_exists(self._project):
            raise ProjectFileError(
                f"O laudo {self._project} não existe mais. Se ele foi movido ou renomeado, volte-o ao lugar "
                "para salvar as alterações, ou abra-o no novo local."
            )

    def _on_vars_changed(self) -> None:
        self._vars_dirty = True
        self._refresh_labels()
        self.dirty_changed.emit()

    def _make_entry(self, name: str, text: str) -> _Entry:
        document = QTextDocument(self)
        document.setDocumentLayout(QPlainTextDocumentLayout(document))
        document.setDefaultFont(self._editor_font)
        document.setPlainText(text)
        document.setModified(False)
        kind = PythonHighlighter if is_script_name(name) else MarkdownHighlighter
        highlighter = kind(document, dark=theme.is_dark())
        # Not contentsChanged: the highlighter's re-coloring also emits it.
        document.modificationChanged.connect(self._on_modification_changed)
        return _Entry(name, document, highlighter, text)

    def _on_modification_changed(self, _modified: bool) -> None:
        self._refresh_labels()
        self.dirty_changed.emit()

    # ------------------------------------------------------------ disk sync
    def _watch(self) -> None:
        if self._project is None:
            return
        store = LauFile(self._project)
        candidates = [store.folder, store.path, *store.watched_files()]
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
                f"a outra está em {disk_name(CONFLICTS_PREFIX)}."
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
        store = LauFile(self._project)
        files = {**store.read_all(), **store.read_scripts()}
        on_disk = {n: decode(data, errors="replace") for n, data in files.items()}
        variables = parse_variables(on_disk.pop(VARIABLES_JSON, ""))
        kept: list[_Entry] = []
        changed = False
        for entry in self._entries:
            if entry.name in on_disk or entry.document.isModified():
                kept.append(entry)
            else:
                for page in (self.text_page, self.script_page):
                    if page.editor.document() is entry.document:
                        page.show_entry(None)
                entry.document.deleteLater()
                changed = True
        known = {e.name for e in kept}
        for name, text in on_disk.items():
            if name not in known:
                kept.append(self._make_entry(name, text))
                changed = True
        kept.sort(key=_order)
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

    def _reload_if_changed(self, entry: _Entry, text: str) -> None:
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

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:  # the system changed its colors
            for entry in self._entries:
                entry.highlighter.set_dark(theme.is_dark())

    # ------------------------------------------------------------ list
    def _rebuild_list(self) -> None:
        current = self._current_entry()
        current_row = self.list.currentRow()
        self.list.blockSignals(True)
        self.list.clear()
        vars_item = QListWidgetItem(theme.icon("vars"), "Variáveis")
        self.list.addItem(vars_item)
        self._add_section("TEXTOS", self.text_names(), "text")
        if self.script_names():
            self._add_section("SCRIPTS", self.script_names(), "script")
        if not self.text_names():
            empty = QListWidgetItem("nenhum texto — clique em +")
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.insertItem(_VARS_ROW + 2, empty)
        self._refresh_labels()
        row = self._row_of(current.name) if current is not None else None
        if row is None:
            row = current_row if current_row in (_VARS_ROW,) else _VARS_ROW
        self.list.setCurrentRow(row)
        self.list.blockSignals(False)
        self._on_row_changed(row)

    def _add_section(self, title: str, names: list[str], icon: str) -> None:
        header = QListWidgetItem(title)
        header.setFlags(Qt.ItemFlag.NoItemFlags)
        small = header.font()
        small.setPointSizeF(max(small.pointSizeF() * 0.85, 6))
        small.setBold(True)
        small.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.6)
        header.setFont(small)
        self.list.addItem(header)
        for name in names:
            item = QListWidgetItem(theme.icon(icon), display_name(name))
            item.setData(_NAME_ROLE, name)
            item.setToolTip(_usage(name))
            self.list.addItem(item)

    def _refresh_labels(self) -> None:
        if self.list.count() == 0:
            return
        self.list.item(_VARS_ROW).setText("Variáveis *" if self._vars_dirty else "Variáveis")
        for entry in self._entries:
            row = self._row_of(entry.name)
            if row is not None:
                self.list.item(row).setText(display_name(entry.name) + (" *" if entry.document.isModified() else ""))

    def _row_of(self, name: str) -> int | None:
        rows = range(self.list.count())
        return next((row for row in rows if self.list.item(row).data(_NAME_ROLE) == name), None)

    def _current_entry(self) -> _Entry | None:
        item = self.list.currentItem()
        name = item.data(_NAME_ROLE) if item is not None else None
        return next((e for e in self._entries if e.name == name), None)

    def _on_row_changed(self, row: int) -> None:
        if row == _VARS_ROW:
            self.pages.setCurrentWidget(self.vars_form)
            return
        entry = self._current_entry()
        if entry is None:
            return
        page = self.script_page if is_script_name(entry.name) else self.text_page
        page.show_entry(entry)
        self.pages.setCurrentWidget(page)

    def _show_context_menu(self, pos: QPoint) -> None:
        menu = QMenu(self)
        menu.addAction("Novo texto", self.new_text)
        menu.addAction("Novo script", self.new_script)
        entry = self._current_entry()
        if entry is not None:
            if is_script_name(entry.name):
                menu.addAction(theme.icon("gen"), "Executar", self._request_run)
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
            if current is None and text.strip().lower().endswith(SCRIPT_SUFFIX):
                error = script_name_error(self.script_names(), text.strip())
                if error is None:
                    return text.strip()
                QMessageBox.warning(self, title, error)
                stem = text.strip()
                continue
            stem, typed_suffix = _split_name(text.strip(), suffix)
            if current is None:
                suffix = typed_suffix
            if f"{stem}{suffix}" == current:
                return None
            error = markdown_name_error(self.text_names(), stem, current, suffix)
            if error is None:
                return f"{stem}{suffix}"
            QMessageBox.warning(self, title, error)

    def _request_run(self) -> None:
        entry = self._current_entry()
        if entry is not None and is_script_name(entry.name):
            self.run_requested.emit(entry.name)

    def _ask_script_name(self, title: str, suggestion: str, current: str | None = None) -> str | None:
        while True:
            text, ok = QInputDialog.getText(self, title, "Nome do script:", text=suggestion)
            suggestion = text.strip()
            if suggestion and not suggestion.lower().endswith(SCRIPT_SUFFIX):
                suggestion += SCRIPT_SUFFIX
            if not ok or suggestion == current:
                return None
            error = script_name_error(self.script_names(), suggestion, current)
            if error is None:
                return suggestion
            QMessageBox.warning(self, title, error)

    def new_text(self) -> None:
        if self._project is None:
            return
        name = self._ask_name("Novo texto")
        if name is not None:
            self._create("Novo texto", name)

    def new_script(self) -> None:
        if self._project is None:
            return
        name = self._ask_script_name("Novo script", "")
        if name is not None:
            self._create("Novo script", name)

    def _create(self, title: str, name: str) -> None:
        content = NEW_SCRIPT if is_script_name(name) else "{}\n" if name.endswith(JSON_SUFFIX) else ""
        try:
            self._write({name: content})
            self._sync_files()
        except (LaudoError, OSError) as e:
            QMessageBox.critical(self, title, str(e))
            return
        row = self._row_of(name)
        if row is not None:
            self.list.setCurrentRow(row)
        (self.script_page if is_script_name(name) else self.text_page).editor.setFocus()

    def write_script(self, name: str, content: str) -> None:
        """Create or replace a script, for the AI agent, and show it."""
        self._check_script(name)
        error = None if name in self.script_names() else script_name_error(self.script_names(), name)
        if error:
            raise LaudoError(error)
        self._write({name: content})
        self.open_text(name)

    def remove_script(self, name: str) -> None:
        """Send a script to the trash, for the AI agent."""
        self._check_script(name)
        assert self._project is not None
        content = LauFile(self._project).read_scripts().get(name)
        if content is None:
            raise LaudoError(f"Script não encontrado: {name}. Disponíveis: {', '.join(self.script_names()) or 'nenhum'}.")
        if not self._copy_to_trash(name, content):
            raise LaudoError(f"Não foi possível mover {name} para a lixeira.")
        self._write({name: None})
        self._sync_files()

    def _check_script(self, name: str) -> None:
        if self._project is None:
            raise LaudoError("Nenhum laudo aberto.")
        self._sync_files()
        if name in self.modified_files():
            raise LaudoError(f"O perito tem alterações não salvas em {name}. Peça para ele salvar ou use save, e leia o script de novo.")

    def _content(self, name: str) -> bytes | None:
        assert self._project is not None
        store = LauFile(self._project)
        return (store.read_scripts() if is_script_name(name) else store.read_all()).get(name)

    def rename_text(self) -> None:
        entry = self._current_entry()
        if entry is None or self._project is None:
            return
        if is_script_name(entry.name):
            target = self._ask_script_name("Renomear script", entry.name, entry.name)
        else:
            target = self._ask_name("Renomear texto", entry.name)
        if target is None:
            return
        try:
            content = self._content(entry.name)
            if content is not None:
                self._write({entry.name: None, target: content})
        except (LaudoError, OSError) as e:
            QMessageBox.critical(self, "Renomear texto", str(e))
            return
        entry.name = target
        self._entries.sort(key=_order)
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
            self, "Excluir", f"Mover {display_name(entry.name)!r} para a lixeira?"
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            content = self._content(entry.name)
            if content is not None:
                if not self._copy_to_trash(entry.name, content):
                    answer = QMessageBox.question(
                        self, "Excluir",
                        f"Não foi possível mover {display_name(entry.name)!r} para a lixeira. Apagar definitivamente?",
                    )
                    if answer != QMessageBox.StandardButton.Yes:
                        return
                self._write({entry.name: None})
        except (LaudoError, OSError) as e:
            QMessageBox.critical(self, "Excluir", str(e))
            return
        entry.document.setModified(False)  # lets _sync_files drop it
        self._on_disk_changed()
        self.dirty_changed.emit()

    def _copy_to_trash(self, name: str, content: bytes) -> bool:
        """Send a copy of a text of the ``.lau`` file to the system trash, from where it can be recovered."""
        assert self._project is not None
        store = LauFile(self._project)
        path = store.state_dir() / "excluidos" / Path(name).name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        moved = QFile.moveToTrash(str(path))
        path.unlink(missing_ok=True)
        store.prune_workspace()
        return bool(moved)

    def select_variables(self) -> None:
        self.list.setCurrentRow(_VARS_ROW)
