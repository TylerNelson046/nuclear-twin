# ui/lifetime.py — Plant lifetime (long-scale) dashboard. No solvers here.
# All data from st.session_state["pwr_baseline"] via interpolate_baseline().
# Zero solver calls in this file.

from __future__ import annotations

import math
from typing import Any, Callable

import numpy as np
import plotly.graph_objects as go
import streamlit as st

from cache.baseline import (
    compute_pwr_baseline_at_power,
    expected_cycle_at_years,
    interpolate_baseline,
)
from config import (
    B_BOC,
    B_BOC_FIRST_CORE,
    BATCH_DISCHARGE_BU_EQUIL_MWDTU,
    BATCH_MIXING_FACTOR,
    BU_EOC,
    BU_EOC_CALIBRATED,
    COMMISSIONING_YEAR,
    CO2_DISPLACEMENT_MT_PER_TWH,
    CP_COOLANT,
    CYCLE_DAYS,
    CYCLE_TOTAL_DAYS,
    ETA_SG_INIT,
    HOURS_PER_YEAR,
    K_SM,
    K_XE,
    LF_CLOCK_LOW_START_H,
    LF_CLOCK_PEAK_START_H,
    LF_CLOCK_RAMP_DOWN_START_H,
    LF_CLOCK_RAMP_UP_START_H,
    LF_DAY_CYCLE_PTS,
    LF_DAY_HOURS,
    LF_MANOEUVRE_DAYS_PER_WEEK,
    LF_SCHEDULE_EVERYDAY,
    LF_SCHEDULE_WEEKDAY,
    LF_SETTLE_DAYS,
    MDOT_RATED,
    ODE_ATOL,
    ODE_METHOD,
    ODE_RTOL,
    OUTAGE_DAYS,
    P_RATED_ELEC,
    P_RATED_TH,
    PWR_LIFETIME_YEARS,
    RATED_FLUX,
    RHO_EXCESS_BOC_PCM,
    RHO_EXCESS_SWING_PCM,
    SECONDS_PER_DAY,
    SPECIFIC_POWER_MW_PER_TU,
    T_INLET,
)
from physics.reactivity import find_critical_boron, reactivity_components_pcm
from models.pwr.kinetics import doppler_feedback, moderator_feedback
from models.pwr.rods import rod_worth_pcm as _rod_s_curve_worth_pcm
from solvers.short_scale import ode_steady_snapshot
from models.pwr.samarium import (
    promethium_equilibrium,
    promethium_samarium_bateman,
    samarium_equilibrium,
    samarium_reactivity,
)
from models.pwr.thermal import steady_state_temps
from models.pwr.xenon import (
    iodine_equilibrium,
    xenon_equilibrium,
    xenon_iodine_bateman,
    xenon_reactivity,
)
from scipy.integrate import solve_ivp
from ui.info_blurbs import blurb, render_chart_title
from ui.kpi_card import (
    KPICard,
    StatusLevel,
    electric_power_display_max_mwe,
    make_boron_card,
    make_burnup_card,
    make_cycle_efficiency_card,
    make_informational_card,
    render_kpi_grid,
)
from ui.transient import (
    _PWR_CRIT_SEARCH_MAX,
    _electric_mwe,
    _k_eff_from_rho_pcm,
    _operating_power_fraction,
    _outlet_temp_from_power,
)
from scipy.optimize import brentq
from ui.theme import COLORS

# Steady-state reactivity band — matches transient operating snapshot (|ρ| ≤ 50 pcm).
_STEADY_STATE_RHO_PCM: float = 50.0
_OUTAGE_POWER_FRAC: float = 0.05
_CYAN   = COLORS["cyan"]
_ORANGE = COLORS["orange"]
_MUTED  = COLORS["muted"]
_GREEN  = COLORS["green"]
_DARK_CYAN = "#2a8fa6"  # darker shade for outage bars in Chart B

# ── Derived limit: fluence at which ΔDBTT = 100 °C (RG 1.99 Rev.2 inversion).
# For low-Cu base metal (Cu=0.10%, CF=24°C) this threshold is unreachable; np.inf
# means the hline is positioned outside the chart range and doesn't appear.
def _compute_fluence_embrittlement_ref() -> float:
    try:
        from models.pwr.materials import dbtt_shift
        if dbtt_shift(25.1e19) < 100.0:
            return np.inf
        lo, hi = 1e15, 25.1e19
        for _ in range(60):
            mid = 0.5 * (lo + hi)
            if dbtt_shift(mid) < 100.0:
                lo = mid
            else:
                hi = mid
        return 0.5 * (lo + hi)
    except Exception:
        return np.inf


_FLUENCE_EMBRITTLEMENT_REF: float = _compute_fluence_embrittlement_ref()

# RPV fluence regulatory display thresholds (Material Aging chart, 10 CFR 50 App. G)
_FLUENCE_SURVEILLANCE_N_CM2 = 1.0e19   # surveillance threshold [n/cm²]
_FLUENCE_SCREENING_N_CM2 = 3.0e19      # license renewal screening limit [n/cm²]

# RG 1.99 Rev.2 ΔDBTT display thresholds (Material Aging chart)
_DBTT_CONCERN_C = 40.0       # embrittlement concern threshold [°C]
_DBTT_PTS_SCREEN_C = 56.0    # potential PTS screening criterion (RT_NDT) [°C]
_DBTT_COLOR_WARN = "#f39c12"
_DBTT_COLOR_ALARM = "#e74c3c"
_DBTT_COLOR_PTS = "#8b0000"  # dark red — PTS screening hline

# ── Helpers ──────────────────────────────────────────────────────────────────

def _dbtt_zone(val: float) -> str:
    """Regulatory color zone for ΔDBTT [°C]: ok / warn / alarm."""
    if val < _DBTT_CONCERN_C:
        return "ok"
    if val < _DBTT_PTS_SCREEN_C:
        return "warn"
    return "alarm"


def _dbtt_margin_to_threshold(delta_dbtt_c: float) -> float:
    """Margin to RG 1.99 embrittlement concern threshold (40 °C) [°C]."""
    return _DBTT_CONCERN_C - delta_dbtt_c


def _format_rpv_fluence_kpi(fluence_n_cm2: float) -> str:
    """Format RPV fluence for KPI display: X.XX×10¹⁹ n/cm² (XX% of limit)."""
    f_1e19 = fluence_n_cm2 / 1.0e19
    pct_limit = 100.0 * fluence_n_cm2 / _FLUENCE_SCREENING_N_CM2
    return f"{f_1e19:.2f}×10¹⁹ n/cm² ({pct_limit:.0f}% of limit)"


def _segment_dbtt_curve(
    t: np.ndarray,
    y: np.ndarray,
) -> list[tuple[np.ndarray, np.ndarray, str]]:
    """
    Split ΔDBTT into colored line segments at 40 °C and 56 °C thresholds.

    Returns:
        list of (t_seg, y_seg, color) for Plotly Scatter traces
    """
    color_map = {
        "ok": _GREEN,
        "warn": _DBTT_COLOR_WARN,
        "alarm": _DBTT_COLOR_ALARM,
    }
    if len(t) == 0:
        return []

    result: list[tuple[np.ndarray, np.ndarray, str]] = []
    seg_t = [float(t[0])]
    seg_y = [float(y[0])]
    seg_z = _dbtt_zone(float(y[0]))

    for i in range(1, len(t)):
        t0, t1 = float(t[i - 1]), float(t[i])
        y0, y1 = float(y[i - 1]), float(y[i])
        z0, z1 = _dbtt_zone(y0), _dbtt_zone(y1)

        if z0 == z1:
            seg_t.append(t1)
            seg_y.append(y1)
            continue

        crossed: list[tuple[float, float]] = []
        for th in (_DBTT_CONCERN_C, _DBTT_PTS_SCREEN_C):
            if (y0 - th) * (y1 - th) < 0:
                tc = t0 + (th - y0) * (t1 - t0) / (y1 - y0)
                crossed.append((tc, th))
        crossed.sort(key=lambda p: p[0])

        prev_z = z0
        for tc, th in crossed:
            seg_t.append(tc)
            seg_y.append(th)
            result.append((np.array(seg_t), np.array(seg_y), color_map[prev_z]))
            seg_t = [tc]
            seg_y = [th]
            prev_z = _dbtt_zone(th + 1e-6 * (y1 - y0))
        seg_t.append(t1)
        seg_y.append(y1)
        seg_z = z1

    if seg_t:
        result.append((np.array(seg_t), np.array(seg_y), color_map[seg_z]))
    return result

def _current_cycle_cf(baseline: dict[str, Any], t_years: float, cycle: int) -> float:
    """
    Capacity factor for the current fuel cycle [%].

    Averages power_frac from the start of ``cycle`` up to ``t_years``.
    At BOL (plant_year = 0, cycle = 1) the window collapses to t = 0 and
    returns 100 % (plant just started at full power — correct behaviour).
    During an outage the value drops below 100 %.

    Args:
        baseline:  precomputed long-scale baseline dict
        t_years:   current plant age [years]
        cycle:     1-based fuel cycle number from interpolate_baseline()
    """
    t_y = np.asarray(baseline["t_years"], dtype=float)
    pf  = np.asarray(baseline["power_frac"], dtype=float)
    t_start = float(max(0.0, (cycle - 1) * CYCLE_TOTAL_DAYS / 365.25))
    t_hi    = float(np.clip(t_years, t_y[0], t_y[-1]))
    mask = (t_y >= t_start) & (t_y <= t_hi)
    if not np.any(mask):
        return float(np.interp(t_years, t_y, pf)) * 100.0
    return float(np.mean(pf[mask])) * 100.0


def _lifetime_cumulative_cf(baseline: dict[str, Any], t_years: float) -> float:
    """
    Lifetime cumulative capacity factor [%] from t = 0 to t_years.

    Defined as the unweighted mean of the completed annual CF bars, so it
    exactly equals the visual mean of the per-year bar chart.  For the
    partial first year (t_years < 1, no full-year bar complete yet) the
    function falls back to the running mean of the raw baseline data.

    Args:
        baseline: precomputed long-scale baseline dict
        t_years:  current plant age [years]
    """
    years, cf_vals, _ = _annual_cf_bars(baseline)
    completed = [cf for y, cf in zip(years, cf_vals) if float(y) <= t_years]
    if completed:
        return float(np.mean(completed))
    # Partial first year — raw running mean (no complete annual bar yet)
    t_y = np.asarray(baseline["t_years"], dtype=float)
    pf  = np.asarray(baseline["power_frac"], dtype=float)
    t_hi = float(np.clip(t_years, t_y[0], t_y[-1]))
    mask = t_y <= t_hi
    return float(np.mean(pf[mask if np.any(mask) else slice(0, 1)])) * 100.0


def _outage_start_years(n_cycles: int) -> list[float]:
    """Outage start times [years] for cycles 1..n_cycles."""
    return [
        ((c - 1) * CYCLE_TOTAL_DAYS + CYCLE_DAYS) / 365.25
        for c in range(1, n_cycles + 1)
    ]


def _annual_cf_bars(baseline: dict[str, Any]) -> tuple[list[int], list[float], list[str]]:
    """
    Compute per-year CF bars for Chart B.

    Returns (years, cf_values_pct, bar_colors) where years = [1..sim_years].
    Bars that contain a refueling outage are coloured with _DARK_CYAN.
    """
    t_y = np.asarray(baseline["t_years"], dtype=float)
    pf  = np.asarray(baseline["power_frac"], dtype=float)
    sim_years = int(np.floor(baseline.get("sim_years", PWR_LIFETIME_YEARS)))
    n_cycles  = int(baseline.get("n_cycles", 1))

    # Outage intervals: each outage spans [start, end] in years
    outage_intervals = [
        (
            ((c - 1) * CYCLE_TOTAL_DAYS + CYCLE_DAYS) / 365.25,
            c * CYCLE_TOTAL_DAYS / 365.25,
        )
        for c in range(1, n_cycles + 1)
    ]

    years, cf_vals, colors = [], [], []
    for y in range(1, sim_years + 1):
        mask = (t_y >= y - 1) & (t_y <= y)
        cf = float(np.mean(pf[mask])) * 100.0 if np.any(mask) else (
            float(np.interp(y - 0.5, t_y, pf)) * 100.0
        )
        # Outage bar if any outage overlaps this year
        is_outage = any(
            max(outs, y - 1.0) < min(oute, float(y))
            for outs, oute in outage_intervals
        )
        years.append(y)
        cf_vals.append(cf)
        colors.append(_DARK_CYAN if is_outage else _CYAN)

    return years, cf_vals, colors


def _cumulative_energy_twh(baseline: dict[str, Any], plant_year: float) -> float:
    """
    Cumulative electrical energy through plant_year [TWh].

    Integrates baseline P_elec_MW over calendar time (trapezoid rule).
    """
    t_y = np.asarray(baseline["t_years"], dtype=float)
    p_mw = np.asarray(baseline["P_elec_MW"], dtype=float)
    t_hi = float(np.clip(plant_year, t_y[0], t_y[-1]))
    mask = t_y <= t_hi
    if not np.any(mask):
        return 0.0
    t_hours = t_y[mask] * HOURS_PER_YEAR
    p_seg = p_mw[mask]
    if float(t_y[mask][-1]) < t_hi:
        p_hi = float(np.interp(t_hi, t_y, p_mw))
        t_hours = np.append(t_hours, t_hi * HOURS_PER_YEAR)
        p_seg = np.append(p_seg, p_hi)
    energy_mwh = float(np.trapezoid(p_seg, t_hours))
    return energy_mwh / 1e6


def _compute_lifetime_summary(
    baseline: dict[str, Any],
    plant_year: float,
) -> dict[str, float | int]:
    """
    Projected lifetime summary quantities for the secondary KPI row.

    Total energy and CO₂ integrate only through the selected plant year.
    Cumulative avg CF is the mean of completed annual CF bars through plant_year.
    """
    total_twh = _cumulative_energy_twh(baseline, plant_year)
    # Projected total electrical output over the full licensed life at the current
    # operating power — the reference the cumulative bar fills toward (so the card
    # reads as "progress to lifetime output", never perpetually below a fixed target).
    projected_eol_twh = _cumulative_energy_twh(baseline, float(PWR_LIFETIME_YEARS))
    cum_cf_pct = _lifetime_cumulative_cf(baseline, plant_year)

    current_sim_year = COMMISSIONING_YEAR + plant_year
    eol_year = COMMISSIONING_YEAR + int(PWR_LIFETIME_YEARS)
    remaining_years = float(eol_year) - current_sim_year

    co2_avoided_mt = total_twh * CO2_DISPLACEMENT_MT_PER_TWH

    return {
        "total_twh": total_twh,
        "projected_eol_twh": projected_eol_twh,
        "eol_year": eol_year,
        "remaining_years": remaining_years,
        "cum_cf_pct": cum_cf_pct,
        "co2_avoided_mt": co2_avoided_mt,
    }


def _render_lifetime_summary_row(
    baseline: dict[str, Any],
    plant_year: float,
    *,
    load_following: bool = False,
) -> None:
    """Secondary KPI row — projected lifetime summary."""
    summary = _compute_lifetime_summary(baseline, plant_year)
    render_chart_title("Lifetime summary", "lifetime_summary")
    summary_cards = [
        make_informational_card(
            "Lifetime energy",
            summary["total_twh"],
            "TWh",
            (
                f"Cumulative through selected year — "
                f"{100.0 * summary['total_twh'] / max(summary['projected_eol_twh'], 1e-9):.0f}% "
                f"of projected {summary['projected_eol_twh']:.0f} TWh lifetime output"
            ),
            display_max=max(summary["projected_eol_twh"], 1.0),
        ),
        KPICard(
            "Licensed life remaining",
            summary["remaining_years"],
            "yr",
            limit=0.0,
            warning_threshold=10.0,
            direction="higher_is_safer",
            description=f"Projected EOL {summary['eol_year']}",
            display_max=float(PWR_LIFETIME_YEARS),
        ),
        KPICard(
            "Cumulative avg CF",
            summary["cum_cf_pct"],
            "%",
            limit=70.0,
            warning_threshold=85.0,
            direction="higher_is_safer",
            description=(
                "Load-following average since startup (grid-curtailed by choice)"
                if load_following else
                "Average capacity factor since startup"
            ),
            display_max=100.0,
            status_override=StatusLevel.NORMAL if load_following else None,
        ),
        make_informational_card(
            "CO₂ avoided",
            summary["co2_avoided_mt"],
            "Mt",
            "Coal displacement through selected plant year",
            display_max=max(summary["co2_avoided_mt"] * 1.2, 1.0),
        ),
    ]
    render_kpi_grid(summary_cards, cols_desktop=4)


def _near_refueling_outage(plant_year: float) -> bool:
    """True if plant_year is within 0.5 years of any cycle boundary (outage end)."""
    c_prev = expected_cycle_at_years(max(0.0, plant_year - 0.5))
    c_next = expected_cycle_at_years(plant_year + 0.5)
    return c_prev != c_next


# ── Chart builders ────────────────────────────────────────────────────────────

# Refined chart tokens (data-viz pass): recessive hairline grid, subtle axis line,
# text in ink/muted tokens (never the series hue), one-hue-per-measure marks.
_FONT_FAMILY = "Inter, system-ui, sans-serif"
_GRID_COLOR  = "rgba(122, 143, 166, 0.14)"
_AXIS_COLOR  = "rgba(122, 143, 166, 0.38)"
_FILL_CYAN   = "rgba(79, 209, 237, 0.08)"
_FILL_ORANGE = "rgba(243, 160, 51, 0.08)"


def _pro_style(
    fig: go.Figure,
    *,
    height: int,
    x_title: str | None = None,
    unified_hover: bool = True,
) -> go.Figure:
    """
    Apply the refined, professional chart look shared by every lifetime chart.

    Transparent surfaces (sit flush on the panel), horizontal-only hairline grid,
    a thin axis line with outside ticks, a top horizontal legend, and a unified
    hover crosshair.  All text uses ink/muted tokens — never a series color.
    """
    fig.update_layout(
        height=height,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=_FONT_FAMILY, size=12, color=COLORS["text"]),
        margin=dict(t=54, b=48, l=66, r=26),
        hovermode="x unified" if unified_hover else "closest",
        hoverlabel=dict(
            bgcolor="rgba(12, 17, 23, 0.94)",
            bordercolor=_AXIS_COLOR,
            font=dict(family=_FONT_FAMILY, size=11, color=COLORS["text"]),
        ),
        legend=dict(
            orientation="h", x=0.0, y=1.06, xanchor="left", yanchor="bottom",
            bgcolor="rgba(0,0,0,0)", font=dict(color=COLORS["muted"], size=11),
        ),
    )
    _xaxis_kwargs = dict(
        showgrid=False, zeroline=False, showline=True,
        linecolor=_AXIS_COLOR, linewidth=1,
        ticks="outside", tickcolor=_AXIS_COLOR, ticklen=4,
        title_font=dict(size=11, color=COLORS["muted"]),
        tickfont=dict(size=10, color=COLORS["muted"]),
        showspikes=unified_hover, spikecolor=_AXIS_COLOR, spikethickness=1,
        spikemode="across", spikedash="dot",
    )
    if x_title is not None:                     # never clobber per-subplot titles
        _xaxis_kwargs["title_text"] = x_title
    fig.update_xaxes(**_xaxis_kwargs)
    fig.update_yaxes(
        showgrid=True, gridcolor=_GRID_COLOR, gridwidth=1,
        zeroline=False, showline=False,
        ticks="outside", tickcolor=_AXIS_COLOR, ticklen=4,
        title_font=dict(size=11, color=COLORS["muted"]),
        tickfont=dict(size=10, color=COLORS["muted"]),
    )
    return fig


def _shade_refueling_outages(fig: go.Figure, n_cycles: int) -> None:
    """Shade each ~30-day refueling outage as a light vertical band (story cue)."""
    for c in range(1, n_cycles + 1):
        x0 = ((c - 1) * CYCLE_TOTAL_DAYS + CYCLE_DAYS) / 365.25
        x1 = c * CYCLE_TOTAL_DAYS / 365.25
        fig.add_vrect(
            x0=x0, x1=x1,
            fillcolor="rgba(122, 143, 166, 0.12)",
            line_width=0, layer="below",
        )
    if n_cycles >= 1:
        x0 = CYCLE_DAYS / 365.25
        x1 = CYCLE_TOTAL_DAYS / 365.25
        fig.add_annotation(
            x=(x0 + x1) / 2.0, y=1.0, yref="y domain",
            text="Refueling<br>outage",
            showarrow=False,
            font=dict(size=9, color=COLORS["muted"]),
            xanchor="center", yanchor="top",
        )


def _chart_boron_lifetime(baseline: dict[str, Any]) -> go.Figure:
    """Dissolved boron letdown over plant life. Eq I.2.4."""
    t_y = np.asarray(baseline["t_years"], dtype=float)
    B_arr = np.asarray(baseline["B"], dtype=float)
    n_cycles = int(baseline.get("n_cycles", 1))

    fig = go.Figure()
    _shade_refueling_outages(fig, n_cycles)
    fig.add_trace(go.Scatter(
        x=t_y, y=B_arr, mode="lines", name="Dissolved boron",
        line=dict(color=_CYAN, width=2), line_shape="linear",
        fill="tozeroy", fillcolor=_FILL_CYAN, showlegend=False,
        hovertemplate="%{y:.0f} ppm<extra>Dissolved boron</extra>",
    ))
    op_idx = np.where(B_arr > 0.5 * float(np.nanmax(B_arr)))[0]
    if len(op_idx) > 0:
        i0 = int(op_idx[0])
        fig.add_annotation(
            x=float(t_y[i0]), y=float(B_arr[i0]),
            text="Cycle 1 — all-fresh core",
            showarrow=True, arrowhead=2, arrowsize=0.8, arrowwidth=1,
            ax=55, ay=-30,
            font=dict(size=10, color=COLORS["muted"]),
            bgcolor="rgba(12,17,23,0.65)",
        )
    _pro_style(fig, height=320, x_title="Plant age (years)")
    fig.update_yaxes(title_text="Boron (ppm)", rangemode="tozero")
    return fig


def _chart_burnup_lifetime(baseline: dict[str, Any]) -> go.Figure:
    """Per-cycle and lifetime fuel energy over plant life. Eq I.2.1 / I.3.3a."""
    t_y = np.asarray(baseline["t_years"], dtype=float)
    BU_arr = np.asarray(baseline["BU"], dtype=float)
    delta_BU_arr = np.asarray(baseline.get("delta_BU", BU_arr), dtype=float)
    n_cycles = int(baseline.get("n_cycles", 1))

    fig = go.Figure()
    _shade_refueling_outages(fig, n_cycles)
    fig.add_trace(go.Scatter(
        x=t_y, y=delta_BU_arr, mode="lines", name="This cycle (resets at reload)",
        line=dict(color=_ORANGE, width=2),
        hovertemplate="%{y:,.0f} MWd/tU<extra>This cycle</extra>",
    ))
    fig.add_trace(go.Scatter(
        x=t_y, y=BU_arr, mode="lines", name="Lifetime core average",
        line=dict(color=_ORANGE, width=1.2, dash="dot"), opacity=0.45,
        hovertemplate="%{y:,.0f} MWd/tU<extra>Lifetime core average</extra>",
    ))
    fig.add_hline(
        y=BU_EOC_CALIBRATED, line=dict(color=_MUTED, width=1, dash="dot"), opacity=0.55,
        annotation_text=f"Cycle end target · {BU_EOC_CALIBRATED / 1000:.1f} GWd/tU",
        annotation_position="top left",
        annotation_font=dict(size=9, color=COLORS["muted"]),
    )
    _pro_style(fig, height=320, x_title="Plant age (years)")
    fig.update_yaxes(title_text="Fuel energy (MWd/tU)", tickformat=",", rangemode="tozero")
    return fig


_SHUTDOWN_RAMP_DAYS = 2.0
_BOC_POISON_EFPD_MAX = 10.0
_BOC_OUTAGE_POISON_DAYS = 22.0   # refueling outage phases 1–2 at P = 0 (Eq I.3.1)


def _integrate_poison_state(
    y0: np.ndarray,
    t_end_s: float,
    phi: float,
    n_pts: int,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Integrate I/Xe/Pm/Sm Bateman chain at constant flux. Eqs I.1.5a-b, I.1.6a-b.

    Args:
        y0:      initial [I, Xe, Pm, Sm] [atoms/cm³]
        t_end_s: integration duration [s]
        phi:     constant thermal flux [n/cm²/s]
        n_pts:   output point count

    Returns:
        t_s, y (4 × n_pts)

    Raises:
        RuntimeError: if Radau integration fails
    """
    def _rhs(_t: float, y: np.ndarray) -> list[float]:
        I, Xe, Pm, Sm = float(y[0]), float(y[1]), float(y[2]), float(y[3])
        dI, dXe = xenon_iodine_bateman(I, Xe, phi)
        dPm, dSm = promethium_samarium_bateman(Pm, Sm, phi)
        return [dI, dXe, dPm, dSm]

    t_eval = np.linspace(0.0, t_end_s, n_pts)
    sol = solve_ivp(
        _rhs, (0.0, t_end_s), y0.tolist(),
        method=ODE_METHOD, rtol=ODE_RTOL, atol=ODE_ATOL,
        t_eval=t_eval, dense_output=False,
    )
    if not sol.success:
        raise RuntimeError(f"Fission-product transient ODE failed: {sol.message}")
    return sol.t, sol.y


def _simulate_boc_poison_transient(
    selected_cycle: int,
    efpd_max: float = _BOC_POISON_EFPD_MAX,
    n_pts: int = 600,
    power_frac: float = 1.0,
) -> dict[str, np.ndarray]:
    """
    Time-resolved Xe/Sm reactivity for the first ``efpd_max`` EFPD after BOC.

    Cycles 2+: pre-conditioned by a 22-day zero-flux outage from the operating-power
    equilibrium (post-refueling xenon depletion + Sm buildup).  Cycle 1 uses zero
    initial poison inventory (all-fresh core).

    Args:
        selected_cycle: 1-based fuel cycle number
        efpd_max:       integration horizon after BOC [EFPD]
        n_pts:          output resolution
        power_frac:     operating power fraction — scales the operating flux so the
                        transient reflects the Power slider (φ = power_frac·RATED_FLUX)

    Returns:
        dict with efpd [days], rho_xe_pcm, rho_sm_pcm [pcm]
    """
    phi_op = float(RATED_FLUX) * max(0.0, float(power_frac))
    if selected_cycle <= 1:
        y0 = np.zeros(4, dtype=float)
    else:
        y_eq = np.array([
            iodine_equilibrium(phi_op),
            xenon_equilibrium(phi_op),
            promethium_equilibrium(phi_op),
            samarium_equilibrium(),
        ], dtype=float)
        _, y_out = _integrate_poison_state(
            y_eq,
            _BOC_OUTAGE_POISON_DAYS * SECONDS_PER_DAY,
            phi=0.0,
            n_pts=max(120, n_pts // 4),
        )
        y0 = y_out[:, -1]

    t_s, y = _integrate_poison_state(
        y0,
        efpd_max * SECONDS_PER_DAY,
        phi=phi_op,
        n_pts=n_pts,
    )
    efpd = t_s / SECONDS_PER_DAY
    rho_xe_pcm = xenon_reactivity(y[1]) * 1e5
    rho_sm_pcm = samarium_reactivity(y[3]) * 1e5
    return {
        "efpd": efpd,
        "rho_xe_pcm": rho_xe_pcm,
        "rho_sm_pcm": rho_sm_pcm,
    }


def _xe_transient_annotation_points(
    efpd: np.ndarray,
    rho_xe_pcm: np.ndarray,
    power_frac: float = 1.0,
) -> tuple[tuple[float, float], tuple[float, float]]:
    """
    Locate annotation anchors for iodine-precursor buildup and Xe equilibrium.

    Args:
        power_frac: operating power fraction (scales the Xe-equilibrium flux target)

    Returns:
        (iodine_pit_efpd, rho), (xe_equil_efpd, rho)  [pcm]
    """
    rho_eq = float(xenon_reactivity(xenon_equilibrium(RATED_FLUX * float(power_frac))) * 1e5)
    drho = np.gradient(rho_xe_pcm, efpd)

    pre_eq = efpd <= min(_BOC_POISON_EFPD_MAX, 8.0)
    if np.any(pre_eq):
        pit_idx = int(np.argmin(drho[pre_eq]))
        pit_efpd = float(efpd[pre_eq][pit_idx])
        pit_rho = float(rho_xe_pcm[pre_eq][pit_idx])
    else:
        pit_efpd, pit_rho = float(efpd[0]), float(rho_xe_pcm[0])

    eq_hit = np.where(rho_xe_pcm <= 0.98 * rho_eq)[0]
    if len(eq_hit) > 0:
        eq_idx = int(eq_hit[0])
    else:
        eq_idx = int(np.argmin(np.abs(rho_xe_pcm - rho_eq)))
    return (pit_efpd, pit_rho), (float(efpd[eq_idx]), float(rho_xe_pcm[eq_idx]))


def _power_profile_with_shutdown_ramp(
    cal_days: np.ndarray,
    power_frac: np.ndarray,
    *,
    eoc_day: float = CYCLE_DAYS,
    ramp_days: float = _SHUTDOWN_RAMP_DAYS,
) -> tuple[np.ndarray, np.ndarray, float]:
    """
    Build power-profile series with a controlled EOC shutdown ramp (display only).

    The baseline places full-power and zero-power at the same calendar day at
    EOC, producing a vertical Plotly artifact.  Inserts 100→50→0 over ramp_days
    and shifts subsequent outage points by ramp_days.

    Args:
        cal_days:    calendar days from BOC [days]
        power_frac:  power fraction [0, 1]
        eoc_day:     end-of-cycle calendar day [days]
        ramp_days:   controlled shutdown duration before outage [days]

    Returns:
        cal_display, power_pct_display, outage_start_day
    """
    cal = np.asarray(cal_days, dtype=float)
    pf = np.asarray(power_frac, dtype=float)

    trans_idx: int | None = None
    for i in range(len(pf) - 1):
        if pf[i] >= 0.99 and pf[i + 1] < 0.01:
            trans_idx = i
            break

    if trans_idx is None:
        return cal, pf * 100.0, eoc_day

    cal_op = cal[: trans_idx + 1]
    pf_op = pf[: trans_idx + 1] * 100.0

    # 3-point ramp: 100 % (last op point) → 50 % → 0 % over ramp_days
    cal_ramp = np.array([eoc_day + ramp_days / 2.0, eoc_day + ramp_days])
    pf_ramp = np.array([50.0, 0.0])

    cal_out = cal[trans_idx + 1 :] + ramp_days
    pf_out = pf[trans_idx + 1 :] * 100.0

    cal_disp = np.concatenate([cal_op, cal_ramp, cal_out])
    pf_disp = np.concatenate([pf_op, pf_ramp, pf_out])
    return cal_disp, pf_disp, eoc_day + ramp_days


def _single_cycle_series(
    baseline: dict[str, Any],
    selected_cycle: int,
) -> dict[str, Any] | None:
    """
    Slice and precompute one fuel cycle's series for the per-chart builders.

    Returns None when the selected cycle has no baseline points.
    """
    t_y = np.asarray(baseline["t_years"], dtype=float)
    B_arr = np.asarray(baseline["B"], dtype=float)
    delta_BU_arr = np.asarray(baseline.get("delta_BU", np.zeros_like(t_y)), dtype=float)
    Xe_eq_arr = np.asarray(baseline.get("Xe_eq", np.zeros_like(t_y)), dtype=float)
    Sm_eq_arr = np.asarray(baseline.get("Sm_eq", np.zeros_like(t_y)), dtype=float)
    pf_arr = np.asarray(baseline["power_frac"], dtype=float)
    cycle_arr = np.asarray(
        baseline.get("cycle", np.ones(len(t_y), dtype=int)), dtype=int
    )

    mask = cycle_arr == selected_cycle
    if not np.any(mask):
        return None

    t_cyc = t_y[mask]
    B_cyc = B_arr[mask]
    delta_BU_cyc = delta_BU_arr[mask]
    pf_cyc = pf_arr[mask]
    Xe_eq_cyc = Xe_eq_arr[mask]
    Sm_eq_cyc = Sm_eq_arr[mask]

    cycle_op_pf = float(np.max(pf_cyc)) if pf_cyc.size else 1.0
    op_mask = pf_cyc >= 0.99 * max(cycle_op_pf, 1e-6)
    b_boc_actual = float(B_cyc[op_mask][0]) if np.any(op_mask) else (
        B_BOC_FIRST_CORE if selected_cycle == 1 else B_BOC
    )
    efpd_cyc = delta_BU_cyc / BU_EOC_CALIBRATED * float(CYCLE_DAYS)
    t_cyc_start_yr = float(t_cyc[0]) if len(t_cyc) > 0 else 0.0
    cal_days_cyc = (t_cyc - t_cyc_start_yr) * 365.25
    rho_xe_pcm = -K_XE * Xe_eq_cyc * 1e5
    rho_sm_pcm = -K_SM * Sm_eq_cyc * 1e5
    poison = _simulate_boc_poison_transient(selected_cycle, power_frac=cycle_op_pf)

    return {
        "selected_cycle": selected_cycle,
        "efpd_cyc": efpd_cyc,
        "B_cyc": B_cyc,
        "delta_BU_cyc": delta_BU_cyc,
        "pf_cyc": pf_cyc,
        "cal_days_cyc": cal_days_cyc,
        "rho_xe_pcm": rho_xe_pcm,
        "rho_sm_pcm": rho_sm_pcm,
        "b_boc_actual": b_boc_actual,
        "cycle_op_pf": cycle_op_pf,
        "poison": poison,
    }


def _chart_sc_boron(series: dict[str, Any]) -> go.Figure:
    """Single-cycle dissolved boron vs full-power days."""
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=series["efpd_cyc"], y=series["B_cyc"], mode="lines",
        line=dict(color=_CYAN, width=1.5), showlegend=False,
        hovertemplate="%{y:.0f} ppm<extra>Dissolved boron</extra>",
    ))
    fig.add_hline(y=0.0, line_dash="dot", line_color=_MUTED, opacity=0.4)
    fig.add_vline(
        x=float(CYCLE_DAYS), line_dash="dash", line_color=_MUTED, opacity=0.4,
        annotation_text="Cycle end", annotation_position="top",
        annotation_font=dict(size=8, color=_MUTED),
    )
    _pro_style(fig, height=280, x_title="Full-power days", unified_hover=False)
    fig.update_yaxes(title_text="Boron (ppm)")
    return fig


def _chart_sc_burnup(series: dict[str, Any]) -> go.Figure:
    """Single-cycle fuel energy extracted vs full-power days."""
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=series["efpd_cyc"], y=series["delta_BU_cyc"], mode="lines",
        line=dict(color=_ORANGE, width=1.5), showlegend=False,
        hovertemplate="%{y:,.0f} MWd/tU<extra>Fuel energy</extra>",
    ))
    fig.add_hline(
        y=BU_EOC_CALIBRATED, line_dash="dash", line_color=_MUTED, opacity=0.5,
        annotation_text=f"Cycle end · {BU_EOC_CALIBRATED / 1000:.1f} GWd/tU",
        annotation_position="bottom left",
        annotation_font=dict(size=8, color=_MUTED),
    )
    _pro_style(fig, height=280, x_title="Full-power days", unified_hover=False)
    fig.update_yaxes(title_text="Fuel energy (MWd/tU)")
    return fig


def _chart_sc_poisons(series: dict[str, Any]) -> go.Figure:
    """Steady xenon / samarium poison drag while online. Eqs I.1.5c, I.1.6c."""
    efpd = series["efpd_cyc"]
    pf = series["pf_cyc"]
    _eq_op = pf > 0.5
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=efpd, y=np.where(_eq_op, series["rho_xe_pcm"], np.nan), mode="lines",
        line=dict(color=_CYAN, width=2), name="Xenon poison (Xe-135)",
        connectgaps=False,
        hovertemplate="%{y:.0f} pcm<extra>Xenon poison</extra>",
    ))
    fig.add_trace(go.Scatter(
        x=efpd, y=np.where(_eq_op, series["rho_sm_pcm"], np.nan), mode="lines",
        line=dict(color=_GREEN, width=2), name="Samarium poison (Sm-149)",
        connectgaps=False,
        hovertemplate="%{y:.0f} pcm<extra>Samarium poison</extra>",
    ))
    fig.add_vline(
        x=float(CYCLE_DAYS), line_dash="dash", line_color=_MUTED, opacity=0.4,
        annotation_text="Cycle end", annotation_position="top",
        annotation_font=dict(size=8, color=_MUTED),
    )
    _pro_style(fig, height=280, x_title="Full-power days", unified_hover=False)
    fig.update_yaxes(title_text="Poison strength (pcm)")
    return fig


def _chart_sc_power(series: dict[str, Any]) -> go.Figure:
    """Plant power online / shut down vs calendar days from cycle start."""
    cal_pwr, pf_pwr_pct, outage_start_day = _power_profile_with_shutdown_ramp(
        series["cal_days_cyc"], series["pf_cyc"], eoc_day=float(CYCLE_DAYS),
    )
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=cal_pwr, y=pf_pwr_pct, mode="lines",
        line=dict(color=_ORANGE, width=1.5), showlegend=False,
        hovertemplate="%{y:.0f}%<extra>Plant power</extra>",
    ))
    fig.add_vline(
        x=outage_start_day, line_dash="dash", line_color=_MUTED, opacity=0.4,
        annotation_text="Refueling outage", annotation_position="top",
        annotation_font=dict(size=8, color=_MUTED),
    )
    _pro_style(fig, height=280, x_title="Calendar days from cycle start", unified_hover=False)
    fig.update_yaxes(title_text="Plant power (%)")
    return fig


def _chart_sc_startup_poisons(series: dict[str, Any]) -> go.Figure:
    """First 10 full-power days — xenon / samarium Bateman build-in."""
    poison = series["poison"]
    cycle_op_pf = float(series["cycle_op_pf"])
    efpd_trans = poison["efpd"]
    rho_xe_trans = poison["rho_xe_pcm"]
    rho_sm_trans = poison["rho_sm_pcm"]

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=efpd_trans, y=rho_xe_trans, mode="lines",
        line=dict(color=_CYAN, width=2.0), name="Xenon during startup",
        hovertemplate="%{y:.0f} pcm<extra>Xenon during startup</extra>",
    ))
    fig.add_trace(go.Scatter(
        x=efpd_trans, y=rho_sm_trans, mode="lines",
        line=dict(color=_GREEN, width=1.5), name="Samarium during startup",
        hovertemplate="%{y:.0f} pcm<extra>Samarium during startup</extra>",
    ))
    rho_xe_eq_pcm = float(xenon_reactivity(xenon_equilibrium(RATED_FLUX * cycle_op_pf)) * 1e5)
    rho_sm_eq_pcm = float(samarium_reactivity(samarium_equilibrium()) * 1e5)
    fig.add_hline(
        y=rho_xe_eq_pcm, line_dash="dot", line_color=_CYAN, opacity=0.45,
        annotation_text="Xenon settles here", annotation_position="bottom right",
        annotation_font=dict(size=8, color=_MUTED),
    )
    fig.add_hline(
        y=rho_sm_eq_pcm, line_dash="dot", line_color=_GREEN, opacity=0.45,
        annotation_text="Samarium settles here", annotation_position="top right",
        annotation_font=dict(size=8, color=_MUTED),
    )
    (pit_efpd, pit_rho), (eq_efpd, eq_rho) = _xe_transient_annotation_points(
        efpd_trans, rho_xe_trans, power_frac=cycle_op_pf,
    )
    fig.add_annotation(
        x=pit_efpd, y=pit_rho,
        text="Iodine pit<br>(Xe still building)",
        showarrow=True, arrowhead=2, arrowsize=0.8, arrowwidth=1,
        ax=36, ay=-40,
        font=dict(size=9, color=_ORANGE),
        bgcolor="rgba(0,0,0,0.5)",
    )
    fig.add_annotation(
        x=eq_efpd, y=eq_rho,
        text="Xenon at equilibrium",
        showarrow=True, arrowhead=2, arrowsize=0.8, arrowwidth=1,
        ax=50, ay=28,
        font=dict(size=9, color=_CYAN),
        bgcolor="rgba(0,0,0,0.5)",
    )
    _pro_style(fig, height=340, unified_hover=False)
    fig.update_xaxes(
        title_text="Full-power days from startup",
        range=[0.0, _BOC_POISON_EFPD_MAX],
    )
    fig.update_yaxes(title_text="Poison strength (pcm)")
    return fig


def _chart_capacity_factor(baseline: dict[str, Any]) -> go.Figure:
    """Chart B — yearly plant availability with outage years called out."""
    years, cf_vals, colors = _annual_cf_bars(baseline)
    mean_cf = float(np.mean(cf_vals)) if cf_vals else 0.0
    lo = max(0.0, (min(cf_vals) if cf_vals else 0.0) - 8.0)

    # Split into online vs outage years so the legend tells the story
    yrs_online = [y for y, c in zip(years, colors) if c == _CYAN]
    cf_online = [v for v, c in zip(cf_vals, colors) if c == _CYAN]
    yrs_outage = [y for y, c in zip(years, colors) if c == _DARK_CYAN]
    cf_outage = [v for v, c in zip(cf_vals, colors) if c == _DARK_CYAN]

    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=yrs_online,
        y=cf_online,
        marker=dict(color=_CYAN, cornerradius=4, line=dict(width=0)),
        width=0.74,
        name="Full operating year",
        hovertemplate="Year %{x}<br>%{y:.1f}% available<extra></extra>",
    ))
    fig.add_trace(go.Bar(
        x=yrs_outage,
        y=cf_outage,
        marker=dict(color=_DARK_CYAN, cornerradius=4, line=dict(width=0)),
        width=0.74,
        name="Year with a refueling outage",
        hovertemplate="Year %{x}<br>%{y:.1f}% available (includes outage)<extra></extra>",
    ))
    fig.add_hline(
        y=mean_cf, line=dict(color=_GREEN, width=1.5, dash="dot"), opacity=0.9,
        annotation_text=f"Lifetime average · {mean_cf:.0f}%",
        annotation_position="top left",
        annotation_font=dict(color=COLORS["muted"], size=10),
    )
    _pro_style(fig, height=440, x_title="Plant age (years)", unified_hover=False)
    fig.update_layout(bargap=0.30, barmode="overlay")
    fig.update_yaxes(title_text="Capacity factor (% of rated generation)", range=[lo, 100.0], ticksuffix="%")
    return fig


def _chart_plant_efficiency(baseline: dict[str, Any], eta_thermal: float = 0.33) -> go.Figure:
    """Plant electricity-conversion efficiency aging via η_SG. Eqs I.2.5a, I.4.2a."""
    t_y = np.asarray(baseline["t_years"], dtype=float)
    eta_sg = np.asarray(baseline["eta_SG"], dtype=float)
    eta_sg_factor = eta_sg / float(ETA_SG_INIT)
    eta_cycle_pct = float(eta_thermal) * eta_sg_factor * 100.0
    eta_bol_pct = float(eta_thermal) * 100.0
    eta_eol_pct = float(eta_cycle_pct[-1]) if len(eta_cycle_pct) else eta_bol_pct
    eta_lo = min(float(np.min(eta_cycle_pct)) if len(eta_cycle_pct) else eta_bol_pct,
                 eta_bol_pct) * 0.985
    eta_hi = max(float(np.max(eta_cycle_pct)) if len(eta_cycle_pct) else eta_bol_pct,
                 eta_bol_pct) * 1.02

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=t_y, y=eta_cycle_pct, mode="lines", name="Plant efficiency", showlegend=False,
        line=dict(color=_CYAN, width=2),
        hovertemplate="%{y:.2f}%<extra>Plant efficiency</extra>",
    ))
    fig.add_hline(
        y=eta_bol_pct, line=dict(color=COLORS["muted"], width=1, dash="dot"), opacity=0.7,
        annotation_text=f"As-new · {eta_bol_pct:.0f}%", annotation_position="top left",
        annotation_font=dict(color=COLORS["muted"], size=9),
    )
    fig.add_annotation(
        x=t_y[-1] if len(t_y) else 60.0, y=eta_bol_pct,
        xanchor="right", yanchor="top",
        text=f"Starts at {eta_bol_pct:.0f}% → ends near {eta_eol_pct:.1f}%",
        showarrow=False, font=dict(color=COLORS["muted"], size=9),
        bgcolor="rgba(12,17,23,0.72)", borderpad=3,
    )
    _pro_style(fig, height=280, x_title="Plant age (years)")
    fig.update_yaxes(title_text="Efficiency (%)", range=[eta_lo, eta_hi])
    return fig


def _chart_vessel_fluence(baseline: dict[str, Any]) -> go.Figure:
    """Reactor vessel neutron exposure. Eq I.4.1a."""
    t_y = np.asarray(baseline["t_years"], dtype=float)
    fluence = np.asarray(baseline["fluence"], dtype=float)
    fluence_ymax = max(
        float(np.max(fluence)) if len(fluence) else 0.0,
        _FLUENCE_SCREENING_N_CM2 * 1.15,
    )

    fig = go.Figure()
    fig.add_hrect(
        y0=_FLUENCE_SURVEILLANCE_N_CM2, y1=_FLUENCE_SCREENING_N_CM2,
        fillcolor="rgba(241, 196, 15, 0.08)", line_width=0, layer="below",
    )
    fig.add_trace(go.Scatter(
        x=t_y, y=fluence, mode="lines", name="Vessel exposure", showlegend=False,
        line=dict(color=_ORANGE, width=2), fill="tozeroy", fillcolor=_FILL_ORANGE,
        hovertemplate="%{y:.2e} n/cm²<extra>Vessel exposure</extra>",
    ))
    fig.add_hline(
        y=_FLUENCE_SURVEILLANCE_N_CM2, line=dict(color="#f1c40f", width=1, dash="dash"), opacity=0.7,
        annotation_text="Surveillance start · 1×10¹⁹", annotation_position="bottom left",
        annotation_font=dict(color=COLORS["muted"], size=9),
    )
    fig.add_hline(
        y=_FLUENCE_SCREENING_N_CM2, line=dict(color=_DBTT_COLOR_ALARM, width=1, dash="dash"), opacity=0.7,
        annotation_text="License screening limit · 3×10¹⁹", annotation_position="top left",
        annotation_font=dict(color=COLORS["muted"], size=9),
    )
    _pro_style(fig, height=280, x_title="Plant age (years)")
    fig.update_yaxes(
        title_text="Neutron exposure (n/cm²)",
        range=[0.0, fluence_ymax],
        exponentformat="power",
    )
    return fig


def _chart_vessel_embrittlement(baseline: dict[str, Any]) -> go.Figure:
    """Vessel steel embrittlement (ΔDBTT). Eq I.4.1b, RG 1.99 Rev.2."""
    t_y = np.asarray(baseline["t_years"], dtype=float)
    d_dbtt = np.asarray(baseline["delta_DBTT"], dtype=float)
    dbtt_ymax = max(
        float(np.max(d_dbtt)) if len(d_dbtt) else 0.0,
        _DBTT_PTS_SCREEN_C * 1.08,
    )

    fig = go.Figure()
    for seg_t, seg_y, seg_color in _segment_dbtt_curve(t_y, d_dbtt):
        fig.add_trace(go.Scatter(
            x=seg_t, y=seg_y, mode="lines", name="Embrittlement shift", showlegend=False,
            line=dict(color=seg_color, width=2),
            hovertemplate="%{y:.1f} °C<extra>Embrittlement shift</extra>",
        ))
    fig.add_hline(
        y=_DBTT_CONCERN_C, line=dict(color=_DBTT_COLOR_WARN, width=1, dash="dash"), opacity=0.7,
        annotation_text="Watch threshold · 40°C", annotation_position="bottom left",
        annotation_font=dict(color=COLORS["muted"], size=9),
    )
    fig.add_hline(
        y=_DBTT_PTS_SCREEN_C, line=dict(color=_DBTT_COLOR_ALARM, width=1, dash="dash"), opacity=0.7,
        annotation_text="PTS screen · 56°C", annotation_position="top left",
        annotation_font=dict(color=COLORS["muted"], size=9),
    )
    _pro_style(fig, height=280, x_title="Plant age (years)")
    fig.update_yaxes(title_text="Toughness shift (°C)", range=[0.0, dbtt_ymax])
    return fig


# ── Load-following day-cycle charts (Eq LF.1) ─────────────────────────────────

def _lf_phase_hours() -> tuple[float, float, float, float]:
    """Clock-hour boundaries: (ramp-up start, peak start, ramp-down start, low start)."""
    return (
        float(LF_CLOCK_RAMP_UP_START_H),
        float(LF_CLOCK_PEAK_START_H),
        float(LF_CLOCK_RAMP_DOWN_START_H),
        float(LF_CLOCK_LOW_START_H),
    )


def _lf_shade_low_window(fig: go.Figure) -> None:
    """Shade the night-time low-power window (wraps midnight: 00:00-05:00 and 23:00-24:00)."""
    up0, _, _, lo0 = _lf_phase_hours()
    for x0, x1 in ((0.0, up0), (lo0, float(LF_DAY_HOURS))):
        fig.add_vrect(
            x0=x0, x1=x1,
            fillcolor="rgba(122, 143, 166, 0.12)", line_width=0, layer="below",
        )
    fig.add_annotation(
        x=up0 / 2.0, y=1.0, yref="y domain",
        text="Night low", showarrow=False,
        font=dict(size=9, color=COLORS["muted"]),
        xanchor="center", yanchor="top",
    )


def _lf_clock_xaxis(fig: go.Figure) -> None:
    """Label the day-cycle x-axis as a 24 h clock (00:00 … 24:00)."""
    fig.update_xaxes(
        range=[0.0, float(LF_DAY_HOURS)],
        tickmode="array",
        tickvals=[0, 3, 6, 9, 12, 15, 18, 21, 24],
        ticktext=["00:00", "03:00", "06:00", "09:00", "12:00",
                  "15:00", "18:00", "21:00", "24:00"],
    )


def _chart_lf_power(sim: dict[str, Any]) -> go.Figure:
    """Daily power the unit dispatches to the grid — the 12-3-6-3 clock manoeuvre."""
    t_h = np.asarray(sim["t_h"], dtype=float)
    fig = go.Figure()
    _lf_shade_low_window(fig)
    fig.add_trace(go.Scatter(
        x=t_h, y=sim["power_pct"], mode="lines", name="Reactor power (follows grid demand)",
        line=dict(color=_ORANGE, width=2.2), fill="tozeroy", fillcolor=_FILL_ORANGE,
        showlegend=False,
        hovertemplate="%{y:.0f}% rated<extra>Reactor power</extra>",
    ))
    fig.add_hline(
        y=float(sim["daily_avg_pct"]), line=dict(color=_GREEN, width=1.3, dash="dot"),
        opacity=0.9, annotation_text=f"Daily average · {sim['daily_avg_pct']:.0f}%",
        annotation_position="bottom right",
        annotation_font=dict(color=COLORS["muted"], size=10),
    )
    fig.add_hline(
        y=100.0, line=dict(color=_MUTED, width=1, dash="dot"), opacity=0.5,
        annotation_text="Rated", annotation_position="top right",
        annotation_font=dict(color=COLORS["muted"], size=9),
    )
    _pro_style(fig, height=320, x_title="Time of day")
    fig.update_yaxes(title_text="Power (% rated)", range=[0.0, 108.0], ticksuffix="%")
    _lf_clock_xaxis(fig)
    return fig


def _chart_lf_xenon(sim: dict[str, Any]) -> go.Figure:
    """Xenon-135 reactivity see-saw driven by the power manoeuvre. Eq I.1.5c."""
    t_h = np.asarray(sim["t_h"], dtype=float)
    rho_xe = np.asarray(sim["rho_xe_pcm"], dtype=float)
    peak_i = int(np.argmin(rho_xe))   # most-negative → xenon peak
    pit_i = int(np.argmax(rho_xe))    # least-negative → burn-out pit

    fig = go.Figure()
    _lf_shade_low_window(fig)
    fig.add_trace(go.Scatter(
        x=t_h, y=rho_xe, mode="lines", name="Xenon reactivity",
        line=dict(color=_CYAN, width=2), showlegend=False,
        hovertemplate="%{y:.0f} pcm<extra>Xenon reactivity</extra>",
    ))
    fig.add_annotation(
        x=float(t_h[peak_i]), y=float(rho_xe[peak_i]),
        text="Xenon peak<br>(builds overnight)",
        showarrow=True, arrowhead=2, arrowsize=0.8, arrowwidth=1, ax=30, ay=28,
        font=dict(size=9, color=_CYAN), bgcolor="rgba(12,17,23,0.6)",
    )
    fig.add_annotation(
        x=float(t_h[pit_i]), y=float(rho_xe[pit_i]),
        text="Burn-out pit<br>(midday, flux up)",
        showarrow=True, arrowhead=2, arrowsize=0.8, arrowwidth=1, ax=-20, ay=-28,
        font=dict(size=9, color=_ORANGE), bgcolor="rgba(12,17,23,0.6)",
    )
    _pro_style(fig, height=300, x_title="Time of day", unified_hover=False)
    fig.update_yaxes(title_text="Xenon reactivity (pcm)")
    _lf_clock_xaxis(fig)
    return fig


def _chart_lf_reactivity(sim: dict[str, Any]) -> go.Figure:
    """Operator reactivity inserted (control rods + soluble boron) to hold the manoeuvre."""
    t_h = np.asarray(sim["t_h"], dtype=float)
    rho_ext = np.asarray(sim["rho_ext_pcm"], dtype=float)
    fig = go.Figure()
    _lf_shade_low_window(fig)
    fig.add_hline(y=0.0, line=dict(color=_MUTED, width=1, dash="dot"), opacity=0.5)
    fig.add_trace(go.Scatter(
        x=t_h, y=rho_ext, mode="lines", name="Operator reactivity (rods + boron)",
        line=dict(color=_GREEN, width=2), showlegend=False,
        hovertemplate="%{y:+.0f} pcm<extra>Rods + boron</extra>",
    ))
    fig.add_annotation(
        x=0.02, y=1.0, xref="x domain", yref="y domain",
        text="↑ add reactivity (dilute boron / withdraw rods)",
        showarrow=False, xanchor="left", yanchor="top",
        font=dict(size=9, color=COLORS["muted"]),
    )
    fig.add_annotation(
        x=0.02, y=0.0, xref="x domain", yref="y domain",
        text="↓ remove reactivity (borate / insert rods)",
        showarrow=False, xanchor="left", yanchor="bottom",
        font=dict(size=9, color=COLORS["muted"]),
    )
    _pro_style(fig, height=300, x_title="Time of day", unified_hover=False)
    fig.update_yaxes(title_text="External reactivity (pcm)")
    _lf_clock_xaxis(fig)
    return fig


def _chart_lf_temps(sim: dict[str, Any]) -> go.Figure:
    """Fuel and coolant temperature cycling over the manoeuvre (component fatigue cue)."""
    t_h = np.asarray(sim["t_h"], dtype=float)
    fig = go.Figure()
    _lf_shade_low_window(fig)
    fig.add_trace(go.Scatter(
        x=t_h, y=sim["T_fuel_C"], mode="lines", name="Fuel (avg)",
        line=dict(color=_ORANGE, width=2),
        hovertemplate="%{y:.0f} °C<extra>Fuel</extra>",
    ))
    fig.add_trace(go.Scatter(
        x=t_h, y=sim["T_cool_C"], mode="lines", name="Coolant (outlet)",
        line=dict(color=_CYAN, width=2), yaxis="y2",
        hovertemplate="%{y:.1f} °C<extra>Coolant</extra>",
    ))
    _pro_style(fig, height=280, x_title="Time of day")
    fig.update_yaxes(title_text="Fuel temperature (°C)")
    fig.update_layout(
        yaxis2=dict(
            title=dict(text="Coolant temperature (°C)", font=dict(size=11, color=COLORS["muted"])),
            overlaying="y", side="right", showgrid=False,
            tickfont=dict(size=10, color=COLORS["muted"]),
        ),
    )
    _lf_clock_xaxis(fig)
    return fig


def _render_lf_day_view(sim: dict[str, Any], eta_actual: float) -> None:
    """KPI strip + charts + narrative for the load-following day-cycle detail."""
    foregone_mwh_e = float(sim["foregone_mwh_th"]) * float(eta_actual)
    day_cards = [
        make_informational_card(
            "Daily average power", float(sim["daily_avg_pct"]), "% rated",
            f"Swings {sim['p_low_pct']:.0f}%→{sim['p_high_pct']:.0f}% over the day",
            display_max=100.0, help_key="lf_daily_avg",
        ),
        make_informational_card(
            "Energy vs baseload", float(sim["energy_vs_baseload_pct"]), "%",
            "Day's generation as a share of flat full-power output",
            display_max=100.0, help_key="lf_energy_vs_baseload",
        ),
        make_informational_card(
            "Generation foregone", foregone_mwh_e, "MWhₑ/day",
            "Electricity not produced by manoeuvring (vs baseload)",
            display_max=max(foregone_mwh_e * 1.25, 1.0), help_key="lf_foregone",
        ),
        KPICard(
            "Minimum power", float(sim["min_power_pct"]), "% rated",
            # Routine load following down to ~20-50 % stays green; only an unusually
            # deep dip (< ~15 %, where xenon stability/efficiency degrade) flags.
            limit=8.0, warning_threshold=15.0, direction="higher_is_safer",
            description="Lowest power reached on the night plateau",
            display_max=100.0, help_key="lf_min_power",
        ),
        make_informational_card(
            "Peak xenon swing", float(sim["xe_swing_pcm"]), "pcm",
            "Xenon-135 reactivity span over the manoeuvre (Eq I.1.5c)",
            display_max=max(float(sim["xe_swing_pcm"]) * 1.25, 1.0), help_key="lf_xe_swing",
        ),
        make_informational_card(
            "Reactivity to manage", float(sim["rho_ext_range_pcm"]), "pcm",
            "Rod + boron reactivity range operators trim (Eq LF.1)",
            display_max=max(float(sim["rho_ext_range_pcm"]) * 1.25, 1.0),
            help_key="lf_rho_ext_range",
        ),
    ]
    render_kpi_grid(day_cards, cols_desktop=6)

    render_chart_title(
        "Following the grid — the daily power manoeuvre", "lf_power",
    )
    st.plotly_chart(_chart_lf_power(sim), use_container_width=True)

    c1, c2 = st.columns(2)
    with c1:
        render_chart_title("Xenon-135 sees-saws with power", "lf_xenon")
        st.plotly_chart(_chart_lf_xenon(sim), use_container_width=True)
    with c2:
        render_chart_title("Reactivity operators must trim", "lf_reactivity")
        st.plotly_chart(_chart_lf_reactivity(sim), use_container_width=True)

    render_chart_title("Core temperatures cycle each day", "lf_temps")
    st.plotly_chart(_chart_lf_temps(sim), use_container_width=True)

    st.caption(
        "Why this matters: the long-scale lifetime view above averages each day to a "
        "single power point, so it **cannot show the daily xenon transient**. The unit "
        "holds full power **08:00–20:00**, ramps down **20:00–23:00**, sits at the low "
        "overnight (**23:00–05:00**), then ramps back up **05:00–08:00**. Overnight, "
        "Xe-135 builds up (I-135 keeps decaying while burn-out falls); the morning ramp "
        "burns it out (the midday pit) before it rebuilds. Per SPEC Eq LF.1, swings "
        "**> 10 % rated** are managed with **soluble boron + control rods**, while smaller "
        "trims use **rods only**. This nightly reactivity juggling — and the fuel/coolant "
        "thermal cycling — is the real operational cost of load following that baseload "
        "running avoids. (Shown: the settled periodic day.)"
    )


# ── Operating-point stability (shared sliders with Transient tab) ─────────────

def _recommended_boron_ppm(
    snap: dict[str, Any],
    *,
    power_pct: float = 100.0,
    rod_insertion_pct: float = 0.0,
    coolant_flow_pct: float = 100.0,
) -> int | None:
    """
    Critical boron for k = 1 at the snapshot cycle-burnup and slider rod/flow settings.

    Uses ΔBU (burnup since the last refueling reset), not absolute accumulated
    burnup — the batch-reloaded core's excess reactivity and boron letdown both
    reset each cycle.  Used to auto-sync the boron slider when the plant year changes.
    """
    delta_bu = float(snap.get("delta_BU", snap["BU"]))
    power_frac = max(0.01, float(power_pct) / 100.0)
    flow_frac = float(coolant_flow_pct) / 100.0
    rod_frac = float(rod_insertion_pct) / 100.0
    rho_excess = _rho_excess_dk_k(delta_bu)

    # Temps / Xe / Sm from the ODE twin; burnup excess via display reactivity helper.
    ode = ode_steady_snapshot(
        power_frac,
        B_ppm=float(snap["B"]),
        mdot_kg_s=flow_frac * MDOT_RATED,
        rod_fraction=rod_frac,
        force_critical=False,
    )
    b_crit, status = find_critical_boron(
        T_fuel_C=ode.T_fuel_C,
        T_mod_C=ode.T_cool_C,
        void_fraction=0.0,
        rod_fraction_inserted=rod_frac,
        Xe=ode.Xe,
        Sm=ode.Sm,
        burnup_MWdtU=delta_bu,
        rho_excess_dk_k=rho_excess,
    )
    if status != "ok" or b_crit is None:
        return None
    return int(round(float(b_crit)))


def recommended_operating_boron(
    baseline: dict[str, Any],
    plant_year: float,
    *,
    power_pct: float = 100.0,
    rod_insertion_pct: float = 0.0,
    coolant_flow_pct: float = 100.0,
) -> int | None:
    """
    Critical boron for the Lifetime operating point at a plant year.

    Uses the *sustained-power* projection burnup (same re-run the Lifetime tab and
    its steady-state gate use), so the value app.py auto-syncs the boron slider to
    actually satisfies the |ρ| ≤ 50 pcm gate — including at reduced power, where the
    burnup (and therefore critical boron) differs from the 100 %-power baseline.
    """
    # The operating boron IS the baseline's soluble-boron letdown at this plant year
    # and sustained power (rods withdrawn) — the value that holds k = 1 by construction
    # (Eq I.2.4).  Returning it directly keeps the sidebar read-out, the Boron KPI, and
    # the fuel-cycle chart on the exact same curve, and it is always physical.
    run = _operating_long_run(baseline, float(power_pct) / 100.0)
    snap = interpolate_baseline(run, plant_year)
    return int(round(float(snap.get("B", 0.0))))


def _rod_worth_pcm(rod_insertion_pct: float) -> float:
    """S-curve control-rod worth from insertion fraction. Eq I.1.1c"""
    return _rod_s_curve_worth_pcm(float(rod_insertion_pct) / 100.0)


def _lifetime_net_rho_pcm(
    power_frac: float,
    *,
    boron_ppm: float,
    flow_frac: float,
    rod_frac: float,
    burnup_MWdtU: float,
    rho_excess_dk_k: float,
) -> float:
    """
    Lifetime-tab net ρ [pcm] at trial power — ODE temps/poisons + burnup excess display.

    Burnup excess is not in the short-scale ODE state; ``reactivity_components_pcm``
    (display layer) supplies the cycle ΔBU term until Phase 3 removes lifetime.
    """
    pf = max(0.0, float(power_frac))
    ode = ode_steady_snapshot(
        pf,
        B_ppm=float(boron_ppm),
        mdot_kg_s=float(flow_frac) * MDOT_RATED,
        rod_fraction=float(rod_frac),
        force_critical=False,
    )
    comps = reactivity_components_pcm(
        T_fuel_C=ode.T_fuel_C,
        T_mod_C=ode.T_cool_C,
        void_fraction=0.0,
        B_ppm=float(boron_ppm),
        rod_fraction_inserted=float(rod_frac),
        Xe=ode.Xe,
        Sm=ode.Sm,
        burnup_MWdtU=float(burnup_MWdtU),
        rho_excess_dk_k=float(rho_excess_dk_k),
    )
    return float(comps["total"])


def _lifetime_critical_power_fraction(
    *,
    boron_ppm: float,
    flow_frac: float,
    rod_frac: float,
    burnup_MWdtU: float,
    rho_excess_dk_k: float,
) -> tuple[float, bool]:
    """Critical thermal power fraction for the lifetime tab (burnup-aware)."""

    def _residual(p: float) -> float:
        return _lifetime_net_rho_pcm(
            p,
            boron_ppm=boron_ppm,
            flow_frac=flow_frac,
            rod_frac=rod_frac,
            burnup_MWdtU=burnup_MWdtU,
            rho_excess_dk_k=rho_excess_dk_k,
        )

    if _residual(0.0) <= 0.0:
        return 0.0, False
    if _residual(1.0) <= 0.0:
        return float(brentq(_residual, 0.0, 1.0, xtol=1e-4)), False
    if _residual(_PWR_CRIT_SEARCH_MAX) <= 0.0:
        return float(brentq(_residual, 1.0, _PWR_CRIT_SEARCH_MAX, xtol=1e-4)), False
    return float(_PWR_CRIT_SEARCH_MAX), True


def _rho_excess_dk_k(delta_bu_mwd_tu: float) -> float:
    """
    Core excess reactivity at cycle burnup ΔBU. Eq I.2.4 (per-cycle, resets each reload).

    A batch-refueled core reloads 1/3 fresh fuel every outage, so its excess
    reactivity is a function of burnup *since the last refueling* (ΔBU) — it swings
    from RHO_EXCESS_BOC_PCM at BOC down to (BOC − SWING) at EOC and resets at the
    next reload, exactly like the soluble-boron letdown (both use BU_EOC_CALIBRATED,
    the per-cycle EOC).  ΔBU = 0 reproduces the Transient tab's BOC excess.  Using
    absolute accumulated burnup here (which climbs toward the 3-cycle discharge
    limit) would wrongly drive the core ever-more subcritical over plant life.
    """
    return (
        RHO_EXCESS_BOC_PCM
        - RHO_EXCESS_SWING_PCM * (delta_bu_mwd_tu / float(BU_EOC_CALIBRATED))
    ) / 1e5


# ── Load-following daily manoeuvre (Eq LF.1) ──────────────────────────────────
# Reference 12-3-6-3 cycle: the unit tracks a daily grid-demand profile that swings
# between a daytime peak (the Power slider) and a night-time low.  The lifetime
# aggregates age the plant at the *weekly-average* power; the day-cycle detail view
# resolves the within-day xenon see-saw the long-scale view cannot show.


def lf_daily_average_frac(p_high: float, p_low: float) -> float:
    """
    Energy-average power fraction over one 12-3-6-3 manoeuvre day.

    Segments (fractions of rated): 12 h at p_high, two 3 h linear ramps between
    p_high and p_low (each averaging (p_high+p_low)/2), and 6 h at p_low, so the
    daily mean is (5·p_high + 3·p_low)/8.  Reference: EUR/IAEA 12-3-6-3 cycle.

    Args:
        p_high: daytime peak power fraction [0, 1]
        p_low:  night-time low power fraction [0, 1]
    Returns:
        daily energy-average power fraction [0, 1]
    """
    return (5.0 * float(p_high) + 3.0 * float(p_low)) / 8.0


def lf_weekly_average_frac(p_high: float, p_low: float, schedule: str) -> float:
    """
    Weekly-average power fraction under a load-following schedule.

    ``schedule`` manoeuvre days follow the 12-3-6-3 cycle; the remaining days run
    flat baseload at ``p_high``.  This is the sustained-equivalent power fed to the
    long-scale life projection so burnup, fluence, energy, and capacity factor all
    reflect load following on a fixed refuelling calendar.

    Args:
        p_high:   daytime peak power fraction [0, 1]
        p_low:    night-time low power fraction [0, 1]
        schedule: LF_SCHEDULE_WEEKDAY or LF_SCHEDULE_EVERYDAY
    Returns:
        weekly energy-average power fraction [0, 1]
    """
    days = int(LF_MANOEUVRE_DAYS_PER_WEEK.get(schedule, 7))
    daily = lf_daily_average_frac(p_high, p_low)
    return (days * daily + (7 - days) * float(p_high)) / 7.0


def lf_effective_power_pct(
    power_pct: float,
    lf_low_pct: float,
    schedule: str,
    load_following: bool,
) -> float:
    """
    Sustained-equivalent power [% rated] driving the life projection.

    Returns the weekly-average power when load following is on, else the flat
    commanded power.  Single source used by both the sidebar (boron read-out) and
    the Lifetime tab (long-scale re-run) so they stay on the same operating point.
    """
    if not load_following:
        return float(power_pct)
    return 100.0 * lf_weekly_average_frac(
        float(power_pct) / 100.0, float(lf_low_pct) / 100.0, schedule,
    )


def _lf_day_setpoint_func(p_high: float, p_low: float) -> Callable[[float], float]:
    """
    Clock-anchored 12-3-6-3 power setpoint P_set(t) [fraction of rated], t in seconds.

    Periodic with a 24 h period (t is seconds from midnight, wrapped):
        00:00-05:00  night low         (continues from the previous evening)
        05:00-08:00  morning ramp up
        08:00-20:00  daytime peak
        20:00-23:00  evening ramp down
        23:00-24:00  night low
    """
    up0 = float(LF_CLOCK_RAMP_UP_START_H)
    pk0 = float(LF_CLOCK_PEAK_START_H)
    dn0 = float(LF_CLOCK_RAMP_DOWN_START_H)
    lo0 = float(LF_CLOCK_LOW_START_H)

    def _setpoint(t: float) -> float:
        h = (t / 3600.0) % 24.0
        if h < up0:                                          # 00:00-05:00 night low
            return p_low
        if h < pk0:                                          # 05:00-08:00 ramp up
            return p_low + (p_high - p_low) * (h - up0) / (pk0 - up0)
        if h < dn0:                                          # 08:00-20:00 peak
            return p_high
        if h < lo0:                                          # 20:00-23:00 ramp down
            return p_high + (p_low - p_high) * (h - dn0) / (lo0 - dn0)
        return p_low                                         # 23:00-24:00 night low

    return _setpoint


def _lf_day_kpis(sim: dict[str, Any]) -> dict[str, float]:
    """Scalar KPIs for one load-following day: energy, xenon swing, reactivity range."""
    t_h = np.asarray(sim["t_h"], dtype=float)
    n = np.asarray(sim["power_pct"], dtype=float) / 100.0
    hours = float(t_h[-1] - t_h[0])
    energy_frac_h = float(np.trapezoid(n, t_h))              # ∫ power dt  [fraction·h]
    avg_frac = energy_frac_h / hours if hours > 0 else float(np.mean(n))
    p_rated_mw_th = float(P_RATED_TH) / 1e6
    daily_energy_mwh_th = energy_frac_h * p_rated_mw_th
    baseload_energy_mwh_th = hours * p_rated_mw_th
    rho_xe = np.asarray(sim["rho_xe_pcm"], dtype=float)
    rho_ext = np.asarray(sim["rho_ext_pcm"], dtype=float)
    return {
        "daily_avg_pct": avg_frac * 100.0,
        "daily_energy_mwh_th": daily_energy_mwh_th,
        "baseload_energy_mwh_th": baseload_energy_mwh_th,
        "energy_vs_baseload_pct": 100.0 * daily_energy_mwh_th / max(baseload_energy_mwh_th, 1e-9),
        "foregone_mwh_th": baseload_energy_mwh_th - daily_energy_mwh_th,
        "xe_swing_pcm": float(np.max(rho_xe) - np.min(rho_xe)),
        "rho_ext_range_pcm": float(np.max(rho_ext) - np.min(rho_ext)),
        "min_power_pct": float(np.min(n) * 100.0),
    }


def _integrate_lf_poisons(
    setpoint: Callable[[float], float],
    p_high: float,
    t_end_s: float,
    t_eval: np.ndarray,
) -> Any:
    """
    Integrate the I/Xe/Pm/Sm Bateman chain at the prescribed load-follow flux.

    Flux tracks the dispatched power φ(t) = setpoint(t)·RATED_FLUX; starts from the
    daytime-peak equilibrium so a few repeating days settle the daily xenon
    oscillation.  Eqs I.1.5a-b, I.1.6a-b.
    """
    phi_high = float(RATED_FLUX) * p_high
    y0 = [
        iodine_equilibrium(phi_high),
        xenon_equilibrium(phi_high),
        promethium_equilibrium(phi_high),
        samarium_equilibrium(),
    ]

    def _rhs(t: float, y: np.ndarray) -> list[float]:
        phi = float(RATED_FLUX) * float(setpoint(t))
        dI, dXe = xenon_iodine_bateman(float(y[0]), float(y[1]), phi)
        dPm, dSm = promethium_samarium_bateman(float(y[2]), float(y[3]), phi)
        return [dI, dXe, dPm, dSm]

    sol = solve_ivp(
        _rhs, (0.0, t_end_s), y0,
        method=ODE_METHOD, rtol=ODE_RTOL, atol=ODE_ATOL, t_eval=t_eval,
    )
    if not sol.success:
        raise RuntimeError(f"Load-follow poison ODE failed: {sol.message}")
    return sol


def simulate_lf_day(
    p_high_pct: float,
    p_low_pct: float,
    flow_frac: float = 1.0,
) -> dict[str, Any]:
    """
    Build the settled 24 h clock-anchored load-following day.

    Models how a PWR actually manoeuvres: operators dispatch power to the grid
    demand — the clock-anchored 12-3-6-3 profile (08:00-20:00 peak, 20:00-23:00
    down, 23:00-05:00 low, 05:00-08:00 up) — and hold the reactor critical at each
    power with control rods + soluble boron.  Power therefore tracks the demand,
    while the physics to watch plays out underneath:

      • Xenon-135 from the full Xe/I Bateman equations at the prescribed flux
        φ(t) = P(t)·RATED_FLUX (Eqs I.1.5), integrated over ``LF_SETTLE_DAYS``
        repeating days so the shown day is the periodic daily oscillation.
      • Fuel / coolant temperatures quasi-statically from the dispatched power
        (Eqs I.1.4; the thermal time constant is seconds, negligible vs hours).
      • The external reactivity operators must trim (rods + boron) to stay critical
        as the power defect (Doppler + moderator, Eq LF.2) and xenon move — plotted
        relative to steady daytime-peak operation, so it reads zero at full power.

    Args:
        p_high_pct: daytime peak power [% rated]
        p_low_pct:  night-time low power [% rated]
        flow_frac:  coolant flow fraction [0, 1]
    Returns:
        dict of numpy arrays for the settled day (t_h in clock hours 0-24, power_pct,
        setpoint_pct, rho_xe_pcm, rho_ext_pcm, T_fuel_C, T_cool_C) plus scalar KPIs
        from _lf_day_kpis and the inputs.
    """
    p_high = max(0.05, float(p_high_pct) / 100.0)
    p_low = max(0.05, min(p_high, float(p_low_pct) / 100.0))
    flow = max(0.05, float(flow_frac))
    mdot = flow * float(MDOT_RATED)
    setpoint = _lf_day_setpoint_func(p_high, p_low)

    n_days = max(1, int(LF_SETTLE_DAYS))
    pts_per_day = int(LF_DAY_CYCLE_PTS) - 1           # 1440 intervals per day
    t_end = n_days * float(LF_DAY_HOURS) * 3600.0
    t_eval = np.linspace(0.0, t_end, n_days * pts_per_day + 1)

    sol = _integrate_lf_poisons(setpoint, p_high, t_end, t_eval)

    # Keep only the last (settled, periodic) day, remapped to clock hours 0-24.
    sl = slice((n_days - 1) * pts_per_day, None)
    t_s = np.asarray(sol.t[sl], dtype=float)
    t_clock_h = (t_s - t_s[0]) / 3600.0
    n = np.array([setpoint(float(t)) for t in t_s], dtype=float)   # dispatched power = demand
    Xe = np.asarray(sol.y[1][sl], dtype=float)
    Sm = np.asarray(sol.y[3][sl], dtype=float)

    # Quasi-static temperatures at the dispatched power (Eqs I.1.4a-b).
    P_th = float(P_RATED_TH) * n
    temps = np.array([steady_state_temps(float(p), mdot) for p in P_th], dtype=float)
    T_fuel = temps[:, 0]
    T_cool = temps[:, 1]

    rho_xe = xenon_reactivity(Xe) * 1e5

    # External reactivity operators must supply (rods + boron) to hold criticality,
    # referenced to steady daytime-peak operation so it reads 0 at full power.  The
    # operator offsets every change in the feedbacks and xenon: ρ_ext = −Δ(ρ_D+ρ_mod+ρ_Xe).
    T_fuel_ref, T_cool_ref = steady_state_temps(float(P_RATED_TH) * p_high, mdot)
    rho_D = np.array([doppler_feedback(float(tf)) for tf in T_fuel], dtype=float)
    rho_mod = np.array([moderator_feedback(float(tc)) for tc in T_cool], dtype=float)
    rho_xe_dk = xenon_reactivity(Xe)
    d_rho = (
        (rho_D - doppler_feedback(float(T_fuel_ref)))
        + (rho_mod - moderator_feedback(float(T_cool_ref)))
        + (rho_xe_dk - xenon_reactivity(xenon_equilibrium(float(RATED_FLUX) * p_high)))
    )
    rho_ext = -d_rho * 1e5

    sim: dict[str, Any] = {
        "t_h": t_clock_h,
        "power_pct": n * 100.0,
        "setpoint_pct": n * 100.0,   # power tracks the demand by construction
        "rho_xe_pcm": rho_xe,
        "rho_ext_pcm": rho_ext,
        "T_fuel_C": T_fuel,
        "T_cool_C": T_cool,
        "p_high_pct": float(p_high_pct),
        "p_low_pct": float(p_low_pct),
    }
    sim.update(_lf_day_kpis(sim))
    return sim


# ── Operating-point lifetime projection (re-run baseline per sustained power) ──

_LIFE_RUN_CACHE_KEY = "_pwr_life_runs_v2"  # v2: post-refuel boron uses incoming cycle
_LIFE_RUN_CACHE_MAX = 8          # cap distinct sustained-power baselines held in memory
_LIFE_POWER_QUANTUM = 0.05       # round commanded power to 5 % steps for the cache key


def _operating_long_run(
    nominal_baseline: dict[str, Any],
    commanded_power_frac: float,
) -> dict[str, Any]:
    """
    Full 60-yr long-scale baseline for a *sustained* commanded power fraction.

    Re-runs run_pwr_long at ``commanded_power_frac`` so burnup, RPV fluence,
    boron letdown, capacity factor, and electrical energy all reflect the chosen
    operating power over the whole plant life (Option: fixed refuel schedule).
    Results are cached in st.session_state keyed on the 5 %-rounded power, so the
    ~0.9 s solve only runs when the power slider moves to a new bucket.  At 100 %
    the pre-computed nominal baseline is reused directly (no recompute).

    Args:
        nominal_baseline:      the startup 100 %-power baseline (reused at pf≈1)
        commanded_power_frac:  sustained thermal power fraction [0, 1]

    Returns:
        baseline dict (compute_pwr_baseline structure) at the commanded power
    """
    pf_key = round(float(np.clip(commanded_power_frac, 0.0, 1.0)) / _LIFE_POWER_QUANTUM) * _LIFE_POWER_QUANTUM
    pf_key = round(pf_key, 3)

    if abs(pf_key - 1.0) < 1e-9:
        return nominal_baseline

    cache: dict[float, dict[str, Any]] = st.session_state.setdefault(_LIFE_RUN_CACHE_KEY, {})
    run = cache.get(pf_key)
    if run is None:
        run = compute_pwr_baseline_at_power(pf_key)
        cache[pf_key] = run
        # Evict oldest entries beyond the cap (dicts preserve insertion order).
        while len(cache) > _LIFE_RUN_CACHE_MAX:
            cache.pop(next(iter(cache)))
    return run


def _apply_operating_efficiency(
    run: dict[str, Any],
    *,
    eta_thermal: float,
    flow_frac: float,
) -> dict[str, Any]:
    """
    Re-derive P_elec_MW with the unified BOL-anchored, η_SG-aged efficiency.

    Uses the same formula as the Transient/Lifetime MWe KPI (ui.transient._electric_mwe):
        P_elec = P_th × η_BOL × (η_SG/η_SG,0) × flow^0.3 × outlet_correction   (Eqs I.2.5a,c)

    so the lifetime-energy / CO₂ integrals stay consistent with the instantaneous
    electrical-power card.  Returns a shallow copy with P_elec_MW replaced; all
    other (power-dependent) trajectories are left as the solver produced them.

    Args:
        run:         baseline dict from _operating_long_run
        eta_thermal: BOL overall efficiency [dimensionless]
        flow_frac:   coolant flow fraction [0, 1]
    """
    P_th_MW = np.asarray(run["P_th_MW"], dtype=float)
    eta_sg = np.asarray(run["eta_SG"], dtype=float)
    eta_sg_factor = eta_sg / float(ETA_SG_INIT)

    mdot = max(float(flow_frac), 1e-6) * float(MDOT_RATED)
    outlet_C = float(T_INLET) + (P_th_MW * 1e6) / (mdot * float(CP_COOLANT))
    outlet_corr = np.maximum(0.85, 1.0 - 0.001 * (outlet_C - 325.5))

    bl = dict(run)
    bl["P_elec_MW"] = (
        P_th_MW * float(eta_thermal) * eta_sg_factor * (float(flow_frac) ** 0.3) * outlet_corr
    )
    return bl


def _assess_lifetime_operating_point(
    inputs: dict[str, Any],
    snap: dict[str, Any],
) -> tuple[bool, str, dict[str, float | bool | int | None]]:
    """
    Verify sidebar settings form a steady operating point at the selected plant year.

    Returns:
        (is_stable, user_message, context_dict)
    """
    power_frac = float(inputs["power_pct"]) / 100.0
    flow_frac = float(inputs["coolant_flow_pct"]) / 100.0
    rod_frac = float(inputs.get("rod_insertion_pct", 0.0)) / 100.0
    boron_ppm = float(inputs["boron_ppm"])
    # Cycle-relative burnup (resets each reload) drives excess reactivity —
    # short-scale ODE has no burnup; display helper supplies ΔBU excess.
    delta_bu = float(snap.get("delta_BU", snap["BU"]))
    baseline_pf = float(snap.get("power_frac", 1.0))
    rho_excess = _rho_excess_dk_k(delta_bu)

    if baseline_pf < _OUTAGE_POWER_FRAC and power_frac > _OUTAGE_POWER_FRAC:
        return (
            False,
            "Plant is in a refueling outage at this year — set **Power** to 0 % "
            "or move **Plant year** to an operating interval.",
            {},
        )

    crit_power_frac, crit_search_capped = _lifetime_critical_power_fraction(
        boron_ppm=boron_ppm,
        flow_frac=flow_frac,
        rod_frac=rod_frac,
        burnup_MWdtU=delta_bu,
        rho_excess_dk_k=rho_excess,
    )
    operating_power_frac, supercritical = _operating_power_fraction(
        power_frac, crit_power_frac,
    )

    if power_frac <= 0.0:
        ctx = {
            "power_frac": power_frac,
            "flow_frac": flow_frac,
            "operating_power_frac": 0.0,
            "crit_power_frac": crit_power_frac,
            "crit_search_capped": crit_search_capped,
            "supercritical": False,
            "rho_pcm": 0.0,
            "k_eff": 1.0,
            "burnup": delta_bu,
            "boron_ppm": boron_ppm,
            "eta_thermal": float(inputs.get("eta_thermal", 0.33)),
            "eta_sg": float(snap["eta_SG"]),
        }
        return True, "", ctx

    rho_pcm = _lifetime_net_rho_pcm(
        operating_power_frac,
        boron_ppm=boron_ppm,
        flow_frac=flow_frac,
        rod_frac=rod_frac,
        burnup_MWdtU=delta_bu,
        rho_excess_dk_k=rho_excess,
    )

    ctx = {
        "power_frac": power_frac,
        "flow_frac": flow_frac,
        "operating_power_frac": operating_power_frac,
        "crit_power_frac": crit_power_frac,
        "crit_search_capped": crit_search_capped,
        "supercritical": supercritical,
        "rho_pcm": rho_pcm,
        "k_eff": _k_eff_from_rho_pcm(rho_pcm),
        "burnup": delta_bu,
        "boron_ppm": boron_ppm,
        "eta_thermal": float(inputs.get("eta_thermal", 0.33)),
        "eta_sg": float(snap["eta_SG"]),
    }

    if abs(rho_pcm) > _STEADY_STATE_RHO_PCM:
        b_rec = _recommended_boron_ppm(
            snap,
            power_pct=float(inputs["power_pct"]),
            rod_insertion_pct=float(inputs.get("rod_insertion_pct", 0.0)),
            coolant_flow_pct=float(inputs["coolant_flow_pct"]),
        )
        if b_rec is not None:
            b_hint = f"critical boron is **{b_rec} ppm**"
        else:
            # No boron reaches k=1 at the commanded power: excess reactivity is
            # exhausted near EOC (coastdown region) — lowering power is the fix.
            b_hint = "no boron holds this power (EOC coastdown — lower **Power**)"
        return (
            False,
            f"Not at steady state: ρ = **{rho_pcm:+.0f} pcm** "
            f"(need |ρ| ≤ {_STEADY_STATE_RHO_PCM:.0f} pcm). "
            f"At cycle burnup **{delta_bu:.0f} MWd/tU**, {b_hint}.",
            ctx,
        )

    return True, "", ctx


# v3: clock-anchored 12-3-6-3 + prescribed-demand model. Bumping the key abandons
# any stale day-sim cached in a live session_state from an earlier code version
# (Streamlit persists session_state across hot-reloads), so the charts recompute.
_LF_DAY_SIM_CACHE_KEY = "_pwr_lf_day_sim_v3"
_LF_DAY_SIM_CACHE_MAX = 8


def _get_lf_day_sim(
    peak_pct: float,
    low_pct: float,
    flow_frac: float,
) -> dict[str, Any]:
    """
    Cached one-day load-following simulation keyed on (peak, low, flow).

    The ~1 s Radau solve only re-runs when the sliders move to a new bucket, so
    switching plant year or chart view is instant.  Cache lives in session_state.
    """
    cache: dict[tuple[int, int, float], dict[str, Any]] = st.session_state.setdefault(
        _LF_DAY_SIM_CACHE_KEY, {}
    )
    qk = (int(round(peak_pct)), int(round(low_pct)), round(float(flow_frac), 2))
    sim = cache.get(qk)
    if sim is None:
        sim = simulate_lf_day(peak_pct, low_pct, flow_frac)
        cache[qk] = sim
        while len(cache) > _LF_DAY_SIM_CACHE_MAX:
            cache.pop(next(iter(cache)))
    return sim


# ── Main entry point ──────────────────────────────────────────────────────────

def render_lifetime_tab(
    baseline: dict[str, Any],
    plant_year: float,
    inputs: dict[str, Any] | None = None,
) -> None:
    """
    Render the Lifetime tab from precomputed baseline only.

    Args:
        baseline:   st.session_state["pwr_baseline"] from ensure_baseline_pwr.
        plant_year: Plant age from sidebar [years].
        inputs:     shared operating sliders (power, boron, rods, flow, η).
    """
    if not baseline:
        st.info("Baseline not yet computed. Run the simulation first.")
        return

    if not inputs:
        st.warning("Operating inputs missing — use the sidebar sliders.")
        return

    # Re-run the whole plant life at the *sustained-equivalent* power so every
    # trajectory and KPI (burnup, fluence, boron, CF, energy) reflects the
    # sliders — not the fixed 100 %-power startup baseline.  Under load following the
    # sustained-equivalent power is the weekly average of the 12-3-6-3 manoeuvre; the
    # within-day dynamics live in the dedicated day-cycle view.  Efficiency (η_thermal,
    # flow) is applied as a cheap post-process on top of the cached power run.
    load_following = bool(inputs.get("load_following", False))
    peak_pct = float(inputs["power_pct"])
    lf_low_pct = float(inputs.get("lf_low_pct", 50.0))
    lf_schedule = str(inputs.get("lf_schedule", LF_SCHEDULE_WEEKDAY))
    effective_pct = lf_effective_power_pct(peak_pct, lf_low_pct, lf_schedule, load_following)
    commanded_pf = effective_pct / 100.0
    eta_thermal = float(inputs.get("eta_thermal", 0.33))
    flow_frac = float(inputs["coolant_flow_pct"]) / 100.0

    _spin_msg = (
        "Projecting plant life at the load-following weekly average…"
        if load_following else
        "Projecting plant life at the selected operating power…"
    )
    with st.spinner(_spin_msg):
        run = _operating_long_run(baseline, commanded_pf)
    bl = _apply_operating_efficiency(run, eta_thermal=eta_thermal, flow_frac=flow_frac)

    snap = interpolate_baseline(bl, plant_year)
    n_cycles = int(bl.get("n_cycles", 1))

    # Refueling outages show an in-context note and shutdown KPIs. Boron is
    # derived from the long-scale letdown (k = 1 by construction), so we do not
    # run a Transient-style 0-D ρ gate here — that model disagrees with Cycle-1
    # BOC boron and produced a false "not at steady state" warning.
    in_outage = float(snap.get("power_frac", 1.0)) < _OUTAGE_POWER_FRAC
    if in_outage:
        cyc = int(snap.get("cycle", 1))
        st.info(
            f"🔧 **Refueling outage around year {plant_year:.2f}** (cycle {cyc} reload). "
            "The reactor is shut down for the ~30-day sequence — fuel shuffle, steam-"
            "generator inspection, low-power physics tests, then the 1 %/hr power "
            "ascension (SPEC §I.3). Snapshot KPIs show the **shutdown state** (0 % power, "
            "boron reset, samarium building); the lifetime trends and charts below span "
            "the full plant life. Nudge **Plant year** off the outage for at-power KPIs."
        )

    shutdown_snapshot = in_outage
    # Operating power follows the authoritative long-scale baseline trajectory (incl.
    # EOC coastdown) — NOT the 0-D point-kinetics crit-power search, which diverges
    # from the quasi-static baseline near EOC (the 0-D excess model can't cover the
    # full-power poison load once the cycle's excess is spent).  Using the baseline
    # keeps the electrical KPI consistent with the fuel-cycle / CF charts.
    operating_pf = 0.0 if shutdown_snapshot else float(snap.get("power_frac", 1.0))
    eta_sg = float(snap["eta_SG"])
    eta_sg_factor = eta_sg / float(ETA_SG_INIT)
    # Unified efficiency: BOL design η aged by η_SG and flow-corrected (Eqs I.2.5a,c).
    eta_actual = eta_thermal * eta_sg_factor * (flow_frac ** 0.3)

    if load_following:
        _sched_label = {
            LF_SCHEDULE_WEEKDAY: "on weekdays (baseload weekends)",
            LF_SCHEDULE_EVERYDAY: "every day",
        }.get(lf_schedule, lf_schedule)
        st.info(
            f"⚡ **Load-following mode** — reference 12-3-6-3 daily cycle, "
            f"**{peak_pct:.0f}% ↔ {lf_low_pct:.0f}%**, manoeuvring {_sched_label}. "
            f"The plant is aged at its **weekly-average {effective_pct:.0f}% power**, so the "
            f"lifetime energy, burnup, RPV fluence and capacity factor below all fall short of "
            f"baseload. The capacity factor shown is **deliberate grid-demand curtailment, not "
            f"lost availability** — the unit stays available at {peak_pct:.0f}%. Open the "
            f"**Load-following day** chart view for the daily xenon transient and the reactivity "
            f"operators must manage."
        )

    # ─────────────────────────────────────────────────────────────────────────
    # SECTION 1 — KPI strip
    # ─────────────────────────────────────────────────────────────────────────
    # CF is the mean power fraction over the current cycle of the *operating-power*
    # projection, so it already reflects the sustained power (no extra rescale).
    cycle_cf = _current_cycle_cf(bl, plant_year, snap["cycle"])
    fluence = float(snap.get("fluence", 0.0))
    fluence_pct = 100.0 * fluence / _FLUENCE_SCREENING_N_CM2

    # Electrical output at the operating point (baseline power × unified aged efficiency).
    # An operating PWR is critical by construction (boron letdown holds k = 1), so no
    # separate criticality row is shown — electrical power lives in the snapshot strip.
    # commanded_pf is the sustained-equivalent power (weekly avg under load following).
    T_outlet = _outlet_temp_from_power(operating_pf * float(P_RATED_TH), flow_frac)
    mwe = _electric_mwe(operating_pf, flow_frac, T_outlet, eta_thermal, eta_sg_factor=eta_sg_factor)
    if shutdown_snapshot:
        _elec_desc = "Reactor shut down — no output (refueling outage)"
        _elec_limit, _elec_warn = -1.0, -1.0
        _elec_status: StatusLevel | None = StatusLevel.NORMAL
    elif operating_pf < commanded_pf * 0.98:
        _elec_desc = (
            f"EOC coastdown — {operating_pf * 100:.0f}% sustainable "
            f"({commanded_pf * 100:.0f}% commanded)"
        )
        _elec_limit, _elec_warn = mwe * 0.50, mwe * 0.85
        _elec_status = None
    elif load_following:
        _elec_desc = (
            f"Weekly avg {operating_pf * 100:.0f}% (daily {lf_low_pct:.0f}–{peak_pct:.0f}%) "
            f"× η {eta_actual * 100:.1f}%"
        )
        _elec_limit, _elec_warn = mwe * 0.50, mwe * 0.85
        _elec_status = None
    else:
        _elec_desc = f"{operating_pf * 100:.0f}% power × η {eta_actual * 100:.1f}%"
        _elec_limit, _elec_warn = mwe * 0.50, mwe * 0.85
        _elec_status = None

    render_chart_title("Lifetime snapshot", "lifetime_kpi_strip")
    lifetime_cards = [
        make_informational_card(
            "Fuel cycle",
            float(snap["cycle"]),
            f"/ {n_cycles}",
            "Current cycle at selected plant year",
            display_max=float(n_cycles) * 1.05,
            help_key="cycle_kpi",
        ),
        make_burnup_card(float(snap.get("delta_BU", snap["BU"]))),
        # Boron is the baseline letdown that holds k = 1 — same curve as the fuel-cycle chart.
        make_boron_card(float(snap.get("B", 0.0)), context="letdown"),
        KPICard(
            "Electrical power",
            mwe,
            "MWe",
            limit=_elec_limit,
            warning_threshold=_elec_warn,
            direction="higher_is_safer",
            description=_elec_desc,
            help_key="electrical_power",
            display_max=electric_power_display_max_mwe(P_RATED_TH),
            status_override=_elec_status,
        ),
        KPICard(
            "Cycle CF",
            cycle_cf,
            "%",
            limit=70.0,
            warning_threshold=85.0,
            direction="higher_is_safer",
            description=(
                f"Load-following weekly avg {operating_pf * 100:.0f} % (grid-curtailed, not lost availability)"
                if load_following else
                f"Mean power this cycle at {operating_pf * 100:.0f} % operating power"
            ),
            display_max=100.0,
            help_key="cycle_cf",
            # Deliberate grid curtailment is not an availability fault — keep it green.
            status_override=StatusLevel.NORMAL if load_following else None,
        ),
        make_cycle_efficiency_card(
            eta_actual,
            eta_sg=eta_sg,
            flow_frac=flow_frac,
            eta_bol=eta_thermal,
        ),
        KPICard(
            "Vessel fluence",
            fluence_pct,
            "% of limit",
            limit=100.0,
            warning_threshold=70.0,
            direction="lower_is_safer",
            description=_format_rpv_fluence_kpi(fluence),
            display_max=120.0,
            help_key="vessel_fluence_kpi",
        ),
    ]
    render_kpi_grid(lifetime_cards, cols_desktop=7)

    _render_lifetime_summary_row(bl, plant_year, load_following=load_following)

    st.divider()

    # ─────────────────────────────────────────────────────────────────────────
    # SECTION 2 — Chart switcher (story views of plant life)
    # ─────────────────────────────────────────────────────────────────────────
    render_chart_title("How the plant behaves over time", "chart_mode")
    _chart_views = [
        "Fuel & boron",
        "One fuel cycle",
        "Plant availability",
        "Aging & materials",
    ]
    # The daily manoeuvre detail is only meaningful while load following is on.
    if load_following:
        _chart_views.append("Load-following day")
    # Migrate legacy emoji radio values stored in session_state.
    _legacy_chart_mode = {
        "📈 Fuel Cycle": "Fuel & boron",
        "🔍 Single Cycle": "One fuel cycle",
        "⚡ Capacity Factor": "Plant availability",
        "🔧 Material Aging": "Aging & materials",
    }
    _prev = st.session_state.get("lifetime_chart_mode")
    if _prev in _legacy_chart_mode:
        st.session_state["lifetime_chart_mode"] = _legacy_chart_mode[_prev]
    elif _prev not in _chart_views:
        st.session_state["lifetime_chart_mode"] = _chart_views[0]
    chart_mode = st.radio(
        "View",
        list(_chart_views),
        horizontal=True,
        key="lifetime_chart_mode",
        label_visibility="collapsed",
    )

    if chart_mode == "Fuel & boron":
        render_chart_title(
            "Dissolved boron — chemistry that keeps the reactor critical",
            "lt_boron_lifetime",
        )
        st.plotly_chart(_chart_boron_lifetime(bl), use_container_width=True)

        render_chart_title(
            "Fuel energy extracted — resets each refueling",
            "lt_burnup_lifetime",
        )
        st.plotly_chart(_chart_burnup_lifetime(bl), use_container_width=True)

    elif chart_mode == "One fuel cycle":
        cyc_sel = st.selectbox(
            "Which fuel cycle to inspect",
            options=list(range(1, n_cycles + 1)),
            index=min(snap["cycle"] - 1, n_cycles - 1),
            format_func=lambda c: f"Cycle {c} of {n_cycles}",
            key="lifetime_single_cycle_sel",
            help=blurb("cycle_select"),
        )
        series = _single_cycle_series(bl, int(cyc_sel))
        if series is None:
            st.warning(f"No data for cycle {int(cyc_sel)}.")
        else:
            c1, c2 = st.columns(2)
            with c1:
                render_chart_title("Boron chemistry over the cycle", "lt_sc_boron")
                st.plotly_chart(_chart_sc_boron(series), use_container_width=True)
            with c2:
                render_chart_title("Fuel energy extracted", "lt_sc_burnup")
                st.plotly_chart(_chart_sc_burnup(series), use_container_width=True)

            c3, c4 = st.columns(2)
            with c3:
                render_chart_title("Poison drag while online", "lt_sc_poisons")
                st.plotly_chart(_chart_sc_poisons(series), use_container_width=True)
            with c4:
                render_chart_title("Plant power online / shut down", "lt_sc_power")
                st.plotly_chart(_chart_sc_power(series), use_container_width=True)

            render_chart_title(
                "Startup story — xenon & samarium in the first 10 full-power days",
                "lt_sc_startup",
            )
            st.plotly_chart(_chart_sc_startup_poisons(series), use_container_width=True)

    elif chart_mode == "Plant availability":
        render_chart_title(
            "Plant availability — capacity factor by year",
            "capacity_factor_chart",
        )
        st.plotly_chart(_chart_capacity_factor(bl), use_container_width=True)

    elif chart_mode == "Aging & materials":
        delta_dbtt = float(snap["delta_DBTT"])
        margin = _dbtt_margin_to_threshold(delta_dbtt)

        render_chart_title(
            "Plant efficiency — steam generators age slowly",
            "lt_efficiency_aging",
        )
        st.plotly_chart(
            _chart_plant_efficiency(bl, eta_thermal=eta_thermal),
            use_container_width=True,
        )

        render_chart_title(
            "Reactor vessel neutron exposure",
            "lt_vessel_fluence",
        )
        st.plotly_chart(_chart_vessel_fluence(bl), use_container_width=True)

        render_chart_title(
            "Vessel steel embrittlement (toughness shift)",
            "lt_vessel_embrittlement",
            subtitle=f"Margin {margin:.1f}°C",
        )
        st.plotly_chart(_chart_vessel_embrittlement(bl), use_container_width=True)

    elif chart_mode == "Load-following day":
        render_chart_title(
            "Inside one load-following day — what the lifetime view averages away",
            "lf_day_view",
        )
        with st.spinner("Simulating one 12-3-6-3 load-following day…"):
            sim = _get_lf_day_sim(peak_pct, lf_low_pct, flow_frac)
        _render_lf_day_view(sim, eta_actual)

    # ─────────────────────────────────────────────────────────────────────────
    # SECTION 3 — Refueling outage detail (conditional)
    # ─────────────────────────────────────────────────────────────────────────
    if _near_refueling_outage(plant_year):
        st.divider()
        render_chart_title("Refueling outage sequence", "refueling_sequence")
        st.table({
            "Phase":      [1, 2, 3, 4],
            "Days":       ["0–2", "2–22", "22–24", "24–30"],
            "Power":      ["0 %", "0 %", "2.5 %", "→ 100 %"],
            "Key Action": [
                "Shutdown, Xe/Sm transients",
                "Refueling, fuel mix reset at day 22",
                "Low-power physics tests",
                "Power ramp at 1 %/hr",
            ],
        })
