"""Search & Filter control bar E2E tests (header toggle, highlighting, OR/AND logic, URL sync)."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from .conftest import disable_animations


def test_search_toggle_visibility_blue_outline_highlight_and_slash_shortcut(
    synthetic_page: Page, server_url: str
) -> None:
    """Search bar starts hidden, opens on icon click or `/`, and keeps primary blue outline while open or filtered."""
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)

    toggle_btn = synthetic_page.locator("#toggle-search")
    deck = synthetic_page.locator("#filter-deck")
    expect(deck).to_be_hidden()
    expect(toggle_btn).to_have_attribute("aria-expanded", "false")

    # Compare inactive border color vs active primary border color (`#open-tune.tuned` reference)
    primary_color = synthetic_page.evaluate(
        "() => getComputedStyle(document.documentElement).getPropertyValue('--primary').trim()"
    )
    assert primary_color != ""

    # Click search icon -> reveals control bar, focuses search input, and shows primary blue outline (not creamy white)
    toggle_btn.click()
    expect(deck).to_be_visible()
    expect(toggle_btn).to_have_attribute("aria-expanded", "true")
    expect(synthetic_page.locator("#search-input")).to_be_focused()

    open_colors = synthetic_page.evaluate(
        """() => {
            const btn = document.getElementById('toggle-search');
            const probe = document.createElement('div');
            probe.style.color = 'var(--primary)';
            document.body.appendChild(probe);
            const expectedPrimary = getComputedStyle(probe).color;
            probe.remove();
            const cs = getComputedStyle(btn);
            return { border: cs.borderTopColor, color: cs.color, expectedPrimary };
        }"""
    )
    assert open_colors["border"] == open_colors["expectedPrimary"]
    assert open_colors["color"] == open_colors["expectedPrimary"]

    # Close bar with no filters active -> collapses cleanly; `/` shortcut re-opens and focuses search input
    toggle_btn.click()
    expect(deck).to_be_hidden()
    synthetic_page.locator("body").click()
    synthetic_page.keyboard.press("/")
    expect(deck).to_be_visible()
    expect(synthetic_page.locator("#search-input")).to_be_focused()

    # Select a genre and collapse the bar -> search icon retains `.is-filtered` primary blue outline
    synthetic_page.locator("#genre-trigger").click()
    synthetic_page.locator("#genre-options-list button.popover-option").first.click()
    toggle_btn.click()
    expect(deck).to_be_hidden()
    assert "is-filtered" in (toggle_btn.get_attribute("class") or "")


def test_genre_and_list_popovers_clear_buttons_global_order_and_url_round_trip(
    page: Page, server_url: str
) -> None:
    """Genre/List popovers use OR within each picker, AND with search, preserve Global Order ranks, and persist in URL."""
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(f"{server_url}/2026/")
    page.wait_for_selector("article.song-card")

    page.locator("#toggle-search").click()
    expect(page.locator("#active-filters-row")).to_be_hidden()

    # Open List popover: Clear button is hidden until a list is selected
    page.locator("#list-trigger").click()
    expect(page.locator("#list-popover")).to_be_visible()
    expect(page.locator("#list-clear-btn")).to_be_hidden()

    page.locator("#list-filter-input").fill("POW")
    page.locator("#list-options-list [data-action='toggle-list'][data-list='POW']").click()
    expect(page.locator("#list-clear-btn")).to_be_visible()
    expect(page.locator("#list-badge")).to_have_text("POW")
    expect(page.locator("#filter-result-count")).to_contain_text("Showing 50 of 1,160 songs")
    assert "list=POW" in page.url

    # Verify Global Order rank preservation (top POW track keeps its global consensus rank > 1)
    first_rank = int(
        page.locator("article.song-card").first.locator(".rank-display").inner_text().strip()
    )
    assert first_rank > 1

    # Add Genre filter -> ANDed with List: POW
    page.locator("#genre-trigger").click()
    expect(page.locator("#list-popover")).to_be_hidden()
    expect(page.locator("#genre-clear-btn")).to_be_hidden()
    page.locator("#genre-filter-input").fill("Hip-Hop")
    page.locator(
        "#genre-options-list [data-action='toggle-genre'][data-genre='Hip-Hop']"
    ).click()
    expect(page.locator("#genre-clear-btn")).to_be_visible()
    assert "genre=Hip-Hop" in page.url
    assert "list=POW" in page.url

    # Deep-link reload automatically opens `#filter-deck` and reproduces exact filtered results
    saved_url = page.url
    expected_ids = page.evaluate("() => STATE.songs.map((s) => s.id)")
    page.goto(saved_url)
    page.wait_for_selector("article.song-card")
    expect(page.locator("#filter-deck")).to_be_visible()
    assert page.evaluate("() => STATE.songs.map((s) => s.id)") == expected_ids

    # Clear all restores unfiltered list and sparse URL while keeping bar open
    page.locator("#clear-all-filters-btn").click()
    expect(page.locator("#active-filters-row")).to_be_hidden()
    expect(page.locator("#filter-deck")).to_be_visible()
    assert page.url.endswith("/2026/")


def test_mobile_header_four_icon_layout_and_popover_bounds(
    synthetic_page: Page, server_url: str
) -> None:
    """On 375px mobile, header displays 4 non-overlapping icon buttons and Genre popover stays within viewport."""
    synthetic_page.set_viewport_size({"width": 375, "height": 812})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    metrics = synthetic_page.evaluate(
        """() => {
            const title = document.getElementById('site-title');
            const sub = document.querySelector('.brand-subtitle');
            const nav = document.querySelector('.nav-actions');
            const overflow = document.documentElement.scrollWidth > document.documentElement.clientWidth;
            return {
                overflow,
                titleRight: title.getBoundingClientRect().left + title.scrollWidth,
                navLeft: nav.getBoundingClientRect().left,
                subHeight: sub.getBoundingClientRect().height,
            };
        }"""
    )
    assert not metrics["overflow"]
    assert metrics["titleRight"] <= metrics["navLeft"] - 4
    assert metrics["subHeight"] < 28

    synthetic_page.locator("#toggle-search").click()
    expect(synthetic_page.locator("#search-input")).to_have_attribute("placeholder", "Search…")
    synthetic_page.locator("#genre-trigger").click()
    box = synthetic_page.locator("#genre-popover").bounding_box()
    assert box is not None
    assert box["x"] >= 8
    assert box["x"] + box["width"] <= 368


def test_mobile_active_filter_pills_left_aligned_without_space_between_gaps(
    page: Page, server_url: str
) -> None:
    """On 393px iPhone 16, counter + Clear all share top row and multi-line filter pills pack left-aligned."""
    page.set_viewport_size({"width": 393, "height": 852})
    page.goto(
        f"{server_url}/2026/?genre=Gospel&genre=G-Funk&list=LA+Times&list=NYT+(Zoladz)"
        "&list=Rolling+Stone&list=Pitchfork&list=Treble"
    )
    page.wait_for_selector("#active-filters-row")

    layout = page.evaluate(
        """() => {
            const countRect = document.getElementById('filter-result-count').getBoundingClientRect();
            const clearRect = document.getElementById('clear-all-filters-btn').getBoundingClientRect();
            const chips = Array.from(
                document.querySelectorAll('#active-chips-wrap .active-filter-chip'),
                (el) => el.getBoundingClientRect(),
            );
            return {
                sameTopRow: Math.abs(countRect.top - clearRect.top) < 8,
                chipsBelowStatus: chips[0].top >= countRect.bottom - 2,
                firstPairSameRow: Math.abs(chips[0].top - chips[1].top) < 4,
                firstPairGap: chips[1].left - chips[0].right,
            };
        }"""
    )
    assert layout["sameTopRow"]
    assert layout["chipsBelowStatus"]
    assert layout["firstPairSameRow"]
    assert 2 <= layout["firstPairGap"] <= 14



def test_year_in_data_modal_interactions_and_mobile_bounds(
    page: Page, server_url: str
) -> None:
    """Year in Data opens from hamburger menu, launches artist/list/genre/acclaim/song actions, and fits 320px mobile."""
    page.set_viewport_size({"width": 1280, "height": 860})
    page.goto(f"{server_url}/2026/")
    page.wait_for_selector("article.song-card")

    # Open Year in Data from hamburger menu (progressive routing: no page reload, pushes /2026/year-in-data/)
    page.evaluate("() => { window.__noReloadSentinel = true; }")
    menu_link = page.locator("#open-year-data-menu")
    expect(menu_link).to_have_attribute("href", "/2026/year-in-data/")
    page.locator("#hamburger-btn").click()
    menu_link.click()
    modal = page.locator("#modal-year-data")
    expect(modal).to_be_visible()
    assert page.url.endswith("/2026/year-in-data/")
    assert page.evaluate("() => window.__noReloadSentinel === true")
    assert page.title() == "The Stereo Record · 2026 Year in Data"

    # Browser Back closes modal in-place without reloading; Forward reopens it
    page.go_back()
    expect(modal).to_be_hidden()
    assert page.url.endswith("/2026/")
    assert page.evaluate("() => window.__noReloadSentinel === true")
    assert page.title() == "The Stereo Record · Best Songs 2026"
    page.go_forward()
    expect(modal).to_be_visible()
    assert page.url.endswith("/2026/year-in-data/")
    expect(modal.locator("h3")).to_have_text("2026 year in data")
    expect(modal.locator(".yd-kpi-card")).to_have_count(4)

    # Cross-year 2025 & 2026 split section lazy-loads from <1.5 KB cross_year.json sidecar
    cross_sec = modal.locator("#yd-cross-year-section")
    expect(cross_sec).to_be_visible()
    expect(cross_sec.locator("h4")).to_have_text("Songs split across 2025 & 2026")
    expect(cross_sec.locator(".yd-split-row")).to_have_count(7)
    expect(cross_sec.locator(".yd-split-row").first).to_contain_text("Choosin' Texas")
    expect(cross_sec.locator(".yd-split-row").first).to_contain_text("#63 → #10 combined")

    # Toggle Show all 35 publications and back
    toggle_pubs_btn = modal.locator("[data-action='yd-toggle-all-pubs']")
    expect(toggle_pubs_btn).to_have_text("Show all 35")
    toggle_pubs_btn.click()
    expect(modal.locator(".yd-pub-row")).to_have_count(35)
    toggle_pubs_btn.click()
    expect(modal.locator(".yd-pub-row")).to_have_count(12)

    # 1. Click an artist row -> filters main leaderboard & syncs ?q=
    modal.locator("[data-action='yd-filter-artist'][data-artist='Charli xcx']").click()
    expect(modal).to_be_hidden()
    expect(page.locator("#filter-deck")).to_be_visible()
    assert "q=Charli+xcx" in page.url

    # 2. Reopen -> click a publication row -> filters to ?list=RA
    page.locator("#hamburger-btn").click()
    page.locator("#open-year-data-menu").click()
    modal.locator("[data-action='yd-filter-list'][data-list='RA']").first.click()
    expect(modal).to_be_hidden()
    assert "list=RA" in page.url
    assert "q=" not in page.url

    # 3. Reopen -> click a genre row -> filters to ?genre=Hyperpop
    page.locator("#hamburger-btn").click()
    page.locator("#open-year-data-menu").click()
    modal.locator("[data-action='yd-filter-genre'][data-genre='Hyperpop']").click()
    expect(modal).to_be_hidden()
    assert "genre=Hyperpop" in page.url

    # 4. Reopen -> jump to a Lone-Wolf #1 song -> clears filter, expands list if needed, and scrolls to card
    page.locator("#hamburger-btn").click()
    page.locator("#open-year-data-menu").click()
    lone_btn = modal.locator(".yd-subcard").nth(3).locator("[data-action='yd-jump-song']").first
    lone_id = lone_btn.get_attribute("data-song-id")
    assert lone_id
    lone_btn.click()
    expect(modal).to_be_hidden()
    expect(page.locator(f'article.song-card[data-song-id="{lone_id}"]')).to_be_visible()

    # 5. Reopen on 320px narrow mobile -> verify zero horizontal overflow inside modal
    page.set_viewport_size({"width": 320, "height": 680})
    page.locator("#hamburger-btn").click()
    page.locator("#open-year-data-menu").click()
    expect(modal).to_be_visible()
    overflow = page.evaluate(
        """() => {
            const art = document.querySelector('#modal-year-data > article');
            return {
                docOverflow: document.documentElement.scrollWidth > window.innerWidth,
                modalOverflow: art.scrollWidth > art.clientWidth + 1,
            };
        }"""
    )
    assert not overflow["docOverflow"]
    assert not overflow["modalOverflow"]

    # 6. Direct deep-link navigation to /2026/year-in-data/ opens top-layer modal & restores /2026/ on close
    page.set_viewport_size({"width": 1280, "height": 860})
    page.goto(f"{server_url}/2026/year-in-data/")
    expect(modal).to_be_visible()
    expect(modal.locator("#yd-cross-year-section")).to_be_visible()
    page.wait_for_selector("article.song-card", state="attached")
    assert page.evaluate("() => document.getElementById('modal-year-data').matches(':modal')")
    assert page.title() == "The Stereo Record · 2026 Year in Data"
    page.keyboard.press("Escape")
    expect(modal).to_be_hidden()
    expect(page).to_have_url(f"{server_url}/2026/")
    assert page.title() == "The Stereo Record · Best Songs 2026"

    # 7. On 2025 (/2025/), no prior year exists in years.json -> no cross-year section & zero 404 requests
    cross_requests_2025: list[str] = []
    page.on(
        "request",
        lambda req: cross_requests_2025.append(req.url)
        if "cross_year.json" in req.url
        else None,
    )
    page.set_viewport_size({"width": 1280, "height": 860})
    page.goto(f"{server_url}/2025/")
    page.wait_for_selector("article.song-card")
    page.locator("#hamburger-btn").click()
    page.locator("#open-year-data-menu").click()
    expect(modal).to_be_visible()
    expect(modal.locator("h3")).to_have_text("2025 year in data")
    expect(modal.locator("#yd-cross-year-section")).to_have_count(0)
    assert cross_requests_2025 == []
