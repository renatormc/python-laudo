from collections.abc import Callable
from pathlib import Path

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import theme

TITLE = "Substituir referências"
_OUTPUT_SUFFIXES = (".docx", ".pdf")


class CompileDialog(QDialog):
    """Asks for the document whose ``${...}`` references will be numbered and where to save the result.

    The destination follows the source (same file, overwritten; same name in ``.pdf`` with
    ``pdf``) until the user changes it. Relative paths are taken from ``folder``."""

    def __init__(self, source: Path, folder: Path, pdf: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(TITLE)
        self.setMinimumWidth(max(600, self.fontMetrics().averageCharWidth() * 85))
        self._folder = folder
        self._pdf = pdf
        self._follow = True

        self.source_edit = QLineEdit()
        self.source_edit.setPlaceholderText("Documento .docx gerado com pós-edição")
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("Arquivo .docx ou .pdf")
        self.hint = theme.WrapLabel()
        theme.set_role(self.hint, "muted")

        form = QFormLayout()
        form.addRow("Arquivo:", self._row(self.source_edit, self._pick_source))
        form.addRow("Destino:", self._row(self.output_edit, self._pick_output))
        form.addRow("", self.hint)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setText("Substituir")
        ok.setDefault(True)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self._confirm)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

        self.source_edit.textChanged.connect(self._source_changed)
        self.output_edit.textChanged.connect(self._update_hint)
        self.output_edit.textEdited.connect(self._output_edited)
        if source.is_file():
            self.source_edit.setText(str(source))
        self._update_hint()

    @staticmethod
    def _row(edit: QLineEdit, pick: Callable[[], None]) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(edit, 1)
        browse = QPushButton("Selecionar…")
        browse.setAutoDefault(False)
        browse.clicked.connect(pick)
        layout.addWidget(browse)
        return row

    def _path(self, edit: QLineEdit) -> Path | None:
        text = edit.text().strip()
        return self._folder / Path(text).expanduser() if text else None

    @property
    def source(self) -> Path | None:
        return self._path(self.source_edit)

    @property
    def output(self) -> Path | None:
        """The destination; ``.docx`` is added to a name without extension."""
        path = self._path(self.output_edit)
        if path is None or not path.name:
            return None
        suffix = path.suffix.lower()
        if suffix in _OUTPUT_SUFFIXES:
            return path.with_suffix(suffix) if suffix == ".pdf" else path
        return path.with_name(f"{path.name}.docx")

    def _source_changed(self) -> None:
        if self._follow:
            source = self.source
            if source is not None and self._pdf and source.name:
                source = source.with_suffix(".pdf")
            self.output_edit.setText(str(source) if source is not None else "")
        self._update_hint()

    def _output_edited(self, text: str) -> None:
        self._follow = not text.strip()  # emptied: follows the source again

    def _update_hint(self) -> None:
        source, output = self.source, self.output
        if source is None or output is None:
            text = "O destino pode ser um .docx ou um .pdf."
        elif output == source:
            text = "O próprio arquivo será sobrescrito com as referências numeradas."
        elif output.is_file():
            text = f"<b>{output.name}</b> já existe e será substituído. O arquivo original não é alterado."
        else:
            text = "O arquivo original não é alterado."
        self.hint.setText(text)

    def _pick_source(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Selecionar laudo gerado com pós-edição", str(self.source or self._folder), "Documentos (*.docx)"
        )
        if path:
            self.source_edit.setText(path)

    def _pick_output(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Salvar resultado em", str(self.output or self._folder), "Documentos (*.docx *.pdf)"
        )
        if path:
            self._follow = False
            self.output_edit.setText(path)

    def _confirm(self) -> None:
        source, output = self.source, self.output
        if source is None or not source.is_file():
            error = "Selecione o arquivo em que as referências serão substituídas." if source is None else (
                f"Arquivo não encontrado:\n{source}")
        elif source.suffix.lower() != ".docx":
            error = "O arquivo precisa ser um .docx."
        elif output is None:
            error = "Selecione o arquivo de destino."
        elif not output.parent.is_dir():
            error = f"Pasta de destino não encontrada:\n{output.parent}"
        else:
            self.accept()
            return
        QMessageBox.warning(self, TITLE, error)
