"""BeautifulSoup parser for LA Times — The 20 Best Songs of 2026 (ranked)."""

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

SOURCE = "LA Times"

# LA Times heading format: 1. Adéla, ‘Nicole Kidman’
_LATIMES_HEADING_RE = re.compile(r"^(\d+)\.\s+(.+?),\s+([“\"‘'].+)$")


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        for card in soup.select('[data-element="poi-module-card"]'):
            h2 = card.find("h2")
            if h2 is None:
                continue
            heading = normalize_whitespace(h2.get_text(" ", strip=True))
            m = _LATIMES_HEADING_RE.match(heading)
            if not m:
                raise ValueError(f"Cannot parse LA Times heading: {heading!r}")
            rank = int(m.group(1))
            artist, title, featuring = clean_artist_and_title(m.group(2), m.group(3))

            desc_el = card.select_one('[data-element="description"]')
            review_text: str | None = None
            if desc_el is not None:
                p_tags = desc_el.find_all("p")
                if p_tags:
                    parts = [
                        normalize_whitespace(p.get_text(" ", strip=True))
                        for p in p_tags
                    ]
                    review_text = " ".join(p for p in parts if p) or None
                else:
                    review_text = normalize_whitespace(desc_el.get_text(" ", strip=True)) or None

            media_el = card.select_one('[data-element="poi-module-media"]')
            media_nodes = [media_el] if media_el is not None else []
            if desc_el is not None:
                media_nodes.append(desc_el)

            anchor_id = card.get("id")
            entries.append(
                ParsedEntry(
                    source=SOURCE,
                    rank=rank,
                    artist=artist,
                    title=title,
                    featuring=featuring,
                    review_text=review_text,
                    review_url=build_review_url(
                        page_url, anchor_id if isinstance(anchor_id, str) else None
                    ),
                    scraped_media=extract_media_from_nodes(media_nodes),
                )
            )
    entries.sort(key=lambda e: e.rank or 0)
    return entries
