"""Unit tests for the single-curve reference ranking engine and data.json exporter."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from consensus_songs.ranking import (
    ARTIST_BOOST_DECAY,
    ARTIST_BOOST_WEIGHT,
    CONVICTION_CURVE_POSITION,
    DEFAULT_CURVE_POSITION,
    artist_group_key,
    build_year_data_json,
    curve_weight,
    js_round,
    load_data_json,
    rank_songs,
    rank_songs_dataframe,
    write_data_json,
)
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
    YouTubeMedia,
)


def _sample_payload() -> DataJson:
    return DataJson(
        year=2026,
        config=AppConfig(
            ranking=RankingConfig(curve_position=25.0, min_sources=1),
            clusters={
                "Critical Authority": ClusterConfig(
                    name="Critical Authority",
                    descriptor="Major institutions.",
                ),
                "Tastemakers": ClusterConfig(
                    name="Tastemakers",
                    descriptor="Indie trendsetters.",
                ),
                "Mainstream": ClusterConfig(
                    name="Mainstream",
                    descriptor="Broad media.",
                ),
            },
            sources={
                "Guardian": SourceConfig(
                    url="https://www.theguardian.com/music/2026",
                    weight=0.9,
                    cluster="Critical Authority",
                    type="ranked",
                    song_count=27,
                    full_name="The Guardian",
                    shadow_rank=15.5,
                ),
                "Pitchfork": SourceConfig(
                    url="https://pitchfork.com/2026",
                    weight=1.0,
                    cluster="Tastemakers",
                    type="ranked",
                    song_count=100,
                ),
                "AP": SourceConfig(
                    url="https://apnews.com/2026",
                    weight=0.6,
                    cluster="Mainstream",
                    type="unranked",
                    song_count=10,
                    full_name="Associated Press",
                    shadow_rank=5.5,
                ),
            },
        ),
        songs=[
            Song(
                id="SONG_BROAD",
                artist="Broad Artist",
                name="Consensus Anthem",
                list_count=3,
                sources=[
                    SourceCitation(name="AP", uses_shadow_rank=True),
                    SourceCitation(name="Pitchfork", rank=8),
                    SourceCitation(name="Guardian", uses_shadow_rank=True),
                ],
                media=SongMedia(spotify=SpotifyMedia(id="sp1")),
            ),
            Song(
                id="SONG_PASSION",
                artist="Passion Artist",
                name="Critic Obsession",
                list_count=1,
                sources=[
                    SourceCitation(name="Pitchfork", rank=1, quote="masterpiece"),
                ],
                media=SongMedia(youtube=YouTubeMedia(video_id="yt1")),
            ),
            Song(
                id="SONG_GUARDIAN_LEAD",
                artist="Hybrid Artist",
                name="Lead Slot",
                list_count=1,
                sources=[
                    SourceCitation(name="Guardian", rank=2),
                ],
            ),
        ],
    )


def test_curve_weight_anchor_benchmarks() -> None:
    assert DEFAULT_CURVE_POSITION == 25.0
    assert CONVICTION_CURVE_POSITION == 75.0

    # Rank #1 is identically 1.0 across all curve positions
    for c in (0.0, 15.0, 25.0, 50.0, 75.0, 90.0, 100.0):
        assert curve_weight(1.0, c) == 1.0

    # C = 0 (Left Overdrive): K = 64, P = 1 -> 65 / (r + 64)
    for r in (2.0, 10.0, 25.0, 50.0, 200.0):
        assert math.isclose(curve_weight(r, 0.0), 65.0 / (r + 64.0), rel_tol=1e-12)

    # C = 25 (Default Consensus): K = 64 * 0.75^4 = 20.25, P = 1 + 2 * 0.25^6
    k25 = 64.0 * (0.75 ** 4)
    p25 = 1.0 + 2.0 * (0.25 ** 6)
    for r in (2.0, 5.5, 10.0, 15.5, 50.0, 200.0):
        assert math.isclose(
            curve_weight(r, DEFAULT_CURVE_POSITION),
            math.pow((1.0 + k25) / (r + k25), p25),
            rel_tol=1e-12,
        )

    # C = 50 (Balanced Midpoint): K = 64 * 0.5^4 = 4.0, P = 1 + 2 * 0.5^6 = 1.03125
    for r in (2.0, 5.5, 10.0, 15.5, 50.0, 200.0):
        assert math.isclose(
            curve_weight(r, 50.0),
            math.pow(5.0 / (r + 4.0), 1.03125),
            rel_tol=1e-12,
        )

    # C = 75 (Conviction snap mark): K = 64 * 0.25^4 = 0.25, P = 1 + 2 * 0.75^6
    k75 = 64.0 * (0.25 ** 4)
    p75 = 1.0 + 2.0 * (0.75 ** 6)
    for r in (2.0, 5.5, 10.0, 15.5, 50.0, 200.0):
        assert math.isclose(
            curve_weight(r, CONVICTION_CURVE_POSITION),
            math.pow((1.0 + k75) / (r + k75), p75),
            rel_tol=1e-12,
        )

    # C = 100 (Right Overdrive / Pure #1 Obsession): K = 0, P = 3 -> r ** -3
    for r in (2.0, 10.0, 25.0, 50.0, 200.0):
        assert math.isclose(curve_weight(r, 100.0), math.pow(r, -3.0), rel_tol=1e-12)


def test_curve_weight_strict_monotonicity_in_rank_and_curve_position() -> None:
    t_grid = np.linspace(0.0, 100.0, 401)
    for r in (1.5, 2.0, 3.0, 5.5, 10.0, 15.5, 30.5, 50.0, 100.0, 200.0, 250.0):
        values = [curve_weight(r, float(t)) for t in t_grid]
        diffs = np.diff(values)
        assert np.all(diffs < 0.0), f"Non-monotonic in t at rank={r}"

    r_grid = np.linspace(1.0, 250.0, 300)
    for t in (0.0, 12.0, 30.0, 45.0, 60.0, 75.0, 88.0, 100.0):
        values = [curve_weight(float(r), t) for r in r_grid]
        diffs = np.diff(values)
        assert np.all(diffs < 0.0), f"Non-monotonic in rank at t={t}"


def test_purely_additive_scoring_and_hybrid_shadow_rank() -> None:
    payload = _sample_payload()
    ranked = rank_songs(payload, curve_position=25.0)
    assert len(ranked) == 3

    by_id = {item.song.id: item for item in ranked}
    broad = by_id["SONG_BROAD"]

    expected_ap = 0.6 * curve_weight(5.5, 25.0)
    expected_pf = 1.0 * curve_weight(8.0, 25.0)
    expected_gdn = 0.9 * curve_weight(15.5, 25.0)
    assert math.isclose(
        broad.raw_score,
        expected_ap + expected_pf + expected_gdn,
        rel_tol=1e-12,
    )
    assert broad.rank == 1
    assert math.isclose(broad.normalized_score, 1.0, rel_tol=1e-12)

    # Lead Guardian track uses integer rank=2, not shadow_rank=15.5
    lead = by_id["SONG_GUARDIAN_LEAD"]
    assert math.isclose(lead.raw_score, 0.9 * curve_weight(2.0, 25.0), rel_tol=1e-12)

    # Customizing Guardian's shadow_rank updates bundled citations without altering ranked citations
    ranked_custom_shadow = rank_songs(payload, curve_position=25.0, shadow_ranks={"Guardian": 3.0})
    by_id_custom = {item.song.id: item for item in ranked_custom_shadow}
    assert math.isclose(
        by_id_custom["SONG_GUARDIAN_LEAD"].raw_score,
        lead.raw_score,
        rel_tol=1e-12,
    )
    assert by_id_custom["SONG_BROAD"].raw_score > broad.raw_score


def test_curve_shift_flips_consensus_vs_passion_winner() -> None:
    payload = _sample_payload()
    # At Consensus (C=25), 3-list SONG_BROAD beats 1-list Pitchfork #1 SONG_PASSION
    cons = rank_songs(payload, curve_position=25.0)
    assert cons[0].song.id == "SONG_BROAD"

    # At Extreme Passion (C=100), Pitchfork #1 (1.0 pts) beats SONG_BROAD
    passion = rank_songs(payload, curve_position=100.0)
    assert passion[0].song.id == "SONG_PASSION"


def test_zero_weight_excludes_zeroed_songs_and_updates_min_sources() -> None:
    payload = _sample_payload()
    # Disabling Pitchfork completely removes SONG_PASSION (whose only citation was Pitchfork)
    no_pf = rank_songs(payload, source_weights={"Pitchfork": 0.0})
    ids = [item.song.id for item in no_pf]
    assert "SONG_PASSION" not in ids
    assert "SONG_BROAD" in ids

    # SONG_BROAD now has 2 active sources (AP + Guardian), so min_sources=3 excludes it
    no_pf_min3 = rank_songs(payload, min_sources=3, source_weights={"Pitchfork": 0.0})
    assert no_pf_min3 == []

    # Disabling all sources yields an empty ranking cleanly
    all_zero = rank_songs(
        payload,
        source_weights={"Guardian": 0.0, "Pitchfork": 0.0, "AP": 0.0},
    )
    assert all_zero == []


def test_js_round_and_deterministic_tie_breaking() -> None:
    assert js_round(0.5) == 1
    assert js_round(2.5) == 3
    assert js_round(2.4999999) == 2

    payload = DataJson(
        year=2026,
        config=AppConfig(
            ranking=RankingConfig(curve_position=25.0, min_sources=1),
            clusters={"C": ClusterConfig(name="C", descriptor="Desc")},
            sources={
                "S1": SourceConfig(url="https://s1.example", weight=1.0, cluster="C", type="ranked", song_count=10),
                "S2": SourceConfig(url="https://s2.example", weight=1.0, cluster="C", type="ranked", song_count=10),
            },
        ),
        songs=[
            Song(id="ID_B", artist="Zed", name="Beta", list_count=1, sources=[SourceCitation(name="S1", rank=5)]),
            Song(id="ID_A1", artist="Beta Artist", name="Alpha", list_count=1, sources=[SourceCitation(name="S2", rank=5)]),
            Song(id="ID_A0", artist="Alpha Artist", name="Alpha", list_count=1, sources=[SourceCitation(name="S1", rank=5)]),
        ],
    )
    ranked = rank_songs(payload)
    assert [r.song.id for r in ranked] == ["ID_A0", "ID_A1", "ID_B"]


def test_build_write_and_load_year_data_json_roundtrip(tmp_path: Path) -> None:
    sources_meta = {
        "The Guardian": {
            "url": "https://www.theguardian.com/music/2026",
            "weight": 0.9,
            "short_name": "Guardian",
            "cluster": "Critical Authority",
            "type": "ranked",
            "shadow_rank": 15.5,
        },
        "Associated Press": {
            "url": "https://apnews.com/2026",
            "weight": 0.6,
            "short_name": "AP",
            "cluster": "Mainstream",
            "type": "unranked",
            "shadow_rank": 5.5,
        },
    }
    clusters = {
        "Critical Authority": {"name": "Critical Authority", "descriptor": "Major critics."},
        "Mainstream": {"name": "Mainstream", "descriptor": "Mass media."},
    }
    media_df = pd.DataFrame(
        [
            {
                "canonical_id": "ISRC001",
                "canonical_artist": "Tinashe",
                "canonical_title": "Melatonin",
                "spotify_id": "sp_tinashe",
                "spotify_artist0_id": "art_tinashe",
                "youtube_video_id": "ytv_1",
                "youtube_music_id": "ytm_1",
                "apple_music_url": "https://geo.music.apple.com/us/album/x/1?i=2",
                "bandcamp_url": "https://tinashe.bandcamp.com/track/melatonin",
                "soundcloud_url": "https://soundcloud.com/tinashe/melatonin",
                "other_url": None,
                "genres": "Alternative R&B",
            },
            {
                "canonical_id": "ISRC002",
                "canonical_artist": "Robyn",
                "canonical_title": "Dopamine",
                "spotify_id": "sp_robyn",
                "spotify_artist0_id": "art_robyn",
                "youtube_video_id": None,
                "youtube_music_id": "ytm_2",
                "apple_music_url": None,
                "bandcamp_url": float("nan"),
                "soundcloud_url": float("nan"),
                "other_url": float("nan"),
                "genres": "Synth-Pop",
            },
        ]
    )
    quotes_df = pd.DataFrame(
        [
            {
                "source": "The Guardian",
                "canonical_id": "ISRC001",
                "rank": 1,
                "uses_shadow_rank": False,
                "quote": "hypnotic late-night synth",
                "review_url": "https://www.theguardian.com/music/2026#track-1",
            },
            {
                "source": "Associated Press",
                "canonical_id": "ISRC001",
                "rank": None,
                "uses_shadow_rank": True,
                "quote": "irresistible groove",
                "review_url": "https://apnews.com/2026",
            },
            {
                "source": "The Guardian",
                "canonical_id": "ISRC002",
                "rank": None,
                "uses_shadow_rank": True,
                "quote": None,
                "review_url": "https://www.theguardian.com/music/2026",
            },
        ]
    )

    data_json = build_year_data_json(
        year=2026,
        sources_meta=sources_meta,
        cluster_metadata=clusters,
        media_df=media_df,
        quotes_df=quotes_df,
    )
    assert data_json.year == 2026
    assert data_json.config.sources["Guardian"].song_count == 2
    assert data_json.config.sources["Guardian"].full_name == "The Guardian"
    assert data_json.config.sources["Guardian"].shadow_rank == 15.5
    assert data_json.songs[0].id == "ISRC001"
    # Identical canonical article URL is omitted; per-song #anchor URL is preserved
    assert data_json.songs[0].sources[0].review_url == "https://www.theguardian.com/music/2026#track-1"
    assert data_json.songs[0].sources[1].review_url is None
    assert data_json.songs[0].media.bandcamp is not None
    assert data_json.songs[0].media.soundcloud is not None

    out_file = tmp_path / "data.json"
    write_data_json(data_json, out_file)
    reloaded = load_data_json(out_file)
    assert reloaded == data_json

    df = rank_songs_dataframe(reloaded)
    assert list(df["id"]) == ["ISRC001", "ISRC002"]


def test_real_2026_data_json_validates_and_ranks() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    data_path = repo_root / "site" / "data" / "2026" / "data.json"
    if not data_path.exists():
        pytest.skip("site/data/2026/data.json not present")

    payload = load_data_json(data_path)
    assert payload.year == 2026
    assert len(payload.config.sources) >= 28
    assert len(payload.songs) >= 900

    ranked_cons = rank_songs(payload, curve_position=25.0)
    ranked_conv = rank_songs(payload, curve_position=75.0)
    assert len(ranked_cons) == len(payload.songs)
    assert len(ranked_conv) == len(payload.songs)
    assert math.isclose(ranked_cons[0].normalized_score, 1.0, rel_tol=1e-12)
    assert math.isclose(ranked_conv[0].normalized_score, 1.0, rel_tol=1e-12)


def test_fractional_rank_scoring_and_metadata_roundtrip(tmp_path: Path) -> None:
    sources_meta = {
        "The FADER": {
            "url": "https://www.thefader.com/2025",
            "weight": 1.0,
            "short_name": "FADER",
            "cluster": "Tastemakers",
            "type": "ranked",
            "card_name": "FADER",
            "badge_label": "Fractional",
            "note": "Published tie-breaker at #6.7",
        },
        "Plain Source": {
            "url": "https://plain.example/2025",
            "weight": 0.5,
            "short_name": "Plain",
            "cluster": "Tastemakers",
            "type": "unranked",
            "shadow_rank": 5.5,
            "card_name": "   ",
            "badge_label": None,
            "note": "",
        },
    }
    clusters = {
        "Tastemakers": {"name": "Tastemakers", "descriptor": "Indie tastemakers."},
    }
    media_df = pd.DataFrame(
        [
            {"canonical_id": "R6", "canonical_artist": "Artist A", "canonical_title": "Rank Six"},
            {"canonical_id": "R6_7", "canonical_artist": "Artist B", "canonical_title": "Rank Six Point Seven"},
            {"canonical_id": "R7", "canonical_artist": "Artist C", "canonical_title": "Rank Seven"},
        ]
    )
    quotes_df = pd.DataFrame(
        [
            {"source": "The FADER", "canonical_id": "R6", "rank": 6.0, "uses_shadow_rank": False},
            {"source": "The FADER", "canonical_id": "R6_7", "rank": 6.7, "uses_shadow_rank": False},
            {"source": "The FADER", "canonical_id": "R7", "rank": 7.0, "uses_shadow_rank": False},
            {"source": "Plain Source", "canonical_id": "R7", "rank": pd.NA, "uses_shadow_rank": True},
        ]
    )

    payload = build_year_data_json(
        year=2025,
        sources_meta=sources_meta,
        cluster_metadata=clusters,
        media_df=media_df,
        quotes_df=quotes_df,
        edition_note="  2025 archive  ",
    )
    assert payload.year == 2025
    assert payload.config.edition_note == "2025 archive"
    assert payload.config.sources["FADER"].card_name == "FADER"
    assert payload.config.sources["FADER"].badge_label == "Fractional"
    assert payload.config.sources["FADER"].note == "Published tie-breaker at #6.7"
    assert payload.config.sources["Plain"].card_name is None
    assert payload.config.sources["Plain"].badge_label is None
    assert payload.config.sources["Plain"].note is None

    # Check fractional vs whole-int normalization on citations
    cits_by_id = {s.id: s.sources[0] for s in payload.songs}
    assert isinstance(cits_by_id["R6"].rank, int)
    assert cits_by_id["R6"].rank == 6
    assert isinstance(cits_by_id["R6_7"].rank, float)
    assert cits_by_id["R6_7"].rank == 6.7

    # Isolate FADER only to verify rank=6.7 scores strictly between rank=6 and rank=7
    ranked = rank_songs(payload, source_weights={"Plain": 0.0})
    assert [item.song.id for item in ranked] == ["R6", "R6_7", "R7"]
    assert ranked[0].raw_score > ranked[1].raw_score > ranked[2].raw_score

    out_file = tmp_path / "data_2025.json"
    write_data_json(payload, out_file)
    raw_text = out_file.read_text(encoding="utf-8")
    assert '"edition_note":"2025 archive"' in raw_text
    assert '"badge_label":"Fractional"' in raw_text
    song_lines = [
        line for line in raw_text.splitlines() if line.startswith('  {"id":')
    ]
    assert len(song_lines) == len(payload.songs)
    source_lines = [
        line
        for line in raw_text.splitlines()
        if line.startswith("    ") and '"full_name":' in line
    ]
    assert len(source_lines) == len(payload.config.sources)
    reloaded = load_data_json(out_file)
    assert reloaded == payload


def test_curve_weight_matches_single_unified_product_formula() -> None:
    """Verify the About modal's Zipf–Mandelbrot W(r) formula matches curve_weight() identically."""
    for c_step in range(201):
        c = c_step * 0.5
        k = 64.0 * ((1.0 - c / 100.0) ** 4)
        p = 1.0 + 2.0 * ((c / 100.0) ** 6)

        for r in (1.0, 2.0, 3.0, 5.5, 6.7, 10.0, 15.5, 25.0, 50.0, 100.0, 200.0):
            unified = ((1.0 + k) / (r + k)) ** p
            assert math.isclose(curve_weight(r, c), unified, rel_tol=1e-13, abs_tol=1e-15)


def test_artist_acclaim_boost_lead_only_decay_and_min_sources_interaction() -> None:
    payload = DataJson(
        year=2026,
        config=AppConfig(
            ranking=RankingConfig(curve_position=25.0, min_sources=1),
            clusters={"C": ClusterConfig(name="C", descriptor="Desc")},
            sources={
                "S1": SourceConfig(
                    url="https://s1.example", weight=1.0, cluster="C", type="ranked", song_count=50
                ),
                "S2": SourceConfig(
                    url="https://s2.example", weight=1.0, cluster="C", type="ranked", song_count=50
                ),
                "S3": SourceConfig(
                    url="https://s3.example", weight=1.0, cluster="C", type="ranked", song_count=50
                ),
            },
        ),
        songs=[
            Song(
                id="A_LEAD",
                artist="Album Star",
                artist_id="sp_album_star",
                name="Lead Hit",
                list_count=2,
                sources=[SourceCitation(name="S1", rank=3), SourceCitation(name="S2", rank=5)],
            ),
            Song(
                id="A_SECOND",
                artist="Album Star & Featured Friend",
                artist_id="sp_album_star",
                name="Second Single",
                list_count=2,
                sources=[SourceCitation(name="S2", rank=6), SourceCitation(name="S3", rank=8)],
            ),
            Song(
                id="A_DEEP",
                artist="Album Star",
                artist_id="sp_album_star",
                name="Deep Cut",
                list_count=1,
                sources=[SourceCitation(name="S3", rank=12)],
            ),
            Song(
                id="OFF_1",
                artist="Off-Grid Duo",
                name="Tape One",
                list_count=2,
                sources=[SourceCitation(name="S1", rank=4), SourceCitation(name="S3", rank=10)],
            ),
            Song(
                id="OFF_2",
                artist="  off-grid duo ",
                name="Tape Two",
                list_count=1,
                sources=[SourceCitation(name="S2", rank=9)],
            ),
            Song(
                id="SOLO_TOP",
                artist="Solo Smash",
                artist_id="sp_solo",
                name="One Huge Song",
                list_count=2,
                sources=[SourceCitation(name="S1", rank=1), SourceCitation(name="S2", rank=2)],
            ),
        ],
    )

    assert artist_group_key(payload.songs[0]) == "id:sp_album_star"
    assert artist_group_key(payload.songs[1]) == "id:sp_album_star"
    assert artist_group_key(payload.songs[3]) == "name:off-grid duo"
    assert artist_group_key(payload.songs[4]) == "name:off-grid duo"

    base_by_id = {r.song.id: r for r in rank_songs(payload, artist_boost=False)}
    boosted_by_id = {r.song.id: r for r in rank_songs(payload, artist_boost=True)}

    expected_a_boost = ARTIST_BOOST_WEIGHT * (
        1.0 * base_by_id["A_SECOND"].raw_score
        + ARTIST_BOOST_DECAY * base_by_id["A_DEEP"].raw_score
    )
    a_lead = boosted_by_id["A_LEAD"]
    assert math.isclose(a_lead.base_score, base_by_id["A_LEAD"].raw_score, rel_tol=1e-12)
    assert math.isclose(a_lead.artist_boost, expected_a_boost, rel_tol=1e-12)
    assert math.isclose(a_lead.raw_score, a_lead.base_score + expected_a_boost, rel_tol=1e-12)
    assert [d.song_id for d in a_lead.artist_boost_details] == ["A_SECOND", "A_DEEP"]
    assert math.isclose(a_lead.artist_boost_details[1].decay_factor, ARTIST_BOOST_DECAY)

    # Non-lead songs receive zero boost
    for non_lead_id in ("A_SECOND", "A_DEEP", "OFF_2", "SOLO_TOP"):
        assert boosted_by_id[non_lead_id].artist_boost == 0.0
        assert boosted_by_id[non_lead_id].artist_boost_details == ()
        assert math.isclose(
            boosted_by_id[non_lead_id].raw_score,
            base_by_id[non_lead_id].raw_score,
            rel_tol=1e-12,
        )

    # Fallback lowercase-name artist grouping boosts OFF_1 from OFF_2
    assert math.isclose(
        boosted_by_id["OFF_1"].artist_boost,
        ARTIST_BOOST_WEIGHT * base_by_id["OFF_2"].raw_score,
        rel_tol=1e-12,
    )

    # Raising min_sources=2 hides 1-list songs (A_DEEP, OFF_2) from output, while preserving
    # their split-vote boost contributions to 2-list lead songs (A_LEAD, OFF_1)
    min2_by_id = {r.song.id: r for r in rank_songs(payload, min_sources=2, artist_boost=True)}
    assert "A_DEEP" not in min2_by_id
    assert "OFF_2" not in min2_by_id
    assert math.isclose(min2_by_id["A_LEAD"].artist_boost, expected_a_boost, rel_tol=1e-12)
    assert math.isclose(
        min2_by_id["OFF_1"].artist_boost,
        boosted_by_id["OFF_1"].artist_boost,
        rel_tol=1e-12,
    )

    # Muting S3 zeroes A_DEEP completely so it drops out of A_LEAD's boost details
    muted_s3 = {
        r.song.id: r
        for r in rank_songs(payload, artist_boost=True, source_weights={"S3": 0.0})
    }
    assert [d.song_id for d in muted_s3["A_LEAD"].artist_boost_details] == ["A_SECOND"]


def test_one_song_per_artist_deduplication_and_curve_leader_swap() -> None:
    payload = DataJson(
        year=2026,
        config=AppConfig(
            ranking=RankingConfig(curve_position=25.0, min_sources=1),
            clusters={"C": ClusterConfig(name="C", descriptor="Desc")},
            sources={
                "S1": SourceConfig(
                    url="https://s1.example", weight=1.0, cluster="C", type="ranked", song_count=50
                ),
                "S2": SourceConfig(
                    url="https://s2.example", weight=1.0, cluster="C", type="ranked", song_count=50
                ),
                "S3": SourceConfig(
                    url="https://s3.example", weight=1.0, cluster="C", type="ranked", song_count=50
                ),
            },
        ),
        songs=[
            Song(
                id="SPLIT_CONS",
                artist="Split Artist",
                artist_id="sp_split",
                name="Broad Mid-Rank Track",
                list_count=3,
                sources=[
                    SourceCitation(name="S1", rank=12),
                    SourceCitation(name="S2", rank=14),
                    SourceCitation(name="S3", rank=15),
                ],
            ),
            Song(
                id="SPLIT_PASSION",
                artist="Split Artist",
                artist_id="sp_split",
                name="Number One Passion",
                list_count=1,
                sources=[SourceCitation(name="S1", rank=1)],
            ),
            Song(
                id="OTHER_SONG",
                artist="Other Artist",
                artist_id="sp_other",
                name="Steady Track",
                list_count=2,
                sources=[SourceCitation(name="S2", rank=4), SourceCitation(name="S3", rank=4)],
            ),
        ],
    )

    # At Consensus (25), SPLIT_CONS leads Split Artist and absorbs boost from SPLIT_PASSION
    cons_one = rank_songs(payload, curve_position=25.0, artist_boost=True, one_per_artist=True)
    assert len(cons_one) == 2
    assert [r.rank for r in cons_one] == [1, 2]
    assert math.isclose(cons_one[0].normalized_score, 1.0, rel_tol=1e-12)
    split_cons_entry = next(r for r in cons_one if r.song.artist_id == "sp_split")
    assert split_cons_entry.song.id == "SPLIT_CONS"
    assert split_cons_entry.artist_boost > 0.0

    # At Pure #1 Obsession (100), SPLIT_PASSION overtakes SPLIT_CONS as Split Artist's representative
    conv_one = rank_songs(payload, curve_position=100.0, artist_boost=True, one_per_artist=True)
    assert len(conv_one) == 2
    split_conv_entry = next(r for r in conv_one if r.song.artist_id == "sp_split")
    assert split_conv_entry.song.id == "SPLIT_PASSION"
    assert split_conv_entry.artist_boost > 0.0
    assert split_conv_entry.artist_boost_details[0].song_id == "SPLIT_CONS"


def test_filter_ranked_songs_global_order_and_diacritic_search() -> None:
    from consensus_songs.ranking import (
        filter_ranked_songs,
        normalize_search_text,
        split_song_genres,
    )

    assert normalize_search_text("Elias Rønnenfelt & Rosalía — 楽音が") == (
        "elias ronnenfelt & rosalia — 楽音か\u3099"
        if "\u3099" in normalize_search_text("が")
        else "elias ronnenfelt & rosalia — 楽音が"
    )
    assert "ronnenfelt" in normalize_search_text("Elias Rønnenfelt")
    assert "rosalia" in normalize_search_text("Rosalía")
    assert "楽音" in normalize_search_text("楽音")
    assert split_song_genres("Hip-Hop · Alternative R&B · ") == (
        "Hip-Hop",
        "Alternative R&B",
    )

    payload = DataJson(
        year=2026,
        config=AppConfig(
            ranking=RankingConfig(curve_position=25.0, min_sources=1),
            clusters={"C": ClusterConfig(name="C", descriptor="Desc")},
            sources={
                "S1": SourceConfig(
                    url="https://s1.example", weight=1.0, cluster="C", type="ranked", song_count=50
                ),
                "S2": SourceConfig(
                    url="https://s2.example", weight=0.8, cluster="C", type="ranked", song_count=50
                ),
                "S3": SourceConfig(
                    url="https://s3.example", weight=0.6, cluster="C", type="ranked", song_count=50
                ),
            },
        ),
        songs=[
            Song(
                id="SONG_1",
                artist="Tinashe",
                name="Melatonin",
                genres="Alternative R&B · Pop",
                list_count=2,
                sources=[SourceCitation(name="S1", rank=1), SourceCitation(name="S2", rank=2)],
            ),
            Song(
                id="SONG_2",
                artist="Elias Rønnenfelt",
                name="Midnight Wire",
                genres="Post-Punk · Indie Rock",
                list_count=1,
                sources=[SourceCitation(name="S1", rank=3)],
            ),
            Song(
                id="SONG_3",
                artist="Yung Miami",
                name="Spend Dat",
                genres="Hip-Hop · Rap",
                list_count=1,
                sources=[SourceCitation(name="S3", rank=1)],
            ),
        ],
    )

    full = rank_songs(payload)
    assert [r.rank for r in full] == [1, 2, 3]

    # Genre OR + Global Order rank preservation (#1 and #3 keep ranks 1 and 3)
    by_genre = filter_ranked_songs(full, genres=["Pop", "Hip-Hop"])
    assert [(r.song.id, r.rank) for r in by_genre] == [("SONG_1", 1), ("SONG_3", 3)]

    # List OR + Search AND (diacritic-folded multi-token out-of-order query)
    by_query = rank_songs(payload, query="ronnenfelt wire", lists=["S1", "S3"])
    assert [(r.song.id, r.rank) for r in by_query] == [("SONG_2", 2)]


def test_shadow_rank_clamped_without_override_and_nan_uses_shadow_rank() -> None:
    # 1. `rank_songs` clamps out-of-range `src_cfg.shadow_rank` to `[1.0, 100.0]` even without `shadow_ranks` override
    high_src = SourceConfig.model_construct(
        url="https://high.example",
        weight=1.0,
        cluster="C",
        type="unranked",
        song_count=1,
        shadow_rank=150.0,
    )
    low_src = SourceConfig.model_construct(
        url="https://low.example",
        weight=1.0,
        cluster="C",
        type="unranked",
        song_count=1,
        shadow_rank=0.2,
    )
    payload = DataJson.model_construct(
        year=2026,
        config=AppConfig.model_construct(
            ranking=RankingConfig(),
            clusters={"C": ClusterConfig(name="C", descriptor="D")},
            sources={"High": high_src, "Low": low_src},
        ),
        songs=[
            Song(
                id="S_HIGH",
                artist="Artist A",
                name="Song High",
                list_count=1,
                sources=[SourceCitation(name="High", uses_shadow_rank=True)],
            ),
            Song(
                id="S_LOW",
                artist="Artist B",
                name="Song Low",
                list_count=1,
                sources=[SourceCitation(name="Low", uses_shadow_rank=True)],
            ),
        ],
    )
    ranked = {r.song.id: r for r in rank_songs(payload, curve_position=25.0)}
    assert ranked["S_LOW"].source_details[0].rank == 1.0
    assert math.isclose(ranked["S_LOW"].raw_score, curve_weight(1.0, 25.0), rel_tol=1e-12)
    assert ranked["S_HIGH"].source_details[0].rank == 100.0
    assert math.isclose(ranked["S_HIGH"].raw_score, curve_weight(100.0, 25.0), rel_tol=1e-12)

    # 2. `build_year_data_json` treats `uses_shadow_rank=NaN` as False on ranked rows
    built = build_year_data_json(
        year=2026,
        sources_meta={
            "Pitchfork": {
                "url": "https://pitchfork.com/2026",
                "weight": 1.0,
                "cluster": "C",
                "type": "ranked",
            }
        },
        cluster_metadata={"C": {"name": "C", "descriptor": "D"}},
        media_df=pd.DataFrame(
            [{"canonical_id": "ISRC1", "canonical_artist": "Artist", "canonical_title": "N/A"}]
        ),
        quotes_df=pd.DataFrame(
            [
                {
                    "source": "Pitchfork",
                    "canonical_id": "ISRC1",
                    "rank": 4,
                    "uses_shadow_rank": float("nan"),
                    "quote": None,
                    "review_url": None,
                }
            ]
        ),
    )
    assert built.songs[0].name == "N/A"
    assert built.songs[0].sources[0].rank == 4
    assert built.songs[0].sources[0].uses_shadow_rank is None




