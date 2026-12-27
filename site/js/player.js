/**
 * Persistent YouTube video player (In-Card slot -> Auto-Docked Mini-Player -> Mobile Landscape Theater).
 */

import {
  YT_NOCOOKIE_ORIGIN,
  getNextDisplayLimit,
  isValidYouTubeId,
} from "./utils.js";
import { APP_DATA, STATE, UI, closeHamburgerMenu, closeHeaderYearMenu, hasActiveViewFilters } from "./state.js";
import { debouncedUpdateURL, saveHistoryScrollPosition, updateURL } from "./url-state.js";
import { setViewMode } from "./year-in-data.js";
import { closeFilterPopover, render } from "../app.js";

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

export function warmYouTubePlayerConnections() {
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

export function isDesktopMiniPlayerViewport() {
  return Boolean(window.matchMedia?.(DESKTOP_PLAYER_MQ)?.matches);
}

export function isMobileLandscapeViewport() {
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

export function syncInCardPlayerBounds(slotEl = getActiveCardVideoSlot()) {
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

export function syncPlayerDisplayMode() {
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

export function setLandscapeTheaterMinimized(minimized) {
  if (!STATE.player.open) return;
  STATE.player.landscapeDismissed = Boolean(minimized);
  syncPlayerDisplayMode();
}

export function getSongYouTubeCandidates(song) {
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

export function isSongPlayable(song) {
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

export function loadMiniPlayerSong(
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

export function stopMiniPlayer() {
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

export function toggleMiniPlayerPlayPause() {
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

export function advanceMiniPlayer(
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

export function scrollToMiniPlayerCard() {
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

export function syncMiniPlayerWithRanking() {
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

export function schedulePlayerScrollSync() {
  if (STATE.player.open && !playerScrollRaf) {
    playerScrollRaf = window.requestAnimationFrame(() => {
      playerScrollRaf = 0;
      syncPlayerDisplayMode();
    });
  }
}

export function handlePlayerViewportChange() {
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

export function wirePlayerEvents() {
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
