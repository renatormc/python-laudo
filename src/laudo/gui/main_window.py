import json
import os
import sys
import traceback
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QByteArray, QUrl, QObject, QRectF, QRunnable, QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QAction, QCloseEvent, QDesktopServices, QColor, QFont, QIcon, QKeySequence, QPainter, QPaintEvent, QPalette, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QStatusBar,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from typing import TYPE_CHECKING

from ..ai import SessionCheck
from ..config import Config, config_path, default_compile_paths, load_config
from ..errors import LaudoError
from ..reduce import DEFAULT_RESOLUTION, RESOLUTION_CHOICES
from ..globals.table_func import TABLES_FILENAME, create_tables_file, find_tables_file
from ..project_files import (
    context_folder,
    copy_model_to_project,
    list_templates,
    model_dir,
    model_files,
    project_model_files,
    read_template_name,
    save_project_as_model,
)
from .agent_api import AgentApi, JsonDict, Reply, flag
from .ai_panel import AiPanel
from .project_editor import ProjectEditor, editor_font
from .settings_dialog import SettingsDialog

if TYPE_CHECKING:
    from .caption_editor import CaptionEditor

ASSETS_DIR = Path(__file__).parent / "assets"
ICONS_DIR = ASSETS_DIR / "icons"
APP_ICON = ASSETS_DIR / "icon.png"
USER_GUIDE_URL = "https://github.com/renatormc/python-laudo/blob/main/docs/user-guide.md"

# icon name -> (color on light theme, color on dark theme)
ICON_COLORS: dict[str, tuple[str, str]] = {
    "gen": ("#1e7d32", "#66bb6a"),       # green
    "compile": ("#00838f", "#4dd0e1"),   # teal
    "captions": ("#1565c0", "#64b5f6"),  # blue
    "vars": ("#6a1b9a", "#ba68c8"),      # purple
    "context": ("#c62828", "#ef5350"),   # red
    "reduce": ("#e65100", "#ffa726"),    # orange
    "folder": ("#b8860b", "#ffca28"),    # amber
    "settings": ("#546e7a", "#b0bec5"),  # blue-grey
    "template": ("#283593", "#9fa8da"),  # indigo
    "tables": ("#ad1457", "#f48fb1"),    # pink
    "ai": ("#7b1fa2", "#ce93d8"),        # violet
}


def install_qt_translations(app: QApplication) -> None:
    """Translate Qt's own texts (context menus, dialog buttons) to the system language."""
    from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator

    translator = QTranslator(app)
    path = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if translator.load(QLocale.system(), "qtbase", "_", path):
        app.installTranslator(translator)


# Windows groups taskbar buttons by AppUserModelID; without one, a process started by
# pythonw.exe is shown as "Python" with Python's icon instead of the window icon.
WINDOWS_APP_ID = "renatormc.laudo.gui"


def _set_windows_app_id() -> None:
    if sys.platform != "win32":
        return
    import ctypes

    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(WINDOWS_APP_ID)
    except (AttributeError, OSError):
        pass  # very old Windows: keep the default grouping


def set_app_icon(app: QApplication) -> None:
    """Application icon; call before any window is shown (the Windows taskbar ID is set here too)."""
    _set_windows_app_id()
    if APP_ICON.is_file():
        app.setWindowIcon(QIcon(str(APP_ICON)))


class Spinner(QWidget):
    """Animated circular spinner used to indicate background processing."""

    def __init__(self, parent: QWidget | None = None, size: int = 22):
        super().__init__(parent)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._rotate)
        self.setFixedSize(size, size)
        self.hide()

    def start(self) -> None:
        self._angle = 0
        self.show()
        self._timer.start(16)

    def stop(self) -> None:
        self._timer.stop()
        self.hide()

    def _rotate(self) -> None:
        self._angle = (self._angle + 6) % 360
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = max(2, self.width() // 8)
        rect = QRectF(width, width, self.width() - 2 * width, self.height() - 2 * width)
        color = self.palette().highlight().color()
        track = QColor(color)
        track.setAlpha(50)
        painter.setPen(QPen(track, width))
        painter.drawEllipse(rect)
        pen = QPen(color, width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawArc(rect, -self._angle * 16, 100 * 16)


class _WorkerSignals(QObject):
    finished = Signal(str)
    failed = Signal(str, str)


class _Worker(QRunnable):
    def __init__(self, fn: Callable[[], str]):
        super().__init__()
        self.fn = fn
        self.signals = _WorkerSignals()

    def run(self) -> None:
        try:
            result = self.fn()
        except Exception as e:  # noqa: BLE001 - report every error to the user
            self.signals.failed.emit(str(e) or type(e).__name__, traceback.format_exc())
        else:
            self.signals.finished.emit(result)


class ReduceImagesDialog(QDialog):
    def __init__(self, folder: Path, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Reduzir imagens")
        self.setMinimumWidth(560)
        self._folder = folder

        form = QFormLayout()
        self.source_edit = QLineEdit(str(folder / "fotos"))
        form.addRow("Origem:", self._path_row(self.source_edit, self._pick_source))
        self.dest_edit = QLineEdit(str(folder / "fotos"))
        form.addRow("Destino:", self._path_row(self.dest_edit, self._pick_dest))
        self.max_combo = QComboBox()
        for r in RESOLUTION_CHOICES:
            self.max_combo.addItem(f"{r}px", r)
        self.max_combo.setCurrentIndex(RESOLUTION_CHOICES.index(DEFAULT_RESOLUTION))
        form.addRow("Tamanho máximo:", self.max_combo)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _path_row(self, edit: QLineEdit, pick: Callable[[], None]) -> QWidget:
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(edit, 1)
        folder_btn = QPushButton("Pasta…")
        folder_btn.clicked.connect(lambda: self._pick_dir(edit))
        h.addWidget(folder_btn)
        file_btn = QPushButton("Arquivo…")
        file_btn.clicked.connect(pick)
        h.addWidget(file_btn)
        return row

    def _pick_dir(self, edit: QLineEdit) -> None:
        path = QFileDialog.getExistingDirectory(self, "Selecionar pasta", edit.text() or str(self._folder))
        if path:
            edit.setText(path)

    def _pick_source(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Selecionar documento", str(self._folder), "Documentos (*.docx *.odt)"
        )
        if path:
            self.source_edit.setText(path)
            self.dest_edit.setText(path)

    def _pick_dest(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Salvar documento como", self.dest_edit.text(), "Documentos (*.docx *.odt)"
        )
        if path:
            self.dest_edit.setText(path)

    def _accept(self) -> None:
        if not self.source_edit.text().strip() or not self.dest_edit.text().strip():
            QMessageBox.warning(self, "Reduzir imagens", "Informe origem e destino.")
            return
        self.accept()

    @property
    def source(self) -> Path:
        return Path(self.source_edit.text().strip())

    @property
    def dest(self) -> Path:
        return Path(self.dest_edit.text().strip())

    @property
    def max_resolution(self) -> int:
        return int(self.max_combo.currentData())


def _parse_caption_entry(name: str, data: dict[object, object]) -> tuple[str, str | None, str | None]:
    cap = data.get("caption")
    lbl = data.get("label")
    if cap is not None and not isinstance(cap, str):
        raise LaudoError(f"caption inválido para '{name}'.")
    if lbl is not None and not isinstance(lbl, str):
        raise LaudoError(f"label inválido para '{name}'.")
    if cap is None and lbl is None:
        raise LaudoError(f"Informe caption e/ou label para '{name}'.")
    return name, cap, lbl


def _parse_caption_params(params: dict[str, str]) -> list[tuple[str, str | None, str | None]]:
    """Parse single (``name``/``caption``/``label``) or batch (``captions`` JSON) parameters."""
    if "captions" not in params:
        raw_name = params.get("name") or params.get("refname") or ""
        if not raw_name.strip():
            raise LaudoError("Informe name (ex.: sala) e caption, ou captions em JSON.")
        has_cap, has_lbl = "caption" in params, "label" in params
        if not has_cap and not has_lbl:
            raise LaudoError("Informe caption (e/ou label).")
        return [(raw_name, params["caption"] if has_cap else None, params["label"] if has_lbl else None)]

    try:
        batch: object = json.loads(params["captions"])
    except ValueError as e:
        raise LaudoError(f"captions deve ser JSON válido: {e}") from e

    items: list[tuple[str, str | None, str | None]] = []
    if isinstance(batch, dict):
        for k, v in batch.items():
            key = str(k)
            if v is None or isinstance(v, str):
                items.append((key, "" if v is None else v, None))
            elif isinstance(v, dict):
                items.append(_parse_caption_entry(key, v))
            else:
                raise LaudoError(f"Valor inválido para '{key}': esperado texto ou objeto.")
    elif isinstance(batch, list):
        for entry in batch:
            if not isinstance(entry, dict):
                raise LaudoError("Cada item de captions deve ser um objeto {name, caption, label?}.")
            raw_n = entry.get("name") if "name" in entry else entry.get("refname", "")
            if not isinstance(raw_n, str) or not raw_n.strip():
                raise LaudoError("Informe name em cada item de captions.")
            items.append(_parse_caption_entry(raw_n, entry))
    else:
        raise LaudoError("captions deve ser um objeto JSON {nome: legenda} ou uma lista.")

    if not items:
        raise LaudoError("captions está vazio.")
    return items


class MainWindow(QMainWindow):
    """Main window: editor of the project's .md files and context.txt, actions in the toolbar, log below."""

    def __init__(self, path: Path | None = None):
        super().__init__()
        self._pool = QThreadPool.globalInstance()
        self._busy = False
        self._workers: set[_Worker] = set()
        self._caption_editor: CaptionEditor | None = None
        self._busy_actions: list[QAction] = []
        self._folder_path = Path.cwd()
        self.agent_api = AgentApi(self)
        self._init_ui()
        self._apply_editor_font()
        self._setup_agent_api()
        self._open_path(path or Path.cwd())

    # ----------------------------------------------------------------- UI
    def _action(
        self, text: str, slot: Callable[[], None], *, icon: str | QIcon | None = None,
        shortcut: str | QKeySequence.StandardKey | None = None, tip: str | None = None, busy: bool = False,
    ) -> QAction:
        action = QAction(text, self)
        if isinstance(icon, str):
            action.setIcon(self._icon(icon))
        elif icon is not None:
            action.setIcon(icon)
        if shortcut is not None:
            action.setShortcut(QKeySequence(shortcut))
        if tip:
            action.setToolTip(tip)
            action.setStatusTip(tip.splitlines()[0])
        action.triggered.connect(slot)
        if busy:
            self._busy_actions.append(action)
        return action

    def _init_ui(self) -> None:
        self.setWindowTitle("Laudo")
        self.resize(1100, 720)

        a = self._action
        self.new_action = a("&Novo texto…", self._on_new_text, shortcut=QKeySequence.StandardKey.New,
                            icon=QIcon.fromTheme("document-new"), busy=True, tip="Cria um arquivo .md na pasta")
        self.open_folder_action = a("&Abrir pasta…", self._on_open_folder, shortcut=QKeySequence.StandardKey.Open,
                                    icon="folder", busy=True)
        self.save_action = a("&Salvar", self._on_save, shortcut=QKeySequence.StandardKey.Save,
                             icon=QIcon.fromTheme("document-save"), busy=True,
                             tip="Salva todos os arquivos alterados (Ctrl+S)")
        self.new_model_action = a("Novo a partir de &modelo…", self._on_new_from_model, busy=True,
                                  tip="Copia os arquivos de um modelo compartilhado para esta pasta e seleciona o template")
        self.save_model_action = a("Salvar como mo&delo…", self._on_save_as_model, busy=True,
                                   tip="Copia os .md e o context.txt desta pasta para um modelo compartilhado")
        quit_action = a("Sai&r", self._quit, shortcut=QKeySequence.StandardKey.Quit)

        self.gen_action = a("Gerar laudo", self._on_gen, icon="gen", shortcut="F5", busy=True,
                            tip="gen — salva e gera o docx/pdf (F5)")
        self.compile_action = a("Substituir referências", self._on_compile, icon="compile", shortcut="F6", busy=True,
                                tip="compile — numera as referências ${...} de um laudo gerado com pós-edição\n"
                                    "(cria <nome>-final.docx, ou <nome>-final.pdf com PDF marcado)")
        self.captions_action = a("Legendas", self._on_captions, icon="captions", busy=True,
                                 tip="captions — editor de legendas das fotos")
        self.context_action = a("Contexto", self._on_context, icon="context", busy=True,
                                tip="context — mostra tudo o que está disponível para o modelo")
        self.template_action = a("Editar template", self._on_edit_template, icon="template", busy=True,
                                 tip="Abre no Word/LibreOffice o template.docx usado por este laudo\n"
                                     "(o da pasta ou, se não houver, o do modelo compartilhado)")
        self.tables_action = a("Editar tabelas", self._on_edit_tables, icon="tables", busy=True,
                               tip="Abre no Word/LibreOffice o tabelas.docx deste laudo (tabelas inseridas\n"
                                   "no texto com table(título)); se não existir, cria um com os estilos do template")
        self.ai_action = a("Agente de IA", self._on_ai, icon="ai", shortcut="Ctrl+Shift+I", busy=True,
                           tip="Abre o painel do agente de IA (Claude Code, opencode ou Antigravity) e o inicia\n"
                               "nesta pasta, instruído a editar os textos e as legendas das fotos sem mexer em\n"
                               "seções, imagens, tabelas e referências")
        self.ai_check_action = a("Conferir marcações após a IA", self._on_ai_check, busy=True,
                                 tip="Compara os textos com o início da última sessão de IA e lista\n"
                                     "seções, imagens, tabelas, referências e variáveis alteradas")
        self.ai_undo_action = a("Desfazer edição da IA", self._on_ai_undo, busy=True,
                                tip="Volta os textos ao que eram no início da última sessão de IA")
        self.reduce_action = a("&Reduzir imagens…", self._on_reduce, icon="reduce", busy=True,
                               tip="reduce-images — reduz imagens de uma pasta ou dentro de um .docx/.odt")
        self.desktop_action = a("&Integrar ao sistema…", lambda: self._on_desktop(remove=False), busy=True,
                                tip="install-desktop — 'Abrir no laudo' no menu de contexto das pastas e\n"
                                    "'Laudo' no menu de aplicativos / Menu Iniciar")
        self.desktop_remove_action = a("Remover integração com o sistema…", lambda: self._on_desktop(remove=True),
                                       busy=True, tip="install-desktop --remove")
        self.settings_action = a("&Preferências…", self._on_settings, icon="settings", shortcut="Ctrl+,", busy=True)
        guide_action = a("&Guia do usuário", self._open_user_guide, shortcut="F1")

        menu_bar = self.menuBar()
        file_menu = menu_bar.addMenu("&Arquivo")
        file_menu.addActions([self.new_action, self.open_folder_action, self.save_action])
        file_menu.addSeparator()
        file_menu.addActions([self.new_model_action, self.save_model_action])
        file_menu.addSeparator()
        file_menu.addAction(quit_action)
        laudo_menu = menu_bar.addMenu("&Laudo")
        laudo_menu.addActions([self.gen_action, self.compile_action, self.captions_action, self.context_action])
        laudo_menu.addSeparator()
        laudo_menu.addActions([self.template_action, self.tables_action])
        laudo_menu.addSeparator()
        laudo_menu.addActions([self.ai_action, self.ai_check_action, self.ai_undo_action])
        tools_menu = menu_bar.addMenu("&Ferramentas")
        tools_menu.addAction(self.reduce_action)
        tools_menu.addSeparator()
        tools_menu.addActions([self.desktop_action, self.desktop_remove_action])
        settings_menu = menu_bar.addMenu("&Configurações")
        settings_menu.addAction(self.settings_action)
        help_menu = menu_bar.addMenu("A&juda")
        help_menu.addAction(guide_action)

        toolbar = QToolBar("Ações")
        toolbar.setObjectName("actions")
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        toolbar.setIconSize(QSize(18, 18))
        toolbar.addAction(self.save_action)
        toolbar.addSeparator()
        toolbar.addAction(self.gen_action)
        self.pdf_check = QCheckBox("PDF")
        self.pdf_check.setToolTip("Gerar PDF em vez de DOCX")
        self.pos_edit_check = QCheckBox("Pós-edição")
        self.pos_edit_check.setToolTip(
            "Mantém as marcações ${...} sem numerar, para editar o documento\n"
            "e depois numerá-las com \"Substituir referências\""
        )
        for check in (self.pdf_check, self.pos_edit_check):
            check.setContentsMargins(6, 0, 6, 0)
            toolbar.addWidget(check)
        toolbar.addAction(self.compile_action)
        toolbar.addSeparator()
        toolbar.addAction(self.captions_action)
        toolbar.addAction(self.context_action)
        toolbar.addSeparator()
        toolbar.addAction(self.template_action)
        toolbar.addAction(self.tables_action)
        toolbar.addSeparator()
        toolbar.addAction(self.ai_action)
        self.addToolBar(toolbar)

        self.editor = ProjectEditor()
        self.editor.dirty_changed.connect(self._update_title)
        self.editor.message.connect(self._show_message)

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        mono = QFont("monospace")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self.output.setFont(mono)
        self.output.setPlaceholderText("Resultado das ações aparece aqui.")
        # Terminal look, independent of the light/dark system theme.
        self.output.setStyleSheet(
            "QPlainTextEdit {"
            " background-color: #1e1e1e; color: #d4d4d4;"
            " selection-background-color: #264f78; selection-color: #ffffff;"
            " border: 1px solid #3c3c3c; border-radius: 4px; padding: 6px;"
            " }"
        )

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.editor)
        splitter.addWidget(self.output)
        splitter.setStretchFactor(0, 1)
        splitter.setSizes([560, 110])
        central = QWidget()
        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(8, 4, 8, 4)
        central_layout.addWidget(splitter)
        self.setCentralWidget(central)

        self.ai_panel = AiPanel()
        self.ai_panel.request_start.connect(self._start_ai)
        self.ai_panel.finished.connect(self._on_ai_finished)
        self.ai_dock = QDockWidget("Agente de IA", self)
        self.ai_dock.setObjectName("ai")
        self.ai_dock.setWidget(self.ai_panel)
        self.ai_dock.setAllowedAreas(Qt.DockWidgetArea.RightDockWidgetArea | Qt.DockWidgetArea.BottomDockWidgetArea)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.ai_dock)
        self.ai_dock.hide()

        status = QStatusBar()
        self.spinner = Spinner(self)
        status.addWidget(self.spinner)
        self.status_label = QLabel("Pronto.")
        status.addWidget(self.status_label, 1)
        self.folder_label = QLabel()
        self.folder_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        status.addPermanentWidget(self.folder_label)
        self.setStatusBar(status)

    def _icon_color(self, name: str) -> str:
        """Per-icon accent color; lighter shades on dark themes for contrast."""
        colors = ICON_COLORS.get(name)
        if colors is None:
            return self.palette().color(QPalette.ColorRole.ButtonText).name()
        dark = self.palette().color(QPalette.ColorRole.Button).lightness() < 128
        return colors[1] if dark else colors[0]

    def _icon(self, name: str) -> QIcon:
        """Load a stroke SVG from assets/icons, tinted with its accent color."""
        path = ICONS_DIR / f"{name}.svg"
        if not path.is_file():
            return QIcon()
        color = self._icon_color(name)
        data = path.read_text(encoding="utf-8").replace("currentColor", color).encode("utf-8")
        renderer = QSvgRenderer(QByteArray(data))
        icon = QIcon()
        for size in (16, 18, 24, 32, 48):
            pixmap = QPixmap(QSize(size, size) * self.devicePixelRatioF())
            pixmap.setDevicePixelRatio(self.devicePixelRatioF())
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            renderer.render(painter, QRectF(0, 0, size, size))
            painter.end()
            icon.addPixmap(pixmap)
        return icon

    def _quit(self) -> None:
        self.close()

    def _open_user_guide(self) -> None:
        QDesktopServices.openUrl(QUrl(USER_GUIDE_URL))

    # ------------------------------------------------------------ project files
    def _show_message(self, text: str) -> None:
        self.status_label.setText(text)

    def _update_title(self) -> None:
        mark = "*" if self.editor.is_dirty() else ""
        self.setWindowTitle(f"{self._folder_path.name or self._folder_path}{mark} — Laudo")
        self.folder_label.setText(str(self._folder_path))

    def _open_path(self, path: Path) -> None:
        """Open a project folder, or the folder of a file (selecting it when it is a .md)."""
        path = path.expanduser().resolve()
        select = path if path.is_file() else None
        folder = path.parent if path.is_file() else path
        self._folder_path = folder
        if folder.is_dir():
            os.chdir(folder)
        self.editor.load(context_folder(folder), select=select, project=folder)
        self._update_title()

    def _maybe_save(self) -> bool:
        """Ask about unsaved changes; False means the user cancelled."""
        modified = self.editor.modified_files()
        if not modified:
            return True
        answer = QMessageBox.question(
            self, "Alterações não salvas",
            "Salvar as alterações em:\n" + "\n".join(f"  • {name}" for name in modified),
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if answer == QMessageBox.StandardButton.Save:
            return self._save()
        return answer == QMessageBox.StandardButton.Discard

    def _save(self) -> bool:
        try:
            saved = self.editor.save_all()
        except LaudoError as e:
            QMessageBox.warning(self, "Não foi possível salvar", str(e))
            return False
        except OSError as e:
            QMessageBox.critical(self, "Erro ao salvar", str(e))
            return False
        if saved:
            self.status_label.setText("Salvo: " + ", ".join(p.name for p in saved))
        return True

    def _folder(self) -> Path | None:
        folder = self._folder_path
        if not folder.is_dir():
            QMessageBox.critical(self, "Erro", f"Pasta não encontrada:\n{folder}")
            return None
        os.chdir(folder)
        return folder

    def _on_new_text(self) -> None:
        self.editor.new_text()

    def _on_open_folder(self) -> None:
        if not self._maybe_save():
            return
        path = QFileDialog.getExistingDirectory(self, "Abrir pasta", str(self._folder_path))
        if path:
            self._open_path(Path(path))

    def _on_save(self) -> None:
        self._save()

    def _choose_template(self, title: str, label: str, editable: bool) -> str | None:
        try:
            templates = list_templates()
        except LaudoError as e:
            QMessageBox.warning(self, title, str(e))
            return None
        current = read_template_name(self._folder_path) or ""
        if editable and current and current not in templates:
            templates.insert(0, current)
        if not templates:
            QMessageBox.information(self, title, "A pasta de modelos não tem nenhum modelo (subpasta).")
            return None
        index = templates.index(current) if current in templates else 0
        name, ok = QInputDialog.getItem(self, title, label, templates, index, editable)
        name = name.strip()
        return name if ok and name else None

    def _on_new_from_model(self) -> None:
        title = "Novo a partir de modelo"
        folder = self._folder()
        if folder is None or not self._maybe_save():
            return
        name = self._choose_template(title, "Modelo (os arquivos dele, exceto .docx, são copiados para esta pasta):", False)
        if name is None:
            return
        try:
            files = model_files(name)
        except LaudoError as e:
            QMessageBox.warning(self, title, str(e))
            return
        dest = context_folder(folder)
        existing = [f.name for f in files if (dest / f.name).exists()]
        overwrite = True
        if existing:
            answer = QMessageBox.question(
                self, title,
                "Estes arquivos já existem na pasta:\n" + "\n".join(f"  • {n}" for n in existing)
                + "\n\nSubstituir pelos do modelo? (Não = manter os atuais e copiar só os que faltam)",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Cancel:
                return
            overwrite = answer == QMessageBox.StandardButton.Yes
        try:
            copied = copy_model_to_project(name, folder, overwrite=overwrite)
        except (LaudoError, OSError) as e:
            QMessageBox.critical(self, title, str(e))
            return
        self.editor.load(dest, project=folder)
        self.status_label.setText(f"Modelo '{name}' selecionado; {len(copied)} arquivo(s) copiado(s).")

    def _on_save_as_model(self) -> None:
        title = "Salvar como modelo"
        folder = self._folder()
        if folder is None or (self.editor.is_dirty() and not self._save()):
            return
        files = project_model_files(folder)
        if not files:
            QMessageBox.information(self, title, "Não há arquivos .md nem context.txt para salvar.")
            return
        name = self._choose_template(
            title, "Modelo (pasta dentro da pasta de modelos; digite um nome novo para criar):", True
        )
        if name is None:
            return
        try:
            target = model_dir(name)
        except LaudoError as e:
            QMessageBox.warning(self, title, str(e))
            return
        lines = [f"  • {f.name}" + (" (substitui)" if (target / f.name).exists() else "") for f in files]
        answer = QMessageBox.question(
            self, title, f"Copiar para {target}:\n" + "\n".join(lines),
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            save_project_as_model(folder, name)
        except (LaudoError, OSError) as e:
            QMessageBox.critical(self, title, str(e))
            return
        self.status_label.setText(f"Modelo '{name}' atualizado: {len(files)} arquivo(s) em {target}")

    # ------------------------------------------------------------ tasks
    def _set_busy(self, busy: bool, message: str) -> None:
        self._busy = busy
        for action in self._busy_actions:
            action.setEnabled(not busy)
        self.pdf_check.setEnabled(not busy)
        self.pos_edit_check.setEnabled(not busy)
        self.status_label.setText(message)
        if busy:
            self.spinner.start()
            QApplication.setOverrideCursor(Qt.CursorShape.BusyCursor)
        else:
            self.spinner.stop()
            QApplication.restoreOverrideCursor()

    def _run_task(
        self, label: str, fn: Callable[[], str], after: Callable[[], None] | None = None,
        on_finish: Callable[[bool, str], None] | None = None, quiet: bool = False,
    ) -> bool:
        """Run ``fn`` in the pool; ``after`` runs on the GUI thread once it succeeds.

        ``on_finish(ok, result_or_error)`` runs in both cases; ``quiet`` shows errors only in the
        output panel (no dialog). Returns False when another task is running."""
        if self._busy:
            return False
        self._set_busy(True, f"{label}…")
        worker = _Worker(fn)
        worker.setAutoDelete(False)
        self._workers.add(worker)
        worker.signals.finished.connect(lambda result: self._on_done(label, result))
        if after is not None:
            worker.signals.finished.connect(lambda _r: after())
        worker.signals.failed.connect(lambda msg, tb: self._on_error(label, msg, tb, dialog=not quiet))
        if on_finish is not None:
            worker.signals.finished.connect(lambda result: on_finish(True, result))
            worker.signals.failed.connect(lambda msg, _tb: on_finish(False, msg))
        worker.signals.finished.connect(lambda _r: self._workers.discard(worker))
        worker.signals.failed.connect(lambda _m, _t: self._workers.discard(worker))
        self._pool.start(worker)
        return True

    def _on_done(self, label: str, result: str) -> None:
        self._set_busy(False, f"{label}: concluído.")
        self.output.setPlainText(result)

    def _on_error(self, label: str, message: str, tb: str, dialog: bool = True) -> None:
        self._set_busy(False, f"{label}: erro.")
        self.output.setPlainText(tb)
        if not dialog:
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Critical)
        box.setWindowTitle("Erro")
        box.setText(f"{label} falhou:")
        box.setInformativeText(message)
        box.setDetailedText(tb)
        box.exec()

    def _open_generated(self, generated: list[Path]) -> None:
        """Open the generated file with the OS default app when enabled in the settings."""
        try:
            enabled = load_config().open_after_gen
        except LaudoError:
            return
        if enabled and generated and generated[0].is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(generated[0])))

    # ------------------------------------------------------------ actions
    def _on_gen(self) -> None:
        folder = self._folder()
        if folder is None or (self.editor.is_dirty() and not self._save()):
            return
        self._gen(folder, self.pdf_check.isChecked(), self.pos_edit_check.isChecked())

    def _gen(
        self, folder: Path, pdf: bool, pos_edit: bool,
        on_finish: Callable[[bool, str], None] | None = None, quiet: bool = False,
    ) -> bool:
        generated: list[Path] = []

        def task() -> str:
            from .. import convert
            from ..config import default_output

            output = default_output(folder, pdf)
            result = convert(folder, output, pos_edit=pos_edit)
            generated.append(result)
            if pos_edit:
                return f"Gerado (pós-edição, referências não numeradas): {result}"
            return f"Gerado: {result}"

        return self._run_task("Gerar laudo", task, after=lambda: self._open_generated(generated),
                              on_finish=on_finish, quiet=quiet)

    def _on_compile(self) -> None:
        folder = self._folder()
        if folder is None:
            return
        try:
            source, output = default_compile_paths(folder, self.pdf_check.isChecked())
        except LaudoError as e:
            self._on_error("Substituir referências", str(e), traceback.format_exc())
            return
        if not source.is_file():
            path, _ = QFileDialog.getOpenFileName(
                self, "Selecionar laudo gerado com pós-edição", str(folder), "Documentos (*.docx)"
            )
            if not path:
                return
            source = Path(path)
        self._compile(source, output)

    def _compile(
        self, source: Path, output: Path,
        on_finish: Callable[[bool, str], None] | None = None, quiet: bool = False,
    ) -> bool:
        generated: list[Path] = []

        def task() -> str:
            from ..core import compile_laudo

            result = compile_laudo(source, output)
            generated.append(result)
            return f"Referências substituídas: {source} → {result}"

        return self._run_task("Substituir referências", task, after=lambda: self._open_generated(generated),
                              on_finish=on_finish, quiet=quiet)

    def _apply_editor_font(self, config: Config | None = None) -> None:
        if config is None:
            try:
                config = load_config()
            except LaudoError:
                config = Config()
        self.editor.set_editor_font(editor_font(config))

    def _on_settings(self) -> None:
        try:
            config = load_config()
        except LaudoError as e:
            # A broken file must not lock the user out of fixing it here.
            QMessageBox.warning(self, "Configurações", f"{e}\n\nOs valores padrão serão usados.")
            config = Config()
        folder = self._folder_path
        dlg = SettingsDialog(config, folder if folder.is_dir() else None, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._apply_editor_font(dlg.config)
            self.status_label.setText(f"Configurações salvas em {config_path()}")
            if not self.ai_panel.is_running():
                self.ai_panel.reload_tools()

    def _on_captions(self) -> None:
        folder = self._folder()
        if folder is None:
            return
        try:
            from .caption_editor import CaptionEditor

            if self._caption_editor is not None:
                self._caption_editor.close()
            self._caption_editor = CaptionEditor(folder)
            self._caption_editor.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self._caption_editor.destroyed.connect(self._clear_caption_editor)
            self._caption_editor.show()
        except Exception as e:  # noqa: BLE001
            self._on_error("Legendas", str(e) or type(e).__name__, traceback.format_exc())

    def _clear_caption_editor(self) -> None:
        self._caption_editor = None

    def _on_context(self) -> None:
        folder = self._folder()
        if folder is None or (self.editor.is_dirty() and not self._save()):
            return

        def task() -> str:
            from ..core import _build_context, context_to_json

            return context_to_json(_build_context(folder).ctx)

        self._run_task("Contexto", task)

    def _on_edit_template(self) -> None:
        folder = self._folder()
        if folder is None:
            return
        from ..template import get_template

        try:
            path = get_template("template", folder)
        except LaudoError as e:
            QMessageBox.warning(
                self, "Editar template",
                f"{e}\n\nCrie um template.docx na pasta do laudo ou selecione um modelo compartilhado.",
            )
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            QMessageBox.critical(self, "Editar template", f"Não foi possível abrir:\n{path}")
            return
        if path.parent == folder:
            self.status_label.setText(f"Template aberto: {path}")
        else:
            self.status_label.setText(
                f"Template compartilhado aberto: {path} — as alterações valem para todos os laudos que o usam"
            )

    def _on_edit_tables(self) -> None:
        title = "Editar tabelas"
        folder = self._folder()
        if folder is None:
            return
        path = find_tables_file(folder)
        if path is None:
            path = self._create_tables_file(folder)
            if path is None:
                return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            QMessageBox.critical(self, title, f"Não foi possível abrir:\n{path}")
            return
        self.status_label.setText(f"Tabelas abertas: {path}")

    def _create_tables_file(self, folder: Path) -> Path | None:
        """Ask, then create tabelas.docx with the styles of the laudo's template."""
        from ..template import get_template

        title = "Editar tabelas"
        dest = context_folder(folder) / TABLES_FILENAME
        template: Path | None
        try:
            template = get_template("template", folder)
            source = f"com os estilos do template:\n{template}"
        except LaudoError:
            template = None
            source = "em branco (nenhum template.docx encontrado para copiar os estilos)"
        answer = QMessageBox.question(
            self, title, f"Não existe {TABLES_FILENAME} neste laudo.\n\nCriar {dest}\n{source}?"
        )
        if answer != QMessageBox.StandardButton.Yes:
            return None
        try:
            return create_tables_file(dest, template)
        except Exception as e:  # noqa: BLE001 - a broken template must not crash the window
            self._on_error(title, str(e) or type(e).__name__, traceback.format_exc())
            return None

    def _on_ai(self) -> None:
        """Show the agent panel and start the agent when none is running."""
        if self.ai_dock.isHidden() and not self.ai_dock.isFloating():
            self.ai_dock.show()
            # Room for the agent's interface (it wants about 100 columns).
            self.resizeDocks([self.ai_dock], [max(560, self.width() // 2)], Qt.Orientation.Horizontal)
        self.ai_dock.show()
        self.ai_dock.raise_()
        if self.ai_panel.is_running():
            self.ai_panel.terminal.setFocus()
        else:
            self._start_ai()

    def _start_ai(self) -> None:
        folder = self._folder()
        if folder is None or (self.editor.is_dirty() and not self._save()):
            return
        try:
            self.ai_panel.start(folder, api_url=self.agent_api.base_url)
        except LaudoError as e:
            QMessageBox.warning(self, "Agente de IA", str(e))
            return
        except Exception as e:  # noqa: BLE001 - pywinpty/ptyprocess raise plain exceptions
            QMessageBox.critical(self, "Agente de IA", f"Não foi possível iniciar o agente: {e}")
            return
        self.status_label.setText("Agente de IA iniciado. Os textos são recarregados conforme ele os altera.")

    def _on_ai_finished(self, folder: Path) -> None:
        self.status_label.setText("Sessão do agente de IA encerrada.")
        self._show_ai_check(folder, quiet_if_unchanged=True)

    def _on_ai_check(self) -> None:
        folder = self._folder()
        if folder is not None:
            self._show_ai_check(folder, quiet_if_unchanged=False)

    def _show_ai_check(self, folder: Path, quiet_if_unchanged: bool) -> None:
        from ..ai import check_session

        title = "Edição com IA"
        self.editor.reload_from_disk()
        try:
            result: SessionCheck = check_session(folder)
        except (LaudoError, OSError) as e:
            if not quiet_if_unchanged:
                QMessageBox.information(self, title, str(e))
            return
        self.output.setPlainText(result.summary())
        if result.problems:
            answer = QMessageBox.warning(
                self, title,
                "A IA alterou marcações do laudo:\n\n" + "\n".join(f"• {p}" for p in result.problems[:15])
                + ("\n…" if len(result.problems) > 15 else "")
                + "\n\nDesfazer tudo o que a IA alterou nesta sessão?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                self._undo_ai(folder)
        elif result.changed or result.changed_captions:
            parts = [p.name for p in result.changed]
            if result.changed_captions:
                parts.append(f"{len(result.changed_captions)} legenda(s)")
            self.status_label.setText("Sessão de IA: " + ", ".join(parts) + " alterado(s), marcações intactas.")
        elif not quiet_if_unchanged:
            QMessageBox.information(self, title, result.summary())

    def _on_ai_undo(self) -> None:
        folder = self._folder()
        if folder is None:
            return
        from ..ai import has_backup

        if not has_backup(folder):
            QMessageBox.information(self, "Desfazer edição da IA", "Não há edição da IA para desfazer.")
            return
        modified = self.editor.modified_files()
        if self._caption_editor is not None:
            modified += [f"legenda: {n}" for n in self._caption_editor.modified_names()]
        text = "Voltar os textos e as legendas ao que eram no início da última sessão de IA?"
        if modified:
            text += "\n\nAs alterações não salvas serão perdidas:\n" + "\n".join(f"  • {n}" for n in modified)
        if QMessageBox.question(self, "Desfazer edição da IA", text) == QMessageBox.StandardButton.Yes:
            self._undo_ai(folder)

    def _undo_ai(self, folder: Path) -> None:
        from ..ai import restore_backup

        try:
            restored = restore_backup(folder)
        except (LaudoError, OSError) as e:
            QMessageBox.critical(self, "Desfazer edição da IA", str(e))
            return
        self.editor.reload_from_disk(discard=True)
        if self._caption_editor is not None:
            self._caption_editor.reload_from_db(discard=True)
        self.status_label.setText("Edição da IA desfeita: " + (", ".join(p.name for p in restored) or "nada mudou"))

    def _on_desktop(self, remove: bool) -> None:
        from ..desktop import MENU_LABEL, install_desktop

        title = "Integração com o sistema"
        what = (
            f"• \"{MENU_LABEL}\" no menu de contexto das pastas"
            + (" (Dolphin, Nemo e Nautilus)" if sys.platform.startswith("linux") else "")
            + "\n• \"Laudo\" no menu de aplicativos" + (" / Menu Iniciar" if sys.platform == "win32" else "")
        )
        question = f"Remover do sistema:\n{what}?" if remove else f"Adicionar ao sistema:\n{what}?"
        if QMessageBox.question(self, title, question) != QMessageBox.StandardButton.Yes:
            return
        try:
            locations = install_desktop(remove=remove)
        except (LaudoError, OSError) as e:
            QMessageBox.critical(self, title, str(e))
            return
        files = "\n".join(f"  {loc}" for loc in locations)
        if remove:
            QMessageBox.information(self, title, f"Integração removida:\n{files}")
        else:
            hint = (
                "\n\nSe a opção não aparecer no gerenciador de arquivos, feche e abra ele de novo "
                "(no GNOME: nautilus -q)."
                if sys.platform.startswith("linux") else ""
            )
            QMessageBox.information(self, title, f"Integração instalada:\n{files}{hint}")
        self.status_label.setText("Integração removida." if remove else "Integração com o sistema instalada.")

    def _on_reduce(self) -> None:
        folder = self._folder()
        if folder is None:
            return
        dlg = ReduceImagesDialog(folder, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        source = dlg.source if dlg.source.is_absolute() else folder / dlg.source
        dest = dlg.dest if dlg.dest.is_absolute() else folder / dlg.dest
        max_resolution = dlg.max_resolution

        def task() -> str:
            from ..reduce import reduce_images

            reduce_images(source, dest, max_resolution=max_resolution)
            return f"Imagens reduzidas ({max_resolution}px) salvas em {dest}"

        self._run_task("Reduzir imagens", task)

    # ------------------------------------------------------------ agent API
    def _setup_agent_api(self) -> None:
        """Endpoints the AI agent calls (see ai.EDITOR_API for the description it gets)."""
        api = self.agent_api
        api.add("status", "GET", self._api_status)
        api.add("open", "POST", self._api_open)
        api.add("captions", "GET", self._api_captions)
        api.add("captions", "POST", self._api_caption)
        api.add("caption", "POST", self._api_caption)
        api.add("message", "POST", self._api_message)
        api.add("save", "POST", self._api_save)
        api.add("gen", "POST", self._api_gen)
        api.add("compile", "POST", self._api_compile)
        api.add("context", "GET", self._api_context)
        api.add("check", "GET", self._api_check)

    def _api_folder(self) -> Path:
        if not self._folder_path.is_dir():
            raise LaudoError(f"Pasta não encontrada: {self._folder_path}")
        os.chdir(self._folder_path)
        return self._folder_path

    def _api_status(self, _params: dict[str, str], reply: Reply) -> None:
        current = self.editor.current_path()
        modified_captions = self._caption_editor.modified_names() if self._caption_editor is not None else []
        reply({
            "ok": True,
            "folder": str(self._folder_path),
            "texts": [p.name for p in self.editor.text_paths()],
            "current": current.name if current is not None else None,
            "modified": self.editor.modified_files(),
            "modified_captions": modified_captions,
            "busy": self._busy,
        })

    def _api_open(self, params: dict[str, str], reply: Reply) -> None:
        if flag(params, "captions"):
            self._on_captions()
            self.status_label.setText("Agente de IA: editor de legendas aberto.")
            reply({"ok": True, "opened": "captions"})
            return
        name = params.get("file", "").strip()
        if not name:
            raise LaudoError("Informe file (ex.: intro.md) ou captions=1.")
        line_text = params.get("line", "").strip()
        try:
            line = int(line_text) if line_text else None
        except ValueError as e:
            raise LaudoError(f"line inválido: {line_text}") from e
        path = self.editor.open_text(name, line, params.get("find", ""))
        self.activateWindow()
        self.status_label.setText(f"Agente de IA: {path.name}" + (f", linha {line}" if line else ""))
        reply({"ok": True, "file": path.name})

    def _api_captions(self, params: dict[str, str], reply: Reply) -> None:
        from .. import db, images

        folder = self._api_folder()
        fotos = images.fotos_dir(folder)
        image_paths = images.list_images(folder)
        infos = db.get_pic_infos(folder)
        group_filter = params.get("group")
        items: list[JsonDict] = []
        for img in image_paths:
            rel = img.relative_to(fotos).parent
            group = "" if rel == Path(".") else rel.as_posix()
            if group_filter is not None and group != group_filter.strip():
                continue
            info = infos.get(img.stem, db.PicInfo())
            items.append({
                "name": img.stem,
                "group": group,
                "label": info.label or db.DEFAULT_LABEL,
                "caption": info.caption,
                "file": img.relative_to(folder).as_posix(),
            })
        items.sort(key=lambda p: (str(p["group"]), str(p["name"])))
        modified_captions = self._caption_editor.modified_names() if self._caption_editor is not None else []
        reply({"ok": True, "captions": items, "modified_captions": modified_captions})

    def _api_caption(self, params: dict[str, str], reply: Reply) -> None:
        from .. import db, images

        folder = self._api_folder()
        image_paths = images.list_images(folder)
        if not image_paths:
            raise LaudoError("A pasta fotos/ não existe ou não contém imagens.")
        valid_names = {img.stem for img in image_paths}
        exts = {img.suffix.lower() for img in image_paths}

        def resolve_name(raw_name: str) -> str:
            candidate = raw_name.strip()
            if not candidate:
                raise LaudoError("Informe name (nome da foto sem extensão, ex.: sala).")
            if candidate in valid_names:
                return candidate
            p = Path(candidate)
            if p.suffix.lower() in exts and p.stem in valid_names:
                return p.stem
            names = sorted(valid_names)
            shown = ", ".join(names[:15])
            more = f" (e mais {len(names) - 15})" if len(names) > 15 else ""
            raise LaudoError(f"Foto '{candidate}' não encontrada em fotos/. Disponíveis: {shown}{more}.")

        items = _parse_caption_params(params)
        working = dict(db.get_pic_infos(folder))
        ordered_names: list[str] = []
        for raw_name, cap, lbl in items:
            name = resolve_name(raw_name)
            cur = working.get(name, db.PicInfo())
            new_cap = " ".join(cap.splitlines()).strip() if cap is not None else cur.caption
            new_lbl = db.normalize_label(lbl) if lbl is not None else db.normalize_label(cur.label)
            working[name] = db.PicInfo(new_cap, new_lbl)
            if name not in ordered_names:
                ordered_names.append(name)

        updates = [(name, working[name]) for name in ordered_names]
        db.set_pic_infos(updates, folder)
        if self._caption_editor is not None:
            self._caption_editor.reload_from_db(names=set(ordered_names))

        summary_lines = [
            f"  • {name} ({info.label or db.DEFAULT_LABEL}): {info.caption or '(vazia)'}"
            for name, info in updates
        ]
        self.output.appendPlainText("[Agente de IA] Legendas atualizadas:\n" + "\n".join(summary_lines))
        self.status_label.setText("Legendas alteradas pelo agente de IA: " + ", ".join(ordered_names))
        reply({
            "ok": True,
            "updated": [
                {"name": name, "label": info.label or db.DEFAULT_LABEL, "caption": info.caption}
                for name, info in updates
            ],
        })

    def _api_message(self, params: dict[str, str], reply: Reply) -> None:
        text = params.get("text", "").strip()
        if not text:
            raise LaudoError("Informe text.")
        self.output.appendPlainText(f"[Agente de IA] {text}")
        self.status_label.setText(f"Agente de IA: {text.splitlines()[0]}")
        reply({"ok": True})

    def _api_save(self, _params: dict[str, str], reply: Reply) -> None:
        saved = self.editor.save_all()
        saved_captions = self._caption_editor.save_changes() if self._caption_editor is not None else []
        parts = [p.name for p in saved] + ([f"{len(saved_captions)} legenda(s)"] if saved_captions else [])
        if parts:
            self.status_label.setText("Salvo pelo agente de IA: " + ", ".join(parts))
        reply({"ok": True, "saved": [p.name for p in saved], "saved_captions": saved_captions})

    def _api_task_reply(self, reply: Reply) -> Callable[[bool, str], None]:
        def finish(ok: bool, text: str) -> None:
            reply({"ok": True, "result": text} if ok else {"ok": False, "error": text})
        return finish

    def _api_busy(self, reply: Reply) -> None:
        reply({"ok": False, "error": "o editor está executando outra tarefa; tente de novo em instantes"})

    def _api_gen(self, params: dict[str, str], reply: Reply) -> None:
        folder = self._api_folder()
        self.editor.save_all()
        if not self._gen(folder, flag(params, "pdf"), flag(params, "pos_edit"),
                         on_finish=self._api_task_reply(reply), quiet=True):
            self._api_busy(reply)

    def _api_compile(self, params: dict[str, str], reply: Reply) -> None:
        folder = self._api_folder()
        source, output = default_compile_paths(folder, flag(params, "pdf"))
        if not source.is_file():
            raise LaudoError(f"{source.name} não existe: gere antes com gen e pos_edit=1.")
        if not self._compile(source, output, on_finish=self._api_task_reply(reply), quiet=True):
            self._api_busy(reply)

    def _api_context(self, _params: dict[str, str], reply: Reply) -> None:
        folder = self._api_folder()
        self.editor.save_all()

        def task() -> str:
            from ..core import _build_context, context_to_json

            return context_to_json(_build_context(folder).ctx)

        def finish(ok: bool, text: str) -> None:
            if not ok:
                reply({"ok": False, "error": text})
                return
            try:
                reply({"ok": True, "context": json.loads(text)})
            except ValueError:
                reply({"ok": True, "context": text})

        if not self._run_task("Contexto", task, on_finish=finish, quiet=True):
            self._api_busy(reply)

    def _api_check(self, _params: dict[str, str], reply: Reply) -> None:
        from ..ai import check_session

        result = check_session(self._api_folder())
        reply({
            "ok": True,
            "changed": [p.name for p in result.changed],
            "changed_captions": result.changed_captions,
            "problems": result.problems,
            "summary": result.summary(),
        })

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._maybe_save():
            event.ignore()
            return
        if self.ai_panel.is_running():
            answer = QMessageBox.question(self, "Agente de IA", "O agente de IA ainda está aberto. Encerrá-lo e sair?")
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.ai_panel.terminal.stop()
        if self._caption_editor is not None:
            self._caption_editor.close()
        self.agent_api.stop()
        super().closeEvent(event)


def run_main(path: Path | None = None) -> None:
    """Open the main window on a project folder, or a file in it (default: current folder)."""
    existing = QApplication.instance()
    app = existing if isinstance(existing, QApplication) else QApplication(sys.argv)
    set_app_icon(app)
    install_qt_translations(app)
    from ..desktop import APP_ID

    app.setDesktopFileName(APP_ID)  # match the installed laudo.desktop (taskbar icon on Linux)
    window = MainWindow(path)
    window.show()
    sys.exit(app.exec())
