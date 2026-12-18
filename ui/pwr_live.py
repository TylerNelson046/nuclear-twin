# ui/pwr_live.py — PWR Live Plant sandbox UI (Phase 8).
#
# Thin Streamlit view over solvers/pwr_live.py — zero physics or solve_ivp here
# (CLAUDE.md §2, §8.4, §9). Uses @st.fragment so ordinary advances stay fast and
# do not rerun Snapshot & Scenarios or the sidebar.

from __future__ import annotations

import html
from typing import Any

import plotly.graph_objects as go
import streamlit as st

from ui.slider_help import ranged_slider

from config import (
    BETA_TOTAL,
    FUEL_MELT_TEMP_C,
    LIVE_HERO_POWER_YMAX_PCT,
    LIVE_INVENTORY_KNEE_FRAC,
    LIVE_LOAD_MAX_PCT,
    LIVE_LOAD_MIN_PCT,
    LIVE_LOW_FLOW_ALARM_FRAC,
    LIVE_SPEED_OPTIONS,
    LIVE_TICK_WALL_S,
    SAT_TEMP_PRIMARY_C,
)
from solvers.pwr_live import (
    WHY_MOVED_ITEMS,
    LivePlantState,
    advance_live_plant,
    create_initial_live_state,
    current_readouts,
    format_sim_time,
    set_boron_mode,
    set_charging,
    set_load_command,
    set_pumps,
    set_rod_auto,
    set_rod_command,
    set_running,
    set_safety_injection,
    set_speed,
    start_leak,
    isolate_leak,
    trigger_scram,
    why_it_moved_deltas_pcm,
)
from ui.kpi_card import (
    CardKind,
    KPICard,
    make_reactivity_card,
    reactivity_status_from_rho_pcm,
    render_kpi_grid,
)
from ui.theme import COLORS, add_event_marker, apply_plotly_theme, render_plotly_chart
from ui.transient import build_pwr_reactivity_ledger_items

LIVE_STATE_KEY = "pwr_live_state"

_COL_CYAN = COLORS["cyan"]
_COL_ORANGE = COLORS["orange"]
_COL_GREEN = COLORS["green"]
_COL_RED = "#e74c3c"
_COL_BLUE = "#4a90d9"
_COL_PURPLE = "#a855f7"
_COL_MUTED = COLORS["muted"]


def ensure_live_state() -> LivePlantState:
    """Return the session's LivePlantState, initializing paused at HFP if absent."""
    state = st.session_state.get(LIVE_STATE_KEY)
    if not isinstance(state, LivePlantState):
        state = create_initial_live_state()
        st.session_state[LIVE_STATE_KEY] = state
    return state


def pause_live_plant_if_present() -> None:
    """Preserve Live Plant state and pause playback when leaving the PWR family."""
    state = st.session_state.get(LIVE_STATE_KEY)
    if isinstance(state, LivePlantState) and state.running:
        state.running = False


def _sync_widgets_from_state(state: LivePlantState) -> None:
    """Push authoritative solver state into widget keys before instantiation."""
    st.session_state["pwr_live_speed"] = int(state.speed_x)
    st.session_state["pwr_live_load_cmd"] = float(round(state.load_cmd_pct, 1))
    st.session_state["pwr_live_rod_cmd"] = float(round(state.rod_cmd_pct, 1))
    st.session_state["pwr_live_rod_auto"] = bool(state.rod_auto)
    st.session_state["pwr_live_boron_mode"] = str(state.boron_mode)
    st.session_state["pwr_live_charging"] = bool(state.charging_on)
    st.session_state["pwr_live_si"] = bool(state.si_on)


# ── Widget callbacks (mutate LivePlantState before rerun body executes) ──────

def _mark_user_action() -> None:
    """Flag this rerun as user-initiated so scheduled-tick clock does not also advance."""
    st.session_state["_pwr_live_user_action"] = True


def _cb_toggle_running() -> None:
    _mark_user_action()
    state = ensure_live_state()
    set_running(state, not state.running)
    st.session_state["_pwr_live_mode_rerun"] = True


def _cb_speed() -> None:
    _mark_user_action()
    state = ensure_live_state()
    set_speed(state, int(st.session_state.get("pwr_live_speed", 1)))


def _cb_step(dt_s: float) -> None:
    _mark_user_action()
    state = ensure_live_state()
    advance_live_plant(state, dt_s)


def _cb_restore() -> None:
    _mark_user_action()
    was_running = bool(ensure_live_state().running)
    fresh = create_initial_live_state()
    st.session_state[LIVE_STATE_KEY] = fresh
    _sync_widgets_from_state(fresh)
    if was_running:
        st.session_state["_pwr_live_mode_rerun"] = True


def _cb_load_cmd() -> None:
    _mark_user_action()
    state = ensure_live_state()
    set_load_command(state, float(st.session_state.get("pwr_live_load_cmd", 100.0)))


def _cb_rod_cmd() -> None:
    _mark_user_action()
    state = ensure_live_state()
    set_rod_command(state, float(st.session_state.get("pwr_live_rod_cmd", 0.0)))


def _cb_rod_auto() -> None:
    _mark_user_action()
    state = ensure_live_state()
    set_rod_auto(state, bool(st.session_state.get("pwr_live_rod_auto", False)))


def _cb_boron_mode() -> None:
    _mark_user_action()
    state = ensure_live_state()
    mode = st.session_state.get("pwr_live_boron_mode", "hold")
    if mode in ("dilute", "hold", "add"):
        set_boron_mode(state, mode)


def _cb_scram() -> None:
    _mark_user_action()
    state = ensure_live_state()
    trigger_scram(state)


def _cb_toggle_pumps() -> None:
    _mark_user_action()
    state = ensure_live_state()
    set_pumps(state, not state.pumps_on)


def _cb_toggle_leak() -> None:
    _mark_user_action()
    state = ensure_live_state()
    if state.leak_active:
        isolate_leak(state)
    else:
        start_leak(state)


def _cb_charging() -> None:
    _mark_user_action()
    state = ensure_live_state()
    set_charging(state, bool(st.session_state.get("pwr_live_charging", False)))


def _cb_si() -> None:
    _mark_user_action()
    state = ensure_live_state()
    set_safety_injection(state, bool(st.session_state.get("pwr_live_si", False)))


# ── KPI builders (exactly 6 KPIs, R3-compliant, no DNBR/MWe/centerline) ──────

def build_live_kpi_cards(state: LivePlantState, r: dict[str, Any]) -> list[KPICard]:
    """Build the exact 6 Live Plant KPI cards from current readouts."""
    total_pct = float(r["total_pct"])
    fission_pct = float(r["fission_pct"])
    decay_pct = float(r["decay_pct"])
    total_mw = float(r["total_MW"])
    rho_pcm = float(r["rho_net_pcm"])
    T_fuel = float(r["T_fuel_C"])
    T_cool = float(r["T_cool_C"])
    flow_pct = float(r["flow_pct"])
    inv_pct = float(r["inventory_pct"])
    eps = float(r["inventory_eps"])
    t_sat = float(SAT_TEMP_PRIMARY_C)

    power_card = KPICard(
        label="Total Thermal Power",
        value=total_pct,
        unit="%",
        limit=100.0,
        warning_threshold=100.0,
        direction="lower_is_safer",
        description=(
            f"{total_mw:,.0f} MWth · Fission {fission_pct:.1f}% + Decay {decay_pct:.1f}% "
            f"(load actual {state.load_actual_pct:.1f}%)"
        ),
        display_min=0.0,
        display_max=max(120.0, total_pct * 1.15),
        kind=CardKind.PERFORMANCE,
        reference_value=100.0,
        limit_display=100.0,
        limit_display_label="rated",
    )

    rho_status = reactivity_status_from_rho_pcm(rho_pcm)
    rho_card = make_reactivity_card(rho_pcm, status_override=rho_status)
    if bool(r["prompt_supercritical"]):
        rho_card.description = (
            f"PROMPT SUPERCRITICAL: ρ = {rho_pcm:+.0f} pcm ≥ β_eff "
            f"({BETA_TOTAL * 1e5:.1f} pcm). No automatic RPS is modelled."
        )
    else:
        rho_card.description = (
            f"Net ODE reactivity (Eq I.1.1c) · β_eff = {BETA_TOTAL * 1e5:.1f} pcm "
            "(prompt-critical only at ρ ≥ β_eff)"
        )

    fuel_card = KPICard(
        label="Fuel Temperature",
        value=T_fuel,
        unit="°C",
        limit=float(FUEL_MELT_TEMP_C),
        warning_threshold=float(FUEL_MELT_TEMP_C) * 0.9,
        direction="lower_is_safer",
        description=(
            "Pellet-average ODE fuel node (Eq I.1.4a); "
            "melt temperature is a reference only."
        ),
        display_min=250.0,
        display_max=max(float(FUEL_MELT_TEMP_C), T_fuel * 1.1),
        kind=CardKind.PERFORMANCE,
        reference_value=float(FUEL_MELT_TEMP_C),
        limit_display=float(FUEL_MELT_TEMP_C),
        limit_display_label="melt ref",
    )

    cool_card = KPICard(
        label="Coolant Temperature",
        value=T_cool,
        unit="°C",
        limit=t_sat,
        warning_threshold=t_sat - 15.0,
        direction="lower_is_safer",
        description=(
            f"Bulk outlet ODE node (Eq I.1.4b) · single-phase envelope ends at "
            f"T_sat = {t_sat:.1f} °C."
        ),
        display_min=250.0,
        display_max=max(t_sat + 25.0, T_cool * 1.05),
        kind=CardKind.SAFETY,
        limit_display=t_sat,
        limit_display_label="T_sat",
    )

    flow_warn = float(LIVE_LOW_FLOW_ALARM_FRAC) * 100.0
    flow_card = KPICard(
        label="Coolant Flow",
        value=flow_pct,
        unit="%",
        limit=20.0,
        warning_threshold=flow_warn,
        direction="higher_is_safer",
        description=(
            "Primary loop flow · Pumps ON (τ=5 s) or Tripped to 5% natural circ (τ=10 s)."
        ),
        display_min=0.0,
        display_max=105.0,
        kind=CardKind.SAFETY,
        limit_display=20.0,
        limit_display_label="severe low",
        limit_readout_override=f"warn < {flow_warn:.0f}% · severe ≤ 20% (5% nat circ)",
    )

    inv_knee = float(LIVE_INVENTORY_KNEE_FRAC) * 100.0
    inv_card = KPICard(
        label="Primary Inventory",
        value=inv_pct,
        unit="%",
        limit=50.0,
        warning_threshold=inv_knee,
        direction="higher_is_safer",
        description=(
            f"Simplified heatsink surrogate ε = {eps:.2f} "
            "(ε=1 ≥ 85%; 0.25 + 0.75·M/0.85 below 85%)."
        ),
        display_min=0.0,
        display_max=105.0,
        kind=CardKind.SAFETY,
        limit_display=50.0,
        limit_display_label="severe",
        limit_readout_override=f"surrogate knee {inv_knee:.0f}% (warn) · severe ≤ 50%",
    )

    return [power_card, rho_card, fuel_card, cool_card, flow_card, inv_card]


# ── Charts ───────────────────────────────────────────────────────────────────

def _add_live_event_markers(fig: go.Figure, state: LivePlantState, *, max_markers: int = 10) -> None:
    """Annotate hero/history charts with distinct event markers from state.events."""
    marker_events = [ev for ev in state.events if ev.marker]
    if not marker_events:
        return
    # Keep most recent markers if many accumulate so labels stay readable.
    shown = marker_events[-max_markers:]
    for ev in shown:
        col = _COL_RED if ev.severity == "alarm" else _COL_ORANGE
        add_event_marker(fig, ev.t_s, ev.label, color=col)
    hidden = len(marker_events) - len(shown)
    if hidden > 0:  # disclose the cap — never silently drop older markers (full list: Event & Alarm Log)
        fig.add_annotation(
            xref="paper", yref="paper", x=0.01, y=0.02, xanchor="left", yanchor="bottom",
            showarrow=False, font=dict(size=9, color=COLORS["text"]),
            text=f"Latest {len(shown)} of {len(marker_events)} event markers shown — see Event log",
        )


def _hero_y_hi(max_y_pct: float) -> float:
    """Hero chart y ceiling [%]: fixed 0–100 frame, extended (×1.12) only when data exceed it."""
    frame = float(LIVE_HERO_POWER_YMAX_PCT)
    return frame if max_y_pct <= frame else float(max_y_pct) * 1.12


def _render_hero_power_chart(state: LivePlantState) -> None:
    """Hero power history + actual load-demand line on fixed % frame, extended only if exceeded."""
    hist = state.history
    t_arr = [p.t_s for p in hist]
    tot_arr = [p.total_power_pct for p in hist]
    fis_arr = [p.fission_pct for p in hist]
    dec_arr = [p.decay_pct for p in hist]
    load_arr = [p.load_actual_pct for p in hist]

    max_y = max(max(tot_arr, default=100.0), max(load_arr, default=100.0))
    y_hi = _hero_y_hi(max_y)
    x_hi = max(t_arr[-1] if t_arr else 0.0, 10.0)

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=t_arr,
            y=tot_arr,
            mode="lines",
            name="Total thermal power (%)",
            line=dict(color=_COL_CYAN, width=2.4),
        )
    )
    fig.add_trace(
        go.Scatter(
            x=t_arr,
            y=load_arr,
            mode="lines",
            name="Actual load demand (%)",
            line=dict(color=_COL_ORANGE, width=1.8, dash="dash"),
        )
    )
    if any(d > 1e-4 for d in dec_arr):
        fig.add_trace(
            go.Scatter(
                x=t_arr,
                y=fis_arr,
                mode="lines",
                name="Fission power (%)",
                line=dict(color=_COL_GREEN, width=1.4, dash="dot"),
            )
        )
        fig.add_trace(
            go.Scatter(
                x=t_arr,
                y=dec_arr,
                mode="lines",
                name="Decay heat (%)",
                line=dict(color=_COL_PURPLE, width=1.5),
            )
        )

    _add_live_event_markers(fig, state)
    fig.update_layout(
        title=dict(
            text="Thermal Power & Actual Load Demand (% of Rated 3,400 MWth)",
            font=dict(size=13, color=COLORS["text"]),
        ),
        xaxis_title="Simulated time (s)",
        yaxis_title="Power / Load demand (% rated)",
        xaxis=dict(range=[0.0, x_hi]),
        yaxis=dict(range=[0.0, y_hi]),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1.0,
            font=dict(size=10, color=COLORS["muted"]),
        ),
    )
    apply_plotly_theme(fig, height=320)
    render_plotly_chart(fig, use_container_width=True, key="pwr_live_hero_power")


def _render_why_it_moved_section(state: LivePlantState, r: dict[str, Any]) -> None:
    """'Why it moved' 7-bar reactivity delta from held baseline + collapsed full ledger."""
    deltas = why_it_moved_deltas_pcm(state)
    labels = [lbl for _k, lbl in WHY_MOVED_ITEMS]
    values = [float(deltas[k]) for k, _lbl in WHY_MOVED_ITEMS]
    net_delta = float(deltas["net_delta"])
    bar_colors = [_COL_GREEN if v >= 0.0 else _COL_CYAN for v in values]

    st.markdown(
        f"**Why it moved** — reactivity change (pcm) from held baseline at "
        f"`{format_sim_time(state.why_baseline_t_s)}` "
        f"(*{html.escape(state.why_action_label)}*) · "
        f"**Net Δρ = `{net_delta:+.1f} pcm`**"
    )
    max_abs = max((abs(v) for v in values), default=0.0)
    x_bound = max(50.0, max_abs * 1.25)

    fig_why = go.Figure(
        go.Bar(
            x=values,
            y=labels,
            orientation="h",
            marker_color=bar_colors,
            text=[f"{v:+.1f}" for v in values],
            textposition="auto",
            textfont=dict(color=COLORS["text"], size=11),
        )
    )
    fig_why.update_layout(
        xaxis_title="Δ Reactivity from baseline (pcm)",
        xaxis=dict(
            range=[-x_bound, x_bound],
            zeroline=True,
            zerolinecolor=COLORS["border"],
            zerolinewidth=2,
        ),
        yaxis=dict(autorange="reversed"),
        margin=dict(t=12, b=36, l=10, r=16),
    )
    apply_plotly_theme(fig_why, height=250)
    render_plotly_chart(fig_why, use_container_width=True, key="pwr_live_why_moved")

    with st.expander("Full reactivity ledger (reconciling absolute pcm)", expanded=False):
        comps_pcm = r["comps_pcm"]
        l_labels, _l_keys, l_vals = build_pwr_reactivity_ledger_items(comps_pcm)
        net_pcm = float(comps_pcm["total"])
        gap = abs(sum(l_vals) - net_pcm)
        fig_led = go.Figure(
            go.Bar(
                x=l_vals,
                y=l_labels,
                orientation="h",
                marker_color=[_COL_CYAN if v <= 0 else _COL_GREEN for v in l_vals],
                text=[f"{v:+.1f}" for v in l_vals],
                textposition="auto",
                textfont=dict(color=COLORS["text"], size=11),
            )
        )
        fig_led.update_layout(
            xaxis_title="Absolute reactivity (pcm)",
            xaxis=dict(zeroline=True, zerolinecolor=COLORS["border"], zerolinewidth=2),
            yaxis=dict(autorange="reversed"),
            title=dict(
                text=f"Full Ledger Sum = {sum(l_vals):+.1f} pcm · Net ρ = {net_pcm:+.1f} pcm (gap {gap:.2f} pcm)",
                font=dict(size=11, color=COLORS["text"]),
            ),
            margin=dict(t=32, b=36, l=10, r=16),
        )
        apply_plotly_theme(fig_led, height=290)
        render_plotly_chart(fig_led, use_container_width=True, key="pwr_live_full_ledger")


def _render_secondary_histories(state: LivePlantState) -> None:
    """Small temperature and flow/inventory histories side by side."""
    hist = state.history
    t_arr = [p.t_s for p in hist]
    tf_arr = [p.T_fuel_C for p in hist]
    tc_arr = [p.T_cool_C for p in hist]
    fl_arr = [p.flow_pct for p in hist]
    inv_arr = [p.inventory_pct for p in hist]
    x_hi = max(t_arr[-1] if t_arr else 0.0, 10.0)
    t_sat = float(SAT_TEMP_PRIMARY_C)
    inv_knee = float(LIVE_INVENTORY_KNEE_FRAC) * 100.0

    col_t, col_fi = st.columns(2)
    with col_t:
        fig_t = go.Figure()
        fig_t.add_trace(
            go.Scatter(
                x=t_arr,
                y=tf_arr,
                mode="lines",
                name="Fuel avg (°C)",
                line=dict(color=_COL_RED, width=1.8),
                yaxis="y",
            )
        )
        fig_t.add_trace(
            go.Scatter(
                x=t_arr,
                y=tc_arr,
                mode="lines",
                name="Coolant (°C)",
                line=dict(color=_COL_BLUE, width=2.0),
                yaxis="y2",
            )
        )
        fig_t.add_trace(
            go.Scatter(
                x=[0.0, x_hi],
                y=[t_sat, t_sat],
                mode="lines",
                name=f"T_sat ({t_sat:.1f} °C)",
                line=dict(color=_COL_ORANGE, width=1.2, dash="dot"),
                yaxis="y2",
            )
        )
        _add_live_event_markers(fig_t, state, max_markers=6)
        fig_t.update_layout(
            title=dict(text="Fuel & Coolant Temperatures", font=dict(size=12, color=COLORS["text"])),
            xaxis=dict(title="Simulated time (s)", range=[0.0, x_hi]),
            yaxis=dict(title="Fuel avg (°C)"),
            yaxis2=dict(title="Coolant (°C)", overlaying="y", side="right", showgrid=False),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1.0, font=dict(size=9)),
        )
        apply_plotly_theme(fig_t, height=230)
        render_plotly_chart(fig_t, use_container_width=True, key="pwr_live_hist_temps")

    with col_fi:
        fig_fi = go.Figure()
        fig_fi.add_trace(
            go.Scatter(
                x=t_arr,
                y=fl_arr,
                mode="lines",
                name="Coolant flow (%)",
                line=dict(color=_COL_CYAN, width=2.0),
            )
        )
        fig_fi.add_trace(
            go.Scatter(
                x=t_arr,
                y=inv_arr,
                mode="lines",
                name="Primary inventory (%)",
                line=dict(color=_COL_GREEN, width=2.0),
            )
        )
        fig_fi.add_hline(
            y=inv_knee,
            line=dict(color=_COL_ORANGE, width=1.2, dash="dot"),
            annotation_text="85% surrogate knee",
            annotation_position="bottom right",
            annotation_font=dict(color=_COL_ORANGE, size=9),
        )
        _add_live_event_markers(fig_fi, state, max_markers=6)
        fig_fi.update_layout(
            title=dict(text="Flow & Primary Inventory (%)", font=dict(size=12, color=COLORS["text"])),
            xaxis=dict(title="Simulated time (s)", range=[0.0, x_hi]),
            yaxis=dict(title="Percent (%)", range=[0.0, 108.0]),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1.0, font=dict(size=9)),
        )
        apply_plotly_theme(fig_fi, height=230)
        render_plotly_chart(fig_fi, use_container_width=True, key="pwr_live_hist_flow_inv")


def _render_event_log(state: LivePlantState) -> None:
    """Render event and alarm log with simulated timestamps (newest first)."""
    st.markdown("**Event & Alarm Log**")
    rows = []
    for ev in reversed(state.events[-30:]):
        badge = ev.severity.upper()
        rows.append(f"- `{format_sim_time(ev.t_s)}` **[{badge}] {ev.label}** — {ev.detail}")
    st.markdown("\n".join(rows) if rows else "_No events logged yet._")
    if len(state.events) > 30:
        st.caption(f"Showing the latest 30 of {len(state.events)} events.")
    st.caption(
        "Timestamps are simulated time. Alarm crossings are checked once per solver sample, so "
        "an alarm is stamped at the first sample where the condition was seen — not interpolated "
        "to the exact threshold crossing."
    )


# ── Main Live Plant fragment body ────────────────────────────────────────────

def _render_live_plant_body(*, auto_tick: bool) -> None:
    state = ensure_live_state()

    # Switch between polling (running) and non-polling (paused) fragment on Play/Pause/Restore.
    # Preserve _pwr_live_user_action across that rerun so Play itself does not advance a tick.
    if st.session_state.pop("_pwr_live_mode_rerun", False):
        st.rerun()

    user_action = bool(st.session_state.pop("_pwr_live_user_action", False))

    # Only scheduled fragment ticks advance time; control edits, faults, Step, Play, and Pause do not.
    if auto_tick and state.running and (not state.solver_failed) and (not user_action):
        advance_live_plant(state, float(state.speed_x) * float(LIVE_TICK_WALL_S))

    # If paused (e.g. solver freeze during a tick) while mounted in the polling fragment,
    # switch cleanly back to the non-polling paused fragment.
    if auto_tick and (not state.running):
        st.rerun()

    _sync_widgets_from_state(state)
    r = current_readouts(state)

    # ── Top bar: simulated time, plant state, time controls, Restore, Manual SCRAM
    top_c1, top_c2, top_c3, top_c4, top_c5, top_c6, top_c7, top_c8 = st.columns(
        [1.5, 1.3, 1.1, 1.1, 0.75, 0.75, 0.75, 1.15]
    )
    with top_c1:
        st.markdown(
            f"**Sim Time:** `{r['t_str']}`  \n"
            f"**State:** `{r['plant_status']}`"
        )
    with top_c2:
        st.selectbox(
            "Speed",
            options=list(LIVE_SPEED_OPTIONS),
            format_func=lambda x: f"{x}x",
            key="pwr_live_speed",
            on_change=_cb_speed,
            label_visibility="collapsed",
        )
    with top_c3:
        play_label = "⏸ Pause" if state.running else "▶ Play"
        st.button(
            play_label,
            key="pwr_live_btn_play_pause",
            use_container_width=True,
            on_click=_cb_toggle_running,
            disabled=state.solver_failed,
        )
    with top_c4:
        st.button(
            "↺ Restore",
            key="pwr_live_btn_restore",
            use_container_width=True,
            on_click=_cb_restore,
            help="Reset plant to paused HFP (100% power/load/flow/inventory, B=1200 ppm, rods 0%, AUTO off).",
        )
    with top_c5:
        st.button(
            "+10s",
            key="pwr_live_step_10s",
            use_container_width=True,
            on_click=_cb_step,
            args=(10.0,),
            disabled=state.solver_failed,
        )
    with top_c6:
        st.button(
            "+1m",
            key="pwr_live_step_1m",
            use_container_width=True,
            on_click=_cb_step,
            args=(60.0,),
            disabled=state.solver_failed,
        )
    with top_c7:
        st.button(
            "+1h",
            key="pwr_live_step_1h",
            use_container_width=True,
            on_click=_cb_step,
            args=(3600.0,),
            disabled=state.solver_failed,
        )
    with top_c8:
        st.button(
            "🛑 Manual SCRAM",
            key="pwr_live_btn_scram",
            type="primary",
            use_container_width=True,
            on_click=_cb_scram,
            disabled=state.scrammed or state.solver_failed,
            help="Drop control rods to 100% over 2.2 s smootherstep. Latches reactivity controls only.",
        )

    st.caption(
        "No automatic protection system (RPS) is modelled — the simulator will not auto-trip or "
        "clamp extreme states. Manual SCRAM is always available above."
    )

    # ── Honest banners (solver freeze, persistent saturation out-of-envelope, active alarms)
    if state.solver_failed:
        st.error(state.solver_error_msg or "Solver integration failed. Last valid state frozen.")

    if r["out_of_envelope"]:
        st.warning(
            f"**Out of single-phase envelope — coolant at/above saturation "
            f"({r['T_cool_C']:.1f} °C ≥ T_sat = {SAT_TEMP_PRIMARY_C:.1f} °C).** "
            "The 13-state ODE is still running with its reduced-order void term, "
            "but this is extrapolation beyond the single-phase thermal model (Eq I.1.4a–b), "
            "not a plant prediction."
        )

    if r["active_alarms"]:
        st.error("**Active alarms:** " + " · ".join(r["active_alarms"]))

    # ── Six KPIs only
    kpi_cards = build_live_kpi_cards(state, r)
    render_kpi_grid(kpi_cards, cols_desktop=6, compact=True)

    # ── Controls visible in the main view (not buried in Snapshot sidebar sliders)
    ctrl_load, ctrl_boron, ctrl_plant = st.columns([1.35, 0.95, 1.25])

    with ctrl_load:
        st.markdown("**Load Demand & Control Rods**")
        ranged_slider(
            "Commanded load demand [%]",
            min_value=float(LIVE_LOAD_MIN_PCT),
            max_value=float(LIVE_LOAD_MAX_PCT),
            step=1.0,
            key="pwr_live_load_cmd",
            on_change=_cb_load_cmd,
            disabled=state.solver_failed,
            help="Secondary heat-removal demand (ramps at 5%/min). Heatsink = actual demand × inventory ε; not a power guarantee.",
        )
        st.caption(
            f"Commanded **{state.load_cmd_pct:.0f}%** · Actual **{state.load_actual_pct:.1f}%** "
            f"(5%/min) · Heatsink **{r['heatsink_frac'] * 100:.1f}%**"
        )

        auto_col, status_col = st.columns([0.55, 0.45])
        with auto_col:
            st.toggle(
                "Rod AUTO (PI)",
                key="pwr_live_rod_auto",
                on_change=_cb_rod_auto,
                disabled=state.scrammed or state.solver_failed,
                help="PI controller moves visible commanded rods to hold fission power at actual load demand. Disengages on SCRAM, pump trip, or leak.",
            )
        with status_col:
            if state.scrammed:
                auto_txt = "LATCHED (SCRAM)"
            elif state.rod_auto and state.rod_auto_saturated:
                auto_txt = "**AUTO · SATURATED**"
            elif state.rod_auto:
                auto_txt = "AUTO · TRACKING"
            else:
                auto_txt = "MANUAL"
            st.markdown(f"Mode: {auto_txt}")

        ranged_slider(
            "Commanded rod insertion [%]",
            min_value=0.0,
            max_value=100.0,
            step=1.0,
            key="pwr_live_rod_cmd",
            on_change=_cb_rod_cmd,
            disabled=state.scrammed or state.rod_auto or state.solver_failed,
            help="0% = withdrawn, 100% = fully inserted (S-curve worth). Actual rods follow at 5%/s.",
        )
        st.caption(
            f"Commanded **{state.rod_cmd_pct:.1f}%** · Actual **{state.rod_actual_pct:.1f}%** "
            f"({'2.2 s SCRAM drop' if state.scrammed else '5%/s travel'})"
        )

    with ctrl_boron:
        st.markdown("**Soluble Boron**")
        st.markdown(f"Current concentration: **`{state.boron_ppm:.1f} ppm`**")
        st.radio(
            "Boron mode (±10 ppm/min, 0–2000 ppm)",
            options=["dilute", "hold", "add"],
            format_func=lambda m: {"dilute": "Dilute (−10/min)", "hold": "Hold", "add": "Add (+10/min)"}[m],
            key="pwr_live_boron_mode",
            on_change=_cb_boron_mode,
            disabled=state.scrammed or state.solver_failed,
        )
        if state.scrammed:
            st.caption("Reactivity controls (rods, AUTO, boron) are latched after SCRAM.")

    with ctrl_plant:
        st.markdown("**Pumps & Primary Inventory**")
        p_col, l_col = st.columns(2)
        with p_col:
            pump_lbl = "Trip Pumps" if state.pumps_on else "Restart Pumps"
            st.button(
                pump_lbl,
                key="pwr_live_btn_pumps",
                use_container_width=True,
                on_click=_cb_toggle_pumps,
                disabled=state.solver_failed,
                help="Trip to 5% natural circulation (τ=10 s) or restart to 100% (τ=5 s). Stays live during SCRAM.",
            )
        with l_col:
            leak_lbl = "Isolate Leak" if state.leak_active else "Start Leak (10%/h)"
            st.button(
                leak_lbl,
                key="pwr_live_btn_leak",
                use_container_width=True,
                on_click=_cb_toggle_leak,
                disabled=state.solver_failed,
                help="Illustrative 10%/hr primary leak. Explicit Isolate Leak stays live during SCRAM.",
            )

        m_col1, m_col2 = st.columns(2)
        with m_col1:
            st.toggle(
                "Charging (+5%/h)",
                key="pwr_live_charging",
                on_change=_cb_charging,
                disabled=state.solver_failed,
            )
        with m_col2:
            st.toggle(
                "Safety Inj (+20%/h)",
                key="pwr_live_si",
                on_change=_cb_si,
                disabled=state.solver_failed,
            )

        st.caption(
            f"Pumps **{'ON' if state.pumps_on else 'TRIPPED'}** ({r['flow_pct']:.1f}%) · "
            f"Leak **{'ACTIVE' if state.leak_active else 'ISOLATED'}** · "
            f"Simplified surrogate: ε = 1 ≥ **85%**, below 85% ε = 0.25 + 0.75·(M/0.85)."
        )

    # ── Hero chart: Power + Actual Load Demand
    _render_hero_power_chart(state)

    # ── Directly below hero: "Why it moved" + collapsed reconciling ledger
    _render_why_it_moved_section(state, r)

    # ── Secondary small histories: Temperatures & Flow/Inventory
    _render_secondary_histories(state)

    # ── Event & alarm log with simulated timestamps
    _render_event_log(state)


@st.fragment(run_every=LIVE_TICK_WALL_S)
def _render_live_plant_running() -> None:
    _render_live_plant_body(auto_tick=True)


@st.fragment
def _render_live_plant_paused() -> None:
    _render_live_plant_body(auto_tick=False)


def render_pwr_live_plant() -> None:
    """Entry point for the PWR Live Plant sandbox view."""
    state = ensure_live_state()
    if state.running and (not state.solver_failed):
        _render_live_plant_running()
    else:
        _render_live_plant_paused()
