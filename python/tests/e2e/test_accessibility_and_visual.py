"""WCAG 2.1 AA accessibility (`axe`), keyboard interaction, and Docker visual regression tests."""

from __future__ import annotations

from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Page, expect
import pytest

from .conftest import disable_animations, mask_video_embeds, wait_for_fonts

SNAPSHOT_THRESHOLD = 0.1


def _prepare_visual_page(
    page: Page, server_url: str, width: int = 1280, height: int = 800
) -> None:
    page.emulate_media(reduced_motion="reduce", color_scheme="dark")
    page.set_viewport_size({"width": width, "height": height})
    page.goto(f"{server_url}/2026/")
    page.wait_for_selector("article.song-card")
    page.wait_for_load_state("networkidle")
    wait_for_fonts(page)
    disable_animations(page)
    mask_video_embeds(page)


def _assert_zero_serious_axe_violations(page: Page, context_name: str) -> None:
    results = Axe().run(page)
    serious = [
        v
        for v in results.response.get("violations", [])
        if v.get("impact") in ("critical", "serious")
    ]
    assert serious == [], f"{context_name} WCAG AA violations: {serious}"


@pytest.mark.parametrize(
    ("color_scheme", "expected_skin"),
    [("dark", "dark"), ("light", "light")],
)
def test_wcag_aa_accessibility_across_all_views_and_modals(
    synthetic_page: Page,
    server_url: str,
    color_scheme: str,
    expected_skin: str,
) -> None:
    """Audit main view, Minimized Live-Tuning Bar, Empty Filter view, and all 6 modals with axe in Dark and Light modes."""
    synthetic_page.emulate_media(color_scheme=color_scheme)
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)
    expect(synthetic_page.locator("html")).to_have_attribute("data-skin", expected_skin)

    _assert_zero_serious_axe_violations(synthetic_page, "Default song list")

    # 0. Search & Filter Control Bar (open bar, Genre popover, List popover, active chips, & search empty state)
    synthetic_page.locator("#toggle-search").click()
    expect(synthetic_page.locator("#filter-deck")).to_be_visible()
    _assert_zero_serious_axe_violations(synthetic_page, "Open search & filter bar")

    synthetic_page.locator("#genre-trigger").click()
    expect(synthetic_page.locator("#genre-popover")).to_be_visible()
    _assert_zero_serious_axe_violations(synthetic_page, "Open Genre filter popover")
    synthetic_page.locator("#genre-options-list button.popover-option").first.click()
    _assert_zero_serious_axe_violations(synthetic_page, "Genre selected + active filter chips")

    synthetic_page.locator("#list-trigger").click()
    expect(synthetic_page.locator("#list-popover")).to_be_visible()
    _assert_zero_serious_axe_violations(synthetic_page, "Open List filter popover")

    synthetic_page.locator("#search-input").fill("zzznonexistentsongqueryzzz")
    expect(synthetic_page.locator(".empty-filter-state")).to_be_visible()
    _assert_zero_serious_axe_violations(synthetic_page, "Search empty filter state")

    synthetic_page.locator("[data-action='clear-view-filters']").click()
    synthetic_page.locator("#toggle-search").click()
    expect(synthetic_page.locator("#filter-deck")).to_be_hidden()

    # 1. Tune modal + Artist Options switches + +Acclaim card badge + Minimized Live-Tuning Bar
    synthetic_page.locator("#open-tune").click()
    expect(synthetic_page.locator("#modal-tune")).to_be_visible()
    _assert_zero_serious_axe_violations(synthetic_page, "Tune modal")
    synthetic_page.locator("#setting-ranking-artist_boost").click()
    _assert_zero_serious_axe_violations(synthetic_page, "Tune modal (artist_boost checked)")
    synthetic_page.locator("#modal-tune .close-modal").first.click()
    expect(synthetic_page.locator("article.song-card .acclaim-badge").first).to_be_visible()
    _assert_zero_serious_axe_violations(synthetic_page, "Song list with +Acclaim badge")
    synthetic_page.locator("#open-tune").click()
    synthetic_page.locator("#setting-ranking-artist_boost").click()

    synthetic_page.locator("#modal-tune [data-action='minimize-tune']").first.click()
    expect(synthetic_page.locator("#live-tune-bar")).to_be_visible()
    _assert_zero_serious_axe_violations(synthetic_page, "Minimized Live-Tuning Bar")

    # 1b. Persistent Player (In-Card, Auto-Docked Desktop PiP, Slim Mobile Bar, & Landscape Theater)
    synthetic_page.locator("article.song-card button.video-preview").first.click()
    expect(synthetic_page.locator("#mini-player")).to_be_visible()
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "card"
    )
    _assert_zero_serious_axe_violations(
        synthetic_page, "In-Card Player + Live-Tuning Bar (desktop)"
    )
    synthetic_page.evaluate(
        "() => window.scrollTo({ top: 1000, behavior: 'instant' })"
    )
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "docked"
    )
    _assert_zero_serious_axe_violations(
        synthetic_page, "Auto-Docked Mini-Player + Live-Tuning Bar (desktop)"
    )
    synthetic_page.set_viewport_size({"width": 375, "height": 812})
    synthetic_page.evaluate(
        "() => window.scrollTo({ top: 1000, behavior: 'instant' })"
    )
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "docked"
    )
    _assert_zero_serious_axe_violations(
        synthetic_page, "Auto-Docked Slim Mini-Player + Live-Tuning Bar (375px mobile)"
    )
    synthetic_page.set_viewport_size({"width": 844, "height": 390})
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "landscape"
    )
    _assert_zero_serious_axe_violations(
        synthetic_page, "Auto-Expanded Mini-Player (844x390 mobile landscape)"
    )
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.evaluate(
        "() => window.scrollTo({ top: 1000, behavior: 'instant' })"
    )
    synthetic_page.locator("#mini-player-close").click()
    expect(synthetic_page.locator("#mini-player")).to_be_hidden()
    synthetic_page.evaluate(
        "() => window.scrollTo({ top: 0, behavior: 'instant' })"
    )
    synthetic_page.locator("#live-tune-close").click()

    # 2. Ranking Details & Reviews modals
    first_card = synthetic_page.locator("article.song-card").first
    first_card.locator("[data-action='show-stats']").click()
    expect(synthetic_page.locator("#modal-stats")).to_be_visible()
    _assert_zero_serious_axe_violations(synthetic_page, "Ranking Details modal")
    synthetic_page.locator("#modal-stats .close-modal").first.click()

    first_card.locator("[data-action='show-reviews']").first.click()
    expect(synthetic_page.locator("#modal-reviews")).to_be_visible()
    _assert_zero_serious_axe_violations(synthetic_page, "Reviews modal")
    synthetic_page.locator("#modal-reviews .close-modal").first.click()

    # 3. Hamburger menu (including Edition & Theme pill rows) + YouTube, Download, and About modals
    synthetic_page.locator("#hamburger-btn").click()
    expect(synthetic_page.locator("#hamburger-menu")).to_be_visible()
    _assert_zero_serious_axe_violations(synthetic_page, "Open hamburger menu")
    synthetic_page.locator("#hamburger-btn").click()
    expect(synthetic_page.locator("#hamburger-menu")).to_be_hidden()

    for menu_id, modal_id in [
        ("#open-youtube-menu", "#modal-youtube"),
        ("#open-download-menu", "#modal-download"),
        ("#open-about-menu", "#modal-about"),
    ]:
        synthetic_page.locator("#hamburger-btn").click()
        synthetic_page.locator(menu_id).click()
        expect(synthetic_page.locator(modal_id)).to_be_visible()
        _assert_zero_serious_axe_violations(synthetic_page, modal_id)
        synthetic_page.locator(f"{modal_id} .close-modal").first.click()

    # 3b. Year in data full-page view (#year-data-view + View ranking header button)
    synthetic_page.locator("#hamburger-btn").click()
    synthetic_page.locator("#open-year-data-menu").click()
    expect(synthetic_page.locator("#year-data-view")).to_be_visible()
    expect(synthetic_page.locator("#view-ranking-btn")).to_be_visible()
    _assert_zero_serious_axe_violations(synthetic_page, "#year-data-view")
    synthetic_page.locator("#view-ranking-btn").click()
    expect(synthetic_page.locator("#year-data-view")).to_be_hidden()
    expect(synthetic_page.locator("#ranking-view")).to_be_visible()

    # 4. Empty Filter state
    synthetic_page.evaluate("window.updateSetting('ranking', 'min_sources', 10)")
    expect(synthetic_page.locator(".empty-filter-state")).to_be_visible()
    _assert_zero_serious_axe_violations(synthetic_page, "Empty filter state")


def test_keyboard_focus_mode_and_escape_dismissal(
    synthetic_page: Page, server_url: str
) -> None:
    """Keyboard Tab triggers native `:focus-visible` outlines; Escape closes menus and dialogs."""
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    synthetic_page.keyboard.press("Tab")
    focus_info = synthetic_page.evaluate(
        """() => {
            const el = document.activeElement;
            return {
                hasUsingKeyboardClass: document.body.classList.contains('using-keyboard'),
                matchesFocusVisible: Boolean(el && el.matches(':focus-visible')),
                outlineStyle: el ? getComputedStyle(el).outlineStyle : null,
            };
        }"""
    )
    assert focus_info["hasUsingKeyboardClass"] is False
    assert focus_info["matchesFocusVisible"] is True
    assert focus_info["outlineStyle"] == "solid"

    synthetic_page.locator("#hamburger-btn").click()
    expect(synthetic_page.locator("#hamburger-menu")).to_be_visible()
    synthetic_page.keyboard.press("Escape")
    expect(synthetic_page.locator("#hamburger-menu")).to_be_hidden()

    synthetic_page.locator("#open-tune").click()
    expect(synthetic_page.locator("#modal-tune")).to_be_visible()
    synthetic_page.keyboard.press("Escape")
    expect(synthetic_page.locator("#modal-tune")).to_be_hidden()


def test_prefers_reduced_motion_disables_smooth_scroll_and_animations(
    synthetic_page: Page, server_url: str
) -> None:
    """`prefers-reduced-motion: reduce` sets `scroll-behavior: auto` and collapses animations."""
    synthetic_page.emulate_media(reduced_motion="reduce")
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    scroll_behavior = synthetic_page.evaluate(
        "() => getComputedStyle(document.documentElement).scrollBehavior"
    )
    assert scroll_behavior == "auto"

    synthetic_page.locator("#open-tune").click()
    modal = synthetic_page.locator("#modal-tune")
    expect(modal).to_be_visible()

    animation_seconds = synthetic_page.evaluate(
        "() => parseFloat(getComputedStyle(document.getElementById('modal-tune')).animationDuration)"
    )
    assert animation_seconds <= 0.001


@pytest.mark.visual
class TestVisualRegression:
    """Pixel-level visual regression snapshots (run in Linux Playwright Docker / CI)."""

    def test_desktop_song_card(
        self, synthetic_page: Page, server_url: str, assert_snapshot
    ) -> None:
        _prepare_visual_page(synthetic_page, server_url, width=1280, height=800)
        card = synthetic_page.locator("article.song-card").first
        expect(card).to_be_visible()
        assert_snapshot(
            card.screenshot(),
            name="dark-desktop-song-card.png",
            threshold=SNAPSHOT_THRESHOLD,
        )

    def test_mobile_song_card(
        self, synthetic_page: Page, server_url: str, assert_snapshot
    ) -> None:
        _prepare_visual_page(synthetic_page, server_url, width=390, height=844)
        card = synthetic_page.locator("article.song-card").first
        expect(card).to_be_visible()
        assert_snapshot(
            card.screenshot(),
            name="dark-mobile-song-card.png",
            threshold=SNAPSHOT_THRESHOLD,
        )

    def test_live_tune_bar(
        self, synthetic_page: Page, server_url: str, assert_snapshot
    ) -> None:
        _prepare_visual_page(synthetic_page, server_url, width=1280, height=800)
        synthetic_page.locator("#open-tune").click()
        synthetic_page.locator("#modal-tune [data-action='minimize-tune']").first.click()
        bar = synthetic_page.locator("#live-tune-bar")
        expect(bar).to_be_visible()
        assert_snapshot(
            bar.screenshot(),
            name="dark-live-tune-bar.png",
            threshold=SNAPSHOT_THRESHOLD,
        )

    def test_desktop_mini_player(
        self, synthetic_page: Page, server_url: str, assert_snapshot
    ) -> None:
        _prepare_visual_page(synthetic_page, server_url, width=1280, height=800)
        synthetic_page.locator("article.song-card button.video-preview").first.dispatch_event(
            "click"
        )
        synthetic_page.evaluate(
            "() => window.scrollTo({ top: 1000, behavior: 'instant' })"
        )
        player = synthetic_page.locator("#mini-player")
        expect(player).to_have_attribute("data-mode", "docked")
        expect(player).to_be_visible()
        assert_snapshot(
            player.screenshot(),
            name="dark-desktop-mini-player.png",
            threshold=SNAPSHOT_THRESHOLD,
        )

    def test_mobile_mini_player(
        self, synthetic_page: Page, server_url: str, assert_snapshot
    ) -> None:
        _prepare_visual_page(synthetic_page, server_url, width=390, height=844)
        synthetic_page.locator("article.song-card button.video-preview").first.dispatch_event(
            "click"
        )
        synthetic_page.evaluate(
            "() => window.scrollTo({ top: 1000, behavior: 'instant' })"
        )
        player = synthetic_page.locator("#mini-player")
        expect(player).to_have_attribute("data-mode", "docked")
        expect(player).to_be_visible()
        assert_snapshot(
            player.screenshot(),
            name="dark-mobile-mini-player.png",
            threshold=SNAPSHOT_THRESHOLD,
        )

    def test_tune_modal(
        self, synthetic_page: Page, server_url: str, assert_snapshot
    ) -> None:
        _prepare_visual_page(synthetic_page, server_url, width=1280, height=800)
        synthetic_page.locator("#open-tune").click()
        modal = synthetic_page.locator("#modal-tune")
        expect(modal).to_be_visible()
        assert_snapshot(
            modal.screenshot(),
            name="dark-tune-modal.png",
            threshold=SNAPSHOT_THRESHOLD,
        )

    def test_stats_modal(
        self, synthetic_page: Page, server_url: str, assert_snapshot
    ) -> None:
        _prepare_visual_page(synthetic_page, server_url, width=1280, height=800)
        synthetic_page.locator("article.song-card").first.locator(
            "[data-action='show-stats']"
        ).click()
        modal = synthetic_page.locator("#modal-stats")
        expect(modal).to_be_visible()
        assert_snapshot(
            modal.screenshot(),
            name="dark-stats-modal.png",
            threshold=SNAPSHOT_THRESHOLD,
        )

    def test_reviews_modal(
        self, synthetic_page: Page, server_url: str, assert_snapshot
    ) -> None:
        _prepare_visual_page(synthetic_page, server_url, width=1280, height=800)
        synthetic_page.locator("article.song-card").first.locator(
            "[data-action='show-reviews']"
        ).first.click()
        modal = synthetic_page.locator("#modal-reviews")
        expect(modal).to_be_visible()
        assert_snapshot(
            modal.screenshot(),
            name="dark-reviews-modal.png",
            threshold=SNAPSHOT_THRESHOLD,
        )

    def test_youtube_modal(
        self, synthetic_page: Page, server_url: str, assert_snapshot
    ) -> None:
        _prepare_visual_page(synthetic_page, server_url, width=1280, height=800)
        synthetic_page.locator("#hamburger-btn").click()
        synthetic_page.locator("#open-youtube-menu").click()
        modal = synthetic_page.locator("#modal-youtube")
        expect(modal).to_be_visible()
        assert_snapshot(
            modal.screenshot(),
            name="dark-youtube-modal.png",
            threshold=SNAPSHOT_THRESHOLD,
        )

    def test_download_modal(
        self, synthetic_page: Page, server_url: str, assert_snapshot
    ) -> None:
        _prepare_visual_page(synthetic_page, server_url, width=1280, height=800)
        synthetic_page.locator("#hamburger-btn").click()
        synthetic_page.locator("#open-download-menu").click()
        modal = synthetic_page.locator("#modal-download")
        expect(modal).to_be_visible()
        assert_snapshot(
            modal.screenshot(),
            name="dark-download-modal.png",
            threshold=SNAPSHOT_THRESHOLD,
        )

    def test_about_modal(
        self, synthetic_page: Page, server_url: str, assert_snapshot
    ) -> None:
        _prepare_visual_page(synthetic_page, server_url, width=1280, height=800)
        synthetic_page.locator("#hamburger-btn").click()
        synthetic_page.locator("#open-about-menu").click()
        modal = synthetic_page.locator("#modal-about")
        expect(modal).to_be_visible()
        assert_snapshot(
            modal.screenshot(),
            name="dark-about-modal.png",
            threshold=SNAPSHOT_THRESHOLD,
        )

    def test_year_in_data_view(
        self, synthetic_page: Page, server_url: str, assert_snapshot
    ) -> None:
        _prepare_visual_page(synthetic_page, server_url, width=1280, height=860)
        synthetic_page.locator("#hamburger-btn").click()
        synthetic_page.locator("#open-year-data-menu").click()
        yd_view = synthetic_page.locator("#year-data-view")
        expect(yd_view).to_be_visible()
        expect(yd_view.locator("#yd-cross-year-section")).to_be_visible()
        assert_snapshot(
            synthetic_page.screenshot(),
            name="dark-year-in-data-view.png",
            threshold=SNAPSHOT_THRESHOLD,
        )
