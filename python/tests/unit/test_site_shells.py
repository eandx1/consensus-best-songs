"""Unit tests for per-year static HTML shell generation, sitemap.xml, and robots.txt."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from consensus_songs.schema import CrossYearJson, DataJson
from consensus_songs.site_shells import (
    _cli_main,
    check_year_html_shells,
    render_sitemap_xml,
    render_year_html,
    render_year_in_data_body_html,
    render_year_in_data_html,
    sync_year_html_shells,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
SITE_DIR = REPO_ROOT / "site"

_SAMPLE_TEMPLATE = """<!doctype html>
<html lang="en">
  <head>
    <link rel="canonical" href="https://www.thestereorecord.com/2026/" />
    <title>The Stereo Record · Best Songs 2026</title>
    <meta property="og:url" content="https://www.thestereorecord.com/2026/" />
    <meta property="og:title" content="The Stereo Record · Best Songs 2026" />
    <meta property="og:description" content="Explore the consensus top songs of 2026 across music publications." />
    <meta name="twitter:url" content="https://www.thestereorecord.com/2026/" />
    <meta name="twitter:title" content="The Stereo Record · Best Songs 2026" />
    <meta name="twitter:description" content="Explore the consensus top songs of 2026 across music publications." />
  </head>
  <body>
    <button id="site-year-pill" type="button" class="year-pill js-year-text">2026</button>
    <div id="ranking-view">
      <p>Cited in <span class="js-year-text">2026</span>.</p>
    </div>
    <section id="year-data-view" class="year-data-view" hidden>
      <div id="year-data-content" class="year-data-page-body"></div>
    </section>
    <p>Publications included in the <span class="js-year-text">2026</span> aggregate</p>
  </body>
</html>
"""


def test_render_year_html_2025_and_2026() -> None:
    assert render_year_html(_SAMPLE_TEMPLATE, 2026) == _SAMPLE_TEMPLATE

    rendered_2025 = render_year_html(_SAMPLE_TEMPLATE, 2025)
    assert "2026" not in rendered_2025
    assert rendered_2025.count("https://www.thestereorecord.com/2025/") == 3
    assert rendered_2025.count("Best Songs 2025") == 3
    assert rendered_2025.count("top songs of 2025") == 2
    assert '<button id="site-year-pill" type="button" class="year-pill js-year-text">2025</button>' in rendered_2025
    assert rendered_2025.count('<span class="js-year-text">2025</span>') == 2


def test_render_year_html_full_site_index_has_no_stale_2026() -> None:
    template = (SITE_DIR / "index.html").read_text(encoding="utf-8")
    assert render_year_html(template, 2026) == template

    rendered_2025 = render_year_html(template, 2025)
    assert "2026" not in rendered_2025
    assert "https://www.thestereorecord.com/2025/" in rendered_2025
    assert "<title>The Stereo Record · Best Songs 2025</title>" in rendered_2025


def test_render_year_html_rejects_invalid_years() -> None:
    with pytest.raises(ValueError):
        render_year_html(_SAMPLE_TEMPLATE, True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        render_year_html(_SAMPLE_TEMPLATE, 1999)
    with pytest.raises(ValueError):
        render_year_html(_SAMPLE_TEMPLATE, 2101)


def test_sync_year_html_shells_writes_and_verifies_tmp_site(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text(_SAMPLE_TEMPLATE, encoding="utf-8")
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True)
    (data_dir / "years.json").write_text(
        json.dumps(
            [
                {"year": 2026, "label": "2026", "default": True, "data_path": "/data/2026/data.json"},
                {"year": 2025, "label": "2025", "default": False, "data_path": "/data/2025/data.json"},
            ]
        ),
        encoding="utf-8",
    )

    written = sync_year_html_shells(tmp_path)
    assert written == [
        tmp_path / "2026" / "index.html",
        tmp_path / "2026" / "year-in-data" / "index.html",
        tmp_path / "2025" / "index.html",
        tmp_path / "2025" / "year-in-data" / "index.html",
        tmp_path / "sitemap.xml",
    ]
    assert (tmp_path / "2026" / "index.html").read_text(encoding="utf-8") == _SAMPLE_TEMPLATE
    assert "Best Songs 2025" in (tmp_path / "2025" / "index.html").read_text(encoding="utf-8")
    assert "2026 Year in Data" in (
        tmp_path / "2026" / "year-in-data" / "index.html"
    ).read_text(encoding="utf-8")
    assert "2025 Year in Data" in (
        tmp_path / "2025" / "year-in-data" / "index.html"
    ).read_text(encoding="utf-8")
    sitemap_content = (tmp_path / "sitemap.xml").read_text(encoding="utf-8")
    assert "https://www.thestereorecord.com/2026/" in sitemap_content
    assert "https://www.thestereorecord.com/2026/year-in-data/" in sitemap_content
    assert check_year_html_shells(tmp_path) == []
    assert _cli_main([str(tmp_path), "--check"]) == 0

    (tmp_path / "2025" / "index.html").write_text("stale", encoding="utf-8")
    assert check_year_html_shells(tmp_path) == [tmp_path / "2025" / "index.html"]
    assert _cli_main([str(tmp_path), "--check"]) == 1

    sync_year_html_shells(tmp_path)
    (tmp_path / "2026" / "year-in-data" / "index.html").write_text("stale", encoding="utf-8")
    assert check_year_html_shells(tmp_path) == [
        tmp_path / "2026" / "year-in-data" / "index.html"
    ]
    assert _cli_main([str(tmp_path), "--check"]) == 1

    sync_year_html_shells(tmp_path)
    (tmp_path / "sitemap.xml").write_text("stale", encoding="utf-8")
    assert check_year_html_shells(tmp_path) == [tmp_path / "sitemap.xml"]
    assert _cli_main([str(tmp_path), "--check"]) == 1


def test_on_disk_site_shells_in_sync_with_index_html() -> None:
    template = (SITE_DIR / "index.html").read_text(encoding="utf-8")
    manifest = json.loads((SITE_DIR / "data" / "years.json").read_text(encoding="utf-8"))
    for entry in manifest:
        year = int(entry["year"])
        shell_path = SITE_DIR / str(year) / "index.html"
        if shell_path.exists():
            shell_text = shell_path.read_text(encoding="utf-8")
            assert shell_text == render_year_html(template, year, SITE_DIR)
            m = re.search(
                r'<script id="year-itemlist-jsonld" type="application/ld\+json">\n(.*?)\n    </script>',
                shell_text,
                flags=re.DOTALL,
            )
            assert m is not None, f"Missing Top-25 JSON-LD in {shell_path}"
            jsonld = json.loads(m.group(1))
            assert jsonld["@context"] == "https://schema.org"
            assert jsonld["@type"] == "ItemList"
            assert jsonld["url"] == f"https://www.thestereorecord.com/{year}/"
            assert jsonld["numberOfItems"] == 25
            assert len(jsonld["itemListElement"]) == 25
            assert [it["position"] for it in jsonld["itemListElement"]] == list(range(1, 26))
            first_rec = jsonld["itemListElement"][0]["item"]
            assert first_rec["@type"] == "MusicRecording"
            assert first_rec["byArtist"]["@type"] == "MusicGroup"
            if year == 2026:
                assert first_rec["name"] == "Melatonin"
                assert first_rec["byArtist"]["name"] == "Tinashe"
        yd_path = SITE_DIR / str(year) / "year-in-data" / "index.html"
        if yd_path.exists():
            yd_text = yd_path.read_text(encoding="utf-8")
            assert yd_text == render_year_in_data_html(template, year, SITE_DIR)
            assert 'id="year-itemlist-jsonld"' not in yd_text

    yd_2026 = (SITE_DIR / "2026" / "year-in-data" / "index.html").read_text(encoding="utf-8")
    assert "<title>The Stereo Record · 2026 Year in Data</title>" in yd_2026
    assert 'href="https://www.thestereorecord.com/2026/year-in-data/"' in yd_2026
    assert '<body class="view-year-data">' in yd_2026
    assert '<div id="ranking-view" hidden>' in yd_2026
    assert 'id="year-data-view"' in yd_2026
    assert "Songs split across 2025 &amp; 2026" in yd_2026
    assert "Choosin&#x27; Texas" in yd_2026
    assert "Charli xcx" in yd_2026

    yd_2025 = (SITE_DIR / "2025" / "year-in-data" / "index.html").read_text(encoding="utf-8")
    assert "<title>The Stereo Record · 2025 Year in Data</title>" in yd_2025
    assert 'href="https://www.thestereorecord.com/2025/year-in-data/"' in yd_2025
    assert '<body class="view-year-data">' in yd_2025
    assert '<div id="ranking-view" hidden>' in yd_2025
    assert 'id="yd-cross-year-section"' not in yd_2025


def test_render_sitemap_xml_and_on_disk_robots_txt() -> None:
    with pytest.raises(ValueError):
        render_sitemap_xml([])
    with pytest.raises(ValueError):
        render_sitemap_xml([True])  # type: ignore[list-item]

    manifest = json.loads((SITE_DIR / "data" / "years.json").read_text(encoding="utf-8"))
    years = [int(entry["year"]) for entry in manifest]

    sitemap_text = (SITE_DIR / "sitemap.xml").read_text(encoding="utf-8")
    assert sitemap_text == render_sitemap_xml(years)

    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    root = ET.fromstring(sitemap_text)
    assert root.tag == "{http://www.sitemaps.org/schemas/sitemap/0.9}urlset"
    locs = [el.text for el in root.findall("sm:url/sm:loc", ns)]
    expected_locs: list[str] = []
    for year in years:
        expected_locs.append(f"https://www.thestereorecord.com/{year}/")
        expected_locs.append(f"https://www.thestereorecord.com/{year}/year-in-data/")
    assert locs == expected_locs

    robots_text = (SITE_DIR / "robots.txt").read_text(encoding="utf-8")
    assert "User-agent: *\nAllow: /" in robots_text
    assert "Disallow:" not in robots_text
    assert "Sitemap: https://www.thestereorecord.com/sitemap.xml" in robots_text


def test_dynamic_template_year_2027_and_resilient_anchors(tmp_path: Path) -> None:
    """`site_shells` derives the template year from `years.json` (`default: true`) and handles reformatted anchors."""
    template_2027 = """<!doctype html>
<html lang="en">
  <head>
    <link rel="canonical" href="https://www.thestereorecord.com/2027/" />
    <title>The Stereo Record · Best Songs 2027</title>
    <meta name="description" content="Default description" />
    <meta property="og:url" content="https://www.thestereorecord.com/2027/" />
    <meta property="og:title" content="The Stereo Record · Best Songs 2027" />
    <meta property="og:description" content="Explore the top songs of 2027 across music publications." />
    <meta name="twitter:url" content="https://www.thestereorecord.com/2027/" />
    <meta name="twitter:title" content="The Stereo Record · Best Songs 2027" />
    <meta name="twitter:description" content="Explore the top songs of 2027 across music publications." />
    <link rel="preload" href="/data/2027/data.json" as="fetch" crossorigin />
  </head>
  <body data-test="1">
    <nav>
      <ul>
        <li class="nav-item-ranking-only"><button type="button">Tune</button></li>
        <li class="nav-item-year-data-only" hidden><a id="view-ranking-btn" href="/2027/">View ranking</a></li>
      </ul>
    </nav>
    <button id="site-year-pill" type="button" class="year-pill js-year-text">
      2027
    </button>
    <a id="open-year-data-menu" href="/2027/year-in-data/">Year in data</a>
    <div id="ranking-view" class="ranking-container"><span class="js-year-text">2027</span></div>
    <section id="year-data-view" hidden class="year-data-view"><div class="year-data-page-body" id="year-data-content"></div></section>
  </body>
</html>
"""
    (tmp_path / "index.html").write_text(template_2027, encoding="utf-8")
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True)
    (data_dir / "years.json").write_text(
        json.dumps(
            [
                {"year": 2027, "label": "2027", "default": True, "data_path": "/data/2027/data.json"},
                {"year": 2026, "label": "2026", "default": False, "data_path": "/data/2026/data.json"},
                {"year": 2025, "label": "2025", "default": False, "data_path": "/data/2025/data.json"},
            ]
        ),
        encoding="utf-8",
    )

    sync_year_html_shells(tmp_path)
    assert check_year_html_shells(tmp_path) == []

    shell_2027 = (tmp_path / "2027" / "index.html").read_text(encoding="utf-8")
    assert shell_2027 == template_2027

    shell_2026 = (tmp_path / "2026" / "index.html").read_text(encoding="utf-8")
    assert "2027" not in shell_2026
    assert 'href="/2026/">View ranking</a>' in shell_2026
    assert 'href="/data/2026/data.json"' in shell_2026
    assert 'href="/2026/year-in-data/"' in shell_2026

    yd_2026 = (tmp_path / "2026" / "year-in-data" / "index.html").read_text(encoding="utf-8")
    assert "2027" not in yd_2026
    assert "<title>The Stereo Record · 2026 Year in Data</title>" in yd_2026
    assert '<body data-test="1" class="view-year-data">' in yd_2026
    assert '<li class="nav-item-ranking-only" hidden>' in yd_2026
    assert '<li class="nav-item-year-data-only">' in yd_2026
    assert '<div id="ranking-view" class="ranking-container" hidden>' in yd_2026
    assert '<section id="year-data-view" class="year-data-view">' in yd_2026


def test_missing_template_anchors_raise_value_error() -> None:
    """Missing required anchors in `template_html` raise `ValueError` instead of silently producing broken shells."""
    # Missing canonical URL
    with pytest.raises(ValueError, match="canonical URL"):
        render_year_html(
            "<html><head><title>Best Songs 2026</title></head>"
            '<body><span class="js-year-text">2026</span></body></html>',
            2025,
        )

    # Missing title anchor
    with pytest.raises(ValueError, match="title anchor"):
        render_year_html(
            '<html><head><link rel="canonical" href="https://www.thestereorecord.com/2026/" /></head>'
            '<body><span class="js-year-text">2026</span></body></html>',
            2025,
        )

    # Missing .js-year-text anchor
    with pytest.raises(ValueError, match="js-year-text"):
        render_year_html(
            '<html><head><link rel="canonical" href="https://www.thestereorecord.com/2026/" />'
            "<title>The Stereo Record · Best Songs 2026</title></head><body></body></html>",
            2025,
        )

    # Missing #ranking-view in render_year_in_data_html
    no_ranking_view = _SAMPLE_TEMPLATE.replace('id="ranking-view"', 'id="other-view"')
    with pytest.raises(ValueError, match="ranking-view"):
        render_year_in_data_html(no_ranking_view, 2026)

    # Missing hidden #year-data-view in render_year_in_data_html
    no_yd_hidden = _SAMPLE_TEMPLATE.replace(
        '<section id="year-data-view" class="year-data-view" hidden>',
        '<section id="year-data-view" class="year-data-view">',
    )
    with pytest.raises(ValueError, match="year-data-view"):
        render_year_in_data_html(no_yd_hidden, 2026)

    # Missing #year-data-content in render_year_in_data_html
    no_yd_content = _SAMPLE_TEMPLATE.replace('id="year-data-content"', 'id="wrong-content"')
    with pytest.raises(ValueError, match="year-data-content"):
        render_year_in_data_html(no_yd_content, 2026)


def test_year_in_data_body_dynamic_total_sources_fractional_lone_wolves_and_shadow_badges() -> None:
    """Verify `{total_sources}` in 3D callout, `float(rank)` lone_wolves sort, shadow-rank `top_badge`, and 2027 deep-dive URL."""
    raw_payload = {
        "year": 2026,
        "config": {
            "ranking": {"curve_position": 25.0, "min_sources": 1},
            "clusters": {
                "Tastemakers": {"name": "Tastemakers", "descriptor": "Indie"},
                "Critical Authority": {"name": "Critical Authority", "descriptor": "Major"},
            },
            "sources": {
                "Alpha": {
                    "url": "https://alpha.example.com",
                    "weight": 0.7,
                    "cluster": "Tastemakers",
                    "type": "ranked",
                    "song_count": 20,
                    "full_name": "Alpha Magazine",
                },
                "Beta": {
                    "url": "https://beta.example.com",
                    "weight": 1.4,
                    "cluster": "Critical Authority",
                    "type": "ranked",
                    "song_count": 20,
                    "full_name": "Beta Review",
                },
                "NPR Top 125": {
                    "url": "https://npr.example.com",
                    "weight": 1.5,
                    "cluster": "Critical Authority",
                    "type": "unranked",
                    "song_count": 100,
                    "shadow_rank": 1.0,
                    "card_name": "NPR",
                    "badge_label": "Top 125",
                    "full_name": "NPR Music",
                },
                "Guardian": {
                    "url": "https://guardian.example.com",
                    "weight": 1.3,
                    "cluster": "Critical Authority",
                    "type": "ranked",
                    "song_count": 25,
                    "shadow_rank": 1.0,
                    "full_name": "The Guardian",
                },
            },
        },
        "songs": [
            # Lone wolves with fractional ranks 1.2 (lower weight 0.7) vs 1.8 (higher weight 1.4):
            # int() truncation would wrongly put 1.8 before 1.2; float() keeps 1.0 -> 1.2 -> 1.8!
            {
                "id": "USRC12690001",
                "artist": "Wolf One",
                "name": "Exact One",
                "list_count": 1,
                "sources": [{"name": "Alpha", "rank": 1.0}],
                "media": {},
            },
            {
                "id": "USRC12690002",
                "artist": "Wolf Late",
                "name": "Rank One Point Eight",
                "list_count": 1,
                "sources": [{"name": "Beta", "rank": 1.8}],
                "media": {},
            },
            {
                "id": "USRC12690003",
                "artist": "Wolf Early",
                "name": "Rank One Point Two",
                "list_count": 1,
                "sources": [{"name": "Alpha", "rank": 1.2}],
                "media": {},
            },
            # Seed 5 consensus songs ahead of our Conviction risers at C=25 (many mid-rank cites)
            *[
                {
                    "id": f"USRC1269010{i}",
                    "artist": f"Broad Artist {i}",
                    "name": f"Broad Track {i}",
                    "list_count": 3,
                    "sources": [
                        {"name": "Alpha", "rank": 8 + i},
                        {"name": "Beta", "rank": 8 + i},
                        {"name": "Guardian", "rank": 15 + i},
                    ],
                    "media": {},
                }
                for i in range(1, 6)
            ],
            # Conviction riser 1: top citation is unranked `NPR Top 125` (`card_name="NPR"`, `badge_label="Top 125"`)
            {
                "id": "USRC12690201",
                "artist": "Riser Custom",
                "name": "Shadow Custom Badge",
                "list_count": 2,
                "sources": [
                    {"name": "NPR Top 125", "uses_shadow_rank": True},
                    {"name": "Alpha", "rank": 20},
                ],
                "media": {},
            },
            # Conviction riser 2: top citation is hybrid `Guardian` (`uses_shadow_rank=True`, max ranked slot = 20, song_count = 25)
            {
                "id": "USRC12690202",
                "artist": "Riser Hybrid",
                "name": "Shadow Hybrid Badge",
                "list_count": 2,
                "sources": [
                    {"name": "Guardian", "uses_shadow_rank": True},
                    {"name": "Alpha", "rank": 19},
                ],
                "media": {},
            },
        ],
    }

    data_2026 = DataJson.model_validate(raw_payload)
    body_2026 = render_year_in_data_body_html(data_2026, CrossYearJson(year=2026, prior_year=2025, songs=[]))

    # 1. Dynamic {total_sources} (4 sources, never hardcoded 35)
    assert "Rotate all 4 publications in 3D" in body_2026
    assert "Rotate all 35 publications in 3D" not in body_2026

    # 2. Fractional lone_wolves ordering: Exact One (#1) -> Rank One Point Two (#1.2) -> Rank One Point Eight (#1.8)
    idx_1_0 = body_2026.index("Exact One")
    idx_1_2 = body_2026.index("Rank One Point Two")
    idx_1_8 = body_2026.index("Rank One Point Eight")
    assert idx_1_0 < idx_1_2 < idx_1_8
    assert "Alpha <b>#1</b>" in body_2026
    assert "Alpha <b>#1.2</b>" in body_2026
    assert "Beta <b>#1.8</b>" in body_2026

    # 3. Shadow-rank Conviction riser badges honor card_name + badge_label and hybrid max integer rank slot (20, not 25)
    assert '<span class="yd-cite-tag">NPR Top 125</span>' in body_2026
    assert "NPR Top 125 Top 100" not in body_2026
    assert '<span class="yd-cite-tag">Guardian Top 20</span>' in body_2026
    assert "Guardian Top 25" not in body_2026

    # 4. Year >= 2027 uses years/{year}/YEAR_IN_DATA.md (not consensus-best-songs-2025#analysis)
    payload_2027 = dict(raw_payload, year=2027)
    body_2027 = render_year_in_data_body_html(DataJson.model_validate(payload_2027))
    assert "years/2027/YEAR_IN_DATA.md" in body_2027
    assert "consensus-best-songs-2025" not in body_2027


def test_vercel_json_stays_in_sync_with_years_manifest_and_security_headers() -> None:
    """Ensure vercel.json redirects/rewrites cover all years in years.json and include baseline security headers."""
    vercel_cfg = json.loads((REPO_ROOT / "vercel.json").read_text(encoding="utf-8"))
    years_manifest = json.loads((SITE_DIR / "data" / "years.json").read_text(encoding="utf-8"))

    default_entries = [e for e in years_manifest if e.get("default") is True]
    assert len(default_entries) == 1
    default_year = int(default_entries[0]["year"])

    root_redirects = [r for r in vercel_cfg.get("redirects", []) if r.get("source") == "/"]
    assert len(root_redirects) == 1
    assert root_redirects[0]["destination"] == f"/{default_year}/"

    rewrites = {(r["source"], r["destination"]) for r in vercel_cfg.get("rewrites", [])}
    for entry in years_manifest:
        y = int(entry["year"])
        assert (f"/{y}", f"/{y}/index.html") in rewrites
        assert (f"/{y}/", f"/{y}/index.html") in rewrites
        assert (f"/{y}/year-in-data", f"/{y}/year-in-data/index.html") in rewrites
        assert (f"/{y}/year-in-data/", f"/{y}/year-in-data/index.html") in rewrites

    global_header_blocks = [h for h in vercel_cfg.get("headers", []) if h.get("source") == "/(.*)"]
    assert len(global_header_blocks) == 1
    header_map = {item["key"]: item["value"] for item in global_header_blocks[0].get("headers", [])}
    assert header_map.get("X-Content-Type-Options") == "nosniff"
    assert header_map.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "Permissions-Policy" in header_map
    csp = header_map.get("Content-Security-Policy", "")
    assert "default-src 'self'" in csp
    assert "frame-src https://www.youtube-nocookie.com" in csp
    assert "img-src 'self' data: https://i.ytimg.com" in csp
    assert "object-src 'none'" in csp


