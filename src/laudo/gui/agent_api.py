"""Local HTTP API that lets the AI agent drive the editor (open a text at a line, save, generate…).

The server listens on 127.0.0.1 on a free port, in a daemon thread. Every URL starts with a random
token (``http://127.0.0.1:<port>/<token>/<action>``), so only who read the session instructions can
call it. Parameters come from the query string and/or the body (JSON or form-encoded, as sent by
``curl --data-urlencode``). Each request is run on the Qt thread by the handler registered for its
action; the handler answers through ``reply`` right away or later (tasks in the background), and
the HTTP thread waits for that answer. Responses are JSON: ``{"ok": true, ...}`` or
``{"ok": false, "error": "..."}``.
"""

import json
import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

from PySide6.QtCore import QObject, Qt, Signal

JsonDict = dict[str, object]
Reply = Callable[[JsonDict], None]
Handler = Callable[[dict[str, str], Reply], None]

REQUEST_TIMEOUT = 15 * 60  # generating a big laudo (with PDF) can take a while


@dataclass
class _Job:
    method: str
    action: str
    params: dict[str, str]
    done: threading.Event = field(default_factory=threading.Event)
    result: JsonDict = field(default_factory=dict)

    def reply(self, result: JsonDict) -> None:
        if not self.done.is_set():
            self.result = result
            self.done.set()


class AgentApi(QObject):
    _requested = Signal(object)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.token = secrets.token_urlsafe(16)
        self._handlers: dict[str, dict[str, Handler]] = {}
        self._server: ThreadingHTTPServer | None = None
        self._requested.connect(self._dispatch, Qt.ConnectionType.QueuedConnection)

    def add(self, action: str, method: str, handler: Handler) -> None:
        """Register ``handler`` for ``METHOD /<token>/<action>``."""
        self._handlers.setdefault(action, {})[method.upper()] = handler

    @property
    def base_url(self) -> str:
        """``http://127.0.0.1:<port>/<token>`` (starts the server on first use)."""
        server = self.start()
        return f"http://127.0.0.1:{server.server_address[1]}/{self.token}"

    def start(self) -> ThreadingHTTPServer:
        if self._server is None:
            self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler_class())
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
        handler = self._handlers[job.action][job.method]
        try:
            handler(job.params, job.reply)
        except Exception as e:  # noqa: BLE001 - the agent gets the error, the window keeps running
            job.reply({"ok": False, "error": str(e) or type(e).__name__})

    # ------------------------------------------------------------ HTTP thread
    def _run(self, method: str, action: str, params: dict[str, str]) -> tuple[int, JsonDict]:
        methods = self._handlers.get(action)
        if methods is None:
            return 404, {"ok": False, "error": f"ação desconhecida: {action}", "acoes": sorted(self._handlers)}
        if method not in methods:
            allowed = "/".join(methods)
            return 405, {"ok": False, "error": f"use {allowed} em /{action}"}
        job = _Job(method, action, params)
        self._requested.emit(job)
        if not job.done.wait(REQUEST_TIMEOUT):
            return 504, {"ok": False, "error": "o editor não respondeu a tempo"}
        return (200 if job.result.get("ok", True) else 400), job.result

    def _handler_class(self) -> type[BaseHTTPRequestHandler]:
        api = self

        class _RequestHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - silence stderr
                pass

            def _handle(self, method: str) -> None:
                url = urlsplit(self.path)
                parts = [p for p in url.path.split("/") if p]
                if len(parts) != 2 or not secrets.compare_digest(parts[0], api.token):
                    self._send(403, {"ok": False, "error": "token inválido"})
                    return
                params = dict(parse_qsl(url.query, keep_blank_values=True))
                try:
                    params.update(self._body())
                except ValueError as e:
                    self._send(400, {"ok": False, "error": f"corpo inválido: {e}"})
                    return
                self._send(*api._run(method, parts[1], params))

            def _body(self) -> dict[str, str]:
                length = int(self.headers.get("Content-Length") or 0)
                if not length:
                    return {}
                raw = self.rfile.read(length).decode("utf-8")
                if "json" in (self.headers.get("Content-Type") or "") or raw.lstrip().startswith("{"):
                    data = json.loads(raw)
                    if not isinstance(data, dict):
                        raise ValueError("esperado um objeto JSON")
                    return {str(k): "" if v is None else v if isinstance(v, str) else json.dumps(v) for k, v in data.items()}
                return dict(parse_qsl(raw, keep_blank_values=True))

            def _send(self, status: int, data: JsonDict) -> None:
                body = json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802 - http.server's name
                self._handle("GET")

            def do_POST(self) -> None:  # noqa: N802
                self._handle("POST")

        return _RequestHandler


def flag(params: dict[str, str], name: str) -> bool:
    """A boolean parameter: true/1/sim/yes (anything else is false)."""
    return params.get(name, "").strip().lower() in ("1", "true", "sim", "yes", "s", "y")
