"""BeautifulSoup parser for Stereogum — The 50 Best Songs Of 2025 (ranked)."""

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

SOURCE = "Stereogum"

# Stereogum heading format:
#   Lorde - "Man Of The Year" (Universal)
#   billy woods - "BLK XMAS" (Feat. Bruiser Wolf) (Backwoodz Studioz)
# Strip the trailing `(Label)` parenthetical at the end while keeping any `(Feat. ...)` credit.
_STEREOGUM_QUOTED_RE = re.compile(
    r"^(.+?)\s+[–—-]\s+[“\"](.+?)[”\"](.*?)(?:\s*\((?!\s*(?:feat\.?|ft\.?|featuring)\b)[^)]*\))?\s*$",
    re.IGNORECASE,
)
_STEREOGUM_FALLBACK_RE = re.compile(r"^(.+?)\s+[–—-]\s+(.+)$")


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        for section in soup.select('section[class*="FlexListItem_wrapper"]'):
            rank_el = section.select_one('[class*="FlexListItem_marker"]') or section.select_one(
                '[class*="FlexListItem_inner"]'
            )
            content_el = section.select_one('[class*="FlexListItem_content"]')
            if rank_el is None or content_el is None:
                continue
            rank_txt = normalize_whitespace(rank_el.get_text())
            if not rank_txt.isdigit():
                continue
            rank = int(rank_txt)

            h2 = content_el.find("h2")
            if h2 is None:
                continue
            heading = normalize_whitespace(h2.get_text(" ", strip=True))
            m = _STEREOGUM_QUOTED_RE.match(heading)
            if m:
                raw_artist = m.group(1)
                trailing = m.group(3).strip()
                raw_title = f"{m.group(2)} {trailing}".strip() if trailing else m.group(2)
            else:
                m2 = _STEREOGUM_FALLBACK_RE.match(heading)
                if not m2:
                    raise ValueError(f"Cannot parse Stereogum heading: {heading!r}")
                raw_artist, raw_title = m2.group(1), m2.group(2)

            artist, title, featuring = clean_artist_and_title(raw_artist, raw_title)

            paragraphs: list[str] = []
            for p in content_el.find_all("p", recursive=False):
                txt = normalize_whitespace(p.get_text(" ", strip=True))
                if txt:
                    paragraphs.append(txt)

            anchor_id = section.get("id") or h2.get("id")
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
                    scraped_media=extract_media_from_nodes([content_el]),
                )
            )
    entries.sort(key=lambda e: e.rank or 0)
    return entries
