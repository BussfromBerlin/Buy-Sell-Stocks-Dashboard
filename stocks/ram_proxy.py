"""Reverse proxy helpers for the Cross Asset Monitor (RAM) sidecar."""

from __future__ import annotations

import os
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen

DEFAULT_RAM_URL = "http://127.0.0.1:8787"
PUBLIC_PREFIX = "/cross-asset"

HOP_BY_HOP = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailers",
        "transfer-encoding",
        "upgrade",
    }
)

_ASSET_ATTR = re.compile(
    r"""(?P<attr>href|src)\s*=\s*(?P<q>["'])/(?!/)""",
    re.IGNORECASE,
)
_IMPORT_FROM = re.compile(
    r"""(?P<prefix>from\s+|import\s+)(?P<q>["'])/(?!/)""",
    re.IGNORECASE,
)


def ram_base_url() -> str:
    raw = os.environ.get("RISK_ASSET_MONITOR_URL", DEFAULT_RAM_URL).strip()
    if not raw:
        raw = DEFAULT_RAM_URL
    if not raw.startswith(("http://", "https://")):
        raw = f"http://{raw}"
    return raw.rstrip("/")


def upstream_path(request_path: str) -> str:
    """Map /cross-asset/... to the path RAM expects (always rooted at /)."""
    if request_path == PUBLIC_PREFIX:
        return "/"
    if request_path.startswith(PUBLIC_PREFIX + "/"):
        return request_path[len(PUBLIC_PREFIX) :] or "/"
    return request_path


def rewrite_html_paths(body: bytes, prefix: str = PUBLIC_PREFIX) -> bytes:
    """Point RAM absolute asset URLs at the dashboard proxy prefix."""
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return body
    if "<html" not in text.lower() and "<!doctype" not in text.lower():
        return body

    def attr_repl(match: re.Match[str]) -> str:
        return f'{match.group("attr")}={match.group("q")}{prefix}/'

    def import_repl(match: re.Match[str]) -> str:
        return f'{match.group("prefix")}{match.group("q")}{prefix}/'

    text = _ASSET_ATTR.sub(attr_repl, text)
    text = _IMPORT_FROM.sub(import_repl, text)
    return text.encode("utf-8")


def probe_ram(timeout: float = 2.5) -> bool:
    base = ram_base_url()
    url = f"{base}/api/health"
    try:
        with urlopen(Request(url, method="GET"), timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except (HTTPError, URLError, OSError, TimeoutError):
        return False


def fetch_upstream(
    request_path: str,
    query: str,
    *,
    timeout: float = 60.0,
) -> tuple[int, list[tuple[str, str]], bytes]:
    """GET upstream RAM; returns status, headers, body."""
    base = ram_base_url()
    path = upstream_path(request_path)
    target = urljoin(base + "/", path.lstrip("/"))
    if query:
        target = f"{target}?{query}"
    req = Request(target, method="GET", headers={"Accept-Encoding": "identity"})
    try:
        with urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200) or 200
            headers = [(k, v) for k, v in resp.headers.items()]
            body = resp.read()
    except HTTPError as exc:
        status = exc.code
        headers = [(k, v) for k, v in exc.headers.items()] if exc.headers else []
        body = exc.read() if exc.fp else exc.reason.encode()
    except (URLError, OSError, TimeoutError) as exc:
        raise ConnectionError(str(exc)) from exc

    content_type = ""
    for key, value in headers:
        if key.lower() == "content-type":
            content_type = value.split(";", 1)[0].strip().lower()
            break
    if content_type == "text/html":
        body = rewrite_html_paths(body)

    filtered: list[tuple[str, str]] = []
    for key, value in headers:
        lower = key.lower()
        if lower in HOP_BY_HOP:
            continue
        if lower == "content-length":
            continue
        filtered.append((key, value))
    return status, filtered, body


def health_payload(stocks_ready: bool) -> dict:
    base = ram_base_url()
    reachable = probe_ram()
    return {
        "ok": stocks_ready,
        "stocks": {"ready": stocks_ready, "port": 8765},
        "ram": {
            "reachable": reachable,
            "url": base,
            "proxyPrefix": PUBLIC_PREFIX,
            "tabQuery": "stocks|cross_asset|nash_mri|financial_warning",
        },
    }