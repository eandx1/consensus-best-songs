"""BeautifulSoup parser for Dazed — The 20 Best Tracks of 2025 (ranked)."""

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

SOURCE = "Dazed"

# Dazed heading format: `20. MODEL/ACTRIZ, “CINDERELLA”` or `4. FKA TWIGS, OKLOU “VISCUS”`
_DAZED_HEADING_RE = re.compile(r"^(\d+)\.\s+(.+?)(?:,\s*|\s+)([“\"‘'].+)$")


def _flatten_article_stream(body: Tag) -> list[Tag]:
    """Flatten Dazed's `div.embed-content` blocks (which mix the previous song's `<p>` blurb
    and the next song's `<h1>` heading) into an ordered sequence of block-level elements.
    """
    stream: list[Tag] = []
    for child in body.children:
        if not isinstance(child, Tag):
            continue
        if child.name == "div" and "embed-content" in (child.get("class") or []):
            inner_tags = [c for c in child.children if isinstance(c, Tag)]
            if inner_tags:
                stream.extend(inner_tags)
            else:
                stream.append(child)
        else:
            stream.append(child)
    return stream


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        body = soup.select_one("div.article-body") or soup
        stream = _flatten_article_stream(body)

        idx = 0
        while idx < len(stream):
            node = stream[idx]
            if node.name != "h1":
                idx += 1
                continue
            heading = normalize_whitespace(node.get_text(" ", strip=True))
            m = _DAZED_HEADING_RE.match(heading)
            if not m:
                idx += 1
                continue

            rank = int(m.group(1))
            artist, title, featuring = clean_artist_and_title(m.group(2), m.group(3))

            block_nodes: list[Tag] = []
            paragraphs: list[str] = []
            j = idx + 1
            while j < len(stream):
                nxt = stream[j]
                if nxt.name == "h1" and _DAZED_HEADING_RE.match(
                    normalize_whitespace(nxt.get_text(" ", strip=True))
                ):
                    break
                block_nodes.append(nxt)
                classes = nxt.get("class") or []
                if "social-embed-consent" not in classes and "article-series" not in classes:
                    if nxt.name == "p":
                        txt = normalize_whitespace(nxt.get_text(" ", strip=True))
                        if txt:
                            paragraphs.append(txt)
                    else:
                        for p in nxt.find_all("p"):
                            txt = normalize_whitespace(p.get_text(" ", strip=True))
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
