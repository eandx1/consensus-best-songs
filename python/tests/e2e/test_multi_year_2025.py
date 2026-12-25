"""End-to-end tests for the 2025 edition (`/2025/`), multi-year switcher, fractional ranks, and source notes."""

from __future__ import annotations

import math
from pathlib import Path

from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Page, expect
import pytest

from consensus_songs.ranking import load_data_json, rank_songs

REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_2025_PATH = REPO_ROOT / "site" / "data" / "2025" / "data.json"


@pytest.mark.parametrize("curve_pos", [25.0, 75.0])
def test_2025_js_and_python_ranking_engine_1_to_1_parity(
    page: Page, server_url: str, curve_pos: float
) -> None:
    """Verify JS RankingEngine matches Python rank_songs across all 882 real 2025 songs."""
    payload = load_data_json(DATA_2025_PATH)
    py_ranked = rank_songs(payload, curve_position=curve_pos)

    page.goto(f"{server_url}/2025/?curve={int(curve_pos)}")
    page.wait_for_selector("article.song-card")

    js_ranked = page.evaluate(
        """() => STATE.songs.map((s) => ({
            id: s.id,
            rank: s.rank,
            rawScore: s.rawScore,
            normalizedScore: s.normalizedScore,
            activeListCount: s.activeListCount,
            minRank: s.minRank,
        }))"""
    )

    assert len(js_ranked) == len(py_ranked) == 882
    for py_item, js_item in zip(py_ranked, js_ranked, strict=True):
        assert js_item["id"] == py_item.song.id
        assert js_item["rank"] == py_item.rank
        assert js_item["activeListCount"] == py_item.active_list_count
        assert math.isclose(js_item["minRank"], py_item.min_rank, rel_tol=1e-12, abs_tol=1e-12)
        assert math.isclose(js_item["rawScore"], py_item.raw_score, rel_tol=1e-12, abs_tol=1e-12)
        assert math.isclose(
            js_item["normalizedScore"], py_item.normalized_score, rel_tol=1e-12, abs_tol=1e-12
        )


def test_2025_static_shell_meta_fractional_rank_npr_badges_and_notes(
    page: Page, server_url: str
) -> None:
    """Verify `/2025/` static meta tags, FADER `#6.7`, `NPR Top 125` pill + jump, and Tune/About notes."""
    resp = page.goto(f"{server_url}/2025/?n=all")
    assert resp is not None and resp.ok
    raw_html = resp.text()
    assert 'content="https://www.thestereorecord.com/2025/"' in raw_html
    assert 'content="The Stereo Record · Best Songs 2025"' in raw_html

    page.wait_for_selector("article.song-card")
    expect(page.locator("#site-year-pill")).to_have_text("2025")
    assert page.title() == "The Stereo Record · Best Songs 2025"

    # 1. Fractional published rank `#6.7` on Skrilla — "Doot Doot (6 7)"
    skrilla_card = page.locator("article.song-card").filter(has_text="Doot Doot (6 7)").first
    expect(skrilla_card).to_be_visible()
    fader_pill = skrilla_card.locator("button.source-pill[data-source='FADER']")
    assert fader_pill.inner_text().strip() == "FADER #6.7"

    skrilla_card.locator("[data-action='show-stats']").click()
    expect(page.locator("#modal-stats")).to_be_visible()
    expect(page.locator("#stats-content")).to_contain_text("#6.7")
    page.locator("#modal-stats .close-modal").first.click()

    fader_pill.click()
    expect(page.locator("#modal-reviews")).to_be_visible()
    expect(
        page.locator("#reviews-content article.review-entry[data-source='FADER'] .review-rank-badge")
    ).to_have_text("#6.7")
    page.locator("#modal-reviews .close-modal").first.click()

    # 2. Custom `card_name` + `badge_label` on `NPR Top 25` and `NPR Top 125` (no doubled "Top 125 Top 100")
    npr25_pill = page.locator("button.source-pill[data-source='NPR Top 25']").first
    assert npr25_pill.inner_text().strip() == "NPR Top 25"

    npr125_pill = page.locator("button.source-pill[data-source='NPR Top 125']").first
    assert npr125_pill.inner_text().strip() == "NPR Top 125"
    npr125_pill.click()
    expect(page.locator("#modal-reviews")).to_be_visible()
    expect(
        page.locator("#reviews-content article.review-entry[data-source='NPR Top 125']")
    ).to_be_visible()
    page.locator("#modal-reviews .close-modal").first.click()

    # 3. Per-source explanatory notes in Tune and About modals
    page.locator("#open-tune").click()
    expect(page.locator("#modal-tune")).to_be_visible()
    expect(page.locator("#tune-content")).to_contain_text("#6.7 placement for Skrilla")
    expect(page.locator("#tune-content")).to_contain_text("Remaining 100 tracks (#26–125)")
    expect(page.locator("#tune-content")).to_contain_text("Bundles two extra CMAT tracks")
    page.locator("#modal-tune .close-modal").first.click()

    page.locator("#hamburger-btn").click()
    page.locator("#open-about-menu").click()
    expect(page.locator("#modal-about")).to_be_visible()
    expect(page.locator("#ranked-sources-table")).to_contain_text("#6.7 placement for Skrilla")
    expect(page.locator("#unranked-sources-table")).to_contain_text("Remaining 100 tracks (#26–125)")
    page.locator("#modal-about .close-modal").first.click()


def test_hamburger_year_switcher_isolates_weights_and_passes_axe(
    page: Page, server_url: str
) -> None:
    """Switching years via `#hamburger-menu` resets year-specific URL params and passes WCAG AA."""
    page.set_viewport_size({"width": 393, "height": 852})
    page.goto(f"{server_url}/2026/?w_pitchfork=1.40")
    page.wait_for_selector("article.song-card")
    expect(page.locator("#open-tune-label")).to_have_text("Tuned")

    page.locator("#hamburger-btn").click()
    switcher = page.locator("#menu-year-switcher")
    expect(switcher).to_be_visible()

    # WCAG 2.1 AA check with hamburger menu & year switcher open
    axe_results = Axe().run(page)
    serious = [
        v
        for v in axe_results.response.get("violations", [])
        if v.get("impact") in ("critical", "serious")
    ]
    assert serious == [], f"WCAG AA violations with year switcher open: {serious}"

    pill_2026 = switcher.locator("a.menu-year-pill", has_text="2026")
    pill_2025 = switcher.locator("a.menu-year-pill", has_text="2025")
    expect(pill_2026).to_have_attribute("aria-current", "page")
    assert pill_2025.get_attribute("aria-current") is None

    # Navigate to 2025 -> clean URL & default 2025 Pitchfork weight (1.00, not 1.40)
    pill_2025.click()
    page.wait_for_selector("article.song-card")
    assert page.url.endswith("/2025/")
    expect(page.locator("#site-year-pill")).to_have_text("2025")
    expect(page.locator("#open-tune-label")).to_have_text("Tune")
    pf_weight_2025 = page.evaluate("() => STATE.config.sources['Pitchfork'].weight")
    assert math.isclose(pf_weight_2025, 1.0, abs_tol=1e-9)

    # Switch back to 2026
    page.locator("#hamburger-btn").click()
    expect(page.locator("#menu-year-switcher a.menu-year-pill", has_text="2025")).to_have_attribute(
        "aria-current", "page"
    )
    page.locator("#menu-year-switcher a.menu-year-pill", has_text="2026").click()
    page.wait_for_selector("article.song-card")
    assert page.url.endswith("/2026/")
    expect(page.locator("#site-year-pill")).to_have_text("2026")


def test_header_year_pill_switcher_has_no_chevron_and_passes_axe(
    page: Page, server_url: str
) -> None:
    """Clicking/touching `#site-year-pill` opens `#header-year-menu` without any dropdown arrow and passes axe."""
    page.set_viewport_size({"width": 393, "height": 852})
    page.goto(f"{server_url}/2026/")
    page.wait_for_selector("article.song-card")

    year_pill = page.locator("#site-year-pill")
    year_menu = page.locator("#header-year-menu")
    expect(year_pill).to_be_visible()
    expect(year_pill).to_have_text("2026")
    assert year_pill.locator("svg").count() == 0
    expect(year_pill).to_have_attribute("aria-expanded", "false")
    expect(year_menu).to_be_hidden()

    # Tap the year badge to open the edition popover
    year_pill.click()
    expect(year_pill).to_have_attribute("aria-expanded", "true")
    expect(year_menu).to_be_visible()

    axe_results = Axe().run(page)
    serious = [
        v
        for v in axe_results.response.get("violations", [])
        if v.get("impact") in ("critical", "serious")
    ]
    assert serious == [], f"WCAG AA violations with header year menu open: {serious}"

    # Escape closes the menu and restores focus to `#site-year-pill`
    page.keyboard.press("Escape")
    expect(year_menu).to_be_hidden()
    expect(year_pill).to_have_attribute("aria-expanded", "false")

    # Re-open and switch to 2025, then back to 2026
    year_pill.click()
    opt_2025 = year_menu.locator("a.header-year-option", has_text="2025")
    expect(year_menu.locator("a.header-year-option", has_text="2026")).to_have_attribute(
        "aria-current", "page"
    )
    opt_2025.click()
    page.wait_for_selector("article.song-card")
    assert page.url.endswith("/2025/")
    expect(page.locator("#site-year-pill")).to_have_text("2025")

    # Switching years while on Year in Data keeps the user on /<year>/year-in-data/
    page.locator("#hamburger-btn").click()
    page.locator("#open-year-data-menu").click()
    expect(page.locator("#year-data-view")).to_be_visible()
    assert page.url.endswith("/2025/year-in-data/")
    page.locator("#site-year-pill").click()
    year_menu.locator("a.header-year-option", has_text="2026").click()
    expect(page.locator("#year-data-view")).to_be_visible()
    assert page.url.endswith("/2026/year-in-data/")
    expect(page.locator("#year-data-title")).to_have_text("2026 year in data")

