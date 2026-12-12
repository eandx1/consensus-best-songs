"""Shared Playwright E2E fixtures and multi-year static test server for `site/`."""

from __future__ import annotations

from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
import re
import socket
import threading
from urllib.parse import urlsplit

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SITE_DIR = REPO_ROOT / "site"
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
        # Silence per-request console noise during test runs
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
def server_url() -> str:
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


@pytest.fixture(autouse=True)
def stub_external_cdn_requests(page) -> None:
    """Stub third-party CDN requests so E2E tests run fast and 100% offline."""
    page.route(
        "https://cdn.jsdelivr.net/**",
        lambda route: route.fulfill(
            status=200,
            content_type="application/javascript",
            body="/* stubbed lite-youtube CDN module for offline E2E */",
        ),
    )
