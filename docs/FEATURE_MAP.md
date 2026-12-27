# UI & UX Feature Map: 2025 Baseline vs. 2026+

> [!NOTE]
> **Historical 2025 -> 2026 Feature Migration Record**: This parity checklist was created during the December 2026 migration from `consensus-best-songs-2025` (`index.html`, `script.js`) and is preserved as an archival snapshot rather than actively maintained. For live technical invariants, UI copy, and open feature requests, see **[`AGENTS.md`](../AGENTS.md)**, **[`SITE_COPY.md`](SITE_COPY.md)**, and **[GitHub Issues](https://github.com/eandx1/consensus-best-songs/issues)**.

---

## 1. 2025 Site Feature Tree (Baseline)

```text
2025 Site (bestsongs2025.com)
├── Header & Nav
│   ├── Brand title ("Consensus Best Songs 2025")
│   ├── "Tune" button -> switches to highlighted "Tuned" badge when customized
│   └── Hamburger menu (☰) [click-outside & Esc to close]
│       ├── Listen on YouTube (opens modal)
│       ├── Download playlist (opens modal)
│       ├── About (opens modal)
│       └── Theme dropdown (Original, Light, Studio 808, Deep-Space CRT, Hyper-Neon)
│
├── Main Song List & Page Controls
│   ├── Song Cards
│   │   ├── Rank number (#N)
│   │   ├── Lazy YouTube preview (<lite-youtube>, video_id -> music_id fallback, custom hover play button, disc fallback)
│   │   ├── Title, Artist, Genres subtitle
│   │   ├── Stats icon (ⓘ) -> opens Ranking Details modal
│   │   ├── Clickable/keyboard-focusable Sources line ("Source#Rank · Unranked (Top N)") -> opens Reviews modal
│   │   └── Dynamic Listen links (YouTube, YTM [both if present], Spotify, Apple, Bandcamp, Other)
│   ├── Progressive "Show More" button (25 -> 100 -> 200 -> 500 -> All; synced to ?n=...)
│   ├── Empty-filter state (lists active filters + "Adjust Filters" CTA) & Load-error state ("Refresh Page")
│   └── Floating "Back to Top" button (#fixed-btt, appears after scrolling > 800px)
│
├── Modals (6 native <dialog> overlays; unified scroll + footer "Back to top" & "Close")
│   ├── 1. Tune Ranking ("Tune Ranking" -> "Tuned Ranking" when customized)
│   │   ├── Decay Mode cards (Consensus vs Conviction + inline SVG <math-formula>)
│   │   ├── K or P slider + live helper ("Rank #10 / #25 / #50 is worth X% of #1")
│   │   ├── 7 Boost/Bonus sliders (Consensus, Provocation, Cluster, Cluster Threshold, Rank 1/2/3)
│   │   ├── Source Weights (0.00–1.50, grouped by cluster fieldset + highlighted label when modified)
│   │   ├── Shadow Ranks (1.0–100.0 for unranked lists, showing "(N songs)")
│   │   ├── Song Filters ("Including X of Y songs", Min Source Count 1–10, Rank Cutoff 0="Any"..100)
│   │   └── Footer: "Back to top" | "Reset" (resets params while keeping current Theme!) | "Close"
│   ├── 2. Reviews Modal
│   │   └── Source cards: Name, category label, #Rank / tooltipped shadow rank, quote blockquote, "Read Full Review" link
│   ├── 3. Ranking Details (Stats) Modal
│   │   ├── Summary table: Normalized Score, Raw Score, Base Score, List Count, 3 Boost % rows
│   │   └── Source Contributions table (+X.XX sorted highest-first)
│   ├── 4. Listen on YouTube Modal
│   │   ├── Dynamic "tuned ranking" subtitle badge
│   │   ├── Chips: Media preference (Music Videos / Audio Only) & Count (Top 10 / 25 / 50)
│   │   └── Ready count + filter note + missing-ID warning list -> opens youtube.com/watch_videos
│   ├── 5. Download Playlist (CSV) Modal
│   │   ├── Dynamic "tuned ranking" subtitle badge & Count chips (Top 25 / 100 / 200 / 500 / All)
│   │   ├── Missing-ISRC warning list + UTF-8 CSV download (title, artist, isrc, spotify, yt, ytm, apple, other)
│   │   └── Post-download footer swap: Soundiiz & TuneMyMusic import buttons + "Download Again"
│   └── 6. About Modal
│       ├── Personal intro + dynamic <kbd> total song count + GitHub & LinkedIn links
│       ├── Methodology summary
│       └── Auto-generated Ranked & Unranked Sources tables (category tooltip, link, song count)
│
└── Under-the-Hood Polish
    ├── Sparse URL query-string sync (history.replaceState; only non-default params written)
    ├── Pre-paint theme init + immediate data.json fetch
    ├── 250ms debounced slider re-ranking
    ├── iOS Safari .using-keyboard focus-ring fix (only shows focus outlines after Tab key)
    └── Hidden ?tskbd Ctrl/Cmd+T theme-cycler shortcut for testing
```

---

## 2. 2026 Site Feature Tree (Modified for v1.0)

Legend: `[KEEP]` carried forward · `[SIMPLIFY]` streamlined · `[UPGRADE]` enhanced · `[SHIPPED]` added in 2026 / v1.1–v1.2 · `[DROP]` removed · `[OPEN #N]` tracked in GitHub Issues

```text
The Stereo Record (/2026/ & /2025/ — Vanilla Modern CSS, Zero Build, Dark & Light Skins)
├── Header & Nav
│   ├── [UPGRADE] Clean editorial title ("The Stereo Record · Best Songs <year>") with clickable year switcher
│   ├── [OPEN #101] View toggle: Expanded Cards <-> Compact Rows (dense crate-digger / live-tune view)
│   ├── [KEEP]    "Tune" button -> switches to highlighted "Tuned" badge when customized
│   ├── [UPGRADE] Menu (☰) [click-outside & Esc to close]
│   │   ├── [SHIPPED] Year selector (`Year`: `2026` / `2025` pills)
│   │   ├── [SHIPPED] Theme selector (`Theme`: `Auto` / `Light` / `Dark` pills persisted in `localStorage`; `Auto` defaults to Dark unless `(prefers-color-scheme: light)` matches)
│   │   ├── [KEEP]    Listen on YouTube
│   │   ├── [KEEP]    Download playlist (CSV + Soundiiz / TuneMyMusic handoff)
│   │   ├── [SHIPPED] Year in data (crawlable `/<year>/year-in-data/` full-page view swap with `View ranking` header button & scroll restoration)
│   │   ├── [KEEP]    About (includes inline "See the <year> year in data." link)
│   │   └── [OPEN #95] Export to Spotify (PKCE OAuth playlist creation, pending developer quota check)
│   ├── [SHIPPED] Collapsible Search & Genre / Publication List Filter Bar (`/` shortcut, `?q=`, `?genre=`, `?list=`)
│   ├── [SHIPPED] Shared Custom-URL Summary Banner (`#tuned-banner`) above `#1` when opening non-default customized links + `Copy link` button in Tune modal footer
│   └── [OPEN #98] Quick Group / Category Source Weight Presets ("Lenses" & category controls) in `Tune Ranking`
│
├── Sticky / Minimized Live-Tuning Bar & Mini-Player
│   ├── [SHIPPED] Minimized Live-Tune Bar (~52px dockable bar, works on desktop & mobile):
│   │             [C ━━●━━] + floating HUD mode pill + [Reset] + [Expand Tune ⤢]
│   └── [SHIPPED] Auto-Docking Continuous Video Player (plays in-card via `position: absolute` over `.video-figure`,
│                 auto-docks when scrolled `<25%` visible while playing into desktop bottom-right PiP or slim `~66px`
│                 mobile top Now-Playing bar, undocks back into card at `>=65%` visible, and auto-expands into Option B
│                 full-viewport landscape theater on rotated mobile; persistent `youtube-nocookie.com` iframe via `postMessage`,
│                 iOS startup autoplay verification, `video_id` -> `music_id` fallback, `⏮ / ⏯ / ⏭ / ⌖ / ✕`, live `song.id` tracking)
│
├── Main Song List & Page Controls
│   ├── [UPGRADE] Song Cards (familiar 2025-style layout)
│   │   ├── [KEEP] Rank number (#N), Title, Artist (+ inline borderless `+Acclaim` pill when boosted by `?artist_boost=1`), Genres subtitle
│   │   ├── [OPEN #96] Live ▲ +N / ▼ -N rank-shift pills comparing custom rank vs. default Consensus
│   │   ├── [UPGRADE] Zero-dependency native `<button class="video-preview">` + `<picture>` thumbnail (`video_id` preferred, `music_id` fallback, disc fallback when neither exists; engages in-card persistent player with continuous auto-advance)
│   │   ├── [UPGRADE] Clickable/keyboard-focusable Sources line -> opens Reviews modal (checks per-citation `Boolean(citation.uses_shadow_rank)` rather than `source.shadow_rank !== undefined` so hybrid sources like The Guardian render `#1..#20` on ranked picks and unranked badges on bundled overflow picks)
│   │   │   └── [SHIPPED] Diminish (`is-muted` gray pill, kept in place and still clickable for Reviews) when a source's weight is set to `0.00`, paired with dimmed `(Muted)` + `0.00` rows in Ranking Details and dimmed `0.00` slider rows in Tune Ranking
│   │   ├── [KEEP] Stats icon (ⓘ) -> opens Ranking Details modal
│   │   └── [UPGRADE] Dynamic Listen links (YouTube, YTM, Spotify, Apple, Bandcamp, SoundCloud, Other — Bandcamp and SoundCloud are both first-tier platforms and can co-exist on the same song)
│   │       └── [SHIPPED] Automated Bandcamp `/track/` (and 1-track `/album/` single) hydration via Wikidata (`P1902 -> P3283`) + cached Serper/Brave search + two-tier Jev verification
│   ├── [KEEP]    Progressive "Show More" button (25 -> 100 -> 200 -> 500 -> All; synced to ?n=...)
│   ├── [KEEP]    Empty-filter state ("Adjust Filters" / "Clear Search & Filters") & Load-error state ("Refresh Page")
│   └── [KEEP]    Floating "Back to Top" button (#fixed-btt after scrolling > 800px; shifts cleanly above mini-bar)
│
├── Modals (<dialog> overlays; keep unified scroll + footer "Back to top" & "Close")
│   ├── 1. Tune Ranking ("Tune Ranking" -> "Tuned Ranking" + "Minimize to Live Bar" button in header)
│   │   ├── [SIMPLIFY] Single continuous Ranking Curve slider (C ∈ [0..100], Zipf–Mandelbrot (4, 6)) with Consensus (25)
│   │   │              & Conviction (75) benchmarks, live SVG curve plot, and 8-bar rank-weight equalizer
│   │   ├── [DROP]     Dropped all 7 boost/podium sliders (Consensus, Provocation, Cluster, Threshold, Rank 1/2/3)
│   │   ├── [SHIPPED]  Artist Options: Artist Acclaim Boost (`?artist_boost=1`) & One Song Per Artist (`?one_per_artist=1`) switches
│   │   ├── [UPGRADE]  Source Weights (0.00–1.50, grouped by data-driven clusters + highlighted modified labels & dimmed `0.00` muted rows)
│   │   ├── [OPEN #98] Quick Group / Category Source Weight Presets ("Lenses" & category controls: Critical Authority, Tastemakers, Specialists, Mainstream)
│   │   ├── [UPGRADE]  Shadow Ranks (1.0–100.0 for EVERY source with `shadow_rank` defined in `config.sources`—including hybrid `type: "ranked"` sources like The Guardian that carry a `shadow_rank` for bundled unnumbered picks, not just `type: "unranked"`)
│   │   ├── [SIMPLIFY] Song Filters:
│   │   │   ├── [KEEP] "Including X of Y songs" live counter & Minimum Source Count (1–10)
│   │   │   └── [DROP] Rank Cutoff removed for v1.0 (optional revisit in v1.1)
│   │   └── [UPGRADE]  Footer: "Copy link" | "Back to top" | "Minimize" | "Reset" | "Close"
│   ├── 2. Reviews Modal
│   │   └── [UPGRADE]  Same clean quote cards, clean typographic shadow-rank pill ("UNRANKED · 13.0"), AND
│   │                  "Read Full Review" now deep-links to the exact song #anchor / sub-page URL when available!
│   ├── 3. Ranking Details (Stats) Modal
│   │   └── [SIMPLIFY] Purely additive breakdown: Normalized Score (0–1), Total Score, List Count, and
│   │                  Source Contributions table (weight × curve(rank) = +X.XX)
│   ├── 4. Listen on YouTube Modal -> [KEEP] (with "tuned" badge, Video/Audio toggle, Top 10/25/50, missing-ID check)
│   ├── 5. Download Playlist Modal -> [UPGRADE] (with "tuned" badge, Top 25..All, ISRC check, CSV columns including first-tier `bandcamp_url` & `soundcloud_url` alongside `spotify_id`, `youtube_id`, `youtube_music_id`, `apple_music_url`, `other_url` + Soundiiz/TuneMyMusic)
│   │   └── [SHIPPED v1.2] Hydrate `Song.id` with verified Apple Music `attributes.isrc` for non-Spotify tracks so CSV exports include ISRCs
│   └── 6. About Modal             -> [UPGRADE] (refreshed non-AI voice, single-curve explanation, dynamic source tables)
│
└── Under-the-Hood Polish
    ├── [KEEP]    Sparse URL query-string sync (only non-default params) + per-year fetch ("/data/2026/data.json")
    ├── [KEEP]    Skin-ready CSS `@layer` + `[data-skin="dark"]` custom properties, XSS/CSV escaping, iOS .using-keyboard focus fix
    └── [UPGRADE] Fast (<5ms) live re-ranking so the Minimized Live-Tune Bar updates smoothly as you drag
```

---

## 3. Implementation Reminders & 2026 Editorial Edge Cases

- **Hybrid Ranked + Shadow-Rank Sources (*The Guardian* 2026)**:
  - In 2026, *The Guardian* ranked 20 artist slots (`#1..#20`) and bundled 7 additional Top-20 tracks by repeat artists into the lead track's slot (`Lead Song / Runner-Up 1 / Runner-Up 2`).
  - The 20 first-listed tracks keep `rank: 1..20`; the 7 bundled tracks use `uses_shadow_rank: true` backed by `"shadow_rank": 15.5` (midpoint of slots `11..20`) on `config.sources["Guardian"]` (`type: "ranked"`).
  - **UI & URL Sync Check**: Generate Shadow Rank sliders in the Tune modal and sync URL query params whenever `typeof srcCfg.shadow_rank === "number"` (do **not** gate on `srcCfg.type === "unranked"` as 2025's `script.js` did), and check `Boolean(citation.uses_shadow_rank)` per citation when formatting rank badges.
  - **Documentation Check**: Explain this hybrid multi-song handling clearly in both [`README.md`](../README.md) and the in-app **About** modal methodology section when finalizing the 2026 release write-up.
