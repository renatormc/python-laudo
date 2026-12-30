"""MCP server of the window: the tools the AI agent calls to drive the editor (open a text at a line,
save, generate, edit captions and scripts…).

It speaks the Streamable HTTP transport of the Model Context Protocol, the simplest form of it: the
client POSTs one JSON-RPC message to ``http://127.0.0.1:<port>/<token>/mcp`` and gets the answer as
``application/json`` (no SSE stream, no sessions). The server listens on 127.0.0.1 on a free port, in
a daemon thread; the random token in the URL means only the agent started by the window (whose
configuration has it) can call it. ``ai.prepare_session`` gives the URL to the agent.

Each ``tools/call`` runs on the Qt thread with the handler registered for the tool; the handler
answers through ``reply`` right away or later (tasks in the background), and the HTTP thread waits
for that answer. Handlers get the arguments as text (``dict[str, str]``: booleans become ``"1"``/``""``,
objects and lists JSON) and reply ``{"ok": True, ...}`` or ``{"ok": False, "error": "..."}``; the
agent receives that JSON as the tool result, flagged with ``isError`` when not ok.
"""

import json
import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, Qt, Signal

from .. import __version__

JsonDict = dict[str, object]
Reply = Callable[[JsonDict], None]
Handler = Callable[[dict[str, str], Reply], None]

SERVER_NAME = "laudo"
REQUEST_TIMEOUT = 15 * 60  # generating a big laudo (with PDF) can take a while
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")  # newest first
INSTRUCTIONS = (
    "Ferramentas da janela do programa laudo, em que o perito acompanha a sessão: mostrar textos, "
    "salvar, gerar o laudo, legendas das fotos e scripts em Python. Siga as regras do arquivo de instruções da sessão."
)

# JSON-RPC error codes
_PARSE_ERROR = -32700
_INVALID_REQUEST = -32600
_METHOD_NOT_FOUND = -32601
_INVALID_PARAMS = -32602


@dataclass
class Tool:
    name: str
    description: str
    handler: Handler
    properties: dict[str, JsonDict] = field(default_factory=dict)
    required: list[str] = field(default_factory=list)

    def schema(self) -> JsonDict:
        input_schema: JsonDict = {"type": "object", "properties": self.properties}
        if self.required:
            input_schema["required"] = self.required
        return {"name": self.name, "description": self.description, "inputSchema": input_schema}


@dataclass
class _Job:
    tool: str
    params: dict[str, str]
    done: threading.Event = field(default_factory=threading.Event)
    result: JsonDict = field(default_factory=dict)

    def reply(self, result: JsonDict) -> None:
        if not self.done.is_set():
            self.result = result
            self.done.set()


def _text_params(arguments: dict[str, object]) -> dict[str, str]:
    """The tool arguments as the handlers read them."""
    params: dict[str, str] = {}
    for key, value in arguments.items():
        if value is None:
            continue
        if isinstance(value, bool):
            params[key] = "1" if value else ""
        elif isinstance(value, str):
            params[key] = value
        elif isinstance(value, (int, float)):
            params[key] = str(value)
        else:
            params[key] = json.dumps(value, ensure_ascii=False)
    return params


def tool_result(result: JsonDict) -> JsonDict:
    """A handler's reply as the result of ``tools/call``."""
    ok = bool(result.get("ok", True))
    data = {k: v for k, v in result.items() if k != "ok"}
    if not ok:
        text = str(data.get("error") or "erro")
    elif list(data) == ["result"] and isinstance(data["result"], str):
        text = data["result"]
    else:
        text = json.dumps(data, ensure_ascii=False, indent=1) if data else "ok"
    return {"content": [{"type": "text", "text": text}], "isError": not ok}


class McpServer(QObject):
    _requested = Signal(object)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.token = secrets.token_urlsafe(16)
        self._tools: dict[str, Tool] = {}
        self._server: ThreadingHTTPServer | None = None
        self._requested.connect(self._dispatch, Qt.ConnectionType.QueuedConnection)

    def add(
        self, name: str, description: str, handler: Handler,
        properties: dict[str, JsonDict] | None = None, required: list[str] | None = None,
    ) -> None:
        """Register the tool ``name``; ``properties`` are the JSON Schema of its arguments."""
        self._tools[name] = Tool(name, description, handler, properties or {}, required or [])

    def tool_names(self) -> list[str]:
        return list(self._tools)

    @property
    def url(self) -> str:
        """``http://127.0.0.1:<port>/<token>/mcp`` (starts the server on first use)."""
        server = self.start()
        return f"http://127.0.0.1:{server.server_address[1]}/{self.token}/mcp"

    def start(self) -> ThreadingHTTPServer:
        if self._server is None:
            self._server = _Server(("127.0.0.1", 0), self._handler_class())
            self._server.daemon_threads = True
            threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self._server

    def stop(self) -> None:
        server, self._server = self._server, None
        if server is not None:
            server.shutdown()
            server.server_close()

    # ------------------------------------------------------------ Qt thread
    def _dispatch(self, job: _Job) -> None:
        try:
            self._tools[job.tool].handler(job.params, job.reply)
        except Exception as e:  # noqa: BLE001 - the agent gets the error, the window keeps running
            job.reply({"ok": False, "error": str(e) or type(e).__name__})

    # ------------------------------------------------------------ HTTP thread
    def call_tool(self, name: str, arguments: dict[str, object]) -> JsonDict:
        """Run the tool on the Qt thread and wait for its reply (the handler's JSON)."""
        job = _Job(name, _text_params(arguments))
        self._requested.emit(job)
        if not job.done.wait(REQUEST_TIMEOUT):
            return {"ok": False, "error": "o editor não respondeu a tempo"}
        return job.result

    def handle_message(self, message: object) -> JsonDict | None:
        """Answer one JSON-RPC message; ``None`` for notifications and responses."""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return _error(None, _INVALID_REQUEST, "esperada uma mensagem JSON-RPC 2.0")
        if "method" not in message:
            return None  # a response to a request of ours: there are none
        msg_id = message.get("id")
        if msg_id is None:
            return None  # notification (notifications/initialized, cancelled…)
        method = message["method"]
        params = message.get("params") or {}
        if not isinstance(params, dict):
            return _error(msg_id, _INVALID_PARAMS, "params deve ser um objeto")
        if method == "initialize":
            requested = params.get("protocolVersion")
            version = requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
            return _result(msg_id, {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "title": "Editor do laudo", "version": __version__},
                "instructions": INSTRUCTIONS,
            })
        if method == "ping":
            return _result(msg_id, {})
        if method == "tools/list":
            return _result(msg_id, {"tools": [t.schema() for t in self._tools.values()]})
        if method == "tools/call":
            name = params.get("name")
            arguments = params.get("arguments") or {}
            if not isinstance(name, str) or name not in self._tools:
                return _error(msg_id, _INVALID_PARAMS, f"ferramenta desconhecida: {name}. Disponíveis: {', '.join(self._tools)}")
            if not isinstance(arguments, dict):
                return _error(msg_id, _INVALID_PARAMS, "arguments deve ser um objeto")
            return _result(msg_id, tool_result(self.call_tool(name, arguments)))
        return _error(msg_id, _METHOD_NOT_FOUND, f"método não suportado: {method}")

    def _handler_class(self) -> type[BaseHTTPRequestHandler]:
        server = self

        class _RequestHandler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - silence stderr
                pass

            def _authorized(self) -> bool:
                parts = [p for p in urlsplit(self.path).path.split("/") if p]
                if len(parts) == 2 and parts[1] == "mcp" and secrets.compare_digest(parts[0], server.token):
                    return True
                self._send(404, b"")
                return False

            def do_POST(self) -> None:  # noqa: N802 - http.server's name
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                if not self._authorized():
                    return
                try:
                    message = json.loads(raw.decode("utf-8"))
                except ValueError as e:
                    self._send_json(400, _error(None, _PARSE_ERROR, f"JSON inválido: {e}"))
                    return
                if isinstance(message, list):  # batch (protocol 2025-03-26)
                    answers = [a for a in map(server.handle_message, message) if a is not None]
                    if answers:
                        self._send_json(200, answers)
                    else:
                        self._send(202, b"")
                    return
                answer = server.handle_message(message)
                if answer is None:
                    self._send(202, b"")
                else:
                    self._send_json(200, answer)

            def do_GET(self) -> None:  # noqa: N802 - no stream of server messages
                if self._authorized():
                    self._send(405, b"", {"Allow": "POST"})

            def do_DELETE(self) -> None:  # noqa: N802 - there are no sessions to end
                if self._authorized():
                    self._send(405, b"", {"Allow": "POST"})

            def _send_json(self, status: int, data: object) -> None:
                body = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self._send(status, body, {"Content-Type": "application/json; charset=utf-8"})

            def _send(self, status: int, body: bytes, headers: dict[str, str] | None = None) -> None:
                self.send_response(status)
                for key, value in (headers or {}).items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if body:
                    self.wfile.write(body)

        return _RequestHandler


class _Server(ThreadingHTTPServer):
    def handle_error(self, request: object, client_address: object) -> None:
        """Clients close their keep-alive connections at will: nothing to report (and no stderr in pythonw)."""


def _result(msg_id: object, result: JsonDict) -> JsonDict:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _error(msg_id: object, code: int, message: str) -> JsonDict:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def flag(params: dict[str, str], name: str) -> bool:
    """A boolean parameter: true/1/sim/yes (anything else is false)."""
    return params.get(name, "").strip().lower() in ("1", "true", "sim", "yes", "s", "y")
