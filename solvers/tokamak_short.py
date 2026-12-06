# solvers/tokamak_short.py — Tokamak MICRO/MESO integrator + steady-state operating point.
# Integrates the length-2 short-scale state y = [W, n_He] under the full 0D power balance
# [T-15] with a self-consistent IPB98(y,2) confinement time [T-8]. The steady-state
# operating point is found by integrating to the burning attractor (robust vs the stiff
# multi-root landscape near ignition), then read from the settled state.
# All solve_ivp calls: method='Radau', rtol=1e-6, atol=1e-9 (TokamakSpec.md §4, INV-T8).
# Raises RuntimeError if sol.success is False. Spec ref: TokamakSpec.md [T-15], gates T7/T8.

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

import numpy as np
from scipy.integrate import solve_ivp

from config import (
    ODE_ATOL,
    ODE_METHOD,
    ODE_RTOL,
    TOK_IDX_NHE,
    TOK_IDX_W,
)
from physics.tokamak import geometry, limits, losses, power_balance, state
from physics.tokamak.machines import Machine, get_machine

PauxFunc = Callable[[float], float]


@dataclass(frozen=True)
class TokamakDrivers:
    """Short-scale driver inputs (§2b). Density is a controlled flat-top (fixed n_e)."""

    machine: Machine
    f_G: float          # Greenwald fraction -> n_e [-]
    Z_eff: float        # effective charge [-]
    P_aux_MW: float     # steady auxiliary heating [MW]
    H98: float = 1.0    # H-mode confinement multiplier [-]

    @property
    def n_e(self) -> float:
        """Electron density from Greenwald fraction [m^-3]. Spec [T-3]."""
        return limits.density_from_greenwald_fraction(self.machine, self.f_G)


def make_aux_step(t_step_s: float, P_before_MW: float, P_after_MW: float) -> PauxFunc:
    """Auxiliary-heating schedule: a single step from P_before to P_after at t_step."""
    return lambda t: (P_after_MW if t >= t_step_s else P_before_MW)


def _rhs(t: float, y: np.ndarray, drv: TokamakDrivers, p_aux_func: PauxFunc) -> np.ndarray:
    """Right-hand side of the length-2 tokamak short-scale ODE [T-15]."""
    W = max(float(y[TOK_IDX_W]), 0.0)
    n_He = max(float(y[TOK_IDX_NHE]), 0.0)
    d = power_balance.diagnostics(
        drv.machine, W, n_He,
        n_e=drv.n_e, Z_eff=drv.Z_eff, P_aux_MW=p_aux_func(t), H98=drv.H98,
    )
    return np.array([d.dW_dt, d.dnHe_dt], dtype=float)


def build_initial_state(drv: TokamakDrivers, T0_keV: float = 6.0, n_He0: float = 0.0) -> np.ndarray:
    """
    Build a short-scale initial state at temperature T0. Spec §2a.

    Args:
        drv:    driver bundle (sets n_e, machine geometry)
        T0_keV: initial volume-averaged temperature [keV]
        n_He0:  initial helium-ash density [m^-3]
    Returns:
        y0: length-2 state [W, n_He]
    """
    V = geometry.plasma_volume(drv.machine)
    comp = losses.fuel_composition(drv.n_e, n_He0, drv.Z_eff)
    W0 = geometry.W_from_temperature(T0_keV, drv.n_e, comp.n_i, V)
    return state.initial_state(W0, n_He0)


def run_tokamak_short(
    drv: TokamakDrivers,
    *,
    y0: np.ndarray | None = None,
    t_end_s: float = 60.0,
    n_eval: int = 600,
    p_aux_func: PauxFunc | None = None,
    T0_keV: float = 6.0,
) -> Any:
    """
    Integrate the short-scale power balance over [0, t_end_s]. Spec [T-15], gate T7.

    Args:
        drv:        driver bundle
        y0:         initial state (default: built at T0_keV, no ash)
        t_end_s:    integration horizon [s]
        n_eval:     number of output points
        p_aux_func: optional time-dependent P_aux(t) [MW]; default steady drv.P_aux_MW
        T0_keV:     initial temperature if y0 not supplied [keV]
    Returns:
        scipy solve_ivp solution (raises RuntimeError on failure).
    """
    if y0 is None:
        y0 = build_initial_state(drv, T0_keV=T0_keV)
    if p_aux_func is None:
        p_aux_func = lambda _t: drv.P_aux_MW  # noqa: E731
    t_eval = np.linspace(0.0, t_end_s, n_eval)
    sol = solve_ivp(
        _rhs, (0.0, t_end_s), y0,
        method=ODE_METHOD, rtol=ODE_RTOL, atol=ODE_ATOL,
        t_eval=t_eval, args=(drv, p_aux_func),
    )
    if not sol.success:
        raise RuntimeError(f"Tokamak short-scale integration failed: {sol.message}")
    return sol


def solve_operating_point(
    drv: TokamakDrivers,
    *,
    t_settle_s: float = 120.0,
    T0_keV: float = 6.0,
) -> power_balance.TokamakDiagnostics:
    """
    Steady-state flat-top operating point. Spec [T-15]=0, gate T8.

    Integrates to the burning attractor and returns the settled diagnostics. Robust to the
    stiff multi-equilibrium landscape near ignition (time-integration selects the physically
    stable branch). Anchors A1/A2/A6/A7 are validated against this.

    Args:
        drv:        driver bundle
        t_settle_s: settle horizon [s] (>> tau_E)
        T0_keV:     seed temperature [keV]
    Returns:
        TokamakDiagnostics at the settled operating point.
    """
    sol = run_tokamak_short(drv, t_end_s=t_settle_s, n_eval=400, T0_keV=T0_keV)
    W_f = float(sol.y[TOK_IDX_W, -1])
    nHe_f = float(sol.y[TOK_IDX_NHE, -1])
    return power_balance.diagnostics(
        drv.machine, W_f, nHe_f,
        n_e=drv.n_e, Z_eff=drv.Z_eff, P_aux_MW=drv.P_aux_MW, H98=drv.H98,
    )


def reference_drivers(machine_key: str) -> TokamakDrivers:
    """Reference-point drivers for a machine (default slider positions). Spec §3."""
    m = get_machine(machine_key)
    return TokamakDrivers(
        machine=m, f_G=m.fG_ref, Z_eff=m.Zeff_ref, P_aux_MW=m.P_aux_ref, H98=1.0,
    )
