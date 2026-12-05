import sys
from pathlib import Path
from typing import cast

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QApplication,
    QButtonGroup,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from .. import db, images

LABEL_CHOICES = ["Foto", "Figura", "Imagem", "Ilustração", "Gráfico"]


def _label_combo() -> QComboBox:
    """Editable combo with common labels; the user may also type any other one."""
    combo = QComboBox()
    combo.setEditable(True)
    combo.addItems(LABEL_CHOICES)
    combo.setToolTip("Rótulo usado na numeração (ex.: Foto 3, Figura 3)")
    return combo


def _normalize_label(text: str) -> str:
    return db.normalize_label(text)


class _ImageCard(QWidget):
    clicked = Signal()

    def __init__(self, path: Path, thumb_path: Path, info: db.PicInfo, group: str = ""):
        super().__init__()
        self.path = path
        self.name = path.stem
        self.group = group
        name = self.name
        self._original = db.PicInfo(info.caption, _normalize_label(info.label))
        layout = QVBoxLayout()
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        pixmap = QPixmap(str(thumb_path))
        self._thumb_label = QLabel()
        self._thumb_label.setPixmap(pixmap.scaled(180, 180, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        self._thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._thumb_label)

        name_label = QLabel(name)
        name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name_label.setStyleSheet("font-size: 11px; color: #555;")
        layout.addWidget(name_label)

        self.label_combo = _label_combo()
        self.label_combo.setCurrentText(info.label or db.DEFAULT_LABEL)
        layout.addWidget(self.label_combo)

        self.caption_edit = QLineEdit(info.caption)
        self.caption_edit.setPlaceholderText("Legenda...")
        layout.addWidget(self.caption_edit)

        self.setLayout(layout)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event):
        self.clicked.emit()
        super().mousePressEvent(event)

    def info(self) -> db.PicInfo:
        return db.PicInfo(self.caption_edit.text(), _normalize_label(self.label_combo.currentText()))

    def is_changed(self) -> bool:
        return self.info() != self._original

    def mark_saved(self) -> None:
        self._original = self.info()

    def set_info(self, info: db.PicInfo) -> None:
        self.caption_edit.setText(info.caption)
        self.label_combo.setCurrentText(info.label or db.DEFAULT_LABEL)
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
        self.setStyleSheet("font-family: system-ui, sans-serif;")

        layout = QVBoxLayout()
        layout.setContentsMargins(12, 12, 12, 12)

        self._image_label = QLabel()
        self._image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._image_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addWidget(self._image_label, 1)

        self._name_label = QLabel()
        self._name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._name_label.setStyleSheet("font-size: 13px; color: #555; margin-top: 6px;")
        layout.addWidget(self._name_label)

        caption_layout = QHBoxLayout()
        self._label_combo = _label_combo()
        self._label_combo.setStyleSheet("padding: 6px 10px; font-size: 14px;")
        caption_layout.addWidget(QLabel("Rótulo:"))
        caption_layout.addWidget(self._label_combo)
        caption_label = QLabel("Legenda:")
        self._caption_edit = QLineEdit()
        self._caption_edit.setPlaceholderText("Legenda...")
        self._caption_edit.setStyleSheet("padding: 6px 10px; font-size: 14px;")
        self._caption_edit.returnPressed.connect(self._go_next_or_close)
        caption_layout.addWidget(caption_label)
        caption_layout.addWidget(self._caption_edit, 1)
        layout.addLayout(caption_layout)

        nav_layout = QHBoxLayout()
        self._prev_btn = QPushButton("\u25C0 Anterior")
        self._prev_btn.setStyleSheet("padding: 8px 20px; font-size: 14px;")
        self._prev_btn.setAutoDefault(False)
        self._prev_btn.clicked.connect(self._go_prev)

        self._counter_label = QLabel()
        self._counter_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._counter_label.setStyleSheet("font-size: 13px; color: #555;")

        self._next_btn = QPushButton("Pr\u00F3xima \u25B6")
        self._next_btn.setStyleSheet("padding: 8px 20px; font-size: 14px;")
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


class CaptionEditor(QWidget):
    def __init__(self, dir_path: Path | None = None):
        super().__init__()
        self.dir_path = dir_path or Path.cwd()
        self.cards: list[_ImageCard] = []
        self._init_ui()
        self._load_images()

    def _init_ui(self) -> None:
        self.setWindowTitle("Editor de legendas")
        self.setMinimumSize(900, 600)
        self.setStyleSheet("font-family: system-ui, sans-serif;")

        layout = QVBoxLayout()
        layout.setContentsMargins(12, 12, 12, 12)

        header = QLabel("Editor de legendas")
        header.setStyleSheet("font-size: 18px; font-weight: bold; margin-bottom: 8px;")
        layout.addWidget(header)

        # Group filter buttons (filled in _load_images; hidden when there are no subfolders)
        self._group_bar = QWidget()
        self._group_layout = QHBoxLayout(self._group_bar)
        self._group_layout.setContentsMargins(0, 0, 0, 4)
        self._group_buttons = QButtonGroup(self)
        self._group_buttons.setExclusive(True)
        self._group_buttons.buttonClicked.connect(lambda _btn: self._filter_cards())
        self._group_bar.hide()
        layout.addWidget(self._group_bar)

        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Filtrar imagens...")
        self.filter_edit.setStyleSheet("padding: 6px 10px; font-size: 14px; margin-bottom: 8px;")
        self.filter_edit.textChanged.connect(lambda _text: self._filter_cards())
        layout.addWidget(self.filter_edit)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.grid_widget = QWidget()
        self.grid_layout = QGridLayout(self.grid_widget)
        self.grid_layout.setSpacing(8)
        scroll.setWidget(self.grid_widget)
        layout.addWidget(scroll, 1)

        btn_layout = QHBoxLayout()
        save_btn = QPushButton("Salvar")
        save_btn.setStyleSheet(
            "padding: 8px 24px; font-size: 14px; font-weight: bold;"
        )
        save_btn.clicked.connect(self._save)
        btn_layout.addStretch()
        btn_layout.addWidget(save_btn)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)

        self.setLayout(layout)

    def _load_images(self) -> None:
        image_list = images.list_images(self.dir_path)
        if not image_list:
            msg = QLabel("No images found in fotos/")
            msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
            msg.setStyleSheet("font-size: 16px; color: #888; padding: 40px;")
            self.grid_layout.addWidget(msg, 0, 0)
            return

        infos = db.get_pic_infos(self.dir_path)  # one query for all images
        fotos = images.fotos_dir(self.dir_path)
        cols = 4
        for i, img_path in enumerate(image_list):
            thumb = images.thumbnail_for(img_path, self.dir_path)
            parent = img_path.relative_to(fotos).parent
            group = parent.as_posix() if parent != Path(".") else ""
            card = _ImageCard(img_path, thumb, infos.get(img_path.stem, db.PicInfo()), group)
            card.clicked.connect(lambda idx=len(self.cards): self._open_card(idx))
            self.cards.append(card)
            self.grid_layout.addWidget(card, i // cols, i % cols)
        self._build_group_bar()

    def _build_group_bar(self) -> None:
        groups = sorted({card.group for card in self.cards})
        if groups == [""]:
            return  # only images directly in fotos/: nothing to filter by
        choices: list[tuple[str, str | None]] = [("Todos", None)]
        choices += [(g or "(sem grupo)", g) for g in groups]
        for text, group in choices:
            btn = QPushButton(text)
            btn.setCheckable(True)
            btn.setProperty("group", group)
            btn.setStyleSheet("padding: 4px 12px;")
            if group is None:
                btn.setChecked(True)
            self._group_buttons.addButton(btn)
            self._group_layout.addWidget(btn)
        self._group_layout.addStretch()
        self._group_bar.show()

    def _selected_group(self) -> str | None:
        btn = self._group_buttons.checkedButton()
        return None if btn is None else cast(str | None, btn.property("group"))

    def _open_card(self, index: int) -> None:
        visible = [c for c in self.cards if c.isVisible()]
        if not visible:
            return
        try:
            vis_index = visible.index(self.cards[index])
        except ValueError:
            vis_index = 0
        dlg = _ImageDialog(visible, vis_index, self)
        dlg.exec()

    def _filter_cards(self) -> None:
        text = self.filter_edit.text()
        group = self._selected_group()
        for i in reversed(range(self.grid_layout.count())):
            item = self.grid_layout.itemAt(i)
            if item is not None:
                widget = item.widget()
                if widget is not None:
                    self.grid_layout.removeWidget(widget)
                    widget.hide()

        if not self.cards:
            return

        matching = [
            card for card in self.cards
            if (group is None or card.group == group)
            and (not text or text.lower() in card.name.lower() or text.lower() in card.caption_edit.text().lower())
        ]

        cols = 4
        for i, card in enumerate(matching):
            card.setVisible(True)
            self.grid_layout.addWidget(card, i // cols, i % cols)

        visible = set(map(id, matching))
        for card in self.cards:
            if id(card) not in visible:
                card.setVisible(False)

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
        saved = self.save_changes()
        self.statusBar().showMessage(f"Saved {len(saved)} image(s).", 3000)

    def statusBar(self) -> QStatusBar:
        parent = self.window()
        sb = cast(QStatusBar | None, parent.findChild(QStatusBar))
        if sb is None:
            sb = QStatusBar(parent)
            layout = parent.layout()
            if layout is not None:
                layout.addWidget(sb)
        return sb


def run(dir_path: Path | None = None) -> None:
    from .main_window import set_app_icon

    app = QApplication(sys.argv)
    set_app_icon(app)
    window = CaptionEditor(dir_path)
    window.show()
    sys.exit(app.exec())
