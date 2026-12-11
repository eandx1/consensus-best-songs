"""BeautifulSoup parser for Consequence — 200 Best Songs of 2026 (ranked)."""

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

SOURCE = "Consequence"

# Consequence heading format: The Strokes — “Lonely in the Future”
_CONSEQUENCE_HEADING_RE = re.compile(r"^(.+?)\s+[—–-]\s+(.+)$")


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        for card in soup.select("div.list"):
            num_el = card.select_one("span.list_number")
            title_el = card.select_one("h2.list_title")
            if num_el is None or title_el is None:
                continue
            num_txt = normalize_whitespace(num_el.get_text())
            if not num_txt.isdigit():
                continue
            rank = int(num_txt)

            heading = normalize_whitespace(title_el.get_text(" ", strip=True))
            m = _CONSEQUENCE_HEADING_RE.match(heading)
            if not m:
                raise ValueError(f"Cannot split Consequence heading: {heading!r}")
            artist, title, featuring = clean_artist_and_title(m.group(1), m.group(2))

            body_col = card.select_one("div.col-fluid") or card
            paragraphs = [
                normalize_whitespace(p.get_text(" ", strip=True))
                for p in body_col.find_all("p")
            ]
            paragraphs = [p for p in paragraphs if p]

            # Prefer the card's dedicated sub-page permalink or `#id` anchor when present
            link_el = card.select_one("a.replace-url-tag[href]")
            anchor_id = card.get("id")
            if link_el is not None and isinstance(link_el.get("href"), str) and link_el["href"].startswith("https://"):
                review_url = build_review_url(str(link_el["href"]))
            else:
                review_url = build_review_url(
                    page_url, anchor_id if isinstance(anchor_id, str) else None
                )

            entries.append(
                ParsedEntry(
                    source=SOURCE,
                    rank=rank,
                    artist=artist,
                    title=title,
                    featuring=featuring,
                    review_text=" ".join(paragraphs) or None,
                    review_url=review_url,
                    scraped_media=extract_media_from_nodes([card]),
                )
            )
    entries.sort(key=lambda e: e.rank or 0)
    return entries
