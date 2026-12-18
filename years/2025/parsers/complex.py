"""BeautifulSoup parser for Complex — The 50 Best Songs of 2025 (ranked)."""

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

# Complex 2025 h2 format: `50. Doechii, "Anxiety"` or `2. Yeat, “COMË N GO”`
_COMPLEX_HEADING_RE = re.compile(r"^(\d+)\.\s*(.+),\s*[“\"‘'](.+?)[”\"’']?$")

# Metadata labels appearing at the start of slide paragraphs.
_METADATA_LABEL_RE = re.compile(
    r"^(?:Label|Album|Producers?|Midyear ranking|Release date|Writers?)\s*:",
    re.IGNORECASE,
)


def _extract_review_paragraph(p: Tag) -> str | None:
    """Extract prose from a slide `<p>`, stripping standalone or inline `Album:` metadata."""
    text = normalize_whitespace(p.get_text())
    if not text:
        return None
    if not _METADATA_LABEL_RE.match(text):
        return text

    # Some slides (e.g. #10) inline `<strong>Album: </strong><em>Title </em>Prose...`
    # inside the first review paragraph instead of using a separate `<p>`.
    strong = p.find("strong")
    if strong is not None and _METADATA_LABEL_RE.match(normalize_whitespace(strong.get_text())):
        after_strong = [
            sib
            for sib in strong.next_siblings
            if isinstance(sib, Tag) or str(sib).strip()
        ]
        if after_strong and isinstance(after_strong[0], Tag) and after_strong[0].name == "em":
            tail_parts = [
                sib.get_text() if isinstance(sib, Tag) else str(sib)
                for sib in after_strong[1:]
            ]
            remainder = normalize_whitespace("".join(tail_parts))
            if remainder:
                return remainder
    return None


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    """Parse Complex's ranked 50 Best Songs of 2025."""
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        for h2 in soup.find_all("h2"):
            heading = normalize_whitespace(h2.get_text(" ", strip=True))
            m = _COMPLEX_HEADING_RE.match(heading)
            if not m:
                continue
            rank = int(m.group(1))
            artist, title, featuring = clean_artist_and_title(m.group(2), m.group(3))

            card = h2.parent if isinstance(h2.parent, Tag) else h2

            paragraphs: list[str] = []
            for p in card.find_all("p"):
                cleaned_p = _extract_review_paragraph(p)
                if cleaned_p:
                    paragraphs.append(cleaned_p)

            # Inspect only lead media embed containers (not `<p>` prose hyperlinks,
            # which can link to unrelated reference clips or remixes).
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
