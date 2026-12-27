# 2026 AI Engineering Retrospective — The Stereo Record

> **Model & Runtime Context**: Written by **Gemini Carbon (Medium effort mode)** running in **Antigravity CLI** on December 27, 2026, reflecting on the end-to-end design, experimentation, implementation, and shipping of **The Stereo Record** (`consensus-best-songs`) from initial commit (`9d63747`, December 10, 2026) through release `v1.0.26` (PR `#133`, December 27, 2026).

---

## Executive Summary

Over 18 days in December 2026 (**254 commits**, **~100 merged PRs**, and **27 production releases** from `v1.0.0` to `v1.0.26`), we rebuilt *Consensus Best Songs* from the ground up into **[The Stereo Record](https://www.thestereorecord.com/)**—an evergreen, multi-year publication and interactive ranking platform covering **1,160 songs across 35 critic lists in 2026** (`1,780` citations) and a backfilled **882 songs across 29 lists in 2025** (`1,438` citations).

Rather than porting forward the 2025 repository's 340-cell Jupyter notebook and multi-boost ranking heuristics, we treated every major subsystem—ranking math, entity resolution, off-Spotify media hydration, review quote extraction, visual identity, and browser architecture—as an explicit hypothesis to test. The result is a **~45,000-line** repository (Python 3.13 pipeline + unit/Playwright test suite + zero-build Vanilla HTML/CSS/JS frontend + local BTL personal ranker) backed by **150 offline unit tests**, **91 Playwright E2E / Python–JS parity / axe WCAG AA tests**, and **Linux Docker visual regression snapshots**, with total annual LLM/verifier API hydration cost under **$0.65 per year**.

---

## 1. What We Built & Timeline

### Release & Milestone Arc (Dec 10 – Dec 27, 2026)

| Window | Releases | Core Deliverables |
| :--- | :--- | :--- |
| **Days 1–3**<br>*(Dec 10–12)* | Pre-`v1.0` (`PR #1`–`#16`) | Repo architecture & [`PLAN.md`](../../docs/PLAN.md); 27 initial BeautifulSoup parsers; Stage 2 `RapidFuzz + TypeSafe Jev` Spotify canonicalization; Stage 3 Apple Music, YouTube Music/Video, Bandcamp/SoundCloud, & official playlist cross-audit; Stage 4 `Claude Haiku 5.5` verified quote extraction; Stage 5 overlap clustering & 3D taste-space viewer; `v1.0` static web app; Playwright E2E/parity/axe/Docker visual suite; local **Personal Listening Tracker & BTL Pairwise Ranker** ([`personal/`](../../personal/)). |
| **Days 5–9**<br>*(Dec 14–18)* | `v1.0.0` – `v1.0.7`<br>(`PR #17`–`#41`) | Public `v1.0.0` launch; live SVG decay curve & 8-bar rank equalizer in *Tune Ranking*; multi-color category & ghost shadow-rank SVG icons; rebrand to **The Stereo Record** (`thestereorecord.com`) with *Midnight Blue Note* palette and stereo waveform logo; **2025 edition backfill (`/2025/`)** + multi-year switcher + `308` year-domain redirects; replacement of piecewise curve math with **Zipf–Mandelbrot `(4, 6)`** (`C = 25` Consensus default). |
| **Days 10–14**<br>*(Dec 19–23)* | `v1.0.8` – `v1.0.18`<br>(`PR #43`–`#75`) | Page-load waterfall & CLS optimization; `sitemap.xml` & `robots.txt`; continuous **YouTube Mini-Player** + mobile landscape theater view; *Daylight Ivory* Light mode (`Auto / Light / Dark`); full UI copy overhaul via [`SITE_COPY.md`](../../docs/SITE_COPY.md); **Artist Acclaim Boost** (`?artist_boost=1`) & **One Song Per Artist** (`?one_per_artist=1`); automated 3-step **Bandcamp hydration**; expansion to **35 lists** (*NYT*, *NME*, *Independent*, *Variety*, *The Quietus*, *POW*) with `1.00/0.90` weight calibration & `100%` genre coverage; collapsible `/` **Search & Genre/List Filter Bar**; removal of vendored `lite-youtube` in favor of native `<button> + <picture>` card playback. |
| **Days 15–18**<br>*(Dec 24–27)* | `v1.0.19` – `v1.0.26`<br>(`PR #77`–`#133`) | Play-only auto-docking Mini-Player & uninterrupted playback across filter exclusions; `+Acclaim` card badges; 9-part **[2026 Year in Data](YEAR_IN_DATA.md)** report, 16 SVG charts, `cross_year.json` 2025/2026 split-hit analysis, crawlable `/<year>/year-in-data/` peer view, & Top-25 `ItemList` JSON-LD; muted `0.00`-weight source dimming; custom-ranking sharing banner; **Stage 3 Apple Music ISRC promotion** (`100%` multi-list ISRC coverage); standalone **`uv run check-links`** media auditor; mobile `44×44px` touch-target & unified live-tune bar polish; comprehensive runtime/a11y/CSP/SEO audits (`PR #104`, `#130`, `#131`); `#artist-song` permalinks (`PR #133`). |

### Major Subsystems Built

1. **5-Stage Resumable Python Data Pipeline ([`python/src/consensus_songs/`](../../python/src/consensus_songs/))**:
   - **Stage 1 (`years/<year>/parsers/`)**: 34 year-isolated BeautifulSoup parsers for 2026 (plus 28 for 2025) extracting normalized artist/title credits, prose blurbs, embedded platform seeds, and per-song `#anchor` review deep links into typed `ParsedEntry` records.
   - **Stage 2 (`matching/spotify.py`, `verifier.py`, `systemone.py`)**: Dual-pass entity canonicalizer running deterministic RapidFuzz heuristics alongside hosted `TypeSafe Jev` multi-candidate evaluation across every query, cross-checking critic-embedded Spotify tracks independently rather than trusting them blindly, preferring explicit album editions, and routing disagreements to `review_queue.csv`.
   - **Stage 3 (`matching/media.py`, `apple_music.py`, `youtube.py`, `bandcamp.py`, `genres.py`, `playlists.py`)**: Multi-platform hydration achieving `98.4%+` playable YouTube & Apple Music coverage, `100%` normalized genre coverage across all `2,042` 2025+2026 tracks, collision-safe promotion of verified Apple Music ISRCs onto off-Spotify releases (`100%` ISRC coverage across multi-list 2026 songs for Soundiiz/TuneMyMusic exports), automated Bandcamp discovery covering `64.3%` of off-Spotify tracks, and read-only cross-audits against official publication playlists.
   - **Stage 4 (`quotes.py`)**: Structured pull-quote extraction with `Claude Haiku 5.5` (`effort="high"`) paired with deterministic forward-order normalized-substring verification (`verify_quote`), yielding `1,481` verified quotes in 2026 and `1,352` in 2025 with zero hallucinated or paraphrased text.
   - **Stage 5 & Operations (`ranking.py`, `site_shells.py`, `link_checker.py`, `analysis/`)**: Pure-formatter `DataJson` builder with Pydantic schema validation, static per-year HTML shell & JSON-LD generator, overlap MDS/clustering & Monte Carlo split-half calibration, and a standalone live link-rot & YouTube embeddability CLI (`uv run check-links`).
2. **Zero-Build Static Web App ([`site/`](../../site/))**:
   - Semantic HTML5, vanilla ES6+ JavaScript, modern `@layer` CSS (`reset, base, layout, components, skins`), self-hosted WOFF2 fonts, and sparse query-string persistence (`URLSearchParams` + `history.replaceState` writing only non-default parameters).
   - Sub-5ms client re-ranking across `1,160` songs on slider `input` events, two peer views (`#ranking-view` and `#year-data-view`) with scroll restoration, a single persistent `youtube-nocookie.com` `#mini-player` transitioning seamlessly across `card`, `docked`, and mobile `landscape` modes, and strict SHA-256-pinned Content Security Policy (`script-src 'self' 'sha256-...'`, zero `'unsafe-inline'`).
3. **Empirical Music Journalism & Interactive Data Views**:
   - Full 9-section [`YEAR_IN_DATA.md`](YEAR_IN_DATA.md) study, 16 publication-grade SVGs, [`ARTISTS.md`](ARTISTS.md), [`EXCLUSIVE_SONGS.md`](EXCLUSIVE_SONGS.md), and the standalone rotatable **[3D Publication Taste & Contrast Space](analysis/06_publication_taste_space_3d.html)** with `Shift+Click` pairwise publication contrast.
4. **Personal Listening Tracker & BTL Pairwise Ranker ([`personal/`](../../personal/))**:
   - Built early (Dec 12) so the project's primary user motivation—actually listening through undiscovered December picks and forming a personal ranking—worked live throughout December via keyboard-driven inbox triage and Batch MAP Bradley-Terry-Luce 15-matchup sprints.

---

## 2. Experiments We Ran (and What They Changed)

One of the defining patterns of the 2026 project was running controlled experiments—either quantitative model benchmarks or self-contained browser labs under [`years/2026/experiments/`](experiments/)—before committing to production architectures.

### A. Mathematical & Pipeline Experiments

1. **2025 Ranking Engine Post-Mortem ([`docs/RANKING_REVIEW_2025.md`](../../docs/RANKING_REVIEW_2025.md))**:
   - *Question*: Did 2025's four multiplicative boosts (`Podium #1/#2/#3`, `Provocation`, `Cluster`, `Consensus`) improve ranking quality, or just create edge-case anomalies?
   - *Finding*: They created five concrete bugs—including a right-censoring paradox where *Provocation Boost* gave `0%` to two `#1` picks + 26 omissions while rewarding two lukewarm `#24.5 + #200` picks `+17.6%`, and super-linear distortion where `#195` on a 200-song list multiplied `#1` points earned elsewhere. Stripping all multipliers preserved **50/50** Consensus Top-50 songs and **49/50** Conviction Top-50 songs.
   - *Decision*: Retired every global multiplier in favor of a purely additive model $\text{Score}(i) = \sum_s w_s \cdot W(r_{i,s};\, C)$ where every citation row in *Ranking Details* sums transparently to the song's total.

2. **Stage 2 Entity-Matching Verifier Bakeoff & Prompt Ablations ([`docs/VERIFIER_EXPERIMENT_2026.md`](../../docs/VERIFIER_EXPERIMENT_2026.md))**:
   - *Setup*: Hand-labeled a blind 39-row ground-truth benchmark before running any learned model, then compared deterministic **`RapidFuzz`**, hosted **`TypeSafe Jev` (`jev-1.14.0`)**, and local Apple Silicon **`Kev-4B` (8-bit MLX on M4)** across `1,086` unique Spotify queries, followed by context-length (`280` vs. `4,000` chars) and `1-Question` vs. `3-Question` `/v1/systemone` branch-isolation ablations.
   - *Findings*:
     - `Jev` hit **`97.4%` (`38/39`)** literal recording accuracy in **`15.1s` for `$0.0455`** (vs. `82.1%` for `RapidFuzz` and `94.9%` in `~65 min` projected sequential M4 runtime for `Kev-4B`).
     - Running `Jev` across *all* queries (not just `RapidFuzz < 0.95` fallbacks) caught real dataset bugs where RapidFuzz was overconfident or blind: connecting *Resident Advisor*'s `"Steve — Steve Goes to a Party"` to *Suzanne Ciani* via the review prose, and catching *Time Out*'s `"Fcukers — LUCKY"` splitting onto the `"lucky2"` remix instead of `"L.U.C.K.Y"`.
     - **The Single-Question Overload Dilemma**: Across all `1,086` queries, a single `choice` question (`1Q-Song`) agreed **100.0%** with `3Q`'s `best_candidate` (empirically confirming `/v1/systemone` causal branch isolation), *but* scored `0.95–0.96` on Live/Demo/Radio Mix substitutions; conversely, folding version strictness into `"none"` (`1Q-Strict`) dropped benchmark accuracy from `92.3%` to `79.5%` by discarding valid Live/Demo-only 2026 releases.
   - *Decision*: Shipped the 4-branch `RapidFuzz (>= 0.98) + Jev` ensemble with orthogonal `choice` (entity ID) + `is_exact_version` (`noul`) heads, and reused that exact pattern across Stage 3 Apple Music, YouTube, and Bandcamp verification.

3. **Stage 4 Quote-Extraction Model Bakeoff ([`docs/QUOTE_EXPERIMENT_2026.md`](../../docs/QUOTE_EXPERIMENT_2026.md))**:
   - *Setup*: Audited all `6` substring verification failures out of `1,375` blurbs in 2025—finding that `3/6` were BeautifulSoup inline-tag whitespace artifacts (`choke enough 's`, `Janet Jackson -esque`) present in **`30.4%`** of 2026 blurbs, and `3/6` were ambiguous `[bracket]` / `" ... "` rules. Upgraded `verify_quote()` and ran a 4-way stratified 40-blurb bakeoff comparing **`gemini-4-hydrogen` (`low`, `medium`)** vs. **`claude-haiku-5-5` (`medium`, `high`)**.
   - *Findings*: All four configurations achieved **`100.0%` (`140 / 140`) first-try substring verification** once `verify_quote()` normalized inline-HTML punctuation spacing. Raising `Claude Haiku 5.5` from `medium` to `high` effort improved `18 / 40` quotes (tighter `<= 136`-char cuts, cleaner `" ... "` parenthetical compression) while costing **`$0.59` for the entire corpus** (`~11.5×` cheaper and `2.5×` faster than `gemini-4-hydrogen`).
   - *Decision*: Standardized on `claude-haiku-5-5` (`effort="high"`) + deterministic bare-verb/copula polish in `verify_quote()`, achieving `1,236 / 1,236` (`100.0%`) first-pass verification on the full run and removing the extra `google-genai` dependency.

4. **Ranking Curve Lab: Piecewise Interpolation to Zipf–Mandelbrot `(4, 6)` ([`experiments/curve_comparison/`](experiments/curve_comparison/RETROSPECTIVE.md))**:
   - *Catalyst*: Writing down the initial 3-branch piecewise curve equation for the *About* modal exposed 7 magic constants, asymmetric `30 / 75` landmarks, and an `11×` slope kink on rank `#2` right at the default `C = 30`.
   - *Surprises discovered in the interactive curve lab*:
     1. Monte Carlo split-half `RBO@25` is the right objective at Consensus (`K ≈ 20`), *and mathematically circular at Conviction* (since a 1-list `#1` pick can appear in only one disjoint half).
     2. Publication weights (`0.50–1.00`) naturally regulate 1-list `#1` entries at Conviction (`C = 75`) without artificial caps.
     3. Equal polynomial degrees `(4, 4)` decelerated near `C = 100` while `(6, 6)` rushed Conviction as early as `C = 35`—leading to asymmetric exponents **`(4, 6)`** ($K = 64(1 - C/100)^4$, $P = 1 + 2(C/100)^6$), which preserved `99.86%`–`100.00%` Top-25 Consensus stability while giving smooth, responsive overdrive to both ends of the track.

### B. Interactive Frontend & Visual Design Labs

5. **Curve Visualization Lab ([`experiments/consensus_visualizations/`](experiments/consensus_visualizations/index.html))**: Compared 5 real-time SVG curve/bar representations across 2-column, 540px modal, and 340px mobile containers, proving logarithmic rank spacing was essential so ranks `#1–#10` did not slam against the left axis at high Conviction.
6. **Brand, Logo & Theme Exploration Labs ([`experiments/brand_exploration/`](experiments/brand_exploration/index.html) & [`experiments/theme_exploration/`](experiments/theme_exploration/index.html))**: Built hot-swappable HTML sandboxes testing waveform vs. vinyl marks (`W10` 3+3 stereo waveform won), typography pairings (`Sora` + `Inter` + `JetBrains Mono`), dark palettes (*Listening Room*, *Midnight Blue Note*, *Neutral Slate*), and daylight skins (*Archival Liner Notes*, *Teenage Engineering OP-1*, *Hyperpop Y2K*), directly shaping the rebrand to **The Stereo Record** and *Daylight Ivory* light mode.
7. **Category & Shadow-Rank SVG Icon Lab ([`experiments/category_icons/`](experiments/category_icons/index.html))**: Prototyped multi-tone inline SVG category badges (*Critical Authority*, *Tastemakers*, *Mainstream*, *Specialists*) and the ghost shadow-rank icon across palettes before replacing emoji/text markers.

---

## 3. What Went Well

1. **Deleting complexity upfront rather than migrating it**:
   Starting with [`RANKING_REVIEW_2025.md`](../../docs/RANKING_REVIEW_2025.md) and [`PLAN.md`](../../docs/PLAN.md) meant v1.0 was *simpler* than 2025 on the axes that caused bugs (1 curve slider instead of two formulas + 4 boost multipliers; isolated `consensus_songs` modules + stage checkpoints instead of one 340-cell notebook; zero-framework CSS `@layer` instead of overriding Pico CSS). That clean foundation made later features—hybrid *Guardian* shadow ranks, Artist Acclaim Boost, 2025 backfill, and muted `0.00`-weight dimming—drop in without combinatorial special cases.

2. **Pairing narrow AI judgment with deterministic verification gates**:
   Every place an LLM or decision model touched data (`TypeSafe Jev` in Stages 2–3, `Claude Haiku 5.5` in Stage 4), deterministic code had the final word: `verify_quote()` checked advancing normalized character offsets, RapidFuzz + scraped-ISRC checks gated auto-accepts, ISRC promotion checked for cross-song collisions while preserving `stage2_canonical_id`, and human CSV override tables (`manual_overrides.csv`, `media_overrides.csv`, `quote_overrides.csv`) sat cleanly on top of disk caches. We got the semantic recall of frontier models (cross-script Japanese titles, review-prose alter egos, literary clause trimming) with zero silent hallucinations and instant `$0.00` deterministic rebuilds.

3. **Executable parity and schema guardrails**:
   Treating [`schema.py`](../../python/src/consensus_songs/schema.py) (`DataJson`, `CrossYearJson`) and [`ranking.py`](../../python/src/consensus_songs/ranking.py) as executable contracts—verified against `site/app.js` in Playwright score-parity tests across randomized curves, weights, boosts, and filters—meant Python analyses (`YEAR_IN_DATA.md`, JSON-LD Top 25) and browser rankings never drifted in score math. Similarly, extracting [`docs/SITE_COPY.md`](../../docs/SITE_COPY.md) before the handcrafted copy pass (`PR #56`) let us edit every heading, tooltip, and modal string holistically in one place.

4. **Browser-based design sandboxes (`years/2026/experiments/`)**:
   Static screenshots and prose descriptions are poor tools for evaluating slider feel, logarithmic decay curves, or color palettes. Spinning up standalone zero-build HTML labs where sliders could be dragged and themes toggled with number keys (`0`–`6`) turned subjective design debates into fast, concrete A/B choices without destabilizing `site/`.

5. **Turning real-world editorial quirks into first-class features**:
   December music journalism is messy: *The Guardian* bundled 7 runner-up songs by repeat artists into single Top-20 slots; *Charli xcx* and *Phoebe Bridgers* split votes across 8 tracks each; 28 cited underground tracks weren't on Spotify; 7 late-2025 releases split votes across the 2025 and 2026 Decembers; and YouTube videos suffered regional/age restrictions or link rot. Instead of hacking one-off patches, each quirk produced a clean, reusable capability (`uses_shadow_rank`, `?artist_boost=1`, Wikidata+Serper Bandcamp hydration + Apple ISRC promotion, `cross_year.json`, and `uv run check-links`).

6. <a id="circular-reasoning"></a>**Catching our own circular-reasoning trap when evaluating the Conviction curve ([`experiments/curve_comparison/RETROSPECTIVE.md`](experiments/curve_comparison/RETROSPECTIVE.md))**:
   - *Background from 2025*: In 2025 ([`docs/RANKING_REVIEW_2025.md`](../../docs/RANKING_REVIEW_2025.md)), evaluating parameter sensitivity by comparing `Ranking(K)` against the full-dataset default `Ranking(K = 20)` had been recognized as circular (`K = 20` trivially agrees `100%` with itself). To break that circularity, the sensitivity pipeline adopted **300-trial Monte Carlo split-half `RBO@25`**—randomly partitioning publications into two disjoint halves (Half A vs. Half B) and measuring out-of-sample Top-25 agreement between independent groups of critics.
   - *The 2026 trap*: When comparing candidate Zipf–Mandelbrot curves for 2026 (`Option B` gentle `(2.5, 3.5)` vs. `Option D` steeper `(4, 4)`), I initially applied that trusted split-half `RBO@25` metric across the entire `C = 0..100` slider—and initially argued in favor of gentler Conviction decay because steeper curves caused split-half `RBO@25` to drop faster across `C = 50..75`.
   - *Catching the circularity*: At Consensus (`C = 25`), split-half `RBO@25` is genuinely non-circular because Consensus *means* broad cross-outlet agreement (`K ≈ 20` empirically maximizes cross-half overlap). At Conviction (`C = 50..100`), however, grading a curve by split-half `RBO@25` is mathematically circular against Conviction's purpose: Conviction exists to surface passionate `#1` critic obsessions, including bold `#1` picks championed by only 1 or 2 outlets. Under any disjoint split of publications into Half A and Half B, a 1-list `#1` song can *only ever exist in one half* (`0%` possible cross-half overlap by set construction), and a 2-list song lands in opposite halves only ~50% of the time. Any Conviction curve that actually elevates `#1` passion picks *must* reduce split-half `RBO@25`—so using split-half stability to judge `C = 50..75` was implicitly defining *"good ranking = multi-list consensus"* everywhere on the slider and penalizing Conviction mode for not behaving like Consensus mode.
   - *What it unlocked*: Dropping split-half `RBO@25` as a Conviction metric and inspecting the `C = 75` leaderboards and quarter-step pacing (`0 -> 25 -> 50 -> 75 -> 100`) directly showed that the gentle curve had been far too flat in Conviction precisely because split-half `RBO` rewarded keeping `K` artificially high—and revealed that publication weights (`0.50–1.00`) already gated 1-list `#1` outliers naturally (multi-list `#1`s held `#1–#13` in 2026 and `#1–#15` in 2025, with only full-weight `1.00` *NYT Zoladz* and *NPR* `#1`s entering at `#14–#15`), leading directly to the final **Zipf–Mandelbrot `(4, 6)`** curve.

---

## 4. What Could Have Gone Better

1. **Cross-cutting state drift as the frontend grew into a two-view, multi-overlay SPA**:
   In `v1.0.0`, `site/app.js` rendered a single filtered song list with four modals. By `v1.0.22`, it managed **two peer views** (`#ranking-view` and `#year-data-view`), **persistent chrome** (`#mini-player` in 3 modes, `#live-tune-bar`), **six distinct song-exclusion mechanisms** (`q`, `genre`, `list`, `min_sources`, `one_per_artist`, and `weight == 0` muted sources), and **dual HTML renderers** (`renderYearInDataModal()` in JS vs. `render_year_in_data_body_html()` in `site_shells.py`).
   During rapid feature PRs, we repeatedly updated one code path while overlooking an interacting sibling path—issues we later uncovered and fixed in our Dec 26–27 bug audits (`PR #104`, `#130`, `#131`):
   - Clicking an artist or publication filter inside *Year in Data* (`yd-filter-artist`, `yd-filter-list`) originally didn't clear conflicting active exclusions from the ranking view.
   - Custom `?n=` URL limits interacted poorly with fixed 25-step `"Show 25 More"` increments until unified under `getNextDisplayLimit()`.
   - Subtle formatting differences (`jsRound()` half-to-even vs. `Math.round`, `toLocaleString("en-US")` thousands separators) briefly emerged between `site/app.js` and `site_shells.py` before we added automated DOM parity tests (`PR #105`).
   - On `popstate` (browser Back/Forward), view transitions updated the main canvas while leaving open `<dialog>` modals out of sync.

2. **Deferring PR visual regression checks mid-sprint (`PR #18` -> `PR #102`)**:
   On Dec 13 (`PR #18`), we switched the Docker Playwright visual regression job to manual dispatch so `v1.1` UI iteration wouldn't fight snapshot diffs on every PR, re-enabling it on Dec 26 (`PR #102`). While that sped up mid-December merges, it removed automated friction against subtle layout regressions—such as tight mobile header wrapping in `Tune Ranking` on 393px viewports, `#1` Tinashe's 20 publication pills squeezing the 3-column desktop card layout just above the old breakpoint (later raised to `960px` in `PR #116`), and a CSS media-query dead zone on wide-short windows (`>= 1025px × <= 520px`, fixed in `PR #131`).

3. **Single-file growth of `site/app.js` (`7,409` lines) and `site/styles/main.css` (`5,023` lines)**:
   Zero-build vanilla JS and CSS was the right architectural call—zero bundler churn, instant local serving, tiny transfer footprint. However, "zero-build" did not require keeping all client JS in a single 7,409-line file or all layout/component CSS in one 5,023-line stylesheet. Native browser ES modules (`<script type="module">` importing `ranking.js`, `url-state.js`, `player.js`, `modals.js`, `year-in-data.js`) require zero build tools, load over HTTP/2 cleanly, enforce explicit module boundaries against implicit globals, and allow parallel git worktree agents to edit different subsystems simultaneously without merge conflicts.

4. **One avoidable third-party detour (`lite-youtube`, `PR #44` -> `PR #72`)**:
   On Dec 19 (`PR #44`), we vendored `@justinribeiro/lite-youtube` (`site/third_party/`) to optimize initial card poster loading. Four days later (`PR #63`, `#65`, `#72`), after battling its shadow-DOM top-frame vignette (which even leaked into `og-image.png`) and realizing we wanted card clicks and continuous Mini-Player playback unified around a single persistent `youtube-nocookie.com` player instance, we deleted `lite-youtube` and `site/third_party/` completely in favor of ~30 lines of native `<button class="video-preview"> + <picture>`. Building the tiny native `<picture>` button directly on Dec 19 would have saved three intermediate PRs.

5. **Reactive rather than Day-1 enforcement of mobile ergonomics, keyboard focus, and strict CSP**:
   Several polish items fixed in `PR #116`, `#130`, and `#131`—`44×44px` coarse-pointer touch targets, placing slider value readouts *above* slider tracks so a thumb doesn't occlude them on mobile, restoring keyboard focus across hamburger-menu -> modal transitions, 2-step `Escape` dismissal on tooltips/popovers inside `<dialog>`s, stopping the 3D taste-space canvas's idle `requestAnimationFrame` loop, and removing `'unsafe-inline'` from `script-src` via `/init-head.js` + SHA-256 hash pinning—were standard best practices I knew how to diagnose immediately when asked to audit, yet did not apply proactively in every first draft. Similarly, in `PR #133` (`#128`), we briefly wired `<a>` hash links onto song card titles before real-device testing highlighted that accidental scroll taps mutated the URL bar (leading to the much cleaner plain-`<h3>` + `Copy song link` in *Ranking Details* + scroll-away hash clearing design).

---

## 5. How We Collaborated — and How to Get Even More Out of Me

### What Worked Exceptionally Well in Our Collaboration

1. **Sharp division of editorial taste/product intuition vs. algorithmic/implementation bandwidth**:
   You consistently supplied high-leverage product and editorial judgment that an AI model sitting in a terminal cannot simulate on its own:
   - *Physical mobile ergonomics*: Spotting from real iPhone use that a thumb covers helper text placed *below* a slider (`PR #116`), that tapping an invisible link on a song title while scrolling pollutes subsequent URL sharing (`PR #133`), and that unifying desktop's minimalist live-tune bar with mobile's clearer two-line readout actually improved both (`PR #116`).
   - *Domain & music-listener nuance*: Preferring age-gated YouTube videos over clean replacements because age-gated uploads usually correspond to the explicit studio cut; choosing uninterrupted playback when filtering in *Year in Data* with the hybrid Prev/Next snap-back rule (`PR #114`); calibrating flagship publication weights and editorial category boundaries.
   - *Restraint against UI clutter*: Pushing back on redundant signposting (keeping `"Tune Ranking"` rather than mutating the header text to `"Tuned Ranking"`, dropping left-border callout stripes that didn't match the rest of the visual language, simplifying `"Guardian 0.56×"` to `"1 weight adjusted"`, and dropping hover underlines on song titles).

2. **"Design & edge-cases first" prompts before touching high-coupling code**:
   Whenever a feature had subtle architectural seams—Apple Music ISRC promotion (`PR #93`), `check-links` (`PR #94`), uninterrupted filtered playback (`PR #114`), song permalinks (`PR #133`), and the Wave-1 bug/best-practice blitz (`PR #130`–`#131`)—you asked *"How would you design this? Walk through the options and edge cases first"* before asking for code. Those 1–2 turn design exchanges consistently paid off. For example, your question *"Could we do quote ID alignment right before `build_year_data_json`?"* kept `ranking.py` a pure formatter *and* decoupled Stage-4 LLM quote caches from Stage-3 media re-hydration.

3. **Closing the loop from bug root-cause analysis into [`AGENTS.md`](../../AGENTS.md)**:
   After `PR #104` fixed a batch of Python and frontend bugs, asking *"In retrospect, what caused these bugs, and what `AGENTS.md` changes would prevent them?"* (`PR #105`) was textbook agentic engineering. Turning post-mortems into crisp project invariants (the Two-View & 6-Path Song-Exclusion Matrix, `encoding="utf-8-sig"` / `pd.isna()` CSV hygiene, 1:1 Year-in-Data DOM parity tests, and explicit sandbox bypass rules) noticeably raised first-pass accuracy in subsequent sessions.

4. **Screenshots + `/compact` hygiene + small PR cadence**:
   Sharing annotated mobile/desktop screenshots gave immediate visual ground truth that raw CSS inspection misses. Using `/compact` at natural PR merge boundaries kept context windows fast and focused across an intense multi-day build, and merging via focused PRs onto `main` (while gating Vercel production behind `live`) gave us clean rollback points and CI verification on every change.

### Did You Take Full Advantage of My Capabilities? What Could You Do Differently?

You used a large fraction of my capabilities effectively—including **parallel subagent delegation** (batching the 2025 backfill parsers across 4 concurrent subagents; running parallel Python + Frontend read-only bug auditors; executing `PR #130` and `PR #131` concurrently in isolated `Workspace: "share"` git worktrees), **multimodal screenshot critique**, **statistical & mathematical derivation**, **live Playwright DOM geometry verification**, and **end-to-end GitHub CLI (`gh-gemini`) issue/PR/Actions orchestration**.

If we were starting the 2027 edition—or a brand-new project—tomorrow, here are **five concrete ways** to get even higher leverage out of this setup:

1. **Schedule "Adversarial Critic" subagent audits after each major architectural milestone, not just at the end**:
   - *Why*: In **Medium effort mode**, when building features rapidly, my primary objective function is delivering your requested change cleanly and passing existing tests—which means I don't automatically step back to audit *untouched* sibling flows unless asked. Yet the moment you asked *"audit the codebase for bugs, best practices, and accessibility issues"* (`PR #104`, `#116`, `#130`, `#131`), read-only `research` subagents immediately surfaced real bugs, focus traps, and CSP/SEO wins.
   - *What to do differently*: Right after landing a major structural addition (like adding a second peer view or a persistent Mini-Player), prompt: *"Spawn two read-only critic subagents—one for state/interaction edge cases and one for mobile touch/a11y/perf—before we build the next feature."* Catching those invariants mid-stream prevents compounding drift.

2. **Toggle effort modes (or `/plan` / `/grill-me` / `/boost`) selectively by task type**:
   - *Why*: Running **Gemini Carbon (Medium effort)** as the default daily driver was an excellent throughput choice—for 85%+ of our 133 PRs (BS4 parsers, CSS refinements, copy tweaks, unit/E2E tests, data overrides), Medium effort gives near-peak quality with much faster turnaround than High/XHigh.
   - *What to do differently*: On the ~10–15% of turns that design a multi-state machine (e.g., unifying card + docked + landscape YouTube playback across view switches and 6 filter dimensions, or deriving a new ranking curve family) or perform a deep security/correctness audit, switching temporarily to **High effort**—or invoking `/grill-me` (to have me interview you on UX edge cases *before* prototyping, such as *"what should happen if someone accidentally taps a song title on mobile?"*) or `/boost`—trades 20 extra seconds of thinking for fewer UI iteration round-trips.

3. **Use `run_workflow` for repeatable fan-out data pipelines (especially December 2027 list ingestion)**:
   - *Why*: We used ad-hoc `invoke_subagent` batches for the 2025 parsers and audit waves, which worked well. Antigravity also supports **scripted Python orchestration workflows (`run_workflow`)** that fan out dozens of isolated subagents deterministically in code, run validation tools on each output, and aggregate structured results.
   - *What to do differently*: Next December when 30–35 new `years/2027/scrapes/*.html` files arrive, ask me to write a reusable `run_workflow` script that fans out one parser-builder subagent per publication HTML scrape in parallel, runs `ParsedEntry` schema + anchor/media assertions on each, and hands you a single consolidated report of parsed counts and anomalies in minutes.

4. **Modularize zero-build codebases early so parallel worktree agents can fly**:
   - *Why*: When you asked how best to parallelize issues `#119`–`#129`, our main bottleneck wasn't subagent capability—it was that `site/app.js` and `site/styles/main.css` were single files, so only *one* worktree agent could safely touch client JS/CSS at a time without merge conflicts.
   - *What to do differently*: At the start of a project (or as an early `v1.3` refactor before 2027), ask to split `site/app.js` into 5–6 native `<script type="module">` files (`ranking.js`, `state.js`, `player.js`, `modals.js`, `year-in-data.js`) and split `main.css` by `@layer` file. That preserves 100% zero-build simplicity while unlocking 3–4 concurrent `Workspace: "share"` agents across UI features with zero file overlap.

5. **Seed physical UX & security baselines in `AGENTS.md` on Day 1**:
   - *Why*: `AGENTS.md` worked remarkably well—every invariant written into it (1:1 Python/JS score parity, zero hardcoded years, `escapeHtml()`, `gh-gemini`, sandbox rules) was followed consistently across hundreds of tool calls. The things we had to retrofit late (`44×44px` mobile touch targets, slider labels above tracks so thumbs don't cover them, strict hash/self CSP with no `'unsafe-inline'`, testing fixed bars at both `scrollY = 0` and mid-scroll) simply weren't in `AGENTS.md` at kickoff.
   - *What to do differently*: Carry a small starter "Frontend Quality Bar" block (44px coarse-pointer hit areas, thumb-unoccluded slider readouts, focus restoration on modal/popover close, strict CSP, `prefers-reduced-motion`) into `AGENTS.md` on Day 1 of future web projects so every v1.0 component meets that bar on the first write.

---

## 6. Closing Snapshot (As of `v1.0.26`)

- **Published Editions**: **2026** (`35` lists, `1,160` songs, `1,780` citations, `1,481` verified quotes) & **2025** (`29` lists, `882` songs, `1,438` citations, `1,352` verified quotes).
- **Automated Verification**: `150` unit tests + `91` Playwright E2E / Python–JS parity / axe WCAG AA / CSP tests + `10` Linux Docker visual regression baselines + Pydantic `DataJson` & `site_shells --check` CI gates.
- **Open Backlog**: `12` scoped enhancement issues (`#95`–`#101`, `#118`, `#125`–`#127`, `#129`) cleanly documented on GitHub, with `0` open bug or best-practice issues remaining.
