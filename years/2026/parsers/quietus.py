"""BeautifulSoup parser for The Quietus — Tracks of the Year 2026 (100 ranked across 5 pages)."""

from __future__ import annotations

import html as html_lib
import re

from bs4 import BeautifulSoup, NavigableString, Tag

from consensus_songs.html_utils import (
    build_review_url,
    clean_artist_and_title,
    extract_bandcamp_url,
    extract_media_from_nodes,
    normalize_whitespace,
)
from consensus_songs.schema import ParsedEntry

SOURCE = "The Quietus"

_RANK_RE = re.compile(r"^(\d+)")
_BANDCAMP_TRACK_TEXT_RE = re.compile(
    r"https?://[a-z0-9-]+\.bandcamp\.com/track/[a-z0-9_-]+",
    re.IGNORECASE,
)


def _extract_raw_artist(h2: Tag) -> str:
    """Extract artist text from `h2` prior to `<em>`, preserving multi-artist commas."""
    container = h2.find("span", recursive=False) or h2
    parts: list[str] = []
    for child in container.children:
        if isinstance(child, Tag):
            if child.name == "em":
                break
            if child.name == "span" and "label" in (child.get("class") or []):
                break
            txt = normalize_whitespace(child.get_text(" ", strip=True))
            if txt:
                parts.append(txt)
        elif isinstance(child, NavigableString):
            txt = str(child)
            if txt.strip():
                parts.append(txt)
            elif parts and txt:
                parts.append(" ")

    joined = normalize_whitespace("".join(parts))
    return re.sub(r"\s+,", ",", joined).strip(" ,")


def _extract_entry_media(inner_block: Tag) -> dict[str, str]:
    """Extract embed media from `acf__innerblocks` without scanning prose `<p>` links."""
    embed_nodes: list[Tag] = []
    for child in inner_block.children:
        if not isinstance(child, Tag):
            continue
        if "chart-entry-header" in (child.get("class") or []):
            continue
        if child.name == "p":
            embed_nodes.extend(child.find_all(["iframe", "lite-youtube"]))
            embed_nodes.extend(child.select(".flying-press-youtube"))
        else:
            embed_nodes.append(child)

    media = extract_media_from_nodes(embed_nodes)

    # Bandcamp embeds carry a fallback `<a href="...">` inside escaped iframe text;
    # keep `/track/` links and let `extract_bandcamp_url` reject `/album/` URLs.
    if "bandcamp" not in media:
        for node in embed_nodes:
            iframes = [node] if node.name == "iframe" else node.find_all("iframe")
            for iframe in iframes:
                fallback_html = html_lib.unescape(iframe.get_text() or "")
                m = _BANDCAMP_TRACK_TEXT_RE.search(fallback_html)
                if m:
                    bc_url = extract_bandcamp_url(m.group(0))
                    if bc_url:
                        media["bandcamp"] = bc_url
                        break
            if "bandcamp" in media:
                break

    return media


def parse(html_pages: list[tuple[str, str]]) -> list[ParsedEntry]:
    entries: list[ParsedEntry] = []
    for page_url, html in html_pages:
        soup = BeautifulSoup(html, "lxml")
        for container in soup.select("div.wp-block-tqblock-chart-entry"):
            rank_span = container.find("span", class_="number")
            h2 = container.find("h2")
            if rank_span is None or h2 is None:
                continue

            m_rank = _RANK_RE.match(normalize_whitespace(rank_span.get_text()))
            if not m_rank:
                continue
            rank = int(m_rank.group(1))

            name_em = h2.find("em")
            raw_artist = _extract_raw_artist(h2)
            if name_em is None or not raw_artist:
                raise ValueError(
                    f"Missing artist/title tags in The Quietus rank {rank}: {h2.get_text(' ', strip=True)!r}"
                )
            raw_title = normalize_whitespace(name_em.get_text(" ", strip=True))
            artist, title, featuring = clean_artist_and_title(raw_artist, raw_title)

            inner_block = container.find("div", class_="acf__innerblocks")
            paragraphs: list[str] = []
            scraped_media: dict[str, str] = {}
            if inner_block is not None:
                for p in inner_block.find_all("p"):
                    if p.find("iframe") is not None:
                        continue
                    txt = normalize_whitespace(p.get_text())
                    if txt:
                        paragraphs.append(txt)
                scraped_media = _extract_entry_media(inner_block)

            anchor_id = container.get("id") or h2.get("id")
            if not isinstance(anchor_id, str) or anchor_id == "steady_newsletter_signup_embed":
                anchor_id = None

            entries.append(
                ParsedEntry(
                    source=SOURCE,
                    rank=rank,
                    artist=artist,
                    title=title,
                    featuring=featuring,
                    review_text=" ".join(paragraphs) or None,
                    review_url=build_review_url(page_url, anchor_id),
                    scraped_media=scraped_media,
                )
            )

    entries.sort(key=lambda e: e.rank or 0)
    return entries
