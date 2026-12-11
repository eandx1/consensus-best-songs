"""BeautifulSoup parser for Exclaim! — 20 Best Songs of 2026 (ranked)."""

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

SOURCE = "Exclaim!"

_RANK_PREFIX_RE = re.compile(r"^(\d+)\.$")


def _is_song_header_p(p: Tag) -> int | None:
    first_strong = p.find("strong")
    if first_strong is None:
        return None
    m = _RANK_PREFIX_RE.match(normalize_whitespace(first_strong.get_text()))
    return int(m.group(1)) if m else None


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        body = soup.select_one('div[id^="e-text-"]') or soup
        children = [c for c in body.children if isinstance(c, Tag)]

        idx = 0
        while idx < len(children):
            node = children[idx]
            rank = _is_song_header_p(node) if node.name == "p" else None
            if rank is None:
                idx += 1
                continue

            # Split header `<p>` chunks separated by `<br>` tags:
            # Chunk 1: `<rank>. <Artist>`
            # Chunk 2: `"<Title>"`
            # Chunk 3 (optional): `(<Label>)`
            chunks: list[list[object]] = [[]]
            for child in node.children:
                if isinstance(child, Tag) and child.name == "br":
                    chunks.append([])
                else:
                    chunks[-1].append(child)
            lines = [
                normalize_whitespace(
                    " ".join(
                        c.get_text(" ", strip=True) if isinstance(c, Tag) else str(c)
                        for c in ch
                    )
                )
                for ch in chunks
            ]
            lines = [ln for ln in lines if ln]
            first_line = re.sub(r"^\d+\.\s*", "", lines[0]).strip()
            second_line = lines[1] if len(lines) >= 2 else ""
            artist, title, featuring = clean_artist_and_title(first_line, second_line)

            block_nodes: list[Tag] = []
            paragraphs: list[str] = []
            j = idx + 1
            while j < len(children):
                nxt = children[j]
                if nxt.name == "p" and _is_song_header_p(nxt) is not None:
                    break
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
                        page_url, anchor_id if isinstance(anchor_id, str) else None
                    ),
                    scraped_media=extract_media_from_nodes(block_nodes),
                )
            )
            idx = j

    entries.sort(key=lambda e: e.rank or 0)
    return entries
