"""Stage 4: Pluggable LLM review quote extraction and deterministic substring verification."""

from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import time
from typing import Any, Literal, Protocol

import anthropic
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
import pandas as pd
from pydantic import BaseModel, Field

from consensus_songs.matching.cache import JsonDiskCache

QuoteIssue = Literal[
    "none",
    "no_descriptive_content",
    "only_negative",
    "too_vague",
    "could_not_shorten",
]

ThinkingLevel = Literal["low", "medium", "high", "xhigh", "max", "default"]


class QuoteExtraction(BaseModel):
    """Structured LLM response for pull-quote extraction from a critic blurb."""

    quote: str = Field(
        description="The extracted verbatim pull-quote (or empty string if is_usable is false)."
    )
    is_usable: bool = Field(
        description="True if a worthwhile, verifiable quote describing the song was extracted."
    )
    issue: QuoteIssue = Field(
        description="Reason quote is unusable, or 'none' when is_usable is true."
    )


_SINGLE_QUOTE_CHARS = "’’’‘''ʼʻˈ`ʹʽʾʿ′"
_DOUBLE_QUOTE_CHARS = '""”“„‟«»❝❞〝〞＂'
_DASH_CHARS = "—–−‐‑‒"

# Collapses BS4 `get_text(" ")` spaces inserted between inline `<em>`/`<a>` tags and trailing
# punctuation, possessives, or common hyphenated suffixes (e.g. `choke enough 's`, `Simz ’`,
# `King -era`, `Janet Jackson -esque`, `album ,`), without touching `" ... "` ellipsis joins.
_SPACED_PUNCT_RE = re.compile(r"\s+([,;:!?]|\.(?!\.))")
_SPACED_POSSESSIVE_RE = re.compile(r"([A-Za-z0-9])\s+('[sS]\b|'(?=\s|$|[,.;:!?]))")
_SPACED_HYPHEN_SUFFIX_RE = re.compile(
    r"([A-Za-z0-9])\s+-(esque|era|ish|like|based|coded|style|inspired|adjacent|driven|tinged|infused|fueled|soaked|laden)\b",
    re.IGNORECASE,
)

_BRACKET_RE = re.compile(r"\s*\[[^\]]*\]\s*")
_LEADING_ARTICLE_RE = re.compile(r"^(?:a|an|the)\s+", re.IGNORECASE)
_ANY_ELLIPSIS_SPLIT_RE = re.compile(r"\s*(?:\.\.\.|…)\s*")
_BARE_COPULA_NP_RE = re.compile(r"^is\s+((?:a|an|the|all|maybe|simply)\b.+)$")
_BARE_SINGULAR_AUX_RE = re.compile(r"^((?:is|was|has|will)\s+.+)$")


def normalize_text_for_quote_check(text: str) -> str:
    """Normalize typography and inline-HTML spacing artifacts while preserving words and accents."""
    s = text.strip().replace("…", "...")
    for c in _SINGLE_QUOTE_CHARS:
        s = s.replace(c, "'")
    for c in _DOUBLE_QUOTE_CHARS:
        s = s.replace(c, '"')
    for c in _DASH_CHARS:
        s = s.replace(c, "-")
    s = " ".join(s.split())
    s = _SPACED_PUNCT_RE.sub(r"\1", s)
    s = _SPACED_POSSESSIVE_RE.sub(r"\1\2", s)
    s = _SPACED_HYPHEN_SUFFIX_RE.sub(r"\1-\2", s)
    return s


def tidy_display_quote(quote: str) -> str:
    """Clean incidental HTML space-before-punctuation artifacts in a verified display quote."""
    s = " ".join(quote.strip().split())
    s = re.sub(r"\s+…\s+", " ... ", s)
    s = _SPACED_PUNCT_RE.sub(r"\1", s)
    s = re.sub(r"([A-Za-z0-9])\s+(['’][sS]\b)", r"\1\2", s)
    s = _SPACED_HYPHEN_SUFFIX_RE.sub(r"\1-\2", s)
    return s


def extract_fixed_end_punctuation(
    normalized_part: str,
    normalized_review: str,
    *,
    start_pos: int = 0,
) -> tuple[str, int] | None:
    """Recover American-style punctuation inside a trailing quote (`"Black Star"` -> `"Black Star."`)."""
    rev_lower = normalized_review.casefold()
    part_lower = normalized_part.casefold()
    direct_pos = rev_lower.find(part_lower, start_pos)
    if direct_pos >= 0:
        return normalized_part, direct_pos + len(normalized_part)

    if not normalized_part.endswith(('"', "'")) or len(normalized_part) < 2:
        return None

    stem = normalized_part[:-1]
    closing_q = normalized_part[-1]
    pos = rev_lower.find(stem.casefold(), start_pos)
    if pos < 0:
        return None

    stem_end = pos + len(stem)
    # Only allow 1–2 trailing punctuation characters (`.`, `,`, `!`, `?`) before the closing quote
    close_pos = rev_lower.find(closing_q.casefold(), stem_end)
    if close_pos < 0 or (close_pos - stem_end) > 2:
        return None
    intervening = normalized_review[stem_end:close_pos]
    if any(ch not in ".,;!?" for ch in intervening):
        return None

    recovered = normalized_review[pos : close_pos + 1]
    return recovered, close_pos + 1


def _strip_wrapping_quotes_once(text: str) -> str | None:
    """If `text` is wrapped in a single balanced pair of outer quotes, return the inner string."""
    s = text.strip()
    if len(s) < 3:
        return None
    pairs = (('"', '"'), ("“", "”"), ("'", "'"), ("‘", "’"))
    for oq, cq in pairs:
        if s.startswith(oq) and s.endswith(cq):
            inner = s[len(oq) : len(s) - len(cq)].strip()
            # Do not strip if the opening quote closes mid-string (e.g. `"Stick" stands out among "hits"`)
            if oq == cq and oq in inner:
                return None
            if oq != cq and (cq in inner or oq in inner):
                return None
            return inner or None
    return None


def _verify_single_part(
    raw_part: str,
    review_normalized: str,
    *,
    search_start: int,
) -> tuple[str | None, int, dict[str, str] | None]:
    """Verify one `" ... "` segment against `review_normalized` starting at `search_start`."""
    p_clean = " ".join(_BRACKET_RE.sub(" ", raw_part).split())
    p_norm = normalize_text_for_quote_check(p_clean)
    if not p_norm:
        # Pure bracketed token (unusual, e.g. `[It]`) — nothing outside brackets to mismatch
        return raw_part, search_start, None

    rev_lower = review_normalized.casefold()

    # 1. Direct normalized substring match
    pos = rev_lower.find(p_norm.casefold(), search_start)
    if pos >= 0:
        return raw_part, pos + len(p_norm), None

    # 2. Unbracketed leading article (`a` / `an` / `the`) added by the model
    p_no_art = _LEADING_ARTICLE_RE.sub("", p_norm)
    if p_no_art and p_no_art != p_norm:
        pos_art = rev_lower.find(p_no_art.casefold(), search_start)
        if pos_art >= 0:
            raw_no_art = _LEADING_ARTICLE_RE.sub("", raw_part.strip())
            return (
                raw_no_art,
                pos_art + len(p_no_art),
                {
                    "original": raw_part,
                    "fix": "stripped_leading_article",
                    "fixed": raw_no_art,
                },
            )

    # 3. Trailing punctuation moved outside closing quote (`"Black Star"` -> `"Black Star."`)
    fixed_punct = extract_fixed_end_punctuation(p_norm, review_normalized, start_pos=search_start)
    if fixed_punct is not None:
        recovered_str, end_idx = fixed_punct
        # Preserve any `[bracket]` insertions in `raw_part` by appending the recovered ending
        rebuilt = raw_part.strip()[:-1] + recovered_str[len(p_norm) - 1 :]
        return (
            rebuilt,
            end_idx,
            {
                "original": raw_part,
                "fix": "recovered_trailing_quote_punctuation",
                "fixed": rebuilt,
            },
        )

    # 4. Leading article + trailing quote punctuation combined
    if p_no_art and p_no_art != p_norm:
        fixed_both = extract_fixed_end_punctuation(
            p_no_art, review_normalized, start_pos=search_start
        )
        if fixed_both is not None:
            recovered_both, end_idx = fixed_both
            raw_no_art = _LEADING_ARTICLE_RE.sub("", raw_part.strip())
            rebuilt_both = raw_no_art[:-1] + recovered_both[len(p_no_art) - 1 :]
            return (
                rebuilt_both,
                end_idx,
                {
                    "original": raw_part,
                    "fix": "stripped_article_and_recovered_quote_punctuation",
                    "fixed": rebuilt_both,
                },
            )

    return None, search_start, None


def _verify_quote_inner(quote: str, review_normalized: str) -> dict[str, Any]:
    normalized_join_quote = re.sub(r"\s+…\s+", " ... ", quote.strip())
    raw_parts = [p.strip() for p in normalized_join_quote.split(" ... ") if p.strip()]

    missing: list[str] = []
    auto_fixed: list[dict[str, str]] = []
    debug: list[dict[str, str]] = []
    final_parts: list[str] = []
    search_start = 0

    for part in raw_parts:
        matched_part, next_pos, fix_info = _verify_single_part(
            part, review_normalized, search_start=search_start
        )
        if matched_part is not None:
            final_parts.append(tidy_display_quote(matched_part))
            search_start = next_pos
            if fix_info is not None:
                auto_fixed.append(fix_info)
            continue

        # Fallback: if model wrote `clause A... clause B` without a space before `...`, split on `...`
        if ("..." in part or "…" in part) and len(_ANY_ELLIPSIS_SPLIT_RE.split(part)) > 1:
            sub_parts = [sp.strip() for sp in _ANY_ELLIPSIS_SPLIT_RE.split(part) if sp.strip()]
            sub_matched: list[str] = []
            sub_pos = search_start
            all_ok = True
            for sp in sub_parts:
                m_sp, sub_pos, _ = _verify_single_part(
                    sp, review_normalized, search_start=sub_pos
                )
                if m_sp is None:
                    all_ok = False
                    break
                sub_matched.append(tidy_display_quote(m_sp))
            if all_ok and sub_matched:
                rejoined = " ... ".join(sub_matched)
                final_parts.extend(sub_matched)
                search_start = sub_pos
                auto_fixed.append(
                    {
                        "original": part,
                        "fix": "normalized_ellipsis_spacing",
                        "fixed": rejoined,
                    }
                )
                continue

        p_clean = " ".join(_BRACKET_RE.sub(" ", part).split())
        debug.append(
            {
                "part_repr": part,
                "part_normalized": normalize_text_for_quote_check(p_clean),
            }
        )
        missing.append(part)

    valid = len(missing) == 0 and len(final_parts) > 0
    verified_quote = " ... ".join(final_parts) if valid else None
    if valid and verified_quote is not None:
        m_copula = _BARE_COPULA_NP_RE.match(verified_quote)
        if m_copula:
            trimmed = m_copula.group(1)
            auto_fixed.append(
                {
                    "original": verified_quote,
                    "fix": "stripped_leading_copula",
                    "fixed": trimmed,
                }
            )
            verified_quote = trimmed
        else:
            m_aux = _BARE_SINGULAR_AUX_RE.match(verified_quote)
            if m_aux:
                prefixed = f"[It] {m_aux.group(1)}"
                auto_fixed.append(
                    {
                        "original": verified_quote,
                        "fix": "prefixed_subject_bracket",
                        "fixed": prefixed,
                    }
                )
                verified_quote = prefixed

    result: dict[str, Any] = {
        "valid": valid,
        "verified_quote": verified_quote,
        "parts": raw_parts,
        "missing": missing,
        "auto_fixed": auto_fixed,
        "debug": debug if debug else None,
        "review_normalized": review_normalized,
    }
    if valid and (auto_fixed or verified_quote != quote.strip()):
        result["fixed"] = verified_quote
    return result


def verify_quote(quote: str | None, review: str) -> dict[str, Any]:
    """Deterministically verify that `quote` is a forward-order normalized substring of `review`."""
    review_normalized = normalize_text_for_quote_check(review)
    if not quote or not quote.strip():
        return {
            "valid": True,
            "verified_quote": None,
            "parts": [],
            "missing": [],
            "auto_fixed": [],
            "debug": None,
            "review_normalized": review_normalized,
        }

    primary = _verify_quote_inner(quote, review_normalized)
    if primary["valid"]:
        return primary

    # If the model wrapped the entire quote in outer quotation marks not present in the review,
    # test unwrapping one outer layer.
    unwrapped = _strip_wrapping_quotes_once(quote)
    if unwrapped is not None:
        retry = _verify_quote_inner(unwrapped, review_normalized)
        if retry["valid"]:
            retry["auto_fixed"].insert(
                0,
                {
                    "original": quote.strip(),
                    "fix": "stripped_outer_wrapping_quotes",
                    "fixed": retry["verified_quote"],
                },
            )
            retry["fixed"] = retry["verified_quote"]
            return retry

    return primary


def make_extract_quote_prompt(
    artist: str,
    title: str,
    review: str,
    *,
    retry_feedback: str | None = None,
) -> str:
    """Build the 2026 editorial pull-quote extraction prompt for `(artist, title, review)`."""
    base = f"""You are an expert music editor extracting a short, vivid pull-quote from a critic's blurb about "{title}" by {artist}.

Goal:
- Extract one punchy phrase or single short sentence (ideally 35-140 characters, max ~180 characters) that captures what makes the song sound or feel notable.
- Do NOT wrap your entire extracted quote in outer quotation marks.
- If the entire review is already a single punchy 3-8 word critical line, you may extract it verbatim.

Extraction techniques (in order of preference):
1. Direct verbatim substring (strongly preferred): Pull an intact clause or short sentence straight from the review.
2. Ellipsis join (" ... "): Use " ... " (with spaces around the three dots) to join at most two non-adjacent verbatim spans in forward order when skipping a mid-sentence parenthetical or side clause makes the quote much tighter. Never drop even a single middle word or parenthetical without " ... ".
3. Minimal [brackets]: Use [brackets] ONLY for 1-2 words of grammatical glue replacing an omitted pronoun/article or adjusting capitalization at a mid-sentence cut (e.g., "[A] club anthem", "[The track] hits hard"). Never put words from the review inside [brackets] while deleting adjacent words, because text inside [brackets] is stripped during programmatic substring verification.

Strict rules:
- Every span outside [brackets] (split on " ... ") MUST appear word-for-word and character-for-character in the review in forward order. Never paraphrase, reorder clauses, or silently fix typos in the review.
- Never include trailing critic bylines (e.g., "— Jane Doe") or list metadata.
- Multi-song blurbs: Some blurbs discuss 2-3 songs by {artist} together. Only extract a quote that describes "{title}" specifically or {artist}'s craft across the cited songs. If the blurb's musical praise applies only to a different song, set is_usable=false and issue="no_descriptive_content".
- When no worthwhile music-descriptive quote can be extracted cleanly, return quote="" and is_usable=false with issue set to:
  - "no_descriptive_content": Purely biographical/chart/news trivia, bare song lyrics with no critical angle, or only describes a different song
  - "only_negative": Purely dismissive/critical with no positive or evocative musical description
  - "too_vague": Generic praise ("great song", "a must-listen") with no musical or emotional substance
  - "could_not_shorten": Good commentary, but too tangled to extract cleanly without heavy rewriting

Examples:

Target song: "Stick" by Jim Legxacy
Review: "Stick" stands out among the two-minute wonders on the 25-year-old U.K. rapper-producer's third project — a brisk, ambitious survey of trap, Afrobeats, R&B, rock, and boom bap. With utility player Joe Stanley in tow, Jim surveys tough times sweetly.
Output: {{"quote": "surveys tough times sweetly", "is_usable": true, "issue": "none"}}

Target song: "do what i say" by kwn
Review: Steeped in the most carnal of desires, "do what i say" stands as East London songwriter-producer kwn's (pronounced kay-one) breakthrough single that grabbed the R&B world's attention. — K. Fitzgerald
Output: {{"quote": "Steeped in the most carnal of desires ... grabbed the R&B world's attention", "is_usable": true, "issue": "none"}}

Target song: "Rush" by Troye Sivan
Review: It hits like a storm gale, distilling '90s rave energy and smouldering dance-pop lyricism into a young, fun banger.
Output: {{"quote": "[It] hits like a storm gale, distilling '90s rave energy and smouldering dance-pop lyricism", "is_usable": true, "issue": "none"}}

Target song: "The Cure" by Olivia Rodrigo
Review: "Expectations" rides a jagged Pixies bassline into arena catharsis, while "The Cure" pivots into shimmering synth-pop euphoria.
Output: {{"quote": "shimmering synth-pop euphoria", "is_usable": true, "issue": "none"}}

Target song: "Tour Intro" by Jane Doe
Review: The singer announced the album on Instagram last week and will tour North America this fall. Tickets go on sale Friday.
Output: {{"quote": "", "is_usable": false, "issue": "no_descriptive_content"}}

Target song: "Cluttered" by John Doe
Review: The production is muddy and the lyrics feel phoned in—a disappointing follow-up that never graduates beyond gimmick status.
Output: {{"quote": "", "is_usable": false, "issue": "only_negative"}}

Target song: "{title}" by {artist}
Review text:
{review}"""
    if retry_feedback:
        base += f"\n\nIMPORTANT RETRY NOTE:\n{retry_feedback}"
    return base


def make_quote_cache_key(
    *,
    provider: str = "gemini",
    model: str,
    thinking_level: ThinkingLevel,
    prompt: str,
) -> str:
    digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    return f"{provider}:{model}:think={thinking_level}:sha256={digest}"


class QuoteExtractor(Protocol):
    """Protocol implemented by pluggable LLM quote extractors (Gemini, Anthropic, etc.)."""

    cache: JsonDiskCache
    model: str

    def extract_and_verify(
        self,
        *,
        artist: str,
        title: str,
        review: str,
        thinking_level: ThinkingLevel = "low",
        retry_on_verify_failure: bool = True,
        retry_thinking_level: ThinkingLevel = "medium",
        stats: Counter[str] | None = None,
    ) -> QuoteCallResult: ...


@dataclass(frozen=True)
class QuoteCallResult:
    """Raw + verified result of a single quote extraction call."""

    extracted_quote: str
    is_usable: bool
    issue: QuoteIssue
    verified_quote: str | None
    verification_valid: bool
    auto_fixed: list[dict[str, str]]
    missing_parts: list[str]
    quote_error: str | None
    model: str
    thinking_level: ThinkingLevel
    prompt_tokens: int
    thoughts_tokens: int
    candidates_tokens: int
    total_tokens: int
    elapsed_s: float
    from_cache: bool


class GeminiQuoteExtractor:
    """Thread-safe Gemini quote extractor with persistent `JsonDiskCache` and retry support."""

    def __init__(
        self,
        *,
        cache: JsonDiskCache,
        api_key: str | None = None,
        model: str = "gemini-4-hydrogen",
        vertexai: bool | None = None,
        max_retries: int = 5,
        offline_only: bool = False,
    ) -> None:
        self.cache = cache
        self.model = model
        self.max_retries = max_retries
        self.offline_only = offline_only
        resolved_key = api_key or os.environ.get("GEMINI_API_KEY")
        use_vertex = (
            vertexai
            if vertexai is not None
            else os.environ.get("GOOGLE_GENAI_USE_VERTEXAI", "").strip().lower() in ("1", "true", "yes")
        )
        self._client: genai.Client | None = (
            None
            if offline_only
            else genai.Client(vertexai=use_vertex, api_key=resolved_key)
        )

    def _call_once(
        self,
        *,
        prompt: str,
        thinking_level: ThinkingLevel,
        stats: Counter[str] | None = None,
    ) -> tuple[dict[str, Any], bool]:
        cache_key = make_quote_cache_key(
            provider="gemini",
            model=self.model,
            thinking_level=thinking_level,
            prompt=prompt,
        )
        cached = self.cache.get(cache_key)
        if isinstance(cached, dict) and "is_usable" in cached:
            if stats is not None:
                stats[f"cache_hits_{thinking_level}"] += 1
            return cached, True

        if self.offline_only or self._client is None:
            raise RuntimeError(f"Offline cache miss for key {cache_key}")

        backoff = 2.0
        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            t0 = time.perf_counter()
            try:
                if stats is not None:
                    stats[f"api_calls_{thinking_level}"] += 1
                resp = self._client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=QuoteExtraction,
                        thinking_config=types.ThinkingConfig(thinking_level=thinking_level),
                        temperature=0.1,
                    ),
                )
                elapsed = round(time.perf_counter() - t0, 3)
                parsed = QuoteExtraction.model_validate_json(resp.text or "{}")
                usage = resp.usage_metadata
                payload = {
                    "quote": parsed.quote.strip(),
                    "is_usable": bool(parsed.is_usable),
                    "issue": parsed.issue,
                    "model_version": resp.model_version or self.model,
                    "thinking_level": thinking_level,
                    "prompt_tokens": int((usage.prompt_token_count if usage else 0) or 0),
                    "thoughts_tokens": int((usage.thoughts_token_count if usage else 0) or 0),
                    "candidates_tokens": int((usage.candidates_token_count if usage else 0) or 0),
                    "total_tokens": int((usage.total_token_count if usage else 0) or 0),
                    "elapsed_s": elapsed,
                }
                self.cache.put(cache_key, payload)
                return payload, False
            except genai_errors.APIError as err:
                last_err = err
                code = getattr(err, "code", None)
                msg = str(err)
                # Do not burn retries when a hard daily quota cap (RPD) is exhausted
                if code == 429 and ("per day limit exceeded" in msg.lower() or "perday" in msg.lower()):
                    raise
                if code in (429, 500, 502, 503, 504) and attempt + 1 < self.max_retries:
                    if stats is not None:
                        stats["api_retries"] += 1
                    m_delay = re.search(r"retry in (\d+(?:\.\d+)?)s", msg, re.IGNORECASE)
                    wait_s = (float(m_delay.group(1)) + 1.5) if m_delay else backoff
                    time.sleep(min(wait_s, 65.0))
                    backoff = min(backoff * 2.0, 45.0)
                    continue
                raise
            except Exception as err:
                last_err = err
                if attempt + 1 < self.max_retries:
                    if stats is not None:
                        stats["api_retries"] += 1
                    time.sleep(backoff)
                    backoff = min(backoff * 2.0, 30.0)
                    continue
                raise
        raise RuntimeError(f"Exhausted retries calling {self.model}: {last_err}")

    def extract_and_verify(
        self,
        *,
        artist: str,
        title: str,
        review: str,
        thinking_level: ThinkingLevel = "low",
        retry_on_verify_failure: bool = True,
        retry_thinking_level: ThinkingLevel = "medium",
        stats: Counter[str] | None = None,
    ) -> QuoteCallResult:
        """Extract a quote and verify it deterministically, optionally retrying once on mismatch."""
        prompt = make_extract_quote_prompt(artist, title, review)
        raw, from_cache = self._call_once(
            prompt=prompt,
            thinking_level=thinking_level,
            stats=stats,
        )

        res = _evaluate_quote_payload(
            raw,
            default_model=self.model,
            review=review,
            thinking_level=thinking_level,
            from_cache=from_cache,
        )
        if res.verification_valid or not retry_on_verify_failure:
            return res

        # Deterministic verification failed on an `is_usable=True` quote -> retry once with feedback!
        if stats is not None:
            stats["verify_failure_retries"] += 1
        feedback = (
            f"Your previous attempt ({res.extracted_quote!r}) failed programmatic substring "
            f"verification because these span(s) did not appear verbatim in the review: "
            f"{res.missing_parts!r}. Please extract an EXACT character-for-character substring "
            f"(using ' ... ' whenever skipping any middle words or parentheticals), or set "
            f"is_usable=false if no clean verbatim quote exists."
        )
        retry_prompt = make_extract_quote_prompt(
            artist, title, review, retry_feedback=feedback
        )
        raw2, from_cache2 = self._call_once(
            prompt=retry_prompt,
            thinking_level=retry_thinking_level,
            stats=stats,
        )
        res2 = _evaluate_quote_payload(
            raw2,
            default_model=self.model,
            review=review,
            thinking_level=retry_thinking_level,
            from_cache=from_cache and from_cache2,
        )
        # Accumulate token usage across primary + retry call for accurate cost accounting
        return QuoteCallResult(
            extracted_quote=res2.extracted_quote,
            is_usable=res2.is_usable,
            issue=res2.issue,
            verified_quote=res2.verified_quote,
            verification_valid=res2.verification_valid,
            auto_fixed=res2.auto_fixed,
            missing_parts=res2.missing_parts,
            quote_error=res2.quote_error,
            model=res2.model,
            thinking_level=res2.thinking_level,
            prompt_tokens=res.prompt_tokens + res2.prompt_tokens,
            thoughts_tokens=res.thoughts_tokens + res2.thoughts_tokens,
            candidates_tokens=res.candidates_tokens + res2.candidates_tokens,
            total_tokens=res.total_tokens + res2.total_tokens,
            elapsed_s=round(res.elapsed_s + res2.elapsed_s, 3),
            from_cache=res2.from_cache,
        )

def _evaluate_quote_payload(
    raw: dict[str, Any],
    *,
    default_model: str,
    review: str,
    thinking_level: ThinkingLevel,
    from_cache: bool,
) -> QuoteCallResult:
    extracted = str(raw.get("quote") or "").strip()
    is_usable = bool(raw.get("is_usable"))
    issue: QuoteIssue = raw.get("issue") or "none"

    if not is_usable or not extracted:
        effective_issue = issue if issue != "none" else "no_descriptive_content"
        return QuoteCallResult(
            extracted_quote="",
            is_usable=False,
            issue=effective_issue,
            verified_quote=None,
            verification_valid=True,
            auto_fixed=[],
            missing_parts=[],
            quote_error=f"Not usable: {effective_issue}",
            model=str(raw.get("model_version") or default_model),
            thinking_level=thinking_level,
            prompt_tokens=int(raw.get("prompt_tokens") or 0),
            thoughts_tokens=int(raw.get("thoughts_tokens") or 0),
            candidates_tokens=int(raw.get("candidates_tokens") or 0),
            total_tokens=int(raw.get("total_tokens") or 0),
            elapsed_s=float(raw.get("elapsed_s") or 0.0),
            from_cache=from_cache,
        )

    ver = verify_quote(extracted, review)
    if not ver["valid"]:
        return QuoteCallResult(
            extracted_quote=extracted,
            is_usable=True,
            issue=issue,
            verified_quote=None,
            verification_valid=False,
            auto_fixed=ver["auto_fixed"],
            missing_parts=ver["missing"],
            quote_error=f"Failed verification: {extracted}",
            model=str(raw.get("model_version") or default_model),
            thinking_level=thinking_level,
            prompt_tokens=int(raw.get("prompt_tokens") or 0),
            thoughts_tokens=int(raw.get("thoughts_tokens") or 0),
            candidates_tokens=int(raw.get("candidates_tokens") or 0),
            total_tokens=int(raw.get("total_tokens") or 0),
            elapsed_s=float(raw.get("elapsed_s") or 0.0),
            from_cache=from_cache,
        )

    return QuoteCallResult(
        extracted_quote=extracted,
        is_usable=True,
        issue="none",
        verified_quote=ver["verified_quote"],
        verification_valid=True,
        auto_fixed=ver["auto_fixed"],
        missing_parts=[],
        quote_error=None,
        model=str(raw.get("model_version") or default_model),
        thinking_level=thinking_level,
        prompt_tokens=int(raw.get("prompt_tokens") or 0),
        thoughts_tokens=int(raw.get("thoughts_tokens") or 0),
        candidates_tokens=int(raw.get("candidates_tokens") or 0),
        total_tokens=int(raw.get("total_tokens") or 0),
        elapsed_s=float(raw.get("elapsed_s") or 0.0),
        from_cache=from_cache,
    )


class AnthropicQuoteExtractor:
    """Thread-safe Anthropic Claude quote extractor (e.g. `claude-haiku-5-5`) with `JsonDiskCache`."""

    def __init__(
        self,
        *,
        cache: JsonDiskCache,
        api_key: str | None = None,
        model: str = "claude-haiku-5-5",
        max_tokens: int = 4096,
        max_retries: int = 5,
        offline_only: bool = False,
    ) -> None:
        self.cache = cache
        self.model = model
        self.max_tokens = max_tokens
        self.max_retries = max_retries
        self.offline_only = offline_only
        resolved_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        self._client: anthropic.Anthropic | None = (
            None
            if offline_only
            else anthropic.Anthropic(api_key=resolved_key, max_retries=2)
        )

    def _call_once(
        self,
        *,
        prompt: str,
        thinking_level: ThinkingLevel = "default",
        stats: Counter[str] | None = None,
    ) -> tuple[dict[str, Any], bool]:
        cache_key = make_quote_cache_key(
            provider="anthropic",
            model=self.model,
            thinking_level=thinking_level,
            prompt=prompt,
        )
        cached = self.cache.get(cache_key)
        if isinstance(cached, dict) and "is_usable" in cached:
            if stats is not None:
                stats[f"cache_hits_{self.model}"] += 1
            return cached, True

        if self.offline_only or self._client is None:
            raise RuntimeError(f"Offline cache miss for key {cache_key}")

        backoff = 2.0
        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            t0 = time.perf_counter()
            try:
                if stats is not None:
                    stats[f"api_calls_{self.model}"] += 1
                parse_kwargs: dict[str, Any] = {
                    "model": self.model,
                    "max_tokens": self.max_tokens,
                    "output_format": QuoteExtraction,
                    "messages": [{"role": "user", "content": prompt}],
                }
                if thinking_level in ("low", "medium", "high", "xhigh", "max"):
                    parse_kwargs["output_config"] = {"effort": thinking_level}
                resp = self._client.messages.parse(**parse_kwargs)
                elapsed = round(time.perf_counter() - t0, 3)
                parsed = resp.parsed_output
                if parsed is None:
                    raise RuntimeError(f"Anthropic returned None parsed_output for {self.model}")
                usage = resp.usage
                in_tok = int(getattr(usage, "input_tokens", 0) or 0)
                out_tok = int(getattr(usage, "output_tokens", 0) or 0)
                details = getattr(usage, "output_tokens_details", None)
                think_tok = int(getattr(details, "thinking_tokens", 0) or 0) if details else 0
                cand_tok = max(0, out_tok - think_tok)
                payload = {
                    "quote": parsed.quote.strip(),
                    "is_usable": bool(parsed.is_usable),
                    "issue": parsed.issue,
                    "model_version": resp.model or self.model,
                    "thinking_level": thinking_level,
                    "max_tokens": self.max_tokens,
                    "prompt_tokens": in_tok,
                    "thoughts_tokens": think_tok,
                    "candidates_tokens": cand_tok,
                    "total_tokens": in_tok + out_tok,
                    "elapsed_s": elapsed,
                }
                self.cache.put(cache_key, payload)
                return payload, False
            except (anthropic.RateLimitError, anthropic.InternalServerError) as err:
                last_err = err
                if attempt + 1 < self.max_retries:
                    if stats is not None:
                        stats["api_retries"] += 1
                    time.sleep(backoff)
                    backoff = min(backoff * 2.0, 45.0)
                    continue
                raise
            except Exception as err:
                last_err = err
                if attempt + 1 < self.max_retries:
                    if stats is not None:
                        stats["api_retries"] += 1
                    time.sleep(backoff)
                    backoff = min(backoff * 2.0, 30.0)
                    continue
                raise
        raise RuntimeError(f"Exhausted retries calling {self.model}: {last_err}")

    def extract_and_verify(
        self,
        *,
        artist: str,
        title: str,
        review: str,
        thinking_level: ThinkingLevel = "default",
        retry_on_verify_failure: bool = True,
        retry_thinking_level: ThinkingLevel = "default",
        stats: Counter[str] | None = None,
    ) -> QuoteCallResult:
        prompt = make_extract_quote_prompt(artist, title, review)
        raw, from_cache = self._call_once(
            prompt=prompt,
            thinking_level=thinking_level,
            stats=stats,
        )
        res = _evaluate_quote_payload(
            raw,
            default_model=self.model,
            review=review,
            thinking_level=thinking_level,
            from_cache=from_cache,
        )
        if res.verification_valid or not retry_on_verify_failure:
            return res

        if stats is not None:
            stats["verify_failure_retries"] += 1
        feedback = (
            f"Your previous attempt ({res.extracted_quote!r}) failed programmatic substring "
            f"verification because these span(s) did not appear verbatim in the review: "
            f"{res.missing_parts!r}. Please extract an EXACT character-for-character substring "
            f"(using ' ... ' whenever skipping any middle words or parentheticals), or set "
            f"is_usable=false if no clean verbatim quote exists."
        )
        retry_prompt = make_extract_quote_prompt(
            artist, title, review, retry_feedback=feedback
        )
        raw2, from_cache2 = self._call_once(
            prompt=retry_prompt,
            thinking_level=retry_thinking_level,
            stats=stats,
        )
        res2 = _evaluate_quote_payload(
            raw2,
            default_model=self.model,
            review=review,
            thinking_level=retry_thinking_level,
            from_cache=from_cache and from_cache2,
        )
        return QuoteCallResult(
            extracted_quote=res2.extracted_quote,
            is_usable=res2.is_usable,
            issue=res2.issue,
            verified_quote=res2.verified_quote,
            verification_valid=res2.verification_valid,
            auto_fixed=res2.auto_fixed,
            missing_parts=res2.missing_parts,
            quote_error=res2.quote_error,
            model=res2.model,
            thinking_level=res2.thinking_level,
            prompt_tokens=res.prompt_tokens + res2.prompt_tokens,
            thoughts_tokens=res.thoughts_tokens + res2.thoughts_tokens,
            candidates_tokens=res.candidates_tokens + res2.candidates_tokens,
            total_tokens=res.total_tokens + res2.total_tokens,
            elapsed_s=round(res.elapsed_s + res2.elapsed_s, 3),
            from_cache=res2.from_cache,
        )


def load_quote_overrides(
    overrides_csv: Path | None,
) -> dict[tuple[str, str], dict[str, str]]:
    """Load optional `(folded_source, canonical_id) -> override_row` manual quote overrides."""
    if overrides_csv is None or not overrides_csv.exists():
        return {}
    out: dict[tuple[str, str], dict[str, str]] = {}
    with overrides_csv.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            src = (row.get("source") or "").strip().casefold()
            cid = (row.get("canonical_id") or "").strip()
            if src and cid:
                out[(src, cid)] = {k: (v or "").strip() for k, v in row.items() if k}
    return out


def extract_quotes_for_dataframe(
    canonical_df: pd.DataFrame,
    *,
    extractor: QuoteExtractor,
    thinking_level: ThinkingLevel = "low",
    retry_on_verify_failure: bool = True,
    retry_thinking_level: ThinkingLevel = "medium",
    quote_overrides_csv: Path | None = None,
    max_workers: int = 12,
) -> tuple[pd.DataFrame, Counter[str]]:
    """Run quote extraction + deterministic verification across all citations in `canonical_df`."""
    stats: Counter[str] = Counter()
    overrides = load_quote_overrides(quote_overrides_csv)

    records = canonical_df.to_dict(orient="records")
    stats["total_citations"] = len(records)

    results_by_idx: dict[int, dict[str, Any]] = {}
    work_items: list[tuple[int, dict[str, Any]]] = []

    for idx, row in enumerate(records):
        src = str(row.get("source") or "")
        cid = str(row.get("canonical_id") or "")
        artist = str(row.get("canonical_artist") or "")
        title = str(row.get("canonical_title") or "")
        raw_rev = row.get("review_text")
        rev = str(raw_rev).strip() if pd.notna(raw_rev) and str(raw_rev).strip() else ""

        ov = overrides.get((src.casefold(), cid))
        if ov is not None:
            ov_quote = ov.get("quote", "")
            if ov_quote.casefold() == "none" or not ov_quote:
                stats["override_skip"] += 1
                results_by_idx[idx] = {
                    "quote": None,
                    "extracted_quote": "",
                    "is_usable": False,
                    "issue": "no_descriptive_content",
                    "quote_verified": True,
                    "quote_auto_fixed": None,
                    "quote_error": "Override: none",
                    "quote_model": "manual_override",
                    "thinking_level": None,
                    "prompt_tokens": 0,
                    "thoughts_tokens": 0,
                    "candidates_tokens": 0,
                }
                continue
            ver_ov = verify_quote(ov_quote, rev) if rev else {"valid": False, "verified_quote": None}
            if not ver_ov["valid"]:
                raise ValueError(
                    f"Manual quote override for ({src!r}, {cid!r}) failed substring verification: {ov_quote!r}"
                )
            stats["override_quote"] += 1
            results_by_idx[idx] = {
                "quote": ver_ov["verified_quote"],
                "extracted_quote": ov_quote,
                "is_usable": True,
                "issue": "none",
                "quote_verified": True,
                "quote_auto_fixed": (
                    "; ".join(f["fix"] for f in ver_ov["auto_fixed"])
                    if ver_ov.get("auto_fixed")
                    else None
                ),
                "quote_error": None,
                "quote_model": "manual_override",
                "thinking_level": None,
                "prompt_tokens": 0,
                "thoughts_tokens": 0,
                "candidates_tokens": 0,
            }
            continue

        if not rev:
            stats["no_review_text"] += 1
            results_by_idx[idx] = {
                "quote": None,
                "extracted_quote": None,
                "is_usable": False,
                "issue": None,
                "quote_verified": True,
                "quote_auto_fixed": None,
                "quote_error": "No review_text",
                "quote_model": None,
                "thinking_level": None,
                "prompt_tokens": 0,
                "thoughts_tokens": 0,
                "candidates_tokens": 0,
            }
            continue

        work_items.append((idx, {"artist": artist, "title": title, "review": rev}))

    stats["citations_with_review_text"] = len(work_items)

    def _worker(item: tuple[int, dict[str, Any]]) -> tuple[int, QuoteCallResult]:
        i, info = item
        res = extractor.extract_and_verify(
            artist=info["artist"],
            title=info["title"],
            review=info["review"],
            thinking_level=thinking_level,
            retry_on_verify_failure=retry_on_verify_failure,
            retry_thinking_level=retry_thinking_level,
            stats=stats,
        )
        return i, res

    if work_items:
        try:
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                futures = [pool.submit(_worker, item) for item in work_items]
                for fut in as_completed(futures):
                    i, res = fut.result()
                    if res.verified_quote:
                        stats["verified_usable_quotes"] += 1
                    elif not res.is_usable:
                        stats[f"unusable_{res.issue}"] += 1
                    else:
                        stats["failed_verification"] += 1
                    if res.auto_fixed:
                        stats["auto_fixed_quotes"] += 1

                    results_by_idx[i] = {
                        "quote": res.verified_quote,
                        "extracted_quote": res.extracted_quote or None,
                        "is_usable": res.is_usable,
                        "issue": res.issue,
                        "quote_verified": res.verification_valid,
                        "quote_auto_fixed": (
                            "; ".join(f["fix"] for f in res.auto_fixed) if res.auto_fixed else None
                        ),
                        "quote_error": res.quote_error,
                        "quote_model": res.model,
                        "thinking_level": res.thinking_level,
                        "prompt_tokens": res.prompt_tokens,
                        "thoughts_tokens": res.thoughts_tokens,
                        "candidates_tokens": res.candidates_tokens,
                    }
        finally:
            extractor.cache.save()
    else:
        extractor.cache.save()

    out_rows: list[dict[str, Any]] = []
    for idx, row in enumerate(records):
        qinfo = results_by_idx[idx]
        out_rows.append(
            {
                "source": row.get("source"),
                "canonical_id": row.get("canonical_id"),
                "canonical_artist": row.get("canonical_artist"),
                "canonical_title": row.get("canonical_title"),
                "rank": row.get("rank"),
                "effective_rank": row.get("effective_rank"),
                "uses_shadow_rank": bool(row.get("uses_shadow_rank", row.get("rank") is None)),
                "review_url": row.get("review_url"),
                "review_text": row.get("review_text"),
                **qinfo,
            }
        )

    out_df = pd.DataFrame(out_rows)
    if not out_df.empty and "rank" in out_df.columns:
        out_df["rank"] = out_df["rank"].astype("Int64")
    return out_df, stats
