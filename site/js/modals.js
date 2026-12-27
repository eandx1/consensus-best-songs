/**
 * Modal renderers (Tune + SVG curve/equalizer, Live-Tune Bar, Reviews, Ranking Details,
 * YouTube playlist, CSV export, and About sources tables).
 */

import {
  CLUSTER_ORDER,
  CONFIG_BOUNDS,
  CONSENSUS_SNAP,
  CONVICTION_SNAP,
  CURVE_DETENTS,
  TOLERANCE,
  applyCurveDetent,
  clamp,
  cloneConfig,
  computeRangePct,
  escapeCSVField,
  escapeHtml,
  formatCurveNumber,
  formatRankValue,
  hasShadowRank,
  isValidIsrc,
  parseBoolQueryParam,
  renderClusterIcon,
  renderGhostIcon,
  safeExternalUrl,
  toSourceSlug,
} from "./utils.js";
import { RankingEngine } from "./ranking.js";
import {
  APP_DATA,
  STATE,
  UI,
  hasActiveViewFilters,
  openModalDialog,
  pointerRawCurveValue,
  syncRangeFill,
} from "./state.js";
import {
  clearCopyLinkFeedback,
  clearCopySongLinkFeedback,
  debouncedUpdateURL,
  isRankingCustomized,
  summarizeCustomRanking,
  updateURL,
} from "./url-state.js";
import { renderYearInDataModal } from "./year-in-data.js";
import { render } from "../app.js";

let activeCurveDrag = null;

export function syncTunedBannerUI(customized = isRankingCustomized()) {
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

export function updateTuneIndicators() {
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

export function syncLiveTuneBarUI(customized = isRankingCustomized()) {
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

export function formatModalSongSubtitleHtml(song) {
  return `<span class="modal-song-rank">#${song.rank}</span> · ${escapeHtml(song.name)} — ${escapeHtml(song.artist)}`;
}

export function showReviews(idx, targetSource = null) {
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

export function showStats(idx) {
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

export function mountCurveVisualizations(initialCurvePosition) {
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

export function buildCurveHelperHtml(curvePosition) {
  const info = RankingEngine.describeCurve(curvePosition);
  const pct10Str = formatCurvePct(RankingEngine.curveWeight(10, curvePosition));
  return `Mode: <strong>${escapeHtml(info.label)}</strong> <span class="slider-helper-sep" aria-hidden="true">·</span> <span class="slider-helper-example">A #10 pick counts for ${escapeHtml(pct10Str)} of a #1</span>`;
}

export function renderSettingsUI() {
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

export function updateSetting(category, key, rawValue, idBase = null) {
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

export function getExportEmptyStateMessage() {
  const viewFilteredOnly =
    STATE.rankedSongs.length > 0 && hasActiveViewFilters();
  return viewFilteredOnly
    ? "No songs match your search or filters. Clear or adjust your search, Genre, or List filters first."
    : "No songs match your current filters. Adjust Song Filters in Tune Ranking first.";
}

export function renderYouTubeUI(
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

export function renderDownloadUI(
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

export function downloadCSV(count) {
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

export function populateSourcesTables() {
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

export function syncLiveBarVisibility() {
  const isYearData = STATE.activeView === "year-data";
  const showBar = Boolean(STATE.liveBarOpen && !isYearData);
  if (UI.liveBar) UI.liveBar.hidden = !showBar;
  document.body.classList.toggle("live-bar-open", showBar);
  if (showBar) syncLiveTuneBarUI();
}

export function setLiveBarOpen(open) {
  STATE.liveBarOpen = Boolean(open);
  syncLiveBarVisibility();
}

export function resetAllToDefaults() {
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

export function isCurveRangeInput(el) {
  return Boolean(
    el &&
      el.tagName === "INPUT" &&
      el.type === "range" &&
      (el.id === "live-curve-slider" ||
        (el.dataset.category === "ranking" &&
          el.dataset.key === "curve_position")),
  );
}

export function resolveCurveInputVal(slider) {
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

export function wireTuneAndModalEvents() {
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
