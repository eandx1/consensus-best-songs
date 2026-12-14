(() => {
  "use strict";

  const CONSENSUS_SNAP = 30;
  const CONVICTION_SNAP = 75;
  const EQUALIZER_RANKS = [1, 2, 3, 5, 10, 20, 50, 100];

  // Exact 1:1 curve math from site/app.js & consensus_songs.ranking
  function clamp(val, min, max) {
    return Math.min(max, Math.max(min, val));
  }

  function curveWeight(rank, curvePosition = CONSENSUS_SNAP) {
    const r = Math.max(1.0, Number(rank));
    if (r === 1.0) return 1.0;

    const t = clamp(Number(curvePosition), 0.0, 100.0);
    if (t <= 30.0) {
      const k = 50.0 - t;
      return (1.0 + k) / (r + k);
    }
    if (t <= 60.0) {
      const alpha = (t - 30.0) / 30.0;
      const wConsensus = 21.0 / (r + 20.0);
      const wMildConv = Math.pow(r, -0.55);
      return Math.pow(wConsensus, 1.0 - alpha) * Math.pow(wMildConv, alpha);
    }

    const u = (t - 60.0) / 40.0;
    const p = 0.55 + 0.35 * u + 0.95 * (u * u);
    return Math.pow(r, -p);
  }

  function describeCurve(curvePosition) {
    const t = clamp(Number(curvePosition), 0.0, 100.0);
    let label = "Balanced Blend";
    if (t <= 10) label = "Ultra-Broad Consensus";
    else if (t <= 27) label = "Broad Consensus";
    else if (t <= 33) label = "Consensus";
    else if (t <= 55) label = "Balanced Blend";
    else if (t <= 71) label = "Mild Conviction";
    else if (t <= 78) label = "Conviction";
    else if (t <= 89) label = "High Conviction";
    else label = "Pure #1 Obsession";
    return label;
  }

  function describeFormula(t) {
    if (t <= 30) {
      const k = (50 - t).toFixed(0);
      return `Hyperbolic consensus regime: W(r) = ${Number(k) + 1} / (r + ${k})`;
    }
    if (t <= 60) {
      const pct = Math.round(((t - 30) / 30) * 100);
      return `Geometric blend (${100 - pct}% hyperbolic K=20 · ${pct}% power-law P=0.55)`;
    }
    const u = (t - 60) / 40;
    const p = (0.55 + 0.35 * u + 0.95 * u * u).toFixed(3);
    return `Power-law conviction regime: W(r) = r^(−${p})`;
  }

  function formatPct(w) {
    const pct = w * 100;
    if (pct >= 99.95) return "100%";
    if (pct >= 9.95) return `${Math.round(pct)}%`;
    if (pct >= 0.05) return `${pct.toFixed(1)}%`;
    return "<0.1%";
  }

  function formatMult(mult) {
    if (mult >= 100) return `${Math.round(mult)}×`;
    return `${mult.toFixed(1)}×`;
  }

  // Exact 2026 full-board ranks (out of 984 songs) & raw scores across t = 0..100
  const MAX_RAW_BY_T = [
    11.0467, 11.0258, 11.0042, 10.9821, 10.9592, 10.9356, 10.9112, 10.8861, 10.8601, 10.8332,
    10.8054, 10.7766, 10.7467, 10.7158, 10.6836, 10.6501, 10.6154, 10.5791, 10.5414, 10.5019,
    10.4607, 10.4177, 10.3725, 10.3251, 10.2753, 10.2229, 10.1677, 10.1093, 10.0476, 9.982,
    9.9124, 9.7445, 9.5808, 9.4211, 9.2652, 9.1132, 8.9649, 8.8202, 8.679, 8.5412,
    8.4067, 8.2755, 8.1474, 8.0225, 7.9005, 7.7814, 7.6652, 7.5517, 7.4409, 7.3328,
    7.2272, 7.1242, 7.0235, 6.9253, 6.8293, 6.7356, 6.644, 6.5547, 6.4674, 6.3821,
    6.2988, 6.2428, 6.181, 6.1136, 6.0412, 5.9641, 5.8828, 5.7978, 5.7095, 5.6184,
    5.525, 5.4297, 5.3329, 5.2351, 5.1367, 5.0381, 4.9396, 4.8416, 4.7443, 4.6481,
    4.5532, 4.4599, 4.3684, 4.2788, 4.1912, 4.106, 4.023, 3.9425, 3.8645, 3.789,
    3.7161, 3.6458, 3.5781, 3.5131, 3.4506, 3.3906, 3.3332, 3.2782, 3.2257, 3.1755,
    3.1275,
  ];

  const REAL_2026_MOVERS = [
    {
      label: "Madonna — Danceteria",
      note: "11 lists · best #3 (zero #1s)",
      boardRanks: [5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,6,6,7,7,7,7,7,8,8,8,8,9,9,9,9,9,9,10,10,10,11,11,11,11,11,11,11,11,12,13,13,15,15,15,16,18,19,20,22,22,25,25,25,25,25,26,26,27,27,28,31,31,31,32,33,35,36],
      rawScores: [6.1027,6.076,6.0486,6.0205,5.9915,5.9618,5.9312,5.8998,5.8674,5.8341,5.7997,5.7643,5.7278,5.69,5.6511,5.6108,5.5691,5.5259,5.4812,5.4348,5.3867,5.3367,5.2846,5.2305,5.174,5.1151,5.0536,4.9892,4.9217,4.8509,4.7765,4.6462,4.5197,4.3968,4.2773,4.1613,4.0485,3.939,3.8325,3.7291,3.6286,3.5309,3.436,3.3438,3.2541,3.167,3.0823,3.0,2.92,2.8423,2.7667,2.6932,2.6218,2.5524,2.4849,2.4193,2.3555,2.2935,2.2332,2.1746,2.1176,2.074,2.0261,1.9743,1.9191,1.8609,1.8002,1.7373,1.6728,1.6071,1.5405,1.4735,1.4066,1.3399,1.2739,1.2089,1.145,1.0826,1.0219,0.9629,0.906,0.8511,0.7983,0.7478,0.6995,0.6535,0.6098,0.5684,0.5291,0.4921,0.4571,0.4242,0.3934,0.3644,0.3373,0.3119,0.2882,0.2661,0.2455,0.2263,0.2084],
    },
    {
      label: "Yung Miami — Spend Dat",
      note: "9 lists · best #3 (zero #1s)",
      boardRanks: [6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,6,7,7,7,8,8,8,8,8,8,8,9,9,9,9,10,10,10,10,10,10,9,9,9,10,10,10,10,10,10,10,10,10,10,11,11,13,14,14,14,17,18,19,20,21,21,23,24,24,24,24,25,25,25,25,25,26,30,30,30,30],
      rawScores: [5.7572,5.7358,5.7138,5.6912,5.6679,5.6438,5.6191,5.5935,5.5672,5.54,5.5119,5.4828,5.4527,5.4216,5.3894,5.356,5.3213,5.2853,5.2479,5.209,5.1686,5.1264,5.0824,5.0365,4.9885,4.9382,4.8855,4.8303,4.7722,4.711,4.6465,4.5239,4.4046,4.2886,4.1759,4.0662,3.9596,3.8559,3.7551,3.6571,3.5618,3.469,3.3789,3.2912,3.2059,3.1229,3.0422,2.9637,2.8873,2.813,2.7407,2.6704,2.602,2.5355,2.4707,2.4077,2.3464,2.2868,2.2287,2.1722,2.1172,2.0774,2.0336,1.986,1.9352,1.8815,1.8252,1.7667,1.7064,1.6448,1.5821,1.5188,1.4551,1.3915,1.3281,1.2654,1.2035,1.1426,1.0831,1.0249,0.9684,0.9137,0.8607,0.8097,0.7607,0.7137,0.6687,0.6258,0.5849,0.5461,0.5092,0.4744,0.4414,0.4103,0.381,0.3534,0.3275,0.3032,0.2804,0.2591,0.2392],
    },
    {
      label: "Drake — Janice STFU",
      note: "8 lists · incl. #1 & #2",
      boardRanks: [8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,7,7,7,7,7,7,6,6,6,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,5,4,4,4,4,4,4,4,4,4,4,4,4,5,5,5,5,5,6,7,7,7,7,7,7,7],
      rawScores: [5.3148,5.2936,5.2719,5.2496,5.2267,5.2033,5.1792,5.1544,5.129,5.1028,5.0759,5.0482,5.0197,4.9904,4.9601,4.929,4.8968,4.8635,4.8292,4.7937,4.757,4.7189,4.6795,4.6387,4.5962,4.5521,4.5063,4.4585,4.4087,4.3567,4.3023,4.2156,4.1313,4.0493,3.9696,3.8921,3.8167,3.7434,3.6721,3.6027,3.5352,3.4696,3.4058,3.3436,3.2832,3.2244,3.1672,3.1115,3.0574,3.0047,2.9533,2.9034,2.8548,2.8075,2.7614,2.7166,2.6729,2.6304,2.589,2.5487,2.5095,2.4786,2.4446,2.408,2.369,2.3278,2.2849,2.2405,2.195,2.1486,2.1016,2.0544,2.0072,1.9602,1.9136,1.8677,1.8225,1.7783,1.7352,1.6933,1.6526,1.6133,1.5753,1.5387,1.5036,1.4698,1.4375,1.4065,1.3769,1.3486,1.3216,1.2959,1.2713,1.2479,1.2256,1.2044,1.1841,1.1648,1.1464,1.1289,1.1122],
    },
    {
      label: "Jump Source — Shattered",
      note: "5 lists · incl. #1, #2, #3",
      boardRanks: [27,27,27,27,27,27,26,26,25,25,25,25,25,24,24,24,24,24,24,24,24,24,24,24,23,23,23,23,23,23,23,21,20,19,19,19,19,18,18,18,18,18,16,16,16,16,16,12,12,12,12,12,12,11,11,11,11,11,11,11,11,11,11,11,9,9,9,9,9,9,9,9,9,9,9,9,8,8,8,8,7,7,5,5,5,5,5,5,4,4,4,4,4,4,4,4,4,4,4,4,4],
      rawScores: [3.135,3.126,3.1169,3.1075,3.098,3.0884,3.0785,3.0685,3.0582,3.0477,3.037,3.0261,3.015,3.0036,2.9919,2.98,2.9678,2.9553,2.9426,2.9295,2.916,2.9022,2.888,2.8735,2.8585,2.843,2.8271,2.8106,2.7936,2.776,2.7578,2.7255,2.6938,2.6626,2.6321,2.6021,2.5727,2.5439,2.5156,2.4878,2.4605,2.4337,2.4074,2.3816,2.3563,2.3315,2.307,2.2831,2.2595,2.2364,2.2137,2.1914,2.1695,2.148,2.1269,2.1062,2.0858,2.0658,2.0462,2.0268,2.0079,1.9932,1.9771,1.9597,1.9409,1.9211,1.9003,1.8787,1.8563,1.8332,1.8097,1.7858,1.7615,1.7371,1.7125,1.6879,1.6632,1.6386,1.6142,1.5899,1.5658,1.5419,1.5183,1.4949,1.4719,1.4492,1.4268,1.4048,1.3831,1.3618,1.3409,1.3204,1.3003,1.2806,1.2613,1.2425,1.2241,1.2061,1.1886,1.1716,1.155],
    },
    {
      label: "Kelela — idea 1",
      note: "5 lists · incl. one #1",
      boardRanks: [24,24,24,24,24,24,24,24,24,24,24,24,24,25,25,25,25,25,25,25,25,25,25,25,25,25,25,25,25,25,25,25,25,25,25,24,24,24,24,23,22,20,20,20,20,20,20,20,20,20,20,20,20,20,20,19,19,19,18,17,17,16,16,16,15,15,15,15,15,15,15,15,15,15,14,13,11,11,11,11,11,11,11,11,10,10,10,10,10,10,9,9,9,9,9,9,9,9,9,9,9],
      rawScores: [3.2174,3.2033,3.1888,3.1739,3.1586,3.1429,3.1267,3.1101,3.0929,3.0753,3.0571,3.0384,3.0191,2.9992,2.9787,2.9574,2.9355,2.9128,2.8894,2.8651,2.84,2.8139,2.7869,2.7588,2.7297,2.6994,2.6678,2.635,2.6008,2.5651,2.5278,2.4779,2.4296,2.3828,2.3376,2.2939,2.2516,2.2106,2.171,2.1328,2.0957,2.0599,2.0252,1.9917,1.9593,1.9279,1.8976,1.8682,1.8398,1.8124,1.7858,1.7601,1.7353,1.7112,1.688,1.6655,1.6437,1.6227,1.6023,1.5826,1.5636,1.547,1.529,1.5096,1.4891,1.4676,1.4454,1.4227,1.3996,1.3764,1.3532,1.3302,1.3076,1.2854,1.2638,1.243,1.223,1.2039,1.1858,1.1686,1.1525,1.1374,1.1233,1.1103,1.0983,1.0873,1.0772,1.0681,1.0598,1.0524,1.0457,1.0397,1.0344,1.0297,1.0255,1.0219,1.0187,1.0159,1.0135,1.0114,1.0096],
    },
    {
      label: "Mon Laferte — No Le Regales Tu Corazón",
      note: "1 list · Rolling Stone #1",
      boardRanks: [157,155,154,152,150,150,148,144,144,143,139,137,133,133,132,132,129,127,125,124,122,118,118,116,112,112,110,108,102,100,100,96,91,89,87,84,83,79,77,74,73,68,68,66,62,61,59,56,53,50,49,48,46,45,43,40,40,40,37,37,37,35,35,33,31,28,28,26,25,25,22,21,20,20,20,18,18,18,18,16,15,13,13,12,12,12,12,12,12,11,11,11,10,10,10,10,10,10,10,10,10],
      rawScores: [1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1,1],
    },
  ];

  // SVG Curve Builder (supports log-rank and linear-rank X axes)
  const SVG_NS = "http://www.w3.org/2000/svg";

  function createSvgEl(tag, attrs = {}) {
    const el = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) {
      el.setAttribute(k, String(v));
    }
    return el;
  }

  function initCurvePlot(svgEl, { mode = "log", compact = false } = {}) {
    const width = 480;
    const height = compact ? 148 : 172;
    const padLeft = 40;
    const padRight = 22;
    const padTop = 22;
    const padBottom = compact ? 24 : 28;
    const plotW = width - padLeft - padRight;
    const plotH = height - padTop - padBottom;

    const xForRank = (r) => {
      if (mode === "log") {
        return padLeft + (Math.log(r) / Math.log(100)) * plotW;
      }
      return padLeft + ((r - 1) / 99) * plotW;
    };

    const yForWeight = (w) => padTop + (1 - clamp(w, 0, 1)) * plotH;

    // Sample ranks densely near #1 so curves never look faceted
    const sampleRanks = [];
    if (mode === "log") {
      for (let i = 0; i <= 80; i++) {
        sampleRanks.push(Math.pow(100, i / 80));
      }
    } else {
      for (let r = 1; r <= 20; r += 0.5) sampleRanks.push(r);
      for (let r = 21; r <= 100; r += 1) sampleRanks.push(r);
    }

    const buildLinePath = (t) =>
      sampleRanks
        .map((r, i) => {
          const x = xForRank(r).toFixed(1);
          const y = yForWeight(curveWeight(r, t)).toFixed(1);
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

    // Gradient definition
    const gradId = `area-grad-${svgEl.id}`;
    const defs = createSvgEl("defs");
    const grad = createSvgEl("linearGradient", {
      id: gradId,
      x1: "0",
      y1: "0",
      x2: "0",
      y2: "1",
    });
    grad.appendChild(
      createSvgEl("stop", {
        offset: "0%",
        "stop-color": "#60a5fa",
        "stop-opacity": "0.34",
      }),
    );
    grad.appendChild(
      createSvgEl("stop", {
        offset: "100%",
        "stop-color": "#2563eb",
        "stop-opacity": "0.02",
      }),
    );
    defs.appendChild(grad);
    svgEl.appendChild(defs);

    // Horizontal Y gridlines (0%, 50%, 100%)
    const yTicks = [0, 0.5, 1.0];
    for (const yv of yTicks) {
      const y = yForWeight(yv).toFixed(1);
      svgEl.appendChild(
        createSvgEl("line", {
          x1: padLeft,
          y1: y,
          x2: width - padRight,
          y2: y,
          stroke: yv === 0 ? "#364359" : "#242e3f",
          "stroke-width": "1",
        }),
      );
      const lbl = createSvgEl("text", {
        x: padLeft - 6,
        y: Number(y) + 3.5,
        "text-anchor": "end",
        fill: "#98a8be",
        "font-size": "10",
        "font-family": "ui-monospace, SFMono-Regular, Menlo, monospace",
      });
      lbl.textContent = `${Math.round(yv * 100)}%`;
      svgEl.appendChild(lbl);
    }

    // Vertical X gridlines & rank tick labels
    const xTicks =
      mode === "log" ? [1, 2, 3, 5, 10, 20, 50, 100] : [1, 10, 25, 50, 75, 100];
    for (const r of xTicks) {
      const x = xForRank(r).toFixed(1);
      svgEl.appendChild(
        createSvgEl("line", {
          x1: x,
          y1: padTop,
          x2: x,
          y2: padTop + plotH,
          stroke: "#1e2736",
          "stroke-width": "1",
        }),
      );
      const lbl = createSvgEl("text", {
        x,
        y: padTop + plotH + 16,
        "text-anchor": "middle",
        fill: "#98a8be",
        "font-size": "10.5",
        "font-weight": r === 1 || r === 10 || r === 50 ? "700" : "500",
        "font-family": "ui-monospace, SFMono-Regular, Menlo, monospace",
      });
      lbl.textContent = `#${r}`;
      svgEl.appendChild(lbl);
    }

    // Active filled area (below ghost lines)
    const areaPath = createSvgEl("path", {
      fill: `url(#${gradId})`,
    });
    svgEl.appendChild(areaPath);

    // Ghost reference curves: Consensus (30) & Conviction (75)
    const ghostCons = createSvgEl("path", {
      d: buildLinePath(CONSENSUS_SNAP),
      fill: "none",
      stroke: "#94a3b8",
      "stroke-width": "1.5",
      "stroke-dasharray": "4 4",
      opacity: "0.55",
    });
    const ghostConv = createSvgEl("path", {
      d: buildLinePath(CONVICTION_SNAP),
      fill: "none",
      stroke: "#f59e0b",
      "stroke-width": "1.5",
      "stroke-dasharray": "4 4",
      opacity: "0.55",
    });
    svgEl.appendChild(ghostCons);
    svgEl.appendChild(ghostConv);

    // Active stroke path
    const activeLine = createSvgEl("path", {
      fill: "none",
      stroke: "#60a5fa",
      "stroke-width": "2.6",
      "stroke-linecap": "round",
      "stroke-linejoin": "round",
    });
    svgEl.appendChild(activeLine);

    // Callout dots + value labels riding on the curve
    const calloutRanks = mode === "log" ? [1, 2, 10, 50] : [1, 10, 25, 50, 100];
    const callouts = calloutRanks.map((r) => {
      const dot = createSvgEl("circle", {
        cx: xForRank(r).toFixed(1),
        cy: yForWeight(1).toFixed(1),
        r: r === 1 ? "3.8" : "4.2",
        fill: "#11151c",
        stroke: "#93c5fd",
        "stroke-width": "2.2",
      });
      const text = createSvgEl("text", {
        x: xForRank(r).toFixed(1),
        y: yForWeight(1) - 8,
        "text-anchor": r === 1 ? "start" : r === 100 ? "end" : "middle",
        fill: "#e2e8f0",
        "font-size": "10.5",
        "font-weight": "700",
        "font-family": "ui-monospace, SFMono-Regular, Menlo, monospace",
      });
      svgEl.appendChild(dot);
      svgEl.appendChild(text);
      return { rank: r, dot, text };
    });

    return function update(t) {
      areaPath.setAttribute("d", buildAreaPath(t));
      activeLine.setAttribute("d", buildLinePath(t));
      ghostCons.setAttribute("opacity", Math.abs(t - CONSENSUS_SNAP) < 0.5 ? "0.15" : "0.55");
      ghostConv.setAttribute("opacity", Math.abs(t - CONVICTION_SNAP) < 0.5 ? "0.15" : "0.55");

      for (const c of callouts) {
        const w = curveWeight(c.rank, t);
        const y = yForWeight(w);
        c.dot.setAttribute("cy", y.toFixed(1));
        c.text.setAttribute("y", Math.max(12, y - 8).toFixed(1));
        c.text.textContent = c.rank === 1 ? "" : formatPct(w);
      }
    };
  }

  // Initialize Option 3: 8-Bar Equalizer DOM once
  function initEqualizer(containerEl) {
    containerEl.innerHTML = "";
    const cols = EQUALIZER_RANKS.map((rank) => {
      const basePct = curveWeight(rank, CONSENSUS_SNAP) * 100;
      const col = document.createElement("div");
      col.className = "eq-col";
      col.dataset.rank = String(rank);
      col.setAttribute("role", "listitem");

      const pctEl = document.createElement("span");
      pctEl.className = "eq-pct";

      const track = document.createElement("div");
      track.className = "eq-track";

      const bar = document.createElement("div");
      bar.className = "eq-bar";

      const notch = document.createElement("div");
      notch.className = "eq-baseline-notch";
      notch.style.bottom = `${basePct.toFixed(1)}%`;
      notch.title = `Consensus (30) baseline: ${Math.round(basePct)}%`;

      track.appendChild(bar);
      if (rank > 1) track.appendChild(notch);

      const rankEl = document.createElement("span");
      rankEl.className = "eq-rank";
      rankEl.textContent = `#${rank}`;

      col.appendChild(pctEl);
      col.appendChild(track);
      col.appendChild(rankEl);
      containerEl.appendChild(col);
      return { rank, pctEl, bar };
    });

    return function update(t) {
      for (const c of cols) {
        const w = curveWeight(c.rank, t);
        c.pctEl.textContent = formatPct(w);
        c.bar.style.height = `${Math.max(1.2, w * 100).toFixed(1)}%`;
      }
    };
  }

  function buildEquivalenceInlineHtml(t) {
    const mult2 = 1 / curveWeight(2, t);
    const mult10 = 1 / curveWeight(10, t);
    const mult20 = 1 / curveWeight(20, t);
    if (t >= 80) {
      return `<span><strong>1 × #1 pick</strong> equals:</span><span><strong>${formatMult(mult2)}</strong> #2 picks · <strong>${formatMult(mult10)}</strong> #10 picks · <strong>${formatMult(mult20)}</strong> #20 picks</span>`;
    }
    return `<span><strong>1 × #1 pick</strong> equals:</span><span><strong>${formatMult(mult10)}</strong> #10 picks · <strong>${formatMult(mult20)}</strong> #20 picks</span>`;
  }

  function renderChipsHtml(mult) {
    const maxVisible = 14;
    const fullCount = Math.floor(mult);
    const rem = mult - fullCount;
    const shownFull = Math.min(fullCount, maxVisible);
    let html = "";
    for (let i = 0; i < shownFull; i++) {
      html += `<span class="pick-chip"></span>`;
    }
    if (fullCount < maxVisible && rem >= 0.15) {
      const wPx = Math.max(4, Math.round(14 * rem));
      html += `<span class="pick-chip pick-chip-frac" style="width:${wPx}px"></span>`;
    }
    if (mult > maxVisible) {
      html += `<span class="chip-overflow">+${formatMult(mult - maxVisible)} more</span>`;
    }
    return html;
  }

  function updateOption4(equivEl, duelEl, t) {
    const tiers = [
      { rank: 2, mult: 1 / curveWeight(2, t) },
      { rank: 10, mult: 1 / curveWeight(10, t) },
      { rank: 20, mult: 1 / curveWeight(20, t) },
    ];
    equivEl.innerHTML = `
      <div class="equiv-heading">To match <strong>1 × #1 pick</strong>, a song needs:</div>
      ${tiers
        .map(
          (tr) => `
        <div class="equiv-row">
          <span class="equiv-mult">${formatMult(tr.mult)} #${tr.rank}</span>
          <div class="chip-strip" aria-hidden="true">${renderChipsHtml(tr.mult)}</div>
        </div>
      `,
        )
        .join("")}
    `;

    // Archetype Duel: Song A (5 x #12 picks) vs Song B (1 x #1 + 1 x #8 pick)
    const scoreA = 5 * curveWeight(12, t);
    const scoreB = 1.0 + curveWeight(8, t);
    const maxScore = Math.max(scoreA, scoreB, 0.01);
    const aLeads = scoreA >= scoreB;
    const winnerText =
      Math.abs(scoreA - scoreB) < 0.02
        ? "Virtual Tie"
        : aLeads
          ? "Broad Consensus Leads"
          : "#1 Passion Leads";

    duelEl.innerHTML = `
      <div class="duel-header">
        <span>Archetype Crossover (flips at t ≈ 57)</span>
        <span class="duel-winner-badge">${winnerText}</span>
      </div>
      <div class="duel-row">
        <div class="duel-row-top">
          <span class="duel-name ${aLeads ? "is-leading" : ""}">Song A · Five #12 picks (0 top-10s)</span>
          <span class="duel-score">${scoreA.toFixed(2)} pts</span>
        </div>
        <div class="duel-bar-track">
          <div class="duel-bar-fill ${aLeads ? "is-leading" : ""}" style="width:${((scoreA / maxScore) * 100).toFixed(1)}%"></div>
        </div>
      </div>
      <div class="duel-row">
        <div class="duel-row-top">
          <span class="duel-name ${!aLeads ? "is-leading" : ""}">Song B · One #1 pick + one #8 pick</span>
          <span class="duel-score">${scoreB.toFixed(2)} pts</span>
        </div>
        <div class="duel-bar-track">
          <div class="duel-bar-fill ${!aLeads ? "is-leading" : ""}" style="width:${((scoreB / maxScore) * 100).toFixed(1)}%"></div>
        </div>
      </div>
    `;
  }

  function updateRealMovers(containerEl, t) {
    const idx = Math.round(clamp(t, 0, 100));
    const maxBoardRaw = MAX_RAW_BY_T[idx] || 1;
    const rows = REAL_2026_MOVERS.map((song) => {
      const rankNow = song.boardRanks[idx];
      const rankDefault = song.boardRanks[CONSENSUS_SNAP];
      const delta = rankDefault - rankNow; // positive = moved UP the board
      const rawNow = song.rawScores[idx];
      const normPct = (rawNow / maxBoardRaw) * 100;
      return { ...song, rankNow, rankDefault, delta, rawNow, normPct };
    }).sort((a, b) => a.rankNow - b.rankNow);

    containerEl.innerHTML = rows
      .map((r) => {
        let deltaClass = "delta-flat";
        let deltaText = "— vs 30";
        if (r.delta > 0) {
          deltaClass = "delta-up";
          deltaText = `▲ +${r.delta}`;
        } else if (r.delta < 0) {
          deltaClass = "delta-down";
          deltaText = `▼ ${r.delta}`;
        }
        return `
          <div class="mover-row">
            <div class="mover-top">
              <div class="mover-rank-group">
                <span class="mover-board-rank">#${r.rankNow}</span>
                <span class="mover-title">${r.label}</span>
              </div>
              <span class="mover-delta ${deltaClass}" title="Rank change relative to Consensus (30), where this song is #${r.rankDefault}">${deltaText}</span>
            </div>
            <div class="mover-meta">
              <span>${r.note}</span>
              <span>${r.normPct.toFixed(1)}% of #1 song (${r.rawNow.toFixed(2)} raw)</span>
            </div>
            <div class="mover-bar-track">
              <div class="mover-bar-fill" style="width:${Math.max(2, r.normPct).toFixed(1)}%"></div>
            </div>
          </div>
        `;
      })
      .join("");
  }

  // Wire up page
  const masterSlider = document.getElementById("master-curve-slider");
  const mockupSlider = document.getElementById("mockup-curve-slider");
  const masterKbd = document.getElementById("master-curve-kbd");
  const mockupKbd = document.getElementById("mockup-curve-kbd");
  const mockupLabel = document.getElementById("mockup-slider-label");
  const regimeLabelEl = document.getElementById("master-regime-label");
  const formulaReadoutEl = document.getElementById("master-formula-readout");
  const equivCaption1 = document.getElementById("equiv-caption-1");
  const equivCaption2 = document.getElementById("equiv-caption-2");
  const mockupHelperLine = document.getElementById("mockup-helper-line");
  const equivBlocksEl = document.getElementById("equiv-blocks");
  const duelBoxEl = document.getElementById("duel-box");
  const realMoversEl = document.getElementById("real-movers-list");
  const stageEl = document.getElementById("viz-stage");

  const updateLogPlot = initCurvePlot(document.getElementById("svg-log-curve"), {
    mode: "log",
  });
  const updateLinearPlot = initCurvePlot(document.getElementById("svg-linear-curve"), {
    mode: "linear",
  });
  const updateMockupPlot = initCurvePlot(document.getElementById("svg-mockup-curve"), {
    mode: "log",
    compact: true,
  });
  const updateEqualizer = initEqualizer(document.getElementById("equalizer-bars"));

  function setCurve(rawVal) {
    const t = Math.round(clamp(Number(rawVal), 0, 100));
    masterSlider.value = String(t);
    mockupSlider.value = String(t);
    masterKbd.textContent = String(t);
    mockupKbd.textContent = String(t);
    mockupLabel.classList.toggle("customized", t !== CONSENSUS_SNAP);

    const regime = describeCurve(t);
    regimeLabelEl.textContent = regime;

    const w2 = formatPct(curveWeight(2, t));
    const w10 = formatPct(curveWeight(10, t));
    const w50 = formatPct(curveWeight(50, t));
    formulaReadoutEl.innerHTML = `
      <span>${describeFormula(t)}</span>
      <span>#2 = <strong>${w2}</strong> · #10 = <strong>${w10}</strong> · #50 = <strong>${w50}</strong></span>
    `;

    document.querySelectorAll("[data-snap]").forEach((btn) => {
      const snapVal = Number(btn.dataset.snap);
      btn.classList.toggle("active", snapVal === t);
    });

    updateLogPlot(t);
    updateLinearPlot(t);
    updateMockupPlot(t);
    updateEqualizer(t);

    const eqHtml = buildEquivalenceInlineHtml(t);
    equivCaption1.innerHTML = eqHtml;
    equivCaption2.innerHTML = eqHtml;

    const mult10 = formatMult(1 / curveWeight(10, t));
    const mult20 = formatMult(1 / curveWeight(20, t));
    mockupHelperLine.innerHTML = `<strong>${regime}</strong> · 1 × #1 pick ≈ <strong>${mult10}</strong> #10 picks (or <strong>${mult20}</strong> #20 picks).`;

    updateOption4(equivBlocksEl, duelBoxEl, t);
    updateRealMovers(realMoversEl, t);
  }

  masterSlider.addEventListener("input", (e) => setCurve(e.target.value));
  mockupSlider.addEventListener("input", (e) => setCurve(e.target.value));

  document.querySelectorAll("[data-snap]").forEach((btn) => {
    btn.addEventListener("click", () => setCurve(btn.dataset.snap));
  });

  document.querySelectorAll(".layout-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const mode = btn.dataset.layout;
      document.querySelectorAll(".layout-btn").forEach((b) => {
        b.classList.toggle("active", b === btn);
      });
      stageEl.classList.remove("layout-grid", "layout-modal", "layout-mobile");
      stageEl.classList.add(`layout-${mode}`);
    });
  });

  setCurve(CONSENSUS_SNAP);
})();
