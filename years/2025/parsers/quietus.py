"""BeautifulSoup parser for The Quietus — Tracks of the Year 2025 (50 ranked across 3 pages)."""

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

SOURCE = "The Quietus"

_RANK_RE = re.compile(r"^(\d+)")


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        containers = soup.select("div.wp-block-tqblock-chart-entry")
        for container in containers:
            rank_span = container.find("span", class_="number")
            h2 = container.find("h2")
            if rank_span is None or h2 is None:
                continue

            m_rank = _RANK_RE.match(normalize_whitespace(rank_span.get_text()))
            if not m_rank:
                continue
            rank = int(m_rank.group(1))

            artist_a = h2.find("a")
            name_em = h2.find("em")
            if artist_a is None or name_em is None:
                raise ValueError(
                    f"Missing artist/title tags in The Quietus rank {rank}: {h2.get_text(' ', strip=True)!r}"
                )

            raw_artist = normalize_whitespace(artist_a.get_text(" ", strip=True))
            raw_title = normalize_whitespace(name_em.get_text(" ", strip=True))
            # Fix CMS quote typo where opening apostrophe in `'06 wayne rooney` became `”`
            if raw_title == "”06 wayne rooney’":
                raw_title = "'06 wayne rooney"

            artist, title, featuring = clean_artist_and_title(raw_artist, raw_title)

            paragraphs: list[str] = []
            inner_block = container.find("div", class_="acf__innerblocks")
            if inner_block is not None:
                for p in inner_block.find_all("p"):
                    if p.find("iframe") is not None:
                        continue
                    txt = normalize_whitespace(p.get_text(" ", strip=True))
                    if txt:
                        paragraphs.append(txt)

            anchor_id = container.get("id") or h2.get("id")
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
                    scraped_media=extract_media_from_nodes([container]),
                )
            )

    entries.sort(key=lambda e: e.rank or 0)
    return entries
