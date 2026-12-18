"""Reviews, Ranking Details, YouTube Playlist, Download CSV, and About modal E2E tests."""

from __future__ import annotations

import csv
import io

from playwright.sync_api import Page, expect


def test_reviews_modal_quotes_unranked_badges_and_deep_link_fallbacks(
    synthetic_page: Page, server_url: str
) -> None:
    """Reviews modal renders quotes, no-quote notices, shadow-rank badges, and deep-link vs base URLs."""
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    card_1 = synthetic_page.locator("article.song-card[data-song-id='USRC12600001']")
    card_1.locator("[data-action='show-reviews']").click()

    modal = synthetic_page.locator("#modal-reviews")
    expect(modal).to_be_visible()
    entries = modal.locator("article.review-entry")
    assert entries.count() == 5

    # Pitchfork has no per-song review_url -> falls back to source.url
    pf_entry = entries.nth(0)
    expect(pf_entry.locator("h4")).to_have_text("Pitchfork")
    expect(pf_entry.locator(".review-cluster-label")).to_have_text("Critical Authority")
    assert pf_entry.locator(".review-cluster-label svg.cat-icon use").get_attribute("href") == "#icon-cat-authority"
    expect(pf_entry.locator("kbd")).to_have_text("#4")
    expect(pf_entry.locator("blockquote")).to_contain_text("crystalline midnight rush")
    expect(pf_entry.locator("footer a")).to_have_attribute(
        "href", "https://pitchfork.com/story/best-songs-2026/"
    )

    # Guardian has per-song #anchor review_url
    gu_entry = entries.nth(1)
    expect(gu_entry.locator("h4")).to_have_text("The Guardian")
    expect(gu_entry.locator("footer a")).to_have_attribute(
        "href", "https://www.theguardian.com/music/2026/best-songs#neon-velvet-aurora"
    )

    # Billboard Staff has no quote -> displays "No review excerpt available" + sub-page URL
    bb_entry = entries.nth(3)
    expect(bb_entry.locator(".review-no-quote")).to_have_text("No review excerpt available")
    expect(bb_entry.locator("footer a")).to_have_attribute(
        "href", "https://www.billboard.com/lists/best-songs-2026/neon-velvet-aurora-borealis/"
    )

    # Rough Trade is unranked -> displays ghost icon + tooltip (top-end) + underlined shadow rank inside kbd
    rt_entry = entries.nth(4)
    rt_shadow = rt_entry.locator(".review-shadow-badge")
    assert rt_shadow.count() == 1
    assert rt_shadow.locator("svg.ghost-icon").count() == 1
    expect(rt_shadow.locator("kbd")).to_have_text("30.5")
    assert (
        rt_shadow.get_attribute("data-tooltip")
        == "Shadow Rank (from Settings since source is unranked)"
    )
    assert rt_shadow.get_attribute("data-placement") == "top-end"
    assert (
        rt_shadow.locator("kbd > span").evaluate("el => getComputedStyle(el).borderBottomStyle")
        == "dotted"
    )
    rt_shadow.click()
    expect(rt_shadow).to_have_attribute("data-tooltip-open", "true")


def test_ranking_details_modal_simplified_scoring_and_category_indicators(
    synthetic_page: Page, server_url: str
) -> None:
    """Ranking Details shows Normalized Score, Raw Score, List Count, and per-source contributions."""
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    card_1 = synthetic_page.locator("article.song-card[data-song-id='USRC12600001']")
    card_1.locator("[data-action='show-stats']").click()

    modal = synthetic_page.locator("#modal-stats")
    expect(modal).to_be_visible()
    expect(modal.locator("#stats-song-subtitle")).to_contain_text("Neon Velvet — Aurora Borealis")

    scoring_rows = modal.locator(".stats-section").first.locator("tbody tr")
    assert scoring_rows.count() == 3
    expect(scoring_rows.nth(0)).to_contain_text("Normalized Score")
    expect(scoring_rows.nth(0)).to_contain_text("1.0000")
    expect(scoring_rows.nth(1)).to_contain_text("Raw Score")
    expect(scoring_rows.nth(2)).to_contain_text("List Count")
    expect(scoring_rows.nth(2)).to_contain_text("5")

    contrib_rows = modal.locator(".stats-section").nth(1).locator("tbody tr")
    assert contrib_rows.count() == 5
    assert modal.locator(".cluster-indicator").count() == 5
    assert modal.locator(".cluster-indicator svg.cat-icon").count() == 5

    first_indicator = modal.locator(".cluster-indicator").first
    assert first_indicator.get_attribute("data-tooltip") == "Critical Authority"
    assert first_indicator.get_attribute("data-placement") == "right"
    expect(first_indicator.locator(".sr-only")).to_have_text("Critical Authority")

    # Shadow-ranked source & ranked sources display orange monospace rank labels matching song cards
    ranked_label = modal.locator(".stats-rank-label:not(.is-shadow)").first
    expect(ranked_label).to_have_css("color", "rgb(255, 115, 64)")
    shadow_label = modal.locator(".stats-rank-label.is-shadow")
    assert shadow_label.count() == 1
    expect(shadow_label).to_have_css("color", "rgb(255, 115, 64)")
    assert shadow_label.locator("svg.ghost-icon").count() == 1
    expect(shadow_label).to_contain_text("30.5")
    assert (
        shadow_label.get_attribute("data-tooltip")
        == "Shadow Rank (from Settings since source is unranked)"
    )
    assert shadow_label.get_attribute("data-placement") == "top-start"
    tooltip_left = synthetic_page.evaluate(
        """() => {
            const el = document.querySelector('#modal-stats .stats-rank-label.is-shadow');
            return getComputedStyle(el, '::after').left;
        }"""
    )
    assert tooltip_left == "0px"
    number_border_style = shadow_label.locator("span").evaluate(
        "el => getComputedStyle(el).borderBottomStyle"
    )
    assert number_border_style == "dotted"

    # Touch/click tooltip toggle opens and outside click dismisses
    first_indicator.click()
    expect(first_indicator).to_have_attribute("data-tooltip-open", "true")
    modal.locator("#stats-title").click()
    assert first_indicator.get_attribute("data-tooltip-open") is None


def test_youtube_playlist_modal_preferences_and_missing_warning(
    synthetic_page: Page, server_url: str
) -> None:
    """YouTube modal toggles Music Videos vs Audio Only IDs and warns when tracks lack YouTube links."""
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    synthetic_page.locator("#hamburger-btn").click()
    synthetic_page.locator("#open-youtube-menu").click()

    modal = synthetic_page.locator("#modal-youtube")
    expect(modal).to_be_visible()

    # Default Top 50 (30 total songs, 1 missing YouTube: `Static Youth — Ghost Frequency` -> 29 playable)
    expect(modal.locator("#youtube-content")).to_contain_text("Ready to play 29 songs on YouTube")
    expect(modal.locator(".missing-list")).to_contain_text("Static Youth — Ghost Frequency")

    play_link = modal.locator("#youtube-footer a[role='button']")
    href_videos = play_link.get_attribute("href") or ""
    assert "dQw4w9WgXcQ" in href_videos  # Song 1 video_id preferred in Music Videos mode
    assert "fJ9rUzIMcZQ" in href_videos  # Song 5 music_id fallback included

    # Switch to Audio Only -> Song 1 switches to its music_id (`9bZkp7q19f0`)
    modal.locator("[data-action='yt-preference'][data-preference='audio']").click()
    href_audio = play_link.get_attribute("href") or ""
    assert "9bZkp7q19f0" in href_audio
    assert "dQw4w9WgXcQ" not in href_audio


def test_download_csv_export_columns_escaping_and_post_download_links(
    synthetic_page: Page, server_url: str
) -> None:
    """CSV export includes Bandcamp & SoundCloud columns, escapes special chars, and shows import links."""
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    synthetic_page.locator("#hamburger-btn").click()
    synthetic_page.locator("#open-download-menu").click()

    modal = synthetic_page.locator("#modal-download")
    expect(modal).to_be_visible()

    # Select All (30) (1 song `fallback:static_youth:ghost` lacks an ISRC)
    modal.locator("[data-action='dl-count'][data-count='30']").click()
    expect(modal.locator("#download-content")).to_contain_text(
        "Ready to download 30 songs as UTF-8 CSV"
    )
    expect(modal.locator(".missing-list")).to_contain_text("Static Youth — Ghost Frequency")

    with synthetic_page.expect_download() as dl_info:
        modal.locator("[data-action='download-csv']").click()
    download = dl_info.value
    assert download.suggested_filename == "the-stereo-record-2026-top-30.csv"

    csv_text = download.path().read_text(encoding="utf-8")
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert len(rows) == 30
    assert list(rows[0].keys()) == [
        "rank",
        "title",
        "artist",
        "isrc",
        "spotify_id",
        "youtube_id",
        "youtube_music_id",
        "apple_music_url",
        "bandcamp_url",
        "soundcloud_url",
        "other_url",
    ]
    assert rows[0]["rank"] == "1"
    assert rows[0]["title"] == "Aurora Borealis"
    assert rows[0]["isrc"] == "USRC12600001"
    assert rows[0]["bandcamp_url"] == "https://neonvelvet.bandcamp.com/track/aurora-borealis"
    assert rows[0]["soundcloud_url"] == "https://soundcloud.com/neonvelvet/aurora-borealis"

    # Artist `@` is preserved verbatim and non-ISRC fallback ID produces empty `isrc` cell
    by_title = {r["title"]: r for r in rows}
    assert by_title["Autosmile"]["artist"] == "@"
    assert by_title["Ghost Frequency"]["isrc"] == ""
    assert (
        by_title["Signal <b>Check</b>"]["artist"]
        == 'Lab <script>window.__xss=1</script> & "Quotes", Inc.'
    )

    # Post-download footer surfaces Soundiiz & TuneMyMusic links + Download Again
    expect(modal.locator("#download-footer")).to_contain_text("Soundiiz")
    expect(modal.locator("#download-footer")).to_contain_text("TuneMyMusic")
    expect(modal.locator("[data-action='download-csv']")).to_have_text("Download Again")


def test_about_modal_dynamic_counts_and_source_tables(
    synthetic_page: Page, server_url: str
) -> None:
    """About modal populates total song & source counts and splits Ranked vs Unranked tables."""
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    synthetic_page.locator("#hamburger-btn").click()
    synthetic_page.locator("#open-about-menu").click()

    modal = synthetic_page.locator("#modal-about")
    expect(modal).to_be_visible()
    expect(modal.locator("#total-songs-count")).to_have_text("30")
    expect(modal.locator("#total-sources-count")).to_have_text("8")
    assert modal.locator("#ranked-sources-table tbody tr").count() == 6
    assert modal.locator("#unranked-sources-table tbody tr").count() == 2
    assert modal.locator("#ranked-sources-table .source-cluster-icon svg.cat-icon").count() == 6
    assert modal.locator("#unranked-sources-table .source-cluster-icon svg.cat-icon").count() == 2
    assert modal.locator(".source-cluster-tag").count() == 0
    first_about_icon = modal.locator("#ranked-sources-table .source-cluster-icon").first
    assert first_about_icon.get_attribute("data-placement") == "right"
    assert first_about_icon.get_attribute("data-tooltip")


def test_reviews_modal_pill_click_targets_and_scrolls_to_source(
    synthetic_page: Page, server_url: str
) -> None:
    """Clicking a non-first source pill scrolls the Reviews modal directly to that entry without extra border styling."""
    synthetic_page.set_viewport_size({"width": 1280, "height": 520})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    card_1 = synthetic_page.locator("article.song-card[data-song-id='USRC12600001']")
    target_pill = card_1.locator(".source-pill").nth(2)
    target_source = target_pill.get_attribute("data-source")
    assert target_source
    target_pill.click()

    modal = synthetic_page.locator("#modal-reviews")
    expect(modal).to_be_visible()
    assert modal.locator("article.review-entry.is-targeted").count() == 0

    scroll_metrics = modal.evaluate(
        """(dlg, src) => {
            const scroller = dlg.querySelector('article');
            const scrollerRect = scroller.getBoundingClientRect();
            const entry = Array.from(dlg.querySelectorAll('article.review-entry')).find(
                (el) => el.dataset.source === src
            );
            const entryRect = entry ? entry.getBoundingClientRect() : null;
            const maxScroll = scroller.scrollHeight - scroller.clientHeight;
            return {
                scrollTop: scroller.scrollTop,
                maxScroll,
                scrollHeight: scroller.scrollHeight,
                clientHeight: scroller.clientHeight,
                entryOffsetFromTop: entryRect ? entryRect.top - scrollerRect.top : null,
                entryFullyVisible: entryRect
                    ? entryRect.top >= scrollerRect.top && entryRect.bottom <= scrollerRect.bottom
                    : false,
            };
        }""",
        target_source,
    )
    assert scroll_metrics["scrollHeight"] > scroll_metrics["clientHeight"]
    assert scroll_metrics["scrollTop"] > 0
    assert scroll_metrics["entryFullyVisible"] is True
    if scroll_metrics["scrollTop"] < scroll_metrics["maxScroll"] - 1:
        assert abs(scroll_metrics["entryOffsetFromTop"] - 12) < 4

    # Clicking the first pill resets scrollTop to 0
    modal.locator(".close-modal").first.click()
    card_1.locator(".source-pill").nth(0).click()
    expect(modal).to_be_visible()
    assert modal.evaluate("(dlg) => dlg.querySelector('article').scrollTop") == 0
