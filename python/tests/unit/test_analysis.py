"""Unit tests for publication overlap, cluster audit, voting-power scorecard, sensitivity, and SVG plots."""

from __future__ import annotations

import math
from pathlib import Path

from consensus_songs.analysis import (
    audit_editorial_clusters,
    compare_consensus_vs_conviction,
    compute_cluster_power_summary,
    compute_overlap_matrices,
    compute_publication_taste_coords,
    compute_publication_taste_coords_nd,
    compute_source_power_scorecard,
    evaluate_curve_split_half,
    generate_all_stage5_plots,
    plot_publication_taste_3d_views,
    rbo_at_k,
    simulate_weight_scenario,
    write_interactive_taste_space_3d_html,
)
from consensus_songs.schema import (
    AppConfig,
    ClusterConfig,
    DataJson,
    RankingConfig,
    Song,
    SourceCitation,
    SourceConfig,
)


def _mini_analysis_payload() -> DataJson:
    return DataJson(
        year=2026,
        config=AppConfig(
            ranking=RankingConfig(curve_position=30.0, min_sources=1),
            clusters={
                "Tastemakers": ClusterConfig(name="Tastemakers", descriptor="Indie"),
                "Mainstream": ClusterConfig(name="Mainstream", descriptor="Pop"),
                "Specialists": ClusterConfig(name="Specialists", descriptor="Niche"),
            },
            sources={
                "Pitchfork": SourceConfig(url="https://pf.test", weight=1.0, cluster="Tastemakers", type="ranked", song_count=3),
                "Stereogum": SourceConfig(url="https://sg.test", weight=0.8, cluster="Tastemakers", type="ranked", song_count=3),
                "Billboard": SourceConfig(url="https://bb.test", weight=0.7, cluster="Mainstream", type="ranked", song_count=3),
                "EW": SourceConfig(url="https://ew.test", weight=0.6, cluster="Mainstream", type="unranked", song_count=2, shadow_rank=5.5),
                "RA": SourceConfig(url="https://ra.test", weight=0.8, cluster="Specialists", type="ranked", song_count=2),
            },
        ),
        songs=[
            Song(
                id="S1",
                artist="Indie Hero",
                artist_id="A_INDIE",
                name="Track One",
                list_count=3,
                sources=[
                    SourceCitation(name="Pitchfork", rank=1),
                    SourceCitation(name="Stereogum", rank=2),
                    SourceCitation(name="Billboard", rank=18),
                ],
            ),
            Song(
                id="S2",
                artist="Indie Hero",
                artist_id="A_INDIE",
                name="Track Two",
                list_count=2,
                sources=[
                    SourceCitation(name="Pitchfork", rank=4),
                    SourceCitation(name="Stereogum", rank=3),
                ],
            ),
            Song(
                id="S3",
                artist="Pop Star",
                artist_id="A_POP",
                name="Mega Hit",
                list_count=3,
                sources=[
                    SourceCitation(name="Billboard", rank=1),
                    SourceCitation(name="EW", uses_shadow_rank=True),
                    SourceCitation(name="Pitchfork", rank=15),
                ],
            ),
            Song(
                id="S4",
                artist="Pop Star",
                artist_id="A_POP",
                name="Radio Smash",
                list_count=2,
                sources=[
                    SourceCitation(name="Billboard", rank=3),
                    SourceCitation(name="EW", uses_shadow_rank=True),
                ],
            ),
            Song(
                id="S5",
                artist="Club Producer",
                artist_id="A_CLUB",
                name="Warehouse Dub",
                list_count=1,
                sources=[
                    SourceCitation(name="RA", rank=1),
                ],
            ),
            Song(
                id="S6",
                artist="Club Friend",
                artist_id="A_CLUB2",
                name="4AM Mix",
                list_count=2,
                sources=[
                    SourceCitation(name="RA", rank=2),
                    SourceCitation(name="Stereogum", rank=10),
                ],
            ),
        ],
    )


def test_rbo_at_k_bounds_and_monotonicity() -> None:
    items = ["a", "b", "c", "d", "e"]
    assert math.isclose(rbo_at_k(items, items, k=5), 1.0, rel_tol=1e-12)
    assert rbo_at_k(items, ["x", "y", "z", "w", "v"], k=5) == 0.0
    # Top-of-list swap reduces RBO more than bottom-of-list swap
    top_swap = rbo_at_k(items, ["b", "a", "c", "d", "e"], k=5)
    bot_swap = rbo_at_k(items, ["a", "b", "c", "e", "d"], k=5)
    assert 0.0 < top_swap < bot_swap < 1.0


def test_overlap_matrices_cluster_audit_and_power_scorecard(tmp_path: Path) -> None:
    payload = _mini_analysis_payload()
    matrices = compute_overlap_matrices(payload)

    # Symmetry and unit diagonal
    sim = matrices.blended_taste_similarity
    assert list(sim.index) == list(payload.config.sources.keys())
    for k in payload.config.sources:
        assert math.isclose(float(sim.loc[k, k]), 1.0, rel_tol=1e-12)

    # Pitchfork should be much closer to Stereogum than to RA
    assert float(sim.loc["Pitchfork", "Stereogum"]) > float(sim.loc["Pitchfork", "RA"])
    # Billboard should be much closer to EW than to RA
    assert float(sim.loc["Billboard", "EW"]) > float(sim.loc["Billboard", "RA"])

    coords_df, var_exp = compute_publication_taste_coords(payload, matrices)
    assert len(coords_df) == 5
    assert 0.0 <= var_exp[0] <= 1.0

    audit_df = audit_editorial_clusters(payload, matrices)
    assert len(audit_df) == 5
    pf_row = audit_df[audit_df["source_key"] == "Pitchfork"].iloc[0]
    assert pf_row["fit_status"] == "strong_fit"

    scorecard = compute_source_power_scorecard(payload)
    assert len(scorecard) == 5
    assert math.isclose(float(scorecard["top50_point_share_t30_pct"].sum()), 100.0, rel_tol=1e-9)

    cluster_summary = compute_cluster_power_summary(scorecard)
    assert math.isclose(float(cluster_summary["top50_point_share_t30_pct"].sum()), 100.0, rel_tol=1e-9)

    split_df = evaluate_curve_split_half(payload, curve_grid=[0.0, 30.0, 75.0, 100.0], n_trials=20)
    assert len(split_df) == 4

    comp_df = compare_consensus_vs_conviction(payload)
    assert len(comp_df) == len(payload.songs)

    what_if = simulate_weight_scenario(payload, {"RA": 0.2}, scenario_name="Lower RA")
    assert 0.0 <= what_if["rbo25_t30"] <= 1.0

    svg_paths = generate_all_stage5_plots(
        payload=payload,
        matrices=matrices,
        coords_df=coords_df,
        var_explained=var_exp,
        scorecard_df=scorecard,
        cluster_summary_df=cluster_summary,
        split_half_df=split_df,
        comparison_df=comp_df,
        output_dir=tmp_path,
    )
    assert len(svg_paths) == 5
    for p in svg_paths.values():
        assert p.exists()
        assert "<svg" in p.read_text(encoding="utf-8")

    coords_nd, var_nd = compute_publication_taste_coords_nd(payload, matrices, n_dims=5)
    assert "taste_z" in coords_nd.columns
    assert len(var_nd) == 5

    svg_3d = plot_publication_taste_3d_views(coords_nd, var_nd, tmp_path / "taste_3d.svg")
    assert svg_3d.exists()
    assert "<svg" in svg_3d.read_text(encoding="utf-8")

    html_3d = write_interactive_taste_space_3d_html(
        payload=payload,
        matrices=matrices,
        coords_df=coords_nd,
        var_explained_nd=var_nd,
        output_path=tmp_path / "taste_3d.html",
    )
    assert html_3d.exists()
    assert "Publication Taste Space" in html_3d.read_text(encoding="utf-8")


def test_stage5_plots_use_payload_year(tmp_path: Path) -> None:
    payload = _mini_analysis_payload().model_copy(update={"year": 2025})
    matrices = compute_overlap_matrices(payload)
    coords_df, var_exp = compute_publication_taste_coords(payload, matrices)
    scorecard = compute_source_power_scorecard(payload)
    cluster_summary = compute_cluster_power_summary(scorecard)
    split_df = evaluate_curve_split_half(payload, curve_grid=[30.0, 75.0], n_trials=10)
    comp_df = compare_consensus_vs_conviction(payload)

    svg_paths = generate_all_stage5_plots(
        payload=payload,
        matrices=matrices,
        coords_df=coords_df,
        var_explained=var_exp,
        scorecard_df=scorecard,
        cluster_summary_df=cluster_summary,
        split_half_df=split_df,
        comparison_df=comp_df,
        output_dir=tmp_path / "plots_2025",
    )
    expected_titles = {
        "taste_map_2d": "2025 Publication Taste Map",
        "voting_power": "2025 Source Audit",
        "consensus_vs_conviction": "Reshapes the 2025 Leaderboard",
    }
    for key, title_fragment in expected_titles.items():
        svg_text = svg_paths[key].read_text(encoding="utf-8")
        assert title_fragment in svg_text
        assert title_fragment.replace("2025", "2026") not in svg_text

    coords_nd, var_nd = compute_publication_taste_coords_nd(payload, matrices, n_dims=5)
    svg_3d = plot_publication_taste_3d_views(coords_nd, var_nd, tmp_path / "taste_3d_2025.svg", year=2025)
    svg_3d_text = svg_3d.read_text(encoding="utf-8")
    assert "2025 3D Publication Taste Space" in svg_3d_text
    assert "2026 3D Publication Taste Space" not in svg_3d_text

