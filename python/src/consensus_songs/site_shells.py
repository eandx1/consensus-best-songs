"""Generate and verify thin per-year static HTML shells, Year in Data subpages, and ``sitemap.xml``."""

from __future__ import annotations

import argparse
import html
import json
import math
import re
from pathlib import Path

from .ranking import CONVICTION_CURVE_POSITION as _CONVICTION_CURVE_POSITION
from .ranking import DEFAULT_CURVE_POSITION as CONSENSUS_CURVE_POSITION
from .ranking import (
    curve_weight,
    js_round,
    rank_songs,
)
from .schema import CrossYearJson, DataJson, Song

_DEFAULT_TEMPLATE_YEAR = 2026
CANONICAL_ORIGIN = "https://www.thestereorecord.com"
_COLLAB_RE = re.compile(r"\s+(?:&|feat\.|featuring|with|\+|and|,)\s+", re.IGNORECASE)
_ISRC_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{3}\d{7}$", re.IGNORECASE)

_CLUSTER_ICON_IDS: dict[str, str] = {
    "Critical Authority": "icon-cat-authority",
    "Tastemakers": "icon-cat-tastemakers",
    "Mainstream": "icon-cat-mainstream",
    "Specialists": "icon-cat-specialists",
}


def _validate_year(year: int) -> int:
    if isinstance(year, bool) or not isinstance(year, int):
        raise ValueError(f"year must be an int, got {year!r}")  # noqa: TRY004
    if not (2000 <= year <= 2100):
        raise ValueError(f"year must be between 2000 and 2100, got {year!r}")
    return year


def _resolve_template_year(site_dir: Path | None) -> int:
    if site_dir is not None:
        manifest_path = Path(site_dir) / "data" / "years.json"
        if manifest_path.is_file():
            raw = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(raw, list) and raw:
                for entry in raw:
                    if (
                        isinstance(entry, dict)
                        and entry.get("default") is True
                        and "year" in entry
                    ):
                        return _validate_year(entry["year"])
                first = raw[0]
                if isinstance(first, dict) and "year" in first:
                    return _validate_year(first["year"])
    return _DEFAULT_TEMPLATE_YEAR


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _format_rank_value(val: float | None) -> str:
    if val is None:
        return ""
    num = float(val)
    if num.is_integer():
        return str(int(num))
    return f"{num:.4f}".rstrip("0").rstrip(".")


def _render_cluster_icon(cluster_key: str) -> str:
    icon_id = _CLUSTER_ICON_IDS.get(cluster_key, "")
    if not icon_id:
        return ""
    return f'<svg class="cat-icon" aria-hidden="true"><use href="#{icon_id}"></use></svg>'


def _artist_group_key(song: Song) -> str:
    aid = (song.artist_id or "").strip()
    if aid:
        return f"id:{aid}"
    return f"name:{song.artist.strip().lower()}"


def _pick_primary_artist_display_name(group_songs: list[Song]) -> str:
    counts: dict[str, int] = {}
    solo_counts: dict[str, int] = {}
    for song in group_songs:
        name = song.artist.strip()
        if not name:
            continue
        counts[name] = counts.get(name, 0) + 1
        if not _COLLAB_RE.search(name):
            solo_counts[name] = solo_counts.get(name, 0) + 1
    pool = solo_counts if solo_counts else counts
    best = group_songs[0].artist if group_songs else ""
    best_cnt = -1
    for name, cnt in pool.items():
        if cnt > best_cnt:
            best = name
            best_cnt = cnt
    return best


def _split_song_genres(genres_str: str | None) -> list[str]:
    if not genres_str:
        return []
    return [g.strip() for g in genres_str.split(" · ") if g.strip()]


def render_year_in_data_body_html(
    data_json: DataJson,
    cross_year: CrossYearJson | None = None,
) -> str:
    """Pre-render static ``#year-data-content`` HTML matching ``renderYearInDataModal()`` in ``site/js/year-in-data.js``."""
    year = data_json.year
    songs = data_json.songs
    sources_cfg = data_json.config.sources
    source_keys = list(sources_cfg.keys())
    total_songs = len(songs)
    total_sources = len(source_keys)

    total_citations = 0
    exclusive_song_count = 0
    artist_groups: dict[str, list[Song]] = {}
    artist_pub_sets: dict[str, set[str]] = {}
    genre_all_counts: dict[str, int] = {}
    max_ranked_slot: dict[str, int] = {}

    for song in songs:
        lc = int(song.list_count or len(song.sources))
        total_citations += lc
        if lc == 1:
            exclusive_song_count += 1

        akey = _artist_group_key(song)
        artist_groups.setdefault(akey, []).append(song)
        pub_set = artist_pub_sets.setdefault(akey, set())
        for cit in song.sources:
            pub_set.add(cit.name)
            if not cit.uses_shadow_rank and cit.rank is not None:
                slot = math.ceil(float(cit.rank))
                if slot > max_ranked_slot.get(cit.name, 0):
                    max_ranked_slot[cit.name] = slot

        for genre in _split_song_genres(song.genres):
            genre_all_counts[genre] = genre_all_counts.get(genre, 0) + 1

    total_artists = len(artist_groups)
    exclusive_artist_count = sum(1 for pubs in artist_pub_sets.values() if len(pubs) <= 1)
    exclusive_song_pct = (100.0 * exclusive_song_count) / max(1, total_songs)
    exclusive_artist_pct = (100.0 * exclusive_artist_count) / max(1, total_artists)
    distinct_genre_count = len(genre_all_counts)

    cons_cfg = data_json.config.model_copy(deep=True)
    cons_cfg.ranking.curve_position = CONSENSUS_CURVE_POSITION
    cons_cfg.ranking.min_sources = 1
    cons_cfg.ranking.artist_boost = False
    cons_cfg.ranking.one_per_artist = False

    boost_cfg = cons_cfg.model_copy(deep=True)
    boost_cfg.ranking.artist_boost = True

    conv_cfg = cons_cfg.model_copy(deep=True)
    conv_cfg.ranking.curve_position = _CONVICTION_CURVE_POSITION

    ranked_cons = rank_songs(DataJson.model_construct(year=year, config=cons_cfg, songs=songs))
    ranked_boost = rank_songs(DataJson.model_construct(year=year, config=boost_cfg, songs=songs))
    ranked_conv = rank_songs(DataJson.model_construct(year=year, config=conv_cfg, songs=songs))

    cons_map = {r.song.id: r for r in ranked_cons}
    boost_map = {r.song.id: r for r in ranked_boost}

    # 1. Top 12 artists by cumulative raw score
    artist_rows: list[dict[str, object]] = []
    for akey, grp in artist_groups.items():
        sorted_tracks = sorted(
            grp,
            key=lambda t: cons_map[t.id].rank if t.id in cons_map else 9999,
        )
        scores = [cons_map[t.id].raw_score if t.id in cons_map else 0.0 for t in sorted_tracks]
        total_raw = sum(scores)
        lead_track = sorted_tracks[0]
        cons_rank = cons_map[lead_track.id].rank if lead_track.id in cons_map else 9999
        boost_rank = boost_map[lead_track.id].rank if lead_track.id in boost_map else cons_rank
        artist_rows.append(
            {
                "name": _pick_primary_artist_display_name(grp),
                "song_count": len(grp),
                "pub_count": len(artist_pub_sets.get(akey, set())),
                "total_raw": total_raw,
                "lead_score": scores[0] if scores else 0.0,
                "second_score": scores[1] if len(scores) > 1 else 0.0,
                "rest_score": sum(scores[2:]),
                "boost_gain": cons_rank - boost_rank,
            }
        )
    artist_rows.sort(
        key=lambda a: (
            -float(a["total_raw"]),  # type: ignore[arg-type]
            -int(a["pub_count"]),  # type: ignore[arg-type]
            str(a["name"]),
        )
    )
    top_artists = artist_rows[:12]
    max_artist_raw = float(top_artists[0]["total_raw"]) if top_artists else 1.0
    if max_artist_raw <= 0:
        max_artist_raw = 1.0

    artists_parts: list[str] = []
    for idx, a in enumerate(top_artists):
        name = str(a["name"])
        song_count = int(a["song_count"])  # type: ignore[arg-type]
        pub_count = int(a["pub_count"])  # type: ignore[arg-type]
        boost_gain = int(a["boost_gain"])  # type: ignore[arg-type]
        w_lead = (100.0 * float(a["lead_score"])) / max_artist_raw  # type: ignore[arg-type]
        w_sec = (100.0 * float(a["second_score"])) / max_artist_raw  # type: ignore[arg-type]
        w_rest = (100.0 * float(a["rest_score"])) / max_artist_raw  # type: ignore[arg-type]
        boost_note = (
            f'<span class="yd-inline-pill">+{boost_gain} w/ +Acclaim</span>'
            if boost_gain >= 3
            else ""
        )
        songs_word = "song" if song_count == 1 else "songs"
        sec_span = (
            f'<span class="yd-seg-second" style="width: {w_sec:.2f}%"></span>'
            if w_sec > 0
            else ""
        )
        rest_span = (
            f'<span class="yd-seg-rest" style="width: {w_rest:.2f}%"></span>'
            if w_rest > 0
            else ""
        )
        artists_parts.append(
            f'<button type="button" class="yd-click-row yd-artist-row" '
            f'data-action="yd-filter-artist" data-artist="{_esc(name)}" '
            f'title="Filter songs to {_esc(name)}">'
            f'<div class="yd-row-top">'
            f'<span class="yd-row-label">'
            f'<span class="yd-rank-num">{idx + 1}.</span> '
            f"<strong>{_esc(name)}</strong> {boost_note}"
            f"</span>"
            f'<span class="yd-row-meta">{pub_count} lists · {song_count} {songs_word}</span>'
            f"</div>"
            f'<div class="yd-stack-track yd-artist-track" aria-hidden="true">'
            f'<span class="yd-seg-lead" style="width: {w_lead:.2f}%"></span>'
            f"{sec_span}{rest_span}"
            f"</div>"
            f"</button>"
        )
    artists_html = "".join(artists_parts)

    # 2. Cross-year split songs (e.g. 2025 & 2026)
    cross_year_html = ""
    if cross_year is not None and cross_year.year == year and cross_year.songs:
        split_rows: list[dict[str, object]] = []
        for item in cross_year.songs:
            curr_ranked = cons_map.get(item.song_id)
            if curr_ranked is None:
                continue
            prior_score = 0.0
            prior_badges: list[str] = []
            for cit in item.prior_citations:
                prior_score += cit.weight * curve_weight(
                    cit.effective_rank, CONSENSUS_CURVE_POSITION
                )
                if cit.badge:
                    prior_badges.append(cit.badge)
            if prior_score <= 0 or not prior_badges:
                continue
            curr_score = curr_ranked.raw_score
            combined_score = curr_score + prior_score
            combined_rank = 1 + sum(
                1
                for other in ranked_cons
                if other.song.id != curr_ranked.song.id and other.raw_score > combined_score
            )
            split_rows.append(
                {
                    "id": curr_ranked.song.id,
                    "name": curr_ranked.song.name,
                    "artist": curr_ranked.song.artist,
                    "curr_count": curr_ranked.total_list_count,
                    "prior_count": len(prior_badges),
                    "curr_score": curr_score,
                    "prior_score": prior_score,
                    "combined_score": combined_score,
                    "curr_rank": curr_ranked.rank,
                    "combined_rank": combined_rank,
                    "prior_badges": prior_badges,
                }
            )

        if split_rows:
            split_rows.sort(
                key=lambda r: (
                    int(r["combined_rank"]),  # type: ignore[arg-type]
                    -float(r["combined_score"]),  # type: ignore[arg-type]
                    str(r["name"]),
                )
            )
            max_combined = max(
                1e-6, max(float(r["combined_score"]) for r in split_rows)  # type: ignore[arg-type]
            )
            prior_year = cross_year.prior_year
            short_curr = str(year)[-2:]
            short_prior = str(prior_year)[-2:]
            split_parts: list[str] = []
            for s in split_rows:
                w_curr = (100.0 * float(s["curr_score"])) / max_combined  # type: ignore[arg-type]
                w_prior = (100.0 * float(s["prior_score"])) / max_combined  # type: ignore[arg-type]
                badges_joined = " · ".join(_esc(b) for b in s["prior_badges"])  # type: ignore[union-attr]
                split_parts.append(
                    f'<button type="button" class="yd-click-row yd-split-row" '
                    f'data-action="yd-jump-song" data-song-id="{_esc(s["id"])}" '
                    f'title="Jump to {_esc(s["name"])} by {_esc(s["artist"])}">'
                    f'<div class="yd-row-top">'
                    f'<span class="yd-row-label">'
                    f'<strong>{_esc(s["name"])}</strong> '
                    f'<span class="yd-row-dim">{_esc(s["artist"])}</span>'
                    f"</span>"
                    f'<span class="yd-split-right">'
                    f'<span class="yd-row-meta">{s["curr_count"]} in &rsquo;{_esc(short_curr)} + {s["prior_count"]} in &rsquo;{_esc(short_prior)}</span>'
                    f'<span class="yd-inline-pill">#{s["curr_rank"]} &rarr; #{s["combined_rank"]} combined</span>'
                    f"</span>"
                    f"</div>"
                    f'<div class="yd-stack-track yd-artist-track" aria-hidden="true">'
                    f'<span class="yd-seg-lead" style="width: {w_curr:.2f}%"></span>'
                    f'<span class="yd-seg-prior" style="width: {w_prior:.2f}%"></span>'
                    f"</div>"
                    f'<div class="yd-prior-cites">'
                    f'<span class="yd-prior-year-tag">{prior_year}:</span> {badges_joined}'
                    f"</div>"
                    f"</button>"
                )
            cross_year_html = (
                "<hr />"
                '<section class="yd-section" id="yd-cross-year-section">'
                '<div class="yd-section-head"><hgroup>'
                f"<h4>Songs split across {prior_year} &amp; {year}</h4>"
                f"<p>Publications had different rules for how to handle songs released in late {prior_year} that broke big in {year}, splitting votes for those songs across the two years. Combining the reviews estimates where they might've ranked this year.</p>"
                "</hgroup></div>"
                '<div class="yd-legend-inline" aria-hidden="true">'
                f'<span><i class="yd-swatch yd-seg-lead"></i>{year} points</span>'
                f'<span><i class="yd-swatch yd-seg-prior"></i>+{prior_year} points (non-overlapping lists)</span>'
                "</div>"
                f'<div class="yd-list-stack">{"".join(split_parts)}</div>'
                "</section>"
            )

    # 3. Publication exclusivity vs shared consensus
    pub_excl_counts = {k: 0 for k in source_keys}
    for song in songs:
        if song.list_count == 1 and song.sources:
            sk = song.sources[0].name
            if sk in pub_excl_counts:
                pub_excl_counts[sk] += 1

    pub_rows: list[dict[str, object]] = []
    for sk in source_keys:
        cfg = sources_cfg[sk]
        count = max(1, int(cfg.song_count or 1))
        excl = pub_excl_counts[sk]
        excl_pct = (100.0 * excl) / count
        pub_rows.append(
            {
                "key": sk,
                "full_name": cfg.full_name or sk,
                "cluster": cfg.cluster or "Other",
                "song_count": count,
                "excl_pct": excl_pct,
                "shared_pct": max(0.0, 100.0 - excl_pct),
            }
        )

    pubs_by_excl_desc = sorted(
        pub_rows,
        key=lambda p: (-float(p["excl_pct"]), -int(p["song_count"]), str(p["key"])),  # type: ignore[arg-type]
    )
    pubs_by_shared_desc = sorted(
        pub_rows,
        key=lambda p: (float(p["excl_pct"]), -int(p["song_count"]), str(p["key"])),  # type: ignore[arg-type]
    )

    def _render_pub_row(pub: dict[str, object]) -> str:
        key = str(pub["key"])
        full_name = str(pub["full_name"])
        cluster = str(pub["cluster"])
        song_count = int(pub["song_count"])  # type: ignore[arg-type]
        excl_pct = float(pub["excl_pct"])  # type: ignore[arg-type]
        shared_pct = float(pub["shared_pct"])  # type: ignore[arg-type]
        return (
            f'<button type="button" class="yd-click-row yd-pub-row" '
            f'data-action="yd-filter-list" data-list="{_esc(key)}" '
            f'title="Filter leaderboard to {_esc(full_name)}">'
            f'<span class="yd-pub-name">'
            f"{_render_cluster_icon(cluster)}"
            f'<span class="yd-pub-title">{_esc(key)}</span>'
            f'<span class="yd-row-dim">({song_count})</span>'
            f"</span>"
            f'<span class="yd-stack-track" aria-hidden="true">'
            f'<span class="yd-stack-shared" style="width: {shared_pct:.1f}%"></span>'
            f'<span class="yd-stack-excl" style="width: {excl_pct:.1f}%"></span>'
            f"</span>"
            f'<span class="yd-pub-pct">{int(excl_pct + 0.5)}% excl</span>'
            f"</button>"
        )

    taste_3d_callout = (
        '<div class="yd-callout-row">'
        "<div>"
        "<strong>Interactive 3D publication taste &amp; contrast space</strong>"
        f"<p>Rotate all {total_sources} publications in 3D and compare any two lists head-to-head.</p>"
        "</div>"
        '<a href="/analysis/2026/taste-space-3d.html" target="_blank" rel="noopener noreferrer" class="yd-link-btn">'
        'Open 3D map <svg aria-hidden="true"><use href="#icon-external"></use></svg></a>'
        "</div>"
        if year == 2026
        else ""
    )

    # 4. Conviction risers & single-list #1 / #2 lone wolves
    passion_risers: list[dict[str, object]] = []
    for conv_song in ranked_conv[:25]:
        if conv_song.total_list_count < 2:
            continue
        cons_rank = cons_map[conv_song.song.id].rank if conv_song.song.id in cons_map else conv_song.rank
        gain = cons_rank - conv_song.rank
        if gain < 3:
            continue
        top_cit = conv_song.source_details[0] if conv_song.source_details else None
        top_badge = ""
        if top_cit is not None:
            src_cfg = sources_cfg.get(top_cit.name)
            display_name = (
                src_cfg.card_name
                if src_cfg is not None and src_cfg.card_name
                else top_cit.name
            )
            if top_cit.uses_shadow_rank:
                if src_cfg is not None and src_cfg.badge_label:
                    badge_suffix = src_cfg.badge_label
                else:
                    max_slot = max_ranked_slot.get(top_cit.name)
                    song_count: int | str = (
                        src_cfg.song_count if src_cfg is not None else ""
                    )
                    top_n = (
                        song_count
                        if (src_cfg is not None and src_cfg.type == "unranked")
                        else (max_slot or song_count)
                    )
                    badge_suffix = f"Top {top_n}"
                top_badge = f"{display_name} {badge_suffix}"
            else:
                top_badge = f"{display_name} #{_format_rank_value(top_cit.rank)}"
        passion_risers.append(
            {
                "id": conv_song.song.id,
                "artist": conv_song.song.artist,
                "name": conv_song.song.name,
                "cons_rank": cons_rank,
                "conv_rank": conv_song.rank,
                "gain": gain,
                "top_badge": top_badge,
            }
        )
    passion_risers.sort(key=lambda r: (-int(r["gain"]), int(r["conv_rank"])))  # type: ignore[arg-type]

    lone_wolves: list[dict[str, object]] = []
    for song in songs:
        if song.list_count != 1 or not song.sources:
            continue
        cit = song.sources[0]
        if cit.uses_shadow_rank or cit.rank is None or cit.rank > 2:
            continue
        src_cfg = sources_cfg.get(cit.name)
        if src_cfg is None:
            continue
        lone_wolves.append(
            {
                "id": song.id,
                "artist": song.artist,
                "name": song.name,
                "source": cit.name,
                "rank": cit.rank,
                "weight": float(src_cfg.weight),
            }
        )
    lone_wolves.sort(
        key=lambda w: (float(w["rank"]), -float(w["weight"]), str(w["source"]))  # type: ignore[arg-type]
    )

    risers_html = "".join(
        f'<button type="button" class="yd-click-row yd-song-row" '
        f'data-action="yd-jump-song" data-song-id="{_esc(s["id"])}" '
        f'title="Jump to {_esc(s["name"])} by {_esc(s["artist"])}">'
        f'<div class="yd-song-main">'
        f'<strong>{_esc(s["name"])}</strong>'
        f'<span class="yd-song-artist">{_esc(s["artist"])}</span>'
        f"</div>"
        f'<div class="yd-song-badges">'
        + (f'<span class="yd-cite-tag">{_esc(s["top_badge"])}</span>' if s["top_badge"] else "")
        + f'<span class="yd-shift-tag is-conviction">#{s["cons_rank"]} &rarr; #{s["conv_rank"]}</span>'
        f"</div>"
        f"</button>"
        for s in passion_risers[:6]
    )

    lone_wolves_html = "".join(
        f'<button type="button" class="yd-click-row yd-song-row" '
        f'data-action="yd-jump-song" data-song-id="{_esc(s["id"])}" '
        f'title="Jump to {_esc(s["name"])} by {_esc(s["artist"])}">'
        f'<div class="yd-song-main">'
        f'<strong>{_esc(s["name"])}</strong>'
        f'<span class="yd-song-artist">{_esc(s["artist"])}</span>'
        f"</div>"
        f'<div class="yd-song-badges">'
        f'<span class="yd-cite-tag is-lone">{_esc(s["source"])} <b>#{_esc(_format_rank_value(s["rank"]))}</b></span>'  # type: ignore[arg-type]
        f"</div>"
        f"</button>"
        for s in lone_wolves[:6]
    )

    # 5. Genre mix: Top 50 vs full catalog
    top50_songs = ranked_cons[:50]
    top50_denom = max(1, len(top50_songs))
    genre_top50_counts: dict[str, int] = {}
    for ranked in top50_songs:
        for genre in _split_song_genres(ranked.song.genres):
            genre_top50_counts[genre] = genre_top50_counts.get(genre, 0) + 1

    all_genres_sorted = sorted(
        (
            {
                "genre": genre,
                "count": count,
                "top50_count": genre_top50_counts.get(genre, 0),
                "all_pct": (100.0 * count) / max(1, total_songs),
                "top50_pct": (100.0 * genre_top50_counts.get(genre, 0)) / top50_denom,
                "punch": ((100.0 * genre_top50_counts.get(genre, 0)) / top50_denom)
                / ((100.0 * count) / max(1, total_songs))
                if count > 0
                else 0.0,
            }
            for genre, count in genre_all_counts.items()
        ),
        key=lambda g: (-int(g["count"]), str(g["genre"])),  # type: ignore[arg-type]
    )
    top_genres = all_genres_sorted[:10]
    max_genre_pct = max(
        [1.0, *[max(float(g["all_pct"]), float(g["top50_pct"])) for g in top_genres]]  # type: ignore[arg-type]
    )

    genres_parts: list[str] = []
    for g in top_genres:
        genre = str(g["genre"])
        count = int(g["count"])  # type: ignore[arg-type]
        top50_count = int(g["top50_count"])  # type: ignore[arg-type]
        all_pct = float(g["all_pct"])  # type: ignore[arg-type]
        top50_pct = float(g["top50_pct"])  # type: ignore[arg-type]
        punch = float(g["punch"])  # type: ignore[arg-type]
        w_top50 = (100.0 * top50_pct) / max_genre_pct
        w_all = (100.0 * all_pct) / max_genre_pct
        if punch >= 1.45:
            punch_badge = f'<span class="yd-inline-pill">{punch:.1f}&times; Top 50</span>'
        elif top50_count == 0:
            punch_badge = '<span class="yd-row-dim">0 in Top 50</span>'
        else:
            punch_badge = ""
        genres_parts.append(
            f'<button type="button" class="yd-click-row yd-genre-row" '
            f'data-action="yd-filter-genre" data-genre="{_esc(genre)}" '
            f'title="Filter songs to {_esc(genre)}">'
            f'<div class="yd-row-top">'
            f'<span class="yd-row-label"><strong>{_esc(genre)}</strong> {punch_badge}</span>'
            f'<span class="yd-row-meta">Top 50: {js_round(top50_pct)}% · All: {all_pct:.1f}% ({count})</span>'
            f"</div>"
            f'<div class="yd-dual-bars" aria-hidden="true">'
            f'<span class="yd-bar-top50" style="width: {w_top50:.1f}%"></span>'
            f'<span class="yd-bar-all" style="width: {w_all:.1f}%"></span>'
            f"</div>"
            f"</button>"
        )
    genres_html = "".join(genres_parts)

    if year == 2025:
        deep_dive_href = "https://github.com/eandx1/consensus-best-songs-2025#analysis"
        deep_dive_desc = (
            "Read the original 2025 repository analysis, exclusivity tables, and ranking calibration notes on GitHub."
        )
    elif year == 2026:
        deep_dive_href = (
            f"https://github.com/eandx1/consensus-best-songs/blob/main/years/{year}/YEAR_IN_DATA.md"
        )
        deep_dive_desc = (
            "Full 9-part 2026 report on GitHub — including 2025↔2026 calendar-split songs, 84% artist turnover, the Nov–Dec ballot cutoff cliff, and 16 SVG charts."
        )
    else:
        deep_dive_href = (
            f"https://github.com/eandx1/consensus-best-songs/blob/main/years/{year}/YEAR_IN_DATA.md"
        )
        deep_dive_desc = (
            f"Read the full {year} Year in Data empirical analysis, methodology notes, and SVG charts on GitHub."
        )

    pub_excl_top6 = "".join(_render_pub_row(p) for p in pubs_by_excl_desc[:6])
    pub_shared_top6 = "".join(_render_pub_row(p) for p in pubs_by_shared_desc[:6])

    return (
        f'<div class="yd-kpi-grid" role="list" aria-label="{year} dataset summary">'
        '<div class="yd-kpi-card" role="listitem">'
        f'<span class="yd-kpi-val">{total_songs:,}</span>'
        '<span class="yd-kpi-label">Unique songs</span>'
        f'<span class="yd-kpi-sub">{total_citations:,} total citations</span>'
        "</div>"
        '<div class="yd-kpi-card" role="listitem">'
        f'<span class="yd-kpi-val">{exclusive_song_pct:.1f}%</span>'
        '<span class="yd-kpi-label">1-list songs</span>'
        f'<span class="yd-kpi-sub">{exclusive_song_count:,} single-list picks</span>'
        "</div>"
        '<div class="yd-kpi-card" role="listitem">'
        f'<span class="yd-kpi-val">{total_artists:,}</span>'
        '<span class="yd-kpi-label">Primary artists</span>'
        f'<span class="yd-kpi-sub">{exclusive_artist_pct:.1f}% cited on 1 list</span>'
        "</div>"
        '<div class="yd-kpi-card" role="listitem">'
        f'<span class="yd-kpi-val">{distinct_genre_count:,}</span>'
        '<span class="yd-kpi-label">Distinct genres</span>'
        f'<span class="yd-kpi-sub">across {total_sources} critic lists</span>'
        "</div>"
        "</div>"
        '<section class="yd-section">'
        '<div class="yd-section-head">'
        "<hgroup>"
        "<h4>Artists of the year &amp; vote-splitting</h4>"
        "<p>When critics pick different songs by a given artist, it splits their acclaim across their tracks. You can use the Artist Acclaim Boost feature to boost their top song based on the rankings of their others.</p>"
        "</hgroup>"
        '<button type="button" class="outline secondary yd-head-btn" data-action="yd-toggle-acclaim">'
        "Try Acclaim Boost</button>"
        "</div>"
        '<div class="yd-legend-inline" aria-hidden="true">'
        '<span><i class="yd-swatch yd-seg-lead"></i>Lead song</span>'
        '<span><i class="yd-swatch yd-seg-second"></i>2nd song</span>'
        '<span><i class="yd-swatch yd-seg-rest"></i>3rd+ songs</span>'
        "</div>"
        f'<div class="yd-list-stack">{artists_html}</div>'
        "</section>"
        f"{cross_year_html}"
        "<hr />"
        '<section class="yd-section">'
        '<div class="yd-section-head">'
        "<hgroup>"
        "<h4>Deep-cut lists vs. consensus lists</h4>"
        f"<p>Most songs ({int(exclusive_song_pct + 0.5)}%) appear on only one critic list! Deep-cut lists with a higher percentage of exclusive songs spotlight niche discoveries nobody else picked while consensus lists focus on widely shared hits.</p>"
        "</hgroup>"
        f'<button type="button" class="outline secondary yd-head-btn" data-action="yd-toggle-all-pubs">Show all {total_sources}</button>'
        "</div>"
        '<div class="yd-legend-inline" aria-hidden="true">'
        '<span><i class="yd-swatch yd-stack-shared"></i>Shared (2+ lists)</span>'
        '<span><i class="yd-swatch yd-stack-excl"></i>1-list exclusive</span>'
        "</div>"
        '<div class="yd-two-col">'
        '<div class="yd-subcard">'
        "<h5>Most deep cuts (1-list picks)</h5>"
        f'<div class="yd-list-stack">{pub_excl_top6}</div>'
        "</div>"
        '<div class="yd-subcard">'
        "<h5>Most shared picks</h5>"
        f'<div class="yd-list-stack">{pub_shared_top6}</div>'
        "</div>"
        "</div>"
        f"{taste_3d_callout}"
        "</section>"
        "<hr />"
        '<section class="yd-section">'
        '<div class="yd-section-head">'
        "<hgroup>"
        "<h4>Conviction risers &amp; boldest #1 lone wolves</h4>"
        "<p>Switching from the default Consensus Mode ranking to Conviction Mode rewards #1 passion picks over broad multi-list agreement. Here are some of the biggest ranking movers in Conviction Mode and some of the exclusive single-list #1 and #2 picks.</p>"
        "</hgroup>"
        f'<button type="button" class="outline secondary yd-head-btn" data-action="yd-set-curve" data-curve="{int(_CONVICTION_CURVE_POSITION)}">'
        f"Try Conviction ({int(_CONVICTION_CURVE_POSITION)})</button>"
        "</div>"
        '<div class="yd-two-col">'
        '<div class="yd-subcard">'
        "<h5>Multi-list Conviction risers (C = 75)</h5>"
        f'<div class="yd-list-stack">{risers_html}</div>'
        "</div>"
        '<div class="yd-subcard">'
        "<h5>Single-list #1 / #2 lone wolves</h5>"
        f'<div class="yd-list-stack">{lone_wolves_html}</div>'
        "</div>"
        "</div>"
        "</section>"
        "<hr />"
        '<section class="yd-section">'
        '<div class="yd-section-head"><hgroup>'
        "<h4>Genre mix: Top 50 vs. full catalog</h4>"
        f"<p>Comparing each genre's share of the Top 50 against all {total_songs:,} cited songs shows which styles critics rallied around near the top versus sounds spread across hundreds of single-list picks.</p>"
        "</hgroup></div>"
        '<div class="yd-legend-inline" aria-hidden="true">'
        '<span><i class="yd-swatch yd-bar-top50"></i>Consensus Top 50 (%)</span>'
        f'<span><i class="yd-swatch yd-bar-all"></i>All {total_songs:,} songs (%)</span>'
        "</div>"
        f'<div class="yd-list-stack">{genres_html}</div>'
        "</section>"
        '<div class="yd-callout-row yd-github-callout">'
        "<div>"
        "<strong>Full empirical essay &amp; charts on GitHub</strong>"
        f"<p>{_esc(deep_dive_desc)}</p>"
        "</div>"
        f'<a href="{_esc(deep_dive_href)}" target="_blank" rel="noopener noreferrer" class="yd-link-btn">'
        'Read report <svg aria-hidden="true"><use href="#icon-external"></use></svg></a>'
        "</div>"
    )


def _replace_description_metas(rendered: str, description: str) -> str:
    esc_desc = _esc(description)
    rendered = re.sub(
        r'<meta\s+name="description"\s+content="[^"]*"\s*/?>',
        f'<meta name="description" content="{esc_desc}" />',
        rendered,
        count=1,
    )
    rendered = re.sub(
        r'<meta\s+property="og:description"\s+content="[^"]*"\s*/?>',
        f'<meta property="og:description" content="{esc_desc}" />',
        rendered,
        count=1,
    )
    rendered = re.sub(
        r'<meta\s+name="twitter:description"\s+content="[^"]*"\s*/?>',
        f'<meta name="twitter:description" content="{esc_desc}" />',
        rendered,
        count=1,
    )
    return rendered


def render_top_songs_noscript(data_json: DataJson, *, top_n: int = 25) -> str:
    """Render a semantic ``<noscript>`` Top-N fallback list for non-JS crawlers and readers."""
    year = data_json.year
    ranked_top = rank_songs(data_json)[:top_n]
    items_html = "".join(
        f"<li><strong>{_esc(entry.song.name)}</strong> — {_esc(entry.song.artist)}</li>"
        for entry in ranked_top
    )
    return (
        '<noscript id="year-top-songs-noscript">'
        '<section class="noscript-fallback">'
        f"<h2>Top {len(ranked_top)} Consensus Best Songs of {year}</h2>"
        f"<ol>{items_html}</ol>"
        "</section>"
        "</noscript>"
    )


def render_top_songs_jsonld(data_json: DataJson, *, top_n: int = 25) -> str:
    """Render a Schema.org ``ItemList`` JSON-LD payload for the Top ``top_n`` Consensus songs."""
    year = data_json.year
    ranked_top = rank_songs(data_json)[:top_n]
    items: list[dict[str, object]] = []
    for entry in ranked_top:
        song = entry.song
        recording: dict[str, object] = {
            "@type": "MusicRecording",
            "name": song.name,
            "byArtist": {
                "@type": "MusicGroup",
                "name": song.artist,
            },
        }
        if _ISRC_RE.match(song.id):
            recording["isrcCode"] = song.id.upper()
        genres = _split_song_genres(song.genres)
        if genres:
            recording["genre"] = genres if len(genres) > 1 else genres[0]

        same_as: list[str] = []
        if song.media.spotify and song.media.spotify.id:
            same_as.append(f"https://open.spotify.com/track/{song.media.spotify.id}")
        if song.media.youtube and song.media.youtube.video_id:
            same_as.append(f"https://www.youtube.com/watch?v={song.media.youtube.video_id}")
        elif song.media.youtube and song.media.youtube.music_id:
            same_as.append(f"https://music.youtube.com/watch?v={song.media.youtube.music_id}")
        if song.media.apple and song.media.apple.url:
            same_as.append(song.media.apple.url)
        if song.media.bandcamp and song.media.bandcamp.url:
            same_as.append(song.media.bandcamp.url)
        if same_as:
            recording["sameAs"] = same_as

        items.append(
            {
                "@type": "ListItem",
                "position": entry.rank,
                "item": recording,
            }
        )

    payload: dict[str, object] = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": f"Best Songs of {year} — The Stereo Record",
        "description": (
            f"Top {len(items)} consensus songs of {year} aggregated across "
            f"{len(data_json.config.sources)} year-end music critic lists "
            f"({len(data_json.songs):,} total cited songs)."
        ),
        "url": f"{CANONICAL_ORIGIN}/{year}/",
        "itemListOrder": "https://schema.org/ItemListOrderDescending",
        "numberOfItems": len(items),
        "itemListElement": items,
    }
    return (
        json.dumps(payload, ensure_ascii=False, indent=2)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )


def render_year_html(
    template_html: str,
    year: int,
    site_dir: Path | None = None,
    *,
    include_jsonld: bool = True,
) -> str:
    """Transform ``site/index.html`` into a deterministic static shell for ``year``."""
    target_year = _validate_year(year)
    template_year = _resolve_template_year(site_dir)

    canonical_anchor = f"{CANONICAL_ORIGIN}/{template_year}/"
    if canonical_anchor not in template_html:
        raise ValueError(
            f"Template HTML is missing canonical URL anchor {canonical_anchor!r}"
        )
    title_anchor = f"Best Songs {template_year}"
    if title_anchor not in template_html:
        raise ValueError(f"Template HTML is missing title anchor {title_anchor!r}")
    if not re.search(r"</head>", template_html, flags=re.IGNORECASE):
        raise ValueError("Template HTML is missing closing </head> tag")

    js_year_re = re.compile(
        rf'(<(?P<tag>[a-zA-Z0-9:-]+)\b[^>]*\bclass="[^"]*\bjs-year-text\b[^"]*"[^>]*>\s*){template_year}(\s*</(?P=tag)>)'
    )
    if not js_year_re.search(template_html):
        raise ValueError(
            f"Template HTML is missing .js-year-text anchor for {template_year}"
        )

    rendered = template_html
    if target_year != template_year:
        rendered = rendered.replace(
            f"{CANONICAL_ORIGIN}/{template_year}/",
            f"{CANONICAL_ORIGIN}/{target_year}/",
        )
        rendered = re.sub(
            rf'(\bhref="/){template_year}(/"\s+id="view-ranking-btn")',
            rf"\g<1>{target_year}\g<2>",
            rendered,
        )
        rendered = re.sub(
            rf'(\bid="view-ranking-btn"[^>]*?\bhref="/){template_year}(/")',
            rf"\g<1>{target_year}\g<2>",
            rendered,
        )
        rendered = rendered.replace(
            f"/{template_year}/year-in-data/",
            f"/{target_year}/year-in-data/",
        )
        rendered = rendered.replace(
            f"/data/{template_year}/data.json",
            f"/data/{target_year}/data.json",
        )
        rendered = rendered.replace(
            f"Best Songs {template_year}",
            f"Best Songs {target_year}",
        )
        rendered = rendered.replace(
            f"top songs of {template_year}",
            f"top songs of {target_year}",
        )
        rendered = js_year_re.sub(rf"\g<1>{target_year}\g<3>", rendered)

    if include_jsonld and site_dir is not None:
        data_path = Path(site_dir) / "data" / str(target_year) / "data.json"
        if data_path.is_file():
            data_json = DataJson.model_validate_json(data_path.read_text(encoding="utf-8"))
            description = (
                f"Explore {len(data_json.songs):,} cited songs across "
                f"{len(data_json.config.sources)} Best Songs of {target_year} critic lists on "
                "The Stereo Record, and tune the consensus curve and publication weights yourself."
            )
            rendered = _replace_description_metas(rendered, description)

            jsonld_str = render_top_songs_jsonld(data_json, top_n=25)
            script_block = (
                '    <script id="year-itemlist-jsonld" type="application/ld+json">\n'
                f"{jsonld_str}\n"
                "    </script>\n"
            )
            rendered, head_subs = re.subn(
                r"^([ \t]*)</head>",
                lambda m: f"{script_block}{m.group(1)}</head>",
                rendered,
                count=1,
                flags=re.MULTILINE | re.IGNORECASE,
            )
            if head_subs != 1:
                raise ValueError("Template HTML is missing closing </head> tag")

            noscript_block = render_top_songs_noscript(data_json, top_n=25)
            rendered, song_list_subs = re.subn(
                r'^([ \t]*)(<div\b[^>]*\bid="song-list"[^>]*>\s*</div>)',
                lambda m: f"{m.group(1)}{m.group(2)}\n{m.group(1)}{noscript_block}",
                rendered,
                count=1,
                flags=re.MULTILINE,
            )
            if song_list_subs != 1:
                raise ValueError('Template HTML is missing <div id="song-list"></div> anchor')

    return rendered


def render_year_in_data_html(
    template_html: str,
    year: int,
    site_dir: Path | None = None,
) -> str:
    """Render a crawlable ``site/<year>/year-in-data/index.html`` page with pre-rendered stats."""
    target_year = _validate_year(year)
    rendered = render_year_html(
        template_html,
        target_year,
        site_dir,
        include_jsonld=False,
    )

    data_json: DataJson | None = None
    cross_year: CrossYearJson | None = None
    if site_dir is not None:
        data_path = Path(site_dir) / "data" / str(target_year) / "data.json"
        if data_path.is_file():
            data_json = DataJson.model_validate_json(data_path.read_text(encoding="utf-8"))
            cross_path = Path(site_dir) / "data" / str(target_year) / "cross_year.json"
            if cross_path.is_file():
                cross_year = CrossYearJson.model_validate_json(
                    cross_path.read_text(encoding="utf-8")
                )

    page_title = f"The Stereo Record · {target_year} Year in Data"
    canonical_url = f"{CANONICAL_ORIGIN}/{target_year}/year-in-data/"
    if data_json is not None:
        description = (
            f"Explore {len(data_json.songs):,} cited songs across {len(data_json.config.sources)} "
            f"critic lists, top {target_year} artists, publication overlap, curve risers, and "
            f"genre trends on The Stereo Record."
        )
    else:
        description = (
            f"Explore {target_year} Best Songs of the Year artist rankings, critic list overlap, "
            f"curve risers, and genre trends on The Stereo Record."
        )

    year_canonical = f"{CANONICAL_ORIGIN}/{target_year}/"
    if year_canonical not in rendered:
        raise ValueError(f"Rendered HTML is missing canonical URL {year_canonical!r}")
    rendered = rendered.replace(year_canonical, canonical_url)

    year_title = f"The Stereo Record · Best Songs {target_year}"
    if year_title not in rendered:
        raise ValueError(f"Rendered HTML is missing title {year_title!r}")
    rendered = rendered.replace(year_title, page_title)

    rendered = _replace_description_metas(rendered, description)

    if cross_year is not None:
        cross_preload = (
            "    <link\n"
            '      rel="preload"\n'
            f'      href="/data/{target_year}/cross_year.json"\n'
            '      as="fetch"\n'
            '      type="application/json"\n'
            '      crossorigin="anonymous"\n'
            "    />"
        )
        rendered, preload_subs = re.subn(
            r'(<link\b[^>]*\bhref="/data/years\.json"[^>]*/>)',
            lambda m: f"{m.group(1)}\n{cross_preload}",
            rendered,
            count=1,
        )
        if preload_subs == 0:
            rendered = re.sub(
                r"^([ \t]*)</head>",
                lambda m: f"{cross_preload}\n{m.group(1)}</head>",
                rendered,
                count=1,
                flags=re.MULTILINE | re.IGNORECASE,
            )

    def _add_body_year_data_class(match: re.Match[str]) -> str:
        attrs = match.group(1) or ""
        class_m = re.search(r'\bclass="([^"]*)"', attrs)
        if class_m:
            existing = class_m.group(1).strip()
            classes = (
                f"{existing} view-year-data".strip()
                if "view-year-data" not in existing.split()
                else existing
            )
            new_attrs = (
                attrs[: class_m.start()]
                + f'class="{classes}"'
                + attrs[class_m.end() :]
            )
            return f"<body{new_attrs}>"
        return f'<body{attrs} class="view-year-data">'

    rendered, body_subs = re.subn(
        r"<body(\s[^>]*)?>",
        _add_body_year_data_class,
        rendered,
        count=1,
    )
    if body_subs != 1:
        raise ValueError("Template HTML is missing <body> tag")

    rendered = re.sub(
        r'(<li\b[^>]*\bclass="[^"]*\bnav-item-ranking-only\b[^"]*"[^>]*?)(?<!\bhidden)(>)',
        r"\1 hidden\2",
        rendered,
    )
    rendered = re.sub(
        r'(<li\b[^>]*\bclass="[^"]*\bnav-item-year-data-only\b[^"]*"[^>]*?)\s+hidden(?=[\s>])([^>]*>)',
        r"\1\2",
        rendered,
        count=1,
    )

    rendered, ranking_subs = re.subn(
        r'(<div\b[^>]*\bid="ranking-view"[^>]*?)(?<!\bhidden)(>)',
        r"\1 hidden\2",
        rendered,
        count=1,
    )
    if ranking_subs != 1:
        raise ValueError('Template HTML is missing <div id="ranking-view"> anchor')

    rendered, yd_view_subs = re.subn(
        r'(<section\b[^>]*\bid="year-data-view"[^>]*?)\s+hidden(?=[\s>])([^>]*>)',
        r"\1\2",
        rendered,
        count=1,
    )
    if yd_view_subs != 1:
        raise ValueError(
            'Template HTML is missing hidden <section id="year-data-view"> anchor'
        )

    yd_content_re = re.compile(
        r'(<div\b[^>]*\bid="year-data-content"[^>]*>)\s*(</div>)'
    )
    if not yd_content_re.search(rendered):
        raise ValueError(
            'Template HTML is missing <div id="year-data-content"></div> anchor'
        )
    if data_json is not None:
        body_html = render_year_in_data_body_html(data_json, cross_year)
        rendered = yd_content_re.sub(
            lambda m: f"{m.group(1)}{body_html}{m.group(2)}",
            rendered,
            count=1,
        )

    return rendered


def render_sitemap_xml(years: list[int], site_dir: Path | None = None) -> str:
    """Render a deterministic ``sitemap.xml`` listing canonical per-year, Year in Data, and 3D analysis URLs."""
    if not years:
        raise ValueError("years must be non-empty")
    validated = [_validate_year(year) for year in years]
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for year in validated:
        lines.append("  <url>")
        lines.append(f"    <loc>{CANONICAL_ORIGIN}/{year}/</loc>")
        lines.append("  </url>")
        lines.append("  <url>")
        lines.append(f"    <loc>{CANONICAL_ORIGIN}/{year}/year-in-data/</loc>")
        lines.append("  </url>")
        if site_dir is not None:
            analysis_dir = Path(site_dir) / "analysis" / str(year)
            if analysis_dir.is_dir():
                for html_file in sorted(analysis_dir.glob("*.html")):
                    lines.append("  <url>")
                    lines.append(
                        f"    <loc>{CANONICAL_ORIGIN}/analysis/{year}/{html_file.name}</loc>"
                    )
                    lines.append("  </url>")
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


def _load_manifest_years(manifest_path: Path) -> list[int]:
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing years manifest: {manifest_path}")
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"{manifest_path} must be a non-empty JSON list")
    years: list[int] = []
    for entry in raw:
        if not isinstance(entry, dict) or "year" not in entry:
            raise ValueError(f"Invalid year entry in {manifest_path}: {entry!r}")
        years.append(_validate_year(entry["year"]))
    return years


def sync_year_html_shells(site_dir: Path) -> list[Path]:
    """Write ``site/<year>/index.html``, ``site/<year>/year-in-data/index.html``, and ``site/sitemap.xml``."""
    site_path = Path(site_dir)
    template_path = site_path / "index.html"
    if not template_path.is_file():
        raise FileNotFoundError(f"Missing template HTML: {template_path}")

    template_html = template_path.read_text(encoding="utf-8")
    years = _load_manifest_years(site_path / "data" / "years.json")

    written: list[Path] = []
    for year in years:
        out_dir = site_path / str(year)
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / "index.html"
        out_path.write_text(
            render_year_html(template_html, year, site_path),
            encoding="utf-8",
        )
        written.append(out_path)

        yd_dir = out_dir / "year-in-data"
        yd_dir.mkdir(parents=True, exist_ok=True)
        yd_path = yd_dir / "index.html"
        yd_path.write_text(
            render_year_in_data_html(template_html, year, site_path),
            encoding="utf-8",
        )
        written.append(yd_path)

    sitemap_path = site_path / "sitemap.xml"
    sitemap_path.write_text(render_sitemap_xml(years, site_path), encoding="utf-8")
    written.append(sitemap_path)
    return written


def check_year_html_shells(site_dir: Path) -> list[Path]:
    """Return any per-year shell paths, Year in Data shells, or ``sitemap.xml`` missing or out of sync."""
    site_path = Path(site_dir)
    template_path = site_path / "index.html"
    if not template_path.is_file():
        raise FileNotFoundError(f"Missing template HTML: {template_path}")

    template_html = template_path.read_text(encoding="utf-8")
    years = _load_manifest_years(site_path / "data" / "years.json")

    mismatched: list[Path] = []
    for year in years:
        shell_path = site_path / str(year) / "index.html"
        expected = render_year_html(template_html, year, site_path)
        if not shell_path.is_file() or shell_path.read_text(encoding="utf-8") != expected:
            mismatched.append(shell_path)

        yd_path = site_path / str(year) / "year-in-data" / "index.html"
        expected_yd = render_year_in_data_html(template_html, year, site_path)
        if not yd_path.is_file() or yd_path.read_text(encoding="utf-8") != expected_yd:
            mismatched.append(yd_path)

    sitemap_path = site_path / "sitemap.xml"
    expected_sitemap = render_sitemap_xml(years, site_path)
    if not sitemap_path.is_file() or sitemap_path.read_text(encoding="utf-8") != expected_sitemap:
        mismatched.append(sitemap_path)
    return mismatched


def _cli_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate or verify per-year static HTML shells from site/index.html."
    )
    parser.add_argument(
        "site_dir",
        nargs="?",
        default=str(Path(__file__).resolve().parents[3] / "site"),
        help="Path to the static site root directory (default: repo site/).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify on-disk per-year shells match render_year_html() without writing.",
    )
    args = parser.parse_args(argv)
    site_path = Path(args.site_dir).resolve()

    if args.check:
        mismatched = check_year_html_shells(site_path)
        if mismatched:
            for path in mismatched:
                print(f"Out of sync: {path}")
            return 1
        print(f"All per-year HTML shells in {site_path} are in sync.")
        return 0

    written = sync_year_html_shells(site_path)
    for path in written:
        print(f"Synced {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli_main())
