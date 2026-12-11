"""BeautifulSoup parser for Holler — The Best Country Songs of 2026 (25 ranked)."""

from __future__ import annotations

import re

from bs4 import BeautifulSoup

from consensus_songs.html_utils import (
    build_review_url,
    clean_artist_and_title,
    extract_media_from_nodes,
    normalize_whitespace,
)
from consensus_songs.schema import ParsedEntry

SOURCE = "Holler"

_RANK_RE = re.compile(r"(\d+)")


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        playlist_ol = soup.select_one('ol[class*="_playlist_"]') or soup.select_one('ol[start="1"]')
        if playlist_ol is None:
            raise ValueError("Could not find Holler ranked <ol> playlist")

        for li in playlist_ol.find_all("li", recursive=False):
            num_el = li.select_one('[class*="_playlist_list_"]')
            h4 = li.find("h4")
            p = li.find("p")
            if num_el is None or h4 is None or p is None:
                continue
            m_rank = _RANK_RE.search(normalize_whitespace(num_el.get_text()))
            if not m_rank:
                continue
            rank = int(m_rank.group(1))
            raw_title = normalize_whitespace(h4.get_text(" ", strip=True))
            raw_artist = normalize_whitespace(p.get_text(" ", strip=True))
            artist, title, featuring = clean_artist_and_title(raw_artist, raw_title)

            anchor_id = li.get("id")
            entries.append(
                ParsedEntry(
                    source=SOURCE,
                    rank=rank,
                    artist=artist,
                    title=title,
                    featuring=featuring,
                    review_text=None,
                    review_url=build_review_url(
                        page_url, anchor_id if isinstance(anchor_id, str) else None
                    ),
                    scraped_media=extract_media_from_nodes([li]),
                )
            )
    entries.sort(key=lambda e: e.rank or 0)
    return entries
