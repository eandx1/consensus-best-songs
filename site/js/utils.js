/**
 * Pure constants and DOM-free formatting, normalization, and math helpers.
 */

export const CONFIG_BOUNDS = {
  ranking: {
    curve_position: { min: 0.0, max: 100.0, step: 1.0 },
    min_sources: { min: 1, max: 10, step: 1 },
  },
  source_weight: { min: 0.0, max: 1.5, step: 0.01 },
  shadow_rank: { min: 1.0, max: 100.0, step: 0.1 },
};

export const CONSENSUS_SNAP = 25;
export const CONVICTION_SNAP = 75;
export const ARTIST_BOOST_WEIGHT = 0.25;
export const ARTIST_BOOST_DECAY = 0.7;
export const CURVE_DETENTS = [CONSENSUS_SNAP, CONVICTION_SNAP];
export const DETENT_HOLD_RADIUS = 1.8;
export const DETENT_RAMP_RADIUS = 5.0;
export const INITIAL_DISPLAY_LIMIT = 25;
export const TOLERANCE = 1e-4;
export const ISRC_RE = /^[A-Z]{2}[A-Z0-9]{3}\d{7}$/i;
export const YT_NOCOOKIE_ORIGIN = "https://www.youtube-nocookie.com";

export function applyCurveDetent(rawPos) {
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

export const CLUSTER_ORDER = [
  "Critical Authority",
  "Tastemakers",
  "Specialists",
  "Mainstream",
];

export const THEME_STORAGE_KEY = "stereo-record-theme";
export const THEME_MODES = ["auto", "light", "dark"];
export const THEME_META_COLORS = {
  dark: "#0a0f17",
  light: "#f3f2ed",
};

export function clamp(val, min, max) {
  if (Number.isNaN(val)) return min;
  return Math.min(max, Math.max(min, val));
}

export function computeRangePct(val, min, max) {
  return clamp(((Number(val) - Number(min)) / (Number(max) - Number(min))) * 100, 0, 100);
}

export function jsRound(val) {
  return Math.floor(val + 0.5);
}

export function codepointCmp(a, b) {
  return a < b ? -1 : a > b ? 1 : 0;
}

export function normalizeSearchText(text) {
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

export function splitSongGenres(genresStr) {
  if (!genresStr || typeof genresStr !== "string") return [];
  return genresStr
    .split(" · ")
    .map((g) => g.trim())
    .filter(Boolean);
}

export function artistGroupKey(song) {
  const aid =
    typeof song?.artist_id === "string" ? song.artist_id.trim() : "";
  if (aid) return `id:${aid}`;
  return `name:${String(song?.artist || "").trim().toLowerCase()}`;
}

export function parseBoolQueryParam(rawVal) {
  if (typeof rawVal === "boolean") return rawVal;
  if (typeof rawVal === "number") return rawVal !== 0;
  if (typeof rawVal !== "string") return null;
  const norm = rawVal.trim().toLowerCase();
  if (norm === "1" || norm === "true") return true;
  if (norm === "0" || norm === "false") return false;
  return null;
}

export function compareSongItems(a, b, maxScore) {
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

export function debounce(fn, delayMs) {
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

export function isValidIsrc(id) {
  return typeof id === "string" && ISRC_RE.test(id);
}

export function escapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function safeExternalUrl(rawUrl) {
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

export function escapeCSVField(field) {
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

export function toSourceSlug(srcKey) {
  return String(srcKey)
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
}

export function hasShadowRank(srcCfg) {
  return (
    srcCfg !== null &&
    srcCfg !== undefined &&
    typeof srcCfg.shadow_rank === "number" &&
    !Number.isNaN(srcCfg.shadow_rank)
  );
}

export function formatCurveNumber(val) {
  const roundedInt = Math.round(val);
  if (Math.abs(val - roundedInt) < 1e-4) return String(roundedInt);
  return Number(val.toFixed(1)).toString();
}

export function formatRankValue(val) {
  const num = Number(val);
  if (!Number.isFinite(num)) return "";
  if (Number.isInteger(num)) return String(num);
  return String(Number(num.toFixed(4)));
}

export function cloneConfig(cfg) {
  return JSON.parse(JSON.stringify(cfg));
}

export const CLUSTER_ICON_IDS = {
  "Critical Authority": "icon-cat-authority",
  Tastemakers: "icon-cat-tastemakers",
  Mainstream: "icon-cat-mainstream",
  Specialists: "icon-cat-specialists",
};

export function getClusterIconId(clusterKey) {
  return CLUSTER_ICON_IDS[clusterKey] || "";
}

export function renderClusterIcon(clusterKey) {
  const iconId = getClusterIconId(clusterKey);
  if (!iconId) return "";
  return `<svg class="cat-icon" aria-hidden="true"><use href="#${iconId}"></use></svg>`;
}

export function renderGhostIcon() {
  return `<svg class="ghost-icon" aria-hidden="true"><use href="#icon-ghost"></use></svg>`;
}

export function fnv1a32Hex(str) {
  let h = 0x811c9dc5;
  const s = String(str || "");
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return (h >>> 0).toString(16).padStart(8, "0");
}

export function slugifyPermalinkPart(str, maxLen) {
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

export function buildBaseSongPermalinkSlug(song) {
  const artistPart = slugifyPermalinkPart(song?.artist, 32);
  const namePart = slugifyPermalinkPart(song?.name, 36);
  const joined = [artistPart, namePart].filter(Boolean).join("-");
  if (joined) return joined;
  const id = String(song?.id || "");
  return isValidIsrc(id) ? id.toLowerCase() : `s-${fnv1a32Hex(id)}`;
}

export function getNextDisplayLimit(currentLimit, totalSongs) {
  if (currentLimit < 100) return Math.min(100, totalSongs);
  if (currentLimit < 200) return Math.min(200, totalSongs);
  if (currentLimit < 500) return Math.min(500, totalSongs);
  return totalSongs;
}

export function isValidYouTubeId(id) {
  return typeof id === "string" && /^[A-Za-z0-9_-]{6,20}$/.test(id);
}

export function pickPrimaryArtistDisplayName(groupSongs) {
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
