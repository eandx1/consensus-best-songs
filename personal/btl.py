"""Batch MAP Bradley-Terry-Luce (BTL) ranking engine and active-learning pair selector.

Replaces 1-match Glicko-2 + synthetic seed floods with:
1. Gaussian bucket priors (`soty > loved > liked`) with zero phantom matches.
2. Order-independent Newton-Raphson MAP estimation + exact Hessian covariance.
3. Monte Carlo posterior draws for true Top-K probabilities and 90% credible rank bands.
4. Expected-information-gain pair selection focused on target tier cutoffs with cooldowns.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Literal

import numpy as np

BucketName = Literal["unheard", "soty", "loved", "liked", "meh", "nope"]
OutcomeName = Literal["a", "b", "tie", "skip"]

BUCKET_PRIORS: dict[str, float] = {
    "soty": 2.0,
    "loved": 0.8,
    "liked": -0.6,
    "meh": -2.0,
    "nope": -3.5,
    "unheard": 0.0,
}

PRIOR_STD: float = 1.1
DEFAULT_MC_SAMPLES: int = 2000


@dataclass(frozen=True)
class ContenderInput:
    """Active contender song entering the Batch BTL solver."""

    song_id: str
    bucket: str
    consensus_score: float = 0.0  # Normalized 0..1 critic consensus for gentle cold-start ordering
    pinned_rank: int | None = None


@dataclass(frozen=True)
class ComparisonRecord:
    """Single logged pairwise judgment."""

    id: int
    song_a_id: str
    song_b_id: str
    outcome: OutcomeName


@dataclass(frozen=True)
class RankedContender:
    """Posterior ranking entry for a contender song."""

    song_id: str
    rank: int
    bucket: str
    pinned_rank: int | None
    theta: float
    std_err: float
    display_score: float  # Human-friendly Elo-like scale centered at 1500
    comparisons_count: int
    wins: int
    losses: int
    ties: int
    rank_p05: int
    rank_p95: int
    p_top_10: float
    p_top_25: float
    p_top_50: float
    p_top_100: float
    close_with_next: bool


@dataclass(frozen=True)
class TierStability:
    """Posterior membership certainty for a Top-K tier."""

    tier: int
    effective_count: int
    settled_pct: float
    status: str


@dataclass(frozen=True)
class BTLRankingResult:
    """Full output of a Batch BTL fit + Monte Carlo posterior evaluation."""

    items: list[RankedContender]
    tiers: list[TierStability]
    active_comparisons_count: int
    skipped_comparisons_count: int
    theta_by_id: dict[str, float]
    cov_matrix: np.ndarray
    id_order: list[str]


def _normal_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def fit_btl_ranking(
    contenders: list[ContenderInput],
    comparisons: list[ComparisonRecord],
    *,
    prior_std: float = PRIOR_STD,
    mc_samples: int = DEFAULT_MC_SAMPLES,
) -> BTLRankingResult:
    """Fit the stationary Batch MAP BTL model and compute posterior rank intervals."""
    m = len(contenders)
    if m == 0:
        return BTLRankingResult(
            items=[],
            tiers=[],
            active_comparisons_count=0,
            skipped_comparisons_count=0,
            theta_by_id={},
            cov_matrix=np.zeros((0, 0), dtype=np.float64),
            id_order=[],
        )

    id_order = [c.song_id for c in contenders]
    idx_by_id = {sid: idx for idx, sid in enumerate(id_order)}

    # Prior means: bucket mean + tiny critic-consensus tie-breaker (< 0.04 log-odds)
    mu_prior = np.array(
        [
            BUCKET_PRIORS.get(c.bucket, 0.0) + 0.04 * float(c.consensus_score)
            for c in contenders
        ],
        dtype=np.float64,
    )
    inv_prior_var = 1.0 / (prior_std * prior_std)

    idx_a_list: list[int] = []
    idx_b_list: list[int] = []
    y_list: list[float] = []

    comp_counts = np.zeros(m, dtype=np.int32)
    wins = np.zeros(m, dtype=np.int32)
    losses = np.zeros(m, dtype=np.int32)
    ties = np.zeros(m, dtype=np.int32)
    skipped_count = 0

    for comp in comparisons:
        ia = idx_by_id.get(comp.song_a_id)
        ib = idx_by_id.get(comp.song_b_id)
        if ia is None or ib is None or ia == ib:
            continue
        if comp.outcome == "skip":
            skipped_count += 1
            continue
        if comp.outcome == "a":
            y_val = 1.0
            wins[ia] += 1
            losses[ib] += 1
        elif comp.outcome == "b":
            y_val = 0.0
            wins[ib] += 1
            losses[ia] += 1
        elif comp.outcome == "tie":
            y_val = 0.5
            ties[ia] += 1
            ties[ib] += 1
        else:
            continue

        comp_counts[ia] += 1
        comp_counts[ib] += 1
        idx_a_list.append(ia)
        idx_b_list.append(ib)
        y_list.append(y_val)

    idx_a = np.asarray(idx_a_list, dtype=np.int32)
    idx_b = np.asarray(idx_b_list, dtype=np.int32)
    y_vec = np.asarray(y_list, dtype=np.float64)
    active_k = len(y_list)

    # Newton-Raphson MAP optimization on strictly concave log-posterior
    theta = mu_prior.copy()
    eye_prior = inv_prior_var * np.eye(m, dtype=np.float64)

    if active_k > 0:
        for _ in range(25):
            diff = np.clip(theta[idx_a] - theta[idx_b], -30.0, 30.0)
            p_ab = 1.0 / (1.0 + np.exp(-diff))
            resid = y_vec - p_ab
            fisher_w = np.maximum(p_ab * (1.0 - p_ab), 1e-9)

            grad = -inv_prior_var * (theta - mu_prior)
            np.add.at(grad, idx_a, resid)
            np.add.at(grad, idx_b, -resid)

            hess = eye_prior.copy()
            np.add.at(hess, (idx_a, idx_a), fisher_w)
            np.add.at(hess, (idx_b, idx_b), fisher_w)
            np.add.at(hess, (idx_a, idx_b), -fisher_w)
            np.add.at(hess, (idx_b, idx_a), -fisher_w)

            step = np.linalg.solve(hess, grad)
            max_step = float(np.max(np.abs(step)))
            if max_step > 3.0:
                step *= 3.0 / max_step
            theta += step
            if max_step < 1e-8:
                break

        # Final Hessian at MAP estimate -> Laplace covariance Sigma = H^{-1}
        diff = np.clip(theta[idx_a] - theta[idx_b], -30.0, 30.0)
        p_ab = 1.0 / (1.0 + np.exp(-diff))
        fisher_w = np.maximum(p_ab * (1.0 - p_ab), 1e-9)
        hess = eye_prior.copy()
        np.add.at(hess, (idx_a, idx_a), fisher_w)
        np.add.at(hess, (idx_b, idx_b), fisher_w)
        np.add.at(hess, (idx_a, idx_b), -fisher_w)
        np.add.at(hess, (idx_b, idx_a), -fisher_w)
        cov = np.linalg.inv(hess)
    else:
        cov = (prior_std * prior_std) * np.eye(m, dtype=np.float64)

    # Project covariance onto the zero-sum contrast subspace `P = I - (1/m) 1 1^T`
    # so `std_err` reflects true relative ranking uncertainty (shrinking -> 0 with more votes)
    # while keeping every pairwise difference variance `Var(theta_i - theta_j)` identical.
    row_mean = np.mean(cov, axis=1, keepdims=True)
    col_mean = np.mean(cov, axis=0, keepdims=True)
    grand_mean = float(np.mean(cov))
    centered_cov = cov - row_mean - col_mean + grand_mean
    std_errs = np.sqrt(np.maximum(np.diag(centered_cov), 1e-12))

    # Deterministic Monte Carlo posterior rank sampling
    rng = np.random.default_rng(seed=2026 + active_k * 131 + m * 17)
    chol = np.linalg.cholesky(cov + 1e-10 * np.eye(m, dtype=np.float64))
    z_draws = rng.standard_normal((m, mc_samples))
    theta_draws = theta[:, None] + chol @ z_draws

    # 1-based rank of each song in each draw (1 = highest theta)
    order_draws = np.argsort(-theta_draws, axis=0)
    ranks_draws = np.empty_like(order_draws)
    row_arange = np.arange(1, m + 1, dtype=np.int64)[:, None]
    np.put_along_axis(ranks_draws, order_draws, row_arange, axis=0)

    rank_p05 = np.percentile(ranks_draws, 5, axis=1).round().astype(int)
    rank_p95 = np.percentile(ranks_draws, 95, axis=1).round().astype(int)
    p_top_10 = np.mean(ranks_draws <= 10, axis=1)
    p_top_25 = np.mean(ranks_draws <= 25, axis=1)
    p_top_50 = np.mean(ranks_draws <= 50, axis=1)
    p_top_100 = np.mean(ranks_draws <= 100, axis=1)

    # Order contenders by posterior theta (tie-broken by consensus_score, then song_id),
    # then apply any explicit manual `pinned_rank` locks (1..m).
    unpinned_indices: list[int] = []
    pinned_by_slot: dict[int, int] = {}

    sorted_by_theta = sorted(
        range(m),
        key=lambda i: (
            -float(theta[i]),
            -float(contenders[i].consensus_score),
            contenders[i].song_id,
        ),
    )

    for i in sorted_by_theta:
        pin = contenders[i].pinned_rank
        if pin is not None and 1 <= pin <= m and pin not in pinned_by_slot:
            pinned_by_slot[pin] = i
        else:
            unpinned_indices.append(i)

    final_indices: list[int] = []
    unpinned_iter = iter(unpinned_indices)
    for slot in range(1, m + 1):
        if slot in pinned_by_slot:
            final_indices.append(pinned_by_slot[slot])
        else:
            final_indices.append(next(unpinned_iter))

    # Build RankedContender list with honest close-call / tied-cluster flags
    ranked_items: list[RankedContender] = []
    for pos, idx in enumerate(final_indices):
        rank_num = pos + 1
        c_in = contenders[idx]
        close_next = False
        if pos + 1 < m:
            next_idx = final_indices[pos + 1]
            if (
                c_in.pinned_rank is None
                and contenders[next_idx].pinned_rank is None
                and comp_counts[idx] >= 2
                and comp_counts[next_idx] >= 2
            ):
                diff_var = float(
                    cov[idx, idx] + cov[next_idx, next_idx] - 2.0 * cov[idx, next_idx]
                )
                diff_se = math.sqrt(max(diff_var, 1e-9))
                p_higher = _normal_cdf(float(theta[idx] - theta[next_idx]) / diff_se)
                if 0.38 <= p_higher <= 0.62:
                    close_next = True

        # Convert natural log-odds to intuitive 1500-centered score (~173.7 pts per log-odd)
        display_score = 1500.0 + (400.0 / math.log(10.0)) * float(theta[idx])

        ranked_items.append(
            RankedContender(
                song_id=c_in.song_id,
                rank=rank_num,
                bucket=c_in.bucket,
                pinned_rank=c_in.pinned_rank,
                theta=float(theta[idx]),
                std_err=float(std_errs[idx]),
                display_score=round(display_score, 1),
                comparisons_count=int(comp_counts[idx]),
                wins=int(wins[idx]),
                losses=int(losses[idx]),
                ties=int(ties[idx]),
                rank_p05=int(rank_p05[idx]),
                rank_p95=int(rank_p95[idx]),
                p_top_10=round(float(p_top_10[idx]), 4),
                p_top_25=round(float(p_top_25[idx]), 4),
                p_top_50=round(float(p_top_50[idx]), 4),
                p_top_100=round(float(p_top_100[idx]), 4),
                close_with_next=close_next,
            )
        )

    # Compute genuine Top-K membership stability
    prob_lookup = {
        10: p_top_10,
        25: p_top_25,
        50: p_top_50,
        100: p_top_100,
    }
    tiers: list[TierStability] = []
    for k_tier in (10, 25, 50, 100):
        if m < 2:
            break
        eff_k = min(k_tier, m)
        top_k_indices = final_indices[:eff_k]
        if m <= k_tier:
            # Every contender is inside Top K; measure pairwise ordering certainty instead
            avg_se = float(np.mean(std_errs[top_k_indices]))
            settled = max(0.0, min(100.0, 100.0 * (1.0 - min(1.0, (avg_se / prior_std) ** 2))))
        else:
            p_vec = prob_lookup[k_tier]
            settled = float(np.mean(p_vec[top_k_indices])) * 100.0

        if settled >= 90.0:
            status = "Settled"
        elif settled >= 78.0:
            status = "Strong"
        elif settled >= 62.0:
            status = "Shaping up"
        else:
            status = "Early / Exploring"

        tiers.append(
            TierStability(
                tier=k_tier,
                effective_count=eff_k,
                settled_pct=round(settled, 1),
                status=status,
            )
        )
        if m <= k_tier:
            break

    return BTLRankingResult(
        items=ranked_items,
        tiers=tiers,
        active_comparisons_count=active_k,
        skipped_comparisons_count=skipped_count,
        theta_by_id={sid: float(theta[i]) for i, sid in enumerate(id_order)},
        cov_matrix=cov,
        id_order=id_order,
    )


def select_next_pair(
    result: BTLRankingResult,
    comparisons: list[ComparisonRecord],
    *,
    target: int | str = 25,
    cooldown: int = 15,
    max_pair_repeats: int = 2,
    seed: int | None = None,
) -> tuple[str, str, str] | None:
    """Select the next high-information pair `(left_id, right_id, reason)`.

    Returns `None` when fewer than 2 contenders exist in the active pool.
    """
    m = len(result.items)
    if m < 2:
        return None

    active_ids = set(result.id_order)
    idx_by_id = {sid: i for i, sid in enumerate(result.id_order)}
    rank_item_by_id = {item.song_id: item for item in result.items}

    # Count historical head-to-head engagements (including skips) and recent cooldown pairs
    relevant_comps = [
        c for c in comparisons if c.song_a_id in active_ids and c.song_b_id in active_ids
    ]
    total_possible_pairs = m * (m - 1) // 2
    eff_cooldown = min(cooldown, max(0, total_possible_pairs - 1))

    recent_pairs: set[tuple[str, str]] = set()
    for c in relevant_comps[-eff_cooldown:] if eff_cooldown > 0 else []:
        pair_key = (min(c.song_a_id, c.song_b_id), max(c.song_a_id, c.song_b_id))
        recent_pairs.add(pair_key)

    pair_counts: dict[tuple[str, str], int] = {}
    skipped_pairs: set[tuple[str, str]] = set()
    for c in relevant_comps:
        pair_key = (min(c.song_a_id, c.song_b_id), max(c.song_a_id, c.song_b_id))
        pair_counts[pair_key] = pair_counts.get(pair_key, 0) + 1
        if c.outcome == "skip":
            skipped_pairs.add(pair_key)

    rng = np.random.default_rng(
        seed if seed is not None else (9001 + len(relevant_comps) * 37)
    )

    cov = result.cov_matrix
    row_mean = np.mean(cov, axis=1, keepdims=True)
    col_mean = np.mean(cov, axis=0, keepdims=True)
    centered_cov = cov - row_mean - col_mean + float(np.mean(cov))
    diag_var = np.diag(centered_cov)

    # Determine whether to run binary-search placement for an uncalibrated song
    uncalibrated = [item for item in result.items if item.comparisons_count < 2]
    use_calibrate = target == "calibrate" or (
        len(uncalibrated) > 0 and len(relevant_comps) < m * 2
        and (target == "auto" or any(u.rank <= int(target) + 8 for u in uncalibrated if str(target).isdigit()))
    )

    def _orient(id_1: str, id_2: str) -> tuple[str, str]:
        return (id_1, id_2) if rng.random() < 0.5 else (id_2, id_1)

    if use_calibrate and uncalibrated:
        # Pick the uncalibrated contender with highest posterior variance (preferring higher initial rank)
        target_song = max(
            uncalibrated,
            key=lambda it: (float(diag_var[idx_by_id[it.song_id]]), -it.rank),
        )
        ti = idx_by_id[target_song.song_id]

        # Prefer calibrated pivots (`comparisons_count >= 2`), falling back to all others
        calibrated_pool = [
            it for it in result.items
            if it.song_id != target_song.song_id and it.comparisons_count >= 2
        ]
        pivot_pool = calibrated_pool if len(calibrated_pool) >= 2 else [
            it for it in result.items if it.song_id != target_song.song_id
        ]

        candidates: list[tuple[float, str]] = []
        for piv in pivot_pool:
            pkey = (min(target_song.song_id, piv.song_id), max(target_song.song_id, piv.song_id))
            if pkey in recent_pairs or pkey in skipped_pairs:
                continue
            if pair_counts.get(pkey, 0) >= max_pair_repeats:
                continue
            pj = idx_by_id[piv.song_id]
            # Binary insertion: match near target's current rating estimate with low pivot variance
            dist = abs(target_song.theta - piv.theta)
            score = -dist - 0.35 * float(diag_var[pj])
            candidates.append((score, piv.song_id))

        if candidates:
            candidates.sort(reverse=True)
            chosen_pivot = candidates[0][1]
            left, right = _orient(target_song.song_id, chosen_pivot)
            return (left, right, f"Placing new contender ({target_song.comparisons_count} matches)")

    # Cutoff refinement mode (`Top K`)
    k_val = int(target) if str(target).isdigit() else min(25, m)

    def _tier_prob(item: RankedContender) -> float:
        if k_val <= 10:
            return item.p_top_10
        if k_val <= 25:
            return item.p_top_25
        if k_val <= 50:
            return item.p_top_50
        return item.p_top_100

    boundary_weight = np.zeros(m, dtype=np.float64)
    for sid, i in idx_by_id.items():
        it = rank_item_by_id[sid]
        pk = _tier_prob(it)
        # Peak weight (1.0) right on the Top-K bubble (pk = 0.5), plus internal Top-K ordering weight
        bubble = 4.0 * pk * (1.0 - pk)
        inside = 0.40 if it.rank <= k_val else (0.12 if it.rank <= k_val + 10 else 0.02)
        fresh = 0.30 if it.comparisons_count < 2 else 0.0
        boundary_weight[i] = bubble + inside + fresh

    scored_pairs: list[tuple[float, str, str]] = []
    fallback_pairs: list[tuple[float, str, str]] = []

    for i in range(m):
        sid_i = result.id_order[i]
        th_i = result.theta_by_id[sid_i]
        for j in range(i + 1, m):
            sid_j = result.id_order[j]
            pkey = (min(sid_i, sid_j), max(sid_i, sid_j))
            if pkey in skipped_pairs:
                continue

            th_j = result.theta_by_id[sid_j]
            diff = max(-20.0, min(20.0, th_i - th_j))
            p_ij = 1.0 / (1.0 + math.exp(-diff))
            fisher = p_ij * (1.0 - p_ij)
            pair_var = max(1e-9, float(cov[i, i] + cov[j, j] - 2.0 * cov[i, j]))
            rel = float(boundary_weight[i] + boundary_weight[j])
            utility = fisher * pair_var * rel

            if pkey not in recent_pairs and pair_counts.get(pkey, 0) < max_pair_repeats:
                scored_pairs.append((utility, sid_i, sid_j))
            elif pkey not in recent_pairs:
                fallback_pairs.append((utility * 0.5, sid_i, sid_j))
            else:
                fallback_pairs.append((utility * 0.1, sid_i, sid_j))

    active_pool = scored_pairs if scored_pairs else fallback_pairs
    if not active_pool:
        # All pairs were explicitly skipped; fall back to highest-uncertainty top pair
        s0, s1 = result.items[0].song_id, result.items[1].song_id
        left, right = _orient(s0, s1)
        return (left, right, f"Refining Top {k_val}")

    active_pool.sort(key=lambda x: x[0], reverse=True)
    top_slice = active_pool[: min(3, len(active_pool))]
    top_u = np.array([x[0] for x in top_slice], dtype=np.float64)
    if top_u[0] > 0:
        scaled = (top_u - top_u[0]) / max(top_u[0] * 0.15, 1e-9)
        probs = np.exp(np.clip(scaled, -20.0, 0.0))
        probs /= np.sum(probs)
        pick_idx = int(rng.choice(len(top_slice), p=probs))
    else:
        pick_idx = 0

    _, chosen_a, chosen_b = top_slice[pick_idx]
    ra = rank_item_by_id[chosen_a].rank
    rb = rank_item_by_id[chosen_b].rank
    if min(ra, rb) <= k_val < max(ra, rb):
        reason = f"Top {k_val} bubble (#{min(ra, rb)} vs #{max(ra, rb)})"
    else:
        reason = f"Ordering Top {k_val} (#{min(ra, rb)} vs #{max(ra, rb)})"

    left, right = _orient(chosen_a, chosen_b)
    return (left, right, reason)
