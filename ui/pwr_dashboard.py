# ui/pwr_dashboard.py — PWR operational dashboard.
# Three-mode timescale view (STRATEGIC / OPERATIONAL / TRANSIENT) via TimescaleContext.
# Calls solvers only; no physics in this module.

from __future__ import annotations

__all__ = ["render_pwr_dashboard", "render_pwr"]

import time

import numpy as np
import plotly.graph_objects as go
import streamlit as st

from config import (
    CP_COOLANT,
    IDX_N, IDX_TCOOL, IDX_TFUEL, IDX_XE,
    MDOT_RATED,
    P_RATED_TH,
    RATED_FLUX,
    T_INLET,
    pcm,
)
from models.pwr import xenon as xe_model
from solvers.short_scale import (
    build_steady_state,
    make_rod_step,
    reactivity_components,
    run_pwr_short,
    run_pwr_short_load_follow,
)
from ui.data_panel import render_data_panel
from ui.info_blurbs import blurb
from ui.layout import (
    ensure_sim_run_id,
    render_dashboard_header,
    render_main_charts_area,
    render_side_reference_panels,
)
from ui.reactor_cards import render_reactor_card
from ui.schematic_pwr import render_pwr_schematics
from ui.timescale_context import (
    TimescaleMode,
    TimescaleContext,
    figures_operational,
    figures_strategic,
    figures_transient,
    render_operational_kpis,
    render_strategic_kpis,
    render_timescale_context,
    render_transient_kpis,
)


def render_pwr_dashboard() -> None:
    """Main PWR dashboard: three-mode timescale, 3-column grid, mode KPIs, charts."""
    from cache.baseline import ensure_baseline_pwr, interpolate_baseline

    if "baseline_pwr" not in st.session_state:
        with st.spinner("Pre-computing 60-year baseline (first load)…"):
            ensure_baseline_pwr(st.session_state)

    baseline_ready = "baseline_pwr" in st.session_state
    render_dashboard_header(baseline_ready=baseline_ready, reactor_label="PWR")

    # ── Three-mode timescale context (replaces single timeline bar) ──────────
    tc: TimescaleContext = render_timescale_context(key_prefix="pwr_ts")
    anchor = tc.anchor
    st.session_state["_pwr_last_tc"] = tc   # used by legacy shim

    # Update baseline snapshot for the current anchor position
    snap = st.session_state.get("pwr_last_snapshot")
    if baseline_ready:
        snap = interpolate_baseline(
            st.session_state["baseline_pwr"], anchor.t_anchor_years
        )
        st.session_state["pwr_last_snapshot"] = snap

    # ── Plant alarm panel ────────────────────────────────────────────────────
    from ui.alarm_panel import render_alarm_panel
    short_sol   = st.session_state.get("pwr_short_sol")
    short_comps = st.session_state.get("pwr_short_comps")
    flow_frac   = st.session_state.get("pwr_ctrl_flow_frac", 1.0)
    render_alarm_panel(snap=snap, short_sol=short_sol, short_comps=short_comps,
                       flow_frac=flow_frac)

    # ── Three-column grid ─────────────────────────────────────────────────────
    left, center, right = st.columns([1, 2.2, 1.1])

    with left:
        render_reactor_card("PWR")
        render_side_reference_panels("PWR", tc.mode.lower())

        # Additions 1+2: temperature breakdown + DNBR (stores live_dnbr for alarm panel)
        from ui.plant_state_panel import render_temperature_stack, render_reactivity_coefficients
        power_for_panel = snap.get("power_frac", 1.0) if snap else 1.0
        render_temperature_stack(power_for_panel, flow_frac)

        # Addition 3: live reactivity coefficients (uses coolant T derived from power)
        T_cool_for_rc = (
            float(T_INLET)
            + float(P_RATED_TH) * power_for_panel
            / (float(MDOT_RATED) * max(flow_frac, 1e-6) * float(CP_COOLANT))
        )
        rod_w_pcm = float(st.session_state.get("pwr_c_rod", 0) or
                          st.session_state.get("pwr_c_anchor_rod", 0))
        boron_for_rc = float(snap.get("boron_ppm", 1200.0)) if snap else 1200.0
        render_reactivity_coefficients(T_cool_for_rc, rod_w_pcm, B_ppm=boron_for_rc)

    with right:
        controls = _render_pwr_control_center(tc)
        run_clicked = st.button(
            "▶ RUN SIMULATION",
            type="primary",
            key="pwr_run_main",
            use_container_width=True,
            help=blurb("run_simulation"),
        )
        reset_clicked = st.button(
            "↺ Reset to nominal",
            key="pwr_reset_nominal",
            use_container_width=True,
            help="Clear all simulation results and return sliders to hot full power defaults.",
        )
        if reset_clicked:
            _reset_to_nominal()
        if run_clicked:
            st.session_state["sim_run_id"] = f"sim-{int(time.time() * 1000)}"
            # Record which mode produced these figures so stale figures can be cleared.
            st.session_state["pwr_last_figures_mode"] = tc.mode
            _dispatch_pwr_run(controls, anchor, snap or {}, tc)

    with center:
        if snap:
            short_sol = st.session_state.get("pwr_short_sol")
            rod_in = max(0.0, 1.0 - snap.get("power_frac", 1.0))
            step_pcm = controls.get("step_pcm", 0)
            if step_pcm:
                rod_in = min(1.0, rod_in + abs(step_pcm) / 200.0)
            render_pwr_schematics(snap, short_sol=short_sol, rod_fraction_in=rod_in)
        else:
            st.info("Select timeline position — baseline loading.")

    # ── Mode-specific KPI strip ───────────────────────────────────────────────
    if snap:
        _render_mode_kpis(tc, snap, controls)

    # ── STRATEGIC-mode Plant Lifetime panel (5-track + fuel cycle + CF + aging) ─
    if tc.mode == TimescaleMode.STRATEGIC and baseline_ready:
        from ui.plant_lifetime_panel import render_plant_lifetime_panel
        render_plant_lifetime_panel(
            st.session_state["baseline_pwr"],
            snap=snap,
            plant_age_years=tc.plant_age_years,
            key_prefix="pwr_strat",
        )

    # ── OPERATIONAL-mode xenon transient panel ────────────────────────────────
    if tc.mode == TimescaleMode.OPERATIONAL:
        from ui.xenon_transient_chart import render_xenon_transient_chart
        render_xenon_transient_chart(
            power_frac=snap.get("power_frac", 1.0) if snap else 1.0,
            key_prefix="pwr_xe",
        )

    # ── TRANSIENT-mode interactive panels (waterfall + decay heat + axial flux) ─
    if tc.mode == TimescaleMode.TRANSIENT:
        short_sol   = st.session_state.get("pwr_short_sol")
        short_comps = st.session_state.get("pwr_short_comps")

        from ui.reactivity_waterfall import render_reactivity_waterfall_chart
        render_reactivity_waterfall_chart(
            short_sol, short_comps, key_prefix="pwr_rwf"
        )

        from ui.decay_heat_chart import render_decay_heat_chart
        render_decay_heat_chart(short_sol, key_prefix="pwr_dh")

        # Axial flux profile — 1D chopped-cosine visualization (A1 approximation).
        # rod_fraction_in mirrors the value used by render_pwr_schematics so the
        # cross-section and axial charts are consistent with the same rod state.
        from ui.schematic_pwr import render_axial_flux_chart
        _rod_in_transient = max(0.0, 1.0 - (snap.get("power_frac", 1.0) if snap else 1.0))
        _step_pcm = controls.get("step_pcm", 0)
        if _step_pcm:
            _rod_in_transient = min(1.0, _rod_in_transient + abs(_step_pcm) / 200.0)
        render_axial_flux_chart(short_sol, rod_fraction_in=_rod_in_transient, key_prefix="pwr_axial")

    # ── Log-scale toggle for the power panel (TRANSIENT only) ────────────────
    if tc.mode == TimescaleMode.TRANSIENT:
        _lc, _ = st.columns([1, 3])
        with _lc:
            st.checkbox(
                "Power axis: log scale",
                key="pwr_power_log_scale",
                help=(
                    "Switch the Power panel to a logarithmic Y-axis.  "
                    "On linear scale, fission power drops to ~0 within seconds "
                    "of a trip and the post-SCRAM tail is invisible.  "
                    "Log scale reveals the prompt drop and delayed-neutron decay."
                ),
            )

    # ── Mode-specific charts ──────────────────────────────────────────────────
    figures = _figures_for_mode(tc, anchor, snap or {}, controls)
    render_main_charts_area(figures)

    st.divider()
    render_data_panel("PWR")


def _reset_to_nominal() -> None:
    """
    Clear all simulation results and reset control sliders to hot full power defaults.

    Removes transient solution, reactivity components, last figures, and figures-mode
    cache so the next render starts from a clean HFP baseline.  Slider keys are reset
    so the widgets default to nominal settings on the next rerun.
    """
    keys_to_clear = [
        "pwr_short_sol",
        "pwr_short_comps",
        "pwr_last_figures",
        "pwr_last_figures_mode",
        "pwr_lf_sol",
    ]
    for k in keys_to_clear:
        st.session_state.pop(k, None)

    # Reset transient control sliders to nominal defaults
    st.session_state["pwr_c_pwr"] = 100
    st.session_state["pwr_c_rod"] = 0
    st.session_state["pwr_c_flow"] = 100
    st.session_state["pwr_ctrl_flow_frac"] = 1.0

    # New sim_id so header updates
    st.session_state["sim_run_id"] = f"sim-{int(time.time() * 1000)}"
    st.rerun()


def _render_pwr_control_center(tc: "TimescaleContext") -> dict:
    """All PWR simulation inputs in the right Control Center column.

    The default simulation mode is pre-selected to match the current timescale view,
    but the user can override it freely.

    Args:
        tc: current TimescaleContext (used to set a sensible default simulation mode)
    """
    st.markdown('<div class="panel-card"><h4>Control Center</h4>', unsafe_allow_html=True)
    st.caption(blurb("control_center"))

    # Default simulation mode suggestion based on timescale view
    _sim_mode_defaults = {
        TimescaleMode.STRATEGIC: "60-year aging",
        TimescaleMode.OPERATIONAL: "Fuel cycle (18 mo)",
        # TRANSIENT defaults to anchor-initialized run so plant state at the
        # selected year (boron, Xe, burnup) flows through to the ODE via snap.
        TimescaleMode.TRANSIENT: "Short-scale at anchor",
    }
    default_sim_mode = _sim_mode_defaults.get(tc.mode, "Transient (short-scale)")

    _sim_options = [
        "Transient (short-scale)",
        "Fuel cycle (18 mo)",
        "60-year aging",
        "Events + baseline",
        "Short-scale at anchor",
        "Load-follow demo",
    ]
    default_idx = _sim_options.index(default_sim_mode)

    mode = st.selectbox(
        "Simulation mode",
        _sim_options,
        index=default_idx,
        key="pwr_run_mode",
        help="Choose what to simulate when you press Run.",
    )
    st.session_state["pwr_run_mode_label"] = mode

    controls: dict = {"mode": mode}

    if mode == "Transient (short-scale)":
        controls["power_pct"] = st.slider("Initial power [% rated]", 1, 100, 14, key="pwr_c_pwr")
        controls["step_pcm"] = st.slider("Control-rod step [pcm]", -100, 100, 20, step=5, key="pwr_c_rod")
        # Addition 4 — rod position indicator below the rod step slider
        from ui.plant_state_panel import render_rod_position_indicator
        render_rod_position_indicator(controls["step_pcm"])
        controls["step_time"] = float(st.slider("Step time [s]", 0, 60, 10, key="pwr_c_step_t"))
        controls["duration"] = float(st.slider("Duration [s]", 60, 1200, 300, step=30, key="pwr_c_dur"))
        controls["flow_pct"] = st.slider("Coolant flow [% rated]", 50, 110, 100, key="pwr_c_flow")

    elif mode == "Fuel cycle (18 mo)":
        controls["n_cycles"] = st.slider("Fuel cycles", 1, 4, 1, key="pwr_ctrl_cycles")

    elif mode == "60-year aging":
        controls["sim_years"] = st.slider("Duration [years]", 5, 60, 40, step=5, key="pwr_ctrl_aging_years")
        controls["plug_pct"] = st.slider(
            "SG tubes plugged / outage [%]", 0.0, 5.0, 0.0, step=0.1, key="pwr_ctrl_plug_pct"
        )

    elif mode == "Events + baseline":
        controls["n_cycles"] = st.slider("Cycles (event run)", 1, 4, 1, key="pwr_ctrl_ev_cycles")
        with st.expander("Event scheduler", expanded=True):
            from ui.event_editor import render_event_editor
            render_event_editor()

    elif mode == "Short-scale at anchor":
        controls["demo_power"] = st.slider("Demo power [%]", 5, 100, 14, key="pwr_c_demo_pwr")
        controls["step_pcm"] = st.slider("Rod step [pcm]", -50, 50, 20, step=5, key="pwr_c_anchor_rod")
        # Addition 4 — rod position indicator
        from ui.plant_state_panel import render_rod_position_indicator
        render_rod_position_indicator(controls["step_pcm"])
        controls["step_time"] = float(st.slider("Step time [s]", 0, 30, 10, key="pwr_c_anchor_st"))

    elif mode == "Load-follow demo":
        controls["lf_init"] = st.slider("Initial power [%]", 10, 100, 80, key="pwr_lf_init")
        controls["lf_setpt"] = st.slider("Target [%]", 10, 100, 100, key="pwr_lf_setpt")
        controls["lf_hours"] = st.slider("Duration [hours]", 1, 48, 24, key="pwr_lf_dur")

    st.markdown("</div>", unsafe_allow_html=True)
    return controls


def _dispatch_pwr_run(controls: dict, anchor, snap: dict, tc=None) -> None:
    """Execute simulation for the selected mode.

    Args:
        controls:  widget values from _render_pwr_control_center
        anchor:    ZoomAnchor from the timescale context
        snap:      interpolate_baseline() result at the anchor year
        tc:        TimescaleContext; supplies transient_duration_s for anchor runs
    """
    mode = controls.get("mode", "")

    if mode == "Transient (short-scale)":
        sol, comps, figs = _run_short_transient(controls)
        st.session_state["pwr_short_sol"] = sol
        st.session_state["pwr_short_comps"] = comps
        st.session_state["pwr_last_figures"] = figs
        st.session_state["pwr_ctrl_flow_frac"] = controls.get("flow_pct", 100) / 100.0
        st.success("Short-scale transient complete.")

    elif mode == "Fuel cycle (18 mo)":
        n = controls["n_cycles"]
        with st.spinner("Running fuel-cycle simulation…"):
            from solvers.long_scale import run_pwr_long
            st.session_state[f"pwr_long_{n}"] = run_pwr_long(n_cycles=n)
        st.session_state["pwr_last_figures"] = _figures_fuel_cycle(st.session_state[f"pwr_long_{n}"], n)
        st.success(f"Fuel cycle ({n} cycles) complete.")

    elif mode == "60-year aging":
        from config import CYCLE_DAYS, OUTAGE_DAYS
        sim_y = controls["sim_years"]
        plug = controls["plug_pct"]
        cycle_total = CYCLE_DAYS + OUTAGE_DAYS
        n_cycles = max(1, round(sim_y * 365.25 / cycle_total))
        key = f"pwr_aging_{sim_y}_{plug:.1f}"
        with st.spinner(f"Simulating {sim_y} years…"):
            from solvers.long_scale import run_pwr_long
            st.session_state[key] = run_pwr_long(
                n_cycles=n_cycles, enable_materials=True, delta_f_plug=plug / 100.0
            )
        st.session_state["pwr_last_figures"] = _figures_aging(st.session_state[key])
        st.success("Aging simulation complete.")

    elif mode == "Events + baseline":
        from solvers.long_scale import run_pwr_long, run_pwr_long_with_events
        from ui.event_editor import get_session_scheduler

        scheduler = get_session_scheduler()
        n = controls["n_cycles"]
        evt_fp = str([(e.event_type, e.t_start_years, e.duration_years, e.params) for e in scheduler.events])
        cache_key = f"pwr_events_{n}_{hash(evt_fp)}"
        with st.spinner("Running with events…"):
            st.session_state[cache_key] = run_pwr_long_with_events(scheduler=scheduler, n_cycles=n)
            st.session_state[f"pwr_baseline_ev_{n}"] = run_pwr_long(n_cycles=n)
        st.session_state["pwr_last_figures"] = _figures_events(
            st.session_state[cache_key], st.session_state[f"pwr_baseline_ev_{n}"], scheduler, n
        )
        st.success("Event simulation complete.")

    elif mode == "Short-scale at anchor":
        from solvers.zoom import Timescale, run_short_scale_at_anchor, short_scale_figures

        # Use tc.transient_duration_s when dispatched from TRANSIENT mode so the
        # timescale-context "Transient window [s]" slider controls the ODE window.
        if tc is not None and tc.mode == TimescaleMode.TRANSIENT:
            duration = float(tc.transient_duration_s)
        else:
            duration = 300.0 if anchor.timescale == Timescale.MICRO else min(48.0 * 3600.0, 4.0 * 3600.0)
        snap_run = dict(snap)
        snap_run["power_frac"] = controls["demo_power"] / 100.0
        with st.spinner("Integrating at anchor…"):
            sol, comps, _ = run_short_scale_at_anchor(
                snap_run,
                duration_s=duration,
                step_time_s=controls["step_time"],
                step_pcm=float(controls["step_pcm"]),
            )
            figs = short_scale_figures(sol, comps, t_offset_s=anchor.t_anchor_s)
        st.session_state["pwr_short_sol"] = sol
        st.session_state["pwr_short_comps"] = comps
        st.session_state["pwr_last_figures"] = list(figs.values())
        st.success("Anchor short-scale complete.")

    elif mode == "Load-follow demo":
        with st.spinner("Load-follow ODE…"):
            y0, bias = build_steady_state(controls["lf_init"] / 100.0)
            t_eval = np.linspace(0.0, controls["lf_hours"] * 3600.0, 1200)
            sol_lf = run_pwr_short_load_follow(
                (0.0, controls["lf_hours"] * 3600.0),
                y0,
                p_setpoint=controls["lf_setpt"] / 100.0,
                rho_bias=bias,
                t_eval=t_eval,
            )
            st.session_state["pwr_lf_sol"] = sol_lf
        st.session_state["pwr_last_figures"] = _figures_load_follow(sol_lf, controls)
        st.success("Load-follow demo complete.")

    ensure_sim_run_id()


def _render_mode_kpis(tc: "TimescaleContext", snap: dict, controls: dict) -> None:
    """Dispatch to the correct KPI strip for the active timescale mode."""
    if tc.mode == TimescaleMode.STRATEGIC:
        render_strategic_kpis(snap, tc.plant_age_years)

    elif tc.mode == TimescaleMode.OPERATIONAL:
        render_operational_kpis(snap, tc.plant_age_years)

    else:  # TRANSIENT
        short_sol = st.session_state.get("pwr_short_sol")
        short_comps = st.session_state.get("pwr_short_comps")
        flow_frac = controls.get("flow_pct", 100) / 100.0
        render_transient_kpis(short_sol, short_comps, flow_frac=flow_frac)


def _figures_for_mode(
    tc: "TimescaleContext", anchor, snap: dict, controls: dict
) -> list:
    """
    Return the chart list for the active timescale mode.

    Cached run-figures are shown only when they were produced in the same mode;
    switching modes clears stale figures and falls back to baseline defaults.
    """
    from cache.baseline import baseline_window, ensure_baseline_pwr

    # Serve cached run figures only if they match the current mode.
    # TRANSIENT is excluded: rebuilding from sol/comps is fast, and the log_power
    # toggle must take effect immediately without requiring a full re-run.
    cached_figs = st.session_state.get("pwr_last_figures")
    cached_mode = st.session_state.get("pwr_last_figures_mode")
    if cached_figs and cached_mode == tc.mode and tc.mode != TimescaleMode.TRANSIENT:
        return cached_figs

    if not st.session_state.get("baseline_pwr"):
        return []

    baseline = ensure_baseline_pwr(st.session_state)

    if tc.mode == TimescaleMode.STRATEGIC:
        # Full plant-life view: center at midpoint, half_w spans the entire
        # simulated lifetime so the chart always shows years 0 → sim_years.
        sim_years = float(baseline.get("sim_years", 60.0))
        window = baseline_window(baseline, sim_years / 2.0, sim_years)
        return figures_strategic(window, anchor)

    elif tc.mode == TimescaleMode.OPERATIONAL:
        # ±30-day window around anchor for daily-resolution cycle view.
        # Narrow enough to show daily boron/poison variation; wide enough for context.
        half_w = 30.0 / 365.25
        window = baseline_window(baseline, anchor.t_anchor_years, half_w)
        return figures_operational(window, anchor, tc.plant_age_years)

    else:  # TRANSIENT
        short_sol = st.session_state.get("pwr_short_sol")
        short_comps = st.session_state.get("pwr_short_comps")
        log_power = bool(st.session_state.get("pwr_power_log_scale", False))
        return figures_transient(short_sol, short_comps, log_power=log_power)


# Keep legacy function name so any existing callers don't break immediately.
def _figures_for_current_mode(anchor, snap: dict, controls: dict) -> list:
    """Backward-compatible shim — delegates to _figures_for_mode when possible."""
    tc = st.session_state.get("_pwr_last_tc")
    if tc is not None:
        return _figures_for_mode(tc, anchor, snap, controls)
    # Fallback: old baseline-window behaviour
    from cache.baseline import baseline_window, ensure_baseline_pwr
    from solvers.zoom import Timescale, window_half_width_years
    cached = st.session_state.get("pwr_last_figures")
    if cached:
        return cached
    if anchor.timescale in (Timescale.YEARLY, Timescale.MONTHLY, Timescale.DAILY):
        baseline = ensure_baseline_pwr(st.session_state)
        half_w = window_half_width_years(anchor.timescale)
        window = baseline_window(baseline, anchor.t_anchor_years, half_w)
        return _figures_baseline_window(window, anchor, snap)
    return []


def _figures_baseline_window(window, anchor, snap) -> list:
    import plotly.graph_objects as go
    from ui.theme import apply_plotly_theme

    t_y = window["t_years"]
    figs = []
    fig_B = go.Figure()
    fig_B.add_trace(go.Scatter(x=t_y, y=window["B"], name="Boron [ppm]", line=dict(color="#4fd1ed")))
    fig_B.add_vline(x=anchor.t_anchor_years, line_dash="dash", line_color="#f3a033")
    fig_B.update_layout(title="Coolant Boron Concentration", xaxis_title="Plant Age (years)", yaxis_title="Boron (ppm)")
    figs.append(apply_plotly_theme(fig_B, height=280))

    fig_bu = go.Figure()
    fig_bu.add_trace(go.Scatter(x=t_y, y=window["BU"], name="Burnup", line=dict(color="#f3a033")))
    fig_bu.add_trace(
        go.Scatter(x=t_y, y=window["power_frac"] * 100, name="Power %", yaxis="y2", line=dict(dash="dot"))
    )
    fig_bu.add_vline(x=anchor.t_anchor_years, line_dash="dash", line_color="#f3a033")
    fig_bu.update_layout(
        title="Fuel Burnup & Reactor Power",
        xaxis_title="Plant Age (years)",
        yaxis2=dict(overlaying="y", side="right", title="Power (%)"),
    )
    figs.append(apply_plotly_theme(fig_bu, height=280))

    fig_pe = go.Figure()
    fig_pe.add_trace(go.Scatter(x=t_y, y=window["P_elec_MW"], name="Electrical Power (MW)"))
    fig_pe.add_vline(x=anchor.t_anchor_years, line_dash="dash", line_color="#f3a033")
    fig_pe.update_layout(title="Electrical Power Output", xaxis_title="Plant Age (years)", yaxis_title="Electrical Power (MW)")
    figs.append(apply_plotly_theme(fig_pe, height=260))

    if "delta_DBTT" in window:
        fig_d = go.Figure()
        fig_d.add_trace(go.Scatter(x=t_y, y=window["delta_DBTT"], name="Brittleness Increase (°C)"))
        fig_d.add_vline(x=anchor.t_anchor_years, line_dash="dash", line_color="#f3a033")
        fig_d.update_layout(title="Reactor Vessel Brittleness (ΔDBTT)")
        figs.append(apply_plotly_theme(fig_d, height=260))
    return figs


def _run_short_transient(c: dict):
    """Run short-scale solver; return sol, comps, figures."""
    power_fraction = c["power_pct"] / 100.0
    mdot = MDOT_RATED * c["flow_pct"] / 100.0
    y0, bias = build_steady_state(power_fraction, mdot_kg_s=mdot)
    rod = make_rod_step(c["step_time"], c["step_pcm"] * 1e-5)
    t_eval = np.linspace(0.0, c["duration"], 600)
    sol = run_pwr_short(
        (0.0, c["duration"]), y0, rho_ext_func=rod, rho_bias=bias, mdot_kg_s=mdot, t_eval=t_eval
    )
    comps = reactivity_components(sol, rho_ext_func=rod, rho_bias=bias)
    return sol, comps, _figures_from_short(sol, c)


def _figures_from_short(sol, c: dict) -> list:
    t = sol.t
    power_mw = sol.y[IDX_N] * P_RATED_TH / 1e6
    rod = make_rod_step(c.get("step_time", 10), c.get("step_pcm", 20) * 1e-5)
    bias = build_steady_state(c.get("power_pct", 14) / 100.0)[1]
    comps = reactivity_components(sol, rho_ext_func=rod, rho_bias=bias)

    figs = []
    fig_p = go.Figure()
    fig_p.add_trace(go.Scatter(x=t, y=power_mw, name="Thermal Power (MW)"))
    fig_p.update_layout(
        title="Reactor Thermal Power",
        xaxis_title="Time (seconds)", yaxis_title="Thermal Power (MW)",
    )
    figs.append(fig_p)

    fig_r = go.Figure()
    _rho_names = {
        "total": "Total",
        "doppler": "Doppler (Fuel Temp)",
        "xenon": "Xenon-135",
        "samarium": "Samarium-149",
    }
    for key in ("total", "doppler", "xenon", "samarium"):
        fig_r.add_trace(go.Scatter(x=t, y=pcm(comps[key]), name=_rho_names[key]))
    fig_r.update_layout(
        title="Reactivity Breakdown",
        xaxis_title="Time (seconds)", yaxis_title="Reactivity (pcm)",
    )
    figs.append(fig_r)

    fig_t = go.Figure()
    fig_t.add_trace(go.Scatter(x=t, y=sol.y[IDX_TFUEL], name="Fuel Temperature (°C)"))
    fig_t.add_trace(go.Scatter(x=t, y=sol.y[IDX_TCOOL], name="Coolant Temperature (°C)"))
    fig_t.update_layout(
        title="Fuel & Coolant Temperature",
        xaxis_title="Time (seconds)", yaxis_title="Temperature (°C)",
    )
    figs.append(fig_t)

    fig_x = go.Figure()
    fig_x.add_trace(go.Scatter(x=t, y=pcm(comps["xenon"]), name="Xenon-135 (pcm)"))
    fig_x.add_trace(go.Scatter(x=t, y=pcm(comps["samarium"]), name="Samarium-149 (pcm)"))
    fig_x.update_layout(
        title="Xenon & Samarium Poisoning",
        xaxis_title="Time (seconds)", yaxis_title="Reactivity Worth (pcm)",
    )
    figs.append(fig_x)
    return figs


def _figures_fuel_cycle(res, n_cycles: int) -> list:
    t = res["t_days"]
    figs = []
    fig_B = go.Figure()
    fig_B.add_trace(go.Scatter(x=t, y=res["B"], name="Boron"))
    _add_outage_shading(fig_B, n_cycles)
    fig_B.update_layout(title="Coolant Boron Concentration", xaxis_title="Days Into Fuel Cycle", yaxis_title="Boron (ppm)")
    figs.append(fig_B)

    fig_bu = go.Figure()
    fig_bu.add_trace(go.Scatter(x=t, y=res["BU"], name="Burnup"))
    fig_bu.add_trace(go.Scatter(x=t, y=res["power_frac"] * 100, name="Power %", yaxis="y2"))
    _add_outage_shading(fig_bu, n_cycles)
    fig_bu.update_layout(
        title="Fuel Burnup & Reactor Power",
        xaxis_title="Days Into Fuel Cycle", yaxis_title="Burnup (MWd/tU)",
        yaxis2=dict(overlaying="y", side="right", title="Power (%)"),
    )
    figs.append(fig_bu)

    fig_p = go.Figure()
    fig_p.add_trace(go.Scatter(x=t, y=res["P_elec_MW"], name="Electrical Power"))
    fig_p.update_layout(title="Electrical Power Output", xaxis_title="Days Into Fuel Cycle", yaxis_title="Electrical Power (MW)")
    figs.append(fig_p)
    return figs


def _figures_aging(res) -> list:
    t_y = res["t_days"] / 365.25
    figs = []
    for y, title in [
        (res["delta_DBTT"], "Reactor Vessel Brittleness (ΔDBTT)"),
        (res["eta_SG"], "Steam Generator Efficiency"),
        (res["P_elec_MW"], "Electrical Power Output"),
        (res["delta_ox_um"], "Fuel Cladding Oxidation (μm)"),
    ]:
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=t_y, y=y, name=title.split("(")[0].strip()))
        fig.update_layout(title=title, xaxis_title="Plant Age (years)")
        figs.append(fig)
    return figs


def _figures_events(res_ev, res_base, scheduler, n_cycles) -> list:
    t = res_ev["t_days"]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=t, y=res_base["P_elec_MW"], name="Baseline", line=dict(dash="dot")))
    fig.add_trace(go.Scatter(x=t, y=res_ev["P_elec_MW"], name="With events"))
    _add_outage_shading(fig, n_cycles)
    fig.update_layout(title="Electrical Power — With vs Without Events", xaxis_title="Days", yaxis_title="Electrical Power (MW)")
    return [fig]


def _figures_load_follow(sol_lf, controls: dict) -> list:
    t_h = sol_lf.t / 3600.0
    fig_p = go.Figure()
    fig_p.add_trace(go.Scatter(x=t_h, y=sol_lf.y[IDX_N] * 100, name="Power %"))
    fig_p.add_hline(y=controls["lf_setpt"], line_dash="dot")
    fig_p.update_layout(title="Load-Following Power Response", xaxis_title="Time (hours)", yaxis_title="Power (%)")

    xe_eq_i = xe_model.xenon_equilibrium(RATED_FLUX * controls["lf_init"] / 100.0)
    xe_eq_f = xe_model.xenon_equilibrium(RATED_FLUX * controls["lf_setpt"] / 100.0)
    fig_x = go.Figure()
    fig_x.add_trace(go.Scatter(x=t_h, y=sol_lf.y[IDX_XE] * 1e-15, name="Xenon-135 Concentration"))
    fig_x.add_hline(y=xe_eq_i * 1e-15, line_dash="dot")
    fig_x.add_hline(y=xe_eq_f * 1e-15, line_dash="dot")
    fig_x.update_layout(title="Xenon-135 During Load Follow", xaxis_title="Time (hours)")
    return [fig_p, fig_x]


def _add_outage_shading(fig: go.Figure, n_cycles: int) -> None:
    from config import CYCLE_DAYS, OUTAGE_DAYS
    for cyc in range(n_cycles):
        t_start = cyc * (CYCLE_DAYS + OUTAGE_DAYS) + CYCLE_DAYS
        t_end = t_start + OUTAGE_DAYS
        fig.add_vrect(x0=t_start, x1=t_end, fillcolor="grey", opacity=0.15, layer="below", line_width=0)


# Backward-compatible alias for tests/imports
render_pwr = render_pwr_dashboard
