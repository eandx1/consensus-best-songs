# Consensus Best Songs

Static web app and Python data pipeline for aggregating, normalizing, and interactively ranking year-end **"Best Songs of the Year"** critic lists across years (starting with **2026**, with a multi-year architecture ready for **2025** backfill and future editions).

Builds on the lessons and foundation of [`consensus-best-songs-2025`](https://github.com/eandx1/consensus-best-songs-2025).

## Architecture Overview

- **Zero-backend, zero-build static web app (`site/`)**:
  - Plain semantic HTML, vanilla ES6+ JavaScript, and modern CSS (`@layer`, CSS Grid, native `<dialog>`, CSS custom properties for structurally distinct visual skins).
  - Separate per-year payloads (`site/data/<year>/data.json` indexed by `site/data/years.json`) so client download and parse overhead stay constant as years are added.
  - Purely additive, single-curve ranking engine ($\text{Score}(i) = \sum_s w_s \cdot W(r_{i,s};\, t)$) with a live dockable curve bar and full URL query-string persistence for shareable custom rankings.
- **Reusable Python library & test suite (`python/`)**:
  - Managed with `uv` (Python 3.13+).
  - Shared `consensus_songs` package for Pydantic data schemas, reference ranking parity, media matching (Spotify, YouTube Music, Official Video, Apple Music, Bandcamp, SoundCloud), pluggable match verification, verified LLM quote extraction, link-health auditing, and publication-overlap clustering.
  - Unit tests + Playwright browser & visual regression tests.
- **Year-isolated inputs, parsers, and stage checkpoints (`years/<year>/`)**:
  - Per-year BeautifulSoup parsers (`years/2026/parsers/`) tailored to that year's publication markup, extracting rank, artist, title, review text, embedded media links, and per-song review `#anchor` links.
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
│   ├── styles/                   # Base CSS + per-skin stylesheets
│   ├── fonts/                    # Self-hosted WOFF2 fonts
│   └── data/
│       ├── years.json            # Manifest of published years
│       └── 2026/                 # Standalone 2026 data.json payload
├── python/
│   ├── pyproject.toml            # Python 3.13+, uv-managed
│   ├── src/consensus_songs/      # Shared library modules
│   └── tests/                    # Unit + Playwright E2E/visual tests
└── years/
    └── 2026/                     # 2026 config, BS4 parsers, overrides, notebooks, & analysis
```

## Design Docs

- **[AGENTS.md](AGENTS.md)** — Technical invariants, data schemas, security rules, and test commands for contributors and coding agents.
- **[2026 & Multi-Year Plan](docs/PLAN.md)** — Full technical plan, data pipeline stages, ranking model, and v1.0 vs. v1.1 roadmap.
- **[UI & UX Feature Map](docs/FEATURE_MAP.md)** — Complete feature tree comparing the 2025 baseline against 2026 v1.0.
- **[2025 Ranking Engine Review](docs/RANKING_REVIEW_2025.md)** — Mathematical review of the 2025 ranking engine and boost interactions.
- **[2026 Entity-Matching Verifier Experiment](docs/VERIFIER_EXPERIMENT_2026.md)** — Stage 2 evaluation of RapidFuzz, TypeSafe Jev, and local Kev-4B.
- **[2026 Quote-Extraction Model Bakeoff](docs/QUOTE_EXPERIMENT_2026.md)** — Stage 4 evaluation of Gemini 4 Hydrogen vs. Claude Haiku 5.5 and deterministic quote verification.
- **[2026 Stage 5 Ranking, Group, & Weight Report](years/2026/analysis/STAGE5_REPORT_2026.md)** — Plain-English audit of publication overlap groups, source voting power, single-curve split-half calibration, and the 2026 leaderboard.

## 2026 Editorial & Ranking Notes

- **Single Continuous Ranking Curve (`curve_position` $t \in [0, 100]$)**: Each citation contributes $w_s \cdot W(r_{i,s};\, t)$ with zero global boost multipliers, interpolating smoothly from ultra-flat consensus (`t = 0`, `K = 50`) through **Consensus** (`t = 30`, `K = 20`, default) and **Conviction** (`t = 75`, `P ≈ 0.815`), accelerating quadratically from `t = 60` (`P = 0.55`) up to steep `#1` obsession at `t = 100` (`P = 1.85`).
- **Midpoint Shadow Ranks & Hybrid Multi-Song Slots**: Unranked lists use a configurable midpoint shadow rank $(1 + N) / 2$. When *The Guardian* (2026) bundled multiple Top-20 tracks by repeat artists into a single numbered slot, the lead track uses its published integer rank (`1..20`) and the 7 bundled runner-up tracks use `uses_shadow_rank: true` with a configurable back-half Top-20 `shadow_rank` (`15.5`).

## TODOs

- [ ] **Rebalance category & source weights once remaining December lists arrive**: Re-run the Stage 5 voting-power scorecard (`years/2026/notebooks/05_clusters_and_export.ipynb`) after adding pending publications (*New York Times*, *NME*, *The Quietus*, *Time*, *The Independent*, *Variety*, and any dedicated hip-hop specialist such as *HotNewHipHop* / *Okayplayer*) to check `Tastemakers`' overall voting share against `Critical Authority`, `Mainstream`, and `Specialists`.
- [ ] **Revisit songs missing genres**: Review the 14 non-Spotify / non-Apple Music tracks with empty `genres` (`audits["missing_genres"]` in `years/2026/notebooks/03_media_hydration.ipynb` / blank `genres` in `years/2026/checkpoints/03_media.csv`) and decide whether to assign `genres_override` values in `years/2026/overrides/media_overrides.csv`.
- [ ] **Backfill additional Bandcamp links**: Find and add more `bandcamp_url` entries in `years/2026/overrides/media_overrides.csv` for independent/electronic releases where publications didn't embed a Bandcamp player.

## License

[MIT](LICENSE)
