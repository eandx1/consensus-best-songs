"""Spotify search, ISRC canonicalization, scraped-ID cross-verification, and JSON disk cache."""

from __future__ import annotations

import itertools
import json
import os
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd
from rapidfuzz import fuzz
import spotipy
from spotipy.oauth2 import SpotifyClientCredentials

from consensus_songs.schema import ParsedEntry

from .systemone import SystemOneClient, SystemOneDecision
from .verifier import (
    MatchQuery,
    MatchVerifier,
    RapidFuzzMatchVerifier,
    TrackCandidate,
    VerificationResult,
)

_SINGLE_CHAR_ACRONYM_RE = re.compile(r"(?:[a-zA-Z]\.){2,}")
_BRACKETS_RE = re.compile(r"[\(\[].*?[\)\]]")
_STRIP_FEATURING_RE = re.compile(r"(?i)\b(?:feat|ft|featuring)\b.*")
_STRIP_ARTIST_COMBINERS_RE = re.compile(r"(?i)\s+(?:x|\+|w/)\s+")


def fix_single_character_acronyms(text: str) -> str:
    """Convert `'s.n.c.'` or `'R.E.M.'` to `'snc'` / `'REM'` for Spotify's tokenizer."""
    return _SINGLE_CHAR_ACRONYM_RE.sub(lambda m: m.group(0).replace(".", ""), text)


def oxford_comma_join(items: list[str]) -> str:
    """Format artist names into `'A'`, `'A & B'`, or `'A, B, & C'` (matching 2025 formatting)."""
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} & {items[1]}"
    return ", ".join(items[:-1]) + ", & " + items[-1]


def make_canonical_artist_from_spotify_item(spotify_item: dict[str, Any]) -> str:
    return oxford_comma_join([str(a["name"]) for a in spotify_item.get("artists", [])])


def _clean_query_part(text: str, keep_brackets: bool = False) -> str:
    text = (
        text.replace("’", "'")
        .replace("‘", "'")
        .replace("…", "...")
    )
    if not keep_brackets:
        text = _BRACKETS_RE.sub("", text)
    text = _STRIP_FEATURING_RE.sub("", text)
    text = _STRIP_ARTIST_COMBINERS_RE.sub(" ", text)
    text = fix_single_character_acronyms(text)
    text = re.sub(r"\s+", " ", text).strip()
    # Replace `" and "` because Spotify search treats lowercase `and` / `AND` as a boolean operator
    text = text.casefold().replace(" and ", " & ")
    text = (
        text.replace("f*ck", "fuck")
        .replace("p*ssy", "pussy")
        .replace("sh*t", "shit")
    )
    return text.strip()


def create_clean_spotify_query(
    artist: str,
    song: str,
    *,
    target_year: int = 2026,
    include_year_filter: bool = True,
    featuring: str | None = None,
) -> str:
    """Build a normalized Spotify search query string."""
    clean_artist = _clean_query_part(artist)
    clean_song = _clean_query_part(song)
    # If brackets stripped the entire title (e.g. `(Untitled)`), retain brackets
    if not clean_song:
        clean_song = _clean_query_part(song, keep_brackets=True)
    if featuring:
        clean_feat = _clean_query_part(featuring)
        if clean_feat and clean_feat not in clean_artist:
            clean_artist = f"{clean_artist} {clean_feat}".strip()

    base = f"{clean_artist} {clean_song}".strip()
    if include_year_filter:
        return f"year:{target_year - 1}-{target_year} {base}"
    return base


def item_to_candidate(item: dict[str, Any]) -> TrackCandidate:
    artists = tuple(str(a["name"]) for a in item.get("artists", []))
    isrc = (item.get("external_ids") or {}).get("isrc")
    release_date = (item.get("album") or {}).get("release_date")
    return TrackCandidate(
        platform="spotify",
        track_id=str(item["id"]),
        artist_names=artists,
        title=str(item["name"]),
        isrc=str(isrc) if isrc else None,
        release_date=str(release_date) if release_date else None,
        is_playable=bool(item.get("is_playable", True)),
        explicit=bool(item.get("explicit", False)),
        popularity=int(item.get("popularity", 0) or 0),
    )


class SpotifyCache:
    """Persistent atomic JSON disk cache for Spotify search queries and track ID lookups."""

    def __init__(self, cache_path: Path, autosave_every: int = 25) -> None:
        self.cache_path = cache_path
        self.autosave_every = autosave_every
        self._data: dict[str, dict[str, Any]] = {}
        self._dirty_writes = 0
        if cache_path.exists():
            self._data = json.loads(cache_path.read_text(encoding="utf-8"))

    def __len__(self) -> int:
        return len(self._data)

    def get(self, key: str) -> dict[str, Any] | None:
        return self._data.get(key)

    def put(self, key: str, payload: dict[str, Any]) -> None:
        if key not in self._data or self._data[key] != payload:
            self._data[key] = payload
            self._dirty_writes += 1
            if self.autosave_every > 0 and self._dirty_writes >= self.autosave_every:
                self.save()

    def save(self) -> None:
        if self._dirty_writes == 0 and self.cache_path.exists():
            return
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.cache_path.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps(self._data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        os.replace(tmp_path, self.cache_path)
        self._dirty_writes = 0


def build_spotify_client(env_path: Path | None = None) -> spotipy.Spotify:
    """Instantiate a Client-Credentials `spotipy.Spotify` client from environment / `.env`."""
    if env_path is not None and env_path.exists():
        from dotenv import load_dotenv

        load_dotenv(env_path)
    client_id = os.getenv("SPOTIPY_CLIENT_ID")
    client_secret = os.getenv("SPOTIPY_CLIENT_SECRET")
    if not client_id or not client_secret:
        raise RuntimeError(
            "Missing SPOTIPY_CLIENT_ID / SPOTIPY_CLIENT_SECRET in environment or .env"
        )
    auth_manager = SpotifyClientCredentials(client_id=client_id, client_secret=client_secret)
    return spotipy.Spotify(auth_manager=auth_manager, requests_timeout=15, retries=3)


def search_spotify_tracks(
    sp: spotipy.Spotify | None,
    query: str,
    cache: SpotifyCache,
    stats: Counter[str],
    *,
    limit: int = 5,
    market: str = "US",
) -> list[dict[str, Any]]:
    """Run a cached Spotify track search (`q=query`), caching empty responses as well."""
    if len(query) > 240:
        query = query[:240].rsplit(" ", 1)[0].strip() or query[:240]
    cache_key = f"search:{market}:{limit}:{query}"
    cached = cache.get(cache_key)
    # Backward compatibility if bare query key exists in cache
    if cached is None:
        cached = cache.get(query)
    if cached is not None:
        stats["search_cache_hits"] += 1
        return list((cached.get("tracks") or {}).get("items") or [])

    if sp is None:
        stats["search_offline_misses"] += 1
        return []

    stats["search_api_calls"] += 1
    raw = sp.search(q=query, type="track", market=market, limit=limit) or {
        "tracks": {"items": []}
    }
    items = list((raw.get("tracks") or {}).get("items") or [])
    cache.put(cache_key, {"tracks": {"items": items}})
    for item in items:
        if "id" in item:
            cache.put(f"id:{item['id']}", {"tracks": {"items": [item]}})
    return items


def lookup_spotify_track_by_id(
    sp: spotipy.Spotify | None,
    spotify_id: str,
    cache: SpotifyCache,
    stats: Counter[str],
    *,
    market: str = "US",
) -> dict[str, Any] | None:
    """Fetch a single Spotify track by its 22-char ID (using cache first)."""
    cache_key = f"id:{spotify_id}"
    cached = cache.get(cache_key)
    if cached is not None:
        stats["id_cache_hits"] += 1
        items = (cached.get("tracks") or {}).get("items") or []
        return items[0] if items else None

    if sp is None:
        stats["id_offline_misses"] += 1
        return None

    stats["id_api_calls"] += 1
    try:
        item = sp.track(spotify_id, market=market)
    except spotipy.exceptions.SpotifyException as exc:
        if exc.http_status in (400, 404):
            cache.put(cache_key, {"tracks": {"items": []}})
            return None
        raise
    if item and "id" in item:
        payload = {"tracks": {"items": [item]}}
        cache.put(cache_key, payload)
        if item["id"] != spotify_id:
            cache.put(f"id:{item['id']}", payload)
        return item

    cache.put(cache_key, {"tracks": {"items": []}})
    return None


@dataclass
class CanonicalResolution:
    """Resolved Stage 2 canonical identity and verification audit for one `ParsedEntry`."""

    source: str
    rank: int | float | None
    original_artist: str
    original_title: str
    original_featuring: str | None
    canonical_id: str
    canonical_artist: str
    canonical_title: str
    isrc: str | None = None
    spotify_id: str | None = None
    spotify_artist0_id: str | None = None
    spotify_artist0_name: str | None = None
    spotify_popularity: int = 0
    spotify_is_playable: bool = True
    spotify_explicit: bool = False
    release_date: str | None = None
    match_status: str = "unmatched"
    match_probability: float = 0.0
    match_reason: str = ""
    scraped_spotify_check: str | None = None
    is_manual_override: bool = False
    query_used: str = ""
    review_text: str | None = None
    review_url: str | None = None
    scraped_media: dict[str, str] = field(default_factory=dict)


def _load_manual_overrides(
    overrides_csv: Path | None,
) -> dict[tuple[str, str, str], dict[str, Any]]:
    """Load `(folded_source_or_empty, folded_original_artist, folded_original_title) -> row` manual overrides."""
    if overrides_csv is None or not overrides_csv.exists():
        return {}
    df = pd.read_csv(overrides_csv, encoding="utf-8")
    if df.empty:
        return {}
    title_col = "original_title" if "original_title" in df.columns else "original_name"
    name_out_col = "canonical_title" if "canonical_title" in df.columns else "canonical_name"

    lookup: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in df.to_dict(orient="records"):
        raw_src = row.get("source")
        src_key = str(raw_src).strip().casefold() if pd.notna(raw_src) and str(raw_src).strip() else ""
        orig_art = str(row.get("original_artist") or "").strip()
        orig_tit = str(row.get(title_col) or "").strip()
        if not orig_art or not orig_tit:
            continue
        row["_canonical_title"] = row.get(name_out_col)
        lookup[(src_key, orig_art.casefold(), orig_tit.casefold())] = row
    return lookup


def _select_best_candidate(
    items: list[dict[str, Any]],
    match_query: MatchQuery,
    verifier: MatchVerifier,
) -> tuple[dict[str, Any], VerificationResult] | None:
    best_pair: tuple[dict[str, Any], VerificationResult] | None = None
    best_sort_key: tuple[int, float, int, int, int] = (-1, -1.0, -1, -1, -1)

    status_rank = {"accepted": 2, "review": 1, "rejected": 0}
    for item in items:
        cand = item_to_candidate(item)
        res = verifier.verify_match(match_query, cand)
        sort_key = (
            status_rank[res.status],
            res.probability,
            1 if cand.is_playable else 0,
            1 if cand.explicit else 0,
            cand.popularity,
        )
        if sort_key > best_sort_key:
            best_sort_key = sort_key
            best_pair = (item, res)
    return best_pair


def _fallback_canonical_id(
    artist: str,
    title: str,
    spotify_id: str | None,
    scraped_media: dict[str, str],
) -> str:
    if spotify_id:
        return f"SPOTIFY:{spotify_id}"
    for key in ("bandcamp", "soundcloud", "apple_music", "other"):
        if key in scraped_media:
            return f"OTHER:{scraped_media[key]}"
    if "youtube" in scraped_media:
        return f"YT:{scraped_media['youtube']}"
    norm_artist = re.sub(r"\s+", " ", artist.strip())
    norm_title = re.sub(r"\s+", " ", title.strip())
    return f"NAME:{norm_artist} -- {norm_title}"


def _combine_rapidfuzz_and_systemone(
    rf_item: dict[str, Any] | None,
    rf_ver: VerificationResult | None,
    s1_dec: SystemOneDecision,
    pool_by_id: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any] | None, VerificationResult | None]:
    """Cross-check RapidFuzz (`>= 0.98`) and System One (`Jev`) decisions, routing any disagreement to `review`."""
    rf_active = rf_item is not None and rf_ver is not None and rf_ver.status != "rejected"
    s1_active = (
        s1_dec.selected_candidate is not None
        and s1_dec.verification.status != "rejected"
        and s1_dec.selected_candidate.track_id in pool_by_id
    )

    if not rf_active and not s1_active:
        return rf_item, rf_ver

    if rf_active and s1_active:
        assert rf_item is not None and rf_ver is not None and s1_dec.selected_candidate is not None
        rf_cand = item_to_candidate(rf_item)
        s1_cand = s1_dec.selected_candidate
        same_track = (rf_cand.track_id == s1_cand.track_id) or (
            bool(rf_cand.isrc) and rf_cand.isrc == s1_cand.isrc
        )
        if same_track and rf_ver.status == "accepted" and s1_dec.verification.status == "accepted":
            chosen_item = (
                pool_by_id[s1_cand.track_id]
                if (s1_cand.is_playable and s1_cand.explicit and not rf_cand.explicit)
                else rf_item
            )
            return chosen_item, VerificationResult(
                probability=round(max(rf_ver.probability, s1_dec.verification.probability), 4),
                status="accepted",
                reason=(
                    f"{rf_ver.reason}+jev_agreed("
                    f"same={s1_dec.same_song_probability:.2f},"
                    f"exact={s1_dec.exact_version_probability:.2f})"
                ),
                warnings=rf_ver.warnings,
            )

        extra_warnings = list(rf_ver.warnings)
        if not same_track:
            extra_warnings.append(f"jev_picked_different_track:{s1_cand.track_id}")
        for w in s1_dec.verification.warnings:
            if w not in extra_warnings:
                extra_warnings.append(w)
        tag = "jev_same_track" if same_track else "jev_diff_track"
        return rf_item, VerificationResult(
            probability=round(min(rf_ver.probability, 0.92), 4),
            status="review",
            reason=(
                f"{rf_ver.reason}+{tag}("
                f"same={s1_dec.same_song_probability:.2f},"
                f"exact={s1_dec.exact_version_probability:.2f})"
            ),
            warnings=tuple(extra_warnings),
        )

    if not rf_active and s1_active:
        assert s1_dec.selected_candidate is not None
        s1_item = pool_by_id[s1_dec.selected_candidate.track_id]
        return s1_item, VerificationResult(
            probability=round(min(s1_dec.verification.probability, 0.92), 4),
            status="review",
            reason=f"jev_rescued({s1_dec.verification.reason})",
            warnings=("rapidfuzz_missed_jev_found", *s1_dec.verification.warnings),
        )

    # rf_active and not s1_active: RapidFuzz proposed a candidate, Jev vetoed/rejected it
    assert rf_item is not None and rf_ver is not None
    return rf_item, VerificationResult(
        probability=round(min(rf_ver.probability, 0.75), 4),
        status="review",
        reason=f"{rf_ver.reason}+jev_rejected(same={s1_dec.same_song_probability:.2f})",
        warnings=(*rf_ver.warnings, "jev_rejected_candidate"),
    )


def canonicalize_entries(
    entries: list[ParsedEntry],
    *,
    cache: SpotifyCache,
    sp: spotipy.Spotify | None,
    target_year: int = 2026,
    verifier: MatchVerifier | None = None,
    systemone_client: SystemOneClient | None = None,
    systemone_offline_only: bool = False,
    manual_overrides_csv: Path | None = None,
    review_queue_csv: Path | None = None,
    source_media_preference: dict[str, int] | None = None,
) -> tuple[list[CanonicalResolution], Counter[str], pd.DataFrame]:
    """Resolve `ParsedEntry` records via Spotify text search, verify with RapidFuzz (+ optional Jev
    ensemble cross-check) and scraped Spotify IDs, unify canonical metadata by ISRC, and export
    borderline/discrepant items to `review_queue.csv`.
    """
    active_verifier = verifier or RapidFuzzMatchVerifier()
    overrides = _load_manual_overrides(manual_overrides_csv)
    stats: Counter[str] = Counter()

    # Pre-index first available review_text per `(artist, title, featuring)` for deterministic Jev prompts
    review_by_dedup: dict[tuple[str, str, str | None], str | None] = {}
    for e in entries:
        dk = (e.artist, e.title, e.featuring)
        if dk not in review_by_dedup or (review_by_dedup[dk] is None and e.review_text):
            review_by_dedup[dk] = e.review_text

    # Memoize text-search resolution per unique `(artist, title, featuring)` tuple
    memo_text_search: dict[
        tuple[str, str, str | None],
        tuple[dict[str, Any] | None, VerificationResult | None, str, SystemOneDecision | None],
    ] = {}
    resolutions: list[CanonicalResolution] = []
    review_rows: list[dict[str, Any]] = []

    try:
        for entry in entries:
            scoped_key = (entry.source.casefold(), entry.artist.casefold(), entry.title.casefold())
            global_key = ("", entry.artist.casefold(), entry.title.casefold())
            ov = overrides.get(scoped_key) or overrides.get(global_key)
            if ov is not None:
                stats["manual_overrides"] += 1
                sp_id = (
                    str(ov["spotify_id"]).strip()
                    if pd.notna(ov.get("spotify_id")) and str(ov.get("spotify_id")).strip()
                    else None
                )
                isrc = (
                    str(ov["isrc"]).strip()
                    if pd.notna(ov.get("isrc")) and str(ov.get("isrc")).strip()
                    else None
                )
                artist0_id = (
                    str(ov["spotify_artist0_id"]).strip()
                    if pd.notna(ov.get("spotify_artist0_id"))
                    else None
                )
                artist0_name = (
                    str(ov["spotify_artist0_name"]).strip()
                    if pd.notna(ov.get("spotify_artist0_name"))
                    else None
                )
                popularity = 100 if sp_id else 0
                explicit_flag = False
                release_date: str | None = None
                if sp_id:
                    item = lookup_spotify_track_by_id(sp, sp_id, cache, stats)
                    if item is not None:
                        cand = item_to_candidate(item)
                        isrc = isrc or cand.isrc
                        artist0_id = artist0_id or str(item["artists"][0]["id"])
                        artist0_name = artist0_name or str(item["artists"][0]["name"])
                        release_date = cand.release_date
                        explicit_flag = cand.explicit
                        popularity = cand.popularity or popularity

                can_artist = str(ov["canonical_artist"]).strip()
                can_title = str(ov["_canonical_title"]).strip()
                merged_media = dict(entry.scraped_media)
                if pd.notna(ov.get("youtube_id")) and str(ov.get("youtube_id")).strip():
                    merged_media["youtube"] = str(ov["youtube_id"]).strip()
                if pd.notna(ov.get("youtube_music_id")) and str(ov.get("youtube_music_id")).strip():
                    merged_media["youtube_music"] = str(ov["youtube_music_id"]).strip()
                if pd.notna(ov.get("bandcamp_url")) and str(ov.get("bandcamp_url")).strip():
                    merged_media["bandcamp"] = str(ov["bandcamp_url"]).strip()
                if pd.notna(ov.get("soundcloud_url")) and str(ov.get("soundcloud_url")).strip():
                    merged_media["soundcloud"] = str(ov["soundcloud_url"]).strip()
                if pd.notna(ov.get("other_url")) and str(ov.get("other_url")).strip():
                    raw_other = str(ov["other_url"]).strip()
                    lower_other = raw_other.casefold()
                    if "bandcamp.com" in lower_other:
                        merged_media["bandcamp"] = raw_other
                    elif "soundcloud.com" in lower_other:
                        merged_media["soundcloud"] = raw_other
                    elif "music.apple.com" in lower_other:
                        merged_media["apple_music"] = raw_other
                    else:
                        merged_media["other"] = raw_other

                can_id = isrc or _fallback_canonical_id(can_artist, can_title, sp_id, merged_media)
                resolutions.append(
                    CanonicalResolution(
                        source=entry.source,
                        rank=entry.rank,
                        original_artist=entry.artist,
                        original_title=entry.title,
                        original_featuring=entry.featuring,
                        canonical_id=can_id,
                        canonical_artist=can_artist,
                        canonical_title=can_title,
                        isrc=isrc,
                        spotify_id=sp_id,
                        spotify_artist0_id=artist0_id,
                        spotify_artist0_name=artist0_name,
                        spotify_popularity=popularity,
                        spotify_is_playable=True,
                        spotify_explicit=explicit_flag,
                        release_date=release_date,
                        match_status="manual_override",
                        match_probability=1.0,
                        match_reason="manual_override",
                        scraped_spotify_check=None,
                        is_manual_override=True,
                        query_used="manual_override",
                        review_text=entry.review_text,
                        review_url=entry.review_url,
                        scraped_media=merged_media,
                    )
                )
                continue

            # --- Primary Path: Canonical Text Search (+ Optional Jev Ensemble Cross-Check) ---
            dedup_key = (entry.artist, entry.title, entry.featuring)
            if dedup_key in memo_text_search:
                best_item, best_ver, query_used, s1_dec = memo_text_search[dedup_key]
            else:
                match_q = MatchQuery(
                    artist=entry.artist,
                    title=entry.title,
                    featuring=entry.featuring,
                    target_year=target_year,
                )
                # Attempt 1: Year-bounded clean query (`year:2025-2026 artist title`)
                q1 = create_clean_spotify_query(
                    entry.artist,
                    entry.title,
                    target_year=target_year,
                    include_year_filter=True,
                )
                items1 = search_spotify_tracks(sp, q1, cache, stats, limit=5)
                chosen = _select_best_candidate(items1, match_q, active_verifier)
                query_used = q1

                # Attempt 2: Include featuring artist in year-bounded query if Attempt 1 wasn't accepted
                if entry.featuring and (chosen is None or chosen[1].status != "accepted"):
                    q2 = create_clean_spotify_query(
                        entry.artist,
                        entry.title,
                        target_year=target_year,
                        include_year_filter=True,
                        featuring=entry.featuring,
                    )
                    if q2 != q1:
                        items2 = search_spotify_tracks(sp, q2, cache, stats, limit=5)
                        cand2 = _select_best_candidate(items2, match_q, active_verifier)
                        if cand2 is not None and (
                            chosen is None or cand2[1].probability > chosen[1].probability
                        ):
                            chosen = cand2
                            query_used = q2

                # Attempt 3: Unfiltered fallback (no `year:` filter) when year-bounded search didn't accept
                if chosen is None or chosen[1].status == "rejected":
                    q3 = create_clean_spotify_query(
                        entry.artist,
                        entry.title,
                        target_year=target_year,
                        include_year_filter=False,
                        featuring=entry.featuring,
                    )
                    items3 = search_spotify_tracks(sp, q3, cache, stats, limit=5)
                    cand3 = _select_best_candidate(items3, match_q, active_verifier)
                    if cand3 is not None and (
                        chosen is None or cand3[1].probability > chosen[1].probability
                    ):
                        chosen = cand3
                        query_used = q3

                rf_item = chosen[0] if chosen is not None else None
                rf_ver = chosen[1] if chosen is not None else None
                s1_dec = None

                if systemone_client is not None:
                    q_variants = [
                        q1,
                        create_clean_spotify_query(
                            entry.artist,
                            entry.title,
                            target_year=target_year,
                            include_year_filter=False,
                        ),
                    ]
                    if entry.featuring:
                        q_variants.append(
                            create_clean_spotify_query(
                                entry.artist,
                                entry.title,
                                target_year=target_year,
                                include_year_filter=True,
                                featuring=entry.featuring,
                            )
                        )
                        q_variants.append(
                            create_clean_spotify_query(
                                entry.artist,
                                entry.title,
                                target_year=target_year,
                                include_year_filter=False,
                                featuring=entry.featuring,
                            )
                        )
                    pool_by_id: dict[str, dict[str, Any]] = {}
                    pool_cands: list[TrackCandidate] = []
                    for q_str in q_variants:
                        cached_q = cache.get(f"search:US:5:{q_str}")
                        if cached_q is None:
                            continue
                        for it in (cached_q.get("tracks") or {}).get("items") or []:
                            tid = str(it.get("id") or "")
                            if not tid or tid in pool_by_id:
                                continue
                            pool_by_id[tid] = it
                            pool_cands.append(item_to_candidate(it))
                            if len(pool_cands) >= 6:
                                break
                        if len(pool_cands) >= 6:
                            break

                    s1_dec = systemone_client.evaluate_candidates(
                        match_q,
                        pool_cands,
                        review_text=review_by_dedup.get(dedup_key),
                        offline_only=systemone_offline_only,
                    )
                    stats["jev_cache_hits" if s1_dec.from_cache else "jev_api_calls"] += 1
                    best_item, best_ver = _combine_rapidfuzz_and_systemone(
                        rf_item, rf_ver, s1_dec, pool_by_id
                    )
                else:
                    best_item, best_ver = rf_item, rf_ver

                memo_text_search[dedup_key] = (best_item, best_ver, query_used, s1_dec)

            # --- Secondary Path: Cross-Verify Against `scraped_media["spotify"]` (Never Blindly Seed!) ---
            scraped_sp_id = entry.scraped_media.get("spotify")
            scraped_check: str | None = None
            final_item = best_item
            final_ver = best_ver

            if scraped_sp_id:
                scraped_item = lookup_spotify_track_by_id(sp, scraped_sp_id, cache, stats)
                if scraped_item is None:
                    scraped_check = f"scraped_id_not_found:{scraped_sp_id}"
                elif final_item is not None and final_ver is not None and final_ver.status != "rejected":
                    text_cand = item_to_candidate(final_item)
                    scraped_cand = item_to_candidate(scraped_item)
                    if (
                        text_cand.track_id == scraped_cand.track_id
                        or (text_cand.isrc and text_cand.isrc == scraped_cand.isrc)
                    ):
                        scraped_check = "verified_match"
                        stats["scraped_spotify_verified"] += 1
                        if (
                            scraped_cand.is_playable
                            and scraped_cand.explicit
                            and not text_cand.explicit
                        ):
                            final_item = scraped_item
                        final_ver = VerificationResult(
                            probability=max(final_ver.probability, 0.99),
                            status="accepted",
                            reason=f"{final_ver.reason}+scraped_spotify_verified",
                            warnings=final_ver.warnings,
                        )
                    else:
                        # Disagreement between text search and scraped Spotify link -> flag for review!
                        scraped_check = (
                            f"mismatch(text={text_cand.track_id}/{text_cand.isrc},"
                            f"scraped={scraped_cand.track_id}/{scraped_cand.isrc})"
                        )
                        stats["scraped_spotify_mismatch"] += 1
                        final_ver = VerificationResult(
                            probability=min(final_ver.probability, 0.85),
                            status="review",
                            reason=f"{final_ver.reason}+scraped_spotify_disagrees",
                            warnings=(*final_ver.warnings, scraped_check),
                        )
                else:
                    # Text search missed/rejected, but site provided an explicit Spotify track ID:
                    # verify the scraped track with `active_verifier` and route to review unless >= 0.95!
                    match_q = MatchQuery(
                        artist=entry.artist,
                        title=entry.title,
                        featuring=entry.featuring,
                        target_year=target_year,
                    )
                    scraped_cand = item_to_candidate(scraped_item)
                    scraped_ver = active_verifier.verify_match(match_q, scraped_cand)
                    scraped_check = f"text_missed_scraped_checked({scraped_ver.probability:.2f})"
                    if scraped_ver.status != "rejected":
                        final_item = scraped_item
                        # Force human review whenever text search missed and only scraped ID matched
                        final_ver = VerificationResult(
                            probability=min(scraped_ver.probability, 0.90),
                            status="review",
                            reason=f"recovered_via_scraped_spotify({scraped_ver.reason})",
                            warnings=(*scraped_ver.warnings, "text_search_missed"),
                        )

            if final_item is not None and final_ver is not None and final_ver.status != "rejected":
                cand = item_to_candidate(final_item)
                can_artist = make_canonical_artist_from_spotify_item(final_item)
                can_title = cand.title
                artist0 = final_item["artists"][0]
                can_id = cand.isrc or _fallback_canonical_id(
                    can_artist, can_title, cand.track_id, entry.scraped_media
                )
                stats[f"status_{final_ver.status}"] += 1

                if final_ver.status == "review":
                    jev_cand = s1_dec.selected_candidate if s1_dec else None
                    review_rows.append(
                        {
                            "issue": "borderline_or_discrepant_match",
                            "probability": final_ver.probability,
                            "reason": final_ver.reason,
                            "warnings": "; ".join(final_ver.warnings),
                            "scraped_spotify_check": scraped_check or "",
                            "source": entry.source,
                            "rank": entry.rank,
                            "original_artist": entry.artist,
                            "original_title": entry.title,
                            "original_featuring": entry.featuring or "",
                            "candidate_artist": can_artist,
                            "candidate_title": can_title,
                            "candidate_spotify_id": cand.track_id,
                            "candidate_isrc": cand.isrc or "",
                            "candidate_release_date": cand.release_date or "",
                            "jev_spotify_id": jev_cand.track_id if jev_cand else "",
                            "jev_title": jev_cand.title if jev_cand else "",
                            "jev_same_p": s1_dec.same_song_probability if s1_dec else "",
                            "jev_exact_p": s1_dec.exact_version_probability if s1_dec else "",
                            "query_used": query_used,
                        }
                    )

                resolutions.append(
                    CanonicalResolution(
                        source=entry.source,
                        rank=entry.rank,
                        original_artist=entry.artist,
                        original_title=entry.title,
                        original_featuring=entry.featuring,
                        canonical_id=can_id,
                        canonical_artist=can_artist,
                        canonical_title=can_title,
                        isrc=cand.isrc,
                        spotify_id=cand.track_id,
                        spotify_artist0_id=str(artist0["id"]),
                        spotify_artist0_name=str(artist0["name"]),
                        spotify_popularity=cand.popularity,
                        spotify_is_playable=cand.is_playable,
                        spotify_explicit=cand.explicit,
                        release_date=cand.release_date,
                        match_status=final_ver.status,
                        match_probability=final_ver.probability,
                        match_reason=final_ver.reason,
                        scraped_spotify_check=scraped_check,
                        is_manual_override=False,
                        query_used=query_used,
                        review_text=entry.review_text,
                        review_url=entry.review_url,
                        scraped_media=dict(entry.scraped_media),
                    )
                )
            else:
                # Unmatched on Spotify (e.g. Bandcamp/SoundCloud/YouTube exclusive)
                stats["status_unmatched"] += 1
                prob = final_ver.probability if final_ver is not None else 0.0
                reason = final_ver.reason if final_ver is not None else "no_spotify_results"
                cand_artist = (
                    make_canonical_artist_from_spotify_item(final_item)
                    if final_item is not None
                    else ""
                )
                cand_title = str(final_item["name"]) if final_item is not None else ""
                cand_id = str(final_item["id"]) if final_item is not None else ""

                jev_cand = s1_dec.selected_candidate if s1_dec else None
                review_rows.append(
                    {
                        "issue": "unmatched_on_spotify",
                        "probability": prob,
                        "reason": reason,
                        "warnings": "; ".join(final_ver.warnings) if final_ver else "",
                        "scraped_spotify_check": scraped_check or "",
                        "source": entry.source,
                        "rank": entry.rank,
                        "original_artist": entry.artist,
                        "original_title": entry.title,
                        "original_featuring": entry.featuring or "",
                        "candidate_artist": cand_artist,
                        "candidate_title": cand_title,
                        "candidate_spotify_id": cand_id,
                        "candidate_isrc": "",
                        "candidate_release_date": "",
                        "jev_spotify_id": jev_cand.track_id if jev_cand else "",
                        "jev_title": jev_cand.title if jev_cand else "",
                        "jev_same_p": s1_dec.same_song_probability if s1_dec else "",
                        "jev_exact_p": s1_dec.exact_version_probability if s1_dec else "",
                        "query_used": query_used,
                    }
                )

                can_id = _fallback_canonical_id(
                    entry.artist, entry.title, None, entry.scraped_media
                )
                resolutions.append(
                    CanonicalResolution(
                        source=entry.source,
                        rank=entry.rank,
                        original_artist=entry.artist,
                        original_title=entry.title,
                        original_featuring=entry.featuring,
                        canonical_id=can_id,
                        canonical_artist=entry.artist,
                        canonical_title=entry.title,
                        isrc=None,
                        spotify_id=None,
                        match_status="unmatched",
                        match_probability=prob,
                        match_reason=reason,
                        scraped_spotify_check=scraped_check,
                        is_manual_override=False,
                        query_used=query_used,
                        review_text=entry.review_text,
                        review_url=entry.review_url,
                        scraped_media=dict(entry.scraped_media),
                    )
                )
    finally:
        cache.save()
        if systemone_client is not None:
            systemone_client.cache.save()

    # --- Post-Pass 1: Unify canonical metadata across all citations sharing an ISRC ---
    by_isrc: dict[str, list[CanonicalResolution]] = defaultdict(list)
    for res in resolutions:
        if res.isrc:
            by_isrc[res.isrc].append(res)

    for isrc, group in by_isrc.items():
        # Prefer manual override -> playable -> explicit -> highest popularity -> earliest citation
        best = max(
            group,
            key=lambda r: (
                1 if (r.is_manual_override and r.spotify_id) else 0,
                1 if r.spotify_is_playable else 0,
                1 if r.spotify_explicit else 0,
                r.spotify_popularity,
            ),
        )
        for r in group:
            r.canonical_id = isrc
            r.spotify_id = best.spotify_id
            r.spotify_is_playable = best.spotify_is_playable
            r.spotify_explicit = best.spotify_explicit
            r.spotify_popularity = best.spotify_popularity
            r.canonical_artist = best.canonical_artist
            r.canonical_title = best.canonical_title
            r.spotify_artist0_id = best.spotify_artist0_id
            r.spotify_artist0_name = best.spotify_artist0_name
            r.release_date = best.release_date or r.release_date

    # --- Post-Pass 2: Group unmatched non-Spotify tracks that share normalized `(artist, title)` ---
    unmatched_by_key: dict[tuple[str, str], list[CanonicalResolution]] = defaultdict(list)
    for res in resolutions:
        if not res.isrc and not res.spotify_id:
            norm_key = (
                re.sub(r"[^a-z0-9@]+", " ", res.canonical_artist.casefold()).strip(),
                re.sub(r"[^a-z0-9]+", " ", res.canonical_title.casefold()).strip(),
            )
            unmatched_by_key[norm_key].append(res)

    prefs = source_media_preference or {}
    for group in unmatched_by_key.values():
        if len(group) <= 1:
            continue
        # Pick preferred canonical ID (manual override -> Bandcamp/SoundCloud -> YouTube -> NAME)
        ordered = sorted(
            group,
            key=lambda r: (
                0 if r.is_manual_override else 1,
                0 if r.canonical_id.startswith("OTHER:") else (1 if r.canonical_id.startswith("YT:") else 2),
                prefs.get(r.source, 999),
            ),
        )
        chosen = ordered[0]
        most_common_artist = Counter(r.canonical_artist for r in group).most_common(1)[0][0]
        most_common_title = Counter(r.canonical_title for r in group).most_common(1)[0][0]
        for r in group:
            r.canonical_id = chosen.canonical_id
            r.canonical_artist = most_common_artist
            r.canonical_title = most_common_title

    review_df = pd.DataFrame(review_rows)
    if not review_df.empty:
        # Deduplicate identical `(issue, original_artist, original_title, candidate_spotify_id)` rows,
        # aggregating citing sources so review_queue.csv stays concise for human inspection.
        review_df = (
            review_df.groupby(
                [
                    "issue",
                    "original_artist",
                    "original_title",
                    "original_featuring",
                    "candidate_artist",
                    "candidate_title",
                    "candidate_spotify_id",
                    "candidate_isrc",
                    "candidate_release_date",
                    "probability",
                    "reason",
                    "warnings",
                    "scraped_spotify_check",
                    "jev_spotify_id",
                    "jev_title",
                    "jev_same_p",
                    "jev_exact_p",
                    "query_used",
                ],
                as_index=False,
                dropna=False,
            )
            .agg(sources=("source", lambda s: ", ".join(dict.fromkeys(s))))
            .sort_values(["issue", "probability", "original_artist"], ascending=[True, True, True])
            .reset_index(drop=True)
        )

    if review_queue_csv is not None:
        review_queue_csv.parent.mkdir(parents=True, exist_ok=True)
        review_df.to_csv(review_queue_csv, index=False, encoding="utf-8")

    return resolutions, stats, review_df


def resolutions_to_dataframe(
    resolutions: list[CanonicalResolution],
    shadow_ranks: dict[str, float] | None = None,
) -> pd.DataFrame:
    """Convert Stage 2 `CanonicalResolution` records into a flat pandas DataFrame (`02_canonical`)."""
    shadows = shadow_ranks or {}
    rows: list[dict[str, Any]] = []
    for r in resolutions:
        uses_shadow = r.rank is None
        effective_rank: float | None = (
            float(r.rank) if r.rank is not None else shadows.get(r.source)
        )
        rows.append(
            {
                "canonical_id": r.canonical_id,
                "canonical_artist": r.canonical_artist,
                "canonical_title": r.canonical_title,
                "isrc": r.isrc,
                "spotify_id": r.spotify_id,
                "spotify_artist0_id": r.spotify_artist0_id,
                "spotify_artist0_name": r.spotify_artist0_name,
                "spotify_popularity": r.spotify_popularity,
                "spotify_is_playable": r.spotify_is_playable,
                "spotify_explicit": r.spotify_explicit,
                "release_date": r.release_date,
                "source": r.source,
                "rank": r.rank,
                "effective_rank": effective_rank,
                "uses_shadow_rank": uses_shadow,
                "original_artist": r.original_artist,
                "original_title": r.original_title,
                "original_featuring": r.original_featuring,
                "match_status": r.match_status,
                "match_probability": r.match_probability,
                "match_reason": r.match_reason,
                "scraped_spotify_check": r.scraped_spotify_check,
                "is_manual_override": r.is_manual_override,
                "query_used": r.query_used,
                "review_text": r.review_text,
                "review_url": r.review_url,
                "scraped_spotify_id": r.scraped_media.get("spotify"),
                "scraped_youtube_id": r.scraped_media.get("youtube"),
                "scraped_youtube_music_id": r.scraped_media.get("youtube_music"),
                "scraped_apple_music_url": r.scraped_media.get("apple_music"),
                "scraped_bandcamp_url": r.scraped_media.get("bandcamp"),
                "scraped_soundcloud_url": r.scraped_media.get("soundcloud"),
                "scraped_other_url": r.scraped_media.get("other"),
            }
        )
    df = pd.DataFrame(rows)
    if not df.empty:
        non_null_ranks = [v for v in df["rank"].tolist() if v is not None and not pd.isna(v)]
        if all(float(v).is_integer() for v in non_null_ranks):
            df["rank"] = df["rank"].astype("Int64")
        else:
            df["rank"] = df["rank"].astype("Float64")
    return df


_AUDIT_DANGER_WORDS = (
    "remix",
    "live",
    "demo",
    "acoustic",
    "instrumental",
    "pt.",
    "part",
    "reprise",
    "edit",
    "version",
    "tiny desk",
)


def _strip_accents(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch)
    )


def make_minimal_artist_key(artist: str) -> str:
    """High-recall primary artist key (accents/punctuation/articles/collaborators stripped)."""
    s = _strip_accents(str(artist)).casefold()
    s = re.split(r",|&|\band\b|\bx\b|\+|\bfeat\.?\b|\bft\.?\b|\bwith\b|/", s)[0]
    s = re.sub(r"^the\s+", "", s.strip())
    return re.sub(r"[^a-z0-9]+", "", s)


def make_minimal_title_key(title: str) -> str:
    """High-recall base title key (parentheticals, `- ...` suffixes, `feat.`, and punctuation stripped)."""
    s = _strip_accents(str(title)).casefold()
    s = re.sub(r"[\(\[].*?[\)\]]", "", s)
    s = re.split(r"\s+-\s+|\bfeat\.?\b|\bft\.?\b|\bfeaturing\b|\+", s)[0]
    s = re.sub(r"^the\s+", "", s.strip())
    return re.sub(r"[^a-z0-9]+", "", s)


def _artist_tokens(artist: str) -> set[str]:
    s = _strip_accents(str(artist)).casefold()
    return {
        tok
        for tok in re.split(r"[^a-z0-9]+", s)
        if len(tok) >= 2 and tok not in {"the", "and", "feat", "ft", "with", "featuring"}
    }


def audit_canonical_dataframe(
    canon_df: pd.DataFrame,
    manual_overrides_csv: Path | None = None,
) -> dict[str, pd.DataFrame]:
    """Run post-canonicalization deduplication and integrity checks on `02_canonical`:
    - `high_recall_splits`: distinct `canonical_id` pairs sharing minimal `(artist, title)` keys or high fuzzy similarity
    - `exact_canonical_collisions`: distinct `canonical_id`s sharing casefolded `(canonical_artist, canonical_title)`
    - `missed_overrides`: non-override rows fuzzy-matching an entry in `manual_overrides.csv`
    - `artist0_conflicts`: `spotify_artist0_id` shared across distinct lead artists or split across one lead artist
    - `overmerge_candidates`: multi-citation `canonical_id`s with low title similarity or mismatched edition modifiers
    """
    if canon_df.empty:
        empty = pd.DataFrame()
        return {
            "high_recall_splits": empty,
            "exact_canonical_collisions": empty,
            "missed_overrides": empty,
            "artist0_conflicts": empty,
            "overmerge_candidates": empty,
        }

    songs = canon_df.groupby("canonical_id", as_index=False).agg(
        canonical_artist=("canonical_artist", "first"),
        canonical_title=("canonical_title", "first"),
        isrc=("isrc", "first"),
        spotify_id=("spotify_id", "first"),
        spotify_artist0_id=("spotify_artist0_id", "first"),
        list_count=("source", "nunique"),
        sources=("source", lambda s: ", ".join(dict.fromkeys(s))),
    )
    songs["min_artist"] = songs["canonical_artist"].map(make_minimal_artist_key)
    songs["min_title"] = songs["canonical_title"].map(make_minimal_title_key)

    # 1. High-recall minimal-ID & fuzzy split-entity detection
    recs = songs.to_dict("records")
    for r in recs:
        r["_atok"] = _artist_tokens(r["canonical_artist"])

    split_rows: list[dict[str, Any]] = []
    for i in range(len(recs)):
        for j in range(i + 1, len(recs)):
            a, b = recs[i], recs[j]
            same_min_id = bool(
                a["min_artist"]
                and a["min_title"]
                and a["min_artist"] == b["min_artist"]
                and a["min_title"] == b["min_title"]
            )
            same_a0 = bool(
                pd.notna(a["spotify_artist0_id"])
                and a["spotify_artist0_id"]
                and a["spotify_artist0_id"] == b["spotify_artist0_id"]
            )
            art_overlap = bool(a["_atok"] & b["_atok"])
            art_sim = fuzz.token_sort_ratio(
                a["canonical_artist"].casefold(), b["canonical_artist"].casefold()
            )
            if not (same_min_id or same_a0 or art_overlap or art_sim > 85):
                continue

            min_title_sim = (
                fuzz.ratio(a["min_title"], b["min_title"])
                if (len(a["min_title"]) >= 3 and len(b["min_title"]) >= 3)
                else 0.0
            )
            full_title_set_sim = fuzz.token_set_ratio(
                a["canonical_title"].casefold(), b["canonical_title"].casefold()
            )
            if same_min_id or min_title_sim >= 85 or ((same_a0 or art_sim > 85) and full_title_set_sim > 82):
                split_rows.append(
                    {
                        "match_type": "exact_minimal_id" if same_min_id else "fuzzy_split",
                        "min_title_similarity": round(min_title_sim, 1),
                        "title_token_set_similarity": round(full_title_set_sim, 1),
                        "id_a": a["canonical_id"],
                        "artist_a": a["canonical_artist"],
                        "title_a": a["canonical_title"],
                        "lists_a": a["sources"],
                        "id_b": b["canonical_id"],
                        "artist_b": b["canonical_artist"],
                        "title_b": b["canonical_title"],
                        "lists_b": b["sources"],
                    }
                )
    high_recall_splits_df = pd.DataFrame(split_rows)

    # 2. Exact casefolded canonical name collisions
    cf_songs = songs.assign(
        _cf_art=songs["canonical_artist"].str.casefold().str.strip(),
        _cf_tit=songs["canonical_title"].str.casefold().str.strip(),
    )
    exact_collisions_df = cf_songs[
        cf_songs.duplicated(subset=["_cf_art", "_cf_tit"], keep=False)
    ].drop(columns=["_cf_art", "_cf_tit", "min_artist", "min_title"])

    # 3. Missed manual overrides check
    missed_rows: list[dict[str, Any]] = []
    if manual_overrides_csv is not None and manual_overrides_csv.exists():
        ov_df = pd.read_csv(manual_overrides_csv, keep_default_na=False)
        ov_records = ov_df.to_dict("records")
        non_ov = canon_df[~canon_df["is_manual_override"]]
        for _, r in non_ov.iterrows():
            sa = str(r["original_artist"]).casefold().strip()
            st = str(r["original_title"]).casefold().strip()
            for ov in ov_records:
                ov_src = str(ov.get("source", "")).casefold().strip()
                if ov_src and str(r["source"]).casefold().strip() != ov_src:
                    continue
                oa = str(ov.get("original_artist", "")).casefold().strip()
                ot = str(ov.get("original_title") or ov.get("original_name", "")).casefold().strip()
                if not oa or not ot:
                    continue
                if (fuzz.ratio(sa, oa) > 85 or make_minimal_artist_key(sa) == make_minimal_artist_key(oa)) and (
                    fuzz.ratio(st, ot) > 85 or make_minimal_title_key(st) == make_minimal_title_key(ot)
                ):
                    ov_cid = ov.get("isrc") or (
                        f"SPOTIFY:{ov['spotify_id']}" if ov.get("spotify_id") else ""
                    )
                    if r["canonical_id"] != ov_cid:
                        missed_rows.append(
                            {
                                "source": r["source"],
                                "original_artist": r["original_artist"],
                                "original_title": r["original_title"],
                                "resolved_id": r["canonical_id"],
                                "override_artist": ov.get("original_artist", ""),
                                "override_title": ov.get("original_title") or ov.get("original_name", ""),
                                "override_target": (
                                    ov_cid
                                    or ov.get("bandcamp_url")
                                    or ov.get("soundcloud_url")
                                    or ov.get("other_url", "")
                                ),
                            }
                        )
    missed_overrides_df = pd.DataFrame(missed_rows)

    # 4. `spotify_artist0_id` lead-artist conflicts
    sp_songs = songs[songs["spotify_artist0_id"].notna() & (songs["spotify_artist0_id"] != "")].copy()
    if not sp_songs.empty:
        sp_songs["lead_artist"] = sp_songs["canonical_artist"].map(
            lambda x: re.split(r", | & | feat\. ", str(x))[0].strip()
        )
        id_conf = sp_songs.groupby("spotify_artist0_id")["lead_artist"].transform("nunique") > 1
        name_conf = sp_songs.groupby("lead_artist")["spotify_artist0_id"].transform("nunique") > 1
        artist0_conflicts_df = sp_songs[id_conf | name_conf][
            ["canonical_id", "lead_artist", "spotify_artist0_id", "canonical_artist", "canonical_title"]
        ].sort_values(["lead_artist", "spotify_artist0_id"])
    else:
        artist0_conflicts_df = pd.DataFrame()

    # 5. Over-merge risk check
    overmerge_rows: list[dict[str, Any]] = []
    for cid, grp in canon_df.groupby("canonical_id"):
        unique_titles = list(dict.fromkeys(grp["original_title"]))
        unique_artists = list(dict.fromkeys(grp["original_artist"]))
        if len(unique_titles) < 2 and len(unique_artists) < 2:
            continue
        reasons: list[str] = []
        for t1, t2 in itertools.combinations(unique_titles, 2):
            sim = fuzz.ratio(t1.casefold(), t2.casefold())
            if sim < 80:
                reasons.append(f"low_title_sim({sim:.0f}%: {t1!r} vs {t2!r})")
            for word in _AUDIT_DANGER_WORDS:
                if (word in t1.casefold()) != (word in t2.casefold()):
                    reasons.append(f"modifier_mismatch({word!r}: {t1!r} vs {t2!r})")
        if reasons:
            overmerge_rows.append(
                {
                    "canonical_id": cid,
                    "canonical_artist": grp["canonical_artist"].iloc[0],
                    "canonical_title": grp["canonical_title"].iloc[0],
                    "original_artist_variants": " | ".join(unique_artists),
                    "original_title_variants": " | ".join(unique_titles),
                    "reasons": "; ".join(dict.fromkeys(reasons)),
                }
            )
    overmerge_df = pd.DataFrame(overmerge_rows)

    return {
        "high_recall_splits": high_recall_splits_df,
        "exact_canonical_collisions": exact_collisions_df,
        "missed_overrides": missed_overrides_df,
        "artist0_conflicts": artist0_conflicts_df,
        "overmerge_candidates": overmerge_df,
    }
