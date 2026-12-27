# AGENTS.md

## Project Overview

**The Stereo Record** (*Consensus Best Songs*) aggregates annual *"Best Songs of the Year"* critic lists across years (**2026** and **2025**, architected for future editions), normalizes tracks across streaming platforms and Bandcamp, extracts deterministically verified review quotes, and serves a zero-build static web app where every ranking customization persists in the URL.

Companion references:
- [`README.md`](README.md) — 5-stage pipeline overview and local commands.
- [`docs/SITE_COPY.md`](docs/SITE_COPY.md) — Canonical inventory of live user-facing UI strings (update whenever UI copy changes).
- [GitHub Issues](https://github.com/eandx1/consensus-best-songs/issues) — Canonical backlog for open enhancements and feature requests (`docs/PLAN.md` and `docs/FEATURE_MAP.md` are archived 2026 migration records, not living specs).

> **Scope Note**: Ignore `personal/` during normal pipeline, ranking, or `site/` tasks unless the user explicitly asks to work on the personal listening/ranking tool. Never directly mutate `personal/data/*.sqlite` (`PersonalStore.heal_fallback_ids()` heals upgraded fallback song IDs automatically).

---

## Technical Design & Frontend Invariants

- **Hosting & Routing**: Static site deployed on Vercel (`site/` as web root) with path-based year routing (`/2026/`, `/2025/`, `/` -> latest year, and crawlable `/<year>/year-in-data/` subpages).
- **Frontend Stack**:
  - Plain semantic HTML5 (`<article>`, `<dialog>`, `<nav>`, `<fieldset>`), vanilla ES6+ JavaScript modules (`<script type="module" src="/app.js">` + `site/js/*.js` with `<link rel="modulepreload">` hints in `site/index.html`, enforced by `test_site_shells.py`; keep `site/js/utils.js` and `site/js/ranking.js` DOM-free), **zero frameworks**, and **zero build steps**.
  - **Vanilla Modern CSS**: `@layer reset, base, layout, components, skins;` across parallel `<link rel="stylesheet">` files (`main.css`, `cards-and-filters.css`, `modals.css`, `player-and-year-data.css`, plus `skins/dark.css` and `skins/light.css`; never CSS `@import`), CSS Grid/Flexbox, self-hosted WOFF2 fonts (`site/fonts/`), and CSS custom properties (`[data-skin="dark"]` Midnight Blue Note and `[data-skin="light"]` Daylight Ivory; `Auto` / `Light` / `Dark` persisted in `localStorage` and defaulting to Dark unless `(prefers-color-scheme: light)` matches).
  - **Video Previews & Playback**: Native `<button class="video-preview">` + `<picture>` (`hqdefault.webp` with `hqdefault.jpg` fallback; `video_id` preferred, `music_id` fallback) backed by a single persistent `youtube-nocookie.com` `#mini-player` container (`data-mode="card" | "docked" | "landscape"`).
- **Per-Year Data Isolation & Year Agnosticism**:
  - Each year ships an isolated `site/data/<year>/data.json` indexed by `site/data/years.json` (plus optional `<1 KB` `site/data/<year>/cross_year.json` looking back to `year - 1`). Never merge multiple years into one payload.
  - Treat `data.json` as immutable on the client; compute rankings and filters as a derived view in `<5ms` on slider `input` events.
  - Never hardcode a specific year (`2026`) or source count (`35`) in `site/app.js`, `site/js/`, or `python/src/consensus_songs/`; derive them from `years.json` and `data.json`.
- **Sparse URL State & `#<artist-song>` Permalinks**:
  - Sync non-default state (`curve`, `artist_boost`, `one_per_artist`, `w_*`, `sr_*`, `min_sources`, `q`, `genre`, `list`, `n`) to `window.location.search` via `URLSearchParams` + `history.replaceState`, writing **only** parameters that differ from `data.json` defaults. Keep theme selection strictly in `localStorage`.
  - `#<artist-song>` hash fragments (`Copy song link` in `#modal-stats`) carry custom tuning params while omitting transient view filters (`q`, `genre`, `list`, `n`), reveal the target song on load, and auto-clear via `history.replaceState` once the user scrolls away. Keep song card `<h3>` titles plain text (no `<a>` links) so scrolling taps never mutate the URL.
- **Two-View App & Song-Exclusion Matrix**:
  - The app has **two peer views** (`#ranking-view` and `#year-data-view`) sharing persistent overlays (`#mini-player`, `#live-tune-bar`, `<dialog>` modals, and `popstate` history). Any change to persistent chrome, history navigation, or `article.song-card` DOM queries must handle view switches cleanly, and fixed top/bottom bars must be verified at **both** `scrollY = 0` and mid-page scroll.
  - Any "jump to / reveal song" action must account for **all** song exclusion paths (`q`, `genre`, `list`, `min_sources`, `one_per_artist`, and `weight == 0` muted sources).
- **Mobile Ergonomics, Accessibility, & Motion Hygiene**:
  - Interactive buttons/controls in headers, menus, modals, and persistent overlays must provide at least a **`44×44px`** hit target on mobile / `@media (pointer: coarse)` viewports.
  - Place live value/description readouts **above** horizontal `<input type="range">` tracks so a user's thumb never occludes the readout while dragging on touch screens.
  - Restore keyboard focus to the logical trigger when `<dialog>` modals or popovers close; pressing `Escape` inside an open `<dialog>` must dismiss active child tooltips/popovers first before closing the modal.
  - Keep CSS custom properties 1:1 across `site/styles/skins/dark.css` and `light.css`, respect `prefers-reduced-motion`, and never leave an idle `requestAnimationFrame` loop running when a canvas/view is static.
- **Copy & Tone**:
  - Keep UI labels, tooltips, modals, and docs concise and direct. Avoid LLM filler phrasing and decorative emoji prefixes; use inline SVG symbols and clean typographic badges.

---

## Repository Layout

```text
consensus-best-songs/
├── .github/workflows/            # CI: test.yml (unit + Playwright E2E/axe + Docker visual), lint-json.yml
├── docs/                         # SITE_COPY.md (live UI copy) + archived 2026 design & experiment studies
├── site/                         # Static web root deployed by Vercel (zero build step)
│   ├── index.html                # Master HTML app shell, modulepreloads, & <dialog> modals
│   ├── init-head.js              # Pre-paint theme/color-scheme bootstrap & Vercel Analytics loader
│   ├── 2025/ & 2026/             # Generated per-year shells (Top-25 JSON-LD + /year-in-data/ subpages)
│   ├── app.js                    # ES module entry point (data fetch, card/filter render, event wiring)
│   ├── js/                       # Modular ES6 subsystems (utils, ranking, state, url-state, player, modals, year-in-data)
│   ├── styles/                   # Modular @layer CSS (main, cards-and-filters, modals, player-and-year-data) + skins/
│   ├── fonts/                    # Self-hosted WOFF2 fonts
│   └── data/                     # years.json + <year>/data.json (+ optional <year>/cross_year.json)
├── python/
│   ├── pyproject.toml            # Python 3.13+, uv-managed `consensus-songs` package (`check-links` CLI)
│   ├── scripts/test-docker.sh    # Runs full test suite + Linux visual snapshots in Playwright Docker
│   ├── src/consensus_songs/
│   │   ├── schema.py             # Executable source of truth for DataJson, CrossYearJson, ParsedEntry
│   │   ├── ranking.py            # Reference ranking engine (strict 1:1 parity with site/js/ranking.js) & formatter
│   │   ├── site_shells.py        # Syncs site/<year>/index.html, /year-in-data/index.html, & site/sitemap.xml
│   │   ├── html_utils.py         # Markup-agnostic text normalizers & media URL/ID extractors
│   │   ├── matching/             # Spotify, Apple Music (+ISRC promotion), YouTube/YTM, Bandcamp, playlists, Jev
│   │   ├── quotes.py             # Claude Haiku 5.5 quote extractor + deterministic '...' substring verifier
│   │   ├── link_checker.py       # Standalone live media link & embeddability auditor (`uv run check-links`)
│   │   └── analysis/             # Overlap clustering, split-half sensitivity, & Year-in-Data SVG/3D generators
│   └── tests/                    # unit/ (fast offline pytest) & e2e/ (Playwright, parity, axe, visual PNGs)
├── personal/                     # Local-only personal listening tracker & BTL pairwise ranker
└── years/
    └── 2025/ & 2026/             # Year-isolated sources.py, BS4 parsers/, overrides/, notebooks/, & analysis/
```

---

## Ranking Engine & Pipeline Invariants

1. **Purely Additive Single-Curve Model**:
   - Song base score: $\text{Score}(i) = \sum_{s \in \text{lists}(i)} w_s \cdot W(r_{i,s};\, C)$ with **zero global boost multipliers** and **uncapped list lengths**.
   - Zipf–Mandelbrot `(4, 6)` decay for $C \in [0, 100]$: $W(r;\, C) = \left(\frac{1 + K}{r + K}\right)^P$ with $K = 64(1 - C/100)^4$ and $P = 1 + 2(C/100)^6$ ($W(1;\, C) = 1.0$; `C = 25` Consensus default, `C = 75` Conviction).
   - Unranked lists use midpoint **Shadow Rank** $(1 + N) / 2$. Hybrid ranked lists with bundled unnumbered picks (e.g. *The Guardian*) also define `shadow_rank` applied only where `citation.uses_shadow_rank == true`; generate Shadow Rank sliders + URL sync whenever `typeof srcCfg.shadow_rank === "number"`, and check `Boolean(citation.uses_shadow_rank)` per citation.
   - Setting a source's `weight` to `0` zeroes its score contribution (dimming its card pill/details row when other active sources remain, and excluding songs whose active contributions are all `0`).
   - Optional **Artist Acclaim Boost** (`?artist_boost=1`, folding $0.25 \sum_{m \ge 2} 0.70^{m-2} S_{(m)}$ into each artist's top-scoring song before `min_sources` filtering) and **One Song Per Artist** (`?one_per_artist=1`).
2. **Strict 1:1 Python `<->` JavaScript Parity**:
   - Any change to scoring, artist grouping, filtering (`min_sources`, `q`, `genre`, `list`), normalization, or tie-breaking in `site/js/ranking.js` (and `site/js/utils.js`) **must** be mirrored identically in `python/src/consensus_songs/ranking.py` and covered by parity tests.
   - Keep **Year-in-Data rendering** (`renderYearInDataModal()` in `site/js/year-in-data.js` `<->` `render_year_in_data_body_html()` in `python/src/consensus_songs/site_shells.py`) and **ISRC validation** (`ISRC_RE`) 1:1 across JS and Python.
3. **Schemas, Source Registry, & Stage 3 -> Stage 5 ID Alignment**:
   - Consult [`python/src/consensus_songs/schema.py`](python/src/consensus_songs/schema.py) for exact `DataJson`, `CrossYearJson`, `YearManifestEntry`, and `ParsedEntry` contracts.
   - `years/<year>/sources.py` (`SOURCES` & `CLUSTER_METADATA`) is each year's canonical publication/weight/cluster registry.
   - Stage 3 (`hydrate_stage3_media()` in `matching/media.py`) promotes verified non-colliding Apple Music ISRCs (`accepted` / `override`) onto off-Spotify tracks while preserving `stage2_canonical_id` for `media_overrides.csv` / cache compatibility; Stage-3 override and playlist-audit consumers must accept **both** `stage2_canonical_id` and promoted ISRCs. Stage 5 remaps `04_quotes` via `align_quotes_to_promoted_ids()` right before calling `build_year_data_json()`, keeping `ranking.py` a pure formatter.
   - Read pipeline and override CSVs with `encoding="utf-8-sig"` and `keep_default_na=False` (or `pd.isna()`-safe cleaners before `bool()` / `int()` / `str()` coercion, since `bool(float("nan"))` is `True`).
   - Every LLM-extracted quote must pass deterministic normalized-substring verification (`quotes.verify_quote`); never bypass verification.
4. **Static HTML Shell & Routing Sync**:
   - Whenever `site/index.html`, `site/js/year-in-data.js` (`renderYearInDataModal()`), `python/src/consensus_songs/site_shells.py`, `site/data/years.json`, `site/data/<year>/data.json`, or `site/data/<year>/cross_year.json` changes, run `uv run --project python python -m consensus_songs.site_shells` so `site/<year>/index.html` (Top-25 JSON-LD), `site/<year>/year-in-data/index.html`, and `site/sitemap.xml` stay in sync (and update `vercel.json` redirects/rewrites when `site/data/years.json` adds a new year).

---

## Security & Secrets Hygiene

- **Strict CSP (No `'unsafe-inline'` Scripts)**: `vercel.json` enforces `script-src 'self'` plus the pinned SHA-256 hash of `site/analysis/2026/taste-space-3d.html`'s offline inline `<script>` (verified by `test_year_in_data.py`). Never add inline `<script>` tags or inline event handlers to `site/index.html` (put pre-paint `<head>` logic in `site/init-head.js`), and update the `vercel.json` SHA-256 hash if `plots.py`'s 3D HTML inline script changes.
- **XSS Prevention**: Sanitize all data-driven strings with `escapeHtml()` before inserting into `innerHTML` or attributes, and validate external URLs (`https://` / `http://`) before rendering `href`s.
- **External Links**: Include `rel="noopener noreferrer"` on all `target="_blank"` links.
- **CSV Safety**: Escape all fields via `escapeCSVField()` when generating playlist CSV exports.
- **Git & Secrets**: Never commit raw publication scrapes (`years/*/scrapes/*.html`), API keys (`.env*`), `ytmusicapi` auth files (`browser.json`, `oauth.json`), or caches (`years/*/caches/`).

---

## Testing & Verification

All Python code and browser tests live under `python/` (Python 3.13+, `uv`):

```bash
cd python
uv sync --locked                                     # Install locked dependencies & editable package
uv run ruff check src tests                          # Fast Python static lint & import check
uv run pytest tests/unit                             # Fast offline unit tests (schema, ranking, matching, parsers, shells, link_checker)
uv run python -m consensus_songs.schema ../site      # Validate years.json & all site/data/*/data.json payloads
uv run python -m consensus_songs.site_shells --check # Verify generated per-year HTML shells & sitemap are in sync
uv run pytest tests/e2e                              # Playwright E2E, Python<->JS score parity, & axe WCAG AA tests
uv run check-links --year 2026 --top 25              # Live media link & YouTube embeddability audit
./scripts/test-docker.sh                             # Full suite + Linux visual regression snapshots in Docker
```

- **Visual Regression Baselines**: `Visual Regression (Docker)` runs automatically on PRs in `.github/workflows/test.yml` (and supports manual `workflow_dispatch` with `update_snapshots=true` to regenerate Linux PNG baselines when Docker is not running locally on macOS).

---

## Agent Sandbox Execution

- **Direct Sandbox Bypass (`BypassSandbox: true`)**: Skip the initial sandboxed attempt and run directly with `BypassSandbox: true` for single commands that:
  - Run Playwright E2E tests (`pytest tests/e2e`) or Playwright scripts connecting to a local `127.0.0.1` / `localhost` HTTP server.
  - Make live network requests to `spotify.com`, `apple.com` (`api.music.apple.com`), `youtube.com` (`music.youtube.com`), `bandcamp.com`, `soundcloud.com`, `wikidata.org` (`query.wikidata.org`), `serper.dev` (`google.serper.dev`), `typesafe.ai`, or `anthropic.com`.
  - Run `git` write or remote operations (`add`, `commit`, `rm`, `checkout`, `branch`, `pull`, `push`) or `gh-gemini` CLI calls.
  - Copy user-reviewed CSV files from `~/Downloads/`.
- **Keep Offline Work Sandboxed**: Run offline Python scripts, cache inspections, file processing, `ruff`, `site_shells`, and `pytest` unit tests inside the standard sandbox (`BypassSandbox: false`), splitting mixed chains so only the network/git step runs unsandboxed.
