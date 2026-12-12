"""BeautifulSoup parser for Complex — The 50 Best Songs Of 2026 (ranked)."""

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

SOURCE = "Complex"

# Greedy artist group before the final `, "Title"` so multi-artist commas
# (e.g. `Karol G, Judeline & rusowsky, “BbY WOW”`) stay in the artist string,
# and optional closing quote tolerates Complex typos like `Lucy Bedroque, "SPEED DEMON`.
_COMPLEX_HEADING_RE = re.compile(r"^(.+),\s*[“\"‘'](.+?)[”\"’']?$")

# Slide metadata lines above the review blurb (`Label:`, `Album:`, `Producer:`, `Midyear ranking:`).
_METADATA_LINE_RE = re.compile(
    r"^(?:Label|Album|Producers?|Midyear ranking|Release date|Writers?)\s*:",
    re.IGNORECASE,
)


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        for h2 in soup.find_all("h2"):
            header_row = h2.parent.parent if h2.parent and h2.parent.parent else None
            if not isinstance(header_row, Tag):
                continue
            first_box = next((c for c in header_row.children if isinstance(c, Tag)), None)
            if first_box is None or h2 in first_box.descendants:
                continue
            rank_span = first_box.find("span")
            if rank_span is None:
                continue
            rank_txt = normalize_whitespace(rank_span.get_text())
            if not rank_txt.isdigit():
                continue
            rank = int(rank_txt)

            heading = normalize_whitespace(h2.get_text(" ", strip=True))
            m = _COMPLEX_HEADING_RE.match(heading)
            if not m:
                raise ValueError(f"Cannot parse Complex heading (rank {rank}): {heading!r}")
            artist, title, featuring = clean_artist_and_title(m.group(1), m.group(2))

            card = header_row.parent if isinstance(header_row.parent, Tag) else header_row

            paragraphs: list[str] = []
            for p in card.find_all("p"):
                spaced_txt = normalize_whitespace(p.get_text(" ", strip=True))
                if not spaced_txt or _METADATA_LINE_RE.match(spaced_txt):
                    continue
                paragraphs.append(normalize_whitespace(p.get_text()))

            # Inspect only lead media embed containers (not `<p>` prose hyperlinks, which can
            # link to unrelated reference clips or remixes mentioned in the blurb).
            media_nodes = [
                el
                for el in card.select(".lazyload-wrapper, figure, lite-youtube, iframe")
                if el.find_parent("p") is None
            ]

            anchor_id = h2.get("id") or card.get("id")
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
