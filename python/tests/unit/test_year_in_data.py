"""Unit tests for 2026 Year in Data generators, 3D contrast viewer, and Markdown link integrity."""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from consensus_songs.analysis import (
    build_cross_year_sidecar,
    compute_overlap_matrices,
    compute_publication_taste_coords_nd,
    write_artists_markdown,
    write_exclusive_songs_markdown,
    write_interactive_taste_space_3d_html,
)
from consensus_songs.analysis.year_in_data import (
    plot_citation_distribution_and_step_ladder,
    plot_song_vs_artist_exclusivity_by_source,
)
from consensus_songs.schema import CrossYearJson, DataJson

REPO_ROOT = Path(__file__).resolve().parents[3]


def _github_slug(heading: str) -> str:
    """Replicate GitHub Markdown heading anchor slugification."""
    clean = re.sub(r"`([^`]*)`", r"\1", heading.strip().lower())
    clean = re.sub(r"[^\w\s-]", "", clean)
    return re.sub(r"\s", "-", clean)


def test_2026_readme_and_year_in_data_links_and_toc_anchors_resolve() -> None:
    """Every local relative image/file link and #anchor in years/2026/README.md and YEAR_IN_DATA.md must resolve."""
    for rel_doc in ("years/2026/README.md", "years/2026/YEAR_IN_DATA.md"):
        doc_path = REPO_ROOT / rel_doc
        assert doc_path.exists(), f"Missing {rel_doc}"
        text = doc_path.read_text(encoding="utf-8")

        headings = {
            _github_slug(m.group(1))
            for m in re.finditer(r"^#{1,6}\s+(.+)$", text, flags=re.MULTILINE)
        }

        for match in re.finditer(r"!?\[[^\]]*\]\(([^)]+)\)", text):
            target = match.group(1).strip()
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            if target.startswith("#"):
                anchor = target[1:]
                assert anchor in headings, f"Broken ToC anchor #{anchor} in {rel_doc}"
            else:
                rel_part = target.split("#", 1)[0]
                resolved = (doc_path.parent / rel_part).resolve()
                assert resolved.exists(), f"Broken relative path {target} -> {resolved} in {rel_doc}"


def test_mirrored_3d_html_contains_pairwise_contrast_and_matches_repo_copy() -> None:
    """site/analysis/2026/taste-space-3d.html must match the repo copy, include SEO meta & on-demand draw, and match vercel.json CSP SHA-256."""
    import base64
    import hashlib
    import json

    repo_html = REPO_ROOT / "years/2026/analysis/06_publication_taste_space_3d.html"
    site_html = REPO_ROOT / "site/analysis/2026/taste-space-3d.html"
    assert repo_html.exists() and site_html.exists()
    content = site_html.read_text(encoding="utf-8")
    assert content == repo_html.read_text(encoding="utf-8")
    assert 'id="sel-contrast"' in content
    assert '"pairs":' in content
    assert "https://www.thestereorecord.com/2026/" in content

    # SEO / social / icon tags
    assert (
        '<link rel="canonical" href="https://www.thestereorecord.com/analysis/2026/taste-space-3d.html">'
        in content
    )
    assert '<meta name="description" content="Interactive 3D publication taste' in content
    assert '<meta name="theme-color" content="#0f172a">' in content
    assert '<meta name="color-scheme" content="dark">' in content
    assert '<meta property="og:site_name" content="The Stereo Record">' in content
    assert '<meta property="og:image" content="https://www.thestereorecord.com/og-image.png">' in content
    assert '<meta name="twitter:card" content="summary_large_image">' in content
    assert '<link rel="icon" type="image/svg+xml" href="/favicon.svg">' in content
    assert '<link rel="icon" type="image/png" href="/favicon-96x96.png" sizes="96x96">' in content

    # On-demand scheduleDraw() & prefers-reduced-motion (no unconditional idle rAF loop)
    assert "function scheduleDraw()" in content
    assert "(prefers-reduced-motion: reduce)" in content
    assert "if (autoSpin && !document.hidden) scheduleDraw();" in content
    assert content.count("requestAnimationFrame(drawFrame)") == 1

    # CSP SHA-256 parity with vercel.json (no 'unsafe-inline' in script-src)
    scripts = re.findall(r"<script>(.*?)</script>", content, flags=re.DOTALL)
    assert len(scripts) == 1
    expected_sha = "sha256-" + base64.b64encode(
        hashlib.sha256(scripts[0].encode("utf-8")).digest()
    ).decode("ascii")

    vercel_cfg = json.loads((REPO_ROOT / "vercel.json").read_text(encoding="utf-8"))
    global_headers = next(
        h["headers"] for h in vercel_cfg["headers"] if h["source"] == "/(.*)"
    )
    csp = next(item["value"] for item in global_headers if item["key"] == "Content-Security-Policy")
    script_src_m = re.search(r"script-src\s+([^;]+)", csp)
    assert script_src_m is not None
    script_src = script_src_m.group(1)
    assert "'unsafe-inline'" not in script_src
    assert f"'{expected_sha}'" in script_src


def test_year_in_data_markdown_and_svg_generators(tmp_path: Path) -> None:
    """Generators produce valid non-empty Markdown tables, SVGs, and 3D HTML from data.json."""
    p26 = DataJson.model_validate_json((REPO_ROOT / "site/data/2026/data.json").read_text(encoding="utf-8"))
    p25 = DataJson.model_validate_json((REPO_ROOT / "site/data/2025/data.json").read_text(encoding="utf-8"))

    artists_md = write_artists_markdown(p26, tmp_path / "ARTISTS.md")
    excl_md = write_exclusive_songs_markdown(p26, tmp_path / "EXCLUSIVE_SONGS.md")
    assert "Olivia Rodrigo" in artists_md.read_text(encoding="utf-8")
    assert "+Acclaim #12" in artists_md.read_text(encoding="utf-8")
    assert "Exclusive Songs by Publication (905 of 1,160 Songs)" in excl_md.read_text(encoding="utf-8")

    svg7 = plot_citation_distribution_and_step_ladder(p26, p25, tmp_path / "07.svg")
    svg8 = plot_song_vs_artist_exclusivity_by_source(p26, tmp_path / "08.svg")
    assert svg7.read_text(encoding="utf-8").lstrip().startswith("<?xml")
    assert svg8.read_text(encoding="utf-8").lstrip().startswith("<?xml")

    matrices = compute_overlap_matrices(p26)
    coords_nd, var_nd = compute_publication_taste_coords_nd(p26, matrices, n_dims=5)
    html_out = write_interactive_taste_space_3d_html(
        payload=p26,
        matrices=matrices,
        coords_df=coords_nd,
        var_explained_nd=var_nd,
        output_path=tmp_path / "taste3d.html",
    )
    assert isinstance(coords_nd, pd.DataFrame)
    assert html_out.stat().st_size > 50_000


def test_2026_cross_year_sidecar_matches_generator_and_omits_2025() -> None:
    """site/data/2026/cross_year.json stays in exact sync with 2025+2026 payloads and 2025 has none."""
    p25 = DataJson.model_validate_json((REPO_ROOT / "site/data/2025/data.json").read_text(encoding="utf-8"))
    p26 = DataJson.model_validate_json((REPO_ROOT / "site/data/2026/data.json").read_text(encoding="utf-8"))

    assert not (REPO_ROOT / "site/data/2025/cross_year.json").exists()
    on_disk_path = REPO_ROOT / "site/data/2026/cross_year.json"
    assert on_disk_path.exists()
    sidecar = CrossYearJson.model_validate_json(on_disk_path.read_bytes())
    assert sidecar.year == 2026
    assert sidecar.prior_year == 2025
    assert len(sidecar.songs) == 7
    assert sidecar.songs[0].song_id == "USSM12504190"  # Choosin' Texas

    # Verify deterministic generator matches checked-in sidecar byte-for-byte
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        regen_path = build_cross_year_sidecar(p25, p26, Path(td) / "cross_year.json")
        assert regen_path.read_text(encoding="utf-8") == on_disk_path.read_text(encoding="utf-8")


def test_load_song_metadata_03_media_fallback_na_titles_and_empty_durations(
    tmp_path: Path,
) -> None:
    from consensus_songs.analysis.year_in_data import (
        load_or_build_song_metadata_df,
        plot_platform_coverage_and_durations,
    )
    from consensus_songs.schema import (
        AppConfig,
        ClusterConfig,
        RankingConfig,
        Song,
        SourceCitation,
        SourceConfig,
    )

    payload = DataJson(
        year=2026,
        config=AppConfig(
            ranking=RankingConfig(),
            clusters={"C": ClusterConfig(name="C", descriptor="D")},
            sources={
                "S1": SourceConfig(
                    url="https://example.com",
                    weight=1.0,
                    cluster="C",
                    type="ranked",
                    song_count=2,
                )
            },
        ),
        songs=[
            Song(
                id="ISRC_SP",
                artist="Artist One",
                name="N/A",
                list_count=1,
                sources=[SourceCitation(name="S1", rank=1)],
            ),
            Song(
                id="ISRC_AP",
                artist="Artist Two",
                name="No Duration Yet",
                list_count=1,
                sources=[SourceCitation(name="S1", rank=2)],
            ),
        ],
    )

    # 1. Build from `03_media.csv` using `spotify_duration_ms` / `apple_duration_ms`
    year_dir = tmp_path / "year_build"
    (year_dir / "caches").mkdir(parents=True)
    (year_dir / "checkpoints").mkdir(parents=True)
    (year_dir / "caches/spotify_cache.json").write_text("{}", encoding="utf-8")
    (year_dir / "checkpoints/03_media.csv").write_text(
        "canonical_id,spotify_duration_ms,apple_duration_ms\n"
        "ISRC_SP,210000,\n"
        "ISRC_AP,,185000\n",
        encoding="utf-8",
    )
    summary_csv = tmp_path / "summary.csv"
    built_df = load_or_build_song_metadata_df(
        payload, year_dir=year_dir, summary_csv_path=summary_csv
    )
    by_id = built_df.set_index("id")
    assert by_id.loc["ISRC_SP", "duration_sec"] == 210.0
    assert by_id.loc["ISRC_AP", "duration_sec"] == 185.0

    # 2. Read fallback `summary_csv_path` with `"N/A"` song title and blank `duration_sec`
    empty_dur_csv = tmp_path / "summary_empty_dur.csv"
    empty_dur_csv.write_text(
        "id,artist,name,release_date,release_month,duration_sec\n"
        "ISRC_SP,Artist One,N/A,2026-03-01,2026-03,\n"
        "ISRC_AP,Artist Two,None,2026-04-01,2026-04,\n",
        encoding="utf-8",
    )
    loaded_df = load_or_build_song_metadata_df(
        payload,
        year_dir=tmp_path / "no_caches_dir",
        summary_csv_path=empty_dur_csv,
    )
    assert list(loaded_df["name"]) == ["N/A", "None"]
    assert loaded_df["duration_sec"].isna().all()

    # 3. `plot_platform_coverage_and_durations` handles empty `dur_map` without `StatisticsError`
    svg_out = plot_platform_coverage_and_durations(
        payload.model_copy(update={"year": 2025}),
        payload,
        loaded_df,
        tmp_path / "15_empty_dur.svg",
    )
    assert svg_out.exists()
    assert "<svg" in svg_out.read_text(encoding="utf-8")
