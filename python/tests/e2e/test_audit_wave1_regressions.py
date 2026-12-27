"""Playwright E2E regression tests for Wave 1 client runtime, viewport/CSS, export, a11y, and loading polish."""

from __future__ import annotations

import csv
import io

from playwright.sync_api import Page, expect

from .conftest import disable_animations
from .test_mini_player import _install_mock_yt_embed, _wait_for_player_video_id


def test_wide_short_docked_mini_player_stays_slim_bar_and_webkit_dock_compensation(
    synthetic_page: Page, server_url: str
) -> None:
    """Issue #120: 1280x480 wide-short docked player uses slim top bar with visible Close button, and engines without overflow-anchor compensate scrollY."""
    _install_mock_yt_embed(synthetic_page)
    # Stub CSS.supports('overflow-anchor', 'auto') -> false to exercise the WebKit dock/undock scroll anchor compensation path
    synthetic_page.add_init_script(
        """
        const origSupports = CSS.supports.bind(CSS);
        CSS.supports = (prop, val) => {
            if (String(prop).toLowerCase().includes("overflow-anchor")) return false;
            return origSupports(prop, val);
        };
        """
    )
    synthetic_page.set_viewport_size({"width": 1280, "height": 480})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)

    card_1 = synthetic_page.locator("article.song-card[data-song-id='USRC12600001']")
    card_1.locator("button.video-preview").click()
    _wait_for_player_video_id(synthetic_page, "dQw4w9WgXcQ")
    expect(synthetic_page.locator("#mini-player")).to_have_attribute("data-mode", "card")

    # Scroll mid-page past Card #1 and measure Card #5's viewport top right before vs after docking
    card_5_top_before = synthetic_page.evaluate(
        """() => {
            window.scrollTo({ top: 900, behavior: 'instant' });
            return document
                .querySelector("article.song-card[data-song-id='USRC12600005']")
                .getBoundingClientRect().top;
        }"""
    )
    expect(synthetic_page.locator("#mini-player")).to_have_attribute("data-mode", "docked")

    metrics = synthetic_page.evaluate(
        """() => {
            const mp = document.getElementById('mini-player').getBoundingClientRect();
            const closeBtn = document.getElementById('mini-player-close').getBoundingClientRect();
            const card5Top = document
                .querySelector("article.song-card[data-song-id='USRC12600005']")
                .getBoundingClientRect().top;
            return {
                mpTop: mp.top,
                mpHeight: mp.height,
                mpWidth: mp.width,
                closeTop: closeBtn.top,
                closeBottom: closeBtn.bottom,
                closeRight: closeBtn.right,
                closeWidth: closeBtn.width,
                closeHeight: closeBtn.height,
                card5Top,
            };
        }"""
    )
    assert abs(metrics["mpTop"]) <= 1
    assert 40 <= metrics["mpHeight"] <= 95
    assert metrics["mpWidth"] >= 1200
    assert metrics["closeWidth"] >= 44 - 0.5
    assert metrics["closeHeight"] >= 44 - 0.5
    assert metrics["closeTop"] >= 0
    assert metrics["closeBottom"] <= 480
    assert metrics["closeRight"] <= 1280
    # WebKit scroll compensation prevented the ~66px jump on visible mid-page cards
    assert abs(metrics["card5Top"] - card_5_top_before) <= 2.0


def test_custom_n_query_param_show_more_threshold_stepping(
    page: Page, server_url: str
) -> None:
    """Issue #119: Arbitrary ?n=10 / ?n=50 / ?n=150 steps cleanly through 100 -> 200 -> 500 -> all."""
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(f"{server_url}/2026/?n=10")
    page.wait_for_selector("article.song-card")

    assert page.locator("article.song-card").count() == 10
    load_more = page.locator("#load-more")
    expect(load_more).to_have_text("Show More (90)")

    load_more.click()
    assert page.locator("article.song-card").count() == 100
    assert "n=100" in page.url
    expect(load_more).to_have_text("Show More (100)")

    page.goto(f"{server_url}/2026/?n=150")
    page.wait_for_selector("article.song-card")
    assert page.locator("article.song-card").count() == 150
    expect(load_more).to_have_text("Show More (50)")
    load_more.click()
    assert page.locator("article.song-card").count() == 200
    assert "n=200" in page.url
    expect(load_more).to_have_text("Show More (300)")


def test_year_in_data_filter_artist_and_list_clear_exclusions_and_cross_year_resilience(
    page: Page, server_url: str
) -> None:
    """Issue #119: yd-filter-artist clears one_per_artist & min_sources; yd-filter-list unmutes w_<slug>=0 & min_sources; cross_year survives years.json failure."""
    page.set_viewport_size({"width": 1280, "height": 860})

    # 1. yd-filter-artist clears one_per_artist=1 and min_sources=5 so all cited songs by the artist appear
    page.goto(f"{server_url}/2026/year-in-data/?one_per_artist=1&min_sources=5")
    expect(page.locator("#year-data-view")).to_be_visible()
    page.locator("[data-action='yd-filter-artist'][data-artist='Charli xcx']").click()
    expect(page.locator("#ranking-view")).to_be_visible()
    assert "q=Charli+xcx" in page.url
    assert "one_per_artist" not in page.url
    assert "min_sources" not in page.url
    assert page.locator("article.song-card").count() >= 2

    # 2. yd-filter-list unmutes w_ra=0.00 and clears min_sources=5 so the clicked list shows all its songs
    page.goto(f"{server_url}/2026/year-in-data/?w_ra=0.00&min_sources=5")
    expect(page.locator("#year-data-view")).to_be_visible()
    page.locator("[data-action='yd-filter-list'][data-list='RA']").first.click()
    expect(page.locator("#ranking-view")).to_be_visible()
    assert "list=RA" in page.url
    assert "w_ra" not in page.url
    assert "min_sources" not in page.url
    assert page.locator("article.song-card").count() > 0

    # 3. Failing years.json (HTTP 500) on /2026/year-in-data/ still fetches cross_year.json and preserves #yd-cross-year-section
    page.route("**/data/years.json", lambda route: route.fulfill(status=500, body="err"))
    try:
        page.goto(f"{server_url}/2026/year-in-data/")
        expect(page.locator("#year-data-view")).to_be_visible()
        expect(page.locator("#yd-cross-year-section")).to_be_visible()
        expect(page.locator("#yd-cross-year-section .yd-split-row").first).to_contain_text(
            "Choosin' Texas"
        )
    finally:
        page.unroute("**/data/years.json")


def test_popstate_closes_modals_on_year_data_and_syncs_or_closes_song_modals_on_ranking(
    synthetic_page: Page, server_url: str
) -> None:
    """Issue #119: Browser Back/Forward closes tuning/export modals on Year in Data and updates or closes open song modals on Ranking."""
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/year-in-data/")
    expect(synthetic_page.locator("#year-data-view")).to_be_visible()

    # Navigate to Ranking, open #modal-tune, then go Back to Year in Data -> #modal-tune closes cleanly
    synthetic_page.locator("#view-ranking-btn").click()
    expect(synthetic_page.locator("#ranking-view")).to_be_visible()
    synthetic_page.locator("#open-tune").click()
    expect(synthetic_page.locator("#modal-tune")).to_be_visible()

    synthetic_page.go_back()
    expect(synthetic_page.locator("#year-data-view")).to_be_visible()
    expect(synthetic_page.locator("#modal-tune")).to_be_hidden()

    # On Ranking: push history states (`curve=75` -> `q=NonexistentSongQuery` -> default) while #modal-stats is open
    synthetic_page.locator("#view-ranking-btn").click()
    expect(synthetic_page.locator("#ranking-view")).to_be_visible()
    synthetic_page.evaluate(
        """() => {
            window.history.pushState({ scrollY: 0 }, '', '/2026/?q=NonexistentSongQuery');
            window.history.pushState({ scrollY: 0 }, '', '/2026/?curve=75');
            window.history.pushState({ scrollY: 0 }, '', '/2026/');
        }"""
    )
    # Open #modal-stats on a mid-pack song whose score/contributions change between curve=25 and curve=75
    card_5 = synthetic_page.locator("article.song-card").nth(4)
    card_5.locator("[data-action='show-stats']").click()
    expect(synthetic_page.locator("#modal-stats")).to_be_visible()
    before_raw = synthetic_page.locator("#modal-stats .stats-section tbody tr").nth(1).inner_text()

    # First Back -> `?curve=75`: song remains eligible, so #modal-stats stays open and re-renders updated score
    synthetic_page.go_back()
    expect(synthetic_page.locator("#modal-stats")).to_be_visible()
    after_raw = synthetic_page.locator("#modal-stats .stats-section tbody tr").nth(1).inner_text()
    assert after_raw != before_raw

    # Second Back -> `?q=NonexistentSongQuery` excludes the song -> #modal-stats closes automatically
    synthetic_page.go_back()
    expect(synthetic_page.locator("#modal-stats")).to_be_hidden()


def test_csv_bom_download_again_chip_reset_and_export_empty_states(
    synthetic_page: Page, server_url: str
) -> None:
    """Issue #121: CSV includes UTF-8 BOM, switching chips resets Download Again -> Download CSV, and empty states distinguish view vs ranking filters."""
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    synthetic_page.locator("#hamburger-btn").click()
    synthetic_page.locator("#open-download-menu").click()
    dl_modal = synthetic_page.locator("#modal-download")
    expect(dl_modal).to_be_visible()

    with synthetic_page.expect_download() as dl_info:
        dl_modal.locator("[data-action='download-csv']").click()
    raw = dl_info.value.path().read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    parsed = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    assert len(parsed) == 30
    expect(dl_modal.locator("[data-action='download-csv']")).to_have_text("Download Again")

    # Switching from Top 100 to Top 25 resets CTA back to "Download CSV"
    dl_modal.locator("[data-action='dl-count'][data-count='25']").click()
    expect(dl_modal.locator("[data-action='download-csv']")).to_have_text("Download CSV")
    dl_modal.locator(".close-modal").first.click()

    # 1. View-filter empty state (`?q=zzznomatch`)
    synthetic_page.goto(f"{server_url}/2026/?q=zzznomatch")
    expect(synthetic_page.locator(".empty-filter-state")).to_be_visible()
    for menu_id, modal_id, content_id in [
        ("#open-youtube-menu", "#modal-youtube", "#youtube-content"),
        ("#open-download-menu", "#modal-download", "#download-content"),
    ]:
        synthetic_page.locator("#hamburger-btn").click()
        synthetic_page.locator(menu_id).click()
        expect(synthetic_page.locator(content_id)).to_contain_text(
            "No songs match your search or filters. Clear or adjust your search, Genre, or List filters first."
        )
        synthetic_page.locator(f"{modal_id} .close-modal").first.click()

    # 2. Ranking-filter empty state (`?min_sources=10`)
    synthetic_page.goto(f"{server_url}/2026/?min_sources=10")
    expect(synthetic_page.locator(".empty-filter-state")).to_be_visible()
    for menu_id, modal_id, content_id in [
        ("#open-youtube-menu", "#modal-youtube", "#youtube-content"),
        ("#open-download-menu", "#modal-download", "#download-content"),
    ]:
        synthetic_page.locator("#hamburger-btn").click()
        synthetic_page.locator(menu_id).click()
        expect(synthetic_page.locator(content_id)).to_contain_text(
            "No songs match your current filters. Adjust Song Filters in Tune Ranking first."
        )
        synthetic_page.locator(f"{modal_id} .close-modal").first.click()


def test_keyboard_focus_restoration_chips_tooltip_escape_and_popover_focusout(
    synthetic_page: Page, server_url: str
) -> None:
    """Issue #122: Hamburger modals restore #hamburger-btn focus, Minimize focuses #live-curve-slider, chips preserve focus & aria-pressed, Escape dismisses modal tooltips first, and Tab out closes popovers."""
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)

    # 1. Hamburger menu -> YouTube modal -> chip aria-pressed & focus retention -> Close restores #hamburger-btn
    synthetic_page.locator("#hamburger-btn").click()
    synthetic_page.locator("#open-youtube-menu").click()
    yt_modal = synthetic_page.locator("#modal-youtube")
    expect(yt_modal).to_be_visible()

    audio_chip = yt_modal.locator("[data-action='yt-preference'][data-preference='audio']")
    videos_chip = yt_modal.locator("[data-action='yt-preference'][data-preference='videos']")
    expect(videos_chip).to_have_attribute("aria-pressed", "true")
    expect(audio_chip).to_have_attribute("aria-pressed", "false")

    audio_chip.focus()
    synthetic_page.keyboard.press("Enter")
    audio_chip_after = yt_modal.locator("[data-action='yt-preference'][data-preference='audio']")
    expect(audio_chip_after).to_have_attribute("aria-pressed", "true")
    expect(audio_chip_after).to_be_focused()

    synthetic_page.keyboard.press("Escape")
    expect(yt_modal).to_be_hidden()
    expect(synthetic_page.locator("#hamburger-btn")).to_be_focused()

    # 2. Tune modal Minimize -> #live-curve-slider focused; #live-tune-close -> #open-tune focused
    synthetic_page.locator("#open-tune").click()
    expect(synthetic_page.locator("#modal-tune")).to_be_visible()
    synthetic_page.locator("#modal-tune [data-action='minimize-tune']").first.click()
    expect(synthetic_page.locator("#modal-tune")).to_be_hidden()
    expect(synthetic_page.locator("#live-tune-bar")).to_be_visible()
    expect(synthetic_page.locator("#live-curve-slider")).to_be_focused()

    live_close = synthetic_page.locator("#live-tune-close")
    live_close.focus()
    synthetic_page.keyboard.press("Enter")
    expect(synthetic_page.locator("#live-tune-bar")).to_be_hidden()
    expect(synthetic_page.locator("#open-tune")).to_be_focused()

    # 3. Escape on focused [data-tooltip] inside <dialog> dismisses tooltip first without closing modal; 2nd Escape closes modal
    card_1 = synthetic_page.locator("article.song-card").first
    card_1.locator("[data-action='show-stats']").click()
    stats_modal = synthetic_page.locator("#modal-stats")
    expect(stats_modal).to_be_visible()

    tip = stats_modal.locator(".cluster-indicator[data-tooltip]").first
    tip.focus()
    expect(tip).to_be_focused()
    assert tip.evaluate("(el) => getComputedStyle(el, '::after').display") != "none"

    synthetic_page.keyboard.press("Escape")
    expect(stats_modal).to_be_visible()
    expect(tip).to_have_attribute("data-tooltip-dismissed", "true")
    assert tip.evaluate("(el) => getComputedStyle(el, '::after').display") == "none"

    synthetic_page.keyboard.press("Escape")
    expect(stats_modal).to_be_hidden()

    # 4. Popover Escape normalization (1st Escape clears filter text, 2nd Escape closes popover) & Tab focusout dismissal
    synthetic_page.locator("#toggle-search").click()
    synthetic_page.locator("#genre-trigger").click()
    genre_popover = synthetic_page.locator("#genre-popover")
    genre_input = synthetic_page.locator("#genre-filter-input")
    expect(genre_popover).to_be_visible()
    expect(genre_input).to_be_focused()

    genre_input.fill("Synth")
    assert genre_popover.locator("button.popover-option").count() == 1

    # First Escape clears "Synth" and restores full option list while keeping popover open
    synthetic_page.keyboard.press("Escape")
    expect(genre_popover).to_be_visible()
    assert genre_input.input_value() == ""
    assert genre_popover.locator("button.popover-option").count() > 1

    # Second Escape closes popover and returns focus to #genre-trigger
    synthetic_page.keyboard.press("Escape")
    expect(genre_popover).to_be_hidden()
    expect(synthetic_page.locator("#genre-trigger")).to_be_focused()

    # Reopen, type stale text, Tab past the filtered option outside #genre-picker-wrap -> closes popover & clears stale text on next reopen
    synthetic_page.locator("#genre-trigger").click()
    genre_input.fill("Synth")
    assert genre_popover.locator("button.popover-option").count() == 1
    synthetic_page.keyboard.press("Tab")  # focuses the single "Synth-Pop" option
    expect(genre_popover).to_be_visible()
    synthetic_page.keyboard.press("Tab")  # focuses #list-trigger outside #genre-picker-wrap
    expect(synthetic_page.locator("#list-trigger")).to_be_focused()
    expect(genre_popover).to_be_hidden()
    expect(synthetic_page.locator("#genre-trigger")).to_have_attribute("aria-expanded", "false")

    synthetic_page.locator("#genre-trigger").click()
    assert genre_input.input_value() == ""
    synthetic_page.keyboard.press("Escape")

    # 5. #hamburger-menu Tab focusout closes menu, and #mini-player-close restores focus to card video-preview
    synthetic_page.locator("#hamburger-btn").click()
    expect(synthetic_page.locator("#hamburger-menu")).to_be_visible()
    synthetic_page.locator("#open-about-menu").focus()
    synthetic_page.keyboard.press("Tab")
    expect(synthetic_page.locator("#hamburger-menu")).to_be_hidden()
    expect(synthetic_page.locator("#hamburger-btn")).to_have_attribute("aria-expanded", "false")

    card_1.locator("button.video-preview").click()
    synthetic_page.evaluate("() => window.scrollTo({ top: 900, behavior: 'instant' })")
    expect(synthetic_page.locator("#mini-player")).to_have_attribute("data-mode", "docked")
    mp_close = synthetic_page.locator("#mini-player-close")
    mp_close.focus()
    synthetic_page.keyboard.press("Enter")
    expect(synthetic_page.locator("#mini-player")).to_be_hidden()
    expect(card_1.locator("button.video-preview")).to_be_focused()


def test_lcp_poster_attributes_font_display_swap_and_light_skin_layer_hygiene(
    synthetic_page: Page, server_url: str
) -> None:
    """Issues #124 & #123: #1 poster has fetchpriority=high + 480x360, @font-face uses swap, and light-skin Year-in-Data pill colors resolve from @layer skins."""
    synthetic_page.emulate_media(color_scheme="light")
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    imgs = synthetic_page.locator("article.song-card button.video-preview img")
    first_img = imgs.nth(0)
    second_img = imgs.nth(1)
    expect(first_img).to_have_attribute("fetchpriority", "high")
    expect(first_img).to_have_attribute("width", "480")
    expect(first_img).to_have_attribute("height", "360")
    expect(second_img).to_have_attribute("width", "480")
    expect(second_img).to_have_attribute("height", "360")
    assert second_img.get_attribute("fetchpriority") is None

    # Navigate to Year in Data in light mode and verify moved @layer skins pill colors
    synthetic_page.locator("#hamburger-btn").click()
    synthetic_page.locator("#open-year-data-menu").click()
    expect(synthetic_page.locator("#year-data-view")).to_be_visible()
    expect(synthetic_page.locator(".yd-shift-tag.is-conviction").first).to_have_css(
        "color", "rgb(154, 47, 9)"
    )
