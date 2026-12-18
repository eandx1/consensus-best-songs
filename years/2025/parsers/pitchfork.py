"""BeautifulSoup parser for Pitchfork — The 100 Best Songs of 2025 (ranked)."""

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

SOURCE = "Pitchfork"

_RANK_RE = re.compile(r"^(\d+)\.?$")
# Pitchfork heading format: gyrofield: “Vegetation Grows Thick” or Yaya Bey: “merlot and grigio” [ft. Father Philis]
_PITCHFORK_HEADING_RE = re.compile(r"^(.+?):\s+([“\"‘'].+)$")
_LISTEN_PREFIX_RE = re.compile(r"^listen(?:\s+now)?:", re.IGNORECASE)


def _iter_song_groups(soup: BeautifulSoup) -> list[list[Tag]]:
    """Group direct children across `div.body__inner-container` chunks by `div.heading-h3`.

    Pitchfork splits long articles into multiple `GridWrapper` / `div.body__inner-container`
    blocks separated by ad slots; grouping across container boundaries ensures trailing
    review paragraphs and `Listen:` links stay attached to the preceding song heading.
    """
    containers = soup.select("div.body__inner-container")
    if containers:
        groups: list[list[Tag]] = []
        current: list[Tag] | None = None
        for container in containers:
            for child in container.children:
                if not isinstance(child, Tag):
                    continue
                if child.name == "div" and "heading-h3" in (child.get("class") or []):
                    if _RANK_RE.match(normalize_whitespace(child.get_text())):
                        current = [child]
                        groups.append(current)
                        continue
                if current is not None:
                    current.append(child)
        if groups:
            return groups

    # Fallback when `div.body__inner-container` is absent
    groups = []
    for rank_div in soup.select("div.heading-h3"):
        if not _RANK_RE.match(normalize_whitespace(rank_div.get_text())):
            continue
        group: list[Tag] = [rank_div]
        for sib in rank_div.next_siblings:
            if not isinstance(sib, Tag):
                continue
            if sib.name == "div" and "heading-h3" in (sib.get("class") or []):
                break
            group.append(sib)
        groups.append(group)
    return groups


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        for group in _iter_song_groups(soup):
            rank_div = group[0]
            m_rank = _RANK_RE.match(normalize_whitespace(rank_div.get_text()))
            if not m_rank:
                continue
            rank = int(m_rank.group(1))

            h2 = next((tag for tag in group[1:] if tag.name == "h2"), None)
            if h2 is None:
                continue
            heading = normalize_whitespace(h2.get_text(" ", strip=True))
            m = _PITCHFORK_HEADING_RE.match(heading)
            if not m:
                raise ValueError(f"Cannot parse Pitchfork heading: {heading!r}")
            artist, title, featuring = clean_artist_and_title(m.group(1), m.group(2))

            h2_idx = group.index(h2)
            block_nodes: list[Tag] = []
            listen_nodes: list[Tag] = []
            paragraphs: list[str] = []
            for sib in group[h2_idx + 1 :]:
                if sib.name == "hr":
                    break
                data_click = str(sib.get("data-event-click") or "")
                if "CNEInterludeEmbed" in data_click or "GenericCallout" in str(
                    sib.get("data-testid") or ""
                ):
                    continue
                block_nodes.append(sib)
                if sib.name == "p":
                    txt = normalize_whitespace(sib.get_text(" ", strip=True))
                    if not txt:
                        continue
                    if _LISTEN_PREFIX_RE.match(txt):
                        listen_nodes.append(sib)
                    else:
                        paragraphs.append(txt)

            # Prefer explicit `Listen:` links over inline prose hyperlinks in the review.
            scraped_media = extract_media_from_nodes(listen_nodes)
            for key, val in extract_media_from_nodes(block_nodes).items():
                scraped_media.setdefault(key, val)

            anchor_id = h2.get("id") or rank_div.get("id")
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
                    scraped_media=scraped_media,
                )
            )
    entries.sort(key=lambda e: e.rank or 0)
    return entries
