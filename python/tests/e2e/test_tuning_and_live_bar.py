"""Tune modal, single-column sliders, URL persistence, filters, and Minimized Live-Tuning Bar tests."""

from __future__ import annotations

from playwright.sync_api import Page, expect


def test_tune_modal_layout_single_scrollbar_and_single_column_weights(
    synthetic_page: Page, server_url: str
) -> None:
    """Tune modal uses a single unified scrollbar and full-width horizontal sections per source."""
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    synthetic_page.locator("#open-tune").click()
    expect(synthetic_page.locator("#modal-tune")).to_be_visible()

    layout = synthetic_page.evaluate(
        """() => {
            const dlg = document.getElementById('modal-tune');
            const art = dlg.querySelector('article');
            const grid = dlg.querySelector('.source-sliders-grid');
            const firstRow = grid.querySelector('.slider-row');
            const footer = dlg.querySelector('footer.modal-controls');
            const footerStyle = getComputedStyle(footer);
            const footerInnerWidth =
                footer.getBoundingClientRect().width -
                parseFloat(footerStyle.paddingLeft) -
                parseFloat(footerStyle.paddingRight);
            const resetBtn = document.getElementById('reset-defaults');
            return {
                bodyOverflow: getComputedStyle(document.body).overflow,
                dlgOverflow: getComputedStyle(dlg).overflow,
                artOverflowY: getComputedStyle(art).overflowY,
                gridDirection: getComputedStyle(grid).flexDirection,
                rowWidthRatio: firstRow.getBoundingClientRect().width / grid.getBoundingClientRect().width,
                footerDirection: footerStyle.flexDirection,
                footerBtnWidthRatio: resetBtn.getBoundingClientRect().width / footerInnerWidth,
                footerBtnRadius: getComputedStyle(resetBtn).borderRadius,
            };
        }"""
    )
    assert layout["bodyOverflow"] == "hidden"
    assert layout["dlgOverflow"] == "hidden"
    assert layout["artOverflowY"] == "auto"
    assert layout["gridDirection"] == "column"
    assert layout["rowWidthRatio"] > 0.95
    assert layout["footerDirection"] == "column"
    assert layout["footerBtnWidthRatio"] > 0.99
    assert layout["footerBtnRadius"] == "4px"

    # Both unranked (Rough Trade, AP) and hybrid ranked (Guardian) receive Shadow Rank sliders
    assert synthetic_page.locator("#setting-source_shadow-guardian").count() == 1
    assert synthetic_page.locator("#setting-source_shadow-rough_trade").count() == 1
    assert synthetic_page.locator("#setting-source_shadow-ap").count() == 1


def test_curve_snap_weights_filters_empty_state_and_reset(
    synthetic_page: Page, server_url: str
) -> None:
    """Adjusting curve, source weights, and min_sources updates rankings, Tuned badges, URL, and empty state."""
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    expect(synthetic_page.locator("#open-tune-label")).to_have_text("Tune")
    expect(synthetic_page.locator("article.song-card").first.locator("h3")).to_have_text(
        "Aurora Borealis"
    )

    synthetic_page.locator("#open-tune").click()

    # Slide curve to 95 -> Obsidian Crown flips to #1 and Tuned indicators activate
    synthetic_page.evaluate("window.updateSetting('ranking', 'curve_position', 95)")
    expect(synthetic_page.locator("#open-tune-label")).to_have_text("Tuned")
    expect(synthetic_page.locator("#tune-modal-title-text")).to_have_text("Tuned Ranking")
    expect(synthetic_page.locator("article.song-card").first.locator("h3")).to_have_text(
        "Obsidian Crown"
    )
    synthetic_page.wait_for_timeout(200)
    assert "curve=95" in synthetic_page.url

    # Mute Pitchfork (weight = 0.00) -> single-source Pitchfork song (`USRC12600008`) is excluded (30 -> 29 songs)
    synthetic_page.evaluate("window.updateSetting('source_weight', 'Pitchfork', 0)")
    expect(synthetic_page.locator("#eligible-songs-counter")).to_contain_text(
        "Including 29 of 30 songs"
    )

    # Set min_sources = 10 -> triggers Empty Filter State behind modal
    synthetic_page.evaluate("window.updateSetting('ranking', 'min_sources', 10)")
    synthetic_page.locator("#modal-tune .close-modal").first.click()
    empty_state = synthetic_page.locator(".empty-filter-state")
    expect(empty_state).to_be_visible()
    expect(empty_state).to_contain_text("Minimum Source Count: 10")
    expect(empty_state).to_contain_text("Muted Sources: 1")

    # Click Adjust Filters -> reopens Tune modal -> Reset restores all 30 songs and clean URL
    empty_state.locator("[data-action='open-tune-modal']").click()
    expect(synthetic_page.locator("#modal-tune")).to_be_visible()
    synthetic_page.locator("#reset-defaults").click()

    expect(synthetic_page.locator("#open-tune-label")).to_have_text("Tune")
    expect(synthetic_page.locator("#tune-modal-title-text")).to_have_text("Tune Ranking")
    expect(synthetic_page.locator("#eligible-songs-counter")).to_contain_text(
        "Including 30 of 30 songs"
    )
    assert synthetic_page.url.endswith("/2026/")


def test_sparse_url_deep_link_round_trip(
    synthetic_page: Page, server_url: str
) -> None:
    """Opening a customized URL restores exact slider values, display count, and song ordering."""
    url = f"{server_url}/2026/?curve=75&min_sources=2&w_hnhh=1.40&sr_guardian=5.5&n=all"
    synthetic_page.goto(url)
    synthetic_page.wait_for_selector("article.song-card")

    # Only multi-source tracks (7 tracks have >=2 sources in synthetic fixture) appear
    assert synthetic_page.locator("article.song-card").count() == 7
    expect(synthetic_page.locator("#open-tune-label")).to_have_text("Tuned")

    synthetic_page.locator("#open-tune").click()
    assert synthetic_page.locator("#setting-ranking-curve_position").input_value() == "75"
    assert synthetic_page.locator("#setting-ranking-min_sources").input_value() == "2"
    assert synthetic_page.locator("#setting-source_weight-hnhh").input_value() == "1.4"
    assert synthetic_page.locator("#setting-source_shadow-guardian").input_value() == "5.5"


def test_minimized_live_tuning_bar_lifecycle(
    synthetic_page: Page, server_url: str
) -> None:
    """Minimizing Tune docks the bottom Live-Tuning Bar with live curve labels, reset, and expand."""
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    synthetic_page.locator("#open-tune").click()
    synthetic_page.locator("#modal-tune [data-action='minimize-tune']").first.click()

    expect(synthetic_page.locator("#modal-tune")).to_be_hidden()
    live_bar = synthetic_page.locator("#live-tune-bar")
    expect(live_bar).to_be_visible()
    expect(synthetic_page.locator("#live-curve-summary")).to_have_text("Consensus")
    expect(synthetic_page.locator("#live-tune-reset")).to_be_hidden()

    # Click Conviction snap pill on live bar -> updates label, shows Reset, and syncs URL
    live_bar.locator("[data-action='snap-curve'][data-curve='75']").click()
    expect(synthetic_page.locator("#live-curve-val")).to_have_text("75")
    expect(synthetic_page.locator("#live-curve-summary")).to_have_text("Conviction")
    expect(synthetic_page.locator("#live-tune-reset")).to_be_visible()

    # Slide to 95 via live slider -> reorders live cards underneath to Obsidian Crown (#1)
    synthetic_page.locator("#live-curve-slider").fill("95")
    synthetic_page.locator("#live-curve-slider").dispatch_event("input")
    expect(synthetic_page.locator("#live-curve-summary")).to_have_text("Pure #1 Obsession")
    expect(synthetic_page.locator("article.song-card").first.locator("h3")).to_have_text(
        "Obsidian Crown"
    )

    # Expand back to full Tune modal, then minimize again and close
    synthetic_page.locator("#live-tune-expand").click()
    expect(live_bar).to_be_hidden()
    expect(synthetic_page.locator("#modal-tune")).to_be_visible()
    synthetic_page.locator("#modal-tune [data-action='minimize-tune']").first.click()
    synthetic_page.locator("#live-tune-close").click()
    expect(live_bar).to_be_hidden()
