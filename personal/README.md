# Personal Listening Tracker & Pairwise Ranker (`personal/`)

Zero-build local web app for tracking your listening progress across `site/data/<year>/data.json`, triaging songs into buckets, and developing a personal ranking via a **Batch MAP Bradley-Terry-Luce (BTL)** model with Gaussian bucket priors and Monte Carlo rank intervals.

## Quick Start

```bash
uv run --directory python python ../personal/server.py --year 2026 --port 8765 --open
```

Then visit `http://localhost:8765/` (note: use `localhost` rather than `127.0.0.1`, as YouTube blocks major-label music video embeds on raw IP origins; the app redirects `127.0.0.1` → `localhost` automatically).

- **Catalog source of truth**: Reads `site/data/2026/data.json` live (click **Sync data.json** in the header anytime new December lists or media overrides are added; upgraded fallback song IDs are healed automatically).
- **Local state**: Stored in `personal/data/2026.sqlite` (gitignored), with 1-click **Backup JSON** snapshots written to `personal/data/backups/`, plus Soundiiz/TuneMyMusic **CSV** and **Markdown** exports.

## Workflow & Keyboard Shortcuts

### 1. Listening Inbox
Work through `Unheard` songs in Consensus (or Conviction, or shuffled) order and drop each track into a bucket (each rating prompts a `Y` / `N` confirmation dialog defaulting to **No**):

| Key | Action |
| :--- | :--- |
| `5` | **SOTY** (inner-circle Song of the Year contender) |
| `4` | **Loved** (strong year-end list contender) |
| `3` | **Liked** (good track / deeper Top-100 pool) |
| `2` | **Meh** (heard it, didn't click) |
| `1` | **Nope** (not for me) |
| `R` | Toggle **Revisit / Grower** flag |
| `C` | Bookmark current YouTube playback second (`0:00` default otherwise) |
| `J` / `K` | Next / Previous song in queue |

### 2. Compare Arena
Runs 15-comparison sprints over your `SOTY + Loved` (or `SOTY + Loved + Liked`) contenders, focusing on your chosen cutoff (`Top 10`, `Top 25`, `Top 50`, `Top 100`, or `Calibrate New`):

| Key | Action |
| :--- | :--- |
| `1` / `←` | Pick Left song |
| `2` / `→` | Pick Right song |
| `T` / `↓` | **Tie** (`0.5 / 0.5` — pulls songs together and narrows uncertainty) |
| `S` | **Skip — Different Vibes** (cooldown without distorting scores) |
| `Z` | **Undo** last comparison |

### 3. My Ranking
Inspect posterior scores, 90% credible rank bands (`#3–#7`), `Top 10 / Top 25` membership probabilities, `≈ Close` dead-heat indicators, inline bucket/notes edits, optional `Pin` rank locks, and CSV / Markdown / JSON exports.
