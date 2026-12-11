"""BeautifulSoup parser for Entertainment Weekly — The 10 Best Songs of 2026 (ranked).

Stops strictly before the appended "The 3 worst songs of 2026" section.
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

SOURCE = "Entertainment Weekly"

# EW heading format: 10. “I Knew It, I Knew You” by Taylor Swift
_EW_HEADING_RE = re.compile(
    r"^(\d+)\.\s+[“\"‘'](.+?)[”\"’']\s+by\s+(.+)$",
    re.IGNORECASE,
)


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        container = soup.select_one("div.structured-content") or soup

        # Walk top-level children in DOM order and halt immediately upon reaching
        # any "worst songs" section heading so those 3 entries are never included.
        children = [c for c in container.children if isinstance(c, Tag)]
        idx = 0
        while idx < len(children):
            node = children[idx]
            if node.name in ("h2", "h3"):
                heading_text = normalize_whitespace(node.get_text(" ", strip=True))
                if "worst song" in heading_text.lower():
                    break
                if node.name == "h3":
                    m = _EW_HEADING_RE.match(heading_text)
                    if m:
                        rank = int(m.group(1))
                        artist, title, featuring = clean_artist_and_title(
                            m.group(3), m.group(2)
                        )
                        block_nodes: list[Tag] = []
                        paragraphs: list[str] = []
                        j = idx + 1
                        while j < len(children):
                            nxt = children[j]
                            if nxt.name in ("h2", "h3"):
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
                                    page_url,
                                    anchor_id if isinstance(anchor_id, str) else None,
                                ),
                                scraped_media=extract_media_from_nodes(block_nodes),
                            )
                        )
                        idx = j
                        continue
            idx += 1

    entries.sort(key=lambda e: e.rank or 0)
    return entries
