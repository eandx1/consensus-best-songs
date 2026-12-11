"""BeautifulSoup parser for Crack Magazine — The Top 25 Tracks of 2026 (ranked)."""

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

SOURCE = "Crack Magazine"

_RANK_RE = re.compile(r"(\d+)")


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        for block in soup.select("div.wjh__block"):
            img_col = block.select_one("div.wjh__image")
            details = block.select_one("div.wjh__details")
            if img_col is None or details is None:
                continue
            m_rank = _RANK_RE.search(normalize_whitespace(img_col.get_text()))
            h2 = details.find("h2")
            h3 = details.find("h3")
            if not m_rank or h2 is None or h3 is None:
                continue
            rank = int(m_rank.group(1))
            raw_artist = normalize_whitespace(h2.get_text(" ", strip=True))
            raw_title = normalize_whitespace(h3.get_text(" ", strip=True))
            artist, title, featuring = clean_artist_and_title(raw_artist, raw_title)

            paragraphs: list[str] = []
            for p in details.find_all("p"):
                if p.find("iframe") is not None and not normalize_whitespace(p.get_text()):
                    continue
                txt = normalize_whitespace(p.get_text(" ", strip=True))
                if txt:
                    paragraphs.append(txt)

            anchor_id = block.get("id") or h2.get("id")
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
                    scraped_media=extract_media_from_nodes([block]),
                )
            )
    entries.sort(key=lambda e: e.rank or 0)
    return entries
