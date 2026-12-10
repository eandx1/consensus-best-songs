# 2025 Ranking Engine & Analysis Review (Historical Context)

*(Archived from the post-2025 mathematical audit; documents the edge cases and boost interactions that motivated 2026's move to a purely additive single-curve ranking model.)*

---

## 1. 2025 Implementation Edge Cases Eliminated in 2026

### A. Zero-weight sources leaking into global multipliers
In 2025's initial `script.js` and `ranking_engine.py`, setting a source's weight to `0.00` still incremented `ranks.length` (`Consensus Boost`), entered `stdDev(ranks)` (`Provocation Boost`), and triggered `clustersSeen` (`Cluster Boost`). *(Fixed in 2025 PR #111; eliminated structurally in 2026 by purely additive scoring.)*

### B. Shadow ranks & ties triggering Podium (`#1/#2/#3`) bonuses via `Math.floor`
Using `Math.floor(rank)` meant lowering an unranked list's shadow rank slider to `1.0–3.9` awarded podium multipliers to every song on that unranked list, and independent `Rank 1/2/3 Bonus` sliders allowed non-monotonic states (`#2` scoring higher than `#1`) and made decay helper text inaccurate. *(Eliminated in 2026 by dropping Podium bonuses in favor of the smooth Ranking Curve.)*

### C. "Provocation Boost" ($\sigma(\text{ranks}) / 100$) right-censoring paradox
Measuring standard deviation only over *observed* ranks meant two `#1` picks + 26 omissions gave $\sigma = 0$ (`0%` boost), whereas two lukewarm picks (`ELLE #24.5` + `Consequence #200`) received the largest multiplier in the dataset (`+17.6%` at max slider). *(Eliminated in 2026 by dropping Provocation Boost; moving the single Curve slider toward Conviction cleanly rewards peak critical passion without tail-rank artifacts.)*

### D. Super-linear global multipliers on tail citations
In 2025, `Consensus Boost` multiplied a song's entire accumulated base score based on integer `listCount`. As a result, a `#195` placement on a 200-song list multiplied points earned from `#1` picks on other lists just as much as a `#5` placement on a 10-song list. *(Eliminated in 2026 by dropping Consensus Boost: under purely additive scoring $\sum_s w_s W(r_{i,s};\, t)$, a `#195` citation adds only its own small damped curve score.)*

### E. Boundary degeneration of `K = 0` and `P = 0`
Allowing `k_value = 0` made Consensus mode ($1/r$) steeper than default Conviction mode ($1/r^{0.55}$), while `p_exponent = 0` turned Conviction mode into flat unweighted citation counting ($1/r^0 = 1$). *(Eliminated in 2026 by unifying both curves onto a single monotonic trajectory $t \in [0, 100]$.)*

---

## 2. What Held Up Well in 2025 (Kept for 2026)

1. **Top-25 mathematical stability**: Simulating an idealized expected-order-statistic engine against 2025's 881 songs produced **25/25** identical Top-25 songs in Consensus mode (average shift `0.24` positions). Stripping all boost multipliers preserved **50/50** Top-50 songs in Consensus mode and **49/50** in Conviction mode.
2. **Midpoint Shadow Ranks (`(1 + N) / 2`)**: A single numeric shadow rank per unranked list (`5.5` for Top 10 vs. `31.0` for Top 61) stays intuitive and naturally discounts alphabetical lists via Jensen's inequality when the user slides toward peak `#1` Conviction.
3. **300-trial split-half reliability calibration**: Resampling publication halves (`parameter_sensitivity.py`) validated `K = 20` and `P = 0.55` as non-circular benchmarks—carried forward in 2026 as the **`Consensus`** and **`Conviction`** snap marks on the single Ranking Curve slider.
