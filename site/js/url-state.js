/**
 * Sparse URL query-string state sync, theme mode persistence, and #artist-song permalinks.
 */

import {
  CONFIG_BOUNDS,
  INITIAL_DISPLAY_LIMIT,
  THEME_META_COLORS,
  THEME_MODES,
  THEME_STORAGE_KEY,
  TOLERANCE,
  buildBaseSongPermalinkSlug,
  clamp,
  cloneConfig,
  codepointCmp,
  debounce,
  formatCurveNumber,
  hasShadowRank,
  parseBoolQueryParam,
  toSourceSlug,
} from "./utils.js";
import { RankingEngine } from "./ranking.js";
import { APP_DATA, STATE, UI, hasActiveViewFilters, writeTextToClipboard } from "./state.js";
import { renderSettingsUI } from "./modals.js";
import { setViewMode } from "./year-in-data.js";
import { render } from "../app.js";

export function isRankingCustomized(config = STATE.config) {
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

export function syncStateFromURL(defaultConfig, totalSongCount) {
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

export function detectSystemSkin() {
  return window.matchMedia?.("(prefers-color-scheme: light)")?.matches
    ? "light"
    : "dark";
}

export function resolveSkinForMode(mode = STATE.themeMode) {
  return mode === "light" || mode === "dark" ? mode : detectSystemSkin();
}

export function syncThemeControlsUI() {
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

export function applyThemeMode(mode, { persist = false } = {}) {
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

export function initThemeMode() {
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

export function saveHistoryScrollPosition() {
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

export function isYearInDataPath(pathname = window.location.pathname) {
  return /\/year-in-data(?:\/index\.html)?\/?$/.test(pathname || "");
}

export function getRankingPathname(pathname = window.location.pathname) {
  const withoutIndex = String(pathname || "/").replace(/\/index\.html$/i, "/");
  const stripped = withoutIndex.replace(/\/?year-in-data\/?$/, "");
  if (!stripped) return "/";
  return stripped.endsWith("/") ? stripped : `${stripped}/`;
}

export function getYearInDataPathname(year = APP_DATA?.year) {
  const pathMatch = window.location.pathname.match(/^\/(\d{4})(?:\/|$)/);
  const activeYear = pathMatch ? pathMatch[1] : String(year || 2026);
  return `/${encodeURIComponent(activeYear)}/year-in-data/`;
}

export function syncDocumentMeta(isYearDataOpen = STATE.activeView === "year-data") {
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

export function appendCustomTuningParams(params, config = STATE.config) {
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

export function getSongPermalinkSlug(songOrId) {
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

export function buildSongPermalinkPrefix(config = STATE.config) {
  const params = appendCustomTuningParams(new URLSearchParams(), config);
  const qs = params.toString();
  const basePath = getRankingPathname();
  return qs ? `${basePath}?${qs}` : basePath;
}

export function buildSongPermalinkHref(songOrId, config = STATE.config) {
  return `${buildSongPermalinkPrefix(config)}#${getSongPermalinkSlug(songOrId)}`;
}

export function updateURL(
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

export const debouncedUpdateURL = debounce(() => updateURL(STATE.config), 140);

let copyLinkFeedbackTimer = null;
let copySongLinkFeedbackTimer = null;
let hashHighlightTimer = null;
let hashAnchorSettleTimer = null;
export const HASH_SCROLL_CLEAR_PX = 120;

export function disarmHashClearOnScrollAway() {
  if (hashAnchorSettleTimer) {
    clearTimeout(hashAnchorSettleTimer);
    hashAnchorSettleTimer = null;
  }
  STATE.hashAnchorScrollY = null;
  STATE.hashAnchorReady = false;
}

export function armHashClearOnScrollAway({ smooth = false } = {}) {
  disarmHashClearOnScrollAway();
  const settleMs = smooth ? 650 : 120;
  hashAnchorSettleTimer = setTimeout(() => {
    hashAnchorSettleTimer = null;
    if (!parseSongIdFromHash()) return;
    STATE.hashAnchorScrollY = window.scrollY;
    STATE.hashAnchorReady = true;
  }, settleMs);
}

export function clearCopyLinkFeedback() {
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

export function clearCopySongLinkFeedback() {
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

export async function copyRankingLink(triggerBtn = null) {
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

export async function copySongLink(triggerBtn = null) {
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

export function clearHashTargetHighlight() {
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

export function highlightSongCard(songId, durationMs = 2400) {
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

export function parseSongIdFromHash(rawHash = window.location.hash) {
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

export function revealSongFromHash({ isInitialLoad = false, scroll = true } = {}) {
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

export function summarizeCustomRanking(config = STATE.config) {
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
