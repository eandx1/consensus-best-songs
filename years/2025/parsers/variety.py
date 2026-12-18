"""BeautifulSoup parser for Variety — The Best Songs of 2025 (61 unranked PMC gallery)."""

from __future__ import annotations

import re

from bs4 import BeautifulSoup, Tag

from consensus_songs.html_utils import (
    build_review_url,
    clean_artist_and_title,
    extract_media_from_nodes,
    extract_pmc_gallery_urls,
    normalize_whitespace,
)
from consensus_songs.schema import ParsedEntry

SOURCE = "Variety"

# Split Variety's `Artist, ‘Title’` heading at the comma immediately preceding the opening quote,
# preserving commas inside multi-artist credits (e.g. `Huntr/X, Ejae, Audrey Nuna, ...`).
# Include `’` for CMS smart-quote typos such as `Sombr, ’12 to 12′`.
_HEADING_SPLIT_RE = re.compile(r",\s*(?=[“\"‘’'])")

# Split genuine multi-song headings only on a slash flanked by closing and opening quotation marks.
_DUAL_SONG_SPLIT_RE = re.compile(r"(?<=[”\"’'′])\s*/\s*(?=[“\"‘’'])")

# Strip Variety's trailing critic byline (`— Chris Willman`, `— Steven J. Horowitz`, `— Shafer`)
# at the end of a blurb so quote extraction stays purely focused on critical prose.
_TRAILING_BYLINE_RE = re.compile(
    r"(?<=[.!?…)”\"’'])\s*—\s*[A-Z][A-Za-z.]+(?:\s+[A-Z][A-Za-z.]+){0,3}\s*$"
)

_TITLE_CORRECTIONS: dict[tuple[str, str], str] = {
    ("marina", "C—issimo"): "CUNTISSIMO",
}


def _normalize_quoted_part(raw_part: str) -> str:
    """Normalize CMS smart-quote/prime typos (e.g. `’12 to 12′`) so outer quotes unwrap."""
    cleaned = raw_part.strip()
    if len(cleaned) >= 2 and cleaned.startswith("’") and cleaned.endswith(("’", "'", "′")):
        cleaned = f"‘{cleaned[1:]}"
    if len(cleaned) >= 2 and cleaned.endswith("′") and cleaned[0] in ("‘", "'", "’"):
        cleaned = f"{cleaned[:-1]}’"
    return cleaned


def _extract_embed_nodes(container: Tag) -> list[Tag]:
    """Return top-level media embed containers, ignoring inline prose hyperlinks in `<p>`."""
    return [
        el
        for el in container.select("figure, iframe, lite-youtube")
        if el.find_parent("p") is None and el.find_parent("figure") is None
    ]


def _match_single_embed_to_title(embed_nodes: list[Tag], title: str) -> dict[str, str]:
    """Match an embed node to a specific split song title via metadata attributes/captions."""
    norm_title = normalize_whitespace(title).casefold()
    if not norm_title:
        return {}
    for node in embed_nodes:
        haystack_parts = [node.get_text(" ", strip=True)]
        for el in [node, *node.find_all(True)]:
            for attr in ("title", "alt", "aria-label", "src", "href"):
                val = el.get(attr)
                if isinstance(val, str) and val:
                    haystack_parts.append(val)
        haystack = normalize_whitespace(" ".join(haystack_parts)).casefold()
        if norm_title in haystack:
            return extract_media_from_nodes([node])
    return {}


def _extract_review_text(desc_container: Tag) -> str | None:
    """Extract paragraph prose from a Variety slide description, stripping trailing bylines."""
    paragraphs: list[str] = []
    for p in desc_container.find_all("p"):
        for br in p.find_all("br"):
            br.replace_with(" ")
        txt = normalize_whitespace(p.get_text())
        if txt:
            paragraphs.append(txt)
    joined = " ".join(paragraphs)
    if not joined:
        return None
    cleaned = _TRAILING_BYLINE_RE.sub("", joined).strip()
    return cleaned or None


def _resolve_slide_position(article: Tag, fallback_pos: int) -> int:
    """Read `data-slide-position-display` from the parent PMC slide wrapper if present."""
    parent = article.parent
    if isinstance(parent, Tag):
        raw_pos = parent.get("data-slide-position-display")
        if isinstance(raw_pos, str) and raw_pos.strip().isdigit():
            return int(raw_pos.strip())
    return fallback_pos


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        pmc_urls = extract_pmc_gallery_urls(html, fallback_base_url=page_url)
        soup = BeautifulSoup(html, "lxml")

        for slide_idx, article in enumerate(
            soup.select("article.c-gallery-vertical-featured-image"), start=1
        ):
            title_el = article.select_one("h2.c-gallery-vertical-featured-image__title")
            if title_el is None:
                continue

            heading = normalize_whitespace(title_el.get_text(" ", strip=True))
            parts = _HEADING_SPLIT_RE.split(heading, maxsplit=1)
            if len(parts) != 2:
                raise ValueError(f"Cannot split Variety heading: {heading!r}")
            raw_artist, raw_title = parts[0].strip(), parts[1].strip()

            desc_container = (
                article.select_one("div.c-gallery-vertical-featured-image__description")
                or article
            )
            review_text = _extract_review_text(desc_container)
            embed_nodes = _extract_embed_nodes(desc_container)

            slide_pos = _resolve_slide_position(article, slide_idx)
            parent = article.parent if isinstance(article.parent, Tag) else None
            anchor_id = (
                article.get("id")
                or title_el.get("id")
                or (parent.get("id") if parent is not None else None)
            )
            review_url = pmc_urls.get(slide_pos) or build_review_url(
                page_url, anchor_id if isinstance(anchor_id, str) else None
            )

            song_parts = [
                _normalize_quoted_part(p)
                for p in _DUAL_SONG_SPLIT_RE.split(raw_title)
                if p.strip()
            ]
            for song_idx, song_part in enumerate(song_parts):
                artist, title, featuring = clean_artist_and_title(raw_artist, song_part)
                title = _TITLE_CORRECTIONS.get((artist.casefold(), title), title)

                if len(song_parts) == 1:
                    scraped_media = extract_media_from_nodes(embed_nodes)
                elif len(embed_nodes) == len(song_parts):
                    scraped_media = extract_media_from_nodes([embed_nodes[song_idx]])
                else:
                    scraped_media = _match_single_embed_to_title(embed_nodes, title)

                entries.append(
                    ParsedEntry(
                        source=SOURCE,
                        rank=None,
                        artist=artist,
                        title=title,
                        featuring=featuring,
                        review_text=review_text,
                        review_url=review_url,
                        scraped_media=scraped_media,
                    )
                )
    return entries
