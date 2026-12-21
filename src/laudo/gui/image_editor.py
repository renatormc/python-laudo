"""Editor of the photos of ``fotos/``: captions, names and groups."""

import re
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import cast

from PySide6.QtCore import QFile, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QKeySequence, QMouseEvent, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStatusBar,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import db, images, photos
from ..errors import LaudoError
from . import theme

LABEL_CHOICES = ["Foto", "Figura", "Imagem", "Ilustração", "Gráfico"]
_COLUMNS = 4

type _Moved = Mapping[Path, Path]  # {path before: path now}
type _Undo = Callable[[], _Moved]


def _to_trash(path: Path) -> bool:
    return bool(QFile.moveToTrash(str(path)))


def _label_combo() -> QComboBox:
    """Editable combo with common labels; the user may also type any other one."""
    combo = QComboBox()
    combo.setEditable(True)
    combo.addItems(LABEL_CHOICES)
    combo.setToolTip("Rótulo usado na numeração (ex.: Foto 3, Figura 3)")
    return combo


def _normalize_label(text: str) -> str:
    return db.normalize_label(text)


class _ImageCard(QFrame):
    clicked = Signal(object)  # Qt.KeyboardModifier

    def __init__(self, path: Path, thumb_path: Path, info: db.PicInfo, group: str = ""):
        super().__init__()
        self.path = path
        self.name = path.stem
        self.group = group
        name = self.name
        self._original = db.PicInfo(info.caption, _normalize_label(info.label))
        layout = QVBoxLayout()
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(7)
        self.setObjectName("card")

        pixmap = QPixmap(str(thumb_path))
        self._thumb_label = QLabel()
        self._thumb_label.setFixedHeight(150)
        self._thumb_label.setPixmap(pixmap.scaled(190, 150, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        self._thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._thumb_label)

        self.checkbox = QCheckBox(name.replace("&", "&&"))
        self.checkbox.setToolTip(f"{path.name}\nSelecionar para renomear ou mover (ou Ctrl+clique na foto)")
        self.checkbox.toggled.connect(lambda on: theme.set_state(self, "selected", on))
        layout.addWidget(self.checkbox)

        self.label_combo = _label_combo()
        self.label_combo.setCurrentText(info.label or db.DEFAULT_LABEL)
        layout.addWidget(self.label_combo)

        self.caption_edit = QLineEdit(info.caption)
        self.caption_edit.setPlaceholderText("Legenda...")
        self.caption_edit.setCursorPosition(0)  # show the beginning of a long caption
        layout.addWidget(self.caption_edit)

        self.setLayout(layout)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit(event.modifiers())
        super().mouseReleaseEvent(event)

    def info(self) -> db.PicInfo:
        return db.PicInfo(self.caption_edit.text(), _normalize_label(self.label_combo.currentText()))

    def is_changed(self) -> bool:
        return self.info() != self._original

    def mark_saved(self) -> None:
        self._original = self.info()

    def edit_info(self, info: db.PicInfo) -> None:
        self.caption_edit.setText(info.caption)
        self.caption_edit.setCursorPosition(0)
        self.label_combo.setCurrentText(info.label or db.DEFAULT_LABEL)

    def set_info(self, info: db.PicInfo) -> None:
        self.edit_info(info)
        self.mark_saved()


class _ImageDialog(QDialog):
    def __init__(self, cards: list[_ImageCard], index: int, parent: QWidget | None = None):
        super().__init__(parent)
        self.cards = cards
        self.index = index
        self._init_ui()
        self._load_image()

    def _init_ui(self) -> None:
        self.setWindowTitle("Visualizar imagem")
        self.setMinimumSize(700, 600)

        layout = QVBoxLayout()
        layout.setContentsMargins(12, 12, 12, 12)

        self._image_label = QLabel()
        self._image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._image_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addWidget(self._image_label, 1)

        self._name_label = QLabel()
        self._name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        theme.set_role(self._name_label, "muted")
        layout.addWidget(self._name_label)

        caption_layout = QHBoxLayout()
        self._label_combo = _label_combo()
        caption_layout.addWidget(QLabel("Rótulo:"))
        caption_layout.addWidget(self._label_combo)
        caption_label = QLabel("Legenda:")
        self._caption_edit = QLineEdit()
        self._caption_edit.setPlaceholderText("Legenda...")
        self._caption_edit.returnPressed.connect(self._go_next_or_close)
        caption_layout.addWidget(caption_label)
        caption_layout.addWidget(self._caption_edit, 1)
        layout.addLayout(caption_layout)

        nav_layout = QHBoxLayout()
        self._prev_btn = QPushButton(theme.icon("chevron-left"), "Anterior")
        self._prev_btn.setAutoDefault(False)
        self._prev_btn.clicked.connect(self._go_prev)

        self._counter_label = QLabel()
        self._counter_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        theme.set_role(self._counter_label, "muted")

        self._next_btn = QPushButton(theme.icon("chevron-right"), "Próxima")
        self._next_btn.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # icon after the text
        self._next_btn.setAutoDefault(False)
        self._next_btn.clicked.connect(self._go_next)

        nav_layout.addWidget(self._prev_btn)
        nav_layout.addStretch()
        nav_layout.addWidget(self._counter_label)
        nav_layout.addStretch()
        nav_layout.addWidget(self._next_btn)
        layout.addLayout(nav_layout)

        self.setLayout(layout)

    def _load_image(self) -> None:
        card = self.cards[self.index]
        if card.path.is_file():
            pixmap = QPixmap(str(card.path))
            screen = self.screen().availableGeometry()
            max_w = min(screen.width() - 40, 1200)
            max_h = min(screen.height() - 200, 800)
            self._image_label.setPixmap(pixmap.scaled(max_w, max_h, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        else:
            self._image_label.setText("Imagem n\u00E3o encontrada")
        self._name_label.setText(card.name)
        self._caption_edit.setText(card.caption_edit.text())
        self._label_combo.setCurrentText(card.label_combo.currentText())
        self._counter_label.setText(f"{self.index + 1} / {len(self.cards)}")
        self._prev_btn.setEnabled(self.index > 0)
        self._next_btn.setEnabled(self.index < len(self.cards) - 1)
        self._caption_edit.setFocus()

    def _apply_caption(self) -> None:
        card = self.cards[self.index]
        card.caption_edit.setText(self._caption_edit.text())
        card.label_combo.setCurrentText(self._label_combo.currentText())

    def _go_prev(self) -> None:
        if self.index > 0:
            self._apply_caption()
            self.index -= 1
            self._load_image()

    def _go_next(self) -> None:
        if self.index < len(self.cards) - 1:
            self._apply_caption()
            self.index += 1
            self._load_image()

    def _go_next_or_close(self) -> None:
        self._apply_caption()
        QApplication.clipboard().setText(self._caption_edit.text())
        if self.index < len(self.cards) - 1:
            self.index += 1
            self._load_image()
        else:
            self.accept()

    def done(self, result: int) -> None:
        self._apply_caption()
        super().done(result)


class _RenameDialog(QDialog):
    """New names for the selected photos: from a pattern, or typed one by one in the list."""

    def __init__(self, project: Path, paths: list[Path], parent: QWidget | None = None):
        super().__init__(parent)
        self._project = project
        self._paths = paths
        self.setWindowTitle("Renomear fotos")
        self.resize(640, 520)

        self.pattern_edit = QLineEdit("foto_{n}" if len(paths) > 1 else paths[0].stem)
        self.pattern_edit.setToolTip("{n} = número, {nome} = nome atual, {grupo} = grupo da foto")
        self.start_spin = QSpinBox()
        self.start_spin.setRange(0, 99999)
        self.start_spin.setValue(1)
        self.digits_spin = QSpinBox()
        self.digits_spin.setRange(1, 6)
        self.digits_spin.setValue(max(2, len(str(len(paths)))))
        self.digits_spin.setToolTip("Zeros à esquerda: com 2, sai 01, 02…")
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("trecho do nome atual (opcional)")
        self.replace_edit = QLineEdit()
        self.replace_edit.setPlaceholderText("vazio apaga o trecho")

        numbers = QHBoxLayout()
        for text, spin in (("a partir de", self.start_spin), ("dígitos", self.digits_spin)):
            numbers.addWidget(QLabel(text))
            numbers.addWidget(spin)
        numbers.addStretch(1)
        replace = QHBoxLayout()
        replace.addWidget(self.find_edit)
        replace.addWidget(QLabel("por"))
        replace.addWidget(self.replace_edit)
        form = QFormLayout()
        form.addRow("Novo nome:", self.pattern_edit)
        help_label = QLabel("Use {n} para o número, {nome} para o nome atual e {grupo} para o grupo.")
        theme.set_role(help_label, "muted")
        form.addRow("", help_label)
        form.addRow("Numerar:", numbers)
        form.addRow("Em {nome}, trocar:", replace)

        self._items = [QTableWidgetItem() for _ in paths]
        self.table = QTableWidget(len(paths), 2)
        self.table.setHorizontalHeaderLabels(["Nome atual", "Novo nome (pode editar)"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for row, path in enumerate(paths):
            current = QTableWidgetItem(path.stem)
            current.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(row, 0, current)
            self.table.setItem(row, 1, self._items[row])
        self.error_label = theme.WrapLabel()
        self.error_label.setTextFormat(Qt.TextFormat.PlainText)
        theme.set_role(self.error_label, "error")
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Renomear")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.error_label)
        note = QLabel("As legendas e as citações nos textos acompanham o novo nome.")
        theme.set_role(note, "muted")
        layout.addWidget(note)
        layout.addWidget(self.buttons)

        for edit in (self.pattern_edit, self.find_edit, self.replace_edit):
            edit.textChanged.connect(lambda _t: self._fill())
        for spin in (self.start_spin, self.digits_spin):
            spin.valueChanged.connect(lambda _v: self._fill())
        self.table.itemChanged.connect(lambda _i: self._validate())
        self._fill()
        self.pattern_edit.selectAll()

    def _new_name(self, path: Path, number: int) -> str:
        name = path.stem
        if self.find_edit.text():
            name = name.replace(self.find_edit.text(), self.replace_edit.text())
        values = {
            "{n}": str(number).zfill(self.digits_spin.value()),
            "{nome}": name,
            "{grupo}": photos.group_of(path, self._project).replace("/", "_"),
        }
        # one pass, so that a "{n}" inside a name is left alone
        return re.sub(r"\{(?:n|nome|grupo)\}", lambda m: values[m.group(0)], self.pattern_edit.text()).strip()

    def _fill(self) -> None:
        self.table.blockSignals(True)
        for row, path in enumerate(self._paths):
            self._items[row].setText(self._new_name(path, self.start_spin.value() + row))
        self.table.blockSignals(False)
        self._validate()

    def names(self) -> dict[Path, str]:
        return {path: item.text().strip() for path, item in zip(self._paths, self._items)}

    def _validate(self) -> None:
        names = self.names()
        errors = photos.rename_errors(self._project, names)
        self.table.blockSignals(True)
        for path, item in zip(self._paths, self._items):
            item.setForeground(QBrush(QColor(theme.colors().error)) if path in errors else QBrush())
            item.setToolTip(errors.get(path, ""))
        self.table.blockSignals(False)
        messages = list(dict.fromkeys(errors.values()))
        self.error_label.setText("\n".join(messages[:3]) + ("\n…" if len(messages) > 3 else ""))
        changed = any(name != path.stem for path, name in names.items())
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(changed and not errors)


class ImageEditor(QWidget):
    """Photos of the laudo: captions, names, groups, and whether they are inside the ``.lau`` file.

    Captions are written by "Salvar"; renaming and moving act on the files at once, and can be undone
    while the window is open. ``before_change`` is asked before them (False cancels): the main window
    uses it to save the open texts, which a rename may also change."""

    def __init__(self, dir_path: Path | None = None, before_change: Callable[[], bool] | None = None):
        super().__init__()
        self.dir_path = dir_path or Path.cwd()
        self.cards: list[_ImageCard] = []
        self._before_change = before_change or (lambda: True)
        self._undo: list[tuple[str, _Undo]] = []
        self._last_clicked: _ImageCard | None = None
        self._init_ui()
        self._load_images()

    def _init_ui(self) -> None:
        self.setWindowTitle("Editor de imagens")
        self.setMinimumSize(900, 600)

        layout = QVBoxLayout()
        layout.setContentsMargins(12, 12, 12, 12)

        tools = QHBoxLayout()
        self.select_all_btn = QPushButton(theme.icon("select"), " Todas")
        self.select_all_btn.setToolTip("Seleciona todas as fotos mostradas, ou desmarca")
        self.select_all_btn.clicked.connect(self._toggle_all)
        self.rename_btn = QPushButton(theme.icon("pencil"), " Renomear…")
        self.rename_btn.setToolTip("Renomeia as fotos selecionadas (F2)")
        self.rename_btn.clicked.connect(self._on_rename)
        self.move_btn = QPushButton(theme.icon("move"), " Mover para")
        self.move_btn.setToolTip("Move as fotos selecionadas para um grupo")
        self._move_menu = QMenu(self)
        self._move_menu.aboutToShow.connect(self._fill_move_menu)
        self.move_btn.setMenu(self._move_menu)
        self.group_btn = QPushButton(theme.icon("folder"), " Grupo")
        group_menu = QMenu(self)
        group_menu.addAction("Novo grupo…", self._on_new_group)
        self._rename_group_action = group_menu.addAction("Renomear grupo…", self._on_rename_group)
        self._delete_group_action = group_menu.addAction("Excluir grupo vazio", self._on_delete_group)
        self.group_btn.setMenu(group_menu)
        self.undo_btn = QPushButton(theme.icon("undo"), " Desfazer")
        for button in (self.move_btn, self.group_btn):
            button.setProperty("hasMenu", True)
        self.undo_btn.clicked.connect(self._on_undo)
        self.selection_label = QLabel()
        theme.set_role(self.selection_label, "muted")
        self.add_btn = QPushButton(theme.icon("image-plus"), " Adicionar…")
        self.add_btn.setToolTip("Copia fotos para este laudo, no grupo que está sendo mostrado")
        self.add_btn.clicked.connect(self._on_add)
        self.delete_btn = QPushButton(theme.icon("trash"), " Excluir")
        self.delete_btn.setToolTip("Manda as fotos selecionadas para a lixeira")
        self.delete_btn.clicked.connect(self._on_delete)
        for button in (
            self.add_btn, self.select_all_btn, self.rename_btn, self.move_btn, self.group_btn, self.delete_btn, self.undo_btn
        ):
            tools.addWidget(button)
        tools.addWidget(self.selection_label)
        tools.addStretch(1)
        layout.addLayout(tools)

        # Group filter buttons (filled in _build_group_bar; hidden when there are no subfolders)
        self._group_bar = QWidget()
        self._group_layout = QHBoxLayout(self._group_bar)
        self._group_layout.setContentsMargins(0, 0, 0, 4)
        self._group_buttons = QButtonGroup(self)
        self._group_buttons.setExclusive(True)
        self._group_buttons.buttonClicked.connect(lambda _btn: self._filter_cards())
        self._group_bar.hide()
        layout.addWidget(self._group_bar)

        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Filtrar por nome ou legenda")
        self.filter_edit.addAction(theme.icon("search", theme.colors().muted), QLineEdit.ActionPosition.LeadingPosition)
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.textChanged.connect(lambda _text: self._filter_cards())
        layout.addWidget(self.filter_edit)

        self._empty_label = QLabel()
        self._empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        theme.set_role(self._empty_label, "empty")
        layout.addWidget(self._empty_label)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.grid_widget = QWidget()
        self.grid_widget.setObjectName("cards")
        self.grid_layout = QGridLayout(self.grid_widget)
        self.grid_layout.setContentsMargins(0, 0, 6, 0)
        self.grid_layout.setSpacing(12)
        self.grid_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        for column in range(_COLUMNS):
            self.grid_layout.setColumnStretch(column, 1)
        scroll.setWidget(self.grid_widget)
        layout.addWidget(scroll, 1)

        btn_layout = QHBoxLayout()
        save_btn = QPushButton("Salvar legendas")
        theme.set_role(save_btn, "primary")
        save_btn.clicked.connect(self._save)
        self.place_btn = QPushButton()
        self.place_btn.setProperty("hasMenu", True)
        self.place_btn.setToolTip("Escolha onde ficam as fotos deste laudo; ao trocar, elas são movidas")
        place_menu = QMenu(self)
        place_menu.addSection("Onde ficam as fotos deste laudo")
        self._folder_action = place_menu.addAction("Na pasta fotos/, ao lado do .lau", lambda: self._on_place(False))
        self._inside_action = place_menu.addAction("Dentro do arquivo .lau", lambda: self._on_place(True))
        for place_action in (self._folder_action, self._inside_action):
            place_action.setCheckable(True)
        self.place_btn.setMenu(place_menu)
        btn_layout.addWidget(self.place_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(save_btn)
        layout.addLayout(btn_layout)
        self._status_bar = QStatusBar()
        layout.addWidget(self._status_bar)

        self.setLayout(layout)
        QShortcut(QKeySequence("F2"), self, self._on_rename)

    # ------------------------------------------------------------ photos
    def _load_images(self) -> None:
        infos = db.get_pic_infos(self.dir_path)  # one read for all images
        for img_path in images.list_images(self.dir_path):
            thumb = images.thumbnail_for(img_path, self.dir_path)
            group = photos.group_of(img_path, self.dir_path)
            card = _ImageCard(img_path, thumb, infos.get(img_path.stem, db.PicInfo()), group)
            card.clicked.connect(lambda modifiers, c=card: self._on_card_clicked(c, modifiers))
            card.checkbox.toggled.connect(lambda _on: self._update_actions())
            card.hide()
            self.cards.append(card)
        self._show_place()
        self._build_group_bar(None)
        self._filter_cards()

    def _show_place(self) -> None:
        inside = photos.photos_inside(self.dir_path)
        self.place_btn.setIcon(theme.icon("save" if inside else "folder"))
        self.place_btn.setText(" Fotos dentro do .lau" if inside else " Fotos na pasta fotos/")
        self._folder_action.setChecked(not inside)
        self._inside_action.setChecked(inside)

    def _reload(self, moved: _Moved, group: str | None) -> None:
        """Show the files as they are now, keeping the captions not saved yet and the selection.
        ``moved``: new path of the photos that changed; ``group``: the one to show."""
        pending = {moved.get(c.path, c.path): c.info() for c in self.cards if c.is_changed()}
        selected = {moved.get(c.path, c.path) for c in self.cards if c.checkbox.isChecked()}
        for card in self.cards:
            self.grid_layout.removeWidget(card)
            card.hide()
            card.deleteLater()
        self.cards = []
        self._last_clicked = None
        self._load_images()
        for card in self.cards:
            if card.path in pending:
                card.edit_info(pending[card.path])
            card.checkbox.setChecked(card.path in selected)
        self._build_group_bar(group)
        self._filter_cards()

    def _build_group_bar(self, selected: str | None) -> None:
        for btn in self._group_buttons.buttons():
            self._group_buttons.removeButton(btn)
            btn.hide()  # deleteLater() may take a while
            btn.deleteLater()
        while self._group_layout.takeAt(0) is not None:
            pass
        groups = photos.list_groups(self.dir_path)
        choices: list[tuple[str, str | None]] = [("Todos", None)]
        if any(card.group == "" for card in self.cards):
            choices.append(("(sem grupo)", ""))
        choices += [(g, g) for g in groups]
        if selected not in [group for _text, group in choices]:
            selected = None
        for text, group in choices:
            btn = QPushButton(text)
            btn.setCheckable(True)
            btn.setProperty("group", group)
            theme.set_role(btn, "pill")
            btn.setChecked(group == selected)
            self._group_buttons.addButton(btn)
            self._group_layout.addWidget(btn)
        self._group_layout.addStretch()
        self._group_bar.setVisible(bool(groups))

    def _selected_group(self) -> str | None:
        btn = self._group_buttons.checkedButton()
        return None if btn is None else cast(str | None, btn.property("group"))

    def _shown(self) -> list[_ImageCard]:
        return [c for c in self.cards if not c.isHidden()]

    def _on_card_clicked(self, card: _ImageCard, modifiers: Qt.KeyboardModifier) -> None:
        """Click opens the photo; Ctrl selects it, Shift selects from the last one clicked."""
        shown = self._shown()
        if modifiers & Qt.KeyboardModifier.ShiftModifier and self._last_clicked in shown:
            first, last = sorted((shown.index(self._last_clicked), shown.index(card)))
            for other in shown[first:last + 1]:
                other.checkbox.setChecked(True)
        elif modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier):
            card.checkbox.toggle()
        else:
            _ImageDialog(shown, shown.index(card), self).exec()
        self._last_clicked = card

    # ------------------------------------------------------------ selection
    def selected(self) -> list[_ImageCard]:
        """Selected photos among the ones shown: what is filtered out is never changed."""
        return [c for c in self._shown() if c.checkbox.isChecked()]

    def _toggle_all(self) -> None:
        shown = self._shown()
        check = not all(c.checkbox.isChecked() for c in shown)
        for card in shown:
            card.checkbox.setChecked(check)

    def _update_actions(self) -> None:
        count = len(self.selected())
        self.selection_label.setText(f"{count} selecionada(s)" if count else "Nenhuma foto selecionada")
        self.rename_btn.setEnabled(count > 0)
        self.move_btn.setEnabled(count > 0)
        self.delete_btn.setEnabled(count > 0)
        self.select_all_btn.setEnabled(bool(self._shown()))
        self._rename_group_action.setEnabled(bool(self._selected_group()))
        self._delete_group_action.setEnabled(bool(self._selected_group()))
        self.undo_btn.setEnabled(bool(self._undo))
        self.undo_btn.setToolTip(f"Desfaz: {self._undo[-1][0]}" if self._undo else "Nada para desfazer")

    # ------------------------------------------------------------ names and groups
    def _change(self, action: Callable[[], None]) -> bool:
        """Run a file operation, showing its error."""
        if not self._before_change():
            return False
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        error: Exception | None = None
        try:
            action()
        except (LaudoError, OSError) as e:
            error = e
        finally:
            QApplication.restoreOverrideCursor()
        if error is not None:
            QMessageBox.warning(self, "Editor de imagens", str(error))
            return False
        return True

    def _done(self, message: str, undo: _Undo | None, moved: _Moved, group: str | None) -> None:
        if undo is not None:
            self._undo.append((message, undo))
        self._reload(moved, group)
        self._status_bar.showMessage(message, 5000)

    # ------------------------------------------------------------ add and remove
    def _on_add(self) -> None:
        patterns = " ".join(f"*{ext} *{ext.upper()}" for ext in sorted(images.IMAGE_EXTENSIONS))
        files, _ = QFileDialog.getOpenFileNames(self, "Adicionar fotos", str(Path.home()), f"Imagens ({patterns})")
        if files:
            self.add_files([Path(f) for f in files])

    def add_files(self, files: list[Path]) -> None:
        group = self._selected_group() or ""

        def action() -> None:
            added = photos.add_photos(self.dir_path, files, group)
            self._done(f"{len(added)} foto(s) adicionada(s)", None, {}, self._selected_group())

        self._change(action)

    def _on_delete(self) -> None:
        paths = [c.path for c in self.selected()]
        names = ", ".join(p.stem for p in paths[:10]) + ("…" if len(paths) > 10 else "")
        question = f"Mandar {len(paths)} foto(s) para a lixeira?\n\n{names}\n\nAs citações nos textos não são apagadas."
        others = [] if photos.photos_inside(self.dir_path) else photos.shares_folder(self.dir_path)
        if others:
            question += f"\n\nA pasta fotos/ também é usada por {', '.join(others)}."
        if not paths or QMessageBox.question(self, "Excluir fotos", question) != QMessageBox.StandardButton.Yes:
            return

        def action() -> None:
            try:
                photos.remove_photos(self.dir_path, paths, _to_trash)
            finally:  # some may have been removed even when it fails
                self._undo.clear()  # the earlier operations may be about these photos
                self._reload({}, self._selected_group())
            self._status_bar.showMessage(f"{len(paths)} foto(s) na lixeira", 5000)

        self._change(action)

    # ------------------------------------------------------------ inside or outside the .lau file
    def _relocate(self, message: str, action: Callable[[], object]) -> bool:
        """Run an operation that changes the folder of the photos."""
        def run() -> None:
            before = images.fotos_dir(self.dir_path)
            action()
            after = images.fotos_dir(self.dir_path)
            self._undo.clear()  # it holds paths of the previous folder
            moved = {c.path: after / c.path.relative_to(before) for c in self.cards}
            self._done(message, None, moved, self._selected_group())

        return self._change(run)

    def _on_place(self, inside: bool) -> None:
        self._show_place()  # the click changed the mark, but nothing was moved yet
        if inside == photos.photos_inside(self.dir_path):
            return
        count = f"{len(self.cards)} foto(s)"
        if inside:
            size = sum(c.path.stat().st_size for c in self.cards if c.path.is_file()) / 1e6
            question = f"Mover {count} ({size:.1f} MB) da pasta fotos/ para dentro do arquivo .lau?"
            others = photos.shares_folder(self.dir_path)
            if others:
                question += (
                    f"\n\nA pasta fotos/ também é usada por {', '.join(others)}, e por isso será mantida para "
                    "eles. Este laudo passa a usar só as fotos de dentro do arquivo."
                )
        else:
            question = f"Mover {count} de dentro do arquivo .lau para a pasta fotos/, ao lado dele?"
        box = QMessageBox(
            QMessageBox.Icon.Question, "Mover fotos", question,
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel, self,
        )
        box.button(QMessageBox.StandardButton.Ok).setText("Mover")
        if box.exec() == QMessageBox.StandardButton.Ok:
            self.move_inside() if inside else self.move_outside()

    def move_inside(self) -> None:
        failed: list[Path] = []
        if self._relocate("Fotos movidas para dentro do .lau", lambda: failed.extend(photos.import_photos(self.dir_path))):
            if failed:
                QMessageBox.warning(
                    self, "Mover fotos",
                    "As fotos já estão no .lau, mas não foi possível apagar estas da pasta fotos/: "
                    f"{', '.join(p.name for p in failed[:10])}. Pode apagá-las você mesmo.",
                )

    def move_outside(self) -> None:
        old: list[Path | None] = []
        if self._relocate("Fotos movidas para a pasta fotos/", lambda: old.append(photos.export_photos(self.dir_path))):
            if old[0] is not None:
                QMessageBox.information(
                    self, "Mover fotos",
                    f"Já havia uma pasta fotos/ com outras fotos. Para não misturar, ela agora se chama {old[0].name}.",
                )

    # ------------------------------------------------------------ rename and move
    def _on_rename(self) -> None:
        cards = self.selected()
        if not cards:
            return
        dialog = _RenameDialog(self.dir_path, [c.path for c in cards], self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.rename(dialog.names())

    def _rename_files(self, names: Mapping[Path, str]) -> tuple[dict[Path, str], _Moved]:
        before = photos.rename_photos(self.dir_path, names)
        return before, {new.with_name(old + new.suffix): new for new, old in before.items()}

    def _move_files(self, groups: Mapping[Path, str]) -> tuple[dict[Path, str], _Moved]:
        before = photos.move_photos(self.dir_path, groups)
        fotos = images.fotos_dir(self.dir_path)
        return before, {fotos / old / new.name: new for new, old in before.items()}

    def rename(self, names: Mapping[Path, str]) -> None:
        def action() -> None:
            before, moved = self._rename_files(names)
            self._done(
                f"{len(before)} foto(s) renomeada(s)",
                lambda: self._rename_files(before)[1], moved, self._selected_group(),
            )

        self._change(action)

    def _fill_move_menu(self) -> None:
        self._move_menu.clear()
        self._move_menu.addAction("Novo grupo…", self._on_move_to_new_group)
        self._move_menu.addSeparator()
        for group in ["", *photos.list_groups(self.dir_path)]:
            self._move_menu.addAction(group or "(sem grupo)", lambda g=group: self.move_selected(g))

    def _on_move_to_new_group(self) -> None:
        group = self._ask_group("Mover para um novo grupo")
        if group is not None:
            self.move_selected(group)

    def move_selected(self, group: str) -> None:
        paths = [c.path for c in self.selected()]

        def action() -> None:
            before, moved = self._move_files({path: group for path in paths})
            self._done(
                f"{len(before)} foto(s) movida(s) para {group or 'fora dos grupos'}",
                lambda: self._move_files(before)[1], moved, self._selected_group(),
            )

        self._change(action)

    def _ask_group(self, title: str, current: str = "") -> str | None:
        text, ok = QInputDialog.getText(
            self, title, "Nome do grupo (use a/b para um grupo dentro de outro):", text=current
        )
        group = text.strip().strip("/")
        return group if ok and group and group != current else None

    def _on_new_group(self) -> None:
        group = self._ask_group("Novo grupo")
        if group is None:
            return

        def action() -> None:
            photos.create_group(self.dir_path, group)
            self._done(f"Grupo {group!r} criado", undo, {}, group)

        def undo() -> _Moved:
            photos.delete_group(self.dir_path, group)
            return {}

        self._change(action)

    def _rename_group(self, old: str, new: str) -> _Moved:
        photos.rename_group(self.dir_path, old, new)
        fotos = images.fotos_dir(self.dir_path)
        paths = [c.path for c in self.cards if c.path.is_relative_to(fotos / old)]
        return {path: fotos / new / path.relative_to(fotos / old) for path in paths}

    def _on_rename_group(self) -> None:
        old = self._selected_group()
        new = self._ask_group("Renomear grupo", old) if old else None
        if not old or new is None:
            return

        def action() -> None:
            moved = self._rename_group(old, new)
            self._done(
                f"Grupo {old!r} renomeado para {new!r}", lambda: self._rename_group(new, old), moved, new
            )

        self._change(action)

    def _on_delete_group(self) -> None:
        group = self._selected_group()
        if not group:
            return

        def action() -> None:
            photos.delete_group(self.dir_path, group)
            self._done(f"Grupo {group!r} excluído", undo, {}, None)

        def undo() -> _Moved:
            photos.create_group(self.dir_path, group)
            return {}

        self._change(action)

    def _on_undo(self) -> None:
        if not self._undo:
            return

        def action() -> None:
            message, undo = self._undo.pop()  # not tried again if it fails: the files are not the same
            self._done(f"Desfeito: {message}", None, undo(), self._selected_group())

        if not self._change(action):
            self._update_actions()

    def _filter_cards(self) -> None:
        text = self.filter_edit.text().lower()
        group = self._selected_group()
        matching = [
            card for card in self.cards
            if (group is None or card.group == group)
            and (not text or text in card.name.lower() or text in card.caption_edit.text().lower())
        ]
        for card in self.cards:
            self.grid_layout.removeWidget(card)
        for i, card in enumerate(matching):
            self.grid_layout.addWidget(card, i // _COLUMNS, i % _COLUMNS)
        shown = set(map(id, matching))
        for card in self.cards:
            card.setVisible(id(card) in shown)
        self._empty_label.setText("Nenhuma foto neste grupo" if self.cards else "Nenhuma foto. Clique em Adicionar…")
        self._empty_label.setVisible(not matching)
        self._update_actions()

    def modified_names(self) -> list[str]:
        return [card.name for card in self.cards if card.is_changed()]

    def save_changes(self) -> list[str]:
        changed = [card for card in self.cards if card.is_changed()]
        if changed:
            db.set_pic_infos(((card.name, card.info()) for card in changed), self.dir_path)
            for card in changed:
                card.mark_saved()
        return [card.name for card in changed]

    def reload_from_db(self, *, discard: bool = False, names: set[str] | None = None) -> None:
        infos = db.get_pic_infos(self.dir_path)
        for card in self.cards:
            if names is not None:
                if card.name in names:
                    card.set_info(infos.get(card.name, db.PicInfo()))
            elif discard or not card.is_changed():
                card.set_info(infos.get(card.name, db.PicInfo()))
        self._filter_cards()

    def _save(self) -> None:
        try:
            saved = self.save_changes()
        except (LaudoError, OSError) as e:
            QMessageBox.critical(self, "Salvar legendas", str(e))
            return
        self._status_bar.showMessage(f"{len(saved)} legenda(s) salva(s)", 3000)


def run(dir_path: Path | None = None) -> None:
    from .main_window import install_qt_translations, set_app_icon

    app = theme.create_app()
    set_app_icon(app)
    theme.apply_theme(app)
    install_qt_translations(app)
    window = ImageEditor(dir_path)
    window.show()
    sys.exit(app.exec())
