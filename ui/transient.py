# ui/transient.py — Transient (short-scale) dashboard. No physics here.

from __future__ import annotations

import datetime
import math
import time
from typing import Any

import numpy as np
import plotly.graph_objects as go
import streamlit as st
from scipy.optimize import brentq

from config import (
    ACTIVE_FUEL_HEIGHT_M,
    ALPHA_DOPPLER,
    ALPHA_MOD,  # retained for fallback imports elsewhere
    BU_EOC,
    CP_COOLANT,
    DNBR_LIMIT,
    FUEL_ASSEMBLIES,
    FUEL_CENTERLINE_TEMP_LIMIT_C,
    FUEL_MELT_TEMP_C,
    G_RATED_KG_M2S,
    IDX_N,
    IDX_TCOOL,
    IDX_TFUEL,
    IDX_XE,
    K_SM,
    K_XE,
    MDOT_RATED,
    N_FUEL_RODS,
    P_RATED_TH,
    P_RATED_ELEC,
    PRIMARY_PRESSURE_PSIA,
    RHO_EXCESS_BOC_PCM,
    RHO_EXCESS_SWING_PCM,
    K_EFF_TRIP,
    ROD_WORTH_TOTAL_PCM,
    SAT_LIQUID_ENTHALPY_KJ_KG,
    SAT_TEMP_PRIMARY_C,
    T_INLET,
    TRANSIENT_PLOT_WINDOW_S,
)
from models.pwr.kinetics import alpha_doppler_pcm_C, alpha_mod_pcm_C
from physics.reactivity import (
    find_critical_boron,
    find_critical_rod_fraction,
    reactivity_components_pcm,
)
from physics.steady_state import run_pwr
from physics.thermal_hydraulics import clad_outer_surface_temp, dnbr, fuel_centerline_temp
from solvers.short_scale import build_steady_state, reactivity_components, run_pwr_short
from ui.info_blurbs import blurb, render_chart_title
from ui.kpi_card import (
    KPICard,
    StatusLevel,
    electric_power_display_max_mwe,
    make_boron_for_k1_card,
    make_dnbr_card,
    make_fuel_temp_card,
    make_keff_card,
    make_reactivity_card,
    render_kpi_grid,
)
from ui.theme import COLORS, apply_plotly_theme
from scenarios.library import SCENARIOS, Scenario
from cache.scenarios import get_cached_scenario, scenario_run_meta

# Geometry constants shared with plant_state_panel — single source in config.py
_G_RATED_KG_M2S: float = G_RATED_KG_M2S   # rated mass flux [kg/(m²·s)] (~3884)
# Average rated linear heat rate [kW/m]: q' = P_rated / (N_rods × L_active)
_Q_LINEAR_RATED_KW_M: float = (P_RATED_TH / 1e3) / (N_FUEL_RODS * ACTIVE_FUEL_HEIGHT_M)

# ── Safety status thresholds — single documented source for the Transient tab
# Source: NRC RG 1.124 (DNBR); NRC SRP 4.2 (fuel centerline temp)
# T_cladding > T_sat alone is NOT an alarm — subcooled nucleate boiling is normal in a PWR.
_DNBR_SAFDL: float = float(DNBR_LIMIT)            # 1.30 — W-3 SAFDL (TRIP-preclusion limit)
_DNBR_PHYSICAL_LIMIT: float = 1.0                  # < 1.0 → physical DNB occurring
_T_FUEL_WARN_FRAC: float = 0.90                    # 90 % of centerline limit → WARNING

def _minspan_range(arr: "np.ndarray", floor: float, pad: float = 0.05) -> list:
    """Y-axis [lo, hi] with at least `floor` span; prevents autoscale into FP noise."""
    lo, hi = float(arr.min()), float(arr.max())
    span = hi - lo
    if span < floor:
        center = (lo + hi) / 2.0
        return [center - floor / 2.0, center + floor / 2.0]
    return [lo - pad * span, hi + pad * span]


def _symmetric_pcm_range(arr: np.ndarray, *, floor: float = 150.0, pad: float = 0.12) -> list[float]:
    """Symmetric ρ axis centered on zero so positive/negative excursions are both visible."""
    bound = max(float(np.max(np.abs(arr))), floor / 2.0)
    bound *= 1.0 + pad
    return [-bound, bound]


def _visible_through(t: np.ndarray, t_max: float, *series: np.ndarray) -> tuple:
    """Slice time and companion series to t <= t_max (plot window)."""
    mask = t <= t_max + 1e-12
    sliced = (t[mask],) + tuple(s[mask] for s in series)
    return sliced


def _power_yaxis_ticks(y_lo: float, y_hi: float, *, log_scale: bool) -> tuple[list[float], str]:
    """Pick non-overlapping y-axis ticks for the relative-power panel."""
    if log_scale:
        log_lo = math.log10(max(y_lo, 1e-12))
        log_hi = math.log10(max(y_hi, y_lo * 1.01))
        span = log_hi - log_lo
        if span <= 0.35:
            ticks = [y_lo, math.sqrt(y_lo * y_hi), y_hi]
        elif span <= 1.0:
            ticks = list(np.geomspace(y_lo, y_hi, 3))
        else:
            lo_dec = math.ceil(log_lo)
            hi_dec = math.floor(log_hi)
            ticks = [10.0 ** p for p in range(int(lo_dec), int(hi_dec) + 1)]
            ticks = [t for t in ticks if y_lo * 0.85 <= t <= y_hi * 1.15]
            if len(ticks) < 2:
                ticks = list(np.geomspace(y_lo, y_hi, 4))
        uniq = sorted({float(f"{t:.6g}") for t in ticks})
        return uniq, ".3g"

    span = max(y_hi - y_lo, 1e-9)
    raw_step = span / 4.0
    mag = 10.0 ** math.floor(math.log10(raw_step)) if raw_step > 0 else 0.01
    step = max(mag, math.ceil(raw_step / mag) * mag)
    start = math.floor(y_lo / step) * step
    ticks = []
    t = start
    while t <= y_hi + step * 0.25:
        if t >= y_lo - step * 0.25:
            ticks.append(round(t, 6))
        t += step
    if len(ticks) < 2:
        ticks = [y_lo, y_hi]
    return ticks, ".3f"


def _styled_ts_figure(fig: go.Figure, *, height: int = 200, margin_left: int = 64) -> go.Figure:
    """Apply transient-panel Plotly theme defaults."""
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor=COLORS["panel"],
        template="plotly_dark",
        font=dict(color=COLORS["text"], size=11),
        margin=dict(t=12, b=36, l=margin_left, r=16),
        showlegend=False,
    )
    fig.update_xaxes(gridcolor=COLORS["border"])
    fig.update_yaxes(gridcolor=COLORS["border"])
    return apply_plotly_theme(fig, height=height)


def _time_xaxis(fig: go.Figure, x_range: list[float]) -> None:
    """Shared time-axis styling for transient time-series panels."""
    fig.update_xaxes(
        title_text="Time (s)",
        range=x_range,
        showticklabels=True,
    )


def _render_transient_timeseries_panels(
    t: np.ndarray,
    n_ts: np.ndarray,
    rho_pcm: np.ndarray,
    T_fuel_ts: np.ndarray,
    T_cool_ts: np.ndarray,
    rho_xe_pcm: np.ndarray,
    *,
    scenario_name: str | None = None,
    power_label: str = "Relative power",
    t_xmax: float | None = None,
) -> None:
    """Four stacked transient charts, each with a titled hover-help blurb.

    n_ts may be fission power alone (n) or total thermal power (n + decay heat / P_rated)
    depending on the caller. power_label should reflect which quantity is plotted.

    Args:
        t_xmax: upper limit of the shared time axis [s]; None → full simulation span
    """
    _t_end = float(t[-1])
    _t_plot_max = _t_end if t_xmax is None else min(float(t_xmax), _t_end)
    _x_range = [0.0, _t_plot_max]

    t_vis, n_vis, rho_vis, tf_vis, tc_vis, xe_vis = _visible_through(
        t, _t_plot_max, n_ts, rho_pcm, T_fuel_ts, T_cool_ts, rho_xe_pcm,
    )

    _T_fuel_ss = float(tf_vis[0]) if len(tf_vis) else float(T_fuel_ts[0])
    _T_cool_ss = float(tc_vis[0]) if len(tc_vis) else float(T_cool_ts[0])
    _n_peak = float(n_vis.max()) if len(n_vis) else 1.0
    _n_t0 = float(n_vis[0]) if len(n_vis) and float(n_vis[0]) > 0.0 else 1e-9
    _use_log_power = _n_peak > 5.0 * _n_t0

    # ── Panel 1: Power ───────────────────────────────────────────────────────
    render_chart_title("Relative power", "chart_power_normalized")
    fig_power = go.Figure()
    fig_power.add_trace(go.Scatter(
        x=t_vis, y=n_vis, mode="lines",
        line=dict(color=_COL_CYAN, width=2.0),
    ))
    if _use_log_power:
        _n_body = n_vis[min(5, len(n_vis) - 1):] if len(n_vis) > 1 else n_vis
        _pos = _n_body[_n_body > 0] if len(_n_body) else np.array([1e-6])
        _y_lo = max(float(_pos.min()) * 0.5 if len(_pos) else 1e-6, 1e-6)
        _y_hi = max(float(n_vis.max()) * 1.35, _y_lo * 10.0)
        _pwr_ticks, _pwr_fmt = _power_yaxis_ticks(_y_lo, _y_hi, log_scale=True)
        fig_power.update_yaxes(
            title_text=f"{power_label} (log scale)",
            type="log",
            range=[np.log10(_y_lo), np.log10(_y_hi)],
            tickvals=_pwr_ticks,
            ticktext=[f"{v:.3g}" for v in _pwr_ticks],
            tickmode="array",
        )
    else:
        _y_rng = _minspan_range(n_vis, floor=max(0.08, _n_peak * 0.15))
        _pwr_ticks, _pwr_fmt = _power_yaxis_ticks(_y_rng[0], _y_rng[1], log_scale=False)
        fig_power.update_yaxes(
            title_text=power_label,
            range=_y_rng,
            tickvals=_pwr_ticks,
            ticktext=[f"{v:{_pwr_fmt}}" for v in _pwr_ticks],
            tickmode="array",
        )
    _time_xaxis(fig_power, _x_range)
    _styled_ts_figure(fig_power, margin_left=72)
    st.plotly_chart(fig_power, use_container_width=True, key="ts_panel_power")

    # ── Panel 2: Net reactivity ──────────────────────────────────────────────
    render_chart_title("Net reactivity", "chart_rho_pcm")
    fig_rho = go.Figure()
    fig_rho.add_trace(go.Scatter(
        x=t_vis, y=rho_vis, mode="lines",
        line=dict(color=COLORS["orange"], width=2.0),
    ))
    fig_rho.add_hline(y=0.0, line_dash="dot", line_color=COLORS["muted"], line_width=1)
    fig_rho.update_yaxes(
        title_text="Net reactivity (pcm)",
        range=_symmetric_pcm_range(rho_vis, floor=150.0),
        tickformat=".0f",
    )
    _time_xaxis(fig_rho, _x_range)
    _styled_ts_figure(fig_rho)
    st.plotly_chart(fig_rho, use_container_width=True, key="ts_panel_rho")

    # ── Panel 3: Temperature — ΔT_fuel (left axis) + T_cool absolute (right axis) ──
    render_chart_title("Fuel and coolant temperatures", "chart_delta_t")
    _dt_fuel = tf_vis - _T_fuel_ss
    fig_dt = go.Figure()
    fig_dt.add_trace(go.Scatter(
        x=t_vis, y=_dt_fuel, mode="lines",
        name=f"Fuel temp change (ref {_T_fuel_ss:.0f} °C)",
        line=dict(color=_COL_TRIP, width=2.0),
        yaxis="y",
    ))
    fig_dt.add_trace(go.Scatter(
        x=t_vis, y=tc_vis, mode="lines",
        name="Coolant temperature (°C)",
        line=dict(color="#4a90d9", width=2.0),
        yaxis="y2",
    ))
    _t_sat_c = float(SAT_TEMP_PRIMARY_C)
    fig_dt.add_trace(go.Scatter(
        x=[float(t_vis[0]), float(t_vis[-1])], y=[_t_sat_c, _t_sat_c], mode="lines",
        name=f"T_sat {_t_sat_c:.0f}°C",
        line=dict(color="#f39c12", width=1, dash="dot"),
        yaxis="y2",
    ))

    _sat_cross_mask = tc_vis >= _t_sat_c
    if _sat_cross_mask.any():
        _t_sat_cross = float(t_vis[int(np.argmax(_sat_cross_mask))])
        fig_dt.add_vline(
            x=_t_sat_cross,
            line=dict(color="#f39c12", width=1.5, dash="dash"),
            annotation_text=f"T_sat @ {_t_sat_cross:.1f} s",
            annotation_position="top right",
            annotation_font=dict(color="#f39c12", size=9),
            annotation_yref="paper",
        )

    _time_xaxis(fig_dt, _x_range)
    _styled_ts_figure(fig_dt, height=220)
    fig_dt.update_layout(
        yaxis=dict(
            title_text="Fuel temperature change (°C)",
            range=_minspan_range(_dt_fuel, floor=max(2.0, float(np.max(np.abs(_dt_fuel))) * 0.25)),
            tickformat=".1f",
            zeroline=True,
            zerolinecolor=COLORS["border"],
            gridcolor=COLORS["border"],
        ),
        yaxis2=dict(
            title_text="Coolant temperature (°C)",
            overlaying="y",
            side="right",
            range=_minspan_range(
                np.concatenate([tc_vis, [_t_sat_c]]), floor=8.0,
            ),
            showgrid=False,
            tickformat=".1f",
        ),
        showlegend=True,
        legend=dict(
            bgcolor="rgba(0,0,0,0)",
            font=dict(color=COLORS["muted"], size=9),
            x=0.01, y=0.98,
        ),
    )
    st.plotly_chart(fig_dt, use_container_width=True, key="ts_panel_delta_t")

    # ── Panel 4: Xenon reactivity ────────────────────────────────────────────
    render_chart_title("Xenon poison reactivity", "chart_rho_xe")
    fig_xe = go.Figure()
    fig_xe.add_trace(go.Scatter(
        x=t_vis, y=xe_vis, mode="lines",
        line=dict(color="#a855f7", width=2.0),
    ))
    _time_xaxis(fig_xe, _x_range)
    fig_xe.update_yaxes(
        title_text="Xenon reactivity (pcm)",
        range=_minspan_range(xe_vis, floor=max(80.0, float(np.ptp(xe_vis)) * 0.35)),
        tickformat=".0f",
    )
    _styled_ts_figure(fig_xe)
    st.plotly_chart(fig_xe, use_container_width=True, key="ts_panel_rho_xe")

    if _sat_cross_mask.any():
        _t_sat_cross = float(t_vis[int(np.argmax(_sat_cross_mask))])
        _t_peak_cool = float(t_vis[int(np.argmax(tc_vis))])
        _t_peak_val = float(tc_vis[int(np.argmax(tc_vis))])
        st.warning(
            f"**Two-phase onset detected**: T_coolant crossed T_sat ({_t_sat_c:.0f} °C) "
            f"at **t = {_t_sat_cross:.1f} s** — peak T_cool = {_t_peak_val:.0f} °C "
            f"at t = {_t_peak_cool:.1f} s. "
            "The single-phase thermal model (Eq I.1.4a-b) is no longer physically valid "
            "beyond this point. Results above T_sat are indicative trend only."
        )


# ── Status display colors (dark-theme palette, ui/theme.py)
_COL_NORMAL: str = "#3dd68c"
_COL_WARNING: str = "#f3a033"
_COL_TRIP: str = "#e74c3c"
_COL_CYAN: str = "#4fd1ed"
_COL_MUTED: str = "#7a8fa6"


def _scenario_label(sc: Scenario) -> str:
    """User-facing scenario name; tolerates stale session-state Scenario instances."""
    label = getattr(sc, "label", None)
    if label:
        return str(label)
    return sc.name.replace("_", " ").title()


def _active_scenario() -> Scenario | None:
    """Return the active safety scenario from session state, if any."""
    legacy = st.session_state.pop("active_scenario", None)
    if legacy is not None and not st.session_state.get("active_scenario_key"):
        st.session_state["active_scenario_key"] = getattr(legacy, "name", None)

    key = st.session_state.get("active_scenario_key")
    if not key:
        return None
    return SCENARIOS.get(key)


def _set_active_scenario(key: str | None) -> None:
    """Persist active scenario by registry key (not the Scenario object)."""
    st.session_state.pop("active_scenario", None)
    if key is None:
        st.session_state.pop("active_scenario_key", None)
    else:
        st.session_state["active_scenario_key"] = key


def _apply_scenario(key: str) -> None:
    """on_click callback for scenario buttons — sets slider presets and queues ODE run."""
    sc = SCENARIOS[key]
    st.session_state["power_pct"] = int(sc.presets["power_pct"])
    st.session_state["rod_insertion_pct"] = 0
    st.session_state["pwr_boron_ppm"] = int(sc.presets["boron_ppm"])
    st.session_state["coolant_flow_pct"] = int(sc.presets["flow_pct"])
    st.session_state["pending_scenario"] = key
    _set_active_scenario(None)


def _ode_input_fingerprint(inputs: dict[str, Any]) -> tuple[int, float, float, int]:
    """
    ODE-relevant sidebar inputs — used to decide when to auto-rerun the 300 s transient.

    η_thermal is excluded: it only scales electrical KPIs and must not clear a loaded
    safety scenario or trigger a needless Radau solve.
    """
    return (
        int(inputs["power_pct"]),
        float(inputs.get("rod_insertion_pct", 0.0)),
        float(inputs["boron_ppm"]),
        int(inputs["coolant_flow_pct"]),
    )


def _store_slider_transient(
    *,
    power_frac: float,
    boron_ppm: float,
    rod_worth_pcm: float,
    flow_frac: float,
    inputs: dict[str, Any],
) -> None:
    """
    Run the 300 s short-scale ODE from the current slider state and store results.

    Mirrors MSR ``render_msr_transient``: charts refresh on every Streamlit rerun when
    ODE inputs change. Clears any active safety-scenario overlay.
    """
    mdot = flow_frac * MDOT_RATED
    rod_worth_dk_k = rod_worth_pcm / 1e5
    rho_ext_func = (lambda r: lambda _t: r)(rod_worth_dk_k)

    # force_critical=False: ODE starts at physical net reactivity (= snapshot).
    # Subcritical states decay; supercritical states rise; critical states stay flat.
    y0, rho_bias = build_steady_state(
        power_fraction=power_frac,
        B_ppm=boron_ppm,
        mdot_kg_s=mdot,
        force_critical=False,
    )

    # Hybrid t_eval: log-spaced 1 ms–2 s to capture prompt excursions, then linear.
    t_eval = np.unique(np.concatenate([
        [0.0],
        np.geomspace(1e-3, 2.0, 400),
        np.linspace(2.0, 300.0, 600),
    ]))

    t0 = time.perf_counter()
    sol = run_pwr_short(
        t_span=(0.0, 300.0),
        y0=y0,
        rho_ext_func=rho_ext_func,
        rho_bias=rho_bias,
        mdot_kg_s=mdot,
        B_ppm=boron_ppm,
        t_eval=t_eval,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    st.session_state["last_transient_sol"] = sol
    st.session_state["last_transient_inputs"] = dict(inputs)
    st.session_state["last_transient_ode_fp"] = _ode_input_fingerprint(inputs)
    st.session_state["last_transient_meta"] = {
        "elapsed_ms": elapsed_ms,
        "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
        "rho_bias": rho_bias,
        "mdot": mdot,
        "B_ppm": boron_ppm,
        "rod_worth_dk_k": rod_worth_dk_k,
        "rho_ext_func": rho_ext_func,
        "boron_func": None,
    }
    _set_active_scenario(None)


def _operating_status(
    k_eff: float,
    dnbr_val: float | None,
    T_centerline: float | None,
) -> str:
    """
    PWR operating status — single source of truth for Transient tab Status badge.

    Thresholds (all from module constants above):
      TRIP:    k_eff > 1.005 | DNBR < 1.0 | T_fuel_center ≥ fuel centerline limit
      WARNING: DNBR < SAFDL (1.30) | T_fuel_center ≥ 90 % of centerline limit
      NORMAL:  all margins satisfied

    Note: T_cladding > T_sat is intentionally excluded — subcooled nucleate boiling
    at the cladding surface is normal in a PWR and does not alone constitute an alarm.
    """
    if k_eff > 1.005:
        return "TRIP"
    if dnbr_val is not None and dnbr_val < _DNBR_PHYSICAL_LIMIT:
        return "TRIP"
    t_limit = float(FUEL_CENTERLINE_TEMP_LIMIT_C)
    if T_centerline is not None and T_centerline >= t_limit:
        return "TRIP"
    if dnbr_val is not None and dnbr_val < _DNBR_SAFDL:
        return "WARNING"
    if T_centerline is not None and T_centerline >= _T_FUEL_WARN_FRAC * t_limit:
        return "WARNING"
    return "NORMAL"


def _net_rho_pcm_at_power(
    power_frac: float,
    *,
    rod_worth_pcm: float,
    boron_ppm: float,
    flow_frac: float,
    rod_frac: float,
    rho_excess_dk_k: float,
    burnup_MWdtU: float = 0.0,
) -> float:
    """Net reactivity [pcm] at a trial thermal power fraction. Eq I.1.1c."""
    # Do not cap at 1.0 — critical-power search must evaluate >100 % rated.
    pf = max(0.0, float(power_frac))
    bu = float(burnup_MWdtU)
    trial = run_pwr({
        "power_fraction": pf,
        "control_rod_worth_pcm": rod_worth_pcm,
        "boron_ppm": boron_ppm,
        "coolant_flow_fraction": flow_frac,
        "burnup_MWd_tU": bu,
        "time_since_scram_s": None,
    })
    xe = -trial["xenon_pcm"] / (K_XE * 1e5)
    sm = -trial["samarium_pcm"] / (K_SM * 1e5)
    comps = reactivity_components_pcm(
        T_fuel_C=trial["fuel_temp_C"],
        T_mod_C=trial["core_outlet_temp_C"],
        void_fraction=0.0,
        B_ppm=boron_ppm,
        rod_fraction_inserted=rod_frac,
        Xe=xe,
        Sm=sm,
        burnup_MWdtU=bu,
        rho_excess_dk_k=rho_excess_dk_k,
    )
    return float(comps["total"])


def _k_eff_from_rho_pcm(rho_pcm: float) -> float:
    """Effective k from net reactivity [pcm]. Eq I.1.1c."""
    net: float = float(rho_pcm) / 1e5
    if net >= 1.0:
        return 1e6
    return 1.0 / (1.0 - net)


def _supercritical_trip_pcm() -> float:
    """Supercritical trip threshold [pcm], aligned with config K_EFF_TRIP."""
    return (K_EFF_TRIP - 1.0) / K_EFF_TRIP * 1e5


def _supercritical_warning_pcm() -> float:
    """Supercritical warning threshold [pcm] (~+200 pcm / 1.002 Δk)."""
    return 200.0


def _criticality_status_from_rho(rho_pcm: float) -> StatusLevel | None:
    """
    Unified KPI badge status from net reactivity at the operating snapshot.

    Returns None when near critical (|ρ| < 50 pcm) so margin-bar color applies.
    """
    if rho_pcm > _supercritical_trip_pcm():
        return StatusLevel.TRIP
    if rho_pcm > _supercritical_warning_pcm():
        return StatusLevel.WARNING
    if abs(rho_pcm) <= 50.0:
        return StatusLevel.NORMAL
    return None


# Upper bound for critical-power search when supercritical at rated (dimensionless power).
_PWR_CRIT_SEARCH_MAX: float = 3.0


def _find_critical_power_fraction(
    *,
    rod_worth_pcm: float,
    boron_ppm: float,
    flow_frac: float,
    rod_frac: float,
    rho_excess_dk_k: float,
    burnup_MWdtU: float = 0.0,
) -> tuple[float, bool]:
    """
    Thermal power fraction where net reactivity = 0 (k = 1).

    Searches [0, rated] and, if needed, (rated, 300 % rated] when supercritical
    at rated power.

    Returns:
        (critical_power_frac, search_capped): fraction [≥ 0]; second flag True when
        still supercritical at the search ceiling (true critical power is higher).
    """
    def _residual(p: float) -> float:
        return _net_rho_pcm_at_power(
            p,
            rod_worth_pcm=rod_worth_pcm,
            boron_ppm=boron_ppm,
            flow_frac=flow_frac,
            rod_frac=rod_frac,
            rho_excess_dk_k=rho_excess_dk_k,
            burnup_MWdtU=burnup_MWdtU,
        )

    rho_at_zero = _residual(0.0)
    rho_at_rated = _residual(1.0)

    if rho_at_zero <= 0.0:
        return 0.0, False

    if rho_at_rated <= 0.0:
        return float(brentq(_residual, 0.0, 1.0, xtol=1e-4)), False

    rho_at_max = _residual(_PWR_CRIT_SEARCH_MAX)
    if rho_at_max <= 0.0:
        return float(brentq(_residual, 1.0, _PWR_CRIT_SEARCH_MAX, xtol=1e-4)), False

    return _PWR_CRIT_SEARCH_MAX, True


def _sustainable_power_fraction(commanded: float, crit_power_frac: float) -> float:
    """
    Thermal power limited by operator command and criticality (k = 1).

    Args:
        commanded:         requested thermal power fraction [dimensionless]
        crit_power_frac:   thermal power where net reactivity = 0 [dimensionless]

    Returns:
        min(commanded, crit_power_frac) [dimensionless]
    """
    if commanded <= 0.0 or crit_power_frac <= 0.0:
        return 0.0
    return min(crit_power_frac, commanded)


def _operating_power_fraction(
    commanded: float,
    crit_power_frac: float,
) -> tuple[float, bool]:
    """
    Thermal power fraction for sustainable electrical output KPIs.

    Operating power tracks critical power (k = 1) up to the command setpoint.
    When critical power exceeds command the snapshot is supercritical.

    Returns:
        (operating_power_frac, supercritical_at_command)
    """
    if commanded <= 0.0:
        return 0.0, False
    if crit_power_frac <= 0.0:
        return 0.0, False
    supercritical = crit_power_frac > commanded + 1e-4
    return _sustainable_power_fraction(commanded, crit_power_frac), supercritical


def _outlet_temp_from_power(thermal_power_W: float, flow_frac: float) -> float:
    """Core outlet temperature for a given thermal power and flow. Eq I.1.4b."""
    mdot = flow_frac * MDOT_RATED
    if mdot <= 0.0:
        return float(T_INLET)
    return float(T_INLET) + thermal_power_W / (mdot * CP_COOLANT)


def _electric_mwe(
    power_frac: float,
    flow_frac: float,
    outlet_temp_C: float,
    eta_thermal: float,
    *,
    eta_sg_factor: float = 1.0,
) -> float:
    """
    Net electrical output [MWe] from the unified plant efficiency. SPEC I.2.5a-c.

    η_elec = η_thermal_BOL × (η_SG(t)/η_SG,0) × (ṁ/ṁ_rated)^0.3 × outlet_correction

    η_thermal is the beginning-of-life overall cycle efficiency (the sidebar
    "Power Cycle Efficiency" slider, ≈0.33 = η_Carnot·η_turb·η_gen·η_SG,0).
    eta_sg_factor = η_SG(t)/η_SG,0 ages it down over plant life (1.0 at BOL);
    the Transient tab operates at BOL so its callers leave it at 1.0.  This is
    the single electrical-power definition shared by the Transient and Lifetime
    tabs and by the lifetime-energy integral, so all three stay consistent.

    Args:
        power_frac:     sustainable thermal power fraction [0–1]
        flow_frac:      coolant flow fraction [0–1]
        outlet_temp_C:  core outlet temperature [°C]
        eta_thermal:    BOL overall cycle efficiency [dimensionless]
        eta_sg_factor:  η_SG(t)/η_SG,0 aging factor [dimensionless]; 1.0 at BOL
    """
    thermal_mw = power_frac * (float(P_RATED_TH) / 1e6)
    flow_sg_factor = flow_frac ** 0.3
    outlet_correction = max(0.85, 1.0 - 0.001 * (outlet_temp_C - 325.5))
    return thermal_mw * eta_thermal * eta_sg_factor * flow_sg_factor * outlet_correction


def _electrical_snapshot_meta(
    *,
    power_frac: float,
    power_pct: int,
    operating_power_frac: float,
    crit_power_frac: float,
    crit_search_capped: bool,
    rho_pcm: float,
    eta_thermal: float,
    supercritical: bool,
) -> tuple[str, StatusLevel | None]:
    """
    Footer text and badge status for the electrical-power KPI.

    Operating power tracks critical power (boron/rods) until command is exceeded.
    """
    if supercritical:
        crit_label = (
            f">{crit_power_frac * 100:.0f}%"
            if crit_search_capped
            else f"{crit_power_frac * 100:.0f}%"
        )
        return (
            f"Supercritical at {power_pct}% command — critical power "
            f"{crit_label} rated (+{rho_pcm:.0f} pcm excess)",
            _criticality_status_from_rho(rho_pcm),
        )
    if operating_power_frac < power_frac * 0.98:
        return (
            f"Critical power {crit_power_frac * 100:.0f}% — limited by boron/rods "
            f"({power_pct}% commanded)",
            _criticality_status_from_rho(rho_pcm),
        )
    if abs(rho_pcm) < 50.0:
        return (
            f"At critical power ({operating_power_frac * 100:.0f}%) "
            f"× η ({eta_thermal:.0%})",
            None,
        )
    return (
        f"Critical power {operating_power_frac * 100:.0f}% × η ({eta_thermal:.0%})",
        None,
    )


def invert_rod_s_curve(rod_worth_pcm: float) -> float:
    """
    Numerically invert the cosine-integral S-curve to find rod insertion fraction. Eq I.1.1c

    W(f) = ROD_WORTH_TOTAL × [f − sin(2πf) / (2π)]
    Solves for f ∈ [0, 1] given the current rod worth [pcm].

    Args:
        rod_worth_pcm: rod reactivity contribution [pcm], ≤ 0 (negative = inserted)

    Returns:
        f: insertion fraction [0 = fully withdrawn, 1 = fully inserted]
    """
    if rod_worth_pcm >= -1e-9:
        return 0.0
    magnitude = abs(rod_worth_pcm)
    if magnitude >= ROD_WORTH_TOTAL_PCM:
        return 1.0

    def _obj(f: float) -> float:
        return ROD_WORTH_TOTAL_PCM * (f - math.sin(2.0 * math.pi * f) / (2.0 * math.pi)) - magnitude

    try:
        return brentq(_obj, 0.0, 1.0, xtol=1e-6)
    except ValueError:
        return magnitude / ROD_WORTH_TOTAL_PCM  # linear fallback


def render_transient_tab(inputs: dict[str, Any]) -> None:
    """
    Render the Transient tab — live snapshot KPIs plus auto-run 300 s kinetics charts.

    Snapshot KPIs recompute on every slider interaction via ``run_pwr()``. The 300 s
    short-scale ODE re-runs automatically when ODE-relevant sliders change (same live
    pattern as the MSR transient tab). Safety-scenario buttons still load precomputed
    solutions and take precedence until the next slider change.

    Args:
        inputs: Sidebar snapshot — keys: power_pct, rod_insertion_pct, boron_ppm, coolant_flow_pct.
    """
    if not inputs:
        st.info("Select PWR reactor and Transient view in the sidebar.")
        return

    # ── Convert sidebar inputs to run_pwr() format ──────────────────────────
    power_frac: float = inputs["power_pct"] / 100.0
    # rod_insertion_pct is the direct 0-100 % slider (rods in from top).
    # Compute rod_frac and S-curve worth from it. Eq I.1.1c
    rod_insertion_pct: float = float(inputs.get("rod_insertion_pct", 0.0))
    rod_frac: float = rod_insertion_pct / 100.0
    # W(f) = ROD_WORTH_TOTAL × [f − sin(2πf)/(2π)] ; negative → absorbers remove reactivity
    rod_worth_pcm: float = -(ROD_WORTH_TOTAL_PCM
                              * (rod_frac - math.sin(2.0 * math.pi * rod_frac) / (2.0 * math.pi)))
    boron_ppm: float = float(inputs["boron_ppm"])
    flow_frac: float = inputs["coolant_flow_pct"] / 100.0
    eta_thermal: float = float(inputs.get("eta_thermal", 0.33))

    result = run_pwr({
        "power_fraction":       power_frac,
        "control_rod_worth_pcm": rod_worth_pcm,
        "boron_ppm":            boron_ppm,
        "coolant_flow_fraction": flow_frac,
        "burnup_MWd_tU":        0.0,
        "time_since_scram_s":   None,
    })

    # k_eff and rho_pcm are derived below from the unified reactivity_components_pcm() path.
    # run_pwr() supplies thermal-hydraulics at the commanded power setpoint.
    T_fuel_avg: float = result["fuel_temp_C"]         # fuel average temp [°C]
    T_outlet: float   = result["core_outlet_temp_C"]  # coolant outlet [°C]
    delta_T: float    = result["core_delta_T_C"]       # core ΔT [°C]

    # Coolant average temperature: midpoint between inlet and outlet
    T_cool_avg: float = T_outlet - delta_T / 2.0

    # Linear heat rate at commanded power — used for temperature-stack KPIs.
    q_linear_kW_m: float = power_frac * _Q_LINEAR_RATED_KW_M

    # Cladding outer surface temperature: T_coolant + q'/(2π·r_clad_out·h_film). Eq I.1.4
    # Uses T_outlet (exit elevation) as the bounding local coolant temperature.
    # ΔT_film ≈ 15°C at full power; margin to T_sat ≈ 0°C is normal (subcooled nucleate boiling).
    T_clad: float = clad_outer_surface_temp(q_linear_kW_m, T_outlet).value

    # Xe/Sm number densities from run_pwr() equilibrium pcm values. Eq I.1.5c, I.1.6c
    # rho_Xe [pcm] = -K_XE × Xe × 1e5  →  Xe = -rho_Xe_pcm / (K_XE × 1e5)
    Xe_density: float = -result["xenon_pcm"] / (K_XE * 1e5)
    Sm_density: float = -result["samarium_pcm"] / (K_SM * 1e5)

    # Physical fuel excess reactivity — single source of truth for ALL reactivity displays.
    # Eq I.2.4: excess = RHO_EXCESS_BOC_PCM − RHO_EXCESS_SWING_PCM × (BU / BU_EOC).
    # The transient tab operates at burnup=0 (snapshot), so excess = BOC value (3200 pcm).
    # NOTE: do NOT use rho_bias from build_steady_state() here — that is a mathematical
    # trick that makes the ODE start exactly critical; as rho_excess_dk_k it absorbs all
    # feedback terms and reduces comps["total"] to rods_pcm only, hiding boron subcriticality.
    _snap_burnup_MWdtU: float = 0.0  # transient tab is always a BOC snapshot
    rho_excess_dk_k: float = (
        RHO_EXCESS_BOC_PCM - RHO_EXCESS_SWING_PCM * (_snap_burnup_MWdtU / BU_EOC)
    ) / 1e5

    # Operating power = critical power (k = 1) up to rated; rises as boron drops.
    crit_power_frac, _crit_search_capped = _find_critical_power_fraction(
        rod_worth_pcm=rod_worth_pcm,
        boron_ppm=boron_ppm,
        flow_frac=flow_frac,
        rod_frac=rod_frac,
        rho_excess_dk_k=rho_excess_dk_k,
    )
    operating_power_frac, _supercritical = _operating_power_fraction(
        power_frac, crit_power_frac,
    )

    # Reactivity budget at the commanded power setpoint — ledger, k-eff, and net-ρ KPIs.
    comps: dict[str, float] = reactivity_components_pcm(
        T_fuel_C=T_fuel_avg,
        T_mod_C=T_outlet,
        void_fraction=0.0,
        B_ppm=boron_ppm,
        rod_fraction_inserted=rod_frac,
        Xe=Xe_density,
        Sm=Sm_density,
        burnup_MWdtU=0.0,
        rho_excess_dk_k=rho_excess_dk_k,
    )

    # KPI criticality at commanded power — must match the reactivity ledger total.
    # Electrical uses sustainable (operating) power; DNBR uses critical-power thermal state.
    rho_pcm: float = float(comps["total"])
    k_eff: float = _k_eff_from_rho_pcm(rho_pcm)
    _crit_kpi_status: StatusLevel | None = _criticality_status_from_rho(rho_pcm)

    # Ledger invariant: every displayed bar must sum to the displayed net reactivity.
    _ledger_keys = (
        "fuel_temp", "mod_temp", "void", "boron", "control_rods",
        "xenon", "samarium", "burnup", "excess",
    )
    _ledger_gap = abs(sum(comps[k] for k in _ledger_keys) - comps["total"])
    if _ledger_gap > 1.0:
        st.error(
            f"⚠ Reactivity ledger consistency FAILED: "
            f"bar-chart sum differs from net reactivity by {_ledger_gap:.2f} pcm. "
            f"This is a physics-model bug — please report it."
        )

    _thermal_W_kpi: float = operating_power_frac * float(P_RATED_TH)
    T_outlet_kpi: float = _outlet_temp_from_power(_thermal_W_kpi, flow_frac)
    mwe: float = _electric_mwe(operating_power_frac, flow_frac, T_outlet_kpi, eta_thermal)

    # Fuel centerline temperature. Eq I.1.4a
    T_centerline: float | None = None
    try:
        tc_res = fuel_centerline_temp(q_linear_kW_m, T_cool_avg)
        T_centerline = tc_res.value
    except (NotImplementedError, ZeroDivisionError, Exception):
        pass

    # DNBR — W-3 at critical-power thermal state (k = 1), so margin tracks boron
    # alongside k-eff / net-ρ. When supercritical, critical power exceeds command.
    _dnbr_power_frac = crit_power_frac
    _dnbr_T_outlet = _outlet_temp_from_power(
        crit_power_frac * float(P_RATED_TH), flow_frac,
    )
    _dnbr_q_linear = crit_power_frac * _Q_LINEAR_RATED_KW_M
    if _supercritical:
        _dnbr_desc = (
            f"At {crit_power_frac * 100:.0f}% critical power — "
            f"{power_frac * 100:.0f}% commanded (+{rho_pcm:.0f} pcm)"
        )
    elif operating_power_frac < power_frac * 0.98:
        _dnbr_desc = (
            f"At {crit_power_frac * 100:.0f}% critical power "
            f"({power_frac * 100:.0f}% commanded)"
        )
    else:
        _dnbr_desc = (
            f"At {crit_power_frac * 100:.0f}% critical thermal power (W-3 approx)"
        )
    dnbr_value: float | None = None
    try:
        h_local_kJ_kg = SAT_LIQUID_ENTHALPY_KJ_KG - (CP_COOLANT / 1000.0) * (
            SAT_TEMP_PRIMARY_C - _dnbr_T_outlet
        )
        dnbr_res = dnbr(
            q_linear_kW_m=_dnbr_q_linear,
            P_psia=PRIMARY_PRESSURE_PSIA,
            G_kg_m2s=_G_RATED_KG_M2S,
            h_local_kJ_kg=h_local_kJ_kg,
            flow_frac=flow_frac,
        )
        raw = dnbr_res.value
        dnbr_value = raw if math.isfinite(raw) else None
    except (NotImplementedError, ZeroDivisionError, ValueError):
        pass

    # ─────────────────────────────────────────────────────────────────────────
    # SECTION 1 — KPI strip
    # ─────────────────────────────────────────────────────────────────────────
    render_chart_title("Operating snapshot", "kpi_strip")
    _p_expected_mwe = _electric_mwe(operating_power_frac, flow_frac, T_outlet_kpi, eta_thermal)
    _elec_desc, _elec_status = _electrical_snapshot_meta(
        power_frac=power_frac,
        power_pct=int(inputs["power_pct"]),
        operating_power_frac=operating_power_frac,
        crit_power_frac=crit_power_frac,
        crit_search_capped=_crit_search_capped,
        rho_pcm=rho_pcm,
        eta_thermal=eta_thermal,
        supercritical=_supercritical,
    )
    _elec_tripped = _elec_status == StatusLevel.TRIP
    kpi_cards = [
        make_keff_card(k_eff, status_override=_crit_kpi_status),
        make_reactivity_card(rho_pcm, status_override=_crit_kpi_status),
        KPICard(
            "Electrical power",
            mwe,
            "MWe",
            limit=_p_expected_mwe * 0.50,
            warning_threshold=_p_expected_mwe * 0.85,
            direction="higher_is_safer",
            description=_elec_desc,
            help_key="electrical_power",
            display_max=electric_power_display_max_mwe(P_RATED_TH),
            compact=False,
            show_footer=True,
            value_override="Trip" if _elec_tripped else None,
            status_override=_elec_status,
        ),
    ]
    if dnbr_value is None:
        kpi_cards.append(
            KPICard(
                "DNBR",
                2.0,
                "—",
                limit=float(DNBR_LIMIT),
                warning_threshold=1.50,
                direction="higher_is_safer",
                description="Could not compute — check power and flow",
                help_key="dnbr",
                show_margin_bar=False,
                value_override="N/A",
                status_override=StatusLevel.WARNING,
            )
        )
    else:
        kpi_cards.append(make_dnbr_card(dnbr_value, display_max=4.0, description=_dnbr_desc))

    B_crit, _crit_status = find_critical_boron(
        T_fuel_C=T_fuel_avg,
        T_mod_C=T_outlet,
        void_fraction=0.0,
        rod_fraction_inserted=rod_frac,
        Xe=Xe_density,
        Sm=Sm_density,
        burnup_MWdtU=0.0,
        rho_excess_dk_k=rho_excess_dk_k,
    )
    _rod_crit_for_k1: float | None = None
    if B_crit is None and _crit_status == "infeasible_supercritical":
        _rod_crit_for_k1, _ = find_critical_rod_fraction(
            T_fuel_C=T_fuel_avg,
            T_mod_C=T_outlet,
            void_fraction=0.0,
            B_ppm=boron_ppm,
            Xe=Xe_density,
            Sm=Sm_density,
            burnup_MWdtU=0.0,
            rho_excess_dk_k=rho_excess_dk_k,
        )
    kpi_cards.append(
        make_boron_for_k1_card(
            B_crit=B_crit,
            boron_ppm=boron_ppm,
            crit_status=_crit_status,
            rod_crit=_rod_crit_for_k1,
        )
    )

    render_kpi_grid(kpi_cards, cols_desktop=5, compact=True)

    st.divider()

    # ─────────────────────────────────────────────────────────────────────────
    # SECTION 2 — Temperature stack (60%) + Reactivity bar chart (40%)
    # ─────────────────────────────────────────────────────────────────────────
    left_col, right_col = st.columns([3, 2])

    with left_col:
        render_chart_title("Temperature stack", "temperature_stack")
        temp_cards: list[KPICard] = []
        if T_centerline is not None:
            temp_cards.append(make_fuel_temp_card(T_centerline))
        else:
            temp_cards.append(
                KPICard(
                    "Fuel Temperature (Center)",
                    T_fuel_avg,
                    "°C",
                    limit=FUEL_CENTERLINE_TEMP_LIMIT_C,
                    warning_threshold=FUEL_CENTERLINE_TEMP_LIMIT_C * 0.9,
                    direction="lower_is_safer",
                    description="Centerline unavailable — fuel average shown",
                    help_key="t_fuel_centerline",
                )
            )
        temp_cards.append(
            KPICard(
                "Fuel Average Temp",
                T_fuel_avg,
                "°C",
                limit=FUEL_MELT_TEMP_C,
                warning_threshold=FUEL_MELT_TEMP_C * 0.9,
                direction="lower_is_safer",
                description=f"{FUEL_MELT_TEMP_C:.0f} °C UO₂ melt limit",
                help_key="t_fuel_average",
            )
        )
        temp_cards.append(
            KPICard(
                "Cladding Margin",
                SAT_TEMP_PRIMARY_C - T_clad,
                "°C to T_sat",
                limit=-5.0,
                warning_threshold=0.0,
                direction="higher_is_safer",
                description=f"Cladding outer T = {T_clad:.0f} °C at core exit",
                help_key="t_cladding",
                display_min=-15.0,
                display_max=50.0,
            )
        )
        temp_cards.append(
            KPICard(
                "Coolant Outlet Temperature",
                T_outlet,
                "°C",
                limit=SAT_TEMP_PRIMARY_C,
                warning_threshold=SAT_TEMP_PRIMARY_C - 15.0,
                direction="lower_is_safer",
                description=f"Inlet {T_INLET:.0f} °C",
                help_key="t_coolant_outlet",
            )
        )
        temp_cards.append(
            KPICard(
                "Core ΔT",
                delta_T,
                "°C",
                limit=380.0,
                warning_threshold=300.0,
                direction="lower_is_safer",
                description=f"Outlet − inlet (T_out = {T_outlet:.0f} °C)",
                help_key="core_delta_t",
                display_max=420.0,
            )
        )
        render_kpi_grid(temp_cards, cols_desktop=2)

    with right_col:
        render_chart_title("Reactivity ledger", "reactivity_chart")
        _comp_labels = ["Doppler", "Mod Temp", "Boron", "Ctrl Rods", "Xenon", "Samarium", "Excess"]
        _comp_keys   = ["fuel_temp", "mod_temp", "boron", "control_rods", "xenon", "samarium", "excess"]
        _comp_values = [comps[k] for k in _comp_keys]
        _bar_colors  = [_COL_CYAN if v <= 0 else _COL_NORMAL for v in _comp_values]

        fig = go.Figure(go.Bar(
            x=_comp_values,
            y=_comp_labels,
            orientation="h",
            marker_color=_bar_colors,
            text=[f"{v:+.0f}" for v in _comp_values],
            textposition="auto",
            textfont=dict(color=COLORS["text"], size=11),
        ))
        fig.update_layout(
            xaxis_title="Reactivity (pcm)",
            xaxis=dict(
                zeroline=True,
                zerolinecolor=COLORS["border"],
                zerolinewidth=2,
            ),
            yaxis=dict(autorange="reversed"),
            margin=dict(t=28, b=40, l=10, r=10),
        )
        apply_plotly_theme(fig, height=300)
        st.plotly_chart(fig, use_container_width=True)

    st.divider()

    # ─────────────────────────────────────────────────────────────────────────
    # SECTION 3 — Reactor physics coefficients
    # ─────────────────────────────────────────────────────────────────────────
    render_chart_title("Reactivity coefficients", "coefficients_section")

    # Live α_D at current fuel temperature (state-dependent; -2.8 pcm/°C at reference state)
    alpha_D_pcm_C = float(alpha_doppler_pcm_C(T_fuel_avg))

    # MTC: finite-difference ∂ρ_mod/∂T_cool at ΔT = 1 °C
    comps_p1 = reactivity_components_pcm(
        T_fuel_C=T_fuel_avg,
        T_mod_C=T_outlet + 1.0,
        void_fraction=0.0,
        B_ppm=boron_ppm,
        rod_fraction_inserted=rod_frac,
        Xe=Xe_density,
        Sm=Sm_density,
        burnup_MWdtU=0.0,
    )
    mtc_pcm_C = comps_p1["mod_temp"] - comps["mod_temp"]

    if rod_insertion_pct < 0.01:
        rod_diff_worth = 0.0
        rod_desc = "Fully withdrawn — no incremental worth"
    else:
        rod_diff_worth = rod_worth_pcm / rod_insertion_pct
        rod_desc = "Average worth per 1% insertion at this position"

    coef_cards = [
        KPICard(
            "Doppler Feedback",
            alpha_D_pcm_C,
            "pcm/°C",
            limit=0.0,
            warning_threshold=-1.0,
            direction="lower_is_safer",
            description="Fuel temperature feedback (Eq I.1.2)",
            help_key="alpha_doppler",
            display_min=-10.0,
            display_max=2.0,
        ),
        KPICard(
            "MTC",
            mtc_pcm_C,
            "pcm/°C",
            limit=0.0,
            warning_threshold=-1.0,
            direction="lower_is_safer",
            description="Moderator temperature coefficient (Eq I.1.3)",
            help_key="mtc",
            display_min=-35.0,
            display_max=5.0,
        ),
        KPICard(
            "Rod Worth",
            abs(rod_diff_worth),
            "pcm / 1% ins",
            limit=500.0,
            warning_threshold=300.0,
            direction="lower_is_safer",
            description=rod_desc,
            help_key="rod_diff_worth",
            display_max=600.0,
        ),
    ]
    render_kpi_grid(coef_cards, cols_desktop=3)

    st.divider()

    # ─────────────────────────────────────────────────────────────────────────
    # SECTION 4a — Safety Scenarios (one-click transients)
    # ─────────────────────────────────────────────────────────────────────────
    render_chart_title("Safety scenarios", "safety_scenarios")
    _sc_cols = st.columns(5)
    for _col, (_sc_key, _sc_btn) in zip(_sc_cols, SCENARIOS.items()):
        with _col:
            st.button(
                _scenario_label(_sc_btn),
                key=f"btn_scenario_{_sc_key}",
                on_click=_apply_scenario,
                args=(_sc_key,),
                help=_sc_btn.description,
                use_container_width=True,
            )
    st.divider()

    # ─────────────────────────────────────────────────────────────────────────
    # SECTION 4 — Transient charts (auto-run on slider change, MSR-style)
    # Safety scenarios load first when queued; otherwise re-solve when ODE inputs
    # change. ~50 ms Radau solve — cheap enough to refresh live with the sliders.
    # ─────────────────────────────────────────────────────────────────────────
    # _apply_scenario() (on_click) sets "pending_scenario" before the rerun.
    # Loads pre-computed solution from cache — scenarios use fixed HFP presets.
    _pending = st.session_state.get("pending_scenario")
    if _pending:
        _sc = SCENARIOS[_pending]
        try:
            _sc_t0 = time.perf_counter()
            _sc_entry = get_cached_scenario(_pending, st.session_state)
            _sc_elapsed_ms = (time.perf_counter() - _sc_t0) * 1000.0
            _sc_meta_base = scenario_run_meta(_sc_entry, _sc)
            _sc_inputs = {
                "power_pct": st.session_state.get("power_pct", 100),
                "rod_insertion_pct": 0,
                "boron_ppm": st.session_state.get("pwr_boron_ppm", 1200),
                "coolant_flow_pct": st.session_state.get("coolant_flow_pct", 100),
            }
            st.session_state["last_transient_sol"] = _sc_entry.sol
            st.session_state["last_transient_inputs"] = _sc_inputs
            st.session_state["last_transient_ode_fp"] = _ode_input_fingerprint(_sc_inputs)
            st.session_state["last_transient_meta"] = {
                **_sc_meta_base,
                "elapsed_ms": _sc_elapsed_ms,
                "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
            }
            _set_active_scenario(_pending)
            st.session_state["pending_scenario"] = None
            _cache_note = " (cached)" if _sc_entry.from_cache else ""
            st.success(
                f"Scenario '{_scenario_label(_sc)}' loaded in {_sc_elapsed_ms:.0f} ms{_cache_note} "
                f"({_sc.duration_s:.0f} s simulation window)"
            )
        except RuntimeError as _sc_exc:
            st.error(f"Scenario load failed: {_sc_exc}")
            st.session_state["pending_scenario"] = None
    else:
        _fp = _ode_input_fingerprint(inputs)
        _need_run = (
            st.session_state.get("last_transient_sol") is None
            or st.session_state.get("last_transient_ode_fp") != _fp
        )
        if _need_run:
            try:
                with st.spinner("Running 300 s transient…"):
                    _store_slider_transient(
                        power_frac=power_frac,
                        boron_ppm=boron_ppm,
                        rod_worth_pcm=rod_worth_pcm,
                        flow_frac=flow_frac,
                        inputs=inputs,
                    )
            except RuntimeError as _exc:
                st.error(f"Integration failed: {_exc}")

    # ─────────────────────────────────────────────────────────────────────────
    # SECTIONS 5 & 6 — Time-series (left) and axial flux (right)
    # ─────────────────────────────────────────────────────────────────────────
    ts_col, flux_col = st.columns([3, 1])

    # ── Section 6 — Axial flux shape + integral S-curve ──────────────────────
    # Two-region model anchored at the rod tip (z = 0 at midplane):
    #   Unrodded (z ≤ z_tip): φ = cos(πz/H)                   — bare cosine
    #   Rodded   (z > z_tip): φ = cos(π·z_tip/H)·exp(−(z−z_tip)/λ)  — exp decay
    # φ ≥ 0 everywhere by construction. AO derived from shape, not imposed.
    # NOTE: AO = +0.000 in rod-ejection scenarios — fixed-shape point-kinetics (no spatial
    # modes). Real rod ejection drives local axial/radial peaking near the ejected rod that
    # this view does not resolve.
    _LAMBDA_ROD_M: float = 1.0   # relaxation length in rodded zone [m]
    _MIGRATION_M:  float = 0.075 # neutron migration length for Gaussian smoothing [m]
    with flux_col:
        _H = float(ACTIVE_FUEL_HEIGHT_M)
        _z = np.linspace(-_H / 2.0, _H / 2.0, 100)
        _dz = float(_z[1] - _z[0])

        # Bare unrodded cosine — exactly zero at ±H/2 (no clip needed)
        _phi_bare = np.cos(np.pi * _z / _H)

        # Rod tip position
        _f_ax = float(rod_frac)
        _z_tip = _H / 2.0 - _f_ax * _H               # rod tip [m from midplane]

        # Two-region flux:
        #   Unrodded (z ≤ z_tip): bare cosine
        #   Rodded   (z > z_tip): φ_bare(z) * exp(-Δz/λ)
        # Multiplying by φ_bare in the rodded zone ensures rods only suppress,
        # never amplify. λ = 1.0 m gives AO ~ -0.5 to -0.6 at full insertion.
        _phi_actual = np.empty(len(_z))
        _unrod_mask = _z <= _z_tip
        _rod_mask   = ~_unrod_mask
        _phi_actual[_unrod_mask] = _phi_bare[_unrod_mask]
        _phi_actual[_rod_mask] = _phi_bare[_rod_mask] * np.exp(
            -(_z[_rod_mask] - _z_tip) / _LAMBDA_ROD_M
        )

        # Gaussian smoothing with σ = M prevents flux from collapsing to zero
        # over a single node at the rod tip or core boundary (migration physics).
        from scipy.ndimage import gaussian_filter1d as _gf1d
        _phi_actual = _gf1d(_phi_actual, sigma=_MIGRATION_M / _dz, mode="nearest")
        np.clip(_phi_actual, 0.0, None, out=_phi_actual)

        # Normalize to current neutron power (1.0 if no ODE solution yet)
        _sol_ax = st.session_state.get("last_transient_sol")
        _n_frac_ax: float = float(_sol_ax.y[IDX_N, -1]) if _sol_ax is not None else 1.0
        _phi_peak_ax = max(float(_phi_actual.max()), 1e-10)
        _phi_plot = _phi_actual / _phi_peak_ax * _n_frac_ax
        _phi_ref  = _phi_bare / max(float(_phi_bare.max()), 1e-10) * _n_frac_ax

        # AO derived from shape: (P_top − P_bot) / P_total
        _top_mask = _z > 0.0
        _P_top = float(_phi_actual[_top_mask].sum())
        _P_bot = float(_phi_actual[~_top_mask].sum())
        _ao = (_P_top - _P_bot) / max(_P_top + _P_bot, 1e-12)

        fig_flux = go.Figure()

        # Amber shading for rodded zone (background only — no red flux bars)
        if _f_ax > 0.0:
            fig_flux.add_hrect(
                y0=_z_tip, y1=_H / 2.0,
                fillcolor="rgba(243,160,51,0.10)",
                layer="below", line_width=0,
                annotation_text=f"Rods {_f_ax * 100:.0f}% in",
                annotation_position="top left",
                annotation_font=dict(color="#f3a033", size=9),
            )
            fig_flux.add_hline(
                y=_z_tip, line=dict(color="#f3a033", width=1, dash="dot")
            )

        # Unrodded reference cosine (shown when rods meaningfully inserted)
        if _f_ax > 0.01:
            fig_flux.add_trace(go.Scatter(
                x=_phi_ref, y=_z, name="Unrodded reference",
                mode="lines",
                line=dict(color=_COL_MUTED, width=1, dash="dash"),
            ))

        # Actual flux — single positive hump, filled toward x = 0
        fig_flux.add_trace(go.Scatter(
            x=_phi_plot, y=_z,
            name=f"Current flux  (tilt {_ao:+.3f})",
            mode="lines",
            line=dict(color=_COL_CYAN, width=2.5),
            fill="tozerox",
            fillcolor="rgba(79,209,237,0.10)",
        ))

        # Core boundary lines
        for _y_b in (-_H / 2.0, _H / 2.0):
            fig_flux.add_hline(y=_y_b, line=dict(color=_COL_MUTED, width=1.5))

        _x_max_ax = max(_n_frac_ax * 1.18, 0.05)
        fig_flux.update_layout(
            xaxis_title="Relative neutron flux",
            xaxis=dict(range=[0.0, _x_max_ax], zeroline=True,
                       zerolinecolor=_COL_MUTED, zerolinewidth=1),
            yaxis_title="Height in core (m)",
            yaxis=dict(
                range=[-_H / 2.0 * 1.1, _H / 2.0 * 1.1],
                tickvals=[-_H / 2.0, -_H / 4.0, 0.0, _H / 4.0, _H / 2.0],
                ticktext=["Bot", "", "Mid", "", "Top"],
            ),
            margin=dict(t=28, b=28, l=48, r=8),
            legend=dict(x=0.05, y=0.12, font=dict(size=9, color=_COL_MUTED),
                        bgcolor="rgba(0,0,0,0)"),
        )
        apply_plotly_theme(fig_flux, height=370)
        render_chart_title(
            "Axial flux shape",
            "axial_flux",
            subtitle=f"Power tilt AO = {_ao:+.3f}",
        )
        st.plotly_chart(fig_flux, use_container_width=True)

        # Integral S-curve: worth vs insertion — 0% → 0 pcm; 100% → −ROD_WORTH_TOTAL_PCM
        _f_arr = np.linspace(0.0, 1.0, 101)
        _w_arr = -(float(ROD_WORTH_TOTAL_PCM)
                   * (_f_arr - np.sin(2.0 * np.pi * _f_arr) / (2.0 * np.pi)))
        fig_sc = go.Figure()
        fig_sc.add_trace(go.Scatter(
            x=_f_arr * 100.0, y=_w_arr,
            mode="lines",
            line=dict(color=_COL_CYAN, width=2),
            showlegend=False,
        ))
        # Single marker for current operating point (no vline — avoids duplicate markers)
        fig_sc.add_trace(go.Scatter(
            x=[rod_insertion_pct], y=[rod_worth_pcm],
            mode="markers",
            marker=dict(color="#3dd68c", size=10, symbol="circle"),
            showlegend=False,
            hovertemplate=(
                f"Insertion: {rod_insertion_pct:.1f} %<br>"
                f"Worth: {rod_worth_pcm:+.0f} pcm<extra></extra>"
            ),
        ))
        fig_sc.update_layout(
            xaxis_title="Rod insertion (%)",
            yaxis_title="Rod reactivity worth (pcm)",
            margin=dict(t=20, b=36, l=48, r=8),
            showlegend=False,
        )
        apply_plotly_theme(fig_sc, height=200)
        render_chart_title("Control rod worth curve", "rod_worth_curve")
        st.plotly_chart(fig_sc, use_container_width=True)

    # ── Section 5 — Time-series (renders only when ODE result is available) ─
    with ts_col:
        _sol_ts = st.session_state.get("last_transient_sol")
        _meta_ts = st.session_state.get("last_transient_meta")

        if _sol_ts is not None and _meta_ts is not None:
            _rod_dk_k_ts = _meta_ts.get("rod_worth_dk_k", 0.0)
            _rho_ext_ts_stored = _meta_ts.get("rho_ext_func")
            _rho_ext_ts = (
                _rho_ext_ts_stored
                if _rho_ext_ts_stored is not None
                else (lambda _r: lambda _t: _r)(_rod_dk_k_ts)
            )
            _rho_dict = reactivity_components(
                _sol_ts,
                rho_ext_func=_rho_ext_ts,
                rho_bias=_meta_ts["rho_bias"],
                B_ppm=_meta_ts["B_ppm"],
                boron_func=_meta_ts.get("boron_func"),
            )

            _t = _sol_ts.t
            _n_ts = _sol_ts.y[IDX_N]
            _rho_pcm = _rho_dict["total"] * 1e5
            _T_fuel_ts = _sol_ts.y[IDX_TFUEL]
            _T_cool_ts = _sol_ts.y[IDX_TCOOL]
            _rho_xe_pcm = -K_XE * _sol_ts.y[IDX_XE] * 1e5  # Eq I.1.5c in pcm

            # Add decay-heat floor to displayed power when the scenario provides it.
            # n [dimensionless] is fission power only; total thermal power also includes
            # fission-product decay heat, which asymptotes to ~2–3% post-SCRAM.
            # Without this the power plot drops to ~0 rather than the correct floor.
            _decay_heat_f_ts = _meta_ts.get("decay_heat_func")
            if _decay_heat_f_ts is not None:
                _decay_frac = np.array(
                    [_decay_heat_f_ts(float(_ti)) for _ti in _t]
                ) / P_RATED_TH
                _n_display = _n_ts + _decay_frac
            else:
                _n_display = _n_ts

            _active_sc = _active_scenario()
            _scenario_name = _scenario_label(_active_sc) if _active_sc else None
            _pwr_label = (
                "Total thermal power (fission + decay)"
                if _decay_heat_f_ts is not None
                else "Relative power"
            )

            _sim_t_end = float(_t[-1])
            _show_full = st.checkbox(
                "Show full simulation window",
                value=False,
                key="transient_show_full_window",
                help=blurb("transient_plot_window_zoom"),
            )
            _t_xmax = _sim_t_end if _show_full else min(TRANSIENT_PLOT_WINDOW_S, _sim_t_end)
            if _active_sc is not None and not _show_full:
                _evt = float(getattr(_active_sc, "t_event_s", 0.0) or 0.0)
                _t_xmax = min(_sim_t_end, max(_t_xmax, _evt + 20.0))

            _time_sub = (
                f"0–{_sim_t_end:.0f} s"
                if _show_full or _sim_t_end <= _t_xmax
                else f"0–{_t_xmax:.0f} s (of {_sim_t_end:.0f} s)"
            )
            _ts_subtitle = f"{_scenario_name} · {_time_sub}" if _scenario_name else _time_sub
            render_chart_title(
                "Transient time series",
                "transient_timeseries",
                subtitle=_ts_subtitle,
            )

            _render_transient_timeseries_panels(
                _t,
                _n_display,
                _rho_pcm,
                _T_fuel_ts,
                _T_cool_ts,
                _rho_xe_pcm,
                scenario_name=_scenario_name,
                power_label=_pwr_label,
                t_xmax=_t_xmax,
            )
            if _active_sc:
                render_chart_title(
                    "Scenario outcome",
                    "scenario_expected",
                    subtitle=_active_sc.expected,
                )
        else:
            st.info(blurb("transient_timeseries_empty"))
