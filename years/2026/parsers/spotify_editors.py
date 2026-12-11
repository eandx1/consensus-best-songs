"""BeautifulSoup parser for Spotify (Editors' Picks) — The 100 Best Songs of 2026 (ranked)."""

from __future__ import annotations

import re

from bs4 import BeautifulSoup

from consensus_songs.html_utils import (
    build_review_url,
    clean_artist_and_title,
    normalize_whitespace,
)
from consensus_songs.schema import ParsedEntry

SOURCE = "Spotify (Editors' Picks)"

_SPOTIFY_LI_RE = re.compile(r"^(.+?)\s+[–—-]\s+(.+)$")


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        items = soup.select('ol li[aria-level="1"]')
        if not items:
            ol = soup.find("ol")
            items = ol.find_all("li", recursive=False) if ol is not None else []

        for idx, li in enumerate(items, start=1):
            b_tag = li.find("b") or li.find("strong")
            full_text = normalize_whitespace(li.get_text(" ", strip=True))
            if b_tag is not None:
                raw_artist = normalize_whitespace(b_tag.get_text(" ", strip=True))
                remainder = full_text[len(raw_artist) :].strip()
                raw_title = re.sub(r"^[–—-]\s*", "", remainder).strip()
            else:
                m = _SPOTIFY_LI_RE.match(full_text)
                if not m:
                    raise ValueError(f"Cannot split Spotify Editors item: {full_text!r}")
                raw_artist, raw_title = m.group(1), m.group(2)

            artist, title, featuring = clean_artist_and_title(raw_artist, raw_title)
            entries.append(
                ParsedEntry(
                    source=SOURCE,
                    rank=idx,
                    artist=artist,
                    title=title,
                    featuring=featuring,
                    review_text=None,
                    review_url=build_review_url(page_url),
                    scraped_media={},
                )
            )
    entries.sort(key=lambda e: e.rank or 0)
    return entries
