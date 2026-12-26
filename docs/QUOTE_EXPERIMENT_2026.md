# 2026 Review Quote Extraction Experiment: Gemini 4 Hydrogen vs. Claude Haiku 5.5

This document records the 2025 failure audit, deterministic verifier upgrades, prompt engineering, 4-way model bakeoff (`Gemini 4 Hydrogen` vs. `Claude Haiku 5.5` across thinking/effort levels), and full-corpus results for Stage 4 review quote extraction (`02_canonical` -> `04_quotes`) on the 2026 dataset.

> [!NOTE]
> This bakeoff ran mid-December on the initial **28-list** 2026 corpus (`1,285` prose blurbs). The selected **`claude-haiku-5-5` (`effort="high"`) + `verify_quote()`** pipeline scaled unchanged to the final **35-list** 2026 edition (`1,525` prose blurbs -> `1,481` deterministically verified quotes) and the **29-list** 2025 edition (`1,352` verified quotes).

---

## 1. Problem Statement & 2026 Corpus Scope

Across **28 active 2026 critic lists** (`1,450` total citations, `965` unique canonical songs), **`1,285` citations** carry critic `review_text` (`Spotify (Editors' Picks)`: 100, `Gorilla vs. Bear`: 40, and `Holler`: 25 publish tracklists without prose blurbs).

Stage 4 extracts a concise, evocative pull-quote (`~35–140` characters, `1` short sentence or vivid clause) for each review-bearing citation, subject to two strict invariants:
1. **Zero hallucinated or paraphrased wording**: Every extracted quote must pass deterministic programmatic substring verification (`verify_quote`) against the scraped `review_text`.
2. **Editorial abstention over filler**: When a blurb contains only release/tour trivia, bare pasted lyrics, pure fan cheerleading, or praise of a *different* song in a multi-song paragraph, the extractor must abstain (`is_usable = False`) rather than emit generic filler.

### Audit of All 6 Verification Failures from 2025
In the 2025 edition (`claude-haiku-4-5` primary with `claude-sonnet-4-5` fallback across `1,375` blurbs), `1,356` quotes verified (`98.6%`) and **only `6` failed deterministic substring verification**. Auditing those 6 exact failures against their 2025 source blurbs revealed two clean root causes:

1. **BeautifulSoup inline-tag whitespace artifacts (`3 / 6` failures)**:
   - Using `tag.get_text(" ", strip=True)` across inline `<em>` and `<a>` tags inserted spaces immediately before possessives, punctuation, and hyphenated suffixes in scraped `review_text`:
     - *Oklou — `"blade bird"` (NPR)*: review had `choke enough 's end`; model extracted `choke enough's end`.
     - *Little Simz — `"Thief"` (Rough Trade)*: review had `Simz ’ unmatched`; model extracted `Simz' unmatched`.
     - *Sabrina Carpenter — `"House Tour"` (NME)*: review had `Janet Jackson -esque beat`; model extracted `Janet Jackson-esque beat`.
   - In our 2026 corpus, **`390` of `1,285` blurbs (`30.4%`)** exhibit this same inline-tag whitespace pattern.
2. **Ambiguous `[bracket]` / `" ... "` rules & silent typo fixes (`3 / 6` failures)**:
   - *Destroyer — `"Cataract Time"` (Slant)*: review had `as singer Dan Bejar confronts`; model wrote `as [Dan Bejar] confronts` (wrapping existing words in `[...]` while dropping `"singer"` without `" ... "`, which failed once `[...]` was stripped).
   - *kwn — `"do what i say"` (Consequence)*: review had `kwn's (pronounced kay-one) breakthrough single`; model omitted `(pronounced kay-one)` without `" ... "`.
   - *Lucius — `"Gold Rush"` (Variety)*: review had a typo (`blood-leavel harmony`); model silently corrected it to `blood-level harmony`.

---

## 2. Deterministic Verifier & Prompt Design (`consensus_songs/quotes.py`)

### Why Generative Reasoning + Deterministic `verify_quote` Beats Pure Extractive Span Pointers
- Token-index span pointers (extractive QA / span classifiers) guarantee contiguous substrings by construction, but they are trained for factoid QA rather than music-criticism editorial taste and cannot assemble `" ... "` joins across mid-sentence parentheticals (`41` quotes in 2026; `281` in 2025) or add `[A]` / `[It]` grammatical glue (`44` quotes in 2026).
- Calibrated discrete-choice models (`TypeSafe Jev` `/v1/systemone`) excel at selecting among pre-supplied candidates in Stages 2 & 3, but cannot carve out mid-sentence clauses on their own.
- Pairing a reasoning-capable generative model with deterministic post-hoc `verify_quote()` delivers both editorial fluency and **100% extractive-span factual precision**.

### Upgrades to `verify_quote()`
Implemented in [`python/src/consensus_songs/quotes.py`](../python/src/consensus_songs/quotes.py):
1. **Forward-order multi-span verification**: When a quote uses `" ... "`, each segment must match in strictly advancing character offsets (`search_start = pos + len(segment)`), preventing clause-reordering errors (`B ... A`).
2. **Inline-HTML spacing normalization**: Collapses incidental spaces before punctuation (`[,;:!?]` or a single `.` not part of `...`), possessives (`'s` / trailing `'`), and hyphenated suffixes (`-esque`, `-era`, `-coded`, `-inspired`, `-adjacent`, etc.) during normalized comparison, while preserving song titles containing literal `...` (e.g., Slayyyter's `"DANCE..."`).
3. **Auto-recovery & grammatical clause polish**:
   - Recovers American-style trailing punctuation inside closing quotes (`"Black Star"` -> `"Black Star."`), unwraps spurious outer wrapping quotes, and normalizes tight `"clause A... clause B"` spacing to `" ... "`.
   - Cleans bare lowercase linking/auxiliary-verb clause starts deterministically: strips leading lowercase `"is "` before noun phrases (`"is a haunting account..."` -> `"a haunting account..."`) and prefixes `"[It] "` on remaining lowercase singular auxiliary starts (`"was inspired by..."` -> `"[It] was inspired by..."`), leaving capitalized questions (`"Has total bliss ever sounded so compromised?"`) intact.

### 2026 Prompt Additions
- **Multi-song shared paragraphs (`16` citations across *The Guardian* & *USA Today*)**: Explicit instruction to extract praise describing `"{title}"` specifically (or the artist's shared craft across the cited songs) and abstain (`is_usable = False`, `issue = "no_descriptive_content"`) if the paragraph's musical description applies only to a sibling song.
- **Explicit `[bracket]` & `" ... "` invariants**: Clarifies that text inside `[brackets]` is stripped during programmatic substring checks (so existing words must never be bracketed while dropping adjacent words) and that skipping even a single middle word or parenthetical requires `" ... "`.
- **Length sweet spot (`35–140` chars, max `~180`) + micro-blurb allowance**: Allows extracting terse 3–8 word critical micro-blurbs (*LA Times*) verbatim when substantive, while abstaining on bare song lyrics or vague one-liners.

---

## 3. Four-Way Stratified Model Bakeoff (`40` Blurbs Across `21` Publications)

Before running the full `1,285`-blurb corpus, we evaluated four model/thinking configurations on a deterministic **40-blurb stratified sample** spanning six categories:
- `8` multi-song shared paragraphs (`6` *The Guardian* bundled slots + `2` *USA Today* dual-song blurbs)
- `5` ultra-short micro-blurbs (*LA Times*, `20–27` chars)
- `6` long-form essays (`1,792–3,835` chars across *Crack*, *Paste*, *Pitchfork*, *Billboard*, *Stereogum*, *Resident Advisor*)
- `4` tricky-tone / fan-hype / news-heavy blurbs
- `7` heavy BS4 inline-tag punctuation blurbs (` 's`, ` ,`, `-era`, `-esque`)
- `10` standard mid-length blurbs across remaining publications

### Models Compared
1. **`gemini-4-hydrogen` (`thinking_level="low"`)** via `google-genai` (`temperature=0.1`; `~$1.50/MTok` input, `~$7.50/MTok` output including thinking tokens).
2. **`gemini-4-hydrogen` (`thinking_level="medium"`)** via `google-genai`.
3. **`claude-haiku-5-5` (`effort="medium"`, API default)** via `anthropic` `messages.parse` (`max_tokens=512`; `$0.10/MTok` input, `$0.50/MTok` output including adaptive thinking tokens).
4. **`claude-haiku-5-5` (`effort="high"`)** via `anthropic` `messages.parse` (`output_config={"effort": "high"}`, `max_tokens=4096`).

### Quantitative Bakeoff Results (`40` Blurbs, Single-Pass Without Retry)

| Metric | `gemini-4-hydrogen` (`low`) | `gemini-4-hydrogen` (`medium`) | `claude-haiku-5-5` (`medium`) | `claude-haiku-5-5` (`high`) |
| --- | --- | --- | --- | --- |
| **First-Try Verification Rate** | **`36 / 36` (`100.0%`)** | **`34 / 34` (`100.0%`)** | **`35 / 35` (`100.0%`)** | **`35 / 35` (`100.0%`)** |
| **Failed Substring Verifications** | **`0`** | **`0`** | **`0`** | **`0`** |
| **Usable Quotes / Abstentions** | `36` / `4` | `34` / `6` | `35` / `5` | `35` / `5` |
| **Median / Mean Quote Length** | `72.0` / `82.4` chars | `86.0` / `85.8` chars | `75.0` / `79.3` chars | `76.0` / `80.5` chars |
| **p95 / Max Quote Length** | `139.5` / `161` chars | `135.7` / `147` chars | `135.0` / `150` chars | `135.0` / **`136` chars** |
| **`" ... "` Joins / `[Brackets]`** | `3` / `0` | `1` / `1` | `0` / `2` | `1` / `2` |
| **Avg Thinking Tokens / Call** | `334.9` | `749.9` (`2.24×`) | `239.7` | `388.0` |
| **Wall Time (40 blurbs, 6 workers)** | `~28s` est. | `42.7s` | **`14.5s`** | **`17.4s`** |
| **40-Blurb Sample Cost** | `$0.2149` | `$0.3384` | **`$0.0156`** | **`$0.0185`** |
| **Projected `1,285`-Blurb Cost** | `~$6.90` | `~$10.87` | **`~$0.50`** | **`~$0.60`** |

### Key Bakeoff Findings
1. **100% first-try substring verification across all four runs (`140 / 140` usable quotes verified with zero failures)**: The 2026 prompt rules + `verify_quote()` inline-HTML spacing normalization completely eliminated 2025's failure modes on both model families.
2. **Gemini Hydrogen `low` vs. `medium`**: `medium` more than doubled thinking tokens (`750` vs. `335`) and latency without improving verbatim fidelity (`low` was already `100%`), while occasionally over-analyzing terse blurbs into abstaining.
3. **Claude Haiku 5.5 `medium` -> `high` (`18 / 40` rows improved)**: Raising effort from `medium` (`max_tokens=512`) to `high` (`max_tokens=4096`) added only `~$0.10` to the full-corpus projection (`$0.50` -> `$0.60`) while:
   - keeping 100% of extracted quotes `<= 136` characters,
   - activating `" ... "` mid-sentence parenthetical compression (e.g., skipping `, coproduced by Scott,` on *USA Today*'s Don Toliver blurb),
   - adding `[It]` subject bracketing on mid-clause cuts, and
   - replacing generic opening leads with specific musical imagery matching `gemini-4-hydrogen` (`low`) at **~11.5× lower cost** and faster wall-clock throughput.

Based on these results, we standardized on **`claude-haiku-5-5` (`max_tokens=4096`, `effort="high"`)** and removed the temporary `google-genai` dependency from `pyproject.toml`.

---

## 4. Full 2026 Corpus Execution (`04_quotes`) & Post-Run Audit

Running `AnthropicQuoteExtractor` (`model="claude-haiku-5-5"`, `max_tokens=4096`, `thinking_level="high"`, `max_workers=12`) across all `1,450` citations (`1,285` with `review_text`):

- **Runtime & Cost**: Completed in **`253.5s` (`4m 13s`)** for **`$0.5890`** (`3,006,596` input tokens, `505,269` thinking tokens, `71,387` output tokens; cached in gitignored `years/2026/caches/quotes_cache.json` under `anthropic:claude-haiku-5-5:think=high:sha256=...`).
- **First-Try Substring Verification**: **`1,236 / 1,236` (`100.00%`)** usable quotes verified on the first pass (`0` failed verifications, `0` retries triggered, `0` leaked critic bylines, `0` unbalanced quotes/parentheses/brackets).
- **Multi-Song Shared Blurbs (`16 / 16` clean)**: Every bundled *Guardian* artist slot (Charli xcx trio, Olivia Rodrigo trio, Fontaines D.C. duo, Madonna duo, Slayyyter duo) and *USA Today* dual-song blurb (Don Toliver duo, Zara Larsson duo) received disjoint, song-specific quotes—including abstaining on *USA Today*'s `"Lush Life"` where the paragraph's musical praise described `"Midnight Sun"` while the `"Lush Life"` sentences covered only tour/stream-count trivia.
- **Post-Run Audit & Final Polish**:
  1. **Bare-verb clause starts (`23` quotes)**: Added deterministic bare-copula stripping (`"is a ..."` -> `"a ..."`) and `[It]` subject bracketing (`"was inspired by ..."` -> `"[It] was inspired by ..."`) inside `verify_quote`, reducing lowercase bare-verb starts from `24` to **`0`**.
  2. **Curated quote overrides (`9` entries in [`years/2026/overrides/quote_overrides.csv`](../years/2026/overrides/quote_overrides.csv))**: Inspected all `49` abstentions (`~43` were genuinely unquotable jokes, fan hype, or bare lyrics), rescued `6` slightly over-strict abstentions (*Ministry*, *Queens of the Stone Age*, *T.I.*, *Baby Nova*, *Lykke Li*, *Drake* LA Times), expanded `2` verb-fragment quotes (*Krill*, *Swapmeet*), and marked `1` non-descriptive 3-word prompt (`"Define country music."`) as `none`—bringing final Stage 4 coverage to **`1,241 / 1,285` (`96.6%`)** deterministically verified quotes.
