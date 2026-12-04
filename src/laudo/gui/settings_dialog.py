from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..config import DEFAULT_OUTPUT_NAME, FOLDER_PLACEHOLDER, Config, config_path, output_stem, save_config
from ..errors import LaudoError


class SettingsDialog(QDialog):
    """Edits the user configuration file (~/.config/laudo/config.json)."""

    def __init__(self, config: Config, folder: Path | None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Configurações")
        self.setMinimumWidth(600)
        self._config = config
        self._folder = folder

        form = QFormLayout()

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

        hint = QLabel(
            f"Sem extensão (.docx ou .pdf é acrescentado). Use <b>{FOLDER_PLACEHOLDER}</b> para inserir o nome da "
            f"pasta de trabalho, por exemplo: <code>laudo-{FOLDER_PLACEHOLDER}</code>."
        )
        hint.setWordWrap(True)
        form.addRow("", hint)
        self.preview = QLabel()
        form.addRow("Exemplo:", self.preview)

        self.open_check = QCheckBox("Abrir laudo após gerar")
        self.open_check.setToolTip("Abre o arquivo gerado no programa padrão do sistema (Word, LibreOffice, leitor de PDF…)")
        self.open_check.setChecked(config.open_after_gen)
        form.addRow("", self.open_check)

        location = QLabel(f"Arquivo de configuração: <code>{config_path()}</code>")
        location.setWordWrap(True)
        location.setStyleSheet("color: gray;")

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Salvar")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(location)
        layout.addWidget(buttons)
        self._update_preview()

    def _pick_templates(self) -> None:
        start = self.templates_edit.text().strip() or str(Path.home())
        path = QFileDialog.getExistingDirectory(self, "Selecionar pasta de modelos", start)
        if path:
            self.templates_edit.setText(path)

    def _edited_config(self) -> Config:
        return Config(
            templates_folder=self.templates_edit.text().strip(),
            output_name=self.output_edit.text().strip() or DEFAULT_OUTPUT_NAME,
            open_after_gen=self.open_check.isChecked(),
        )

    def _update_preview(self) -> None:
        folder = self._folder or Path.cwd()
        stem = output_stem(folder, self._edited_config())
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
