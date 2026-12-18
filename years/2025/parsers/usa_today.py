"""BeautifulSoup parser for USA Today — Best Songs of 2025 (10 ranked)."""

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

SOURCE = "USA Today"

_USA_TODAY_HEADING_RE = re.compile(
    r"^(?P<rank>\d+)\.\s*(?P<artist>.+?)\s*,\s*(?P<title>[‘'\"“].+[’'\"”])$"
)


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        body = soup.select_one("div.gnt_ar_b") or soup
        for h2 in body.find_all("h2", class_="gnt_ar_b_h2"):
            heading = normalize_whitespace(h2.get_text(" ", strip=True))
            m = _USA_TODAY_HEADING_RE.match(heading)
            if not m:
                raise ValueError(f"Cannot parse USA Today heading: {heading!r}")

            rank = int(m.group("rank"))
            artist, title, featuring = clean_artist_and_title(
                m.group("artist"), m.group("title")
            )

            block_nodes: list[Tag] = []
            paragraphs: list[str] = []
            for sib in h2.next_siblings:
                if not isinstance(sib, Tag):
                    continue
                if sib.name == "h2":
                    break
                block_nodes.append(sib)
                if sib.name == "p" and "gnt_ar_b_p" in (sib.get("class") or []):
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
