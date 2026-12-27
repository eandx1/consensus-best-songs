# Site Copy Reference (`thestereorecord.com`)

Canonical inventory of live user-facing copy across `site/index.html`, `site/app.js`, `site/js/*.js`, and `python/src/consensus_songs/site_shells.py`. Dynamic runtime placeholders appear in `{curly_braces}` (such as `{year}`, `{total_songs}`, or `{count}`).

---

## 1. Page Metadata & Social Previews
*Shown in browser tabs, Google search snippets, and link previews when sharing the site*

### Browser Tab & Share Title
- **Page / Open Graph / Twitter Title:**
  > The Stereo Record · Best Songs {year}

### Search & Social Descriptions
- **Search Meta Description (`<meta name="description">`):**
  > The Stereo Record aggregates annual Best Songs of the Year critic lists into a customizable, URL-shareable consensus ranking.

- **Social Share Description (`og:description` & `twitter:description`):**
  > Explore the top songs of {year} aggregated across music publications and tune the ranking curve and source weights yourself.

---

## 2. Main Page (Header, Cards, Mini-Player & Page States)
*Sources: `site/index.html`, `site/app.js`, `site/js/url-state.js`, `site/js/modals.js`, `site/js/player.js`*

### Header & Hamburger Menu
- **Brand Title:**
  > The Stereo Record

- **Brand Subtitle:**
  > Best Songs {year}

- **Year Pill Tooltip:**
  > Switch year

- **Search & Filter Toggle Button (tooltip / `aria-label`):**
  > Search and filter songs

- **Tune Button Label & Tooltip (default / when customized):**
  > Tune / Tune ranking
  > Tuned / Tuned ranking

- **Hamburger Menu Section Headings & Links:**
  - Section 1 (`Year`): `Year`
  - Section 2 (`Theme`): `Theme` (`Auto` / `Light` / `Dark`)
    - `Auto` tooltip:
      > Match system setting (currently {Light|Dark} mode)
    - `Light` tooltip:
      > Use Light mode
    - `Dark` tooltip:
      > Use Dark mode
  - Menu links:
    > Listen on YouTube
    > Download playlist
    > Year in data
    > About

### Search & Filter Control Bar (revealed when clicking header Search icon or pressing `/`)
- **Search Input Placeholder (desktop & tablet / compact `<480px` mobile):**
  > Search songs or artists…
  > Search…

- **Clear Search Button (`×`) Tooltip:**
  > Clear search

- **Filter Dropdown Buttons & Popovers:**
  - Genre dropdown button:
    > Genre
    - Search input placeholder:
      > Find genre…
    - Clear selection button (shown when 1+ genres selected):
      > Clear
    - Empty search message:
      > No matching genres
  - Publication list dropdown button:
    > List
    - Search input placeholder:
      > Find publication…
    - Clear selection button (shown when 1+ lists selected):
      > Clear
    - Active group heading (shown at top when 1+ lists selected):
      > Selected
    - Empty search message:
      > No matching publications

- **Active Filter Summary & Chips Row (shown when a search query, genre, or list filter is active):**
  - Result counter:
    > Showing **{filtered_count}** of {eligible_count} songs
  - Removable chips:
    > Search: “{query}”
    > Genre: {genre_name}
    > List: {publication_short_name}
  - Clear all action:
    > Clear all

### Custom-Ranking Summary Banner (`#tuned-banner`, shown above `#1` whenever ranking settings differ from defaults)
- **Prefix Label:**
  > **Tuned ranking:**
- **Summary Items (`·`-separated active customizations):**
  - Curve: `{mode_label} ({curve_value})` *(e.g. `Conviction (75)`)*
  - Artist acclaim boost: `Acclaim Boost`
  - One song per artist: `One song per artist`
  - Minimum source count: `{min_sources}+ lists required`
  - Muted lists (`0.00` weight): `{pub} muted` · `{pub1} & {pub2} muted` · `{count} lists muted`
  - Adjusted weights: `{count} {weight|weights} adjusted`
  - Shadow ranks: `{count} {shadow rank|shadow ranks} adjusted`
- **Banner Action Buttons:**
  > Copy link *(switches briefly to `Copied!`)*
  > Tune
  > Reset

### Song Cards & Pagination
- **Artist Acclaim Boost Card Indicator & Tooltip (inline next to artist name when `Artist Acclaim Boost` is active on a multi-song artist's lead track):**
  - Pill label:
    > +Acclaim
  - Hover / tap tooltip:
    > Boosted +{boost_score} from {count} other cited {song|songs}

- **Ranking Details (`i`) Button Tooltip:**
  > Ranking details

- **Source Citation Pill Tooltip (active / when muted to `0.00` weight):**
  > Read {publication_full_name} review
  > Read {publication_full_name} review (muted · 0 weight)

- **Missing YouTube Preview Placeholder:**
  > Preview unavailable

- **Pagination Buttons (at bottom of song list):**
  > Show More ({next_batch_count})
  > Show All ({remaining_count})

### Continuous Mini-Player
- **Transient Status Messages (shown briefly inside player when skipping/switching):**
  - When a song has no YouTube video or audio ID:
    > Skipped track without YouTube preview
  - When a song's primary music video fails to embed and falls back to its YouTube Music audio track:
    > Switched to audio track
  - When all YouTube IDs for a song fail to embed:
    > Skipped unavailable preview
  - When mobile browser policy blocks cross-origin playback until the user taps the YouTube video once:
    > Tap video to start

- **Filtered-Out Now-Playing Indicator & Tooltips (when the playing song is excluded by active search, filter, or Tune settings):**
  - Rank badge: `#—` (tooltip: `Hidden by current filters`)
  - Disabled target icon (desktop docked PiP): `Hidden by current filters`

- **Control Tooltips:**
  - Previous: `Previous song`
  - Play / Pause: `Play` / `Pause`
  - Next: `Next song`
  - Target icon (desktop docked PiP) / Mobile docked thumbnail jump: `Scroll to current song card`
  - Minimize (mobile landscape theater view): `Minimize player`
  - Close (`×`): `Stop and close player`

### Empty Filter State & Load Error State
- **Empty Search / View-Filter State (when `0` songs match active search query, genre, or list filters):**
  - Heading:
    > No songs match your search or filters
  - Helper text:
    > Try broadening your search terms or clearing selected filters.
  - Button:
    > Clear Search & Filters

- **Empty Tune Filter State (when `0` songs match current weights / minimum source count):**
  - Heading:
    > No songs match your current filters
  - Filter badges (shown when active):
    > Minimum Source Count: {min_sources}
    > Muted Sources: {disabled_sources}
  - Helper text:
    > Try lowering Minimum Source Count or re-enabling muted sources.
  - Button:
    > Adjust Filters

- **Data Load Error State (if `data.json` fails to load):**
  - Heading:
    > Unable to load song data
  - Body:
    > Please refresh the page or try again shortly.
  - Button:
    > Refresh Page

---

## 3. Modal: About (`#modal-about`)
*Sources: `site/index.html`, `site/js/modals.js`, `site/data/*/data.json`*

### Modal Header
- **Title:**
  > About

### Section: What this is
- **Heading:**
  > What this is

- **Subtitle:**
  > Exploring the year's best songs across critic lists

- **What the Site Is Paragraph:**
  > **The Stereo Record** combines annual **"Best Songs of the Year"** lists into one interactive consensus ranking. Watch and listen to previews, read critic review excerpts, export playlists, or tune the ranking curve and publication weights yourself.

- **Personal Motivation & Scope Paragraph:**
  > I built it because each December I read through dozens of year-end lists to find great songs I missed, and I wanted a better way to prioritize what to listen to first. For {year}, the ranking covers `{total_songs}` unique songs across `{total_sources}` lists. [See the {year} year in data](/<year>/year-in-data/).

- **Optional Per-Year Edition Note (`config.edition_note`, currently blank in 2025 & 2026 — fill in if you ever want a year-specific note here):**
  >

- **Links Line:**
  > GitHub · Contact me on LinkedIn

### Section: How it works
- **Heading:**
  > How it works

- **Subtitle:**
  > Ranking across Best Songs of the Year lists

- **Plain-English Intro Sentence:**
  > Songs earn points for every list they appear on, with higher ranks and higher-weighted publications worth more.

- **Lead Paragraph (above formula card):**
  > Specifically, every song's **raw score** is the sum across its citing lists (*s*) of each publication's **weight** (*w_s*) multiplied by the **rank-decay curve** at its rank (*r_s*), normalized by the top song's score so #1 equals `1.0000`.

- **Formula Explanation Paragraph (below formula card):**
  > The decay term extends **Reciprocal Rank Fusion** (*P* = 1) with an exponent *P* so one formula spans both gentle reciprocal-rank decay and steep power-law decay (1/*r*^*P*). Mapping *K* and *P* to the 0–100 curve slider (*C*) keeps tuning gradual through the middle while giving accelerating overdrive toward both extremes.

- **Callout Box 1 — Consensus Mode:**
  - Heading:
    > Consensus Mode (0–25)
  - Body:
    > Rewards tracks cited across more publications with less emphasis on their ranks. At the default (**25**), rank #2 is worth 96% of #1 and #10 is worth 70%.

- **Callout Box 2 — Conviction Mode:**
  - Heading:
    > Conviction Mode (75–100)
  - Body:
    > Favors top-ranked picks over broad middle-of-the-pack agreement. At **75**, rank #2 is only worth 45% of #1 and drops to 12.5% by **100**.

- **Customization Subheading:**
  > Other tuning options

- **Customization Bullets:**
  - **Artist acclaim boost:**
    > **Artist acclaim boost:** Boost the top-ranked song by an artist based on the scores of their other tracks, helping artists whose acclaim was split across multiple songs.
  - **One song per artist:**
    > **One song per artist:** Filter the list to each artist's highest-scoring song.
  - **Source weights:**
    > **Source weights:** Boost individual publications or set to 0 to exclude completely.
  - **Shadow ranks:**
    > **Shadow ranks:** Unranked lists receive their list midpoint rank by default (for example, 5.5 for an unranked Top 10 and 25.5 for an unranked Top 50). Hybrid lists that bundle extra unnumbered tracks by repeat artists into a numbered slot (such as *The Guardian*) apply a shadow rank only to those bundled tracks.
  - **Minimum source count:**
    > **Minimum source count:** Require at least 2–10 citing lists to focus purely on multi-list overlap.

- **URL Sharing Note (bottom of section):**
  > Every custom slider or toggle change is saved in the URL so you can bookmark or share your exact ranking.

### Section: Sources
- **Heading:**
  > Sources

- **Subtitle:**
  > Publications included in the {year} aggregate

- **Table Subheadings:**
  > Ranked Lists
  > Unranked Lists

---

## 4. Modal: Tune Ranking (`#modal-tune`) & Minimized Live-Tuning Bar
*Sources: `site/index.html`, `site/js/modals.js`, `site/js/ranking.js`, `site/data/2026/data.json`, `site/data/2025/data.json`*

### Modal Header
- **Title (accented in primary blue when customized):**
  > Tune Ranking

- **Subtitle:**
  > Adjust the ranking curve, publication weights, and more

- **Minimize Icon Tooltip:**
  > Dock compact curve slider at bottom of screen

### Section: Ranking Curve
- **Heading:**
  > Ranking Curve

- **Subtitle:**
  > Slide between Consensus Mode (default, favors multi-list agreement) and Conviction Mode (favors critics' top picks).

- **Slider Label & Helper:**
  - Label (also `aria-label` on the minimized live-tuning bar slider):
    > Consensus vs. Conviction
  - Helper above slider:
    > Mode: **{mode_label}** · A #10 pick counts for {rank10_pct} of a #1

- **Curve Mode Labels (shown in `Mode:` helper and alongside the numeric `<kbd>` value above the minimized Live-Tuning Bar slider):**
  - `0–10`:
    > Ultra-Broad Consensus
  - `11–21`:
    > Broad Consensus
  - `22–28` *(includes default `25`)*:
    > Consensus
  - `29–58`:
    > Balanced Blend
  - `59–71`:
    > Mild Conviction
  - `72–78` *(includes `75` snap mark)*:
    > Conviction
  - `79–89`:
    > High Conviction
  - `90–100`:
    > Pure #1 Obsession

- **Curve Visualizations:**
  - Top chart (Desktop & Tablet SVG line plot):
    - Title:
      > Ranking Curve Plot (#1–#100)
    - Legend:
      > Consensus (25)
      > Conviction (75)
    - Axis labels:
      > % of #1 pick
      > Rank on a critic's list
  - Bottom chart (Desktop & Mobile 8-bar values):
    - Title:
      > Weight by List Rank
    - Header note (at default `25` / when moved away from `25`):
      > % of a #1 pick
      > Dashed = Default (25)
    - X-axis caption:
      > Rank on a critic's list

### Section: Artist Options
- **Heading:**
  > Artist Options

- **Subtitle:**
  > Handle artists with multiple songs on the list.

- **Toggle 1 — Artist Acclaim Boost:**
  - Label:
    > Artist Acclaim Boost
  - Helper:
    > Boost each artist's top-ranked song based on the scores of their other tracks.

- **Toggle 2 — One Song Per Artist:**
  - Label:
    > One Song Per Artist
  - Helper:
    > Keep only each artist's highest-scoring song.

### Section: Source Weights & Category Descriptors
- **Heading:**
  > Source Weights

- **Subtitle:**
  > Adjust each publication's multiplier. 0.00 mutes a list completely.

- **Publication Categories (names & descriptors shared across `2026` and `2025` `data.json`):**
  - **Critical Authority:**
    > Essential critical voices from major institutions known for depth, rigorous standards, and long-standing industry trust.
  - **Tastemakers:**
    > Digital trendsetters and established indie mainstays driving the current musical conversation.
  - **Specialists:**
    > Niche expert curators focused on deep cuts, avant-garde discoveries, and specific genre depth.
  - **Mainstream:**
    > High-frequency media outlets and lifestyle sources tracking mass cultural appeal and global broadcasting trends.

### Section: Shadow Ranks & Per-Source Editorial Notes
- **Heading:**
  > Shadow Ranks

- **Subtitle:**
  > Effective rank assigned to unranked lists and bundled unnumbered picks on hybrid lists.

- **Slider Sublabels (next to publication name):**
  - Hybrid ranked list (e.g. *The Guardian*):
    > (hybrid · bundled picks)
  - Unranked list:
    > ({song_count} unranked)

- **Per-Source Editorial Notes (`sources[key].note`, rendered under the source's slider and in the About -> Sources table):**
  - **2026 *The Guardian*** *(currently has no `note` set; add text below if you want one)*:
    >
  - **2025 *NPR Top 25*:**
    > NPR's unranked 25-song shortlist (midpoint shadow rank 13).
  - **2025 *NPR Top 125*:**
    > Remaining 100 tracks (#26–125) from NPR's 125-song list after excluding NPR Top 25 (midpoint shadow rank 75.5).
  - **2025 *The Guardian*:**
    > Bundles two extra CMAT tracks into slot #11; shadow rank (15.5) applies only to those two bundled picks.
  - **2025 *The FADER*:**
    > Includes an editorial #6.7 placement for Skrilla's 'Doot Doot (6 7)' (51 tracks total).

### Section: Song Filters
- **Heading:**
  > Song Filters

- **Subtitle:**
  > Require multi-list agreement before a track appears on the board.

- **Live Eligible Counter:**
  > Including **{eligible_songs}** of **{total_songs}** songs

- **Slider Label:**
  > Minimum Source Count

- **Slider Helper:**
  > Only include songs cited by at least this many active lists.

### Modal Footer Actions
- **Buttons:**
  > Copy link *(switches briefly to `Copied!`)*
  > Back to top
  > Minimize
  > Reset
  > Close

---

## 5. Modal: Ranking Details (`#modal-stats`)
*Sources: `site/index.html`, `site/js/modals.js`, `site/js/url-state.js`*

### Modal Header
- **Title:**
  > Ranking Details

- **Subtitle Format:**
  > #{rank} · {song_title} — {artist}

### Section: Scoring
- **Heading:**
  > Scoring

- **Table Row Labels:**
  > Normalized Score
  > Raw Score
  > Song Score *(shown when Artist Acclaim Boost > 0)*
  > Artist Acclaim Boost *(shown when Artist Acclaim Boost > 0)*
  > List Count

### Section: Source Contributions
- **Heading:**
  > Source Contributions

- **Table Column Headers:**
  > Source
  > Value

- **Shadow Rank Ghost-Badge Tooltip:**
  > Shadow Rank (from Settings since source is unranked)

- **Muted Source Row Suffix (shown after rank when a publication's weight is `0.00`):**
  > (Muted)

### Section: Artist Acclaim Boost *(shown when Artist Acclaim Boost > 0)*
- **Heading:**
  > Artist Acclaim Boost

- **Table Column Headers:**
  > Other Cited Song
  > Boost

### Modal Footer Actions
- **Buttons:**
  > Copy song link *(switches briefly to `Copied!`)*
  > Back to top
  > Close

---

## 6. Modal: Reviews (`#modal-reviews`)
*Sources: `site/index.html`, `site/js/modals.js`*

### Modal Header
- **Title:**
  > Reviews

- **Subtitle Format:**
  > #{rank} · {song_title} — {artist}

### Section: Review Entries
- **Category Subtitle Suffix (appended when a publication's weight is `0.00`):**
  > {category_name} · Muted (0 weight)

- **Shadow Rank Ghost-Badge Tooltip:**
  > Shadow Rank (from Settings since source is unranked)

- **Fallback When No Excerpt Exists:**
  > No review excerpt available

- **Article Link Button:**
  > Read Full Review

---

## 7. Modal: Listen on YouTube (`#modal-youtube`)
*Sources: `site/index.html`, `site/js/modals.js`*

### Modal Header
- **Title:**
  > Listen on YouTube

- **Subtitle (default ranking):**
  > Play the top songs as an unnamed playlist on YouTube

- **Subtitle (when ranking is customized):**
  > Play the top songs on YouTube with your **tuned** ranking

### Section: Playlist Options & Status
- **Option Group 1 (`Media preference`):**
  - Legend: `Media preference`
  - Chips: `Music Videos` / `Audio Only`

- **Option Group 2 (`Songs to include`):**
  - Legend: `Songs to include`
  - Chips: `Top 10` / `Top 25` / `Top 50`

- **Ready Line:**
  > Ready to play **{playable_count}** songs on YouTube.
  - Optional suffix appended when active filters reduce the list below the requested `Top N`:
    > (limited by active filters)

- **Status Note — All Playable:**
  > All requested songs have playable YouTube IDs.

- **Status Note — Missing IDs Warning:**
  > {missing_count} song(s) without a YouTube ID will be skipped:

- **Zero Eligible Songs Warning (if all songs are filtered out):**
  - When search, Genre, or List view filters exclude all ranked songs:
    > No songs match your search or filters. Clear or adjust your search, Genre, or List filters first.
  - When ranking settings (`min_sources` / muted sources) exclude all songs:
    > No songs match your current filters. Adjust Song Filters in Tune Ranking first.

- **Primary Action Button:**
  > Listen on YouTube

---

## 8. Modal: Download playlist (`#modal-download`)
*Sources: `site/index.html`, `site/js/modals.js`*

### Modal Header
- **Title:**
  > Download playlist

- **Subtitle (default ranking):**
  > Download as CSV and import to the streaming service of your choice

- **Subtitle (when ranking is customized):**
  > Download the top songs from your **tuned** ranking as CSV

### Section: Export Options & Status
- **Option Group (`Songs to include`):**
  - Legend: `Songs to include`
  - Chips: `Top 25` / `Top 100` / `Top 200` / `Top 500` / `All ({total_eligible})`

- **Ready Line:**
  > Ready to download **{export_count}** songs as UTF-8 CSV.
  - Optional suffix appended when active filters reduce the list:
    > (limited by active filters)

- **Status Note — All ISRCs Present:**
  > All selected songs include ISRC codes.

- **Status Note — Missing ISRCs Warning:**
  > {missing_count} song(s) lack(s) an ISRC code (platform URLs are still included in the CSV):

- **Zero Eligible Songs Warning (if all songs are filtered out):**
  - When search, Genre, or List view filters exclude all ranked songs:
    > No songs match your search or filters. Clear or adjust your search, Genre, or List filters first.
  - When ranking settings (`min_sources` / muted sources) exclude all songs:
    > No songs match your current filters. Adjust Song Filters in Tune Ranking first.

- **Primary Action Button (before download):**
  > Download CSV

- **Post-Download Next-Step Prompt & Buttons (shown after clicking `Download CSV`):**
  - Prompt:
    > **Next step:** Import the downloaded CSV into your streaming service:
  - Buttons:
    > Import via Soundiiz
    > Import via TuneMyMusic
    > Download Again


---

## 9. View & Crawlable Subpage: Year in data (`#year-data-view`, `/<year>/year-in-data/`)
*Sources: `site/index.html`, `site/js/year-in-data.js`, `python/src/consensus_songs/site_shells.py`*

- **Canonical Subpage Title (`/<year>/year-in-data/`):**
  > The Stereo Record · {year} Year in Data
- **Canonical Subpage Description (`/<year>/year-in-data/`):**
  > Explore {total_songs} cited songs across {total_sources} critic lists, top {year} artists, publication overlap, curve risers, and genre trends on The Stereo Record.
- **Top-Right Header Action Button (replaces `Search` and `Tune` on `/<year>/year-in-data/`):**
  > View ranking

### Page Header
- **Title (`<h2>`):**
  > {year} year in data
- **Subtitle:**
  > Key patterns across the {year} critic lists · Click any artist, song, list, or genre to explore it in the ranking

### Summary KPI Strip
- **Cards:**
  > Unique songs (`{total_citations}` total citations)
  > 1-list songs (`{exclusive_songs}` single-list picks)
  > Primary artists (`{exclusive_artist_pct}%` cited on 1 list)
  > Distinct genres (`across {total_sources} critic lists`)

### Section 1: Artists of the year & vote-splitting
- **Heading & Intro:**
  > Artists of the year & vote-splitting
  > When critics pick different songs by a given artist, it splits their acclaim across their tracks. You can use the Artist Acclaim Boost feature to boost their top song based on the rankings of their others.
- **Action Button (off / on):**
  > Try Acclaim Boost
  > Acclaim Boost: On

### Section 1b (when prior year exists in manifest): Songs split across {prior_year} & {year}
- **Heading & Intro:**
  > Songs split across {prior_year} & {year}
  > Publications had different rules for how to handle songs released in late-{prior_year} that broke big in {year}, splitting votes for those songs across the two years. Combining the reviews estimates where they might've ranked this year.
- **Legend:**
  > {year} points
  > +{prior_year} points (non-overlapping lists)
- **Row Badge:**
  > #{current_rank} → #{combined_rank} combined

### Section 2: Deep-cut lists vs. consensus lists
- **Heading & Intro:**
  > Deep-cut lists vs. consensus lists
  > Most songs ({excl_pct}%) appear on only one critic list! Deep-cut lists with a higher percentage of exclusive songs spotlight niche discoveries nobody else picked while consensus lists focus on widely shared hits.
- **Expand / Collapse Button:**
  > Show all {total_sources}
  > Show top 12
- **Subheadings (compact view):**
  > Most deep cuts (1-list picks)
  > Most shared picks
- **3D Explorer Callout (2026):**
  > **Interactive 3D publication taste & contrast space**
  > Rotate all {total_sources} publications in 3D and compare any two lists head-to-head.
  > Open 3D map

### Section 3: Conviction risers & boldest #1 lone wolves
- **Heading & Intro:**
  > Conviction risers & boldest #1 lone wolves
  > Switching from the default Consensus Mode ranking to Conviction Mode rewards #1 passion picks over broad multi-list agreement. Here are some of the biggest ranking movers in Conviction Mode and some of the exclusive single-list #1 and #2 picks.
- **Action Button:**
  > Try Conviction (75)
  > Switch to Consensus (25)
- **Subheadings:**
  > Multi-list Conviction risers (C = 75)
  > Single-list #1 / #2 lone wolves

### Section 4: Genre mix
- **Heading & Intro:**
  > Genre mix: Top 50 vs. full catalog
  > Comparing each genre's share of the Top 50 against all {total_songs} cited songs shows which styles critics rallied around near the top versus sounds spread across hundreds of single-list picks.

### Footer GitHub Report Callout (2026)
- **Heading, Body, & Button:**
  > **Full empirical essay & charts on GitHub**
  > Full 9-part 2026 report on GitHub — including 2025↔2026 calendar-split songs, 84% artist turnover, the Nov–Dec ballot cutoff cliff, and 16 SVG charts.
  > Read report
