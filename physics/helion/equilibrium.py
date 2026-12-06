"""Algebraic equilibrium constraints for the Helion FRC 0D model.

Implements FaithfulHelionSpec.md §3.1 ([H-1]..[H-4]) as pure algebraic functions.
No time-stepping. All constants imported from config.py.

Fuel mix is locked at 50/50 D:He³ per §2d and HELION_FUEL_MIX in config.py.
Temperatures are in keV; densities in m⁻³; fields in T; pressure in Pa.

Density convention (volume-averaged n̄ throughout the live 0D path):
    [H-2]  ⟨β⟩(r_s) — geometry only; no density.
    [H-4]  magnetic ⟨β⟩·B_w²/(2μ₀) vs kinetic n̄_i·k_B·T_i + n̄_e·k_B·T_e
           (FaithfulHelionSpec.md peak form at β=1 is not used in the ODE).
    [H-1]  n_e from volume-averaged species densities in the §2a state vector.
    KPI n_e in ui/helion_panel.py uses the same [H-1] volume-averaged n̄_e.
"""

import numpy as np

import config as cfg


def quasineutrality(n_D: float, n_He3: float, n_T: float) -> float:
    """[H-1] Electron number density from quasineutrality. FaithfulHelionSpec.md §3.1.

    n_e = Z_D·n_D + Z_He3·n_He3 + Z_T·n_T = n_D + 2·n_He3 + n_T

    Args:
        n_D:   deuterium number density [m⁻³]
        n_He3: helium-3 number density [m⁻³]
        n_T:   tritium number density [m⁻³]
    Returns:
        n_e: electron number density [m⁻³]
    """
    return float(cfg.HELION_Z_D * n_D + cfg.HELION_Z_HE3 * n_He3 + cfg.HELION_Z_T * n_T)


def avg_beta(r_s: float, r_w: float) -> float:
    """[H-2] Volume-averaged beta from FRC geometry. FaithfulHelionSpec.md §3.1.

    ⟨β⟩ = 1 − x_s²/2,  x_s = r_s/r_w,  valid for 0 < x_s < 1.
    As compression raises B_w and shrinks x_s, ⟨β⟩ → 1.

    Args:
        r_s: separatrix radius [m]
        r_w: wall/coil radius [m]
    Returns:
        beta: volume-averaged plasma beta ⟨β⟩ [dimensionless], in (0, 1)
    Raises:
        ValueError: if x_s = r_s/r_w is not strictly in (0, 1)
    """
    x_s = r_s / r_w
    if not (0.0 < x_s < 1.0):
        raise ValueError(
            f"[H-2] x_s = r_s/r_w = {x_s:.6f} must satisfy 0 < x_s < 1; "
            f"got r_s={r_s:.4f} m, r_w={r_w:.4f} m"
        )
    return float(1.0 - 0.5 * x_s ** 2)


def separatrix_from_null(r_o: float) -> float:
    """[H-3] Separatrix radius from field-null (O-point) radius. FaithfulHelionSpec.md §3.1.

    r_s = √2 · r_o

    Args:
        r_o: field-null / O-point radius [m]
    Returns:
        r_s: separatrix radius [m]
    """
    return float(np.sqrt(2.0) * r_o)


def pressure_balance_residual(
    n_i: float,
    T_i: float,
    n_e: float,
    T_e: float,
    beta: float,
    B_w: float,
) -> float:
    """[H-4] High-beta radial pressure balance residual. FaithfulHelionSpec.md §3.1.

    Volume-averaged backbone tying B, n, T:
        ⟨β⟩·B_w²/(2μ₀) − (n̄_i·keV_J·T_i + n̄_e·keV_J·T_e) = 0 at equilibrium.

    Args:
        n_i:  volume-averaged total ion number density [m⁻³]
        T_i:  ion temperature [keV]
        n_e:  electron number density [m⁻³]
        T_e:  electron temperature [keV]
        beta: volume-averaged plasma beta ⟨β⟩ [dimensionless]
        B_w:  wall/compression magnetic field [T]
    Returns:
        residual [Pa] — should be ~0 for a physical equilibrium.
                        Positive: magnetic pressure exceeds plasma pressure.
    """
    p_mag = beta * B_w ** 2 / (2.0 * cfg.HELION_MU_0)
    p_plasma = (n_i * T_i + n_e * T_e) * cfg.HELION_KEV_J
    return float(p_mag - p_plasma)


def solve_equilibrium(
    B_w: float,
    psi_p: float,
    N: float,
    l_s: float,
    T_ratio: float = 10.0,
    r_w: float | None = None,
) -> dict:
    """[H-1]..[H-4] Self-consistent equilibrium from conserved quantities.

    Given the compression field, conserved poloidal flux, particle inventory,
    plasma length, and T_i/T_e ratio, derives a fully consistent equilibrium set
    (n, T_i, T_e, r_s, ⟨β⟩) satisfying all §3.1 constraints exactly.

    Geometry: FRC separatrix approximated as a cylinder of radius r_s, length l_s.
    Flux–geometry link: psi_p = B_w · π · r_o²  (trapped poloidal flux at field null).
    Fuel mix: 50/50 D:He³, locked per §2d; n_D = n_He3 = n_i/2, n_T = 0.

    Temperatures are solved analytically from [H-4] given T_ratio — residual is
    zero to floating-point precision by construction.

    Args:
        B_w:     wall/compression magnetic field [T]
        psi_p:   trapped poloidal flux [Wb]
        N:       total ion particle inventory (count) [dimensionless]
        l_s:     separatrix length along symmetry axis [m]
        T_ratio: T_i / T_e [dimensionless] (default 10 — FRC-typical high ratio)
        r_w:     wall/coil radius [m] (default: HELION_R_W from config)
    Returns:
        dict with keys:
            n_D, n_He3, n_T, n_e  [m⁻³]
            T_i, T_e              [keV]
            r_o, r_s              [m]
            x_s                   [dimensionless]
            avg_beta              [dimensionless] in (0, 1)
            p_mag                 [Pa]  — magnetic pressure ⟨β⟩·B_w²/(2μ₀)
            residual              [Pa]  — pressure_balance_residual (should be ~0)
    Raises:
        ValueError: if the geometry is unphysical (x_s ≥ 1 or B_w ≤ 0)
    """
    if r_w is None:
        r_w = cfg.HELION_R_W

    if B_w <= 0.0:
        raise ValueError(f"[H-4] B_w must be positive; got {B_w} T")

    # [H-3]: flux–geometry link — psi_p = B_w · π · r_o²  →  r_o
    r_o = float(np.sqrt(psi_p / (np.pi * B_w)))
    r_s = separatrix_from_null(r_o)       # [H-3]: r_s = √2 · r_o

    beta = avg_beta(r_s, r_w)             # [H-2]: raises if x_s not in (0,1)

    # Volume of separatrix cylinder [m³]
    V = np.pi * r_s ** 2 * l_s

    # Ion number densities from particle inventory — 50/50 D:He³ locked
    n_i = float(N / V)                             # total ion density [m⁻³]
    n_D = cfg.HELION_FUEL_MIX_D * n_i             # n_D = 0.5 · n_i
    n_He3 = cfg.HELION_FUEL_MIX_HE3 * n_i         # n_He3 = 0.5 · n_i
    n_T = 0.0
    n_e = quasineutrality(n_D, n_He3, n_T)        # [H-1]: n_e = 0.5·n_i + n_i = 1.5·n_i

    # Temperatures from [H-4], given T_ratio:
    # ⟨β⟩·B_w²/(2μ₀) = keV_J · T_e · (n_i · T_ratio + n_e)
    p_mag = beta * B_w ** 2 / (2.0 * cfg.HELION_MU_0)
    T_e = float(p_mag / (cfg.HELION_KEV_J * (n_i * T_ratio + n_e)))
    T_i = float(T_ratio * T_e)

    residual = pressure_balance_residual(n_i, T_i, n_e, T_e, beta, B_w)

    return {
        "n_D": n_D,
        "n_He3": n_He3,
        "n_T": n_T,
        "n_e": n_e,
        "T_i": T_i,
        "T_e": T_e,
        "r_o": r_o,
        "r_s": r_s,
        "x_s": r_s / r_w,
        "avg_beta": beta,
        "p_mag": p_mag,
        "residual": residual,
    }


def h4_closed_temperatures(
    n_i: float,
    n_e: float,
    T_ratio: float,
    B_w: float,
    r_s: float,
    r_w: float | None = None,
) -> tuple[float, float]:
    """[H-4] Ion and electron temperatures on the volume-averaged pressure manifold.

    Given volume-averaged n̄_i, n̄_e and T_i/T_e, solves
        ⟨β⟩·B_w²/(2μ₀) = n̄_i·keV_J·T_i + n̄_e·keV_J·T_e
    with T_i = T_ratio · T_e.  Closes to floating-point precision.

    Args:
        n_i:     volume-averaged total ion number density [m⁻³]
        n_e:     volume-averaged electron number density [m⁻³]
        T_ratio: T_i / T_e [dimensionless]
        B_w:     wall/compression magnetic field [T]
        r_s:     separatrix radius [m] (for ⟨β⟩ [H-2])
        r_w:     wall/coil radius [m] (default HELION_R_W)
    Returns:
        (T_i, T_e) [keV]
  Raises:
        ValueError: if the thermal-weight denominator is non-positive
    """
    if r_w is None:
        r_w = cfg.HELION_R_W
    r_s_eff = min(r_s, r_w * (1.0 - 1.0e-9))
    beta = avg_beta(r_s_eff, r_w)
    p_mag = beta * B_w ** 2 / (2.0 * cfg.HELION_MU_0)
    denom = n_i * T_ratio + n_e
    if denom <= 0.0:
        raise ValueError(
            f"[H-4] non-positive thermal weight n_i·T_ratio + n_e = {denom:.3e}"
        )
    T_e = float(p_mag / (cfg.HELION_KEV_J * denom))
    T_i = float(T_ratio * T_e)
    return T_i, T_e


def _p_mag_and_dp_dt(
    B_w: float,
    r_s: float,
    dr_s_dt: float,
    dB_w_dt: float,
    r_w: float,
) -> tuple[float, float]:
    """[H-4] Magnetic pressure and its time derivative from ⟨β⟩(r_s) and B_w."""
    x_s = r_s / r_w
    beta = 1.0 - 0.5 * x_s ** 2
    dbeta_dr = -x_s / r_w
    p_mag = beta * B_w ** 2 / (2.0 * cfg.HELION_MU_0)
    dp_dt = (
        dbeta_dr * dr_s_dt * B_w ** 2 / (2.0 * cfg.HELION_MU_0)
        + beta * B_w * dB_w_dt / cfg.HELION_MU_0
    )
    return float(p_mag), float(dp_dt)


def h4_temperature_derivatives(
    n_i: float,
    n_e: float,
    dn_i_dt: float,
    dn_e_dt: float,
    T_ratio: float,
    dT_ratio_dt: float,
    B_w: float,
    r_s: float,
    dr_s_dt: float = 0.0,
    dB_w_dt: float = 0.0,
    r_w: float | None = None,
) -> tuple[float, float]:
    """[H-4] dT_i/dt and dT_e/dt consistent with the pressure-balance constraint.

    Differentiates ⟨β⟩·B_w²/(2μ₀) = n̄_i·keV_J·T_i + n̄_e·keV_J·T_e with T_i = T_ratio·T_e.
    Use ``dT_ratio_dt`` from the unconstrained [H-7]/[H-8] energy rates at closed T.

    Args:
        n_i, n_e:       volume-averaged densities [m⁻³]
        dn_i_dt, dn_e_dt: density rates [m⁻³/s]
        T_ratio:        T_i / T_e [dimensionless]
        dT_ratio_dt:    rate of T_i/T_e from energy balance [1/s]
        B_w:            magnetic field [T]
        r_s:            separatrix radius [m]
        dr_s_dt:        separatrix radius rate [m/s]
        dB_w_dt:        field ramp rate [T/s]
        r_w:            wall radius [m]
    Returns:
        (dT_i/dt, dT_e/dt) [keV/s]
    """
    if r_w is None:
        r_w = cfg.HELION_R_W
    r_s_eff = min(r_s, r_w * (1.0 - 1.0e-9))
    p_mag, dp_dt = _p_mag_and_dp_dt(B_w, r_s_eff, dr_s_dt, dB_w_dt, r_w)
    denom = n_i * T_ratio + n_e
    if denom <= 0.0:
        raise ValueError(
            f"[H-4] non-positive thermal weight n_i·T_ratio + n_e = {denom:.3e}"
        )
    T_e = p_mag / (cfg.HELION_KEV_J * denom)
    d_denom_dt = dn_i_dt * T_ratio + n_i * dT_ratio_dt + dn_e_dt
    dT_e_dt = dp_dt / (cfg.HELION_KEV_J * denom) - T_e / denom * d_denom_dt
    dT_i_dt = T_ratio * dT_e_dt + T_e * dT_ratio_dt
    return float(dT_i_dt), float(dT_e_dt)
