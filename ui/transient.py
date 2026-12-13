# ui/transient.py — Transient (short-scale) dashboard. No physics here.

from __future__ import annotations

import datetime
import logging
import math
import time
from typing import Any

import numpy as np
import plotly.graph_objects as go
import streamlit as st

_LOG = logging.getLogger(__name__)
from config import (
    ACTIVE_FUEL_HEIGHT_M,
    ALPHA_DOPPLER,
    ALPHA_MOD,  # retained for fallback imports elsewhere
    B_BOC,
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
    K_XE,
    MDOT_RATED,
    N_FUEL_RODS,
    P_RATED_TH,
    P_RATED_ELEC,
    PRIMARY_PRESSURE_PSIA,
    K_EFF_TRIP,
    ROD_WORTH_TOTAL_PCM,
    SAT_LIQUID_ENTHALPY_KJ_KG,
    SAT_TEMP_PRIMARY_C,
    T_INLET,
    TRANSIENT_PLOT_WINDOW_S,
    XENON_PEAK_POISON_PCM,
)
from models.pwr.efficiency import carnot_efficiency, plant_electrical_mwe, primary_pressure_mpa
from models.pwr.flux_shape import axial_flux_shape
from models.pwr.kinetics import alpha_doppler_pcm_C, alpha_mod_pcm_C
from models.pwr.rods import invert_rod_worth_pcm
from models.pwr.rods import rod_worth_pcm as rod_s_curve_worth_pcm
from models.pwr.thermal import fuel_radial_profile
from physics.pwr_domain import (
    boron_prompt_excursion,
    dnbr_project_validity,
    pwr_steady_domain_status,
)
from physics.thermal_hydraulics import clad_outer_surface_temp, dnbr
from solvers.short_scale import (
    RHO_EXCESS_HFP_BOC_PCM,
    build_steady_state,
    find_critical_boron_ppm,
    find_critical_power_fraction,
    find_critical_rod_fraction_ode,
    floored_fission_power_fraction,
    ode_steady_snapshot,
    reactivity_components,
    run_pwr_short,
    snapshot_from_ode_result,
)
from ui.info_blurbs import blurb, render_chart_title
from ui.kpi_card import (
    CardKind,
    KPICard,
    StatusLevel,
    electric_power_display_max_mwe,
    make_dnbr_card,
    make_dnbr_na_card,
    make_electrical_power_card,
    make_fuel_temp_card,
    make_informational_card,
    make_keff_card,
    make_reactivity_card,
    reactivity_status_from_rho_pcm,
    render_kpi_grid,
)
from ui.theme import COLORS, add_event_marker, apply_plotly_theme, render_plotly_chart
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


def invalid_domain_banner_markdown(domain) -> str:
    """Visible invalid-domain banner (reason, predicted outlet, recovery, power basis)."""
    if math.isfinite(float(domain.predicted_outlet_C)):
        outlet_str = f"**{domain.predicted_outlet_C:.1f} °C**"
    else:
        outlet_str = "**unbounded (no forced flow — transient heat-up)**"
    return (
        f"**Invalid steady operating domain.** {domain.reason}\n\n"
        f"- Predicted bulk outlet: {outlet_str} "
        f"(T_sat = {float(SAT_TEMP_PRIMARY_C):.0f} °C)\n"
        f"- Power basis: {domain.power_basis}\n"
        f"- Recovery: {domain.recovery or 'Adjust Power / Coolant flow.'}"
    )


def should_suppress_slider_ode(domain, *, boron_validity: bool) -> bool:
    """Hide slider 300 s ODE when domain invalid or boron/ρ excursion demands it."""
    return (not domain.valid) or bool(boron_validity)


def zero_power_explainer_text(
    *,
    rho_pcm: float,
    k_eff: float,
    boron_ppm: float,
    rod_frac: float,
    T_fuel_C: float,
) -> str:
    """Zero-power explainer conditioned on actual ρ sign / boron / rods / temperature."""
    rho = float(rho_pcm)
    if rho > 200.0:
        return (
            f"**Zero-power cold snapshot (not clamped).** At 0% power the ODE twin "
            f"shows ρ ≈ {rho:+.0f} pcm (k ≈ {float(k_eff):.3f}) with boron "
            f"{float(boron_ppm):.0f} ppm, rods {float(rod_frac) * 100:.0f}%, "
            f"T_fuel ≈ {float(T_fuel_C):.0f} °C — a cold, relatively dilute-boron "
            f"BOC core judged with HFP-calibrated excess. That **large positive** "
            f"worth is why shutdown margin (soluble boron + control rods) exists."
        )
    if rho < -200.0:
        return (
            f"**Zero-power snapshot (not clamped).** At 0% power ρ ≈ {rho:+.0f} pcm "
            f"(k ≈ {float(k_eff):.3f}) with boron {float(boron_ppm):.0f} ppm and rods "
            f"{float(rod_frac) * 100:.0f}% — **negative / subcritical**, not a "
            f"cold-clean-core excess. Status follows Decision 3 bands."
        )
    return (
        f"**Zero-power snapshot.** ρ ≈ {rho:+.0f} pcm (k ≈ {float(k_eff):.3f}) at "
        f"boron {float(boron_ppm):.0f} ppm, rods {float(rod_frac) * 100:.0f}%."
    )


def dnbr_card_for_state(
    *,
    flow_frac: float,
    T_outlet_C: float,
    total_heat_W: float,
    q_linear_kW_m: float,
    G_rated: float,
    description: str | None = None,
    is_scenario_end_state: bool = False,
    scenario_key: str | None = None,
    prompt_or_capped: bool = False,
    prompt_reason: str | None = None,
) -> KPICard:
    """
    Production DNBR card path — steady-state project envelope gate, then W-3.

    Uses actual flow and total heat (fission + decay) supplied by the caller.
    Transient scenario end states (SCRAM, REA, LOFA, Boron Dilution, SBO) always
    return N/A with reason (C.6.3: DNBR is steady-state only).
    Prompt-supercritical / capped-search states also return N/A (never NORMAL).
    """
    if prompt_or_capped:
        why = (prompt_reason or "prompt-supercritical / capped criticality search").strip()
        return make_dnbr_na_card(
            reason=f"prompt/capped state — {why}; DNBR is for valid delayed/critical snapshots only",
        )
    v = dnbr_project_validity(
        flow_frac=flow_frac,
        T_outlet_C=T_outlet_C,
        total_heat_W=total_heat_W,
        is_scenario_end_state=is_scenario_end_state,
        scenario_key=scenario_key,
    )
    if not v.in_domain:
        return make_dnbr_na_card(reason=v.reason)
    try:
        h_local = SAT_LIQUID_ENTHALPY_KJ_KG - (CP_COOLANT / 1000.0) * (
            SAT_TEMP_PRIMARY_C - float(T_outlet_C)
        )
        res = dnbr(
            q_linear_kW_m=float(q_linear_kW_m),
            P_psia=PRIMARY_PRESSURE_PSIA,
            G_kg_m2s=float(G_rated),
            h_local_kJ_kg=h_local,
            flow_frac=float(flow_frac),
        )
        raw = float(res.value)
    except (NotImplementedError, ZeroDivisionError, ValueError):
        return make_dnbr_na_card(reason="could not compute DNBR")
    if not math.isfinite(raw):
        return make_dnbr_na_card(reason="non-finite DNBR")
    desc = description or (
        "W-3 approx inside project envelope "
        f"(flow {float(flow_frac) * 100:.0f}%, outlet {float(T_outlet_C):.1f} °C)"
    )
    return make_dnbr_card(raw, display_max=4.0, description=desc)


def centerline_card_for_state(
    *,
    is_scenario_end_state: bool,
    scenario_key: str | None,
    power_frac: float,
    T_cool_C: float,
    domain_valid: bool,
    commanded_power_frac: float | None = None,
    T_fuel_avg_C: float | None = None,
    prompt_or_capped: bool = False,
    prompt_reason: str | None = None,
) -> KPICard:
    """
    Centerline KPI — coherent steady valid states only (average-rod approximation).

    Transient / scenario end states → N/A with reason (no new radial model).
    Prompt-supercritical / capped-search states → N/A (never NORMAL).
    Mixed/incoherent states (e.g., Rods 100% where commanded thermal basis !=
    criticality-limited operating power, or computed centerline < fuel average)
    → N/A with reason (C.6.1: never render NORMAL below fuel average).
    """
    if is_scenario_end_state:
        label = scenario_key or "scenario"
        return make_informational_card(
            "Fuel centerline (approx)",
            0.0,
            "°C",
            (
                f"N/A — transient/scenario end-state ({label}). "
                "Average-rod radial profile is for valid steady snapshots only; "
                "no stored-energy centerline model in this campaign."
            ),
            display_max=float(FUEL_CENTERLINE_TEMP_LIMIT_C),
            help_key="t_fuel_centerline",
            value_override="N/A",
        )
    if prompt_or_capped:
        why = (prompt_reason or "prompt-supercritical / capped criticality search").strip()
        return make_informational_card(
            "Fuel centerline (approx)",
            0.0,
            "°C",
            (
                f"N/A — prompt/capped state ({why}). "
                "Average-rod radial profile is for valid delayed/critical snapshots only."
            ),
            display_max=float(FUEL_CENTERLINE_TEMP_LIMIT_C),
            help_key="t_fuel_centerline",
            value_override="N/A",
        )
    if not domain_valid:
        return make_informational_card(
            "Fuel centerline (approx)",
            0.0,
            "°C",
            "N/A — outside valid steady operating domain.",
            display_max=float(FUEL_CENTERLINE_TEMP_LIMIT_C),
            help_key="t_fuel_centerline",
            value_override="N/A",
        )
    if (
        commanded_power_frac is not None
        and abs(float(commanded_power_frac) - float(power_frac)) > 0.02
    ):
        return make_informational_card(
            "Fuel centerline (approx)",
            0.0,
            "°C",
            (
                f"N/A — incoherent power/thermal basis (commanded "
                f"{float(commanded_power_frac) * 100:.0f}% vs criticality-limited "
                f"{float(power_frac) * 100:.0f}%). Average-rod centerline requires a "
                "coherent steady operating point."
            ),
            display_max=float(FUEL_CENTERLINE_TEMP_LIMIT_C),
            help_key="t_fuel_centerline",
            value_override="N/A",
        )
    try:
        Tcl, _, _ = fuel_radial_profile(
            float(power_frac) * float(P_RATED_TH),
            float(T_cool_C),
        )
    except (RuntimeError, ValueError, ZeroDivisionError, TypeError):
        return make_informational_card(
            "Fuel centerline (approx)",
            0.0,
            "°C",
            "N/A — average-rod profile unavailable.",
            display_max=float(FUEL_CENTERLINE_TEMP_LIMIT_C),
            help_key="t_fuel_centerline",
            value_override="N/A",
        )
    if T_fuel_avg_C is not None and float(Tcl) + 1e-6 < float(T_fuel_avg_C):
        return make_informational_card(
            "Fuel centerline (approx)",
            0.0,
            "°C",
            (
                f"N/A — computed radial centerline ({float(Tcl):.1f} °C) sits below "
                f"pellet-average ODE node ({float(T_fuel_avg_C):.1f} °C): incoherent "
                "thermal basis."
            ),
            display_max=float(FUEL_CENTERLINE_TEMP_LIMIT_C),
            help_key="t_fuel_centerline",
            value_override="N/A",
        )
    card = make_fuel_temp_card(float(Tcl))
    card.label = "Fuel centerline (approx)"
    card.description = (
        "Average-rod radial-profile APPROXIMATION of Eq I.1.4a "
        "(not hot-channel peaking; not an ODE state; pellet-average is the twin node)"
    )
    return card


def eta_above_carnot_banner(eta_thermal: float) -> str | None:
    """Banner when dialed η exceeds the Carnot bound."""
    carnot = float(carnot_efficiency())
    if float(eta_thermal) > carnot + 1e-12:
        return (
            f"**η above Carnot.** Dialed efficiency {float(eta_thermal):.1%} exceeds "
            f"the Carnot bound {carnot:.1%} at nominal T_hot/T_cold (Eq I.2.5a). "
            "Electrical output is informational (Decision 4) — this is not a physical plant."
        )
    return None


def build_pwr_reactivity_ledger_items(
    comps: dict[str, float],
) -> tuple[list[str], list[str], list[float]]:
    """
    Phase D.3: Ordered reactivity ledger bars including Void so visible bars
    always reconcile to Net reactivity within <1 pcm (including LOFA & SBO).
    """
    labels = [
        "Doppler",
        "Mod Temp",
        "Void",
        "Boron",
        "Ctrl Rods",
        "Xenon",
        "Samarium",
        "Excess/Bias",
    ]
    keys = [
        "doppler",
        "moderator",
        "void",
        "boron",
        "external",
        "xenon",
        "samarium",
        "bias",
    ]
    values = [float(comps.get(k, 0.0)) for k in keys]
    return labels, keys, values


def scenario_preset_disclosure_markdown(
    sc: Scenario,
    meta: dict[str, Any],
) -> str:
    """
    Phase D.1 + D.5: Disclose each scenario's fixed HFP reference preset,
    exact initial conditions, criticality calibration, and chosen duration.

    Reads the real Scenario.presets keys (``power_pct``, ``boron_ppm``,
    ``rod_worth_pcm``, ``flow_pct``) — never nonexistent ``rod_insertion_pct`` /
    ``coolant_flow_pct`` aliases that would silently fall back to 0/100 defaults.
    """
    presets = sc.presets or {}
    p_pct = float(presets.get("power_pct", 100.0))
    p_mw = (p_pct / 100.0) * float(P_RATED_TH) / 1e6
    b_init = float(meta.get("B_ppm", presets.get("boron_ppm", B_BOC)))
    rod_worth_pcm = float(presets.get("rod_worth_pcm", 0.0))
    flow_pct = float(presets.get("flow_pct", 100.0))
    mdot_start = float(meta.get("mdot_start", MDOT_RATED * flow_pct / 100.0))
    rho_bias_pcm = float(meta.get("rho_bias", 0.0)) * 1e5
    dur_s = float(sc.duration_s)
    if abs(rod_worth_pcm) < 1e-9:
        rod_txt = f"Control rods **{rod_worth_pcm:+.0f} pcm** (withdrawn)"
    else:
        rod_txt = f"Control rods **{rod_worth_pcm:+.0f} pcm** (preset `rod_worth_pcm`)"
    return (
        f"**Fixed HFP scenario preset — {sc.label}** (chosen simulation duration: "
        f"**{dur_s:.0f} s**). Your sidebar sliders are unchanged.\n\n"
        f"- **Initial conditions (`t = 0 s`):** Power **{p_pct:.0f}%** ({p_mw:.0f} MWth) · "
        f"Boron **{b_init:.0f} ppm** · {rod_txt} · "
        f"Coolant flow **{flow_pct:.0f}%** ({mdot_start:,.0f} kg/s)\n"
        f"- **Poison & criticality basis:** Equilibrium Xe-135 (−2,500 pcm, Eq I.2.2) & "
        f"Sm-149 (−700 pcm, Eq I.2.3); `force_critical=True` (`ρ_net(0) = 0 pcm`, `k_eff = 1.00000`) "
        f"using the unified ODE excess calibration (**+{RHO_EXCESS_HFP_BOC_PCM:,.1f} pcm**, "
        f"trim `rho_bias = {rho_bias_pcm:+.1f} pcm`).\n"
        f"- **Event:** {sc.description}"
    )


def scenario_end_state_controls(
    sol: Any,
    meta: dict[str, Any],
    comps_pcm: dict[str, float],
) -> dict[str, Any]:
    """
    Phase D.4 + D.5: Derive all end-of-scenario display quantities strictly from
    the scenario ODE state & drivers (never sidebar sliders).
    """
    t_end = float(sol.t[-1])
    fission_pf = float(floored_fission_power_fraction(sol)[-1])
    fission_W = fission_pf * float(P_RATED_TH)

    decay_f = meta.get("decay_heat_func")
    decay_W = float(decay_f(t_end)) if decay_f is not None else 0.0
    total_W = fission_W + decay_W

    flow_f = meta.get("flow_frac_func")
    if flow_f is not None:
        flow_frac = float(flow_f(t_end))
    else:
        flow_frac = float(
            meta.get("end_flow_frac", float(meta.get("mdot", MDOT_RATED)) / float(MDOT_RATED))
        )

    boron_f = meta.get("boron_func")
    boron_ppm = float(boron_f(t_end)) if boron_f is not None else float(meta.get("B_ppm", B_BOC))

    rod_worth_pcm = float(comps_pcm.get("external", 0.0))
    if rod_worth_pcm < -1e-6:
        rod_frac = float(invert_rod_worth_pcm(rod_worth_pcm))
        rod_insertion_pct = rod_frac * 100.0
        rod_diff_worth = rod_worth_pcm / max(rod_insertion_pct, 1e-6)
        rod_desc = (
            f"Scenario end-state ({rod_worth_pcm:+.0f} pcm, "
            f"~{rod_insertion_pct:.1f}% S-curve insertion)"
        )
    elif rod_worth_pcm > 1e-6:
        rod_frac = 0.0
        rod_insertion_pct = 0.0
        rod_diff_worth = 0.0
        rod_desc = (
            f"Positive rod ejection ({rod_worth_pcm:+.0f} pcm from 0% HFP baseline — "
            "above unrodded S-curve)"
        )
    else:
        rod_frac = 0.0
        rod_insertion_pct = 0.0
        rod_diff_worth = 0.0
        rod_desc = "Scenario end-state — rods withdrawn (0 pcm)"

    return {
        "t_end_s": t_end,
        "fission_power_frac": fission_pf,
        "fission_power_W": fission_W,
        "decay_heat_W": decay_W,
        "total_heat_W": total_W,
        "flow_frac": flow_frac,
        "boron_ppm": boron_ppm,
        "rod_frac": rod_frac,
        "rod_insertion_pct": rod_insertion_pct,
        "rod_worth_pcm": rod_worth_pcm,
        "rod_diff_worth_pcm_per_pct": rod_diff_worth,
        "rod_desc": rod_desc,
    }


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
    """Shared time-axis styling for transient time-series panels.

    Tick spacing includes the right endpoint so a 0–3600 s header is not paired with
    a Plotly auto-tick that stops at 3500 s (R5 blackout cosmetics).
    """
    t0, t1 = float(x_range[0]), float(x_range[1])
    span = max(t1 - t0, 1.0)
    # Prefer a round dtick that lands on t1 (e.g. 600 → 0…3600 for SBO).
    candidates = []
    for n_ticks in (4, 5, 6, 8, 10, 12):
        step = span / n_ticks
        mag = 10 ** int(np.floor(np.log10(max(step, 1e-12))))
        for mult in (1.0, 2.0, 2.5, 5.0, 10.0):
            dt = mag * mult
            if dt <= 0:
                continue
            n = span / dt
            if 3.5 <= n <= 12.5 and abs(n - round(n)) < 1e-9:
                candidates.append(dt)
    dtick = min(candidates) if candidates else span / 6.0
    fig.update_xaxes(
        title_text="Time (s)",
        range=[t0, t1],
        tickmode="linear",
        tick0=t0,
        dtick=dtick,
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
    t_event_s: float | None = None,
    event_label: str | None = None,
) -> None:
    """Hero power chart + drawer charts (Phase 5.4).

    n_ts may be fission power alone (n) or total thermal power (n + decay heat / P_rated)
    depending on the caller. power_label should reflect which quantity is plotted.

    Args:
        t_xmax: upper limit of the shared time axis [s]; None → full simulation span
        t_event_s: scenario/step event time [s] for the vertical marker
        event_label: short label for the event marker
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

    def _mark(fig: go.Figure) -> None:
        if t_event_s is not None and 0.0 <= float(t_event_s) <= _t_plot_max:
            add_event_marker(fig, float(t_event_s), event_label or "Event")

    # ── HERO: Power (full width) ─────────────────────────────────────────────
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
    _mark(fig_power)
    _styled_ts_figure(fig_power, height=320, margin_left=72)
    render_plotly_chart(fig_power, use_container_width=True, key="ts_panel_power")

    # ── Drawers: remaining time-series ───────────────────────────────────────
    with st.expander("Net reactivity", expanded=False):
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
        _mark(fig_rho)
        _styled_ts_figure(fig_rho)
        render_plotly_chart(fig_rho, use_container_width=True, key="ts_panel_rho")

    # ── Drawer: Temperature ──────────────────────────────────────────────────
    with st.expander("Fuel and coolant temperatures", expanded=False):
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
        _mark(fig_dt)
        _styled_ts_figure(fig_dt, height=220)
        fig_dt.update_layout(
            yaxis=dict(
                title_text="Fuel temperature change (°C)",
                range=_minspan_range(
                    _dt_fuel, floor=max(2.0, float(np.max(np.abs(_dt_fuel))) * 0.25)
                ),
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
        render_plotly_chart(fig_dt, use_container_width=True, key="ts_panel_delta_t")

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

    with st.expander("Xenon poison reactivity", expanded=False):
        render_chart_title("Xenon poison reactivity", "chart_rho_xe")
        fig_xe = go.Figure()
        fig_xe.add_trace(go.Scatter(
            x=t_vis, y=xe_vis, mode="lines",
            line=dict(color="#a855f7", width=2.0),
        ))
        _time_xaxis(fig_xe, _x_range)
        _mark(fig_xe)
        fig_xe.update_yaxes(
            title_text="Xenon reactivity (pcm)",
            range=_minspan_range(xe_vis, floor=max(80.0, float(np.ptp(xe_vis)) * 0.35)),
            tickformat=".0f",
        )
        _styled_ts_figure(fig_xe)
        render_plotly_chart(fig_xe, use_container_width=True, key="ts_panel_rho_xe")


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


# Generic user-facing copy only — never interpolate exception/path text (A.6).
USER_SAFE_SOLVE_FAILURE = (
    "Solve failed. Details are available in the application logs."
)


def _user_safe_error(exc: BaseException) -> str:
    """
    Return the fixed user-facing solve-failure message (repair-a / A.6).

    Exception text is intentionally discarded here; callers must log ``exc``
    with ``_LOG.exception`` (or equivalent) for developers.
    """
    _ = exc  # retained for call-site symmetry; never rendered
    return USER_SAFE_SOLVE_FAILURE


def _clear_derived_transient_solution(*, reason: str) -> None:
    """Drop stored ODE results so a failed/stale solve cannot look current."""
    for k in (
        "last_transient_sol",
        "last_transient_meta",
        "last_transient_ode_fp",
        "last_transient_inputs",
    ):
        st.session_state.pop(k, None)
    st.session_state["pwr_solve_failed"] = reason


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
    """Queue a safety scenario without mutating operating-point sliders (R1.3).

    Scenarios integrate from their own HFP preset copy inside the cache layer.
    Sidebar setpoints (boron, power, flow, rods) stay exactly where the learner
    left them; KPIs while the scenario is active are a labelled end-state.
    """
    if key not in SCENARIOS:
        return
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


_PWR_CRIT_SEARCH_MAX: float = 3.0


def _net_rho_pcm_at_power(
    power_frac: float,
    *,
    boron_ppm: float,
    flow_frac: float,
    rod_frac: float,
) -> float:
    """Net reactivity [pcm] at a trial thermal power fraction via ODE snapshot. Eq I.1.1c."""
    snap = ode_steady_snapshot(
        max(0.0, float(power_frac)),
        B_ppm=boron_ppm,
        mdot_kg_s=float(flow_frac) * MDOT_RATED,
        rod_fraction=rod_frac,
        force_critical=False,
    )
    return snap.rho_net_pcm


def _find_critical_power_fraction(
    *,
    boron_ppm: float,
    flow_frac: float,
    rod_frac: float,
) -> tuple[float, bool]:
    """
    Thermal power fraction where ODE net reactivity = 0 (k = 1).

    Thin UI wrapper around ``solvers.short_scale.find_critical_power_fraction``.
    """
    return find_critical_power_fraction(
        B_ppm=float(boron_ppm),
        flow_frac=float(flow_frac),
        rod_fraction=float(rod_frac),
        p_max=_PWR_CRIT_SEARCH_MAX,
    )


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


def _criticality_status_from_rho(rho_pcm: float) -> StatusLevel:
    """
    Decision 3 criticality badge from net reactivity [pcm].

    Delegates to ``reactivity_status_from_rho_pcm`` (TRIP / WARNING / NORMAL /
    SUBCRITICAL / SHUTDOWN). Kept as a thin alias for existing callers.
    """
    return reactivity_status_from_rho_pcm(float(rho_pcm))


def pwr_coefficient_kpi_cards(
    *,
    alpha_D_pcm_C: float,
    mtc_pcm_C: float,
    rod_diff_worth_pcm_per_pct: float,
    rod_desc: str,
) -> list[KPICard]:
    """
    Doppler / MTC / Rod Worth cards — informational (B.6).

    No invented safety thresholds and no fake ``limit 0.00``. Values are
    physics coefficients (Eq I.1.2 / I.1.3 / rod S-curve), not trip setpoints.
    """
    def _coef(label: str, value: float, unit: str, description: str, *,
              help_key: str, dmin: float, dmax: float) -> KPICard:
        return KPICard(
            label=label,
            value=float(value),
            unit=unit,
            limit=0.0,
            warning_threshold=0.0,
            direction="higher_is_safer",
            description=description,
            help_key=help_key,
            display_min=dmin,
            display_max=dmax,
            kind=CardKind.INFORMATIONAL,
            limit_display_label="",  # suppress fake limit 0.00
            show_margin_bar=True,
        )

    return [
        _coef(
            "Doppler Feedback", float(alpha_D_pcm_C), "pcm/°C",
            "Fuel temperature feedback coefficient (Eq I.1.2) — informational, not a trip",
            help_key="alpha_doppler", dmin=-10.0, dmax=2.0,
        ),
        _coef(
            "MTC", float(mtc_pcm_C), "pcm/°C",
            "Moderator temperature coefficient (Eq I.1.3) — informational, not a trip",
            help_key="mtc", dmin=-35.0, dmax=5.0,
        ),
        _coef(
            "Rod Worth", abs(float(rod_diff_worth_pcm_per_pct)), "pcm / 1% ins",
            f"{rod_desc} — differential worth readout (informational, not a trip)",
            help_key="rod_diff_worth",
            dmin=0.0,
            dmax=max(abs(float(rod_diff_worth_pcm_per_pct)) * 1.25, 50.0),
        ),
    ]


def mixed_state_banner_text(
    *,
    commanded_power_frac: float,
    operating_power_frac: float,
    rho_pcm_at_command: float,
    rod_frac: float,
    boron_ppm: float,
    crit_search_capped: bool,
    fuel_temp_implies_full_power: bool = False,
    is_scenario_end_state: bool = False,
) -> str | None:
    """
    Appendix A / Phase B — label commanded-vs-operating mixed or invalid states.

    B.6: gated to the operating snapshot only — scenario end states must not
    raise this banner (scenario KPIs already describe a transient end-state).

    Returns a visible banner string when cards/temps/ρ/operating power do not
    describe one coherent state; otherwise None.
    """
    if is_scenario_end_state:
        return None
    reasons: list[str] = []
    # Supercritical at a commanded mid-power point (P50-like ~+1224 pcm).
    if commanded_power_frac < 0.95 and rho_pcm_at_command > 200.0:
        reasons.append(
            f"commanded power {commanded_power_frac * 100:.0f}% with "
            f"ρ ≈ {rho_pcm_at_command:+.0f} pcm (supercritical at the commanded point)"
        )
    if (
        fuel_temp_implies_full_power
        and operating_power_frac < 0.05
        and rod_frac >= 0.25
    ):
        reasons.append(
            f"rods at {rod_frac * 100:.0f}% with full-power-like temperatures while "
            f"operating power is {operating_power_frac * 100:.0f}%"
        )
    if boron_ppm <= 0.0 and crit_search_capped:
        reasons.append(
            "boron at 0 ppm with critical-search capped — reactivity/power story is mixed"
        )
    if (
        abs(commanded_power_frac - operating_power_frac) > 0.02
        and abs(rho_pcm_at_command) > 200.0
        and operating_power_frac < commanded_power_frac * 0.98
    ):
        reasons.append(
            f"operating power {operating_power_frac * 100:.0f}% ≠ commanded "
            f"{commanded_power_frac * 100:.0f}% while ρ ≈ {rho_pcm_at_command:+.0f} pcm"
        )
    if not reasons:
        return None
    return (
        "**Mixed / invalid commanded-versus-operating state.** "
        + "; ".join(reasons)
        + ". Cards below describe this mixed state — not a single steady operating point."
    )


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
    Net electrical output [MWe]. SPEC I.2.5a-c.

    Thin UI wrapper around models.pwr.efficiency.plant_electrical_mwe — the
    single electrical-power definition for Transient and Compare (Phase 5.5).
    """
    return plant_electrical_mwe(
        power_frac,
        flow_frac,
        outlet_temp_C,
        eta_thermal,
        eta_sg_factor=eta_sg_factor,
    )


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
    Footer text for the electrical-power KPI (Decision 4 — informational).

    Status is always None: electrical has no safety badge. Criticality lives on
    the ρ / k_eff cards.
    """
    _ = crit_search_capped  # retained for call-site compatibility
    if supercritical:
        return (
            f"Supercritical at {power_pct}% command — critical power "
            f"{crit_power_frac * 100:.0f}% rated (+{rho_pcm:.0f} pcm excess); "
            f"electrical is informational (not a safety limit)",
            None,
        )
    if operating_power_frac < power_frac * 0.98:
        return (
            f"Critical power {crit_power_frac * 100:.0f}% — limited by boron/rods "
            f"({power_pct}% commanded); electrical is informational",
            None,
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


def invert_rod_s_curve(rod_worth_pcm_val: float) -> float:
    """Invert S-curve rod worth → insertion fraction. Eq I.1.1c (models.pwr.rods)."""
    return invert_rod_worth_pcm(rod_worth_pcm_val)


def render_transient_tab(inputs: dict[str, Any]) -> None:
    """
    Render the Transient tab — live snapshot KPIs plus auto-run 300 s kinetics charts.

    Snapshot KPIs come from the ODE twin only (``ode_steady_snapshot`` / end-of-transient
    ``reactivity_components``). The 300 s short-scale ODE re-runs when ODE-relevant
    sliders change. Safety-scenario buttons load precomputed solutions and take
    precedence until the next slider change.

    Args:
        inputs: Sidebar snapshot — keys: power_pct, rod_insertion_pct, boron_ppm, coolant_flow_pct.
    """
    if not inputs:
        st.info("Select PWR reactor and Transient view in the sidebar.")
        return

    power_frac: float = inputs["power_pct"] / 100.0
    rod_insertion_pct: float = float(inputs.get("rod_insertion_pct", 0.0))
    rod_frac: float = rod_insertion_pct / 100.0
    rod_worth_pcm: float = rod_s_curve_worth_pcm(rod_frac)
    boron_ppm: float = float(inputs["boron_ppm"])
    flow_frac: float = inputs["coolant_flow_pct"] / 100.0
    eta_thermal: float = float(inputs.get("eta_thermal", 0.33))
    mdot = flow_frac * MDOT_RATED

    # Phase C — domain check uses commanded power / flow (before algebraic KPIs).
    _domain = pwr_steady_domain_status(power_frac, flow_frac)

    # Load pending scenario before KPIs so tiles share the ODE trajectory.
    # Scenarios run on their own preset copy — operating sliders are untouched (R1.3).
    _pending = st.session_state.get("pending_scenario")
    if _pending:
        _sc = SCENARIOS[_pending]
        try:
            _sc_t0 = time.perf_counter()
            _sc_entry = get_cached_scenario(_pending, st.session_state)
            _sc_elapsed_ms = (time.perf_counter() - _sc_t0) * 1000.0
            _sc_meta_base = scenario_run_meta(_sc_entry, _sc)
            # Lock fingerprint to the *current operating* inputs so a later
            # slider change clears the scenario without having rewritten them.
            _sc_inputs = {
                "power_pct": int(inputs["power_pct"]),
                "rod_insertion_pct": float(inputs.get("rod_insertion_pct", 0.0)),
                "boron_ppm": float(inputs["boron_ppm"]),
                "coolant_flow_pct": int(inputs["coolant_flow_pct"]),
            }
            st.session_state["last_transient_sol"] = _sc_entry.sol
            st.session_state["last_transient_inputs"] = _sc_inputs
            st.session_state["last_transient_ode_fp"] = _ode_input_fingerprint(_sc_inputs)
            st.session_state["last_transient_meta"] = {
                **_sc_meta_base,
                "elapsed_ms": _sc_elapsed_ms,
                "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
                "is_scenario_end_state": True,
            }
            _set_active_scenario(_pending)
            st.session_state["pending_scenario"] = None
            st.session_state.pop("pwr_solve_failed", None)
            _cache_note = " (cached)" if _sc_entry.from_cache else ""
            st.success(
                f"Scenario '{_scenario_label(_sc)}' loaded in {_sc_elapsed_ms:.0f} ms{_cache_note} "
                f"(chosen duration: {_sc.duration_s:.0f} s) — KPIs show the transient end-state; "
                f"your sidebar sliders are unchanged."
            )
        except (RuntimeError, ValueError, OSError, KeyError) as _sc_exc:
            _LOG.exception("Scenario load failed")
            st.error(
                f"{_user_safe_error(_sc_exc)} Previous results were cleared."
            )
            st.session_state["pending_scenario"] = None
            _set_active_scenario(None)
            _clear_derived_transient_solution(reason="scenario_load_failed")
        except Exception as _sc_exc:  # unexpected — still generic + clear
            _LOG.exception("Scenario load failed (unexpected)")
            st.error(
                f"{_user_safe_error(_sc_exc)} Previous results were cleared."
            )
            st.session_state["pending_scenario"] = None
            _set_active_scenario(None)
            _clear_derived_transient_solution(reason="scenario_load_failed")

    # Phase 5.10 rule: after a scenario load, any slider change clears the scenario
    # so KPI tiles + ledger always share ONE state (never scenario temps with
    # slider-derived MWe/DNBR, or a stale scenario after the user retunes).
    _fp_now = _ode_input_fingerprint(inputs)
    if _active_scenario() is not None:
        _fp_locked = st.session_state.get("last_transient_ode_fp")
        if _fp_locked is not None and _fp_now != _fp_locked:
            _set_active_scenario(None)
            st.info(
                "Scenario cleared — operating point follows the sidebar sliders."
            )

    if st.session_state.get("pwr_solve_failed") and _active_scenario() is None:
        st.warning(
            "Operating snapshot unavailable after a failed solve — "
            "adjust inputs or Restore default sliders, then retry."
        )

    # Prefer end-of-scenario ODE state when a scenario is active; otherwise
    # the ODE-equilibrium snapshot at commanded sliders.
    _meta_ts = st.session_state.get("last_transient_meta")
    _sol_ts = st.session_state.get("last_transient_sol")
    _use_sol_kpis = (
        _sol_ts is not None
        and _meta_ts is not None
        and _active_scenario() is not None
        and not _meta_ts.get("solve_failed")
    )

    # Phase C — invalid domain (no scenario): hide KPI faces + slider ODE.
    if (not _use_sol_kpis) and (not _domain.valid):
        render_chart_title("Operating snapshot", "kpi_strip")
        st.warning(invalid_domain_banner_markdown(_domain))
        _eta_ban = eta_above_carnot_banner(eta_thermal)
        if _eta_ban:
            st.warning(_eta_ban)
        st.info(
            "Sidebar inputs and Restore remain available. "
            "Algebraic KPIs and the 300 s slider ODE are suppressed until the "
            "commanded power/flow point is back inside the single-phase domain."
        )
        _clear_derived_transient_solution(reason="invalid_steady_domain")
        # Still offer safety scenarios (fixed HFP presets).
        st.divider()
        render_chart_title("Safety scenarios", "safety_scenarios")
        _sc_cols = st.columns(5)
        for _col, (_sc_key, _sc_btn) in zip(_sc_cols, SCENARIOS.items()):
            with _col:
                st.button(
                    _scenario_label(_sc_btn),
                    key=f"btn_scenario_{_sc_key}",
                    on_click=_apply_scenario,
                    args=(_sc_key,),
                    help=f"{_sc_btn.description} (Chosen duration: {_sc_btn.duration_s:.0f} s)",
                    use_container_width=True,
                )
        return

    try:
        if _use_sol_kpis:
            comps_dk = snapshot_from_ode_result(
                _sol_ts,
                rho_bias=float(_meta_ts["rho_bias"]),
                B_ppm=float(_meta_ts.get("B_ppm", boron_ppm)),
                rho_ext_func=_meta_ts.get("rho_ext_func"),
                boron_func=_meta_ts.get("boron_func"),
                t_idx=-1,
            )
            comps = {k: float(v) * 1e5 for k, v in comps_dk.items()}
            _sc_end = scenario_end_state_controls(_sol_ts, _meta_ts, comps)
            T_fuel_avg = float(_sol_ts.y[IDX_TFUEL, -1])
            T_outlet = float(_sol_ts.y[IDX_TCOOL, -1])
            delta_T = T_outlet - float(T_INLET)
            T_cool_avg = T_outlet - delta_T / 2.0
            # Phase D.4/D.5: scenario end-state uses floored fission + decay heat and actual end flow.
            operating_power_frac = float(_sc_end["fission_power_frac"])
            flow_frac_kpi = float(_sc_end["flow_frac"])
            _supercritical = False
            crit_power_frac = operating_power_frac
            _crit_search_capped = False
        else:
            _sc_end = None
            snap = ode_steady_snapshot(
                power_frac,
                B_ppm=boron_ppm,
                mdot_kg_s=mdot,
                rod_fraction=rod_frac,
                force_critical=False,
            )
            comps = snap.comps_pcm()
            T_fuel_avg = snap.T_fuel_C
            T_outlet = snap.T_cool_C
            delta_T = T_outlet - float(T_INLET)
            T_cool_avg = T_outlet - delta_T / 2.0
            crit_power_frac, _crit_search_capped = find_critical_power_fraction(
                B_ppm=boron_ppm,
                flow_frac=flow_frac,
                rod_fraction=rod_frac,
            )
            operating_power_frac, _supercritical = _operating_power_fraction(
                power_frac, crit_power_frac,
            )
            flow_frac_kpi = flow_frac
    except (RuntimeError, ValueError, ZeroDivisionError, OSError) as _snap_exc:
        # R1.1 / repair-a A.6: generic user message only; details in logs.
        _LOG.exception("Operating snapshot failed")
        st.error(
            f"{_user_safe_error(_snap_exc)} "
            "Check power, flow, and boron; try Restore default sliders."
        )
        _clear_derived_transient_solution(reason="snapshot_failed")
        return
    except Exception as _snap_exc:
        _LOG.exception("Operating snapshot failed (unexpected)")
        st.error(
            f"{_user_safe_error(_snap_exc)} "
            "Check power, flow, and boron; try Restore default sliders."
        )
        _clear_derived_transient_solution(reason="snapshot_failed")
        return

    st.session_state.pop("pwr_solve_failed", None)

    # Phase D.4: scenario total heat = floored fission + decay heat; steady = operating fission.
    if _use_sol_kpis and _sc_end is not None:
        _decay_W = float(_sc_end["decay_heat_W"])
        _total_heat_W = float(_sc_end["total_heat_W"])
        _thermal_W_kpi = float(_sc_end["fission_power_W"])
        _total_power_frac_kpi = _total_heat_W / float(P_RATED_TH)
        _dnbr_T_outlet = T_outlet
        _dnbr_q_linear = _total_power_frac_kpi * _Q_LINEAR_RATED_KW_M
        _dnbr_desc = (
            f"Scenario end-state · actual flow {flow_frac_kpi * 100:.0f}% · "
            f"total heat (fission+decay) {_total_heat_W / 1e6:.2f} MWth"
        )
    else:
        _decay_W = 0.0
        _thermal_W_kpi = operating_power_frac * float(P_RATED_TH)
        _total_heat_W = _thermal_W_kpi
        _total_power_frac_kpi = operating_power_frac
        _dnbr_T_outlet = _outlet_temp_from_power(_thermal_W_kpi, flow_frac_kpi)
        _dnbr_q_linear = operating_power_frac * _Q_LINEAR_RATED_KW_M
        _dnbr_desc = (
            f"Operating · flow {flow_frac_kpi * 100:.0f}% · "
            f"heat {_total_heat_W / 1e6:.2f} MWth (project envelope)"
        )

    q_linear_kW_m = _dnbr_q_linear
    T_clad = clad_outer_surface_temp(q_linear_kW_m, T_outlet).value

    rho_pcm: float = float(comps["total"])
    k_eff: float = _k_eff_from_rho_pcm(rho_pcm)
    _crit_kpi_status: StatusLevel = _criticality_status_from_rho(rho_pcm)
    _boron_flag, _boron_reason = boron_prompt_excursion(
        rho_pcm=rho_pcm,
        crit_search_capped=bool(_crit_search_capped),
        supercritical=bool(_supercritical),
    )

    # Ledger invariant (ODE key set — same as plotted bars incl. void): bars sum to total within 1 pcm.
    _comp_labels, _comp_keys, _comp_values = build_pwr_reactivity_ledger_items(comps)
    _ledger_gap = abs(sum(_comp_values) - comps["total"])
    if _ledger_gap > 1.0:
        st.error(
            f"⚠ Reactivity ledger consistency FAILED: "
            f"bar-chart sum differs from net reactivity by {_ledger_gap:.2f} pcm. "
            f"This is a physics-model bug — please report it."
        )

    T_outlet_kpi: float = (
        T_outlet if _use_sol_kpis
        else _outlet_temp_from_power(_thermal_W_kpi, flow_frac_kpi)
    )
    # Scenario end-states never convert decay heat into turbine MWe — electrical is N/A.
    mwe: float = 0.0 if _use_sol_kpis else _electric_mwe(
        operating_power_frac,
        flow_frac_kpi,
        T_outlet_kpi,
        eta_thermal,
    )
    _sc_key_for_cl = None
    if _use_sol_kpis:
        _sc_key_for_cl = (_meta_ts or {}).get("scenario_key") or (
            _active_scenario()
        )
    _dnbr_card = dnbr_card_for_state(
        flow_frac=flow_frac_kpi,
        T_outlet_C=_dnbr_T_outlet,
        total_heat_W=_total_heat_W,
        q_linear_kW_m=_dnbr_q_linear,
        G_rated=_G_RATED_KG_M2S,
        description=_dnbr_desc,
        is_scenario_end_state=bool(_use_sol_kpis),
        scenario_key=str(_sc_key_for_cl) if _sc_key_for_cl else None,
        prompt_or_capped=bool(_boron_flag) and (not _use_sol_kpis),
        prompt_reason=_boron_reason if _boron_flag else None,
    )
    _cl_card = centerline_card_for_state(
        is_scenario_end_state=bool(_use_sol_kpis),
        scenario_key=str(_sc_key_for_cl) if _sc_key_for_cl else None,
        power_frac=operating_power_frac,
        T_cool_C=float(T_outlet),
        domain_valid=_domain.valid,
        commanded_power_frac=power_frac,
        T_fuel_avg_C=float(T_fuel_avg),
        prompt_or_capped=bool(_boron_flag) and (not _use_sol_kpis),
        prompt_reason=_boron_reason if _boron_flag else None,
    )

    # ─────────────────────────────────────────────────────────────────────────
    # SECTION 1 — Phase 5.2 KPI set (value / limit / status)
    # k-eff · net ρ · MWe · DNBR · fuel avg · coolant avg · pressure · Xe worth
    # ─────────────────────────────────────────────────────────────────────────
    if _use_sol_kpis:
        _sc_active = _active_scenario()
        _sc_lbl = _scenario_label(_sc_active) if _sc_active else "scenario"
        render_chart_title(
            "Transient end-state snapshot",
            "kpi_strip",
            subtitle=(
                f"{_sc_lbl} — KPIs are the ODE end-state of the scenario, "
                f"not the sidebar operating setpoint."
            ),
        )
        if _sc_active is not None and _meta_ts is not None:
            st.info(scenario_preset_disclosure_markdown(_sc_active, _meta_ts))
    else:
        render_chart_title("Operating snapshot", "kpi_strip")

    # Phase C — zero-power explainer conditioned on actual ρ sign / state.
    if (not _use_sol_kpis) and power_frac <= 0.0:
        st.info(
            zero_power_explainer_text(
                rho_pcm=rho_pcm,
                k_eff=k_eff,
                boron_ppm=boron_ppm,
                rod_frac=rod_frac,
                T_fuel_C=float(T_fuel_avg),
            )
        )

    _eta_ban = eta_above_carnot_banner(eta_thermal)
    if _eta_ban and (not _use_sol_kpis):
        st.warning(_eta_ban)

    if (not _use_sol_kpis) and _boron_flag:
        st.warning(f"**Reactivity / boron validity.** {_boron_reason}")
    _nameplate_mwe = float(P_RATED_ELEC) / 1e6
    if _use_sol_kpis and _sc_end is not None:
        # Decay heat stays in the thermal state; it must not become turbine output.
        _elec_card = make_informational_card(
            "Electrical power",
            0.0,
            "MWe",
            (
                "N/A — turbine/load state not modelled. "
                f"Total thermal {_total_heat_W / 1e6:.1f} MWth "
                f"(fission {_thermal_W_kpi / 1e6:.1f} + decay {_decay_W / 1e6:.1f} MWth) · "
                f"actual flow {flow_frac_kpi * 100:.0f}%."
            ),
            display_max=electric_power_display_max_mwe(P_RATED_TH),
            help_key="electrical_power",
            show_margin_bar=False,
            reference_value=_nameplate_mwe,
            value_override="N/A",
        )
    else:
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
        _ = _elec_status  # Decision 4: electrical has no safety badge
        _elec_desc = (
            f"{_elec_desc} · operating at η={eta_thermal:.0%} "
            f"(nameplate {_nameplate_mwe:.0f} MWe / rated {float(P_RATED_TH)/1e6:.0f} MWth)"
        )
        _elec_card = make_electrical_power_card(
            max(0.0, float(mwe)),
            nameplate_mwe=_nameplate_mwe,
            eta_thermal=eta_thermal,
            description=_elec_desc,
            display_max=electric_power_display_max_mwe(P_RATED_TH),
            compact=False,
            show_footer=True,
        )
    rho_xe_pcm = float(comps.get("xenon", 0.0))
    P_mpa = primary_pressure_mpa(T_cool_avg)

    _rod_frac = float(inputs.get("rod_insertion_pct", 0.0)) / 100.0
    _fuel_full_power_like = (
        operating_power_frac < 0.05
        and _rod_frac >= 0.25
        and float(T_fuel_avg) >= 500.0
    )
    _is_scenario_kpis = bool(
        _use_sol_kpis or (_meta_ts or {}).get("is_scenario_end_state")
    )
    _mixed = mixed_state_banner_text(
        commanded_power_frac=power_frac,
        operating_power_frac=operating_power_frac,
        rho_pcm_at_command=rho_pcm,
        rod_frac=_rod_frac,
        boron_ppm=float(inputs.get("boron_ppm", 0.0)),
        crit_search_capped=_crit_search_capped,
        fuel_temp_implies_full_power=_fuel_full_power_like,
        is_scenario_end_state=_is_scenario_kpis,
    )
    if _mixed:
        st.warning(_mixed)

    kpi_cards: list[KPICard] = [
        make_keff_card(k_eff, status_override=_crit_kpi_status),
        make_reactivity_card(rho_pcm, status_override=_crit_kpi_status),
        _elec_card,
        _dnbr_card,
        _cl_card,
    ]

    kpi_cards.extend([
        KPICard(
            "Fuel average temp",
            T_fuel_avg,
            "°C",
            limit=FUEL_MELT_TEMP_C,
            warning_threshold=FUEL_MELT_TEMP_C * 0.9,
            direction="lower_is_safer",
            description=(
                "Pellet-average ODE thermal node (Eq I.1.4a) — not peak/centerline; "
                "melt figure is a reference only (not a safety badge for average fuel)"
            ),
            help_key="t_fuel_average",
            kind=CardKind.PERFORMANCE,
            limit_display=FUEL_MELT_TEMP_C,
            limit_display_label="melt ref",
        ),
        KPICard(
            "Coolant average temp",
            T_cool_avg,
            "°C",
            limit=SAT_TEMP_PRIMARY_C,
            warning_threshold=SAT_TEMP_PRIMARY_C - 15.0,
            direction="lower_is_safer",
            description=(
                f"Bulk average of inlet {T_INLET:.0f} °C and outlet {T_outlet:.0f} °C — "
                f"saturation compare belongs on outlet/hot channel, not this average"
            ),
            help_key="t_coolant_outlet",
            kind=CardKind.PERFORMANCE,
            limit_display=SAT_TEMP_PRIMARY_C,
            limit_display_label="T_sat ref",
        ),
        make_informational_card(
            "Pressurizer pressure · passive",
            P_mpa,
            "MPa",
            (
                "Passive / display-only readout — follows coolant average; "
                "anchored 15.51 MPa at rated T. Not a hydraulics solve; "
                "PORV/trip setpoints not modelled here."
            ),
            display_max=17.5,
            help_key="primary_pressure",
            reference_value=15.51,
        ),
        KPICard(
            "Xenon worth",
            rho_xe_pcm,
            "pcm",
            limit=-float(XENON_PEAK_POISON_PCM),
            warning_threshold=-2800.0,
            direction="higher_is_safer",
            description=(
                "Xe-135 reactivity from the ODE ledger (Eq I.1.5c). "
                "Post-shutdown peak ≈ −4754 pcm; project envelope to "
                f"−{XENON_PEAK_POISON_PCM:.0f} pcm (illustrative band)."
            ),
            help_key="xenon_worth",
            display_min=-float(XENON_PEAK_POISON_PCM),
            display_max=0.0,
            kind=CardKind.PERFORMANCE,
            limit_display=-float(XENON_PEAK_POISON_PCM),
            limit_display_label="project envelope",
        ),
    ])

    render_kpi_grid(kpi_cards, cols_desktop=4, compact=True)

    # Net reactivity component breakdown sits with the KPIs (Phase 5.2 + Phase D.3 incl. Void)
    render_chart_title("Reactivity ledger", "reactivity_chart")
    _bar_colors = [_COL_CYAN if v <= 0 else _COL_NORMAL for v in _comp_values]

    fig_ledger = go.Figure(go.Bar(
        x=_comp_values,
        y=_comp_labels,
        orientation="h",
        marker_color=_bar_colors,
        text=[f"{v:+.0f}" for v in _comp_values],
        textposition="auto",
        textfont=dict(color=COLORS["text"], size=11),
    ))
    fig_ledger.update_layout(
        xaxis_title="Reactivity (pcm)",
        xaxis=dict(
            zeroline=True,
            zerolinecolor=COLORS["border"],
            zerolinewidth=2,
        ),
        yaxis=dict(autorange="reversed"),
        margin=dict(t=28, b=40, l=10, r=10),
        title=dict(
            text=f"Net ρ = {rho_pcm:+.0f} pcm  ·  k-eff = {k_eff:.5f}",
            font=dict(size=12, color=COLORS["text"]),
        ),
    )
    apply_plotly_theme(fig_ledger, height=340)
    render_plotly_chart(fig_ledger, use_container_width=True, key="pwr_reactivity_ledger")

    st.divider()

    # ─────────────────────────────────────────────────────────────────────────
    # SECTION 3 — Reactor physics coefficients (Phase D.4: scenario state when active)
    # ─────────────────────────────────────────────────────────────────────────
    render_chart_title("Reactivity coefficients", "coefficients_section")

    if _use_sol_kpis and _sc_end is not None:
        _boron_disp = float(_sc_end["boron_ppm"])
        _rod_frac_disp = float(_sc_end["rod_frac"])
        _rod_pct_disp = float(_sc_end["rod_insertion_pct"])
        _rod_worth_disp = float(_sc_end["rod_worth_pcm"])
        rod_diff_worth = float(_sc_end["rod_diff_worth_pcm_per_pct"])
        rod_desc = str(_sc_end["rod_desc"])
    else:
        _boron_disp = float(boron_ppm)
        _rod_frac_disp = float(rod_frac)
        _rod_pct_disp = float(rod_insertion_pct)
        _rod_worth_disp = float(rod_worth_pcm)
        if _rod_pct_disp < 0.01:
            rod_diff_worth = 0.0
            rod_desc = "Fully withdrawn — no incremental worth"
        else:
            rod_diff_worth = _rod_worth_disp / _rod_pct_disp
            rod_desc = "Average worth per 1% insertion at this position"

    # Live α_D / MTC from the ODE kinetics helpers (same path as the twin).
    alpha_D_pcm_C = float(alpha_doppler_pcm_C(T_fuel_avg))
    mtc_pcm_C = float(alpha_mod_pcm_C(_boron_disp, T_mod_C=T_outlet))

    coef_cards = pwr_coefficient_kpi_cards(
        alpha_D_pcm_C=alpha_D_pcm_C,
        mtc_pcm_C=mtc_pcm_C,
        rod_diff_worth_pcm_per_pct=rod_diff_worth,
        rod_desc=rod_desc,
    )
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
    # Scenarios are loaded at the top of this tab (before KPIs). Here: re-solve
    # the 300 s ODE when slider inputs change and no scenario is active.
    # ─────────────────────────────────────────────────────────────────────────
    _suppress_ode = should_suppress_slider_ode(_domain, boron_validity=_boron_flag)
    if _active_scenario() is None and _suppress_ode:
        st.info(
            "300 s slider ODE suppressed — operating point is outside the valid "
            "steady domain and/or a boron/reactivity excursion. Adjust inputs or "
            "run a safety scenario (fixed HFP preset)."
        )
        _clear_derived_transient_solution(reason="ode_suppressed_validity")
    elif _active_scenario() is None:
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
            except (RuntimeError, ValueError, ZeroDivisionError, OSError) as _exc:
                # R1.1 / repair-a A.6: generic user message; details in logs.
                _LOG.exception("Transient integration failed")
                st.error(
                    f"{_user_safe_error(_exc)} Previous trajectory was cleared."
                )
                _clear_derived_transient_solution(reason="integration_failed")
            except Exception as _exc:
                _LOG.exception("Transient integration failed (unexpected)")
                st.error(
                    f"{_user_safe_error(_exc)} Previous trajectory was cleared."
                )
                _clear_derived_transient_solution(reason="integration_failed")

    # ─────────────────────────────────────────────────────────────────────────
    # SECTION 5 — Hero time-series (full width) + drawers for secondary charts
    # ─────────────────────────────────────────────────────────────────────────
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
        _n_ts = floored_fission_power_fraction(_sol_ts)
        _rho_pcm_ts = _rho_dict["total"] * 1e5
        _T_fuel_ts = _sol_ts.y[IDX_TFUEL]
        _T_cool_ts = _sol_ts.y[IDX_TCOOL]
        _rho_xe_pcm = -K_XE * _sol_ts.y[IDX_XE] * 1e5  # Eq I.1.5c in pcm

        # Add decay-heat floor to displayed power when the scenario provides it.
        # Phase D.5: fission power floored consistently at 0 via floored_fission_power_fraction.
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

        # Phase 5.4 / D.5 — chart window equals the chosen simulation duration
        _sim_t_end = float(_t[-1])
        _t_xmax = _sim_t_end
        _evt = (
            float(getattr(_active_sc, "t_event_s", 0.0) or 0.0)
            if _active_sc is not None
            else None
        )
        _evt_label = _scenario_name if _evt is not None and _evt > 0.0 else None

        _time_sub = f"0–{_sim_t_end:.0f} s (chosen duration)"
        _ts_subtitle = f"{_scenario_name} · {_time_sub}" if _scenario_name else _time_sub
        render_chart_title(
            "Transient time series",
            "transient_timeseries",
            subtitle=_ts_subtitle,
        )

        _render_transient_timeseries_panels(
            _t,
            _n_display,
            _rho_pcm_ts,
            _T_fuel_ts,
            _T_cool_ts,
            _rho_xe_pcm,
            scenario_name=_scenario_name,
            power_label=_pwr_label,
            t_xmax=_t_xmax,
            t_event_s=_evt if _evt and _evt > 0.0 else None,
            event_label=_evt_label,
        )
        if _active_sc:
            render_chart_title(
                "Scenario outcome",
                "scenario_expected",
                subtitle=_active_sc.expected,
            )
    else:
        st.info(blurb("transient_timeseries_empty"))

    # ── Drawers: axial flux + rod S-curve (Phase 5.4 / D.4 scenario-state aware) ──
    # APPROXIMATION: teaching shape only — not a SPEC equation.
    with st.expander("Axial flux shape & rod worth curve", expanded=False):
        _H = float(ACTIVE_FUEL_HEIGHT_M)
        _f_ax = float(_rod_frac_disp)
        _z, _phi_bare, _phi_actual, _z_tip, _ao = axial_flux_shape(_f_ax, _H)
        _sol_ax = st.session_state.get("last_transient_sol")
        _n_frac_ax: float = (
            float(floored_fission_power_fraction(_sol_ax)[-1]) if _sol_ax is not None else 1.0
        )
        _phi_peak_ax = max(float(_phi_actual.max()), 1e-10)
        _phi_plot = _phi_actual / _phi_peak_ax * _n_frac_ax
        _phi_ref = _phi_bare / max(float(_phi_bare.max()), 1e-10) * _n_frac_ax

        fig_flux = go.Figure()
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
        if _f_ax > 0.01:
            fig_flux.add_trace(go.Scatter(
                x=_phi_ref, y=_z, name="Unrodded reference",
                mode="lines",
                line=dict(color=_COL_MUTED, width=1, dash="dash"),
            ))
        fig_flux.add_trace(go.Scatter(
            x=_phi_plot, y=_z,
            name=f"Current flux  (tilt {_ao:+.3f})",
            mode="lines",
            line=dict(color=_COL_CYAN, width=2.5),
            fill="tozerox",
            fillcolor="rgba(79,209,237,0.10)",
        ))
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
            legend=dict(x=0.05, y=0.12, font=dict(size=9, color=_COL_MUTED),
                        bgcolor="rgba(0,0,0,0)"),
        )
        apply_plotly_theme(fig_flux, height=370)
        # Theme resets margins — restore room for the y-axis title (R5 clip fix).
        fig_flux.update_layout(margin=dict(t=44, b=48, l=72, r=24))
        render_chart_title(
            "Axial flux shape",
            "axial_flux",
            subtitle=f"Power tilt AO = {_ao:+.3f}",
        )
        render_plotly_chart(fig_flux, use_container_width=True, key="pwr_axial_flux")

        _f_arr = np.linspace(0.0, 1.0, 101)
        _w_arr = np.array([rod_s_curve_worth_pcm(float(f)) for f in _f_arr])
        fig_sc = go.Figure()
        fig_sc.add_trace(go.Scatter(
            x=_f_arr * 100.0, y=_w_arr,
            mode="lines",
            line=dict(color=_COL_CYAN, width=2),
            showlegend=False,
        ))
        if _rod_worth_disp <= 1e-6:
            fig_sc.add_trace(go.Scatter(
                x=[_rod_pct_disp], y=[_rod_worth_disp],
                mode="markers",
                marker=dict(color="#3dd68c", size=10, symbol="circle"),
                showlegend=False,
                hovertemplate=(
                    f"Insertion: {_rod_pct_disp:.1f} %<br>"
                    f"Worth: {_rod_worth_disp:+.0f} pcm<extra></extra>"
                ),
            ))
        else:
            fig_sc.add_annotation(
                x=0.0, y=0.0,
                text=f"Ejected rod: {_rod_worth_disp:+.0f} pcm (above unrodded S-curve)",
                showarrow=True, arrowhead=2, ax=40, ay=-24,
                font=dict(color="#f3a033", size=10),
            )
        fig_sc.update_layout(
            xaxis_title="Rod insertion (%)",
            yaxis_title="Rod reactivity worth (pcm)",
            margin=dict(t=20, b=36, l=48, r=8),
            showlegend=False,
        )
        apply_plotly_theme(fig_sc, height=200)
        render_chart_title("Control rod worth curve", "rod_worth_curve")
        render_plotly_chart(fig_sc, use_container_width=True, key="pwr_rod_scurve")
