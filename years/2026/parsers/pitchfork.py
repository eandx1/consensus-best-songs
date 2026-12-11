"""BeautifulSoup parser for Pitchfork — The 100 Best Songs of 2026 (ranked)."""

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

SOURCE = "Pitchfork"

_RANK_RE = re.compile(r"^(\d+)\.?$")
# Pitchfork heading format: ADÉLA: “Nicole Kidman” or Artist: “Title” [ft. X]
_PITCHFORK_HEADING_RE = re.compile(r"^(.+?):\s+([“\"‘'].+)$")


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        for rank_div in soup.select("div.heading-h3"):
            m_rank = _RANK_RE.match(normalize_whitespace(rank_div.get_text()))
            if not m_rank:
                continue
            rank = int(m_rank.group(1))

            h2 = rank_div.find_next_sibling("h2")
            if h2 is None:
                continue
            heading = normalize_whitespace(h2.get_text(" ", strip=True))
            m = _PITCHFORK_HEADING_RE.match(heading)
            if not m:
                raise ValueError(f"Cannot parse Pitchfork heading: {heading!r}")
            artist, title, featuring = clean_artist_and_title(m.group(1), m.group(2))

            block_nodes: list[Tag] = []
            paragraphs: list[str] = []
            for sib in h2.next_siblings:
                if not isinstance(sib, Tag):
                    continue
                if sib.name == "div" and "heading-h3" in (sib.get("class") or []):
                    break
                if sib.name == "hr":
                    break
                # Skip Condé Nast recirculation interlude cards ("Trending Now...")
                data_click = str(sib.get("data-event-click") or "")
                if "CNEInterludeEmbed" in data_click or "GenericCallout" in str(
                    sib.get("data-testid") or ""
                ):
                    continue
                block_nodes.append(sib)
                if sib.name == "p":
                    txt = normalize_whitespace(sib.get_text(" ", strip=True))
                    if txt and not txt.startswith("Listen:"):
                        paragraphs.append(txt)

            anchor_id = h2.get("id") or rank_div.get("id")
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
