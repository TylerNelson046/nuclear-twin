# helion/physics/losses.py — Plasma energy loss channels.
# Spec ref: Eq II.1.2c (bremsstrahlung); Eq II.1.2b (transport loss).

from __future__ import annotations

import math

from helion.config import (
    BREM_REL_A1,
    BREM_REL_A2,
    C_BREM,
    ELECTRON_REST_KEV,
    FRC_TAU_SCALING_COEFF,
    HELION_TAU_E_S,
)


def relativistic_correction(Te_keV: float) -> float:
    """
    Relativistic enhancement factor for electron-ion bremsstrahlung.

    f_rel(Te) = 1 + a1·τ + a2·τ²,   τ = Te[keV] / (m_e c² = 511 keV)

    Beyond SPEC II.1.2c (non-relativistic). At the D-He3 burn temperature
    (~100 keV, τ≈0.20) this raises P_brem ~23%; the correction grows with Te and
    materially increases radiative losses above ~100 keV.
    # APPROXIMATION: polynomial relativistic-Born correction; not in SPEC.

    Args:
        Te_keV: electron temperature [keV]

    Returns:
        f_rel: dimensionless multiplier (≥ 1)
    """
    tau = Te_keV / ELECTRON_REST_KEV
    return 1.0 + BREM_REL_A1 * tau + BREM_REL_A2 * tau * tau


def p_bremsstrahlung(n_e: float, Te_keV: float, Z_eff: float) -> float:
    """
    Bremsstrahlung power density with relativistic correction. Eq II.1.2c (+rel)

    p_brem = C_brem · n_e² · Z_eff · Te^(1/2) · f_rel(Te)

    C_brem is the cm-consistent coefficient (config.C_BREM = 5.34e-31 W·cm³·keV^-½);
    see config.py for the SPEC SI-vs-cm unit discrepancy note. Z_eff already carries
    the ion-charge weighting ΣnᵢZᵢ²/n_e (He-3 is Z=2 → Z_eff≈1.67 for a 50/50 mix).

    Args:
        n_e:    electron number density [cm⁻³]
        Te_keV: electron temperature [keV]
        Z_eff:  effective ion charge [dimensionless]

    Returns:
        p_brem: bremsstrahlung power density [W/cm³]
    """
    if Te_keV <= 0.0:
        return 0.0
    p_classical = C_BREM * n_e * n_e * Z_eff * math.sqrt(Te_keV)
    return p_classical * relativistic_correction(Te_keV)


def p_transport(W: float, tau_E_s: float) -> float:
    """
    Transport (confinement) energy loss rate. Eq II.1.2b term W/τ_E

    Args:
        W:      plasma thermal energy [J]
        tau_E_s: energy confinement time τ_E [s]

    Returns:
        P_transport: transport loss power [W]
    """
    return W / tau_E_s


def frc_tau_e_eff(
    B_at_beta1_T: float,
    V_min_cm3: float,
    T_keV: float,
    hold_s: float,
) -> tuple[float, float]:
    """
    Scenario-dependent FRC energy confinement time for the Lawson triple product.

    APPROXIMATION: Bohm-type τ_E scaling for compact FRCs at β ≈ 1 (beyond Spec A7).
    τ_E_scaling = FRC_TAU_SCALING_COEFF × B_β=1 [T] × V_min^(2/3) [cm²] / T [keV]

    Physical basis: at β = 1 the Bohm diffusion time r_s²/D_Bohm ∝ B × r_s² / T,
    where r_s ∝ V^(1/3) is the separatrix radius.  Calibrated to give HELION_TAU_E_S
    at the Nominal design-point post-compression trajectory.

    Hard constraint: τ_E_eff ≤ hold_s.  The plasma is machine-terminated at t_hold;
    no confinement time can exceed the hold duration.

    Args:
        B_at_beta1_T: β=1 magnetic field at minimum volume [T]
        V_min_cm3:    minimum plasma volume during compression [cm³]
        T_keV:        plasma temperature at minimum volume [keV]
        hold_s:       compression hold (flat-top) duration [s]

    Returns:
        tau_E_scaling_s: uncapped Bohm estimate [s]
        tau_E_eff_s:     min(tau_E_scaling_s, hold_s) [s]
    """
    if B_at_beta1_T <= 0.0 or V_min_cm3 <= 0.0 or T_keV <= 0.0:
        tau_E_scaling = HELION_TAU_E_S
    else:
        tau_E_scaling = FRC_TAU_SCALING_COEFF * B_at_beta1_T * (V_min_cm3 ** (2.0 / 3.0)) / T_keV
    tau_E_eff = min(tau_E_scaling, max(hold_s, 1e-9))
    return tau_E_scaling, tau_E_eff
