"""2026 publication roster, scrape manifest, cluster metadata, and source weights."""

from __future__ import annotations

WEBSITES: list[dict[str, str]] = [
    {
        "url": "https://apnews.com/article/best-songs-2026-621e07e5eec5f7a1ffa6299521e35e62",
        "filename": "20261130_ap_best_2026.html",
        "source": "Associated Press",
    },
    {
        "url": "https://www.billboard.com/lists/best-songs-2026/",
        "filename": "billboard_staff_100.html",
        "source": "Billboard (Staff Picks)",
    },
    {
        "url": "https://www.buzzfeed.com/mjs538/the-50-best-songs-of-2026",
        "filename": "buzzfeed_50.html",
        "source": "Buzzfeed",
    },
    {
        "url": "https://www.complex.com/music/a/dimassanfiorenzo/best-songs-2026",
        "filename": "20261211_complex_50.html",
        "source": "Complex",
    },
    {
        "url": "https://consequence.net/list/200-best-songs-of-2026-annual-report/",
        "filename": "20261208_consequence_200.html",
        "source": "Consequence",
    },
    {
        "url": "https://crackmagazine.net/article/list-article/best-tracks-2026/",
        "filename": "crack_25.html",
        "source": "Crack Magazine",
    },
    {
        "url": "https://www.dazeddigital.com/music/article/71422/1/the-20-best-tracks-of-2026-ranked-tinashe-melatonin-fakemink-adela-madonna",
        "filename": "20261206_dazed_20.html",
        "source": "Dazed",
    },
    {
        "url": "https://www.elle.com/culture/music/a74479976/best-new-songs-2026/",
        "filename": "20261210_elle_50.html",
        "source": "ELLE",
    },
    {
        "url": "https://ew.com/the-10-best-songs-of-2026-12290936",
        "filename": "20261203_ew_best10.html",
        "source": "Entertainment Weekly",
    },
    {
        "url": "https://exclaim.ca/music/article/exclaim-s-20-best-songs-of-2026",
        "filename": "exclaim_20.html",
        "source": "Exclaim!",
    },
    {
        "url": "https://www.gorillavsbear.net/gorilla-vs-bears-songs-of-2026/",
        "filename": "20261206_gorilla_vs_bear.html",
        "source": "Gorilla vs. Bear",
    },
    {
        "url": "https://holler.country/lists/essentials/the-best-country-songs-of-2026/",
        "filename": "holler.html",
        "source": "Holler",
    },
    {
        "url": "https://www.hotnewhiphop.com/1017919-top-40-best-rap-songs-2026",
        "filename": "20261212_hotnewhiphop_best_40_rap.html",
        "source": "HotNewHipHop",
    },
    {
        "url": "https://www.latimes.com/entertainment-arts/music/list/best-songs-of-2026",
        "filename": "20261206_latimes_20.html",
        "source": "LA Times",
    },
    {
        "url": "https://www.nytimes.com/2026/12/14/arts/music/best-pop-songs.html",
        "filename": "20261214_nytimes_2_lists.html",
        "source": "New York Times (Jon Caramanica)",
    },
    {
        "url": "https://www.nytimes.com/2026/12/14/arts/music/best-pop-songs.html",
        "filename": "20261214_nytimes_2_lists.html",
        "source": "New York Times (Lindsay Zoladz)",
    },
    {
        "url": "https://www.nme.com/lists/end-of-year/best-songs-2026-3978405",
        "filename": "20261214_nme_50_ranked.html",
        "source": "NME",
    },
    {
        "url": "https://www.npr.org/2026/12/08/nx-s1-6060298/npr-music-50-best-songs-2026",
        "filename": "npr_50.html",
        "source": "NPR",
    },
    {
        "url": "https://www.pastemagazine.com/music/soty/the-50-best-songs-of-2026",
        "filename": "20261206_paste_best_50.html",
        "source": "Paste",
    },
    {
        "url": "https://pitchfork.com/story/best-songs-2026/",
        "filename": "20261130_pitchfork_2026.html",
        "source": "Pitchfork",
    },
    {
        "url": "https://www.powmag.net/p/the-50-best-rap-singles-of-2026",
        "filename": "20261222_pow_best_50_rap_singles.html",
        "source": "POW Magazine",
    },
    {
        "url": "https://ra.co/features/4533",
        "filename": "resident_advisor.html",
        "source": "Resident Advisor",
    },
    # Rolling Stone is split across two saved HTML files due to a mid-list "Load More" URL switch:
    # part1 covers ranks 100-51 (and holds the canonical root list URL); part2 covers ranks 50-1.
    {
        "url": "https://www.rollingstone.com/music/music-lists/best-songs-of-2026-1235657548/",
        "filename": "20261203_rolling_stone_part1.html",
        "source": "Rolling Stone",
    },
    {
        "url": "https://www.rollingstone.com/music/music-lists/best-songs-of-2026-1235657548/taylor-swift-i-knew-it-i-knew-you-1235657798/",
        "filename": "20261203_rolling_stone_part2.html",
        "source": "Rolling Stone",
    },
    {
        "url": "https://blog.roughtrade.com/the-best-songs-of-2026/",
        "filename": "20261206_rough_trade.html",
        "source": "Rough Trade",
    },
    {
        "url": "https://www.slantmagazine.com/music/the-50-best-songs-of-2026/",
        "filename": "20261203_slant_50.html",
        "source": "Slant",
    },
    {
        "url": "https://newsroom.spotify.com/2026-12-09/best-songs-of-the-year/",
        "filename": "spotify_editors_100.html",
        "source": "Spotify (Editors' Picks)",
    },
    {
        "url": "https://stereogum.com/2523504/the-50-best-songs-of-2026/lists/year-in-review/2026-in-review",
        "filename": "20261203_stereogum_best_songs.html",
        "source": "Stereogum",
    },
    {
        "url": "https://www.thefader.com/2026/12/07/the-50-best-songs-2026",
        "filename": "fader_50.html",
        "source": "The FADER",
    },
    {
        "url": "https://www.theguardian.com/music/ng-interactive/2026/dec/02/the-20-best-songs-of-2026",
        "filename": "20261203_guardian_best20.html",
        "source": "The Guardian",
    },
    {
        "url": "https://www.the-independent.com/arts-entertainment/music/features/songs-of-the-year-2026-slayyyter-tinashe-b3103063.html",
        "filename": "20261217_the_independent_best_10.html",
        "source": "The Independent",
    },
    # The Quietus is paginated across 5 pages (100-81 .. 20-1); page 1 is listed first so
    # canonical article URL resolves to the root list URL.
    {
        "url": "https://thequietus.com/tq-charts/tracks-of-the-year/the-quietus-tracks-of-the-year-2026/",
        "filename": "20261221_quietus_100_to_81.html",
        "source": "The Quietus",
    },
    {
        "url": "https://thequietus.com/tq-charts/tracks-of-the-year/the-quietus-tracks-of-the-year-2026/2/",
        "filename": "20261221_quietus_80_to_61.html",
        "source": "The Quietus",
    },
    {
        "url": "https://thequietus.com/tq-charts/tracks-of-the-year/the-quietus-tracks-of-the-year-2026/3/",
        "filename": "20261221_quietus_60_to_41.html",
        "source": "The Quietus",
    },
    {
        "url": "https://thequietus.com/tq-charts/tracks-of-the-year/the-quietus-tracks-of-the-year-2026/4/",
        "filename": "20261221_quietus_40_to_21.html",
        "source": "The Quietus",
    },
    {
        "url": "https://thequietus.com/tq-charts/tracks-of-the-year/the-quietus-tracks-of-the-year-2026/5/",
        "filename": "20261221_quietus_20_to_1.html",
        "source": "The Quietus",
    },
    {
        "url": "https://www.timeout.com/music/best-songs-of-2026",
        "filename": "20261206_timeout_best.html",
        "source": "Time Out",
    },
    {
        "url": "https://www.treblezine.com/the-100-best-songs-of-2026/",
        "filename": "20261206_treble_100.html",
        "source": "Treble",
    },
    {
        "url": "https://variety.com/lists/best-songs-of-2026/",
        "filename": "20261217_variety_best_70.html",
        "source": "Variety",
    },
    {
        "url": "https://www.vulture.com/article/the-best-songs-of-2026.html",
        "filename": "20261210_vulture_10.html",
        "source": "Vulture",
    },
    # --- Pending 2026 publications (uncomment and populate as scrapes arrive) ---
    # {"url": "", "filename": "", "source": "Time"},
]


UNRANKED_SOURCES: frozenset[str] = frozenset(
    {
        "Associated Press",
        "ELLE",
        "Rough Trade",
        "The Independent",
        "Variety",
    }
)

SHADOW_RANKS: dict[str, float] = {
    "Associated Press": (1 + 10) / 2.0,
    "ELLE": (1 + 50) / 2.0,
    "Rough Trade": (1 + 60) / 2.0,
    "The Independent": (1 + 10) / 2.0,
    "Variety": (1 + 72) / 2.0,
    # The Guardian ranks 20 primary tracks (1..20) and bundles 7 additional Top-20 tracks by
    # repeat artists without individual rank numbers; those 7 citations use a back-half shadow rank.
    "The Guardian": (11 + 20) / 2.0,
}


CLUSTER_METADATA: dict[str, dict[str, str]] = {
    "Critical Authority": {
        "name": "Critical Authority",
        "descriptor": "Essential critical voices from major institutions known for depth, rigorous standards, and long-standing industry trust.",
    },
    "Tastemakers": {
        "name": "Tastemakers",
        "descriptor": "Digital trendsetters and established indie mainstays driving the current musical conversation.",
    },
    "Specialists": {
        "name": "Specialists",
        "descriptor": "Niche expert curators focused on deep cuts, avant-garde discoveries, and specific genre depth.",
    },
    "Mainstream": {
        "name": "Mainstream",
        "descriptor": "High-frequency media outlets and lifestyle sources tracking mass cultural appeal and global broadcasting trends.",
    },
}


SOURCES: dict[str, dict[str, object]] = {
    # --- Critical Authority ---
    "LA Times": {
        "suffix": "_latimes",
        "weight": 0.9,
        "cluster": "Critical Authority",
        "expected_count": 20,
    },
    "New York Times (Jon Caramanica)": {
        "suffix": "_nyt_caramanica",
        "weight": 1.0,
        "short_name": "NYT (Caramanica)",
        "cluster": "Critical Authority",
        "expected_count": 10,
    },
    "New York Times (Lindsay Zoladz)": {
        "suffix": "_nyt_zoladz",
        "weight": 1.0,
        "short_name": "NYT (Zoladz)",
        "cluster": "Critical Authority",
        "expected_count": 10,
    },
    "NPR": {
        "suffix": "_npr",
        "weight": 1.0,
        "cluster": "Critical Authority",
        "expected_count": 50,
    },
    "Rolling Stone": {
        "suffix": "_rs",
        "weight": 1.0,
        "cluster": "Critical Authority",
        "expected_count": 100,
    },
    "The Guardian": {
        "suffix": "_guardian",
        "weight": 0.9,
        "short_name": "Guardian",
        "cluster": "Critical Authority",
        "expected_count": 20,
    },
    "Vulture": {
        "suffix": "_vulture",
        "weight": 0.9,
        "cluster": "Critical Authority",
        "expected_count": 10,
    },
    # --- Tastemakers ---
    "Complex": {
        "suffix": "_complex",
        "weight": 0.7,
        "cluster": "Tastemakers",
        "expected_count": 50,
    },
    "Consequence": {
        "suffix": "_consequence",
        "weight": 0.65,
        "cluster": "Tastemakers",
        "expected_count": 200,
    },
    "Dazed": {
        "suffix": "_dazed",
        "weight": 0.5,
        "cluster": "Tastemakers",
        "expected_count": 20,
    },
    "Exclaim!": {
        "suffix": "_exclaim",
        "weight": 0.55,
        "cluster": "Tastemakers",
        "expected_count": 20,
    },
    "Gorilla vs. Bear": {
        "suffix": "_gvsb",
        "weight": 0.65,
        "short_name": "GvsB",
        "cluster": "Tastemakers",
        "expected_count": 40,
    },
    "NME": {
        "suffix": "_nme",
        "weight": 0.65,
        "cluster": "Tastemakers",
        "expected_count": 50,
    },
    "Paste": {
        "suffix": "_paste",
        "weight": 0.55,
        "cluster": "Tastemakers",
        "expected_count": 50,
    },
    "Pitchfork": {
        "suffix": "_pitchfork",
        "weight": 1.0,
        "cluster": "Tastemakers",
        "expected_count": 100,
    },
    "Slant": {
        "suffix": "_slant",
        "weight": 0.55,
        "cluster": "Tastemakers",
        "expected_count": 50,
    },
    "Stereogum": {
        "suffix": "_stereogum",
        "weight": 0.65,
        "cluster": "Tastemakers",
        "expected_count": 50,
    },
    "The FADER": {
        "suffix": "_fader",
        "weight": 0.7,
        "short_name": "FADER",
        "cluster": "Tastemakers",
        "expected_count": 50,
    },
    "Treble": {
        "suffix": "_treble",
        "weight": 0.5,
        "cluster": "Tastemakers",
        "expected_count": 100,
    },
    # --- Specialists ---
    "Crack Magazine": {
        "suffix": "_crack",
        "weight": 0.6,
        "short_name": "Crack",
        "cluster": "Specialists",
        "expected_count": 25,
    },
    "Holler": {
        "suffix": "_holler",
        "weight": 0.7,
        "cluster": "Specialists",
        "expected_count": 25,
    },
    "HotNewHipHop": {
        "suffix": "_hnhh",
        "weight": 0.7,
        "short_name": "HNHH",
        "cluster": "Specialists",
        "expected_count": 40,
    },
    "POW Magazine": {
        "suffix": "_pow",
        "weight": 0.7,
        "short_name": "POW",
        "cluster": "Specialists",
        "expected_count": 50,
    },
    "Resident Advisor": {
        "suffix": "_ra",
        "weight": 0.7,
        "short_name": "RA",
        "cluster": "Specialists",
        "expected_count": 50,
    },
    "Rough Trade": {
        "suffix": "_rough_trade",
        "weight": 0.5,
        "cluster": "Specialists",
        "expected_count": 60,
    },
    "The Quietus": {
        "suffix": "_quietus",
        "weight": 0.6,
        "short_name": "Quietus",
        "cluster": "Specialists",
        "expected_count": 100,
    },
    # --- Mainstream ---
    "Associated Press": {
        "suffix": "_ap",
        "weight": 0.6,
        "short_name": "AP",
        "cluster": "Mainstream",
        "expected_count": 10,
    },
    "Billboard (Staff Picks)": {
        "suffix": "_billboard",
        "weight": 0.7,
        "short_name": "Billboard Staff",
        "cluster": "Mainstream",
        "expected_count": 100,
    },
    "Buzzfeed": {
        "suffix": "_buzzfeed",
        "weight": 0.5,
        "cluster": "Mainstream",
        "expected_count": 50,
    },
    "ELLE": {
        "suffix": "_elle",
        "weight": 0.5,
        "cluster": "Mainstream",
        "expected_count": 50,
    },
    "Entertainment Weekly": {
        "suffix": "_ew",
        "weight": 0.5,
        "short_name": "EW",
        "cluster": "Mainstream",
        "expected_count": 10,
    },
    "Spotify (Editors' Picks)": {
        "suffix": "_spotify",
        "weight": 0.7,
        "short_name": "Spotify Editors",
        "cluster": "Mainstream",
        "expected_count": 100,
    },
    "The Independent": {
        "suffix": "_indep",
        "weight": 0.6,
        "short_name": "Independent",
        "cluster": "Mainstream",
        "expected_count": 10,
    },
    "Time Out": {
        "suffix": "_timeout",
        "weight": 0.6,
        "cluster": "Mainstream",
        "expected_count": 21,
    },
    "Variety": {
        "suffix": "_variety",
        "weight": 0.5,
        "cluster": "Mainstream",
        "expected_count": 72,
    },
    # --- Pending 2026 publications ---
    # "Time": {"suffix": "_time", "weight": 0.6, "cluster": "Mainstream"},
}


# Deterministic tie-break ordering when picking a scraped YouTube ID or fallback media URL
# across multiple citing publications.
SOURCE_TO_YOUTUBE_ID_PREFERENCE_LIST: list[str] = [
    "Billboard (Staff Picks)",
    "Pitchfork",
    "Rolling Stone",
    "New York Times (Jon Caramanica)",
    "New York Times (Lindsay Zoladz)",
    "Vulture",
    "Stereogum",
    "NME",
    "NPR",
    "Entertainment Weekly",
    "Variety",
    "LA Times",
    "Associated Press",
    "The Independent",
    "The Guardian",
    "Time Out",
    "Paste",
    "Complex",
    "Consequence",
    "Exclaim!",
    "Treble",
    "Crack Magazine",
    "The Quietus",
    "The FADER",
    "Resident Advisor",
    "Holler",
    "POW Magazine",
    "HotNewHipHop",
    "Gorilla vs. Bear",
    "Slant",
    "Dazed",
    "Buzzfeed",
    "ELLE",
    "Rough Trade",
    "Spotify (Editors' Picks)",
]


# Map canonical article URL (first listed URL per source in WEBSITES) and rank type onto SOURCES.
_CANONICAL_URLS: dict[str, str] = {}
for _ws in WEBSITES:
    _CANONICAL_URLS.setdefault(_ws["source"], _ws["url"])

for _source_name, _config in SOURCES.items():
    _is_unranked = _source_name in UNRANKED_SOURCES
    _config["type"] = "unranked" if _is_unranked else "ranked"
    if _source_name in SHADOW_RANKS:
        _config["shadow_rank"] = SHADOW_RANKS[_source_name]
    if _source_name in _CANONICAL_URLS:
        _config["url"] = _CANONICAL_URLS[_source_name]


SOURCE_TO_YOUTUBE_ID_PREFERENCE: dict[str, int] = {
    source_name: i + 1
    for i, source_name in enumerate(SOURCE_TO_YOUTUBE_ID_PREFERENCE_LIST)
}

SOURCE_TO_OTHER_URL_PREFERENCE: dict[str, int] = SOURCE_TO_YOUTUBE_ID_PREFERENCE.copy()
