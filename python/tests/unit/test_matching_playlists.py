"""Unit tests for official publication playlist discovery, caching, and match auditing."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from consensus_songs.matching.cache import JsonDiskCache
from consensus_songs.matching.playlists import (
    DiscoveredPlaylist,
    audit_playlists_against_matches,
    discover_playlists_from_scrapes,
    extract_playlists_from_html,
    fetch_publication_playlists,
)


def test_extract_playlists_from_html_handles_embeds_encoding_and_reader_comments() -> None:
    html = """
    <html><body>
      <article>
        <div data-src="/embed?url=https%3A%2F%2Fopen.spotify.com%2Fplaylist%2F1AbCdEfGhIjKlMnOpQrStU"></div>
        <iframe src="https://embed.music.apple.com/gb/playlist/best-songs-2026/pl.u-12345abcde"></iframe>
        <iframe src="https://www.youtube-nocookie.com/embed/videoseries?si=xyz&list=PLOP6tTXt1Ndc"></iframe>
      </article>
      <section class="comments">
        <div class="comment-body">
          10 hours ago Just made one https://open.spotify.com/playlist/9ZzYyXxWwVvUuTtSsRrQqP
        </div>
      </section>
    </body></html>
    """
    found = extract_playlists_from_html("Pitchfork", html)
    by_svc = {p.service: p for p in found}
    assert set(by_svc.keys()) == {"spotify", "apple", "youtube"}

    assert by_svc["spotify"].playlist_id == "1AbCdEfGhIjKlMnOpQrStU"
    assert by_svc["spotify"].is_embed is True

    assert by_svc["apple"].playlist_id == "pl.u-12345abcde"
    assert by_svc["apple"].storefront == "gb"
    assert by_svc["apple"].is_embed is True

    assert by_svc["youtube"].playlist_id == "PLOP6tTXt1Ndc"
    assert by_svc["youtube"].is_embed is True


def test_extract_playlists_from_html_filters_comment_only_playlist_links() -> None:
    comment_only_html = """
    <div class="comments">
      <span>3 hours ago</span>
      <p>Just made one! https://open.spotify.com/playlist/3WybzewwqXP7yS3pyx6O0T</p>
    </div>
    """
    assert extract_playlists_from_html("SomeBlog", comment_only_html) == []


def test_discover_playlists_from_scrapes(tmp_path: Path) -> None:
    (tmp_path / "mag.html").write_text(
        '<a href="https://open.spotify.com/playlist/5IVY2pWxc5Ls6DmtGCAppU">Listen</a>',
        encoding="utf-8",
    )
    manifest = [
        {"source": "Buzzfeed", "filename": "mag.html"},
        {"source": "Missing", "filename": "does_not_exist.html"},
    ]
    discovered = discover_playlists_from_scrapes(manifest, tmp_path)
    assert discovered == [
        DiscoveredPlaylist(
            source="Buzzfeed",
            service="spotify",
            playlist_id="5IVY2pWxc5Ls6DmtGCAppU",
            is_embed=False,
        )
    ]


class _FakeSpotifyClient:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def playlist_items(self, playlist_id: str, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(playlist_id)
        if playlist_id.startswith("37i9dQZF1"):
            raise RuntimeError("http status: 404, code: -1 - Resource not found")
        return {
            "items": [
                {
                    "track": {
                        "id": "spTrack1",
                        "name": "Finisher",
                        "artists": [{"name": "Arca"}],
                        "album": {"name": "Finisher - Single"},
                        "external_ids": {"isrc": "gbbks2600038"},
                        "duration_ms": 210000,
                        "explicit": False,
                    }
                }
            ],
            "next": None,
        }


class _FakeAppleClient:
    def _get_json(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        assert path == "playlists/pl.crack/tracks"
        return {
            "data": [
                {
                    "id": "188000111",
                    "attributes": {
                        "name": "IRON VEINS",
                        "artistName": "KAVARI",
                        "albumName": "IRON VEINS - Single",
                        "isrc": "GBBKS2500570",
                        "url": "https://music.apple.com/us/album/iron-veins/188000110?i=188000111",
                        "durationInMillis": 195000,
                        "contentRating": "explicit",
                    },
                }
            ],
            "next": None,
        }


class _FakeYTMusicClient:
    def get_playlist(self, playlist_id: str, limit: int | None = None) -> dict[str, Any]:
        assert playlist_id == "PL_RA"
        return {
            "tracks": [
                {
                    "videoId": "Z6WZryVTPpA",
                    "title": "Arca - Finisher (Official Video)",
                    "artists": [{"name": "Arca"}],
                    "duration_seconds": 212,
                    "videoType": "MUSIC_VIDEO_TYPE_OMV",
                }
            ]
        }


def test_fetch_publication_playlists_caches_and_handles_spotify_editorial_404(tmp_path: Path) -> None:
    cache_path = tmp_path / "playlists_cache.json"
    cache = JsonDiskCache(cache_path)
    sp = _FakeSpotifyClient()

    playlists = [
        DiscoveredPlaylist("Resident Advisor", "spotify", "2AbCdEfGhIjKlMnOpQrStU"),
        DiscoveredPlaylist("Spotify (Editors' Picks)", "spotify", "37i9dQZF1DWSYXDfndvXy2"),
        DiscoveredPlaylist("Crack Magazine", "apple", "pl.crack"),
        DiscoveredPlaylist("Resident Advisor", "youtube", "PL_RA"),
    ]

    fetched = fetch_publication_playlists(
        playlists,
        cache=cache,
        sp_client=sp,
        apple_client=_FakeAppleClient(),  # type: ignore[arg-type]
        ytm_client=_FakeYTMusicClient(),  # type: ignore[arg-type]
        offline_only=False,
    )
    assert len(fetched) == 4
    assert fetched["Resident Advisor::spotify::2AbCdEfGhIjKlMnOpQrStU"]["tracks"][0]["isrc"] == "GBBKS2600038"
    assert (
        fetched["Spotify (Editors' Picks)::spotify::37i9dQZF1DWSYXDfndvXy2"]["status"]
        == "spotify_editorial_restricted_404"
    )
    assert fetched["Crack Magazine::apple::pl.crack"]["tracks"][0]["geo_url"].startswith(
        "https://geo.music.apple.com/"
    )
    assert fetched["Resident Advisor::youtube::PL_RA"]["tracks"][0]["video_id"] == "Z6WZryVTPpA"

    # Second run in offline_only mode hits disk cache with zero client calls
    cache2 = JsonDiskCache(cache_path)
    fetched_offline = fetch_publication_playlists(playlists, cache=cache2, offline_only=True)
    assert set(fetched_offline.keys()) == set(fetched.keys())


def test_audit_playlists_against_matches_respects_none_blocklists_and_surfaces_recoveries_and_diffs(
    tmp_path: Path,
) -> None:
    media_ov_path = tmp_path / "media_overrides.csv"
    media_ov_path.write_text(
        "canonical_id,canonical_artist,canonical_title,apple_music_url,youtube_music_id,youtube_video_id,bandcamp_url,soundcloud_url,other_url,genres_override,notes\n"
        "GBBKS2500570,KAVARI,IRON VEINS,none,,,,,,,,Bad Apple audio upload\n"
        "US38Y2546738,EsDeeKid,4 Raws,,,none,,,,,,Blocklist unofficial lyric video\n",
        encoding="utf-8",
    )

    canonical_df = pd.DataFrame(
        [
            # 1. Exact ID match on Apple
            {
                "source": "Crack Magazine",
                "rank": 1,
                "original_artist": "Arca",
                "original_title": "Finisher",
                "canonical_id": "GBBKS2600038",
                "canonical_artist": "Arca",
                "canonical_title": "Finisher",
            },
            # 2. Same ISRC (different album/single track ID) on Apple
            {
                "source": "Crack Magazine",
                "rank": 2,
                "original_artist": "Burial",
                "original_title": "Shy Occult",
                "canonical_id": "GBLZC2600065",
                "canonical_artist": "Burial",
                "canonical_title": "Shy Occult",
            },
            # 3. Blocklisted ("none") on Apple -> must count as blocklisted_skip, NOT recoverable_missing
            {
                "source": "Crack Magazine",
                "rank": 3,
                "original_artist": "KAVARI",
                "original_title": "IRON VEINS",
                "canonical_id": "GBBKS2500570",
                "canonical_artist": "KAVARI",
                "canonical_title": "IRON VEINS",
            },
            # 4. Genuinely missing on Apple -> recoverable_missing
            {
                "source": "Crack Magazine",
                "rank": 4,
                "original_artist": "Tomeka Reid Quartet",
                "original_title": "dance! skip! hop!",
                "canonical_id": "OTHER:https://outofyourheadrecords.bandcamp.com/album/dance-skip-hop",
                "canonical_artist": "Tomeka Reid Quartet",
                "canonical_title": "dance! skip! hop!",
            },
            # 5. Version disagreement on Apple (single ISRC vs album remix/master ISRC)
            {
                "source": "Crack Magazine",
                "rank": 5,
                "original_artist": "Tinashe",
                "original_title": "Melatonin",
                "canonical_id": "USAT22604256",
                "canonical_artist": "Tinashe",
                "canonical_title": "Melatonin",
            },
            # 6. Blocklisted youtube_video_id="none" with valid youtube_music_id -> blocklisted_skip on YouTube
            {
                "source": "Crack Magazine",
                "rank": 6,
                "original_artist": "EsDeeKid",
                "original_title": "4 Raws",
                "canonical_id": "US38Y2546738",
                "canonical_artist": "EsDeeKid",
                "canonical_title": "4 Raws",
            },
        ]
    )

    media_df = pd.DataFrame(
        [
            {
                "canonical_id": "GBBKS2600038",
                "isrc": "GBBKS2600038",
                "spotify_id": "sp1",
                "apple_track_id": "am1",
                "apple_isrc": "GBBKS2600038",
                "youtube_music_id": "ytm1",
                "youtube_video_id": None,
            },
            {
                "canonical_id": "GBLZC2600065",
                "isrc": "GBLZC2600065",
                "spotify_id": "sp2",
                "apple_track_id": "am2_single",
                "apple_isrc": "GBLZC2600065",
                "youtube_music_id": "ytm2",
                "youtube_video_id": None,
            },
            {
                "canonical_id": "GBBKS2500570",
                "isrc": "GBBKS2500570",
                "spotify_id": "sp3",
                "apple_track_id": None,
                "apple_isrc": None,
                "youtube_music_id": "ytm3",
                "youtube_video_id": None,
            },
            {
                "canonical_id": "OTHER:https://outofyourheadrecords.bandcamp.com/album/dance-skip-hop",
                "isrc": None,
                "spotify_id": None,
                "apple_track_id": None,
                "apple_isrc": None,
                "youtube_music_id": None,
                "youtube_video_id": None,
            },
            {
                "canonical_id": "USAT22604256",
                "isrc": "USAT22604256",
                "spotify_id": "sp5",
                "apple_track_id": "am5_single",
                "apple_isrc": "USAT22604256",
                "youtube_music_id": "ytm5",
                "youtube_video_id": None,
            },
            {
                "canonical_id": "US38Y2546738",
                "isrc": "US38Y2546738",
                "spotify_id": "sp6",
                "apple_track_id": "am6",
                "apple_isrc": "US38Y2546738",
                "youtube_music_id": "ytm6_audio",
                "youtube_video_id": None,
            },
        ]
    )

    playlists_data = {
        "Crack Magazine::apple::pl.1": {
            "source": "Crack Magazine",
            "service": "apple",
            "status": "ok",
            "tracks": [
                {
                    "position": 1,
                    "track_id": "am1",
                    "isrc": "GBBKS2600038",
                    "artist_str": "Arca",
                    "title": "Finisher",
                    "geo_url": "https://geo.music.apple.com/us/album/finisher/1?i=am1",
                },
                {
                    "position": 2,
                    "track_id": "am2_album",
                    "isrc": "GBLZC2600065",
                    "artist_str": "Burial",
                    "title": "Shy Occult",
                    "geo_url": "https://geo.music.apple.com/us/album/shy-occult/2?i=am2_album",
                },
                {
                    "position": 3,
                    "track_id": "am3_bad",
                    "isrc": "GBBKS2500570",
                    "artist_str": "KAVARI",
                    "title": "IRON VEINS",
                    "geo_url": "https://geo.music.apple.com/us/album/iron-veins/3?i=am3_bad",
                },
                {
                    "position": 4,
                    "track_id": "1867539529",
                    "isrc": "US1232600001",
                    "artist_str": "Tomeka Reid",
                    "title": "dance! skip! hop! (feat. Jason Roebke, Mary Halvorson & Tomas Fujiwara)",
                    "geo_url": "https://geo.music.apple.com/us/album/dance-skip-hop/1867539522?i=1867539529",
                },
                {
                    "position": 5,
                    "track_id": "am5_album",
                    "isrc": "USAT22604706",
                    "artist_str": "Tinashe",
                    "title": "Melatonin",
                    "geo_url": "https://geo.music.apple.com/us/album/melatonin/5?i=am5_album",
                },
                {
                    "position": 6,
                    "track_id": "am6",
                    "isrc": "US38Y2546738",
                    "artist_str": "EsDeeKid",
                    "title": "4 Raws",
                    "geo_url": "https://geo.music.apple.com/us/album/4-raws/6?i=am6",
                },
            ],
        },
        "Crack Magazine::youtube::PL.2": {
            "source": "Crack Magazine",
            "service": "youtube",
            "status": "ok_ytm",
            "tracks": [
                {
                    "position": 1,
                    "video_id": "Z6WZryVTPpA",
                    "artist_str": "Arca",
                    "title": "Finisher",
                    "video_type": "MUSIC_VIDEO_TYPE_OMV",
                },
                {
                    "position": 2,
                    "video_id": "badLyricVid",
                    "artist_str": "EsDeeKid",
                    "title": "4 Raws",
                    "video_type": "MUSIC_VIDEO_TYPE_OMV",
                },
            ],
        },
    }

    audit = audit_playlists_against_matches(
        playlists_data,
        canonical_df,
        media_df,
        media_overrides_csv=media_ov_path,
    )

    summary = audit["summary"].set_index("service")
    assert int(summary.loc["apple", "exact_id"]) == 2  # Arca + EsDeeKid
    assert int(summary.loc["apple", "same_isrc"]) == 1  # Burial
    assert int(summary.loc["apple", "blocklisted_skip"]) == 1  # KAVARI
    assert int(summary.loc["apple", "recoverable_missing"]) == 1  # Tomeka Reid Quartet
    assert int(summary.loc["apple", "version_diffs"]) == 1  # Tinashe

    assert int(summary.loc["youtube", "blocklisted_skip"]) == 1  # EsDeeKid lyric video blocklisted
    assert int(summary.loc["youtube", "recoverable_missing"]) == 1  # Arca OMV recovery

    rec_ids = set(audit["recoverable_missing"]["canonical_id"])
    assert "GBBKS2500570" not in rec_ids
    assert "US38Y2546738" not in rec_ids
    assert "OTHER:https://outofyourheadrecords.bandcamp.com/album/dance-skip-hop" in rec_ids
    assert "GBBKS2600038" in rec_ids

    diffs = audit["version_disagreements"]
    assert list(diffs["canonical_id"]) == ["USAT22604256"]


def test_fetch_apple_playlist_non_us_storefront_restores_and_promoted_isrc_blocklist(
    tmp_path: Path,
) -> None:
    class _StorefrontTrackingAppleClient:
        def __init__(self) -> None:
            self.storefront = "us"
            self.seen_storefronts: list[str] = []

        def _get_json(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
            self.seen_storefronts.append(self.storefront)
            if "fail" in path:
                raise RuntimeError("boom")
            return {
                "data": [
                    {
                        "id": "1999",
                        "attributes": {
                            "name": "UK Exclusive",
                            "artistName": "London Act",
                            "albumName": "Single",
                            "isrc": "GBUKX2600001",
                            "url": "https://music.apple.com/gb/album/uk-exclusive/1998?i=1999",
                        },
                    }
                ],
                "next": None,
            }

    client = _StorefrontTrackingAppleClient()
    cache = JsonDiskCache(tmp_path / "pl_sf_cache.json")
    fetched = fetch_publication_playlists(
        [
            DiscoveredPlaylist("NME", "apple", "pl.nme_gb", storefront="gb"),
            DiscoveredPlaylist("NME2", "apple", "pl.fail", storefront="jp"),
        ],
        cache=cache,
        apple_client=client,  # type: ignore[arg-type]
        offline_only=False,
    )
    assert client.seen_storefronts == ["gb", "jp"]
    assert client.storefront == "us"  # Restored even after exception on `pl.fail`!
    assert fetched["NME::apple::pl.nme_gb"]["track_count"] == 1

    # Promoted-ISRC `"none"` blocklist in `media_overrides.csv` when `canonical_df` has Stage-2 fallback ID
    ov_csv = tmp_path / "media_overrides_promoted.csv"
    ov_csv.write_text(
        "canonical_id,canonical_artist,canonical_title,apple_music_url,youtube_music_id,youtube_video_id,bandcamp_url,soundcloud_url,other_url,genres_override,notes\n"
        "GBUKX2600001,London Act,UK Exclusive,,,none,,,,,Blocklist unofficial YT video on promoted ISRC\n",
        encoding="utf-8",
    )
    canonical_df = pd.DataFrame(
        [
            {
                "source": "NME",
                "rank": 1,
                "original_artist": "London Act",
                "original_title": "UK Exclusive",
                "canonical_id": "OTHER:https://londonact.bandcamp.com/track/uk-exclusive",
                "canonical_artist": "London Act",
                "canonical_title": "UK Exclusive",
            }
        ]
    )
    media_df = pd.DataFrame(
        [
            {
                "canonical_id": "GBUKX2600001",
                "stage2_canonical_id": "OTHER:https://londonact.bandcamp.com/track/uk-exclusive",
                "isrc": "GBUKX2600001",
                "spotify_id": None,
                "apple_track_id": "1999",
                "apple_isrc": "GBUKX2600001",
                "youtube_music_id": "ytmAudio123",
                "youtube_video_id": None,
            }
        ]
    )
    playlists_data = {
        "NME::youtube::PL_NME": {
            "source": "NME",
            "service": "youtube",
            "status": "ok_ytm",
            "tracks": [
                {
                    "position": 1,
                    "video_id": "badUpload11",
                    "artist_str": "London Act",
                    "title": "UK Exclusive",
                    "video_type": "MUSIC_VIDEO_TYPE_OMV",
                }
            ],
        }
    }
    audit = audit_playlists_against_matches(
        playlists_data,
        canonical_df,
        media_df,
        media_overrides_csv=ov_csv,
    )
    summary = audit["summary"].set_index("service")
    assert int(summary.loc["youtube", "blocklisted_skip"]) == 1
    assert audit["recoverable_missing"].empty
