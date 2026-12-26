"""Strict 1:1 Python <-> JavaScript ranking parity across real and synthetic 2026 payloads."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest
from playwright.sync_api import Page

from consensus_songs.ranking import curve_weight, load_data_json, rank_songs
from consensus_songs.schema import CrossYearJson, DataJson
from consensus_songs.site_shells import render_year_in_data_body_html

REPO_ROOT = Path(__file__).resolve().parents[3]
DATA_2025_PATH = REPO_ROOT / "site" / "data" / "2025" / "data.json"
DATA_2026_PATH = REPO_ROOT / "site" / "data" / "2026" / "data.json"
CROSS_2026_PATH = REPO_ROOT / "site" / "data" / "2026" / "cross_year.json"
TEST_DATA_2026_PATH = Path(__file__).resolve().parent / "testdata" / "test_data_2026.json"


@pytest.mark.parametrize("curve_pos", [0.0, 15.0, 25.0, 45.0, 60.0, 75.0, 90.0, 100.0])
def test_js_and_python_ranking_engine_1_to_1_parity_across_curve(
    page: Page, server_url: str, curve_pos: float
) -> None:
    """Verify JS RankingEngine matches Python rank_songs across all real 2026 songs."""
    payload = load_data_json(DATA_2026_PATH)
    py_ranked = rank_songs(payload, curve_position=curve_pos)

    page.goto(f"{server_url}/2026/?curve={int(curve_pos)}")
    page.wait_for_selector("article.song-card")

    js_ranked = page.evaluate(
        """() => STATE.songs.map((s) => ({
            id: s.id,
            rank: s.rank,
            rawScore: s.rawScore,
            normalizedScore: s.normalizedScore,
            activeListCount: s.activeListCount,
            minRank: s.minRank,
        }))"""
    )

    assert len(js_ranked) == len(py_ranked)
    for py_item, js_item in zip(py_ranked, js_ranked, strict=True):
        assert js_item["id"] == py_item.song.id
        assert js_item["rank"] == py_item.rank
        assert js_item["activeListCount"] == py_item.active_list_count
        assert math.isclose(js_item["minRank"], py_item.min_rank, rel_tol=1e-12, abs_tol=1e-12)
        assert math.isclose(js_item["rawScore"], py_item.raw_score, rel_tol=1e-12, abs_tol=1e-12)
        assert math.isclose(
            js_item["normalizedScore"], py_item.normalized_score, rel_tol=1e-12, abs_tol=1e-12
        )


def test_js_and_python_parity_with_custom_weights_hybrid_shadow_ranks_and_min_sources(
    page: Page, server_url: str
) -> None:
    """Verify zero-weight exclusion, hybrid Guardian shadow_rank override, and min_sources filter."""
    payload = load_data_json(DATA_2026_PATH)
    custom_weights = {"Pitchfork": 0.0, "HNHH": 1.45, "Rolling Stone": 1.25}
    custom_shadows = {"Guardian": 6.5, "AP": 18.2}

    py_ranked = rank_songs(
        payload,
        curve_position=68.0,
        min_sources=2,
        source_weights=custom_weights,
        shadow_ranks=custom_shadows,
    )

    query = (
        "curve=68&min_sources=2&w_pitchfork=0.00&w_hnhh=1.45"
        "&w_rolling_stone=1.25&sr_guardian=6.5&sr_ap=18.2"
    )
    page.goto(f"{server_url}/2026/?{query}")
    page.wait_for_selector("article.song-card")

    js_ranked = page.evaluate(
        """() => STATE.songs.map((s) => ({
            id: s.id,
            rank: s.rank,
            rawScore: s.rawScore,
            normalizedScore: s.normalizedScore,
            activeListCount: s.activeListCount,
        }))"""
    )

    assert len(js_ranked) == len(py_ranked)
    for py_item, js_item in zip(py_ranked, js_ranked, strict=True):
        assert js_item["id"] == py_item.song.id
        assert js_item["rank"] == py_item.rank
        assert js_item["activeListCount"] == py_item.active_list_count
        assert math.isclose(js_item["rawScore"], py_item.raw_score, rel_tol=1e-12, abs_tol=1e-12)
        assert math.isclose(
            js_item["normalizedScore"], py_item.normalized_score, rel_tol=1e-12, abs_tol=1e-12
        )

    for r in [1.0, 2.0, 5.5, 10.0, 15.5, 50.0, 200.0]:
        for t in [0.0, 25.0, 45.0, 60.0, 75.0, 100.0]:
            js_w = page.evaluate("([r, t]) => window.RankingEngine.curveWeight(r, t)", [r, t])
            assert math.isclose(js_w, curve_weight(r, t), rel_tol=1e-12, abs_tol=1e-12)


def test_synthetic_payload_tie_breaking_and_consensus_to_conviction_flip(
    synthetic_page: Page, server_url: str
) -> None:
    """Verify deterministic tie-breaking (`@` before `Zebra Mirrors`) and winner flip on synthetic data."""
    payload = load_data_json(TEST_DATA_2026_PATH)

    for curve_pos, expected_winner in [(25.0, "Aurora Borealis"), (95.0, "Obsidian Crown")]:
        py_ranked = rank_songs(payload, curve_position=curve_pos)
        assert py_ranked[0].song.name == expected_winner

        synthetic_page.goto(f"{server_url}/2026/?curve={int(curve_pos)}")
        synthetic_page.wait_for_selector("article.song-card")

        js_ids = synthetic_page.evaluate("() => STATE.songs.map((s) => s.id)")
        assert js_ids == [item.song.id for item in py_ranked]

    # Verify tied tracks (`Autosmile` by `@` vs `Parallel Tie` by `Zebra Mirrors`) break identically
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    top4_names = synthetic_page.evaluate("() => STATE.songs.slice(0, 4).map((s) => s.name)")
    assert top4_names == ["Aurora Borealis", "Obsidian Crown", "Autosmile", "Parallel Tie"]


@pytest.mark.parametrize(
    ("year", "curve_pos", "min_src", "use_boost", "use_one", "mute_pf"),
    [
        (2026, 25.0, 1, True, False, False),
        (2026, 25.0, 1, False, True, False),
        (2026, 25.0, 1, True, True, False),
        (2026, 75.0, 2, True, True, True),
        (2025, 25.0, 1, True, True, False),
    ],
)
def test_js_and_python_parity_with_artist_boost_and_one_per_artist(
    page: Page,
    server_url: str,
    year: int,
    curve_pos: float,
    min_src: int,
    use_boost: bool,
    use_one: bool,
    mute_pf: bool,
) -> None:
    """Verify strict 1:1 Python <-> JS parity across artist_boost and one_per_artist combinations."""
    data_path = REPO_ROOT / "site" / "data" / str(year) / "data.json"
    payload = load_data_json(data_path)
    weights = {"Pitchfork": 0.0} if mute_pf else None

    py_ranked = rank_songs(
        payload,
        curve_position=curve_pos,
        min_sources=min_src,
        artist_boost=use_boost,
        one_per_artist=use_one,
        source_weights=weights,
    )

    params: list[str] = [f"curve={int(curve_pos)}"]
    if min_src > 1:
        params.append(f"min_sources={min_src}")
    if use_boost:
        params.append("artist_boost=1")
    if use_one:
        params.append("one_per_artist=1")
    if mute_pf:
        params.append("w_pitchfork=0.00")

    page.goto(f"{server_url}/{year}/?{'&'.join(params)}")
    page.wait_for_selector("article.song-card")

    js_ranked = page.evaluate(
        """() => STATE.songs.map((s) => ({
            id: s.id,
            rank: s.rank,
            rawScore: s.rawScore,
            baseScore: s.baseScore,
            artistBoost: s.artistBoost,
            boostDetailCount: Array.isArray(s.artistBoostDetails) ? s.artistBoostDetails.length : 0,
            normalizedScore: s.normalizedScore,
            activeListCount: s.activeListCount,
        }))"""
    )

    assert len(js_ranked) == len(py_ranked)
    for py_item, js_item in zip(py_ranked, js_ranked, strict=True):
        assert js_item["id"] == py_item.song.id
        assert js_item["rank"] == py_item.rank
        assert js_item["activeListCount"] == py_item.active_list_count
        assert js_item["boostDetailCount"] == len(py_item.artist_boost_details)
        assert math.isclose(js_item["baseScore"], py_item.base_score, rel_tol=1e-12, abs_tol=1e-12)
        assert math.isclose(
            js_item["artistBoost"], py_item.artist_boost, rel_tol=1e-12, abs_tol=1e-12
        )
        assert math.isclose(js_item["rawScore"], py_item.raw_score, rel_tol=1e-12, abs_tol=1e-12)
        assert math.isclose(
            js_item["normalizedScore"], py_item.normalized_score, rel_tol=1e-12, abs_tol=1e-12
        )


@pytest.mark.parametrize(
    ("query", "genres", "lists"),
    [
        ("", ["Hip-Hop"], []),
        ("", ["Hip-Hop", "Electronic"], ["POW", "RA"]),
        ("ronnenfelt", [], []),
        ("tinashe melatonin", ["Pop"], ["Rolling Stone"]),
        ("楽音", [], []),
    ],
)
def test_js_and_python_parity_for_search_genre_and_list_filters(
    page: Page,
    server_url: str,
    query: str,
    genres: list[str],
    lists: list[str],
) -> None:
    """Verify strict 1:1 Global Order filtering parity across search, genre (OR), and list (OR)."""
    from urllib.parse import urlencode

    payload = load_data_json(DATA_2026_PATH)
    py_filtered = rank_songs(payload, query=query, genres=genres, lists=lists)
    assert len(py_filtered) > 0

    pairs: list[tuple[str, str]] = []
    if query:
        pairs.append(("q", query))
    for g in genres:
        pairs.append(("genre", g))
    for src in lists:
        pairs.append(("list", src))

    page.goto(f"{server_url}/2026/?{urlencode(pairs)}")
    page.wait_for_selector("article.song-card")

    js_filtered = page.evaluate(
        """() => STATE.songs.map((s) => ({
            id: s.id,
            rank: s.rank,
            normalizedScore: s.normalizedScore,
        }))"""
    )

    assert len(js_filtered) == len(py_filtered)
    for py_item, js_item in zip(py_filtered, js_filtered, strict=True):
        assert js_item["id"] == py_item.song.id
        assert js_item["rank"] == py_item.rank
        assert math.isclose(
            js_item["normalizedScore"], py_item.normalized_score, rel_tol=1e-12, abs_tol=1e-12
        )


_NORMALIZE_YD_DOM_JS = """(pyHtml) => {
    function serializeNode(node) {
        if (node.nodeType === Node.TEXT_NODE) {
            const txt = node.textContent.replace(/\\s+/g, " ").trim();
            return txt ? `#text:${txt}` : null;
        }
        if (node.nodeType !== Node.ELEMENT_NODE) return null;
        const tag = node.tagName.toLowerCase();
        const classes = Array.from(node.classList).sort().join(".");
        const attrNames = [
            "id",
            "role",
            "aria-label",
            "aria-hidden",
            "data-action",
            "data-song-id",
            "data-artist",
            "data-list",
            "data-genre",
            "data-curve",
            "href",
            "target",
            "rel",
            "title",
            "style",
        ];
        const attrs = {};
        for (const name of attrNames) {
            if (node.hasAttribute(name)) {
                attrs[name] = (node.getAttribute(name) || "").replace(/\\s+/g, " ").trim();
            }
        }
        const children = [];
        for (const child of node.childNodes) {
            const ser = serializeNode(child);
            if (ser !== null) children.push(ser);
        }
        return { tag, classes, attrs, children };
    }

    const liveRoot = document.getElementById("year-data-content");
    const pyRoot = document.createElement("div");
    pyRoot.innerHTML = pyHtml;
    const liveChildren = Array.from(liveRoot.childNodes).map(serializeNode).filter(Boolean);
    const pyChildren = Array.from(pyRoot.childNodes).map(serializeNode).filter(Boolean);
    return { liveChildren, pyChildren };
}"""


@pytest.mark.parametrize(
    ("year", "data_path", "cross_path"),
    [
        (2026, DATA_2026_PATH, CROSS_2026_PATH),
        (2025, DATA_2025_PATH, None),
    ],
)
def test_js_and_python_year_in_data_dom_parity(
    page: Page,
    server_url: str,
    year: int,
    data_path: Path,
    cross_path: Path | None,
) -> None:
    """Verify site_shells.py render_year_in_data_body_html matches site/app.js renderYearInDataModal 1:1."""
    payload = load_data_json(data_path)
    cross_year = (
        CrossYearJson.model_validate_json(cross_path.read_text(encoding="utf-8"))
        if cross_path is not None
        else None
    )
    py_html = render_year_in_data_body_html(payload, cross_year=cross_year)

    page.goto(f"{server_url}/{year}/year-in-data/")
    page.wait_for_selector("#year-data-content .yd-kpi-grid")
    # Force a fresh client-side re-render to ensure we compare app.js output, not just static HTML
    page.evaluate("() => { STATE.yearDataCache = null; renderYearInDataModal(); }")

    compared = page.evaluate(_NORMALIZE_YD_DOM_JS, py_html)
    assert compared["liveChildren"] == compared["pyChildren"]


def test_js_and_python_year_in_data_dom_parity_synthetic_edge_cases(
    page: Page,
    server_url: str,
) -> None:
    """Verify 1:1 Year-in-Data parity on <50 songs, non-35 sources, shadow-rank risers, and fractional lone wolves."""
    raw = json.loads(TEST_DATA_2026_PATH.read_text(encoding="utf-8"))
    # Add a hybrid source with card_name + shadow_rank=1.0 so a shadow-rank citation becomes top Conviction riser,
    # and add a fractional #1.5 lone-wolf song.
    raw["config"]["sources"]["Guardian"]["card_name"] = "The Guardian"
    raw["config"]["sources"]["Guardian"]["shadow_rank"] = 1.0
    raw["songs"][4]["sources"] = [
        {"name": "Guardian", "rank": None, "uses_shadow_rank": True, "quote": "Great"},
        {"name": "Consequence", "rank": 20, "uses_shadow_rank": False, "quote": "Solid"},
    ]
    raw["songs"][4]["list_count"] = 2
    raw["songs"][-1]["sources"] = [
        {"name": "Stereogum", "rank": 1.5, "uses_shadow_rank": False, "quote": "Tied #1"}
    ]
    raw["songs"][-1]["list_count"] = 1

    payload = DataJson.model_validate(raw)
    py_html = render_year_in_data_body_html(payload, cross_year=None)

    encoded = json.dumps(raw).encode("utf-8")
    page.route(
        "**/data/2026/data.json",
        lambda route: route.fulfill(status=200, content_type="application/json", body=encoded),
    )
    page.route(
        "**/data/2026/cross_year.json",
        lambda route: route.fulfill(status=404, content_type="text/plain", body=b"Not found"),
    )

    page.goto(f"{server_url}/2026/year-in-data/")
    page.wait_for_selector("#year-data-content .yd-kpi-grid")
    page.evaluate("() => { STATE.yearDataCache = null; renderYearInDataModal(); }")

    compared = page.evaluate(_NORMALIZE_YD_DOM_JS, py_html)
    assert compared["liveChildren"] == compared["pyChildren"]


