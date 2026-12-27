/**
 * Pure Client-Side Ranking Engine (Strict 1:1 Parity with consensus_songs.ranking).
 * Zero DOM dependencies — safe to import directly in Node or browser ES modules.
 */

import {
  ARTIST_BOOST_DECAY,
  ARTIST_BOOST_WEIGHT,
  CONFIG_BOUNDS,
  CONSENSUS_SNAP,
  artistGroupKey,
  clamp,
  codepointCmp,
  compareSongItems,
  hasShadowRank,
  jsRound,
  normalizeSearchText,
  splitSongGenres,
} from "./utils.js";

export const RankingEngine = {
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
