"""BeautifulSoup parser for USA Today — 12 Hit Songs of 2026 (12 unranked across 10 headings)."""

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

# Dual-song heading format: `'Body' and 'E85' by Don Toliver`
_DUAL_HEADING_RE = re.compile(
    r"^[“\"‘']\s*(.+?)\s*[”\"’']\s+and\s+[“\"‘']\s*(.+?)\s*[”\"’']\s+by\s+(.+)$",
    re.IGNORECASE,
)
# Single-song heading format: `'Babydoll' by Dominic Fike`
_SINGLE_HEADING_RE = re.compile(
    r"^[“\"‘']\s*(.+?)\s*[”\"’']\s+by\s+(.+)$",
    re.IGNORECASE,
)


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        body = soup.select_one("div.gnt_ar_b") or soup
        for h2 in body.select("h2.gnt_ar_b_mt"):
            heading = normalize_whitespace(h2.get_text(" ", strip=True))
            m_dual = _DUAL_HEADING_RE.match(heading)
            m_single = None if m_dual else _SINGLE_HEADING_RE.match(heading)
            if not m_dual and not m_single:
                continue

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

            review_text = " ".join(paragraphs) or None
            anchor_id = h2.get("id")
            review_url = build_review_url(
                page_url, anchor_id if isinstance(anchor_id, str) else None
            )

            if m_dual:
                raw_titles = [m_dual.group(1), m_dual.group(2)]
                raw_artist = m_dual.group(3)
                # Avoid attributing a single embedded video to both songs blindly unless
                # separate per-song embeds match by order.
                embed_tags = [
                    n for n in block_nodes if extract_media_from_nodes([n])
                ]
                for idx, raw_title in enumerate(raw_titles):
                    artist, title, featuring = clean_artist_and_title(raw_artist, raw_title)
                    media = (
                        extract_media_from_nodes([embed_tags[idx]])
                        if len(embed_tags) == len(raw_titles)
                        else {}
                    )
                    entries.append(
                        ParsedEntry(
                            source=SOURCE,
                            rank=None,
                            artist=artist,
                            title=title,
                            featuring=featuring,
                            review_text=review_text,
                            review_url=review_url,
                            scraped_media=media,
                        )
                    )
            else:
                assert m_single is not None
                artist, title, featuring = clean_artist_and_title(
                    m_single.group(2), m_single.group(1)
                )
                entries.append(
                    ParsedEntry(
                        source=SOURCE,
                        rank=None,
                        artist=artist,
                        title=title,
                        featuring=featuring,
                        review_text=review_text,
                        review_url=review_url,
                        scraped_media=extract_media_from_nodes(block_nodes),
                    )
                )
    return entries
