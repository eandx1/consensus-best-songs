// Frozen self-contained app bundle for 2026 Theme Exploration Lab

// --- site/js/utils.js ---
/**
 * Pure constants and DOM-free formatting, normalization, and math helpers.
 */

const CONFIG_BOUNDS = {
  ranking: {
    curve_position: { min: 0.0, max: 100.0, step: 1.0 },
    min_sources: { min: 1, max: 10, step: 1 },
  },
  source_weight: { min: 0.0, max: 1.5, step: 0.01 },
  shadow_rank: { min: 1.0, max: 100.0, step: 0.1 },
};

const CONSENSUS_SNAP = 25;
const CONVICTION_SNAP = 75;
const ARTIST_BOOST_WEIGHT = 0.25;
const ARTIST_BOOST_DECAY = 0.7;
const CURVE_DETENTS = [CONSENSUS_SNAP, CONVICTION_SNAP];
const DETENT_HOLD_RADIUS = 1.8;
const DETENT_RAMP_RADIUS = 5.0;
const INITIAL_DISPLAY_LIMIT = 25;
const TOLERANCE = 1e-4;
const ISRC_RE = /^[A-Z]{2}[A-Z0-9]{3}\d{7}$/i;
const YT_NOCOOKIE_ORIGIN = "https://www.youtube-nocookie.com";

function applyCurveDetent(rawPos) {
  const x = clamp(rawPos, 0, 100);
  for (const d of CURVE_DETENTS) {
    const diff = x - d;
    const abs = Math.abs(diff);
    if (abs <= DETENT_HOLD_RADIUS) {
      return d;
    }
    if (abs < DETENT_RAMP_RADIUS) {
      const sign = diff < 0 ? -1 : 1;
      const t =
        (abs - DETENT_HOLD_RADIUS) / (DETENT_RAMP_RADIUS - DETENT_HOLD_RADIUS);
      const mappedOffset = 0.51 + t * (DETENT_RAMP_RADIUS - 0.51);
      return clamp(Math.round(d + sign * mappedOffset), 0, 100);
    }
  }
  return clamp(Math.round(x), 0, 100);
}

const CLUSTER_ORDER = [
  "Critical Authority",
  "Tastemakers",
  "Specialists",
  "Mainstream",
];

const THEME_STORAGE_KEY = "stereo-record-theme";
const THEME_MODES = ["auto", "light", "dark"];
const THEME_META_COLORS = {
  dark: "#0a0f17",
  light: "#f3f2ed",
};

function clamp(val, min, max) {
  if (Number.isNaN(val)) return min;
  return Math.min(max, Math.max(min, val));
}

function computeRangePct(val, min, max) {
  return clamp(((Number(val) - Number(min)) / (Number(max) - Number(min))) * 100, 0, 100);
}

function jsRound(val) {
  return Math.floor(val + 0.5);
}

function codepointCmp(a, b) {
  return a < b ? -1 : a > b ? 1 : 0;
}

function normalizeSearchText(text) {
  if (!text) return "";
  return String(text)
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/ø/g, "o")
    .replace(/æ/g, "ae")
    .replace(/œ/g, "oe")
    .replace(/ß/g, "ss")
    .replace(/ł/g, "l")
    .replace(/đ/g, "d");
}

function splitSongGenres(genresStr) {
  if (!genresStr || typeof genresStr !== "string") return [];
  return genresStr
    .split(" · ")
    .map((g) => g.trim())
    .filter(Boolean);
}

function artistGroupKey(song) {
  const aid =
    typeof song?.artist_id === "string" ? song.artist_id.trim() : "";
  if (aid) return `id:${aid}`;
  return `name:${String(song?.artist || "").trim().toLowerCase()}`;
}

function parseBoolQueryParam(rawVal) {
  if (typeof rawVal === "boolean") return rawVal;
  if (typeof rawVal === "number") return rawVal !== 0;
  if (typeof rawVal !== "string") return null;
  const norm = rawVal.trim().toLowerCase();
  if (norm === "1" || norm === "true") return true;
  if (norm === "0" || norm === "false") return false;
  return null;
}

function compareSongItems(a, b, maxScore) {
  const scoreDiff =
    jsRound((b.score / maxScore) * 1e8) -
    jsRound((a.score / maxScore) * 1e8);
  if (scoreDiff !== 0) return scoreDiff;

  const countDiff = b.activeListCount - a.activeListCount;
  if (countDiff !== 0) return countDiff;

  const rankDiff = jsRound(a.minRank * 100.0) - jsRound(b.minRank * 100.0);
  if (rankDiff !== 0) return rankDiff;

  const nameCmp = codepointCmp(
    a.song.name.toLowerCase(),
    b.song.name.toLowerCase(),
  );
  if (nameCmp !== 0) return nameCmp;

  const artistCmp = codepointCmp(
    a.song.artist.toLowerCase(),
    b.song.artist.toLowerCase(),
  );
  if (artistCmp !== 0) return artistCmp;

  return codepointCmp(a.song.id, b.song.id);
}

function debounce(fn, delayMs) {
  let timer = null;
  const wrapped = (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      timer = null;
      fn(...args);
    }, delayMs);
  };
  wrapped.cancel = () => {
    if (timer !== null) {
      clearTimeout(timer);
      timer = null;
    }
  };
  return wrapped;
}

function isValidIsrc(id) {
  return typeof id === "string" && ISRC_RE.test(id);
}

function escapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function safeExternalUrl(rawUrl) {
  if (!rawUrl || typeof rawUrl !== "string") return "";
  try {
    const parsed = new URL(rawUrl.trim());
    if (parsed.protocol === "https:" || parsed.protocol === "http:") {
      return parsed.href;
    }
  } catch {
    return "";
  }
  return "";
}

function escapeCSVField(field) {
  if (field === null || field === undefined) return "";
  const str = String(field);
  if (
    str.includes(",") ||
    str.includes('"') ||
    str.includes("\n") ||
    str.includes("\r")
  ) {
    return '"' + str.replace(/"/g, '""') + '"';
  }
  return str;
}

function toSourceSlug(srcKey) {
  return String(srcKey)
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
}

function hasShadowRank(srcCfg) {
  return (
    srcCfg !== null &&
    srcCfg !== undefined &&
    typeof srcCfg.shadow_rank === "number" &&
    !Number.isNaN(srcCfg.shadow_rank)
  );
}

function formatCurveNumber(val) {
  const roundedInt = Math.round(val);
  if (Math.abs(val - roundedInt) < 1e-4) return String(roundedInt);
  return Number(val.toFixed(1)).toString();
}

function formatRankValue(val) {
  const num = Number(val);
  if (!Number.isFinite(num)) return "";
  if (Number.isInteger(num)) return String(num);
  return String(Number(num.toFixed(4)));
}

function cloneConfig(cfg) {
  return JSON.parse(JSON.stringify(cfg));
}

const CLUSTER_ICON_IDS = {
  "Critical Authority": "icon-cat-authority",
  Tastemakers: "icon-cat-tastemakers",
  Mainstream: "icon-cat-mainstream",
  Specialists: "icon-cat-specialists",
};

function getClusterIconId(clusterKey) {
  return CLUSTER_ICON_IDS[clusterKey] || "";
}

function renderClusterIcon(clusterKey) {
  const iconId = getClusterIconId(clusterKey);
  if (!iconId) return "";
  return `<svg class="cat-icon" aria-hidden="true"><use href="#${iconId}"></use></svg>`;
}

function renderGhostIcon() {
  return `<svg class="ghost-icon" aria-hidden="true"><use href="#icon-ghost"></use></svg>`;
}

function fnv1a32Hex(str) {
  let h = 0x811c9dc5;
  const s = String(str || "");
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return (h >>> 0).toString(16).padStart(8, "0");
}

function slugifyPermalinkPart(str, maxLen) {
  if (!str) return "";
  const folded = normalizeSearchText(str)
    .replace(/ß/g, "ss")
    .replace(/æ/g, "ae")
    .replace(/œ/g, "oe")
    .replace(/ø/g, "o")
    .replace(/ł/g, "l")
    .replace(/đ/g, "d");
  const slug = folded.replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  if (slug.length <= maxLen) return slug;
  const cut = slug.slice(0, maxLen);
  const lastDash = cut.lastIndexOf("-");
  return lastDash >= 12 ? cut.slice(0, lastDash) : cut.replace(/-+$/g, "");
}

function buildBaseSongPermalinkSlug(song) {
  const artistPart = slugifyPermalinkPart(song?.artist, 32);
  const namePart = slugifyPermalinkPart(song?.name, 36);
  const joined = [artistPart, namePart].filter(Boolean).join("-");
  if (joined) return joined;
  const id = String(song?.id || "");
  return isValidIsrc(id) ? id.toLowerCase() : `s-${fnv1a32Hex(id)}`;
}

function getNextDisplayLimit(currentLimit, totalSongs) {
  if (currentLimit < 100) return Math.min(100, totalSongs);
  if (currentLimit < 200) return Math.min(200, totalSongs);
  if (currentLimit < 500) return Math.min(500, totalSongs);
  return totalSongs;
}

function isValidYouTubeId(id) {
  return typeof id === "string" && /^[A-Za-z0-9_-]{6,20}$/.test(id);
}

function pickPrimaryArtistDisplayName(groupSongs) {
  const counts = new Map();
  const soloCounts = new Map();
  const collabRe = /\s+(?:&|feat\.|featuring|with|\+|and|,)\s+/i;
  for (const s of groupSongs) {
    const name = String(s.artist || "").trim();
    if (!name) continue;
    counts.set(name, (counts.get(name) || 0) + 1);
    if (!collabRe.test(name)) {
      soloCounts.set(name, (soloCounts.get(name) || 0) + 1);
    }
  }
  const pool = soloCounts.size > 0 ? soloCounts : counts;
  let best = groupSongs[0]?.artist || "";
  let bestCnt = -1;
  for (const [name, cnt] of pool.entries()) {
    if (cnt > bestCnt) {
      best = name;
      bestCnt = cnt;
    }
  }
  return best;
}

// --- site/js/ranking.js ---
/**
 * Pure Client-Side Ranking Engine (Strict 1:1 Parity with consensus_songs.ranking).
 * Zero DOM dependencies — safe to import directly in Node or browser ES modules.
 */


const RankingEngine = {
  jsRound,

  curveWeight(rank, curvePosition = CONSENSUS_SNAP) {
    const r = Math.max(1.0, Number(rank));
    if (r === 1.0) return 1.0;

    const c = clamp(Number(curvePosition), 0.0, 100.0);
    const s = c / 100.0;
    const om = 1.0 - s;
    const om2 = om * om;
    const s2 = s * s;
    const k = 64.0 * (om2 * om2);
    const p = 1.0 + 2.0 * (s2 * s2 * s2);
    return Math.pow((1.0 + k) / (r + k), p);
  },

  describeCurve(curvePosition) {
    const t = clamp(Number(curvePosition), 0.0, 100.0);
    const w2 = this.curveWeight(2, t);
    const w10 = this.curveWeight(10, t);
    const w50 = this.curveWeight(50, t);
    let label = "Balanced Blend";
    if (t <= 10) label = "Ultra-Broad Consensus";
    else if (t <= 21) label = "Broad Consensus";
    else if (t <= 28) label = "Consensus";
    else if (t <= 58) label = "Balanced Blend";
    else if (t <= 71) label = "Mild Conviction";
    else if (t <= 78) label = "Conviction";
    else if (t <= 89) label = "High Conviction";
    else label = "Pure #1 Obsession";

    return {
      t,
      label,
      pct2: Math.round(w2 * 100),
      pct10: Math.round(w10 * 100),
      pct50: Math.round(w50 * 100),
    };
  },

  compute(songs, config) {
    if (!Array.isArray(songs) || !config || !config.sources) return [];

    const t = clamp(
      Number(config.ranking?.curve_position ?? CONSENSUS_SNAP),
      CONFIG_BOUNDS.ranking.curve_position.min,
      CONFIG_BOUNDS.ranking.curve_position.max,
    );
    const minSrc = Math.round(
      clamp(
        Number(config.ranking?.min_sources ?? 1),
        CONFIG_BOUNDS.ranking.min_sources.min,
        CONFIG_BOUNDS.ranking.min_sources.max,
      ),
    );
    const useArtistBoost = Boolean(config.ranking?.artist_boost);
    const useOnePerArtist = Boolean(config.ranking?.one_per_artist);

    const effectiveWeights = {};
    const effectiveShadows = {};
    for (const [srcKey, srcCfg] of Object.entries(config.sources)) {
      effectiveWeights[srcKey] = clamp(
        Number(srcCfg.weight ?? 0),
        CONFIG_BOUNDS.source_weight.min,
        CONFIG_BOUNDS.source_weight.max,
      );
      effectiveShadows[srcKey] = hasShadowRank(srcCfg)
        ? clamp(
            Number(srcCfg.shadow_rank),
            CONFIG_BOUNDS.shadow_rank.min,
            CONFIG_BOUNDS.shadow_rank.max,
          )
        : null;
    }

    const activeSongs = [];

    for (const song of songs) {
      let baseScore = 0.0;
      let activeCount = 0;
      let minRank = Infinity;
      const details = [];

      for (const citation of song.sources || []) {
        const srcCfg = config.sources[citation.name];
        if (!srcCfg) continue;

        const usesShadow = Boolean(citation.uses_shadow_rank);
        const effRank = usesShadow
          ? Number(effectiveShadows[citation.name])
          : Number(citation.rank);
        if (!Number.isFinite(effRank) || effRank <= 0) continue;

        const weight = effectiveWeights[citation.name];
        const fullName = srcCfg.full_name || citation.name;

        if (weight <= 0.0) {
          details.push({
            name: citation.name,
            full_name: fullName,
            cluster: srcCfg.cluster,
            rank: effRank,
            uses_shadow_rank: usesShadow,
            weight: 0.0,
            decay_value: 0.0,
            contribution: 0.0,
            filtered: true,
          });
          continue;
        }

        activeCount += 1;
        if (effRank < minRank) minRank = effRank;

        const decayVal = this.curveWeight(effRank, t);
        const contrib = weight * decayVal;
        baseScore += contrib;

        details.push({
          name: citation.name,
          full_name: fullName,
          cluster: srcCfg.cluster,
          rank: effRank,
          uses_shadow_rank: usesShadow,
          weight,
          decay_value: decayVal,
          contribution: contrib,
          filtered: false,
        });
      }

      if (activeCount === 0 || baseScore <= 0.0) {
        continue;
      }

      details.sort((a, b) => {
        if (b.contribution !== a.contribution) {
          return b.contribution - a.contribution;
        }
        if (a.rank !== b.rank) {
          return a.rank - b.rank;
        }
        return codepointCmp(a.name, b.name);
      });

      activeSongs.push({
        song,
        baseScore,
        artistBoost: 0.0,
        artistBoostDetails: [],
        rawScore: baseScore,
        score: baseScore,
        activeListCount: activeCount,
        totalListCount: song.list_count,
        minRank,
        sourceDetails: details,
      });
    }

    if (activeSongs.length === 0) return [];

    if (useArtistBoost) {
      let maxBaseScore = 0.0;
      for (const item of activeSongs) {
        if (item.baseScore > maxBaseScore) maxBaseScore = item.baseScore;
      }
      if (maxBaseScore <= 0.0) maxBaseScore = 1.0;

      const byArtist = new Map();
      for (const item of activeSongs) {
        const key = artistGroupKey(item.song);
        let arr = byArtist.get(key);
        if (!arr) {
          arr = [];
          byArtist.set(key, arr);
        }
        arr.push(item);
      }

      for (const group of byArtist.values()) {
        if (group.length < 2) continue;
        group.sort((a, b) => compareSongItems(a, b, maxBaseScore));
        const leadItem = group[0];
        let leadBoost = 0.0;
        const boostDetails = [];
        for (let sibIdx = 0; sibIdx < group.length - 1; sibIdx += 1) {
          const sib = group[sibIdx + 1];
          const decayFactor = Math.pow(ARTIST_BOOST_DECAY, sibIdx);
          const contrib = ARTIST_BOOST_WEIGHT * decayFactor * sib.baseScore;
          leadBoost += contrib;
          boostDetails.push({
            song_id: sib.song.id,
            name: sib.song.name,
            active_list_count: sib.activeListCount,
            base_score: sib.baseScore,
            decay_factor: decayFactor,
            contribution: contrib,
          });
        }
        if (leadBoost > 0.0) {
          leadItem.artistBoost = leadBoost;
          leadItem.artistBoostDetails = boostDetails;
        }
      }
    }

    let eligible = [];
    for (const item of activeSongs) {
      if (item.activeListCount < minSrc) continue;
      item.rawScore = item.baseScore + item.artistBoost;
      item.score = item.rawScore;
      eligible.push(item);
    }

    if (eligible.length === 0) return [];

    let maxRawScore = 0.0;
    for (const item of eligible) {
      if (item.rawScore > maxRawScore) maxRawScore = item.rawScore;
    }
    if (maxRawScore <= 0.0) maxRawScore = 1.0;

    eligible.sort((a, b) => compareSongItems(a, b, maxRawScore));

    if (useOnePerArtist) {
      const seenArtists = new Set();
      const deduped = [];
      for (const item of eligible) {
        const key = artistGroupKey(item.song);
        if (seenArtists.has(key)) continue;
        seenArtists.add(key);
        deduped.push(item);
      }
      eligible = deduped;
      if (eligible.length === 0) return [];

      maxRawScore = 0.0;
      for (const item of eligible) {
        if (item.rawScore > maxRawScore) maxRawScore = item.rawScore;
      }
      if (maxRawScore <= 0.0) maxRawScore = 1.0;
    }

    return eligible.map((item, idx) => ({
      ...item.song,
      rank: idx + 1,
      rawScore: item.rawScore,
      baseScore: item.baseScore,
      artistBoost: item.artistBoost,
      artistBoostDetails: item.artistBoostDetails,
      normalizedScore: item.rawScore / maxRawScore,
      activeListCount: item.activeListCount,
      totalListCount: item.totalListCount,
      minRank: item.minRank,
      sourceDetails: item.sourceDetails,
    }));
  },

  normalizeSearchText,
  splitSongGenres,

  filterRanked(rankedSongs, filters = {}) {
    if (!Array.isArray(rankedSongs)) return [];
    const rawQuery = typeof filters?.query === "string" ? filters.query : "";
    const tokens = normalizeSearchText(rawQuery)
      .split(/\s+/)
      .filter(Boolean);

    const genreIter = filters?.genres || [];
    const genreSet = new Set();
    for (const g of genreIter) {
      const trimmed = typeof g === "string" ? g.trim() : "";
      if (trimmed) genreSet.add(trimmed);
    }

    const listIter = filters?.lists || [];
    const listSet = new Set();
    for (const src of listIter) {
      const trimmed = typeof src === "string" ? src.trim() : "";
      if (trimmed) listSet.add(trimmed);
    }

    if (tokens.length === 0 && genreSet.size === 0 && listSet.size === 0) {
      return rankedSongs.slice();
    }

    return rankedSongs.filter((song) => {
      if (tokens.length > 0) {
        const haystack =
          typeof song._normalizedHaystack === "string"
            ? song._normalizedHaystack
            : normalizeSearchText(
                `${song.name || ""} ${song.artist || ""} ${song.genres || ""}`,
              );
        for (const tok of tokens) {
          if (!haystack.includes(tok)) return false;
        }
      }

      if (genreSet.size > 0) {
        const songGenres = Array.isArray(song._genreTags)
          ? song._genreTags
          : splitSongGenres(song.genres);
        let matchedGenre = false;
        for (const g of songGenres) {
          if (genreSet.has(g)) {
            matchedGenre = true;
            break;
          }
        }
        if (!matchedGenre) return false;
      }

      if (listSet.size > 0) {
        let matchedList = false;
        for (const cit of song.sources || []) {
          if (listSet.has(cit.name)) {
            matchedList = true;
            break;
          }
        }
        if (!matchedList) return false;
      }

      return true;
    });
  },
};

// --- site/js/state.js ---
/**
 * Shared application state, cached DOM element references, and modal/tooltip DOM helpers.
 */


let APP_DATA = null;

const STATE = {
  config: null,
  rankedSongs: [],
  songs: [],
  totalSongs: 0,
  maxRankedSlot: {},
  canonicalGenreLookup: new Map(),
  availableYears: [],
  displayLimit: INITIAL_DISPLAY_LIMIT,
  themeMode: "auto",
  filterPanelOpen: false,
  openFilterPopover: null,
  filters: {
    query: "",
    genres: new Set(),
    lists: new Set(),
  },
  youtube: { count: 50, preference: "videos" },
  download: { count: 100, selectAll: false, downloaded: false },
  lastDownloadSongsSig: "",
  openReviewsSongId: null,
  openReviewsTargetSource: null,
  openStatsSongId: null,
  yearDataAllLists: false,
  activeView: "ranking",
  lastRankingScrollY: 0,
  lastRankingDisplayLimit: INITIAL_DISPLAY_LIMIT,
  yearDataCache: null,
  crossYearSidecar: undefined,
  crossYearFetchPromise: null,
  crossYearByYear: {},
  crossYearFetchPromises: {},
  liveBarOpen: false,
  player: {
    open: false,
    mode: "card",
    docked: false,
    landscapeDismissed: false,
    songId: null,
    songSnapshot: null,
    lastKnownRank: 1,
    embedId: "",
    candidateIdx: 0,
    isPlaying: false,
    bridgeReady: false,
    hasPlayedInIframe: false,
    failedSongIds: new Set(),
    consecutiveErrors: 0,
  },
};

const UI = {
  siteTitle: document.getElementById("site-title"),
  brandMark: document.querySelector(".brand-mark"),
  yearPillBtn: document.getElementById("site-year-pill"),
  headerYearMenu: document.getElementById("header-year-menu"),
  rankingView: document.getElementById("ranking-view"),
  songList: document.getElementById("song-list"),
  loadMoreBtn: document.getElementById("load-more"),
  toggleSearchBtn: document.getElementById("toggle-search"),
  filterDeck: document.getElementById("filter-deck"),
  searchBox: document.getElementById("search-box"),
  searchInput: document.getElementById("search-input"),
  searchClearBtn: document.getElementById("search-clear-btn"),
  genreWrap: document.getElementById("genre-picker-wrap"),
  genreTrigger: document.getElementById("genre-trigger"),
  genreBadge: document.getElementById("genre-badge"),
  genrePopover: document.getElementById("genre-popover"),
  genreFilterInput: document.getElementById("genre-filter-input"),
  genreClearBtn: document.getElementById("genre-clear-btn"),
  genreOptionsList: document.getElementById("genre-options-list"),
  listWrap: document.getElementById("list-picker-wrap"),
  listTrigger: document.getElementById("list-trigger"),
  listBadge: document.getElementById("list-badge"),
  listPopover: document.getElementById("list-popover"),
  listFilterInput: document.getElementById("list-filter-input"),
  listClearBtn: document.getElementById("list-clear-btn"),
  listOptionsList: document.getElementById("list-options-list"),
  activeFiltersRow: document.getElementById("active-filters-row"),
  filterResultCount: document.getElementById("filter-result-count"),
  activeChipsWrap: document.getElementById("active-chips-wrap"),
  clearAllFiltersBtn: document.getElementById("clear-all-filters-btn"),
  tunedBanner: document.getElementById("tuned-banner"),
  tunedBannerSummary: document.getElementById("tuned-banner-summary"),
  openTuneBtn: document.getElementById("open-tune"),
  openTuneLabel: document.getElementById("open-tune-label"),
  viewRankingBtn: document.getElementById("view-ranking-btn"),
  hamburgerBtn: document.getElementById("hamburger-btn"),
  hamburgerMenu: document.getElementById("hamburger-menu"),
  miniPlayer: document.getElementById("mini-player"),
  miniPlayerFrameWrap: document.getElementById("mini-player-frame-wrap"),
  miniPlayerStageJump: document.getElementById("mini-player-stage-jump"),
  miniPlayerMeta: document.getElementById("mini-player-meta"),
  miniPlayerRank: document.getElementById("mini-player-rank"),
  miniPlayerTitle: document.getElementById("mini-player-title"),
  miniPlayerArtist: document.getElementById("mini-player-artist"),
  miniPlayerStatus: document.getElementById("mini-player-status"),
  miniPlayerPrev: document.getElementById("mini-player-prev"),
  miniPlayerPlayPause: document.getElementById("mini-player-playpause"),
  miniPlayerPlayPauseIcon: document.getElementById(
    "mini-player-playpause-icon",
  ),
  miniPlayerNext: document.getElementById("mini-player-next"),
  miniPlayerLocate: document.getElementById("mini-player-locate"),
  miniPlayerCollapse: document.getElementById("mini-player-collapse"),
  miniPlayerClose: document.getElementById("mini-player-close"),
  tuneModal: document.getElementById("modal-tune"),
  tuneContent: document.getElementById("tune-content"),
  statsModal: document.getElementById("modal-stats"),
  statsSubtitle: document.getElementById("stats-song-subtitle"),
  statsContent: document.getElementById("stats-content"),
  reviewsModal: document.getElementById("modal-reviews"),
  reviewsSubtitle: document.getElementById("reviews-song-subtitle"),
  reviewsContent: document.getElementById("reviews-content"),
  youtubeModal: document.getElementById("modal-youtube"),
  youtubeSubtitle: document.getElementById("youtube-subtitle"),
  youtubeContent: document.getElementById("youtube-content"),
  youtubeFooter: document.getElementById("youtube-footer"),
  downloadModal: document.getElementById("modal-download"),
  downloadSubtitle: document.getElementById("download-subtitle"),
  downloadContent: document.getElementById("download-content"),
  downloadFooter: document.getElementById("download-footer"),
  yearDataView: document.getElementById("year-data-view"),
  yearDataContent: document.getElementById("year-data-content"),
  aboutModal: document.getElementById("modal-about"),
  liveBar: document.getElementById("live-tune-bar"),
  liveSlider: document.getElementById("live-curve-slider"),
  liveHud: document.getElementById("live-curve-hud"),
  liveVal: document.getElementById("live-curve-val"),
  liveSummary: document.getElementById("live-curve-summary"),
  liveResetBtn: document.getElementById("live-tune-reset"),
  fixedBtt: document.getElementById("fixed-btt"),
};

function setAppData(data) {
  APP_DATA = data;
}

function pointerRawCurveValue(sliderEl, clientX) {
  const rect = sliderEl.getBoundingClientRect();
  const rootPx =
    parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
  const thumbHalf = 0.425 * rootPx;
  const usable = Math.max(1, rect.width - thumbHalf * 2);
  return clamp(((clientX - rect.left - thumbHalf) / usable) * 100, 0, 100);
}

function syncRangeFill(el) {
  if (!el) return;
  const pct = computeRangePct(el.value, el.min || 0, el.max || 100);
  el.style.setProperty("--range-pct", `${pct.toFixed(2)}%`);
}

function hasActiveViewFilters(filters = STATE.filters) {
  if (!filters) return false;
  return (
    Boolean(String(filters.query || "").trim()) ||
    (filters.genres?.size || 0) > 0 ||
    (filters.lists?.size || 0) > 0
  );
}

function closeOpenTooltips(except = null) {
  document.querySelectorAll("[data-tooltip-open='true']").forEach((el) => {
    if (el !== except) {
      el.removeAttribute("data-tooltip-open");
    }
  });
}

function syncScrollbarCompensation() {
  if (document.querySelector("dialog[open]")) return;
  const sbw = Math.max(
    0,
    window.innerWidth - document.documentElement.clientWidth,
  );
  document.documentElement.style.setProperty("--scrollbar-comp", `${sbw}px`);
}

function openModalDialog(dlg, { returnFocusEl = document.activeElement } = {}) {
  if (!dlg) return;
  if (!dlg.open) {
    syncScrollbarCompensation();
    dlg._returnFocusEl = returnFocusEl || null;
    dlg._suppressReturnFocus = false;
    dlg.showModal();
  }
}

function syncDynamicTooltipPlacement(el) {
  if (!el || !el.classList.contains("acclaim-badge")) return;
  const rect = el.getBoundingClientRect();
  const vw = window.innerWidth || document.documentElement.clientWidth || 0;
  if (vw <= 0) return;
  const centerX = (rect.left + rect.right) / 2;
  const halfTipEstimate = Math.min(172, vw * 0.34);
  if (centerX - halfTipEstimate < 12) {
    el.setAttribute("data-placement", "top-start");
  } else if (centerX + halfTipEstimate > vw - 12) {
    el.setAttribute("data-placement", "top-end");
  } else {
    el.removeAttribute("data-placement");
  }
}

async function writeTextToClipboard(text) {
  let copied = false;
  if (
    navigator.clipboard &&
    typeof navigator.clipboard.writeText === "function"
  ) {
    try {
      await navigator.clipboard.writeText(text);
      copied = true;
    } catch {
      copied = false;
    }
  }

  if (!copied) {
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.top = "-9999px";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      copied = Boolean(document.execCommand?.("copy"));
      document.body.removeChild(ta);
    } catch {
      copied = false;
    }
  }
  return copied;
}

function closeHamburgerMenu() {
  if (UI.hamburgerMenu) UI.hamburgerMenu.hidden = true;
  if (UI.hamburgerBtn) UI.hamburgerBtn.setAttribute("aria-expanded", "false");
}

function closeHeaderYearMenu() {
  if (UI.headerYearMenu) UI.headerYearMenu.hidden = true;
  if (UI.yearPillBtn) UI.yearPillBtn.setAttribute("aria-expanded", "false");
}

function dismissActiveDialogTooltips(dlg) {
  if (!dlg || !dlg.open) return false;
  let dismissed = false;
  dlg
    .querySelectorAll("[data-tooltip][data-tooltip-open='true']")
    .forEach((el) => {
      el.removeAttribute("data-tooltip-open");
      el.setAttribute("data-tooltip-dismissed", "true");
      dismissed = true;
    });
  const activeEl = document.activeElement;
  if (
    activeEl &&
    dlg.contains(activeEl) &&
    activeEl.matches?.("[data-tooltip]:not([data-tooltip-dismissed='true'])")
  ) {
    activeEl.removeAttribute("data-tooltip-open");
    activeEl.setAttribute("data-tooltip-dismissed", "true");
    dismissed = true;
  }
  return dismissed;
}

// --- site/js/url-state.js ---
/**
 * Sparse URL query-string state sync, theme mode persistence, and #artist-song permalinks.
 */


function isRankingCustomized(config = STATE.config) {
  if (!APP_DATA || !config) return false;
  const defaults = APP_DATA.config;

  if (
    Math.abs(
      config.ranking.curve_position - defaults.ranking.curve_position,
    ) > TOLERANCE
  ) {
    return true;
  }

  if (config.ranking.min_sources !== defaults.ranking.min_sources) {
    return true;
  }

  if (
    Boolean(config.ranking.artist_boost) !==
    Boolean(defaults.ranking.artist_boost)
  ) {
    return true;
  }

  if (
    Boolean(config.ranking.one_per_artist) !==
    Boolean(defaults.ranking.one_per_artist)
  ) {
    return true;
  }

  for (const [srcKey, currentSrc] of Object.entries(config.sources)) {
    const defaultSrc = defaults.sources[srcKey];
    if (!defaultSrc) continue;

    if (Math.abs(currentSrc.weight - defaultSrc.weight) > TOLERANCE) {
      return true;
    }

    if (
      hasShadowRank(defaultSrc) &&
      Math.abs(currentSrc.shadow_rank - defaultSrc.shadow_rank) > TOLERANCE
    ) {
      return true;
    }
  }

  return false;
}

function syncStateFromURL(defaultConfig, totalSongCount) {
  const config = cloneConfig(defaultConfig);
  config.ranking.artist_boost = Boolean(config.ranking.artist_boost);
  config.ranking.one_per_artist = Boolean(config.ranking.one_per_artist);
  const params = new URLSearchParams(window.location.search);

  if (params.has("n")) {
    const rawN = params.get("n").trim().toLowerCase();
    if (rawN === "all") {
      STATE.displayLimit = totalSongCount;
    } else {
      const parsedN = parseInt(rawN, 10);
      if (Number.isFinite(parsedN) && parsedN > 0) {
        STATE.displayLimit = Math.min(totalSongCount, parsedN);
      }
    }
  } else {
    STATE.displayLimit = INITIAL_DISPLAY_LIMIT;
  }

  if (params.has("curve")) {
    const val = parseFloat(params.get("curve"));
    if (Number.isFinite(val)) {
      config.ranking.curve_position = Math.round(
        clamp(
          val,
          CONFIG_BOUNDS.ranking.curve_position.min,
          CONFIG_BOUNDS.ranking.curve_position.max,
        ),
      );
    }
  }

  if (params.has("min_sources")) {
    const val = parseInt(params.get("min_sources"), 10);
    if (Number.isFinite(val)) {
      config.ranking.min_sources = Math.round(
        clamp(
          val,
          CONFIG_BOUNDS.ranking.min_sources.min,
          CONFIG_BOUNDS.ranking.min_sources.max,
        ),
      );
    }
  }

  if (params.has("artist_boost")) {
    const parsed = parseBoolQueryParam(params.get("artist_boost"));
    if (parsed !== null) {
      config.ranking.artist_boost = parsed;
    }
  }

  if (params.has("one_per_artist")) {
    const parsed = parseBoolQueryParam(params.get("one_per_artist"));
    if (parsed !== null) {
      config.ranking.one_per_artist = parsed;
    }
  }

  for (const [srcKey, srcCfg] of Object.entries(config.sources)) {
    const slug = toSourceSlug(srcKey);
    const weightKey = `w_${slug}`;
    const shadowKey = `sr_${slug}`;

    if (params.has(weightKey)) {
      const val = parseFloat(params.get(weightKey));
      if (Number.isFinite(val)) {
        srcCfg.weight = Number(
          clamp(
            val,
            CONFIG_BOUNDS.source_weight.min,
            CONFIG_BOUNDS.source_weight.max,
          ).toFixed(2),
        );
      }
    }

    if (hasShadowRank(srcCfg) && params.has(shadowKey)) {
      const val = parseFloat(params.get(shadowKey));
      if (Number.isFinite(val)) {
        srcCfg.shadow_rank = Number(
          clamp(
            val,
            CONFIG_BOUNDS.shadow_rank.min,
            CONFIG_BOUNDS.shadow_rank.max,
          ).toFixed(1),
        );
      }
    }
  }

  STATE.filters.query = (params.get("q") || "").trim();
  STATE.filters.genres.clear();
  STATE.filters.lists.clear();

  for (const rawGenre of params.getAll("genre")) {
    const trimmed = String(rawGenre || "").trim();
    if (!trimmed) continue;
    const canonical =
      STATE.canonicalGenreLookup.get(trimmed.toLowerCase()) || trimmed;
    STATE.filters.genres.add(canonical);
  }

  const sourceKeyLookup = new Map(
    Object.keys(config.sources).map((k) => [k.toLowerCase(), k]),
  );
  for (const rawList of params.getAll("list")) {
    const trimmed = String(rawList || "").trim();
    if (!trimmed) continue;
    const canonicalSrc = sourceKeyLookup.get(trimmed.toLowerCase());
    if (canonicalSrc) {
      STATE.filters.lists.add(canonicalSrc);
    }
  }

  STATE.filterPanelOpen = hasActiveViewFilters();
  if (UI.searchInput) {
    UI.searchInput.value = STATE.filters.query;
  }

  return config;
}

function detectSystemSkin() {
  return window.matchMedia?.("(prefers-color-scheme: light)")?.matches
    ? "light"
    : "dark";
}

function resolveSkinForMode(mode = STATE.themeMode) {
  return mode === "light" || mode === "dark" ? mode : detectSystemSkin();
}

function syncThemeControlsUI() {
  const mode = STATE.themeMode;
  const detectedLabel = detectSystemSkin() === "light" ? "Light" : "Dark";
  document
    .querySelectorAll("#hamburger-menu [data-action='set-theme']")
    .forEach((btn) => {
      const btnMode = btn.dataset.theme;
      const isSelected = btnMode === mode;
      btn.classList.toggle("is-active", isSelected);
      btn.setAttribute("aria-checked", isSelected ? "true" : "false");
      btn.setAttribute("tabindex", isSelected ? "0" : "-1");
      if (btnMode === "auto") {
        btn.setAttribute(
          "title",
          `Match system setting (currently ${detectedLabel} mode)`,
        );
      } else if (btnMode === "light") {
        btn.setAttribute("title", "Use Light mode");
      } else if (btnMode === "dark") {
        btn.setAttribute("title", "Use Dark mode");
      }
    });
}

function applyThemeMode(mode, { persist = false } = {}) {
  const normalized = THEME_MODES.includes(mode) ? mode : "auto";
  STATE.themeMode = normalized;
  const resolvedSkin = resolveSkinForMode(normalized);
  document.documentElement.setAttribute("data-skin", resolvedSkin);

  const metaTheme = document.querySelector('meta[name="theme-color"]');
  if (metaTheme) {
    metaTheme.setAttribute(
      "content",
      THEME_META_COLORS[resolvedSkin] || THEME_META_COLORS.dark,
    );
  }

  if (persist) {
    try {
      if (normalized === "auto") {
        window.localStorage.removeItem(THEME_STORAGE_KEY);
      } else {
        window.localStorage.setItem(THEME_STORAGE_KEY, normalized);
      }
    } catch {
      // Ignore storage errors in strict privacy modes.
    }
  }

  syncThemeControlsUI();
}

function initThemeMode() {
  let initialMode = "auto";
  try {
    const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (stored === "light" || stored === "dark") {
      initialMode = stored;
    }
  } catch {
    // Fall back to automatic OS detection (defaulting to Dark).
  }
  applyThemeMode(initialMode, { persist: false });
}

function saveHistoryScrollPosition() {
  try {
    const curState =
      window.history.state && typeof window.history.state === "object"
        ? window.history.state
        : {};
    window.history.replaceState(
      { ...curState, scrollY: window.scrollY },
      "",
      `${window.location.pathname}${window.location.search}`,
    );
  } catch {
    // Ignore history errors on local file:// URLs.
  }
}

function isYearInDataPath(pathname = window.location.pathname) {
  return /\/year-in-data(?:\/index\.html)?\/?$/.test(pathname || "");
}

function getRankingPathname(pathname = window.location.pathname) {
  const withoutIndex = String(pathname || "/").replace(/\/index\.html$/i, "/");
  const stripped = withoutIndex.replace(/\/?year-in-data\/?$/, "");
  if (!stripped) return "/";
  return stripped.endsWith("/") ? stripped : `${stripped}/`;
}

function getYearInDataPathname(year = APP_DATA?.year) {
  const pathMatch = window.location.pathname.match(/^\/(\d{4})(?:\/|$)/);
  const activeYear = pathMatch ? pathMatch[1] : String(year || 2026);
  return `/${encodeURIComponent(activeYear)}/year-in-data/`;
}

function syncDocumentMeta(isYearDataOpen = STATE.activeView === "year-data") {
  const year = APP_DATA?.year || 2026;
  const pageTitle = isYearDataOpen
    ? `The Stereo Record · ${year} Year in Data`
    : `The Stereo Record · Best Songs ${year}`;
  const songCount = APP_DATA?.songs?.length || 0;
  const sourceCount = Object.keys(APP_DATA?.config?.sources || {}).length;
  const pageDescription = isYearDataOpen
    ? `Explore ${songCount.toLocaleString("en-US")} cited songs across ${sourceCount} critic lists, top ${year} artists, publication overlap, curve risers, and genre trends on The Stereo Record.`
    : `Explore the top songs of ${year} aggregated across music publications and tune the ranking curve and source weights yourself.`;
  const canonicalHref = isYearDataOpen
    ? `https://www.thestereorecord.com/${encodeURIComponent(year)}/year-in-data/`
    : `https://www.thestereorecord.com/${encodeURIComponent(year)}/`;

  document.title = pageTitle;
  document
    .querySelector('link[rel="canonical"]')
    ?.setAttribute("href", canonicalHref);
  document
    .querySelector('meta[name="description"]')
    ?.setAttribute("content", pageDescription);
  document
    .querySelector('meta[property="og:url"]')
    ?.setAttribute("content", canonicalHref);
  document
    .querySelector('meta[property="og:title"]')
    ?.setAttribute("content", pageTitle);
  document
    .querySelector('meta[property="og:description"]')
    ?.setAttribute("content", pageDescription);
  document
    .querySelector('meta[name="twitter:url"]')
    ?.setAttribute("content", canonicalHref);
  document
    .querySelector('meta[name="twitter:title"]')
    ?.setAttribute("content", pageTitle);
  document
    .querySelector('meta[name="twitter:description"]')
    ?.setAttribute("content", pageDescription);
}

function appendCustomTuningParams(params, config = STATE.config) {
  if (!APP_DATA || !config) return params;
  const defaults = APP_DATA.config;

  if (
    Math.abs(
      config.ranking.curve_position - defaults.ranking.curve_position,
    ) > TOLERANCE
  ) {
    params.set("curve", formatCurveNumber(config.ranking.curve_position));
  }

  if (config.ranking.min_sources !== defaults.ranking.min_sources) {
    params.set("min_sources", String(config.ranking.min_sources));
  }

  if (
    Boolean(config.ranking.artist_boost) !==
    Boolean(defaults.ranking.artist_boost)
  ) {
    params.set("artist_boost", config.ranking.artist_boost ? "1" : "0");
  }

  if (
    Boolean(config.ranking.one_per_artist) !==
    Boolean(defaults.ranking.one_per_artist)
  ) {
    params.set("one_per_artist", config.ranking.one_per_artist ? "1" : "0");
  }

  for (const [srcKey, srcCfg] of Object.entries(config.sources)) {
    const defaultSrc = defaults.sources[srcKey];
    if (!defaultSrc) continue;
    const slug = toSourceSlug(srcKey);

    if (Math.abs(srcCfg.weight - defaultSrc.weight) > TOLERANCE) {
      params.set(`w_${slug}`, srcCfg.weight.toFixed(2));
    }

    if (
      hasShadowRank(defaultSrc) &&
      Math.abs(srcCfg.shadow_rank - defaultSrc.shadow_rank) > TOLERANCE
    ) {
      params.set(`sr_${slug}`, Number(srcCfg.shadow_rank.toFixed(1)).toString());
    }
  }

  return params;
}

function getSongPermalinkSlug(songOrId) {
  if (!songOrId) return "";
  if (typeof songOrId === "object") {
    if (songOrId._permalinkSlug) return songOrId._permalinkSlug;
    if (songOrId.id && STATE.slugBySongId?.has(songOrId.id)) {
      return STATE.slugBySongId.get(songOrId.id);
    }
    return buildBaseSongPermalinkSlug(songOrId);
  }
  const id = String(songOrId);
  if (STATE.slugBySongId?.has(id)) {
    return STATE.slugBySongId.get(id);
  }
  const found = (APP_DATA?.songs || []).find((s) => s.id === id);
  return found ? getSongPermalinkSlug(found) : encodeURIComponent(id);
}

function buildSongPermalinkPrefix(config = STATE.config) {
  const params = appendCustomTuningParams(new URLSearchParams(), config);
  const qs = params.toString();
  const basePath = getRankingPathname();
  return qs ? `${basePath}?${qs}` : basePath;
}

function buildSongPermalinkHref(songOrId, config = STATE.config) {
  return `${buildSongPermalinkPrefix(config)}#${getSongPermalinkSlug(songOrId)}`;
}

function updateURL(
  config = STATE.config,
  {
    historyMethod = "replaceState",
    forceRankingPath = false,
    forceYearDataPath = false,
    state = null,
    hash = "",
  } = {},
) {
  if (!APP_DATA || !config) return;
  debouncedUpdateURL.cancel();
  const params = new URLSearchParams();

  if (STATE.displayLimit !== INITIAL_DISPLAY_LIMIT) {
    if (
      (APP_DATA.songs.length > 0 &&
        STATE.displayLimit >= APP_DATA.songs.length) ||
      (STATE.songs.length > INITIAL_DISPLAY_LIMIT &&
        STATE.displayLimit >= STATE.songs.length)
    ) {
      params.set("n", "all");
    } else {
      params.set("n", String(STATE.displayLimit));
    }
  }

  const trimmedQuery = STATE.filters.query.trim();
  if (trimmedQuery) {
    params.set("q", trimmedQuery);
  }
  for (const g of Array.from(STATE.filters.genres).sort(codepointCmp)) {
    params.append("genre", g);
  }
  for (const l of Array.from(STATE.filters.lists).sort(codepointCmp)) {
    params.append("list", l);
  }

  appendCustomTuningParams(params, config);

  const useYearDataPath =
    forceYearDataPath ||
    (!forceRankingPath && STATE.activeView === "year-data");
  const targetPathname = useYearDataPath
    ? getYearInDataPathname()
    : getRankingPathname();
  const qs = params.toString();
  const normalizedHash = hash
    ? hash.startsWith("#")
      ? hash
      : `#${hash}`
    : "";
  const newUrl = `${qs ? `${targetPathname}?${qs}` : targetPathname}${normalizedHash}`;
  const nextState =
    state !== null
      ? state
      : historyMethod === "replaceState" &&
          window.history.state &&
          typeof window.history.state === "object"
        ? window.history.state
        : { scrollY: window.scrollY };
  try {
    window.history[historyMethod](nextState, "", newUrl);
  } catch {
    // Ignore history errors when opened from local file:// URLs.
  }
}

const debouncedUpdateURL = debounce(() => updateURL(STATE.config), 140);

let copyLinkFeedbackTimer = null;
let copySongLinkFeedbackTimer = null;
let hashHighlightTimer = null;
let hashAnchorSettleTimer = null;
const HASH_SCROLL_CLEAR_PX = 120;

function disarmHashClearOnScrollAway() {
  if (hashAnchorSettleTimer) {
    clearTimeout(hashAnchorSettleTimer);
    hashAnchorSettleTimer = null;
  }
  STATE.hashAnchorScrollY = null;
  STATE.hashAnchorReady = false;
}

function armHashClearOnScrollAway({ smooth = false } = {}) {
  disarmHashClearOnScrollAway();
  const settleMs = smooth ? 650 : 120;
  hashAnchorSettleTimer = setTimeout(() => {
    hashAnchorSettleTimer = null;
    if (!parseSongIdFromHash()) return;
    STATE.hashAnchorScrollY = window.scrollY;
    STATE.hashAnchorReady = true;
  }, settleMs);
}

function clearCopyLinkFeedback() {
  if (copyLinkFeedbackTimer) {
    clearTimeout(copyLinkFeedbackTimer);
    copyLinkFeedbackTimer = null;
  }
  document
    .querySelectorAll("[data-action='copy-ranking-link']")
    .forEach((btn) => {
      btn.classList.remove("is-copied");
      const labelEl = btn.querySelector(".copy-link-label");
      if (labelEl) labelEl.textContent = "Copy link";
      const useEl = btn.querySelector(".copy-link-icon-use");
      if (useEl) useEl.setAttribute("href", "#icon-link");
    });
}

function clearCopySongLinkFeedback() {
  if (copySongLinkFeedbackTimer) {
    clearTimeout(copySongLinkFeedbackTimer);
    copySongLinkFeedbackTimer = null;
  }
  document
    .querySelectorAll("[data-action='copy-song-link']")
    .forEach((btn) => {
      btn.classList.remove("is-copied");
      const labelEl = btn.querySelector(".copy-link-label");
      if (labelEl) labelEl.textContent = "Copy song link";
      const useEl = btn.querySelector(".copy-link-icon-use");
      if (useEl) useEl.setAttribute("href", "#icon-link");
    });
}

async function copyRankingLink(triggerBtn = null) {
  updateURL(STATE.config);
  const shareUrl = window.location.href;
  const copied = await writeTextToClipboard(shareUrl);
  if (!copied) return false;

  if (copyLinkFeedbackTimer) {
    clearTimeout(copyLinkFeedbackTimer);
    copyLinkFeedbackTimer = null;
  }

  const targets = triggerBtn
    ? [triggerBtn]
    : Array.from(document.querySelectorAll("[data-action='copy-ranking-link']"));
  for (const btn of targets) {
    btn.classList.add("is-copied");
    const labelEl = btn.querySelector(".copy-link-label");
    if (labelEl) labelEl.textContent = "Copied!";
    const useEl = btn.querySelector(".copy-link-icon-use");
    if (useEl) useEl.setAttribute("href", "#icon-check");
  }

  copyLinkFeedbackTimer = setTimeout(() => {
    clearCopyLinkFeedback();
  }, 1800);
  return true;
}

async function copySongLink(triggerBtn = null) {
  const songId = STATE.openStatsSongId;
  if (!songId || !APP_DATA || !STATE.config) return false;
  const shareUrl = new URL(
    buildSongPermalinkHref(songId, STATE.config),
    window.location.origin,
  ).toString();
  const copied = await writeTextToClipboard(shareUrl);
  if (!copied) return false;

  if (copySongLinkFeedbackTimer) {
    clearTimeout(copySongLinkFeedbackTimer);
    copySongLinkFeedbackTimer = null;
  }

  const targets = triggerBtn
    ? [triggerBtn]
    : Array.from(document.querySelectorAll("[data-action='copy-song-link']"));
  for (const btn of targets) {
    btn.classList.add("is-copied");
    const labelEl = btn.querySelector(".copy-link-label");
    if (labelEl) labelEl.textContent = "Copied!";
    const useEl = btn.querySelector(".copy-link-icon-use");
    if (useEl) useEl.setAttribute("href", "#icon-check");
  }

  copySongLinkFeedbackTimer = setTimeout(() => {
    clearCopySongLinkFeedback();
  }, 1800);
  return true;
}

function clearHashTargetHighlight() {
  if (hashHighlightTimer) {
    clearTimeout(hashHighlightTimer);
    hashHighlightTimer = null;
  }
  STATE.highlightedSongId = null;
  STATE.highlightedSongUntil = 0;
  UI.songList
    ?.querySelectorAll("article.song-card.is-hash-target")
    .forEach((el) => el.classList.remove("is-hash-target"));
}

function highlightSongCard(songId, durationMs = 2400) {
  clearHashTargetHighlight();
  if (!songId) return;
  STATE.highlightedSongId = songId;
  STATE.highlightedSongUntil = Date.now() + durationMs;
  const cardEl = UI.songList?.querySelector(
    `article.song-card[data-song-id="${CSS.escape(songId)}"]`,
  );
  cardEl?.classList.add("is-hash-target");
  hashHighlightTimer = setTimeout(() => {
    clearHashTargetHighlight();
  }, durationMs);
}

function parseSongIdFromHash(rawHash = window.location.hash) {
  if (typeof rawHash !== "string" || !rawHash.startsWith("#")) return "";
  const rawToken = rawHash.slice(1).trim();
  if (!rawToken || !APP_DATA?.songs) return "";
  let decoded = rawToken;
  try {
    decoded = decodeURIComponent(rawToken);
  } catch {
    decoded = rawToken;
  }
  const lower = decoded.toLowerCase();
  if (STATE.songIdBySlug?.has(lower)) {
    return STATE.songIdBySlug.get(lower);
  }
  const exact = APP_DATA.songs.find((s) => s.id === decoded);
  if (exact) return exact.id;
  const ci = APP_DATA.songs.find((s) => s.id.toLowerCase() === lower);
  return ci ? ci.id : "";
}

function revealSongFromHash({ isInitialLoad = false, scroll = true } = {}) {
  if (!APP_DATA || !STATE.config) return false;
  const songId = parseSongIdFromHash();
  if (!songId) {
    disarmHashClearOnScrollAway();
    clearHashTargetHighlight();
    return false;
  }

  let exclusionsCleared = false;
  let idx = STATE.songs.findIndex((s) => s.id === songId);
  if (idx === -1) {
    if (
      STATE.filters.query ||
      STATE.filters.genres.size > 0 ||
      STATE.filters.lists.size > 0 ||
      STATE.config.ranking?.min_sources > 1
    ) {
      STATE.filters.query = "";
      if (UI.searchInput) UI.searchInput.value = "";
      STATE.filters.genres.clear();
      STATE.filters.lists.clear();
      if (STATE.config.ranking?.min_sources > 1) {
        STATE.config.ranking.min_sources = 1;
      }
      exclusionsCleared = true;
      render();
      if (UI.tuneModal?.open) renderSettingsUI();
      idx = STATE.songs.findIndex((s) => s.id === songId);
    }
  }
  if (idx === -1) {
    const rawSong = (APP_DATA.songs || []).find((s) => s.id === songId);
    if (rawSong) {
      let changed = false;
      if (STATE.config.ranking?.one_per_artist) {
        STATE.config.ranking.one_per_artist = false;
        changed = true;
      }
      const cites = rawSong.sources || [];
      const hasActiveSource = cites.some(
        (cit) => Number(STATE.config.sources?.[cit.name]?.weight) > 0,
      );
      if (!hasActiveSource) {
        for (const cit of cites) {
          const defaultWeight = APP_DATA.config?.sources?.[cit.name]?.weight;
          if (
            STATE.config.sources?.[cit.name] &&
            typeof defaultWeight === "number" &&
            defaultWeight > 0
          ) {
            STATE.config.sources[cit.name].weight = defaultWeight;
            changed = true;
          }
        }
      }
      if (changed) {
        exclusionsCleared = true;
        render();
        if (UI.tuneModal?.open) renderSettingsUI();
        idx = STATE.songs.findIndex((s) => s.id === songId);
      }
    }
  }

  if (idx === -1) return false;

  if (idx >= STATE.displayLimit) {
    STATE.displayLimit = Math.min(
      STATE.songs.length,
      idx < 100 ? 100 : idx < 200 ? 200 : idx < 500 ? 500 : STATE.songs.length,
    );
    render();
  }

  if (STATE.activeView === "year-data") {
    setViewMode("ranking", { pushHistory: false, scrollToTarget: false });
  }

  if (exclusionsCleared) {
    updateURL(STATE.config, {
      forceRankingPath: true,
      hash: `#${getSongPermalinkSlug(songId)}`,
    });
  }

  const cardEl = UI.songList?.querySelector(
    `article.song-card[data-song-id="${CSS.escape(songId)}"]`,
  );
  const prefersReduced =
    window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
  const useSmooth = Boolean(scroll && !isInitialLoad && !prefersReduced);
  if (cardEl && scroll) {
    cardEl.scrollIntoView({
      behavior: useSmooth ? "smooth" : "instant",
      block: "center",
    });
    STATE.lastRankingScrollY = window.scrollY;
    STATE.lastRankingDisplayLimit = STATE.displayLimit;
  }
  highlightSongCard(songId);
  armHashClearOnScrollAway({ smooth: useSmooth });
  return true;
}

function summarizeCustomRanking(config = STATE.config) {
  if (!APP_DATA || !config) return "";
  const defaults = APP_DATA.config;
  const parts = [];

  if (
    Math.abs(
      config.ranking.curve_position - defaults.ranking.curve_position,
    ) > TOLERANCE
  ) {
    const curveVal = config.ranking.curve_position;
    const info = RankingEngine.describeCurve(curveVal);
    parts.push(`${info.label} (${formatCurveNumber(curveVal)})`);
  }

  if (
    Boolean(config.ranking.artist_boost) !==
    Boolean(defaults.ranking.artist_boost)
  ) {
    parts.push(
      config.ranking.artist_boost ? "Acclaim Boost" : "Acclaim Boost off",
    );
  }

  if (
    Boolean(config.ranking.one_per_artist) !==
    Boolean(defaults.ranking.one_per_artist)
  ) {
    parts.push(
      config.ranking.one_per_artist
        ? "One song per artist"
        : "Multi-song artists",
    );
  }

  if (config.ranking.min_sources !== defaults.ranking.min_sources) {
    parts.push(`${config.ranking.min_sources}+ lists required`);
  }

  const mutedNames = [];
  let adjustedWeightsCount = 0;
  let adjustedShadowsCount = 0;

  for (const srcKey of Object.keys(config.sources).sort((a, b) =>
    a.localeCompare(b),
  )) {
    const srcCfg = config.sources[srcKey];
    const defaultSrc = defaults.sources[srcKey];
    if (!srcCfg || !defaultSrc) continue;
    const shortName = defaultSrc.card_name || srcKey;

    if (srcCfg.weight <= 0 && defaultSrc.weight > 0) {
      mutedNames.push(shortName);
    } else if (Math.abs(srcCfg.weight - defaultSrc.weight) > TOLERANCE) {
      adjustedWeightsCount += 1;
    }

    if (
      hasShadowRank(defaultSrc) &&
      Math.abs(srcCfg.shadow_rank - defaultSrc.shadow_rank) > TOLERANCE
    ) {
      adjustedShadowsCount += 1;
    }
  }

  if (mutedNames.length === 1) {
    parts.push(`${mutedNames[0]} muted`);
  } else if (mutedNames.length === 2) {
    parts.push(`${mutedNames[0]} & ${mutedNames[1]} muted`);
  } else if (mutedNames.length >= 3) {
    parts.push(`${mutedNames.length} lists muted`);
  }

  if (adjustedWeightsCount >= 1) {
    parts.push(
      `${adjustedWeightsCount} ${adjustedWeightsCount === 1 ? "weight" : "weights"} adjusted`,
    );
  }

  if (adjustedShadowsCount >= 1) {
    parts.push(
      `${adjustedShadowsCount} ${adjustedShadowsCount === 1 ? "shadow rank" : "shadow ranks"} adjusted`,
    );
  }

  return parts.join(" · ");
}

// --- site/js/player.js ---
/**
 * Persistent YouTube video player (In-Card slot -> Auto-Docked Mini-Player -> Mobile Landscape Theater).
 */


const PLAYER_WIDGET_ID = "stereo-mini-player";
const PLAYER_STATUS_HIDE_MS = 2800;
const PLAYER_AUTOPLAY_VERIFY_MS = 550;
const PLAYER_DOCK_THRESHOLD = 0.25;
const PLAYER_UNDOCK_THRESHOLD = 0.65;
const DESKTOP_PLAYER_MQ = "(min-width: 768px) and (min-height: 521px)";
const MOBILE_LANDSCAPE_MQ =
  "(orientation: landscape) and (max-height: 520px) and (max-width: 1024px)";

let playerIframeEl = null;
let playerHandshakeTimer = null;
let playerStatusTimer = null;
let playerPlayVerifyTimer = null;
let playerReturnAnimTimer = null;
let playerVerifyFromManualTap = false;
let playerTransitionLockUntil = 0;
let suppressAutoDockUntil = 0;
let suppressAutoDockTimer = null;
let lastObservedPlayerState = null;
let ytPlayerPreconnected = false;
let playerSlotObserver = null;
let observedSlotEl = null;
let playerScrollRaf = 0;
let lastCardSlotBoundsKey = "";

function warmYouTubePlayerConnections() {
  if (ytPlayerPreconnected) return;
  ytPlayerPreconnected = true;
  for (const origin of [
    "https://www.youtube-nocookie.com",
    "https://s.ytimg.com",
  ]) {
    const link = document.createElement("link");
    link.rel = "preconnect";
    link.href = origin;
    link.crossOrigin = "anonymous";
    document.head.appendChild(link);
  }
}

function clearPlayerPlayVerifyTimer() {
  if (playerPlayVerifyTimer) {
    clearTimeout(playerPlayVerifyTimer);
    playerPlayVerifyTimer = null;
  }
  playerVerifyFromManualTap = false;
}

function armPlayerPlayVerifyTimer({ fromManualTap = false } = {}) {
  clearPlayerPlayVerifyTimer();
  playerVerifyFromManualTap = fromManualTap;
  playerPlayVerifyTimer = setTimeout(() => {
    playerPlayVerifyTimer = null;
    const wasManualTap = playerVerifyFromManualTap;
    playerVerifyFromManualTap = false;
    if (
      !STATE.player.open ||
      !STATE.player.bridgeReady ||
      !STATE.player.isPlaying
    ) {
      return;
    }
    if (lastObservedPlayerState !== 1 && lastObservedPlayerState !== 3) {
      STATE.player.isPlaying = false;
      syncMiniPlayerTransportUI();
      if (wasManualTap && !STATE.player.hasPlayedInIframe) {
        showMiniPlayerStatus("Tap video to start");
      }
    }
  }, PLAYER_AUTOPLAY_VERIFY_MS);
}

function isDesktopMiniPlayerViewport() {
  return Boolean(window.matchMedia?.(DESKTOP_PLAYER_MQ)?.matches);
}

function isMobileLandscapeViewport() {
  return Boolean(window.matchMedia?.(MOBILE_LANDSCAPE_MQ)?.matches);
}

function getActiveCardElement() {
  if (
    !STATE.player.open ||
    !STATE.player.songId ||
    !UI.songList ||
    STATE.activeView !== "ranking" ||
    UI.rankingView?.hidden
  ) {
    return null;
  }
  return (
    Array.from(UI.songList.querySelectorAll("article.song-card")).find(
      (el) => el.dataset.songId === STATE.player.songId,
    ) || null
  );
}

function getActiveCardVideoSlot() {
  return getActiveCardElement()?.querySelector(".video-figure") || null;
}

function computeSlotVisibilityRatio(slotEl) {
  if (!slotEl) return 0;
  const rect = slotEl.getBoundingClientRect();
  if (rect.height <= 0 || rect.width <= 0) return 0;
  const vh = window.innerHeight || document.documentElement.clientHeight || 0;
  let topInset = 0;
  if (
    STATE.player.docked &&
    STATE.player.mode === "docked" &&
    UI.miniPlayer &&
    !UI.miniPlayer.hidden
  ) {
    const mpRect = UI.miniPlayer.getBoundingClientRect();
    if (mpRect.height > 0 && mpRect.top <= 4 && mpRect.bottom < vh * 0.5) {
      topInset = Math.max(mpRect.bottom, Math.ceil(mpRect.height));
    }
  }
  const bottomInset =
    STATE.liveBarOpen && UI.liveBar && !UI.liveBar.hidden
      ? UI.liveBar.getBoundingClientRect().height
      : 0;
  const effectiveBottom = Math.max(0, vh - bottomInset);
  const visibleH = Math.max(
    0,
    Math.min(rect.bottom, effectiveBottom) - Math.max(rect.top, topInset),
  );
  return visibleH / rect.height;
}

function syncInCardPlayerBounds(slotEl = getActiveCardVideoSlot()) {
  if (!UI.miniPlayer || !slotEl) return;
  const rect = slotEl.getBoundingClientRect();
  const docRect = document.documentElement.getBoundingClientRect();
  const topStr = `${(rect.top - docRect.top).toFixed(2)}px`;
  const leftStr = `${(rect.left - docRect.left).toFixed(2)}px`;
  const widthStr = `${rect.width.toFixed(2)}px`;
  const heightStr = `${rect.height.toFixed(2)}px`;
  const nextKey = `${topStr}|${leftStr}|${widthStr}|${heightStr}`;
  if (nextKey === lastCardSlotBoundsKey) return;
  lastCardSlotBoundsKey = nextKey;
  UI.miniPlayer.style.setProperty("--card-slot-top", topStr);
  UI.miniPlayer.style.setProperty("--card-slot-left", leftStr);
  UI.miniPlayer.style.setProperty("--card-slot-width", widthStr);
  UI.miniPlayer.style.setProperty("--card-slot-height", heightStr);
}

function disconnectPlayerSlotObserver() {
  if (playerSlotObserver) {
    playerSlotObserver.disconnect();
  }
  observedSlotEl = null;
}

function observeActivePlayerSlot(slotEl) {
  if (typeof IntersectionObserver !== "function") return;
  if (!slotEl) {
    disconnectPlayerSlotObserver();
    return;
  }
  if (!playerSlotObserver) {
    playerSlotObserver = new IntersectionObserver(
      () => {
        if (STATE.player.open) {
          syncPlayerDisplayMode();
        }
      },
      { threshold: [0, 0.15, 0.25, 0.4, 0.65, 0.85, 1] },
    );
  }
  if (observedSlotEl !== slotEl) {
    playerSlotObserver.disconnect();
    playerSlotObserver.observe(slotEl);
    observedSlotEl = slotEl;
  }
}

function compensateWebKitDockScroll(canCompensate, prevBodyPadTop) {
  if (!canCompensate) return;
  const nextBodyPadTop =
    parseFloat(getComputedStyle(document.body).paddingTop) || 0;
  const padDelta = nextBodyPadTop - prevBodyPadTop;
  if (Math.abs(padDelta) >= 1) {
    const targetY = Math.max(0, window.scrollY + padDelta);
    if (targetY !== window.scrollY) {
      window.scrollTo({ top: targetY, behavior: "instant" });
    }
  }
}

function syncPlayerDisplayMode() {
  const canCompensateWebKitDock =
    STATE.activeView === "ranking" &&
    !UI.rankingView?.hidden &&
    window.scrollY > 0 &&
    typeof CSS !== "undefined" &&
    typeof CSS.supports === "function" &&
    !CSS.supports("overflow-anchor", "auto");
  const prevBodyPadTop = canCompensateWebKitDock
    ? parseFloat(getComputedStyle(document.body).paddingTop) || 0
    : 0;

  if (!STATE.player.open) {
    STATE.player.mode = "card";
    STATE.player.docked = false;
    if (suppressAutoDockTimer) {
      clearTimeout(suppressAutoDockTimer);
      suppressAutoDockTimer = null;
    }
    if (playerReturnAnimTimer) {
      clearTimeout(playerReturnAnimTimer);
      playerReturnAnimTimer = null;
    }
    if (UI.miniPlayer) {
      UI.miniPlayer.hidden = true;
      UI.miniPlayer.classList.remove("is-returning-to-card");
      UI.miniPlayer.removeAttribute("data-song-filtered");
      UI.miniPlayer.setAttribute("data-mode", "card");
    }
    if (UI.miniPlayerStageJump) {
      UI.miniPlayerStageJump.hidden = true;
    }
    lastCardSlotBoundsKey = "";
    document.body.classList.remove(
      "player-open",
      "player-docked",
      "player-landscape",
    );
    document.body.style.removeProperty("--mobile-docked-player-offset");
    compensateWebKitDockScroll(canCompensateWebKitDock, prevBodyPadTop);
    disconnectPlayerSlotObserver();
    return;
  }

  const slotEl = getActiveCardVideoSlot();
  observeActivePlayerSlot(slotEl);

  const allowAutoDock = performance.now() >= suppressAutoDockUntil;
  if (allowAutoDock && suppressAutoDockTimer) {
    clearTimeout(suppressAutoDockTimer);
    suppressAutoDockTimer = null;
  }
  if (!slotEl) {
    if (STATE.player.isPlaying || STATE.player.docked) {
      STATE.player.docked = true;
    } else {
      stopMiniPlayer();
      return;
    }
  } else {
    const ratio = computeSlotVisibilityRatio(slotEl);
    if (!STATE.player.docked) {
      if (STATE.player.isPlaying && ratio < PLAYER_DOCK_THRESHOLD) {
        if (allowAutoDock) {
          STATE.player.docked = true;
        } else if (!suppressAutoDockTimer) {
          const waitMs = Math.max(
            16,
            Math.ceil(suppressAutoDockUntil - performance.now()) + 16,
          );
          suppressAutoDockTimer = setTimeout(() => {
            suppressAutoDockTimer = null;
            if (STATE.player.open) syncPlayerDisplayMode();
          }, waitMs);
        }
      }
    } else if (ratio >= PLAYER_UNDOCK_THRESHOLD) {
      STATE.player.docked = false;
    }
  }

  let nextMode = "card";
  if (isMobileLandscapeViewport() && !STATE.player.landscapeDismissed) {
    nextMode = "landscape";
  } else if (STATE.player.docked || !slotEl) {
    nextMode = "docked";
  }

  const prevMode = STATE.player.mode;
  const wasHidden = UI.miniPlayer?.hidden ?? true;
  STATE.player.mode = nextMode;

  document.body.classList.add("player-open");
  document.body.classList.toggle("player-docked", nextMode === "docked");
  document.body.classList.toggle("player-landscape", nextMode === "landscape");
  if (nextMode === "landscape") {
    closeHamburgerMenu();
    closeHeaderYearMenu();
    closeFilterPopover();
  }

  const inList = STATE.songs.some((s) => s.id === STATE.player.songId);
  if (UI.miniPlayerStageJump) {
    UI.miniPlayerStageJump.hidden = !(
      nextMode === "docked" &&
      !isDesktopMiniPlayerViewport() &&
      inList
    );
  }

  if (UI.miniPlayer) {
    UI.miniPlayer.hidden = false;
    UI.miniPlayer.toggleAttribute("data-song-filtered", !inList);
    if (UI.miniPlayer.getAttribute("data-mode") !== nextMode) {
      UI.miniPlayer.setAttribute("data-mode", nextMode);
    }
    if (nextMode === "docked") {
      const mpRect = UI.miniPlayer.getBoundingClientRect();
      if (mpRect.height > 0 && mpRect.top <= 4) {
        document.body.style.setProperty(
          "--mobile-docked-player-offset",
          `${Math.ceil(mpRect.height)}px`,
        );
      } else {
        document.body.style.removeProperty("--mobile-docked-player-offset");
      }
    } else {
      document.body.style.removeProperty("--mobile-docked-player-offset");
    }
    compensateWebKitDockScroll(canCompensateWebKitDock, prevBodyPadTop);
    if (nextMode === "card" && slotEl) {
      if (prevMode !== "card" || wasHidden) {
        lastCardSlotBoundsKey = "";
      }
      syncInCardPlayerBounds(slotEl);
      if (!wasHidden && prevMode === "docked") {
        if (playerReturnAnimTimer) clearTimeout(playerReturnAnimTimer);
        UI.miniPlayer.classList.add("is-returning-to-card");
        playerReturnAnimTimer = setTimeout(() => {
          playerReturnAnimTimer = null;
          UI.miniPlayer?.classList.remove("is-returning-to-card");
        }, 220);
      }
    } else {
      UI.miniPlayer.classList.remove("is-returning-to-card");
    }
  }

  syncPlayingCardHighlight();
  if (nextMode === "docked" || nextMode === "landscape") {
    syncMiniPlayerTextOverflow();
  }
}

function setLandscapeTheaterMinimized(minimized) {
  if (!STATE.player.open) return;
  STATE.player.landscapeDismissed = Boolean(minimized);
  syncPlayerDisplayMode();
}

function getSongYouTubeCandidates(song) {
  const yt = song?.media?.youtube;
  if (!yt) return [];
  const out = [];
  for (const raw of [yt.video_id, yt.music_id]) {
    if (isValidYouTubeId(raw) && !out.includes(raw)) {
      out.push(raw);
    }
  }
  return out;
}

function isSongPlayable(song) {
  if (!song) return false;
  if (STATE.player.failedSongIds.has(song.id)) return false;
  return getSongYouTubeCandidates(song).length > 0;
}

function findPlayableSongIndex(startIdx, direction = 1) {
  const step = direction < 0 ? -1 : 1;
  for (let i = startIdx; i >= 0 && i < STATE.songs.length; i += step) {
    if (isSongPlayable(STATE.songs[i])) {
      return i;
    }
  }
  return -1;
}

function findIndexAtOrAfterRank(targetRank) {
  if (STATE.songs.length === 0) return 0;
  const idx = STATE.songs.findIndex((s) => s.rank >= targetRank);
  return idx !== -1 ? idx : STATE.songs.length;
}

function getMiniPlayerStepTargets() {
  const curIdx = STATE.songs.findIndex((s) => s.id === STATE.player.songId);
  const inList = curIdx !== -1;

  if (STATE.songs.length === 0) {
    return {
      inList: false,
      curIdx: -1,
      prevStart: -1,
      prevIdx: -1,
      nextStart: 0,
      nextIdx: -1,
    };
  }

  if (inList) {
    const prevStart = curIdx - 1;
    const nextStart = curIdx + 1;
    return {
      inList: true,
      curIdx,
      prevStart,
      prevIdx: prevStart >= 0 ? findPlayableSongIndex(prevStart, -1) : -1,
      nextStart,
      nextIdx:
        nextStart < STATE.songs.length
          ? findPlayableSongIndex(nextStart, 1)
          : -1,
    };
  }

  if (hasActiveViewFilters()) {
    return {
      inList: false,
      curIdx: -1,
      prevStart: -1,
      prevIdx: -1,
      nextStart: 0,
      nextIdx: findPlayableSongIndex(0, 1),
    };
  }

  const fallbackPos = findIndexAtOrAfterRank(STATE.player.lastKnownRank || 1);
  const prevStart = Math.min(fallbackPos - 1, STATE.songs.length - 1);
  const nextStart = fallbackPos;
  return {
    inList: false,
    curIdx: -1,
    prevStart,
    prevIdx: prevStart >= 0 ? findPlayableSongIndex(prevStart, -1) : -1,
    nextStart,
    nextIdx:
      nextStart < STATE.songs.length
        ? findPlayableSongIndex(nextStart, 1)
        : -1,
  };
}

function buildMiniPlayerEmbedSrc(embedId) {
  const originParam =
    window.location.origin && window.location.origin !== "null"
      ? `&origin=${encodeURIComponent(window.location.origin)}`
      : "";
  return `https://www.youtube-nocookie.com/embed/${encodeURIComponent(embedId)}?autoplay=1&playsinline=1&rel=0&enablejsapi=1${originParam}`;
}

function stopPlayerHandshakeLoop() {
  if (playerHandshakeTimer) {
    clearInterval(playerHandshakeTimer);
    playerHandshakeTimer = null;
  }
}

function sendPlayerHandshake() {
  const win = playerIframeEl?.contentWindow;
  if (!win) return;
  try {
    win.postMessage(
      JSON.stringify({
        event: "listening",
        id: PLAYER_WIDGET_ID,
        channel: "widget",
      }),
      YT_NOCOOKIE_ORIGIN,
    );
    for (const evt of ["onReady", "onStateChange", "onError"]) {
      win.postMessage(
        JSON.stringify({
          event: "command",
          func: "addEventListener",
          args: [evt],
          id: PLAYER_WIDGET_ID,
          channel: "widget",
        }),
        YT_NOCOOKIE_ORIGIN,
      );
    }
  } catch {
    // Ignore transient postMessage errors while iframe is navigating.
  }
}

function startPlayerHandshakeLoop() {
  stopPlayerHandshakeLoop();
  sendPlayerHandshake();
  let attempts = 0;
  playerHandshakeTimer = setInterval(() => {
    attempts += 1;
    if (
      !STATE.player.open ||
      STATE.player.bridgeReady ||
      attempts >= 12
    ) {
      stopPlayerHandshakeLoop();
      return;
    }
    sendPlayerHandshake();
  }, 220);
}

function postPlayerCommand(func, args = []) {
  const win = playerIframeEl?.contentWindow;
  if (!win) return false;
  try {
    win.postMessage(
      JSON.stringify({
        event: "command",
        func,
        args,
        id: PLAYER_WIDGET_ID,
        channel: "widget",
      }),
      YT_NOCOOKIE_ORIGIN,
    );
    return true;
  } catch {
    return false;
  }
}

function mountOrSwitchPlayerEmbed(embedId, song) {
  if (!UI.miniPlayerFrameWrap) return;
  const titleLabel = song
    ? `${song.name} by ${song.artist}`
    : "Song video player";

  clearPlayerPlayVerifyTimer();

  if (!playerIframeEl || !UI.miniPlayerFrameWrap.contains(playerIframeEl)) {
    STATE.player.bridgeReady = false;
    STATE.player.hasPlayedInIframe = false;
    lastObservedPlayerState = null;
    UI.miniPlayerFrameWrap.innerHTML = "";
    const iframe = document.createElement("iframe");
    iframe.title = titleLabel;
    iframe.referrerPolicy = "strict-origin-when-cross-origin";
    iframe.allow =
      "accelerometer; autoplay; encrypted-media; gyroscope; picture-in-picture";
    iframe.allowFullscreen = true;
    iframe.src = buildMiniPlayerEmbedSrc(embedId);
    iframe.addEventListener("load", () => {
      if (STATE.player.open && playerIframeEl === iframe) {
        startPlayerHandshakeLoop();
      }
    });
    playerIframeEl = iframe;
    UI.miniPlayerFrameWrap.appendChild(iframe);
    return;
  }

  playerIframeEl.title = titleLabel;
  playerTransitionLockUntil = performance.now() + 450;
  lastObservedPlayerState = null;

  if (STATE.player.bridgeReady) {
    postPlayerCommand("loadVideoById", [embedId]);
    armPlayerPlayVerifyTimer({ fromManualTap: false });
  } else {
    playerIframeEl.src = buildMiniPlayerEmbedSrc(embedId);
  }
}

function showMiniPlayerStatus(text) {
  if (playerStatusTimer) {
    clearTimeout(playerStatusTimer);
    playerStatusTimer = null;
  }
  if (!UI.miniPlayerStatus) return;
  if (!text) {
    UI.miniPlayerStatus.textContent = "";
    UI.miniPlayerStatus.hidden = true;
    return;
  }
  UI.miniPlayerStatus.textContent = text;
  UI.miniPlayerStatus.hidden = false;
  playerStatusTimer = setTimeout(() => {
    playerStatusTimer = null;
    if (UI.miniPlayerStatus) {
      UI.miniPlayerStatus.textContent = "";
      UI.miniPlayerStatus.hidden = true;
    }
  }, PLAYER_STATUS_HIDE_MS);
}

function syncCardVideoPreviewLabel(cardEl, isActivelyPlaying) {
  const btn = cardEl?.querySelector("button.video-preview");
  if (!btn) return;
  const videoTitle = btn.dataset.videoTitle;
  if (!videoTitle) return;
  const label = `${isActivelyPlaying ? "Pause" : "Play"}: ${videoTitle}`;
  if (btn.getAttribute("title") !== label) {
    btn.setAttribute("title", label);
  }
  if (btn.getAttribute("aria-label") !== label) {
    btn.setAttribute("aria-label", label);
  }
}

function syncPlayingCardHighlight() {
  if (!UI.songList) return;
  const activeId = STATE.player.open ? STATE.player.songId : null;
  const activelyPlaying = Boolean(STATE.player.open && STATE.player.isPlaying);
  const playerInCard = Boolean(
    STATE.player.open && STATE.player.mode === "card",
  );
  UI.songList
    .querySelectorAll(
      "article.song-card.is-playing, article.song-card[data-playback], article.song-card[data-player-in-card]",
    )
    .forEach((el) => {
      if (el.dataset.songId !== activeId) {
        el.classList.remove("is-playing");
        el.removeAttribute("data-playback");
        el.removeAttribute("data-player-in-card");
        syncCardVideoPreviewLabel(el, false);
      }
    });
  if (activeId) {
    const match = getActiveCardElement();
    if (match) {
      match.classList.add("is-playing");
      match.setAttribute(
        "data-playback",
        activelyPlaying ? "playing" : "paused",
      );
      if (playerInCard) {
        const previewBtn = match.querySelector("button.video-preview");
        const hadPreviewFocus =
          previewBtn && document.activeElement === previewBtn;
        match.setAttribute("data-player-in-card", "true");
        if (hadPreviewFocus && playerIframeEl) {
          playerIframeEl.focus();
        }
      } else {
        match.removeAttribute("data-player-in-card");
      }
      syncCardVideoPreviewLabel(match, activelyPlaying);
    }
  }
}

function syncMiniPlayerTextOverflow() {
  for (const el of [UI.miniPlayerTitle, UI.miniPlayerArtist]) {
    if (!el) continue;
    const overflowing = el.scrollWidth > el.clientWidth + 1;
    el.classList.toggle("is-overflowing", overflowing);
    if (overflowing) {
      el.setAttribute("title", el.textContent || "");
    } else {
      el.removeAttribute("title");
    }
  }
}

function syncMiniPlayerTransportUI() {
  syncPlayerDisplayMode();
  const open = STATE.player.open;
  if (!open) return;

  if (UI.miniPlayerPlayPause && UI.miniPlayerPlayPauseIcon) {
    const playing = STATE.player.isPlaying;
    UI.miniPlayerPlayPause.classList.toggle("outline", !playing);
    UI.miniPlayerPlayPause.classList.toggle("secondary", !playing);
    UI.miniPlayerPlayPause.setAttribute(
      "aria-label",
      playing ? "Pause" : "Play",
    );
    UI.miniPlayerPlayPause.setAttribute("title", playing ? "Pause" : "Play");
    UI.miniPlayerPlayPauseIcon.setAttribute(
      "href",
      playing ? "#icon-pause" : "#icon-play",
    );
  }

  const { inList, curIdx, prevIdx, nextIdx } = getMiniPlayerStepTargets();

  if (UI.miniPlayerRank) {
    if (inList) {
      UI.miniPlayerRank.textContent = `#${STATE.songs[curIdx].rank}`;
      UI.miniPlayerRank.classList.remove("is-filtered");
      UI.miniPlayerRank.removeAttribute("title");
    } else {
      UI.miniPlayerRank.textContent = "#—";
      UI.miniPlayerRank.classList.add("is-filtered");
      UI.miniPlayerRank.setAttribute("title", "Hidden by current filters");
    }
  }

  const song = inList ? STATE.songs[curIdx] : STATE.player.songSnapshot;
  if (song) {
    if (UI.miniPlayerTitle) UI.miniPlayerTitle.textContent = song.name;
    if (UI.miniPlayerArtist) UI.miniPlayerArtist.textContent = song.artist;
    syncMiniPlayerTextOverflow();
  }

  if (UI.miniPlayerPrev) {
    UI.miniPlayerPrev.disabled = prevIdx === -1;
  }
  if (UI.miniPlayerNext) {
    UI.miniPlayerNext.disabled = nextIdx === -1;
  }
  if (UI.miniPlayerLocate) {
    UI.miniPlayerLocate.disabled = !inList;
    const locateLabel = inList
      ? "Scroll to current song card"
      : "Hidden by current filters";
    UI.miniPlayerLocate.setAttribute("title", locateLabel);
    UI.miniPlayerLocate.setAttribute("aria-label", locateLabel);
  }

  syncMediaSession();
}

function syncMediaSession() {
  if (!("mediaSession" in navigator)) return;
  try {
    if (!STATE.player.open || !STATE.player.songSnapshot) {
      navigator.mediaSession.metadata = null;
      navigator.mediaSession.playbackState = "none";
      return;
    }
    const song = STATE.player.songSnapshot;
    const artwork = STATE.player.embedId
      ? [
          {
            src: `https://i.ytimg.com/vi/${encodeURIComponent(STATE.player.embedId)}/hqdefault.jpg`,
            sizes: "480x360",
            type: "image/jpeg",
          },
        ]
      : [];
    if (typeof MediaMetadata === "function") {
      navigator.mediaSession.metadata = new MediaMetadata({
        title: song.name,
        artist: song.artist,
        album: `The Stereo Record · Best Songs ${APP_DATA?.year || ""}`.trim(),
        artwork,
      });
    }
    navigator.mediaSession.playbackState = STATE.player.isPlaying
      ? "playing"
      : "paused";
    navigator.mediaSession.setActionHandler("play", () => {
      if (STATE.player.open && !STATE.player.isPlaying) {
        toggleMiniPlayerPlayPause();
      }
    });
    navigator.mediaSession.setActionHandler("pause", () => {
      if (STATE.player.open && STATE.player.isPlaying) {
        toggleMiniPlayerPlayPause();
      }
    });
    navigator.mediaSession.setActionHandler("previoustrack", () => {
      if (STATE.player.open) advanceMiniPlayer(-1);
    });
    navigator.mediaSession.setActionHandler("nexttrack", () => {
      if (STATE.player.open) advanceMiniPlayer(1);
    });
    navigator.mediaSession.setActionHandler("stop", () => {
      if (STATE.player.open) stopMiniPlayer();
    });
  } catch {
    // Ignore unsupported MediaSession action handlers.
  }
}

function ensureSongIndexRendered(songIdx) {
  if (songIdx < 0 || songIdx < STATE.displayLimit) return false;
  if (songIdx < 100) STATE.displayLimit = Math.min(100, STATE.songs.length);
  else if (songIdx < 200) STATE.displayLimit = Math.min(200, STATE.songs.length);
  else if (songIdx < 500) STATE.displayLimit = Math.min(500, STATE.songs.length);
  else STATE.displayLimit = STATE.songs.length;
  render();
  debouncedUpdateURL();
  return true;
}

function loadMiniPlayerSong(
  song,
  {
    candidateIdx = 0,
    statusMsg = "",
    preferCard = false,
    scrollCardIntoView = false,
  } = {},
) {
  if (!song) return false;
  const candidates = getSongYouTubeCandidates(song);
  const embedId = candidates[candidateIdx];
  if (!embedId) return false;

  STATE.player.open = true;
  STATE.player.songId = song.id;
  STATE.player.songSnapshot = song;
  if (typeof song.rank === "number" && Number.isFinite(song.rank)) {
    STATE.player.lastKnownRank = song.rank;
  }
  STATE.player.embedId = embedId;
  STATE.player.candidateIdx = candidateIdx;
  STATE.player.isPlaying = true;
  if (preferCard) {
    STATE.player.docked = false;
  }

  const songIdx = STATE.songs.findIndex((s) => s.id === song.id);
  if (
    preferCard &&
    (scrollCardIntoView || (songIdx !== -1 && songIdx >= STATE.displayLimit))
  ) {
    suppressAutoDockUntil = performance.now() + 650;
  }
  ensureSongIndexRendered(songIdx);

  if (preferCard) {
    const slotEl = getActiveCardVideoSlot();
    const cardEl = getActiveCardElement();
    if (cardEl && slotEl) {
      const ratio = computeSlotVisibilityRatio(slotEl);
      if (
        scrollCardIntoView
          ? ratio < PLAYER_UNDOCK_THRESHOLD
          : ratio < PLAYER_DOCK_THRESHOLD
      ) {
        suppressAutoDockUntil = performance.now() + 650;
        const prefersReduced = window.matchMedia?.(
          "(prefers-reduced-motion: reduce)",
        )?.matches;
        cardEl.scrollIntoView({
          behavior:
            prefersReduced || !scrollCardIntoView ? "instant" : "smooth",
          block: "nearest",
        });
      }
    }
  }

  const activePreviewBtn = getActiveCardElement()?.querySelector(
    "button.video-preview",
  );
  const hadPreviewFocus = Boolean(
    activePreviewBtn && document.activeElement === activePreviewBtn,
  );

  syncMiniPlayerTransportUI();
  mountOrSwitchPlayerEmbed(embedId, song);
  if (hadPreviewFocus && STATE.player.mode === "card" && playerIframeEl) {
    playerIframeEl.focus();
  }
  showMiniPlayerStatus(statusMsg);
  return true;
}

function stopMiniPlayer() {
  clearPlayerPlayVerifyTimer();
  stopPlayerHandshakeLoop();
  showMiniPlayerStatus("");

  STATE.player.open = false;
  STATE.player.mode = "card";
  STATE.player.docked = false;
  STATE.player.landscapeDismissed = false;
  STATE.player.songId = null;
  STATE.player.songSnapshot = null;
  STATE.player.embedId = "";
  STATE.player.candidateIdx = 0;
  STATE.player.isPlaying = false;
  STATE.player.bridgeReady = false;
  STATE.player.hasPlayedInIframe = false;
  STATE.player.consecutiveErrors = 0;
  lastObservedPlayerState = null;

  if (playerIframeEl) {
    playerIframeEl.remove();
    playerIframeEl = null;
  }
  if (UI.miniPlayerFrameWrap) {
    UI.miniPlayerFrameWrap.innerHTML = "";
  }

  syncPlayerDisplayMode();
  syncPlayingCardHighlight();
  syncMediaSession();
}

function toggleMiniPlayerPlayPause() {
  if (!STATE.player.open) return;
  clearPlayerPlayVerifyTimer();
  if (STATE.player.isPlaying) {
    postPlayerCommand("pauseVideo", []);
    STATE.player.isPlaying = false;
  } else {
    postPlayerCommand("playVideo", []);
    STATE.player.isPlaying = true;
    if (STATE.player.bridgeReady) {
      armPlayerPlayVerifyTimer({ fromManualTap: true });
    }
  }
  syncMiniPlayerTransportUI();
}

function advanceMiniPlayer(
  direction = 1,
  { autoEnded = false, statusMsg = "" } = {},
) {
  if (!STATE.player.open) return false;

  const step = direction < 0 ? -1 : 1;
  const targets = getMiniPlayerStepTargets();
  const searchStart = step < 0 ? targets.prevStart : targets.nextStart;
  const nextIdx = step < 0 ? targets.prevIdx : targets.nextIdx;
  if (nextIdx === -1) {
    if (autoEnded) {
      stopMiniPlayer();
    } else {
      syncMiniPlayerTransportUI();
    }
    return false;
  }

  const wasInCard = STATE.player.mode === "card" && !STATE.player.docked;
  const skippedMissing =
    nextIdx !== searchStart && !statusMsg
      ? "Skipped track without YouTube preview"
      : statusMsg;
  return loadMiniPlayerSong(STATE.songs[nextIdx], {
    candidateIdx: 0,
    statusMsg: skippedMissing,
    preferCard: wasInCard,
    scrollCardIntoView: wasInCard && autoEnded,
  });
}

function scrollToMiniPlayerCard() {
  if (!STATE.player.open || !STATE.player.songId) return;
  const songIdx = STATE.songs.findIndex((s) => s.id === STATE.player.songId);
  if (songIdx === -1) return;
  const switchedFromYearData = STATE.activeView === "year-data";
  if (switchedFromYearData) {
    saveHistoryScrollPosition();
    setViewMode("ranking", { pushHistory: false, scrollToTarget: false });
  }
  if (STATE.player.mode === "landscape") {
    STATE.player.landscapeDismissed = true;
  }
  ensureSongIndexRendered(songIdx);
  const card = getActiveCardElement();
  if (!card) return;
  STATE.player.docked = false;
  suppressAutoDockUntil = performance.now() + 650;
  syncPlayerDisplayMode();
  const prefersReduced = window.matchMedia?.(
    "(prefers-reduced-motion: reduce)",
  )?.matches;
  card.scrollIntoView({
    behavior: switchedFromYearData || prefersReduced ? "instant" : "smooth",
    block: "start",
  });
  if (switchedFromYearData) {
    updateURL(STATE.config, {
      historyMethod: "pushState",
      forceRankingPath: true,
      state: { scrollY: window.scrollY },
    });
  }
}

function syncMiniPlayerWithRanking() {
  if (!STATE.player.open) return;

  const idx = STATE.songs.findIndex((s) => s.id === STATE.player.songId);
  if (idx !== -1) {
    STATE.player.songSnapshot = STATE.songs[idx];
    STATE.player.lastKnownRank = STATE.songs[idx].rank;
  } else {
    const rankedMatch = STATE.rankedSongs.find(
      (s) => s.id === STATE.player.songId,
    );
    if (rankedMatch) {
      STATE.player.songSnapshot = rankedMatch;
      STATE.player.lastKnownRank = rankedMatch.rank;
    }
  }

  syncMiniPlayerTransportUI();
}

function handleMiniPlayerStateChange(state) {
  if (!STATE.player.open) return;
  if (state === 1) {
    clearPlayerPlayVerifyTimer();
    playerTransitionLockUntil = 0;
    STATE.player.consecutiveErrors = 0;
    STATE.player.hasPlayedInIframe = true;
    STATE.player.isPlaying = true;
    lastObservedPlayerState = 1;
    syncMiniPlayerTransportUI();
  } else if (state === 3) {
    clearPlayerPlayVerifyTimer();
    STATE.player.isPlaying = true;
    lastObservedPlayerState = 3;
    syncMiniPlayerTransportUI();
  } else if (state === 2) {
    clearPlayerPlayVerifyTimer();
    STATE.player.isPlaying = false;
    lastObservedPlayerState = 2;
    syncMiniPlayerTransportUI();
  } else if (state === -1 || state === 5) {
    lastObservedPlayerState = state;
    if (STATE.player.isPlaying) {
      if (STATE.player.bridgeReady && !playerPlayVerifyTimer) {
        armPlayerPlayVerifyTimer({ fromManualTap: false });
      }
    } else {
      syncMiniPlayerTransportUI();
    }
  } else if (state === 0) {
    clearPlayerPlayVerifyTimer();
    if (
      performance.now() < playerTransitionLockUntil ||
      lastObservedPlayerState === 0
    ) {
      return;
    }
    lastObservedPlayerState = 0;
    advanceMiniPlayer(1, { autoEnded: true });
  } else {
    lastObservedPlayerState = state;
  }
}

function handleMiniPlayerEmbedError() {
  if (!STATE.player.open || !STATE.player.songSnapshot) return;
  const song = STATE.player.songSnapshot;
  const candidates = getSongYouTubeCandidates(song);
  const nextCandidateIdx = STATE.player.candidateIdx + 1;
  if (nextCandidateIdx < candidates.length) {
    loadMiniPlayerSong(song, {
      candidateIdx: nextCandidateIdx,
      statusMsg: "Switched to audio track",
    });
    return;
  }

  STATE.player.failedSongIds.add(song.id);
  STATE.player.consecutiveErrors += 1;
  if (
    STATE.player.consecutiveErrors >=
    Math.min(8, Math.max(1, STATE.songs.length))
  ) {
    stopMiniPlayer();
    return;
  }
  advanceMiniPlayer(1, {
    autoEnded: true,
    statusMsg: "Skipped unavailable preview",
  });
}

function schedulePlayerScrollSync() {
  if (STATE.player.open && !playerScrollRaf) {
    playerScrollRaf = window.requestAnimationFrame(() => {
      playerScrollRaf = 0;
      syncPlayerDisplayMode();
    });
  }
}

function handlePlayerViewportChange() {
  if (!isMobileLandscapeViewport()) {
    STATE.player.landscapeDismissed = false;
  }
  if (STATE.player.open) {
    if (STATE.player.mode === "card") {
      syncInCardPlayerBounds();
    }
    syncPlayerDisplayMode();
  }
}

function wirePlayerEvents() {
  // Mini-Player controls, layout observers, & YouTube postMessage bridge
  UI.miniPlayerClose?.addEventListener("click", () => {
    const hadFocusInPlayer = Boolean(
      UI.miniPlayer && UI.miniPlayer.contains(document.activeElement),
    );
    const closingSongId = STATE.player.songId;
    stopMiniPlayer();
    if (hadFocusInPlayer) {
      let targetFocusEl = null;
      if (
        closingSongId &&
        STATE.activeView === "ranking" &&
        !UI.rankingView?.hidden &&
        UI.songList
      ) {
        const cardEl = Array.from(
          UI.songList.querySelectorAll("article.song-card"),
        ).find((el) => el.dataset.songId === closingSongId);
        const previewBtn = cardEl?.querySelector("button.video-preview");
        if (previewBtn && previewBtn.getClientRects().length > 0) {
          targetFocusEl = previewBtn;
        }
      }
      if (!targetFocusEl && UI.hamburgerBtn) {
        targetFocusEl = UI.hamburgerBtn;
      }
      targetFocusEl?.focus({ preventScroll: true });
    }
  });

  UI.miniPlayerPlayPause?.addEventListener("click", () => {
    toggleMiniPlayerPlayPause();
  });

  UI.miniPlayerPrev?.addEventListener("click", () => {
    advanceMiniPlayer(-1);
  });

  UI.miniPlayerNext?.addEventListener("click", () => {
    advanceMiniPlayer(1);
  });

  UI.miniPlayerLocate?.addEventListener("click", () => {
    scrollToMiniPlayerCard();
  });

  UI.miniPlayerStageJump?.addEventListener("click", () => {
    scrollToMiniPlayerCard();
  });

  UI.miniPlayerMeta?.addEventListener("click", (e) => {
    if (e.target.closest("button")) return;
    if (
      STATE.player.open &&
      STATE.player.mode === "docked" &&
      !isDesktopMiniPlayerViewport()
    ) {
      scrollToMiniPlayerCard();
    }
  });

  UI.miniPlayerCollapse?.addEventListener("click", () => {
    setLandscapeTheaterMinimized(true);
  });

  if (typeof ResizeObserver === "function") {
    const layoutObserver = new ResizeObserver(() => {
      if (!STATE.player.open) return;
      if (STATE.player.mode === "card") {
        syncInCardPlayerBounds();
      }
      syncPlayerDisplayMode();
    });
    const headerEl = document.querySelector("header.site-header");
    const appEl = document.getElementById("app");
    if (headerEl) layoutObserver.observe(headerEl);
    if (appEl) layoutObserver.observe(appEl);
    if (UI.filterDeck) layoutObserver.observe(UI.filterDeck);
    if (UI.tunedBanner) layoutObserver.observe(UI.tunedBanner);
    if (UI.songList) layoutObserver.observe(UI.songList);
  }

  window
    .matchMedia?.(MOBILE_LANDSCAPE_MQ)
    ?.addEventListener?.("change", handlePlayerViewportChange);
  window
    .matchMedia?.(DESKTOP_PLAYER_MQ)
    ?.addEventListener?.("change", handlePlayerViewportChange);

  window.addEventListener("message", (e) => {
    if (
      !STATE.player.open ||
      !playerIframeEl ||
      e.origin !== YT_NOCOOKIE_ORIGIN ||
      e.source !== playerIframeEl.contentWindow
    ) {
      return;
    }
    if (typeof e.data !== "string") return;
    let msg;
    try {
      msg = JSON.parse(e.data);
    } catch {
      return;
    }
    if (!msg || typeof msg !== "object") return;

    if (!STATE.player.bridgeReady) {
      STATE.player.bridgeReady = true;
      stopPlayerHandshakeLoop();
      sendPlayerHandshake();
    }

    if (msg.event === "onError" && msg.info !== undefined) {
      clearPlayerPlayVerifyTimer();
      handleMiniPlayerEmbedError();
      return;
    }

    if (msg.event === "onReady") {
      if (
        STATE.player.isPlaying &&
        lastObservedPlayerState !== 1 &&
        lastObservedPlayerState !== 3
      ) {
        postPlayerCommand("playVideo", []);
        armPlayerPlayVerifyTimer({ fromManualTap: false });
      }
      return;
    }

    let nextState = null;
    if (msg.event === "onStateChange" && typeof msg.info === "number") {
      nextState = msg.info;
    } else if (
      (msg.event === "infoDelivery" || msg.event === "initialDelivery") &&
      msg.info &&
      typeof msg.info.playerState === "number"
    ) {
      nextState = msg.info.playerState;
    }

    if (nextState !== null) {
      handleMiniPlayerStateChange(nextState);
    }
  });
}

// --- site/js/modals.js ---
/**
 * Modal renderers (Tune + SVG curve/equalizer, Live-Tune Bar, Reviews, Ranking Details,
 * YouTube playlist, CSV export, and About sources tables).
 */


let activeCurveDrag = null;

function syncTunedBannerUI(customized = isRankingCustomized()) {
  if (!UI.tunedBanner) return;
  if (!customized) {
    UI.tunedBanner.hidden = true;
    if (UI.tunedBannerSummary) UI.tunedBannerSummary.textContent = "";
    return;
  }
  const summaryText = summarizeCustomRanking();
  if (UI.tunedBannerSummary) {
    UI.tunedBannerSummary.textContent = summaryText || "Custom settings active";
  }
  UI.tunedBanner.hidden = false;
}

function updateTuneIndicators() {
  const customized = isRankingCustomized();

  if (UI.openTuneBtn && UI.openTuneLabel) {
    UI.openTuneBtn.classList.toggle("tuned", customized);
    UI.openTuneBtn.setAttribute(
      "title",
      customized ? "Tuned ranking" : "Tune ranking",
    );
    UI.openTuneLabel.textContent = customized ? "Tuned" : "Tune";
  }

  const modalHeading = document.getElementById("tune-modal-heading");
  if (modalHeading) {
    modalHeading.classList.toggle("tuned", customized);
  }

  syncTunedBannerUI(customized);
  syncLiveTuneBarUI(customized);
}

function syncLiveTuneBarUI(customized = isRankingCustomized()) {
  if (!STATE.config) return;
  const curveVal = STATE.config.ranking.curve_position;
  const isConviction = curveVal >= CONVICTION_SNAP - TOLERANCE;
  const info = RankingEngine.describeCurve(curveVal);

  if (UI.liveSlider) {
    UI.liveSlider.value = String(curveVal);
    syncRangeFill(UI.liveSlider);
  }
  if (UI.liveVal) UI.liveVal.textContent = formatCurveNumber(curveVal);
  if (UI.liveSummary) UI.liveSummary.textContent = info.label;
  if (UI.liveHud) {
    UI.liveHud.classList.toggle("is-conviction", isConviction);
  }
  if (UI.liveResetBtn) {
    UI.liveResetBtn.classList.toggle("is-reset-hidden", !customized);
  }
  if (UI.liveBar) {
    UI.liveBar.classList.toggle("is-conviction", isConviction);
  }
}

function formatModalSongSubtitleHtml(song) {
  return `<span class="modal-song-rank">#${song.rank}</span> · ${escapeHtml(song.name)} — ${escapeHtml(song.artist)}`;
}

function showReviews(idx, targetSource = null) {
  const song = STATE.songs[idx];
  if (!song || !UI.reviewsContent || !UI.reviewsModal) return;
  STATE.openReviewsSongId = song.id;
  STATE.openReviewsTargetSource = targetSource || null;

  if (UI.reviewsSubtitle) {
    UI.reviewsSubtitle.innerHTML = formatModalSongSubtitleHtml(song);
  }

  const entriesHtml = (song.sources || [])
    .map((cit) => {
      const srcCfg = STATE.config.sources[cit.name];
      if (!srcCfg) return "";

      const displayName = srcCfg.full_name || cit.name;
      const isMuted = Number(srcCfg.weight) <= 0;
      const clusterKey = srcCfg.cluster || "";
      const clusterName =
        APP_DATA.config.clusters?.[clusterKey]?.name || clusterKey;
      const usesShadow = Boolean(cit.uses_shadow_rank);
      const badgeHtml = usesShadow
        ? `<abbr class="icon-tooltip review-rank-badge review-shadow-badge" tabindex="0" data-tooltip="Shadow Rank (from Settings since source is unranked)" data-placement="top-end">${renderGhostIcon()}<span>${Number(srcCfg.shadow_rank).toFixed(1)}</span></abbr>`
        : `<span class="review-rank-badge">${escapeHtml(`#${formatRankValue(cit.rank)}`)}</span>`;

      const reviewHref =
        safeExternalUrl(cit.review_url) || safeExternalUrl(srcCfg.url);

      const quoteHtml = cit.quote
        ? `<blockquote>"${escapeHtml(cit.quote)}"</blockquote>`
        : `<p class="review-no-quote">No review excerpt available</p>`;

      const linkHtml = reviewHref
        ? `<footer><a href="${escapeHtml(reviewHref)}" target="_blank" rel="noopener noreferrer" role="button" class="outline">Read Full Review</a></footer>`
        : "";

      const clusterLineHtml = clusterName
        ? `<p class="review-cluster-label">${renderClusterIcon(clusterKey)}<span>${escapeHtml(clusterName)}${isMuted ? " · Muted (0 weight)" : ""}</span></p>`
        : isMuted
          ? `<p class="review-cluster-label"><span>Muted (0 weight)</span></p>`
          : "";

      return `
        <article class="review-entry${isMuted ? " is-muted" : ""}" data-source="${escapeHtml(cit.name)}">
          <header class="review-entry-header">
            <div class="review-title-row">
              <h4>${escapeHtml(displayName)}</h4>
              ${badgeHtml}
            </div>
            ${clusterLineHtml}
          </header>
          ${quoteHtml}
          ${linkHtml}
        </article>
      `;
    })
    .join("");

  UI.reviewsContent.innerHTML = entriesHtml;
  openModalDialog(UI.reviewsModal);

  const scrollContainer = UI.reviewsModal.querySelector("article");
  const modalHeader = UI.reviewsModal.querySelector("article > header");
  const allEntries = Array.from(
    UI.reviewsContent.querySelectorAll("article.review-entry"),
  );
  const targetEntry = targetSource
    ? allEntries.find((el) => el.dataset.source === targetSource)
    : null;
  if (scrollContainer) {
    scrollContainer.scrollTop = 0;
    if (targetEntry && allEntries.indexOf(targetEntry) > 0) {
      const headerHeight = modalHeader
        ? modalHeader.getBoundingClientRect().height
        : 0;
      const offset = Math.max(
        0,
        targetEntry.getBoundingClientRect().top -
          scrollContainer.getBoundingClientRect().top -
          headerHeight -
          12,
      );
      scrollContainer.scrollTop = offset;
      requestAnimationFrame(() => {
        if (UI.reviewsModal.open) {
          scrollContainer.scrollTop = offset;
        }
      });
    }
  }
}

function showStats(idx) {
  const song = STATE.songs[idx];
  if (!song || !UI.statsContent || !UI.statsModal) return;
  if (STATE.openStatsSongId !== song.id) {
    clearCopySongLinkFeedback();
  }
  STATE.openStatsSongId = song.id;

  if (UI.statsSubtitle) {
    UI.statsSubtitle.innerHTML = formatModalSongSubtitleHtml(song);
  }

  const clustersMeta = APP_DATA?.config?.clusters || {};

  const rowsHtml = (song.sourceDetails || [])
    .map((sd) => {
      const clusterName =
        clustersMeta[sd.cluster]?.name || sd.cluster || "";
      const clusterIcon = sd.cluster ? renderClusterIcon(sd.cluster) : "";
      const clusterIconHtml =
        clusterName && clusterIcon
          ? `<abbr class="cluster-indicator icon-tooltip" data-cluster="${escapeHtml(sd.cluster)}" tabindex="0" data-tooltip="${escapeHtml(clusterName)}" data-placement="right">${clusterIcon}<span class="sr-only">${escapeHtml(clusterName)}</span></abbr>`
          : "";
      const rankHtml = sd.uses_shadow_rank
        ? `<abbr class="icon-tooltip stats-rank-label is-shadow" tabindex="0" data-tooltip="Shadow Rank (from Settings since source is unranked)" data-placement="top-start">${renderGhostIcon()} <span>${sd.rank.toFixed(1)}</span></abbr>`
        : `<span class="stats-rank-label">#${escapeHtml(formatRankValue(sd.rank))}</span>`;
      const contribText = sd.filtered
        ? "0.00"
        : `+${sd.contribution.toFixed(2)}`;
      const rowClassAttr = sd.filtered ? ' class="stats-row-muted"' : "";
      const kbdClassAttr = sd.filtered ? ' class="kbd-muted"' : "";
      const mutedLabelHtml = sd.filtered
        ? ' <span class="stats-muted-label">(Muted)</span>'
        : "";

      return `
        <tr${rowClassAttr}>
          <td>
            <div class="stats-source-cell">
              ${clusterIconHtml}
              <span class="stats-source-text"><strong>${escapeHtml(sd.name)}</strong> ${rankHtml}${mutedLabelHtml}</span>
            </div>
          </td>
          <td class="num-cell"><kbd${kbdClassAttr}>${escapeHtml(contribText)}</kbd></td>
        </tr>
      `;
    })
    .join("");

  const listCountDisplay =
    song.activeListCount !== song.totalListCount
      ? `${song.activeListCount} / ${song.totalListCount}`
      : `${song.activeListCount}`;

  const hasArtistBoost =
    typeof song.artistBoost === "number" && song.artistBoost > 0;
  const boostSummaryRowsHtml = hasArtistBoost
    ? `
          <tr>
            <td>Song Score</td>
            <td class="num-cell"><kbd>${song.baseScore.toFixed(4)}</kbd></td>
          </tr>
          <tr>
            <td>Artist Acclaim Boost</td>
            <td class="num-cell"><kbd>+${song.artistBoost.toFixed(4)}</kbd></td>
          </tr>`
    : "";

  const boostDetails = Array.isArray(song.artistBoostDetails)
    ? song.artistBoostDetails
    : [];
  const boostDetailsHtml =
    hasArtistBoost && boostDetails.length > 0
      ? `
    <section class="stats-section" id="stats-artist-boost-section">
      <h4>Artist Acclaim Boost</h4>
      <table class="striped">
        <thead>
          <tr>
            <th>Other Cited Song</th>
            <th class="num-cell">Boost</th>
          </tr>
        </thead>
        <tbody>
          ${boostDetails
            .map((bd) => {
              const listsText =
                bd.active_list_count === 1
                  ? "1 list"
                  : `${bd.active_list_count} lists`;
              return `
          <tr>
            <td>
              <div class="stats-source-cell">
                <span class="stats-source-text"><strong>${escapeHtml(bd.name)}</strong> <span class="stats-boost-meta">(${escapeHtml(listsText)})</span></span>
              </div>
            </td>
            <td class="num-cell"><kbd>+${bd.contribution.toFixed(2)}</kbd></td>
          </tr>`;
            })
            .join("")}
        </tbody>
      </table>
    </section>`
      : "";

  UI.statsContent.innerHTML = `
    <section class="stats-section">
      <h4>Scoring</h4>
      <table class="striped">
        <tbody>
          <tr>
            <td>Normalized Score</td>
            <td class="num-cell"><kbd class="score-primary-kbd">${song.normalizedScore.toFixed(4)}</kbd></td>
          </tr>
          <tr>
            <td>Raw Score</td>
            <td class="num-cell"><kbd>${song.rawScore.toFixed(4)}</kbd></td>
          </tr>${boostSummaryRowsHtml}
          <tr>
            <td>List Count</td>
            <td class="num-cell"><kbd>${escapeHtml(listCountDisplay)}</kbd></td>
          </tr>
        </tbody>
      </table>
    </section>

    <section class="stats-section">
      <h4>Source Contributions</h4>
      <table class="striped">
        <thead>
          <tr>
            <th>Source</th>
            <th class="num-cell">Value</th>
          </tr>
        </thead>
        <tbody>${rowsHtml}</tbody>
      </table>
    </section>${boostDetailsHtml}
  `;

  openModalDialog(UI.statsModal);
  const scrollContainer = UI.statsModal.querySelector("article");
  if (scrollContainer) scrollContainer.scrollTop = 0;
}

const SVG_NS = "http://www.w3.org/2000/svg";
const CURVE_EQ_RANKS = [1, 2, 3, 5, 10, 20, 50, 100];
let updateActiveCurveViz = null;

function formatCurvePct(weight) {
  const pct = weight * 100;
  if (pct >= 99.95) return "100%";
  if (pct >= 9.95) return `${Math.round(pct)}%`;
  if (pct >= 0.05) return `${pct.toFixed(1)}%`;
  return "<0.1%";
}

function createSvgElement(tag, attrs = {}) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    el.setAttribute(k, String(v));
  }
  return el;
}

function mountCurveVisualizations(initialCurvePosition) {
  const svgEl = document.getElementById("tune-linear-curve-svg");
  const eqEl = document.getElementById("tune-equalizer-bars");
  const eqNoteEl = document.getElementById("tune-equalizer-note");
  if (!svgEl || !eqEl) {
    updateActiveCurveViz = null;
    return;
  }

  // 1. Mount Linear-Axis Ranking Curve SVG (#1 to #100) once
  svgEl.innerHTML = "";
  const width = 520;
  const height = 172;
  const padLeft = 40;
  const padRight = 24;
  const padTop = 26;
  const padBottom = 38;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const xForRank = (r) => padLeft + ((r - 1) / 99) * plotW;
  const yForWeight = (w) => padTop + (1 - clamp(w, 0, 1)) * plotH;

  const sampleRanks = [];
  for (let r = 1; r <= 20; r += 0.5) sampleRanks.push(r);
  for (let r = 21; r <= 100; r += 1) sampleRanks.push(r);

  const buildLinePath = (t) =>
    sampleRanks
      .map((r, i) => {
        const x = xForRank(r).toFixed(1);
        const y = yForWeight(RankingEngine.curveWeight(r, t)).toFixed(1);
        return `${i === 0 ? "M" : "L"}${x},${y}`;
      })
      .join(" ");

  const buildAreaPath = (t) => {
    const line = buildLinePath(t);
    const xEnd = xForRank(100).toFixed(1);
    const xStart = xForRank(1).toFixed(1);
    const yBase = yForWeight(0).toFixed(1);
    return `${line} L${xEnd},${yBase} L${xStart},${yBase} Z`;
  };

  const defs = createSvgElement("defs");
  const grad = createSvgElement("linearGradient", {
    id: "tune-curve-area-grad",
    x1: "0",
    y1: "0",
    x2: "0",
    y2: "1",
  });
  grad.appendChild(
    createSvgElement("stop", {
      offset: "0%",
      "stop-color": "var(--curve-viz-accent, var(--primary))",
      "stop-opacity": "0.32",
    }),
  );
  grad.appendChild(
    createSvgElement("stop", {
      offset: "100%",
      "stop-color": "var(--curve-viz-accent, var(--primary-solid))",
      "stop-opacity": "0.02",
    }),
  );
  defs.appendChild(grad);
  svgEl.appendChild(defs);

  for (const yv of [0, 0.5, 1.0]) {
    const y = yForWeight(yv).toFixed(1);
    svgEl.appendChild(
      createSvgElement("line", {
        x1: padLeft,
        y1: y,
        x2: width - padRight,
        y2: y,
        class: yv === 0 ? "curve-axis-line" : "curve-grid-line",
      }),
    );
    const lbl = createSvgElement("text", {
      x: padLeft - 6,
      y: Number(y) + 3.5,
      "text-anchor": "end",
      class: "curve-axis-text",
    });
    lbl.textContent = `${Math.round(yv * 100)}%`;
    svgEl.appendChild(lbl);
  }

  for (const r of [1, 10, 25, 50, 75, 100]) {
    const x = xForRank(r).toFixed(1);
    svgEl.appendChild(
      createSvgElement("line", {
        x1: x,
        y1: padTop,
        x2: x,
        y2: padTop + plotH,
        class: "curve-grid-line",
      }),
    );
    const lbl = createSvgElement("text", {
      x,
      y: padTop + plotH + 15,
      "text-anchor": "middle",
      class:
        r === 1 || r === 10 || r === 50 || r === 100
          ? "curve-axis-text curve-axis-text-strong"
          : "curve-axis-text",
    });
    lbl.textContent = `#${r}`;
    svgEl.appendChild(lbl);
  }

  const yUnitLbl = createSvgElement("text", {
    x: 4,
    y: 12,
    "text-anchor": "start",
    class: "curve-axis-caption",
  });
  yUnitLbl.textContent = "% of #1 pick";
  svgEl.appendChild(yUnitLbl);

  const xAxisLbl = createSvgElement("text", {
    x: (padLeft + plotW / 2).toFixed(1),
    y: height - 5,
    "text-anchor": "middle",
    class: "curve-axis-caption",
  });
  xAxisLbl.textContent = "Rank on a critic's list";
  svgEl.appendChild(xAxisLbl);

  const areaPath = createSvgElement("path", {
    fill: "url(#tune-curve-area-grad)",
  });
  svgEl.appendChild(areaPath);

  const ghostCons = createSvgElement("path", {
    d: buildLinePath(CONSENSUS_SNAP),
    class: "curve-ghost-line curve-ghost-cons",
  });
  const ghostConv = createSvgElement("path", {
    d: buildLinePath(CONVICTION_SNAP),
    class: "curve-ghost-line curve-ghost-conv",
  });
  svgEl.appendChild(ghostCons);
  svgEl.appendChild(ghostConv);

  const activeLine = createSvgElement("path", {
    class: "curve-active-line",
  });
  svgEl.appendChild(activeLine);

  const callouts = [1, 10, 25, 50, 100].map((r) => {
    const dot = createSvgElement("circle", {
      cx: xForRank(r).toFixed(1),
      cy: yForWeight(1).toFixed(1),
      r: r === 1 ? "3.6" : "4",
      class: "curve-callout-dot",
    });
    const text = createSvgElement("text", {
      x: xForRank(r).toFixed(1),
      y: yForWeight(1) - 8,
      "text-anchor": r === 100 ? "end" : "middle",
      class: "curve-callout-text",
    });
    svgEl.appendChild(dot);
    svgEl.appendChild(text);
    return { rank: r, dot, text };
  });

  // 2. Mount 8-Bar Rank Equalizer once
  eqEl.innerHTML = "";
  const eqCols = CURVE_EQ_RANKS.map((rank) => {
    const basePct = RankingEngine.curveWeight(rank, CONSENSUS_SNAP) * 100;
    const col = document.createElement("div");
    col.className = "curve-eq-col";
    col.dataset.rank = String(rank);
    col.setAttribute("role", "listitem");

    const pctEl = document.createElement("span");
    pctEl.className = "curve-eq-pct";

    const track = document.createElement("div");
    track.className = "curve-eq-track";
    track.setAttribute("aria-hidden", "true");

    const bar = document.createElement("div");
    bar.className = "curve-eq-bar";

    track.appendChild(bar);
    if (rank > 1) {
      const notch = document.createElement("div");
      notch.className = "curve-eq-notch";
      notch.style.bottom = `${basePct.toFixed(1)}%`;
      track.appendChild(notch);
    }

    const rankEl = document.createElement("span");
    rankEl.className = "curve-eq-rank";
    rankEl.textContent = `#${rank}`;

    col.appendChild(pctEl);
    col.appendChild(track);
    col.appendChild(rankEl);
    eqEl.appendChild(col);
    return { col, rank, pctEl, bar };
  });

  updateActiveCurveViz = (curvePosition) => {
    const t = clamp(Number(curvePosition), 0, 100);
    const isAtConsensusDefault = Math.abs(t - CONSENSUS_SNAP) < 0.5;
    areaPath.setAttribute("d", buildAreaPath(t));
    activeLine.setAttribute("d", buildLinePath(t));
    ghostCons.style.opacity = isAtConsensusDefault ? "0.16" : "0.55";
    ghostConv.style.opacity = Math.abs(t - CONVICTION_SNAP) < 0.5 ? "0.16" : "0.55";

    if (eqNoteEl) {
      eqNoteEl.textContent = isAtConsensusDefault
        ? "% of a #1 pick"
        : `Dashed = Default (${CONSENSUS_SNAP})`;
    }

    for (const c of callouts) {
      const w = RankingEngine.curveWeight(c.rank, t);
      const y = yForWeight(w);
      c.dot.setAttribute("cy", y.toFixed(1));
      c.text.setAttribute("y", Math.max(14, y - 7.5).toFixed(1));
      c.text.textContent = c.rank === 1 ? "" : formatCurvePct(w);
    }

    for (const eq of eqCols) {
      const w = RankingEngine.curveWeight(eq.rank, t);
      const pctStr = formatCurvePct(w);
      eq.pctEl.textContent = pctStr;
      eq.bar.style.height = `${Math.max(1.5, w * 100).toFixed(1)}%`;
      eq.col.setAttribute("aria-label", `Rank #${eq.rank}: ${pctStr} of rank #1`);
    }
  };

  updateActiveCurveViz(initialCurvePosition);
}

function buildCurveHelperHtml(curvePosition) {
  const info = RankingEngine.describeCurve(curvePosition);
  const pct10Str = formatCurvePct(RankingEngine.curveWeight(10, curvePosition));
  return `Mode: <strong>${escapeHtml(info.label)}</strong> <span class="slider-helper-sep" aria-hidden="true">·</span> <span class="slider-helper-example">A #10 pick counts for ${escapeHtml(pct10Str)} of a #1</span>`;
}

function renderSettingsUI() {
  if (!APP_DATA || !STATE.config || !UI.tuneContent) return;
  const { ranking, sources } = STATE.config;
  const defaults = APP_DATA.config;
  updateTuneIndicators();

  const createSlider = ({
    category,
    key,
    label,
    shortLabel = "",
    sublabel = "",
    helperHtml = "",
    helperPosition = "below",
  }) => {
    let bounds;
    let currentVal;
    let defaultVal;
    let displayVal;

    if (category === "ranking") {
      bounds = CONFIG_BOUNDS.ranking[key];
      currentVal = ranking[key];
      defaultVal = defaults.ranking[key];
      displayVal =
        key === "min_sources"
          ? String(Math.round(currentVal))
          : formatCurveNumber(currentVal);
    } else if (category === "source_weight") {
      bounds = CONFIG_BOUNDS.source_weight;
      currentVal = sources[key].weight;
      defaultVal = defaults.sources[key].weight;
      displayVal = currentVal.toFixed(2);
    } else {
      bounds = CONFIG_BOUNDS.shadow_rank;
      currentVal = sources[key].shadow_rank;
      defaultVal = defaults.sources[key].shadow_rank;
      displayVal = currentVal.toFixed(1);
    }

    const isModified = Math.abs(currentVal - defaultVal) > TOLERANCE;
    const isMutedSource = category === "source_weight" && currentVal <= 0;
    const isConvictionCurve =
      category === "ranking" &&
      key === "curve_position" &&
      currentVal >= CONVICTION_SNAP - TOLERANCE;
    const idBase = `setting-${category}-${toSourceSlug(key)}`;
    const fillPct = computeRangePct(currentVal, bounds.min, bounds.max);
    const hasResponsiveLabel = Boolean(shortLabel && shortLabel !== label);
    const labelTextHtml = hasResponsiveLabel
      ? `<span class="source-name-full">${escapeHtml(label)}</span><span class="source-name-short">${escapeHtml(shortLabel)}</span>`
      : escapeHtml(label);
    const helperId = helperHtml ? `helper-${idBase}` : "";
    const helperAboveHtml =
      helperHtml && helperPosition === "above"
        ? `<p id="${helperId}" class="slider-helper slider-helper-above">${helperHtml}</p>`
        : "";
    const helperBelowHtml =
      helperHtml && helperPosition !== "above"
        ? `<p id="${helperId}" class="slider-helper">${helperHtml}</p>`
        : "";

    return `
      <div class="slider-row${isMutedSource ? " is-muted-source" : ""}">
        <label id="label-${idBase}" for="${idBase}" class="slider-header ${isModified ? "customized-label" : ""} ${isConvictionCurve ? "is-conviction" : ""}">
          <span class="slider-label-text">${labelTextHtml}${sublabel ? `<span class="slider-sublabel">${escapeHtml(sublabel)}</span>` : ""}</span>
          <kbd id="val-${idBase}">${escapeHtml(displayVal)}</kbd>
        </label>
        ${helperAboveHtml}
        <input
          type="range"
          id="${idBase}"
          min="${bounds.min}"
          max="${bounds.max}"
          step="${bounds.step}"
          value="${currentVal}"
          style="--range-pct: ${fillPct.toFixed(2)}%"
          ${helperId ? `aria-describedby="${helperId}"` : ""}
          data-action="update-setting"
          data-category="${category}"
          data-key="${escapeHtml(key)}"
          data-id-base="${idBase}"
        />
        ${helperBelowHtml}
      </div>
    `;
  };

  const curveVal = ranking.curve_position;
  const isConvictionMode = curveVal >= CONVICTION_SNAP - TOLERANCE;

  const createToggle = ({ category, key, label, helperHtml = "" }) => {
    const currentBool = Boolean(ranking[key]);
    const defaultBool = Boolean(defaults.ranking?.[key]);
    const isModified = currentBool !== defaultBool;
    const idBase = `setting-${category}-${toSourceSlug(key)}`;
    return `
      <div class="toggle-row">
        <div class="toggle-header">
          <label id="label-${idBase}" for="${idBase}" class="toggle-label ${isModified ? "customized-label" : ""}">
            <span class="slider-label-text">${escapeHtml(label)}</span>
          </label>
          <input
            type="checkbox"
            role="switch"
            id="${idBase}"
            class="tune-switch"
            ${currentBool ? "checked" : ""}
            data-action="toggle-setting"
            data-category="${category}"
            data-key="${escapeHtml(key)}"
            data-id-base="${idBase}"
          />
        </div>
        ${helperHtml ? `<p id="helper-${idBase}" class="slider-helper">${helperHtml}</p>` : ""}
      </div>
    `;
  };

  let html = `
    <section class="tune-section tune-curve-section ${isConvictionMode ? "is-conviction" : ""}" id="tune-curve-section">
      <hgroup>
        <h4>Ranking Curve</h4>
        <p>Slide between Consensus Mode (default, favors multi-list agreement) and Conviction Mode (favors critics' top picks).</p>
      </hgroup>
      ${createSlider({
        category: "ranking",
        key: "curve_position",
        label: "Consensus vs. Conviction",
        helperHtml: buildCurveHelperHtml(curveVal),
        helperPosition: "above",
      })}
      <div class="curve-viz-stack" id="curve-viz-stack">
        <div class="curve-viz-panel curve-viz-linear" id="curve-viz-linear">
          <div class="curve-viz-header">
            <span class="curve-viz-title">Ranking Curve Plot (#1–#100)</span>
            <div class="curve-viz-legend" aria-hidden="true">
              <span class="curve-legend-item curve-legend-cons">Consensus (${CONSENSUS_SNAP})</span>
              <span class="curve-legend-item curve-legend-conv">Conviction (${CONVICTION_SNAP})</span>
            </div>
          </div>
          <svg
            id="tune-linear-curve-svg"
            class="curve-linear-svg"
            viewBox="0 0 520 172"
            aria-hidden="true"
          ></svg>
        </div>
        <div class="curve-viz-panel curve-viz-equalizer" id="curve-viz-equalizer">
          <div class="curve-viz-header">
            <span class="curve-viz-title">Weight by List Rank</span>
            <span id="tune-equalizer-note" class="curve-viz-note">% of a #1 pick</span>
          </div>
          <div
            id="tune-equalizer-bars"
            class="curve-eq-grid"
            role="list"
            aria-label="Relative point value by rank"
          ></div>
          <p class="curve-eq-caption">Rank on a critic's list</p>
        </div>
      </div>
    </section>

    <section class="tune-section tune-artist-section" id="tune-artist-section">
      <hgroup>
        <h4>Artist Options</h4>
        <p>Handle artists with multiple songs on the list.</p>
      </hgroup>
      ${createToggle({
        category: "ranking",
        key: "artist_boost",
        label: "Artist Acclaim Boost",
        helperHtml:
          "Boost each artist's top-ranked song based on the scores of their other tracks.",
      })}
      ${createToggle({
        category: "ranking",
        key: "one_per_artist",
        label: "One Song Per Artist",
        helperHtml:
          "Keep only each artist's highest-scoring song.",
      })}
    </section>
  `;

  // Section 2: Source Weights grouped by cluster
  const clustersMeta = APP_DATA.config.clusters || {};
  const byCluster = {};
  Object.keys(sources)
    .sort((a, b) => a.localeCompare(b))
    .forEach((srcKey) => {
      const cl = sources[srcKey].cluster || "Other";
      if (!byCluster[cl]) byCluster[cl] = [];
      byCluster[cl].push(srcKey);
    });

  const orderedClusters = [
    ...CLUSTER_ORDER.filter((c) => byCluster[c]),
    ...Object.keys(byCluster)
      .filter((c) => !CLUSTER_ORDER.includes(c))
      .sort(),
  ];

  html += `
    <section class="tune-section">
      <hgroup>
        <h4>Source Weights</h4>
        <p>Adjust each publication's multiplier. 0.00 mutes a list completely.</p>
      </hgroup>
  `;

  for (const clusterKey of orderedClusters) {
    const meta = clustersMeta[clusterKey] || {};
    const title = meta.name || clusterKey;
    const desc = meta.descriptor || "";
    html += `
      <fieldset>
        <legend>${renderClusterIcon(clusterKey)}<span>${escapeHtml(title)}</span></legend>
        ${desc ? `<p class="cluster-descriptor">${escapeHtml(desc)}</p>` : ""}
        <div class="source-sliders-grid">
          ${byCluster[clusterKey]
            .map((srcKey) => {
              const origSrc = APP_DATA.config.sources[srcKey];
              return createSlider({
                category: "source_weight",
                key: srcKey,
                label: origSrc.full_name || srcKey,
                shortLabel: srcKey,
                sublabel: `(${origSrc.song_count})`,
                helperHtml:
                  origSrc.note && !hasShadowRank(origSrc)
                    ? escapeHtml(origSrc.note)
                    : "",
              });
            })
            .join("")}
        </div>
      </fieldset>
    `;
  }
  html += `</section>`;

  // Section 3: Shadow Ranks (for EVERY source with shadow_rank defined, including hybrid lists)
  const shadowSourceKeys = Object.keys(sources)
    .filter((k) => hasShadowRank(APP_DATA.config.sources[k]))
    .sort((a, b) => a.localeCompare(b));

  if (shadowSourceKeys.length > 0) {
    html += `
      <section class="tune-section">
        <hgroup>
          <h4 class="shadow-ranks-heading">${renderGhostIcon()}<span>Shadow Ranks</span></h4>
          <p>Effective rank assigned to unranked lists and bundled unnumbered picks on hybrid lists.</p>
        </hgroup>
        <div class="source-sliders-grid">
          ${shadowSourceKeys
            .map((srcKey) => {
              const origSrc = APP_DATA.config.sources[srcKey];
              const sub =
                origSrc.type === "ranked"
                  ? `(hybrid · bundled picks)`
                  : `(${origSrc.song_count} unranked)`;
              return createSlider({
                category: "source_shadow",
                key: srcKey,
                label: origSrc.full_name || srcKey,
                shortLabel: srcKey,
                sublabel: sub,
                helperHtml: origSrc.note ? escapeHtml(origSrc.note) : "",
              });
            })
            .join("")}
        </div>
      </section>
    `;
  }

  // Section 4: Song Filters
  html += `
    <section class="tune-section">
      <hgroup>
        <h4>Song Filters</h4>
        <p>Require multi-list agreement before a track appears on the board.</p>
      </hgroup>
      <p id="eligible-songs-counter" style="margin-bottom: 0.9rem;">
        Including <strong>${STATE.rankedSongs.length}</strong> of <strong>${STATE.totalSongs}</strong> songs
      </p>
      ${createSlider({
        category: "ranking",
        key: "min_sources",
        label: "Minimum Source Count",
        helperHtml: "Only include songs cited by at least this many active lists.",
      })}
    </section>
  `;

  UI.tuneContent.innerHTML = html;
  mountCurveVisualizations(curveVal);
}

function updateSetting(category, key, rawValue, idBase = null) {
  if (!APP_DATA || !STATE.config) return;
  clearCopyLinkFeedback();
  const defaults = APP_DATA.config;

  if (
    category === "ranking" &&
    (key === "artist_boost" || key === "one_per_artist")
  ) {
    const parsedBool = parseBoolQueryParam(rawValue);
    if (parsedBool === null) return;
    STATE.config.ranking[key] = parsedBool;
    const defaultBool = Boolean(defaults.ranking?.[key]);
    const targetIdBase =
      idBase || `setting-${category}-${toSourceSlug(key)}`;
    const switchEl = document.getElementById(targetIdBase);
    if (switchEl && switchEl.checked !== parsedBool) {
      switchEl.checked = parsedBool;
    }
    const labelEl = document.getElementById(`label-${targetIdBase}`);
    if (labelEl) {
      labelEl.classList.toggle("customized-label", parsedBool !== defaultBool);
    }
    render();
    if (UI.youtubeModal?.open) renderYouTubeUI();
    if (UI.downloadModal?.open) renderDownloadUI();
    if (STATE.activeView === "year-data") renderYearInDataModal();
    debouncedUpdateURL();
    return;
  }

  const numVal = parseFloat(rawValue);
  if (!Number.isFinite(numVal)) return;

  let storedVal;
  let defaultVal;
  let displayVal;

  if (category === "ranking") {
    const bounds = CONFIG_BOUNDS.ranking[key];
    if (!bounds) return;
    storedVal =
      key === "min_sources"
        ? Math.round(clamp(numVal, bounds.min, bounds.max))
        : clamp(numVal, bounds.min, bounds.max);
    STATE.config.ranking[key] = storedVal;
    defaultVal = defaults.ranking[key];
    displayVal =
      key === "min_sources"
        ? String(storedVal)
        : formatCurveNumber(storedVal);
  } else if (category === "source_weight") {
    if (!STATE.config.sources[key]) return;
    storedVal = Number(
      clamp(
        numVal,
        CONFIG_BOUNDS.source_weight.min,
        CONFIG_BOUNDS.source_weight.max,
      ).toFixed(2),
    );
    STATE.config.sources[key].weight = storedVal;
    defaultVal = defaults.sources[key].weight;
    displayVal = storedVal.toFixed(2);
  } else if (category === "source_shadow") {
    if (!STATE.config.sources[key] || !hasShadowRank(defaults.sources[key])) {
      return;
    }
    storedVal = Number(
      clamp(
        numVal,
        CONFIG_BOUNDS.shadow_rank.min,
        CONFIG_BOUNDS.shadow_rank.max,
      ).toFixed(1),
    );
    STATE.config.sources[key].shadow_rank = storedVal;
    defaultVal = defaults.sources[key].shadow_rank;
    displayVal = storedVal.toFixed(1);
  } else {
    return;
  }

  const targetIdBase =
    idBase || `setting-${category}-${toSourceSlug(key)}`;
  const sliderEl = document.getElementById(targetIdBase);
  if (sliderEl && sliderEl.value !== String(storedVal)) {
    sliderEl.value = String(storedVal);
  }
  if (sliderEl) syncRangeFill(sliderEl);
  const valEl = document.getElementById(`val-${targetIdBase}`);
  if (valEl) valEl.textContent = displayVal;

  const labelEl = document.getElementById(`label-${targetIdBase}`);
  if (labelEl) {
    labelEl.classList.toggle(
      "customized-label",
      Math.abs(storedVal - defaultVal) > TOLERANCE,
    );
  }
  if (category === "source_weight") {
    sliderEl
      ?.closest(".slider-row")
      ?.classList.toggle("is-muted-source", storedVal <= 0);
  }

  if (category === "ranking" && key === "curve_position") {
    const isConvictionMode = storedVal >= CONVICTION_SNAP - TOLERANCE;
    if (labelEl) {
      labelEl.classList.toggle("is-conviction", isConvictionMode);
    }
    const curveSectionEl = document.getElementById("tune-curve-section");
    if (curveSectionEl) {
      curveSectionEl.classList.toggle("is-conviction", isConvictionMode);
    }
    const helperEl = document.getElementById(`helper-${targetIdBase}`);
    if (helperEl) helperEl.innerHTML = buildCurveHelperHtml(storedVal);
    if (updateActiveCurveViz) updateActiveCurveViz(storedVal);
  }

  render();
  if (UI.youtubeModal?.open) renderYouTubeUI();
  if (UI.downloadModal?.open) renderDownloadUI();
  if (STATE.activeView === "year-data") renderYearInDataModal();
  debouncedUpdateURL();
}

function getExportEmptyStateMessage() {
  const viewFilteredOnly =
    STATE.rankedSongs.length > 0 && hasActiveViewFilters();
  return viewFilteredOnly
    ? "No songs match your search or filters. Clear or adjust your search, Genre, or List filters first."
    : "No songs match your current filters. Adjust Song Filters in Tune Ranking first.";
}

function renderYouTubeUI(
  count = STATE.youtube.count,
  preference = STATE.youtube.preference,
) {
  STATE.youtube.count = count;
  STATE.youtube.preference = preference;

  if (UI.youtubeSubtitle) {
    UI.youtubeSubtitle.innerHTML = isRankingCustomized()
      ? `Play the top songs on YouTube with your <strong class="tuned-text"><svg class="tuned-badge-icon" aria-hidden="true"><use href="#icon-sliders"></use></svg>tuned</strong> ranking`
      : "Play the top songs as an unnamed playlist on YouTube";
  }

  if (!UI.youtubeContent || !UI.youtubeFooter) return;

  if (STATE.songs.length === 0) {
    UI.youtubeContent.innerHTML = `
      <p class="status-warn" style="text-align: center;">
        ${escapeHtml(getExportEmptyStateMessage())}
      </p>
    `;
    UI.youtubeFooter.innerHTML = `<button type="button" class="secondary close-modal">Close</button>`;
    return;
  }

  const songsToExport = STATE.songs.slice(0, count);
  const validIds = [];
  const missingSongs = [];

  for (const song of songsToExport) {
    const id =
      preference === "audio"
        ? song.media?.youtube?.music_id || song.media?.youtube?.video_id
        : song.media?.youtube?.video_id || song.media?.youtube?.music_id;

    if (id && /^[A-Za-z0-9_-]{6,20}$/.test(id)) {
      validIds.push(id);
    } else {
      missingSongs.push(song);
    }
  }

  const playlistUrl = `https://www.youtube.com/watch_videos?video_ids=${validIds.join(",")}`;
  const chipClass = (active) => (active ? "" : "outline secondary");
  const filterNote =
    songsToExport.length < count && STATE.songs.length < STATE.totalSongs
      ? ' <span style="color: var(--text-muted);">(limited by active filters)</span>'
      : "";

  UI.youtubeContent.innerHTML = `
    <fieldset>
      <legend>Media preference</legend>
      <div class="chip-group">
        <button type="button" class="${chipClass(preference === "videos")}" aria-pressed="${preference === "videos" ? "true" : "false"}" data-action="yt-preference" data-preference="videos" data-count="${count}">Music Videos</button>
        <button type="button" class="${chipClass(preference === "audio")}" aria-pressed="${preference === "audio" ? "true" : "false"}" data-action="yt-preference" data-preference="audio" data-count="${count}">Audio Only</button>
      </div>
    </fieldset>

    <fieldset>
      <legend>Songs to include</legend>
      <div class="chip-group">
        <button type="button" class="${chipClass(count === 10)}" aria-pressed="${count === 10 ? "true" : "false"}" data-action="yt-count" data-count="10" data-preference="${preference}">Top 10</button>
        <button type="button" class="${chipClass(count === 25)}" aria-pressed="${count === 25 ? "true" : "false"}" data-action="yt-count" data-count="25" data-preference="${preference}">Top 25</button>
        <button type="button" class="${chipClass(count === 50)}" aria-pressed="${count === 50 ? "true" : "false"}" data-action="yt-count" data-count="50" data-preference="${preference}">Top 50</button>
      </div>
    </fieldset>

    <div>
      <p>Ready to play <strong>${validIds.length}</strong> songs on YouTube${filterNote}.</p>
      ${
        missingSongs.length > 0
          ? `<p class="status-note status-warn">${missingSongs.length} ${missingSongs.length === 1 ? "song" : "songs"} without a YouTube ID will be skipped:</p>
             <ul class="missing-list">
               ${missingSongs.map((s) => `<li>${escapeHtml(s.artist)} — ${escapeHtml(s.name)}</li>`).join("")}
             </ul>`
          : `<p class="status-note status-ok">All requested songs have playable YouTube IDs.</p>`
      }
    </div>
  `;

  UI.youtubeFooter.innerHTML =
    validIds.length === 0
      ? `
    <button type="button" disabled>Listen on YouTube</button>
    <button type="button" class="secondary close-modal">Close</button>
  `
      : `
    <a
      href="${escapeHtml(playlistUrl)}"
      role="button"
      target="_blank"
      rel="noopener noreferrer"
    >Listen on YouTube</a>
    <button type="button" class="secondary close-modal">Close</button>
  `;
}

function renderDownloadUI(
  count = STATE.download.count,
  selectAll = STATE.download.selectAll,
) {
  STATE.download.count = count;
  STATE.download.selectAll = Boolean(selectAll);

  if (UI.downloadSubtitle) {
    UI.downloadSubtitle.innerHTML = isRankingCustomized()
      ? `Download the top songs from your <strong class="tuned-text"><svg class="tuned-badge-icon" aria-hidden="true"><use href="#icon-sliders"></use></svg>tuned</strong> ranking as CSV`
      : "Download as CSV and import to the streaming service of your choice";
  }

  if (!UI.downloadContent || !UI.downloadFooter) return;

  if (STATE.songs.length === 0) {
    UI.downloadContent.innerHTML = `
      <p class="status-warn" style="text-align: center;">
        ${escapeHtml(getExportEmptyStateMessage())}
      </p>
    `;
    UI.downloadFooter.className = "modal-controls";
    UI.downloadFooter.innerHTML = `<button type="button" class="secondary close-modal">Close</button>`;
    return;
  }

  const totalEligible = STATE.songs.length;
  const isAllSelected = Boolean(STATE.download.selectAll);
  const requestedCount = isAllSelected ? totalEligible : count;
  const effectiveCount =
    requestedCount >= totalEligible ? totalEligible : requestedCount;
  const songsToExport = STATE.songs.slice(0, effectiveCount);
  const missingIsrc = songsToExport.filter((s) => !isValidIsrc(s.id));

  const chipClass = (active) => (active ? "" : "outline secondary");
  const filterNote =
    STATE.songs.length < STATE.totalSongs &&
    (songsToExport.length < requestedCount || isAllSelected || count >= totalEligible)
      ? ' <span style="color: var(--text-muted);">(limited by active filters)</span>'
      : "";

  UI.downloadContent.innerHTML = `
    <fieldset>
      <legend>Songs to include</legend>
      <div class="chip-group">
        <button type="button" class="${chipClass(!isAllSelected && count === 25)}" aria-pressed="${!isAllSelected && count === 25 ? "true" : "false"}" data-action="dl-count" data-count="25">Top 25</button>
        <button type="button" class="${chipClass(!isAllSelected && count === 100)}" aria-pressed="${!isAllSelected && count === 100 ? "true" : "false"}" data-action="dl-count" data-count="100">Top 100</button>
        <button type="button" class="${chipClass(!isAllSelected && count === 200)}" aria-pressed="${!isAllSelected && count === 200 ? "true" : "false"}" data-action="dl-count" data-count="200">Top 200</button>
        <button type="button" class="${chipClass(!isAllSelected && count === 500)}" aria-pressed="${!isAllSelected && count === 500 ? "true" : "false"}" data-action="dl-count" data-count="500">Top 500</button>
        <button type="button" class="${chipClass(isAllSelected)}" aria-pressed="${isAllSelected ? "true" : "false"}" data-action="dl-count" data-count="${totalEligible}" data-all="1">All (${totalEligible})</button>
      </div>
    </fieldset>

    <div>
      <p>Ready to download <strong>${songsToExport.length}</strong> songs as UTF-8 CSV${filterNote}.</p>
      ${
        missingIsrc.length > 0
          ? `<p class="status-note status-warn">${missingIsrc.length} ${missingIsrc.length === 1 ? "song lacks an" : "songs lack"} ISRC code (platform URLs are still included in the CSV):</p>
             <ul class="missing-list">
               ${missingIsrc.map((s) => `<li>${escapeHtml(s.artist)} — ${escapeHtml(s.name)}</li>`).join("")}
             </ul>`
          : `<p class="status-note status-ok">All selected songs include ISRC codes.</p>`
      }
    </div>
  `;

  if (STATE.download.downloaded) {
    UI.downloadFooter.className = "modal-controls stacked-footer";
    UI.downloadFooter.innerHTML = `
      <p style="font-size: 0.9rem;"><strong>Next step:</strong> Import the downloaded CSV into your streaming service:</p>
      <div class="import-services-wrapper">
        <a href="https://soundiiz.com/transfer-playlist-and-favorites" role="button" class="outline" target="_blank" rel="noopener noreferrer">Import via Soundiiz</a>
        <a href="https://www.tunemymusic.com/transfer" role="button" class="outline" target="_blank" rel="noopener noreferrer">Import via TuneMyMusic</a>
      </div>
      <div class="footer-row">
        <button type="button" data-action="download-csv" data-count="${effectiveCount}">Download Again</button>
        <button type="button" class="secondary close-modal">Close</button>
      </div>
    `;
  } else {
    UI.downloadFooter.className = "modal-controls";
    UI.downloadFooter.innerHTML = `
      <button type="button" data-action="download-csv" data-count="${effectiveCount}">Download CSV</button>
      <button type="button" class="secondary close-modal">Close</button>
    `;
  }
}

function downloadCSV(count) {
  const songsToExport = STATE.songs.slice(0, count);
  const headers = [
    "rank",
    "title",
    "artist",
    "isrc",
    "spotify_id",
    "youtube_id",
    "youtube_music_id",
    "apple_music_url",
    "bandcamp_url",
    "soundcloud_url",
    "other_url",
  ];

  const rows = songsToExport.map((song) => {
    const isrc = isValidIsrc(song.id) ? song.id.toUpperCase() : "";
    return [
      escapeCSVField(song.rank),
      escapeCSVField(song.name),
      escapeCSVField(song.artist),
      escapeCSVField(isrc),
      escapeCSVField(song.media?.spotify?.id || ""),
      escapeCSVField(song.media?.youtube?.video_id || ""),
      escapeCSVField(song.media?.youtube?.music_id || ""),
      escapeCSVField(song.media?.apple?.url || ""),
      escapeCSVField(song.media?.bandcamp?.url || ""),
      escapeCSVField(song.media?.soundcloud?.url || ""),
      escapeCSVField(song.media?.other?.url || ""),
    ].join(",");
  });

  const csvContent = [headers.join(","), ...rows].join("\n");
  const blob = new Blob(["\uFEFF" + csvContent], {
    type: "text/csv;charset=utf-8;",
  });
  const blobUrl = URL.createObjectURL(blob);
  const year = APP_DATA?.year || 2026;

  const link = document.createElement("a");
  link.href = blobUrl;
  link.download = `the-stereo-record-${year}-top-${songsToExport.length}.csv`;
  link.style.display = "none";
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(blobUrl);

  STATE.download.downloaded = true;
  renderDownloadUI(
    STATE.download.selectAll ? STATE.songs.length : count,
    STATE.download.selectAll,
  );
}

function populateSourcesTables() {
  if (!APP_DATA?.config?.sources) return;
  const sources = APP_DATA.config.sources;
  const clustersMeta = APP_DATA.config.clusters || {};

  const ranked = [];
  const unranked = [];

  for (const [key, src] of Object.entries(sources)) {
    const cluster = src.cluster || "";
    const item = {
      key,
      name: src.full_name || key,
      url: safeExternalUrl(src.url),
      songCount: src.song_count || 0,
      cluster,
      clusterName: clustersMeta[cluster]?.name || cluster,
      note: src.note || "",
    };
    if (src.type === "unranked") unranked.push(item);
    else ranked.push(item);
  }

  const cmpSource = (a, b) =>
    a.cluster.localeCompare(b.cluster) ||
    a.name.localeCompare(b.name) ||
    b.songCount - a.songCount;

  ranked.sort(cmpSource);
  unranked.sort(cmpSource);

  const renderRow = (s) => {
    const iconSvg = s.cluster ? renderClusterIcon(s.cluster) : "";
    const clusterIconHtml =
      iconSvg && s.clusterName
        ? `<abbr class="source-cluster-icon icon-tooltip" tabindex="0" data-tooltip="${escapeHtml(s.clusterName)}" data-placement="right">${iconSvg}<span class="sr-only">${escapeHtml(s.clusterName)}</span></abbr>`
        : "";
    const nameHtml = s.url
      ? `<a href="${escapeHtml(s.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(s.name)}</a>`
      : escapeHtml(s.name);
    const sourceTextHtml = s.note
      ? `<div class="about-source-text">${nameHtml}<span class="about-source-note">${escapeHtml(s.note)}</span></div>`
      : nameHtml;
    return `
      <tr>
        <td>
          <div class="about-source-cell">
            ${clusterIconHtml}
            ${sourceTextHtml}
          </div>
        </td>
        <td class="num-cell">${s.songCount}</td>
      </tr>
    `;
  };

  const rankedBody = document.querySelector("#ranked-sources-table tbody");
  if (rankedBody) {
    rankedBody.innerHTML =
      ranked.map(renderRow).join("") ||
      '<tr><td colspan="2">No ranked sources</td></tr>';
  }

  const unrankedBody = document.querySelector("#unranked-sources-table tbody");
  if (unrankedBody) {
    unrankedBody.innerHTML =
      unranked.map(renderRow).join("") ||
      '<tr><td colspan="2">No unranked sources</td></tr>';
  }
}

function syncLiveBarVisibility() {
  const isYearData = STATE.activeView === "year-data";
  const showBar = Boolean(STATE.liveBarOpen && !isYearData);
  if (UI.liveBar) UI.liveBar.hidden = !showBar;
  document.body.classList.toggle("live-bar-open", showBar);
  if (showBar) syncLiveTuneBarUI();
}

function setLiveBarOpen(open) {
  STATE.liveBarOpen = Boolean(open);
  syncLiveBarVisibility();
}

function resetAllToDefaults() {
  if (!APP_DATA) return;
  clearCopyLinkFeedback();
  STATE.config = cloneConfig(APP_DATA.config);
  STATE.config.ranking.artist_boost = Boolean(
    STATE.config.ranking.artist_boost,
  );
  STATE.config.ranking.one_per_artist = Boolean(
    STATE.config.ranking.one_per_artist,
  );
  render();
  if (UI.tuneModal?.open) renderSettingsUI();
  if (UI.youtubeModal?.open) renderYouTubeUI();
  if (UI.downloadModal?.open) renderDownloadUI();
  if (STATE.activeView === "year-data") renderYearInDataModal();
  updateURL(STATE.config);
}

function isCurveRangeInput(el) {
  return Boolean(
    el &&
      el.tagName === "INPUT" &&
      el.type === "range" &&
      (el.id === "live-curve-slider" ||
        (el.dataset.category === "ranking" &&
          el.dataset.key === "curve_position")),
  );
}

function resolveCurveInputVal(slider) {
  if (activeCurveDrag && activeCurveDrag.slider === slider) {
    const detented = applyCurveDetent(activeCurveDrag.raw);
    if (
      detented !== activeCurveDrag.lastDetented &&
      CURVE_DETENTS.includes(detented)
    ) {
      try {
        navigator.vibrate?.(6);
      } catch (_) {}
    }
    activeCurveDrag.lastDetented = detented;
    slider.value = String(detented);
    return detented;
  }
  return slider.value;
}

function wireTuneAndModalEvents() {
  document.addEventListener(
    "pointerdown",
    (e) => {
      if (e.pointerType === "mouse" && e.button !== 0) return;
      const slider = e.target.closest?.("input[type='range']");
      if (!isCurveRangeInput(slider)) return;
      activeCurveDrag = {
        slider,
        raw: pointerRawCurveValue(slider, e.clientX),
        lastDetented: Number(slider.value),
      };
    },
    true,
  );

  document.addEventListener(
    "pointermove",
    (e) => {
      if (!activeCurveDrag) return;
      activeCurveDrag.raw = pointerRawCurveValue(
        activeCurveDrag.slider,
        e.clientX,
      );
    },
    true,
  );

  const clearCurveDrag = () => {
    activeCurveDrag = null;
  };
  document.addEventListener("pointerup", clearCurveDrag, true);
  document.addEventListener("pointercancel", clearCurveDrag, true);
  window.addEventListener("blur", clearCurveDrag);
  window.addEventListener("contextmenu", clearCurveDrag, true);

  // Live-Tuning Bar controls
  UI.liveSlider?.addEventListener("input", (e) => {
    const val = resolveCurveInputVal(e.target);
    updateSetting("ranking", "curve_position", val);
  });

  UI.liveResetBtn?.addEventListener("click", () => {
    resetAllToDefaults();
  });

  document
    .getElementById("live-tune-expand")
    ?.addEventListener("click", () => {
      setLiveBarOpen(false);
      renderSettingsUI();
      openModalDialog(UI.tuneModal, { returnFocusEl: UI.openTuneBtn });
    });

  document
    .getElementById("live-tune-close")
    ?.addEventListener("click", () => {
      const hadFocusInBar = Boolean(
        UI.liveBar && UI.liveBar.contains(document.activeElement),
      );
      setLiveBarOpen(false);
      if (
        hadFocusInBar &&
        STATE.activeView === "ranking" &&
        UI.openTuneBtn &&
        UI.openTuneBtn.getClientRects().length > 0
      ) {
        UI.openTuneBtn.focus({ preventScroll: true });
      }
    });

  // Tune modal slider inputs & switch toggles
  UI.tuneModal?.addEventListener("input", (e) => {
    const slider = e.target.closest("[data-action='update-setting']");
    if (!slider) return;
    const val = isCurveRangeInput(slider)
      ? resolveCurveInputVal(slider)
      : slider.value;
    updateSetting(
      slider.dataset.category,
      slider.dataset.key,
      val,
      slider.dataset.idBase,
    );
  });

  UI.tuneModal?.addEventListener("change", (e) => {
    const toggle = e.target.closest("[data-action='toggle-setting']");
    if (!toggle) return;
    updateSetting(
      toggle.dataset.category,
      toggle.dataset.key,
      Boolean(toggle.checked),
      toggle.dataset.idBase,
    );
  });

  // YouTube modal chips
  UI.youtubeModal?.addEventListener("click", (e) => {
    const actionEl = e.target.closest("[data-action]");
    if (!actionEl) return;
    const action = actionEl.dataset.action;
    if (action === "yt-preference" || action === "yt-count") {
      const hadFocus = document.activeElement === actionEl;
      const countAttr = actionEl.dataset.count || "";
      const prefAttr = actionEl.dataset.preference || "";
      renderYouTubeUI(parseInt(countAttr, 10), prefAttr);
      if (hadFocus && UI.youtubeContent) {
        const selector =
          action === "yt-preference"
            ? `[data-action="yt-preference"][data-preference="${CSS.escape(prefAttr)}"]`
            : `[data-action="yt-count"][data-count="${CSS.escape(countAttr)}"]`;
        UI.youtubeContent
          .querySelector(selector)
          ?.focus({ preventScroll: true });
      }
    }
  });

  // Download modal chips & CSV trigger
  UI.downloadModal?.addEventListener("click", (e) => {
    const actionEl = e.target.closest("[data-action]");
    if (!actionEl) return;
    const count = parseInt(actionEl.dataset.count, 10);
    if (actionEl.dataset.action === "dl-count") {
      const hadFocus = document.activeElement === actionEl;
      const isAll = actionEl.dataset.all === "1";
      const countAttr = actionEl.dataset.count || "";
      if (
        STATE.download.selectAll !== isAll ||
        (!isAll && STATE.download.count !== count)
      ) {
        STATE.download.downloaded = false;
      }
      renderDownloadUI(count, isAll);
      if (hadFocus && UI.downloadContent) {
        const selector = isAll
          ? '[data-action="dl-count"][data-all="1"]'
          : `[data-action="dl-count"][data-count="${CSS.escape(countAttr)}"]:not([data-all])`;
        UI.downloadContent
          .querySelector(selector)
          ?.focus({ preventScroll: true });
      }
    } else if (actionEl.dataset.action === "download-csv") {
      const hadFocus = document.activeElement === actionEl;
      e.preventDefault();
      downloadCSV(count);
      if (hadFocus && UI.downloadFooter) {
        UI.downloadFooter
          .querySelector('[data-action="download-csv"]')
          ?.focus({ preventScroll: true });
      }
    }
  });
}

// --- site/js/year-in-data.js ---
/**
 * Year in Data summary computation, 1:1 HTML renderer (matching site_shells.py),
 * cross_year.json sidecar loader, and #ranking-view <-> #year-data-view navigation.
 */


function ensureCrossYearSidecar(targetYear = APP_DATA?.year) {
  const year = Number(targetYear);
  if (!Number.isFinite(year) || year <= 0) return Promise.resolve(null);

  if (Object.prototype.hasOwnProperty.call(STATE.crossYearByYear, year)) {
    const cached = STATE.crossYearByYear[year];
    if (APP_DATA && Number(APP_DATA.year) === year) {
      STATE.crossYearSidecar = cached;
    }
    return Promise.resolve(cached);
  }
  if (STATE.crossYearFetchPromises[year]) {
    return STATE.crossYearFetchPromises[year];
  }

  const manifest = STATE.availableYears || [];
  if (
    manifest.length > 0 &&
    !manifest.some((entry) => Number(entry.year) === year - 1)
  ) {
    STATE.crossYearByYear[year] = null;
    if (APP_DATA && Number(APP_DATA.year) === year) {
      STATE.crossYearSidecar = null;
    }
    return Promise.resolve(null);
  }

  const promise = fetch(`/data/${encodeURIComponent(year)}/cross_year.json`)
    .then((resp) => (resp.ok ? resp.json() : null))
    .catch(() => null)
    .then((payload) => {
      delete STATE.crossYearFetchPromises[year];
      if (STATE.crossYearFetchPromise === promise) {
        STATE.crossYearFetchPromise = null;
      }
      const validPayload =
        payload && Number(payload.year) === year ? payload : null;
      STATE.crossYearByYear[year] = validPayload;
      if (!APP_DATA || Number(APP_DATA.year) === year) {
        STATE.crossYearSidecar = validPayload;
      }
      if (APP_DATA && Number(APP_DATA.year) === year) {
        STATE.yearDataCache = null;
        if (STATE.activeView === "year-data") {
          renderYearInDataModal();
        }
      }
      return validPayload;
    });

  STATE.crossYearFetchPromises[year] = promise;
  STATE.crossYearFetchPromise = promise;
  return promise;
}

function computeCrossYearSplits(rankedCons, consMap) {
  const sidecar = STATE.crossYearSidecar;
  if (
    !sidecar ||
    !Array.isArray(sidecar.songs) ||
    Number(sidecar.year) !== Number(APP_DATA?.year)
  ) {
    return null;
  }

  const rows = [];
  for (const item of sidecar.songs) {
    const currSong = consMap.get(item.song_id);
    if (!currSong || !Array.isArray(item.prior_citations)) continue;
    let priorScore = 0;
    const priorBadges = [];
    for (const cit of item.prior_citations) {
      const effRank = Number(cit.effective_rank);
      const weight = Number(cit.weight);
      if (!Number.isFinite(effRank) || effRank < 1 || !Number.isFinite(weight) || weight <= 0) {
        continue;
      }
      priorScore += weight * RankingEngine.curveWeight(effRank, CONSENSUS_SNAP);
      if (cit.badge) priorBadges.push(String(cit.badge));
    }
    if (priorScore <= 0 || priorBadges.length === 0) continue;

    const currScore = currSong.rawScore;
    const combinedScore = currScore + priorScore;
    let higherCount = 0;
    for (const other of rankedCons) {
      if (other.id !== currSong.id && other.rawScore > combinedScore) {
        higherCount += 1;
      }
    }
    const combinedRank = 1 + higherCount;

    rows.push({
      id: currSong.id,
      name: currSong.name,
      artist: currSong.artist,
      currCount: currSong.totalListCount || currSong.list_count || 0,
      priorCount: priorBadges.length,
      currScore,
      priorScore,
      combinedScore,
      currRank: currSong.rank,
      combinedRank,
      priorBadges,
    });
  }

  if (rows.length === 0) return null;
  rows.sort(
    (a, b) =>
      a.combinedRank - b.combinedRank ||
      b.combinedScore - a.combinedScore ||
      codepointCmp(a.name, b.name),
  );
  const maxCombinedScore = Math.max(
    1e-6,
    ...rows.map((r) => r.combinedScore),
  );
  return {
    priorYear: Number(sidecar.prior_year),
    maxCombinedScore,
    rows,
  };
}

function computeYearInDataSummary() {
  if (!APP_DATA) return null;
  if (STATE.yearDataCache && STATE.yearDataCache.year === APP_DATA.year) {
    return STATE.yearDataCache;
  }

  const songs = APP_DATA.songs || [];
  const sourcesCfg = APP_DATA.config?.sources || {};
  const sourceKeys = Object.keys(sourcesCfg);
  const totalSongs = songs.length;
  const totalSources = sourceKeys.length;
  let totalCitations = 0;
  let exclusiveSongCount = 0;

  const artistGroups = new Map();
  const artistPubSets = new Map();
  const genreAllCounts = new Map();
  const maxRankedSlot = {};

  for (const song of songs) {
    const lc = Number(song.list_count || song.sources?.length || 0);
    totalCitations += lc;
    if (lc === 1) exclusiveSongCount += 1;

    const aKey = artistGroupKey(song);
    let grp = artistGroups.get(aKey);
    if (!grp) {
      grp = [];
      artistGroups.set(aKey, grp);
    }
    grp.push(song);

    let pubSet = artistPubSets.get(aKey);
    if (!pubSet) {
      pubSet = new Set();
      artistPubSets.set(aKey, pubSet);
    }
    for (const cit of song.sources || []) {
      pubSet.add(cit.name);
      if (
        !cit.uses_shadow_rank &&
        typeof cit.rank === "number" &&
        Number.isFinite(cit.rank)
      ) {
        const slot = Math.ceil(cit.rank);
        if (!maxRankedSlot[cit.name] || slot > maxRankedSlot[cit.name]) {
          maxRankedSlot[cit.name] = slot;
        }
      }
    }

    const gTags = song._genreTags || splitSongGenres(song.genres);
    for (const g of gTags) {
      genreAllCounts.set(g, (genreAllCounts.get(g) || 0) + 1);
    }
  }

  const totalArtists = artistGroups.size;
  let exclusiveArtistCount = 0;
  for (const pubSet of artistPubSets.values()) {
    if (pubSet.size <= 1) exclusiveArtistCount += 1;
  }

  // Compute baseline Consensus (C=25), Artist Boost, and Conviction (C=75) rankings
  const baseConsCfg = cloneConfig(APP_DATA.config);
  baseConsCfg.ranking.curve_position = CONSENSUS_SNAP;
  baseConsCfg.ranking.min_sources = 1;
  baseConsCfg.ranking.artist_boost = false;
  baseConsCfg.ranking.one_per_artist = false;

  const baseBoostCfg = cloneConfig(baseConsCfg);
  baseBoostCfg.ranking.artist_boost = true;

  const baseConvCfg = cloneConfig(baseConsCfg);
  baseConvCfg.ranking.curve_position = CONVICTION_SNAP;

  const rankedCons = RankingEngine.compute(songs, baseConsCfg);
  const rankedBoost = RankingEngine.compute(songs, baseBoostCfg);
  const rankedConv = RankingEngine.compute(songs, baseConvCfg);

  const consMap = new Map(rankedCons.map((s) => [s.id, s]));
  const boostMap = new Map(rankedBoost.map((s) => [s.id, s]));
  const convMap = new Map(rankedConv.map((s) => [s.id, s]));

  // 1. Top Artists by cumulative raw score
  const artistRows = [];
  for (const [aKey, grp] of artistGroups.entries()) {
    const sortedTracks = [...grp].sort(
      (a, b) =>
        (consMap.get(a.id)?.rank || 9999) - (consMap.get(b.id)?.rank || 9999),
    );
    const scores = sortedTracks.map((t) => consMap.get(t.id)?.rawScore || 0);
    const totalRaw = scores.reduce((acc, v) => acc + v, 0);
    const leadTrack = sortedTracks[0];
    const consRank = consMap.get(leadTrack.id)?.rank || 9999;
    const boostRank = boostMap.get(leadTrack.id)?.rank || consRank;
    artistRows.push({
      key: aKey,
      name: pickPrimaryArtistDisplayName(grp),
      songCount: grp.length,
      pubCount: artistPubSets.get(aKey)?.size || 0,
      citeCount: grp.reduce((acc, t) => acc + Number(t.list_count || 0), 0),
      totalRaw,
      leadScore: scores[0] || 0,
      secondScore: scores[1] || 0,
      restScore: scores.slice(2).reduce((acc, v) => acc + v, 0),
      leadSongName: leadTrack.name,
      consRank,
      boostRank,
      boostGain: consRank - boostRank,
    });
  }
  artistRows.sort(
    (a, b) =>
      b.totalRaw - a.totalRaw ||
      b.pubCount - a.pubCount ||
      codepointCmp(a.name, b.name),
  );
  const topArtists = artistRows.slice(0, 12);
  const maxArtistRaw = topArtists[0]?.totalRaw || 1;

  // 2. Publication Exclusivity vs Shared Consensus
  const pubExclCounts = new Map(sourceKeys.map((k) => [k, 0]));
  for (const song of songs) {
    if (song.list_count === 1 && song.sources?.[0]) {
      const sk = song.sources[0].name;
      if (pubExclCounts.has(sk)) {
        pubExclCounts.set(sk, pubExclCounts.get(sk) + 1);
      }
    }
  }
  const pubRows = sourceKeys.map((sk) => {
    const cfg = sourcesCfg[sk];
    const count = Number(cfg.song_count || 1);
    const excl = pubExclCounts.get(sk) || 0;
    const exclPct = (100 * excl) / Math.max(1, count);
    return {
      key: sk,
      fullName: cfg.full_name || sk,
      cluster: cfg.cluster || "Other",
      songCount: count,
      exclCount: excl,
      sharedCount: Math.max(0, count - excl),
      exclPct,
      sharedPct: Math.max(0, 100 - exclPct),
    };
  });
  const pubsByExclDesc = [...pubRows].sort(
    (a, b) =>
      b.exclPct - a.exclPct ||
      b.songCount - a.songCount ||
      codepointCmp(a.key, b.key),
  );
  const pubsBySharedDesc = [...pubRows].sort(
    (a, b) =>
      a.exclPct - b.exclPct ||
      b.songCount - a.songCount ||
      codepointCmp(a.key, b.key),
  );

  // 3. Conviction Passion Risers & Boldest #1/#2 Lone Wolves
  const passionRisers = [];
  for (const convSong of rankedConv.slice(0, 25)) {
    if ((convSong.totalListCount || convSong.list_count || 0) < 2) continue;
    const consRank = consMap.get(convSong.id)?.rank || convSong.rank;
    const gain = consRank - convSong.rank;
    if (gain < 3) continue;
    const topCit = convSong.sourceDetails?.[0];
    let topBadge = "";
    if (topCit) {
      const srcCfg = sourcesCfg[topCit.name];
      const displayName = srcCfg?.card_name || topCit.name;
      if (topCit.uses_shadow_rank) {
        const maxSlot = maxRankedSlot[topCit.name];
        const songCount = srcCfg?.song_count ?? "";
        const topN =
          srcCfg?.type === "unranked" ? songCount : maxSlot || songCount;
        const badgeSuffix = srcCfg?.badge_label
          ? srcCfg.badge_label
          : `Top ${topN}`;
        topBadge = `${displayName} ${badgeSuffix}`;
      } else {
        topBadge = `${displayName} #${formatRankValue(topCit.rank)}`;
      }
    }
    passionRisers.push({
      id: convSong.id,
      artist: convSong.artist,
      name: convSong.name,
      listCount: convSong.totalListCount || convSong.list_count,
      consRank,
      convRank: convSong.rank,
      gain,
      topBadge,
    });
  }
  passionRisers.sort((a, b) => b.gain - a.gain || a.convRank - b.convRank);

  const loneWolves = [];
  for (const song of songs) {
    if (song.list_count !== 1 || !song.sources?.[0]) continue;
    const cit = song.sources[0];
    if (cit.uses_shadow_rank || typeof cit.rank !== "number" || cit.rank > 2) {
      continue;
    }
    const srcCfg = sourcesCfg[cit.name];
    if (!srcCfg) continue;
    loneWolves.push({
      id: song.id,
      artist: song.artist,
      name: song.name,
      source: cit.name,
      rank: cit.rank,
      weight: Number(srcCfg.weight || 0),
      genres: song.genres || "",
    });
  }
  loneWolves.sort(
    (a, b) =>
      a.rank - b.rank ||
      b.weight - a.weight ||
      codepointCmp(a.source, b.source),
  );

  // 4. Genre Top-50 Punch vs Full Catalog
  const top50Songs = rankedCons.slice(0, 50);
  const top50Denom = Math.max(1, top50Songs.length);
  const genreTop50Counts = new Map();
  for (const s of top50Songs) {
    const gTags = s._genreTags || splitSongGenres(s.genres);
    for (const g of gTags) {
      genreTop50Counts.set(g, (genreTop50Counts.get(g) || 0) + 1);
    }
  }
  const allGenresSorted = Array.from(genreAllCounts.entries())
    .map(([genre, count]) => {
      const top50Count = genreTop50Counts.get(genre) || 0;
      const allPct = (100 * count) / Math.max(1, totalSongs);
      const top50Pct = (100 * top50Count) / top50Denom;
      const punch = allPct > 0 ? top50Pct / allPct : 0;
      return { genre, count, top50Count, allPct, top50Pct, punch };
    })
    .sort((a, b) => b.count - a.count || codepointCmp(a.genre, b.genre));

  const topGenres = allGenresSorted.slice(0, 10);
  const maxGenrePct = Math.max(
    1,
    ...topGenres.map((g) => Math.max(g.allPct, g.top50Pct)),
  );

  const crossYearSplits = computeCrossYearSplits(rankedCons, consMap);

  const summary = {
    year: APP_DATA.year,
    totalSongs,
    totalSources,
    totalCitations,
    exclusiveSongCount,
    exclusiveSongPct: (100 * exclusiveSongCount) / Math.max(1, totalSongs),
    totalArtists,
    exclusiveArtistCount,
    exclusiveArtistPct:
      (100 * exclusiveArtistCount) / Math.max(1, totalArtists),
    distinctGenreCount: genreAllCounts.size,
    topArtists,
    maxArtistRaw,
    crossYearSplits,
    pubsByExclDesc,
    pubsBySharedDesc,
    passionRisers: passionRisers.slice(0, 6),
    loneWolves: loneWolves.slice(0, 6),
    topGenres,
    maxGenrePct,
  };
  STATE.yearDataCache = summary;
  return summary;
}

function renderYearDataPubRow(pub) {
  return `
    <button
      type="button"
      class="yd-click-row yd-pub-row"
      data-action="yd-filter-list"
      data-list="${escapeHtml(pub.key)}"
      title="Filter leaderboard to ${escapeHtml(pub.fullName)}"
    >
      <span class="yd-pub-name">
        ${renderClusterIcon(pub.cluster)}
        <span class="yd-pub-title">${escapeHtml(pub.key)}</span>
        <span class="yd-row-dim">(${pub.songCount})</span>
      </span>
      <span class="yd-stack-track" aria-hidden="true">
        <span class="yd-stack-shared" style="width: ${pub.sharedPct.toFixed(1)}%"></span>
        <span class="yd-stack-excl" style="width: ${pub.exclPct.toFixed(1)}%"></span>
      </span>
      <span class="yd-pub-pct">${jsRound(pub.exclPct)}% excl</span>
    </button>
  `;
}

function renderYearInDataModal() {
  if (!UI.yearDataContent || !APP_DATA) return;
  const data = computeYearInDataSummary();
  if (!data) return;

  const boostActive = Boolean(STATE.config?.ranking?.artist_boost);
  const currentCurve = Number(
    STATE.config?.ranking?.curve_position ?? CONSENSUS_SNAP,
  );
  const inConviction = currentCurve >= 65;

  const artistsHtml = data.topArtists
    .map((a, idx) => {
      const wLead = (100 * a.leadScore) / data.maxArtistRaw;
      const wSec = (100 * a.secondScore) / data.maxArtistRaw;
      const wRest = (100 * a.restScore) / data.maxArtistRaw;
      const boostNote =
        a.boostGain >= 3
          ? `<span class="yd-inline-pill">+${a.boostGain} w/ +Acclaim</span>`
          : "";
      return `
        <button
          type="button"
          class="yd-click-row yd-artist-row"
          data-action="yd-filter-artist"
          data-artist="${escapeHtml(a.name)}"
          title="Filter songs to ${escapeHtml(a.name)}"
        >
          <div class="yd-row-top">
            <span class="yd-row-label">
              <span class="yd-rank-num">${idx + 1}.</span>
              <strong>${escapeHtml(a.name)}</strong>
              ${boostNote}
            </span>
            <span class="yd-row-meta">${a.pubCount} lists · ${a.songCount} ${a.songCount === 1 ? "song" : "songs"}</span>
          </div>
          <div class="yd-stack-track yd-artist-track" aria-hidden="true">
            <span class="yd-seg-lead" style="width: ${wLead.toFixed(2)}%"></span>
            ${wSec > 0 ? `<span class="yd-seg-second" style="width: ${wSec.toFixed(2)}%"></span>` : ""}
            ${wRest > 0 ? `<span class="yd-seg-rest" style="width: ${wRest.toFixed(2)}%"></span>` : ""}
          </div>
        </button>
      `;
    })
    .join("");

  let crossYearHtml = "";
  if (data.crossYearSplits && data.crossYearSplits.rows.length > 0) {
    const priorYear = data.crossYearSplits.priorYear;
    const shortCurr = String(data.year).slice(-2);
    const shortPrior = String(priorYear).slice(-2);
    const splitRowsHtml = data.crossYearSplits.rows
      .map((s) => {
        const wCurr =
          (100 * s.currScore) / data.crossYearSplits.maxCombinedScore;
        const wPrior =
          (100 * s.priorScore) / data.crossYearSplits.maxCombinedScore;
        return `
          <button
            type="button"
            class="yd-click-row yd-split-row"
            data-action="yd-jump-song"
            data-song-id="${escapeHtml(s.id)}"
            title="Jump to ${escapeHtml(s.name)} by ${escapeHtml(s.artist)}"
          >
            <div class="yd-row-top">
              <span class="yd-row-label">
                <strong>${escapeHtml(s.name)}</strong>
                <span class="yd-row-dim">${escapeHtml(s.artist)}</span>
              </span>
              <span class="yd-split-right">
                <span class="yd-row-meta">${s.currCount} in &rsquo;${escapeHtml(shortCurr)} + ${s.priorCount} in &rsquo;${escapeHtml(shortPrior)}</span>
                <span class="yd-inline-pill">#${s.currRank} &rarr; #${s.combinedRank} combined</span>
              </span>
            </div>
            <div class="yd-stack-track yd-artist-track" aria-hidden="true">
              <span class="yd-seg-lead" style="width: ${wCurr.toFixed(2)}%"></span>
              <span class="yd-seg-prior" style="width: ${wPrior.toFixed(2)}%"></span>
            </div>
            <div class="yd-prior-cites">
              <span class="yd-prior-year-tag">${priorYear}:</span> ${s.priorBadges.map(escapeHtml).join(" · ")}
            </div>
          </button>
        `;
      })
      .join("");

    crossYearHtml = `
      <hr />

      <section class="yd-section" id="yd-cross-year-section">
        <div class="yd-section-head">
          <hgroup>
            <h4>Songs split across ${priorYear} &amp; ${data.year}</h4>
            <p>Publications had different rules for how to handle songs released in late ${priorYear} that broke big in ${data.year}, splitting votes for those songs across the two years. Combining the reviews estimates where they might've ranked this year.</p>
          </hgroup>
        </div>
        <div class="yd-legend-inline" aria-hidden="true">
          <span><i class="yd-swatch yd-seg-lead"></i>${data.year} points</span>
          <span><i class="yd-swatch yd-seg-prior"></i>+${priorYear} points (non-overlapping lists)</span>
        </div>
        <div class="yd-list-stack">${splitRowsHtml}</div>
      </section>
    `;
  }

  const pubSectionBody = STATE.yearDataAllLists
    ? `<div class="yd-list-stack">${data.pubsByExclDesc.map(renderYearDataPubRow).join("")}</div>`
    : `
      <div class="yd-two-col">
        <div class="yd-subcard">
          <h5>Most deep cuts (1-list picks)</h5>
          <div class="yd-list-stack">
            ${data.pubsByExclDesc.slice(0, 6).map(renderYearDataPubRow).join("")}
          </div>
        </div>
        <div class="yd-subcard">
          <h5>Most shared picks</h5>
          <div class="yd-list-stack">
            ${data.pubsBySharedDesc.slice(0, 6).map(renderYearDataPubRow).join("")}
          </div>
        </div>
      </div>
    `;

  const taste3dCallout =
    Number(data.year) === 2026
      ? `
      <div class="yd-callout-row">
        <div>
          <strong>Interactive 3D publication taste &amp; contrast space</strong>
          <p>Rotate all ${data.totalSources} publications in 3D and compare any two lists head-to-head.</p>
        </div>
        <a
          href="/analysis/2026/taste-space-3d.html"
          target="_blank"
          rel="noopener noreferrer"
          class="yd-link-btn"
        >Open 3D map <svg aria-hidden="true"><use href="#icon-external"></use></svg></a>
      </div>
    `
      : "";

  const risersHtml = data.passionRisers
    .map(
      (s) => `
      <button
        type="button"
        class="yd-click-row yd-song-row"
        data-action="yd-jump-song"
        data-song-id="${escapeHtml(s.id)}"
        title="Jump to ${escapeHtml(s.name)} by ${escapeHtml(s.artist)}"
      >
        <div class="yd-song-main">
          <strong>${escapeHtml(s.name)}</strong>
          <span class="yd-song-artist">${escapeHtml(s.artist)}</span>
        </div>
        <div class="yd-song-badges">
          ${s.topBadge ? `<span class="yd-cite-tag">${escapeHtml(s.topBadge)}</span>` : ""}
          <span class="yd-shift-tag is-conviction">#${s.consRank} &rarr; #${s.convRank}</span>
        </div>
      </button>
    `,
    )
    .join("");

  const loneWolvesHtml = data.loneWolves
    .map(
      (s) => `
      <button
        type="button"
        class="yd-click-row yd-song-row"
        data-action="yd-jump-song"
        data-song-id="${escapeHtml(s.id)}"
        title="Jump to ${escapeHtml(s.name)} by ${escapeHtml(s.artist)}"
      >
        <div class="yd-song-main">
          <strong>${escapeHtml(s.name)}</strong>
          <span class="yd-song-artist">${escapeHtml(s.artist)}</span>
        </div>
        <div class="yd-song-badges">
          <span class="yd-cite-tag is-lone">${escapeHtml(s.source)} <b>#${escapeHtml(formatRankValue(s.rank))}</b></span>
        </div>
      </button>
    `,
    )
    .join("");

  const genresHtml = data.topGenres
    .map((g) => {
      const wTop50 = (100 * g.top50Pct) / data.maxGenrePct;
      const wAll = (100 * g.allPct) / data.maxGenrePct;
      const punchBadge =
        g.punch >= 1.45
          ? `<span class="yd-inline-pill">${g.punch.toFixed(1)}&times; Top 50</span>`
          : g.top50Count === 0
            ? `<span class="yd-row-dim">0 in Top 50</span>`
            : "";
      return `
        <button
          type="button"
          class="yd-click-row yd-genre-row"
          data-action="yd-filter-genre"
          data-genre="${escapeHtml(g.genre)}"
          title="Filter songs to ${escapeHtml(g.genre)}"
        >
          <div class="yd-row-top">
            <span class="yd-row-label">
              <strong>${escapeHtml(g.genre)}</strong>
              ${punchBadge}
            </span>
            <span class="yd-row-meta">Top 50: ${jsRound(g.top50Pct)}% · All: ${g.allPct.toFixed(1)}% (${g.count})</span>
          </div>
          <div class="yd-dual-bars" aria-hidden="true">
            <span class="yd-bar-top50" style="width: ${wTop50.toFixed(1)}%"></span>
            <span class="yd-bar-all" style="width: ${wAll.toFixed(1)}%"></span>
          </div>
        </button>
      `;
    })
    .join("");

  const numYear = Number(data.year);
  const deepDiveHref =
    numYear === 2025
      ? "https://github.com/eandx1/consensus-best-songs-2025#analysis"
      : `https://github.com/eandx1/consensus-best-songs/blob/main/years/${encodeURIComponent(data.year)}/YEAR_IN_DATA.md`;
  const deepDiveDesc =
    numYear === 2025
      ? "Read the original 2025 repository analysis, exclusivity tables, and ranking calibration notes on GitHub."
      : numYear === 2026
        ? "Full 9-part 2026 report on GitHub — including 2025↔2026 calendar-split songs, 84% artist turnover, the Nov–Dec ballot cutoff cliff, and 16 SVG charts."
        : `Read the full ${data.year} Year in Data empirical analysis, methodology notes, and SVG charts on GitHub.`;

  UI.yearDataContent.innerHTML = `
    <div class="yd-kpi-grid" role="list" aria-label="${escapeHtml(String(data.year))} dataset summary">
      <div class="yd-kpi-card" role="listitem">
        <span class="yd-kpi-val">${data.totalSongs.toLocaleString("en-US")}</span>
        <span class="yd-kpi-label">Unique songs</span>
        <span class="yd-kpi-sub">${data.totalCitations.toLocaleString("en-US")} total citations</span>
      </div>
      <div class="yd-kpi-card" role="listitem">
        <span class="yd-kpi-val">${data.exclusiveSongPct.toFixed(1)}%</span>
        <span class="yd-kpi-label">1-list songs</span>
        <span class="yd-kpi-sub">${data.exclusiveSongCount.toLocaleString("en-US")} single-list picks</span>
      </div>
      <div class="yd-kpi-card" role="listitem">
        <span class="yd-kpi-val">${data.totalArtists.toLocaleString("en-US")}</span>
        <span class="yd-kpi-label">Primary artists</span>
        <span class="yd-kpi-sub">${data.exclusiveArtistPct.toFixed(1)}% cited on 1 list</span>
      </div>
      <div class="yd-kpi-card" role="listitem">
        <span class="yd-kpi-val">${data.distinctGenreCount.toLocaleString("en-US")}</span>
        <span class="yd-kpi-label">Distinct genres</span>
        <span class="yd-kpi-sub">across ${data.totalSources} critic lists</span>
      </div>
    </div>

    <section class="yd-section">
      <div class="yd-section-head">
        <hgroup>
          <h4>Artists of the year &amp; vote-splitting</h4>
          <p>When critics pick different songs by a given artist, it splits their acclaim across their tracks. You can use the Artist Acclaim Boost feature to boost their top song based on the rankings of their others.</p>
        </hgroup>
        <button
          type="button"
          class="outline secondary yd-head-btn ${boostActive ? "is-active" : ""}"
          data-action="yd-toggle-acclaim"
        >${boostActive ? "Acclaim Boost: On" : "Try Acclaim Boost"}</button>
      </div>
      <div class="yd-legend-inline" aria-hidden="true">
        <span><i class="yd-swatch yd-seg-lead"></i>Lead song</span>
        <span><i class="yd-swatch yd-seg-second"></i>2nd song</span>
        <span><i class="yd-swatch yd-seg-rest"></i>3rd+ songs</span>
      </div>
      <div class="yd-list-stack">${artistsHtml}</div>
    </section>
    ${crossYearHtml}

    <hr />

    <section class="yd-section">
      <div class="yd-section-head">
        <hgroup>
          <h4>Deep-cut lists vs. consensus lists</h4>
          <p>Most songs (${jsRound(data.exclusiveSongPct)}%) appear on only one critic list! Deep-cut lists with a higher percentage of exclusive songs spotlight niche discoveries nobody else picked while consensus lists focus on widely shared hits.</p>
        </hgroup>
        <button
          type="button"
          class="outline secondary yd-head-btn"
          data-action="yd-toggle-all-pubs"
        >${STATE.yearDataAllLists ? "Show top 12" : `Show all ${data.totalSources}`}</button>
      </div>
      <div class="yd-legend-inline" aria-hidden="true">
        <span><i class="yd-swatch yd-stack-shared"></i>Shared (2+ lists)</span>
        <span><i class="yd-swatch yd-stack-excl"></i>1-list exclusive</span>
      </div>
      ${pubSectionBody}
      ${taste3dCallout}
    </section>

    <hr />

    <section class="yd-section">
      <div class="yd-section-head">
        <hgroup>
          <h4>Conviction risers &amp; boldest #1 lone wolves</h4>
          <p>Switching from the default Consensus Mode ranking to Conviction Mode rewards #1 passion picks over broad multi-list agreement. Here are some of the biggest ranking movers in Conviction Mode and some of the exclusive single-list #1 and #2 picks.</p>
        </hgroup>
        <button
          type="button"
          class="outline secondary yd-head-btn"
          data-action="yd-set-curve"
          data-curve="${inConviction ? CONSENSUS_SNAP : CONVICTION_SNAP}"
        >${inConviction ? `Switch to Consensus (${CONSENSUS_SNAP})` : `Try Conviction (${CONVICTION_SNAP})`}</button>
      </div>
      <div class="yd-two-col">
        <div class="yd-subcard">
          <h5>Multi-list Conviction risers (C = 75)</h5>
          <div class="yd-list-stack">${risersHtml}</div>
        </div>
        <div class="yd-subcard">
          <h5>Single-list #1 / #2 lone wolves</h5>
          <div class="yd-list-stack">${loneWolvesHtml}</div>
        </div>
      </div>
    </section>

    <hr />

    <section class="yd-section">
      <div class="yd-section-head">
        <hgroup>
          <h4>Genre mix: Top 50 vs. full catalog</h4>
          <p>Comparing each genre's share of the Top 50 against all ${data.totalSongs.toLocaleString("en-US")} cited songs shows which styles critics rallied around near the top versus sounds spread across hundreds of single-list picks.</p>
        </hgroup>
      </div>
      <div class="yd-legend-inline" aria-hidden="true">
        <span><i class="yd-swatch yd-bar-top50"></i>Consensus Top 50 (%)</span>
        <span><i class="yd-swatch yd-bar-all"></i>All ${data.totalSongs.toLocaleString("en-US")} songs (%)</span>
      </div>
      <div class="yd-list-stack">${genresHtml}</div>
    </section>

    <div class="yd-callout-row yd-github-callout">
      <div>
        <strong>Full empirical essay &amp; charts on GitHub</strong>
        <p>${escapeHtml(deepDiveDesc)}</p>
      </div>
      <a
        href="${escapeHtml(deepDiveHref)}"
        target="_blank"
        rel="noopener noreferrer"
        class="yd-link-btn"
      >Read report <svg aria-hidden="true"><use href="#icon-external"></use></svg></a>
    </div>
  `;
}

function syncYearSwitcherHrefs(isYearData = STATE.activeView === "year-data") {
  const suffix = isYearData ? "year-in-data/" : "";
  document
    .querySelectorAll("#menu-year-list a.menu-year-pill, #header-year-menu a.header-year-option")
    .forEach((linkEl) => {
      const m = linkEl.getAttribute("href")?.match(/^\/(\d{4})\//);
      if (m) {
        linkEl.setAttribute("href", `/${m[1]}/${suffix}`);
      }
    });
}

function setViewMode(
  view,
  { pushHistory = false, scrollY = 0, scrollToTarget = true } = {},
) {
  const isYearData = view === "year-data";
  if (isYearData && STATE.activeView === "ranking") {
    STATE.lastRankingScrollY = window.scrollY;
    STATE.lastRankingDisplayLimit = STATE.displayLimit;
  }
  STATE.activeView = isYearData ? "year-data" : "ranking";

  if (UI.rankingView) {
    UI.rankingView.hidden = isYearData;
  }
  if (UI.yearDataView) {
    UI.yearDataView.hidden = !isYearData;
  }
  document.body.classList.toggle("view-year-data", isYearData);
  syncLiveBarVisibility();
  document.querySelectorAll(".nav-item-ranking-only").forEach((li) => {
    li.hidden = isYearData;
  });
  document.querySelectorAll(".nav-item-year-data-only").forEach((li) => {
    li.hidden = !isYearData;
  });
  syncYearSwitcherHrefs(isYearData);

  const menuLink = document.getElementById("open-year-data-menu");
  if (menuLink) {
    if (isYearData) {
      menuLink.setAttribute("aria-current", "page");
    } else {
      menuLink.removeAttribute("aria-current");
    }
  }

  if (isYearData && APP_DATA) {
    closeFilterPopover();
    renderYearInDataModal();
    ensureCrossYearSidecar();
  }

  syncDocumentMeta(isYearData);

  if (STATE.player.open) {
    syncPlayerDisplayMode();
  }

  if (pushHistory) {
    updateURL(STATE.config, {
      historyMethod: "pushState",
      forceYearDataPath: isYearData,
      forceRankingPath: !isYearData,
      state: { scrollY },
    });
  }

  if (scrollToTarget) {
    window.scrollTo({ top: scrollY, behavior: "instant" });
  }
  if (!isYearData) {
    STATE.lastRankingScrollY = window.scrollY;
    STATE.lastRankingDisplayLimit = STATE.displayLimit;
  }
}

function handleYearDataModalAction(actionEl) {
  const action = actionEl.dataset.action;
  if (!action) return;

  if (action === "yd-toggle-all-pubs") {
    STATE.yearDataAllLists = !STATE.yearDataAllLists;
    renderYearInDataModal();
    return;
  }

  if (action === "yd-toggle-acclaim") {
    saveHistoryScrollPosition();
    const nextVal = !Boolean(STATE.config?.ranking?.artist_boost);
    setViewMode("ranking", { pushHistory: false, scrollToTarget: false });
    updateSetting("ranking", "artist_boost", nextVal);
    window.scrollTo({ top: 0, behavior: "instant" });
    updateURL(STATE.config, {
      historyMethod: "pushState",
      forceRankingPath: true,
      state: { scrollY: 0 },
    });
    return;
  }

  if (action === "yd-set-curve") {
    const targetCurve = Number(actionEl.dataset.curve);
    if (Number.isFinite(targetCurve)) {
      saveHistoryScrollPosition();
      setViewMode("ranking", { pushHistory: false, scrollToTarget: false });
      updateSetting("ranking", "curve_position", targetCurve);
      window.scrollTo({ top: 0, behavior: "instant" });
      updateURL(STATE.config, {
        historyMethod: "pushState",
        forceRankingPath: true,
        state: { scrollY: 0 },
      });
    }
    return;
  }

  if (action === "yd-filter-artist") {
    const artist = actionEl.dataset.artist || "";
    if (!artist) return;
    saveHistoryScrollPosition();
    STATE.filters.query = artist;
    STATE.filters.genres.clear();
    STATE.filters.lists.clear();
    if (UI.searchInput) UI.searchInput.value = artist;
    STATE.filterPanelOpen = true;
    STATE.displayLimit = INITIAL_DISPLAY_LIMIT;
    if (STATE.config?.ranking) {
      if (STATE.config.ranking.one_per_artist) {
        STATE.config.ranking.one_per_artist = false;
      }
      if (STATE.config.ranking.min_sources > 1) {
        STATE.config.ranking.min_sources = 1;
      }
    }
    if (APP_DATA && STATE.config?.sources) {
      const artistSongs = RankingEngine.filterRanked(APP_DATA.songs || [], {
        query: artist,
      });
      const hasActiveCitation = artistSongs.some((rawSong) =>
        (rawSong.sources || []).some(
          (cit) => Number(STATE.config.sources[cit.name]?.weight) > 0,
        ),
      );
      if (artistSongs.length > 0 && !hasActiveCitation) {
        for (const rawSong of artistSongs) {
          for (const cit of rawSong.sources || []) {
            const defaultWeight =
              APP_DATA.config?.sources?.[cit.name]?.weight;
            if (
              STATE.config.sources[cit.name] &&
              typeof defaultWeight === "number" &&
              defaultWeight > 0
            ) {
              STATE.config.sources[cit.name].weight = defaultWeight;
            }
          }
        }
      }
    }
    setViewMode("ranking", { pushHistory: false, scrollToTarget: false });
    render();
    if (UI.tuneModal?.open) renderSettingsUI();
    window.scrollTo({ top: 0, behavior: "instant" });
    updateURL(STATE.config, {
      historyMethod: "pushState",
      forceRankingPath: true,
      state: { scrollY: 0 },
    });
    return;
  }

  if (action === "yd-filter-list") {
    const listKey = actionEl.dataset.list || "";
    if (!listKey) return;
    saveHistoryScrollPosition();
    STATE.filters.query = "";
    if (UI.searchInput) UI.searchInput.value = "";
    STATE.filters.genres.clear();
    STATE.filters.lists = new Set([listKey]);
    STATE.filterPanelOpen = true;
    STATE.displayLimit = INITIAL_DISPLAY_LIMIT;
    if (STATE.config?.ranking && STATE.config.ranking.min_sources > 1) {
      STATE.config.ranking.min_sources = 1;
    }
    if (
      STATE.config?.sources?.[listKey] &&
      Number(STATE.config.sources[listKey].weight) <= 0
    ) {
      const defaultWeight = APP_DATA?.config?.sources?.[listKey]?.weight;
      if (typeof defaultWeight === "number" && defaultWeight > 0) {
        STATE.config.sources[listKey].weight = defaultWeight;
      }
    }
    setViewMode("ranking", { pushHistory: false, scrollToTarget: false });
    render();
    if (UI.tuneModal?.open) renderSettingsUI();
    window.scrollTo({ top: 0, behavior: "instant" });
    updateURL(STATE.config, {
      historyMethod: "pushState",
      forceRankingPath: true,
      state: { scrollY: 0 },
    });
    return;
  }

  if (action === "yd-filter-genre") {
    const genre = actionEl.dataset.genre || "";
    if (!genre) return;
    saveHistoryScrollPosition();
    STATE.filters.query = "";
    if (UI.searchInput) UI.searchInput.value = "";
    STATE.filters.lists.clear();
    STATE.filters.genres = new Set([genre]);
    STATE.filterPanelOpen = true;
    STATE.displayLimit = INITIAL_DISPLAY_LIMIT;
    setViewMode("ranking", { pushHistory: false, scrollToTarget: false });
    render();
    window.scrollTo({ top: 0, behavior: "instant" });
    updateURL(STATE.config, {
      historyMethod: "pushState",
      forceRankingPath: true,
      state: { scrollY: 0 },
    });
    return;
  }

  if (action === "yd-jump-song") {
    const songId = actionEl.dataset.songId || "";
    if (!songId) return;
    saveHistoryScrollPosition();
    let idx = STATE.songs.findIndex((s) => s.id === songId);
    if (idx === -1) {
      STATE.filters.query = "";
      if (UI.searchInput) UI.searchInput.value = "";
      STATE.filters.genres.clear();
      STATE.filters.lists.clear();
      if (STATE.config?.ranking?.min_sources > 1) {
        STATE.config.ranking.min_sources = 1;
      }
      render();
      if (UI.tuneModal?.open) renderSettingsUI();
      idx = STATE.songs.findIndex((s) => s.id === songId);
    }
    if (idx === -1 && APP_DATA && STATE.config) {
      const rawSong = (APP_DATA.songs || []).find((s) => s.id === songId);
      if (rawSong) {
        let changed = false;
        if (STATE.config.ranking?.one_per_artist) {
          STATE.config.ranking.one_per_artist = false;
          changed = true;
        }
        const cites = rawSong.sources || [];
        const hasActiveSource = cites.some(
          (cit) => Number(STATE.config.sources?.[cit.name]?.weight) > 0,
        );
        if (!hasActiveSource) {
          for (const cit of cites) {
            const defaultWeight = APP_DATA.config?.sources?.[cit.name]?.weight;
            if (
              STATE.config.sources?.[cit.name] &&
              typeof defaultWeight === "number" &&
              defaultWeight > 0
            ) {
              STATE.config.sources[cit.name].weight = defaultWeight;
              changed = true;
            }
          }
        }
        if (changed) {
          render();
          if (UI.tuneModal?.open) renderSettingsUI();
          idx = STATE.songs.findIndex((s) => s.id === songId);
        }
      }
    }
    if (idx !== -1 && idx >= STATE.displayLimit) {
      STATE.displayLimit = Math.min(
        STATE.songs.length,
        idx < 100 ? 100 : idx < 200 ? 200 : idx < 500 ? 500 : STATE.songs.length,
      );
      render();
    }
    setViewMode("ranking", { pushHistory: false, scrollToTarget: false });
    const cardEl = UI.songList?.querySelector(
      `article.song-card[data-song-id="${CSS.escape(songId)}"]`,
    );
    if (cardEl) {
      cardEl.scrollIntoView({
        behavior: "instant",
        block: "center",
      });
    }
    STATE.lastRankingScrollY = window.scrollY;
    STATE.lastRankingDisplayLimit = STATE.displayLimit;
    updateURL(STATE.config, {
      historyMethod: "pushState",
      forceRankingPath: true,
      state: { scrollY: window.scrollY },
    });
  }
}

// --- site/app.js ---
/**
 * The Stereo Record — Main ES Module Entry Point
 *
 * Coordinates year payload loading, song card & filter bar rendering,
 * global navigation/keyboard shortcuts, and sub-module initialization.
 */


async function fetchYearsManifest() {
  const resp = await fetch("/data/years.json");
  if (!resp.ok) throw new Error(`HTTP ${resp.status} loading years.json`);
  const data = await resp.json();
  return Array.isArray(data) ? data : [];
}

async function fetchYearPayload() {
  const pathMatch = window.location.pathname.match(/^\/(\d{4})(?:\/|$)/);
  if (pathMatch) {
    const year = pathMatch[1];
    const yearNum = Number(year);
    if (
      isYearInDataPath() &&
      document.getElementById("yd-cross-year-section")
    ) {
      ensureCrossYearSidecar(yearNum);
    }
    const manifestPromise = fetchYearsManifest()
      .catch(() => [])
      .then((manifest) => {
        STATE.availableYears = [...manifest].sort(
          (a, b) => Number(b.year) - Number(a.year),
        );
        ensureCrossYearSidecar(yearNum);
        return manifest;
      });
    const [payload] = await Promise.all([
      fetch(`/data/${year}/data.json`).then((resp) => {
        if (!resp.ok) throw new Error(`HTTP ${resp.status} loading ${year}`);
        return resp.json();
      }),
      manifestPromise,
    ]);
    return payload;
  }

  const manifest = await fetchYearsManifest();
  STATE.availableYears = [...manifest].sort(
    (a, b) => Number(b.year) - Number(a.year),
  );
  const activeEntry =
    manifest.find((e) => e.default) || manifest[0];
  if (!activeEntry || !activeEntry.data_path) {
    throw new Error("No default year configured in years.json");
  }

  ensureCrossYearSidecar(activeEntry.year);
  const dataResp = await fetch(activeEntry.data_path);
  if (!dataResp.ok) {
    throw new Error(`HTTP ${dataResp.status} loading ${activeEntry.data_path}`);
  }
  return dataResp.json();
}

// ============================================================================
// Main Song Card List & Live State Rendering
// ============================================================================

function formatCardCitation(citation, idx) {
  const srcCfg = STATE.config.sources[citation.name];
  if (!srcCfg) return "";

  const isMuted = Number(srcCfg.weight) <= 0;
  const pillClass = isMuted ? "source-pill is-muted" : "source-pill";
  const usesShadow = Boolean(citation.uses_shadow_rank);
  const sourceKey = escapeHtml(citation.name);
  const displayLabel = escapeHtml(srcCfg.card_name || citation.name);
  const titleLabel = escapeHtml(srcCfg.full_name || citation.name);
  const tooltipText = isMuted
    ? `Read ${titleLabel} review (muted · 0 weight)`
    : `Read ${titleLabel} review`;
  if (!usesShadow) {
    const rankLabel = escapeHtml(formatRankValue(citation.rank));
    return `<button type="button" class="${pillClass}" data-action="show-reviews" data-index="${idx}" data-source="${sourceKey}" title="${tooltipText}">${displayLabel} <b>#${rankLabel}</b></button>`;
  }
  const maxSlot = STATE.maxRankedSlot?.[citation.name];
  const topN =
    srcCfg.type === "unranked" ? srcCfg.song_count : maxSlot || srcCfg.song_count;
  const badgeText = srcCfg.badge_label
    ? escapeHtml(srcCfg.badge_label)
    : `Top ${topN}`;
  return `<button type="button" class="${pillClass}" data-action="show-reviews" data-index="${idx}" data-source="${sourceKey}" title="${tooltipText}">${displayLabel} <b>${badgeText}</b></button>`;
}

function buildListenLinksHtml(media) {
  if (!media) return "";
  const items = [];

  if (media.youtube?.video_id) {
    const url = safeExternalUrl(
      `https://www.youtube.com/watch?v=${encodeURIComponent(media.youtube.video_id)}`,
    );
    if (url) {
      items.push(
        `<li><a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer"><svg aria-hidden="true"><use href="#icon-youtube"></use></svg>YouTube</a></li>`,
      );
    }
  }

  if (media.youtube?.music_id) {
    const url = safeExternalUrl(
      `https://music.youtube.com/watch?v=${encodeURIComponent(media.youtube.music_id)}`,
    );
    if (url) {
      items.push(
        `<li><a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer"><svg aria-hidden="true"><use href="#icon-ytmusic"></use></svg>YTM</a></li>`,
      );
    }
  }

  if (media.spotify?.id) {
    const url = safeExternalUrl(
      `https://open.spotify.com/track/${encodeURIComponent(media.spotify.id)}`,
    );
    if (url) {
      items.push(
        `<li><a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer"><svg aria-hidden="true"><use href="#icon-spotify"></use></svg>Spotify</a></li>`,
      );
    }
  }

  const appleUrl = safeExternalUrl(media.apple?.url);
  if (appleUrl) {
    items.push(
      `<li><a href="${escapeHtml(appleUrl)}" target="_blank" rel="noopener noreferrer"><svg aria-hidden="true"><use href="#icon-apple"></use></svg>Apple</a></li>`,
    );
  }

  const bandcampUrl = safeExternalUrl(media.bandcamp?.url);
  if (bandcampUrl) {
    items.push(
      `<li><a href="${escapeHtml(bandcampUrl)}" target="_blank" rel="noopener noreferrer"><svg aria-hidden="true"><use href="#icon-bandcamp"></use></svg>Bandcamp</a></li>`,
    );
  }

  const soundcloudUrl = safeExternalUrl(media.soundcloud?.url);
  if (soundcloudUrl) {
    items.push(
      `<li><a href="${escapeHtml(soundcloudUrl)}" target="_blank" rel="noopener noreferrer"><svg aria-hidden="true"><use href="#icon-soundcloud"></use></svg>SoundCloud</a></li>`,
    );
  }

  const otherUrl = safeExternalUrl(media.other?.url);
  if (otherUrl) {
    items.push(
      `<li><a href="${escapeHtml(otherUrl)}" target="_blank" rel="noopener noreferrer"><svg aria-hidden="true"><use href="#icon-external"></use></svg>Other</a></li>`,
    );
  }

  if (items.length === 0) return "";
  return `<div class="listen-nav" role="group" aria-label="Listen links"><ul>${items.join("")}</ul></div>`;
}

function updateLoadMoreButton() {
  if (!UI.loadMoreBtn) return;
  const total = STATE.songs.length;
  const remaining = total - STATE.displayLimit;
  if (remaining <= 0) {
    UI.loadMoreBtn.hidden = true;
    return;
  }

  UI.loadMoreBtn.hidden = false;
  const nextTarget = getNextDisplayLimit(STATE.displayLimit, total);
  const nextStep = nextTarget - STATE.displayLimit;

  UI.loadMoreBtn.textContent =
    nextTarget < total
      ? `Show More (${nextStep})`
      : `Show All (${remaining})`;
}

function renderErrorState(title, message) {
  stopMiniPlayer();
  if (UI.songList) {
    UI.songList.innerHTML = `
      <article class="state-card error-state">
        <svg aria-hidden="true"><use href="#icon-disc"></use></svg>
        <h3>${escapeHtml(title)}</h3>
        <p>${escapeHtml(message)}</p>
        <button type="button" data-action="refresh-page">Refresh Page</button>
      </article>
    `;
  }
  if (UI.loadMoreBtn) UI.loadMoreBtn.hidden = true;
}

function closeFilterPopover() {
  setFilterPopover(null);
}

function setFilterPopover(which) {
  const prev = STATE.openFilterPopover;
  const next = prev === which ? null : which;
  STATE.openFilterPopover = next;
  if (UI.genreFilterInput && (prev === "genre" || next === "genre")) {
    UI.genreFilterInput.value = "";
  }
  if (UI.listFilterInput && (prev === "list" || next === "list")) {
    UI.listFilterInput.value = "";
  }
  if (UI.genrePopover && UI.genreTrigger) {
    const isGenre = next === "genre";
    UI.genrePopover.hidden = !isGenre;
    UI.genreTrigger.setAttribute("aria-expanded", String(isGenre));
    if (isGenre || prev === "genre") {
      renderGenrePopover();
    }
    if (isGenre) {
      UI.genreFilterInput?.focus();
    }
  }
  if (UI.listPopover && UI.listTrigger) {
    const isList = next === "list";
    UI.listPopover.hidden = !isList;
    UI.listTrigger.setAttribute("aria-expanded", String(isList));
    if (isList || prev === "list") {
      renderListPopover();
    }
    if (isList) {
      UI.listFilterInput?.focus();
    }
  }
}

function renderGenrePopover() {
  if (!UI.genreOptionsList) return;
  const filterNorm = normalizeSearchText(UI.genreFilterInput?.value || "");
  if (UI.genreClearBtn) {
    UI.genreClearBtn.hidden = STATE.filters.genres.size === 0;
  }

  const counts = new Map();
  for (const g of STATE.filters.genres) {
    counts.set(g, 0);
  }
  for (const song of STATE.rankedSongs) {
    const tags = Array.isArray(song._genreTags)
      ? song._genreTags
      : splitSongGenres(song.genres);
    for (const g of tags) {
      counts.set(g, (counts.get(g) || 0) + 1);
    }
  }

  const entries = Array.from(counts.entries())
    .filter(([g]) => !filterNorm || normalizeSearchText(g).includes(filterNorm))
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));

  if (entries.length === 0) {
    UI.genreOptionsList.innerHTML =
      '<div class="popover-empty">No matching genres</div>';
    return;
  }

  const ordered = filterNorm
    ? entries
    : [
        ...entries.filter(([g]) => STATE.filters.genres.has(g)),
        ...entries.filter(([g]) => !STATE.filters.genres.has(g)),
      ];

  UI.genreOptionsList.innerHTML = ordered
    .map(([g, cnt]) => {
      const selected = STATE.filters.genres.has(g);
      return `
        <button
          type="button"
          class="popover-option${selected ? " is-selected" : ""}"
          data-action="toggle-genre"
          data-genre="${escapeHtml(g)}"
          aria-pressed="${selected}"
        >
          <span class="popover-opt-left">
            <span class="popover-check"><svg aria-hidden="true"><use href="#icon-check"></use></svg></span>
            <span class="popover-opt-name">${escapeHtml(g)}</span>
          </span>
          <span class="popover-opt-count">${cnt}</span>
        </button>
      `;
    })
    .join("");
}

function renderListPopover() {
  if (!UI.listOptionsList || !APP_DATA?.config?.sources) return;
  const filterNorm = normalizeSearchText(UI.listFilterInput?.value || "");
  if (UI.listClearBtn) {
    UI.listClearBtn.hidden = STATE.filters.lists.size === 0;
  }

  const rankedCounts = new Map();
  for (const song of STATE.rankedSongs) {
    for (const cit of song.sources || []) {
      rankedCounts.set(cit.name, (rankedCounts.get(cit.name) || 0) + 1);
    }
  }

  const sources = APP_DATA.config.sources;
  const clustersMeta = APP_DATA.config.clusters || {};
  const renderOption = (key) => {
    const cfg = sources[key];
    if (!cfg) return "";
    const selected = STATE.filters.lists.has(key);
    const shortName = cfg.card_name || key;
    const fullName = cfg.full_name || shortName;
    const tooltip =
      fullName !== shortName ? `${shortName} (${fullName})` : shortName;
    const cnt = rankedCounts.get(key) ?? 0;
    return `
      <button
        type="button"
        class="popover-option${selected ? " is-selected" : ""}"
        data-action="toggle-list"
        data-list="${escapeHtml(key)}"
        aria-pressed="${selected}"
      >
        <span class="popover-opt-left">
          <span class="popover-check"><svg aria-hidden="true"><use href="#icon-check"></use></svg></span>
          <span class="popover-opt-name" title="${escapeHtml(tooltip)}">${escapeHtml(shortName)}</span>
        </span>
        <span class="popover-opt-count">${cnt}</span>
      </button>
    `;
  };

  const parts = [];
  if (!filterNorm && STATE.filters.lists.size > 0) {
    parts.push('<div class="popover-group-heading"><span>Selected</span></div>');
    for (const key of Array.from(STATE.filters.lists).sort((a, b) =>
      a.localeCompare(b),
    )) {
      parts.push(renderOption(key));
    }
  }

  const allClusters = [
    ...CLUSTER_ORDER,
    ...Object.keys(clustersMeta)
      .filter((c) => !CLUSTER_ORDER.includes(c))
      .sort(),
  ];

  for (const clusterKey of allClusters) {
    const clusterName = clustersMeta[clusterKey]?.name || clusterKey;
    const matchingKeys = Object.entries(sources)
      .filter(
        ([key, cfg]) =>
          cfg.cluster === clusterKey &&
          (Boolean(filterNorm) || !STATE.filters.lists.has(key)),
      )
      .filter(([key, cfg]) => {
        if (!filterNorm) return true;
        const hay = normalizeSearchText(
          `${key} ${cfg.card_name || ""} ${cfg.full_name || ""}`,
        );
        return hay.includes(filterNorm);
      })
      .map(([key]) => key)
      .sort((a, b) => a.localeCompare(b));

    if (matchingKeys.length === 0) continue;
    parts.push(`
      <div class="popover-group-heading">
        ${renderClusterIcon(clusterKey)}
        <span>${escapeHtml(clusterName)}</span>
      </div>
    `);
    for (const key of matchingKeys) {
      parts.push(renderOption(key));
    }
  }

  UI.listOptionsList.innerHTML = parts.length
    ? parts.join("")
    : '<div class="popover-empty">No matching publications</div>';
}

function renderFilterBarUI() {
  const trimmedQuery = STATE.filters.query.trim();
  const hasQuery = trimmedQuery.length > 0;
  const hasGenres = STATE.filters.genres.size > 0;
  const hasLists = STATE.filters.lists.size > 0;
  const anyViewFilter = hasQuery || hasGenres || hasLists;

  if (UI.filterDeck) {
    UI.filterDeck.hidden = !STATE.filterPanelOpen;
  }
  if (UI.toggleSearchBtn) {
    UI.toggleSearchBtn.setAttribute(
      "aria-expanded",
      String(STATE.filterPanelOpen),
    );
    UI.toggleSearchBtn.classList.toggle("is-filtered", anyViewFilter);
  }

  if (UI.searchBox) {
    UI.searchBox.classList.toggle("has-query", hasQuery);
  }
  if (UI.searchClearBtn) {
    UI.searchClearBtn.hidden = !hasQuery;
  }

  if (UI.genreTrigger && UI.genreBadge) {
    UI.genreTrigger.classList.toggle("is-filtered", hasGenres);
    UI.genreBadge.hidden = !hasGenres;
    UI.genreBadge.textContent = String(STATE.filters.genres.size);
  }

  if (UI.listTrigger && UI.listBadge) {
    UI.listTrigger.classList.toggle("is-filtered", hasLists);
    UI.listBadge.hidden = !hasLists;
    if (STATE.filters.lists.size === 1) {
      const onlyKey = Array.from(STATE.filters.lists)[0];
      UI.listBadge.textContent =
        APP_DATA?.config?.sources?.[onlyKey]?.card_name || onlyKey;
    } else {
      UI.listBadge.textContent = String(STATE.filters.lists.size);
    }
  }

  if (UI.activeFiltersRow) {
    UI.activeFiltersRow.hidden = !anyViewFilter;
  }
  if (anyViewFilter) {
    if (UI.filterResultCount) {
      UI.filterResultCount.innerHTML = `Showing <strong>${STATE.songs.length.toLocaleString("en-US")}</strong> of ${STATE.rankedSongs.length.toLocaleString("en-US")} songs`;
    }
    if (UI.activeChipsWrap) {
      const chips = [];
      if (hasQuery) {
        chips.push(
          `<button type="button" class="active-filter-chip" data-action="remove-query"><span><span class="chip-kind">Search:</span> “${escapeHtml(trimmedQuery)}”</span><span class="sr-only"> (remove filter)</span><svg aria-hidden="true"><use href="#icon-close"></use></svg></button>`,
        );
      }
      for (const g of STATE.filters.genres) {
        chips.push(
          `<button type="button" class="active-filter-chip" data-action="remove-genre" data-genre="${escapeHtml(g)}"><span><span class="chip-kind">Genre:</span> ${escapeHtml(g)}</span><span class="sr-only"> (remove filter)</span><svg aria-hidden="true"><use href="#icon-close"></use></svg></button>`,
        );
      }
      for (const l of STATE.filters.lists) {
        const label = APP_DATA?.config?.sources?.[l]?.card_name || l;
        chips.push(
          `<button type="button" class="active-filter-chip" data-action="remove-list" data-list="${escapeHtml(l)}"><span><span class="chip-kind">List:</span> ${escapeHtml(label)}</span><span class="sr-only"> (remove filter)</span><svg aria-hidden="true"><use href="#icon-close"></use></svg></button>`,
        );
      }
      UI.activeChipsWrap.innerHTML = chips.join(" ");
    }
  }

  if (STATE.openFilterPopover === "genre") renderGenrePopover();
  if (STATE.openFilterPopover === "list") renderListPopover();
  if (STATE.player.open && STATE.player.mode === "card") {
    syncInCardPlayerBounds();
  }
}

function clearAllViewFilters({ keepPanelOpen = true } = {}) {
  STATE.filters.query = "";
  STATE.filters.genres.clear();
  STATE.filters.lists.clear();
  if (UI.searchInput) UI.searchInput.value = "";
  STATE.displayLimit = INITIAL_DISPLAY_LIMIT;
  if (keepPanelOpen) STATE.filterPanelOpen = true;
  render();
  updateURL(STATE.config);
}

function renderEmptyFilterState() {
  if (STATE.rankedSongs.length > 0 && hasActiveViewFilters()) {
    if (UI.songList) {
      UI.songList.innerHTML = `
        <article class="state-card empty-filter-state">
          <svg aria-hidden="true"><use href="#icon-search"></use></svg>
          <h3>No songs match your search or filters</h3>
          <p>Try broadening your search terms or clearing selected filters.</p>
          <button type="button" data-action="clear-view-filters">
            Clear Search &amp; Filters
          </button>
        </article>
      `;
    }
    if (UI.loadMoreBtn) UI.loadMoreBtn.hidden = true;
    renderFilterBarUI();
    updateTuneIndicators();
    syncMiniPlayerWithRanking();
    return;
  }

  const minSources = STATE.config.ranking.min_sources;
  const disabledSources = Object.values(STATE.config.sources).filter(
    (s) => s.weight <= 0,
  ).length;

  const pills = [];
  if (minSources > 1) {
    pills.push(`<li><kbd>Minimum Source Count: ${minSources}</kbd></li>`);
  }
  if (disabledSources > 0) {
    pills.push(`<li><kbd>Muted Sources: ${disabledSources}</kbd></li>`);
  }

  if (UI.songList) {
    UI.songList.innerHTML = `
      <article class="state-card empty-filter-state">
        <svg aria-hidden="true"><use href="#icon-sliders"></use></svg>
        <h3>No songs match your current filters</h3>
        ${pills.length ? `<ul class="filter-pill-list">${pills.join("")}</ul>` : ""}
        <p>Try lowering Minimum Source Count or re-enabling muted sources.</p>
        <button type="button" data-action="open-tune-modal">
          <svg width="16" height="16" aria-hidden="true"><use href="#icon-sliders"></use></svg>
          Adjust Filters
        </button>
      </article>
    `;
  }
  if (UI.loadMoreBtn) UI.loadMoreBtn.hidden = true;
  renderFilterBarUI();
  updateTuneIndicators();
  syncMiniPlayerWithRanking();
}

function render() {
  if (!APP_DATA || !STATE.config) return;

  STATE.totalSongs = APP_DATA.songs.length;
  STATE.rankedSongs = RankingEngine.compute(APP_DATA.songs, STATE.config);
  STATE.songs = RankingEngine.filterRanked(STATE.rankedSongs, STATE.filters);
  const nextSongsSig = STATE.songs.map((s) => s.id).join("|");
  if (nextSongsSig !== STATE.lastDownloadSongsSig) {
    STATE.lastDownloadSongsSig = nextSongsSig;
    STATE.download.downloaded = false;
  }

  const counter = document.getElementById("eligible-songs-counter");
  if (counter) {
    counter.innerHTML = `Including <strong>${STATE.rankedSongs.length}</strong> of <strong>${STATE.totalSongs}</strong> songs`;
  }

  if (STATE.songs.length === 0) {
    renderEmptyFilterState();
    return;
  }

  renderFilterBarUI();

  const eagerPosterLimit = window.matchMedia?.("(min-width: 960px)")?.matches
    ? 5
    : 2;
  const visible = STATE.songs.slice(0, STATE.displayLimit);
  const nowMs = Date.now();

  UI.songList.innerHTML = visible
    .map((song, idx) => {
      const embedId =
        song.media?.youtube?.video_id || song.media?.youtube?.music_id || "";
      const safeEmbedId = isValidYouTubeId(embedId) ? embedId : "";

      const isPlayingCard =
        STATE.player.open && STATE.player.songId === song.id;
      const isActivelyPlaying = Boolean(
        isPlayingCard && STATE.player.isPlaying,
      );
      const videoTitle = `${song.name} by ${song.artist}`;
      const videoActionLabel = `${isActivelyPlaying ? "Pause" : "Play"}: ${videoTitle}`;
      const imgLoading = idx < eagerPosterLimit ? "eager" : "lazy";
      const imgFetchPriority = idx === 0 ? ' fetchpriority="high"' : "";
      const encodedVid = safeEmbedId ? encodeURIComponent(safeEmbedId) : "";
      const videoHtml = safeEmbedId
        ? `<button
             type="button"
             class="video-preview"
             data-action="toggle-card-video"
             data-videoid="${escapeHtml(safeEmbedId)}"
             data-video-title="${escapeHtml(videoTitle)}"
             aria-label="${escapeHtml(videoActionLabel)}"
             title="${escapeHtml(videoActionLabel)}"
           >
             <picture>
               <source type="image/webp" srcset="https://i.ytimg.com/vi_webp/${encodedVid}/hqdefault.webp" />
               <img
                 src="https://i.ytimg.com/vi/${encodedVid}/hqdefault.jpg"
                 alt=""
                 width="480"
                 height="360"
                 loading="${imgLoading}"${imgFetchPriority}
                 decoding="async"
                 referrerpolicy="origin"
               />
             </picture>
           </button>`
        : `<div class="video-placeholder" role="img" aria-label="No video preview available for ${escapeHtml(song.name)}">
             <svg aria-hidden="true"><use href="#icon-disc"></use></svg>
             <span>Preview unavailable</span>
           </div>`;

      const sourcesHtml = (song.sources || [])
        .map((cit) => formatCardCitation(cit, idx))
        .filter(Boolean)
        .join(" ");

      const hasArtistBoost =
        typeof song.artistBoost === "number" && song.artistBoost > 0;
      const boostSiblingCount = Array.isArray(song.artistBoostDetails)
        ? song.artistBoostDetails.length
        : 0;
      const acclaimTooltip = hasArtistBoost
        ? boostSiblingCount > 0
          ? `Boosted +${song.artistBoost.toFixed(4)} from ${boostSiblingCount} other cited ${boostSiblingCount === 1 ? "song" : "songs"}`
          : `Boosted +${song.artistBoost.toFixed(4)} from artist's other cited songs`
        : "";
      const acclaimBadgeHtml = hasArtistBoost
        ? ` <abbr class="acclaim-badge" tabindex="0" data-tooltip="${escapeHtml(acclaimTooltip)}">+Acclaim</abbr>`
        : "";

      const genresHtml = song.genres
        ? `<p class="song-genres">${escapeHtml(song.genres)}</p>`
        : "";

      const linksHtml = buildListenLinksHtml(song.media);
      const isHashTarget =
        STATE.highlightedSongId === song.id &&
        nowMs < (STATE.highlightedSongUntil || 0);
      const cardClass = `song-card${isPlayingCard ? " is-playing" : ""}${isHashTarget ? " is-hash-target" : ""}`;
      const playbackAttr = isPlayingCard
        ? ` data-playback="${isActivelyPlaying ? "playing" : "paused"}"`
        : "";

      return `
        <article class="${cardClass}" data-song-id="${escapeHtml(song.id)}"${playbackAttr}>
          <div class="song-card-layout">
            <aside class="rank-display" aria-label="Rank ${song.rank}">${song.rank}</aside>
            <figure class="video-figure">${videoHtml}</figure>
            <div class="song-info">
              <header>
                <hgroup>
                  <h3>${escapeHtml(song.name)}</h3>
                  <h4>${escapeHtml(song.artist)}${acclaimBadgeHtml}</h4>
                  ${genresHtml}
                </hgroup>
                <button
                  type="button"
                  class="stats-btn"
                  data-action="show-stats"
                  data-index="${idx}"
                  aria-label="View ranking details for ${escapeHtml(song.name)}"
                  title="Ranking details"
                >
                  <svg aria-hidden="true"><use href="#icon-info"></use></svg>
                </button>
              </header>
              <div
                class="song-sources"
                data-sources
                role="group"
                aria-label="Cited critic lists"
              >${sourcesHtml}</div>
              ${linksHtml}
            </div>
          </div>
        </article>
      `;
    })
    .join("");

  updateLoadMoreButton();
  updateTuneIndicators();
  syncMiniPlayerWithRanking();
}

function wireEvents() {
  if (UI.loadMoreBtn) {
    UI.loadMoreBtn.addEventListener("click", () => {
      STATE.displayLimit = getNextDisplayLimit(
        STATE.displayLimit,
        STATE.songs.length,
      );
      updateURL(STATE.config);
      render();
    });
  }

  if (UI.toggleSearchBtn) {
    UI.toggleSearchBtn.addEventListener("click", () => {
      closeHamburgerMenu();
      closeHeaderYearMenu();
      if (STATE.activeView === "year-data") {
        saveHistoryScrollPosition();
        STATE.filterPanelOpen = true;
        setViewMode("ranking", { pushHistory: true, scrollY: 0 });
      } else {
        STATE.filterPanelOpen = !STATE.filterPanelOpen;
        if (!STATE.filterPanelOpen) {
          closeFilterPopover();
        }
      }
      renderFilterBarUI();
      if (
        STATE.filterPanelOpen &&
        window.matchMedia?.("(hover: hover) and (pointer: fine)")?.matches
      ) {
        UI.searchInput?.focus();
      }
    });
  }

  UI.searchInput?.addEventListener("input", () => {
    STATE.filters.query = UI.searchInput.value;
    STATE.displayLimit = INITIAL_DISPLAY_LIMIT;
    render();
    debouncedUpdateURL();
  });

  UI.searchClearBtn?.addEventListener("click", () => {
    STATE.filters.query = "";
    if (UI.searchInput) {
      UI.searchInput.value = "";
      UI.searchInput.focus();
    }
    STATE.displayLimit = INITIAL_DISPLAY_LIMIT;
    render();
    updateURL(STATE.config);
  });

  UI.genreTrigger?.addEventListener("click", () => {
    closeHamburgerMenu();
    closeHeaderYearMenu();
    setFilterPopover("genre");
  });

  UI.listTrigger?.addEventListener("click", () => {
    closeHamburgerMenu();
    closeHeaderYearMenu();
    setFilterPopover("list");
  });

  UI.genreFilterInput?.addEventListener("input", renderGenrePopover);
  UI.listFilterInput?.addEventListener("input", renderListPopover);

  const bindPopoverFilterEscape = (inputEl, renderFn, triggerEl) => {
    inputEl?.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation();
      if (inputEl.value.length > 0) {
        inputEl.value = "";
        renderFn();
      } else {
        closeFilterPopover();
        triggerEl?.focus();
      }
    });
  };
  bindPopoverFilterEscape(
    UI.genreFilterInput,
    renderGenrePopover,
    UI.genreTrigger,
  );
  bindPopoverFilterEscape(
    UI.listFilterInput,
    renderListPopover,
    UI.listTrigger,
  );

  const bindFloatingFocusOut = (elements, isOpenFn, closeFn) => {
    const validEls = elements.filter(Boolean);
    const containsNode = (node) =>
      Boolean(node && validEls.some((el) => el.contains(node)));
    const handleFocusOut = (e) => {
      if (!isOpenFn()) return;
      if (e.relatedTarget && containsNode(e.relatedTarget)) return;
      requestAnimationFrame(() => {
        if (!isOpenFn()) return;
        const active = document.activeElement;
        if (
          active &&
          active !== document.body &&
          active !== document.documentElement &&
          !containsNode(active)
        ) {
          closeFn();
        }
      });
    };
    for (const el of validEls) {
      el.addEventListener("focusout", handleFocusOut);
    }
  };
  bindFloatingFocusOut(
    [UI.genreWrap],
    () => STATE.openFilterPopover === "genre",
    closeFilterPopover,
  );
  bindFloatingFocusOut(
    [UI.listWrap],
    () => STATE.openFilterPopover === "list",
    closeFilterPopover,
  );
  bindFloatingFocusOut(
    [UI.headerYearMenu, UI.yearPillBtn],
    () => Boolean(UI.headerYearMenu && !UI.headerYearMenu.hidden),
    closeHeaderYearMenu,
  );
  bindFloatingFocusOut(
    [UI.hamburgerMenu, UI.hamburgerBtn],
    () => Boolean(UI.hamburgerMenu && !UI.hamburgerMenu.hidden),
    closeHamburgerMenu,
  );

  UI.genreClearBtn?.addEventListener("click", () => {
    STATE.filters.genres.clear();
    STATE.displayLimit = INITIAL_DISPLAY_LIMIT;
    render();
    updateURL(STATE.config);
  });

  UI.listClearBtn?.addEventListener("click", () => {
    STATE.filters.lists.clear();
    STATE.displayLimit = INITIAL_DISPLAY_LIMIT;
    render();
    updateURL(STATE.config);
  });

  UI.clearAllFiltersBtn?.addEventListener("click", () => {
    clearAllViewFilters({ keepPanelOpen: true });
  });

  const mqCompactSearch = window.matchMedia?.("(max-width: 479.98px)");
  const syncSearchPlaceholder = () => {
    if (!UI.searchInput) return;
    UI.searchInput.placeholder = mqCompactSearch?.matches
      ? "Search…"
      : "Search songs or artists…";
  };
  syncSearchPlaceholder();
  mqCompactSearch?.addEventListener?.("change", syncSearchPlaceholder);

  if (UI.openTuneBtn) {
    UI.openTuneBtn.addEventListener("click", () => {
      closeHamburgerMenu();
      closeHeaderYearMenu();
      closeFilterPopover();
      setLiveBarOpen(false);
      renderSettingsUI();
      openModalDialog(UI.tuneModal, { returnFocusEl: UI.openTuneBtn });
    });
  }

  document
    .getElementById("reset-defaults")
    ?.addEventListener("click", resetAllToDefaults);

  // Minimize Tune modal -> dock into Live-Tune Bar
  document.addEventListener("click", (e) => {
    if (
      STATE.openFilterPopover &&
      !UI.genreWrap?.contains(e.target) &&
      !UI.listWrap?.contains(e.target)
    ) {
      closeFilterPopover();
    }

    const tooltipEl = e.target.closest("[data-tooltip]");
    if (!tooltipEl) {
      closeOpenTooltips();
    }

    if (e.target.closest("[data-action='minimize-tune']")) {
      if (UI.tuneModal) {
        UI.tuneModal._suppressReturnFocus = true;
        UI.tuneModal.addEventListener(
          "close",
          () => {
            if (STATE.liveBarOpen && !UI.liveBar?.hidden) {
              UI.liveSlider?.focus({ preventScroll: true });
            }
          },
          { once: true },
        );
        UI.tuneModal.close();
      }
      setLiveBarOpen(true);
      UI.liveSlider?.focus({ preventScroll: true });
    }

    const closeBtn = e.target.closest(".close-modal");
    if (closeBtn) {
      closeBtn.closest("dialog")?.close();
    }

    if (e.target.closest("[data-action='refresh-page']")) {
      window.location.reload();
    }

    const openTuneTrigger = e.target.closest("[data-action='open-tune-modal']");
    if (openTuneTrigger) {
      setLiveBarOpen(false);
      renderSettingsUI();
      openModalDialog(UI.tuneModal, {
        returnFocusEl: openTuneTrigger.isConnected
          ? openTuneTrigger
          : UI.openTuneBtn,
      });
    }

    const copyBtn = e.target.closest("[data-action='copy-ranking-link']");
    if (copyBtn) {
      copyRankingLink(copyBtn);
      return;
    }

    const copySongBtn = e.target.closest("[data-action='copy-song-link']");
    if (copySongBtn) {
      copySongLink(copySongBtn);
      return;
    }

    if (e.target.closest("[data-action='reset-ranking']")) {
      clearCopyLinkFeedback();
      resetAllToDefaults();
      return;
    }

    if (e.target.closest("[data-action='clear-view-filters']")) {
      clearAllViewFilters({ keepPanelOpen: true });
    }

    const genreOpt = e.target.closest("[data-action='toggle-genre']");
    if (genreOpt) {
      const g = genreOpt.dataset.genre;
      if (g) {
        const hadFocus = document.activeElement === genreOpt;
        if (STATE.filters.genres.has(g)) STATE.filters.genres.delete(g);
        else STATE.filters.genres.add(g);
        STATE.displayLimit = INITIAL_DISPLAY_LIMIT;
        render();
        updateURL(STATE.config);
        if (hadFocus && UI.genreOptionsList) {
          UI.genreOptionsList
            .querySelector(
              `[data-action="toggle-genre"][data-genre="${CSS.escape(g)}"]`,
            )
            ?.focus({ preventScroll: true });
        }
      }
      return;
    }

    const listOpt = e.target.closest("[data-action='toggle-list']");
    if (listOpt) {
      const src = listOpt.dataset.list;
      if (src) {
        const hadFocus = document.activeElement === listOpt;
        if (STATE.filters.lists.has(src)) STATE.filters.lists.delete(src);
        else STATE.filters.lists.add(src);
        STATE.displayLimit = INITIAL_DISPLAY_LIMIT;
        render();
        updateURL(STATE.config);
        if (hadFocus && UI.listOptionsList) {
          UI.listOptionsList
            .querySelector(
              `[data-action="toggle-list"][data-list="${CSS.escape(src)}"]`,
            )
            ?.focus({ preventScroll: true });
        }
      }
      return;
    }

    if (e.target.closest("[data-action='remove-query']")) {
      STATE.filters.query = "";
      if (UI.searchInput) UI.searchInput.value = "";
      STATE.displayLimit = INITIAL_DISPLAY_LIMIT;
      render();
      updateURL(STATE.config);
      return;
    }

    const rmGenre = e.target.closest("[data-action='remove-genre']");
    if (rmGenre) {
      STATE.filters.genres.delete(rmGenre.dataset.genre);
      STATE.displayLimit = INITIAL_DISPLAY_LIMIT;
      render();
      updateURL(STATE.config);
      return;
    }

    const rmList = e.target.closest("[data-action='remove-list']");
    if (rmList) {
      STATE.filters.lists.delete(rmList.dataset.list);
      STATE.displayLimit = INITIAL_DISPLAY_LIMIT;
      render();
      updateURL(STATE.config);
      return;
    }

    const bttTrigger = e.target.closest(".btt-trigger");
    if (bttTrigger) {
      const dialogArticle = bttTrigger.closest("dialog > article");
      const scrollTarget = dialogArticle || window;
      const prefersReduced =
        window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
      scrollTarget.scrollTo({
        top: 0,
        behavior: prefersReduced ? "instant" : "smooth",
      });
    }

    if (tooltipEl) {
      tooltipEl.removeAttribute("data-tooltip-dismissed");
      syncDynamicTooltipPlacement(tooltipEl);
      const wasOpen = tooltipEl.getAttribute("data-tooltip-open") === "true";
      closeOpenTooltips(tooltipEl);
      if (wasOpen) {
        tooltipEl.removeAttribute("data-tooltip-open");
        if (document.activeElement === tooltipEl) {
          tooltipEl.setAttribute("data-tooltip-dismissed", "true");
        }
      } else {
        tooltipEl.setAttribute("data-tooltip-open", "true");
      }
    }
  });

  document.addEventListener("pointerover", (e) => {
    const dismissedTip = e.target.closest?.(
      "[data-tooltip][data-tooltip-dismissed]",
    );
    if (dismissedTip) dismissedTip.removeAttribute("data-tooltip-dismissed");
    const badge = e.target.closest?.(".acclaim-badge[data-tooltip]");
    if (badge) syncDynamicTooltipPlacement(badge);
  });

  document.addEventListener("focusin", (e) => {
    const badge = e.target.closest?.(".acclaim-badge[data-tooltip]");
    if (badge) syncDynamicTooltipPlacement(badge);
  });

  document.addEventListener("focusout", (e) => {
    const dismissedTip = e.target.closest?.(
      "[data-tooltip][data-tooltip-dismissed]",
    );
    if (dismissedTip) dismissedTip.removeAttribute("data-tooltip-dismissed");
  });

  // Close <dialog> on backdrop click, intercept Escape when a tooltip is open, & restore focus on close
  document.querySelectorAll("dialog").forEach((dlg) => {
    dlg.addEventListener("click", (e) => {
      if (e.target === dlg) dlg.close();
    });
    dlg.addEventListener("cancel", (e) => {
      if (dlg._suppressNextCancel || dismissActiveDialogTooltips(dlg)) {
        dlg._suppressNextCancel = false;
        e.preventDefault();
      }
    });
    dlg.addEventListener("close", () => {
      closeOpenTooltips();
      dlg
        .querySelectorAll("[data-tooltip-dismissed]")
        .forEach((el) => el.removeAttribute("data-tooltip-dismissed"));
      if (dlg === UI.reviewsModal) {
        STATE.openReviewsSongId = null;
        STATE.openReviewsTargetSource = null;
      } else if (dlg === UI.statsModal) {
        STATE.openStatsSongId = null;
        clearCopySongLinkFeedback();
      }
      const returnEl = dlg._returnFocusEl;
      const suppress = dlg._suppressReturnFocus;
      dlg._returnFocusEl = null;
      dlg._suppressReturnFocus = false;
      if (
        !suppress &&
        returnEl &&
        returnEl.isConnected &&
        typeof returnEl.focus === "function" &&
        returnEl.getClientRects().length > 0 &&
        (document.activeElement === document.body ||
          document.activeElement === document.documentElement ||
          dlg.contains(document.activeElement))
      ) {
        returnEl.focus({ preventScroll: true });
      }
    });
  });

  wireTuneAndModalEvents();

  // Hamburger menu Theme selector (Auto / Light / Dark)
  UI.hamburgerMenu?.addEventListener("click", (e) => {
    const themeBtn = e.target.closest("[data-action='set-theme']");
    if (!themeBtn) return;
    applyThemeMode(themeBtn.dataset.theme, { persist: true });
  });

  UI.hamburgerMenu?.addEventListener("keydown", (e) => {
    const themeBtn = e.target.closest("[data-action='set-theme']");
    if (!themeBtn) return;
    const currentIdx = THEME_MODES.indexOf(themeBtn.dataset.theme);
    if (currentIdx === -1) return;

    let nextIdx = -1;
    if (e.key === "ArrowRight" || e.key === "ArrowDown") {
      nextIdx = (currentIdx + 1) % THEME_MODES.length;
    } else if (e.key === "ArrowLeft" || e.key === "ArrowUp") {
      nextIdx = (currentIdx - 1 + THEME_MODES.length) % THEME_MODES.length;
    } else if (e.key === "Home") {
      nextIdx = 0;
    } else if (e.key === "End") {
      nextIdx = THEME_MODES.length - 1;
    }
    if (nextIdx !== -1) {
      e.preventDefault();
      const nextMode = THEME_MODES[nextIdx];
      applyThemeMode(nextMode, { persist: true });
      UI.hamburgerMenu
        ?.querySelector(`[data-action='set-theme'][data-theme='${nextMode}']`)
        ?.focus();
    }
  });

  const lightMediaQuery = window.matchMedia?.("(prefers-color-scheme: light)");
  lightMediaQuery?.addEventListener?.("change", () => {
    if (STATE.themeMode === "auto") {
      applyThemeMode("auto", { persist: false });
    }
  });

  wirePlayerEvents();

  for (const evtName of ["pointerdown", "pointerover"]) {
    UI.songList?.addEventListener(
      evtName,
      (e) => {
        if (e.target.closest?.("button.video-preview")) {
          warmYouTubePlayerConnections();
        }
      },
      { passive: true },
    );
  }

  UI.songList?.addEventListener(
    "load",
    (e) => {
      const img = e.target;
      if (
        img?.tagName === "IMG" &&
        img.naturalWidth === 120 &&
        img.naturalHeight === 90 &&
        img.parentElement?.tagName === "PICTURE"
      ) {
        img.parentElement
          .querySelector('source[type="image/webp"]')
          ?.remove();
      }
    },
    true,
  );

  // Song card actions (video preview -> Mini-Player, stats, & reviews)
  UI.songList?.addEventListener("click", (e) => {
    const actionEl = e.target.closest("[data-action]");
    if (!actionEl) return;

    if (actionEl.dataset.action === "toggle-card-video") {
      e.preventDefault();
      const cardEl = actionEl.closest("article.song-card");
      const songId = cardEl?.dataset?.songId;
      if (!songId) return;
      const targetSong = STATE.songs.find((s) => s.id === songId);
      if (!targetSong || getSongYouTubeCandidates(targetSong).length === 0) {
        return;
      }
      closeHeaderYearMenu();
      closeHamburgerMenu();
      closeFilterPopover();
      if (STATE.player.open && STATE.player.songId === targetSong.id) {
        if (STATE.player.mode === "docked") {
          if (!STATE.player.isPlaying) {
            toggleMiniPlayerPlayPause();
          }
          scrollToMiniPlayerCard();
        } else {
          toggleMiniPlayerPlayPause();
        }
        return;
      }
      if (!STATE.player.open) {
        STATE.player.failedSongIds.clear();
      } else {
        STATE.player.failedSongIds.delete(targetSong.id);
      }
      STATE.player.consecutiveErrors = 0;
      loadMiniPlayerSong(targetSong, { candidateIdx: 0, preferCard: true });
      return;
    }

    const idx = parseInt(actionEl.dataset.index, 10);
    if (!Number.isFinite(idx)) return;

    if (actionEl.dataset.action === "show-stats") {
      e.preventDefault();
      showStats(idx);
    } else if (actionEl.dataset.action === "show-reviews") {
      e.preventDefault();
      const pillEl = actionEl.classList.contains("source-pill")
        ? actionEl
        : e.target.closest(".source-pill");
      showReviews(idx, pillEl ? pillEl.dataset.source : null);
    }
  });

  // Header year-pill switcher
  if (UI.yearPillBtn && UI.headerYearMenu) {
    UI.yearPillBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      if (UI.yearPillBtn.disabled || !UI.headerYearMenu.children.length) return;
      closeHamburgerMenu();
      closeFilterPopover();
      closeOpenTooltips();
      const willOpen = UI.headerYearMenu.hidden;
      UI.headerYearMenu.hidden = !willOpen;
      UI.yearPillBtn.setAttribute("aria-expanded", String(willOpen));
    });

    document.addEventListener("click", (e) => {
      if (
        !UI.headerYearMenu.hidden &&
        !UI.headerYearMenu.contains(e.target) &&
        !UI.yearPillBtn.contains(e.target)
      ) {
        closeHeaderYearMenu();
      }
    });

    document.addEventListener("keydown", (e) => {
      if (UI.headerYearMenu.hidden) return;
      if (e.key === "Escape") {
        closeHeaderYearMenu();
        UI.yearPillBtn.focus();
      } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        const opts = Array.from(
          UI.headerYearMenu.querySelectorAll("a.header-year-option"),
        );
        if (!opts.length) return;
        e.preventDefault();
        const curIdx = opts.indexOf(document.activeElement);
        const nextIdx =
          e.key === "ArrowDown"
            ? (curIdx + 1) % opts.length
            : (curIdx - 1 + opts.length) % opts.length;
        opts[nextIdx].focus();
      }
    });
  }

  // Hamburger menu
  if (UI.hamburgerBtn && UI.hamburgerMenu) {
    UI.hamburgerBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      closeHeaderYearMenu();
      closeFilterPopover();
      closeOpenTooltips();
      const willOpen = UI.hamburgerMenu.hidden;
      UI.hamburgerMenu.hidden = !willOpen;
      UI.hamburgerBtn.setAttribute("aria-expanded", String(willOpen));
    });

    document.addEventListener("click", (e) => {
      if (
        !UI.hamburgerMenu.hidden &&
        !UI.hamburgerMenu.contains(e.target) &&
        !UI.hamburgerBtn.contains(e.target)
      ) {
        closeHamburgerMenu();
      }
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !UI.hamburgerMenu.hidden) {
        closeHamburgerMenu();
        UI.hamburgerBtn.focus();
      }
    });
  }

  document
    .getElementById("open-youtube-menu")
    ?.addEventListener("click", (e) => {
      e.preventDefault();
      closeHamburgerMenu();
      UI.hamburgerBtn?.focus({ preventScroll: true });
      renderYouTubeUI();
      openModalDialog(UI.youtubeModal, { returnFocusEl: UI.hamburgerBtn });
    });

  document
    .getElementById("open-download-menu")
    ?.addEventListener("click", (e) => {
      e.preventDefault();
      closeHamburgerMenu();
      UI.hamburgerBtn?.focus({ preventScroll: true });
      STATE.download.downloaded = false;
      STATE.download.selectAll = false;
      renderDownloadUI(100, false);
      openModalDialog(UI.downloadModal, { returnFocusEl: UI.hamburgerBtn });
    });

  document
    .getElementById("open-year-data-menu")
    ?.addEventListener("click", (e) => {
      if (
        e.button !== 0 ||
        e.metaKey ||
        e.ctrlKey ||
        e.shiftKey ||
        e.altKey
      ) {
        return;
      }
      e.preventDefault();
      closeHamburgerMenu();
      if (STATE.activeView === "year-data") {
        window.scrollTo({ top: 0, behavior: "instant" });
        return;
      }
      saveHistoryScrollPosition();
      setViewMode("year-data", { pushHistory: true, scrollY: 0 });
    });

  const handleBackToRanking = (e) => {
    if (STATE.activeView !== "year-data") return;
    if (
      e.type === "click" &&
      (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey)
    ) {
      return;
    }
    e.preventDefault();
    closeHamburgerMenu();
    closeHeaderYearMenu();
    saveHistoryScrollPosition();
    if (
      STATE.lastRankingDisplayLimit > STATE.displayLimit &&
      APP_DATA
    ) {
      STATE.displayLimit = STATE.lastRankingDisplayLimit;
      render();
    }
    setViewMode("ranking", {
      pushHistory: true,
      scrollY: STATE.lastRankingScrollY || 0,
    });
  };

  UI.viewRankingBtn?.addEventListener("click", handleBackToRanking);
  UI.siteTitle?.addEventListener("click", handleBackToRanking);
  UI.brandMark?.addEventListener("click", handleBackToRanking);

  UI.yearDataView?.addEventListener("click", (e) => {
    const actionEl = e.target.closest("[data-action]");
    if (actionEl) {
      e.preventDefault();
      handleYearDataModalAction(actionEl);
    }
  });

  window.addEventListener("popstate", (e) => {
    if (!APP_DATA) return;
    debouncedUpdateURL.cancel();
    const wasRanking = STATE.activeView === "ranking";
    const prevRankingScrollY = window.scrollY;
    const prevRankingDisplayLimit = STATE.displayLimit;
    STATE.config = syncStateFromURL(APP_DATA.config, APP_DATA.songs.length);
    render();
    const restoredScrollY =
      typeof e.state?.scrollY === "number" ? e.state.scrollY : 0;
    if (isYearInDataPath()) {
      setViewMode("year-data", {
        pushHistory: false,
        scrollY: restoredScrollY,
      });
      if (wasRanking) {
        STATE.lastRankingScrollY = prevRankingScrollY;
        STATE.lastRankingDisplayLimit = prevRankingDisplayLimit;
      }
    } else {
      setViewMode("ranking", {
        pushHistory: false,
        scrollY: restoredScrollY,
      });
      if (parseSongIdFromHash()) {
        const hasSavedScroll = typeof e.state?.scrollY === "number";
        revealSongFromHash({
          isInitialLoad: true,
          scroll: !hasSavedScroll,
        });
      } else {
        clearHashTargetHighlight();
      }
    }
    if (STATE.activeView === "year-data") {
      for (const dlg of [
        UI.reviewsModal,
        UI.statsModal,
        UI.tuneModal,
        UI.youtubeModal,
        UI.downloadModal,
      ]) {
        if (dlg?.open) {
          dlg._suppressReturnFocus = true;
          dlg.close();
        }
      }
    } else {
      if (UI.tuneModal?.open) renderSettingsUI();
      if (UI.youtubeModal?.open) renderYouTubeUI();
      if (UI.downloadModal?.open) renderDownloadUI();
      if (UI.reviewsModal?.open) {
        const revIdx = STATE.openReviewsSongId
          ? STATE.songs.findIndex((s) => s.id === STATE.openReviewsSongId)
          : -1;
        if (revIdx !== -1) {
          showReviews(revIdx, STATE.openReviewsTargetSource);
        } else {
          UI.reviewsModal.close();
        }
      }
      if (UI.statsModal?.open) {
        const statsIdx = STATE.openStatsSongId
          ? STATE.songs.findIndex((s) => s.id === STATE.openStatsSongId)
          : -1;
        if (statsIdx !== -1) {
          showStats(statsIdx);
        } else {
          UI.statsModal.close();
        }
      }
    }
  });

  window.addEventListener("hashchange", () => {
    if (!APP_DATA) return;
    revealSongFromHash({ isInitialLoad: false, scroll: true });
  });

  window.addEventListener(
    "scroll",
    () => {
      if (
        !STATE.hashAnchorReady ||
        typeof STATE.hashAnchorScrollY !== "number" ||
        STATE.activeView !== "ranking" ||
        !window.location.hash
      ) {
        return;
      }
      if (
        Math.abs(window.scrollY - STATE.hashAnchorScrollY) >
        HASH_SCROLL_CLEAR_PX
      ) {
        disarmHashClearOnScrollAway();
        clearHashTargetHighlight();
        try {
          window.history.replaceState(
            window.history.state && typeof window.history.state === "object"
              ? window.history.state
              : { scrollY: window.scrollY },
            "",
            `${window.location.pathname}${window.location.search}`,
          );
        } catch {
          // Ignore history errors on local file:// URLs.
        }
      }
    },
    { passive: true },
  );

  document
    .getElementById("open-about-menu")
    ?.addEventListener("click", (e) => {
      e.preventDefault();
      closeHamburgerMenu();
      UI.hamburgerBtn?.focus({ preventScroll: true });
      openModalDialog(UI.aboutModal, { returnFocusEl: UI.hamburgerBtn });
    });

  document
    .getElementById("about-year-data-link")
    ?.addEventListener("click", (e) => {
      if (
        e.button !== 0 ||
        e.metaKey ||
        e.ctrlKey ||
        e.shiftKey ||
        e.altKey
      ) {
        return;
      }
      e.preventDefault();
      if (UI.aboutModal) {
        UI.aboutModal._suppressReturnFocus = true;
        UI.aboutModal.close();
      }
      if (STATE.activeView === "year-data") {
        window.scrollTo({ top: 0, behavior: "instant" });
        return;
      }
      saveHistoryScrollPosition();
      setViewMode("year-data", { pushHistory: true, scrollY: 0 });
    });

  // Floating Back to Top visibility & responsive player state/text-fade recalculation
  window.addEventListener(
    "resize",
    () => {
      syncScrollbarCompensation();
      handlePlayerViewportChange();
    },
    { passive: true },
  );

  window.addEventListener(
    "scroll",
    () => {
      UI.fixedBtt?.classList.toggle("visible", window.scrollY > 800);
      schedulePlayerScrollSync();
    },
    { passive: true },
  );
}

// Intercept Escape inside open <dialog> when a [data-tooltip] is visible
document.addEventListener(
  "keydown",
  (e) => {
    if (e.key !== "Escape") return;
    const openDlg = document.querySelector("dialog[open]");
    if (openDlg && dismissActiveDialogTooltips(openDlg)) {
      openDlg._suppressNextCancel = true;
      queueMicrotask(() => {
        openDlg._suppressNextCancel = false;
      });
      e.preventDefault();
      e.stopPropagation();
    }
  },
  true,
);

// Dismiss open tooltips or filter popovers on Escape; `/` opens search
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    if (STATE.openFilterPopover) {
      const trigger =
        STATE.openFilterPopover === "genre" ? UI.genreTrigger : UI.listTrigger;
      closeFilterPopover();
      trigger?.focus();
    } else if (
      STATE.player.open &&
      STATE.player.mode === "landscape" &&
      !document.querySelector("dialog[open]") &&
      (UI.hamburgerMenu?.hidden ?? true) &&
      (UI.headerYearMenu?.hidden ?? true)
    ) {
      setLandscapeTheaterMinimized(true);
    }
    closeOpenTooltips();
    if (document.activeElement?.matches?.("[data-tooltip]")) {
      document.activeElement.setAttribute("data-tooltip-dismissed", "true");
    }
  } else if (
    e.key === "/" &&
    !e.metaKey &&
    !e.ctrlKey &&
    !e.altKey &&
    !document.querySelector("dialog[open]")
  ) {
    const tag = (document.activeElement?.tagName || "").toLowerCase();
    if (
      tag !== "input" &&
      tag !== "textarea" &&
      !document.activeElement?.isContentEditable
    ) {
      e.preventDefault();
      closeHamburgerMenu();
      closeHeaderYearMenu();
      closeFilterPopover();
      if (STATE.activeView === "year-data") {
        saveHistoryScrollPosition();
        STATE.filterPanelOpen = true;
        setViewMode("ranking", { pushHistory: true, scrollY: 0 });
        renderFilterBarUI();
      } else if (!STATE.filterPanelOpen) {
        STATE.filterPanelOpen = true;
        renderFilterBarUI();
      }
      UI.searchInput?.focus();
    }
  }
});

async function init() {
  initThemeMode();
  if ("scrollRestoration" in window.history) {
    window.history.scrollRestoration = "manual";
  }
  const initialIsYearData = isYearInDataPath();
  if (initialIsYearData) {
    STATE.activeView = "year-data";
    if (UI.rankingView) UI.rankingView.hidden = true;
    if (UI.yearDataView) UI.yearDataView.hidden = false;
    document.body.classList.add("view-year-data");
    document.querySelectorAll(".nav-item-ranking-only").forEach((li) => {
      li.hidden = true;
    });
    document.querySelectorAll(".nav-item-year-data-only").forEach((li) => {
      li.hidden = false;
    });
  }

  const payloadPromise = fetchYearPayload();
  wireEvents();

  try {
    setAppData(await payloadPromise);
  } catch (err) {
    console.error("Failed to load song payload:", err);
    renderErrorState(
      "Unable to load song data",
      "Please refresh the page or try again shortly.",
    );
    return;
  }

  const year = APP_DATA.year || 2026;
  const yearDataHref = `/${encodeURIComponent(year)}/year-in-data/`;
  document
    .getElementById("open-year-data-menu")
    ?.setAttribute("href", yearDataHref);
  document
    .getElementById("about-year-data-link")
    ?.setAttribute("href", yearDataHref);
  UI.viewRankingBtn?.setAttribute("href", `/${encodeURIComponent(year)}/`);
  syncDocumentMeta(STATE.activeView === "year-data");
  if (UI.siteTitle) UI.siteTitle.textContent = "The Stereo Record";
  document.querySelectorAll(".js-year-text").forEach((el) => {
    el.textContent = String(year);
  });

  const availableYears = STATE.availableYears || [];
  const yearSwitcher = document.getElementById("menu-year-switcher");
  const yearList = document.getElementById("menu-year-list");
  if (yearSwitcher && yearList) {
    if (availableYears.length >= 2) {
      yearList.innerHTML = availableYears
        .map((entry) => {
          const entryYear = Number(entry.year);
          const isCurrent = entryYear === Number(year);
          const label = escapeHtml(entry.label || String(entryYear));
          return `<a href="/${encodeURIComponent(entryYear)}/" class="menu-year-pill ${isCurrent ? "is-active" : ""}"${isCurrent ? ' aria-current="page"' : ""}>${label}</a>`;
        })
        .join("");
      yearSwitcher.hidden = false;
    } else {
      yearList.innerHTML = "";
      yearSwitcher.hidden = true;
    }
  }

  if (UI.yearPillBtn && UI.headerYearMenu) {
    if (availableYears.length >= 2) {
      UI.headerYearMenu.innerHTML = availableYears
        .map((entry) => {
          const entryYear = Number(entry.year);
          const isCurrent = entryYear === Number(year);
          const label = escapeHtml(entry.label || String(entryYear));
          return `<a href="/${encodeURIComponent(entryYear)}/" class="header-year-option ${isCurrent ? "is-active" : ""}"${isCurrent ? ' aria-current="page"' : ""}>${label}</a>`;
        })
        .join("");
      UI.yearPillBtn.disabled = false;
    } else {
      UI.headerYearMenu.innerHTML = "";
      closeHeaderYearMenu();
      UI.yearPillBtn.disabled = true;
    }
  }

  const editionNoteEl = document.getElementById("about-edition-note");
  if (editionNoteEl) {
    const noteText = APP_DATA.config?.edition_note;
    if (noteText) {
      editionNoteEl.textContent = noteText;
      editionNoteEl.hidden = false;
    } else {
      editionNoteEl.textContent = "";
      editionNoteEl.hidden = true;
    }
  }

  const totalSongsEl = document.getElementById("total-songs-count");
  if (totalSongsEl) totalSongsEl.textContent = String(APP_DATA.songs.length);

  const totalSourcesEl = document.getElementById("total-sources-count");
  if (totalSourcesEl) {
    totalSourcesEl.textContent = String(
      Object.keys(APP_DATA.config.sources).length,
    );
  }

  const maxRankedSlot = {};
  const canonicalGenreLookup = new Map();
  const songIdBySlug = new Map();
  const slugBySongId = new Map();
  for (const song of APP_DATA.songs || []) {
    song._genreTags = splitSongGenres(song.genres);
    song._normalizedHaystack = normalizeSearchText(
      `${song.name || ""} ${song.artist || ""} ${song.genres || ""}`,
    );
    const baseSlug = buildBaseSongPermalinkSlug(song);
    let slug = baseSlug;
    let suffix = 2;
    while (songIdBySlug.has(slug)) {
      slug = `${baseSlug}-${suffix++}`;
    }
    song._permalinkSlug = slug;
    songIdBySlug.set(slug, song.id);
    slugBySongId.set(song.id, slug);
    for (const g of song._genreTags) {
      const lower = g.toLowerCase();
      if (!canonicalGenreLookup.has(lower)) {
        canonicalGenreLookup.set(lower, g);
      }
    }
    for (const cit of song.sources || []) {
      if (
        !cit.uses_shadow_rank &&
        typeof cit.rank === "number" &&
        Number.isFinite(cit.rank)
      ) {
        const slot = Math.ceil(cit.rank);
        if (!maxRankedSlot[cit.name] || slot > maxRankedSlot[cit.name]) {
          maxRankedSlot[cit.name] = slot;
        }
      }
    }
  }
  STATE.maxRankedSlot = maxRankedSlot;
  STATE.canonicalGenreLookup = canonicalGenreLookup;
  STATE.songIdBySlug = songIdBySlug;
  STATE.slugBySongId = slugBySongId;

  STATE.config = syncStateFromURL(APP_DATA.config, APP_DATA.songs.length);
  populateSourcesTables();
  render();
  syncScrollbarCompensation();
  syncYearSwitcherHrefs(STATE.activeView === "year-data");
  ensureCrossYearSidecar(year);

  if (isYearInDataPath()) {
    await ensureCrossYearSidecar(year);
    if (isYearInDataPath()) {
      setViewMode("year-data", {
        pushHistory: false,
        scrollToTarget: false,
      });
    }
  } else {
    revealSongFromHash({ isInitialLoad: true, scroll: true });
  }
}

// Expose stable inspection & parity hooks on window for Playwright E2E/parity suites.
window.STATE = STATE;
Object.defineProperty(window, "APP_DATA", {
  get: () => APP_DATA,
  configurable: true,
});
window.RankingEngine = RankingEngine;
window.updateSetting = updateSetting;
window.advanceMiniPlayer = advanceMiniPlayer;
window.renderYearInDataModal = renderYearInDataModal;
window.renderYouTubeUI = renderYouTubeUI;
window.renderDownloadUI = renderDownloadUI;
window.downloadCSV = downloadCSV;
window.showReviews = showReviews;
window.showStats = showStats;

init();
