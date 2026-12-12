"""BeautifulSoup parser for HotNewHipHop — The Top 40 Best Rap Songs Of 2026 (ranked)."""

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

SOURCE = "HotNewHipHop"

# Headings follow `40. Artist - Song Title` (e.g. `9. J. Cole - The Fall-Off Is Inevitable`,
# `3. Baby Keem ft. Kendrick Lamar & Momo Boyd - Good Flirts`).
_HNHH_HEADING_RE = re.compile(r"^(\d+)\.\s+(.+?)\s+[-\u2013\u2014]\s+(.+)$")
_PROMO_LINE_RE = re.compile(r"^(?:Read More|About The Author)\s*:", re.IGNORECASE)


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        scope = soup.find("article") or soup
        for h2 in scope.find_all("h2"):
            heading = normalize_whitespace(h2.get_text(" ", strip=True))
            m = _HNHH_HEADING_RE.match(heading)
            if not m:
                continue
            rank = int(m.group(1))
            artist, title, featuring = clean_artist_and_title(m.group(2), m.group(3))

            # HNHH wraps each `<h2 id="h-...">` inside a bare `<span>` sibling to the `<p>` embed block.
            wrapper: Tag = (
                h2.parent
                if isinstance(h2.parent, Tag) and h2.parent.name == "span"
                else h2
            )

            sibling_nodes: list[Tag] = []
            paragraphs: list[str] = []
            cur = wrapper.next_sibling
            while cur is not None:
                if isinstance(cur, Tag):
                    if cur.name == "h2" or cur.find("h2") is not None:
                        break
                    if cur.name not in ("script", "style", "footer", "aside"):
                        sibling_nodes.append(cur)
                        if cur.name in ("p", "div"):
                            txt = normalize_whitespace(cur.get_text(" ", strip=True))
                            if txt and not _PROMO_LINE_RE.match(txt):
                                paragraphs.append(normalize_whitespace(cur.get_text()))
                cur = cur.next_sibling

            media_nodes = [
                el
                for root in sibling_nodes
                for el in [root, *root.select("iframe, amp-youtube, lite-youtube, figure, a")]
                if el.name in ("iframe", "amp-youtube", "lite-youtube", "figure")
                or (el.name == "p" and el.find("iframe") is not None)
            ]

            anchor_id = h2.get("id") or wrapper.get("id")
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
                    scraped_media=extract_media_from_nodes(media_nodes or sibling_nodes),
                )
            )

    entries.sort(key=lambda e: e.rank or 0)
    return entries
