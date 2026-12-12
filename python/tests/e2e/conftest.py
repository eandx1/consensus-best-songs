"""Shared Playwright E2E fixtures and multi-year static test server for `site/`."""

from __future__ import annotations

from collections.abc import Iterator
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
import re
import socket
import threading
from urllib.parse import urlsplit

from playwright.sync_api import Page
import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SITE_DIR = REPO_ROOT / "site"
TEST_DATA_2026_PATH = Path(__file__).resolve().parent / "testdata" / "test_data_2026.json"
_YEAR_PATH_RE = re.compile(r"^/\d{4}/?$")


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--run-visual",
        action="store_true",
        default=False,
        help="Run visual regression tests (requires Linux Playwright Docker container)",
    )


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    if config.getoption("--run-visual"):
        return
    skip_visual = pytest.mark.skip(
        reason="Visual regression tests skipped (pass --run-visual inside Docker)"
    )
    for item in items:
        if "visual" in item.keywords:
            item.add_marker(skip_visual)


class SiteRequestHandler(SimpleHTTPRequestHandler):
    """Static handler serving `site/` with Vercel-matching `/` redirect and `/<year>/` rewrites."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, directory=str(SITE_DIR), **kwargs)

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def end_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        super().end_headers()

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        if parsed.path == "/":
            qs = f"?{parsed.query}" if parsed.query else ""
            self.send_response(307)
            self.send_header("Location", f"/2026/{qs}")
            self.end_headers()
            return

        if _YEAR_PATH_RE.match(parsed.path):
            qs = f"?{parsed.query}" if parsed.query else ""
            self.path = f"/index.html{qs}"

        super().do_GET()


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
def synthetic_data_bytes() -> bytes:
    """Raw UTF-8 bytes of the deterministic 30-song `test_data_2026.json` payload."""
    return TEST_DATA_2026_PATH.read_bytes()


@pytest.fixture(autouse=True)
def stub_external_cdn_requests(page: Page) -> None:
    """Stub third-party CDN requests so E2E tests run fast and 100% offline."""
    page.route(
        "https://cdn.jsdelivr.net/**",
        lambda route: route.fulfill(
            status=200,
            content_type="application/javascript",
            body="/* stubbed lite-youtube CDN module for offline E2E */",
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
    return page


def disable_animations(page: Page) -> None:
    """Disable CSS animations and transitions for deterministic UI & visual tests."""
    page.add_style_tag(
        content="""
        *, *::before, *::after {
            animation-duration: 0s !important;
            animation-delay: 0s !important;
            transition-duration: 0s !important;
            transition-delay: 0s !important;
            scroll-behavior: auto !important;
        }
        """
    )


def mask_video_embeds(page: Page) -> None:
    """Hide `lite-youtube` video boxes during visual snapshots so frames stay deterministic."""
    page.add_style_tag(
        content="""
        lite-youtube, .video-placeholder {
            visibility: hidden !important;
        }
        """
    )


def wait_for_fonts(page: Page) -> None:
    """Block until self-hosted WOFF2 fonts have finished loading."""
    page.evaluate("() => document.fonts.ready")
