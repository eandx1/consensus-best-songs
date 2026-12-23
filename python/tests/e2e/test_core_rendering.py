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

    # Song 1 (`USRC12600001`) has both video_id and music_id -> embeds video_id
    card_both = synthetic_page.locator("article.song-card[data-song-id='USRC12600001']")
    expect(card_both.locator("lite-youtube")).to_have_attribute("videoid", "dQw4w9WgXcQ")

    # Song 5 (`USRC12600005`) has only music_id -> embeds music_id
    card_music_only = synthetic_page.locator("article.song-card[data-song-id='USRC12600005']")
    expect(card_music_only.locator("lite-youtube")).to_have_attribute("videoid", "fJ9rUzIMcZQ")

    # Song 4 (`fallback:static_youth:ghost`) has no YouTube IDs -> renders placeholder
    card_none = synthetic_page.locator(
        "article.song-card[data-song-id='fallback:static_youth:ghost']"
    )
    expect(card_none.locator("lite-youtube")).to_have_count(0)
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

    # Verify `<lite-youtube nocookie disablenoscript>` preserves exact visual characters in
    # hover tooltip & click-to-play `<iframe title>` without attribute breakout or DoubleClick preconnects
    synthetic_page.wait_for_function("() => Boolean(customElements.get('lite-youtube'))")
    yt_el = xss_card.locator("lite-youtube")
    expected_raw_title = 'Signal <b>Check</b> by Lab <script>window.__xss=1</script> & "Quotes", Inc.'
    assert yt_el.get_attribute("title") == f"Play: {expected_raw_title}"
    assert yt_el.locator("noscript").count() == 0

    yt_el.dispatch_event("pointerover")
    preconnect_hrefs = synthetic_page.evaluate(
        "() => Array.from(document.querySelectorAll('link[rel=\"preconnect\"]'), l => l.href)"
    )
    assert any("youtube-nocookie.com" in h for h in preconnect_hrefs)
    assert not any("doubleclick.net" in h for h in preconnect_hrefs)
    assert not any("www.google.com" in h for h in preconnect_hrefs)

    yt_el.click()
    assert yt_el.evaluate("el => Boolean(el.shadowRoot?.querySelector('iframe'))") is False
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


def test_lite_youtube_title_escaping_across_tooltip_aria_iframe_and_noscript(
    synthetic_page: Page, server_url: str
) -> None:
    """Exercise quote/tag breakout payloads across tooltip `title`, button/poster `aria-label`, `<iframe>`, and `<noscript>`."""
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    synthetic_page.wait_for_function("() => Boolean(customElements.get('lite-youtube'))")

    payload_title = (
        'LOS DESPECHAOS by Tito "El Bambino" & Friends '
        '\'" onload="window.__xss=1" data-injected="1"</noscript><img id="noscript-breakout" src=x onerror="window.__xss=1">'
    )

    result = synthetic_page.evaluate(
        """(payload) => {
            // 1. Standard site configuration (`nocookie` + `disablenoscript`)
            const el = document.createElement('lite-youtube');
            el.setAttribute('nocookie', '');
            el.setAttribute('disablenoscript', '');
            el.setAttribute('videoid', 'dQw4w9WgXcQ');
            el.setAttribute('videotitle', payload);
            document.body.appendChild(el);

            const hostTooltip = el.getAttribute('title');
            const playBtnAria = el.shadowRoot?.querySelector('#playButton')?.getAttribute('aria-label');
            const imgAria = el.shadowRoot?.querySelector('#fallbackPlaceholder')?.getAttribute('aria-label');
            const imgAlt = el.shadowRoot?.querySelector('#fallbackPlaceholder')?.getAttribute('alt');

            // Click to mount live `<iframe>` via `insertAdjacentHTML`
            el.click();
            const ifr = el.shadowRoot?.querySelector('iframe');
            const iframeTitle = ifr?.getAttribute('title');
            const iframeAttrNames = ifr ? Array.from(ifr.attributes, a => a.name).sort() : [];

            // 2. Also exercise `injectSearchNoScript()` (when `disablenoscript` is omitted)
            const elWithNoscript = document.createElement('lite-youtube');
            elWithNoscript.setAttribute('nocookie', '');
            elWithNoscript.setAttribute('videoid', 'dQw4w9WgXcQ');
            elWithNoscript.setAttribute('videotitle', payload);
            document.body.appendChild(elWithNoscript);
            const brokenOutImg = elWithNoscript.querySelector('#noscript-breakout');

            el.remove();
            elWithNoscript.remove();

            return {
                hostTooltip,
                playBtnAria,
                imgAria,
                imgAlt,
                iframeTitle,
                iframeAttrNames,
                hasBrokenOutImg: Boolean(brokenOutImg),
                xssTriggered: Boolean(window.__xss),
            };
        }""",
        payload_title,
    )

    expected_prefixed = f"Play: {payload_title}"
    # Exact raw characters preserved (no `&quot;` or `&lt;` leakage in plain-text attributes)
    assert result["hostTooltip"] == expected_prefixed
    assert result["playBtnAria"] == expected_prefixed
    assert result["imgAria"] == expected_prefixed
    assert result["imgAlt"] == expected_prefixed
    assert "&quot;" not in result["hostTooltip"]
    assert "&lt;" not in result["hostTooltip"]

    # Exact raw characters decoded onto `<iframe title>` with zero injected attributes
    assert result["iframeTitle"] == payload_title
    assert "onload" not in result["iframeAttrNames"]
    assert "data-injected" not in result["iframeAttrNames"]
    assert result["iframeAttrNames"] == [
        "allow",
        "allowfullscreen",
        "credentialless",
        "frameborder",
        "referrerpolicy",
        "src",
        "title",
    ]

    # Even without `disablenoscript`, `</noscript>` cannot break out of `<noscript>`
    assert result["hasBrokenOutImg"] is False
    assert result["xssTriggered"] is False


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
    """`/2026/` reuses preloaded `2026/data.json` without double-fetching, skips `2025/data.json`, and sets `posterloading='eager'` on top 2 cards."""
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

    yt_embeds = synthetic_page.locator("article.song-card lite-youtube")
    assert yt_embeds.nth(0).get_attribute("posterloading") == "eager"
    assert yt_embeds.nth(1).get_attribute("posterloading") == "eager"
    assert yt_embeds.nth(2).get_attribute("posterloading") is None

    # Verify self-hosted `lite-youtube` v1.9.0 custom element upgraded with accessible playButton label
    # and with the top `#frame::before` vignette disabled (`--lite-youtube-frame-shadow-visible: no`)
    synthetic_page.wait_for_function("() => Boolean(customElements.get('lite-youtube'))")
    yt_shadow_info = yt_embeds.nth(0).evaluate(
        """el => {
            const playBtn = el.shadowRoot?.querySelector('#playButton');
            const frame = el.shadowRoot?.querySelector('#frame');
            const beforeStyle = frame ? getComputedStyle(frame, '::before') : null;
            return {
                playAria: playBtn?.getAttribute('aria-label') ?? null,
                frameShadowVar: getComputedStyle(el).getPropertyValue('--lite-youtube-frame-shadow-visible').trim(),
                beforeContent: beforeStyle?.content ?? null,
                beforeBgImage: beforeStyle?.backgroundImage ?? null,
            };
        }"""
    )
    assert yt_shadow_info["playAria"] and "Play:" in yt_shadow_info["playAria"] and "by" in yt_shadow_info["playAria"]
    assert yt_shadow_info["frameShadowVar"] == "no"
    assert yt_shadow_info["beforeContent"] == "none"
    assert yt_shadow_info["beforeBgImage"] == "none"
