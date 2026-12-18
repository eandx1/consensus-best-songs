"""BeautifulSoup parser for Buzzfeed — Favorite Songs of 2025 (ranked)."""

from __future__ import annotations

import re

from bs4 import BeautifulSoup

from consensus_songs.html_utils import (
    build_review_url,
    clean_artist_and_title,
    extract_media_from_nodes,
    normalize_whitespace,
)
from consensus_songs.schema import ParsedEntry

SOURCE = "Buzzfeed"

# Buzzfeed 2025 title text format: Zara Larsson, "Midnight Sun"
_BUZZFEED_ARTIST_TITLE_RE = re.compile(r"^(.+),\s*[“\"‘'](.+?)[”\"’']$")
# Fallback for `"Title" by Artist`
_BUZZFEED_TITLE_BY_RE = re.compile(r"^[“\"‘'](.+?)[”\"’']\s+by\s+(.+)$", re.IGNORECASE)
_RANK_RE = re.compile(r"^(\d+)\.?$")


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    """Parse Buzzfeed's ranked Best Songs of 2025 list."""
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        for subbuzz in soup.select("div.subbuzz"):
            num_el = subbuzz.select_one("span.subbuzz__number")
            title_el = subbuzz.select_one("span.js-subbuzz__title-text")
            if num_el is None or title_el is None:
                continue
            m_rank = _RANK_RE.match(normalize_whitespace(num_el.get_text()))
            if not m_rank:
                continue
            rank = int(m_rank.group(1))

            heading = normalize_whitespace(title_el.get_text(" ", strip=True))
            m_at = _BUZZFEED_ARTIST_TITLE_RE.match(heading)
            if m_at:
                raw_artist, raw_title = m_at.group(1), m_at.group(2)
            else:
                m_tb = _BUZZFEED_TITLE_BY_RE.match(heading)
                if not m_tb:
                    raise ValueError(f"Cannot parse Buzzfeed heading: {heading!r}")
                raw_title, raw_artist = m_tb.group(1), m_tb.group(2)
            artist, title, featuring = clean_artist_and_title(raw_artist, raw_title)

            paragraphs: list[str] = []
            for desc in subbuzz.select("div.subbuzz__description p"):
                txt = normalize_whitespace(desc.get_text(" ", strip=True))
                if txt:
                    paragraphs.append(txt)

            anchor_el = subbuzz.select_one("div.subbuzz-anchor[id]")
            anchor_id = (
                anchor_el.get("id")
                if anchor_el is not None
                else subbuzz.get("id")
            )
            entries.append(
                ParsedEntry(
                    source=SOURCE,
                    rank=rank,
                    artist=artist,
                    title=title,
                    featuring=featuring,
                    review_text=" ".join(paragraphs) or None,
                    review_url=build_review_url(
                        page_url, anchor_id if isinstance(anchor_id, str) else None
                    ),
                    scraped_media=extract_media_from_nodes([subbuzz]),
                )
            )
    entries.sort(key=lambda e: e.rank or 0)
    return entries
