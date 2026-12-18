"""BeautifulSoup parser for The FADER — The 51 Best Songs of 2025 (ranked)."""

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

SOURCE = "The FADER"

# FADER heading format: `50. ear, "Real Life"` and editorial `6.7. Skrilla, "Doot Doot (6 7)"`
_FADER_HEADING_RE = re.compile(r"^(\d+(?:\.\d+)?)\.\s+(.+?),\s+([“\"‘'].+)$")


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        for h5 in soup.select("h5.headline"):
            heading_text = normalize_whitespace(h5.get_text(" ", strip=True))
            m = _FADER_HEADING_RE.match(heading_text)
            if not m:
                m2 = re.match(
                    r"^(\d+(?:\.\d+)?)\.\s+(.+?)(?:,\s+|\s+[–—-]\s+)(.+)$",
                    heading_text,
                )
                if not m2:
                    raise ValueError(f"Cannot parse The FADER heading: {heading_text!r}")
                raw_rank, raw_artist, raw_title = m2.group(1), m2.group(2), m2.group(3)
            else:
                raw_rank, raw_artist, raw_title = m.group(1), m.group(2), m.group(3)

            rank: int | float = float(raw_rank) if "." in raw_rank else int(raw_rank)
            artist, title, featuring = clean_artist_and_title(raw_artist, raw_title)

            if artist == "Metro Boomin, Quavo, Breskii, YKNEICE, DJ Spinz":
                artist = "Metro Boomin, Quavo, Breskii, YKNIECE, & DJ Spinz"

            block_nodes: list[Tag] = []
            paragraphs: list[str] = []
            for sib in h5.next_siblings:
                if not isinstance(sib, Tag):
                    continue
                if sib.name == "h5" and "headline" in (sib.get("class") or []):
                    break
                if sib.name in ("footer", "aside"):
                    break
                block_nodes.append(sib)
                p_tags = [sib] if sib.name == "p" else sib.find_all("p")
                for p in p_tags:
                    txt = normalize_whitespace(p.get_text(" ", strip=True))
                    if txt:
                        paragraphs.append(txt)

            parent_cb = h5.find_parent("div", class_="content_block")
            anchor_id = h5.get("id") or (parent_cb.get("id") if parent_cb is not None else None)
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
