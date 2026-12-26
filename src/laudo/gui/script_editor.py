"""Code editor for the Python scripts of a laudo: line numbers, indentation and syntax colors."""

import builtins
import keyword

from PySide6.QtCore import QRect, QRegularExpression, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QKeyEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QResizeEvent,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import QPlainTextEdit, QWidget

INDENT = " " * 4

# rule name -> (color on light background, color on dark background)
_COLORS: dict[str, tuple[str, str]] = {
    "keyword": ("#6a1b9a", "#ce93d8"),
    "builtin": ("#00838f", "#4dd0e1"),
    "number": ("#e65100", "#ffa726"),
    "definition": ("#1565c0", "#64b5f6"),
    "string": ("#2e7d32", "#81c784"),
    "comment": ("#757575", "#9e9e9e"),
}
_BUILTINS = [n for n in dir(builtins) if not n.startswith("_") and n not in keyword.kwlist]
# Strings and comments are found together: a # inside a string is not a comment, nor the opposite.
_TOKENS = QRegularExpression(
    r'(?<triple>"""|\'\'\')|(?<string>"(?:[^"\\]|\\.)*"?|\'(?:[^\'\\]|\\.)*\'?)|(?<comment>#.*$)'
)
_TRIPLES = ('"""', "'''")


class PythonHighlighter(QSyntaxHighlighter):
    def __init__(self, document: QTextDocument, dark: bool = False):
        super().__init__(document)
        self._set_formats(dark)

    def set_dark(self, dark: bool) -> None:
        self._set_formats(dark)
        self.rehighlight()

    def _set_formats(self, dark: bool) -> None:
        self._formats: dict[str, QTextCharFormat] = {}
        for name, colors in _COLORS.items():
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(colors[1 if dark else 0]))
            self._formats[name] = fmt
        self._formats["keyword"].setFontWeight(QFont.Weight.Bold)
        self._formats["comment"].setFontItalic(True)
        self._rules = [
            (QRegularExpression(rf"\b(?:{'|'.join(_BUILTINS)})\b"), 0, self._formats["builtin"]),
            (QRegularExpression(r"\b\d[\w.]*"), 0, self._formats["number"]),
            (QRegularExpression(rf"\b(?:{'|'.join(keyword.kwlist)})\b"), 0, self._formats["keyword"]),
            (QRegularExpression(r"\b(?:def|class)\s+(\w+)"), 1, self._formats["definition"]),
        ]

    def highlightBlock(self, text: str) -> None:
        for pattern, group, fmt in self._rules:
            matches = pattern.globalMatch(text)
            while matches.hasNext():
                m = matches.next()
                self.setFormat(m.capturedStart(group), m.capturedLength(group), fmt)
        # Block state: 1 or 2 while inside a triple-quoted string (index in _TRIPLES + 1).
        self.setCurrentBlockState(0)
        position, inside = 0, max(self.previousBlockState(), 0)
        while True:
            if inside:
                end = text.find(_TRIPLES[inside - 1], position)
                stop = len(text) if end < 0 else end + 3
                self.setFormat(position, stop - position, self._formats["string"])
                if end < 0:
                    self.setCurrentBlockState(inside)
                    return
                position, inside = stop, 0
            m = _TOKENS.match(text, position)
            if not m.hasMatch():
                return
            if m.capturedStart("triple") >= 0:
                inside = _TRIPLES.index(m.captured("triple")) + 1
                self.setFormat(m.capturedStart(), 3, self._formats["string"])
            else:
                kind = "comment" if m.capturedStart("comment") >= 0 else "string"
                self.setFormat(m.capturedStart(), m.capturedLength(), self._formats[kind])
            position = m.capturedEnd()


class _LineNumbers(QWidget):
    def __init__(self, editor: "ScriptEdit"):
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self._editor.numbers_width(), 0)

    def paintEvent(self, event: QPaintEvent) -> None:
        self._editor.paint_numbers(event)


class ScriptEdit(QPlainTextEdit):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self._numbers = _LineNumbers(self)
        self.blockCountChanged.connect(lambda _n: self._update_margin())
        self.updateRequest.connect(self._on_update_request)
        self._update_margin()

    def setDocument(self, document: QTextDocument) -> None:
        super().setDocument(document)
        self._update_margin()

    # ------------------------------------------------------------ line numbers
    def numbers_width(self) -> int:
        digits = max(2, len(str(self.blockCount())))
        return 12 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_margin(self) -> None:
        self.setViewportMargins(self.numbers_width(), 0, 0, 0)
        self._place_numbers()

    def _place_numbers(self) -> None:
        area = self.contentsRect()
        self._numbers.setGeometry(QRect(area.left(), area.top(), self.numbers_width(), area.height()))
        self._numbers.update()

    def _on_update_request(self, rect: QRect, dy: int) -> None:
        if dy:
            self._numbers.scroll(0, dy)
        else:
            self._numbers.update(0, rect.y(), self._numbers.width(), rect.height())

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._place_numbers()

    def paint_numbers(self, event: QPaintEvent) -> None:
        painter = QPainter(self._numbers)
        painter.fillRect(event.rect(), self.palette().color(QPalette.ColorRole.AlternateBase))
        painter.setPen(self.palette().color(QPalette.ColorRole.PlaceholderText))
        painter.setFont(self.font())
        block = self.firstVisibleBlock()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        while block.isValid() and top <= event.rect().bottom():
            height = self.blockBoundingRect(block).height()
            if top + height >= event.rect().top():
                painter.drawText(
                    0, round(top), self._numbers.width() - 6, round(height),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(block.blockNumber() + 1),
                )
            top += height
            block = block.next()

    # ------------------------------------------------------------ indentation
    def keyPressEvent(self, event: QKeyEvent) -> None:
        plain = not event.modifiers() & ~(Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.KeypadModifier)
        if plain and event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            self._indent(back=event.key() == Qt.Key.Key_Backtab)
        elif plain and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._new_line()
        else:
            super().keyPressEvent(event)

    def _new_line(self) -> None:
        """Keep the indentation of the line, one level deeper after ``:``."""
        cursor = self.textCursor()
        cursor.beginEditBlock()
        cursor.removeSelectedText()
        before = cursor.block().text()[: cursor.positionInBlock()]
        indent = before[: len(before) - len(before.lstrip())]
        cursor.insertText("\n" + indent + (INDENT if before.rstrip().endswith(":") else ""))
        cursor.endEditBlock()
        self.setTextCursor(cursor)
        self.ensureCursorVisible()

    def _indent(self, back: bool) -> None:
        """Tab and Shift+Tab: the selected lines, or the current position."""
        cursor = self.textCursor()
        if not back and not cursor.hasSelection():
            cursor.insertText(" " * (len(INDENT) - cursor.positionInBlock() % len(INDENT)))
            return
        document = self.document()
        first = document.findBlock(cursor.selectionStart())
        last = document.findBlock(cursor.selectionEnd())
        if last != first and cursor.selectionEnd() == last.position():
            last = last.previous()  # nothing of this line is selected
        edit = QTextCursor(document)
        edit.beginEditBlock()
        for number in range(first.blockNumber(), last.blockNumber() + 1):
            block = document.findBlockByNumber(number)
            edit.setPosition(block.position())
            if not back:
                if block.text().strip():
                    edit.insertText(INDENT)
                continue
            text = block.text()
            spaces = 1 if text.startswith("\t") else min(len(text) - len(text.lstrip(" ")), len(INDENT))
            edit.setPosition(block.position() + spaces, QTextCursor.MoveMode.KeepAnchor)
            edit.removeSelectedText()
        edit.endEditBlock()
