"""SVG chart generators for Stage 5 publication overlap, voting power, and curve sensitivity."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Mapping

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
