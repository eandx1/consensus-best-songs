"""BeautifulSoup parser for Buzzfeed — The 50 Best Songs of 2026 (ranked)."""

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

# Buzzfeed title text format: "Different Religion" by Miley Cyrus feat. Model/Actriz
_BUZZFEED_TITLE_RE = re.compile(r"^[“\"‘'](.+?)[”\"’']\s+by\s+(.+)$", re.IGNORECASE)
_RANK_RE = re.compile(r"^(\d+)\.?$")


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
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
            m = _BUZZFEED_TITLE_RE.match(heading)
            if not m:
                raise ValueError(f"Cannot parse Buzzfeed heading: {heading!r}")
            raw_title, raw_artist = m.group(1), m.group(2)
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
