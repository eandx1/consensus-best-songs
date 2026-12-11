"""BeautifulSoup parser for ELLE — The 50 Best Songs of 2026 (50 unranked)."""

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

SOURCE = "ELLE"

# ELLE heading format: “Brand New Chanel$” by Slayyyter
_ELLE_HEADING_RE = re.compile(r"^[“\"‘'](.+?)[”\"’']\s+by\s+(.+)$", re.IGNORECASE)


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        for slide in soup.select('section[data-journey-listicle-slide="true"]'):
            title_el = slide.select_one('h2[data-theme-key="listicle-slide-item-title"]')
            if title_el is None:
                continue
            heading = normalize_whitespace(title_el.get_text(" ", strip=True))
            m = _ELLE_HEADING_RE.match(heading)
            if not m:
                raise ValueError(f"Cannot parse ELLE heading: {heading!r}")
            raw_title, raw_artist = m.group(1), m.group(2)
            artist, title, featuring = clean_artist_and_title(raw_artist, raw_title)

            meta_el = slide.select_one('[data-theme-key="listicle-slide-item-meta"]')
            paragraphs: list[str] = []
            if meta_el is not None:
                for p in meta_el.find_all("p"):
                    txt = normalize_whitespace(p.get_text(" ", strip=True))
                    if txt and not txt.lower().startswith("view full post on "):
                        paragraphs.append(txt)

            anchor_id = slide.get("id") or slide.get("data-anchor-id")
            entries.append(
                ParsedEntry(
                    source=SOURCE,
                    rank=None,
                    artist=artist,
                    title=title,
                    featuring=featuring,
                    review_text=" ".join(paragraphs) or None,
                    review_url=build_review_url(
                        page_url, anchor_id if isinstance(anchor_id, str) else None
                    ),
                    scraped_media=extract_media_from_nodes([slide]),
                )
            )
    return entries
