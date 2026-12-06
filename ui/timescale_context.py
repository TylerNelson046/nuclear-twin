# ui/timescale_context.py — Three-mode timescale architecture for the PWR dashboard.
#
# Replaces the continuous slider (render_pwr_timeline_bar) with three distinct modes:
#   STRATEGIC  — 0-60 yr plant life view; burnup, aging, capacity factor
#   OPERATIONAL — current cycle ± 2 yr; Xe/Sm tracking, boron, outage planning
#   TRANSIENT  — 0-86 400 s real-time ops; kinetics, DNBR, decay heat
#
# The shared plant_age_years anchor persists in st.session_state so switching modes
# carries the current position forward without losing context.

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from config import (
    ACTIVE_FUEL_HEIGHT_M,
    B_BOC,
    BU_EOC_CALIBRATED,
    CYCLE_DAYS,
    DECAY_HEAT_A,
    DECAY_HEAT_ALPHA,
    DELTA_OX_LIMIT,
    DNBR_LIMIT,
    FUEL_ASSEMBLIES,
    FUEL_CENTERLINE_TEMP_LIMIT_C,
    IDX_N,
    IDX_TCOOL,
    IDX_TFUEL,
    K_SM,
    K_XE,
    M_U_TONNES,
    MDOT_RATED,
    OUTAGE_DAYS,
    P_RATED_ELEC,
    P_RATED_TH,
    PRIMARY_PRESSURE_PSIA,
    PWR_LIFETIME_YEARS,
    RATED_FLUX,
    T_INLET,
    CP_COOLANT,
    TRANSIENT_PLOT_WINDOW_S,
    pcm,
)
from models.pwr.samarium import samarium_equilibrium
from models.pwr.xenon import xenon_equilibrium
from solvers.zoom import ZoomAnchor, make_anchor
from ui.info_blurbs import blurb
from ui.theme import COLORS, apply_plotly_theme


# ─────────────────────────────────────────────────────────────────────────────
# Mode enum and metadata
# ─────────────────────────────────────────────────────────────────────────────

class TimescaleMode(str):
    """Three-mode timescale architecture values."""
    STRATEGIC = "STRATEGIC"
    OPERATIONAL = "OPERATIONAL"
    TRANSIENT = "TRANSIENT"


_MODES = [TimescaleMode.STRATEGIC, TimescaleMode.OPERATIONAL, TimescaleMode.TRANSIENT]

_MODE_META: dict[str, dict] = {
    TimescaleMode.STRATEGIC: {
        "icon": "🔭",
        "subtitle": "Plant Life",
        "desc": blurb("mode_strategic"),
        "color": COLORS["cyan"],
    },
    TimescaleMode.OPERATIONAL: {
        "icon": "⚙",
        "subtitle": "Cycle Mgmt",
        "desc": blurb("mode_operational"),
        "color": COLORS["orange"],
    },
    TimescaleMode.TRANSIENT: {
        "icon": "⚡",
        "subtitle": "Real-time Ops",
        "desc": blurb("mode_transient"),
        "color": COLORS["green"],
    },
}

# APPROXIMATION: 264 fuel rods per 17×17 assembly (289 positions − 25 guide/instrument tubes).
# Not in SPEC.md — standard 4-loop PWR design value.
_N_RODS_TOTAL: int = FUEL_ASSEMBLIES * 264


# ─────────────────────────────────────────────────────────────────────────────
# Context dataclass
# ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class TimescaleContext:
    """
    Active mode and time anchors shared across the PWR dashboard.

    Attributes:
        mode:                  active operating mode (STRATEGIC / OPERATIONAL / TRANSIENT)
        plant_age_years:       shared anchor [years] — persists across mode switches
        anchor:                mode-specific ZoomAnchor (timescale + absolute time)
        transient_duration_s:  TRANSIENT mode integration window [s]
    """

    mode: str                      # one of TimescaleMode.*
    plant_age_years: float         # plant age [years]
    anchor: ZoomAnchor             # mode-specific anchor
    transient_duration_s: float = 3600.0  # TRANSIENT only [s]


# ─────────────────────────────────────────────────────────────────────────────
# CSS injection
# ─────────────────────────────────────────────────────────────────────────────

_MODE_CSS = """
<style>
/* Mode transition fade-in animation — plays on every page rerun (i.e. mode switch). */
@keyframes modeFade {
    from { opacity: 0.2; transform: translateY(6px); }
    to   { opacity: 1.0; transform: translateY(0px); }
}
.timescale-mode-content {
    animation: modeFade 0.30s ease-out;
}

/* Mode description line under the three buttons */
.mode-strip-label {
    font-size: 0.65rem;
    text-transform: none;
    letter-spacing: 0.04em;
    color: #7a8fa6;
    text-align: center;
    margin-top: -0.2rem;
    margin-bottom: 0.4rem;
    line-height: 1.4;
}

/* Mobile: columns already stack; keep buttons readable */
@media (max-width: 768px) {
    .timescale-mode-content {
        font-size: 0.9rem;
    }
}
</style>
"""


def _inject_mode_css() -> None:
    """Inject mode-selector CSS once per session (idempotent)."""
    if st.session_state.get("_ts_mode_css"):
        return
    st.markdown(_MODE_CSS, unsafe_allow_html=True)
    st.session_state["_ts_mode_css"] = True


# ─────────────────────────────────────────────────────────────────────────────
# Mode selector widget
# ─────────────────────────────────────────────────────────────────────────────

def _current_mode(key_prefix: str) -> str:
    return str(st.session_state.get(f"{key_prefix}_mode", TimescaleMode.STRATEGIC))


def render_mode_selector(key_prefix: str = "ts") -> str:
    """
    Render three prominent mode-selection buttons.

    Active mode uses Streamlit primary button style (accent color highlight).
    Inactive modes use secondary (muted gray).

    Returns:
        Currently active mode string (one of TimescaleMode.*).
    """
    _inject_mode_css()
    current = _current_mode(key_prefix)

    cols = st.columns(3)
    for col, mode in zip(cols, _MODES):
        meta = _MODE_META[mode]
        is_active = (mode == current)
        label = f"{meta['icon']}  {mode}\n{meta['subtitle']}"
        with col:
            if st.button(
                label,
                key=f"{key_prefix}_btn_{mode}",
                use_container_width=True,
                type="primary" if is_active else "secondary",
            ):
                st.session_state[f"{key_prefix}_mode"] = mode
                current = mode

    active_meta = _MODE_META[current]
    st.markdown(
        f'<div class="mode-strip-label">'
        f'<span style="color:{active_meta["color"]}; font-weight:600;">'
        f'{active_meta["icon"]} {current}</span>'
        f" — {active_meta['desc']}</div>",
        unsafe_allow_html=True,
    )
    return current


# ─────────────────────────────────────────────────────────────────────────────
# Top-level context renderer
# ─────────────────────────────────────────────────────────────────────────────

def render_timescale_context(key_prefix: str = "ts") -> TimescaleContext:
    """
    Render mode selector and per-mode independent time controls.

    The shared plant_age_years persists in session_state so switching modes
    carries the current position forward.

    Args:
        key_prefix:  Streamlit widget key prefix to avoid widget key collisions.

    Returns:
        TimescaleContext containing mode, shared plant_age_years, and
        a mode-appropriate ZoomAnchor.
    """
    st.markdown('<div class="panel-card">', unsafe_allow_html=True)
    st.markdown("<h4>Timescale</h4>", unsafe_allow_html=True)
    st.caption("Pick how far you want to zoom in — plant life, fuel cycle, or seconds.")

    mode = render_mode_selector(key_prefix)

    st.divider()

    # ── Shared plant-age slider — always visible ─────────────────────────────
    default_age = int(st.session_state.get("pwr_plant_age_years", 30))
    age_label = (
        "Plant age at transient start [years]"
        if mode == TimescaleMode.TRANSIENT
        else "Plant age [years]"
    )
    plant_age_years = float(
        st.slider(
            age_label,
            0,
            PWR_LIFETIME_YEARS,
            default_age,
            key=f"{key_prefix}_plant_age",
            help=blurb("plant_age"),
        )
    )
    st.session_state["pwr_plant_age_years"] = int(plant_age_years)

    # ── Mode-specific secondary controls (with fade animation wrapper) ───────
    transient_duration_s = 3600.0
    st.markdown('<div class="timescale-mode-content">', unsafe_allow_html=True)

    if mode == TimescaleMode.STRATEGIC:
        anchor = make_anchor("Year", int(plant_age_years))
        remaining = max(0.0, float(PWR_LIFETIME_YEARS) - plant_age_years)
        cycle_total = float(CYCLE_DAYS + OUTAGE_DAYS)
        next_outage_yr = plant_age_years + (cycle_total - (plant_age_years * 365.25 % cycle_total)) / 365.25
        st.caption(
            f"**STRATEGIC** · age **{plant_age_years:.0f} yr** · "
            f"remaining license **{remaining:.1f} yr** · "
            f"next outage ≈ **{next_outage_yr:.2f} yr**  ·  YEARLY timescale"
        )

    elif mode == TimescaleMode.OPERATIONAL:
        month = st.slider(
            "Month", 1, 12, 6,
            key=f"{key_prefix}_op_month",
            help="Month within the current plant year (30-day simplified calendar).",
        )
        day = st.slider(
            "Day", 1, 30, 15,
            key=f"{key_prefix}_op_day",
            help="Day of month for daily-resolution cycle position.",
        )
        anchor = make_anchor("Day", int(plant_age_years), month, day)
        cycle_total = float(CYCLE_DAYS + OUTAGE_DAYS)
        day_in_cycle = (anchor.t_anchor_years * 365.25) % cycle_total
        days_to_outage = max(0.0, float(CYCLE_DAYS) - day_in_cycle)
        in_outage = day_in_cycle >= float(CYCLE_DAYS)
        status_str = "IN OUTAGE" if in_outage else f"{days_to_outage:.0f} d to outage"
        st.caption(
            f"**OPERATIONAL** · "
            f"day **{day_in_cycle:.0f}** of cycle · "
            f"{status_str} · "
            f"DAILY timescale"
        )

    else:  # TRANSIENT
        transient_duration_s = float(
            st.slider(
                "Transient window [s]",
                60,
                86400,
                3600,
                step=60,
                key=f"{key_prefix}_trans_dur",
                help=(
                    "Integration window for the short-scale point-kinetics ODE.  "
                    "Range: 1 min – 24 hr."
                ),
            )
        )
        anchor = make_anchor("Second", int(plant_age_years))
        st.caption(
            f"**TRANSIENT** · "
            f"window **{transient_duration_s:.0f} s** "
            f"({transient_duration_s / 3600:.2f} hr) · "
            f"MICRO / MESO timescale"
        )

    st.markdown("</div>", unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)

    return TimescaleContext(
        mode=mode,
        plant_age_years=plant_age_years,
        anchor=anchor,
        transient_duration_s=transient_duration_s,
    )


# ─────────────────────────────────────────────────────────────────────────────
# KPI panels — one per mode (all use the limit-aware KPICard component)
# ─────────────────────────────────────────────────────────────────────────────

def render_strategic_kpis(snapshot: dict, plant_age_years: float) -> None:
    """
    Six STRATEGIC KPI cards using the limit-aware KPICard component:
    burnup, RPV embrittlement, boron, cladding oxide, capacity factor,
    remaining licensed life.

    Args:
        snapshot:          interpolated baseline at plant_age_years
        plant_age_years:   current plant age [years]
    """
    from ui.kpi_card import (
        KPICard,
        render_kpi_grid,
        make_boron_card,
        make_burnup_card,
        make_oxide_card,
        make_remaining_life_card,
        make_rpv_embrittlement_card,
    )

    bu     = float(snapshot.get("BU", 0.0))
    dbtt   = float(snapshot.get("delta_DBTT", 0.0))
    boron  = float(snapshot.get("B", B_BOC))
    oxide  = float(snapshot.get("delta_ox_um", 0.0))
    remaining = max(0.0, float(PWR_LIFETIME_YEARS) - plant_age_years)

    # Capacity factor: use time-averaged annual CF from baseline, not instantaneous
    # P_elec/P_rated (which reads 100% at full-power anchor and is semantically wrong).
    current_yr = int(plant_age_years)
    baseline = st.session_state.get("baseline_pwr")
    if baseline is not None:
        from ui.strategic_aging_chart import _compute_annual_cf
        annual_cf_list = _compute_annual_cf(baseline)
        # Current-year CF: time-average of power_frac over calendar year `current_yr`
        current_yr_cf = next((c for yr, c in annual_cf_list if yr == current_yr), None)
        if current_yr_cf is None:
            p_elec = float(snapshot.get("P_elec_MW", 0.0))
            p_rated_mwe = float(P_RATED_ELEC) / 1e6
            current_yr_cf = (p_elec / p_rated_mwe * 100.0) if p_rated_mwe > 0 else 0.0
        # Lifetime-to-date average: all completed years before current anchor year
        completed = [c for yr, c in annual_cf_list if yr < current_yr]
        lifetime_avg_cf = float(np.mean(completed)) if completed else current_yr_cf
    else:
        p_elec = float(snapshot.get("P_elec_MW", 0.0))
        p_rated_mwe = float(P_RATED_ELEC) / 1e6
        current_yr_cf = (p_elec / p_rated_mwe * 100.0) if p_rated_mwe > 0 else 0.0
        lifetime_avg_cf = current_yr_cf
    cf_status = "✓" if lifetime_avg_cf >= 93.0 else "✗"

    st.caption(blurb("mode_strategic"))
    cards = [
        make_burnup_card(bu),
        make_rpv_embrittlement_card(dbtt),
        make_boron_card(boron, context="letdown"),
        make_oxide_card(oxide),
        KPICard(
            label=f"Annual CF (yr {current_yr})",
            value=current_yr_cf,
            unit="%",
            limit=60.0,
            warning_threshold=80.0,
            direction="higher_is_safer",
            description=(
                f"Year {current_yr} average output vs rated. "
                f"Lifetime avg: {lifetime_avg_cf:.1f}% (target 93%)"
            ),
            display_max=100.0,
        ),
        make_remaining_life_card(remaining),
    ]
    render_kpi_grid(cards, cols_desktop=6)


def render_operational_kpis(snapshot: dict, plant_age_years: float) -> None:
    """
    Six OPERATIONAL KPI cards using the limit-aware KPICard component:
    days since refuel, boron, Xe-135 poison, Sm-149 poison,
    cycle burnup, days to next outage.

    Args:
        snapshot:          interpolated baseline at plant_age_years
        plant_age_years:   current plant age [years]
    """
    from ui.kpi_card import KPICard, StatusLevel, render_kpi_grid, make_boron_card, make_burnup_card

    plant_age_days = plant_age_years * 365.25
    cycle_total    = float(CYCLE_DAYS + OUTAGE_DAYS)
    day_in_cycle   = plant_age_days % cycle_total
    in_outage      = day_in_cycle >= float(CYCLE_DAYS)
    days_since     = day_in_cycle - float(CYCLE_DAYS) if in_outage else day_in_cycle
    days_to_outage = 0.0 if in_outage else max(0.0, float(CYCLE_DAYS) - day_in_cycle)

    boron      = float(snapshot.get("B", B_BOC))
    bu         = float(snapshot.get("BU", 0.0))
    power_frac = float(snapshot.get("power_frac", 1.0))
    phi        = RATED_FLUX * max(power_frac, 0.01)
    xe_eq      = xenon_equilibrium(phi)
    sm_eq      = samarium_equilibrium(phi)
    rho_xe_pcm = abs(float(pcm(-K_XE * xe_eq)))
    rho_sm_pcm = abs(float(pcm(-K_SM * sm_eq)))

    # "days to outage" card — use days_to_outage; 0 if in outage
    outage_val = 0.0 if in_outage else days_to_outage
    outage_warn_days = float(CYCLE_DAYS) * 0.1    # warn at 10% of cycle left

    st.caption(blurb("operational_kpis"))
    cards = [
        KPICard(
            label="Days since refuel",
            value=days_since,
            unit="d",
            limit=float(CYCLE_DAYS),
            warning_threshold=float(CYCLE_DAYS) * 0.90,
            direction="lower_is_safer",
            description="Days of operation since the last refueling outage ended.",
            display_max=float(CYCLE_DAYS) * 1.1,
        ),
        make_boron_card(boron, context="letdown"),
        KPICard(
            label="Xe-135 poison",
            value=rho_xe_pcm,
            unit="pcm",
            limit=3200.0,
            warning_threshold=2800.0,
            direction="lower_is_safer",
            description="How much reactivity xenon-135 removes at equilibrium.",
            display_max=3500.0,
        ),
        KPICard(
            label="Sm-149 poison",
            value=rho_sm_pcm,
            unit="pcm",
            limit=700.0,
            warning_threshold=630.0,
            direction="lower_is_safer",
            description="How much reactivity samarium-149 removes at equilibrium.",
            display_max=800.0,
        ),
        make_burnup_card(bu),
        KPICard(
            label="Days to outage",
            value=outage_val,
            unit="d",
            limit=0.0,
            warning_threshold=outage_warn_days,
            direction="higher_is_safer",
            description=(
                "In scheduled refueling outage"
                if in_outage
                else "Days until the next scheduled refueling outage."
            ),
            display_max=float(CYCLE_DAYS),
            status_override=StatusLevel.NORMAL if in_outage else None,
        ),
    ]
    render_kpi_grid(cards, cols_desktop=6)


def _q_linear_kW_m(power_frac: float) -> float:
    """
    Average rod linear heat rate from core power fraction.

    APPROXIMATION: N_rods_total = FUEL_ASSEMBLIES × 264 (standard 17×17 PWR).
    Not in SPEC.md; derived from core geometry constants.

    Args:
        power_frac: fraction of rated thermal power [dimensionless]

    Returns:
        q_linear: average rod linear heat rate [kW/m]
    """
    P_W = P_RATED_TH * max(power_frac, 0.0)
    q_W_m = P_W / (_N_RODS_TOTAL * ACTIVE_FUEL_HEIGHT_M)
    return q_W_m / 1000.0


def _decay_heat_pct(t_s: float) -> float:
    """
    Instantaneous decay heat fraction at time t_s post-trip per ANS-5.1-2014 3-term fit.

    APPROXIMATION — not in SPEC.md; uses config.py DECAY_HEAT_A / DECAY_HEAT_ALPHA.
    Valid for t > 10 s.

    Args:
        t_s: time post-trip [s]

    Returns:
        P_decay / P_0 as a percentage [%]
    """
    t = max(10.0, float(t_s))
    frac = sum(float(A) * t ** (-float(alpha))
               for A, alpha in zip(DECAY_HEAT_A, DECAY_HEAT_ALPHA))
    return frac * 100.0


def render_transient_kpis(
    sol=None,
    comps: dict | None = None,
    flow_frac: float = 1.0,
    t_post_scram_s: float = 60.0,
) -> None:
    """
    Eight TRANSIENT KPI cards using the limit-aware KPICard component:
    k-eff, ρ, DNBR, core ΔT, fuel centerline T, power %, coolant pressure,
    decay heat at reference post-trip time.

    Laid out 4 × 2 (responsive CSS grid handles narrower screens).

    Args:
        sol:              OdeResult from run_pwr_short; None → placeholder cards
        comps:            reactivity component dict; None → placeholder
        flow_frac:        coolant flow fraction [dimensionless]
        t_post_scram_s:   reference post-trip time for decay heat display [s]
    """
    from physics.thermal_hydraulics import dnbr as compute_dnbr, fuel_centerline_temp
    from ui.kpi_card import KPICard, render_kpi_grid, make_dnbr_card, make_fuel_temp_card, make_keff_card, make_transient_reactivity_card

    dh_ref_pct = _decay_heat_pct(t_post_scram_s)
    st.caption(blurb("transient_kpis"))

    if sol is None or comps is None:
        # Placeholder cards — show structure without live values
        placeholder_cards = [
            KPICard("k-effective",  value=1.000, unit="Δk",  limit=1.005, warning_threshold=1.003,
                    direction="lower_is_safer",  description="Run a simulation to populate",
                    display_mode="k_effective"),
            KPICard("Reactivity ρ", value=0.0,   unit="pcm", limit=500.0, warning_threshold=200.0,
                    direction="lower_is_safer",  description="Net reactivity — run a simulation to see live values."),
            KPICard("DNBR",         value=3.0,   unit="—",   limit=1.30,  warning_threshold=1.50,
                    direction="higher_is_safer", description="Boiling margin on fuel cladding."),
            KPICard("Core ΔT",      value=0.0,   unit="°C",  limit=380.0, warning_threshold=300.0,
                    direction="lower_is_safer",  description="Fuel − coolant temperature difference"),
            KPICard("Fuel T_center",value=300.0, unit="°C",  limit=1800.0, warning_threshold=1620.0,
                    direction="lower_is_safer",  description="Peak fuel centerline temperature"),
            KPICard("Power",        value=0.0,   unit="%",   limit=115.0, warning_threshold=105.0,
                    direction="lower_is_safer",  description="Core thermal power / rated",
                    display_max=120.0),
            KPICard("Coolant P",    value=float(PRIMARY_PRESSURE_PSIA), unit="psia",
                    limit=2750.0, warning_threshold=2500.0,
                    direction="lower_is_safer",  description="Primary circuit pressure (fixed model)",
                    display_max=3000.0),
            KPICard(f"Decay heat @{t_post_scram_s:.0f}s", value=dh_ref_pct, unit="%",
                    limit=10.0, warning_threshold=6.0,
                    direction="lower_is_safer",  description="Post-SCRAM decay heat (ANS-5.1)"),
        ]
        render_kpi_grid(placeholder_cards, cols_desktop=4)
        return

    # ── Live values from ODE solution ─────────────────────────────────────────
    n_frac    = float(sol.y[IDX_N, -1])
    T_fuel    = float(sol.y[IDX_TFUEL, -1])
    T_cool    = float(sol.y[IDX_TCOOL, -1])
    rho_total = float(comps["total"][-1])
    rho_pcm   = float(pcm(rho_total))
    keff      = 1.0 / (1.0 - rho_total) if abs(rho_total) < 0.99 else float("inf")
    delta_T   = T_fuel - T_cool

    # Rate of change: compare last two timesteps for delta indicators
    def _dt(arr, idx):
        return float(arr[idx, -1] - arr[idx, -2]) if arr.shape[1] > 1 else 0.0

    dn_frac = _dt(sol.y, IDX_N)
    dT_cool = _dt(sol.y, IDX_TCOOL)

    q_lin = _q_linear_kW_m(n_frac)
    # Subchannel mass flux: APPROXIMATION — subchannel area ~0.094 m²/assembly (17×17)
    G_kg_m2s    = MDOT_RATED * flow_frac / (0.094 * FUEL_ASSEMBLIES)
    T_mid        = T_INLET + (T_cool - T_INLET) * 0.5
    h_local      = (CP_COOLANT / 1000.0) * T_mid   # h ≈ Cp·T [kJ/kg], ref T=0°C

    dnbr_result  = compute_dnbr(q_lin, PRIMARY_PRESSURE_PSIA, G_kg_m2s, h_local, flow_frac=flow_frac)
    tc_result    = fuel_centerline_temp(q_lin, T_cool)

    dnbr_val     = dnbr_result.value if math.isfinite(dnbr_result.value) else 99.9

    cards = [
        make_keff_card(keff),
        make_transient_reactivity_card(
            rho_pcm,
            description=f"Total ρ = {rho_pcm:+.1f} pcm (Eq I.1.1c)",
        ),
        make_dnbr_card(dnbr_val, display_max=4.0),
        KPICard(
            label="Core ΔT",
            value=delta_T,
            unit="°C",
            limit=380.0,
            warning_threshold=300.0,
            direction="lower_is_safer",
            description="Fuel − coolant bulk temperature difference",
            delta=dT_cool,
        ),
        make_fuel_temp_card(tc_result.value, delta=dT_cool * 3.0),
        KPICard(
            label="Power",
            value=n_frac * 100.0,
            unit="%",
            limit=115.0,
            warning_threshold=105.0,
            direction="lower_is_safer",
            description="Core power / rated (Eq I.1.1a)",
            delta=dn_frac * 100.0,
            display_max=120.0,
        ),
        KPICard(
            label="Coolant P",
            value=float(PRIMARY_PRESSURE_PSIA),
            unit="psia",
            limit=2750.0,
            warning_threshold=2500.0,
            direction="lower_is_safer",
            description="Primary circuit pressure (fixed single-phase model)",
            display_max=3000.0,
        ),
        KPICard(
            label=f"Decay heat @{t_post_scram_s:.0f}s",
            value=dh_ref_pct,
            unit="%",
            limit=10.0,
            warning_threshold=6.0,
            direction="lower_is_safer",
            description="Post-SCRAM decay heat (ANS-5.1-2014 APPROXIMATION)",
        ),
    ]
    render_kpi_grid(cards, cols_desktop=4)


# ─────────────────────────────────────────────────────────────────────────────
# Chart sets — one per mode
# ─────────────────────────────────────────────────────────────────────────────

_CHART_MAX_POINTS = 500  # downsample threshold for chart data arrays


def build_live_transient_subplots(
    sol: Any,
    comps: dict[str, np.ndarray],
    *,
    t_offset_s: float = 0.0,
    log_power: bool = False,
    t_plot_max_s: float | None = None,
) -> go.Figure:
    """
    Four-panel transient figure with shared time axis.  Chart 1.

    Panels (a)–(d) are wired directly to the ODE solution state vector using
    the canonical state indices from config.py.  No physics recomputed here.

    Panels:
        (a) Normalized neutron power n(t) [% rated]            — Eq I.1.1a
        (b) Net core reactivity ρ(t)       [pcm]               — Eq I.1.1c
        (c) Fuel and coolant temperatures  [°C]                — Eqs I.1.4a-b
        (d) Xe-135 reactivity contribution [pcm]               — Eq I.1.5c

    Args:
        sol:          scipy OdeResult from run_pwr_short / run_short_scale_at_anchor.
                      State indices IDX_N, IDX_TFUEL, IDX_TCOOL read from config.py.
        comps:        reactivity_components() output; 'total' and 'xenon' used here.
        t_offset_s:   add to sol.t for absolute-plant-time x-axis [s].
        t_plot_max_s: upper x-axis limit [s]; None → TRANSIENT_PLOT_WINDOW_S.

    Returns:
        Plotly Figure (make_subplots, 4 rows, shared x-axis, dark theme applied).
    """
    t = sol.t + t_offset_s
    _plot_cap = TRANSIENT_PLOT_WINDOW_S if t_plot_max_s is None else float(t_plot_max_s)
    _t_plot_max = min(_plot_cap, float(t[-1]))
    _x_range = [0.0, _t_plot_max]
    n_frac    = sol.y[IDX_N]
    T_fuel    = sol.y[IDX_TFUEL]
    T_cool    = sol.y[IDX_TCOOL]
    rho_total = pcm(np.asarray(comps["total"]))
    rho_xe    = pcm(np.asarray(comps["xenon"]))

    # Compute power y-axis range with minimum 5% span to avoid floating-point noise display.
    n_pct = n_frac * 100.0
    if log_power:
        # Log scale: clamp to 1e-4 % to prevent log(0); range covers 0.01% – 120%
        n_pct_plot = np.maximum(n_pct, 1e-4)
        _n_lo, _n_hi = None, None   # unused; yaxis set explicitly below
    else:
        n_pct_plot = n_pct
        n_lo_data, n_hi_data = float(n_pct.min()), float(n_pct.max())
        n_span = n_hi_data - n_lo_data
        _MIN_SPAN_PCT = 5.0
        if n_span < _MIN_SPAN_PCT:
            n_center = (n_lo_data + n_hi_data) / 2.0
            _n_lo = max(0.0, n_center - _MIN_SPAN_PCT / 2.0)
            _n_hi = n_center + _MIN_SPAN_PCT / 2.0
        else:
            _margin = n_span * 0.05
            _n_lo = max(0.0, n_lo_data - _margin)
            _n_hi = n_hi_data + _margin

    # Net reactivity y-axis: 200 pcm minimum span to prevent noise autoscaling.
    _RHO_FLOOR_PCM = 200.0
    _rho_lo_data, _rho_hi_data = float(rho_total.min()), float(rho_total.max())
    _rho_span = _rho_hi_data - _rho_lo_data
    if _rho_span < _RHO_FLOOR_PCM:
        _rho_center = (_rho_lo_data + _rho_hi_data) / 2.0
        _rho_lo, _rho_hi = _rho_center - _RHO_FLOOR_PCM / 2.0, _rho_center + _RHO_FLOOR_PCM / 2.0
    else:
        _m = _rho_span * 0.05
        _rho_lo, _rho_hi = _rho_lo_data - _m, _rho_hi_data + _m

    # Xe-135 reactivity y-axis: 100 pcm minimum span.
    _XE_FLOOR_PCM = 100.0
    _xe_lo_data, _xe_hi_data = float(rho_xe.min()), float(rho_xe.max())
    _xe_span = _xe_hi_data - _xe_lo_data
    if _xe_span < _XE_FLOOR_PCM:
        _xe_center = (_xe_lo_data + _xe_hi_data) / 2.0
        _xe_lo, _xe_hi = _xe_center - _XE_FLOOR_PCM / 2.0, _xe_center + _XE_FLOOR_PCM / 2.0
    else:
        _m = _xe_span * 0.05
        _xe_lo, _xe_hi = _xe_lo_data - _m, _xe_hi_data + _m

    fig = make_subplots(
        rows=4, cols=1,
        shared_xaxes=True,
        row_heights=[0.25, 0.25, 0.25, 0.25],
        vertical_spacing=0.08,
        subplot_titles=[
            "Reactor Power",
            "Net Reactivity",
            "Fuel & Coolant Temperature",
            "Xenon-135 Poisoning",
        ],
    )

    # (a) Neutron power — normalized to rated (IDX_N state)
    fig.add_trace(go.Scatter(
        x=t, y=n_pct_plot,
        name="Power [%]", mode="lines",
        line=dict(color=COLORS["green"], width=2),
        hovertemplate="n(t) = %{y:.4g} %<extra></extra>",
    ), row=1, col=1)
    fig.add_hline(y=100.0, row=1, col=1,
                  line=dict(color=COLORS["cyan"], width=1, dash="dot"))

    # (b) Net reactivity — total + external (rod/control step, so user can see the insertion)
    fig.add_trace(go.Scatter(
        x=t, y=rho_total,
        name="Total Reactivity (pcm)", mode="lines",
        line=dict(color=COLORS["text"], width=2),
        hovertemplate="ρ = %{y:+.1f} pcm<extra></extra>",
    ), row=2, col=1)
    if "external" in comps:
        fig.add_trace(go.Scatter(
            x=t, y=pcm(np.asarray(comps["external"])),
            name="Control Rods (pcm)", mode="lines",
            line=dict(color=COLORS["cyan"], width=1.5, dash="dot"),
            hovertemplate="ρ_ext = %{y:+.1f} pcm<extra></extra>",
        ), row=2, col=1)
    fig.add_hline(y=0.0, row=2, col=1,
                  line=dict(color=COLORS["muted"], width=1, dash="dash"))

    # (c) Fuel and coolant temperatures — IDX_TFUEL, IDX_TCOOL
    fig.add_trace(go.Scatter(
        x=t, y=T_fuel,
        name="Fuel Temperature (°C)", mode="lines",
        line=dict(color="#e74c3c", width=2),
        hovertemplate="T_fuel = %{y:.1f} °C<extra></extra>",
    ), row=3, col=1)
    fig.add_trace(go.Scatter(
        x=t, y=T_cool,
        name="Coolant Temperature (°C)", mode="lines",
        line=dict(color=COLORS["cyan"], width=2, dash="dot"),
        hovertemplate="T_cool = %{y:.1f} °C<extra></extra>",
    ), row=3, col=1)

    # (d) Xe-135 reactivity contribution — from comps["xenon"]
    fig.add_trace(go.Scatter(
        x=t, y=rho_xe,
        name="Xenon Reactivity (pcm)", mode="lines",
        line=dict(color="#9b59b6", width=2),
        hovertemplate="ρ_Xe = %{y:+.0f} pcm<extra></extra>",
    ), row=4, col=1)
    fig.add_hline(y=0.0, row=4, col=1,
                  line=dict(color=COLORS["muted"], width=1, dash="dash"))

    # x-axis label on the bottom panel; y-axis labels per row
    fig.update_layout(
        title=dict(
            text=(
                "Live Transient Response"
                + (
                    f"  ·  0–{_t_plot_max:.0f} s"
                    if _t_plot_max < float(t[-1]) - 0.5
                    else ""
                )
            ),
            font=dict(color=COLORS["text"], size=11),
        ),
        xaxis=dict(range=_x_range, title="Time (seconds)", showticklabels=True),
        xaxis2=dict(range=_x_range, title="Time (seconds)", showticklabels=True),
        xaxis3=dict(range=_x_range, title="Time (seconds)", showticklabels=True),
        xaxis4=dict(title="Time (seconds)", range=_x_range, showticklabels=True),
        yaxis=(
            dict(title="Power (%)", type="log", range=[-4, 2.1])
            if log_power
            else dict(title="Power (%)", range=[_n_lo, _n_hi])
        ),
        yaxis2=dict(title="Reactivity (pcm)", range=[_rho_lo, _rho_hi], tickformat=".1f"),
        yaxis3=dict(title="Temperature (°C)"),
        yaxis4=dict(title="Xenon Reactivity (pcm)", range=[_xe_lo, _xe_hi], tickformat=".1f"),
        showlegend=True,
        legend=dict(
            orientation="h", x=0.0, y=-0.06,
            font=dict(color=COLORS["muted"], size=9),
            bgcolor="rgba(0,0,0,0)",
        ),
    )
    for _row in range(1, 5):
        fig.update_xaxes(
            title_text="Time (seconds)",
            showticklabels=True,
            range=_x_range,
            row=_row,
            col=1,
        )
    return apply_plotly_theme(fig, height=720)


def _downsample(arr: np.ndarray, max_pts: int = _CHART_MAX_POINTS) -> np.ndarray:
    """Return arr downsampled to at most max_pts via uniform index selection."""
    n = len(arr)
    if n <= max_pts:
        return arr
    idx = np.round(np.linspace(0, n - 1, max_pts)).astype(int)
    return arr[idx]


def _window_ds(window: dict, max_pts: int = _CHART_MAX_POINTS) -> dict:
    """Return a copy of window with all numpy arrays downsampled."""
    t_y = np.asarray(window.get("t_years", []))
    n = len(t_y)
    if n <= max_pts:
        return window
    idx = np.round(np.linspace(0, n - 1, max_pts)).astype(int)
    return {k: (v[idx] if isinstance(v, np.ndarray) and len(v) == n else v)
            for k, v in window.items()}


def figures_strategic(window: dict, anchor: ZoomAnchor) -> list:
    """
    Five STRATEGIC Plotly charts: boron letdown sawtooth, RPV embrittlement,
    burnup accumulation, cladding oxide growth, electrical output history.

    Arrays longer than 500 points are downsampled to prevent UI lag on the
    60-year full-resolution baseline (~22 000 pts at 1 pt/day).

    Args:
        window:  baseline_window() time slice (numpy arrays)
        anchor:  current ZoomAnchor — used to draw the vertical cursor line
    """
    t_y = np.asarray(window.get("t_years", []))
    if len(t_y) == 0:
        return []

    window = _window_ds(window)
    t_y = np.asarray(window.get("t_years", []))
    figs: list = []
    cursor = anchor.t_anchor_years

    # 1. Boron letdown sawtooth — Eq I.2.4
    fig_B = go.Figure()
    fig_B.add_trace(go.Scatter(
        x=t_y, y=np.asarray(window["B"]),
        name="Boron [ppm]", line=dict(color=COLORS["cyan"]),
    ))
    fig_B.add_vline(x=cursor, line_dash="dash", line_color=COLORS["orange"],
                    annotation_text="Now")
    fig_B.update_layout(
        title="Coolant Boron Concentration",
        xaxis_title="Plant Age (years)", yaxis_title="Boron (ppm)",
    )
    figs.append(apply_plotly_theme(fig_B, height=260))

    # 2. RPV embrittlement — Eqs I.4.1a-b
    if "delta_DBTT" in window:
        fig_d = go.Figure()
        fig_d.add_trace(go.Scatter(
            x=t_y, y=np.asarray(window["delta_DBTT"]),
            name="Brittleness Increase (°C)", line=dict(color="#e74c3c"),
        ))
        fig_d.add_hline(y=56.0, line_dash="dot", line_color=COLORS["orange"],
                        annotation_text="NRC caution 56 °C")
        fig_d.add_vline(x=cursor, line_dash="dash", line_color=COLORS["orange"])
        fig_d.update_layout(
            title="Reactor Vessel Brittleness (ΔDBTT)",
            xaxis_title="Plant Age (years)", yaxis_title="Brittleness Increase (°C)",
        )
        figs.append(apply_plotly_theme(fig_d, height=260))

    # 3. Burnup accumulation — Eq I.2.1a
    fig_bu = go.Figure()
    fig_bu.add_trace(go.Scatter(
        x=t_y, y=np.asarray(window["BU"]),
        name="Burnup (MWd/tU)", line=dict(color=COLORS["orange"]),
    ))
    fig_bu.add_vline(x=cursor, line_dash="dash", line_color=COLORS["orange"])
    fig_bu.update_layout(
        title="Fuel Burnup Over Plant Life",
        xaxis_title="Plant Age (years)", yaxis_title="Burnup (MWd/tU)",
    )
    figs.append(apply_plotly_theme(fig_bu, height=260))

    # 4. Cladding oxide growth — Eqs I.4.3a-b
    if "delta_ox_um" in window:
        fig_ox = go.Figure()
        fig_ox.add_trace(go.Scatter(
            x=t_y, y=np.asarray(window["delta_ox_um"]),
            name="Oxide Thickness (μm)", line=dict(color="#9b59b6"),
        ))
        fig_ox.add_hline(
            y=DELTA_OX_LIMIT, line_dash="dot", line_color="#e74c3c",
            annotation_text=f"Limit {DELTA_OX_LIMIT:.0f} μm",
        )
        fig_ox.add_vline(x=cursor, line_dash="dash", line_color=COLORS["orange"])
        fig_ox.update_layout(
            title="Fuel Cladding Oxidation",
            xaxis_title="Plant Age (years)", yaxis_title="Oxide Thickness (μm)",
        )
        figs.append(apply_plotly_theme(fig_ox, height=260))

    # 5. Electrical output history — Eq I.2.5b
    fig_pe = go.Figure()
    fig_pe.add_trace(go.Scatter(
        x=t_y, y=np.asarray(window["P_elec_MW"]),
        name="Electrical Power (MW)", line=dict(color=COLORS["green"]),
    ))
    fig_pe.add_vline(x=cursor, line_dash="dash", line_color=COLORS["orange"])
    fig_pe.update_layout(
        title="Electrical Power Output",
        xaxis_title="Plant Age (years)", yaxis_title="Electrical Power (MW)",
    )
    figs.append(apply_plotly_theme(fig_pe, height=260))

    return figs


def figures_operational(window: dict, anchor: ZoomAnchor, plant_age_years: float) -> list:
    """
    Four OPERATIONAL charts: cycle boron curve, Xe/Sm equilibrium poison,
    power history, burnup rate vs target.

    Time axis is expressed in days from the start of the current fuel cycle.
    Arrays longer than 500 points are downsampled to prevent UI lag.

    Args:
        window:            baseline_window() slice (daily resolution)
        anchor:            current ZoomAnchor
        plant_age_years:   used to compute cycle-relative time axis
    """
    cycle_total = float(CYCLE_DAYS + OUTAGE_DAYS)
    plant_age_days = plant_age_years * 365.25
    cycle_start_days = float(int(plant_age_days / cycle_total)) * cycle_total

    t_y = np.asarray(window.get("t_years", []))
    if len(t_y) == 0:
        return []

    window = _window_ds(window)
    t_y = np.asarray(window.get("t_years", []))

    t_days_abs = t_y * 365.25
    t_days_rel = t_days_abs - cycle_start_days          # days since BOC this cycle
    cursor_day = anchor.t_anchor_years * 365.25 - cycle_start_days

    boron = np.asarray(window.get("B", np.zeros_like(t_y)))
    power = np.asarray(window.get("power_frac", np.ones_like(t_y)))
    bu = np.asarray(window.get("BU", np.zeros_like(t_y)))

    phi_arr = RATED_FLUX * np.maximum(power, 0.01)
    xe_arr = np.array([xenon_equilibrium(float(phi)) for phi in phi_arr])
    sm_arr = np.array([samarium_equilibrium(float(phi)) for phi in phi_arr])
    rho_xe = np.abs(pcm(-K_XE * xe_arr))
    rho_sm = np.abs(pcm(-K_SM * sm_arr))

    figs: list = []

    # 1. Cycle boron curve — Eq I.2.4
    fig_B = go.Figure()
    fig_B.add_trace(go.Scatter(
        x=t_days_rel, y=boron,
        name="Boron [ppm]", line=dict(color=COLORS["cyan"]),
    ))
    fig_B.add_vline(x=cursor_day, line_dash="dash", line_color=COLORS["orange"],
                    annotation_text="Now")
    fig_B.update_layout(
        title="Boron Concentration This Cycle",
        xaxis_title="Days Into Fuel Cycle", yaxis_title="Boron (ppm)",
    )
    figs.append(apply_plotly_theme(fig_B, height=260))

    # 2. Xe/Sm equilibrium poison — Eqs I.2.2, I.2.3
    fig_xs = go.Figure()
    fig_xs.add_trace(go.Scatter(
        x=t_days_rel, y=rho_xe,
        name="Xenon-135 (pcm)", line=dict(color="#9b59b6"),
    ))
    fig_xs.add_trace(go.Scatter(
        x=t_days_rel, y=rho_sm,
        name="Samarium-149 (pcm)", line=dict(color="#e67e22"),
    ))
    fig_xs.add_vline(x=cursor_day, line_dash="dash", line_color=COLORS["orange"])
    fig_xs.update_layout(
        title="Xenon & Samarium Poisoning Effect",
        xaxis_title="Days Into Fuel Cycle", yaxis_title="Reactivity Worth (pcm)",
    )
    figs.append(apply_plotly_theme(fig_xs, height=260))

    # 3. Power history
    fig_p = go.Figure()
    fig_p.add_trace(go.Scatter(
        x=t_days_rel, y=power * 100.0,
        name="Power [%]", line=dict(color=COLORS["green"]),
    ))
    fig_p.add_vline(x=cursor_day, line_dash="dash", line_color=COLORS["orange"])
    fig_p.update_layout(
        title="Reactor Power This Cycle",
        xaxis_title="Days Into Fuel Cycle", yaxis_title="Power (%)",
    )
    figs.append(apply_plotly_theme(fig_p, height=260))

    # 4. Burnup rate vs target — Eq I.2.1a
    if len(t_days_rel) > 1:
        dt = np.diff(t_days_rel)
        dt = np.where(np.abs(dt) < 1e-9, 1e-9, dt)
        bu_rate = np.concatenate([[0.0], np.diff(bu) / dt])
    else:
        bu_rate = np.zeros_like(bu)
    target_rate = P_RATED_TH / 1e6 / M_U_TONNES   # MWd/tU per day at rated power
    fig_bur = go.Figure()
    fig_bur.add_trace(go.Scatter(
        x=t_days_rel, y=bu_rate,
        name="Burnup Rate (MWd/tU/day)", line=dict(color=COLORS["orange"]),
    ))
    fig_bur.add_hline(
        y=target_rate, line_dash="dot", line_color=COLORS["cyan"],
        annotation_text=f"Target {target_rate:.1f} MWd/tU/day",
    )
    fig_bur.add_vline(x=cursor_day, line_dash="dash", line_color=COLORS["orange"])
    fig_bur.update_layout(
        title="Daily Burnup vs Target",
        xaxis_title="Days Into Fuel Cycle", yaxis_title="Burnup Rate (MWd/tU/day)",
    )
    figs.append(apply_plotly_theme(fig_bur, height=260))

    return figs


def figures_transient(sol=None, comps: dict | None = None, *, log_power: bool = False) -> list:
    """
    Four TRANSIENT Plotly charts: power transient, reactivity waterfall,
    post-SCRAM decay heat curve, DNBR trend.

    The decay heat chart is always shown (standalone ANS-5.1 projection)
    regardless of whether a simulation has run.

    Args:
        sol:       OdeResult from run_pwr_short; None → placeholder for power / DNBR plots
        comps:     reactivity component dict; None → skip reactivity waterfall
        log_power: if True, power panel uses logarithmic Y-axis (shows post-SCRAM tail)
    """
    from physics.thermal_hydraulics import (
        SafetyStatus,
        dnbr as compute_dnbr,
    )

    figs: list = []
    _t_plot_max = TRANSIENT_PLOT_WINDOW_S

    # ── Chart 1: 4-panel live transient subplot ────────────────────────────────
    # Primary view: n(t), ρ(t), T_fuel/T_cool, ρ_Xe — shared time axis.
    # Data wired directly to sol.y state indices from config.py.
    if sol is not None and comps is not None:
        figs.append(
            build_live_transient_subplots(
                sol, comps, log_power=log_power, t_plot_max_s=_t_plot_max,
            )
        )
    else:
        ph = go.Figure()
        ph.add_annotation(
            text="Run a TRANSIENT simulation to see the power trace",
            xref="paper", yref="paper", x=0.5, y=0.5, showarrow=False,
            font=dict(color=COLORS["muted"], size=13),
        )
        ph.update_layout(title="Reactor Power — run a simulation to see results")
        figs.append(apply_plotly_theme(ph, height=280))

    # ── Chart 3: Reactivity components time-series — Eqs I.1.1c, I.1.2, I.1.3 ─
    # All six feedback terms + bias, each as a separate trace; total overlaid.
    if sol is not None and comps is not None:
        t = sol.t

        # Assertion: six terms + bias must sum to total within 1 pcm at every point.
        # Trivially satisfied by reactivity_components() construction; retained as a
        # defensive guard against future refactors that might break the accounting.
        _sum = (
            np.asarray(comps["external"]) + np.asarray(comps["doppler"])
            + np.asarray(comps["moderator"]) + np.asarray(comps["xenon"])
            + np.asarray(comps["samarium"]) + np.asarray(comps["boron"])
            + np.asarray(comps["bias"])
        )
        _max_err_pcm = float(np.max(np.abs(_sum - np.asarray(comps["total"])))) * 1e5
        assert _max_err_pcm < 1.0, (
            f"Reactivity components do not sum to total within 1 pcm: "
            f"max error = {_max_err_pcm:.4e} pcm"
        )

        fig_rho = go.Figure()
        _display_names = {
            "total":     "Total",
            "external":  "Control Rods",
            "doppler":   "Doppler (Fuel Temp)",
            "moderator": "Moderator Temp",
            "xenon":     "Xenon-135",
            "samarium":  "Samarium-149",
            "boron":     "Boron",
        }
        _palette = {
            "total":     "#ffffff",
            "external":  COLORS["cyan"],
            "doppler":   "#e74c3c",
            "moderator": COLORS["green"],
            "xenon":     "#9b59b6",
            "samarium":  "#e67e22",
            "boron":     "#f1c40f",
        }
        for key, color in _palette.items():
            if key in comps:
                vals = np.asarray(comps[key])
                fig_rho.add_trace(go.Scatter(
                    x=t, y=pcm(vals), name=_display_names.get(key, key.capitalize()),
                    line=dict(color=color, width=2 if key == "total" else 1),
                ))
        fig_rho.add_hline(y=0.0, line_dash="dash", line_color=COLORS["muted"])
        _x_hi = min(_t_plot_max, float(t[-1]))
        fig_rho.update_layout(
            title="Reactivity Breakdown Over Time",
            xaxis_title="Time (seconds)", yaxis_title="Reactivity (pcm)",
            xaxis=dict(range=[0.0, _x_hi]),
        )
        figs.append(apply_plotly_theme(fig_rho, height=300))

    # ── Decay heat — rendered as a full interactive panel (ui/decay_heat_chart.py)
    # The log-log decay heat chart with SCRAM button, cooling bands, TMI-2 annotation,
    # and left-to-right animation is rendered directly in pwr_dashboard.py for
    # TRANSIENT mode (above the chart area).  No redundant figure added here.

    # ── 4. DNBR trend over transient ────────────────────────────────────
    if sol is not None:
        t = sol.t
        G_kg_m2s = MDOT_RATED / (0.094 * FUEL_ASSEMBLIES)  # APPROXIMATION: subchannel area
        dnbr_arr: list[float] = []
        for i in range(len(t)):
            nf = float(sol.y[IDX_N, i])
            T_cool_i = float(sol.y[IDX_TCOOL, i])
            q_lin_i = _q_linear_kW_m(nf)
            T_mid = T_INLET + (T_cool_i - T_INLET) * 0.5
            h_local = (CP_COOLANT / 1000.0) * T_mid
            result = compute_dnbr(q_lin_i, PRIMARY_PRESSURE_PSIA, G_kg_m2s, h_local)
            dnbr_arr.append(result.value if result.value < 1e6 else float("nan"))

        fig_dnbr = go.Figure()
        fig_dnbr.add_trace(go.Scatter(
            x=t, y=np.array(dnbr_arr),
            name="DNBR", line=dict(color=COLORS["cyan"]),
        ))
        fig_dnbr.add_hline(
            y=DNBR_LIMIT, line_dash="dash", line_color="#e74c3c",
            annotation_text=f"Limit {DNBR_LIMIT:.2f}",
        )
        fig_dnbr.add_hline(
            y=1.50, line_dash="dot", line_color=COLORS["orange"],
            annotation_text="Warning 1.50",
        )
        fig_dnbr.update_layout(
            title="Departure from Nucleate Boiling Ratio (DNBR)",
            xaxis_title="Time (seconds)", yaxis_title="DNBR",
            xaxis=dict(range=[0.0, min(_t_plot_max, float(t[-1]))]),
        )
        figs.append(apply_plotly_theme(fig_dnbr, height=280))

    return figs
