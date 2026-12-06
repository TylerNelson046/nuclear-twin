# models/pwr/samarium.py — Promethium-149 / Samarium-149 Bateman equations.
# Tracks Pm (promethium, index 11) and Sm (samarium, index 12) as ODE state variables.
# CRITICAL: Sm-149 is STABLE — there is NO decay term. The only Sm removal is neutron
# burnout (sigma_Sm*phi*Sm), which vanishes at phi=0, so after shutdown Sm only builds up.
# Spec ref: Eqs I.1.6a-c (Bateman ODEs + reactivity), I.2.3 (equilibrium).

from __future__ import annotations

from config import GAMMA_PM, K_SM, LAMBDA_PM, SIGMA_F, SIGMA_SM


def promethium_samarium_bateman(
    Pm: float, Sm: float, phi: float, Sigma_f: float = SIGMA_F
) -> tuple[float, float]:
    """
    Promethium-149 / Samarium-149 Bateman ODEs. Eqs I.1.6a-b

    dPm/dt = gamma_Pm*Sigma_f*phi - lambda_Pm*Pm
    dSm/dt = lambda_Pm*Pm - sigma_Sm*phi*Sm        (Sm-149 is STABLE: no decay)

    At phi = 0 the removal term sigma_Sm*phi*Sm is exactly zero, so dSm/dt = +lambda_Pm*Pm >= 0:
    Sm can only build up after shutdown (peaks once all Pm has decayed). This is correct physics.

    Args:
        Pm:      Pm-149 number density [atoms/cm^3]
        Sm:      Sm-149 number density [atoms/cm^3]
        phi:     thermal neutron flux [n/cm^2/s]
        Sigma_f: macroscopic fission cross-section [cm^-1]

    Returns:
        dPm_dt: d(Pm)/dt [atoms/cm^3/s]
        dSm_dt: d(Sm)/dt [atoms/cm^3/s]
    """
    dPm_dt = GAMMA_PM * Sigma_f * phi - LAMBDA_PM * Pm
    dSm_dt = LAMBDA_PM * Pm - SIGMA_SM * phi * Sm
    return dPm_dt, dSm_dt


def samarium_reactivity(Sm: float) -> float:
    """
    Samarium-149 reactivity. Eq I.1.6c:  rho_Sm = -K_SM * Sm

    Args:
        Sm: Sm-149 number density [atoms/cm^3]

    Returns:
        rho_Sm: samarium reactivity [dk/k]
    """
    return -K_SM * Sm


def promethium_equilibrium(phi: float, Sigma_f: float = SIGMA_F) -> float:
    """
    Equilibrium Pm-149 density (dPm/dt = 0 in Eq I.1.6a): Pm_eq = gamma_Pm*Sigma_f*phi/lambda_Pm.

    Args:
        phi:     thermal neutron flux [n/cm^2/s]
        Sigma_f: macroscopic fission cross-section [cm^-1]

    Returns:
        Pm_eq: equilibrium Pm-149 number density [atoms/cm^3]
    """
    return GAMMA_PM * Sigma_f * phi / LAMBDA_PM


def samarium_equilibrium(Sigma_f: float = SIGMA_F) -> float:
    """
    Equilibrium Sm-149 density (long-scale). Eq I.2.3

    Sm_eq = gamma_Pm*Sigma_f / sigma_Sm  — independent of flux level (the phi in the
    production and burnout terms cancels). Valid only for phi > 0; at phi = 0 there is
    no equilibrium and Sm simply accumulates.

    Args:
        Sigma_f: macroscopic fission cross-section [cm^-1]

    Returns:
        Sm_eq: equilibrium Sm-149 number density [atoms/cm^3]
    """
    return GAMMA_PM * Sigma_f / SIGMA_SM
