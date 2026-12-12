"""Unit tests for Stage 3 media & genre hydration (Spotify genres, Apple Music, YouTube, overrides)."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pandas as pd

from consensus_songs.matching import (
    JsonDiskCache,
    MatchQuery,
    RapidFuzzMatchVerifier,
    YouTubeCandidate,
    audit_media_hydration,
    extract_apple_music_track_id,
    fix_genre_casing,
    format_apple_music_genres,
    format_spotify_genres,
    hydrate_apple_music_for_songs,
    hydrate_stage3_media,
    hydrate_youtube_for_songs,
    load_stage3_overrides,
    score_yt_video_candidate,
    select_display_genres,
    to_geo_apple_music_url,
)


def test_genre_casing_and_display_selection() -> None:
    assert fix_genre_casing("idm") == "IDM"
    assert fix_genre_casing("uk garage") == "UK Garage"
    assert fix_genre_casing("alternative r&b") == "Alternative R&B"
    assert fix_genre_casing("children's music") == "Children's Music"
    assert fix_genre_casing("drum and bass") == "Drum and Bass"
    assert fix_genre_casing("reggae en español") == "Reggae en Español"
    assert format_apple_music_genres(
        [
            "Urbano latino",
            "Singer/Songwriter",
            "Hip-Hop/Rap",
            "IDM/Experimental",
            "Jungle/Drum'n'bass",
            "Pop Latino",
            "Rock y Alternativo",
            "Electronica",
            "Afro-Beat",
            "Afro-Pop",
            "Music",
        ]
    ) == [
        "Urbano Latino",
        "Singer-Songwriter",
        "Hip-Hop",
        "Rap",
        "IDM",
        "Experimental",
        "Jungle",
        "Drum and Bass",
        "Latin Pop",
        "Latin Alternative",
        "Electronic",
        "Afrobeat",
        "Afropop",
    ]
    assert format_spotify_genres(["art pop", "idm", "IDM", "uk hip hop"]) == [
        "Art Pop",
        "IDM",
        "UK Hip-Hop",
    ]
    assert format_apple_music_genres(["Alternative", "Music", "Rock"]) == [
        "Alternative",
        "Rock",
    ]
    # Prefer Spotify genres up to 3, fall back to Apple Music excluding "Music"
    assert (
        select_display_genres(
            ["Art Pop", "IDM", "Hyperpop", "Pop"],
            ["Alternative"],
        )
        == "Art Pop · IDM · Hyperpop"
    )
    assert select_display_genres([], ["Music", "Indie Rock", "Alternative"]) == "Indie Rock · Alternative"
    assert select_display_genres(["Pop"], ["Rock"], override_genres="none") is None
    assert select_display_genres(["Pop"], ["Rock"], override_genres="Post-Punk") == "Post-Punk"


def test_apple_music_url_helpers() -> None:
    url = "https://music.apple.com/us/album/brain-of-the-firm/1880763990?i=1880763999"
    assert extract_apple_music_track_id(url) == "1880763999"
    assert (
        to_geo_apple_music_url(url)
        == "https://geo.music.apple.com/us/album/brain-of-the-firm/1880763990?i=1880763999"
    )
    assert extract_apple_music_track_id("https://music.apple.com/us/song/boots-on-the-ground/1800001234") == "1800001234"


def test_youtube_video_excludes_topic_art_tracks(tmp_path: Path) -> None:
    """Ensure `youtube_video_id` stays strictly None when only `- Topic` Art Tracks exist."""
    verifier = RapidFuzzMatchVerifier()
    query = MatchQuery(artist="Horse Lords", title="Brain of the Firm", target_year=2026)

    topic_cand = YouTubeCandidate(
        video_id="NDVL1IvcJ4I",
        title="Brain of the Firm",
        artists_or_channel="Horse Lords - Topic",
        artist_list=("Horse Lords",),
        album_name="As It Ever Was",
        duration_seconds=281,
        explicit=False,
        video_type="MUSIC_VIDEO_TYPE_ATV",
        views="12K views",
        is_topic_art_track=True,
    )
    score, reason, _ = score_yt_video_candidate(query, topic_cand, verifier, ref_duration_s=281.0)
    assert score == 0.0
    assert "topic" in reason

    songs_cache = JsonDiskCache(tmp_path / "ytm_songs.json")
    videos_cache = JsonDiskCache(tmp_path / "ytm_videos.json")
    details_cache = JsonDiskCache(tmp_path / "yt_details.json")

    songs_cache.put(
        "songs:8:horse lords brain of the firm",
        [
            {
                "videoId": "NDVL1IvcJ4I",
                "title": "Brain of the Firm",
                "artists": [{"name": "Horse Lords"}],
                "album": {"name": "As It Ever Was"},
                "duration_seconds": 281,
                "isExplicit": False,
                "videoType": "MUSIC_VIDEO_TYPE_ATV",
                "resultType": "song",
            }
        ],
    )
    # Video search returns ONLY an ATV art track -> `youtube_video_id` MUST remain None!
    videos_cache.put(
        "videos:8:horse lords brain of the firm official video",
        [
            {
                "videoId": "NDVL1IvcJ4I",
                "title": "Brain of the Firm",
                "artists": [{"name": "Horse Lords - Topic"}],
                "duration_seconds": 281,
                "videoType": "MUSIC_VIDEO_TYPE_ATV",
            }
        ],
    )
    details_cache.put(
        "vid:NDVL1IvcJ4I",
        {
            "video_id": "NDVL1IvcJ4I",
            "title": "Brain of the Firm",
            "author": "Horse Lords - Topic",
            "length_seconds": 281,
            "playability_status": "OK",
            "playable_in_embed": True,
            "oembed_status": 200,
        },
    )

    stats: Counter[str] = Counter()
    s_res, v_res = hydrate_youtube_for_songs(
        [
            {
                "canonical_id": "US6PQ2600138",
                "canonical_artist": "Horse Lords",
                "canonical_title": "Brain of the Firm",
                "spotify_explicit": False,
                "ref_duration_s": 281.0,
                "review_text": "Polyrhythmic krautrock propulsion.",
                "scraped_youtube_ids": [],
                "scraped_youtube_music_ids": [],
                "override_youtube_music_id": None,
                "override_youtube_video_id": None,
            }
        ],
        fetcher=None,
        songs_cache=songs_cache,
        videos_cache=videos_cache,
        details_cache=details_cache,
        jev_songs_client=None,
        jev_videos_client=None,
        stats=stats,
        offline_only=True,
    )
    assert s_res["US6PQ2600138"].youtube_music_id == "NDVL1IvcJ4I"
    assert s_res["US6PQ2600138"].ytm_embeddable is True
    assert v_res["US6PQ2600138"].youtube_video_id is None
    assert v_res["US6PQ2600138"].status == "no_official_video"


def test_overrides_precedence_and_stage3_orchestrator(tmp_path: Path) -> None:
    """Verify `manual_overrides.csv` Apple/Bandcamp URL routing, `media_overrides.csv` precedence, and audits."""
    canonical_df = pd.DataFrame(
        [
            {
                "canonical_id": "non_spotify::massive_attack::boots_on_the_ground",
                "canonical_artist": "Massive Attack & Tom Waits",
                "canonical_title": "Boots on the Ground",
                "isrc": None,
                "spotify_id": None,
                "spotify_artist0_id": None,
                "spotify_artist0_name": None,
                "spotify_popularity": 0,
                "spotify_is_playable": False,
                "spotify_explicit": False,
                "release_date": "2026",
                "source": "The Quietus",
                "rank": 5,
                "effective_rank": 5.0,
                "original_artist": "Massive Attack",
                "original_title": "Boots on the Ground",
                "review_text": "A brooding collaboration.",
                "scraped_apple_music_url": None,
                "scraped_youtube_id": None,
                "scraped_youtube_music_id": None,
                "scraped_bandcamp_url": None,
                "scraped_soundcloud_url": None,
                "scraped_other_url": None,
            }
        ]
    )

    manual_csv = tmp_path / "manual_overrides.csv"
    manual_csv.write_text(
        "original_artist,original_title,original_featuring,canonical_artist,canonical_title,"
        "name_override_by,isrc,spotify_id,spotify_artist0_id,spotify_artist0_name,youtube_id,youtube_music_id,"
        "bandcamp_url,soundcloud_url,other_url,notes\n"
        "Massive Attack,Boots on the Ground,,Massive Attack & Tom Waits,Boots on the Ground,"
        "user,,,,\"\",L-57FrioeuE,kVTVWRaAImM,,,https://music.apple.com/us/album/boots/1800001?i=1800002,Apple + YT\n",
        encoding="utf-8",
    )

    media_csv = tmp_path / "media_overrides.csv"
    media_csv.write_text(
        "canonical_id,canonical_artist,canonical_title,apple_music_url,youtube_music_id,youtube_video_id,"
        "bandcamp_url,soundcloud_url,other_url,genres_override,notes\n"
        "non_spotify::massive_attack::boots_on_the_ground,Massive Attack & Tom Waits,Boots on the Ground,"
        ",,,https://massiveattack.bandcamp.com/track/boots-on-the-ground,"
        "https://soundcloud.com/massiveattack/boots-on-the-ground,https://example.com/vinyl,Trip-Hop,Add BC + SC + Trip-Hop\n",
        encoding="utf-8",
    )

    ov = load_stage3_overrides(
        canonical_df,
        manual_overrides_csv=manual_csv,
        media_overrides_csv=media_csv,
    )
    cid = "non_spotify::massive_attack::boots_on_the_ground"
    assert ov[cid]["apple_music_url"] == "https://music.apple.com/us/album/boots/1800001?i=1800002"
    assert ov[cid]["youtube_video_id"] == "L-57FrioeuE"
    assert ov[cid]["youtube_music_id"] == "kVTVWRaAImM"
    assert ov[cid]["bandcamp_url"] == "https://massiveattack.bandcamp.com/track/boots-on-the-ground"
    assert ov[cid]["soundcloud_url"] == "https://soundcloud.com/massiveattack/boots-on-the-ground"
    assert ov[cid]["other_url"] == "https://example.com/vinyl"
    assert ov[cid]["genres_override"] == "Trip-Hop"

    media_df, review_df, _ = hydrate_stage3_media(
        canonical_df,
        caches_dir=tmp_path / "caches",
        manual_overrides_csv=manual_csv,
        media_overrides_csv=media_csv,
        enable_jev=False,
        offline_only=True,
    )
    assert len(media_df) == 1
    assert review_df.empty
    row = media_df.iloc[0]
    assert row["apple_music_url"] == "https://geo.music.apple.com/us/album/boots/1800001?i=1800002"
    assert row["youtube_video_id"] == "L-57FrioeuE"
    assert row["youtube_music_id"] == "kVTVWRaAImM"
    assert row["bandcamp_url"] == "https://massiveattack.bandcamp.com/track/boots-on-the-ground"
    assert row["soundcloud_url"] == "https://soundcloud.com/massiveattack/boots-on-the-ground"
    assert row["other_url"] == "https://example.com/vinyl"
    assert row["genres"] == "Trip-Hop"

    audits = audit_media_hydration(media_df)
    assert audits["orphan_songs"].empty
    assert "soundcloud" in audits["coverage_summary"].columns
    assert len(audits["coverage_summary"]) == 4


def test_apple_music_isrc_hydration_offline(tmp_path: Path) -> None:
    cache = JsonDiskCache(tmp_path / "apple_cache.json")
    cache.put(
        "isrc:US6PQ2600138",
        [
            {
                "id": "1880763999",
                "attributes": {
                    "name": "Brain of the Firm",
                    "artistName": "Horse Lords",
                    "albumName": "As It Ever Was",
                    "url": "https://music.apple.com/us/album/brain-of-the-firm/1880763990?i=1880763999",
                    "isrc": "US6PQ2600138",
                    "durationInMillis": 281000,
                    "contentRating": "clean",
                    "genreNames": ["Prog-Rock/Art Rock", "Music", "Rock"],
                },
            }
        ],
    )
    stats: Counter[str] = Counter()
    res = hydrate_apple_music_for_songs(
        [
            {
                "canonical_id": "US6PQ2600138",
                "canonical_artist": "Horse Lords",
                "canonical_title": "Brain of the Firm",
                "isrc": "US6PQ2600138",
                "spotify_explicit": False,
                "spotify_duration_ms": 281000,
                "review_text": None,
                "scraped_apple_music_urls": [],
                "override_apple_music_url": None,
            }
        ],
        apple_client=None,
        apple_cache=cache,
        jev_client=None,
        stats=stats,
        offline_only=True,
    )
    am = res["US6PQ2600138"]
    assert am.status == "accepted"
    assert am.apple_music_url == "https://geo.music.apple.com/us/album/brain-of-the-firm/1880763990?i=1880763999"
    assert am.apple_music_genres == ["Progressive Rock", "Art Rock", "Rock"]
