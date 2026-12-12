"""BeautifulSoup parser for Resident Advisor — The Best Tracks of 2026 (50 ranked)."""

from __future__ import annotations

from bs4 import BeautifulSoup

from consensus_songs.html_utils import (
    build_review_url,
    clean_artist_and_title,
    extract_media_from_nodes,
    normalize_whitespace,
)
from consensus_songs.schema import ParsedEntry

SOURCE = "Resident Advisor"


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        for li in soup.select("li.eoy-26_entry"):
            rank_attr = li.get("data-rank")
            rank_span = li.select_one("span.eoy-26_rank")
            if isinstance(rank_attr, str) and rank_attr.isdigit():
                rank = int(rank_attr)
            elif rank_span is not None:
                rank = int(normalize_whitespace(rank_span.get_text()))
            else:
                continue

            artist_el = li.select_one("h3.eoy-26_artist")
            title_el = li.select_one("p.eoy-26_title")
            if artist_el is None or title_el is None:
                continue

            raw_artist = normalize_whitespace(artist_el.get_text(" ", strip=True))
            raw_title = normalize_whitespace(title_el.get_text(" ", strip=True))
            artist, title, featuring = clean_artist_and_title(raw_artist, raw_title)

            paragraphs: list[str] = []
            copy_div = li.select_one("div.eoy-26_copy")
            if copy_div is not None:
                for p in copy_div.find_all("p"):
                    if "eoy-26_byline" in (p.get("class") or []):
                        continue
                    txt = normalize_whitespace(p.get_text(" ", strip=True))
                    if txt and not txt.startswith("Words ·"):
                        paragraphs.append(txt)

            actions_div = li.select_one("div.eoy-26_actions")
            media_nodes = [actions_div] if actions_div is not None else [li]

            # RA's Next.js SPA injects/hydrates the feature body client-side and ignores
            # `#eoy-26_rank-*` hash navigation on external page loads, so use clean article URL.
            entries.append(
                ParsedEntry(
                    source=SOURCE,
                    rank=rank,
                    artist=artist,
                    title=title,
                    featuring=featuring,
                    review_text=" ".join(paragraphs) or None,
                    review_url=build_review_url(page_url),
                    scraped_media=extract_media_from_nodes(media_nodes),
                )
            )
    entries.sort(key=lambda e: e.rank or 0)
    return entries
