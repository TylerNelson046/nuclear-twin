# helion/core/lifetime_solver.py — Long-scale 1-year core lifetime ODE integrator.
# Mirrors solvers/long_scale.py (PWR burnup / materials quasi-static stepper).
# Quasi-static pulsed burn: duty = R_pulse × pulse_width; plasma ODE not re-run each step.
# All solve_ivp calls: method='Radau', rtol=1e-6, atol=1e-9 (Assumption A2).
# Spec refs: Eqs II.2.1–II.2.7 (fuel depletion, dpa, Z_eff/τ_E over 1-year horizon).

from __future__ import annotations

from typing import Any

import numpy as np
from scipy.integrate import solve_ivp

from helion.config import (
    HELION_N_D_INIT,
    HELION_N_HE3_INIT,
    LAMBDA_TRITIUM,
)

# ── Long-scale state vector layout — length 4, fixed order ───────────────────
#   [N_D_bulk, N_He3_bulk, N_T, dpa]
#    0         1           2    3
LONG_STATE_LEN: int = 4
LONG_IDX_N_D: int   = 0   # machine deuterium bulk inventory [atoms]
LONG_IDX_N_HE3: int = 1   # machine He-3 bulk inventory [atoms]
LONG_IDX_N_T: int   = 2   # cumulative in-machine tritium [atoms]
LONG_IDX_DPA: int   = 3   # first-wall dpa [dimensionless]

# ODE solver settings (Assumption A2)
_ODE_METHOD = "Radau"
_ODE_RTOL   = 1e-6
_ODE_ATOL   = 1e-9

_S_PER_YEAR: float = 365.25 * 86400.0   # seconds per Julian year


def build_initial_state(
    N_D: float | None = None,
    N_He3: float | None = None,
) -> np.ndarray:
    """
    Build the long-scale initial state vector [N_D_bulk, N_He3_bulk, N_T, dpa]. Eq II.2.1

    Args:
        N_D:   initial machine deuterium bulk inventory [atoms]; None → config default
        N_He3: initial machine He-3 bulk inventory [atoms]; None → config default

    Returns:
        y0: length-4 state vector [atoms, atoms, atoms, dimensionless]
    """
    _N_D   = float(N_D)   if N_D   is not None else HELION_N_D_INIT
    _N_He3 = float(N_He3) if N_He3 is not None else HELION_N_HE3_INIT
    y0 = np.zeros(LONG_STATE_LEN)
    y0[LONG_IDX_N_D]   = _N_D
    y0[LONG_IDX_N_HE3] = _N_He3
    y0[LONG_IDX_N_T]   = 0.0
    y0[LONG_IDX_DPA]   = 0.0
    return y0


def _lifetime_rhs(t: float, y: np.ndarray, params: dict) -> list[float]:
    """
    Right-hand side of the 4-state long-scale lifetime ODE. Eqs II.2.1, II.2.3, II.2.6-7

    Uses precomputed per-pulse rates from the 3F averaged evaluator so the full
    pulse ODE is never re-run inside this integrator (per 3G.1 design).

    Degradation feedback (Eq II.2.7 coupling): when params carries a dpa-indexed
    rate grid ("dpa_grid" + *_grid arrays), every rate is interpolated at the CURRENT
    dpa state. As Z_eff rises and τ_E falls the burn cools, so the burn, tritium and
    dpa rates all drift downward over the core life. Without a grid (scalar keys only)
    the rates are held constant — backward-compatible with the pre-feedback design.

    State: [N_D_bulk, N_He3_bulk, N_T, dpa]

    Args:
        t:      time [s]
        y:      length-4 state vector
        params: dict with keys (set by run_lifetime). Scalar form:
                  r_dN_D_bulk   — D bulk depletion rate [atoms/s]
                  r_dN_He3_bulk — He-3 bulk depletion rate [atoms/s]
                  r_N_T_prod    — tritium production rate [atoms/s]
                  dpa_rate_s    — first-wall dpa accumulation rate [s⁻¹]
                  N_D_supply    — external D feed rate [atoms/s]
                  N_He3_supply  — external He-3 feed rate [atoms/s]
                Optional dpa-feedback grid (monotonic dpa_grid, ascending):
                  dpa_grid, r_dN_D_bulk_grid, r_dN_He3_bulk_grid,
                  r_N_T_prod_grid, dpa_rate_grid

    Returns:
        dydt: length-4 derivative vector
    """
    N_T = max(y[LONG_IDX_N_T], 0.0)
    dpa = max(y[LONG_IDX_DPA], 0.0)

    grid = params.get("dpa_grid")
    if grid is not None:
        # Eq II.2.7 feedback: interpolate each rate at the current dpa.
        # np.interp clamps to the endpoint beyond the grid (saturated degradation).
        r_D       = float(np.interp(dpa, grid, params["r_dN_D_bulk_grid"]))
        r_He3     = float(np.interp(dpa, grid, params["r_dN_He3_bulk_grid"]))
        r_T       = float(np.interp(dpa, grid, params["r_N_T_prod_grid"]))
        dpa_rate  = float(np.interp(dpa, grid, params["dpa_rate_grid"]))
    else:
        r_D      = params["r_dN_D_bulk"]
        r_He3    = params["r_dN_He3_bulk"]
        r_T      = params["r_N_T_prod"]
        dpa_rate = params["dpa_rate_s"]

    # Eq II.2.1: bulk fuel depletion (quasi-static per-pulse rate × rep rate).
    # No state-dependent fuel gate here; exhaustion is corrected analytically in
    # run_lifetime() post-processing.
    dN_D_dt   = -r_D   + params["N_D_supply"]
    dN_He3_dt = -r_He3 + params["N_He3_supply"]

    # Eq II.2.3 T production + radioactive decay λ_T × N_T
    dN_T_dt   = r_T - LAMBDA_TRITIUM * N_T

    # Eq II.2.6: dpa accumulation (drifts with degradation when grid supplied)
    d_dpa_dt  = dpa_rate

    return [dN_D_dt, dN_He3_dt, dN_T_dt, d_dpa_dt]


def run_lifetime(
    sim_years: float = 1.0,
    *,
    r_pulse_hz: float | None = None,
    pulse_width_s: float | None = None,
    T_burn_keV: float | None = None,
    eta_direct: float = 0.0,
    P_heat_W: float | None = None,
    N_D_supply: float = 0.0,
    N_He3_supply: float = 0.0,
    y0: np.ndarray | None = None,
    pts_per_day: float = 2.0,
    per_pulse_rates: dict[str, float] | None = None,
) -> dict[str, Any]:
    """
    Integrate the Helion 1-year core lifetime ODE. Eqs II.2.1–II.2.7

    Uses pre-averaged per-pulse rates supplied by modes/lifetime.run() (which
    obtains them from multi_pulse.evaluate_pulse) so the full pulse ODE is
    never re-run per integration step.

    Args:
        sim_years:       simulation horizon [years]; must be > 0
        r_pulse_hz:      pulse repetition rate [Hz]; None → config default
        pulse_width_s:   burn window per pulse [s]; None → config default
        T_burn_keV:      quasi-static burn temperature [keV]; None → config default
        eta_direct:      direct conversion efficiency [dimensionless] (user-supplied, A11)
        P_heat_W:        auxiliary heating [W]; None → config default
        N_D_supply:      external D feed rate [atoms/s]
        N_He3_supply:    external He-3 feed rate [atoms/s]
        y0:              optional initial state; None → build_initial_state()
        pts_per_day:     output resolution [points/day]
        per_pulse_rates: precomputed per-pulse quantities from evaluate_pulse.
                         Required keys:
                           r_dN_D_bulk    [atoms/s]
                           r_dN_He3_bulk  [atoms/s]
                           r_N_T_prod     [atoms/s]
                           dpa_rate_s     [s⁻¹]

    Returns:
        dict with keys:
            t_s, t_days, t_years    — time arrays [s / days / yr]
            N_D, N_He3, N_T, dpa   — state arrays
            r_pulse_hz, pulse_width_s, T_burn_keV, eta_direct, P_heat_W, sim_years
            per_pulse_rates         — echo of rates used

    Raises:
        ValueError:   if sim_years ≤ 0, y0 length wrong, or per_pulse_rates is None
        RuntimeError: if Radau integration fails
    """
    from helion.config import (
        HELION_P_HEAT_W,
        HELION_PULSE_WIDTH_S,
        HELION_R_PULSE_HZ,
        HELION_T_BURN_KEV,
    )

    if sim_years <= 0.0:
        raise ValueError(f"sim_years must be > 0, got {sim_years}")
    if per_pulse_rates is None:
        raise ValueError(
            "per_pulse_rates is required. Call modes/lifetime.run() which computes "
            "them via multi_pulse.evaluate_pulse()."
        )

    _r_hz = r_pulse_hz    if r_pulse_hz    is not None else HELION_R_PULSE_HZ
    _pw_s = pulse_width_s if pulse_width_s is not None else HELION_PULSE_WIDTH_S
    _T    = T_burn_keV    if T_burn_keV    is not None else HELION_T_BURN_KEV
    _Ph   = P_heat_W      if P_heat_W      is not None else HELION_P_HEAT_W

    _y0 = y0 if y0 is not None else build_initial_state()
    if len(_y0) != LONG_STATE_LEN:
        raise ValueError(f"y0 must have length {LONG_STATE_LEN}, got {len(_y0)}")

    t0 = 0.0
    tf = sim_years * _S_PER_YEAR
    n_pts = max(int(pts_per_day * 365.25 * sim_years), 2)
    t_eval = np.linspace(t0, tf, n_pts)

    rhs_params = {
        "r_dN_D_bulk":   per_pulse_rates["r_dN_D_bulk"],
        "r_dN_He3_bulk": per_pulse_rates["r_dN_He3_bulk"],
        "r_N_T_prod":    per_pulse_rates["r_N_T_prod"],
        "dpa_rate_s":    per_pulse_rates["dpa_rate_s"],
        "N_D_supply":    N_D_supply,
        "N_He3_supply":  N_He3_supply,
    }

    # Optional Eq II.2.7 degradation-feedback grid: pass dpa-indexed rate arrays
    # through to the RHS for interpolation. Scalar keys above remain the dpa=0
    # (undegraded) values and drive the analytic fuel-exhaustion correction below
    # (conservative: degradation only slows depletion, so true exhaustion is later).
    if per_pulse_rates.get("dpa_grid") is not None:
        for _k in (
            "dpa_grid", "r_dN_D_bulk_grid", "r_dN_He3_bulk_grid",
            "r_N_T_prod_grid", "dpa_rate_grid",
        ):
            rhs_params[_k] = per_pulse_rates[_k]

    sol = solve_ivp(
        _lifetime_rhs,
        (t0, tf),
        _y0,
        method=_ODE_METHOD,
        rtol=_ODE_RTOL,
        atol=_ODE_ATOL,
        args=(rhs_params,),
        t_eval=t_eval,
        dense_output=False,
    )
    if not sol.success:
        raise RuntimeError(
            f"Lifetime ODE failed at t={sol.t[-1] / _S_PER_YEAR:.3f} yr: {sol.message}"
        )

    t_s   = sol.t

    # ── Fuel exhaustion post-correction ──────────────────────────────────────
    # The RHS is linear (no state gate), so N_D/N_He3 may go negative.
    # Analytically compute when each fuel runs out and correct arrays.
    r_D   = per_pulse_rates["r_dN_D_bulk"]   - N_D_supply
    r_He3 = per_pulse_rates["r_dN_He3_bulk"] - N_He3_supply
    t_D_exhaust   = _y0[LONG_IDX_N_D]   / r_D   if r_D   > 0.0 else tf + 1.0
    t_He3_exhaust = _y0[LONG_IDX_N_HE3] / r_He3 if r_He3 > 0.0 else tf + 1.0
    t_exhaust     = min(t_D_exhaust, t_He3_exhaust, tf)

    # Fuel inventories: clip to zero after exhaustion
    N_D   = np.maximum(sol.y[LONG_IDX_N_D],   0.0)
    N_He3 = np.maximum(sol.y[LONG_IDX_N_HE3], 0.0)

    # DPA: freeze at value when fuel runs out
    dpa_at_exhaust = per_pulse_rates["dpa_rate_s"] * t_exhaust
    dpa_raw        = np.maximum(sol.y[LONG_IDX_DPA], 0.0)
    dpa            = np.minimum(dpa_raw, dpa_at_exhaust)

    # Tritium: pure radioactive decay after fuel exhaustion
    N_T_raw = sol.y[LONG_IDX_N_T]
    if t_exhaust < tf:
        N_T_at_exhaust = float(np.interp(t_exhaust, t_s, N_T_raw))
        N_T = np.where(
            t_s <= t_exhaust,
            np.maximum(N_T_raw, 0.0),
            N_T_at_exhaust * np.exp(-LAMBDA_TRITIUM * (t_s - t_exhaust)),
        )
    else:
        N_T = np.maximum(N_T_raw, 0.0)

    return {
        "t_s":             t_s,
        "t_days":          t_s / 86400.0,
        "t_years":         t_s / _S_PER_YEAR,
        "N_D":             N_D,
        "N_He3":           N_He3,
        "N_T":             N_T,
        "dpa":             dpa,
        "r_pulse_hz":      _r_hz,
        "pulse_width_s":   _pw_s,
        "T_burn_keV":      _T,
        "eta_direct":      eta_direct,
        "P_heat_W":        _Ph,
        "sim_years":       sim_years,
        "per_pulse_rates": per_pulse_rates,
    }
