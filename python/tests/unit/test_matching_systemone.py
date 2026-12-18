"""Offline unit tests for System One (`Jev` / `Kev-4B`) payload construction, caching, and parsing."""

from __future__ import annotations

from pathlib import Path

from consensus_songs.matching.apple_music import (
    APPLE_BEST_CANDIDATE_INSTRUCTIONS,
    AppleMusicCandidate,
    build_apple_music_systemone_payload,
    make_apple_best_candidate_instructions,
)
from consensus_songs.matching.spotify import SpotifyCache, canonicalize_entries
from consensus_songs.matching.systemone import (
    BEST_CANDIDATE_INSTRUCTIONS,
    SystemOneCache,
    SystemOneClient,
    abbreviate_review_text,
    build_spotify_systemone_payload,
    compute_payload_cache_key,
    make_spotify_best_candidate_instructions,
    parse_systemone_response,
)
from consensus_songs.matching.youtube import (
    YT_VIDEO_BEST_CANDIDATE_INSTRUCTIONS,
    YTM_SONG_BEST_CANDIDATE_INSTRUCTIONS,
    YouTubeCandidate,
    build_yt_video_systemone_payload,
    build_ytm_song_systemone_payload,
    make_yt_video_best_candidate_instructions,
    make_ytm_best_candidate_instructions,
)
from consensus_songs.matching.verifier import MatchQuery, TrackCandidate
from consensus_songs.schema import ParsedEntry


def test_abbreviate_review_text_and_payload_hash() -> None:
    short = abbreviate_review_text("  Crisp pop hook.  ", max_chars=50)
    assert short == "Crisp pop hook."

    long_txt = " ".join(["word"] * 100)
    trimmed = abbreviate_review_text(long_txt, max_chars=40)
    assert trimmed is not None
    assert trimmed.endswith("...")
    assert len(trimmed) <= 43

    q = MatchQuery(artist="Trooper Salute", title="Yodaka", target_year=2026)
    c1 = TrackCandidate(
        platform="spotify",
        track_id="6kflm8VuNgytGbUWkLcFt2",
        artist_names=("Trooper Salute",),
        title="よだか",
        isrc="JPZ922602463",
        release_date="2026-06-10",
        popularity=47,
    )
    p1 = build_spotify_systemone_payload(q, [c1], review_text="Soaring chorus.")
    p2 = build_spotify_systemone_payload(q, [c1], review_text="Soaring chorus.")
    assert compute_payload_cache_key(p1) == compute_payload_cache_key(p2)


def test_parse_systemone_accept_variant_and_reject(tmp_path: Path) -> None:
    q = MatchQuery(artist="Cameron Winter", title="Emperor XIII in Shades", target_year=2026)
    c_live = TrackCandidate(
        platform="spotify",
        track_id="6UIqRlYsnQVpWzCD1GkoeX",
        artist_names=("Cameron Winter",),
        title="Emperor XIII in Shades - Live at Carnegie Hall",
        isrc="USBQU2600135",
        release_date="2026-10-09",
        popularity=55,
    )

    # 1. Exact song + exact version -> accepted
    exact_resp = {
        "model": "jev-1.14.0",
        "answers": {
            "best_candidate": {
                "type": "choice",
                "choice": "cand_1",
                "probabilities": {"cand_1": 0.99, "none": 0.01},
            },
            "is_same_song": {"type": "noul", "noul": 0.98},
            "is_exact_version": {"type": "noul", "noul": 0.95},
        },
        "usage": {"input_tokens": 410, "output_tokens": 50},
    }
    d_acc = parse_systemone_response(exact_resp, [c_live])
    assert d_acc.verification.status == "accepted"
    assert d_acc.verification.probability >= 0.95
    assert d_acc.selected_candidate == c_live

    # 2. Same song, Live variant -> review + `version_variant` warning
    variant_resp = {
        "model": "jev-1.14.0",
        "answers": {
            "best_candidate": {
                "type": "choice",
                "choice": "cand_1",
                "probabilities": {"cand_1": 0.96, "none": 0.04},
            },
            "is_same_song": {"type": "noul", "noul": 0.96},
            "is_exact_version": {"type": "noul", "noul": 0.28},
        },
    }
    d_var = parse_systemone_response(variant_resp, [c_live])
    assert d_var.verification.status == "review"
    assert "version_variant" in d_var.verification.warnings

    # 3. `none` chosen -> rejected
    reject_resp = {
        "model": "jev-1.14.0",
        "answers": {
            "best_candidate": {
                "type": "choice",
                "choice": "none",
                "probabilities": {"cand_1": 0.03, "none": 0.97},
            },
            "is_same_song": {"type": "noul", "noul": 0.04},
            "is_exact_version": {"type": "noul", "noul": 0.01},
        },
    }
    d_rej = parse_systemone_response(reject_resp, [c_live])
    assert d_rej.verification.status == "rejected"
    assert d_rej.verification.probability < 0.50

    # 4. Offline cache hit roundtrip
    cache = SystemOneCache(tmp_path / "jev_cache.json", autosave_every=1)
    payload = build_spotify_systemone_payload(q, [c_live], review_text="Carnegie Hall performance.")
    cache.put(compute_payload_cache_key(payload), exact_resp)

    client = SystemOneClient(cache=cache, model="jev-latest")
    cached_dec = client.evaluate_candidates(
        q, [c_live], review_text="Carnegie Hall performance.", offline_only=True
    )
    assert cached_dec.from_cache is True
    assert cached_dec.verification.status == "accepted"


def test_ensemble_canonicalize_routes_disagreement_to_review(tmp_path: Path) -> None:
    sp_cache = SpotifyCache(tmp_path / "spotify_cache.json")
    s1_cache = SystemOneCache(tmp_path / "jev_cache.json")

    dance_edit_item = {
        "id": "1nnqelvJHB52HAiajQzCm8",
        "name": "Poliestireno - Dance Edit",
        "artists": [{"id": "a1", "name": "Palmbomen II"}],
        "external_ids": {"isrc": "NL2NY2600104"},
        "album": {"release_date": "2026-11-06"},
        "popularity": 26,
        "explicit": False,
        "is_playable": True,
    }
    q_key = "search:US:5:year:2025-2026 palmbomen poliestireno"
    sp_cache.put(q_key, {"tracks": {"items": [dance_edit_item]}})

    entry = ParsedEntry(source="Gorilla vs. Bear", rank=30, artist="PALMBOMEN", title="Poliestireno")
    cand = TrackCandidate(
        platform="spotify",
        track_id="1nnqelvJHB52HAiajQzCm8",
        artist_names=("Palmbomen II",),
        title="Poliestireno - Dance Edit",
        isrc="NL2NY2600104",
        release_date="2026-11-06",
        popularity=26,
    )
    payload = build_spotify_systemone_payload(
        MatchQuery(artist="PALMBOMEN", title="Poliestireno", target_year=2026),
        [cand],
        model="jev-latest",
    )
    s1_cache.put(
        compute_payload_cache_key(payload),
        {
            "model": "jev-1.14.0",
            "answers": {
                "best_candidate": {
                    "type": "choice",
                    "choice": "none",
                    "probabilities": {"cand_1": 0.12, "none": 0.88},
                },
                "is_same_song": {"type": "noul", "noul": 0.59},
                "is_exact_version": {"type": "noul", "noul": 0.03},
            },
        },
    )

    client = SystemOneClient(cache=s1_cache, model="jev-latest")
    resolutions, stats, review_df = canonicalize_entries(
        [entry],
        cache=sp_cache,
        sp=None,
        systemone_client=client,
        systemone_offline_only=True,
    )
    assert resolutions[0].match_status == "review"
    assert stats["jev_cache_hits"] == 1
    assert len(review_df) == 1
    assert "jev_rejected_candidate" in review_df.iloc[0]["warnings"]


def test_target_year_parameterization_preserves_2026_and_updates_2025() -> None:
    import json

    assert make_spotify_best_candidate_instructions(2026) == BEST_CANDIDATE_INSTRUCTIONS
    assert make_apple_best_candidate_instructions(2026) == APPLE_BEST_CANDIDATE_INSTRUCTIONS
    assert make_ytm_best_candidate_instructions(2026) == YTM_SONG_BEST_CANDIDATE_INSTRUCTIONS
    assert make_yt_video_best_candidate_instructions(2026) == YT_VIDEO_BEST_CANDIDATE_INSTRUCTIONS

    sp_payload = build_spotify_systemone_payload(
        MatchQuery(artist="A", title="B", target_year=2025),
        [TrackCandidate(platform="spotify", track_id="id1", artist_names=("A",), title="B")],
    )
    assert json.loads(sp_payload["state"])["target_song"]["list_year"] == 2025
    assert "2025" in sp_payload["questions"]["best_candidate"]["instructions"]
    assert "2026" not in sp_payload["questions"]["best_candidate"]["instructions"]

    am_payload = build_apple_music_systemone_payload(
        artist="A",
        title="B",
        target_isrc=None,
        prefer_explicit=False,
        ref_duration_ms=200000,
        review_text=None,
        candidates=[
            AppleMusicCandidate(
                track_id="1",
                artist_name="A",
                title="B",
                album_name="Album",
                url="https://music.apple.com/us/album/b/1?i=1",
                geo_url="https://geo.music.apple.com/us/album/b/1?i=1",
                isrc=None,
                release_date="2025-05-01",
                duration_ms=200000,
                explicit=False,
                genres=("Pop",),
            )
        ],
        target_year=2025,
    )
    assert json.loads(am_payload["state"])["target_song"]["list_year"] == 2025
    assert "2025" in am_payload["questions"]["best_candidate"]["instructions"]
    assert "2026" not in am_payload["questions"]["best_candidate"]["instructions"]

    yt_cand = YouTubeCandidate(
        video_id="vid12345678",
        title="B",
        artists_or_channel="A",
        artist_list=("A",),
        album_name="Album",
        duration_seconds=200,
        explicit=False,
        video_type="MUSIC_VIDEO_TYPE_ATV",
        views="1K",
        is_topic_art_track=False,
    )
    ytm_payload = build_ytm_song_systemone_payload(
        artist="A",
        title="B",
        prefer_explicit=False,
        ref_duration_s=200.0,
        review_text=None,
        candidates=[yt_cand],
        target_year=2025,
    )
    assert json.loads(ytm_payload["state"])["target_song"]["list_year"] == 2025
    assert "2025" in ytm_payload["questions"]["best_candidate"]["instructions"]
    assert "2026" not in ytm_payload["questions"]["best_candidate"]["instructions"]

    ytv_payload = build_yt_video_systemone_payload(
        artist="A",
        title="B",
        ref_duration_s=200.0,
        review_text=None,
        candidates=[yt_cand],
        target_year=2025,
    )
    assert json.loads(ytv_payload["state"])["target_song"]["list_year"] == 2025
    assert "2025" in ytv_payload["questions"]["best_candidate"]["instructions"]
    assert "2026" not in ytv_payload["questions"]["best_candidate"]["instructions"]
