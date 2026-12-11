"""BeautifulSoup parser for Time Out — The Best Songs of 2026 (21 ranked)."""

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

SOURCE = "Time Out"

# Time Out heading format: 1. Slayyyter – ‘Brand New Chanel$’ (note #17 omits space before en-dash)
_TIMEOUT_HEADING_RE = re.compile(r"^(\d+)\.\s+(.+?)\s*(?:[–—]|\s-)\s+(.+)$")


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        for article in soup.select('article[data-testid="tile-zone-large-list_testID"]'):
            h3 = article.select_one('h3[data-testid="tile-title_testID"]') or article.find("h3")
            if h3 is None:
                continue
            heading = normalize_whitespace(h3.get_text(" ", strip=True))
            m = _TIMEOUT_HEADING_RE.match(heading)
            if not m:
                continue
            rank = int(m.group(1))
            artist, title, featuring = clean_artist_and_title(m.group(2), m.group(3))

            summary_el = article.select_one('[data-testid="summary_testID"]')
            paragraphs: list[str] = []
            if summary_el is not None:
                for p in summary_el.find_all("p"):
                    txt = normalize_whitespace(p.get_text(" ", strip=True))
                    if txt:
                        paragraphs.append(txt)

            content_el = article.select_one("div.articleContent") or article
            anchor_id = article.get("id") or h3.get("id")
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
