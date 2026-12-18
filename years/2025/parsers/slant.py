"""BeautifulSoup parser for Slant — The 50 Best Songs of 2025 (ranked)."""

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

SOURCE = "Slant"

_SLANT_HEADING_RE = re.compile(r"^(?P<rank>\d+)\.\s+(?P<artist>.+?),\s+(?=[“\"‘'])(?P<title>.+)$")


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        content = soup.select_one("div.entry-content") or soup
        children = [c for c in content.children if isinstance(c, Tag)]
        h2_indices = [i for i, c in enumerate(children) if c.name == "h2"]

        for pos, h2_idx in enumerate(h2_indices):
            h2 = children[h2_idx]
            heading = normalize_whitespace(h2.get_text(" ", strip=True))
            m = _SLANT_HEADING_RE.match(heading)
            if not m:
                raise ValueError(f"Cannot parse Slant heading: {heading!r}")

            rank = int(m.group("rank"))
            artist, title, featuring = clean_artist_and_title(
                m.group("artist"), m.group("title")
            )

            # In Slant 2025, the YouTube embed (`div.perfmatters-lazy-youtube` + `<noscript>`)
            # sits immediately before each song's `<h2>`, while the review `<p>`(s) follow it.
            media_nodes: list[Tag] = []
            prev_idx = h2_idx - 1
            while prev_idx >= 0:
                prev_tag = children[prev_idx]
                if prev_tag.name == "h2":
                    break
                prev_classes = " ".join(prev_tag.get("class") or [])
                if prev_tag.name == "noscript" or "perfmatters-lazy-youtube" in prev_classes:
                    media_nodes.append(prev_tag)
                elif prev_tag.name == "p" and not normalize_whitespace(prev_tag.get_text()):
                    prev_idx -= 1
                    continue
                else:
                    break
                prev_idx -= 1

            end_idx = h2_indices[pos + 1] if pos + 1 < len(h2_indices) else len(children)
            paragraphs: list[str] = []
            for node in children[h2_idx + 1 : end_idx]:
                node_classes = " ".join(node.get("class") or [])
                if "perfmatters-lazy-youtube" in node_classes or node.name == "noscript":
                    break
                if node.name == "p":
                    txt = normalize_whitespace(node.get_text(" ", strip=True))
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
                    scraped_media=extract_media_from_nodes(media_nodes),
                )
            )
    entries.sort(key=lambda e: e.rank or 0)
    return entries
