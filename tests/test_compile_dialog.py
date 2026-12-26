import os
import time
from pathlib import Path

import pytest
from docx import Document

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication, QDialog, QMessageBox  # noqa: E402

from laudo.gui.compile_dialog import CompileDialog  # noqa: E402
from laudo.lau_file import LauFile  # noqa: E402


@pytest.fixture
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])  # type: ignore[return-value]


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "laudo.docx"
    doc = Document()
    doc.add_paragraph("${Foto|sala} Sala")
    doc.add_paragraph("Ver foto ${sala}.")
    doc.save(str(path))
    return path


def test_destination_follows_source_until_edited(qapp, source: Path, tmp_path: Path):
    dialog = CompileDialog(source, tmp_path)
    assert dialog.source == dialog.output == source
    assert "sobrescrito" in dialog.hint.text()

    dialog.source_edit.setText(str(tmp_path / "outro.docx"))
    assert dialog.output == tmp_path / "outro.docx"

    dialog.output_edit.setText("final")
    dialog.output_edit.textEdited.emit("final")
    dialog.source_edit.setText(str(source))
    assert dialog.source == source and dialog.output == tmp_path / "final.docx"


def test_pdf_and_missing_source(qapp, source: Path, tmp_path: Path):
    assert CompileDialog(source, tmp_path, pdf=True).output == tmp_path / "laudo.pdf"
    empty = CompileDialog(tmp_path / "nada.docx", tmp_path)
    assert empty.source is None and empty.output is None


def test_invalid_paths_keep_the_dialog_open(qapp, source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    shown: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _parent, _title, text: shown.append(text))
    dialog = CompileDialog(tmp_path / "nada.docx", tmp_path)
    dialog._confirm()
    dialog.source_edit.setText("nada.docx")
    dialog._confirm()
    dialog.source_edit.setText(str(source))
    dialog.output_edit.setText(str(tmp_path / "sem pasta" / "x.docx"))
    dialog._confirm()
    assert len(shown) == 3 and dialog.result() != QDialog.DialogCode.Accepted
    dialog.output_edit.setText(str(source))
    dialog._confirm()
    assert len(shown) == 3 and dialog.result() == QDialog.DialogCode.Accepted


def test_window_overwrites_the_document_by_default(qapp, source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from laudo.gui.main_window import MainWindow

    store = LauFile(tmp_path / "caso.lau")
    store.create()
    window = MainWindow(store.path)
    try:
        monkeypatch.setattr(CompileDialog, "exec", lambda _self: QDialog.DialogCode.Rejected)
        window.compile_action.trigger()
        assert not window._busy

        monkeypatch.setattr(CompileDialog, "exec", lambda _self: QDialog.DialogCode.Accepted)
        window.compile_action.trigger()
        end = time.monotonic() + 10
        while window._busy and time.monotonic() < end:
            qapp.processEvents()
            time.sleep(0.01)
        qapp.processEvents()
        assert [p.text for p in Document(str(source)).paragraphs] == ["Foto 1 Sala", "Ver foto 1."]
        assert not (tmp_path / "laudo-final.docx").exists()
        for box in window.findChildren(QMessageBox):
            box.accept()
    finally:
        window.agent_api.stop()
        window.close()
