# 2026 Entity-Matching Verifier Experiment: RapidFuzz vs. TypeSafe Jev vs. Local Kev-4B

This document records the experimental setup, model configurations, prompt iterations, benchmark results, and final ensemble design for Stage 2 song canonicalization (`01_parsed` -> `02_canonical`) on the 2026 dataset.

> [!NOTE]
> This benchmark was conducted mid-December against the initial **27-list** 2026 snapshot (`1,400` citations / `1,086` unique queries). The winning **RapidFuzz + TypeSafe Jev** ensemble shipped unchanged across the final **35-list** 2026 edition (`1,780` citations / `1,160` songs) and the **29-list** 2025 backfill (`1,438` citations / `882` songs).

---

## 1. Problem Statement & Dataset Scope

Stage 1 parsing across **27 active 2026 critic lists** produced **`1,400` song citations**, corresponding to **`1,086` unique `(artist, title, featuring)` queries**. Stage 2 resolves each citation to a canonical Spotify track and ISRC (when the recording exists on Spotify) or marks it as a non-Spotify release (Bandcamp, SoundCloud, YouTube, or physical-only) without collapsing distinct songs or splitting votes across alternate editions.

### Design Constraints
1. **`scraped_media` as an independent cross-check, never a blind seed**:
   - Two publications embedded Spotify track links directly in their HTML (`50` on Stereogum + `8` on USA Today = `58` citations).
   - Rather than seeding canonicalization from scraped IDs, the pipeline runs text search first and cross-checks the result against the scraped track's ISRC:
     - **`57 / 58` (`98.3%`)** matched the exact same ISRC.
     - **`41 / 58` (`70.7%`)** matched the exact 22-char Spotify track ID. On `15` of the `16` same-ISRC differences, the publication had embedded an earlier pre-release **Single** ID while text search selected the higher-popularity **Album** ID for the same recording (preferable against single delisting/relinking).
     - The **`1` ISRC mismatch** caught a genuine version split on Stereogum `#7` (*Olivia Rodrigo — `"expectations"`* solo album track `USUG12601733` vs. `"expectations (feat. Chappell Roan)"` `USUG12609027`).
2. **Explicit edition preference**:
   - Among equally verified playable candidates (and during ISRC deduplication), `explicit=True` takes precedence ahead of `popularity` (fixing e.g. *Liim — `"R.I.P Peace"`*, `QZT852589903`, where the clean cut had `popularity=42` vs. `40` on the explicit cut).
3. **Blind 39-row human ground-truth benchmark**:
   - Running the deterministic `RapidFuzzMatchVerifier` (`accept_threshold = 0.95`) surfaced **`39` deduplicated rows** in `review_queue.csv`: `15` borderline/discrepant matches (`0.50 <= p < 0.95`) and `24` unmatched tracks (`p < 0.50`).
   - All `39` rows were hand-labeled prior to running any learned verifier ([`years/2026/overrides/review_queue_labeled.csv`](../years/2026/overrides/review_queue_labeled.csv)), creating a blind evaluation set covering old-catalog word-overlap false positives, Japanese/Italian title translations, Live/Demo-only 2026 releases, classical composer prefixes, and genuine Bandcamp/underground non-Spotify tracks.

---

## 2. Models & Runtime Setup

All three approaches operated against the exact same cached Spotify search responses (`years/2026/caches/spotify_cache.json`, `3,650` cached search and track keys, `market="US"`, `limit=5` per query).

### A. Deterministic Heuristic Baseline (`RapidFuzzMatchVerifier`)
Implemented in [`python/src/consensus_songs/matching/verifier.py`](../python/src/consensus_songs/matching/verifier.py):
- **Normalization (`_fold_text`, `_base_title`)**: Normalizes curly quotes, ellipses, `$` -> `s`, `ø`/`æ` -> `o`/`ae`, uncensors `f*ck`/`sh*t`/`p*ssy`/`b*tch`, strips Unicode combining marks via `NFKD`, collapses dotted initialisms (`L.U.C.K.Y.` -> `lucky`, `R.E.M.` -> `rem`), and strips trailing `(feat./with ...)`, `(Remastered / Radio Edit / Explicit / Clean)`, and ` + Guest` clauses.
- **Scoring & guardrails**:
  - Rejects tribute/karaoke cover artists (`p = 0.05`) and low-similarity pairs (`artist_sim < 55` or `title_sim < 50`).
  - Blends `0.52 * title_sim + 0.48 * artist_sim`, applying a `93.0` title floor on word-prefix expansions (`len >= 4`) and snap-up floors at `95/95` (`0.98`) and `92/92` (`0.955`).
  - Caps asymmetric version modifiers (`remix`, `live`, `demo`, `acoustic`, `instrumental`, `karaoke`, `sped up`, `slowed`, `a cappella`, `tiny desk`, `reprise`, `extended mix`) at `<= 0.88` and pre-2025 releases at `<= 0.89` so they route to `review`.

### B. Hosted Decision Model (`TypeSafe Jev`)
Implemented in [`python/src/consensus_songs/matching/systemone.py`](../python/src/consensus_songs/matching/systemone.py):
- **API & Model Version**: `POST https://api.typesafe.ai/v1/systemone` requesting `model: "jev-latest"`, which resolved to **`jev-1.14.0`** across all responses.
- **Architecture & Pricing**: Single prefill-only forward pass over a `state` and multiple isolated typed questions (`choice` and `noul` [Bernoulli `0..1` probability]), billed at **`$0.042` per 1M input tokens** and **`$0.00` for output tokens**.
- **Execution & Caching**: 10-worker `ThreadPoolExecutor` backed by a thread-safe atomic JSON cache (`years/2026/caches/jev_cache.json`) keyed by SHA-256 over canonical `(model, state, questions)`.

### C. Local Apple Silicon Decision Model (`Kev-4B` 8-bit MLX)
- **Hardware**: Apple M4 (`16 GB` unified memory).
- **Upstream Checkpoint Lineage** (`jaredpalmer/kev-4b` `head.pt` metadata):
  - Backbone: **`Qwen/Qwen3.5-4B-Base`** (`revision: 1001bb4d826a52d1f399e183466143f4da7b741b`), hybrid full-attention + Gated DeltaNet architecture.
  - Adapter & Head: LoRA $r = 16$ (`496` tensors, `option_isolation = False`) + `fp32` `PointerHead` (`head_dim = 256`) temperature-calibrated via 5-fold source-stratified cross-validation (`temperature = 2.4061`, out-of-fold ECE `0.0101`).
- **Quantized Variant & Installation**:
  - Model: **`AbstractFramework/kev-4b-mlx-8bit`** (`4.50 GB` pre-merged 8-bit MLX backbone weights + `fp32` `head.safetensors` and `decision.json`).
  - Environment: Because the repository's primary `.venv` runs Python 3.15 while Apple MLX wheels target Python `<= 3.14`, `Kev-4B` was installed in an isolated **CPython `3.12.12`** virtualenv outside the repository (`uv pip install "abstractcore[apple]"` -> `abstractcore==2.43.0`, `mlx==0.32.5`, `mlx-lm==0.31.3`, `torch==2.15.0`).
  - Loader note: In `abstractcore==2.43.0`, `create_llm("mlx", model="AbstractFramework/kev-4b-mlx-8bit")` checks the local Hugging Face cache before forwarding `allow_download=True`. Calling `huggingface_hub.snapshot_download("AbstractFramework/kev-4b-mlx-8bit")` once populated `~/.cache/huggingface/hub/`, after which `create_llm("mlx", ...)` loaded in `3.7s` (`~4.5 GB` active Metal memory) and executed `llm.generate(state=..., output="decision", questions=...)`.

---

## 3. System One Prompt Design & Context-Length Experiments

### Multi-Candidate `state` + Parallel Isolated Questions
Rather than scoring `(query, candidate)` pairs one at a time, we pass the target song and the deduplicated union of up to **6 cached Spotify candidates** (`cand_1`..`cand_6`, combining year-bounded `year:2025-2026` and fallback search pools) in a single `state`:
- Seeing all candidates simultaneously lets the `choice` head compare `explicit: true` vs. clean edits, prefer standard mixes over `Extended Mix`, and recognize when a 2026 `Live` or `Demo` track is the *only* release on Spotify.
- `scraped_spotify_id` was intentionally omitted from `state` so neither decision model received hints unavailable to RapidFuzz.

Because `/v1/systemone` evaluates sibling questions in **isolated parallel branches** (one question cannot see another question's answer), we phrased all three questions directly against `state` rather than referencing `"the selected candidate"`:

1. **`best_candidate` (`choice`: `cand_1`..`cand_k` or `none`)**:
   > *"Select the Spotify candidate in spotify_candidates that matches target_song from a 2026 'Best Songs of the Year' critic list, or 'none' if target_song is not among the candidates. Account for translated or romanized titles (e.g. Japanese or Italian to English), leading 'The', soundtrack subtitles, classical composer/work prefixes, minor artist spelling typos, and featured-artist billing differences. Reject different songs by the same artist, older unrelated catalog tracks with partial word overlap, and tribute/karaoke covers. When multiple candidates match the same song, prefer playable, explicit: true, standard non-extended mixes."*
2. **`is_same_song` (`noul`: `0.0`..`1.0`)**:
   > *"Does at least one candidate in spotify_candidates represent the same underlying song by the target artist as target_song (accounting for translated/romanized titles, leading 'The', soundtrack subtitles, or classical work prefixes—not a different song, an older unrelated catalog track, or a tribute/karaoke cover)?"*
3. **`is_exact_version` (`noul`: `0.0`..`1.0`)**:
   > *"Does spotify_candidates contain a matching candidate for target_song that also matches its recording version—with no unrequested Live, Demo, Acoustic, Extended Mix, or guest-remix difference relative to target_song?"*

### Exact `/v1/systemone` Request Shape & Option `criteria`
Each query serializes `state` as compact JSON and maps `cand_1`..`cand_k` + `none` into `best_candidate.criteria` ([`build_spotify_systemone_payload`](../python/src/consensus_songs/matching/systemone.py)):

```json
{
  "model": "jev-latest",
  "state": "{\"target_song\":{\"artist\":\"Ditonellapiaga\",\"title\":\"How Annoying! (Che Fastidio!)\",\"featuring\":null,\"list_year\":2026,\"review_excerpt\":\"...\"},\"spotify_candidates\":[{\"id\":\"cand_1\",\"artists\":[\"Ditonellapiaga\"],\"title\":\"Che fastidio!\",\"release_date\":\"2026-02-25\",\"explicit\":false,\"is_playable\":true,\"popularity\":68}]}",
  "questions": {
    "best_candidate": {
      "type": "choice",
      "instructions": "<BEST_CANDIDATE_INSTRUCTIONS>",
      "criteria": {
        "cand_1": "Ditonellapiaga — Che fastidio! (release: 2026-02-25, explicit: False, playable: True)",
        "none": "None of the candidates is the target song (missing from Spotify, different song, unrelated older catalog track, or tribute/karaoke cover)"
      }
    },
    "is_same_song": { "type": "noul", "instructions": "<IS_SAME_SONG_INSTRUCTIONS>" },
    "is_exact_version": { "type": "noul", "instructions": "<IS_EXACT_VERSION_INSTRUCTIONS>" }
  }
}
```

### Standalone System One Cutoffs & Probability Formulas (`parse_systemone_response`)
From the three parallel answers—`chosen = best_candidate.choice`, `choice_prob = probabilities[chosen]`, `none_prob = probabilities["none"]`, `same_prob = is_same_song.noul`, and `exact_prob = is_exact_version.noul`—each System One response maps to `VerificationResult(probability, status, warnings)` via four deterministic rules:

1. **Hard Reject (`status = "rejected"`, `p <= 0.49`)**:
   - Triggered whenever `chosen == "none"` **or** `same_prob < 0.50`.
   - Score: `min(0.49, same_prob, max(0.0, 1.0 - none_prob))`.
2. **Same-ISRC Explicit Sibling Upgrade**:
   - If the selected candidate has `explicit == False` and `isrc != None`, and another playable candidate in `spotify_candidates` shares the exact same `isrc` with `explicit == True`, upgrade selection to the explicit candidate (`warning: "upgraded_to_same_isrc_explicit"`).
3. **Auto-Accept (`status = "accepted"`, `p >= 0.95`)**:
   - *Initial bakeoff gate*: `same_prob >= 0.90`, `exact_prob >= 0.80`, and `choice_prob >= 0.80`.
   - *Calibrated production gate*: `same_prob >= 0.85`, `exact_prob >= 0.50`, and `none_prob < 0.50` (using `any_match_prob = max(choice_prob, 1.0 - none_prob)` in the score blend `max(0.95, 0.45 * any_match_prob + 0.35 * same_prob + 0.20 * exact_prob)` so multi-copy single/album pools do not fail when `choice` probability splits across identical recordings).
4. **Borderline / Version Variant (`status = "review"`, `0.50 <= p <= 0.94`)**:
   - All remaining non-rejected matches (`min(0.94, max(0.50, 0.45 * same_prob + 0.35 * any_match_prob + 0.20 * exact_prob))`).
   - Appends `warning: "version_variant"` whenever `same_prob >= 0.85` and `exact_prob < accept_exact_version_threshold` (isolating `Live`, `Demo`, `Radio Mix`, `Dance Edit`, and guest-remix variants from wrong-song uncertainty).

### Two Review-Context Experiments (`280` chars vs. `4,000` chars)
Across the `1,400` parsed citations, `1,235` carry critic blurbs (`median = 537` chars, `mean = 528`, `p90 = 844`, `p99 = 1,509`, `max = 3,835` chars on *Crack Magazine — Lancer `"Nobody"`*; `0` blurbs exceed `4,000` chars). We tested two context limits on `Jev` (`jev-1.14.0`):

| Prompt Experiment | `review_excerpt` Limit | Total Input Tokens (`1,086` queries) | Full-Run Jev Cost (`$0.042/1M`) | Wall Time (`10` workers) | Notes |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Experiment 1 (Abbreviated blurb)** | `280` chars | `1,024,941` | `$0.0430` | `15.1s` (`1,086` live) | Already sufficient to connect `"Suzanne Ciani"` in RA's opening lines for *Steve* and `"debut album Ö"` for *Fcukers*. |
| **Experiment 2 (Full blurb w/ safety cap)** | `4,000` chars *(100% of blurbs fit in full)* | `1,083,658` *(+58,717)* | `$0.0455` *(+$0.0025)* | `8.7s` (`400` SHA-256 cache hits + `686` live) | Zero new false disagreements; boosted *Steve — `"Steve Goes to a Party"`* from `same=0.55, exact=0.33` to **`same=0.70, exact=0.61`** after reading the full Eventide H949 / *Steve Out Of The Closet* backstory. |

---

## 4. Three-Way Comparison Results (`RapidFuzz` vs. `Jev-1.14.0` vs. `Kev-4B-MLX-8bit`)

*(Note: In the 3-way table below, both `Jev` and `Kev-4B` are compared on the identical Experiment 1 `280`-char payloads across the 39-row human benchmark and full-dataset disagreement slice; `Kev-4B` was evaluated on the 50 priority benchmark + disagreement queries since full 1,086-query sequential MLX execution at `~0.25 q/s` takes ~65 minutes on M4.)*

| Metric | `RapidFuzz` (Rules) | `TypeSafe Jev` (`jev-1.14.0`) | `Kev-4B` (`kev-4b-mlx-8bit`) |
| :--- | :---: | :---: | :---: |
| **Queries Evaluated** | `1,086` | `1,086` | `50` *(39 benchmark + 11 disagreements)* |
| **Wall Time / Throughput** | `~0.4s` (`~2,700 q/s`) | `15.1s` (`~72 q/s` @ 10 workers) | `203.4s` (`~0.24 q/s` local M4) |
| **Cost / Local Footprint** | `$0.00` | `$0.0430` (`$0.0455` @ 4k chars) | `$0.00` (`4.5 GB` Metal RAM) |
| **39-Row Benchmark (vs. initial labels)** | `33 / 39` (`84.6%`) | **`36 / 39` (`92.3%`)** | `35 / 39` (`89.7%`) |
| **39-Row Literal Recording Accuracy*** | `32 / 39` (`82.1%`) | **`38 / 39` (`97.4%`)** | **`37 / 39` (`94.9%`)** |

*\*Literal Recording Accuracy adjusts two benchmark rows where both `Jev` and `Kev-4B` identified the literal recording ahead of editorial overrides: (1) selecting solo `"expectations"` (`25nbeJzxF3dwvtTq57QKZi`) when no Chappell Roan feature was credited, prior to our editorial choice to consolidate onto the Chappell Roan remix; and (2) discovering that `"Steve — Steve Goes to a Party"` is on Spotify under `Suzanne Ciani` (`45IhPWHlMWZbp3HbcRd6Xw`). The sole remaining candidate-pool miss for Jev (`38/39`) was `Horse Lords — "Eureka 378-B/Brain of the Firm"`, where combined track `6KdLNWrbJ120tIHNOExYt5` was absent from Spotify's top-5 search hits and both models routed `Brain of the Firm` to `review`.*

### Behavioral Breakdown Across Edge-Case Categories

| Category & Example | `RapidFuzz` | `Jev-1.14.0` | `Kev-4B` (8-bit MLX) |
| :--- | :--- | :--- | :--- |
| **Cross-script title**<br>`Trooper Salute — "Yodaka"` -> `"よだか"` | `unmatched` (`0.20`, `title=0`) | **`accepted`** (`same=0.97, exact=0.88`) | **`accepted`** (`same=0.94, exact=0.89`) |
| **Bilingual title**<br>`Ditonellapiaga — "How Annoying! (Che Fastidio!)"` -> `"Che fastidio!"` | `review` (`0.82`, `title=65`) | **`review/match`** (`same=0.97, exact=0.72`) | **`review/match`** (`same=0.90, exact=0.78`) |
| **Old-catalog false friends**<br>`Massive Attack & Tom Waits — "Boots on the Ground"` vs. 1983 `"Underground"` | `review` (`0.58`, false candidate) | **`rejected`** (`same=0.03, exact=0.01`) | **`rejected`** (`same=0.12, exact=0.12`) |
| **Old-catalog false friends**<br>`Jay-Z — "Roots Picnic Freestyle"` vs. 2001 `"Jay-Z Freestyle"` | `review` (`0.61`, false candidate) | **`rejected`** (`same=0.15, exact=0.05`) | **`rejected`** (`same=0.17, exact=0.20`) |
| **Live / Demo-only 2026 releases**<br>*Cameron Winter* (`Live`), *Halsey* (`Demo`), *Madra Salach* (`Live`) | `review` (`0.81` modifier cap) | **Clean separation**: all 4 scored `same=0.86..0.97`, `exact=0.03..0.28` -> `review` | **Noisier `exact_version`**: auto-accepted *Halsey Demo* (`exact=0.91`), rejected *Madra Salach* (`choice=none` despite `same=0.85`) |
| **Alter-ego in review prose**<br>`Steve — "Steve Goes to a Party"` -> `Suzanne Ciani` (`45IhPWHlMWZbp3HbcRd6Xw`) | `unmatched` (`0.24`, `artist=22`) | **`review` rescue** (`same=0.70, exact=0.61` @ 4k chars) | **`review` rescue** (`same=0.72, exact=0.85`) |

### Real Dataset Bugs Caught by Full-Dataset `Jev` Cross-Checking
Across the `1,047` queries that RapidFuzz auto-accepted at `>= 0.95`, `Jev` agreed on the exact same Spotify track/ISRC on **`1,040 / 1,047` (`99.3%`)**. Inspecting the disagreements uncovered three concrete issues:
1. **`Steve — "Steve Goes to a Party"` (*Resident Advisor*)**: Initially marked `not on spotify` during human review because Spotify bills the track to `Suzanne Ciani`; both `Jev` and `Kev-4B` connected "Steve" to Suzanne Ciani from RA's blurb (`ISRC: QT9XL2617371`).
2. **`Fcukers — "LUCKY"` (*Time Out*)**: Four publications wrote `L.U.C.K.Y` / `L.U.C.K.Y.` (`GBCFB2500740`), while Time Out wrote `LUCKY`. Prior to dotted-acronym collapsing, RapidFuzz folded `L.U.C.K.Y` to `"l u c k y"` (`ratio = 71`) and auto-accepted the Dec 2026 remix `Fcukers, Cassius, & Uffie — "lucky2"` (`GBCFB2600828`), splitting Time Out's citation off. Both `Jev` and `Kev-4B` read `"2026 debut album Ö"` in the blurb and selected `"L.U.C.K.Y"`. *(Fixed both in `manual_overrides.csv` and structurally via dotted-acronym collapsing in `verifier.py`.)*
3. **`Jenny Sparks & Cash Kende — "Forbes Rich List"` (*Resident Advisor*)**: RapidFuzz matched primary artist `Jenny Sparks` (`100`) against Spotify's `Jenny Sparks & Rackaz — "Forbes Rich List"` (`4Iqy2KGgITleGtRT0ssZX9`), while `Jev` flagged the `Cash Kende` vs. `Rackaz` co-artist discrepancy for human verification (confirmed valid: track carries Cash Kende's producer tag and vocals).

---

## 5. Production Ensemble Configuration (`RapidFuzz >= 0.98` + `Jev`)

Because a full-year `Jev` pass costs `~$0.045` and finishes in `~15s`, running **both** `RapidFuzz` and `Jev` across all queries—rather than cascading `Jev` only when `RapidFuzz < 0.95`—catches cases where `RapidFuzz` is overconfident (`>= 0.95`) on prefix-expanded titles or primary-artist-only matches.

### Threshold Calibration & Sensitivity Sweep
1. **Raising `RapidFuzzMatchVerifier` `accept_threshold` from `0.95` -> `0.98`**:
   - Across `1,086` queries, RapidFuzz scores distribute into four bands:
     - `p == 1.0000`: **`1,026` queries (`94.5%`)** (exact normalized artist + title).
     - `0.98 <= p < 1.00`: **`2` queries** (`title_sim >= 95` & `artist_sim >= 95`).
     - `0.95 <= p < 0.98`: **`19` queries** (all sitting around `0.9636` via the `93.0` prefix-expansion floor + `0.955` snap-up).
     - `0.50 <= p < 0.95`: **`15` queries** (`review`); `p < 0.50`: **`24` queries** (`unmatched`).
   - Raising `accept_threshold` to `0.98` moved the `19` prefix-expanded queries out of silent auto-accept and into cross-checked `review`, exposing edition suffixes outside the 13-word modifier list (`Streets of Minneapolis - Radio Mix`, `Poliestireno - Dance Edit`, `Puss Puss - Girls Trip`, `Born Again - Bonus Track`, `On the Way Down (E at Home Version)`).
   - Conversely, lowering RapidFuzz's `0.50` reject floor was rejected: below `0.50`, RapidFuzz's top candidate is almost always an unrelated word-overlap track (`Wu-Tang Clan` for `WU LYF`, `Korn` for `Shearling`), whereas `Jev` already evaluates all 6 candidates independently and rescues `< 0.50` matches (`Trooper Salute`, `Steve / Suzanne Ciani`) on its own.
2. **Sweeping `Jev`'s `(is_same_song, is_exact_version)` Gate Across All `1,086` Queries**:

   | Joint Auto-Accept Gate (`RF >= 0.95` + Same Track/ISRC + `Jev` Gate) | Auto-Accepted | Both Reject (Not on Spotify) | Borderline / Disagreement Queue |
   | :--- | :---: | :---: | :---: |
   | `Jev(same >= 0.95, exact >= 0.85)` | `384` | `22` | `680` *(too strict on `exact`)* |
   | `Jev(same >= 0.90, exact >= 0.80)` *(initial bakeoff gate)* | `514` | `22` | `550` *(too strict on `exact`)* |
   | `Jev(same >= 0.90, exact >= 0.70)` | `867` | `22` | `197` |
   | `Jev(same >= 0.85, exact >= 0.60)` | `1,003` | `22` | `61` |
   | **`Jev(same >= 0.85, exact >= 0.50)` *(selected gate)*** | **`1,024`** | **`22`** | **`40`** |
   | `Jev(same >= 0.80, exact >= 0.40)` | `1,028` | `22` | `36` |

   - `exact_version >= 0.80` flags `550` queries because `Jev` assigns `0.55–0.78` on ordinary studio matches with minor featuring or casing differences, whereas true edition mismatches (`Live`, `Demo`, `Dance Edit`, `Radio Mix`, `Bonus Track`) fall below `0.48`.
   - Replacing `choice_prob >= 0.80` with `none_prob < 0.50` eliminated `11` additional false review flags where Spotify returned multiple playable copies (single + album) of the same song and `Jev` split choice probability across identical copies.

### Four-Branch Ensemble Combination Rules (`_combine_rapidfuzz_and_systemone`)
Implemented in [`python/src/consensus_songs/matching/spotify.py`](../python/src/consensus_songs/matching/spotify.py):
1. **Joint Auto-Accept (`status = "accepted"`)**:
   - Requires `RapidFuzz >= 0.98`, `Jev` `accepted` (`same >= 0.85`, `exact >= 0.50`, `none < 0.50`), and **track or ISRC agreement** (`rf.track_id == jev.track_id` or `rf.isrc == jev.isrc`), preferring `explicit=True` if one side chose a clean copy of the same ISRC.
2. **Mutual Rejection (`status = "rejected"` -> `unmatched_on_spotify`)**:
   - Both `RapidFuzz` (`< 0.50`) and `Jev` (`choice == "none"` or `same < 0.50`) reject all candidates.
3. **`Jev` Rescue (`status = "review"`, `p <= 0.92`, `warning: "rapidfuzz_missed_jev_found"`)**:
   - `RapidFuzz` rejects (`< 0.50`), while `Jev` selects a candidate with `same >= 0.50` (surfaces cross-script titles like `Yodaka` -> `よだか` and review-blurb aliases like `Steve` -> `Suzanne Ciani` with `Jev`'s candidate pre-filled for human confirmation).
4. **Disagreement or Version Audit (`status = "review"`)**:
   - **Jev veto** (`RapidFuzz >= 0.50` while `Jev` rejects -> capped at `p <= 0.75`, `warning: "jev_rejected_candidate"`, e.g. `Boots on the Ground` vs. 1983 `Underground` or `Poliestireno - Dance Edit`).
   - **Different track/ISRC selected** (`rf.isrc != jev.isrc` -> capped at `p <= 0.92`, `warning: "jev_picked_different_track:<id>"`, e.g. solo `expectations` vs. Chappell Roan remix, or `Justice` single vs. soundtrack album).
   - **Same track, borderline score** (`0.50 <= RapidFuzz < 0.98` or `Jev` `exact < 0.50` / `0.50 <= same < 0.85` -> capped at `p <= 0.92`).
   - **Scraped-Spotify ISRC override check**: Runs after the ensemble; agreement boosts `accepted` to `>= 0.99`, while ISRC disagreement forces `status = "review"` (`p <= 0.85`, `reason: "+scraped_spotify_disagrees"`).

---

## 6. Prompt-Engineering Ablation: Single-Question `choice` vs. Three Parallel Questions

To test whether decomposing the prompt into three parallel questions (`best_candidate` + `is_same_song` + `is_exact_version`) actually improves accuracy—or whether a single well-phrased `choice` question (`cand_1`..`cand_k` + `none`) performs identically—we ran two single-question variants on `jev-1.14.0` (with full `4,000`-char review context):

1. **`1Q-Song` (Single-Question Song Match, run on all `1,086` queries)**:
   - Asks a single `choice` question (`match`): *"Do any of the Spotify candidates in spotify_candidates match target_song from a 2026 'Best Songs of the Year' critic list? Select the matching candidate, or select 'none' if no candidate matches..."* (accounting for translations, leading `'The'`, subtitles, classical prefixes, and explicit/playable preference).
2. **`1Q-Strict` (Single-Question Song + Exact Recording Version, run on the `74` benchmark + borderline/edition queries)**:
   - Folds version strictness into the single `choice` question: *"Do any of the Spotify candidates in spotify_candidates match both the song AND the exact recording version of target_song... Select 'none' if no candidate matches or if the only available candidates have an unrequested Live, Demo, Acoustic, Radio Mix, Dance Edit, Extended Mix, or guest-remix version difference..."*

### Quantitative Results

| Prompt Design (`jev-1.14.0`, `4,000`-char context) | Input Tokens (`1,086` queries) | Full-Run Cost | Track / ISRC Agreement vs. `3Q` (`1,086` queries) | 39-Row Benchmark Accuracy |
| :--- | :---: | :---: | :---: | :---: |
| **`3-Question` (`choice` + `same_song` + `exact_version`)** | `1,083,658` | `$0.0455` | Baseline | **`36 / 39` (`92.3%`)** *(`38/39` literal)* |
| **`1Q-Song` (Single `choice`: song match or `none`)** | `967,456` *(−10.7%)* | `$0.0406` *(−$0.0049)* | **`1,086 / 1,086` (`100.0%`)** *(`1,067` exact `cand_k`)* | **`36 / 39` (`92.3%`)** *(`38/39` literal)* |
| **`1Q-Strict` (Single `choice`: exact version or `none`)** | *(~970k equiv.)* | *(~$0.041 equiv.)* | Drops Live/Demo/Bonus tracks to `none` | `31 / 39` (`79.5%`) |

### Why `1Q-Song` Matches `3Q` 100% on Selection, Yet `3Q` Wins for Pipeline Triage

1. **Empirical confirmation of System One branch isolation (`1,086 / 1,086` agreement)**:
   - Across all `1,086` queries, `1Q-Song` selected the **exact same Spotify track/ISRC (or `none`)** as `3Q`'s `best_candidate` **100.0% of the time** (`mean |p_none(3Q) - p_none(1Q)| = 0.0133`). Because `/v1/systemone` evaluates sibling questions on causally isolated branches off the shared `state` prefix, adding `is_same_song` and `is_exact_version` does not perturb `best_candidate` and adds only **`+10.7%` input tokens** (`+$0.0049` across the entire year) since `state` is read once.
2. **The Single-Question Overload Dilemma on Edition Variants**:
   - Inspecting `1 - p(none)` across version variants reveals why one scalar `choice` distribution cannot simultaneously identify a song *and* flag version discrepancies:

   | Query (`target_song` -> Spotify Candidate) | `3Q` (`choice`, `same`, `exact`) | `1Q-Song` (`choice`, `1 - p_none`) | `1Q-Strict` (`choice`, `1 - p_none`) |
   | :--- | :--- | :--- | :--- |
   | `Trooper Salute — Yodaka` -> `よだか` *(true exact match)* | `cand_1` (`0.97`, `0.88`) | `cand_1` (`1.000`) | `cand_1` (`0.960`) |
   | `Steve — Steve Goes to a Party` -> `Suzanne Ciani` *(alias rescue)* | `cand_1` (`0.70`, `0.61`) | `cand_1` (`0.890`) | `none` (`0.490`) |
   | `Cameron Winter — It All Fell in the River` -> `Live at Carnegie Hall` | `cand_1` (`0.95`, **`0.28`**) | `cand_1` (**`0.960`**) | **`none`** (`0.420`) |
   | `Halsey — Afraid of the Dark` -> `Afraid of the Dark - Demo` | `cand_1` (`0.97`, **`0.16`**) | `cand_1` (**`0.950`**) | **`none`** (`0.340`) |
   | `Bruce Springsteen — Streets of Minneapolis` -> `Radio Mix` | `cand_1` (`0.95`, **`0.22`**) | `cand_1` (**`0.950`**) | **`none`** (`0.010`) |
   | `Madra Salach — The Man Who Seeks Pleasure` -> `Live from Ailfionn` | `cand_1` (`0.96`, **`0.05`**) | `cand_1` (`0.810`) | **`none`** (`0.040`) |
   | `Star Moles — Born Again` -> `Born Again - Bonus Track` | `cand_1` (`0.90`, **`0.19`**) | `cand_1` (`0.810`) | **`none`** (`0.210`) |

   - **`1Q-Song` failure mode (silent auto-accept)**: `1Q-Song` scores `1 - p(none) = 0.95–0.96` on *Cameron Winter (`Live`)*, *Halsey (`Demo`)*, and *Bruce Springsteen (`Radio Mix`)*—indistinguishable from ordinary studio tracks—so it cannot route Live/Demo/Radio Mix substitutions to `review_queue.csv`.
   - **`1Q-Strict` failure mode (discarding the candidate ID into `none`)**: Baking version strictness into the `choice` prompt drops benchmark accuracy from **`92.3%` -> `79.5%`** because the model chooses `"none"` on legitimate Live/Demo/Bonus-only 2026 releases, throwing away the matching Spotify track ID and lumping them in with "Not on Spotify".
3. **Minimal Two-Question Simplification (`best_candidate` + `is_exact_version`)**:
   - Across all `1,086` queries, `1 - p(none)` from `best_candidate` and `is_same_song` (`noul`) have **Pearson $r = 0.9506$** and **`99.8%` (`1,084 / 1,086`) binary agreement at `>= 0.50`** (`96.0%` at `>= 0.85`), indicating that `1 - p(none)` on a clean identification `choice` question already measures song-level match probability.
   - **Takeaway for System One prompt design (and Stage 3 YouTube/Apple Music hydration)**: Keep the `choice` question focused strictly on **entity identification** (so `"none"` means *"wrong song / missing"*), drop redundant song-existence `noul`s if desired, and attach orthogonal quality/policy checks (such as `is_exact_version` on Spotify or `is_official_music_video` vs. lyric/fan upload on YouTube) as parallel `noul` questions rather than overloading `"none"` with multiple rejection criteria.
