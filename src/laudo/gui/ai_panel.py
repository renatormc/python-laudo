"""Panel of the AI agent: the agent (Claude Code, opencode, Antigravity CLI) runs in a terminal
inside the window, in the folder of the project, already instructed about the laudo markup."""

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..ai import AI_LABELS, AI_PRESETS, DEFAULT_AI_TOOL, prepare_session
from ..lau_file import project_dir
from ..config import load_config, save_config
from ..errors import LaudoError
from . import theme
from .terminal_widget import TerminalWidget

_CUSTOM = "__custom__"


class AiPanel(QWidget):
    request_start = Signal()  # the user clicked Iniciar: the window saves the texts and calls start()
    finished = Signal(Path)  # the agent exited; the project of its session

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._project: Path | None = None

        self.tool_combo = QComboBox()
        self.tool_combo.setToolTip("Agente usado nesta pasta (Configurações → Preferências define o padrão)")
        self.start_button = QPushButton("Iniciar")
        theme.set_role(self.start_button, "primary")
        self.start_button.clicked.connect(self._on_button)
        self.status = QLabel()
        theme.set_role(self.status, "muted")

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(QLabel("Agente:"))
        header.addWidget(self.tool_combo)
        header.addWidget(self.start_button)
        header.addWidget(self.status, 1)

        self.terminal = TerminalWidget()
        self.terminal.finished.connect(self._on_finished)
        self.terminal.show_message("Clique em Iniciar para abrir o agente de IA nesta pasta.")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 10, 10)
        layout.addLayout(header)
        layout.addWidget(self.terminal, 1)
        self.reload_tools()

    def reload_tools(self) -> None:
        """Fill the agent list from the configuration (keeps the choice when possible)."""
        try:
            config = load_config()
        except LaudoError:
            return
        self.tool_combo.clear()
        if config.ai_command.strip():
            program = Path(config.ai_command.strip().split('" ')[0].strip('"').split()[0]).stem
            self.tool_combo.addItem(f"Personalizado ({program})", _CUSTOM)
        for name in AI_PRESETS:
            self.tool_combo.addItem(AI_LABELS.get(name, name), name)
        if not config.ai_command.strip():
            index = self.tool_combo.findData(config.ai_tool if config.ai_tool in AI_PRESETS else DEFAULT_AI_TOOL)
            self.tool_combo.setCurrentIndex(max(index, 0))

    def is_running(self) -> bool:
        return self.terminal.is_running()

    @property
    def project(self) -> Path | None:
        return self._project

    def start(self, project: Path, api_url: str | None = None) -> bool:
        """Write the instructions and the backup and start the agent in the terminal;
        ``api_url`` is the editor API the instructions describe (gui/agent_api.py)."""
        config = load_config()
        tool = self.tool_combo.currentData()
        if tool and tool != _CUSTOM:
            if tool != config.ai_tool:
                try:  # remember the chosen agent for the next time
                    save_config(replace(config, ai_tool=tool))
                except Exception:  # noqa: BLE001 - not being able to remember it is not an error
                    pass
            config = replace(config, ai_tool=tool, ai_command="")
        command = prepare_session(project, config=config, api_url=api_url)
        self.terminal.start(command, project_dir(project.resolve()))
        self._project = project
        self.tool_combo.setEnabled(False)
        self.start_button.setText("Encerrar")
        self.status.setText(project.name)
        self.terminal.setFocus()
        return True

    def stop(self) -> None:
        if self.terminal.is_running():
            self.terminal.stop()
            self._on_finished()

    def _on_button(self) -> None:
        if self.terminal.is_running():
            self.stop()
            return
        self.request_start.emit()

    def _on_finished(self) -> None:
        self.tool_combo.setEnabled(True)
        self.start_button.setText("Iniciar")
        self.status.setText("Sessão encerrada.")
        self.terminal.show_message("Sessão encerrada. Clique em Iniciar para abrir outra.")
        project, self._project = self._project, None
        if project is not None:
            self.finished.emit(project)
