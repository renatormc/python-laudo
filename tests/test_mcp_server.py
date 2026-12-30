import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image
import pytest

from laudo import ai, db
from laudo.config import Config
from laudo.lau_file import LauFile, project_dir
from laudo.ai import build_instructions, instructions_file, mcp_config_file, prepare_session, restore_backup

Result = dict[str, object]


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.setenv("QT_QPA_PLATFORM", os.environ.get("QT_QPA_PLATFORM", "offscreen"))
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def project(tmp_path: Path) -> Path:
    folder = tmp_path / "caso"
    LauFile.create_folder(folder)
    LauFile(folder).update({"intro.md": "[[a]]\nlinha dois\nlinha três com trecho\n"})
    LauFile(folder).update({"fim.md": "Fim.\n"})
    LauFile(folder).update({"context.txt": "perito = Fulano\n"})
    return folder


def _fake(tmp_path: Path, name: str) -> Path:
    """An empty executable named like an agent, so that the command line can be built."""
    fake = tmp_path / (f"{name}.exe" if sys.platform == "win32" else name)
    fake.write_bytes(b"")
    fake.chmod(0o755)
    return fake


def _post(app, url: str, body: object, method: str = "POST") -> tuple[int, object]:  # type: ignore[no-untyped-def]
    """Send ``body`` (JSON) in a thread while the Qt loop runs (the tools run on the Qt thread)."""
    out: dict[str, tuple[int, object]] = {}

    def run() -> None:
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
                out["result"] = (r.status, json.loads(raw) if raw else None)
        except urllib.error.HTTPError as e:
            raw = e.read()
            out["result"] = (e.code, json.loads(raw) if raw else None)

    thread = threading.Thread(target=run)
    thread.start()
    end = time.monotonic() + 60
    while thread.is_alive() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    thread.join(1)
    return out["result"]


def _tool(app, url: str, tool: str, /, **arguments: object) -> Result:  # type: ignore[no-untyped-def]
    """Call a tool; the result as the handler gave it: ``ok`` plus its JSON (or ``result``/``error`` text)."""
    status, answer = _post(app, url, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                      "params": {"name": tool, "arguments": arguments}})
    assert status == 200 and isinstance(answer, dict) and answer["id"] == 1, answer
    result = answer["result"]
    text = result["content"][0]["text"]
    if result["isError"]:
        return {"ok": False, "error": text}
    try:
        data = json.loads(text)
    except ValueError:
        data = {"result": text}
    return {"ok": True, **data} if isinstance(data, dict) else {"ok": True, "result": data}


def test_instructions_describe_the_tools(project: Path) -> None:
    text = build_instructions(project, ["intro.md"], editor_tools=True)
    assert "## Ações no editor" in text and "servidor MCP" in text
    assert "`set_captions`" in text and "`run_script`" in text
    assert "curl" not in text
    assert "## Ações no editor" not in build_instructions(project, ["intro.md"])


def test_claude_is_started_with_the_server(project: Path, tmp_path: Path) -> None:
    fake = _fake(tmp_path, "claude")
    command = prepare_session(project, config=Config(ai_command=f'"{fake}" {{prompt}}'), mcp_url="http://h/t/mcp")
    config = mcp_config_file(project)
    assert command.argv[1:3] == ["--allowedTools=mcp__laudo", f"--mcp-config={config}"]
    assert json.loads(config.read_text(encoding="utf-8")) == {"mcpServers": {"laudo": {"type": "http", "url": "http://h/t/mcp"}}}
    assert command.env == {}
    assert "`open`" in instructions_file(project).read_text(encoding="utf-8")
    ai.end_session(project)
    assert not config.exists()


def test_opencode_gets_the_server_in_its_environment(project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENCODE_CONFIG_CONTENT", json.dumps({"model": "x", "mcp": {"outro": {"type": "local"}}}))
    fake = _fake(tmp_path, "opencode")
    command = prepare_session(project, config=Config(ai_command=f'"{fake}" --prompt {{prompt}}'), mcp_url="http://h/t/mcp")
    assert command.argv[1] == "--prompt"
    assert json.loads(command.env["OPENCODE_CONFIG_CONTENT"]) == {
        "model": "x",
        "mcp": {"outro": {"type": "local"}, "laudo": {"type": "remote", "url": "http://h/t/mcp", "enabled": True}},
    }


def test_antigravity_gets_a_workspace_config(project: Path, tmp_path: Path) -> None:
    fake = _fake(tmp_path, "agy")
    path = project_dir(project) / ".agents" / "mcp_config.json"
    prepare_session(project, config=Config(ai_command=f'"{fake}" -i {{prompt}}'), mcp_url="http://h/t/mcp")
    assert json.loads(path.read_text(encoding="utf-8")) == {"mcpServers": {"laudo": {"serverUrl": "http://h/t/mcp"}}}
    ai.end_session(project)
    assert not path.parent.exists()

    # servers of the user stay
    path.parent.mkdir()
    path.write_text(json.dumps({"mcpServers": {"github": {"command": "x"}}}), encoding="utf-8")
    prepare_session(project, config=Config(ai_command=f'"{fake}" -i {{prompt}}'), mcp_url="http://h/t/mcp")
    assert set(json.loads(path.read_text(encoding="utf-8"))["mcpServers"]) == {"github", "laudo"}
    ai.end_session(project)
    assert json.loads(path.read_text(encoding="utf-8")) == {"mcpServers": {"github": {"command": "x"}}}


def test_custom_command_gets_the_config_file(project: Path, tmp_path: Path) -> None:
    fake = _fake(tmp_path, "agente")
    command = prepare_session(
        project, config=Config(ai_command=f'"{fake}" --mcp {{mcp_config}} --url {{mcp_url}} {{prompt}}'), mcp_url="http://h/t/mcp")
    assert command.argv[1:5] == ["--mcp", str(mcp_config_file(project)), "--url", "http://h/t/mcp"]


def test_protocol(app, project: Path) -> None:  # type: ignore[no-untyped-def]
    from laudo.gui.main_window import MainWindow

    window = MainWindow(project)
    url = window.mcp_server.url
    try:
        status, answer = _post(app, url, {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {
            "protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "teste", "version": "1"}}})
        assert status == 200 and isinstance(answer, dict)
        assert answer["result"]["protocolVersion"] == "2025-03-26"
        assert answer["result"]["serverInfo"]["name"] == "laudo" and "tools" in answer["result"]["capabilities"]
        assert _post(app, url, {"jsonrpc": "2.0", "method": "notifications/initialized"}) == (202, None)
        assert _post(app, url, {"jsonrpc": "2.0", "id": "p", "method": "ping"}) == (200, {"jsonrpc": "2.0", "id": "p", "result": {}})

        status, answer = _post(app, url, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tools = {t["name"]: t for t in answer["result"]["tools"]}  # type: ignore[index]
        assert set(tools) == {"status", "open", "list_captions", "set_captions", "list_scripts", "write_script",
                              "delete_script", "run_script", "message", "save", "generate", "compile", "context", "check"}
        assert tools["write_script"]["inputSchema"]["required"] == ["name", "content"]
        assert tools["open"]["inputSchema"]["properties"]["line"]["type"] == "integer"

        status, answer = _post(app, url, {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "nada"}})
        assert answer["error"]["code"] == -32602 and "status" in answer["error"]["message"]  # type: ignore[index]
        status, answer = _post(app, url, {"jsonrpc": "2.0", "id": 4, "method": "resources/list"})
        assert answer["error"]["code"] == -32601  # type: ignore[index]
        assert _post(app, url, None, "GET")[0] == 405
        assert _post(app, url.replace(window.mcp_server.token, "errado"), {"jsonrpc": "2.0", "id": 5, "method": "ping"})[0] == 404
    finally:
        window.mcp_server.stop()
        window.close()


def test_tools(app, project: Path) -> None:  # type: ignore[no-untyped-def]
    from laudo.gui.main_window import MainWindow

    window = MainWindow(project)
    url = window.mcp_server.url
    try:
        data = _tool(app, url, "status")
        assert data["ok"] and sorted(data["texts"]) == ["fim.md", "intro.md"]  # type: ignore[call-overload]
        assert data["modified"] == []

        data = _tool(app, url, "open", file="intro.md", find="trecho")
        assert data["ok"] and data["file"] == "intro.md"
        editor = window.editor.text_page.editor
        assert editor.textCursor().selectedText() == "trecho"
        _tool(app, url, "open", file="fim", line=1)
        assert window.editor.current_text() == "fim.md"

        data = _tool(app, url, "open", file="nao-existe.md")
        assert not data["ok"] and "não encontrado" in str(data["error"])

        assert _tool(app, url, "message", text="Revisei o texto.")["ok"]
        assert window._notice is not None and window._notice.text() == "Revisei o texto."
        _tool(app, url, "message", text="E o título.")  # does not wait for the first to be closed
        assert window._notice.text() == "Revisei o texto.\n\nE o título."
        window._notice.accept()

        editor.document().setPlainText("Fim alterado.\n")
        editor.document().setModified(True)
        assert _tool(app, url, "save")["saved"] == ["fim.md"]
        assert LauFile(project).read_text("fim.md") == "Fim alterado.\n"

        data = _tool(app, url, "context")
        assert data["ok"] and data["context"]["perito"] == "Fulano"  # type: ignore[index]

        data = _tool(app, url, "check")
        assert not data["ok"] and "Nenhuma sessão" in str(data["error"])
    finally:
        window.mcp_server.stop()
        window.close()


def test_caption_tools(app, project: Path, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from laudo.gui.main_window import MainWindow

    (project / "fotos" / "externo").mkdir(parents=True)
    Image.new("RGB", (12, 12)).save(project / "fotos" / "sala.png")
    Image.new("RGB", (12, 12)).save(project / "fotos" / "externo" / "fachada.jpg")
    db.set_pic_infos([("sala", db.PicInfo("Legenda inicial", "Figura"))], project)

    window = MainWindow(project)
    url = window.mcp_server.url
    prepare_session(project, config=Config(ai_command=f'"{_fake(tmp_path, "claude")}" {{prompt}}'), mcp_url=url)
    try:
        # List all captions and filter by group
        data = _tool(app, url, "list_captions")
        assert data["ok"]
        assert data["captions"] == [
            {"name": "sala", "group": "", "label": "Figura", "caption": "Legenda inicial", "file": "fotos/sala.png"},
            {"name": "fachada", "group": "externo", "label": "Foto", "caption": "", "file": "fotos/externo/fachada.jpg"},
        ]
        data = _tool(app, url, "list_captions", group="externo")
        assert [c["name"] for c in data["captions"]] == ["fachada"]  # type: ignore[attr-defined]

        # Single update keeps existing custom label when label is omitted
        data = _tool(app, url, "set_captions", name="sala", caption="Vista geral da sala")
        assert data["updated"] == [{"name": "sala", "label": "Figura", "caption": "Vista geral da sala"}]
        assert db.get_pic_infos(project)["sala"] == db.PicInfo("Vista geral da sala", "Figura")

        # Accepts filename with extension and updates label
        data = _tool(app, url, "set_captions", name="fotos/externo/fachada.jpg", caption="Fachada principal", label="Imagem")
        assert data["updated"] == [{"name": "fachada", "label": "Imagem", "caption": "Fachada principal"}]

        # Open caption editor and verify live sync + unsaved changes via status/save
        data = _tool(app, url, "open", captions=True)
        assert data["opened"] == "captions"
        assert window._image_editor is not None
        cards = {c.name: c for c in window._image_editor.cards}
        assert cards["sala"].caption_edit.text() == "Vista geral da sala"

        # Batch update (an object) updates DB and refreshes open ImageEditor
        data = _tool(app, url, "set_captions", captions={
            "sala": {"caption": "Sala revisada", "label": "Foto"},
            "fachada": "Fachada revisada",
        })
        assert len(data["updated"]) == 2  # type: ignore[arg-type]
        assert cards["sala"].caption_edit.text() == "Sala revisada"
        assert cards["sala"].label_combo.currentText() == "Foto"
        assert cards["fachada"].caption_edit.text() == "Fachada revisada"
        assert cards["fachada"].label_combo.currentText() == "Imagem"

        # Unsaved user edit in ImageEditor shows up in status and is saved by save
        cards["sala"].caption_edit.setText("Editada pelo perito")
        assert _tool(app, url, "status")["modified_captions"] == ["sala"]
        assert _tool(app, url, "save")["saved_captions"] == ["sala"]
        assert db.get_caption("sala", project) == "Editada pelo perito"

        # Validation errors leave database untouched
        data = _tool(app, url, "set_captions", name="inexistente", caption="x")
        assert not data["ok"] and "não encontrada" in str(data["error"]) and "sala" in str(data["error"])
        data = _tool(app, url, "set_captions", name="sala")
        assert not data["ok"] and "caption" in str(data["error"])

        # Batch list format and clearing caption
        data = _tool(app, url, "set_captions", captions=[{"name": "sala", "caption": ""}])
        assert data["updated"] == [{"name": "sala", "label": "Foto", "caption": ""}]
        assert db.get_caption("sala", project) == ""

        # Session check and undo restore initial captions
        data = _tool(app, url, "check")
        assert data["changed_captions"] == ["fachada", "sala"]
        assert data["problems"] == []
        assert "Legendas alteradas pela IA: fachada, sala" in str(data["summary"])

        restored = restore_backup(project)
        assert "legendas das fotos" in restored
        assert db.get_pic_infos(project)["sala"] == db.PicInfo("Legenda inicial", "Figura")
        assert db.get_pic_infos(project)["fachada"] == db.PicInfo("", "")
    finally:
        window.mcp_server.stop()
        window.close()


def test_photos_and_results(app, project: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtWidgets import QMessageBox

    from laudo.gui.main_window import MainWindow, TextDialog

    (project / "fotos").mkdir(exist_ok=True)
    Image.new("RGB", (12, 12)).save(project / "fotos" / "sala.png")
    window = MainWindow(project)
    try:
        data = _tool(app, window.mcp_server.url, "list_captions")
        assert data["captions"][0]["name"] == "sala" and data["captions"][0]["file"] == "fotos/sala.png"  # type: ignore[index]

        def wait() -> None:
            end = time.monotonic() + 10
            while window._busy and time.monotonic() < end:
                app.processEvents()
                time.sleep(0.01)
            app.processEvents()

        window._on_context()
        wait()
        dialog = window.findChildren(TextDialog)[0]
        assert "Fulano" in dialog.text.toPlainText()
        dialog.close()
        result = project / "laudo.docx"
        window._run_task("Gerar laudo", lambda: "pronto", after=lambda t: window._show_generated("x", t, result, False))
        wait()
        box = window.findChildren(QMessageBox)[-1]
        assert box.text() == "pronto" and "Abrir pasta" in [b.text() for b in box.buttons()]
        box.accept()
    finally:
        window.mcp_server.stop()
        window.close()


def test_scripts(app, project: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    """The agent writes and runs scripts, but each version only runs if the user agrees."""
    from PySide6.QtWidgets import QMessageBox

    from laudo import scripts
    from laudo.gui import main_window, project_editor

    ran: list[str] = []
    monkeypatch.setattr(scripts, "run_script", lambda p, name: (
        ran.append(name) or "pronto" if not scripts.needs_approval(p) else pytest.fail("não autorizado")))
    asked: list[str] = []
    answer = QMessageBox.StandardButton.Cancel
    monkeypatch.setattr(QMessageBox, "exec", lambda box: (asked.append(box.detailedText()), answer)[1])
    monkeypatch.setattr(project_editor.QFile, "moveToTrash", lambda _p: True)
    window = main_window.MainWindow(project)
    monkeypatch.setattr(window.ai_panel, "is_running", lambda: True)
    url = window.mcp_server.url
    try:
        ai._write_backup(project, ["intro.md"])
        assert _tool(app, url, "list_scripts") == {"ok": True, "approved": True, "scripts": []}
        assert "não encontrado" in str(_tool(app, url, "run_script", name="importar.py")["error"])
        assert "Informe name" in str(_tool(app, url, "run_script")["error"])
        for name in ("../fora.py", "intro.md", "interno/x.py"):
            result = _tool(app, url, "write_script", name=name, content="1")
            assert not result["ok"] and "Nome inválido" in str(result["error"])

        code = 'import util\n\nprint("a & b = 100%")\n'
        assert _tool(app, url, "write_script", name="importar.py", content=code)["approved"] is False
        assert (project / ".laudo/importar.py").read_text(encoding="utf-8") == code
        assert window.editor.current_text() == "importar.py" and window.editor.text_names() == ["fim.md", "intro.md"]
        assert window.editor.script_page.editor.toPlainText() == code
        assert _tool(app, url, "status")["scripts"] == ["importar.py"]
        assert _tool(app, url, "list_scripts")["scripts"] == [{"name": "importar.py", "content": code}]

        assert "não autorizou" in str(_tool(app, url, "run_script", name="importar.py")["error"])
        assert not ran and "a & b" in asked[0]
        answer = QMessageBox.StandardButton.Yes
        assert _tool(app, url, "run_script", name="importar.py") == {"ok": True, "result": "pronto"}
        _tool(app, url, "run_script", name="importar.py")  # the same version: not asked again
        assert len(ran) == 2 and len(asked) == 2
        _tool(app, url, "write_script", name="util.py", content="2")  # a module of it
        assert scripts.needs_approval(project)
        (project / ".laudo/util.py").write_text("3")  # not even when written without the server
        scripts.approve_content(scripts.content_digest(project) or "")
        (project / ".laudo/util.py").write_text("4")
        assert scripts.needs_approval(project)

        # what the user is writing is not replaced
        window.editor.open_text("util.py")
        window.editor.script_page.editor.insertPlainText("x = 1\n")
        assert "não salvas em util.py" in str(_tool(app, url, "write_script", name="util.py", content="5")["error"])
        assert _tool(app, url, "save")["saved"] == ["util.py"]
        assert _tool(app, url, "delete_script", name="util.py")["ok"] and not (project / ".laudo/util.py").exists()
        assert "não encontrado" in str(_tool(app, url, "delete_script", name="util.py")["error"])

        assert _tool(app, url, "check")["changed_scripts"] == ["importar.py"]
        assert restore_backup(project) == ["importar.py"] and not LauFile(project).read_scripts()
        assert (project / ".laudo/interno/conflitos/importar.py").read_text(encoding="utf-8") == code
    finally:
        monkeypatch.setattr(window.ai_panel, "is_running", lambda: False)
        window.mcp_server.stop()
        window.close()


def test_restore_scripts(project: Path) -> None:
    store = LauFile(project)
    store.update({"preprocess.py": b"# \xff\n"})
    ai._write_backup(project, ["intro.md"])
    store.update({"preprocess.py": "2", "util.py": "3"})
    assert ai.check_session(project).changed_scripts == ["preprocess.py", "util.py"]
    assert sorted(restore_backup(project)) == ["preprocess.py", "util.py"]
    assert store.read_scripts() == {"preprocess.py": b"# \xff\n"}
