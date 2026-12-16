"""Adiabatic compression dynamics for the Helion FRC 0D model.

Implements FaithfulHelionSpec.md §3.2 ([H-5], [H-6]).

STATUS — NON-LIVE REFERENCE (Phase F): the live Helion pulse (``physics/helion/single_pulse.py``)
does not import this module; it integrates [H-5]/[H-6] inside its own right-hand side. This module is
the Step 2 gate reference implementation, exercised only by ``tests/helion/test_compression.py``, and
no test cross-checks it against the live pulse. Retained by Tyler's Phase F waiver of literal
Decision 7 (see ``tests/test_phase_f_cleanup.py``).

Single temperature, losses OFF. B_w(t) externally driven.

Derivation of the T-ODE (form a):
  From [H-5]: psi_p=const → r_s=sqrt(2·psi_p/(π·B_w)) → r_s∝B_w^(-1/2).
  From [H-4]+N_i=const: V = 5·μ₀·N_i·keV_J·T/(β·B_w²), so dV holds dT and dB_w.
  From p·V^γ=const (γ=5/3), substituting p=β·B_w²/(2μ₀):
      dT/dt = (2/5)·T·(2 − x_s²/2)/(β·B_w)·dB_w/dt          [form a]
  In the high-β limit (x_s→0, β→1): coefficient → 4/5 → T∝B_w^(4/5) [H-6].
  This is NOT the naive T∝n^(2/3)∝B_w result; see spec NOTE at [H-6].
"""

import numpy as np
from scipy.integrate import solve_ivp

import config as cfg
from physics.helion.equilibrium import avg_beta, quasineutrality, separatrix_from_null

# Spencer–Tuszewski–Linford (R2) scaling exponents in the high-β limit (x_s→0).
# All quantities ∝ B_w^α during adiabatic compression with psi_p=const, N_i=const.
# Derived via [H-4]+[H-5] with γ=5/3 (see module docstring).
R2_SCALING_EXPONENTS: dict = {
    "r_s":       -1 / 2,   # psi_p=const+[H-3]: r_s=√2·r_o, r_o∝B_w^(-1/2)
    "l_s":       -1 / 5,   # from V=π·r_s²·l_s and V∝B_w^(-6/5)
    "V":         -6 / 5,   # from p·V^(5/3)=const with T∝B_w^(4/5), β≈1
    "n":          6 / 5,   # N_i=n_i·V=const → n_i∝B_w^(6/5)
    "T":          4 / 5,   # load-bearing Spencer scaling, experimentally confirmed
    "beta":       0.0,     # ≈1 at leading order; O(x_s²) correction from [H-2]
    "elongation": 3 / 10,  # E=l_s/(2r_s)∝B_w^(3/10): FRC elongates during compression
}


def make_linear_ramp(
    B_w_0: float,
    B_w_peak: float,
    t_ramp: float,
) -> tuple:
    """Return (B_w_func, dBw_dt_func) for a linear B_w ramp from B_w_0 to B_w_peak.

    Args:
        B_w_0:    initial magnetic field [T]
        B_w_peak: peak compression field [T]
        t_ramp:   ramp duration [s]
    Returns:
        (B_w_func, dBw_dt_func): callables t[s] → [T] and [T/s]
    """
    dBdt = (B_w_peak - B_w_0) / t_ramp

    def B_w_func(t: float) -> float:
        return B_w_0 + dBdt * min(float(t), t_ramp)

    def dBw_dt_func(t: float) -> float:
        return dBdt if float(t) < t_ramp else 0.0

    return B_w_func, dBw_dt_func


def _x_s_sq(B_w: float, psi_p: float, r_w: float) -> float:
    """x_s² = 2·psi_p/(π·r_w²·B_w). Internal helper."""
    return 2.0 * psi_p / (np.pi * r_w ** 2 * B_w)


def compression_ode_rhs(
    t: float,
    y: list,
    psi_p: float,
    N_i: float,
    r_w: float,
    B_w_func,
    dBw_dt_func,
) -> list:
    """[H-5],[H-6] Single-T adiabatic compression ODE RHS. Losses OFF.

    State: y = [T_keV].
    dT/dt = (2/5)·T·(2 − x_s²/2)/(β·B_w)·dB_w/dt
    Derived from p·V^γ=const [H-5] + pressure balance [H-4] + psi_p=const.

    Args:
        t:           time [s]
        y:           [T_keV]
        psi_p:       conserved poloidal flux [Wb]
        N_i:         conserved ion particle inventory [count]
        r_w:         wall/coil radius [m]
        B_w_func:    B_w(t) callable [T]
        dBw_dt_func: dB_w/dt(t) callable [T/s]
    Returns:
        [dT/dt] in [keV/s]
    """
    T = float(y[0])
    B_w = float(B_w_func(t))
    dBw_dt = float(dBw_dt_func(t))

    xs2 = _x_s_sq(B_w, psi_p, r_w)
    beta = 1.0 - 0.5 * xs2

    dT_dt = (2.0 / 5.0) * T * (2.0 - 0.5 * xs2) / (beta * B_w) * dBw_dt
    return [dT_dt]


def run_compression(
    B_w_0: float,
    B_w_peak: float,
    T_0: float,
    psi_p: float,
    N_i: float,
    r_w: float,
    t_ramp: float,
    n_points: int = 300,
):
    """[H-5],[H-6] Integrate form (a) adiabatic compression with Radau.

    Args:
        B_w_0:    initial magnetic field [T]
        B_w_peak: peak compression field [T]
        T_0:      initial temperature [keV]
        psi_p:    conserved poloidal flux [Wb]
        N_i:      conserved ion particle inventory [count]
        r_w:      wall/coil radius [m]
        t_ramp:   ramp duration [s]
        n_points: output time points
    Returns:
        scipy OdeResult: .t [s], .y[0] = T [keV]
    Raises:
        RuntimeError if integration fails
    """
    B_w_func, dBw_dt_func = make_linear_ramp(B_w_0, B_w_peak, t_ramp)

    def rhs(t, y):
        return compression_ode_rhs(t, y, psi_p, N_i, r_w, B_w_func, dBw_dt_func)

    t_eval = np.linspace(0.0, t_ramp, n_points)
    sol = solve_ivp(
        rhs,
        (0.0, t_ramp),
        [T_0],
        method="Radau",
        t_eval=t_eval,
        rtol=cfg.ODE_RTOL,
        atol=cfg.ODE_ATOL,
    )
    if not sol.success:
        raise RuntimeError(f"[H-5] Compression ODE failed: {sol.message}")
    return sol


def temperature_from_scaling(T_0: float, B_w_0: float, B_w) -> float | np.ndarray:
    """[H-6] Form (b): direct B_w^(4/5) adiabatic temperature scaling.

    T = T_0 · (B_w/B_w_0)^(4/5)
    Exact in the high-β limit (x_s→0). NOT T∝B_w^1 (naive) — spec NOTE at [H-6].

    Args:
        T_0:   initial temperature [keV]
        B_w_0: initial magnetic field [T]
        B_w:   field value(s) [T] — scalar or array
    Returns:
        T [keV] — same shape as B_w
    """
    return T_0 * (np.asarray(B_w) / B_w_0) ** (4.0 / 5.0)


def derive_compression_state(
    T_keV: float,
    B_w: float,
    psi_p: float,
    N_i: float,
    r_w: float | None = None,
) -> dict:
    """[H-1]..[H-5] Full geometry/thermodynamic state from (T, B_w) and conserved quantities.

    Volume is derived algebraically from pressure balance [H-4]:
      p = β·B_w²/(2μ₀) = 2.5·n_i·keV_J·T = 2.5·(N_i/V)·keV_J·T
      → V = 5·μ₀·N_i·keV_J·T/(β·B_w²)
    The factor 2.5 = n_total/n_i = (n_i+n_e)/n_i = 1+1.5 for 50/50 D:He³.

    Args:
        T_keV: temperature [keV]
        B_w:   magnetic field [T]
        psi_p: conserved poloidal flux [Wb]
        N_i:   conserved ion particle inventory [count]
        r_w:   wall/coil radius [m] (default HELION_R_W)
    Returns:
        dict: r_s [m], l_s [m], V [m³], beta, n_i [m⁻³], n_D [m⁻³], n_He3 [m⁻³],
              n_e [m⁻³], p_mag [Pa], elongation [—]
    """
    if r_w is None:
        r_w = cfg.HELION_R_W

    r_s = separatrix_from_null(float(np.sqrt(psi_p / (np.pi * B_w))))
    beta = avg_beta(r_s, r_w)
    p_mag = beta * B_w ** 2 / (2.0 * cfg.HELION_MU_0)

    V = 5.0 * cfg.HELION_MU_0 * N_i * cfg.HELION_KEV_J * T_keV / (beta * B_w ** 2)
    l_s = V / (np.pi * r_s ** 2)
    n_i = float(N_i / V)
    n_D = cfg.HELION_FUEL_MIX_D * n_i
    n_He3 = cfg.HELION_FUEL_MIX_HE3 * n_i
    n_e = quasineutrality(n_D, n_He3, 0.0)

    return {
        "r_s": float(r_s),
        "l_s": float(l_s),
        "V": float(V),
        "beta": float(beta),
        "n_i": n_i,
        "n_D": float(n_D),
        "n_He3": float(n_He3),
        "n_e": float(n_e),
        "p_mag": float(p_mag),
        "elongation": float(l_s / (2.0 * r_s)),
    }
