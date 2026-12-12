# 2026 Stage 5 Report: Publication Groups, Source Weights, & the First 2026 Leaderboard

This report explains what we found after building the 2026 ranking engine, exporting [`site/data/2026/data.json`](../../../site/data/2026/data.json) (**965 unique songs** across **28 publications** and **1,450 citations**), and checking our publication groups, weights, and new single Ranking Curve slider against the real 2026 data.

> **Important note:** Per our agreement, I did **not** change any weights or publication group assignments in [`years/2026/sources.py`](../sources.py) yet. Everything below shows how our current setup behaves and highlights a few optional tweaks you can decide on.

---

## Executive Summary (TL;DR)

1. **Our simplified single-curve ranking math works cleanly—with zero boost multipliers needed.**
   - Even with 200-song lists left completely uncapped, **no long list hijacks the rankings** and **zero 1-list outlier songs sneak into the Top 25** anywhere from `t = 0` through `t = 75` (Conviction).
   - When we randomly split the 28 publications in half 300 times (14 lists vs. 14 lists) to see where two independent groups of critics agree best, agreement peaked **right at `t = 30`**—our exact default **Consensus** mark.
2. **Our 4 publication groups make intuitive sense, with only 1–2 optional moves to consider.**
   - **`Mainstream` (8 of 8 lists)** and **`Tastemakers` (9 of 10 lists)** form tight, unmistakable neighborhoods in the data.
   - **`Specialists`** don't overlap *with each other*—and that actually makes sense, because a country specialist (*Holler*) and an electronic/club specialist (*Resident Advisor*) dig into completely different worlds (`88%` and `84%` of their picks appear on no other list!).
   - **`Critical Authority`** (*Rolling Stone*, *The Guardian*, *NPR*, *LA Times*, *Vulture*) acts as a prestige bridge spanning both indie tastemakers and pop hits.
   - **Two optional group moves worth considering**:
     - ***Complex*** (currently in `Tastemakers`) overlaps nearly twice as much with *Rolling Stone*, *Billboard*, and *AP* as with guitar-indie `Tastemakers`—though keeping it in `Tastemakers` as a hip-hop/R&B tastemaker counterweight also makes total editorial sense.
     - ***Dazed*** (currently in `Specialists`) overlaps fairly heavily with *The Guardian*, *Rolling Stone*, and *Pitchfork* (`65%` shared songs), sitting on the border between `Specialists` and `Tastemakers`.
3. **No single publication is overpowering the Top 50, though `Tastemakers` as a group holds ~49% of the vote.**
   - Uncapped 200-song ***Consequence*** (`weight = 0.80`) earns just **`5.5%`** of the points in the Top 50—almost identical to 50-song *Stereogum* (`5.3%`) and *Complex* (`5.3%`), because 133 of *Consequence*'s 200 picks appear on no other list and `#101–#200` placements earn tiny curve points.
   - Unranked 60-song ***Rough Trade*** (`1.2%` of Top-50 points) and unranked 50-song ***ELLE*** (`1.9%`) stay modest automatically thanks to midpoint shadow ranks (`30.5` and `25.5`).
   - **One small weight quirk from 2025**: ***Paste*** published 100 songs in 2025 (`weight = 0.70`), whereas in 2026 *Paste* published a tighter **50-song** list—putting *Paste* (`0.70`) and *Stereogum* (`0.70`) noticeably below 50-song peers like *Slant* (`0.90`), *Complex* (`0.90`), and *The FADER* (`0.90`). Even if we bump *Paste* and *Stereogum* to `0.80–0.85` (or trim *Consequence* to `0.65`), **all 25 of the Top 25 songs remain the exact same 25 songs**.
4. **2026 has a runaway `#1` Song of the Year:**
   - **Tinashe — "Melatonin"** appears on **17 of the 28 lists** (`#1` at *Rolling Stone*, *Slant*, and *Dazed*; `#2` at *The Guardian* and *The FADER*; `#3` at *Pitchfork*) and finishes `#1` by a wide margin in both Consensus and Conviction.

---

## Question 1: Do Our 4 Publication Groups Fit the 2026 Data?

### Visuals
- [`01_publication_similarity_clustermap.svg`](01_publication_similarity_clustermap.svg) — *28×28 grid sorted automatically by shared songs and shared artists (not pre-sorted by our groups), with label colors showing our 4 groups.*
- [`02_publication_taste_map_2d.svg`](02_publication_taste_map_2d.svg) — *2D "Taste Map" (`Dim 1 × Dim 2`, `20.5%` variance) where publications that pick the same songs and artists sit close together.*
- [`06_publication_taste_3d_views.svg`](06_publication_taste_3d_views.svg) — *Static 3D Drop-Pin + Side Elevation (`Dim 1 × Dim 3`, `28.1%` 3D variance) splitting niche spokes like Country vs. Club apart.*
- [`06_publication_taste_space_3d.html`](06_publication_taste_space_3d.html) — *Interactive rotatable 3D+ browser viewer (`Dim 1..5` axis switcher + hover/click top-5 peer inspector).*

### How We Measured "Taste Similarity" Fairly Across Different List Sizes
Comparing a 10-song list (*Vulture*, *AP*, *EW*) against a 200-song list (*Consequence*) can be tricky if you divide by their combined total (`10 + 200`), which artificially makes short lists look dissimilar from everyone. Instead, we measured:
1. **Top-weighted song overlap**: Do two lists champion the same songs near the top of their rankings?
2. **Short-list overlap rate**: What percentage of the *shorter* list's songs also show up on the other list?
3. **Artist overlap**: Even when two critics pick different tracks off the same album (for example, Charli xcx has **7** different songs cited across 2026 lists, and Olivia Rodrigo, Phoebe Bridgers, Drake, Sophia Stel, and underscores each have **6**!), do the two publications champion the same artists?

### How to Read the 2D Taste Map Axes
To draw [`02_publication_taste_map_2d.svg`](02_publication_taste_map_2d.svg), we ran Classical Multidimensional Scaling (MDS—the distance-table equivalent of PCA) directly on the `28 × 28` overlap distances (`1 - similarity`), without feeding in any genre tags:
- **It's a multi-dimensional hub-and-wheel squashed onto 2D**: The first two dimensions capture **`20.5%`** (`10.9% + 9.6%`) of the full 28-way distance geometry (`Dim 3 = 7.6%`, `Dim 4 = 6.3%`, `Dim 5 = 5.5%`), because niche lists radiate outward from the shared pop/indie center along **separate perpendicular spokes** (country along one spoke, club/techno along a second, underground rap along a third).
- **Horizontal Axis (`Dimension 1`, `10.9%`)**: Cleanly separates **Indie & Alternative Critics** on the left (*Treble*, *Paste*, *Rough Trade*, *Exclaim!*, *Consequence*, *Pitchfork*, *Stereogum*) from **Pop, Rap & Mainstream Crossover** on the right (*Complex*, *LA Times*, *USA Today*, *AP*, *Billboard Staff*, *Rolling Stone*).
- **Vertical Axis (`Dimension 2`, `9.6%`)**: Correlates strongly (`r = -0.84`) with how much a publication overlaps with the rest of the field—separating the **Shared Consensus Core** at the bottom (*The Guardian*, *Slant*, *Consequence*, *EW*, *Billboard Staff*) from **High-Exclusivity Niche Spokes** at the top (*Gorilla vs. Bear*, *Resident Advisor*, *Holler*, *Crack*, *Rough Trade*). Notice the subtle gray nearest-neighbor lines: even though *Holler* (country) and *Resident Advisor* (club) both sit near the top because both have `>84%` 1-list exclusivity, no neighbor line connects them—they split apart in Dimension 3!

### What the Data Shows
Here are the strongest publication-to-publication overlaps in 2026:

| Publication Pair | Shared Songs | % of Shorter List's Songs Shared | % of Shorter List's Artists Shared | Overall Taste Similarity |
| :--- | :---: | :---: | :---: | :---: |
| **The Guardian ↔ Slant** | 15 | 56% | 65% | **0.55** |
| **The Guardian ↔ Pitchfork** | 15 | 56% | 80% | **0.53** |
| **Billboard Staff ↔ EW** | 5 (of 10) | 50% | **100%** | **0.52** |
| **Consequence ↔ Exclaim!** | 13 (of 20) | 65% | 79% | **0.47** |
| **The Guardian ↔ Billboard Staff** | 14 | 52% | 65% | **0.46** |
| **Billboard Staff ↔ USA Today** | 7 (of 12) | 58% | 70% | **0.40** |
| **Billboard Staff ↔ ELLE** | 19 (of 50) | 38% | 58% | **0.40** |
| **Rolling Stone ↔ AP** | 5 (of 10) | 50% | 60% | **0.39** |
| **Paste ↔ Pitchfork** | 18 | 36% | 60% | **0.38** |

And here is how each of our 4 editorial groups holds up:

1. **`Mainstream` (8 lists: *Billboard Staff, EW, ELLE, USA Today, Time Out, AP, Spotify Editors, Buzzfeed*) — Very cohesive.**
   - Every single one of these 8 outlets clusters cleanly in the pop/hitmaking neighborhood anchored by *Billboard Staff* and *EW*.
2. **`Tastemakers` (10 lists: *Pitchfork, Stereogum, Paste, Exclaim!, Consequence, Slant, Treble, The FADER, Gorilla vs. Bear, Complex*) — Cohesive indie core, plus *Complex*.**
   - 9 of the 10 sit tightly together around *Pitchfork*, *Stereogum*, *Paste*, *Exclaim!*, *Slant*, and *Consequence*.
   - ***Complex*** is the one outlier inside `Tastemakers`: its closest neighbors are *Rolling Stone* (`0.33`), *AP* (`0.33`), *Billboard Staff* (`0.32`), and *EW* (`0.24`), because *Complex* leans much heavier toward hip-hop, R&B, and crossover hits than guitar-indie blogs do.
3. **`Specialists` (5 lists: *Holler, Resident Advisor, Crack Magazine, Rough Trade, Dazed*) — Distinct niche spokes rather than one single clique.**
   - At first glance, an algorithm notices that `Specialists` rarely agree *with each other* (`Holler` and `Resident Advisor` share **0** songs!). Why? Because *Holler* covers country (`88%` of its songs appear on no other list), *Resident Advisor* covers club/electronic (`84%` unique to RA), *Rough Trade* curates indie record-shop cuts (`65%` unique), and *Crack* curates experimental/underground rap & electronic (`56%` unique).
   - That is actually the exact definition of a **Specialist** group in our UI: niche crate-diggers bringing unique discoveries from different corners of music.
   - The one borderline member is ***Dazed*** (20 songs, only `35%` unique), whose picks overlap more with *The Guardian*, *Rolling Stone*, and *Pitchfork* than with niche lists.
4. **`Critical Authority` (5 lists: *Rolling Stone, The Guardian, NPR, LA Times, Vulture*) — An institutional prestige group rather than a genre group.**
   - Musically, *The Guardian* leans toward `Tastemakers` (*Slant* & *Pitchfork*), *Rolling Stone* and *LA Times* lean closer to `Mainstream` (*Billboard* & *AP*), and *NPR* and *Vulture* span eclectic indie, jazz-rap, and pop.
   - Keeping `Critical Authority` as a prestige group in the Tune panel still makes great UX sense (especially once *The New York Times* lists arrive), because users recognize *"major newspapers & legacy institutions"* immediately even though those institutions span both indie and pop tastes.

> **Recommendation on Groups:** Keep all 4 group names and descriptions as-is. Optionally consider whether you want ***Complex*** to stay in `Tastemakers` (recommended if you want `Tastemakers` to include hip-hop tastemaking alongside indie rock) and whether ***Dazed*** should stay in `Specialists` or move to `Tastemakers`. Note that because we retired 2025's `Cluster Boost` multiplier, group labels **only** organize sliders in the Tune drawer and color badges in the UI—moving a source between groups does **not** alter any song's score by a single point.

---

## Question 2: Does Any Publication Have Too Much or Too Little Voting Power?

### Visual
- [`03_source_voting_power_and_exclusivity.svg`](03_source_voting_power_and_exclusivity.svg) — *Left: Each list's total length split into shared songs vs. 1-list unique picks. Right: Each publication's actual share of all points earned by the Top 50 songs.*

### Why "List Length" Doesn't Equal "Top-50 Voting Power"
Out of **965 unique songs** across all 28 lists:
- **756 songs (`78.3%`) appear on only 1 list.**
- **209 songs (`21.7%`) appear on 2 or more lists.**
- **Only 34 songs (`3.5%`) appear on 5 or more lists**—and those are the songs competing for the Top 50.

So a publication's real influence on the main leaderboard isn't how many deep cuts it prints at `#120–#200`; it's **what percentage of the points earned by the Top 50 songs come from that publication** (`Top-50 Point Share %`), and **how many Top-25 songs would change if we removed that publication completely** (`Leave-One-Out Top-25 Swaps`).

### Group-Level Voting Share (Out of 100% of Top-50 Points)

| Group | # of Lists | Avg Weight | Total Citations | Share of Consensus Top-50 Points (`t=30`) | Share of Conviction Top-50 Points (`t=75`) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Tastemakers** | 10 | 0.82 | 710 (49.0%) | **49.4%** | **50.2%** |
| **Critical Authority** | 5 | 0.98 | 207 (14.3%) | **25.5%** | **24.0%** |
| **Mainstream** | 8 | 0.58 | 353 (24.3%) | **18.1%** | **16.6%** |
| **Specialists** | 5 | 0.68 | 180 (12.4%) | **7.0%** | **9.2%** |

*(Note: Once pending December lists like New York Times, Time, Variety, The Independent, NME, and The Quietus are added, `Critical Authority` and `Mainstream` will naturally pick up a few more percentage points.)*

### Full 28-Publication Voting-Power Scorecard

*(Ordered from highest to lowest share of Consensus Top-50 points; an equal `1/28` share would be **`3.6%`** per list.)*

| Publication | Group | Type & Size | Current Weight | Unique Songs (`1-list %`) | Top-50 Songs Cited | **Consensus Top-50 Point Share** | Conviction Top-50 Share | Top-25 Songs Swapped If Removed |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Pitchfork** | Tastemakers | Ranked (100) | `1.00` | 43% | 27 / 50 | **9.3%** | 9.6% | 2 |
| **The Guardian** | Critical Auth. | Ranked (20+7) | `0.90` | **7%** | 20 / 50 | **8.8%** | 8.4% | 2 |
| **Rolling Stone** | Critical Auth. | Ranked (100) | `1.00` | 49% | 21 / 50 | **7.4%** | 6.6% | 1 |
| **Slant** | Tastemakers | Ranked (50) | `0.90` | 36% | 18 / 50 | **7.0%** | 7.0% | 1 |
| **Billboard Staff** | Mainstream | Ranked (100) | `0.70` | 39% | 23 / 50 | **5.7%** | 4.8% | 1 |
| **Consequence** | Tastemakers | Ranked (200) | `0.80` | 67% | 26 / 50 | **5.5%** | 5.4% | 4 *(at #22–#28 border)* |
| **Stereogum** | Tastemakers | Ranked (50) | `0.70` | 44% | 19 / 50 | **5.3%** | 4.5% | 2 |
| **Complex** | Tastemakers | Ranked (50) | `0.90` | 46% | 12 / 50 | **5.3%** | 5.0% | 1 |
| **Exclaim!** | Tastemakers | Ranked (20) | `0.70` | 15% | 13 / 50 | **4.7%** | 4.5% | 2 |
| **Paste** | Tastemakers | Ranked (50) | `0.70` | 32% | 13 / 50 | **3.8%** | 3.9% | 1 |
| **LA Times** | Critical Auth. | Ranked (20) | `1.00` | 55% | 7 / 50 | **3.5%** | 3.3% | 1 |
| **Spotify Editors** | Mainstream | Ranked (100) | `0.70` | 58% | 14 / 50 | **3.4%** | 4.0% | 1 |
| **The FADER** | Tastemakers | Ranked (50) | `0.90` | 62% | 8 / 50 | **3.1%** | 4.2% | 0 |
| **NPR** | Critical Auth. | Ranked (50) | `1.00` | 54% | 8 / 50 | **3.0%** | 3.4% | 1 |
| **Vulture** | Critical Auth. | Ranked (10) | `1.00` | 20% | 5 / 50 | **2.8%** | 2.4% | 1 |
| **Gorilla vs. Bear** | Tastemakers | Ranked (40) | `0.90` | 63% | 6 / 50 | **2.7%** | 3.1% | 1 |
| **Treble** | Tastemakers | Ranked (100) | `0.70` | 68% | 13 / 50 | **2.7%** | 3.0% | 1 |
| **Dazed** | Specialists | Ranked (20) | `0.60` | 35% | 8 / 50 | **2.4%** | 3.2% | 0 |
| **Resident Advisor** | Specialists | Ranked (50) | `0.80` | **84%** | 5 / 50 | **2.0%** | 2.5% | 1 |
| **ELLE** | Mainstream | Unranked (50) | `0.50` | 38% | 12 / 50 | **1.9%** | 1.1% | 0 |
| **EW** | Mainstream | Ranked (10) | `0.50` | 10% | 6 / 50 | **1.7%** | 1.7% | 0 |
| **Time Out** | Mainstream | Ranked (21) | `0.60` | 33% | 5 / 50 | **1.6%** | 1.8% | 0 |
| **Crack Magazine** | Specialists | Ranked (25) | `0.70` | 56% | 5 / 50 | **1.4%** | 2.7% | 0 |
| **AP** | Mainstream | Unranked (10) | `0.60` | 20% | 4 / 50 | **1.3%** | 1.6% | 0 |
| **Buzzfeed** | Mainstream | Ranked (50) | `0.50` | 60% | 7 / 50 | **1.3%** | 1.0% | 0 |
| **Rough Trade** | Specialists | Unranked (60) | `0.60` | 65% | 7 / 50 | **1.2%** | 0.9% | 0 |
| **USA Today** | Mainstream | Unranked (12) | `0.50` | 25% | 4 / 50 | **1.1%** | 0.7% | 0 |
| **Holler** | Specialists | Ranked (25) | `0.70` | **88%** | 0 / 50 | **0.0%** | 0.0% | 0 |

### Four Plain-English Takeaways on Weights

1. **Keeping *Consequence*'s full 200 songs uncapped is completely safe.**
   - Even with 200 songs (`weight = 0.80`), *Consequence* contributes only **`5.5%`** of Top-50 points—right in the middle of the pack! Two-thirds (`133/200`) of its list are unique deep cuts that enrich search and genre filtering further down the page without inflating the Top 50.
2. **Why *The Guardian* (`8.8%`) punches so high despite having only 20 ranked slots (+ 7 bundled songs):**
   - Only 2 of *The Guardian*'s 27 songs were unique to *The Guardian* (`93%` were shared by other lists, and **19 of its 20 ranked slots** landed in the other 27 lists' Top 100!). In short, *The Guardian*'s ballot happened to align with the rest of the critical world more closely than any other publication in 2026. Its 7 bundled runner-up tracks (scored at `shadow_rank = 15.5`) also added modest extra support to multi-track artists like Olivia Rodrigo, Slayyyter, and Fontaines D.C.
3. **Long unranked lists (*Rough Trade* 60 songs, *ELLE* 50 songs) don't need any extra penalty.**
   - Giving every pick on a 60-song unranked list the midpoint rank of `30.5` naturally keeps *Rough Trade* at `1.2%` of Top-50 points (and automatically drops it further to `0.9%` in Conviction mode, since unranked lists didn't take a stand on a `#1` song).
4. **One optional weight cleanup worth considering (*Paste* & *Stereogum* vs. *Slant*):**
   - In 2025, *Paste* published a 100-song list and had `weight = 0.70`. In 2026, *Paste* published a tighter **50-song** list, just like *Stereogum* (`0.70`), *Slant* (`0.90`), *Complex* (`0.90`), and *The FADER* (`0.90`).
   - Right now, *Slant* (`0.90`) has nearly double *Paste*'s (`0.70`) voting share (`7.0%` vs. `3.8%`).
   - **What happens if we test bumping *Stereogum* (`0.70 -> 0.85`) and *Paste* (`0.70 -> 0.80`), or trimming *Consequence* (`0.80 -> 0.65`)?**
     - We simulated both individually and combined: **all 10 of the Top 10 songs and all 25 of the Top 25 songs remain the exact same songs** (`98.8%–99.5%` Top-25 rank overlap; the only Top-10 movement is `#8` *Yung Miami — "Spend Dat"* and `#9` *Lana Del Rey — "White Feather Hawk Tail Deer Hunter"* trading places by `0.02` points!). That means the 2026 Top 25 is remarkably stable and not fragile to small weight judgment calls.

---

## Question 3: How Does the New Single Ranking Curve Slider (`0..100`) Behave, and What Is the 2026 Top 50?

### Visuals
- [`04_curve_split_half_sensitivity.svg`](04_curve_split_half_sensitivity.svg) — *How critic split-half agreement and 1-list outlier counts change as you drag the single Ranking Curve slider from `0` to `100`.*
- [`05_consensus_vs_conviction_movers.svg`](05_consensus_vs_conviction_movers.svg) — *Consensus (`t = 30`) vs. Conviction (`t = 75`) scatter plot and biggest rank movers.*

### What the "Split-Half Critic Test" Tells Us (in Plain English)
To test whether a slider setting finds a real critical consensus rather than random noise, we ran a simple experiment 300 times:
- Randomly deal our 28 publications into **Group A (14 lists)** and **Group B (14 completely different lists)**.
- Compute the Top 25 using only Group A, compute the Top 25 using only Group B, and measure how closely those two independent Top-25 lists match (`RBO@25`, a top-heavy overlap score from `0%` to `100%`).

| Slider Position `t` | Meaning | Rank #2 Value vs. #1 | Rank #10 Value vs. #1 | Rank #50 Value vs. #1 | Split-Half Critic Agreement (`RBO@25`) | 1-List Outliers in Top 25 | 1-List Outliers in Top 50 |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`0`** | Ultra-Flat Consensus | 98% | 85% | 51% | 47.4% | **0** | **0** |
| **`30` (Default)** | **Consensus Benchmark** | **95%** | **70%** | **30%** | **48.8% (Peak)** | **0** | **0** |
| **`50`** | Balanced Midpoint | 82% | 47% | 20% | 47.7% | **0** | **0** |
| **`75` (Snap Mark)** | **Conviction Benchmark** | **68%** | **28%** | **12%** | **42.8%** | **0** | **1** *(at #35)* |
| **`90`** | High `#1` Passion | 57% | 15% | 4% | 35.2% | 1 | 5 |
| **`100`** | Extreme `#1` Passion | 50% | 10% | 2% | 30.6% | 2 | 6 |

- **`t = 30` is the empirical sweet spot**: Agreement between independent halves of the music press peaks right at `t = 30` (`48.8%`), with an average of `8.2` citing lists per Top-25 song and **zero** 1-list songs in the Top 50.
- **`t = 75` (Conviction) stays clean without needing a `Consensus Boost` guardrail**: Even at `t = 75`, **zero** 1-list songs reach the Top 25 (averaging `8.1` lists per Top-25 song), while passionate `#1` picks on 4–7 lists jump sharply up the board. Only when a user deliberately drags past `85–100` do single-list `#1` statements break into the Top 25.

---

### Preview: The 2026 Consensus Top 30 (`t = 30`, Default) vs. Conviction Rank (`t = 75`)

| Cons. Rank | Conv. Rank | Shift | Artist — Song | Lists | Raw Score | Norm. Score | Highest Placements |
| :---: | :---: | :---: | :--- | :---: | :---: | :---: | :--- |
| **#1** | #1 | — | **Tinashe — Melatonin** | **17** | 10.03 | `1.000` | Rolling Stone#1 · Slant#1 · Dazed#1 · FADER#2 · Guardian#2 · Pitchfork#3 |
| **#2** | #2 | — | **Slayyyter — brand new chanel$** | **12** | 6.60 | `0.658` | Time Out#1 · Slant#2 · Paste#2 · Spotify Editors#2 · Exclaim!#5 · FADER#7 |
| **#3** | #3 | — | **ADÉLA — Nicole Kidman** | **12** | 6.03 | `0.601` | LA Times#1 · Billboard Staff#1 · EW#3 · AP~5.5 · Complex#6 · Guardian#8 |
| **#4** | #4 | — | **Olivia Rodrigo — the cure** | **10** | 5.71 | `0.569` | EW#1 · Billboard Staff#3 · Spotify Editors#4 · Slant#5 · Exclaim!#6 · Complex#9 |
| **#5** | #7 | -2 | **Madonna — Danceteria** | **11** | 4.88 | `0.487` | Guardian#3 · Buzzfeed#4 · Pitchfork#8 · Slant#9 · Billboard Staff#11 · Rolling Stone#17 |
| **#6** | #5 | +1 | **@ — Autosmile** | **10** | 4.27 | `0.426` | Pitchfork#1 · Guardian#6 · Stereogum#8 · Paste#10 · Exclaim!#13 |
| **#7** | #17 | -10 | **Slayyyter — DANCE...** | **10** | 3.98 | `0.396` | USA Today~6.5 · Slant#7 · Billboard Staff#14 · Guardian~15.5 · Pitchfork#23 |
| **#8** | #13 | -5 | **Yung Miami — Spend Dat** | **8** | 3.87 | `0.386` | Complex#3 · AP~5.5 · Stereogum#9 · Rolling Stone#10 · Billboard Staff#25 |
| **#9** | #15 | -6 | **Lana Del Rey — White Feather Hawk Tail Deer Hunter** | **9** | 3.86 | `0.385` | Slant#3 · AP~5.5 · Guardian#18 · Stereogum#23 · Pitchfork#25 |
| **#10** | #19 | -9 | **Robyn — Talk To Me** | **9** | 3.84 | `0.383` | Guardian#5 · Consequence#11 · Stereogum#16 · NPR#18 · Slant#18 |
| **#11** | **#6** | **+5** | **Olivia Rodrigo & Chappell Roan — expectations (feat. Chappell Roan)** | **7** | 3.64 | `0.363` | Guardian#1 · Exclaim!#2 · Stereogum#7 · NPR#9 · Treble#19 |
| **#12** | #16 | -4 | **Kacey Musgraves — Dry Spell** | **9** | 3.61 | `0.360` | EW#2 · Billboard Staff#4 · NPR#8 · Exclaim!#17 · Slant#25 |
| **#13** | #20 | -7 | **Kim Petras — Brutalist** | **8** | 3.60 | `0.359` | Slant#4 · Pitchfork#11 · FADER#12 · Paste#12 · Guardian#16 |
| **#14** | **#9** | **+5** | **KAROL G, Judeline, & rusowsky — BbY WOW** | **7** | 3.51 | `0.350` | Rolling Stone#2 · Complex#4 · AP~5.5 · Spotify Editors#8 · Billboard Staff#19 |
| **#15** | #14 | +1 | **Drake — Janice STFU** | **7** | 3.47 | `0.346` | Complex#2 · Rolling Stone#5 · LA Times#14 · GvsB#27 · Stereogum#39 |
| **#16** | **#11** | **+5** | **Phoebe Bridgers — Lost Boys** | **7** | 3.28 | `0.327` | Treble#1 · Slant#6 · Guardian#7 · Billboard Staff#21 · Pitchfork#30 |
| **#17** | **#10** | **+7** | **Don Toliver — E85** | **7** | 3.21 | `0.320` | Complex#1 · USA Today~6.5 · LA Times#16 · Rolling Stone#22 · Billboard Staff#36 |
| **#18** | #25 | -7 | **Grace Ives — Stupid Bitches** | **8** | 3.01 | `0.300` | Guardian#10 · Pitchfork#12 · Paste#14 · Slant#20 · Spotify Editors#39 |
| **#19** | #26 | -7 | **Charli xcx — SS26** | **6** | 2.91 | `0.290` | LA Times#7 · Guardian#11 · Rolling Stone#12 · Slant#38 · FADER#39 |
| **#20** | **#12** | **+8** | **PISS — blocking a scene you can't remember** | **5** | 2.89 | `0.288` | Paste#1 · Exclaim!#3 · NPR#7 · Consequence#12 · Treble#40 |
| **#21** | #24 | -3 | **Olivia Rodrigo — stupid song** | **6** | 2.83 | `0.282` | Consequence#3 · Stereogum#13 · Guardian~15.5 · Slant#21 · Crack#21 |
| **#22** | #28 | -6 | **underscores — The Peace** | **6** | 2.67 | `0.267` | Pitchfork#4 · Consequence#9 · Stereogum#22 · Slant#24 · ELLE~25.5 |
| **#23** | **#8** | **+15** | **Jump Source, Patrick Holland, Priori, Helena Deland, & Ross Meen — Shattered** | **5** | 2.67 | `0.266` | RA#1 · GvsB#2 · Stereogum#3 · Pitchfork#72 · Treble#85 |
| **#24** | #34 | -10 | **Fontaines D.C. — Marianne** | **5** | 2.49 | `0.248` | Spotify Editors#7 · Treble#7 · Exclaim!#12 · Guardian~15.5 · Consequence#21 |
| **#25** | **#18** | **+7** | **Kelela — idea 1** | **5** | 2.47 | `0.246` | Vulture#1 · Stereogum#17 · Billboard Staff#23 · Pitchfork#26 · Consequence#41 |
| **#26** | #39 | -13 | **xaviersobased, Skrillex, & Dylan Brady — Party At My Place** | **5** | 2.40 | `0.240` | FADER#9 · Crack#12 · Pitchfork#13 · Complex#34 · RA#35 |
| **#27** | #37 | -10 | **Fine — Everything in the shade** | **6** | 2.36 | `0.236` | GvsB#4 · Dazed#16 · Pitchfork#18 · Rough Trade~30.5 · Paste#43 |
| **#28** | #43 | -15 | **Star Moles — Born Again** | **6** | 2.28 | `0.228` | Crack#7 · Exclaim!#7 · Pitchfork#20 · Rough Trade~30.5 · Consequence#49 |
| **#29** | **#23** | **+6** | **Fontaines D.C. & ROSALÍA — Where Is Gone?** | **4** | 2.25 | `0.224` | Time Out#2 · Guardian#4 · Dazed#5 · Slant#29 |
| **#30** | #31 | -1 | **300SkullsAndCounting & Jenny Sparks — The Ballad of St Nick's Park** | **4** | 2.21 | `0.220` | Dazed#3 · Pitchfork#5 · Guardian#13 · Rough Trade~30.5 |

### Fun Movers When You Slide from Consensus (`t = 30`) to Conviction (`t = 75`)
- **Passionate `#1` Risers**:
  - **Jump Source et al. — "Shattered"**: Jumps **`#23 -> #8` (`+15`)** thanks to `Resident Advisor #1`, `Gorilla vs. Bear #2`, and `Stereogum #3`.
  - **L'Rain — "soulless cycle"**: Jumps **`#50 -> #27` (`+23`)** thanks to `Stereogum #1` and `Paste #4`.
  - **Massive Attack & Tom Waits — "Boots on the Ground"**: Jumps **`#55 -> #29` (`+26`)** thanks to `Consequence #1`.
  - **Worldpeace DMT — "Stratocaster"**: Jumps **`#75 -> #32` (`+43`)** thanks to `The FADER #1`.
  - **Erika de Casier — "Whispers"** (`GvsB #1`, `#38 -> #22`, `+16`) and **Angine de Poitrine — "Fabienk"** (`Exclaim! #1`, `#32 -> #21`, `+11`) both break into the Conviction Top 25.
- **Broad Consensus Pillars** (loved across 8–10 lists without a `#1` crown):
  - **Slayyyter — "DANCE..."** (`10` lists, best rank `6.5`, `#7 -> #17`) and **Robyn — "Talk To Me"** (`9` lists, best rank `#5`, `#10 -> #19`) hold Top-10 spots in Consensus before making room for `#1`-crowned obsessions in Conviction.

---

## Decisions for Your Review

Everything is exported, tested, and ready for Stage 6 (building the interactive web app in `site/`). Before or after merging PR #5, let me know if you want any of these optional adjustments in [`years/2026/sources.py`](../sources.py):

1. **Keep all current weights & groups as-is** *(recommended default—already very well balanced, and the Top 25 is rock-solid)*, **OR**:
2. **Optional small weight parity tweak**: Bump 50-song ***Paste*** (`0.70 -> 0.80`) and/or ***Stereogum*** (`0.70 -> 0.80`) closer to 50-song *Slant* (`0.90`), or nudge 200-song ***Consequence*** (`0.80 -> 0.70`).
3. **Optional group label tweak**: Keep ***Complex*** in `Tastemakers` and ***Dazed*** in `Specialists`, or move *Complex* -> `Mainstream` / *Dazed* -> `Tastemakers`.
