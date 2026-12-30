"""A small terminal emulator widget: a pseudo terminal (ConPTY via pywinpty on Windows, ptyprocess
elsewhere) whose output is interpreted by pyte and painted cell by cell.

Enough for the interactive UIs of the AI agents (Claude Code, opencode, Antigravity CLI): colors
(16/256/true color), bold/italic/underline/reverse, cursor keys, bracketed paste, mouse wheel
(scrollback, or SGR wheel events when the program asks for the mouse), selection and copy/paste.
"""

import os
import re
import sys
import threading
from pathlib import Path
from typing import Protocol

import pyte
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QFocusEvent,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import QMenu, QSizePolicy, QWidget

# pyte stores private (DEC) modes shifted left by 5.
_DECCKM = 1 << 5            # application cursor keys
_MOUSE_MODES = {m << 5 for m in (1000, 1002, 1003)}
_SGR_MOUSE = 1006 << 5
_BRACKETED_PASTE = 2004 << 5

BACKGROUND = "#1e1e1e"
FOREGROUND = "#d4d4d4"
_NAMED_COLORS: dict[str, str] = {
    "black": "#000000", "red": "#cd3131", "green": "#0dbc79", "brown": "#e5e510",
    "blue": "#2472c8", "magenta": "#bc3fbc", "cyan": "#11a8cd", "white": "#e5e5e5",
    "brightblack": "#666666", "brightred": "#f14c4c", "brightgreen": "#23d18b", "brightbrown": "#f5f543",
    "brightblue": "#3b8eea", "brightmagenta": "#d670d6", "brightcyan": "#29b8db", "brightwhite": "#ffffff",
}
_KEYS: dict[int, str] = {
    Qt.Key.Key_Return: "\r", Qt.Key.Key_Enter: "\r", Qt.Key.Key_Backspace: "\x7f",
    Qt.Key.Key_Tab: "\t", Qt.Key.Key_Backtab: "\x1b[Z", Qt.Key.Key_Escape: "\x1b",
    Qt.Key.Key_Insert: "\x1b[2~", Qt.Key.Key_Delete: "\x1b[3~",
    Qt.Key.Key_PageUp: "\x1b[5~", Qt.Key.Key_PageDown: "\x1b[6~",
    Qt.Key.Key_F1: "\x1bOP", Qt.Key.Key_F2: "\x1bOQ", Qt.Key.Key_F3: "\x1bOR", Qt.Key.Key_F4: "\x1bOS",
    Qt.Key.Key_F5: "\x1b[15~", Qt.Key.Key_F6: "\x1b[17~", Qt.Key.Key_F7: "\x1b[18~", Qt.Key.Key_F8: "\x1b[19~",
    Qt.Key.Key_F9: "\x1b[20~", Qt.Key.Key_F10: "\x1b[21~", Qt.Key.Key_F11: "\x1b[23~", Qt.Key.Key_F12: "\x1b[24~",
}
_CURSOR_KEYS: dict[int, str] = {
    Qt.Key.Key_Up: "A", Qt.Key.Key_Down: "B", Qt.Key.Key_Right: "C", Qt.Key.Key_Left: "D",
    Qt.Key.Key_Home: "H", Qt.Key.Key_End: "F",
}


class _Pty(Protocol):
    def read(self, size: int = ...) -> str: ...
    def write(self, s: str) -> int: ...
    def setwinsize(self, rows: int, cols: int) -> None: ...
    def isalive(self) -> bool: ...
    def terminate(self, force: bool = ...) -> bool: ...


def _spawn(argv: list[str], cwd: Path, rows: int, cols: int, extra_env: dict[str, str] | None = None) -> _Pty:
    env = {**os.environ, "TERM": "xterm-256color", "COLORTERM": "truecolor", **(extra_env or {})}
    if sys.platform == "win32":
        from winpty import PtyProcess  # type: ignore[import-untyped]

        if Path(argv[0]).suffix.lower() in (".cmd", ".bat"):  # npm shims need cmd.exe
            argv = [os.environ.get("COMSPEC", "cmd.exe"), "/c", *argv]
        return PtyProcess.spawn(argv, cwd=str(cwd), env=env, dimensions=(rows, cols))  # type: ignore[no-any-return]
    from ptyprocess import PtyProcessUnicode  # type: ignore[import-not-found,import-untyped,unused-ignore]

    return PtyProcessUnicode.spawn(argv, cwd=str(cwd), env=env, dimensions=(rows, cols))  # type: ignore[no-any-return]


_CSI = re.compile(r"\x1b\[([0-?]*)([ -/]*)([@-~])")
_PARTIAL_ESCAPE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*)?$")


def _sgr_colon(group: str) -> str:
    """One ``:``-separated SGR parameter (``38:2::r:g:b``, ``4:3``) in the ``;`` form pyte knows."""
    parts = group.split(":")
    head = parts[0]
    if head in ("38", "48", "58") and len(parts) > 1:
        values = [p for p in parts[2:] if p != ""]
        if parts[1] == "2" and len(values) >= 3:
            return f"{head};2;{';'.join(values[-3:])}" if head != "58" else ""
        if parts[1] == "5" and values:
            return f"{head};5;{values[0]}" if head != "58" else ""
        return ""
    if head == "4":  # underline styles: 4:0 = off
        return "24" if parts[1:2] == ["0"] else "4"
    return head


def _fix_csi(match: re.Match[str]) -> str:
    params, intermediate, final = match.groups()
    if params[:1] in ("<", "=", ">"):  # xterm modifyOtherKeys, kitty keyboard, secondary DA…
        return ""
    if final == "u":  # kitty keyboard protocol; plain CSI u restores the cursor
        return "\x1b8" if not params and not intermediate else ""
    if final == "s" and not params and not intermediate:
        return "\x1b7"
    if ":" in params:
        if final != "m":
            return ""
        params = ";".join(p for p in (_sgr_colon(g) for g in params.split(";")) if p)
        return f"\x1b[{params}m" if params else ""
    return match.group(0)


class _EscapeFilter:
    """Rewrites or drops the CSI sequences pyte misreads (it would draw part of them as text or
    take ``CSI >4;2m`` for "underline"). Holds back an escape sequence cut between two reads."""

    def __init__(self) -> None:
        self._pending = ""

    def feed(self, data: str) -> str:
        data = self._pending + data
        partial = _PARTIAL_ESCAPE.search(data)
        if partial is not None and len(data) - partial.start() < 64:
            data, self._pending = data[:partial.start()], data[partial.start():]
        else:
            self._pending = ""
        return _CSI.sub(_fix_csi, data)


class _Reader(QObject):
    output = Signal(str)
    finished = Signal()


class TerminalWidget(QWidget):
    """Runs one program at a time in a pseudo terminal and shows it."""

    finished = Signal()  # the program ended (or could not be read anymore)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled, True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(200, 120)
        self.setCursor(Qt.CursorShape.IBeamCursor)

        font = QFont()
        font.setFamilies(["Cascadia Mono", "Consolas", "DejaVu Sans Mono", "Menlo", "monospace"])
        font.setStyleHint(QFont.StyleHint.TypeWriter)
        font.setFixedPitch(True)
        font.setPointSize(10)
        self.setFont(font)
        self._update_metrics()

        self._cols, self._rows = 80, 24
        self.vt = pyte.HistoryScreen(self._cols, self._rows, history=5000, ratio=0.15)
        self.vt.write_process_input = self._send  # type: ignore[method-assign]
        self.stream = pyte.Stream(self.vt)
        self._filter = _EscapeFilter()
        self._pty: _Pty | None = None
        self._reader: _Reader | None = None
        self._sel_start: tuple[int, int] | None = None
        self._sel_end: tuple[int, int] | None = None
        self._repaint = QTimer(self)
        self._repaint.setSingleShot(True)
        self._repaint.setInterval(15)
        self._repaint.timeout.connect(self._flush)
        self._message = ""

    # ------------------------------------------------------------ process
    def start(self, argv: list[str], cwd: Path, env: dict[str, str] | None = None) -> None:
        """Run ``argv``, with the variables of ``env`` added to the environment (raises
        OSError/FileNotFoundError when it cannot start)."""
        self.stop()
        self._message = ""
        self.vt.reset()
        self._filter = _EscapeFilter()
        self._recompute_size(force=True)
        pty = _spawn(argv, cwd, self._rows, self._cols, env)
        reader = _Reader()
        reader.output.connect(self._on_output)
        reader.finished.connect(self._on_finished)
        self._pty, self._reader = pty, reader
        threading.Thread(target=self._read_loop, args=(pty, reader), daemon=True).start()
        self.update()

    def is_running(self) -> bool:
        return self._pty is not None and self._pty.isalive()

    def stop(self) -> None:
        pty, self._pty = self._pty, None
        if self._reader is not None:
            self._reader.output.disconnect()
            self._reader.finished.disconnect()
            self._reader = None
        if pty is not None and pty.isalive():
            try:
                pty.terminate(force=True)
            except Exception:  # noqa: BLE001 - already gone
                pass

    def show_message(self, text: str) -> None:
        """Text shown centered while no program runs."""
        self._message = text
        self.update()

    @staticmethod
    def _read_loop(pty: _Pty, reader: _Reader) -> None:
        while True:
            try:
                data = pty.read(65536)
            except (EOFError, OSError):
                break
            try:
                if data:
                    reader.output.emit(data)
                elif not pty.isalive():
                    break
            except RuntimeError:  # the widget is gone (window closed)
                return
        try:
            reader.finished.emit()
        except RuntimeError:
            pass

    def _on_output(self, data: str) -> None:
        try:
            self.stream.feed(self._filter.feed(data))
        except Exception:  # noqa: BLE001 - an odd escape sequence must not kill the session
            pass
        if not self._repaint.isActive():
            self._repaint.start()

    def _on_finished(self) -> None:
        self._flush()
        self._pty = None
        self._reader = None
        self.finished.emit()

    def _send(self, data: str) -> None:
        if self._pty is not None and data:
            try:
                self._pty.write(data)
            except (EOFError, OSError):
                pass

    def _flush(self) -> None:
        dirty = self.vt.dirty
        if dirty and len(dirty) < self._rows:
            for row in dirty:
                self.update(QRect(0, row * self._ch, self.width(), self._ch))
        self.update(self._cursor_rect())
        if not dirty or len(dirty) >= self._rows:
            self.update()
        dirty.clear()

    # ------------------------------------------------------------ geometry
    def _update_metrics(self) -> None:
        fm = QFontMetrics(self.font())
        self._cw = max(1, fm.horizontalAdvance("M"))
        self._ch = max(1, fm.height())
        self._ascent = fm.ascent()

    def _recompute_size(self, force: bool = False) -> None:
        cols = max(20, (self.width() - 4) // self._cw)
        rows = max(5, (self.height() - 4) // self._ch)
        if not force and (cols, rows) == (self._cols, self._rows):
            return
        self._cols, self._rows = cols, rows
        self.vt.resize(rows, cols)
        if self._pty is not None:
            try:
                self._pty.setwinsize(rows, cols)
            except Exception:  # noqa: BLE001
                pass

    def resizeEvent(self, event: QResizeEvent) -> None:
        self._recompute_size()
        super().resizeEvent(event)

    def _cursor_rect(self) -> QRect:
        c = self.vt.cursor
        return QRect(2 + c.x * self._cw, 2 + c.y * self._ch, self._cw * 2, self._ch)

    def _cell_at(self, pos: QPoint) -> tuple[int, int]:
        col = min(max(0, (pos.x() - 2) // self._cw), self._cols - 1)
        row = min(max(0, (pos.y() - 2) // self._ch), self._rows - 1)
        return row, col

    # ------------------------------------------------------------ painting
    @staticmethod
    def _color(name: str, default: str) -> QColor:
        if name == "default":
            return QColor(default)
        if name in _NAMED_COLORS:
            return QColor(_NAMED_COLORS[name])
        if len(name) == 6:
            return QColor("#" + name)
        return QColor(default)

    def _selection(self) -> tuple[tuple[int, int], tuple[int, int]] | None:
        if self._sel_start is None or self._sel_end is None or self._sel_start == self._sel_end:
            return None
        return min(self._sel_start, self._sel_end), max(self._sel_start, self._sel_end)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(event.rect(), QColor(BACKGROUND))
        base = self.font()
        fonts: dict[tuple[bool, bool, bool, bool], QFont] = {}
        sel = self._selection()
        first = max(0, (event.rect().top() - 2) // self._ch)
        last = min(self._rows - 1, (event.rect().bottom() - 2) // self._ch)
        buffer = self.vt.buffer
        for row in range(first, last + 1):
            line = buffer[row]
            y = 2 + row * self._ch
            col = 0
            while col < self._cols:
                char = line[col]
                fg = self._color(char.fg, FOREGROUND)
                bg = self._color(char.bg, BACKGROUND)
                if char.bold and char.fg in _NAMED_COLORS and not char.fg.startswith("bright"):
                    fg = QColor(_NAMED_COLORS["bright" + char.fg])
                selected = sel is not None and sel[0] <= (row, col) < sel[1]
                if char.reverse != selected:
                    fg, bg = bg, fg
                width = 2 if col + 1 < self._cols and line[col + 1].data == "" and char.data else 1
                x = 2 + col * self._cw
                if bg.name() != BACKGROUND:
                    painter.fillRect(x, y, self._cw * width, self._ch, bg)
                text = char.data
                if text and text != " ":
                    key = (char.bold, char.italics, char.underscore, char.strikethrough)
                    font = fonts.get(key)
                    if font is None:
                        font = QFont(base)
                        font.setBold(char.bold)
                        font.setItalic(char.italics)
                        font.setUnderline(char.underscore)
                        font.setStrikeOut(char.strikethrough)
                        fonts[key] = font
                    painter.setFont(font)
                    painter.setPen(fg)
                    painter.drawText(x, y + self._ascent, text)
                elif char.underscore:
                    painter.fillRect(x, y + self._ch - 2, self._cw * width, 1, fg)
                col += width
        self._paint_cursor(painter)
        if self._pty is None and self._message:
            painter.setPen(QColor("#9e9e9e"))
            painter.setFont(base)
            painter.drawText(self.rect().adjusted(20, 20, -20, -20),
                             Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self._message)
        painter.end()

    def _paint_cursor(self, painter: QPainter) -> None:
        cursor = self.vt.cursor
        at_bottom = self.vt.history.position >= self.vt.history.size
        if cursor.hidden or self._pty is None or not at_bottom:
            return
        rect = QRect(2 + cursor.x * self._cw, 2 + cursor.y * self._ch, self._cw, self._ch)
        color = QColor(FOREGROUND)
        if self.hasFocus():
            color.setAlpha(150)
            painter.fillRect(rect, color)
        else:
            painter.setPen(color)
            painter.drawRect(rect.adjusted(0, 0, -1, -1))

    def focusInEvent(self, event: QFocusEvent) -> None:
        self.update(self._cursor_rect())
        super().focusInEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        self.update(self._cursor_rect())
        super().focusOutEvent(event)

    # ------------------------------------------------------------ keyboard
    def event(self, event: QEvent) -> bool:
        # Keys typed in the terminal go to the program, not to the window's shortcuts (Ctrl+S, F5…).
        if event.type() == QEvent.Type.ShortcutOverride and self._pty is not None:
            event.accept()
            return True
        return super().event(event)

    def focusNextPrevChild(self, next: bool) -> bool:  # noqa: A002 - Qt's name
        return False  # Tab goes to the program

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self._pty is None:
            super().keyPressEvent(event)
            return
        mods = event.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        alt = bool(mods & Qt.KeyboardModifier.AltModifier)
        key = event.key()

        if ctrl and shift and key == Qt.Key.Key_C:
            self.copy()
            return
        if ctrl and key == Qt.Key.Key_V:
            self.paste()
            return
        if ctrl and not shift and key == Qt.Key.Key_C and self._selection() is not None:
            self.copy()
            self._clear_selection()
            return
        if shift and key in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
            self._scroll(-self._rows // 2 if key == Qt.Key.Key_PageUp else self._rows // 2)
            return

        data = self._key_data(event, key, ctrl, shift, alt)
        if data:
            self._clear_selection()
            self._send(data)

    def _key_data(self, event: QKeyEvent, key: int, ctrl: bool, shift: bool, alt: bool) -> str:
        if key in _CURSOR_KEYS:
            letter = _CURSOR_KEYS[key]
            modifier = 1 + shift + 2 * alt + 4 * ctrl
            if modifier > 1:
                return f"\x1b[1;{modifier}{letter}"
            return ("\x1bO" if _DECCKM in self.vt.mode else "\x1b[") + letter
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (shift or alt):
            return "\x1b\r"  # newline inside the prompt (Claude Code, opencode)
        if key in _KEYS:
            data = _KEYS[key]
            return "\x1b" + data if alt and data != "\x1b" else data
        if ctrl and Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
            return ("\x1b" if alt else "") + chr(key - Qt.Key.Key_A + 1)
        if ctrl and key == Qt.Key.Key_Space:
            return "\x00"
        text = event.text()
        if not text:
            return ""
        return ("\x1b" + text) if alt and not ctrl else text

    def inputMethodEvent(self, event: QEvent) -> None:  # composed characters (accents, IME)
        text = event.commitString()  # type: ignore[attr-defined]
        if text:
            self._send(text)
        event.accept()

    # ------------------------------------------------------------ clipboard
    def copy(self) -> None:
        sel = self._selection()
        if sel is None:
            return
        (r0, c0), (r1, c1) = sel
        lines = []
        for row in range(r0, r1 + 1):
            start = c0 if row == r0 else 0
            end = c1 if row == r1 else self._cols
            line = self.vt.buffer[row]
            lines.append("".join(line[c].data for c in range(start, end)).rstrip())
        QGuiApplication.clipboard().setText("\n".join(lines))

    def paste(self) -> None:
        text = QGuiApplication.clipboard().text()
        if not text or self._pty is None:
            return
        text = text.replace("\r\n", "\n").replace("\n", "\r")
        if _BRACKETED_PASTE in self.vt.mode:
            text = f"\x1b[200~{text}\x1b[201~"
        self._send(text)

    def _clear_selection(self) -> None:
        if self._selection() is not None:
            self._sel_start = self._sel_end = None
            self.update()

    # ------------------------------------------------------------ mouse
    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.setFocus()
        if event.button() == Qt.MouseButton.LeftButton:
            self._sel_start = self._sel_end = self._cell_at(event.position().toPoint())
            self.update()
        elif event.button() == Qt.MouseButton.MiddleButton:
            self.paste()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton and self._sel_start is not None:
            row, col = self._cell_at(event.position().toPoint())
            self._sel_end = (row, col + 1) if (row, col) >= self._sel_start else (row, col)
            self.update()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        row, col = self._cell_at(event.position().toPoint())
        line = self.vt.buffer[row]
        start = end = col
        while start > 0 and not line[start - 1].data.isspace() and line[start - 1].data:
            start -= 1
        while end < self._cols and not line[end].data.isspace() and line[end].data:
            end += 1
        self._sel_start, self._sel_end = (row, start), (row, end)
        self.update()

    def wheelEvent(self, event: QWheelEvent) -> None:
        steps = event.angleDelta().y() // 40
        if not steps:
            return
        if self._pty is not None and self.vt.mode & _MOUSE_MODES and _SGR_MOUSE in self.vt.mode:
            row, col = self._cell_at(event.position().toPoint())
            button = 64 if steps > 0 else 65
            self._send(f"\x1b[<{button};{col + 1};{row + 1}M" * min(abs(steps), 5))
            return
        self._scroll(-steps)

    def _scroll(self, lines: int) -> None:
        """Move through the scrollback: negative = up."""
        if lines < 0:
            self.vt.prev_page()
        else:
            self.vt.next_page()
        self.update()

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        menu = QMenu(self)
        copy = menu.addAction("Copiar (Ctrl+Shift+C)", self.copy)
        copy.setEnabled(self._selection() is not None)
        paste = menu.addAction("Colar (Ctrl+V)", self.paste)
        paste.setEnabled(self._pty is not None)
        menu.exec(event.globalPos())

