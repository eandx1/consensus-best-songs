# Consensus Best Songs: 2026 & Multi-Year Plan

This document lays out the concrete plan for the 2026 edition—built from the ground up to support 2026, 2027+, and a v1.1 backfill of 2025—reflecting our locked architecture, ranking simplifications, pipeline upgrades, and UI direction. (See also [`FEATURE_MAP.md`](FEATURE_MAP.md) and [`RANKING_REVIEW_2025.md`](RANKING_REVIEW_2025.md).)

---

## 1. High-Level Direction: What Stays vs. What Evolves

### Keep the Core Architecture That Worked in 2025
- **Zero-backend, zero-build static site hosted on Vercel**, backed by **separate per-year `data.json` files** (`site/data/2026/data.json`, compressed automatically over HTTP) so download size and client parse memory stay constant as more years are added, plus full URL query-string state for shareable custom rankings.
- **Pragmatic HTML acquisition**: Manually saving rendered outerHTML per publication (`scrapes/*.html`) + deterministic **per-year** BeautifulSoup parsers (`years/2026/parsers/`). Avoids brittle headless-browser anti-bot arms races for ~30 pages once a year.
- **Persistent local JSON caches + CSV manual overrides**: Caching Spotify, YouTube Music, YouTube Video, Apple Music, and LLM quote responses on disk so re-runs are instant and free, paired with explicit CSV override tables for edge cases.
- **LLM quote extraction with deterministic verification**: Structured extraction via **Claude Haiku 5.5** (`effort="high"`, selected after benchmarking against **Gemini 4 Hydrogen**—see [`QUOTE_EXPERIMENT_2026.md`](QUOTE_EXPERIMENT_2026.md)) paired with strict forward-order normalized substring verification (allowing `" ... "` joins, minimal `[bracket]` glue, and explicit abstention when a blurb isn't descriptive of the song).
- **1:1 Python <-> JavaScript ranking parity + CI guardrails**: Python reference implementation, Playwright E2E + visual regression tests in GitHub Actions, Pydantic JSON validation, Claude Code PR review on `main`, and promoting `main` -> `live` for production Vercel deploys.

### Key Upgrades & Simplifications for 2026 (v1.0)
1. **Evergreen naming, domain, and multi-year URL routing** (`/2026/`, and `/2025/` in v1.1) instead of year-locked repo and domain names.
2. **Break up the 340-cell `best_songs_merge.ipynb` monolith** into a clean, unit-tested Python package (`consensus_songs`) plus per-year parser directories and resumable stage checkpoints (`years/2026/`).
3. **Richer per-year BS4 extraction**: Extract embedded media links (`Spotify`, `YouTube`, `Apple Music`, `Bandcamp`, etc.) directly from each song block to seed matching, and preserve per-song DOM `#anchor` links (or paginated sub-URLs) so clicking a publication badge jumps straight to that song's review.
4. **Radically cleaner, purely additive ranking model (1 Curve Slider, 0 Boost Multipliers)**:
   - Keep **100% of scraped list items uncapped** (including 200-song lists).
   - Drop **all four** 2025 boost families (`Podium #1/#2/#3`, `Provocation Boost`, `Cluster Boost`, and `Consensus Boost`).
   - Unify `Consensus` and `Conviction` modes into a **single continuous Ranking Curve slider** (`Broad Consensus ↔ Peak #1 Conviction`, with preset snap-marks for both philosophies).
5. **Calibrated entity verification**: Pair RapidFuzz heuristics with **TypeSafe Jev** (`/v1/systemone`, selected after benchmarking against local `Kev-4B`—see [`VERIFIER_EXPERIMENT_2026.md`](VERIFIER_EXPERIMENT_2026.md)) across Spotify, Apple Music, YouTube Music, and Official YouTube Video matching, plus an automated publication-playlist cross-check audit (`playlists.py`).
6. **Vanilla Modern CSS + Minimized Live-Tuning Bar**: Replace Pico CSS with clean, zero-build semantic CSS (`@layer`, CSS Grid, custom properties) shipping a clean, high-readability dark mode skin in v1.0 with a card layout familiar from 2025 (structured with custom properties so multi-skin support and a compact row view drop in cleanly in v1.1), plus a **minimized sticky live-tuning bar** so users can drag the Ranking Curve slider and watch songs re-order in real time.

---

## 2. Evergreen Naming, Domain, & Multi-Year Repo Layout

### Domain, Data Isolation, & URL Structure
- **Single evergreen repo**: `eandx1/consensus-best-songs`.
- **Single evergreen domain**: **`thestereorecord.com`** (*The Stereo Record* — branding & UI style migration slated right after initial UI polish).
- **Separate `data.json` per year**:
  - Each year lives in its own isolated payload (`site/data/2026/data.json`, `site/data/2025/data.json`) indexed by a tiny ~100-byte `site/data/years.json` manifest. The browser only ever downloads and parses the active year's JSON.
  - Inside `site/data/2026/data.json`, a top-level `"year": 2026` metadata header self-identifies the payload for Pydantic schema validation and CSV/playlist exports.
- **Path-based year routing**:
  - `/2026/` -> 2026 edition (with URL query params for curve, weights, and filters).
  - `/` -> Redirects (307/302) or rewrites cleanly to the latest published year (`/2026/`).
  - `/2025/` *(v1.1)* -> Backfilled 2025 dataset scored under the single-curve engine, with `bestsongs2025.com` 301-redirecting to `https://www.thestereorecord.com/2025/`.
- **Menu Year Switcher *(v1.1)***: Put the Year selector inside the hamburger menu (`☰`, right alongside the Skin selector) rather than next to the header title—leaving the main page header completely free for a stylized editorial title per skin.

### Repository Layout

```text
consensus-best-songs/
├── .github/workflows/
│   ├── test.yml                  # Python unit tests + Playwright E2E/visual (Python 3.13)
│   ├── lint-json.yml             # Validates site/data/years.json & site/data/*/data.json against Pydantic schema
│   └── claude-code-review.yml    # Automated PR review targeting main
├── docs/
│   ├── PLAN.md                   # This plan
│   ├── FEATURE_MAP.md            # 2025 -> 2026 UI/UX feature checklist
│   ├── RANKING_REVIEW_2025.md    # 2025 math review motivating single-curve design
│   ├── VERIFIER_EXPERIMENT_2026.md # Stage 2 RapidFuzz vs. TypeSafe Jev vs. Kev-4B study
│   └── QUOTE_EXPERIMENT_2026.md  # Stage 4 Gemini 4 Hydrogen vs. Claude Haiku 5.5 study
├── site/                         # Static web root deployed by Vercel (zero build step)
│   ├── index.html                # Semantic HTML app shell
│   ├── app.js                    # Client-side ranking engine, URL sync, live-tune bar, rendering
│   ├── styles/                   # Vanilla Modern CSS (@layer base, layout, components, skins)
│   │   ├── main.css
│   │   └── skins/                # Per-skin CSS custom properties & structural overrides
│   ├── fonts/                    # Self-hosted WOFF2 fonts (zero CLS)
│   └── data/
│       ├── years.json            # Tiny manifest: [{"year": 2026, "default": true, ...}]
│       └── 2026/
│           └── data.json         # Standalone 2026 song & config payload
├── python/
│   ├── pyproject.toml            # Python 3.13+, uv-managed
│   ├── src/consensus_songs/      # Reusable, unit-tested year-agnostic library code
│   │   ├── schema.py             # Pydantic models for ParsedEntry, Song, SourceConfig, DataJson
│   │   ├── ranking.py            # Reference single-curve ranking engine (1:1 parity with app.js)
│   │   ├── html_utils.py         # Markup-agnostic text normalizers & Spotify/YT/Apple/BC URL parsers
│   │   ├── matching/
│   │   │   ├── spotify.py        # Spotipy search, ISRC lookup, canonical artist formatting
│   │   │   ├── youtube.py        # ytmusicapi + official video matching + embeddability check
│   │   │   ├── apple_music.py    # Apple Music ISRC + fallback search
│   │   │   ├── genres.py         # Cross-platform Spotify + Apple Music genre normalization
│   │   │   ├── media.py          # Stage 3 multi-platform hydration orchestrator & audits
│   │   │   ├── playlists.py      # Official publication playlist discovery, caching, & read-only match audit
│   │   │   ├── systemone.py      # TypeSafe Jev (/v1/systemone) multi-candidate verifier client
│   │   │   └── verifier.py       # RapidFuzzMatchVerifier & MatchVerifier protocol
│   │   ├── quotes.py             # Pluggable LLM quote extractor (Claude Haiku 5.5) + '...' verifier
│   │   ├── link_checker.py       # [v1.2] CLI/script to audit broken, drifted, or unembeddable media links (primarily for 2025 backfill)
│   │   └── analysis/
│   │       ├── overlap.py        # Song/artist overlap matrices & empirical source clustering
│   │       ├── sensitivity.py    # Monte Carlo split-half calibration & curve stability
│   │       └── plots.py          # Reusable SVG chart generators
│   └── tests/
│       ├── unit/                 # Fast unit tests for matching, verifier, ranking, quotes, URL helpers
│       └── e2e/                  # Playwright browser, live-slider, & visual regression tests
└── years/                        # Strictly year-specific inputs, BS4 parsers, overrides, and notebooks
    └── 2026/
        ├── config.yaml           # Sources, URLs, list types, weights, default curve position
        ├── parsers/              # Per-year BS4 parsers (isolated to 2026 markup; extracts media + #anchors)
        ├── overrides/
        │   ├── manual_overrides.csv       # Stage 2 citation-level identity overrides
        │   ├── media_overrides.csv        # Stage 3 song-level media & genre overrides
        │   ├── quote_overrides.csv        # Stage 4 citation-level verified quote overrides
        │   ├── review_queue.csv           # Auto-flagged Stage 2 borderline matches
        │   └── media_review_queue.csv     # Auto-flagged Stage 3 borderline media matches
        ├── caches/               # Gitignored API & LLM JSON caches (resumable at any point)
        ├── scrapes/              # Gitignored saved outerHTML files + best_songs_lists.csv
        ├── checkpoints/          # Parquet/CSV stage outputs (01_parsed, 02_canonical, 03_media, 04_quotes)
        ├── notebooks/            # Thin, focused notebooks importing consensus_songs
        │   ├── 01_parse_and_normalize.ipynb
        │   ├── 02_canonicalize.ipynb
        │   ├── 03_media_hydration.ipynb
        │   ├── 04_quotes.ipynb
        │   └── 05_clusters_and_export.ipynb
        └── analysis/             # Generated 2026 charts (SVGs) & year write-up markdown
```

### Per-Year BS4 Parser Contract (`01_parsed` Schema)
Because publication layouts and DOM markup change significantly every year, all BeautifulSoup selectors live strictly inside `years/2026/parsers/`. Each parser outputs standardized `ParsedEntry` records containing:
- **Core fields**: `source`, `rank` (`int | None` for unranked), `artist`, `title`, `review_text`.
- **Direct review link / anchor (`review_url`)**: Preserves the paginated sub-page URL and any element `#id` anchor on the song container/heading (e.g. `https://...#song-14`, with optional text-fragment fallback where sites omit IDs) so clicking a review takes readers directly to that song on the publication's page.
- **Embedded media links (`scraped_media`)**: Any `Spotify`, `YouTube`, `Apple Music`, `Bandcamp`, or `SoundCloud` URLs/iframes present in the song's HTML block, feeding straight into Stage 1 matching as high-confidence seeds.

---

## 3. Migration Inventory: What to Carry Over from 2025

| Component in 2025 Repo | Action for 2026 Repo | Notes |
| :--- | :--- | :--- |
| `.github/workflows/test.yml`, `lint-json.yml`, `claude-code-review.yml` | **Copy & upgrade** | Bump Python `3.11` -> `3.13`; upgrade `lint-json.yml` to full Pydantic schema validation on `site/data/*/data.json`. |
| `best_songs_merge.ipynb` BS4 helpers | **Write fresh per-year parsers in `years/2026/parsers/`** | Move generic URL/whitespace helpers to `html_utils.py`; build 2026 parsers against `years/2026/scrapes/*.html` capturing media embeds + `#anchors`. |
| `best_songs_merge.ipynb` cells 114–191 (Spotify + Apple Music) | **Extract to `consensus_songs/matching/`** | Seed first with `scraped_media` IDs when present; keep `create_clean_spotify_query`, acronym handling, Oxford-comma artist joiner, and ISRC-first Apple Music lookup + JSON cache. |
| `best_songs_merge.ipynb` cells 244–258 (YTM + Official Video) | **Extract to `consensus_songs/matching/youtube.py`** | Keep `verify_youtube_song_match_v4` and `find_official_video_smart` (`99.1%` coverage in 2025), plus batch `status.embeddable` check. |
| `best_songs_merge.ipynb` cells 259–271 (Quote extraction) | **Extract to `consensus_songs/quotes.py`** | Benchmarked **Gemini 4 Hydrogen (`low` / `medium`) vs. Claude Haiku 5.5 (`medium` / `high`)** on a 40-blurb stratified sample; standardized on **`claude-haiku-5-5` (`effort="high"`)** with forward-order `verify_quote` substring/`" ... "` verification. |
| `python/notebooks/parameter_sensitivity.py` | **Adapt in `consensus_songs/analysis/sensitivity.py`** | Run 300-trial split-half reliability & stability checks across the new single-curve parameter $t \in [0, 100]$. |
| `python/tests/*` & `scripts/test-docker.sh` | **Port & adapt** | Keep local CORS test server, `test_score_accuracy.py` Python-vs-JS parity suite, filter/export E2E tests, and `axe` accessibility checks. |
| `index.html` & `script.js` | **Refactor cleanly into `site/`** | Keep URL state sync, lazy YouTube poster previews, progressive loading, export modals, and SVG icons; rebuild styles in Vanilla Modern CSS with live-tuning mini-bar. |

---

## 4. The 2026 Ranking Engine: Purely Additive, Single-Curve Design

### Why This Simplification Works So Cleanly
By dropping **all four** 2025 boost multipliers (`Podium #1/#2/#3`, `Provocation Boost`, `Cluster Boost`, and `Consensus Boost`) and unifying `Consensus` and `Conviction` into **one continuous Ranking Curve slider**, several problems disappear simultaneously:

1. **We can keep 100% of list items uncapped (including 200-song lists):**
   - In 2025, uncapped `#101–#200` picks distorted `Provocation Boost` (`stdDev(ranks)/100`) and inflated `Consensus Boost` (`c_mul`, where a `#195` placement multiplied points earned from `#1` picks on other lists).
   - With purely additive scoring, a `#195` placement only ever contributes its own heavily damped curve value (`~0.05–0.09` pts) and never multiplies other lists' scores—so we preserve every deep cut, quote, and search match with zero distortion (without even needing a `Rank Cutoff` slider in v1.0).

2. **100% transparent, additive score breakdowns:**
   - Every song's score is simply the weighted sum of its per-list curve scores:
     $$\text{Score}(i) = \sum_{s \in \text{lists}(i)} w_s \cdot W(r_{i,s};\, C)$$
   - In the song stats popup, every publication row shows `+X.XX pts` (`weight × curve(rank)`), and the rows literally add up to the displayed total score—no compounding global multipliers to explain, and zero-weight sources naturally contribute `0`.

3. **One Continuous Zipf–Mandelbrot Ranking Curve Slider (`C ∈ [0, 100]`):**
   - Smoothly traverses $W(r;\, C) = \left(\frac{1 + K}{r + K}\right)^P$ with $K = 64(1 - C/100)^4$ and $P = 1 + 2(C/100)^6$ (normalized so $W(1;\, C) = 1.0$ everywhere; see [`years/2026/experiments/curve_comparison/RETROSPECTIVE.md`](../years/2026/experiments/curve_comparison/RETROSPECTIVE.md)):
     - **Left Overdrive (`C = 0` — Deep Breadth)**: Flat shoulder (`K = 64, P = 1`; Rank `#10` = `88%`, Rank `#50` = `57%` of `#1`), rewarding songs cited across the widest coalition of lists.
     - **Consensus Snap Mark (`C = 25`, Default)**: Matches 2025 Consensus (`K = 20.25, P ≈ 1`; Rank `#2` = `96%`, Rank `#10` = `70%`, Rank `#50` = `30%` of `#1`).
     - **Balanced Midpoint (`C = 50`)**: `K = 4, P ≈ 1.03` (`#2` = `83%`, `#5` = `55%`, `#10` = `35%` of `#1`).
     - **Conviction Snap Mark (`C = 75`)**: `K = 0.25, P ≈ 1.36` (Rank `#2` = `45%`, Rank `#5` = `14%`, Rank `#10` = `5.8%` of `#1`), surfacing `#1/#2` critic obsessions while publication weights naturally gate 1-list `#1` entries.
     - **Right Overdrive (`C = 100` — Pure `#1` Obsession)**: Steep `1 / r^3` power decay (`K = 0, P = 3`; Rank `#2` = `12.5%`, Rank `#10` = `0.1%` of `#1`).
   - Clicking the **`Consensus`** or **`Conviction`** snap pills above the slider jumps to those familiar benchmarks, while a live plain-English readout updates as you drag: *"Rank #2 is worth **95%** of #1 · Rank #10 is worth **70%** of #1."*

4. **Keep Midpoint Shadow Ranks (`(1 + N) / 2`) for Unranked Lists (+ Hybrid Bundled Slots):**
   - Unranked Top-10 (`5.5`) naturally scores higher than unranked Top-60 (`30.5`), and moving the Curve slider toward Conviction automatically discounts unranked lists relative to `#1` picks (via Jensen's inequality) because an unranked list declined to crown a `#1` song.
   - **Hybrid multi-song slots (*The Guardian* 2026)**: When *The Guardian* had multiple tracks by the same artist reach its Top 20, editors bundled them under the highest-voted track's slot (`Lead / Runner-Up`). We assign the published integer rank `1..20` to the lead track and `uses_shadow_rank: true` to the 7 bundled tracks using a back-half Top-20 `shadow_rank` (`15.5`) on *The Guardian* (exposed with its own Shadow Rank slider in the Tune modal and documented in `README.md` and the About modal).

5. **Data-Driven Publication Grouping & Source Weights:**
   - Run hierarchical clustering on the 2026 Song + Artist Overlap Matrix (`consensus_songs/analysis/overlap.py`) to group sources into empirical categories (used as clean visual headers & optional category-level weight multipliers in the Source Weights drawer, without a separate Cluster Boost formula) and sanity-check default weights (e.g., multi-critic splits or 200-song lists).

6. **Artist Multi-Track Handling — Artist Acclaim Boost & One Song Per Artist *(v1.1)***:
   - Expose two independent `Off / On` toggles in the Tune modal's **Artist Options** section (`Off` by default, synced to sparse URL params `?artist_boost=1` and `?one_per_artist=1`, with strict 1:1 Python `ranking.py` + JS `site/app.js` parity):
     - **Artist Grouping Key**: Group tracks by canonical primary `id:{song.artist_id}` when present, falling back deterministically to `name:{song.artist.strip().lower()}` for off-Spotify releases.
     - **Artist Acclaim Boost (`?artist_boost=1`)**: Over all songs with at least one active (`weight > 0`) citation (evaluated before `min_sources` filtering so split-vote 1-list/2-list tracks still contribute), sort each artist's songs by base curve score $S_{(1)} \ge S_{(2)} \ge \dots \ge S_{(M)}$ using the standard deterministic tie-breaker. Apply a lead-song-only boost uniformly across all ranks (no Top-N cliff) to the artist's top-scoring song $(1)$:
       $$\text{Boost}_{(1)} = 0.25 \sum_{m=2}^{M} 0.70^{m-2}\, S_{(m)}$$
       Non-lead tracks $(m \ge 2)$ keep $\text{Boost}_{(m)} = 0$ so 1-list deep cuts never coat-tail past consensus tracks and intra-artist ordering never inverts. When active on a multi-song artist, **Ranking Details** displays `Song Score`, `Artist Acclaim Boost`, and a per-sibling-song boost breakdown table.
     - **One Song Per Artist (`?one_per_artist=1`)**: After scoring (`base_score + artist_boost`), `min_sources` filtering, and sorting, keep only each artist's highest-ranked eligible song, re-normalizing `#1 = 1.0000` and numbering `#1..#N`.

---

## 5. Pipeline Upgrades: Pluggable Verifier, Quote Cost Bakeoff, & Playlist/Embed Checks

### 1. Two-Stage Media Matching + Pluggable Decision Verifier (`verifier.py`)
- **Stage 1 — Text/ISRC Search + `scraped_media` Cross-Verification**:
  - Always run the canonical text search (Spotify) / ISRC-first search (Apple Music, YTM) as the primary path rather than blindly seeding with `scraped_media`, since publication embeds sometimes point to lyric videos, wrong versions, or unplayable regional tracks.
  - Use `scraped_media` IDs/URLs extracted by BS4 as a strong **independent cross-check**: when text/ISRC search and `scraped_media` agree on track ID or ISRC, boost confidence; when they disagree, surface the discrepancy in `review_queue.csv`.
- **Stage 2 — Ensemble Verification (`verifier.py` + `systemone.py`)**:
  - Pair deterministic `RapidFuzzMatchVerifier` heuristics with **TypeSafe Jev** (`jev-latest`, `/v1/systemone` multi-candidate `choice` + `noul` probabilities; see [`VERIFIER_EXPERIMENT_2026.md`](VERIFIER_EXPERIMENT_2026.md)):
    - Auto-accept when RapidFuzz (`>= 0.98` on Spotify; calibrated per service on Apple Music & YouTube) and Jev agree on the same candidate and recording version.
    - Route any RapidFuzz-vs.-Jev disagreement or borderline version (`live`, `remix`, `demo`, channel authority) to `review_queue.csv` / `media_review_queue.csv` for human resolution into `manual_overrides.csv` / `media_overrides.csv`.

### 2. Quote Extraction Bakeoff & Verification (`quotes.py`)
- Benchmarked **Gemini 4 Hydrogen** (`thinking_level="low"` & `"medium"`) against **Claude Haiku 5.5** (`effort="medium"` & `"high"`) on a 40-blurb stratified 2026 sample (multi-song *Guardian*/*USA Today* paragraphs, *LA Times* micro-blurbs, >1,800-char essays, BS4 inline-tag punctuation, and non-descriptive blurbs); see [`QUOTE_EXPERIMENT_2026.md`](QUOTE_EXPERIMENT_2026.md).
- Standardized on **`claude-haiku-5-5` (`max_tokens=4096`, `effort="high"`)** (`100%` first-try substring verification across all `1,285` review blurbs for `$0.59` total), backed by forward-order `verify_quote` normalization and content-addressed disk caching.

### 3. Standalone Link-Health & Embeddability Script (`uv run check-links` — *Shipped in v1.2*)
- Audits published `site/data/<year>/data.json` payloads directly against live platform endpoints without touching pipeline search/LLM caches or mutating `data.json`, writing structured `years/<year>/caches/link_check_issues.csv` and `years/<year>/caches/link_check_report.json` reports:
  - **YouTube Video & YouTube Music**: `YTMusic.get_song` (`playabilityStatus` + `playableInEmbed`) + Web `oEmbed` check, grading `player_broken` vs. `fallback_ok`.
  - **Spotify**: Batch `sp.tracks(ids, market="US")` (chunks of 50) catching removed IDs, `is_playable == False`, track relinks (`replacement_id`), and metadata drift.
  - **Apple Music**: Batch Catalog API `GET /v1/catalog/{storefront}/songs?ids=...` (chunks of 50) with HTTP fallback when credentials are absent.
  - **Bandcamp, SoundCloud, & `other`**: Polite per-host rate-limited HTTP / SoundCloud oEmbed checks catching `404`/`410`s, silent redirects to artist/label root pages, `301` subdomain/slug moves (`replacement_url`), and `<title>`/`og:title` drift.

### 4. Spotify OAuth Playlist Creation (*Deferred to v1.2*)
- Verify on your Spotify Developer Dashboard how the updated policies apply to your app before building PKCE OAuth `POST /v1/me/playlists` (checking whether Spotify's Personal-tier 5-user allowlist cap blocks non-allowlisted public visitors). For v1.0, lean on **Listen on YouTube** and **CSV download + Soundiiz / TuneMyMusic** handoff.

### 5. Automated Bandcamp Link Hydration (`bandcamp.py` — *Shipped in v1.1*)
- Bandcamp still provides no public catalog search API or official MCP server (and directly scraping Bandcamp's search bar hits Cloudflare bot-limiting), while MusicBrainz's live `ws/2` API lacks batching and hits `1 req/sec` + `503` throttling. Instead, hydrate missing Bandcamp `/track/` (and exact-title single `/album/`) links in Stage 3 via a cached three-step pipeline:
  1. **Wikidata Bulk SPARQL Artist Anchor**: Resolve all unique `artist_id`s in 3–4 batched `VALUES` queries against `query.wikidata.org/sparql` mapping **Spotify Artist ID (`wdt:P1902`)** -> **Bandcamp ID (`wdt:P3283`)** in a few seconds (CC0, cached to disk).
  2. **Pluggable Web Search API (`site:bandcamp.com "{primary_artist}" "{base_title}" -inurl:EmbeddedPlayer -site:daily.bandcamp.com`)**: Query all songs lacking a critic-scraped or manual-override `bandcamp` URL (keeping the query unscoped so releases hosted on a record label's `*.bandcamp.com` subdomain are still found, preferring `/track/` over exact-title 1-track `/album/` singles, and strictly accepting only `*.bandcamp.com` URLs) and cache results to disk:
     - **Primary — Serper (`https://serper.dev`, `SERPER_API_KEY`)**: Google Search JSON results; **2,500 free queries** on signup with no credit card required (enough to hydrate both 2025 and 2026 for `$0`; paid refills are `$50 / 50k` 6-month prepaid packs).
     - **Fallback — Brave Search API (`https://api-dashboard.search.brave.com`, `BRAVE_SEARCH_API_KEY`)**: Card-on-file required; `$5/month` free credit (`1,000` free queries/month) + `$5 / 1,000` metered overages (`~$0.25` for a full year). *(Avoid Google's deprecated Custom Search JSON API, which shuts down Jan 1, 2027.)*
  3. **Two-Tier Confidence Verification (`RapidFuzz` + `TypeSafe Jev`)**:
     - **Tier 1 (Wikidata subdomain match or `scraped_media` agreement)**: Artist identity is already proven; auto-accept at standard title + exact-version threshold.
     - **Tier 2 (Non-Wikidata / label subdomains)**: Require a stricter auto-accept threshold on both RapidFuzz and TypeSafe Jev (`is_same_song` + `is_exact_version`, rejecting covers/tributes/remixes), routing borderline `0.75–0.95` candidates to `media_review_queue.csv`.

---

## 6. Frontend Stack, Live-Tuning UX, & Visual Skins

### Vanilla Semantic HTML + Modern CSS (Zero Build Step)
- Drop Pico CSS and use **Vanilla Semantic CSS** structured with `@layer reset, base, layout, components, skins;` + CSS Grid + native `<dialog>` + CSS custom properties (`[data-skin="..."]`).
- Zero bundler/CLI build step, clean readable HTML classes in `app.js`, and complete token separation (`--bg`, `--surface`, `--border`, `--text`, `--font-sans`, `--font-mono`, spacing/radius tokens) so **v1.0 ships one focused, highly readable Dark Mode skin** while keeping the stylesheet architecture ready to add structurally distinct skins in **v1.1** without HTML/JS rework.

### Minimized Live-Tuning Bar (Real-Time Curve Exploration)
Because the core ranking algorithm now boils down to **one Ranking Curve slider**, we can let users see the curve's effect on the list live without a full-screen modal covering the songs:
- **Sticky / Floating Mini-Tune Bar (~52px tall)**:
  - Minimizing the Tune panel docks a compact bar at the bottom of the viewport containing:
    `[Consensus ━━●━━ Conviction]` + live rank-ratio readout + `[Reset]` + `[Expand Tune ⤢]`.
  - *(Moved to Parking Lot: `Cards / Compact` dense row view toggle and live `▲ +N / ▼ -N` rank-delta pills.)*

### In-Card Playback + Auto-Docking Continuous Mini-Player (*v1.1*)
Let visitors watch videos directly in full-width song cards while preserving continuous track-to-track auto-advance and docked Now-Playing controls when scrolling away:
- **Single Persistent `youtube-nocookie.com` Embed (`enablejsapi=1&playsinline=1`)**:
  - Hosted in a single top-level `#mini-player` container outside `#song-list` (never reparented in the DOM) and controlled via JSON `postMessage` (`loadVideoById`, `playVideo`, `pauseVideo`, `onStateChange`, `onError`), preserving continuous track-to-track mobile audio autoplay and surviving 60fps `#song-list` re-renders untouched.
- **Three Seamless Display Modes (`data-mode="card" | "docked" | "landscape"`)**:
  - **In-Card (`data-mode="card"`)**: Anchored via `position: absolute` document coordinates directly over the active song card's `16:9` `.video-figure` slot (`ResizeObserver`-synced) so scrolling stays locked on the GPU compositor thread with zero lag.
  - **Auto-Docked Mini-Player (`data-mode="docked"`)**: Triggered only when actively playing (or buffering) and `< 25%` of the card's video slot remains visible, undocking back into the card once `>= 65%` is visible again. Renders as a bottom-right floating split-shelf PiP on **Desktop (`>= 768px`)** (lifting above `#live-tune-bar` and shifting `#fixed-btt`) and a slim `~66px` top Now-Playing bar on **Mobile (`< 768px`)** (`96×54px` live thumbnail + `#rank` / Title / Artist + `⏮ ⏯ ⏭ ✕`, where tapping the thumbnail or title scrolls smoothly back to the active song card).
  - **Mobile Landscape Theater (`data-mode="landscape"`)**: Automatically expands on horizontal mobile viewports (`max-height: 520px`) into a full-viewport (`100dvh`) theater view with a single-line top header, max-height `16:9` video stage, and right-edge vertical transport rail.
- **Controls, Error Fallback, & Single-Audio Hygiene**:
  - Playback starts by clicking any song card's zero-dependency native `<button class="video-preview">` + `<picture>` poster (`hqdefault.webp` with `hqdefault.jpg` fallback; no redundant header Play button), with `video_id` preferred and automatic fallback to `music_id` when missing or on YouTube embed error before auto-skipping unplayable songs, plus `navigator.mediaSession` metadata and hardware media-key handlers.
- **Live Re-Ranking Semantics ("Follow the Current Song" + Debounced Exclusion Skip)**:
  - Keyed by immutable `song.id`: re-sorting the list updates the active song's displayed `#rank` live without interrupting audio, and advances next from the song's *new* rank position.
  - If a filter or zeroed source weight (`0.00`) excludes the currently playing song completely, wait for a short slider-settle debounce (`~350ms` / `change`) and auto-advance immediately to the song now occupying its previous rank `#N` (or stop cleanly if `0` songs remain).

### Tone, Copy, & Skin Plan
- **Direct editorial/engineering voice**: Strip LLM filler phrases and decorative heading emojis; use crisp inline SVGs and clean typographic badges (`UNRANKED · 25.5`, direct `#anchor` links on review links).
- **Default Dark & Daylight Ivory Light Modes (`[data-skin="dark"]` & `[data-skin="light"]`)**:
  - **Dark (`[data-skin="dark"]`)**: Midnight Blue Note surfaces (`#0a0f17` / `#121a27`), warm cream ink (`#f6f3eb`), Studio Sky Blue Consensus & Signal Orange Conviction.
  - **Light (`[data-skin="light"]`)**: Daylight Ivory surfaces (`#f3f2ed` / `#fbfaf7`), deep slate ink (`#0f172a`), inverted `<kbd>` & main-page year pill (`#172133`), Studio Cerulean Consensus & Signal Orange Conviction.
  - **Pre-Paint Resolution & Persistence**: `Auto` mode defaults strictly to **Dark** unless `(prefers-color-scheme: light)` matches (and tracks live OS changes), while explicit `Light` / `Dark` choices in the hamburger menu (`☰`) persist per browser via `localStorage` (`stereo-record-theme`) without cluttering shared ranking URLs.
- **Future Optional Multi-Skin Candidates (`years/2026/experiments/theme_exploration/`)**:
  1. **Editorial Zine / Print *(Light)***: Warm newsprint (`#f6f3ec`), high-contrast serif headlines, 1px ink rules.
  2. **Tactile Brutalist / Record Sleeve**: Raw grid rules, hard offset shadows, bold grotesque + monospace metadata.
  3. **Hi-Fi Industrial *(Light/Metallic)***: Dieter Rams / Teenage Engineering matte aluminum, recessed slider trackwells, international orange accents.
  4. **Retro Keeper**: Carry over one polished favorite from 2025 (*Studio 808* or *Deep-Space CRT*).

### v1.0 Feature Scope vs. v1.1–v1.4 Roadmap
- **In v1.0 (2026 Launch)**:
  - Multi-year repo layout + `/` & `/2026/` routing + `site/data/2026/data.json` indexed by `site/data/years.json`.
  - Uncapped lists, single continuous Ranking Curve slider (zero boost multipliers), data-driven source groupings, lean `Minimum Source Count` song filter, and hybrid shadow-rank support (*The Guardian* `15.5`).
  - Rich BS4 extraction (embedded media cross-checks + official publication playlist audit + per-song `#anchor` review links) + **TypeSafe Jev** ensemble verification + **Claude Haiku 5.5 (`effort="high"`)** verified quote extraction.
  - Clean, high-readability **Dark Mode skin** with familiar 2025-style Song Cards (built on skin-ready CSS `@layer` + custom properties), **Minimized Live-Tuning Bar**, all **6 `<dialog>` modals** (Tune with live Decay Curve & Rank Equalizer visualizations, Reviews, Ranking Details, Listen on YouTube, Download CSV with first-tier Bandcamp + SoundCloud columns, About), and full Playwright E2E + Python-vs-JS score parity + `axe` accessibility + Docker Linux visual regression tests on every PR.
- **Shipped in v1.1 So Far**:
  - Category & Shadow-Rank SVG symbols + accessible tooltips, copy polish (`SITE_COPY.md`), and *The Stereo Record* (`www.thestereorecord.com`) identity.
  - Default Dark (*Midnight Blue Note*) & Light (*Daylight Ivory*) modes (`Auto` / `Light` / `Dark` in the hamburger menu, persisted in `localStorage`).
  - 2025 backfill (`site/data/2025/data.json`), multi-year switcher, and `vercel.json` host redirects (`bestsongs2025.com` -> `/2025/`, `bestsongs2026.com` -> `/2026/`).
  - In-Page Continuous Mini-Player ("Play Through the List" persistent YouTube split-shelf player with live re-ranking queue tracking).
  - **Artist Options** in Tune Ranking: **Artist Acclaim Boost** (`?artist_boost=1`, with inline borderless `+Acclaim` pill on boosted lead-song cards and Ranking Details breakdown) and **One Song Per Artist** (`?one_per_artist=1`) with 1:1 Python + JS parity.
  - **Automated Bandcamp Link Hydration (`bandcamp.py`)**: Bulk Wikidata SPARQL (`P1902 -> P3283`) + cached Serper/Brave web search + two-tier RapidFuzz/Jev verification across 2026 (`394 / 1,160` songs, `34.0%`) and 2025 (`282 / 882` songs, `32.0%`).
  - **35-List 2026 Roster, `1.00/0.90` Flagship Weight Calibration, & `100%` Genre Coverage**: Added *The Quietus* (`100` tracks) and *POW Magazine* (`50` rap singles) to `Specialists` (`1,160` songs / `1,780` citations), rebalanced default source weights under a `1.00` flagship ceiling (`Tastemakers 44.7%`, `Critical Authority 25.8%`, `Mainstream 19.0%`, `Specialists 10.5%` of Consensus Top-50 points), completed `100%` genre coverage across both 2026 (`1,160 / 1,160`) and 2025 (`882 / 882`), and disabled the `lite-youtube` top thumbnail vignette across embeds and `og-image.png`.
  - **Collapsible Search & Genre / Publication List Filter Bar**: Header search icon toggle (`/` shortcut) revealing a flush control bar above `#1` with diacritic-insensitive multi-token search (`?q=`), searchable multi-select `Genre` (`?genre=`) and `List` (`?list=`) dropdowns (`OR` within Genre/List, `AND` across controls), Global Order rank preservation, and 1:1 Python + JS parity.
  - **Expanded 2026 "Year in Data" Repo Analyses, Crawlable `/<year>/year-in-data/` Full-Page View, & Static Top-25 `ItemList` JSON-LD ([`years/2026/README.md`](../years/2026/README.md), [`YEAR_IN_DATA.md`](../years/2026/YEAR_IN_DATA.md), [`ARTISTS.md`](../years/2026/ARTISTS.md), [`EXCLUSIVE_SONGS.md`](../years/2026/EXCLUSIVE_SONGS.md), `#year-data-view`, [`site_shells.py`](../python/src/consensus_songs/site_shells.py))**: 16-SVG visualization suite (fragmentation funnel & step ladder, song/artist exclusivity, multi-track vote-splitting & `+Acclaim` movers, 2025→2026 artist churn, cross-category coalitions & lone-wolf `#1/#2` picks, Nov–Dec ballot dead zone & 2025/2026 split-song counterfactuals, genre over-indexing & YoY shifts, platform/Bandcamp coverage & track durations), interactive 3D Publication Taste & Contrast viewer mirrored at `site/analysis/2026/taste-space-3d.html`, lazy-loaded `<1 KB` `cross_year.json` 2025/2026 split sidecar, pre-rendered crawlable `/<year>/year-in-data/` full-page view (linked from `☰` and the `About` modal, with `View ranking` header action and exact Back/Forward scroll restoration), and Schema.org Top-25 `ItemList` JSON-LD embedded in `site/<year>/index.html`.
  - **Muted Zero-Weight (`0.00`) Source Visual Feedback**: When a publication's weight is set to `0.00`, keep its `.source-pill` in place on remaining multi-list song cards in a muted gray state (still clickable to read its review excerpt, with `(muted · 0 weight)` tooltip and muted review heading + `Muted (0 weight)` subtitle), dim its row with `(Muted)` after the rank + muted `0.00` badge in Ranking Details (`#modal-stats`), and dim its `0.00` slider row in `Tune Ranking`.
  - **Custom-Ranking Sharing Link & Explanation Banner (`#tuned-banner` & `#tune-copy-link`)**: Compact summary bar above `#1` whenever non-default ranking params (`curve`, `artist_boost`, `one_per_artist`, `min_sources`, `w_*`, `sr_*`) are active, displaying a human-readable summary of active tweaks alongside *Copy link* (`Copied!` feedback), *Tune*, and *Reset* actions, paired with a `Copy link` button in the `Tune Ranking` modal footer.
  - **Apple Music ISRC Hydration for Non-Spotify Songs**: Collision-safe Stage 3 promotion of verified Apple Music `attributes.isrc` values (`accepted` / `override`) onto off-Spotify tracks across 2026 (`+10` tracks -> `1,142 / 1,160` ISRCs, `100%` of multi-list songs) and 2025 (`+7` tracks -> `874 / 882` ISRCs), recording `stage2_canonical_id` and `isrc_source` while remapping Stage 4 quotes via `align_quotes_to_promoted_ids()` ahead of `build_year_data_json()`.
  - **Standalone Link & Embeddability Checker (`link_checker.py` / `uv run check-links`)**: Read-only live CLI auditor checking 2025 and 2026 YouTube video/music embeddability (`player_broken` vs. `fallback_ok`), Spotify IDs/relinks, Apple Music catalog tracks, and Bandcamp/SoundCloud/`other` URLs into structured `link_check_issues.csv` and `link_check_report.json` outputs.
  - **Automated Playwright Docker Visual Regression on PRs**: Re-enabled the `Visual Regression (Docker)` job on `pull_request` and `push` in `.github/workflows/test.yml`.
- **Remaining in v1.1**:
  1. *(Optional)* **Additional Visual Skins ([#97](https://github.com/eandx1/consensus-best-songs/issues/97))** drawing from `years/2026/experiments/theme_exploration/` if desired beyond Dark and Daylight Ivory.
  2. *(If published)* **Late-Straggler 2026 Lists ([#99](https://github.com/eandx1/consensus-best-songs/issues/99))** (*Time*, *Okayplayer*).
- **Next Up (v1.2 — Ordered Priorities)**:
  1. **Quick Group / Category Source Weight Presets in `Tune Ranking` ([#98](https://github.com/eandx1/consensus-best-songs/issues/98))**:
     - One-tap preset chips ("Lenses") and/or per-category quick controls (*Critical Authority*, *Tastemakers*, *Specialists*, *Mainstream*) in *Source Weights* so visitors can reshape the 35 source weights on mobile and desktop without dragging individual sliders, serializing directly to standard `?w_*` URL params.
- **Additional Maintenance & Deferred Items**:
  - **Spotify OAuth Playlist Export ([#95](https://github.com/eandx1/consensus-best-songs/issues/95))**: PKCE OAuth `POST /v1/me/playlists` pending developer tier quota verification.
- **Parking Lot**:
  - **Compact Row View (`Cards <-> Compact` toggle, [#101](https://github.com/eandx1/consensus-best-songs/issues/101))** (dense ~44px crate-digger / mobile live-tuning rows + `?view=compact` URL param).
  - **Live Rank-Shift Pills (`▲ +N` / `▼ -N`, [#96](https://github.com/eandx1/consensus-best-songs/issues/96))** (showing how many spots a song moved relative to default Consensus while tuning).
  - **"Find My Critic Twin" ([#100](https://github.com/eandx1/consensus-best-songs/issues/100))** taste-alignment tool.

---

## 7. Remaining Open Questions

1. **Late-Straggler 2026 Lists**: Monitor whether *Time* or *Okayplayer* publish year-end 2026 song lists before closing out the 2026 roster at `35` publications.
2. **Additional Optional Visual Skins**: Decide whether Dark (*Midnight Blue Note*) and Light (*Daylight Ivory*) cover all needs for 2026 or if a third optional theme from `years/2026/experiments/theme_exploration/` is worth adding.
