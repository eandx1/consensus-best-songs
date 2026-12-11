"""BeautifulSoup parser for Slant — The 50 Best Songs of 2026 (ranked)."""

from __future__ import annotations

from bs4 import BeautifulSoup

from consensus_songs.html_utils import (
    build_review_url,
    clean_artist_and_title,
    extract_media_from_nodes,
    normalize_whitespace,
)
from consensus_songs.schema import ParsedEntry

SOURCE = "Slant"


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        for item in soup.select("div.slant-list-entry"):
            rank_el = item.select_one("div.sle-rank")
            title_el = item.select_one("h2.sle-title")
            artist_el = item.select_one("div.sle-director")
            if rank_el is None or title_el is None or artist_el is None:
                continue
            rank_txt = normalize_whitespace(rank_el.get_text())
            if not rank_txt.isdigit():
                continue
            rank = int(rank_txt)

            raw_title = normalize_whitespace(title_el.get_text(" ", strip=True))
            raw_artist = normalize_whitespace(artist_el.get_text(" ", strip=True))
            artist, title, featuring = clean_artist_and_title(raw_artist, raw_title)

            paragraphs = [
                normalize_whitespace(p.get_text(" ", strip=True))
                for p in item.find_all("p", recursive=False)
            ]
            paragraphs = [p for p in paragraphs if p]

            anchor_id = item.get("id") or title_el.get("id")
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
                    scraped_media=extract_media_from_nodes([item]),
                )
            )
    entries.sort(key=lambda e: e.rank or 0)
    return entries
