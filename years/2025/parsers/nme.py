"""BeautifulSoup parser for NME — The 50 Best Songs of 2025 (ranked)."""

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

SOURCE = "NME"

# NME heading format: 50. Audrey Hobert – ‘Sex and the City’ or 40. Kwn – ‘Talk You Through It’ (feat. FLO)
_NME_HEADING_RE = re.compile(
    r"^(\d+)\.\s+(.+?)(?:\s+[-\u2013\u2014]\s+|,\s+)(?=[‘'“\"])([‘'“\"].+)$"
)


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        for article in soup.find_all("article"):
            if article.find("article") is not None:
                continue
            h3 = article.find("h3")
            if h3 is None:
                continue
            heading = normalize_whitespace(h3.get_text(" ", strip=True))
            m = _NME_HEADING_RE.match(heading)
            if not m:
                continue

            rank = int(m.group(1))
            artist, title, featuring = clean_artist_and_title(m.group(2), m.group(3))

            # Review paragraphs live inside the sibling `<div>` immediately following `<h3>`,
            # keeping photo credit `<p>` tags (`Credit: ...`) excluded while capturing multi-paragraph reviews.
            paragraphs: list[str] = []
            review_container = h3.find_next_sibling("div")
            p_nodes = (
                review_container.find_all("p")
                if review_container is not None
                else [
                    p
                    for p in article.find_all("p")
                    if not normalize_whitespace(p.get_text()).lower().startswith("credit:")
                ]
            )
            for p in p_nodes:
                txt = normalize_whitespace(p.get_text(" ", strip=True))
                if txt:
                    paragraphs.append(txt)

            media_nodes = [
                a
                for a in article.find_all("a", href=True)
                if review_container is None or review_container not in a.parents
            ]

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
                    scraped_media=extract_media_from_nodes(media_nodes),
                )
            )

    entries.sort(key=lambda e: e.rank or 0)
    return entries
