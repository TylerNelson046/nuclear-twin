"""Electron-channel radiation losses.

Implements FaithfulHelionSpec.md §3.5 ([H-10]).

[H-10] Bremsstrahlung power density (Wesson, R5):
    P_brem = C_brem · Z_eff · n_e² · √(T_e [keV])    [W·m⁻³]
    Z_eff = Σ_i n_i·Z_i² / n_e

For 50/50 D:He³ with n_D = n_He3:
    Z_eff = (n_D·1² + n_He3·4) / (n_D·1 + n_He3·2) = 5/3 ≈ 1.67

Density convention: n_D, n_He3, n_T, and derived n_e are volume-averaged n̄
from the §2a state vector (same convention as [H-4] kinetic pressure).

Physical role: brem is a dominant electron loss at D-He³ conditions. Because
P_brem ∝ √T_e and T_e ≪ T_i in FRC operation, the high T_i/T_e ratio (~10)
suppresses radiation while preserving the ion-driven fusion rate — a core reason
high-beta D-He³ can work. (Ref: spec §3.5, R5/Wesson.)
"""

from __future__ import annotations

import math

import config as cfg
from physics.helion.equilibrium import quasineutrality


def z_effective(n_D: float, n_He3: float, n_T: float) -> float:
    """[H-10] Effective charge number Z_eff for bremsstrahlung. FaithfulHelionSpec.md §3.5.

    Z_eff = Σ_i n_i·Z_i² / Σ_i n_i·Z_i = Σ_i n_i·Z_i² / n_e
    (Denominator equals n_e exactly by [H-1] quasineutrality.)

    For 50/50 D:He³ (n_D = n_He3, n_T = 0):
        Z_eff = (n·1² + n·4) / (n·1 + n·2) = 5/3 ≈ 1.67

    Args:
        n_D:   deuterium number density [m⁻³]
        n_He3: helium-3 number density [m⁻³]
        n_T:   tritium number density [m⁻³]
    Returns:
        Z_eff [dimensionless] — always ≥ 1
    """
    z2_sum = (float(cfg.HELION_Z_D) ** 2 * n_D
              + float(cfg.HELION_Z_HE3) ** 2 * n_He3
              + float(cfg.HELION_Z_T) ** 2 * n_T)
    n_e = quasineutrality(n_D, n_He3, n_T)
    # A fully decayed plasma (n_e → 0, e.g. a burn hold ≫ τ_E) has no ions to weight;
    # return the Z_eff floor of 1.0 rather than divide by zero. Physically moot — every
    # Z_eff consumer (bremsstrahlung) scales by n_e² and vanishes at n_e = 0 anyway.
    if n_e <= 0.0:
        return 1.0
    return float(z2_sum / n_e)


def bremsstrahlung_power(
    n_D: float,
    n_He3: float,
    n_T: float,
    T_e_keV: float,
) -> float:
    """[H-10] Bremsstrahlung power density (Wesson, R5). FaithfulHelionSpec.md §3.5.

    P_brem = C_brem · Z_eff · n_e² · √(T_e [keV])    [W·m⁻³]

    Electron channel only. Z_eff derived from the instantaneous ion mix via [H-10].
    C_brem = 5.35×10⁻³⁷ W·m³·keV^(-½) from config (Wesson/R5).

    Returns 0.0 when T_e ≤ 0 (no radiation below absolute zero).

    Args:
        n_D:     deuterium number density [m⁻³]
        n_He3:   helium-3 number density [m⁻³]
        n_T:     tritium number density [m⁻³]
        T_e_keV: electron temperature [keV]
    Returns:
        P_brem [W·m⁻³] — always ≥ 0
    """
    if T_e_keV <= 0.0:
        return 0.0
    n_e = quasineutrality(n_D, n_He3, n_T)
    if n_e <= 0.0:
        return 0.0  # no electrons → no bremsstrahlung (P_brem ∝ n_e²)
    z_eff = z_effective(n_D, n_He3, n_T)
    return float(cfg.HELION_C_BREM * z_eff * n_e ** 2 * math.sqrt(T_e_keV))
