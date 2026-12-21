"""2025 publication roster, scrape manifest, cluster metadata, and source weights."""

from __future__ import annotations

WEBSITES: list[dict[str, str]] = [
    {
        "url": "https://apnews.com/article/best-songs-2025-6a4712aa815b7554790ff28fbdff220b",
        "filename": "ap_best_2025.html",
        "source": "Associated Press",
    },
    {
        "url": "https://www.billboard.com/lists/best-songs-2025",
        "filename": "billboard_staff_best_100.html",
        "source": "Billboard (Staff Picks)",
    },
    {
        "url": "https://www.buzzfeed.com/andrewfirriolo/favorite-songs-of-2025",
        "filename": "buzzfeed_best_2025.html",
        "source": "Buzzfeed",
    },
    {
        "url": "https://www.complex.com/music/a/dimassanfiorenzo/best-songs-2025",
        "filename": "complex_best_2025.html",
        "source": "Complex",
    },
    {
        "url": "https://consequence.net/list/200-best-songs-of-2025-annual-report/",
        "filename": "consequence_best_200.html",
        "source": "Consequence",
    },
    {
        "url": "http://crackmagazine.net/article/list-article/best-tracks-2025/",
        "filename": "crack_best_25_of_2025.html",
        "source": "Crack Magazine",
    },
    {
        "url": "https://www.dazeddigital.com/music/article/69273/1/20-best-tracks-of-2025-ranked-ethel-cain-smerz-esdeekid-fakemink",
        "filename": "dazed_best_2025.html",
        "source": "Dazed",
    },
    {
        "url": "https://www.elle.com/culture/music/a65322446/best-songs-of-2025/",
        "filename": "elle_best_2025.html",
        "source": "ELLE",
    },
    {
        "url": "https://ew.com/the-10-best-songs-of-2025-11864116",
        "filename": "ew_best_2025.html",
        "source": "Entertainment Weekly",
    },
    {
        "url": "https://www.gorillavsbear.net/gorilla-vs-bears-songs-of-2025/",
        "filename": "gorilla_vs_bear_best_2025.html",
        "source": "Gorilla vs. Bear",
    },
    {
        "url": "https://www.latimes.com/entertainment-arts/music/story/2025-12-04/25-best-songs-of-2025",
        "filename": "la_times_best_2025.html",
        "source": "LA Times",
    },
    {
        "url": "https://www.nytimes.com/2025/12/07/arts/music/best-songs-2025.html",
        "filename": "new_york_times_best_48.html",
        "source": "New York Times (Jon Caramanica)",
    },
    {
        "url": "https://www.nytimes.com/2025/12/07/arts/music/best-songs-2025.html",
        "filename": "new_york_times_best_48.html",
        "source": "New York Times (Lindsay Zoladz)",
    },
    {
        "url": "https://www.nme.com/lists/end-of-year/best-songs-2025-3912937",
        "filename": "nme_best_50.html",
        "source": "NME",
    },
    {
        "url": "https://www.npr.org/nx-s1-5616663",
        "filename": "npr_best_25_unranked.html",
        "source": "NPR Top 25",
    },
    # NPR Top 125 receives both HTML files (full 125 first for canonical URL, Top 25 second)
    # so its parser can deterministically subtract the Top 25 shortlist and emit the remaining 100 tracks.
    {
        "url": "https://www.npr.org/nx-s1-5619849",
        "filename": "npr_best_125_unranked.html",
        "source": "NPR Top 125",
    },
    {
        "url": "https://www.npr.org/nx-s1-5616663",
        "filename": "npr_best_25_unranked.html",
        "source": "NPR Top 125",
    },
    {
        "url": "https://www.pastemagazine.com/music/best-songs/the-100-best-songs-of-2025",
        "filename": "paste_best_100.html",
        "source": "Paste",
    },
    {
        "url": "https://pitchfork.com/features/lists-and-guides/best-songs-2025/",
        "filename": "pitchfork_best_100.html",
        "source": "Pitchfork",
    },
    {
        "url": "https://www.rollingstone.com/music/music-lists/best-songs-of-2025-1235468614/miley-cyrus-end-of-the-world-2-1235468618/",
        "filename": "rollingstone_100_to_51.html",
        "source": "Rolling Stone",
    },
    {
        "url": "https://www.rollingstone.com/music/music-lists/best-songs-of-2025-1235468614/doja-cat-aaahh-men-1235468774/",
        "filename": "rollingstone_50_to_1.html",
        "source": "Rolling Stone",
    },
    {
        "url": "https://blog.roughtrade.com/gb/the-best-songs-of-2025/",
        "filename": "rough_trade_best_2025.html",
        "source": "Rough Trade",
    },
    {
        "url": "http://slantmagazine.com/music/the-50-best-songs-of-2025/",
        "filename": "slant_best_2025.html",
        "source": "Slant",
    },
    {
        "url": "https://stereogum.com/2480811/the-50-best-songs-of-2025/lists/year-in-review/2025-in-review",
        "filename": "stereogum_best_50.html",
        "source": "Stereogum",
    },
    {
        "url": "https://www.thefader.com/2025/12/09/best-songs-2025",
        "filename": "the_fader_best_2025.html",
        "source": "The FADER",
    },
    {
        "url": "https://www.theguardian.com/music/ng-interactive/2025/dec/03/the-20-best-songs-of-2025",
        "filename": "guardian_best_20.html",
        "source": "The Guardian",
    },
    {
        "url": "https://www.the-independent.com/arts-entertainment/music/features/the-best-songs-of-2025-b2884545.html",
        "filename": "the_independent_best_2025.html",
        "source": "The Independent",
    },
    {
        "url": "https://thequietus.com/tq-charts/tracks-of-the-year/the-quietus-tracks-of-the-year-2025/",
        "filename": "the_quietus_1.html",
        "source": "The Quietus",
    },
    {
        "url": "https://thequietus.com/tq-charts/tracks-of-the-year/the-quietus-tracks-of-the-year-2025/2/",
        "filename": "the_quietus_2.html",
        "source": "The Quietus",
    },
    {
        "url": "https://thequietus.com/tq-charts/tracks-of-the-year/the-quietus-tracks-of-the-year-2025/3/",
        "filename": "the_quietus_3.html",
        "source": "The Quietus",
    },
    {
        "url": "https://www.usatoday.com/story/entertainment/music/2025/12/17/best-songs-2025-ranking/87703729007/",
        "filename": "usa_today_best_2025.html",
        "source": "USA Today",
    },
    {
        "url": "https://variety.com/lists/best-songs-2025",
        "filename": "variety_best_2025.html",
        "source": "Variety",
    },
    {
        "url": "https://www.vulture.com/article/best-songs-2025.html",
        "filename": "vulture_best_10.html",
        "source": "Vulture",
    },
]


UNRANKED_SOURCES: frozenset[str] = frozenset(
    {
        "Associated Press",
        "ELLE",
        "NPR Top 25",
        "NPR Top 125",
        "Rough Trade",
        "The Independent",
        "Variety",
    }
)

SHADOW_RANKS: dict[str, float] = {
    "NPR Top 25": (1 + 25) / 2.0,
    # NPR Top 125 excludes the Top 25 shortlist, representing ranks 26..125 (100 songs)
    "NPR Top 125": (26 + 125) / 2.0,
    "Variety": (1 + 61) / 2.0,
    "The Independent": (1 + 10) / 2.0,
    "Rough Trade": (1 + 63) / 2.0,
    "Associated Press": (1 + 10) / 2.0,
    "ELLE": (1 + 48) / 2.0,
    # The Guardian ranks 20 slots (1..20) and bundles 2 additional CMAT Top-20 tracks at #11
    # without separate rank numbers; those 2 bundled citations use a back-half Top-20 shadow rank.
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
        "weight": 1.0,
        "cluster": "Critical Authority",
        "expected_count": 25,
    },
    "NPR Top 25": {
        "suffix": "_npr25",
        "weight": 1.0,
        "cluster": "Critical Authority",
        "expected_count": 25,
        "card_name": "NPR",
        "badge_label": "Top 25",
        "note": "NPR's unranked 25-song shortlist (midpoint shadow rank 13).",
    },
    "NPR Top 125": {
        "suffix": "_npr125",
        "weight": 1.0,
        "cluster": "Critical Authority",
        "expected_count": 100,
        "card_name": "NPR",
        "badge_label": "Top 125",
        "note": "Remaining 100 tracks (#26–125) from NPR's 125-song list after excluding NPR Top 25 (midpoint shadow rank 75.5).",
    },
    "New York Times (Jon Caramanica)": {
        "suffix": "_nyt_caramanica",
        "weight": 1.0,
        "short_name": "NYT (Caramanica)",
        "cluster": "Critical Authority",
        "expected_count": 20,
    },
    "New York Times (Lindsay Zoladz)": {
        "suffix": "_nyt_zoladz",
        "weight": 1.0,
        "short_name": "NYT (Zoladz)",
        "cluster": "Critical Authority",
        "expected_count": 20,
    },
    "Rolling Stone": {
        "suffix": "_rs",
        "weight": 1.0,
        "cluster": "Critical Authority",
        "expected_count": 100,
        "url": "https://www.rollingstone.com/music/music-lists/best-songs-of-2025-1235468614",
    },
    "The Guardian": {
        "suffix": "_guardian",
        "weight": 0.9,
        "short_name": "Guardian",
        "cluster": "Critical Authority",
        "expected_count": 22,
        "note": "Bundles two extra CMAT tracks into slot #11; shadow rank (15.5) applies only to those two bundled picks.",
    },
    "Vulture": {
        "suffix": "_vulture",
        "weight": 1.0,
        "cluster": "Critical Authority",
        "expected_count": 10,
    },
    # --- Tastemakers ---
    "Complex": {
        "suffix": "_complex",
        "weight": 0.9,
        "cluster": "Tastemakers",
        "expected_count": 50,
    },
    "Consequence": {
        "suffix": "_consequence",
        "weight": 0.8,
        "cluster": "Tastemakers",
        "expected_count": 200,
    },
    "Dazed": {
        "suffix": "_dazed",
        "weight": 0.6,
        "cluster": "Tastemakers",
        "expected_count": 20,
    },
    "Gorilla vs. Bear": {
        "suffix": "_gvsb",
        "weight": 0.9,
        "short_name": "GvsB",
        "cluster": "Tastemakers",
        "expected_count": 33,
    },
    "NME": {
        "suffix": "_nme",
        "weight": 0.8,
        "cluster": "Tastemakers",
        "expected_count": 50,
    },
    "Paste": {
        "suffix": "_paste",
        "weight": 0.7,
        "cluster": "Tastemakers",
        "expected_count": 100,
    },
    "Pitchfork": {
        "suffix": "_pitchfork",
        "weight": 1.0,
        "cluster": "Tastemakers",
        "expected_count": 100,
    },
    "Slant": {
        "suffix": "_slant",
        "weight": 0.9,
        "cluster": "Tastemakers",
        "expected_count": 50,
    },
    "Stereogum": {
        "suffix": "_stereogum",
        "weight": 0.7,
        "cluster": "Tastemakers",
        "expected_count": 50,
    },
    "The FADER": {
        "suffix": "_fader",
        "weight": 0.9,
        "short_name": "FADER",
        "cluster": "Tastemakers",
        "expected_count": 51,
        "note": "Includes an editorial #6.7 placement for Skrilla's 'Doot Doot (6 7)' (51 tracks total).",
    },
    # --- Specialists ---
    "Crack Magazine": {
        "suffix": "_crack",
        "weight": 0.7,
        "short_name": "Crack",
        "cluster": "Specialists",
        "expected_count": 25,
    },
    "Rough Trade": {
        "suffix": "_rough_trade",
        "weight": 0.6,
        "cluster": "Specialists",
        "expected_count": 63,
    },
    "The Quietus": {
        "suffix": "_quietus",
        "weight": 0.7,
        "short_name": "Quietus",
        "cluster": "Specialists",
        "expected_count": 50,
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
        "expected_count": 25,
    },
    "ELLE": {
        "suffix": "_elle",
        "weight": 0.5,
        "cluster": "Mainstream",
        "expected_count": 48,
    },
    "Entertainment Weekly": {
        "suffix": "_ew",
        "weight": 0.5,
        "short_name": "EW",
        "cluster": "Mainstream",
        "expected_count": 10,
    },
    "The Independent": {
        "suffix": "_indep",
        "weight": 0.6,
        "short_name": "Independent",
        "cluster": "Mainstream",
        "expected_count": 10,
    },
    "USA Today": {
        "suffix": "_usatoday",
        "weight": 0.5,
        "cluster": "Mainstream",
        "expected_count": 10,
    },
    "Variety": {
        "suffix": "_variety",
        "weight": 0.5,
        "cluster": "Mainstream",
        "expected_count": 61,
    },
}


SOURCE_TO_YOUTUBE_ID_PREFERENCE_LIST: list[str] = [
    "Billboard (Staff Picks)",
    "Pitchfork",
    "Rolling Stone",
    "Vulture",
    "New York Times (Lindsay Zoladz)",
    "New York Times (Jon Caramanica)",
    "Stereogum",
    "NPR Top 25",
    "NPR Top 125",
    "Variety",
    "Entertainment Weekly",
    "LA Times",
    "USA Today",
    "Associated Press",
    "The Guardian",
    "The Independent",
    "Paste",
    "Consequence",
    "Complex",
    "NME",
    "Crack Magazine",
    "The FADER",
    "The Quietus",
    "Gorilla vs. Bear",
    "Slant",
    "Dazed",
    "Buzzfeed",
    "ELLE",
    "Rough Trade",
]


_CANONICAL_URLS: dict[str, str] = {}
for _ws in WEBSITES:
    _CANONICAL_URLS.setdefault(_ws["source"], _ws["url"])

for _source_name, _config in SOURCES.items():
    _is_unranked = _source_name in UNRANKED_SOURCES
    _config["type"] = "unranked" if _is_unranked else "ranked"
    if _source_name in SHADOW_RANKS:
        _config["shadow_rank"] = SHADOW_RANKS[_source_name]
    if "url" not in _config and _source_name in _CANONICAL_URLS:
        _config["url"] = _CANONICAL_URLS[_source_name]


SOURCE_TO_YOUTUBE_ID_PREFERENCE: dict[str, int] = {
    source_name: i + 1
    for i, source_name in enumerate(SOURCE_TO_YOUTUBE_ID_PREFERENCE_LIST)
}

SOURCE_TO_OTHER_URL_PREFERENCE: dict[str, int] = SOURCE_TO_YOUTUBE_ID_PREFERENCE.copy()
