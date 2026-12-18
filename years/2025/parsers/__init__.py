"""2025 per-publication BeautifulSoup HTML parsers and registry."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pandas as pd

from consensus_songs.schema import ParsedEntry

from . import (
    ap,
    billboard,
    buzzfeed,
    complex,
    consequence,
    crack,
    dazed,
    elle,
    ew,
    fader,
    gorilla_vs_bear,
    guardian,
    independent,
    latimes,
    nme,
    npr,
    nytimes,
    paste,
    pitchfork,
    quietus,
    rolling_stone,
    rough_trade,
    slant,
    stereogum,
    usa_today,
    variety,
    vulture,
)

ParserFunc = Callable[[list[tuple[str, str]]], list[ParsedEntry]]

_MODULES = (
    ap,
    billboard,
    buzzfeed,
    complex,
    consequence,
    crack,
    dazed,
    elle,
    ew,
    fader,
    gorilla_vs_bear,
    guardian,
    independent,
    latimes,
    nme,
    paste,
    pitchfork,
    quietus,
    rolling_stone,
    rough_trade,
    slant,
    stereogum,
    usa_today,
    variety,
    vulture,
)

PARSERS: dict[str, ParserFunc] = {
    **{mod.SOURCE: mod.parse for mod in _MODULES},
    **nytimes.PARSERS,
    **npr.PARSERS,
}

YEAR_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SCRAPES_DIR = YEAR_DIR / "scrapes"


def parse_source(
    source: str,
    websites: list[dict[str, str]],
    scrapes_dir: Path = DEFAULT_SCRAPES_DIR,
) -> list[ParsedEntry]:
    """Load saved outerHTML file(s) for `source` and parse into `ParsedEntry` records."""
    if source not in PARSERS:
        raise KeyError(f"No 2025 parser registered for source {source!r}")
    source_pages = [ws for ws in websites if ws["source"] == source]
    if not source_pages:
        raise ValueError(f"No WEBSITES entries found for source {source!r}")

    html_pages: list[tuple[str, str]] = []
    for ws in source_pages:
        filepath = scrapes_dir / ws["filename"]
        html_pages.append((ws["url"], filepath.read_text(encoding="utf-8", errors="replace")))
    return PARSERS[source](html_pages)


def parse_all_sources(
    websites: list[dict[str, str]],
    scrapes_dir: Path = DEFAULT_SCRAPES_DIR,
) -> dict[str, list[ParsedEntry]]:
    """Parse every registered 2025 publication in `WEBSITES` order."""
    seen_sources: list[str] = []
    for ws in websites:
        if ws["source"] not in seen_sources:
            seen_sources.append(ws["source"])
    return {src: parse_source(src, websites, scrapes_dir=scrapes_dir) for src in seen_sources}


def entries_to_dataframe(
    entries: list[ParsedEntry],
    shadow_ranks: dict[str, float] | None = None,
) -> pd.DataFrame:
    """Convert a list of `ParsedEntry` objects into a flat pandas DataFrame."""
    shadows = shadow_ranks or {}
    rows: list[dict[str, object]] = []
    for entry in entries:
        uses_shadow = entry.rank is None
        effective_rank: float | None = (
            float(entry.rank) if entry.rank is not None else shadows.get(entry.source)
        )
        rows.append(
            {
                "source": entry.source,
                "rank": entry.rank,
                "effective_rank": effective_rank,
                "uses_shadow_rank": uses_shadow,
                "artist": entry.artist,
                "title": entry.title,
                "featuring": entry.featuring,
                "review_text": entry.review_text,
                "review_url": entry.review_url,
                "spotify_id": entry.scraped_media.get("spotify"),
                "youtube_id": entry.scraped_media.get("youtube"),
                "apple_music_url": entry.scraped_media.get("apple_music"),
                "bandcamp_url": entry.scraped_media.get("bandcamp"),
                "soundcloud_url": entry.scraped_media.get("soundcloud"),
            }
        )
    df = pd.DataFrame(rows)
    if not df.empty:
        non_null = df["rank"].dropna()
        if not non_null.empty and all(float(v).is_integer() for v in non_null):
            df["rank"] = df["rank"].astype("Int64")
        else:
            df["rank"] = pd.to_numeric(df["rank"], errors="coerce").astype("Float64")
    return df
