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
    align_quotes_to_promoted_ids,
    audit_media_hydration,
    audit_playlists_against_matches,
    extract_apple_music_track_id,
    fix_genre_casing,
    format_apple_music_genres,
    format_spotify_genres,
    hydrate_apple_music_for_songs,
    hydrate_stage3_media,
    hydrate_youtube_for_songs,
    is_valid_isrc,
    load_stage3_overrides,
    score_yt_video_candidate,
    select_display_genres,
    to_geo_apple_music_url,
)
from consensus_songs.ranking import build_year_data_json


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
    # Prefer Spotify genres up to 3, supplement with non-redundant Apple main genre, and cap to 38 chars
    assert (
        select_display_genres(
            ["Art Pop", "IDM", "Hyperpop", "Pop"],
            ["Alternative"],
        )
        == "Art Pop · IDM · Hyperpop"
    )
    assert select_display_genres(["Alternative R&B"], ["Pop", "Music"]) == "Alternative R&B · Pop"
    assert select_display_genres(["Hyphy"], ["Hip-Hop/Rap", "Music"]) == "Hyphy · Hip-Hop"
    assert (
        select_display_genres(["Dub Techno", "Lo-Fi House"], ["Electronic", "Music"])
        == "Dub Techno · Lo-Fi House · Electronic"
    )
    # Drop Apple's generic "Alternative" and substring family duplicates
    assert select_display_genres(["Post-Punk"], ["Alternative", "Music"]) == "Post-Punk"
    assert select_display_genres(["Rap"], ["Hip-Hop/Rap", "Music"]) == "Rap"
    assert select_display_genres(["Cloud Rap"], ["Hip-Hop/Rap", "Music"]) == "Cloud Rap"
    assert select_display_genres(["Hyperpop"], ["Pop", "Music"]) == "Hyperpop"
    assert select_display_genres(["Math Rock"], ["Rock", "Music"]) == "Math Rock"
    assert select_display_genres(["Alt Country"], ["Country", "Music"]) == "Alt Country"
    assert select_display_genres(["Electroclash"], ["Electronic", "Music"]) == "Electroclash"
    assert select_display_genres(["Alternative R&B"], ["Contemporary R&B", "Music"]) == "Alternative R&B"
    assert select_display_genres(["Dancehall"], ["Dance", "Music"]) == "Dancehall · Dance"
    # Enforce single-line mobile character budget (default 38 chars)
    assert (
        select_display_genres(["Cloud Rap", "Underground Hip-Hop", "Rage Rap"], ["Hip-Hop/Rap"])
        == "Cloud Rap · Underground Hip-Hop"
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


def test_youtube_video_prefers_official_mv_over_lyric_visualizer_and_ugc(tmp_path: Path) -> None:
    """Ensure oEmbed web titles upgrade stripped Lyric/Visualizer embeds to true Official MVs while blocking UGC."""
    songs_cache = JsonDiskCache(tmp_path / "ytm_songs.json")
    videos_cache = JsonDiskCache(tmp_path / "ytm_videos.json")
    details_cache = JsonDiskCache(tmp_path / "yt_details.json")

    # 1. Olivia Dean "Man I Need": YTM strips both to "Man I Need", scraped embed is Lyric Video (JGKgbmz_gcU),
    #    oEmbed reveals "(Lyric Video)" vs true MV (oIv_Y2RPQ_A), plus an unembeddable candidate (DEAD401XXXX).
    songs_cache.put("songs:8:olivia dean man i need", [])
    videos_cache.put(
        "videos:8:olivia dean man i need official video",
        [
            {
                "videoId": "DEAD401XXXX",
                "title": "Man I Need",
                "artists": [{"name": "Olivia Dean"}],
                "duration_seconds": 202,
                "videoType": "MUSIC_VIDEO_TYPE_OMV",
                "views": "999M",
            },
            {
                "videoId": "JGKgbmz_gcU",
                "title": "Man I Need",
                "artists": [{"name": "Olivia Dean"}],
                "duration_seconds": 187,
                "videoType": "MUSIC_VIDEO_TYPE_OMV",
                "views": "15M",
            },
            {
                "videoId": "oIv_Y2RPQ_A",
                "title": "Man I Need",
                "artists": [{"name": "Olivia Dean"}],
                "duration_seconds": 202,
                "videoType": "MUSIC_VIDEO_TYPE_OMV",
                "views": "141M",
            },
        ],
    )
    details_cache.put(
        "oembed:DEAD401XXXX",
        {"oembed_status": 401, "oembed_title": None, "oembed_author": None},
    )
    details_cache.put(
        "vid:JGKgbmz_gcU",
        {
            "video_id": "JGKgbmz_gcU",
            "title": "Man I Need",
            "author": "Olivia Dean",
            "length_seconds": 187,
            "music_video_type": "MUSIC_VIDEO_TYPE_OMV",
            "playability_status": "OK",
            "playable_in_embed": True,
            "oembed_status": 200,
            "oembed_title": "Olivia Dean - Man I Need (Lyric Video)",
            "oembed_author": "OliviaDeanVEVO",
        },
    )
    details_cache.put(
        "vid:oIv_Y2RPQ_A",
        {
            "video_id": "oIv_Y2RPQ_A",
            "title": "Man I Need",
            "author": "Olivia Dean",
            "length_seconds": 202,
            "music_video_type": "MUSIC_VIDEO_TYPE_OMV",
            "playability_status": "OK",
            "playable_in_embed": True,
            "oembed_status": 200,
            "oembed_title": "Olivia Dean - Man I Need",
            "oembed_author": "OliviaDeanVEVO",
        },
    )

    # 2. Drake "NOKIA": Audio-length OMV upload (UWyFj-TD9-M), true Official MV (8ekJMC8OtGU),
    #    and a fake fan UGC upload claiming "(Official Music Video)" (eTs-QiN3Gus).
    songs_cache.put("songs:8:drake nokia", [])
    videos_cache.put(
        "videos:8:drake nokia official video",
        [
            {
                "videoId": "eTs-QiN3Gus",
                "title": "Drake - NOKIA (Official Music Video)",
                "artists": [{"name": "MUA MUSIC"}],
                "duration_seconds": 241,
                "videoType": "MUSIC_VIDEO_TYPE_UGC",
                "views": "105",
            },
            {
                "videoId": "UWyFj-TD9-M",
                "title": "NOKIA",
                "artists": [{"name": "PARTYNEXTDOOR"}, {"name": "Drake"}],
                "duration_seconds": 241,
                "videoType": "MUSIC_VIDEO_TYPE_OMV",
                "views": "18M",
            },
            {
                "videoId": "8ekJMC8OtGU",
                "title": "NOKIA",
                "artists": [{"name": "Drake"}],
                "duration_seconds": 265,
                "videoType": "MUSIC_VIDEO_TYPE_OMV",
                "views": "64M",
            },
        ],
    )
    details_cache.put(
        "oembed:eTs-QiN3Gus",
        {
            "oembed_status": 200,
            "oembed_title": "Drake - NOKIA (Official Music Video)",
            "oembed_author": "MUA MUSIC",
        },
    )
    details_cache.put(
        "oembed:UWyFj-TD9-M",
        {
            "oembed_status": 200,
            "oembed_title": "PARTYNEXTDOOR, Drake - NOKIA",
            "oembed_author": "PARTYNEXTDOORVEVO",
        },
    )
    details_cache.put(
        "vid:8ekJMC8OtGU",
        {
            "video_id": "8ekJMC8OtGU",
            "title": "NOKIA",
            "author": "DrakeVEVO",
            "length_seconds": 265,
            "music_video_type": "MUSIC_VIDEO_TYPE_OMV",
            "playability_status": "OK",
            "playable_in_embed": True,
            "oembed_status": 200,
            "oembed_title": "Drake - NOKIA (Official Music Video)",
            "oembed_author": "DrakeVEVO",
        },
    )

    stats: Counter[str] = Counter()
    _, v_res = hydrate_youtube_for_songs(
        [
            {
                "canonical_id": "GBUM72503089",
                "canonical_artist": "Olivia Dean",
                "canonical_title": "Man I Need",
                "spotify_explicit": False,
                "ref_duration_s": 184.0,
                "review_text": "Soulful breakout hit.",
                "scraped_youtube_ids": ["JGKgbmz_gcU"],
                "scraped_youtube_music_ids": [],
                "override_youtube_music_id": "none",
                "override_youtube_video_id": None,
            },
            {
                "canonical_id": "USUG12501122",
                "canonical_artist": "Drake",
                "canonical_title": "NOKIA",
                "spotify_explicit": True,
                "ref_duration_s": 241.0,
                "review_text": "Bouncing synth-rap.",
                "scraped_youtube_ids": [],
                "scraped_youtube_music_ids": [],
                "override_youtube_music_id": "none",
                "override_youtube_video_id": None,
            },
        ],
        fetcher=None,
        songs_cache=songs_cache,
        videos_cache=videos_cache,
        details_cache=details_cache,
        jev_songs_client=None,
        jev_videos_client=None,
        stats=stats,
        target_year=2025,
        offline_only=True,
    )

    olivia = v_res["GBUM72503089"]
    assert olivia.status == "accepted"
    assert olivia.youtube_video_id == "oIv_Y2RPQ_A"
    assert olivia.scraped_yt_check == "upgraded_scraped_lyric_or_audio_to_mv(scraped=JGKgbmz_gcU)"

    drake = v_res["USUG12501122"]
    assert drake.status == "accepted"
    assert drake.youtube_video_id == "8ekJMC8OtGU"
    assert drake.ytv_title == "Drake - NOKIA (Official Music Video)"

    # 3. Third-party lyric re-upload channel (even if YTM Content-ID mislabeled it OMV with artist credit)
    #    must be flagged `third_party_lyric_channel` and never beat the artist's Official Audio upload.
    verifier = RapidFuzzMatchVerifier()
    q_zb = MatchQuery(artist="Zach Bryan & Lana Del Rey", title="Lies (feat. Lana Del Rey)", target_year=2026)
    spam_lyric = YouTubeCandidate(
        video_id="yTFHm0BhFhI",
        title="Lies",
        artists_or_channel="Zach Bryan & Lana Del Rey",
        artist_list=("Zach Bryan", "Lana Del Rey"),
        album_name=None,
        duration_seconds=215,
        explicit=False,
        video_type="MUSIC_VIDEO_TYPE_OMV",
        views="120K",
        is_topic_art_track=False,
        web_title="Zach Bryan - Lies (Lyrics) ft. Lana Del Rey",
        web_channel="TikTok Bangers",
    )
    sp_score, sp_reason, sp_warns = score_yt_video_candidate(q_zb, spam_lyric, verifier, ref_duration_s=215.0)
    assert sp_score < 0.50
    assert sp_reason == "third_party_lyric_channel"
    assert "third_party_lyric_channel" in sp_warns


def test_is_valid_isrc_and_align_quotes_idempotency() -> None:
    assert is_valid_isrc("GBENL2604763") is True
    assert is_valid_isrc(" us6pq2600138 ") is True
    assert is_valid_isrc("OTHER:https://example.com/track") is False
    assert is_valid_isrc("YT:kVTVWRaAImM") is False
    assert is_valid_isrc("NAME:artist::title") is False
    assert is_valid_isrc("GBENL260476") is False  # 11 chars
    assert is_valid_isrc("GBENL26ABCDE") is False  # non-numeric last 7 chars
    assert is_valid_isrc(None) is False
    assert is_valid_isrc(123456789012) is False

    quotes_df = pd.DataFrame(
        [
            {"source": "The Quietus", "canonical_id": "OTHER:https://example.com/boots", "rank": 5},
            {"source": "Pitchfork", "canonical_id": "US6PQ2600138", "rank": 12},
            {"source": "Resident Advisor", "canonical_id": "NAME:unmatched::dubplate", "rank": None},
        ]
    )
    media_df = pd.DataFrame(
        [
            {
                "canonical_id": "GBENL2604763",
                "stage2_canonical_id": "OTHER:https://example.com/boots",
            },
            {
                "canonical_id": "US6PQ2600138",
                "stage2_canonical_id": "US6PQ2600138",
            },
            {
                "canonical_id": "NAME:unmatched::dubplate",
                "stage2_canonical_id": "NAME:unmatched::dubplate",
            },
        ]
    )

    aligned_once = align_quotes_to_promoted_ids(quotes_df, media_df)
    assert list(aligned_once["canonical_id"]) == [
        "GBENL2604763",
        "US6PQ2600138",
        "NAME:unmatched::dubplate",
    ]
    # Idempotent on repeated calls and non-mutating on input
    aligned_twice = align_quotes_to_promoted_ids(aligned_once, media_df)
    assert list(aligned_twice["canonical_id"]) == list(aligned_once["canonical_id"])
    assert quotes_df.iloc[0]["canonical_id"] == "OTHER:https://example.com/boots"


def test_stage3_apple_music_isrc_promotion_collisions_overrides_and_export(tmp_path: Path) -> None:
    """Verify collision-safe Apple Music ISRC promotion, override overlay, playlist audit, and DataJson export."""
    caches_dir = tmp_path / "caches"
    caches_dir.mkdir(parents=True, exist_ok=True)
    apple_cache = JsonDiskCache(caches_dir / "apple_music_cache.json")

    # 1. Spotify track whose Apple match carries a different Atmos/distributor ISRC -> keep Spotify ISRC
    apple_cache.put(
        "isrc:US6PQ2600138",
        [],
    )
    apple_cache.put(
        "search:us:5:horse lords brain of the firm",
        [
            {
                "id": "1880763999",
                "attributes": {
                    "name": "Brain of the Firm",
                    "artistName": "Horse Lords",
                    "albumName": "As It Ever Was",
                    "url": "https://music.apple.com/us/album/brain-of-the-firm/1880763990?i=1880763999",
                    "isrc": "US6PQ2699999",
                    "durationInMillis": 281000,
                    "contentRating": "clean",
                    "genreNames": ["Rock", "Music"],
                },
            }
        ],
    )

    # 2. Non-Spotify track accepted via Apple Music search -> promotes to GBENL2604763
    apple_cache.put(
        "search:us:5:massive attack & tom waits boots on the ground",
        [
            {
                "id": "1886123358",
                "attributes": {
                    "name": "Boots on the Ground",
                    "artistName": "Massive Attack & Tom Waits",
                    "albumName": "Boots on the Ground - Single",
                    "url": "https://music.apple.com/us/album/boots-on-the-ground/1886123355?i=1886123358",
                    "isrc": "GBENL2604763",
                    "durationInMillis": 265000,
                    "contentRating": "clean",
                    "genreNames": ["Electronic", "Music"],
                },
            }
        ],
    )

    # 3. Non-Spotify track resolved via Apple Music URL override -> promotes to QZDST2600010
    apple_cache.put(
        "song_id:1867539529",
        {
            "id": "1867539529",
            "attributes": {
                "name": "dance! skip! hop!",
                "artistName": "Tomeka Reid Quartet",
                "albumName": "dance! skip! hop!",
                "url": "https://music.apple.com/us/album/dance-skip-hop/1867539522?i=1867539529",
                "isrc": "QZDST2600010",
                "durationInMillis": 382000,
                "contentRating": "clean",
                "genreNames": ["Jazz", "Music"],
            },
        },
    )

    # 4. Non-Spotify track whose Apple ISRC collides with existing Spotify ISRC US6PQ2600138 -> skipped
    apple_cache.put(
        "search:us:5:horse lords brain of the firm alt",
        [
            {
                "id": "1880764001",
                "attributes": {
                    "name": "Brain of the Firm Alt",
                    "artistName": "Horse Lords",
                    "albumName": "As It Ever Was",
                    "url": "https://music.apple.com/us/album/brain-of-the-firm-alt/1880763990?i=1880764001",
                    "isrc": "US6PQ2600138",
                    "durationInMillis": 281000,
                    "contentRating": "clean",
                    "genreNames": ["Rock", "Music"],
                },
            }
        ],
    )

    # 5. Non-Spotify track whose Apple ISRC collides with earlier promoted Apple ISRC GBENL2604763 -> skipped
    apple_cache.put(
        "search:us:5:massive attack boots radio edit",
        [
            {
                "id": "1886123399",
                "attributes": {
                    "name": "Boots Radio Edit",
                    "artistName": "Massive Attack",
                    "albumName": "Boots - Single",
                    "url": "https://music.apple.com/us/album/boots-radio-edit/1886123355?i=1886123399",
                    "isrc": "GBENL2604763",
                    "durationInMillis": 210000,
                    "contentRating": "clean",
                    "genreNames": ["Electronic", "Music"],
                },
            }
        ],
    )

    # 6. Non-Spotify track with borderline `review` Apple status (live version mismatch) -> must NOT promote
    apple_cache.put(
        "search:us:5:dubious act studio cut",
        [
            {
                "id": "1899990001",
                "attributes": {
                    "name": "Studio Cut (Live at Wembley)",
                    "artistName": "Dubious Act",
                    "albumName": "Live 2026",
                    "url": "https://music.apple.com/us/album/studio-cut-live/1899990000?i=1899990001",
                    "isrc": "GBAAA2600001",
                    "durationInMillis": 300000,
                    "contentRating": "clean",
                    "genreNames": ["Rock", "Music"],
                },
            }
        ],
    )

    # 7. Non-Spotify track with malformed Apple ISRC -> must NOT promote
    apple_cache.put(
        "search:us:5:indie unit bad code",
        [
            {
                "id": "1899990002",
                "attributes": {
                    "name": "Bad Code",
                    "artistName": "Indie Unit",
                    "albumName": "Bad Code - Single",
                    "url": "https://music.apple.com/us/album/bad-code/1899990000?i=1899990002",
                    "isrc": "NOT-AN-ISRC",
                    "durationInMillis": 200000,
                    "contentRating": "clean",
                    "genreNames": ["Alternative", "Music"],
                },
            }
        ],
    )
    apple_cache.save()

    def _row(
        cid: str,
        artist: str,
        title: str,
        *,
        isrc: str | None = None,
        spotify_id: str | None = None,
        rank: int = 1,
    ) -> dict[str, object]:
        return {
            "canonical_id": cid,
            "canonical_artist": artist,
            "canonical_title": title,
            "isrc": isrc,
            "spotify_id": spotify_id,
            "spotify_artist0_id": "sp_art_1" if spotify_id else None,
            "spotify_artist0_name": artist if spotify_id else None,
            "spotify_popularity": 50 if spotify_id else 0,
            "spotify_is_playable": bool(spotify_id),
            "spotify_explicit": False,
            "release_date": "2026",
            "source": "The Quietus",
            "rank": rank,
            "effective_rank": float(rank),
            "original_artist": artist,
            "original_title": title,
            "review_text": f"Review for {title}.",
            "scraped_apple_music_url": None,
            "scraped_youtube_id": None,
            "scraped_youtube_music_id": None,
            "scraped_bandcamp_url": None,
            "scraped_soundcloud_url": None,
            "scraped_other_url": None,
        }

    canonical_df = pd.DataFrame(
        [
            _row("US6PQ2600138", "Horse Lords", "Brain of the Firm", isrc="US6PQ2600138", spotify_id="sp_hl", rank=1),
            _row("OTHER:https://example.com/boots", "Massive Attack & Tom Waits", "Boots on the Ground", rank=2),
            _row("YT:kVTVWRaAImM", "Tomeka Reid Quartet", "dance! skip! hop!", rank=3),
            _row("NAME:horse-lords::brain-alt", "Horse Lords", "Brain of the Firm Alt", rank=4),
            _row("NAME:massive-attack::boots-radio", "Massive Attack", "Boots Radio Edit", rank=5),
            _row("NAME:dubious-act::studio-cut", "Dubious Act", "Studio Cut", rank=6),
            _row("NAME:indie-unit::bad-code", "Indie Unit", "Bad Code", rank=7),
        ]
    )

    # Override file tests BOTH:
    # - Stage-2 fallback ID (`YT:kVTVWRaAImM`) supplying `apple_music_url`
    # - Post-promotion ISRC (`GBENL2604763`) supplying `bandcamp_url` and `genres_override`
    media_csv = tmp_path / "media_overrides.csv"
    media_csv.write_text(
        "canonical_id,canonical_artist,canonical_title,apple_music_url,youtube_music_id,youtube_video_id,"
        "bandcamp_url,soundcloud_url,other_url,genres_override,notes\n"
        "YT:kVTVWRaAImM,Tomeka Reid Quartet,dance! skip! hop!,"
        "https://music.apple.com/us/album/dance-skip-hop/1867539522?i=1867539529,kVTVWRaAImM,,,,,"
        "Avant-Garde Jazz,Apple override by fallback ID\n"
        "GBENL2604763,Massive Attack & Tom Waits,Boots on the Ground,,,,"
        "https://massiveattack.bandcamp.com/track/boots-on-the-ground,,,Trip-Hop,Override keyed by promoted ISRC\n",
        encoding="utf-8",
    )

    media_df, _review_df, stats = hydrate_stage3_media(
        canonical_df,
        caches_dir=caches_dir,
        media_overrides_csv=media_csv,
        enable_jev=False,
        offline_only=True,
    )

    assert stats["apple_isrc_promoted"] == 2
    assert stats["apple_isrc_collision_skipped"] == 2

    by_s2 = media_df.set_index("stage2_canonical_id")

    # 1. Spotify track preserved its Spotify ISRC
    r_sp = by_s2.loc["US6PQ2600138"]
    assert r_sp["canonical_id"] == "US6PQ2600138"
    assert r_sp["isrc"] == "US6PQ2600138"
    assert r_sp["isrc_source"] == "spotify"
    assert r_sp["apple_isrc"] == "US6PQ2699999"

    # 2. Accepted Apple search promoted ISRC and applied post-promotion media_overrides.csv fields
    r_boots = by_s2.loc["OTHER:https://example.com/boots"]
    assert r_boots["canonical_id"] == "GBENL2604763"
    assert r_boots["isrc"] == "GBENL2604763"
    assert r_boots["isrc_source"] == "apple_music"
    assert r_boots["bandcamp_url"] == "https://massiveattack.bandcamp.com/track/boots-on-the-ground"
    assert r_boots["genres"] == "Trip-Hop"

    # 3. Override Apple URL promoted ISRC from cached song_id metadata
    r_tomeka = by_s2.loc["YT:kVTVWRaAImM"]
    assert r_tomeka["canonical_id"] == "QZDST2600010"
    assert r_tomeka["isrc"] == "QZDST2600010"
    assert r_tomeka["isrc_source"] == "apple_music"
    assert r_tomeka["genres"] == "Avant-Garde Jazz"

    # 4 & 5. Collisions stayed on their Stage-2 fallback IDs
    for s2_col in ("NAME:horse-lords::brain-alt", "NAME:massive-attack::boots-radio"):
        r_col = by_s2.loc[s2_col]
        assert r_col["canonical_id"] == s2_col
        assert pd.isna(r_col["isrc"])
        assert pd.isna(r_col["isrc_source"])

    # 6 & 7. Review-status and malformed-ISRC tracks did not promote
    assert by_s2.loc["NAME:dubious-act::studio-cut"]["apple_status"] == "review"
    assert by_s2.loc["NAME:dubious-act::studio-cut"]["canonical_id"] == "NAME:dubious-act::studio-cut"
    assert pd.isna(by_s2.loc["NAME:dubious-act::studio-cut"]["isrc"])
    assert by_s2.loc["NAME:indie-unit::bad-code"]["apple_status"] == "accepted"
    assert by_s2.loc["NAME:indie-unit::bad-code"]["canonical_id"] == "NAME:indie-unit::bad-code"
    assert pd.isna(by_s2.loc["NAME:indie-unit::bad-code"]["isrc"])

    # Coverage audit includes `isrc` column (3 of 7 songs carry an ISRC)
    cov = audit_media_hydration(media_df)["coverage_summary"]
    assert "isrc" in cov.columns
    assert cov.iloc[0]["isrc"] == "3 (42.9%)"

    # Playlist audit resolves Stage-2 fallback IDs against promoted `media_df` rows via `stage2_canonical_id`
    playlists_data = {
        "The Quietus::apple::pl.quietus": {
            "source": "The Quietus",
            "service": "apple",
            "status": "ok",
            "tracks": [
                {
                    "position": 1,
                    "track_id": "1867539529",
                    "isrc": "QZDST2600010",
                    "artist_str": "Tomeka Reid Quartet",
                    "title": "dance! skip! hop!",
                    "geo_url": "https://geo.music.apple.com/us/album/dance-skip-hop/1867539522?i=1867539529",
                }
            ],
        }
    }
    pl_audit = audit_playlists_against_matches(
        playlists_data,
        canonical_df,
        media_df,
        media_overrides_csv=media_csv,
    )
    pl_summary = pl_audit["summary"].set_index("service")
    assert int(pl_summary.loc["apple", "exact_id"]) == 1

    # Stage 4 -> Stage 5 export round-trip with `align_quotes_to_promoted_ids` + untouched `build_year_data_json`
    quotes_df = canonical_df[["source", "canonical_id", "rank"]].copy()
    quotes_df["uses_shadow_rank"] = False
    quotes_df["quote"] = "A standout recording."
    quotes_df["review_url"] = "https://thequietus.com/tracks-2026#track"

    aligned_quotes_df = align_quotes_to_promoted_ids(quotes_df, media_df)
    payload = build_year_data_json(
        year=2026,
        sources_meta={
            "The Quietus": {
                "short_name": "The Quietus",
                "url": "https://thequietus.com/tracks-2026",
                "weight": 0.75,
                "cluster": "specialists",
                "type": "ranked",
            }
        },
        cluster_metadata={
            "specialists": {
                "name": "Specialists",
                "descriptor": "Scene and genre specialists.",
            }
        },
        media_df=media_df,
        quotes_df=aligned_quotes_df,
    )
    exported_ids = [s.id for s in payload.songs]
    assert exported_ids == [
        "US6PQ2600138",
        "GBENL2604763",
        "QZDST2600010",
        "NAME:horse-lords::brain-alt",
        "NAME:massive-attack::boots-radio",
        "NAME:dubious-act::studio-cut",
        "NAME:indie-unit::bad-code",
    ]


def test_json_disk_cache_multithreaded_concurrent_save(tmp_path: Path) -> None:
    import json
    from concurrent.futures import ThreadPoolExecutor

    cache_path = tmp_path / "concurrent_cache.json"
    cache = JsonDiskCache(cache_path, autosave_every=3)

    def _worker(tid: int) -> None:
        for i in range(40):
            cache.put(f"t{tid}_k{i}", {"thread": tid, "idx": i})
            if i % 5 == 0:
                cache.save()

    with ThreadPoolExecutor(max_workers=12) as pool:
        futures = [pool.submit(_worker, t) for t in range(12)]
        for fut in futures:
            fut.result()
    cache.save()

    reloaded = json.loads(cache_path.read_text(encoding="utf-8"))
    assert len(reloaded) == 12 * 40
    assert reloaded["t11_k39"] == {"thread": 11, "idx": 39}


def test_fetch_spotify_track_durations_batch_relinked_tracks(tmp_path: Path) -> None:
    from consensus_songs.matching.genres import fetch_spotify_track_durations_batch
    from consensus_songs.matching.spotify import SpotifyCache

    class _FakeSpotifyBatch:
        def tracks(self, ids: list[str], market: str = "US") -> dict[str, object]:
            assert market == "US"
            assert ids == ["sid_direct", "sid_relinked", "sid_missing"]
            return {
                "tracks": [
                    {"id": "sid_direct", "duration_ms": 200000},
                    {
                        "id": "sid_album_new",
                        "linked_from": {"id": "sid_relinked"},
                        "duration_ms": 245000,
                    },
                    None,
                ]
            }

    sp_cache = SpotifyCache(tmp_path / "sp_dur_cache.json")
    stats: Counter[str] = Counter()
    durations = fetch_spotify_track_durations_batch(
        _FakeSpotifyBatch(),  # type: ignore[arg-type]
        ["sid_direct", "sid_relinked", "sid_missing"],
        sp_cache,
        stats,
    )
    assert durations == {"sid_direct": 200000, "sid_relinked": 245000}
    assert sp_cache.get("id:sid_relinked")["tracks"]["items"][0]["id"] == "sid_album_new"
    assert sp_cache.get("id:sid_album_new")["tracks"]["items"][0]["id"] == "sid_album_new"
    assert sp_cache.get("id:sid_missing") == {"tracks": {"items": []}}


def test_youtube_step5_demotes_unavailable_and_preserves_age_gated_explicit(tmp_path: Path) -> None:
    songs_cache = JsonDiskCache(tmp_path / "ytm_s5.json")
    videos_cache = JsonDiskCache(tmp_path / "ytv_s5.json")
    details_cache = JsonDiskCache(tmp_path / "ytd_s5.json")

    # 1. Deleted video + embed-blocked YTM audio -> both demoted in Step 5 to `review`
    songs_cache.put(
        "songs:8:act one vanished track",
        [
            {
                "videoId": "ytmBlocked1",
                "title": "Vanished Track",
                "artists": [{"name": "Act One"}],
                "duration_seconds": 200,
                "isExplicit": False,
                "videoType": "MUSIC_VIDEO_TYPE_ATV",
                "resultType": "song",
            }
        ],
    )
    videos_cache.put(
        "videos:8:act one vanished track official video",
        [
            {
                "videoId": "ytvDead0001",
                "title": "Vanished Track (Official Video)",
                "artists": [{"name": "Act One"}],
                "duration_seconds": 200,
                "videoType": "MUSIC_VIDEO_TYPE_OMV",
            }
        ],
    )
    details_cache.put(
        "vid:ytmBlocked1",
        {
            "video_id": "ytmBlocked1",
            "title": "Vanished Track",
            "author": "Act One - Topic",
            "length_seconds": 200,
            "playability_status": "OK",
            "playable_in_embed": False,
            "oembed_status": 401,
        },
    )
    details_cache.put(
        "vid:ytvDead0001",
        {
            "video_id": "ytvDead0001",
            "title": "Act One - Vanished Track (Official Video)",
            "author": "Act One",
            "playability_status": "UNPLAYABLE",
            "playability_reason": "The uploader has not made this video available in your country",
            "playable_in_embed": False,
            "oembed_status": 200,
            "oembed_title": "Act One - Vanished Track (Official Video)",
            "oembed_author": "ActOneVEVO",
        },
    )

    # 2. Explicit age-gated Official MV (`LOGIN_REQUIRED` + `"confirm your age"` + `oembed_status=200`) -> PRESERVED!
    songs_cache.put("songs:8:explicit star uncensored cut", [])
    videos_cache.put(
        "videos:8:explicit star uncensored cut official video",
        [
            {
                "videoId": "ytvAgeGate1",
                "title": "Uncensored Cut (Official Video)",
                "artists": [{"name": "Explicit Star"}],
                "duration_seconds": 210,
                "videoType": "MUSIC_VIDEO_TYPE_OMV",
            }
        ],
    )
    details_cache.put(
        "vid:ytvAgeGate1",
        {
            "video_id": "ytvAgeGate1",
            "title": "Explicit Star - Uncensored Cut (Official Video)",
            "author": "Explicit Star",
            "length_seconds": 210,
            "music_video_type": "MUSIC_VIDEO_TYPE_OMV",
            "playability_status": "LOGIN_REQUIRED",
            "playability_reason": "Sign in to confirm your age. This video may be inappropriate for some users.",
            "playable_in_embed": False,
            "oembed_status": 200,
            "oembed_title": "Explicit Star - Uncensored Cut (Official Video)",
            "oembed_author": "ExplicitStarVEVO",
        },
    )

    # 3. Video that looked like OMV in search, revealed as Topic Art Track in Step 5 `vid:` details -> stats adjusted!
    songs_cache.put("songs:8:topic stealth hidden art", [])
    videos_cache.put(
        "videos:8:topic stealth hidden art official video",
        [
            {
                "videoId": "ytvStealthT",
                "title": "Hidden Art",
                "artists": [{"name": "Topic Stealth"}],
                "duration_seconds": 190,
                "videoType": "MUSIC_VIDEO_TYPE_OMV",
            }
        ],
    )
    details_cache.put(
        "vid:ytvStealthT",
        {
            "video_id": "ytvStealthT",
            "title": "Hidden Art",
            "author": "Topic Stealth - Topic",
            "length_seconds": 190,
            "music_video_type": "MUSIC_VIDEO_TYPE_ATV",
            "playability_status": "OK",
            "playable_in_embed": True,
            "oembed_status": 200,
        },
    )

    stats: Counter[str] = Counter()
    s_res, v_res = hydrate_youtube_for_songs(
        [
            {
                "canonical_id": "CID_DEAD",
                "canonical_artist": "Act One",
                "canonical_title": "Vanished Track",
                "spotify_explicit": False,
                "ref_duration_s": 200.0,
                "review_text": None,
                "scraped_youtube_ids": [],
                "scraped_youtube_music_ids": [],
                "override_youtube_music_id": None,
                "override_youtube_video_id": None,
            },
            {
                "canonical_id": "CID_AGE",
                "canonical_artist": "Explicit Star",
                "canonical_title": "Uncensored Cut",
                "spotify_explicit": True,
                "ref_duration_s": 210.0,
                "review_text": None,
                "scraped_youtube_ids": [],
                "scraped_youtube_music_ids": [],
                "override_youtube_music_id": None,
                "override_youtube_video_id": None,
            },
            {
                "canonical_id": "CID_TOPIC_S5",
                "canonical_artist": "Topic Stealth",
                "canonical_title": "Hidden Art",
                "spotify_explicit": False,
                "ref_duration_s": 190.0,
                "review_text": None,
                "scraped_youtube_ids": [],
                "scraped_youtube_music_ids": [],
                "override_youtube_music_id": None,
                "override_youtube_video_id": None,
            },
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

    assert s_res["CID_DEAD"].status == "review"
    assert s_res["CID_DEAD"].youtube_music_id is None
    assert "[candidate=ytmBlocked1]" in s_res["CID_DEAD"].notes
    assert stats["ytm_status_accepted"] == 0
    assert stats["ytm_status_review"] == 1

    assert v_res["CID_DEAD"].status == "review"
    assert v_res["CID_DEAD"].youtube_video_id is None
    assert "[candidate=ytvDead0001]" in v_res["CID_DEAD"].notes

    # Explicit age-gated video is kept!
    assert v_res["CID_AGE"].status == "accepted"
    assert v_res["CID_AGE"].youtube_video_id == "ytvAgeGate1"

    # Topic demotion in Step 5 updates stats properly
    assert v_res["CID_TOPIC_S5"].status == "no_official_video"
    assert v_res["CID_TOPIC_S5"].youtube_video_id is None
    assert stats["ytv_status_accepted"] == 1  # Only CID_AGE remains accepted
    assert stats["ytv_status_review"] == 1
    assert stats["ytv_status_no_official_video"] == 1


def test_stage3_nan_fields_bom_overrides_promoted_isrc_apple_none_and_storefront_cache(
    tmp_path: Path,
) -> None:
    from consensus_songs.matching.apple_music import (
        lookup_apple_music_isrcs_batch,
        lookup_apple_music_song_ids_batch,
    )

    # 1. Verify Apple Music cache keys preserve `isrc:` / `song_id:` for `"us"` and namespace `"gb"`
    class _StubAppleClient:
        def __init__(self, storefront: str) -> None:
            self.storefront = storefront

        def _get_json(self, path: str, params: dict[str, object]) -> dict[str, object]:
            return {
                "data": [
                    {
                        "id": "999",
                        "attributes": {
                            "isrc": "GBAAA2600001",
                            "name": "Track",
                            "artistName": "Artist",
                            "url": f"https://music.apple.com/{self.storefront}/album/t/1?i=999",
                        },
                    }
                ]
            }

    am_cache = JsonDiskCache(tmp_path / "am_sf_cache.json")
    lookup_apple_music_isrcs_batch(_StubAppleClient("us"), ["GBAAA2600001"], am_cache, Counter())  # type: ignore[arg-type]
    lookup_apple_music_isrcs_batch(_StubAppleClient("gb"), ["GBAAA2600001"], am_cache, Counter())  # type: ignore[arg-type]
    assert "isrc:GBAAA2600001" in am_cache
    assert "song_id:999" in am_cache
    assert "isrc:gb:GBAAA2600001" in am_cache
    assert "song_id:gb:999" in am_cache
    gb_id_hit = lookup_apple_music_song_ids_batch(
        _StubAppleClient("gb"),  # type: ignore[arg-type]
        ["999"],
        am_cache,
        Counter(),
    )
    assert gb_id_hit["999"] is not None

    # 2. NaN Spotify popularity/explicit/playable + UTF-8 BOM overrides + promoted-ISRC `apple_music_url=none`
    caches_dir = tmp_path / "s3_caches"
    caches_dir.mkdir()
    apple_cache = JsonDiskCache(caches_dir / "apple_music_cache.json")
    apple_cache.put(
        "search:us:5:club hero wrong apple match",
        [
            {
                "id": "1800000001",
                "attributes": {
                    "name": "Wrong Apple Match",
                    "artistName": "Club Hero",
                    "albumName": "Single",
                    "url": "https://music.apple.com/us/album/wrong/1800000000?i=1800000001",
                    "isrc": "GBBAD2600001",
                    "durationInMillis": 210000,
                    "contentRating": "clean",
                    "genreNames": ["Electronic", "Music"],
                },
            }
        ],
    )
    apple_cache.put(
        "search:us:5:indie star needs url swap",
        [
            {
                "id": "1800000002",
                "attributes": {
                    "name": "Needs URL Swap",
                    "artistName": "Indie Star",
                    "albumName": "Old Single",
                    "url": "https://music.apple.com/us/album/old/1800000000?i=1800000002",
                    "isrc": "GBOLD2600002",
                    "durationInMillis": 200000,
                    "contentRating": "clean",
                    "genreNames": ["Rock", "Music"],
                },
            }
        ],
    )
    apple_cache.put(
        "song_id:1800000099",
        {
            "id": "1800000099",
            "attributes": {
                "name": "Needs URL Swap",
                "artistName": "Indie Star",
                "albumName": "Definitive Album",
                "url": "https://music.apple.com/us/album/definitive/1800000090?i=1800000099",
                "isrc": "GBNEW2600099",
                "durationInMillis": 201000,
                "contentRating": "clean",
                "genreNames": ["Indie Rock", "Music"],
            },
        },
    )
    apple_cache.save()

    # Seed a borderline YTM candidate on Indie Star so `review_df` has a row verifying `final_cid`!
    ytm_cache = JsonDiskCache(caches_dir / "ytm_songs_cache.json")
    ytm_cache.put(
        "songs:8:indie star needs url swap",
        [
            {
                "videoId": "ytmLiveRev1",
                "title": "Needs URL Swap (Live Session)",
                "artists": [{"name": "Indie Star"}],
                "duration_seconds": 201,
                "isExplicit": False,
                "videoType": "MUSIC_VIDEO_TYPE_ATV",
                "resultType": "song",
            }
        ],
    )
    ytm_cache.save()

    canonical_df = pd.DataFrame(
        [
            {
                "canonical_id": "NAME:club-hero::wrong-apple-match",
                "canonical_artist": "Club Hero",
                "canonical_title": "Wrong Apple Match",
                "isrc": None,
                "spotify_id": None,
                "spotify_artist0_id": None,
                "spotify_artist0_name": None,
                "spotify_popularity": float("nan"),
                "spotify_is_playable": pd.NA,
                "spotify_explicit": float("nan"),
                "release_date": None,
                "source": "Resident Advisor",
                "rank": 1,
                "effective_rank": 1.0,
                "original_artist": "Club Hero",
                "original_title": "Wrong Apple Match",
                "review_text": None,
            },
            {
                "canonical_id": "NAME:indie-star::needs-url-swap",
                "canonical_artist": "Indie Star",
                "canonical_title": "Needs URL Swap",
                "isrc": None,
                "spotify_id": None,
                "spotify_artist0_id": None,
                "spotify_artist0_name": None,
                "spotify_popularity": float("nan"),
                "spotify_is_playable": float("nan"),
                "spotify_explicit": pd.NA,
                "release_date": None,
                "source": "The Quietus",
                "rank": 2,
                "effective_rank": 2.0,
                "original_artist": "Indie Star",
                "original_title": "Needs URL Swap",
                "review_text": None,
            },
        ]
    )

    media_ov_csv = tmp_path / "media_overrides_bom.csv"
    media_ov_csv.write_bytes(
        "\ufeffcanonical_id,canonical_artist,canonical_title,apple_music_url,youtube_music_id,youtube_video_id,"
        "bandcamp_url,soundcloud_url,other_url,genres_override,notes\n"
        "GBBAD2600001,Club Hero,Wrong Apple Match,none,,,https://clubhero.bandcamp.com/track/right,,,Techno,Block bad Apple match\n"
        "GBOLD2600002,Indie Star,Needs URL Swap,https://music.apple.com/us/album/definitive/1800000090?i=1800000099,,,,,,,Swap Apple URL\n".encode(
            "utf-8"
        )
    )

    media_df, review_df, stats = hydrate_stage3_media(
        canonical_df,
        caches_dir=caches_dir,
        media_overrides_csv=media_ov_csv,
        enable_jev=False,
        offline_only=True,
    )
    by_s2 = media_df.set_index("stage2_canonical_id")

    # Song 1: `apple_music_url=none` under promoted ISRC cleared Apple match & kept Stage-2 fallback ID!
    r1 = by_s2.loc["NAME:club-hero::wrong-apple-match"]
    assert r1["canonical_id"] == "NAME:club-hero::wrong-apple-match"
    assert pd.isna(r1["isrc"])
    assert pd.isna(r1["apple_music_url"])
    assert r1["apple_status"] == "override_skip"
    assert r1["spotify_popularity"] == 0
    assert bool(r1["spotify_explicit"]) is False
    assert bool(r1["spotify_is_playable"]) is True
    assert r1["bandcamp_url"] == "https://clubhero.bandcamp.com/track/right"

    # Song 2: `apple_music_url=<new_url>` under old promoted ISRC re-resolved & promoted new ISRC `GBNEW2600099`!
    r2 = by_s2.loc["NAME:indie-star::needs-url-swap"]
    assert r2["canonical_id"] == "GBNEW2600099"
    assert r2["isrc"] == "GBNEW2600099"
    assert r2["apple_track_id"] == "1800000099"
    assert stats["apple_isrc_promoted"] == 1

    # `review_df` (`media_review_queue.csv`) uses promoted `final_cid` (`GBNEW2600099`), NOT Stage-2 fallback!
    assert not review_df.empty
    assert list(review_df["canonical_id"]) == ["GBNEW2600099"]



