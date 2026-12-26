"""Unit tests for Pydantic schema models and markup/media normalization helpers."""

from __future__ import annotations

from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from consensus_songs.html_utils import (
    _unwrap_embedded_url,
    build_review_url,
    classify_media_url,
    clean_artist_and_title,
    extract_apple_music_url,
    extract_bandcamp_url,
    extract_media_from_nodes,
    extract_soundcloud_url,
    extract_spotify_track_id,
    extract_youtube_video_id,
    normalize_whitespace,
    split_featuring,
    strip_outer_quotes,
)
from consensus_songs.schema import (
    AppConfig,
    ClusterConfig,
    CrossYearCitation,
    DataJson,
    ParsedEntry,
    RankingConfig,
    Song,
    SongMedia,
    SourceCitation,
    SourceConfig,
    SpotifyMedia,
    UrlMedia,
    YouTubeMedia,
    validate_site_data_dir,
)


def test_normalize_whitespace_and_quotes() -> None:
    assert normalize_whitespace("  Tinashe,\u00a0\n\t‘Melatonin’\u200b ") == "Tinashe, ‘Melatonin’"
    assert strip_outer_quotes("“Melatonin”") == "Melatonin"
    assert strip_outer_quotes("‘I Knew It, I Knew You’") == "I Knew It, I Knew You"
    assert strip_outer_quotes("'Babydoll'") == "Babydoll"
    assert strip_outer_quotes('"Music"') == "Music"
    # Do not strip when matching straight quotes appear mid-string
    assert strip_outer_quotes("'Body' and 'E85'") == "'Body' and 'E85'"


def test_split_featuring_and_clean_artist_and_title() -> None:
    # Do not treat `(With You)` as a featured-artist suffix
    assert split_featuring("Something (With You)") == ("Something (With You)", None)

    artist, title, feat = clean_artist_and_title(
        "Thundercat", "“She Knows Too Much” (feat. Mac Miller)"
    )
    assert (artist, title, feat) == ("Thundercat", "She Knows Too Much", "Mac Miller")

    artist2, title2, feat2 = clean_artist_and_title(
        "Zach Bryan feat. Lana Del Rey", "‘Lies’"
    )
    assert (artist2, title2, feat2) == ("Zach Bryan", "Lies", "Lana Del Rey")

    artist3, title3, feat3 = clean_artist_and_title(
        "Fontaines D.C.", "“Where Is Gone? [ft. Rosalía]”"
    )
    assert (artist3, title3, feat3) == ("Fontaines D.C.", "Where Is Gone?", "Rosalía")


def test_media_extractors() -> None:
    assert (
        extract_spotify_track_id("https://open.spotify.com/track/1QrbZhFYlViXd60g130vw1?si=abc")
        == "1QrbZhFYlViXd60g130vw1"
    )
    assert (
        extract_spotify_track_id(
            "/embed?url=https%3A%2F%2Fopen.spotify.com%2Ftrack%2F5uz5v1hRZLjNGatcPtOWUv"
        )
        == "5uz5v1hRZLjNGatcPtOWUv"
    )
    # Must ignore playlists, albums, and podcast episodes
    assert extract_spotify_track_id("https://open.spotify.com/embed/playlist/37i9dQZF1DWSYXDfndvXy2") is None
    assert extract_spotify_track_id("https://open.spotify.com/episode/0CkVk98RZtm958CHO4LAka") is None

    assert extract_youtube_video_id("https://www.youtube.com/watch?v=Xh0GyxWgKPs") == "Xh0GyxWgKPs"
    assert extract_youtube_video_id("https://youtu.be/7BUI9S6PEiI?t=12") == "7BUI9S6PEiI"
    assert (
        extract_youtube_video_id("//www.youtube-nocookie.com/embed/R2-yomhYAj4?rel=0")
        == "R2-yomhYAj4"
    )
    assert extract_youtube_video_id("https://www.youtube.com/c/elle") is None

    assert (
        extract_apple_music_url(
            "https://embed.music.apple.com/us/album/melatonin/1805902839?i=1805902841&app=music"
        )
        == "https://music.apple.com/us/album/melatonin/1805902839?i=1805902841"
    )
    # Album-only link without `?i=` or `/song/` is ignored
    assert extract_apple_music_url("https://music.apple.com/us/album/popstar/1805902839") is None

    assert (
        extract_bandcamp_url("https://paperclipminimiser.bandcamp.com/track/ii-b1?from=embed")
        == "https://paperclipminimiser.bandcamp.com/track/ii-b1"
    )
    assert extract_bandcamp_url("https://paperclipminimiser.bandcamp.com/album/lp") is None

    assert (
        extract_soundcloud_url(
            "https://w.soundcloud.com/player/?url=https%3A//soundcloud.com/bmgmusix/stophatin&color=ff5500"
        )
        == "https://soundcloud.com/bmgmusix/stophatin"
    )
    assert extract_soundcloud_url("https://soundcloud.com/thefader") is None
    assert classify_media_url("https://youtu.be/Xh0GyxWgKPs") == ("youtube", "Xh0GyxWgKPs")


def test_extract_media_from_nodes_and_review_url() -> None:
    soup = BeautifulSoup(
        '<div id="song-10">'
        '<iframe data-src="https://youtube.com/embed/Xh0GyxWgKPs?version=3"></iframe>'
        '<a href="https://paperclipminimiser.bandcamp.com/track/ii-b1">Listen</a>'
        "</div>",
        "lxml",
    )
    div = soup.find("div")
    assert div is not None
    media = extract_media_from_nodes([div])
    assert media == {
        "youtube": "Xh0GyxWgKPs",
        "bandcamp": "https://paperclipminimiser.bandcamp.com/track/ii-b1",
    }
    assert (
        build_review_url("https://ra.co/features/4533", "eoy-26_rank-10")
        == "https://ra.co/features/4533#eoy-26_rank-10"
    )
    assert build_review_url("https://ra.co/features/4533#old", None) == "https://ra.co/features/4533"


def test_parsed_entry_and_data_json_validation() -> None:
    entry = ParsedEntry(
        source="Pitchfork",
        rank=1,
        artist=" Tinashe ",
        title=" Melatonin ",
        scraped_media={"youtube": "Xh0GyxWgKPs"},
    )
    assert entry.artist == "Tinashe"
    assert entry.title == "Melatonin"

    with pytest.raises(ValueError):
        ParsedEntry(source="Pitchfork", rank=0, artist="A", title="B")

    with pytest.raises(ValueError):
        ParsedEntry(source="Pitchfork", artist="A", title="B", scraped_media={"tiktok": "123"})

    # Unranked SourceConfig requires shadow_rank
    with pytest.raises(ValueError):
        SourceConfig(
            url="https://example.com",
            weight=0.5,
            cluster="Mainstream",
            type="unranked",
            song_count=10,
        )

    payload = DataJson(
        year=2026,
        config=AppConfig(
            ranking=RankingConfig(),
            clusters={"Mainstream": ClusterConfig(name="Mainstream", descriptor="Desc")},
            sources={
                "AP": SourceConfig(
                    url="https://apnews.com",
                    weight=0.6,
                    cluster="Mainstream",
                    type="unranked",
                    song_count=10,
                    full_name="Associated Press",
                    shadow_rank=5.5,
                )
            },
        ),
        songs=[
            Song(
                id="GBBKS2500570",
                artist="KAVARI",
                name="IRON VEINS",
                list_count=1,
                genres="Electronic",
                sources=[SourceCitation(name="AP", uses_shadow_rank=True)],
                media=SongMedia(
                    spotify=SpotifyMedia(id="1QrbZhFYlViXd60g130vw1"),
                    youtube=YouTubeMedia(video_id="Xh0GyxWgKPs", music_id="7BUI9S6PEiI"),
                    apple=UrlMedia(url="https://geo.music.apple.com/us/album/iron-veins/1?i=2"),
                    bandcamp=UrlMedia(url="https://kavarimusic.bandcamp.com/track/iron-veins"),
                    soundcloud=UrlMedia(url="https://soundcloud.com/kavarimusic/iron-veins"),
                    other=UrlMedia(url="https://example.com/vinyl"),
                ),
            )
        ],
    )
    assert payload.year == 2026
    assert payload.songs[0].media.bandcamp is not None
    assert payload.songs[0].media.soundcloud is not None
    assert payload.songs[0].media.other is not None

    # Unknown source in citation is rejected
    with pytest.raises(ValueError, match="unknown source"):
        DataJson(
            year=2026,
            config=payload.config,
            songs=[
                Song(
                    id="S1",
                    artist="A",
                    name="B",
                    list_count=1,
                    sources=[SourceCitation(name="NonExistent", rank=1)],
                )
            ],
        )


def test_validate_site_data_dir_validates_repo_and_catches_errors(tmp_path: Path) -> None:
    repo_site = Path(__file__).resolve().parents[3] / "site"
    validated = validate_site_data_dir(repo_site)
    assert 2026 in validated
    assert len(validated[2026].songs) > 0

    # Ensure synthetic E2E test payload also strictly conforms to DataJson
    e2e_test_data = (
        Path(__file__).resolve().parents[1] / "e2e" / "testdata" / "test_data_2026.json"
    )
    e2e_validated = DataJson.model_validate_json(e2e_test_data.read_text(encoding="utf-8"))
    assert e2e_validated.year == 2026
    assert len(e2e_validated.songs) == 30

    # Test missing default entry in years.json
    bad_site = tmp_path / "site"
    (bad_site / "data").mkdir(parents=True)
    (bad_site / "data" / "years.json").write_text(
        '[{"year": 2026, "label": "2026", "default": false, "data_path": "/data/2026/data.json"}]',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="default=true"):
        validate_site_data_dir(bad_site)


def test_fractional_ranks_and_optional_metadata_fields() -> None:
    p_frac = ParsedEntry(source="The FADER", rank=6.7, artist="A", title="B")
    assert p_frac.rank == 6.7
    assert isinstance(p_frac.rank, float)

    p_whole = ParsedEntry(source="The FADER", rank=6.0, artist="A", title="B")
    assert p_whole.rank == 6
    assert isinstance(p_whole.rank, int)

    c_frac = SourceCitation(name="FADER", rank=6.7)
    assert c_frac.rank == 6.7
    assert isinstance(c_frac.rank, float)

    c_whole = SourceCitation(name="FADER", rank=6.0)
    assert c_whole.rank == 6
    assert isinstance(c_whole.rank, int)

    for bad_rank in (0.5, True, False, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            ParsedEntry(source="The FADER", rank=bad_rank, artist="A", title="B")
        with pytest.raises(ValueError):
            SourceCitation(name="FADER", rank=bad_rank)

    src_cfg = SourceConfig(
        url="https://example.com",
        weight=0.8,
        cluster="Mainstream",
        type="ranked",
        song_count=5,
        card_name="  FADER  ",
        badge_label="   ",
        note="  Editorial tie at #6.7 ",
    )
    assert src_cfg.card_name == "FADER"
    assert src_cfg.badge_label is None
    assert src_cfg.note == "Editorial tie at #6.7"

    app_cfg = AppConfig(
        ranking=RankingConfig(),
        clusters={"Mainstream": ClusterConfig(name="Mainstream", descriptor="Desc")},
        sources={"FADER": src_cfg},
        edition_note="  2025 inaugural edition  ",
    )
    assert app_cfg.edition_note == "2025 inaugural edition"

    app_cfg_blank = AppConfig(
        ranking=RankingConfig(),
        clusters={"Mainstream": ClusterConfig(name="Mainstream", descriptor="Desc")},
        sources={"FADER": src_cfg},
        edition_note="   ",
    )
    assert app_cfg_blank.edition_note is None


def test_html_utils_videoseries_geo_apple_double_encoding_and_mid_string_quotes() -> None:
    # Reject 11-char `"videoseries"` playlist embeds
    assert extract_youtube_video_id("https://www.youtube.com/embed/videoseries?list=PL12345") is None
    assert extract_youtube_video_id("https://www.youtube-nocookie.com/embed/VIDEOSERIES?list=PL1") is None
    soup = BeautifulSoup('<lite-youtube videoid="videoseries"></lite-youtube>', "lxml")
    tag = soup.find("lite-youtube")
    assert tag is not None
    assert extract_media_from_nodes([tag]) == {}

    # Accept `geo.music.apple.com` host
    assert (
        extract_apple_music_url(
            "https://geo.music.apple.com/gb/album/melatonin/1805902839?i=1805902841"
        )
        == "https://music.apple.com/gb/album/melatonin/1805902839?i=1805902841"
    )

    # `_unwrap_embedded_url` must not double-unquote `%2523` into `#`
    assert (
        _unwrap_embedded_url("/embed?url=https%3A%2F%2Fexample.com%2Ftrack%2Fsong%25231")
        == "https://example.com/track/song%231"
    )
    assert (
        extract_spotify_track_id(
            "https%3a%2f%2fopen.spotify.com%2ftrack%2f1QrbZhFYlViXd60g130vw1"
        )
        == "1QrbZhFYlViXd60g130vw1"
    )

    # `strip_outer_quotes` preserves multi-span curly and mixed quotes while keeping apostrophes intact
    assert strip_outer_quotes("“Stick” and “Stone”") == "“Stick” and “Stone”"
    assert strip_outer_quotes("‘Stick’ and ‘Stone’") == "‘Stick’ and ‘Stone’"
    assert strip_outer_quotes('“Stick" and "Stone”') == '“Stick" and "Stone”'
    assert strip_outer_quotes("‘Stick' and 'Stone’") == "‘Stick' and 'Stone’"
    assert strip_outer_quotes("‘Julia’s War’") == "Julia’s War"
    assert strip_outer_quotes("‘’90s Kid’") == "’90s Kid"
    assert strip_outer_quotes("'90s Rock 'n' Roll'") == "'90s Rock 'n' Roll'"

    # `extract_bandcamp_url` anchors path and normalizes scheme + lowercase subdomain
    assert (
        extract_bandcamp_url("http://PaperclipMinimiser.Bandcamp.com/track/ii-b1/")
        == "https://paperclipminimiser.bandcamp.com/track/ii-b1"
    )
    assert extract_bandcamp_url("https://paperclipminimiser.bandcamp.com/track/ii-b1/extra") is None


def test_schema_strict_validators_and_cross_year_dir_mismatch(tmp_path: Path) -> None:
    # Float NaN/Inf and shadow_rank [1, 100] bounds
    with pytest.raises(ValueError):
        RankingConfig(curve_position=float("nan"))
    with pytest.raises(ValueError):
        SourceConfig(
            url="https://example.com",
            weight=float("inf"),
            cluster="C",
            type="ranked",
            song_count=10,
        )
    for bad_sr in (0.5, 100.5, float("nan")):
        with pytest.raises(ValueError):
            SourceConfig(
                url="https://example.com",
                weight=1.0,
                cluster="C",
                type="unranked",
                song_count=10,
                shadow_rank=bad_sr,
            )
    with pytest.raises(ValueError):
        CrossYearCitation(
            source_key="Pitchfork",
            effective_rank=float("nan"),
            weight=1.0,
            badge="Pitchfork #1",
        )

    # Non-empty stripped strings & URL scheme checks
    with pytest.raises(ValueError):
        SpotifyMedia(id="   ")
    with pytest.raises(ValueError):
        YouTubeMedia(video_id="", music_id="   ")
    yt_norm = YouTubeMedia(video_id="   ", music_id=" 7BUI9S6PEiI ")
    assert yt_norm.video_id is None
    assert yt_norm.music_id == "7BUI9S6PEiI"

    with pytest.raises(ValueError):
        UrlMedia(url="javascript:alert(1)")
    with pytest.raises(ValueError):
        SourceConfig(
            url="ftp://example.com/list",
            weight=1.0,
            cluster="C",
            type="ranked",
            song_count=5,
        )
    with pytest.raises(ValueError):
        Song(
            id="  ",
            artist="Artist",
            name="Song",
            list_count=1,
            sources=[SourceCitation(name="S", rank=1)],
        )

    # `validate_site_data_dir` rejects `cross_year.json` placed in mismatched year folder
    site_dir = tmp_path / "site_cross_mismatch"
    (site_dir / "data" / "2025").mkdir(parents=True)
    (site_dir / "data" / "2026").mkdir(parents=True)
    (site_dir / "data" / "years.json").write_text(
        '[{"year": 2026, "label": "2026", "default": true, "data_path": "/data/2026/data.json"},'
        ' {"year": 2025, "label": "2025", "default": false, "data_path": "/data/2025/data.json"}]',
        encoding="utf-8",
    )
    for yr in (2025, 2026):
        payload = DataJson(
            year=yr,
            config=AppConfig(
                ranking=RankingConfig(),
                clusters={"C": ClusterConfig(name="C", descriptor="D")},
                sources={
                    "S1": SourceConfig(
                        url="https://example.com",
                        weight=1.0,
                        cluster="C",
                        type="ranked",
                        song_count=1,
                    )
                },
            ),
            songs=[
                Song(
                    id="ISRC00000001",
                    artist="Artist",
                    name="Track",
                    list_count=1,
                    sources=[SourceCitation(name="S1", rank=1)],
                )
            ],
        )
        (site_dir / "data" / str(yr) / "data.json").write_text(
            payload.model_dump_json(exclude_none=True),
            encoding="utf-8",
        )

    # Write a `year=2026` cross_year.json inside `2025/` directory!
    (site_dir / "data" / "2025" / "cross_year.json").write_text(
        '{"year": 2026, "prior_year": 2025, "songs": []}',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="resides in directory"):
        validate_site_data_dir(site_dir)
