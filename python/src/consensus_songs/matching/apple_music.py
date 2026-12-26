"""Apple Music Catalog API batch ISRC lookup, keyword fallback search, and Jev cross-verification."""

from __future__ import annotations

import json
import os
import re
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import jwt

from .cache import JsonDiskCache
from .genres import format_apple_music_genres
from .systemone import SystemOneClient, abbreviate_review_text
from .verifier import (
    MatchQuery,
    RapidFuzzMatchVerifier,
    TrackCandidate,
)

APPLE_MUSIC_API_BASE = "https://api.music.apple.com/v1/catalog"

_APPLE_SONG_ID_PATH_RE = re.compile(r"/song/(?:[^/]+/)?(\d+)")
_FEAT_STRIP_RE = re.compile(
    r"\s*(?:\(\s*(?:feat\.?|ft\.?|featuring|with)\s+[^)]+\)"
    r"|\[\s*(?:feat\.?|ft\.?|featuring|with)\s+[^\]]+\]"
    r"|[-–—]\s*(?:feat\.?|ft\.?|featuring|with)\s+.+$)",
    re.IGNORECASE,
)
_COMPILATION_ALBUM_RE = re.compile(
    r"\b(?:greatest\s+hits|now\s+that'?s\s+what\s+i\s+call|best\s+of|anthology|workout|party\s+hits)\b",
    re.IGNORECASE,
)

def make_apple_best_candidate_instructions(target_year: int = 2026) -> str:
    """Build the Apple Music System One `best_candidate` instructions for a given `target_year`."""
    return (
        f"Select the Apple Music candidate in apple_music_candidates that matches target_song from a {target_year} "
        "'Best Songs of the Year' critic list, or 'none' if target_song is not among the candidates. "
        "Account for featured-artist billing differences, translated/romanized titles, leading 'The', "
        "soundtrack subtitles, and classical composer prefixes. Reject different songs, older unrelated "
        "catalog tracks, and tribute/karaoke covers. When multiple candidates represent the exact same "
        "recording (e.g. single vs. album or clean vs. explicit), prefer isrc_matches_target: true, "
        "explicit matching prefer_explicit, and standard studio album/single releases over compilations."
    )


APPLE_BEST_CANDIDATE_INSTRUCTIONS = make_apple_best_candidate_instructions(2026)

APPLE_IS_SAME_SONG_INSTRUCTIONS = (
    "Does at least one candidate in apple_music_candidates represent the same underlying song by the "
    "target artist as target_song (not a different song, unrelated catalog track, or tribute/karaoke cover)?"
)

APPLE_IS_EXACT_VERSION_INSTRUCTIONS = (
    "Does the best matching candidate in apple_music_candidates also match target_song's recording "
    "version—with no unrequested Live, Demo, Acoustic, Radio Edit, Extended Mix, or Remix difference?"
)


def to_geo_apple_music_url(url: str | None) -> str | None:
    """Convert an Apple Music storefront URL (`music.apple.com`) into a region-redirecting `geo.music.apple.com` URL."""
    if not url:
        return None
    cleaned = url.strip()
    if not cleaned:
        return None
    return re.sub(r"^https?://(?:geo\.)?music\.apple\.com", "https://geo.music.apple.com", cleaned)


def extract_apple_music_track_id(url: str | None) -> str | None:
    """Extract the numeric Apple Music song ID from `?i=<id>` or `/song/.../<id>`."""
    if not url:
        return None
    parsed = urlparse(url.strip())
    qs = parse_qs(parsed.query)
    if qs.get("i") and qs["i"][0].isdigit():
        return qs["i"][0]
    m = _APPLE_SONG_ID_PATH_RE.search(parsed.path)
    if m:
        return m.group(1)
    return None


@dataclass(frozen=True)
class AppleMusicCandidate:
    """Normalized Apple Music song candidate."""

    track_id: str
    artist_name: str
    title: str
    album_name: str
    url: str
    geo_url: str
    isrc: str | None
    release_date: str | None
    duration_ms: int | None
    explicit: bool
    genres: tuple[str, ...]
    source_tag: str = "isrc"

    def to_track_candidate(self) -> TrackCandidate:
        return TrackCandidate(
            platform="apple_music",
            track_id=self.track_id,
            title=self.title,
            artist_names=(self.artist_name,),
            isrc=self.isrc,
            release_date=self.release_date,
            is_playable=True,
            explicit=self.explicit,
            popularity=0,
        )


def parse_apple_music_item(item: dict[str, Any], *, source_tag: str) -> AppleMusicCandidate | None:
    """Parse a raw Apple Music Catalog API song object into an `AppleMusicCandidate`."""
    track_id = str(item.get("id") or "").strip()
    attrs = item.get("attributes") or {}
    url = str(attrs.get("url") or "").strip()
    title = str(attrs.get("name") or "").strip()
    artist_name = str(attrs.get("artistName") or "").strip()
    if not (track_id and url and title and artist_name):
        return None
    isrc_raw = attrs.get("isrc")
    isrc = str(isrc_raw).strip().upper() if isrc_raw else None
    dur_raw = attrs.get("durationInMillis")
    duration_ms = int(dur_raw) if isinstance(dur_raw, (int, float)) and dur_raw > 0 else None
    explicit = str(attrs.get("contentRating") or "").casefold() == "explicit"
    genres = tuple(format_apple_music_genres(attrs.get("genreNames")))
    geo_url = to_geo_apple_music_url(url) or url
    return AppleMusicCandidate(
        track_id=track_id,
        artist_name=artist_name,
        title=title,
        album_name=str(attrs.get("albumName") or "").strip(),
        url=url,
        geo_url=geo_url,
        isrc=isrc,
        release_date=attrs.get("releaseDate"),
        duration_ms=duration_ms,
        explicit=explicit,
        genres=genres,
        source_tag=source_tag,
    )


class AppleMusicClient:
    """ES256 JWT-authenticated Apple Music Catalog API client."""

    def __init__(
        self,
        *,
        key_id: str,
        team_id: str,
        private_key: str,
        storefront: str = "us",
        timeout: float = 20.0,
        max_retries: int = 3,
    ) -> None:
        self.key_id = key_id
        self.team_id = team_id
        self.private_key = private_key.replace("\\n", "\n")
        self.storefront = storefront
        self.max_retries = max_retries
        self._token: str | None = None
        self._token_exp: int = 0
        self._http = httpx.Client(timeout=timeout)

    @classmethod
    def from_env(cls, env_path: Path | None = None, *, storefront: str = "us") -> AppleMusicClient:
        if env_path is not None and env_path.exists():
            from dotenv import load_dotenv

            load_dotenv(env_path)
        key_id = os.getenv("APPLE_MUSIC_KEY_ID")
        team_id = os.getenv("APPLE_MUSIC_TEAM_ID")
        auth_key = os.getenv("APPLE_MUSIC_AUTH_KEY")
        if not (key_id and team_id and auth_key):
            raise RuntimeError(
                "Missing APPLE_MUSIC_KEY_ID / APPLE_MUSIC_TEAM_ID / APPLE_MUSIC_AUTH_KEY in environment or .env"
            )
        return cls(
            key_id=key_id,
            team_id=team_id,
            private_key=auth_key,
            storefront=storefront,
        )

    def close(self) -> None:
        self._http.close()

    def _bearer_token(self) -> str:
        now = int(time.time())
        if self._token and now < self._token_exp - 300:
            return self._token
        exp = now + 3600
        self._token = jwt.encode(
            {"iss": self.team_id, "iat": now, "exp": exp},
            self.private_key,
            algorithm="ES256",
            headers={"alg": "ES256", "kid": self.key_id},
        )
        self._token_exp = exp
        return self._token

    def _get_json(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        url = f"{APPLE_MUSIC_API_BASE}/{self.storefront}/{path.lstrip('/')}"
        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            headers = {"Authorization": f"Bearer {self._bearer_token()}"}
            try:
                resp = self._http.get(url, params=params, headers=headers)
                if resp.status_code == 404:
                    return {"data": []}
                if resp.status_code in (429, 500, 502, 503, 504) and attempt + 1 < self.max_retries:
                    time.sleep(1.5 * (2**attempt))
                    continue
                resp.raise_for_status()
                return resp.json()
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                if attempt + 1 < self.max_retries:
                    time.sleep(1.5 * (2**attempt))
                    continue
                raise
        assert last_exc is not None
        raise last_exc


def _isrc_cache_key(isrc: str, storefront: str = "us") -> str:
    sf = (storefront or "us").strip().lower()
    return f"isrc:{isrc}" if sf == "us" else f"isrc:{sf}:{isrc}"


def _song_id_cache_key(song_id: str, storefront: str = "us") -> str:
    sf = (storefront or "us").strip().lower()
    return f"song_id:{song_id}" if sf == "us" else f"song_id:{sf}:{song_id}"


def lookup_apple_music_isrcs_batch(
    client: AppleMusicClient | None,
    isrcs: list[str],
    cache: JsonDiskCache,
    stats: Counter[str],
    *,
    batch_size: int = 25,
) -> dict[str, list[dict[str, Any]]]:
    """Batch-lookup ISRCs on Apple Music (`filter[isrc]`, max 25 per request), caching hits and empty results."""
    storefront = (client.storefront if client is not None else "us") or "us"
    unique_isrcs: list[str] = []
    seen: set[str] = set()
    for raw in isrcs:
        cleaned = str(raw or "").strip().upper()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            unique_isrcs.append(cleaned)

    out: dict[str, list[dict[str, Any]]] = {}
    missing: list[str] = []

    for isrc in unique_isrcs:
        key = _isrc_cache_key(isrc, storefront)
        if cache.has(key):
            stats["apple_isrc_cache_hits"] += 1
            out[isrc] = list(cache.get(key) or [])
        else:
            missing.append(isrc)

    if missing:
        if client is None:
            stats["apple_isrc_offline_misses"] += len(missing)
            for isrc in missing:
                out[isrc] = []
        else:
            for start in range(0, len(missing), batch_size):
                chunk = missing[start : start + batch_size]
                stats["apple_isrc_batch_calls"] += 1
                payload = client._get_json("songs", {"filter[isrc]": ",".join(chunk)})
                grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
                by_id: dict[str, Any] = {}
                for item in payload.get("data") or []:
                    attrs = item.get("attributes") or {}
                    item_isrc = str(attrs.get("isrc") or "").strip().upper()
                    if item_isrc:
                        grouped[item_isrc].append(item)
                    if item.get("id"):
                        by_id[_song_id_cache_key(str(item["id"]), storefront)] = item

                updates: dict[str, Any] = dict(by_id)
                for isrc in chunk:
                    items = grouped.get(isrc, [])
                    updates[_isrc_cache_key(isrc, storefront)] = items
                    out[isrc] = items
                    if items:
                        stats["apple_isrc_found"] += 1
                    else:
                        stats["apple_isrc_not_found"] += 1
                cache.put_many(updates)
                cache.save()

    return out


def lookup_apple_music_song_ids_batch(
    client: AppleMusicClient | None,
    song_ids: list[str],
    cache: JsonDiskCache,
    stats: Counter[str],
    *,
    batch_size: int = 50,
) -> dict[str, dict[str, Any] | None]:
    """Batch-lookup numeric Apple Music song IDs (`GET /songs?ids=...`) for scraped-URL cross-checking."""
    storefront = (client.storefront if client is not None else "us") or "us"
    unique_ids: list[str] = []
    seen: set[str] = set()
    for raw in song_ids:
        cleaned = str(raw or "").strip()
        if cleaned and cleaned.isdigit() and cleaned not in seen:
            seen.add(cleaned)
            unique_ids.append(cleaned)

    out: dict[str, dict[str, Any] | None] = {}
    missing: list[str] = []

    for sid in unique_ids:
        key = _song_id_cache_key(sid, storefront)
        if cache.has(key):
            stats["apple_id_cache_hits"] += 1
            out[sid] = cache.get(key)
        else:
            missing.append(sid)

    if missing:
        if client is None:
            stats["apple_id_offline_misses"] += len(missing)
            for sid in missing:
                out[sid] = None
        else:
            for start in range(0, len(missing), batch_size):
                chunk = missing[start : start + batch_size]
                stats["apple_id_batch_calls"] += 1
                payload = client._get_json("songs", {"ids": ",".join(chunk)})
                by_id: dict[str, dict[str, Any]] = {}
                for item in payload.get("data") or []:
                    if item and item.get("id"):
                        by_id[str(item["id"])] = item
                updates: dict[str, Any] = {}
                for sid in chunk:
                    item = by_id.get(sid)
                    updates[_song_id_cache_key(sid, storefront)] = item
                    out[sid] = item
                cache.put_many(updates)
                cache.save()

    return out


def search_apple_music_songs(
    client: AppleMusicClient | None,
    term: str,
    cache: JsonDiskCache,
    stats: Counter[str],
    *,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Run a cached Apple Music keyword song search (`types=songs`)."""
    cleaned_term = " ".join(term.strip().split())
    if not cleaned_term:
        return []
    storefront = ((client.storefront if client is not None else "us") or "us").strip().lower()
    key = f"search:{storefront}:{limit}:{cleaned_term.casefold()}"
    if cache.has(key):
        stats["apple_search_cache_hits"] += 1
        return list(cache.get(key) or [])

    if client is None:
        stats["apple_search_offline_misses"] += 1
        return []

    stats["apple_search_api_calls"] += 1
    payload = client._get_json(
        "search",
        {"term": cleaned_term, "types": "songs", "limit": limit},
    )
    items = list(((payload.get("results") or {}).get("songs") or {}).get("data") or [])
    updates: dict[str, Any] = {key: items}
    for item in items:
        if item and item.get("id"):
            updates[_song_id_cache_key(str(item["id"]), storefront)] = item
    cache.put_many(updates)
    return items


def score_apple_music_candidate(
    query: MatchQuery,
    cand: AppleMusicCandidate,
    verifier: RapidFuzzMatchVerifier,
    *,
    target_isrc: str | None,
    prefer_explicit: bool,
    ref_duration_ms: int | None,
) -> tuple[float, str, tuple[str, ...]]:
    """Deterministically score an `AppleMusicCandidate` combining ISRC match, RapidFuzz, explicitness, and duration."""
    rf = verifier.verify_match(query, cand.to_track_candidate())
    warnings = list(rf.warnings)
    score = rf.probability

    isrc_match = bool(target_isrc and cand.isrc and cand.isrc.upper() == target_isrc.upper())
    if isrc_match:
        # Boost exact ISRC match while still requiring basic metadata/duration sanity
        if rf.probability >= 0.65:
            score = max(score, 0.98)
        else:
            warnings.append("isrc_metadata_divergence")
            score = min(score, 0.80)

    if ref_duration_ms and cand.duration_ms:
        diff_s = abs(cand.duration_ms - ref_duration_ms) / 1000.0
        if diff_s > 15.0:
            warnings.append(f"duration_diff_{diff_s:.1f}s")
            score = min(score, 0.84)
        elif diff_s > 8.0 and not isrc_match:
            warnings.append(f"duration_diff_{diff_s:.1f}s")
            score = min(score, 0.90)

    # Tie-breaker micro-adjustments (kept tiny so they break ties among identical recordings)
    tie_bonus = 0.0
    if prefer_explicit and cand.explicit:
        tie_bonus += 0.004
    elif not prefer_explicit and not cand.explicit:
        tie_bonus += 0.001
    if not _COMPILATION_ALBUM_RE.search(cand.album_name):
        tie_bonus += 0.002

    return round(min(1.0, score + tie_bonus), 5), rf.reason, tuple(warnings)


def build_apple_music_systemone_payload(
    *,
    artist: str,
    title: str,
    target_isrc: str | None,
    prefer_explicit: bool,
    ref_duration_ms: int | None,
    review_text: str | None,
    candidates: list[AppleMusicCandidate],
    target_year: int = 2026,
    model: str = "jev-latest",
) -> dict[str, Any]:
    """Build a deterministic TypeSafe Jev `/v1/systemone` payload for Apple Music candidate verification."""
    state_obj = {
        "target_song": {
            "artist": artist,
            "title": title,
            "target_isrc": target_isrc,
            "prefer_explicit": prefer_explicit,
            "reference_duration_s": round(ref_duration_ms / 1000.0, 1) if ref_duration_ms else None,
            "list_year": target_year,
            "review_excerpt": abbreviate_review_text(review_text, max_chars=2500),
        },
        "apple_music_candidates": [
            {
                "id": f"cand_{idx}",
                "artist": c.artist_name,
                "title": c.title,
                "album": c.album_name,
                "isrc": c.isrc,
                "isrc_matches_target": bool(target_isrc and c.isrc == target_isrc),
                "duration_s": round(c.duration_ms / 1000.0, 1) if c.duration_ms else None,
                "explicit": c.explicit,
                "release_date": c.release_date,
                "source": c.source_tag,
            }
            for idx, c in enumerate(candidates, start=1)
        ],
    }

    criteria: dict[str, str] = {}
    for idx, c in enumerate(candidates, start=1):
        dur_str = f"{c.duration_ms / 1000.0:.1f}s" if c.duration_ms else "unknown"
        criteria[f"cand_{idx}"] = (
            f"{c.artist_name} — {c.title} [album: {c.album_name}] "
            f"(isrc_match: {bool(target_isrc and c.isrc == target_isrc)}, "
            f"explicit: {c.explicit}, duration: {dur_str})"
        )
    criteria["none"] = (
        "None of the candidates is the target song (missing from Apple Music, wrong song, "
        "unrelated older track, or tribute/karaoke cover)"
    )

    return {
        "model": model,
        "state": json.dumps(state_obj, ensure_ascii=False, separators=(",", ":")),
        "questions": {
            "best_candidate": {
                "type": "choice",
                "instructions": make_apple_best_candidate_instructions(target_year),
                "criteria": criteria,
            },
            "is_same_song": {
                "type": "noul",
                "instructions": APPLE_IS_SAME_SONG_INSTRUCTIONS,
            },
            "is_exact_version": {
                "type": "noul",
                "instructions": APPLE_IS_EXACT_VERSION_INSTRUCTIONS,
            },
        },
    }


@dataclass
class AppleMusicResolution:
    """Resolved Apple Music hydration outcome + heuristic/Jev/scraped audit metadata for one canonical song."""

    canonical_id: str
    status: str  # "accepted" | "review" | "missing" | "override" | "override_skip"
    track_id: str | None
    apple_music_url: str | None
    apple_music_us_url: str | None
    apple_music_genres: list[str]
    apple_artist: str | None = None
    apple_title: str | None = None
    apple_isrc: str | None = None
    apple_duration_ms: int | None = None
    apple_explicit: bool | None = None
    match_source: str | None = None  # "isrc" | "search" | "scraped" | "override"
    heuristic_score: float = 0.0
    jev_choice: str = "none"
    jev_same_prob: float = 0.0
    jev_exact_prob: float = 0.0
    scraped_apple_check: str | None = None
    notes: str = ""


def _are_equivalent_apple_candidates(a: AppleMusicCandidate, b: AppleMusicCandidate) -> bool:
    """Return True when two Apple Music tracks are equivalent releases of the same recording (e.g. single vs. album)."""
    if a.track_id == b.track_id:
        return True
    if a.isrc and b.isrc and a.isrc == b.isrc:
        return True
    return bool(
        a.artist_name.casefold() == b.artist_name.casefold()
        and a.title.casefold() == b.title.casefold()
        and a.duration_ms
        and b.duration_ms
        and abs(a.duration_ms - b.duration_ms) <= 3000
    )


def hydrate_apple_music_for_songs(
    songs: list[dict[str, Any]],
    *,
    apple_client: AppleMusicClient | None,
    apple_cache: JsonDiskCache,
    jev_client: SystemOneClient | None,
    stats: Counter[str],
    target_year: int = 2026,
    max_jev_workers: int = 10,
    offline_only: bool = False,
) -> dict[str, AppleMusicResolution]:
    """Hydrate Apple Music URLs + song genres for all canonical `songs` using ISRC + search + Jev + scraped checks.

    Each item in `songs` expects:
      - `canonical_id`, `canonical_artist`, `canonical_title`, `isrc`
      - `spotify_explicit` (bool), `spotify_duration_ms` (int | None)
      - `review_text` (str | None)
      - `scraped_apple_music_urls` (list[str])
      - `override_apple_music_url` (str | None: URL or `'none'`)
    """
    verifier = RapidFuzzMatchVerifier()
    resolutions: dict[str, AppleMusicResolution] = {}

    # Collect all ISRCs and scraped/override track IDs up front for fast batch API calls
    all_isrcs: list[str] = []
    all_track_ids: list[str] = []
    for s in songs:
        ov_url = (s.get("override_apple_music_url") or "").strip()
        if ov_url and ov_url.casefold() != "none":
            tid = extract_apple_music_track_id(ov_url)
            if tid:
                all_track_ids.append(tid)
            continue
        if ov_url.casefold() == "none":
            continue
        if s.get("isrc"):
            all_isrcs.append(str(s["isrc"]).strip().upper())
        for sc_url in s.get("scraped_apple_music_urls") or []:
            tid = extract_apple_music_track_id(sc_url)
            if tid:
                all_track_ids.append(tid)

    isrc_map = lookup_apple_music_isrcs_batch(apple_client, all_isrcs, apple_cache, stats)
    id_map = lookup_apple_music_song_ids_batch(apple_client, all_track_ids, apple_cache, stats)

    # Assemble candidate pools per non-overridden song
    candidates_by_song: dict[str, list[AppleMusicCandidate]] = {}
    scraped_cand_by_song: dict[str, list[AppleMusicCandidate]] = {}

    for s in songs:
        cid = str(s["canonical_id"])
        artist = str(s["canonical_artist"])
        title = str(s["canonical_title"])
        ov_url = (s.get("override_apple_music_url") or "").strip()

        if ov_url.casefold() == "none":
            stats["apple_override_skip"] += 1
            resolutions[cid] = AppleMusicResolution(
                canonical_id=cid,
                status="override_skip",
                track_id=None,
                apple_music_url=None,
                apple_music_us_url=None,
                apple_music_genres=[],
                match_source="override",
                notes="manual_override_none",
            )
            continue

        if ov_url:
            stats["apple_override_url"] += 1
            tid = extract_apple_music_track_id(ov_url)
            ov_item = id_map.get(tid) if tid else None
            ov_cand = parse_apple_music_item(ov_item, source_tag="override") if ov_item else None
            us_url = ov_cand.url if ov_cand else ov_url
            geo_url = to_geo_apple_music_url(us_url)
            resolutions[cid] = AppleMusicResolution(
                canonical_id=cid,
                status="override",
                track_id=ov_cand.track_id if ov_cand else tid,
                apple_music_url=geo_url,
                apple_music_us_url=us_url,
                apple_music_genres=list(ov_cand.genres) if ov_cand else [],
                apple_artist=ov_cand.artist_name if ov_cand else None,
                apple_title=ov_cand.title if ov_cand else None,
                apple_isrc=ov_cand.isrc if ov_cand else None,
                apple_duration_ms=ov_cand.duration_ms if ov_cand else None,
                apple_explicit=ov_cand.explicit if ov_cand else None,
                match_source="override",
                heuristic_score=1.0,
                notes="manual_override_url",
            )
            continue

        pool: list[AppleMusicCandidate] = []
        seen_tids: set[str] = set()

        isrc = str(s.get("isrc") or "").strip().upper() or None
        if isrc and isrc_map.get(isrc):
            for raw_item in isrc_map[isrc]:
                parsed = parse_apple_music_item(raw_item, source_tag="isrc")
                if parsed and parsed.track_id not in seen_tids:
                    seen_tids.add(parsed.track_id)
                    pool.append(parsed)

        # Fallback keyword search when ISRC is absent or returned 0 Apple Music tracks
        if not pool:
            raw_items = search_apple_music_songs(
                apple_client,
                f"{artist} {title}",
                apple_cache,
                stats,
                limit=5,
            )
            if not raw_items:
                stripped_title = _FEAT_STRIP_RE.sub("", title).strip()
                primary_artist = re.split(r",|&|\bfeat\.?\b", artist, maxsplit=1)[0].strip()
                alt_term = f"{primary_artist} {stripped_title}".strip()
                if alt_term.casefold() != f"{artist} {title}".casefold():
                    raw_items = search_apple_music_songs(
                        apple_client,
                        alt_term,
                        apple_cache,
                        stats,
                        limit=5,
                    )
            for raw_item in raw_items:
                parsed = parse_apple_music_item(raw_item, source_tag="search")
                if parsed and parsed.track_id not in seen_tids:
                    seen_tids.add(parsed.track_id)
                    pool.append(parsed)

        # Track scraped Apple Music URLs for cross-verification (and include in candidate pool if not already present)
        sc_cands: list[AppleMusicCandidate] = []
        for sc_url in s.get("scraped_apple_music_urls") or []:
            tid = extract_apple_music_track_id(sc_url)
            raw_sc = id_map.get(tid) if tid else None
            if raw_sc:
                parsed_sc = parse_apple_music_item(raw_sc, source_tag="scraped")
                if parsed_sc:
                    sc_cands.append(parsed_sc)
                    if parsed_sc.track_id not in seen_tids and len(pool) < 7:
                        seen_tids.add(parsed_sc.track_id)
                        pool.append(parsed_sc)
        scraped_cand_by_song[cid] = sc_cands
        candidates_by_song[cid] = pool[:7]

    apple_cache.save()

    # Run Jev full second-opinion checks concurrently over all songs with >= 1 Apple Music candidate
    jev_responses: dict[str, dict[str, Any]] = {}
    if jev_client is not None:
        jev_tasks: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
        for s in songs:
            cid = str(s["canonical_id"])
            cands = candidates_by_song.get(cid) or []
            if not cands:
                continue
            payload = build_apple_music_systemone_payload(
                artist=str(s["canonical_artist"]),
                title=str(s["canonical_title"]),
                target_isrc=(str(s.get("isrc") or "").strip().upper() or None),
                prefer_explicit=bool(s.get("spotify_explicit", False)),
                ref_duration_ms=s.get("spotify_duration_ms"),
                review_text=s.get("review_text"),
                candidates=cands,
                target_year=target_year,
                model=jev_client.model,
            )
            meta = {
                "service": "apple_music",
                "canonical_id": cid,
                "artist": str(s["canonical_artist"]),
                "title": str(s["canonical_title"]),
                "candidate_count": len(cands),
            }
            jev_tasks.append((cid, payload, meta))

        try:
            with ThreadPoolExecutor(max_workers=max_jev_workers) as pool:
                fut_map = {
                    pool.submit(
                        jev_client.query_payload,
                        payload,
                        meta=meta,
                        offline_only=offline_only,
                    ): cid
                    for cid, payload, meta in jev_tasks
                }
                for fut in as_completed(fut_map):
                    cid = fut_map[fut]
                    resp_json, from_cache = fut.result()
                    jev_responses[cid] = resp_json
                    if from_cache:
                        stats["apple_jev_cache_hits"] += 1
                    else:
                        stats["apple_jev_api_calls"] += 1
        finally:
            jev_client.cache.save()

    # Combine deterministic heuristic + Jev second opinion + scraped cross-check
    for s in songs:
        cid = str(s["canonical_id"])
        if cid in resolutions:
            continue
        cands = candidates_by_song.get(cid) or []
        sc_cands = scraped_cand_by_song.get(cid) or []
        raw_scraped_urls = list(s.get("scraped_apple_music_urls") or [])

        if not cands:
            stats["apple_no_candidates"] += 1
            sc_note = "scraped_url_unresolvable" if raw_scraped_urls else None
            resolutions[cid] = AppleMusicResolution(
                canonical_id=cid,
                status="review" if raw_scraped_urls else "missing",
                track_id=None,
                apple_music_url=None,
                apple_music_us_url=None,
                apple_music_genres=[],
                scraped_apple_check=sc_note,
                notes="no_apple_music_candidates",
            )
            continue

        artist = str(s["canonical_artist"])
        title = str(s["canonical_title"])
        target_isrc = str(s.get("isrc") or "").strip().upper() or None
        prefer_explicit = bool(s.get("spotify_explicit", False))
        ref_dur = s.get("spotify_duration_ms")
        m_query = MatchQuery(artist=artist, title=title, target_year=target_year)

        scored = []
        for idx, cand in enumerate(cands, start=1):
            h_score, h_reason, h_warns = score_apple_music_candidate(
                m_query,
                cand,
                verifier,
                target_isrc=target_isrc,
                prefer_explicit=prefer_explicit,
                ref_duration_ms=ref_dur,
            )
            scored.append((h_score, idx, cand, h_reason, h_warns))
        scored.sort(key=lambda t: t[0], reverse=True)
        best_h_score, best_h_idx, best_h_cand, best_h_reason, best_h_warns = scored[0]

        # Parse Jev response if available
        jev_resp = jev_responses.get(cid)
        jev_choice_key = "none"
        jev_same = 0.0
        jev_exact = 0.0
        jev_cand: AppleMusicCandidate | None = None
        if jev_resp is not None:
            ans = jev_resp.get("answers") or {}
            best_ans = ans.get("best_candidate") or {}
            jev_choice_key = str(best_ans.get("choice") or "none")
            jev_same = float((ans.get("is_same_song") or {}).get("noul", 0.0) or 0.0)
            jev_exact = float((ans.get("is_exact_version") or {}).get("noul", 0.0) or 0.0)
            cand_lookup = {f"cand_{i}": c for i, c in enumerate(cands, start=1)}
            jev_cand = cand_lookup.get(jev_choice_key)

        # Decide selected candidate and acceptance vs. review
        chosen: AppleMusicCandidate | None = None
        status = "missing"
        notes_parts: list[str] = []

        if jev_resp is not None:
            dur_exact = bool(
                ref_dur
                and best_h_cand.duration_ms
                and abs(best_h_cand.duration_ms - ref_dur) <= 3000
            )
            is_isrc_hit = bool(target_isrc and best_h_cand.isrc == target_isrc)
            jev_accepts = (
                jev_cand is not None
                and jev_choice_key != "none"
                and jev_same >= 0.85
                and jev_exact >= 0.50
            )

            if jev_accepts and jev_cand is not None:
                # Upgrade Jev's choice to an explicit non-compilation sibling if equivalent recording
                chosen = jev_cand
                if prefer_explicit and not chosen.explicit:
                    for _, _, alt_c, _, _ in scored:
                        if alt_c.explicit and _are_equivalent_apple_candidates(chosen, alt_c):
                            chosen = alt_c
                            break

                if _are_equivalent_apple_candidates(chosen, best_h_cand) and (
                    (is_isrc_hit and best_h_score >= 0.85) or best_h_score >= 0.94
                ):
                    status = "accepted"
                    notes_parts.append(f"agree({chosen.source_tag},h={best_h_score:.3f},jev_same={jev_same:.2f})")
                elif _are_equivalent_apple_candidates(chosen, best_h_cand):
                    status = "accepted"
                    notes_parts.append(f"agree_equiv({chosen.source_tag},h={best_h_score:.3f},jev_same={jev_same:.2f})")
                elif best_h_score >= 0.96 and not best_h_warns:
                    status = "review"
                    notes_parts.append(
                        f"heuristic_jev_candidate_disagreement(h=cand_{best_h_idx}:{best_h_score:.3f},jev={jev_choice_key})"
                    )
                else:
                    if target_isrc and chosen.isrc == target_isrc and jev_same >= 0.90:
                        status = "accepted"
                        notes_parts.append(f"isrc_jev_accepted(h={best_h_score:.3f},jev_same={jev_same:.2f})")
                    elif jev_same >= 0.95 and jev_exact >= 0.80 and best_h_score >= 0.80 and not best_h_warns:
                        status = "accepted"
                        notes_parts.append(f"search_jev_high_conf(h={best_h_score:.3f},jev_same={jev_same:.2f})")
                    else:
                        status = "review"
                        notes_parts.append(
                            f"jev_only_or_borderline(h={best_h_score:.3f},jev={jev_choice_key},same={jev_same:.2f},exact={jev_exact:.2f})"
                        )
            elif (
                is_isrc_hit
                and best_h_score >= 0.98
                and not best_h_warns
                and dur_exact
                and jev_same >= 0.95
                and jev_exact >= 0.85
            ):
                # Exact ISRC + exact artist/title + exact duration + Jev noul heads >= 0.95/0.85
                chosen = best_h_cand
                status = "accepted"
                notes_parts.append(
                    f"isrc_exact_noul_accepted(h={best_h_score:.3f},same={jev_same:.2f},exact={jev_exact:.2f})"
                )
            elif (
                best_h_score >= 0.98
                and not best_h_warns
                and dur_exact
                and jev_same >= 0.65
                and (
                    (jev_cand is not None and _are_equivalent_apple_candidates(jev_cand, best_h_cand))
                    or jev_same >= 0.75
                )
            ):
                # Distributor/Dolby-Atmos split ISRC where artist, title, and duration (<= 3s) match identically
                chosen = jev_cand if (jev_cand and _are_equivalent_apple_candidates(jev_cand, best_h_cand)) else best_h_cand
                if prefer_explicit and not chosen.explicit:
                    for _, _, alt_c, _, _ in scored:
                        if alt_c.explicit and _are_equivalent_apple_candidates(chosen, alt_c):
                            chosen = alt_c
                            break
                status = "accepted"
                notes_parts.append(
                    f"atmos_or_split_isrc_duration_verified(h={best_h_score:.3f},same={jev_same:.2f},exact={jev_exact:.2f})"
                )
            else:
                if is_isrc_hit and best_h_score >= 0.95 and not best_h_warns and jev_same >= 0.70:
                    chosen = best_h_cand
                    status = "review"
                    notes_parts.append(
                        f"isrc_hit_jev_uncertain(h={best_h_score:.3f},jev={jev_choice_key},same={jev_same:.2f},exact={jev_exact:.2f})"
                    )
                elif best_h_score >= 0.85 or jev_same >= 0.50:
                    chosen = jev_cand or best_h_cand
                    status = "review"
                    notes_parts.append(
                        f"uncertain_match(h={best_h_score:.3f},jev={jev_choice_key},same={jev_same:.2f},exact={jev_exact:.2f})"
                    )
                else:
                    chosen = None
                    status = "missing"
                    notes_parts.append(
                        f"rejected(h={best_h_score:.3f},jev={jev_choice_key},same={jev_same:.2f})"
                    )
        else:
            # Deterministic-only fallback when jev_client is None (e.g. unit tests without Jev)
            if best_h_score >= 0.95 and not best_h_warns:
                chosen = best_h_cand
                status = "accepted"
                notes_parts.append(f"heuristic_accepted({best_h_score:.3f}:{best_h_reason})")
            elif best_h_score >= 0.75:
                chosen = best_h_cand
                status = "review"
                notes_parts.append(f"heuristic_review({best_h_score:.3f}:{best_h_reason})")
            else:
                status = "missing"
                notes_parts.append(f"heuristic_rejected({best_h_score:.3f})")

        # Cross-check against scraped_apple_music_url
        scraped_check: str | None = None
        if sc_cands:
            if chosen is None:
                scraped_check = f"disagree_missing_vs_scraped({sc_cands[0].track_id})"
                status = "review"
                chosen = sc_cands[0]
                notes_parts.append("has_scraped_apple_url_when_unmatched")
            elif any(sc.track_id == chosen.track_id for sc in sc_cands):
                scraped_check = "agree_exact_id"
            elif any(_are_equivalent_apple_candidates(sc, chosen) for sc in sc_cands):
                scraped_check = "agree_equivalent_recording"
            elif (
                status == "accepted"
                and target_isrc
                and chosen.isrc == target_isrc
                and best_h_score >= 0.95
                and jev_same >= 0.90
            ):
                # Keep our ISRC + Jev verified match when a publication embedded a wrong/older song URL
                scraped_check = f"disagree_kept_verified_isrc(chosen={chosen.track_id},scraped={sc_cands[0].track_id})"
                notes_parts.append(
                    f"ignored_mismatched_scraped_apple(scraped={sc_cands[0].artist_name} - {sc_cands[0].title})"
                )
            else:
                scraped_check = f"disagree(chosen={chosen.track_id},scraped={sc_cands[0].track_id})"
                status = "review"
                notes_parts.append(
                    f"scraped_apple_disagreement(scraped={sc_cands[0].artist_name} - {sc_cands[0].title})"
                )
        elif raw_scraped_urls:
            scraped_check = "scraped_url_not_in_us_catalog"

        stats[f"apple_status_{status}"] += 1
        if chosen is not None and status == "accepted":
            resolutions[cid] = AppleMusicResolution(
                canonical_id=cid,
                status="accepted",
                track_id=chosen.track_id,
                apple_music_url=chosen.geo_url,
                apple_music_us_url=chosen.url,
                apple_music_genres=list(chosen.genres),
                apple_artist=chosen.artist_name,
                apple_title=chosen.title,
                apple_isrc=chosen.isrc,
                apple_duration_ms=chosen.duration_ms,
                apple_explicit=chosen.explicit,
                match_source=chosen.source_tag,
                heuristic_score=best_h_score,
                jev_choice=jev_choice_key,
                jev_same_prob=round(jev_same, 4),
                jev_exact_prob=round(jev_exact, 4),
                scraped_apple_check=scraped_check,
                notes="; ".join(notes_parts),
            )
        else:
            # Keep candidate diagnostics for review queue, but do not populate accepted apple_music_url unless accepted
            resolutions[cid] = AppleMusicResolution(
                canonical_id=cid,
                status=status,
                track_id=chosen.track_id if chosen else None,
                apple_music_url=chosen.geo_url if (chosen and status == "accepted") else None,
                apple_music_us_url=chosen.url if chosen else None,
                apple_music_genres=list(chosen.genres) if (chosen and status == "accepted") else [],
                apple_artist=chosen.artist_name if chosen else None,
                apple_title=chosen.title if chosen else None,
                apple_isrc=chosen.isrc if chosen else None,
                apple_duration_ms=chosen.duration_ms if chosen else None,
                apple_explicit=chosen.explicit if chosen else None,
                match_source=chosen.source_tag if chosen else None,
                heuristic_score=best_h_score,
                jev_choice=jev_choice_key,
                jev_same_prob=round(jev_same, 4),
                jev_exact_prob=round(jev_exact, 4),
                scraped_apple_check=scraped_check,
                notes="; ".join(notes_parts),
            )

    return resolutions
