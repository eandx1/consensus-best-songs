"""End-to-end tests for the persistent YouTube Mini-Player, queue tracking, and responsive layout."""

from __future__ import annotations

import time

from playwright.sync_api import Browser, Frame, Page, expect

from .conftest import disable_animations

_MOCK_YT_EMBED_HTML = """<!doctype html>
<html>
<head><title>Mock YouTube Embed</title></head>
<body>
<script>
  const initialMatch = location.pathname.match(/\\/embed\\/([^/?]+)/);
  window.__currentVideoId = initialMatch ? decodeURIComponent(initialMatch[1]) : "";
  window.__handshakeDone = false;
  window.__commands = [];

  function sendToParent(payload) {
    window.parent.postMessage(JSON.stringify(payload), "*");
  }

  window.addEventListener("message", (e) => {
    if (typeof e.data !== "string") return;
    let msg;
    try {
      msg = JSON.parse(e.data);
    } catch {
      return;
    }
    if (msg.event === "listening") {
      window.__handshakeDone = true;
      sendToParent({ event: "onReady", info: null });
      sendToParent({ event: "onStateChange", info: 1 });
      return;
    }
    if (msg.event === "command") {
      window.__commands.push({ func: msg.func, args: msg.args || [] });
      if (msg.func === "loadVideoById" && msg.args && msg.args[0]) {
        window.__currentVideoId = msg.args[0];
        sendToParent({ event: "onStateChange", info: 1 });
      } else if (msg.func === "pauseVideo") {
        sendToParent({ event: "onStateChange", info: 2 });
      } else if (msg.func === "playVideo") {
        sendToParent({ event: "onStateChange", info: 1 });
      } else if (msg.func === "__testEmitEnded") {
        sendToParent({ event: "onStateChange", info: 0 });
      } else if (msg.func === "__testEmitError") {
        sendToParent({ event: "onError", info: 150 });
      }
    }
  });
</script>
</body>
</html>
"""


def _install_mock_yt_embed(page: Page) -> None:
    page.route(
        "https://www.youtube-nocookie.com/embed/**",
        lambda route: route.fulfill(
            status=200,
            content_type="text/html",
            body=_MOCK_YT_EMBED_HTML,
        ),
    )


def _get_player_frame(page: Page) -> Frame:
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        for frame in page.frames:
            if "youtube-nocookie.com/embed/" in frame.url:
                return frame
        page.wait_for_timeout(25)
    raise AssertionError("Mini-player YouTube iframe not found")


def _wait_for_player_video_id(page: Page, expected_id: str) -> None:
    frame = _get_player_frame(page)
    frame.wait_for_function(
        "(expected) => window.__handshakeDone && window.__currentVideoId === expected",
        arg=expected_id,
    )


def _emit_mock_player_command(page: Page, func_name: str) -> None:
    page.evaluate(
        """(fn) => {
            const iframe = document.querySelector('#mini-player-frame-wrap iframe');
            iframe.contentWindow.postMessage(
                JSON.stringify({ event: 'command', func: fn, args: [] }),
                '*'
            );
        }""",
        func_name,
    )


def test_mini_player_persistent_iframe_auto_advance_and_skip_missing(
    synthetic_page: Page, server_url: str
) -> None:
    """Single iframe persists across tracks via `loadVideoById`, skips #4 (no YouTube ID), and stops cleanly."""
    _install_mock_yt_embed(synthetic_page)
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)

    # Clicking any card's <lite-youtube> preview while Mini-Player is closed opens Mini-Player at that song
    # without ever mounting an inline card iframe, while keeping desktop hover & mobile play-button overlays intact.
    synthetic_page.wait_for_function("() => Boolean(customElements.get('lite-youtube'))")
    card_2 = synthetic_page.locator("article.song-card[data-song-id='USRC12600002']")
    card_2_yt = card_2.locator("lite-youtube")

    # Desktop (`hover: hover`): play button is hidden at rest (`0`) and appears on hover (`1`)
    synthetic_page.mouse.move(0, 0)
    assert (
        card_2_yt.evaluate(
            "(el) => getComputedStyle(el.shadowRoot.querySelector('#playButton')).opacity"
        )
        == "0"
    )
    card_2_yt.hover()
    assert (
        card_2_yt.evaluate(
            "(el) => getComputedStyle(el.shadowRoot.querySelector('#playButton')).opacity"
        )
        == "1"
    )

    card_2_yt.click()
    assert (
        card_2_yt.evaluate("(el) => Boolean(el.shadowRoot.querySelector('iframe'))")
        is False
    )
    expect(synthetic_page.locator("#mini-player")).to_be_visible()
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#2")
    expect(synthetic_page.locator("#mini-player-title")).to_have_text("Obsidian Crown")
    expect(card_2).to_have_class("song-card is-playing")
    expect(card_2).to_have_attribute("data-playback", "playing")
    expect(card_2_yt).to_have_attribute("title", "Pause: Obsidian Crown by Vespera")
    _wait_for_player_video_id(synthetic_page, "3JZ_D3ELwOQ")

    # While actively playing and hovered on desktop, the Play icon is hidden (`0`) and the Pause overlay is shown (`1`)
    card_2_yt.hover()
    playing_hover_overlay = card_2.evaluate(
        """el => {
            const playBtn = el.querySelector('lite-youtube').shadowRoot.querySelector('#playButton');
            const figAfter = getComputedStyle(el.querySelector('.video-figure'), '::after');
            return {
                playBtnOpacity: getComputedStyle(playBtn).opacity,
                pauseOverlayOpacity: figAfter.opacity,
                playBtnAria: playBtn.getAttribute('aria-label'),
            };
        }"""
    )
    assert playing_hover_overlay["playBtnOpacity"] == "0"
    assert playing_hover_overlay["pauseOverlayOpacity"] == "1"
    assert playing_hover_overlay["playBtnAria"] == "Pause: Obsidian Crown by Vespera"

    # Moving the mouse off the actively playing card keeps the Pause overlay fully visible (`1`) and Play hidden (`0`)
    synthetic_page.mouse.move(0, 0)
    assert (
        card_2.evaluate(
            """el => {
                const playBtn = el.querySelector('lite-youtube').shadowRoot.querySelector('#playButton');
                const figAfter = getComputedStyle(el.querySelector('.video-figure'), '::after');
                return {
                    playOp: getComputedStyle(playBtn).opacity,
                    pauseOp: figAfter.opacity,
                };
            }"""
        )
        == {"playOp": "0", "pauseOp": "1"}
    )

    # Clicking the active song's card thumbnail toggles Pause (swapping hovered overlay back to Play),
    # and clicking again resumes Play (swapping hovered overlay back to Pause) on the same iframe
    card_2_yt.click()
    expect(card_2).to_have_attribute("data-playback", "paused")
    expect(card_2_yt).to_have_attribute("title", "Play: Obsidian Crown by Vespera")
    expect(synthetic_page.locator("#toggle-player-label")).to_have_text("Play")
    expect(synthetic_page.locator("#mini-player-playpause")).to_have_attribute(
        "aria-label", "Play"
    )
    card_2_yt.hover()
    paused_hover_overlay = card_2.evaluate(
        """el => {
            const playBtn = el.querySelector('lite-youtube').shadowRoot.querySelector('#playButton');
            const figAfter = getComputedStyle(el.querySelector('.video-figure'), '::after');
            return {
                playOp: getComputedStyle(playBtn).opacity,
                pauseOp: figAfter.opacity,
            };
        }"""
    )
    assert paused_hover_overlay == {"playOp": "1", "pauseOp": "0"}

    card_2_yt.click()
    expect(card_2).to_have_attribute("data-playback", "playing")
    expect(synthetic_page.locator("#toggle-player-label")).to_have_text("Pause")
    expect(synthetic_page.locator("#mini-player-playpause")).to_have_attribute(
        "aria-label", "Pause"
    )

    # Close Mini-Player and start fresh from #1 via header Play button
    synthetic_page.locator("#mini-player-close").click()
    expect(synthetic_page.locator("#mini-player")).to_be_hidden()

    toggle_btn = synthetic_page.locator("#toggle-player")
    expect(synthetic_page.locator("#toggle-player-label")).to_have_text("Play")
    toggle_btn.click()

    assert (
        card_2_yt.evaluate("(el) => Boolean(el.shadowRoot.querySelector('iframe'))")
        is False
    )

    expect(synthetic_page.locator("#mini-player")).to_be_visible()
    expect(synthetic_page.locator("#toggle-player-label")).to_have_text("Pause")
    expect(synthetic_page.locator("#toggle-player")).to_have_class("is-playing")
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#1")
    expect(synthetic_page.locator("#mini-player-title")).to_have_text("Aurora Borealis")
    expect(synthetic_page.locator("#mini-player-prev")).to_be_disabled()

    # Wait for postMessage handshake and tag the iframe DOM node so we prove it is never recreated
    _wait_for_player_video_id(synthetic_page, "dQw4w9WgXcQ")
    synthetic_page.evaluate(
        "() => { document.querySelector('#mini-player-frame-wrap iframe').__persistentTag = 'keep'; }"
    )

    # Simulate track #1 ending -> advances to #2 ("Obsidian Crown")
    _emit_mock_player_command(synthetic_page, "__testEmitEnded")
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#2")
    expect(synthetic_page.locator("#mini-player-title")).to_have_text("Obsidian Crown")
    _wait_for_player_video_id(synthetic_page, "3JZ_D3ELwOQ")

    # Jump to #5 ("Bundled Echoes"), then click Next -> skips #6 ("Ghost Frequency", no YT ID) to #7
    card_5 = synthetic_page.locator("article.song-card[data-song-id='USRC12600003']")
    card_5.locator("lite-youtube").click()
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#5")
    synthetic_page.locator("#mini-player-next").click()
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#7")
    expect(synthetic_page.locator("#mini-player-title")).to_have_text("Audio Only Drift")
    _wait_for_player_video_id(synthetic_page, "fJ9rUzIMcZQ")
    expect(synthetic_page.locator("#mini-player-status")).to_contain_text(
        "Skipped track without YouTube preview"
    )

    # Exact same <iframe> element was reused across all track changes without reloading
    assert (
        synthetic_page.evaluate(
            "() => document.querySelector('#mini-player-frame-wrap iframe').__persistentTag"
        )
        == "keep"
    )

    # Header & in-player Play/Pause stay 1:1 in sync across both buttons and matching solid-cyan active style
    playpause_btn = synthetic_page.locator("#mini-player-playpause")
    expect(playpause_btn).to_have_attribute("aria-label", "Pause")
    expect(toggle_btn).to_have_attribute("aria-label", "Pause")
    active_colors = synthetic_page.evaluate(
        """() => {
            const h = getComputedStyle(document.getElementById('toggle-player'));
            const p = getComputedStyle(document.getElementById('mini-player-playpause'));
            return { hBg: h.backgroundColor, pBg: p.backgroundColor, hFg: h.color, pFg: p.color };
        }"""
    )
    assert active_colors["hBg"] == active_colors["pBg"]
    assert active_colors["hFg"] == active_colors["pFg"]

    # Pause via in-player button -> both flip to Play
    playpause_btn.click()
    expect(playpause_btn).to_have_attribute("aria-label", "Play")
    expect(toggle_btn).to_have_attribute("aria-label", "Play")
    expect(synthetic_page.locator("#toggle-player-label")).to_have_text("Play")

    # Resume via header button -> both flip back to Pause (without closing the drawer!)
    toggle_btn.click()
    expect(synthetic_page.locator("#mini-player")).to_be_visible()
    expect(playpause_btn).to_have_attribute("aria-label", "Pause")
    expect(toggle_btn).to_have_attribute("aria-label", "Pause")
    expect(synthetic_page.locator("#toggle-player-label")).to_have_text("Pause")

    synthetic_page.locator("#mini-player-prev").click()
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#5")
    _wait_for_player_video_id(synthetic_page, "kJQP7kiw5Fk")

    # Jump to #25 and click Next -> crosses the initial 25-card boundary to #26 and auto-expands pagination
    card_25 = synthetic_page.locator("article.song-card").nth(24)
    card_25.locator("lite-youtube").click()
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#25")
    assert synthetic_page.locator("article.song-card").count() == 25
    synthetic_page.locator("#mini-player-next").click()
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#26")
    assert synthetic_page.locator("article.song-card").count() == 30
    expect(synthetic_page.locator("article.song-card.is-playing .rank-display")).to_have_text(
        "26"
    )

    # Close via top-right X removes the iframe completely and resets header button
    synthetic_page.locator("#mini-player-close").click()
    expect(synthetic_page.locator("#mini-player")).to_be_hidden()
    expect(synthetic_page.locator("#toggle-player-label")).to_have_text("Play")
    expect(toggle_btn).to_have_attribute("aria-label", "Play all")
    assert synthetic_page.locator("#mini-player-frame-wrap iframe").count() == 0


def test_mini_player_error_fallback_to_audio_track_and_auto_skip(
    synthetic_page: Page, server_url: str
) -> None:
    """YouTube `onError` on `video_id` automatically falls back to `music_id`, then skips if all IDs fail."""
    _install_mock_yt_embed(synthetic_page)
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)

    synthetic_page.locator("#toggle-player").click()
    _wait_for_player_video_id(synthetic_page, "dQw4w9WgXcQ")

    # Simulate embed error (150) on `video_id` -> automatically retries `music_id` for Song #1
    _emit_mock_player_command(synthetic_page, "__testEmitError")
    _wait_for_player_video_id(synthetic_page, "9bZkp7q19f0")
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#1")
    expect(synthetic_page.locator("#mini-player-status")).to_contain_text(
        "Switched to audio track"
    )

    # Simulate embed error on fallback `music_id` too -> auto-skips to Song #2
    _emit_mock_player_command(synthetic_page, "__testEmitError")
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#2")
    _wait_for_player_video_id(synthetic_page, "3JZ_D3ELwOQ")


def test_mini_player_live_reranking_follows_song_and_debounces_exclusion(
    synthetic_page: Page, server_url: str
) -> None:
    """Live curve changes keep audio uninterrupted & update rank; zeroing a source debounces then skips to new #N."""
    _install_mock_yt_embed(synthetic_page)
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)

    synthetic_page.locator("#toggle-player").click()
    _wait_for_player_video_id(synthetic_page, "dQw4w9WgXcQ")
    synthetic_page.evaluate(
        "() => { document.querySelector('#mini-player-frame-wrap iframe').__persistentTag = 'live'; }"
    )

    # Move curve to Conviction (95): "Obsidian Crown" takes #1, "Aurora Borealis" moves to #2 uninterrupted
    # and the re-rendered card at #2 preserves `data-playback="playing"`, the Pause overlay (`1`), and "Pause:" title
    synthetic_page.evaluate("window.updateSetting('ranking', 'curve_position', 95)")
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#2")
    expect(synthetic_page.locator("#mini-player-title")).to_have_text("Aurora Borealis")
    rerendered_playing_card = synthetic_page.locator(
        "article.song-card[data-song-id='USRC12600001']"
    )
    expect(rerendered_playing_card).to_have_attribute("data-playback", "playing")
    expect(rerendered_playing_card.locator("lite-youtube")).to_have_attribute(
        "title", "Pause: Aurora Borealis by Neon Velvet"
    )
    assert (
        rerendered_playing_card.evaluate(
            "el => getComputedStyle(el.querySelector('.video-figure'), '::after').opacity"
        )
        == "1"
    )
    assert (
        synthetic_page.evaluate(
            "() => document.querySelector('#mini-player-frame-wrap iframe').__persistentTag"
        )
        == "live"
    )

    # Clicking Next advances from Aurora Borealis's NEW rank (#2 -> #3 "Audio Only Drift" at C=95)
    synthetic_page.locator("#mini-player-next").click()
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#3")
    expect(synthetic_page.locator("#mini-player-title")).to_have_text("Audio Only Drift")

    # Reset back to default Consensus and click card #8 ("Signal <b>Check</b>", Pitchfork-only) to jump queue
    synthetic_page.evaluate("window.updateSetting('ranking', 'curve_position', 25)")
    xss_card = synthetic_page.locator("article.song-card[data-song-id='USRC12600008']")
    xss_card.locator("lite-youtube").click()
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#8")
    expect(synthetic_page.locator("#mini-player-title")).to_have_text("Signal <b>Check</b>")
    assert synthetic_page.locator("#mini-player-title b").count() == 0
    # Long artist name gets right-side fade mask (`.is-overflowing`) + full hover tooltip without shrinking stage
    expect(synthetic_page.locator("#mini-player-artist")).to_have_class(
        "mini-player-artist is-overflowing"
    )
    assert "Quotes" in (
        synthetic_page.locator("#mini-player-artist").get_attribute("title") or ""
    )
    assert (
        xss_card.locator("lite-youtube").evaluate(
            "(el) => Boolean(el.shadowRoot.querySelector('iframe'))"
        )
        is False
    )

    # Zero out Pitchfork weight -> #8 is immediately excluded (#—) and after ~350ms settle advances to new #8
    synthetic_page.evaluate("window.updateSetting('source_weight', 'Pitchfork', 0)")
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#—")
    expect(synthetic_page.locator("#mini-player-title")).to_have_text(
        "Track 09", timeout=2500
    )
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#8")
    _wait_for_player_video_id(synthetic_page, "vid00000009")


def test_mini_player_responsive_geometry_no_overlap_desktop_and_mobile(
    synthetic_page: Page, server_url: str
) -> None:
    """Desktop bottom-right PiP clears `#live-tune-bar` & `#fixed-btt`; mobile top shelf clears header & bottom bar."""
    _install_mock_yt_embed(synthetic_page)
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/?curve=60")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)

    # Open both live-tune bar and mini-player, and scroll down so #fixed-btt appears
    synthetic_page.locator("#open-tune").click()
    synthetic_page.locator("#modal-tune [data-action='minimize-tune']").first.click()
    synthetic_page.locator("#toggle-player").click()
    synthetic_page.evaluate("() => window.scrollTo({ top: 1000, behavior: 'instant' })")
    expect(synthetic_page.locator("#fixed-btt")).to_have_class("secondary btt-trigger visible")

    desktop_boxes = synthetic_page.evaluate(
        """() => {
            const p = document.getElementById('mini-player').getBoundingClientRect();
            const stage = document.querySelector('.mini-player-stage').getBoundingClientRect();
            const body = document.querySelector('.mini-player-body').getBoundingClientRect();
            const closeBtn = document.getElementById('mini-player-close').getBoundingClientRect();
            const l = document.getElementById('live-tune-bar').getBoundingClientRect();
            const b = document.getElementById('fixed-btt').getBoundingClientRect();
            return {
                pos: getComputedStyle(document.getElementById('mini-player')).position,
                playerBottom: p.bottom,
                playerLeft: p.left,
                playerTop: p.top,
                playerRight: p.right,
                stageW: stage.width,
                stageH: stage.height,
                stageRight: stage.right,
                bodyLeft: body.left,
                closeTopOffset: closeBtn.top - p.top,
                closeRightOffset: p.right - closeBtn.right,
                liveTop: l.top,
                bttBottom: b.bottom,
                bttRight: b.right,
            };
        }"""
    )
    assert desktop_boxes["pos"] == "fixed"
    assert desktop_boxes["playerBottom"] <= desktop_boxes["liveTop"]
    assert desktop_boxes["bttBottom"] <= desktop_boxes["playerTop"]
    # Desktop embeds at >=356x200 on 1280px so full YouTube controls (volume, CC, gear, fullscreen) appear
    assert desktop_boxes["stageW"] >= 350
    assert desktop_boxes["stageH"] >= 195
    # Desktop uses horizontal split-shelf layout: video on left, controls on right, X in top-right corner
    assert desktop_boxes["stageRight"] <= desktop_boxes["bodyLeft"]
    assert desktop_boxes["closeTopOffset"] < 20
    assert desktop_boxes["closeRightOffset"] < 20

    # Verify `#mini-player-locate` never clips or overflows `.mini-player-body` across all desktop/tablet widths
    for vw in (1440, 1280, 1025, 768):
        synthetic_page.set_viewport_size({"width": vw, "height": 800})
        fit = synthetic_page.evaluate(
            """() => {
                const body = document.querySelector('.mini-player-body').getBoundingClientRect();
                const locate = document.getElementById('mini-player-locate').getBoundingClientRect();
                const nextBtn = document.getElementById('mini-player-next').getBoundingClientRect();
                return { locateRight: locate.right, bodyRight: body.right, gap: locate.left - nextBtn.right };
            }"""
        )
        assert fit["locateRight"] <= fit["bodyRight"] + 0.5, f"Locate clipped at {vw}px: {fit}"
        assert fit["gap"] >= 8, f"Controls cramped at {vw}px: {fit}"

    # Check iPhone 16 (393x852): video stage is true 16:9 (>=195px wide), iframe fills 100%, controls don't overflow
    synthetic_page.set_viewport_size({"width": 393, "height": 852})
    iphone16_metrics = synthetic_page.evaluate(
        """() => {
            const p = document.getElementById('mini-player').getBoundingClientRect();
            const body = document.querySelector('.mini-player-body').getBoundingClientRect();
            const stage = document.querySelector('.mini-player-stage').getBoundingClientRect();
            const iframe = document.querySelector('#mini-player-frame-wrap iframe').getBoundingClientRect();
            const locate = document.getElementById('mini-player-locate').getBoundingClientRect();
            return {
                stageW: stage.width,
                stageH: stage.height,
                iframeW: iframe.width,
                iframeH: iframe.height,
                locateRight: locate.right,
                bodyRight: body.right,
                playerRight: p.right,
            };
        }"""
    )
    assert iphone16_metrics["stageW"] >= 195
    assert abs((iphone16_metrics["stageW"] / iphone16_metrics["stageH"]) - (16 / 9)) < 0.06
    assert abs(iphone16_metrics["iframeH"] - iphone16_metrics["stageH"]) < 2.5
    assert iphone16_metrics["locateRight"] <= iphone16_metrics["bodyRight"] + 0.5
    assert iphone16_metrics["locateRight"] <= iphone16_metrics["playerRight"]

    # Switch to 375x812 mobile: header stays single-line, player sticks at top=0 without overlapping bottom live bar
    synthetic_page.set_viewport_size({"width": 375, "height": 812})
    synthetic_page.evaluate("() => window.scrollTo({ top: 0, behavior: 'instant' })")
    mobile_top = synthetic_page.evaluate(
        """() => {
            const title = document.getElementById('site-title');
            return {
                titleHeight: title.getBoundingClientRect().height,
                titleLineHeight: parseFloat(getComputedStyle(title).lineHeight),
            };
        }"""
    )
    assert mobile_top["titleHeight"] < mobile_top["titleLineHeight"] * 1.4

    synthetic_page.evaluate("() => window.scrollTo({ top: 900, behavior: 'instant' })")
    mobile_scrolled = synthetic_page.evaluate(
        """() => {
            const p = document.getElementById('mini-player').getBoundingClientRect();
            const l = document.getElementById('live-tune-bar').getBoundingClientRect();
            return {
                pos: getComputedStyle(document.getElementById('mini-player')).position,
                playerTop: p.top,
                playerBottom: p.bottom,
                liveTop: l.top,
            };
        }"""
    )
    assert mobile_scrolled["pos"] == "sticky"
    assert abs(mobile_scrolled["playerTop"]) <= 1.0
    assert mobile_scrolled["liveTop"] - mobile_scrolled["playerBottom"] > 450


def test_mobile_touch_card_play_button_slightly_visible_and_taps_into_mini_player(
    browser: Browser, server_url: str, synthetic_data_bytes: bytes
) -> None:
    """On touch devices (`hover: none`), card play buttons stay subtly visible (`0.25`) and tap into Mini-Player (`1.0` Pause)."""
    ctx = browser.new_context(
        viewport={"width": 393, "height": 852},
        has_touch=True,
        is_mobile=True,
        color_scheme="dark",
    )
    try:
        page = ctx.new_page()
        page.route(
            "**/data/2026/data.json",
            lambda route: route.fulfill(
                status=200,
                content_type="application/json",
                body=synthetic_data_bytes,
            ),
        )
        page.route(
            "https://i.ytimg.com/**",
            lambda route: route.fulfill(status=200, content_type="image/gif", body=b""),
        )
        _install_mock_yt_embed(page)

        page.goto(f"{server_url}/2026/")
        page.wait_for_selector("article.song-card")
        disable_animations(page)
        page.wait_for_function("() => Boolean(customElements.get('lite-youtube'))")

        first_yt = page.locator("article.song-card lite-youtube").first
        opacity = float(
            first_yt.evaluate(
                "(el) => getComputedStyle(el.shadowRoot.querySelector('#playButton')).opacity"
            )
        )
        assert abs(opacity - 0.25) < 0.02

        first_yt.tap()
        expect(page.locator("#mini-player")).to_be_visible()
        expect(page.locator("#mini-player-rank")).to_have_text("#1")
        assert (
            first_yt.evaluate("(el) => Boolean(el.shadowRoot.querySelector('iframe'))")
            is False
        )
        mobile_playing_overlay = page.locator("article.song-card").first.evaluate(
            """el => {
                const playBtn = el.querySelector('lite-youtube').shadowRoot.querySelector('#playButton');
                const figAfter = getComputedStyle(el.querySelector('.video-figure'), '::after');
                return {
                    playOp: parseFloat(getComputedStyle(playBtn).opacity),
                    pauseOp: parseFloat(figAfter.opacity),
                };
            }"""
        )
        assert mobile_playing_overlay["playOp"] == 0.0
        assert mobile_playing_overlay["pauseOp"] == 1.0
    finally:
        ctx.close()


def test_keyboard_activation_on_card_video_opens_and_toggles_mini_player(
    synthetic_page: Page, server_url: str
) -> None:
    """Keyboard Enter/Space on a card's `#playButton` opens Mini-Player and retains focus to toggle Pause."""
    _install_mock_yt_embed(synthetic_page)
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)
    synthetic_page.wait_for_function("() => Boolean(customElements.get('lite-youtube'))")

    card_1 = synthetic_page.locator("article.song-card").first
    card_1.locator("lite-youtube").evaluate(
        "(el) => el.shadowRoot.querySelector('#playButton').focus()"
    )
    assert (
        card_1.locator("lite-youtube").evaluate(
            "(el) => getComputedStyle(el.shadowRoot.querySelector('#playButton')).opacity"
        )
        == "1"
    )

    synthetic_page.keyboard.press("Enter")
    expect(synthetic_page.locator("#mini-player")).to_be_visible()
    expect(card_1).to_have_attribute("data-playback", "playing")
    _wait_for_player_video_id(synthetic_page, "dQw4w9WgXcQ")

    # Focus stays on `#playButton` after keyboard activation (`e.detail === 0`), so Space toggles Pause
    assert (
        card_1.locator("lite-youtube").evaluate(
            "(el) => el.shadowRoot.activeElement?.id === 'playButton'"
        )
        is True
    )
    synthetic_page.keyboard.press("Space")
    expect(card_1).to_have_attribute("data-playback", "paused")
    expect(synthetic_page.locator("#toggle-player-label")).to_have_text("Play")
