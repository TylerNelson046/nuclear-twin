# solvers/tokamak_long.py — Tokamak YEARLY lifetime integrator (neutron economy & aging).
# Integrates the length-5 long state y = [Phi_n, dpa, T2_inv, D_mag, E_elec] over plant years,
# driven by the settled short-scale operating point. Aging rates are ~constant at flat-top;
# tritium inventory carries a decay term. All solve_ivp calls: method='Radau' (INV-T8).
# Spec ref: TokamakSpec.md [T-17]..[T-20], gate T10.

from __future__ import annotations

from typing import Any

import numpy as np
from scipy.integrate import solve_ivp

from config import (
    DPA_LIMIT_TOK,
    ETA_ELECTRIC_TOK,
    FULL_POWER_YEAR_S,
    LAMBDA_T_TOK,
    ODE_ATOL,
    ODE_METHOD,
    ODE_RTOL,
    TBR_TARGET_TOK,
    TOK_LONG_IDX_DMAG,
    TOK_LONG_IDX_DPA,
    TOK_LONG_IDX_EELEC,
    TOK_LONG_IDX_PHI_N,
    TOK_LONG_IDX_T2,
    TOK_LONG_STATE_LEN,
    TOK_UPTIME_FRACTION,
    TOK_WALL_REPLACE_DAYS,
)
from physics.tokamak import lifetime, plant
from solvers.tokamak_short import TokamakDrivers, reference_drivers, solve_operating_point

# Tritium atom mass [kg] (3.016 u) — for inventory display only.
_M_TRITIUM_KG: float = 3.016 * 1.66053907e-27
_SPY: float = FULL_POWER_YEAR_S


def run_tokamak_long(
    machine_key: str,
    *,
    drivers: TokamakDrivers | None = None,
    years: float = 30.0,
    n_eval: int = 300,
    TBR: float = TBR_TARGET_TOK,
    uptime_fraction: float = TOK_UPTIME_FRACTION,
    eta_electric: float = ETA_ELECTRIC_TOK,
) -> dict[str, Any]:
    """
    Integrate the plant lifetime under a fixed flat-top operating point. Spec [T-16]..[T-20].

    Capacity factor is DERIVED here, not supplied — [T-16] CF = availability × uptime. The
    `uptime_fraction` is the flat-top duty (dwell/ramp overhead is intrinsic to a pulsed
    tokamak) and drives every neutron-aging rate; the availability factor falls out of the
    [T-18] first-wall REPLACEMENT schedule, exactly as the MSR derives it from graphite
    replacements ([M-17]). See config TOK_UPTIME_FRACTION / TOK_WALL_REPLACE_DAYS.

    Args:
        machine_key:     'ITER' or 'SPARC'
        drivers:         short-scale driver bundle (default: machine reference point)
        years:           lifetime horizon [yr]
        n_eval:          output points
        TBR:             tritium breeding ratio [-]
        uptime_fraction: flat-top duty [-] — full-power-equivalent years per calendar year
        eta_electric:    thermal->electric conversion efficiency [-] (hypothetical, [T-16])
    Returns:
        dict with time array [yr] and each long-state channel + derived life limits, plus the
        availability_factor / capacity_factor series and first-wall replacement schedule.
    """
    drv = drivers if drivers is not None else reference_drivers(machine_key)
    op = solve_operating_point(drv)
    u = float(uptime_fraction)

    gamma_n = lifetime.neutron_wall_loading(op.P_n, drv.machine)
    dpa_per_yr = lifetime.dpa_rate(gamma_n)
    mag = lifetime.magnet_dose(gamma_n, drv.machine)
    burn_rate = lifetime.tritium_burn_rate(op.P_fus)          # atoms/s
    bop = plant.plant_output(op.P_fus, op.P_aux, op.P_brem, eta_electric=eta_electric)
    P_electric_MW = bop.P_electric / 1.0e6

    # Per-year rates (independent variable = years); tritium decay uses per-year constant.
    # Aging accrues at the flat-top duty `u` (full-power-equivalent years per calendar year).
    lam_T_per_yr = LAMBDA_T_TOK * _SPY
    breed_atoms_per_yr = (TBR - 1.0) * burn_rate * _SPY * u

    def _rhs(_t: float, y: np.ndarray) -> np.ndarray:
        dy = np.zeros(TOK_LONG_STATE_LEN)
        dy[TOK_LONG_IDX_PHI_N] = gamma_n * u                  # MW.yr/m^2 per yr
        dy[TOK_LONG_IDX_DPA] = dpa_per_yr * u                 # dpa per yr
        dy[TOK_LONG_IDX_T2] = breed_atoms_per_yr - lam_T_per_yr * y[TOK_LONG_IDX_T2]
        dy[TOK_LONG_IDX_DMAG] = mag.dose_rate * u             # n/m^2 per yr
        dy[TOK_LONG_IDX_EELEC] = P_electric_MW * u            # MW.yr per yr (at duty; AF applied below)
        return dy

    y0 = np.zeros(TOK_LONG_STATE_LEN)
    t_eval = np.linspace(0.0, years, n_eval)
    sol = solve_ivp(
        _rhs, (0.0, years), y0,
        method=ODE_METHOD, rtol=ODE_RTOL, atol=ODE_ATOL, t_eval=t_eval,
    )
    if not sol.success:
        raise RuntimeError(f"Tokamak long-scale integration failed: {sol.message}")

    # [T-16] Availability & capacity factor. The first wall is a swappable consumable [T-18]:
    # reaching DPA_LIMIT triggers a planned replacement outage, and those outages set the
    # availability factor. CF = availability × uptime × load — a derived KPI, never a user input.
    wall_life_cal = lifetime.first_wall_life_years(gamma_n) / u if u > 0.0 else float("inf")
    magnet_life_cal = mag.life_years / u if u > 0.0 else float("inf")
    replacements = lifetime.first_wall_replacements(wall_life_cal, years)
    af_series = lifetime.availability_series(sol.t, replacements, TOK_WALL_REPLACE_DAYS)
    # Load factor: the chosen flat-top's fusion output as a fraction of the machine's rated
    # design power — the tokamak analogue of the MSR/PWR sustained-power fraction `n` in
    # CF = AF·n. Weaker discharges (lower density/heating/confinement → less P_fus) deliver
    # below nameplate, so CF falls; clamped to 1 because the balance-of-plant is sized for the
    # rated output and cannot ship more than nameplate even from a super-charged discharge.
    p_fus_ref_MW = float(drv.machine.P_fus_ref)
    load_factor = min(1.0, max(0.0, (op.P_fus / 1.0e6) / p_fus_ref_MW)) if p_fus_ref_MW > 0.0 else 0.0
    cf_series = af_series * u * load_factor
    # Uptime-weighted energy, made availability-weighted so cumulative electricity reflects the
    # outages too (∝ operating days, monotone non-decreasing). Mirrors MSR bu_effective = bu·AF.
    e_elec_effective = sol.y[TOK_LONG_IDX_EELEC] * af_series
    # Per-wall (sawtooth) dpa: each replacement installs a fresh wall at 0 dpa, so the CURRENT
    # wall's damage is the cumulative dpa minus one limit per replacement already taken. This is
    # the honest "how battered is the wall in service now" — cumulative dpa would keep climbing
    # past DPA_LIMIT as if a single wall soaked it all up. [T-18].
    n_prior = np.array([sum(1 for r in replacements if r <= t) for t in sol.t], dtype=float)
    wall_dpa = np.maximum(0.0, sol.y[TOK_LONG_IDX_DPA] - DPA_LIMIT_TOK * n_prior)

    t2_atoms = sol.y[TOK_LONG_IDX_T2]
    return {
        "machine": drv.machine.key,
        "t_years": sol.t,
        "phi_n": sol.y[TOK_LONG_IDX_PHI_N],           # MW.yr/m^2
        "dpa": sol.y[TOK_LONG_IDX_DPA],               # cumulative dpa (all walls) [T-18]
        "wall_dpa": wall_dpa,                          # current wall's dpa (sawtooth) [T-18]
        "t2_kg": t2_atoms * _M_TRITIUM_KG,            # kg
        "d_mag": sol.y[TOK_LONG_IDX_DMAG],            # n/m^2
        "e_elec": e_elec_effective,                   # MW.yr (availability-weighted, [T-16])
        # [T-16] availability & capacity factor time series + the schedule behind them.
        "availability_factor": af_series,             # AF(t) = uptime/elapsed [-]
        "capacity_factor": cf_series,                 # CF(t) = AF·uptime·load [-] (the KPI)
        "wall_replacements": replacements,            # first-wall replacement calendar years [yr]
        "uptime_fraction": u,                         # flat-top duty [-] (aging driver)
        "load_factor": load_factor,                   # P_fus / rated design power [-] (0..1)
        # operating-point + life diagnostics
        "gamma_n": gamma_n,                            # MW/m^2
        "dpa_per_yr": dpa_per_yr * u,
        "first_wall_life_yr": wall_life_cal,          # calendar yr per wall (= replacement interval)
        "magnet_life_yr": magnet_life_cal,            # calendar yr — non-replaceable coils [T-20]
        "tbr": TBR,
        "tritium_self_sufficient": lifetime.tritium_self_sufficient(TBR),
        "P_fus_MW": op.P_fus / 1.0e6,
        "P_electric_MW": P_electric_MW,
        "Q_eng": bop.Q_eng,
        "eta_electric": eta_electric,
        "cf": float(cf_series[-1]),                   # lifetime-average CF (KPI scalar) [T-16]
        # Flat-top power flows [T-16] and tritium burn [T-19], surfaced so the UI can plot the
        # plant's energy balance and fuel consumption without re-deriving any physics.
        # Settled flat-top diagnostics, so the UI can test the discharge against the
        # [T-3]/[T-4]/[T-5] disruption boundaries without re-solving the operating point.
        "op": op,
        "Q": op.Q,
        "P_aux_MW": op.P_aux / 1.0e6,
        "P_brem_MW": op.P_brem / 1.0e6,
        "P_thermal_MW": bop.P_thermal / 1.0e6,
        "P_recirc_MW": bop.P_recirc / 1.0e6,
        "P_net_MW": P_electric_MW - bop.P_recirc / 1.0e6,
        "t_burn_kg_per_yr": burn_rate * _SPY * u * _M_TRITIUM_KG,
    }
