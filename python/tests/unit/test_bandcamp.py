"""Unit tests for Stage 3 automated Bandcamp link hydration (`matching/bandcamp.py`)."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd

from consensus_songs.matching import (
    BandcampCandidate,
    JsonDiskCache,
    MatchQuery,
    RapidFuzzMatchVerifier,
    SystemOneCache,
    SystemOneClient,
    build_bandcamp_search_query,
    extract_bandcamp_candidates_from_search,
    hydrate_bandcamp_for_songs,
    hydrate_stage3_media,
    normalize_bandcamp_candidate_url,
    parse_bandcamp_search_metadata,
    score_bandcamp_candidate,
)
from consensus_songs.matching.bandcamp import build_bandcamp_systemone_payload
from consensus_songs.matching.systemone import compute_payload_cache_key


class _FakeSearchClient:
    provider_name = "serper"

    def __init__(self, responses: dict[str, dict[str, Any]]) -> None:
        self.responses = responses
        self.queries: list[str] = []

    def search(self, query: str) -> dict[str, Any]:
        self.queries.append(query)
        return self.responses.get(query, {"organic": []})

    def close(self) -> None:
        pass


def test_normalize_bandcamp_candidate_url_strict_domain_and_goto_guard() -> None:
    # Direct `/track/` and `/album/` URLs strip query parameters
    assert normalize_bandcamp_candidate_url(
        "https://d4ine.bandcamp.com/track/pqc-2?label=4001461307&tab=music"
    ) == ("https://d4ine.bandcamp.com/track/pqc-2", "d4ine", "track")
    assert normalize_bandcamp_candidate_url(
        "https://atsongs.bandcamp.com/album/autosmile"
    ) == ("https://atsongs.bandcamp.com/album/autosmile", "atsongs", "album")

    # Rejects daily.bandcamp.com, bare bandcamp.com fan profiles, EmbeddedPlayer, /merch, /music, external sites
    assert normalize_bandcamp_candidate_url("https://daily.bandcamp.com/lists/best-jazz") is None
    assert normalize_bandcamp_candidate_url("https://bandcamp.com/camojeep") is None
    assert normalize_bandcamp_candidate_url(
        "https://bandcamp.com/EmbeddedPlayer/size=medium/track=123/"
    ) is None
    assert normalize_bandcamp_candidate_url("https://banrion.bandcamp.com/music") is None
    assert normalize_bandcamp_candidate_url("https://blawan.bandcamp.com/merch") is None
    assert normalize_bandcamp_candidate_url("https://www.google.com/search?q=bandcamp") is None
    assert normalize_bandcamp_candidate_url("https://open.spotify.com/track/123") is None

    # Google `/goto` wrapper: ONLY recovered when `displayedLink` is a complete 3-segment non-truncated Bandcamp URL
    assert normalize_bandcamp_candidate_url(
        "https://www.google.com/goto?url=CAESabc&gsessionid=xyz",
        displayed_link="https://underscores.bandcamp.com › track › the-peace",
    ) == ("https://underscores.bandcamp.com/track/the-peace", "underscores", "track")

    # Truncated `displayedLink` with `...` or `…` or 2 segments is strictly rejected
    assert (
        normalize_bandcamp_candidate_url(
            "https://www.google.com/goto?url=CAESabc&gsessionid=xyz",
            displayed_link="https://fcukers.bandcamp.com › track › if-you-wanna-p...",
        )
        is None
    )
    assert (
        normalize_bandcamp_candidate_url(
            "https://www.google.com/goto?url=CAESabc&gsessionid=xyz",
            displayed_link="https://outofyourheadrecords.bandcamp.com › track",
        )
        is None
    )


def test_build_bandcamp_search_query_collaborations_and_band_names() -> None:
    # Uses `spotify_artist0_name` and strips `(feat. ...)` from title
    q1 = build_bandcamp_search_query(
        "Jump Source, Patrick Holland, Priori, Helena Deland, & Ross Meen",
        "Shattered (feat. Helena Deland & Ross Meen)",
        primary_artist="Jump Source",
    )
    assert q1 == (
        'site:bandcamp.com "Jump Source" "Shattered" '
        "-inurl:EmbeddedPlayer -site:daily.bandcamp.com"
    )

    # Preserves `& The` band names when `primary_artist` is absent
    q2 = build_bandcamp_search_query(
        "Nick Cave & The Bad Seeds",
        "Wild God",
    )
    assert '"Nick Cave & The Bad Seeds"' in q2


def test_parse_bandcamp_search_metadata_variants() -> None:
    # Variant 1: Label pipe format (`Track | Artist | Label - Bandcamp`)
    artist, title, album, year = parse_bandcamp_search_metadata(
        "Antelope | Thakzin | Sondela Recordings - Bandcamp",
        "Antelope by Thakzin, released 13 November 2026. ... Antelope. from Common Ground. by Thakzin.",
        subdomain="sondela-recordings",
        url_kind="track",
    )
    assert artist == "Thakzin"
    assert title == "Antelope"
    assert album == "Common Ground"
    assert year == "2026"

    # Variant 2: Title-only `<title>` tag with artist in snippet (`Liars — Ice Pick, Kalamazoo`)
    artist2, title2, album2, _ = parse_bandcamp_search_metadata(
        "Ice Pick, Kalamazoo",
        "2. Ice Pick, Kalamazoo. from A Ban on Plastic Bag Bans PRE-ORDER. by Liars · Includes unlimited streaming",
        subdomain="liars",
        url_kind="track",
    )
    assert artist2 == "Liars"
    assert title2 == "Ice Pick, Kalamazoo"
    assert album2 == "A Ban on Plastic Bag Bans"

    # Variant 3: `Track - Album | Artist - Bandcamp`
    artist3, title3, _album3, year3 = parse_bandcamp_search_metadata(
        "Sheets (feat. Rainy Miller) - Radical Frame | Actress - Bandcamp",
        "Sheets (feat. Rainy Miller). from Radical Frame. by Actress, released 18 September 2026.",
        subdomain="actress",
        url_kind="track",
    )
    assert artist3 == "Actress"
    assert title3 == "Sheets (feat. Rainy Miller)"
    assert year3 == "2026"


def test_score_bandcamp_candidate_rejects_bootlegs_and_prefers_track_over_album() -> None:
    verifier = RapidFuzzMatchVerifier(accept_threshold=0.96, review_threshold=0.50)

    # Rejects DJ flips, stems, karaoke, and third-party remixes
    q_tinashe = MatchQuery(artist="Tinashe", title="Melatonin", target_year=2026)
    flip_cand = BandcampCandidate(
        url="https://imzeropoint.bandcamp.com/track/tinashe-melatonin-zero-point-flip",
        subdomain="imzeropoint",
        url_kind="track",
        artist_name="Tinashe",
        title="Melatonin (zero point flip)",
        search_title="Tinashe - Melatonin (zero point flip) - Bandcamp",
    )
    sc_flip, rsn_flip, _ = score_bandcamp_candidate(q_tinashe, flip_cand, verifier)
    assert sc_flip < 0.25
    assert "bootleg" in rsn_flip

    remix_cand = BandcampCandidate(
        url="https://chlo333e.bandcamp.com/track/tinashe-melatonin-chlo333e-remix",
        subdomain="chlo333e",
        url_kind="track",
        artist_name="Tinashe, chlo333e",
        title="Melatonin (chlo333e remix)",
        search_title="Tinashe - Melatonin (chlo333e remix) - Bandcamp",
    )
    sc_rmx, rsn_rmx, _ = score_bandcamp_candidate(q_tinashe, remix_cand, verifier)
    assert sc_rmx <= 0.30
    assert "remix" in rsn_rmx

    # Prefers `/track/` over `/album/` and rejects multi-track LPs where Track 1 is different
    q_at = MatchQuery(artist="@", title="Autosmile", target_year=2026)
    cands = extract_bandcamp_candidates_from_search(
        {
            "organic": [
                {
                    "position": 1,
                    "link": "https://atsongs.bandcamp.com/album/autosmile",
                    "title": "Autosmile | @",
                    "snippet": "Autosmile by @, released 16 October 2026 1. Bird 2. Love In The Dark 3. I Know You Are",
                },
                {
                    "position": 2,
                    "link": "https://atsongs.bandcamp.com/track/autosmile",
                    "title": "Autosmile | @",
                    "snippet": "10. Autosmile. from Autosmile. by @ · Includes unlimited streaming",
                },
            ]
        },
        target_title="Autosmile",
    )
    assert len(cands) == 2
    assert cands[0].is_multitrack_album_mismatch is True
    sc_album, _, _ = score_bandcamp_candidate(q_at, cands[0], verifier)
    sc_track, _, _ = score_bandcamp_candidate(q_at, cands[1], verifier)
    assert sc_album < 0.50
    assert sc_track >= 0.98


def test_hydrate_bandcamp_two_tier_and_stage3_integration(tmp_path: Path) -> None:
    wd_cache = JsonDiskCache(tmp_path / "wikidata_bandcamp_cache.json")
    wd_cache.put("spotify_artist:sp_actress", ["actress"])
    wd_cache.put("spotify_artist:sp_thakzin", [])
    wd_cache.put("spotify_artist:sp_borderline", [])

    q_actress = build_bandcamp_search_query(
        "Actress & Rainy Miller",
        "Sheets",
        primary_artist="Actress",
    )
    q_thakzin = build_bandcamp_search_query("Thakzin", "Antelope")
    q_border = build_bandcamp_search_query("Mystery Duo", "Nightfall")

    fake_search = _FakeSearchClient(
        {
            q_actress: {
                "organic": [
                    {
                        "position": 1,
                        "link": "https://actress.bandcamp.com/track/sheets-feat-rainy-miller",
                        "title": "Sheets (feat. Rainy Miller) - Radical Frame | Actress - Bandcamp",
                        "snippet": "Sheets (feat. Rainy Miller) by Actress, released 18 September 2026.",
                    }
                ]
            },
            q_thakzin: {
                "organic": [
                    {
                        "position": 1,
                        "link": "https://sondela-recordings.bandcamp.com/track/antelope",
                        "title": "Antelope | Thakzin | Sondela Recordings - Bandcamp",
                        "snippet": "Antelope by Thakzin, released 13 November 2026.",
                    }
                ]
            },
            q_border: {
                "organic": [
                    {
                        "position": 1,
                        "link": "https://compilations.bandcamp.com/track/nightfall",
                        "title": "Nightfall | M. Duo - Various",
                        "snippet": "Nightfall. by M. Duo · Includes unlimited streaming",
                    }
                ]
            },
        }
    )

    songs = [
        {
            "canonical_id": "cid_actress",
            "canonical_artist": "Actress & Rainy Miller",
            "canonical_title": "Sheets",
            "spotify_artist0_id": "sp_actress",
            "spotify_artist0_name": "Actress",
            "review_text": None,
            "scraped_bandcamp_urls": [],
            "override_bandcamp_url": None,
        },
        {
            "canonical_id": "cid_thakzin",
            "canonical_artist": "Thakzin",
            "canonical_title": "Antelope",
            "spotify_artist0_id": "sp_thakzin",
            "spotify_artist0_name": "Thakzin",
            "review_text": None,
            "scraped_bandcamp_urls": [],
            "override_bandcamp_url": None,
        },
        {
            "canonical_id": "cid_border",
            "canonical_artist": "Mystery Duo",
            "canonical_title": "Nightfall",
            "spotify_artist0_id": "sp_borderline",
            "spotify_artist0_name": "Mystery Duo",
            "review_text": None,
            "scraped_bandcamp_urls": [],
            "override_bandcamp_url": None,
        },
        {
            "canonical_id": "cid_blocked",
            "canonical_artist": "Blocked Artist",
            "canonical_title": "No Bandcamp",
            "spotify_artist0_id": None,
            "spotify_artist0_name": None,
            "review_text": None,
            "scraped_bandcamp_urls": [],
            "override_bandcamp_url": "none",
        },
    ]

    # Pre-populate Jev cache so Tier 1 (same=0.88, exact=0.80) accepts while Tier 2 borderline (same=0.84, exact=0.78) queues for review
    jev_cache = SystemOneCache(tmp_path / "jev_bandcamp_cache.json")
    jev_client = SystemOneClient(cache=jev_cache, api_key="dummy")

    cands_actress = extract_bandcamp_candidates_from_search(
        fake_search.responses[q_actress],
        target_title="Sheets",
        wikidata_subdomains={"actress"},
    )
    pl_actress = build_bandcamp_systemone_payload(
        artist="Actress & Rainy Miller",
        title="Sheets",
        wikidata_subdomains=["actress"],
        review_text=None,
        candidates=cands_actress,
        target_year=2026,
    )
    jev_cache.put(
        compute_payload_cache_key(pl_actress),
        {
            "model": "jev-latest",
            "answers": {
                "best_candidate": {"choice": "cand_1", "probabilities": {"cand_1": 0.90, "none": 0.10}},
                "is_same_song": {"noul": 0.88},
                "is_exact_version": {"noul": 0.80},
            },
        },
    )

    cands_thakzin = extract_bandcamp_candidates_from_search(
        fake_search.responses[q_thakzin],
        target_title="Antelope",
    )
    pl_thakzin = build_bandcamp_systemone_payload(
        artist="Thakzin",
        title="Antelope",
        wikidata_subdomains=[],
        review_text=None,
        candidates=cands_thakzin,
        target_year=2026,
    )
    jev_cache.put(
        compute_payload_cache_key(pl_thakzin),
        {
            "model": "jev-latest",
            "answers": {
                "best_candidate": {"choice": "cand_1", "probabilities": {"cand_1": 0.97, "none": 0.03}},
                "is_same_song": {"noul": 0.96},
                "is_exact_version": {"noul": 0.94},
            },
        },
    )

    cands_border = extract_bandcamp_candidates_from_search(
        fake_search.responses[q_border],
        target_title="Nightfall",
    )
    pl_border = build_bandcamp_systemone_payload(
        artist="Mystery Duo",
        title="Nightfall",
        wikidata_subdomains=[],
        review_text=None,
        candidates=cands_border,
        target_year=2026,
    )
    jev_cache.put(
        compute_payload_cache_key(pl_border),
        {
            "model": "jev-latest",
            "answers": {
                "best_candidate": {"choice": "cand_1", "probabilities": {"cand_1": 0.82, "none": 0.18}},
                "is_same_song": {"noul": 0.84},
                "is_exact_version": {"noul": 0.78},
            },
        },
    )
    jev_cache.save()

    stats: Counter[str] = Counter()
    res = hydrate_bandcamp_for_songs(
        songs,
        search_client=fake_search,
        wikidata_cache=wd_cache,
        search_cache=JsonDiskCache(tmp_path / "bandcamp_search_cache.json"),
        jev_client=jev_client,
        stats=stats,
        target_year=2026,
    )

    # Tier 1 Wikidata match accepts at 0.88 / 0.80
    assert res["cid_actress"].status == "accepted"
    assert res["cid_actress"].bandcamp_url == "https://actress.bandcamp.com/track/sheets-feat-rainy-miller"
    assert res["cid_actress"].bandcamp_check == "search_tier1_wikidata"

    # Tier 2 label match accepts at 0.96 / 0.94
    assert res["cid_thakzin"].status == "accepted"
    assert res["cid_thakzin"].bandcamp_url == "https://sondela-recordings.bandcamp.com/track/antelope"
    assert res["cid_thakzin"].bandcamp_check == "search_tier2_verified"

    # Tier 2 borderline (0.84 < 0.92) routes to `review` instead of auto-accepting
    assert res["cid_border"].status == "review"
    assert res["cid_border"].bandcamp_url is None
    assert res["cid_border"].candidate_url == "https://compilations.bandcamp.com/track/nightfall"

    # `override_bandcamp_url = "none"` skips web search completely
    assert res["cid_blocked"].status == "override"
    assert res["cid_blocked"].bandcamp_url is None
    assert len(fake_search.queries) == 3

    # Verify Stage 3 orchestrator wires accepted links into `media_df` and `review` items into `review_df`
    canonical_df = pd.DataFrame(
        [
            {
                "source": "The Quietus",
                "original_artist": "Thakzin",
                "original_title": "Antelope",
                "canonical_id": "cid_thakzin",
                "canonical_artist": "Thakzin",
                "canonical_title": "Antelope",
                "spotify_artist0_id": "sp_thakzin",
                "spotify_artist0_name": "Thakzin",
                "effective_rank": 12.0,
            },
            {
                "source": "The Quietus",
                "original_artist": "Mystery Duo",
                "original_title": "Nightfall",
                "canonical_id": "cid_border",
                "canonical_artist": "Mystery Duo",
                "canonical_title": "Nightfall",
                "spotify_artist0_id": "sp_borderline",
                "spotify_artist0_name": "Mystery Duo",
                "effective_rank": 40.0,
            },
        ]
    )
    media_df, review_df, _ = hydrate_stage3_media(
        canonical_df,
        caches_dir=tmp_path,
        enable_jev=True,
        offline_only=True,
    )
    by_id = media_df.set_index("canonical_id")
    assert by_id.loc["cid_thakzin", "bandcamp_url"] == "https://sondela-recordings.bandcamp.com/track/antelope"
    assert pd.isna(by_id.loc["cid_border", "bandcamp_url"])
    bc_reviews = review_df[review_df["service"] == "bandcamp"]
    assert len(bc_reviews) == 1
    assert bc_reviews.iloc[0]["candidate_id_or_url"] == "https://compilations.bandcamp.com/track/nightfall"


def test_bandcamp_nan_primary_artist_and_artist0_id(tmp_path: Path) -> None:
    q = build_bandcamp_search_query(
        "Artist A & Artist B",
        "Part 1 + Part 2",
        primary_artist=float("nan"),  # type: ignore[arg-type]
    )
    assert '"Artist A"' in q
    assert '"Part 1 + Part 2"' in q

    wd_cache = JsonDiskCache(tmp_path / "wd_nan.json")
    search_cache = JsonDiskCache(tmp_path / "bc_nan.json")
    stats: Counter[str] = Counter()
    res = hydrate_bandcamp_for_songs(
        [
            {
                "canonical_id": "cid_nan",
                "canonical_artist": "Artist A",
                "canonical_title": "Part 1 + Part 2",
                "spotify_artist0_id": float("nan"),
                "spotify_artist0_name": float("nan"),
                "review_text": float("nan"),
                "scraped_bandcamp_urls": [],
                "override_bandcamp_url": float("nan"),
            }
        ],
        search_client=None,
        wikidata_cache=wd_cache,
        search_cache=search_cache,
        jev_client=None,
        stats=stats,
        offline_only=True,
    )
    assert res["cid_nan"].status == "missing"
    assert res["cid_nan"].bandcamp_url is None
    assert "spotify_artist:nan" not in wd_cache
