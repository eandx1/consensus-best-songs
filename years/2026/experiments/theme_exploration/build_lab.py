"""Build the self-contained Theme Exploration Lab from live `site/` assets."""

from __future__ import annotations

import json
import re
from pathlib import Path

from consensus_songs.ranking import rank_songs
from consensus_songs.schema import DataJson

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[3]
SITE_DIR = REPO_ROOT / "site"


def build_payload_js() -> None:
    raw = json.loads((SITE_DIR / "data" / "2026" / "data.json").read_text("utf-8"))
    years = json.loads((SITE_DIR / "data" / "years.json").read_text("utf-8"))

    keep_ids: set[str] = set()
    for curve in (0, 25, 50, 75, 100):
        copy_raw = json.loads(json.dumps(raw))
        copy_raw["config"]["ranking"]["curve_position"] = curve
        dj = DataJson.model_validate(copy_raw)
        for ranked in rank_songs(dj)[:35]:
            keep_ids.add(ranked.song.id)

    dj_default = DataJson.model_validate(raw)
    guardian_added = 0
    for ranked in rank_songs(dj_default):
        if any(
            c.name == "The Guardian" and c.uses_shadow_rank
            for c in ranked.song.sources
        ):
            keep_ids.add(ranked.song.id)
            guardian_added += 1
            if guardian_added >= 2:
                break

    subset_payload = {
        "year": raw["year"],
        "config": raw["config"],
        "songs": [s for s in raw["songs"] if s["id"] in keep_ids],
    }

    js = (
        "window.__EXP_YEARS__ = "
        + json.dumps(years, separators=(",", ":"))
        + ";\nwindow.__EXP_DATA_2026__ = "
        + json.dumps(subset_payload, separators=(",", ":"))
        + ";\nwindow.__EXP_FULL_SONG_COUNT__ = "
        + str(len(raw["songs"]))
        + ";\n"
    )
    (HERE / "payload.js").write_text(js, "utf-8")


def build_site_base_css() -> None:
    parts = [
        (SITE_DIR / "styles" / name).read_text("utf-8")
        for name in (
            "main.css",
            "cards-and-filters.css",
            "modals.css",
            "player-and-year-data.css",
        )
    ]
    css = "\n\n".join(parts)
    # Strip local @font-face declarations (fonts load via Google Fonts in index.html).
    css = re.sub(r"@font-face\s*\{[^}]*\}\s*", "", css)
    css = css.replace(
        "rgba(10, 15, 23, 0.55)",
        "var(--thumb-notch, rgba(10, 15, 23, 0.55))",
    )
    css = css.replace(
        "box-shadow: 0 1px 4px rgba(0, 0, 0, 0.5);",
        "box-shadow: var(--shadow-thumb, 0 1px 4px rgba(0, 0, 0, 0.5));",
    )
    css = css.replace(
        "border-bottom: 1.5px dotted rgba(255, 115, 64, 0.6);",
        "border-bottom: 1.5px dotted var(--source-rank-underline, rgba(255, 115, 64, 0.6));",
    )
    css = css.replace(
        "box-shadow: 0 -8px 24px rgba(0, 0, 0, 0.42);",
        "box-shadow: var(--shadow-bar, 0 -8px 24px rgba(0, 0, 0, 0.42));",
    )
    css = css.replace(
        "box-shadow: 0 8px 22px rgba(0, 0, 0, 0.46);",
        "box-shadow: var(--shadow-hud, 0 8px 22px rgba(0, 0, 0, 0.46));",
    )
    css = css.replace(
        "box-shadow: 0 10px 26px rgba(2, 6, 14, 0.52);",
        "box-shadow: var(--shadow-overlay, 0 10px 26px rgba(2, 6, 14, 0.52));",
    )
    css = css.replace(
        "box-shadow: 0 4px 14px rgba(0, 0, 0, 0.45);",
        "box-shadow: var(--shadow-fab, 0 4px 14px rgba(0, 0, 0, 0.45));",
    )
    (HERE / "site-base.css").write_text(css, "utf-8")


def build_dark_css() -> None:
    (HERE / "dark.css").write_text(
        (SITE_DIR / "styles" / "skins" / "dark.css").read_text("utf-8"),
        "utf-8",
    )


def build_site_app_js() -> None:
    order = (
        "js/utils.js",
        "js/ranking.js",
        "js/state.js",
        "js/url-state.js",
        "js/player.js",
        "js/modals.js",
        "js/year-in-data.js",
        "app.js",
    )
    chunks: list[str] = []
    for rel in order:
        src = (SITE_DIR / rel).read_text("utf-8")
        src = re.sub(
            r'^import\s+\{[^}]*\}\s+from\s+"[^"]+";\n?',
            "",
            src,
            flags=re.MULTILINE,
        )
        src = re.sub(
            r"^export\s+(async\s+function|function|const|let|class)\b",
            r"\1",
            src,
            flags=re.MULTILINE,
        )
        src = re.sub(r"^export\s+\{[^}]*\};\n?", "", src, flags=re.MULTILINE)
        chunks.append(f"// --- site/{rel} ---\n" + src.strip() + "\n")
    bundle = (
        "// Frozen self-contained app bundle for 2026 Theme Exploration Lab\n\n"
        + "\n".join(chunks)
    )
    (HERE / "site-app.js").write_text(bundle, "utf-8")


def build_index_html() -> None:
    site_html = (SITE_DIR / "index.html").read_text("utf-8")

    body_match = re.search(r"<body>(.*)</body>", site_html, flags=re.DOTALL)
    if not body_match:
        raise RuntimeError("Could not extract <body> from site/index.html")
    body_inner = body_match.group(1)

    lab_toolbar = """
    <aside id="exp-lab-bar" class="exp-lab-bar" aria-label="Theme Exploration Controls">
      <div class="exp-lab-inner">
        <div class="exp-row">
          <div class="exp-btn-group" role="group" aria-label="Select theme">
            <span class="exp-tag">THEMES (0–9, S, P, A)</span>
            <button type="button" class="exp-pill is-active" data-set-skin="studio-paper" title="Key: 1 — Direct Light Re-Color of Current Theme onto Liner Notes soft whites (#F4F0E6 / #FAF8F2, Sora)">
              <i class="exp-duo" style="--c1:#0369a1;--c2:#eb5622"></i>
              <span>1 · Studio Paper</span>
            </button>
            <button type="button" class="exp-pill" data-set-skin="daylight-ivory" title="Key: 2 — Brighter soft ivory/alabaster re-color (#F3F2ED / #FBFAF7, Sora)">
              <i class="exp-duo" style="--c1:#0269a4;--c2:#ee5824"></i>
              <span>2 · Daylight Ivory</span>
            </button>
            <span class="exp-sep" aria-hidden="true"></span>
            <button type="button" class="exp-pill" data-set-skin="liner-notes" title="Key: 3 — Editorial Newsreader serif + Plus Jakarta UI, Letterpress Navy (#1B365D) &amp; Rust">
              <i class="exp-duo" style="--c1:#1b365d;--c2:#d95d39"></i>
              <span>3 · Liner Notes</span>
            </button>
            <button type="button" class="exp-pill" data-set-skin="vinyl-spruce" title="Key: 4 — Sage-linen sleeve (#EFECE2 / #FAF8F1), Fraunces + Jakarta, Vinyl Spruce (#155B46) &amp; Terracotta">
              <i class="exp-duo" style="--c1:#155b46;--c2:#d94e28"></i>
              <span>4 · Vinyl Spruce</span>
            </button>
            <button type="button" class="exp-pill" data-set-skin="jazz-gatefold" title="Key: 5 — 1960s Impulse!/Verve vellum jacket (#F2EAE0 / #FBF6EE), Newsreader + Jakarta, Oxblood (#7D1B30) &amp; Brass">
              <i class="exp-duo" style="--c1:#7d1b30;--c2:#c97a10"></i>
              <span>5 · Jazz Gatefold</span>
            </button>
            <button type="button" class="exp-pill" data-set-skin="quiet-braun" title="Key: 6 — Dieter Rams matte snow-stone (#EDEDEA / #F8F8F6), Plus Jakarta, Monochrome Graphite &amp; Signal Vermilion">
              <i class="exp-duo" style="--c1:#22252b;--c2:#ea4310"></i>
              <span>6 · Quiet Braun</span>
            </button>
            <button type="button" class="exp-pill" data-set-skin="indie-riso" title="Key: 7 — Two-Ink Risograph Zine (#F3EFE6 / #FCFBF7), Sora + IBM Plex Mono, Riso Pine-Teal &amp; Berry + 3px ink shadow">
              <i class="exp-duo" style="--c1:#0a5e57;--c2:#e01e6d"></i>
              <span>7 · Indie Riso</span>
            </button>
            <span class="exp-sep" aria-hidden="true"></span>
            <button type="button" class="exp-pill" data-set-skin="listening-room" title="Key: 8 — Zero-blue warm vinyl dark mode (#121110) with VU Amber &amp; Coral">
              <i class="exp-duo" style="--c1:#f0a432;--c2:#f26a4b"></i>
              <span>8 · Listening Room</span>
            </button>
            <button type="button" class="exp-pill" data-set-skin="silver-aluminum" title="Key: 9 — Brushed anodized silver-face aluminum receiver (#CDD4DF / #EDF1F6) with gradients &amp; specular bevels">
              <i class="exp-dot" style="background:linear-gradient(135deg,#f5f7fb,#9eaab9);border-color:#0077b6"></i>
              <span>9 · Silver Brushed</span>
            </button>
            <button type="button" class="exp-pill" data-set-skin="silver-solid" title="Key: S — Pure solid-color Silver-Face (#CDD4DF / #EDF1F6, Sora, zero gradients)">
              <i class="exp-dot" style="background:#dfe5ee;border-color:#0077b6"></i>
              <span>S · Silver Solid</span>
            </button>
            <button type="button" class="exp-pill" data-set-skin="hifi-deck" title="Key: P — Warm OP-1 silver-putty synth deck (#DFDDD5)">
              <i class="exp-dot" style="background:#dfddd5;border-color:#ff4f00"></i>
              <span>P · Putty</span>
            </button>
            <span class="exp-sep" aria-hidden="true"></span>
            <button type="button" class="exp-pill" data-set-skin="dark" title="Key: 0 — Current live Midnight Blue Note dark theme">
              <i class="exp-duo" style="--c1:#38bdf8;--c2:#f26430"></i>
              <span>0 · Current Dark</span>
            </button>
            <button type="button" class="exp-pill" data-set-skin="auto" id="exp-auto-btn" title="Key: A — Follow OS prefers-color-scheme live">
              <span>A · Auto</span>
              <em id="exp-os-detected">…</em>
            </button>
          </div>
          <button type="button" class="exp-collapse-btn" id="exp-hide-btn" title="Key: H — Collapse/expand lab toolbar">Hide (H)</button>
        </div>

        <div class="exp-row exp-row-sub">
          <div class="exp-sub-cluster" role="group" aria-label="Whole-page typography override">
            <span class="exp-lbl">Font Override:</span>
            <button type="button" class="exp-sub-btn is-active" data-set-font="default">Theme Default</button>
            <button type="button" class="exp-sub-btn" data-set-font="sora" title="Sora geometric sans everywhere + JetBrains Mono">All Sora</button>
            <button type="button" class="exp-sub-btn" data-set-font="newsreader-editorial" title="Newsreader serif across masthead, song titles, artist names, modal headings &amp; quotes + Plus Jakarta Sans UI controls">Newsreader + Jakarta</button>
            <button type="button" class="exp-sub-btn" data-set-font="fraunces-editorial" title="Fraunces soft vinyl serif across masthead, titles, artists, headings &amp; quotes + Plus Jakarta Sans UI controls">Fraunces + Jakarta</button>
            <button type="button" class="exp-sub-btn" data-set-font="newsreader-full" title="Literary print sheet: Newsreader serif across body, artists, titles &amp; modals">All Newsreader</button>
            <button type="button" class="exp-sub-btn" data-set-font="plex-hardware" title="Silkscreened technical sans: IBM Plex Sans + IBM Plex Mono">IBM Plex</button>
          </div>

          <div class="exp-sub-cluster" role="group" aria-label="Accent and logo palette override">
            <span class="exp-lbl">Accent Override:</span>
            <button type="button" class="exp-sub-btn is-active" data-set-palette="default">Theme Default</button>
            <button type="button" class="exp-sub-btn" data-set-palette="cerulean">Blue + Orange</button>
            <button type="button" class="exp-sub-btn" data-set-palette="spruce">Spruce + Terracotta</button>
            <button type="button" class="exp-sub-btn" data-set-palette="oxblood">Oxblood + Brass</button>
            <button type="button" class="exp-sub-btn" data-set-palette="graphite">Graphite + Vermilion</button>
            <button type="button" class="exp-sub-btn" data-set-palette="riso">Riso Teal + Berry</button>
          </div>
        </div>

        <div class="exp-row exp-row-sub">
          <div class="exp-sub-cluster">
            <span class="exp-lbl">&lt;kbd&gt;:</span>
            <button type="button" class="exp-sub-btn is-active" data-set-kbd="inverted">Inverted Ink</button>
            <button type="button" class="exp-sub-btn" data-set-kbd="soft">Recessed Keycap</button>
          </div>

          <div class="exp-sub-cluster">
            <span class="exp-lbl">Inspect:</span>
            <button type="button" class="exp-sub-btn" data-exp-action="live-bar">Live Bar</button>
            <button type="button" class="exp-sub-btn" data-exp-action="conviction" id="exp-conviction-btn">C=25 ↔ C=75</button>
            <button type="button" class="exp-sub-btn" data-exp-action="modal-tune">Tune Modal</button>
            <button type="button" class="exp-sub-btn" data-exp-action="modal-stats">Details Modal</button>
            <button type="button" class="exp-sub-btn" data-exp-action="modal-reviews">Reviews Modal</button>
            <button type="button" class="exp-sub-btn" data-exp-action="modal-about">About</button>
          </div>

          <div class="exp-swatches" id="exp-swatches" aria-label="Active theme palette swatches"></div>
        </div>
      </div>
    </aside>
    <button type="button" id="exp-restore-pill" class="exp-restore-pill" hidden title="Key: H — Show Theme Lab bar">Theme Lab (H)</button>
    """

    lab_css = """
      .exp-lab-bar {
        position: sticky;
        top: 0;
        z-index: 1200;
        background: #0b0e14;
        color: #e2e8f0;
        border-bottom: 1px solid #232b3a;
        padding: 0.42rem 0.85rem;
        font-family: "Sora", -apple-system, BlinkMacSystemFont, sans-serif;
        font-size: 0.74rem;
        box-shadow: 0 4px 16px rgba(0, 0, 0, 0.25);
      }
      .exp-lab-bar[hidden] { display: none; }
      .exp-lab-inner {
        max-width: 1240px;
        margin: 0 auto;
        display: flex;
        flex-direction: column;
        gap: 0.32rem;
      }
      .exp-row {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 0.3rem;
      }
      .exp-row-sub {
        padding-top: 0.26rem;
        border-top: 1px solid #1a2130;
        gap: 0.35rem 0.75rem;
      }
      .exp-tag {
        font-family: "JetBrains Mono", ui-monospace, monospace;
        font-size: 0.65rem;
        font-weight: 800;
        letter-spacing: 0.04em;
        color: #38bdf8;
        margin-right: 0.1rem;
      }
      .exp-btn-group {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 0.24rem;
        flex: 1 1 auto;
      }
      .exp-sep {
        width: 1px;
        height: 1.05rem;
        background: #283244;
        margin-inline: 0.06rem;
      }
      button.exp-pill,
      button.exp-sub-btn,
      button.exp-collapse-btn,
      button.exp-restore-pill,
      button.exp-dialog-chip {
        min-height: 0;
        font-family: inherit;
        line-height: 1.2;
        border-radius: 4px;
        cursor: pointer;
        transform: none;
        box-shadow: none;
      }
      button.exp-pill {
        padding: 0.21rem 0.42rem;
        font-size: 0.69rem;
        font-weight: 600;
        background: #141a24;
        border: 1px solid #283244;
        color: #cbd5e1;
        gap: 0.26rem;
      }
      button.exp-pill:hover {
        background: #1d2636;
        border-color: #475569;
        color: #ffffff;
      }
      button.exp-pill.is-active {
        background: #f8fafc;
        border-color: #f8fafc;
        color: #0b0e14;
        font-weight: 700;
      }
      button.exp-pill em {
        font-style: normal;
        font-size: 0.62rem;
        font-weight: 500;
        color: #94a3b8;
      }
      button.exp-pill.is-active em {
        color: #334155;
      }
      .exp-dot {
        display: inline-block;
        width: 11px;
        height: 11px;
        border-radius: 50%;
        border: 2px solid currentColor;
        flex-shrink: 0;
      }
      .exp-duo {
        display: inline-block;
        width: 11px;
        height: 11px;
        border-radius: 50%;
        background: linear-gradient(90deg, var(--c2) 50%, var(--c1) 50%);
        border: 1px solid rgba(148, 163, 184, 0.55);
        flex-shrink: 0;
      }
      button.exp-collapse-btn {
        padding: 0.2rem 0.44rem;
        font-size: 0.66rem;
        font-weight: 600;
        background: transparent;
        border: 1px solid #2b3648;
        color: #94a3b8;
      }
      button.exp-collapse-btn:hover {
        color: #fff;
        border-color: #64748b;
        background: #171f2c;
      }
      .exp-sub-cluster {
        display: inline-flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 0.2rem;
      }
      .exp-lbl {
        font-family: "JetBrains Mono", ui-monospace, monospace;
        font-size: 0.65rem;
        color: #94a3b8;
        margin-right: 0.1rem;
      }
      button.exp-sub-btn {
        padding: 0.17rem 0.4rem;
        font-size: 0.67rem;
        font-weight: 600;
        background: #131923;
        border: 1px solid #263042;
        color: #cbd5e1;
        gap: 0.25rem;
      }
      button.exp-sub-btn:hover {
        background: #1c2534;
        border-color: #475569;
        color: #fff;
      }
      button.exp-sub-btn.is-active {
        background: #0369a1;
        border-color: #38bdf8;
        color: #ffffff;
      }
      button.exp-sub-btn:disabled {
        opacity: 0.42;
        cursor: not-allowed;
      }
      .exp-swatches {
        display: inline-flex;
        align-items: center;
        gap: 0.24rem;
        flex-wrap: wrap;
      }
      .exp-swatch {
        display: inline-flex;
        align-items: center;
        gap: 0.22rem;
        padding: 0.1rem 0.32rem 0.1rem 0.16rem;
        border-radius: 3px;
        background: #131923;
        border: 1px solid #263042;
        font-family: "JetBrains Mono", ui-monospace, monospace;
        font-size: 0.63rem;
        color: #cbd5e1;
      }
      .exp-swatch i {
        display: inline-block;
        width: 11px;
        height: 11px;
        border-radius: 2px;
        border: 1px solid rgba(255, 255, 255, 0.25);
      }
      button.exp-restore-pill {
        position: fixed;
        top: 0.55rem;
        right: 0.75rem;
        z-index: 1250;
        padding: 0.28rem 0.6rem;
        font-size: 0.72rem;
        font-weight: 700;
        background: #0b0e14;
        color: #f8fafc;
        border: 1px solid #38bdf8;
        border-radius: 999px;
        box-shadow: 0 4px 14px rgba(0, 0, 0, 0.32);
      }
      button.exp-restore-pill[hidden] { display: none; }

      .exp-dialog-strip {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 0.22rem;
        padding: 0.34rem 0.8rem;
        background: #0b0e14;
        border-bottom: 1px solid #242e40;
        font-family: "Sora", -apple-system, sans-serif;
        font-size: 0.67rem;
        color: #94a3b8;
      }
      .exp-dialog-strip span {
        font-family: "JetBrains Mono", ui-monospace, monospace;
        font-weight: 700;
        color: #38bdf8;
        margin-right: 0.14rem;
      }
      button.exp-dialog-chip {
        padding: 0.14rem 0.36rem;
        font-size: 0.65rem;
        font-weight: 600;
        background: #151c27;
        border: 1px solid #2a3548;
        color: #cbd5e1;
      }
      button.exp-dialog-chip:hover {
        background: #1f293a;
        color: #fff;
      }
      button.exp-dialog-chip.is-active {
        background: #f8fafc;
        border-color: #f8fafc;
        color: #0b0e14;
        font-weight: 700;
      }
    """

    bootstrap_js = """
      (function () {
        const origReplace = window.history.replaceState.bind(window.history);
        window.history.replaceState = function (state, title, url) {
          try {
            return origReplace(state, title, url);
          } catch {
            return undefined;
          }
        };

        const origFetch = window.fetch ? window.fetch.bind(window) : null;
        window.fetch = async function (input, init) {
          const url = typeof input === "string" ? input : input?.url || "";
          if (url.endsWith("/data/years.json") || url === "data/years.json") {
            return new Response(JSON.stringify(window.__EXP_YEARS__), {
              status: 200,
              headers: { "Content-Type": "application/json" },
            });
          }
          if (url.includes("/data/2026/cross_year.json") || url.includes("/data/2025/cross_year.json")) {
            return new Response("null", { status: 404 });
          }
          if (url.includes("/data/2026/data.json") || url.includes("/data/2025/data.json")) {
            return new Response(JSON.stringify(window.__EXP_DATA_2026__), {
              status: 200,
              headers: { "Content-Type": "application/json" },
            });
          }
          if (origFetch) return origFetch(input, init);
          throw new Error("Offline fetch unavailable for " + url);
        };
      })();
    """

    controller_js = """
      (function () {
        const SKINS = [
          { id: "dark", key: "0", short: "0·Dark" },
          { id: "studio-paper", key: "1", short: "1·Paper" },
          { id: "daylight-ivory", key: "2", short: "2·Ivory" },
          { id: "liner-notes", key: "3", short: "3·Liner" },
          { id: "vinyl-spruce", key: "4", short: "4·Spruce" },
          { id: "jazz-gatefold", key: "5", short: "5·Jazz" },
          { id: "quiet-braun", key: "6", short: "6·Braun" },
          { id: "indie-riso", key: "7", short: "7·Riso" },
          { id: "listening-room", key: "8", short: "8·Vinyl" },
          { id: "silver-aluminum", key: "9", short: "9·Silver" },
          { id: "silver-solid", key: "s", short: "S·Silver Solid" },
          { id: "hifi-deck", key: "p", short: "P·Putty" },
          { id: "auto", key: "a", short: "A·Auto" },
        ];

        const mqLight = window.matchMedia("(prefers-color-scheme: light)");
        let selectedMode = "studio-paper";

        function updateOsBadge() {
          const el = document.getElementById("exp-os-detected");
          if (el) {
            el.textContent = mqLight.matches ? "OS: Light" : "OS: Dark";
          }
        }

        function resolveSkin(mode) {
          if (mode === "auto") {
            return mqLight.matches ? "studio-paper" : "dark";
          }
          return mode;
        }

        function refreshSwatches() {
          const box = document.getElementById("exp-swatches");
          if (!box) return;
          const cs = getComputedStyle(document.documentElement);
          const pairs = [
            ["Canvas", cs.getPropertyValue("--bg-canvas").trim()],
            ["Card", cs.getPropertyValue("--bg-card").trim()],
            ["Ink", cs.getPropertyValue("--text-primary").trim()],
            ["Ch.R", cs.getPropertyValue("--primary").trim()],
            ["Ch.L", cs.getPropertyValue("--conviction-accent").trim()],
          ];
          box.innerHTML = pairs
            .map(
              ([lbl, hex]) =>
                `<span class="exp-swatch"><i style="background:${hex}"></i>${lbl} ${hex.toUpperCase()}</span>`
            )
            .join("");

          const themeMeta = document.querySelector('meta[name="theme-color"]');
          if (themeMeta && pairs[0][1]) {
            themeMeta.setAttribute("content", pairs[0][1]);
          }
        }

        function resetOverridesToThemeDefault() {
          document.documentElement.removeAttribute("data-exp-palette");
          document.documentElement.removeAttribute("data-exp-font");
          document.querySelectorAll("[data-set-palette]").forEach((b) => {
            b.classList.toggle("is-active", b.dataset.setPalette === "default");
          });
          document.querySelectorAll("[data-set-font]").forEach((b) => {
            b.classList.toggle("is-active", b.dataset.setFont === "default");
          });
        }

        function syncPaletteControlAvailability(effectiveSkin) {
          const isDark =
            effectiveSkin === "dark" || effectiveSkin === "listening-room";
          document.querySelectorAll("[data-set-palette]").forEach((btn) => {
            if (btn.dataset.setPalette !== "default") {
              btn.disabled = isDark;
            }
          });
        }

        function applyMode(mode, { resetOverrides = true } = {}) {
          selectedMode = mode;
          if (resetOverrides) {
            resetOverridesToThemeDefault();
          }
          const effective = resolveSkin(mode);
          document.documentElement.setAttribute("data-skin", effective);

          document.querySelectorAll("[data-set-skin]").forEach((btn) => {
            btn.classList.toggle("is-active", btn.dataset.setSkin === mode);
          });
          document.querySelectorAll("[data-dialog-skin]").forEach((btn) => {
            btn.classList.toggle("is-active", btn.dataset.dialogSkin === mode);
          });

          syncPaletteControlAvailability(effective);
          refreshSwatches();
        }

        mqLight.addEventListener("change", () => {
          updateOsBadge();
          if (selectedMode === "auto") applyMode("auto", { resetOverrides: false });
        });

        function injectDialogStrips() {
          document.querySelectorAll("dialog").forEach((dlg) => {
            const article = dlg.querySelector("article");
            if (!article || article.querySelector(".exp-dialog-strip")) return;
            const strip = document.createElement("div");
            strip.className = "exp-dialog-strip";
            strip.innerHTML =
              `<span>THEME:</span>` +
              SKINS.map(
                (s) =>
                  `<button type="button" tabindex="-1" class="exp-dialog-chip${
                    s.id === selectedMode ? " is-active" : ""
                  }" data-dialog-skin="${s.id}">${s.short}</button>`
              ).join("");
            article.insertBefore(strip, article.firstChild);
          });
        }

        document.addEventListener("click", (e) => {
          const skinBtn = e.target.closest("[data-set-skin]");
          if (skinBtn) {
            applyMode(skinBtn.dataset.setSkin);
            return;
          }
          const dlgSkinBtn = e.target.closest("[data-dialog-skin]");
          if (dlgSkinBtn) {
            applyMode(dlgSkinBtn.dataset.dialogSkin);
            return;
          }
          const palBtn = e.target.closest("[data-set-palette]");
          if (palBtn && !palBtn.disabled) {
            const val = palBtn.dataset.setPalette;
            if (val === "default") {
              document.documentElement.removeAttribute("data-exp-palette");
            } else {
              document.documentElement.setAttribute("data-exp-palette", val);
            }
            document.querySelectorAll("[data-set-palette]").forEach((b) => {
              b.classList.toggle("is-active", b === palBtn);
            });
            refreshSwatches();
            return;
          }
          const fontBtn = e.target.closest("[data-set-font]");
          if (fontBtn) {
            const val = fontBtn.dataset.setFont;
            if (val === "default") {
              document.documentElement.removeAttribute("data-exp-font");
            } else {
              document.documentElement.setAttribute("data-exp-font", val);
            }
            document.querySelectorAll("[data-set-font]").forEach((b) => {
              b.classList.toggle("is-active", b === fontBtn);
            });
            return;
          }
          const kbdBtn = e.target.closest("[data-set-kbd]");
          if (kbdBtn) {
            const val = kbdBtn.dataset.setKbd;
            if (val === "inverted") {
              document.documentElement.removeAttribute("data-exp-kbd");
            } else {
              document.documentElement.setAttribute("data-exp-kbd", val);
            }
            document.querySelectorAll("[data-set-kbd]").forEach((b) => {
              b.classList.toggle("is-active", b === kbdBtn);
            });
            return;
          }
          const actBtn = e.target.closest("[data-exp-action]");
          if (actBtn) {
            const act = actBtn.dataset.expAction;
            if (act === "live-bar") {
              const bar = document.getElementById("live-tune-bar");
              if (bar?.hidden) {
                document.getElementById("open-tune")?.click();
                document.querySelector('[data-action="minimize-tune"]')?.click();
              } else {
                document.getElementById("live-tune-close")?.click();
              }
              actBtn.classList.toggle(
                "is-active",
                !document.getElementById("live-tune-bar")?.hidden
              );
            } else if (act === "conviction") {
              const liveSlider = document.getElementById("live-curve-slider");
              const wasOpen = !document.getElementById("live-tune-bar")?.hidden;
              if (!wasOpen) {
                document.getElementById("open-tune")?.click();
                document.querySelector('[data-action="minimize-tune"]')?.click();
              }
              if (liveSlider) {
                const next = Number(liveSlider.value) >= 50 ? 25 : 75;
                liveSlider.value = String(next);
                liveSlider.dispatchEvent(new Event("input", { bubbles: true }));
                liveSlider.dispatchEvent(new Event("change", { bubbles: true }));
                actBtn.classList.toggle("is-active", next === 75);
              }
            } else if (act === "modal-tune") {
              document.getElementById("open-tune")?.click();
            } else if (act === "modal-stats") {
              document.querySelector(".stats-btn")?.click();
            } else if (act === "modal-reviews") {
              document.querySelector(".source-pill")?.click();
            } else if (act === "modal-about") {
              document.getElementById("modal-about")?.showModal();
            }
          }
        });

        function toggleBarVisibility() {
          const bar = document.getElementById("exp-lab-bar");
          const pill = document.getElementById("exp-restore-pill");
          if (!bar || !pill) return;
          const hide = !bar.hidden;
          bar.hidden = hide;
          pill.hidden = !hide;
        }

        document
          .getElementById("exp-hide-btn")
          ?.addEventListener("click", toggleBarVisibility);
        document
          .getElementById("exp-restore-pill")
          ?.addEventListener("click", toggleBarVisibility);

        document.addEventListener("keydown", (e) => {
          if (e.metaKey || e.ctrlKey || e.altKey) return;
          const tag = document.activeElement?.tagName || "";
          if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
          const k = e.key.toLowerCase();
          if (k === "h") {
            e.preventDefault();
            toggleBarVisibility();
            return;
          }
          const match = SKINS.find((s) => s.key === k);
          if (match) {
            e.preventDefault();
            applyMode(match.id);
          }
        });

        window.addEventListener("DOMContentLoaded", () => {
          updateOsBadge();
          injectDialogStrips();
          applyMode("studio-paper");
          setTimeout(() => {
            const totalEl = document.getElementById("total-songs-count");
            if (
              totalEl &&
              window.__EXP_FULL_SONG_COUNT__ &&
              Number(totalEl.textContent) < window.__EXP_FULL_SONG_COUNT__
            ) {
              totalEl.textContent = String(window.__EXP_FULL_SONG_COUNT__);
            }
          }, 120);
        });
      })();
    """

    html = f"""<!doctype html>
<html lang="en" data-skin="studio-paper">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Theme Lab — The Stereo Record</title>
    <meta name="theme-color" content="#f4f0e6" />
    <link rel="preconnect" href="https://fonts.googleapis.com" />
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
    <link
      href="https://fonts.googleapis.com/css2?family=Fraunces:ital,opsz,wght@0,9..144,400..800;1,9..144,400&family=IBM+Plex+Mono:wght@500;600;700&family=IBM+Plex+Sans:wght@400;500;600;700&family=JetBrains+Mono:wght@400..800&family=Newsreader:ital,opsz,wght@0,6..72,400..700;1,6..72,400..600&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=Sora:wght@100..800&display=swap"
      rel="stylesheet"
    />
    <link rel="stylesheet" href="site-base.css" />
    <link rel="stylesheet" href="dark.css" />
    <link rel="stylesheet" href="themes.css" />
    <style>{lab_css}</style>
    <script src="payload.js"></script>
    <script>{bootstrap_js}</script>
    <script type="module" src="site-app.js"></script>
    <script defer>{controller_js}</script>
  </head>
  <body>
    {lab_toolbar}
    {body_inner}
  </body>
</html>
"""
    (HERE / "index.html").write_text(html, "utf-8")


if __name__ == "__main__":
    build_payload_js()
    build_site_base_css()
    build_dark_css()
    build_site_app_js()
    build_index_html()
    print("Built theme_exploration lab successfully.")
