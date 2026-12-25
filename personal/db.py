"""SQLite WAL state store, live `data.json` merger, ID healer, and exporters for `personal/`."""

from __future__ import annotations

import csv
from datetime import UTC, datetime
import io
import json
from pathlib import Path
import re
import sqlite3
from typing import Any

from consensus_songs.ranking import DEFAULT_CURVE_POSITION, load_data_json, rank_songs
from consensus_songs.schema import DataJson, Song

from btl import (
    BTLRankingResult,
    ComparisonRecord,
    ContenderInput,
    fit_btl_ranking,
    select_next_pair,
)

VALID_BUCKETS = frozenset({"unheard", "soty", "loved", "liked", "meh", "nope"})
VALID_OUTCOMES = frozenset({"a", "b", "tie", "skip"})
DEFAULT_CONTENDER_BUCKETS = ("soty", "loved")
EXTENDED_CONTENDER_BUCKETS = ("soty", "loved", "liked")

_NORM_RE = re.compile(r"[^\w]+", re.UNICODE)


def normalize_key(text: str) -> str:
    """Normalize an artist or title string for deterministic fallback-ID healing."""
    return _NORM_RE.sub(" ", (text or "").lower()).strip()


def _utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _escape_csv_field(val: Any) -> str:
    s = "" if val is None else str(val)
    if any(ch in s for ch in (",", '"', "\n", "\r")):
        return '"' + s.replace('"', '""') + '"'
    return s


def _compute_max_ranked_slots(payload: DataJson) -> dict[str, int]:
    """Return the highest numbered rank slot observed per source for hybrid badge labels."""
    slots: dict[str, int] = {}
    for song in payload.songs:
        for cit in song.sources:
            if not cit.uses_shadow_rank and cit.rank is not None:
                r_int = round(float(cit.rank))
                if r_int > slots.get(cit.name, 0):
                    slots[cit.name] = r_int
    return slots


def _format_rank_value(rank: float | None) -> str:
    if rank is None:
        return ""
    f_val = float(rank)
    rounded = round(f_val, 4)
    return str(int(rounded)) if rounded.is_integer() else f"{rounded:g}"


class PersonalStore:
    """Manages per-year personal SQLite state merged live against `site/data/<year>/data.json`."""

    def __init__(self, *, year: int, data_json_path: Path, db_path: Path) -> None:
        self.year = year
        self.data_json_path = data_json_path
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.backups_dir = self.db_path.parent / "backups"
        self.backups_dir.mkdir(parents=True, exist_ok=True)

        self.payload: DataJson = load_data_json(self.data_json_path)
        self.songs_by_id: dict[str, Song] = {s.id: s for s in self.payload.songs}
        self._max_ranked_slots: dict[str, int] = _compute_max_ranked_slots(self.payload)
        self._consensus_cache: dict[int, tuple[dict[str, int], dict[str, float]]] = {}

        self._init_schema()
        self.healed_ids: list[tuple[str, str]] = self.heal_fallback_ids()

    @property
    def default_curve_position(self) -> int:
        """Default Consensus curve position configured in `data.json` (e.g. 25)."""
        raw = getattr(self.payload.config.ranking, "curve_position", DEFAULT_CURVE_POSITION)
        return max(0, min(100, int(round(float(raw)))))

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS tracks (
                    song_id        TEXT PRIMARY KEY,
                    artist_norm    TEXT NOT NULL,
                    title_norm     TEXT NOT NULL,
                    bucket         TEXT NOT NULL DEFAULT 'unheard',
                    revisit        INTEGER NOT NULL DEFAULT 0,
                    start_sec      INTEGER,
                    pinned_rank    INTEGER,
                    notes          TEXT NOT NULL DEFAULT '',
                    listen_count   INTEGER NOT NULL DEFAULT 0,
                    updated_at     TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS comparisons (
                    id             INTEGER PRIMARY KEY AUTOINCREMENT,
                    song_a_id      TEXT NOT NULL,
                    song_b_id      TEXT NOT NULL,
                    outcome        TEXT NOT NULL,
                    sprint_id      TEXT,
                    created_at     TEXT NOT NULL,
                    undone         INTEGER NOT NULL DEFAULT 0
                );

                CREATE INDEX IF NOT EXISTS idx_comparisons_active
                ON comparisons(undone, id);
                """
            )

    def reload_data_json(self) -> dict[str, Any]:
        """Re-read `site/data/<year>/data.json` from disk and heal any upgraded fallback IDs."""
        self.payload = load_data_json(self.data_json_path)
        self.songs_by_id = {s.id: s for s in self.payload.songs}
        self._max_ranked_slots = _compute_max_ranked_slots(self.payload)
        self._consensus_cache.clear()
        healed = self.heal_fallback_ids()
        self.healed_ids.extend(healed)
        return {
            "year": self.year,
            "catalog_songs": len(self.songs_by_id),
            "healed_ids": [{"old_id": old, "new_id": new} for old, new in healed],
        }

    def heal_fallback_ids(self) -> list[tuple[str, str]]:
        """Migrate orphaned fallback `song_id`s when a song later acquires a canonical ISRC."""
        norm_to_ids: dict[tuple[str, str], list[str]] = {}
        for song in self.payload.songs:
            key = (normalize_key(song.artist), normalize_key(song.name))
            norm_to_ids.setdefault(key, []).append(song.id)

        migrated: list[tuple[str, str]] = []
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT song_id, artist_norm, title_norm FROM tracks"
            ).fetchall()
            existing_track_ids = {str(r["song_id"]) for r in rows}

            for r in rows:
                old_id = str(r["song_id"])
                if old_id in self.songs_by_id:
                    continue
                candidates = norm_to_ids.get((str(r["artist_norm"]), str(r["title_norm"])), [])
                available = [cid for cid in candidates if cid not in existing_track_ids]
                if len(available) == 1:
                    new_id = available[0]
                    conn.execute(
                        "UPDATE tracks SET song_id = ?, updated_at = ? WHERE song_id = ?",
                        (new_id, _utc_now_iso(), old_id),
                    )
                    conn.execute(
                        "UPDATE comparisons SET song_a_id = ? WHERE song_a_id = ?",
                        (new_id, old_id),
                    )
                    conn.execute(
                        "UPDATE comparisons SET song_b_id = ? WHERE song_b_id = ?",
                        (new_id, old_id),
                    )
                    existing_track_ids.remove(old_id)
                    existing_track_ids.add(new_id)
                    migrated.append((old_id, new_id))
        return migrated

    def _consensus_maps(
        self, curve_position: int | None = None
    ) -> tuple[dict[str, int], dict[str, float]]:
        resolved = self.default_curve_position if curve_position is None else curve_position
        clamped = max(0, min(100, int(round(resolved))))
        cached = self._consensus_cache.get(clamped)
        if cached is not None:
            return cached
        ranked = rank_songs(self.payload, curve_position=float(clamped))
        rank_map = {item.song.id: item.rank for item in ranked}
        score_map = {item.song.id: item.normalized_score for item in ranked}
        self._consensus_cache[clamped] = (rank_map, score_map)
        return rank_map, score_map

    def _serialize_song(
        self,
        song: Song,
        track_row: sqlite3.Row | None,
        *,
        consensus_rank: int,
        consensus_score: float,
    ) -> dict[str, Any]:
        sources_cfg = self.payload.config.sources
        citations = []
        for cit in song.sources:
            src_cfg = sources_cfg.get(cit.name)
            uses_shadow = bool(cit.uses_shadow_rank)
            card_name = (
                src_cfg.card_name
                if src_cfg and src_cfg.card_name
                else cit.name
            )
            if uses_shadow:
                if src_cfg and src_cfg.badge_label:
                    badge_label = src_cfg.badge_label
                elif src_cfg:
                    top_n = (
                        src_cfg.song_count
                        if src_cfg.type == "unranked"
                        else (self._max_ranked_slots.get(cit.name) or src_cfg.song_count)
                    )
                    badge_label = f"Top {top_n}"
                else:
                    badge_label = "Unranked"
            else:
                rank_str = _format_rank_value(cit.rank)
                badge_label = f"#{rank_str}" if rank_str else ""

            citations.append(
                {
                    "name": cit.name,
                    "card_name": card_name,
                    "full_name": (src_cfg.full_name if src_cfg and src_cfg.full_name else cit.name),
                    "rank": cit.rank,
                    "uses_shadow_rank": uses_shadow,
                    "shadow_rank": (src_cfg.shadow_rank if src_cfg else None),
                    "badge_label": badge_label,
                    "quote": cit.quote,
                    "review_url": cit.review_url or (src_cfg.url if src_cfg else None),
                }
            )

        return {
            "id": song.id,
            "artist": song.artist,
            "name": song.name,
            "genres": song.genres or "",
            "list_count": song.list_count,
            "consensus_rank": consensus_rank,
            "consensus_score": round(consensus_score, 4),
            "media": song.media.model_dump(exclude_none=True),
            "sources": citations,
            "bucket": str(track_row["bucket"]) if track_row else "unheard",
            "revisit": bool(track_row["revisit"]) if track_row else False,
            "start_sec": track_row["start_sec"] if track_row else None,
            "pinned_rank": track_row["pinned_rank"] if track_row else None,
            "notes": str(track_row["notes"]) if track_row else "",
            "listen_count": int(track_row["listen_count"]) if track_row else 0,
            "updated_at": str(track_row["updated_at"]) if track_row else None,
        }

    def get_catalog_state(self, *, curve_position: int | None = None) -> dict[str, Any]:
        """Return full catalog merged with personal triage state and progress counters."""
        resolved_curve = (
            self.default_curve_position
            if curve_position is None
            else max(0, min(100, int(round(curve_position))))
        )
        rank_map, score_map = self._consensus_maps(resolved_curve)
        with self._connect() as conn:
            track_rows = {
                str(r["song_id"]): r
                for r in conn.execute("SELECT * FROM tracks").fetchall()
            }
            comp_count = int(
                conn.execute(
                    "SELECT COUNT(*) FROM comparisons WHERE undone = 0 AND outcome != 'skip'"
                ).fetchone()[0]
            )

        songs_out: list[dict[str, Any]] = []
        bucket_counts = {b: 0 for b in ("unheard", "soty", "loved", "liked", "meh", "nope")}
        revisit_count = 0
        top100_heard = 0

        ordered_songs = sorted(
            self.payload.songs,
            key=lambda s: (rank_map.get(s.id, 999999), s.artist, s.name),
        )

        for song in ordered_songs:
            c_rank = rank_map.get(song.id, 999999)
            c_score = score_map.get(song.id, 0.0)
            row = track_rows.get(song.id)
            item = self._serialize_song(
                song, row, consensus_rank=c_rank, consensus_score=c_score
            )
            b = item["bucket"]
            bucket_counts[b] = bucket_counts.get(b, 0) + 1
            if item["revisit"]:
                revisit_count += 1
            if c_rank <= 100 and b != "unheard":
                top100_heard += 1
            songs_out.append(item)

        total = len(songs_out)
        heard = total - bucket_counts["unheard"]
        return {
            "year": self.year,
            "curve_position": resolved_curve,
            "default_curve_position": self.default_curve_position,
            "total_songs": total,
            "heard_songs": heard,
            "top100_heard": top100_heard,
            "revisit_count": revisit_count,
            "bucket_counts": bucket_counts,
            "active_comparisons": comp_count,
            "publications": sorted(self.payload.config.sources.keys()),
            "songs": songs_out,
        }

    def update_track(
        self,
        song_id: str,
        *,
        bucket: str | None = None,
        revisit: bool | None = None,
        start_sec: int | None | str = "__keep__",
        pinned_rank: int | None | str = "__keep__",
        notes: str | None = None,
        increment_listen: bool = False,
    ) -> dict[str, Any]:
        """Create or update personal listening metadata for a song."""
        song = self.songs_by_id.get(song_id)
        if song is None:
            raise KeyError(f"Unknown song_id: {song_id}")
        if bucket is not None and bucket not in VALID_BUCKETS:
            raise ValueError(f"Invalid bucket: {bucket!r}")

        now = _utc_now_iso()
        a_norm = normalize_key(song.artist)
        t_norm = normalize_key(song.name)

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM tracks WHERE song_id = ?", (song_id,)
            ).fetchone()

            cur_bucket = str(existing["bucket"]) if existing else "unheard"
            cur_revisit = int(existing["revisit"]) if existing else 0
            cur_start = existing["start_sec"] if existing else None
            cur_pin = existing["pinned_rank"] if existing else None
            cur_notes = str(existing["notes"]) if existing else ""
            cur_listens = int(existing["listen_count"]) if existing else 0

            new_bucket = bucket if bucket is not None else cur_bucket
            new_revisit = int(bool(revisit)) if revisit is not None else cur_revisit

            if start_sec == "__keep__":
                new_start = cur_start
            elif start_sec is None or start_sec == "":
                new_start = None
            else:
                new_start = max(0, int(start_sec))

            if pinned_rank == "__keep__":
                new_pin = cur_pin
            elif pinned_rank is None or pinned_rank == "" or int(pinned_rank) <= 0:
                new_pin = None
            else:
                new_pin = int(pinned_rank)

            new_notes = notes if notes is not None else cur_notes
            new_listens = cur_listens + (
                1
                if increment_listen or (cur_bucket == "unheard" and new_bucket != "unheard")
                else 0
            )

            # Clear any conflicting pinned_rank held by another song
            if new_pin is not None:
                conn.execute(
                    "UPDATE tracks SET pinned_rank = NULL WHERE pinned_rank = ? AND song_id != ?",
                    (new_pin, song_id),
                )

            conn.execute(
                """
                INSERT INTO tracks (
                    song_id, artist_norm, title_norm, bucket, revisit,
                    start_sec, pinned_rank, notes, listen_count, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(song_id) DO UPDATE SET
                    artist_norm = excluded.artist_norm,
                    title_norm = excluded.title_norm,
                    bucket = excluded.bucket,
                    revisit = excluded.revisit,
                    start_sec = excluded.start_sec,
                    pinned_rank = excluded.pinned_rank,
                    notes = excluded.notes,
                    listen_count = excluded.listen_count,
                    updated_at = excluded.updated_at
                """,
                (
                    song_id,
                    a_norm,
                    t_norm,
                    new_bucket,
                    new_revisit,
                    new_start,
                    new_pin,
                    new_notes,
                    new_listens,
                    now,
                ),
            )
            updated_row = conn.execute(
                "SELECT * FROM tracks WHERE song_id = ?", (song_id,)
            ).fetchone()

        rank_map, score_map = self._consensus_maps()
        return self._serialize_song(
            song,
            updated_row,
            consensus_rank=rank_map.get(song_id, 999999),
            consensus_score=score_map.get(song_id, 0.0),
        )

    def record_comparison(
        self,
        song_a_id: str,
        song_b_id: str,
        outcome: str,
        *,
        sprint_id: str | None = None,
    ) -> int:
        """Append a pairwise vote (`a`, `b`, `tie`, or `skip`) to `comparisons`."""
        if song_a_id not in self.songs_by_id or song_b_id not in self.songs_by_id:
            raise KeyError("Both compared songs must exist in data.json")
        if song_a_id == song_b_id:
            raise ValueError("Cannot compare a song against itself")
        if outcome not in VALID_OUTCOMES:
            raise ValueError(f"Invalid comparison outcome: {outcome!r}")

        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO comparisons (song_a_id, song_b_id, outcome, sprint_id, created_at, undone)
                VALUES (?, ?, ?, ?, ?, 0)
                """,
                (song_a_id, song_b_id, outcome, sprint_id, _utc_now_iso()),
            )
            return int(cur.lastrowid)

    def undo_last_comparison(self) -> dict[str, Any] | None:
        """Soft-undo the most recent non-undone comparison and return it."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM comparisons WHERE undone = 0 ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            conn.execute("UPDATE comparisons SET undone = 1 WHERE id = ?", (int(row["id"]),))
            return {
                "id": int(row["id"]),
                "song_a_id": str(row["song_a_id"]),
                "song_b_id": str(row["song_b_id"]),
                "outcome": str(row["outcome"]),
            }

    def _compute_btl(
        self, *, include_liked: bool = False
    ) -> tuple[BTLRankingResult, dict[str, sqlite3.Row], list[ComparisonRecord]]:
        allowed_buckets = (
            set(EXTENDED_CONTENDER_BUCKETS) if include_liked else set(DEFAULT_CONTENDER_BUCKETS)
        )
        _, score_map = self._consensus_maps()

        with self._connect() as conn:
            track_rows = {
                str(r["song_id"]): r
                for r in conn.execute("SELECT * FROM tracks").fetchall()
            }
            comp_rows = conn.execute(
                "SELECT id, song_a_id, song_b_id, outcome FROM comparisons WHERE undone = 0 ORDER BY id ASC"
            ).fetchall()

        contenders: list[ContenderInput] = []
        for sid, row in track_rows.items():
            b = str(row["bucket"])
            if b in allowed_buckets and sid in self.songs_by_id:
                contenders.append(
                    ContenderInput(
                        song_id=sid,
                        bucket=b,
                        consensus_score=score_map.get(sid, 0.0),
                        pinned_rank=row["pinned_rank"],
                    )
                )

        # Deterministic input ordering before BTL fit
        contenders.sort(key=lambda c: c.song_id)

        comparisons = [
            ComparisonRecord(
                id=int(r["id"]),
                song_a_id=str(r["song_a_id"]),
                song_b_id=str(r["song_b_id"]),
                outcome=str(r["outcome"]),  # type: ignore[arg-type]
            )
            for r in comp_rows
        ]
        result = fit_btl_ranking(contenders, comparisons)
        return result, track_rows, comparisons

    def get_rankings_view(self, *, include_liked: bool = False) -> dict[str, Any]:
        """Compute full posterior personal ranking, tier stability, and song metadata."""
        result, track_rows, _ = self._compute_btl(include_liked=include_liked)
        rank_map, score_map = self._consensus_maps()

        items_out: list[dict[str, Any]] = []
        for rc in result.items:
            song = self.songs_by_id[rc.song_id]
            t_row = track_rows.get(rc.song_id)
            serialized = self._serialize_song(
                song,
                t_row,
                consensus_rank=rank_map.get(rc.song_id, 999999),
                consensus_score=score_map.get(rc.song_id, 0.0),
            )
            serialized.update(
                {
                    "personal_rank": rc.rank,
                    "theta": round(rc.theta, 4),
                    "std_err": round(rc.std_err, 4),
                    "display_score": rc.display_score,
                    "comparisons_count": rc.comparisons_count,
                    "wins": rc.wins,
                    "losses": rc.losses,
                    "ties": rc.ties,
                    "rank_p05": rc.rank_p05,
                    "rank_p95": rc.rank_p95,
                    "p_top_10": rc.p_top_10,
                    "p_top_25": rc.p_top_25,
                    "p_top_50": rc.p_top_50,
                    "p_top_100": rc.p_top_100,
                    "close_with_next": rc.close_with_next,
                }
            )
            items_out.append(serialized)

        return {
            "year": self.year,
            "include_liked": include_liked,
            "contender_count": len(items_out),
            "active_comparisons": result.active_comparisons_count,
            "skipped_comparisons": result.skipped_comparisons_count,
            "tiers": [
                {
                    "tier": t.tier,
                    "effective_count": t.effective_count,
                    "settled_pct": t.settled_pct,
                    "status": t.status,
                }
                for t in result.tiers
            ],
            "items": items_out,
        }

    def get_next_comparison(
        self, *, include_liked: bool = False, target: int | str = 25
    ) -> dict[str, Any]:
        """Select the next optimal pair for Compare Arena and include current tier stability."""
        result, track_rows, comparisons = self._compute_btl(include_liked=include_liked)
        rank_map, score_map = self._consensus_maps()
        rc_by_id = {rc.song_id: rc for rc in result.items}

        tiers_json = [
            {
                "tier": t.tier,
                "effective_count": t.effective_count,
                "settled_pct": t.settled_pct,
                "status": t.status,
            }
            for t in result.tiers
        ]

        picked = select_next_pair(result, comparisons, target=target)
        if picked is None:
            return {
                "ready": False,
                "contender_count": len(result.items),
                "active_comparisons": result.active_comparisons_count,
                "tiers": tiers_json,
                "message": "Bucket at least 2 songs as SOTY or Loved in the Listening Inbox to start comparing.",
            }

        left_id, right_id, reason = picked

        def _enrich(sid: str) -> dict[str, Any]:
            song = self.songs_by_id[sid]
            rc = rc_by_id[sid]
            data = self._serialize_song(
                song,
                track_rows.get(sid),
                consensus_rank=rank_map.get(sid, 999999),
                consensus_score=score_map.get(sid, 0.0),
            )
            data["personal_rank"] = rc.rank
            data["display_score"] = rc.display_score
            data["comparisons_count"] = rc.comparisons_count
            data["rank_band"] = f"#{rc.rank_p05}–#{rc.rank_p95}"
            return data

        return {
            "ready": True,
            "contender_count": len(result.items),
            "active_comparisons": result.active_comparisons_count,
            "reason": reason,
            "tiers": tiers_json,
            "left": _enrich(left_id),
            "right": _enrich(right_id),
        }

    def export_backup_json(self, *, save_snapshot: bool = True) -> dict[str, Any]:
        """Export complete SQLite state as JSON (and optionally write a timestamped disk backup)."""
        with self._connect() as conn:
            tracks = [dict(r) for r in conn.execute("SELECT * FROM tracks ORDER BY song_id")]
            comparisons = [
                dict(r) for r in conn.execute("SELECT * FROM comparisons ORDER BY id")
            ]

        now = _utc_now_iso()
        backup = {
            "year": self.year,
            "exported_at": now,
            "tracks_count": len(tracks),
            "comparisons_count": len(comparisons),
            "tracks": tracks,
            "comparisons": comparisons,
        }
        if save_snapshot:
            stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
            out_file = self.backups_dir / f"personal_{self.year}_{stamp}.json"
            out_file.write_text(json.dumps(backup, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            backup["saved_backup_path"] = str(out_file)
        return backup

    def export_csv(self, *, include_liked: bool = False, limit: int | None = None) -> str:
        """Export current personal ranking as Soundiiz/TuneMyMusic-compatible CSV."""
        view = self.get_rankings_view(include_liked=include_liked)
        items = view["items"][:limit] if limit else view["items"]

        headers = [
            "rank",
            "title",
            "artist",
            "isrc",
            "spotify_id",
            "youtube_id",
            "youtube_music_id",
            "apple_music_url",
            "bandcamp_url",
            "soundcloud_url",
            "other_url",
            "personal_bucket",
            "personal_notes",
        ]
        lines = [",".join(headers)]
        for it in items:
            sid = it["id"]
            isrc = sid if sid and ":" not in sid else ""
            media = it.get("media") or {}
            row = [
                _escape_csv_field(it["personal_rank"]),
                _escape_csv_field(it["name"]),
                _escape_csv_field(it["artist"]),
                _escape_csv_field(isrc),
                _escape_csv_field((media.get("spotify") or {}).get("id", "")),
                _escape_csv_field((media.get("youtube") or {}).get("video_id", "")),
                _escape_csv_field((media.get("youtube") or {}).get("music_id", "")),
                _escape_csv_field((media.get("apple") or {}).get("url", "")),
                _escape_csv_field((media.get("bandcamp") or {}).get("url", "")),
                _escape_csv_field((media.get("soundcloud") or {}).get("url", "")),
                _escape_csv_field((media.get("other") or {}).get("url", "")),
                _escape_csv_field(it["bucket"]),
                _escape_csv_field(it["notes"]),
            ]
            lines.append(",".join(row))
        return "\n".join(lines) + "\n"

    def export_markdown(self, *, include_liked: bool = False, limit: int | None = None) -> str:
        """Export current personal ranking as a readable numbered Markdown list."""
        view = self.get_rankings_view(include_liked=include_liked)
        items = view["items"][:limit] if limit else view["items"]

        lines = [f"# My Best Songs of {self.year}", ""]
        for it in items:
            media = it.get("media") or {}
            yt = media.get("youtube") or {}
            primary_link = ""
            if yt.get("video_id"):
                primary_link = f"https://www.youtube.com/watch?v={yt['video_id']}"
            elif (media.get("spotify") or {}).get("id"):
                primary_link = f"https://open.spotify.com/track/{media['spotify']['id']}"
            elif (media.get("bandcamp") or {}).get("url"):
                primary_link = media["bandcamp"]["url"]
            elif (media.get("apple") or {}).get("url"):
                primary_link = media["apple"]["url"]
            elif yt.get("music_id"):
                primary_link = f"https://music.youtube.com/watch?v={yt['music_id']}"

            title_part = (
                f'["{it["name"]}"]({primary_link})' if primary_link else f'"{it["name"]}"'
            )
            note_part = f" — {it['notes']}" if it.get("notes") else ""
            lines.append(f"{it['personal_rank']}. **{it['artist']}** — {title_part}{note_part}")
        return "\n".join(lines) + "\n"

    def import_backup_json(self, payload: dict[str, Any]) -> dict[str, int]:
        """Restore `tracks` and `comparisons` from a previously exported backup JSON dict."""
        tracks = payload.get("tracks") or []
        comparisons = payload.get("comparisons") or []
        with self._connect() as conn:
            for t in tracks:
                sid = str(t["song_id"])
                conn.execute(
                    """
                    INSERT INTO tracks (
                        song_id, artist_norm, title_norm, bucket, revisit,
                        start_sec, pinned_rank, notes, listen_count, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(song_id) DO UPDATE SET
                        bucket = excluded.bucket,
                        revisit = excluded.revisit,
                        start_sec = excluded.start_sec,
                        pinned_rank = excluded.pinned_rank,
                        notes = excluded.notes,
                        listen_count = excluded.listen_count,
                        updated_at = excluded.updated_at
                    """,
                    (
                        sid,
                        str(t.get("artist_norm") or ""),
                        str(t.get("title_norm") or ""),
                        str(t.get("bucket") or "unheard"),
                        int(t.get("revisit") or 0),
                        t.get("start_sec"),
                        t.get("pinned_rank"),
                        str(t.get("notes") or ""),
                        int(t.get("listen_count") or 0),
                        str(t.get("updated_at") or _utc_now_iso()),
                    ),
                )
            existing_ids = {
                int(r[0]) for r in conn.execute("SELECT id FROM comparisons").fetchall()
            }
            imported_comps = 0
            for c in comparisons:
                cid = c.get("id")
                if isinstance(cid, int) and cid in existing_ids:
                    continue
                conn.execute(
                    """
                    INSERT INTO comparisons (song_a_id, song_b_id, outcome, sprint_id, created_at, undone)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(c["song_a_id"]),
                        str(c["song_b_id"]),
                        str(c["outcome"]),
                        c.get("sprint_id"),
                        str(c.get("created_at") or _utc_now_iso()),
                        int(c.get("undone") or 0),
                    ),
                )
                imported_comps += 1
        self.heal_fallback_ids()
        return {"tracks_upserted": len(tracks), "comparisons_imported": imported_comps}
