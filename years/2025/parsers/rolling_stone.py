"""BeautifulSoup parser for Rolling Stone — The 100 Best Songs of 2025 (ranked across 2 files)."""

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

SOURCE = "Rolling Stone"

# Rolling Stone PMC gallery heading format: Miley Cyrus, ‘End of the World’
_RS_HEADING_RE = re.compile(r"^(.+?),\s*[“\"‘'](.+)[”\"’']\s*(.*)$")


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries_by_rank: dict[int, ParsedEntry] = {}
    for page_url, html in html_pages:
        pmc_urls = extract_pmc_gallery_urls(html, fallback_base_url=page_url)
        soup = BeautifulSoup(html, "lxml")
        for article in soup.select("article.c-gallery-vertical-featured-image"):
            num_el = article.select_one("span.c-gallery-vertical-featured-image__number")
            title_el = article.select_one("h2.c-gallery-vertical-featured-image__title")
            if num_el is None or title_el is None:
                continue
            num_txt = normalize_whitespace(num_el.get_text())
            if not num_txt.isdigit():
                continue
            rank = int(num_txt)

            heading = normalize_whitespace(title_el.get_text(" ", strip=True))
            m = _RS_HEADING_RE.match(heading)
            if m:
                raw_artist = m.group(1)
                raw_title = f"{m.group(2)} {m.group(3)}".strip()
            else:
                parts = re.split(r",\s*(?=[“\"‘'])", heading, maxsplit=1)
                if len(parts) != 2:
                    raise ValueError(f"Cannot split Rolling Stone heading: {heading!r}")
                raw_artist, raw_title = parts[0], parts[1]

            artist, title, featuring = clean_artist_and_title(raw_artist, raw_title)

            desc_container = article.select_one(
                "div.c-gallery-vertical-featured-image__description"
            ) or article
            paragraphs = [
                normalize_whitespace(p.get_text(" ", strip=True))
                for p in desc_container.find_all("p")
            ]
            paragraphs = [p for p in paragraphs if p]

            anchor_id = article.get("id") or title_el.get("id")
            item_url = pmc_urls.get(rank) or build_review_url(
                page_url, anchor_id if isinstance(anchor_id, str) else None
            )
            entries_by_rank[rank] = ParsedEntry(
                source=SOURCE,
                rank=rank,
                artist=artist,
                title=title,
                featuring=featuring,
                review_text=" ".join(paragraphs) or None,
                review_url=item_url,
                scraped_media=extract_media_from_nodes([article]),
            )

    return [entries_by_rank[r] for r in sorted(entries_by_rank)]
