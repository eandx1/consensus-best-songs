"""BeautifulSoup parser for Treble — The 100 Best Songs of 2026 (ranked)."""

from __future__ import annotations

import re

from bs4 import BeautifulSoup, Tag

from consensus_songs.html_utils import (
    build_review_url,
    clean_artist_and_title,
    extract_media_from_nodes,
    normalize_whitespace,
)
from consensus_songs.schema import ParsedEntry

SOURCE = "Treble"

# Treble heading format: 100. Bruiser Wolf – “Barbiturates” (ft. Twista and Raphy)
_TREBLE_HEADING_RE = re.compile(r"^(\d+)\.\s+(.+?)\s+[–—-]\s+(.+)$")


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        body = soup.select_one("div.entry-content") or soup
        for h2 in body.find_all("h2"):
            heading = normalize_whitespace(h2.get_text(" ", strip=True))
            m = _TREBLE_HEADING_RE.match(heading)
            if not m:
                continue
            rank = int(m.group(1))
            artist, title, featuring = clean_artist_and_title(m.group(2), m.group(3))

            block_nodes: list[Tag] = []
            paragraphs: list[str] = []
            for sib in h2.next_siblings:
                if not isinstance(sib, Tag):
                    continue
                if sib.name == "h2":
                    break
                block_nodes.append(sib)
                if sib.name == "p":
                    txt = normalize_whitespace(sib.get_text(" ", strip=True))
                    if txt:
                        paragraphs.append(txt)

            anchor_id = h2.get("id")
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
                    scraped_media=extract_media_from_nodes(block_nodes),
                )
            )
    entries.sort(key=lambda e: e.rank or 0)
    return entries
