"""Shared Playwright E2E fixtures and multi-year static test server for `site/`."""

from __future__ import annotations

import json
import re
import socket
import threading
from collections.abc import Iterator
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Page

REPO_ROOT = Path(__file__).resolve().parents[3]
SITE_DIR = REPO_ROOT / "site"
TEST_DATA_2026_PATH = Path(__file__).resolve().parent / "testdata" / "test_data_2026.json"
_YEAR_PATH_RE = re.compile(r"^/\d{4}/?$")
_YEAR_IN_DATA_PATH_RE = re.compile(r"^/(\d{4})/year-in-data/?$")


def _load_vercel_global_headers() -> list[tuple[str, str]]:
    vercel_cfg = json.loads((REPO_ROOT / "vercel.json").read_text(encoding="utf-8"))
    for block in vercel_cfg.get("headers", []):
        if block.get("source") == "/(.*)":
            return [(h["key"], h["value"]) for h in block.get("headers", [])]
    return []


_VERCEL_GLOBAL_HEADERS = _load_vercel_global_headers()


class SiteRequestHandler(SimpleHTTPRequestHandler):
    """Static handler serving `site/` with Vercel-matching `/` redirect, `/<year>/` rewrites, and security headers."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, directory=str(SITE_DIR), **kwargs)

    def log_message(self, format: str, *args) -> None:
        return

    def end_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        for key, value in _VERCEL_GLOBAL_HEADERS:
            self.send_header(key, value)
        super().end_headers()

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        if parsed.path == "/":
            qs = f"?{parsed.query}" if parsed.query else ""
            self.send_response(307)
            self.send_header("Location", f"/2026/{qs}")
            self.end_headers()
            return

        yd_match = _YEAR_IN_DATA_PATH_RE.match(parsed.path)
        if yd_match:
            year_seg = yd_match.group(1)
            qs = f"?{parsed.query}" if parsed.query else ""
            if (SITE_DIR / year_seg / "year-in-data" / "index.html").is_file():
                self.path = f"/{year_seg}/year-in-data/index.html{qs}"
            elif (SITE_DIR / year_seg / "index.html").is_file():
                self.path = f"/{year_seg}/index.html{qs}"
            else:
                self.path = f"/index.html{qs}"
        elif _YEAR_PATH_RE.match(parsed.path):
            year_seg = parsed.path.strip("/")
            qs = f"?{parsed.query}" if parsed.query else ""
            if (SITE_DIR / year_seg / "index.html").is_file():
                self.path = f"/{year_seg}/index.html{qs}"
            else:
                self.path = f"/index.html{qs}"

        super().do_GET()


@pytest.fixture(scope="session")
def base_url(pytestconfig: pytest.Config) -> str | None:
    """Override pytest-playwright's _BaseUrlFallback instance-method fixture to avoid PytestRemovedIn10Warning."""
    return pytestconfig.getoption("--base-url") or pytestconfig.getini("base_url") or None


@pytest.fixture(scope="session")
def server_url() -> Iterator[str]:
    """Start a background HTTP server serving `site/` on an ephemeral localhost port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    httpd = HTTPServer(("127.0.0.1", port), SiteRequestHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        httpd.shutdown()


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args: dict) -> dict:
    """Default Playwright contexts to dark OS color-scheme; light-mode tests emulate `light` explicitly."""
    return {**browser_context_args, "color_scheme": "dark"}


@pytest.fixture(scope="session")
def synthetic_data_bytes() -> bytes:
    """Raw UTF-8 bytes of the deterministic 30-song `test_data_2026.json` payload."""
    return TEST_DATA_2026_PATH.read_bytes()


_TINY_1X1_GIF = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!"
    b"\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
)


@pytest.fixture(autouse=True)
def stub_external_cdn_requests(page: Page) -> None:
    """Stub external YouTube thumbnail & nocookie embed requests so E2E tests run fast and 100% offline."""
    page.route(
        "https://i.ytimg.com/**",
        lambda route: route.fulfill(
            status=200,
            content_type="image/gif",
            body=_TINY_1X1_GIF,
        ),
    )
    page.route(
        "https://www.youtube-nocookie.com/**",
        lambda route: route.fulfill(
            status=200,
            content_type="text/html",
            body="<!doctype html><title>stubbed youtube-nocookie embed</title>",
        ),
    )


@pytest.fixture
def synthetic_page(page: Page, synthetic_data_bytes: bytes) -> Page:
    """Page fixture that serves deterministic `test_data_2026.json` for `/data/2026/data.json`."""
    page.route(
        "**/data/2026/data.json",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=synthetic_data_bytes,
        ),
    )
    page.route(
        "**/data/2026/cross_year.json",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=(
                b'{"year":2026,"prior_year":2025,"songs":[{"song_id":"USRC12600008",'
                b'"prior_citations":[{"source_key":"Pitchfork","effective_rank":4.0,'
                b'"weight":1.0,"badge":"Pitchfork #4"}]}]}'
            ),
        ),
    )
    return page


def disable_animations(page: Page) -> None:
    """Disable CSS animations and transitions for deterministic UI & visual tests."""
    page.add_style_tag(
        content="""
        *, *::before, *::after, dialog::backdrop, dialog[open]::backdrop {
            animation: none !important;
            animation-duration: 0s !important;
            animation-delay: 0s !important;
            transition: none !important;
            transition-duration: 0s !important;
            transition-delay: 0s !important;
            scroll-behavior: auto !important;
        }
        """
    )


def mask_video_embeds(page: Page) -> None:
    """Hide video embed frames during visual snapshots so frames stay deterministic."""
    page.add_style_tag(
        content="""
        button.video-preview, button.video-preview::after, .video-placeholder, #mini-player-frame-wrap {
            visibility: hidden !important;
        }
        """
    )


def wait_for_fonts(page: Page) -> None:
    """Block until self-hosted WOFF2 fonts have finished loading."""
    page.evaluate("() => document.fonts.ready")
