"""SVG chart generators for Stage 5 publication overlap, voting power, and curve sensitivity."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib-consensus-songs")

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from adjustText import adjust_text
from matplotlib.patches import Patch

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
    """Render hierarchically ordered publication similarity heatmap with editorial cluster color badges."""
    _apply_clean_rc()
    order = list(matrices.dendrogram_order)
    sim = matrices.blended_taste_similarity.loc[order, order].to_numpy(dtype=np.float64)
    n = len(order)

    fig = plt.figure(figsize=(11.8, 11.4))
    gs = fig.add_gridspec(
        nrows=2,
        ncols=2,
        width_ratios=[9.4, 0.35],
        height_ratios=[1.15, 9.2],
        wspace=0.05,
        hspace=0.08,
    )

    # Main heatmap (rows/columns ordered by hierarchical clustering; no left dendrogram overlapping y-labels)
    ax_heat = fig.add_subplot(gs[1, 0])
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

    # Annotate cells with similarity >= 0.20 (as integer %)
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
    ax_cbar = fig.add_subplot(gs[1, 1])
    cbar = fig.colorbar(im, cax=ax_cbar)
    cbar.set_label("Taste Similarity (0–1, Song + Artist Overlap)", fontsize=9)

    # Top title, subtitle, and dedicated legend row (zero text overlap)
    ax_top = fig.add_subplot(gs[0, :])
    ax_top.set_axis_off()
    ax_top.text(
        0.0,
        0.82,
        f"{payload.year} Publication Taste Similarity Matrix ({len(payload.config.sources)} Lists)",
        fontsize=14,
        fontweight="bold",
        color="#0f172a",
    )
    ax_top.text(
        0.0,
        0.48,
        "Ordered automatically by empirical song + artist overlap (not pre-grouped). Label colors show editorial groups; cell numbers = similarity × 100.",
        fontsize=9.3,
        color="#475569",
    )
    legend_handles = [
        Patch(facecolor=color, label=cname)
        for cname, color in CLUSTER_COLORS.items()
        if cname in payload.config.clusters
    ]
    ax_top.legend(
        handles=legend_handles,
        bbox_to_anchor=(0.0, 0.0),
        loc="lower left",
        ncol=len(legend_handles),
        frameon=False,
        fontsize=9.2,
        borderaxespad=0.0,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return output_path


def plot_publication_taste_map_2d(
    coords_df: pd.DataFrame,
    var_explained: tuple[float, float],
    output_path: Path,
    *,
    year: int = 2026,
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
        f"{year} Publication Taste Map (2D MDS Projection of Song & Artist Overlap)\n",
        pad=16,
        fontsize=13.5,
        color="#0f172a",
    )
    ax.text(
        0.5,
        1.015,
        f"Captures {total_2d_pct:.1f}% of {len(coords_df)}-way taste distances; separate niche spokes (e.g. Country, Club, Rap) split in higher dims — gray lines link each list's closest neighbor.",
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
    *,
    year: int = 2026,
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

    # Right panel: Top-50 voting power share at Consensus (C=25) vs Conviction (C=75)
    bar_colors = [CLUSTER_COLORS.get(str(c), FALLBACK_COLOR) for c in df["cluster"]]
    ax_right.barh(
        y + 0.16,
        df["top50_point_share_t30_pct"],
        height=0.34,
        color=bar_colors,
        alpha=0.92,
        label="Consensus Top-50 Point Share (C = 25)",
    )
    ax_right.barh(
        y - 0.18,
        df["top50_point_share_t75_pct"],
        height=0.30,
        color="#94a3b8",
        alpha=0.75,
        label="Conviction Top-50 Point Share (C = 75)",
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
        f"{year} Source Audit: List Length, Song Exclusivity, & Actual Top-50 Voting Power",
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
        (25.0, "Default Consensus (C = 25)", "#1d4ed8"),
        (75.0, "Conviction Snap Mark (C = 75)", "#c2410c"),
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

    ax_top.set_ylabel("Split-Half Critic Agreement (%)", fontsize=9.8)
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
        "Ranking Curve Position C (0 = Left Overdrive  ·  25 = Consensus  ·  50 = Mid  ·  75 = Conviction  ·  100 = Right Overdrive)",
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
    *,
    year: int = 2026,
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
    ax_scatter.set_xlabel("Consensus Rank (C = 25; top-right is #1)", fontsize=9.6)
    ax_scatter.set_ylabel("Conviction Rank (C = 75; top-right is #1)", fontsize=9.6)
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
        label="Consensus Rank (C = 25)",
    )
    ax_dumb.scatter(
        movers["rank_conviction"],
        ym,
        color="#ea580c",
        s=55,
        marker="D",
        zorder=4,
        label="Conviction Rank (C = 75)",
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
        f"How Dragging the Ranking Curve Slider Reshapes the {year} Leaderboard",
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
            coords_df, var_explained, output_dir / "02_publication_taste_map_2d.svg", year=payload.year
        ),
        "voting_power": plot_source_voting_power_and_exclusivity(
            scorecard_df,
            cluster_summary_df,
            output_dir / "03_source_voting_power_and_exclusivity.svg",
            year=payload.year,
        ),
        "split_half": plot_curve_split_half_sensitivity(
            split_half_df, output_dir / "04_curve_split_half_sensitivity.svg"
        ),
        "consensus_vs_conviction": plot_consensus_vs_conviction_movers(
            comparison_df, output_dir / "05_consensus_vs_conviction_movers.svg", year=payload.year
        ),
    }


def plot_publication_taste_3d_views(
    coords_df: pd.DataFrame,
    var_explained_nd: tuple[float, ...],
    output_path: Path,
    *,
    year: int = 2026,
) -> Path:
    """Render single-panel 3D drop-pin taste-space SVG with non-overlapping 2D-projected labels."""
    from mpl_toolkits.mplot3d import proj3d

    _apply_clean_rc()
    v1 = var_explained_nd[0] * 100.0 if len(var_explained_nd) > 0 else 0.0
    v2 = var_explained_nd[1] * 100.0 if len(var_explained_nd) > 1 else 0.0
    v3 = var_explained_nd[2] * 100.0 if len(var_explained_nd) > 2 else 0.0
    tot_3d = v1 + v2 + v3

    fig = plt.figure(figsize=(12.2, 9.8))
    ax3d = fig.add_subplot(111, projection="3d")
    fig.subplots_adjust(left=0.04, right=0.90, bottom=0.06, top=0.91)

    x_vals = coords_df["taste_x"].to_numpy(dtype=np.float64)
    y_vals = coords_df["taste_y"].to_numpy(dtype=np.float64)
    z_vals = (
        coords_df["taste_z"].to_numpy(dtype=np.float64)
        if "taste_z" in coords_df
        else np.zeros(len(coords_df), dtype=np.float64)
    )
    z_floor = (float(np.min(z_vals)) - 0.08) if len(z_vals) > 0 else -0.35
    z_ceil = max(0.40, float(np.max(z_vals)) + 0.08) if len(z_vals) > 0 else 0.40

    # Drop-pin stems + floor shadow dots
    for row in coords_df.to_dict(orient="records"):
        x = float(row["taste_x"])
        y = float(row["taste_y"])
        z = float(row.get("taste_z", 0.0))
        c = CLUSTER_COLORS.get(str(row["cluster"]), FALLBACK_COLOR)
        ax3d.plot([x, x], [y, y], [z_floor, z], color=c, alpha=0.38, linewidth=1.15)
        ax3d.scatter([x], [y], [z_floor], s=16, c=c, alpha=0.28, edgecolors="none")

    for cname, grp in coords_df.groupby("cluster", sort=False):
        color = CLUSTER_COLORS.get(str(cname), FALLBACK_COLOR)
        sizes = 52.0 + grp["song_count"].to_numpy(dtype=np.float64) * 2.1
        gz = grp["taste_z"] if "taste_z" in grp else np.zeros(len(grp))
        ax3d.scatter(
            grp["taste_x"],
            grp["taste_y"],
            gz,
            s=sizes,
            c=color,
            alpha=0.90,
            edgecolors="#ffffff",
            linewidths=1.2,
            depthshade=True,
            label=str(cname),
        )

    x_pad = 0.06
    y_pad = 0.06
    if len(x_vals) > 0:
        ax3d.set_xlim(float(np.min(x_vals)) - x_pad, float(np.max(x_vals)) + x_pad)
        ax3d.set_ylim(float(np.min(y_vals)) - y_pad, float(np.max(y_vals)) + y_pad)
    ax3d.set_zlim(z_floor, z_ceil)
    ax3d.set_box_aspect((1.15, 1.05, 0.88))
    ax3d.view_init(elev=22, azim=-55)

    ax3d.set_xlabel(
        f"Dim 1 ({v1:.1f}%): Indie & Alt  <--->  Pop, Rap & Mainstream",
        fontsize=9.4,
        labelpad=10,
        color="#334155",
    )
    ax3d.set_ylabel(
        f"Dim 2 ({v2:.1f}%): Shared Core  <--->  Niche Lists",
        fontsize=9.4,
        labelpad=10,
        color="#334155",
    )
    ax3d.set_zlabel(
        f"Dim 3 ({v3:.1f}%): Avant-Pop & Hyperpop  <--->  Roots, Country & Band Rock",
        fontsize=9.4,
        labelpad=10,
        color="#334155",
    )
    ax3d.xaxis.pane.set_facecolor((0.97, 0.98, 0.99, 1.0))
    ax3d.yaxis.pane.set_facecolor((0.97, 0.98, 0.99, 1.0))
    ax3d.zaxis.pane.set_facecolor((0.94, 0.96, 0.98, 1.0))
    ax3d.tick_params(axis="both", which="major", labelsize=8.0, pad=3)

    # Project 3D bubble coordinates onto a matching transparent 2D overlay so adjustText can
    # cleanly separate all 28 publication labels with zero text collisions!
    fig.canvas.draw()
    proj_mat = ax3d.get_proj()
    x2d_raw, y2d_raw, _ = proj3d.proj_transform(x_vals, y_vals, z_vals, proj_mat)

    ax_overlay = fig.add_axes(ax3d.get_position(), frameon=False)
    ax_overlay.set_xlim(0.0, 1.0)
    ax_overlay.set_ylim(0.0, 1.0)
    ax_overlay.set_xticks([])
    ax_overlay.set_yticks([])

    if len(x_vals) > 0:
        disp_pts = ax3d.transData.transform(np.column_stack([x2d_raw, y2d_raw]))
        ov_pts = ax_overlay.transData.inverted().transform(disp_pts)
        x2d = ov_pts[:, 0]
        y2d = ov_pts[:, 1]
    else:
        x2d = np.array([], dtype=np.float64)
        y2d = np.array([], dtype=np.float64)

    # Invisible anchor points for adjustText repulsion
    ax_overlay.scatter(x2d, y2d, s=60, alpha=0.0)
    texts = []
    for idx, row in enumerate(coords_df.to_dict(orient="records")):
        color = CLUSTER_COLORS.get(str(row["cluster"]), "#0f172a")
        t = ax_overlay.text(
            float(x2d[idx]),
            float(y2d[idx]),
            str(row["source_key"]),
            fontsize=8.6,
            fontweight="bold",
            color=color,
            bbox={"boxstyle": "round,pad=0.14", "facecolor": "#ffffff", "edgecolor": "none", "alpha": 0.72},
        )
        texts.append(t)

    if len(texts) > 1:
        adjust_text(
            texts,
            x=x2d,
            y=y2d,
            ax=ax_overlay,
            arrowprops={"arrowstyle": "-", "color": "#94a3b8", "lw": 0.65, "alpha": 0.8},
            expand=(1.18, 1.30),
        )

    ax3d.legend(
        title="Editorial Group (bubble size = list length; stems drop to floor grid)",
        loc="upper left",
        bbox_to_anchor=(0.01, 0.98),
        frameon=True,
        facecolor="#ffffff",
        edgecolor="#cbd5e1",
        fontsize=8.8,
        title_fontsize=8.8,
    )

    fig.suptitle(
        f"{year} 3D Publication Taste Space (Top 3 MDS Dimensions Capture {tot_3d:.1f}% of {len(coords_df)}-Way Overlap)",
        fontsize=13.6,
        fontweight="bold",
        y=0.965,
        color="#0f172a",
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fmt = output_path.suffix.lstrip(".").lower() or "svg"
    fig.savefig(output_path, format=fmt, dpi=160, bbox_inches="tight", pad_inches=0.32)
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
            "label": "Dim 3: Avant-Pop & Hyperpop <-> Roots, Country & Band Rock",
            "short": "Dim 3 (Avant-Pop <-> Roots/Country)",
        },
        {
            "key": "dim4",
            "index": 3,
            "pct": round(var_explained_nd[3] * 100.0, 1) if len(var_explained_nd) > 3 else 0.0,
            "label": "Dim 4: Rap & Hip-Hop Spoke <-> Country & Pure Pop",
            "short": "Dim 4 (Rap <-> Country/Pop)",
        },
        {
            "key": "dim5",
            "index": 4,
            "pct": round(var_explained_nd[4] * 100.0, 1) if len(var_explained_nd) > 4 else 0.0,
            "label": "Dim 5: Higher-Order Specialist Residual",
            "short": "Dim 5 (Residual Spoke)",
        },
    ][:n_dims]

    # Map song IDs to compact integer indices so client-side pairwise contrast stays <110 KB
    song_id_to_idx: dict[str, int] = {s.id: idx for idx, s in enumerate(payload.songs)}
    song_labels: list[str] = [f"{s.artist} — {s.name}" for s in payload.songs]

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

        # Ordered song indices (sorted by effective rank) for instant pairwise contrast in JS
        sorted_my = sorted(my_songs.items(), key=lambda kv: (kv[1][1], kv[1][0]))
        ordered_song_idxs = [song_id_to_idx[sid] for sid, _ in sorted_my if sid in song_id_to_idx]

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
                "songs": ordered_song_idxs,
            }
        )

    # Compact upper-triangle pairwise metrics ("A|B" -> [sim, shared_songs, song_ov_pct, artist_ov_pct])
    pair_lookup: dict[str, list[float | int]] = {}
    skeys = [str(n["key"]) for n in nodes_data]
    for i in range(len(skeys)):
        a = skeys[i]
        for j in range(i + 1, len(skeys)):
            b = skeys[j]
            pair_key = f"{a}|{b}" if a < b else f"{b}|{a}"
            pair_lookup[pair_key] = [
                round(float(sim_df.loc[a, b]), 3),
                int(shared_df.loc[a, b]),
                round(float(song_ov_df.loc[a, b]) * 100.0),
                round(float(artist_ov_df.loc[a, b]) * 100.0),
            ]

    embedded_json = json.dumps(
        {
            "year": payload.year,
            "dims": dim_meta,
            "clusters": CLUSTER_COLORS,
            "song_labels": song_labels,
            "nodes": nodes_data,
            "pairs": pair_lookup,
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")

    n_sources = len(payload.config.sources)
    canonical_url = f"https://www.thestereorecord.com/analysis/{payload.year}/taste-space-3d.html"
    social_title = f"The Stereo Record · {payload.year} Publication Taste Space (Interactive 3D MDS)"
    meta_desc = (
        f"Interactive 3D publication taste and pairwise contrast explorer across "
        f"{n_sources} Best Songs of {payload.year} critic lists on The Stereo Record."
    )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <link rel="canonical" href="{canonical_url}">
  <title>{payload.year} Publication Taste Space (Interactive 3D MDS)</title>
  <meta name="description" content="{meta_desc}">
  <meta name="theme-color" content="#0f172a">
  <meta name="color-scheme" content="dark">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="The Stereo Record">
  <meta property="og:url" content="{canonical_url}">
  <meta property="og:title" content="{social_title}">
  <meta property="og:description" content="{meta_desc}">
  <meta property="og:image" content="https://www.thestereorecord.com/og-image.png">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{social_title}">
  <meta name="twitter:description" content="{meta_desc}">
  <meta name="twitter:image" content="https://www.thestereorecord.com/og-image.png">
  <link rel="icon" type="image/svg+xml" href="/favicon.svg">
  <link rel="icon" type="image/png" href="/favicon-96x96.png" sizes="96x96">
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
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;font-size:12px;">
        <a href="https://www.thestereorecord.com/{payload.year}/" style="color:#38bdf8;text-decoration:none;font-weight:600;">← {payload.year} Song Rankings</a>
        <span style="color:#64748b;">The Stereo Record</span>
      </div>
      <h1>{payload.year} Publication Taste &amp; Contrast Space (3D+)</h1>
      <p class="sub" id="var-readout"></p>
      <p class="sub" style="margin-top:4px;">Drag to rotate · Scroll to zoom · Click a bubble to lock it, then <strong>Shift+Click</strong> a second bubble (or use <em>Contrast with</em> below) to compare any two lists head-to-head.</p>
      <div style="margin-top:8px;display:flex;gap:6px;align-items:center;">
        <label for="sel-contrast" style="font-size:11.5px;color:#94a3b8;white-space:nowrap;">Contrast with:</label>
        <select id="sel-contrast" style="flex:1;min-width:0;">
          <option value="">None (show Top 5 closest peers)</option>
        </select>
      </div>
    </div>
    <div id="inspector" class="card"></div>
  </aside>

  <script>
    const DATA = {embedded_json};
    const canvas = document.getElementById("canvas");
    const ctx = canvas.getContext("2d");
    const reducedMotionQuery =
      window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)");

    let axisX = 0, axisY = 1, axisZ = 2;
    let yaw = -0.68, pitch = 0.36, zoom = 1.0;
    let showPins = true, autoSpin = false;
    let hoveredNode = null, lockedNode = null, contrastNode = null;
    let isDragging = false, dragMoved = false, lastX = 0, lastY = 0;
    let projectedNodes = [];
    let rafPending = false;

    function scheduleDraw() {{
      if (!rafPending) {{
        rafPending = true;
        requestAnimationFrame(drawFrame);
      }}
    }}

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
      document.getElementById("sel-x").addEventListener("change", (e) => {{ axisX = +e.target.value; updateVarReadout(); scheduleDraw(); }});
      document.getElementById("sel-y").addEventListener("change", (e) => {{ axisY = +e.target.value; updateVarReadout(); scheduleDraw(); }});
      document.getElementById("sel-z").addEventListener("change", (e) => {{ axisZ = +e.target.value; updateVarReadout(); scheduleDraw(); }});

      document.getElementById("btn-iso").addEventListener("click", () => {{ yaw = -0.68; pitch = 0.36; scheduleDraw(); }});
      document.getElementById("btn-xy").addEventListener("click", () => {{ yaw = 0.0; pitch = 1.55; scheduleDraw(); }});
      document.getElementById("btn-xz").addEventListener("click", () => {{ yaw = 0.0; pitch = 0.0; scheduleDraw(); }});
      document.getElementById("btn-yz").addEventListener("click", () => {{ yaw = -1.5708; pitch = 0.0; scheduleDraw(); }});
      const btnSpin = document.getElementById("btn-spin");
      if (reducedMotionQuery) {{
        if (reducedMotionQuery.matches) {{
          autoSpin = false;
          btnSpin.classList.remove("active");
        }}
        const onMotionPrefChange = (e) => {{
          if (e.matches && autoSpin) {{
            autoSpin = false;
            btnSpin.classList.remove("active");
          }}
        }};
        if (typeof reducedMotionQuery.addEventListener === "function") {{
          reducedMotionQuery.addEventListener("change", onMotionPrefChange);
        }}
      }}
      btnSpin.addEventListener("click", () => {{
        autoSpin = !autoSpin;
        btnSpin.classList.toggle("active", autoSpin);
        if (autoSpin) scheduleDraw();
      }});
      const btnPins = document.getElementById("btn-pins");
      btnPins.addEventListener("click", () => {{
        showPins = !showPins;
        btnPins.classList.toggle("active", showPins);
        scheduleDraw();
      }});

      const leg = document.getElementById("legend");
      Object.entries(DATA.clusters).forEach(([cname, color]) => {{
        const item = document.createElement("span");
        item.className = "legend-item";
        item.innerHTML = `<span class="dot" style="background:${{escapeHtml(color)}}"></span>${{escapeHtml(cname)}}`;
        leg.appendChild(item);
      }});

      const selContrast = document.getElementById("sel-contrast");
      [...DATA.nodes].sort((a, b) => a.key.localeCompare(b.key)).forEach((n) => {{
        const opt = document.createElement("option");
        opt.value = n.key;
        opt.textContent = `${{n.key}} (${{n.cluster}})`;
        selContrast.appendChild(opt);
      }});
      selContrast.addEventListener("change", (e) => {{
        const val = e.target.value;
        contrastNode = val ? (DATA.nodes.find((n) => n.key === val) || null) : null;
        if (contrastNode && !lockedNode) {{
          lockedNode = hoveredNode || DATA.nodes.find((n) => n.key === "Guardian") || DATA.nodes[0];
        }}
        if (contrastNode && lockedNode && contrastNode.key === lockedNode.key) {{
          contrastNode = null;
          selContrast.value = "";
        }}
        renderInspector(lockedNode || hoveredNode || DATA.nodes[0], Boolean(lockedNode));
        scheduleDraw();
      }});

      updateVarReadout();
      renderInspector(DATA.nodes.find((n) => n.key === "Guardian") || DATA.nodes[0], false);
    }}

    function updateVarReadout() {{
      const used = new Set([axisX, axisY, axisZ]);
      let sum = 0;
      used.forEach((i) => {{ if (DATA.dims[i]) sum += DATA.dims[i].pct; }});
      document.getElementById("var-readout").textContent =
        `Active 3D axes capture ${{sum.toFixed(1)}}% of all ${{DATA.nodes.length}}-way pairwise taste distances.`;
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
    window.addEventListener("resize", () => {{ resize(); scheduleDraw(); }});
    document.addEventListener("visibilitychange", () => {{
      if (!document.hidden && autoSpin) scheduleDraw();
    }});

    function getPairStats(nodeA, nodeB) {{
      if (!DATA.pairs || !nodeA || !nodeB || nodeA.key === nodeB.key) return null;
      const pk = nodeA.key < nodeB.key ? `${{nodeA.key}}|${{nodeB.key}}` : `${{nodeB.key}}|${{nodeA.key}}`;
      const arr = DATA.pairs[pk];
      if (!arr) return null;
      const setA = new Set(nodeA.songs || []);
      const setB = new Set(nodeB.songs || []);
      const rankB = new Map((nodeB.songs || []).map((sid, i) => [sid, i]));
      const common = (nodeA.songs || [])
        .filter((sid) => setB.has(sid))
        .sort((x, y) => ((nodeA.songs.indexOf(x) + (rankB.get(x) || 0)) - (nodeA.songs.indexOf(y) + (rankB.get(y) || 0))))
        .slice(0, 6)
        .map((sid) => DATA.song_labels[sid]);
      const onlyA = (nodeA.songs || []).filter((sid) => !setB.has(sid)).slice(0, 4).map((sid) => DATA.song_labels[sid]);
      const onlyB = (nodeB.songs || []).filter((sid) => !setA.has(sid)).slice(0, 4).map((sid) => DATA.song_labels[sid]);
      return {{
        sim: arr[0],
        shared_songs: arr[1],
        song_ov: arr[2],
        artist_ov: arr[3],
        examples: common,
        onlyA,
        onlyB,
      }};
    }}

    function renderInspector(node, isLocked) {{
      const box = document.getElementById("inspector");
      if (!node) return;

      if (contrastNode && contrastNode.key !== node.key) {{
        const pr = getPairStats(node, contrastNode);
        const sharedHtml = pr && pr.examples && pr.examples.length
          ? `<div class="nbr-songs"><strong>Shared Songs:</strong> ${{pr.examples.map(escapeHtml).join(" · ")}}</div>`
          : `<div class="nbr-songs"><em>Zero shared songs between these two lists.</em></div>`;
        const onlyA = (pr && pr.onlyA) || [];
        const onlyB = (pr && pr.onlyB) || [];
        box.innerHTML = `
          <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
            <span class="badge" style="background:${{escapeHtml(node.color)}}">${{escapeHtml(node.key)}}</span>
            <span style="font-size:11px;color:#fbbf24;font-weight:700;">VS</span>
            <span class="badge" style="background:${{escapeHtml(contrastNode.color)}}">${{escapeHtml(contrastNode.key)}}</span>
          </div>
          <h2 style="margin:2px 0 0;font-size:15.5px;">${{escapeHtml(node.full_name)}} vs. ${{escapeHtml(contrastNode.full_name)}}</h2>
          <div class="stat-grid">
            <div class="stat-box"><span>Taste Similarity</span><strong style="color:#fbbf24;">${{pr ? (pr.sim * 100).toFixed(1) : "0.0"}}%</strong></div>
            <div class="stat-box"><span>Shared Songs</span><strong>${{pr ? pr.shared_songs : 0}} (${{pr ? pr.song_ov : 0}}%)</strong></div>
            <div class="stat-box"><span>Artist Overlap</span><strong>${{pr ? pr.artist_ov : 0}}%</strong></div>
            <div class="stat-box"><span>List Lengths</span><strong>${{node.song_count}} vs. ${{contrastNode.song_count}}</strong></div>
          </div>
          <div style="margin-top:10px;">${{sharedHtml}}</div>
          <div class="nbr-item" style="margin-top:10px;">
            <div class="nbr-head"><span>Top ${{escapeHtml(node.key)}} picks omitted by ${{escapeHtml(contrastNode.key)}}</span></div>
            <div class="nbr-songs">${{onlyA.length ? onlyA.map(escapeHtml).join(" · ") : "None"}}</div>
          </div>
          <div class="nbr-item" style="margin-top:8px;">
            <div class="nbr-head"><span>Top ${{escapeHtml(contrastNode.key)}} picks omitted by ${{escapeHtml(node.key)}}</span></div>
            <div class="nbr-songs">${{onlyB.length ? onlyB.map(escapeHtml).join(" · ") : "None"}}</div>
          </div>
        `;
        return;
      }}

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
        <div style="margin-top:12px;font-size:12px;font-weight:600;color:#e2e8f0;">Top 5 Closest Peers (Full ${{DATA.nodes.length}}-D Space):</div>
        <div class="nbr-list">${{nbrHtml}}</div>
      `;
    }}

    function drawFrame() {{
      rafPending = false;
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
      const isPairMode = Boolean(activeNode && contrastNode && activeNode.key !== contrastNode.key);
      const activeNeighborMap = new Map();
      if (activeNode && !isPairMode) {{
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
          const isContrastTarget = isPairMode && it.node.key === contrastNode.key;
          const dimmed = activeNode && it.node.key !== activeNode.key && !isContrastTarget && !activeNeighborMap.has(it.node.key);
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

      // Pairwise contrast arc OR top-5 neighbor arcs
      if (isPairMode) {{
        const srcIt = items.find((it) => it.node.key === activeNode.key);
        const dstIt = items.find((it) => it.node.key === contrastNode.key);
        if (srcIt && dstIt) {{
          const pr = getPairStats(activeNode, contrastNode);
          const mx = (srcIt.p.sx + dstIt.p.sx) * 0.5;
          const my = (srcIt.p.sy + dstIt.p.sy) * 0.5 - 32;
          ctx.strokeStyle = "#fbbf24";
          ctx.lineWidth = 2.8;
          ctx.setLineDash([6, 4]);
          ctx.beginPath();
          ctx.moveTo(srcIt.p.sx, srcIt.p.sy);
          ctx.quadraticCurveTo(mx, my, dstIt.p.sx, dstIt.p.sy);
          ctx.stroke();
          ctx.setLineDash([]);

          const lx = 0.25 * srcIt.p.sx + 0.5 * mx + 0.25 * dstIt.p.sx;
          const ly = 0.25 * srcIt.p.sy + 0.5 * my + 0.25 * dstIt.p.sy;
          const pillTxt = pr ? `${{(pr.sim * 100).toFixed(0)}}% sim · ${{pr.shared_songs}} shared` : "0% sim";
          ctx.font = "700 11px -apple-system, sans-serif";
          const tw = ctx.measureText(pillTxt).width + 14;
          ctx.fillStyle = "rgba(15, 23, 42, 0.92)";
          ctx.fillRect(lx - tw * 0.5, ly - 10, tw, 19);
          ctx.strokeStyle = "#fbbf24";
          ctx.lineWidth = 1;
          ctx.strokeRect(lx - tw * 0.5, ly - 10, tw, 19);
          ctx.fillStyle = "#fbbf24";
          ctx.textAlign = "center";
          ctx.fillText(pillTxt, lx, ly + 3);
          ctx.textAlign = "left";
        }}
      }} else if (activeNode) {{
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
        const isContrastTarget = isPairMode && it.node.key === contrastNode.key;
        const isNbr = activeNeighborMap.has(it.node.key);
        const dimmed = activeNode && !isSelf && !isContrastTarget && !isNbr;

        ctx.globalAlpha = dimmed ? 0.22 : 0.94;
        ctx.fillStyle = it.node.color;
        ctx.beginPath();
        ctx.arc(it.p.sx, it.p.sy, (isSelf || isContrastTarget) ? it.r * 1.22 : it.r, 0, Math.PI * 2);
        ctx.fill();

        ctx.lineWidth = (isSelf || isContrastTarget) ? 2.6 : isNbr ? 2.0 : 1.1;
        ctx.strokeStyle = isContrastTarget ? "#fbbf24" : isSelf ? "#ffffff" : isNbr ? "#38bdf8" : "rgba(255,255,255,0.75)";
        ctx.stroke();

        ctx.globalAlpha = dimmed ? 0.28 : 1.0;
        ctx.font = `${{(isSelf || isContrastTarget || isNbr) ? "700" : "600"}} ${{(isSelf || isContrastTarget) ? 12.5 : 11}}px -apple-system, sans-serif`;
        ctx.fillStyle = isContrastTarget ? "#fbbf24" : isSelf ? "#ffffff" : "#e2e8f0";
        ctx.fillText(it.node.key, it.p.sx + it.r + 5, it.p.sy + 4);
      }});
      ctx.globalAlpha = 1.0;

      if (autoSpin && !document.hidden) scheduleDraw();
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
        scheduleDraw();
        return;
      }}
      const hit = hitTest(e.clientX, e.clientY);
      if (hit !== hoveredNode) {{
        hoveredNode = hit;
        canvas.style.cursor = hit ? "pointer" : "grab";
        if (!lockedNode && hit) renderInspector(hit, false);
        scheduleDraw();
      }}
    }});

    canvas.addEventListener("pointerup", (e) => {{
      isDragging = false;
      if (!dragMoved) {{
        const hit = hitTest(e.clientX, e.clientY);
        const selContrast = document.getElementById("sel-contrast");
        if (e.shiftKey && hit) {{
          if (!lockedNode) {{
            lockedNode = hoveredNode || DATA.nodes.find((n) => n.key !== hit.key) || DATA.nodes[0];
          }}
          if (lockedNode && hit.key !== lockedNode.key) {{
            contrastNode = hit;
            selContrast.value = hit.key;
            renderInspector(lockedNode, true);
            scheduleDraw();
            return;
          }}
        }}
        if (!hit) {{
          lockedNode = null;
          contrastNode = null;
          selContrast.value = "";
        }} else if (lockedNode === hit) {{
          lockedNode = null;
        }} else {{
          lockedNode = hit;
          if (contrastNode && contrastNode.key === hit.key) {{
            contrastNode = null;
            selContrast.value = "";
          }}
        }}
        if (lockedNode) renderInspector(lockedNode, true);
        else if (hoveredNode) renderInspector(hoveredNode, false);
      }}
      scheduleDraw();
    }});

    canvas.addEventListener("pointercancel", () => {{
      isDragging = false;
      if (autoSpin) scheduleDraw();
    }});

    canvas.addEventListener("wheel", (e) => {{
      e.preventDefault();
      zoom = Math.max(0.55, Math.min(2.4, zoom * (e.deltaY < 0 ? 1.08 : 0.92)));
      scheduleDraw();
    }}, {{ passive: false }});

    resize();
    initControls();
    scheduleDraw();
  </script>
</body>
</html>
"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding="utf-8")
    return output_path

