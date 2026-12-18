"""BeautifulSoup parser for Vulture — The Best Songs of 2025 (10 ranked).

Stops strictly before the unnumbered "Other Musical Highlights From This Year" section.
"""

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

SOURCE = "Vulture"

# Vulture heading format:
#   10. PinkPantheress x Bladee, “Stateside”
#   6. billy woods “Corinthians” (feat. Despot and El-P)   (comma occasionally omitted)
_VULTURE_HEADING_RE = re.compile(r"^(\d+)\.\s+(.+?),?\s+([“\"‘'].+)$")


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        body = (
            soup.select_one("div#vulture-zephr-anchor")
            or soup.select_one("div.article-content")
            or soup
        )
        children = [c for c in body.children if isinstance(c, Tag)]

        idx = 0
        while idx < len(children):
            node = children[idx]
            section_txt = (
                normalize_whitespace(node.get_text(" ", strip=True)).lower()
                if node.name in ("h2", "section")
                else ""
            )
            if "other musical highlights" in section_txt or section_txt == "best of 2025":
                break

            if node.name == "h2":
                heading = normalize_whitespace(node.get_text(" ", strip=True))
                m = _VULTURE_HEADING_RE.match(heading)
                if m:
                    rank = int(m.group(1))
                    artist, title, featuring = clean_artist_and_title(
                        m.group(2), m.group(3)
                    )

                    block_nodes: list[Tag] = []
                    paragraphs: list[str] = []
                    j = idx + 1
                    while j < len(children):
                        nxt = children[j]
                        if nxt.name == "h2":
                            break
                        if (
                            nxt.name == "section"
                            and "other musical highlights"
                            in normalize_whitespace(nxt.get_text(" ", strip=True)).lower()
                        ):
                            break
                        block_nodes.append(nxt)
                        if nxt.name == "p":
                            txt = normalize_whitespace(nxt.get_text(" ", strip=True))
                            if txt:
                                paragraphs.append(txt)
                        j += 1

                    anchor_id = node.get("id")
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
                    idx = j
                    continue
            idx += 1

    entries.sort(key=lambda e: e.rank or 0)
    return entries
