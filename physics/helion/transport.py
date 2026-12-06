"""Particle and energy confinement / transport losses.

Implements FaithfulHelionSpec.md §3.6 ([H-11], [H-11a]).

[H-11] Confinement time (LSX empirical scaling, R1/R2):
    τ_N = C_τ · r_s² / ρ_i
    τ_E ≈ τ_φ ≈ τ_N   (FRC energy confinement is particle-loss-dominated, R7)

    ρ_i = √(2·m_D·T_i·keV_J) / (e·B_w)   (thermal deuteron gyroradius)

    rho_i definition note: uses the *thermal* speed (E_kin = k_B·T_i, factor of 2
    under the root), NOT the mean-energy speed (factor of 3). The spec anchor in
    [H-11a] ρ_i ≈ 2.29×10⁻³ m at T_i=8 keV, B_w=8 T is reproduced exactly by
    the √2 convention. The mean-energy (√3) choice gives ρ_i ≈ 2.80×10⁻³ m and
    would require re-fitting C_τ.

    r_s vs r_o note: the formula uses r_s (separatrix radius), not r_o (O-point /
    field-null radius). r_s = √2·r_o by [H-3]. The Trenta calibration in [H-11a]
    uses r_s = 0.06 m at the separatrix. Using r_o = 0.06/√2 ≈ 0.042 m instead
    would give a 2× smaller τ_N and require C_τ × 2.

[H-11a] Calibration of C_τ from the Trenta anchor:
    r_s = 0.06 m, B_w = 8 T, T_i = 8 keV, τ_E = 4×10⁻⁵ s →
    ρ_i ≈ 2.29×10⁻³ m  →  C_τ = τ_E · ρ_i / r_s² ≈ 2.54×10⁻⁵ s/m
    Rounded to 2.5×10⁻⁵ s/m in config (pin here; verify against a second anchor).

Particle loss: dN/dt = −N / τ_N (note: fusion adds energy but NOT particles, R7).
Energy loss:   P_trans,α = (3/2)·n_α·keV_J·T_α / τ_E  [W·m⁻³] per species.
"""

from __future__ import annotations

import math

import config as cfg


def derive_c_tau_from_anchor(
    tau_E_s: float,
    r_s_m: float,
    T_i_keV: float,
    B_w_T: float,
) -> float:
    """[H-11a] Derive C_τ from a confinement anchor. FaithfulHelionSpec.md §3.6.

    C_τ = τ_E · ρ_i / r_s²   with ρ_i from gyroradius_deuteron() (thermal √2, r_s).

    Args:
        tau_E_s:  target energy confinement time [s]
        r_s_m:    separatrix radius [m]
        T_i_keV:  ion temperature [keV]
        B_w_T:    wall/compression field [T]
    Returns:
        C_τ [s/m]
    """
    rho_i = gyroradius_deuteron(T_i_keV, B_w_T)
    return float(tau_E_s * rho_i / r_s_m ** 2)


def gyroradius_deuteron(T_i_keV: float, B_w: float) -> float:
    """[H-11] Thermal deuteron gyroradius in the external field B_w. FaithfulHelionSpec.md §3.6.

    ρ_i = √(2 · m_D · T_i [keV] · keV_J) / (e · B_w)

    Uses the thermal (√2) definition — see module docstring for the explicit comparison
    with the mean-energy (√3) choice and why √2 is correct per the Trenta anchor.
    B_w is the external (wall/compression) field; the field-null value is zero by
    definition and is not used here.

    Args:
        T_i_keV: ion temperature [keV]
        B_w:     wall/compression magnetic field [T]
    Returns:
        ρ_i [m]
    """
    E_kin = T_i_keV * cfg.HELION_KEV_J           # keV → J
    return float(math.sqrt(2.0 * cfg.HELION_M_D * E_kin) / (cfg.HELION_E * B_w))


def confinement_time(r_s: float, T_i_keV: float, B_w: float) -> float:
    """[H-11] Particle (and energy) confinement time. FaithfulHelionSpec.md §3.6.

    τ_N = C_τ · r_s² / ρ_i        (τ_E ≈ τ_φ ≈ τ_N — particle-loss-dominated)

    Calibrated to Trenta via [H-11a]: C_τ = 2.5×10⁻⁵ s/m (config.HELION_C_TAU).
    r_s is the separatrix radius (NOT the O-point radius r_o = r_s/√2 — see module
    docstring for the explicit r_s vs r_o choice).

    Args:
        r_s:      separatrix radius [m]
        T_i_keV:  ion temperature [keV]
        B_w:      wall/compression magnetic field [T]
    Returns:
        τ_N [s]
    """
    rho_i = gyroradius_deuteron(T_i_keV, B_w)
    if T_i_keV <= 0.0 or B_w <= 0.0 or rho_i <= 0.0:
        return float("inf")
    return float(cfg.HELION_C_TAU * r_s ** 2 / rho_i)


def transport_power(
    n_alpha: float,
    T_alpha_keV: float,
    tau_E: float,
) -> float:
    """[H-11] Transport energy loss density for one species. FaithfulHelionSpec.md §3.6.

    P_trans,α = (3/2) · n_α · keV_J · T_α / τ_E    [W·m⁻³]

    Call once for ions:      transport_power(n_i, T_i_keV, tau_E)
    Call once for electrons: transport_power(n_e, T_e_keV, tau_E)
    Both use the same τ_E ≈ τ_N from confinement_time().

    Args:
        n_alpha:      species number density [m⁻³]
        T_alpha_keV:  species temperature [keV]
        tau_E:        energy confinement time [s]
    Returns:
        P_trans [W·m⁻³] — positive means energy is leaving the plasma
    """
    return float(1.5 * n_alpha * cfg.HELION_KEV_J * T_alpha_keV / tau_E)


def density_loss_rate(n_alpha: float, tau_N: float) -> float:
    """[H-11] Particle density loss rate for one species. FaithfulHelionSpec.md §3.6.

    dn_alpha/dt = −n_alpha / τ_N

    Apply to n_D, n_He3, n_T individually. Fusion does NOT add particles (R7),
    so τ_N is the sole particle-loss timescale — it drives the pulse lifetime.

    Args:
        n_alpha: species number density [m⁻³]
        tau_N:   particle confinement time [s]
    Returns:
        dn_alpha/dt [m⁻³·s⁻¹] — always ≤ 0
    """
    return float(-n_alpha / tau_N)
