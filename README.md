# The Stereo Record (Consensus Best Songs)

Static web app and Python data pipeline for **The Stereo Record** — aggregating, normalizing, and interactively ranking year-end **"Best Songs of the Year"** critic lists across years (**2026** and **2025**, architected for future editions).

Builds on the lessons and foundation of [`consensus-best-songs-2025`](https://github.com/eandx1/consensus-best-songs-2025).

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
│   ├── FEATURE_MAP.md            # UI/UX feature checklist (2025 baseline -> 2026 v1.0)
│   ├── RANKING_REVIEW_2025.md    # 2025 ranking audit motivating the single-curve design
│   ├── VERIFIER_EXPERIMENT_2026.md # Stage 2 entity-matching verifier experiment write-up
│   └── QUOTE_EXPERIMENT_2026.md  # Stage 4 quote-extraction model bakeoff write-up
├── site/                         # Static web root deployed by Vercel
│   ├── 2025/ & 2026/             # Thin per-year static HTML shells (social preview meta tags)
│   ├── styles/                   # Base CSS + per-skin stylesheets
│   ├── fonts/                    # Self-hosted WOFF2 fonts
│   └── data/
│       ├── years.json            # Manifest of published years
│       ├── 2025/                 # Standalone 2025 data.json payload (882 songs, 29 lists)
│       └── 2026/                 # Standalone 2026 data.json payload (1,052 songs, 33 lists)
├── python/
│   ├── pyproject.toml            # Python 3.13+, uv-managed
│   ├── src/consensus_songs/      # Shared library modules
│   └── tests/                    # Unit + Playwright E2E/visual tests
├── personal/                     # Local-only personal listening tracker & BTL pairwise ranker
└── years/
    ├── 2025/                     # 2025 config, BS4 parsers, overrides, notebooks, & analysis
    └── 2026/                     # 2026 config, BS4 parsers, overrides, notebooks, & analysis
```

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

## Design Docs

- **[AGENTS.md](AGENTS.md)** — Technical invariants, data schemas, security rules, and test commands for contributors and coding agents.
- **[2026 & Multi-Year Plan](docs/PLAN.md)** — Full technical plan, data pipeline stages, ranking model, and v1.0 vs. v1.1 roadmap.
- **[UI & UX Feature Map](docs/FEATURE_MAP.md)** — Complete feature tree comparing the 2025 baseline against 2026 v1.0.
- **[2025 Ranking Engine Review](docs/RANKING_REVIEW_2025.md)** — Mathematical review of the 2025 ranking engine and boost interactions.
- **[2026 Entity-Matching Verifier Experiment](docs/VERIFIER_EXPERIMENT_2026.md)** — Stage 2 evaluation of RapidFuzz, TypeSafe Jev, and local Kev-4B.
- **[2026 Quote-Extraction Model Bakeoff](docs/QUOTE_EXPERIMENT_2026.md)** — Stage 4 evaluation of Gemini 4 Hydrogen vs. Claude Haiku 5.5 and deterministic quote verification.
- **[2026 Stage 5 Ranking, Group, & Weight Report](years/2026/analysis/STAGE5_REPORT_2026.md)** — Plain-English audit of publication overlap groups, source voting power, single-curve split-half calibration, and the 2026 leaderboard.
- **[Ranking Curve Retrospective: Zipf–Mandelbrot `(4, 6)`](years/2026/experiments/curve_comparison/RETROSPECTIVE.md)** — Why we replaced the piecewise interpolation formula with a first-principles Zipf–Mandelbrot curve (`C = 25` Consensus default, `C = 75` Conviction).

## 2026 Editorial & Ranking Notes

- **Single Continuous Ranking Curve (`curve_position` $C \in [0, 100]$)**: Each citation contributes $w_s \cdot W(r_{i,s};\, C)$ with zero global boost multipliers, following the Zipf–Mandelbrot decay $W(r;\, C) = \left(\frac{1 + K}{r + K}\right)^P$ with $K = 64(1 - C/100)^4$ and $P = 1 + 2(C/100)^6$—interpolating smoothly from deep-breadth left overdrive (`C = 0`, `K = 64, P = 1`) through **Consensus** (`C = 25`, `K = 20.25, P ≈ 1`, default) and **Conviction** (`C = 75`, `K = 0.25, P ≈ 1.36`) up to steep `1/r^3` `#1` obsession at `C = 100` (`K = 0, P = 3`).
- **Midpoint Shadow Ranks & Hybrid Multi-Song Slots**: Unranked lists use a configurable midpoint shadow rank $(1 + N) / 2$. When *The Guardian* (2026) bundled multiple Top-20 tracks by repeat artists into a single numbered slot, the lead track uses its published integer rank (`1..20`) and the 7 bundled runner-up tracks use `uses_shadow_rank: true` with a configurable back-half Top-20 `shadow_rank` (`15.5`).

## TODOs

- [x] **v1.1 Light & Dark modes + automatic OS theme detection**:
  - Added Daylight Ivory Light mode ([`site/styles/skins/light.css`](site/styles/skins/light.css)) with an inverted main-page year badge alongside Midnight Blue Dark mode ([`site/styles/skins/dark.css`](site/styles/skins/dark.css)), pre-paint `Auto` / `Light` / `Dark` resolution (`Auto` defaults to Dark unless `(prefers-color-scheme: light)` matches, with manual overrides saved in `localStorage`), and a `Theme` switcher in the hamburger menu (`☰`). Theme prototypes live in [`years/2026/experiments/theme_exploration/`](years/2026/experiments/theme_exploration/).
- [ ] **Expanded 2026 repo analyses & Artist Boost feature**:
  - Add 2025-style deep-dive analyses under `years/2026/analysis/` (artist-level overall acclaim & multi-song vote-splitting leaderboards, genre distributions across critic clusters, release/carryover patterns, and a reader-facing 2026 write-up).
  - Design and ship the **Artist Boost** ranking control (1:1 Python + JS parity in [`ranking.py`](python/src/consensus_songs/ranking.py) and [`site/app.js`](site/app.js)) giving an artist's lead song—or a decaying curve across their catalog of cited songs—a boost when they place multiple tracks across year-end lists.
- [x] **Port 2025 into the multi-year site (`/2025/`) & add `vercel.json` host-matched year redirects**:
  - Migrated and re-hydrated the 2025 dataset to `site/data/2025/data.json` (`882` songs across `29` sources), registered `2025` in `site/data/years.json`, generated thin per-year HTML shells (`site/2025/index.html`, `site/2026/index.html`), enabled the header year badge and hamburger menu **Edition** switchers, and added `has: [{ "type": "host", ... }]` redirect rules in [`vercel.json`](vercel.json) for `bestsongs2025.com` -> `/2025/` and `bestsongs2026.com` -> `/2026/` (attach `bestsongs2025.com` and `bestsongs2026.com` directly to Production in Vercel rather than UI hostname-only redirects so `vercel.json` host rules handle the year paths).
- [ ] **Rebalance category & source weights once remaining December lists arrive**: Re-run the Stage 5 voting-power scorecard (`years/2026/notebooks/05_clusters_and_export.ipynb`) after adding any remaining late-December lists (*Time*, *The Quietus*, *Anthony Fantano / The Needle Drop*, and any additional hip-hop specialist such as *Okayplayer*) to check `Tastemakers`' overall voting share against `Critical Authority`, `Mainstream`, and `Specialists`.
- [ ] **Revisit songs missing genres**: Review the 13 non-Spotify / non-Apple Music tracks with empty `genres` (`audits["missing_genres"]` in `years/2026/notebooks/03_media_hydration.ipynb` / blank `genres` in `years/2026/checkpoints/03_media.csv`) and decide whether to assign `genres_override` values in `years/2026/overrides/media_overrides.csv`.
- [ ] **Backfill additional Bandcamp links**: Find and add more `bandcamp_url` entries in `years/2026/overrides/media_overrides.csv` for independent/electronic releases where publications didn't embed a Bandcamp player.
- [ ] **[v1.2] Re-enable Playwright Docker visual regression checks on PRs**: Once UI and v1.1 skin iteration stabilizes, remove the `workflow_dispatch`-only guard on the `visual` job in [`.github/workflows/test.yml`](.github/workflows/test.yml) so Linux pixel-snapshot checks run automatically on pull requests again.
- [ ] **[v1.3] Shared custom-URL explanation banner**: Show a compact summary bar above `#1` when arriving via a customized URL (`?curve=...`, `?min_sources=...`, `?w_*=...`, `?sr_*=...`) explaining the active custom tuning with quick *Edit* / *Reset* actions.

## License

[MIT](LICENSE)
