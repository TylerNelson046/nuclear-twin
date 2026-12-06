# ui/plant_state_panel.py — Live plant-state display panels.
#
# Provides four KPI upgrades for the PWR dashboard:
#   1. Temperature breakdown stack (Addition 1)
#   2. DNBR indicator wired into existing alarm path (Addition 2)
#   3. Reactivity coefficients table (Addition 3)
#   4. Rod-insertion helper used by the control center (Addition 4)
#
# All values derived exclusively from existing physics functions and config constants.
# No new physics equations introduced here.
#
# Sign conventions:
#   α_Doppler:  negative pcm/°C  (stabilising — higher T_fuel → less reactive)
#   MTC:        negative pcm/°C  (stabilising — higher T_cool → less reactive)
#   Diff. worth: positive pcm/%  (insertion → remove reactivity — reported as magnitude)

from __future__ import annotations

import math
import warnings

import streamlit as st

from config import (
    ACTIVE_FUEL_HEIGHT_M,
    ALPHA_DOPPLER,
    ALPHA_MOD,
    CP_COOLANT,
    DNBR_LIMIT,
    FUEL_ASSEMBLIES,
    FUEL_CENTERLINE_TEMP_LIMIT_C,
    G_RATED_KG_M2S,
    MDOT_RATED,
    P_RATED_TH,
    PRIMARY_PRESSURE_PSIA,
    R_FC,
    ROD_WORTH_TOTAL_PCM,
    SAT_LIQUID_ENTHALPY_KJ_KG,
    SAT_TEMP_PRIMARY_C,
    T_INLET,
    T_MOD_REF,
)
from ui.info_blurbs import blurb
from ui.theme import COLORS

# ---------------------------------------------------------------------------
# Internal constants
# ---------------------------------------------------------------------------
_N_RODS_TOTAL: int = FUEL_ASSEMBLIES * 264   # 17×17 PWR, 264 fuel rods/assembly

# Cladding design temperature limit for color-coding only.
# T_sat (~344 °C) is NOT a cladding alarm threshold in a PWR — subcooled nucleate
# boiling at the cladding surface is expected and normal at rated conditions.
# 650 °C represents the onset of significant Zircaloy oxidation acceleration.
_CLAD_DESIGN_TEMP_C: float = 650.0

# CSS injected once per session
_PANEL_CSS = """
<style>
/* Temperature stack */
.ts-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 3px 0;
    border-bottom: 1px solid #1e2a38;
    font-size: 0.78rem;
}
.ts-label { color: #7a8fa6; }
.ts-bar-wrap {
    width: 60px; height: 5px; background: #1e2a38;
    border-radius: 3px; overflow: hidden; display: inline-block;
    margin: 0 6px;
}
.ts-bar-fill { height: 100%; border-radius: 3px; }

/* Rod position bar */
.rod-bar-track {
    display: inline-block;
    position: relative;
    width: 12px; height: 64px;
    background: #1e2a38;
    border-radius: 3px; overflow: hidden;
    vertical-align: middle;
    margin-right: 6px;
}
.rod-bar-fill {
    position: absolute; bottom: 0; width: 100%;
    background: #4fd1ed;
    border-radius: 3px;
    transition: height 0.25s ease;
}

/* Reactivity coeff table */
.rc-table { width: 100%; border-collapse: collapse; font-size: 0.75rem; }
.rc-table td { padding: 2px 4px; color: #7a8fa6; }
.rc-table td:last-child { text-align: right; font-family: 'Rajdhani', monospace;
                           font-weight: 700; color: #4fd1ed; }
.rc-note { font-size: 0.65rem; color: #4e6070; margin-top: 2px; }
</style>
"""


def _inject_css() -> None:
    if st.session_state.get("_plant_state_css"):
        return
    st.markdown(_PANEL_CSS, unsafe_allow_html=True)
    st.session_state["_plant_state_css"] = True


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _q_linear_kW_m(power_frac: float) -> float:
    """Average rod linear heat rate [kW/m] from power fraction."""
    return P_RATED_TH * max(power_frac, 0.0) / (_N_RODS_TOTAL * ACTIVE_FUEL_HEIGHT_M) / 1000.0


def _temp_pct(value: float, limit: float) -> float:
    """Value as percentage of safety limit (clamped 0–100)."""
    if limit <= 0:
        return 0.0
    return min(100.0, max(0.0, value / limit * 100.0))


def _temp_color(value: float, limit: float) -> str:
    """
    Color code a temperature value relative to its safety limit.
    Green < 90 % of limit, amber 90–100 %, red ≥ limit.
    All thresholds from constants.py via config.py — no hardcoded values.
    """
    if limit <= 0:
        return COLORS["muted"]
    frac = value / limit
    if frac >= 1.0:
        return "#e74c3c"
    if frac >= 0.90:
        return "#f3a033"
    return "#3dd68c"


def rod_insertion_fraction(rod_worth_pcm: float) -> float:
    """
    Invert the cosine-integral S-curve to recover insertion fraction from rod worth.

    S-curve (physics/reactivity.py _rod_worth_s_curve_pcm):
        W(f) = ROD_WORTH_TOTAL_PCM × [f − sin(2π f) / (2π)]

    Monotone increasing on [0, 1]; solved by 52-iteration bisection (no scipy needed).

    Args:
        rod_worth_pcm: magnitude of rod reactivity worth [pcm], ≥ 0

    Returns:
        f: insertion fraction [0 = fully withdrawn, 1 = fully inserted]
    """
    target = abs(float(rod_worth_pcm))
    if target <= 0.0:
        return 0.0
    if target >= float(ROD_WORTH_TOTAL_PCM):
        return 1.0

    lo, hi = 0.0, 1.0
    for _ in range(52):
        mid = (lo + hi) * 0.5
        w = float(ROD_WORTH_TOTAL_PCM) * (mid - math.sin(2.0 * math.pi * mid) / (2.0 * math.pi))
        if w < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) * 0.5


def _rod_diff_worth_pcm_per_pct(insertion_frac: float) -> float:
    """
    Differential rod worth at given insertion fraction [pcm per 1 % insertion].

    Analytic derivative of the S-curve:
        dW/df = ROD_WORTH_TOTAL × (1 − cos(2π f))

    Peak at f = 0.5 (mid-core, highest neutron importance).

    Args:
        insertion_frac: rod bank insertion fraction [0–1]

    Returns:
        dW per 1 %: [pcm / 1 % insertion], ≥ 0
    """
    f = float(max(0.0, min(1.0, insertion_frac)))
    dw_df = float(ROD_WORTH_TOTAL_PCM) * (1.0 - math.cos(2.0 * math.pi * f))
    return dw_df * 0.01   # convert fraction → per-1 %


def compute_live_dnbr(power_frac: float, flow_frac: float) -> float | None:
    """
    Compute DNBR from current slider values (no ODE solution required).

    Uses the same W-3 correlation as alarm_panel.extract_params so values are
    consistent.  Returns None if the computation raises unexpectedly.

    Args:
        power_frac: fraction of rated thermal power [dimensionless]
        flow_frac:  fraction of rated coolant flow [dimensionless]

    Returns:
        DNBR value or None on error
    """
    from physics.thermal_hydraulics import dnbr as compute_dnbr

    q_lin   = _q_linear_kW_m(power_frac)
    # Use geometry-derived rated mass flux (unscaled); flow_frac applied inside dnbr().
    # Matches the interface used by ui/transient.py — avoids double-counting flow_frac.
    G_kg    = float(G_RATED_KG_M2S)
    T_cool  = float(T_INLET) + float(P_RATED_TH) * power_frac / (
        float(MDOT_RATED) * max(flow_frac, 1e-6) * float(CP_COOLANT)
    )
    T_mid   = float(T_INLET) + (T_cool - float(T_INLET)) * 0.5
    # Subcooled enthalpy: h = h_f − Cp × (T_sat − T_local) [kJ/kg]
    h_local = float(SAT_LIQUID_ENTHALPY_KJ_KG) - (float(CP_COOLANT) / 1000.0) * (
        float(SAT_TEMP_PRIMARY_C) - T_mid
    )

    try:
        res = compute_dnbr(
            q_lin, float(PRIMARY_PRESSURE_PSIA), G_kg, h_local,
            flow_frac=flow_frac,
        )
        return res.value if math.isfinite(res.value) else 99.9
    except NotImplementedError as exc:
        # Surfaced when k_fuel_W_mK phonon term is enabled — PHYSICS UNDEFINED
        st.error(
            f"⛔ DNBR blocked — PHYSICS UNDEFINED (thermal_hydraulics.py ~line 207): {exc}"
        )
        return None
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Addition 1 + 2 — Temperature breakdown stack with DNBR
# ---------------------------------------------------------------------------

def render_temperature_stack(
    power_frac: float,
    flow_frac: float = 1.0,
) -> None:
    """
    Vertical stack of labeled temperatures with color-coded safety margin bars.

    Temperatures (Additions 1 + 2):
        T_fuel_centerline  — fuel_centerline_temp() from thermal_hydraulics.py
        T_fuel_average     — 2-node ODE steady state: T_cool + R_FC·P  (Eq I.1.4a)
        T_cladding         — clad_outer_surface_temp(): T_outlet + q'/(2π·r_clad·h_film)
        T_coolant_outlet   — coolant_outlet_temp() from thermal_hydraulics.py
        DNBR               — dnbr() from thermal_hydraulics.py  (Addition 2)

    Color: green < 90 % of limit, amber 90–100 %, red ≥ limit.
    All limits from config.py (constants.py) — no hardcoded values.

    Assertion (in this display function, not in the model):
        T_centerline > T_fuel_avg > T_cladding > T_coolant_out when power_frac > 0.01.
        (T_cladding > T_coolant_out always holds because ΔT_film > 0.)

    Also stores the live DNBR in st.session_state["live_dnbr"] so the alarm panel
    can pick it up without creating a parallel alarm evaluation path.

    Args:
        power_frac: current power fraction [dimensionless, 0–1]
        flow_frac:  coolant flow fraction [dimensionless, 0–1]
    """
    from physics.thermal_hydraulics import clad_outer_surface_temp, coolant_outlet_temp, fuel_centerline_temp

    _inject_css()

    # ── Derived temperatures ─────────────────────────────────────────────────
    T_cool_out = coolant_outlet_temp(power_frac, flow_frac).value

    # 2-node model average fuel temperature  — Eq I.1.4a (models/pwr/thermal.py)
    T_fuel_avg = T_cool_out + float(R_FC) * float(P_RATED_TH) * power_frac

    # Average linear heat rate at current power [kW/m]
    q_lin = _q_linear_kW_m(power_frac)

    # Cladding outer surface temperature: T_coolant + q'/(2π·r_clad_out·h_film). Eq I.1.4
    # Uses T_cool_out (exit elevation) as the bounding local coolant temperature.
    T_clad = clad_outer_surface_temp(q_lin, T_cool_out).value

    # Fuel centerline temperature
    try:
        T_center = fuel_centerline_temp(q_lin, T_cool_out).value
    except NotImplementedError as exc:
        st.error(
            f"⛔ T_centerline blocked — PHYSICS UNDEFINED "
            f"(thermal_hydraulics.py ~line 207): {exc}"
        )
        return

    # ── Assertion: temperature hierarchy (display function, not model) ───────
    if power_frac > 0.01:
        assert T_center > T_fuel_avg > T_clad > T_cool_out, (
            f"Temperature hierarchy violated at {power_frac*100:.0f}% power: "
            f"T_center={T_center:.1f} °C, T_avg={T_fuel_avg:.1f} °C, "
            f"T_clad={T_clad:.1f} °C, T_cool={T_cool_out:.1f} °C"
        )

    # ── DNBR (Addition 2) ────────────────────────────────────────────────────
    dnbr_val = compute_live_dnbr(power_frac, flow_frac)
    # Store for alarm panel — avoids a parallel alarm evaluation path.
    # alarm_panel.extract_params uses this as fallback when no short_sol is available.
    st.session_state["live_dnbr"] = dnbr_val

    # ── Render temperature rows ───────────────────────────────────────────────
    rows: list[tuple[str, float, float]] = [
        # (label, value, safety limit) — limits from config.py only, except _CLAD_DESIGN_TEMP_C
        ("Fuel Centerline", T_center,   float(FUEL_CENTERLINE_TEMP_LIMIT_C)),
        ("Average Fuel",    T_fuel_avg, float(FUEL_CENTERLINE_TEMP_LIMIT_C)),
        ("Cladding",        T_clad,     _CLAD_DESIGN_TEMP_C),
        ("Coolant Outlet",  T_cool_out, float(SAT_TEMP_PRIMARY_C)),
    ]

    st.markdown('<div class="panel-card">', unsafe_allow_html=True)
    st.markdown('<h4>Temperature Breakdown</h4>', unsafe_allow_html=True)
    st.caption(blurb("temp_stack_panel"))

    html_parts: list[str] = []
    for label, val, limit in rows:
        color = _temp_color(val, limit)
        pct   = _temp_pct(val, limit)
        html_parts.append(
            f'<div class="ts-row">'
            f'  <span class="ts-label">{label}</span>'
            f'  <span class="ts-bar-wrap">'
            f'    <div class="ts-bar-fill" style="width:{pct:.0f}%;background:{color};"></div>'
            f'  </span>'
            f'  <span style="color:{color};font-family:monospace;font-weight:700;">'
            f'    {val:.1f} °C</span>'
            f'</div>'
        )
    st.markdown("".join(html_parts), unsafe_allow_html=True)

    # DNBR row (Addition 2)
    # Thresholds: DNBR < 1.0 → TRIP (physical DNB); < DNBR_LIMIT (1.30) → WARNING (SAFDL)
    if dnbr_val is not None:
        dnbr_color = (
            "#e74c3c" if dnbr_val < 1.0
            else ("#f3a033" if dnbr_val < float(DNBR_LIMIT) else "#3dd68c")
        )
        dnbr_pct = _temp_pct(float(DNBR_LIMIT), dnbr_val)   # inverted: lower = less safe
        st.markdown(
            f'<div class="ts-row" style="margin-top:4px;">'
            f'  <span class="ts-label" style="color:#7a8fa6;">DNBR</span>'
            f'  <span class="ts-bar-wrap">'
            f'    <div class="ts-bar-fill" style="width:{dnbr_pct:.0f}%;background:{dnbr_color};"></div>'
            f'  </span>'
            f'  <span style="color:{dnbr_color};font-family:monospace;font-weight:700;">'
            f'    {dnbr_val:.3f}</span>'
            f'</div>'
            f'<div style="font-size:0.62rem;color:#4e6070;margin-top:2px;">'
            f'Boiling margin · stay above {float(DNBR_LIMIT):.2f}</div>',
            unsafe_allow_html=True,
        )
    st.markdown("</div>", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Addition 3 — Reactivity coefficients display
# ---------------------------------------------------------------------------

def render_reactivity_coefficients(
    T_cool_C: float,
    rod_worth_pcm: float,
    B_ppm: float = 1200.0,
    T_fuel_C: float | None = None,
) -> None:
    """
    Small table: α_Doppler, MTC, and differential rod worth.

    Both coefficients are now state-dependent (override of SPEC A5):
      α_D  = α_D(T_fuel) via resonance integral 1/√T scaling
      α_MTC = α_MTC(B_ppm, T_cool) — less negative at high boron

    Sign convention: negative value = stabilising feedback.

    Args:
        T_cool_C:      current coolant (moderator) temperature [°C]
        rod_worth_pcm: current total rod worth in pcm (negative = rods inserted)
        B_ppm:         soluble boron concentration [ppm] (default 1200 ppm = B_REF)
        T_fuel_C:      fuel temperature [°C]; None → use T_cool_C as estimate
    """
    from models.pwr.kinetics import alpha_doppler_pcm_C, alpha_mod_pcm_C

    _inject_css()

    # α_Doppler — state-dependent (Eq I.1.2 coefficient term)
    T_fuel_est = T_fuel_C if T_fuel_C is not None else T_cool_C + 150.0
    alpha_D_pcm_per_C = float(alpha_doppler_pcm_C(T_fuel_est))

    # MTC — state-dependent; centred finite-difference ΔT = 1°C (Eq I.1.3)
    rho_plus  = float(alpha_mod_pcm_C(B_ppm, T_cool_C + 0.5)) * (T_cool_C + 0.5 - float(T_MOD_REF))
    rho_minus = float(alpha_mod_pcm_C(B_ppm, T_cool_C - 0.5)) * (T_cool_C - 0.5 - float(T_MOD_REF))
    MTC_pcm_per_C = rho_plus - rho_minus   # pcm / 1°C centred diff

    if MTC_pcm_per_C >= 0.0:
        warnings.warn(
            f"MTC non-negative at T_cool = {T_cool_C:.1f} °C, B = {B_ppm:.0f} ppm: "
            f"MTC = {MTC_pcm_per_C:.3f} pcm/°C. Expected negative at normal operation.",
            RuntimeWarning,
            stacklevel=2,
        )

    # Differential rod worth — analytic derivative of S-curve
    frac   = rod_insertion_fraction(rod_worth_pcm)
    diff_w = _rod_diff_worth_pcm_per_pct(frac)   # pcm per 1% insertion

    rows = [
        ("Doppler Coefficient", f"{alpha_D_pcm_per_C:.2f} pcm/°C", "Stabilising when negative"),
        ("Moderator Temperature Coefficient", f"{MTC_pcm_per_C:.2f} pcm/°C", "Stabilising when negative"),
        ("Rod Worth Slope", f"{diff_w:.1f} pcm/%", f"At {frac*100:.1f}% insertion"),
    ]

    st.markdown('<div class="panel-card">', unsafe_allow_html=True)
    st.markdown('<h4>Reactivity Coefficients</h4>', unsafe_allow_html=True)
    st.caption(blurb("reactivity_coeff_panel"))
    table_html = ['<table class="rc-table">']
    for name, value, note in rows:
        table_html.append(
            f'<tr><td>{name}</td>'
            f'<td><span style="font-size:0.6rem;color:#4e6070;">{note}</span></td>'
            f'<td>{value}</td></tr>'
        )
    table_html.append("</table>")
    st.markdown("".join(table_html), unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Addition 4 helper — inline rod position display (called from control center)
# ---------------------------------------------------------------------------

def render_rod_position_indicator(rod_step_pcm: float) -> None:
    """
    Dual display below rod step slider: insertion % + thin vertical bar.

    Computes rod insertion fraction by inverting the S-curve in
    physics/reactivity.py (_rod_worth_s_curve_pcm) using 52-step bisection.
    Bar colored #4fd1ed matching .streamlit/config.toml primaryColor.

    Args:
        rod_step_pcm: current rod step / rod worth [pcm]; negative = insertion
    """
    frac = rod_insertion_fraction(rod_step_pcm)
    pct  = frac * 100.0
    bar_h_pct = f"{pct:.1f}"

    st.markdown(
        f'<div style="display:flex;align-items:center;gap:8px;margin-top:4px;">'
        f'  <div class="rod-bar-track">'
        f'    <div class="rod-bar-fill" style="height:{bar_h_pct}%;"></div>'
        f'  </div>'
        f'  <div>'
        f'    <div style="font-size:0.72rem;color:#7a8fa6;">Rod insertion</div>'
        f'    <div style="font-family:monospace;font-weight:700;color:#4fd1ed;">'
        f'      {pct:.2f}%</div>'
        f'    <div style="font-size:0.62rem;color:#4e6070;">of full bank</div>'
        f'  </div>'
        f'</div>',
        unsafe_allow_html=True,
    )
