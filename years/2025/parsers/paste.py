"""BeautifulSoup parser for Paste — The 100 Best Songs of 2025 (ranked)."""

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

SOURCE = "Paste"

# Paste heading format: 100. caroline: “Total euphoria”
_PASTE_HEADING_RE = re.compile(r"^(\d+)\.\s+(.+?):\s+([“\"‘'].+)$")

_ARTIST_CORRECTIONS: dict[tuple[str, str], str] = {
    ("mark williams lewis", "Ecstatic Heads"): "mark william lewis",
}


def _extract_p_prose(p: Tag) -> str:
    """Extract paragraph prose while ignoring fallback HTML text inside embedded `<iframe>` tags."""
    if p.find("iframe") is None:
        return normalize_whitespace(p.get_text(" ", strip=True))
    clone = BeautifulSoup(str(p), "lxml").find("p")
    if clone is None:
        return ""
    for iframe in clone.find_all("iframe"):
        iframe.decompose()
    return normalize_whitespace(clone.get_text(" ", strip=True))


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        body = soup.select_one("div.copy.entry") or soup
        for h2 in body.find_all("h2"):
            heading = normalize_whitespace(h2.get_text(" ", strip=True))
            m = _PASTE_HEADING_RE.match(heading)
            if not m:
                continue
            rank = int(m.group(1))
            artist, title, featuring = clean_artist_and_title(m.group(2), m.group(3))
            artist = _ARTIST_CORRECTIONS.get((artist, title), artist)

            block_nodes: list[Tag] = []
            paragraphs: list[str] = []
            for sib in h2.next_siblings:
                if not isinstance(sib, Tag):
                    continue
                if sib.name == "h2":
                    break
                block_nodes.append(sib)
                if sib.name == "p":
                    txt = _extract_p_prose(sib)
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
