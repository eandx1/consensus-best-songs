# AGENTS.md

## Project Overview

**Consensus Best Songs** aggregates year-end *"Best Songs of the Year"* critic lists across years (starting with **2026**), normalizes tracks across streaming platforms, extracts verified review quotes, and serves a static, interactive ranking web app where every customization persists in the URL.

For detailed roadmap and UI feature checklists, consult:
- [`docs/PLAN.md`](docs/PLAN.md) — Architecture, data pipeline stages, ranking math, and v1.0 vs. v1.1 scope.
- [`docs/FEATURE_MAP.md`](docs/FEATURE_MAP.md) — Complete UI/UX feature checklist (carried over and updated from the 2025 site).

For the code and data for the previous incarnation from 2025, see ~/projects/consensus-best-songs-2025.

---

## Technical Design

- **Hosting & Routing**: Static site deployed on Vercel (`site/` as web root) with path-based year routing (`/2026/`, `/2025/`, and `/` -> latest year, plus `/<year>/year-in-data/` subpages).
- **Frontend Stack**:
  - Plain semantic HTML5 (`<article>`, `<dialog>`, `<nav>`, `<fieldset>`).
  - Vanilla JavaScript (ES6+), zero frameworks (no React/Vue), **zero build steps** (no Webpack/Vite/Tailwind CLI).
  - **Vanilla Modern CSS**: `@layer reset, base, layout, components, skins;`, CSS Grid/Flexbox, and CSS custom properties (`[data-skin="dark"]` Midnight Blue Note and `[data-skin="light"]` Daylight Ivory, with pre-paint `Auto` / `Light` / `Dark` resolution persisted in `localStorage` and defaulting to Dark unless `(prefers-color-scheme: light)` matches)—not Pico CSS.
  - **Video Previews & Playback**: Zero-dependency native `<button class="video-preview">` + `<picture>` (`hqdefault.webp` with `hqdefault.jpg` fallback, `video_id` preferred, `music_id` fallback) on song cards backed by a single persistent `youtube-nocookie.com` `#mini-player` container that plays directly over the active song card's `16:9` slot (`data-mode="card"`), auto-docks into a floating Mini-Player (`data-mode="docked"`) when scrolled out of view while playing (and returns to the card when scrolled back), and expands into a full-viewport theater view (`data-mode="landscape"`) when rotated horizontally on mobile.
  - **Typography**: Self-hosted WOFF2 fonts under `site/fonts/` to avoid layout shift (CLS).
- **Per-Year Data Isolation**:
  - Each year ships a standalone `site/data/<year>/data.json` indexed by `site/data/years.json`. Never merge multiple years into a single payload.
  - Treat `data.json` as an **immutable source of truth** on the client; all rankings and filters are computed as a derived view in `<5ms` on slider `input` events so live curve dragging stays smooth on mobile and desktop.
- **URL State Persistence**:
  - Synchronize non-default ranking and list state (curve position, artist options `artist_boost` / `one_per_artist`, source weights `w_*`, shadow ranks `sr_*`, `min_sources`, search/filter state `q` / `genre` / `list`, and display count `n`) to `window.location.search` via `URLSearchParams` + `history.replaceState` (while keeping Light/Dark theme selection as a browser-level `localStorage` preference).
  - Keep URLs sparse: write **only** parameters that differ from `data.json` defaults. Every URL must be deep-linkable and reproducible.
- **Copy & Tone**:
  - Keep UI labels, tooltips, modals, and documentation concise and direct. Avoid LLM filler phrasing and decorative emoji prefixes on headings/controls; prefer inline SVG icons and clean typographic badges.

---

## Repository Layout

```text
consensus-best-songs/
├── .github/workflows/            # CI: pytest + Playwright E2E/visual, Pydantic JSON validation, PR review
├── docs/
│   ├── PLAN.md                   # Architecture, pipeline stages, and v1.0 / v1.1 scope
│   ├── FEATURE_MAP.md            # Complete UI/UX feature map
│   └── RANKING_REVIEW_2025.md    # Historical 2025 math audit
├── site/                         # Static web root deployed by Vercel (zero build step)
│   ├── index.html                # Semantic HTML app shell & <dialog> modals
│   ├── 2025/ & 2026/             # Synced per-year static HTML shells (Top-25 JSON-LD + /year-in-data/)
│   ├── app.js                    # Client-side ranking engine, URL sync, live-tune bar, rendering
│   ├── styles/
│   │   ├── main.css              # Layered base, layout, and component styles
│   │   └── skins/                # Per-skin custom properties & structural overrides
│   ├── fonts/                    # Self-hosted WOFF2 fonts
│   └── data/
│       ├── years.json            # Manifest of available years
│       ├── 2025/data.json        # Immutable 2025 song & config payload
│       └── 2026/                 # Immutable 2026 data.json + cross_year.json split sidecar
├── python/
│   ├── pyproject.toml            # Python 3.13+, uv-managed `consensus-songs` package
│   ├── src/consensus_songs/      # Reusable, year-agnostic library code
│   │   ├── schema.py             # Pydantic models (ParsedEntry, Song, DataJson, CrossYearJson)
│   │   ├── ranking.py            # Reference ranking engine (strict 1:1 parity with site/app.js)
│   │   ├── site_shells.py        # Static per-year HTML shell, Top-25 JSON-LD, & sitemap generator
│   │   ├── html_utils.py         # Markup-agnostic text normalizers & media URL ID extractors
│   │   ├── matching/             # Spotify, YouTube/YTM, Apple Music (+ISRC promotion), Bandcamp, & verifier
│   │   ├── quotes.py             # Pluggable LLM quote extractor + deterministic '...' substring check
│   │   ├── link_checker.py       # CLI auditor (`check-links`) for link rot, drift, & YouTube embeddability
│   │   └── analysis/             # Overlap clustering, split-half sensitivity, Year-in-Data SVG plots
│   └── tests/
│       ├── unit/                 # Fast unit tests for parsers, matching, verifier, ranking, quotes
│       └── e2e/                  # Playwright browser, accessibility (axe), & visual regression tests
├── personal/                     # Local-only personal listening tracker & BTL pairwise ranker (ignore unless requested)
└── years/
    └── 2025/ & 2026/             # Year-isolated inputs, BS4 parsers, overrides, and notebooks
        ├── config.yaml           # Sources, URLs, list types, weights, default curve position
        ├── parsers/              # Per-publication BS4 parsers tailored to 2026 HTML markup
        ├── overrides/            # Tracked CSV manual overrides & verifier review queues
        ├── scrapes/              # Raw outerHTML files (*.html gitignored) + list tracking CSV
        ├── caches/               # Gitignored API & LLM JSON caches
        ├── checkpoints/          # Gitignored stage outputs (01_parsed .. 04_quotes)
        ├── notebooks/            # Thin interactive stage notebooks importing `consensus_songs`
        └── analysis/             # Generated 2026 SVG charts & write-ups
```

> **Scope Note**: Ignore `personal/` during normal pipeline, ranking, or `site/` tasks unless the user explicitly asks to work on the personal listening/ranking tool.

---

## Ranking Engine Invariants

1. **Purely Additive Single-Curve Model (v1.0)**:
   - Each song's score is strictly the weighted sum of its per-list curve values:
     $$\text{Score}(i) = \sum_{s \in \text{lists}(i)} w_s \cdot W(r_{i,s};\, C)$$
   - **No global boost multipliers** (Podium `#1/#2/#3`, Provocation, Cluster, and Consensus boosts were intentionally retired for 2026).
   - A single continuous `curve_position` parameter $C \in [0, 100]$ drives the Zipf–Mandelbrot decay curve $W(r;\, C) = \left(\frac{1 + K}{r + K}\right)^P$ with $K = 64(1 - C/100)^4$ and $P = 1 + 2(C/100)^6$, normalized so $W(1;\, C) = 1.0$: interpolating smoothly from deep-breadth left overdrive (`C = 0`, `K = 64, P = 1`) through the **Consensus** (`C = 25`, `K = 20.25, P ≈ 1`, default) and **Conviction** (`C = 75`, `K = 0.25, P ≈ 1.36`) snap marks up to pure `1/r^3` `#1` passion at `C = 100` (`K = 0, P = 3`).
   - Unranked lists use a configurable midpoint **Shadow Rank** $\bar{r} = (1 + N) / 2$. Hybrid ranked lists that bundle additional unnumbered picks into a single artist slot (e.g. *The Guardian* 2026, default `15.5`) may also define a source-level `shadow_rank` applied only to citations with `uses_shadow_rank: true` (and must receive a Shadow Rank slider + URL sync whenever `shadow_rank` is defined).
   - Setting a source's `weight` to `0` must completely zero out its score contribution and exclude songs whose remaining active contributions are all zero.
   - Do **not** cap scraped list lengths (e.g., 200-song lists stay intact).
2. **Strict 1:1 Python <-> JavaScript Parity**:
   - Any change to scoring, filtering, normalization, or tie-breaking in `site/app.js` **must** be mirrored identically in `python/src/consensus_songs/ranking.py` and covered by parity tests.

---

## Data Models

### 1. Frontend Payload (`site/data/<year>/data.json`)

Validated in CI against `python/src/consensus_songs/schema.py`:

```text
root (object)
├── year (integer: e.g. 2026)
├── config (object)
│   ├── ranking (object)
│   │   ├── curve_position (number: 0..100, default 25)
│   │   ├── min_sources (integer: 1..10, default 1)
│   │   ├── artist_boost (boolean, optional: default false)
│   │   └── one_per_artist (boolean, optional: default false)
│   ├── clusters (object: map of cluster_id -> metadata)
│   │   └── [cluster_id] (object)
│   │       ├── name (string)
│   │       └── descriptor (string)
│   └── sources (object: map of source_key -> source_config)
│       └── [source_key] (object)
│           ├── url (string: canonical article URL)
│           ├── weight (float: 0.0..1.5)
│           ├── cluster (string: key in config.clusters)
│           ├── type (string: "ranked" | "unranked")
│           ├── song_count (integer)
│           ├── full_name (string, optional)
│           └── shadow_rank (float, optional: required when type == "unranked"; also allowed on hybrid "ranked" sources with unnumbered bundled citations)
└── songs (array of song objects)
    └── [song] (object)
        ├── id (string: Spotify or Stage-3 promoted Apple Music ISRC when available, else deterministic OTHER:/YT:/NAME: fallback ID)
        ├── artist (string)
        ├── artist_id (string, optional: canonical primary artist ID)
        ├── name (string: song title)
        ├── list_count (integer: number of citing sources)
        ├── genres (string, optional)
        ├── sources (array of source citations)
        │   └── [citation] (object)
        │       ├── name (string: key in config.sources)
        │       ├── rank (integer, optional: present when source is ranked)
        │       ├── uses_shadow_rank (boolean, optional: true when unranked)
        │       ├── quote (string, optional: verified substring excerpt)
        │       └── review_url (string, optional: per-song #anchor or sub-page URL; falls back to source.url)
        └── media (object)
            ├── spotify (object, optional)    -> { id: string }
            ├── youtube (object, optional)    -> { video_id?: string, music_id?: string }
            ├── apple (object, optional)      -> { url: string }
            ├── bandcamp (object, optional)   -> { url: string }
            ├── soundcloud (object, optional) -> { url: string }
            └── other (object, optional)      -> { url: string }
```

### 2. Per-Year BS4 Parser Output (`ParsedEntry` -> `01_parsed`)

Each parser in `years/<year>/parsers/` is isolated to that year's HTML markup and produces `ParsedEntry` records with:
- `source` (`str`), `rank` (`int | None`), `artist` (`str`), `title` (`str`), `review_text` (`str | None`)
- `review_url` (`str | None`): Full URL including paginated sub-page and song element `#id` anchor when present in the DOM.
- `scraped_media` (`dict[str, str]`): Any `spotify`, `youtube`, `apple_music`, `bandcamp`, or `soundcloud` links/embeds found directly in the song's HTML block (used as Stage 1 matching seeds).

---

## Security & Secrets Hygiene

- **XSS Prevention**: Always sanitize data-driven strings with `escapeHtml()` before inserting into DOM `innerHTML` or attribute values, and validate external URLs (`https://` / `http://`) before rendering `href` attributes.
- **External Links**: Include `rel="noopener noreferrer"` on all `target="_blank"` links.
- **CSV Safety**: Always escape fields via `escapeCSVField()` (quoting commas, quotes, CR/LF) when generating playlist CSV exports.
- **Git & Secrets**: Never commit raw publication scrapes (`years/*/scrapes/*.html`), API keys (`.env*`), `ytmusicapi` auth files (`browser.json`, `oauth.json`), or raw API/LLM caches (`years/*/caches/`).

---

## Testing & Verification

All Python code and browser tests live under `python/` and use `uv` (Python 3.13+):

```bash
cd python
uv sync                  # Install dependencies & editable consensus_songs package
uv run pytest tests/unit # Fast unit tests (schema, ranking, quotes, matching, parsers, link_checker)
uv run pytest tests/e2e  # Playwright E2E + axe accessibility tests (visual tests auto-skipped on macOS)
uv run check-links --year 2026 --top 25 # Live media link & YouTube embeddability audit (-> years/<year>/caches/link_check_{issues.csv,report.json})
```

- **Schema Validation**: Any generated or test `data.json` must validate cleanly against `consensus_songs.schema.DataJson`.
- **Quote Verification**: Every LLM-extracted quote must pass deterministic normalized-substring verification (allowing `...` joins) against the scraped `review_text`; never bypass verification.
- **Visual Regression Tests**: Run inside the pinned Linux Playwright Docker container so font rendering matches GitHub Actions CI.

---

## Agent Sandbox Execution

- **Direct Sandbox Bypass (`BypassSandbox: true`)**: Skip the initial sandboxed attempt and run directly with `BypassSandbox: true` for single commands that:
  - Run Playwright E2E tests (`pytest tests/e2e`) or Playwright scripts connecting to a local `127.0.0.1` HTTP server.
  - Make live network requests to `spotify.com`, `apple.com` (`api.music.apple.com`), `youtube.com` (`music.youtube.com`), `bandcamp.com`, `soundcloud.com`, `wikidata.org` (`query.wikidata.org`), `serper.dev` (`google.serper.dev`), `typesafe.ai`, or `anthropic.com`.
  - Run `git` write or remote operations (`add`, `commit`, `checkout`, `branch`, `pull`, `push`) or `gh-gemini` CLI calls.
  - Copy user-reviewed CSV files from `~/Downloads/`.
- **Keep Offline Work Sandboxed**: Run offline Python scripts, cache inspections, file processing, and `pytest` unit tests inside the standard sandbox (`BypassSandbox: false`), splitting mixed chains so only the network/git step runs unsandboxed.
