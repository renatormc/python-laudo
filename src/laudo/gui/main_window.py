import json
import os
import shutil
import sys
import tempfile
import traceback
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEvent, QFile, QUrl, QObject, QRectF, QRunnable, QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QAction, QCloseEvent, QDesktopServices, QColor, QIcon, QKeySequence, QPainter, QPaintEvent, QPalette, QPen, QShortcut, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDockWidget,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QStatusBar,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from typing import TYPE_CHECKING

from .. import convert, photos, scripts, updates
from ..ai import SessionCheck
from ..config import Config, config_path, default_compile_paths, default_output, load_config
from ..errors import LaudoError, TemplateNotFoundError
from ..lau_file import (
    DATA_DIR,
    DOCUMENTS,
    LAU_SUFFIX,
    TEMPLATE_DOCX,
    LauFile,
    decode,
    display_name,
    find_lau_files,
    is_folder_project,
    is_lau,
    is_visible_layout,
    project_dir,
    project_exists,
)
from ..globals.table_func import TABLES_FILENAME, create_tables_file
from ..project_files import (
    create_from_model,
    list_models,
    has_case_data,
    project_model_files,
    read_template_name,
    save_project_as_model,
    saved_model_names,
    saved_model_path,
)
from ..recent import add_recent, clear_recent, recent_files, remove_recent
from .mcp_server import JsonDict, McpServer, Reply, flag
from .ai_panel import AiPanel
from .compile_dialog import CompileDialog
from . import theme
from .project_editor import ProjectEditor, default_editor_font, editor_font
from .settings_dialog import SettingsDialog

if TYPE_CHECKING:
    from .image_editor import ImageEditor

ASSETS_DIR = Path(__file__).parent / "assets"
APP_ICON = ASSETS_DIR / "icon.png"
USER_GUIDE_URL = "https://github.com/renatormc/python-laudo/blob/main/docs/user-guide.md"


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
        color = self.palette().color(QPalette.ColorRole.Highlight)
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


class TextDialog(QDialog):
    """Long text to be read or copied (the context)."""

    def __init__(self, title: str, text: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(820, 620)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.text = QPlainTextEdit(text)
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.text.setFont(default_editor_font())
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("Procurar (Enter = próximo)")
        self.find_edit.addAction(theme.icon("search"), QLineEdit.ActionPosition.LeadingPosition)
        self.find_edit.returnPressed.connect(self._find)
        copy_btn = QPushButton("Copiar tudo")
        copy_btn.setAutoDefault(False)
        copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(text))
        close_btn = QPushButton("Fechar")
        close_btn.setAutoDefault(False)
        close_btn.clicked.connect(self.close)
        buttons = QHBoxLayout()
        buttons.addWidget(copy_btn)
        buttons.addStretch(1)
        buttons.addWidget(close_btn)
        layout = QVBoxLayout(self)
        layout.addWidget(self.find_edit)
        layout.addWidget(self.text, 1)
        layout.addLayout(buttons)

    def _find(self) -> None:
        text = self.find_edit.text()
        if text and not self.text.find(text):
            self.text.moveCursor(QTextCursor.MoveOperation.Start)  # again from the top
            self.text.find(text)


def _to_trash(path: Path) -> bool:
    return bool(QFile.moveToTrash(str(path)))


def _delete(path: Path) -> bool:
    try:
        shutil.rmtree(path) if path.is_dir() else path.unlink()
    except OSError:
        return False
    return True


class MainWindow(QMainWindow):
    """Main window: editor of the project's texts and variables (a folder; a ``.lau`` file is unpacked to be edited), actions in the toolbar.
    Results and warnings are shown in dialogs; the status bar only has what needs no attention."""

    def __init__(self, path: Path | None = None):
        super().__init__()
        self._pool = QThreadPool.globalInstance()
        self._busy = False
        self._asking = False  # a dialog opened by the agent waits for the user
        self._workers: set[_Worker] = set()
        self._image_editor: ImageEditor | None = None
        self._notice: QMessageBox | None = None
        self._busy_actions: list[QAction] = []
        self._project_path: Path | None = None  # folder of the open laudo
        self.mcp_server = McpServer(self)
        self._init_ui()
        self._apply_editor_font()
        self._setup_mcp_tools()
        self._open_path(path)

    # ----------------------------------------------------------------- UI
    def _action(
        self, text: str, slot: Callable[[], None], *, icon: str | None = None, short: str = "",
        shortcut: str | QKeySequence.StandardKey | None = None, tip: str | None = None, busy: bool = False,
    ) -> QAction:
        action = QAction(text, self)
        if icon is not None:
            action.setIcon(theme.icon(icon))
            # toolbar text; the space keeps it away from the icon
            action.setIconText(" " + (short or text.replace("&", "").rstrip("…")))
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
        self.resize(1180, 760)

        a = self._action
        self.new_action = a("&Novo texto…", self._on_new_text, shortcut=QKeySequence.StandardKey.New,
                            busy=True, tip="Cria um texto no laudo")
        self.new_lau_action = a("Novo &laudo…", self._on_new_lau, shortcut="Ctrl+Shift+N", busy=True,
                                tip="Cria a pasta de um novo laudo")
        self.open_action = a("&Abrir laudo…", self._on_open, shortcut=QKeySequence.StandardKey.Open,
                             icon="folder", short="Abrir", busy=True, tip="Abre a pasta de um laudo")
        self.open_lau_action = a("Abrir .lau para &edição…", self._on_open_lau, busy=True,
                                 tip="Descompacta um arquivo .lau numa pasta com o mesmo nome e a abre")
        self.open_folder_action = a("Mostrar no &gerenciador de arquivos", self._on_open_folder,
                                    tip="Abre no gerenciador de arquivos a pasta do laudo")
        self.save_action = a("&Salvar", self._on_save, shortcut=QKeySequence.StandardKey.Save,
                             icon="save", busy=True,
                             tip="Salva todos os arquivos alterados (Ctrl+S)")
        self.close_action = a("&Voltar à tela inicial", self._on_close_lau, shortcut="Ctrl+W",
                              tip="Sai do laudo aberto, que continua descompactado na pasta")
        self.pack_action = a("&Fechar laudo (compactar em .lau)", self._on_pack,
                             tip="Guarda a pasta do laudo num arquivo .lau com o mesmo nome e volta à tela inicial")
        self.new_model_action = a("Novo a partir de &modelo…", self._on_new_from_model, busy=True,
                                  tip="Escolhe um dos modelos e cria um laudo novo com os textos, as variáveis e o template dele")
        self.save_model_action = a("Salvar como mo&delo…", self._on_save_as_model, busy=True,
                                   tip="Guarda os textos, as variáveis, os scripts, o template e as tabelas deste laudo num modelo (.lau)")
        quit_action = a("Sai&r", self._quit, shortcut=QKeySequence.StandardKey.Quit)

        self.gen_action = a("Gerar laudo", self._on_gen, icon="gen", shortcut="F5", busy=True,
                            tip="gen — salva e gera o docx/pdf (F5)")
        self.compile_action = a("Substituir referências", self._on_compile, icon="compile", short="Referências", shortcut="F6", busy=True,
                                tip="compile — numera as referências ${...} de um laudo gerado com pós-edição\n"
                                    "(pergunta o arquivo e o destino)")
        self.captions_action = a("Imagens", self._on_captions, icon="captions", busy=True,
                                 tip="captions — legendas das fotos, renomear e organizar em grupos")
        self.context_action = a("Contexto", self._on_context, icon="context", busy=True,
                                tip="context — mostra tudo o que está disponível para o modelo")
        self.template_action = a("Editar template", self._on_edit_template, icon="template", short="Template", busy=True,
                                 tip="Abre no Word/LibreOffice o template.docx usado por este laudo\n"
                                     "(o do próprio laudo ou, se não houver, o do modelo compartilhado)")
        self.import_template_action = a("Importar template…", self._on_import_template, busy=True,
                                        tip="Copia um .docx do computador para dentro deste laudo, como o template dele")
        self.tables_action = a("Editar tabelas", self._on_edit_tables, icon="tables", short="Tabelas", busy=True,
                               tip="Abre no Word/LibreOffice o tabelas.docx deste laudo (tabelas inseridas\n"
                                   "no texto com table(título)); se não existir, cria um com os estilos do template")
        self.new_script_action = a("&Novo script…", self._on_new_script, busy=True,
                                   tip="Cria um script em Python, executado só quando você clicar nele")
        self.run_script_action = a("Executar o script &aberto", self._on_run_current_script, shortcut="Shift+F5", busy=True,
                                   tip="Salva e executa o script aberto no editor")
        self.addActions([self.new_script_action, self.run_script_action])  # the menu is rebuilt; the shortcut stays
        self.scripts_menu = QMenu("Script&s", self)
        self.scripts_menu.setToolTipsVisible(True)
        self.scripts_menu.aboutToShow.connect(self._fill_scripts_menu)
        scripts_action = self.scripts_menu.menuAction()
        scripts_action.setIcon(theme.icon("script"))
        scripts_action.setIconText(" Scripts")
        scripts_action.setToolTip("Scripts em Python deste laudo: clique em um para executá-lo")
        self._busy_actions.append(scripts_action)
        self.ai_action = a("Agente de IA", self._on_ai, icon="ai", shortcut="Ctrl+Shift+I", busy=True,
                           tip="Abre o painel do agente de IA (Claude Code, opencode ou Antigravity) e o inicia\n"
                               "neste laudo, instruído a editar os textos, as legendas e os scripts sem mexer em\n"
                               "seções, imagens, tabelas e referências")
        self.ai_check_action = a("Conferir marcações após a IA", self._on_ai_check, busy=True,
                                 tip="Compara os textos com o início da última sessão de IA e lista\n"
                                     "seções, imagens, tabelas, referências e variáveis alteradas")
        self.ai_undo_action = a("Desfazer edição da IA", self._on_ai_undo, busy=True,
                                tip="Volta os textos, as legendas e os scripts ao que eram no início da última sessão de IA")
        self.settings_action = a("&Preferências…", self._on_settings, icon="settings", shortcut="Ctrl+,", busy=True)
        guide_action = a("&Guia do usuário", self._open_user_guide, shortcut="F1")
        self.update_action = a("&Verificar atualizações…", self._on_check_updates,
                               tip="Consulta no GitHub se há uma versão nova do laudo")

        menu_bar = self.menuBar()
        file_menu = menu_bar.addMenu("&Arquivo")
        file_menu.addActions([self.new_lau_action, self.new_model_action, self.open_action, self.open_lau_action])
        self.recent_menu = file_menu.addMenu("Abrir &recentes")
        self.recent_menu.setToolTipsVisible(True)
        self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
        self._busy_actions.append(self.recent_menu.menuAction())
        file_menu.addAction(self.open_folder_action)
        file_menu.addSeparator()
        file_menu.addActions([self.new_action, self.save_action])
        file_menu.addSeparator()
        file_menu.addActions([self.pack_action, self.close_action])
        file_menu.addSeparator()
        file_menu.addAction(self.save_model_action)
        file_menu.addSeparator()
        file_menu.addAction(quit_action)
        laudo_menu = menu_bar.addMenu("&Laudo")
        laudo_menu.addActions([self.gen_action, self.compile_action, self.captions_action, self.context_action])
        laudo_menu.addSeparator()
        laudo_menu.addActions([self.template_action, self.import_template_action, self.tables_action])
        laudo_menu.addSeparator()
        laudo_menu.addMenu(self.scripts_menu)
        laudo_menu.addSeparator()
        laudo_menu.addActions([self.ai_action, self.ai_check_action, self.ai_undo_action])
        settings_menu = menu_bar.addMenu("&Configurações")
        settings_menu.addAction(self.settings_action)
        help_menu = menu_bar.addMenu("A&juda")
        help_menu.addActions([guide_action, self.update_action])

        toolbar = QToolBar("Ações")
        toolbar.setObjectName("actions")
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        toolbar.setIconSize(QSize(20, 20))
        toolbar.addAction(self.open_action)
        toolbar.addAction(self.save_action)
        toolbar.addSeparator()
        toolbar.addAction(self.gen_action)
        self.pdf_check = QCheckBox("PDF")
        self.pdf_check.setToolTip("Gerar PDF em vez de DOCX")
        self.pos_edit_check = QCheckBox("Pós-edição")
        self.pos_edit_check.setToolTip(
            "Mantém as marcações ${...} sem numerar, para editar o documento\n"
            "e depois numerá-las com \"Referências\""
        )
        for check in (self.pdf_check, self.pos_edit_check):
            toolbar.addWidget(check)
        toolbar.addAction(self.compile_action)
        toolbar.addSeparator()
        toolbar.addAction(self.captions_action)
        toolbar.addAction(self.context_action)
        toolbar.addSeparator()
        toolbar.addAction(self.template_action)
        toolbar.addAction(self.tables_action)
        toolbar.addAction(self.scripts_menu.menuAction())
        scripts_button = toolbar.widgetForAction(self.scripts_menu.menuAction())
        if isinstance(scripts_button, QToolButton):
            scripts_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        toolbar.addSeparator()
        toolbar.addAction(self.ai_action)
        self.addToolBar(toolbar)

        self.editor = ProjectEditor()
        self.editor.dirty_changed.connect(self._update_title)
        self.editor.message.connect(self._show_message)
        self.editor.run_requested.connect(self._on_run_script)

        self.editor.notice.connect(lambda text: self._notify("Laudo", text))

        self.pages = QStackedWidget()
        self.pages.addWidget(self._welcome_page())
        self.pages.addWidget(self.editor)
        central = QWidget()
        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(12, 12, 12, 10)
        central_layout.addWidget(self.pages)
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

    def _welcome_page(self) -> QWidget:
        """Shown while no laudo is open."""
        title = QLabel("Nenhum laudo aberto")
        theme.set_role(title, "title")
        hint = QLabel("Abra a pasta de um laudo, descompacte um .lau para editá-lo ou crie um laudo novo.")
        theme.set_role(hint, "muted")
        open_btn = QPushButton("Abrir laudo…")
        open_btn.clicked.connect(self.open_action.trigger)
        open_lau_btn = QPushButton("Abrir .lau para edição…")
        open_lau_btn.clicked.connect(self.open_lau_action.trigger)
        new_btn = QPushButton("Novo laudo…")
        new_btn.clicked.connect(self.new_lau_action.trigger)
        new_model_btn = QPushButton("Novo a partir de modelo…")
        new_model_btn.clicked.connect(self.new_model_action.trigger)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(open_btn)
        buttons.addWidget(open_lau_btn)
        buttons.addWidget(new_btn)
        buttons.addWidget(new_model_btn)
        buttons.addStretch(1)
        self.recent_title = QLabel("Abertos recentemente")
        self.recent_list = QListWidget()
        self.recent_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.recent_list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.recent_list.setSpacing(4)
        self.recent_list.setAlternatingRowColors(True)
        # Not itemActivated: it takes one or two clicks depending on the system.
        self.recent_list.itemClicked.connect(self._on_recent_item)
        for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            enter = QShortcut(QKeySequence(key), self.recent_list, context=Qt.ShortcutContext.WidgetShortcut)
            enter.activated.connect(lambda: self._on_recent_item(self.recent_list.currentItem()))
        self.recent_box = QWidget()
        self.recent_box.setMaximumWidth(720)
        recent_column = QVBoxLayout(self.recent_box)
        recent_column.setContentsMargins(0, 0, 0, 0)
        recent_column.addWidget(self.recent_title)
        recent_column.addWidget(self.recent_list, 1)
        recent_row = QHBoxLayout()
        recent_row.addStretch(1)
        recent_row.addWidget(self.recent_box, 20)
        recent_row.addStretch(1)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(12)
        layout.addStretch(1)
        layout.addWidget(title, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(hint, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addLayout(buttons)
        layout.addLayout(recent_row, 20)
        layout.addStretch(1)
        return page

    def _fill_recent_list(self) -> None:
        """Recent files of the welcome page."""
        self.recent_list.clear()
        for path in recent_files():
            name = f"{path.stem} (compactado)" if path.suffix.lower() == LAU_SUFFIX else path.name
            item = QListWidgetItem(f"{name}\n{path.parent}", self.recent_list)
            item.setToolTip(str(path))
            item.setData(Qt.ItemDataRole.UserRole, str(path))
        count = self.recent_list.count()
        self.recent_box.setVisible(count > 0)
        rows = sum(self.recent_list.sizeHintForRow(row) + 2 * self.recent_list.spacing() for row in range(count))
        height = rows + 2 * self.recent_list.frameWidth() + 2
        self.recent_list.setMaximumHeight(height)
        # The box too, or the layout leaves the spare height between the title and a short list.
        spacing = self.recent_box.layout().spacing()
        self.recent_box.setMaximumHeight(self.recent_title.sizeHint().height() + spacing + height)

    def _on_recent_item(self, item: QListWidgetItem | None) -> None:
        if item is not None:
            path = Path(item.data(Qt.ItemDataRole.UserRole))
            QTimer.singleShot(0, self, lambda: self._open_recent(path))  # it may rebuild the list

    def _quit(self) -> None:
        self.close()

    def _open_user_guide(self) -> None:
        QDesktopServices.openUrl(QUrl(USER_GUIDE_URL))

    # ------------------------------------------------------------ updates
    def _on_check_updates(self) -> None:
        # Not _run_task: it must not block the window nor appear as a running task.
        self.update_action.setEnabled(False)
        worker = _Worker(lambda: updates.check() or "")
        worker.setAutoDelete(False)
        self._workers.add(worker)

        def done(message: str) -> None:
            self._workers.discard(worker)
            self.update_action.setEnabled(True)
            self._notify("Atualizações", message)

        def finished(version: str) -> None:
            current = updates.current_version()
            if version:
                done(f"Há uma versão nova do laudo: {version} (você usa a {current}).\n\n"
                     f"Para atualizar, feche o laudo e execute no terminal:\n\n{updates.install_command(version)}")
            else:
                done(f"Você já usa a versão mais recente do laudo ({current}).")

        worker.signals.finished.connect(finished)
        worker.signals.failed.connect(lambda message, _tb: done(message))
        self._pool.start(worker)

    # ------------------------------------------------------------ project files
    def _show_message(self, text: str) -> None:
        self.status_label.setText(text)

    def _notify(self, title: str, text: str) -> None:
        """Show a message without blocking the caller (the AI agent, a disk change). While it is open,
        others are added to it instead of piling up dialogs."""
        if self._notice is not None and self._notice.isVisible():
            self._notice.setText(f"{self._notice.text()}\n\n{text}")
            return
        self._notice = self._message_box(title, text)
        self._notice.open()

    def _message_box(self, title: str, text: str) -> QMessageBox:
        box = QMessageBox(QMessageBox.Icon.Information, title, text, QMessageBox.StandardButton.Ok, self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return box

    def _update_title(self) -> None:
        path = self._project_path
        self.close_action.setEnabled(path is not None and not self._busy)
        self.pack_action.setEnabled(path is not None and not self._busy)
        if path is None:
            self.setWindowTitle("Laudo")
            self.folder_label.setText("Nenhum laudo aberto")
            return
        mark = "*" if self.editor.is_dirty() else ""
        self.setWindowTitle(f"{path.name}{mark} — Laudo")
        self.folder_label.setText(str(path))

    def _dialog_dir(self) -> str:
        return str(project_dir(self._project_path) if self._project_path is not None else Path.cwd())

    def _laudos_dir(self) -> str:
        """Where the open laudo is, to look for others."""
        return str(self._project_path.parent if self._project_path is not None else Path.cwd())

    def _open_path(self, path: Path | None) -> None:
        """Open the folder of a laudo, or unpack a ``.lau`` file, or the one of a folder (None: the current
        folder). In a folder without a laudo, offers to create one in a subfolder."""
        found: Path | None = None
        select: str | None = None
        try:
            if path is not None:
                path = path.expanduser().resolve()
                if not path.exists():
                    raise LaudoError(f"Pasta ou arquivo não encontrado: {path}")
                if path.is_file() and not is_lau(path):
                    path, select = path.parent, path.name  # e.g. a .md of an older project
                if path.name == DATA_DIR and is_folder_project(path.parent):
                    path = path.parent
            found = self._find_project(path or Path.cwd(), explicit=path is not None)
        except (LaudoError, OSError) as e:
            QMessageBox.critical(self, "Erro ao abrir", str(e))
        if found is not None:
            self._load(found, select)
        elif self._project_path is None:
            self._close_project()

    def _find_project(self, path: Path, explicit: bool) -> Path | None:
        """The folder to open for ``path``; None if the user gives up."""
        if is_lau(path):
            return self._unpack(path)
        if is_folder_project(path):
            return path
        if is_visible_layout(path):
            return self._hide_files(path)
        found = find_lau_files(path)
        if found:
            name = found[0].name
            if len(found) > 1:
                name, ok = QInputDialog.getItem(self, "Abrir laudo", f"Laudos em {path}:", [p.name for p in found], 0, False)
                if not ok:
                    return None
            return self._unpack(path / name)
        signs = ("context.txt", "context", "context.zip", DATA_DIR, *DOCUMENTS)  # some .md or .json do not make a laudo
        if LauFile(path).has_old_project() and any((path / name).exists() for name in signs):
            answer = QMessageBox.question(
                self, "Abrir laudo",
                f"A pasta {path} tem um laudo feito em uma versão anterior.\n\nConvertê-lo? Ele continua na mesma "
                "pasta, e o que mudar de formato é guardado também no original, em .laudo/interno/antigo/.",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return None
            convert.upgrade_folder(path)
            return path
        if not explicit and _is_default_folder(path):
            return None
        return self._create_inside(path)

    def _create_inside(self, parent: Path) -> Path | None:
        """Offer to create a laudo in a subfolder of ``parent``, blank or from a model; None if the user gives up."""
        title = "Novo laudo"
        box = QMessageBox(
            QMessageBox.Icon.Question, title,
            f"Não há nenhum laudo em {parent}.\n\nCriar um laudo novo dentro dela, em uma subpasta?",
            QMessageBox.StandardButton.Cancel, self,
        )
        blank = box.addButton("Em branco", QMessageBox.ButtonRole.AcceptRole)
        from_model = box.addButton("A partir de modelo…", QMessageBox.ButtonRole.AcceptRole)
        box.button(QMessageBox.StandardButton.Cancel).setText("Cancelar")
        box.setDefaultButton(blank)
        box.exec()
        model: str | None = None
        if box.clickedButton() is from_model:
            model = self._choose_template(title, "Modelo:", False)
            if model is None:
                return None
        elif box.clickedButton() is not blank:
            return None
        name = "laudo"
        while True:
            name, ok = QInputDialog.getText(self, title, f"Nome da pasta do laudo, em {parent}:", text=name)
            name = name.strip()
            if not ok:
                return None
            if not name or name.startswith(".") or name.endswith(".") or any(c in name for c in '/\\:*?"<>|'):
                QMessageBox.warning(self, title, f"Nome inválido: {name!r}.")
                continue
            try:
                if model is None:
                    LauFile.create_folder(parent / name)
                else:
                    create_from_model(model, parent / name)
                return parent / name
            except (LaudoError, OSError) as e:
                QMessageBox.warning(self, title, str(e))

    def _hide_files(self, folder: Path) -> Path:
        """Convert a laudo of when its files were visible in the folder. They are only moved, so it does not ask."""
        convert.hide_files(folder)
        text = (
            f"Os arquivos do laudo (textos, variáveis, template e tabelas) foram para a subpasta oculta {DATA_DIR}, em:\n{folder}\n\n"
            "As fotos e os documentos gerados continuam onde estavam. Para editar os textos, o template e as tabelas, use esta janela."
        )
        if LauFile(folder).read_scripts():
            text += (
                "\n\nO preprocess.py agora é um script como os outros: não roda mais ao gerar o laudo, só quando você o executa "
                f"no menu Scripts. Se ele lê ou grava esses arquivos, acrescente {DATA_DIR}/ aos caminhos (ex.: {DATA_DIR}/variaveis.json)."
            )
        self._notify("Laudo", text)
        return folder

    def _load(self, project: Path, select: str | None = None) -> None:
        try:
            self.editor.load(project, select=select)
        except (LaudoError, OSError) as e:
            self._close_project()
            QMessageBox.critical(self, "Erro ao abrir", str(e))
            return
        self._project_path = project
        add_recent(project)
        os.chdir(project_dir(project))
        self.editor.setEnabled(True)
        self.pages.setCurrentIndex(1)
        self._update_title()

    def _close_project(self) -> None:
        self._project_path = None
        self.editor.close_project()
        self.editor.setEnabled(False)
        self._fill_recent_list()
        self.pages.setCurrentIndex(0)
        self.status_label.setText("Use Arquivo → Abrir laudo… ou Novo laudo…")
        self._update_title()

    def _on_close_lau(self) -> None:
        """Back to the welcome page."""
        if self._project_path is None or self._busy or not self._maybe_save() or not self._maybe_save_captions():
            return
        if self.ai_panel.is_running():
            answer = QMessageBox.question(
                self, "Agente de IA", "O agente de IA ainda está aberto. Encerrá-lo e fechar o laudo?"
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            self.ai_panel.stop()  # takes in its last changes and checks them
        if self._image_editor is not None:
            self._image_editor.close()
        self.ai_dock.hide()
        self._close_project()

    def _maybe_save_captions(self) -> bool:
        """Ask about unsaved captions of the image editor; False means the user cancelled."""
        if self._image_editor is None or not self._image_editor.modified_names():
            return True
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self, "Alterações não salvas", "Há legendas não salvas no editor de imagens. Salvá-las?",
            buttons.Save | buttons.Discard | buttons.Cancel, buttons.Save,
        )
        if answer == buttons.Save:
            try:
                self._image_editor.save_changes()
            except (LaudoError, OSError) as e:
                QMessageBox.critical(self, "Erro ao salvar", str(e))
                return False
            return True
        return answer == buttons.Discard

    def _maybe_save(self) -> bool:
        """Ask about unsaved changes; False means the user cancelled."""
        modified = self.editor.modified_files()
        if not modified:
            return True
        answer = QMessageBox.question(
            self, "Alterações não salvas",
            "Salvar as alterações em:\n" + "\n".join(f"  • {display_name(name)}" for name in modified),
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
            self.status_label.setText("Salvo: " + ", ".join(map(display_name, saved)))
        return True

    def _project(self) -> Path | None:
        """The open ``.lau`` file; tells the user when there is none."""
        try:
            return self._api_project()
        except LaudoError as e:
            QMessageBox.information(self, "Laudo", str(e))
            return None

    def _on_new_text(self) -> None:
        self.editor.new_text()

    def _on_open(self) -> None:
        if not self._maybe_save():
            return
        path = QFileDialog.getExistingDirectory(self, "Abrir laudo: escolha a pasta dele", self._laudos_dir())
        if path:
            self._open_path(Path(path))

    def _on_open_lau(self) -> None:
        if not self._maybe_save():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Abrir .lau para edição", self._laudos_dir(), f"Laudos (*{LAU_SUFFIX})"
        )
        if path:
            self._open_path(Path(path))

    def _fill_recent_menu(self) -> None:
        """Rebuilt every time it opens: other laudo windows also change the list."""
        menu = self.recent_menu
        menu.clear()
        paths = [p for p in recent_files() if p != self._project_path]
        for path in paths:
            action = menu.addAction(f"{path.name}  —  {path.parent}".replace("&", "&&"))
            action.setToolTip(str(path))
            action.triggered.connect(lambda _checked=False, p=path: self._open_recent(p))
        if paths:
            menu.addSeparator()
            menu.addAction("Limpar lista").triggered.connect(self._clear_recent)
        else:
            menu.addAction("Nenhum laudo recente").setEnabled(False)

    def _clear_recent(self) -> None:
        clear_recent()
        self._fill_recent_list()

    def _open_recent(self, path: Path) -> None:
        if not project_exists(path) and not is_visible_layout(path):
            answer = QMessageBox.question(
                self, "Abrir recentes", f"O laudo não foi encontrado:\n{path}\n\nTirá-lo da lista de recentes?"
            )
            if answer == QMessageBox.StandardButton.Yes:
                remove_recent(path)
                self._fill_recent_list()
            return
        if self._maybe_save():
            self._open_path(path)

    def _on_new_lau(self) -> None:
        if not self._maybe_save():
            return
        self._create_laudo("Novo laudo", LauFile.create_folder)

    def _create_laudo(self, title: str, create: Callable[[Path], object]) -> None:
        """Ask for the folder of a new laudo, ``create`` it and open it."""
        # Never overwrites: a folder with a laudo is refused by create, so the dialog must not offer it.
        chosen, _ = QFileDialog.getSaveFileName(
            self, f"{title}: nome da pasta", str(Path(self._laudos_dir()) / "laudo"), "Pastas (*)",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not chosen:
            return
        path = Path(chosen)
        if path.suffix.lower() == LAU_SUFFIX:
            path = path.with_suffix("")
        try:
            create(path)
        except (LaudoError, OSError) as e:
            QMessageBox.critical(self, title, str(e))
            return
        self._load(path)

    # ------------------------------------------------------------ .lau file (stored) <-> folder (being edited)
    def _unpack(self, lau: Path) -> Path | None:
        """Unpack a ``.lau`` file, which goes to the trash, and return its folder; None if the user gives up."""
        title = "Abrir para edição"
        dest = convert.other_format(lau)
        if not lau.is_file():
            raise LaudoError(f"Arquivo não encontrado: {lau}")
        answer = QMessageBox.question(
            self, title,
            f"Para ser editado, o {lau.name} precisa ser descompactado na pasta:\n{dest}\n\nO arquivo .lau vai para a "
            "lixeira; para criá-lo de novo, use Arquivo → Fechar laudo. Descompactar?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return None
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            photos_outside = not photos.photos_inside(lau)
            left = convert.unpack(lau, dest)
            scripts.after_unpack(dest)
        finally:
            QApplication.restoreOverrideCursor()
        if self._discard_original(lau, title):
            remove_recent(lau)
        self._tell_left_out(lau, dest, left, photos_outside, title)
        return dest

    def _on_pack(self) -> None:
        """Store the open laudo as a ``.lau`` file and go back to the welcome page."""
        project = self._project()
        if project is None or self._busy:
            return
        title = "Fechar laudo"
        if self.ai_panel.is_running():
            QMessageBox.information(self, title, "Encerre o agente de IA antes de fechar o laudo.")
            return
        if not self._maybe_save() or not self._maybe_save_captions():
            return
        dest = convert.other_format(project)
        error = ""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            convert.pack(project, dest)
            scripts.freeze_approval(project)
        except (LaudoError, OSError) as e:
            error = str(e)
        finally:
            QApplication.restoreOverrideCursor()
        if error:
            QMessageBox.critical(self, title, error)
            return
        if self._image_editor is not None:
            self._image_editor.close()
        self.ai_dock.hide()
        self._close_project()
        os.chdir(dest.parent)  # Windows does not remove the current folder
        add_recent(dest)
        if self._discard_original(project, title):
            remove_recent(project)
        self._fill_recent_list()
        self.status_label.setText(f"Laudo compactado em {dest}")

    def _discard_original(self, original: Path, title: str) -> bool:
        if _to_trash(original):
            return True
        answer = QMessageBox.question(
            self, title,
            f"O laudo foi convertido, mas não foi possível mover o original para a lixeira:\n{original}\n\n"
            "Apagá-lo definitivamente? Se responder Não, as duas versões ficam, e será preciso tirar uma "
            "delas de lá para compactar ou descompactar o laudo de novo.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return False
        if _delete(original):
            return True
        QMessageBox.warning(self, title, f"Não foi possível apagar:\n{original}")
        return False

    def _tell_left_out(self, lau: Path, folder: Path, documents: list[str], photos_outside: bool, title: str) -> None:
        """What a ``.lau`` of an earlier version used from the folder where it was."""
        fotos = lau.parent / "fotos"
        if photos_outside and fotos.is_dir():
            self._notify(title, (
                f"As fotos foram copiadas para dentro da pasta do laudo. A pasta {fotos} continua lá; "
                "se nenhum outro laudo a usa, você pode apagá-la."
            ))
        if documents:
            self._notify(title, (
                f"Estes documentos continuam em {lau.parent}:\n"
                + "\n".join(f"  • {n}" for n in documents[:10]) + ("\n  …" if len(documents) > 10 else "")
                + f"\n\nSe o template usa algum deles com subdoc, copie-o para {folder}."
            ))

    def _on_open_folder(self) -> None:
        project = self._project()
        if project is None:
            return
        folder = project_dir(project)
        if not folder.is_dir() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
            QMessageBox.critical(self, "Mostrar no gerenciador de arquivos", f"Não foi possível abrir:\n{folder}")

    def _on_save(self) -> None:
        self._save()

    def _choose_template(self, title: str, label: str, editable: bool) -> str | None:
        try:
            templates = saved_model_names() if editable else list_models()
        except LaudoError as e:
            QMessageBox.warning(self, title, str(e))
            return None
        current = read_template_name(self._project_path) or "" if self._project_path is not None else ""
        if not templates and not editable:  # when editable, the name of the first model can be typed
            QMessageBox.information(
                self, title,
                "A pasta de modelos ainda não tem nenhum modelo (subpasta ou arquivo .lau). Para criar um a partir de "
                "um laudo, use Arquivo → Salvar como modelo….",
            )
            return None
        index = templates.index(current) if current in templates else 0
        name, ok = QInputDialog.getItem(self, title, label, templates, index, editable)
        name = name.strip()
        return name if ok and name else None

    def _on_new_from_model(self) -> None:
        title = "Novo a partir de modelo"
        if not self._maybe_save():
            return
        name = self._choose_template(title, "Modelo:", False)
        if name is not None:
            self._create_laudo(title, lambda path: create_from_model(name, path))

    def _on_save_as_model(self) -> None:
        title = "Salvar como modelo"
        project = self._project()
        if project is None or (self.editor.is_dirty() and not self._save()):
            return
        try:
            files = list(project_model_files(project))
            case_data = has_case_data(project)
            name = self._choose_template(title, "Nome do modelo (escolha um para substituí-lo ou digite um nome novo):", True)
            if name is None:
                return
            target = saved_model_path(name)
        except (LaudoError, OSError) as e:
            QMessageBox.critical(self, title, str(e))
            return
        replace = target.exists()
        text = f"Salvar o modelo em {target}?\n\n" + "\n".join(f"  • {display_name(f)}" for f in files)
        if DOCUMENTS[0] not in files:
            text += "\n\nEste laudo não tem template: o modelo ficará sem ele."
        if replace:
            text += "\n\nJá existe um modelo com esse nome. Ele será substituído por inteiro, e o atual irá para a lixeira."
        box = QMessageBox(QMessageBox.Icon.Question, title, text, QMessageBox.StandardButton.Cancel, self)
        save_btn = box.addButton("Substituir" if replace else "Salvar", QMessageBox.ButtonRole.AcceptRole)
        box.button(QMessageBox.StandardButton.Cancel).setText("Cancelar")
        box.setDefaultButton(save_btn)
        include: QCheckBox | None = None
        if case_data:
            include = QCheckBox("Incluir também as fotos, as legendas e os dados (.json) deste laudo", box)
            box.setCheckBox(include)
        box.exec()
        if box.clickedButton() is not save_btn:
            return
        try:
            save_project_as_model(project, name, case_data=include is not None and include.isChecked(), discard=_to_trash)
        except (LaudoError, OSError) as e:
            QMessageBox.critical(self, title, str(e))
            return
        QMessageBox.information(self, title, f"Modelo salvo em {target}")

    # ------------------------------------------------------------ tasks
    def _set_busy(self, busy: bool, message: str) -> None:
        self._busy = busy
        for action in self._busy_actions:
            action.setEnabled(not busy)
        self.close_action.setEnabled(not busy and self._project_path is not None)
        self.pack_action.setEnabled(not busy and self._project_path is not None)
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
        self, label: str, fn: Callable[[], str], after: Callable[[str], None] | None = None,
        on_finish: Callable[[bool, str], None] | None = None, quiet: bool = False,
    ) -> bool:
        """Run ``fn`` in the pool; ``after(result)`` runs on the GUI thread once it succeeds.

        ``on_finish(ok, result_or_error)`` runs in both cases; ``quiet`` (the caller gets the
        error) does not show it in a dialog. Returns False when another task is running."""
        if self._busy:
            return False
        self._set_busy(True, f"{label}…")
        worker = _Worker(fn)
        worker.setAutoDelete(False)
        self._workers.add(worker)
        worker.signals.finished.connect(lambda _r: self._set_busy(False, f"{label}: concluído."))
        if after is not None:
            worker.signals.finished.connect(after)
        worker.signals.failed.connect(lambda msg, tb: self._on_error(label, msg, tb, dialog=not quiet))
        if on_finish is not None:
            worker.signals.finished.connect(lambda result: on_finish(True, result))
            worker.signals.failed.connect(lambda msg, _tb: on_finish(False, msg))
        worker.signals.finished.connect(lambda _r: self._workers.discard(worker))
        worker.signals.failed.connect(lambda _m, _t: self._workers.discard(worker))
        self._pool.start(worker)
        return True

    def _on_error(self, label: str, message: str, tb: str, dialog: bool = True) -> None:
        self._set_busy(False, f"{label}: erro.")
        if not dialog:
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Critical)
        box.setWindowTitle("Erro")
        box.setText(f"{label} falhou:")
        box.setInformativeText(message)
        box.setDetailedText(tb)
        box.exec()

    def _show_generated(self, title: str, message: str, path: Path, quiet: bool) -> None:
        """Tell where the generated file is, with buttons to open it or its folder."""
        if quiet:
            return

        def open_url(target: Path) -> None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

        box = self._message_box(title, message)
        open_btn = box.addButton("Abrir", QMessageBox.ButtonRole.ActionRole)
        open_btn.clicked.connect(lambda: open_url(path))
        folder_btn = box.addButton("Abrir pasta", QMessageBox.ButtonRole.ActionRole)
        folder_btn.clicked.connect(lambda: open_url(path.parent))
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.open()

    # ------------------------------------------------------------ actions
    def _on_gen(self) -> None:
        project = self._project()
        if project is None or (self.editor.is_dirty() and not self._save()):
            return
        self._gen(project, self.pdf_check.isChecked(), self.pos_edit_check.isChecked())

    def _approve_scripts(self, project: Path, name: str) -> bool:
        """Show the code of the scripts before the first one runs in each laudo; while the AI agent is running,
        which may change them, whenever they changed."""
        title = "Executar script"
        try:
            if not scripts.needs_approval(project):
                return True
            by_content = self.ai_panel.is_running()
            digest = scripts.content_digest(project)  # of what is shown: it may change while the dialog is open
            box = QMessageBox(
                QMessageBox.Icon.Warning, title,
                f"Executar o script {name}?\n\n"
                "Um script pode fazer qualquer coisa que você possa fazer neste computador. Se não foi você que escreveu "
                "os deste laudo, confira-os em Mostrar detalhes e só continue se confiar em quem os fez.\n\n"
                + ("Com o agente de IA aberto, esta pergunta é feita sempre que os scripts mudarem." if by_content
                   else "Esta pergunta é feita uma vez para cada laudo e vale para todos os scripts dele."),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, self,
            )
            box.button(QMessageBox.StandardButton.Yes).setText("Executar")
            box.setDefaultButton(QMessageBox.StandardButton.Cancel)
            box.setDetailedText(scripts.source_text(project, name))
            if box.exec() != QMessageBox.StandardButton.Yes:
                return False
            if by_content and digest is not None:
                scripts.approve_content(digest)
            else:
                scripts.approve(project)
            return True
        except (LaudoError, OSError) as e:
            QMessageBox.critical(self, title, str(e))
            return False

    def _gen(
        self, project: Path, pdf: bool, pos_edit: bool,
        on_finish: Callable[[bool, str], None] | None = None, quiet: bool = False,
    ) -> bool:
        generated: list[Path] = []

        def task() -> str:
            from ..core import gen_laudo

            output = default_output(project, pdf)
            result = gen_laudo(project, output, pos_edit=pos_edit)
            generated.append(result)
            if pos_edit:
                return f"Laudo gerado para pós-edição (referências não numeradas):\n{result}"
            return f"Laudo gerado:\n{result}"

        return self._run_task("Gerar laudo", task, after=lambda text: self._show_generated("Gerar laudo", text, generated[0], quiet),
                              on_finish=on_finish, quiet=quiet)

    def _fill_scripts_menu(self) -> None:
        """A click on a script runs it."""
        menu = self.scripts_menu
        menu.clear()
        names = self.editor.script_names()
        for name in names:
            action = menu.addAction(theme.icon("gen"), name.removesuffix(".py").replace("&", "&&"))
            action.setToolTip(f"Executar {name}")
            action.triggered.connect(lambda _checked=False, n=name: self._on_run_script(n))
        if not names:
            menu.addAction("Nenhum script neste laudo").setEnabled(False)
        menu.addSeparator()
        menu.addActions([self.run_script_action, self.new_script_action])

    def _on_new_script(self) -> None:
        if self._project() is not None:
            self.editor.new_script()

    def _on_run_current_script(self) -> None:
        name = self.editor.current_text()
        if name in self.editor.script_names():
            self._on_run_script(name)
        elif self._project() is not None:
            QMessageBox.information(self, "Executar script", "Abra um script na lista à esquerda ou escolha um no menu Scripts.")

    def _on_run_script(self, name: str) -> None:
        project = self._project()
        if project is None or self._busy or (self.editor.is_dirty() and not self._save()):
            return
        if self._approve_scripts(project, name):
            self._run_script(project, name, after=lambda text: TextDialog(name, text, self).show() if text else None)

    def _run_script(
        self, project: Path, name: str, after: Callable[[str], None] | None = None,
        on_finish: Callable[[bool, str], None] | None = None, quiet: bool = False,
    ) -> bool:
        return self._run_task(f"Executar {name}", lambda: scripts.run_script(project, name),
                              after=after, on_finish=on_finish, quiet=quiet)

    def _on_compile(self) -> None:
        project = self._project()
        if project is None:
            return
        try:
            source = default_output(project, pdf=False)
        except LaudoError as e:
            self._on_error("Substituir referências", str(e), traceback.format_exc())
            return
        dialog = CompileDialog(source, project_dir(project), self.pdf_check.isChecked(), self)
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.source is None or dialog.output is None:
            return
        self._compile(dialog.source, dialog.output)

    def _compile(
        self, source: Path, output: Path,
        on_finish: Callable[[bool, str], None] | None = None, quiet: bool = False,
    ) -> bool:
        generated: list[Path] = []

        def task() -> str:
            from ..core import compile_laudo

            result = compile_laudo(source, output)
            generated.append(result)
            return f"Referências numeradas em:\n{result}"

        return self._run_task(
            "Substituir referências", task,
            after=lambda text: self._show_generated("Substituir referências", text, generated[0], quiet),
            on_finish=on_finish, quiet=quiet,
        )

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
        dlg = SettingsDialog(config, self._project_path, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._apply_editor_font(dlg.config)
            self.status_label.setText(f"Configurações salvas em {config_path()}")
            if not self.ai_panel.is_running():
                self.ai_panel.reload_tools()

    def _on_captions(self) -> None:
        project = self._project()
        if project is None:
            return
        try:
            from .image_editor import ImageEditor

            if self._image_editor is not None:
                self._image_editor.close()
            self._image_editor = ImageEditor(project, before_change=self._before_image_change)
            self._image_editor.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self._image_editor.destroyed.connect(self._clear_image_editor)
            self._image_editor.show()
        except Exception as e:  # noqa: BLE001
            self._on_error("Imagens", str(e) or type(e).__name__, traceback.format_exc())

    def _before_image_change(self) -> bool:
        """Renaming photos also changes the texts: they must be saved, and nothing may be reading them."""
        title = "Editor de imagens"
        if self._busy:
            QMessageBox.information(self._image_editor or self, title, "Aguarde a tarefa em andamento terminar.")
            return False
        if not self.editor.is_dirty():
            return True
        answer = QMessageBox.question(
            self._image_editor or self, title,
            "Há textos ou variáveis não salvos, e as citações das fotos nos textos podem mudar.\n\n"
            "Salvar e continuar?",
        )
        return answer == QMessageBox.StandardButton.Yes and self._save()

    def _clear_image_editor(self) -> None:
        self._image_editor = None

    def _on_context(self) -> None:
        project = self._project()
        if project is None or (self.editor.is_dirty() and not self._save()):
            return

        def task() -> str:
            from ..core import _build_context, context_to_json

            return context_to_json(_build_context(project).ctx)

        self._run_task("Contexto", task, after=lambda text: TextDialog("Contexto", text, self).show())

    def _on_edit_template(self) -> None:
        project = self._project()
        if project is None:
            return
        from ..template import get_template

        store = LauFile(project)
        try:
            store.editable_document(TEMPLATE_DOCX)  # packs a loose one
            try:
                path = get_template("template", project)
            except TemplateNotFoundError:
                if not self._add_missing_template(project):
                    return
                store.editable_document(TEMPLATE_DOCX)
                path = get_template("template", project)
        except (LaudoError, OSError) as e:
            QMessageBox.warning(self, "Editar template", str(e))
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            QMessageBox.critical(self, "Editar template", f"Não foi possível abrir:\n{path}")
            return
        self.editor.reload_from_disk()  # start watching the copy open in Word
        if path.parent == LauFile(project).documents_dir:
            self.status_label.setText(f"Template aberto. Ao salvá-lo, as alterações vão para o {project.name}.")
        elif path.parent == LauFile(project).data_dir:
            self.status_label.setText(f"Template aberto: {path}")
        else:
            self.status_label.setText(
                f"Template compartilhado aberto: {path} — as alterações valem para todos os laudos que o usam"
            )

    def _add_missing_template(self, project: Path) -> bool:
        """The laudo has no template: offer to import one or create a blank one. False if none was added."""
        from ..template import blank_template

        model = read_template_name(project)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Editar template")
        box.setText("Este laudo ainda não tem um template.")
        box.setInformativeText(
            (f"O template do modelo compartilhado \"{model}\" também não foi encontrado.\n\n" if model else "")
            + "Importe um documento do Word (.docx) já pronto ou crie um novo em branco."
        )
        import_btn = box.addButton("Importar…", QMessageBox.ButtonRole.AcceptRole)
        blank_btn = box.addButton("Criar em branco", QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(import_btn)
        box.exec()
        if box.clickedButton() is import_btn:
            return self._import_template(project)
        if box.clickedButton() is blank_btn:
            LauFile(project).update({TEMPLATE_DOCX: blank_template()})
            return True
        return False

    def _on_import_template(self) -> None:
        project = self._project()
        if project is not None:
            self._import_template(project)

    def _import_template(self, project: Path) -> bool:
        """Ask for a ``.docx`` and make it the template; False if cancelled or refused."""
        title = "Importar template"
        path, _ = QFileDialog.getOpenFileName(self, title, self._dialog_dir(), "Documentos do Word (*.docx)")
        if not path:
            return False
        source = Path(path)
        store = LauFile(project)
        try:
            if store.document_path(TEMPLATE_DOCX) is not None:
                answer = QMessageBox.question(
                    self, title, f"Este laudo já tem um template. Substituí-lo por {source.name}?"
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return False
            store.import_document(TEMPLATE_DOCX, source)
        except (LaudoError, OSError) as e:
            QMessageBox.critical(self, title, str(e))
            return False
        self.editor.reload_from_disk()
        self.status_label.setText(f"Template importado para o {project.name}: {source.name}")
        return True

    def _on_edit_tables(self) -> None:
        title = "Editar tabelas"
        project = self._project()
        if project is None:
            return
        try:
            path = LauFile(project).editable_document(TABLES_FILENAME)
        except (LaudoError, OSError) as e:
            QMessageBox.critical(self, title, str(e))
            return
        if path is None:
            path = self._create_tables_file(project)
            if path is None:
                return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            QMessageBox.critical(self, title, f"Não foi possível abrir:\n{path}")
            return
        self.editor.reload_from_disk()  # start watching the copy open in Word
        if path.parent == LauFile(project).data_dir:
            self.status_label.setText(f"Tabelas abertas: {path}")
        else:
            self.status_label.setText(f"Tabelas abertas. Ao salvá-las, as alterações vão para o {project.name}.")

    def _create_tables_file(self, project: Path) -> Path | None:
        """Ask, then create tabelas.docx with the styles of the laudo's template."""
        from ..template import get_template

        title = "Editar tabelas"
        template: Path | None
        try:
            template = get_template("template", project)
            source = "com os estilos do template"
        except LaudoError:
            template = None
            source = "em branco (nenhum template.docx encontrado para copiar os estilos)"
        answer = QMessageBox.question(
            self, title, f"Não existe {TABLES_FILENAME} neste laudo.\n\nCriar {source}?"
        )
        if answer != QMessageBox.StandardButton.Yes:
            return None
        try:
            with tempfile.TemporaryDirectory(prefix="laudo_") as tmp:
                created = create_tables_file(Path(tmp) / TABLES_FILENAME, template)
                store = LauFile(project)
                store.update({TABLES_FILENAME: created.read_bytes()})
            return store.editable_document(TABLES_FILENAME)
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
        project = self._project()
        if project is None or (self.editor.is_dirty() and not self._save()):
            return
        try:
            scripts.freeze_approval(project)  # what the agent writes has to be approved
            self.ai_panel.start(project, mcp_url=self.mcp_server.url)
        except LaudoError as e:
            QMessageBox.warning(self, "Agente de IA", str(e))
            return
        except Exception as e:  # noqa: BLE001 - pywinpty/ptyprocess raise plain exceptions
            QMessageBox.critical(self, "Agente de IA", f"Não foi possível iniciar o agente: {e}")
            return
        self.editor.reload_from_disk()  # start watching the agent's working copy
        self.status_label.setText("Agente de IA iniciado. Os textos são recarregados conforme ele os altera.")

    def _end_ai_session(self, project: Path) -> None:
        from ..ai import end_session

        try:
            end_session(project)
        except (LaudoError, OSError) as e:
            QMessageBox.warning(self, "Agente de IA", str(e))

    def _on_ai_finished(self, project: Path) -> None:
        self.status_label.setText("Sessão do agente de IA encerrada.")
        self._end_ai_session(project)
        self._show_ai_check(project, quiet_if_unchanged=True)

    def _on_ai_check(self) -> None:
        project = self._project()
        if project is not None:
            self._show_ai_check(project, quiet_if_unchanged=False)

    def _show_ai_check(self, project: Path, quiet_if_unchanged: bool) -> None:
        from ..ai import check_session

        title = "Edição com IA"
        try:
            result: SessionCheck = check_session(project)
            self.editor.reload_from_disk()
        except (LaudoError, OSError) as e:
            if not quiet_if_unchanged:
                QMessageBox.information(self, title, str(e))
            return
        if result.problems:
            answer = QMessageBox.warning(
                self, title,
                "A IA alterou marcações do laudo:\n\n" + "\n".join(f"• {p}" for p in result.problems[:15])
                + ("\n…" if len(result.problems) > 15 else "")
                + "\n\nDesfazer tudo o que a IA alterou nesta sessão?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                self._undo_ai(project)
        elif result.any_change:
            self._notify(title, result.summary())
        elif not quiet_if_unchanged:
            QMessageBox.information(self, title, result.summary())

    def _on_ai_undo(self) -> None:
        project = self._project()
        if project is None:
            return
        from ..ai import has_backup

        if not has_backup(project):
            QMessageBox.information(self, "Desfazer edição da IA", "Não há edição da IA para desfazer.")
            return
        modified = [display_name(n) for n in self.editor.modified_files()]
        if self._image_editor is not None:
            modified += [f"legenda: {n}" for n in self._image_editor.modified_names()]
        text = "Voltar os textos, as legendas e os scripts ao que eram no início da última sessão de IA?"
        if modified:
            text += "\n\nAs alterações não salvas serão perdidas:\n" + "\n".join(f"  • {n}" for n in modified)
        if QMessageBox.question(self, "Desfazer edição da IA", text) == QMessageBox.StandardButton.Yes:
            self._undo_ai(project)

    def _undo_ai(self, project: Path) -> None:
        from ..ai import restore_backup

        try:
            restored = restore_backup(project)
        except (LaudoError, OSError) as e:
            QMessageBox.critical(self, "Desfazer edição da IA", str(e))
            return
        self.editor.reload_from_disk(discard=True)
        if self._image_editor is not None:
            self._image_editor.reload_from_db(discard=True)
        self.status_label.setText("Edição da IA desfeita: " + (", ".join(map(display_name, restored)) or "nada mudou"))

    # ------------------------------------------------------------ agent API
    def _setup_mcp_tools(self) -> None:
        """Tools of the MCP server that the AI agent calls (gui/mcp_server.py)."""
        api = self.mcp_server
        text: JsonDict = {"type": "string"}
        boolean: JsonDict = {"type": "boolean"}
        script_name: JsonDict = {"type": "string", "description": "nome do script, ex.: importar_planilha.py"}
        api.add("status", "Pasta do laudo, textos e scripts, texto aberto no editor, itens com alterações não salvas do "
                "perito (modified, modified_captions) e se o editor está ocupado.", self._api_status)
        api.add("open", "Mostra um texto ao perito no editor, rolando até a linha ou selecionando um trecho; ou abre o "
                "editor de imagens (legendas) com captions=true. Use depois de alterar um texto, para mostrar onde mudou.",
                self._api_open, {
                    "file": {"type": "string", "description": "texto, ex.: intro.md"},
                    "line": {"type": "integer", "description": "linha (a partir de 1)"},
                    "find": {"type": "string", "description": "trecho a selecionar"},
                    "captions": {"type": "boolean", "description": "abrir o editor de imagens em vez de um texto"},
                })
        api.add("list_captions", "Lista as fotos de fotos/ com grupo, rótulo, legenda atual e arquivo da imagem.",
                self._api_captions, {"group": {"type": "string", "description": "só as fotos deste grupo (subpasta)"}})
        api.add("set_captions", "Altera a legenda (e, se pedido, o rótulo) de uma foto (name, caption, label) ou de "
                "várias (captions). Escreva só o texto descritivo, sem prefixo como 'Foto 1 - '.",
                self._api_caption, {
                    "name": {"type": "string", "description": "nome da foto, ex.: sala"},
                    "caption": {"type": "string", "description": "nova legenda (vazio apaga)"},
                    "label": {"type": "string", "description": "rótulo, ex.: Foto, Figura, Imagem"},
                    "captions": {
                        "type": "object",
                        "description": "várias fotos: {nome: legenda} ou {nome: {caption, label}}",
                        "additionalProperties": {"anyOf": [
                            {"type": "string"},
                            {"type": "object", "properties": {"caption": text, "label": text}},
                        ]},
                    },
                })
        api.add("list_scripts", "Lê os scripts em Python do laudo (nome e código) e diz se o perito já autorizou a "
                "execução do código atual (approved).", self._api_scripts)
        api.add("write_script", "Cria ou substitui um script em Python do laudo (o arquivo inteiro).", self._api_script,
                {"name": script_name, "content": {"type": "string", "description": "o código inteiro"}},
                ["name", "content"])
        api.add("delete_script", "Manda um script para a lixeira.", self._api_script_delete, {"name": script_name}, ["name"])
        api.add("run_script", "Executa um script (a janela pede a autorização do perito quando o código mudou); devolve o "
                "que ele imprimiu ou o erro.", self._api_run, {"name": script_name}, ["name"])
        api.add("message", "Mostra um aviso ao perito num diálogo da janela; use só para o que ele precisa saber.",
                self._api_message, {"text": text}, ["text"])
        api.add("save", "Salva as alterações não salvas do perito (textos, scripts e legendas).", self._api_save)
        api.add("generate", "Gera o laudo (docx, ou PDF com pdf=true); devolve o arquivo gerado ou o erro.", self._api_gen, {
            "pdf": boolean,
            "pos_edit": {"type": "boolean", "description": "mantém as referências ${...} sem numerar, para compile depois"},
        })
        api.add("compile", "Numera as referências de um laudo gerado com pos_edit=true.", self._api_compile, {"pdf": boolean})
        api.add("context", "Tudo o que o modelo do laudo recebe (variáveis, textos, fotos), em JSON.", self._api_context)
        api.add("check", "Confere as marcações do laudo (seções, imagens, tabelas, referências, variáveis) desde o início "
                "da sessão e lista o que mudou.", self._api_check)

    def _api_project(self) -> Path:
        project = self._project_path
        if project is None:
            raise LaudoError("Nenhum laudo aberto. Use Arquivo → Abrir laudo… ou Novo laudo….")
        if not project_exists(project):
            raise LaudoError(f"Laudo não encontrado: {project}")
        os.chdir(project_dir(project))
        return project

    def _api_status(self, _params: dict[str, str], reply: Reply) -> None:
        current = self.editor.current_text()
        modified_captions = self._image_editor.modified_names() if self._image_editor is not None else []
        reply({
            "ok": True,
            "folder": str(project_dir(self._project_path)) if self._project_path is not None else None,
            "laudo": self._project_path.name if self._project_path is not None else None,
            "texts": self.editor.text_names(),
            "scripts": self.editor.script_names(),
            "current": current,
            "modified": self.editor.modified_files(),
            "modified_captions": modified_captions,
            "busy": self._busy,
        })

    def _api_open(self, params: dict[str, str], reply: Reply) -> None:
        if flag(params, "captions"):
            self._on_captions()
            self.status_label.setText("Agente de IA: editor de imagens aberto.")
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
        opened = self.editor.open_text(name, line, params.get("find", ""))
        self.activateWindow()
        self.status_label.setText(f"Agente de IA: {opened}" + (f", linha {line}" if line else ""))
        reply({"ok": True, "file": opened})

    def _api_captions(self, params: dict[str, str], reply: Reply) -> None:
        from .. import captions

        project = self._api_project()
        folder = project_dir(project)
        items: list[JsonDict] = [
            {
                "name": p.name,
                "group": p.group,
                "label": p.label,
                "caption": p.caption,
                # photos inside the .lau file are in a temporary folder
                "file": (p.path.relative_to(folder) if p.path.is_relative_to(folder) else p.path).as_posix(),
            }
            for p in captions.list_photos(project, params.get("group"))
        ]
        modified_captions = self._image_editor.modified_names() if self._image_editor is not None else []
        reply({"ok": True, "captions": items, "modified_captions": modified_captions})

    def _api_caption(self, params: dict[str, str], reply: Reply) -> None:
        from .. import captions

        project = self._api_project()
        items = _parse_caption_params(params)
        updated = captions.set_captions(
            project, [(name, captions.CaptionUpdate(cap, lbl)) for name, cap, lbl in items]
        )
        ordered_names = [p.name for p in updated]
        if self._image_editor is not None:
            self._image_editor.reload_from_db(names=set(ordered_names))

        self.status_label.setText("Legendas alteradas pelo agente de IA: " + ", ".join(ordered_names))
        reply({
            "ok": True,
            "updated": [{"name": p.name, "label": p.label, "caption": p.caption} for p in updated],
        })

    def _api_scripts(self, _params: dict[str, str], reply: Reply) -> None:
        project = self._api_project()
        items: list[JsonDict] = [
            {"name": name, "content": decode(data, errors="replace")} for name, data in LauFile(project).read_scripts().items()
        ]
        reply({"ok": True, "approved": not scripts.needs_approval(project), "scripts": items})

    @staticmethod
    def _script_param(params: dict[str, str]) -> str:
        name = params.get("name", "").strip()
        if not name:
            raise LaudoError("Informe name (ex.: importar_planilha.py).")
        return name

    def _api_script(self, params: dict[str, str], reply: Reply) -> None:
        project = self._api_project()
        name = self._script_param(params)
        if "content" not in params:
            raise LaudoError("Informe content (o código inteiro do script).")
        content = params["content"].replace("\r\n", "\n")
        scripts.freeze_approval(project)
        self.editor.write_script(name, content if content.endswith("\n") or not content else content + "\n")
        self.status_label.setText(f"Script gravado pelo agente de IA: {name}")
        reply({"ok": True, "name": name, "approved": not scripts.needs_approval(project)})

    def _api_script_delete(self, params: dict[str, str], reply: Reply) -> None:
        project = self._api_project()
        name = self._script_param(params)
        scripts.freeze_approval(project)
        self.editor.remove_script(name)
        self.status_label.setText(f"Script excluído pelo agente de IA: {name}")
        reply({"ok": True, "name": name})

    def _api_run(self, params: dict[str, str], reply: Reply) -> None:
        project = self._api_project()
        name = self._script_param(params)
        if self._busy or self._asking:
            self._api_busy(reply)
            return
        self.editor.save_all()
        available = list(LauFile(project).read_scripts())
        if name not in available:
            raise LaudoError(f"Script não encontrado: {name}. Disponíveis: {', '.join(available) or 'nenhum'}.")
        self._asking = True
        try:
            self.activateWindow()
            approved = self._approve_scripts(project, name)
        finally:
            self._asking = False
        if not approved:
            raise LaudoError(f"O perito não autorizou a execução do script {name}.")
        if not self._run_script(project, name, on_finish=self._api_task_reply(reply), quiet=True):
            self._api_busy(reply)

    def _api_message(self, params: dict[str, str], reply: Reply) -> None:
        text = params.get("text", "").strip()
        if not text:
            raise LaudoError("Informe text.")
        self._notify("Agente de IA", text)
        reply({"ok": True})

    def _api_save(self, _params: dict[str, str], reply: Reply) -> None:
        saved = self.editor.save_all()
        saved_captions = self._image_editor.save_changes() if self._image_editor is not None else []
        parts = [display_name(n) for n in saved] + ([f"{len(saved_captions)} legenda(s)"] if saved_captions else [])
        if parts:
            self.status_label.setText("Salvo pelo agente de IA: " + ", ".join(parts))
        reply({"ok": True, "saved": saved, "saved_captions": saved_captions})

    def _api_task_reply(self, reply: Reply) -> Callable[[bool, str], None]:
        def finish(ok: bool, text: str) -> None:
            reply({"ok": True, "result": text} if ok else {"ok": False, "error": text})
        return finish

    def _api_busy(self, reply: Reply) -> None:
        reply({"ok": False, "error": "o editor está executando outra tarefa; tente de novo em instantes"})

    def _api_gen(self, params: dict[str, str], reply: Reply) -> None:
        project = self._api_project()
        self.editor.save_all()
        if not self._gen(project, flag(params, "pdf"), flag(params, "pos_edit"),
                         on_finish=self._api_task_reply(reply), quiet=True):
            self._api_busy(reply)

    def _api_compile(self, params: dict[str, str], reply: Reply) -> None:
        project = self._api_project()
        source, output = default_compile_paths(project, flag(params, "pdf"))
        if not source.is_file():
            raise LaudoError(f"{source.name} não existe: gere antes com gen e pos_edit=1.")
        if not self._compile(source, output, on_finish=self._api_task_reply(reply), quiet=True):
            self._api_busy(reply)

    def _api_context(self, _params: dict[str, str], reply: Reply) -> None:
        project = self._api_project()
        self.editor.save_all()

        def task() -> str:
            from ..core import _build_context, context_to_json

            return context_to_json(_build_context(project).ctx)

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

        result = check_session(self._api_project())
        reply({
            "ok": True,
            "changed": result.changed,
            "changed_captions": result.changed_captions,
            "changed_scripts": result.changed_scripts,
            "problems": result.problems,
            "summary": result.summary(),
        })

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:  # the system changed its colors
            theme.refresh_icons()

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
            if self.ai_panel.project is not None:
                self._end_ai_session(self.ai_panel.project)
        if self._image_editor is not None:
            self._image_editor.close()
        self.mcp_server.stop()
        self.editor.close_project()
        super().closeEvent(event)


def _is_default_folder(path: Path) -> bool:
    """Whether ``path``, the current folder, is where programs opened from the applications menu start, and not a
    folder that the user chose."""
    path = path.resolve()
    defaults = [Path.home(), Path(sys.argv[0]).parent, Path(sys.executable).parent, Path(path.anchor)]
    system = os.environ.get("SystemRoot")  # Windows
    return path in [p.resolve() for p in defaults] or (system is not None and path.is_relative_to(system))


def run_main(path: Path | None = None) -> None:
    """Open the main window on the folder of a laudo or on a ``.lau`` file (default: current folder)."""
    app = theme.create_app()
    set_app_icon(app)
    install_qt_translations(app)
    app.setDesktopFileName("laudo")  # name of laudo.desktop (docs/install.md): taskbar icon on Linux
    window = MainWindow(path)
    window.showMaximized()
    sys.exit(app.exec())
