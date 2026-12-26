"""Unit tests for deterministic quote verification, inline-HTML normalization, and caching/retry."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from consensus_songs.matching.cache import JsonDiskCache
from consensus_songs.quotes import (
    AnthropicQuoteExtractor,
    extract_quotes_for_dataframe,
    make_extract_quote_prompt,
    make_quote_cache_key,
    verify_quote,
)


def test_verify_quote_direct_ellipsis_and_forward_order() -> None:
    review = (
        "Steeped in the most carnal of desires, “do what i say” stands as East London "
        "songwriter-producer kwn’s (pronounced kay-one) breakthrough single that grabbed "
        "the R&B world’s attention. — K. Fitzgerald"
    )
    ok = verify_quote(
        "Steeped in the most carnal of desires ... breakthrough single that grabbed the R&B world's attention",
        review,
    )
    assert ok["valid"] is True
    assert (
        ok["verified_quote"]
        == "Steeped in the most carnal of desires ... breakthrough single that grabbed the R&B world's attention"
    )
    # JSON serializability check (guards against 2025 `{set}` bug in `auto_fixed`)
    json.dumps(ok)

    # Dropping `(pronounced kay-one)` WITHOUT `" ... "` must fail
    missing_ellipsis = verify_quote(
        "kwn's breakthrough single that grabbed the R&B world's attention",
        review,
    )
    assert missing_ellipsis["valid"] is False

    # Reversing clause order (`B ... A`) must fail forward-order verification
    reversed_order = verify_quote(
        "grabbed the R&B world's attention ... Steeped in the most carnal of desires",
        review,
    )
    assert reversed_order["valid"] is False

    # Missing space before `...` (`clause A... clause B`) is auto-normalized to `" ... "`
    tight_dots = verify_quote(
        "Steeped in the most carnal of desires... grabbed the R&B world's attention",
        review,
    )
    assert tight_dots["valid"] is True
    assert (
        tight_dots["verified_quote"]
        == "Steeped in the most carnal of desires ... grabbed the R&B world's attention"
    )

    # Verbatim `...` inside song titles (e.g. Slayyyter `"DANCE..."`) stays intact!
    dance_rev = 'Slayyyter turns "DANCE..." into a sweat-drenched warehouse rave.'
    dance_ok = verify_quote('turns "DANCE..." into a sweat-drenched warehouse rave', dance_rev)
    assert dance_ok["valid"] is True
    assert dance_ok["verified_quote"] == 'turns "DANCE..." into a sweat-drenched warehouse rave'


def test_verify_quote_handles_2025_bs4_inline_tag_spacing_and_brackets() -> None:
    # 1. `choke enough 's end` + `[A]` and `[that]` bracket insertions (2025 Oklou failure)
    oklou_rev = (
        'A twisted acoustic lullaby, the song\'s image of a bird with a blade held to its feathers '
        "as an allegory for not stifling those we love in a relationship lingers long after "
        "choke enough 's end. —Hazel Cills, NPR"
    )
    oklou_ver = verify_quote(
        "[A] twisted acoustic lullaby ... [that] lingers long after choke enough's end",
        oklou_rev,
    )
    assert oklou_ver["valid"] is True
    assert (
        oklou_ver["verified_quote"]
        == "[A] twisted acoustic lullaby ... [that] lingers long after choke enough's end"
    )

    # 2. `Simz ’ unmatched` (2025 Little Simz failure)
    simz_rev = "A fearless exercise in autonomy, it’s a sleek, swaggering reminder of Simz ’ unmatched musical instinct."
    simz_ver = verify_quote("a sleek, swaggering reminder of Simz' unmatched musical instinct", simz_rev)
    assert simz_ver["valid"] is True

    # 3. `Janet Jackson -esque beat` + leading article swap (2025 Sabrina Carpenter failure)
    sabrina_rev = (
        "Pop’s reigning queen of innuendo sums up her M.O. on this effortlessly slinky funk bop, "
        "an extended come-on set to a sticky Janet Jackson -esque beat."
    )
    sabrina_ver = verify_quote(
        "an effortlessly slinky funk bop, an extended come-on set to a sticky Janet Jackson-esque beat",
        sabrina_rev,
    )
    assert sabrina_ver["valid"] is True
    assert sabrina_ver["verified_quote"] == (
        "effortlessly slinky funk bop, an extended come-on set to a sticky Janet Jackson-esque beat"
    )

    # 4. Wrapping existing words in `[Dan Bejar]` while dropping `"singer"` without `" ... "` still fails!
    destroyer_rev = (
        "But it stands out on Dan’s Boogie for how uncommonly direct it is, as singer Dan Bejar "
        "confronts the indignities of aging."
    )
    destroyer_bad = verify_quote(
        "uncommonly direct ... as [Dan Bejar] confronts the indignities of aging",
        destroyer_rev,
    )
    assert destroyer_bad["valid"] is False

    # Silent spell-fix (`blood-leavel` -> `blood-level`) still fails!
    lucius_rev = "hearing the blood-leavel harmony they continually pull off is a sweet treat."
    assert verify_quote("hearing the blood-level harmony they continually pull off", lucius_rev)["valid"] is False


def test_verify_quote_recovers_trailing_quote_punctuation_and_unwraps_outer_quotes() -> None:
    review = 'It feels like the best guitar anthem since Radiohead\'s "Black Star." Pure electricity.'
    ver = verify_quote('best guitar anthem since Radiohead\'s "Black Star"', review)
    assert ver["valid"] is True
    assert ver["verified_quote"] == 'best guitar anthem since Radiohead\'s "Black Star."'

    # Crash-free when closing quote doesn't exist in review
    no_close = verify_quote('best guitar anthem since "Unmatched', review)
    assert no_close["valid"] is False

    # Outer wrapping quotes around entire extracted clause are unwrapped automatically
    wrapped = verify_quote('"Pure electricity."', review)
    assert wrapped["valid"] is True
    assert wrapped["verified_quote"] == "Pure electricity."

    # Bare lowercase linking/auxiliary verb starts are cleaned up deterministically
    copula_rev = 'The track, "Where Is Gone?", is a haunting account of loss and nostalgia.'
    copula_ver = verify_quote("is a haunting account of loss and nostalgia", copula_rev)
    assert copula_ver["valid"] is True
    assert copula_ver["verified_quote"] == "a haunting account of loss and nostalgia"

    aux_rev = 'It is fitting that "Nicole Kidman" is buoyed by a chiptune soul sample.'
    aux_ver = verify_quote("is buoyed by a chiptune soul sample", aux_rev)
    assert aux_ver["valid"] is True
    assert aux_ver["verified_quote"] == "[It] is buoyed by a chiptune soul sample"

    # Capitalized standalone question starting with `Has` is left untouched
    q_rev = "Has total bliss ever sounded so compromised?"
    q_ver = verify_quote("Has total bliss ever sounded so compromised?", q_rev)
    assert q_ver["verified_quote"] == "Has total bliss ever sounded so compromised?"


def test_offline_extractor_retry_and_overrides(tmp_path: Path) -> None:
    cache = JsonDiskCache(tmp_path / "quotes_cache.json")
    artist = "kwn"
    title = "do what i say"
    review = (
        'Steeped in the most carnal of desires, "do what i say" stands as East London '
        "songwriter-producer kwn's (pronounced kay-one) breakthrough single that grabbed "
        "the R&B world's attention."
    )

    # Seed primary `medium` call with an invalid quote (dropped parenthetical without `...`)
    p_med = make_extract_quote_prompt(artist, title, review)
    k_med = make_quote_cache_key(
        provider="anthropic", model="claude-haiku-5-5", thinking_level="medium", prompt=p_med
    )
    cache.put(
        k_med,
        {
            "quote": "kwn's breakthrough single that grabbed the R&B world's attention",
            "is_usable": True,
            "issue": "none",
            "model_version": "claude-haiku-5-5",
            "thinking_level": "medium",
            "prompt_tokens": 600,
            "thoughts_tokens": 120,
            "candidates_tokens": 25,
            "total_tokens": 745,
            "elapsed_s": 0.8,
        },
    )

    # Seed `high` retry call with the corrected `" ... "` quote
    expected_feedback = (
        "Your previous attempt (\"kwn's breakthrough single that grabbed the R&B world's attention\") "
        "failed programmatic substring verification because these span(s) did not appear verbatim in "
        "the review: [\"kwn's breakthrough single that grabbed the R&B world's attention\"]. Please "
        "extract an EXACT character-for-character substring (using ' ... ' whenever skipping any "
        "middle words or parentheticals), or set is_usable=false if no clean verbatim quote exists."
    )
    p_retry = make_extract_quote_prompt(artist, title, review, retry_feedback=expected_feedback)
    k_retry = make_quote_cache_key(
        provider="anthropic", model="claude-haiku-5-5", thinking_level="high", prompt=p_retry
    )
    cache.put(
        k_retry,
        {
            "quote": "kwn's ... breakthrough single that grabbed the R&B world's attention",
            "is_usable": True,
            "issue": "none",
            "model_version": "claude-haiku-5-5",
            "thinking_level": "high",
            "prompt_tokens": 680,
            "thoughts_tokens": 310,
            "candidates_tokens": 26,
            "total_tokens": 1016,
            "elapsed_s": 1.4,
        },
    )

    extractor = AnthropicQuoteExtractor(cache=cache, offline_only=True)
    df = pd.DataFrame(
        [
            {
                "source": "Consequence",
                "canonical_id": "UK1232600001",
                "canonical_artist": artist,
                "canonical_title": title,
                "rank": 15,
                "effective_rank": 15.0,
                "uses_shadow_rank": False,
                "review_url": "https://consequence.net/list#15",
                "review_text": review,
            },
            {
                "source": "Gorilla vs. Bear",
                "canonical_id": "UK1232600001",
                "canonical_artist": artist,
                "canonical_title": title,
                "rank": 10,
                "effective_rank": 10.0,
                "uses_shadow_rank": False,
                "review_url": "https://gorillavsbear.net/songs",
                "review_text": None,
            },
        ]
    )

    out_df, stats = extract_quotes_for_dataframe(
        df,
        extractor=extractor,
        thinking_level="medium",
        retry_thinking_level="high",
    )
    assert stats["verify_failure_retries"] == 1
    assert stats["verified_usable_quotes"] == 1
    assert stats["no_review_text"] == 1
    assert (
        out_df.iloc[0]["quote"]
        == "kwn's ... breakthrough single that grabbed the R&B world's attention"
    )
    assert out_df.iloc[0]["thinking_level"] == "high"
    assert out_df.iloc[0]["prompt_tokens"] == 1280
    assert pd.isna(out_df.iloc[1]["quote"])

    # Verify manual quote override STILL enforces deterministic substring verification
    bad_ov = tmp_path / "quote_overrides.csv"
    bad_ov.write_text(
        "source,canonical_id,quote,notes\nConsequence,UK1232600001,totally fabricated quote,bad\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="failed substring verification"):
        extract_quotes_for_dataframe(df, extractor=extractor, quote_overrides_csv=bad_ov)


def test_verify_quote_rejects_all_brackets_and_handles_bracket_article_punct_and_casefold_drift() -> None:
    # 100%-bracketed hallucinations (including outer-quoted or ellipsis-joined) must be rejected
    assert verify_quote("[Completely fabricated quote]", "Actual review.")["valid"] is False
    assert verify_quote('"[Completely fabricated quote]"', "Actual review.")["valid"] is False
    assert verify_quote("[Fabricated] ... Actual review.", "Actual review.")["valid"] is False
    assert verify_quote("Actual review ... [Fabricated]", "Actual review.")["valid"] is False

    # Leading `[bracket]` + unverified leading article stripping
    art_bracket = verify_quote("[It is] a club anthem", "Pure club anthem.")
    assert art_bracket["valid"] is True
    assert art_bracket["verified_quote"] == "[It is] club anthem"

    # Trailing `[bracket]` + trailing quote punctuation recovery
    trail_bracket = verify_quote(
        '"Black Star" [track]',
        'It beats Radiohead\'s "Black Star." Pure electricity.',
    )
    assert trail_bracket["valid"] is True
    assert trail_bracket["verified_quote"] == '"Black Star." [track]'

    # Combined leading `[bracket]` + leading article + trailing quote punctuation + trailing `[bracket]`
    both_bracket = verify_quote('[It is] a "Black Star" [track]', 'Pure "Black Star."')
    assert both_bracket["valid"] is True
    assert both_bracket["verified_quote"] == '[It is] "Black Star." [track]'

    # Unicode `.casefold()` length-expanding characters (`ß` -> `ss`, `ﬁ` -> `fi`, `İ` -> `i\u0307`)
    eszet = verify_quote('große "Black Star"', 'Eine große "Black Star."')
    assert eszet["valid"] is True
    assert eszet["verified_quote"] == 'große "Black Star."'

    eszet_two_part = verify_quote(
        'große "Black Star" ... Pure electricity',
        'Eine große "Black Star." Pure electricity.',
    )
    assert eszet_two_part["valid"] is True
    assert eszet_two_part["verified_quote"] == 'große "Black Star." ... Pure electricity'


def test_extract_quotes_nan_uses_shadow_rank_and_multithreaded_stats(tmp_path: Path) -> None:
    cache = JsonDiskCache(tmp_path / "mt_quotes_cache.json")
    rows = []
    for i in range(16):
        rev = f"Track {i} delivers shimmering synth-pop euphoria on the dancefloor."
        title = "N/A" if i == 0 else f"Song {i}"
        prompt = make_extract_quote_prompt("Artist", title, rev)
        key = make_quote_cache_key(
            provider="anthropic",
            model="claude-haiku-5-5",
            thinking_level="low",
            prompt=prompt,
        )
        cache.put(
            key,
            {
                "quote": "shimmering synth-pop euphoria",
                "is_usable": True,
                "issue": "none",
                "model_version": "claude-haiku-5-5",
                "thinking_level": "low",
                "prompt_tokens": 100,
                "thoughts_tokens": 10,
                "candidates_tokens": 10,
                "total_tokens": 120,
                "elapsed_s": 0.1,
            },
        )
        rows.append(
            {
                "source": f"Source_{i}",
                "canonical_id": f"ISRC{i:08d}",
                "canonical_artist": "Artist",
                "canonical_title": title,
                "rank": None if i == 15 else i + 1,
                "effective_rank": 5.5 if i == 15 else float(i + 1),
                "uses_shadow_rank": float("nan"),
                "review_url": "https://example.com/list",
                "review_text": rev,
            }
        )

    extractor = AnthropicQuoteExtractor(cache=cache, offline_only=True)
    out_df, stats = extract_quotes_for_dataframe(
        pd.DataFrame(rows),
        extractor=extractor,
        thinking_level="low",
        max_workers=8,
    )
    assert stats["total_citations"] == 16
    assert stats["verified_usable_quotes"] == 16
    assert stats["cache_hits_claude-haiku-5-5"] == 16
    assert out_df.iloc[0]["canonical_title"] == "N/A"
    # NaN uses_shadow_rank on a ranked row must evaluate to False, and True only when rank is missing
    assert bool(out_df.iloc[0]["uses_shadow_rank"]) is False
    assert bool(out_df.iloc[15]["uses_shadow_rank"]) is True
