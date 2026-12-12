"""Strict 1:1 Python <-> JavaScript ranking parity, URL state round-trip, and WCAG AA checks."""

from __future__ import annotations

import math
from pathlib import Path

from axe_playwright_python.sync_playwright import Axe
import pytest

from consensus_songs.ranking import curve_weight, load_data_json, rank_songs

REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_2026_PATH = REPO_ROOT / "site" / "data" / "2026" / "data.json"


@pytest.mark.parametrize("curve_pos", [0.0, 15.0, 30.0, 45.0, 60.0, 75.0, 90.0, 100.0])
def test_js_and_python_ranking_engine_1_to_1_parity_across_curve(
    page, server_url: str, curve_pos: float
) -> None:
    """Verify JS RankingEngine matches Python rank_songs across all 984 real 2026 songs."""
    payload = load_data_json(DATA_2026_PATH)
    py_ranked = rank_songs(payload, curve_position=curve_pos)

    page.goto(f"{server_url}/2026/?curve={int(curve_pos)}")
    page.wait_for_selector(".song-card")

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

    assert len(js_ranked) == len(py_ranked)
    for py_item, js_item in zip(py_ranked, js_ranked, strict=True):
        assert js_item["id"] == py_item.song.id
        assert js_item["rank"] == py_item.rank
        assert js_item["activeListCount"] == py_item.active_list_count
        assert math.isclose(js_item["minRank"], py_item.min_rank, rel_tol=1e-12, abs_tol=1e-12)
        assert math.isclose(js_item["rawScore"], py_item.raw_score, rel_tol=1e-12, abs_tol=1e-12)
        assert math.isclose(
            js_item["normalizedScore"], py_item.normalized_score, rel_tol=1e-12, abs_tol=1e-12
        )


def test_js_and_python_parity_with_custom_weights_hybrid_shadow_ranks_and_min_sources(
    page, server_url: str
) -> None:
    """Verify zero-weight exclusion, hybrid Guardian shadow_rank override, and min_sources filter."""
    payload = load_data_json(DATA_2026_PATH)
    custom_weights = {"Pitchfork": 0.0, "HNHH": 1.45, "Rolling Stone": 1.25}
    custom_shadows = {"Guardian": 6.5, "AP": 18.2}

    py_ranked = rank_songs(
        payload,
        curve_position=68.0,
        min_sources=2,
        source_weights=custom_weights,
        shadow_ranks=custom_shadows,
    )

    query = "curve=68&min_sources=2&w_pitchfork=0.00&w_hnhh=1.45&w_rolling_stone=1.25&sr_guardian=6.5&sr_ap=18.2"
    page.goto(f"{server_url}/2026/?{query}")
    page.wait_for_selector(".song-card")

    assert "tuned" in (page.locator("#open-tune").get_attribute("class") or "")
    assert page.locator("#open-tune-label").inner_text() == "Tuned"

    js_ranked = page.evaluate(
        """() => STATE.songs.map((s) => ({
            id: s.id,
            rank: s.rank,
            rawScore: s.rawScore,
            normalizedScore: s.normalizedScore,
            activeListCount: s.activeListCount,
        }))"""
    )

    assert len(js_ranked) == len(py_ranked)
    for py_item, js_item in zip(py_ranked, js_ranked, strict=True):
        assert js_item["id"] == py_item.song.id
        assert js_item["rank"] == py_item.rank
        assert js_item["activeListCount"] == py_item.active_list_count
        assert math.isclose(js_item["rawScore"], py_item.raw_score, rel_tol=1e-12, abs_tol=1e-12)
        assert math.isclose(
            js_item["normalizedScore"], py_item.normalized_score, rel_tol=1e-12, abs_tol=1e-12
        )

    # Also spot-check curveWeight directly across boundary points
    for r in [1.0, 2.0, 5.5, 10.0, 15.5, 50.0, 200.0]:
        for t in [0.0, 30.0, 45.0, 60.0, 75.0, 100.0]:
            js_w = page.evaluate("([r, t]) => window.RankingEngine.curveWeight(r, t)", [r, t])
            assert math.isclose(js_w, curve_weight(r, t), rel_tol=1e-12, abs_tol=1e-12)


def test_root_redirect_live_tune_bar_modals_and_wcag_accessibility(
    page, server_url: str
) -> None:
    """Verify `/` -> `/2026/` routing, Minimize -> Live-Tune Bar, modals, and 0 critical/serious axe issues."""
    page.goto(f"{server_url}/")
    page.wait_for_selector(".song-card")
    assert "/2026/" in page.url
    assert page.locator(".song-card").count() == 25

    axe = Axe()
    results_main = axe.run(page)
    serious_main = [
        v for v in results_main.response.get("violations", [])
        if v.get("impact") in ("critical", "serious")
    ]
    assert serious_main == [], f"Main view axe violations: {serious_main}"

    # Open Tune modal -> check hybrid Guardian shadow rank slider exists -> Minimize to Live-Tune Bar
    page.locator("#open-tune").click()
    assert page.locator("#modal-tune").get_attribute("open") is not None
    assert page.locator("#setting-source_shadow-guardian").count() == 1

    results_tune = axe.run(page)
    serious_tune = [
        v for v in results_tune.response.get("violations", [])
        if v.get("impact") in ("critical", "serious")
    ]
    assert serious_tune == [], f"Tune modal axe violations: {serious_tune}"

    page.locator("#modal-tune [data-action='minimize-tune']").first.click()
    assert page.locator("#live-tune-bar").is_visible()

    results_live = axe.run(page)
    assert [
        v for v in results_live.response.get("violations", [])
        if v.get("impact") in ("critical", "serious")
    ] == []

    # Snap to Conviction (75) from the Minimized Live-Tune Bar and confirm URL updates sparsely
    page.locator("#live-tune-bar [data-action='snap-curve'][data-curve='75']").click()
    page.wait_for_timeout(200)
    assert "curve=75" in page.url

    # Open Reviews and Ranking Details on #1 song and verify additive breakdown + axe
    first_card = page.locator(".song-card").first
    first_card.locator("[data-action='show-stats']").click()
    assert page.locator("#modal-stats").get_attribute("open") is not None
    assert "1.0000" in page.locator("#stats-content").inner_text()
    assert [
        v for v in axe.run(page).response.get("violations", [])
        if v.get("impact") in ("critical", "serious")
    ] == []
    page.locator("#modal-stats .close-modal").first.click()

    first_card.locator("[data-action='show-reviews']").click()
    assert page.locator("#modal-reviews").get_attribute("open") is not None
    assert page.locator("#reviews-content article.review-entry").count() >= 10
    assert [
        v for v in axe.run(page).response.get("violations", [])
        if v.get("impact") in ("critical", "serious")
    ] == []
    page.locator("#modal-reviews .close-modal").first.click()

    # Check YouTube, Download, and About modals via hamburger menu
    for menu_id, modal_id in [
        ("#open-youtube-menu", "#modal-youtube"),
        ("#open-download-menu", "#modal-download"),
        ("#open-about-menu", "#modal-about"),
    ]:
        page.locator("#hamburger-btn").click()
        page.locator(menu_id).click()
        assert page.locator(modal_id).get_attribute("open") is not None
        violations = [
            v for v in axe.run(page).response.get("violations", [])
            if v.get("impact") in ("critical", "serious")
        ]
        assert violations == [], f"{modal_id} axe violations: {violations}"
        page.locator(f"{modal_id} .close-modal").first.click()


def test_modals_single_scrollbar_simplified_stats_and_live_bar_labels(
    page: Page, server_url: str
) -> None:
    """Verify modals have only 1 vertical scrollbar, single-column weights, simplified stats, and curve labels."""
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(f"{server_url}/2026/")
    page.wait_for_selector("article.song-card")

    # 1. Tune modal: single unified scrollbar + single-column source weights
    page.locator("#open-tune").click()
    tune_scroll_state = page.evaluate(
        """() => {
            const dlg = document.getElementById('modal-tune');
            const art = dlg.querySelector('article');
            const grid = dlg.querySelector('.source-sliders-grid');
            const firstRow = grid.querySelector('.slider-row');
            return {
                bodyOverflow: getComputedStyle(document.body).overflow,
                dlgOverflow: getComputedStyle(dlg).overflow,
                artOverflowY: getComputedStyle(art).overflowY,
                gridDirection: getComputedStyle(grid).flexDirection,
                rowWidthRatio: firstRow.getBoundingClientRect().width / grid.getBoundingClientRect().width,
            };
        }"""
    )
    assert tune_scroll_state["bodyOverflow"] == "hidden"
    assert tune_scroll_state["dlgOverflow"] == "hidden"
    assert tune_scroll_state["artOverflowY"] == "auto"
    assert tune_scroll_state["gridDirection"] == "column"
    assert tune_scroll_state["rowWidthRatio"] > 0.95

    # 2. Minimize into Live-Tuning Bar and verify descriptive regime labels
    page.locator("[data-action='minimize-tune']").first.click()
    assert page.locator("#live-curve-summary").inner_text() == "Consensus"
    page.evaluate("window.updateSetting('ranking', 'curve_position', 95)")
    assert page.locator("#live-curve-summary").inner_text() == "Pure #1 Obsession"
    page.locator("#live-tune-reset").click()
    assert page.locator("#live-curve-summary").inner_text() == "Consensus"
    page.locator("#live-tune-close").click()

    # 3. Ranking Details modal: simplified Scoring + Source Contributions with category indicators
    first_card = page.locator("article.song-card").first
    first_card.locator("[data-action='show-stats']").click()
    assert page.locator("#modal-stats .cluster-indicator").count() >= 10
    headers = page.locator("#modal-stats thead th").all_text_contents()
    assert headers == ["Source", "Contribution"]
    page.locator("#modal-stats .close-modal").first.click()

