"""Tune modal, single-column sliders, URL persistence, filters, and Minimized Live-Tuning Bar tests."""

from __future__ import annotations

import re

from playwright.sync_api import Page, expect

from .conftest import disable_animations


def test_tune_modal_layout_single_scrollbar_and_single_column_weights(
    synthetic_page: Page, server_url: str
) -> None:
    """Tune modal uses a single unified scrollbar and full-width horizontal sections per source."""
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    synthetic_page.locator("#open-tune").click()
    expect(synthetic_page.locator("#modal-tune")).to_be_visible()

    layout = synthetic_page.evaluate(
        """() => {
            const dlg = document.getElementById('modal-tune');
            const art = dlg.querySelector('article');
            const grid = dlg.querySelector('.source-sliders-grid');
            const firstRow = grid.querySelector('.slider-row');
            const footer = dlg.querySelector('footer.modal-controls');
            const footerStyle = getComputedStyle(footer);
            const footerInnerWidth =
                footer.getBoundingClientRect().width -
                parseFloat(footerStyle.paddingLeft) -
                parseFloat(footerStyle.paddingRight);
            const resetBtn = document.getElementById('reset-defaults');
            return {
                bodyOverflow: getComputedStyle(document.body).overflow,
                dlgOverflow: getComputedStyle(dlg).overflow,
                artOverflowY: getComputedStyle(art).overflowY,
                gridDirection: getComputedStyle(grid).flexDirection,
                rowWidthRatio: firstRow.getBoundingClientRect().width / grid.getBoundingClientRect().width,
                footerDirection: footerStyle.flexDirection,
                footerBtnWidthRatio: resetBtn.getBoundingClientRect().width / footerInnerWidth,
                footerBtnRadius: getComputedStyle(resetBtn).borderRadius,
            };
        }"""
    )
    assert layout["bodyOverflow"] == "hidden"
    assert layout["dlgOverflow"] == "hidden"
    assert layout["artOverflowY"] == "auto"
    assert layout["gridDirection"] == "column"
    assert layout["rowWidthRatio"] > 0.95
    assert layout["footerDirection"] == "column"
    assert layout["footerBtnWidthRatio"] > 0.99
    assert layout["footerBtnRadius"] == "4px"

    # Both unranked (Rough Trade, AP) and hybrid ranked (Guardian) receive Shadow Rank sliders
    assert synthetic_page.locator("#setting-source_shadow-guardian").count() == 1
    assert synthetic_page.locator("#setting-source_shadow-rough_trade").count() == 1
    assert synthetic_page.locator("#setting-source_shadow-ap").count() == 1

    # Category icons in cluster legends + flush left-alignment with fieldset contents
    assert synthetic_page.locator("#tune-content fieldset > legend svg.cat-icon").count() == 4
    legend_alignment = synthetic_page.evaluate(
        """() => {
            const fs = document.querySelector('#tune-content fieldset');
            const icon = fs.querySelector('legend svg.cat-icon');
            const desc = fs.querySelector('.cluster-descriptor');
            return Math.abs(icon.getBoundingClientRect().left - desc.getBoundingClientRect().left);
        }"""
    )
    assert legend_alignment < 2.0

    # Ghost icon on Shadow Ranks heading + borderless icon-only header Minimize button
    shadow_heading = synthetic_page.locator("#tune-content .shadow-ranks-heading")
    assert shadow_heading.locator("svg.ghost-icon").count() == 1
    expect(shadow_heading).to_have_text("Shadow Ranks")
    header_min_btn = synthetic_page.locator("#modal-tune header [data-action='minimize-tune']")
    assert header_min_btn.get_attribute("aria-label") == "Minimize to live tuning bar"
    assert header_min_btn.inner_text().strip() == ""
    header_min_styles = header_min_btn.evaluate(
        """(el) => {
            const s = getComputedStyle(el);
            return { bg: s.backgroundColor, border: s.borderTopColor };
        }"""
    )
    assert header_min_styles["bg"] == "rgba(0, 0, 0, 0)"
    assert header_min_styles["border"] == "rgba(0, 0, 0, 0)"


def test_curve_snap_weights_filters_empty_state_and_reset(
    synthetic_page: Page, server_url: str
) -> None:
    """Adjusting curve, source weights, and min_sources updates rankings, Tuned badges, URL, and empty state."""
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    expect(synthetic_page.locator("#open-tune-label")).to_have_text("Tune")
    expect(synthetic_page.locator("article.song-card").first.locator("h3")).to_have_text(
        "Aurora Borealis"
    )

    synthetic_page.locator("#open-tune").click()

    # Slide curve to 95 -> Obsidian Crown flips to #1 and Tuned indicators activate (modal title keeps "Tune Ranking" text and turns blue)
    synthetic_page.evaluate("window.updateSetting('ranking', 'curve_position', 95)")
    expect(synthetic_page.locator("#open-tune-label")).to_have_text("Tuned")
    expect(synthetic_page.locator("#tune-modal-title-text")).to_have_text("Tune Ranking")
    expect(synthetic_page.locator("#tune-modal-heading")).to_have_class("tuned")
    expect(synthetic_page.locator("article.song-card").first.locator("h3")).to_have_text(
        "Obsidian Crown"
    )
    synthetic_page.wait_for_timeout(200)
    assert "curve=95" in synthetic_page.url

    # Mute Pitchfork (weight = 0.00) -> single-source Pitchfork song (`USRC12600008`) is excluded (30 -> 29 songs)
    synthetic_page.evaluate("window.updateSetting('source_weight', 'Pitchfork', 0)")
    expect(synthetic_page.locator("#eligible-songs-counter")).to_contain_text(
        "Including 29 of 30 songs"
    )

    # Set min_sources = 10 -> triggers Empty Filter State behind modal
    synthetic_page.evaluate("window.updateSetting('ranking', 'min_sources', 10)")
    synthetic_page.locator("#modal-tune .close-modal").first.click()
    empty_state = synthetic_page.locator(".empty-filter-state")
    expect(empty_state).to_be_visible()
    expect(empty_state).to_contain_text("Minimum Source Count: 10")
    expect(empty_state).to_contain_text("Muted Sources: 1")

    # Click Adjust Filters -> reopens Tune modal -> Reset restores all 30 songs and clean URL
    empty_state.locator("[data-action='open-tune-modal']").click()
    expect(synthetic_page.locator("#modal-tune")).to_be_visible()
    synthetic_page.locator("#reset-defaults").click()

    expect(synthetic_page.locator("#open-tune-label")).to_have_text("Tune")
    expect(synthetic_page.locator("#tune-modal-title-text")).to_have_text("Tune Ranking")
    expect(synthetic_page.locator("#tune-modal-heading")).not_to_have_class("tuned")
    expect(synthetic_page.locator("#eligible-songs-counter")).to_contain_text(
        "Including 30 of 30 songs"
    )
    assert synthetic_page.url.endswith("/2026/")


def test_sparse_url_deep_link_round_trip(
    synthetic_page: Page, server_url: str
) -> None:
    """Opening a customized URL restores exact slider values, display count, and song ordering."""
    url = f"{server_url}/2026/?curve=75&min_sources=2&w_hnhh=1.40&sr_guardian=5.5&n=all"
    synthetic_page.goto(url)
    synthetic_page.wait_for_selector("article.song-card")

    # Only multi-source tracks (7 tracks have >=2 sources in synthetic fixture) appear
    assert synthetic_page.locator("article.song-card").count() == 7
    expect(synthetic_page.locator("#open-tune-label")).to_have_text("Tuned")

    synthetic_page.locator("#open-tune").click()
    assert synthetic_page.locator("#setting-ranking-curve_position").input_value() == "75"
    assert synthetic_page.locator("#setting-ranking-min_sources").input_value() == "2"
    assert synthetic_page.locator("#setting-source_weight-hnhh").input_value() == "1.4"
    assert synthetic_page.locator("#setting-source_shadow-guardian").input_value() == "5.5"


def test_minimized_live_tuning_bar_lifecycle(
    synthetic_page: Page, server_url: str
) -> None:
    """Minimizing Tune docks the bottom Live-Tuning Bar with inline [value] mode readout + buttons above the full-width slider."""
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    synthetic_page.locator("#open-tune").click()
    synthetic_page.locator("#modal-tune [data-action='minimize-tune']").first.click()

    expect(synthetic_page.locator("#modal-tune")).to_be_hidden()
    live_bar = synthetic_page.locator("#live-tune-bar")
    live_hud = synthetic_page.locator("#live-curve-hud")
    live_val = synthetic_page.locator("#live-curve-val")
    live_summary = synthetic_page.locator("#live-curve-summary")
    live_slider = synthetic_page.locator("#live-curve-slider")
    expect(live_bar).to_be_visible()
    assert live_bar.locator("[data-action='snap-curve']").count() == 0
    expect(live_slider).to_have_attribute("aria-label", "Consensus vs. Conviction")
    expect(live_slider).to_have_attribute("aria-describedby", "live-curve-hud")
    expect(live_hud).to_be_visible()
    expect(live_val).to_be_visible()
    expect(live_val).to_have_text("25")
    expect(live_summary).to_be_visible()
    expect(live_summary).to_have_text("Consensus")
    expect(synthetic_page.locator("#live-tune-reset")).to_be_hidden()

    initial_slider_box = live_slider.bounding_box()
    assert initial_slider_box is not None

    # Slide to 75 via live slider -> value + summary update immediately in Conviction Orange, Reset appears, slider never shifts
    live_slider.fill("75")
    live_slider.dispatch_event("input")
    expect(live_hud).to_be_visible()
    expect(live_val).to_have_text("75")
    expect(live_summary).to_have_text("Conviction")
    expect(live_summary).to_have_css("color", "rgb(255, 122, 71)")
    expect(synthetic_page.locator("#live-tune-reset")).to_be_visible()

    desktop_geometry = synthetic_page.evaluate(
        """() => {
            const inner = document.querySelector('#live-tune-bar .live-tune-inner').getBoundingClientRect();
            const hud = document.getElementById('live-curve-hud').getBoundingClientRect();
            const val = document.getElementById('live-curve-val').getBoundingClientRect();
            const summary = document.getElementById('live-curve-summary').getBoundingClientRect();
            const actions = document.querySelector('#live-tune-bar .live-tune-actions').getBoundingClientRect();
            const slider = document.getElementById('live-curve-slider').getBoundingClientRect();
            return {
                innerWidth: inner.width,
                innerRight: inner.right,
                valRight: val.right,
                summaryLeft: summary.left,
                hudBottom: hud.bottom,
                hudRight: hud.right,
                actionsLeft: actions.left,
                actionsRight: actions.right,
                actionsBottom: actions.bottom,
                sliderTop: slider.top,
                sliderWidth: slider.width,
            };
        }"""
    )
    assert desktop_geometry["valRight"] <= desktop_geometry["summaryLeft"]
    assert desktop_geometry["hudRight"] <= desktop_geometry["actionsLeft"]
    assert desktop_geometry["actionsRight"] >= desktop_geometry["innerRight"] - 2
    assert desktop_geometry["sliderTop"] >= desktop_geometry["hudBottom"] - 1
    assert desktop_geometry["sliderTop"] >= desktop_geometry["actionsBottom"] - 1
    assert desktop_geometry["sliderWidth"] > desktop_geometry["innerWidth"] * 0.98

    for check_val in ("5", "50", "100", "25"):
        live_slider.fill(check_val)
        live_slider.dispatch_event("input")
        box_now = live_slider.bounding_box()
        assert box_now is not None
        assert abs(box_now["x"] - initial_slider_box["x"]) < 0.5
        assert abs(box_now["width"] - initial_slider_box["width"]) < 0.5

    # Fast scrub across buckets updates value, summary, and song ranking synchronously
    live_slider.fill("95")
    live_slider.dispatch_event("input")
    expect(live_summary).to_have_text("Pure #1 Obsession")
    expect(live_val).to_have_text("95")
    expect(synthetic_page.locator("article.song-card").first.locator("h3")).to_have_text(
        "Obsidian Crown"
    )
    expect(live_hud).to_be_visible()

    # Expand back to full Tune modal (no modal snap buttons; >=75 turns Curve Position, curve, & EQ orange)
    expand_btn = synthetic_page.locator("#live-tune-expand")
    assert expand_btn.get_attribute("aria-label") == "Expand Tune Ranking modal"
    assert expand_btn.inner_text().strip() == ""
    expect(expand_btn).to_have_css("background-color", "rgba(0, 0, 0, 0)")
    expect(expand_btn).to_have_css("border-top-color", "rgba(0, 0, 0, 0)")
    expand_btn.click()
    expect(live_bar).to_be_hidden()
    expect(synthetic_page.locator("#modal-tune")).to_be_visible()
    assert synthetic_page.locator("#modal-tune .curve-snap-btn").count() == 0

    curve_slider = synthetic_page.locator("#setting-ranking-curve_position")
    curve_label_text = synthetic_page.locator(
        "#label-setting-ranking-curve_position .slider-label-text"
    )
    expect(curve_label_text).to_have_text("Consensus vs. Conviction")
    curve_helper = synthetic_page.locator("#helper-setting-ranking-curve_position")
    expect(curve_helper).to_contain_text("A #10 pick counts for 0.3% of a #1")
    active_curve_line = synthetic_page.locator("#tune-linear-curve-svg .curve-active-line")

    # At 75 (and >=75), Consensus vs. Conviction label and active curve turn Signal Orange
    curve_slider.fill("75")
    curve_slider.dispatch_event("input")
    expect(curve_label_text).to_have_css("color", "rgb(255, 122, 71)")
    expect(active_curve_line).to_have_css("stroke", "rgb(242, 100, 48)")
    expect(curve_helper).to_contain_text("Mode: Conviction")
    expect(curve_helper).to_contain_text("A #10 pick counts for 5.8% of a #1")

    # Moving slider below 75 (50) restores Sky Blue
    curve_slider.fill("50")
    curve_slider.dispatch_event("input")
    expect(curve_label_text).to_have_css("color", "rgb(56, 189, 248)")
    expect(active_curve_line).to_have_css("stroke", "rgb(56, 189, 248)")

    # Pointer-drag magnetic friction detents hold at 25 and 75 across the detent window, then release smoothly
    box = curve_slider.bounding_box()
    assert box is not None
    pad = 6.8
    usable = box["width"] - 2 * pad
    y_mid = box["y"] + box["height"] / 2

    def x_for(pct: float) -> float:
        return box["x"] + pad + (pct / 100.0) * usable

    synthetic_page.mouse.move(x_for(20.0), y_mid)
    synthetic_page.mouse.down()
    synthetic_page.mouse.move(x_for(26.2), y_mid)
    assert curve_slider.input_value() == "25"
    synthetic_page.mouse.move(x_for(29.5), y_mid)
    assert int(curve_slider.input_value()) >= 28
    synthetic_page.mouse.move(x_for(74.0), y_mid)
    assert curve_slider.input_value() == "75"
    expect(active_curve_line).to_have_css("stroke", "rgb(242, 100, 48)")
    synthetic_page.mouse.up()

    synthetic_page.locator("#modal-tune [data-action='minimize-tune']").first.click()
    synthetic_page.locator("#live-tune-close").click()
    expect(live_bar).to_be_hidden()


def test_minimized_live_tuning_bar_mobile_compact_layout(
    synthetic_page: Page, server_url: str
) -> None:
    """On mobile (<640px), minimized Live-Tuning Bar shows [value] + mode label left and actions right on Row 1, with full-width slider on Row 2 below."""
    synthetic_page.set_viewport_size({"width": 375, "height": 667})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    synthetic_page.locator("#open-tune").click()
    synthetic_page.locator("#modal-tune [data-action='minimize-tune']").first.click()

    live_bar = synthetic_page.locator("#live-tune-bar")
    expect(live_bar).to_be_visible()
    expect(live_bar).to_have_css("user-select", "none")
    expect(synthetic_page.locator("#live-curve-slider")).to_have_css(
        "-webkit-tap-highlight-color", "rgba(0, 0, 0, 0)"
    )
    assert live_bar.locator(".live-snap-pill").count() == 0
    expect(synthetic_page.locator("#live-curve-val")).to_be_visible()
    expect(synthetic_page.locator("#live-curve-val")).to_have_text("25")
    expect(synthetic_page.locator("#live-curve-slider")).to_be_visible()
    expect(synthetic_page.locator("#live-curve-summary")).to_be_visible()
    expect(synthetic_page.locator("#live-curve-summary")).to_have_text("Consensus")

    # Slide to 5 (widest mode label: Ultra-Broad Consensus) and 75 -> Reset fits alongside Expand & Close without overlapping
    for val_str, expected_label in (("5", "Ultra-Broad Consensus"), ("75", "Conviction")):
        synthetic_page.locator("#live-curve-slider").fill(val_str)
        synthetic_page.locator("#live-curve-slider").dispatch_event("input")
        expect(synthetic_page.locator("#live-curve-val")).to_have_text(val_str)
        expect(synthetic_page.locator("#live-curve-summary")).to_have_text(expected_label)
        expect(synthetic_page.locator("#live-tune-reset")).to_be_visible()

        geometry = synthetic_page.evaluate(
            """() => {
                const inner = document.querySelector('#live-tune-bar .live-tune-inner').getBoundingClientRect();
                const slider = document.getElementById('live-curve-slider').getBoundingClientRect();
                const val = document.getElementById('live-curve-val').getBoundingClientRect();
                const summary = document.getElementById('live-curve-summary').getBoundingClientRect();
                const actions = document.querySelector('#live-tune-bar .live-tune-actions').getBoundingClientRect();
                const expandBtn = document.getElementById('live-tune-expand').getBoundingClientRect();
                const closeBtn = document.getElementById('live-tune-close').getBoundingClientRect();
                return {
                    innerWidth: inner.width,
                    innerRight: inner.right,
                    sliderWidth: slider.width,
                    sliderTop: slider.top,
                    valRight: val.right,
                    summaryBottom: summary.bottom,
                    summaryLeft: summary.left,
                    summaryRight: summary.right,
                    actionsBottom: actions.bottom,
                    actionsLeft: actions.left,
                    actionsRight: actions.right,
                    expandW: expandBtn.width,
                    expandH: expandBtn.height,
                    closeW: closeBtn.width,
                    closeH: closeBtn.height,
                };
            }"""
        )
        assert geometry["sliderWidth"] > geometry["innerWidth"] * 0.98
        assert geometry["valRight"] <= geometry["summaryLeft"]
        assert geometry["sliderTop"] >= geometry["summaryBottom"] - 1
        assert geometry["sliderTop"] >= geometry["actionsBottom"] - 1
        assert geometry["summaryLeft"] < geometry["actionsLeft"]
        assert geometry["summaryRight"] <= geometry["actionsLeft"] + 1
        assert geometry["actionsRight"] >= geometry["innerRight"] - 2
        assert geometry["expandW"] == 44 and geometry["expandH"] == 44
        assert geometry["closeW"] == 44 and geometry["closeH"] == 44


def test_tune_modal_mobile_header_and_curve_helper_above_slider(
    synthetic_page: Page, server_url: str
) -> None:
    """Tune Ranking modal spans header subtitle across full width beneath action buttons and renders curve mode helper above the slider."""
    synthetic_page.set_viewport_size({"width": 393, "height": 852})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)

    synthetic_page.locator("#open-tune").click()
    modal = synthetic_page.locator("#modal-tune")
    expect(modal).to_be_visible()

    helper = modal.locator("#helper-setting-ranking-curve_position")
    slider = modal.locator("#setting-ranking-curve_position")
    expect(helper).to_be_visible()
    expect(helper).to_contain_text("Mode: Consensus")
    expect(slider).to_have_attribute(
        "aria-describedby", "helper-setting-ranking-curve_position"
    )

    layout = synthetic_page.evaluate(
        """() => {
            const header = document.querySelector('#modal-tune > article > header');
            const headerStyle = getComputedStyle(header);
            const headerContentWidth =
                header.getBoundingClientRect().width -
                parseFloat(headerStyle.paddingLeft) -
                parseFloat(headerStyle.paddingRight);
            const headingRect = document.getElementById('tune-modal-heading').getBoundingClientRect();
            const actionsEl = header.querySelector('.modal-header-actions');
            const actions = actionsEl.getBoundingClientRect();
            const actionBtnSizes = Array.from(actionsEl.querySelectorAll('button')).map((b) => {
                const r = b.getBoundingClientRect();
                return {
                    w: Math.round(r.width * 100) / 100,
                    h: Math.round(r.height * 100) / 100,
                };
            });
            const subtitle = header.querySelector('hgroup > p').getBoundingClientRect();
            const label = document.getElementById('label-setting-ranking-curve_position').getBoundingClientRect();
            const helperRect = document.getElementById('helper-setting-ranking-curve_position').getBoundingClientRect();
            const sliderRect = document.getElementById('setting-ranking-curve_position').getBoundingClientRect();
            const vizRect = document.getElementById('curve-viz-stack').getBoundingClientRect();
            return {
                headerContentWidth,
                headingHeight: headingRect.height,
                actionBtnSizes,
                subtitleWidth: subtitle.width,
                subtitleRight: subtitle.right,
                actionsLeft: actions.left,
                labelBottom: label.bottom,
                helperTop: helperRect.top,
                helperBottom: helperRect.bottom,
                sliderCenterY: (sliderRect.top + sliderRect.bottom) / 2,
                sliderVisualThumbBottom: (sliderRect.top + sliderRect.bottom) / 2 + 12,
                vizTop: vizRect.top,
            };
        }"""
    )
    # "Tune Ranking" fits on a single line (<34px tall) alongside two 44x44px top-right buttons
    assert layout["headingHeight"] < 34
    assert layout["actionBtnSizes"] == [{"w": 44, "h": 44}, {"w": 44, "h": 44}]
    # Subtitle spans across the full modal header width underneath Minimize/Close buttons
    assert layout["subtitleWidth"] >= layout["headerContentWidth"] - 2
    assert layout["subtitleRight"] > layout["actionsLeft"] + 40
    # Curve helper sits between the label and the slider track/thumb, with clean space before the chart
    assert layout["helperTop"] >= layout["labelBottom"] - 1
    assert layout["helperBottom"] <= layout["sliderCenterY"] - 10
    assert layout["vizTop"] >= layout["sliderVisualThumbBottom"] + 6

    # All other <dialog> modals also expose 44x44px top-right close buttons
    modal.locator(".close-modal").first.click()
    for dialog_id in ("modal-stats", "modal-reviews", "modal-youtube", "modal-download", "modal-about"):
        size = synthetic_page.evaluate(
            """(id) => {
                const dlg = document.getElementById(id);
                dlg.showModal();
                const btn = dlg.querySelector('header .icon-close-btn');
                const r = btn.getBoundingClientRect();
                const res = {
                    w: Math.round(r.width * 100) / 100,
                    h: Math.round(r.height * 100) / 100,
                };
                dlg.close();
                return res;
            }""",
            dialog_id,
        )
        assert size == {"w": 44, "h": 44}, f"{dialog_id} close button was {size}"


def test_curve_visualizations_responsive_and_live_updates(
    synthetic_page: Page, server_url: str
) -> None:
    """Desktop/tablet show both Linear Curve SVG and Rank Equalizer; mobile shows only Rank Equalizer; slider updates both live."""
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    synthetic_page.locator("#open-tune").click()
    linear_panel = synthetic_page.locator("#curve-viz-linear")
    eq_panel = synthetic_page.locator("#curve-viz-equalizer")
    expect(linear_panel).to_be_visible()
    expect(eq_panel).to_be_visible()
    expect(linear_panel.locator(".curve-viz-title")).to_have_text(
        "Ranking Curve Plot (#1–#100)"
    )
    expect(linear_panel.locator(".curve-legend-cons")).to_have_text("Consensus (25)")
    expect(linear_panel.locator(".curve-legend-conv")).to_have_text("Conviction (75)")
    expect(linear_panel.locator("svg")).to_contain_text("% of #1 pick")
    expect(linear_panel.locator("svg")).to_contain_text("Rank on a critic's list")
    expect(eq_panel.locator(".curve-viz-title")).to_have_text("Weight by List Rank")
    expect(eq_panel.locator(".curve-viz-note")).to_have_text("% of a #1 pick")
    expect(eq_panel.locator(".curve-eq-caption")).to_have_text("Rank on a critic's list")
    assert synthetic_page.locator("#tune-equalizer-bars .curve-eq-col").count() == 8

    # Check default Consensus (25) values on Equalizer (#1=100%, #2=95.5% -> 96%, #10=70%)
    expect(
        synthetic_page.locator(".curve-eq-col[data-rank='1'] .curve-eq-pct")
    ).to_have_text("100%")
    expect(
        synthetic_page.locator(".curve-eq-col[data-rank='2'] .curve-eq-pct")
    ).to_have_text("96%")
    expect(
        synthetic_page.locator(".curve-eq-col[data-rank='10'] .curve-eq-pct")
    ).to_have_text("70%")

    initial_path_d = synthetic_page.locator(
        "#tune-linear-curve-svg .curve-active-line"
    ).get_attribute("d")
    assert initial_path_d and initial_path_d.startswith("M")

    # Drag curve slider to 100 -> SVG path and Equalizer bars update live (#2=12.5% -> 13%, #10=0.1%)
    curve_slider = synthetic_page.locator("#setting-ranking-curve_position")
    curve_slider.fill("100")
    curve_slider.dispatch_event("input")

    steep_path_d = synthetic_page.locator(
        "#tune-linear-curve-svg .curve-active-line"
    ).get_attribute("d")
    assert steep_path_d != initial_path_d
    expect(eq_panel.locator(".curve-viz-note")).to_have_text("Dashed = Default (25)")
    expect(
        synthetic_page.locator(".curve-eq-col[data-rank='2'] .curve-eq-pct")
    ).to_have_text("13%")
    expect(
        synthetic_page.locator(".curve-eq-col[data-rank='10'] .curve-eq-pct")
    ).to_have_text("0.1%")

    # Tablet (768px) still displays both panels
    synthetic_page.set_viewport_size({"width": 768, "height": 1024})
    expect(linear_panel).to_be_visible()
    expect(eq_panel).to_be_visible()

    # Mobile (390px) hides Linear Curve SVG and shows only Rank Equalizer
    synthetic_page.set_viewport_size({"width": 390, "height": 844})
    expect(linear_panel).to_be_hidden()
    expect(eq_panel).to_be_visible()

    # Minimized live-tuning bar never renders the curve visualizations
    synthetic_page.locator("#modal-tune [data-action='minimize-tune']").first.click()
    expect(synthetic_page.locator("#live-tune-bar")).to_be_visible()
    assert synthetic_page.locator("#live-tune-bar .curve-viz-panel").count() == 0


def test_inverse_kbd_style_and_responsive_source_names(
    synthetic_page: Page, server_url: str
) -> None:
    """Regular kbd badges use inverse dark-on-gray styling (keeping .score-primary-kbd blue); Tune source labels show full names on desktop/tablet and short names on mobile."""
    synthetic_page.emulate_media(color_scheme="dark")
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)

    # Verify inverse kbd vs special white-on-blue .score-primary-kbd on Ranking Details
    synthetic_page.locator("article.song-card").first.locator(
        "[data-action='show-stats']"
    ).click()
    expect(synthetic_page.locator("#modal-stats")).to_be_visible()
    kbd_colors = synthetic_page.evaluate(
        """() => {
            const primary = document.querySelector('#modal-stats .score-primary-kbd');
            const regular = document.querySelector('#modal-stats kbd:not(.score-primary-kbd)');
            return {
                primaryColor: getComputedStyle(primary).color,
                primaryBg: getComputedStyle(primary).backgroundColor,
                regularColor: getComputedStyle(regular).color,
                regularBg: getComputedStyle(regular).backgroundColor,
            };
        }"""
    )
    assert kbd_colors["primaryColor"] == "rgb(10, 15, 23)"
    assert kbd_colors["primaryBg"] == "rgb(56, 189, 248)"
    assert kbd_colors["regularColor"] == "rgb(10, 15, 23)"
    assert kbd_colors["regularBg"] == "rgb(232, 227, 214)"
    synthetic_page.locator("#modal-stats .close-modal").first.click()

    # Verify responsive full_name (desktop/tablet) vs short name (mobile) in Tune modal
    synthetic_page.locator("#open-tune").click()
    guardian_label = synthetic_page.locator("#label-setting-source_weight-guardian")
    full_span = guardian_label.locator(".source-name-full")
    short_span = guardian_label.locator(".source-name-short")
    expect(full_span).to_have_text("The Guardian")
    expect(short_span).to_have_text("Guardian")

    expect(full_span).to_be_visible()
    expect(short_span).to_be_hidden()

    synthetic_page.set_viewport_size({"width": 768, "height": 1024})
    expect(full_span).to_be_visible()
    expect(short_span).to_be_hidden()

    synthetic_page.set_viewport_size({"width": 390, "height": 844})
    expect(full_span).to_be_hidden()
    expect(short_span).to_be_visible()


def test_slider_touch_target_fill_track_and_no_row_dividers(
    synthetic_page: Page, server_url: str
) -> None:
    """Source slider rows have no divider lines, range inputs have >=44px hit height, and --range-pct tracks value changes."""
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")

    synthetic_page.locator("#open-tune").click()
    expect(synthetic_page.locator("#modal-tune")).to_be_visible()

    row_styles = synthetic_page.evaluate(
        """() => Array.from(document.querySelectorAll('.source-sliders-grid .slider-row')).map((row) => {
            const s = getComputedStyle(row);
            return {
                borderBottomStyle: s.borderBottomStyle,
                borderBottomWidth: s.borderBottomWidth,
            };
        })"""
    )
    assert len(row_styles) > 0
    for rs in row_styles:
        assert rs["borderBottomStyle"] == "none"
        assert rs["borderBottomWidth"] == "0px"

    curve_slider = synthetic_page.locator("#setting-ranking-curve_position")
    curve_box = curve_slider.bounding_box()
    assert curve_box is not None
    assert curve_box["height"] >= 44

    weight_slider = synthetic_page.locator("#setting-source_weight-pitchfork")
    weight_box = weight_slider.bounding_box()
    assert weight_box is not None
    assert weight_box["height"] >= 44

    assert curve_slider.evaluate("el => el.style.getPropertyValue('--range-pct').trim()") == "25.00%"
    curve_slider.fill("75")
    curve_slider.dispatch_event("input")
    assert curve_slider.evaluate("el => el.style.getPropertyValue('--range-pct').trim()") == "75.00%"

    weight_slider.fill("1.5")
    weight_slider.dispatch_event("input")
    assert weight_slider.evaluate("el => el.style.getPropertyValue('--range-pct').trim()") == "100.00%"

    # Live-tuning bar slider also meets >=44px touch target and syncs --range-pct
    synthetic_page.locator("#modal-tune [data-action='minimize-tune']").first.click()
    live_slider = synthetic_page.locator("#live-curve-slider")
    expect(live_slider).to_be_visible()
    live_box = live_slider.bounding_box()
    assert live_box is not None
    assert live_box["height"] >= 44
    assert live_slider.evaluate("el => el.style.getPropertyValue('--range-pct').trim()") == "75.00%"


def test_theme_auto_detection_default_dark_and_hamburger_selector(
    synthetic_page: Page,
    server_url: str,
    browser,
    synthetic_data_bytes: bytes,
) -> None:
    """Auto mode follows OS light/dark (defaulting to Dark when unknown/unset), while the Hamburger menu's Theme selector persists Light or Dark overrides cleanly."""
    # 1. Unknown / unset environment preference (neither `light` nor `dark` matches) defaults strictly to Dark
    unset_ctx = browser.new_context(viewport={"width": 1280, "height": 800})
    unset_page = unset_ctx.new_page()
    unset_page.route(
        "**/data/2026/data.json",
        lambda route: route.fulfill(
            status=200,
            content_type="application/json",
            body=synthetic_data_bytes,
        ),
    )
    unset_page.add_init_script(
        """(() => {
            const orig = window.matchMedia ? window.matchMedia.bind(window) : null;
            window.matchMedia = (query) => {
                if (typeof query === 'string' && query.includes('prefers-color-scheme')) {
                    return {
                        matches: false,
                        media: query,
                        onchange: null,
                        addEventListener() {},
                        removeEventListener() {},
                        addListener() {},
                        removeListener() {},
                        dispatchEvent() { return false; },
                    };
                }
                return orig ? orig(query) : { matches: false, media: query };
            };
        })();"""
    )
    unset_page.goto(f"{server_url}/2026/")
    unset_page.wait_for_selector("article.song-card")
    expect(unset_page.locator("html")).to_have_attribute("data-skin", "dark")
    expect(unset_page.locator('meta[name="theme-color"]')).to_have_attribute(
        "content", "#0a0f17"
    )
    unset_ctx.close()

    # 2. URL `?skin=light` does not override OS dark preference (pure localStorage + Auto)
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.emulate_media(color_scheme="dark")
    synthetic_page.goto(f"{server_url}/2026/?skin=light")
    synthetic_page.wait_for_selector("article.song-card")
    expect(synthetic_page.locator("html")).to_have_attribute("data-skin", "dark")

    # Tune modal contains zero theme controls
    synthetic_page.locator("#open-tune").click()
    expect(synthetic_page.locator("#modal-tune")).to_be_visible()
    assert (
        synthetic_page.locator("#modal-tune [data-action='set-theme']").count() == 0
    )
    assert synthetic_page.locator("#modal-tune .tune-theme-section").count() == 0
    synthetic_page.locator("#modal-tune .close-modal").first.click()

    # 3. Automatic OS `light` vs `dark` switching & Daylight Ivory + inverted year switch
    synthetic_page.emulate_media(color_scheme="light")
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    expect(synthetic_page.locator("html")).to_have_attribute("data-skin", "light")
    expect(synthetic_page.locator('meta[name="theme-color"]')).to_have_attribute(
        "content", "#f3f2ed"
    )
    light_styles = synthetic_page.evaluate(
        """() => {
            const body = getComputedStyle(document.body);
            const yearPill = getComputedStyle(document.getElementById('site-year-pill'));
            return {
                canvasBg: body.backgroundColor,
                yearBg: yearPill.backgroundColor,
                yearFg: yearPill.color,
            };
        }"""
    )
    assert light_styles["canvasBg"] == "rgb(243, 242, 237)"  # #f3f2ed Daylight Ivory
    assert light_styles["yearBg"] == "rgb(23, 33, 51)"  # #172133 inverted dark pill
    assert light_styles["yearFg"] == "rgb(125, 211, 252)"  # #7dd3fc sky digits

    # 4. Hamburger menu layout (`Edition` -> `Theme` -> divider -> Export actions -> divider -> Info pages) & localStorage persistence
    synthetic_page.locator("#hamburger-btn").click()
    expect(synthetic_page.locator("#hamburger-menu")).to_be_visible()
    menu_geometry = synthetic_page.evaluate(
        """() => {
            const edition = document.getElementById('menu-year-switcher');
            const theme = document.getElementById('menu-theme-switcher');
            const lists = document.querySelectorAll('#hamburger-menu ul');
            const exportList = lists[0];
            const infoList = lists[1];
            return {
                listCount: lists.length,
                editionTop: edition.getBoundingClientRect().top,
                themeTop: theme.getBoundingClientRect().top,
                listTop: exportList.getBoundingClientRect().top,
                infoListTop: infoList ? infoList.getBoundingClientRect().top : 0,
                editionBorderBottom: getComputedStyle(edition).borderBottomStyle,
                themeBorderBottom: getComputedStyle(theme).borderBottomStyle,
                infoListBorderTop: infoList ? getComputedStyle(infoList).borderTopStyle : 'none',
            };
        }"""
    )
    assert menu_geometry["listCount"] == 2
    assert (
        menu_geometry["editionTop"]
        < menu_geometry["themeTop"]
        < menu_geometry["listTop"]
        < menu_geometry["infoListTop"]
    )
    assert menu_geometry["editionBorderBottom"] == "none"
    assert menu_geometry["themeBorderBottom"] == "solid"
    assert menu_geometry["infoListBorderTop"] == "solid"

    auto_btn = synthetic_page.locator(
        "#hamburger-menu [data-action='set-theme'][data-theme='auto']"
    )
    light_btn = synthetic_page.locator(
        "#hamburger-menu [data-action='set-theme'][data-theme='light']"
    )
    dark_btn = synthetic_page.locator(
        "#hamburger-menu [data-action='set-theme'][data-theme='dark']"
    )
    expect(auto_btn).to_have_attribute("aria-checked", "true")
    expect(light_btn).to_have_text("Light")
    expect(dark_btn).to_have_text("Dark")
    assert (
        synthetic_page.evaluate("() => window.localStorage.getItem('stereo-record-theme')")
        is None
    )

    dark_btn.click()
    expect(synthetic_page.locator("#hamburger-menu")).to_be_visible()
    expect(synthetic_page.locator("html")).to_have_attribute("data-skin", "dark")
    expect(dark_btn).to_have_attribute("aria-checked", "true")
    assert (
        synthetic_page.evaluate("() => window.localStorage.getItem('stereo-record-theme')")
        == "dark"
    )
    expect(synthetic_page.locator("#open-tune-label")).to_have_text("Tune")
    assert synthetic_page.url.endswith("/2026/")

    # Tuning a ranking slider writes only ranking params (`?curve=75`), never `skin=`
    synthetic_page.evaluate("window.updateSetting('ranking', 'curve_position', 75)")
    synthetic_page.wait_for_timeout(200)
    assert synthetic_page.url.endswith("/2026/?curve=75")

    # Reload & switch to /2025/ while OS is still `light` -> persisted Dark override wins pre-paint
    synthetic_page.reload()
    synthetic_page.wait_for_selector("article.song-card")
    expect(synthetic_page.locator("html")).to_have_attribute("data-skin", "dark")

    synthetic_page.goto(f"{server_url}/2025/")
    synthetic_page.wait_for_selector("article.song-card")
    expect(synthetic_page.locator("html")).to_have_attribute("data-skin", "dark")

    # Arrow-key navigation inside Hamburger menu's Theme radiogroup switches Dark -> Auto -> Light
    synthetic_page.locator("#hamburger-btn").click()
    dark_btn = synthetic_page.locator(
        "#hamburger-menu [data-action='set-theme'][data-theme='dark']"
    )
    dark_btn.focus()
    synthetic_page.keyboard.press("ArrowRight")  # wraps Dark -> Auto (clears localStorage, OS is light)
    expect(auto_btn).to_have_attribute("aria-checked", "true")
    assert (
        synthetic_page.evaluate("() => window.localStorage.getItem('stereo-record-theme')")
        is None
    )
    expect(synthetic_page.locator("html")).to_have_attribute("data-skin", "light")
    synthetic_page.emulate_media(color_scheme="dark")
    expect(synthetic_page.locator("html")).to_have_attribute("data-skin", "dark")

    synthetic_page.keyboard.press("ArrowRight")  # Auto -> Light override
    expect(light_btn).to_have_attribute("aria-checked", "true")
    assert (
        synthetic_page.evaluate("() => window.localStorage.getItem('stereo-record-theme')")
        == "light"
    )
    expect(synthetic_page.locator("html")).to_have_attribute("data-skin", "light")


def test_artist_options_toggles_url_sync_stats_breakdown_and_reset(
    synthetic_page: Page, server_url: str
) -> None:
    """Artist Acclaim Boost and One Song Per Artist switches update rankings, URL, Ranking Details, and Reset cleanly."""
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/?n=all")
    synthetic_page.wait_for_selector("article.song-card")
    assert synthetic_page.locator("article.song-card").count() == 30
    assert synthetic_page.locator("article.song-card .acclaim-badge").count() == 0

    # Default Ranking Details on #1 Aurora Borealis omits Artist Acclaim Boost rows
    synthetic_page.locator("article.song-card").first.locator(
        "[data-action='show-stats']"
    ).click()
    expect(synthetic_page.locator("#modal-stats")).to_be_visible()
    assert synthetic_page.locator("#stats-artist-boost-section").count() == 0
    synthetic_page.locator("#modal-stats .close-modal").first.click()

    # Open Tune modal and toggle Artist Acclaim Boost ON via its switch
    synthetic_page.locator("#open-tune").click()
    boost_switch = synthetic_page.locator("#setting-ranking-artist_boost")
    one_switch = synthetic_page.locator("#setting-ranking-one_per_artist")
    expect(boost_switch).not_to_be_checked()
    expect(one_switch).not_to_be_checked()

    boost_switch.click()
    expect(boost_switch).to_be_checked()
    expect(synthetic_page.locator("#open-tune-label")).to_have_text("Tuned")
    expect(
        synthetic_page.locator("#label-setting-ranking-artist_boost")
    ).to_have_class("toggle-label customized-label")
    synthetic_page.wait_for_timeout(200)
    assert "artist_boost=1" in synthetic_page.url
    assert "one_per_artist" not in synthetic_page.url

    # Lead song of multi-song artist Neon Velvet ('Aurora Borealis') renders static borderless blue +Acclaim pill;
    # sibling track ('Bundled Echoes') and single-song artists ('Obsidian Crown') do not.
    lead_badge = synthetic_page.locator(
        "article.song-card[data-song-id='USRC12600001'] h4 .acclaim-badge"
    )
    expect(lead_badge).to_have_text("+Acclaim")
    expect(lead_badge).to_have_css("border-top-width", "0px")
    expect(lead_badge).to_have_css("color", "rgb(56, 189, 248)")
    tooltip_attr = lead_badge.get_attribute("data-tooltip") or ""
    assert tooltip_attr.startswith("Boosted +0.")
    assert tooltip_attr.endswith("from 1 other cited song")
    assert (
        synthetic_page.locator(
            "article.song-card[data-song-id='USRC12600003'] .acclaim-badge"
        ).count()
        == 0
    )
    assert (
        synthetic_page.locator(
            "article.song-card[data-song-id='USRC12600002'] .acclaim-badge"
        ).count()
        == 0
    )

    # Toggle One Song Per Artist ON -> Neon Velvet's second song ('Bundled Echoes') is filtered out (30 -> 29)
    one_switch.click()
    expect(one_switch).to_be_checked()
    expect(synthetic_page.locator("#eligible-songs-counter")).to_contain_text(
        "Including 29 of 30 songs"
    )
    synthetic_page.wait_for_timeout(200)
    assert "artist_boost=1" in synthetic_page.url
    assert "one_per_artist=1" in synthetic_page.url
    assert synthetic_page.locator("article.song-card").count() == 29

    synthetic_page.locator("#modal-tune .close-modal").first.click()

    # Narrow mobile (320px): tapping +Acclaim opens tooltip cleanly within viewport with zero horizontal scroll overflow
    synthetic_page.set_viewport_size({"width": 320, "height": 667})
    lead_badge.click()
    expect(lead_badge).to_have_attribute("data-tooltip-open", "true")
    mobile_bounds = synthetic_page.evaluate(
        """() => {
            const badge = document.querySelector("article.song-card[data-song-id='USRC12600001'] h4 .acclaim-badge");
            const rect = badge.getBoundingClientRect();
            const tipW = parseFloat(getComputedStyle(badge, '::after').width) || 0;
            const placement = badge.getAttribute('data-placement') || 'center';
            let tipLeft, tipRight;
            if (placement === 'top-start') {
                tipLeft = rect.left;
                tipRight = rect.left + tipW;
            } else if (placement === 'top-end') {
                tipRight = rect.right;
                tipLeft = rect.right - tipW;
            } else {
                const cx = (rect.left + rect.right) / 2;
                tipLeft = cx - tipW / 2;
                tipRight = cx + tipW / 2;
            }
            return {
                scrollWidth: document.documentElement.scrollWidth,
                tipLeft,
                tipRight,
            };
        }"""
    )
    assert mobile_bounds["scrollWidth"] <= 320
    assert mobile_bounds["tipLeft"] >= 4
    assert mobile_bounds["tipRight"] <= 316
    lead_badge.click()
    expect(lead_badge).not_to_have_attribute("data-tooltip-open", "true")
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})

    # Ranking Details on #1 Aurora Borealis now shows Song Score, Artist Acclaim Boost, and Bundled Echoes breakdown
    synthetic_page.locator("article.song-card").first.locator(
        "[data-action='show-stats']"
    ).click()
    expect(synthetic_page.locator("#modal-stats")).to_be_visible()
    expect(synthetic_page.locator("#modal-stats")).to_contain_text("Song Score")
    expect(synthetic_page.locator("#stats-artist-boost-section")).to_be_visible()
    expect(synthetic_page.locator("#stats-artist-boost-section")).to_contain_text(
        "Bundled Echoes"
    )
    expect(synthetic_page.locator("#stats-artist-boost-section")).to_contain_text(
        "(2 lists)"
    )
    synthetic_page.locator("#modal-stats .close-modal").first.click()

    # Single-song artist (#2 Obsidian Crown) has no Artist Acclaim Boost breakdown section
    synthetic_page.locator("article.song-card").nth(1).locator(
        "[data-action='show-stats']"
    ).click()
    expect(synthetic_page.locator("#modal-stats")).to_be_visible()
    assert synthetic_page.locator("#stats-artist-boost-section").count() == 0
    synthetic_page.locator("#modal-stats .close-modal").first.click()

    # Deep-link reload preserves both switches checked and 29 filtered songs
    synthetic_page.reload()
    synthetic_page.wait_for_selector("article.song-card")
    assert synthetic_page.locator("article.song-card").count() == 29
    synthetic_page.locator("#open-tune").click()
    expect(synthetic_page.locator("#setting-ranking-artist_boost")).to_be_checked()
    expect(synthetic_page.locator("#setting-ranking-one_per_artist")).to_be_checked()

    # Reset restores defaults (both unchecked, 30 songs, no artist params in URL)
    synthetic_page.locator("#reset-defaults").click()
    expect(synthetic_page.locator("#setting-ranking-artist_boost")).not_to_be_checked()
    expect(synthetic_page.locator("#setting-ranking-one_per_artist")).not_to_be_checked()
    expect(synthetic_page.locator("#open-tune-label")).to_have_text("Tune")
    assert synthetic_page.locator("article.song-card").count() == 30
    assert synthetic_page.locator("article.song-card .acclaim-badge").count() == 0
    assert "artist_boost" not in synthetic_page.url
    assert "one_per_artist" not in synthetic_page.url


def test_zero_weight_muted_source_pills_stats_and_reviews(
    synthetic_page: Page, server_url: str
) -> None:
    """Setting a source weight to 0.00 dims its card pill in place (keeping it clickable for Reviews with muted title/badge), shows (Muted) + muted 0.00 badge in Ranking Details, dims the Tune slider row, persists across URL reload, and passes axe in Dark & Light modes."""
    from axe_playwright_python.sync_playwright import Axe

    def assert_axe_clean(context_label: str) -> None:
        res = Axe().run(synthetic_page)
        serious = [
            v
            for v in res.response.get("violations", [])
            if v.get("impact") in ("critical", "serious")
        ]
        assert serious == [], f"{context_label} WCAG AA violations: {serious}"

    synthetic_page.emulate_media(color_scheme="dark")
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)

    aurora_card = synthetic_page.locator("article.song-card[data-song-id='USRC12600001']")
    initial_order = aurora_card.locator("button.source-pill").evaluate_all(
        "els => els.map(el => el.dataset.source)"
    )
    assert "Pitchfork" in initial_order
    assert aurora_card.locator("button.source-pill.is-muted").count() == 0

    # Open Tune modal and mute Pitchfork (0.00)
    synthetic_page.locator("#open-tune").click()
    expect(synthetic_page.locator("#modal-tune")).to_be_visible()
    pf_slider = synthetic_page.locator("#setting-source_weight-pitchfork")
    pf_row = pf_slider.locator("xpath=ancestor::div[contains(@class, 'slider-row')]")
    expect(pf_row).not_to_have_class(re.compile(r"\bis-muted-source\b"))

    pf_slider.fill("0")
    pf_slider.dispatch_event("input")
    expect(pf_row).to_have_class(re.compile(r"\bis-muted-source\b"))
    expect(synthetic_page.locator("#val-setting-source_weight-pitchfork")).to_have_text(
        "0.00"
    )
    assert_axe_clean("Tune modal with muted 0.00 source (dark)")
    synthetic_page.locator("#modal-tune .close-modal").first.click()

    # Card keeps Pitchfork pill in its exact slot order, styled muted & still clickable
    muted_order = aurora_card.locator("button.source-pill").evaluate_all(
        "els => els.map(el => el.dataset.source)"
    )
    assert muted_order == initial_order
    pf_pill = aurora_card.locator("button.source-pill[data-source='Pitchfork']")
    expect(pf_pill).to_have_class("source-pill is-muted")
    expect(pf_pill).to_have_attribute(
        "title", "Read Pitchfork review (muted · 0 weight)"
    )

    pill_colors = aurora_card.evaluate(
        """card => {
            const muted = card.querySelector("button.source-pill[data-source='Pitchfork']");
            const mutedRank = muted.querySelector('b');
            const active = card.querySelector("button.source-pill:not(.is-muted)");
            const activeRank = active.querySelector('b');
            return {
                mutedBg: getComputedStyle(muted).backgroundColor,
                mutedColor: getComputedStyle(muted).color,
                mutedRankColor: getComputedStyle(mutedRank).color,
                activeColor: getComputedStyle(active).color,
                activeRankColor: getComputedStyle(activeRank).color,
            };
        }"""
    )
    assert pill_colors["mutedBg"] == "rgba(0, 0, 0, 0)"
    assert pill_colors["mutedColor"] == pill_colors["mutedRankColor"]
    assert pill_colors["mutedRankColor"] != pill_colors["activeRankColor"]
    assert_axe_clean("Song cards with muted 0.00 source pill (dark)")

    # Clicking muted pill still opens Reviews modal with muted title, rank, & category indicator
    pf_pill.click()
    expect(synthetic_page.locator("#modal-reviews")).to_be_visible()
    pf_review = synthetic_page.locator(
        "#modal-reviews article.review-entry[data-source='Pitchfork']"
    )
    expect(pf_review).to_have_class("review-entry is-muted")
    expect(pf_review.locator(".review-cluster-label")).to_contain_text(
        "Muted (0 weight)"
    )
    review_colors = synthetic_page.evaluate(
        """() => {
            const mutedH4 = document.querySelector("#modal-reviews article.review-entry.is-muted h4");
            const activeH4 = document.querySelector("#modal-reviews article.review-entry:not(.is-muted) h4");
            return {
                mutedTitleColor: getComputedStyle(mutedH4).color,
                activeTitleColor: getComputedStyle(activeH4).color,
            };
        }"""
    )
    assert review_colors["mutedTitleColor"] != review_colors["activeTitleColor"]
    assert_axe_clean("Reviews modal with muted 0.00 source (dark)")
    synthetic_page.locator("#modal-reviews .close-modal").first.click()

    # Ranking Details marks Pitchfork row muted with (Muted) suffix (no strikethrough) and kbd-muted 0.00
    aurora_card.locator("[data-action='show-stats']").click()
    stats_modal = synthetic_page.locator("#modal-stats")
    expect(stats_modal).to_be_visible()
    expect(stats_modal).to_contain_text("4 / 5")
    muted_row = stats_modal.locator("tr.stats-row-muted")
    expect(muted_row).to_have_count(1)
    expect(muted_row).to_contain_text("Pitchfork")
    expect(muted_row.locator(".stats-muted-label")).to_have_text("(Muted)")
    expect(muted_row.locator("kbd.kbd-muted")).to_have_text("0.00")
    text_deco = muted_row.locator(".stats-source-text").evaluate(
        "el => getComputedStyle(el).textDecorationLine"
    )
    assert text_deco == "none"
    assert_axe_clean("Ranking Details modal with muted 0.00 row (dark)")
    stats_modal.locator(".close-modal").first.click()

    # Verify Light skin WCAG AA contrast across cards, Reviews, Ranking Details, and Tune modal
    synthetic_page.locator("#hamburger-btn").click()
    synthetic_page.locator("[data-action='set-theme'][data-theme='light']").click()
    synthetic_page.keyboard.press("Escape")
    expect(synthetic_page.locator("html")).to_have_attribute("data-skin", "light")
    assert_axe_clean("Song cards with muted 0.00 source pill (light)")

    pf_pill.click()
    expect(synthetic_page.locator("#modal-reviews")).to_be_visible()
    assert_axe_clean("Reviews modal with muted 0.00 source (light)")
    synthetic_page.locator("#modal-reviews .close-modal").first.click()

    aurora_card.locator("[data-action='show-stats']").click()
    expect(stats_modal).to_be_visible()
    assert_axe_clean("Ranking Details modal with muted 0.00 row (light)")
    stats_modal.locator(".close-modal").first.click()

    # Reloading directly from ?w_pitchfork=0.00 preserves muted card pill and muted Tune slider row
    synthetic_page.wait_for_timeout(300)
    assert "w_pitchfork=0" in synthetic_page.url
    synthetic_page.reload()
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)
    expect(
        aurora_card.locator("button.source-pill[data-source='Pitchfork']")
    ).to_have_class("source-pill is-muted")

    synthetic_page.locator("#open-tune").click()
    expect(pf_row).to_have_class(re.compile(r"\bis-muted-source\b"))
    assert_axe_clean("Tune modal with muted 0.00 source (light)")

    # Reset clears muted classes across Tune, cards, and Ranking Details
    synthetic_page.locator("#reset-defaults").click()
    expect(pf_row).not_to_have_class(re.compile(r"\bis-muted-source\b"))
    synthetic_page.locator("#modal-tune .close-modal").first.click()
    assert aurora_card.locator("button.source-pill.is-muted").count() == 0


def test_custom_ranking_summary_banner_and_copy_link(
    synthetic_page: Page, server_url: str
) -> None:
    """Shared custom URLs show a summary bar above #1 with Copy link / Tune / Reset actions, Tune modal footer Copy link flushes URL synchronously, 320px mobile avoids overflow, and Dark/Light pass axe."""
    from axe_playwright_python.sync_playwright import Axe

    def assert_axe_clean(context_label: str) -> None:
        res = Axe().run(synthetic_page)
        serious = [
            v
            for v in res.response.get("violations", [])
            if v.get("impact") in ("critical", "serious")
        ]
        assert serious == [], f"{context_label} WCAG AA violations: {serious}"

    synthetic_page.add_init_script(
        """(() => {
            window.__copiedUrls = [];
            Object.defineProperty(navigator, 'clipboard', {
                configurable: true,
                value: {
                    writeText: async (text) => {
                        window.__copiedUrls.push(String(text));
                    },
                },
            });
        })();"""
    )

    # 1. Default ranking (and view-only search/pagination params) keeps #tuned-banner hidden
    synthetic_page.emulate_media(color_scheme="dark")
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})
    synthetic_page.goto(f"{server_url}/2026/?q=Aurora")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)
    banner = synthetic_page.locator("#tuned-banner")
    expect(banner).to_be_hidden()

    # 2. Deep-linked custom ranking URL renders #tuned-banner with human-readable explanation
    custom_qs = "?curve=75&artist_boost=1&w_pitchfork=0.00&w_stereogum=1.50&sr_guardian=12"
    synthetic_page.goto(f"{server_url}/2026/{custom_qs}")
    synthetic_page.wait_for_selector("article.song-card")
    disable_animations(synthetic_page)

    expect(banner).to_be_visible()
    summary = synthetic_page.locator("#tuned-banner-summary")
    expect(summary).to_have_text(
        "Conviction (75) · Acclaim Boost · Pitchfork muted · 1 weight adjusted · 1 shadow rank adjusted"
    )
    assert_axe_clean("Tuned ranking summary banner (dark)")

    # 3. Clicking Copy link on #tuned-banner writes full URL & shows Copied! confirmation
    banner_copy = synthetic_page.locator("#banner-copy-link")
    expect(banner_copy.locator(".copy-link-label")).to_have_text("Copy link")
    banner_copy.click()
    expect(banner_copy).to_have_class(re.compile(r"\bis-copied\b"))
    expect(banner_copy.locator(".copy-link-label")).to_have_text("Copied!")
    copied_1 = synthetic_page.evaluate("() => window.__copiedUrls.at(-1)")
    assert "curve=75" in copied_1
    assert "artist_boost=1" in copied_1
    assert "w_pitchfork=0.00" in copied_1
    assert "w_stereogum=1.50" in copied_1
    assert "sr_guardian=12" in copied_1
    assert_axe_clean("Tuned ranking summary banner in Copied! state (dark)")

    # 4. Light skin WCAG AA check on #tuned-banner (including Copied! state)
    synthetic_page.locator("#hamburger-btn").click()
    synthetic_page.locator("[data-action='set-theme'][data-theme='light']").click()
    synthetic_page.keyboard.press("Escape")
    expect(synthetic_page.locator("html")).to_have_attribute("data-skin", "light")
    banner_copy.click()
    expect(banner_copy).to_have_class(re.compile(r"\bis-copied\b"))
    assert_axe_clean("Tuned ranking summary banner in Copied! state (light)")

    # 5. Narrow 320px mobile check: banner wraps cleanly with zero horizontal overflow & right-justified actions
    synthetic_page.set_viewport_size({"width": 320, "height": 667})
    mobile_banner_geo = synthetic_page.evaluate(
        """() => {
            const b = document.getElementById('tuned-banner');
            const bStyle = getComputedStyle(b);
            const bRect = b.getBoundingClientRect();
            const aRect = b.querySelector('.tuned-banner-actions').getBoundingClientRect();
            const innerRight = bRect.right - parseFloat(bStyle.borderRightWidth) - parseFloat(bStyle.paddingRight);
            return {
                scrollWidth: document.documentElement.scrollWidth,
                actionsRightDelta: Math.abs(innerRight - aRect.right),
            };
        }"""
    )
    assert mobile_banner_geo["scrollWidth"] <= 320
    assert mobile_banner_geo["actionsRightDelta"] <= 2
    synthetic_page.set_viewport_size({"width": 1280, "height": 800})

    # 6. Banner Tune button opens #modal-tune; footer Copy link flushes synchronous slider changes immediately
    banner.locator("[data-action='open-tune-modal']").click()
    expect(synthetic_page.locator("#modal-tune")).to_be_visible()
    min_src_slider = synthetic_page.locator("#setting-ranking-min_sources")
    min_src_slider.fill("2")
    min_src_slider.dispatch_event("input")

    # Moving a setting immediately clears any prior Copied! feedback; clicking #tune-copy-link flushes min_sources=2
    tune_copy = synthetic_page.locator("#tune-copy-link")
    expect(tune_copy.locator(".copy-link-label")).to_have_text("Copy link")
    tune_copy.click()
    expect(tune_copy).to_have_class(re.compile(r"\bis-copied\b"))
    expect(tune_copy.locator(".copy-link-label")).to_have_text("Copied!")
    copied_2 = synthetic_page.evaluate("() => window.__copiedUrls.at(-1)")
    assert "min_sources=2" in copied_2
    assert_axe_clean("Tune modal with footer Copied! state (light)")
    synthetic_page.locator("#modal-tune .close-modal").first.click()

    expect(summary).to_contain_text("2+ lists required")

    # 7. Clicking Reset on #tuned-banner hides the banner, restores Tune button, and strips ranking params from URL
    banner.locator("[data-action='reset-ranking']").click()
    expect(banner).to_be_hidden()
    expect(synthetic_page.locator("#open-tune-label")).to_have_text("Tune")
    assert "?" not in synthetic_page.url

    # 8. Multi-source & plural summary formatting (2 muted vs. 3+ muted, One song per artist, plural weights & shadow ranks)
    synthetic_page.goto(
        f"{server_url}/2026/?one_per_artist=1&w_consequence=0&w_pitchfork=0&w_stereogum=1.20&w_hnhh=0.50&sr_guardian=12&sr_rough_trade=20"
    )
    synthetic_page.wait_for_selector("article.song-card")
    expect(banner).to_be_visible()
    expect(summary).to_have_text(
        "One song per artist · Consequence & Pitchfork muted · 2 weights adjusted · 2 shadow ranks adjusted"
    )

    synthetic_page.goto(
        f"{server_url}/2026/?w_consequence=0&w_pitchfork=0&w_stereogum=0"
    )
    synthetic_page.wait_for_selector("article.song-card")
    expect(summary).to_have_text("3 lists muted")


