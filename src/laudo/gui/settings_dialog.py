from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFontComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..ai import AI_LABELS, AI_PRESETS, DEFAULT_AI_TOOL, PROMPT_PLACEHOLDER, SYSTEM_PLACEHOLDER
from ..config import (
    DEFAULT_OUTPUT_NAME,
    FILE_PLACEHOLDER,
    FOLDER_PLACEHOLDER,
    MAX_EDITOR_FONT_SIZE,
    MIN_EDITOR_FONT_SIZE,
    THEME_DARK,
    THEME_LIGHT,
    THEME_SYSTEM,
    Config,
    config_path,
    output_stem,
    save_config,
)
from ..errors import LaudoError
from . import theme
from .project_editor import default_editor_font


class SettingsDialog(QDialog):
    """Edits the user configuration file (~/.config/laudo/config.json)."""

    def __init__(self, config: Config, project: Path | None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Configurações")
        self.setMinimumWidth(max(600, self.fontMetrics().averageCharWidth() * 85))
        self._config = config
        self._project = project

        form = QFormLayout()
        form.setVerticalSpacing(10)
        form.setHorizontalSpacing(12)

        self.templates_edit = QLineEdit(config.templates_folder)
        self.templates_edit.setPlaceholderText("Pasta com uma subpasta por modelo")
        templates_row = QWidget()
        h = QHBoxLayout(templates_row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.templates_edit, 1)
        browse = QPushButton("Selecionar…")
        browse.clicked.connect(self._pick_templates)
        h.addWidget(browse)
        form.addRow("Pasta de modelos:", templates_row)

        self.output_edit = QLineEdit(config.output_name)
        self.output_edit.setPlaceholderText(DEFAULT_OUTPUT_NAME)
        self.output_edit.textChanged.connect(self._update_preview)
        form.addRow("Nome do arquivo gerado:", self.output_edit)

        hint = theme.WrapLabel(
            f"Sem extensão (.docx ou .pdf é acrescentado). Use <b>{FOLDER_PLACEHOLDER}</b> para inserir o nome da "
            f"pasta, ou <b>{FILE_PLACEHOLDER}</b> para o nome do arquivo .lau, por exemplo: "
            f"<code>laudo-{FILE_PLACEHOLDER}</code>."
        )
        theme.set_role(hint, "muted")
        form.addRow("", hint)
        self.preview = QLabel()
        form.addRow("Exemplo:", self.preview)

        self.open_check = QCheckBox("Abrir laudo após gerar")
        self.open_check.setToolTip("Abre o arquivo gerado no programa padrão do sistema (Word, LibreOffice, leitor de PDF…)")
        self.open_check.setChecked(config.open_after_gen)
        form.addRow("", self.open_check)

        self.updates_check = QCheckBox("Verificar atualizações ao abrir")
        self.updates_check.setToolTip("No máximo uma vez por dia, consulta no GitHub se há uma versão nova do laudo")
        self.updates_check.setChecked(config.check_updates)
        form.addRow("", self.updates_check)

        self.theme_combo = QComboBox()
        for name, label in ((THEME_SYSTEM, "Igual ao do sistema"), (THEME_LIGHT, "Claro"), (THEME_DARK, "Escuro")):
            self.theme_combo.addItem(label, name)
        self.theme_combo.setCurrentIndex(max(self.theme_combo.findData(config.theme), 0))
        form.addRow("Tema:", self.theme_combo)

        self._default_font = default_editor_font()
        self._font_family = config.editor_font.strip()
        self._font_size = config.editor_font_size

        self.font_combo = QFontComboBox()
        if self._font_family:
            font_index = self.font_combo.findText(self._font_family, Qt.MatchFlag.MatchFixedString)
            if font_index >= 0:
                self.font_combo.setCurrentIndex(font_index)
            else:
                self.font_combo.setCurrentFont(QFont(self._font_family))
                self.font_combo.setEditText(self._font_family)
        else:
            self.font_combo.setCurrentFont(self._default_font)
        self.font_size_spin = QSpinBox()
        self.font_size_spin.setRange(MIN_EDITOR_FONT_SIZE, MAX_EDITOR_FONT_SIZE)
        self.font_size_spin.setSuffix(" pt")
        self.font_size_spin.setValue(self._font_size if self._font_size > 0 else self._default_font.pointSize())
        self.font_reset_btn = QPushButton("Padrão")
        self.font_reset_btn.setToolTip("Voltar para a fonte monoespaçada e o tamanho padrão do sistema")
        self.font_combo.currentFontChanged.connect(self._on_font_family_changed)
        self.font_combo.currentTextChanged.connect(self._on_font_text_changed)
        self.font_size_spin.valueChanged.connect(self._on_font_size_changed)
        self.font_reset_btn.clicked.connect(self._reset_font)
        self._update_font_reset()
        font_row = QWidget()
        font_layout = QHBoxLayout(font_row)
        font_layout.setContentsMargins(0, 0, 0, 0)
        font_layout.addWidget(self.font_combo, 1)
        font_layout.addWidget(self.font_size_spin)
        font_layout.addWidget(self.font_reset_btn)
        form.addRow("Fonte do editor:", font_row)

        self.ai_combo = QComboBox()
        for name in AI_PRESETS:
            self.ai_combo.addItem(AI_LABELS.get(name, name), name)
        index = self.ai_combo.findData(config.ai_tool if config.ai_tool in AI_PRESETS else DEFAULT_AI_TOOL)
        self.ai_combo.setCurrentIndex(max(index, 0))
        self.ai_combo.currentIndexChanged.connect(self._update_ai_hint)
        form.addRow("Ferramenta de IA:", self.ai_combo)
        self.ai_command_edit = QLineEdit(config.ai_command)
        self.ai_command_edit.setPlaceholderText("vazio = comando padrão da ferramenta")
        self.ai_command_edit.textChanged.connect(self._update_ai_hint)
        form.addRow("Comando da IA:", self.ai_command_edit)
        self.ai_hint = theme.WrapLabel()
        theme.set_role(self.ai_hint, "muted")
        form.addRow("", self.ai_hint)

        location = theme.WrapLabel(f"Arquivo de configuração: <code>{config_path()}</code>")
        theme.set_role(location, "muted")

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Salvar")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 14)
        layout.setSpacing(14)
        layout.addLayout(form)
        layout.addWidget(location)
        layout.addWidget(buttons)
        self._update_preview()
        self._update_ai_hint()

    def _update_ai_hint(self) -> None:
        if self.ai_command_edit.text().strip():
            used = "o comando acima (substitui a ferramenta escolhida)"
        else:
            used = f"<code>{AI_PRESETS[self.ai_combo.currentData()]}</code>"
        self.ai_hint.setText(
            f"Agente aberto por <b>Agente de IA</b>: {used}. Num comando personalizado, "
            f"<code>{PROMPT_PLACEHOLDER}</code> marca onde entra a mensagem inicial com as instruções do laudo "
            f"(sem ele, vai no final) e <code>{SYSTEM_PLACEHOLDER}</code>, um lembrete curto das regras."
        )

    def _pick_templates(self) -> None:
        start = self.templates_edit.text().strip() or str(Path.home())
        path = QFileDialog.getExistingDirectory(self, "Selecionar pasta de modelos", start)
        if path:
            self.templates_edit.setText(path)

    def _on_font_family_changed(self, font: QFont) -> None:
        self._font_family = font.family()
        self._update_font_reset()

    def _on_font_text_changed(self, text: str) -> None:
        self._font_family = text.strip()
        self._update_font_reset()

    def _on_font_size_changed(self, value: int) -> None:
        self._font_size = value
        self._update_font_reset()

    def _reset_font(self) -> None:
        self._font_family = ""
        self._font_size = 0
        self.font_combo.blockSignals(True)
        self.font_size_spin.blockSignals(True)
        self.font_combo.setCurrentFont(self._default_font)
        self.font_size_spin.setValue(self._default_font.pointSize())
        self.font_size_spin.blockSignals(False)
        self.font_combo.blockSignals(False)
        self._update_font_reset()

    def _update_font_reset(self) -> None:
        self.font_reset_btn.setEnabled(bool(self._font_family or self._font_size))

    def _edited_config(self) -> Config:
        return Config(
            templates_folder=self.templates_edit.text().strip(),
            output_name=self.output_edit.text().strip() or DEFAULT_OUTPUT_NAME,
            open_after_gen=self.open_check.isChecked(),
            editor_font=self._font_family,
            editor_font_size=self._font_size,
            theme=self.theme_combo.currentData(),
            check_updates=self.updates_check.isChecked(),
            ai_tool=self.ai_combo.currentData(),
            ai_command=self.ai_command_edit.text().strip(),
        )

    def _update_preview(self) -> None:
        project = self._project or Path.cwd() / "laudo.lau"
        stem = output_stem(project, self._edited_config())
        self.preview.setText(f"<code>{stem}.docx</code> &nbsp;·&nbsp; pós-edição: <code>{stem}-final.docx</code>")

    def _save(self) -> None:
        config = self._edited_config()
        templates = config.templates_path
        if templates is not None and not templates.is_dir():
            QMessageBox.warning(self, "Configurações", f"Pasta de modelos não encontrada:\n{templates}")
            return
        try:
            save_config(config)
        except (LaudoError, OSError) as e:
            QMessageBox.warning(self, "Configurações", str(e))
            return
        self._config = config
        self.accept()

    @property
    def config(self) -> Config:
        return self._config
