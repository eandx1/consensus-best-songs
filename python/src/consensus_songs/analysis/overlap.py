"""Song/artist overlap matrices, empirical publication clustering, and voting-power audits."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import fcluster, leaves_list, linkage
from scipy.spatial.distance import squareform

from consensus_songs.ranking import (
    CONVICTION_CURVE_POSITION,
    DEFAULT_CURVE_POSITION,
    curve_weight,
    rank_songs,
)
from consensus_songs.schema import DataJson


def _canonical_artist_key(artist_id: str | None, artist_name: str) -> str:
    if artist_id and artist_id.strip():
        return f"id:{artist_id.strip()}"
    # Fall back to primary artist before featuring/collab splits if no Spotify artist0 ID exists
    return f"name:{artist_name.strip().lower()}"


def _rbo_finite(list_a: list[str], list_b: list[str], k: int = 25, p: float = 0.92) -> float:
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
        agreement = len(seen_a & seen_b) / float(d)
        weighted_sum += w * agreement
        norm_sum += w
        w *= p
    return weighted_sum / norm_sum if norm_sum > 0.0 else 0.0


@dataclass(frozen=True)
class OverlapMatrices:
    """Collection of length-fair pairwise publication similarity matrices (``N_sources x N_sources``)."""

    source_keys: tuple[str, ...]
    song_shared_counts: pd.DataFrame
    song_jaccard: pd.DataFrame
    song_overlap_coeff: pd.DataFrame
    song_curve_cosine: pd.DataFrame
    artist_overlap_coeff: pd.DataFrame
    artist_curve_cosine: pd.DataFrame
    blended_taste_similarity: pd.DataFrame
    linkage_matrix: np.ndarray
    dendrogram_order: tuple[str, ...]


def compute_overlap_matrices(
    payload: DataJson,
    *,
    curve_position: float = DEFAULT_CURVE_POSITION,
    linkage_method: str = "average",
) -> OverlapMatrices:
    """Compute pairwise song-level, artist-level, and blended taste similarity across publications.

    Uses length-fair similarity measures so 10-song lists (e.g. Vulture, AP, EW) are compared fairly
    against 100- and 200-song lists (e.g. Pitchfork, Rolling Stone, Consequence):
    - ``song_curve_cosine`` (40%): L2 cosine similarity of per-song curve weights ``W(r; t)``.
    - ``song_overlap_coeff`` (25%): Szymkiewicz-Simpson ``|A ∩ B| / min(|A|, |B|)`` on songs.
    - ``artist_curve_cosine`` (20%): L2 cosine similarity of per-primary-artist max curve weights.
    - ``artist_overlap_coeff`` (15%): Szymkiewicz-Simpson ``|A ∩ B| / min(|A|, |B|)`` on primary artists.
    """
    src_keys = tuple(payload.config.sources.keys())
    n_src = len(src_keys)
    src_idx = {k: i for i, k in enumerate(src_keys)}

    n_songs = len(payload.songs)
    artist_keys_list: list[str] = []
    artist_idx_map: dict[str, int] = {}
    for song in payload.songs:
        akey = _canonical_artist_key(song.artist_id, song.artist)
        if akey not in artist_idx_map:
            artist_idx_map[akey] = len(artist_keys_list)
            artist_keys_list.append(akey)
    n_artists = len(artist_keys_list)

    song_binary = np.zeros((n_src, n_songs), dtype=np.float64)
    song_curve = np.zeros((n_src, n_songs), dtype=np.float64)
    artist_binary = np.zeros((n_src, n_artists), dtype=np.float64)
    artist_curve = np.zeros((n_src, n_artists), dtype=np.float64)

    for j, song in enumerate(payload.songs):
        a_idx = artist_idx_map[_canonical_artist_key(song.artist_id, song.artist)]
        for cit in song.sources:
            i = src_idx.get(cit.name)
            if i is None:
                continue
            src_cfg = payload.config.sources[cit.name]
            eff_rank = float(src_cfg.shadow_rank) if cit.uses_shadow_rank else float(cit.rank or 1)
            w_val = curve_weight(eff_rank, curve_position)
            song_binary[i, j] = 1.0
            song_curve[i, j] = w_val
            artist_binary[i, a_idx] = 1.0
            if w_val > artist_curve[i, a_idx]:
                artist_curve[i, a_idx] = w_val

    # Shared song counts, Jaccard, and Overlap Coefficient
    shared_songs = song_binary @ song_binary.T
    song_sizes = song_binary.sum(axis=1)
    union_songs = song_sizes[:, None] + song_sizes[None, :] - shared_songs
    min_songs = np.minimum(song_sizes[:, None], song_sizes[None, :])

    jaccard = np.divide(shared_songs, union_songs, out=np.zeros_like(shared_songs), where=union_songs > 0)
    song_ov = np.divide(shared_songs, min_songs, out=np.zeros_like(shared_songs), where=min_songs > 0)

    # Song curve cosine
    song_norms = np.linalg.norm(song_curve, axis=1, keepdims=True)
    song_unit = np.divide(song_curve, song_norms, out=np.zeros_like(song_curve), where=song_norms > 0)
    song_cos = np.clip(song_unit @ song_unit.T, 0.0, 1.0)

    # Artist overlap coefficient and artist curve cosine
    shared_artists = artist_binary @ artist_binary.T
    artist_sizes = artist_binary.sum(axis=1)
    min_artists = np.minimum(artist_sizes[:, None], artist_sizes[None, :])
    artist_ov = np.divide(
        shared_artists, min_artists, out=np.zeros_like(shared_artists), where=min_artists > 0
    )

    artist_norms = np.linalg.norm(artist_curve, axis=1, keepdims=True)
    artist_unit = np.divide(
        artist_curve, artist_norms, out=np.zeros_like(artist_curve), where=artist_norms > 0
    )
    artist_cos = np.clip(artist_unit @ artist_unit.T, 0.0, 1.0)

    blended = (
        0.40 * song_cos
        + 0.25 * song_ov
        + 0.20 * artist_cos
        + 0.15 * artist_ov
    )
    blended = 0.5 * (blended + blended.T)
    np.fill_diagonal(jaccard, 1.0)
    np.fill_diagonal(song_ov, 1.0)
    np.fill_diagonal(song_cos, 1.0)
    np.fill_diagonal(artist_ov, 1.0)
    np.fill_diagonal(artist_cos, 1.0)
    np.fill_diagonal(blended, 1.0)

    if n_src >= 2:
        dist_mat = np.clip(1.0 - blended, 0.0, 1.0)
        np.fill_diagonal(dist_mat, 0.0)
        condensed = squareform(dist_mat, checks=False)
        Z = linkage(condensed, method=linkage_method)
        order_idx = leaves_list(Z)
        ordered_keys = tuple(src_keys[int(idx)] for idx in order_idx)
    else:
        Z = np.empty((0, 4), dtype=np.float64)
        ordered_keys = src_keys

    idx_list = list(src_keys)
    return OverlapMatrices(
        source_keys=src_keys,
        song_shared_counts=pd.DataFrame(shared_songs.astype(int), index=idx_list, columns=idx_list),
        song_jaccard=pd.DataFrame(jaccard, index=idx_list, columns=idx_list),
        song_overlap_coeff=pd.DataFrame(song_ov, index=idx_list, columns=idx_list),
        song_curve_cosine=pd.DataFrame(song_cos, index=idx_list, columns=idx_list),
        artist_overlap_coeff=pd.DataFrame(artist_ov, index=idx_list, columns=idx_list),
        artist_curve_cosine=pd.DataFrame(artist_cos, index=idx_list, columns=idx_list),
        blended_taste_similarity=pd.DataFrame(blended, index=idx_list, columns=idx_list),
        linkage_matrix=Z,
        dendrogram_order=ordered_keys,
    )


def compute_publication_taste_coords_nd(
    payload: DataJson,
    matrices: OverlapMatrices,
    *,
    n_dims: int = 5,
) -> tuple[pd.DataFrame, tuple[float, ...]]:
    """Project publications into an ``n_dims``-dimensional classical MDS taste space.

    Returns ``(coords_df, var_explained_tuple)`` with deterministic axis orientation:
    - ``dim1`` (``taste_x``): Mainstream centroid oriented positive (Indie/Alt <-> Pop/Mainstream).
    - ``dim2`` (``taste_y``): Oriented by negative peer-overlap centrality (Consensus Core <-> Niche Spokes).
    - ``dim3`` (``taste_z``): Oriented so Country/Roots/Americana (or highest-variance positive pole)
      sits positive while Urban/Club/Electronic sits negative.
    """
    sim = matrices.blended_taste_similarity.to_numpy(dtype=np.float64)
    n = sim.shape[0]
    k_dims = max(2, int(n_dims))
    dist = np.clip(1.0 - sim, 0.0, 1.0)
    np.fill_diagonal(dist, 0.0)

    coords = np.zeros((n, k_dims), dtype=np.float64)
    var_list = [0.0] * k_dims

    if n < 3:
        var_list[0] = 1.0
    else:
        d2 = dist ** 2
        j_mat = np.eye(n) - np.ones((n, n)) / float(n)
        b_mat = -0.5 * (j_mat @ d2 @ j_mat)
        eigvals, eigvecs = np.linalg.eigh(b_mat)
        order = np.argsort(eigvals)[::-1]
        eigvals = eigvals[order]
        eigvecs = eigvecs[:, order]

        pos_sum = float(np.sum(np.maximum(eigvals, 0.0))) or 1.0
        for d in range(min(k_dims, n)):
            lam = max(float(eigvals[d]), 0.0)
            coords[:, d] = eigvecs[:, d] * np.sqrt(lam)
            var_list[d] = lam / pos_sum

    clusters = [payload.config.sources[k].cluster for k in matrices.source_keys]
    mean_peer_sim = (
        (sim.sum(axis=1) - 1.0) / float(max(1, n - 1))
        if n > 1
        else np.zeros(n, dtype=np.float64)
    )

    # Dim 1 (X): Mainstream centroid positive
    main_idx = [i for i, c in enumerate(clusters) if c == "Mainstream"]
    if main_idx and float(np.mean(coords[main_idx, 0])) < 0.0:
        coords[:, 0] *= -1.0

    # Dim 2 (Y): High peer overlap negative (bottom), High-exclusivity niche spokes positive (top)
    centered_peer = mean_peer_sim - float(np.mean(mean_peer_sim))
    dot_y = float(np.dot(coords[:, 1], centered_peer))
    if dot_y > 1e-12:
        coords[:, 1] *= -1.0
    elif abs(dot_y) <= 1e-12:
        spec_idx = [i for i, c in enumerate(clusters) if c == "Specialists"]
        if spec_idx and float(np.mean(coords[spec_idx, 1])) < 0.0:
            coords[:, 1] *= -1.0

    # Dim 3+ deterministic sign: anchor max-abs coordinate positive (or Holler/NPR positive on Dim 3 if present)
    for d in range(2, k_dims):
        if d == 2 and "Holler" in matrices.source_keys:
            h_idx = matrices.source_keys.index("Holler")
            if coords[h_idx, d] < 0.0:
                coords[:, d] *= -1.0
        else:
            max_i = int(np.argmax(np.abs(coords[:, d])))
            if coords[max_i, d] < 0.0:
                coords[:, d] *= -1.0

    rows: list[dict[str, Any]] = []
    for i, k in enumerate(matrices.source_keys):
        cfg = payload.config.sources[k]
        sims = sim[i].copy()
        sims[i] = -1.0
        best_j = int(np.argmax(sims))
        row: dict[str, Any] = {
            "source_key": k,
            "full_name": cfg.full_name or k,
            "cluster": cfg.cluster,
            "type": cfg.type,
            "song_count": cfg.song_count,
            "weight": cfg.weight,
            "taste_x": float(coords[i, 0]),
            "taste_y": float(coords[i, 1]),
            "taste_z": float(coords[i, 2]) if k_dims >= 3 else 0.0,
            "mean_peer_similarity": float(mean_peer_sim[i]),
            "nearest_neighbor": matrices.source_keys[best_j],
            "nearest_similarity": float(sims[best_j]),
        }
        for d in range(k_dims):
            row[f"dim{d + 1}"] = float(coords[i, d])
        rows.append(row)

    return pd.DataFrame(rows), tuple(var_list)


def compute_publication_taste_coords(
    payload: DataJson,
    matrices: OverlapMatrices,
) -> tuple[pd.DataFrame, tuple[float, float]]:
    """Project publications into a 2D classical MDS (Principal Coordinates) taste map.

    Returns ``(coords_df, (var_explained_dim1, var_explained_dim2))`` with deterministic axis
    orientation:
    - Dim 1 (X): Mainstream centroid oriented right (Indie/Alt left <-> Pop/Mainstream right).
    - Dim 2 (Y): Oriented by negative peer-overlap centrality so the high-overlap Shared Consensus
      Core sits at the bottom and High-Exclusivity Niche Spokes sit toward the top.
    """
    coords_df, var_nd = compute_publication_taste_coords_nd(payload, matrices, n_dims=5)
    return coords_df, (var_nd[0], var_nd[1])


def audit_editorial_clusters(
    payload: DataJson,
    matrices: OverlapMatrices,
) -> pd.DataFrame:
    """Compare each publication's empirical taste similarity against its assigned editorial cluster.

    Computes leave-self-out mean similarity between each source and each editorial cluster, flags
    strong fits vs. bridge publications vs. clear cluster mismatches, and attaches an unsupervised
    4-cluster dendrogram label for comparison.
    """
    sim_df = matrices.blended_taste_similarity
    src_keys = list(matrices.source_keys)
    cluster_names = list(payload.config.clusters.keys())

    if len(matrices.linkage_matrix) > 0:
        n_clust = min(len(cluster_names), len(src_keys))
        flat_labels = fcluster(matrices.linkage_matrix, t=n_clust, criterion="maxclust")
    else:
        flat_labels = np.ones(len(src_keys), dtype=int)

    members_by_cluster: dict[str, list[str]] = {c: [] for c in cluster_names}
    for k in src_keys:
        members_by_cluster[payload.config.sources[k].cluster].append(k)

    rows: list[dict[str, Any]] = []
    for idx, k in enumerate(src_keys):
        cfg = payload.config.sources[k]
        assigned = cfg.cluster

        # Top-4 empirical neighbors
        other_sims = sim_df.loc[k].drop(index=k).sort_values(ascending=False)
        top_neighbors = [
            f"{nbr} ({payload.config.sources[nbr].cluster}, {val:.2f})"
            for nbr, val in other_sims.head(4).items()
        ]

        affinities: dict[str, float] = {}
        for cname in cluster_names:
            peers = [m for m in members_by_cluster[cname] if m != k]
            affinities[cname] = float(sim_df.loc[k, peers].mean()) if peers else 0.0

        own_aff = affinities.get(assigned, 0.0)
        other_clusters = sorted(
            ((cname, val) for cname, val in affinities.items() if cname != assigned),
            key=lambda item: item[1],
            reverse=True,
        )
        best_other_cluster, best_other_aff = other_clusters[0] if other_clusters else (assigned, own_aff)
        best_overall_cluster = max(affinities.items(), key=lambda item: item[1])[0]
        margin = own_aff - best_other_aff

        if margin >= -0.012:
            fit_status = "strong_fit"
        elif margin >= -0.045:
            fit_status = "bridge"
        else:
            fit_status = "closer_to_other"

        row: dict[str, Any] = {
            "source_key": k,
            "full_name": cfg.full_name or k,
            "assigned_cluster": assigned,
            "song_count": cfg.song_count,
            "weight": cfg.weight,
            "own_cluster_affinity": own_aff,
            "best_empirical_cluster": best_overall_cluster,
            "closest_other_cluster": best_other_cluster,
            "closest_other_affinity": best_other_aff,
            "affinity_margin": margin,
            "fit_status": fit_status,
            "dendrogram_group": int(flat_labels[idx]),
            "top_neighbors": "; ".join(top_neighbors),
        }
        for cname in cluster_names:
            col_slug = cname.lower().replace(" ", "_")
            row[f"aff_{col_slug}"] = affinities[cname]
        rows.append(row)

    out_df = pd.DataFrame(rows)
    return out_df.sort_values(
        by=["assigned_cluster", "affinity_margin"],
        ascending=[True, True],
    ).reset_index(drop=True)


def compute_source_power_scorecard(payload: DataJson) -> pd.DataFrame:
    """Audit each publication's list length, exclusivity, actual Top-50 point share, and LOO impact."""
    ranked_t30 = rank_songs(payload, curve_position=DEFAULT_CURVE_POSITION)
    ranked_t75 = rank_songs(payload, curve_position=CONVICTION_CURVE_POSITION)

    top25_t30 = ranked_t30[:25]
    top50_t30 = ranked_t30[:50]
    top50_t75 = ranked_t75[:50]
    baseline_ids_t30 = [r.song.id for r in ranked_t30]
    baseline_top25_set = {r.song.id for r in top25_t30}
    baseline_top25_ranks = {r.song.id: r.rank for r in ranked_t30}

    # Precompute artist citation sets per source for artist exclusivity
    artists_by_source: dict[str, set[str]] = {k: set() for k in payload.config.sources}
    artist_source_counts: dict[str, set[str]] = {}
    exclusive_songs_by_source: dict[str, int] = {k: 0 for k in payload.config.sources}

    for song in payload.songs:
        akey = _canonical_artist_key(song.artist_id, song.artist)
        if song.list_count == 1 and song.sources:
            only_src = song.sources[0].name
            if only_src in exclusive_songs_by_source:
                exclusive_songs_by_source[only_src] += 1
        for cit in song.sources:
            if cit.name in artists_by_source:
                artists_by_source[cit.name].add(akey)
                artist_source_counts.setdefault(akey, set()).add(cit.name)

    # Total points emitted across all songs & across Top 50 / Top 25
    all_points_t30: dict[str, float] = {k: 0.0 for k in payload.config.sources}
    unweighted_mass_t30: dict[str, float] = {k: 0.0 for k in payload.config.sources}
    for r_song in ranked_t30:
        for d in r_song.source_details:
            if not d.filtered:
                all_points_t30[d.name] += d.contribution
                unweighted_mass_t30[d.name] += d.decay_value

    total_all_points_t30 = sum(all_points_t30.values()) or 1.0

    top50_pts_t30: dict[str, float] = {k: 0.0 for k in payload.config.sources}
    top50_cits_t30: dict[str, int] = {k: 0 for k in payload.config.sources}
    for r_song in top50_t30:
        for d in r_song.source_details:
            if not d.filtered:
                top50_pts_t30[d.name] += d.contribution
                top50_cits_t30[d.name] += 1
    total_top50_pts_t30 = sum(top50_pts_t30.values()) or 1.0

    top25_pts_t30: dict[str, float] = {k: 0.0 for k in payload.config.sources}
    top25_cits_t30: dict[str, int] = {k: 0 for k in payload.config.sources}
    for r_song in top25_t30:
        for d in r_song.source_details:
            if not d.filtered:
                top25_pts_t30[d.name] += d.contribution
                top25_cits_t30[d.name] += 1
    total_top25_pts_t30 = sum(top25_pts_t30.values()) or 1.0

    top50_pts_t75: dict[str, float] = {k: 0.0 for k in payload.config.sources}
    top50_cits_t75: dict[str, int] = {k: 0 for k in payload.config.sources}
    for r_song in top50_t75:
        for d in r_song.source_details:
            if not d.filtered:
                top50_pts_t75[d.name] += d.contribution
                top50_cits_t75[d.name] += 1
    total_top50_pts_t75 = sum(top50_pts_t75.values()) or 1.0

    # Top-20 (or all unranked) picks per source for rest-of-field alignment
    top_picks_by_source: dict[str, list[tuple[float, str]]] = {k: [] for k in payload.config.sources}
    for song in payload.songs:
        for cit in song.sources:
            if cit.name not in top_picks_by_source:
                continue
            cfg = payload.config.sources[cit.name]
            eff_r = float(cfg.shadow_rank) if cit.uses_shadow_rank else float(cit.rank or 1)
            top_picks_by_source[cit.name].append((eff_r, song.id))

    rows: list[dict[str, Any]] = []
    for src_key, cfg in payload.config.sources.items():
        # Leave-One-Out ranking without this source
        loo_ranked = rank_songs(
            payload,
            curve_position=DEFAULT_CURVE_POSITION,
            source_weights={src_key: 0.0},
        )
        loo_ids = [r.song.id for r in loo_ranked]
        loo_top25_set = set(loo_ids[:25])
        loo_top100_set = set(loo_ids[:100])
        loo_ranks = {r.song.id: r.rank for r in loo_ranked}

        # How many songs leave (and correspondingly enter) the Top 25 when removed
        top25_swaps = len(baseline_top25_set - loo_top25_set)
        max_top25_shift = max(
            (abs(loo_ranks.get(sid, len(loo_ranked) + 1) - baseline_top25_ranks[sid]) for sid in baseline_top25_set),
            default=0,
        )
        rbo25 = _rbo_finite(baseline_ids_t30, loo_ids, k=25, p=0.92)
        loo_rbo25_shift_pct = (1.0 - rbo25) * 100.0

        # Rest-of-field alignment: what % of this source's Top-20 picks (or all picks if unranked/short)
        # land in the OTHER 27 sources' Top 100?
        picks = sorted(top_picks_by_source[src_key], key=lambda item: item[0])
        top_slice = picks if cfg.type == "unranked" else picks[: min(20, len(picks))]
        peer_hits = sum(1 for _, sid in top_slice if sid in loo_top100_set)
        peer_hit_rate_pct = (100.0 * peer_hits / len(top_slice)) if top_slice else 0.0

        src_artists = artists_by_source[src_key]
        excl_artists = sum(1 for a in src_artists if len(artist_source_counts.get(a, set())) == 1)

        rows.append(
            {
                "source_key": src_key,
                "full_name": cfg.full_name or src_key,
                "cluster": cfg.cluster,
                "type": cfg.type,
                "song_count": cfg.song_count,
                "weight": cfg.weight,
                "shadow_rank": cfg.shadow_rank,
                "exclusive_songs": exclusive_songs_by_source[src_key],
                "song_exclusivity_pct": 100.0 * exclusive_songs_by_source[src_key] / max(1, cfg.song_count),
                "unique_artists": len(src_artists),
                "exclusive_artists": excl_artists,
                "artist_exclusivity_pct": 100.0 * excl_artists / max(1, len(src_artists)),
                "unweighted_curve_mass_t30": unweighted_mass_t30[src_key],
                "weighted_curve_mass_t30": all_points_t30[src_key],
                "all_songs_point_share_t30_pct": 100.0 * all_points_t30[src_key] / total_all_points_t30,
                "top50_citations_t30": top50_cits_t30[src_key],
                "top50_point_share_t30_pct": 100.0 * top50_pts_t30[src_key] / total_top50_pts_t30,
                "top25_citations_t30": top25_cits_t30[src_key],
                "top25_point_share_t30_pct": 100.0 * top25_pts_t30[src_key] / total_top25_pts_t30,
                "top50_citations_t75": top50_cits_t75[src_key],
                "top50_point_share_t75_pct": 100.0 * top50_pts_t75[src_key] / total_top50_pts_t75,
                "loo_top25_swaps": top25_swaps,
                "loo_max_top25_rank_shift": max_top25_shift,
                "loo_rbo25_shift_pct": loo_rbo25_shift_pct,
                "peer_top100_hit_rate_pct": peer_hit_rate_pct,
            }
        )

    df = pd.DataFrame(rows)
    return df.sort_values(by="top50_point_share_t30_pct", ascending=False).reset_index(drop=True)


def compute_cluster_power_summary(scorecard_df: pd.DataFrame) -> pd.DataFrame:
    """Summarize source count, total citations, and actual Top-50 voting share by editorial cluster."""
    total_cits = float(scorecard_df["song_count"].sum()) or 1.0
    rows: list[dict[str, Any]] = []
    for cluster, grp in scorecard_df.groupby("cluster", sort=False):
        cits = int(grp["song_count"].sum())
        excl = int(grp["exclusive_songs"].sum())
        rows.append(
            {
                "cluster": str(cluster),
                "source_count": int(len(grp)),
                "mean_weight": float(grp["weight"].mean()),
                "total_citations": cits,
                "citation_share_pct": 100.0 * cits / total_cits,
                "exclusive_songs": excl,
                "cluster_song_exclusivity_pct": 100.0 * excl / max(1, cits),
                "all_songs_point_share_t30_pct": float(grp["all_songs_point_share_t30_pct"].sum()),
                "top50_point_share_t30_pct": float(grp["top50_point_share_t30_pct"].sum()),
                "top25_point_share_t30_pct": float(grp["top25_point_share_t30_pct"].sum()),
                "top50_point_share_t75_pct": float(grp["top50_point_share_t75_pct"].sum()),
            }
        )
    return (
        pd.DataFrame(rows)
        .sort_values(by="top50_point_share_t30_pct", ascending=False)
        .reset_index(drop=True)
    )
