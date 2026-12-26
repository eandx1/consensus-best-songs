"""Discover, cache, and cross-check official publication playlists against Stage 2/3 matches.

Provides a read-only quality & link-recovery audit for Spotify, Apple Music, and YouTube playlists
embedded in saved publication HTML scrapes:
- Aligns playlist items to parsed citations by Track ID -> ISRC -> fuzzy artist+title similarity
  (robust to omitted Bandcamp-only songs, reversed #100..#1 ordering, and expanded playlists).
- Respects explicit ``"none"`` blocklists in ``media_overrides.csv`` so known bad label uploads are
  never re-suggested as missing links.
- Never auto-overwrites verified Stage 2/3 matches (protecting against playlist-compiler mistakes).
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import httpx
import pandas as pd
from rapidfuzz import fuzz
from ytmusicapi import YTMusic

from .apple_music import AppleMusicClient, to_geo_apple_music_url
from .cache import JsonDiskCache
from .media import load_stage3_overrides

_SPOTIFY_PLAYLIST_RE = re.compile(
    r"(?:https?://open\.spotify\.com/(embed/)?playlist/|spotify:playlist:)([A-Za-z0-9]{22})"
)
_APPLE_PLAYLIST_RE = re.compile(
    r"https?://(embed\.|geo\.)?music\.apple\.com/([a-z]{2})/playlist/(?:[^/\"'\s<>]+/)?(pl\.[A-Za-z0-9_-]+)"
)
_YOUTUBE_PLAYLIST_RE = re.compile(
    r"(?:youtube(?:-nocookie)?\.com|music\.youtube\.com)[^\"'\s<>]*?[?&]list=(PL[A-Za-z0-9_-]+|OLAK5uy_[A-Za-z0-9_-]+)"
)
_COMMENT_CONTEXT_RE = re.compile(
    r"\b(?:\d+\s+(?:minutes?|hours?|days?|weeks?)\s+ago|just\s+made\s+one|comment-body|disqus)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class DiscoveredPlaylist:
    """An official playlist embed or link found in a publication's saved HTML scrape."""

    source: str
    service: str  # "spotify" | "apple" | "youtube"
    playlist_id: str
    storefront: str = "us"
    is_embed: bool = False


def extract_playlists_from_html(source: str, html_text: str) -> list[DiscoveredPlaylist]:
    """Extract official Spotify, Apple Music, and YouTube playlist IDs from an article's HTML."""
    decoded = unquote(html_text)
    candidates_by_service: dict[str, list[DiscoveredPlaylist]] = {
        "spotify": [],
        "apple": [],
        "youtube": [],
    }
    seen: set[tuple[str, str]] = set()

    for m in _SPOTIFY_PLAYLIST_RE.finditer(decoded):
        is_emb = bool(m.group(1)) or "embed" in decoded[max(0, m.start() - 80) : m.start()].casefold()
        pid = m.group(2)
        ctx = re.sub(r"<[^>]+>", " ", decoded[max(0, m.start() - 160) : min(len(decoded), m.end() + 80)])
        if not is_emb and _COMMENT_CONTEXT_RE.search(ctx):
            continue
        if ("spotify", pid) not in seen:
            seen.add(("spotify", pid))
            candidates_by_service["spotify"].append(
                DiscoveredPlaylist(source=source, service="spotify", playlist_id=pid, is_embed=is_emb)
            )

    for m in _APPLE_PLAYLIST_RE.finditer(decoded):
        is_emb = (m.group(1) or "").casefold() == "embed."
        storefront = (m.group(2) or "us").lower()
        pid = m.group(3)
        ctx = re.sub(r"<[^>]+>", " ", decoded[max(0, m.start() - 160) : min(len(decoded), m.end() + 80)])
        if not is_emb and _COMMENT_CONTEXT_RE.search(ctx):
            continue
        if ("apple", pid) not in seen:
            seen.add(("apple", pid))
            candidates_by_service["apple"].append(
                DiscoveredPlaylist(
                    source=source,
                    service="apple",
                    playlist_id=pid,
                    storefront=storefront,
                    is_embed=is_emb,
                )
            )

    for m in _YOUTUBE_PLAYLIST_RE.finditer(decoded):
        pid = m.group(1)
        is_emb = "embed" in m.group(0).casefold()
        ctx = re.sub(r"<[^>]+>", " ", decoded[max(0, m.start() - 160) : min(len(decoded), m.end() + 80)])
        if not is_emb and _COMMENT_CONTEXT_RE.search(ctx):
            continue
        if ("youtube", pid) not in seen:
            seen.add(("youtube", pid))
            candidates_by_service["youtube"].append(
                DiscoveredPlaylist(source=source, service="youtube", playlist_id=pid, is_embed=is_emb)
            )

    # Keep the primary playlist per (source, service), preferring embedded iframes over inline links.
    selected: list[DiscoveredPlaylist] = []
    for svc in ("spotify", "apple", "youtube"):
        cands = candidates_by_service[svc]
        if not cands:
            continue
        embeds = [c for c in cands if c.is_embed]
        selected.append(embeds[0] if embeds else cands[0])
    return selected


def discover_playlists_from_scrapes(
    websites_manifest: Iterable[Mapping[str, Any]],
    scrapes_dir: Path,
) -> list[DiscoveredPlaylist]:
    """Scan all active saved HTML scrapes in ``websites_manifest`` for publication playlists."""
    by_src_svc: dict[tuple[str, str], DiscoveredPlaylist] = {}
    for entry in websites_manifest:
        source = str(entry.get("source") or "").strip()
        filename = str(entry.get("filename") or "").strip()
        if not source or not filename:
            continue
        html_path = scrapes_dir / filename
        if not html_path.exists():
            continue
        found = extract_playlists_from_html(
            source,
            html_path.read_text(encoding="utf-8", errors="ignore"),
        )
        for pl in found:
            key = (pl.source, pl.service)
            if key not in by_src_svc or (pl.is_embed and not by_src_svc[key].is_embed):
                by_src_svc[key] = pl
    return list(by_src_svc.values())


def _fetch_spotify_playlist(sp_client: Any, playlist_id: str) -> dict[str, Any]:
    tracks: list[dict[str, Any]] = []
    offset = 0
    while True:
        page = sp_client.playlist_items(
            playlist_id,
            limit=100,
            offset=offset,
            market="US",
            additional_types=("track",),
        )
        items = page.get("items") or []
        for idx, item in enumerate(items):
            tr = item.get("track")
            if not tr or not tr.get("id"):
                continue
            ext_ids = tr.get("external_ids") or {}
            artists = [str(a.get("name") or "").strip() for a in (tr.get("artists") or []) if a.get("name")]
            tracks.append(
                {
                    "position": offset + idx + 1,
                    "track_id": str(tr["id"]),
                    "isrc": str(ext_ids["isrc"]).strip().upper() if ext_ids.get("isrc") else None,
                    "title": str(tr.get("name") or "").strip(),
                    "artists": artists,
                    "artist_str": ", ".join(artists),
                    "album": str((tr.get("album") or {}).get("name") or "").strip(),
                    "duration_ms": tr.get("duration_ms"),
                    "explicit": bool(tr.get("explicit")),
                }
            )
        if not page.get("next") or len(items) == 0:
            break
        offset += len(items)
    return {"status": "ok", "track_count": len(tracks), "tracks": tracks}


def _fetch_apple_playlist(apple_client: AppleMusicClient, playlist_id: str) -> dict[str, Any]:
    tracks: list[dict[str, Any]] = []
    offset = 0
    while True:
        data = apple_client._get_json(f"playlists/{playlist_id}/tracks", {"limit": 100, "offset": offset})
        items = data.get("data") or []
        for idx, item in enumerate(items):
            attrs = item.get("attributes") or {}
            tid = str(item.get("id") or "").strip()
            url = str(attrs.get("url") or "").strip()
            if not tid:
                continue
            isrc_raw = attrs.get("isrc")
            tracks.append(
                {
                    "position": offset + idx + 1,
                    "track_id": tid,
                    "isrc": str(isrc_raw).strip().upper() if isrc_raw else None,
                    "title": str(attrs.get("name") or "").strip(),
                    "artist_str": str(attrs.get("artistName") or "").strip(),
                    "album": str(attrs.get("albumName") or "").strip(),
                    "url": url,
                    "geo_url": to_geo_apple_music_url(url) or url,
                    "duration_ms": attrs.get("durationInMillis"),
                    "explicit": str(attrs.get("contentRating") or "").casefold() == "explicit",
                }
            )
        if not data.get("next") or len(items) == 0:
            break
        offset += len(items)
    return {"status": "ok" if tracks else "empty_or_404", "track_count": len(tracks), "tracks": tracks}


def _fetch_youtube_playlist(ytm_client: YTMusic, playlist_id: str) -> dict[str, Any]:
    tracks: list[dict[str, Any]] = []
    try:
        pl = ytm_client.get_playlist(playlist_id, limit=None)
        for idx, tr in enumerate(pl.get("tracks") or []):
            vid = str(tr.get("videoId") or "").strip()
            if not vid:
                continue
            artists = [str(a.get("name") or "").strip() for a in (tr.get("artists") or []) if a.get("name")]
            tracks.append(
                {
                    "position": idx + 1,
                    "video_id": vid,
                    "title": str(tr.get("title") or "").strip(),
                    "artist_str": ", ".join(artists),
                    "duration_s": tr.get("duration_seconds"),
                    "video_type": tr.get("videoType"),
                }
            )
        if tracks:
            return {"status": "ok_ytm", "track_count": len(tracks), "tracks": tracks}
        ytm_err = "empty"
    except Exception as exc:  # noqa: BLE001
        ytm_err = str(exc)

    resp = httpx.get(
        f"https://www.youtube.com/playlist?list={playlist_id}",
        headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US,en;q=0.9"},
        follow_redirects=True,
        timeout=20.0,
    )
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", resp.text)
    if not m:
        return {"status": f"error({ytm_err})", "track_count": 0, "tracks": []}
    for idx, vm in enumerate(
        re.finditer(
            r'"playlistVideoRenderer":\{"videoId":"([A-Za-z0-9_-]{11})".*?"title":\{"runs":\[\{"text":"((?:\\.|[^"\\])*)"\}',
            m.group(1),
        )
    ):
        tracks.append(
            {
                "position": idx + 1,
                "video_id": vm.group(1),
                "title": json.loads(f'"{vm.group(2)}"'),
                "artist_str": "",
            }
        )
    return {"status": "ok_web" if tracks else f"empty({ytm_err})", "track_count": len(tracks), "tracks": tracks}


def fetch_publication_playlists(
    playlists: Iterable[DiscoveredPlaylist],
    *,
    cache: JsonDiskCache,
    sp_client: Any = None,
    apple_client: AppleMusicClient | None = None,
    ytm_client: YTMusic | None = None,
    offline_only: bool = False,
) -> dict[str, dict[str, Any]]:
    """Fetch and cache tracks for discovered publication playlists."""
    results: dict[str, dict[str, Any]] = {}
    for pl in playlists:
        key = f"{pl.source}::{pl.service}::{pl.playlist_id}"
        cached = cache.get(key)
        if isinstance(cached, dict) and (
            cached.get("track_count", 0) > 0
            or str(cached.get("status") or "").startswith("spotify_editorial_restricted")
        ):
            results[key] = cached
            continue

        if offline_only:
            if isinstance(cached, dict):
                results[key] = cached
            continue

        try:
            if pl.service == "spotify":
                if sp_client is None:
                    continue
                res = _fetch_spotify_playlist(sp_client, pl.playlist_id)
            elif pl.service == "apple":
                if apple_client is None:
                    continue
                prev_sf = getattr(apple_client, "storefront", "us")
                target_sf = (pl.storefront or prev_sf or "us").lower()
                try:
                    if target_sf != prev_sf:
                        apple_client.storefront = target_sf
                    res = _fetch_apple_playlist(apple_client, pl.playlist_id)
                finally:
                    if target_sf != prev_sf:
                        apple_client.storefront = prev_sf
            else:
                ytm = ytm_client or YTMusic()
                res = _fetch_youtube_playlist(ytm, pl.playlist_id)
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)
            if pl.service == "spotify" and pl.playlist_id.startswith("37i9dQZF1") and "404" in msg:
                status = "spotify_editorial_restricted_404"
            else:
                status = f"error: {type(exc).__name__}: {msg}"
            res = {"status": status, "track_count": 0, "tracks": []}

        res["source"] = pl.source
        res["service"] = pl.service
        res["playlist_id"] = pl.playlist_id
        cache.put(key, res)
        results[key] = res

    cache.save()
    return results


def _norm_text(val: object) -> str:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return ""
    text = str(val).casefold()
    text = re.sub(r"\b(?:feat\.?|ft\.?|featuring)\b", " ", text)
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def _pair_similarity(art_a: str, tit_a: str, art_b: str, tit_b: str) -> float:
    na1, nt1 = _norm_text(art_a), _norm_text(tit_a)
    na2, nt2 = _norm_text(art_b), _norm_text(tit_b)
    if not na1 or not nt1:
        return 0.0
    if not na2:
        return fuzz.token_set_ratio(f"{na1} {nt1}", nt2) / 100.0
    t_sim = max(
        fuzz.token_sort_ratio(nt1, nt2),
        fuzz.partial_ratio(nt1, nt2) if min(len(nt1), len(nt2)) >= 5 else 0.0,
    ) / 100.0
    a_sim = max(
        fuzz.token_set_ratio(na1, na2),
        fuzz.token_sort_ratio(na1, na2),
    ) / 100.0
    # Require both artist and title to have meaningful overlap to avoid matching a different song by a featured artist
    if min(a_sim, t_sim) < 0.45:
        return 0.0
    return 0.45 * a_sim + 0.55 * t_sim


def audit_playlists_against_matches(
    playlists_data: Mapping[str, Mapping[str, Any]],
    canonical_df: pd.DataFrame,
    media_df: pd.DataFrame,
    *,
    manual_overrides_csv: Path | None = None,
    media_overrides_csv: Path | None = None,
    min_fuzzy_similarity: float = 0.72,
) -> dict[str, pd.DataFrame]:
    """Cross-check cached publication playlists against Stage 2/3 canonical & media matches.

    Returns a dictionary of DataFrames:
    - ``summary``: Per-(source, service) counts of exact ID matches, same-ISRC matches,
      intentional ``none`` blocklists, newly recoverable missing links, and version differences.
    - ``recoverable_missing``: Songs missing a link on that platform where the publication's
      official playlist contains a high-similarity candidate (excluding ``none`` blocklists).
    - ``version_disagreements``: Songs where both our match and the publication's playlist have
      a link on that platform, with different ISRCs / video IDs.
    """
    overrides_by_cid = load_stage3_overrides(
        canonical_df,
        manual_overrides_csv=manual_overrides_csv,
        media_overrides_csv=media_overrides_csv,
    )
    med_by_cid: dict[str, pd.Series] = {}
    for _, m_row in media_df.iterrows():
        med_by_cid[str(m_row["canonical_id"])] = m_row
        s2_cid = m_row.get("stage2_canonical_id")
        if s2_cid is not None and not pd.isna(s2_cid):
            med_by_cid.setdefault(str(s2_cid), m_row)

    summary_rows: list[dict[str, Any]] = []
    recoveries: list[dict[str, Any]] = []
    disagreements: list[dict[str, Any]] = []

    for pl in sorted(playlists_data.values(), key=lambda x: (str(x.get("source")), str(x.get("service")))):
        pl_tracks = list(pl.get("tracks") or [])
        source = str(pl.get("source") or "")
        service = str(pl.get("service") or "")
        src_rows = canonical_df[canonical_df["source"] == source].to_dict(orient="records")
        if not src_rows:
            continue

        if not pl_tracks:
            summary_rows.append(
                {
                    "source": source,
                    "service": service,
                    "status": pl.get("status"),
                    "citations": len(src_rows),
                    "playlist_tracks": 0,
                    "exact_id": 0,
                    "same_isrc": 0,
                    "blocklisted_skip": 0,
                    "recoverable_missing": 0,
                    "version_diffs": 0,
                    "absent_from_playlist": len(src_rows),
                }
            )
            continue

        exact_id = 0
        same_isrc = 0
        blocklisted = 0
        recov = 0
        diffs = 0
        absent = 0

        by_tid = {str(t.get("track_id") or t.get("video_id")): t for t in pl_tracks if (t.get("track_id") or t.get("video_id"))}
        by_isrc = {str(t["isrc"]).upper(): t for t in pl_tracks if t.get("isrc")}

        # Track IDs/ISRCs already claimed by active matches on this service so another song doesn't false-match them
        claimed_positions: set[int] = set()
        for r in src_rows:
            cid = str(r["canonical_id"])
            if cid not in med_by_cid:
                continue
            m = med_by_cid[cid]
            if service == "spotify":
                tid = None if pd.isna(m.get("spotify_id")) else str(m["spotify_id"])
                isrc = None if pd.isna(m.get("isrc")) else str(m["isrc"]).upper()
                if tid and tid in by_tid:
                    claimed_positions.add(int(by_tid[tid]["position"]))
                elif tid and isrc and isrc in by_isrc:
                    claimed_positions.add(int(by_isrc[isrc]["position"]))
            elif service == "apple":
                aid = None if pd.isna(m.get("apple_track_id")) else str(m["apple_track_id"])
                aisrc = None if pd.isna(m.get("apple_isrc")) else str(m["apple_isrc"]).upper()
                sisrc = None if pd.isna(m.get("isrc")) else str(m["isrc"]).upper()
                if aid and aid in by_tid:
                    claimed_positions.add(int(by_tid[aid]["position"]))
                elif aid and aisrc and aisrc in by_isrc:
                    claimed_positions.add(int(by_isrc[aisrc]["position"]))
                elif aid and sisrc and sisrc in by_isrc:
                    claimed_positions.add(int(by_isrc[sisrc]["position"]))
            else:
                ytv = None if pd.isna(m.get("youtube_video_id")) else str(m["youtube_video_id"])
                ytm = None if pd.isna(m.get("youtube_music_id")) else str(m["youtube_music_id"])
                if ytv and ytv in by_tid:
                    claimed_positions.add(int(by_tid[ytv]["position"]))
                elif ytm and ytm in by_tid:
                    claimed_positions.add(int(by_tid[ytm]["position"]))

        for r in src_rows:
            cid = str(r["canonical_id"])
            if cid not in med_by_cid:
                continue
            m = med_by_cid[cid]
            m_cid_raw = m.get("canonical_id")
            m_cid = "" if (m_cid_raw is None or pd.isna(m_cid_raw)) else str(m_cid_raw).strip()
            ov = dict(overrides_by_cid.get(cid, {}))
            if m_cid and m_cid != cid and m_cid in overrides_by_cid:
                ov.update(overrides_by_cid[m_cid])

            if service == "spotify":
                our_id = None if pd.isna(m.get("spotify_id")) else str(m["spotify_id"])
                our_isrc = None if pd.isna(m.get("isrc")) else str(m["isrc"]).upper()
                is_blocklisted = False
                if our_id and our_id in by_tid:
                    exact_id += 1
                    continue
                if our_id and our_isrc and our_isrc in by_isrc:
                    same_isrc += 1
                    continue
            elif service == "apple":
                our_id = None if pd.isna(m.get("apple_track_id")) else str(m["apple_track_id"])
                our_aisrc = None if pd.isna(m.get("apple_isrc")) else str(m["apple_isrc"]).upper()
                our_isrc = our_aisrc or (None if pd.isna(m.get("isrc")) else str(m["isrc"]).upper())
                is_blocklisted = str(ov.get("apple_music_url") or "").casefold() == "none"
                if our_id and our_id in by_tid:
                    exact_id += 1
                    continue
                if our_id and ((our_aisrc and our_aisrc in by_isrc) or (our_isrc and our_isrc in by_isrc)):
                    same_isrc += 1
                    continue
            else:
                ytv = None if pd.isna(m.get("youtube_video_id")) else str(m["youtube_video_id"])
                ytm = None if pd.isna(m.get("youtube_music_id")) else str(m["youtube_music_id"])
                our_id = ytv or ytm
                our_isrc = None
                is_blocklisted = False
                if (ytv and ytv in by_tid) or (ytm and ytm in by_tid):
                    exact_id += 1
                    continue

            # Match missing/diverging citations by cross-platform ISRC first, then fuzzy similarity
            best_t: dict[str, Any] | None = None
            best_s = 0.0
            if not our_id and our_isrc and our_isrc in by_isrc:
                cand_by_isrc = by_isrc[our_isrc]
                if int(cand_by_isrc["position"]) not in claimed_positions:
                    best_t = cand_by_isrc
                    best_s = 1.0

            if best_t is None:
                for t in pl_tracks:
                    if int(t["position"]) in claimed_positions:
                        continue
                    s1 = _pair_similarity(
                        str(r["canonical_artist"]),
                        str(r["canonical_title"]),
                        str(t.get("artist_str") or ""),
                        str(t.get("title") or ""),
                    )
                    s2 = _pair_similarity(
                        str(r.get("original_artist") or ""),
                        str(r.get("original_title") or ""),
                        str(t.get("artist_str") or ""),
                        str(t.get("title") or ""),
                    )
                    sc = max(s1, s2)
                    if sc > best_s:
                        best_s = sc
                        best_t = t

            if best_t is not None and best_s >= min_fuzzy_similarity:
                cand_id = str(best_t.get("track_id") or best_t.get("video_id") or "")
                cand_url = str(best_t.get("geo_url") or best_t.get("url") or cand_id)
                if service == "youtube":
                    ytv_none = str(ov.get("youtube_video_id") or "").casefold() == "none"
                    ytm_none = str(ov.get("youtube_music_id") or "").casefold() == "none"
                    vtype = str(best_t.get("video_type") or "")
                    if (ytv_none and ytm_none) or (vtype == "MUSIC_VIDEO_TYPE_ATV" and ytm_none and ytv is None) or (vtype != "MUSIC_VIDEO_TYPE_ATV" and ytv_none):
                        is_blocklisted = True
                if is_blocklisted:
                    blocklisted += 1
                elif not our_id or (service == "youtube" and pd.isna(m.get("youtube_video_id")) and best_t.get("video_type") == "MUSIC_VIDEO_TYPE_OMV"):
                    recov += 1
                    recoveries.append(
                        {
                            "source": source,
                            "service": service,
                            "rank": r.get("rank"),
                            "canonical_id": cid,
                            "canonical_artist": r["canonical_artist"],
                            "canonical_title": r["canonical_title"],
                            "playlist_artist": best_t.get("artist_str"),
                            "playlist_title": best_t.get("title"),
                            "candidate_id_or_url": cand_url if service == "apple" else cand_id,
                            "candidate_isrc": best_t.get("isrc"),
                            "video_type": best_t.get("video_type"),
                            "similarity": round(best_s, 3),
                        }
                    )
                else:
                    diffs += 1
                    disagreements.append(
                        {
                            "source": source,
                            "service": service,
                            "rank": r.get("rank"),
                            "canonical_id": cid,
                            "canonical_artist": r["canonical_artist"],
                            "canonical_title": r["canonical_title"],
                            "our_id": our_id,
                            "our_isrc": our_isrc,
                            "playlist_artist": best_t.get("artist_str"),
                            "playlist_title": best_t.get("title"),
                            "playlist_id_or_url": cand_url if service == "apple" else cand_id,
                            "playlist_isrc": best_t.get("isrc"),
                            "video_type": best_t.get("video_type"),
                            "similarity": round(best_s, 3),
                        }
                    )
            else:
                absent += 1

        summary_rows.append(
            {
                "source": source,
                "service": service,
                "status": pl.get("status"),
                "citations": len(src_rows),
                "playlist_tracks": len(pl_tracks),
                "exact_id": exact_id,
                "same_isrc": same_isrc,
                "blocklisted_skip": blocklisted,
                "recoverable_missing": recov,
                "version_diffs": diffs,
                "absent_from_playlist": absent,
            }
        )

    return {
        "summary": pd.DataFrame(summary_rows),
        "recoverable_missing": pd.DataFrame(recoveries),
        "version_disagreements": pd.DataFrame(disagreements),
    }
