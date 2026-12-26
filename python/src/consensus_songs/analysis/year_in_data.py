"""2026 'Year in Data' SVG chart suite and companion Markdown table generators."""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib-consensus-songs")

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from adjustText import adjust_text
from matplotlib.patches import Patch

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
    CLUSTER_COLORS,
    FALLBACK_COLOR,
    _apply_clean_rc,
    generate_all_stage5_plots,
    plot_publication_taste_3d_views,
    write_interactive_taste_space_3d_html,
)
from consensus_songs.analysis.sensitivity import (
    compare_consensus_vs_conviction,
    evaluate_curve_split_half,
)
from consensus_songs.ranking import (
    artist_group_key,
    curve_weight,
    rank_songs,
    split_song_genres,
)
from consensus_songs.schema import (
    CrossYearCitation,
    CrossYearJson,
    CrossYearSongSplit,
    DataJson,
    Song,
)

matplotlib.use("Agg")


def _primary_artist_display(songs_for_artist: list[Song]) -> str:
    """Choose clean solo artist name when an artist_id groups solo + collaboration tracks."""
    names = [s.artist for s in songs_for_artist]
    solo = [
        n
        for n in names
        if not re.search(r"\s+(?:&|feat\.|featuring|with|\+|and|,)\s+", n, re.IGNORECASE)
    ]
    pool = solo if solo else names
    return Counter(pool).most_common(1)[0][0]


def _truncate(text: str, max_len: int = 28) -> str:
    return text if len(text) <= max_len else text[: max_len - 1] + "…"


def _escape_md_pipe(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ").strip()


def load_or_build_song_metadata_df(
    payload: DataJson,
    *,
    year_dir: Path,
    summary_csv_path: Path,
) -> pd.DataFrame:
    """Load song release_date & duration_sec from local caches (saving tracked CSV) or fallback CSV."""
    sp_cache_path = year_dir / "caches/spotify_cache.json"
    ap_cache_path = year_dir / "caches/apple_music_cache.json"
    m03_path = year_dir / "checkpoints/03_media.csv"

    if not sp_cache_path.exists() and summary_csv_path.exists():
        df = pd.read_csv(summary_csv_path, keep_default_na=False, encoding="utf-8-sig")
        if "duration_sec" in df.columns:
            df["duration_sec"] = pd.to_numeric(df["duration_sec"], errors="coerce")
        return df

    sp_by_id: dict[str, dict[str, Any]] = {}
    sp_by_isrc: dict[str, dict[str, Any]] = {}
    if sp_cache_path.exists():
        sp_cache = json.loads(sp_cache_path.read_text(encoding="utf-8"))
        for val in sp_cache.values():
            items: list[Any] = []
            if isinstance(val, dict):
                if "tracks" in val and isinstance(val["tracks"], dict):
                    items = val["tracks"].get("items") or []
                elif "id" in val and "duration_ms" in val:
                    items = [val]
                elif "items" in val and isinstance(val["items"], list):
                    items = val["items"]
            elif isinstance(val, list):
                items = val
            for it in items:
                if not isinstance(it, dict) or "id" not in it:
                    continue
                tid = str(it["id"])
                dur = it.get("duration_ms")
                rdate = (it.get("album") or {}).get("release_date")
                isrc = (it.get("external_ids") or {}).get("isrc")
                rec = {"duration_ms": dur, "release_date": rdate}
                if tid not in sp_by_id or (rdate and len(str(rdate)) == 10):
                    sp_by_id[tid] = rec
                if isrc:
                    prev = sp_by_isrc.get(str(isrc))
                    if not prev or (
                        rdate
                        and len(str(rdate)) == 10
                        and (not prev["release_date"] or str(rdate) < str(prev["release_date"]))
                    ):
                        sp_by_isrc[str(isrc)] = rec

    ap_by_isrc: dict[str, dict[str, Any]] = {}
    ap_by_url: dict[str, dict[str, Any]] = {}
    if ap_cache_path.exists():
        ap_cache = json.loads(ap_cache_path.read_text(encoding="utf-8"))
        for val in ap_cache.values():
            data_list: list[Any] = []
            if isinstance(val, dict):
                if "data" in val and isinstance(val["data"], list):
                    data_list = val["data"]
                elif "results" in val and isinstance(val["results"], dict):
                    songs_obj = val["results"].get("songs") or {}
                    data_list = songs_obj.get("data") or []
            elif isinstance(val, list):
                data_list = val
            for it in data_list:
                if not isinstance(it, dict):
                    continue
                attrs = it.get("attributes") or {}
                dur = attrs.get("durationInMillis")
                rdate = attrs.get("releaseDate")
                isrc = attrs.get("isrc")
                url = attrs.get("url")
                rec = {"duration_ms": dur, "release_date": rdate}
                if isrc:
                    prev = ap_by_isrc.get(str(isrc))
                    if not prev or (
                        rdate
                        and len(str(rdate)) == 10
                        and (not prev["release_date"] or str(rdate) < str(prev["release_date"]))
                    ):
                        ap_by_isrc[str(isrc)] = rec
                if url:
                    ap_by_url[str(url)] = rec
                    ap_by_url[str(url).replace("https://music.apple.com", "https://geo.music.apple.com")] = rec

    m03_dur: dict[str, float] = {}
    if m03_path.exists():
        m03 = pd.read_csv(m03_path, keep_default_na=False, encoding="utf-8-sig")
        if "canonical_id" in m03.columns:
            for _, m_row in m03.iterrows():
                cid = str(m_row.get("canonical_id") or "").strip()
                if not cid:
                    continue
                for dur_col in ("spotify_duration_ms", "apple_duration_ms", "reference_duration_ms"):
                    raw_d = m_row.get(dur_col)
                    if raw_d is not None and not pd.isna(raw_d) and str(raw_d).strip():
                        try:
                            d_val = float(raw_d)
                            if math.isfinite(d_val) and d_val > 0:
                                m03_dur[cid] = d_val
                                break
                        except (TypeError, ValueError):
                            continue

    rows: list[dict[str, Any]] = []
    for s in payload.songs:
        sp_id = s.media.spotify.id if s.media.spotify else None
        ap_u = s.media.apple.url if s.media.apple else None
        sp_rec = (sp_by_id.get(sp_id) if sp_id else None) or sp_by_isrc.get(s.id)
        ap_rec = ap_by_isrc.get(s.id) or (ap_by_url.get(ap_u) if ap_u else None)

        dates = [
            str(r["release_date"])
            for r in (sp_rec, ap_rec)
            if r and r.get("release_date") and re.match(r"^\d{4}-\d{2}-\d{2}$", str(r["release_date"]))
        ]
        rdate = (
            min(dates)
            if dates
            else ((sp_rec or {}).get("release_date") or (ap_rec or {}).get("release_date") or "")
        )
        rdate_str = str(rdate) if rdate else ""
        rmonth = rdate_str[:7] if len(rdate_str) >= 7 else ""

        dur = (sp_rec or {}).get("duration_ms") or (ap_rec or {}).get("duration_ms") or m03_dur.get(s.id)
        dur_sec: float | None = None
        if dur is not None and not (isinstance(dur, float) and math.isnan(dur)):
            dur_sec = round(float(dur) / 1000.0, 2)

        rows.append(
            {
                "id": s.id,
                "artist": s.artist,
                "name": s.name,
                "release_date": rdate_str,
                "release_month": rmonth,
                "duration_sec": dur_sec,
            }
        )

    df = pd.DataFrame(rows)
    summary_csv_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(summary_csv_path, index=False)
    return df


def _short_song_title(title: str, max_len: int = 18) -> str:
    """Strip parenthetical featuring suffixes and truncate cleanly for scatter labels."""
    base = re.split(r"\s*(?:\((?:feat\.|with)|-\s*Live\b)", str(title), flags=re.IGNORECASE)[0].strip()
    return _truncate(base or str(title), max_len)


def plot_consensus_vs_conviction_scatter_standalone(
    comparison_df: pd.DataFrame,
    output_path: Path,
    *,
    year: int = 2026,
) -> Path:
    """05a: Standalone spacious Consensus (C=25) vs Conviction (C=75) scatter with truncated song-only labels."""
    _apply_clean_rc()
    fig, ax = plt.subplots(figsize=(9.6, 8.2))

    sub = comparison_df[
        (comparison_df["rank_consensus"] <= 60) | (comparison_df["rank_conviction"] <= 60)
    ].copy()

    archetype_colors: dict[str, str] = {
        "Dual Top-25 Leader": "#2563eb",
        "Conviction Passion Riser": "#ea580c",
        "Broad Consensus Pillar": "#0d9488",
        "Steady": "#94a3b8",
    }

    max_r = 140
    sub_clipped = sub[
        (sub["rank_consensus"] <= max_r) & (sub["rank_conviction"] <= max_r)
    ].copy()
    ax.plot([1, max_r], [1, max_r], color="#cbd5e1", linestyle="--", linewidth=1.2, zorder=1)

    pts_x = sub_clipped["rank_consensus"].to_numpy(dtype=np.float64)
    pts_y = sub_clipped["rank_conviction"].to_numpy(dtype=np.float64)

    for arch in ("Steady", "Broad Consensus Pillar", "Conviction Passion Riser", "Dual Top-25 Leader"):
        grp = sub_clipped[sub_clipped["archetype"] == arch]
        if grp.empty:
            continue
        ax.scatter(
            grp["rank_consensus"],
            grp["rank_conviction"],
            s=32.0 + grp["list_count"].to_numpy(dtype=np.float64) * 6.0,
            c=archetype_colors[arch],
            alpha=0.86,
            edgecolors="#ffffff",
            linewidths=0.9,
            label=arch,
            zorder=3,
        )

    ax.set_xlim(max_r + 4, -15)
    ax.set_ylim(max_r + 4, -6)

    # Select well-spaced standout points and label with truncated song title only
    texts = []
    labeled_coords: list[tuple[float, float]] = []
    candidates = sorted(
        sub_clipped.to_dict(orient="records"),
        key=lambda r: (
            0 if int(r["rank_consensus"]) <= 8 or int(r["rank_conviction"]) <= 8 else 1,
            -abs(int(r["rank_consensus"]) - int(r["rank_conviction"])),
            min(int(r["rank_consensus"]), int(r["rank_conviction"])),
        ),
    )
    for row in candidates:
        rc = int(row["rank_consensus"])
        rv = int(row["rank_conviction"])
        is_notable = (
            rc <= 7
            or rv <= 6
            or (min(rc, rv) <= 22 and abs(rc - rv) >= 22)
        )
        if not is_notable:
            continue
        # Skip overly crowded near-identical coordinates so labels stay legible
        if any(math.hypot(rc - lx, rv - ly) < 5.5 for lx, ly in labeled_coords) and rc > 4 and rv > 4:
            continue
        labeled_coords.append((float(rc), float(rv)))
        lbl = _short_song_title(str(row["name"]), 18)
        t = ax.text(
            rc,
            rv,
            lbl,
            fontsize=8.1,
            fontweight="bold" if (rc <= 5 or rv <= 5) else "normal",
            color="#0f172a",
            zorder=5,
        )
        texts.append(t)
        if len(texts) >= 18:
            break

    if len(texts) > 1:
        adjust_text(
            texts,
            x=pts_x,
            y=pts_y,
            ax=ax,
            expand=(1.25, 1.45),
            force_text=(0.75, 1.0),
            force_points=(0.35, 0.5),
            arrowprops={"arrowstyle": "-", "color": "#94a3b8", "lw": 0.7},
        )

    ax.set_xlabel("Consensus Rank (C = 25 · Top-Right Is #1)", fontsize=10.0)
    ax.set_ylabel("Conviction Rank (C = 75 · Top-Right Is #1)", fontsize=10.0)
    ax.set_title(
        f"{year} Consensus (C = 25) vs. Conviction (C = 75) Rank Comparison",
        fontsize=12.6,
        fontweight="bold",
        pad=12,
    )
    ax.grid(True, color="#f1f5f9", linewidth=0.8)
    ax.legend(loc="lower left", fontsize=8.6, frameon=True, facecolor="#ffffff")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return output_path


def plot_consensus_vs_conviction_dumbbell_standalone(
    comparison_df: pd.DataFrame,
    output_path: Path,
    *,
    year: int = 2026,
) -> Path:
    """05b: Standalone spacious Rank-Shift Dumbbell (Passion #1 Risers vs. Broad Consensus Pillars)."""
    _apply_clean_rc()
    fig, ax = plt.subplots(figsize=(11.0, 7.0))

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
        ax.plot([rc, rv], [idx, idx], color=line_color, linewidth=2.5, alpha=0.85, zorder=2)

    ax.scatter(
        movers["rank_consensus"],
        ym,
        color="#2563eb",
        s=62,
        zorder=4,
        label="Consensus Rank (C = 25)",
    )
    ax.scatter(
        movers["rank_conviction"],
        ym,
        color="#ea580c",
        s=62,
        marker="D",
        zorder=4,
        label="Conviction Rank (C = 75)",
    )

    mover_labels = []
    for row in movers.to_dict(orient="records"):
        delta = int(row["rank_delta_to_conviction"])
        sign = f"+{delta}" if delta > 0 else f"{delta}"
        title = _short_song_title(str(row["name"]), 24)
        mover_labels.append(f"{row['artist']} – {title} ({int(row['list_count'])} lists, {sign})")

    ax.set_yticks(ym)
    ax.set_yticklabels(mover_labels, fontsize=8.8, fontweight="bold")
    ax.invert_xaxis()
    ax.set_xlabel("Leaderboard Rank (#1 on Right  <---  Lower Ranks on Left)", fontsize=10.0)
    ax.set_title(
        f"Biggest {year} Curve Movers: Passion #1 Risers vs. Broad Consensus Pillars",
        fontsize=12.4,
        fontweight="bold",
        pad=12,
    )
    ax.grid(True, color="#f1f5f9", linewidth=0.8)
    ax.legend(loc="lower left", fontsize=8.8, frameon=True, facecolor="#ffffff")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return output_path


def plot_citation_distribution_and_step_ladder(
    payload_2026: DataJson,
    payload_2025: DataJson,
    output_path: Path,
) -> Path:
    """07: Two-panel citation count funnel (2026 vs 2025) + 2026 list-count vs score step ladder."""
    _apply_clean_rc()
    fig, (ax_hist, ax_step) = plt.subplots(
        1, 2, figsize=(13.6, 5.8), gridspec_kw={"width_ratios": [1.0, 1.25], "wspace": 0.22}
    )

    # Panel A: Citation distribution (% of songs by citation tier in 2026 vs 2025)
    tiers = [
        ("1 list\n(Exclusive)", lambda c: c == 1),
        ("2 lists", lambda c: c == 2),
        ("3 lists", lambda c: c == 3),
        ("4 lists", lambda c: c == 4),
        ("5–7 lists", lambda c: 5 <= c <= 7),
        ("8–11 lists", lambda c: 8 <= c <= 11),
        ("12+ lists", lambda c: c >= 12),
    ]
    n26 = len(payload_2026.songs)
    n25 = len(payload_2025.songs)
    pct26 = [100.0 * sum(1 for s in payload_2026.songs if fn(s.list_count)) / n26 for _, fn in tiers]
    cnt26 = [sum(1 for s in payload_2026.songs if fn(s.list_count)) for _, fn in tiers]
    pct25 = [100.0 * sum(1 for s in payload_2025.songs if fn(s.list_count)) / n25 for _, fn in tiers]

    x = np.arange(len(tiers))
    w = 0.37
    b26 = ax_hist.bar(x - w / 2, pct26, width=w, color="#2563eb", label=f"2026 ({n26:,} songs, 35 lists)")
    ax_hist.bar(x + w / 2, pct25, width=w, color="#94a3b8", alpha=0.85, label=f"2025 ({n25:,} songs, 29 lists)")

    for bar, pct, cnt in zip(b26, pct26, cnt26):
        ax_hist.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 1.0,
            f"{pct:.1f}%\n({cnt})",
            ha="center",
            va="bottom",
            fontsize=7.3,
            color="#1e3a8a",
            fontweight="bold",
        )

    ax_hist.set_xticks(x)
    ax_hist.set_xticklabels([t[0] for t in tiers], fontsize=8.3)
    ax_hist.set_ylabel("% of All Cited Songs in Year")
    ax_hist.set_ylim(0, 91)
    ax_hist.set_title("78.0% of 2026 Songs Appear on Only One List", fontsize=11.5)
    ax_hist.grid(axis="y", color="#f1f5f9", linewidth=0.8)
    ax_hist.legend(loc="upper right", fontsize=8.5, frameon=True, facecolor="#ffffff")

    # Panel B: Consensus Step Ladder (grouped by tier so SVG stays ~45 KB instead of 1,160 individual <g> nodes)
    ranked = rank_songs(payload_2026)
    rng = np.random.default_rng(2026)
    xs = np.array([rs.total_list_count for rs in ranked], dtype=np.float64)
    jitter = np.where(xs <= 6, rng.uniform(-0.18, 0.18, size=len(xs)), 0.0)
    xj = xs + jitter
    ys = np.array([rs.normalized_score for rs in ranked], dtype=np.float64)
    ranks = np.array([rs.rank for rs in ranked], dtype=np.int32)

    tier_specs = [
        ("1-List Exclusives (905)", xs == 1, "#94a3b8", 15, 0.55),
        ("2+ Lists (#51+)", (xs >= 2) & (ranks > 50), "#0d9488", 20, 0.72),
        ("Ranks #11–#50", (ranks > 10) & (ranks <= 50), "#2563eb", 32, 0.85),
        ("Top 10", ranks <= 10, "#ea580c", 52, 0.94),
    ]
    for label, mask, col, sz, al in tier_specs:
        ax_step.scatter(xj[mask], ys[mask], c=col, s=sz, alpha=al, edgecolors="none", label=label)

    # Annotate top consensus leaders cleanly without collision
    callouts = [
        (ranked[0], (-15, -18), "right"),   # Tinashe - Melatonin (20, 1.00)
        (ranked[1], (-10, 8), "right"),     # Slayyyter - brand new chanel$ (15, 0.71)
        (ranked[2], (-10, 8), "right"),     # Olivia Rodrigo - the cure (12, 0.59)
        (ranked[3], (-10, 6), "right"),     # ADÉLA - Nicole Kidman (11, 0.52)
        (ranked[5], (8, -12), "left"),      # Madonna - Danceteria (13, 0.51)
    ]
    for rs, offset, ha in callouts:
        ax_step.annotate(
            f"#{rs.rank} {rs.song.artist} – {_truncate(rs.song.name, 18)} ({rs.total_list_count})",
            xy=(rs.total_list_count, rs.normalized_score),
            xytext=offset,
            textcoords="offset points",
            ha=ha,
            fontsize=7.8,
            fontweight="bold",
            color="#0f172a",
            arrowprops={"arrowstyle": "-", "color": "#94a3b8", "lw": 0.8},
        )

    handles, labels = ax_step.get_legend_handles_labels()
    ax_step.legend(handles[::-1], labels[::-1], loc="upper left", fontsize=8.2, frameon=True, facecolor="#ffffff")
    ax_step.set_xlabel("Number of Citing Lists (list_count)")
    ax_step.set_ylabel("Normalized Consensus Score (C = 25, #1 = 1.00)")
    ax_step.set_title("List Count vs. Consensus Score Step Ladder", fontsize=11.5)
    ax_step.grid(True, color="#f1f5f9", linewidth=0.8)

    fig.suptitle(
        "The Long-Tail Fragmentation Funnel & Consensus Step Ladder (2026)",
        fontsize=13.5,
        fontweight="bold",
        y=0.99,
        color="#0f172a",
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return output_path


def plot_song_vs_artist_exclusivity_by_source(
    payload: DataJson,
    output_path: Path,
) -> Path:
    """08: Paired horizontal stacked bars of Shared vs Exclusive songs and primary artists per source."""
    _apply_clean_rc()

    # Map primary artist key -> set of citing sources across entire year
    artist_sources: dict[str, set[str]] = defaultdict(set)
    for song in payload.songs:
        ak = artist_group_key(song)
        for cit in song.sources:
            artist_sources[ak].add(cit.name)

    rows: list[dict[str, Any]] = []
    for sk, scfg in payload.config.sources.items():
        src_songs = [s for s in payload.songs if any(c.name == sk for c in s.sources)]
        n_songs = len(src_songs)
        excl_songs = sum(1 for s in src_songs if s.list_count == 1)
        shared_songs = n_songs - excl_songs

        # Distinct primary artists on this publication's ballot
        src_artists = {artist_group_key(s) for s in src_songs}
        n_artists = len(src_artists)
        excl_artists = sum(1 for ak in src_artists if len(artist_sources[ak]) == 1)
        shared_artists = n_artists - excl_artists

        rows.append(
            {
                "source": sk,
                "cluster": scfg.cluster,
                "n_songs": n_songs,
                "shared_songs": shared_songs,
                "excl_songs": excl_songs,
                "excl_song_pct": 100.0 * excl_songs / max(1, n_songs),
                "n_artists": n_artists,
                "shared_artists": shared_artists,
                "excl_artists": excl_artists,
                "excl_artist_pct": 100.0 * excl_artists / max(1, n_artists),
            }
        )

    df = pd.DataFrame(rows).sort_values(by=["excl_song_pct", "n_songs"], ascending=[True, True]).reset_index(drop=True)

    fig, (ax_s, ax_a) = plt.subplots(
        1, 2, figsize=(14.4, 10.6), sharey=True, gridspec_kw={"wspace": 0.08}
    )
    y = np.arange(len(df))

    # Left: Song-level percentages (with raw counts annotated)
    shared_s_pct = 100.0 - df["excl_song_pct"].to_numpy()
    excl_s_pct = df["excl_song_pct"].to_numpy()
    ax_s.barh(y, shared_s_pct, color="#2563eb", alpha=0.88, height=0.72, label="Shared Song (2+ lists)")
    ax_s.barh(y, excl_s_pct, left=shared_s_pct, color="#cbd5e1", height=0.72, label="1-List Exclusive Song")

    for i, r in df.iterrows():
        ax_s.text(
            101.2,
            i,
            f"{r['excl_song_pct']:.0f}% excl ({r['excl_songs']}/{r['n_songs']})",
            va="center",
            ha="left",
            fontsize=7.6,
            color="#334155",
        )

    ax_s.set_yticks(y)
    ax_s.set_yticklabels([f"{r['source']} ({r['n_songs']})" for _, r in df.iterrows()], fontsize=8.6)
    for tick, cl in zip(ax_s.get_yticklabels(), df["cluster"]):
        tick.set_color(CLUSTER_COLORS.get(cl, FALLBACK_COLOR))
        tick.set_fontweight("bold")

    ax_s.set_xlim(0, 134)
    ax_s.set_ylim(-0.7, len(df) - 0.2)
    ax_s.set_xticks([0, 25, 50, 75, 100])
    ax_s.set_xlabel("% of Publication's Songs")
    ax_s.set_title("A. Song-Level Overlap vs. 1-List Exclusives", fontsize=11.5, pad=26)
    ax_s.grid(axis="x", color="#f1f5f9", linewidth=0.8)
    ax_s.legend(bbox_to_anchor=(0.45, 1.005), loc="lower center", ncol=2, fontsize=8.2, frameon=False)

    # Right: Artist-level percentages
    shared_a_pct = 100.0 - df["excl_artist_pct"].to_numpy()
    excl_a_pct = df["excl_artist_pct"].to_numpy()
    ax_a.barh(y, shared_a_pct, color="#0d9488", alpha=0.88, height=0.72, label="Shared Artist (2+ lists)")
    ax_a.barh(y, excl_a_pct, left=shared_a_pct, color="#e2e8f0", height=0.72, label="1-List Exclusive Artist")

    for i, r in df.iterrows():
        ax_a.text(
            101.2,
            i,
            f"{r['excl_artist_pct']:.0f}% excl ({r['excl_artists']}/{r['n_artists']})",
            va="center",
            ha="left",
            fontsize=7.6,
            color="#334155",
        )

    ax_a.set_xlim(0, 134)
    ax_a.set_ylim(-0.7, len(df) - 0.2)
    ax_a.set_xticks([0, 25, 50, 75, 100])
    ax_a.set_xlabel("% of Publication's Primary Artists")
    ax_a.set_title("B. Primary-Artist Overlap vs. 1-List Exclusive Artists", fontsize=11.5, pad=26)
    ax_a.grid(axis="x", color="#f1f5f9", linewidth=0.8)
    ax_a.legend(bbox_to_anchor=(0.45, 1.005), loc="lower center", ncol=2, fontsize=8.2, frameon=False)

    fig.suptitle(
        "Even at the Artist Level, Specialist & Long-Tail Lists Dig Into Separate Micro-Worlds (2026)",
        fontsize=13.4,
        fontweight="bold",
        y=0.975,
        color="#0f172a",
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return output_path


def plot_multi_track_artists_and_acclaim_boost(
    payload: DataJson,
    output_path: Path,
) -> Path:
    """09: Cumulative artist acclaim stacked by song + Artist Acclaim Boost rank-jump dumbbell."""
    _apply_clean_rc()
    r_cons = rank_songs(payload)
    r_boost = rank_songs(payload, artist_boost=True)
    cons_map = {rs.song.id: rs for rs in r_cons}
    boost_map = {rs.song.id: rs for rs in r_boost}

    by_artist: dict[str, list[Song]] = defaultdict(list)
    for s in payload.songs:
        by_artist[artist_group_key(s)].append(s)

    artist_records: list[dict[str, Any]] = []
    for ak, sl in by_artist.items():
        sorted_sl = sorted(sl, key=lambda x: cons_map[x.id].rank)
        scores = [cons_map[x.id].raw_score for x in sorted_sl]
        pubs = {c.name for x in sl for c in x.sources}
        lead = sorted_sl[0]
        artist_records.append(
            {
                "ak": ak,
                "artist": _primary_artist_display(sl),
                "n_songs": len(sl),
                "n_pubs": len(pubs),
                "tot_raw": sum(scores),
                "scores": scores,
                "lead_song": lead.name,
                "cons_rank": cons_map[lead.id].rank,
                "boost_rank": boost_map[lead.id].rank,
                "rank_gain": cons_map[lead.id].rank - boost_map[lead.id].rank,
            }
        )

    top_artists = sorted(artist_records, key=lambda r: -r["tot_raw"])[:16][::-1]

    fig, (ax_stack, ax_jump) = plt.subplots(
        1, 2, figsize=(16.6, 7.4), gridspec_kw={"width_ratios": [1.12, 1.0], "wspace": 0.72}
    )

    # Left: Stacked cumulative points per song (Lead track vs #2 track vs #3+ tracks)
    y = np.arange(len(top_artists))
    seg_colors = ["#1d4ed8", "#0ea5e9", "#2dd4bf", "#a78bfa", "#cbd5e1"]
    seg_labels = ["Lead Song (#1)", "2nd Song", "3rd Song", "4th Song", "5th–8th Songs"]

    for idx, rec in enumerate(top_artists):
        sc = rec["scores"]
        buckets = [
            sc[0] if len(sc) > 0 else 0.0,
            sc[1] if len(sc) > 1 else 0.0,
            sc[2] if len(sc) > 2 else 0.0,
            sc[3] if len(sc) > 3 else 0.0,
            sum(sc[4:]) if len(sc) > 4 else 0.0,
        ]
        left = 0.0
        for b_idx, val in enumerate(buckets):
            if val > 0:
                ax_stack.barh(
                    idx,
                    val,
                    left=left,
                    height=0.68,
                    color=seg_colors[b_idx],
                    label=seg_labels[b_idx] if idx == len(top_artists) - 1 else None,
                )
                left += val
        ax_stack.text(
            left + 0.22,
            idx,
            f"{rec['tot_raw']:.1f} pts · {rec['n_pubs']} pubs ({rec['n_songs']} {'song' if rec['n_songs']==1 else 'songs'})",
            va="center",
            ha="left",
            fontsize=7.8,
            color="#334155",
        )

    ax_stack.set_yticks(y)
    ax_stack.set_yticklabels([r["artist"] for r in top_artists], fontsize=8.8, fontweight="bold")
    ax_stack.set_xlim(0, max(r["tot_raw"] for r in top_artists) * 1.48)
    ax_stack.set_ylim(-1.6, len(top_artists) - 0.3)
    ax_stack.set_xlabel("Cumulative Raw Curve Points Across All Cited 2026 Songs")
    ax_stack.set_title("A. Top 16 Artists by Total 2026 Acclaim (Split by Track)", fontsize=11.4)
    ax_stack.grid(axis="x", color="#f1f5f9", linewidth=0.8)
    handles = [Patch(facecolor=c, label=l) for c, l in zip(seg_colors, seg_labels)]
    ax_stack.legend(handles=handles, loc="lower right", fontsize=8.0, frameon=True, facecolor="#ffffff")

    # Right: Biggest Top-90 Artist Acclaim Boost rank jumpers
    jumpers = sorted(
        [r for r in artist_records if r["boost_rank"] <= 90 and r["rank_gain"] >= 4],
        key=lambda r: (r["rank_gain"], -r["boost_rank"]),
    )[-14:]

    yj = np.arange(len(jumpers))
    for idx, rec in enumerate(jumpers):
        ax_jump.plot(
            [rec["cons_rank"], rec["boost_rank"]],
            [idx, idx],
            color="#0284c7",
            linewidth=2.3,
            zorder=2,
        )
    ax_jump.scatter(
        [r["cons_rank"] for r in jumpers],
        yj,
        color="#94a3b8",
        s=52,
        zorder=3,
        label="Base Consensus Rank (Off)",
    )
    ax_jump.scatter(
        [r["boost_rank"] for r in jumpers],
        yj,
        color="#0284c7",
        marker="D",
        s=56,
        zorder=4,
        label="With Artist Acclaim Boost (+Acclaim)",
    )

    j_labels = [
        f"{r['artist']} – {_truncate(r['lead_song'], 18)} ({r['n_songs']} songs, +{r['rank_gain']})"
        for r in jumpers
    ]
    ax_jump.set_yticks(yj)
    ax_jump.set_yticklabels(j_labels, fontsize=8.2)
    ax_jump.invert_xaxis()
    ax_jump.set_xlabel("Leaderboard Rank (#1 on Right  <---  Lower Ranks on Left)")
    ax_jump.set_title("B. Vote-Split Artists Rescued by Artist Acclaim Boost", fontsize=11.4)
    ax_jump.grid(True, color="#f1f5f9", linewidth=0.8)
    ax_jump.legend(loc="lower left", fontsize=8.0, frameon=True, facecolor="#ffffff")

    fig.suptitle(
        "Single-Song Rallying vs. Multi-Track Album Vote-Splitting (2026)",
        fontsize=13.5,
        fontweight="bold",
        y=0.98,
        color="#0f172a",
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return output_path


def plot_artist_churn_2025_to_2026(
    payload_2025: DataJson,
    payload_2026: DataJson,
    output_path: Path,
) -> Path:
    """10: 2025 -> 2026 primary-artist turnover rates + Top 15 two-year returning alumni."""
    _apply_clean_rc()

    a25: dict[str, list[Song]] = defaultdict(list)
    for s in payload_2025.songs:
        a25[artist_group_key(s)].append(s)

    a26: dict[str, list[Song]] = defaultdict(list)
    for s in payload_2026.songs:
        a26[artist_group_key(s)].append(s)

    disp25 = {_primary_artist_display(sl).lower(): ak for ak, sl in a25.items()}
    matched_25_to_26: dict[str, str] = {}
    for ak26, sl26 in a26.items():
        if ak26 in a25:
            matched_25_to_26[ak26] = ak26
        else:
            dlow = _primary_artist_display(sl26).lower()
            if dlow in disp25:
                matched_25_to_26[disp25[dlow]] = ak26

    # Cohort retention bars
    multi25 = [ak for ak, sl in a25.items() if sum(x.list_count for x in sl) >= 2]
    top25_2025 = [
        ak
        for ak, _ in sorted(
            a25.items(),
            key=lambda kv: (-len({c.name for s in kv[1] for c in s.sources}), -sum(s.list_count for s in kv[1])),
        )[:25]
    ]

    cohorts = [
        ("All 2025 Artists\n(n = 628)", 100.0 * len(matched_25_to_26) / len(a25)),
        ("2025 Multi-Cited\nArtists (n = 214)", 100.0 * sum(1 for ak in multi25 if ak in matched_25_to_26) / len(multi25)),
        ("2025 Top-25\nSuperstars (n = 25)", 100.0 * sum(1 for ak in top25_2025 if ak in matched_25_to_26) / 25.0),
        ("2026 Roster Share\nWho Are Returnees\n(135 of 829)", 100.0 * len(matched_25_to_26) / len(a26)),
    ]

    fig, (ax_ret, ax_two) = plt.subplots(
        1, 2, figsize=(14.0, 6.4), gridspec_kw={"width_ratios": [1.0, 1.25], "wspace": 0.28}
    )

    xc = np.arange(len(cohorts))
    ret_vals = [c[1] for c in cohorts]
    churn_vals = [100.0 - v for v in ret_vals]
    ax_ret.bar(xc, ret_vals, width=0.52, color="#0d9488", label="Present in Both 2025 & 2026")
    ax_ret.bar(xc, churn_vals, bottom=ret_vals, width=0.52, color="#e2e8f0", label="Single-Year Only (Churned / New)")

    for idx, rv in enumerate(ret_vals):
        ax_ret.text(idx, rv / 2, f"{rv:.1f}%", ha="center", va="center", fontsize=9.2, fontweight="bold", color="#ffffff")
        ax_ret.text(idx, rv + (100.0 - rv) / 2, f"{100.0 - rv:.1f}%", ha="center", va="center", fontsize=8.8, color="#475569")

    ax_ret.set_xticks(xc)
    ax_ret.set_xticklabels([c[0] for c in cohorts], fontsize=8.4)
    ax_ret.set_ylabel("% of Artist Cohort")
    ax_ret.set_ylim(0, 119)
    ax_ret.set_title("A. 83.7% of 2026's Artists Were Absent in 2025", fontsize=11.4)
    ax_ret.legend(loc="upper right", fontsize=8.2, frameon=True, facecolor="#ffffff")

    # Right: Top 15 two-year cumulative returning artists
    alumni = []
    for ak25, ak26 in matched_25_to_26.items():
        c25 = sum(s.list_count for s in a25[ak25])
        c26 = sum(s.list_count for s in a26[ak26])
        alumni.append((c25 + c26, _primary_artist_display(a25[ak25] + a26[ak26]), c25, c26))
    top_alumni = sorted(alumni, reverse=True)[:15][::-1]

    ya = np.arange(len(top_alumni))
    c25_arr = np.array([r[2] for r in top_alumni])
    c26_arr = np.array([r[3] for r in top_alumni])
    ax_two.barh(ya, c25_arr, height=0.68, color="#94a3b8", label="2025 Citations")
    ax_two.barh(ya, c26_arr, left=c25_arr, height=0.68, color="#2563eb", label="2026 Citations")

    for i, (tot, _, c25_v, c26_v) in enumerate(top_alumni):
        ax_two.text(tot + 0.4, i, f"{tot} ({c25_v} + {c26_v})", va="center", ha="left", fontsize=8.0, color="#334155")

    ax_two.set_yticks(ya)
    ax_two.set_yticklabels([r[1] for r in top_alumni], fontsize=8.8, fontweight="bold")
    ax_two.set_xlim(0, max(r[0] for r in top_alumni) * 1.24)
    ax_two.set_xlabel("Total Song Citations Across 2025 + 2026 Lists")
    ax_two.set_title("B. Top 15 Two-Year Returning Artists (2025 + 2026)", fontsize=11.4)
    ax_two.grid(axis="x", color="#f1f5f9", linewidth=0.8)
    ax_two.legend(loc="lower right", fontsize=8.4, frameon=True, facecolor="#ffffff")

    fig.suptitle(
        "Year-Over-Year Artist Turnover & Two-Year Critic Darlings (2025 -> 2026)",
        fontsize=13.5,
        fontweight="bold",
        y=0.98,
        color="#0f172a",
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return output_path


def plot_song_vs_artist_overlap_matrices(
    payload: DataJson,
    matrices: OverlapMatrices,
    output_path: Path,
) -> Path:
    """11: Side-by-side 35x35 Song Overlap % vs Artist Overlap % matrices."""
    _apply_clean_rc()
    order = list(matrices.dendrogram_order)
    n = len(order)

    song_mat = matrices.song_overlap_coeff.loc[order, order].to_numpy(dtype=np.float64) * 100.0
    art_mat = matrices.artist_overlap_coeff.loc[order, order].to_numpy(dtype=np.float64) * 100.0
    song_disp = np.where(np.eye(n, dtype=bool), np.nan, song_mat)
    art_disp = np.where(np.eye(n, dtype=bool), np.nan, art_mat)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.2, 8.2), gridspec_kw={"wspace": 0.22})

    cmap_s = plt.get_cmap("Blues").with_extremes(bad="#e2e8f0")
    cmap_a = plt.get_cmap("OrRd").with_extremes(bad="#e2e8f0")

    im1 = ax1.imshow(song_disp, cmap=cmap_s, vmin=0, vmax=65, aspect="auto")
    im2 = ax2.imshow(art_disp, cmap=cmap_a, vmin=0, vmax=85, aspect="auto")

    for ax, mat, title in [
        (ax1, song_mat, "A. Exact Song Overlap (% of Shorter List's Songs Shared)"),
        (ax2, art_mat, "B. Primary-Artist Overlap (% of Shorter List's Artists Shared)"),
    ]:
        ax.set_xticks(np.arange(n))
        ax.set_xticklabels(order, rotation=55, ha="right", fontsize=7.3)
        ax.set_yticks(np.arange(n))
        ax.set_yticklabels(order, fontsize=7.5)
        for tick, k in zip(ax.get_yticklabels(), order):
            tick.set_color(CLUSTER_COLORS.get(payload.config.sources[k].cluster, FALLBACK_COLOR))
            tick.set_fontweight("bold")
        for tick, k in zip(ax.get_xticklabels(), order):
            tick.set_color(CLUSTER_COLORS.get(payload.config.sources[k].cluster, FALLBACK_COLOR))
            tick.set_fontweight("bold")
        ax.set_title(title, fontsize=11.2)

    fig.colorbar(im1, ax=ax1, fraction=0.045, pad=0.02, label="Shared Songs (%)")
    fig.colorbar(im2, ax=ax2, fraction=0.045, pad=0.02, label="Shared Artists (%)")

    fig.suptitle(
        "Song-Level vs. Artist-Level Overlap Across All 35 Publications (2026)",
        fontsize=13.6,
        fontweight="bold",
        y=0.98,
        color="#0f172a",
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return output_path


def plot_category_crossover_top15(
    payload: DataJson,
    output_path: Path,
) -> Path:
    """12: How the 4 editorial categories combine to crown the Top 15 songs + tier summary."""
    _apply_clean_rc()
    ranked = rank_songs(payload)
    clusters = ["Tastemakers", "Critical Authority", "Mainstream", "Specialists"]

    fig, (ax_top, ax_tier) = plt.subplots(
        1, 2, figsize=(14.2, 6.8), gridspec_kw={"width_ratios": [1.35, 0.95], "wspace": 0.28}
    )

    top15 = ranked[:15][::-1]
    y = np.arange(len(top15))
    for c_name in clusters:
        pass

    lefts = np.zeros(len(top15))
    for cl in clusters:
        vals = np.array(
            [
                sum(d.contribution for d in rs.source_details if d.cluster == cl)
                for rs in top15
            ]
        )
        ax_top.barh(y, vals, left=lefts, height=0.68, color=CLUSTER_COLORS[cl], label=cl)
        lefts += vals

    for i, rs in enumerate(top15):
        n_cl = len({d.cluster for d in rs.source_details if d.contribution > 0})
        badge = "4/4 groups" if n_cl == 4 else f"{n_cl}/4 groups"
        ax_top.text(
            lefts[i] + 0.14,
            i,
            f"{rs.raw_score:.2f} pts ({rs.total_list_count} lists · {badge})",
            va="center",
            ha="left",
            fontsize=7.8,
            color="#334155",
        )

    ax_top.set_yticks(y)
    ax_top.set_yticklabels(
        [f"#{rs.rank} {rs.song.artist} – {_truncate(rs.song.name, 20)}" for rs in top15],
        fontsize=8.4,
        fontweight="bold",
    )
    ax_top.set_xlim(0, max(lefts) * 1.33)
    ax_top.set_xlabel("Raw Consensus Points Contributed by Editorial Group")
    ax_top.set_title("A. Category Coalition Behind Each Top-15 Song", fontsize=11.4)
    ax_top.grid(axis="x", color="#f1f5f9", linewidth=0.8)
    ax_top.legend(loc="lower right", fontsize=8.2, frameon=True, facecolor="#ffffff")

    # Right: Share of points across leaderboard slices
    slices = [("Top 10", 10), ("Top 25", 25), ("Top 50", 50), ("Top 100", 100), ("All 1,160", len(ranked))]
    xs = np.arange(len(slices))
    bottoms = np.zeros(len(slices))
    for cl in clusters:
        pcts = []
        for _, k in slices:
            sub = ranked[:k]
            tot = sum(rs.raw_score for rs in sub) or 1.0
            cl_pts = sum(d.contribution for rs in sub for d in rs.source_details if d.cluster == cl)
            pcts.append(100.0 * cl_pts / tot)
        pct_arr = np.array(pcts)
        ax_tier.bar(xs, pct_arr, bottom=bottoms, width=0.56, color=CLUSTER_COLORS[cl], label=cl)
        for idx, val in enumerate(pct_arr):
            if val >= 7.5:
                ax_tier.text(
                    idx,
                    bottoms[idx] + val / 2,
                    f"{val:.1f}%",
                    ha="center",
                    va="center",
                    fontsize=8.0,
                    fontweight="bold",
                    color="#ffffff",
                )
        bottoms += pct_arr

    ax_tier.set_xticks(xs)
    ax_tier.set_xticklabels([s[0] for s in slices], fontsize=8.8)
    ax_tier.set_ylim(0, 102)
    ax_tier.set_ylabel("% of Total Consensus Points in Slice")
    ax_tier.set_title("B. Editorial Group Voting Share Across Slices", fontsize=11.4)

    fig.suptitle(
        "Cross-Category Coalitions Crowning the 2026 Leaderboard",
        fontsize=13.5,
        fontweight="bold",
        y=0.98,
        color="#0f172a",
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return output_path


def plot_calendar_split_and_seasonality(
    payload_2025: DataJson,
    payload_2026: DataJson,
    meta_2026_df: pd.DataFrame,
    output_path: Path,
) -> Path:
    """13: Release-month seasonality (Nov-Dec ballot dead zone) + 2025/2026 split-song counterfactuals."""
    _apply_clean_rc()
    r26 = rank_songs(payload_2026)
    rank26_map = {rs.song.id: rs for rs in r26}
    meta_map = dict(zip(meta_2026_df["id"], meta_2026_df["release_month"].fillna("")))

    buckets = [
        ("<=Sep '25", lambda m: bool(m) and m <= "2025-09"),
        ("Oct '25", lambda m: m == "2025-10"),
        ("Nov '25", lambda m: m == "2025-11"),
        ("Dec '25", lambda m: m == "2025-12"),
        ("Jan '26", lambda m: m == "2026-01"),
        ("Feb '26", lambda m: m == "2026-02"),
        ("Mar '26", lambda m: m == "2026-03"),
        ("Apr '26", lambda m: m == "2026-04"),
        ("May '26", lambda m: m == "2026-05"),
        ("Jun '26", lambda m: m == "2026-06"),
        ("Jul '26", lambda m: m == "2026-07"),
        ("Aug '26", lambda m: m == "2026-08"),
        ("Sep '26", lambda m: m == "2026-09"),
        ("Oct '26", lambda m: m == "2026-10"),
        ("Nov '26", lambda m: m == "2026-11"),
        ("Dec '26", lambda m: m == "2026-12"),
    ]

    song_cnts, top50_cnts = [], []
    for _, pred in buckets:
        sl = [s for s in payload_2026.songs if pred(str(meta_map.get(s.id, "")))]
        song_cnts.append(len(sl))
        top50_cnts.append(sum(1 for s in sl if rank26_map[s.id].rank <= 50))

    fig, (ax_m, ax_cf) = plt.subplots(
        1, 2, figsize=(16.0, 6.4), gridspec_kw={"width_ratios": [1.18, 1.0], "wspace": 0.56}
    )

    xm = np.arange(len(buckets))
    bar_cols = [
        "#f59e0b" if i < 4 else "#dc2626" if i >= 14 else "#2563eb"
        for i in range(len(buckets))
    ]
    bars = ax_m.bar(xm, song_cnts, color=bar_cols, alpha=0.88, width=0.68)
    for idx, (b, sc, t50) in enumerate(zip(bars, song_cnts, top50_cnts)):
        if sc > 0:
            lbl = f"{sc}\n({t50} T50)" if t50 > 0 else f"{sc}"
            ax_m.text(
                b.get_x() + b.get_width() / 2,
                sc + 1.8,
                lbl,
                ha="center",
                va="bottom",
                fontsize=7.0,
                color="#1e293b",
            )

    ax_m.axvspan(13.55, 15.5, color="#fee2e2", alpha=0.45, zorder=0)
    ax_m.text(
        14.5,
        92,
        "Nov–Dec\nBallot\nDead Zone\n(0 Top-50)",
        ha="center",
        va="center",
        fontsize=8.2,
        fontweight="bold",
        color="#b91c1c",
    )

    ax_m.set_xticks(xm)
    ax_m.set_xticklabels([b[0] for b in buckets], rotation=42, ha="right", fontsize=8.0)
    ax_m.set_ylim(0, 150)
    ax_m.set_ylabel("Number of Cited Songs on 2026 Lists")
    ax_m.set_title("A. No Autumn Recency Bias — Instead, a Nov–Dec Cutoff Cliff", fontsize=11.3)
    ax_m.grid(axis="y", color="#f1f5f9", linewidth=0.8)
    m_handles = [
        Patch(facecolor="#f59e0b", label="2025 Spillover Releases (46 songs)"),
        Patch(facecolor="#2563eb", label="Jan–Oct 2026 Core Window (92–116/mo)"),
        Patch(facecolor="#dc2626", label="Nov–Dec 2026 Dead Zone (44 songs, 0 Top-50)"),
    ]
    ax_m.legend(handles=m_handles, loc="upper left", fontsize=7.8, frameon=True, facecolor="#ffffff")

    # Panel B: Songs Split Across 2025 & 2026 (2-color stacked Consensus points + combined rank jump)
    def _base_key(artist: str, name: str) -> tuple[str, str]:
        a = re.split(r"\s+(?:&|feat\.|featuring|with|\+|and|,)\s+", artist.lower())[0].strip()
        t = re.split(r"\s*(?:\(|\[|\+|-\s*feat)", name.lower())[0].strip()
        return (a, re.sub(r"[^a-z0-9]+", "", t))

    def _canon_src(src_name: str) -> str:
        return "NPR" if src_name.startswith("NPR Top ") else src_name

    prior_by_id = {s.id: s for s in payload_2025.songs}
    by_base25: dict[tuple[str, str], list[Song]] = defaultdict(list)
    for s25 in payload_2025.songs:
        by_base25[_base_key(s25.artist, s25.name)].append(s25)

    cf_rows = []
    for s26 in payload_2026.songs:
        matched_25: dict[str, Song] = {}
        if s26.id in prior_by_id:
            matched_25[s26.id] = prior_by_id[s26.id]
        for cand in by_base25.get(_base_key(s26.artist, s26.name), []):
            matched_25[cand.id] = cand
        if not matched_25:
            continue

        curr_pubs = {_canon_src(c.name) for c in s26.sources}
        best_prior_by_pub: dict[str, tuple[float, float]] = {}
        for s25 in matched_25.values():
            for c in s25.sources:
                src25 = _canon_src(c.name)
                if src25 in curr_pubs:
                    continue
                prev_cfg = payload_2025.config.sources.get(c.name)
                if prev_cfg is None:
                    continue
                r_eff = float(prev_cfg.shadow_rank or prev_cfg.song_count) if c.uses_shadow_rank else float(c.rank or 1)
                w = (
                    float(payload_2026.config.sources[src25].weight)
                    if src25 in payload_2026.config.sources
                    else float(prev_cfg.weight)
                )
                prev = best_prior_by_pub.get(src25)
                if prev is None or r_eff < prev[0]:
                    best_prior_by_pub[src25] = (r_eff, w)

        if not best_prior_by_pub:
            continue

        curr_pts = rank26_map[s26.id].raw_score
        prior_pts = sum(w * curve_weight(r_eff, 25.0) for r_eff, w in best_prior_by_pub.values())
        comb_raw = curr_pts + prior_pts
        cf_rank = 1 + sum(1 for rs in r26 if rs.song.id != s26.id and rs.raw_score > comb_raw)
        cur_rank = rank26_map[s26.id].rank
        short_title = _truncate(s26.name.split("+")[0].split("(")[0].strip(), 19)
        cf_rows.append(
            {
                "label": f"{_primary_artist_display([s26])} – {short_title}",
                "cur_rank": cur_rank,
                "cf_rank": cf_rank,
                "curr_pts": curr_pts,
                "prior_pts": prior_pts,
                "comb_pts": comb_raw,
                "c25": len(best_prior_by_pub),
                "c26": s26.list_count,
            }
        )

    cf_rows.sort(key=lambda r: (-r["cf_rank"], r["comb_pts"]))
    yc = np.arange(len(cf_rows))
    curr_vals = [r["curr_pts"] for r in cf_rows]
    prior_vals = [r["prior_pts"] for r in cf_rows]
    ax_cf.barh(yc, curr_vals, height=0.58, color="#2563eb", alpha=0.90, label="2026 Consensus Points")
    ax_cf.barh(
        yc,
        prior_vals,
        left=curr_vals,
        height=0.58,
        color="#f59e0b",
        alpha=0.90,
        label="+2025 Points (Non-Overlapping Lists)",
    )
    for i, r in enumerate(cf_rows):
        gain = r["cur_rank"] - r["cf_rank"]
        ax_cf.text(
            r["comb_pts"] + 0.07,
            i,
            f"#{r['cur_rank']} → #{r['cf_rank']} (+{gain} · {r['c26']} in '26 + {r['c25']} in '25)",
            fontsize=7.8,
            fontweight="bold",
            color="#1e293b",
            va="center",
            ha="left",
        )

    max_pts = max((r["comb_pts"] for r in cf_rows), default=3.6)
    ax_cf.set_yticks(yc)
    ax_cf.set_yticklabels([r["label"] for r in cf_rows], fontsize=8.4, fontweight="bold")
    ax_cf.set_xlim(0, max_pts + 2.95)
    ax_cf.set_ylim(-1.15, len(cf_rows) - 0.35)
    ax_cf.set_xlabel("Combined Consensus Raw Points (C = 25)")
    ax_cf.set_title("B. Songs Split Across 2025 & 2026: Combined Points & Rank", fontsize=11.3)
    ax_cf.grid(axis="x", color="#f1f5f9", linewidth=0.8)
    ax_cf.legend(loc="lower right", fontsize=7.9, frameon=True, facecolor="#ffffff")

    fig.suptitle(
        "The Calendar Boundary Effect: Release-Month Cutoffs & Two-Year Split Hits",
        fontsize=13.5,
        fontweight="bold",
        y=0.98,
        color="#0f172a",
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return output_path


def plot_genre_landscape_and_yoy_shifts(
    payload_2025: DataJson,
    payload_2026: DataJson,
    output_path: Path,
) -> Path:
    """14: 2026 genre Top-50 concentration vs full field + 2025->2026 YoY genre shifts."""
    _apply_clean_rc()
    r26 = rank_songs(payload_2026)
    top50_ids = {rs.song.id for rs in r26[:50]}

    g26_all: Counter[str] = Counter()
    g26_t50: Counter[str] = Counter()
    g25_all: Counter[str] = Counter()

    for s in payload_2026.songs:
        for g in split_song_genres(s.genres):
            g26_all[g] += 1
            if s.id in top50_ids:
                g26_t50[g] += 1
    for s in payload_2025.songs:
        for g in split_song_genres(s.genres):
            g25_all[g] += 1

    fig, (ax_over, ax_yoy) = plt.subplots(
        1, 2, figsize=(14.4, 6.8), gridspec_kw={"width_ratios": [1.15, 1.0], "wspace": 0.30}
    )

    # Panel A: Top 14 genres in 2026 (% of all 1,160 songs vs % of Consensus Top 50)
    top_g = [g for g, _ in g26_all.most_common(14)][::-1]
    yg = np.arange(len(top_g))
    h = 0.37
    p_all = [100.0 * g26_all[g] / len(payload_2026.songs) for g in top_g]
    p_t50 = [100.0 * g26_t50[g] / 50.0 for g in top_g]

    ax_over.barh(yg - h / 2, p_all, height=h, color="#94a3b8", label="All 1,160 Cited Songs (%)")
    ax_over.barh(yg + h / 2, p_t50, height=h, color="#2563eb", label="Consensus Top 50 (%)")

    for i, (g, pa, pt) in enumerate(zip(top_g, p_all, p_t50)):
        ratio = pt / pa if pa > 0 else 0.0
        if ratio >= 1.5:
            ax_over.text(max(pa, pt) + 0.5, i, f"{ratio:.1f}× Top-50 punch", va="center", fontsize=7.6, fontweight="bold", color="#1d4ed8")
        elif pt == 0:
            ax_over.text(pa + 0.5, i, "0 in Top 50", va="center", fontsize=7.5, color="#64748b")

    ax_over.set_yticks(yg)
    ax_over.set_yticklabels([f"{g} ({g26_all[g]})" for g in top_g], fontsize=8.5, fontweight="bold")
    ax_over.set_xlim(0, 31)
    ax_over.set_xlabel("% of Songs Carrying Genre Tag")
    ax_over.set_title("A. 2026 Genre Share: Full Long Tail vs. Consensus Top 50", fontsize=11.3)
    ax_over.grid(axis="x", color="#f1f5f9", linewidth=0.8)
    ax_over.legend(loc="lower right", fontsize=8.2, frameon=True, facecolor="#ffffff")

    # Panel B: YoY Genre Delta (2025 -> 2026 percentage-point change)
    deltas = []
    for g in set(g26_all) | set(g25_all):
        if g26_all[g] >= 15 or g25_all[g] >= 15:
            p26 = 100.0 * g26_all[g] / len(payload_2026.songs)
            p25 = 100.0 * g25_all[g] / len(payload_2025.songs)
            deltas.append((p26 - p25, g, p25, p26))
    deltas.sort()
    shown = deltas[:6] + deltas[-6:]
    yd = np.arange(len(shown))
    d_vals = [d[0] for d in shown]
    d_cols = ["#0d9488" if v >= 0 else "#ea580c" for v in d_vals]

    ax_yoy.barh(yd, d_vals, height=0.66, color=d_cols, alpha=0.9)
    ax_yoy.axvline(0, color="#475569", linewidth=1.0)
    for i, (dv, _, p25, p26) in enumerate(shown):
        xpos = dv + (0.08 if dv >= 0 else -0.08)
        ha = "left" if dv >= 0 else "right"
        ax_yoy.text(xpos, i, f"{dv:+.1f}pp ({p25:.1f}%-> {p26:.1f}%)", va="center", ha=ha, fontsize=7.6, color="#1e293b")

    ax_yoy.set_yticks(yd)
    ax_yoy.set_yticklabels([d[1] for d in shown], fontsize=8.5, fontweight="bold")
    ax_yoy.set_xlim(-5.2, 4.1)
    ax_yoy.set_xlabel("Percentage-Point Change in Song Share (2025 -> 2026)")
    ax_yoy.set_title("B. Biggest Year-Over-Year Genre Shifts (2025 -> 2026)", fontsize=11.3)
    ax_yoy.grid(axis="x", color="#f1f5f9", linewidth=0.8)

    fig.suptitle(
        "2026 Genre Landscape: Hyperpop & Pop Consensus Punch vs. Year-Over-Year Shifts",
        fontsize=13.5,
        fontweight="bold",
        y=0.98,
        color="#0f172a",
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return output_path


def plot_platform_coverage_and_durations(
    payload_2025: DataJson,
    payload_2026: DataJson,
    meta_2026_df: pd.DataFrame,
    output_path: Path,
) -> Path:
    """15: Platform availability (Spotify/Apple/YTM/Video/Bandcamp) + publication Bandcamp & track runtime."""
    _apply_clean_rc()
    fig, (ax_plat, ax_bc, ax_dur) = plt.subplots(
        1, 3, figsize=(16.8, 6.5), gridspec_kw={"width_ratios": [1.0, 1.05, 1.05], "wspace": 0.42}
    )

    # Panel A: Overall Platform Coverage (2026 vs 2025)
    def _cov(p: DataJson) -> list[float]:
        n = len(p.songs)
        off_sp = [s for s in p.songs if not s.media.spotify]
        return [
            100.0 * sum(1 for s in p.songs if s.media.youtube and (s.media.youtube.video_id or s.media.youtube.music_id)) / n,
            100.0 * sum(1 for s in p.songs if s.media.apple) / n,
            100.0 * sum(1 for s in p.songs if s.media.spotify) / n,
            100.0 * sum(1 for s in p.songs if s.media.youtube and s.media.youtube.music_id) / n,
            100.0 * sum(1 for s in p.songs if s.media.youtube and s.media.youtube.video_id) / n,
            100.0 * sum(1 for s in p.songs if s.media.bandcamp) / n,
            100.0 * sum(1 for s in off_sp if s.media.bandcamp) / max(1, len(off_sp)),
        ]

    plat_labels = [
        "YouTube (Any)",
        "Apple Music",
        "Spotify",
        "YTM Studio Audio",
        "Official Music Video",
        "Bandcamp (All Songs)",
        "Bandcamp (Off-Spotify)",
    ][::-1]
    c26 = _cov(payload_2026)[::-1]
    c25 = _cov(payload_2025)[::-1]
    yp = np.arange(len(plat_labels))
    h = 0.36
    ax_plat.barh(yp + h / 2, c26, height=h, color="#2563eb", label="2026 (1,160 songs)")
    ax_plat.barh(yp - h / 2, c25, height=h, color="#94a3b8", label="2025 (882 songs)")
    for i, v in enumerate(c26):
        ax_plat.text(v + 1.0, i + h / 2, f"{v:.1f}%", va="center", fontsize=7.6, fontweight="bold", color="#1e3a8a")

    ax_plat.set_yticks(yp)
    ax_plat.set_yticklabels(plat_labels, fontsize=8.3, fontweight="bold")
    ax_plat.set_xlim(0, 114)
    ax_plat.set_ylim(-1.35, len(plat_labels) - 0.3)
    ax_plat.set_xlabel("% of Cited Songs Available")
    ax_plat.set_title("A. Multi-Platform Availability", fontsize=11.2)
    ax_plat.grid(axis="x", color="#f1f5f9", linewidth=0.8)
    ax_plat.legend(loc="lower right", fontsize=7.8, frameon=True, facecolor="#ffffff")

    # Panel B: Bandcamp vs Official Video coverage across notable publications
    pub_stats = []
    for sk, scfg in payload_2026.config.sources.items():
        sl = [s for s in payload_2026.songs if any(c.name == sk for c in s.sources)]
        n = len(sl)
        bc = 100.0 * sum(1 for s in sl if s.media.bandcamp) / n
        vid = 100.0 * sum(1 for s in sl if s.media.youtube and s.media.youtube.video_id) / n
        pub_stats.append((bc, vid, sk, scfg.cluster))
    pub_stats.sort(key=lambda r: r[0])
    sel_pubs = pub_stats[:5] + pub_stats[-9:]
    yb = np.arange(len(sel_pubs))
    ax_bc.barh(yb + h / 2, [r[0] for r in sel_pubs], height=h, color="#0d9488", label="Bandcamp %")
    ax_bc.barh(yb - h / 2, [r[1] for r in sel_pubs], height=h, color="#ea580c", alpha=0.82, label="Official YT Video %")
    ax_bc.set_yticks(yb)
    ax_bc.set_yticklabels([r[2] for r in sel_pubs], fontsize=8.2, fontweight="bold")
    for tick, r in zip(ax_bc.get_yticklabels(), sel_pubs):
        tick.set_color(CLUSTER_COLORS.get(r[3], FALLBACK_COLOR))
    ax_bc.set_xlim(0, 108)
    ax_bc.set_ylim(-1.7, len(sel_pubs) - 0.3)
    ax_bc.set_xlabel("% of Publication's Ballot")
    ax_bc.set_title("B. Bandcamp vs. Official Video by List", fontsize=11.2)
    ax_bc.grid(axis="x", color="#f1f5f9", linewidth=0.8)
    ax_bc.legend(loc="lower right", fontsize=7.8, frameon=True, facecolor="#ffffff")

    # Panel C: Median Song Length by Publication (Shortest 7 vs Longest 7)
    dur_map: dict[str, float] = {}
    if "duration_sec" in meta_2026_df.columns and "id" in meta_2026_df.columns:
        for _, r in meta_2026_df.iterrows():
            raw_sec = r.get("duration_sec")
            if raw_sec is None or pd.isna(raw_sec) or str(raw_sec).strip() == "":
                continue
            try:
                sec_val = float(raw_sec)
                if math.isfinite(sec_val) and sec_val > 0:
                    dur_map[str(r["id"])] = sec_val
            except (TypeError, ValueError):
                continue
    overall_med = statistics.median(dur_map.values()) if dur_map else 0.0
    pub_durs = []
    for sk, scfg in payload_2026.config.sources.items():
        ds = [dur_map[s.id] for s in payload_2026.songs if s.id in dur_map and any(c.name == sk for c in s.sources)]
        if ds:
            pub_durs.append((statistics.median(ds), sk, scfg.cluster))
    pub_durs.sort()
    sel_durs = pub_durs[:7] + pub_durs[-7:]
    yd = np.arange(len(sel_durs))
    d_cols = [CLUSTER_COLORS.get(r[2], FALLBACK_COLOR) for r in sel_durs]
    ax_dur.barh(yd, [r[0] / 60.0 for r in sel_durs], height=0.64, color=d_cols, alpha=0.88)
    ax_dur.axvline(overall_med / 60.0, color="#0f172a", linestyle="--", linewidth=1.1, label=f"2026 Median ({int(overall_med//60)}:{int(overall_med%60):02d})")
    for i, (sec, _, _) in enumerate(sel_durs):
        ax_dur.text(sec / 60.0 + 0.06, i, f"{int(sec//60)}:{int(sec%60):02d}", va="center", fontsize=7.7, color="#1e293b")

    ax_dur.set_yticks(yd)
    ax_dur.set_yticklabels([r[1] for r in sel_durs], fontsize=8.2, fontweight="bold")
    for tick, r in zip(ax_dur.get_yticklabels(), sel_durs):
        tick.set_color(CLUSTER_COLORS.get(r[2], FALLBACK_COLOR))
    ax_dur.set_xlim(0, 6.0)
    ax_dur.set_xlabel("Median Song Duration (Minutes)")
    ax_dur.set_title("C. Song Length Split: Rap vs. Club/Indie", fontsize=11.2)
    ax_dur.grid(axis="x", color="#f1f5f9", linewidth=0.8)
    ax_dur.legend(loc="lower right", fontsize=7.8, frameon=True, facecolor="#ffffff")

    fig.suptitle(
        "Streaming vs. Bandcamp Ecosystem & Track Runtime Divides (2026)",
        fontsize=13.5,
        fontweight="bold",
        y=0.98,
        color="#0f172a",
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, format="svg", bbox_inches="tight")
    plt.close(fig)
    return output_path


def write_artists_markdown(payload: DataJson, output_path: Path) -> Path:
    """Write full 2026 artist leaderboard Markdown table matching 2025's ARTISTS.md convention."""
    r_cons = rank_songs(payload)
    r_boost = rank_songs(payload, artist_boost=True)
    cons_map = {rs.song.id: rs for rs in r_cons}
    boost_map = {rs.song.id: rs for rs in r_boost}

    by_artist: dict[str, list[Song]] = defaultdict(list)
    for s in payload.songs:
        by_artist[artist_group_key(s)].append(s)

    records: list[dict[str, Any]] = []
    for sl in by_artist.values():
        sorted_sl = sorted(sl, key=lambda s: (-s.list_count, cons_map[s.id].rank))
        lead = min(sl, key=lambda s: cons_map[s.id].rank)
        best_pub_rank: dict[str, float] = {}
        best_pub_disp: dict[str, str] = {}
        for s in sl:
            for c in s.sources:
                cfg = payload.config.sources[c.name]
                eff = float(cfg.shadow_rank) if c.uses_shadow_rank else float(c.rank or 1)
                if c.name not in best_pub_rank or eff < best_pub_rank[c.name]:
                    best_pub_rank[c.name] = eff
                    if c.uses_shadow_rank:
                        best_pub_disp[c.name] = f"{c.name}#{round(eff)}*"
                    else:
                        best_pub_disp[c.name] = f"{c.name}#{c.rank}"

        min_list_rank = min(best_pub_rank.values())
        min_rank_str = f"{int(min_list_rank)}" if float(min_list_rank).is_integer() else f"{min_list_rank:.1f}"
        songs_str = " · ".join(f"{_escape_md_pipe(s.name)} [{s.list_count}]" for s in sorted_sl)
        sources_sorted = sorted(best_pub_rank.keys(), key=lambda k: (best_pub_rank[k], k))
        sources_str = " · ".join(_escape_md_pipe(best_pub_disp[k]) for k in sources_sorted)

        records.append(
            {
                "artist": _primary_artist_display(sl),
                "best_cons_rank": cons_map[lead.id].rank,
                "best_boost_rank": boost_map[lead.id].rank,
                "min_rank_val": min_list_rank,
                "min_rank_str": min_rank_str,
                "pub_count": len(best_pub_rank),
                "song_count": len(sl),
                "cite_count": sum(s.list_count for s in sl),
                "tot_raw": sum(cons_map[s.id].raw_score for s in sl),
                "songs_str": songs_str,
                "sources_str": sources_str,
            }
        )

    records.sort(
        key=lambda r: (
            -r["pub_count"],
            -r["cite_count"],
            r["min_rank_val"],
            r["best_cons_rank"],
            r["artist"].lower(),
        )
    )

    lines = [
        f"# {payload.year} Artists Leaderboard ({len(records):,} Primary Artists)",
        "",
        f"All **{len(records):,}** canonical primary artists cited across the **{len(payload.config.sources)}** {payload.year} critic lists (**{len(payload.songs):,}** unique songs, **{sum(s.list_count for s in payload.songs):,}** total citations).",
        "",
        "- **best consensus rank**: Highest single-song rank under default Consensus (`C = 25`), with `+Acclaim` boost rank in parentheses when different.",
        "- **min list rank**: Best (lowest) placement on any individual critic list (`*` denotes an unranked or bundled shadow rank).",
        "- **songs list**: Every cited song by this primary artist with its `[list_count]`.",
        "- **sources list**: Every publication citing at least one song by this artist, ordered by best placement.",
        "",
        "| artist name | best consensus rank | min list rank | artist publication count | artist unique song count | artist total song citation count | songs list | sources list |",
        "|:---|---:|---:|---:|---:|---:|:---|:---|",
    ]
    for r in records:
        cr = (
            f"#{r['best_cons_rank']} (+Acclaim #{r['best_boost_rank']})"
            if r["best_boost_rank"] != r["best_cons_rank"] and r["song_count"] > 1
            else f"#{r['best_cons_rank']}"
        )
        lines.append(
            f"| {_escape_md_pipe(r['artist'])} | {cr} | {r['min_rank_str']} | {r['pub_count']} | {r['song_count']} | {r['cite_count']} | {r['songs_str']} | {r['sources_str']} |"
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return output_path


def write_exclusive_songs_markdown(payload: DataJson, output_path: Path) -> Path:
    """Write full per-source 1-list exclusive songs reference Markdown matching 2025's EXCLUSIVE_SONGS.md."""
    ranked = rank_songs(payload)
    rank_map = {rs.song.id: rs for rs in ranked}

    total_excl = sum(1 for s in payload.songs if s.list_count == 1)
    lines = [
        f"# {payload.year} Exclusive Songs by Publication ({total_excl:,} of {len(payload.songs):,} Songs)",
        "",
        f"Songs cited by **only one publication** across all **{len(payload.config.sources)}** {payload.year} lists (`{total_excl:,} / {len(payload.songs):,}` songs, `{100.0 * total_excl / len(payload.songs):.1f}%`).",
        "",
    ]

    for sk in sorted(payload.config.sources.keys(), key=lambda k: (payload.config.sources[k].full_name or k).lower()):
        scfg = payload.config.sources[sk]
        disp_name = scfg.full_name or sk
        src_songs = [s for s in payload.songs if any(c.name == sk for c in s.sources)]
        excl_songs = sorted(
            [s for s in src_songs if s.list_count == 1],
            key=lambda s: rank_map[s.id].rank,
        )
        n_tot = len(src_songs)
        n_excl = len(excl_songs)
        n_shared = n_tot - n_excl

        lines.extend(
            [
                f"## {disp_name} (`{sk}`)",
                "",
                f"- **Category**: {scfg.cluster} (`weight = {scfg.weight:.2f}`)",
                f"- **Total songs**: {n_tot}",
                f"- **Shared with other lists**: {n_shared} ({100.0 * n_shared / max(1, n_tot):.1f}%)",
                f"- **Exclusive to {sk}**: {n_excl} ({100.0 * n_excl / max(1, n_tot):.1f}%)",
                "",
            ]
        )
        if excl_songs:
            lines.extend(
                [
                    "| consensus rank | list placement | artist | song | genres |",
                    "|---:|:---|:---|:---|:---|",
                ]
            )
            for s in excl_songs:
                c = s.sources[0]
                plc = (
                    f"Unranked ({scfg.shadow_rank:g})"
                    if c.uses_shadow_rank
                    else f"#{c.rank}"
                )
                lines.append(
                    f"| #{rank_map[s.id].rank} | {plc} | {_escape_md_pipe(s.artist)} | {_escape_md_pipe(s.name)} | {_escape_md_pipe(s.genres or '')} |"
                )
            lines.append("")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return output_path


def build_cross_year_sidecar(
    prior_payload: DataJson,
    current_payload: DataJson,
    output_path: Path,
) -> Path:
    """Build compact <1.5 KB sidecar of non-overlapping prior-year citations for cross-year split songs."""
    def _base_key(artist: str, name: str) -> tuple[str, str]:
        a = re.split(r"\s+(?:&|feat\.|featuring|with|\+|and|,)\s+", artist.lower())[0].strip()
        t = re.split(r"\s*(?:\(|\[|\+|-\s*feat)", name.lower())[0].strip()
        return (a, re.sub(r"[^a-z0-9]+", "", t))

    def _canonical_source_key(src_name: str) -> str:
        if src_name.startswith("NPR Top "):
            return "NPR"
        return src_name

    prior_by_id: dict[str, Song] = {s.id: s for s in prior_payload.songs}
    prior_by_base: dict[tuple[str, str], list[Song]] = defaultdict(list)
    for s in prior_payload.songs:
        prior_by_base[_base_key(s.artist, s.name)].append(s)

    r_curr = rank_songs(current_payload)
    curr_rank_map = {rs.song.id: rs for rs in r_curr}

    splits: list[tuple[float, CrossYearSongSplit]] = []
    for s_curr in current_payload.songs:
        matched_prior: dict[str, Song] = {}
        if s_curr.id in prior_by_id:
            matched_prior[s_curr.id] = prior_by_id[s_curr.id]
        for cand in prior_by_base.get(_base_key(s_curr.artist, s_curr.name), []):
            matched_prior[cand.id] = cand
        if not matched_prior:
            continue

        curr_sources = {_canonical_source_key(c.name) for c in s_curr.sources}
        best_prior_by_src: dict[str, CrossYearCitation] = {}

        for s_prev in matched_prior.values():
            for cit in s_prev.sources:
                canon_src = _canonical_source_key(cit.name)
                if canon_src in curr_sources:
                    continue
                prev_cfg = prior_payload.config.sources.get(cit.name)
                if prev_cfg is None:
                    continue
                eff_rank = (
                    float(prev_cfg.shadow_rank or prev_cfg.song_count)
                    if cit.uses_shadow_rank
                    else float(cit.rank or 1)
                )
                weight = (
                    float(current_payload.config.sources[canon_src].weight)
                    if canon_src in current_payload.config.sources
                    else float(prev_cfg.weight)
                )
                if weight <= 0.0:
                    continue

                if cit.uses_shadow_rank:
                    badge = (
                        cit.name
                        if "Top " in cit.name
                        else f"{canon_src} Top {prev_cfg.song_count}"
                    )
                else:
                    r_disp = int(eff_rank) if eff_rank.is_integer() else eff_rank
                    badge = f"{canon_src} #{r_disp}"

                existing = best_prior_by_src.get(canon_src)
                if existing is None or eff_rank < existing.effective_rank:
                    best_prior_by_src[canon_src] = CrossYearCitation(
                        source_key=canon_src,
                        effective_rank=round(eff_rank, 2),
                        weight=round(weight, 4),
                        badge=badge,
                    )

        if not best_prior_by_src:
            continue

        ordered_cits = sorted(
            best_prior_by_src.values(),
            key=lambda c: (-c.weight * curve_weight(c.effective_rank, 25.0), c.effective_rank, c.source_key),
        )
        comb_raw = curr_rank_map[s_curr.id].raw_score + sum(
            c.weight * curve_weight(c.effective_rank, 25.0) for c in ordered_cits
        )
        splits.append(
            (
                -comb_raw,
                CrossYearSongSplit(song_id=s_curr.id, prior_citations=ordered_cits),
            )
        )

    splits.sort(key=lambda pair: (pair[0], pair[1].song_id))
    sidecar = CrossYearJson(
        year=current_payload.year,
        prior_year=prior_payload.year,
        songs=[item for _, item in splits],
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(sidecar.model_dump(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return output_path


def build_all_2026_year_in_data_assets(repo_root: Path) -> dict[str, Path]:
    """Generate all 2026 Year in Data SVGs, 3D HTML mirror, CSV summaries, and reference Markdown files."""
    p26 = DataJson.model_validate_json((repo_root / "site/data/2026/data.json").read_text(encoding="utf-8"))
    p25 = DataJson.model_validate_json((repo_root / "site/data/2025/data.json").read_text(encoding="utf-8"))

    year_dir = repo_root / "years/2026"
    analysis_dir = year_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)

    meta_csv = analysis_dir / "song_release_and_duration_summary.csv"
    meta_df = load_or_build_song_metadata_df(p26, year_dir=year_dir, summary_csv_path=meta_csv)

    matrices_26 = compute_overlap_matrices(p26)
    coords_2d, var_2d = compute_publication_taste_coords(p26, matrices_26)
    coords_nd, var_nd = compute_publication_taste_coords_nd(p26, matrices_26, n_dims=5)
    scorecard_df = compute_source_power_scorecard(p26)
    cluster_summary_df = compute_cluster_power_summary(scorecard_df)
    cluster_audit_df = audit_editorial_clusters(p26, matrices_26)
    split_half_df = evaluate_curve_split_half(p26, n_trials=300, seed=2026)
    comparison_df = compare_consensus_vs_conviction(p26)

    # Save fresh Stage 5 CSVs aligned with current data.json weights
    scorecard_df.to_csv(analysis_dir / "source_voting_power_scorecard.csv", index=False)
    cluster_summary_df.to_csv(analysis_dir / "cluster_power_summary.csv", index=False)
    cluster_audit_df.to_csv(analysis_dir / "editorial_cluster_audit.csv", index=False)
    split_half_df.to_csv(analysis_dir / "curve_split_half_calibration.csv", index=False)
    comparison_df.to_csv(analysis_dir / "consensus_vs_conviction_top50.csv", index=False)

    stage5_plots = generate_all_stage5_plots(
        payload=p26,
        matrices=matrices_26,
        coords_df=coords_2d,
        var_explained=var_2d,
        scorecard_df=scorecard_df,
        cluster_summary_df=cluster_summary_df,
        split_half_df=split_half_df,
        comparison_df=comparison_df,
        output_dir=analysis_dir,
    )
    svg_3d_path = plot_publication_taste_3d_views(
        coords_nd,
        var_nd,
        analysis_dir / "06_publication_taste_3d_views.svg",
        year=p26.year,
    )

    # Refresh interactive 3D HTML in years/2026/analysis/ and mirror to site/analysis/2026/
    html_repo_path = analysis_dir / "06_publication_taste_space_3d.html"
    write_interactive_taste_space_3d_html(
        payload=p26,
        matrices=matrices_26,
        coords_df=coords_nd,
        var_explained_nd=var_nd,
        output_path=html_repo_path,
    )
    html_site_path = repo_root / "site/analysis/2026/taste-space-3d.html"
    html_site_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(html_repo_path, html_site_path)

    outputs: dict[str, Path] = {
        **stage5_plots,
        "05a_scatter": plot_consensus_vs_conviction_scatter_standalone(
            comparison_df,
            analysis_dir / "05a_consensus_vs_conviction_scatter.svg",
            year=p26.year,
        ),
        "05b_dumbbell": plot_consensus_vs_conviction_dumbbell_standalone(
            comparison_df,
            analysis_dir / "05b_consensus_vs_conviction_dumbbell.svg",
            year=p26.year,
        ),
        "06_3d_svg": svg_3d_path,
        "meta_csv": meta_csv,
        "html_repo": html_repo_path,
        "html_site": html_site_path,
        "07_funnel_step": plot_citation_distribution_and_step_ladder(
            p26, p25, analysis_dir / "07_citation_distribution_and_step_ladder.svg"
        ),
        "08_exclusivity": plot_song_vs_artist_exclusivity_by_source(
            p26, analysis_dir / "08_song_vs_artist_exclusivity_by_source.svg"
        ),
        "09_artists_boost": plot_multi_track_artists_and_acclaim_boost(
            p26, analysis_dir / "09_multi_track_artists_and_acclaim_boost.svg"
        ),
        "10_artist_churn": plot_artist_churn_2025_to_2026(
            p25, p26, analysis_dir / "10_artist_churn_2025_to_2026.svg"
        ),
        "11_song_vs_artist_overlap": plot_song_vs_artist_overlap_matrices(
            p26, matrices_26, analysis_dir / "11_song_vs_artist_overlap_matrices.svg"
        ),
        "12_category_crossover": plot_category_crossover_top15(
            p26, analysis_dir / "12_category_crossover_top15.svg"
        ),
        "13_calendar_split": plot_calendar_split_and_seasonality(
            p25, p26, meta_df, analysis_dir / "13_calendar_split_and_seasonality.svg"
        ),
        "14_genres": plot_genre_landscape_and_yoy_shifts(
            p25, p26, analysis_dir / "14_genre_landscape_and_yoy_shifts.svg"
        ),
        "15_platforms_durations": plot_platform_coverage_and_durations(
            p25, p26, meta_df, analysis_dir / "15_platform_coverage_and_durations.svg"
        ),
        "artists_md": write_artists_markdown(p26, year_dir / "ARTISTS.md"),
        "exclusive_songs_md": write_exclusive_songs_markdown(p26, year_dir / "EXCLUSIVE_SONGS.md"),
        "cross_year_json": build_cross_year_sidecar(
            p25, p26, repo_root / "site/data/2026/cross_year.json"
        ),
    }
    return outputs
