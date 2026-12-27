# The Stereo Record — 2025 Edition (Backfilled)

> [!NOTE]
> **Historical 2025 Repository (Obsolete)**: The 2025 edition was originally built in a standalone, year-locked repository—**[`eandx1/consensus-best-songs-2025`](https://github.com/eandx1/consensus-best-songs-2025)** (`bestsongs2025.com`)—which is now **obsolete and archived**. In December 2026, all 29 critic lists from 2025 were re-parsed and re-hydrated into this modular multi-year pipeline (`consensus-best-songs`), and `bestsongs2025.com` permanently redirects (`308`) to **[thestereorecord.com/2025/](https://www.thestereorecord.com/2025/)**.

Live interactive rankings: **[thestereorecord.com/2025/](https://www.thestereorecord.com/2025/)** · In-app Year in Data view: **[thestereorecord.com/2025/year-in-data/](https://www.thestereorecord.com/2025/year-in-data/)**

This directory holds the per-publication BeautifulSoup parsers, manual verification overrides, stage checkpoints, notebooks, and overlap analyses for the **2025** edition of **The Stereo Record**.

---

## 2025 at a Glance

| Metric | **2025** |
| :--- | ---: |
| **Publications aggregated** | **29** (`22` ranked, `7` unranked) |
| **Total song citations** | **1,438** |
| **Unique canonical songs** | **882** |
| **Single-list exclusive songs (`list_count = 1`)** | **662** (`75.1%`) |
| **Multi-list songs (`list_count >= 2`)** | **220** (`24.9%`) |
| **Unique primary artists** | **628** |
| **Distinct genres** | **253** (`100%` song coverage) |
| **Verified critic review quotes** | **1,352** |
| **ISRC coverage (Spotify + promoted Apple Music)** | **99.09%** |
| **Playable YouTube / Apple / Spotify / Bandcamp** | `99.2%` / `99.1%` / `98.2%` / `32.0%` |

### Top 10 Consensus Songs of 2025 (`C = 25` Default)

| Rank | Conviction (`C = 75`) | Artist | Song | Lists | Peak Placement | Score |
| ---: | ---: | :--- | :--- | ---: | :--- | ---: |
| **#1** | #6 | **Chappell Roan** | **The Subway** | 16 | `#2` (*EW, USA Today*) | `1.0000` |
| **#2** | #4 | **PinkPantheress** | **Illegal** | 14 | `#1` (*NME*) | `0.9812` |
| **#3** | #2 | **Lady Gaga** | **Abracadabra** | 13 | `#1` (*EW, Rolling Stone*) | `0.9031` |
| **#4** | #17 | **Olivia Dean** | **Man I Need** | 12 | `#2` (*NYT (Zoladz)*) | `0.7147` |
| **#5** | #23 | **Kehlani** | **Folded** | 10 | `#4` (*Complex*) | `0.6732` |
| **#6** | #3 | **HUNTR/X, EJAE, AUDREY NUNA, REI AMI, & KPop Demon Hunters Cast** | **Golden** | 9 | `#1` (*Billboard Staff, NYT (Zoladz)*) | `0.6165` |
| **#7** | #5 | **Bad Bunny** | **BAILE INoLVIDABLE** | 8 | `#1` (*LA Times*) | `0.6147` |
| **#8** | #7 | **Oklou** | **blade bird** | 9 | `#1` (*FADER*) | `0.6032` |
| **#9** | #1 | **ROSALÍA, Björk, & Yves Tumor** | **Berghain** | 9 | `#1` (*Crack, Guardian, Quietus*) | `0.5802` |
| **#10** | #31 | **Sabrina Carpenter** | **Manchild** | 10 | `#4` (*Billboard Staff*) | `0.5773` |

---

## Directory Contents

```text
years/2025/
├── sources.py                    # Canonical 29-source registry, scrape filenames, weights, clusters, & shadow ranks
├── parsers/                      # 28 year-isolated BeautifulSoup parsers (NYT splits Caramanica & Zoladz; NPR splits Top 25 & Top 125)
├── overrides/
│   ├── manual_overrides.csv      # Stage 2 citation-level canonical identity overrides
│   ├── media_overrides.csv       # Stage 3 song-level Spotify/Apple/YouTube/Bandcamp/genre overrides
│   ├── quote_overrides.csv       # Stage 4 citation-level verified pull-quote overrides
│   ├── review_queue.csv          # Stage 2 ensemble audit queue (cleared)
│   └── media_review_queue.csv    # Stage 3 media verification queue (cleared)
├── checkpoints/                  # Resumable CSV & Parquet outputs (01_parsed -> 02_canonical -> 03_media -> 04_quotes)
├── notebooks/                    # Thin stage runners (01..05) importing shared `consensus_songs` modules
├── analysis/                     # Stage 5 overlap clustermap, 2D/3D publication taste maps, split-half curve SVGs, & CSV scorecards
├── scrapes/                      # Gitignored saved publication HTML files
└── caches/                       # Gitignored API, LLM quote, and `check-links` JSON caches
```

### How This Backfill Differs from the Original `consensus-best-songs-2025` Build

1. **Modular per-site parsers & `#anchor` deep links**: Replaced the original repo's single 340-cell `best_songs_merge.ipynb` notebook with 28 unit-tested parser modules in [`parsers/`](parsers/) that also preserve per-song DOM `#anchor` / subpage review URLs and embedded platform seeds.
2. **Purely additive Zipf–Mandelbrot `(4, 6)` scoring**: Scored under the exact same single-curve engine as 2026 ($C \in [0, 100]$, Consensus `C = 25`, Conviction `C = 75`, zero global boost multipliers; see [`docs/RANKING_REVIEW_2025.md`](../../docs/RANKING_REVIEW_2025.md)), preserving `25/25` Consensus Top-25 order while unlocking Artist Acclaim Boost (`?artist_boost=1`) and One Song Per Artist (`?one_per_artist=1`).
3. **Upgraded media, Bandcamp, genre, & ISRC coverage**: Re-hydrated through the 2026 Stage 3 pipeline—adding automated **Bandcamp** discovery (`282 / 882` songs, `32.0%`), `100%` normalized genre coverage (`882 / 882` songs), collision-safe **Apple Music ISRC promotion** for off-Spotify releases (`99.09%` total ISRC coverage), and a live [`check-links`](../../python/src/consensus_songs/link_checker.py) pass fixing post-2025 link rot.
4. **2025 editorial list nuances encoded in [`sources.py`](sources.py)**:
   - **NPR two-tier unranked lists (`NPR Top 25` & `NPR Top 125`)**: NPR published an unranked 25-song shortlist alongside a full unranked 125-song list; [`parsers/npr.py`](parsers/npr.py) deterministically subtracts the 25 shortlist songs so `NPR Top 25` scores at midpoint shadow rank `13.0` (`(1 + 25) / 2`) and the remaining 100 tracks in `NPR Top 125` score at midpoint shadow rank `75.5` (`(26 + 125) / 2`).
   - ***The Guardian* hybrid slot `#11`**: *The Guardian* ranked 20 slots (`#1..#20`) and bundled two additional *CMAT* tracks under `#11` (`22` songs total); those two unnumbered picks use `uses_shadow_rank: true` (`15.5`).
   - ***The FADER* `#6.7` bonus slot**: *The FADER* inserted an editorial `#6.7` slot for Skrilla — *"Doot Doot (6 7)"* alongside `#1..#50` (`51` tracks total).

---

## 2025 Sources (`29` Lists)

### Ranked Sources (22)

| Publication | Key | Songs | Default Weight | Category | 1-List Exclusive Songs | All-Songs Point Share | Top-50 Point Share |
| :--- | :--- | ---: | ---: | :--- | ---: | ---: | ---: |
| [Billboard (Staff Picks)](https://www.billboard.com/lists/best-songs-2025) | `Billboard Staff` | 100 | 0.70 | Mainstream | 34 (34%) | 5.2% | 6.6% |
| [Buzzfeed](https://www.buzzfeed.com/andrewfirriolo/favorite-songs-of-2025) | `Buzzfeed` | 25 | 0.50 | Mainstream | 18 (72%) | 1.7% | 0.6% |
| [Complex](https://www.complex.com/music/a/dimassanfiorenzo/best-songs-2025) | `Complex` | 50 | 0.90 | Tastemakers | 19 (38%) | 4.6% | 5.1% |
| [Consequence](https://consequence.net/list/200-best-songs-of-2025-annual-report/) | `Consequence` | 200 | 0.80 | Tastemakers | 136 (68%) | 7.9% | 3.8% |
| [Crack Magazine](http://crackmagazine.net/article/list-article/best-tracks-2025/) | `Crack` | 25 | 0.70 | Specialists | 13 (52%) | 2.3% | 1.6% |
| [Dazed](https://www.dazeddigital.com/music/article/69273/1/20-best-tracks-of-2025-ranked-ethel-cain-smerz-esdeekid-fakemink) | `Dazed` | 20 | 0.60 | Tastemakers | 8 (40%) | 1.7% | 1.8% |
| [Entertainment Weekly](https://ew.com/the-10-best-songs-of-2025-11864116) | `EW` | 10 | 0.50 | Mainstream | 0 (0%) | 0.8% | 2.3% |
| [Gorilla vs. Bear](https://www.gorillavsbear.net/gorilla-vs-bears-songs-of-2025/) | `GvsB` | 33 | 0.90 | Tastemakers | 25 (76%) | 3.6% | 1.5% |
| [LA Times](https://www.latimes.com/entertainment-arts/music/story/2025-12-04/25-best-songs-of-2025) | `LA Times` | 25 | 1.00 | Critical Authority | 4 (16%) | 3.3% | 4.2% |
| [New York Times (Jon Caramanica)](https://www.nytimes.com/2025/12/07/arts/music/best-songs-2025.html) | `NYT (Caramanica)` | 20 | 1.00 | Critical Authority | 9 (45%) | 2.8% | 3.1% |
| [New York Times (Lindsay Zoladz)](https://www.nytimes.com/2025/12/07/arts/music/best-songs-2025.html) | `NYT (Zoladz)` | 20 | 1.00 | Critical Authority | 2 (10%) | 2.8% | 5.6% |
| [NME](https://www.nme.com/lists/end-of-year/best-songs-2025-3912937) | `NME` | 50 | 0.80 | Tastemakers | 10 (20%) | 4.1% | 5.6% |
| [Paste](https://www.pastemagazine.com/music/best-songs/the-100-best-songs-of-2025) | `Paste` | 100 | 0.70 | Tastemakers | 50 (50%) | 5.2% | 3.2% |
| [Pitchfork](https://pitchfork.com/features/lists-and-guides/best-songs-2025/) | `Pitchfork` | 100 | 1.00 | Tastemakers | 38 (38%) | 7.4% | 10.2% |
| [Rolling Stone](https://www.rollingstone.com/music/music-lists/best-songs-of-2025-1235468614) | `Rolling Stone` | 100 | 1.00 | Critical Authority | 44 (44%) | 7.4% | 7.2% |
| [Slant](http://slantmagazine.com/music/the-50-best-songs-of-2025/) | `Slant` | 50 | 0.90 | Tastemakers | 20 (40%) | 4.6% | 4.6% |
| [Stereogum](https://stereogum.com/2480811/the-50-best-songs-of-2025/lists/year-in-review/2025-in-review) | `Stereogum` | 50 | 0.70 | Tastemakers | 15 (30%) | 3.6% | 4.6% |
| [The FADER](https://www.thefader.com/2025/12/09/best-songs-2025) | `FADER` | 51 | 0.90 | Tastemakers | 25 (49%) | 4.8% | 4.8% |
| [The Guardian](https://www.theguardian.com/music/ng-interactive/2025/dec/03/the-20-best-songs-of-2025) | `Guardian` | 22 *(20 ranked + 2 bundled @ `15.5`)* | 0.90 | Critical Authority | 1 (5%) | 2.8% | 6.4% |
| [The Quietus](https://thequietus.com/tq-charts/tracks-of-the-year/the-quietus-tracks-of-the-year-2025/) | `Quietus` | 50 | 0.70 | Specialists | 28 (56%) | 3.6% | 2.0% |
| [USA Today](https://www.usatoday.com/story/entertainment/music/2025/12/17/best-songs-2025-ranking/87703729007/) | `USA Today` | 10 | 0.50 | Mainstream | 4 (40%) | 0.8% | 0.8% |
| [Vulture](https://www.vulture.com/article/best-songs-2025.html) | `Vulture` | 10 | 1.00 | Critical Authority | 5 (50%) | 1.7% | 1.1% |

### Unranked Sources (7)

| Publication | Key | Songs | Default Weight | Midpoint Shadow Rank | Category | 1-List Exclusive Songs | All-Songs Point Share | Top-50 Point Share |
| :--- | :--- | ---: | ---: | ---: | :--- | ---: | ---: | ---: |
| [Associated Press](https://apnews.com/article/best-songs-2025-6a4712aa815b7554790ff28fbdff220b) | `AP` | 10 | 0.60 | 5.5 | Mainstream | 1 (10%) | 1.0% | 1.5% |
| [ELLE](https://www.elle.com/culture/music/a65322446/best-songs-of-2025/) | `ELLE` | 48 | 0.50 | 24.5 | Mainstream | 14 (29%) | 2.3% | 2.0% |
| [NPR Top 25](https://www.npr.org/nx-s1-5616663) | `NPR Top 25` | 25 | 1.00 | 13.0 | Critical Authority | 10 (40%) | 3.2% | 4.2% |
| [NPR Top 125](https://www.npr.org/nx-s1-5619849) | `NPR Top 125` | 100 *(ranks 26–125)* | 1.00 | 75.5 | Critical Authority | 59 (59%) | 4.4% | 1.2% |
| [Rough Trade](https://blog.roughtrade.com/gb/the-best-songs-of-2025/) | `Rough Trade` | 63 | 0.60 | 32.0 | Specialists | 37 (59%) | 3.0% | 1.5% |
| [The Independent](https://www.the-independent.com/arts-entertainment/music/features/the-best-songs-of-2025-b2884545.html) | `Independent` | 10 | 0.60 | 5.5 | Mainstream | 5 (50%) | 1.0% | 1.5% |
| [Variety](https://variety.com/lists/best-songs-of-2025) | `Variety` | 61 | 0.50 | 31.0 | Mainstream | 28 (46%) | 2.5% | 1.5% |
