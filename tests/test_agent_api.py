import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image
import pytest

from laudo import db
from laudo.ai import INSTRUCTIONS_FILE, build_instructions, prepare_session, restore_backup


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.setenv("QT_QPA_PLATFORM", os.environ.get("QT_QPA_PLATFORM", "offscreen"))
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def project(tmp_path: Path) -> Path:
    folder = tmp_path / "caso"
    folder.mkdir()
    (folder / "intro.md").write_text("[[a]]\nlinha dois\nlinha três com trecho\n", encoding="utf-8")
    (folder / "fim.md").write_text("Fim.\n", encoding="utf-8")
    (folder / "context.txt").write_text("perito = Fulano\n", encoding="utf-8")
    return folder


def _call(app, url: str, data: dict[str, str] | None = None, json_body: dict[str, object] | None = None) -> tuple[int, dict]:  # type: ignore[no-untyped-def,type-arg]
    """Request ``url`` in a thread while the Qt loop runs (the handlers run on the Qt thread)."""
    out: dict[str, object] = {}

    def run() -> None:
        headers: dict[str, str] = {}
        body: bytes | None = None
        if json_body is not None:
            body = json.dumps(json_body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif data is not None:
            body = urllib.parse.urlencode(data).encode()
        req = urllib.request.Request(url, data=body, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                out["result"] = (r.status, json.loads(r.read()))
        except urllib.error.HTTPError as e:
            out["result"] = (e.code, json.loads(e.read()))

    thread = threading.Thread(target=run)
    thread.start()
    end = time.monotonic() + 60
    while thread.is_alive() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    thread.join(1)
    return out["result"]  # type: ignore[return-value]


def test_instructions_describe_the_api(project: Path) -> None:
    text = build_instructions(project, [project / "intro.md"], api_url="http://127.0.0.1:1/tok")
    assert "## Ações no editor" in text
    assert "curl -s http://127.0.0.1:1/tok/status" in text
    assert "curl -s http://127.0.0.1:1/tok/captions" in text
    assert "curl -s http://127.0.0.1:1/tok/caption" in text
    assert "{url}" not in text
    assert "## Ações no editor" not in build_instructions(project, [project / "intro.md"])


def test_claude_may_call_the_api_without_asking(project: Path, tmp_path: Path) -> None:
    import sys

    from laudo.config import Config

    fake = tmp_path / ("claude.exe" if sys.platform == "win32" else "claude")
    fake.write_bytes(b"")
    fake.chmod(0o755)
    command = prepare_session(project, config=Config(ai_command=f'"{fake}" {{prompt}}'), api_url="http://h/t")
    assert command[1:3] == ["--allowedTools", "Bash(curl -s http://h/t/*)"]
    assert "http://h/t/open" in (project / INSTRUCTIONS_FILE).read_text(encoding="utf-8")


def test_endpoints(app, project: Path) -> None:  # type: ignore[no-untyped-def]
    from laudo.gui.main_window import MainWindow

    window = MainWindow(project)
    base = window.agent_api.base_url
    try:
        status, data = _call(app, f"{base}/status")
        assert status == 200 and data["ok"]
        assert sorted(data["texts"]) == ["fim.md", "intro.md"]
        assert data["modified"] == []

        status, data = _call(app, f"{base}/open", {"file": "intro.md", "find": "trecho"})
        assert status == 200 and data["file"] == "intro.md"
        editor = window.editor.text_page.editor
        assert editor.textCursor().selectedText() == "trecho"
        _call(app, f"{base}/open", {"file": "fim", "line": "1"})
        assert window.editor.current_path() == project / "fim.md"

        status, data = _call(app, f"{base}/open", {"file": "nao-existe.md"})
        assert status == 400 and "não encontrado" in data["error"]

        status, data = _call(app, f"{base}/message", {"text": "Revisei o texto."})
        assert status == 200 and "Revisei o texto." in window.output.toPlainText()

        editor.document().setPlainText("Fim alterado.\n")
        editor.document().setModified(True)
        status, data = _call(app, f"{base}/save", {})
        assert data["saved"] == ["fim.md"]
        assert (project / "fim.md").read_text(encoding="utf-8") == "Fim alterado.\n"

        status, data = _call(app, f"{base}/context")
        assert status == 200 and data["context"]["perito"] == "Fulano"

        status, data = _call(app, f"{base}/check")
        assert status == 400 and "Nenhuma sessão" in data["error"]

        status, data = _call(app, f"{base}/status", {})  # wrong method
        assert status == 405
        status, data = _call(app, f"{base}/nada")
        assert status == 404 and "open" in data["acoes"]
        status, data = _call(app, base.rsplit("/", 1)[0] + "/errado/status")
        assert status == 403
    finally:
        window.agent_api.stop()
        window.close()


def test_caption_endpoints(app, project: Path, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    import sys

    from laudo.config import Config
    from laudo.gui.main_window import MainWindow

    (project / "fotos" / "externo").mkdir(parents=True)
    Image.new("RGB", (12, 12)).save(project / "fotos" / "sala.png")
    Image.new("RGB", (12, 12)).save(project / "fotos" / "externo" / "fachada.jpg")
    db.set_pic_infos([("sala", db.PicInfo("Legenda inicial", "Figura"))], project)

    fake = tmp_path / ("claude.exe" if sys.platform == "win32" else "claude")
    fake.write_bytes(b"")
    fake.chmod(0o755)

    window = MainWindow(project)
    base = window.agent_api.base_url
    prepare_session(project, config=Config(ai_command=f'"{fake}" {{prompt}}'), api_url=base)
    try:
        # List all captions and filter by group
        status, data = _call(app, f"{base}/captions")
        assert status == 200 and data["ok"]
        assert data["captions"] == [
            {
                "name": "sala",
                "group": "",
                "label": "Figura",
                "caption": "Legenda inicial",
                "file": "fotos/sala.png",
            },
            {
                "name": "fachada",
                "group": "externo",
                "label": "Foto",
                "caption": "",
                "file": "fotos/externo/fachada.jpg",
            },
        ]
        status, data = _call(app, f"{base}/captions?group=externo")
        assert status == 200 and [c["name"] for c in data["captions"]] == ["fachada"]

        # Single update keeps existing custom label when label is omitted
        status, data = _call(app, f"{base}/caption", {"name": "sala", "caption": "Vista geral da sala"})
        assert status == 200 and data["updated"] == [
            {"name": "sala", "label": "Figura", "caption": "Vista geral da sala"}
        ]
        assert db.get_pic_infos(project)["sala"] == db.PicInfo("Vista geral da sala", "Figura")
        assert "Vista geral da sala" in window.output.toPlainText()

        # Accepts filename with extension and updates label
        status, data = _call(
            app, f"{base}/caption",
            {"name": "fotos/externo/fachada.jpg", "caption": "Fachada principal", "label": "Imagem"},
        )
        assert status == 200 and data["updated"] == [
            {"name": "fachada", "label": "Imagem", "caption": "Fachada principal"}
        ]

        # Open caption editor via API and verify live sync + unsaved changes via status/save
        status, data = _call(app, f"{base}/open", {"captions": "1"})
        assert status == 200 and data["opened"] == "captions"
        assert window._caption_editor is not None
        cards = {c.name: c for c in window._caption_editor.cards}
        assert cards["sala"].caption_edit.text() == "Vista geral da sala"

        # Batch JSON update (also via POST /captions) updates DB and refreshes open CaptionEditor
        status, data = _call(
            app, f"{base}/captions",
            json_body={
                "captions": {
                    "sala": {"caption": "Sala revisada", "label": "Foto"},
                    "fachada": "Fachada revisada",
                }
            },
        )
        assert status == 200 and len(data["updated"]) == 2
        assert cards["sala"].caption_edit.text() == "Sala revisada"
        assert cards["sala"].label_combo.currentText() == "Foto"
        assert cards["fachada"].caption_edit.text() == "Fachada revisada"
        assert cards["fachada"].label_combo.currentText() == "Imagem"

        # Unsaved user edit in CaptionEditor shows up in /status and is saved by /save
        cards["sala"].caption_edit.setText("Editada pelo perito")
        status, data = _call(app, f"{base}/status")
        assert data["modified_captions"] == ["sala"]
        status, data = _call(app, f"{base}/save", {})
        assert data["saved_captions"] == ["sala"]
        assert db.get_caption("sala", project) == "Editada pelo perito"

        # Validation errors leave database untouched
        status, data = _call(app, f"{base}/caption", {"name": "inexistente", "caption": "x"})
        assert status == 400 and "não encontrada" in data["error"] and "sala" in data["error"]
        status, data = _call(app, f"{base}/caption", {"name": "sala"})
        assert status == 400 and "caption" in data["error"]
        status, data = _call(app, f"{base}/caption")  # wrong method (GET)
        assert status == 405

        # Batch list format and clearing caption
        status, data = _call(
            app, f"{base}/caption",
            json_body={"captions": [{"name": "sala", "caption": ""}]},
        )
        assert status == 200 and data["updated"] == [{"name": "sala", "label": "Foto", "caption": ""}]
        assert db.get_caption("sala", project) == ""

        # Session check and undo restore initial captions
        status, data = _call(app, f"{base}/check")
        assert status == 200
        assert data["changed_captions"] == ["fachada", "sala"]
        assert data["problems"] == []
        assert "Legendas alteradas pela IA: fachada, sala" in data["summary"]

        restored = restore_backup(project)
        assert db.db_path(project) in restored
        assert db.get_pic_infos(project)["sala"] == db.PicInfo("Legenda inicial", "Figura")
        assert db.get_pic_infos(project)["fachada"] == db.PicInfo("", "")
    finally:
        window.agent_api.stop()
        window.close()
