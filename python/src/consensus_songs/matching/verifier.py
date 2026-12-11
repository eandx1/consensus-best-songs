"""Pluggable match verification protocol and calibrated RapidFuzz implementation."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal, Protocol

from rapidfuzz import fuzz

VerificationStatus = Literal["accepted", "review", "rejected"]

# Semantic version descriptors whose presence on only one side indicates a distinct mix/recording.
_SEMANTIC_MODIFIERS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (word, re.compile(rf"\b{re.escape(word)}\b", re.IGNORECASE))
    for word in (
        "remix",
        "live",
        "demo",
        "acoustic",
        "instrumental",
        "karaoke",
        "sped up",
        "slowed",
        "a cappella",
        "acappella",
        "tiny desk",
        "reprise",
        "extended mix",
    )
)

_COVER_ARTIST_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pat, re.IGNORECASE)
    for pat in (
        r"\bkaraoke\b",
        r"\btribute\b",
        r"\b8[- ]?bit\b",
        r"\blullaby\b",
        r"\bpiano\s+guys\b",
        r"\bvitamin\s+string\b",
        r"\bmade\s+famous\s+by\b",
        r"\boriginally\s+performed\b",
    )
)

_FEAT_CLAUSE_RE = re.compile(
    r"\s*(?:\(\s*(?:feat\.?|ft\.?|featuring|with)\s+[^)]+\)"
    r"|\[\s*(?:feat\.?|ft\.?|featuring|with)\s+[^\]]+\]"
    r"|[-–—]\s*(?:feat\.?|ft\.?|featuring|with)\s+.+$"
    r"|\s+(?:feat\.?|ft\.?|featuring)\s+.+$)",
    re.IGNORECASE,
)

_REMASTER_CLAUSE_RE = re.compile(
    r"\s*(?:\(\s*(?:remastered|radio edit|single version|album version|explicit|clean)[^)]*\)"
    r"|[-–—]\s*(?:\d{4}\s+)?remaster(?:ed)?.*$)",
    re.IGNORECASE,
)

_ARTIST_SPLIT_RE = re.compile(
    r"\s*(?:,|&|\band\b|\bx\b|\+|\bw/|\bfeat\.?|\bft\.?|\bfeaturing\b|/)\s*",
    re.IGNORECASE,
)


def _fold_text(text: str) -> str:
    """Fold accents, normalize punctuation/censoring, and collapse to lowercase alphanumeric tokens."""
    text = (
        text.replace("’", "'")
        .replace("‘", "'")
        .replace("…", "...")
        .replace("$", "s")
        .replace("ø", "o")
        .replace("Ø", "O")
        .replace("æ", "ae")
        .replace("Æ", "AE")
    )
    lowered = (
        text.casefold()
        .replace("f*ck", "fuck")
        .replace("f**k", "fuck")
        .replace("sh*t", "shit")
        .replace("p*ssy", "pussy")
        .replace("b*tch", "bitch")
    )
    decomposed = unicodedata.normalize("NFKD", lowered)
    without_marks = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    # Preserve `@` for artists like `@` whose entire name is punctuation
    if without_marks.strip() == "@":
        return "@"
    # Collapse dotted initialisms/acronyms (`L.U.C.K.Y` / `L.U.C.K.Y.` -> `lucky`, `R.E.M.` -> `rem`)
    without_marks = re.sub(
        r"\b(?:[a-z0-9]\.){2,}[a-z0-9]?\.?",
        lambda m: m.group(0).replace(".", ""),
        without_marks,
    )
    cleaned = re.sub(r"[^a-z0-9]+", " ", without_marks).strip()
    return cleaned or without_marks.strip()


def _base_title(title: str) -> str:
    stripped = _FEAT_CLAUSE_RE.sub("", title)
    stripped = _REMASTER_CLAUSE_RE.sub("", stripped)
    # Also handle `Stateside + Bladee` collaboration suffix style
    if " + " in stripped:
        stripped = stripped.split(" + ", 1)[0]
    return _fold_text(stripped)


def _split_artist_tokens(artist: str, featuring: str | None = None) -> list[str]:
    combined = f"{artist}, {featuring}" if featuring else artist
    if combined.strip() == "@":
        return ["@"]
    parts = [p.strip() for p in _ARTIST_SPLIT_RE.split(combined) if p.strip()]
    folded = [_fold_text(p) for p in parts]
    return [f for f in folded if f]


@dataclass(frozen=True)
class MatchQuery:
    """Normalized publication citation identity to verify against a platform candidate."""

    artist: str
    title: str
    featuring: str | None = None
    target_year: int = 2026


@dataclass(frozen=True)
class TrackCandidate:
    """Platform track candidate (e.g. from Spotify, Apple Music, or YouTube Music)."""

    platform: str
    track_id: str
    artist_names: tuple[str, ...]
    title: str
    isrc: str | None = None
    release_date: str | None = None
    is_playable: bool = True
    explicit: bool = False
    popularity: int = 0


@dataclass(frozen=True)
class VerificationResult:
    """Calibrated match verification outcome (`accepted` >= 0.95, `review` 0.50..0.95, `rejected` < 0.50)."""

    probability: float
    status: VerificationStatus
    reason: str
    warnings: tuple[str, ...] = ()


class MatchVerifier(Protocol):
    """Pluggable protocol supporting RapidFuzz heuristics, TypeSafe Jev, or a Decisions/LLM API."""

    def verify_match(self, query: MatchQuery, candidate: TrackCandidate) -> VerificationResult: ...


class RapidFuzzMatchVerifier:
    """Calibrated deterministic scorer combining title, primary/co-artist, modifier, and year checks."""

    def __init__(
        self,
        accept_threshold: float = 0.98,
        review_threshold: float = 0.50,
    ) -> None:
        self.accept_threshold = accept_threshold
        self.review_threshold = review_threshold

    def verify_match(self, query: MatchQuery, candidate: TrackCandidate) -> VerificationResult:
        warnings: list[str] = []

        cand_artists_joined = ", ".join(candidate.artist_names)
        for pat in _COVER_ARTIST_PATTERNS:
            if pat.search(cand_artists_joined) and not pat.search(query.artist):
                return VerificationResult(
                    probability=0.05,
                    status="rejected",
                    reason="cover_or_karaoke_artist",
                    warnings=("Candidate artist appears to be a tribute/karaoke act",),
                )

        # 1. Title similarity (both full folded title and feature-stripped base title)
        q_title_full = _fold_text(query.title)
        c_title_full = _fold_text(candidate.title)
        q_title_base = _base_title(query.title)
        c_title_base = _base_title(candidate.title)

        if not q_title_base or not c_title_base:
            title_sim = 100.0 if q_title_full == c_title_full else 0.0
        else:
            title_sim = max(
                fuzz.ratio(q_title_full, c_title_full),
                fuzz.ratio(q_title_base, c_title_base),
                fuzz.token_sort_ratio(q_title_base, c_title_base),
            )
            # Handle prefix/subtitle expansions on Spotify such as `Song - From "..."` or `Untitled`
            if (
                len(q_title_base) >= 4
                and (
                    c_title_base.startswith(q_title_base + " ")
                    or q_title_base.startswith(c_title_base + " ")
                )
            ):
                title_sim = max(title_sim, 93.0)

        # 2. Artist similarity: compare query primary/co-artists against candidate artist list
        q_artists = _split_artist_tokens(query.artist, query.featuring)
        c_artists = [_fold_text(a) for a in candidate.artist_names if _fold_text(a)]
        q_artist_full = _fold_text(query.artist)
        c_artist_full = _fold_text(" ".join(candidate.artist_names))

        if q_artists == ["@"] or c_artists == ["@"]:
            artist_sim = 100.0 if q_artists == c_artists else 0.0
        elif not q_artists or not c_artists:
            artist_sim = 0.0
        else:
            # Best match for query's primary artist among candidate's billed artists
            primary_q = q_artists[0]
            best_primary = max(
                max(fuzz.ratio(primary_q, ca), fuzz.token_set_ratio(primary_q, ca))
                for ca in c_artists
            )
            # Also check full artist string match (handles bands like `Dolly Parton and the First Ladies...`)
            full_artist_score = max(
                fuzz.ratio(q_artist_full, c_artist_full),
                fuzz.token_set_ratio(q_artist_full, c_artist_full),
            )
            artist_sim = max(best_primary, full_artist_score)

        # 3. Semantic modifier guard (`remix`, `live`, `demo`, `acoustic`, etc.)
        modifier_mismatches: list[str] = []
        q_combined_lower = f"{query.title} {query.featuring or ''}".casefold()
        c_combined_lower = f"{candidate.title} {cand_artists_joined}".casefold()
        for mod_word, mod_re in _SEMANTIC_MODIFIERS:
            q_has = bool(mod_re.search(q_combined_lower))
            c_has = bool(mod_re.search(c_combined_lower))
            if q_has != c_has:
                # Exception: `Stateside (Remix)` by `PinkPantheress x Bladee` matching `Stateside + Bladee`
                if mod_word == "remix" and "+" in candidate.title and len(candidate.artist_names) > 1:
                    continue
                modifier_mismatches.append(mod_word)
                warnings.append(f"modifier_mismatch:{mod_word}")

        # 4. Release year check (allow target_year and target_year - 1 freely; flag older catalog hits)
        release_year: int | None = None
        if candidate.release_date and len(candidate.release_date) >= 4:
            yr_str = candidate.release_date[:4]
            if yr_str.isdigit():
                release_year = int(yr_str)
        year_penalty = 0.0
        if release_year is not None and release_year < query.target_year - 1:
            warnings.append(f"older_release_year:{release_year}")
            # Keep older catalog tracks (e.g. viral resurgences) in the review band [0.50, 0.95)
            year_penalty = 0.12 if release_year >= query.target_year - 3 else 0.18

        # 5. Calibrate combined probability in [0.0, 1.0]
        if artist_sim < 55.0 or title_sim < 50.0:
            prob = min(0.40, (0.5 * artist_sim + 0.5 * title_sim) / 250.0)
            return VerificationResult(
                probability=round(prob, 4),
                status="rejected",
                reason=f"low_similarity(artist={artist_sim:.0f},title={title_sim:.0f})",
                warnings=tuple(warnings),
            )

        raw_prob = (0.52 * (title_sim / 100.0)) + (0.48 * (artist_sim / 100.0))
        # Boost unambiguous near-exact matches (`Adéla` == `ADÉLA`, `DANCE…` == `DANCE...`)
        if title_sim >= 95.0 and artist_sim >= 95.0:
            raw_prob = max(raw_prob, 0.98)
        elif title_sim >= 92.0 and artist_sim >= 92.0:
            raw_prob = max(raw_prob, 0.955)

        if modifier_mismatches:
            # Cap below 0.95 so unexpected Live/Remix/Demo swaps always surface in review_queue.csv
            raw_prob = min(raw_prob - 0.15, 0.88)

        if year_penalty > 0.0:
            raw_prob = min(raw_prob - year_penalty, 0.89)

        prob = round(max(0.0, min(1.0, raw_prob)), 4)
        if prob >= self.accept_threshold:
            status: VerificationStatus = "accepted"
            reason = f"matched(artist={artist_sim:.0f},title={title_sim:.0f})"
        elif prob >= self.review_threshold:
            status = "review"
            reason = f"borderline(artist={artist_sim:.0f},title={title_sim:.0f})"
        else:
            status = "rejected"
            reason = f"rejected(artist={artist_sim:.0f},title={title_sim:.0f})"

        return VerificationResult(
            probability=prob,
            status=status,
            reason=reason,
            warnings=tuple(warnings),
        )
