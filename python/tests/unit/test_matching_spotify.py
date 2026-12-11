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
            source="USA Today",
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

    df = resolutions_to_dataframe(resolutions, shadow_ranks={"USA Today": 6.5})
    assert list(df["effective_rank"]) == [2.0, 6.5]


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
                "source": "USA Today",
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
