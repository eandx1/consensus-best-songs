"""Unit tests for per-year static HTML shell generation, sitemap.xml, and robots.txt."""

from __future__ import annotations

import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

import pytest

from consensus_songs.site_shells import (
    _cli_main,
    check_year_html_shells,
    render_sitemap_xml,
    render_year_html,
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
    <p>Cited in <span class="js-year-text">2026</span>.</p>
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
                flags=re.S,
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
