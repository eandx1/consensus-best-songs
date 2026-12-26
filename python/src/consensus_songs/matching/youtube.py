"""YouTube Music (`music_id`) and Official YouTube Video (`video_id`) hydration with Jev & embed checks."""

from __future__ import annotations

import json
import re
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any

import httpx
from ytmusicapi import YTMusic

from .cache import JsonDiskCache
from .spotify import oxford_comma_join
from .systemone import SystemOneClient, abbreviate_review_text
from .verifier import (
    MatchQuery,
    RapidFuzzMatchVerifier,
    TrackCandidate,
    _fold_text,
)

_TOPIC_CHANNEL_RE = re.compile(r"(?:\s+-\s+topic|^release\s+-\s+topic)$", re.IGNORECASE)
_CHANNEL_SUFFIX_RE = re.compile(
    r"(?:\s*official\s*youtube\s*channel|\s*music|\s*official|\s*vevo)+\s*$",
    re.IGNORECASE,
)
_VIDEO_NOISE_SUFFIX_RE = re.compile(
    r"\s*(?:\(\s*(?:official\s+(?:music\s+)?video|official\s+visuali[sz]er|official\s+lyric\s+video|"
    r"official\s+audio|music\s+video|visuali[sz]er|lyric\s+video|lyrics|audio|hd|4k|hq|m/?v|"
    r"dir\.\s*[^)]+|directed\s+by\s+[^)]+)\s*\)"
    r"|\[\s*(?:official\s+(?:music\s+)?video|official\s+visuali[sz]er|official\s+lyric\s+video|"
    r"official\s+audio|music\s+video|visuali[sz]er|lyric\s+video|lyrics|audio|hd|4k|hq|m/?v|"
    r"dir\.\s*[^\]]+|directed\s+by\s+[^\]]+)\s*\]"
    r"|\|\s*official\s+[a-z0-9_-]+\s*$"
    r"|(?:[-–—|]\s*)?\bofficial\s+(?:music\s+video|m/?v|video|visuali[sz]er|lyric\s+video|audio)\s*$"
    r"|\s+m/?v\s*$)",
    re.IGNORECASE,
)
_UNOFFICIAL_TITLE_HINTS_RE = re.compile(
    r"\b(?:unofficial|reaction|reacts|cover\s+by|guitar\s+cover|drum\s+cover|bass\s+cover|piano\s+cover|"
    r"karaoke|tutorial|fan\s+made|fan\s+video|unreleased\s+leak|sped\s+up|slowed\s+and\s+reverb|"
    r"behind\s+the\s+scenes|making\s+of|commentary|interview|full\s+album\s+stream)\b",
    re.IGNORECASE,
)
_LIVE_RE = re.compile(r"\blive\b", re.IGNORECASE)
_REMIX_RE = re.compile(r"\bremix\b", re.IGNORECASE)
_ALT_VERSION_RE = re.compile(
    r"(?:\b(?:acoustic|demo|instrumental|a\s*cappella|acappella|tiny\s+desk|sped\s+up|slowed|alt\.?\s*ver(?:sion)?)\b"
    r"|(?<!single\s)(?<!album\s)(?<!original\s)(?<!explicit\s)(?<!clean\s)(?<!radio\s)\bversion\b)",
    re.IGNORECASE,
)
_TEASER_RE = re.compile(r"\b(?:teaser|trailer|snippet|preview)\b", re.IGNORECASE)

def make_ytm_best_candidate_instructions(target_year: int = 2026) -> str:
    """Build the YouTube Music System One `best_candidate` instructions for a given `target_year`."""
    return (
        f"Select the YouTube Music audio track in ytm_song_candidates that matches target_song from a {target_year} "
        "'Best Songs of the Year' critic list, or 'none' if target_song is not among the candidates. "
        "Account for featured-artist billing differences, translated/romanized titles, leading 'The', "
        "soundtrack subtitles, and classical composer prefixes. Reject different songs, covers, karaoke, "
        "and unrelated older tracks. When multiple candidates represent the same studio song, prefer "
        "video_type: MUSIC_VIDEO_TYPE_ATV, explicit matching prefer_explicit, and duration_s closest to "
        "reference_duration_s."
    )


YTM_SONG_BEST_CANDIDATE_INSTRUCTIONS = make_ytm_best_candidate_instructions(2026)

YTM_SONG_IS_SAME_INSTRUCTIONS = (
    "Does at least one candidate in ytm_song_candidates represent the same underlying song by the "
    "target artist as target_song (not a different song, unrelated track, or cover/karaoke)?"
)

YTM_SONG_IS_STUDIO_INSTRUCTIONS = (
    "Does the best matching candidate in ytm_song_candidates match target_song's recording version—"
    "an official studio recording with no unrequested Live, Remix, Demo, Acoustic, Sped-Up/Slowed, "
    "or teaser/snippet mismatch?"
)


def make_yt_video_best_candidate_instructions(target_year: int = 2026) -> str:
    """Build the YouTube Video System One `best_candidate` instructions for a given `target_year`."""
    return (
        f"Select the best official YouTube video in youtube_video_candidates for target_song from a {target_year} "
        "'Best Songs of the Year' critic list, or 'none' if no genuine official artist/label video exists. "
        "Prefer Official Music Videos first, then Official Visualizers, then Official Lyric/Audio Videos "
        "uploaded directly by the artist, VEVO, an official record label (e.g. Matador, 4AD, XL, Warp, "
        "Sub Pop, Thrill Jockey, AD 93, Hyperdub, etc.), or an official music series (e.g. COLORS, Adult Swim). "
        "Important: Real Official Music Videos frequently run 5–60 seconds longer than reference_audio_duration_s "
        "due to narrative intro/outro scenes and typically carry higher view counts; NEVER prefer a Lyric Video, "
        "Visualizer, or exact-audio-duration VEVO upload over a genuine Official Music Video just because its "
        "duration_s matches reference_audio_duration_s. "
        "Select 'none' if the only candidates are auto-generated 'Artist - Topic' / 'Release - Topic' "
        "static art tracks (is_topic_art_track: true), unauthorized fan/third-party re-uploads, covers, "
        "reaction videos, short teasers, unrequested live performances, or different songs."
    )


YT_VIDEO_BEST_CANDIDATE_INSTRUCTIONS = make_yt_video_best_candidate_instructions(2026)

YT_VIDEO_IS_SAME_INSTRUCTIONS = (
    "Does the selected video in youtube_video_candidates present the target song by the target artist "
    "(matching its version, i.e., not a different song, cover, reaction, short teaser, or unrequested "
    "live/remix version; narrative intro/outro skits in an official music video are fine)?"
)

YT_VIDEO_IS_OFFICIAL_INSTRUCTIONS = (
    "Is the selected video in youtube_video_candidates an official music video, official visualizer, "
    "or official artist/label channel upload from an authoritative artist, VEVO, record-label, or "
    "established music-platform channel—rather than an unauthorized fan re-upload or an auto-generated "
    "'- Topic' static audio art track?"
)


def _is_topic_channel(channel_name: str | None) -> bool:
    if not channel_name:
        return False
    return bool(_TOPIC_CHANNEL_RE.search(channel_name.strip()))


def _clean_video_title_for_matching(raw_title: str, artist: str) -> str:
    """Strip standard YouTube `(Official Video)` suffixes and leading `Artist - ` or `Artist "Title"` prefixes."""
    cleaned = _VIDEO_NOISE_SUFFIX_RE.sub("", raw_title).strip()
    # Strip trailing musical-note symbols sometimes appended by artists (e.g. `underscores — Lovefield (♫)`)
    cleaned = re.sub(r"\s*[\(\[]?\s*[♫♪♬]+\s*[\)\]]?\s*$", "", cleaned).strip()
    artist_primary = re.split(r",|&|\bfeat\.?\b", artist, maxsplit=1)[0].strip()
    artist_primary_f = _fold_text(artist_primary) if artist_primary else ""
    artist_full_f = _fold_text(artist) if artist else ""
    # Handle `Artist "Song Title"` or `Artist 'Song Title' (ft. Guest)` without a hyphen
    m_quoted = re.match(
        r"^(.+?)\s+[“\"'‘](.+?)[”\"'’](?:\s*(\((?:feat|ft|with)\b[^)]+\)|\[(?:feat|ft|with)\b[^\]]+\]))?$",
        cleaned,
        re.IGNORECASE,
    )
    if m_quoted and artist_primary_f:
        left_f = _fold_text(m_quoted.group(1).strip())
        if left_f and (artist_primary_f in left_f or left_f in artist_full_f):
            feat_tail = f" {m_quoted.group(3)}" if m_quoted.group(3) else ""
            return f"{m_quoted.group(2).strip()}{feat_tail}".strip()
    # Many YouTube videos format titles as `Artist - Song Title` or `Artist | Song Title` (sometimes `Artist- Title`)
    if any(sep in cleaned for sep in ("-", "–", "—", "|")):
        parts = re.split(r"\s*[-–—|]\s+", cleaned, maxsplit=1)
        if len(parts) == 2:
            left, right = parts[0].strip(), parts[1].strip()
            left_f = _fold_text(left)
            if artist_primary_f and left_f and (artist_primary_f in left_f or left_f in artist_full_f):
                cleaned = re.sub(r"^\d{1,2}\s*[-–—.]\s+", "", right).strip() or right
    return cleaned.strip() or raw_title.strip()


@dataclass(frozen=True)
class YouTubeCandidate:
    """Normalized candidate for either YouTube Music Audio (`music_id`) or YouTube Video (`video_id`)."""

    video_id: str
    title: str
    artists_or_channel: str
    artist_list: tuple[str, ...]
    album_name: str | None
    duration_seconds: int | None
    explicit: bool | None
    video_type: str  # e.g. MUSIC_VIDEO_TYPE_ATV, MUSIC_VIDEO_TYPE_OMV, MUSIC_VIDEO_TYPE_UGC, UNKNOWN
    views: str | None
    is_topic_art_track: bool
    from_scraped_embed: bool = False
    playable_in_embed: bool | None = None
    playability_status: str | None = None
    web_title: str | None = None
    web_channel: str | None = None

    def to_track_candidate(self, target_artist: str, *, prefer_web_title: bool = False) -> TrackCandidate:
        raw_title = (self.web_title or self.title) if prefer_web_title else self.title
        cleaned_title = _clean_video_title_for_matching(raw_title, target_artist)
        if prefer_web_title and self.web_channel:
            ch = _TOPIC_CHANNEL_RE.sub("", self.web_channel).strip() or self.web_channel
            stripped_ch = _CHANNEL_SUFFIX_RE.sub("", ch).strip()
            if len(stripped_ch) >= 2:
                ch = stripped_ch
            artist_names: tuple[str, ...] = (ch,)
        else:
            artist_names = self.artist_list if self.artist_list else (self.artists_or_channel,)
        return TrackCandidate(
            platform="youtube",
            track_id=self.video_id,
            title=cleaned_title,
            artist_names=artist_names,
            isrc=None,
            release_date=None,
            is_playable=self.playability_status in (None, "OK"),
            explicit=bool(self.explicit),
            popularity=0,
        )


def parse_ytm_search_item(
    item: dict[str, Any],
    *,
    from_scraped_embed: bool = False,
) -> YouTubeCandidate | None:
    """Convert a raw `ytmusicapi.search` dict into a `YouTubeCandidate`."""
    vid = str(item.get("videoId") or "").strip()
    title = str(item.get("title") or "").strip()
    if not (vid and title):
        return None
    raw_artists = item.get("artists") or []
    artist_names = tuple(
        str(a.get("name") or "").strip()
        for a in raw_artists
        if isinstance(a, dict) and str(a.get("name") or "").strip()
    )
    artists_joined = oxford_comma_join(list(artist_names)) if artist_names else ""
    album_obj = item.get("album")
    album_name = str(album_obj.get("name") or "").strip() if isinstance(album_obj, dict) else None
    dur_s = item.get("duration_seconds")
    if not isinstance(dur_s, int) and item.get("duration"):
        parts = str(item["duration"]).split(":")
        if all(p.isdigit() for p in parts):
            if len(parts) == 2:
                dur_s = int(parts[0]) * 60 + int(parts[1])
            elif len(parts) == 3:
                dur_s = int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
    duration_seconds = int(dur_s) if isinstance(dur_s, (int, float)) and dur_s > 0 else None
    explicit = item.get("isExplicit") if isinstance(item.get("isExplicit"), bool) else None
    v_type = str(item.get("videoType") or "UNKNOWN").strip()
    views = str(item.get("views") or "").strip() or None
    is_topic = (
        v_type == "MUSIC_VIDEO_TYPE_ATV"
        and (
            any(_is_topic_channel(a) for a in artist_names)
            or item.get("resultType") == "song"
        )
    ) or any(_is_topic_channel(a) for a in artist_names)
    return YouTubeCandidate(
        video_id=vid,
        title=title,
        artists_or_channel=artists_joined,
        artist_list=artist_names,
        album_name=album_name or None,
        duration_seconds=duration_seconds,
        explicit=explicit,
        video_type=v_type,
        views=views,
        is_topic_art_track=is_topic,
        from_scraped_embed=from_scraped_embed,
    )


def _classify_step5_yt_details_block(det: dict[str, Any]) -> tuple[str, bool] | None:
    """Inspect fetched Step 5 `get_video_details` payload, returning `(reason, is_unavailable)` when broken/blocked.

    Preserves explicit age-gated YouTube videos / Art Tracks (`playability_status == "LOGIN_REQUIRED"`
    with `"confirm your age"` in `playability_reason.lower()` and `oembed_status == 200`), and skips
    transient `ERROR:...` network failures.
    """
    if not det:
        return None
    raw_ps = det.get("playability_status")
    oembed_status = det.get("oembed_status")
    if raw_ps is None and oembed_status is None:
        return None
    ps_status = str(raw_ps or "").strip()
    if ps_status.startswith("ERROR:"):
        return None
    ps_reason = str(det.get("playability_reason") or "").strip()
    reason_lower = ps_reason.lower()

    # Preserve explicit age-gated YouTube videos / Art Tracks with live oEmbed 200
    if (
        ps_status == "LOGIN_REQUIRED"
        and "confirm your age" in reason_lower
        and oembed_status == 200
    ):
        return None

    if (
        ps_status in ("ERROR", "UNPLAYABLE", "LIVE_STREAM_OFFLINE")
        or oembed_status == 404
        or (ps_status == "LOGIN_REQUIRED" and "private" in reason_lower)
    ):
        return (
            f"demoted_unavailable_on_details_check(playability={ps_status or 'none'},oembed={oembed_status})",
            True,
        )

    if oembed_status in (401, 403) or (det.get("playable_in_embed") is False and ps_status == "OK"):
        return (
            (
                f"demoted_unembeddable_on_details_check("
                f"playability={ps_status or 'none'},playable_in_embed={det.get('playable_in_embed')},oembed={oembed_status})"
            ),
            False,
        )

    return None


def parse_yt_details_item(
    details: dict[str, Any],
    *,
    from_scraped_embed: bool = False,
) -> YouTubeCandidate | None:
    """Convert a compact cached `get_song` metadata dict into a `YouTubeCandidate`."""
    vid = str(details.get("video_id") or "").strip()
    title = str(details.get("title") or "").strip()
    if not (vid and title):
        return None
    author = str(details.get("author") or "").strip()
    # Strip ` - Topic` suffix from artist_list when channel is an artist topic channel so artist matching works
    clean_author = _TOPIC_CHANNEL_RE.sub("", author).strip() or author
    dur_raw = details.get("length_seconds")
    dur_s = int(dur_raw) if isinstance(dur_raw, (int, float)) and dur_raw > 0 else None
    v_type = str(details.get("music_video_type") or "UNKNOWN")
    desc = str(details.get("short_description") or "")
    is_topic = (
        _is_topic_channel(author)
        or v_type == "MUSIC_VIDEO_TYPE_ATV"
        or ("Provided to YouTube by" in desc and "Auto-generated by YouTube" in desc)
    )
    views_raw = details.get("view_count")
    views = f"{int(views_raw):,}" if isinstance(views_raw, int) else (str(views_raw) if views_raw else None)
    web_title = str(details.get("oembed_title") or "").strip() or None
    web_channel = str(details.get("oembed_author") or "").strip() or None
    return YouTubeCandidate(
        video_id=vid,
        title=title,
        artists_or_channel=author,
        artist_list=(clean_author,) if clean_author else (),
        album_name=None,
        duration_seconds=dur_s,
        explicit=None,
        video_type=v_type,
        views=views,
        is_topic_art_track=is_topic,
        from_scraped_embed=from_scraped_embed,
        playable_in_embed=details.get("playable_in_embed"),
        playability_status=details.get("playability_status"),
        web_title=web_title,
        web_channel=web_channel,
    )


class ThreadSafeYTMusicFetcher:
    """Thread-local wrapper around unauthenticated `ytmusicapi.YTMusic()` + `httpx` oEmbed checker."""

    def __init__(self, *, max_retries: int = 3, request_pause_s: float = 0.12) -> None:
        self.max_retries = max_retries
        self.request_pause_s = request_pause_s
        self._local = threading.local()

    def _yt(self) -> YTMusic:
        client = getattr(self._local, "yt", None)
        if client is None:
            client = YTMusic()
            self._local.yt = client
        return client

    def _http(self) -> httpx.Client:
        http = getattr(self._local, "http", None)
        if http is None:
            http = httpx.Client(timeout=12.0)
            self._local.http = http
        return http

    def search(self, query: str, *, filter_type: str, limit: int = 8) -> list[dict[str, Any]]:
        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                if self.request_pause_s > 0:
                    time.sleep(self.request_pause_s)
                res = self._yt().search(query, filter=filter_type, limit=limit) or []
                return list(res[:limit])
            except Exception as exc:
                last_exc = exc
                if attempt + 1 < self.max_retries:
                    time.sleep(1.5 * (2**attempt))
                    continue
                raise
        assert last_exc is not None
        raise last_exc

    def get_video_details(self, video_id: str, *, check_oembed: bool = True) -> dict[str, Any]:
        """Fetch compact `get_song` playability/metadata + optional `oembed` verification for `video_id`."""
        import requests

        raw: dict[str, Any] = {}
        for attempt in range(self.max_retries):
            try:
                if self.request_pause_s > 0:
                    time.sleep(self.request_pause_s)
                raw = self._yt().get_song(video_id) or {}
                break
            except (requests.exceptions.ConnectionError, requests.exceptions.Timeout):
                if attempt + 1 < self.max_retries:
                    time.sleep(1.5 * (2**attempt))
                    continue
                raise
            except Exception as exc:  # noqa: BLE001
                if attempt + 1 < self.max_retries:
                    time.sleep(1.5 * (2**attempt))
                    continue
                raw = {"playabilityStatus": {"status": f"ERROR:{type(exc).__name__}"}}

        ps = raw.get("playabilityStatus") or {}
        vd = raw.get("videoDetails") or {}
        mf = (raw.get("microformat") or {}).get("microformatDataRenderer") or {}

        length_raw = vd.get("lengthSeconds")
        length_s = int(length_raw) if str(length_raw or "").isdigit() else None
        views_raw = vd.get("viewCount")
        view_count = int(views_raw) if str(views_raw or "").isdigit() else None

        oembed_code: int | None = None
        oembed_title: str | None = None
        oembed_author: str | None = None
        if check_oembed:
            oemb = self.get_oembed(video_id)
            oembed_code = oemb.get("oembed_status")
            oembed_title = oemb.get("oembed_title")
            oembed_author = oemb.get("oembed_author")

        playable_in_embed = bool(ps.get("playableInEmbed")) and ps.get("status") == "OK"
        if oembed_code is not None and oembed_code in (401, 403, 404):
            playable_in_embed = False

        return {
            "video_id": video_id,
            "title": vd.get("title") or mf.get("title"),
            "author": vd.get("author"),
            "channel_id": vd.get("channelId"),
            "length_seconds": length_s,
            "view_count": view_count,
            "is_live_content": bool(vd.get("isLiveContent")),
            "music_video_type": vd.get("musicVideoType"),
            "short_description": (vd.get("shortDescription") or "")[:500],
            "publish_date": mf.get("publishDate"),
            "unlisted": mf.get("unlisted"),
            "playability_status": ps.get("status"),
            "playability_reason": ps.get("reason"),
            "playable_in_embed": playable_in_embed,
            "oembed_status": oembed_code,
            "oembed_title": oembed_title,
            "oembed_author": oembed_author,
        }

    def get_oembed(self, video_id: str) -> dict[str, Any]:
        """Fetch lightweight YouTube Web JSON oEmbed metadata (`title`, `author_name`, `status`)."""
        try:
            r = self._http().get(
                "https://www.youtube.com/oembed",
                params={
                    "url": f"https://www.youtube.com/watch?v={video_id}",
                    "format": "json",
                },
            )
            code = r.status_code
            if code == 200:
                payload = r.json()
                return {
                    "oembed_status": 200,
                    "oembed_title": str(payload.get("title") or "").strip() or None,
                    "oembed_author": str(payload.get("author_name") or "").strip() or None,
                }
            return {"oembed_status": code, "oembed_title": None, "oembed_author": None}
        except Exception:  # noqa: BLE001
            return {"oembed_status": None, "oembed_title": None, "oembed_author": None}


def fetch_ytm_searches_batch(
    fetcher: ThreadSafeYTMusicFetcher | None,
    queries: list[str],
    cache: JsonDiskCache,
    stats: Counter[str],
    *,
    filter_type: str,
    limit: int = 8,
    max_workers: int = 4,
) -> dict[str, list[dict[str, Any]]]:
    """Run cached `ytmusicapi.search(..., filter=filter_type)` calls with bounded concurrency."""
    unique_queries: list[str] = []
    seen: set[str] = set()
    for q in queries:
        cleaned = " ".join(q.strip().split())
        if cleaned and cleaned.casefold() not in seen:
            seen.add(cleaned.casefold())
            unique_queries.append(cleaned)

    out: dict[str, list[dict[str, Any]]] = {}
    missing: list[str] = []
    prefix = f"ytm_{filter_type}"

    for q in unique_queries:
        key = f"{filter_type}:{limit}:{q.casefold()}"
        if cache.has(key):
            stats[f"{prefix}_cache_hits"] += 1
            out[q.casefold()] = list(cache.get(key) or [])
        else:
            missing.append(q)

    if missing:
        if fetcher is None:
            stats[f"{prefix}_offline_misses"] += len(missing)
            for q in missing:
                out[q.casefold()] = []
        else:
            try:
                with ThreadPoolExecutor(max_workers=max_workers) as pool:
                    fut_map = {
                        pool.submit(fetcher.search, q, filter_type=filter_type, limit=limit): q
                        for q in missing
                    }
                    for fut in as_completed(fut_map):
                        q = fut_map[fut]
                        items = fut.result()
                        stats[f"{prefix}_api_calls"] += 1
                        key = f"{filter_type}:{limit}:{q.casefold()}"
                        cache.put(key, items)
                        out[q.casefold()] = items
            finally:
                cache.save()

    return out


def fetch_yt_video_details_batch(
    fetcher: ThreadSafeYTMusicFetcher | None,
    video_ids: list[str],
    details_cache: JsonDiskCache,
    stats: Counter[str],
    *,
    check_oembed: bool = True,
    max_workers: int = 6,
) -> dict[str, dict[str, Any]]:
    """Fetch and cache compact `get_song` + `oembed` details for `video_ids`."""
    unique_ids: list[str] = []
    seen: set[str] = set()
    for vid in video_ids:
        cleaned = str(vid or "").strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            unique_ids.append(cleaned)

    out: dict[str, dict[str, Any]] = {}
    missing: list[str] = []

    for vid in unique_ids:
        key = f"vid:{vid}"
        if details_cache.has(key):
            cached = details_cache.get(key) or {}
            has_oembed = cached.get("oembed_status") is not None and (
                "oembed_title" in cached or cached.get("oembed_status") != 200
            )
            if not check_oembed or has_oembed:
                stats["yt_details_cache_hits"] += 1
                out[vid] = cached
                continue
        missing.append(vid)

    if missing:
        if fetcher is None:
            stats["yt_details_offline_misses"] += len(missing)
            for vid in missing:
                out[vid] = details_cache.get(f"vid:{vid}") or {}
        else:
            # Separate IDs that only need oembed title backfill from IDs needing full get_song
            oembed_only: list[str] = []
            full_fetch: list[str] = []
            for vid in missing:
                existing = details_cache.get(f"vid:{vid}")
                if isinstance(existing, dict) and existing.get("video_id"):
                    oembed_only.append(vid)
                else:
                    full_fetch.append(vid)

            try:
                if oembed_only:
                    with ThreadPoolExecutor(max_workers=16) as pool:
                        fut_o = {pool.submit(fetcher.get_oembed, vid): vid for vid in oembed_only}
                        for fut in as_completed(fut_o):
                            vid = fut_o[fut]
                            oemb = fut.result()
                            stats["yt_oembed_backfill_calls"] += 1
                            merged = dict(details_cache.get(f"vid:{vid}") or {})
                            merged.update(oemb)
                            if oemb.get("oembed_status") in (401, 403, 404):
                                merged["playable_in_embed"] = False
                            details_cache.put(f"vid:{vid}", merged)
                            details_cache.put(f"oembed:{vid}", oemb)
                            out[vid] = merged

                if full_fetch:
                    with ThreadPoolExecutor(max_workers=max_workers) as pool:
                        fut_map = {
                            pool.submit(fetcher.get_video_details, vid, check_oembed=check_oembed): vid
                            for vid in full_fetch
                        }
                        for fut in as_completed(fut_map):
                            vid = fut_map[fut]
                            info = fut.result()
                            stats["yt_details_api_calls"] += 1
                            details_cache.put(f"vid:{vid}", info)
                            if check_oembed and info.get("oembed_status") is not None:
                                details_cache.put(
                                    f"oembed:{vid}",
                                    {
                                        "oembed_status": info.get("oembed_status"),
                                        "oembed_title": info.get("oembed_title"),
                                        "oembed_author": info.get("oembed_author"),
                                    },
                                )
                            out[vid] = info
            finally:
                details_cache.save()

    return out


def fetch_yt_oembed_batch(
    fetcher: ThreadSafeYTMusicFetcher | None,
    video_ids: list[str],
    details_cache: JsonDiskCache,
    stats: Counter[str],
    *,
    max_workers: int = 16,
) -> dict[str, dict[str, Any]]:
    """Fetch and cache lightweight YouTube Web `oembed` metadata (`oembed_title`, `oembed_author`, `oembed_status`)."""
    unique_ids: list[str] = []
    seen: set[str] = set()
    for vid in video_ids:
        cleaned = str(vid or "").strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            unique_ids.append(cleaned)

    out: dict[str, dict[str, Any]] = {}
    missing: list[str] = []

    for vid in unique_ids:
        o_cached = details_cache.get(f"oembed:{vid}")
        if isinstance(o_cached, dict) and o_cached.get("oembed_status") is not None:
            stats["yt_oembed_cache_hits"] += 1
            out[vid] = o_cached
            continue
        v_cached = details_cache.get(f"vid:{vid}")
        if (
            isinstance(v_cached, dict)
            and v_cached.get("oembed_status") is not None
            and ("oembed_title" in v_cached or v_cached.get("oembed_status") != 200)
        ):
            stats["yt_oembed_cache_hits"] += 1
            out[vid] = {
                "oembed_status": v_cached.get("oembed_status"),
                "oembed_title": v_cached.get("oembed_title"),
                "oembed_author": v_cached.get("oembed_author"),
            }
            continue
        missing.append(vid)

    if missing:
        if fetcher is None:
            stats["yt_oembed_offline_misses"] += len(missing)
            for vid in missing:
                out[vid] = {}
        else:
            try:
                with ThreadPoolExecutor(max_workers=max_workers) as pool:
                    fut_map = {pool.submit(fetcher.get_oembed, vid): vid for vid in missing}
                    for fut in as_completed(fut_map):
                        vid = fut_map[fut]
                        oemb = fut.result()
                        stats["yt_oembed_api_calls"] += 1
                        details_cache.put(f"oembed:{vid}", oemb)
                        existing_v = details_cache.get(f"vid:{vid}")
                        if isinstance(existing_v, dict) and existing_v.get("video_id"):
                            merged = dict(existing_v)
                            merged.update(oemb)
                            if oemb.get("oembed_status") in (401, 403, 404):
                                merged["playable_in_embed"] = False
                            details_cache.put(f"vid:{vid}", merged)
                        out[vid] = oemb
            finally:
                details_cache.save()

    return out


_AUDIO_ONLY_TAG_RE = re.compile(
    r"(?:\bofficial\s+audio\b|[\(\[]\s*audio(?:\s+only)?\s*[\)\]])",
    re.IGNORECASE,
)
_LYRIC_TAG_RE = re.compile(r"\b(?:lyrics?|lyric|letras?)\b", re.IGNORECASE)
_EXPLICIT_MV_TAG_RE = re.compile(
    r"(?:\bofficial\s+(?:music\s+)?video\b|[\(\[]\s*music\s+video\s*[\)\]])",
    re.IGNORECASE,
)


def _video_presentation_tier(cand: YouTubeCandidate) -> int:
    """Rank official video presentation format from true Official MV (4) down to Audio upload (0)."""
    effective = (cand.web_title or cand.title).strip().casefold()
    if _AUDIO_ONLY_TAG_RE.search(effective):
        return 0
    if _LYRIC_TAG_RE.search(effective):
        return 1
    if "visualizer" in effective or "visualiser" in effective:
        return 2
    if _EXPLICIT_MV_TAG_RE.search(effective):
        return 4
    return 3


def score_ytm_song_candidate(
    query: MatchQuery,
    cand: YouTubeCandidate,
    verifier: RapidFuzzMatchVerifier,
    *,
    prefer_explicit: bool,
    ref_duration_s: float | None,
) -> tuple[float, str, tuple[str, ...]]:
    """Deterministically score a YouTube Music audio candidate (`filter='songs'`)."""
    rf = verifier.verify_match(query, cand.to_track_candidate(query.artist))
    warnings = list(rf.warnings)
    score = rf.probability

    if _UNOFFICIAL_TITLE_HINTS_RE.search(cand.title) and not _UNOFFICIAL_TITLE_HINTS_RE.search(query.title):
        warnings.append("unofficial_title_hint")
        score = min(score, 0.45)

    if ref_duration_s and cand.duration_seconds:
        diff_s = abs(cand.duration_seconds - ref_duration_s)
        if diff_s > 25.0:
            warnings.append(f"duration_diff_{diff_s:.0f}s")
            score = min(score, 0.80)
        elif diff_s > 10.0:
            warnings.append(f"duration_diff_{diff_s:.0f}s")
            score = min(score, 0.91)

    tie_bonus = 0.0
    if cand.video_type == "MUSIC_VIDEO_TYPE_ATV":
        tie_bonus += 0.004
    if prefer_explicit and cand.explicit is True:
        tie_bonus += 0.004
    elif not prefer_explicit and cand.explicit is False:
        tie_bonus += 0.001
    if ref_duration_s and cand.duration_seconds and abs(cand.duration_seconds - ref_duration_s) <= 3.0:
        tie_bonus += 0.002

    return round(min(1.0, score + tie_bonus), 5), rf.reason, tuple(warnings)


def score_yt_video_candidate(
    query: MatchQuery,
    cand: YouTubeCandidate,
    verifier: RapidFuzzMatchVerifier,
    *,
    ref_duration_s: float | None,
) -> tuple[float, str, tuple[str, ...]]:
    """Deterministically score a YouTube Video candidate (`filter='videos'` + scraped embeds).

    Rejects auto-generated `'- Topic'` Art Tracks (`is_topic_art_track=True`) so `video_id` stays
    strictly null when no real music video / official artist-or-label video exists.
    """
    if cand.is_topic_art_track or cand.video_type == "MUSIC_VIDEO_TYPE_ATV":
        return 0.0, "topic_art_track_excluded_from_video_id", ("topic_art_track",)

    if cand.playability_status and cand.playability_status != "OK":
        return 0.0, f"unplayable({cand.playability_status})", ("unplayable",)

    if cand.playable_in_embed is False:
        return 0.0, "unembeddable", ("unembeddable",)

    effective_raw_title = cand.web_title or cand.title
    rf = verifier.verify_match(query, cand.to_track_candidate(query.artist, prefer_web_title=True))
    warnings = list(rf.warnings)
    title_cf = effective_raw_title.strip().casefold()
    query_title_cf = query.title.casefold()

    if _UNOFFICIAL_TITLE_HINTS_RE.search(title_cf) and not _UNOFFICIAL_TITLE_HINTS_RE.search(query_title_cf):
        warnings.append("unofficial_title_hint")
        return 0.20, "unofficial_title_hint", tuple(warnings)

    if _TEASER_RE.search(title_cf) and not _TEASER_RE.search(query_title_cf):
        warnings.append("teaser")
        return 0.25, "teaser_video", tuple(warnings)

    if _LIVE_RE.search(title_cf) and not _LIVE_RE.search(query_title_cf):
        warnings.append("unrequested_live")
    if _REMIX_RE.search(title_cf) and not _REMIX_RE.search(query_title_cf):
        warnings.append("unrequested_remix")
    if _ALT_VERSION_RE.search(title_cf) and not _ALT_VERSION_RE.search(query_title_cf):
        warnings.append("unrequested_alt_version")

    # Channel vs. artist similarity: on YouTube Videos, `cand.web_channel` (`oembed_author`) is the
    # true YouTube uploader channel, whereas `cand.artists_or_channel` from `ytmusicapi.search` can
    # reflect YTM Content-ID artist linking even on 3rd-party lyric re-upload channels.
    artist_primary = re.split(r",|&|\bfeat\.?\b", query.artist, maxsplit=1)[0].strip()
    if artist_primary == "@":
        artist_alnum = "@"
        title_alnum = effective_raw_title
        uploader_channel = (cand.web_channel or cand.artists_or_channel).strip()
        channel_alnum = uploader_channel
    else:
        artist_alnum = re.sub(r"[^a-z0-9]", "", _fold_text(artist_primary)) if artist_primary else ""
        title_alnum = re.sub(r"[^a-z0-9]", "", _fold_text(effective_raw_title))
        uploader_channel = (cand.web_channel or cand.artists_or_channel).strip()
        channel_alnum = re.sub(r"[^a-z0-9]", "", _fold_text(uploader_channel))
    artist_in_raw_title = bool(artist_alnum and artist_alnum in title_alnum)
    artist_in_channel = bool(artist_alnum and artist_alnum in channel_alnum)

    if not artist_in_channel and _LYRIC_TAG_RE.search(title_cf) and "official lyric" not in title_cf:
        warnings.append("third_party_lyric_channel")
        return 0.35, "third_party_lyric_channel", tuple(warnings)

    score = rf.probability
    if artist_in_channel and score < 0.95 and (
        "vevo" in uploader_channel.casefold()
        or cand.video_type in ("MUSIC_VIDEO_TYPE_OMV", "MUSIC_VIDEO_TYPE_OFFICIAL_SOURCE_MUSIC")
    ):
        # Handle artist VEVO/OMV channels with handle suffixes or jammed spacing (e.g. `FloLikeThisVEVO`, `MikeDMusicVEVO`)
        ch_tc = TrackCandidate(
            platform="youtube",
            track_id=cand.video_id,
            title=_clean_video_title_for_matching(effective_raw_title, query.artist),
            artist_names=(query.artist,),
        )
        score = max(score, verifier.verify_match(query, ch_tc).probability)
    elif not artist_in_channel and artist_in_raw_title:
        # Re-verify using target artist so label-channel videos with `Artist - Title` aren't crushed to 0.30
        label_tc = TrackCandidate(
            platform="youtube",
            track_id=cand.video_id,
            title=_clean_video_title_for_matching(effective_raw_title, query.artist),
            artist_names=(query.artist,),
        )
        rf_title = verifier.verify_match(query, label_tc)
        # Cap deterministic score at 0.92 for non-artist channels so Jev confirms channel authority!
        score = max(score, min(0.92, rf_title.probability * 0.94))
        warnings.append("non_artist_channel")

    if cand.duration_seconds is not None:
        if cand.duration_seconds < 55 and (not ref_duration_s or ref_duration_s >= 75):
            warnings.append(f"too_short_{cand.duration_seconds}s")
            score = min(score, 0.40)
        elif ref_duration_s and cand.duration_seconds > ref_duration_s + 240:
            warnings.append(f"much_longer_{cand.duration_seconds}s")
            score = min(score, 0.70)

    # Video presentation quality tie-breakers (Official MV > Visualizer > Lyric/Audio)
    adj = 0.0
    if cand.video_type == "MUSIC_VIDEO_TYPE_OMV":
        adj += 0.015
    tier = _video_presentation_tier(cand)
    if tier == 4:
        adj += 0.010
    elif tier == 2:
        adj -= 0.008
    elif tier == 1:
        adj -= 0.015
    elif tier == 0:
        adj -= 0.025
    if cand.from_scraped_embed:
        adj += 0.003

    if "unrequested_live" in warnings or "unrequested_remix" in warnings:
        score = min(score, 0.55)
    elif "unrequested_alt_version" in warnings:
        score = min(score, 0.65)

    return round(max(0.0, min(1.0, score + adj)), 5), rf.reason, tuple(warnings)


def build_ytm_song_systemone_payload(
    *,
    artist: str,
    title: str,
    prefer_explicit: bool,
    ref_duration_s: float | None,
    review_text: str | None,
    candidates: list[YouTubeCandidate],
    target_year: int = 2026,
    model: str = "jev-latest",
) -> dict[str, Any]:
    """Build `/v1/systemone` payload for YouTube Music audio (`music_id`) selection & verification."""
    state_obj = {
        "target_song": {
            "artist": artist,
            "title": title,
            "prefer_explicit": prefer_explicit,
            "reference_duration_s": round(ref_duration_s, 1) if ref_duration_s else None,
            "list_year": target_year,
            "review_excerpt": abbreviate_review_text(review_text, max_chars=2500),
        },
        "ytm_song_candidates": [
            {
                "id": f"cand_{idx}",
                "artists": list(c.artist_list) or [c.artists_or_channel],
                "title": c.title,
                "album": c.album_name,
                "duration_s": c.duration_seconds,
                "explicit": c.explicit,
                "video_type": c.video_type,
                "views": c.views,
            }
            for idx, c in enumerate(candidates, start=1)
        ],
    }

    criteria: dict[str, str] = {}
    for idx, c in enumerate(candidates, start=1):
        dur_str = f"{c.duration_seconds}s" if c.duration_seconds else "unknown"
        criteria[f"cand_{idx}"] = (
            f"{c.artists_or_channel} — {c.title} "
            f"[album: {c.album_name or 'n/a'}] "
            f"(type: {c.video_type}, explicit: {c.explicit}, duration: {dur_str})"
        )
    criteria["none"] = (
        "None of the candidates is the target song (missing from YouTube Music, wrong song, "
        "cover/karaoke, or unrequested live/remix with no studio match)"
    )

    return {
        "model": model,
        "state": json.dumps(state_obj, ensure_ascii=False, separators=(",", ":")),
        "questions": {
            "best_candidate": {
                "type": "choice",
                "instructions": make_ytm_best_candidate_instructions(target_year),
                "criteria": criteria,
            },
            "is_same_song": {
                "type": "noul",
                "instructions": YTM_SONG_IS_SAME_INSTRUCTIONS,
            },
            "is_studio_audio": {
                "type": "noul",
                "instructions": YTM_SONG_IS_STUDIO_INSTRUCTIONS,
            },
        },
    }


def build_yt_video_systemone_payload(
    *,
    artist: str,
    title: str,
    ref_duration_s: float | None,
    review_text: str | None,
    candidates: list[YouTubeCandidate],
    target_year: int = 2026,
    model: str = "jev-latest",
) -> dict[str, Any]:
    """Build `/v1/systemone` payload for Official YouTube Video (`video_id`) selection & verification."""
    def _display_video_channel(c: YouTubeCandidate) -> str:
        if c.web_channel and c.web_channel.casefold() != c.artists_or_channel.casefold():
            return f"{c.artists_or_channel} ({c.web_channel})" if c.artists_or_channel else c.web_channel
        return c.artists_or_channel or (c.web_channel or "")

    def _display_video_title(c: YouTubeCandidate) -> str:
        return c.web_title or c.title

    state_obj = {
        "target_song": {
            "artist": artist,
            "title": title,
            "reference_audio_duration_s": round(ref_duration_s, 1) if ref_duration_s else None,
            "list_year": target_year,
            "review_excerpt": abbreviate_review_text(review_text, max_chars=2500),
        },
        "youtube_video_candidates": [
            {
                "id": f"cand_{idx}",
                "channel": _display_video_channel(c),
                "title": _display_video_title(c),
                "duration_s": c.duration_seconds,
                "video_type": c.video_type,
                "views": c.views,
                "is_topic_art_track": c.is_topic_art_track,
                "embedded_by_critic_review": c.from_scraped_embed,
                "playable_in_embed": c.playable_in_embed,
            }
            for idx, c in enumerate(candidates, start=1)
        ],
    }

    criteria: dict[str, str] = {}
    for idx, c in enumerate(candidates, start=1):
        dur_str = f"{c.duration_seconds}s" if c.duration_seconds else "unknown"
        criteria[f"cand_{idx}"] = (
            f"channel='{_display_video_channel(c)}' | title='{_display_video_title(c)}' "
            f"(type: {c.video_type}, duration: {dur_str}, views: {c.views or 'n/a'}, "
            f"topic_art_track: {c.is_topic_art_track}, critic_embed: {c.from_scraped_embed})"
        )
    criteria["none"] = (
        "No genuine official artist/VEVO/record-label YouTube video exists among the candidates "
        "(only '- Topic' static audio art tracks, unauthorized fan re-uploads, covers, teasers, "
        "unrequested live clips, or wrong songs)"
    )

    return {
        "model": model,
        "state": json.dumps(state_obj, ensure_ascii=False, separators=(",", ":")),
        "questions": {
            "best_candidate": {
                "type": "choice",
                "instructions": make_yt_video_best_candidate_instructions(target_year),
                "criteria": criteria,
            },
            "is_same_song": {
                "type": "noul",
                "instructions": YT_VIDEO_IS_SAME_INSTRUCTIONS,
            },
            "is_official_video": {
                "type": "noul",
                "instructions": YT_VIDEO_IS_OFFICIAL_INSTRUCTIONS,
            },
        },
    }


@dataclass
class YouTubeSongResolution:
    """Resolved YouTube Music Audio (`music_id`) outcome for one canonical song."""

    canonical_id: str
    status: str  # "accepted" | "review" | "missing" | "override" | "override_skip"
    youtube_music_id: str | None
    ytm_artist: str | None = None
    ytm_title: str | None = None
    ytm_duration_s: int | None = None
    ytm_explicit: bool | None = None
    ytm_video_type: str | None = None
    ytm_embeddable: bool | None = None
    heuristic_score: float = 0.0
    jev_choice: str = "none"
    jev_same_prob: float = 0.0
    jev_studio_prob: float = 0.0
    scraped_ytm_check: str | None = None
    notes: str = ""


@dataclass
class YouTubeVideoResolution:
    """Resolved Official YouTube Video (`video_id`) outcome for one canonical song."""

    canonical_id: str
    status: str  # "accepted" | "review" | "no_official_video" | "override" | "override_skip"
    youtube_video_id: str | None
    ytv_channel: str | None = None
    ytv_title: str | None = None
    ytv_duration_s: int | None = None
    ytv_video_type: str | None = None
    ytv_embeddable: bool | None = None
    heuristic_score: float = 0.0
    jev_choice: str = "none"
    jev_same_prob: float = 0.0
    jev_official_prob: float = 0.0
    scraped_yt_check: str | None = None
    notes: str = ""


def hydrate_youtube_for_songs(
    songs: list[dict[str, Any]],
    *,
    fetcher: ThreadSafeYTMusicFetcher | None,
    songs_cache: JsonDiskCache,
    videos_cache: JsonDiskCache,
    details_cache: JsonDiskCache,
    jev_songs_client: SystemOneClient | None,
    jev_videos_client: SystemOneClient | None,
    stats: Counter[str],
    target_year: int = 2026,
    max_yt_workers: int = 4,
    max_jev_workers: int = 10,
    offline_only: bool = False,
) -> tuple[dict[str, YouTubeSongResolution], dict[str, YouTubeVideoResolution]]:
    """Hydrate both YouTube Music (`music_id`) and Official YouTube Video (`video_id`, null if none) for `songs`.

    Each dict in `songs` expects:
      - `canonical_id`, `canonical_artist`, `canonical_title`
      - `spotify_explicit` (bool), `ref_duration_s` (float | None)
      - `review_text` (str | None)
      - `scraped_youtube_ids` (list[str]), `scraped_youtube_music_ids` (list[str])
      - `override_youtube_music_id` (str | None: 11-char ID or `'none'`)
      - `override_youtube_video_id` (str | None: 11-char ID or `'none'`)
    """
    verifier = RapidFuzzMatchVerifier()
    song_resolutions: dict[str, YouTubeSongResolution] = {}
    video_resolutions: dict[str, YouTubeVideoResolution] = {}

    # 1. Batch-run primary YTM song queries and YTM video queries
    song_queries: list[str] = []
    video_queries: list[str] = []
    scraped_detail_ids: list[str] = []

    for s in songs:
        artist = str(s["canonical_artist"])
        title = str(s["canonical_title"])
        ov_ytm = (s.get("override_youtube_music_id") or "").strip()
        ov_ytv = (s.get("override_youtube_video_id") or "").strip()

        if not ov_ytm:
            song_queries.append(f"{artist} {title}")
        elif ov_ytm.casefold() != "none":
            scraped_detail_ids.append(ov_ytm)

        if not ov_ytv:
            video_queries.append(f"{artist} {title} official video")
        elif ov_ytv.casefold() != "none":
            scraped_detail_ids.append(ov_ytv)

        for sc_id in s.get("scraped_youtube_ids") or []:
            if sc_id:
                scraped_detail_ids.append(str(sc_id))
        for sc_mid in s.get("scraped_youtube_music_ids") or []:
            if sc_mid:
                scraped_detail_ids.append(str(sc_mid))

    song_search_map = fetch_ytm_searches_batch(
        fetcher,
        song_queries,
        songs_cache,
        stats,
        filter_type="songs",
        limit=8,
        max_workers=max_yt_workers,
    )
    video_search_map = fetch_ytm_searches_batch(
        fetcher,
        video_queries,
        videos_cache,
        stats,
        filter_type="videos",
        limit=8,
        max_workers=max_yt_workers,
    )

    # Backfill `get_song` metadata before scoring/Jev for any `ytmusicapi.search()` result card
    # where YouTube omitted `artists` or `videoType`
    for items in song_search_map.values():
        for it in (items or [])[:6]:
            if not it.get("artists") and it.get("videoId"):
                scraped_detail_ids.append(str(it["videoId"]))
    for items in video_search_map.values():
        for it in (items or [])[:6]:
            if (not it.get("artists") or not it.get("videoType")) and it.get("videoId"):
                scraped_detail_ids.append(str(it["videoId"]))

    details_map = fetch_yt_video_details_batch(
        fetcher,
        scraped_detail_ids,
        details_cache,
        stats,
        check_oembed=True,
        max_workers=max_yt_workers + 2,
    )

    def _backfill_candidate_from_details(
        cand: YouTubeCandidate,
        det: dict[str, Any],
        *,
        for_song_pool: bool,
    ) -> YouTubeCandidate:
        author = str(det.get("author") or "").strip()
        clean_author = _TOPIC_CHANNEL_RE.sub("", author).strip() or author
        new_artists_or_channel = cand.artists_or_channel
        new_artist_list = cand.artist_list
        if not new_artists_or_channel and author:
            if for_song_pool:
                new_artists_or_channel = clean_author
                new_artist_list = (clean_author,) if clean_author else ()
            else:
                new_artists_or_channel = author
                new_artist_list = (clean_author,) if clean_author else ()

        det_vtype = str(det.get("music_video_type") or "").strip()
        new_vtype = (
            det_vtype
            if (cand.video_type in ("", "UNKNOWN") and det_vtype)
            else cand.video_type
        )
        short_desc = str(det.get("short_description") or "")
        new_is_topic = (
            cand.is_topic_art_track
            or _is_topic_channel(author)
            or new_vtype == "MUSIC_VIDEO_TYPE_ATV"
            or ("Provided to YouTube by" in short_desc and "Auto-generated by YouTube" in short_desc)
        )
        new_dur = cand.duration_seconds or det.get("length_seconds")
        return YouTubeCandidate(
            video_id=cand.video_id,
            title=cand.title,
            artists_or_channel=new_artists_or_channel,
            artist_list=new_artist_list,
            album_name=cand.album_name,
            duration_seconds=new_dur,
            explicit=cand.explicit,
            video_type=new_vtype,
            views=cand.views,
            is_topic_art_track=new_is_topic,
            from_scraped_embed=cand.from_scraped_embed,
            playable_in_embed=(
                det.get("playable_in_embed")
                if cand.playable_in_embed is None and not for_song_pool
                else cand.playable_in_embed
            ),
            playability_status=(
                det.get("playability_status")
                if cand.playability_status is None and not for_song_pool
                else cand.playability_status
            ),
            web_title=(
                str(det.get("oembed_title") or "").strip() or cand.web_title
                if not for_song_pool
                else cand.web_title
            ),
            web_channel=(
                str(det.get("oembed_author") or "").strip() or cand.web_channel
                if not for_song_pool
                else cand.web_channel
            ),
        )

    # 2. Build candidate lists per song for YTM Audio and YT Video
    song_cands_by_cid: dict[str, list[YouTubeCandidate]] = {}
    video_cands_by_cid: dict[str, list[YouTubeCandidate]] = {}

    for s in songs:
        cid = str(s["canonical_id"])
        artist = str(s["canonical_artist"])
        title = str(s["canonical_title"])
        ov_ytm = (s.get("override_youtube_music_id") or "").strip()
        ov_ytv = (s.get("override_youtube_video_id") or "").strip()

        # --- Handle YTM Audio overrides or candidate pool ---
        if ov_ytm.casefold() == "none":
            stats["ytm_override_skip"] += 1
            song_resolutions[cid] = YouTubeSongResolution(
                canonical_id=cid,
                status="override_skip",
                youtube_music_id=None,
                notes="manual_override_none",
            )
        elif ov_ytm:
            stats["ytm_override_id"] += 1
            det = details_map.get(ov_ytm) or {}
            song_resolutions[cid] = YouTubeSongResolution(
                canonical_id=cid,
                status="override",
                youtube_music_id=ov_ytm,
                ytm_artist=det.get("author"),
                ytm_title=det.get("title"),
                ytm_duration_s=det.get("length_seconds"),
                ytm_video_type=det.get("music_video_type"),
                ytm_embeddable=det.get("playable_in_embed"),
                heuristic_score=1.0,
                notes="manual_override_id",
            )
        else:
            q_key = " ".join(f"{artist} {title}".split()).casefold()
            raw_s = song_search_map.get(q_key) or []
            s_pool: list[YouTubeCandidate] = []
            seen_s: set[str] = set()
            for item in raw_s:
                parsed = parse_ytm_search_item(item)
                if parsed and parsed.video_id not in seen_s:
                    if not parsed.artists_or_channel and parsed.video_id in details_map:
                        parsed = _backfill_candidate_from_details(
                            parsed,
                            details_map[parsed.video_id],
                            for_song_pool=True,
                        )
                    seen_s.add(parsed.video_id)
                    s_pool.append(parsed)
                if len(s_pool) >= 6:
                    break
            for sc_mid in s.get("scraped_youtube_music_ids") or []:
                if sc_mid and sc_mid not in seen_s and details_map.get(sc_mid):
                    parsed_sc = parse_yt_details_item(details_map[sc_mid], from_scraped_embed=True)
                    if parsed_sc:
                        seen_s.add(sc_mid)
                        s_pool.append(parsed_sc)
            song_cands_by_cid[cid] = s_pool

        # --- Handle YT Video overrides or candidate pool ---
        if ov_ytv.casefold() == "none":
            stats["ytv_override_skip"] += 1
            video_resolutions[cid] = YouTubeVideoResolution(
                canonical_id=cid,
                status="override_skip",
                youtube_video_id=None,
                notes="manual_override_none",
            )
        elif ov_ytv:
            stats["ytv_override_id"] += 1
            det = details_map.get(ov_ytv) or {}
            video_resolutions[cid] = YouTubeVideoResolution(
                canonical_id=cid,
                status="override",
                youtube_video_id=ov_ytv,
                ytv_channel=det.get("author"),
                ytv_title=det.get("title"),
                ytv_duration_s=det.get("length_seconds"),
                ytv_video_type=det.get("music_video_type"),
                ytv_embeddable=det.get("playable_in_embed"),
                heuristic_score=1.0,
                notes="manual_override_id",
            )
        else:
            vq_key = " ".join(f"{artist} {title} official video".split()).casefold()
            raw_v = video_search_map.get(vq_key) or []
            scraped_set = {str(x) for x in (s.get("scraped_youtube_ids") or []) if x}
            v_pool: list[YouTubeCandidate] = []
            seen_v: set[str] = set()
            for item in raw_v:
                vid_id = str(item.get("videoId") or "").strip()
                parsed = parse_ytm_search_item(item, from_scraped_embed=(vid_id in scraped_set))
                if parsed and parsed.video_id not in seen_v:
                    if parsed.video_id in details_map:
                        parsed = _backfill_candidate_from_details(
                            parsed,
                            details_map[parsed.video_id],
                            for_song_pool=False,
                        )
                    if not parsed.is_topic_art_track and parsed.video_type != "MUSIC_VIDEO_TYPE_ATV":
                        seen_v.add(parsed.video_id)
                        v_pool.append(parsed)
                if len(v_pool) >= 5:
                    break

            # Append scraped YouTube video candidates (if playable & not a Topic Art Track) so Jev cross-checks them!
            for sc_id in s.get("scraped_youtube_ids") or []:
                if sc_id and sc_id not in seen_v and details_map.get(sc_id):
                    det = details_map[sc_id]
                    if det.get("playability_status") == "OK":
                        parsed_sc = parse_yt_details_item(det, from_scraped_embed=True)
                        if parsed_sc and not parsed_sc.is_topic_art_track:
                            seen_v.add(sc_id)
                            v_pool.append(parsed_sc)
            video_cands_by_cid[cid] = v_pool[:7]

    # 2B. Enrich all YT Video candidates with unstripped YouTube Web `oembed` titles (`(Lyric Video)`,
    # `[Official Visualizer]`, `[Official Music Video]`) and drop unembeddable (`401/403/404`) candidates
    # BEFORE building Jev video prompts or running deterministic scoring.
    all_v_cand_ids = [
        c.video_id
        for cands in video_cands_by_cid.values()
        for c in cands
        if c.web_title is None or c.playable_in_embed is None
    ]
    if all_v_cand_ids:
        oembed_map = fetch_yt_oembed_batch(
            fetcher,
            all_v_cand_ids,
            details_cache,
            stats,
            max_workers=16,
        )
        for cid, v_pool in list(video_cands_by_cid.items()):
            enriched_pool: list[YouTubeCandidate] = []
            for cand in v_pool:
                oemb = oembed_map.get(cand.video_id) or {}
                o_status = oemb.get("oembed_status")
                new_playable = cand.playable_in_embed
                if o_status in (401, 403, 404):
                    new_playable = False
                elif o_status == 200 and new_playable is None:
                    new_playable = True
                if new_playable is False:
                    continue
                new_wtitle = str(oemb.get("oembed_title") or "").strip() or cand.web_title
                new_wchan = str(oemb.get("oembed_author") or "").strip() or cand.web_channel
                if (
                    new_playable != cand.playable_in_embed
                    or new_wtitle != cand.web_title
                    or new_wchan != cand.web_channel
                ):
                    cand = YouTubeCandidate(
                        video_id=cand.video_id,
                        title=cand.title,
                        artists_or_channel=cand.artists_or_channel,
                        artist_list=cand.artist_list,
                        album_name=cand.album_name,
                        duration_seconds=cand.duration_seconds,
                        explicit=cand.explicit,
                        video_type=cand.video_type,
                        views=cand.views,
                        is_topic_art_track=cand.is_topic_art_track,
                        from_scraped_embed=cand.from_scraped_embed,
                        playable_in_embed=new_playable,
                        playability_status=cand.playability_status,
                        web_title=new_wtitle,
                        web_channel=new_wchan,
                    )
                enriched_pool.append(cand)
            video_cands_by_cid[cid] = enriched_pool

    # 3. Run Jev full second-opinion checks on YTM Songs and YouTube Videos concurrently
    jev_song_resps: dict[str, dict[str, Any]] = {}
    if jev_songs_client is not None:
        s_tasks: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
        for s in songs:
            cid = str(s["canonical_id"])
            cands = song_cands_by_cid.get(cid) or []
            if not cands:
                continue
            payload = build_ytm_song_systemone_payload(
                artist=str(s["canonical_artist"]),
                title=str(s["canonical_title"]),
                prefer_explicit=bool(s.get("spotify_explicit", False)),
                ref_duration_s=s.get("ref_duration_s"),
                review_text=s.get("review_text"),
                candidates=cands,
                target_year=target_year,
                model=jev_songs_client.model,
            )
            meta = {
                "service": "youtube_music",
                "canonical_id": cid,
                "artist": str(s["canonical_artist"]),
                "title": str(s["canonical_title"]),
                "candidate_count": len(cands),
            }
            s_tasks.append((cid, payload, meta))

        try:
            with ThreadPoolExecutor(max_workers=max_jev_workers) as pool:
                fut_map = {
                    pool.submit(
                        jev_songs_client.query_payload,
                        payload,
                        meta=meta,
                        offline_only=offline_only,
                    ): cid
                    for cid, payload, meta in s_tasks
                }
                for fut in as_completed(fut_map):
                    cid = fut_map[fut]
                    resp_json, from_cache = fut.result()
                    jev_song_resps[cid] = resp_json
                    stats["ytm_jev_cache_hits" if from_cache else "ytm_jev_api_calls"] += 1
        finally:
            jev_songs_client.cache.save()

    jev_video_resps: dict[str, dict[str, Any]] = {}
    if jev_videos_client is not None:
        v_tasks: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
        for s in songs:
            cid = str(s["canonical_id"])
            cands = video_cands_by_cid.get(cid) or []
            if not cands:
                continue
            payload = build_yt_video_systemone_payload(
                artist=str(s["canonical_artist"]),
                title=str(s["canonical_title"]),
                ref_duration_s=s.get("ref_duration_s"),
                review_text=s.get("review_text"),
                candidates=cands,
                target_year=target_year,
                model=jev_videos_client.model,
            )
            meta = {
                "service": "youtube_video",
                "canonical_id": cid,
                "artist": str(s["canonical_artist"]),
                "title": str(s["canonical_title"]),
                "candidate_count": len(cands),
            }
            v_tasks.append((cid, payload, meta))

        try:
            with ThreadPoolExecutor(max_workers=max_jev_workers) as pool:
                fut_map = {
                    pool.submit(
                        jev_videos_client.query_payload,
                        payload,
                        meta=meta,
                        offline_only=offline_only,
                    ): cid
                    for cid, payload, meta in v_tasks
                }
                for fut in as_completed(fut_map):
                    cid = fut_map[fut]
                    resp_json, from_cache = fut.result()
                    jev_video_resps[cid] = resp_json
                    stats["ytv_jev_cache_hits" if from_cache else "ytv_jev_api_calls"] += 1
        finally:
            jev_videos_client.cache.save()

    # 4. Resolve YTM Audio (`music_id`) and Official Video (`video_id`) decisions
    chosen_ids_to_verify_embed: list[str] = []

    for s in songs:
        cid = str(s["canonical_id"])
        artist = str(s["canonical_artist"])
        title = str(s["canonical_title"])
        prefer_explicit = bool(s.get("spotify_explicit", False))
        ref_dur_s: float | None = s.get("ref_duration_s")
        m_query = MatchQuery(artist=artist, title=title, target_year=target_year)

        # --- A. Finalize YTM Audio (`music_id`) ---
        if cid not in song_resolutions:
            s_cands = song_cands_by_cid.get(cid) or []
            sc_mids = [str(x) for x in (s.get("scraped_youtube_music_ids") or []) if x]
            if not s_cands:
                stats["ytm_status_missing"] += 1
                song_resolutions[cid] = YouTubeSongResolution(
                    canonical_id=cid,
                    status="missing",
                    youtube_music_id=None,
                    notes="no_ytm_song_candidates",
                )
            else:
                scored_s = []
                for idx, cand in enumerate(s_cands, start=1):
                    hs, hr, hw = score_ytm_song_candidate(
                        m_query,
                        cand,
                        verifier,
                        prefer_explicit=prefer_explicit,
                        ref_duration_s=ref_dur_s,
                    )
                    scored_s.append((hs, idx, cand, hr, hw))
                scored_s.sort(key=lambda t: t[0], reverse=True)
                best_hs, best_h_idx, best_hc, best_hr, best_hw = scored_s[0]

                j_resp = jev_song_resps.get(cid)
                j_choice = "none"
                j_same = 0.0
                j_studio = 0.0
                j_cand: YouTubeCandidate | None = None
                if j_resp is not None:
                    ans = j_resp.get("answers") or {}
                    j_choice = str((ans.get("best_candidate") or {}).get("choice") or "none")
                    j_same = float((ans.get("is_same_song") or {}).get("noul", 0.0) or 0.0)
                    j_studio = float((ans.get("is_studio_audio") or {}).get("noul", 0.0) or 0.0)
                    j_cand = {f"cand_{i}": c for i, c in enumerate(s_cands, start=1)}.get(j_choice)

                chosen_s: YouTubeCandidate | None = None
                status_s = "missing"
                notes_s: list[str] = []

                if j_resp is not None:
                    target_is_live = bool(_LIVE_RE.search(title))
                    cand_dur_exact = bool(
                        j_cand
                        and ref_dur_s
                        and j_cand.duration_seconds
                        and abs(j_cand.duration_seconds - ref_dur_s) <= 3.0
                    )
                    j_accepts = (
                        j_cand is not None
                        and j_choice != "none"
                        and j_same >= 0.85
                        and (
                            j_studio >= 0.50
                            or (target_is_live and j_same >= 0.95)
                            or (
                                j_cand.video_type == "MUSIC_VIDEO_TYPE_ATV"
                                and best_hs >= 0.98
                                and not best_hw
                                and cand_dur_exact
                                and j_same >= 0.95
                            )
                        )
                    )
                    if j_accepts and j_cand is not None:
                        chosen_s = j_cand
                        # Upgrade clean -> explicit studio sibling if identical title & duration
                        if prefer_explicit and chosen_s.explicit is not True:
                            for alt_hs, _, alt_c, _, _ in scored_s:
                                if (
                                    alt_c.explicit is True
                                    and alt_hs >= 0.94
                                    and alt_c.title.casefold() == chosen_s.title.casefold()
                                    and chosen_s.duration_seconds
                                    and alt_c.duration_seconds
                                    and abs(alt_c.duration_seconds - chosen_s.duration_seconds) <= 3
                                ):
                                    chosen_s = alt_c
                                    break

                        same_recording_as_h = (
                            chosen_s.video_id == best_hc.video_id
                            or (
                                chosen_s.title.casefold() == best_hc.title.casefold()
                                and chosen_s.duration_seconds is not None
                                and best_hc.duration_seconds is not None
                                and abs(chosen_s.duration_seconds - best_hc.duration_seconds) <= 4
                            )
                        )
                        dur_close = bool(
                            ref_dur_s
                            and chosen_s.duration_seconds
                            and abs(chosen_s.duration_seconds - ref_dur_s) <= 8.0
                        )
                        if same_recording_as_h and best_hs >= 0.93:
                            status_s = "accepted"
                            notes_s.append(f"agree(h={best_hs:.3f},jev_same={j_same:.2f},studio={j_studio:.2f})")
                        elif j_same >= 0.94 and j_studio >= 0.75 and (best_hs >= 0.78 or dur_close):
                            status_s = "accepted"
                            notes_s.append(f"jev_high_conf(h={best_hs:.3f},jev_same={j_same:.2f},studio={j_studio:.2f})")
                        else:
                            status_s = "review"
                            notes_s.append(
                                f"disagree_or_borderline(h=cand_{best_h_idx}:{best_hs:.3f},jev={j_choice},same={j_same:.2f},studio={j_studio:.2f})"
                            )
                    else:
                        if best_hs >= 0.90 or j_same >= 0.50:
                            chosen_s = j_cand or best_hc
                            status_s = "review"
                            notes_s.append(
                                f"uncertain(h={best_hs:.3f},jev={j_choice},same={j_same:.2f},studio={j_studio:.2f})"
                            )
                        else:
                            status_s = "missing"
                            notes_s.append(f"rejected(h={best_hs:.3f},jev={j_choice},same={j_same:.2f})")
                else:
                    if best_hs >= 0.95 and not best_hw:
                        chosen_s = best_hc
                        status_s = "accepted"
                        notes_s.append(f"heuristic_accepted({best_hs:.3f}:{best_hr})")
                    elif best_hs >= 0.80:
                        chosen_s = best_hc
                        status_s = "review"
                        notes_s.append(f"heuristic_review({best_hs:.3f}:{best_hr})")
                    else:
                        status_s = "missing"

                sc_ytm_check: str | None = None
                if sc_mids:
                    if chosen_s and chosen_s.video_id in sc_mids:
                        sc_ytm_check = "agree_exact_id"
                    else:
                        sc_ytm_check = f"disagree(chosen={chosen_s.video_id if chosen_s else None},scraped={sc_mids[0]})"

                stats[f"ytm_status_{status_s}"] += 1
                if chosen_s and status_s == "accepted":
                    chosen_ids_to_verify_embed.append(chosen_s.video_id)
                song_resolutions[cid] = YouTubeSongResolution(
                    canonical_id=cid,
                    status=status_s,
                    youtube_music_id=chosen_s.video_id if (chosen_s and status_s == "accepted") else None,
                    ytm_artist=chosen_s.artists_or_channel if chosen_s else None,
                    ytm_title=chosen_s.title if chosen_s else None,
                    ytm_duration_s=chosen_s.duration_seconds if chosen_s else None,
                    ytm_explicit=chosen_s.explicit if chosen_s else None,
                    ytm_video_type=chosen_s.video_type if chosen_s else None,
                    heuristic_score=best_hs,
                    jev_choice=j_choice,
                    jev_same_prob=round(j_same, 4),
                    jev_studio_prob=round(j_studio, 4),
                    scraped_ytm_check=sc_ytm_check,
                    notes="; ".join(notes_s) + (f" [candidate={chosen_s.video_id}]" if (chosen_s and status_s == "review") else ""),
                )

        # --- B. Finalize Official YouTube Video (`video_id`, null if none) ---
        if cid not in video_resolutions:
            v_cands = video_cands_by_cid.get(cid) or []
            sc_vids = [str(x) for x in (s.get("scraped_youtube_ids") or []) if x]
            #Classify scraped YouTube IDs even if v_cands is empty (e.g. when the scraped embed was a `- Topic` Art Track or dead video!)
            scraped_topic_only = False
            scraped_dead = False
            if sc_vids and not any(c.from_scraped_embed for c in v_cands):
                dets = [details_map.get(v) or {} for v in sc_vids]
                if all(d.get("playability_status") != "OK" for d in dets if d):
                    scraped_dead = True
                else:
                    scraped_topic_only = True

            if not v_cands:
                stats["ytv_status_no_official_video"] += 1
                sc_note = (
                    "scraped_is_topic_art_track"
                    if scraped_topic_only
                    else ("scraped_video_unavailable" if scraped_dead else None)
                )
                video_resolutions[cid] = YouTubeVideoResolution(
                    canonical_id=cid,
                    status="no_official_video",
                    youtube_video_id=None,
                    scraped_yt_check=sc_note,
                    notes="no_non_topic_video_candidates",
                )
            else:
                scored_v = []
                for idx, cand in enumerate(v_cands, start=1):
                    hs, hr, hw = score_yt_video_candidate(
                        m_query,
                        cand,
                        verifier,
                        ref_duration_s=ref_dur_s,
                    )
                    scored_v.append((hs, idx, cand, hr, hw))
                scored_v.sort(key=lambda t: t[0], reverse=True)
                best_vs, _best_v_idx, best_vc, best_vr, best_vw = scored_v[0]

                jv_resp = jev_video_resps.get(cid)
                jv_choice = "none"
                jv_same = 0.0
                jv_official = 0.0
                jv_cand: YouTubeCandidate | None = None
                if jv_resp is not None:
                    ans = jv_resp.get("answers") or {}
                    jv_choice = str((ans.get("best_candidate") or {}).get("choice") or "none")
                    jv_same = float((ans.get("is_same_song") or {}).get("noul", 0.0) or 0.0)
                    jv_official = float((ans.get("is_official_video") or {}).get("noul", 0.0) or 0.0)
                    jv_cand = {f"cand_{i}": c for i, c in enumerate(v_cands, start=1)}.get(jv_choice)

                chosen_v: YouTubeCandidate | None = None
                status_v = "no_official_video"
                notes_v: list[str] = []

                if jv_resp is not None:
                    chosen_v_hscore = 0.0
                    chosen_v_warns: tuple[str, ...] = ()
                    if jv_cand is not None:
                        for sc_val, _, c_item, _, c_warns in scored_v:
                            if c_item.video_id == jv_cand.video_id:
                                chosen_v_hscore = sc_val
                                chosen_v_warns = c_warns
                                break
                    has_bad_mod = any(
                        w in chosen_v_warns
                        for w in (
                            "unrequested_live",
                            "unrequested_remix",
                            "unrequested_alt_version",
                            "third_party_lyric_channel",
                            "teaser",
                            "unofficial_title_hint",
                        )
                    )
                    is_omv_type = bool(
                        jv_cand
                        and jv_cand.video_type
                        in ("MUSIC_VIDEO_TYPE_OMV", "MUSIC_VIDEO_TYPE_OFFICIAL_SOURCE_MUSIC")
                    )
                    jv_accepts = (
                        jv_cand is not None
                        and jv_choice != "none"
                        and not jv_cand.is_topic_art_track
                        and not has_bad_mod
                        and (
                            (is_omv_type and jv_official >= 0.65 and jv_same >= 0.60 and chosen_v_hscore >= 0.85)
                            or (
                                is_omv_type
                                and not chosen_v_warns
                                and chosen_v_hscore >= 0.98
                                and jv_official >= 0.60
                                and jv_same >= 0.50
                            )
                            or (jv_official >= 0.70 and jv_same >= 0.70 and chosen_v_hscore >= 0.85)
                            or (jv_official >= 0.85 and jv_same >= 0.85 and chosen_v_hscore >= 0.75)
                        )
                    )
                    if jv_accepts and jv_cand is not None:
                        chosen_v = jv_cand
                        status_v = "accepted"
                        notes_v.append(
                            f"accepted(h={chosen_v_hscore:.3f},jev={jv_choice},same={jv_same:.2f},official={jv_official:.2f})"
                        )
                    elif (
                        has_bad_mod
                        and best_vs >= 0.96
                        and not best_vw
                        and best_vc.video_type
                        in ("MUSIC_VIDEO_TYPE_OMV", "MUSIC_VIDEO_TYPE_OFFICIAL_SOURCE_MUSIC")
                        and best_vc.playable_in_embed is not False
                        and jv_same >= 0.65
                    ):
                        chosen_v = best_vc
                        status_v = "accepted"
                        notes_v.append(
                            f"fallback_clean_omv_over_jev_bad_mod(h={best_vs:.3f},jev={jv_choice},same={jv_same:.2f})"
                        )
                    else:
                        if (
                            jv_choice != "none"
                            and jv_cand is not None
                            and not has_bad_mod
                            and jv_same >= 0.65
                            and jv_official >= 0.45
                        ):
                            chosen_v = jv_cand
                            status_v = "review"
                            notes_v.append(
                                f"borderline_official_authority(h={chosen_v_hscore:.3f},jev={jv_choice},same={jv_same:.2f},official={jv_official:.2f})"
                            )
                        else:
                            chosen_v = None
                            status_v = "no_official_video"
                            notes_v.append(
                                f"no_official_video(h={best_vs:.3f},jev={jv_choice},same={jv_same:.2f},official={jv_official:.2f})"
                            )
                else:
                    if best_vs >= 0.95 and not best_vw:
                        chosen_v = best_vc
                        status_v = "accepted"
                        notes_v.append(f"heuristic_accepted({best_vs:.3f}:{best_vr})")
                    elif best_vs >= 0.85:
                        chosen_v = best_vc
                        status_v = "review"
                        notes_v.append(f"heuristic_review({best_vs:.3f}:{best_vr})")
                    else:
                        status_v = "no_official_video"

                # Deterministic Official-MV sibling upgrade guard: if an accepted video is a Lyric Video,
                # Visualizer, Audio upload, or unlabeled audio-length clip while a clean, warning-free
                # Official Music Video (`OMV` / `OFFICIAL_SOURCE_MUSIC`, `alt_hs >= 0.94`) of strictly higher
                # presentation tier exists in the same candidate pool, upgrade to the true Official MV.
                if status_v == "accepted" and chosen_v is not None:
                    chosen_tier = _video_presentation_tier(chosen_v)
                    best_upgrade: tuple[int, float, YouTubeCandidate] | None = None
                    for alt_hs, _, alt_c, _, alt_warns in scored_v:
                        if (
                            alt_c.video_id != chosen_v.video_id
                            and alt_c.video_type
                            in ("MUSIC_VIDEO_TYPE_OMV", "MUSIC_VIDEO_TYPE_OFFICIAL_SOURCE_MUSIC")
                            and alt_c.playable_in_embed is not False
                            and alt_hs >= 0.94
                            and not alt_warns
                        ):
                            alt_tier = _video_presentation_tier(alt_c)
                            if alt_tier > chosen_tier:
                                cand_key = (alt_tier, alt_hs)
                                if best_upgrade is None or cand_key > (best_upgrade[0], best_upgrade[1]):
                                    best_upgrade = (alt_tier, alt_hs, alt_c)
                    if best_upgrade is not None:
                        prev_id = chosen_v.video_id
                        chosen_v = best_upgrade[2]
                        notes_v.append(
                            f"upgraded_to_higher_tier_omv(from={prev_id}:t{chosen_tier},to={chosen_v.video_id}:t{best_upgrade[0]})"
                        )

                # Cross-check against scraped_youtube_ids
                sc_yt_check: str | None = None
                if sc_vids:
                    if scraped_topic_only:
                        sc_yt_check = (
                            f"upgraded_topic_embed_to_official_video({chosen_v.video_id})"
                            if (chosen_v and status_v == "accepted")
                            else "scraped_is_topic_art_track"
                        )
                    elif scraped_dead:
                        sc_yt_check = "scraped_video_unavailable"
                    elif chosen_v and chosen_v.video_id in sc_vids and status_v == "accepted":
                        sc_yt_check = "agree_exact_id"
                    elif chosen_v and status_v == "accepted":
                        # We accepted an official video (e.g. Official MV) that differs from a scraped embed (e.g. visualizer/lyric/fan upload)
                        sc_det = details_map.get(sc_vids[0]) or {}
                        sc_title = f"{sc_det.get('oembed_title') or ''} {sc_det.get('title') or ''}".casefold()
                        chosen_title = f"{chosen_v.web_title or ''} {chosen_v.title}".casefold()
                        if ("lyric" in sc_title or "visualizer" in sc_title or "audio" in sc_title) and (
                            "lyric" not in chosen_title and "audio" not in chosen_title
                        ):
                            sc_yt_check = f"upgraded_scraped_lyric_or_audio_to_mv(scraped={sc_vids[0]})"
                        else:
                            sc_yt_check = f"differ_official_over_scraped(chosen={chosen_v.video_id},scraped={sc_vids[0]})"
                    else:
                        # No official video accepted, yet a review site embedded a non-Topic YouTube video!
                        # Note: if Jev explicitly judged `is_official_video < 0.35`, it's an unofficial fan upload (e.g. Chuquimamani-Condori);
                        # if `0.35 <= is_official_video < 0.70`, route to review queue so we don't miss an obscure indie label channel!
                        if jv_official >= 0.35 and jv_same >= 0.70:
                            status_v = "review"
                            sc_cand = next((c for c in v_cands if c.from_scraped_embed), None)
                            chosen_v = chosen_v or sc_cand
                            sc_yt_check = f"review_scraped_channel_authority({sc_vids[0]})"
                            notes_v.append(f"scraped_embed_needs_authority_check({sc_vids[0]})")
                        else:
                            sc_yt_check = f"rejected_unofficial_or_mismatched_scraped_embed({sc_vids[0]})"

                stats[f"ytv_status_{status_v}"] += 1
                if chosen_v and status_v == "accepted":
                    chosen_ids_to_verify_embed.append(chosen_v.video_id)
                video_resolutions[cid] = YouTubeVideoResolution(
                    canonical_id=cid,
                    status=status_v,
                    youtube_video_id=chosen_v.video_id if (chosen_v and status_v == "accepted") else None,
                    ytv_channel=chosen_v.artists_or_channel if chosen_v else None,
                    ytv_title=(chosen_v.web_title or chosen_v.title) if chosen_v else None,
                    ytv_duration_s=chosen_v.duration_seconds if chosen_v else None,
                    ytv_video_type=chosen_v.video_type if chosen_v else None,
                    heuristic_score=best_vs,
                    jev_choice=jv_choice,
                    jev_same_prob=round(jv_same, 4),
                    jev_official_prob=round(jv_official, 4),
                    scraped_yt_check=sc_yt_check,
                    notes="; ".join(notes_v) + (f" [candidate={chosen_v.video_id}]" if (chosen_v and status_v == "review") else ""),
                )

    # 5. Batch-verify embeddability (`get_song` + `oembed`) on all accepted `music_id` and `video_id` choices
    for s in songs:
        cid = str(s["canonical_id"])
        sr = song_resolutions.get(cid)
        vr = video_resolutions.get(cid)
        if sr and sr.youtube_music_id:
            chosen_ids_to_verify_embed.append(sr.youtube_music_id)
        if vr and vr.youtube_video_id:
            chosen_ids_to_verify_embed.append(vr.youtube_video_id)

    embed_details = fetch_yt_video_details_batch(
        fetcher,
        chosen_ids_to_verify_embed,
        details_cache,
        stats,
        check_oembed=True,
        max_workers=max_yt_workers + 2,
    )

    for cid, sr in song_resolutions.items():
        if sr.youtube_music_id and sr.youtube_music_id in embed_details:
            det = embed_details[sr.youtube_music_id]
            if sr.ytm_duration_s is None:
                sr.ytm_duration_s = det.get("length_seconds")
            if sr.status == "accepted":
                block_info = _classify_step5_yt_details_block(det)
                if block_info is not None:
                    block_reason, _is_unavail = block_info
                    old_mid = sr.youtube_music_id
                    sr.ytm_embeddable = False
                    sr.youtube_music_id = None
                    sr.status = "review"
                    cand_tag = "" if "[candidate=" in sr.notes else f" [candidate={old_mid}]"
                    sr.notes = f"{sr.notes}; {block_reason}{cand_tag}".strip("; ")
                    if stats.get("ytm_status_accepted", 0) > 0:
                        stats["ytm_status_accepted"] -= 1
                    stats["ytm_status_review"] += 1
                    continue
            sr.ytm_embeddable = det.get("playable_in_embed")
    for cid, vr in video_resolutions.items():
        if vr.youtube_video_id and vr.youtube_video_id in embed_details:
            det = embed_details[vr.youtube_video_id]
            if vr.status != "override" and (
                _is_topic_channel(det.get("author"))
                or det.get("music_video_type") == "MUSIC_VIDEO_TYPE_ATV"
                or (
                    "Provided to YouTube by" in str(det.get("short_description") or "")
                    and "Auto-generated by YouTube" in str(det.get("short_description") or "")
                )
            ):
                prev_status = vr.status
                vr.youtube_video_id = None
                vr.status = "no_official_video"
                vr.notes = f"{vr.notes}; demoted_topic_art_track_on_details_check".strip("; ")
                if stats.get(f"ytv_status_{prev_status}", 0) > 0:
                    stats[f"ytv_status_{prev_status}"] -= 1
                stats["ytv_status_no_official_video"] += 1
                continue
            if det.get("author"):
                vr.ytv_channel = det.get("author")
            if vr.ytv_duration_s is None:
                vr.ytv_duration_s = det.get("length_seconds")
            if vr.status == "accepted":
                block_info = _classify_step5_yt_details_block(det)
                if block_info is not None:
                    block_reason, _is_unavail = block_info
                    old_vid = vr.youtube_video_id
                    vr.ytv_embeddable = False
                    vr.youtube_video_id = None
                    vr.status = "review"
                    cand_tag = "" if "[candidate=" in vr.notes else f" [candidate={old_vid}]"
                    vr.notes = f"{vr.notes}; {block_reason}{cand_tag}".strip("; ")
                    if stats.get("ytv_status_accepted", 0) > 0:
                        stats["ytv_status_accepted"] -= 1
                    stats[f"ytv_status_{vr.status}"] += 1
                    continue
            vr.ytv_embeddable = det.get("playable_in_embed")

    return song_resolutions, video_resolutions
