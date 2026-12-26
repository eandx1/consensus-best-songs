"""Unit tests for the standalone media link & embeddability auditor (`consensus_songs.link_checker`)."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import pytest

from consensus_songs.link_checker import (
    CSV_FIELDNAMES,
    _extract_html_titles,
    check_year_links,
    evaluate_youtube_probe,
    format_terminal_summary,
    main,
    parse_platforms_arg,
    summarize_link_check_results,
    write_link_check_outputs,
)
from consensus_songs.matching.cache import JsonDiskCache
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
    UrlMedia,
    YouTubeMedia,
)


def _sample_payload() -> DataJson:
    return DataJson(
        year=2025,
        config=AppConfig(
            ranking=RankingConfig(curve_position=25, min_sources=1),
            clusters={
                "tastemakers": ClusterConfig(
                    name="Tastemakers",
                    descriptor="Indie and critical tastemakers.",
                )
            },
            sources={
                "Pitchfork": SourceConfig(
                    url="https://pitchfork.com/features/lists-and-guides/best-songs-2025/",
                    weight=1.0,
                    cluster="tastemakers",
                    type="ranked",
                    song_count=4,
                )
            },
        ),
        songs=[
            # Rank #1: Everything healthy across all platforms (including label-billed Bandcamp account!)
            Song(
                id="US6PQ2500001",
                artist="Horse Lords",
                name="Brain of the Firm",
                list_count=1,
                genres="Experimental Rock",
                sources=[SourceCitation(name="Pitchfork", rank=1)],
                media=SongMedia(
                    spotify=SpotifyMedia(id="1111111111111111111111"),
                    youtube=YouTubeMedia(video_id="vidOk000001", music_id="ytmOk000001"),
                    apple=UrlMedia(url="https://geo.music.apple.com/us/album/brain-of-the-firm/1800?i=1801"),
                    bandcamp=UrlMedia(url="https://northernspyrecs.bandcamp.com/track/brain-of-the-firm"),
                    soundcloud=UrlMedia(url="https://soundcloud.com/horselords/brain-of-the-firm"),
                ),
            ),
            # Rank #2: YouTube video unembeddable BUT YouTube Music fallback works -> `fallback_ok` warning;
            #          Spotify relinked (`linked_from`) -> `relinked` warning with `replacement_id`;
            #          Bandcamp artist renamed subdomain -> `redirected` warning with `replacement_url`.
            Song(
                id="US6PQ2500002",
                artist="Hotline TNT",
                name="Julia's War",
                list_count=1,
                genres="Shoegaze",
                sources=[SourceCitation(name="Pitchfork", rank=2)],
                media=SongMedia(
                    spotify=SpotifyMedia(id="2222222222222222222222"),
                    youtube=YouTubeMedia(video_id="vidNoEmbed2", music_id="ytmOk000002"),
                    apple=UrlMedia(url="https://geo.music.apple.com/us/album/julias-war/1900?i=1901"),
                    bandcamp=UrlMedia(url="https://oldhotlinetnt.bandcamp.com/track/julias-war"),
                ),
            ),
            # Rank #3: Both YouTube IDs dead/unembeddable -> `player_broken` error;
            #          Spotify `is_playable=False` -> `unplayable` error;
            #          Apple Music track removed -> `dead` error;
            #          Bandcamp deleted track silently redirected to artist `/music` index -> `dead` error.
            Song(
                id="US6PQ2500003",
                artist="Ghost Act",
                name="Vanished Single",
                list_count=1,
                genres="Indie Pop",
                sources=[SourceCitation(name="Pitchfork", rank=3)],
                media=SongMedia(
                    spotify=SpotifyMedia(id="3333333333333333333333"),
                    youtube=YouTubeMedia(video_id="vidDead0003", music_id="ytmNoEmbed3"),
                    apple=UrlMedia(url="https://geo.music.apple.com/us/album/vanished/2000?i=2001"),
                    bandcamp=UrlMedia(url="https://ghostact.bandcamp.com/track/vanished-single"),
                ),
            ),
            # Rank #4: Spotify removed (`None`) -> `dead`; SoundCloud `404` -> `dead`;
            #          Bandcamp points to wrong unrelated song -> `metadata_drift`; `other` link OK.
            Song(
                id="OTHER:https://discogs.com/release/999",
                artist="Ulo S.",
                name="Visitors From The Low End",
                list_count=1,
                genres="Dub Techno",
                sources=[SourceCitation(name="Pitchfork", rank=4)],
                media=SongMedia(
                    spotify=SpotifyMedia(id="4444444444444444444444"),
                    bandcamp=UrlMedia(url="https://wronglabel.bandcamp.com/track/totally-different-podcast"),
                    soundcloud=UrlMedia(url="https://soundcloud.com/ulos/deleted-dubplate"),
                    other=UrlMedia(url="https://www.discogs.com/release/999-Ulo-S-Visitors"),
                ),
            ),
        ],
    )


class _FakeSpotifyClient:
    def __init__(self) -> None:
        self.calls: list[tuple[list[str], str]] = []

    def tracks(self, ids: list[str], market: str = "US") -> dict[str, Any]:
        self.calls.append((list(ids), market))
        by_req: dict[str, dict[str, Any] | None] = {
            "1111111111111111111111": {
                "id": "1111111111111111111111",
                "name": "Brain of the Firm",
                "artists": [{"name": "Horse Lords"}],
                "is_playable": True,
                "external_ids": {"isrc": "US6PQ2500001"},
            },
            # Relinked single -> album track ID
            "2222222222222222222222": {
                "id": "2222222222222222299999",
                "linked_from": {"id": "2222222222222222222222"},
                "name": "Julia's War",
                "artists": [{"name": "Hotline TNT"}],
                "is_playable": True,
                "external_ids": {"isrc": "US6PQ2500002"},
            },
            # Unplayable in US
            "3333333333333333333333": {
                "id": "3333333333333333333333",
                "name": "Vanished Single",
                "artists": [{"name": "Ghost Act"}],
                "is_playable": False,
                "external_ids": {"isrc": "US6PQ2500003"},
            },
            # Completely removed
            "4444444444444444444444": None,
        }
        return {"tracks": [by_req.get(i) for i in ids]}


class _FakeAppleClient:
    def __init__(self) -> None:
        self.storefront = "us"
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def _get_json(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((f"{self.storefront}/{path}", dict(params)))
        catalog = {
            "1801": {
                "id": "1801",
                "attributes": {
                    "name": "Brain of the Firm",
                    "artistName": "Horse Lords",
                    "isrc": "US6PQ2500001",
                    "url": "https://music.apple.com/us/album/brain-of-the-firm/1800?i=1801",
                },
            },
            "1901": {
                "id": "1901",
                "attributes": {
                    "name": "Julia's War",
                    "artistName": "Hotline TNT",
                    "isrc": "US6PQ2500002",
                    "url": "https://music.apple.com/us/album/julias-war-remastered-slug/1900?i=1901",
                },
            },
            # 2001 intentionally omitted -> delisted / dead
        }
        req_ids = [s.strip() for s in str(params.get("ids") or "").split(",") if s.strip()]
        return {"data": [catalog[i] for i in req_ids if i in catalog]}

    def close(self) -> None:
        pass


class _FakeYTFetcher:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def get_video_details(self, video_id: str, *, check_oembed: bool = True) -> dict[str, Any]:
        self.calls.append(video_id)
        fixtures: dict[str, dict[str, Any]] = {
            "vidOk000001": {
                "video_id": "vidOk000001",
                "title": "Horse Lords - Brain of the Firm (Official Video)",
                "author": "Horse Lords",
                "playability_status": "OK",
                "playable_in_embed": True,
                "oembed_status": 200,
                "oembed_title": "Horse Lords - Brain of the Firm (Official Video)",
                "oembed_author": "Horse Lords",
            },
            "ytmOk000001": {
                "video_id": "ytmOk000001",
                "title": "Brain of the Firm",
                "author": "Horse Lords - Topic",
                "playability_status": "OK",
                "playable_in_embed": True,
                "oembed_status": 200,
                "oembed_title": "Brain of the Firm",
                "oembed_author": "Horse Lords - Topic",
            },
            "vidNoEmbed2": {
                "video_id": "vidNoEmbed2",
                "title": "Hotline TNT - Julia's War",
                "author": "Third Man Records",
                "playability_status": "OK",
                "playable_in_embed": False,
                "oembed_status": 401,
                "oembed_title": None,
                "oembed_author": None,
            },
            "ytmOk000002": {
                "video_id": "ytmOk000002",
                "title": "Julia's War",
                "author": "Hotline TNT - Topic",
                "playability_status": "OK",
                "playable_in_embed": True,
                "oembed_status": 200,
                "oembed_title": "Julia's War",
                "oembed_author": "Hotline TNT - Topic",
            },
            "vidDead0003": {
                "video_id": "vidDead0003",
                "title": None,
                "author": None,
                "playability_status": "ERROR",
                "playability_reason": "Video unavailable",
                "playable_in_embed": False,
                "oembed_status": 404,
            },
            "ytmNoEmbed3": {
                "video_id": "ytmNoEmbed3",
                "title": "Vanished Single",
                "author": "Ghost Act",
                "playability_status": "UNPLAYABLE",
                "playability_reason": "Playback on other websites has been disabled by the video owner",
                "playable_in_embed": False,
                "oembed_status": 401,
            },
        }
        return fixtures[video_id]


class _FakeHttpProber:
    def __init__(self) -> None:
        self.url_calls: list[str] = []
        self.sc_calls: list[str] = []

    def probe_url(self, url: str) -> dict[str, Any]:
        self.url_calls.append(url)
        fixtures: dict[str, dict[str, Any]] = {
            # Label-billed Bandcamp page: `by Northern Spy Records`, song title matches -> OK!
            "https://northernspyrecs.bandcamp.com/track/brain-of-the-firm": {
                "ok_transport": True,
                "http_status": 200,
                "final_url": "https://northernspyrecs.bandcamp.com/track/brain-of-the-firm",
                "og_title": "Brain of the Firm, by Northern Spy Records",
                "html_title": "Brain of the Firm | Northern Spy Records",
                "error": None,
            },
            # Subdomain 301 redirect to new Bandcamp handle -> `redirected` with `replacement_url`
            "https://oldhotlinetnt.bandcamp.com/track/julias-war": {
                "ok_transport": True,
                "http_status": 200,
                "final_url": "https://hotlinetnt.bandcamp.com/track/julias-war/",
                "og_title": "Julia's War, by Hotline TNT",
                "html_title": "Julia's War | Hotline TNT",
                "error": None,
            },
            # Deleted Bandcamp track silently 302-redirecting to `/music` discography root -> `dead`
            "https://ghostact.bandcamp.com/track/vanished-single": {
                "ok_transport": True,
                "http_status": 200,
                "final_url": "https://ghostact.bandcamp.com/music",
                "og_title": "Music | Ghost Act",
                "html_title": "Music | Ghost Act",
                "error": None,
            },
            # Unrelated page title -> `metadata_drift`
            "https://wronglabel.bandcamp.com/track/totally-different-podcast": {
                "ok_transport": True,
                "http_status": 200,
                "final_url": "https://wronglabel.bandcamp.com/track/totally-different-podcast",
                "og_title": "Episode 42 Ambient Mix, by Random DJ",
                "html_title": "Episode 42 Ambient Mix | Random DJ",
                "error": None,
            },
            # Generic `other` Discogs page -> OK
            "https://www.discogs.com/release/999-Ulo-S-Visitors": {
                "ok_transport": True,
                "http_status": 200,
                "final_url": "https://www.discogs.com/release/999-Ulo-S-Visitors",
                "og_title": "Discogs Catalog Page",
                "html_title": "Discogs Catalog Page",
                "error": None,
            },
        }
        return fixtures[url]

    def probe_soundcloud(self, url: str) -> dict[str, Any]:
        self.sc_calls.append(url)
        if "deleted-dubplate" in url:
            return {
                "ok_transport": True,
                "http_status": 404,
                "final_url": url,
                "live_artist": None,
                "live_title": None,
                "error": None,
            }
        return {
            "ok_transport": True,
            "http_status": 200,
            "final_url": url,
            "live_artist": "Horse Lords",
            "live_title": "Brain of the Firm",
            "error": None,
        }


def test_parse_platforms_arg() -> None:
    assert parse_platforms_arg(None) == (
        "youtube_video",
        "youtube_music",
        "spotify",
        "apple_music",
        "bandcamp",
        "soundcloud",
        "other",
    )
    assert parse_platforms_arg("youtube, apple, bc") == (
        "youtube_video",
        "youtube_music",
        "apple_music",
        "bandcamp",
    )
    with pytest.raises(ValueError, match="Unknown platform"):
        parse_platforms_arg("spotify,myspace")


def test_check_year_links_statuses_cache_and_structured_outputs(tmp_path: Path) -> None:
    payload = _sample_payload()
    sp = _FakeSpotifyClient()
    am = _FakeAppleClient()
    yt = _FakeYTFetcher()
    web = _FakeHttpProber()
    probe_cache = JsonDiskCache(tmp_path / "probe_cache.json")

    results = check_year_links(
        payload,
        sp_client=sp,  # type: ignore[arg-type]
        apple_client=am,  # type: ignore[arg-type]
        yt_fetcher=yt,  # type: ignore[arg-type]
        http_prober=web,  # type: ignore[arg-type]
        probe_cache=probe_cache,
        max_yt_workers=2,
        max_web_workers=2,
    )

    by_key = {(r.rank, r.platform): r for r in results}

    # Song #1: all 6 platforms healthy (including label-billed Bandcamp page)
    for plat in ("youtube_video", "youtube_music", "spotify", "apple_music", "bandcamp", "soundcloud"):
        assert by_key[(1, plat)].status == "ok"
        assert by_key[(1, plat)].severity == "ok"

    # Song #2: YouTube video unembeddable but music fallback works -> downgraded to warning + `fallback_ok`
    yt2_v = by_key[(2, "youtube_video")]
    assert yt2_v.status == "unembeddable"
    assert yt2_v.severity == "warning"
    assert yt2_v.player_impact == "fallback_ok"
    assert "ytmOk000002" in yt2_v.notes
    assert by_key[(2, "youtube_music")].status == "ok"

    # Song #2: Spotify relinked -> `relinked` with replacement_id & replacement_url
    sp2 = by_key[(2, "spotify")]
    assert sp2.status == "relinked"
    assert sp2.severity == "warning"
    assert sp2.override_column == "spotify_id"
    assert sp2.replacement_id == "2222222222222222299999"
    assert sp2.replacement_url == "https://open.spotify.com/track/2222222222222222299999"

    # Song #2: Bandcamp subdomain 301 redirect -> `redirected` with clean replacement_url
    bc2 = by_key[(2, "bandcamp")]
    assert bc2.status == "redirected"
    assert bc2.severity == "warning"
    assert bc2.override_column == "bandcamp_url"
    assert bc2.replacement_url == "https://hotlinetnt.bandcamp.com/track/julias-war"

    # Song #3: Both YouTube IDs broken -> `player_broken` errors
    yt3_v = by_key[(3, "youtube_video")]
    yt3_m = by_key[(3, "youtube_music")]
    assert yt3_v.status == "dead"
    assert yt3_v.severity == "error"
    assert yt3_v.player_impact == "player_broken"
    assert yt3_m.status == "unembeddable"
    assert yt3_m.severity == "error"
    assert yt3_m.player_impact == "player_broken"

    # Song #3: Spotify unplayable, Apple dead, Bandcamp silent redirect to `/music` -> dead
    assert by_key[(3, "spotify")].status == "unplayable"
    assert by_key[(3, "spotify")].severity == "error"
    assert by_key[(3, "apple_music")].status == "dead"
    assert by_key[(3, "apple_music")].severity == "error"
    assert by_key[(3, "bandcamp")].status == "dead"
    assert by_key[(3, "bandcamp")].severity == "error"
    assert "redirected_to_non_release_page" in by_key[(3, "bandcamp")].notes

    # Song #4: Spotify dead, Bandcamp metadata_drift, SoundCloud 404 dead, `other` Discogs OK
    assert by_key[(4, "spotify")].status == "dead"
    assert by_key[(4, "bandcamp")].status == "metadata_drift"
    assert by_key[(4, "bandcamp")].severity == "warning"
    assert by_key[(4, "soundcloud")].status == "dead"
    assert by_key[(4, "other")].status == "ok"

    # Re-running against warm probe_cache makes ZERO new live API/HTTP calls!
    sp_calls_before = len(sp.calls)
    am_calls_before = len(am.calls)
    yt_calls_before = len(yt.calls)
    web_calls_before = len(web.url_calls) + len(web.sc_calls)

    cached_results = check_year_links(
        payload,
        sp_client=sp,  # type: ignore[arg-type]
        apple_client=am,  # type: ignore[arg-type]
        yt_fetcher=yt,  # type: ignore[arg-type]
        http_prober=web,  # type: ignore[arg-type]
        probe_cache=probe_cache,
    )
    assert [r.to_dict() for r in cached_results] == [r.to_dict() for r in results]
    assert len(sp.calls) == sp_calls_before
    assert len(am.calls) == am_calls_before
    assert len(yt.calls) == yt_calls_before
    assert len(web.url_calls) + len(web.sc_calls) == web_calls_before

    # Verify structured JSON & CSV export + terminal summary formatting
    report = summarize_link_check_results(
        results,
        year=2025,
        song_count=len(payload.songs),
        platforms=parse_platforms_arg("all"),
    )
    assert report["summary"]["total_checked"] == 20
    assert report["summary"]["ok"] == 9
    assert report["summary"]["errors"] == 7
    assert report["summary"]["warnings"] == 4
    assert report["summary"]["youtube_player_broken_songs"] == 1
    assert "all_results" not in report

    csv_path = tmp_path / "out" / "link_check_issues.csv"
    json_path = tmp_path / "out" / "link_check_report.json"
    write_link_check_outputs(
        results,
        report,
        csv_path=csv_path,
        json_path=json_path,
        include_ok_in_csv=False,
    )

    loaded_json = json.loads(json_path.read_text(encoding="utf-8"))
    assert len(loaded_json["issues"]) == 11
    # Errors sort ahead of warnings, ordered by Consensus rank ascending
    assert loaded_json["issues"][0]["severity"] == "error"
    assert loaded_json["issues"][0]["rank"] == 3

    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        csv_rows = list(csv.DictReader(fh))
    assert tuple(csv_rows[0].keys()) == CSV_FIELDNAMES
    assert len(csv_rows) == 11

    summary_text = format_terminal_summary(report, csv_path=csv_path, json_path=json_path)
    assert "Player-broken songs: 1" in summary_text
    assert "2222222222222222299999" in summary_text


def test_cli_main_without_credentials_and_fail_on_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify CLI `main()` writes structured outputs, handles missing credentials cleanly, and honors `--fail-on-error`."""
    monkeypatch.delenv("SPOTIPY_CLIENT_ID", raising=False)
    monkeypatch.delenv("SPOTIPY_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("APPLE_MUSIC_KEY_ID", raising=False)
    monkeypatch.delenv("APPLE_MUSIC_TEAM_ID", raising=False)
    monkeypatch.delenv("APPLE_MUSIC_AUTH_KEY", raising=False)

    repo_root = tmp_path / "repo"
    (repo_root / "site" / "data" / "2025").mkdir(parents=True)
    (repo_root / "years" / "2025" / "caches").mkdir(parents=True)

    (repo_root / "site" / "data" / "years.json").write_text(
        json.dumps(
            [
                {
                    "year": 2025,
                    "default": True,
                    "label": "2025",
                    "data_path": "/data/2025/data.json",
                }
            ]
        ),
        encoding="utf-8",
    )
    payload = _sample_payload()
    (repo_root / "site" / "data" / "2025" / "data.json").write_text(
        json.dumps(payload.model_dump(exclude_none=True)),
        encoding="utf-8",
    )

    # Pre-seed probe_cache so CLI runs 100% offline inside sandboxed pytest!
    probe_cache = JsonDiskCache(repo_root / "years" / "2025" / "caches" / "link_check_probe_cache.json")
    now_ts = 4_000_000_000.0  # far future so entries stay fresh
    probe_cache.put(
        "web:https://northernspyrecs.bandcamp.com/track/brain-of-the-firm",
        {
            "_checked_at": now_ts,
            "payload": {
                "ok_transport": True,
                "http_status": 200,
                "final_url": "https://northernspyrecs.bandcamp.com/track/brain-of-the-firm",
                "og_title": "Brain of the Firm, by Horse Lords",
                "html_title": "Brain of the Firm | Horse Lords",
                "error": None,
            },
        },
    )
    probe_cache.put(
        "web:https://oldhotlinetnt.bandcamp.com/track/julias-war",
        {
            "_checked_at": now_ts,
            "payload": {
                "ok_transport": True,
                "http_status": 404,
                "final_url": "https://oldhotlinetnt.bandcamp.com/track/julias-war",
                "og_title": None,
                "html_title": None,
                "error": None,
            },
        },
    )
    probe_cache.save()

    exit_code = main(
        [
            "--repo-root",
            str(repo_root),
            "--year",
            "2025",
            "--top",
            "2",
            "--platforms",
            "spotify,bandcamp",
            "--fail-on-error",
        ]
    )
    assert exit_code == 1

    json_out = repo_root / "years" / "2025" / "caches" / "link_check_report.json"
    csv_out = repo_root / "years" / "2025" / "caches" / "link_check_issues.csv"
    assert json_out.exists()
    assert csv_out.exists()

    rep = json.loads(json_out.read_text(encoding="utf-8"))
    assert rep["summary"]["errors"] == 1  # rank #2 Bandcamp 404
    assert rep["summary"]["info"] == 2  # 2 Spotify tracks skipped_no_credentials


def test_og_title_apostrophe_and_transient_youtube_error_probe() -> None:
    og1, t1 = _extract_html_titles(
        '<html><head><meta property="og:title" content="I\'ll Change for You, by Mitski">'
        "<title>I'll Change for You | Mitski</title></head></html>"
    )
    assert og1 == "I'll Change for You, by Mitski"
    assert t1 == "I'll Change for You | Mitski"

    og2, _ = _extract_html_titles(
        "<meta content='Track \"A\", by Artist' name='og:title'>"
    )
    assert og2 == 'Track "A", by Artist'

    song = _sample_payload().songs[0]

    # Transient `ytmusicapi.get_song` failure with live `oembed_status=200` must be `check_error` warning, NOT `dead`
    res_live = evaluate_youtube_probe(
        year=2026,
        rank=1,
        song=song,
        platform="youtube_video",
        video_id="vidOk000001",
        details={
            "playability_status": "ERROR:KeyError",
            "oembed_status": 200,
            "oembed_title": "Horse Lords - Brain of the Firm",
            "oembed_author": "Horse Lords",
        },
    )
    assert res_live.status == "check_error"
    assert res_live.severity == "warning"

    # Definitive `oembed_status=404` or `401` still classifies as `dead` / `unembeddable`
    res_404 = evaluate_youtube_probe(
        year=2026,
        rank=1,
        song=song,
        platform="youtube_video",
        video_id="vidDead0001",
        details={"playability_status": "ERROR:KeyError", "oembed_status": 404},
    )
    assert res_404.status == "dead"
    assert res_404.severity == "error"

    res_401 = evaluate_youtube_probe(
        year=2026,
        rank=1,
        song=song,
        platform="youtube_video",
        video_id="vidNoEmb001",
        details={"playability_status": "ERROR:KeyError", "oembed_status": 401},
    )
    assert res_401.status == "unembeddable"
    assert res_401.severity == "error"
