"""Reviews, Ranking Details, YouTube Playlist, Download CSV, and About modal E2E tests."""

from __future__ import annotations

import csv
import io

from playwright.sync_api import Browser, Page, expect


def test_reviews_modal_quotes_unranked_badges_and_deep_link_fallbacks(
    synthetic_page: Page, server_url: str
) -> None:
    """Reviews modal renders quotes, no-quote notices, shadow-rank badges, and deep-link vs base URLs."""
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    card_1 = synthetic_page.locator("article.song-card[data-song-id='USRC12600001']")
    card_1.locator("[data-action='show-reviews']").first.click()

    modal = synthetic_page.locator("#modal-reviews")
    expect(modal).to_be_visible()
    expect(modal.locator("#reviews-song-subtitle")).to_have_text(
        "#1 · Aurora Borealis — Neon Velvet"
    )
    expect(modal.locator("#reviews-song-subtitle .modal-song-rank")).to_have_text("#1")
    assert modal.locator(".modal-song-context").count() == 0
    entries = modal.locator("article.review-entry")
    assert entries.count() == 5

    # Pitchfork has no per-song review_url -> falls back to source.url
    pf_entry = entries.nth(0)
    expect(pf_entry.locator("h4")).to_have_text("Pitchfork")
    expect(pf_entry.locator(".review-cluster-label")).to_have_text("Critical Authority")
    assert pf_entry.locator(".review-cluster-label svg.cat-icon use").get_attribute("href") == "#icon-cat-authority"
    pf_badge = pf_entry.locator(".review-rank-badge")
    expect(pf_badge).to_have_text("#4")
    expect(pf_badge).to_have_css("color", "rgb(255, 115, 64)")
    assert pf_entry.locator("kbd").count() == 0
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

    # Rough Trade is unranked -> displays ghost icon + tooltip + underlined orange mono shadow rank
    rt_entry = entries.nth(4)
    rt_shadow = rt_entry.locator(".review-shadow-badge")
    assert rt_shadow.count() == 1
    assert rt_shadow.locator("svg.ghost-icon").count() == 1
    expect(rt_shadow).to_have_css("color", "rgb(255, 115, 64)")
    expect(rt_shadow.locator("span")).to_have_text("30.5")
    assert (
        rt_shadow.get_attribute("data-tooltip")
        == "Shadow Rank (from Settings since source is unranked)"
    )
    assert rt_shadow.get_attribute("data-placement") == "top-end"
    assert (
        rt_shadow.locator("span").evaluate("el => getComputedStyle(el).borderBottomStyle")
        == "dotted"
    )
    rt_shadow.click()
    expect(rt_shadow).to_have_attribute("data-tooltip-open", "true")

    # Desktop (>=640px): rank badge sits directly to the right of the publication name and tooltip anchors left (0px)
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    desktop_geom = pf_entry.evaluate(
        """el => {
            const row = el.querySelector('.review-title-row').getBoundingClientRect();
            const h4 = el.querySelector('h4').getBoundingClientRect();
            const badge = el.querySelector('.review-rank-badge').getBoundingClientRect();
            const shadowEl = document.querySelector('#modal-reviews .review-shadow-badge');
            return {
                gapFromTitle: badge.left - h4.right,
                spaceToRightEdge: row.right - badge.right,
                centerYDiff: Math.abs((h4.top + h4.height / 2) - (badge.top + badge.height / 2)),
                shadowTooltipLeft: getComputedStyle(shadowEl, '::after').left,
            };
        }"""
    )
    assert 2 <= desktop_geom["gapFromTitle"] <= 20
    assert desktop_geom["spaceToRightEdge"] > 150
    assert desktop_geom["centerYDiff"] < 4
    assert desktop_geom["shadowTooltipLeft"] == "0px"

    # Mobile (<640px): rank badge stays pinned to the far right edge and tooltip anchors right (0px)
    synthetic_page.set_viewport_size({"width": 393, "height": 852})
    mobile_geom = pf_entry.evaluate(
        """el => {
            const row = el.querySelector('.review-title-row').getBoundingClientRect();
            const h4 = el.querySelector('h4').getBoundingClientRect();
            const badge = el.querySelector('.review-rank-badge').getBoundingClientRect();
            const shadowEl = document.querySelector('#modal-reviews .review-shadow-badge');
            return {
                gapFromTitle: badge.left - h4.right,
                distFromRightEdge: Math.abs(row.right - badge.right),
                shadowTooltipRight: getComputedStyle(shadowEl, '::after').right,
            };
        }"""
    )
    assert mobile_geom["distFromRightEdge"] < 2
    assert mobile_geom["gapFromTitle"] > 100
    assert mobile_geom["shadowTooltipRight"] == "0px"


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
    expect(modal.locator("#stats-song-subtitle")).to_have_text(
        "#1 · Aurora Borealis — Neon Velvet"
    )
    expect(modal.locator("#stats-song-subtitle .modal-song-rank")).to_have_text("#1")
    expect(modal.locator(".stats-section").nth(1).locator("thead th.num-cell")).to_have_text(
        "Value"
    )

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

    raw_bytes = download.path().read_bytes()
    assert raw_bytes.startswith(b"\xef\xbb\xbf")
    csv_text = download.path().read_text(encoding="utf-8-sig")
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

    # Unified Zipf–Mandelbrot Raw Score summation formula appears in "How it works" directly above Consensus/Conviction boxes
    formula_card = modal.locator("#about-methodology .about-formula-card")
    expect(formula_card).to_be_visible()
    expect(formula_card).to_contain_text("Raw Score")
    expect(formula_card).to_contain_text("∑")
    expect(formula_card).to_contain_text("ws")
    expect(formula_card).to_contain_text("rs + K")
    expect(formula_card).to_contain_text("K = 64(1 − C / 100)4")
    expect(formula_card).to_contain_text("P = 1 + 2(C / 100)6")
    expect(modal.locator(".about-methodology-box.is-consensus h5")).to_have_text(
        "Consensus Mode (0–25)"
    )
    expect(modal.locator(".about-methodology-box.is-conviction h5")).to_have_text(
        "Conviction Mode (75–100)"
    )

    expect(modal.locator("#about-methodology .about-subheading")).to_have_text(
        "Other tuning options"
    )
    expect(modal.locator("#about-methodology ul")).to_contain_text("Artist acclaim boost:")
    expect(modal.locator("#about-methodology ul")).to_contain_text("One song per artist:")

    url_note = modal.locator("#about-methodology p.about-url-note")
    expect(url_note).to_have_text(
        "Every custom slider or toggle change is saved in the URL so you can bookmark or share your exact ranking."
    )

    # Ensure formula sits on one horizontal row above Consensus/Conviction boxes, URL note sits at bottom of section, and nothing overflows
    for viewport in [{"width": 1280, "height": 800}, {"width": 375, "height": 812}]:
        synthetic_page.set_viewport_size(viewport)
        formula_metrics = modal.evaluate(
            """(dlg) => {
                const body = dlg.querySelector('.modal-body');
                const card = dlg.querySelector('.about-formula-card');
                const grid = dlg.querySelector('.about-methodology-grid');
                const listEl = dlg.querySelector('#about-methodology ul');
                const noteEl = dlg.querySelector('#about-methodology p.about-url-note');
                const lhsRect = card.querySelector('.math-fn').getBoundingClientRect();
                const powRect = card.querySelector('.math-pow-group').getBoundingClientRect();
                const cardRect = card.getBoundingClientRect();
                const gridRect = grid.getBoundingClientRect();
                const listRect = listEl.getBoundingClientRect();
                const noteRect = noteEl.getBoundingClientRect();
                return {
                    cardAboveGrid: cardRect.bottom <= gridRect.top + 1,
                    noteBelowList: noteRect.top >= listRect.bottom - 1,
                    singleLineFormula: Math.abs((lhsRect.top + lhsRect.height / 2) - (powRect.top + powRect.height / 2)) < 14,
                    cardScrollWidth: card.scrollWidth,
                    cardClientWidth: card.clientWidth,
                    bodyScrollWidth: body.scrollWidth,
                    bodyClientWidth: body.clientWidth,
                };
            }"""
        )
        assert formula_metrics["cardAboveGrid"] is True
        assert formula_metrics["noteBelowList"] is True
        assert formula_metrics["singleLineFormula"] is True
        assert formula_metrics["cardScrollWidth"] <= formula_metrics["cardClientWidth"] + 1
        assert formula_metrics["bodyScrollWidth"] <= formula_metrics["bodyClientWidth"] + 1


def _measure_review_jump(modal, target_source: str) -> dict:
    return modal.evaluate(
        """(dlg, src) => {
            const scroller = dlg.querySelector('article');
            const header = dlg.querySelector('article > header');
            const closeBtn = header.querySelector('.close-modal');
            const scrollerRect = scroller.getBoundingClientRect();
            const headerRect = header.getBoundingClientRect();
            const closeRect = closeBtn.getBoundingClientRect();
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
                headerPinnedAtTop: Math.abs(headerRect.top - scrollerRect.top) < 2,
                closeBtnVisibleInHeader:
                    closeRect.top >= scrollerRect.top - 1 &&
                    closeRect.bottom <= headerRect.bottom + 1,
                entryOffsetBelowHeader: entryRect ? entryRect.top - headerRect.bottom : null,
                entryFullyVisible: entryRect
                    ? entryRect.top >= headerRect.bottom - 1 && entryRect.bottom <= scrollerRect.bottom
                    : false,
            };
        }""",
        target_source,
    )


def test_reviews_modal_pill_click_targets_and_scrolls_to_source(
    synthetic_page: Page, server_url: str
) -> None:
    """Desktop mouse click and keyboard Enter on source pills jump directly below the sticky header."""
    synthetic_page.set_viewport_size({"width": 1280, "height": 520})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    card_1 = synthetic_page.locator("article.song-card[data-song-id='USRC12600001']")
    target_pill = card_1.locator("button.source-pill").nth(2)
    target_source = target_pill.get_attribute("data-source")
    assert target_source
    target_pill.click()

    modal = synthetic_page.locator("#modal-reviews")
    expect(modal).to_be_visible()
    assert modal.locator("article.review-entry.is-targeted").count() == 0

    scroll_metrics = _measure_review_jump(modal, target_source)
    assert scroll_metrics["scrollHeight"] > scroll_metrics["clientHeight"]
    assert scroll_metrics["scrollTop"] > 0
    assert scroll_metrics["headerPinnedAtTop"] is True
    assert scroll_metrics["closeBtnVisibleInHeader"] is True
    assert scroll_metrics["entryFullyVisible"] is True
    if scroll_metrics["scrollTop"] < scroll_metrics["maxScroll"] - 1:
        assert abs(scroll_metrics["entryOffsetBelowHeader"] - 12) < 4

    # Top-right Close button in sticky header remains immediately clickable without scrolling back up
    modal.locator("article > header .close-modal").click()
    expect(modal).to_be_hidden()

    # Keyboard focus + Enter on a different pill jumps to that publication's review
    kbd_pill = card_1.locator("button.source-pill").nth(3)
    kbd_source = kbd_pill.get_attribute("data-source")
    assert kbd_source
    kbd_pill.focus()
    synthetic_page.keyboard.press("Enter")
    expect(modal).to_be_visible()
    kbd_metrics = _measure_review_jump(modal, kbd_source)
    assert kbd_metrics["scrollTop"] > scroll_metrics["scrollTop"]
    assert kbd_metrics["headerPinnedAtTop"] is True
    assert kbd_metrics["entryFullyVisible"] is True
    if kbd_metrics["scrollTop"] < kbd_metrics["maxScroll"] - 1:
        assert abs(kbd_metrics["entryOffsetBelowHeader"] - 12) < 4

    # Clicking the first pill resets scrollTop to 0
    modal.locator("article > header .close-modal").click()
    card_1.locator("button.source-pill").nth(0).click()
    expect(modal).to_be_visible()
    assert modal.evaluate("(dlg) => dlg.querySelector('article').scrollTop") == 0


def test_mobile_header_stats_single_line_and_touch_pill_jump(
    browser: Browser, server_url: str, synthetic_data_bytes: bytes
) -> None:
    """Touch-enabled iPhone 16 (393px) keeps header/stats tidy and jumps to tapped source pill & inner <b> rank."""
    context = browser.new_context(
        viewport={"width": 393, "height": 852},
        is_mobile=True,
        has_touch=True,
    )
    try:
        page = context.new_page()
        page.route(
            "https://i.ytimg.com/**",
            lambda route: route.fulfill(
                status=200,
                content_type="image/gif",
                body=(
                    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!"
                    b"\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
                ),
            ),
        )
        page.route(
            "**/data/2026/data.json",
            lambda route: route.fulfill(
                status=200,
                content_type="application/json",
                body=synthetic_data_bytes,
            ),
        )
        page.goto(f"{server_url}/2026/")
        page.wait_for_selector("article.song-card")
        page.evaluate("() => document.fonts.ready")

        header_metrics = page.evaluate(
            """() => {
                const title = document.getElementById('site-title');
                const nav = document.querySelector('.nav-actions');
                const tuneIcon = document.querySelector('#open-tune .tune-icon');
                const tuneBtn = document.getElementById('open-tune');
                return {
                    tuneIconDisplay: getComputedStyle(tuneIcon).display,
                    titleHeight: title.getBoundingClientRect().height,
                    titleLineHeight: parseFloat(getComputedStyle(title).lineHeight),
                    titleRight: title.getBoundingClientRect().left + title.scrollWidth,
                    navLeft: nav.getBoundingClientRect().left,
                    tuneFontSize: parseFloat(getComputedStyle(tuneBtn).fontSize),
                };
            }"""
        )
        assert header_metrics["tuneIconDisplay"] == "block"
        assert header_metrics["titleHeight"] < header_metrics["titleLineHeight"] * 1.4
        assert header_metrics["titleRight"] <= header_metrics["navLeft"] - 4
        assert header_metrics["tuneFontSize"] < 18.0

        # Ranking Details on mobile: 1rem side padding + source name & #rank stay on 1 line
        # + locked horizontally (zero horizontal scrollWidth overflow & shadow-rank tooltip stays in bounds)
        card_1 = page.locator("article.song-card[data-song-id='USRC12600001']")
        card_1.locator("[data-action='show-stats']").tap()
        stats_modal = page.locator("#modal-stats")
        expect(stats_modal).to_be_visible()
        shadow_badge = stats_modal.locator(".stats-rank-label.is-shadow").first
        shadow_badge.tap()
        expect(shadow_badge).to_have_attribute("data-tooltip-open", "true")
        stats_metrics = stats_modal.evaluate(
            """(dlg) => {
                const art = dlg.querySelector('article');
                const body = dlg.querySelector('.modal-body');
                const firstText = dlg.querySelector('.stats-source-text');
                const strong = firstText.querySelector('strong');
                const rank = firstText.querySelector('.stats-rank-label');
                const shadow = dlg.querySelector('.stats-rank-label.is-shadow');
                const cb = shadow.offsetParent || art;
                const ar = art.getBoundingClientRect();
                const cbr = cb.getBoundingClientRect();
                const afterStyle = getComputedStyle(shadow, '::after');
                const tipLeft = (cbr.left - ar.left) + (parseFloat(afterStyle.left) || 0);
                const tipRight = tipLeft + (parseFloat(afterStyle.width) || 0);
                art.scrollLeft = 40;
                const scrollLeftAfter = art.scrollLeft;
                return {
                    overflowX: getComputedStyle(art).overflowX,
                    clientWidth: art.clientWidth,
                    scrollWidth: art.scrollWidth,
                    scrollLeftAfter,
                    tipLeft,
                    tipRight,
                    bodyPadLeft: parseFloat(getComputedStyle(body).paddingLeft),
                    rootPx: parseFloat(getComputedStyle(document.documentElement).fontSize),
                    sameLine: Math.abs(rank.getBoundingClientRect().top - strong.getBoundingClientRect().top) < 8,
                };
            }"""
        )
        assert stats_metrics["overflowX"] == "hidden"
        assert stats_metrics["scrollWidth"] == stats_metrics["clientWidth"]
        assert stats_metrics["scrollLeftAfter"] == 0
        assert stats_metrics["tipLeft"] >= 0
        assert stats_metrics["tipRight"] <= stats_metrics["clientWidth"]
        assert abs(stats_metrics["bodyPadLeft"] - stats_metrics["rootPx"]) < 1.0
        assert stats_metrics["sameLine"] is True
        stats_modal.locator("article > header .close-modal").tap()
        expect(stats_modal).to_be_hidden()

        # Use short mobile viewport height (520px) so 5 review entries require scrolling, then tap pill #2
        page.set_viewport_size({"width": 393, "height": 520})
        pill_2 = card_1.locator("button.source-pill").nth(2)
        src_2 = pill_2.get_attribute("data-source")
        assert src_2
        pill_2.tap()

        reviews_modal = page.locator("#modal-reviews")
        expect(reviews_modal).to_be_visible()
        page.evaluate("() => new Promise(requestAnimationFrame)")
        m2 = _measure_review_jump(reviews_modal, src_2)
        assert m2["scrollHeight"] > m2["clientHeight"]
        assert m2["scrollTop"] > 0
        assert m2["headerPinnedAtTop"] is True
        assert m2["closeBtnVisibleInHeader"] is True
        assert m2["entryFullyVisible"] is True
        if m2["scrollTop"] < m2["maxScroll"] - 1:
            assert abs(m2["entryOffsetBelowHeader"] - 12) < 4

        # Tap sticky header Close button directly while scrolled mid-modal
        reviews_modal.locator("article > header .close-modal").tap()
        expect(reviews_modal).to_be_hidden()

        # Tap directly on inner `<b>#rank</b>` child inside pill #3 -> still jumps to pill #3's review
        pill_3 = card_1.locator("button.source-pill").nth(3)
        src_3 = pill_3.get_attribute("data-source")
        assert src_3
        pill_3.locator("b").tap()
        expect(reviews_modal).to_be_visible()
        page.evaluate("() => new Promise(requestAnimationFrame)")
        m3 = _measure_review_jump(reviews_modal, src_3)
        assert m3["scrollTop"] > m2["scrollTop"]
        assert m3["headerPinnedAtTop"] is True
        assert m3["entryFullyVisible"] is True
        if m3["scrollTop"] < m3["maxScroll"] - 1:
            assert abs(m3["entryOffsetBelowHeader"] - 12) < 4

        # Tapping pill #0 resets scrollTop back to 0
        reviews_modal.locator("article > header .close-modal").tap()
        card_1.locator("button.source-pill").nth(0).tap()
        expect(reviews_modal).to_be_visible()
        page.evaluate("() => new Promise(requestAnimationFrame)")
        assert reviews_modal.evaluate("(dlg) => dlg.querySelector('article').scrollTop") == 0
    finally:
        context.close()


def test_song_permalinks_plain_title_copy_button_slug_deep_link_and_scroll_clear(
    synthetic_page: Page, server_url: str
) -> None:
    """Song titles stay plain non-link h3s, Ranking Details copies #artist-song permalinks with custom tuning, and scrolling away clears the URL fragment."""
    synthetic_page.context.grant_permissions(
        ["clipboard-read", "clipboard-write"], origin=server_url
    )
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/?curve=75&artist_boost=1&q=Aurora")
    synthetic_page.wait_for_selector("article.song-card")

    card_1 = synthetic_page.locator("article.song-card[data-song-id='USRC12600001']")
    assert card_1.locator("h3 a").count() == 0
    # Clicking/tapping the plain song title never mutates the browser URL
    initial_url = synthetic_page.url
    card_1.locator("h3").click()
    assert synthetic_page.url == initial_url
    assert synthetic_page.evaluate("() => window.location.hash") == ""

    # Ranking Details modal "Copy song link" copies full shareable URL with custom tuning + readable slug (omitting transient ?q=Aurora)
    card_1.locator("[data-action='show-stats']").click()
    stats_modal = synthetic_page.locator("#modal-stats")
    expect(stats_modal).to_be_visible()
    copy_btn = stats_modal.locator("#stats-copy-song-link")
    expect(copy_btn).to_have_text("Copy song link")
    copy_btn.click()
    expect(copy_btn).to_have_text("Copied!")
    expect(copy_btn).to_have_class("outline secondary copy-link-footer-btn is-copied")
    copied_url = synthetic_page.evaluate("() => navigator.clipboard.readText()")
    assert (
        copied_url
        == f"{server_url}/2026/?curve=75&artist_boost=1#neon-velvet-aurora-borealis"
    )

    # Closing #modal-stats resets "Copied!" back to "Copy song link"
    stats_modal.locator("header .close-modal").click()
    expect(stats_modal).to_be_hidden()
    card_1.locator("[data-action='show-stats']").click()
    expect(copy_btn).to_have_text("Copy song link")
    stats_modal.locator("header .close-modal").click()

    # Discover Track 28's readable slug via Ranking Details Copy song link, then test cold load past initial 25 display limit
    synthetic_page.goto(f"{server_url}/2026/?n=all")
    card_28 = synthetic_page.locator(
        "article.song-card[data-song-id='USRC12600028']"
    )
    card_28.locator("[data-action='show-stats']").click()
    stats_modal.locator("#stats-copy-song-link").click()
    copied_28 = synthetic_page.evaluate("() => navigator.clipboard.readText()")
    track28_slug = copied_28.split("#", 1)[1]
    assert track28_slug and "usrc" not in track28_slug

    synthetic_page.goto(f"{server_url}/2026/?curve=75#{track28_slug}")
    expect(card_28).to_be_visible()
    expect(card_28).to_have_class("song-card is-hash-target")
    in_viewport = card_28.evaluate(
        """(el) => {
            const r = el.getBoundingClientRect();
            return r.top >= 0 && r.top < window.innerHeight;
        }"""
    )
    assert in_viewport is True
    assert synthetic_page.evaluate("() => window.location.hash") == f"#{track28_slug}"

    # Scrolling away (>120px) after the anchor settles clears the #<slug> fragment while keeping ?curve=75 intact
    synthetic_page.wait_for_timeout(160)
    synthetic_page.evaluate("() => window.scrollTo({ top: 0, behavior: 'instant' })")
    synthetic_page.wait_for_function("() => window.location.hash === ''")
    assert synthetic_page.url == f"{server_url}/2026/?curve=75"
    expect(card_28).to_have_class("song-card")

    # Navigating via hashchange to a non-ISRC track's readable slug (#static-youth-ghost-frequency) blocked by min_sources clears exclusion and reveals it
    synthetic_page.goto(f"{server_url}/2026/?min_sources=5")
    synthetic_page.wait_for_selector("article.song-card")
    assert (
        synthetic_page.locator(
            "article.song-card[data-song-id='fallback:static_youth:ghost']"
        ).count()
        == 0
    )
    synthetic_page.evaluate(
        "() => { window.location.hash = '#static-youth-ghost-frequency'; }"
    )
    fallback_card = synthetic_page.locator(
        "article.song-card[data-song-id='fallback:static_youth:ghost']"
    )
    expect(fallback_card).to_be_visible()
    expect(fallback_card).to_have_class("song-card is-hash-target")
