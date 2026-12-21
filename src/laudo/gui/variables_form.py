"""Form with the variables of a laudo, in two modes: fill in (only the values) and edit (also the
name, type and description of each one, adding and removing)."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontDatabase, QWheelEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..lau_file import ProjectFileError
from ..project_files import normalize_name, variable_name_error
from ..variables import BOOLEAN, DATE, DECIMAL, INTEGER, JSON, KINDS, LIST, LONG_TEXT, TEXT, Variable, from_text, to_text
from . import theme

_PLACEHOLDERS = {
    TEXT: "valor",
    LONG_TEXT: "texto com várias linhas",
    INTEGER: "ex.: 2",
    DECIMAL: "ex.: 10,5",
    DATE: "dd/mm/aaaa",
    LIST: "um item por linha",
    JSON: 'ex.: {"nome": "Ana", "idade": 30}',
}
_MULTILINE = (LONG_TEXT, LIST, JSON)
_NAME_WIDTH = 200


class _Combo(QComboBox):
    """The mouse wheel scrolls the form instead of changing the value."""

    def wheelEvent(self, e: QWheelEvent) -> None:
        e.ignore()


class _VarRow(QWidget):
    changed = Signal()
    remove_requested = Signal(object)

    def __init__(self, name: str, variable: Variable, parent: QWidget | None = None):
        super().__init__(parent)
        self._kind = variable.kind
        self._description = variable.description
        self.name_edit = QLineEdit(name)
        self.name_edit.setPlaceholderText("nome")
        self.name_edit.setFixedWidth(_NAME_WIDTH)
        self.name_edit.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.name_label = QLabel()  # in place of name_edit when filling in
        self.name_label.setTextFormat(Qt.TextFormat.PlainText)
        self.name_label.setFixedWidth(_NAME_WIDTH)
        self.name_label.setFont(self.name_edit.font())
        self.name_label.setContentsMargins(0, 6, 0, 0)  # border + padding of the field beside it
        self.kind_combo = _Combo()
        self.kind_combo.setToolTip("Tipo do valor")
        for kind, label in KINDS.items():
            self.kind_combo.addItem(label, kind)
        self.line_edit = QLineEdit()
        self.multi_edit = QPlainTextEdit()
        self.multi_edit.setTabChangesFocus(True)
        self.multi_edit.setFixedHeight(self.multi_edit.fontMetrics().lineSpacing() * 4 + 12)
        self.bool_combo = _Combo()
        self.bool_combo.addItems(["Não", "Sim"])
        describe_btn = QToolButton()
        describe_btn.setIcon(theme.icon("note", "muted"))
        theme.set_role(describe_btn, "flat")
        describe_btn.setToolTip("Descrição da variável")
        remove_btn = QToolButton()
        remove_btn.setIcon(theme.icon("trash", "muted"))
        theme.set_role(remove_btn, "flat")
        remove_btn.setToolTip("Remover variável")
        self.note = theme.WrapLabel()
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        theme.set_role(self.note, "muted")

        fields = QHBoxLayout()
        fields.setSpacing(6)
        top = Qt.AlignmentFlag.AlignTop
        fields.addWidget(self.name_label, 0, top)
        fields.addWidget(self.name_edit, 0, top)
        fields.addWidget(self.kind_combo, 0, top)
        for editor in (self.line_edit, self.multi_edit, self.bool_combo):
            fields.addWidget(editor, 1, top)
        fields.addWidget(describe_btn, 0, top)
        fields.addWidget(remove_btn, 0, top)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        layout.addWidget(self.note)
        layout.addLayout(fields)

        self._edit_only = (self.name_edit, self.kind_combo, describe_btn, remove_btn)
        self.kind_combo.setCurrentIndex(self.kind_combo.findData(self._kind))
        self._show_editor()
        self._set_text(to_text(variable))
        self._show_note()

        self.name_edit.textEdited.connect(lambda _t: self.changed.emit())
        self.name_edit.editingFinished.connect(self._normalize)
        self.kind_combo.currentIndexChanged.connect(lambda _i: self._on_kind_changed())
        self.line_edit.textEdited.connect(lambda _t: self.changed.emit())
        self.multi_edit.textChanged.connect(self.changed)
        self.bool_combo.currentIndexChanged.connect(lambda _i: self.changed.emit())
        describe_btn.clicked.connect(self._describe)
        remove_btn.clicked.connect(lambda: self.remove_requested.emit(self))

    # ------------------------------------------------------------ value
    @property
    def name(self) -> str:
        return normalize_name(self.name_edit.text())

    @property
    def text(self) -> str:
        if self._kind == BOOLEAN:
            return self.bool_combo.currentText()
        return self.multi_edit.toPlainText() if self._kind in _MULTILINE else self.line_edit.text()

    def _set_text(self, text: str) -> None:
        if self._kind == BOOLEAN:
            self.bool_combo.setCurrentIndex(int(bool(from_text(BOOLEAN, text))))
        elif self._kind in _MULTILINE:
            self.multi_edit.setPlainText(text)
        else:
            self.line_edit.setText(text)
            self.line_edit.setCursorPosition(0)  # show the beginning of a long value

    def variable(self) -> Variable:
        """Raises ValueError when the text is not of the chosen type."""
        return Variable(self._kind, from_text(self._kind, self.text), self._description)

    def is_blank(self) -> bool:
        return not self.name and (self._kind == BOOLEAN or not self.text.strip())

    # ------------------------------------------------------------ edition
    def set_editing(self, editing: bool) -> None:
        for widget in self._edit_only:
            widget.setVisible(editing)
        self.name_label.setVisible(not editing)
        name = self.name or "(sem nome)"
        metrics = self.name_label.fontMetrics()
        shown = metrics.elidedText(name, Qt.TextElideMode.ElideRight, _NAME_WIDTH)
        self.name_label.setText(shown)
        self.name_label.setToolTip(name if shown != name else "")
        self.setVisible(editing or not self.is_blank())

    def set_kind(self, kind: str) -> None:
        self.kind_combo.setCurrentIndex(self.kind_combo.findData(kind))

    def _on_kind_changed(self) -> None:
        """Keep what was typed, as far as it makes sense in the new type."""
        old, text = self._kind, self.text
        kind = self.kind_combo.currentData()
        if kind == JSON:
            try:
                text = to_text(Variable(JSON, from_text(old, text)))
            except ValueError:
                pass
        elif old == LIST and kind != LONG_TEXT:
            text = ", ".join(line.strip() for line in text.splitlines() if line.strip())
        elif kind == LIST and old != LONG_TEXT:
            text = "\n".join(part.strip() for part in text.split(","))
        elif kind not in _MULTILINE:
            text = " ".join(text.splitlines())
        self._kind = kind
        self.blockSignals(True)
        self._set_text(text)
        self.blockSignals(False)
        self._show_editor()
        self.changed.emit()

    def _show_editor(self) -> None:
        multiline = self._kind in _MULTILINE
        self.bool_combo.setVisible(self._kind == BOOLEAN)
        self.multi_edit.setVisible(multiline)
        self.line_edit.setVisible(not multiline and self._kind != BOOLEAN)
        (self.multi_edit if multiline else self.line_edit).setPlaceholderText(_PLACEHOLDERS.get(self._kind, ""))

    def _describe(self) -> None:
        text, ok = QInputDialog.getText(
            self, "Descrição da variável", f"Para que serve {self.name or 'esta variável'}:", text=self._description
        )
        if ok and text.strip() != self._description:
            self._description = text.strip()
            self._show_note()
            self.changed.emit()

    def _show_note(self) -> None:
        self.note.setText(self._description)
        self.note.setVisible(bool(self._description))

    def _normalize(self) -> None:
        normalized = normalize_name(self.name_edit.text())
        if normalized != self.name_edit.text():
            self.name_edit.setText(normalized)
            self.changed.emit()

    # ------------------------------------------------------------ errors
    def error(self) -> tuple[QWidget, str] | None:
        """The field with a problem, and the problem."""
        name_error = variable_name_error(self.name)
        if name_error:
            return self.name_edit, name_error
        try:
            self.variable()
        except ValueError as e:
            return (self.multi_edit if self._kind in _MULTILINE else self.line_edit), f"{self.name}: {e}"
        return None

    def show_error(self, error: tuple[QWidget, str] | None) -> None:
        for field in (self.name_edit, self.line_edit, self.multi_edit):
            wrong = error is not None and error[0] is field
            theme.set_state(field, "invalid", wrong)
            field.setToolTip(error[1] if error is not None and wrong else "")


class VariablesForm(QWidget):
    changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._rows: list[_VarRow] = []
        self._editing = False

        title = QLabel("Variáveis")
        theme.set_role(title, "title")
        hint = theme.WrapLabel("Use <code>{{ nome }}</code> nos textos e no modelo.")
        theme.set_role(hint, "muted")
        self.fill_btn = QPushButton("Preencher")
        self.fill_btn.setToolTip("Mostrar só os valores, para preencher")
        self.edit_btn = QPushButton("Editar")
        self.edit_btn.setToolTip("Adicionar, renomear e remover variáveis, e mudar o tipo e a descrição")
        modes = QButtonGroup(self)  # exclusive
        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch(1)
        for btn in (self.fill_btn, self.edit_btn):
            btn.setCheckable(True)
            theme.set_role(btn, "pill")
            modes.addButton(btn)
            header.addWidget(btn)
        self.edit_btn.toggled.connect(self.set_editing)

        self._rows_widget = QWidget()
        self._rows_widget.setObjectName("rows")
        self._rows_layout = QVBoxLayout(self._rows_widget)
        self._rows_layout.setContentsMargins(0, 0, 8, 0)
        self._rows_layout.setSpacing(8)
        self._rows_layout.addStretch(1)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setWidget(self._rows_widget)

        self.add_btn = QPushButton(" Adicionar variável")
        self.add_btn.setIcon(theme.icon("plus"))
        self.add_btn.clicked.connect(lambda: self.add_row(focus=True))
        self._empty_label = QLabel()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 0, 0, 0)
        layout.addLayout(header)
        layout.addWidget(hint)
        layout.addWidget(self._empty_label)
        layout.addWidget(self._scroll, 1)
        bottom = QHBoxLayout()
        bottom.addWidget(self.add_btn)
        bottom.addStretch(1)
        layout.addLayout(bottom)
        self.fill_btn.setChecked(True)
        self.set_editing(False)

    def set_editing(self, editing: bool) -> None:
        """Edit mode (name, type, description, add and remove) or just filling in the values."""
        self._editing = editing
        (self.edit_btn if editing else self.fill_btn).setChecked(True)
        self.add_btn.setVisible(editing)
        button = "Adicionar variável" if editing else "Editar"
        self._empty_label.setText(f"Nenhuma variável. Clique em <b>{button}</b>.")
        for row in self._rows:
            row.set_editing(editing)

    def names(self) -> list[str]:
        """Valid variable names currently in the form (saved or not)."""
        return [row.name for row in self._rows if variable_name_error(row.name) is None]

    def set_variables(self, variables: dict[str, Variable]) -> None:
        for row in self._rows:
            row.deleteLater()
        self._rows.clear()
        for name, variable in variables.items():
            self._insert_row(name, variable)
        self._update_state()

    def _insert_row(self, name: str, variable: Variable) -> _VarRow:
        row = _VarRow(name, variable)
        row.changed.connect(self._on_row_changed)
        row.remove_requested.connect(self._remove_row)
        self._rows.append(row)
        self._rows_layout.insertWidget(self._rows_layout.count() - 1, row)
        row.set_editing(self._editing)
        return row

    def add_row(self, name: str = "", variable: Variable = Variable(), *, focus: bool = False) -> _VarRow:
        row = self._insert_row(name, variable)
        self._on_row_changed()
        if focus:
            row.name_edit.setFocus()
            self._scroll.ensureWidgetVisible(row)
        return row

    def _remove_row(self, row: _VarRow) -> None:
        self._rows.remove(row)
        row.deleteLater()
        self._on_row_changed()

    def _on_row_changed(self) -> None:
        self._update_state()
        self.changed.emit()

    def _row_errors(self) -> list[tuple[_VarRow, tuple[QWidget, str] | None]]:
        seen: set[str] = set()
        result: list[tuple[_VarRow, tuple[QWidget, str] | None]] = []
        for row in self._rows:
            error: tuple[QWidget, str] | None = None  # blank rows are ignored on save
            if not row.is_blank():
                error = (row.name_edit, f"Nome repetido: {row.name!r}.") if row.name in seen else row.error()
                seen.add(row.name)
            result.append((row, error))
        return result

    def _update_state(self) -> None:
        self._empty_label.setVisible(not self._rows)
        for row, error in self._row_errors():
            row.show_error(error)

    def variables(self) -> dict[str, Variable]:
        """Current variables; raises ProjectFileError (and focuses the field) when one is invalid."""
        for row, error in self._row_errors():
            if error is not None:
                if error[0] is row.name_edit:  # not shown when filling in
                    self.set_editing(True)
                error[0].setFocus()
                self._scroll.ensureWidgetVisible(row)
                raise ProjectFileError(f"Variáveis: {error[1]}")
        return {row.name: row.variable() for row in self._rows if not row.is_blank()}
