/**
 * Shared application state, cached DOM element references, and modal/tooltip DOM helpers.
 */

import {
  INITIAL_DISPLAY_LIMIT,
  clamp,
  computeRangePct,
} from "./utils.js";

export let APP_DATA = null;

export const STATE = {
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

export const UI = {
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

export function setAppData(data) {
  APP_DATA = data;
}

export function pointerRawCurveValue(sliderEl, clientX) {
  const rect = sliderEl.getBoundingClientRect();
  const rootPx =
    parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
  const thumbHalf = 0.425 * rootPx;
  const usable = Math.max(1, rect.width - thumbHalf * 2);
  return clamp(((clientX - rect.left - thumbHalf) / usable) * 100, 0, 100);
}

export function syncRangeFill(el) {
  if (!el) return;
  const pct = computeRangePct(el.value, el.min || 0, el.max || 100);
  el.style.setProperty("--range-pct", `${pct.toFixed(2)}%`);
}

export function hasActiveViewFilters(filters = STATE.filters) {
  if (!filters) return false;
  return (
    Boolean(String(filters.query || "").trim()) ||
    (filters.genres?.size || 0) > 0 ||
    (filters.lists?.size || 0) > 0
  );
}

export function closeOpenTooltips(except = null) {
  document.querySelectorAll("[data-tooltip-open='true']").forEach((el) => {
    if (el !== except) {
      el.removeAttribute("data-tooltip-open");
    }
  });
}

export function syncScrollbarCompensation() {
  if (document.querySelector("dialog[open]")) return;
  const sbw = Math.max(
    0,
    window.innerWidth - document.documentElement.clientWidth,
  );
  document.documentElement.style.setProperty("--scrollbar-comp", `${sbw}px`);
}

export function openModalDialog(dlg, { returnFocusEl = document.activeElement } = {}) {
  if (!dlg) return;
  if (!dlg.open) {
    syncScrollbarCompensation();
    dlg._returnFocusEl = returnFocusEl || null;
    dlg._suppressReturnFocus = false;
    dlg.showModal();
  }
}

export function syncDynamicTooltipPlacement(el) {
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

export async function writeTextToClipboard(text) {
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

export function closeHamburgerMenu() {
  if (UI.hamburgerMenu) UI.hamburgerMenu.hidden = true;
  if (UI.hamburgerBtn) UI.hamburgerBtn.setAttribute("aria-expanded", "false");
}

export function closeHeaderYearMenu() {
  if (UI.headerYearMenu) UI.headerYearMenu.hidden = true;
  if (UI.yearPillBtn) UI.yearPillBtn.setAttribute("aria-expanded", "false");
}

export function dismissActiveDialogTooltips(dlg) {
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
