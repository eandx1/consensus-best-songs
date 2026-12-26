"""Monte Carlo split-half curve stability, Consensus-vs.-Conviction movers, and weight what-if tests."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np
import pandas as pd

from consensus_songs.ranking import (
    CONVICTION_CURVE_POSITION,
    DEFAULT_CURVE_POSITION,
    curve_weight,
    rank_songs,
)
from consensus_songs.schema import DataJson


def rbo_at_k(list_a: list[str], list_b: list[str], k: int = 25, p: float = 0.92) -> float:
    """Finite-horizon normalized Rank-Biased Overlap on ``[0, 1]``."""
    depth = min(k, len(list_a), len(list_b))
    if depth <= 0:
        return 0.0
    seen_a: set[str] = set()
    seen_b: set[str] = set()
    weighted_sum = 0.0
    norm_sum = 0.0
    w = 1.0
    for d in range(1, depth + 1):
        seen_a.add(list_a[d - 1])
        seen_b.add(list_b[d - 1])
        weighted_sum += w * (len(seen_a & seen_b) / float(d))
        norm_sum += w
        w *= p
    return weighted_sum / norm_sum if norm_sum > 0.0 else 0.0


def evaluate_curve_split_half(
    payload: DataJson,
    *,
    curve_grid: list[float] | None = None,
    n_trials: int = 300,
    seed: int = 2026,
) -> pd.DataFrame:
    """Run Monte Carlo publication split-half reliability across ``curve_position in [0, 100]``.

    Randomly partitions the active publications into two disjoint halves (e.g. 14 vs. 14) ``n_trials``
    times and measures how consistently the two independent sets of critics recover the same Top-10
    and Top-25 songs at each curve position ``t``, alongside full-dataset 1-list outlier infiltration.
    """
    if curve_grid is None:
        curve_grid = [float(x) for x in range(0, 105, 5)]

    active_src_keys = [k for k, cfg in payload.config.sources.items() if cfg.weight > 0.0]
    n_src = len(active_src_keys)
    src_idx = {k: i for i, k in enumerate(active_src_keys)}
    src_weights = np.array([payload.config.sources[k].weight for k in active_src_keys], dtype=np.float64)

    n_songs = len(payload.songs)
    song_ids = [s.id for s in payload.songs]

    # Precompute effective rank matrix (nan where absent)
    eff_ranks = np.full((n_songs, n_src), np.nan, dtype=np.float64)
    for i, song in enumerate(payload.songs):
        for cit in song.sources:
            j = src_idx.get(cit.name)
            if j is None:
                continue
            cfg = payload.config.sources[cit.name]
            r = float(cfg.shadow_rank) if cit.uses_shadow_rank else float(cit.rank or 1)
            eff_ranks[i, j] = r

    present_mask = ~np.isnan(eff_ranks)

    # Pre-sample split-half partitions once so every t is evaluated on the exact same random splits
    rng = np.random.default_rng(seed)
    half_size = n_src // 2
    splits_a: list[np.ndarray] = []
    splits_b: list[np.ndarray] = []
    if half_size >= 1:
        for _ in range(n_trials):
            perm = rng.permutation(n_src)
            splits_a.append(perm[:half_size])
            splits_b.append(perm[half_size : 2 * half_size])

    baseline_ranked = rank_songs(payload, curve_position=DEFAULT_CURVE_POSITION)
    baseline_ids = [r.song.id for r in baseline_ranked]
    baseline_top25 = set(baseline_ids[:25])

    rows: list[dict[str, Any]] = []
    for t in curve_grid:
        # Build weighted contribution matrix W_mat (n_songs x n_src)
        contrib_mat = np.zeros((n_songs, n_src), dtype=np.float64)
        ii, jj = np.where(present_mask)
        for row_i, col_j in zip(ii, jj):
            contrib_mat[row_i, col_j] = src_weights[col_j] * curve_weight(float(eff_ranks[row_i, col_j]), t)

        top10_overlaps: list[float] = []
        top25_overlaps: list[float] = []
        rbo25_scores: list[float] = []

        for idx_a, idx_b in zip(splits_a, splits_b):
            scores_a = contrib_mat[:, idx_a].sum(axis=1)
            scores_b = contrib_mat[:, idx_b].sum(axis=1)

            valid_a = np.where(scores_a > 0.0)[0]
            valid_b = np.where(scores_b > 0.0)[0]
            if len(valid_a) == 0 or len(valid_b) == 0:
                continue

            # Sort descending by score (tie-break by active citations in half, then song index)
            cits_a = present_mask[valid_a][:, idx_a].sum(axis=1)
            cits_b = present_mask[valid_b][:, idx_b].sum(axis=1)

            order_a = valid_a[np.lexsort((valid_a, -cits_a, -np.round(scores_a[valid_a] * 1e8)))]
            order_b = valid_b[np.lexsort((valid_b, -cits_b, -np.round(scores_b[valid_b] * 1e8)))]

            list_a = [song_ids[int(k)] for k in order_a[:25]]
            list_b = [song_ids[int(k)] for k in order_b[:25]]

            k10 = min(10, len(list_a), len(list_b))
            k25 = min(25, len(list_a), len(list_b))
            if k10 > 0:
                top10_overlaps.append(len(set(list_a[:k10]) & set(list_b[:k10])) / float(k10))
            if k25 > 0:
                top25_overlaps.append(len(set(list_a[:k25]) & set(list_b[:k25])) / float(k25))
                rbo25_scores.append(rbo_at_k(list_a, list_b, k=k25, p=0.92))

        full_ranked = rank_songs(payload, curve_position=t)
        full_ids = [r.song.id for r in full_ranked]
        top25_full = full_ranked[:25]
        top50_full = full_ranked[:50]

        rows.append(
            {
                "curve_position": float(t),
                "rank2_pct_of_rank1": 100.0 * curve_weight(2.0, t),
                "rank10_pct_of_rank1": 100.0 * curve_weight(10.0, t),
                "rank25_pct_of_rank1": 100.0 * curve_weight(25.0, t),
                "rank50_pct_of_rank1": 100.0 * curve_weight(50.0, t),
                "split_half_top10_overlap_mean": float(np.mean(top10_overlaps)) if top10_overlaps else 0.0,
                "split_half_top10_overlap_sd": float(np.std(top10_overlaps)) if top10_overlaps else 0.0,
                "split_half_top25_overlap_mean": float(np.mean(top25_overlaps)) if top25_overlaps else 0.0,
                "split_half_top25_overlap_sd": float(np.std(top25_overlaps)) if top25_overlaps else 0.0,
                "split_half_rbo25_mean": float(np.mean(rbo25_scores)) if rbo25_scores else 0.0,
                "split_half_rbo25_sd": float(np.std(rbo25_scores)) if rbo25_scores else 0.0,
                "single_list_in_top25": sum(1 for r in top25_full if r.active_list_count == 1),
                "two_or_fewer_lists_in_top25": sum(1 for r in top25_full if r.active_list_count <= 2),
                "single_list_in_top50": sum(1 for r in top50_full if r.active_list_count == 1),
                "two_or_fewer_lists_in_top50": sum(1 for r in top50_full if r.active_list_count <= 2),
                "mean_list_count_top25": float(np.mean([r.active_list_count for r in top25_full])) if top25_full else 0.0,
                "rbo25_vs_consensus_t30": rbo_at_k(baseline_ids, full_ids, k=25, p=0.92),
                "top25_overlap_vs_consensus_t30": (
                    len(baseline_top25 & set(full_ids[:25])) / float(min(25, len(full_ids)))
                    if full_ids
                    else 0.0
                ),
            }
        )

    return pd.DataFrame(rows)


def compare_consensus_vs_conviction(payload: DataJson) -> pd.DataFrame:
    """Compare every song's rank and score between Consensus (``t=30``) and Conviction (``t=75``)."""
    cons = rank_songs(payload, curve_position=DEFAULT_CURVE_POSITION)
    conv = rank_songs(payload, curve_position=CONVICTION_CURVE_POSITION)

    conv_by_id = {r.song.id: r for r in conv}
    rows: list[dict[str, Any]] = []
    for r_cons in cons:
        r_conv = conv_by_id[r_cons.song.id]
        delta = r_cons.rank - r_conv.rank  # positive => rises under Conviction

        num1_count = sum(
            1 for d in r_cons.source_details if not d.filtered and not d.uses_shadow_rank and d.rank == 1.0
        )
        top5_count = sum(
            1 for d in r_cons.source_details if not d.filtered and d.rank <= 5.0
        )

        if r_cons.rank <= 25 and r_conv.rank <= 25:
            archetype = "Dual Top-25 Leader"
        elif r_cons.rank <= 50 and delta <= -15:
            archetype = "Broad Consensus Pillar"
        elif r_conv.rank <= 50 and delta >= 15:
            archetype = "Conviction Passion Riser"
        else:
            archetype = "Steady"

        rows.append(
            {
                "id": r_cons.song.id,
                "artist": r_cons.song.artist,
                "name": r_cons.song.name,
                "genres": r_cons.song.genres,
                "list_count": r_cons.active_list_count,
                "min_rank": r_cons.min_rank,
                "num1_count": num1_count,
                "top5_count": top5_count,
                "rank_consensus": r_cons.rank,
                "rank_conviction": r_conv.rank,
                "rank_delta_to_conviction": delta,
                "raw_score_consensus": r_cons.raw_score,
                "norm_score_consensus": r_cons.normalized_score,
                "raw_score_conviction": r_conv.raw_score,
                "norm_score_conviction": r_conv.normalized_score,
                "archetype": archetype,
                "top_sources": " · ".join(
                    f"{d.name}{'~' if d.uses_shadow_rank else '#'}{d.rank:g}"
                    for d in r_cons.source_details[:6]
                    if not d.filtered
                ),
            }
        )
    return pd.DataFrame(rows)


def simulate_weight_scenario(
    payload: DataJson,
    weight_overrides: Mapping[str, float],
    *,
    scenario_name: str = "Scenario",
) -> dict[str, Any]:
    """Compare an alternative source-weight configuration against default weights."""
    base_30 = rank_songs(payload, curve_position=DEFAULT_CURVE_POSITION)
    alt_30 = rank_songs(payload, curve_position=DEFAULT_CURVE_POSITION, source_weights=weight_overrides)

    base_75 = rank_songs(payload, curve_position=CONVICTION_CURVE_POSITION)
    alt_75 = rank_songs(payload, curve_position=CONVICTION_CURVE_POSITION, source_weights=weight_overrides)

    base_ids_30 = [r.song.id for r in base_30]
    alt_ids_30 = [r.song.id for r in alt_30]
    base_ids_75 = [r.song.id for r in base_75]
    alt_ids_75 = [r.song.id for r in alt_75]

    base_top25_map = {r.song.id: r for r in base_30}
    alt_top25_map = {r.song.id: r for r in alt_30}

    entering_top25 = [
        f"#{alt_top25_map[sid].rank} {alt_top25_map[sid].song.artist} — {alt_top25_map[sid].song.name} (was #{base_top25_map[sid].rank})"
        for sid in alt_ids_30[:25]
        if sid not in set(base_ids_30[:25])
    ]
    leaving_top25 = [
        f"#{base_top25_map[sid].rank} {base_top25_map[sid].song.artist} — {base_top25_map[sid].song.name} (now #{alt_top25_map[sid].rank if sid in alt_top25_map else 'dropped'})"
        for sid in base_ids_30[:25]
        if sid not in set(alt_ids_30[:25])
    ]

    return {
        "scenario_name": scenario_name,
        "overrides": dict(weight_overrides),
        "rbo25_t30": rbo_at_k(base_ids_30, alt_ids_30, k=25, p=0.92),
        "rbo50_t30": rbo_at_k(base_ids_30, alt_ids_30, k=50, p=0.92),
        "top10_same_count_t30": len(set(base_ids_30[:10]) & set(alt_ids_30[:10])),
        "top25_same_count_t30": len(set(base_ids_30[:25]) & set(alt_ids_30[:25])),
        "rbo25_t75": rbo_at_k(base_ids_75, alt_ids_75, k=25, p=0.92),
        "entering_top25_t30": entering_top25,
        "leaving_top25_t30": leaving_top25,
        "alt_top10_t30": [
            f"#{r.rank} {r.song.artist} — {r.song.name}" for r in alt_30[:10]
        ],
    }
