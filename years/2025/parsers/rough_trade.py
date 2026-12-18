"""BeautifulSoup parser for Rough Trade — The Best Songs of 2025 (63 unranked)."""

from __future__ import annotations

import re

from bs4 import BeautifulSoup, Tag

from consensus_songs.html_utils import (
    build_review_url,
    clean_artist_and_title,
    extract_media_from_nodes,
    normalize_whitespace,
    split_br_lines,
)
from consensus_songs.schema import ParsedEntry

SOURCE = "Rough Trade"

_SKIP_HEADINGS = frozenset({'"oooooh, this feels illegal."', "further reading"})

_ARTIST_TYPO_FIXES: dict[str, str] = {
    "Saiming, styllunkown": "Saiming, styllunknown",
}

_STAFF_CREDIT_RE = re.compile(
    r"^[A-Z][A-Za-z\s&.'-]{0,35},\s*(?:Rough Trade|Denmark Street|Bristol|Liverpool|Nottingham|East|West|NYC|Berlin)\b",
    re.IGNORECASE,
)


def _is_product_promo_paragraph(tag: Tag) -> bool:
    """Return True for standalone Rough Trade product-buy callout paragraphs (never artist headings)."""
    anchors = tag.find_all("a", href=True)
    if len(anchors) != 1:
        return False
    href = str(anchors[0]["href"])
    if "roughtrade.com/product/" not in href:
        return False
    return normalize_whitespace(tag.get_text(" ", strip=True)) == normalize_whitespace(
        anchors[0].get_text(" ", strip=True)
    )


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        content = soup.select_one("div.post-content") or soup.select_one("div.s-entry-content") or soup
        for h2 in content.find_all("h2"):
            raw_title = normalize_whitespace(h2.get_text(" ", strip=True))
            if not raw_title:
                continue
            lowered = raw_title.lower()
            if lowered == "further reading":
                break
            if lowered in _SKIP_HEADINGS:
                continue

            block_nodes: list[Tag] = []
            paragraphs: list[Tag] = []
            for sib in h2.next_siblings:
                if not isinstance(sib, Tag):
                    continue
                if sib.name == "h2":
                    break
                block_nodes.append(sib)
                if sib.name == "p" and normalize_whitespace(sib.get_text(" ", strip=True)):
                    paragraphs.append(sib)

            if not paragraphs:
                continue

            first_p = paragraphs[0]
            artist_strong = first_p.find("strong")
            first_lines = split_br_lines(first_p)
            if artist_strong is not None:
                raw_artist = normalize_whitespace(artist_strong.get_text(" ", strip=True))
                # If the first `<p>` also contains a `<br>` followed by the review blurb, keep lines[1:]
                extra_first_lines = first_lines[1:] if len(first_lines) > 1 else []
            else:
                raw_artist = first_lines[0]
                extra_first_lines = first_lines[1:]

            raw_artist = _ARTIST_TYPO_FIXES.get(raw_artist, raw_artist)

            review_lines: list[str] = list(extra_first_lines)
            for p in paragraphs[1:]:
                if _is_product_promo_paragraph(p):
                    continue
                for ln in split_br_lines(p):
                    if _STAFF_CREDIT_RE.match(ln):
                        continue
                    review_lines.append(ln)

            artist, title, featuring = clean_artist_and_title(raw_artist, raw_title)
            anchor_id = h2.get("id")
            entries.append(
                ParsedEntry(
                    source=SOURCE,
                    rank=None,
                    artist=artist,
                    title=title,
                    featuring=featuring,
                    review_text=" ".join(review_lines) or None,
                    review_url=build_review_url(
                        page_url, anchor_id if isinstance(anchor_id, str) else None
                    ),
                    scraped_media=extract_media_from_nodes(block_nodes),
                )
            )
    return entries
