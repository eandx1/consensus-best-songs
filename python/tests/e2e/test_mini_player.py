"""End-to-end tests for in-card video playback, auto-docking Mini-Player, queue tracking, and landscape theater."""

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
      } else if (msg.func === "__testEmitPaused") {
        sendToParent({ event: "onStateChange", info: 2 });
      } else if (msg.func === "__testEmitPlaying") {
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


def _assert_player_aligned_over_card(page: Page, song_id: str) -> None:
    diff = page.evaluate(
        """(sid) => {
            const p = document.getElementById('mini-player').getBoundingClientRect();
            const slot = document.querySelector(`article.song-card[data-song-id="${sid}"] .video-figure`).getBoundingClientRect();
            return {
                pos: getComputedStyle(document.getElementById('mini-player')).position,
                dTop: Math.abs(p.top - slot.top),
                dLeft: Math.abs(p.left - slot.left),
                dWidth: Math.abs(p.width - slot.width),
                dHeight: Math.abs(p.height - slot.height),
                bodyDisplay: getComputedStyle(document.querySelector('.mini-player-body')).display,
            };
        }""",
        song_id,
    )
    assert diff["pos"] == "absolute"
    assert diff["bodyDisplay"] == "none"
    assert diff["dTop"] < 1.5, diff
    assert diff["dLeft"] < 1.5, diff
    assert diff["dWidth"] < 1.5, diff
    assert diff["dHeight"] < 1.5, diff


def test_in_card_playback_auto_dock_on_scroll_and_persistent_auto_advance(
    synthetic_page: Page, server_url: str
) -> None:
    """Clicking a card plays over its slot (`data-mode='card'`), auto-docks on scroll while playing, and auto-advances."""
    _install_mock_yt_embed(synthetic_page)
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)

    # Header has no redundant `#toggle-player` button
    assert synthetic_page.locator("#toggle-player").count() == 0

    # Desktop (`hover: hover`): Play badge (`::after`) is hidden at rest (`0`) and appears on hover (`1`)
    card_1 = synthetic_page.locator("article.song-card[data-song-id='USRC12600001']")
    card_1_yt = card_1.locator("button.video-preview")
    synthetic_page.mouse.move(0, 0)
    assert (
        card_1_yt.evaluate("(el) => getComputedStyle(el, '::after').opacity") == "0"
    )
    card_1_yt.hover()
    hover_before_play = card_1_yt.evaluate(
        """(el) => {
            const s = getComputedStyle(el, '::after');
            return { opacity: s.opacity, bg: s.backgroundImage };
        }"""
    )
    assert hover_before_play["opacity"] == "1"
    assert "M45 24 27 14v20" in hover_before_play["bg"]

    # Click Card #1 -> `#mini-player` opens in `data-mode="card"` directly over Card #1's `.video-figure`
    card_1_yt.click()
    assert card_1.locator("iframe").count() == 0
    expect(synthetic_page.locator("#mini-player")).to_be_visible()
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "card"
    )
    expect(card_1).to_have_class("song-card is-playing")
    expect(card_1).to_have_attribute("data-playback", "playing")
    expect(card_1).to_have_attribute("data-player-in-card", "true")
    assert card_1_yt.evaluate("(el) => getComputedStyle(el).visibility") == "hidden"
    _wait_for_player_video_id(synthetic_page, "dQw4w9WgXcQ")
    _assert_player_aligned_over_card(synthetic_page, "USRC12600001")

    # Tag the iframe DOM node so we prove it is NEVER recreated or reparented across modes or tracks
    synthetic_page.evaluate(
        "() => { document.querySelector('#mini-player-frame-wrap iframe').__persistentTag = 'keep'; }"
    )

    # Opening `#filter-deck` shifts Card #1 downward; ResizeObserver keeps `data-mode="card"` pixel-locked
    synthetic_page.locator("#toggle-search").click()
    expect(synthetic_page.locator("#filter-deck")).to_be_visible()
    _assert_player_aligned_over_card(synthetic_page, "USRC12600001")
    synthetic_page.locator("#toggle-search").click()
    expect(synthetic_page.locator("#filter-deck")).to_be_hidden()

    # If PAUSED while in-card, scrolling away does NOT pop up the floating docked mini-player
    _emit_mock_player_command(synthetic_page, "__testEmitPaused")
    expect(card_1).to_have_attribute("data-playback", "paused")
    synthetic_page.evaluate(
        "() => window.scrollTo({ top: 1100, behavior: 'instant' })"
    )
    synthetic_page.evaluate("() => new Promise((r) => requestAnimationFrame(r))")
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "card"
    )

    # Scroll back to top and resume playing -> scrolling away while PLAYING auto-docks to `data-mode="docked"`
    synthetic_page.evaluate("() => window.scrollTo({ top: 0, behavior: 'instant' })")
    synthetic_page.evaluate("() => new Promise((r) => requestAnimationFrame(r))")
    _emit_mock_player_command(synthetic_page, "__testEmitPlaying")
    expect(card_1).to_have_attribute("data-playback", "playing")

    synthetic_page.evaluate(
        "() => window.scrollTo({ top: 1100, behavior: 'instant' })"
    )
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "docked"
    )
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#1")
    expect(synthetic_page.locator("#mini-player-title")).to_have_text("Aurora Borealis")
    expect(synthetic_page.locator("#mini-player-prev")).to_be_disabled()
    assert card_1.get_attribute("data-player-in-card") is None
    # When docked (not covering card), Card #1's Pause overlay badge (`::after`) is 100% visible
    assert (
        card_1_yt.evaluate("(el) => getComputedStyle(el, '::after').opacity") == "1"
    )

    # Pause & Resume via docked Mini-Player button keeps Mini-Player docked while scrolled away
    playpause_btn = synthetic_page.locator("#mini-player-playpause")
    expect(playpause_btn).to_have_attribute("aria-label", "Pause")
    playpause_btn.click()
    expect(playpause_btn).to_have_attribute("aria-label", "Play")
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "docked"
    )
    playpause_btn.click()
    expect(playpause_btn).to_have_attribute("aria-label", "Pause")

    # Scrolling back to top (>= 65% visible) automatically undocks back into Card #1 (`data-mode="card"`)
    synthetic_page.evaluate("() => window.scrollTo({ top: 0, behavior: 'instant' })")
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "card"
    )
    _assert_player_aligned_over_card(synthetic_page, "USRC12600001")

    # Simulate Track #1 ending while In-Card -> auto-advances directly onto Card #2's video slot (`data-mode="card"`)
    _emit_mock_player_command(synthetic_page, "__testEmitEnded")
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "card"
    )
    _wait_for_player_video_id(synthetic_page, "3JZ_D3ELwOQ")
    _assert_player_aligned_over_card(synthetic_page, "USRC12600002")

    # Jump to Card #5, scroll away to dock, then click Next -> skips #6 (no YT ID) to #7 without hijacking scrollY
    card_5 = synthetic_page.locator("article.song-card[data-song-id='USRC12600003']")
    card_5.scroll_into_view_if_needed()
    card_5.locator("button.video-preview").click()
    _wait_for_player_video_id(synthetic_page, "kJQP7kiw5Fk")
    synthetic_page.evaluate(
        "() => window.scrollTo({ top: 3200, behavior: 'instant' })"
    )
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "docked"
    )
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#5")
    scroll_before_next = synthetic_page.evaluate("() => window.scrollY")
    synthetic_page.locator("#mini-player-next").click()
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#7")
    expect(synthetic_page.locator("#mini-player-title")).to_have_text("Audio Only Drift")
    _wait_for_player_video_id(synthetic_page, "fJ9rUzIMcZQ")
    expect(synthetic_page.locator("#mini-player-status")).to_contain_text(
        "Skipped track without YouTube preview"
    )
    assert abs(synthetic_page.evaluate("() => window.scrollY") - scroll_before_next) < 2

    # Jump to #25, scroll past it to dock, and click Next -> crosses 25-card pagination boundary to #26
    card_25 = synthetic_page.locator("article.song-card").nth(24)
    card_25.scroll_into_view_if_needed()
    card_25.locator("button.video-preview").click()
    assert synthetic_page.locator("article.song-card").count() == 25
    synthetic_page.evaluate("() => window.scrollTo({ top: 0, behavior: 'instant' })")
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "docked"
    )
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#25")
    synthetic_page.locator("#mini-player-next").click()
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#26")
    assert synthetic_page.locator("article.song-card").count() == 30

    # Exact same <iframe> element survived every in-card <-> docked transition and track advance without reload
    assert (
        synthetic_page.evaluate(
            "() => document.querySelector('#mini-player-frame-wrap iframe').__persistentTag"
        )
        == "keep"
    )

    # Close via top-right X removes the iframe completely
    synthetic_page.locator("#mini-player-close").click()
    expect(synthetic_page.locator("#mini-player")).to_be_hidden()
    assert synthetic_page.locator("#mini-player-frame-wrap iframe").count() == 0


def test_mini_player_error_fallback_to_audio_track_and_auto_skip(
    synthetic_page: Page, server_url: str
) -> None:
    """YouTube `onError` on `video_id` automatically falls back to `music_id`, then skips if all IDs fail."""
    _install_mock_yt_embed(synthetic_page)
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)

    first_card = synthetic_page.locator("article.song-card").first
    first_vid = first_card.locator("button.video-preview").get_attribute("data-videoid") or ""
    first_card.locator("button.video-preview").click()
    _wait_for_player_video_id(synthetic_page, first_vid)
    synthetic_page.evaluate(
        "() => window.scrollTo({ top: 1000, behavior: 'instant' })"
    )
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "docked"
    )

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


def test_mini_player_live_reranking_and_tune_exclusion_keeps_song_playing(
    synthetic_page: Page, server_url: str
) -> None:
    """Live curve changes track card slot; zeroing a source keeps the song playing until Next/Prev/ended."""
    _install_mock_yt_embed(synthetic_page)
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)

    first_card = synthetic_page.locator("article.song-card").first
    first_vid = first_card.locator("button.video-preview").get_attribute("data-videoid") or ""
    first_card.locator("button.video-preview").click()
    _wait_for_player_video_id(synthetic_page, first_vid)
    synthetic_page.evaluate(
        "() => { document.querySelector('#mini-player-frame-wrap iframe').__persistentTag = 'live'; }"
    )

    # Move curve to Conviction (95): "Aurora Borealis" moves from #1 to #2 uninterrupted and player tracks Card #2's slot
    synthetic_page.evaluate("window.updateSetting('ranking', 'curve_position', 95)")
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#2")
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "card"
    )
    _assert_player_aligned_over_card(synthetic_page, "USRC12600001")
    assert (
        synthetic_page.evaluate(
            "() => document.querySelector('#mini-player-frame-wrap iframe').__persistentTag"
        )
        == "live"
    )

    # Reset back to default Consensus, play card #8 ("Signal <b>Check</b>", Pitchfork-only), and scroll down to dock
    synthetic_page.evaluate("window.updateSetting('ranking', 'curve_position', 25)")
    xss_card = synthetic_page.locator("article.song-card[data-song-id='USRC12600008']")
    xss_card.scroll_into_view_if_needed()
    xss_card_vid = xss_card.locator("button.video-preview").get_attribute("data-videoid") or ""
    xss_card.locator("button.video-preview").click()
    _wait_for_player_video_id(synthetic_page, xss_card_vid)
    synthetic_page.evaluate("() => window.scrollTo({ top: 0, behavior: 'instant' })")
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "docked"
    )
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#8")
    expect(synthetic_page.locator("#mini-player-title")).to_have_text("Signal <b>Check</b>")
    assert synthetic_page.locator("#mini-player-title b").count() == 0
    expect(synthetic_page.locator("#mini-player-artist")).to_have_class(
        "mini-player-artist is-overflowing"
    )

    # Zero out Pitchfork weight -> #8 stays loaded & playing uninterrupted with `#—` badge and positional Prev/Next
    synthetic_page.evaluate("window.updateSetting('source_weight', 'Pitchfork', 0)")
    synthetic_page.wait_for_timeout(450)
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#—")
    expect(synthetic_page.locator("#mini-player-rank")).to_have_attribute(
        "title", "Hidden by current filters"
    )
    expect(synthetic_page.locator("#mini-player-title")).to_have_text("Signal <b>Check</b>")
    expect(synthetic_page.locator("#mini-player-locate")).to_be_disabled()
    expect(synthetic_page.locator("#mini-player-locate")).to_have_attribute(
        "title", "Hidden by current filters"
    )
    expect(synthetic_page.locator("#mini-player-prev")).to_be_enabled()
    expect(synthetic_page.locator("#mini-player-next")).to_be_enabled()
    _wait_for_player_video_id(synthetic_page, xss_card_vid)

    # Play/Pause toggles the excluded song itself rather than switching tracks
    playpause_btn = synthetic_page.locator("#mini-player-playpause")
    playpause_btn.click()
    expect(playpause_btn).to_have_attribute("aria-label", "Play")
    expect(synthetic_page.locator("#mini-player-title")).to_have_text("Signal <b>Check</b>")
    playpause_btn.click()
    expect(playpause_btn).to_have_attribute("aria-label", "Pause")
    _wait_for_player_video_id(synthetic_page, xss_card_vid)

    # Clicking Next steps positionally from old #8 to the new #8 ("Track 09")
    synthetic_page.locator("#mini-player-next").click()
    expect(synthetic_page.locator("#mini-player-title")).to_have_text("Track 09")
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#8")
    expect(synthetic_page.locator("#mini-player-locate")).to_be_enabled()
    _wait_for_player_video_id(synthetic_page, "vid00000009")


def test_mini_player_keeps_playing_across_year_in_data_and_filter_bar_exclusions(
    synthetic_page: Page, server_url: str
) -> None:
    """Filtering out the playing song via Year in Data or the filter bar keeps it playing; Next enters top of filter."""
    _install_mock_yt_embed(synthetic_page)
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)

    # 1. Start playing #8 ("Signal <b>Check</b>") so its rank (#8) is LOWER than Neon Velvet's tracks (#1 and #5)
    card_8 = synthetic_page.locator("article.song-card[data-song-id='USRC12600008']")
    card_8.scroll_into_view_if_needed()
    card_8_vid = card_8.locator("button.video-preview").get_attribute("data-videoid") or ""
    card_8.locator("button.video-preview").click()
    _wait_for_player_video_id(synthetic_page, card_8_vid)
    synthetic_page.evaluate(
        "() => { document.querySelector('#mini-player-frame-wrap iframe').__persistentTag = 'filter-keep'; }"
    )

    # 2. Open Year in Data -> player docks and continues playing #8
    synthetic_page.locator("#hamburger-btn").click()
    synthetic_page.locator("#open-year-data-menu").click()
    expect(synthetic_page.locator("#year-data-view")).to_be_visible()
    expect(synthetic_page.locator("#mini-player")).to_have_attribute("data-mode", "docked")
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#8")

    # 3. Click Neon Velvet artist filter in Year in Data -> returns to ranking filtered to Neon Velvet (#1 & #5)
    synthetic_page.locator(
        "#year-data-content [data-action='yd-filter-artist'][data-artist='Neon Velvet']"
    ).click()
    expect(synthetic_page.locator("#ranking-view")).to_be_visible()
    expect(synthetic_page.locator("article.song-card")).to_have_count(2)

    # #8 keeps playing uninterrupted; Prev & Locate are disabled, Next is enabled (pointing to top of filtered list)
    synthetic_page.wait_for_timeout(450)
    expect(synthetic_page.locator("#mini-player-title")).to_have_text("Signal <b>Check</b>")
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#—")
    expect(synthetic_page.locator("#mini-player-prev")).to_be_disabled()
    expect(synthetic_page.locator("#mini-player-next")).to_be_enabled()
    expect(synthetic_page.locator("#mini-player-locate")).to_be_disabled()
    _wait_for_player_video_id(synthetic_page, card_8_vid)

    # Pause & resume while excluded by view filter keeps #8 active
    playpause_btn = synthetic_page.locator("#mini-player-playpause")
    playpause_btn.click()
    expect(playpause_btn).to_have_attribute("aria-label", "Play")
    playpause_btn.click()
    expect(playpause_btn).to_have_attribute("aria-label", "Pause")
    expect(synthetic_page.locator("#mini-player-title")).to_have_text("Signal <b>Check</b>")

    # On mobile docked viewport while excluded, stage-jump shield is hidden and meta cursor is default (no dead tap)
    synthetic_page.set_viewport_size({"width": 393, "height": 852})
    expect(synthetic_page.locator("#mini-player")).to_have_attribute("data-mode", "docked")
    expect(synthetic_page.locator("#mini-player-stage-jump")).to_be_hidden()
    assert (
        synthetic_page.locator("#mini-player-meta").evaluate(
            "(el) => getComputedStyle(el).cursor"
        )
        == "default"
    )
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})

    # Browser Back returns to Year in Data (clearing filter) -> restores `#8` rank badge & Locate button
    synthetic_page.go_back()
    expect(synthetic_page.locator("#year-data-view")).to_be_visible()
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#8")
    expect(synthetic_page.locator("#mini-player-locate")).to_be_enabled()

    # 4. Return to ranking view, play #7 ("Audio Only Drift") in-card, and filter via the filter control bar
    synthetic_page.locator("#view-ranking-btn").click()
    expect(synthetic_page.locator("#ranking-view")).to_be_visible()
    card_7 = synthetic_page.locator("article.song-card[data-song-id='USRC12600005']")
    card_7.scroll_into_view_if_needed()
    card_7.locator("button.video-preview").click()
    _wait_for_player_video_id(synthetic_page, "fJ9rUzIMcZQ")
    expect(synthetic_page.locator("#mini-player")).to_have_attribute("data-mode", "card")

    # Typing a 0-match search query docks #7 and keeps it playing (both Prev & Next disabled)
    synthetic_page.locator("#toggle-search").click()
    synthetic_page.locator("#search-input").fill("zzzz_no_match")
    expect(synthetic_page.locator(".empty-filter-state")).to_be_visible()
    expect(synthetic_page.locator("#mini-player")).to_have_attribute("data-mode", "docked")
    expect(synthetic_page.locator("#mini-player-title")).to_have_text("Audio Only Drift")
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#—")
    expect(synthetic_page.locator("#mini-player-prev")).to_be_disabled()
    expect(synthetic_page.locator("#mini-player-next")).to_be_disabled()
    _wait_for_player_video_id(synthetic_page, "fJ9rUzIMcZQ")

    # Filtering to "Vespera" keeps #7 playing; clicking Next enters at the first song of the filtered list (#2)
    synthetic_page.locator("#search-input").fill("Vespera")
    expect(synthetic_page.locator("article.song-card")).to_have_count(1)
    expect(synthetic_page.locator("#mini-player-title")).to_have_text("Audio Only Drift")
    expect(synthetic_page.locator("#mini-player-prev")).to_be_disabled()
    expect(synthetic_page.locator("#mini-player-next")).to_be_enabled()

    synthetic_page.locator("#mini-player-next").click()
    expect(synthetic_page.locator("#mini-player-title")).to_have_text("Obsidian Crown")
    expect(synthetic_page.locator("#mini-player-rank")).to_have_text("#2")
    _wait_for_player_video_id(synthetic_page, "3JZ_D3ELwOQ")

    assert (
        synthetic_page.evaluate(
            "() => document.querySelector('#mini-player-frame-wrap iframe').__persistentTag"
        )
        == "filter-keep"
    )


def test_docked_responsive_geometry_slim_mobile_bar_and_landscape_theater(
    synthetic_page: Page, server_url: str
) -> None:
    """Desktop docked PiP clears bars; mobile docks to slim ~66px Now-Playing bar (tap jumps to card); landscape uses Option B."""
    _install_mock_yt_embed(synthetic_page)
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/?curve=60")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)

    # Open live-tune bar, start Card #1, and scroll down so `#mini-player` docks & `#fixed-btt` appears
    synthetic_page.locator("#open-tune").click()
    synthetic_page.locator("#modal-tune [data-action='minimize-tune']").first.click()
    first_card = synthetic_page.locator("article.song-card").first
    first_song_id = first_card.get_attribute("data-song-id") or ""
    first_vid = first_card.locator("button.video-preview").get_attribute("data-videoid") or ""
    first_card.locator("button.video-preview").click()
    _wait_for_player_video_id(synthetic_page, first_vid)
    synthetic_page.evaluate(
        "() => { document.querySelector('#mini-player-frame-wrap iframe').__persistentTag = 'resp'; }"
    )
    synthetic_page.evaluate("() => window.scrollTo({ top: 1000, behavior: 'instant' })")
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "docked"
    )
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
            };
        }"""
    )
    assert desktop_boxes["pos"] == "fixed"
    assert desktop_boxes["playerBottom"] <= desktop_boxes["liveTop"]
    assert desktop_boxes["bttBottom"] <= desktop_boxes["playerTop"]
    assert desktop_boxes["stageW"] >= 350
    assert desktop_boxes["stageH"] >= 195
    assert desktop_boxes["stageRight"] <= desktop_boxes["bodyLeft"]
    assert desktop_boxes["closeTopOffset"] < 20
    assert desktop_boxes["closeRightOffset"] < 20

    # Verify `#mini-player-locate` never clips across desktop/tablet widths
    for vw in (1440, 1280, 1025, 768):
        synthetic_page.set_viewport_size({"width": vw, "height": 800})
        synthetic_page.evaluate("() => window.scrollTo({ top: 1000, behavior: 'instant' })")
        expect(synthetic_page.locator("#mini-player")).to_have_attribute(
            "data-mode", "docked"
        )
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

    # Switch to iPhone 16 portrait (393x852) while scrolled down: slim ~66px Now-Playing top bar
    synthetic_page.set_viewport_size({"width": 393, "height": 852})
    synthetic_page.evaluate("() => window.scrollTo({ top: 1000, behavior: 'instant' })")
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "docked"
    )
    expect(synthetic_page.locator("#mini-player-stage-jump")).to_be_visible()
    mobile_bar = synthetic_page.evaluate(
        """() => {
            const p = document.getElementById('mini-player').getBoundingClientRect();
            const stage = document.querySelector('.mini-player-stage').getBoundingClientRect();
            const nextBtn = document.getElementById('mini-player-next').getBoundingClientRect();
            const closeBtn = document.getElementById('mini-player-close').getBoundingClientRect();
            const liveBar = document.getElementById('live-tune-bar').getBoundingClientRect();
            return {
                pos: getComputedStyle(document.getElementById('mini-player')).position,
                top: p.top,
                height: p.height,
                stageW: stage.width,
                stageH: stage.height,
                nextRight: nextBtn.right,
                closeLeft: closeBtn.left,
                closeRight: closeBtn.right,
                closeW: closeBtn.width,
                closeH: closeBtn.height,
                playerRight: p.right,
                liveTop: liveBar.top,
            };
        }"""
    )
    assert mobile_bar["pos"] == "fixed"
    assert abs(mobile_bar["top"]) <= 0.5
    assert mobile_bar["height"] <= 74
    assert abs((mobile_bar["stageW"] / mobile_bar["stageH"]) - (16 / 9)) < 0.06
    assert mobile_bar["closeW"] == 44 and mobile_bar["closeH"] == 44
    assert mobile_bar["nextRight"] <= mobile_bar["closeLeft"] + 0.5
    assert mobile_bar["closeRight"] <= mobile_bar["playerRight"] + 0.5
    assert mobile_bar["liveTop"] - mobile_bar["height"] > 650

    # Tapping the slim mobile bar's thumbnail shield (`#mini-player-stage-jump`) scrolls back to Card #1 & undocks!
    synthetic_page.locator("#mini-player-stage-jump").click()
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "card"
    )
    _assert_player_aligned_over_card(synthetic_page, first_song_id)

    # Rotate horizontally: test Chrome iOS ultra-short (740x320), Chrome iOS 15 Pro (737x359), & Safari iOS (852x393)
    for lw, lh, min_stage_w in [(740, 320, 455), (737, 359, 520), (852, 393, 580)]:
        synthetic_page.set_viewport_size({"width": lw, "height": lh})
        expect(synthetic_page.locator("#mini-player")).to_have_attribute(
            "data-mode", "landscape"
        )
        expect(synthetic_page.locator("#mini-player-locate")).to_be_hidden()
        landscape_box = synthetic_page.evaluate(
            """() => {
                const p = document.getElementById('mini-player').getBoundingClientRect();
                const meta = document.querySelector('.mini-player-meta').getBoundingClientRect();
                const rank = document.getElementById('mini-player-rank').getBoundingClientRect();
                const title = document.getElementById('mini-player-title').getBoundingClientRect();
                const artist = document.getElementById('mini-player-artist').getBoundingClientRect();
                const s = document.querySelector('.mini-player-stage').getBoundingClientRect();
                const c = document.querySelector('.mini-player-controls').getBoundingClientRect();
                const prev = document.getElementById('mini-player-prev').getBoundingClientRect();
                const play = document.getElementById('mini-player-playpause').getBoundingClientRect();
                const next = document.getElementById('mini-player-next').getBoundingClientRect();
                const collapse = document.getElementById('mini-player-collapse').getBoundingClientRect();
                const close = document.getElementById('mini-player-close').getBoundingClientRect();
                return {
                    pW: p.width,
                    pH: p.height,
                    metaBottom: meta.bottom,
                    rankCenterY: rank.top + rank.height / 2,
                    titleCenterY: title.top + title.height / 2,
                    artistCenterY: artist.top + artist.height / 2,
                    sTop: s.top,
                    sW: s.width,
                    sH: s.height,
                    sRight: s.right,
                    sBottom: s.bottom,
                    cLeft: c.left,
                    cRight: c.right,
                    prevBottom: prev.bottom,
                    playTop: play.top,
                    playBottom: play.bottom,
                    nextTop: next.top,
                    nextBottom: next.bottom,
                    collapseW: collapse.width,
                    collapseH: collapse.height,
                    closeW: close.width,
                    closeH: close.height,
                    collapseRight: collapse.right,
                    closeLeft: close.left,
                };
            }"""
        )
        assert abs(landscape_box["pW"] - lw) <= 1
        assert abs(landscape_box["pH"] - lh) <= 1
        assert landscape_box["collapseW"] == 44 and landscape_box["collapseH"] == 44
        assert landscape_box["closeW"] == 44 and landscape_box["closeH"] == 44
        assert landscape_box["collapseRight"] <= landscape_box["closeLeft"] + 0.5
        assert abs(landscape_box["rankCenterY"] - landscape_box["titleCenterY"]) <= 3
        assert abs(landscape_box["titleCenterY"] - landscape_box["artistCenterY"]) <= 3
        assert landscape_box["metaBottom"] <= landscape_box["sTop"] + 1
        assert landscape_box["sW"] >= min_stage_w
        assert abs((landscape_box["sW"] / landscape_box["sH"]) - (16 / 9)) < 0.05
        assert landscape_box["sRight"] <= landscape_box["cLeft"] + 0.5
        assert landscape_box["sBottom"] <= lh + 0.5
        assert landscape_box["prevBottom"] <= landscape_box["playTop"] + 0.5
        assert landscape_box["playBottom"] <= landscape_box["nextTop"] + 0.5
        assert landscape_box["nextBottom"] <= lh + 0.5
        assert landscape_box["cRight"] <= lw + 0.5

    # Clicking Minimize in landscape exits theater mode; rotating back to portrait & landscape restores theater mode
    synthetic_page.locator("#mini-player-collapse").click()
    expect(synthetic_page.locator("#mini-player")).not_to_have_attribute(
        "data-mode", "landscape"
    )
    synthetic_page.set_viewport_size({"width": 393, "height": 852})
    synthetic_page.evaluate("() => new Promise((r) => requestAnimationFrame(r))")
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "card"
    )
    synthetic_page.set_viewport_size({"width": 852, "height": 393})
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "landscape"
    )
    assert (
        synthetic_page.evaluate(
            "() => document.querySelector('#mini-player-frame-wrap iframe').__persistentTag"
        )
        == "resp"
    )


def test_mobile_touch_card_play_button_slightly_visible_and_plays_in_card(
    browser: Browser, server_url: str, synthetic_data_bytes: bytes
) -> None:
    """On touch devices (`hover: none`), card play buttons stay subtly visible (`0.25`) and tap to play right in-card."""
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

        first_card = page.locator("article.song-card").first
        first_preview = first_card.locator("button.video-preview")
        rest_overlay = first_preview.evaluate(
            """(el) => {
                const s = getComputedStyle(el, '::after');
                return { opacity: parseFloat(s.opacity), bg: s.backgroundImage };
            }"""
        )
        assert abs(rest_overlay["opacity"] - 0.25) < 0.02
        assert "M45 24 27 14v20" in rest_overlay["bg"]

        first_preview.tap()
        expect(page.locator("#mini-player")).to_be_visible()
        expect(page.locator("#mini-player")).to_have_attribute("data-mode", "card")
        expect(first_card).to_have_attribute("data-player-in-card", "true")
        _wait_for_player_video_id(page, "dQw4w9WgXcQ")
        _assert_player_aligned_over_card(page, "USRC12600001")

        # Scroll down on mobile -> auto-docks to slim top bar, while keeping iframe innerWidth >= 300px (avoiding ytp-tiny-mode)
        player_frame = _get_player_frame(page)
        card_inner_w = player_frame.evaluate("() => window.innerWidth")
        assert card_inner_w >= 280
        page.evaluate("() => window.scrollTo({ top: 900, behavior: 'instant' })")
        expect(page.locator("#mini-player")).to_have_attribute("data-mode", "docked")
        expect(page.locator("#mini-player-stage-jump")).to_be_visible()
        docked_inner_w = player_frame.evaluate("() => window.innerWidth")
        assert docked_inner_w >= 300

        # Scroll back up -> undocks cleanly to card with #mini-player-stage-jump hidden, no CSS transform, and direct iframe hit-testing
        page.evaluate("() => window.scrollTo({ top: 0, behavior: 'instant' })")
        expect(page.locator("#mini-player")).to_have_attribute("data-mode", "card")
        expect(page.locator("#mini-player-stage-jump")).to_be_hidden()
        restored = page.evaluate(
            """() => {
                const mp = document.getElementById('mini-player');
                const r = mp.getBoundingClientRect();
                const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
                return {
                    transform: getComputedStyle(mp).transform,
                    jumpHidden: document.getElementById('mini-player-stage-jump').hidden,
                    hitTag: hit ? hit.tagName : null,
                };
            }"""
        )
        assert restored["transform"] == "none"
        assert restored["jumpHidden"] is True
        assert restored["hitTag"] == "IFRAME"
        _assert_player_aligned_over_card(page, "USRC12600001")
    finally:
        ctx.close()


def test_keyboard_activation_on_card_video_mounts_in_card_and_focuses_iframe(
    synthetic_page: Page, server_url: str
) -> None:
    """Keyboard focus + Enter on `button.video-preview` mounts in-card player and transfers focus to the iframe."""
    _install_mock_yt_embed(synthetic_page)
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)

    card_1 = synthetic_page.locator("article.song-card").first
    preview_1 = card_1.locator("button.video-preview")
    preview_1.focus()
    synthetic_page.keyboard.press("Shift+Tab")
    synthetic_page.keyboard.press("Tab")
    assert (
        preview_1.evaluate("(el) => document.activeElement === el && el.matches(':focus-visible')")
        is True
    )
    assert preview_1.evaluate("(el) => getComputedStyle(el, '::after').opacity") == "1"

    synthetic_page.keyboard.press("Enter")
    expect(synthetic_page.locator("#mini-player")).to_be_visible()
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "card"
    )
    expect(card_1).to_have_attribute("data-playback", "playing")
    _wait_for_player_video_id(synthetic_page, "dQw4w9WgXcQ")
    assert (
        synthetic_page.evaluate(
            "() => document.activeElement === document.querySelector('#mini-player-frame-wrap iframe')"
        )
        is True
    )


_MOCK_IOS_BLOCKED_YT_EMBED_HTML = """<!doctype html>
<html>
<head><title>Mock iOS Autoplay-Blocked YouTube Embed</title></head>
<body>
<script>
  const initialMatch = location.pathname.match(/\\/embed\\/([^/?]+)/);
  window.__currentVideoId = initialMatch ? decodeURIComponent(initialMatch[1]) : "";
  window.__handshakeDone = false;
  window.__iframeUnlockedByTap = false;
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
      sendToParent({ event: "initialDelivery", info: { playerState: -1 } });
      sendToParent({ event: "onReady", info: null });
      return;
    }
    if (msg.event === "command") {
      window.__commands.push({ func: msg.func, args: msg.args || [] });
      if (msg.func === "playVideo") {
        if (window.__iframeUnlockedByTap) {
          sendToParent({ event: "onStateChange", info: 1 });
        } else {
          sendToParent({ event: "infoDelivery", info: { playerState: -1 } });
        }
      } else if (msg.func === "pauseVideo") {
        sendToParent({ event: "onStateChange", info: 2 });
      } else if (msg.func === "__testUserTappedIframePlay") {
        window.__iframeUnlockedByTap = true;
        sendToParent({ event: "onStateChange", info: 1 });
      }
    }
  });
</script>
</body>
</html>
"""


def test_mini_player_ios_blocked_autoplay_does_not_auto_dock_until_iframe_played(
    synthetic_page: Page, server_url: str
) -> None:
    """When iOS WebKit leaves cold-loaded YouTube in UNSTARTED (-1), UI resets to paused & scrolling won't auto-dock."""
    synthetic_page.route(
        "https://www.youtube-nocookie.com/embed/**",
        lambda route: route.fulfill(
            status=200,
            content_type="text/html",
            body=_MOCK_IOS_BLOCKED_YT_EMBED_HTML,
        ),
    )
    synthetic_page.set_viewport_size({"width": 393, "height": 852})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)

    card_1 = synthetic_page.locator("article.song-card").first
    card_1.locator("button.video-preview").click()
    expect(synthetic_page.locator("#mini-player")).to_be_visible()
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "card"
    )
    _wait_for_player_video_id(synthetic_page, "dQw4w9WgXcQ")

    # After ~550ms verify window, UI resets `isPlaying = false`
    expect(synthetic_page.locator("#mini-player-playpause")).to_have_attribute(
        "aria-label", "Play", timeout=2500
    )
    expect(card_1).to_have_attribute("data-playback", "paused")

    # Scrolling down while unstarted does NOT pop up a floating docked mini-player
    synthetic_page.evaluate(
        "() => window.scrollTo({ top: 900, behavior: 'instant' })"
    )
    synthetic_page.evaluate("() => new Promise((r) => requestAnimationFrame(r))")
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "card"
    )

    # Scroll back up, tap YouTube's red Play button inside iframe -> transitions to playing, and now scrolling docks!
    synthetic_page.evaluate("() => window.scrollTo({ top: 0, behavior: 'instant' })")
    _emit_mock_player_command(synthetic_page, "__testUserTappedIframePlay")
    expect(card_1).to_have_attribute("data-playback", "playing")
    synthetic_page.evaluate(
        "() => window.scrollTo({ top: 900, behavior: 'instant' })"
    )
    expect(synthetic_page.locator("#mini-player")).to_have_attribute(
        "data-mode", "docked"
    )
    expect(synthetic_page.locator("#mini-player-playpause")).to_have_attribute(
        "aria-label", "Pause"
    )
