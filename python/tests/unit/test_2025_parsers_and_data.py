"""Unit tests validating multi-year site payloads (`2025` + `2026`) and 2025 parser registry."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys

from consensus_songs.ranking import rank_songs
from consensus_songs.schema import validate_site_data_dir
from consensus_songs.site_shells import check_year_html_shells

REPO_ROOT = Path(__file__).resolve().parents[3]
SITE_DIR = REPO_ROOT / "site"
YEAR_2025_DIR = REPO_ROOT / "years" / "2025"


def test_site_data_dir_validates_both_2025_and_2026_and_shells_in_sync() -> None:
    validated = validate_site_data_dir(SITE_DIR)
    assert set(validated.keys()) == {2025, 2026}

    p25 = validated[2025]
    assert p25.year == 2025
    assert len(p25.config.sources) == 29
    assert len(p25.songs) == 882

    # Verify FADER fractional #6.7 rank and NPR card badge metadata
    assert p25.config.sources["NPR Top 25"].card_name == "NPR"
    assert p25.config.sources["NPR Top 25"].badge_label == "Top 25"
    assert p25.config.sources["NPR Top 125"].card_name == "NPR"
    assert p25.config.sources["NPR Top 125"].badge_label == "Top 125"
    assert p25.config.sources["Guardian"].shadow_rank == 15.5

    fader_67 = [
        (s.artist, s.name, c.rank)
        for s in p25.songs
        for c in s.sources
        if c.name == "FADER" and c.rank == 6.7
    ]
    assert fader_67 == [("Skrilla", "Doot Doot (6 7)", 6.7)]

    ranked = rank_songs(p25, curve_position=25.0)
    assert len(ranked) == 882
    assert ranked[0].song.name == "The Subway"

    assert check_year_html_shells(SITE_DIR) == []


def test_2025_sources_and_parsers_registry_alignment() -> None:
    spec_s = importlib.util.spec_from_file_location("y2025_sources", YEAR_2025_DIR / "sources.py")
    assert spec_s and spec_s.loader
    mod_s = importlib.util.module_from_spec(spec_s)
    spec_s.loader.exec_module(mod_s)

    old_sys_path = list(sys.path)
    saved_modules = {
        k: sys.modules.pop(k)
        for k in list(sys.modules)
        if k == "parsers" or k.startswith("parsers.")
    }
    sys.path.insert(0, str(YEAR_2025_DIR))
    try:
        spec_p = importlib.util.spec_from_file_location(
            "parsers",
            YEAR_2025_DIR / "parsers" / "__init__.py",
            submodule_search_locations=[str(YEAR_2025_DIR / "parsers")],
        )
        assert spec_p and spec_p.loader
        mod_p = importlib.util.module_from_spec(spec_p)
        sys.modules["parsers"] = mod_p
        spec_p.loader.exec_module(mod_p)
        assert set(mod_p.PARSERS.keys()) == set(mod_s.SOURCES.keys())
    finally:
        for k in list(sys.modules):
            if k == "parsers" or k.startswith("parsers."):
                sys.modules.pop(k, None)
        sys.modules.update(saved_modules)
        sys.path[:] = old_sys_path


def test_vercel_json_host_redirects_match_root_and_trailing_slashes() -> None:
    """Ensure host-matched year redirects use `/(.*)` (not `/:path*`, which skips `/` and trailing slashes in `@vercel/routing-utils`)."""
    vercel_cfg = json.loads((REPO_ROOT / "vercel.json").read_text(encoding="utf-8"))
    redirects = vercel_cfg["redirects"]
    host_rules = [r for r in redirects if "has" in r]
    assert len(host_rules) == 4

    expected = {
        "bestsongs2025.com": "https://www.thestereorecord.com/2025/",
        "www.bestsongs2025.com": "https://www.thestereorecord.com/2025/",
        "bestsongs2026.com": "https://www.thestereorecord.com/2026/",
        "www.bestsongs2026.com": "https://www.thestereorecord.com/2026/",
    }
    seen_hosts: dict[str, str] = {}
    for rule in host_rules:
        assert rule["source"] == "/(.*)", "Use `/(.*)` so root `/` and trailing-slash paths match on Vercel"
        assert rule["statusCode"] == 308
        host_cond = rule["has"][0]
        assert host_cond["type"] == "host"
        seen_hosts[host_cond["value"]] = rule["destination"]

    assert seen_hosts == expected
    # Catch-all `/` -> `/2026/` temporary redirect must stay after host-specific rules
    assert redirects[-1] == {"source": "/", "destination": "/2026/", "statusCode": 307}


def test_vercel_analytics_loader_present_in_all_html_shells() -> None:
    """Verify `site/index.html` and all synced per-year shells contain the prod-gated Vercel Analytics loader."""
    site_dir = REPO_ROOT / "site"
    assert check_year_html_shells(site_dir) == []

    for rel in ("index.html", "2025/index.html", "2026/index.html"):
        html = (site_dir / rel).read_text(encoding="utf-8")
        assert "/_vercel/insights/script.js" in html, f"Missing Vercel insights script in {rel}"
        assert 'host === "thestereorecord.com" || host.endsWith(".thestereorecord.com")' in html
        assert 'getItem("va-disable") === "true"' in html


def test_per_year_preload_and_font_cache_headers() -> None:
    """Verify year-isolated `data.json` preloads, initial CLS guards, and `/fonts/*` immutable Cache-Control."""
    site_dir = REPO_ROOT / "site"
    html_2025 = (site_dir / "2025" / "index.html").read_text(encoding="utf-8")
    html_2026 = (site_dir / "2026" / "index.html").read_text(encoding="utf-8")

    assert 'href="/data/2025/data.json"' in html_2025
    assert "/data/2026/data.json" not in html_2025
    assert 'href="/data/2026/data.json"' in html_2026
    assert "/data/2025/data.json" not in html_2026

    for html in (html_2025, html_2026):
        assert 'href="/data/years.json"' in html
        assert "Sora-latin-ext.woff2" not in html
        assert '<link rel="preconnect" href="https://i.ytimg.com" />' in html
        assert 'id="load-more" type="button" class="outline secondary" hidden>' in html

    vercel_cfg = json.loads((REPO_ROOT / "vercel.json").read_text(encoding="utf-8"))
    font_rules = [r for r in vercel_cfg.get("headers", []) if r.get("source") == "/fonts/(.*)"]
    assert len(font_rules) == 1
    header_map = {h["key"]: h["value"] for h in font_rules[0]["headers"]}
    assert header_map.get("Cache-Control") == "public, max-age=31536000, immutable"


def test_vendored_lite_youtube_metadata_license_and_sha256_integrity() -> None:
    """Verify vendored `site/third_party/lite-youtube/` files match `METADATA` SHA-256 digests and no jsDelivr links remain."""
    site_dir = REPO_ROOT / "site"
    tp_dir = site_dir / "third_party" / "lite-youtube"
    metadata_text = (tp_dir / "METADATA").read_text(encoding="utf-8")
    license_text = (tp_dir / "LICENSE").read_text(encoding="utf-8")

    assert 'name: "@justinribeiro/lite-youtube"' in metadata_text
    assert 'version: "1.9.0"' in metadata_text
    assert "MIT License" in license_text
    assert "Copyright (c) 2019 Justin Ribeiro" in license_text

    recorded_hashes = dict(
        re.findall(
            r"#\s+(LICENSE|lite-youtube\.js(?:\.map)?|0001-escape-iframe-title\.patch):\s+([0-9a-f]{64})",
            metadata_text,
        )
    )
    assert set(recorded_hashes.keys()) == {
        "LICENSE",
        "lite-youtube.js",
        "lite-youtube.js.map",
        "0001-escape-iframe-title.patch",
    }
    for filename, expected_sha256 in recorded_hashes.items():
        actual_sha256 = hashlib.sha256((tp_dir / filename).read_bytes()).hexdigest()
        assert actual_sha256 == expected_sha256, f"SHA-256 mismatch for {filename}"

    for rel in ("index.html", "2025/index.html", "2026/index.html"):
        html = (site_dir / rel).read_text(encoding="utf-8")
        assert 'src="/third_party/lite-youtube/lite-youtube.js"' in html
        assert "jsdelivr.net" not in html
