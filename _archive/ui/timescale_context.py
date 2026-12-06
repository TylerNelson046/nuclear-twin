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

import numpy as np
import plotly.graph_objects as go
import streamlit as st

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
    pcm,
)
from models.pwr.samarium import samarium_equilibrium
from models.pwr.xenon import xenon_equilibrium
from solvers.zoom import ZoomAnchor, make_anchor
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
        "desc": "Is the plant aging safely?  When is next refuel?  License expiration?",
        "color": COLORS["cyan"],
    },
    TimescaleMode.OPERATIONAL: {
        "icon": "⚙",
        "subtitle": "Cycle Mgmt",
        "desc": "Where are we in the fuel cycle?  Xe transient status?  Outage planning?",
        "color": COLORS["orange"],
    },
    TimescaleMode.TRANSIENT: {
        "icon": "⚡",
        "subtitle": "Real-time Ops",
        "desc": "Is this transient safe?  What are my margins?  Post-SCRAM status?",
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
            help=(
                "Shared anchor across all modes.  "
                "TRANSIENT mode draws initial conditions from the 60-yr baseline at this age."
            ),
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
    p_elec = float(snapshot.get("P_elec_MW", 0.0))
    p_rated_mwe = P_RATED_ELEC / 1e6
    cf = (p_elec / p_rated_mwe * 100.0) if p_rated_mwe > 0 else 0.0
    remaining = max(0.0, float(PWR_LIFETIME_YEARS) - plant_age_years)

    cards = [
        make_burnup_card(bu),
        make_rpv_embrittlement_card(dbtt),
        make_boron_card(boron),
        make_oxide_card(oxide),
        KPICard(
            label="Capacity factor",
            value=cf,
            unit="%",
            limit=60.0,
            warning_threshold=80.0,
            direction="higher_is_safer",
            description="Electrical output / rated output (Eq I.5.1)",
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
    from ui.kpi_card import KPICard, render_kpi_grid, make_boron_card, make_burnup_card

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

    cards = [
        KPICard(
            label="Days since refuel",
            value=days_since,
            unit="d",
            limit=float(CYCLE_DAYS),
            warning_threshold=float(CYCLE_DAYS) * 0.90,
            direction="lower_is_safer",
            description="Operating days elapsed since last refueling",
            display_max=float(CYCLE_DAYS) * 1.1,
        ),
        make_boron_card(boron),
        KPICard(
            label="Xe-135 poison",
            value=rho_xe_pcm,
            unit="pcm",
            limit=3200.0,
            warning_threshold=2800.0,
            direction="lower_is_safer",
            description="Xenon-135 equilibrium reactivity (Eq I.2.2)",
            display_max=3500.0,
        ),
        KPICard(
            label="Sm-149 poison",
            value=rho_sm_pcm,
            unit="pcm",
            limit=700.0,
            warning_threshold=630.0,
            direction="lower_is_safer",
            description="Samarium-149 equilibrium reactivity (Eq I.2.3)",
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
            description="Days remaining until scheduled refueling outage",
            display_max=float(CYCLE_DAYS),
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
    from ui.kpi_card import KPICard, render_kpi_grid, make_dnbr_card, make_fuel_temp_card, make_keff_card

    dh_ref_pct = _decay_heat_pct(t_post_scram_s)

    if sol is None or comps is None:
        # Placeholder cards — show structure without live values
        placeholder_cards = [
            KPICard("k-effective",  value=1.000, unit="Δk",  limit=1.005, warning_threshold=1.003,
                    direction="lower_is_safer",  description="Run a simulation to populate",
                    display_mode="k_effective"),
            KPICard("Reactivity ρ", value=0.0,   unit="pcm", limit=500.0, warning_threshold=200.0,
                    direction="lower_is_safer",  description="Total core reactivity (Eq I.1.1c)"),
            KPICard("DNBR",         value=3.0,   unit="—",   limit=1.30,  warning_threshold=1.50,
                    direction="higher_is_safer", description="Departure from Nucleate Boiling (W-3)"),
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
        KPICard(
            label="Reactivity ρ",
            value=abs(rho_pcm),          # show magnitude; sign in display value
            unit="pcm",
            limit=500.0,
            warning_threshold=200.0,
            direction="lower_is_safer",
            description=f"Total ρ = {rho_pcm:+.1f} pcm (Eq I.1.1c)",
            display_max=600.0,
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
        title="Boron letdown — Eq I.2.4",
        xaxis_title="Plant age [yr]", yaxis_title="Boron [ppm]",
    )
    figs.append(apply_plotly_theme(fig_B, height=260))

    # 2. RPV embrittlement — Eqs I.4.1a-b
    if "delta_DBTT" in window:
        fig_d = go.Figure()
        fig_d.add_trace(go.Scatter(
            x=t_y, y=np.asarray(window["delta_DBTT"]),
            name="ΔDBTT [°C]", line=dict(color="#e74c3c"),
        ))
        fig_d.add_hline(y=56.0, line_dash="dot", line_color=COLORS["orange"],
                        annotation_text="NRC caution 56 °C")
        fig_d.add_vline(x=cursor, line_dash="dash", line_color=COLORS["orange"])
        fig_d.update_layout(
            title="RPV embrittlement ΔDBTT — Eqs I.4.1a-b",
            xaxis_title="Plant age [yr]", yaxis_title="ΔDBTT [°C]",
        )
        figs.append(apply_plotly_theme(fig_d, height=260))

    # 3. Burnup accumulation — Eq I.2.1a
    fig_bu = go.Figure()
    fig_bu.add_trace(go.Scatter(
        x=t_y, y=np.asarray(window["BU"]),
        name="Burnup [MWd/tU]", line=dict(color=COLORS["orange"]),
    ))
    fig_bu.add_vline(x=cursor, line_dash="dash", line_color=COLORS["orange"])
    fig_bu.update_layout(
        title="Burnup accumulation — Eq I.2.1a",
        xaxis_title="Plant age [yr]", yaxis_title="Burnup [MWd/tU]",
    )
    figs.append(apply_plotly_theme(fig_bu, height=260))

    # 4. Cladding oxide growth — Eqs I.4.3a-b
    if "delta_ox_um" in window:
        fig_ox = go.Figure()
        fig_ox.add_trace(go.Scatter(
            x=t_y, y=np.asarray(window["delta_ox_um"]),
            name="δ_ox [μm]", line=dict(color="#9b59b6"),
        ))
        fig_ox.add_hline(
            y=DELTA_OX_LIMIT, line_dash="dot", line_color="#e74c3c",
            annotation_text=f"Limit {DELTA_OX_LIMIT:.0f} μm",
        )
        fig_ox.add_vline(x=cursor, line_dash="dash", line_color=COLORS["orange"])
        fig_ox.update_layout(
            title="Cladding oxide growth — Eqs I.4.3a-b",
            xaxis_title="Plant age [yr]", yaxis_title="δ_ox [μm]",
        )
        figs.append(apply_plotly_theme(fig_ox, height=260))

    # 5. Electrical output history — Eq I.2.5b
    fig_pe = go.Figure()
    fig_pe.add_trace(go.Scatter(
        x=t_y, y=np.asarray(window["P_elec_MW"]),
        name="P_elec [MW]", line=dict(color=COLORS["green"]),
    ))
    fig_pe.add_vline(x=cursor, line_dash="dash", line_color=COLORS["orange"])
    fig_pe.update_layout(
        title="Electrical output history — Eq I.2.5b",
        xaxis_title="Plant age [yr]", yaxis_title="P_elec [MW]",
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
        title="Cycle boron concentration — Eq I.2.4",
        xaxis_title="Days since BOC", yaxis_title="Boron [ppm]",
    )
    figs.append(apply_plotly_theme(fig_B, height=260))

    # 2. Xe/Sm equilibrium poison — Eqs I.2.2, I.2.3
    fig_xs = go.Figure()
    fig_xs.add_trace(go.Scatter(
        x=t_days_rel, y=rho_xe,
        name="Xe-135 [pcm]", line=dict(color="#9b59b6"),
    ))
    fig_xs.add_trace(go.Scatter(
        x=t_days_rel, y=rho_sm,
        name="Sm-149 [pcm]", line=dict(color="#e67e22"),
    ))
    fig_xs.add_vline(x=cursor_day, line_dash="dash", line_color=COLORS["orange"])
    fig_xs.update_layout(
        title="Poison reactivity (equilibrium) — Eqs I.2.2, I.2.3",
        xaxis_title="Days since BOC", yaxis_title="Poison [pcm]",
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
        title="Power history",
        xaxis_title="Days since BOC", yaxis_title="Power [%]",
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
        name="BU rate [MWd/tU/day]", line=dict(color=COLORS["orange"]),
    ))
    fig_bur.add_hline(
        y=target_rate, line_dash="dot", line_color=COLORS["cyan"],
        annotation_text=f"Target {target_rate:.1f} MWd/tU/day",
    )
    fig_bur.add_vline(x=cursor_day, line_dash="dash", line_color=COLORS["orange"])
    fig_bur.update_layout(
        title="Burnup rate vs target — Eq I.2.1a",
        xaxis_title="Days since BOC", yaxis_title="BU rate [MWd/tU/day]",
    )
    figs.append(apply_plotly_theme(fig_bur, height=260))

    return figs


def figures_transient(sol=None, comps: dict | None = None) -> list:
    """
    Four TRANSIENT Plotly charts: power transient, reactivity waterfall,
    post-SCRAM decay heat curve, DNBR trend.

    The decay heat chart is always shown (standalone ANS-5.1 projection)
    regardless of whether a simulation has run.

    Args:
        sol:    OdeResult from run_pwr_short; None → placeholder for power / DNBR plots
        comps:  reactivity component dict; None → skip reactivity waterfall
    """
    from physics.thermal_hydraulics import (
        SafetyStatus,
        dnbr as compute_dnbr,
    )

    figs: list = []

    # ── 1. Power transient ──────────────────────────────────────────────
    if sol is not None:
        t = sol.t
        n_frac = sol.y[IDX_N]
        fig_p = go.Figure()
        fig_p.add_trace(go.Scatter(
            x=t, y=n_frac * 100.0,
            name="Power [%]", line=dict(color=COLORS["green"]),
        ))
        fig_p.add_hline(y=100.0, line_dash="dot", line_color=COLORS["cyan"],
                        annotation_text="Rated")
        fig_p.add_hline(y=115.0, line_dash="dot", line_color="#e74c3c",
                        annotation_text="Trip setpoint (115 %)")
        fig_p.update_layout(
            title="Power transient — Eq I.1.1a",
            xaxis_title="Time [s]", yaxis_title="Power [%]",
        )
        figs.append(apply_plotly_theme(fig_p, height=280))
    else:
        ph = go.Figure()
        ph.add_annotation(
            text="Run a TRANSIENT simulation to see the power trace",
            xref="paper", yref="paper", x=0.5, y=0.5, showarrow=False,
            font=dict(color=COLORS["muted"], size=13),
        )
        ph.update_layout(title="Power transient — no simulation yet")
        figs.append(apply_plotly_theme(ph, height=280))

    # ── 2. Reactivity components time-series — Eqs I.1.1c, I.1.2, I.1.3 ──
    # Shows how each feedback component evolves over the transient.
    # The snapshot-in-time waterfall (ui/reactivity_waterfall.py) is rendered
    # above the chart area in pwr_dashboard.py for TRANSIENT mode.
    if sol is not None and comps is not None:
        t = sol.t
        fig_rho = go.Figure()
        _palette = {
            "total": "#ffffff",
            "external": COLORS["cyan"],
            "doppler": "#e74c3c",
            "moderator": COLORS["green"],
            "xenon": "#9b59b6",
            "samarium": "#e67e22",
            "boron": "#f1c40f",
        }
        for key, color in _palette.items():
            if key in comps:
                vals = np.asarray(comps[key])
                fig_rho.add_trace(go.Scatter(
                    x=t, y=pcm(vals), name=key.capitalize(),
                    line=dict(color=color, width=2 if key == "total" else 1),
                ))
        fig_rho.add_hline(y=0.0, line_dash="dash", line_color=COLORS["muted"])
        fig_rho.update_layout(
            title="Reactivity components (time-series) — Eqs I.1.1c, I.1.2, I.1.3",
            xaxis_title="Time [s]", yaxis_title="ρ [pcm]",
        )
        figs.append(apply_plotly_theme(fig_rho, height=300))

    # ── 3. Decay heat — rendered as a full interactive panel (ui/decay_heat_chart.py)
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
            title="DNBR trend — W-3 correlation (APPROXIMATION)",
            xaxis_title="Time [s]", yaxis_title="DNBR",
        )
        figs.append(apply_plotly_theme(fig_dnbr, height=280))

    return figs
