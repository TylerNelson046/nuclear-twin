# models/pwr/xenon.py — Iodine-135 / Xenon-135 Bateman equations.
# Tracks I (iodine, index 9) and Xe (xenon, index 10) as ODE state variables.
# At MICRO/MESO: full coupled ODE. At DAILY+: analytic equilibrium (Eq I.2.2).
# Xe-135 is the dominant negative reactivity feedback during transients and post-shutdown.
# Spec ref: Eqs I.1.5a-c (Bateman ODEs + reactivity), I.2.2 (equilibrium).

from __future__ import annotations

from config import (
    GAMMA_I,
    GAMMA_XE,
    K_XE,
    LAMBDA_I,
    LAMBDA_XE,
    SIGMA_F,
    SIGMA_XE,
)


def xenon_iodine_bateman(
    I: float, Xe: float, phi: float, Sigma_f: float = SIGMA_F
) -> tuple[float, float]:
    """
    Iodine-135 / Xenon-135 Bateman ODEs. Eqs I.1.5a-b

    dI/dt  = gamma_I*Sigma_f*phi - lambda_I*I
    dXe/dt = gamma_Xe*Sigma_f*phi + lambda_I*I - lambda_Xe*Xe - sigma_Xe*phi*Xe

    Args:
        I:       I-135 number density [atoms/cm^3]
        Xe:      Xe-135 number density [atoms/cm^3]
        phi:     thermal neutron flux [n/cm^2/s]
        Sigma_f: macroscopic fission cross-section [cm^-1]

    Returns:
        dI_dt:  d(I)/dt [atoms/cm^3/s]
        dXe_dt: d(Xe)/dt [atoms/cm^3/s]
    """
    dI_dt = GAMMA_I * Sigma_f * phi - LAMBDA_I * I
    dXe_dt = (
        GAMMA_XE * Sigma_f * phi
        + LAMBDA_I * I
        - LAMBDA_XE * Xe
        - SIGMA_XE * phi * Xe
    )
    return dI_dt, dXe_dt


def xenon_reactivity(Xe: float) -> float:
    """
    Xenon-135 reactivity. Eq I.1.5c:  rho_Xe = -K_XE * Xe

    Args:
        Xe: Xe-135 number density [atoms/cm^3]

    Returns:
        rho_Xe: xenon reactivity [dk/k]
    """
    return -K_XE * Xe


def iodine_equilibrium(phi: float, Sigma_f: float = SIGMA_F) -> float:
    """
    Equilibrium I-135 density (dI/dt = 0 in Eq I.1.5a): I_eq = gamma_I*Sigma_f*phi/lambda_I.

    Args:
        phi:     thermal neutron flux [n/cm^2/s]
        Sigma_f: macroscopic fission cross-section [cm^-1]

    Returns:
        I_eq: equilibrium I-135 number density [atoms/cm^3]
    """
    return GAMMA_I * Sigma_f * phi / LAMBDA_I


def xenon_equilibrium(phi: float, Sigma_f: float = SIGMA_F) -> float:
    """
    Equilibrium Xe-135 density (long-scale). Eq I.2.2

    Xe_eq = (gamma_I + gamma_Xe)*Sigma_f*phi / (lambda_Xe + sigma_Xe*phi)

    Args:
        phi:     thermal neutron flux [n/cm^2/s]
        Sigma_f: macroscopic fission cross-section [cm^-1]

    Returns:
        Xe_eq: equilibrium Xe-135 number density [atoms/cm^3]
    """
    return (GAMMA_I + GAMMA_XE) * Sigma_f * phi / (LAMBDA_XE + SIGMA_XE * phi)
