"""BeautifulSoup parsers for NPR — Top 25 and Top 125 (excluding Top 25) Best Songs of 2025."""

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

_PAREN_FEAT_LINE_RE = re.compile(
    r"^\(\s*(?:feat\.?|ft\.?|featuring)\s+(.+?)\s*\)$",
    re.IGNORECASE,
)
_PAREN_SUBTITLE_RE = re.compile(r"^\([^)]+\)$")


def _is_footer_boilerplate(txt: str) -> bool:
    lower = txt.lower()
    return (
        lower.startswith("listen to all of our ")
        or lower.startswith("graphic illustration by ")
    )


def _split_hr_segments(story: Tag) -> list[list[Tag]]:
    """Split NPR's `#storytext` children on `<div class="hr">` dividers.

    In NPR's 2025 Top 25 layout, each song's YouTube video (`div.bucketwrap.video`)
    appears immediately after the preceding song's `<div class="hr">` and before
    the song's `<h2 class="edTag">` heading. Splitting on `div.hr` keeps each
    video with the song it actually belongs to.
    """
    segments: list[list[Tag]] = [[]]
    for child in story.children:
        if not isinstance(child, Tag):
            continue
        if child.name == "div" and "hr" in (child.get("class") or []):
            segments.append([])
        else:
            segments[-1].append(child)
    return segments


def _parse_npr_page(page_url: str, html: str, source_name: str) -> list[ParsedEntry]:
    soup = BeautifulSoup(html, "lxml")
    story = soup.select_one("div#storytext") or soup
    segments = _split_hr_segments(story)

    entries: list[ParsedEntry] = []
    for seg in segments:
        h2 = next(
            (node for node in seg if node.name == "h2" and "edTag" in (node.get("class") or [])),
            None,
        )
        if h2 is None:
            continue

        raw_artist = normalize_whitespace(h2.get_text(" ", strip=True))
        h2_idx = seg.index(h2)
        after_h2 = seg[h2_idx + 1 :]

        p_texts: list[str] = []
        for node in after_h2:
            if node.name == "p":
                txt = normalize_whitespace(node.get_text(" ", strip=True))
                if txt and not _is_footer_boilerplate(txt):
                    p_texts.append(txt)

        if not p_texts:
            raise ValueError(f"Missing song title/review paragraphs for NPR artist {raw_artist!r}")

        line_feat: str | None = None
        first_p = p_texts[0]
        m_feat = _PAREN_FEAT_LINE_RE.match(first_p)
        if m_feat:
            line_feat = normalize_whitespace(m_feat.group(1))
            raw_title = p_texts[1]
            review_paragraphs = p_texts[2:]
        elif _PAREN_SUBTITLE_RE.match(first_p) and len(p_texts) >= 2:
            # Handles group member subtitle lines such as `(Sarah Jarosz, Aoife O'Donovan and Sara Watkins)`.
            raw_title = p_texts[1]
            review_paragraphs = p_texts[2:]
        else:
            raw_title = first_p
            review_paragraphs = p_texts[1:]

        artist, title, base_feat = clean_artist_and_title(raw_artist, raw_title)

        # Combine any separate `(feat. ...)` paragraph with inline featuring credits without duplicates.
        feat_parts: list[str] = []
        seen_feat: set[str] = set()
        for feat in (base_feat, line_feat):
            if feat and feat.lower() not in seen_feat:
                seen_feat.add(feat.lower())
                feat_parts.append(feat)
        featuring = ", ".join(feat_parts) if feat_parts else None

        # Fix NPR 2025 editorial inconsistencies between the Top 25 and Top 125 pages.
        if artist == "Madison McFerrin" and title == "Never Felt Better":
            title = "Ain't It Nice"
        if artist == "Nourished By Time":
            artist = "Nourished by Time"

        anchor_id = h2.get("id")
        entries.append(
            ParsedEntry(
                source=source_name,
                rank=None,
                artist=artist,
                title=title,
                featuring=featuring,
                review_text=" ".join(review_paragraphs) or None,
                review_url=build_review_url(
                    page_url, anchor_id if isinstance(anchor_id, str) else None
                ),
                scraped_media=extract_media_from_nodes(seg),
            )
        )

    return entries


def _match_key(entry: ParsedEntry) -> tuple[str, str]:
    return (
        normalize_whitespace(entry.title).casefold(),
        normalize_whitespace(entry.artist).casefold(),
    )


def parse_top_25(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    """Parse NPR Music's unranked 25 Best Songs of 2025 shortlist."""
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        entries.extend(_parse_npr_page(page_url, html, "NPR Top 25"))
    return entries


def parse_top_125(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    """Parse NPR Music's 125 Best Songs of 2025 and subtract the Top 25 shortlist."""
    if len(html_pages) < 2:
        raise ValueError("NPR Top 125 requires [page_125, page_25] HTML pages")

    url_125, html_125 = html_pages[0]
    url_25, html_25 = html_pages[1]

    all_125 = _parse_npr_page(url_125, html_125, "NPR Top 125")
    top_25 = _parse_npr_page(url_25, html_25, "NPR Top 25")

    top_keys = {_match_key(entry) for entry in top_25}
    if len(top_keys) != len(top_25):
        raise ValueError(f"Duplicate keys in NPR Top 25: {len(top_keys)} != {len(top_25)}")

    remaining = [entry for entry in all_125 if _match_key(entry) not in top_keys]
    excluded = len(all_125) - len(remaining)
    if excluded != len(top_25):
        raise ValueError(
            f"Expected to exclude {len(top_25)} NPR Top 25 tracks from Top 125, excluded {excluded}"
        )
    return remaining


PARSERS = {
    "NPR Top 25": parse_top_25,
    "NPR Top 125": parse_top_125,
}
