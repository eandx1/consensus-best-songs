"""BeautifulSoup parser for ELLE — The Best Songs of 2025 (48 unranked)."""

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

SOURCE = "ELLE"

# ELLE heading format: “Abracadabra” by Lady Gaga
_ELLE_HEADING_RE = re.compile(r"^[“\"‘'](.+?)[”\"’']\s+by\s+(.+)$", re.IGNORECASE)
_COMMA_BEFORE_FEAT_RE = re.compile(r",\s+(?=(?:feat\.?|ft\.?|featuring)\b)", re.IGNORECASE)


def _clean_elle_artist_and_title(raw_artist: str, raw_title: str) -> tuple[str, str, str | None]:
    # ELLE sometimes writes `"Rosalía, featuring Björk and Yves Tumor"`; strip comma before `featuring`
    # without touching legitimate artist commas such as `"Tyler, the Creator"`.
    cleaned_raw_artist = _COMMA_BEFORE_FEAT_RE.sub(" ", raw_artist)
    return clean_artist_and_title(cleaned_raw_artist, raw_title)


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")

        # 2025 ELLE renders entries as <section><h2 title="..."></section> siblings inside article-body-content.
        body = soup.select_one("div.article-body-content") or soup.select_one("div.article-body") or soup
        children = [c for c in body.children if isinstance(c, Tag)]

        song_starts: list[tuple[int, Tag]] = []
        for idx, child in enumerate(children):
            h2 = child if child.name == "h2" and child.has_attr("title") else child.find("h2", attrs={"title": True})
            if h2 is not None:
                song_starts.append((idx, h2))

        for pos, (start_idx, h2) in enumerate(song_starts):
            end_idx = song_starts[pos + 1][0] if pos + 1 < len(song_starts) else len(children)
            block_nodes: list[Tag] = []
            for node in children[start_idx:end_idx]:
                # Exclude trailing "Related Stories" embed boxes on the final song.
                if node.name == "section" and "embed" in (node.get("class") or []):
                    if "related stories" in normalize_whitespace(node.get_text(" ", strip=True)).lower():
                        break
                block_nodes.append(node)

            heading = normalize_whitespace(h2.get_text(" ", strip=True))
            m = _ELLE_HEADING_RE.match(heading)
            if not m:
                raise ValueError(f"Cannot parse ELLE heading: {heading!r}")
            raw_title, raw_artist = m.group(1), m.group(2)
            artist, title, featuring = _clean_elle_artist_and_title(raw_artist, raw_title)

            paragraphs: list[str] = []
            for node in block_nodes:
                classes = node.get("class") or []
                if node.name == "section" and ("embed" in classes or "breaker-ad" in classes):
                    continue
                p_tags = [node] if node.name == "p" else node.find_all("p")
                for p in p_tags:
                    txt = normalize_whitespace(p.get_text(" ", strip=True))
                    if (
                        txt
                        and not txt.lower().startswith("view full post on ")
                        and not txt.lower().startswith("this content is imported from ")
                    ):
                        paragraphs.append(txt)

            anchor_id = h2.get("data-anchor-id") or h2.get("id")
            entries.append(
                ParsedEntry(
                    source=SOURCE,
                    rank=None,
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
    return entries
