# helion/app/ui_main.py — Helion FRC Streamlit UI (sidebar + main panel).
# Physics: static point-evaluation (3B/3C/3D) pre-run; time-resolved ODE (3E) post-run.
# Called from app.py or helion/app/streamlit_app.py.

from __future__ import annotations

import datetime
import math

import numpy as np
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from helion.app.kpi_registry import (
    LIFETIME_KPIS,
    MULTIPULSE_KPIS,
    SINGLE_PULSE_KPIS,
)
from helion.app.kpi_table import (
    _inject_kpi_table_css,
    fmt_recirc_fraction,
    fmt_value,
    fmt_wall_q,
    render_kpi_table,
    rows_from_registry,
)
from helion.app.presets import render_preset_buttons
from helion.config import (
    HELION_B_MAX_T,
    HELION_N_REF_CM3,
    HELION_P_HEAT_W,
    HELION_T_BURN_KEV,
    HELION_T_PRE_KEV,
    HELION_TAU_E_S,
    HELION_VOLUME_CM3,
    HELION_Z_EFF_0,
    K_BETA,
)
from helion.physics.compression import (
    ideal_adiabatic_peak_conditions,
    compression_ratio_from_temperatures,
)
from helion.physics.energy_balance import (
    burnup_fraction,
    dd_products,
    energy_ledger,
    fusion_power_density as two_species_power_density,
    merge_efficiency,
    pfus_pbrem_ratio,
    static_round_trip,
)
import helion.modes.single_pulse as _sp_mode
import helion.modes.multi_pulse as _mp_mode
import helion.modes.lifetime as _lt_mode
from ui.info_blurbs import blurb
from ui.layout import ensure_sim_run_id, render_side_reference_panels
from ui.theme import COLORS, apply_plotly_theme, inject_dark_theme

_MODE_SINGLE = "Single Pulse"
_MODE_MULTI = "MultiPulse"
_MODE_LIFETIME = "Lifetime"
_MODES = [_MODE_SINGLE, _MODE_MULTI, _MODE_LIFETIME]

_PLACEHOLDER = "—"

# KPIs whose values are non-physical when β > 1 (confinement lost).
# Passed as class_overrides to render_kpi_table to grey them out.
_YIELD_KPIS: frozenset[str] = frozenset({
    "Wall-plug Q", "Scientific Q", "Pfus / Pbrem ratio",
    "Triple product", "Burnup fraction", "Neutron yield", "Tritium production",
    "Net electrical power", "Recirculating power fraction", "Gross vs net power",
    "Per-pulse Q distribution", "Cumulative neutron yield", "Tritium produced",
    "Lifetime energy delivered", "LCOE",
})


def _yield_overrides(beta_val: float) -> dict[str, str] | None:
    """Return class_overrides dict when β > 1; None otherwise."""
    if beta_val <= 1.0:
        return None
    return {k: "helion-val-muted" for k in _YIELD_KPIS}

_HELION_TRACE_COLORS = {
    "B_drive": COLORS["cyan"],
    "Ti": COLORS["orange"],
    "n_i": COLORS["green"],
    "P_fus": "#e74c3c",
    "Q_wall": COLORS["orange"],
    "P_net": COLORS["cyan"],
    "N_D": "#5b8def",
    "N_He3": COLORS["green"],
    "dpa": "#e74c3c",
}


def _styled_helion_figure(fig: go.Figure, *, height: int = 480, title: str | None = None) -> go.Figure:
    """Apply PWR-consistent Plotly dark theme to Helion charts."""
    if title:
        fig.update_layout(title=dict(text=title, font=dict(size=13, color=COLORS["muted"])))
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor=COLORS["panel"],
        showlegend=True,
        legend=dict(
            bgcolor="rgba(0,0,0,0)",
            font=dict(color=COLORS["muted"], size=10),
        ),
    )
    fig.update_xaxes(gridcolor=COLORS["border"], zerolinecolor=COLORS["border"])
    fig.update_yaxes(gridcolor=COLORS["border"], zerolinecolor=COLORS["border"])
    return apply_plotly_theme(fig, height=height)


def _init_session_state() -> None:
    if "helion_mode" not in st.session_state:
        st.session_state["helion_mode"] = _MODE_SINGLE
    for key in ("sp_last_run", "mp_last_run", "lt_last_run", "sp_trajectory", "mp_trajectory", "lt_trajectory", "val_results"):
        if key not in st.session_state:
            st.session_state[key] = None


def _render_helion_sidebar() -> str:
    """Render Helion-specific sidebar controls. Returns active simulation mode."""
    st.markdown('<div class="panel-card"><h4>Simulation mode</h4>', unsafe_allow_html=True)
    mode: str = st.radio(
        "Simulation mode",
        options=_MODES,
        key="helion_mode",
        label_visibility="collapsed",
    )
    st.markdown("</div>", unsafe_allow_html=True)

    render_preset_buttons()

    st.markdown('<div class="panel-card"><h4>Core parameters</h4>', unsafe_allow_html=True)

    st.slider(
        "Fill density  (n₀ factor)",
        min_value=0.2,
        max_value=2.0,
        value=1.0,
        step=0.05,
        key="helion_fill_density",
        help=(
            "Neutral gas fill density relative to nominal. "
            "Scales N_D and N_He3 initial inventories proportionally."
        ),
    )

    st.slider(
        "Magnet strength → T_post [keV]",
        min_value=50,
        max_value=200,
        value=100,
        step=5,
        key="helion_magnet_strength_kev",
        help=(
            "Target plasma temperature after adiabatic compression [keV]. "
            "Maps to the applied magnetic field / compression ratio (Eq II.1.4a-c)."
        ),
    )

    st.slider(
        "Pulse speed → T_pre [keV]",
        min_value=0.5,
        max_value=10.0,
        value=2.0,
        step=0.5,
        key="helion_pulse_speed_kev",
        help=(
            "Pre-compression plasma temperature [keV]. "
            "Higher values correspond to faster effective compression ramp rates."
        ),
    )

    st.slider(
        "Pulse offset [ms]",
        min_value=0.0,
        max_value=50.0,
        value=0.0,
        step=1.0,
        key="helion_pulse_offset_ms",
        help="Timing delay before the active burn window begins [ms].",
    )

    st.slider(
        "Compression hold duration [ms]",
        min_value=1,
        max_value=100,
        value=30,
        step=1,
        key="helion_hold_duration_ms",
        help=(
            "Active burn window duration — time plasma is held at compressed state [ms]. "
            "Maps to pulse_width_s in the ODE solver (Eq II.1.2)."
        ),
    )

    st.slider(
        "Direct conversion efficiency (η_DEC)",
        min_value=0.0,
        max_value=1.0,
        value=0.0,
        step=0.05,
        key="helion_eta_dec",
        help=(
            "⚠ Helion's direct energy conversion efficiency is proprietary and not modeled. "
            "This is a hypothetical input only."
        ),
    )

    st.markdown("</div>", unsafe_allow_html=True)

    if mode == _MODE_MULTI:
        st.markdown('<div class="panel-card"><h4>Train parameters</h4>', unsafe_allow_html=True)

        st.number_input(
            "Number of pulses",
            min_value=1,
            max_value=10_000,
            value=st.session_state.get("helion_n_pulses", 10),
            step=1,
            key="helion_n_pulses",
            help="Total number of FRC pulses in the sequence.",
        )

        st.number_input(
            "Repetition rate [Hz]",
            min_value=0.1,
            max_value=10.0,
            value=st.session_state.get("helion_rep_rate_hz", 1.0),
            step=0.1,
            format="%.1f",
            key="helion_rep_rate_hz",
            help=(
                "Pulse repetition rate [Hz]. "
                "Cool-down window per cycle = 1/R − τ_hold."
            ),
        )
        st.markdown("</div>", unsafe_allow_html=True)

    elif mode == _MODE_LIFETIME:
        st.markdown('<div class="panel-card"><h4>Lifetime parameters</h4>', unsafe_allow_html=True)

        st.number_input(
            "Repetition rate [Hz]",
            min_value=0.1,
            max_value=10.0,
            value=st.session_state.get("helion_rep_rate_hz", 1.0),
            step=0.1,
            format="%.1f",
            key="helion_rep_rate_hz",
            help=(
                "Pulse repetition rate [Hz]. "
                "Cool-down window per cycle = 1/R − τ_hold."
            ),
        )

        st.slider(
            "Run duration [years]",
            min_value=0.1,
            max_value=1.0,
            value=st.session_state.get("helion_run_duration_years", 1.0),
            step=0.1,
            key="helion_run_duration_years",
            help=(
                "Lifetime simulation horizon [years]. "
                "Maximum = 1.0 yr (design core lifetime)."
            ),
        )
        st.markdown("</div>", unsafe_allow_html=True)

    st.divider()
    _view_section = "pulse" if mode != _MODE_LIFETIME else "lifetime"
    render_side_reference_panels("Helion", _view_section)

    return mode


def _kpi_table_shell(rows: list[tuple[str, str]]) -> None:
    """Render a pre-run KPI table shell with muted placeholder values."""
    render_kpi_table([(name, unit, _PLACEHOLDER) for name, unit in rows])


def _beta_prediction_mismatch(ideal_beta: float, achieved_beta: float, *, factor: float = 2.0) -> bool:
    """True when ideal vs achieved Peak β differ by more than factor (either direction)."""
    if ideal_beta <= 0.0 or achieved_beta <= 0.0 or not math.isfinite(ideal_beta) or not math.isfinite(achieved_beta):
        return False
    ratio = ideal_beta / achieved_beta
    return ratio > factor or ratio < 1.0 / factor


def _render_sp_static_table(
    T_pre: float,
    T_post: float,
    fill: float,
    hold_ms: float,
    eta_dec: float,
    offset_ms: float,
) -> None:
    """
    Single Pulse KPI table — static point evaluation (3B/3C/3D).

    Shown before first ODE run. Peak T / β / B use ideal adiabatic compression at T_post
    (compression losses neglected). Press Run for loss-corrected ODE trajectory values.
    """
    ideal = ideal_adiabatic_peak_conditions(T_pre, T_post, fill, B_limit_T=HELION_B_MAX_T)
    epsilon: float = ideal["epsilon"]
    T_peak: float  = ideal["T_peak_keV"]
    n_pre: float   = ideal["n_pre_cm3"]
    n_peak: float  = ideal["n_peak_cm3"]
    B_at_beta1: float = ideal["B_at_beta1_T"]
    beta_ideal: float = ideal["beta_at_Bmax"]
    triple: float     = n_peak * T_peak * HELION_TAU_E_S

    if beta_ideal > 1.0:
        st.info(
            f"Ideal adiabatic worst-case β = {beta_ideal:.2f} > 1 "
            f"(T = T_post = {T_post:.0f} keV, compression losses neglected). "
            f"Required B for β = 1: {B_at_beta1:.1f} T (magnet limit = {HELION_B_MAX_T:.0f} T). "
            "ODE peak β is typically much lower — press **Run** for trajectory values."
        )

    burn_s: float = hold_ms * 1e-3
    n_rate_density, t_rate_density = dd_products(n_peak, T_peak)
    N_neutrons: float = n_rate_density * HELION_VOLUME_CM3 * burn_s
    N_tritium: float  = t_rate_density * HELION_VOLUME_CM3 * burn_s
    ratio_fus_brem: float = pfus_pbrem_ratio(n_peak, T_peak, HELION_Z_EFF_0)
    Q_sci, Q_wall = static_round_trip(T_pre, T_post, burn_s, n_pre, HELION_VOLUME_CM3, HELION_Z_EFF_0, eta_dec)
    f_burn: float = burnup_fraction(T_peak, n_peak, HELION_VOLUME_CM3, burn_s)
    eta_merge, eta_speed, eta_offset = merge_efficiency(T_pre, T_post, offset_ms)

    warn = " ⚠" if beta_ideal > 1.0 else ""
    computed: dict[str, str] = {
        "Wall-plug Q":        fmt_wall_q(Q_wall, eta_dec),
        "Scientific Q":       f"{Q_sci:.3f}",
        "Peak T":             f"{T_peak:.1f}",
        "Peak n":             f"{n_peak:.3e}{warn}",
        "Peak B (β=1)":       f"{B_at_beta1:.2f}",
        "Peak β":             f"{beta_ideal:.3f}{warn}",
        "Triple product":     f"{triple:.3e}",
        "Burnup fraction":    f"{f_burn * 100:.3f}",
        "Merge efficiency":   f"{eta_merge * 100:.1f}",
        "Pfus / Pbrem ratio": f"{ratio_fus_brem:.2f}",
        "Neutron yield":      f"{N_neutrons:.3e}",
        "Tritium production": f"{N_tritium:.3e}",
    }
    _beta_note = (
        "  ·  ⚠ ideal adiabatic β > 1 (worst-case, losses neglected)"
        if beta_ideal > 1.0 else ""
    )
    render_kpi_table(
        rows_from_registry(SINGLE_PULSE_KPIS, computed),
        caption=(
            f"ε = {epsilon:.0f}  ·  n_pre = {n_pre:.2e} cm⁻³  ·  B limit = {HELION_B_MAX_T:.0f} T  "
            f"·  η_speed = {eta_speed * 100:.1f}%  ·  η_offset = {eta_offset * 100:.1f}%  "
            f"·  η_DEC = {eta_dec:.2f}  "
            f"[static ideal adiabatic estimate at T_post — press **Run** for ODE trajectory]  "
            f"[APPROXIMATION: merge efficiency model — spec undefined]"
            f"{_beta_note}"
        ),
        class_overrides=_yield_overrides(beta_ideal),
    )


def _render_sp_ode_results(traj: dict) -> None:
    """
    3E.4: Replace static table with true peak/aggregate values from the ODE trajectory.

    Shows the KPI table populated from the Radau trajectory plus a four-panel
    time-series plot (B_drive, Ti, n_i, P_fus vs. t).
    """
    kpis = traj["kpis"]
    params = traj["params"]
    beta_ode = float(kpis["beta_val"])
    beta_ideal = float(kpis.get("beta_ideal", ideal_adiabatic_peak_conditions(
        params["T_pre_keV"], params["T_post_keV"], params["fill"],
    )["beta_at_Bmax"]))

    warn = " ⚠" if beta_ode > 1.0 else ""
    if beta_ode > 1.0:
        st.warning(
            f"ODE Peak β = {beta_ode:.2f} > 1 — plasma pressure likely exceeded magnet limit "
            f"(Peak B (β=1) = {kpis['B_at_beta1_T']:.1f} T, limit = {HELION_B_MAX_T:.0f} T). "
            "Results may be non-physical."
        )
    elif _beta_prediction_mismatch(beta_ideal, beta_ode):
        st.warning(
            f"Ideal adiabatic β ({beta_ideal:.2f}) vs ODE Peak β ({beta_ode:.3f}) differ by "
            f">{max(beta_ideal / beta_ode, beta_ode / beta_ideal):.1f}× — compression losses "
            f"significantly reduced peak T (ideal T_post = {params['T_post_keV']:.0f} keV, "
            f"ODE Peak T = {kpis['T_peak_keV']:.1f} keV)."
        )

    Q_sci = kpis["Q_sci"]
    Q_wall = kpis["Q_wall"]
    computed: dict[str, str] = {
        "Wall-plug Q":        fmt_wall_q(Q_wall, params["eta_direct"]),
        "Scientific Q":       f"{Q_sci:.3f}" if math.isfinite(Q_sci) else "—",
        "Peak T":             f"{kpis['T_peak_keV']:.1f}",
        "Peak n":             f"{kpis['n_peak_cm3']:.3e}{warn}",
        "Peak B (β=1)":       f"{kpis['B_at_beta1_T']:.2f}",
        "Peak β":             f"{kpis['beta_val']:.3f}{warn}",
        "Triple product":     f"{kpis['triple_product']:.3e}",
        "Burnup fraction":    f"{kpis['f_burn'] * 100:.3f}",
        "Merge efficiency":   f"{kpis['eta_merge'] * 100:.1f}",
        "Pfus / Pbrem ratio": f"{kpis['ratio_pfus_pbrem']:.2f}",
        "Neutron yield":      f"{kpis['N_neutrons']:.3e}",
        "Tritium production": f"{kpis['N_tritium']:.3e}",
    }
    _beta_note = "  ·  ⚠ β > 1 — yield KPIs greyed (non-physical)" if kpis["beta_val"] > 1.0 else ""
    render_kpi_table(
        rows_from_registry(SINGLE_PULSE_KPIS, computed),
        caption=(
            f"ε = {params['eps']:.0f}  ·  n_pre = {params['n_pre']:.2e} cm⁻³  "
            f"·  B limit = {HELION_B_MAX_T:.0f} T  "
            f"·  Peak β = (B_β=1 / B_limit)² at V_min  "
            f"·  E_fus = {kpis['E_fus_J']:.3e} J  ·  E_heat = {kpis['E_heat_J']:.3e} J  "
            f"·  E_elec = {kpis['E_elec_J']:.3e} J  "
            f"[peak/aggregate values from Radau ODE trajectory]"
            f"{_beta_note}"
        ),
        class_overrides=_yield_overrides(kpis["beta_val"]),
    )

    # ── Time-series plot: B, Ti, n, P_fus vs. t (3E.4) ────────────────────────
    t_ms = traj["t_ms"]
    fig = make_subplots(
        rows=2, cols=2,
        subplot_titles=(
            "B field [T]  (β=1 at V_min; flat-top = Peak B KPI)",
            "Ti [keV]",
            "n_i [cm⁻³]",
            "P_fus [W]",
        ),
        vertical_spacing=0.18,
        horizontal_spacing=0.12,
    )
    fig.add_trace(
        go.Scatter(
            x=t_ms, y=traj["B_T"], name="B_drive",
            line=dict(color=_HELION_TRACE_COLORS["B_drive"], width=2),
        ),
        row=1, col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=t_ms, y=traj["T_keV"], name="Ti",
            line=dict(color=_HELION_TRACE_COLORS["Ti"], width=2),
        ),
        row=1, col=2,
    )
    fig.add_trace(
        go.Scatter(
            x=t_ms, y=traj["n_cm3"], name="n_i",
            line=dict(color=_HELION_TRACE_COLORS["n_i"], width=2),
        ),
        row=2, col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=t_ms, y=traj["P_fus_W"], name="P_fus",
            line=dict(color=_HELION_TRACE_COLORS["P_fus"], width=2),
        ),
        row=2, col=2,
    )
    for r, c in [(1, 1), (1, 2), (2, 1), (2, 2)]:
        fig.update_xaxes(title_text="Time [ms]", row=r, col=c)
    fig.update_yaxes(title_text="B [T]", row=1, col=1)
    fig.update_yaxes(title_text="Ti [keV]", row=1, col=2)
    fig.update_yaxes(title_text="n_i [cm⁻³]", row=2, col=1)
    fig.update_yaxes(title_text="P_fus [W]", row=2, col=2)
    fig.update_layout(showlegend=False)
    _styled_helion_figure(fig, height=480, title="FRC Single Pulse — Time-Resolved ODE")
    st.plotly_chart(fig, use_container_width=True)


def _render_sp_table_live() -> None:
    """
    Single Pulse results panel. 3E.4

    Shows the time-resolved ODE trajectory (3E) when a run has been completed,
    otherwise falls back to the static 3B/3C/3D point-evaluation table.
    """
    T_pre: float    = float(st.session_state.get("helion_pulse_speed_kev", HELION_T_PRE_KEV))
    T_post: float   = float(st.session_state.get("helion_magnet_strength_kev", int(HELION_T_BURN_KEV)))
    fill: float     = float(st.session_state.get("helion_fill_density", 1.0))
    hold_ms: float  = float(st.session_state.get("helion_hold_duration_ms", 30))
    eta_dec: float  = float(st.session_state.get("helion_eta_dec", 0.0))
    offset_ms: float = float(st.session_state.get("helion_pulse_offset_ms", 0.0))

    if T_pre >= T_post:
        st.error(
            f"T_pre ({T_pre} keV) ≥ T_post ({T_post} keV) — no compression. "
            "Increase magnet strength or decrease pulse speed."
        )
        _kpi_table_shell(SINGLE_PULSE_KPIS)
        return

    traj = st.session_state.get("sp_trajectory")
    if traj is not None:
        _render_sp_ode_results(traj)
    else:
        _render_sp_static_table(T_pre, T_post, fill, hold_ms, eta_dec, offset_ms)
        st.info("Press **Run** to execute the time-resolved Radau ODE and update KPIs.")


def _render_mp_results(result: dict) -> None:
    """
    3F.4 — MultiPulse KPI table populated with real values from multi_pulse.run().

    Single-pulse rows come from the first pulse KPIs; multi-pulse-only rows
    come from the system KPIs computed in 3F.3.
    """
    kpis     = result["first_pulse_kpis"]
    sys      = result["sys_kpis"]
    n        = result["n_pulses"]
    f_rep    = result["r_pulse_hz"]
    accum    = result["accum"]

    # ── Per-pulse Q distribution range ───────────────────────────────────────
    Q_arr = sys["Q_wall_arr"]
    with np.errstate(invalid="ignore"):
        valid_Q = Q_arr[np.isfinite(Q_arr)]
    if len(valid_Q) > 0:
        q_str = f"{float(np.min(valid_Q)):.3f} – {float(np.max(valid_Q)):.3f}"
    else:
        q_str = _PLACEHOLDER

    warn = " ⚠" if kpis.get("beta_val", 0.0) > 1.0 else ""

    def _fmt(v: float, places: int = 3) -> str:
        return fmt_value(v, places)

    P_gross_MW = sys["P_gross_W"] / 1e6
    P_net_MW   = sys["P_net_W"]   / 1e6

    computed: dict[str, str] = {
        # Single-pulse KPIs (pulse 1 representative values)
        "Wall-plug Q":        fmt_wall_q(kpis["Q_wall"], result["first_pulse_params"]["eta_direct"]),
        "Scientific Q":       _fmt(kpis["Q_sci"]),
        "Pfus / Pbrem ratio": _fmt(kpis["ratio_pfus_pbrem"]),
        "Peak T":             _fmt(kpis["T_peak_keV"], 1),
        "Peak n":             f"{kpis['n_peak_cm3']:.3e}{warn}",
        "Peak B (β=1)":       _fmt(kpis["B_at_beta1_T"], 2),
        "Peak β":             f"{kpis['beta_val']:.3f}{warn}",
        "Triple product":     f"{kpis['triple_product']:.3e}",
        "Burnup fraction":    f"{kpis['f_burn'] * 100:.4f}",
        "Merge efficiency":   f"{kpis['eta_merge'] * 100:.1f}",
        "Neutron yield":      f"{kpis['N_neutrons']:.3e}",
        "Tritium production": f"{kpis['N_tritium']:.3e}",
        # Multi-pulse-only KPIs (system-level, 3F.3)
        "Net electrical power":          f"{P_net_MW:.4f}",
        "Recirculating power fraction":  fmt_recirc_fraction(sys["f_recirc"]),
        "Gross vs net power":            f"{P_gross_MW:.4f} / {P_net_MW:.4f}",
        "Per-pulse Q distribution":      q_str,
        "Cumulative neutron yield":      f"{sys['N_neutrons_total']:.3e}",
        "Tritium produced":              f"{sys['N_tritium_total']:.3e}",
        "He-3 consumption rate":         f"{sys['he3_rate_g_per_s']:.4e}",
    }

    pulse_period_s = 1.0 / f_rep
    _mp_beta = kpis.get("beta_val", 0.0)
    _beta_note = "  ·  ⚠ β > 1 — yield KPIs greyed (non-physical)" if _mp_beta > 1.0 else ""
    render_kpi_table(
        rows_from_registry(MULTIPULSE_KPIS, computed),
        caption=(
            f"N = {n} pulses  ·  f_rep = {f_rep:.1f} Hz  "
            f"·  period = {pulse_period_s * 1e3:.1f} ms/pulse  "
            f"·  η_DEC = {result['first_pulse_params']['eta_direct']:.2f}  "
            f"·  Q_eng (avg) = {_fmt(sys['Q_eng_avg'])}  "
            f"·  He-3 remaining: {result['N_He3_final']:.3e} atoms  "
            f"[single-pulse KPIs from pulse 1; system KPIs cycle-averaged]"
            f"{_beta_note}"
        ),
        class_overrides=_yield_overrides(_mp_beta),
    )

    # ── Per-pulse Q distribution chart (3F.4) ────────────────────────────────
    Q_arr = sys["Q_wall_arr"]
    pulse_idx = np.arange(1, len(Q_arr) + 1)
    fig_q = go.Figure()
    bar_colors = [
        COLORS["green"] if (math.isfinite(q) and q >= 1.0)
        else COLORS["orange"] if (math.isfinite(q) and q >= 0.0)
        else "#e74c3c"
        for q in Q_arr
    ]
    fig_q.add_trace(go.Bar(
        x=pulse_idx,
        y=Q_arr,
        marker_color=bar_colors,
        name="Q_wall",
        hovertemplate="Pulse %{x}<br>Q_wall = %{y:.3f}<extra></extra>",
    ))
    fig_q.add_hline(y=1.0, line_dash="dash", line_color=COLORS["muted"], annotation_text="Q = 1")
    fig_q.update_layout(
        xaxis_title="Pulse index",
        yaxis_title="Wall-plug Q [—]",
    )
    _styled_helion_figure(fig_q, height=300, title="Per-Pulse Q_wall Distribution")
    st.plotly_chart(fig_q, use_container_width=True)


def _render_lt_results(result: dict) -> None:
    """
    Render all 27 LIFETIME_KPIS rows and supplemental charts for a lifetime run. 3G.5
    """
    kpis   = result["first_pulse_kpis"]
    f_rep  = result["r_pulse_hz"]
    sim_yr = result["sim_years"]

    def _fmt(v: float, places: int = 3) -> str:
        return fmt_value(v, places)

    # Single-pulse representative values (first pulse, undegraded conditions)
    warn = " ⚠ β>1" if kpis.get("beta_val", 0.0) > 1.0 else ""

    # MultiPulse-level power at t=0
    P_gross_0_MW = result["P_gross_MW_arr"][0]
    P_net_0_MW   = result["P_elec_MW_arr"][0]
    P_final_MW   = result["P_elec_MW_arr"][-1]
    f_recirc_0   = (P_gross_0_MW - P_net_0_MW) / P_gross_0_MW if P_gross_0_MW > 0.0 else float("inf")

    Q_i   = result["Q_wall_initial"]
    Q_f   = result["Q_wall_final"]
    q_str = f"{Q_i:.3f} (BOL) → {Q_f:.3f} (EOL)"

    # Total tritium in machine at end [atoms]
    N_T_final = float(result["N_T_arr"][-1])

    total_pulses = result["total_pulses"]
    LCOE = result["LCOE_USD_MWh"]

    computed: dict[str, str] = {
        # ── Single-pulse KPIs (from pulse 1 at undegraded conditions) ────────
        "Wall-plug Q":        fmt_wall_q(Q_i, result["eta_direct"]),
        "Scientific Q":       _fmt(kpis["Q_sci"]),
        "Pfus / Pbrem ratio": _fmt(kpis["ratio_pfus_pbrem"]),
        "Peak T":             _fmt(kpis["T_peak_keV"], 1),
        "Peak n":             f"{kpis['n_peak_cm3']:.3e}{warn}",
        "Peak B (β=1)":       _fmt(kpis["B_at_beta1_T"], 2),
        "Peak β":             f"{kpis['beta_val']:.3f}{warn}",
        "Triple product":     f"{kpis['triple_product']:.3e}",
        "Burnup fraction":    f"{kpis['f_burn'] * 100:.4f}",
        "Merge efficiency":   f"{kpis['eta_merge'] * 100:.1f}",
        "Neutron yield":      f"{kpis['N_neutrons']:.3e}",
        "Tritium production": f"{kpis['N_tritium']:.3e}",
        # ── MultiPulse-level KPIs (time-averaged, 3G.4) ──────────────────────
        "Net electrical power":         f"{P_net_0_MW:.4f} → {P_final_MW:.4f}",
        "Recirculating power fraction": fmt_recirc_fraction(f_recirc_0),
        "Gross vs net power":           f"{P_gross_0_MW:.4f} / {P_net_0_MW:.4f}",
        "Per-pulse Q distribution":     q_str,
        "Cumulative neutron yield":     f"{result['N_neutrons_lifetime']:.3e}",
        "Tritium produced":             f"{N_T_final:.3e}",
        "He-3 consumption rate":        f"{result['he3_rate_g_per_s']:.4e}",
        # ── Lifetime-only KPIs (3G.2–3G.4) ──────────────────────────────────
        "Lifetime energy delivered":    f"{result['E_net_GJ']:.4f}",
        "Capacity factor":              f"{result['CF'] * 100:.2f}",
        "LCOE":                         _fmt(LCOE, 2) if math.isfinite(LCOE) else "∞ (net consumer)",
        "Cumulative neutron fluence":   f"{result['fluence_n_cm2']:.3e}",
        "First-wall DPA":               f"{result['dpa_final']:.4e}",
        "Cumulative He-3 consumed":     f"{result['he3_consumed_mg']:.4f}",
        "Component remaining life vs rated": f"{result['component_life_pct']:.1f}",
        "Total pulses":                 f"{int(total_pulses):.3e}",
    }

    _lt_beta = kpis.get("beta_val", 0.0)
    _beta_note = "  ·  ⚠ β > 1 — yield KPIs greyed (non-physical)" if _lt_beta > 1.0 else ""
    render_kpi_table(
        rows_from_registry(LIFETIME_KPIS, computed),
        caption=(
            f"Simulation: {sim_yr:.1f} yr  ·  f_rep = {f_rep:.1f} Hz  "
            f"·  η_DEC = {result['eta_direct']:.2f}  "
            f"·  Z_eff: {result['Z_eff_initial']:.3f} → {result['Z_eff_final']:.3f}  "
            f"·  DPA limit: {result['dpa_final']:.3e} / 10.0 (APPROXIMATION)  "
            f"[single-pulse KPIs from pulse 1 at BOL; lifetime KPIs cycle-averaged over {sim_yr:.1f} yr]"
            f"{_beta_note}"
        ),
        class_overrides=_yield_overrides(_lt_beta),
    )

    # ── Supplemental lifetime charts ──────────────────────────────────────────
    t_days = result["t_days"]

    fig = make_subplots(
        rows=2, cols=2,
        subplot_titles=[
            "Q drift (Z_eff/τ_E degradation)",
            "Net power delivered [MW]",
            "Fuel inventory [atoms]",
            "First-wall DPA accumulation",
        ],
        vertical_spacing=0.14,
        horizontal_spacing=0.10,
    )

    fig.add_trace(
        go.Scatter(
            x=t_days, y=result["Q_wall_arr"], name="Q_wall",
            line=dict(color=_HELION_TRACE_COLORS["Q_wall"], width=2),
        ),
        row=1, col=1,
    )
    fig.add_hline(y=1.0, line_dash="dash", line_color=COLORS["muted"], row=1, col=1)
    fig.add_trace(
        go.Scatter(
            x=t_days, y=result["P_elec_MW_arr"], name="P_net [MW]",
            line=dict(color=_HELION_TRACE_COLORS["P_net"], width=2),
        ),
        row=1, col=2,
    )
    fig.add_trace(
        go.Scatter(
            x=t_days, y=result["N_D"], name="N_D [atoms]",
            line=dict(color=_HELION_TRACE_COLORS["N_D"], width=2),
        ),
        row=2, col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=t_days, y=result["N_He3"], name="N_He3 [atoms]",
            line=dict(color=_HELION_TRACE_COLORS["N_He3"], width=2),
        ),
        row=2, col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=t_days, y=result["dpa"], name="dpa",
            line=dict(color=_HELION_TRACE_COLORS["dpa"], width=2),
        ),
        row=2, col=2,
    )

    fig.update_xaxes(title_text="Time [days]")
    fig.update_yaxes(title_text="Q_wall [—]", row=1, col=1)
    fig.update_yaxes(title_text="P_net [MW]", row=1, col=2)
    fig.update_yaxes(title_text="Atoms", row=2, col=1)
    fig.update_yaxes(title_text="dpa [—]", row=2, col=2)
    _styled_helion_figure(fig, height=600, title="Lifetime Q Drift, Power & Materials")
    st.plotly_chart(fig, use_container_width=True)


def _run_validation() -> list[dict]:
    """
    Run validation checks and return a list of check records.
    Each record: {group, name, expected, actual, unit, passed, message}
    No assertions raised — all results collected for display.

    Sections:
      4.1  Bosch-Hale reactivity polynomial correctness
      4.2  Adiabatic compression physics laws
      4.3  Edge-case scenarios (SC-1/SC-2/SC-3)
      5.X  Physics regression suite across all five presets (R1–R6)
    """
    from helion.config import (
        SIGMA_V_100KEV_TARGET,
        HELION_B_MAX_T as _B_MAX,
        HELION_N_REF_CM3,
        HELION_T_PRE_KEV as _T_PRE,
        HELION_T_BURN_KEV as _T_BURN,
        HELION_PULSE_WIDTH_S as _PW,
        HELION_P_HEAT_W as _PH,
        K_BETA,
    )
    from helion.physics.reactivity import (
        bosch_hale_sigma_v,
        bosch_hale_sigma_v_dd_tp,
        bosch_hale_sigma_v_dd_he3n,
    )
    from helion.physics.compression import (
        compressed_temperature,
        compression_ratio_from_temperatures,
        peak_density,
        beta as _beta,
    )

    checks: list[dict] = []

    def _chk(group, name, expected, actual, unit, tol_rel=None, tol_abs=None, pass_fn=None):
        if pass_fn is not None:
            passed = pass_fn(actual)
        elif tol_rel is not None:
            passed = abs(actual - expected) / max(abs(expected), 1e-99) <= tol_rel
        elif tol_abs is not None:
            passed = abs(actual - expected) <= tol_abs
        else:
            passed = True
        checks.append(dict(group=group, name=name, expected=expected, actual=actual, unit=unit, passed=passed))

    # ── 4.1: Bosch-Hale reactivity ────────────────────────────────────────────
    g = "4.1 Bosch-Hale"
    _chk(g, "σv(DHe3, 50 keV)",   5.5537e-17, bosch_hale_sigma_v(50.0),   "cm³/s", tol_rel=0.001)
    _chk(g, "σv(DHe3, 100 keV)",  1.7184e-16, bosch_hale_sigma_v(100.0),  "cm³/s", tol_rel=0.001)
    _chk(g, "σv(DHe3, 200 keV)",  2.7588e-16, bosch_hale_sigma_v(200.0),  "cm³/s", tol_rel=0.001)
    _chk(g, "σv(DHe3, 100 keV) vs spec target", SIGMA_V_100KEV_TARGET,
         bosch_hale_sigma_v(100.0), "cm³/s",
         pass_fn=lambda v: SIGMA_V_100KEV_TARGET / 2.0 < v < SIGMA_V_100KEV_TARGET * 2.0)
    dd_tp  = bosch_hale_sigma_v_dd_tp(100.0)
    dd_h3n = bosch_hale_sigma_v_dd_he3n(100.0)
    _chk(g, "D-D branch symmetry (100 keV)", dd_tp, dd_h3n, "cm³/s",
         pass_fn=lambda v: abs(v - dd_tp) / max(dd_tp, 1e-99) < 1e-10)
    _chk(g, "DHe3 > DD T+p at 100 keV", 1, 1 if bosch_hale_sigma_v(100.0) > dd_tp else 0, "bool",
         pass_fn=lambda v: v == 1)
    temps_mono = [10, 50, 100, 200]
    svs_mono = [bosch_hale_sigma_v(T) for T in temps_mono]
    mono_ok = all(svs_mono[i] < svs_mono[i+1] for i in range(len(svs_mono)-1))
    _chk(g, "DHe3 monotonic 10→200 keV", 1, 1 if mono_ok else 0, "bool",
         pass_fn=lambda v: v == 1)

    # ── 4.2: Compression physics ───────────────────────────────────────────────
    g = "4.2 Compression"
    eps = compression_ratio_from_temperatures(_T_PRE, 100.0)
    T_rt = compressed_temperature(_T_PRE, eps)
    _chk(g, "Round-trip T (2→ε→100 keV)", 100.0, T_rt, "keV", tol_rel=1e-6)
    _chk(g, "ε at design (2→100 keV)", 353.55, eps, "—", tol_rel=1e-3)
    n_max = peak_density(_B_MAX, 100.0, 100.0)
    beta_at_nmax = _beta(n_max, 100.0, 100.0, _B_MAX)
    _chk(g, "β=1 at n_max(B,T)", 1.0, beta_at_nmax, "—", tol_rel=1e-6)
    import math as _math
    eps_a, eps_b = 50.0, 200.0
    T_a = compressed_temperature(_T_PRE, eps_a)
    T_b = compressed_temperature(_T_PRE, eps_b)
    n_a = HELION_N_REF_CM3 * eps_a
    n_b = HELION_N_REF_CM3 * eps_b
    B_a = _math.sqrt(K_BETA * n_a * 2.0 * T_a)
    B_b = _math.sqrt(K_BETA * n_b * 2.0 * T_b)
    log_slope = _math.log(B_b / B_a) / _math.log(T_b / T_a)
    _chk(g, "B∝T^(5/4) log-slope", 1.25, log_slope, "—", tol_rel=1e-4)

    # ── 4.3: Edge cases ────────────────────────────────────────────────────────
    g = "4.3 Edge cases"
    try:
        r_sc1 = _sp_mode.run(_T_PRE, _T_BURN, _PW, P_heat_W=0.0, eta_direct=0.0)
        k1 = r_sc1["kpis"]
        _chk(g, "SC-1: Q_wall(η=0) = −1.0", -1.0, k1["Q_wall"], "—", tol_abs=1e-9)
        _chk(g, "SC-1: Q_sci > 0 at η=0",   1, 1 if k1["Q_sci"] > 0 else 0, "bool",
             pass_fn=lambda v: v == 1)
        _chk(g, "SC-1: E_fus > 100 J",       100.0, k1["E_fus_J"], "J",
             pass_fn=lambda v: v > 100.0)
    except Exception as exc:
        checks.append(dict(group=g, name="SC-1: run failed", expected="—", actual=str(exc), unit="—", passed=False))

    try:
        _sc2_fill = 1.5
        r_sc2 = _sp_mode.run(_T_PRE, _T_BURN, _PW, P_heat_W=0.0, eta_direct=0.0, fill=_sc2_fill)
        k2 = r_sc2["kpis"]
        ideal_sc2 = ideal_adiabatic_peak_conditions(_T_PRE, _T_BURN, _sc2_fill)
        _chk(g, "SC-2: ideal β>1 at fill=1.5", 1, 1 if ideal_sc2["beta_at_Bmax"] > 1.0 else 0, "bool",
             pass_fn=lambda v: v == 1)
        _chk(g, "SC-2: ideal/ODE β > 2×", 1,
             1 if ideal_sc2["beta_at_Bmax"] / max(k2["beta_val"], 1e-30) > 2.0 else 0, "bool",
             pass_fn=lambda v: v == 1)
        _chk(g, "SC-2: Peak β = (B_β=1/B_max)²", k2["beta_val"],
             (k2["B_at_beta1_T"] / _B_MAX) ** 2, "—", tol_rel=1e-4)
    except Exception as exc:
        checks.append(dict(group=g, name="SC-2: run failed", expected="—", actual=str(exc), unit="—", passed=False))

    try:
        r_sc3q = _sp_mode.run(_T_PRE, _T_BURN, 0.001, P_heat_W=0.0, eta_direct=0.0)
        r_sc3b = _sp_mode.run(_T_PRE, _T_BURN, _PW,   P_heat_W=0.0, eta_direct=0.0)
        ratio  = r_sc3q["kpis"]["E_fus_J"] / max(r_sc3b["kpis"]["E_fus_J"], 1e-99)
        _chk(g, "SC-3: E_fus(1ms)/E_fus(30ms) < 0.10", 0.10, ratio, "—",
             pass_fn=lambda v: v < 0.10)
        _chk(g, "SC-3: Quench E_fus < 300 J", 300.0, r_sc3q["kpis"]["E_fus_J"], "J",
             pass_fn=lambda v: v < 300.0)
    except Exception as exc:
        checks.append(dict(group=g, name="SC-3: run failed", expected="—", actual=str(exc), unit="—", passed=False))

    # ── 5.X: Physics regression suite — all five presets ─────────────────────
    # R1 Pfus/Pbrem in [0.1, 200]   — catches C_BREM unit errors
    # R2 T_peak bounded              — catches fusion runaway or failed compression
    # R3 tau_E_eff <= hold           — catches removal of the confinement cap
    # R4 N_neutrons >= N_tritium_net — catches D-D branch accounting errors
    # R5 beta consistent from n,T,B — catches formula divergence between modules
    # R6 energy conservation < 5%   — catches new ODE terms that break accounting
    try:
        from helion.validation.physics_regression import run_all_preset_regressions
        regression_checks = run_all_preset_regressions()
        # Normalise to the same dict shape as the existing _chk() helper
        for rc in regression_checks:
            checks.append(dict(
                group=rc["group"],
                name=rc["name"],
                expected=rc["expected"],
                actual=rc["actual"],
                unit=rc["unit"],
                passed=rc["passed"],
                # "message" is a superset field — used by pytest but ignored by the
                # existing _render_validation_panel HTML renderer (no breaking change)
                message=rc.get("message", ""),
            ))
    except Exception as exc:
        checks.append(dict(
            group="5.X Physics regression",
            name="regression suite failed to import/run",
            expected="success",
            actual=str(exc),
            unit="—",
            passed=False,
            message=f"{type(exc).__name__}: {exc}",
        ))

    return checks


def _render_validation_panel(checks: list[dict]) -> None:
    """Render the 4.1–4.3 validation results as a styled table with pass/fail flags."""
    n_pass = sum(1 for c in checks if c["passed"])
    n_fail = sum(1 for c in checks if not c["passed"])
    delta_color = "inverse" if n_fail else "normal"
    st.metric(
        "Validation checks passed",
        f"{n_pass}/{len(checks)}",
        delta=f"{n_fail} failed" if n_fail else "all pass",
        delta_color=delta_color,
    )

    def _fmt(v):
        if isinstance(v, float):
            return f"{v:.4e}" if (abs(v) > 1e4 or (v != 0.0 and abs(v) < 1e-2)) else f"{v:.6g}"
        return str(v)

    val_rows = [
        (
            c["group"],
            c["name"],
            _fmt(c["expected"]),
            _fmt(c["actual"]),
            c["unit"],
            "✓" if c["passed"] else "✗",
            c.get("message", ""),
        )
        for c in checks
    ]

    _inject_kpi_table_css()

    parts = [
        '<div class="helion-kpi-wrap"><table class="helion-kpi-table">',
        "<thead><tr>"
        "<th>Group</th><th>Check</th><th>Expected</th><th>Actual</th><th>Unit</th>"
        "<th style='text-align:right'>Pass</th>"
        "</tr></thead><tbody>",
    ]
    for group, name, exp, act, unit, flag, msg in val_rows:
        css = "helion-val-green" if flag == "✓" else "helion-val-trip"
        # Show detail message as a tooltip on the flag cell (always available on hover).
        # For failures, also show a detail row below so it's visible without hovering.
        tooltip = f" title='{msg}'" if msg else ""
        parts.append(
            f"<tr>"
            f"<td class='helion-kpi-name'>{group}</td>"
            f"<td class='helion-kpi-name'>{name}</td>"
            f"<td class='helion-kpi-unit'>{exp}</td>"
            f"<td class='helion-kpi-unit'>{act}</td>"
            f"<td class='helion-kpi-unit'>{unit}</td>"
            f"<td class='helion-kpi-val {css}' style='text-align:right'{tooltip}>{flag}</td>"
            f"</tr>"
        )
        if flag == "✗" and msg:
            # Detail row: spans all columns, muted text, small font
            parts.append(
                f"<tr>"
                f"<td colspan='6' style='padding:2px 8px 6px 24px;"
                f"font-size:0.78em;color:#aaa;font-style:italic'>{msg}</td>"
                f"</tr>"
            )
    parts.append("</tbody></table></div>")
    st.markdown("".join(parts), unsafe_allow_html=True)


def render_helion_app(*, include_sidebar: bool = True) -> None:
    """
    Render the full Helion FRC digital twin UI.

    Args:
        include_sidebar: When True, append Helion controls to the Streamlit sidebar.
    """
    inject_dark_theme()
    _init_session_state()

    mode = st.session_state["helion_mode"]
    if include_sidebar:
        with st.sidebar:
            mode = _render_helion_sidebar()

    sim_id = ensure_sim_run_id()
    col_title, col_status = st.columns([3, 1])
    with col_title:
        st.markdown(
            """
            <div class="dashboard-header">
                <h1>NUCLEAR SIMULATION DASHBOARD</h1>
                <div class="subtitle">Core Physics Visualization System · Helion FRC · D–He³ Point Model</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with col_status:
        st.markdown(
            f'<div style="text-align:right;padding-top:0.5rem;">'
            f'<div class="status-sim">SIM: {sim_id}</div>'
            f'<span class="status-online">● Helion Online</span></div>',
            unsafe_allow_html=True,
        )
    st.caption(blurb("app_title_helion"))
    st.caption(
        f"Mode: **{mode}** — adjust parameters in the sidebar, then press **Run** in the active section."
    )

    tab_sp, tab_mp, tab_lt, tab_val = st.tabs([_MODE_SINGLE, _MODE_MULTI, _MODE_LIFETIME, "Validate"])

    with tab_sp:
        st.markdown('<div class="panel-card"><h4>Single Pulse Results</h4>', unsafe_allow_html=True)
        if mode != _MODE_SINGLE:
            st.info(f"Switch mode to **{_MODE_SINGLE}** in the sidebar to use this section.")

        _render_sp_table_live()

        col_run, col_reset = st.columns([1, 4])
        with col_run:
            run_clicked = st.button("Run", key="btn_run_sp", type="primary")
        with col_reset:
            if st.button("Clear", key="btn_clear_sp"):
                st.session_state["sp_trajectory"] = None
                st.rerun()

        if run_clicked:
            T_pre = float(st.session_state.get("helion_pulse_speed_kev", HELION_T_PRE_KEV))
            T_post = float(st.session_state.get("helion_magnet_strength_kev", int(HELION_T_BURN_KEV)))
            fill = float(st.session_state.get("helion_fill_density", 1.0))
            hold_ms = float(st.session_state.get("helion_hold_duration_ms", 30))
            eta_dec = float(st.session_state.get("helion_eta_dec", 0.0))
            offset_ms = float(st.session_state.get("helion_pulse_offset_ms", 0.0))

            if T_pre < T_post:
                with st.spinner("Integrating FRC pulse ODE (Radau)…"):
                    try:
                        traj = _sp_mode.run(
                            T_pre_keV=T_pre,
                            T_post_keV=T_post,
                            pulse_width_s=hold_ms * 1e-3,
                            P_heat_W=0.0,
                            eta_direct=eta_dec,
                            fill=fill,
                            offset_ms=offset_ms,
                        )
                        st.session_state["sp_trajectory"] = traj
                        st.session_state["sp_last_run"] = datetime.datetime.now().isoformat(
                            timespec="seconds"
                        )
                        st.rerun()
                    except Exception as exc:
                        st.error(f"ODE integration failed: {exc}")

        if st.session_state["sp_last_run"]:
            st.caption(f"Last run: {st.session_state['sp_last_run']}")
        st.markdown("</div>", unsafe_allow_html=True)

    with tab_mp:
        st.markdown('<div class="panel-card"><h4>MultiPulse Results</h4>', unsafe_allow_html=True)
        if mode != _MODE_MULTI:
            st.info(f"Switch mode to **{_MODE_MULTI}** in the sidebar to use this section.")

        mp_traj = st.session_state.get("mp_trajectory")
        if mp_traj is not None:
            _render_mp_results(mp_traj)
        else:
            _kpi_table_shell(MULTIPULSE_KPIS)
            st.info("Press **Run** to execute the N-pulse accumulation and populate this table.")

        col_run_mp, col_clear_mp = st.columns([1, 4])
        with col_run_mp:
            run_mp_clicked = st.button("Run", key="btn_run_mp", type="primary")
        with col_clear_mp:
            if st.button("Clear", key="btn_clear_mp"):
                st.session_state["mp_trajectory"] = None
                st.rerun()

        if run_mp_clicked:
            T_pre   = float(st.session_state.get("helion_pulse_speed_kev", HELION_T_PRE_KEV))
            T_post  = float(st.session_state.get("helion_magnet_strength_kev", int(HELION_T_BURN_KEV)))
            hold_ms = float(st.session_state.get("helion_hold_duration_ms", 30))
            eta_dec = float(st.session_state.get("helion_eta_dec", 0.0))
            n_p     = int(st.session_state.get("helion_n_pulses", 10))
            f_rep   = float(st.session_state.get("helion_rep_rate_hz", 1.0))

            if T_pre >= T_post:
                st.error(
                    f"T_pre ({T_pre} keV) ≥ T_post ({T_post} keV) — no compression. "
                    "Increase magnet strength or decrease pulse speed."
                )
            else:
                with st.spinner(f"Integrating {n_p} FRC pulses at {f_rep} Hz (Radau)…"):
                    try:
                        mp_result = _mp_mode.run(
                            n_pulses=n_p,
                            r_pulse_hz=f_rep,
                            T_pre_keV=T_pre,
                            T_post_keV=T_post,
                            pulse_width_s=hold_ms * 1e-3,
                            P_heat_W=0.0,
                            eta_direct=eta_dec,
                        )
                        st.session_state["mp_trajectory"] = mp_result
                        st.session_state["mp_last_run"] = datetime.datetime.now().isoformat(
                            timespec="seconds"
                        )
                        st.rerun()
                    except Exception as exc:
                        st.error(f"MultiPulse run failed: {exc}")

        if st.session_state["mp_last_run"]:
            st.caption(f"Last run: {st.session_state['mp_last_run']}")
        st.markdown("</div>", unsafe_allow_html=True)

    with tab_lt:
        st.markdown('<div class="panel-card"><h4>Lifetime Results</h4>', unsafe_allow_html=True)
        if mode != _MODE_LIFETIME:
            st.info(f"Switch mode to **{_MODE_LIFETIME}** in the sidebar to use this section.")

        lt_traj = st.session_state.get("lt_trajectory")
        if lt_traj is not None:
            _render_lt_results(lt_traj)
        else:
            _kpi_table_shell(LIFETIME_KPIS)
            st.info("Configure parameters in the sidebar, then press **Run** to execute the lifetime simulation.")

        col_run_lt, col_clear_lt = st.columns([1, 4])
        with col_run_lt:
            lt_run_clicked = st.button("Run", key="btn_run_lt", type="primary")
        with col_clear_lt:
            if st.button("Clear", key="btn_clear_lt"):
                st.session_state["lt_trajectory"] = None
                st.session_state["lt_last_run"] = None
                st.rerun()

        if lt_run_clicked:
            f_rep_lt  = float(st.session_state.get("helion_rep_rate_hz", 1.0))
            T_post_lt = float(st.session_state.get("helion_magnet_strength_kev", int(HELION_T_BURN_KEV)))
            eta_lt    = float(st.session_state.get("helion_eta_dec", 0.0))
            dur_yr    = float(st.session_state.get("helion_run_duration_years", 1.0))
            try:
                with st.spinner(f"Running {dur_yr:.1f}-year lifetime simulation…"):
                    lt_result = _lt_mode.run(
                        sim_years=dur_yr,
                        r_pulse_hz=f_rep_lt,
                        T_burn_keV=T_post_lt,
                        eta_direct=eta_lt,
                        pts_per_day=2.0,
                    )
                st.session_state["lt_trajectory"] = lt_result
                st.session_state["lt_last_run"] = datetime.datetime.now().isoformat(
                    timespec="seconds"
                )
                st.rerun()
            except Exception as exc:
                st.error(f"Lifetime run failed: {exc}")

        if st.session_state["lt_last_run"]:
            st.caption(f"Last run: {st.session_state['lt_last_run']}")
        st.markdown("</div>", unsafe_allow_html=True)

    with tab_val:
        st.markdown('<div class="panel-card"><h4>Validation Suite</h4>', unsafe_allow_html=True)
        st.caption(
            "Runs the permanent regression tests in-app. "
            "Sections 4.1–4.3: σv polynomial fidelity, adiabatic compression laws, edge-case scenarios. "
            "Section 5.X: physics regression suite across all five presets — "
            "R1 Pfus/Pbrem range · R2 T_peak bound · R3 τ_E ≤ hold · "
            "R4 neutrons ≥ tritium · R5 β consistency · R6 energy conservation. "
            "Same checks as `pytest tests/validation/test_helion_preset_regression.py`."
        )

        val_results = st.session_state.get("val_results")
        if val_results is not None:
            _render_validation_panel(val_results)
        else:
            st.info("Press **Validate** to run all checks. Typically completes in ~2 s.")

        col_v, col_vc = st.columns([1, 4])
        with col_v:
            val_clicked = st.button("Validate", key="btn_validate", type="primary")
        with col_vc:
            if st.button("Clear", key="btn_clear_val"):
                st.session_state["val_results"] = None
                st.rerun()

        if val_clicked:
            with st.spinner("Running validation checks…"):
                results = _run_validation()
            st.session_state["val_results"] = results
            st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)
