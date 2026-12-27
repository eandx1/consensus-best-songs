# The Stereo Record (Consensus Best Songs)

Live site: **[thestereorecord.com](https://www.thestereorecord.com/)** · **[2026 Ranking](https://www.thestereorecord.com/2026/)** · **[2026 Year in Data](https://www.thestereorecord.com/2026/year-in-data/)** · **[2025 Ranking](https://www.thestereorecord.com/2025/)**

## About

**The Stereo Record** combines annual **"Best Songs of the Year"** critic lists into one interactive consensus ranking (**1,160** unique songs across **35** publications in **2026**; **882** songs across **29** publications in **2025**). Watch and listen to continuous previews, read verified critic review excerpts, filter by search, genre, or publication, export playlists, or tune the ranking curve and publication weights yourself—with every customization saved directly in the URL for sharing.

I built it because each December I read through dozens of year-end lists to find great songs I missed, and I wanted a better way to prioritize what to listen to first.

### New for 2026

Rewritten from the ground up on the lessons of [`consensus-best-songs-2025`](https://github.com/eandx1/consensus-best-songs-2025) (see [`years/2026/README.md`](years/2026/README.md) for the full 2026 edition overview and 35-source table):

- **Ground-Up Rewrite & Architecture Changes**:
  - **Evergreen multi-year site & modular pipeline**: Replaced year-locked repos/domains and 2025's 340-cell notebook monolith with a single evergreen site (**[thestereorecord.com](https://www.thestereorecord.com/)**, `/2026/` + backfilled `/2025/`), isolated per-year `data.json` payloads, a unit-tested Python 3.13 package ([`consensus_songs`](python/src/consensus_songs/)), and per-year BeautifulSoup parsers capturing embedded media seeds and `#anchor` review deep links.
  - **Purely additive single-curve ranking**: Retired all four 2025 boost multipliers in favor of a single continuous Zipf–Mandelbrot `(4, 6)` **Ranking Curve** slider ($C \in [0, 100]$, Consensus `25` ↔ Conviction `75`)—keeping 200-song lists uncapped without top-score distortion, making every score breakdown strictly additive, and adding optional **Artist Acclaim Boost** (`?artist_boost=1`) and **One Song Per Artist** (`?one_per_artist=1`).
  - **Upgraded entity verification, Bandcamp, ISRC, & quote hydration**: Paired **RapidFuzz + TypeSafe Jev** across Spotify, Apple Music, and YouTube; added automated **Bandcamp** hydration, collision-safe **Apple Music ISRC promotion** (`100%` ISRC coverage across multi-list 2026 songs), `100%` genre coverage, **Claude Haiku 5.5** verified quote extraction, and a standalone live link/embeddability auditor (`uv run check-links`).
  - **Zero-build UI, continuous Mini-Player, & Year in Data**: Rebuilt in zero-framework Vanilla Modern CSS (`Auto` / `Dark` / `Light` themes) with a dockable **Live-Tuning Bar**, collapsible **Search & Genre/List Filter Bar** (`/`), persistent in-card + auto-docking **YouTube Mini-Player**, custom-ranking summary banner with one-tap `Copy link`, and crawlable **`/<year>/year-in-data/`** subpages + **[3D Publication Taste & Contrast Space](https://www.thestereorecord.com/analysis/2026/taste-space-3d.html)**.
- **Standout 2026 Data Findings** *(full 9-part report & 16 SVG charts in [`years/2026/YEAR_IN_DATA.md`](years/2026/YEAR_IN_DATA.md))*:
  - **78% single-list fragmentation**: **`905 of 1,160` songs (`78.0%`)** and **`66.3%` of primary artists (`550 / 829`)** appear on only a single list—even across 35 outlets—while **Tinashe — *"Melatonin"*** (`20` lists) leads a small tier of cross-coalition consensus hits.
  - **Multi-track vote-splitting**: *Olivia Rodrigo* (`25` lists, `34` citations across `7` songs) and *Slayyyter* (`25` lists, `30` citations across `5` songs) appeared on more publications than *Tinashe* (`24`), and 8-song album splitters *Charli xcx* (`#28 -> #12`) and *Phoebe Bridgers* (`#27 -> #17`) surge into the Top 20 when **Artist Acclaim Boost** is enabled.
  - **84% artist turnover & 2025/2026 split hits**: `83.7%` of 2026's primary artists were absent from 2025 lists (`only 8 of 25` top 2025 stars returned), while late-2025 releases that broke big in 2026 split their critical votes across two Decembers—combining non-overlapping 2025 citations vaults **Ella Langley — *"Choosin' Texas"*** **`+53` spots (`#63 -> #10`)** and **PinkPantheress & Zara Larsson — *"Stateside"*** **`+32` spots (`#62 -> #30`)**.
  - **Hyperpop's `3.9×` Top-50 punch & off-Spotify Bandcamp coverage**: Hyperpop is just `3.6%` of cited songs yet claims **`14.0%` of the Top 50** (while Rock placed `0` of its `46` songs in the Top 50), and Bandcamp hosts **`64.3%` (`18 / 28`)** of 2026 songs absent from Spotify.

### Contact

Questions, feedback, or publication suggestions? Reach out to **Everett Anderson** on **[LinkedIn](https://www.linkedin.com/in/everett-anderson-swe/)** or open an issue on **[GitHub](https://github.com/eandx1/consensus-best-songs/issues)**.

## Architecture Overview

- **Zero-backend, zero-build static web app (`site/`)**:
  - Plain semantic HTML, vanilla ES6+ JavaScript, and modern CSS (`@layer`, CSS Grid, native `<dialog>`, CSS custom properties for structurally distinct visual skins).
  - Separate per-year payloads (`site/data/<year>/data.json` indexed by `site/data/years.json`) so client download and parse overhead stay constant as years are added.
  - Purely additive, single-curve ranking engine ($\text{Score}(i) = \sum_s w_s \cdot W(r_{i,s};\, C)$) with a live dockable curve bar and full URL query-string persistence for shareable custom rankings.
- **Reusable Python library & test suite (`python/`)**:
  - Managed with `uv` (Python 3.13+).
  - Shared `consensus_songs` package for Pydantic data schemas, reference ranking parity, media matching (Spotify, YouTube Music, Official Video, Apple Music, Bandcamp, SoundCloud), pluggable match verification, verified LLM quote extraction, link-health auditing, and publication-overlap clustering.
  - Unit tests + Playwright browser & visual regression tests.
- **Year-isolated inputs, parsers, and stage checkpoints (`years/<year>/`)**:
  - Per-year BeautifulSoup parsers (`years/<year>/parsers/`) tailored to that year's publication markup, extracting rank, artist, title, review text, embedded media links, and per-song review `#anchor` links.
  - Resumable stage checkpoints (`01_parsed` -> `02_canonical` -> `03_media` -> `04_quotes`) alongside local API caches and CSV manual override tables.

## Repository Layout

```text
consensus-best-songs/
├── docs/
│   ├── PLAN.md                   # 2026 & multi-year architecture, pipeline, and scope plan
│   ├── FEATURE_MAP.md            # UI/UX feature checklist (2025 baseline -> 2026+)
│   ├── SITE_COPY.md              # Canonical reference of user-facing UI copy across views & modals
│   ├── RANKING_REVIEW_2025.md    # 2025 ranking audit motivating the single-curve design
│   ├── VERIFIER_EXPERIMENT_2026.md # Stage 2 entity-matching verifier experiment write-up
│   └── QUOTE_EXPERIMENT_2026.md  # Stage 4 quote-extraction model bakeoff write-up
├── site/                         # Static web root deployed by Vercel
│   ├── 2025/ & 2026/             # Per-year static HTML shells (Top-25 JSON-LD + pre-rendered /year-in-data/ subpages)
│   ├── styles/                   # Base CSS + per-skin stylesheets
│   ├── fonts/                    # Self-hosted WOFF2 fonts
│   └── data/
│       ├── years.json            # Manifest of published years
│       ├── 2025/                 # Standalone 2025 data.json payload (882 songs, 29 lists)
│       └── 2026/                 # Standalone 2026 data.json payload (1,160 songs, 35 lists)
├── python/
│   ├── pyproject.toml            # Python 3.13+, uv-managed
│   ├── src/consensus_songs/      # Shared library modules
│   └── tests/                    # Unit + Playwright E2E/visual tests
├── personal/                     # Local-only personal listening tracker & BTL pairwise ranker
└── years/
    ├── 2025/                     # 2025 sources.py, BS4 parsers, overrides, notebooks, & analysis
    └── 2026/                     # 2026 sources.py, BS4 parsers, overrides, notebooks, & analysis
```

## Data & Media Hydration Pipeline

Each year's dataset runs through a resumable 5-stage offline/cached pipeline (`years/<year>/notebooks/01..05` importing `consensus_songs`):

1. **Stage 1 — Per-Publication BS4 Parsing (`01_parsed`)**:
   - Year-isolated BeautifulSoup parsers (`years/<year>/parsers/`) extract `(source, rank, artist, title, review_text, review_url, scraped_media)` from saved HTML scrapes, preserving per-song `#anchor` deep links and any embedded Spotify, Apple Music, YouTube, Bandcamp, or SoundCloud players.
2. **Stage 2 — Canonical Entity Resolution (`02_canonical`, [`spotify.py`](python/src/consensus_songs/matching/spotify.py) + [`verifier.py`](python/src/consensus_songs/matching/verifier.py) + [`systemone.py`](python/src/consensus_songs/matching/systemone.py))**:
   - Normalizes punctuation, acronyms, and featured-artist credits, runs Spotify track search, and cross-checks results against critic-scraped embeds (`scraped_media`).
   - Pairs deterministic **RapidFuzz** similarity + version-modifier guards (`remix`, `live`, `demo`, `acoustic`, cover acts) with **TypeSafe Jev** (`/v1/systemone` multi-candidate `choice` + `is_same_song` / `is_exact_version` `noul` heads), assigning authoritative **Spotify ISRCs** when on Spotify (or temporary `OTHER:` / `YT:` / `NAME:` fallback `canonical_id`s for off-Spotify releases) and routing disagreements to `review_queue.csv`.
3. **Stage 3 — Multi-Platform Media, Genre, & Apple ISRC Hydration (`03_media`, [`media.py`](python/src/consensus_songs/matching/media.py))**:
   - **Spotify Genres & Reference Duration ([`genres.py`](python/src/consensus_songs/matching/genres.py))**: Batch-50 lookups of primary artist (`artist0`) genres and millisecond track durations.
   - **Apple Music & Off-Spotify ISRC Promotion ([`apple_music.py`](python/src/consensus_songs/matching/apple_music.py) + [`media.py`](python/src/consensus_songs/matching/media.py))**: Batch-25 `filter[isrc]` catalog lookups with keyword-search fallback, RapidFuzz + TypeSafe Jev verification, explicit-version preference, and `geo.music.apple.com` link normalization (`98.4%` coverage in 2026, `99.1%` in 2025). For off-Spotify songs with a verified (`accepted` or `override`) non-colliding Apple Music `attributes.isrc`, Stage 3 promotes that ISRC to `canonical_id` (`isrc_source="apple_music"`, reaching `98.45%` total ISRC coverage and `100%` across multi-list 2026 songs; `99.09%` in 2025), preserving `stage2_canonical_id` for backward-compatible `media_overrides.csv` / cache lookups and supplying `apple_duration_ms` as the reference duration for YouTube verification.
   - **YouTube Music Audio & Official Video ([`youtube.py`](python/src/consensus_songs/matching/youtube.py))**: Separate `ytmusicapi` searches for studio audio (`music_id`, preferring `ATV` Art Tracks matching reference duration) and official music videos (`video_id`, strictly `null` when no official artist/label video exists), verified with TypeSafe Jev plus `playableInEmbed` / oEmbed checks (`98.4%+` embeddable coverage).
   - **Automated Bandcamp Hydration ([`bandcamp.py`](python/src/consensus_songs/matching/bandcamp.py))**: Since Bandcamp offers no public search API, songs without a critic-scraped or manual Bandcamp link run through a cached 3-step pipeline (`34.0%` coverage in 2026, `32.0%` in 2025, `~66%` of off-Spotify songs):
     1. *Wikidata Bulk SPARQL Anchor*: Batched `VALUES` queries (`wdt:P1902` Spotify Artist ID $\rightarrow$ `wdt:P3283` Bandcamp subdomain).
     2. *Cached Web Search (`Serper` / `Brave`)*: Unscoped `site:bandcamp.com "{primary_artist}" "{base_title}" -inurl:EmbeddedPlayer -site:daily.bandcamp.com` queries (`num=5, gl="us", hl="en"`) so label-hosted `<label>.bandcamp.com` releases are found alongside artist subdomains, strictly accepting only `*.bandcamp.com/(track|album)/<slug>` URLs and preferring `/track/` over 1-track `/album/` singles.
     3. *Two-Tier Verification*: Parses structured `<title>` + snippet metadata (`by {Artist}, released ...` / `from {Album} by {Artist}`), rejects bootleg DJ flips/refixes/stems/mashups/karaoke and multi-track parent LPs, and applies calibrated **Tier 1** (Wikidata subdomain match) vs. stricter **Tier 2** (label/non-Wikidata subdomain) RapidFuzz + TypeSafe Jev thresholds, routing borderline cases to `media_review_queue.csv`.
   - **Official Publication Playlist Audit ([`playlists.py`](python/src/consensus_songs/matching/playlists.py))**: Discovers embedded Spotify, Apple Music, and YouTube playlists in saved HTML scrapes and cross-audits their tracklists against Stage 2/3 matches (indexing `03_media` by both `canonical_id` and `stage2_canonical_id`).
4. **Stage 4 — Verified Review Quote Extraction (`04_quotes`, [`quotes.py`](python/src/consensus_songs/quotes.py))**:
   - Extracts concise critic quotes with **Claude Haiku 5.5 (`effort="high"`)** (keyed by Stage-2 `canonical_id` so quote caches stay decoupled from Stage-3 media re-hydration) and enforces deterministic forward-order normalized-substring verification (allowing `...` joins) against the scraped `review_text` (`1,481` verified quotes in 2026; `1,352` in 2025).
5. **Stage 5 — Overlap Clustering, Static Shells, & `data.json` Export ([`ranking.py`](python/src/consensus_songs/ranking.py) + [`site_shells.py`](python/src/consensus_songs/site_shells.py) + [`analysis/`](python/src/consensus_songs/analysis/))**:
   - Remaps Stage-4 quote citations onto any Stage-3 promoted Apple Music ISRCs via `align_quotes_to_promoted_ids()` before calling `build_year_data_json()` (keeping `ranking.py` a pure formatter), validates and writes `site/data/<year>/data.json` against `consensus_songs.schema.DataJson`, syncs per-year static HTML shells / Top-25 `ItemList` JSON-LD / pre-rendered `/<year>/year-in-data/` subpages and `site/sitemap.xml`, and runs editorial overlap clustering + 300-trial split-half curve sensitivity checks.

## Running Locally & Testing

### 1. Preview the Main Static Site (`site/`)

No build step is required — serve `site/` with any static HTTP server:

```bash
python3 -m http.server 8000 --directory site
```

Then open **`http://localhost:8000/`** in your browser.

- **Use `localhost` (not `127.0.0.1`)**: YouTube rejects raw IP-address origins (`127.0.0.1`) on major-label music video embeds, whereas `http://localhost:8000/` plays embedded videos normally.
- **Routing note**: On Vercel, [`vercel.json`](vercel.json) redirects `/` → `/2026/` and rewrites `/<year>/` → `/index.html`. When served directly via `python3 -m http.server`, opening `http://localhost:8000/` automatically loads the default year from `site/data/years.json`.

### 2. Run the Test Suite (`python/`)

```bash
cd python
uv sync
uv run pytest tests/unit                      # Fast unit tests, ranking parity, & parser checks
uv run pytest tests/e2e                       # Playwright E2E & axe WCAG AA tests
uv run python -m consensus_songs.schema ../site  # Validate years.json & data.json schemas
./scripts/test-docker.sh                      # Full suite + Linux visual regression tests in Docker
```

### 3. Personal Listening Tracker & Pairwise Ranker (`personal/`)

```bash
uv run --directory python python ../personal/server.py --year 2026 --port 8765 --open
```

Opens `http://localhost:8765/` backed by a gitignored local SQLite DB (`personal/data/2026.sqlite`). See [`personal/README.md`](personal/README.md) for details and keyboard shortcuts.

### 4. Audit Published Media Links & YouTube Embeddability (`check-links`)

[`link_checker.py`](python/src/consensus_songs/link_checker.py) audits the live IDs and URLs in `site/data/<year>/data.json` without touching pipeline search/LLM caches or mutating `data.json`:

```bash
# Audit all published years (2026 + 2025) across YouTube, Spotify, Apple Music, Bandcamp, SoundCloud, & other
uv run --project python check-links

# Audit a single year or spot-check only the Consensus Top 100 on specific platforms
uv run --project python check-links --year 2025
uv run --project python check-links --year 2026 --top 100 --platforms youtube,bandcamp

# Force fresh probes (ignoring the 24-hour resume cache) or write outputs to custom paths
uv run --project python check-links --year 2025 --refresh --csv-out /tmp/2025_issues.csv --json-out /tmp/2025_report.json

# Equivalent module invocation
uv run --project python python -m consensus_songs.link_checker --year 2026
```

- **Credentials**: YouTube (`YTMusic.get_song` + `oEmbed`), Bandcamp, SoundCloud, and `other` links work with zero API keys. When `<repo-root>/.env` (or `--env-file`) defines `SPOTIPY_CLIENT_ID` / `SPOTIPY_CLIENT_SECRET` and `APPLE_MUSIC_KEY_ID` / `APPLE_MUSIC_TEAM_ID` / `APPLE_MUSIC_AUTH_KEY`, Spotify and Apple Music run fast 50-ID batch API checks (with an automatic HTTP fallback for Apple Music if keys are absent).
- **Structured Outputs**: By default, each audited year writes two gitignored reports under `years/<year>/caches/` (alongside a 24-hour resumable `link_check_probe_cache.json`):
  - `years/<year>/caches/link_check_issues.csv` — Non-OK findings sorted by severity (`error` then `warning`) and Consensus `rank`, carrying `song_id` (`canonical_id`), `override_column` (`youtube_video_id`, `spotify_id`, `bandcamp_url`, etc.), `player_impact` (`player_broken` vs. `fallback_ok`), and `replacement_id` / `replacement_url` (e.g. Spotify track relinks or Bandcamp `301` moves) ready to paste into `years/<year>/overrides/media_overrides.csv`. Pass `--include-ok` to include all `ok` rows as well.
  - `years/<year>/caches/link_check_report.json` — Structured summary counts by platform plus the full `issues` array.

## Design Docs & Year-in-Data Analyses

- **[2026 Edition Overview (`years/2026/README.md`)](years/2026/README.md)** & **[2026 Year in Data (`years/2026/YEAR_IN_DATA.md`)](years/2026/YEAR_IN_DATA.md)** — 2026 overview, 2025->2026 architecture/feature upgrades, 35-source directory, and full 9-part empirical analysis & 16-SVG visual suite (including the interactive **[3D Publication Taste & Contrast Space](https://www.thestereorecord.com/analysis/2026/taste-space-3d.html)**, crawlable **[`/2026/year-in-data/`](https://www.thestereorecord.com/2026/year-in-data/)**, **[`ARTISTS.md`](years/2026/ARTISTS.md)**, and **[`EXCLUSIVE_SONGS.md`](years/2026/EXCLUSIVE_SONGS.md)**).
- **[AGENTS.md](AGENTS.md)** — Technical invariants, pipeline guardrails, security rules, and test commands for contributors and coding agents.
- **[2026 & Multi-Year Plan](docs/PLAN.md)** — Architectural design doc covering data pipeline stages, single-curve ranking math, and frontend design.
- **[UI & UX Feature Map](docs/FEATURE_MAP.md)** & **[Site Copy Reference](docs/SITE_COPY.md)** — Feature parity tree (2025 -> 2026+) and canonical inventory of live user-facing UI strings.
- **[2025 Ranking Engine Review](docs/RANKING_REVIEW_2025.md)** — Mathematical review of the 2025 ranking engine and boost interactions.
- **[2026 Entity-Matching Verifier Experiment](docs/VERIFIER_EXPERIMENT_2026.md)** — Stage 2 evaluation of RapidFuzz, TypeSafe Jev, and local Kev-4B.
- **[2026 Quote-Extraction Model Bakeoff](docs/QUOTE_EXPERIMENT_2026.md)** — Stage 4 evaluation of Gemini 4 Hydrogen vs. Claude Haiku 5.5 and deterministic quote verification.
- **[2026 Stage 5 Ranking, Group, & Weight Report](years/2026/analysis/STAGE5_REPORT_2026.md)** — Plain-English audit of publication overlap groups, source voting power, single-curve split-half calibration, and the 2026 leaderboard.
- **[Ranking Curve Retrospective: Zipf–Mandelbrot `(4, 6)`](years/2026/experiments/curve_comparison/RETROSPECTIVE.md)** — Why we replaced the piecewise interpolation formula with a first-principles Zipf–Mandelbrot curve (`C = 25` Consensus default, `C = 75` Conviction).
- **[2026 AI Engineering Retrospective](years/2026/AI_RETROSPECTIVE.md)** — End-to-end retrospective by Gemini Carbon (Medium effort) on the 2026 build, quantitative & UI experiments, architectural lessons, and human–AI collaboration.

## Ranking Model & Editorial Notes

- **Single Continuous Ranking Curve (`curve_position` $C \in [0, 100]$)**: Each citation contributes $w_s \cdot W(r_{i,s};\, C)$ with zero global boost multipliers, following the `#1`-normalized Zipf–Mandelbrot decay $W(r;\, C) = \left(\frac{1 + K}{r + K}\right)^P$ ($K = 64(1 - C/100)^4$, $P = 1 + 2(C/100)^6$) from deep-breadth overdrive (`C = 0`) through **Consensus** (`C = 25`, default) and **Conviction** (`C = 75`) up to pure `1/r^3` `#1` passion (`C = 100`).
- **Midpoint Shadow Ranks & Hybrid Multi-Song Slots**: Unranked lists use a configurable midpoint shadow rank $(1 + N) / 2$. When *The Guardian* (2026) bundled multiple Top-20 tracks by repeat artists into a single numbered slot, the lead track uses its published integer rank (`1..20`) and the 7 bundled runner-up tracks use `uses_shadow_rank: true` with a configurable back-half Top-20 `shadow_rank` (`15.5`).
- **Artist Acclaim Boost & One Song Per Artist**: Optional `Off / On` switches (`?artist_boost=1`, `?one_per_artist=1`) in Tune Ranking handle artists who split critic votes across multiple tracks—either folding a decayed share of an artist's lower-ranked tracks ($0.25 \sum_{m \ge 2} 0.70^{m-2} S_{(m)}$) into their currently highest-scoring lead track, or filtering the leaderboard to each artist's top track.

## Roadmap & TODOs

- [x] **v1.1 Light & Dark modes + automatic OS theme detection** (`Auto` / `Light` / `Dark` in `☰`, persisted in `localStorage`, defaulting to Dark unless `(prefers-color-scheme: light)` matches).
- [x] **v1.1 Port 2025 (`/2025/`) & host-matched domain redirects** (`882` songs across `29` sources in `site/data/2025/data.json`, plus `bestsongs2025.com` / `bestsongs2026.com` redirects in [`vercel.json`](vercel.json)).
- [x] **v1.1 In-Page Continuous Mini-Player** ("Play Through the List" persistent `youtube-nocookie.com` split-shelf player with live re-ranking queue tracking).
- [x] **v1.1 Artist Acclaim Boost & One Song Per Artist** (1:1 Python [`ranking.py`](python/src/consensus_songs/ranking.py) + JS [`site/app.js`](site/app.js) parity and Ranking Details boost breakdown).
- [x] **v1.1 Automated Bandcamp Link Hydration ([`bandcamp.py`](python/src/consensus_songs/matching/bandcamp.py))** (Wikidata SPARQL + cached Serper/Brave search + two-tier RapidFuzz/Jev verification: `394 / 1,160` songs in 2026, `282 / 882` songs in 2025).
- [x] **v1.1 Late-December 2026 roster expansion, `1.00/0.90` flagship weight calibration, & `100%` genre coverage** (`35` lists / `1,160` songs / `1,780` citations adding *The Quietus* and *POW Magazine*, `1.00`-ceiling weight tiering in [`years/2026/sources.py`](years/2026/sources.py), and `100%` genre coverage across both `1,160 / 1,160` 2026 songs and `882 / 882` 2025 songs).
- [x] **v1.1 Collapsible Search & Genre / Publication Filter Bar** (`/` shortcut, diacritic-insensitive multi-token search `?q=`, searchable multi-select `?genre=` and `?list=` dropdowns in Global Order, 1:1 Python + JS parity).
- [x] **v1.1 `+Acclaim` badge & accessible tooltip on boosted song cards** (inline borderless `--primary` indicator when `?artist_boost=1` boosts an artist's lead track).
- [x] **v1.1 Expanded 2026 Year in Data repo analyses, crawlable `/<year>/year-in-data/` full-page view, & Top-25 `ItemList` JSON-LD ([`years/2026/README.md`](years/2026/README.md), [`YEAR_IN_DATA.md`](years/2026/YEAR_IN_DATA.md), [`ARTISTS.md`](years/2026/ARTISTS.md), [`EXCLUSIVE_SONGS.md`](years/2026/EXCLUSIVE_SONGS.md), [`site_shells.py`](python/src/consensus_songs/site_shells.py))** (`16` SVG visualizations, interactive 3D publication contrast explorer mirrored at `/analysis/2026/taste-space-3d.html`, `2025 & 2026` cross-year vote-splitting sidecar `cross_year.json`, pre-rendered `/<year>/year-in-data/` subpages with full Back/Forward scroll restoration, and Schema.org Top-25 `ItemList` JSON-LD in `site/<year>/index.html`).
- [x] **v1.1 Muted `0.00`-weight source visual feedback** (dimmed in-place `.source-pill.is-muted` citations on song cards that stay clickable for Reviews, dimmed `(Muted)` + `0.00` rows in Ranking Details, and dimmed `0.00` slider rows in Tune Ranking).
- [x] **v1.2 Custom-ranking sharing link & explanation** (shared custom-URL summary banner above `#1` explaining active non-default tuning with quick *Copy link* / *Tune* / *Reset* actions, plus a one-tap **`Copy link`** button in the Tune modal footer).
- [x] **v1.2 Apple Music ISRC hydration for non-Spotify songs** (collision-safe Stage 3 promotion of verified Apple Music `attributes.isrc` values onto off-Spotify songs across 2026 and 2025, preserving `stage2_canonical_id` override/audit compatibility and reaching `100%` ISRC coverage on multi-list 2026 tracks for Soundiiz / TuneMyMusic CSV imports).
- [x] **v1.2 Standalone media link & embeddability checker (`uv run check-links`)** ([`link_checker.py`](python/src/consensus_songs/link_checker.py) CLI auditing 2025 & 2026 YouTube embeddability + fallback impact, Spotify relinks/playability, Apple Music catalog IDs, and Bandcamp/SoundCloud redirects or `404`s into structured CSV + JSON reports).
- [x] **v1.2 Automated Playwright Docker visual regression checks on PRs** (re-enabled the `Visual Regression (Docker)` job on `pull_request` and `push` in [`.github/workflows/test.yml`](.github/workflows/test.yml)).
- [ ] **[v1.2] Quick group / category source weight presets in `Tune Ranking` ([#98](https://github.com/eandx1/consensus-best-songs/issues/98))**: One-tap preset chips ("Lenses") and/or per-category quick actions (*Critical Authority*, *Tastemakers*, *Specialists*, *Mainstream*) at the top of *Source Weights* that serialize directly to `?w_*` URL params.
- [ ] **[v1.2+] Deferred & parking-lot enhancements**: Monitor optional late-straggler 2026 lists ([`#99`](https://github.com/eandx1/consensus-best-songs/issues/99)), evaluate Spotify OAuth playlist export ([`#95`](https://github.com/eandx1/consensus-best-songs/issues/95)), optional third visual skin ([`#97`](https://github.com/eandx1/consensus-best-songs/issues/97)), `Cards ↔ Compact` row view toggle ([`#101`](https://github.com/eandx1/consensus-best-songs/issues/101)), live `▲ +N / ▼ -N` rank-shift badges ([`#96`](https://github.com/eandx1/consensus-best-songs/issues/96)), and *"Find My Critic Twin"* ([`#100`](https://github.com/eandx1/consensus-best-songs/issues/100)).

## License

[MIT](LICENSE)
