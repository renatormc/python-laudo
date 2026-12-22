"""Small helpers over the look of the operating system.

The program uses the default Qt style and palette of the system: no style, palette or style sheet of
its own. Here are only the roles of labels (``set_role``), built from the current palette, and the
SVGs of ``assets/icons``, loaded by ``icon()``: colored ones, readable on light and dark backgrounds, and
neutral ones (``currentColor``), tinted with the palette. When the system changes its colors with windows
open, the main window calls ``refresh_icons``.
"""

import os
import sys
from functools import cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QEvent, QLibraryInfo, QRectF, QSize, Qt
from PySide6.QtGui import QAction, QColor, QGuiApplication, QIcon, QPainter, QPalette, QPixmap, QResizeEvent
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel, QListWidget, QWidget

ICONS_DIR = Path(__file__).parent / "assets" / "icons"
ERROR_COLOR = "#d9443f"  # palettes have no color for errors; readable on light and dark backgrounds


def is_dark() -> bool:
    """Whether the system uses light text on a dark background."""
    return QGuiApplication.palette().color(QPalette.ColorRole.Base).lightness() < 128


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


# ---------------------------------------------------------------- labels
def set_role(label: QLabel, role: str) -> None:
    """``title``, ``muted``, ``error`` or ``empty`` (message in place of missing content)."""
    if role in ("title", "empty"):
        font = label.font()
        if font.pointSizeF() > 0:
            font.setPointSizeF(font.pointSizeF() * (1.4 if role == "title" else 1.15))
        font.setBold(role == "title")
        label.setFont(font)
    if role in ("muted", "empty"):
        label.setForegroundRole(QPalette.ColorRole.PlaceholderText)  # follows the palette by itself
    if role == "empty":
        label.setMargin(40)
    if role == "error":
        set_invalid(label, True)


def set_invalid(widget: QWidget, invalid: bool) -> None:
    """Text in the error color, or back to the one of the system."""
    palette = QPalette()  # only the roles set here override the system
    if invalid:
        for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text):
            palette.setColor(role, QColor(ERROR_COLOR))
    widget.setPalette(palette)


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
_icon_names: dict[int, str] = {}  # QIcon.cacheKey() -> argument of icon()


def icon(name: str) -> QIcon:
    palette, group, role = QGuiApplication.palette(), QPalette.ColorGroup, QPalette.ColorRole
    result = _icon(
        name,
        palette.color(group.Active, role.ButtonText).name(),
        palette.color(group.Active, role.HighlightedText).name(),
    )
    _icon_names[result.cacheKey()] = name
    return result


def refresh_icons() -> None:
    """Give the icons already in the windows the colors of the current palette."""
    widgets = QApplication.allWidgets()
    holders: list[QAbstractButton | QAction] = [w for w in widgets if isinstance(w, QAbstractButton)]
    holders += {a for w in widgets for a in w.actions()}
    for holder in holders:
        name = _icon_names.get(holder.icon().cacheKey())
        if name is not None:
            holder.setIcon(icon(name))
    for widget in widgets:
        if isinstance(widget, QListWidget):
            for item in map(widget.item, range(widget.count())):
                name = _icon_names.get(item.icon().cacheKey())
                if name is not None:
                    item.setIcon(icon(name))


@cache
def _icon(name: str, color: str, selected: str) -> QIcon:
    result = QIcon()
    svg = (ICONS_DIR / f"{name}.svg").read_text(encoding="utf-8")
    screen = QGuiApplication.primaryScreen()
    ratio = screen.devicePixelRatio() if screen is not None else 1.0
    modes = ((QIcon.Mode.Normal, color, 1.0), (QIcon.Mode.Disabled, color, 0.35), (QIcon.Mode.Selected, selected, 1.0))
    for mode, tint, opacity in modes:
        renderer = QSvgRenderer(QByteArray(svg.replace("currentColor", tint).encode()))
        for size in (16, 18, 20, 24, 32):
            pixmap = QPixmap(QSize(size, size) * ratio)
            pixmap.setDevicePixelRatio(ratio)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            painter.setOpacity(opacity)
            renderer.render(painter, QRectF(0, 0, size, size))
            painter.end()
            result.addPixmap(pixmap, mode)
    return result
