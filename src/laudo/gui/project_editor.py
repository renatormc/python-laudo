"""Editor for the project's files: ``context.txt`` as a form and each ``.md`` text in a markdown editor.

The side list mirrors the folder: files created, renamed or deleted outside the program show up
automatically (QFileSystemWatcher), and unmodified texts are reloaded when changed on disk.
"""

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QFile, QFileSystemWatcher, QPoint, Qt, Signal
from PySide6.QtGui import QFont, QFontDatabase, QIcon, QKeySequence, QPalette, QShortcut, QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextDocumentLayout,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
    QStyle,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..config import Config
from ..errors import LaudoError
from ..project_files import (
    CONTEXT_TXT,
    MD_SUFFIX,
    ProjectFileError,
    markdown_files,
    markdown_name_error,
    normalize_name,
    read_context_txt,
    text_variable,
    variable_name_error,
    write_context_txt,
)
from .markdown_editor import InsertSources, MarkdownEdit, load_pics, load_tables
from .markdown_highlighter import MarkdownHighlighter

_VARS_ROW = 0
_HEADER_ROW = 1
_FIRST_TEXT_ROW = 2
_PATH_ROLE = Qt.ItemDataRole.UserRole + 1


def _is_dark(widget: QWidget) -> bool:
    return widget.palette().color(QPalette.ColorRole.Base).lightness() < 128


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


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


# ---------------------------------------------------------------- variables form
class _VarRow(QWidget):
    changed = Signal()
    remove_requested = Signal(object)

    def __init__(self, name: str, value: str, parent: QWidget | None = None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.name_edit = QLineEdit(name)
        self.name_edit.setPlaceholderText("nome")
        self.name_edit.setFixedWidth(220)
        self.name_edit.setFont(_fixed_font())
        self.value_edit = QLineEdit(value)
        self.value_edit.setPlaceholderText("valor")
        remove_btn = QToolButton()
        remove_btn.setText("✕")
        remove_btn.setToolTip("Remover variável")
        remove_btn.setAutoRaise(True)
        layout.addWidget(self.name_edit)
        layout.addWidget(self.value_edit, 1)
        layout.addWidget(remove_btn)
        self.name_edit.textEdited.connect(lambda _t: self.changed.emit())
        self.name_edit.editingFinished.connect(self._normalize)
        self.value_edit.textEdited.connect(lambda _t: self.changed.emit())
        remove_btn.clicked.connect(lambda: self.remove_requested.emit(self))

    def _normalize(self) -> None:
        normalized = normalize_name(self.name_edit.text())
        if normalized != self.name_edit.text():
            self.name_edit.setText(normalized)
            self.changed.emit()

    @property
    def name(self) -> str:
        return normalize_name(self.name_edit.text())

    @property
    def value(self) -> str:
        return self.value_edit.text().strip()

    def set_error(self, error: str | None) -> None:
        self.name_edit.setStyleSheet("QLineEdit { border: 1px solid #d32f2f; }" if error else "")
        self.name_edit.setToolTip(error or "")


class VariablesForm(QWidget):
    changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._rows: list[_VarRow] = []

        title = QLabel("Variáveis")
        title.setStyleSheet("font-size: 16px; font-weight: bold;")
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self._rows_widget = QWidget()
        self._rows_layout = QVBoxLayout(self._rows_widget)
        self._rows_layout.setContentsMargins(0, 0, 8, 0)
        self._rows_layout.addStretch(1)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setWidget(self._rows_widget)

        add_btn = QPushButton("Adicionar variável")
        add_btn.setIcon(QIcon.fromTheme("list-add"))
        add_btn.clicked.connect(lambda: self.add_row(focus=True))
        self._empty_label = QLabel("Nenhuma variável. Clique em <b>Adicionar variável</b>.")

        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addWidget(self.hint)
        layout.addWidget(self._empty_label)
        layout.addWidget(self._scroll, 1)
        bottom = QHBoxLayout()
        bottom.addWidget(add_btn)
        bottom.addStretch(1)
        layout.addLayout(bottom)

    def set_file(self, path: Path) -> None:
        self.hint.setText(
            f"Arquivo <code>{path}</code>. Use <code>{{{{ nome }}}}</code> nos textos e no modelo. "
            "Comentários (linhas com #) do arquivo são mantidos ao salvar."
        )

    def names(self) -> list[str]:
        """Valid variable names currently in the form (saved or not)."""
        return [row.name for row in self._rows if row.name and variable_name_error(row.name) is None]

    def set_variables(self, variables: dict[str, str]) -> None:
        for row in self._rows:
            row.deleteLater()
        self._rows.clear()
        for name, value in variables.items():
            self.add_row(name, value, emit=False)
        self._update_state()

    def add_row(self, name: str = "", value: str = "", *, focus: bool = False, emit: bool = True) -> None:
        row = _VarRow(name, value)
        row.changed.connect(self._on_row_changed)
        row.remove_requested.connect(self._remove_row)
        self._rows.append(row)
        self._rows_layout.insertWidget(self._rows_layout.count() - 1, row)
        self._update_state()
        if focus:
            row.name_edit.setFocus()
            self._scroll.ensureWidgetVisible(row)
        if emit:
            self.changed.emit()

    def _remove_row(self, row: _VarRow) -> None:
        self._rows.remove(row)
        row.deleteLater()
        self._update_state()
        self.changed.emit()

    def _on_row_changed(self) -> None:
        self._update_state()
        self.changed.emit()

    def _row_errors(self) -> list[tuple[_VarRow, str | None]]:
        seen: set[str] = set()
        result: list[tuple[_VarRow, str | None]] = []
        for row in self._rows:
            name = row.name
            error: str | None
            if not name and not row.value:
                error = None  # blank row: ignored on save
            elif name in seen:
                error = f"Nome repetido: {name!r}."
            else:
                error = variable_name_error(name)
            seen.add(name)
            result.append((row, error))
        return result

    def _update_state(self) -> None:
        self._empty_label.setVisible(not self._rows)
        for row, error in self._row_errors():
            row.set_error(error)

    def variables(self) -> dict[str, str]:
        """Current variables; raises ProjectFileError (and focuses the field) on invalid names."""
        for row, error in self._row_errors():
            if error:
                row.name_edit.setFocus()
                self._scroll.ensureWidgetVisible(row)
                raise ProjectFileError(f"{CONTEXT_TXT}: {error}")
        return {row.name: row.value for row in self._rows if row.name or row.value}


# ---------------------------------------------------------------- markdown page
@dataclass
class _MdEntry:
    path: Path
    document: QTextDocument
    highlighter: MarkdownHighlighter


class _TextPage(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.title = QLabel()
        self.title.setStyleSheet("font-size: 16px; font-weight: bold;")
        self.hint = QLabel()
        self.hint.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.editor = MarkdownEdit()
        self.editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self._blank = QTextDocument(self)
        self._blank.setDocumentLayout(QPlainTextDocumentLayout(self._blank))
        self.set_editor_font(default_editor_font())
        layout = QVBoxLayout(self)
        layout.addWidget(self.title)
        layout.addWidget(self.hint)
        layout.addWidget(self.editor, 1)

    def set_editor_font(self, font: QFont) -> None:
        self.editor.setFont(font)
        self._blank.setDefaultFont(font)
        self.editor.setTabStopDistance(4 * self.editor.fontMetrics().horizontalAdvance(" "))

    def show_entry(self, entry: _MdEntry | None) -> None:
        if entry is None:
            self.editor.setDocument(self._blank)
            return
        self.title.setText(entry.path.name)
        self.hint.setText(f"No modelo: {{{{p {text_variable(entry.path)}|markdown }}}}")
        self.editor.setDocument(entry.document)


# ---------------------------------------------------------------- editor
class ProjectEditor(QWidget):
    """Edits ``context.txt`` and the ``.md`` files of a folder; ``save_all()`` writes the modified ones."""

    dirty_changed = Signal()
    message = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._folder: Path | None = None
        self._project: Path | None = None
        self._entries: list[_MdEntry] = []
        self._editor_font = default_editor_font()
        self._vars_dirty = False
        self._vars_on_disk: dict[str, str] = {}
        self._watcher = QFileSystemWatcher(self)
        self._watcher.directoryChanged.connect(lambda _p: self._sync_files())
        self._watcher.fileChanged.connect(self._on_file_changed)

        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._show_context_menu)
        self.list.currentRowChanged.connect(self._on_row_changed)
        self.list.itemDoubleClicked.connect(lambda _i: self.rename_text())

        buttons = QHBoxLayout()
        buttons.setSpacing(2)
        for text, tip, slot in (
            ("+", "Novo texto .md (Ctrl+N)", self.new_text),
            ("−", "Excluir texto (Del) — vai para a lixeira", self.delete_text),
            ("✎", "Renomear texto (F2)", self.rename_text),
        ):
            btn = QToolButton()
            btn.setText(text)
            btn.setToolTip(tip)
            btn.setAutoRaise(True)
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
        self.text_page = _TextPage()
        self.pages = QStackedWidget()
        self.pages.addWidget(self.vars_form)
        self.pages.addWidget(self.text_page)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(side)
        splitter.addWidget(self.pages)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([220, 700])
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

    def folder(self) -> Path | None:
        return self._folder

    def current_path(self) -> Path | None:
        """The ``.md`` text shown in the editor (None when "Variáveis" is selected)."""
        entry = self._current_entry()
        return entry.path if entry is not None else None

    def text_paths(self) -> list[Path]:
        """The ``.md`` texts listed in the editor."""
        return [e.path for e in self._entries]

    def open_text(self, name: str, line: int | None = None, find: str = "") -> Path:
        """Show the text ``name`` (e.g. ``intro.md``), scrolled to ``line`` (1-based) and/or with the
        first occurrence of ``find`` (after that line) selected. Raises LaudoError when not found."""
        if self._folder is None:
            raise LaudoError("Nenhuma pasta aberta.")
        self._sync_files()
        path = self._folder / Path(name).name
        if path.suffix.lower() != ".md":
            path = path.with_suffix(".md")
        row = self._row_of(path) if path.exists() else None
        if row is None:
            names = ", ".join(e.path.name for e in self._entries) or "nenhum"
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
                raise LaudoError(f"Trecho não encontrado em {path.name}: {find!r}")
            cursor = found
        editor.setTextCursor(cursor)
        editor.centerCursor()
        editor.setFocus()
        return path

    def modified_files(self) -> list[str]:
        names = [CONTEXT_TXT] if self._vars_dirty else []
        names += [e.path.name for e in self._entries if e.document.isModified()]
        return names

    def is_dirty(self) -> bool:
        return bool(self.modified_files())

    def load(self, folder: Path, select: Path | None = None, project: Path | None = None) -> None:
        """Show the files of ``folder`` (the context folder of ``project``); unsaved changes are discarded."""
        self.text_page.show_entry(None)
        for entry in self._entries:
            entry.document.deleteLater()
        self._entries = []
        self._folder = folder
        self._project = project or (folder.parent if folder.name == "context" else folder)
        project_dir = self._project
        self.text_page.editor.sources = InsertSources(
            pics=lambda: load_pics(project_dir),
            tables=lambda: load_tables(project_dir),
            variables=self.vars_form.names,
        )
        self.list.blockSignals(True)
        self.list.clear()
        self.list.blockSignals(False)
        self._load_vars()
        self.vars_form.set_file(folder / CONTEXT_TXT)
        self._sync_files()
        row = _VARS_ROW
        if select is not None:
            row = self._row_of(select) or row
        elif self._entries:
            row = _FIRST_TEXT_ROW
        self.list.setCurrentRow(row)
        self._on_row_changed(row)
        self.dirty_changed.emit()

    def reload_from_disk(self, discard: bool = False) -> None:
        """Sync with the files on disk now; ``discard`` drops unsaved edits so they are reloaded too."""
        if self._folder is None:
            return
        if discard:
            for entry in self._entries:
                entry.document.setModified(False)
            self._vars_dirty = False
            self._load_vars()
        self._sync_files()
        self._refresh_labels()
        self.dirty_changed.emit()

    def _load_vars(self) -> None:
        assert self._folder is not None
        self._vars_on_disk = read_context_txt(self._folder)
        self.vars_form.set_variables(self._vars_on_disk)
        self._vars_dirty = False

    def save_all(self) -> list[Path]:
        """Write every modified file; raises ProjectFileError for invalid variable names."""
        if self._folder is None:
            return []
        saved: list[Path] = []
        if self._vars_dirty:
            variables = self.vars_form.variables()
            saved.append(write_context_txt(self._folder, variables))
            self._vars_on_disk = read_context_txt(self._folder)
            self._vars_dirty = False
        for entry in self._entries:
            if entry.document.isModified():
                entry.path.write_text(entry.document.toPlainText(), encoding="utf-8")
                entry.document.setModified(False)
                saved.append(entry.path)
        self._watch()
        self._refresh_labels()
        self.dirty_changed.emit()
        return saved

    def _on_vars_changed(self) -> None:
        self._vars_dirty = True
        self._refresh_labels()
        self.dirty_changed.emit()

    def _make_entry(self, path: Path) -> _MdEntry:
        document = QTextDocument(self)
        document.setDocumentLayout(QPlainTextDocumentLayout(document))
        document.setDefaultFont(self._editor_font)
        document.setPlainText(_read_text(path))
        document.setModified(False)
        highlighter = MarkdownHighlighter(document, dark=_is_dark(self))
        # Not contentsChanged: the highlighter's re-coloring also emits it.
        document.modificationChanged.connect(self._on_modification_changed)
        return _MdEntry(path, document, highlighter)

    def _on_modification_changed(self, _modified: bool) -> None:
        self._refresh_labels()
        self.dirty_changed.emit()

    # ------------------------------------------------------------ disk sync
    def _watch(self) -> None:
        if self._folder is None:
            return
        wanted = {str(self._folder)} | {str(e.path) for e in self._entries if e.path.is_file()}
        ctx = self._folder / CONTEXT_TXT
        if ctx.is_file():
            wanted.add(str(ctx))
        current = set(self._watcher.files()) | set(self._watcher.directories())
        if current - wanted:
            self._watcher.removePaths(sorted(current - wanted))
        if wanted - current:
            self._watcher.addPaths(sorted(wanted - current))

    def _sync_files(self) -> None:
        """Match the entries with the ``.md`` files on disk (modified ones are kept)."""
        if self._folder is None:
            return
        on_disk = {p.resolve(): p for p in markdown_files(self._folder)}
        kept: list[_MdEntry] = []
        changed = False
        for entry in self._entries:
            if entry.path.resolve() in on_disk or entry.document.isModified():
                kept.append(entry)
            else:
                if self.text_page.editor.document() is entry.document:
                    self.text_page.show_entry(None)
                entry.document.deleteLater()
                changed = True
        known = {e.path.resolve() for e in kept}
        for key, path in on_disk.items():
            if key not in known:
                kept.append(self._make_entry(path))
                changed = True
        kept.sort(key=lambda e: e.path.name.lower())
        self._entries = kept
        for entry in kept:
            self._reload_if_changed(entry)
        if changed or self.list.count() == 0:
            self._rebuild_list()
        if read_context_txt(self._folder) != self._vars_on_disk and not self._vars_dirty:
            self._load_vars()
        self._watch()

    def _on_file_changed(self, path_str: str) -> None:
        if self._folder is None:
            return
        path = Path(path_str)
        if path.name == CONTEXT_TXT:
            if read_context_txt(self._folder) != self._vars_on_disk:
                if self._vars_dirty:
                    self.message.emit(f"{CONTEXT_TXT} foi alterado fora do laudo; ao salvar, o formulário o substituirá.")
                else:
                    self._load_vars()
            self._watch()
            return
        entry = next((e for e in self._entries if e.path == path), None)
        if entry is None or not path.is_file():
            self._sync_files()
            return
        self._reload_if_changed(entry)
        self._watch()  # editors that replace the file drop it from the watcher

    def _reload_if_changed(self, entry: _MdEntry) -> None:
        """Reload an unmodified text whose file changed on disk; warn when it has unsaved edits."""
        if not entry.path.is_file():
            return
        text = _read_text(entry.path)
        if text == entry.document.toPlainText():
            return
        name = entry.path.name
        if entry.document.isModified():
            self.message.emit(f"{name} foi alterado fora do laudo; ao salvar, a versão do editor o substituirá.")
        else:
            entry.document.setPlainText(text)
            entry.document.setModified(False)
            self.message.emit(f"{name} recarregado (alterado fora do laudo).")

    # ------------------------------------------------------------ list
    def _rebuild_list(self) -> None:
        current = self._current_entry()
        current_row = self.list.currentRow()
        self.list.blockSignals(True)
        self.list.clear()
        vars_item = QListWidgetItem(QIcon.fromTheme("format-text-code"), "Variáveis")
        font = vars_item.font()
        font.setBold(True)
        vars_item.setFont(font)
        self.list.addItem(vars_item)
        header = QListWidgetItem("TEXTOS (.md)")
        header.setFlags(Qt.ItemFlag.NoItemFlags)
        small = header.font()
        small.setPointSizeF(max(small.pointSizeF() * 0.85, 6))
        small.setBold(True)
        header.setFont(small)
        self.list.addItem(header)
        file_icon = self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon)
        for entry in self._entries:
            item = QListWidgetItem(file_icon, entry.path.name)
            item.setData(_PATH_ROLE, str(entry.path))
            item.setToolTip(f"{entry.path}\nNo modelo: {{{{p {text_variable(entry.path)}|markdown }}}}")
            self.list.addItem(item)
        if not self._entries:
            empty = QListWidgetItem("nenhum arquivo .md — clique em +")
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(empty)
        self._refresh_labels()
        row = self._row_of(current.path) if current is not None else None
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
                item.setText(entry.path.name + (" *" if entry.document.isModified() else ""))

    def _row_of(self, path: Path) -> int | None:
        for i, entry in enumerate(self._entries):
            if entry.path.resolve() == path.resolve():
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

    def _ask_stem(self, title: str, current: _MdEntry | None = None) -> str | None:
        assert self._folder is not None
        stem = current.path.stem if current is not None else ""
        while True:
            text, ok = QInputDialog.getText(
                self, title, "Nome do arquivo (sem .md); espaços viram _ na variável usada no modelo:", text=stem
            )
            if not ok:
                return None
            stem = text.strip()
            if stem.lower().endswith(MD_SUFFIX):
                stem = stem[: -len(MD_SUFFIX)]
            if current is not None and stem == current.path.stem:
                return None
            error = markdown_name_error(self._folder, stem, current.path if current is not None else None)
            if error is None:
                return stem
            QMessageBox.warning(self, title, error)

    def new_text(self) -> None:
        if self._folder is None:
            return
        stem = self._ask_stem("Novo texto")
        if stem is None:
            return
        path = self._folder / f"{stem}{MD_SUFFIX}"
        try:
            path.write_text("", encoding="utf-8")
        except OSError as e:
            QMessageBox.critical(self, "Novo texto", str(e))
            return
        self._sync_files()
        row = self._row_of(path)
        if row is not None:
            self.list.setCurrentRow(row)
        self.text_page.editor.setFocus()

    def rename_text(self) -> None:
        entry = self._current_entry()
        if entry is None or self._folder is None:
            return
        stem = self._ask_stem("Renomear texto", entry)
        if stem is None:
            return
        target = self._folder / f"{stem}{MD_SUFFIX}"
        try:
            if entry.path.exists():
                entry.path.rename(target)
        except OSError as e:
            QMessageBox.critical(self, "Renomear texto", str(e))
            return
        entry.path = target
        self._entries.sort(key=lambda e: e.path.name.lower())
        self._rebuild_list()
        self.list.setCurrentRow(self._row_of(target) or _VARS_ROW)
        self._watch()
        self.message.emit(
            f"Renomeado para {target.name}. No modelo, use {{{{p {text_variable(target)}|markdown }}}}."
        )

    def delete_text(self) -> None:
        entry = self._current_entry()
        if entry is None:
            return
        answer = QMessageBox.question(
            self, "Excluir texto", f"Mover o arquivo {entry.path.name} para a lixeira?"
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        if entry.path.exists() and not QFile.moveToTrash(str(entry.path)):
            answer = QMessageBox.question(
                self, "Excluir texto",
                f"Não foi possível mover {entry.path.name} para a lixeira. Apagar definitivamente?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            try:
                entry.path.unlink()
            except OSError as e:
                QMessageBox.critical(self, "Excluir texto", str(e))
                return
        entry.document.setModified(False)  # lets _sync_files drop it
        self._sync_files()
        self.dirty_changed.emit()

    def select_variables(self) -> None:
        self.list.setCurrentRow(_VARS_ROW)
