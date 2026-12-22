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

_ROOT_SEGMENT = r"(?:api/|src/|shared/|node_modules/|@vite/|assets/|favicon(?:\.ico)?)"
_SLASH_AFTER_QUOTE = r"/(?!/)(?!cross-asset/)"

_ASSET_ATTR = re.compile(
    rf"""(?P<attr>href|src)\s*=\s*(?P<q>["']){_SLASH_AFTER_QUOTE}""",
    re.IGNORECASE,
)
_IMPORT_FROM = re.compile(
    rf"""(?P<prefix>from\s+|import\s+)(?P<q>["']){_SLASH_AFTER_QUOTE}""",
    re.IGNORECASE,
)
_QUOTED_ROOT = re.compile(
    rf"""(?P<q>["']){_SLASH_AFTER_QUOTE}(?P<root>{_ROOT_SEGMENT})""",
    re.IGNORECASE,
)
_CSS_URL = re.compile(
    rf"""(?P<lead>url\s*\(\s*)(?P<q>["']?){_SLASH_AFTER_QUOTE}(?P<root>{_ROOT_SEGMENT})""",
    re.IGNORECASE,
)

_REWRITE_JS_CSS = frozenset(
    {
        "text/css",
        "text/javascript",
        "application/javascript",
        "application/x-javascript",
    }
)

# Production RAM embed builds bake EMBED_BASE (e.g. "/cross-asset/"); rewriting again
# would double-prefix API URLs (/cross-asset/cross-asset/api/...) and break JSON parsing.
_BAKED_EMBED_BASE_MARKER = f'"{PUBLIC_PREFIX}/"'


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


def _rewrite_text_paths(text: str, prefix: str = PUBLIC_PREFIX) -> str:
    """Prefix RAM absolute paths so the dashboard proxy can serve them."""

    def attr_repl(match: re.Match[str]) -> str:
        return f'{match.group("attr")}={match.group("q")}{prefix}/'

    def import_repl(match: re.Match[str]) -> str:
        return f'{match.group("prefix")}{match.group("q")}{prefix}/'

    def quoted_repl(match: re.Match[str]) -> str:
        return f'{match.group("q")}{prefix}/{match.group("root")}'

    def css_url_repl(match: re.Match[str]) -> str:
        q = match.group("q") or '"'
        return f'{match.group("lead")}{q}{prefix}/{match.group("root")}'

    text = _ASSET_ATTR.sub(attr_repl, text)
    text = _IMPORT_FROM.sub(import_repl, text)
    text = _QUOTED_ROOT.sub(quoted_repl, text)
    text = _CSS_URL.sub(css_url_repl, text)
    return text


def rewrite_html_paths(body: bytes, prefix: str = PUBLIC_PREFIX) -> bytes:
    """Point RAM absolute asset URLs at the dashboard proxy prefix."""
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return body
    if "<html" not in text.lower() and "<!doctype" not in text.lower():
        return body
    return _rewrite_text_paths(text, prefix).encode("utf-8")


def rewrite_asset_paths(body: bytes, prefix: str = PUBLIC_PREFIX) -> bytes:
    """Rewrite absolute RAM paths in proxied JS/CSS (e.g. Vite dev modules)."""
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        return body
    if _BAKED_EMBED_BASE_MARKER in text:
        return body
    return _rewrite_text_paths(text, prefix).encode("utf-8")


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
    elif content_type in _REWRITE_JS_CSS:
        body = rewrite_asset_paths(body)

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