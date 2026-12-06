# ui/plant_lifetime_panel.py — Dedicated Plant Lifetime panel for STRATEGIC view.
#
# Four sub-sections wired to the baseline cache (no new physics):
#   1. Fuel cycle overview — boron, burnup, k_eff proxy, outage markers
#   2. Capacity factor timeline — annual CF bars + cumulative MWh
#   3. Material aging gauges — η_SG, RPV fluence, ΔDBTT
#   4. Refueling outage detail — 4-phase table (triggered near outage)
#
# The existing render_strategic_aging_chart (5-track) is wired in at the top.
# All data from interpolate_baseline() at 100 evenly-spaced year points.
# Data source: SPEC §I.2, §I.3, §I.4.

from __future__ import annotations

import math
from typing import Any

import numpy as np
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from config import (
    B_BOC,
    BU_EOC_CALIBRATED,
    CYCLE_DAYS,
    CYCLE_TOTAL_DAYS,
    ETA_SG_INIT,
    OUTAGE_DAYS,
    P_RATED_ELEC,
    PWR_LIFETIME_YEARS,
)
from ui.theme import COLORS, apply_plotly_theme

# ─── Phase 2 / Phase 3 validation reference ──────────────────────────────────
_CF_TARGET_PCT:  float = 93.0   # Phase 2 validation target
_RPV_WARN_C:     float = 80.0   # ΔDBTT warning threshold [°C]
_RPV_LIMIT_C:    float = 100.0  # ΔDBTT limit annotation [°C]


def _fluence_for_dbtt_n_cm2(dbtt_target_c: float) -> float:
    """
    Invert the RG 1.99 Rev. 2 ΔDBTT formula numerically to find the fluence [n/cm²]
    at which ΔDBTT first reaches dbtt_target_c.

    The function CF × f^(0.28 − 0.10·log₁₀ f) peaks at f ≈ 25.1 (fluence ≈ 2.5×10²⁰).
    For low-CF materials (e.g., Cu=0.10%, CF=24°C) the peak is ~38°C, so the
    80°C and 100°C thresholds are physically unreachable — returns np.inf.

    Uses 60-step bisection (machine precision over [10¹⁵, 2.5×10²⁰] n/cm²).
    """
    from models.pwr.materials import dbtt_shift

    dbtt_max = dbtt_shift(25.1e19)  # maximum achievable ΔDBTT for this material
    if dbtt_max < dbtt_target_c:
        return np.inf

    lo, hi = 1e15, 25.1e19
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if dbtt_shift(mid) < dbtt_target_c:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


# Fluence thresholds (RG 1.99 Rev. 2 inversion). Returns np.inf if unreachable
# for the configured material (low-Cu base metal never reaches 80°C or 100°C).
_FLUENCE_WARN_N_CM2:  float = _fluence_for_dbtt_n_cm2(_RPV_WARN_C)
_FLUENCE_LIMIT_N_CM2: float = _fluence_for_dbtt_n_cm2(_RPV_LIMIT_C)

# Outage detection window: show detail table when within this many years of outage
_OUTAGE_PROXIMITY_YR: float = 1.0


# ─────────────────────────────────────────────────────────────────────────────
# Internal helpers
# ─────────────────────────────────────────────────────────────────────────────

def _sample_baseline_100pt(baseline: dict[str, Any]) -> dict[str, np.ndarray]:
    """
    Sample the baseline at 100 evenly-spaced year points via interpolate_baseline().

    The interpolation function is called explicitly per task requirement so every
    point goes through the same interpolation path used by the dashboard scrubber.

    Returns:
        dict with arrays t_yr, B, BU, power_frac, eta_SG, P_elec_MW, delta_DBTT, fluence
    """
    from cache.baseline import interpolate_baseline

    sim_years = float(baseline.get("sim_years", PWR_LIFETIME_YEARS))
    t_yr = np.linspace(0.0, sim_years, 100)

    keys = ("B", "BU", "delta_BU", "power_frac", "eta_SG",
            "P_elec_MW", "P_th_MW", "cycle", "delta_DBTT", "fluence")
    arrays: dict[str, list] = {k: [] for k in keys}

    for t in t_yr:
        snap = interpolate_baseline(baseline, float(t))
        for k in keys:
            arrays[k].append(snap.get(k, 0.0))

    return {k: np.array(v, dtype=float) for k, v in arrays.items()} | {"t_yr": t_yr}


def _outage_start_years(n_cycles: int, sim_years: float) -> list[float]:
    """
    Compute scheduled refueling outage start times [yr].

    Outage for cycle n starts at: (n-1)×CYCLE_TOTAL_DAYS + CYCLE_DAYS [days].

    Args:
        n_cycles:  number of fuel cycles in the baseline
        sim_years: total simulated lifetime [yr] — caps returned list

    Returns:
        List of outage start years within [0, sim_years]
    """
    starts: list[float] = []
    for n in range(1, n_cycles + 2):
        t_days = (n - 1) * float(CYCLE_TOTAL_DAYS) + float(CYCLE_DAYS)
        t_yr   = t_days / 365.25
        if t_yr > sim_years + 0.1:
            break
        starts.append(t_yr)
    return starts


def _nearest_outage(
    plant_age_years: float,
    n_cycles: int,
    sim_years: float,
) -> tuple[float, int] | None:
    """
    Return (outage_start_yr, cycle_no) if the plant age is within
    _OUTAGE_PROXIMITY_YR of a scheduled outage, else None.
    """
    for idx, t_out in enumerate(_outage_start_years(n_cycles, sim_years), start=1):
        if abs(plant_age_years - t_out) <= _OUTAGE_PROXIMITY_YR:
            return t_out, idx
    return None


# ─────────────────────────────────────────────────────────────────────────────
# Sub-section 1 — Fuel cycle overview chart
# ─────────────────────────────────────────────────────────────────────────────

def build_fuel_cycle_chart(
    baseline: dict[str, Any],
    plant_age_years: float,
) -> go.Figure:
    """
    Fuel cycle overview: boron letdown, burnup accumulation, and k_eff proxy.

    Data: interpolate_baseline() at 100 evenly-spaced year points (Eq I.2.4).
    k_eff proxy = B / B_BOC (normalised boron; higher → more excess reactivity
    compensated by boron; approaches 0 at EOC). SPEC Eq I.2.4 surrogate.

    Vertical bars mark each scheduled refueling outage.
    No new physics — all quantities from the baseline cache.

    Args:
        baseline:         ensure_baseline_pwr() result dict.
        plant_age_years:  current age for cursor line [yr].

    Returns:
        Plotly Figure with shared x-axis. Labeled with equation references.
    """
    s = _sample_baseline_100pt(baseline)
    t_yr  = s["t_yr"]
    B     = s["B"]
    BU    = s["BU"]

    # k_eff proxy: normalised boron fraction (Eq I.2.4 surrogate)
    keff_proxy = np.clip(B / float(B_BOC), 0.0, 1.0)

    sim_years = float(baseline.get("sim_years", PWR_LIFETIME_YEARS))
    n_cycles  = int(baseline.get("n_cycles", 30))
    cursor    = float(np.clip(plant_age_years, 0.0, sim_years))

    fig = make_subplots(
        rows=1, cols=1,
        specs=[[{"secondary_y": True}]],
    )

    # Equilibrium EOC core-average burnup = 3 × per-cycle increment (1/3-reload model).
    # Derivation: at steady state, BU_BOC = (2/3)×BU_EOC (Eq I.3.3a) →
    #   BU_EOC - BU_BOC = BU_cycle → (1/3)×BU_EOC = BU_cycle → BU_EOC = 3×BU_cycle.
    _BU_EQUIL_EOC = 3.0 * float(BU_EOC_CALIBRATED)

    # ── Core-avg burnup on secondary y-axis ──────────────────────────────────
    fig.add_trace(go.Scatter(
        x=t_yr, y=BU,
        name="Core-avg burnup — 1/3-reload (Eq I.3.3a) [MWd/tU]",
        mode="lines",
        line=dict(color=COLORS["orange"], width=1.5),
        hovertemplate="Core-avg BU = %{y:.0f} MWd/tU<extra></extra>",
    ), secondary_y=True)

    # Per-cycle burnup increment (amount added in one operating cycle)
    fig.add_hline(
        y=float(BU_EOC_CALIBRATED),
        line=dict(color=COLORS["orange"], width=1, dash="dot"),
        secondary_y=True,
        annotation_text=f"Per-cycle BU increment {BU_EOC_CALIBRATED:.0f} MWd/tU",
        annotation_position="right",
        annotation_font=dict(size=8, color=COLORS["orange"]),
    )
    # Equilibrium EOC core-average (asymptote after ~3 cycles, Eq I.3.3a)
    fig.add_hline(
        y=_BU_EQUIL_EOC,
        line=dict(color="#e74c3c", width=1, dash="dash"),
        secondary_y=True,
        annotation_text=f"Equil. EOC core-avg {_BU_EQUIL_EOC:.0f} MWd/tU",
        annotation_position="right",
        annotation_font=dict(size=8, color="#e74c3c"),
    )

    # ── Boron [ppm] on primary y-axis ────────────────────────────────────────
    fig.add_trace(go.Scatter(
        x=t_yr, y=B,
        name="Boron [ppm]",
        mode="lines",
        line=dict(color=COLORS["cyan"], width=2),
        fill="tozeroy",
        fillcolor="rgba(79,209,237,0.07)",
        hovertemplate="B = %{y:.0f} ppm<extra></extra>",
    ), secondary_y=False)

    # ── k_eff proxy (normalised boron, 0–1) on primary y-axis ────────────────
    fig.add_trace(go.Scatter(
        x=t_yr, y=keff_proxy * float(B_BOC),  # scale onto ppm axis for same range
        name="k_eff proxy  (B / B₀, Eq I.2.4)",
        mode="lines",
        line=dict(color="#9b59b6", width=1, dash="dash"),
        hovertemplate="k_eff proxy = %{customdata:.3f}<extra></extra>",
        customdata=keff_proxy,
    ), secondary_y=False)

    # ── Outage vertical lines ─────────────────────────────────────────────────
    for t_out in _outage_start_years(n_cycles, sim_years):
        fig.add_vline(
            x=t_out,
            line=dict(color="rgba(243,160,51,0.30)", width=1),
        )

    # Cursor
    fig.add_vline(
        x=cursor,
        line=dict(color=COLORS["cyan"], width=2),
        annotation_text=f"{cursor:.1f} yr",
        annotation_position="top",
        annotation_font=dict(color=COLORS["cyan"], size=9),
    )

    # ── Boron reference ───────────────────────────────────────────────────────
    fig.add_hline(
        y=300.0,
        line=dict(color=COLORS["orange"], width=1, dash="dot"),
        secondary_y=False,
        annotation_text="EOC ≤300 ppm",
        annotation_position="left",
        annotation_font=dict(size=8, color=COLORS["orange"]),
    )

    fig.update_layout(
        title=dict(
            text=(
                "Fuel Cycle Overview — Boron & Core-Average Burnup"
            ),
            font=dict(size=11, color=COLORS["text"]),
        ),
        xaxis=dict(
            title="Plant Age (years)",
            range=[0.0, sim_years],
            tickvals=list(range(0, int(sim_years) + 5, 5)),
        ),
        yaxis=dict(
            title="Boron (ppm)",
            range=[-50.0, float(B_BOC) * 1.15],
        ),
        legend=dict(
            orientation="h", y=-0.22,
            font=dict(color=COLORS["muted"], size=9),
            bgcolor="rgba(0,0,0,0)",
        ),
    )
    # Y-axis range covers equilibrium EOC (~3× per-cycle increment) with 15% margin
    fig.update_yaxes(
        title_text="Core-Average Burnup (MWd/tU)",
        secondary_y=True,
        range=[0.0, _BU_EQUIL_EOC * 1.15],
    )
    return apply_plotly_theme(fig, height=340)


# ─────────────────────────────────────────────────────────────────────────────
# Sub-section 2 — Capacity factor timeline with cumulative MWh
# ─────────────────────────────────────────────────────────────────────────────

def build_cf_cumulative_chart(baseline: dict[str, Any]) -> go.Figure:
    """
    Annual capacity factor bar chart with cumulative energy on secondary y-axis.

    CF reference line at 93 % (Phase 2 validation target from SPEC §I.5.1).
    Outage years are identified as calendar years with any zero-power period
    and displayed with lower opacity bars.

    Cumulative MWh: ∫ P_elec(t) dt using trapezoidal rule.

    Args:
        baseline: ensure_baseline_pwr() result dict.

    Returns:
        Plotly Figure (bar + line, dual y-axis).
    """
    from ui.strategic_aging_chart import _compute_annual_cf, _cf_bar_color

    annual_cf = _compute_annual_cf(baseline)
    if not annual_cf:
        fig = go.Figure()
        fig.add_annotation(text="No capacity factor data", x=0.5, y=0.5,
                           xref="paper", yref="paper", showarrow=False)
        return apply_plotly_theme(fig, height=280)

    # Identify outage-years (any year where power_frac < 0.5 for ≥1 day)
    t_y = np.asarray(baseline["t_years"])
    pf  = np.asarray(baseline["power_frac"])
    P_MW = np.asarray(baseline["P_elec_MW"])

    outage_year_set: set[int] = set()
    for i, (t, p) in enumerate(zip(t_y, pf)):
        if p < 0.5:
            outage_year_set.add(int(t))

    # Cumulative TWh using the full baseline time series (trapezoidal integration)
    # Accumulate at each annual boundary for the secondary axis
    cum_TWh_by_year: dict[int, float] = {}
    cum_TWh = 0.0
    for i in range(1, len(t_y)):
        dt_h = (t_y[i] - t_y[i - 1]) * 8760.0   # yr → h
        cum_TWh += (P_MW[i - 1] + P_MW[i]) / 2.0 * dt_h / 1e6  # MWh → TWh
        cum_TWh_by_year[int(t_y[i])] = cum_TWh

    yr_vals, cf_vals = zip(*annual_cf)
    bar_centers = [yr + 0.5 for yr in yr_vals]
    bar_opacity  = [0.45 if yr in outage_year_set else 1.0 for yr in yr_vals]
    bar_colors   = [_cf_bar_color(cf) for cf in cf_vals]

    fig = make_subplots(specs=[[{"secondary_y": True}]])

    # Bars
    fig.add_trace(go.Bar(
        x=bar_centers,
        y=list(cf_vals),
        marker_color=bar_colors,
        marker_opacity=bar_opacity,
        marker_line_width=0,
        width=0.85,
        name="Annual CF [%]",
        hovertemplate="Year %{x:.0f}: CF = %{y:.1f} %<extra></extra>",
    ), secondary_y=False)

    # 93% Phase 2 target reference
    sim_years = float(baseline.get("sim_years", PWR_LIFETIME_YEARS))
    fig.add_hline(
        y=_CF_TARGET_PCT,
        line=dict(color=COLORS["green"], width=1.5, dash="dot"),
        secondary_y=False,
        annotation_text="93 % Phase 2 target",
        annotation_position="right",
        annotation_font=dict(size=8, color=COLORS["green"]),
    )
    # 92% US fleet average
    fig.add_hline(
        y=92.0,
        line=dict(color=COLORS["muted"], width=1, dash="dot"),
        secondary_y=False,
        annotation_text="92 % fleet avg",
        annotation_position="right",
        annotation_font=dict(size=8, color=COLORS["muted"]),
    )

    # Cumulative TWh line on secondary y-axis
    t_cum = sorted(cum_TWh_by_year.keys())
    TWh_cum = [cum_TWh_by_year.get(yr, 0.0) for yr in t_cum]
    if t_cum:
        fig.add_trace(go.Scatter(
            x=[yr + 0.5 for yr in t_cum],
            y=TWh_cum,
            name="Cumulative TWh",
            mode="lines",
            line=dict(color=COLORS["orange"], width=1.5),
            hovertemplate="Year %{x:.0f}: %{y:.0f} TWh cumulative<extra></extra>",
        ), secondary_y=True)

    fig.update_layout(
        title=dict(
            text="Annual Capacity Factor & Cumulative Energy",
            font=dict(size=11, color=COLORS["text"]),
        ),
        xaxis=dict(
            title="Plant Age (years)",
            range=[0.0, sim_years],
            tickvals=list(range(0, int(sim_years) + 5, 5)),
        ),
        yaxis=dict(
            title="Capacity Factor (%)",
            range=[0.0, 105.0],
        ),
        legend=dict(
            orientation="h", y=-0.20,
            font=dict(color=COLORS["muted"], size=9),
            bgcolor="rgba(0,0,0,0)",
        ),
    )
    fig.update_yaxes(title_text="Cumulative Energy (TWh)", secondary_y=True, rangemode="tozero")
    return apply_plotly_theme(fig, height=300)


# ─────────────────────────────────────────────────────────────────────────────
# Sub-section 3 — RPV fluence time-series chart
# ─────────────────────────────────────────────────────────────────────────────

def build_rpv_fluence_chart(
    baseline: dict[str, Any],
    plant_age_years: float,
) -> go.Figure:
    """
    RPV neutron fluence accumulation and derived ΔDBTT over plant lifetime.

    Primary y-axis:   cumulative fluence [×10¹⁹ n/cm²] — linear in EFPD (R² > 0.999),
                      flat during outages when φ = 0.
    Secondary y-axis: ΔDBTT [°C] from RG 1.99 Rev.2 (Eq I.4.1b) — consistent axis.

    At 60 yr the projected fluence is ~4 ×10¹⁹ n/cm² for the default moderate-leakage
    design (φ_RPV = 8×10⁻⁴ × φ_core).  ΔDBTT ≈ 33 °C at EOL for low-Cu base metal
    (Cu=0.10%, Ni=0.65%, CF=24°C per RG 1.99 Rev.2 Table 1).  The 80°C and 100°C
    thresholds are unreachable for this material and are omitted from the chart.

    Args:
        baseline:         ensure_baseline_pwr() result dict.
        plant_age_years:  current age for cursor line [yr].

    Returns:
        Plotly Figure (dual y-axis, dark theme applied).
    """
    s = _sample_baseline_100pt(baseline)
    t_yr      = s["t_yr"]
    fluence   = s["fluence"]        # [n/cm²] — cumulative RPV beltline fluence
    delta_dbtt = s["delta_DBTT"]    # [°C] — derived from fluence via RG 1.99 Rev.2

    sim_years = float(baseline.get("sim_years", PWR_LIFETIME_YEARS))
    cursor    = float(np.clip(plant_age_years, 0.0, sim_years))

    fig = make_subplots(specs=[[{"secondary_y": True}]])

    # ── Fluence on primary y-axis (×10¹⁹ n/cm²) ──────────────────────────────
    fig.add_trace(go.Scatter(
        x=t_yr, y=fluence / 1e19,
        name="RPV fluence [×10¹⁹ n/cm²]  (Eq I.4.1a)",
        mode="lines",
        line=dict(color="#e74c3c", width=2),
        hovertemplate="t = %{x:.1f} yr  F = %{y:.3f} ×10¹⁹ n/cm²<extra></extra>",
    ), secondary_y=False)

    # ── ΔDBTT on secondary y-axis ─────────────────────────────────────────────
    fig.add_trace(go.Scatter(
        x=t_yr, y=delta_dbtt,
        name="ΔDBTT [°C]  (RG 1.99 Rev.2)",
        mode="lines",
        line=dict(color=COLORS["orange"], width=1.5, dash="dot"),
        hovertemplate="t = %{x:.1f} yr  ΔDBTT = %{y:.1f} °C<extra></extra>",
    ), secondary_y=True)

    # ── Threshold lines — only drawn when reachable for the configured material ─
    warn_finite  = np.isfinite(_FLUENCE_WARN_N_CM2)
    limit_finite = np.isfinite(_FLUENCE_LIMIT_N_CM2)

    if warn_finite:
        f_warn_1e19 = _FLUENCE_WARN_N_CM2 / 1e19
        fig.add_hline(
            y=f_warn_1e19,
            line=dict(color=COLORS["orange"], width=1, dash="dot"),
            secondary_y=False,
            annotation_text=f"ΔDBTT=80 °C  ({f_warn_1e19:.1f}×10¹⁹)",
            annotation_position="right",
            annotation_font=dict(size=8, color=COLORS["orange"]),
        )
        fig.add_hline(
            y=_RPV_WARN_C,
            line=dict(color=COLORS["orange"], width=1, dash="dot"),
            secondary_y=True,
            annotation_text=f"{_RPV_WARN_C:.0f} °C",
            annotation_position="left",
            annotation_font=dict(size=8, color=COLORS["orange"]),
        )

    if limit_finite:
        f_limit_1e19 = _FLUENCE_LIMIT_N_CM2 / 1e19
        fig.add_hline(
            y=f_limit_1e19,
            line=dict(color="#e74c3c", width=1, dash="dash"),
            secondary_y=False,
            annotation_text=f"ΔDBTT=100 °C  ({f_limit_1e19:.1f}×10¹⁹)",
            annotation_position="right",
            annotation_font=dict(size=8, color="#e74c3c"),
        )
        fig.add_hline(
            y=_RPV_LIMIT_C,
            line=dict(color="#e74c3c", width=1, dash="dash"),
            secondary_y=True,
            annotation_text=f"{_RPV_LIMIT_C:.0f} °C",
            annotation_position="left",
            annotation_font=dict(size=8, color="#e74c3c"),
        )

    # ── Cursor ────────────────────────────────────────────────────────────────
    cur_f1e19 = float(np.interp(cursor, t_yr, fluence)) / 1e19
    cur_dbtt  = float(np.interp(cursor, t_yr, delta_dbtt))
    fig.add_vline(
        x=cursor,
        line=dict(color=COLORS["cyan"], width=2),
        annotation_text=f"{cursor:.1f} yr",
        annotation_position="top",
        annotation_font=dict(color=COLORS["cyan"], size=9),
    )

    # Secondary y-axis range: show at least 80°C limit or 1.5× max ΔDBTT
    dbtt_max = float(np.max(delta_dbtt)) if len(delta_dbtt) > 0 else 50.0
    sec_ymax = max(_RPV_LIMIT_C * 1.2 if limit_finite else 0.0, dbtt_max * 1.5)

    fig.update_layout(
        title=dict(
            text=(
                "Reactor Vessel Neutron Fluence & Brittleness  "
                f"(now: {cur_f1e19:.2f}×10¹⁹ n/cm², ΔDBTT={cur_dbtt:.1f} °C)"
            ),
            font=dict(size=11, color=COLORS["text"]),
        ),
        xaxis=dict(
            title="Plant Age (years)",
            range=[0.0, sim_years],
            tickvals=list(range(0, int(sim_years) + 5, 5)),
        ),
        yaxis=dict(
            title="Neutron Fluence (×10¹⁹ n/cm²)",
            rangemode="tozero",
        ),
        legend=dict(
            orientation="h", y=-0.20,
            font=dict(color=COLORS["muted"], size=9),
            bgcolor="rgba(0,0,0,0)",
        ),
    )
    fig.update_yaxes(
        title_text="Brittleness Increase (°C)",
        secondary_y=True,
        range=[0.0, sec_ymax],
    )
    return apply_plotly_theme(fig, height=300)


# ─────────────────────────────────────────────────────────────────────────────
# Sub-section 4 — Material aging gauges
# ─────────────────────────────────────────────────────────────────────────────

def render_material_aging_gauges(snap: dict[str, Any] | None) -> None:
    """
    Three material aging gauges using KPICard for ΔDBTT and st.metric for
    η_SG and RPV fluence. No new physics — values from interpolate_baseline().

    η_SG NOTE: displays the baseline-computed value only.  Per PROJECT_STATE §9.1,
    η_SG is a constant in the default baseline (delta_f_plug = 0); any degradation
    reflects a non-zero plug fraction in the aging simulation.  No slider is added.

    Args:
        snap: interpolate_baseline() result at current plant age, or None.
    """
    from ui.kpi_card import KPICard, make_rpv_embrittlement_card, render_kpi_grid

    if snap is None:
        st.caption("Run the 60-year baseline to populate material aging metrics.")
        return

    eta_sg      = float(snap.get("eta_SG",       ETA_SG_INIT))
    fluence     = float(snap.get("fluence",       0.0))
    delta_dbtt  = float(snap.get("delta_DBTT",   0.0))

    # ── η_SG  ─────────────────────────────────────────────────────────────────
    eta_sg_pct  = eta_sg * 100.0
    eta_init_pct = ETA_SG_INIT * 100.0
    eta_drop_pct = eta_sg_pct - eta_init_pct

    # ── RPV fluence gauge (×10¹⁹ n/cm²) ─────────────────────────────────────────
    # For low-Cu material (Cu=0.10%, CF=24°C) the 80°C warn threshold is unreachable.
    # Use EOL fluence (4×10¹⁹) as the gauge display_max in that case.
    _eol_fluence_ref = 6.0e19   # upper display bound when threshold is unreachable
    warn_finite  = np.isfinite(_FLUENCE_WARN_N_CM2)
    limit_finite = np.isfinite(_FLUENCE_LIMIT_N_CM2)
    f_warn_1e19  = _FLUENCE_WARN_N_CM2 / 1e19 if warn_finite else _eol_fluence_ref / 1e19
    f_limit_1e19 = _FLUENCE_LIMIT_N_CM2 / 1e19 if limit_finite else _eol_fluence_ref / 1e19
    warn_label   = (f"warn @ {_FLUENCE_WARN_N_CM2:.2e} n/cm²"
                    if warn_finite else "80 °C threshold unreachable (low-Cu material)")

    # ── Assemble three KPICards ────────────────────────────────────────────────
    cards = [
        KPICard(
            label="η_SG factor",
            value=eta_sg_pct,
            unit="%",
            limit=eta_init_pct * 0.90,
            warning_threshold=eta_init_pct * 0.95,
            direction="higher_is_safer",
            description=(
                f"SG heat-transfer factor (1 of 4 cycle-η terms, NOT the ~33% cycle "
                f"efficiency) · init {eta_init_pct:.1f}% · drop {eta_drop_pct:+.2f}% (Eq I.4.2a-b)"
            ),
            display_max=eta_init_pct * 1.02,
        ),
        KPICard(
            label="RPV fluence",
            value=fluence / 1e19,             # display in units of 10¹⁹ n/cm²
            unit="×10¹⁹ n/cm²",
            limit=f_warn_1e19,
            warning_threshold=f_warn_1e19 * 0.75,
            direction="lower_is_safer",
            description=f"RPV beltline fluence (Eq I.4.1a) · {warn_label}",
            display_max=f_limit_1e19 * 1.2 if limit_finite else _eol_fluence_ref / 1e19 * 1.2,
        ),
        make_rpv_embrittlement_card(delta_dbtt),
    ]
    render_kpi_grid(cards, cols_desktop=3)

    # Phase 3 validation note
    st.caption(
        f"Phase 3 target: ΔDBTT at year 40 ≈ 20–80 °C.  "
        f"Current ΔDBTT = **{delta_dbtt:.1f} °C** "
        f"({'within range' if 0 <= delta_dbtt <= 80 else '⚠ above 80 °C'})  ·  "
        f"RG 1.99 Rev.2 (Cu=0.10%, Ni=0.65%, CF=24°C)  ·  Eqs I.4.1a-b"
    )


# ─────────────────────────────────────────────────────────────────────────────
# Sub-section 5 — Refueling outage detail table
# ─────────────────────────────────────────────────────────────────────────────

def render_refueling_detail(
    plant_age_years: float,
    n_cycles: int,
    sim_years: float,
) -> None:
    """
    Show the 4-phase 30-day refueling outage sequence (SPEC §I.3) when the
    strategic scrubber is within _OUTAGE_PROXIMITY_YR of a scheduled outage.

    Power fractions from refueling.outage_power_fraction() — read-only display,
    no interaction. Cycle does not start instantly; ramp rate = RAMP_RATE.

    Args:
        plant_age_years: current plant age [yr]
        n_cycles:        total number of fuel cycles in the baseline
        sim_years:       simulated lifetime [yr]
    """
    from models.pwr.refueling import (
        outage_power_fraction,
        PHYSICS_TEST_POWER_FRAC,
        T_PHASE1_END_S,
        T_PHASE2_END_S,
        T_PHASE3_END_S,
        OUTAGE_DAYS_S,
    )

    info = _nearest_outage(plant_age_years, n_cycles, sim_years)
    if info is None:
        return

    t_out_yr, cycle_no = info
    delta_yr = plant_age_years - t_out_yr

    phase_data = [
        {
            "Phase":       "1 — Shutdown",
            "Days":        "0 – 2",
            "Power [%]":   f"{outage_power_fraction(0.0) * 100:.1f}",
            "Description": "Reactor trip; Xe peaks, Sm builds (SPEC I.3.1)",
        },
        {
            "Phase":       "2 — Refueling",
            "Days":        "2 – 22",
            "Power [%]":   f"{outage_power_fraction(T_PHASE1_END_S + 1.0) * 100:.1f}",
            "Description": "1/3 fuel replaced; Eqs I.3.3a-c reset at day 22",
        },
        {
            "Phase":       "3 — Physics tests",
            "Days":        "22 – 24",
            "Power [%]":   f"{PHYSICS_TEST_POWER_FRAC * 100:.1f}",
            "Description": "Low-power criticality checks (SPEC I.3.3)",
        },
        {
            "Phase":       "4 — Power ramp",
            "Days":        "24 – 30",
            "Power [%]":   "2.5 → 100",
            "Description": f"Ramp at RAMP_RATE = 1 %/hr (Eq I.3.4)",
        },
    ]

    t_delta_str = (
        f"{abs(delta_yr) * 365.25:.0f} d before outage"
        if delta_yr < 0
        else f"{delta_yr * 365.25:.0f} d into outage"
    )

    import pandas as pd
    df = pd.DataFrame(phase_data)

    st.markdown(
        f'<div class="panel-card">'
        f'<h4>Refueling Outage — Cycle {cycle_no} Detail</h4>'
        f'<div style="font-size:0.7rem;color:#7a8fa6;">'
        f'Outage start: {t_out_yr:.2f} yr · {t_delta_str}</div>',
        unsafe_allow_html=True,
    )
    st.dataframe(df, use_container_width=True, hide_index=True)
    st.markdown("</div>", unsafe_allow_html=True)


# ─────────────────────────────────────────────────────────────────────────────
# Public entry point
# ─────────────────────────────────────────────────────────────────────────────

def render_plant_lifetime_panel(
    baseline: dict[str, Any],
    snap: dict[str, Any] | None,
    plant_age_years: float,
    *,
    key_prefix: str = "plt_life",
) -> None:
    """
    Render the full Plant Lifetime panel in the STRATEGIC view.

    Structure:
        ① 5-track strategic timeline (render_strategic_aging_chart — wired in)
        ② Fuel cycle overview chart (boron + core-avg burnup + k_eff proxy, Eqs I.2.4, I.3.3a)
        ③ Capacity factor & cumulative energy (Eq I.5.1) + lifetime-to-date avg CF caption
        ④ Material aging gauges (η_SG, fluence, ΔDBTT, Eqs I.4.1–I.4.2)
        ⑤ RPV fluence accumulation chart with ΔDBTT secondary axis (Eqs I.4.1a-b)
        ⑥ Refueling outage detail (SPEC §I.3, only near outage)

    Args:
        baseline:         ensure_baseline_pwr() result dict.
        snap:             interpolate_baseline() at plant_age_years (may be None).
        plant_age_years:  current plant age [yr] (from timescale scrubber).
        key_prefix:       Streamlit widget key prefix.
    """
    from ui.info_blurbs import blurb

    st.caption(blurb("plant_lifetime_panel"))

    # ── ① Strategic aging timeline (existing 5-track chart) ─────────────────
    from ui.strategic_aging_chart import render_strategic_aging_chart
    render_strategic_aging_chart(
        baseline,
        plant_age_years=plant_age_years,
        key_prefix=f"{key_prefix}_strat",
    )

    st.divider()

    # ── ② Fuel cycle overview ─────────────────────────────────────────────────
    st.markdown(
        '<div class="panel-card"><h4>② Fuel Cycle Overview</h4>',
        unsafe_allow_html=True,
    )
    fig_fc = build_fuel_cycle_chart(baseline, plant_age_years)
    st.plotly_chart(fig_fc, use_container_width=True, key=f"{key_prefix}_fc")
    st.markdown("</div>", unsafe_allow_html=True)

    # ── ③ + ④ side by side: CF timeline and material gauges ──────────────────
    col_cf, col_mat = st.columns([3, 2])

    with col_cf:
        st.markdown(
            '<div class="panel-card"><h4>③ Capacity Factor & Energy Production</h4>',
            unsafe_allow_html=True,
        )
        fig_cf = build_cf_cumulative_chart(baseline)
        st.plotly_chart(fig_cf, use_container_width=True, key=f"{key_prefix}_cf")

        # Lifetime-to-date average CF caption — consistent with the bar chart above
        from ui.strategic_aging_chart import _compute_annual_cf
        annual_cf_list = _compute_annual_cf(baseline)
        cur_yr = int(plant_age_years)
        completed_cfs = [c for yr, c in annual_cf_list if yr < cur_yr]
        if completed_cfs:
            ltd_avg = float(np.mean(completed_cfs))
            meets_str = "meets" if ltd_avg >= _CF_TARGET_PCT else "does **NOT** meet"
            st.caption(
                f"Lifetime-to-date avg CF (yr 0 – {cur_yr}): **{ltd_avg:.1f}%** — "
                f"{meets_str} the {_CF_TARGET_PCT:.0f}% Phase 2 target  ·  Eq I.5.1"
            )
        st.markdown("</div>", unsafe_allow_html=True)

    with col_mat:
        st.markdown(
            '<div class="panel-card"><h4>④ Material Aging</h4>',
            unsafe_allow_html=True,
        )
        render_material_aging_gauges(snap)
        st.markdown("</div>", unsafe_allow_html=True)

    # ── ⑤ RPV Fluence accumulation ────────────────────────────────────────────
    st.markdown(
        '<div class="panel-card"><h4>⑤ RPV Fluence Accumulation & Embrittlement</h4>',
        unsafe_allow_html=True,
    )
    fig_flu = build_rpv_fluence_chart(baseline, plant_age_years)
    st.plotly_chart(fig_flu, use_container_width=True, key=f"{key_prefix}_flu")
    st.caption(
        "Fluence (E > 1 MeV) accumulates linearly in EFPD; flat during outages (φ = 0). "
        "ΔDBTT computed via RG 1.99 Rev.2: CF×f^(0.28−0.10·log₁₀f), f = F/10¹⁹ n/cm². "
        "At 60 yr: F ≈ 4×10¹⁹ n/cm², ΔDBTT ≈ 33 °C (Cu=0.10%, Ni=0.65%). "
        "80 °C threshold unreachable for this low-Cu base metal — well within licensed limits."
    )
    st.markdown("</div>", unsafe_allow_html=True)

    # ── ⑥ Refueling outage detail (only near outage) ──────────────────────────
    n_cycles  = int(baseline.get("n_cycles", 30))
    sim_years = float(baseline.get("sim_years", PWR_LIFETIME_YEARS))
    render_refueling_detail(plant_age_years, n_cycles, sim_years)
