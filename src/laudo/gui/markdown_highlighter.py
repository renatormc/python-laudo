"""Syntax highlighting for the markdown dialect used by laudo (markdown + Jinja + macros)."""

from PySide6.QtCore import QRegularExpression
from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat, QTextDocument

# rule name -> (color on light background, color on dark background)
_COLORS: dict[str, tuple[str, str]] = {
    "heading": ("#1565c0", "#64b5f6"),
    "list": ("#e65100", "#ffa726"),
    "jinja": ("#6a1b9a", "#ce93d8"),
    "comment": ("#757575", "#9e9e9e"),
    "macro": ("#00838f", "#4dd0e1"),
    "section": ("#c62828", "#ef5350"),
    "reference": ("#2e7d32", "#81c784"),
}


def _fmt(color: str, *, bold: bool = False, italic: bool = False) -> QTextCharFormat:
    f = QTextCharFormat()
    f.setForeground(QColor(color))
    if bold:
        f.setFontWeight(QFont.Weight.Bold)
    if italic:
        f.setFontItalic(True)
    return f


class MarkdownHighlighter(QSyntaxHighlighter):
    def __init__(self, document: QTextDocument, dark: bool = False):
        super().__init__(document)
        self._set_rules(dark)

    def set_dark(self, dark: bool) -> None:
        self._set_rules(dark)
        self.rehighlight()

    def _set_rules(self, dark: bool) -> None:
        i = 1 if dark else 0
        c = {name: colors[i] for name, colors in _COLORS.items()}
        bold = QTextCharFormat()
        bold.setFontWeight(QFont.Weight.Bold)
        italic = QTextCharFormat()
        italic.setFontItalic(True)
        # Later rules paint over earlier ones.
        self._rules: list[tuple[QRegularExpression, QTextCharFormat]] = [
            (QRegularExpression(r"\*\*[^*\n]+\*\*"), bold),
            (QRegularExpression(r"(?<![*\w])\*(?![\s*])[^*\n]+?\*(?!\*)"), italic),
            (QRegularExpression(r"^\s*(?:[-*+]|\d+[.)])\s"), _fmt(c["list"], bold=True)),
            (QRegularExpression(r"^#{1,6}\s.*$"), _fmt(c["heading"], bold=True)),
            (QRegularExpression(r"\$\{[^}\n]*\}"), _fmt(c["reference"])),
            (QRegularExpression(r"\{\{.*?\}\}|\{%.*?%\}"), _fmt(c["jinja"])),
            (QRegularExpression(r"\{#.*?#\}"), _fmt(c["comment"], italic=True)),
            (
                QRegularExpression(r"^\s*(?:image|image_group|table|tabela)\(.*\)\s*$"),
                _fmt(c["macro"], bold=True),
            ),
            (QRegularExpression(r"^\s*\[\[.+?\]\]"), _fmt(c["section"], bold=True)),
        ]

    def highlightBlock(self, text: str) -> None:
        for pattern, fmt in self._rules:
            it = pattern.globalMatch(text)
            while it.hasNext():
                m = it.next()
                self.setFormat(m.capturedStart(), m.capturedLength(), fmt)
