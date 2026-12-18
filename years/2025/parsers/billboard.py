"""BeautifulSoup parser for Billboard (Staff Picks) — The 100 Best Songs of 2025 (ranked)."""

from __future__ import annotations

import re

from bs4 import BeautifulSoup

from consensus_songs.html_utils import (
    build_review_url,
    clean_artist_and_title,
    extract_media_from_nodes,
    extract_pmc_gallery_urls,
    normalize_whitespace,
)
from consensus_songs.schema import ParsedEntry

SOURCE = "Billboard (Staff Picks)"

# Billboard PMC gallery heading format: Artist, “Song Title”
_BILLBOARD_HEADING_RE = re.compile(r"^(.+?),\s*[“\"‘'](.+)[”\"’']\s*(.*)$")


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    """Parse Billboard Staff Picks Top 100 Songs of 2025."""
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        pmc_urls = extract_pmc_gallery_urls(html, fallback_base_url=page_url)
        soup = BeautifulSoup(html, "lxml")
        for article in soup.select("article.c-gallery-vertical-featured-image"):
            num_el = article.select_one("span.c-gallery-vertical-featured-image__number")
            title_el = article.select_one("h2.c-gallery-vertical-featured-image__title")
            if num_el is None or title_el is None:
                continue
            rank = int(normalize_whitespace(num_el.get_text()))
            heading = normalize_whitespace(title_el.get_text(" ", strip=True))
            m = _BILLBOARD_HEADING_RE.match(heading)
            if m:
                raw_artist = m.group(1)
                raw_title = f"{m.group(2)} {m.group(3)}".strip()
            else:
                parts = re.split(r",\s*(?=[“\"‘'])", heading, maxsplit=1)
                if len(parts) != 2:
                    raise ValueError(f"Cannot split Billboard heading: {heading!r}")
                raw_artist, raw_title = parts[0], parts[1]

            # Handle `Fictional Group: Performer 1, Performer 2` credits (e.g., HUNTR/X, Saja Boys)
            colon_feat: str | None = None
            if ": " in raw_artist:
                artist_head, colon_feat = raw_artist.split(": ", 1)
                raw_artist = artist_head.strip()
                colon_feat = normalize_whitespace(colon_feat) or None

            artist, title, featuring = clean_artist_and_title(raw_artist, raw_title)
            if colon_feat:
                featuring = f"{colon_feat}, {featuring}" if featuring else colon_feat

            desc_container = (
                article.select_one("div.c-gallery-vertical-featured-image__description")
                or article
            )
            paragraphs = [
                normalize_whitespace(p.get_text(" ", strip=True))
                for p in desc_container.find_all("p")
            ]
            paragraphs = [p for p in paragraphs if p]

            anchor_id = article.get("id") or title_el.get("id")
            item_url = pmc_urls.get(rank) or build_review_url(
                page_url, anchor_id if isinstance(anchor_id, str) else None
            )
            entries.append(
                ParsedEntry(
                    source=SOURCE,
                    rank=rank,
                    artist=artist,
                    title=title,
                    featuring=featuring,
                    review_text=" ".join(paragraphs) or None,
                    review_url=item_url,
                    scraped_media=extract_media_from_nodes([article]),
                )
            )
    entries.sort(key=lambda e: e.rank or 0)
    return entries
