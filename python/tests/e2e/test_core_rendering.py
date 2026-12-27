"""Core rendering, path routing, progressive loading, media links, and XSS tests."""

from __future__ import annotations

from playwright.sync_api import Page, expect


def test_root_redirect_preserves_query_parameters(
    synthetic_page: Page, server_url: str
) -> None:
    """Visiting `/` redirects (`307`) to `/2026/` while preserving query parameters."""
    synthetic_page.goto(f"{server_url}/?curve=95")
    synthetic_page.wait_for_selector("article.song-card")
    assert "/2026/?curve=95" in synthetic_page.url
    expect(synthetic_page.locator("article.song-card").first.locator("h3")).to_have_text(
        "Obsidian Crown"
    )


def test_initial_25_cards_and_progressive_show_all_pagination(
    synthetic_page: Page, server_url: str
) -> None:
    """Default view renders top 25 of 30 songs; clicking Show All (5) displays all 30 and syncs `?n=`."""
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    assert synthetic_page.locator("article.song-card").count() == 25
    load_more = synthetic_page.locator("#load-more")
    expect(load_more).to_be_visible()
    expect(load_more).to_have_text("Show All (5)")

    load_more.click()
    assert synthetic_page.locator("article.song-card").count() == 30
    expect(load_more).to_be_hidden()
    assert "n=all" in synthetic_page.url


def test_video_embed_priority_music_fallback_and_placeholder(
    synthetic_page: Page, server_url: str
) -> None:
    """Cards prefer `youtube.video_id`, fall back to `youtube.music_id`, and render placeholder when absent."""
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    # Song 1 (`USRC12600001`) has both video_id and music_id -> previews video_id (`hqdefault.webp` + `hqdefault.jpg`)
    card_both = synthetic_page.locator("article.song-card[data-song-id='USRC12600001']")
    preview_both = card_both.locator("button.video-preview")
    expect(preview_both).to_have_attribute("data-videoid", "dQw4w9WgXcQ")
    expect(preview_both.locator("source[type='image/webp']")).to_have_attribute(
        "srcset", "https://i.ytimg.com/vi_webp/dQw4w9WgXcQ/hqdefault.webp"
    )
    expect(preview_both.locator("img")).to_have_attribute(
        "src", "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg"
    )

    # Song 5 (`USRC12600005`) has only music_id -> previews music_id
    card_music_only = synthetic_page.locator("article.song-card[data-song-id='USRC12600005']")
    expect(card_music_only.locator("button.video-preview")).to_have_attribute(
        "data-videoid", "fJ9rUzIMcZQ"
    )

    # Song 4 (`fallback:static_youth:ghost`) has no YouTube IDs -> renders placeholder
    card_none = synthetic_page.locator(
        "article.song-card[data-song-id='fallback:static_youth:ghost']"
    )
    expect(card_none.locator("button.video-preview")).to_have_count(0)
    expect(card_none.locator(".video-placeholder")).to_contain_text("Preview unavailable")


def test_ranked_unranked_and_hybrid_citation_badges_and_7_listen_platforms(
    synthetic_page: Page, server_url: str
) -> None:
    """Cards render `.source-pill` chips with `<b>#rank</b>` / `<b>Top N</b>`, header W10 lockup, and all 7 Listen links."""
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    # Header branding lockup: H1 "The Stereo Record", W10 logo, and 2026 year badge
    expect(synthetic_page.locator("h1#site-title")).to_have_text("The Stereo Record")
    expect(synthetic_page.locator("#site-year-pill")).to_have_text("2026")
    assert (
        synthetic_page.locator("svg.brand-mark use").get_attribute("href")
        == "#logo-w10"
    )

    card_1 = synthetic_page.locator("article.song-card[data-song-id='USRC12600001']")
    assert card_1.locator(".song-sources button.source-pill").count() == 5
    sources_text = card_1.locator(".song-sources").inner_text()
    assert "Pitchfork #4" in sources_text
    assert "Guardian #3" in sources_text
    assert "Rough Trade Top 60" in sources_text

    # All 7 Listen platforms rendered simultaneously on Song 1
    listen_links = card_1.locator(".listen-nav a")
    labels = [txt.strip() for txt in listen_links.all_text_contents()]
    assert labels == [
        "YouTube",
        "YTM",
        "Spotify",
        "Apple",
        "Bandcamp",
        "SoundCloud",
        "Other",
    ]
    for i in range(listen_links.count()):
        link = listen_links.nth(i)
        assert link.get_attribute("target") == "_blank"
        assert link.get_attribute("rel") == "noopener noreferrer"

    # Hybrid Guardian unnumbered citation renders as `Guardian Top N` using max ranked slot (3 in fixture)
    card_hybrid = synthetic_page.locator("article.song-card[data-song-id='USRC12600003']")
    assert "Guardian Top 3" in card_hybrid.locator(".song-sources").inner_text()


def test_xss_escaping_in_song_cards_and_modals(
    synthetic_page: Page, server_url: str
) -> None:
    """HTML tags in artist, title, and review quotes are rendered strictly as escaped text."""
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    assert synthetic_page.evaluate("() => window.__xss") is None
    xss_card = synthetic_page.locator("article.song-card[data-song-id='USRC12600008']")
    expect(xss_card.locator("h3")).to_have_text("Signal <b>Check</b>")
    assert xss_card.locator("h3 b").count() == 0
    assert xss_card.locator("h4 script").count() == 0

    # Verify native `<button class="video-preview">` preserves exact visual characters in
    # hover `title` / `aria-label` & Mini-Player `<iframe title>` without attribute breakout or DoubleClick preconnects
    preview_btn = xss_card.locator("button.video-preview")
    expected_raw_title = 'Signal <b>Check</b> by Lab <script>window.__xss=1</script> & "Quotes", Inc.'
    assert preview_btn.get_attribute("title") == f"Play: {expected_raw_title}"
    assert preview_btn.get_attribute("aria-label") == f"Play: {expected_raw_title}"
    assert preview_btn.get_attribute("data-video-title") == expected_raw_title

    preview_btn.dispatch_event("pointerover")
    preconnect_hrefs = synthetic_page.evaluate(
        "() => Array.from(document.querySelectorAll('link[rel=\"preconnect\"]'), l => l.href)"
    )
    assert any("youtube-nocookie.com" in h for h in preconnect_hrefs)
    assert any("s.ytimg.com" in h for h in preconnect_hrefs)
    assert not any("doubleclick.net" in h for h in preconnect_hrefs)
    assert not any("www.google.com" in h for h in preconnect_hrefs)

    preview_btn.click()
    assert xss_card.locator("iframe").count() == 0
    iframe_info = synthetic_page.evaluate(
        """() => {
            const ifr = document.querySelector('#mini-player-frame-wrap iframe');
            return ifr ? { title: ifr.getAttribute('title'), src: ifr.getAttribute('src') } : null;
        }"""
    )
    assert iframe_info is not None
    assert iframe_info["title"] == expected_raw_title
    assert iframe_info["src"].startswith("https://www.youtube-nocookie.com/embed/CevxZvSJLk8?")
    assert synthetic_page.evaluate("() => window.__xss") is None

    xss_card.locator("[data-action='show-reviews']").first.click()
    quote_block = synthetic_page.locator("#reviews-content blockquote").first
    expect(quote_block).to_contain_text("<img src=x onerror=alert(1)>")
    assert quote_block.locator("img").count() == 0


def test_missing_120x90_webp_poster_falls_back_to_hqdefault_jpeg(
    synthetic_page: Page, server_url: str
) -> None:
    """When YouTube returns a 120x90 missing-WebP placeholder on `vi_webp`, `<source type='image/webp'>` is removed so `hqdefault.jpg` loads."""
    svg_120x90 = b'<svg xmlns="http://www.w3.org/2000/svg" width="120" height="90"></svg>'
    svg_480x360 = b'<svg xmlns="http://www.w3.org/2000/svg" width="480" height="360"></svg>'

    def handle_ytimg(route) -> None:
        url = route.request.url
        if "vi_webp/dQw4w9WgXcQ/" in url:
            route.fulfill(status=200, content_type="image/svg+xml", body=svg_120x90)
        else:
            route.fulfill(status=200, content_type="image/svg+xml", body=svg_480x360)

    synthetic_page.route("https://i.ytimg.com/**", handle_ytimg)
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    card_1_preview = synthetic_page.locator(
        "article.song-card[data-song-id='USRC12600001'] button.video-preview"
    )
    card_2_preview = synthetic_page.locator(
        "article.song-card[data-song-id='USRC12600002'] button.video-preview"
    )

    # Song 1 received a 120x90 WebP placeholder -> `<source type="image/webp">` removed and 480x360 JPEG loaded
    expect(card_1_preview.locator("source[type='image/webp']")).to_have_count(0)
    synthetic_page.wait_for_function(
        "() => document.querySelector(\"article.song-card[data-song-id='USRC12600001'] button.video-preview img\")?.naturalWidth === 480"
    )
    assert (
        card_1_preview.locator("img").evaluate("img => img.currentSrc")
        == "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg"
    )

    # Song 2 received a full 480x360 WebP poster -> `<source type="image/webp">` stays intact
    expect(card_2_preview.locator("source[type='image/webp']")).to_have_count(1)


def test_data_load_failure_renders_clean_error_state(
    page: Page, server_url: str
) -> None:
    """HTTP 500 on `data.json` displays the friendly error card and hides the pagination button."""
    page.route(
        "**/data/2026/data.json",
        lambda route: route.fulfill(status=500, body="Internal Server Error"),
    )
    page.goto(f"{server_url}/2026/")
    error_card = page.locator(".error-state")
    expect(error_card).to_be_visible()
    expect(error_card.locator("h3")).to_have_text("Unable to load song data")
    expect(page.locator("#load-more")).to_be_hidden()


def test_vercel_analytics_gated_off_on_localhost(
    synthetic_page: Page, server_url: str
) -> None:
    """On non-production hosts (`127.0.0.1`), `window.va` stub exists without requesting `/_vercel/insights/script.js`."""
    insights_requests: list[str] = []
    synthetic_page.on(
        "request",
        lambda req: insights_requests.append(req.url)
        if "/_vercel/insights/" in req.url
        else None,
    )

    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    assert insights_requests == []
    assert (
        synthetic_page.locator('script[src="/_vercel/insights/script.js"]').count() == 0
    )
    assert synthetic_page.evaluate("() => typeof window.va") == "function"


def test_preload_reuse_year_isolation_and_eager_lcp_posters(
    synthetic_page: Page, server_url: str
) -> None:
    """`/2026/` reuses preloaded `2026/data.json` without double-fetching, skips `2025/data.json`, and sets `loading='eager'` on top 5 desktop / top 2 mobile card posters."""
    data_2026_requests: list[str] = []
    data_2025_requests: list[str] = []
    preload_warnings: list[str] = []

    def on_request(req) -> None:
        if "/data/2026/data.json" in req.url:
            data_2026_requests.append(req.url)
        elif "/data/2025/data.json" in req.url:
            data_2025_requests.append(req.url)

    def on_console(msg) -> None:
        if "preload" in msg.text.lower() or msg.type == "error":
            preload_warnings.append(f"{msg.type}: {msg.text}")

    synthetic_page.on("request", on_request)
    synthetic_page.on("console", on_console)

    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    assert len(data_2026_requests) == 1, f"Expected single preloaded fetch, got {data_2026_requests}"
    assert data_2025_requests == []
    assert preload_warnings == []

    # Default Playwright viewport is desktop (`1280x720`, `>= 960px`) -> top 5 cards use `loading="eager"`
    previews = synthetic_page.locator("article.song-card button.video-preview")
    for eager_idx in range(5):
        assert previews.nth(eager_idx).locator("img").get_attribute("loading") == "eager"
    assert previews.nth(5).locator("img").get_attribute("loading") == "lazy"

    # Verify native `.video-preview` button has accessible `Play: <Song> by <Artist>` label and zero top vignette (`::before`)
    preview_info = previews.nth(0).evaluate(
        """el => {
            const beforeStyle = getComputedStyle(el, '::before');
            return {
                playAria: el.getAttribute('aria-label'),
                beforeContent: beforeStyle.content,
                beforeBgImage: beforeStyle.backgroundImage,
            };
        }"""
    )
    assert (
        preview_info["playAria"]
        and "Play:" in preview_info["playAria"]
        and "by" in preview_info["playAria"]
    )
    assert preview_info["beforeContent"] == "none"
    assert preview_info["beforeBgImage"] == "none"

    # Stacked 1-column layout (`< 960px`) -> only top 2 cards use `loading="eager"`, 3rd+ use `loading="lazy"`
    synthetic_page.set_viewport_size({"width": 840, "height": 900})
    synthetic_page.reload()
    synthetic_page.wait_for_selector("article.song-card")
    midrange_layout = synthetic_page.evaluate(
        """() => {
            const rv = document.getElementById('ranking-view').getBoundingClientRect();
            const cardLayout = getComputedStyle(document.querySelector('.song-card-layout')).flexDirection;
            return { rvWidth: rv.width, rvLeft: rv.left, rvRight: window.innerWidth - rv.right, cardLayout };
        }"""
    )
    assert midrange_layout["cardLayout"] == "column"
    assert midrange_layout["rvWidth"] <= 680.5
    assert abs(midrange_layout["rvLeft"] - midrange_layout["rvRight"]) <= 1.5

    synthetic_page.set_viewport_size({"width": 960, "height": 900})
    row_layout = synthetic_page.evaluate(
        "() => getComputedStyle(document.querySelector('.song-card-layout')).flexDirection"
    )
    assert row_layout == "row"

    synthetic_page.set_viewport_size({"width": 393, "height": 852})
    synthetic_page.reload()
    synthetic_page.wait_for_selector("article.song-card")
    mobile_previews = synthetic_page.locator("article.song-card button.video-preview")
    assert mobile_previews.nth(0).locator("img").get_attribute("loading") == "eager"
    assert mobile_previews.nth(1).locator("img").get_attribute("loading") == "eager"
    assert mobile_previews.nth(2).locator("img").get_attribute("loading") == "lazy"


def test_csp_and_security_headers_zero_violations_across_views_and_3d_map(
    synthetic_page: Page, server_url: str
) -> None:
    """Verify vercel.json CSP & security headers cause zero violations across ranking, player, Year in Data, and 3D map."""
    csp_errors: list[str] = []
    page_errors: list[str] = []

    synthetic_page.add_init_script(
        """
        window.__cspViolations = [];
        document.addEventListener('securitypolicyviolation', (e) => {
            window.__cspViolations.push(`${e.violatedDirective}: ${e.blockedURI}`);
        });
        """
    )
    synthetic_page.on(
        "console",
        lambda msg: csp_errors.append(msg.text)
        if "content security policy" in msg.text.lower()
        else None,
    )
    synthetic_page.on("pageerror", lambda err: page_errors.append(str(err)))

    resp = synthetic_page.goto(f"{server_url}/2026/")
    assert resp is not None
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert "content-security-policy" in resp.headers
    synthetic_page.wait_for_selector("article.song-card")

    # Exercise YouTube nocookie iframe mount + Year in Data + 3D Taste Space page under CSP
    synthetic_page.locator("article.song-card button.video-preview").first.click()
    synthetic_page.wait_for_selector("#mini-player-frame-wrap iframe")
    assert synthetic_page.evaluate("() => window.__cspViolations") == []

    synthetic_page.goto(f"{server_url}/2026/year-in-data/")
    synthetic_page.wait_for_selector("#year-data-content .yd-kpi-grid")
    assert synthetic_page.evaluate("() => window.__cspViolations") == []

    synthetic_page.goto(f"{server_url}/analysis/2026/taste-space-3d.html")
    synthetic_page.wait_for_selector("canvas")
    assert synthetic_page.evaluate("() => window.__cspViolations") == []
    assert csp_errors == []
    assert page_errors == []

