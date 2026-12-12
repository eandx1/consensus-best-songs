"""SVG chart generators for Stage 5 publication overlap, voting power, and curve sensitivity."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Mapping

os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib-consensus-songs")

from adjustText import adjust_text
import matplotlib
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import dendrogram

from consensus_songs.analysis.overlap import OverlapMatrices
from consensus_songs.schema import DataJson

# Ensure non-interactive SVG rendering with crisp, selectable text
matplotlib.use("Agg")

CLUSTER_COLORS: dict[str, str] = {
    "Critical Authority": "#2563eb",  # Royal blue
    "Tastemakers": "#0d9488",         # Teal
    "Specialists": "#9333ea",         # Vivid purple
    "Mainstream": "#ea580c",          # Warm amber-orange
}
FALLBACK_COLOR = "#64748b"


def _apply_clean_rc() -> None:
    plt.rcParams.update(
        {
            "svg.fonttype": "none",
            "font.family": "sans-serif",
            "font.sans-serif": ["DejaVu Sans", "Helvetica", "Arial"],
            "axes.edgecolor": "#cbd5e1",
            "axes.linewidth": 0.8,
            "axes.titlesize": 12,
            "axes.titleweight": "bold",
            "axes.labelsize": 10,
            "xtick.labelsize": 8.5,
            "ytick.labelsize": 8.5,
            "figure.facecolor": "#ffffff",
            "axes.facecolor": "#ffffff",
        }
    )


def plot_publication_similarity_clustermap(
    payload: DataJson,
    matrices: OverlapMatrices,
    output_path: Path,
) -> Path:
    """Render dendrogram-ordered publication similarity heatmap with editorial cluster color badges."""
    _apply_clean_rc()
    order = list(matrices.dendrogram_order)
    sim = matrices.blended_taste_similarity.loc[order, order].to_numpy(dtype=np.float64)
    n = len(order)

    fig = plt.figure(figsize=(12.5, 11.2))
    gs = fig.add_gridspec(
        nrows=2,
        ncols=3,
        width_ratios=[1.8, 9.2, 0.35],
        height_ratios=[0.7, 9.2],
        wspace=0.05,
        hspace=0.08,
    )

    # Left dendrogram
    ax_dendro = fig.add_subplot(gs[1, 0])
    if len(matrices.linkage_matrix) > 0:
        dendrogram(
            matrices.linkage_matrix,
            orientation="left",
            ax=ax_dendro,
            color_threshold=0,
            above_threshold_color="#64748b",
            no_labels=True,
        )
        ax_dendro.invert_yaxis()
    ax_dendro.set_axis_off()

    # Main heatmap
    ax_heat = fig.add_subplot(gs[1, 1])
    # Mask diagonal 1.0 slightly or cap vmax at 0.55 so off-diagonal structure pops clearly
    off_diag = sim[~np.eye(n, dtype=bool)]
    vmax = max(0.45, float(np.percentile(off_diag, 99)) * 1.08) if len(off_diag) > 0 else 0.6
    display_mat = np.where(np.eye(n, dtype=bool), np.nan, sim)

    cmap = plt.get_cmap("YlGnBu").with_extremes(bad="#e2e8f0")
    im = ax_heat.imshow(display_mat, cmap=cmap, vmin=0.0, vmax=vmax, aspect="auto")

    labels = [f"{k} ({payload.config.sources[k].song_count})" for k in order]
    ax_heat.set_xticks(np.arange(n))
    ax_heat.set_xticklabels(order, rotation=50, ha="right", fontsize=8.5)
    ax_heat.set_yticks(np.arange(n))
    ax_heat.set_yticklabels(labels, fontsize=8.5)

    # Color tick labels by editorial cluster for instant visual scanning
    for tick, k in zip(ax_heat.get_yticklabels(), order):
        c = CLUSTER_COLORS.get(payload.config.sources[k].cluster, FALLBACK_COLOR)
        tick.set_color(c)
        tick.set_fontweight("bold")
    for tick, k in zip(ax_heat.get_xticklabels(), order):
        c = CLUSTER_COLORS.get(payload.config.sources[k].cluster, FALLBACK_COLOR)
        tick.set_color(c)
        tick.set_fontweight("bold")

    # Annotate cells with similarity >= 0.22 (as integer %)
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            val = sim[i, j]
            if val >= 0.20:
                txt_color = "#ffffff" if val > 0.62 * vmax else "#0f172a"
                ax_heat.text(
                    j,
                    i,
                    f"{val * 100:.0f}",
                    ha="center",
                    va="center",
                    fontsize=6.8,
                    color=txt_color,
                )

    # Colorbar
    ax_cbar = fig.add_subplot(gs[1, 2])
    cbar = fig.colorbar(im, cax=ax_cbar)
    cbar.set_label("Taste Similarity (0–1, Song + Artist Overlap)", fontsize=9)

    # Top title + cluster legend
    ax_top = fig.add_subplot(gs[0, :])
    ax_top.set_axis_off()
    ax_top.text(
        0.0,
        0.72,
        "2026 Publication Taste Similarity & Hierarchical Clustering (28 Lists)",
        fontsize=14,
        fontweight="bold",
        color="#0f172a",
    )
    ax_top.text(
        0.0,
        0.22,
        "Ordered automatically by empirical song + artist overlap (not pre-grouped). Label colors show current 4 editorial groups; cell numbers = similarity × 100.",
        fontsize=9.5,
        color="#475569",
    )
    legend_handles = [
        Patch(facecolor=color, label=cname)
        for cname, color in CLUSTER_COLORS.items()
        if cname in payload.config.clusters
    ]
    ax_top.legend(
        handles=legend_handles,
        loc="lower right",
        ncol=len(legend_handles),
        frameon=False,
        fontsize=9,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return output_path


def plot_publication_taste_map_2d(
    coords_df: pd.DataFrame,
    var_explained: tuple[float, float],
    output_path: Path,
) -> Path:
    """Render 2D classical MDS publication taste map colored by editorial cluster."""
    _apply_clean_rc()
    fig, ax = plt.subplots(figsize=(11.0, 8.2))

    ax.axhline(0.0, color="#e2e8f0", linewidth=1.0, linestyle="--", zorder=1)
    ax.axvline(0.0, color="#e2e8f0", linewidth=1.0, linestyle="--", zorder=1)

    # Draw subtle dashed line from each source to its single closest neighbor
    coord_lookup = {
        str(r["source_key"]): (float(r["taste_x"]), float(r["taste_y"]))
        for r in coords_df.to_dict(orient="records")
    }
    for row in coords_df.to_dict(orient="records"):
        src = str(row["source_key"])
        nbr = str(row["nearest_neighbor"])
        if nbr in coord_lookup:
            x0, y0 = coord_lookup[src]
            x1, y1 = coord_lookup[nbr]
            ax.plot([x0, x1], [y0, y1], color="#cbd5e1", linewidth=0.9, alpha=0.65, zorder=2)

    for cname, grp in coords_df.groupby("cluster", sort=False):
        color = CLUSTER_COLORS.get(str(cname), FALLBACK_COLOR)
        sizes = 45.0 + grp["song_count"].to_numpy(dtype=np.float64) * 2.2
        ax.scatter(
            grp["taste_x"],
            grp["taste_y"],
            s=sizes,
            c=color,
            alpha=0.86,
            edgecolors="#ffffff",
            linewidths=1.4,
            label=str(cname),
            zorder=4,
        )

    texts = []
    for row in coords_df.to_dict(orient="records"):
        color = CLUSTER_COLORS.get(str(row["cluster"]), "#1e293b")
        lbl = f"{row['source_key']} ({row['song_count']})"
        t = ax.text(
            float(row["taste_x"]),
            float(row["taste_y"]),
            lbl,
            fontsize=8.8,
            fontweight="bold",
            color=color,
            zorder=5,
        )
        texts.append(t)

    if len(texts) > 1:
        adjust_text(
            texts,
            ax=ax,
            arrowprops={"arrowstyle": "-", "color": "#94a3b8", "lw": 0.6},
            expand=(1.15, 1.25),
        )

    total_2d_pct = (var_explained[0] + var_explained[1]) * 100.0
    ax.set_title(
        "2026 Publication Taste Map (2D MDS Projection of Song & Artist Overlap)\n",
        pad=16,
        fontsize=13.5,
        color="#0f172a",
    )
    ax.text(
        0.5,
        1.015,
        f"Captures {total_2d_pct:.1f}% of 28-way taste distances; separate niche spokes (e.g. Country vs. Club) split in higher dims — gray lines link each list's closest neighbor.",
        transform=ax.transAxes,
        ha="center",
        va="bottom",
        fontsize=8.6,
        color="#475569",
    )
    ax.set_xlabel(
        f"Dimension 1 ({var_explained[0] * 100:.1f}% variance): Indie & Alternative Critics  <--->  Pop, Rap & Mainstream Crossover",
        fontsize=10,
        color="#334155",
    )
    ax.set_ylabel(
        f"Dimension 2 ({var_explained[1] * 100:.1f}% variance): Shared Consensus Core (High Overlap)  <--->  High-Exclusivity Niche Lists",
        fontsize=10,
        color="#334155",
    )
    ax.grid(True, color="#f1f5f9", linewidth=0.7, zorder=0)
    ax.legend(
        title="Current Editorial Group (bubble size = list length)",
        loc="upper right",
        frameon=True,
        facecolor="#ffffff",
        edgecolor="#cbd5e1",
        fontsize=8.8,
        title_fontsize=8.8,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return output_path


def plot_source_voting_power_and_exclusivity(
    scorecard_df: pd.DataFrame,
    cluster_summary_df: pd.DataFrame,
    output_path: Path,
) -> Path:
    """Render 2-panel horizontal bar chart of song exclusivity vs. actual Top-50 point share."""
    _apply_clean_rc()
    df = scorecard_df.sort_values(by="top50_point_share_t30_pct", ascending=True).reset_index(drop=True)
    y = np.arange(len(df))

    fig, (ax_left, ax_right) = plt.subplots(
        nrows=1,
        ncols=2,
        figsize=(13.8, 9.6),
        sharey=True,
        gridspec_kw={"width_ratios": [1.05, 1.15], "wspace": 0.08},
    )

    # Left panel: Shared vs Exclusive songs
    shared_counts = df["song_count"] - df["exclusive_songs"]
    excl_counts = df["exclusive_songs"]
    ax_left.barh(y, shared_counts, color="#3b82f6", alpha=0.88, height=0.68, label="Shared with >=1 other list")
    ax_left.barh(
        y,
        excl_counts,
        left=shared_counts,
        color="#cbd5e1",
        edgecolor="#94a3b8",
        linewidth=0.6,
        height=0.68,
        label="Unique to this list only (1-list cut)",
    )
    for idx, row in df.iterrows():
        tot = int(row["song_count"])
        ex_pct = float(row["song_exclusivity_pct"])
        ax_left.text(
            tot + 2.2,
            idx,
            f"{tot} ({ex_pct:.0f}% unique)",
            va="center",
            fontsize=7.8,
            color="#334155",
        )

    y_labels = [
        f"{r['source_key']}  [w={r['weight']:.2g}{', unranked' if r['type'] == 'unranked' else ''}]"
        for _, r in df.iterrows()
    ]
    ax_left.set_yticks(y)
    ax_left.set_yticklabels(y_labels, fontsize=8.6)
    for tick, (_, r) in zip(ax_left.get_yticklabels(), df.iterrows()):
        tick.set_color(CLUSTER_COLORS.get(str(r["cluster"]), "#1e293b"))
        tick.set_fontweight("bold")

    ax_left.set_xlim(0, max(245.0, float(df["song_count"].max()) * 1.24))
    ax_left.set_xlabel("List Length (Songs)", fontsize=9.8)
    ax_left.set_title("List Size: Shared Picks vs. Unique Crate-Digs", fontsize=11.5)
    ax_left.grid(axis="x", color="#f1f5f9", linewidth=0.8)
    ax_left.legend(loc="lower right", fontsize=8.2, frameon=True, facecolor="#ffffff")

    # Right panel: Top-50 voting power share at Consensus (t=30) vs Conviction (t=75)
    bar_colors = [CLUSTER_COLORS.get(str(c), FALLBACK_COLOR) for c in df["cluster"]]
    ax_right.barh(
        y + 0.16,
        df["top50_point_share_t30_pct"],
        height=0.34,
        color=bar_colors,
        alpha=0.92,
        label="Consensus Top-50 Point Share (t = 30)",
    )
    ax_right.barh(
        y - 0.18,
        df["top50_point_share_t75_pct"],
        height=0.30,
        color="#94a3b8",
        alpha=0.75,
        label="Conviction Top-50 Point Share (t = 75)",
    )

    equal_share = 100.0 / max(1, len(df))
    ax_right.axvline(equal_share, color="#64748b", linestyle="--", linewidth=1.0, label=f"Equal 1/{len(df)} share ({equal_share:.1f}%)")

    for idx, row in df.iterrows():
        s30 = float(row["top50_point_share_t30_pct"])
        cits = int(row["top50_citations_t30"])
        ax_right.text(
            max(s30, float(row["top50_point_share_t75_pct"])) + 0.14,
            idx,
            f"{s30:.1f}% ({cits}/50 cited)",
            va="center",
            fontsize=7.8,
            color="#0f172a",
        )

    max_share = max(
        float(df["top50_point_share_t30_pct"].max()),
        float(df["top50_point_share_t75_pct"].max()),
    )
    ax_right.set_xlim(0, max_share * 1.32)
    ax_right.set_xlabel("Share of All Points Earned by the Top 50 Songs (%)", fontsize=9.8)
    ax_right.set_title("Effective Voting Power on the Top 50 Leaderboard", fontsize=11.5)
    ax_right.grid(axis="x", color="#f1f5f9", linewidth=0.8)

    # Cluster share summary callout box in lower-right of right panel
    summary_lines = ["Group Share of Consensus Top-50 Points:"]
    for _, crow in cluster_summary_df.iterrows():
        summary_lines.append(
            f"• {crow['cluster']} ({int(crow['source_count'])} lists): {crow['top50_point_share_t30_pct']:.1f}%"
        )
    ax_right.text(
        0.97,
        0.16,
        "\n".join(summary_lines),
        transform=ax_right.transAxes,
        ha="right",
        va="bottom",
        fontsize=8.3,
        color="#0f172a",
        bbox={"boxstyle": "round,pad=0.5", "facecolor": "#f8fafc", "edgecolor": "#cbd5e1"},
    )
    ax_right.legend(loc="lower right", fontsize=8.0, frameon=True, facecolor="#ffffff")

    fig.suptitle(
        "2026 Source Audit: List Length, Song Exclusivity, & Actual Top-50 Voting Power",
        fontsize=13.5,
        fontweight="bold",
        y=0.98,
        color="#0f172a",
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return output_path


def plot_curve_split_half_sensitivity(
    split_half_df: pd.DataFrame,
    output_path: Path,
) -> Path:
    """Render 2-panel curve calibration plot across ``t in [0, 100]``."""
    _apply_clean_rc()
    fig, (ax_top, ax_bot) = plt.subplots(
        nrows=2,
        ncols=1,
        figsize=(10.5, 7.6),
        sharex=True,
        gridspec_kw={"height_ratios": [1.3, 1.0], "hspace": 0.14},
    )

    t = split_half_df["curve_position"].to_numpy(dtype=np.float64)
    rbo_mean = split_half_df["split_half_rbo25_mean"].to_numpy(dtype=np.float64) * 100.0
    rbo_sd = split_half_df["split_half_rbo25_sd"].to_numpy(dtype=np.float64) * 100.0
    t10_mean = split_half_df["split_half_top10_overlap_mean"].to_numpy(dtype=np.float64) * 100.0
    t25_mean = split_half_df["split_half_top25_overlap_mean"].to_numpy(dtype=np.float64) * 100.0

    ax_top.plot(t, rbo_mean, color="#2563eb", linewidth=2.4, marker="o", markersize=4, label="Split-Half Top-25 Agreement (RBO@25 %)")
    ax_top.fill_between(t, rbo_mean - rbo_sd, rbo_mean + rbo_sd, color="#2563eb", alpha=0.14)
    ax_top.plot(t, t25_mean, color="#0d9488", linewidth=2.0, linestyle="--", label="Split-Half Top-25 Shared Songs (%)")
    ax_top.plot(t, t10_mean, color="#7c3aed", linewidth=1.9, linestyle=":", label="Split-Half Top-10 Shared Songs (%)")

    for snap_t, snap_label, snap_color in (
        (30.0, "Default Consensus (t = 30)", "#1d4ed8"),
        (75.0, "Conviction Snap Mark (t = 75)", "#c2410c"),
    ):
        ax_top.axvline(snap_t, color=snap_color, linestyle="--", linewidth=1.3, alpha=0.85)
        ax_bot.axvline(snap_t, color=snap_color, linestyle="--", linewidth=1.3, alpha=0.85)
        ax_top.text(
            snap_t + 1.2,
            ax_top.get_ylim()[0] + 4.0,
            snap_label,
            color=snap_color,
            fontsize=8.8,
            fontweight="bold",
        )

    ax_top.set_ylabel("14-vs-14 Critic Split Agreement (%)", fontsize=9.8)
    ax_top.set_title(
        "Single Ranking Curve Calibration (t = 0..100): Split-Half Reliability vs. Outlier Risk",
        fontsize=12.8,
        pad=12,
    )
    ax_top.grid(True, color="#f1f5f9", linewidth=0.8)
    ax_top.legend(loc="lower left", fontsize=8.6, frameon=True, facecolor="#ffffff")

    # Bottom panel: 1-list & <=2-list infiltration into Top 25 / Top 50
    ax_bot.plot(
        t,
        split_half_df["single_list_in_top25"],
        color="#dc2626",
        linewidth=2.3,
        marker="s",
        markersize=4,
        label="1-List Songs in Top 25",
    )
    ax_bot.plot(
        t,
        split_half_df["single_list_in_top50"],
        color="#f97316",
        linewidth=2.0,
        linestyle="--",
        label="1-List Songs in Top 50",
    )
    ax_bot.plot(
        t,
        split_half_df["two_or_fewer_lists_in_top25"],
        color="#64748b",
        linewidth=1.7,
        linestyle=":",
        label="<=2-List Songs in Top 25",
    )
    ax_bot.set_xlabel(
        "Ranking Curve Slider Position (0 = Ultra-Flat Consensus  ·  30 = Consensus  ·  75 = Conviction  ·  100 = Extreme #1 Passion)",
        fontsize=9.6,
    )
    ax_bot.set_ylabel("Count of Low-Overlap Songs", fontsize=9.8)
    ax_bot.set_xlim(0, 100)
    ax_bot.grid(True, color="#f1f5f9", linewidth=0.8)
    ax_bot.legend(loc="upper left", fontsize=8.6, frameon=True, facecolor="#ffffff")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return output_path


def plot_consensus_vs_conviction_movers(
    comparison_df: pd.DataFrame,
    output_path: Path,
) -> Path:
    """Render 2-panel Consensus (t=30) vs. Conviction (t=75) quadrant + biggest movers dumbbell."""
    _apply_clean_rc()
    fig, (ax_scatter, ax_dumb) = plt.subplots(
        nrows=1,
        ncols=2,
        figsize=(14.2, 7.8),
        gridspec_kw={"width_ratios": [1.05, 1.15], "wspace": 0.22},
    )

    # Left panel: Songs appearing in Top 60 of EITHER Consensus or Conviction
    sub = comparison_df[
        (comparison_df["rank_consensus"] <= 60) | (comparison_df["rank_conviction"] <= 60)
    ].copy()

    archetype_colors: Mapping[str, str] = {
        "Dual Top-25 Leader": "#2563eb",
        "Conviction Passion Riser": "#ea580c",
        "Broad Consensus Pillar": "#0d9488",
        "Steady": "#94a3b8",
    }

    max_r = max(65, int(max(sub["rank_consensus"].max(), sub["rank_conviction"].max())) + 4)
    ax_scatter.plot([1, max_r], [1, max_r], color="#cbd5e1", linestyle="--", linewidth=1.1, zorder=1)

    for arch, grp in sub.groupby("archetype", sort=False):
        ax_scatter.scatter(
            grp["rank_consensus"],
            grp["rank_conviction"],
            s=30.0 + grp["list_count"].to_numpy(dtype=np.float64) * 5.5,
            c=archetype_colors.get(str(arch), "#64748b"),
            alpha=0.85,
            edgecolors="#ffffff",
            linewidths=0.9,
            label=str(arch),
            zorder=3,
        )

    # Label Top 10 consensus + notable extremes
    texts = []
    for row in sub.to_dict(orient="records"):
        rc = int(row["rank_consensus"])
        rv = int(row["rank_conviction"])
        if rc <= 10 or rv <= 8 or (min(rc, rv) <= 25 and abs(rc - rv) >= 18):
            short_title = str(row["name"])
            if len(short_title) > 20:
                short_title = short_title[:18] + "…"
            t = ax_scatter.text(
                rc,
                rv,
                f"{row['artist']} – {short_title}",
                fontsize=7.5,
                color="#0f172a",
                zorder=4,
            )
            texts.append(t)
    if len(texts) > 1:
        adjust_text(texts, ax=ax_scatter, arrowprops={"arrowstyle": "-", "color": "#94a3b8", "lw": 0.5})

    ax_scatter.invert_xaxis()
    ax_scatter.invert_yaxis()
    ax_scatter.set_xlabel("Consensus Rank (t = 30; top-right is #1)", fontsize=9.6)
    ax_scatter.set_ylabel("Conviction Rank (t = 75; top-right is #1)", fontsize=9.6)
    ax_scatter.set_title("Consensus vs. Conviction Rank Comparison", fontsize=11.8)
    ax_scatter.grid(True, color="#f1f5f9", linewidth=0.8)
    ax_scatter.legend(loc="lower left", fontsize=8.2, frameon=True, facecolor="#ffffff")

    # Right panel: Top 8 Conviction Risers (entering Top 40) + Top 8 Consensus Pillars (Top 40 Consensus dropping in Conviction)
    pool = comparison_df[
        (comparison_df["rank_consensus"] <= 45) | (comparison_df["rank_conviction"] <= 45)
    ].copy()
    risers = pool.sort_values(by="rank_delta_to_conviction", ascending=False).head(8)
    pillars = pool.sort_values(by="rank_delta_to_conviction", ascending=True).head(8)
    movers = pd.concat([risers, pillars], ignore_index=True).drop_duplicates(subset=["id"])
    movers = movers.sort_values(by="rank_delta_to_conviction", ascending=True).reset_index(drop=True)

    ym = np.arange(len(movers))
    for idx, row in movers.iterrows():
        rc = int(row["rank_consensus"])
        rv = int(row["rank_conviction"])
        delta = int(row["rank_delta_to_conviction"])
        line_color = "#ea580c" if delta > 0 else "#0d9488"
        ax_dumb.plot([rc, rv], [idx, idx], color=line_color, linewidth=2.2, alpha=0.8, zorder=2)

    ax_dumb.scatter(
        movers["rank_consensus"],
        ym,
        color="#2563eb",
        s=55,
        zorder=4,
        label="Consensus Rank (t = 30)",
    )
    ax_dumb.scatter(
        movers["rank_conviction"],
        ym,
        color="#ea580c",
        s=55,
        marker="D",
        zorder=4,
        label="Conviction Rank (t = 75)",
    )

    mover_labels = []
    for _, row in movers.iterrows():
        delta = int(row["rank_delta_to_conviction"])
        sign = f"+{delta}" if delta > 0 else f"{delta}"
        title = str(row["name"])
        if len(title) > 22:
            title = title[:20] + "…"
        mover_labels.append(f"{row['artist']} – {title} ({int(row['list_count'])} lists, {sign})")

    ax_dumb.set_yticks(ym)
    ax_dumb.set_yticklabels(mover_labels, fontsize=8.2)
    ax_dumb.invert_xaxis()
    ax_dumb.set_xlabel("Rank (#1 on Right  <---  Lower Ranks on Left)", fontsize=9.6)
    ax_dumb.set_title("Biggest Rank Shifts: Passion #1 Risers vs. Broad Pillars", fontsize=11.8)
    ax_dumb.grid(True, color="#f1f5f9", linewidth=0.8)
    ax_dumb.legend(loc="lower left", fontsize=8.4, frameon=True, facecolor="#ffffff")

    fig.suptitle(
        "How Dragging the Ranking Curve Slider Reshapes the 2026 Leaderboard",
        fontsize=13.5,
        fontweight="bold",
        y=0.98,
        color="#0f172a",
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return output_path


def generate_all_stage5_plots(
    *,
    payload: DataJson,
    matrices: OverlapMatrices,
    coords_df: pd.DataFrame,
    var_explained: tuple[float, float],
    scorecard_df: pd.DataFrame,
    cluster_summary_df: pd.DataFrame,
    split_half_df: pd.DataFrame,
    comparison_df: pd.DataFrame,
    output_dir: Path,
) -> dict[str, Path]:
    """Generate all five Stage 5 SVG charts into ``output_dir``."""
    output_dir.mkdir(parents=True, exist_ok=True)
    return {
        "clustermap": plot_publication_similarity_clustermap(
            payload, matrices, output_dir / "01_publication_similarity_clustermap.svg"
        ),
        "taste_map_2d": plot_publication_taste_map_2d(
            coords_df, var_explained, output_dir / "02_publication_taste_map_2d.svg"
        ),
        "voting_power": plot_source_voting_power_and_exclusivity(
            scorecard_df, cluster_summary_df, output_dir / "03_source_voting_power_and_exclusivity.svg"
        ),
        "split_half": plot_curve_split_half_sensitivity(
            split_half_df, output_dir / "04_curve_split_half_sensitivity.svg"
        ),
        "consensus_vs_conviction": plot_consensus_vs_conviction_movers(
            comparison_df, output_dir / "05_consensus_vs_conviction_movers.svg"
        ),
    }


def plot_publication_taste_3d_views(
    coords_df: pd.DataFrame,
    var_explained_nd: tuple[float, ...],
    output_path: Path,
) -> Path:
    """Render static 2-panel 3D taste-space SVG: 3D drop-pin perspective + Dim 1 vs. Dim 3 elevation."""
    _apply_clean_rc()
    v1 = var_explained_nd[0] * 100.0 if len(var_explained_nd) > 0 else 0.0
    v2 = var_explained_nd[1] * 100.0 if len(var_explained_nd) > 1 else 0.0
    v3 = var_explained_nd[2] * 100.0 if len(var_explained_nd) > 2 else 0.0
    tot_3d = v1 + v2 + v3

    fig = plt.figure(figsize=(15.4, 7.8))
    gs = fig.add_gridspec(nrows=1, ncols=2, width_ratios=[1.12, 1.0], wspace=0.16)

    # Left panel: 3D perspective scatter with drop-pins to floor grid
    ax3d = fig.add_subplot(gs[0, 0], projection="3d")
    z_vals = coords_df["taste_z"].to_numpy(dtype=np.float64) if "taste_z" in coords_df else np.zeros(len(coords_df))
    z_floor = float(np.min(z_vals)) - 0.08 if len(z_vals) > 0 else -0.35

    for row in coords_df.to_dict(orient="records"):
        x = float(row["taste_x"])
        y = float(row["taste_y"])
        z = float(row.get("taste_z", 0.0))
        c = CLUSTER_COLORS.get(str(row["cluster"]), FALLBACK_COLOR)
        # Drop-pin stem + subtle floor shadow dot
        ax3d.plot([x, x], [y, y], [z_floor, z], color=c, alpha=0.35, linewidth=1.0)
        ax3d.scatter([x], [y], [z_floor], s=12, c="#cbd5e1", alpha=0.55, edgecolors="none")

    for cname, grp in coords_df.groupby("cluster", sort=False):
        color = CLUSTER_COLORS.get(str(cname), FALLBACK_COLOR)
        sizes = 42.0 + grp["song_count"].to_numpy(dtype=np.float64) * 1.8
        gz = grp["taste_z"] if "taste_z" in grp else np.zeros(len(grp))
        ax3d.scatter(
            grp["taste_x"],
            grp["taste_y"],
            gz,
            s=sizes,
            c=color,
            alpha=0.90,
            edgecolors="#ffffff",
            linewidths=1.0,
            depthshade=True,
            label=str(cname),
        )

    # Label prominent outer & anchor publications in 3D view so labels stay uncluttered
    for row in coords_df.to_dict(orient="records"):
        x = float(row["taste_x"])
        y = float(row["taste_y"])
        z = float(row.get("taste_z", 0.0))
        rad = float(np.sqrt(x * x + y * y + z * z))
        if rad >= 0.25 or int(row["song_count"]) >= 100 or str(row["source_key"]) in {
            "Guardian",
            "Slant",
            "Stereogum",
            "FADER",
            "RA",
            "Holler",
            "Dazed",
            "NPR",
            "Vulture",
            "Complex",
        }:
            color = CLUSTER_COLORS.get(str(row["cluster"]), "#0f172a")
            ax3d.text(
                x,
                y,
                z + 0.016,
                str(row["source_key"]),
                fontsize=7.6,
                fontweight="bold",
                color=color,
            )

    ax3d.set_zlim(z_floor, max(0.40, float(np.max(z_vals)) + 0.07) if len(z_vals) > 0 else 0.4)
    ax3d.view_init(elev=23, azim=-56)
    ax3d.set_xlabel(f"Dim 1 ({v1:.1f}%): Indie <-> Pop/Rap", fontsize=8.8, labelpad=6)
    ax3d.set_ylabel(f"Dim 2 ({v2:.1f}%): Core <-> Niche", fontsize=8.8, labelpad=6)
    ax3d.set_zlabel(f"Dim 3 ({v3:.1f}%): Club/Urban <-> Roots/Country", fontsize=8.8, labelpad=6)
    ax3d.set_title("3D Isometric Drop-Pin View (Dim 1 × Dim 2 × Dim 3)", fontsize=11.8, pad=10)
    ax3d.xaxis.pane.set_facecolor((0.97, 0.98, 0.99, 1.0))
    ax3d.yaxis.pane.set_facecolor((0.97, 0.98, 0.99, 1.0))
    ax3d.zaxis.pane.set_facecolor((0.94, 0.96, 0.98, 1.0))

    # Right panel: Clean 2D Side Elevation (Dim 1 Horizontal vs. Dim 3 Vertical)
    ax_xz = fig.add_subplot(gs[0, 1])
    ax_xz.axhline(0.0, color="#e2e8f0", linewidth=1.0, linestyle="--", zorder=1)
    ax_xz.axvline(0.0, color="#e2e8f0", linewidth=1.0, linestyle="--", zorder=1)

    for cname, grp in coords_df.groupby("cluster", sort=False):
        color = CLUSTER_COLORS.get(str(cname), FALLBACK_COLOR)
        sizes = 45.0 + grp["song_count"].to_numpy(dtype=np.float64) * 2.1
        gz = grp["taste_z"] if "taste_z" in grp else np.zeros(len(grp))
        ax_xz.scatter(
            grp["taste_x"],
            gz,
            s=sizes,
            c=color,
            alpha=0.88,
            edgecolors="#ffffff",
            linewidths=1.3,
            label=str(cname),
            zorder=3,
        )

    texts = []
    for row in coords_df.to_dict(orient="records"):
        color = CLUSTER_COLORS.get(str(row["cluster"]), "#1e293b")
        z = float(row.get("taste_z", 0.0))
        t = ax_xz.text(
            float(row["taste_x"]),
            z,
            f"{row['source_key']} ({row['song_count']})",
            fontsize=8.3,
            fontweight="bold",
            color=color,
            zorder=4,
        )
        texts.append(t)
    if len(texts) > 1:
        adjust_text(
            texts,
            ax=ax_xz,
            arrowprops={"arrowstyle": "-", "color": "#94a3b8", "lw": 0.55},
            expand=(1.15, 1.24),
        )

    ax_xz.set_xlabel(
        f"Dimension 1 ({v1:.1f}% variance): Indie & Alternative Critics  <--->  Pop, Rap & Mainstream Crossover",
        fontsize=9.4,
        color="#334155",
    )
    ax_xz.set_ylabel(
        f"Dimension 3 ({v3:.1f}% variance): Club / Avant-Pop & Rap  <--->  Country / Roots & Public Radio",
        fontsize=9.4,
        color="#334155",
    )
    ax_xz.set_title("Side Elevation (Dim 1 × Dim 3 — Splits Niche Spokes Apart)", fontsize=11.8, pad=10)
    ax_xz.grid(True, color="#f1f5f9", linewidth=0.8, zorder=0)
    ax_xz.legend(
        title="Editorial Group (bubble size = list length)",
        loc="lower right",
        frameon=True,
        facecolor="#ffffff",
        edgecolor="#cbd5e1",
        fontsize=8.3,
        title_fontsize=8.4,
    )

    fig.suptitle(
        f"2026 3D Publication Taste Space (Top 3 MDS Dimensions Capture {tot_3d:.1f}% of 28-Way Overlap Geometry)",
        fontsize=13.5,
        fontweight="bold",
        y=0.99,
        color="#0f172a",
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return output_path


def write_interactive_taste_space_3d_html(
    *,
    payload: DataJson,
    matrices: OverlapMatrices,
    coords_df: pd.DataFrame,
    var_explained_nd: tuple[float, ...],
    output_path: Path,
) -> Path:
    """Write a self-contained, zero-dependency interactive 3D HTML viewer for publication taste space."""
    # Precompute shared song examples and top-5 empirical peers per source
    songs_by_source: dict[str, dict[str, tuple[str, float]]] = {k: {} for k in matrices.source_keys}
    excl_by_source: dict[str, int] = {k: 0 for k in matrices.source_keys}
    for song in payload.songs:
        if song.list_count == 1 and song.sources:
            only_s = song.sources[0].name
            if only_s in excl_by_source:
                excl_by_source[only_s] += 1
        label = f"{song.artist} — {song.name}"
        for cit in song.sources:
            if cit.name in songs_by_source:
                cfg = payload.config.sources[cit.name]
                eff_r = float(cfg.shadow_rank) if cit.uses_shadow_rank else float(cit.rank or 1)
                songs_by_source[cit.name][song.id] = (label, eff_r)

    sim_df = matrices.blended_taste_similarity
    shared_df = matrices.song_shared_counts
    song_ov_df = matrices.song_overlap_coeff
    artist_ov_df = matrices.artist_overlap_coeff

    n_dims = min(5, len(var_explained_nd))
    dim_meta = [
        {
            "key": "dim1",
            "index": 0,
            "pct": round(var_explained_nd[0] * 100.0, 1) if len(var_explained_nd) > 0 else 0.0,
            "label": "Dim 1: Indie/Alt <-> Pop, Rap & Mainstream",
            "short": "Dim 1 (Indie <-> Mainstream)",
        },
        {
            "key": "dim2",
            "index": 1,
            "pct": round(var_explained_nd[1] * 100.0, 1) if len(var_explained_nd) > 1 else 0.0,
            "label": "Dim 2: Consensus Core <-> High-Exclusivity Niche",
            "short": "Dim 2 (Core <-> Niche)",
        },
        {
            "key": "dim3",
            "index": 2,
            "pct": round(var_explained_nd[2] * 100.0, 1) if len(var_explained_nd) > 2 else 0.0,
            "label": "Dim 3: Club/Avant-Pop & Rap <-> Country/Roots & NPR",
            "short": "Dim 3 (Club/Rap <-> Roots/Country)",
        },
        {
            "key": "dim4",
            "index": 3,
            "pct": round(var_explained_nd[3] * 100.0, 1) if len(var_explained_nd) > 3 else 0.0,
            "label": "Dim 4: Rap/Indie Crossover <-> Pure Pop & Hyperpop",
            "short": "Dim 4 (Rap/Rock <-> Pure Pop)",
        },
        {
            "key": "dim5",
            "index": 4,
            "pct": round(var_explained_nd[4] * 100.0, 1) if len(var_explained_nd) > 4 else 0.0,
            "label": "Dim 5: Higher-Order Specialist Residual",
            "short": "Dim 5 (Residual Spoke)",
        },
    ][:n_dims]

    nodes_data: list[dict[str, Any]] = []
    for row in coords_df.to_dict(orient="records"):
        sk = str(row["source_key"])
        cfg = payload.config.sources[sk]
        dims = [float(row.get(f"dim{d + 1}", 0.0)) for d in range(n_dims)]

        # Top 5 neighbors with shared song examples
        peer_series = sim_df.loc[sk].drop(index=sk).sort_values(ascending=False).head(5)
        neighbors: list[dict[str, Any]] = []
        my_songs = songs_by_source[sk]
        for nbr, sval in peer_series.items():
            nbr_key = str(nbr)
            their_songs = songs_by_source[nbr_key]
            common_ids = sorted(
                set(my_songs) & set(their_songs),
                key=lambda sid: my_songs[sid][1] + their_songs[sid][1],
            )
            examples = [my_songs[sid][0] for sid in common_ids[:4]]
            neighbors.append(
                {
                    "key": nbr_key,
                    "cluster": payload.config.sources[nbr_key].cluster,
                    "similarity": round(float(sval), 3),
                    "shared_songs": int(shared_df.loc[sk, nbr_key]),
                    "song_overlap_pct": round(float(song_ov_df.loc[sk, nbr_key]) * 100.0, 0),
                    "artist_overlap_pct": round(float(artist_ov_df.loc[sk, nbr_key]) * 100.0, 0),
                    "examples": examples,
                }
            )

        nodes_data.append(
            {
                "key": sk,
                "full_name": cfg.full_name or sk,
                "cluster": cfg.cluster,
                "color": CLUSTER_COLORS.get(cfg.cluster, FALLBACK_COLOR),
                "type": cfg.type,
                "song_count": cfg.song_count,
                "weight": cfg.weight,
                "exclusivity_pct": round(100.0 * excl_by_source[sk] / max(1, cfg.song_count), 1),
                "mean_peer_sim": round(float(row.get("mean_peer_similarity", 0.0)), 3),
                "dims": dims,
                "neighbors": neighbors,
            }
        )

    embedded_json = json.dumps(
        {
            "year": payload.year,
            "dims": dim_meta,
            "clusters": CLUSTER_COLORS,
            "nodes": nodes_data,
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{payload.year} Publication Taste Space (Interactive 3D MDS)</title>
  <style>
    :root {{
      --bg: #0f172a;
      --panel: #1e293b;
      --border: #334155;
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #38bdf8;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      display: grid;
      grid-template-columns: 1fr 360px;
      height: 100vh;
      overflow: hidden;
    }}
    @media (max-width: 900px) {{
      body {{ grid-template-columns: 1fr; grid-template-rows: 62vh 38vh; }}
    }}
    #stage-wrap {{
      position: relative;
      width: 100%;
      height: 100%;
      overflow: hidden;
    }}
    canvas {{
      display: block;
      width: 100%;
      height: 100%;
      cursor: grab;
    }}
    canvas:active {{ cursor: grabbing; }}
    .toolbar {{
      position: absolute;
      top: 14px;
      left: 14px;
      right: 14px;
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
      background: rgba(15, 23, 42, 0.84);
      border: 1px solid var(--border);
      backdrop-filter: blur(8px);
      padding: 9px 12px;
      border-radius: 10px;
      font-size: 12.5px;
    }}
    .toolbar label {{
      display: inline-flex;
      align-items: center;
      gap: 5px;
      color: var(--muted);
    }}
    select, button {{
      background: var(--panel);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 4px 8px;
      font-size: 12px;
      cursor: pointer;
    }}
    button:hover, select:hover {{ border-color: var(--accent); }}
    button.active {{ background: #0284c7; border-color: #38bdf8; }}
    .legend {{
      position: absolute;
      bottom: 14px;
      left: 14px;
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
      background: rgba(15, 23, 42, 0.84);
      border: 1px solid var(--border);
      padding: 8px 12px;
      border-radius: 8px;
      font-size: 12px;
    }}
    .legend-item {{ display: inline-flex; align-items: center; gap: 6px; }}
    .dot {{ width: 10px; height: 10px; border-radius: 50%; display: inline-block; }}
    aside {{
      background: var(--panel);
      border-left: 1px solid var(--border);
      padding: 16px;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }}
    h1 {{ font-size: 16px; margin: 0; line-height: 1.3; }}
    .sub {{ font-size: 12px; color: var(--muted); margin: 0; line-height: 1.45; }}
    .card {{
      background: rgba(15, 23, 42, 0.55);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 12px;
    }}
    .badge {{
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 600;
      color: #fff;
      margin-bottom: 6px;
    }}
    .stat-grid {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 6px;
      margin-top: 8px;
      font-size: 12px;
    }}
    .stat-box {{
      background: rgba(30, 41, 59, 0.7);
      padding: 6px 8px;
      border-radius: 6px;
    }}
    .stat-box span {{ display: block; font-size: 10.5px; color: var(--muted); }}
    .nbr-list {{ display: flex; flex-direction: column; gap: 8px; margin-top: 8px; }}
    .nbr-item {{
      border-top: 1px solid var(--border);
      padding-top: 8px;
      font-size: 12px;
    }}
    .nbr-head {{ display: flex; justify-content: space-between; font-weight: 600; }}
    .nbr-meta {{ font-size: 11px; color: var(--muted); margin-top: 2px; }}
    .nbr-songs {{ font-size: 11px; color: #cbd5e1; margin-top: 4px; line-height: 1.35; }}
  </style>
</head>
<body>
  <div id="stage-wrap">
    <canvas id="canvas"></canvas>
    <div class="toolbar">
      <label>X <select id="sel-x"></select></label>
      <label>Y <select id="sel-y"></select></label>
      <label>Z <select id="sel-z"></select></label>
      <button id="btn-iso">3D Iso</button>
      <button id="btn-xy">Top (X×Y)</button>
      <button id="btn-xz">Front (X×Z)</button>
      <button id="btn-yz">Side (Y×Z)</button>
      <button id="btn-spin">Auto-Spin</button>
      <button id="btn-pins" class="active">Drop-Pins</button>
    </div>
    <div class="legend" id="legend"></div>
  </div>
  <aside>
    <div>
      <h1>{payload.year} Publication Taste Space (3D+)</h1>
      <p class="sub" id="var-readout"></p>
      <p class="sub" style="margin-top:4px;">Drag to rotate · Scroll to zoom · Hover or click any bubble to lock and inspect its true 28-D closest peers (with zero pass-through clutter).</p>
    </div>
    <div id="inspector" class="card"></div>
  </aside>

  <script>
    const DATA = {embedded_json};
    const canvas = document.getElementById("canvas");
    const ctx = canvas.getContext("2d");

    let axisX = 0, axisY = 1, axisZ = 2;
    let yaw = -0.68, pitch = 0.36, zoom = 1.0;
    let showPins = true, autoSpin = false;
    let hoveredNode = null, lockedNode = null;
    let isDragging = false, dragMoved = false, lastX = 0, lastY = 0;
    let projectedNodes = [];

    function escapeHtml(str) {{
      return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }}

    function initControls() {{
      const sels = [
        [document.getElementById("sel-x"), 0],
        [document.getElementById("sel-y"), 1],
        [document.getElementById("sel-z"), 2],
      ];
      sels.forEach(([sel, defIdx]) => {{
        DATA.dims.forEach((d, idx) => {{
          const opt = document.createElement("option");
          opt.value = String(idx);
          opt.textContent = `${{d.short}} [${{d.pct}}%]`;
          if (idx === defIdx) opt.selected = true;
          sel.appendChild(opt);
        }});
      }});
      document.getElementById("sel-x").addEventListener("change", (e) => {{ axisX = +e.target.value; updateVarReadout(); }});
      document.getElementById("sel-y").addEventListener("change", (e) => {{ axisY = +e.target.value; updateVarReadout(); }});
      document.getElementById("sel-z").addEventListener("change", (e) => {{ axisZ = +e.target.value; updateVarReadout(); }});

      document.getElementById("btn-iso").addEventListener("click", () => {{ yaw = -0.68; pitch = 0.36; }});
      document.getElementById("btn-xy").addEventListener("click", () => {{ yaw = 0.0; pitch = 1.55; }});
      document.getElementById("btn-xz").addEventListener("click", () => {{ yaw = 0.0; pitch = 0.0; }});
      document.getElementById("btn-yz").addEventListener("click", () => {{ yaw = -1.5708; pitch = 0.0; }});
      const btnSpin = document.getElementById("btn-spin");
      btnSpin.addEventListener("click", () => {{
        autoSpin = !autoSpin;
        btnSpin.classList.toggle("active", autoSpin);
      }});
      const btnPins = document.getElementById("btn-pins");
      btnPins.addEventListener("click", () => {{
        showPins = !showPins;
        btnPins.classList.toggle("active", showPins);
      }});

      const leg = document.getElementById("legend");
      Object.entries(DATA.clusters).forEach(([cname, color]) => {{
        const item = document.createElement("span");
        item.className = "legend-item";
        item.innerHTML = `<span class="dot" style="background:${{escapeHtml(color)}}"></span>${{escapeHtml(cname)}}`;
        leg.appendChild(item);
      }});

      updateVarReadout();
      renderInspector(DATA.nodes.find((n) => n.key === "Guardian") || DATA.nodes[0], false);
    }}

    function updateVarReadout() {{
      const used = new Set([axisX, axisY, axisZ]);
      let sum = 0;
      used.forEach((i) => {{ if (DATA.dims[i]) sum += DATA.dims[i].pct; }});
      document.getElementById("var-readout").textContent =
        `Active 3D axes capture ${{sum.toFixed(1)}}% of all 28-way pairwise taste distances.`;
    }}

    function projectPoint(x, y, z, cx, cy, scale) {{
      // Rotate around vertical axis (Z is vertical up in world space; X right; Y depth)
      const cosY = Math.cos(yaw), sinY = Math.sin(yaw);
      const rx = x * cosY - y * sinY;
      const ry = x * sinY + y * cosY;
      const rz = z;

      const cosP = Math.cos(pitch), sinP = Math.sin(pitch);
      const py = ry * cosP - rz * sinP;
      const pz = ry * sinP + rz * cosP;

      const camDist = 1.65;
      const persp = camDist / Math.max(0.35, camDist + py * 0.75);
      return {{
        sx: cx + rx * scale * persp,
        sy: cy - pz * scale * persp,
        depth: py,
        persp,
      }};
    }}

    function resize() {{
      const dpr = window.devicePixelRatio || 1;
      const rect = canvas.getBoundingClientRect();
      canvas.width = Math.round(rect.width * dpr);
      canvas.height = Math.round(rect.height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }}
    window.addEventListener("resize", resize);

    function renderInspector(node, isLocked) {{
      const box = document.getElementById("inspector");
      if (!node) return;
      const nbrHtml = node.neighbors.map((nb, idx) => {{
        const ex = nb.examples.length
          ? `<div class="nbr-songs">Shared: ${{nb.examples.map(escapeHtml).join(" · ")}}</div>`
          : "";
        return `
          <div class="nbr-item">
            <div class="nbr-head">
              <span>#${{idx + 1}} ${{escapeHtml(nb.key)}} <small style="color:#94a3b8;font-weight:400;">(${{escapeHtml(nb.cluster)}})</small></span>
              <span style="color:#38bdf8;">${{(nb.similarity * 100).toFixed(0)}}% sim</span>
            </div>
            <div class="nbr-meta">${{nb.shared_songs}} shared songs (${{nb.song_overlap_pct}}% song overlap · ${{nb.artist_overlap_pct}}% artist overlap)</div>
            ${{ex}}
          </div>
        `;
      }}).join("");

      box.innerHTML = `
        <span class="badge" style="background:${{escapeHtml(node.color)}}">${{escapeHtml(node.cluster)}}</span>
        ${{isLocked ? '<span style="float:right;font-size:11px;color:#38bdf8;">Locked (click empty space to unlock)</span>' : ""}}
        <h2 style="margin:2px 0 0;font-size:17px;">${{escapeHtml(node.full_name)}}</h2>
        <div class="stat-grid">
          <div class="stat-box"><span>List Size & Type</span><strong>${{node.song_count}} (${{escapeHtml(node.type)}})</strong></div>
          <div class="stat-box"><span>Default Weight</span><strong>${{node.weight}}</strong></div>
          <div class="stat-box"><span>1-List Unique Songs</span><strong>${{node.exclusivity_pct}}%</strong></div>
          <div class="stat-box"><span>Mean Peer Similarity</span><strong>${{(node.mean_peer_sim * 100).toFixed(1)}}%</strong></div>
        </div>
        <div style="margin-top:12px;font-size:12px;font-weight:600;color:#e2e8f0;">Top 5 Closest Peers (Full 28-D Space):</div>
        <div class="nbr-list">${{nbrHtml}}</div>
      `;
    }}

    function drawFrame() {{
      if (autoSpin && !isDragging) yaw += 0.0045;
      const rect = canvas.getBoundingClientRect();
      const w = rect.width, h = rect.height;
      ctx.clearRect(0, 0, w, h);

      const cx = w * 0.5, cy = h * 0.53;
      const scale = Math.min(w, h) * 0.78 * zoom;
      const floorZ = -0.38;

      // Floor grid & 3D axes
      ctx.strokeStyle = "rgba(148, 163, 184, 0.14)";
      ctx.lineWidth = 1;
      for (let g = -0.4; g <= 0.401; g += 0.2) {{
        const p1 = projectPoint(g, -0.4, floorZ, cx, cy, scale);
        const p2 = projectPoint(g, 0.4, floorZ, cx, cy, scale);
        ctx.beginPath(); ctx.moveTo(p1.sx, p1.sy); ctx.lineTo(p2.sx, p2.sy); ctx.stroke();

        const q1 = projectPoint(-0.4, g, floorZ, cx, cy, scale);
        const q2 = projectPoint(0.4, g, floorZ, cx, cy, scale);
        ctx.beginPath(); ctx.moveTo(q1.sx, q1.sy); ctx.lineTo(q2.sx, q2.sy); ctx.stroke();
      }}

      const axes = [
        [[-0.44, 0, 0], [0.44, 0, 0], DATA.dims[axisX]?.short || "X", "#94a3b8"],
        [[0, -0.44, 0], [0, 0.44, 0], DATA.dims[axisY]?.short || "Y", "#94a3b8"],
        [[0, 0, floorZ], [0, 0, 0.44], DATA.dims[axisZ]?.short || "Z", "#38bdf8"],
      ];
      axes.forEach(([a, b, lbl, col]) => {{
        const pa = projectPoint(a[0], a[1], a[2], cx, cy, scale);
        const pb = projectPoint(b[0], b[1], b[2], cx, cy, scale);
        ctx.strokeStyle = "rgba(148, 163, 184, 0.35)";
        ctx.lineWidth = 1.2;
        ctx.beginPath(); ctx.moveTo(pa.sx, pa.sy); ctx.lineTo(pb.sx, pb.sy); ctx.stroke();
        ctx.fillStyle = col;
        ctx.font = "600 11px -apple-system, sans-serif";
        ctx.fillText(lbl, pb.sx + 6, pb.sy + 4);
      }});

      const activeNode = lockedNode || hoveredNode;
      const activeNeighborMap = new Map();
      if (activeNode) {{
        activeNode.neighbors.forEach((nb, idx) => activeNeighborMap.set(nb.key, {{ ...nb, rank: idx + 1 }}));
      }}

      const items = DATA.nodes.map((node) => {{
        const x = node.dims[axisX] || 0;
        const y = node.dims[axisY] || 0;
        const z = node.dims[axisZ] || 0;
        const p = projectPoint(x, y, z, cx, cy, scale);
        const pf = projectPoint(x, y, floorZ, cx, cy, scale);
        const baseR = 5.5 + Math.sqrt(node.song_count) * 0.95;
        return {{ node, x, y, z, p, pf, r: baseR * p.persp }};
      }});

      // Drop-pins first
      if (showPins) {{
        items.forEach((it) => {{
          const dimmed = activeNode && it.node.key !== activeNode.key && !activeNeighborMap.has(it.node.key);
          ctx.strokeStyle = it.node.color;
          ctx.globalAlpha = dimmed ? 0.10 : 0.35;
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(it.pf.sx, it.pf.sy);
          ctx.lineTo(it.p.sx, it.p.sy);
          ctx.stroke();
          ctx.fillStyle = it.node.color;
          ctx.beginPath();
          ctx.arc(it.pf.sx, it.pf.sy, 2.2, 0, Math.PI * 2);
          ctx.fill();
        }});
        ctx.globalAlpha = 1.0;
      }}

      // Curved neighbor arcs for active hovered/locked node
      if (activeNode) {{
        const srcIt = items.find((it) => it.node.key === activeNode.key);
        if (srcIt) {{
          activeNode.neighbors.forEach((nb, idx) => {{
            const dstIt = items.find((it) => it.node.key === nb.key);
            if (!dstIt) return;
            const mx = (srcIt.p.sx + dstIt.p.sx) * 0.5;
            const my = (srcIt.p.sy + dstIt.p.sy) * 0.5 - 24 - idx * 4;
            ctx.strokeStyle = idx === 0 ? "#38bdf8" : "rgba(56, 189, 248, 0.62)";
            ctx.lineWidth = idx === 0 ? 2.6 : 1.6;
            ctx.beginPath();
            ctx.moveTo(srcIt.p.sx, srcIt.p.sy);
            ctx.quadraticCurveTo(mx, my, dstIt.p.sx, dstIt.p.sy);
            ctx.stroke();

            // Similarity pill at arc midpoint
            const lx = 0.25 * srcIt.p.sx + 0.5 * mx + 0.25 * dstIt.p.sx;
            const ly = 0.25 * srcIt.p.sy + 0.5 * my + 0.25 * dstIt.p.sy;
            ctx.fillStyle = "rgba(15, 23, 42, 0.88)";
            ctx.fillRect(lx - 18, ly - 8, 36, 15);
            ctx.fillStyle = "#38bdf8";
            ctx.font = "600 10px -apple-system, sans-serif";
            ctx.textAlign = "center";
            ctx.fillText(`${{(nb.similarity * 100).toFixed(0)}}%`, lx, ly + 3);
            ctx.textAlign = "left";
          }});
        }}
      }}

      // Sort back-to-front by camera depth
      items.sort((a, b) => b.p.depth - a.p.depth);
      projectedNodes = items;

      items.forEach((it) => {{
        const isSelf = activeNode && it.node.key === activeNode.key;
        const isNbr = activeNeighborMap.has(it.node.key);
        const dimmed = activeNode && !isSelf && !isNbr;

        ctx.globalAlpha = dimmed ? 0.22 : 0.94;
        ctx.fillStyle = it.node.color;
        ctx.beginPath();
        ctx.arc(it.p.sx, it.p.sy, isSelf ? it.r * 1.22 : it.r, 0, Math.PI * 2);
        ctx.fill();

        ctx.lineWidth = isSelf ? 2.6 : isNbr ? 2.0 : 1.1;
        ctx.strokeStyle = isSelf ? "#ffffff" : isNbr ? "#38bdf8" : "rgba(255,255,255,0.75)";
        ctx.stroke();

        ctx.globalAlpha = dimmed ? 0.28 : 1.0;
        ctx.font = `${{isSelf || isNbr ? "700" : "600"}} ${{isSelf ? 12.5 : 11}}px -apple-system, sans-serif`;
        ctx.fillStyle = isSelf ? "#ffffff" : "#e2e8f0";
        ctx.fillText(it.node.key, it.p.sx + it.r + 5, it.p.sy + 4);
      }});
      ctx.globalAlpha = 1.0;

      requestAnimationFrame(drawFrame);
    }}

    function hitTest(clientX, clientY) {{
      const rect = canvas.getBoundingClientRect();
      const mx = clientX - rect.left, my = clientY - rect.top;
      // Check front-to-back
      for (let i = projectedNodes.length - 1; i >= 0; i--) {{
        const it = projectedNodes[i];
        const dx = mx - it.p.sx, dy = my - it.p.sy;
        if (dx * dx + dy * dy <= (it.r + 5) * (it.r + 5)) return it.node;
      }}
      return null;
    }}

    canvas.addEventListener("pointerdown", (e) => {{
      isDragging = true;
      dragMoved = false;
      lastX = e.clientX;
      lastY = e.clientY;
      canvas.setPointerCapture(e.pointerId);
    }});

    canvas.addEventListener("pointermove", (e) => {{
      if (isDragging) {{
        const dx = e.clientX - lastX, dy = e.clientY - lastY;
        if (Math.abs(dx) + Math.abs(dy) > 3) dragMoved = true;
        yaw += dx * 0.0075;
        pitch = Math.max(-1.55, Math.min(1.55, pitch + dy * 0.0075));
        lastX = e.clientX;
        lastY = e.clientY;
        return;
      }}
      const hit = hitTest(e.clientX, e.clientY);
      if (hit !== hoveredNode) {{
        hoveredNode = hit;
        canvas.style.cursor = hit ? "pointer" : "grab";
        if (!lockedNode && hit) renderInspector(hit, false);
      }}
    }});

    canvas.addEventListener("pointerup", (e) => {{
      isDragging = false;
      if (!dragMoved) {{
        const hit = hitTest(e.clientX, e.clientY);
        lockedNode = (hit && lockedNode === hit) ? null : hit;
        if (lockedNode) renderInspector(lockedNode, true);
        else if (hoveredNode) renderInspector(hoveredNode, false);
      }}
    }});

    canvas.addEventListener("wheel", (e) => {{
      e.preventDefault();
      zoom = Math.max(0.55, Math.min(2.4, zoom * (e.deltaY < 0 ? 1.08 : 0.92)));
    }}, {{ passive: false }});

    resize();
    initControls();
    requestAnimationFrame(drawFrame);
  </script>
</body>
</html>
"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding="utf-8")
    return output_path

