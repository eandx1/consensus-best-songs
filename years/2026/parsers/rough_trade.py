"""BeautifulSoup parser for Rough Trade — Songs of the Year 2026 (60 unranked)."""

from __future__ import annotations

from bs4 import BeautifulSoup, Tag

from consensus_songs.html_utils import (
    build_review_url,
    clean_artist_and_title,
    extract_media_from_nodes,
    normalize_whitespace,
)
from consensus_songs.schema import ParsedEntry

SOURCE = "Rough Trade"

_SKIP_HEADINGS = frozenset({"our year, wrapped.", "further reading"})


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        content = soup.select_one("div.s-entry-content") or soup
        for h2 in content.find_all("h2"):
            raw_title = normalize_whitespace(h2.get_text(" ", strip=True))
            if not raw_title:
                continue
            lowered = raw_title.lower()
            if lowered == "further reading":
                break
            if lowered in _SKIP_HEADINGS:
                continue

            block_nodes: list[Tag] = []
            p_texts: list[str] = []
            for sib in h2.next_siblings:
                if not isinstance(sib, Tag):
                    continue
                if sib.name == "h2":
                    break
                block_nodes.append(sib)
                if sib.name == "p":
                    txt = normalize_whitespace(sib.get_text(" ", strip=True))
                    if txt:
                        p_texts.append(txt)

            if not p_texts:
                continue
            # First `<p>` after the song-title `<h2>` is the artist name; subsequent `<p>`s are
            # the staff blurb and staff location credit.
            raw_artist = p_texts[0]
            review_paragraphs = p_texts[1:]
            artist, title, featuring = clean_artist_and_title(raw_artist, raw_title)

            anchor_id = h2.get("id")
            entries.append(
                ParsedEntry(
                    source=SOURCE,
                    rank=None,
                    artist=artist,
                    title=title,
                    featuring=featuring,
                    review_text=" ".join(review_paragraphs) or None,
                    review_url=build_review_url(
                        page_url, anchor_id if isinstance(anchor_id, str) else None
                    ),
                    scraped_media=extract_media_from_nodes(block_nodes),
                )
            )
    return entries
