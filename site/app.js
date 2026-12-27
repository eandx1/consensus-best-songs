/**
 * The Stereo Record — Main ES Module Entry Point
 *
 * Coordinates year payload loading, song card & filter bar rendering,
 * global navigation/keyboard shortcuts, and sub-module initialization.
 */

import {
  CLUSTER_ORDER,
  INITIAL_DISPLAY_LIMIT,
  THEME_MODES,
  buildBaseSongPermalinkSlug,
  escapeHtml,
  formatRankValue,
  getNextDisplayLimit,
  isValidYouTubeId,
  normalizeSearchText,
  renderClusterIcon,
  safeExternalUrl,
  splitSongGenres,
} from "./js/utils.js";
import { RankingEngine } from "./js/ranking.js";
import {
  APP_DATA,
  STATE,
  UI,
  closeHamburgerMenu,
  closeHeaderYearMenu,
  closeOpenTooltips,
  dismissActiveDialogTooltips,
  hasActiveViewFilters,
  openModalDialog,
  setAppData,
  syncDynamicTooltipPlacement,
  syncScrollbarCompensation,
} from "./js/state.js";
import {
  HASH_SCROLL_CLEAR_PX,
  applyThemeMode,
  clearCopyLinkFeedback,
  clearCopySongLinkFeedback,
  clearHashTargetHighlight,
  copyRankingLink,
  copySongLink,
  debouncedUpdateURL,
  disarmHashClearOnScrollAway,
  initThemeMode,
  isYearInDataPath,
  parseSongIdFromHash,
  revealSongFromHash,
  saveHistoryScrollPosition,
  syncDocumentMeta,
  syncStateFromURL,
  updateURL,
} from "./js/url-state.js";
import {
  advanceMiniPlayer,
  getSongYouTubeCandidates,
  handlePlayerViewportChange,
  loadMiniPlayerSong,
  schedulePlayerScrollSync,
  scrollToMiniPlayerCard,
  setLandscapeTheaterMinimized,
  stopMiniPlayer,
  syncInCardPlayerBounds,
  syncMiniPlayerWithRanking,
  toggleMiniPlayerPlayPause,
  warmYouTubePlayerConnections,
  wirePlayerEvents,
} from "./js/player.js";
import {
  downloadCSV,
  populateSourcesTables,
  renderDownloadUI,
  renderSettingsUI,
  renderYouTubeUI,
  resetAllToDefaults,
  setLiveBarOpen,
  showReviews,
  showStats,
  updateSetting,
  updateTuneIndicators,
  wireTuneAndModalEvents,
} from "./js/modals.js";
import {
  ensureCrossYearSidecar,
  handleYearDataModalAction,
  renderYearInDataModal,
  setViewMode,
  syncYearSwitcherHrefs,
} from "./js/year-in-data.js";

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

export function closeFilterPopover() {
  setFilterPopover(null);
}

export function setFilterPopover(which) {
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

export function renderGenrePopover() {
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

export function renderListPopover() {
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

export function renderFilterBarUI() {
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

export function clearAllViewFilters({ keepPanelOpen = true } = {}) {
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

export function render() {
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
