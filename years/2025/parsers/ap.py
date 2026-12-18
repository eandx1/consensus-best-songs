"""BeautifulSoup parser for Associated Press — Top Songs of 2025 (10 unranked)."""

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

SOURCE = "Associated Press"

# AP headings format: “Lo que le pasó a Hawaii,” Bad Bunny
_AP_HEADING_RE = re.compile(r"^[“\"](.+?),?[”\"]\s+(.+)$")


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    """Parse Associated Press unranked Best Songs of 2025 entries."""
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        body = soup.select_one("div.RichTextStoryBody") or soup
        for h2 in body.find_all("h2"):
            classes = h2.get("class") or []
            if "Carousel-title" in classes:
                continue
            heading_text = normalize_whitespace(h2.get_text(" ", strip=True))
            m = _AP_HEADING_RE.match(heading_text)
            if not m:
                continue
            raw_title = m.group(1).rstrip(",").strip()
            raw_artist = m.group(2).strip()
            artist, title, featuring = clean_artist_and_title(raw_artist, raw_title)

            block_nodes: list[Tag] = []
            paragraphs: list[str] = []
            for sib in h2.next_siblings:
                if not isinstance(sib, Tag):
                    continue
                if sib.name == "h2":
                    break
                block_nodes.append(sib)
                if sib.name == "p":
                    p_text = normalize_whitespace(sib.get_text(" ", strip=True))
                    if p_text and not p_text.upper().startswith("LIKE THIS? CHECK OUT:"):
                        paragraphs.append(p_text)

            anchor_id = h2.get("id")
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
                    scraped_media=extract_media_from_nodes(block_nodes),
                )
            )
    return entries
