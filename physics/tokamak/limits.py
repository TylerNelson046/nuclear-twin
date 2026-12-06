# physics/tokamak/limits.py — Operational limits: Greenwald, Troyon-beta, q95 [T-3]..[T-5].
# Spec ref: TokamakSpec.md [T-3] (Greenwald density), [T-4] (Troyon normalized-beta),
#           [T-5] (safety factor q95). These are DIAGNOSTIC BOUNDARIES — imposed, not solved.

from __future__ import annotations

import math

from config import BETA_N_LIMIT_TOK, KEV_TO_J_TOK, MU0
from physics.tokamak.machines import Machine


def greenwald_density(machine: Machine) -> float:
    """
    Greenwald density limit. Spec [T-3] (S4).

    n_G[10^20 m^-3] = Ip[MA] / (pi * a^2[m^2])   ->  returned in SI [m^-3]

    Args:
        machine: reference-design parameter set
    Returns:
        n_G: Greenwald density limit [m^-3]  (ITER ~ 1.2e20)
    """
    n_G_1e20 = machine.Ip / (math.pi * machine.a**2)
    return n_G_1e20 * 1.0e20


def density_from_greenwald_fraction(machine: Machine, f_G: float) -> float:
    """
    Electron density from a Greenwald fraction driver. Spec [T-3].

    Args:
        machine: reference-design parameter set
        f_G:     Greenwald fraction n_e / n_G [-]
    Returns:
        n_e: electron density [m^-3]
    """
    return f_G * greenwald_density(machine)


def greenwald_fraction(machine: Machine, n_e: float) -> float:
    """Greenwald fraction f_G = n_e / n_G [-] (KPI; > 1 => disruption risk). Spec [T-3]."""
    n_G = greenwald_density(machine)
    return n_e / n_G if n_G > 0.0 else 0.0


def beta_toroidal(n_e: float, n_i: float, T_keV: float, B0: float) -> float:
    """
    Volume-averaged toroidal beta = plasma pressure / magnetic pressure. Spec [T-4].

    <p> = (n_e + n_i) * T   [Pa] ;   beta = <p> / (B0^2 / 2*mu0)

    Args:
        n_e:   electron density [m^-3]
        n_i:   total ion density [m^-3]
        T_keV: temperature [keV]
        B0:    on-axis toroidal field [T]
    Returns:
        beta: toroidal beta [dimensionless fraction]
    """
    p_pa = (n_e + n_i) * T_keV * KEV_TO_J_TOK
    p_mag = B0**2 / (2.0 * MU0)
    return p_pa / p_mag if p_mag > 0.0 else 0.0


def beta_normalized(machine: Machine, beta: float) -> float:
    """
    Normalized beta beta_N. Spec [T-4].

    beta_N = beta[%] * a[m] * B0[T] / Ip[MA]

    Args:
        machine: reference-design parameter set
        beta:    toroidal beta [fraction]
    Returns:
        beta_N: normalized beta [%.m.T/MA]
    """
    beta_pct = beta * 100.0
    return beta_pct * machine.a * machine.B0 / machine.Ip


def beta_limit_percent(machine: Machine) -> float:
    """Troyon beta limit [%]. Spec [T-4]: beta_max = beta_N,limit * Ip/(a*B0)."""
    return BETA_N_LIMIT_TOK * machine.Ip / (machine.a * machine.B0)


def beta_fraction(machine: Machine, beta: float) -> float:
    """Fraction of the Troyon limit f_beta = beta_N / beta_N,limit [-] (KPI). Spec [T-4]."""
    return beta_normalized(machine, beta) / BETA_N_LIMIT_TOK


def temperature_at_beta_limit(machine: Machine, n_e: float, n_i: float) -> float:
    """
    Temperature at which a plasma of this density sits exactly on the Troyon limit. Spec [T-4].

    Pure inversion of [T-4] (no new physics): beta is linear in T at fixed density, so
        beta_max = beta_N,limit * Ip / (a * B0) / 100      [fraction]
        T_limit  = beta_max * (B0^2 / 2*mu0) / ((n_e + n_i) * keV->J)

    Traces the Troyon boundary across the POPCON (n, T) plane: operating points ABOVE this
    curve exceed the pressure limit and are MHD-disruptive (spec section 1, item 4 — the
    limits frame the operating space).

    Args:
        machine: reference-design parameter set
        n_e:     electron density [m^-3]
        n_i:     total ion density [m^-3]
    Returns:
        T_limit: temperature on the Troyon boundary [keV] (inf for vanishing density)
    """
    denom = (n_e + n_i) * KEV_TO_J_TOK
    if denom <= 0.0:
        return float("inf")
    beta_max = beta_limit_percent(machine) / 100.0
    return beta_max * (machine.B0**2 / (2.0 * MU0)) / denom


def safety_factor_q95(machine: Machine) -> float:
    """
    Edge safety factor q95 (cylindrical estimate with shaping). Spec [T-5] (S5).

    q95 = (5*a^2*B0 / (R0*Ip)) * [ (1 + kappa^2*(1 + 2*delta^2 - 1.2*delta^3)) / 2 ]

    Args:
        machine: reference-design parameter set
    Returns:
        q95: edge safety factor [-]  (ITER ~ 3.0; q95 >= 2 for stability)
    """
    k, d = machine.kappa, machine.delta
    shape = (1.0 + k**2 * (1.0 + 2.0 * d**2 - 1.2 * d**3)) / 2.0
    q_cyl = 5.0 * machine.a**2 * machine.B0 / (machine.R0 * machine.Ip)
    return q_cyl * shape
