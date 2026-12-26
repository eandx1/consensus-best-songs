"""Markup-agnostic text normalizers, anchor builders, and media URL/ID extractors."""

from __future__ import annotations

import json
import re
from urllib.parse import parse_qs, unquote, urlparse

from bs4 import Tag

_WHITESPACE_RE = re.compile(r"[\s\u00a0\u200b\u200c\u200d\ufeff]+")

_QUOTE_PAIRS: tuple[tuple[str, str], ...] = (
    ("“", "”"),
    ('"', '"'),
    ("‘", "’"),
    ("'", "'"),
    ("«", "»"),
)

# Matches Spotify track URLs or URIs (22-char base62 track ID), excluding playlists/albums/episodes.
_SPOTIFY_TRACK_RE = re.compile(
    r"(?:open\.spotify\.com/(?:intl-[a-z-]+/)?(?:embed/)?track/|spotify:track:)([A-Za-z0-9]{22})(?![A-Za-z0-9])"
)

# Matches 11-char YouTube / YouTube Music video IDs across watch, youtu.be, embed, and shorts URLs.
_YOUTUBE_VIDEO_RE = re.compile(
    r"(?:(?:youtube(?:-nocookie)?\.com/(?:watch\?(?:[^#\s\"']*?&)?v=|embed/|shorts/|v/))"
    r"|(?:music\.youtube\.com/watch\?(?:[^#\s\"']*?&)?v=)"
    r"|(?:youtu\.be/))([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])"
)

# Matches Apple Music track URLs (either /song/... or /album/...?i=<trackId>).
_APPLE_MUSIC_HOST_RE = re.compile(r"^(?:(?:embed|geo)\.)?music\.apple\.com$", re.IGNORECASE)

# Matches Bandcamp track URLs (excluding bare artist subdomains or /album/ links).
_BANDCAMP_TRACK_RE = re.compile(
    r"^https?://([a-z0-9-]+)\.bandcamp\.com/track/([a-z0-9_-]+)/?$",
    re.IGNORECASE,
)

# Matches SoundCloud track URLs (excluding /discover, /search, /stream, /you, or single-segment profiles).
_SOUNDCLOUD_RESERVED_SEGMENTS = frozenset(
    {
        "discover",
        "search",
        "stream",
        "upload",
        "you",
        "pages",
        "terms-of-use",
        "imprint",
        "charts",
        "messages",
        "notifications",
        "settings",
        "people",
        "stations",
    }
)

_PAREN_FEAT_RE = re.compile(
    r"\s*(?:\(\s*(?:feat\.?|ft\.?|featuring)\s+([^)]+?)\s*\)"
    r"|\[\s*(?:feat\.?|ft\.?|featuring)\s+([^\]]+?)\s*\])\s*$",
    re.IGNORECASE,
)

_INLINE_FEAT_RE = re.compile(
    r"^(.+?)\s+(?:feat\.?|ft\.?|featuring)\s+(.+)$",
    re.IGNORECASE,
)


def normalize_whitespace(text: str) -> str:
    """Collapse all Unicode/ASCII whitespace (including NBSP and zero-width chars) to single spaces."""
    return _WHITESPACE_RE.sub(" ", text).strip()


def split_br_lines(tag: Tag) -> list[str]:
    """Split a BS4 `Tag`'s text strictly on `<br>` boundaries (preserving inline tags on the same line)."""
    parts: list[str] = []

    def _walk(node: Tag) -> None:
        for child in node.children:
            if isinstance(child, Tag):
                if child.name == "br":
                    parts.append("\n")
                else:
                    parts.append(" ")
                    _walk(child)
                    parts.append(" ")
            else:
                parts.append(str(child))

    _walk(tag)
    return [
        normalize_whitespace(line)
        for line in "".join(parts).split("\n")
        if normalize_whitespace(line)
    ]


_MID_SINGLE_QUOTE_CLOSE_RE = re.compile(r"\S['’](?:\s|[,;/|&+-])")
_MID_SINGLE_QUOTE_OPEN_RE = re.compile(r"(?:^|\s|[,;/|&+-])['‘]\S")


def _has_mid_single_quote_pair(inner: str) -> bool:
    """Return True if `inner` closes a single-quoted span and opens another mid-string."""
    if "‘" in inner:
        return True
    m_close = _MID_SINGLE_QUOTE_CLOSE_RE.search(inner)
    if m_close is None:
        return False
    return _MID_SINGLE_QUOTE_OPEN_RE.search(inner, m_close.end() - 1) is not None


def strip_outer_quotes(text: str) -> str:
    """Strip one layer of matching outer quotation marks if they wrap the entire string."""
    cleaned = text.strip()
    if len(cleaned) < 2:
        return cleaned
    for open_q, close_q in _QUOTE_PAIRS:
        if cleaned.startswith(open_q) and cleaned.endswith(close_q):
            inner = cleaned[len(open_q) : len(cleaned) - len(close_q)].strip()
            if not inner:
                return cleaned
            if open_q in ('"', "“") and close_q in ('"', "”"):
                if '"' in inner or "“" in inner or "”" in inner:
                    return cleaned
                return inner
            if open_q == "«" and close_q == "»":
                if "«" in inner or "»" in inner:
                    return cleaned
                return inner
            # Single quotes: avoid stripping `'Body' and 'E85'`, `‘Stick’ and ‘Stone’`,
            # or `'90s ... Rock'` false positives while allowing apostrophes (`‘Julia’s War’`, `‘’90s Kid’`).
            if open_q == close_q == "'":
                if "'" in inner:
                    return cleaned
                return inner
            if open_q == "‘" and close_q == "’":
                if _has_mid_single_quote_pair(inner):
                    return cleaned
                return inner
            return inner
    # Handle mixed curly/straight quotes occasionally produced by CMS editors (e.g. ‘Song' or “Song")
    if cleaned[0] in "“\"" and cleaned[-1] in "”\"":
        inner = cleaned[1:-1].strip()
        if inner and not ('"' in inner or "“" in inner or "”" in inner):
            return inner
    elif cleaned[0] in "‘'" and cleaned[-1] in "’'":
        inner = cleaned[1:-1].strip()
        if inner and not _has_mid_single_quote_pair(inner):
            return inner
    return cleaned


def split_featuring(text: str) -> tuple[str, str | None]:
    """Extract a trailing `(feat. X)` / `[ft. X]` or inline `feat. X` credit from an artist or title."""
    cleaned = normalize_whitespace(text)
    m_paren = _PAREN_FEAT_RE.search(cleaned)
    if m_paren:
        feat = normalize_whitespace(m_paren.group(1) or m_paren.group(2) or "")
        base = normalize_whitespace(cleaned[: m_paren.start()])
        if base and feat:
            return base, feat
    m_inline = _INLINE_FEAT_RE.match(cleaned)
    if m_inline:
        base = normalize_whitespace(m_inline.group(1))
        feat = normalize_whitespace(m_inline.group(2))
        if base and feat:
            return base, feat
    return cleaned, None


_QUOTED_WITH_SUFFIX_RE = re.compile(
    r"^[“\"‘'](.+?)[”\"’']\s*(\([^)]+\)|\[[^\]]+\])$"
)


def _split_paren_featuring(text: str) -> tuple[str, str | None]:
    """Peel only a trailing parenthesized/bracketed `(feat. X)` / `[ft. X]` suffix."""
    cleaned = normalize_whitespace(text)
    m_paren = _PAREN_FEAT_RE.search(cleaned)
    if m_paren:
        feat = normalize_whitespace(m_paren.group(1) or m_paren.group(2) or "")
        base = normalize_whitespace(cleaned[: m_paren.start()])
        if base and feat:
            return base, feat
    return cleaned, None


def clean_artist_and_title(raw_artist: str, raw_title: str) -> tuple[str, str, str | None]:
    """Normalize artist and title strings, strip outer quotes, and extract featured artist credits."""
    artist, artist_feat = split_featuring(normalize_whitespace(raw_artist))
    # 1. Peel any trailing `(feat. X)` / `[ft. X]` sitting outside quotes on raw_title.
    title_pre, title_outer_feat = _split_paren_featuring(normalize_whitespace(raw_title))
    # 2. Unwrap `"Title" (Remix / Version)` where quotes wrap the base title before a non-feat suffix.
    m_q_suffix = _QUOTED_WITH_SUFFIX_RE.match(title_pre)
    if m_q_suffix:
        title_unquoted = f"{m_q_suffix.group(1).strip()} {normalize_whitespace(m_q_suffix.group(2))}"
    else:
        title_unquoted = strip_outer_quotes(title_pre)
    # 3. Peel any `(feat. X)` or inline `feat. X` that was inside the quotes.
    title, title_inner_feat = split_featuring(title_unquoted)
    title = strip_outer_quotes(title)

    deduped_feats: list[str] = []
    seen_lower: set[str] = set()
    for feat in (artist_feat, title_outer_feat, title_inner_feat):
        if feat and feat.lower() not in seen_lower:
            seen_lower.add(feat.lower())
            deduped_feats.append(feat)
    featuring = ", ".join(deduped_feats) if deduped_feats else None
    return artist, title, featuring


def _unwrap_embedded_url(raw_url: str) -> str:
    """Unwrap CMS proxy embed URLs such as `/embed?url=https%3A%2F%2Fopen.spotify.com%2F...`."""
    url = raw_url.strip()
    if not url:
        return ""
    if url.startswith("//"):
        url = "https:" + url
    parsed = urlparse(url)
    if "url=" in parsed.query:
        qs = parse_qs(parsed.query)
        inner = qs.get("url", [None])[0]
        if inner:
            inner_stripped = inner.strip()
            if (
                "http://" in inner_stripped
                or "https://" in inner_stripped
                or inner_stripped.lower().startswith("spotify:")
            ):
                return inner_stripped
            if inner_stripped.lower().startswith(("http%3a", "https%3a", "spotify%3a")):
                decoded_inner = unquote(inner_stripped).strip()
                if (
                    "http://" in decoded_inner
                    or "https://" in decoded_inner
                    or decoded_inner.lower().startswith("spotify:")
                ):
                    return decoded_inner
    url_lower = url.lower()
    if "http%3a" in url_lower or "https%3a" in url_lower or (
        "://" not in url and ("%2f" in url_lower or "%3a" in url_lower)
    ):
        decoded = unquote(url)
        if "http://" in decoded or "https://" in decoded:
            return decoded
    return url


def extract_spotify_track_id(raw_url: str | None) -> str | None:
    """Extract a 22-character Spotify track ID from a track/embed URL or URI."""
    if not raw_url:
        return None
    for candidate in (raw_url, _unwrap_embedded_url(raw_url)):
        m = _SPOTIFY_TRACK_RE.search(candidate)
        if m:
            return m.group(1)
    return None


def extract_youtube_video_id(raw_url: str | None) -> str | None:
    """Extract an 11-character YouTube or YouTube Music video ID from a URL."""
    if not raw_url:
        return None
    for candidate in (raw_url, _unwrap_embedded_url(raw_url)):
        if candidate.startswith("//"):
            candidate = "https:" + candidate
        for m in _YOUTUBE_VIDEO_RE.finditer(candidate):
            vid = m.group(1)
            if vid.casefold() != "videoseries":
                return vid
    return None


def extract_apple_music_url(raw_url: str | None) -> str | None:
    """Extract and normalize an Apple Music song URL (ignoring album/playlist-only embeds)."""
    if not raw_url:
        return None
    url = _unwrap_embedded_url(raw_url)
    if url.startswith("//"):
        url = "https:" + url
    parsed = urlparse(url)
    if not parsed.hostname or not _APPLE_MUSIC_HOST_RE.match(parsed.hostname):
        return None
    qs = parse_qs(parsed.query)
    has_song_param = bool(qs.get("i"))
    is_song_path = "/song/" in parsed.path
    if not (has_song_param or is_song_path):
        return None
    normalized_host = "music.apple.com"
    query_str = f"?i={qs['i'][0]}" if has_song_param else ""
    return f"https://{normalized_host}{parsed.path}{query_str}"


def extract_bandcamp_url(raw_url: str | None) -> str | None:
    """Extract a clean Bandcamp `/track/` URL."""
    if not raw_url:
        return None
    url = _unwrap_embedded_url(raw_url)
    if url.startswith("//"):
        url = "https:" + url
    base_url = url.split("#", 1)[0].split("?", 1)[0].strip()
    m = _BANDCAMP_TRACK_RE.match(base_url)
    if m:
        sub, slug = m.group(1), m.group(2)
        return f"https://{sub.lower()}.bandcamp.com/track/{slug}"
    return None


def extract_soundcloud_url(raw_url: str | None) -> str | None:
    """Extract a clean SoundCloud track URL (including from `w.soundcloud.com/player/?url=...`)."""
    if not raw_url:
        return None
    url = _unwrap_embedded_url(raw_url)
    if url.startswith("//"):
        url = "https:" + url
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if not (host == "soundcloud.com" or host.endswith(".soundcloud.com")):
        return None
    # Skip API track endpoints (`api.soundcloud.com/tracks/12345`) that aren't public track URLs
    if host == "api.soundcloud.com":
        return None
    segments = [seg for seg in parsed.path.split("/") if seg]
    if len(segments) < 2:
        return None
    if segments[0].lower() in _SOUNDCLOUD_RESERVED_SEGMENTS or segments[1].lower() == "sets":
        return None
    return f"https://soundcloud.com/{segments[0]}/{segments[1]}"


def classify_media_url(raw_url: str | None) -> tuple[str, str] | None:
    """Classify a candidate URL into `(media_key, extracted_id_or_url)` or `None`."""
    if not raw_url:
        return None
    sp_id = extract_spotify_track_id(raw_url)
    if sp_id:
        return ("spotify", sp_id)
    yt_id = extract_youtube_video_id(raw_url)
    if yt_id:
        return ("youtube", yt_id)
    apple_url = extract_apple_music_url(raw_url)
    if apple_url:
        return ("apple_music", apple_url)
    bc_url = extract_bandcamp_url(raw_url)
    if bc_url:
        return ("bandcamp", bc_url)
    sc_url = extract_soundcloud_url(raw_url)
    if sc_url:
        return ("soundcloud", sc_url)
    return None


def extract_media_from_nodes(nodes: list[Tag]) -> dict[str, str]:
    """Scan a sequence of BeautifulSoup tags (and their descendants) for embedded media seeds."""
    media: dict[str, str] = {}
    url_attrs = (
        "href",
        "src",
        "data-src",
        "data-origsrc",
        "data-lazy-src",
        "data-embed-src",
        "data-url",
        "data-oembed-url",
        "data-fp-embed-social-link",
    )

    def _inspect_tag(el: Tag) -> None:
        if el.name == "lite-youtube":
            vid = (el.get("videoid") or "").strip()
            if len(vid) == 11 and vid.casefold() != "videoseries" and "youtube" not in media:
                media["youtube"] = str(vid)
        for attr in url_attrs:
            val = el.get(attr)
            if isinstance(val, str) and val:
                classified = classify_media_url(val)
                if classified and classified[0] not in media:
                    media[classified[0]] = classified[1]

    for root in nodes:
        if not isinstance(root, Tag):
            continue
        _inspect_tag(root)
        for child in root.find_all(True):
            _inspect_tag(child)
    return media


def build_review_url(base_url: str, anchor_id: str | None = None) -> str:
    """Combine an article/sub-page URL with an optional DOM `#id` fragment."""
    clean_base = base_url.split("#", 1)[0].strip()
    if anchor_id:
        clean_anchor = anchor_id.lstrip("#").strip()
        if clean_anchor:
            return f"{clean_base}#{clean_anchor}"
    return clean_base


def extract_pmc_gallery_urls(html: str, fallback_base_url: str = "") -> dict[int, str]:
    """Extract per-rank permalink URLs from PMC gallery JSON (`var pmcGalleryExports = {...}`)."""
    marker = "pmcGalleryExports"
    idx = html.find(marker)
    if idx == -1:
        return {}
    brace_idx = html.find("{", idx + len(marker))
    if brace_idx == -1:
        return {}
    try:
        payload, _ = json.JSONDecoder().raw_decode(html, brace_idx)
    except ValueError:
        return {}
    if not isinstance(payload, dict):
        return {}

    urls_by_rank: dict[int, str] = {}
    clean_fallback = fallback_base_url.split("#", 1)[0].strip().rstrip("/")
    for item in payload.get("gallery") or []:
        if not isinstance(item, dict):
            continue
        raw_rank = item.get("positionDisplay")
        slug = (item.get("slug") or "").strip().strip("/")
        item_base = (item.get("url") or "").strip().rstrip("/") or clean_fallback
        if isinstance(raw_rank, int) and slug and item_base:
            urls_by_rank[raw_rank] = f"{item_base}/{slug}/"
    return urls_by_rank
