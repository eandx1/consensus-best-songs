"""BeautifulSoup parser for The Guardian — The 20 Best Songs of 2025 (ranked + bundled picks).

When an artist had multiple songs voted into The Guardian's Top 20, editors grouped them at the
position of the highest-voted track (`Track 1 / Track 2 / Track 3`):
- The first-listed song receives that slot's integer `rank` (`1..20`).
- Additional bundled tracks in that slot receive `rank=None` so downstream scoring applies
  The Guardian's back-half Top-20 `shadow_rank` (`15.5`).
"""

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

SOURCE = "The Guardian"

_GUARDIAN_HEADING_RE = re.compile(r"^(.+?)\s+[–—-]\s+(.+)$")


def _is_editorial_footnote(txt: str) -> bool:
    lower = txt.lower()
    return (
        lower.startswith("listen to the guardian")
        or lower.startswith("this article was amended")
    )


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    ranked_entries: list[ParsedEntry] = []
    bundled_entries: list[tuple[int, int, ParsedEntry]] = []

    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        for item in soup.select("div.list-item"):
            num_el = item.select_one("p.list-item__number-paragraph")
            h2 = item.find("h2")
            if num_el is None or h2 is None:
                continue
            slot_rank = int(normalize_whitespace(num_el.get_text()))
            heading = normalize_whitespace(h2.get_text(" ", strip=True))
            m = _GUARDIAN_HEADING_RE.match(heading)
            if not m:
                raise ValueError(f"Cannot split Guardian heading: {heading!r}")
            raw_artist, raw_titles = m.group(1), m.group(2)

            paragraphs: list[str] = []
            for p in item.find_all("p"):
                if p is num_el:
                    continue
                if p.find_parent("figcaption") is not None:
                    continue
                txt = normalize_whitespace(p.get_text(" ", strip=True))
                if txt and not _is_editorial_footnote(txt):
                    paragraphs.append(txt)

            anchor_id = h2.get("id") or item.get("id")
            review_url = build_review_url(
                page_url, anchor_id if isinstance(anchor_id, str) else None
            )
            media = extract_media_from_nodes([item])
            review_text = " ".join(paragraphs) or None

            song_parts = [part.strip() for part in raw_titles.split(" / ") if part.strip()]
            for song_idx, song_part in enumerate(song_parts):
                artist, title, featuring = clean_artist_and_title(raw_artist, song_part)
                entry = ParsedEntry(
                    source=SOURCE,
                    rank=slot_rank if song_idx == 0 else None,
                    artist=artist,
                    title=title,
                    featuring=featuring,
                    review_text=review_text,
                    review_url=review_url,
                    scraped_media=dict(media),
                )
                if song_idx == 0:
                    ranked_entries.append(entry)
                else:
                    bundled_entries.append((slot_rank, song_idx, entry))

    ranked_entries.sort(key=lambda e: e.rank or 0)
    bundled_entries.sort(key=lambda t: (t[0], t[1]))
    return ranked_entries + [t[2] for t in bundled_entries]
