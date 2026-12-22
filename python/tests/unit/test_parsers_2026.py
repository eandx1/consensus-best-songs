"""Unit and local-scrape verification tests for 2026 BeautifulSoup parsers."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
YEAR_2026_DIR = REPO_ROOT / "years" / "2026"
SCRAPES_2026_DIR = YEAR_2026_DIR / "scrapes"

if str(YEAR_2026_DIR) not in sys.path:
    sys.path.insert(0, str(YEAR_2026_DIR))

import parsers
import sources


def test_sources_and_parser_registry_invariants() -> None:
    """Every active 2026 source must be registered in PARSERS and consistent across tables."""
    src_keys = set(sources.SOURCES.keys())
    ws_sources = {w["source"] for w in sources.WEBSITES}
    pref_keys = set(sources.SOURCE_TO_YOUTUBE_ID_PREFERENCE_LIST)

    assert set(parsers.PARSERS.keys()) == src_keys
    assert src_keys == ws_sources
    assert src_keys == pref_keys
    assert len(sources.SOURCE_TO_YOUTUBE_ID_PREFERENCE_LIST) == len(pref_keys)

    suffixes = [cfg["suffix"] for cfg in sources.SOURCES.values()]
    assert len(suffixes) == len(set(suffixes))

    for name, sr in sources.SHADOW_RANKS.items():
        assert name in sources.SOURCES
        if name in sources.UNRANKED_SOURCES:
            assert sources.SOURCES[name]["type"] == "unranked"
            assert sr == (1 + int(sources.SOURCES[name]["expected_count"])) / 2.0
        else:
            # Hybrid ranked list with bundled unnumbered picks (The Guardian)
            assert sources.SOURCES[name]["type"] == "ranked"
            assert sr > 0.0


def test_ew_excludes_three_worst_songs_section() -> None:
    html = """
    <div class="structured-content">
      <h2 id="best">The 10 best songs of 2026</h2>
      <h3 id="mntl-sc-block_14-0">2. “Melatonin” by Tinashe</h3>
      <p>A club-quake comeback single.</p>
      <h3 id="mntl-sc-block_18-0">1. “The Cure” by Olivia Rodrigo</h3>
      <p>Cathartic rock crescendo.</p>
      <h2 id="worst">The 3 worst songs of 2026</h2>
      <h3 id="mntl-sc-block_90-0">3. “Awful Track” by Bad Artist</h3>
      <p>Should never be parsed.</p>
    </div>
    """
    entries = parsers.PARSERS["Entertainment Weekly"]([("https://ew.com/best-2026", html)])
    assert len(entries) == 2
    assert [(e.rank, e.artist, e.title) for e in entries] == [
        (1, "Olivia Rodrigo", "The Cure"),
        (2, "Tinashe", "Melatonin"),
    ]
    assert entries[0].review_url == "https://ew.com/best-2026#mntl-sc-block_18-0"
    assert all("Should never be parsed" not in (e.review_text or "") for e in entries)


def test_vulture_excludes_honorable_mentions_and_extracts_origsrc() -> None:
    html = """
    <div id="vulture-zephr-anchor">
      <h2>2. Thundercat, “She Knows Too Much” (feat. Mac Miller)</h2>
      <aside class="video-component" data-origsrc="https://www.youtube.com/watch?v=3APvI_L6yJI"></aside>
      <p class="clay-paragraph">Unreal musical match.</p>
      <h2>1. Kelela, “Idea 1”</h2>
      <p class="clay-paragraph">Sublime opener.</p>
      <h2>Other Musical Highlights From This Year</h2>
      <h2>. Olivia Rodrigo, “Purple”</h2>
      <p class="clay-paragraph">Honorable mention blurb.</p>
    </div>
    """
    entries = parsers.PARSERS["Vulture"]([("https://www.vulture.com/best.html", html)])
    assert len(entries) == 2
    assert entries[0].rank == 1 and entries[0].artist == "Kelela"
    assert entries[1].rank == 2
    assert entries[1].featuring == "Mac Miller"
    assert entries[1].scraped_media == {"youtube": "3APvI_L6yJI"}


def test_guardian_splits_multi_song_slots_and_preserves_anchor() -> None:
    html = """
    <div class="list-item" id="list-item-0">
      <p class="list-item__number-paragraph">2</p>
      <h2 id="tinashe-melatonin">Tinashe – Melatonin</h2>
      <p>Club anthem.</p>
    </div>
    <div class="list-item" id="list-item-1">
      <p class="list-item__number-paragraph">1</p>
      <h2 id="olivia-rodrigo-trio">Olivia Rodrigo – Expectations (ft Chappell Roan) / The Cure</h2>
      <p>Double triumph.</p>
    </div>
    """
    entries = parsers.PARSERS["The Guardian"]([("https://theguardian.com/best", html)])
    assert [(e.rank, e.artist, e.title, e.featuring) for e in entries] == [
        (1, "Olivia Rodrigo", "Expectations", "Chappell Roan"),
        (2, "Tinashe", "Melatonin", None),
        (None, "Olivia Rodrigo", "The Cure", None),
    ]
    assert entries[0].review_url == "https://theguardian.com/best#olivia-rodrigo-trio"
    df = parsers.entries_to_dataframe(entries, shadow_ranks=sources.SHADOW_RANKS)
    assert list(df["effective_rank"]) == [1.0, 2.0, 15.5]
    assert list(df["uses_shadow_rank"]) == [False, False, True]


def test_independent_strips_critic_signoff_and_ignores_prose_links() -> None:
    html = """
    <div id="main">
      <p>Intro paragraph mentioning <a href="https://open.spotify.com/track/1111111111111111111111">other song</a>.</p>
      <div class="sc-32890846-0 jpNtuV">
        <h2><strong>Fontaines DC ft Rosalía – “Where is Gone?”</strong></h2>
      </div>
      <p><a href="/topic/fontaines-dc">Fontaines DC</a>’s fifth album <em>Dopamine Chamber</em> has a great track (see <a href="https://www.youtube.com/watch?v=99999999999">unrelated video</a>). <em>Roisin O’Connor</em></p>
      <div class="image"><figure><figcaption>Caption (Ewen Spencer)</figcaption></figure></div>
      <div class="sc-32890846-0 jpNtuV" id="song-2">
        <h2><strong>Wild Pink – “Round of Applause at the End of the World”</strong></h2>
      </div>
      <p>Richly textured rock track from <em>Still Coming Down</em>. <em>Louis Chilton</em></p>
      <iframe src="https://www.youtube.com/embed/dQw4w9WgXcQ"></iframe>
    </div>
    <div id="comments">
      <h2>Conversation</h2>
    </div>
    """
    url = "https://www.the-independent.com/arts-entertainment/music/features/songs-of-the-year-2026.html"
    entries = parsers.PARSERS["The Independent"]([(url, html)])
    assert len(entries) == 2
    assert [(e.rank, e.artist, e.title, e.featuring) for e in entries] == [
        (None, "Fontaines DC", "Where is Gone?", "Rosalía"),
        (None, "Wild Pink", "Round of Applause at the End of the World", None),
    ]
    assert entries[0].review_url == url
    assert entries[0].scraped_media == {}
    assert (
        entries[0].review_text
        == "Fontaines DC’s fifth album Dopamine Chamber has a great track (see unrelated video)."
    )
    assert entries[1].review_url == f"{url}#song-2"
    assert entries[1].scraped_media == {"youtube": "dQw4w9WgXcQ"}
    assert entries[1].review_text == "Richly textured rock track from Still Coming Down."


def test_variety_splits_dual_songs_extracts_permalinks_and_ignores_prose_links() -> None:
    html = """
    <script id="pmc-lists-front-js-extra">
    var pmcGalleryExports = {"gallery":[
      {"positionDisplay":1,"slug":"olivia-rodrigo-the-cure","url":"https://variety.com/lists/best-songs-of-2026/"},
      {"positionDisplay":2,"slug":"slayyyter-beat-up-chanel-brand-new-chanel","url":"https://variety.com/lists/best-songs-of-2026/"},
      {"positionDisplay":3,"slug":"charlie-puth-cry-featuring-kenny-g","url":"https://variety.com/lists/best-songs-of-2026/"}
    ]};
    </script>
    <div class="c-gallery-vertical__slide-wrapper" data-slide-position-display="1">
      <article class="c-gallery-vertical-featured-image">
        <h2 class="c-gallery-vertical-featured-image__title">Olivia Rodrigo, ‘Love/Hate’</h2>
        <div class="c-gallery-vertical-featured-image__description">
          <figure class="wp-block-embed"><iframe src="https://www.youtube.com/embed/B402rKl4bUg"></iframe></figure>
          <p>Cathartic rock crescendo with a <a href="https://www.youtube.com/watch?v=WRONG111111">prose clip</a>. —<em>Chris Willman</em></p>
        </div>
      </article>
    </div>
    <div class="c-gallery-vertical__slide-wrapper" data-slide-position-display="2">
      <article class="c-gallery-vertical-featured-image">
        <h2 class="c-gallery-vertical-featured-image__title">Slayyyter, ‘Beat Up Chanel$’/’Brand New Chanel$’</h2>
        <div class="c-gallery-vertical-featured-image__description">
          <figure class="wp-block-embed"><iframe src="https://www.youtube.com/embed/hhvW8qB-W3M"></iframe></figure>
          <figure class="wp-block-embed"><iframe src="https://www.youtube.com/embed/rN68AbNxdOQ"></iframe></figure>
          <p>Double-album centerpiece. —<em>Aswad</em></p>
        </div>
      </article>
    </div>
    <div class="c-gallery-vertical__slide-wrapper" data-slide-position-display="3">
      <article class="c-gallery-vertical-featured-image">
        <h2 class="c-gallery-vertical-featured-image__title">Charlie Puth, ‘Cry’ featuring Kenny G</h2>
        <div class="c-gallery-vertical-featured-image__description">
          <p>Sincere sax ballad. —Horowitz</p>
        </div>
      </article>
    </div>
    """
    url = "https://variety.com/lists/best-songs-of-2026/"
    entries = parsers.PARSERS["Variety"]([(url, html)])
    assert [(e.rank, e.artist, e.title, e.featuring) for e in entries] == [
        (None, "Olivia Rodrigo", "Love/Hate", None),
        (None, "Slayyyter", "Beat Up Chanel$", None),
        (None, "Slayyyter", "Brand New Chanel$", None),
        (None, "Charlie Puth", "Cry", "Kenny G"),
    ]
    assert entries[0].review_url == f"{url}olivia-rodrigo-the-cure/"
    assert entries[0].scraped_media == {"youtube": "B402rKl4bUg"}
    assert entries[0].review_text == "Cathartic rock crescendo with a prose clip."
    assert entries[1].review_url == f"{url}slayyyter-beat-up-chanel-brand-new-chanel/"
    assert entries[1].scraped_media == {"youtube": "hhvW8qB-W3M"}
    assert entries[2].review_url == f"{url}slayyyter-beat-up-chanel-brand-new-chanel/"
    assert entries[2].scraped_media == {"youtube": "rN68AbNxdOQ"}
    assert entries[3].review_url == f"{url}charlie-puth-cry-featuring-kenny-g/"
    assert entries[3].review_text == "Sincere sax ballad."
    assert entries[3].scraped_media == {}


def test_dazed_flattens_interleaved_embed_content_divs() -> None:
    html = """
    <div class="article-body wrapper">
      <div class="embed-content"><h1>2. FONTAINES D.C., “WHERE IS GONE? FEAT. ROSALÍA”</h1></div>
      <div class="social-embed-consent"><a href="https://www.youtube.com/watch?v=Xh0GyxWgKPs">Watch</a></div>
      <div class="embed-content">
        <p>First song review blurb.</p>
        <h1>1. TINASHE, “MELATONIN”</h1>
      </div>
      <div class="social-embed-consent"><a href="https://www.youtube.com/watch?v=7BUI9S6PEiI">Watch</a></div>
      <div class="embed-content"><p>Top track review blurb.</p></div>
    </div>
    """
    entries = parsers.PARSERS["Dazed"]([("https://dazeddigital.com/best", html)])
    assert len(entries) == 2
    assert entries[0].rank == 1
    assert entries[0].review_text == "Top track review blurb."
    assert entries[0].scraped_media == {"youtube": "7BUI9S6PEiI"}
    assert entries[1].rank == 2
    assert entries[1].title == "WHERE IS GONE?"
    assert entries[1].featuring == "ROSALÍA"
    assert entries[1].review_text == "First song review blurb."
    assert entries[1].scraped_media == {"youtube": "Xh0GyxWgKPs"}


def test_gorilla_vs_bear_ignores_albums_post_and_strips_editors_note() -> None:
    html = """
    <article id="post-1" data-location="/gorilla-vs-bears-songs-of-2026/">
      <p>
        40 <strong>LANCER</strong> | <a href="https://www.youtube.com/watch?v=WbrYNy4tNrE">Nobody</a><br/>
        01 <strong>BURIAL</strong> | <a href="https://burial.bandcamp.com/track/shy-occult">Shy Occult</a> ( editor's note : too soon? )
      </p>
    </article>
    <article id="post-2" data-location="/gorilla-vs-bears-albums-of-2026/">
      <p>01 <strong>STAR MOLES</strong> | Highway to Hell</p>
    </article>
    """
    entries = parsers.PARSERS["Gorilla vs. Bear"]([("https://gorillavsbear.net/songs", html)])
    assert len(entries) == 2
    assert entries[0].title == "Shy Occult"
    assert entries[0].scraped_media == {"bandcamp": "https://burial.bandcamp.com/track/shy-occult"}


def test_stereogum_strips_record_label_parenthetical() -> None:
    html = """
    <section class="FlexListItem_wrapper__7p2Eh">
      <div class="FlexListItem_inner___hN4Z">1</div>
      <div class="FlexListItem_content__1iLkr">
        <div class="MediaCard_wrapper__0wRPO">
          <h2>Kurt Vile - "Chance To Bleed" (overnite kv/Verve)</h2>
          <ul class="MediaCardItems_wrapper___Md7B">
            <li><a href="https://open.spotify.com/track/1QrbZhFYlViXd60g130vw1">Spotify</a></li>
          </ul>
        </div>
        <p>Laid-back groove.</p>
      </div>
    </section>
    """
    entries = parsers.PARSERS["Stereogum"]([("https://stereogum.com/best", html)])
    assert len(entries) == 1
    assert entries[0].artist == "Kurt Vile"
    assert entries[0].title == "Chance To Bleed"
    assert entries[0].scraped_media == {"spotify": "1QrbZhFYlViXd60g130vw1"}

    df = parsers.entries_to_dataframe(entries, shadow_ranks=sources.SHADOW_RANKS)
    assert list(df["spotify_id"]) == ["1QrbZhFYlViXd60g130vw1"]
    assert list(df["effective_rank"]) == [1.0]
    assert list(df["uses_shadow_rank"]) == [False]


def test_complex_strips_slide_metadata_unclosed_quote_and_prose_links() -> None:
    html = """
    <div class="card">
      <div class="header">
        <div><span>2</span></div>
        <div><h2>Lucy Bedroque, "SPEED DEMON</h2></div>
      </div>
      <div class="Slide__SlideContainer">
        <p><strong>Label:</strong> DeadAir</p>
        <p><strong>Album:</strong> N/A</p>
        <p><strong>Producer</strong>: Lucy Bedroque</p>
        <p><strong>Midyear ranking:</strong> 14</p>
        <p>Glitch-rap adrenaline rush with a <a href="https://www.youtube.com/watch?v=PH9_dmcGM3E">Knicks clip</a>.</p>
      </div>
    </div>
    <div class="card">
      <div class="header">
        <div><span>1</span></div>
        <div><h2>Karol G, Judeline &amp; rusowsky, “BbY WOW”</h2></div>
      </div>
      <div class="lazyload-wrapper"><lite-youtube videoid="Xh0GyxWgKPs"></lite-youtube></div>
      <div class="Slide__SlideContainer">
        <p><strong>Label:</strong> Bichota/Interscope</p>
        <p><strong>Producer:</strong> rusowsky</p>
        <p>Weightless electro-pop bliss.</p>
      </div>
    </div>
    """
    entries = parsers.PARSERS["Complex"]([("https://www.complex.com/music/a/best-2026", html)])
    assert [(e.rank, e.artist, e.title) for e in entries] == [
        (1, "Karol G, Judeline & rusowsky", "BbY WOW"),
        (2, "Lucy Bedroque", "SPEED DEMON"),
    ]
    assert entries[0].review_text == "Weightless electro-pop bliss."
    assert entries[0].scraped_media == {"youtube": "Xh0GyxWgKPs"}
    assert entries[1].review_text == "Glitch-rap adrenaline rush with a Knicks clip."
    assert entries[1].scraped_media == {}


def test_hotnewhiphop_parses_wrapped_h2_anchors_and_youtube_embeds() -> None:
    html = """
    <article>
      <div>
        <div class="mb-8">Intro blurb before list.</div>
        <div class="mb-8">Read More: A Comprehensive History Of Hip-Hop</div>
        <span><h2 id="h-2-j-cole-the-fall-off-is-inevitable">2. J. Cole - The Fall-Off Is Inevitable</h2></span>
        <script>window.__ad = 1;</script>
        <p class="mb-8 w-full aspect-video">
          <iframe src="https://www.youtube.com/embed/SXX-YotJDVU?enablejsapi=1"></iframe>
        </p>
        <span><h2 id="h-1-baby-keem-ft-kendrick-lamar-good-flirts">1. Baby Keem ft. Kendrick Lamar &amp; Momo Boyd - Good Flirts</h2></span>
        <p class="mb-8 w-full aspect-video">
          <iframe src="https://www.youtube.com/embed/N8bI6FYLqgc?enablejsapi=1"></iframe>
        </p>
      </div>
    </article>
    """
    url = "https://www.hotnewhiphop.com/1017919-top-40-best-rap-songs-2026"
    entries = parsers.PARSERS["HotNewHipHop"]([(url, html)])
    assert [(e.rank, e.artist, e.title, e.featuring) for e in entries] == [
        (1, "Baby Keem", "Good Flirts", "Kendrick Lamar & Momo Boyd"),
        (2, "J. Cole", "The Fall-Off Is Inevitable", None),
    ]
    assert entries[0].review_url == f"{url}#h-1-baby-keem-ft-kendrick-lamar-good-flirts"
    assert entries[0].scraped_media == {"youtube": "N8bI6FYLqgc"}
    assert entries[0].review_text is None
    assert entries[1].review_url == f"{url}#h-2-j-cole-the-fall-off-is-inevitable"
    assert entries[1].scraped_media == {"youtube": "SXX-YotJDVU"}


def test_rolling_stone_and_billboard_extract_pmc_gallery_permalinks() -> None:
    html = """
    <script id="pmc-lists-front-js-extra">
    var pmcGalleryExports = {"gallery":[
      {"positionDisplay":2,"slug":"artist-two-song-two-222","url":"https://www.rollingstone.com/music/music-lists/best-songs-2026/"},
      {"positionDisplay":1,"slug":"tinashe-melatonin-111","url":"https://www.rollingstone.com/music/music-lists/best-songs-2026/"}
    ]};
    </script>
    <article class="c-gallery-vertical-featured-image">
      <span class="c-gallery-vertical-featured-image__number">2</span>
      <h2 class="c-gallery-vertical-featured-image__title">Artist Two, ‘Song Two’</h2>
      <div class="c-gallery-vertical-featured-image__description"><p>Runner-up blurb.</p></div>
    </article>
    <article class="c-gallery-vertical-featured-image">
      <span class="c-gallery-vertical-featured-image__number">1</span>
      <h2 class="c-gallery-vertical-featured-image__title">Tinashe, ‘Melatonin’</h2>
      <div class="c-gallery-vertical-featured-image__description"><p>Winner blurb.</p></div>
    </article>
    """
    entries = parsers.PARSERS["Rolling Stone"](
        [("https://www.rollingstone.com/music/music-lists/best-songs-2026/", html)]
    )
    assert [e.review_url for e in entries] == [
        "https://www.rollingstone.com/music/music-lists/best-songs-2026/tinashe-melatonin-111/",
        "https://www.rollingstone.com/music/music-lists/best-songs-2026/artist-two-song-two-222/",
    ]


def test_fader_uses_parent_content_block_anchor() -> None:
    html = """
    <article>
      <div class="content_block" id="content_block-286663">
        <h5 class="headline">1. Tinashe, "Melatonin"</h5>
        <p>Irresistible late-night bounce.</p>
      </div>
    </article>
    """
    entries = parsers.PARSERS["The FADER"](
        [("https://www.thefader.com/2026/12/07/the-50-best-songs-2026", html)]
    )
    assert len(entries) == 1
    assert (
        entries[0].review_url
        == "https://www.thefader.com/2026/12/07/the-50-best-songs-2026#content_block-286663"
    )


def test_nme_handles_mixed_heading_separators_anchors_and_spotify_links() -> None:
    html = """
    <main>
      <article id="2">
        <p class="text-[0.5rem]">Credit: Jane Doe</p>
        <hgroup>
          <h3>2. Fontaines D.C. – ‘Where Is Gone?’ (feat. Rosalía)</h3>
          <div class="contents"><p>Brooding guitar sweep.</p></div>
        </hgroup>
        <aside><a href="https://open.spotify.com/track/18o11AfvD5c8x6LjCSeCYG?si=abc">Full song on Spotify</a></aside>
      </article>
      <article id="1">
        <hgroup>
          <h3>1. Tinashe, ‘Melatonin’</h3>
          <div class="contents"><p>Club hypnosis.</p></div>
        </hgroup>
        <aside><a href="https://open.spotify.com/track/7bOyVnYY469Zavjtxcf47f">Full song on Spotify</a></aside>
      </article>
    </main>
    """
    url = "https://www.nme.com/lists/end-of-year/best-songs-2026-3978405"
    entries = parsers.PARSERS["NME"]([(url, html)])
    assert [(e.rank, e.artist, e.title, e.featuring) for e in entries] == [
        (1, "Tinashe", "Melatonin", None),
        (2, "Fontaines D.C.", "Where Is Gone?", "Rosalía"),
    ]
    assert entries[0].review_url == f"{url}#1"
    assert entries[0].scraped_media == {"spotify": "7bOyVnYY469Zavjtxcf47f"}
    assert entries[1].review_text == "Brooding guitar sweep."
    assert entries[1].scraped_media == {"spotify": "18o11AfvD5c8x6LjCSeCYG"}


def test_nytimes_splits_caramanica_and_zoladz_and_isolates_listen_links() -> None:
    html = """
    <section name="articleBody">
      <p>Jon Caramanica</p>
      <h2 id="link-aaa">2. Zach John King ‘Get to Drinkin’’</h2>
      <p>Country hook.</p>
      <p>▶ Listen on <a href="https://open.spotify.com/track/0a5qYlqZgVqynD4lsGwvPT">Spotify</a></p>
      <h2 id="link-bbb">1. Belly Gang Kushington featuring 21 Savage, ‘WTF Goin’</h2>
      <p>Atlanta bounce.</p>
      <p>Advertisement</p>
      <p>▶ Listen on <a href="https://youtu.be/xxFjwI1qYmc">YouTube</a></p>
      <p>Lindsay Zoladz</p>
      <h2 id="link-ccc">1. Slayyyter, ‘I Think He’s Got a Girl’</h2>
      <p>Follows <a href="https://youtu.be/WRONG111111">an earlier single</a>.</p>
      <p>▶ Listen on <a href="https://open.spotify.com/track/3mDdkv8881MzLmSB7z8Ogy">Spotify</a>, <a href="https://music.apple.com/us/song/test/6791647910">Apple Music</a> or <a href="https://youtu.be/8i1HqVArTp0">YouTube</a></p>
      <p>Honorable mentions: <a href="https://youtu.be/HONOR111111">Aldous Harding, “Coats”</a></p>
    </section>
    """
    url = "https://www.nytimes.com/2026/12/14/arts/music/best-pop-songs.html"
    cara = parsers.PARSERS["New York Times (Jon Caramanica)"]([(url, html)])
    zola = parsers.PARSERS["New York Times (Lindsay Zoladz)"]([(url, html)])

    assert [(e.rank, e.artist, e.title, e.featuring) for e in cara] == [
        (1, "Belly Gang Kushington", "WTF Goin", "21 Savage"),
        (2, "Zach John King", "Get to Drinkin’", None),
    ]
    assert cara[0].review_url == f"{url}#link-bbb"
    assert cara[0].review_text == "Atlanta bounce."
    assert cara[0].scraped_media == {"youtube": "xxFjwI1qYmc"}

    assert [(e.rank, e.artist, e.title) for e in zola] == [
        (1, "Slayyyter", "I Think He’s Got a Girl"),
    ]
    assert zola[0].review_url == f"{url}#link-ccc"
    assert zola[0].review_text == "Follows an earlier single."
    assert zola[0].scraped_media == {
        "spotify": "3mDdkv8881MzLmSB7z8Ogy",
        "apple_music": "https://music.apple.com/us/song/test/6791647910",
        "youtube": "8i1HqVArTp0",
    }


def test_quietus_handles_multi_artist_embeds_bylines_and_bottom_summary() -> None:
    page1_url = "https://thequietus.com/tq-charts/tracks-of-the-year/the-quietus-tracks-of-the-year-2026/"
    page5_url = "https://thequietus.com/tq-charts/tracks-of-the-year/the-quietus-tracks-of-the-year-2026/5/"

    page1_html = """
    <div class="entry-content">
      <div class="chart-item align wp-block-tqblock-chart-entry">
        <div class="acf__innerblocks">
          <div class="chart-entry-header">
            <span class="number">99.</span>
            <h2><span><a href="https://thequietus.com/artist/a/">Tatyana Jane</a>, <a href="https://thequietus.com/artist/b/">Kay The Prodigy </a><em>Brutal</em><span class="label">Ed Banger</span></span></h2>
          </div>
          <span class="flying-press-youtube" data-src="https://www.youtube.com/embed/UDo0f1Ki2ls?autoplay=1"></span>
        </div>
        <div class="chart-entry-footer">
          <p></p>
          <p class="chart-entry-footer--links">More on <a href="https://thequietus.com/artist/a/">Tatyana Jane</a></p>
        </div>
      </div>
      <div class="chart-item align wp-block-tqblock-chart-entry" id="entry-58">
        <div class="acf__innerblocks">
          <div class="chart-entry-header">
            <span class="number">58.</span>
            <h2><span><a href="https://thequietus.com/artist/s/">Saint Abdullah</a>, <a href="https://thequietus.com/artist/e/">Eomac</a><em>Cyphers Become Sifr (ft. Abbas Zahedi)</em><span class="label">Planet Mu</span></span></h2>
          </div>
          <iframe data-lazy-src="https://bandcamp.com/EmbeddedPlayer/album=111/track=222/">&lt;a href="https://planetmu.bandcamp.com/album/cyphers"&gt;Cyphers&lt;/a&gt;</iframe>
        </div>
        <div class="chart-entry-footer">
          <div id="steady_newsletter_signup_embed"></div>
        </div>
      </div>
    </div>
    """

    page5_html = """
    <div class="entry-content">
      <div class="chart-item align wp-block-tqblock-chart-entry">
        <div class="acf__innerblocks">
          <div class="chart-entry-header">
            <span class="number">13.</span>
            <h2><span><a href="https://thequietus.com/artist/ac/">Another Country $$$$</a><em>Moth</em><span class="label">Spinny Nights</span></span></h2>
          </div>
          <iframe data-lazy-src="https://bandcamp.com/EmbeddedPlayer/album=484/track=363/">&lt;a href="https://anothercountry.bandcamp.com/track/moth"&gt;Moth&lt;/a&gt;</iframe>
          <p>Melodic highlight from <em>Cursed Frame</em>, recalling <a href="https://youtu.be/Yw91ZqYWegM">Philip Reed’s theme</a>.</p>
        </div>
        <div class="chart-entry-footer">
          <p><em>Francis Buseko</em></p>
          <p class="chart-entry-footer--links">More on <a href="https://thequietus.com/artist/ac/">Another Country $$$$</a></p>
        </div>
      </div>
      <div class="chart-item align wp-block-tqblock-chart-entry">
        <div class="acf__innerblocks">
          <div class="chart-entry-header">
            <span class="number">1.</span>
            <h2><span><a href="https://thequietus.com/artist/liars/">Liars</a><em>Ice Pick, Kalamazoo</em><span class="label">Mute</span></span></h2>
          </div>
          <iframe data-lazy-src="https://bandcamp.com/EmbeddedPlayer/album=239/track=417/">&lt;a href="https://liars.bandcamp.com/album/a-ban"&gt;Album&lt;/a&gt;</iframe>
          <p>Thumping lead single from <em>A Ban On Plastic Bang</em>, capturing middle America.</p>
        </div>
        <div class="chart-entry-footer">
          <p><em>Patrick Clarke</em></p>
        </div>
      </div>
      <ol class="wp-block-list">
        <li>Liars – Ice Pick, Kalamazoo</li>
        <li>Another Country $$$$ – Moth</li>
      </ol>
    </div>
    """

    entries = parsers.PARSERS["The Quietus"]([(page1_url, page1_html), (page5_url, page5_html)])
    assert [(e.rank, e.artist, e.title, e.featuring) for e in entries] == [
        (1, "Liars", "Ice Pick, Kalamazoo", None),
        (13, "Another Country $$$$", "Moth", None),
        (58, "Saint Abdullah, Eomac", "Cyphers Become Sifr", "Abbas Zahedi"),
        (99, "Tatyana Jane, Kay The Prodigy", "Brutal", None),
    ]
    assert entries[0].review_url == page5_url
    assert entries[0].review_text == "Thumping lead single from A Ban On Plastic Bang, capturing middle America."
    assert entries[0].scraped_media == {}
    assert entries[1].review_url == page5_url
    assert entries[1].review_text == "Melodic highlight from Cursed Frame, recalling Philip Reed’s theme."
    assert entries[1].scraped_media == {"bandcamp": "https://anothercountry.bandcamp.com/track/moth"}
    assert entries[2].review_url == f"{page1_url}#entry-58"
    assert entries[2].scraped_media == {}
    assert entries[3].review_url == page1_url
    assert entries[3].review_text is None
    assert entries[3].scraped_media == {"youtube": "UDo0f1Ki2ls"}


def test_pow_handles_multi_artist_f_slash_featuring_bylines_and_digest_embeds() -> None:
    url = "https://www.powmag.net/p/the-50-best-rap-singles-of-2026"
    html = """
    <div class="body markup">
      <h4 class="header-anchor-post">48. Rio Da Yung OG, Dc2trill &amp; RMC Mike, “CANT GO UNDER”<div class="header-anchor-parent"><div class="header-anchor" id="§48-rio-da-yung-og"></div></div></h4>
      <div class="youtube-wrap" data-attrs='{"videoId":"axZpjifNQ1k"}'><div class="youtube-inner"><iframe src="https://www.youtube-nocookie.com/embed/axZpjifNQ1k?rel=0"></iframe></div></div>
      <p><span>Flint-to-Texas summit for interplanetary travel (see <a href="https://www.youtube.com/watch?v=WRONG111111">other clip</a>). —</span><em>DRAGO ISILYOV</em></p>
      <div class="digestPostEmbed-flwiST" data-component-name="DigestPostEmbed">
        <h4 class="digest-post-embed-title">Afroman’s Free Speech, Reviewed</h4>
        <p>Unrelated Substack cross-post teaser text.</p>
      </div>
      <iframe class="spotify-wrap playlist" src="https://open.spotify.com/embed/playlist/0TaFywi2MwfpjtjQaEruH3"></iframe>
      <h4 class="header-anchor-post">39. Fatt Smaxk, “Smaxk Or Die (Remix)” f/ Playboi Carti<div class="header-anchor-parent"><div class="header-anchor" id="§39-fatt-smaxk"></div></div></h4>
      <div class="youtube-wrap" data-attrs='{"videoId":"Gqz38_IMjgA"}'></div>
      <p><span>Electric remix momentum from start to finish. —</span><em>LIAM INSCOE-JONES</em></p>
    </div>
    """
    entries = parsers.PARSERS["POW Magazine"]([(url, html)])
    assert [(e.rank, e.artist, e.title, e.featuring) for e in entries] == [
        (39, "Fatt Smaxk", "Smaxk Or Die (Remix)", "Playboi Carti"),
        (48, "Rio Da Yung OG, Dc2trill & RMC Mike", "CANT GO UNDER", None),
    ]
    assert entries[0].review_url == f"{url}#§39-fatt-smaxk"
    assert entries[0].review_text == "Electric remix momentum from start to finish."
    assert entries[0].scraped_media == {"youtube": "Gqz38_IMjgA"}
    assert entries[1].review_url == f"{url}#§48-rio-da-yung-og"
    assert (
        entries[1].review_text
        == "Flint-to-Texas summit for interplanetary travel (see other clip)."
    )
    assert entries[1].scraped_media == {"youtube": "axZpjifNQ1k"}




@pytest.mark.parametrize("source_name", list(sources.SOURCES.keys()))
def test_real_2026_scrapes_when_present(source_name: str) -> None:
    """Validate all 27 parsers against local saved HTML scrapes when available."""
    source_pages = [ws for ws in sources.WEBSITES if ws["source"] == source_name]
    if not all((SCRAPES_2026_DIR / ws["filename"]).exists() for ws in source_pages):
        pytest.skip(f"Local gitignored scrape not present for {source_name}")

    cfg = sources.SOURCES[source_name]
    expected_count = int(cfg["expected_count"])
    entries = parsers.parse_source(source_name, sources.WEBSITES, scrapes_dir=SCRAPES_2026_DIR)

    assert entries, f"No entries parsed for {source_name}"
    assert all(e.source == source_name for e in entries)

    if cfg["type"] == "unranked":
        assert len(entries) == expected_count
        assert all(e.rank is None for e in entries)
    elif source_name == "The Guardian":
        ranked_only = [e.rank for e in entries if e.rank is not None]
        bundled_only = [e for e in entries if e.rank is None]
        assert ranked_only == list(range(1, expected_count + 1))
        assert len(bundled_only) == 7
    else:
        ranks = [e.rank for e in entries]
        assert all(isinstance(r, int) for r in ranks)
        assert ranks == sorted(ranks)  # type: ignore[type-var]
        assert set(ranks) == set(range(1, expected_count + 1))
        assert len(entries) == expected_count

    # Ensure no outer smart quotes or worst-songs bleed into parsed entries
    for entry in entries:
        assert not entry.title.startswith(("“", "”", '"', "‘"))
        assert not entry.title.endswith(("“", "”", '"'))
        assert "the 3 worst songs of 2026" not in (entry.review_text or "").lower()
