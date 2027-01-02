/**
 * Personal Song Ranker — 3-Tab Listening Inbox, Compare Arena, & My Ranking UI
 */

// YouTube blocks major-label music video embeds on raw IP literal origins (`127.0.0.1`),
// requiring `localhost` or a domain name. Redirect transparently if opened via `127.0.0.1`.
if (window.location.hostname === "127.0.0.1") {
  const targetUrl = `${window.location.protocol}//localhost:${window.location.port}${window.location.pathname}${window.location.search}${window.location.hash}`;
  window.location.replace(targetUrl);
}

const SPRINT_LENGTH = 15;
const DEFAULT_CURVE = 25;
const BUCKET_LABELS = {
  soty: "SOTY",
  loved: "Loved",
  liked: "Liked",
  meh: "Meh",
  nope: "Nope",
};

const APP = {
  tab: "inbox",
  catalog: null,
  songsById: new Map(),
  inbox: {
    bucketFilter: "unheard",
    search: "",
    publications: new Set(),
    pubPopoverOpen: false,
    pubSearch: "",
    shuffleOrder: null,
    pendingBucketConfirm: null,
    curve: DEFAULT_CURVE,
    autoAdvance: true,
    selectedId: null,
    filteredIds: [],
  },
  compare: {
    includeLiked: false,
    target: "25",
    sprintCount: 0,
    sprintId: `sprint_${Date.now()}`,
    current: null,
    voting: false,
  },
  ranking: {
    includeLiked: false,
    data: null,
  },
  playerTimes: {
    "yt-inbox": 0,
    "yt-left": 0,
    "yt-right": 0,
  },
};

function escapeHtml(val) {
  if (val === null || val === undefined) return "";
  return String(val)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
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

function formatCitationLabel(cit) {
  const name = cit.card_name || cit.name || "";
  if (cit.badge_label) return `${name} ${cit.badge_label}`;
  if (cit.uses_shadow_rank) {
    return cit.shadow_rank
      ? `${name} ~${Math.round(Number(cit.shadow_rank))}`
      : `${name} (Unranked)`;
  }
  return cit.rank !== null && cit.rank !== undefined
    ? `${name} #${cit.rank}`
    : name;
}

function safeExternalUrl(raw) {
  if (!raw || typeof raw !== "string") return "";
  try {
    const parsed = new URL(raw.trim());
    if (parsed.protocol === "https:" || parsed.protocol === "http:") {
      return parsed.href;
    }
  } catch {
    return "";
  }
  return "";
}

function formatSeconds(sec) {
  if (sec === null || sec === undefined || sec === "") return "0:00";
  const total = Math.max(0, Math.floor(Number(sec) || 0));
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

let toastTimer = null;
function showToast(msg) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    el.hidden = true;
  }, 2200);
}

async function apiGet(url) {
  const resp = await fetch(url);
  const data = await resp.json();
  if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
  return data;
}

async function apiPost(url, body = {}) {
  const resp = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await resp.json();
  if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
  return data;
}

// ============================================================================
// YouTube IFrame Embed & postMessage Coordination (No External SDK Required)
// ============================================================================

function getYouTubeEmbedId(song) {
  const yt = song?.media?.youtube;
  const raw = yt?.video_id || yt?.music_id || "";
  return /^[A-Za-z0-9_-]{6,20}$/.test(raw) ? raw : "";
}

function buildPlayerHtml(song, frameId) {
  const vid = getYouTubeEmbedId(song);
  APP.playerTimes[frameId] = Number(song?.start_sec || 0);
  if (!vid) {
    return `
      <div class="player-frame-wrap">
        <div class="no-embed-box">
          <strong>No YouTube embed available</strong>
          <p style="margin: 0.35rem 0 0;">Use the external platform links to listen; voting and triage still work normally.</p>
        </div>
      </div>
    `;
  }

  const startParam =
    song.start_sec && Number(song.start_sec) > 0
      ? `&start=${Math.floor(Number(song.start_sec))}`
      : "";
  const origin = encodeURIComponent(window.location.origin);
  const src = `https://www.youtube.com/embed/${encodeURIComponent(vid)}?enablejsapi=1&controls=1&rel=0&origin=${origin}${startParam}`;
  const fallbackMusicId =
    song?.media?.youtube?.video_id &&
    song?.media?.youtube?.music_id &&
    song.media.youtube.music_id !== vid
      ? song.media.youtube.music_id
      : "";

  return `
    <div class="player-frame-wrap">
      <iframe
        id="${escapeHtml(frameId)}"
        src="${escapeHtml(src)}"
        ${fallbackMusicId ? `data-fallback-vid="${escapeHtml(fallbackMusicId)}"` : ""}
        title="${escapeHtml(song.artist)} — ${escapeHtml(song.name)}"
        allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
        allowfullscreen
      ></iframe>
    </div>
  `;
}

function registerYouTubeFrame(frameId) {
  const iframe = document.getElementById(frameId);
  if (!iframe) return;
  iframe.addEventListener("load", () => {
    try {
      iframe.contentWindow?.postMessage(
        JSON.stringify({ event: "listening", id: frameId }),
        "*",
      );
    } catch {
      // Ignore cross-origin frame errors in offline/stubbed test runs
    }
  });
}

function sendYouTubeCommand(frameId, func, args = []) {
  const iframe = document.getElementById(frameId);
  if (!iframe || !iframe.contentWindow) return;
  try {
    iframe.contentWindow.postMessage(
      JSON.stringify({ event: "command", func, args }),
      "*",
    );
  } catch {
    // Ignore when offline
  }
}

window.addEventListener("message", (event) => {
  if (typeof event.data !== "string") return;
  if (!event.origin.includes("youtube.com")) return;
  try {
    const msg = JSON.parse(event.data);
    const frameId = msg.id;
    if (!frameId || !(frameId in APP.playerTimes)) return;
    if (msg.event === "onError" && (msg.info === 101 || msg.info === 150 || msg.info === 153)) {
      // Auto-fallback to YouTube Music audio track if the official video blocks embedding
      const iframe = document.getElementById(frameId);
      const fallbackId = iframe?.dataset?.fallbackVid;
      if (iframe && fallbackId && !iframe.src.includes(fallbackId)) {
        iframe.src = iframe.src.replace(/\/embed\/[^?]+/, `/embed/${encodeURIComponent(fallbackId)}`);
      }
      return;
    }
    if (msg.event === "infoDelivery" && msg.info) {
      if (typeof msg.info.currentTime === "number") {
        APP.playerTimes[frameId] = Math.floor(msg.info.currentTime);
      }
      // Auto-pause opposite duel player when one side starts playing (`playerState === 1`)
      if (msg.info.playerState === 1) {
        if (frameId === "yt-left") sendYouTubeCommand("yt-right", "pauseVideo");
        if (frameId === "yt-right") sendYouTubeCommand("yt-left", "pauseVideo");
      }
    }
  } catch {
    // Ignore non-JSON postMessages
  }
});

function buildExternalLinksHtml(song) {
  const m = song?.media || {};
  const links = [];
  if (m.youtube?.video_id) {
    links.push([
      "YouTube",
      `https://www.youtube.com/watch?v=${encodeURIComponent(m.youtube.video_id)}`,
    ]);
  }
  if (m.youtube?.music_id) {
    links.push([
      "YTM",
      `https://music.youtube.com/watch?v=${encodeURIComponent(m.youtube.music_id)}`,
    ]);
  }
  if (m.spotify?.id) {
    links.push([
      "Spotify",
      `https://open.spotify.com/track/${encodeURIComponent(m.spotify.id)}`,
    ]);
  }
  if (m.apple?.url) links.push(["Apple", m.apple.url]);
  if (m.bandcamp?.url) links.push(["Bandcamp", m.bandcamp.url]);
  if (m.soundcloud?.url) links.push(["SoundCloud", m.soundcloud.url]);
  if (m.other?.url) links.push(["Other", m.other.url]);

  const items = links
    .map(([label, raw]) => {
      const safe = safeExternalUrl(raw);
      if (!safe) return "";
      return `<a href="${escapeHtml(safe)}" target="_blank" rel="noopener noreferrer">${escapeHtml(label)}</a>`;
    })
    .filter(Boolean);

  return items.length ? `<div class="external-links">${items.join("")}</div>` : "";
}

// ============================================================================
// Global Header & Progress Summary
// ============================================================================

function renderHeaderStats() {
  const cat = APP.catalog;
  if (!cat) return;

  const year = cat.year || 2026;
  document.title = `Personal Song Ranker ${year}`;
  const titleEl = document.getElementById("app-title");
  if (titleEl) titleEl.textContent = `Personal Song Ranker ${year}`;

  const bc = cat.bucket_counts || {};
  const contendersTop = (bc.soty || 0) + (bc.loved || 0);
  const contendersExt = contendersTop + (bc.liked || 0);

  document.getElementById("tab-badge-inbox").textContent = String(
    bc.unheard ?? 0,
  );
  document.getElementById("tab-badge-compare").textContent = String(
    APP.compare.includeLiked ? contendersExt : contendersTop,
  );
  document.getElementById("tab-badge-ranking").textContent = String(
    APP.ranking.includeLiked ? contendersExt : contendersTop,
  );

  const pct =
    cat.total_songs > 0
      ? Math.round((cat.heard_songs / cat.total_songs) * 100)
      : 0;

  const ribbon = document.getElementById("progress-ribbon-content");
  if (ribbon) {
    ribbon.innerHTML = `
      <span class="ribbon-stat">Heard <strong>${cat.heard_songs} / ${cat.total_songs}</strong> (${pct}%)</span>
      <span class="ribbon-stat">Top-100 Consensus Heard: <strong>${cat.top100_heard} / ${Math.min(100, cat.total_songs)}</strong></span>
      <span class="ribbon-stat">SOTY: <strong>${bc.soty || 0}</strong></span>
      <span class="ribbon-stat">Loved: <strong>${bc.loved || 0}</strong></span>
      <span class="ribbon-stat">Liked: <strong>${bc.liked || 0}</strong></span>
      <span class="ribbon-stat">Meh/Nope: <strong>${(bc.meh || 0) + (bc.nope || 0)}</strong></span>
      <span class="ribbon-stat">Revisit: <strong>${cat.revisit_count || 0}</strong></span>
      <span class="ribbon-stat">Comparisons: <strong>${cat.active_comparisons || 0}</strong></span>
    `;
  }
}

function tokenizeInboxSearch() {
  return normalizeSearchText(APP.inbox.search)
    .split(/\s+/)
    .filter(Boolean);
}

function songMatchesBucketAndSearch(song, filter, tokens) {
  if (filter === "revisit") {
    if (!song.revisit) return false;
  } else if (filter !== "all" && song.bucket !== filter) {
    return false;
  }
  if (tokens.length) {
    const hay = normalizeSearchText(
      `${song.artist} ${song.name} ${song.genres} ${song.notes}`,
    );
    if (!tokens.every((tok) => hay.includes(tok))) return false;
  }
  return true;
}

function updatePublicationTrigger() {
  const trigger = document.getElementById("inbox-pub-trigger");
  const labelEl = document.getElementById("inbox-pub-label");
  const badgeEl = document.getElementById("inbox-pub-badge");
  const clearBtn = document.getElementById("inbox-pub-clear");
  if (!trigger || !labelEl || !badgeEl) return;

  const count = APP.inbox.publications.size;
  trigger.classList.toggle("is-filtered", count > 0);
  trigger.setAttribute("aria-expanded", String(APP.inbox.pubPopoverOpen));
  if (clearBtn) clearBtn.hidden = count === 0;

  if (count === 0) {
    labelEl.textContent = "All publications";
    badgeEl.hidden = true;
    trigger.removeAttribute("title");
  } else if (count === 1) {
    const [only] = APP.inbox.publications;
    labelEl.textContent = only;
    badgeEl.hidden = true;
    trigger.title = `Filtered by: ${only}`;
  } else {
    const sorted = Array.from(APP.inbox.publications).sort();
    labelEl.textContent = "Publications";
    badgeEl.textContent = String(count);
    badgeEl.hidden = false;
    trigger.title = `Filtered by: ${sorted.join(", ")}`;
  }
}

function renderPublicationPopover() {
  const listEl = document.getElementById("inbox-pub-list");
  if (!listEl || !APP.catalog) return;

  updatePublicationTrigger();

  const pubs = APP.catalog.publications || [];
  const filter = APP.inbox.bucketFilter;
  const tokens = tokenizeInboxSearch();
  const counts = new Map();
  for (const pub of pubs) counts.set(pub, 0);

  for (const song of APP.catalog.songs) {
    if (!songMatchesBucketAndSearch(song, filter, tokens)) continue;
    for (const cit of song.sources || []) {
      if (counts.has(cit.name)) {
        counts.set(cit.name, counts.get(cit.name) + 1);
      }
    }
  }

  const queryNorm = normalizeSearchText(APP.inbox.pubSearch);
  const visible = queryNorm
    ? pubs.filter((p) => normalizeSearchText(p).includes(queryNorm))
    : pubs;

  if (!visible.length) {
    listEl.innerHTML =
      '<div class="pub-popover-empty">No matching publications</div>';
    return;
  }

  listEl.innerHTML = visible
    .map((pub) => {
      const checked = APP.inbox.publications.has(pub);
      const cnt = counts.get(pub) || 0;
      return `
        <label class="pub-checkbox-row${checked ? " is-selected" : ""}">
          <span class="pub-opt-left">
            <input
              type="checkbox"
              value="${escapeHtml(pub)}"
              ${checked ? "checked" : ""}
            />
            <span class="pub-opt-name">${escapeHtml(pub)}</span>
          </span>
          <span class="pub-opt-count">${cnt}</span>
        </label>
      `;
    })
    .join("");
}

function setPubPopoverOpen(open, { restoreFocus = false } = {}) {
  const popover = document.getElementById("inbox-pub-popover");
  const trigger = document.getElementById("inbox-pub-trigger");
  const searchInput = document.getElementById("inbox-pub-search");
  const next = Boolean(open);
  if (APP.inbox.pubPopoverOpen === next) return;

  APP.inbox.pubPopoverOpen = next;
  if (popover) popover.hidden = !next;
  if (!next && searchInput) {
    searchInput.value = "";
    APP.inbox.pubSearch = "";
  }
  updatePublicationTrigger();

  if (next) {
    renderPublicationPopover();
    searchInput?.focus();
  } else if (restoreFocus) {
    trigger?.focus();
  }
}

function syncPublicationsCatalog() {
  if (!APP.catalog) return;
  const valid = new Set(APP.catalog.publications || []);
  for (const pub of Array.from(APP.inbox.publications)) {
    if (!valid.has(pub)) APP.inbox.publications.delete(pub);
  }
  updatePublicationTrigger();
  if (APP.inbox.pubPopoverOpen) {
    renderPublicationPopover();
  }
}

// ============================================================================
// Tab 1: Listening Inbox
// ============================================================================

function computeFilteredInboxIds() {
  if (!APP.catalog) return [];
  const filter = APP.inbox.bucketFilter;
  const pubs = APP.inbox.publications;
  const tokens = tokenizeInboxSearch();

  const ids = [];
  for (const s of APP.catalog.songs) {
    if (!songMatchesBucketAndSearch(s, filter, tokens)) continue;
    if (
      pubs.size > 0 &&
      !(s.sources || []).some((cit) => pubs.has(cit.name))
    ) {
      continue;
    }
    ids.push(s.id);
  }

  const order = APP.inbox.shuffleOrder;
  if (order) {
    ids.sort(
      (a, b) =>
        (order.get(a) ?? Number.MAX_SAFE_INTEGER) -
        (order.get(b) ?? Number.MAX_SAFE_INTEGER),
    );
  }
  return ids;
}

function updateShuffleButton() {
  const btn = document.getElementById("btn-shuffle-queue");
  if (!btn) return;
  const active = APP.inbox.shuffleOrder !== null;
  btn.classList.toggle("is-active", active);
  btn.setAttribute("aria-pressed", String(active));
  btn.title = active
    ? "Shuffle on (click to restore Consensus order)"
    : "Shuffle queue";
}

function toggleQueueShuffle() {
  if (!APP.catalog) return;
  if (APP.inbox.shuffleOrder !== null) {
    APP.inbox.shuffleOrder = null;
    updateShuffleButton();
    refreshInboxFilteredQueue();
    showToast("Restored Consensus queue order");
    return;
  }

  const allIds = APP.catalog.songs.map((s) => s.id);
  for (let i = allIds.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    [allIds[i], allIds[j]] = [allIds[j], allIds[i]];
  }
  const order = new Map(allIds.map((id, idx) => [id, idx]));
  APP.inbox.shuffleOrder = order;

  const prevSelected = APP.inbox.selectedId;
  const nextFiltered = computeFilteredInboxIds();
  if (nextFiltered.length >= 2 && nextFiltered[0] === prevSelected) {
    const swapIdx = 1 + Math.floor(Math.random() * (nextFiltered.length - 1));
    const firstId = nextFiltered[0];
    const otherId = nextFiltered[swapIdx];
    const tmp = order.get(firstId);
    order.set(firstId, order.get(otherId));
    order.set(otherId, tmp);
  }

  APP.inbox.filteredIds = computeFilteredInboxIds();
  APP.inbox.selectedId = APP.inbox.filteredIds[0] || null;
  updateShuffleButton();
  renderInboxSpotlight();
  renderInboxQueue();
  showToast("Shuffled queue");
}

function refreshInboxFilteredQueue() {
  APP.inbox.filteredIds = computeFilteredInboxIds();
  if (
    !APP.inbox.selectedId ||
    !APP.inbox.filteredIds.includes(APP.inbox.selectedId)
  ) {
    APP.inbox.selectedId = APP.inbox.filteredIds[0] || null;
  }
  renderInboxSpotlight();
  renderInboxQueue();
}

function renderInbox() {
  if (!APP.catalog) return;

  // Update filter pill counts & active class
  const bc = APP.catalog.bucket_counts || {};
  const filterLabels = {
    unheard: `Unheard (${bc.unheard || 0})`,
    revisit: `Revisit (${APP.catalog.revisit_count || 0})`,
    soty: `SOTY (${bc.soty || 0})`,
    loved: `Loved (${bc.loved || 0})`,
    liked: `Liked (${bc.liked || 0})`,
    meh: `Meh (${bc.meh || 0})`,
    nope: `Nope (${bc.nope || 0})`,
    all: `All (${APP.catalog.total_songs || 0})`,
  };

  document
    .querySelectorAll("#inbox-bucket-filters [data-filter]")
    .forEach((btn) => {
      const f = btn.dataset.filter;
      btn.classList.toggle("active", f === APP.inbox.bucketFilter);
      if (filterLabels[f]) btn.textContent = filterLabels[f];
    });

  if (APP.inbox.pubPopoverOpen) {
    renderPublicationPopover();
  }
  refreshInboxFilteredQueue();
}

function renderInboxSpotlight() {
  const container = document.getElementById("inbox-spotlight");
  if (!container) return;

  const song = APP.inbox.selectedId
    ? APP.songsById.get(APP.inbox.selectedId)
    : null;
  if (!song) {
    container.innerHTML = `
      <div style="text-align: center; padding: 1.5rem; color: var(--text-muted);">
        <strong>No songs in this filter view.</strong>
        <p style="margin: 0.35rem 0 0;">Switch bucket filters above or clear your search or publication filters.</p>
      </div>
    `;
    return;
  }

  const idx = APP.inbox.filteredIds.indexOf(song.id);
  const posLabel = `${idx + 1} of ${APP.inbox.filteredIds.length}`;

  const citationsSummary = (song.sources || [])
    .map(formatCitationLabel)
    .join(" · ");

  const quotes = (song.sources || []).filter((c) => c.quote);
  const quotesHtml = quotes.length
    ? `
      <details class="quotes-details">
        <summary>Critic excerpts (${quotes.length})</summary>
        <ul class="quotes-list">
          ${quotes
            .map(
              (c) =>
                `<li><strong>${escapeHtml(formatCitationLabel(c))}:</strong> "${escapeHtml(c.quote)}"</li>`,
            )
            .join("")}
        </ul>
      </details>
    `
    : "";

  const bucketBtn = (key, label, shortcut) => `
    <button
      type="button"
      class="triage-btn ${song.bucket === key ? "selected" : ""}"
      data-action="set-bucket"
      data-bucket="${key}"
    >
      <kbd>${shortcut}</kbd> ${label}
    </button>
  `;

  container.innerHTML = `
    <div class="spotlight-grid">
      <div>
        ${buildPlayerHtml(song, "yt-inbox")}
      </div>

      <div class="spotlight-meta">
        <div style="display: flex; justify-content: space-between; align-items: baseline; gap: 0.5rem;">
          <span class="spotlight-submeta">
            Consensus <strong>#${song.consensus_rank}</strong> · ${song.list_count} ${song.list_count === 1 ? "list" : "lists"}
            ${song.genres ? ` · ${escapeHtml(song.genres)}` : ""}
          </span>
          <span class="spotlight-submeta">Queue ${posLabel}</span>
        </div>

        <h2>${escapeHtml(song.name)}</h2>
        <p class="spotlight-artist">${escapeHtml(song.artist)}</p>
        <p class="spotlight-submeta">${escapeHtml(citationsSummary)}</p>

        ${buildExternalLinksHtml(song)}

        <div class="triage-buttons-grid" role="group" aria-label="Assign bucket">
          ${bucketBtn("soty", "SOTY", "5")}
          ${bucketBtn("loved", "Loved", "4")}
          ${bucketBtn("liked", "Liked", "3")}
          ${bucketBtn("meh", "Meh", "2")}
          ${bucketBtn("nope", "Nope", "1")}
        </div>

        <div class="spotlight-secondary-controls">
          <button
            type="button"
            class="outline secondary compact-btn revisit-btn ${song.revisit ? "selected" : ""}"
            data-action="toggle-revisit"
          >
            <kbd>R</kbd> ${song.revisit ? "Revisit Flagged" : "Flag Revisit"}
          </button>

          <div class="bookmark-group">
            <button
              type="button"
              class="outline secondary compact-btn"
              data-action="capture-bookmark"
              title="Bookmark current player second (or value in seconds box)"
            >
              <kbd>C</kbd> Bookmark (${song.start_sec ? formatSeconds(song.start_sec) : "0:00"})
            </button>
            <input
              type="number"
              id="inbox-start-sec"
              min="0"
              max="3600"
              placeholder="sec"
              value="${song.start_sec ?? ""}"
              aria-label="Highlight start seconds"
            />
            ${
              song.start_sec
                ? `<button type="button" class="outline secondary compact-btn" data-action="clear-bookmark">Clear</button>`
                : ""
            }
          </div>

          <div style="margin-left: auto; display: flex; gap: 0.35rem;">
            <button type="button" class="outline secondary compact-btn" data-action="prev-queue">
              Prev <kbd>K</kbd>
            </button>
            <button type="button" class="outline secondary compact-btn" data-action="next-queue">
              Next <kbd>J</kbd>
            </button>
          </div>
        </div>

        <div class="notes-row">
          <input
            type="text"
            id="inbox-notes-input"
            placeholder="Personal notes (e.g., 'huge chorus at 1:12', 'late-night synth groove')..."
            value="${escapeHtml(song.notes || "")}"
            aria-label="Personal notes"
          />
          <button type="button" class="secondary compact-btn" data-action="save-inbox-notes">
            Save Note
          </button>
        </div>

        ${quotesHtml}
      </div>
    </div>
  `;

  registerYouTubeFrame("yt-inbox");
}

function renderInboxQueue() {
  const heading = document.getElementById("queue-heading");
  const listEl = document.getElementById("inbox-queue-list");
  if (!listEl) return;

  const ids = APP.inbox.filteredIds;
  if (heading) {
    heading.textContent = `Queue (${ids.length} ${ids.length === 1 ? "song" : "songs"})`;
  }

  // Cap DOM rows to 250 for instant rendering; search/filters narrow instantly
  const slice = ids.slice(0, 250);
  listEl.innerHTML = slice
    .map((id) => {
      const s = APP.songsById.get(id);
      if (!s) return "";
      const active = id === APP.inbox.selectedId ? "active-row" : "";
      return `
        <button
          type="button"
          class="queue-row ${active}"
          data-action="select-queue-song"
          data-song-id="${escapeHtml(s.id)}"
        >
          <div class="queue-row-main">
            <kbd>#${s.consensus_rank}</kbd>
            <span class="queue-row-title">${escapeHtml(s.name)}</span>
            <span class="queue-row-artist">— ${escapeHtml(s.artist)}</span>
          </div>
          <div class="queue-row-meta">
            ${s.start_sec ? `<kbd title="Saved highlight">@${formatSeconds(s.start_sec)}</kbd>` : ""}
            ${s.revisit ? `<span class="revisit-tag">REVISIT</span>` : ""}
            <span class="bucket-badge bucket-${escapeHtml(s.bucket)}">${escapeHtml(s.bucket)}</span>
          </div>
        </button>
      `;
    })
    .join("");
}

function syncUpdatedTrackLocal(track) {
  const prev = APP.songsById.get(track.id);
  if (prev && APP.catalog) {
    const bc = APP.catalog.bucket_counts;
    if (prev.bucket !== track.bucket) {
      bc[prev.bucket] = Math.max(0, (bc[prev.bucket] || 0) - 1);
      bc[track.bucket] = (bc[track.bucket] || 0) + 1;
      APP.catalog.heard_songs = APP.catalog.total_songs - (bc.unheard || 0);
      if (prev.consensus_rank <= 100) {
        if (prev.bucket === "unheard" && track.bucket !== "unheard") {
          APP.catalog.top100_heard += 1;
        } else if (prev.bucket !== "unheard" && track.bucket === "unheard") {
          APP.catalog.top100_heard = Math.max(0, APP.catalog.top100_heard - 1);
        }
      }
    }
    if (Boolean(prev.revisit) !== Boolean(track.revisit)) {
      APP.catalog.revisit_count += track.revisit ? 1 : -1;
    }
    // Preserve current curve's consensus rank/score while updating personal fields
    track.consensus_rank = prev.consensus_rank;
    track.consensus_score = prev.consensus_score;
    const idx = APP.catalog.songs.findIndex((x) => x.id === track.id);
    if (idx !== -1) APP.catalog.songs[idx] = track;
  }
  APP.songsById.set(track.id, track);
  renderHeaderStats();
}

function requestInboxBucket(bucket, triggerEl = null) {
  const currentId = APP.inbox.selectedId;
  if (!currentId) return;
  const song = APP.songsById.get(currentId);
  if (!song) return;

  const dlg = document.getElementById("confirm-bucket-dialog");
  const titleEl = document.getElementById("confirm-bucket-title");
  const descEl = document.getElementById("confirm-bucket-desc");
  const noBtn = document.getElementById("confirm-bucket-no");
  if (!dlg || !titleEl || !descEl || !noBtn) {
    void commitInboxBucket(bucket, currentId);
    return;
  }

  const label = BUCKET_LABELS[bucket] || bucket.toUpperCase();
  titleEl.innerHTML = `Rate song as <span class="bucket-badge bucket-${escapeHtml(bucket)}">${escapeHtml(label)}</span>?`;
  const currentNote =
    song.bucket && song.bucket !== "unheard"
      ? ` <span class="confirm-current-bucket">(currently ${escapeHtml(BUCKET_LABELS[song.bucket] || song.bucket.toUpperCase())})</span>`
      : "";
  descEl.innerHTML = `<strong>${escapeHtml(song.name)}</strong> — ${escapeHtml(song.artist)}${currentNote}`;

  APP.inbox.pendingBucketConfirm = {
    songId: currentId,
    bucket,
    triggerEl:
      triggerEl instanceof HTMLElement
        ? triggerEl
        : document.activeElement instanceof HTMLElement
          ? document.activeElement
          : null,
  };

  if (!dlg.open) {
    dlg.showModal();
  }
  noBtn.focus();
}

function closeBucketConfirm({ confirmed = false } = {}) {
  const pending = APP.inbox.pendingBucketConfirm;
  APP.inbox.pendingBucketConfirm = null;
  const dlg = document.getElementById("confirm-bucket-dialog");
  if (dlg?.open) {
    dlg.close();
  }
  if (!confirmed) {
    const prev = pending?.triggerEl;
    if (prev && prev !== document.body && prev.isConnected) {
      prev.focus();
    }
  } else if (
    document.activeElement instanceof HTMLElement &&
    document.activeElement !== document.body
  ) {
    document.activeElement.blur();
  }
  return pending;
}

async function commitInboxBucket(bucket, expectedSongId = null) {
  const currentId = APP.inbox.selectedId;
  if (!currentId) return;
  if (expectedSongId && currentId !== expectedSongId) return;

  // Determine next song BEFORE mutating filter membership so auto-advance lands cleanly
  const oldList = APP.inbox.filteredIds;
  const oldIdx = oldList.indexOf(currentId);
  let nextCandidateId = null;
  if (APP.inbox.autoAdvance && oldIdx !== -1) {
    nextCandidateId = oldList[oldIdx + 1] || oldList[oldIdx - 1] || null;
  }

  const notesEl = document.getElementById("inbox-notes-input");
  const payload = { song_id: currentId, bucket };
  if (notesEl) payload.notes = notesEl.value;

  const res = await apiPost("/api/track", payload);
  syncUpdatedTrackLocal(res.track);

  if (APP.inbox.autoAdvance) {
    const recomputed = computeFilteredInboxIds();
    if (nextCandidateId && recomputed.includes(nextCandidateId)) {
      APP.inbox.selectedId = nextCandidateId;
    } else if (!recomputed.includes(currentId)) {
      APP.inbox.selectedId = recomputed[Math.min(oldIdx, recomputed.length - 1)] || null;
    }
  }

  renderInbox();
  showToast(`Saved "${res.track.name}" → ${bucket.toUpperCase()}`);
}

function stepQueue(delta) {
  const list = APP.inbox.filteredIds;
  if (!list.length) return;
  const idx = list.indexOf(APP.inbox.selectedId);
  const nextIdx = Math.max(0, Math.min(list.length - 1, idx + delta));
  APP.inbox.selectedId = list[nextIdx];
  renderInboxSpotlight();
  renderInboxQueue();
}

// ============================================================================
// Tab 2: Compare Arena
// ============================================================================

function renderTiersGrid(containerId, tiers) {
  const el = document.getElementById(containerId);
  if (!el) return;
  if (!tiers || !tiers.length) {
    el.innerHTML = `<div style="color: var(--text-muted); font-size: 0.84rem;">Add at least 2 contenders to compute tier stability.</div>`;
    return;
  }
  el.innerHTML = tiers
    .map(
      (t) => `
      <div class="tier-card">
        <div class="tier-card-top">
          <span class="tier-card-title">Top ${t.tier}${t.effective_count < t.tier ? ` (${t.effective_count})` : ""}</span>
          <span class="tier-card-pct">${t.settled_pct.toFixed(1)}%</span>
        </div>
        <div class="tier-card-status">${escapeHtml(t.status)}</div>
      </div>
    `,
    )
    .join("");
}

async function loadNextPair() {
  const inc = APP.compare.includeLiked ? "1" : "0";
  const data = await apiGet(
    `/api/next-pair?include_liked=${inc}&target=${encodeURIComponent(APP.compare.target)}`,
  );
  APP.compare.current = data;
  if (APP.catalog && typeof data.active_comparisons === "number") {
    APP.catalog.active_comparisons = data.active_comparisons;
    renderHeaderStats();
  }
  renderCompareArena();
}

function renderCompareArena() {
  const state = APP.compare.current;
  const body = document.getElementById("compare-arena-body");
  const sprintBadge = document.getElementById("sprint-indicator");
  const sprintBanner = document.getElementById("sprint-break-banner");

  if (sprintBadge) {
    sprintBadge.textContent = `Sprint: ${APP.compare.sprintCount} / ${SPRINT_LENGTH}`;
  }
  if (sprintBanner) {
    sprintBanner.hidden = APP.compare.sprintCount < SPRINT_LENGTH;
  }

  document.querySelectorAll("[data-pool]").forEach((btn) => {
    const active =
      (btn.dataset.pool === "extended") === APP.compare.includeLiked;
    btn.classList.toggle("active", active);
  });

  document.querySelectorAll("#compare-target-group [data-target]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.target === String(APP.compare.target));
  });

  if (!body || !state) return;
  renderTiersGrid("compare-tiers-grid", state.tiers || []);

  if (!state.ready) {
    body.innerHTML = `
      <div class="card-panel" style="text-align: center; padding: 2rem;">
        <h3 style="margin-top: 0;">Need at least 2 contenders to compare</h3>
        <p style="color: var(--text-muted);">${escapeHtml(state.message || "")}</p>
        <button type="button" data-action="switch-tab" data-tab="inbox">
          Go to Listening Inbox
        </button>
      </div>
    `;
    return;
  }

  const renderDuelCard = (song, side, keyHint, frameId) => `
    <article class="card-panel duel-card" data-duel-side="${side}" data-song-id="${escapeHtml(song.id)}">
      <div>
        <div class="duel-card-header">
          <div>
            <h3>${escapeHtml(song.name)}</h3>
            <p>${escapeHtml(song.artist)}</p>
          </div>
          <span class="bucket-badge bucket-${escapeHtml(song.bucket)}">${escapeHtml(song.bucket)}</span>
        </div>

        <p class="spotlight-submeta" style="margin-top: 0.3rem;">
          Est. rank <strong>${escapeHtml(song.rank_band)}</strong> (currently #${song.personal_rank}) ·
          ${song.comparisons_count} ${song.comparisons_count === 1 ? "match" : "matches"} ·
          Consensus #${song.consensus_rank}
        </p>

        ${buildPlayerHtml(song, frameId)}

        <div style="display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 0.4rem; margin-top: 0.55rem;">
          ${buildExternalLinksHtml(song)}
          <button
            type="button"
            class="outline secondary compact-btn"
            data-action="duel-bookmark"
            data-frame="${frameId}"
            data-song-id="${escapeHtml(song.id)}"
          >
            Bookmark (${song.start_sec ? formatSeconds(song.start_sec) : "0:00"})
          </button>
        </div>
      </div>

      <button
        type="button"
        class="duel-pick-btn"
        data-action="cast-vote"
        data-outcome="${side === "left" ? "a" : "b"}"
      >
        Pick ${side === "left" ? "Left" : "Right"} <kbd>${keyHint}</kbd>
      </button>
    </article>
  `;

  body.innerHTML = `
    <div class="compare-reason-bar">
      <span>Active pair reason: <strong>${escapeHtml(state.reason || "")}</strong></span>
      <span>Contenders in pool: <strong>${state.contender_count}</strong> · Total comparisons: <strong>${state.active_comparisons}</strong></span>
    </div>

    <div class="duel-grid">
      ${renderDuelCard(state.left, "left", "1", "yt-left")}
      ${renderDuelCard(state.right, "right", "2", "yt-right")}
    </div>

    <div class="duel-middle-actions">
      <button type="button" class="secondary" data-action="cast-vote" data-outcome="tie">
        Tie — Equally Good <kbd>T</kbd>
      </button>
      <button
        type="button"
        class="outline secondary"
        data-action="cast-vote"
        data-outcome="skip"
        title="Skip apples-vs-oranges matchup without affecting ratings"
      >
        Skip — Different Vibes <kbd>S</kbd>
      </button>
    </div>
  `;

  registerYouTubeFrame("yt-left");
  registerYouTubeFrame("yt-right");
}

async function submitVote(outcome) {
  const cur = APP.compare.current;
  if (!cur || !cur.ready || APP.compare.voting) return;
  APP.compare.voting = true;
  try {
    const nextState = await apiPost("/api/compare", {
      song_a_id: cur.left.id,
      song_b_id: cur.right.id,
      outcome,
      sprint_id: APP.compare.sprintId,
      include_liked: APP.compare.includeLiked,
      target: APP.compare.target,
    });
    if (outcome !== "skip") {
      APP.compare.sprintCount += 1;
    }
    APP.compare.current = nextState;
    if (APP.catalog && typeof nextState.active_comparisons === "number") {
      APP.catalog.active_comparisons = nextState.active_comparisons;
      renderHeaderStats();
    }
    renderCompareArena();

    if (outcome === "a") showToast(`Picked: ${cur.left.name}`);
    else if (outcome === "b") showToast(`Picked: ${cur.right.name}`);
    else if (outcome === "tie") showToast("Recorded Tie");
    else showToast("Skipped pair (cooldown set)");
  } finally {
    APP.compare.voting = false;
  }
}

async function undoLastVote() {
  const res = await apiPost("/api/undo", {
    include_liked: APP.compare.includeLiked,
    target: APP.compare.target,
  });
  if (!res.undone) {
    showToast("Nothing to undo");
    return;
  }
  if (res.undone.outcome !== "skip" && APP.compare.sprintCount > 0) {
    APP.compare.sprintCount -= 1;
  }
  APP.compare.current = res.next;
  if (APP.catalog && typeof res.next.active_comparisons === "number") {
    APP.catalog.active_comparisons = res.next.active_comparisons;
    renderHeaderStats();
  }
  renderCompareArena();
  showToast("Undid last comparison");
}

// ============================================================================
// Tab 3: My Ranking & Export
// ============================================================================

async function loadRankings() {
  const inc = APP.ranking.includeLiked ? "1" : "0";
  APP.ranking.data = await apiGet(`/api/rankings?include_liked=${inc}`);
  renderRankingsView();
}

function renderRankingsView() {
  const data = APP.ranking.data;
  const inc = APP.ranking.includeLiked ? "1" : "0";

  document.querySelectorAll("[data-rank-pool]").forEach((btn) => {
    const active =
      (btn.dataset.rankPool === "extended") === APP.ranking.includeLiked;
    btn.classList.toggle("active", active);
  });

  const csvLink = document.getElementById("export-csv-link");
  if (csvLink) csvLink.href = `/api/export/csv?include_liked=${inc}`;
  const mdLink = document.getElementById("export-md-link");
  if (mdLink) mdLink.href = `/api/export/markdown?include_liked=${inc}`;

  if (!data) return;
  renderTiersGrid("ranking-tiers-grid", data.tiers || []);

  const container = document.getElementById("ranking-list-container");
  if (!container) return;

  if (!data.items || !data.items.length) {
    container.innerHTML = `
      <div style="text-align: center; padding: 2rem; color: var(--text-muted);">
        <strong>No ranked contenders yet.</strong>
        <p style="margin: 0.35rem 0 0;">Mark songs as SOTY or Loved in the Listening Inbox to build your personal list.</p>
      </div>
    `;
    return;
  }

  const bucketOptions = (selected) =>
    ["soty", "loved", "liked", "meh", "nope"]
      .map(
        (b) =>
          `<option value="${b}"${b === selected ? " selected" : ""}>${b.toUpperCase()}</option>`,
      )
      .join("");

  const rowsHtml = data.items
    .map((it) => {
      const top10Pct = Math.round(it.p_top_10 * 100);
      const top25Pct = Math.round(it.p_top_25 * 100);
      return `
        <tr data-rank-song-id="${escapeHtml(it.id)}">
          <td class="rank-num-cell">
            #${it.personal_rank}
            ${it.close_with_next ? `<div><span class="close-call-tag" title="Overlapping posterior score with next song">≈ Close</span></div>` : ""}
          </td>
          <td>
            <input
              type="number"
              class="pin-input"
              min="1"
              max="${data.items.length}"
              placeholder="—"
              value="${it.pinned_rank ?? ""}"
              data-action="pin-rank"
              data-song-id="${escapeHtml(it.id)}"
              aria-label="Pin exact rank for ${escapeHtml(it.name)}"
            />
          </td>
          <td>
            <strong>${escapeHtml(it.name)}</strong>
            <div style="color: var(--text-secondary); font-size: 0.82rem;">
              ${escapeHtml(it.artist)}
              <span style="color: var(--text-muted);">· Consensus #${it.consensus_rank}</span>
            </div>
          </td>
          <td>
            <select
              class="inline-bucket-select"
              data-action="inline-bucket"
              data-song-id="${escapeHtml(it.id)}"
              aria-label="Bucket for ${escapeHtml(it.name)}"
            >
              ${bucketOptions(it.bucket)}
            </select>
          </td>
          <td>
            <kbd>${it.display_score.toFixed(0)}</kbd>
            <div style="font-size: 0.75rem; color: var(--text-muted); margin-top: 0.15rem;">
              ${it.wins}W–${it.losses}L–${it.ties}T
            </div>
          </td>
          <td>
            <kbd>#${it.rank_p05}–#${it.rank_p95}</kbd>
            <div style="font-size: 0.75rem; color: var(--text-muted); margin-top: 0.15rem;">
              Top10 ${top10Pct}% · Top25 ${top25Pct}%
            </div>
          </td>
          <td>
            <input
              type="text"
              class="inline-notes-input"
              placeholder="Add note..."
              value="${escapeHtml(it.notes || "")}"
              data-action="inline-note"
              data-song-id="${escapeHtml(it.id)}"
              aria-label="Notes for ${escapeHtml(it.name)}"
            />
          </td>
        </tr>
      `;
    })
    .join("");

  container.innerHTML = `
    <table class="ranking-table">
      <thead>
        <tr>
          <th>Rank</th>
          <th title="Lock a song to a fixed rank slot (1..N)">Pin</th>
          <th>Song &amp; Artist</th>
          <th>Bucket</th>
          <th>BTL Score</th>
          <th>90% Band &amp; Odds</th>
          <th>Personal Notes</th>
        </tr>
      </thead>
      <tbody>${rowsHtml}</tbody>
    </table>
  `;
}

// ============================================================================
// Tab Switching & Global Event Delegation
// ============================================================================

async function switchTab(tabName) {
  if (tabName !== "inbox") {
    setPubPopoverOpen(false);
    closeBucketConfirm({ confirmed: false });
  }
  APP.tab = tabName;
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabName);
  });
  document.getElementById("view-inbox").hidden = tabName !== "inbox";
  document.getElementById("view-compare").hidden = tabName !== "compare";
  document.getElementById("view-ranking").hidden = tabName !== "ranking";

  if (tabName === "inbox") renderInbox();
  else if (tabName === "compare") await loadNextPair();
  else if (tabName === "ranking") await loadRankings();
}

async function loadCatalog(curve = null) {
  const url =
    curve === null || curve === undefined
      ? "/api/catalog"
      : `/api/catalog?curve=${encodeURIComponent(curve)}`;
  APP.catalog = await apiGet(url);
  if (typeof APP.catalog.curve_position === "number") {
    APP.inbox.curve = APP.catalog.curve_position;
    const sliderEl = document.getElementById("inbox-curve-slider");
    if (sliderEl) sliderEl.value = String(APP.inbox.curve);
    const valEl = document.getElementById("inbox-curve-val");
    if (valEl) valEl.textContent = String(APP.inbox.curve);
  }
  APP.songsById.clear();
  for (const s of APP.catalog.songs) {
    APP.songsById.set(s.id, s);
    if (APP.inbox.shuffleOrder && !APP.inbox.shuffleOrder.has(s.id)) {
      APP.inbox.shuffleOrder.set(s.id, APP.inbox.shuffleOrder.size);
    }
  }
  renderHeaderStats();
  syncPublicationsCatalog();
  if (APP.tab === "inbox") renderInbox();
}

function wireEvents() {
  // Tab navigation
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  // Header sync & backup
  document.getElementById("btn-sync-data")?.addEventListener("click", async () => {
    const info = await apiPost("/api/reload-data");
    await loadCatalog(APP.inbox.curve);
    const healedCount = (info.healed_ids || []).length;
    showToast(
      healedCount
        ? `Synced ${info.catalog_songs} songs (healed ${healedCount} IDs)`
        : `Synced ${info.catalog_songs} songs from data.json`,
    );
  });

  document.getElementById("btn-quick-backup")?.addEventListener("click", () => {
    window.location.href = "/api/export/backup";
    showToast("Saved backup snapshot & downloading JSON");
  });

  // Inbox filters
  document
    .getElementById("inbox-bucket-filters")
    ?.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-filter]");
      if (!btn) return;
      APP.inbox.bucketFilter = btn.dataset.filter;
      renderInbox();
    });

  document.getElementById("inbox-search")?.addEventListener("input", (e) => {
    APP.inbox.search = e.target.value;
    renderInbox();
  });

  document.getElementById("inbox-pub-trigger")?.addEventListener("click", () => {
    setPubPopoverOpen(!APP.inbox.pubPopoverOpen);
  });

  document.getElementById("inbox-pub-search")?.addEventListener("input", (e) => {
    APP.inbox.pubSearch = e.target.value;
    renderPublicationPopover();
  });

  document.getElementById("inbox-pub-clear")?.addEventListener("click", () => {
    APP.inbox.publications.clear();
    renderPublicationPopover();
    refreshInboxFilteredQueue();
    document.getElementById("inbox-pub-search")?.focus();
  });

  document.getElementById("inbox-pub-list")?.addEventListener("change", (e) => {
    const cb = e.target;
    if (!(cb instanceof HTMLInputElement) || cb.type !== "checkbox") return;
    const pub = cb.value;
    if (cb.checked) {
      APP.inbox.publications.add(pub);
    } else {
      APP.inbox.publications.delete(pub);
    }
    cb.closest(".pub-checkbox-row")?.classList.toggle("is-selected", cb.checked);
    updatePublicationTrigger();
    refreshInboxFilteredQueue();
  });

  document.addEventListener("pointerdown", (e) => {
    if (!APP.inbox.pubPopoverOpen) return;
    const picker = document.getElementById("inbox-pub-picker");
    if (picker && !picker.contains(e.target)) {
      setPubPopoverOpen(false);
    }
  });

  document.getElementById("inbox-curve-slider")?.addEventListener("change", async (e) => {
    const parsed = Number.parseInt(e.target.value, 10);
    const fallbackCurve = APP.catalog?.default_curve_position ?? DEFAULT_CURVE;
    const val = Number.isFinite(parsed)
      ? Math.max(0, Math.min(100, parsed))
      : fallbackCurve;
    APP.inbox.curve = val;
    if (APP.inbox.shuffleOrder !== null) {
      APP.inbox.shuffleOrder = null;
      updateShuffleButton();
    }
    document.getElementById("inbox-curve-val").textContent = String(val);
    await loadCatalog(val);
  });

  document.getElementById("btn-shuffle-queue")?.addEventListener("click", () => {
    toggleQueueShuffle();
  });

  document.getElementById("inbox-curve-slider")?.addEventListener("input", (e) => {
    document.getElementById("inbox-curve-val").textContent = e.target.value;
  });

  document.getElementById("auto-advance-toggle")?.addEventListener("change", (e) => {
    APP.inbox.autoAdvance = e.target.checked;
  });

  // Compare Arena toolbar
  document.querySelectorAll("[data-pool]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      APP.compare.includeLiked = btn.dataset.pool === "extended";
      renderHeaderStats();
      await loadNextPair();
    });
  });

  document
    .getElementById("compare-target-group")
    ?.addEventListener("click", async (e) => {
      const btn = e.target.closest("[data-target]");
      if (!btn) return;
      APP.compare.target = btn.dataset.target;
      await loadNextPair();
    });

  document.getElementById("btn-undo-compare")?.addEventListener("click", undoLastVote);

  document.getElementById("btn-reset-sprint")?.addEventListener("click", () => {
    APP.compare.sprintCount = 0;
    APP.compare.sprintId = `sprint_${Date.now()}`;
    renderCompareArena();
  });

  // Ranking pool toggle & JSON restore
  document.querySelectorAll("[data-rank-pool]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      APP.ranking.includeLiked = btn.dataset.rankPool === "extended";
      renderHeaderStats();
      await loadRankings();
    });
  });

  document
    .getElementById("import-backup-input")
    ?.addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      try {
        const text = await file.text();
        const parsed = JSON.parse(text);
        const res = await apiPost("/api/import/backup", parsed);
        await loadCatalog();
        await loadRankings();
        showToast(
          `Restored ${res.tracks_upserted} tracks & ${res.comparisons_imported} new comparisons`,
        );
      } catch (err) {
        showToast(`Restore failed: ${err.message}`);
      } finally {
        e.target.value = "";
      }
    });

  const confirmDlg = document.getElementById("confirm-bucket-dialog");
  document.getElementById("confirm-bucket-no")?.addEventListener("click", () => {
    closeBucketConfirm({ confirmed: false });
  });
  document
    .getElementById("confirm-bucket-yes")
    ?.addEventListener("click", async () => {
      const pending = closeBucketConfirm({ confirmed: true });
      if (pending) {
        await commitInboxBucket(pending.bucket, pending.songId);
      }
    });
  confirmDlg?.addEventListener("cancel", (e) => {
    e.preventDefault();
    closeBucketConfirm({ confirmed: false });
  });
  confirmDlg?.addEventListener("click", (e) => {
    if (e.target === confirmDlg) {
      closeBucketConfirm({ confirmed: false });
    }
  });

  // Delegated click actions across all 3 views
  document.addEventListener("click", async (e) => {
    const actionEl = e.target.closest("[data-action]");
    if (!actionEl) return;
    const action = actionEl.dataset.action;

    if (action === "switch-tab") {
      await switchTab(actionEl.dataset.tab);
      return;
    }

    if (action === "select-queue-song") {
      APP.inbox.selectedId = actionEl.dataset.songId;
      renderInboxSpotlight();
      renderInboxQueue();
      return;
    }

    if (action === "set-bucket") {
      requestInboxBucket(actionEl.dataset.bucket, actionEl);
      return;
    }

    if (action === "toggle-revisit") {
      const sid = APP.inbox.selectedId;
      const cur = APP.songsById.get(sid);
      if (!cur) return;
      const res = await apiPost("/api/track", {
        song_id: sid,
        revisit: !cur.revisit,
      });
      syncUpdatedTrackLocal(res.track);
      renderInbox();
      showToast(res.track.revisit ? "Flagged for Revisit" : "Cleared Revisit");
      return;
    }

    if (action === "capture-bookmark") {
      const sid = APP.inbox.selectedId;
      if (!sid) return;
      const inputEl = document.getElementById("inbox-start-sec");
      const manualVal = inputEl && inputEl.value !== "" ? Number(inputEl.value) : null;
      const sec =
        manualVal !== null && Number.isFinite(manualVal) && manualVal > 0
          ? Math.floor(manualVal)
          : APP.playerTimes["yt-inbox"] || 0;
      const res = await apiPost("/api/track", { song_id: sid, start_sec: sec });
      syncUpdatedTrackLocal(res.track);
      renderInboxSpotlight();
      renderInboxQueue();
      showToast(`Bookmarked highlight at ${formatSeconds(sec)}`);
      return;
    }

    if (action === "clear-bookmark") {
      const sid = APP.inbox.selectedId;
      if (!sid) return;
      const res = await apiPost("/api/track", { song_id: sid, start_sec: null });
      syncUpdatedTrackLocal(res.track);
      renderInboxSpotlight();
      renderInboxQueue();
      showToast("Cleared highlight bookmark");
      return;
    }

    if (action === "save-inbox-notes") {
      const sid = APP.inbox.selectedId;
      const notesEl = document.getElementById("inbox-notes-input");
      if (!sid || !notesEl) return;
      const res = await apiPost("/api/track", {
        song_id: sid,
        notes: notesEl.value,
      });
      syncUpdatedTrackLocal(res.track);
      if (APP.inbox.search.trim()) renderInbox();
      showToast("Saved note");
      return;
    }

    if (action === "prev-queue") {
      stepQueue(-1);
      return;
    }

    if (action === "next-queue") {
      stepQueue(1);
      return;
    }

    if (action === "cast-vote") {
      await submitVote(actionEl.dataset.outcome);
      return;
    }

    if (action === "duel-bookmark") {
      const sid = actionEl.dataset.songId;
      const frameId = actionEl.dataset.frame;
      const sec = APP.playerTimes[frameId] || 0;
      const res = await apiPost("/api/track", { song_id: sid, start_sec: sec });
      syncUpdatedTrackLocal(res.track);
      if (APP.compare.current?.left?.id === sid) APP.compare.current.left.start_sec = sec;
      if (APP.compare.current?.right?.id === sid) APP.compare.current.right.start_sec = sec;
      actionEl.textContent = `Bookmark (${formatSeconds(sec)})`;
      showToast(`Bookmarked ${res.track.name} at ${formatSeconds(sec)}`);
    }
  });

  // Inline edits inside Tab 3 (My Ranking)
  document.addEventListener("change", async (e) => {
    const target = e.target;
    const action = target.dataset?.action;
    if (!action) return;
    const sid = target.dataset.songId;
    if (!sid) return;

    if (action === "pin-rank") {
      const val = target.value === "" ? null : parseInt(target.value, 10);
      const res = await apiPost("/api/track", { song_id: sid, pinned_rank: val });
      syncUpdatedTrackLocal(res.track);
      await loadRankings();
      showToast(val ? `Pinned "${res.track.name}" to #${val}` : "Cleared pin");
      return;
    }

    if (action === "inline-bucket") {
      const res = await apiPost("/api/track", {
        song_id: sid,
        bucket: target.value,
      });
      syncUpdatedTrackLocal(res.track);
      await loadRankings();
      showToast(`Moved "${res.track.name}" → ${target.value.toUpperCase()}`);
      return;
    }

    if (action === "inline-note") {
      const res = await apiPost("/api/track", {
        song_id: sid,
        notes: target.value,
      });
      syncUpdatedTrackLocal(res.track);
      showToast("Saved note");
    }
  });

  // Keyboard shortcuts (inactive when typing inside inputs/selects)
  document.addEventListener("keydown", async (e) => {
    if (confirmDlg?.open) {
      if (!e.metaKey && !e.ctrlKey && !e.altKey) {
        const k = e.key.toLowerCase();
        if (k === "y") {
          e.preventDefault();
          const pending = closeBucketConfirm({ confirmed: true });
          if (pending) {
            await commitInboxBucket(pending.bucket, pending.songId);
          }
          return;
        }
        if (k === "n") {
          e.preventDefault();
          closeBucketConfirm({ confirmed: false });
          return;
        }
      }
      return;
    }

    if (e.key === "Escape" && APP.inbox.pubPopoverOpen) {
      e.preventDefault();
      setPubPopoverOpen(false, { restoreFocus: true });
      return;
    }

    const tag = document.activeElement?.tagName;
    if (
      tag === "INPUT" ||
      tag === "TEXTAREA" ||
      tag === "SELECT" ||
      e.metaKey ||
      e.ctrlKey ||
      e.altKey
    ) {
      return;
    }

    const key = e.key.toLowerCase();

    if (APP.tab === "inbox") {
      if (key === "5") {
        e.preventDefault();
        requestInboxBucket("soty");
      } else if (key === "4") {
        e.preventDefault();
        requestInboxBucket("loved");
      } else if (key === "3") {
        e.preventDefault();
        requestInboxBucket("liked");
      } else if (key === "2") {
        e.preventDefault();
        requestInboxBucket("meh");
      } else if (key === "1") {
        e.preventDefault();
        requestInboxBucket("nope");
      } else if (key === "r") {
        e.preventDefault();
        document.querySelector("[data-action='toggle-revisit']")?.click();
      } else if (key === "c") {
        e.preventDefault();
        document.querySelector("[data-action='capture-bookmark']")?.click();
      } else if (key === "j") {
        e.preventDefault();
        stepQueue(1);
      } else if (key === "k") {
        e.preventDefault();
        stepQueue(-1);
      }
      return;
    }

    if (APP.tab === "compare") {
      if (key === "1" || e.key === "ArrowLeft") {
        e.preventDefault();
        await submitVote("a");
      } else if (key === "2" || e.key === "ArrowRight") {
        e.preventDefault();
        await submitVote("b");
      } else if (key === "t" || e.key === "ArrowDown") {
        e.preventDefault();
        await submitVote("tie");
      } else if (key === "s") {
        e.preventDefault();
        await submitVote("skip");
      } else if (key === "z") {
        e.preventDefault();
        await undoLastVote();
      }
    }
  });
}

async function init() {
  wireEvents();
  try {
    await loadCatalog();
  } catch (err) {
    console.error(err);
    showToast(`Failed to load catalog: ${err.message}`);
  }
}

init();
