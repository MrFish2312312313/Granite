"""Granite's local web server: the UI, its small JSON API, and the engine's OpenAI/Anthropic API under /v1."""
from __future__ import annotations

import http.client
import json
import mimetypes
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__, hardware, models, planner
from .downloads import Download
from .engine import Engine, EngineError
from .guard import Guard
from .paths import UI
from .settings import Settings

MAX_BODY = 64 << 20
LOCAL = re.compile(r"^(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$", re.I)
HOP = {"connection", "transfer-encoding", "keep-alive", "server", "date", "access-control-allow-origin"}


class Granite:
    def __init__(self):
        self.settings = Settings()
        self.engine = Engine()
        self.guard = Guard(self.engine, lambda: self.settings["guard"])
        self.download = Download()
        self.cpu = hardware.cpu()
        self._models: list[models.Model] = []
        self._scanned = 0.0
        self.server: ThreadingHTTPServer | None = None

    def models(self) -> list[models.Model]:
        if time.monotonic() - self._scanned > 5 or not self._scanned:
            self._models, self._scanned = models.scan([self.settings.models_dir]), time.monotonic()
        return self._models

    def find(self, path: str) -> models.Model:
        # only a listed file may be loaded: the path in a request is a key, not something to open
        m = next((m for m in self.models() if m.path == path), None)
        if m is None:
            raise ValueError("That model is not in the models folder.")
        return m

    def plan(self, path: str, changes: dict | None = None) -> planner.Plan:
        opt = self.settings.options()
        for k, v in (changes or {}).items():
            from .settings import check
            if hasattr(opt, k):
                setattr(opt, k, check(k, v))
        return planner.plan(self.find(path), hardware.main_gpu(), hardware.memory(), opt)

    def load(self, path: str) -> dict:
        model, card = self.find(path), hardware.main_gpu()
        plan = planner.plan(model, card, hardware.memory(), self.settings.options())
        if not plan.ok:
            raise EngineError(" ".join([plan.summary, *plan.notes]))
        self.guard.before_load(card.free_mib)
        self.engine.start(model, plan)
        self.settings.update({"last_model": path})
        return plan.view()

    def state(self) -> dict:
        cards, mem = hardware.gpus(), hardware.memory()
        card = hardware.main_gpu(cards)
        out = {"version": __version__, "t": time.time(), "gpu": card.view() if card else None, "ram": mem.view(), "cpu": self.cpu,
               "engine": self.engine.view(), "guard": {"on": self.settings["guard"], "events": list(self.guard.events)[:12]},
               "download": dict(self.download.status), "settings": self.settings.view(), "metrics": None}
        if self.engine.state in ("loading", "ready"):
            out["engine"]["rss_mib"] = self.engine.rss_mib()
            out["engine"]["vram_mib"] = self.guard.engine_vram(card.free_mib) if card else 0
            try:
                m = self.engine.request("GET", "/metrics", timeout=2)
                out["metrics"] = {k: m.get(k) for k in ("live", "requests", "best", "experts_map", "totals", "engine")}
            except (OSError, http.client.HTTPException, EngineError, ValueError):
                pass
        return out


def make_handler(app: Granite):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version, sys_version = "Granite", ""

        def log_message(self, *a):
            pass

        def _json(self, code: int, obj) -> None:
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _allowed(self) -> bool:
            """Only this machine's own pages and programs: a website must not reach the API through the browser."""
            host, origin = self.headers.get("Host", ""), self.headers.get("Origin")
            if LOCAL.match(host) and (not origin or origin.lower() == f"http://{host.lower()}"):
                return True
            self.close_connection = True
            self._json(403, {"error": {"message": "Granite only answers this computer."}})
            return False

        def _body(self) -> bytes | None:
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if not 0 <= n <= MAX_BODY:
                self.close_connection = True
                self._json(413, {"error": {"message": "request body too large"}})
                return None
            return self.rfile.read(n)

        def do_GET(self):
            if not self._allowed():
                return
            path = self.path.split("?")[0]
            if path == "/api/state":
                return self._json(200, app.state())
            if path == "/api/models":
                return self._json(200, {"models": [m.view() for m in app.models()], "folder": app.settings.models_dir,
                                        "catalog": models.CATALOG})
            if path == "/api/logs":
                return self._json(200, {"lines": list(app.engine.log)})
            if path.startswith("/v1/"):
                return self._proxy("GET", b"")
            self._static(path)

        def do_POST(self):
            if not self._allowed():
                return
            raw = self._body()
            if raw is None:
                return
            path = self.path.split("?")[0]
            if path.startswith("/v1/"):
                return self._proxy("POST", raw)
            if "json" not in self.headers.get("Content-Type", ""):
                return self._json(415, {"error": {"message": "send application/json"}})
            try:
                body = json.loads(raw or b"{}")
                if not isinstance(body, dict):
                    raise ValueError("expected a JSON object")
                self._json(200, self._act(path, body))
            except KeyError as e:
                self._json(400, {"error": {"message": f"missing {e}"}})
            except (ValueError, EngineError, OSError) as e:
                self._json(409 if isinstance(e, EngineError) else 400, {"error": {"message": str(e)}})

        def _act(self, path: str, body: dict):
            if path == "/api/load":
                return app.load(body["path"])
            if path == "/api/unload":
                app.engine.stop()
                return {"ok": True}
            if path == "/api/plan":
                return app.plan(body["path"], body.get("options")).view()
            if path == "/api/settings":
                out = app.settings.update(body)
                app._scanned = 0.0
                return out
            if path == "/api/download":
                app.download.start(body["id"], app.settings.models_dir)
                return {"ok": True}
            if path == "/api/download/cancel":
                app.download.cancel.set()
                return {"ok": True}
            if path == "/api/quit":
                threading.Thread(target=shutdown, args=(app,), daemon=True).start()
                return {"ok": True}
            raise ValueError("not found")

        def _static(self, path: str) -> None:
            f = (UI / (path.lstrip("/") or "index.html")).resolve()
            if not f.is_relative_to(UI.resolve()) or not f.is_file():
                return self._json(404, {"error": {"message": "not found"}})
            body = f.read_bytes()
            self.send_response(200)
            kind = {".js": "text/javascript", ".woff2": "font/woff2", ".svg": "image/svg+xml"}.get(f.suffix) \
                or mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            self.send_header("Content-Type", kind + ("; charset=utf-8" if kind.startswith("text/") else ""))
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(body)

        def _proxy(self, method: str, body: bytes) -> None:
            if app.engine.state != "ready":
                return self._json(503, {"error": {"type": "not_loaded", "message": "No model is loaded in Granite."}})
            c = http.client.HTTPConnection("127.0.0.1", app.engine.port, timeout=600)
            try:
                keep = {k: v for k, v in self.headers.items() if k.lower() in ("content-type", "accept", "authorization", "x-api-key", "anthropic-version")}
                c.request(method, self.path, body or None, keep)
                r = c.getresponse()
            except (OSError, http.client.HTTPException):
                c.close()
                return self._json(502, {"error": {"message": "the engine did not answer"}})
            self.close_connection = True            # the body's end is the connection's end: streams need no re-chunking
            try:
                self.send_response(r.status)
                for k, v in r.getheaders():
                    if k.lower() not in HOP:
                        self.send_header(k, v)
                self.send_header("Connection", "close")
                self.end_headers()
                while b := r.read1(65536):
                    self.wfile.write(b)
                    self.wfile.flush()
            except (OSError, http.client.HTTPException):
                pass                                # the client left: closing below cancels the request in the engine
            finally:
                if c.sock:
                    try:
                        c.sock.shutdown(2)
                    except OSError:
                        pass
                c.close()

    return Handler


def shutdown(app: Granite) -> None:
    app.guard.stopping.set()
    app.engine.stop()
    if app.server:
        app.server.shutdown()


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def handle_error(self, request, client_address):
        pass                                        # a browser closing a socket is not news


def create(port: int) -> Granite:
    app = Granite()
    app.server = Server(("127.0.0.1", port), make_handler(app))
    app.guard.start()
    return app
