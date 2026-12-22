"""BeautifulSoup parser for POW Magazine — The 50 Best Rap Singles of 2026 (50 ranked)."""

from __future__ import annotations

import json
import re

from bs4 import BeautifulSoup, Tag

from consensus_songs.html_utils import (
    build_review_url,
    clean_artist_and_title,
    extract_media_from_nodes,
    normalize_whitespace,
)
from consensus_songs.schema import ParsedEntry

SOURCE = "POW Magazine"

# Headings follow Substack countdown format:
#   `50. Afroman, “Randy Walters Is a Son of a Bitch”`
#   `48. Rio Da Yung OG, Dc2trill & RMC Mike, “CANT GO UNDER”`
#   `43. Ovrkast., “Knock” f/ MAVI & Samara Cyn`
#   `39. Fatt Smaxk, “Smaxk Or Die (Remix)” f/ Playboi Carti`
_POW_HEADING_RE = re.compile(
    r"^(\d+)\.\s+(.+?),\s+([“\"‘'].+[”\"’'])(?:\s+(?:f/|feat\.?|ft\.?|featuring)\s+(.+))?$",
    re.IGNORECASE,
)

# Strip POW's trailing uppercase critic sign-off (`— NITISH PAHWA`, `— LIAM INSCOE-JONES`,
# `— SUN-UI YUM`) at the end of each blurb so quote extraction stays focused on critical prose.
_TRAILING_BYLINE_RE = re.compile(
    r"\s*[—–-]\s*[A-Z][A-Z0-9.'’-]+(?:\s+[A-Z][A-Z0-9.'’-]+){0,4}\s*$"
)


def _is_entry_heading(tag: Tag) -> bool:
    if tag.name != "h4":
        return False
    classes = tag.get("class") or []
    if "header-anchor-post" in classes:
        return True
    return bool(_POW_HEADING_RE.match(normalize_whitespace(tag.get_text(" ", strip=True))))


def _extract_embed_media(embed_nodes: list[Tag]) -> dict[str, str]:
    media = extract_media_from_nodes(embed_nodes)
    if "youtube" not in media:
        for node in embed_nodes:
            raw_attrs = node.get("data-attrs")
            if isinstance(raw_attrs, str) and "videoId" in raw_attrs:
                try:
                    parsed = json.loads(raw_attrs)
                except ValueError:
                    continue
                vid = parsed.get("videoId") if isinstance(parsed, dict) else None
                if isinstance(vid, str) and len(vid.strip()) == 11:
                    media["youtube"] = vid.strip()
                    break
    return media


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        scope = soup.select_one("div.body.markup") or soup.find("article") or soup

        for h4 in scope.find_all("h4"):
            if not _is_entry_heading(h4):
                continue
            heading_text = normalize_whitespace(h4.get_text(" ", strip=True))
            m = _POW_HEADING_RE.match(heading_text)
            if not m:
                continue

            rank = int(m.group(1))
            raw_artist, raw_title, raw_trailing_feat = m.group(2), m.group(3), m.group(4)
            artist, title, featuring = clean_artist_and_title(raw_artist, raw_title)
            if raw_trailing_feat:
                extra_feat = normalize_whitespace(raw_trailing_feat)
                if extra_feat:
                    if featuring and extra_feat.casefold() not in featuring.casefold():
                        featuring = f"{featuring}, {extra_feat}"
                    elif not featuring:
                        featuring = extra_feat

            anchor_tag = h4.find(class_="header-anchor") or h4.find(id=True)
            anchor_id = h4.get("id") or (anchor_tag.get("id") if isinstance(anchor_tag, Tag) else None)

            paragraphs: list[str] = []
            embed_nodes: list[Tag] = []
            cur = h4.next_sibling
            while cur is not None:
                if isinstance(cur, Tag):
                    if _is_entry_heading(cur):
                        break
                    classes = cur.get("class") or []
                    comp_name = cur.get("data-component-name") or ""
                    if comp_name == "DigestPostEmbed" or any(
                        str(c).startswith("digestPostEmbed") for c in classes
                    ):
                        cur = cur.next_sibling
                        continue
                    if cur.name == "p":
                        for br in cur.find_all("br"):
                            br.replace_with(" ")
                        txt = normalize_whitespace(cur.get_text())
                        if txt:
                            paragraphs.append(txt)
                    elif cur.name in ("div", "figure", "iframe", "lite-youtube"):
                        if "playlist" not in classes:
                            embed_nodes.append(cur)
                cur = cur.next_sibling

            if paragraphs:
                cleaned_last = _TRAILING_BYLINE_RE.sub("", paragraphs[-1]).strip()
                if cleaned_last:
                    paragraphs[-1] = cleaned_last
                else:
                    paragraphs.pop()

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
                    scraped_media=_extract_embed_media(embed_nodes),
                )
            )

    entries.sort(key=lambda e: e.rank or 0)
    return entries
