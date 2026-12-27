# Ranking Curve Retrospective: From Piecewise Interpolation to Zipf–Mandelbrot `(4, 6)`

Interactive companion lab: **[Live Curve Comparison Lab](https://eandx1.github.io/consensus-best-songs/years/2026/experiments/curve_comparison/)** *(source: [`index.html`](index.html))*

---

## 1. Why We Reopened the Ranking Formula

In the 2025 edition of the site, the Tune modal displayed two separate decay equations—one for **Consensus** ($W(r) = \frac{1 + K}{r + K}$) and one for **Conviction** ($W(r) = 1 / r^P$)—alongside separate parameter controls and podium/cluster boost multipliers.

For 2026, we retired all ad-hoc multipliers in favor of a purely additive single-curve model controlled by one continuous **Curve Position** slider, $C \in [0, 100]$. When we went to publish that unified equation in the **About** modal (*How it works*), writing the live 3-branch implementation as a single algebraic expression exposed how much historical scar tissue it was carrying:

$$W_{\text{legacy}}(r) = \left(\frac{1 + K}{r + K}\right)^{1 - \alpha} \cdot \frac{1}{r^P}$$

where:
- $K = \max(20,\; 50 - C)$
- $\alpha = \operatorname{clamp}\!\left(\frac{C - 30}{30},\; 0,\; 1\right)$
- $P = 0.55\alpha + 0.35u + 0.95u^2$, with $u = \max\!\left(0,\; \frac{C - 60}{40}\right)$

Every threshold and coefficient (`50 - C`, `30`, `60`, `0.55`, `0.35`, `0.95`) was an artifact of stitching 2025's separate `K` (`0..50`, default `20`) and `P` (`0.55`, originally tuned *with* `#1/#2/#3` podium boosts) into one slider, then bolting on a quadratic ramp above `C = 60` after podium boosts were dropped. That piecewise stitching had three drawbacks:

1. **Hard to justify to readers**: Seven magic constants and three `max`/`clamp` hinges could only be explained archaeologically ("because 2025 did X").
2. **A slope kink right at the default (`C = 30`)**: For $C \le 30$, rank `#2` barely moved (`98.0% → 95.5%`); the instant $C$ crossed `30`, $\alpha$ switched on and rank `#2`'s slope steepened roughly **11×**.
3. **Asymmetric slider landmarks**: Default Consensus sat at `C = 30` (`30%` from the left) while Conviction sat at `C = 75` (`25%` from the right).

We stepped back to ask: *if we designed $W(r;\, C)$ from scratch for aggregating variable-length critic lists (`10` to `200` songs, plus unranked shadow-rank lists), what function should we actually use?*

---

## 2. Design Criteria

Any replacement curve had to satisfy five properties:

1. **Normalized & strictly rank-monotonic**: $W(1;\, C) = 1.0$, and $W(r_1;\, C) > W(r_2;\, C) > 0$ for all $1 \le r_1 < r_2$ with no list-length truncation.
2. **Smooth & strictly slider-monotonic**: Infinitely differentiable ($C^\infty$) with zero `clamp`/`max` hinges, and $\frac{\partial W(r;\, C)}{\partial C} < 0$ for every $r > 1$ across $C \in [0, 100]$ (sliding right always increases top-rank concentration).
3. **Grounded in established rank-aggregation math**: Standard domain parameters from information retrieval and voting theory rather than ad-hoc curve fitting.
4. **Symmetric landmarks with continuity at default Consensus**: Quarter marks at **`C = 25` (Consensus default)**, **`C = 50` (Midpoint)**, and **`C = 75` (Conviction)**, preserving our battle-tested `K ≈ 20` Consensus rankings.
5. **Accelerating extreme overdrive (`0–15` and `85–100`)**: Noticeable visual and ranking movement when a user deliberately pushes past the `25` and `75` snap marks toward either end of the track.

---

## 3. Options Considered

### Option A: Hyperbolic Half-Life
$$W(r) = \frac{H}{H + r - 1}, \qquad H(C) = 50 \cdot 100^{-C/100}$$

- **Intuition**: One parameter $H$ with an immediate physical meaning—rank $1 + H$ is always worth `50%` of `#1` (`#51` at `C = 0`, `#2` at `C = 85`).
- **Why we set it aside**:
  - For $H \ge 1$, substituting $H = 1 + K$ shows this is algebraically identical to `#1`-normalized **Reciprocal Rank Fusion** (Cormack, Clarke, & Buettcher, SIGIR 2009, $W_{\text{RRF}}(r) \propto \frac{1}{K + r}$ with $K \ge 0$).
  - However, reaching Conviction weights (`#2 < 50%`) requires $0 < H < 1$, which corresponds to **negative RRF smoothing (`-1 < K < 0`)**—outside standard rank-fusion conventions.
  - Because the exponent on $r$ stays fixed at `1`, the asymptotic tail remains $\propto 1/r$ even at `C = 100`, leaving mid-list citations heavier than true power-law decay.

### The Zipf–Mandelbrot / Power-Rank Fusion Family
$$W(r) = \left(\frac{1 + K}{r + K}\right)^P \qquad (K \ge 0,\; P \ge 1)$$

- **Why this family won**: It unifies the two canonical rank-decay laws in information retrieval, quantitative linguistics, and positional voting while keeping both parameters inside their standard domains:
  - **$P = 1,\; K > 0$**: Exact `#1`-normalized **Reciprocal Rank Fusion** (Cormack et al., 2009), where $K$ dampens noisy differences among top ranks (`#1` vs. `#4`) while attenuating `100–200` song tails.
  - **$K = 0,\; P \ge 1$**: Exact **Zipf / generalized harmonic voting** ($1 / r^P$; $P = 1$ is the Dowdall / harmonic Borda rule).
  - **$K > 0,\; P > 1$**: `#1`-normalized **Zipf–Mandelbrot law** (Mandelbrot, 1953).
  - Whenever $K'(C) \le 0$ and $P'(C) \ge 0$ (not both zero), $\frac{\partial \ln W}{\partial C} = K'(C)\frac{P(r - 1)}{(1 + K)(r + K)} + P'(C)\ln\!\left(\frac{1 + K}{r + K}\right) < 0$ for every $r > 1$ automatically.

Within the Zipf–Mandelbrot family, we iterated through five parameterizations of $(K(C), P(C))$:

1. **Option B — Initial Gentle (`K = 50(1 - C/100)^2.5`, `P = 1 + (C/100)^3.5`)**: Confirmed smoothness, but draining $K$ with exponent `2.5` kept `#2–#10` too flat across `C = 32–75`.
2. **Option C — Legacy-Matched at `C = 30` (`K = 50(1 - (C/100)^1.5)^5`, `P = 1 + 0.85(C/100)^6`)**: Matched the piecewise curve closely at `C = 0, 30, 60, 100`, but needed a nested fractional exponent (`1.5`) solely to preserve 2025's lopsided `30 / 75` layout.
3. **Option D — Symmetric Quartic `(4, 4)` (`K = 48(1 - C/100)^4`, `P = 1 + (C/100)^4`, `C = 25` default)**: Introduced clean `25 / 50 / 75` quarter marks, which uncovered two empirical surprises (Section 4) and led to our final three overdrive finalists:
4. **Finalist 1 — `(3, 4)` Gentle Extremes (`K = 40(1 - C/100)^3`, `P = 1 + (C/100)^4`)**: Balanced quarter-step turnover, but mild extremes (`K(0) = 40`, `P(100) = 2`) where `#2` bar movement visually slowed down in `85–100`.
5. **Finalist 3 — `(6, 6)` Full Symmetric Overdrive (`K = 100(1 - C/100)^6`, `P = 1 + 2(C/100)^6`)**: Strong overdrive at both ends, *but* draining $K$ with a 6th power made the curve noticeably too conviction-oriented as early as `C = 35` (`#10` already down to `48.6%`, and `21.1%` by `C = 50`).
6. **Finalist 2 — `(4, 6)` Moderate Overdrive (`K = 64(1 - C/100)^4`, `P = 1 + 2(C/100)^6`)**: Selected (Section 5).

---

## 4. Surprises We Found Along the Way

### Surprise 1: Split-Half `RBO@25` Is Valid at Consensus—and Circular at Conviction
Our Stage 5 sensitivity pipeline uses **Monte Carlo split-half `RBO@25`** (randomly partitioning all publications into two disjoint halves 300–400 times and measuring Top-25 Rank-Biased Overlap between the two independent halves).

- **At Consensus (`C = 25`)**, split-half `RBO@25` is the right objective: it peaks broadly around `K ≈ 12–20, P ≈ 1` (`~47.7%` in 2026, `~38.4%` in 2025), confirming empirically that `K ≈ 20` maximizes out-of-sample critical agreement while keeping 100–200 song tails from swamping shorter lists.
- **Away from Consensus (`C = 50–100`)**, however, judging a curve by split-half `RBO@25` turned out to be **circular reasoning**. By construction, a single-publication `#1` pick can appear in *only one* of two disjoint halves (`0%` cross-half overlap). Any Conviction curve that legitimately surfaces passionate `#1` picks *must* reduce split-half `RBO@25`. Using split-half stability to evaluate `C = 50–75` was penalizing Conviction mode for doing its intended job.

### Surprise 2: Publication Weights Gate Single-List `#1`s Naturally
Once we dropped split-half `RBO` as a Conviction metric and inspected the actual 2025 and 2026 rankings at `C = 75` (`K = 0.25, P = 1.36`), we found that **publication weights (`0.50–1.00`) naturally regulate single-list `#1` entries**:
- Multi-list songs with `#1`s score `1.03–4.21` points and hold the Top 13 (`2026`) and entire Top 15 (`2025`).
- In **2026** at `C = 75`, only the two full-authority (`weight = 1.00`) single-list `#1` picks (*NYT Zoladz #1* Bedouine and *NPR #1* Mon Laferte, `1.00` pt each) enter at `#14–#15`; `0.50–0.80` weight single-list `#1`s land at `#21` to `#35+`.
- In **2025** at `C = 75`, **zero** single-list songs enter the Top 15 (the highest is `#16`, *Slant #1* PinkPantheress — *"Tonight"* at `weight = 0.90`).

### Surprise 3: Why Equal Exponents `(4, 4)` Decelerated Near `C = 100` While `(6, 6)` Rushed `C = 35`
Evaluating **Quarter-Step Pacing** (`RBO@25` across `0 → 25 → 50 → 75 → 100`) plus visual equalizer velocity explained why `K(C)` and `P(C)` wanted *different* polynomial degrees:
- $K(C)$ governs the **left and middle** of the slider (`C = 0 → 60`), transitioning from deep-list breadth (`K = 64`) through Consensus (`K ≈ 20` at `C = 25`) down to near-harmonic (`K ≈ 1.6` at `C = 60`). A **4th power** $(1 - C/100)^4$ drains $K$ smoothly without plunging `#5–#10` too early at `C = 35`.
- $P(C)$ governs the **right half and extreme right overdrive** (`C = 60 → 100`). A **6th power** $1 + 2(C/100)^6$ stays completely quiet across Consensus (`P = 1.0005` at `C = 25`, `P = 1.03` at `C = 50`), engages at Conviction (`P = 1.36` at `C = 75`, `#2 = 45.1%`), and then accelerates sharply through `C = 85–100` up to $P = 3.0$ (`1/r³`, `#2 = 12.5%`).

---

## 5. The Chosen Curve: Moderate Overdrive `(4, 6)`

$$W(r) = \left(\frac{1 + K}{r + K}\right)^P, \qquad K = 64\left(1 - \frac{C}{100}\right)^4, \qquad P = 1 + 2\left(\frac{C}{100}\right)^6$$

with default **Consensus at `C = 25`**, **Midpoint at `C = 50`**, and **Conviction at `C = 75`**.

### Key Landmarks & Empirical Performance (2025 & 2026)

| `C` | Landmark | `K` | `P` | `#2` | `#5` | `#10` | `#50` | `#100` | 2026 `RBO@25` vs. `C=25` | 2025 `RBO@25` vs. `C=25` |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`0`** | Left Overdrive (Deep Breadth) | `64.00` | `1.00` | `98.5%` | `94.1%` | `87.8%` | `56.9%` | `39.6%` | `90.2%` (`24/25`) | `93.8%` (`23/25`) |
| **`25`** | **Consensus (Default)** | `20.25` | `1.00` | `95.5%` | `84.2%` | `70.2%` | `30.2%` | `17.5%` | `100.0%` (`25/25`) | `100.0%` (`25/25`) |
| **`50`** | Balanced Midpoint | `4.00` | `1.03` | `82.9%` | `54.5%` | `34.6%` | `8.6%` | `4.5%` | `86.1%` (`21/25`) | `72.8%` (`22/25`) |
| **`75`** | **Conviction** | `0.25` | `1.36` | `45.1%` | `14.3%` | `5.8%` | `0.7%` | `0.3%` | `59.1%` (`12/25`) | `47.1%` (`15/25`) |
| **`100`** | Right Overdrive (`1/r³` `#1` Tally) | `0.00` | `3.00` | `12.5%` | `0.8%` | `0.1%` | `0.0%` | `0.0%` | `45.0%` (`10/25`) | `33.9%` (`13/25`) |

### Why It Works
1. **Zero disruption at default Consensus (`C = 25` vs. legacy `C = 30`)**: Because $K(25) = 20.25$ and $P(25) = 1.0005$ match legacy $K(30) = 20, P = 0$, **2025** has **`100.00%` `RBO@25`** (`25/25` identical Top-25 order, `50/50` Top-50 set) and **2026** has **`99.86%` `RBO@25`** (`10/10` identical Top-10 order, `25/25` Top-25 set, `50/50` Top-50 set, with only `#17 ↔ #18` swapping). Split-half stability (`47.70%` in 2026, `38.36%` in 2025) and every publication's Top-50 point share match to `0.0%`.
2. **Clean separation of roles without piecewise branches**: `(1 - C/100)^4` smoothly drains rank-smoothing $K$ across the left half while `(C/100)^6` keeps power-law steepness $P$ near `1.00` until the user crosses `C = 50` toward Conviction.
3. **Rewarding extreme overdrive at both ends**: Pushing to `C = 0` lifts broadly cited non-`#1` tracks (`+4` to `+8` spots into the Top 15/25) without letting 200-song lists swamp Top-50 shares; pushing past `C = 75` to `C = 100` accelerates cleanly into pure $1/r^3$ `#1`-passion tallying.
4. **One self-contained equation for the About modal**: Three clean integers (`64`, `4`, `6`, and `2`) with an immediate structural explanation—no `clamp`, no `max`, and no historical caveats required.
