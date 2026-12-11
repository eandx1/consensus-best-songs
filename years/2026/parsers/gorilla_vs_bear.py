"""BeautifulSoup parser for Gorilla vs. Bear — Gorilla vs. Bear's Songs of 2026 (40 ranked).

Scopes strictly to the Songs post (`article#post-388174`) and ignores the Albums post loaded below.
"""

from __future__ import annotations

import re

from bs4 import BeautifulSoup, NavigableString, Tag

from consensus_songs.html_utils import (
    build_review_url,
    classify_media_url,
    clean_artist_and_title,
    normalize_whitespace,
)
from consensus_songs.schema import ParsedEntry

SOURCE = "Gorilla vs. Bear"

# Matches lines like: `40 LANCER | Nobody` or `10 BURIAL | Shy Occult ( editor's note : too soon? )`
_GVSB_LINE_RE = re.compile(r"^0*(\d{1,2})[\.\)]?\s+(.+?)\s*\|\s*(.+)$")
_EDITORS_NOTE_RE = re.compile(r"\s*\(\s*editor['’]s note\s*:.*?\)\s*$", re.IGNORECASE)


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        # Scope strictly to the primary Songs article so the infinite-scroll Albums article is excluded
        songs_article = soup.find(
            "article",
            attrs={"data-location": re.compile(r"songs-of-2026", re.IGNORECASE)},
        ) or soup.find("article")
        if songs_article is None:
            raise ValueError("Could not locate Gorilla vs. Bear songs <article>")

        target_p: Tag | None = None
        for p in songs_article.find_all("p"):
            txt = normalize_whitespace(p.get_text(" ", strip=True))
            if re.match(r"^40\s+.+\|", txt) and "01 " in txt:
                target_p = p
                break
        if target_p is None:
            raise ValueError("Could not locate 40..01 song list paragraph in Gorilla vs. Bear")

        # Group child nodes between `<br>` tags so each ranked line retains its `<a>` link
        lines_nodes: list[list[Tag | NavigableString]] = [[]]
        for child in target_p.children:
            if isinstance(child, Tag) and child.name == "br":
                lines_nodes.append([])
            else:
                lines_nodes[-1].append(child)

        for chunk in lines_nodes:
            line_text = normalize_whitespace(
                " ".join(
                    c.get_text(" ", strip=True) if isinstance(c, Tag) else str(c)
                    for c in chunk
                )
            )
            if not line_text or line_text.startswith("["):
                continue
            m = _GVSB_LINE_RE.match(line_text)
            if not m:
                continue
            rank = int(m.group(1))
            raw_artist = m.group(2)
            raw_title = _EDITORS_NOTE_RE.sub("", m.group(3)).strip()
            artist, title, featuring = clean_artist_and_title(raw_artist, raw_title)

            media: dict[str, str] = {}
            for node in chunk:
                if isinstance(node, Tag):
                    anchors = [node] if node.name == "a" else node.find_all("a")
                    for a in anchors:
                        href = a.get("href")
                        if isinstance(href, str):
                            classified = classify_media_url(href)
                            if classified and classified[0] not in media:
                                media[classified[0]] = classified[1]

            entries.append(
                ParsedEntry(
                    source=SOURCE,
                    rank=rank,
                    artist=artist,
                    title=title,
                    featuring=featuring,
                    review_text=None,
                    review_url=build_review_url(page_url),
                    scraped_media=media,
                )
            )

    entries.sort(key=lambda e: e.rank or 0)
    return entries
