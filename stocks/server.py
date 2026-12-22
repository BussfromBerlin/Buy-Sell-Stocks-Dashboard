"""Stocks server. Listens on every interface. Prices load at startup and on Refresh."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from stocks.dashboard import build
from stocks.ram_proxy import PUBLIC_PREFIX, fetch_upstream, health_payload

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "static" / "index.html"
HOST = "0.0.0.0"
PORT = 8765
PAGES = ("/", "/index.html", "/stocks", "/stocks/")


class State:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.ready = False
        self.busy = False
        self.error: str | None = None
        self.phase = "starting"
        self.done = 0
        self.total = 0
        self.detail = ""
        self.payload: dict | None = None

    def set_progress(self, phase: str, done: int, total: int, detail: str) -> None:
        with self.lock:
            self.phase = phase
            self.done = done
            self.total = total
            self.detail = detail

    def status(self) -> dict:
        with self.lock:
            return {
                "ready": self.ready,
                "busy": self.busy,
                "error": self.error,
                "phase": self.phase,
                "done": self.done,
                "total": self.total,
                "detail": self.detail,
            }


STATE = State()


def _build(refresh: bool = False, claimed: bool = False) -> None:
    with STATE.lock:
        if STATE.busy and not claimed:
            return
        STATE.busy = True
        STATE.error = None
        STATE.phase = "prices"
        STATE.done = 0
        STATE.total = 0
        STATE.detail = "refresh" if refresh else ""
    try:
        payload = build(STATE.set_progress, refresh=refresh)
        with STATE.lock:
            STATE.payload = payload
            STATE.ready = True
            STATE.busy = False
            STATE.phase = "ready"
    except Exception as exc:
        with STATE.lock:
            STATE.busy = False
            STATE.error = str(exc)
            STATE.phase = "error"
            STATE.ready = STATE.payload is not None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_proxy(self, code: int, headers: list[tuple[str, str]], body: bytes) -> None:
        self.send_response(code)
        self.send_header("Cache-Control", "no-store")
        for key, value in headers:
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _proxy_ram(self, path: str, query: str) -> None:
        try:
            status, headers, body = fetch_upstream(path, query)
        except ConnectionError as exc:
            msg = (
                f"Cross Asset Monitor is not reachable at the configured URL ({exc}). "
                "Start RAM: cd ../Dash1/risk-asset-monitor && npm run dev "
                "(or bash scripts/run-with-ram.sh from this repo)."
            )
            self._send(502, msg.encode(), "text/plain; charset=utf-8")
            return
        self._send_proxy(status, headers, body)

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]
        if path != "/api/refresh":
            self._send(404, b"Not found", "text/plain; charset=utf-8")
            return
        with STATE.lock:
            if STATE.busy:
                self._send(202, json.dumps(STATE.status()).encode(), "application/json")
                return
            STATE.busy = True
            STATE.phase = "prices"
            STATE.done = 0
            STATE.total = 0
            STATE.detail = "refresh"
        threading.Thread(target=_build, kwargs={"refresh": True, "claimed": True}, daemon=True).start()
        self._send(202, json.dumps(STATE.status()).encode(), "application/json")

    def do_GET(self) -> None:
        split = urlsplit(self.path)
        path = split.path
        query = split.query
        if path in PAGES:
            self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            return
        if path == "/api/health":
            with STATE.lock:
                ready = STATE.ready
            body = json.dumps(health_payload(ready)).encode()
            self._send(200, body, "application/json")
            return
        if path == "/api/status":
            body = json.dumps(STATE.status()).encode()
            self._send(200, body, "application/json")
            return
        if path in ("/api/dashboard", "/api/indicators"):
            with STATE.lock:
                ready = STATE.ready
                error = STATE.error
                payload = STATE.payload
            if error and not ready:
                self._send(500, json.dumps({"error": error}).encode(), "application/json")
                return
            if not ready:
                self._send(202, json.dumps(STATE.status()).encode(), "application/json")
                return
            if path == "/api/indicators":
                body = json.dumps(payload.get("indicatorAnalytics", {})).encode()
            else:
                body = json.dumps(payload).encode()
            self._send(200, body, "application/json")
            return
        if path == PUBLIC_PREFIX or path.startswith(PUBLIC_PREFIX + "/"):
            self._proxy_ram(path, query)
            return
        if path == "/favicon.ico":
            self._send(204, b"", "image/x-icon")
            return
        self._send(404, b"Not found", "text/plain; charset=utf-8")


def main() -> None:
    threading.Thread(target=_build, daemon=True).start()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Stocks http://{HOST}:{PORT}/stocks", flush=True)
    print(f"RAM proxy {PUBLIC_PREFIX}/ -> {health_payload(False)['ram']['url']}", flush=True)
    server.serve_forever()