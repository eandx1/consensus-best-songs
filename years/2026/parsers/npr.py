"""BeautifulSoup parser for NPR — NPR Music's 50 Best Songs of 2026 (ranked)."""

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

SOURCE = "NPR"

_RANK_PREFIX_RE = re.compile(r"^(\d+)\.$")


def _extract_header_fields(p: Tag) -> tuple[int, str, str] | None:
    strongs = p.find_all("strong")
    if len(strongs) < 2:
        return None
    m_rank = _RANK_PREFIX_RE.match(normalize_whitespace(strongs[0].get_text()))
    if not m_rank:
        return None
    rank = int(m_rank.group(1))
    lines = [
        normalize_whitespace(line)
        for line in p.get_text("\n").splitlines()
        if normalize_whitespace(line)
    ]
    if len(lines) >= 3:
        raw_artist = lines[1]
        raw_title = lines[2]
    else:
        raw_artist = normalize_whitespace(strongs[1].get_text(" ", strip=True))
        full = normalize_whitespace(p.get_text(" ", strip=True))
        remainder = full.split(raw_artist, 1)[-1].strip()
        raw_title = remainder
    return rank, raw_artist, raw_title


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        story = soup.select_one("div#storytext") or soup
        children = [c for c in story.children if isinstance(c, Tag)]

        idx = 0
        while idx < len(children):
            node = children[idx]
            header = _extract_header_fields(node) if node.name == "p" else None
            if header is None:
                idx += 1
                continue

            rank, raw_artist, raw_title = header
            artist, title, featuring = clean_artist_and_title(raw_artist, raw_title)

            block_nodes: list[Tag] = []
            paragraphs: list[str] = []
            j = idx + 1
            while j < len(children):
                nxt = children[j]
                if nxt.name == "p" and _extract_header_fields(nxt) is not None:
                    break
                if nxt.name in ("h2", "h3"):
                    break
                block_nodes.append(nxt)
                if nxt.name == "p":
                    txt = normalize_whitespace(nxt.get_text(" ", strip=True))
                    # Exclude NPR cross-promo bullets like `• Watch Mon Laferte perform a Tiny Desk concert`
                    if txt and not txt.startswith("•"):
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

    entries.sort(key=lambda e: e.rank or 0)
    return entries
