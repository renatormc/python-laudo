"""Look of the program: Fusion style, one palette (light or dark) and one style sheet.

The user chooses the theme (``Config.theme``): light, dark or the one of the system. It can change with
windows open: ``apply_theme`` also swaps the icons in use, and ``notifier.changed`` tells whoever keeps
colors of its own.

Widgets carry no style of their own; they say what they are with a property (``set_role``) and the
style sheet does the rest. Icons are the stroke SVGs of ``assets/icons``, tinted by ``icon()``.
"""

import os
import sys
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from string import Template

from PySide6.QtCore import QByteArray, QEvent, QLibraryInfo, QObject, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QGuiApplication, QIcon, QPainter, QPalette, QPixmap, QResizeEvent
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel, QListWidget, QWidget

from ..config import THEME_DARK, THEME_SYSTEM, load_config
from ..errors import LaudoError
from ..tempfiles import temp_dir

ICONS_DIR = Path(__file__).parent / "assets" / "icons"


@dataclass(frozen=True)
class Colors:
    window: str
    surface: str  # editors, fields, cards
    border: str
    field_border: str
    hover: str
    pressed: str
    text: str
    muted: str
    disabled: str
    accent: str
    accent_hover: str
    accent_soft: str  # selected item
    accent_text: str  # text on accent_soft
    on_accent: str
    selection: str  # selected text
    error: str
    scroll: str


LIGHT = Colors(
    window="#f5f6f8", surface="#ffffff", border="#e1e4e9", field_border="#cdd2da", hover="#e9ecf0",
    pressed="#dde1e7", text="#1f2430", muted="#667085", disabled="#a5acb8", accent="#2f6fde",
    accent_hover="#245cbd", accent_soft="#e3ecfc", accent_text="#1d4fa8", on_accent="#ffffff",
    selection="#c5d9fa", error="#d03030", scroll="#c3c9d2",
)
DARK = Colors(
    window="#1b1d22", surface="#23262d", border="#32363f", field_border="#434853", hover="#2d3139",
    pressed="#383d47", text="#e4e6eb", muted="#9aa2b1", disabled="#626977", accent="#3f7be6",
    accent_hover="#5a90f0", accent_soft="#27395c", accent_text="#b4cefb", on_accent="#ffffff",
    selection="#34538c", error="#f07070", scroll="#4a505c",
)

_colors = LIGHT
_mode = THEME_SYSTEM
_applying = False
_dark_desktop: bool | None = None  # palette before ours, for systems that do not tell the scheme


class _Notifier(QObject):
    changed = Signal()


notifier = _Notifier()


def colors() -> Colors:
    return _colors


def is_dark() -> bool:
    return _colors is DARK


_PLATFORM_THEME = "QT_QPA_PLATFORMTHEME"


def create_app() -> QApplication:
    """The application, with the file dialogs of the desktop.

    The Qt of the PySide6 wheels has no KDE integration and shows its own file dialog there; the
    desktop portal opens the right one in any Linux desktop (without a portal, Qt does as before).
    A theme chosen by the user is respected if this Qt has it."""
    existing = QApplication.instance()
    if isinstance(existing, QApplication):
        return existing
    if not sys.platform.startswith("linux"):
        return QApplication(sys.argv)
    chosen = os.environ.get(_PLATFORM_THEME)
    plugins = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath)) / "platformthemes"
    if chosen and (plugins / f"libq{chosen}.so").is_file():
        return QApplication(sys.argv)
    os.environ[_PLATFORM_THEME] = "xdgdesktopportal"
    try:
        return QApplication(sys.argv)
    finally:  # not for the programs opened from here (LibreOffice, AI agent)
        if chosen is None:
            del os.environ[_PLATFORM_THEME]
        else:
            os.environ[_PLATFORM_THEME] = chosen


def _system_is_dark(app: QApplication) -> bool:
    scheme = app.styleHints().colorScheme()
    if scheme == Qt.ColorScheme.Unknown:
        return bool(_dark_desktop)
    return scheme == Qt.ColorScheme.Dark


def _palette(c: Colors) -> QPalette:
    role = QPalette.ColorRole
    palette = QPalette()
    for color, roles in {
        c.window: (role.Window, role.Button, role.AlternateBase),
        c.surface: (role.Base, role.ToolTipBase, role.Light),
        c.text: (role.WindowText, role.Text, role.ButtonText, role.ToolTipText, role.HighlightedText),
        c.muted: (role.PlaceholderText,),
        c.accent: (role.Link, role.LinkVisited, role.Accent) if hasattr(role, "Accent") else (role.Link,),
        c.selection: (role.Highlight,),
        c.border: (role.Mid, role.Midlight),
        c.field_border: (role.Dark, role.Shadow),
    }.items():
        for r in roles:
            palette.setColor(r, QColor(color))
    for r in (role.WindowText, role.Text, role.ButtonText, role.HighlightedText):
        palette.setColor(QPalette.ColorGroup.Disabled, r, QColor(c.disabled))
    return palette


def apply_theme(app: QApplication, mode: str = THEME_SYSTEM) -> None:
    """``mode`` is one of ``config.THEMES``. Call before creating any window, and to change it later."""
    global _mode, _applying, _dark_desktop
    hints = app.styleHints()
    if _dark_desktop is None:
        _dark_desktop = app.palette().color(QPalette.ColorRole.Window).lightness() < 128
        hints.colorSchemeChanged.connect(lambda _scheme: _on_system_changed(app))
    _mode = mode
    _applying = True  # setColorScheme also emits colorSchemeChanged
    try:
        if hasattr(hints, "setColorScheme"):  # Qt 6.8: title bars and native dialogs too
            scheme = Qt.ColorScheme.Dark if mode == THEME_DARK else Qt.ColorScheme.Light
            hints.setColorScheme(Qt.ColorScheme.Unknown if mode == THEME_SYSTEM else scheme)
        _apply(app, _system_is_dark(app) if mode == THEME_SYSTEM else mode == THEME_DARK)
    finally:
        _applying = False


def apply_user_theme(app: QApplication) -> None:
    """The theme of the user configuration (a broken file is reported by whoever needs the rest of it)."""
    try:
        mode = load_config().theme
    except LaudoError:
        mode = THEME_SYSTEM
    apply_theme(app, mode)


def _on_system_changed(app: QApplication) -> None:
    if _mode == THEME_SYSTEM and not _applying and _system_is_dark(app) != is_dark():
        _apply(app, _system_is_dark(app))


def _apply(app: QApplication, dark: bool) -> None:
    global _colors
    _colors = DARK if dark else LIGHT
    app.setStyle("Fusion")
    app.setPalette(_palette(_colors))
    app.setAttribute(Qt.ApplicationAttribute.AA_DontShowIconsInMenus)
    images = {
        "img_check": _tinted_file("check", _colors.on_accent),
        "img_down": _tinted_file("chevron-down", _colors.muted),
        "img_more": _tinted_file("chevron-right", _colors.text),
        "img_up": _tinted_file("chevron-up", _colors.muted),
    }
    app.setStyleSheet(Template(_STYLE).substitute(vars(_colors), **images))
    _swap_icons(app)
    notifier.changed.emit()


# ---------------------------------------------------------------- roles
def set_role(widget: QWidget, role: str) -> None:
    """``title``, ``muted``, ``error``, ``empty`` (labels), ``primary``, ``pill``, ``flat`` (buttons)."""
    widget.setProperty("role", role)


def set_state(widget: QWidget, name: str, on: bool) -> None:
    """Set a property the style sheet looks at (``invalid``, ``selected``) on a visible widget."""
    if bool(widget.property(name)) == on:
        return
    widget.setProperty(name, on)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


class WrapLabel(QLabel):
    """Word-wrapped text that is never cut: layouts treat the height a ``QLabel`` needs for its width
    as a wish, and squeeze it when the window is short (Qt opens dialogs with at most 2/3 of the
    screen). Here it is the minimum height."""

    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setWordWrap(True)

    def _fit(self) -> None:
        self.setMinimumHeight(0)  # heightForWidth() counts the current minimum
        self.setMinimumHeight(max(self.heightForWidth(self.width()), 0))

    def setText(self, text: str) -> None:
        super().setText(text)
        self._fit()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._fit()


# ---------------------------------------------------------------- icons
def _svg(name: str, color: str) -> bytes:
    return (ICONS_DIR / f"{name}.svg").read_text(encoding="utf-8").replace("currentColor", color).encode()


def _tinted_file(name: str, color: str) -> str:
    """The style sheet only takes images from files."""
    path = temp_dir() / "tema" / f"{name}-{color.lstrip('#')}.svg"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_svg(name, color))
    return path.as_posix()


_icon_sources: dict[int, tuple[str, str]] = {}  # QIcon.cacheKey() -> arguments of icon()


def icon(name: str, color: str = "text") -> QIcon:
    """``color`` is the name of a field of ``Colors``."""
    result = _icon(name, getattr(_colors, color), _colors.disabled)
    _icon_sources[result.cacheKey()] = (name, color)
    return result


def _swap_icons(app: QApplication) -> None:
    """Give the icons already in the windows the colors of the current theme."""
    widgets = app.allWidgets()
    holders: list[QAbstractButton | QAction] = [w for w in widgets if isinstance(w, QAbstractButton)]
    holders += {a for w in widgets for a in w.actions()}
    for holder in holders:
        source = _icon_sources.get(holder.icon().cacheKey())
        if source is not None:
            holder.setIcon(icon(*source))
    for widget in widgets:
        if isinstance(widget, QListWidget):
            for item in map(widget.item, range(widget.count())):
                source = _icon_sources.get(item.icon().cacheKey())
                if source is not None:
                    item.setIcon(icon(*source))


@cache
def _icon(name: str, color: str, disabled: str) -> QIcon:
    result = QIcon()
    screen = QGuiApplication.primaryScreen()
    ratio = screen.devicePixelRatio() if screen is not None else 1.0
    for mode, tint in ((QIcon.Mode.Normal, color), (QIcon.Mode.Disabled, disabled)):
        renderer = QSvgRenderer(QByteArray(_svg(name, tint)))
        for size in (16, 18, 24, 32):
            pixmap = QPixmap(QSize(size, size) * ratio)
            pixmap.setDevicePixelRatio(ratio)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            renderer.render(painter, QRectF(0, 0, size, size))
            painter.end()
            result.addPixmap(pixmap, mode)
    return result


_STYLE = """
QToolTip { background: $surface; color: $text; border: 1px solid $border; padding: 4px 6px; }
QDialogButtonBox { dialogbuttonbox-buttons-have-icons: 0; }

/* labels */
QLabel[role="title"] { font-size: 19px; font-weight: 600; }
QLabel[role="muted"] { color: $muted; }
QLabel[role="error"] { color: $error; }
QLabel[role="empty"] { color: $muted; font-size: 15px; padding: 40px; }

/* menus, toolbar and status */
QMenuBar { background: $window; padding: 2px 6px; }
QMenuBar::item { padding: 5px 10px; border-radius: 6px; background: transparent; }
QMenuBar::item:selected { background: $hover; }
QMenu { background: $surface; border: 1px solid $border; padding: 5px; }
QMenu::item { padding: 6px 26px 6px 12px; border-radius: 5px; }
QMenu::item:selected { background: $accent_soft; color: $accent_text; }
QMenu::item:disabled { color: $disabled; background: transparent; }
QMenu::separator { height: 1px; background: $border; margin: 5px 8px; }
QToolBar { background: $window; border: none; border-bottom: 1px solid $border; padding: 5px 10px; spacing: 2px; }
QToolBar::separator { width: 1px; background: $border; margin: 6px 4px; }
QToolBar QCheckBox { padding: 0 5px; }
QStatusBar { background: $window; border-top: 1px solid $border; color: $muted; }
QStatusBar::item { border: none; }
QStatusBar QLabel { color: $muted; padding: 2px 6px; }

/* buttons */
QToolButton { border: none; border-radius: 6px; padding: 6px 7px; background: transparent; }
QToolButton:hover { background: $hover; }
QToolButton:pressed, QToolButton:checked { background: $pressed; }
QToolButton:disabled { color: $disabled; }
QToolButton[role="flat"] { padding: 6px; }
QToolButton[role="primary"] { padding: 6px 14px; }
QToolBarExtension { qproperty-icon: url("$img_more"); padding: 0; }
QPushButton {
    background: $surface; border: 1px solid $field_border; border-radius: 6px; padding: 6px 14px; min-height: 18px;
}
QPushButton:hover { background: $hover; }
QPushButton:pressed { background: $pressed; }
QPushButton:focus { border-color: $accent; }
QPushButton:disabled { color: $disabled; background: $window; border-color: $border; }
QPushButton::menu-indicator { image: url("$img_down"); width: 14px; height: 14px; subcontrol-position: right center; right: 8px; }
QPushButton[hasMenu="true"] { padding-right: 26px; }
QPushButton:default, QPushButton[role="primary"], QToolButton[role="primary"] {
    background: $accent; border: 1px solid $accent; color: $on_accent; font-weight: 600;
}
QPushButton:default:hover, QPushButton[role="primary"]:hover, QToolButton[role="primary"]:hover {
    background: $accent_hover; border-color: $accent_hover;
}
QPushButton:default:disabled, QPushButton[role="primary"]:disabled, QToolButton[role="primary"]:disabled {
    background: $pressed; border-color: $pressed; color: $disabled;
}
QPushButton[role="pill"] { border-radius: 13px; padding: 3px 14px; }
QPushButton[role="pill"]:checked { background: $accent_soft; border-color: $accent; color: $accent_text; }

/* fields */
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QAbstractSpinBox {
    background: $surface; color: $text; border: 1px solid $field_border; border-radius: 6px;
    selection-background-color: $selection; selection-color: $text;
}
QLineEdit, QComboBox, QAbstractSpinBox { padding: 5px 8px; min-height: 18px; }
QPlainTextEdit, QTextEdit { padding: 4px; }
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QAbstractSpinBox:focus {
    border-color: $accent;
}
QLineEdit:disabled, QPlainTextEdit:disabled, QComboBox:disabled, QAbstractSpinBox:disabled {
    background: $window; color: $disabled; border-color: $border;
}
QLineEdit[invalid="true"], QPlainTextEdit[invalid="true"] { border-color: $error; }
QComboBox QLineEdit, QAbstractSpinBox QLineEdit { border: none; padding: 0; background: transparent; }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox::down-arrow { image: url("$img_down"); width: 14px; height: 14px; }
QComboBox QAbstractItemView { background: $surface; border: 1px solid $border; padding: 4px; outline: none; }
QAbstractSpinBox { padding-right: 22px; }
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button { border: none; width: 20px; background: transparent; }
QAbstractSpinBox::up-arrow { image: url("$img_up"); width: 11px; height: 11px; }
QAbstractSpinBox::down-arrow { image: url("$img_down"); width: 11px; height: 11px; }
QCheckBox { spacing: 7px; }
QCheckBox:disabled { color: $disabled; }
QCheckBox::indicator {
    width: 15px; height: 15px; border: 1px solid $field_border; border-radius: 4px; background: $surface;
}
QCheckBox::indicator:hover { border-color: $accent; }
QCheckBox::indicator:checked { background: $accent; border-color: $accent; image: url("$img_check"); }
QCheckBox::indicator:disabled { background: $window; border-color: $border; }
QCheckBox::indicator:checked:disabled { background: $disabled; }

/* lists, tables and areas */
QAbstractItemView { selection-background-color: $accent_soft; selection-color: $accent_text; }
QListWidget { background: $surface; border: 1px solid $border; border-radius: 8px; padding: 5px; outline: none; }
QListWidget::item { padding: 6px 7px; border-radius: 6px; }
QListWidget::item:hover:enabled { background: $hover; }
QListWidget::item:selected { background: $accent_soft; color: $accent_text; }
QTableWidget {
    background: $surface; border: 1px solid $border; border-radius: 8px; gridline-color: $border; outline: none;
}
QTableWidget QLineEdit { border-radius: 0; padding: 0 3px; }
QTableWidget::item { padding: 0 6px; }
QHeaderView, QHeaderView::section { background: $surface; }
QHeaderView::section { color: $muted; border: none; border-bottom: 1px solid $border; padding: 6px; }
QScrollArea, #cards, #rows { background: transparent; border: none; }
#card { background: $surface; border: 1px solid $border; border-radius: 10px; }
#card:hover { border-color: $field_border; }
#card[selected="true"] { border: 1px solid $accent; background: $accent_soft; }
QDockWidget::title { background: $window; padding: 8px 10px; }
QSplitter::handle { background: transparent; }
QMainWindow::separator { background: $window; width: 6px; height: 6px; }

QScrollBar { background: transparent; border: none; margin: 0; }
QScrollBar:vertical { width: 11px; }
QScrollBar:horizontal { height: 11px; }
QScrollBar::handle { background: $scroll; border-radius: 3px; margin: 1px 2px; }
QScrollBar::handle:horizontal { margin: 2px 1px; }
QScrollBar::handle:hover { background: $muted; }
QScrollBar::handle:vertical { min-height: 30px; }
QScrollBar::handle:horizontal { min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
"""
