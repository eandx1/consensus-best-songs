/**
 * Year in Data summary computation, 1:1 HTML renderer (matching site_shells.py),
 * cross_year.json sidecar loader, and #ranking-view <-> #year-data-view navigation.
 */

import {
  CONSENSUS_SNAP,
  CONVICTION_SNAP,
  INITIAL_DISPLAY_LIMIT,
  TOLERANCE,
  artistGroupKey,
  cloneConfig,
  codepointCmp,
  escapeHtml,
  formatRankValue,
  isValidIsrc,
  jsRound,
  pickPrimaryArtistDisplayName,
  renderClusterIcon,
  splitSongGenres,
} from "./utils.js";
import { RankingEngine } from "./ranking.js";
import { APP_DATA, STATE, UI } from "./state.js";
import {
  saveHistoryScrollPosition,
  syncDocumentMeta,
  updateURL,
} from "./url-state.js";
import { syncPlayerDisplayMode } from "./player.js";
import {
  renderSettingsUI,
  syncLiveBarVisibility,
  updateSetting,
} from "./modals.js";
import { closeFilterPopover, render } from "../app.js";

export function ensureCrossYearSidecar(targetYear = APP_DATA?.year) {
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

export function computeCrossYearSplits(rankedCons, consMap) {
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

export function computeYearInDataSummary() {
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

export function renderYearDataPubRow(pub) {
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

export function renderYearInDataModal() {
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

export function syncYearSwitcherHrefs(isYearData = STATE.activeView === "year-data") {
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

export function setViewMode(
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

export function handleYearDataModalAction(actionEl) {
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
