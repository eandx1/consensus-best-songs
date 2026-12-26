"""Stage 3 orchestrator: multi-platform media & genre hydration, overrides, and quality audits."""

from __future__ import annotations

import csv
import re
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pandas as pd
import spotipy

from consensus_songs.html_utils import (
    extract_apple_music_url,
    extract_soundcloud_url,
    extract_youtube_video_id,
)

from .apple_music import (
    AppleMusicClient,
    hydrate_apple_music_for_songs,
)
from .bandcamp import (
    BandcampResolution,
    BandcampSearchClient,
    hydrate_bandcamp_for_songs,
)
from .cache import JsonDiskCache
from .genres import (
    fetch_spotify_artist_genres_batch,
    fetch_spotify_track_durations_batch,
    select_display_genres,
)
from .spotify import SpotifyCache
from .systemone import SystemOneCache, SystemOneClient
from .youtube import (
    ThreadSafeYTMusicFetcher,
    hydrate_youtube_for_songs,
)

MEDIA_OVERRIDES_COLUMNS: tuple[str, ...] = (
    "canonical_id",
    "canonical_artist",
    "canonical_title",
    "apple_music_url",
    "youtube_music_id",
    "youtube_video_id",
    "bandcamp_url",
    "soundcloud_url",
    "other_url",
    "genres_override",
    "notes",
)

ISRC_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{3}\d{7}$")


def is_valid_isrc(value: Any) -> bool:
    """Return True if ``value`` is a standard 12-character alphanumeric ISRC."""
    if not isinstance(value, str):
        return False
    return bool(ISRC_RE.match(value.strip().upper()))


def align_quotes_to_promoted_ids(
    quotes_df: pd.DataFrame,
    media_df: pd.DataFrame,
) -> pd.DataFrame:
    """Remap Stage-2 fallback ``canonical_id``s in ``quotes_df`` to promoted ISRCs from ``media_df``.

    Idempotent: citations already carrying their promoted ``canonical_id`` are left unchanged.
    """
    if (
        quotes_df.empty
        or media_df.empty
        or "stage2_canonical_id" not in media_df.columns
        or "canonical_id" not in quotes_df.columns
    ):
        return quotes_df.copy()

    remap: dict[str, str] = {}
    for s2_raw, final_raw in zip(
        media_df["stage2_canonical_id"].tolist(),
        media_df["canonical_id"].tolist(),
        strict=False,
    ):
        if s2_raw is None or pd.isna(s2_raw) or final_raw is None or pd.isna(final_raw):
            continue
        s2_id = str(s2_raw).strip()
        final_id = str(final_raw).strip()
        if s2_id and final_id and s2_id != final_id:
            remap[s2_id] = final_id

    out = quotes_df.copy()
    if remap:
        out["canonical_id"] = out["canonical_id"].map(lambda v: remap.get(str(v), v))
    return out


def _is_missing(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, (str, bytes, list, tuple, dict, set)):
        return False
    try:
        res = pd.isna(val)
        return bool(res) if isinstance(res, (bool, int)) or hasattr(res, "__bool__") else False
    except (TypeError, ValueError):
        return False


def _clean_cell(val: Any) -> str | None:
    if _is_missing(val):
        return None
    s = str(val).strip()
    return s or None


def _clean_int(val: Any, default: int = 0) -> int:
    if _is_missing(val):
        return default
    if isinstance(val, bool):
        return int(val)
    if isinstance(val, int):
        return val
    if isinstance(val, float):
        return int(val)
    s = str(val).strip()
    if not s:
        return default
    try:
        return int(float(s))
    except ValueError:
        return default


def _clean_bool(val: Any, default: bool = False) -> bool:
    if _is_missing(val):
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0
    s = str(val).strip().casefold()
    if s in ("true", "1", "yes", "y", "t"):
        return True
    if s in ("false", "0", "no", "n", "f", ""):
        return False
    return default


def load_stage3_overrides(
    canonical_df: pd.DataFrame,
    *,
    manual_overrides_csv: Path | None = None,
    media_overrides_csv: Path | None = None,
) -> dict[str, dict[str, str]]:
    """Merge pre-populated media links from Stage 2 `manual_overrides.csv` with song-level `media_overrides.csv`."""
    by_cid: dict[str, dict[str, str]] = {}

    # 1. Pull pre-populated links from citation-level `manual_overrides.csv` mapped via `([source,] original_artist, original_title)`
    if manual_overrides_csv is not None and manual_overrides_csv.exists():
        cit_to_cid: dict[tuple[str, str, str], str] = {}
        has_source_col = "source" in canonical_df.columns
        cols = (
            ["source", "original_artist", "original_title", "canonical_id"]
            if has_source_col
            else ["original_artist", "original_title", "canonical_id"]
        )
        for row in canonical_df[cols].itertuples(index=False):
            art_k = (_clean_cell(row.original_artist) or "").casefold()
            tit_k = (_clean_cell(row.original_title) or "").casefold()
            cid_v = _clean_cell(row.canonical_id) or ""
            if not cid_v:
                continue
            if has_source_col:
                src_k = (_clean_cell(row.source) or "").casefold()
                cit_to_cid[(src_k, art_k, tit_k)] = cid_v
            cit_to_cid.setdefault(("", art_k, tit_k), cid_v)

        with manual_overrides_csv.open("r", encoding="utf-8-sig", newline="") as f:
            for rec in csv.DictReader(f):
                src_ov = (rec.get("source") or "").strip().casefold()
                art_ov = (rec.get("original_artist") or "").strip().casefold()
                tit_ov = (rec.get("original_title") or "").strip().casefold()
                cid = cit_to_cid.get((src_ov, art_ov, tit_ov))
                if not cid and not src_ov:
                    cid = cit_to_cid.get(("", art_ov, tit_ov))
                if not cid:
                    continue
                slot = by_cid.setdefault(cid, {})

                yt_vid = _clean_cell(rec.get("youtube_id"))
                if yt_vid:
                    extracted = extract_youtube_video_id(yt_vid) or yt_vid
                    slot.setdefault("youtube_video_id", extracted)

                yt_mid = _clean_cell(rec.get("youtube_music_id"))
                if yt_mid:
                    extracted_m = extract_youtube_video_id(yt_mid) or yt_mid
                    slot.setdefault("youtube_music_id", extracted_m)

                bc_col = _clean_cell(rec.get("bandcamp_url"))
                if bc_col:
                    slot.setdefault("bandcamp_url", bc_col)

                sc_col = _clean_cell(rec.get("soundcloud_url"))
                if sc_col:
                    slot.setdefault("soundcloud_url", extract_soundcloud_url(sc_col) or sc_col)

                other = _clean_cell(rec.get("other_url"))
                if other:
                    host = (urlparse(other).hostname or "").casefold()
                    if "music.apple.com" in host:
                        norm_am = extract_apple_music_url(other) or other
                        slot.setdefault("apple_music_url", norm_am)
                    elif "bandcamp.com" in host:
                        slot.setdefault("bandcamp_url", other)
                    elif "soundcloud.com" in host:
                        norm_sc = extract_soundcloud_url(other) or other
                        slot.setdefault("soundcloud_url", norm_sc)
                    else:
                        slot.setdefault("other_url", other)

    # 2. Overlay song-level `media_overrides.csv` (takes precedence over citation-level defaults)
    if media_overrides_csv is not None and media_overrides_csv.exists():
        with media_overrides_csv.open("r", encoding="utf-8-sig", newline="") as f:
            for rec in csv.DictReader(f):
                cid = _clean_cell(rec.get("canonical_id"))
                if not cid:
                    continue
                slot = by_cid.setdefault(cid, {})
                for col in (
                    "apple_music_url",
                    "youtube_music_id",
                    "youtube_video_id",
                    "bandcamp_url",
                    "soundcloud_url",
                    "other_url",
                    "genres_override",
                    "notes",
                ):
                    val = _clean_cell(rec.get(col))
                    if val is not None:
                        if col in ("youtube_music_id", "youtube_video_id") and val.casefold() != "none":
                            val = extract_youtube_video_id(val) or val
                        elif col == "soundcloud_url" and val.casefold() != "none":
                            val = extract_soundcloud_url(val) or val
                        slot[col] = val

    return by_cid


def _verify_url_slug(url: str, *, artist: str, title: str) -> str:
    """Check whether a Bandcamp or SoundCloud URL slug shares tokens with `artist` or `title`."""
    title_tokens = {
        t for t in re.sub(r"[^a-z0-9\s]", " ", title.casefold()).split() if len(t) >= 2
    }
    artist_tokens = {
        t for t in re.sub(r"[^a-z0-9\s]", " ", artist.casefold()).split() if len(t) >= 2
    }
    slug_text = re.sub(r"[^a-z0-9\s]", " ", url.casefold())
    slug_tokens = set(slug_text.split())
    if not title_tokens or (title_tokens & slug_tokens) or (artist_tokens & slug_tokens):
        return "scraped_verified"
    return f"scraped_slug_unverified({url})"


def _resolve_bandcamp_soundcloud_and_other_urls(
    *,
    artist: str,
    title: str,
    scraped_bandcamp_urls: list[str],
    scraped_soundcloud_urls: list[str],
    scraped_other_urls: list[str],
    override_bandcamp_url: str | None,
    override_soundcloud_url: str | None,
    override_other_url: str | None,
) -> tuple[str | None, str | None, str | None, str | None, str | None]:
    """Resolve `bandcamp_url`, `soundcloud_url`, and catch-all `other_url` independently."""
    bandcamp_url: str | None = None
    bandcamp_check: str | None = None

    if override_bandcamp_url:
        if override_bandcamp_url.casefold() == "none":
            bandcamp_url = None
            bandcamp_check = "override_none"
        else:
            bandcamp_url = override_bandcamp_url
            bandcamp_check = "override_url"
    elif scraped_bandcamp_urls:
        # Prefer `/track/` URLs over `/album/` URLs
        track_urls = [u for u in scraped_bandcamp_urls if "/track/" in u]
        chosen_bc = track_urls[0] if track_urls else scraped_bandcamp_urls[0]
        bandcamp_url = chosen_bc
        bandcamp_check = _verify_url_slug(chosen_bc, artist=artist, title=title)

    soundcloud_url: str | None = None
    soundcloud_check: str | None = None

    if override_soundcloud_url:
        if override_soundcloud_url.casefold() == "none":
            soundcloud_url = None
            soundcloud_check = "override_none"
        else:
            soundcloud_url = extract_soundcloud_url(override_soundcloud_url) or override_soundcloud_url
            soundcloud_check = "override_url"
    elif scraped_soundcloud_urls:
        raw_sc = scraped_soundcloud_urls[0]
        chosen_sc = extract_soundcloud_url(raw_sc) or raw_sc
        soundcloud_url = chosen_sc
        soundcloud_check = _verify_url_slug(chosen_sc, artist=artist, title=title)

    other_url: str | None = None
    if override_other_url:
        if override_other_url.casefold() != "none":
            other_url = override_other_url
    elif scraped_other_urls:
        other_url = scraped_other_urls[0]

    return bandcamp_url, soundcloud_url, other_url, bandcamp_check, soundcloud_check


def aggregate_canonical_songs_for_stage3(
    canonical_df: pd.DataFrame,
    overrides_by_cid: dict[str, dict[str, str]],
) -> list[dict[str, Any]]:
    """Collapse per-citation `02_canonical` rows into `942` unique song dicts for Stage 3 hydration."""
    songs: list[dict[str, Any]] = []

    for cid, grp in canonical_df.groupby("canonical_id", sort=False):
        cid_str = str(cid)
        first = grp.iloc[0]
        ov = overrides_by_cid.get(cid_str, {})

        def _unique_non_empty(col: str, _grp: pd.DataFrame = grp) -> list[str]:
            if col not in _grp.columns:
                return []
            vals: list[str] = []
            seen: set[str] = set()
            for v in _grp[col].tolist():
                cleaned = _clean_cell(v)
                if cleaned and cleaned not in seen:
                    seen.add(cleaned)
                    vals.append(cleaned)
            return vals

        reviews = _unique_non_empty("review_text")
        combined_review = " | ".join(reviews)[:3500] if reviews else None
        sources_list = _unique_non_empty("source")
        best_eff_rank = (
            float(grp["effective_rank"].min())
            if "effective_rank" in grp.columns and grp["effective_rank"].notna().any()
            else 999.0
        )

        songs.append(
            {
                "canonical_id": cid_str,
                "canonical_artist": str(first["canonical_artist"]),
                "canonical_title": str(first["canonical_title"]),
                "isrc": _clean_cell(first.get("isrc")),
                "spotify_id": _clean_cell(first.get("spotify_id")),
                "spotify_artist0_id": _clean_cell(first.get("spotify_artist0_id")),
                "spotify_artist0_name": _clean_cell(first.get("spotify_artist0_name")),
                "spotify_popularity": _clean_int(first.get("spotify_popularity"), default=0),
                "spotify_is_playable": _clean_bool(first.get("spotify_is_playable"), default=True),
                "spotify_explicit": _clean_bool(first.get("spotify_explicit"), default=False),
                "release_date": _clean_cell(first.get("release_date")),
                "list_count": len(sources_list),
                "best_effective_rank": best_eff_rank,
                "citing_sources": " · ".join(sources_list),
                "review_text": combined_review,
                "scraped_apple_music_urls": _unique_non_empty("scraped_apple_music_url"),
                "scraped_youtube_ids": _unique_non_empty("scraped_youtube_id"),
                "scraped_youtube_music_ids": _unique_non_empty("scraped_youtube_music_id"),
                "scraped_bandcamp_urls": _unique_non_empty("scraped_bandcamp_url"),
                "scraped_soundcloud_urls": _unique_non_empty("scraped_soundcloud_url"),
                "scraped_other_urls": _unique_non_empty("scraped_other_url"),
                "override_apple_music_url": ov.get("apple_music_url"),
                "override_youtube_music_id": ov.get("youtube_music_id"),
                "override_youtube_video_id": ov.get("youtube_video_id"),
                "override_bandcamp_url": ov.get("bandcamp_url"),
                "override_soundcloud_url": ov.get("soundcloud_url"),
                "override_other_url": ov.get("other_url"),
                "override_genres": ov.get("genres_override"),
            }
        )

    songs.sort(key=lambda s: (-s["list_count"], s["best_effective_rank"], s["canonical_artist"].casefold()))
    return songs


def hydrate_stage3_media(
    canonical_df: pd.DataFrame,
    *,
    caches_dir: Path,
    manual_overrides_csv: Path | None = None,
    media_overrides_csv: Path | None = None,
    sp_client: spotipy.Spotify | None = None,
    apple_client: AppleMusicClient | None = None,
    yt_fetcher: ThreadSafeYTMusicFetcher | None = None,
    bandcamp_search_client: BandcampSearchClient | None = None,
    typesafe_api_key: str | None = None,
    target_year: int = 2026,
    enable_jev: bool = True,
    max_yt_workers: int = 4,
    max_bandcamp_search_workers: int = 6,
    max_jev_workers: int = 10,
    offline_only: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame, Counter[str]]:
    """Run complete Stage 3 multi-platform media & genre hydration, returning `(media_df, review_df, stats)`."""
    stats: Counter[str] = Counter()
    caches_dir.mkdir(parents=True, exist_ok=True)

    overrides_by_cid = load_stage3_overrides(
        canonical_df,
        manual_overrides_csv=manual_overrides_csv,
        media_overrides_csv=media_overrides_csv,
    )
    songs = aggregate_canonical_songs_for_stage3(canonical_df, overrides_by_cid)
    stats["unique_canonical_songs"] = len(songs)

    # Caches
    spotify_track_cache = SpotifyCache(caches_dir / "spotify_cache.json", autosave_every=50)
    spotify_artist_cache = JsonDiskCache(caches_dir / "spotify_artist_cache.json", autosave_every=50)
    apple_cache = JsonDiskCache(caches_dir / "apple_music_cache.json", autosave_every=25)
    ytm_songs_cache = JsonDiskCache(caches_dir / "ytm_songs_cache.json", autosave_every=25)
    ytm_videos_cache = JsonDiskCache(caches_dir / "ytm_videos_cache.json", autosave_every=25)
    yt_details_cache = JsonDiskCache(caches_dir / "yt_details_cache.json", autosave_every=25)
    wikidata_bc_cache = JsonDiskCache(caches_dir / "wikidata_bandcamp_cache.json", autosave_every=50)
    bc_search_cache = JsonDiskCache(caches_dir / "bandcamp_search_cache.json", autosave_every=25)

    jev_apple_client: SystemOneClient | None = None
    jev_ytm_client: SystemOneClient | None = None
    jev_ytv_client: SystemOneClient | None = None
    jev_bc_client: SystemOneClient | None = None
    if enable_jev:
        jev_apple_client = SystemOneClient(
            cache=SystemOneCache(caches_dir / "jev_apple_music_cache.json", autosave_every=25),
            api_key=typesafe_api_key,
        )
        jev_ytm_client = SystemOneClient(
            cache=SystemOneCache(caches_dir / "jev_ytm_songs_cache.json", autosave_every=25),
            api_key=typesafe_api_key,
        )
        jev_ytv_client = SystemOneClient(
            cache=SystemOneCache(caches_dir / "jev_yt_videos_cache.json", autosave_every=25),
            api_key=typesafe_api_key,
        )
        jev_bc_client = SystemOneClient(
            cache=SystemOneCache(caches_dir / "jev_bandcamp_cache.json", autosave_every=25),
            api_key=typesafe_api_key,
        )

    # 1. Spotify artist0 genres + track durations (batches of 50)
    artist_ids = [s["spotify_artist0_id"] for s in songs if s.get("spotify_artist0_id")]
    spotify_ids = [s["spotify_id"] for s in songs if s.get("spotify_id")]
    artist_genres_map = fetch_spotify_artist_genres_batch(
        sp_client,
        artist_ids,
        spotify_artist_cache,
        stats,
    )
    spotify_durations_map = fetch_spotify_track_durations_batch(
        sp_client,
        spotify_ids,
        spotify_track_cache,
        stats,
    )

    for s in songs:
        sid = s.get("spotify_id")
        s["spotify_duration_ms"] = spotify_durations_map.get(sid) if sid else None
        aid = s.get("spotify_artist0_id")
        s["spotify_genres_list"] = artist_genres_map.get(aid, []) if aid else []

    # 2. Apple Music ISRC + fallback search + Jev + scraped check
    apple_res_map = hydrate_apple_music_for_songs(
        songs,
        apple_client=apple_client,
        apple_cache=apple_cache,
        jev_client=jev_apple_client,
        stats=stats,
        target_year=target_year,
        max_jev_workers=max_jev_workers,
        offline_only=offline_only,
    )

    # Populate reference audio duration (`spotify_duration_ms`, falling back to `apple_duration_ms`) for YouTube checks,
    # and compute collision-safe Apple Music ISRC promotions for non-Spotify songs.
    used_ids: set[str] = set()
    for s in songs:
        s2_cid = str(s["canonical_id"]).strip()
        if s2_cid:
            used_ids.add(s2_cid.upper() if is_valid_isrc(s2_cid) else s2_cid)
        sp_isrc = _clean_cell(s.get("isrc"))
        if sp_isrc and is_valid_isrc(sp_isrc):
            used_ids.add(sp_isrc.upper())

    promoted_cid_by_s2: dict[str, str] = {}
    isrc_source_by_s2: dict[str, str | None] = {}

    for s in songs:
        cid = str(s["canonical_id"])
        am_res = apple_res_map[cid]
        ref_ms = s.get("spotify_duration_ms") or am_res.apple_duration_ms
        s["ref_duration_s"] = (ref_ms / 1000.0) if ref_ms else None

        sp_isrc = _clean_cell(s.get("isrc"))
        if (sp_isrc and is_valid_isrc(sp_isrc)) or is_valid_isrc(cid):
            promoted_cid_by_s2[cid] = cid
            isrc_source_by_s2[cid] = "spotify"
            continue

        cand_isrc = (am_res.apple_isrc or "").strip().upper()
        if (
            am_res.status in ("accepted", "override")
            and bool(am_res.apple_music_url)
            and is_valid_isrc(cand_isrc)
        ):
            if cand_isrc not in used_ids:
                # Honor any post-Apple `media_overrides.csv` row written under the promoted ISRC
                prom_ov = overrides_by_cid.get(cand_isrc)
                if prom_ov:
                    for s_key, ov_key in (
                        ("override_youtube_music_id", "youtube_music_id"),
                        ("override_youtube_video_id", "youtube_video_id"),
                        ("override_bandcamp_url", "bandcamp_url"),
                        ("override_soundcloud_url", "soundcloud_url"),
                        ("override_other_url", "other_url"),
                        ("override_genres", "genres_override"),
                    ):
                        if not s.get(s_key) and prom_ov.get(ov_key):
                            s[s_key] = prom_ov[ov_key]

                    prom_am_url = (prom_ov.get("apple_music_url") or "").strip()
                    if prom_am_url and not s.get("override_apple_music_url"):
                        prev_stat_key = f"apple_status_{am_res.status}"
                        if stats.get(prev_stat_key, 0) > 0:
                            stats[prev_stat_key] -= 1
                        s["override_apple_music_url"] = prom_am_url
                        am_res = hydrate_apple_music_for_songs(
                            [s],
                            apple_client=apple_client,
                            apple_cache=apple_cache,
                            jev_client=jev_apple_client,
                            stats=stats,
                            target_year=target_year,
                            max_jev_workers=max_jev_workers,
                            offline_only=offline_only,
                        )[cid]
                        apple_res_map[cid] = am_res
                        ref_ms = s.get("spotify_duration_ms") or am_res.apple_duration_ms
                        s["ref_duration_s"] = (ref_ms / 1000.0) if ref_ms else None
                        cand_isrc = (am_res.apple_isrc or "").strip().upper()
                        # If the re-resolved Apple URL yielded a different ISRC with its own override row, merge fields
                        if is_valid_isrc(cand_isrc) and cand_isrc not in used_ids:
                            prom_ov2 = overrides_by_cid.get(cand_isrc)
                            if prom_ov2:
                                for s_key, ov_key in (
                                    ("override_youtube_music_id", "youtube_music_id"),
                                    ("override_youtube_video_id", "youtube_video_id"),
                                    ("override_bandcamp_url", "bandcamp_url"),
                                    ("override_soundcloud_url", "soundcloud_url"),
                                    ("override_other_url", "other_url"),
                                    ("override_genres", "genres_override"),
                                ):
                                    if not s.get(s_key) and prom_ov2.get(ov_key):
                                        s[s_key] = prom_ov2[ov_key]

                if (
                    am_res.status in ("accepted", "override")
                    and bool(am_res.apple_music_url)
                    and is_valid_isrc(cand_isrc)
                ):
                    if cand_isrc not in used_ids:
                        used_ids.add(cand_isrc)
                        promoted_cid_by_s2[cid] = cand_isrc
                        isrc_source_by_s2[cid] = "apple_music"
                        stats["apple_isrc_promoted"] += 1
                        continue
                    stats["apple_isrc_collision_skipped"] += 1
            else:
                stats["apple_isrc_collision_skipped"] += 1

        promoted_cid_by_s2[cid] = cid
        isrc_source_by_s2[cid] = None

    # 3. YouTube Music Audio (`music_id`) & Official YouTube Video (`video_id`, null if none) + Jev + embed checks
    ytm_res_map, ytv_res_map = hydrate_youtube_for_songs(
        songs,
        fetcher=yt_fetcher,
        songs_cache=ytm_songs_cache,
        videos_cache=ytm_videos_cache,
        details_cache=yt_details_cache,
        jev_songs_client=jev_ytm_client,
        jev_videos_client=jev_ytv_client,
        stats=stats,
        target_year=target_year,
        max_yt_workers=max_yt_workers,
        max_jev_workers=max_jev_workers,
        offline_only=offline_only,
    )

    # 4. Automated Bandcamp hydration (Wikidata P1902->P3283 + cached web search + two-tier RapidFuzz/Jev)
    bc_res_map: dict[str, BandcampResolution] = hydrate_bandcamp_for_songs(
        songs,
        search_client=bandcamp_search_client,
        wikidata_cache=wikidata_bc_cache,
        search_cache=bc_search_cache,
        jev_client=jev_bc_client,
        stats=stats,
        target_year=target_year,
        max_search_workers=max_bandcamp_search_workers,
        max_jev_workers=max_jev_workers,
        offline_only=offline_only,
    )

    # 5. Assemble song-level `03_media` DataFrame + unified `media_review_queue` DataFrame
    media_rows: list[dict[str, Any]] = []
    review_rows: list[dict[str, Any]] = []

    for s in songs:
        cid = s["canonical_id"]
        am = apple_res_map[cid]
        ytm = ytm_res_map[cid]
        ytv = ytv_res_map[cid]
        bc_res = bc_res_map[cid]

        bc_url, sc_url, oth_url, bc_check, sc_check = _resolve_bandcamp_soundcloud_and_other_urls(
            artist=s["canonical_artist"],
            title=s["canonical_title"],
            scraped_bandcamp_urls=s["scraped_bandcamp_urls"],
            scraped_soundcloud_urls=s["scraped_soundcloud_urls"],
            scraped_other_urls=s["scraped_other_urls"],
            override_bandcamp_url=s.get("override_bandcamp_url"),
            override_soundcloud_url=s.get("override_soundcloud_url"),
            override_other_url=s.get("override_other_url"),
        )
        if bc_url is None and bc_check is None and bc_res.status in ("accepted", "review"):
            bc_url = bc_res.bandcamp_url
            bc_check = bc_res.bandcamp_check

        sp_genres_str = " · ".join(s["spotify_genres_list"]) if s["spotify_genres_list"] else None
        am_genres_str = " · ".join(am.apple_music_genres) if am.apple_music_genres else None
        display_genres = select_display_genres(
            s["spotify_genres_list"],
            am.apple_music_genres,
            override_genres=s.get("override_genres"),
            max_genres=3,
        )

        final_cid = promoted_cid_by_s2[cid]
        isrc_src = isrc_source_by_s2[cid]
        final_isrc = s["isrc"] or (final_cid if isrc_src == "apple_music" else None)

        media_rows.append(
            {
                "canonical_id": final_cid,
                "stage2_canonical_id": cid,
                "canonical_artist": s["canonical_artist"],
                "canonical_title": s["canonical_title"],
                "list_count": s["list_count"],
                "best_effective_rank": s["best_effective_rank"],
                "citing_sources": s["citing_sources"],
                "isrc": final_isrc,
                "isrc_source": isrc_src,
                "spotify_id": s["spotify_id"],
                "spotify_artist0_id": s["spotify_artist0_id"],
                "spotify_artist0_name": s["spotify_artist0_name"],
                "spotify_explicit": s["spotify_explicit"],
                "spotify_is_playable": s["spotify_is_playable"],
                "spotify_popularity": s["spotify_popularity"],
                "spotify_duration_ms": s["spotify_duration_ms"],
                "release_date": s["release_date"],
                "apple_music_url": am.apple_music_url,
                "apple_music_us_url": am.apple_music_us_url,
                "apple_track_id": am.track_id if am.apple_music_url else None,
                "apple_artist": am.apple_artist,
                "apple_title": am.apple_title,
                "apple_isrc": am.apple_isrc,
                "apple_duration_ms": am.apple_duration_ms,
                "apple_explicit": am.apple_explicit,
                "apple_status": am.status,
                "apple_match_source": am.match_source,
                "apple_heuristic_score": am.heuristic_score,
                "apple_jev_same_prob": am.jev_same_prob,
                "apple_jev_exact_prob": am.jev_exact_prob,
                "scraped_apple_check": am.scraped_apple_check,
                "apple_notes": am.notes,
                "youtube_music_id": ytm.youtube_music_id,
                "ytm_artist": ytm.ytm_artist,
                "ytm_title": ytm.ytm_title,
                "ytm_duration_s": ytm.ytm_duration_s,
                "ytm_explicit": ytm.ytm_explicit,
                "ytm_video_type": ytm.ytm_video_type,
                "ytm_embeddable": ytm.ytm_embeddable,
                "ytm_status": ytm.status,
                "ytm_heuristic_score": ytm.heuristic_score,
                "ytm_jev_same_prob": ytm.jev_same_prob,
                "ytm_jev_studio_prob": ytm.jev_studio_prob,
                "scraped_ytm_check": ytm.scraped_ytm_check,
                "ytm_notes": ytm.notes,
                "youtube_video_id": ytv.youtube_video_id,
                "ytv_channel": ytv.ytv_channel,
                "ytv_title": ytv.ytv_title,
                "ytv_duration_s": ytv.ytv_duration_s,
                "ytv_video_type": ytv.ytv_video_type,
                "ytv_embeddable": ytv.ytv_embeddable,
                "ytv_status": ytv.status,
                "ytv_heuristic_score": ytv.heuristic_score,
                "ytv_jev_same_prob": ytv.jev_same_prob,
                "ytv_jev_official_prob": ytv.jev_official_prob,
                "scraped_yt_check": ytv.scraped_yt_check,
                "ytv_notes": ytv.notes,
                "bandcamp_url": bc_url,
                "bandcamp_check": bc_check,
                "bandcamp_status": bc_res.status,
                "bandcamp_heuristic_score": bc_res.heuristic_score,
                "bandcamp_jev_same_prob": bc_res.jev_same_prob,
                "bandcamp_jev_exact_prob": bc_res.jev_exact_prob,
                "bandcamp_notes": bc_res.notes,
                "soundcloud_url": sc_url,
                "soundcloud_check": sc_check,
                "other_url": oth_url,
                "genres": display_genres,
                "spotify_artist0_genres": sp_genres_str,
                "apple_music_genres": am_genres_str,
                "scraped_apple_urls_raw": " | ".join(s["scraped_apple_music_urls"]) or None,
                "scraped_youtube_ids_raw": " | ".join(s["scraped_youtube_ids"]) or None,
                "scraped_bandcamp_urls_raw": " | ".join(s["scraped_bandcamp_urls"]) or None,
                "scraped_soundcloud_urls_raw": " | ".join(s["scraped_soundcloud_urls"]) or None,
            }
        )

        spotify_url = (
            f"https://open.spotify.com/track/{s['spotify_id']}" if s.get("spotify_id") else ""
        )
        combined_other_url = " | ".join(u for u in (bc_url, sc_url, oth_url) if u)

        if am.status == "review":
            review_rows.append(
                {
                    "canonical_id": final_cid,
                    "service": "apple_music",
                    "list_count": s["list_count"],
                    "best_effective_rank": s["best_effective_rank"],
                    "canonical_artist": s["canonical_artist"],
                    "canonical_title": s["canonical_title"],
                    "spotify_url": spotify_url,
                    "other_url": combined_other_url,
                    "candidate_id_or_url": am.apple_music_us_url or am.track_id or "",
                    "candidate_artist_or_channel": am.apple_artist or "",
                    "candidate_title": am.apple_title or "",
                    "scraped_value": " | ".join(s["scraped_apple_music_urls"]),
                    "heuristic_score": am.heuristic_score,
                    "jev_same_prob": am.jev_same_prob,
                    "jev_quality_prob": am.jev_exact_prob,
                    "reason": am.notes,
                }
            )
        if ytm.status == "review":
            cand_mid = ""
            m_cand = re.search(r"\[candidate=([A-Za-z0-9_-]{11})\]", ytm.notes)
            if m_cand:
                cand_mid = f"https://music.youtube.com/watch?v={m_cand.group(1)}"
            review_rows.append(
                {
                    "canonical_id": final_cid,
                    "service": "youtube_music",
                    "list_count": s["list_count"],
                    "best_effective_rank": s["best_effective_rank"],
                    "canonical_artist": s["canonical_artist"],
                    "canonical_title": s["canonical_title"],
                    "spotify_url": spotify_url,
                    "other_url": combined_other_url,
                    "candidate_id_or_url": cand_mid,
                    "candidate_artist_or_channel": ytm.ytm_artist or "",
                    "candidate_title": ytm.ytm_title or "",
                    "scraped_value": " | ".join(s["scraped_youtube_music_ids"]),
                    "heuristic_score": ytm.heuristic_score,
                    "jev_same_prob": ytm.jev_same_prob,
                    "jev_quality_prob": ytm.jev_studio_prob,
                    "reason": ytm.notes,
                }
            )
        if ytv.status == "review":
            cand_vid = ""
            m_vcand = re.search(r"\[candidate=([A-Za-z0-9_-]{11})\]", ytv.notes)
            if m_vcand:
                cand_vid = f"https://www.youtube.com/watch?v={m_vcand.group(1)}"
            review_rows.append(
                {
                    "canonical_id": final_cid,
                    "service": "youtube_video",
                    "list_count": s["list_count"],
                    "best_effective_rank": s["best_effective_rank"],
                    "canonical_artist": s["canonical_artist"],
                    "canonical_title": s["canonical_title"],
                    "spotify_url": spotify_url,
                    "other_url": combined_other_url,
                    "candidate_id_or_url": cand_vid,
                    "candidate_artist_or_channel": ytv.ytv_channel or "",
                    "candidate_title": ytv.ytv_title or "",
                    "scraped_value": " | ".join(
                        f"https://www.youtube.com/watch?v={x}" for x in s["scraped_youtube_ids"]
                    ),
                    "heuristic_score": ytv.heuristic_score,
                    "jev_same_prob": ytv.jev_same_prob,
                    "jev_quality_prob": ytv.jev_official_prob,
                    "reason": ytv.notes,
                }
            )
        if bc_res.status == "review":
            review_rows.append(
                {
                    "canonical_id": final_cid,
                    "service": "bandcamp",
                    "list_count": s["list_count"],
                    "best_effective_rank": s["best_effective_rank"],
                    "canonical_artist": s["canonical_artist"],
                    "canonical_title": s["canonical_title"],
                    "spotify_url": spotify_url,
                    "other_url": combined_other_url,
                    "candidate_id_or_url": bc_res.candidate_url or "",
                    "candidate_artist_or_channel": bc_res.candidate_artist or "",
                    "candidate_title": bc_res.candidate_title or "",
                    "scraped_value": " | ".join(s["scraped_bandcamp_urls"]),
                    "heuristic_score": bc_res.heuristic_score,
                    "jev_same_prob": bc_res.jev_same_prob,
                    "jev_quality_prob": bc_res.jev_exact_prob,
                    "reason": bc_res.notes,
                }
            )

    media_df = pd.DataFrame(media_rows)
    review_cols = [
        "canonical_id",
        "service",
        "list_count",
        "best_effective_rank",
        "canonical_artist",
        "canonical_title",
        "spotify_url",
        "other_url",
        "candidate_id_or_url",
        "candidate_artist_or_channel",
        "candidate_title",
        "scraped_value",
        "heuristic_score",
        "jev_same_prob",
        "jev_quality_prob",
        "reason",
    ]
    review_df = (
        pd.DataFrame(review_rows, columns=review_cols).sort_values(
            by=["list_count", "best_effective_rank", "service"],
            ascending=[False, True, True],
        )
        if review_rows
        else pd.DataFrame(columns=review_cols)
    ).reset_index(drop=True)

    return media_df, review_df, stats


def audit_media_hydration(media_df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Run 7 post-hydration verification & coverage audits across `media_df` (`03_media`)."""
    df = media_df.copy()

    def _cov_row(label: str, sub: pd.DataFrame) -> dict[str, Any]:
        n = len(sub)
        if n == 0:
            return {"subset": label, "songs": 0}
        has_isrc = int(sub["isrc"].notna().sum()) if "isrc" in sub.columns else 0
        has_sp = int(sub["spotify_id"].notna().sum())
        has_am = int(sub["apple_music_url"].notna().sum())
        has_ytm = int(sub["youtube_music_id"].notna().sum())
        has_ytv = int(sub["youtube_video_id"].notna().sum())
        has_any_yt = int((sub["youtube_music_id"].notna() | sub["youtube_video_id"].notna()).sum())
        has_bc = int(sub["bandcamp_url"].notna().sum())
        has_sc = int(sub["soundcloud_url"].notna().sum())
        has_oth = int(sub["other_url"].notna().sum())
        has_genre = int(sub["genres"].notna().sum())
        has_any_media = int(
            (
                sub["spotify_id"].notna()
                | sub["apple_music_url"].notna()
                | sub["youtube_music_id"].notna()
                | sub["youtube_video_id"].notna()
                | sub["bandcamp_url"].notna()
                | sub["soundcloud_url"].notna()
                | sub["other_url"].notna()
            ).sum()
        )
        return {
            "subset": label,
            "songs": n,
            "isrc": f"{has_isrc} ({100 * has_isrc / n:.1f}%)",
            "spotify": f"{has_sp} ({100 * has_sp / n:.1f}%)",
            "apple_music": f"{has_am} ({100 * has_am / n:.1f}%)",
            "ytm_audio": f"{has_ytm} ({100 * has_ytm / n:.1f}%)",
            "yt_official_video": f"{has_ytv} ({100 * has_ytv / n:.1f}%)",
            "any_youtube_embed": f"{has_any_yt} ({100 * has_any_yt / n:.1f}%)",
            "bandcamp": f"{has_bc} ({100 * has_bc / n:.1f}%)",
            "soundcloud": f"{has_sc} ({100 * has_sc / n:.1f}%)",
            "other_url": f"{has_oth} ({100 * has_oth / n:.1f}%)",
            "genres": f"{has_genre} ({100 * has_genre / n:.1f}%)",
            "any_playable_media": f"{has_any_media} ({100 * has_any_media / n:.1f}%)",
        }

    coverage_summary = pd.DataFrame(
        [
            _cov_row("All canonical songs", df),
            _cov_row("Multi-list songs (list_count >= 2)", df[df["list_count"] >= 2]),
            _cov_row("High-consensus songs (list_count >= 4)", df[df["list_count"] >= 4]),
            _cov_row("Non-Spotify songs", df[df["spotify_id"].isna()]),
        ]
    )

    orphan_songs = df[
        df["spotify_id"].isna()
        & df["apple_music_url"].isna()
        & df["youtube_music_id"].isna()
        & df["youtube_video_id"].isna()
        & df["bandcamp_url"].isna()
        & df["soundcloud_url"].isna()
        & df["other_url"].isna()
    ][
        [
            "canonical_id",
            "canonical_artist",
            "canonical_title",
            "list_count",
            "citing_sources",
        ]
    ].reset_index(drop=True)

    # Duration divergence audit (Spotify vs Apple Music > 10s, or Ref Audio vs YTM > 10s)
    ref_s = df["spotify_duration_ms"].fillna(df["apple_duration_ms"]) / 1000.0
    am_diff_s = (df["apple_duration_ms"] - df["spotify_duration_ms"]).abs() / 1000.0
    ytm_diff_s = (df["ytm_duration_s"] - ref_s).abs()
    dur_mask = (
        (df["apple_music_url"].notna() & df["spotify_duration_ms"].notna() & (am_diff_s > 10.0))
        | (df["youtube_music_id"].notna() & ref_s.notna() & (ytm_diff_s > 10.0))
    )
    duration_divergences = df[dur_mask][
        [
            "canonical_id",
            "canonical_artist",
            "canonical_title",
            "spotify_duration_ms",
            "apple_duration_ms",
            "ytm_duration_s",
            "ytv_duration_s",
            "apple_title",
            "ytm_title",
        ]
    ].reset_index(drop=True)

    apple_isrc_divergences = df[
        (df["apple_match_source"] == "isrc")
        & df["apple_music_url"].notna()
        & (df["apple_heuristic_score"] < 0.90)
    ][
        [
            "canonical_id",
            "canonical_artist",
            "canonical_title",
            "apple_artist",
            "apple_title",
            "apple_heuristic_score",
            "apple_jev_same_prob",
            "apple_notes",
        ]
    ].reset_index(drop=True)

    explicit_mismatches = df[
        (df["spotify_explicit"] == True)
        & (
            (df["apple_music_url"].notna() & (df["apple_explicit"] == False))
            | (df["youtube_music_id"].notna() & (df["ytm_explicit"] == False))
        )
    ][
        [
            "canonical_id",
            "canonical_artist",
            "canonical_title",
            "spotify_explicit",
            "apple_explicit",
            "ytm_explicit",
            "apple_title",
            "ytm_title",
        ]
    ].reset_index(drop=True)

    unembeddable_videos = df[
        (df["youtube_video_id"].notna() & (df["ytv_embeddable"] == False))
        | (df["youtube_music_id"].notna() & (df["ytm_embeddable"] == False))
    ][
        [
            "canonical_id",
            "canonical_artist",
            "canonical_title",
            "youtube_video_id",
            "ytv_embeddable",
            "youtube_music_id",
            "ytm_embeddable",
        ]
    ].reset_index(drop=True)

    scraped_summary_rows: list[dict[str, Any]] = []
    for col in ("scraped_apple_check", "scraped_yt_check", "bandcamp_check", "soundcloud_check"):
        if col in df.columns:
            vc = df[col].dropna().apply(lambda x: str(x).split("(", 1)[0]).value_counts()
            for bucket, cnt in vc.items():
                scraped_summary_rows.append({"check_column": col, "outcome": bucket, "count": int(cnt)})
    scraped_disagreements = pd.DataFrame(scraped_summary_rows)

    missing_genres = df[df["genres"].isna()][
        [
            "canonical_id",
            "canonical_artist",
            "canonical_title",
            "list_count",
            "citing_sources",
            "bandcamp_url",
            "soundcloud_url",
            "other_url",
            "youtube_video_id",
        ]
    ].reset_index(drop=True)

    return {
        "coverage_summary": coverage_summary,
        "orphan_songs": orphan_songs,
        "missing_genres": missing_genres,
        "duration_divergences": duration_divergences,
        "apple_isrc_divergences": apple_isrc_divergences,
        "explicit_mismatches": explicit_mismatches,
        "unembeddable_videos": unembeddable_videos,
        "scraped_disagreements": scraped_disagreements,
    }
