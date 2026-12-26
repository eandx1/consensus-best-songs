"""Stage 3 automated Bandcamp link hydration via Wikidata SPARQL, cached web search, and two-tier verification."""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol
from urllib.parse import urlparse

import httpx
import pandas as pd

from .cache import JsonDiskCache
from .systemone import SystemOneClient, abbreviate_review_text
from .verifier import (
    _FEAT_CLAUSE_RE,
    MatchQuery,
    MatchVerifier,
    RapidFuzzMatchVerifier,
    TrackCandidate,
    _base_title,
    _fold_text,
)

WIKIDATA_SPARQL_URL = "https://query.wikidata.org/sparql"
SERPER_SEARCH_URL = "https://google.serper.dev/search"
BRAVE_SEARCH_URL = "https://api.search.brave.com/res/v1/web/search"

WIKIDATA_USER_AGENT = (
    "TheStereoRecordBot/1.2 (https://www.thestereorecord.com; contact@thestereorecord.com) httpx"
)

BandcampStatus = Literal["accepted", "review", "missing", "override", "scraped"]
BandcampUrlKind = Literal["track", "album"]

_RESERVED_BANDCAMP_SUBDOMAINS: frozenset[str] = frozenset(
    {"www", "daily", "bandcamp", "get", "artists", "labels"}
)

_BANDCAMP_HOST_RE = re.compile(r"^([a-z0-9-]+)\.bandcamp\.com$", re.IGNORECASE)
_BANDCAMP_SLUG_RE = re.compile(r"^[a-z0-9-]+$", re.IGNORECASE)
_DISPLAYED_LINK_BREADCRUMB_RE = re.compile(
    r"^https?://([a-z0-9-]+)\.bandcamp\.com\s*›\s*(track|album)\s*›\s*([a-z0-9-]+)$",
    re.IGNORECASE,
)

# Hard bootleg/cover/derivative indicators on Bandcamp that should always be rejected when unrequested.
_HARD_BOOTLEG_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (label, re.compile(pat, re.IGNORECASE))
    for label, pat in (
        ("flip", r"\bflip\b"),
        ("refix", r"\brefix\b"),
        ("bootleg", r"\bbootleg\b"),
        ("mashup", r"\bmash[- ]?up\b"),
        ("stems", r"\bstems\b"),
        ("karaoke", r"\bkaraoke\b"),
        ("tribute", r"\btribute\b"),
        ("8bit", r"\b8[- ]?bit\b"),
        ("lullaby", r"\blullaby\b"),
        ("originally_performed", r"\boriginally\s+performed\b"),
        ("made_famous", r"\bmade\s+famous\s+by\b"),
        ("nightcore", r"\bnightcore\b"),
        ("sped_up", r"\bsped\s+up\b"),
        ("slowed", r"\bslowed\b"),
    )
)

# Version/mix modifiers on Bandcamp that require symmetric presence on query and candidate.
_BANDCAMP_VERSION_MODIFIERS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (word, re.compile(rf"\b{re.escape(word)}\b", re.IGNORECASE))
    for word in (
        "remix",
        "rmx",
        "edit",
        "rework",
        "vip",
        "live",
        "demo",
        "acoustic",
        "instrumental",
        "a cappella",
        "acappella",
        "extended mix",
        "dub mix",
        "cover",
    )
)

_TITLE_SUFFIX_STRIP_RE = re.compile(
    r"\s*(?:[-|]\s*Bandcamp|\s+-\s+Music)\s*$",
    re.IGNORECASE,
)

# Structured Bandcamp snippet patterns indexed by Google / Brave:
# 1) "Kid by DIIV, released 30 October 2026" or "Sheets (feat. Rainy Miller) by Actress, released 18 September 2026"
_SNIPPET_BY_RELEASED_RE = re.compile(
    r"(?:^|\.\.\.\s*|\b\d+\.\s+)(?P<title>[^\n·]{1,140}?)\s+by\s+(?P<artist>[^,\n·]{1,100}?),\s+released\s+\d{1,2}\s+[A-Za-z]+\s+(?P<year>\d{4})",
    re.IGNORECASE,
)
# 2) "4. The Peace. from U by underscores ·" or "7. I'll Change for You. from Album. by Mitski ·"
_SNIPPET_FROM_ALBUM_BY_RE = re.compile(
    r"(?:^|\.\.\.\s*)(?:\d+\.\s+)?(?P<title>[^\n·]{1,140}?)\.\s+from\s+(?P<album>[^\n·]{1,140}?)(?:\s+PRE-ORDER)?\.?\s+by\s+(?P<artist>[^\n·]{1,100}?)(?:,\s+released\s+\d{1,2}\s+[A-Za-z]+\s+\d{4}|\s*(?:·|\.?\s+\d{2}:\d{2}|$))",
    re.IGNORECASE,
)
# 3) "PQC. by daine · Includes unlimited streaming..."
_SNIPPET_TITLE_DOT_BY_RE = re.compile(
    r"(?:^|\.\.\.\s*)(?:\d+\.\s+)?(?P<title>[^\n·]{1,140}?)\.\s+by\s+(?P<artist>[^\n·]{1,100}?)\s*·",
    re.IGNORECASE,
)
# 4) Generic "by {Artist} ·"
_SNIPPET_GENERIC_BY_RE = re.compile(
    r"\bby\s+(?P<artist>[^\n·,]{1,90}?)\s*·",
    re.IGNORECASE,
)
_SNIPPET_RELEASE_YEAR_RE = re.compile(
    r"\breleased\s+\d{1,2}\s+[A-Za-z]+\s+(\d{4})\b",
    re.IGNORECASE,
)
_SNIPPET_TRACK1_RE = re.compile(
    r"\b1\.\s+([^\n·;0-9]{1,90}?)\s+2\.\s+",
)
_SNIPPET_3PLUS_TRACKLIST_RE = re.compile(
    r"\b1\.\s+.+?\b2\.\s+.+?\b3\.\s+",
)
_SNIPPET_MULTITRACK_COUNT_RE = re.compile(
    r"\b([3-9]|\d{2,})\s+tracks,\s+\d+\s+minutes\b",
    re.IGNORECASE,
)

_PRIMARY_ARTIST_FALLBACK_SPLIT_RE = re.compile(
    r"\s*(?:,|\bfeat\.?|\bft\.?|\bfeaturing\b|\bwith\b)\s*",
    re.IGNORECASE,
)


def _extract_wikidata_subdomain(raw_value: str) -> str | None:
    """Normalize a Wikidata `P3283` Bandcamp ID value to a lowercase subdomain token."""
    cleaned = str(raw_value or "").strip().lower()
    if not cleaned:
        return None
    if "bandcamp.com" in cleaned:
        parsed = urlparse(cleaned if "://" in cleaned else f"https://{cleaned}")
        m = _BANDCAMP_HOST_RE.match(parsed.hostname or "")
        if m:
            cleaned = m.group(1).lower()
    cleaned = cleaned.strip("/")
    if _BANDCAMP_SLUG_RE.match(cleaned) and cleaned not in _RESERVED_BANDCAMP_SUBDOMAINS:
        return cleaned
    return None


def fetch_wikidata_bandcamp_ids_batch(
    artist_ids: list[str],
    cache: JsonDiskCache,
    stats: Counter[str],
    *,
    batch_size: int = 250,
    offline_only: bool = False,
    timeout: float = 30.0,
    max_retries: int = 3,
) -> dict[str, list[str]]:
    """Batch-resolve Spotify Artist IDs (`P1902`) -> Bandcamp subdomains (`P3283`) via Wikidata SPARQL."""
    unique_ids: list[str] = []
    seen: set[str] = set()
    for raw in artist_ids:
        aid = str(raw or "").strip()
        if aid and aid not in seen:
            seen.add(aid)
            unique_ids.append(aid)

    out: dict[str, list[str]] = {}
    missing: list[str] = []

    for aid in unique_ids:
        ck = f"spotify_artist:{aid}"
        if cache.has(ck):
            stats["wikidata_bandcamp_cache_hits"] += 1
            out[aid] = list(cache.get(ck) or [])
        else:
            missing.append(aid)

    if not missing:
        return out

    if offline_only:
        stats["wikidata_bandcamp_offline_misses"] += len(missing)
        for aid in missing:
            out[aid] = []
        return out

    headers = {
        "User-Agent": WIKIDATA_USER_AGENT,
        "Accept": "application/sparql-results+json",
    }

    with httpx.Client(timeout=timeout) as client:
        for start in range(0, len(missing), batch_size):
            chunk = missing[start : start + batch_size]
            values_clause = " ".join(f'"{aid}"' for aid in chunk)
            sparql = (
                "SELECT ?spotifyId ?bandcampId WHERE {\n"
                f"  VALUES ?spotifyId {{ {values_clause} }}\n"
                "  ?item wdt:P1902 ?spotifyId ;\n"
                "        wdt:P3283 ?bandcampId .\n"
                "}"
            )
            payload: dict[str, Any] | None = None
            last_exc: Exception | None = None
            for attempt in range(max_retries):
                try:
                    stats["wikidata_sparql_calls"] += 1
                    resp = client.post(
                        WIKIDATA_SPARQL_URL,
                        data={"query": sparql},
                        headers=headers,
                    )
                    if resp.status_code in (429, 500, 502, 503, 504) and attempt + 1 < max_retries:
                        time.sleep(1.5 * (2**attempt))
                        continue
                    resp.raise_for_status()
                    payload = resp.json()
                    break
                except (httpx.HTTPError, ValueError) as exc:
                    last_exc = exc
                    if attempt + 1 < max_retries:
                        time.sleep(1.5 * (2**attempt))
                        continue
                    raise
            if payload is None and last_exc is not None:
                raise last_exc

            grouped: dict[str, list[str]] = {aid: [] for aid in chunk}
            for binding in (payload or {}).get("results", {}).get("bindings", []):
                sp_id = str((binding.get("spotifyId") or {}).get("value") or "").strip()
                bc_raw = str((binding.get("bandcampId") or {}).get("value") or "")
                sub = _extract_wikidata_subdomain(bc_raw)
                if sp_id in grouped and sub and sub not in grouped[sp_id]:
                    grouped[sp_id].append(sub)

            updates: dict[str, Any] = {}
            for aid in chunk:
                subs = grouped[aid]
                updates[f"spotify_artist:{aid}"] = subs
                out[aid] = subs
                if subs:
                    stats["wikidata_bandcamp_resolved"] += 1
                else:
                    stats["wikidata_bandcamp_unlinked"] += 1
            cache.put_many(updates)
            cache.save()

    return out


class BandcampSearchClient(Protocol):
    """Pluggable web search client protocol for Bandcamp discovery."""

    provider_name: str

    def search(self, query: str) -> dict[str, Any]: ...

    def close(self) -> None: ...


class SerperSearchClient:
    """Google Search JSON API client via Serper (`https://google.serper.dev/search`)."""

    provider_name = "serper"

    def __init__(
        self,
        api_key: str,
        *,
        num: int = 5,
        gl: str = "us",
        hl: str = "en",
        timeout: float = 20.0,
        max_retries: int = 3,
        request_pause_s: float = 0.04,
    ) -> None:
        self.api_key = api_key
        self.num = num
        self.gl = gl
        self.hl = hl
        self.max_retries = max_retries
        self.request_pause_s = request_pause_s
        self._http = httpx.Client(timeout=timeout)
        self._pace_lock = threading.Lock()
        self._last_req_ts = 0.0

    @classmethod
    def from_env(cls, env_path: Path | None = None, **kwargs: Any) -> SerperSearchClient:
        if env_path is not None and env_path.exists():
            from dotenv import load_dotenv

            load_dotenv(env_path)
        key = os.getenv("SERPER_API_KEY")
        if not key:
            raise RuntimeError("Missing SERPER_API_KEY in environment or .env")
        return cls(api_key=key, **kwargs)

    def close(self) -> None:
        self._http.close()

    def search(self, query: str) -> dict[str, Any]:
        if self.request_pause_s > 0:
            with self._pace_lock:
                now = time.monotonic()
                wait = self.request_pause_s - (now - self._last_req_ts)
                if wait > 0:
                    time.sleep(wait)
                self._last_req_ts = time.monotonic()

        headers = {
            "X-API-KEY": self.api_key,
            "Content-Type": "application/json",
        }
        body = {
            "q": query,
            "num": self.num,
            "gl": self.gl,
            "hl": self.hl,
        }
        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                resp = self._http.post(SERPER_SEARCH_URL, headers=headers, json=body)
                if resp.status_code in (429, 500, 502, 503, 504) and attempt + 1 < self.max_retries:
                    time.sleep(1.5 * (2**attempt))
                    continue
                resp.raise_for_status()
                return resp.json()
            except (httpx.HTTPError, ValueError) as exc:
                last_exc = exc
                if attempt + 1 < self.max_retries:
                    time.sleep(1.5 * (2**attempt))
                    continue
                raise
        assert last_exc is not None
        raise last_exc


class BraveSearchClient:
    """Fallback Brave Web Search API client (`https://api.search.brave.com/res/v1/web/search`)."""

    provider_name = "brave"

    def __init__(
        self,
        api_key: str,
        *,
        count: int = 5,
        timeout: float = 20.0,
        max_retries: int = 3,
        request_pause_s: float = 0.06,
    ) -> None:
        self.api_key = api_key
        self.count = count
        self.max_retries = max_retries
        self.request_pause_s = request_pause_s
        self._http = httpx.Client(timeout=timeout)
        self._pace_lock = threading.Lock()
        self._last_req_ts = 0.0

    @classmethod
    def from_env(cls, env_path: Path | None = None, **kwargs: Any) -> BraveSearchClient:
        if env_path is not None and env_path.exists():
            from dotenv import load_dotenv

            load_dotenv(env_path)
        key = os.getenv("BRAVE_SEARCH_API_KEY")
        if not key:
            raise RuntimeError("Missing BRAVE_SEARCH_API_KEY in environment or .env")
        return cls(api_key=key, **kwargs)

    def close(self) -> None:
        self._http.close()

    def search(self, query: str) -> dict[str, Any]:
        if self.request_pause_s > 0:
            with self._pace_lock:
                now = time.monotonic()
                wait = self.request_pause_s - (now - self._last_req_ts)
                if wait > 0:
                    time.sleep(wait)
                self._last_req_ts = time.monotonic()

        headers = {
            "X-Subscription-Token": self.api_key,
            "Accept": "application/json",
        }
        params = {"q": query, "count": self.count}
        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                resp = self._http.get(BRAVE_SEARCH_URL, headers=headers, params=params)
                if resp.status_code in (429, 500, 502, 503, 504) and attempt + 1 < self.max_retries:
                    time.sleep(1.5 * (2**attempt))
                    continue
                resp.raise_for_status()
                raw = resp.json()
                results = (raw.get("web") or {}).get("results") or []
                organic = [
                    {
                        "position": idx,
                        "link": item.get("url") or "",
                        "title": item.get("title") or "",
                        "snippet": item.get("description") or "",
                    }
                    for idx, item in enumerate(results, start=1)
                ]
                return {"organic": organic}
            except (httpx.HTTPError, ValueError) as exc:
                last_exc = exc
                if attempt + 1 < self.max_retries:
                    time.sleep(1.5 * (2**attempt))
                    continue
                raise
        assert last_exc is not None
        raise last_exc


def build_bandcamp_search_client_from_env(
    env_path: Path | None = None,
) -> BandcampSearchClient | None:
    """Instantiate `SerperSearchClient` (preferred) or `BraveSearchClient` when API keys exist."""
    if env_path is not None and env_path.exists():
        from dotenv import load_dotenv

        load_dotenv(env_path)
    if os.getenv("SERPER_API_KEY"):
        return SerperSearchClient.from_env(env_path)
    if os.getenv("BRAVE_SEARCH_API_KEY"):
        return BraveSearchClient.from_env(env_path)
    return None


def _clean_str_val(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, str):
        return val.strip()
    try:
        if pd.isna(val):
            return ""
    except (TypeError, ValueError):
        pass
    return str(val).strip()


def build_bandcamp_search_query(
    artist: str,
    title: str,
    *,
    primary_artist: str | None = None,
) -> str:
    """Build an unscoped Bandcamp search query resilient to multi-artist & `(feat. ...)` billing."""
    clean_primary = primary_artist.strip() if isinstance(primary_artist, str) else ""
    chosen_artist = clean_primary
    if not chosen_artist:
        raw_artist = artist.strip()
        parts = [p.strip() for p in _PRIMARY_ARTIST_FALLBACK_SPLIT_RE.split(raw_artist) if p.strip()]
        chosen_artist = parts[0] if parts else raw_artist
        # Split collaborative `Artist A & Artist B` only when not a `& The ...` band name
        if " & " in chosen_artist and not re.search(r"\s&\s+the\b", chosen_artist, re.IGNORECASE):
            chosen_artist = chosen_artist.split(" & ", 1)[0].strip()

    stripped_title = _FEAT_CLAUSE_RE.sub("", title).strip()
    if " + " in stripped_title and clean_primary and clean_primary.casefold() != artist.casefold():
        stripped_title = stripped_title.split(" + ", 1)[0].strip()
    if not stripped_title:
        stripped_title = title.strip()

    q_artist = chosen_artist.replace('"', "").strip()
    q_title = stripped_title.replace('"', "").strip()
    return (
        f'site:bandcamp.com "{q_artist}" "{q_title}" '
        "-inurl:EmbeddedPlayer -site:daily.bandcamp.com"
    )


def normalize_bandcamp_candidate_url(
    link: str | None,
    displayed_link: str | None = None,
) -> tuple[str, str, BandcampUrlKind] | None:
    """Extract a canonical `https://<subdomain>.bandcamp.com/(track|album)/<slug>` URL, rejecting non-Bandcamp links."""
    raw_link = (link or "").strip()
    if raw_link:
        parsed = urlparse(raw_link)
        host = (parsed.hostname or "").lower()
        if parsed.scheme in ("http", "https"):
            m_host = _BANDCAMP_HOST_RE.match(host)
            if m_host:
                subdomain = m_host.group(1).lower()
                if subdomain not in _RESERVED_BANDCAMP_SUBDOMAINS:
                    segments = [seg for seg in parsed.path.split("/") if seg]
                    if len(segments) >= 2 and segments[0].lower() in ("track", "album"):
                        kind: BandcampUrlKind = "track" if segments[0].lower() == "track" else "album"
                        slug = segments[1].lower()
                        if _BANDCAMP_SLUG_RE.match(slug):
                            return (f"https://{subdomain}.bandcamp.com/{kind}/{slug}", subdomain, kind)

            # Safe non-truncated breadcrumb recovery ONLY when Serper wraps a Bandcamp result in `google.com/goto`
            if ("google.com" in host and parsed.path.startswith("/goto")) and displayed_link:
                m_disp = _DISPLAYED_LINK_BREADCRUMB_RE.match(displayed_link.strip())
                if m_disp:
                    subdomain = m_disp.group(1).lower()
                    raw_kind = m_disp.group(2).lower()
                    slug = m_disp.group(3).lower()
                    if subdomain not in _RESERVED_BANDCAMP_SUBDOMAINS and _BANDCAMP_SLUG_RE.match(slug):
                        kind_d: BandcampUrlKind = "track" if raw_kind == "track" else "album"
                        return (f"https://{subdomain}.bandcamp.com/{kind_d}/{slug}", subdomain, kind_d)

    return None


@dataclass(frozen=True)
class BandcampCandidate:
    """Normalized Bandcamp `/track/` or `/album/` search candidate."""

    url: str
    subdomain: str
    url_kind: BandcampUrlKind
    artist_name: str
    title: str
    album_name: str | None = None
    release_year: str | None = None
    is_wikidata_match: bool = False
    is_multitrack_album_mismatch: bool = False
    search_position: int = 1
    search_title: str = ""
    search_snippet: str = ""


@dataclass(frozen=True)
class BandcampResolution:
    """Final Stage 3 Bandcamp hydration decision for one canonical song."""

    canonical_id: str
    status: BandcampStatus
    bandcamp_url: str | None
    bandcamp_check: str | None
    candidate_url: str | None = None
    candidate_artist: str | None = None
    candidate_title: str | None = None
    subdomain: str | None = None
    url_kind: str | None = None
    tier: Literal["tier1_wikidata", "tier2_web"] | None = None
    heuristic_score: float = 0.0
    jev_same_prob: float | None = None
    jev_exact_prob: float | None = None
    notes: str = ""


def parse_bandcamp_search_metadata(
    search_title: str,
    snippet: str,
    *,
    subdomain: str,
    url_kind: BandcampUrlKind,
) -> tuple[str, str, str | None, str | None]:
    """Extract `(artist, title, album, release_year)` from a Bandcamp search title + snippet."""
    clean_title_tag = _TITLE_SUFFIX_STRIP_RE.sub("", (search_title or "").strip()).strip()
    clean_snippet = " ".join((snippet or "").split()).strip()

    snip_title: str | None = None
    snip_artist: str | None = None
    snip_album: str | None = None
    rel_year: str | None = None

    m_rel_yr = _SNIPPET_RELEASE_YEAR_RE.search(clean_snippet)
    if m_rel_yr:
        rel_year = m_rel_yr.group(1)

    m1 = _SNIPPET_BY_RELEASED_RE.search(clean_snippet)
    if m1:
        snip_title = m1.group("title").strip(" .·-")
        snip_artist = m1.group("artist").strip(" .·-")
        rel_year = m1.group("year")

    m2 = _SNIPPET_FROM_ALBUM_BY_RE.search(clean_snippet)
    if m2:
        t2 = m2.group("title").strip(" .·-")
        a2 = m2.group("artist").strip(" .·-")
        alb2 = m2.group("album").strip(" .·-")
        if not snip_title:
            snip_title = t2
        if not snip_artist:
            snip_artist = a2
        snip_album = alb2

    if not (snip_title and snip_artist):
        m3 = _SNIPPET_TITLE_DOT_BY_RE.search(clean_snippet)
        if m3:
            if not snip_title:
                snip_title = m3.group("title").strip(" .·-")
            if not snip_artist:
                snip_artist = m3.group("artist").strip(" .·-")

    if not snip_artist:
        m4 = _SNIPPET_GENERIC_BY_RE.search(clean_snippet)
        if m4:
            snip_artist = m4.group("artist").strip(" .·-")

    tag_title: str | None = None
    tag_artist: str | None = None
    if "|" in clean_title_tag:
        pipe_parts = [p.strip() for p in clean_title_tag.split("|") if p.strip()]
        if len(pipe_parts) >= 2:
            left = pipe_parts[0]
            right = pipe_parts[1]
            # Strip ` - {Album}` from left when snippet confirms `from {Album}`
            if snip_album and " - " in left:
                l_head, l_tail = left.rsplit(" - ", 1)
                if _fold_text(l_tail) == _fold_text(snip_album):
                    left = l_head.strip()
            # Strip ` - {Album/Label}` from right when snippet confirms `by {Artist}`
            if " - " in right:
                r_head, r_tail = right.split(" - ", 1)
                if (snip_artist and _fold_text(r_head) == _fold_text(snip_artist)) or (snip_album and _fold_text(r_tail) == _fold_text(snip_album)):
                    right = r_head.strip()
            tag_title = left
            tag_artist = right
    elif " - " in clean_title_tag:
        dash_parts = [p.strip() for p in clean_title_tag.split(" - ") if p.strip()]
        if len(dash_parts) >= 2:
            # Handle `Artist: Title` vs `Title - Artist` vs `Artist - Title (Remix)`
            if snip_artist and _fold_text(dash_parts[-1]) == _fold_text(snip_artist):
                tag_artist = dash_parts[-1]
                tag_title = " - ".join(dash_parts[:-1])
            elif snip_artist and _fold_text(dash_parts[0]) == _fold_text(snip_artist):
                tag_artist = dash_parts[0]
                tag_title = " - ".join(dash_parts[1:])
            else:
                tag_title = " - ".join(dash_parts[:-1])
                tag_artist = dash_parts[-1]
    elif ": " in clean_title_tag:
        c_left, c_right = clean_title_tag.split(": ", 1)
        if snip_artist and _fold_text(c_left) == _fold_text(snip_artist):
            tag_artist = c_left.strip()
            tag_title = c_right.strip()
        else:
            tag_title = clean_title_tag
    else:
        if clean_title_tag and clean_title_tag.casefold() != "untitled":
            tag_title = clean_title_tag

    # Reconcile tag vs snippet (prefer non-truncated tag title when snippet matches, fall back to snippet)
    final_title = tag_title or snip_title or ""
    if final_title.endswith(("...", "…")) and snip_title and not snip_title.endswith(("...", "…")):
        final_title = snip_title

    final_artist = snip_artist or tag_artist or subdomain
    if tag_artist and not tag_artist.endswith(("...", "…")) and not snip_artist:
        # Prefer snippet artist when tag_artist includes label noise or when tag_artist was absent
        final_artist = tag_artist

    if url_kind == "album" and snip_album and not tag_title:
        final_title = snip_album

    return (final_artist.strip(), final_title.strip(), snip_album, rel_year)


def extract_bandcamp_candidates_from_search(
    search_response: dict[str, Any],
    *,
    target_title: str,
    wikidata_subdomains: set[str] | frozenset[str] = frozenset(),
    max_candidates: int = 5,
) -> list[BandcampCandidate]:
    """Extract deduplicated, normalized `BandcampCandidate` records from a web search response."""
    candidates: list[BandcampCandidate] = []
    seen_urls: set[str] = set()
    q_base = _base_title(target_title)

    for idx, item in enumerate(search_response.get("organic") or [], start=1):
        norm = normalize_bandcamp_candidate_url(
            item.get("link"),
            displayed_link=item.get("displayedLink"),
        )
        if norm is None:
            continue
        clean_url, subdomain, url_kind = norm
        if clean_url in seen_urls:
            continue
        seen_urls.add(clean_url)

        s_title = str(item.get("title") or "").strip()
        s_snip = str(item.get("snippet") or "").strip()
        parsed_artist, parsed_title, parsed_album, rel_year = parse_bandcamp_search_metadata(
            s_title,
            s_snip,
            subdomain=subdomain,
            url_kind=url_kind,
        )
        if not parsed_title:
            continue

        # Check if an `/album/` candidate is a multi-track LP/EP (3+ tracks or Track 1 != target song)
        multitrack_mismatch = False
        if url_kind == "album":
            if _SNIPPET_3PLUS_TRACKLIST_RE.search(s_snip) or _SNIPPET_MULTITRACK_COUNT_RE.search(s_snip):
                multitrack_mismatch = True
            else:
                m_t1 = _SNIPPET_TRACK1_RE.search(s_snip)
                if m_t1:
                    track1_base = _base_title(m_t1.group(1))
                    if q_base and track1_base and track1_base != q_base:
                        multitrack_mismatch = True

        candidates.append(
            BandcampCandidate(
                url=clean_url,
                subdomain=subdomain,
                url_kind=url_kind,
                artist_name=parsed_artist,
                title=parsed_title,
                album_name=parsed_album,
                release_year=rel_year,
                is_wikidata_match=(subdomain in wikidata_subdomains),
                is_multitrack_album_mismatch=multitrack_mismatch,
                search_position=int(item.get("position") or idx),
                search_title=s_title,
                search_snippet=s_snip,
            )
        )
        if len(candidates) >= max_candidates:
            break

    return candidates


def score_bandcamp_candidate(
    query: MatchQuery,
    cand: BandcampCandidate,
    verifier: MatchVerifier,
) -> tuple[float, str, tuple[str, ...]]:
    """Compute a calibrated Bandcamp match score combining RapidFuzz, bootleg guards, and `/track/` priority."""
    q_surface = f"{query.artist} {query.title} {query.featuring or ''}".casefold()
    c_surface = f"{cand.artist_name} {cand.title} {cand.search_title} {cand.url.rsplit('/', 1)[-1].replace('-', ' ')}".casefold()

    # 1. Hard bootleg / stems / flip / refix / mashup / karaoke rejection
    for label, pat in _HARD_BOOTLEG_PATTERNS:
        if pat.search(c_surface) and not pat.search(q_surface):
            return (0.10, f"rejected_bootleg_or_derivative({label})", (f"bootleg:{label}",))

    # 2. Parent multi-track `/album/` pages whose title does not match the song or whose Track 1 is a different song
    tc = TrackCandidate(
        platform="bandcamp",
        track_id=cand.url,
        artist_names=(cand.artist_name,),
        title=cand.title,
        release_date=cand.release_year,
    )
    base_ver = verifier.verify_match(query, tc)
    score = base_ver.probability
    warns = list(base_ver.warnings)

    if cand.url_kind == "album":
        q_base = _base_title(query.title)
        c_base = _base_title(cand.title)
        if not q_base or not c_base or q_base != c_base:
            return (
                min(score, 0.35),
                f"rejected_parent_album_page({base_ver.reason})",
                (*warns, "album_title_mismatch"),
            )
        if cand.is_multitrack_album_mismatch:
            # Multi-track album sharing the title track's name where Track 1 is a different song
            return (
                min(score, 0.45),
                f"rejected_multitrack_album_not_track1({base_ver.reason})",
                (*warns, "multitrack_album_not_track1"),
            )

    # 3. Extra Bandcamp version modifiers (`edit`, `rmx`, `rework`, `vip`, `dub mix`, `cover`)
    extra_mods: list[str] = []
    for mod_word, mod_re in _BANDCAMP_VERSION_MODIFIERS:
        if bool(mod_re.search(c_surface)) != bool(mod_re.search(q_surface)):
            extra_mods.append(mod_word)
            tag = f"modifier_mismatch:{mod_word}"
            if tag not in warns:
                warns.append(tag)

    if extra_mods:
        if cand.is_wikidata_match:
            score = min(score - 0.15, 0.86)
        else:
            # Unrequested remix/edit on a non-Wikidata third-party subdomain -> reject cleanly
            slug_artist_compact = re.sub(r"[^a-z0-9]", "", _fold_text(query.artist.split(",")[0].split("&")[0]))
            sub_compact = cand.subdomain.replace("-", "")
            if slug_artist_compact and slug_artist_compact in sub_compact:
                score = min(score - 0.15, 0.84)
            else:
                return (
                    min(score, 0.30),
                    f"rejected_third_party_remix_or_edit({','.join(extra_mods)})",
                    tuple(warns),
                )

    # 4. Prefer `/track/` over `/album/` when both match the same single/title track
    if cand.url_kind == "track" and score >= 0.85 and not extra_mods:
        score = min(1.0, round(score + 0.01, 4))
    elif cand.url_kind == "album":
        score = round(max(0.0, score - 0.015), 4)

    return (round(score, 4), base_ver.reason, tuple(warns))


def build_bandcamp_systemone_payload(
    *,
    artist: str,
    title: str,
    wikidata_subdomains: list[str],
    review_text: str | None,
    candidates: list[BandcampCandidate],
    target_year: int = 2026,
    model: str = "jev-latest",
) -> dict[str, Any]:
    """Construct a deterministic TypeSafe Jev `/v1/systemone` payload for Bandcamp verification."""
    state_obj = {
        "target_song": {
            "artist": artist,
            "title": title,
            "list_year": target_year,
            "known_wikidata_bandcamp_subdomains": wikidata_subdomains,
            "review_excerpt": abbreviate_review_text(review_text, max_chars=1800),
        },
        "bandcamp_candidates": [
            {
                "id": f"cand_{idx}",
                "url": c.url,
                "url_kind": c.url_kind,
                "subdomain": c.subdomain,
                "matches_wikidata_subdomain": c.is_wikidata_match,
                "parsed_artist": c.artist_name,
                "parsed_title": c.title,
                "parsed_album": c.album_name,
                "release_year": c.release_year,
                "search_title": c.search_title,
                "search_snippet": c.search_snippet,
            }
            for idx, c in enumerate(candidates, start=1)
        ],
    }

    criteria: dict[str, str] = {
        f"cand_{idx}": (
            f"[{c.url_kind.upper()}] {c.url} — {c.artist_name} — {c.title} "
            f"(wikidata_match={c.is_wikidata_match}, title_tag={c.search_title!r})"
        )
        for idx, c in enumerate(candidates, start=1)
    }
    criteria["none"] = (
        "None of the candidates is an official Bandcamp track or single page for target_song "
        "(e.g., third-party DJ remix/flip/refix/edit/mashup/stems, karaoke/tribute cover, "
        "different song, or multi-track parent LP page rather than the song itself)"
    )

    return {
        "model": model,
        "state": json.dumps(state_obj, ensure_ascii=False, separators=(",", ":")),
        "questions": {
            "best_candidate": {
                "type": "choice",
                "instructions": (
                    f"Select the official Bandcamp candidate in bandcamp_candidates for target_song "
                    f"(from a {target_year} Best Songs critic list), or 'none' if target_song is not "
                    "genuinely available among them. Official releases may appear on the artist's own "
                    "Bandcamp subdomain or their record label's Bandcamp subdomain. Always prefer "
                    "'/track/' URLs over '/album/' URLs when both represent target_song; accept an "
                    "'/album/' URL ONLY if it is a single or Track-1 release titled after target_song "
                    "(reject parent full-length albums with a different album title or where Track 1 is "
                    "a different song). Strictly reject unofficial DJ flips, refixes, bootlegs, mashups, "
                    "edits, stems, karaoke, and unrequested remixes."
                ),
                "criteria": criteria,
            },
            "is_same_song": {
                "type": "noul",
                "instructions": (
                    "Is the selected Bandcamp candidate an authentic release of target_song by the "
                    "target artist (on the artist's or their official label's Bandcamp—not a different "
                    "song, parent album page for a different title, fan bootleg, stems pack, or cover)?"
                ),
            },
            "is_exact_version": {
                "type": "noul",
                "instructions": (
                    "Is the selected Bandcamp candidate a direct playable page for the exact original "
                    "version of target_song (with no unrequested Remix, Edit, Flip, Refix, Live, Demo, "
                    "Instrumental, or multi-track LP mismatch)?"
                ),
            },
        },
    }


def hydrate_bandcamp_for_songs(
    songs: list[dict[str, Any]],
    *,
    search_client: BandcampSearchClient | None,
    wikidata_cache: JsonDiskCache,
    search_cache: JsonDiskCache,
    jev_client: SystemOneClient | None,
    stats: Counter[str],
    target_year: int = 2026,
    max_search_workers: int = 6,
    max_jev_workers: int = 10,
    offline_only: bool = False,
) -> dict[str, BandcampResolution]:
    """Hydrate missing Bandcamp URLs via Wikidata `P1902 -> P3283` + cached web search + two-tier RapidFuzz/Jev."""
    verifier = RapidFuzzMatchVerifier(accept_threshold=0.96, review_threshold=0.50)
    resolutions: dict[str, BandcampResolution] = {}

    # Identify songs needing automated Bandcamp discovery (no override and no critic-scraped Bandcamp URL)
    eligible_songs: list[dict[str, Any]] = []
    for s in songs:
        cid = str(s["canonical_id"])
        ov_bc = _clean_str_val(s.get("override_bandcamp_url"))
        sc_bcs = list(s.get("scraped_bandcamp_urls") or [])
        if ov_bc:
            if ov_bc.casefold() == "none":
                stats["bandcamp_override_none"] += 1
                resolutions[cid] = BandcampResolution(
                    canonical_id=cid,
                    status="override",
                    bandcamp_url=None,
                    bandcamp_check="override_none",
                    notes="override_none",
                )
            else:
                stats["bandcamp_override_url"] += 1
                resolutions[cid] = BandcampResolution(
                    canonical_id=cid,
                    status="override",
                    bandcamp_url=str(ov_bc),
                    bandcamp_check="override_url",
                    heuristic_score=1.0,
                    notes="override_url",
                )
            continue

        if sc_bcs:
            stats["bandcamp_scraped_kept"] += 1
            track_urls = [u for u in sc_bcs if "/track/" in u]
            chosen_sc = track_urls[0] if track_urls else sc_bcs[0]
            resolutions[cid] = BandcampResolution(
                canonical_id=cid,
                status="scraped",
                bandcamp_url=chosen_sc,
                bandcamp_check=None,  # Caller preserves existing slug check
                heuristic_score=1.0,
                notes="scraped_bandcamp_url",
            )
            continue

        eligible_songs.append(s)

    if not eligible_songs:
        return resolutions

    # Step 1: Bulk Wikidata SPARQL (`P1902 -> P3283`) for all unique Spotify `artist0` IDs
    artist_ids = [
        aid
        for s in eligible_songs
        if (aid := _clean_str_val(s.get("spotify_artist0_id")))
    ]
    wikidata_map = fetch_wikidata_bandcamp_ids_batch(
        artist_ids,
        wikidata_cache,
        stats,
        offline_only=offline_only,
    )

    # Step 2: Cached Web Search (`Serper` / `Brave`) across eligible songs
    provider = search_client.provider_name if search_client is not None else "serper"
    queries_by_cid: dict[str, str] = {}
    missing_queries: list[tuple[str, str]] = []
    search_payloads: dict[str, dict[str, Any]] = {}

    for s in eligible_songs:
        cid = str(s["canonical_id"])
        q = build_bandcamp_search_query(
            str(s["canonical_artist"]),
            str(s["canonical_title"]),
            primary_artist=s.get("spotify_artist0_name"),
        )
        queries_by_cid[cid] = q
        ck = f"{provider}:{q}"
        if search_cache.has(ck):
            stats["bandcamp_search_cache_hits"] += 1
            search_payloads[cid] = dict(search_cache.get(ck) or {})
        else:
            missing_queries.append((cid, q))

    if missing_queries:
        if offline_only or search_client is None:
            stats["bandcamp_search_offline_misses"] += len(missing_queries)
            for cid, _ in missing_queries:
                search_payloads[cid] = {}
        else:
            def _fetch_one(item: tuple[str, str]) -> tuple[str, str, dict[str, Any]]:
                c_id, q_str = item
                res_json = search_client.search(q_str)
                return c_id, q_str, res_json

            try:
                with ThreadPoolExecutor(max_workers=max_search_workers) as pool:
                    futures = [pool.submit(_fetch_one, mq) for mq in missing_queries]
                    for fut in as_completed(futures):
                        c_id, q_str, res_json = fut.result()
                        stats["bandcamp_search_api_calls"] += 1
                        search_cache.put(f"{provider}:{q_str}", res_json)
                        search_payloads[c_id] = res_json
            finally:
                search_cache.save()

    # Extract & pre-filter candidates per song; skip Jev when every candidate is a clear bootleg/mismatch (< 0.50)
    candidates_by_cid: dict[str, list[BandcampCandidate]] = {}
    scored_by_cid: dict[str, list[tuple[float, int, BandcampCandidate, str, tuple[str, ...]]]] = {}

    for s in eligible_songs:
        cid = str(s["canonical_id"])
        aid = _clean_str_val(s.get("spotify_artist0_id"))
        wd_subs = set(wikidata_map.get(aid, [])) if aid else set()
        raw_resp = search_payloads.get(cid) or {}

        cands = extract_bandcamp_candidates_from_search(
            raw_resp,
            target_title=str(s["canonical_title"]),
            wikidata_subdomains=wd_subs,
            max_candidates=5,
        )
        if not cands:
            candidates_by_cid[cid] = []
            continue

        m_query = MatchQuery(
            artist=str(s["canonical_artist"]),
            title=str(s["canonical_title"]),
            target_year=target_year,
        )
        scored_list: list[tuple[float, int, BandcampCandidate, str, tuple[str, ...]]] = []
        viable_cands: list[BandcampCandidate] = []
        for idx, cand in enumerate(cands, start=1):
            h_score, h_reason, h_warns = score_bandcamp_candidate(m_query, cand, verifier)
            if h_score >= 0.50:
                viable_cands.append(cand)
            scored_list.append((h_score, idx, cand, h_reason, h_warns))

        # Re-index viable candidates so Jev only evaluates non-bootleg, non-wrong-album candidates
        if viable_cands:
            candidates_by_cid[cid] = viable_cands
            viable_scored: list[tuple[float, int, BandcampCandidate, str, tuple[str, ...]]] = []
            for v_idx, v_cand in enumerate(viable_cands, start=1):
                h_score, h_reason, h_warns = score_bandcamp_candidate(m_query, v_cand, verifier)
                viable_scored.append((h_score, v_idx, v_cand, h_reason, h_warns))
            viable_scored.sort(key=lambda t: (t[0], 1 if t[2].url_kind == "track" else 0), reverse=True)
            scored_by_cid[cid] = viable_scored
        else:
            candidates_by_cid[cid] = []
            stats["bandcamp_rejected_pre_jev"] += 1

    # Step 3: Run TypeSafe Jev verification over viable candidates
    jev_responses: dict[str, dict[str, Any]] = {}
    if jev_client is not None:
        jev_tasks: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
        for s in eligible_songs:
            cid = str(s["canonical_id"])
            cands = candidates_by_cid.get(cid) or []
            if not cands:
                continue
            aid = _clean_str_val(s.get("spotify_artist0_id"))
            wd_list = wikidata_map.get(aid, []) if aid else []
            payload = build_bandcamp_systemone_payload(
                artist=str(s["canonical_artist"]),
                title=str(s["canonical_title"]),
                wikidata_subdomains=wd_list,
                review_text=_clean_str_val(s.get("review_text")) or None,
                candidates=cands,
                target_year=target_year,
                model=jev_client.model,
            )
            meta = {
                "service": "bandcamp",
                "canonical_id": cid,
                "artist": str(s["canonical_artist"]),
                "title": str(s["canonical_title"]),
                "candidate_count": len(cands),
            }
            jev_tasks.append((cid, payload, meta))

        if jev_tasks:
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
                        try:
                            resp_json, from_cache = fut.result()
                            jev_responses[cid] = resp_json
                            if from_cache:
                                stats["bandcamp_jev_cache_hits"] += 1
                            else:
                                stats["bandcamp_jev_api_calls"] += 1
                        except RuntimeError:
                            if offline_only:
                                stats["bandcamp_jev_offline_misses"] += 1
                            else:
                                raise
            finally:
                jev_client.cache.save()

    # Step 4: Two-Tier Resolution (Tier 1 Wikidata subdomain vs. Tier 2 label / general web)
    for s in eligible_songs:
        cid = str(s["canonical_id"])
        cands = candidates_by_cid.get(cid) or []
        if not cands:
            stats["bandcamp_missing"] += 1
            resolutions[cid] = BandcampResolution(
                canonical_id=cid,
                status="missing",
                bandcamp_url=None,
                bandcamp_check=None,
                notes="no_viable_bandcamp_candidates",
            )
            continue

        scored = scored_by_cid[cid]
        best_h_score, _, best_h_cand, best_h_reason, best_h_warns = scored[0]
        score_by_url = {c.url: (sc, rsn, wrn) for sc, _, c, rsn, wrn in scored}

        jev_resp = jev_responses.get(cid)
        jev_choice_key = "none"
        jev_same: float | None = None
        jev_exact: float | None = None
        jev_cand: BandcampCandidate | None = None

        if jev_resp is not None:
            ans = jev_resp.get("answers") or {}
            best_ans = ans.get("best_candidate") or {}
            jev_choice_key = str(best_ans.get("choice") or "none")
            jev_same = round(float((ans.get("is_same_song") or {}).get("noul", 0.0) or 0.0), 4)
            jev_exact = round(float((ans.get("is_exact_version") or {}).get("noul", 0.0) or 0.0), 4)
            cand_lookup = {f"cand_{i}": c for i, c in enumerate(cands, start=1)}
            jev_cand = cand_lookup.get(jev_choice_key)

        # If Jev chose an `/album/` URL when an equally high-scoring `/track/` URL on the SAME subdomain exists, prefer `/track/`
        if jev_cand is not None and jev_cand.url_kind == "album":
            for sc, _, c_alt, _, wrn_alt in scored:
                if (
                    c_alt.url_kind == "track"
                    and c_alt.subdomain == jev_cand.subdomain
                    and sc >= 0.94
                    and not any(w.startswith("modifier_mismatch:") for w in wrn_alt)
                ):
                    jev_cand = c_alt
                    break

        eval_cand = jev_cand if jev_cand is not None else best_h_cand
        eval_h_score, eval_h_reason, eval_h_warns = score_by_url.get(
            eval_cand.url,
            (best_h_score, best_h_reason, best_h_warns),
        )
        has_mod_mismatch = any(w.startswith("modifier_mismatch:") for w in eval_h_warns)
        tier: Literal["tier1_wikidata", "tier2_web"] = (
            "tier1_wikidata" if eval_cand.is_wikidata_match else "tier2_web"
        )

        status: BandcampStatus = "missing"
        note = ""

        if jev_resp is not None and jev_same is not None and jev_exact is not None:
            if jev_cand is not None and not has_mod_mismatch:
                if eval_cand.is_wikidata_match:
                    # Tier 1: Artist subdomain proven via Wikidata P1902 -> P3283
                    is_t1_accept = (
                        (
                            eval_cand.url_kind == "track"
                            and (
                                (jev_same >= 0.52 and jev_exact >= 0.20 and eval_h_score >= 0.85)
                                or (jev_same >= 0.80 and jev_exact >= 0.70 and eval_h_score >= 0.75)
                            )
                        )
                        or (
                            eval_cand.url_kind == "album"
                            and jev_same >= 0.64
                            and jev_exact >= 0.45
                            and eval_h_score >= 0.96
                        )
                    )
                    if is_t1_accept:
                        status = "accepted"
                        note = (
                            f"tier1_wikidata_accepted(h={eval_h_score:.2f},"
                            f"same={jev_same:.2f},exact={jev_exact:.2f})"
                        )
                    elif jev_same >= 0.50 and eval_h_score >= 0.75:
                        status = "review"
                        note = (
                            f"tier1_wikidata_borderline(h={eval_h_score:.2f},"
                            f"same={jev_same:.2f},exact={jev_exact:.2f})"
                        )
                    else:
                        status = "missing"
                        note = f"tier1_rejected(h={eval_h_score:.2f},same={jev_same:.2f})"
                else:
                    # Tier 2: Non-Wikidata artist or record-label subdomain (stricter thresholds)
                    prim_compact = re.sub(
                        r"[^a-z0-9]",
                        "",
                        _fold_text(str(s["canonical_artist"]).split(",")[0].split("&")[0]),
                    )
                    sub_matches_compact = bool(
                        prim_compact
                        and len(prim_compact) >= 4
                        and prim_compact == eval_cand.subdomain.replace("-", "")
                    )
                    is_t2_accept = (
                        (
                            eval_cand.url_kind == "track"
                            and (
                                (jev_same >= 0.62 and jev_exact >= 0.50 and eval_h_score >= 0.96)
                                or (
                                    sub_matches_compact
                                    and jev_same >= 0.80
                                    and jev_exact >= 0.75
                                    and eval_h_score >= 0.88
                                )
                            )
                        )
                        or (
                            eval_cand.url_kind == "album"
                            and jev_same >= 0.80
                            and jev_exact >= 0.65
                            and eval_h_score >= 0.96
                        )
                    )
                    if is_t2_accept:
                        status = "accepted"
                        note = (
                            f"tier2_verified_accepted(h={eval_h_score:.2f},"
                            f"same={jev_same:.2f},exact={jev_exact:.2f})"
                        )
                    elif jev_same >= 0.75 and jev_exact >= 0.60 and eval_h_score >= 0.84:
                        status = "review"
                        note = (
                            f"tier2_borderline(h={eval_h_score:.2f},"
                            f"same={jev_same:.2f},exact={jev_exact:.2f})"
                        )
                    else:
                        status = "missing"
                        note = f"tier2_rejected(h={eval_h_score:.2f},same={jev_same:.2f})"
            elif jev_cand is not None and has_mod_mismatch:
                if eval_cand.is_wikidata_match and jev_same >= 0.75:
                    status = "review"
                    note = f"tier1_modifier_mismatch({','.join(eval_h_warns)};same={jev_same:.2f})"
                else:
                    status = "missing"
                    note = f"rejected_modifier_mismatch({','.join(eval_h_warns)})"
            else:
                # Jev selected `none`: only route to review if Tier 1 Wikidata heuristic match is very strong
                if best_h_cand.is_wikidata_match and best_h_score >= 0.93 and not any(
                    w.startswith("modifier_mismatch:") for w in best_h_warns
                ):
                    eval_cand = best_h_cand
                    eval_h_score = best_h_score
                    tier = "tier1_wikidata"
                    status = "review"
                    note = f"tier1_jev_disagreement(h={best_h_score:.2f},same={jev_same:.2f})"
                else:
                    status = "missing"
                    note = f"jev_none(h={best_h_score:.2f},same={jev_same:.2f})"
        else:
            # Heuristic-only mode (`enable_jev=False` or offline Jev cache miss)
            if not has_mod_mismatch:
                if eval_cand.is_wikidata_match and eval_h_score >= 0.92:
                    status = "accepted"
                    note = f"tier1_heuristic_accepted(h={eval_h_score:.2f};{eval_h_reason})"
                elif (not eval_cand.is_wikidata_match) and eval_h_score >= 0.98:
                    status = "accepted"
                    note = f"tier2_heuristic_accepted(h={eval_h_score:.2f};{eval_h_reason})"
                elif eval_h_score >= 0.88:
                    status = "review"
                    note = f"heuristic_borderline(h={eval_h_score:.2f};{eval_h_reason})"
                else:
                    status = "missing"
                    note = f"heuristic_rejected(h={eval_h_score:.2f})"
            else:
                status = "missing"
                note = f"heuristic_modifier_rejected({','.join(eval_h_warns)})"

        if status == "accepted":
            bc_check = "search_tier1_wikidata" if tier == "tier1_wikidata" else "search_tier2_verified"
            stats[f"bandcamp_{bc_check}"] += 1
            resolutions[cid] = BandcampResolution(
                canonical_id=cid,
                status="accepted",
                bandcamp_url=eval_cand.url,
                bandcamp_check=bc_check,
                candidate_url=eval_cand.url,
                candidate_artist=eval_cand.artist_name,
                candidate_title=eval_cand.title,
                subdomain=eval_cand.subdomain,
                url_kind=eval_cand.url_kind,
                tier=tier,
                heuristic_score=eval_h_score,
                jev_same_prob=jev_same,
                jev_exact_prob=jev_exact,
                notes=note,
            )
        elif status == "review":
            stats["bandcamp_review"] += 1
            resolutions[cid] = BandcampResolution(
                canonical_id=cid,
                status="review",
                bandcamp_url=None,
                bandcamp_check="search_review",
                candidate_url=eval_cand.url,
                candidate_artist=eval_cand.artist_name,
                candidate_title=eval_cand.title,
                subdomain=eval_cand.subdomain,
                url_kind=eval_cand.url_kind,
                tier=tier,
                heuristic_score=eval_h_score,
                jev_same_prob=jev_same,
                jev_exact_prob=jev_exact,
                notes=note,
            )
        else:
            stats["bandcamp_missing"] += 1
            resolutions[cid] = BandcampResolution(
                canonical_id=cid,
                status="missing",
                bandcamp_url=None,
                bandcamp_check=None,
                candidate_url=eval_cand.url,
                candidate_artist=eval_cand.artist_name,
                candidate_title=eval_cand.title,
                subdomain=eval_cand.subdomain,
                url_kind=eval_cand.url_kind,
                tier=tier,
                heuristic_score=eval_h_score,
                jev_same_prob=jev_same,
                jev_exact_prob=jev_exact,
                notes=note,
            )

    return resolutions
