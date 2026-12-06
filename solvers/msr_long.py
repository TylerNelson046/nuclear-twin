# solvers/msr_long.py — MSR YEARLY-timescale quasi-static stepper (0-30 yr).
# Integrates the length-9 long-scale state at a CONSTANT sustained power fraction n:
#   [BU, N_Pm, N_Sm, Phi_graph, Phi_vessel, N_Th, N_Pa, N_U3, Corr]
# Signature MSR long-scale behaviors:
#   - ONLINE refueling: no outage; makeup holds fissile inventory (no BOC/EOC cliff) [M-11]
#   - graphite REPLACEMENT events when fast fluence hits the limit [M-13]
#   - salt redox/corrosion and vessel fluence KPIs [M-12],[M-14]
#   - (THORIUM) Th→Pa→U-233 breeding chain [M-19]; ENRICHED_U leaves idx 5-7 at 0 (INV-M8)
#   - AVAILABILITY vs CAPACITY factor reported separately [M-17a],[M-17b] (INV-M10)
# Under load following, `n` is the WEEKLY-AVERAGE demand from [M-22j] — the within-day
# manoeuvre lives in physics/msr/load_follow.py and never reaches this solver (MSRSpec §4).
# All solve_ivp calls: method='Radau' (MSRSpec.md §3). Spec ref: gate M8/M9/M9b/M11.

from __future__ import annotations

from typing import Any

import numpy as np
from scipy.integrate import solve_ivp

from config import (
    CR_TARGET_THORIUM,
    M_HM_MSR,
    MSR_FUEL_CYCLE_DEFAULT,
    MSR_FUEL_CYCLE_THORIUM,
    MSR_GRAPHITE_REPLACE_DAYS,
    MSR_LONG_IDX_BU,
    MSR_LONG_IDX_CORR,
    MSR_LONG_IDX_N_PA233,
    MSR_LONG_IDX_N_TH232,
    MSR_LONG_IDX_N_U233,
    MSR_LONG_IDX_PHI_GRAPH,
    MSR_LONG_IDX_PHI_VESSEL,
    MSR_LONG_IDX_PM,
    MSR_LONG_IDX_SM,
    MSR_LONG_STATE_LEN,
    N_U233_0_MSR,
    ODE_ATOL,
    ODE_METHOD,
    ODE_RTOL,
    P_RATED_MSR_TH,
    PA_TO_DECAY_TANK_DEFAULT,
    PHI_GRAPH_LIMIT_MSR,
    RATED_FLUX,
    REDOX_RATIO_SETPOINT_MSR,
    SIGMA_C_TH232,
)
from physics.msr import burnup, capacity, fuel_cycle, load_follow, materials, salt_chemistry, samarium

_YEAR_S = 365.25 * 86400.0


def _long_rhs(t: float, y: np.ndarray, n: float, fuel_cycle_name: str) -> np.ndarray:
    """Length-9 long-scale RHS at constant power fraction n. Spec [M-10]..[M-14],[M-19]."""
    phi = RATED_FLUX * n
    P_W = P_RATED_MSR_TH * n

    Pm = y[MSR_LONG_IDX_PM]
    Sm = y[MSR_LONG_IDX_SM]
    N_Th = y[MSR_LONG_IDX_N_TH232]
    N_Pa = y[MSR_LONG_IDX_N_PA233]
    N_U3 = y[MSR_LONG_IDX_N_U233]

    dy = np.zeros(MSR_LONG_STATE_LEN)
    dy[MSR_LONG_IDX_BU] = burnup.burnup_rate(P_W, M_HM_MSR)
    dPm, dSm = samarium.promethium_samarium_bateman(Pm, Sm, phi)
    dy[MSR_LONG_IDX_PM] = dPm
    dy[MSR_LONG_IDX_SM] = dSm
    dy[MSR_LONG_IDX_PHI_GRAPH] = materials.graphite_fluence_rate(n)
    dy[MSR_LONG_IDX_PHI_VESSEL] = materials.vessel_fluence_rate(n)

    # [M-12b] Hastelloy-N Cr-leaching depth. Redox is held at its setpoint by periodic
    # operator reduction ([M-12a]: "periodic reduction holds R_redox in a corrosion-safe
    # band"), so R is the controlled value, not a free state. The salt temperature comes
    # from the [M-22g] self-regulating balance — which barely moves with power, so unlike
    # the flux-driven fluences this term accrues on the CALENDAR and is essentially not
    # reduced by load following (MSRSpec [M-22j]).
    # APPROXIMATION: integrates at operating temperature through the short graphite-
    # replacement windows too (AF > 0.97 ⇒ < 3 % overstatement); the CF model is a
    # post-hoc weighting, not a shutdown in this ODE.
    dy[MSR_LONG_IDX_CORR] = salt_chemistry.corrosion_rate(
        REDOX_RATIO_SETPOINT_MSR, load_follow.self_regulating_fuel_temp_C(n),
    ) / _YEAR_S

    if fuel_cycle_name == MSR_FUEL_CYCLE_THORIUM:
        # Online reprocessing: feed Th to replace what is captured (holds N_Th); let U-233
        # evolve from breeding − burnout so net breeding (CR>1) shows as U-233 growth.
        F_feed_Th = SIGMA_C_TH232 * phi * N_Th
        dN_Th, dN_Pa, dN_U3 = fuel_cycle.breeding_chain_derivatives(
            N_Th, N_Pa, N_U3, phi,
            F_feed_Th=F_feed_Th, F_feed_U3=0.0,
            pa_to_decay_tank=PA_TO_DECAY_TANK_DEFAULT,
        )
        dy[MSR_LONG_IDX_N_TH232] = dN_Th
        dy[MSR_LONG_IDX_N_PA233] = dN_Pa
        dy[MSR_LONG_IDX_N_U233] = dN_U3
    return dy


def initial_long_state(fuel_cycle_name: str = MSR_FUEL_CYCLE_DEFAULT) -> np.ndarray:
    """
    Beginning-of-life long-scale state. Spec §2a (long-scale layout).

    Pm/Sm start at their equilibria; fluences at 0. For THORIUM, N_U3 starts at the design
    fissile density and N_Th is sized to the target breeding ratio [M-20]; ENRICHED_U leaves
    the thorium slots (idx 5-7) at 0 (INV-M8).
    """
    phi0 = RATED_FLUX
    y0 = np.zeros(MSR_LONG_STATE_LEN)
    y0[MSR_LONG_IDX_PM] = samarium.promethium_equilibrium(phi0)
    y0[MSR_LONG_IDX_SM] = samarium.samarium_equilibrium()
    if fuel_cycle_name == MSR_FUEL_CYCLE_THORIUM:
        y0[MSR_LONG_IDX_N_U233] = N_U233_0_MSR
        y0[MSR_LONG_IDX_N_TH232] = fuel_cycle.initial_breeding_inventory(N_U233_0_MSR, CR_TARGET_THORIUM)
    return y0


def run_msr_long(
    years: float = 30.0,
    n: float = 1.0,
    fuel_cycle_name: str = MSR_FUEL_CYCLE_DEFAULT,
    n_points: int = 361,
) -> dict[str, Any]:
    """
    Integrate the MSR long-scale state over `years`, applying graphite-replacement events.

    Integration proceeds in segments between graphite replacements: a terminal solve_ivp
    event fires when Phi_graph reaches PHI_GRAPH_LIMIT_MSR [M-13b]; Phi_graph resets to 0
    and integration resumes. Returns time series aligned to a uniform yearly grid plus the
    list of replacement times.

    Args:
        years:           horizon [yr]
        n:               constant sustained power fraction [dimensionless]; under load
                         following this is the weekly-average demand from [M-22j]
        fuel_cycle_name: ENRICHED_U or THORIUM [M-18]
        n_points:        number of uniform output points
    Returns:
        dict with 'years', 'BU' (at power n), 'BU_effective' (availability-weighted),
        'availability_factor' [M-17a], 'capacity_factor' = AF·n [M-17b], 'P_th_MW',
        'Pm', 'Sm', 'phi_graph', 'phi_vessel', 'corrosion_um', 'N_Th', 'N_Pa', 'N_U3',
        'breeding_ratio', 'graphite_life_frac', 'graphite_replacements' [yr list],
        'power_frac', and 'fuel_cycle'.
    """
    t_end = years * _YEAR_S
    t_grid = np.linspace(0.0, t_end, n_points)

    def _graphite_limit_event(t, y, *args):
        return y[MSR_LONG_IDX_PHI_GRAPH] - PHI_GRAPH_LIMIT_MSR
    _graphite_limit_event.terminal = True
    _graphite_limit_event.direction = 1.0

    y0 = initial_long_state(fuel_cycle_name)
    t_all: list[np.ndarray] = []
    y_all: list[np.ndarray] = []
    replacements: list[float] = []

    t_cur = 0.0
    y_cur = y0.copy()
    guard = 0
    while t_cur < t_end - 1.0 and guard < 100:
        guard += 1
        seg = solve_ivp(
            _long_rhs, (t_cur, t_end), y_cur,
            method=ODE_METHOD, rtol=ODE_RTOL, atol=ODE_ATOL,
            args=(n, fuel_cycle_name),
            events=_graphite_limit_event, dense_output=True, max_step=30.0 * 86400.0,
        )
        if not seg.success:
            raise RuntimeError(f"MSR long-scale integration failed at t={seg.t[-1]:.0f}s: {seg.message}")
        t_all.append(seg.t)
        y_all.append(seg.y)
        if seg.status == 1 and len(seg.t_events[0]) > 0:
            # graphite hit the fluence limit → replacement event
            t_cur = float(seg.t[-1])
            replacements.append(t_cur / _YEAR_S)
            y_cur = seg.y[:, -1].copy()
            y_cur[MSR_LONG_IDX_PHI_GRAPH] = 0.0   # fresh graphite [M-13b]
        else:
            break

    t_cat = np.concatenate(t_all)
    y_cat = np.concatenate(y_all, axis=1)
    # de-duplicate for interpolation (segment boundaries repeat a t)
    _, uniq = np.unique(t_cat, return_index=True)
    t_cat, y_cat = t_cat[uniq], y_cat[:, uniq]

    def _interp(row):
        return np.interp(t_grid, t_cat, y_cat[row])

    years = t_grid / _YEAR_S
    # Availability-weighted cumulative burnup: bu_at_power is ∫(P₀·n/M_HM)dt with the
    # reactor always up; scaling by AF(t) = uptime/elapsed gives the exact ∫ P·AF dt.
    # Because CF = AF·n [M-17b], this is identically (P₀/M_HM)·CF(t)·t — the headline
    # "Cumulative burnup" KPI. [M-11],[M-17]
    bu_at_power = _interp(MSR_LONG_IDX_BU)
    af_series = capacity.capacity_factor_series(years, replacements, MSR_GRAPHITE_REPLACE_DAYS)
    bu_effective = bu_at_power * af_series
    # [M-17a] availability: could the plant run?  [M-17b] capacity: did it run at rated?
    # These are DISTINCT and coincide only at baseload (n=1) — INV-M10.  Load following
    # moves CF only; the shortfall is deliberate curtailment, never lost availability.
    cf_series = af_series * float(n)

    phi_graph = _interp(MSR_LONG_IDX_PHI_GRAPH)
    N_Th = _interp(MSR_LONG_IDX_N_TH232)
    N_U3 = _interp(MSR_LONG_IDX_N_U233)
    cr = np.array([
        fuel_cycle.breeding_ratio(th, u3, RATED_FLUX * n) for th, u3 in zip(N_Th, N_U3)
    ]) if fuel_cycle_name == MSR_FUEL_CYCLE_THORIUM else np.zeros_like(t_grid)

    return {
        "years": years,
        "BU": bu_at_power,                   # cumulative burnup at power n, always-up [MWd/tU]
        "BU_effective": bu_effective,        # availability-weighted burnup (KPI) [MWd/tU]
        "availability_factor": af_series,    # AF(t) = uptime/elapsed [M-17a] [dimensionless]
        "capacity_factor": cf_series,        # CF(t) = AF·n [M-17b] [dimensionless]
        # Thermal power dispatched while the plant is UP (constant at sustained n) [MW].
        # AF is a cumulative-average, not an up/down flag, so it must NOT be folded in here
        # — use energy_th_MWd for anything cumulative.
        "P_th_MW": P_RATED_MSR_TH / 1e6 * float(n),
        # Cumulative thermal energy [MWd] — exact, not a quadrature: burnup is energy per
        # tonne of heavy metal [M-11a], so E = BU_effective · M_HM by definition.
        "energy_th_MWd": bu_effective * M_HM_MSR,
        "power_frac": float(n),              # sustained power fraction this run was solved at
        "Pm": _interp(MSR_LONG_IDX_PM),
        "Sm": _interp(MSR_LONG_IDX_SM),
        "phi_graph": phi_graph,
        "phi_vessel": _interp(MSR_LONG_IDX_PHI_VESSEL),
        "corrosion_um": _interp(MSR_LONG_IDX_CORR),   # Hastelloy-N Cr depletion depth [µm] [M-12b]
        "N_Th": N_Th,
        "N_Pa": _interp(MSR_LONG_IDX_N_PA233),
        "N_U3": N_U3,
        "breeding_ratio": cr,
        "graphite_life_frac": np.array([materials.graphite_remaining_life_fraction(p) for p in phi_graph]),
        "graphite_replacements": replacements,
        "fuel_cycle": fuel_cycle_name,
    }
