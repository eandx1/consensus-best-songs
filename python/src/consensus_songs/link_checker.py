"""Standalone media link & embeddability auditor (`uv run check-links`).

Audits published `site/data/<year>/data.json` payloads directly against live platform
endpoints (without touching pipeline search/LLM caches or mutating `data.json`):

- YouTube (`video_id` & `music_id`): `YTMusic().get_song` playability + `playableInEmbed` + Web `oEmbed`
  status, grading whether any failure breaks playback (`player_broken`) or is covered by fallback (`fallback_ok`).
- Spotify (`spotify.id`): Batched `sp.tracks(ids, market="US")` checks (50/request) for removed tracks,
  `is_playable == False`, track relinking (`linked_from` -> `replacement_id`), and metadata drift.
- Apple Music (`apple.url`): Batched Apple Music Catalog API `GET /v1/catalog/{storefront}/songs?ids=...`
  checks (50/request) with HTTP web fallback when Apple API credentials are absent.
- Bandcamp, SoundCloud, & `other` URLs: Polite per-host rate-limited HTTP / oEmbed probes detecting
  `404`/`410` rot, silent redirects to artist/label root pages, subdomain/slug `301` moves, and `<title>` drift.

Writes structured JSON (`link_check_report.json`) and CSV (`link_check_issues.csv`) outputs keyed by
Consensus rank and `song_id` (`canonical_id`) with the target `override_column` and `replacement_id` /
`replacement_url` so fixes drop straight into `years/<year>/overrides/media_overrides.csv`.
"""

from __future__ import annotations

import argparse
import csv
import html as html_lib
import json
import os
import re
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse, urlunparse

import httpx
import spotipy
from rapidfuzz import fuzz

from consensus_songs.matching.apple_music import (
    AppleMusicClient,
    extract_apple_music_track_id,
    to_geo_apple_music_url,
)
from consensus_songs.matching.cache import JsonDiskCache
from consensus_songs.matching.media import is_valid_isrc
from consensus_songs.matching.spotify import build_spotify_client
from consensus_songs.matching.verifier import _base_title, _fold_text
from consensus_songs.matching.youtube import ThreadSafeYTMusicFetcher
from consensus_songs.ranking import load_data_json, rank_songs
from consensus_songs.schema import DataJson, Song, YearManifestEntry

PlatformName = Literal[
    "youtube_video",
    "youtube_music",
    "spotify",
    "apple_music",
    "bandcamp",
    "soundcloud",
    "other",
]

CheckStatus = Literal[
    "ok",
    "dead",
    "unembeddable",
    "unplayable",
    "relinked",
    "redirected",
    "metadata_drift",
    "check_error",
    "skipped_no_credentials",
]

SeverityLevel = Literal["ok", "info", "warning", "error"]

ALL_PLATFORMS: tuple[PlatformName, ...] = (
    "youtube_video",
    "youtube_music",
    "spotify",
    "apple_music",
    "bandcamp",
    "soundcloud",
    "other",
)

OVERRIDE_COLUMN_BY_PLATFORM: dict[PlatformName, str] = {
    "youtube_video": "youtube_video_id",
    "youtube_music": "youtube_music_id",
    "spotify": "spotify_id",
    "apple_music": "apple_music_url",
    "bandcamp": "bandcamp_url",
    "soundcloud": "soundcloud_url",
    "other": "other_url",
}

SEVERITY_SORT_ORDER: dict[str, int] = {
    "error": 0,
    "warning": 1,
    "info": 2,
    "ok": 3,
}

LINK_CHECK_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 "
    "(TheStereoRecordLinkChecker/1.2; +https://www.thestereorecord.com)"
)

_APPLE_STOREFRONT_RE = re.compile(r"^/([a-z]{2})/", re.IGNORECASE)
_HTML_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_OG_TITLE_RE = re.compile(
    r'<meta\b[^>]*\b(?:property|name)\s*=\s*["\']og:title["\'][^>]*\bcontent\s*=\s*(?:"([^"]*)"|\'([^\']*)\')'
    r'|<meta\b[^>]*\bcontent\s*=\s*(?:"([^"]*)"|\'([^\']*)\')[^>]*\b(?:property|name)\s*=\s*["\']og:title["\']',
    re.IGNORECASE,
)
_BANDCAMP_RELEASE_PATH_RE = re.compile(r"^/(track|album)/([a-z0-9-]+?)/?$", re.IGNORECASE)

CSV_FIELDNAMES: tuple[str, ...] = (
    "year",
    "rank",
    "list_count",
    "song_id",
    "artist",
    "title",
    "platform",
    "override_column",
    "current_id",
    "current_url",
    "status",
    "severity",
    "player_impact",
    "http_status",
    "live_artist",
    "live_title",
    "live_isrc",
    "similarity",
    "replacement_id",
    "replacement_url",
    "notes",
)


@dataclass
class LinkCheckResult:
    """Single platform media check outcome for a song in `data.json`."""

    year: int
    rank: int
    list_count: int
    song_id: str
    artist: str
    title: str
    platform: PlatformName
    override_column: str
    current_id: str | None
    current_url: str
    status: CheckStatus
    severity: SeverityLevel
    player_impact: str = ""
    http_status: int | None = None
    live_artist: str | None = None
    live_title: str | None = None
    live_isrc: str | None = None
    similarity: float | None = None
    replacement_id: str | None = None
    replacement_url: str | None = None
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_platforms_arg(raw: str | None) -> tuple[PlatformName, ...]:
    """Expand comma-separated `--platforms` tokens (`all`, `youtube`, `apple`, etc.) into canonical names."""
    if not raw or raw.strip().lower() == "all":
        return ALL_PLATFORMS

    alias_map: dict[str, tuple[PlatformName, ...]] = {
        "all": ALL_PLATFORMS,
        "youtube": ("youtube_video", "youtube_music"),
        "yt": ("youtube_video", "youtube_music"),
        "youtube_video": ("youtube_video",),
        "ytv": ("youtube_video",),
        "youtube_music": ("youtube_music",),
        "ytm": ("youtube_music",),
        "spotify": ("spotify",),
        "apple": ("apple_music",),
        "apple_music": ("apple_music",),
        "bandcamp": ("bandcamp",),
        "bc": ("bandcamp",),
        "soundcloud": ("soundcloud",),
        "sc": ("soundcloud",),
        "other": ("other",),
    }

    selected: list[PlatformName] = []
    for part in raw.split(","):
        tok = part.strip().lower()
        if not tok:
            continue
        if tok not in alias_map:
            valid = ", ".join(sorted(alias_map))
            raise ValueError(f"Unknown platform {part!r} (expected one of: {valid})")
        for p in alias_map[tok]:
            if p not in selected:
                selected.append(p)
    return tuple(selected) if selected else ALL_PLATFORMS


def compute_metadata_similarity(
    expected_artist: str,
    expected_title: str,
    live_artist: str | None,
    live_title: str | None,
) -> tuple[float, float]:
    """Return `(combined_similarity, title_similarity)` in `[0.0, 1.0]` using folded token-set ratios."""
    exp_title_base = _fold_text(_base_title(expected_title)) or _fold_text(expected_title)
    exp_full = _fold_text(f"{expected_artist} {expected_title}")

    cand_title_raw = (live_title or "").strip()
    cand_artist_raw = (live_artist or "").strip()
    if not cand_title_raw and not cand_artist_raw:
        return 0.0, 0.0

    cand_title_fold = _fold_text(cand_title_raw)
    cand_title_base = _fold_text(_base_title(cand_title_raw)) or cand_title_fold
    cand_full = _fold_text(f"{cand_artist_raw} {cand_title_raw}".strip())

    title_sim = (
        max(
            fuzz.token_set_ratio(exp_title_base, cand_title_fold),
            fuzz.token_set_ratio(exp_title_base, cand_title_base),
        )
        / 100.0
        if (exp_title_base and cand_title_fold)
        else 0.0
    )
    combined_sim = (
        fuzz.token_set_ratio(exp_full, cand_full) / 100.0
        if (exp_full and cand_full)
        else title_sim
    )
    return round(combined_sim, 4), round(title_sim, 4)


def _extract_html_titles(html_snippet: str) -> tuple[str | None, str | None]:
    """Extract `(og_title, html_title)` from the head of an HTML response."""
    og_val: str | None = None
    m_og = _OG_TITLE_RE.search(html_snippet)
    if m_og:
        raw_og = next((g for g in m_og.groups() if g is not None), "")
        og_val = " ".join(html_lib.unescape(raw_og).split()).strip() or None

    title_val: str | None = None
    m_t = _HTML_TITLE_RE.search(html_snippet)
    if m_t:
        title_val = " ".join(html_lib.unescape(m_t.group(1)).split()).strip() or None
    return og_val, title_val


def _parse_bandcamp_page_title(og_title: str | None, html_title: str | None) -> tuple[str | None, str | None]:
    """Parse Bandcamp `og:title` (`'Track, by Artist'`) or `<title>` (`'Track | Artist'`) into `(artist, title)`."""
    if og_title:
        if ", by " in og_title:
            t_part, a_part = og_title.rsplit(", by ", 1)
            return a_part.strip() or None, t_part.strip() or None
        return None, og_title
    if html_title:
        cleaned = re.sub(r"\s*\|\s*Bandcamp\s*$", "", html_title, flags=re.IGNORECASE).strip()
        if " | " in cleaned:
            t_part, a_part = cleaned.split(" | ", 1)
            return a_part.strip() or None, t_part.strip() or None
        return None, cleaned or None
    return None, None


def _normalize_url_for_redirect_compare(url: str) -> str:
    """Normalize scheme, lowercase host, and strip trailing slash / tracking fragments for redirect comparison."""
    p = urlparse(url.strip())
    host = p.netloc.lower().removeprefix("www.")
    if host == "geo.music.apple.com":
        host = "music.apple.com"
    path = p.path.rstrip("/") or "/"
    query = p.query
    return urlunparse(("https", host, path, "", query, ""))


def _clean_redirect_target_url(url: str) -> str:
    """Strip tracking fragments while preserving clean scheme, host, path, and essential query."""
    p = urlparse(url.strip())
    path = p.path.rstrip("/") if p.path != "/" else "/"
    return urlunparse((p.scheme or "https", p.netloc.lower(), path, "", p.query, ""))


def _is_transient_http_status(code: Any) -> bool:
    return isinstance(code, int) and (code == 429 or code >= 500)


def _cache_get_fresh(
    cache: JsonDiskCache | None,
    key: str,
    *,
    refresh: bool,
    ttl_seconds: float,
    now_ts: float,
) -> dict[str, Any] | None:
    if cache is None or refresh or ttl_seconds <= 0:
        return None
    entry = cache.get(key)
    if not isinstance(entry, dict):
        return None
    checked_at = entry.get("_checked_at")
    if not isinstance(checked_at, (int, float)):
        return None
    if (now_ts - float(checked_at)) > ttl_seconds:
        return None
    payload = entry.get("payload")
    if not isinstance(payload, dict):
        return None
    if _is_transient_http_status(payload.get("http_status")):
        return None
    return payload


def _cache_put_fresh(
    cache: JsonDiskCache | None,
    key: str,
    payload: dict[str, Any],
    *,
    now_ts: float,
) -> None:
    if cache is None:
        return
    cache.put(key, {"_checked_at": now_ts, "payload": payload})


class PoliteHttpProber:
    """Per-host rate-limited HTTP/oEmbed prober for Bandcamp, SoundCloud, Apple web fallback, and `other` URLs."""

    def __init__(
        self,
        *,
        timeout_s: float = 15.0,
        max_retries: int = 3,
        host_min_interval_s: dict[str, float] | None = None,
        default_host_interval_s: float = 0.15,
    ) -> None:
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.host_min_interval_s = host_min_interval_s or {
            "bandcamp.com": 0.65,
            "soundcloud.com": 0.20,
            "music.apple.com": 0.15,
        }
        self.default_host_interval_s = default_host_interval_s
        self._host_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)
        self._host_next_allowed_ts: dict[str, float] = defaultdict(float)
        self._global_lock = threading.Lock()
        self._local = threading.local()

    def _client(self) -> httpx.Client:
        client = getattr(self._local, "client", None)
        if client is None:
            client = httpx.Client(
                timeout=self.timeout_s,
                follow_redirects=True,
                headers={
                    "User-Agent": LINK_CHECK_USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.9",
                },
            )
            self._local.client = client
        return client

    def _throttle_key_and_interval(self, url: str) -> tuple[str, float]:
        host = urlparse(url).netloc.lower()
        for suffix, interval in self.host_min_interval_s.items():
            if host == suffix or host.endswith(f".{suffix}"):
                return suffix, interval
        return host, self.default_host_interval_s

    def _wait_for_host_slot(self, url: str) -> None:
        key, min_interval = self._throttle_key_and_interval(url)
        if min_interval <= 0:
            return
        with self._global_lock:
            host_lock = self._host_locks[key]
        with host_lock:
            now = time.monotonic()
            target = self._host_next_allowed_ts[key]
            if now < target:
                time.sleep(target - now)
            self._host_next_allowed_ts[key] = time.monotonic() + min_interval

    def _apply_host_cooldown(self, url: str, cooldown_s: float) -> None:
        key, _ = self._throttle_key_and_interval(url)
        with self._global_lock:
            host_lock = self._host_locks[key]
        with host_lock:
            self._host_next_allowed_ts[key] = max(
                self._host_next_allowed_ts[key],
                time.monotonic() + cooldown_s,
            )

    def probe_url(self, url: str) -> dict[str, Any]:
        """Fetch `url` (following redirects) and return status, final URL, and `<title>` / `og:title`."""
        target_url = url
        parsed = urlparse(url)
        if parsed.netloc.lower() == "geo.music.apple.com":
            target_url = urlunparse((parsed.scheme or "https", "music.apple.com", parsed.path, "", parsed.query, ""))

        for attempt in range(self.max_retries + 1):
            self._wait_for_host_slot(target_url)
            try:
                with self._client().stream("GET", target_url) as resp:
                    status_code = resp.status_code
                    final_url = str(resp.url)
                    if status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                        retry_after = resp.headers.get("Retry-After")
                        default_backoff = (12.0 if status_code == 429 else 1.5) * (2**attempt)
                        wait_s = (
                            float(retry_after)
                            if (retry_after and retry_after.isdigit())
                            else default_backoff
                        )
                        self._apply_host_cooldown(target_url, min(wait_s, 45.0))
                        continue

                    chunks: list[bytes] = []
                    read_bytes = 0
                    content_type = (resp.headers.get("content-type") or "").lower()
                    if "html" in content_type or not content_type:
                        for chunk in resp.iter_bytes(chunk_size=8192):
                            chunks.append(chunk)
                            read_bytes += len(chunk)
                            if read_bytes >= 65536 or b"</head>" in chunk.lower():
                                break
                    snippet = b"".join(chunks).decode("utf-8", errors="replace") if chunks else ""
                    og_title, html_title = _extract_html_titles(snippet) if snippet else (None, None)
                    return {
                        "ok_transport": True,
                        "http_status": status_code,
                        "final_url": final_url,
                        "og_title": og_title,
                        "html_title": html_title,
                        "error": None,
                    }
            except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPError) as exc:
                if attempt < self.max_retries:
                    time.sleep(1.5 * (2**attempt))
                    continue
                return {
                    "ok_transport": False,
                    "http_status": None,
                    "final_url": None,
                    "og_title": None,
                    "html_title": None,
                    "error": f"{type(exc).__name__}: {exc}",
                }
        return {
            "ok_transport": False,
            "http_status": None,
            "final_url": None,
            "og_title": None,
            "html_title": None,
            "error": "exhausted_retries",
        }

    def probe_soundcloud(self, url: str) -> dict[str, Any]:
        """Query SoundCloud public JSON oEmbed first, falling back to `probe_url` on transport/5xx errors."""
        self._wait_for_host_slot("https://soundcloud.com/oembed")
        try:
            resp = self._client().get(
                "https://soundcloud.com/oembed",
                params={"format": "json", "url": url},
            )
            if resp.status_code == 200:
                data = resp.json()
                return {
                    "ok_transport": True,
                    "http_status": 200,
                    "final_url": url,
                    "live_artist": str(data.get("author_name") or "").strip() or None,
                    "live_title": str(data.get("title") or "").strip() or None,
                    "error": None,
                }
            if resp.status_code in (404, 410):
                return {
                    "ok_transport": True,
                    "http_status": resp.status_code,
                    "final_url": url,
                    "live_artist": None,
                    "live_title": None,
                    "error": None,
                }
            # Note: SoundCloud returns 403 on /oembed both when a track is deleted/private AND when
            # widget embeds are disabled; fall through to `probe_url(url)` so 404 vs 200 is distinguished.
        except (httpx.HTTPError, ValueError) as exc:
            _ = exc  # Fall through to direct URL HTML probe

        fallback = self.probe_url(url)
        return {
            "ok_transport": fallback["ok_transport"],
            "http_status": fallback["http_status"],
            "final_url": fallback["final_url"],
            "live_artist": None,
            "live_title": fallback.get("og_title") or fallback.get("html_title"),
            "error": fallback.get("error"),
        }


def evaluate_youtube_probe(
    *,
    year: int,
    rank: int,
    song: Song,
    platform: Literal["youtube_video", "youtube_music"],
    video_id: str,
    details: dict[str, Any],
) -> LinkCheckResult:
    """Evaluate a `ThreadSafeYTMusicFetcher.get_video_details` payload for `video_id`."""
    current_url = (
        f"https://www.youtube.com/watch?v={video_id}"
        if platform == "youtube_video"
        else f"https://music.youtube.com/watch?v={video_id}"
    )
    override_col = OVERRIDE_COLUMN_BY_PLATFORM[platform]

    ps_status = str(details.get("playability_status") or "").strip()
    ps_reason = str(details.get("playability_reason") or "").strip()
    oembed_status = details.get("oembed_status")
    playable_in_embed = details.get("playable_in_embed")

    live_title = (
        str(details.get("oembed_title") or details.get("title") or "").strip() or None
    )
    live_artist = (
        str(details.get("oembed_author") or details.get("author") or "").strip() or None
    )

    if ps_status.startswith("ERROR:"):
        if oembed_status == 404:
            return LinkCheckResult(
                year=year,
                rank=rank,
                list_count=song.list_count,
                song_id=song.id,
                artist=song.artist,
                title=song.name,
                platform=platform,
                override_column=override_col,
                current_id=video_id,
                current_url=current_url,
                status="dead",
                severity="error",
                http_status=404,
                notes=f"oembed_status=404; youtube_probe_failed({ps_status})",
            )
        if oembed_status in (401, 403):
            return LinkCheckResult(
                year=year,
                rank=rank,
                list_count=song.list_count,
                song_id=song.id,
                artist=song.artist,
                title=song.name,
                platform=platform,
                override_column=override_col,
                current_id=video_id,
                current_url=current_url,
                status="unembeddable",
                severity="error",
                http_status=int(oembed_status),
                live_artist=live_artist,
                live_title=live_title,
                notes=f"oembed_status={oembed_status}; youtube_probe_failed({ps_status})",
            )
        err_notes = f"youtube_probe_failed({ps_status})"
        if oembed_status is not None:
            err_notes += f"; oembed_status={oembed_status}"
        return LinkCheckResult(
            year=year,
            rank=rank,
            list_count=song.list_count,
            song_id=song.id,
            artist=song.artist,
            title=song.name,
            platform=platform,
            override_column=override_col,
            current_id=video_id,
            current_url=current_url,
            status="check_error",
            severity="warning",
            http_status=int(oembed_status) if isinstance(oembed_status, int) else None,
            live_artist=live_artist,
            live_title=live_title,
            notes=err_notes,
        )

    # Dead / removed / private / geo-blocked / age-gated
    if ps_status and ps_status != "OK":
        reason_lower = ps_reason.lower()
        is_embed_or_age_gated = (
            "other websites" in reason_lower
            or "watch this video on youtube" in reason_lower
            or (
                ps_status == "LOGIN_REQUIRED"
                and "confirm your age" in reason_lower
                and oembed_status == 200
            )
        )
        reason_note = f"playability_status={ps_status}"
        if ps_reason:
            reason_note += f" ({ps_reason})"
        if oembed_status is not None:
            reason_note += f"; oembed_status={oembed_status}"
        return LinkCheckResult(
            year=year,
            rank=rank,
            list_count=song.list_count,
            song_id=song.id,
            artist=song.artist,
            title=song.name,
            platform=platform,
            override_column=override_col,
            current_id=video_id,
            current_url=current_url,
            status="unembeddable" if is_embed_or_age_gated else "dead",
            severity="error",
            http_status=int(oembed_status) if isinstance(oembed_status, int) else None,
            live_artist=live_artist,
            live_title=live_title,
            notes=reason_note,
        )

    if oembed_status == 404 and not ps_status:
        return LinkCheckResult(
            year=year,
            rank=rank,
            list_count=song.list_count,
            song_id=song.id,
            artist=song.artist,
            title=song.name,
            platform=platform,
            override_column=override_col,
            current_id=video_id,
            current_url=current_url,
            status="dead",
            severity="error",
            http_status=404,
            notes="oembed_status=404",
        )

    if playable_in_embed is False or oembed_status in (401, 403):
        notes = f"playable_in_embed={playable_in_embed}; oembed_status={oembed_status}"
        if ps_reason:
            notes += f" ({ps_reason})"
        return LinkCheckResult(
            year=year,
            rank=rank,
            list_count=song.list_count,
            song_id=song.id,
            artist=song.artist,
            title=song.name,
            platform=platform,
            override_column=override_col,
            current_id=video_id,
            current_url=current_url,
            status="unembeddable",
            severity="error",
            http_status=int(oembed_status) if isinstance(oembed_status, int) else None,
            live_artist=live_artist,
            live_title=live_title,
            notes=notes,
        )

    comb_sim, title_sim = compute_metadata_similarity(
        song.artist, song.name, live_artist, live_title
    )
    best_sim = max(comb_sim, title_sim)
    if (live_title or live_artist) and comb_sim < 0.45 and title_sim < 0.45:
        return LinkCheckResult(
            year=year,
            rank=rank,
            list_count=song.list_count,
            song_id=song.id,
            artist=song.artist,
            title=song.name,
            platform=platform,
            override_column=override_col,
            current_id=video_id,
            current_url=current_url,
            status="metadata_drift",
            severity="warning",
            http_status=int(oembed_status) if isinstance(oembed_status, int) else 200,
            live_artist=live_artist,
            live_title=live_title,
            similarity=best_sim,
            notes=f"low_title_similarity(combined={comb_sim:.2f}, title={title_sim:.2f})",
        )

    return LinkCheckResult(
        year=year,
        rank=rank,
        list_count=song.list_count,
        song_id=song.id,
        artist=song.artist,
        title=song.name,
        platform=platform,
        override_column=override_col,
        current_id=video_id,
        current_url=current_url,
        status="ok",
        severity="ok",
        http_status=int(oembed_status) if isinstance(oembed_status, int) else 200,
        live_artist=live_artist,
        live_title=live_title,
        similarity=best_sim if (live_title or live_artist) else None,
    )


def apply_youtube_player_impact(results: list[LinkCheckResult]) -> None:
    """Annotate `player_impact` (`player_broken` vs `fallback_ok`) across each song's YouTube entries."""
    yt_by_song: dict[str, dict[str, LinkCheckResult]] = defaultdict(dict)
    for r in results:
        if r.platform in ("youtube_video", "youtube_music"):
            yt_by_song[r.song_id][r.platform] = r

    for pair in yt_by_song.values():
        v_res = pair.get("youtube_video")
        m_res = pair.get("youtube_music")
        v_playable = v_res is not None and v_res.status in ("ok", "metadata_drift")
        m_playable = m_res is not None and m_res.status in ("ok", "metadata_drift")
        any_playable = v_playable or m_playable

        for plat, res in pair.items():
            if res.status in ("ok", "check_error", "skipped_no_credentials"):
                continue
            if not any_playable:
                res.player_impact = "player_broken"
                if res.status in ("dead", "unembeddable"):
                    res.severity = "error"
            else:
                res.player_impact = "fallback_ok"
                # Downgrade severity from error -> warning when the card's sibling YouTube ID still embeds cleanly
                if res.status in ("dead", "unembeddable"):
                    res.severity = "warning"
                    sibling = "youtube_music" if plat == "youtube_video" else "youtube_video"
                    sib_id = pair[sibling].current_id
                    res.notes = (
                        f"{res.notes}; fallback {sibling} ({sib_id}) is playable"
                        if res.notes
                        else f"fallback {sibling} ({sib_id}) is playable"
                    )


def evaluate_spotify_track_item(
    *,
    year: int,
    rank: int,
    song: Song,
    spotify_id: str,
    item: dict[str, Any] | None,
) -> LinkCheckResult:
    """Evaluate a single `sp.tracks(..., market='US')` response item against `song`."""
    current_url = f"https://open.spotify.com/track/{spotify_id}"
    override_col = OVERRIDE_COLUMN_BY_PLATFORM["spotify"]

    if not item:
        return LinkCheckResult(
            year=year,
            rank=rank,
            list_count=song.list_count,
            song_id=song.id,
            artist=song.artist,
            title=song.name,
            platform="spotify",
            override_column=override_col,
            current_id=spotify_id,
            current_url=current_url,
            status="dead",
            severity="error",
            http_status=404,
            notes="spotify_track_not_found",
        )

    returned_id = str(item.get("id") or "").strip()
    linked_from_id = str((item.get("linked_from") or {}).get("id") or "").strip()
    is_playable = item.get("is_playable")
    live_artists = ", ".join(
        str(a.get("name") or "").strip()
        for a in (item.get("artists") or [])
        if isinstance(a, dict) and str(a.get("name") or "").strip()
    ) or None
    live_title = str(item.get("name") or "").strip() or None
    live_isrc = str((item.get("external_ids") or {}).get("isrc") or "").strip().upper() or None

    comb_sim, title_sim = compute_metadata_similarity(
        song.artist, song.name, live_artists, live_title
    )
    best_sim = max(comb_sim, title_sim)

    if is_playable is False:
        return LinkCheckResult(
            year=year,
            rank=rank,
            list_count=song.list_count,
            song_id=song.id,
            artist=song.artist,
            title=song.name,
            platform="spotify",
            override_column=override_col,
            current_id=spotify_id,
            current_url=current_url,
            status="unplayable",
            severity="error",
            http_status=200,
            live_artist=live_artists,
            live_title=live_title,
            live_isrc=live_isrc,
            similarity=best_sim,
            notes="is_playable=False in market=US",
        )

    if returned_id and returned_id != spotify_id:
        notes = f"relinked_in_us({spotify_id} -> {returned_id})"
        if linked_from_id and linked_from_id != spotify_id:
            notes += f"; linked_from={linked_from_id}"
        if live_isrc and is_valid_isrc(song.id) and live_isrc != song.id.upper():
            notes += f"; live_isrc={live_isrc}"
        return LinkCheckResult(
            year=year,
            rank=rank,
            list_count=song.list_count,
            song_id=song.id,
            artist=song.artist,
            title=song.name,
            platform="spotify",
            override_column=override_col,
            current_id=spotify_id,
            current_url=current_url,
            status="relinked",
            severity="warning",
            http_status=200,
            live_artist=live_artists,
            live_title=live_title,
            live_isrc=live_isrc,
            similarity=best_sim,
            replacement_id=returned_id,
            replacement_url=f"https://open.spotify.com/track/{returned_id}",
            notes=notes,
        )

    if (live_title or live_artists) and comb_sim < 0.55 and title_sim < 0.55:
        return LinkCheckResult(
            year=year,
            rank=rank,
            list_count=song.list_count,
            song_id=song.id,
            artist=song.artist,
            title=song.name,
            platform="spotify",
            override_column=override_col,
            current_id=spotify_id,
            current_url=current_url,
            status="metadata_drift",
            severity="warning",
            http_status=200,
            live_artist=live_artists,
            live_title=live_title,
            live_isrc=live_isrc,
            similarity=best_sim,
            notes=f"low_metadata_similarity(combined={comb_sim:.2f}, title={title_sim:.2f})",
        )

    notes = ""
    if live_isrc and is_valid_isrc(song.id) and live_isrc != song.id.upper():
        notes = f"live_isrc={live_isrc} (song.id={song.id})"

    return LinkCheckResult(
        year=year,
        rank=rank,
        list_count=song.list_count,
        song_id=song.id,
        artist=song.artist,
        title=song.name,
        platform="spotify",
        override_column=override_col,
        current_id=spotify_id,
        current_url=current_url,
        status="ok",
        severity="ok",
        http_status=200,
        live_artist=live_artists,
        live_title=live_title,
        live_isrc=live_isrc,
        similarity=best_sim,
        notes=notes,
    )


def evaluate_apple_catalog_item(
    *,
    year: int,
    rank: int,
    song: Song,
    apple_url: str,
    track_id: str | None,
    item: dict[str, Any] | None,
) -> LinkCheckResult:
    """Evaluate an Apple Music Catalog API song object against `song`."""
    override_col = OVERRIDE_COLUMN_BY_PLATFORM["apple_music"]
    if not item:
        return LinkCheckResult(
            year=year,
            rank=rank,
            list_count=song.list_count,
            song_id=song.id,
            artist=song.artist,
            title=song.name,
            platform="apple_music",
            override_column=override_col,
            current_id=track_id,
            current_url=apple_url,
            status="dead",
            severity="error",
            http_status=404,
            notes="apple_catalog_track_not_found",
        )

    attrs = item.get("attributes") or {}
    returned_tid = str(item.get("id") or "").strip() or None
    live_artist = str(attrs.get("artistName") or "").strip() or None
    live_title = str(attrs.get("name") or "").strip() or None
    live_isrc = str(attrs.get("isrc") or "").strip().upper() or None
    raw_catalog_url = str(attrs.get("url") or "").strip()
    canonical_geo_url = to_geo_apple_music_url(raw_catalog_url) if raw_catalog_url else None

    comb_sim, title_sim = compute_metadata_similarity(
        song.artist, song.name, live_artist, live_title
    )
    best_sim = max(comb_sim, title_sim)

    if track_id and returned_tid and returned_tid != track_id:
        return LinkCheckResult(
            year=year,
            rank=rank,
            list_count=song.list_count,
            song_id=song.id,
            artist=song.artist,
            title=song.name,
            platform="apple_music",
            override_column=override_col,
            current_id=track_id,
            current_url=apple_url,
            status="redirected",
            severity="warning",
            http_status=200,
            live_artist=live_artist,
            live_title=live_title,
            live_isrc=live_isrc,
            similarity=best_sim,
            replacement_id=returned_tid,
            replacement_url=canonical_geo_url,
            notes=f"apple_track_id_changed({track_id} -> {returned_tid})",
        )

    if (live_title or live_artist) and comb_sim < 0.55 and title_sim < 0.55:
        return LinkCheckResult(
            year=year,
            rank=rank,
            list_count=song.list_count,
            song_id=song.id,
            artist=song.artist,
            title=song.name,
            platform="apple_music",
            override_column=override_col,
            current_id=track_id,
            current_url=apple_url,
            status="metadata_drift",
            severity="warning",
            http_status=200,
            live_artist=live_artist,
            live_title=live_title,
            live_isrc=live_isrc,
            similarity=best_sim,
            replacement_url=canonical_geo_url if canonical_geo_url != apple_url else None,
            notes=f"low_metadata_similarity(combined={comb_sim:.2f}, title={title_sim:.2f})",
        )

    notes = ""
    if live_isrc and is_valid_isrc(song.id) and live_isrc != song.id.upper():
        notes = f"live_isrc={live_isrc} (song.id={song.id})"

    return LinkCheckResult(
        year=year,
        rank=rank,
        list_count=song.list_count,
        song_id=song.id,
        artist=song.artist,
        title=song.name,
        platform="apple_music",
        override_column=override_col,
        current_id=track_id,
        current_url=apple_url,
        status="ok",
        severity="ok",
        http_status=200,
        live_artist=live_artist,
        live_title=live_title,
        live_isrc=live_isrc,
        similarity=best_sim,
        notes=notes,
    )


def evaluate_web_url_probe(
    *,
    year: int,
    rank: int,
    song: Song,
    platform: Literal["bandcamp", "soundcloud", "other", "apple_music"],
    url: str,
    probe: dict[str, Any],
    current_id: str | None = None,
) -> LinkCheckResult:
    """Evaluate a `PoliteHttpProber` result for Bandcamp, SoundCloud, `other`, or Apple web fallback."""
    override_col = OVERRIDE_COLUMN_BY_PLATFORM[platform]

    if not probe.get("ok_transport"):
        return LinkCheckResult(
            year=year,
            rank=rank,
            list_count=song.list_count,
            song_id=song.id,
            artist=song.artist,
            title=song.name,
            platform=platform,
            override_column=override_col,
            current_id=current_id,
            current_url=url,
            status="check_error",
            severity="warning",
            notes=str(probe.get("error") or "transport_error"),
        )

    http_status = probe.get("http_status")
    final_url = str(probe.get("final_url") or url)

    if http_status in (404, 410):
        return LinkCheckResult(
            year=year,
            rank=rank,
            list_count=song.list_count,
            song_id=song.id,
            artist=song.artist,
            title=song.name,
            platform=platform,
            override_column=override_col,
            current_id=current_id,
            current_url=url,
            status="dead",
            severity="error",
            http_status=int(http_status),
            notes=f"http_status={http_status}",
        )

    if isinstance(http_status, int) and http_status >= 400:
        return LinkCheckResult(
            year=year,
            rank=rank,
            list_count=song.list_count,
            song_id=song.id,
            artist=song.artist,
            title=song.name,
            platform=platform,
            override_column=override_col,
            current_id=current_id,
            current_url=url,
            status="check_error",
            severity="warning",
            http_status=http_status,
            notes=str(probe.get("error") or f"http_status={http_status}"),
        )

    # Extract live artist & title depending on platform
    live_artist: str | None = probe.get("live_artist")
    live_title: str | None = probe.get("live_title")
    og_title = probe.get("og_title")
    html_title = probe.get("html_title")

    if platform == "bandcamp":
        if live_artist is None and live_title is None:
            live_artist, live_title = _parse_bandcamp_page_title(og_title, html_title)
        orig_parsed = urlparse(url)
        final_parsed = urlparse(final_url)
        orig_is_release = bool(_BANDCAMP_RELEASE_PATH_RE.match(orig_parsed.path))
        final_is_release = bool(_BANDCAMP_RELEASE_PATH_RE.match(final_parsed.path))
        # Bandcamp silently 302-redirects deleted/private tracks to `/`, `/music`, or `bandcamp.com`
        if orig_is_release and not final_is_release:
            return LinkCheckResult(
                year=year,
                rank=rank,
                list_count=song.list_count,
                song_id=song.id,
                artist=song.artist,
                title=song.name,
                platform=platform,
                override_column=override_col,
                current_id=current_id,
                current_url=url,
                status="dead",
                severity="error",
                http_status=int(http_status or 200),
                live_artist=live_artist,
                live_title=live_title,
                notes=f"redirected_to_non_release_page({final_url})",
            )
    elif live_title is None:
        live_title = og_title or html_title

    comb_sim, title_sim = compute_metadata_similarity(
        song.artist, song.name, live_artist, live_title
    )
    best_sim = max(comb_sim, title_sim) if (live_artist or live_title) else None

    # Check non-trivial redirects (e.g. Bandcamp artist renamed subdomain or slug)
    redirected = _normalize_url_for_redirect_compare(url) != _normalize_url_for_redirect_compare(final_url)
    clean_replacement = _clean_redirect_target_url(final_url) if redirected else None
    if platform == "apple_music" and clean_replacement:
        clean_replacement = to_geo_apple_music_url(clean_replacement)
        if _normalize_url_for_redirect_compare(clean_replacement) == _normalize_url_for_redirect_compare(url):
            redirected = False
            clean_replacement = None

    # Metadata drift check on Bandcamp / SoundCloud / Apple web fallback
    # (Skip strict title-drift warning on generic `other` URLs like Discogs/Submerge catalog pages)
    if (
        platform in ("bandcamp", "soundcloud", "apple_music")
        and (live_title or live_artist)
        and comb_sim < 0.50
        and title_sim < 0.50
    ):
        notes = f"low_title_similarity(combined={comb_sim:.2f}, title={title_sim:.2f})"
        if redirected and clean_replacement:
            notes += f"; redirected_to={clean_replacement}"
        return LinkCheckResult(
            year=year,
            rank=rank,
            list_count=song.list_count,
            song_id=song.id,
            artist=song.artist,
            title=song.name,
            platform=platform,
            override_column=override_col,
            current_id=current_id,
            current_url=url,
            status="metadata_drift",
            severity="warning",
            http_status=int(http_status or 200),
            live_artist=live_artist,
            live_title=live_title,
            similarity=best_sim,
            replacement_url=clean_replacement,
            notes=notes,
        )

    if redirected and clean_replacement:
        return LinkCheckResult(
            year=year,
            rank=rank,
            list_count=song.list_count,
            song_id=song.id,
            artist=song.artist,
            title=song.name,
            platform=platform,
            override_column=override_col,
            current_id=current_id,
            current_url=url,
            status="redirected",
            severity="warning",
            http_status=int(http_status or 200),
            live_artist=live_artist,
            live_title=live_title,
            similarity=best_sim,
            replacement_url=clean_replacement,
            notes=f"redirected({url} -> {clean_replacement})",
        )

    return LinkCheckResult(
        year=year,
        rank=rank,
        list_count=song.list_count,
        song_id=song.id,
        artist=song.artist,
        title=song.name,
        platform=platform,
        override_column=override_col,
        current_id=current_id,
        current_url=url,
        status="ok",
        severity="ok",
        http_status=int(http_status or 200),
        live_artist=live_artist,
        live_title=live_title,
        similarity=best_sim,
    )


def _extract_apple_storefront(url: str) -> str:
    m = _APPLE_STOREFRONT_RE.match(urlparse(url).path)
    return m.group(1).lower() if m else "us"


def check_year_links(
    payload: DataJson,
    *,
    platforms: tuple[PlatformName, ...] = ALL_PLATFORMS,
    top_n: int | None = None,
    sp_client: spotipy.Spotify | None = None,
    apple_client: AppleMusicClient | None = None,
    yt_fetcher: ThreadSafeYTMusicFetcher | None = None,
    http_prober: PoliteHttpProber | None = None,
    probe_cache: JsonDiskCache | None = None,
    refresh: bool = False,
    cache_ttl_hours: float = 24.0,
    max_yt_workers: int = 8,
    max_web_workers: int = 4,
    spotify_market: str = "US",
) -> list[LinkCheckResult]:
    """Audit all selected platform media links across `payload` (`DataJson`)."""
    year = payload.year
    ranked = rank_songs(
        payload,
        curve_position=payload.config.ranking.curve_position,
        min_sources=1,
    )
    if top_n is not None and top_n > 0:
        ranked = ranked[:top_n]

    ranked_songs: list[tuple[int, Song]] = [(item.rank, item.song) for item in ranked]
    ttl_seconds = max(0.0, cache_ttl_hours * 3600.0)
    now_ts = time.time()

    results: list[LinkCheckResult] = []

    # 1. YouTube (`youtube_video` and/or `youtube_music`)
    want_ytv = "youtube_video" in platforms
    want_ytm = "youtube_music" in platforms
    if want_ytv or want_ytm:
        yt_targets: list[tuple[int, Song, Literal["youtube_video", "youtube_music"], str]] = []
        unique_vids: list[str] = []
        seen_vids: set[str] = set()

        for rank, song in ranked_songs:
            yt = song.media.youtube
            if not yt:
                continue
            if want_ytv and yt.video_id:
                yt_targets.append((rank, song, "youtube_video", yt.video_id))
                if yt.video_id not in seen_vids:
                    seen_vids.add(yt.video_id)
                    unique_vids.append(yt.video_id)
            if want_ytm and yt.music_id:
                yt_targets.append((rank, song, "youtube_music", yt.music_id))
                if yt.music_id not in seen_vids:
                    seen_vids.add(yt.music_id)
                    unique_vids.append(yt.music_id)

        yt_details_by_id: dict[str, dict[str, Any]] = {}
        missing_vids: list[str] = []
        for vid in unique_vids:
            cached = _cache_get_fresh(
                probe_cache, f"yt:{vid}", refresh=refresh, ttl_seconds=ttl_seconds, now_ts=now_ts
            )
            if cached is not None:
                yt_details_by_id[vid] = cached
            else:
                missing_vids.append(vid)

        if missing_vids:
            fetcher = yt_fetcher or ThreadSafeYTMusicFetcher(request_pause_s=0.05)
            with ThreadPoolExecutor(max_workers=max_yt_workers) as pool:
                fut_map = {
                    pool.submit(fetcher.get_video_details, vid, check_oembed=True): vid
                    for vid in missing_vids
                }
                for fut in as_completed(fut_map):
                    vid = fut_map[fut]
                    info = fut.result()
                    yt_details_by_id[vid] = info
                    if not str(info.get("playability_status") or "").startswith("ERROR:"):
                        _cache_put_fresh(probe_cache, f"yt:{vid}", info, now_ts=now_ts)
            if probe_cache is not None:
                probe_cache.save()

        for rank, song, plat, vid in yt_targets:
            results.append(
                evaluate_youtube_probe(
                    year=year,
                    rank=rank,
                    song=song,
                    platform=plat,
                    video_id=vid,
                    details=yt_details_by_id.get(vid, {}),
                )
            )
        # Only compute cross-fallback impact when both YouTube streams were audited (or song has only one)
        if want_ytv and want_ytm:
            apply_youtube_player_impact(results)

    # 2. Spotify (`spotify.id`, batch 50)
    if "spotify" in platforms:
        sp_targets: list[tuple[int, Song, str]] = [
            (rank, song, song.media.spotify.id)
            for rank, song in ranked_songs
            if song.media.spotify and song.media.spotify.id
        ]
        if sp_targets:
            sp_items_by_id: dict[str, dict[str, Any] | None] = {}
            missing_sp_ids: list[str] = []
            seen_sp: set[str] = set()
            for _, _, sid in sp_targets:
                if sid in seen_sp:
                    continue
                seen_sp.add(sid)
                cached = _cache_get_fresh(
                    probe_cache,
                    f"spotify:{spotify_market}:{sid}",
                    refresh=refresh,
                    ttl_seconds=ttl_seconds,
                    now_ts=now_ts,
                )
                if cached is not None:
                    sp_items_by_id[sid] = cached.get("item")
                else:
                    missing_sp_ids.append(sid)

            if missing_sp_ids and sp_client is None:
                for rank, song, sid in sp_targets:
                    if sid in sp_items_by_id:
                        results.append(
                            evaluate_spotify_track_item(
                                year=year,
                                rank=rank,
                                song=song,
                                spotify_id=sid,
                                item=sp_items_by_id[sid],
                            )
                        )
                    else:
                        results.append(
                            LinkCheckResult(
                                year=year,
                                rank=rank,
                                list_count=song.list_count,
                                song_id=song.id,
                                artist=song.artist,
                                title=song.name,
                                platform="spotify",
                                override_column=OVERRIDE_COLUMN_BY_PLATFORM["spotify"],
                                current_id=sid,
                                current_url=f"https://open.spotify.com/track/{sid}",
                                status="skipped_no_credentials",
                                severity="info",
                                notes="Missing SPOTIPY_CLIENT_ID / SPOTIPY_CLIENT_SECRET",
                            )
                        )
            else:
                if missing_sp_ids and sp_client is not None:
                    for start in range(0, len(missing_sp_ids), 50):
                        chunk = missing_sp_ids[start : start + 50]
                        raw_resp = sp_client.tracks(chunk, market=spotify_market) or {}
                        returned_list = list(raw_resp.get("tracks") or [])
                        # Index positionally so relinked tracks (`item['id'] != requested_id`) map to `requested_id`
                        for idx, req_id in enumerate(chunk):
                            item = returned_list[idx] if idx < len(returned_list) else None
                            sp_items_by_id[req_id] = item
                            _cache_put_fresh(
                                probe_cache,
                                f"spotify:{spotify_market}:{req_id}",
                                {"item": item},
                                now_ts=now_ts,
                            )
                    if probe_cache is not None:
                        probe_cache.save()

                for rank, song, sid in sp_targets:
                    results.append(
                        evaluate_spotify_track_item(
                            year=year,
                            rank=rank,
                            song=song,
                            spotify_id=sid,
                            item=sp_items_by_id.get(sid),
                        )
                    )

    # 3. Apple Music (`apple.url`, batch 50 via Catalog API when available, else polite HTTP fallback)
    prober = http_prober or PoliteHttpProber()
    if "apple_music" in platforms:
        am_targets: list[tuple[int, Song, str, str | None, str]] = []
        for rank, song in ranked_songs:
            if song.media.apple and song.media.apple.url:
                u = song.media.apple.url
                am_targets.append(
                    (rank, song, u, extract_apple_music_track_id(u), _extract_apple_storefront(u))
                )

        if am_targets:
            if apple_client is not None:
                am_items_by_key: dict[tuple[str, str], dict[str, Any] | None] = {}
                missing_by_sf: dict[str, list[str]] = defaultdict(list)
                seen_am: set[tuple[str, str]] = set()
                for _, _, _, tid, sf in am_targets:
                    if not tid or (sf, tid) in seen_am:
                        continue
                    seen_am.add((sf, tid))
                    cached = _cache_get_fresh(
                        probe_cache,
                        f"apple_api:{sf}:{tid}",
                        refresh=refresh,
                        ttl_seconds=ttl_seconds,
                        now_ts=now_ts,
                    )
                    if cached is not None:
                        am_items_by_key[(sf, tid)] = cached.get("item")
                    else:
                        missing_by_sf[sf].append(tid)

                orig_sf = apple_client.storefront
                try:
                    for sf, id_list in missing_by_sf.items():
                        apple_client.storefront = sf
                        for start in range(0, len(id_list), 50):
                            chunk = id_list[start : start + 50]
                            payload_json = apple_client._get_json("songs", {"ids": ",".join(chunk)})
                            by_id = {
                                str(it["id"]): it
                                for it in (payload_json.get("data") or [])
                                if isinstance(it, dict) and it.get("id")
                            }
                            for tid in chunk:
                                item = by_id.get(tid)
                                am_items_by_key[(sf, tid)] = item
                                _cache_put_fresh(
                                    probe_cache,
                                    f"apple_api:{sf}:{tid}",
                                    {"item": item},
                                    now_ts=now_ts,
                                )
                    if probe_cache is not None:
                        probe_cache.save()
                finally:
                    apple_client.storefront = orig_sf

                for rank, song, u, tid, sf in am_targets:
                    if not tid:
                        probe = prober.probe_url(u)
                        results.append(
                            evaluate_web_url_probe(
                                year=year,
                                rank=rank,
                                song=song,
                                platform="apple_music",
                                url=u,
                                probe=probe,
                                current_id=None,
                            )
                        )
                    else:
                        results.append(
                            evaluate_apple_catalog_item(
                                year=year,
                                rank=rank,
                                song=song,
                                apple_url=u,
                                track_id=tid,
                                item=am_items_by_key.get((sf, tid)),
                            )
                        )
            else:
                # Web HTTP fallback when APPLE_MUSIC_* credentials are not configured
                unique_am_urls = list(dict.fromkeys(t[2] for t in am_targets))
                am_probes: dict[str, dict[str, Any]] = {}
                missing_am_urls: list[str] = []
                for u in unique_am_urls:
                    cached = _cache_get_fresh(
                        probe_cache, f"web:{u}", refresh=refresh, ttl_seconds=ttl_seconds, now_ts=now_ts
                    )
                    if cached is not None:
                        am_probes[u] = cached
                    else:
                        missing_am_urls.append(u)
                if missing_am_urls:
                    with ThreadPoolExecutor(max_workers=max_web_workers) as pool:
                        fut_map = {pool.submit(prober.probe_url, u): u for u in missing_am_urls}
                        for fut in as_completed(fut_map):
                            u = fut_map[fut]
                            pr = fut.result()
                            am_probes[u] = pr
                            if pr.get("ok_transport") and not _is_transient_http_status(
                                pr.get("http_status")
                            ):
                                _cache_put_fresh(probe_cache, f"web:{u}", pr, now_ts=now_ts)
                    if probe_cache is not None:
                        probe_cache.save()
                for rank, song, u, tid, _sf in am_targets:
                    results.append(
                        evaluate_web_url_probe(
                            year=year,
                            rank=rank,
                            song=song,
                            platform="apple_music",
                            url=u,
                            probe=am_probes[u],
                            current_id=tid,
                        )
                    )

    # 4. Bandcamp, SoundCloud, & `other` URLs
    web_targets: list[tuple[int, Song, Literal["bandcamp", "soundcloud", "other"], str]] = []
    for rank, song in ranked_songs:
        if "bandcamp" in platforms and song.media.bandcamp and song.media.bandcamp.url:
            web_targets.append((rank, song, "bandcamp", song.media.bandcamp.url))
        if "soundcloud" in platforms and song.media.soundcloud and song.media.soundcloud.url:
            web_targets.append((rank, song, "soundcloud", song.media.soundcloud.url))
        if "other" in platforms and song.media.other and song.media.other.url:
            web_targets.append((rank, song, "other", song.media.other.url))

    if web_targets:
        unique_web: list[tuple[Literal["bandcamp", "soundcloud", "other"], str]] = list(
            dict.fromkeys((plat, u) for _, _, plat, u in web_targets)
        )
        web_probes: dict[tuple[str, str], dict[str, Any]] = {}
        missing_web: list[tuple[Literal["bandcamp", "soundcloud", "other"], str]] = []
        for plat, u in unique_web:
            cache_key = f"sc:{u}" if plat == "soundcloud" else f"web:{u}"
            cached = _cache_get_fresh(
                probe_cache, cache_key, refresh=refresh, ttl_seconds=ttl_seconds, now_ts=now_ts
            )
            if cached is not None:
                web_probes[(plat, u)] = cached
            else:
                missing_web.append((plat, u))

        if missing_web:
            with ThreadPoolExecutor(max_workers=max_web_workers) as pool:
                fut_map = {
                    pool.submit(
                        prober.probe_soundcloud if plat == "soundcloud" else prober.probe_url,
                        u,
                    ): (plat, u)
                    for plat, u in missing_web
                }
                for fut in as_completed(fut_map):
                    plat, u = fut_map[fut]
                    pr = fut.result()
                    web_probes[(plat, u)] = pr
                    if pr.get("ok_transport") and not _is_transient_http_status(
                        pr.get("http_status")
                    ):
                        cache_key = f"sc:{u}" if plat == "soundcloud" else f"web:{u}"
                        _cache_put_fresh(probe_cache, cache_key, pr, now_ts=now_ts)
            if probe_cache is not None:
                probe_cache.save()

        for rank, song, plat, u in web_targets:
            results.append(
                evaluate_web_url_probe(
                    year=year,
                    rank=rank,
                    song=song,
                    platform=plat,
                    url=u,
                    probe=web_probes[(plat, u)],
                )
            )

    # Sort deterministically: rank ascending, then canonical platform order
    plat_order = {p: idx for idx, p in enumerate(ALL_PLATFORMS)}
    results.sort(key=lambda r: (r.rank, plat_order.get(r.platform, 99)))
    return results


def summarize_link_check_results(
    results: list[LinkCheckResult],
    *,
    year: int,
    song_count: int,
    platforms: tuple[PlatformName, ...],
    include_ok_in_json: bool = False,
) -> dict[str, Any]:
    """Build structured JSON summary + sorted `issues` list from `LinkCheckResult` records."""
    severity_counts: Counter[str] = Counter(r.severity for r in results)
    by_platform: dict[str, dict[str, int]] = {}
    for p in platforms:
        p_rows = [r for r in results if r.platform == p]
        status_counts = Counter(r.status for r in p_rows)
        entry: dict[str, int] = {"checked": len(p_rows), "ok": status_counts.get("ok", 0)}
        for st in (
            "dead",
            "unembeddable",
            "unplayable",
            "relinked",
            "redirected",
            "metadata_drift",
            "check_error",
            "skipped_no_credentials",
        ):
            if status_counts.get(st):
                entry[st] = status_counts[st]
        by_platform[p] = entry

    broken_yt_songs = sorted(
        {r.song_id for r in results if r.player_impact == "player_broken"}
    )

    issues = [r for r in results if r.status != "ok"]
    plat_order = {p: idx for idx, p in enumerate(ALL_PLATFORMS)}
    issues.sort(
        key=lambda r: (
            SEVERITY_SORT_ORDER.get(r.severity, 9),
            r.rank,
            plat_order.get(r.platform, 99),
        )
    )

    report: dict[str, Any] = {
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "year": year,
        "song_count": song_count,
        "platforms_checked": list(platforms),
        "summary": {
            "total_checked": len(results),
            "ok": severity_counts.get("ok", 0),
            "errors": severity_counts.get("error", 0),
            "warnings": severity_counts.get("warning", 0),
            "info": severity_counts.get("info", 0),
            "youtube_player_broken_songs": len(broken_yt_songs),
            "by_platform": by_platform,
        },
        "issues": [r.to_dict() for r in issues],
    }
    if include_ok_in_json:
        report["all_results"] = [r.to_dict() for r in results]
    return report


def write_link_check_outputs(
    results: list[LinkCheckResult],
    report: dict[str, Any],
    *,
    csv_path: Path,
    json_path: Path,
    include_ok_in_csv: bool = False,
) -> None:
    """Write structured JSON report (`json_path`) and actionable CSV table (`csv_path`)."""
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    csv_path.parent.mkdir(parents=True, exist_ok=True)
    plat_order = {p: idx for idx, p in enumerate(ALL_PLATFORMS)}
    rows_to_write = (
        list(results)
        if include_ok_in_csv
        else [r for r in results if r.status != "ok"]
    )
    rows_to_write.sort(
        key=lambda r: (
            SEVERITY_SORT_ORDER.get(r.severity, 9),
            r.rank,
            plat_order.get(r.platform, 99),
        )
    )

    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(CSV_FIELDNAMES))
        writer.writeheader()
        for r in rows_to_write:
            writer.writerow(r.to_dict())


def format_terminal_summary(
    report: dict[str, Any],
    *,
    csv_path: Path,
    json_path: Path,
    max_preview_issues: int = 15,
) -> str:
    """Format a concise human-readable terminal summary table for one audited year."""
    s = report["summary"]
    lines: list[str] = [
        f"=== Link & Embeddability Check: {report['year']} ({report['song_count']} songs) ===",
        (
            f"Total checked: {s['total_checked']} | OK: {s['ok']} | "
            f"Errors: {s['errors']} | Warnings: {s['warnings']}"
            + (f" | Info: {s['info']}" if s.get("info") else "")
            + f" | Player-broken songs: {s['youtube_player_broken_songs']}"
        ),
        "",
        f"{'Platform':<16} {'Checked':>8} {'OK':>8}  Non-OK Breakdown",
        f"{'-' * 16} {'-' * 8} {'-' * 8}  {'-' * 36}",
    ]
    for plat, p_stats in s["by_platform"].items():
        extras = [
            f"{k}={v}"
            for k, v in p_stats.items()
            if k not in ("checked", "ok") and v
        ]
        extra_str = ", ".join(extras) if extras else "-"
        lines.append(f"{plat:<16} {p_stats['checked']:>8} {p_stats['ok']:>8}  {extra_str}")

    issues: list[dict[str, Any]] = report.get("issues") or []
    actionable = [it for it in issues if it.get("status") != "skipped_no_credentials"]
    if actionable:
        lines.append("")
        lines.append(f"Top actionable findings (showing {min(len(actionable), max_preview_issues)} of {len(actionable)}):")
        for it in actionable[:max_preview_issues]:
            impact = f" [{it['player_impact']}]" if it.get("player_impact") else ""
            repl = (
                f" -> {it['replacement_id'] or it['replacement_url']}"
                if (it.get("replacement_id") or it.get("replacement_url"))
                else ""
            )
            lines.append(
                f"  [{it['severity'].upper()}] #{it['rank']} {it['artist']} — {it['title']} "
                f"({it['platform']}: {it['status']}{impact}){repl}"
            )

    lines.append("")
    lines.append(f"Saved CSV : {csv_path}")
    lines.append(f"Saved JSON: {json_path}")
    return "\n".join(lines)


def _discover_repo_root(explicit_root: Path | None = None) -> Path:
    if explicit_root is not None:
        return explicit_root.resolve()
    here = Path(__file__).resolve()
    # python/src/consensus_songs/link_checker.py -> parents[3] is repo root
    candidate = here.parents[3]
    if (candidate / "site" / "data" / "years.json").exists():
        return candidate
    cwd = Path.cwd().resolve()
    if (cwd / "site" / "data" / "years.json").exists():
        return cwd
    if (cwd.parent / "site" / "data" / "years.json").exists():
        return cwd.parent
    return candidate


def _try_build_optional_clients(
    *,
    platforms: tuple[PlatformName, ...],
    env_path: Path | None,
) -> tuple[spotipy.Spotify | None, AppleMusicClient | None]:
    if env_path is not None and env_path.exists():
        from dotenv import load_dotenv

        load_dotenv(env_path)

    sp_client: spotipy.Spotify | None = None
    if (
        "spotify" in platforms
        and os.getenv("SPOTIPY_CLIENT_ID")
        and os.getenv("SPOTIPY_CLIENT_SECRET")
    ):
        sp_client = build_spotify_client(env_path=None)

    apple_client: AppleMusicClient | None = None
    if (
        "apple_music" in platforms
        and os.getenv("APPLE_MUSIC_KEY_ID")
        and os.getenv("APPLE_MUSIC_TEAM_ID")
        and os.getenv("APPLE_MUSIC_AUTH_KEY")
    ):
        apple_client = AppleMusicClient.from_env(env_path=None)

    return sp_client, apple_client


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="check-links",
        description=(
            "Audit published media IDs, URLs, redirects, and YouTube embeddability across "
            "site/data/<year>/data.json and write structured CSV + JSON reports."
        ),
    )
    parser.add_argument(
        "--year",
        type=int,
        action="append",
        dest="years",
        help="Edition year to audit (repeatable, e.g. --year 2025 --year 2026; defaults to all years in site/data/years.json).",
    )
    parser.add_argument(
        "--platforms",
        default="all",
        help=(
            "Comma-separated platforms to audit: all, youtube (or youtube_video,youtube_music), "
            "spotify, apple_music (or apple), bandcamp, soundcloud, other (default: all)."
        ),
    )
    parser.add_argument(
        "--top",
        type=int,
        default=None,
        help="Audit only the top N songs in default Consensus ranking order (e.g. --top 100).",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=None,
        help="Repository root directory containing site/data/years.json (auto-detected by default).",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Path to .env file for Spotify / Apple Music API credentials (defaults to <repo-root>/.env).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Directory for output files (defaults to years/<year>/caches/).",
    )
    parser.add_argument(
        "--csv-out",
        type=Path,
        default=None,
        help="Explicit CSV output path (single-year runs only; defaults to <output-dir>/link_check_issues.csv).",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=None,
        help="Explicit JSON output path (single-year runs only; defaults to <output-dir>/link_check_report.json).",
    )
    parser.add_argument(
        "--include-ok",
        action="store_true",
        help="Include 'ok' rows in CSV output and 'all_results' in JSON output (default: write non-OK issues only).",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Ignore recent probe cache entries and force fresh live requests.",
    )
    parser.add_argument(
        "--cache-ttl-hours",
        type=float,
        default=24.0,
        help="Reuse recent probe cache entries younger than HOURS (default: 24.0; set 0 to disable).",
    )
    parser.add_argument(
        "--yt-workers",
        type=int,
        default=8,
        help="Max concurrent YouTube get_song/oEmbed workers (default: 8).",
    )
    parser.add_argument(
        "--web-workers",
        type=int,
        default=4,
        help="Max concurrent web HTTP workers (default: 4; per-host throttling still applies).",
    )
    parser.add_argument(
        "--fail-on-error",
        action="store_true",
        help="Exit with code 1 if any severity='error' link issue is detected.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        platforms = parse_platforms_arg(args.platforms)
    except ValueError as exc:
        parser.error(str(exc))

    repo_root = _discover_repo_root(args.repo_root)
    site_dir = repo_root / "site"
    manifest_path = site_dir / "data" / "years.json"
    manifest = [
        YearManifestEntry.model_validate(item)
        for item in json.loads(manifest_path.read_text(encoding="utf-8"))
    ]
    manifest_by_year = {entry.year: entry for entry in manifest}
    available_years = [entry.year for entry in manifest]

    target_years = list(dict.fromkeys(args.years)) if args.years else available_years
    for y in target_years:
        if y not in manifest_by_year:
            parser.error(f"Year {y} not found in {manifest_path} (available: {available_years})")

    if len(target_years) > 1 and (args.csv_out is not None or args.json_out is not None):
        parser.error("--csv-out / --json-out can only be used when auditing a single --year (use --output-dir instead).")

    env_path = args.env_file if args.env_file is not None else (repo_root / ".env")
    sp_client, apple_client = _try_build_optional_clients(
        platforms=platforms,
        env_path=env_path,
    )
    yt_fetcher = (
        ThreadSafeYTMusicFetcher(request_pause_s=0.05)
        if ("youtube_video" in platforms or "youtube_music" in platforms)
        else None
    )
    http_prober = PoliteHttpProber()

    total_errors = 0
    try:
        for idx, year in enumerate(target_years):
            if idx > 0:
                print()
            rel_data_path = manifest_by_year[year].data_path.lstrip("/")
            data_path = site_dir / rel_data_path
            payload = load_data_json(data_path)

            default_year_cache_dir = repo_root / "years" / str(year) / "caches"
            out_dir = (
                (args.output_dir / str(year) if len(target_years) > 1 else args.output_dir)
                if args.output_dir is not None
                else default_year_cache_dir
            )
            probe_cache = (
                JsonDiskCache(default_year_cache_dir / "link_check_probe_cache.json", autosave_every=25)
                if args.cache_ttl_hours > 0
                else None
            )

            results = check_year_links(
                payload,
                platforms=platforms,
                top_n=args.top,
                sp_client=sp_client,
                apple_client=apple_client,
                yt_fetcher=yt_fetcher,
                http_prober=http_prober,
                probe_cache=probe_cache,
                refresh=args.refresh,
                cache_ttl_hours=args.cache_ttl_hours,
                max_yt_workers=args.yt_workers,
                max_web_workers=args.web_workers,
            )

            audited_song_count = min(len(payload.songs), args.top) if (args.top and args.top > 0) else len(payload.songs)
            report = summarize_link_check_results(
                results,
                year=year,
                song_count=audited_song_count,
                platforms=platforms,
                include_ok_in_json=args.include_ok,
            )
            csv_path = args.csv_out or (out_dir / "link_check_issues.csv")
            json_path = args.json_out or (out_dir / "link_check_report.json")
            write_link_check_outputs(
                results,
                report,
                csv_path=csv_path,
                json_path=json_path,
                include_ok_in_csv=args.include_ok,
            )
            print(format_terminal_summary(report, csv_path=csv_path, json_path=json_path))
            total_errors += int(report["summary"]["errors"])
    finally:
        if apple_client is not None:
            apple_client.close()

    if args.fail_on_error and total_errors > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
