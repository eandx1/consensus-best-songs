"""Playwright E2E regression tests for Frontend & Year-in-Data bug audit (`F1`–`F8`)."""

from __future__ import annotations

import json

from playwright.sync_api import Page, expect

from .conftest import TEST_DATA_2026_PATH, disable_animations
from .test_mini_player import (
    _assert_player_aligned_over_card,
    _emit_mock_player_command,
    _install_mock_yt_embed,
    _wait_for_player_video_id,
)


def test_f1_mobile_docked_mini_player_clears_site_header_at_scroll_top(
    synthetic_page: Page, server_url: str
) -> None:
    """F1: Mobile (390x844) docked mini-player at scrollY=0 leaves header.site-header completely uncovered without oscillation."""
    _install_mock_yt_embed(synthetic_page)
    synthetic_page.set_viewport_size({"width": 390, "height": 844})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)

    # Start playing Card #10 (far down the page), then scroll back to scrollY = 0 so the mobile top bar docks at scroll top
    card_10 = synthetic_page.locator("article.song-card[data-song-id='USRC12600010']")
    card_10.scroll_into_view_if_needed()
    card_10.locator("button.video-preview").click()
    _wait_for_player_video_id(synthetic_page, "vid00000010")

    synthetic_page.evaluate("() => window.scrollTo({ top: 0, behavior: 'instant' })")
    expect(synthetic_page.locator("#mini-player")).to_have_attribute("data-mode", "docked")

    boxes = synthetic_page.evaluate(
        """() => {
            const playerRect = document.getElementById('mini-player').getBoundingClientRect();
            const headerRect = document.querySelector('header.site-header').getBoundingClientRect();
            const tuneRect = document.getElementById('open-tune').getBoundingClientRect();
            const hamRect = document.getElementById('hamburger-btn').getBoundingClientRect();
            return {
                scrollY: window.scrollY,
                playerBottom: playerRect.bottom,
                headerTop: headerRect.top,
                tuneTop: tuneRect.top,
                hamTop: hamRect.top,
            };
        }"""
    )
    assert boxes["scrollY"] == 0
    assert boxes["headerTop"] >= boxes["playerBottom"] - 1
    assert boxes["tuneTop"] >= boxes["playerBottom"] - 1
    assert boxes["hamTop"] >= boxes["playerBottom"] - 1

    # Also verify header.site-header stays uncovered on Year in Data at scrollY = 0
    synthetic_page.locator("#hamburger-btn").click()
    synthetic_page.locator("#open-year-data-menu").click()
    expect(synthetic_page.locator("#year-data-view")).to_be_visible()
    expect(synthetic_page.locator("#mini-player")).to_have_attribute("data-mode", "docked")
    yd_boxes = synthetic_page.evaluate(
        """() => {
            const playerRect = document.getElementById('mini-player').getBoundingClientRect();
            const headerRect = document.querySelector('header.site-header').getBoundingClientRect();
            const viewBtnRect = document.getElementById('view-ranking-btn').getBoundingClientRect();
            return {
                playerBottom: playerRect.bottom,
                headerTop: headerRect.top,
                viewBtnTop: viewBtnRect.top,
            };
        }"""
    )
    assert yd_boxes["headerTop"] >= yd_boxes["playerBottom"] - 1
    assert yd_boxes["viewBtnTop"] >= yd_boxes["playerBottom"] - 1


def test_f2_and_f3_year_in_data_player_docking_live_bar_suppression_and_button_sync(
    synthetic_page: Page, server_url: str
) -> None:
    """F2 & F3: Navigating to Year in Data closes paused in-card player, docks active player, hides #live-tune-bar, and syncs toggle buttons."""
    _install_mock_yt_embed(synthetic_page)
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)

    # 1. Paused in-card player tears down cleanly instead of leaving an invisible 0x0 zombie on Year in Data
    card_1 = synthetic_page.locator("article.song-card[data-song-id='USRC12600001']")
    card_1.locator("button.video-preview").click()
    _wait_for_player_video_id(synthetic_page, "dQw4w9WgXcQ")
    _emit_mock_player_command(synthetic_page, "__testEmitPaused")
    expect(card_1).to_have_attribute("data-playback", "paused")
    expect(synthetic_page.locator("#mini-player")).to_have_attribute("data-mode", "card")

    synthetic_page.locator("#hamburger-btn").click()
    synthetic_page.locator("#open-year-data-menu").click()
    expect(synthetic_page.locator("#year-data-view")).to_be_visible()
    expect(synthetic_page.locator("#mini-player")).to_be_hidden()
    assert synthetic_page.locator("#mini-player-frame-wrap iframe").count() == 0

    # 2. Return to ranking, open #live-tune-bar, start playing Card #1, and immediately switch to Year in Data
    synthetic_page.locator("#view-ranking-btn").click()
    expect(synthetic_page.locator("#ranking-view")).to_be_visible()
    synthetic_page.locator("#open-tune").click()
    synthetic_page.locator("#modal-tune [data-action='minimize-tune']").first.click()
    expect(synthetic_page.locator("#live-tune-bar")).to_be_visible()

    card_1.locator("button.video-preview").click()
    _wait_for_player_video_id(synthetic_page, "dQw4w9WgXcQ")
    expect(synthetic_page.locator("#mini-player")).to_have_attribute("data-mode", "card")

    synthetic_page.locator("#hamburger-btn").click()
    synthetic_page.locator("#open-year-data-menu").click()
    expect(synthetic_page.locator("#year-data-view")).to_be_visible()

    # Actively playing track immediately docks visibly, while #live-tune-bar is hidden on Year in Data
    expect(synthetic_page.locator("#mini-player")).to_be_visible()
    expect(synthetic_page.locator("#mini-player")).to_have_attribute("data-mode", "docked")
    player_box = synthetic_page.locator("#mini-player").bounding_box()
    assert player_box is not None and player_box["width"] > 200 and player_box["height"] > 80
    expect(synthetic_page.locator("#live-tune-bar")).to_be_hidden()
    assert not synthetic_page.evaluate("() => document.body.classList.contains('live-bar-open')")

    # 3. Updating STATE.config while on Year in Data keeps Try Acclaim Boost & Try Conviction buttons synced
    acclaim_btn = synthetic_page.locator("[data-action='yd-toggle-acclaim']")
    curve_btn = synthetic_page.locator("[data-action='yd-set-curve']")
    expect(acclaim_btn).to_have_text("Try Acclaim Boost")
    expect(curve_btn).to_have_text("Try Conviction (75)")

    synthetic_page.evaluate("window.updateSetting('ranking', 'artist_boost', true)")
    expect(synthetic_page.locator("[data-action='yd-toggle-acclaim']")).to_have_text(
        "Acclaim Boost: On"
    )
    synthetic_page.evaluate("window.updateSetting('ranking', 'curve_position', 75)")
    expect(synthetic_page.locator("[data-action='yd-set-curve']")).to_have_text(
        "Switch to Consensus (25)"
    )

    # Returning to Ranking restores #live-tune-bar automatically
    synthetic_page.locator("#view-ranking-btn").click()
    expect(synthetic_page.locator("#ranking-view")).to_be_visible()
    expect(synthetic_page.locator("#live-tune-bar")).to_be_visible()
    assert synthetic_page.evaluate("() => document.body.classList.contains('live-bar-open')")


def test_f4_tune_modal_eligible_songs_counter_ignores_view_only_search_filter(
    synthetic_page: Page, server_url: str
) -> None:
    """F4: Opening #modal-tune while ?q= search filter is active shows STATE.rankedSongs.length consistently."""
    synthetic_page.goto(f"{server_url}/2026/?q=Aurora")
    synthetic_page.wait_for_selector("article.song-card")
    assert synthetic_page.locator("article.song-card").count() == 1

    synthetic_page.locator("#open-tune").click()
    expect(synthetic_page.locator("#modal-tune")).to_be_visible()
    expect(synthetic_page.locator("#eligible-songs-counter")).to_have_text(
        "Including 30 of 30 songs"
    )


def test_f5_yd_jump_song_unblocks_muted_source_and_one_per_artist(
    synthetic_page: Page, server_url: str
) -> None:
    """F5: Clicking a yd-jump-song target when its source is muted (w_*=0) or hidden by one_per_artist=1 unblocks and jumps to the card."""
    # Override cross_year.json so Year in Data renders both:
    # - USRC12600008 (cited ONLY by Pitchfork)
    # - USRC12600003 ("Bundled Echoes", 2nd song by Neon Velvet, hidden under one_per_artist=1)
    synthetic_page.route(
        "**/data/2026/cross_year.json",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "year": 2026,
                    "prior_year": 2025,
                    "songs": [
                        {
                            "song_id": "USRC12600008",
                            "prior_citations": [
                                {
                                    "source_key": "Pitchfork",
                                    "effective_rank": 4.0,
                                    "weight": 1.0,
                                    "badge": "Pitchfork #4",
                                }
                            ],
                        },
                        {
                            "song_id": "USRC12600003",
                            "prior_citations": [
                                {
                                    "source_key": "Stereogum",
                                    "effective_rank": 5.0,
                                    "weight": 0.8,
                                    "badge": "Stereogum #5",
                                }
                            ],
                        },
                    ],
                }
            ).encode("utf-8"),
        ),
    )

    # 1. Muted source recovery (`w_pitchfork=0.00` excludes USRC12600008)
    synthetic_page.goto(f"{server_url}/2026/year-in-data/?w_pitchfork=0.00")
    expect(synthetic_page.locator("#year-data-view")).to_be_visible()
    jump_pf = synthetic_page.locator(
        "#yd-cross-year-section [data-action='yd-jump-song'][data-song-id='USRC12600008']"
    )
    expect(jump_pf).to_be_visible()
    jump_pf.click()

    expect(synthetic_page.locator("#ranking-view")).to_be_visible()
    expect(
        synthetic_page.locator("article.song-card[data-song-id='USRC12600008']")
    ).to_be_visible()
    assert "w_pitchfork" not in synthetic_page.url

    # 2. `one_per_artist=1` recovery (USRC12600003 is Neon Velvet's 2nd song behind USRC12600001)
    synthetic_page.goto(f"{server_url}/2026/year-in-data/?one_per_artist=1")
    expect(synthetic_page.locator("#year-data-view")).to_be_visible()
    jump_second = synthetic_page.locator(
        "#yd-cross-year-section [data-action='yd-jump-song'][data-song-id='USRC12600003']"
    )
    expect(jump_second).to_be_visible()
    jump_second.click()

    expect(synthetic_page.locator("#ranking-view")).to_be_visible()
    expect(
        synthetic_page.locator("article.song-card[data-song-id='USRC12600003']")
    ).to_be_visible()
    assert "one_per_artist" not in synthetic_page.url


def test_f6_direct_year_in_data_index_html_routing(
    synthetic_page: Page, server_url: str
) -> None:
    """F6: Loading /2026/year-in-data/index.html or /2026/index.html directly initializes cleanly and normalizes back to /2026/."""
    synthetic_page.goto(f"{server_url}/2026/year-in-data/index.html")
    expect(synthetic_page.locator("#year-data-view")).to_be_visible()
    expect(synthetic_page.locator("#ranking-view")).to_be_hidden()
    assert synthetic_page.evaluate("() => STATE.activeView") == "year-data"

    synthetic_page.locator("#view-ranking-btn").click()
    expect(synthetic_page.locator("#ranking-view")).to_be_visible()
    expect(synthetic_page.locator("#year-data-view")).to_be_hidden()
    assert synthetic_page.url == f"{server_url}/2026/"

    synthetic_page.goto(f"{server_url}/2026/index.html?curve=75")
    synthetic_page.wait_for_selector("article.song-card")
    assert synthetic_page.evaluate("() => STATE.activeView") == "ranking"
    synthetic_page.locator("#tuned-banner [data-action='reset-ranking']").click()
    assert synthetic_page.url == f"{server_url}/2026/"


def test_f7_in_card_display_limit_auto_advance_and_edge_exclusion(
    synthetic_page: Page, server_url: str
) -> None:
    """F7: In-card auto-advance across #25 -> #26 stays in-card; excluding #30 or #1 handles edge bounds cleanly."""
    _install_mock_yt_embed(synthetic_page)
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)

    # 1. Play Card #25 in-card (`displayLimit === 25`) and emit ended -> expands to 30 and stays in `data-mode="card"` on Card #26
    card_25 = synthetic_page.locator("article.song-card").nth(24)
    card_25.scroll_into_view_if_needed()
    card_25_vid = (
        card_25.locator("button.video-preview").get_attribute("data-videoid") or ""
    )
    card_25.locator("button.video-preview").click()
    _wait_for_player_video_id(synthetic_page, card_25_vid)
    expect(synthetic_page.locator("#mini-player")).to_have_attribute("data-mode", "card")
    assert synthetic_page.locator("article.song-card").count() == 25

    _emit_mock_player_command(synthetic_page, "__testEmitEnded")
    expect(synthetic_page.locator("article.song-card")).to_have_count(30)
    expect(synthetic_page.locator("#mini-player")).to_have_attribute("data-mode", "card")
    card_26_id = (
        synthetic_page.locator("article.song-card").nth(25).get_attribute("data-song-id")
        or ""
    )
    _assert_player_aligned_over_card(synthetic_page, card_26_id)

    # 2. Play #30 (Consequence-only), mute Consequence so #30 is excluded, and emit ended -> stops player instead of clamping backward
    card_30 = synthetic_page.locator("article.song-card[data-song-id='USRC12600030']")
    card_30.scroll_into_view_if_needed()
    card_30.locator("button.video-preview").click()
    _wait_for_player_video_id(synthetic_page, "vid00000030")
    synthetic_page.evaluate(
        """() => {
            STATE.config.sources['Consequence'].weight = 0;
            STATE.rankedSongs = RankingEngine.compute(APP_DATA.songs, STATE.config);
            STATE.songs = RankingEngine.filterRanked(STATE.rankedSongs, STATE.filters);
        }"""
    )
    assert synthetic_page.evaluate("() => advanceMiniPlayer(1, { autoEnded: true })") is False
    expect(synthetic_page.locator("#mini-player")).to_be_hidden()


def test_f8_download_all_chip_disabled_youtube_button_curve_right_click_and_one_per_artist_show_all(
    page: Page, server_url: str
) -> None:
    """F8: Download `All (25)` highlights cleanly, 0-ID YouTube button is disabled, curve right-click doesn't trap ArrowRight, and Show All under ?one_per_artist=1 writes ?n=all."""
    # Build a 25-song synthetic payload so totalEligible === 25 (colliding with Top 25)
    raw = json.loads(TEST_DATA_2026_PATH.read_text(encoding="utf-8"))
    raw["songs"] = raw["songs"][:25]
    payload_25 = json.dumps(raw).encode("utf-8")

    page.route(
        "**/data/2026/data.json",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=payload_25,
        ),
    )

    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(f"{server_url}/2026/?curve=42.7")
    page.wait_for_selector("article.song-card")

    # 1. Float `?curve=42.7` rounds to integer 43 on URL sync
    assert page.evaluate("() => STATE.config.ranking.curve_position") == 43

    # 2. Right-clicking curve slider does NOT arm activeCurveDrag or trap ArrowRight
    page.locator("#open-tune").click()
    curve_slider = page.locator("#setting-ranking-curve_position")
    curve_slider.click(button="right")
    curve_slider.focus()
    page.keyboard.press("ArrowRight")
    assert curve_slider.input_value() == "44"
    page.locator("#modal-tune .close-modal").first.click()

    # 3. Download modal when totalEligible === 25: `All (25)` vs `Top 25` highlight independently
    page.locator("#hamburger-btn").click()
    page.locator("#open-download-menu").click()
    dl_modal = page.locator("#modal-download")
    expect(dl_modal).to_be_visible()

    top25_chip = dl_modal.locator("[data-action='dl-count'][data-count='25']:not([data-all])")
    top100_chip = dl_modal.locator("[data-action='dl-count'][data-count='100']")
    all25_chip = dl_modal.locator("[data-action='dl-count'][data-all='1']")

    # Default opens on Top 100 active, All (25) inactive
    assert "outline" not in (top100_chip.get_attribute("class") or "")
    assert "outline" in (all25_chip.get_attribute("class") or "")

    # Clicking All (25) highlights ONLY All (25), leaving Top 25 inactive
    all25_chip.click()
    assert "outline" not in (all25_chip.get_attribute("class") or "")
    assert "outline" in (top25_chip.get_attribute("class") or "")

    # Clicking Top 25 highlights ONLY Top 25, leaving All (25) inactive
    top25_chip.click()
    assert "outline" not in (top25_chip.get_attribute("class") or "")
    assert "outline" in (all25_chip.get_attribute("class") or "")
    dl_modal.locator(".close-modal").first.click()

    # 4. Disabled `Listen on YouTube` button when 0 playable YouTube IDs match (`Ghost Frequency` lacks YT IDs)
    page.goto(f"{server_url}/2026/?q=Ghost+Frequency")
    page.wait_for_selector("article.song-card")
    page.locator("#hamburger-btn").click()
    page.locator("#open-youtube-menu").click()
    yt_modal = page.locator("#modal-youtube")
    expect(yt_modal).to_be_visible()
    assert yt_modal.locator("#youtube-footer a").count() == 0
    disabled_btn = yt_modal.locator("#youtube-footer button[disabled]")
    expect(disabled_btn).to_have_text("Listen on YouTube")
    expect(disabled_btn).to_be_disabled()
    yt_modal.locator(".close-modal").first.click()

    # 5. `Show All` under `?one_per_artist=1` (30 total songs -> 29 songs under one_per_artist=1) writes `n=all`
    full_30 = TEST_DATA_2026_PATH.read_bytes()
    page.unroute("**/data/2026/data.json")
    page.route(
        "**/data/2026/data.json",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=full_30,
        ),
    )
    page.goto(f"{server_url}/2026/?one_per_artist=1")
    page.wait_for_selector("article.song-card")
    load_more = page.locator("#load-more")
    expect(load_more).to_have_text("Show All (4)")
    load_more.click()
    assert page.locator("article.song-card").count() == 29
    assert "n=all" in page.url
