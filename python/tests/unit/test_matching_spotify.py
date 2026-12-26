"""Offline unit tests for MatchVerifier, Spotify query builder, caching, and scraped-ID verification."""

from __future__ import annotations

from pathlib import Path

from consensus_songs.matching.spotify import (
    SpotifyCache,
    audit_canonical_dataframe,
    canonicalize_entries,
    create_clean_spotify_query,
    make_minimal_artist_key,
    make_minimal_title_key,
    oxford_comma_join,
    resolutions_to_dataframe,
)
from consensus_songs.matching.verifier import (
    MatchQuery,
    RapidFuzzMatchVerifier,
    TrackCandidate,
)
from consensus_songs.schema import ParsedEntry


def test_query_builder_and_oxford_comma() -> None:
    assert oxford_comma_join(["Tinashe"]) == "Tinashe"
    assert oxford_comma_join(["Madonna", "Charli xcx"]) == "Madonna & Charli xcx"
    assert (
        oxford_comma_join(["Karol G", "Judeline", "Rusowsky"])
        == "Karol G, Judeline, & Rusowsky"
    )

    assert (
        create_clean_spotify_query("R.E.M. and Friends", "F*ck (Live) [feat. Someone]")
        == "year:2025-2026 rem & friends fuck"
    )
    assert (
        create_clean_spotify_query(
            "R!R!Riot",
            "Run Riot Run",
            featuring="ATM Hanson",
            include_year_filter=False,
        )
        == "r!r!riot atm hanson run riot run"
    )


def test_rapidfuzz_verifier_accept_review_reject() -> None:
    verifier = RapidFuzzMatchVerifier()

    # Case/accent/punctuation difference -> auto-accepted (>= 0.95)
    q1 = MatchQuery(artist="ADÉLA", title="Nicole Kidman", target_year=2026)
    c1 = TrackCandidate(
        platform="spotify",
        track_id="sp1",
        artist_names=("Adéla",),
        title="Nicole Kidman",
        isrc="US1232600001",
        release_date="2026-05-01",
    )
    res1 = verifier.verify_match(q1, c1)
    assert res1.status == "accepted"
    assert res1.probability >= 0.95

    # Unexpected Live modifier -> capped into `review` band (< 0.95)
    c_live = TrackCandidate(
        platform="spotify",
        track_id="sp2",
        artist_names=("Adéla",),
        title="Nicole Kidman - Live",
        isrc="US1232600099",
        release_date="2026-09-01",
    )
    res_live = verifier.verify_match(q1, c_live)
    assert res_live.status == "review"
    assert "modifier_mismatch:live" in res_live.warnings

    # Dotted acronym (`LUCKY` vs `L.U.C.K.Y` vs `lucky2`) -> `L.U.C.K.Y` scores 100 and beats `lucky2`
    q_lucky = MatchQuery(artist="Fcukers", title="LUCKY", target_year=2026)
    c_dotted = TrackCandidate(
        platform="spotify",
        track_id="1KoTSKG0vs2vbzMvrbpWjp",
        artist_names=("Fcukers",),
        title="L.U.C.K.Y",
        isrc="GBCFB2500740",
        release_date="2026-03-27",
    )
    c_lucky2 = TrackCandidate(
        platform="spotify",
        track_id="2zljh354j3qDj79AUyLa1t",
        artist_names=("Fcukers", "Cassius", "Uffie"),
        title="lucky2",
        isrc="GBCFB2600828",
        release_date="2026-12-01",
    )
    assert verifier.verify_match(q_lucky, c_dotted).probability > verifier.verify_match(q_lucky, c_lucky2).probability

    # Tribute/karaoke cover artist -> rejected (< 0.50)
    c_cover = TrackCandidate(
        platform="spotify",
        track_id="sp3",
        artist_names=("8-Bit Arcade Tribute",),
        title="Nicole Kidman",
        release_date="2026-06-01",
    )
    res_cover = verifier.verify_match(q1, c_cover)
    assert res_cover.status == "rejected"
    assert res_cover.probability < 0.50


def test_scraped_spotify_cross_verification_and_disagreement(tmp_path: Path) -> None:
    cache_path = tmp_path / "spotify_cache.json"
    cache = SpotifyCache(cache_path, autosave_every=10)

    good_item = {
        "id": "0Fscl5Gt6r9UfJR6OWG1wI",
        "name": "Melatonin",
        "artists": [{"id": "art1", "name": "Tinashe"}],
        "external_ids": {"isrc": "USAT22604256"},
        "album": {"release_date": "2026-08-13"},
        "popularity": 70,
        "is_playable": True,
    }
    diff_item = {
        "id": "9999999999999999999999",
        "name": "Melatonin (Club Dub)",
        "artists": [{"id": "art1", "name": "Tinashe"}],
        "external_ids": {"isrc": "USAT22699999"},
        "album": {"release_date": "2026-10-01"},
        "popularity": 40,
        "is_playable": True,
    }

    q_key = "search:US:5:year:2025-2026 tinashe melatonin"
    cache.put(q_key, {"tracks": {"items": [good_item]}})
    cache.put("id:0Fscl5Gt6r9UfJR6OWG1wI", {"tracks": {"items": [good_item]}})
    cache.put("id:9999999999999999999999", {"tracks": {"items": [diff_item]}})
    cache.save()

    entries = [
        # Entry 1: scraped Spotify ID agrees with text search -> verified_match
        ParsedEntry(
            source="Stereogum",
            rank=2,
            artist="Tinashe",
            title="Melatonin",
            scraped_media={"spotify": "0Fscl5Gt6r9UfJR6OWG1wI"},
        ),
        # Entry 2: scraped Spotify ID has a DIFFERENT ISRC than text search -> flagged for review!
        ParsedEntry(
            source="Associated Press",
            rank=None,
            artist="Tinashe",
            title="Melatonin",
            scraped_media={"spotify": "9999999999999999999999"},
        ),
    ]

    review_csv = tmp_path / "review_queue.csv"
    resolutions, stats, review_df = canonicalize_entries(
        entries,
        cache=cache,
        sp=None,
        review_queue_csv=review_csv,
    )
    assert len(resolutions) == 2
    assert resolutions[0].scraped_spotify_check == "verified_match"
    assert resolutions[0].match_status == "accepted"
    assert stats["scraped_spotify_verified"] == 1

    assert resolutions[1].match_status == "review"
    assert "mismatch" in (resolutions[1].scraped_spotify_check or "")
    assert stats["scraped_spotify_mismatch"] == 1
    assert len(review_df) == 1
    assert review_csv.exists()

    df = resolutions_to_dataframe(resolutions, shadow_ranks={"Associated Press": 5.5})
    assert list(df["effective_rank"]) == [2.0, 5.5]


def test_explicit_preferred_over_higher_popularity_clean_edit(tmp_path: Path) -> None:
    cache = SpotifyCache(tmp_path / "spotify_cache.json")
    clean_item = {
        "id": "7Lgsf20h9bGTPsx8CjvPeU",
        "name": "R.I.P Peace",
        "artists": [{"id": "a1", "name": "Liim"}, {"id": "a2", "name": "Genny"}],
        "external_ids": {"isrc": "QZT852589903"},
        "album": {"release_date": "2026-04-01"},
        "popularity": 42,
        "explicit": False,
        "is_playable": True,
    }
    explicit_item = {
        **clean_item,
        "id": "0HGiBth3dhLw2NFF0M3AsS",
        "popularity": 40,
        "explicit": True,
    }
    q_key = "search:US:5:year:2025-2026 liim & genny rip peace"
    cache.put(q_key, {"tracks": {"items": [clean_item, explicit_item]}})

    resolutions, _, _ = canonicalize_entries(
        [ParsedEntry(source="Pitchfork", rank=10, artist="Liim & Genny", title="R.I.P Peace")],
        cache=cache,
        sp=None,
    )
    assert resolutions[0].spotify_id == "0HGiBth3dhLw2NFF0M3AsS"
    assert resolutions[0].spotify_explicit is True


def test_audit_canonical_dataframe_detects_high_recall_splits_and_conflicts() -> None:
    import pandas as pd

    assert make_minimal_artist_key("The Zara Larsson & PinkPantheress") == "zaralarsson"
    assert make_minimal_title_key("Midnight Sun (Girls Trip) - Remix") == "midnightsun"

    df = pd.DataFrame(
        [
            {
                "canonical_id": "USSM12502221",
                "canonical_artist": "Zara Larsson",
                "canonical_title": "Midnight Sun",
                "isrc": "USSM12502221",
                "spotify_id": "sp1",
                "spotify_artist0_id": "art_zara",
                "source": "ELLE",
                "original_artist": "Zara Larsson",
                "original_title": "Midnight Sun",
                "is_manual_override": False,
            },
            {
                "canonical_id": "USSM12601129",
                "canonical_artist": "Zara Larsson & PinkPantheress",
                "canonical_title": "Midnight Sun - Girls Trip",
                "isrc": "USSM12601129",
                "spotify_id": "sp2",
                "spotify_artist0_id": "art_zara",
                "source": "Pitchfork",
                "original_artist": "Zara Larsson / PinkPantheress",
                "original_title": "Midnight Sun (Girls Trip)",
                "is_manual_override": False,
            },
        ]
    )
    audits = audit_canonical_dataframe(df)
    assert len(audits["high_recall_splits"]) == 1
    assert audits["high_recall_splits"].iloc[0]["match_type"] == "exact_minimal_id"
    assert audits["exact_canonical_collisions"].empty
    assert audits["artist0_conflicts"].empty


def test_source_scoped_manual_override_only_remaps_target_publication(tmp_path: Path) -> None:
    cache = SpotifyCache(tmp_path / "spotify_cache.json")
    the_feeling_item = {
        "id": "1OWBh1eVxUdA1Z6UA8r4nh",
        "name": "the feeling",
        "artists": [{"id": "57vWImR43h4CaDao012Ofp", "name": "Steve Lacy"}],
        "external_ids": {"isrc": "USRC12600928"},
        "album": {"release_date": "2026-07-17"},
        "popularity": 75,
        "explicit": False,
        "is_playable": True,
    }
    oh_yeah_item = {
        "id": "22NHkFYbgxB2Zirj29Gbp8",
        "name": "oh yeah?",
        "artists": [{"id": "57vWImR43h4CaDao012Ofp", "name": "Steve Lacy"}],
        "external_ids": {"isrc": "USRC12601059"},
        "album": {"release_date": "2026-07-17"},
        "popularity": 78,
        "explicit": False,
        "is_playable": True,
    }
    cache.put("search:US:5:year:2025-2026 steve lacy the feeling", {"tracks": {"items": [the_feeling_item]}})
    cache.put("id:22NHkFYbgxB2Zirj29Gbp8", {"tracks": {"items": [oh_yeah_item]}})

    ov_csv = tmp_path / "manual_overrides.csv"
    ov_csv.write_text(
        "source,original_artist,original_title,original_featuring,canonical_artist,canonical_title,"
        "name_override_by,isrc,spotify_id,spotify_artist0_id,spotify_artist0_name,youtube_id,youtube_music_id,"
        "bandcamp_url,soundcloud_url,other_url,notes\n"
        "Complex,Steve Lacy,the feeling,,Steve Lacy,oh yeah?,user_spotify_match,USRC12601059,"
        "22NHkFYbgxB2Zirj29Gbp8,57vWImR43h4CaDao012Ofp,Steve Lacy,,,,,,Complex #5 blurb reviews oh yeah?\n",
        encoding="utf-8",
    )

    entries = [
        ParsedEntry(source="Billboard (Staff Picks)", rank=64, artist="Steve Lacy", title="The Feeling"),
        ParsedEntry(source="Complex", rank=5, artist="Steve Lacy", title="the feeling"),
    ]
    resolutions, _, _ = canonicalize_entries(
        entries,
        cache=cache,
        sp=None,
        manual_overrides_csv=ov_csv,
    )
    assert resolutions[0].canonical_id == "USRC12600928"
    assert resolutions[0].canonical_title == "the feeling"
    assert resolutions[0].is_manual_override is False
    assert resolutions[1].canonical_id == "USRC12601059"
    assert resolutions[1].canonical_title == "oh yeah?"
    assert resolutions[1].is_manual_override is True


def test_resolutions_to_dataframe_preserves_fractional_ranks(tmp_path: Path) -> None:
    cache = SpotifyCache(tmp_path / "spotify_cache.json")
    item = {
        "id": "0Fscl5Gt6r9UfJR6OWG1wI",
        "name": "Melatonin",
        "artists": [{"id": "art1", "name": "Tinashe"}],
        "external_ids": {"isrc": "USAT22504256"},
        "album": {"release_date": "2025-08-13"},
        "popularity": 70,
        "is_playable": True,
    }
    cache.put("search:US:5:year:2024-2025 tinashe melatonin", {"tracks": {"items": [item]}})

    resolutions, _, _ = canonicalize_entries(
        [
            ParsedEntry(source="The FADER", rank=6.7, artist="Tinashe", title="Melatonin"),
            ParsedEntry(source="AP", rank=None, artist="Tinashe", title="Melatonin"),
        ],
        cache=cache,
        sp=None,
        target_year=2025,
    )
    df = resolutions_to_dataframe(resolutions, shadow_ranks={"AP": 5.5})
    assert df.loc[0, "rank"] == 6.7
    assert df.loc[0, "effective_rank"] == 6.7
    assert df.loc[1, "effective_rank"] == 5.5


def test_manual_overrides_bom_na_titles_and_long_query_jev_cache(tmp_path: Path) -> None:
    from collections import Counter

    from consensus_songs.matching.spotify import (
        _truncate_spotify_query,
        item_to_candidate,
        search_spotify_tracks,
    )
    from consensus_songs.matching.systemone import (
        SystemOneCache,
        SystemOneClient,
        build_spotify_systemone_payload,
        compute_payload_cache_key,
    )

    # 1. UTF-8 BOM + `"N/A"` and `"None"` literal song titles in manual_overrides.csv
    ov_csv = tmp_path / "manual_overrides_bom.csv"
    ov_csv.write_bytes(
        "\ufeffsource,original_artist,original_title,canonical_artist,canonical_title,isrc,spotify_id,spotify_artist0_id,spotify_artist0_name\n"
        "Pitchfork,Artist One,N/A,Artist One,N/A,USAAA2600001,,,\n"
        ",None,None,None,None,USAAA2600002,,,\n".encode("utf-8")
    )
    cache = SpotifyCache(tmp_path / "sp_cache.json")
    res_na, _, _ = canonicalize_entries(
        [
            ParsedEntry(source="Pitchfork", rank=1, artist="Artist One", title="N/A"),
            ParsedEntry(source="Stereogum", rank=2, artist="None", title="None"),
        ],
        cache=cache,
        sp=None,
        manual_overrides_csv=ov_csv,
    )
    assert res_na[0].canonical_title == "N/A"
    assert res_na[0].spotify_artist0_id is None
    assert res_na[1].canonical_artist == "None"
    assert res_na[1].canonical_title == "None"

    # 2. >240-char query truncation matches between `search_spotify_tracks` and Jev pool lookup
    long_artist = " ".join(f"Collaborator{i}" for i in range(25))
    long_title = " ".join(f"Movement{i}" for i in range(20))
    raw_q = create_clean_spotify_query(long_artist, long_title, target_year=2026, include_year_filter=True)
    assert len(raw_q) > 240
    trunc_q = _truncate_spotify_query(raw_q)
    assert len(trunc_q) <= 240

    item = {
        "id": "1111111111111111111111",
        "name": long_title,
        "artists": [{"id": "a1", "name": long_artist}],
        "external_ids": {"isrc": "USLON2600001"},
        "album": {"release_date": "2026-05-01"},
        "popularity": 50,
        "explicit": False,
        "is_playable": True,
    }
    cache.put(f"search:US:5:{trunc_q}", {"tracks": {"items": [item]}})
    assert len(search_spotify_tracks(None, raw_q, cache, Counter(), limit=5)) == 1

    s1_cache = SystemOneCache(tmp_path / "jev_sp.json")
    s1_client = SystemOneClient(cache=s1_cache, api_key="dummy")
    mq = MatchQuery(artist=long_artist, title=long_title, target_year=2026)
    pl = build_spotify_systemone_payload(mq, [item_to_candidate(item)], review_text=None)
    s1_cache.put(
        compute_payload_cache_key(pl),
        {
            "model": "jev-latest",
            "answers": {
                "best_candidate": {"choice": "cand_1"},
                "is_same_song": {"noul": 0.99},
                "is_exact_version": {"noul": 0.99},
            },
        },
    )
    res_long, stats_long, _ = canonicalize_entries(
        [ParsedEntry(source="Pitchfork", rank=1, artist=long_artist, title=long_title)],
        cache=cache,
        sp=None,
        systemone_client=s1_client,
        systemone_offline_only=True,
    )
    assert stats_long["jev_cache_hits"] == 1
    assert res_long[0].canonical_id == "USLON2600001"
    assert res_long[0].match_status == "accepted"
