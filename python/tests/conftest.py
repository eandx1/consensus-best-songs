"""Root pytest configuration for unit, Playwright E2E, and Docker visual tests."""

from __future__ import annotations

import pytest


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
