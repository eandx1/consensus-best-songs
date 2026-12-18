"""BeautifulSoup parsers for The New York Times — Best Songs of 2025 (Caramanica & Zoladz)."""

from __future__ import annotations

import re

from bs4 import BeautifulSoup, Tag

from consensus_songs.html_utils import (
    build_review_url,
    clean_artist_and_title,
    extract_media_from_nodes,
    normalize_whitespace,
)
from consensus_songs.schema import ParsedEntry

SOURCE_CARAMANICA = "New York Times (Jon Caramanica)"
SOURCE_ZOLADZ = "New York Times (Lindsay Zoladz)"

# Headings use `1. Artist, ‘Title’` (or without comma, e.g. `Artist ‘Title’`)
_NYT_HEADING_RE = re.compile(r"^(\d+)\.\s+(.+?)(?:,\s+|\s+)(?=[‘'“\"])([‘'“\"].+)$")
_LISTEN_ON_RE = re.compile(r"^[▶►]?\s*Listen\s+on\b", re.IGNORECASE)
_SKIP_PARAGRAPH_RE = re.compile(
    r"^(?:Advertisement|(?:Jon\s+Caramanica|Lindsay\s+Zoladz)\s+is\s+a\s+pop\s+music\s+critic\b)",
    re.IGNORECASE,
)


def _parse_nyt_critic(html_pages: list[tuple[str, str]], target_source: str) -> list[ParsedEntry]:
    """Parse one NYT critic's ranked Top 20 list, omitting unnumbered bonus tracks."""
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        scope = (
            soup.find("section", attrs={"name": "articleBody"})
            or soup.find("article", id="story")
            or soup
        )
        for noise in scope.select("aside, script, style, footer, [id*='editors-picks']"):
            noise.decompose()

        current_source = SOURCE_CARAMANICA
        elements = scope.find_all(["h2", "h3", "p"])

        idx = 0
        while idx < len(elements):
            el = elements[idx]
            txt_clean = normalize_whitespace(el.get_text(" ", strip=True))

            if el.name == "p":
                if txt_clean.lower() == "jon caramanica":
                    current_source = SOURCE_CARAMANICA
                elif txt_clean.lower() in ("lindsay zoladz", "zoe zoladz"):
                    current_source = SOURCE_ZOLADZ
                idx += 1
                continue

            # el.name in ("h2", "h3")
            m = _NYT_HEADING_RE.match(txt_clean)
            if not m:
                idx += 1
                continue

            rank = int(m.group(1))
            artist, title, featuring = clean_artist_and_title(m.group(2), m.group(3))
            anchor_id = el.get("id")

            paragraphs: list[str] = []
            listen_nodes: list[Tag] = []

            j = idx + 1
            while j < len(elements):
                nxt = elements[j]
                if nxt.name in ("h2", "h3"):
                    break
                p_space = normalize_whitespace(nxt.get_text(" ", strip=True))
                if not p_space:
                    j += 1
                    continue
                if p_space.lower() in ("jon caramanica", "lindsay zoladz", "zoe zoladz"):
                    break
                if _LISTEN_ON_RE.match(p_space):
                    listen_nodes.append(nxt)
                    j += 1
                    break
                if not _SKIP_PARAGRAPH_RE.match(p_space):
                    paragraphs.append(normalize_whitespace(nxt.get_text()))
                j += 1

            if current_source == target_source:
                entries.append(
                    ParsedEntry(
                        source=target_source,
                        rank=rank,
                        artist=artist,
                        title=title,
                        featuring=featuring,
                        review_text=" ".join(paragraphs) or None,
                        review_url=build_review_url(
                            page_url, anchor_id if isinstance(anchor_id, str) else None
                        ),
                        scraped_media=extract_media_from_nodes(listen_nodes),
                    )
                )

            idx = j

    entries.sort(key=lambda e: e.rank or 0)
    return entries


def parse_caramanica(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    """Parse Jon Caramanica's 20 Best Songs of 2025."""
    return _parse_nyt_critic(html_pages, SOURCE_CARAMANICA)


def parse_zoladz(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    """Parse Lindsay Zoladz's 20 Best Songs of 2025."""
    return _parse_nyt_critic(html_pages, SOURCE_ZOLADZ)


PARSERS = {
    SOURCE_CARAMANICA: parse_caramanica,
    SOURCE_ZOLADZ: parse_zoladz,
}
