"""Reference single-curve ranking engine and frontend data.json exporter.

Maintains strict 1:1 numerical and tie-breaking parity with ``site/js/ranking.js`` (and ``site/js/utils.js``):
- Purely additive per-citation scoring: ``Score(i) = sum_s w_s * W(r_{i,s}; C)``
- Continuous Zipf–Mandelbrot single-curve decay ``W(r; C)`` for ``C in [0, 100]`` normalized so
  ``W(1; C) = 1.0``:
  ``W(r; C) = ((1 + K) / (r + K)) ** P``, with ``K = 64 * (1 - C / 100) ** 4`` and
  ``P = 1 + 2 * (C / 100) ** 6``:
  - ``C = 0`` (Left Overdrive): ``K = 64, P = 1.00`` (deep-breadth consensus; ``#50 ≈ 57%``, ``#100 ≈ 40%``).
  - ``C = 25`` (Default Consensus snap mark): ``K = 20.25, P ≈ 1.00`` (``#2 ≈ 96%``, ``#10 ≈ 70%``, ``#50 ≈ 30%``).
  - ``C = 50`` (Balanced Midpoint): ``K = 4.00, P ≈ 1.03`` (``#2 ≈ 83%``, ``#5 ≈ 55%``, ``#10 ≈ 35%``).
  - ``C = 75`` (Conviction snap mark): ``K = 0.25, P ≈ 1.36`` (``#2 ≈ 45%``, ``#5 ≈ 14%``, ``#10 ≈ 5.8%``).
  - ``C = 100`` (Right Overdrive): ``K = 0, P = 3.00`` (pure ``1 / r^3`` ``#1`` obsession; ``#2 = 12.5%``, ``#10 = 0.1%``).
- Zero global boost multipliers.
- Setting a source's ``weight`` to ``0`` zeroes its contribution and excludes songs whose active
  (positive-weight) citation count falls below ``max(1, min_sources)``.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from consensus_songs.schema import (
    AppConfig,
    ClusterConfig,
    DataJson,
    RankingConfig,
    Song,
    SongMedia,
    SourceCitation,
    SourceConfig,
    SpotifyMedia,
    UrlMedia,
    YouTubeMedia,
)

DEFAULT_CURVE_POSITION: float = 25.0
CONVICTION_CURVE_POSITION: float = 75.0
DEFAULT_MIN_SOURCES: int = 1
DEFAULT_ARTIST_BOOST: bool = False
DEFAULT_ONE_PER_ARTIST: bool = False
ARTIST_BOOST_WEIGHT: float = 0.25
ARTIST_BOOST_DECAY: float = 0.70
MIN_SHADOW_RANK: float = 1.0
MAX_SHADOW_RANK: float = 100.0


def _clamp(value: float, lo: float, hi: float) -> float:
    return min(hi, max(lo, value))


_COMBINING_MARKS_RE = re.compile(r"[\u0300-\u036f]")


def normalize_search_text(text: str) -> str:
    """Fold case and Latin diacritics identically to ``normalizeSearchText`` in ``site/js/utils.js``."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(text).lower())
    stripped = _COMBINING_MARKS_RE.sub("", decomposed)
    return (
        stripped.replace("ø", "o")
        .replace("æ", "ae")
        .replace("œ", "oe")
        .replace("ß", "ss")
        .replace("ł", "l")
        .replace("đ", "d")
    )


def split_song_genres(genres: str | None) -> tuple[str, ...]:
    """Split a song's ``' · '``-delimited genre string into canonical non-empty tags."""
    if not genres:
        return ()
    return tuple(part.strip() for part in genres.split(" · ") if part.strip())


def filter_ranked_songs(
    ranked_songs: list[RankedSong],
    *,
    query: str = "",
    genres: Collection[str] | None = None,
    lists: Collection[str] | None = None,
) -> list[RankedSong]:
    """Filter globally ranked songs by search query, genres (OR), and lists (OR) in Global Order.

    Maintains strict 1:1 parity with ``RankingEngine.filterRanked`` in ``site/js/ranking.js``,
    preserving every matching song's global ``rank`` and ``normalized_score``.
    """
    tokens = normalize_search_text(query).split()
    genre_set = {g.strip() for g in (genres or ()) if g and g.strip()}
    list_set = {src.strip() for src in (lists or ()) if src and src.strip()}

    if not tokens and not genre_set and not list_set:
        return list(ranked_songs)

    out: list[RankedSong] = []
    for item in ranked_songs:
        song = item.song
        if tokens:
            haystack = normalize_search_text(
                f"{song.name} {song.artist} {song.genres or ''}"
            )
            if not all(tok in haystack for tok in tokens):
                continue
        if genre_set:
            song_genres = split_song_genres(song.genres)
            if not any(g in genre_set for g in song_genres):
                continue
        if list_set and not any(cit.name in list_set for cit in song.sources):
            continue
        out.append(item)
    return out


def js_round(value: float) -> int:
    """Round non-negative numbers half-up identically to JavaScript ``Math.round``."""
    return math.floor(value + 0.5)


def artist_group_key(song: Song) -> str:
    """Return canonical artist grouping key (1:1 with ``site/js/utils.js`` ``artistGroupKey``)."""
    if song.artist_id and song.artist_id.strip():
        return f"id:{song.artist_id.strip()}"
    return f"name:{song.artist.strip().lower()}"


def curve_weight(rank: float, curve_position: float = DEFAULT_CURVE_POSITION) -> float:
    """Compute Zipf–Mandelbrot per-rank decay weight ``W(rank; curve_position)`` in ``(0, 1]``.

    ``W(r; C) = ((1 + K) / (r + K)) ** P`` with ``K = 64 * (1 - C / 100) ** 4`` and
    ``P = 1 + 2 * (C / 100) ** 6``. Normalized so ``W(1.0; C) == 1.0`` for all ``C in [0, 100]``,
    and strictly decreasing in both ``rank`` (for ``rank >= 1``) and ``curve_position`` (for ``rank > 1``).
    """
    r = max(1.0, float(rank))
    if r == 1.0:
        return 1.0

    c = min(100.0, max(0.0, float(curve_position)))
    s = c / 100.0
    om = 1.0 - s
    om2 = om * om
    s2 = s * s
    k = 64.0 * (om2 * om2)
    p = 1.0 + 2.0 * (s2 * s2 * s2)
    return math.pow((1.0 + k) / (r + k), p)


@dataclass(frozen=True)
class SourceContribution:
    """Per-source contribution detail for a ranked song."""

    name: str
    full_name: str
    cluster: str
    rank: float
    uses_shadow_rank: bool
    weight: float
    decay_value: float
    contribution: float
    filtered: bool = False


@dataclass(frozen=True)
class ArtistBoostContribution:
    """Per-sibling-song contribution to a lead song's Artist Acclaim Boost."""

    song_id: str
    name: str
    active_list_count: int
    base_score: float
    decay_factor: float
    contribution: float


@dataclass(frozen=True)
class RankedSong:
    """Derived ranking result for a single canonical song."""

    rank: int
    song: Song
    raw_score: float
    normalized_score: float
    active_list_count: int
    total_list_count: int
    min_rank: float
    source_details: tuple[SourceContribution, ...]
    base_score: float = 0.0
    artist_boost: float = 0.0
    artist_boost_details: tuple[ArtistBoostContribution, ...] = ()


def _song_tie_break_key(
    song: Song,
    score: float,
    max_score: float,
    active_count: int,
    min_rank: float,
) -> tuple[int, int, int, str, str, str]:
    return (
        -js_round((score / max_score) * 1e8),
        -active_count,
        js_round(min_rank * 100.0),
        song.name.lower(),
        song.artist.lower(),
        song.id,
    )


def rank_songs(
    payload: DataJson,
    *,
    curve_position: float | None = None,
    min_sources: int | None = None,
    artist_boost: bool | None = None,
    one_per_artist: bool | None = None,
    source_weights: Mapping[str, float] | None = None,
    shadow_ranks: Mapping[str, float] | None = None,
    query: str = "",
    genres: Collection[str] | None = None,
    lists: Collection[str] | None = None,
) -> list[RankedSong]:
    """Compute derived song rankings from an immutable ``DataJson`` payload.

    Mirrors ``site/js/ranking.js`` scoring, artist boost, filtering, normalization, and tie-breaking 1:1.
    """
    t = (
        float(payload.config.ranking.curve_position)
        if curve_position is None
        else min(100.0, max(0.0, float(curve_position)))
    )
    min_src = (
        int(payload.config.ranking.min_sources)
        if min_sources is None
        else min(10, max(1, int(min_sources)))
    )
    use_artist_boost = (
        bool(payload.config.ranking.artist_boost)
        if artist_boost is None
        else bool(artist_boost)
    )
    use_one_per_artist = (
        bool(payload.config.ranking.one_per_artist)
        if one_per_artist is None
        else bool(one_per_artist)
    )

    effective_weights: dict[str, float] = {}
    effective_shadows: dict[str, float | None] = {}
    for src_key, src_cfg in payload.config.sources.items():
        w = src_cfg.weight if source_weights is None or src_key not in source_weights else source_weights[src_key]
        effective_weights[src_key] = min(1.5, max(0.0, float(w)))

        sh = src_cfg.shadow_rank
        if sh is not None:
            raw_sh = (
                shadow_ranks[src_key]
                if (shadow_ranks is not None and src_key in shadow_ranks)
                else sh
            )
            sh = _clamp(float(raw_sh), MIN_SHADOW_RANK, MAX_SHADOW_RANK)
        effective_shadows[src_key] = sh

    active_songs: list[tuple[Song, float, int, float, list[SourceContribution]]] = []

    for song in payload.songs:
        base_score = 0.0
        active_count = 0
        min_rank = math.inf
        details: list[SourceContribution] = []

        for citation in song.sources:
            src_cfg = payload.config.sources.get(citation.name)
            if src_cfg is None:
                continue

            uses_shadow = bool(citation.uses_shadow_rank)
            if uses_shadow:
                eff_rank_opt = effective_shadows.get(citation.name)
                if eff_rank_opt is None:
                    raise ValueError(
                        f"Citation for {citation.name!r} on song {song.id!r} sets uses_shadow_rank=True "
                        "but source config defines no shadow_rank"
                    )
                eff_rank = float(eff_rank_opt)
            else:
                if citation.rank is None:
                    raise ValueError(
                        f"Ranked citation for {citation.name!r} on song {song.id!r} is missing rank"
                    )
                eff_rank = float(citation.rank)

            weight = effective_weights[citation.name]
            full_name = src_cfg.full_name or citation.name

            if weight <= 0.0:
                details.append(
                    SourceContribution(
                        name=citation.name,
                        full_name=full_name,
                        cluster=src_cfg.cluster,
                        rank=eff_rank,
                        uses_shadow_rank=uses_shadow,
                        weight=0.0,
                        decay_value=0.0,
                        contribution=0.0,
                        filtered=True,
                    )
                )
                continue

            active_count += 1
            min_rank = min(min_rank, eff_rank)

            decay_val = curve_weight(eff_rank, t)
            contrib = weight * decay_val
            base_score += contrib
            details.append(
                SourceContribution(
                    name=citation.name,
                    full_name=full_name,
                    cluster=src_cfg.cluster,
                    rank=eff_rank,
                    uses_shadow_rank=uses_shadow,
                    weight=weight,
                    decay_value=decay_val,
                    contribution=contrib,
                    filtered=False,
                )
            )

        if active_count == 0 or base_score <= 0.0:
            continue

        # Sort per-source contributions highest-first, breaking ties by effective rank ascending then key.
        details.sort(key=lambda d: (-d.contribution, d.rank, d.name))
        active_songs.append((song, base_score, active_count, min_rank, details))

    if not active_songs:
        return []

    boost_by_song_id: dict[str, tuple[float, tuple[ArtistBoostContribution, ...]]] = {}
    if use_artist_boost:
        max_base_score = max(item[1] for item in active_songs)
        if max_base_score <= 0.0:
            max_base_score = 1.0

        by_artist: dict[str, list[tuple[Song, float, int, float, list[SourceContribution]]]] = {}
        for item in active_songs:
            by_artist.setdefault(artist_group_key(item[0]), []).append(item)

        for group in by_artist.values():
            if len(group) < 2:
                continue
            group.sort(
                key=lambda item: _song_tie_break_key(
                    item[0], item[1], max_base_score, item[2], item[3]
                )
            )
            lead_song = group[0][0]
            lead_boost = 0.0
            boost_details: list[ArtistBoostContribution] = []
            for sib_idx, (sib_song, sib_base, sib_cnt, _sib_min, _sib_det) in enumerate(
                group[1:]
            ):
                decay_factor = math.pow(ARTIST_BOOST_DECAY, sib_idx)
                sib_contrib = ARTIST_BOOST_WEIGHT * decay_factor * sib_base
                lead_boost += sib_contrib
                boost_details.append(
                    ArtistBoostContribution(
                        song_id=sib_song.id,
                        name=sib_song.name,
                        active_list_count=sib_cnt,
                        base_score=sib_base,
                        decay_factor=decay_factor,
                        contribution=sib_contrib,
                    )
                )
            if lead_boost > 0.0:
                boost_by_song_id[lead_song.id] = (lead_boost, tuple(boost_details))

    eligible: list[
        tuple[
            Song,
            float,
            float,
            float,
            tuple[ArtistBoostContribution, ...],
            int,
            float,
            list[SourceContribution],
        ]
    ] = []
    for song, base_score, active_count, min_rank, details in active_songs:
        if active_count < min_src:
            continue
        a_boost, a_details = boost_by_song_id.get(song.id, (0.0, ()))
        raw_score = base_score + a_boost
        eligible.append(
            (song, raw_score, base_score, a_boost, a_details, active_count, min_rank, details)
        )

    if not eligible:
        return []

    max_raw_score = max(item[1] for item in eligible)
    if max_raw_score <= 0.0:
        max_raw_score = 1.0

    # Deterministic, locale-independent tie-breaking (1:1 with site/js/utils.js compareSongItems):
    # 1. Normalized score rounded to 1e-8 (descending, half-up)
    # 2. Active list count (descending)
    # 3. Minimum effective rank rounded to 1e-2 (ascending, half-up)
    # 4. Lowercase song name (codepoint ascending)
    # 5. Lowercase artist name (codepoint ascending)
    # 6. Canonical song ID (codepoint ascending)
    eligible.sort(
        key=lambda item: _song_tie_break_key(
            item[0], item[1], max_raw_score, item[5], item[6]
        )
    )

    if use_one_per_artist:
        seen_artists: set[str] = set()
        deduped: list[
            tuple[
                Song,
                float,
                float,
                float,
                tuple[ArtistBoostContribution, ...],
                int,
                float,
                list[SourceContribution],
            ]
        ] = []
        for item in eligible:
            a_key = artist_group_key(item[0])
            if a_key in seen_artists:
                continue
            seen_artists.add(a_key)
            deduped.append(item)
        eligible = deduped
        if not eligible:
            return []
        max_raw_score = max(item[1] for item in eligible)
        if max_raw_score <= 0.0:
            max_raw_score = 1.0

    ranked_out = [
        RankedSong(
            rank=idx + 1,
            song=song,
            raw_score=raw_score,
            normalized_score=raw_score / max_raw_score,
            active_list_count=active_count,
            total_list_count=song.list_count,
            min_rank=min_rank,
            source_details=tuple(details),
            base_score=base_score,
            artist_boost=a_boost,
            artist_boost_details=a_details,
        )
        for idx, (
            song,
            raw_score,
            base_score,
            a_boost,
            a_details,
            active_count,
            min_rank,
            details,
        ) in enumerate(eligible)
    ]
    return filter_ranked_songs(ranked_out, query=query, genres=genres, lists=lists)


def rank_songs_dataframe(
    payload: DataJson,
    *,
    curve_position: float | None = None,
    min_sources: int | None = None,
    artist_boost: bool | None = None,
    one_per_artist: bool | None = None,
    source_weights: Mapping[str, float] | None = None,
    shadow_ranks: Mapping[str, float] | None = None,
    query: str = "",
    genres: Collection[str] | None = None,
    lists: Collection[str] | None = None,
) -> pd.DataFrame:
    """Convenience wrapper returning ``rank_songs`` output as a flat ``pandas.DataFrame``."""
    ranked = rank_songs(
        payload,
        curve_position=curve_position,
        min_sources=min_sources,
        artist_boost=artist_boost,
        one_per_artist=one_per_artist,
        source_weights=source_weights,
        shadow_ranks=shadow_ranks,
        query=query,
        genres=genres,
        lists=lists,
    )
    rows: list[dict[str, Any]] = []
    for item in ranked:
        s = item.song
        rows.append(
            {
                "rank": item.rank,
                "id": s.id,
                "artist": s.artist,
                "artist_id": s.artist_id,
                "name": s.name,
                "raw_score": item.raw_score,
                "base_score": item.base_score,
                "artist_boost": item.artist_boost,
                "normalized_score": item.normalized_score,
                "active_list_count": item.active_list_count,
                "total_list_count": item.total_list_count,
                "min_rank": item.min_rank,
                "genres": s.genres,
                "top_sources": " · ".join(
                    f"{d.name}{'~' if d.uses_shadow_rank else '#'}{d.rank:g}"
                    for d in item.source_details
                    if not d.filtered
                ),
            }
        )
    return pd.DataFrame(rows)


def _clean_optional_str(val: object) -> str | None:
    if val is None:
        return None
    if isinstance(val, float) and math.isnan(val):
        return None
    if pd.isna(val):  # type: ignore[arg-type]
        return None
    text = str(val).strip()
    return text or None


def _is_truthy_bool(val: object) -> bool:
    if val is None:
        return False
    if isinstance(val, bool):
        return val
    if pd.isna(val):  # type: ignore[arg-type]
        return False
    if isinstance(val, (int, float)):
        return val != 0
    s = str(val).strip().casefold()
    return s in ("true", "1", "yes", "y", "t")


def export_source_key(long_name: str, source_meta: Mapping[str, Any]) -> str:
    """Return the compact source key used in ``data.json`` (e.g. ``'Guardian'``, ``'GvsB'``)."""
    short = source_meta.get("short_name")
    if isinstance(short, str) and short.strip():
        return short.strip()
    return long_name


def build_year_data_json(
    *,
    year: int,
    sources_meta: Mapping[str, Mapping[str, Any]],
    cluster_metadata: Mapping[str, Mapping[str, str]],
    media_df: pd.DataFrame,
    quotes_df: pd.DataFrame,
    default_curve_position: float = DEFAULT_CURVE_POSITION,
    default_min_sources: int = DEFAULT_MIN_SOURCES,
    edition_note: str | None = None,
) -> DataJson:
    """Assemble and schema-validate a year's ``DataJson`` payload from pipeline checkpoints.

    Songs are ordered in default ranking order (``curve_position = default_curve_position``,
    ``min_sources = default_min_sources``), and each song's ``sources`` citations are ordered by
    effective rank ascending (best placement first).
    """
    # Count actual citations per source in quotes_df
    citation_counts = quotes_df.groupby("source").size().to_dict()

    clusters_cfg: dict[str, ClusterConfig] = {
        cluster_id: ClusterConfig(
            name=str(meta["name"]),
            descriptor=str(meta["descriptor"]),
        )
        for cluster_id, meta in cluster_metadata.items()
    }

    sources_cfg: dict[str, SourceConfig] = {}
    long_to_key: dict[str, str] = {}

    for long_name, meta in sources_meta.items():
        if long_name not in citation_counts or citation_counts[long_name] == 0:
            continue
        src_key = export_source_key(long_name, meta)
        if src_key in sources_cfg:
            raise ValueError(f"Duplicate exported source key {src_key!r} for {long_name!r}")
        long_to_key[long_name] = src_key

        url = str(meta.get("url") or "").strip()
        if not url:
            raise ValueError(f"Source {long_name!r} is missing canonical 'url'")

        src_type = str(meta.get("type") or "ranked")
        if src_type not in ("ranked", "unranked"):
            raise ValueError(f"Unsupported source type {src_type!r} for {long_name!r}")

        shadow_raw = meta.get("shadow_rank")
        shadow_rank = float(shadow_raw) if shadow_raw is not None else None
        full_name = long_name if src_key != long_name else None

        sources_cfg[src_key] = SourceConfig(
            url=url,
            weight=float(meta["weight"]),
            cluster=str(meta["cluster"]),
            type=src_type,  # type: ignore[arg-type]
            song_count=int(citation_counts[long_name]),
            full_name=full_name,
            card_name=_clean_optional_str(meta.get("card_name")),
            badge_label=_clean_optional_str(meta.get("badge_label")),
            note=_clean_optional_str(meta.get("note")),
            shadow_rank=shadow_rank,
        )

    # Group citations by canonical_id
    citations_by_song: dict[str, list[tuple[float, float, str, SourceCitation]]] = {}
    for row in quotes_df.to_dict(orient="records"):
        long_source = str(row["source"])
        if long_source not in long_to_key:
            continue
        src_key = long_to_key[long_source]
        src_cfg = sources_cfg[src_key]
        cid = str(row["canonical_id"])

        uses_shadow = _is_truthy_bool(row.get("uses_shadow_rank"))
        rank_raw = row.get("rank")
        if uses_shadow or rank_raw is None or pd.isna(rank_raw):
            uses_shadow = True
            norm_rank: int | float | None = None
            if src_cfg.shadow_rank is None:
                raise ValueError(
                    f"Unranked/shadow citation on {long_source!r} ({cid!r}) lacks source shadow_rank"
                )
            eff_rank = float(src_cfg.shadow_rank)
        else:
            uses_shadow = False
            f_rank = float(rank_raw)
            rounded = round(f_rank, 4)
            norm_rank = int(rounded) if rounded.is_integer() else rounded
            eff_rank = float(norm_rank)

        quote = _clean_optional_str(row.get("quote"))
        raw_review_url = _clean_optional_str(row.get("review_url"))
        # Omit review_url when identical to source.url so data.json stays compact while preserving
        # all per-song #anchors and paginated sub-page URLs.
        review_url = raw_review_url if (raw_review_url and raw_review_url != src_cfg.url) else None

        citation = SourceCitation(
            name=src_key,
            rank=norm_rank,
            uses_shadow_rank=True if uses_shadow else None,
            quote=quote,
            review_url=review_url,
        )
        citations_by_song.setdefault(cid, []).append(
            (eff_rank, -src_cfg.weight, src_key.lower(), citation)
        )

    songs_unsorted: list[Song] = []
    for m_row in media_df.to_dict(orient="records"):
        cid = _clean_optional_str(m_row.get("canonical_id")) or ""
        cit_tuples = citations_by_song.get(cid, [])
        if not cit_tuples:
            raise ValueError(f"Song {cid!r} in 03_media has no citations in 04_quotes")

        # Sort citations by best effective rank first, then source weight desc, then source key.
        cit_tuples_sorted = sorted(cit_tuples, key=lambda item: (item[0], item[1], item[2]))
        citations = [item[3] for item in cit_tuples_sorted]

        # Check no duplicate source keys on a single canonical song
        seen_src = [c.name for c in citations]
        if len(seen_src) != len(set(seen_src)):
            raise ValueError(f"Duplicate source citation on canonical song {cid!r}: {seen_src}")

        spotify_id = _clean_optional_str(m_row.get("spotify_id"))
        yt_video_id = _clean_optional_str(m_row.get("youtube_video_id"))
        yt_music_id = _clean_optional_str(m_row.get("youtube_music_id"))
        apple_url = _clean_optional_str(m_row.get("apple_music_url"))
        bandcamp_url = _clean_optional_str(m_row.get("bandcamp_url"))
        soundcloud_url = _clean_optional_str(m_row.get("soundcloud_url"))
        other_url = _clean_optional_str(m_row.get("other_url"))

        yt_media = (
            YouTubeMedia(video_id=yt_video_id, music_id=yt_music_id)
            if (yt_video_id or yt_music_id)
            else None
        )
        media = SongMedia(
            spotify=SpotifyMedia(id=spotify_id) if spotify_id else None,
            youtube=yt_media,
            apple=UrlMedia(url=apple_url) if apple_url else None,
            bandcamp=UrlMedia(url=bandcamp_url) if bandcamp_url else None,
            soundcloud=UrlMedia(url=soundcloud_url) if soundcloud_url else None,
            other=UrlMedia(url=other_url) if other_url else None,
        )

        songs_unsorted.append(
            Song(
                id=cid,
                artist=_clean_optional_str(m_row.get("canonical_artist")) or "",
                artist_id=_clean_optional_str(m_row.get("spotify_artist0_id")),
                name=_clean_optional_str(m_row.get("canonical_title")) or "",
                list_count=len(citations),
                genres=_clean_optional_str(m_row.get("genres")),
                sources=citations,
                media=media,
            )
        )

    initial_payload = DataJson(
        year=year,
        config=AppConfig(
            ranking=RankingConfig(
                curve_position=default_curve_position,
                min_sources=default_min_sources,
            ),
            clusters=clusters_cfg,
            sources=sources_cfg,
            edition_note=_clean_optional_str(edition_note),
        ),
        songs=songs_unsorted,
    )

    # Order songs in default Consensus ranking order so raw JSON inspection and initial load match #1..#N.
    ranked_default = rank_songs(
        initial_payload,
        curve_position=default_curve_position,
        min_sources=1,
    )
    ordered_songs = [item.song for item in ranked_default]
    if len(ordered_songs) != len(songs_unsorted):
        ranked_ids = {s.id for s in ordered_songs}
        for s in songs_unsorted:
            if s.id not in ranked_ids:
                ordered_songs.append(s)

    final_payload = DataJson(
        year=year,
        config=initial_payload.config,
        songs=ordered_songs,
    )
    return DataJson.model_validate(final_payload.model_dump(exclude_none=True))


def format_data_json(payload: DataJson) -> str:
    """Serialize ``DataJson`` with 1 compact JSON line per cluster, source, and song."""
    raw_dict = payload.model_dump(exclude_none=True)
    DataJson.model_validate(raw_dict)

    def _compact(val: Any) -> str:
        return json.dumps(val, ensure_ascii=False, separators=(",", ":"))

    cfg = raw_dict["config"]
    cfg_entries: list[str] = []
    for key, val in cfg.items():
        if key in ("clusters", "sources") and isinstance(val, Mapping):
            if val:
                inner = ",\n".join(
                    f"    {_compact(k)}:{_compact(v)}" for k, v in val.items()
                )
                cfg_entries.append(f"  {_compact(key)}:{{\n{inner}\n  }}")
            else:
                cfg_entries.append(f"  {_compact(key)}:{{}}")
        else:
            cfg_entries.append(f"  {_compact(key)}:{_compact(val)}")

    songs = raw_dict["songs"]
    if songs:
        songs_inner = ",\n".join(f"  {_compact(song)}" for song in songs)
        songs_block = f"[\n{songs_inner}\n]"
    else:
        songs_block = "[]"

    formatted = (
        "{\n"
        f'"year":{_compact(raw_dict["year"])},\n'
        '"config":{\n'
        + ",\n".join(cfg_entries)
        + "\n},\n"
        f'"songs":{songs_block}\n'
        "}\n"
    )
    if json.loads(formatted) != raw_dict:
        raise ValueError("Compact DataJson serialization failed round-trip check")
    return formatted


def write_data_json(payload: DataJson, output_path: Path) -> None:
    """Validate and write ``DataJson`` in compact 1-song/1-source-per-line format."""
    formatted = format_data_json(payload)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(formatted, encoding="utf-8")


def load_data_json(path: Path) -> DataJson:
    """Read and validate a ``data.json`` file from disk."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    return DataJson.model_validate(raw)
