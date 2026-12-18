"""BeautifulSoup parser for The Independent — Best songs of 2025 (10 unranked)."""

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

SOURCE = "The Independent"

# Independent headings format: Chappell Roan – “The Subway”
_INDEPENDENT_HEADING_RE = re.compile(r"^(.+?)\s+[–—-]\s+([“\"‘'].+)$")
_SENTENCE_END_RE = re.compile(r"[.!?\"”’)]$")
_HONOURABLE_MENTIONS_RE = re.compile(r"^honour?able\s+mentions?:", re.IGNORECASE)


def _extract_review_paragraph(p: Tag) -> str:
    """Extract paragraph prose while stripping trailing `<em>Critic Name</em>` sign-offs."""
    children = [
        child
        for child in p.children
        if isinstance(child, Tag) or str(child).strip()
    ]
    if (
        len(children) >= 2
        and isinstance(children[-1], Tag)
        and children[-1].name == "em"
        and children[-1].find("a") is None
    ):
        trailing_em_text = normalize_whitespace(children[-1].get_text())
        preceding_text = normalize_whitespace(
            "".join(
                c.get_text() if isinstance(c, Tag) else str(c)
                for c in children[:-1]
            )
        )
        if (
            trailing_em_text
            and len(trailing_em_text) <= 40
            and len(trailing_em_text.split()) <= 5
            and _SENTENCE_END_RE.search(preceding_text)
        ):
            return preceding_text
    return normalize_whitespace(p.get_text(" ", strip=True))


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        body = (
            soup.find("div", id="main")
            or soup.find("article", id="articleContent")
            or soup
        )

        for h2 in body.find_all("h2"):
            heading = normalize_whitespace(h2.get_text(" ", strip=True))
            m = _INDEPENDENT_HEADING_RE.match(heading)
            if not m:
                continue

            raw_artist, raw_title = m.group(1), m.group(2)
            artist, title, featuring = clean_artist_and_title(raw_artist, raw_title)

            parent = h2.parent
            if (
                isinstance(parent, Tag)
                and parent is not body
                and parent.name == "div"
                and len(parent.find_all("h2")) == 1
                and parent.find("p") is None
            ):
                start_node: Tag = parent
            else:
                start_node = h2

            paragraphs: list[str] = []
            media_nodes: list[Tag] = []
            for sib in start_node.next_siblings:
                if not isinstance(sib, Tag):
                    continue
                if sib.name == "h2" or (sib.name == "div" and sib.find("h2") is not None):
                    break

                sib_id = sib.get("id")
                if isinstance(sib_id, str) and (
                    sib_id.startswith("taboola-")
                    or sib_id.startswith("mos-")
                    or sib_id == "article-im-prompt"
                ):
                    continue

                if sib.name == "p":
                    txt = _extract_review_paragraph(sib)
                    if txt and not _HONOURABLE_MENTIONS_RE.match(txt):
                        paragraphs.append(txt)
                    media_nodes.extend(sib.find_all(["iframe", "lite-youtube"]))
                else:
                    media_nodes.append(sib)
                    if sib.name != "figure" and sib.find("figure") is None:
                        for p in sib.find_all("p"):
                            if p.find_parent("figcaption") is not None:
                                continue
                            txt = _extract_review_paragraph(p)
                            if txt and not _HONOURABLE_MENTIONS_RE.match(txt):
                                paragraphs.append(txt)

            anchor_id = h2.get("id") or (
                start_node.get("id") if start_node is not body else None
            )
            entries.append(
                ParsedEntry(
                    source=SOURCE,
                    rank=None,
                    artist=artist,
                    title=title,
                    featuring=featuring,
                    review_text=" ".join(paragraphs) or None,
                    review_url=build_review_url(
                        page_url, anchor_id if isinstance(anchor_id, str) else None
                    ),
                    scraped_media=extract_media_from_nodes(media_nodes),
                )
            )
    return entries
