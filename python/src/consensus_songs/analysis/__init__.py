"""Publication overlap, cluster validation, voting-power, sensitivity, and SVG chart utilities."""

from consensus_songs.analysis.overlap import (
    OverlapMatrices,
    audit_editorial_clusters,
    compute_cluster_power_summary,
    compute_overlap_matrices,
    compute_publication_taste_coords,
    compute_publication_taste_coords_nd,
    compute_source_power_scorecard,
)
from consensus_songs.analysis.plots import (
    generate_all_stage5_plots,
    plot_publication_taste_3d_views,
    write_interactive_taste_space_3d_html,
)
from consensus_songs.analysis.sensitivity import (
    compare_consensus_vs_conviction,
    evaluate_curve_split_half,
    rbo_at_k,
    simulate_weight_scenario,
)
from consensus_songs.analysis.year_in_data import (
    build_all_2026_year_in_data_assets,
    build_cross_year_sidecar,
    load_or_build_song_metadata_df,
    write_artists_markdown,
    write_exclusive_songs_markdown,
)

__all__ = [
    "OverlapMatrices",
    "audit_editorial_clusters",
    "build_all_2026_year_in_data_assets",
    "build_cross_year_sidecar",
    "compare_consensus_vs_conviction",
    "compute_cluster_power_summary",
    "compute_overlap_matrices",
    "compute_publication_taste_coords",
    "compute_publication_taste_coords_nd",
    "compute_source_power_scorecard",
    "evaluate_curve_split_half",
    "generate_all_stage5_plots",
    "load_or_build_song_metadata_df",
    "plot_publication_taste_3d_views",
    "rbo_at_k",
    "simulate_weight_scenario",
    "write_artists_markdown",
    "write_exclusive_songs_markdown",
    "write_interactive_taste_space_3d_html",
]
