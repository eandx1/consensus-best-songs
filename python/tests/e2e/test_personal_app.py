"""End-to-end Playwright and WCAG AA (`axe`) tests for the local `personal/` ranker app."""

from __future__ import annotations

import csv
import io
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Page, expect

REPO_ROOT = Path(__file__).resolve().parents[3]
PERSONAL_DIR = REPO_ROOT / "personal"
TEST_DATA_2026 = Path(__file__).resolve().parent / "testdata" / "test_data_2026.json"

if str(PERSONAL_DIR) not in sys.path:
    sys.path.insert(0, str(PERSONAL_DIR))

import server


@pytest.fixture
def personal_server_url(tmp_path: Path) -> Iterator[str]:
    """Spin up `personal/server.py` backed by a fresh temporary SQLite file."""
    httpd, _ = server.create_app_server(
        year=2026,
        host="127.0.0.1",
        port=0,
        data_json_path=TEST_DATA_2026,
        db_path=tmp_path / "personal_e2e.sqlite",
    )
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://localhost:{port}"
    finally:
        httpd.shutdown()
        httpd.server_close()


def _assert_zero_serious_axe(page: Page, label: str) -> None:
    violations = [
        v
        for v in Axe().run(page).response.get("violations", [])
        if v.get("impact") in ("critical", "serious")
    ]
    assert violations == [], f"{label} WCAG AA violations: {violations}"


def test_personal_ranker_three_tab_workflow_shortcuts_and_accessibility(
    page: Page, personal_server_url: str
) -> None:
    """Exercise Inbox keyboard triage, Compare Arena duels/skips/undo, My Ranking pins/CSV, and axe."""
    page.route(
        "https://www.youtube.com/embed/**",
        lambda route: route.fulfill(
            status=200,
            content_type="text/html",
            body="<!doctype html><title>Stubbed YouTube Embed</title><body>Player</body>",
        ),
    )

    page.set_viewport_size({"width": 1280, "height": 860})
    page.goto(personal_server_url)
    expect(page.locator("#inbox-spotlight h2")).to_have_text("Aurora Borealis")

    # Default Consensus curve initializes to 25 (matching data.json), not stale 30
    expect(page.locator("#inbox-curve-val")).to_have_text("25")
    expect(page.locator("#inbox-curve-slider")).to_have_value("25")
    expect(page.locator("#inbox-queue-list .queue-row").nth(4)).to_contain_text(
        "Bundled Echoes"
    )

    # Citations format ranked and unranked badges identically to main site cards
    expect(page.locator("#inbox-spotlight")).to_contain_text("Pitchfork #4")
    expect(page.locator("#inbox-spotlight")).to_contain_text("Rough Trade Top 60")

    # Setting Priority Curve slider to 0 actually requests curve=0 (fixing `0 || 30` falsy bug)
    curve_slider = page.locator("#inbox-curve-slider")
    curve_slider.fill("0")
    curve_slider.dispatch_event("change")
    expect(page.locator("#inbox-curve-val")).to_have_text("0")
    expect(page.locator("#inbox-queue-list .queue-row").nth(2)).to_contain_text(
        "Bundled Echoes"
    )

    # Restore curve to 25
    curve_slider.fill("25")
    curve_slider.dispatch_event("change")
    expect(page.locator("#inbox-curve-val")).to_have_text("25")
    expect(page.locator("#inbox-queue-list .queue-row").nth(2)).to_contain_text(
        "Autosmile"
    )

    # Default playback starts at 0:00 (no `&start=` parameter on unbookmarked track)
    iframe_src = page.locator("#yt-inbox").get_attribute("src") or ""
    assert "&start=" not in iframe_src

    # Save an accented note on #1 so we can also verify diacritic-folding + multi-token search
    page.locator("#inbox-notes-input").fill("Rosalía café euphoria")
    page.locator("[data-action='save-inbox-notes']").click()
    expect(page.locator("#toast")).to_have_text("Saved note")

    search_box = page.locator("#inbox-search")
    search_box.fill("rosalia electronic velvet")
    expect(page.locator("#inbox-queue-list .queue-row")).to_have_count(1)
    expect(page.locator("#inbox-spotlight h2")).to_have_text("Aurora Borealis")
    search_box.fill("")
    search_box.evaluate("el => el.blur()")
    expect(page.locator("#inbox-queue-list .queue-row")).to_have_count(30)

    # Multi-select publication checkbox dropdown: select AP (1 song), add HNHH (4 songs total),
    # verify quick-search inside dropdown, axe accessibility while open, Clear, and Escape close.
    pub_trigger = page.locator("#inbox-pub-trigger")
    expect(page.locator("#inbox-pub-label")).to_have_text("All publications")
    pub_trigger.click()
    expect(page.locator("#inbox-pub-popover")).to_be_visible()
    expect(page.locator("#inbox-pub-list .pub-checkbox-row")).to_have_count(8)

    page.locator("#inbox-pub-list input[type='checkbox'][value='AP']").check()
    expect(page.locator("#inbox-pub-label")).to_have_text("AP")
    expect(page.locator("#inbox-pub-badge")).to_be_hidden()
    expect(page.locator("#inbox-queue-list .queue-row")).to_have_count(1)
    expect(page.locator("#inbox-spotlight h2")).to_have_text("Ghost Frequency")

    page.locator("#inbox-pub-search").fill("hn")
    expect(page.locator("#inbox-pub-list .pub-checkbox-row")).to_have_count(1)
    page.locator("#inbox-pub-list input[type='checkbox'][value='HNHH']").check()
    expect(page.locator("#inbox-pub-label")).to_have_text("Publications")
    expect(page.locator("#inbox-pub-badge")).to_be_visible()
    expect(page.locator("#inbox-pub-badge")).to_have_text("2")
    expect(page.locator("#inbox-queue-list .queue-row")).to_have_count(4)

    _assert_zero_serious_axe(page, "Personal Publication Popover Open")

    page.locator("#inbox-pub-clear").click()
    expect(page.locator("#inbox-pub-label")).to_have_text("All publications")
    expect(page.locator("#inbox-pub-badge")).to_be_hidden()
    expect(page.locator("#inbox-queue-list .queue-row")).to_have_count(30)

    page.keyboard.press("Escape")
    expect(page.locator("#inbox-pub-popover")).to_be_hidden()
    expect(pub_trigger).to_be_focused()

    # Re-select #1 Aurora Borealis, then exercise the queue shuffle toggle beside Queue heading
    page.locator("#inbox-queue-list .queue-row").first.click()
    expect(page.locator("#inbox-spotlight h2")).to_have_text("Aurora Borealis")

    shuffle_btn = page.locator("#btn-shuffle-queue")
    expect(shuffle_btn).to_have_attribute("aria-pressed", "false")
    shuffle_btn.click()
    expect(shuffle_btn).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#inbox-spotlight h2")).not_to_have_text("Aurora Borealis")
    _assert_zero_serious_axe(page, "Personal Listening Inbox Shuffled")

    # Turning shuffle back off restores Consensus order; re-select #1 Aurora Borealis for triage
    shuffle_btn.click()
    expect(shuffle_btn).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#inbox-queue-list .queue-row").first).to_contain_text(
        "Aurora Borealis"
    )
    page.locator("#inbox-queue-list .queue-row").first.click()
    expect(page.locator("#inbox-spotlight h2")).to_have_text("Aurora Borealis")
    page.locator("#inbox-queue-list .queue-row").first.evaluate("el => el.blur()")

    _assert_zero_serious_axe(page, "Personal Listening Inbox")

    # Rating confirmation dialog defaults to No (Enter / N cancels without mutating bucket)
    page.locator("[data-action='set-bucket'][data-bucket='nope']").click()
    confirm_dlg = page.locator("#confirm-bucket-dialog")
    expect(confirm_dlg).to_be_visible()
    expect(page.locator("#confirm-bucket-no")).to_be_focused()
    _assert_zero_serious_axe(page, "Personal Rating Confirm Dialog")
    page.keyboard.press("Enter")
    expect(confirm_dlg).to_be_hidden()
    expect(page.locator("#inbox-spotlight h2")).to_have_text("Aurora Borealis")
    expect(page.locator("#progress-ribbon-content")).to_contain_text("Heard 0 / 30")
    page.locator("[data-action='set-bucket'][data-bucket='nope']").evaluate("el => el.blur()")

    # Pressing `1` then `n` also cancels without rating
    page.keyboard.press("1")
    expect(confirm_dlg).to_be_visible()
    page.keyboard.press("n")
    expect(confirm_dlg).to_be_hidden()
    expect(page.locator("#inbox-spotlight h2")).to_have_text("Aurora Borealis")

    # Keyboard triage: `5` + `y` -> SOTY (auto-advances to #2 Obsidian Crown), `4` + `y` -> Loved (auto-advances to #3 Autosmile)
    page.keyboard.press("5")
    expect(confirm_dlg).to_be_visible()
    page.keyboard.press("y")
    expect(page.locator("#inbox-spotlight h2")).to_have_text("Obsidian Crown")

    page.keyboard.press("4")
    expect(confirm_dlg).to_be_visible()
    page.keyboard.press("y")
    expect(page.locator("#inbox-spotlight h2")).to_have_text("Autosmile")

    # Bookmark custom highlight at 48s on song #3 and mark as SOTY via button + Yes button click
    page.locator("#inbox-start-sec").fill("48")
    page.locator("[data-action='capture-bookmark']").click()
    expect(page.locator("[data-action='capture-bookmark']")).to_contain_text("0:48")
    assert "&start=48" in (page.locator("#yt-inbox").get_attribute("src") or "")
    page.locator("[data-action='set-bucket'][data-bucket='soty']").click()
    expect(confirm_dlg).to_be_visible()
    page.locator("#confirm-bucket-yes").click()

    expect(page.locator("#progress-ribbon-content")).to_contain_text("Heard 3 / 30")

    # Switch to Tab 2: Compare Arena
    page.locator(".tab-btn[data-tab='compare']").click()
    expect(page.locator("#view-compare")).to_be_visible()
    expect(page.locator(".duel-card")).to_have_count(2)
    _assert_zero_serious_axe(page, "Personal Compare Arena")

    # Vote Left, Skip (does not increment sprint counter), Tie, then Undo
    page.locator("[data-action='cast-vote'][data-outcome='a']").click()
    expect(page.locator("#sprint-indicator")).to_have_text("Sprint: 1 / 15")

    page.locator("[data-action='cast-vote'][data-outcome='skip']").click()
    expect(page.locator("#sprint-indicator")).to_have_text("Sprint: 1 / 15")

    page.locator("[data-action='cast-vote'][data-outcome='tie']").click()
    expect(page.locator("#sprint-indicator")).to_have_text("Sprint: 2 / 15")

    page.locator("#btn-undo-compare").click()
    expect(page.locator("#sprint-indicator")).to_have_text("Sprint: 1 / 15")

    # Switch to Tab 3: My Ranking & Export
    page.locator(".tab-btn[data-tab='ranking']").click()
    expect(page.locator("#view-ranking")).to_be_visible()
    expect(page.locator("table.ranking-table tbody tr")).to_have_count(3)
    _assert_zero_serious_axe(page, "Personal My Ranking")

    # Pin Obsidian Crown (`USRC12600002`) to #1 and verify leaderboard updates
    pin_input = page.locator("input[data-action='pin-rank'][data-song-id='USRC12600002']")
    pin_input.fill("1")
    pin_input.dispatch_event("change")
    expect(page.locator("table.ranking-table tbody tr").first).to_contain_text(
        "Obsidian Crown"
    )

    # Verify CSV export download
    with page.expect_download() as dl_info:
        page.locator("#export-csv-link").click()
    csv_text = dl_info.value.path().read_text(encoding="utf-8")
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert len(rows) == 3
    assert rows[0]["title"] == "Obsidian Crown"
    assert rows[0]["rank"] == "1"
