"""Batch Spotify primary-artist genre hydration, track duration lookup, and genre formatting."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

import spotipy

from .cache import JsonDiskCache
from .spotify import SpotifyCache

_ACRONYM_FIXES: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(rf"\b{re.escape(word)}\b"), replacement)
    for word, replacement in (
        ("Idm", "IDM"),
        ("Uk", "UK"),
        ("Edm", "EDM"),
        ("Ebm", "EBM"),
        ("Mpb", "MPB"),
        ("Diy", "DIY"),
        ("Dnb", "DnB"),
        ("Aor", "AOR"),
        ("Nyhc", "NYHC"),
        ("Nyc", "NYC"),
        ("Dj", "DJ"),
        ("Us", "US"),
    )
)


_LOWERCASE_CONNECTORS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(rf"(?<=\S)\s+{re.escape(word)}\s+(?=\S)"), f" {replacement} ")
    for word, replacement in (
        ("And", "and"),
        ("En", "en"),
        ("Y", "y"),
        ("Of", "of"),
    )
)

_CANONICAL_GENRE_SYNONYMS: dict[str, str] = {
    "urbano latino": "Urbano Latino",
    "singer/songwriter": "Singer-Songwriter",
    "singer-songwriter": "Singer-Songwriter",
    "drum and bass": "Drum and Bass",
    "drum'n'bass": "Drum and Bass",
    "drum & bass": "Drum and Bass",
    "reggae en español": "Reggae en Español",
    "afro-beat": "Afrobeat",
    "afro-pop": "Afropop",
    "pop latino": "Latin Pop",
    "electronica": "Electronic",
    "rock y alternativo": "Latin Alternative",
    "prog-rock": "Progressive Rock",
    "hip hop": "Hip-Hop",
    "hip-hop": "Hip-Hop",
}

_HIP_HOP_RE = re.compile(r"\bHip[\s-]+Hop\b", re.IGNORECASE)


def fix_genre_casing(genre: str) -> str:
    """Title-case/normalize a genre string and restore standard music acronyms & canonical spellings."""
    cleaned = " ".join(genre.strip().split())
    if not cleaned:
        return ""
    direct = _CANONICAL_GENRE_SYNONYMS.get(cleaned.casefold())
    if direct is not None:
        return direct
    titled = cleaned.title()
    # Fix possessive apostrophe-S turned into `'S` by Python's `.title()` (e.g. `Children'S Music`)
    titled = re.sub(r"([A-Za-z])'S\b", r"\1's", titled)
    for pattern, replacement in _LOWERCASE_CONNECTORS:
        titled = pattern.sub(replacement, titled)
    for pattern, replacement in _ACRONYM_FIXES:
        titled = pattern.sub(replacement, titled)
    titled = _HIP_HOP_RE.sub("Hip-Hop", titled)
    return _CANONICAL_GENRE_SYNONYMS.get(titled.casefold(), titled)


def _expand_genre_components(raw_genre: str, *, preserve_apple_case: bool = False) -> list[str]:
    """Normalize one raw genre tag, splitting compound `A/B` tags (after `Singer/Songwriter` mapping)."""
    cleaned = " ".join(str(raw_genre).strip().split())
    if not cleaned or cleaned.casefold() == "music":
        return []
    direct = _CANONICAL_GENRE_SYNONYMS.get(cleaned.casefold())
    if direct is not None:
        return [direct]
    parts = [p.strip() for p in cleaned.split("/") if p.strip()] if "/" in cleaned else [cleaned]
    resolved: list[str] = []
    for part in parts:
        if part.casefold() == "music":
            continue
        syn = _CANONICAL_GENRE_SYNONYMS.get(part.casefold())
        if syn is not None:
            resolved.append(syn)
            continue
        if preserve_apple_case:
            words = part.split()
            has_unexpected_lower = any(
                w[:1].islower()
                for idx, w in enumerate(words)
                if idx == 0 or w.casefold() not in ("y", "en", "de", "and", "of")
            )
            norm = fix_genre_casing(part) if has_unexpected_lower else _HIP_HOP_RE.sub("Hip-Hop", part)
            resolved.append(_CANONICAL_GENRE_SYNONYMS.get(norm.casefold(), norm))
        else:
            resolved.append(fix_genre_casing(part))
    return [r for r in resolved if r]


def format_spotify_genres(raw_genres: list[str] | None) -> list[str]:
    """Clean, deduplicate, and format a list of raw Spotify artist genres."""
    if not raw_genres:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for g in raw_genres:
        for fixed in _expand_genre_components(str(g), preserve_apple_case=False):
            if fixed.casefold() not in seen:
                seen.add(fixed.casefold())
                out.append(fixed)
    return out


def format_apple_music_genres(raw_genres: list[str] | None) -> list[str]:
    """Filter generic `'Music'` tags, split slash compounds, and normalize Apple Music `genreNames`."""
    if not raw_genres:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for g in raw_genres:
        for fixed in _expand_genre_components(str(g), preserve_apple_case=True):
            if fixed.casefold() not in seen:
                seen.add(fixed.casefold())
                out.append(fixed)
    return out


_APPLE_REDUNDANCY_STEMS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("hip-hop", "rap"), ("hip-hop", "rap")),
    (("pop",), ("pop",)),
    (("rock",), ("rock",)),
    (("country",), ("country",)),
    (("electronic",), ("electronic", "electro")),
    (("r&b",), ("r&b",)),
    (("metal",), ("metal",)),
    (("punk",), ("punk",)),
    (("folk",), ("folk",)),
    (("jazz",), ("jazz",)),
    (("latin",), ("latin",)),
)

_DANCE_WORD_RE = re.compile(r"\bdance\b", re.IGNORECASE)


def _is_apple_genre_redundant(apple_genre: str, existing_genres: list[str]) -> bool:
    """Return True if an Apple Music main genre is generic (`Alternative`) or covered by `existing_genres`."""
    am_cf = apple_genre.strip().casefold()
    if not am_cf or am_cf == "alternative":
        return True
    existing_cfs = [g.casefold() for g in existing_genres]
    if am_cf in existing_cfs:
        return True
    joined_existing = " | ".join(existing_cfs)
    for am_needles, sp_needles in _APPLE_REDUNDANCY_STEMS:
        if any(n in am_cf for n in am_needles) and any(sn in joined_existing for sn in sp_needles):
            return True
    return bool(_DANCE_WORD_RE.search(am_cf) and _DANCE_WORD_RE.search(joined_existing))


def select_display_genres(
    spotify_genres: list[str] | str | None,
    apple_music_genres: list[str] | str | None,
    *,
    override_genres: str | None = None,
    max_genres: int = 3,
    max_chars: int = 38,
) -> str | None:
    """Choose up to `max_genres` display genres (`' · '`-joined) within `max_chars`.

    Uses Spotify `artist0` genres as primary, supplements with Apple Music's main track genre
    when non-redundant (dropping Apple's catch-all `'Alternative'` and substring family overlaps),
    and falls back to Apple Music genres when Spotify has none.
    """
    if override_genres is not None:
        ov = override_genres.strip()
        if ov.casefold() == "none":
            return None
        if ov:
            return ov

    def _split_tags(val: list[str] | str | None, is_apple: bool = False) -> list[str]:
        if not val:
            return []
        if isinstance(val, str):
            parts = [p.strip() for p in val.split("·") if p.strip()]
        else:
            parts = [str(p).strip() for p in val if str(p).strip()]
        if is_apple:
            return format_apple_music_genres(parts)
        return format_spotify_genres(parts)

    sp_list = _split_tags(spotify_genres, is_apple=False)
    am_list = _split_tags(apple_music_genres, is_apple=True)

    selected: list[str] = []

    def _try_append(tag: str) -> None:
        if len(selected) >= max_genres:
            return
        trial = " · ".join([*selected, tag])
        if not selected or max_chars <= 0 or len(trial) <= max_chars:
            selected.append(tag)

    if sp_list:
        for tag in sp_list:
            _try_append(tag)
        if am_list and len(selected) < max_genres:
            am_main = am_list[0]
            if not _is_apple_genre_redundant(am_main, selected):
                _try_append(am_main)
    elif am_list:
        for tag in am_list:
            _try_append(tag)

    return " · ".join(selected) if selected else None


def fetch_spotify_artist_genres_batch(
    sp: spotipy.Spotify | None,
    artist_ids: list[str],
    artist_cache: JsonDiskCache,
    stats: Counter[str],
    *,
    batch_size: int = 50,
) -> dict[str, list[str]]:
    """Fetch Spotify artist objects in batches of up to 50 and return `{artist_id: formatted_genres}`."""
    unique_ids: list[str] = []
    seen: set[str] = set()
    for aid in artist_ids:
        cleaned = str(aid or "").strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            unique_ids.append(cleaned)

    resolved: dict[str, list[str]] = {}
    missing_ids: list[str] = []

    for aid in unique_ids:
        key = f"artist:{aid}"
        if artist_cache.has(key):
            stats["spotify_artist_cache_hits"] += 1
            payload = artist_cache.get(key)
            resolved[aid] = format_spotify_genres((payload or {}).get("genres"))
        elif artist_cache.has(aid):
            # Backward compatibility with bare artist ID keys
            stats["spotify_artist_cache_hits"] += 1
            payload = artist_cache.get(aid)
            resolved[aid] = format_spotify_genres((payload or {}).get("genres"))
        else:
            missing_ids.append(aid)

    if missing_ids:
        if sp is None:
            stats["spotify_artist_offline_misses"] += len(missing_ids)
            for aid in missing_ids:
                resolved[aid] = []
        else:
            for start in range(0, len(missing_ids), batch_size):
                chunk = missing_ids[start : start + batch_size]
                stats["spotify_artist_batch_calls"] += 1
                resp = sp.artists(chunk) or {"artists": []}
                returned_artists = resp.get("artists") or []
                batch_updates: dict[str, Any] = {}
                returned_by_id: dict[str, dict[str, Any]] = {}
                for artist_obj in returned_artists:
                    if artist_obj and artist_obj.get("id"):
                        returned_by_id[str(artist_obj["id"])] = artist_obj

                for aid in chunk:
                    obj = returned_by_id.get(aid)
                    batch_updates[f"artist:{aid}"] = obj
                    resolved[aid] = format_spotify_genres((obj or {}).get("genres"))
                    if obj is None:
                        stats["spotify_artist_not_found"] += 1

                artist_cache.put_many(batch_updates)
                artist_cache.save()

    return resolved


def fetch_spotify_track_durations_batch(
    sp: spotipy.Spotify | None,
    spotify_ids: list[str],
    spotify_cache: SpotifyCache,
    stats: Counter[str],
    *,
    market: str = "US",
    batch_size: int = 50,
) -> dict[str, int]:
    """Return `{spotify_id: duration_ms}` from `SpotifyCache`, batch-fetching any uncached IDs via `sp.tracks`."""
    unique_ids: list[str] = []
    seen: set[str] = set()
    for sid in spotify_ids:
        cleaned = str(sid or "").strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            unique_ids.append(cleaned)

    durations: dict[str, int] = {}
    missing_ids: list[str] = []

    for sid in unique_ids:
        cached = spotify_cache.get(f"id:{sid}")
        if cached is not None:
            stats["spotify_duration_cache_hits"] += 1
            items = (cached.get("tracks") or {}).get("items") or []
            if items and items[0] and items[0].get("duration_ms"):
                durations[sid] = int(items[0]["duration_ms"])
        else:
            missing_ids.append(sid)

    if missing_ids and sp is not None:
        for start in range(0, len(missing_ids), batch_size):
            chunk = missing_ids[start : start + batch_size]
            stats["spotify_tracks_batch_calls"] += 1
            resp = sp.tracks(chunk, market=market) or {"tracks": []}
            returned = resp.get("tracks") or []
            by_id_or_linked: dict[str, dict[str, Any]] = {}
            for r_item in returned:
                if isinstance(r_item, dict):
                    if r_item.get("id"):
                        by_id_or_linked[str(r_item["id"])] = r_item
                    linked_id = (r_item.get("linked_from") or {}).get("id")
                    if linked_id:
                        by_id_or_linked[str(linked_id)] = r_item

            positional_ok = len(returned) == len(chunk)
            for idx, sid in enumerate(chunk):
                item: dict[str, Any] | None = None
                if positional_ok:
                    pos_cand = returned[idx]
                    if isinstance(pos_cand, dict):
                        item = pos_cand
                if item is None:
                    item = by_id_or_linked.get(sid)

                if item is not None:
                    payload = {"tracks": {"items": [item]}}
                    spotify_cache.put(f"id:{sid}", payload)
                    item_id = str(item.get("id") or "").strip()
                    if item_id and item_id != sid:
                        spotify_cache.put(f"id:{item_id}", payload)
                    if item.get("duration_ms"):
                        durations[sid] = int(item["duration_ms"])
                else:
                    spotify_cache.put(f"id:{sid}", {"tracks": {"items": []}})
            spotify_cache.save()
    elif missing_ids:
        stats["spotify_duration_offline_misses"] += len(missing_ids)

    return durations
