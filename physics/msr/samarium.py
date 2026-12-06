# physics/msr/samarium.py — Pm-149 / Sm-149 in circulating fuel salt.
# Same Bateman chain as the PWR (Sm-149 is STABLE — no decay term, removal is zero at φ=0),
# plus an OPTIONAL online salt-processing removal term (default 0 → identical to PWR).
# Reuses PWR nuclear data and poison worth K_SM.
# Timescale: long scale (slow). Spec ref: MSRSpec.md [M-10a],[M-10b].

from __future__ import annotations

from config import (
    GAMMA_PM,
    K_SM,
    LAMBDA_PM,
    SIGMA_F,
    SIGMA_SM,
)


def promethium_samarium_bateman(
    Pm: float, Sm: float, phi: float, removal_rate: float = 0.0, Sigma_f: float = SIGMA_F
) -> tuple[float, float]:
    """
    Pm-149 / Sm-149 Bateman ODEs with optional online processing. [M-10a],[M-10b]

    dPm/dt = γ_Pm Σf φ − λ_Pm Pm − removal_rate·Pm
    dSm/dt = λ_Pm Pm − σ_Sm φ Sm − removal_rate·Sm

    Sm-149 is STABLE: the ONLY Sm removal is neutron burnout (σ_Sm φ) and optional
    processing. When φ = 0 AND removal_rate = 0, dSm/dt = λ_Pm·Pm ≥ 0 (Sm cannot decrease) —
    invariant INV-M4.

    Args:
        Pm:           Pm-149 number density [atoms/cm^3]
        Sm:           Sm-149 number density [atoms/cm^3]
        phi:          thermal flux [n/cm^2/s]
        removal_rate: online salt-processing removal rate [s^-1] (default 0)
        Sigma_f:      macroscopic fission cross-section [cm^-1]
    Returns:
        (dPm/dt, dSm/dt) [atoms/cm^3/s]
    """
    dPm_dt = GAMMA_PM * Sigma_f * phi - LAMBDA_PM * Pm - removal_rate * Pm
    dSm_dt = LAMBDA_PM * Pm - SIGMA_SM * phi * Sm - removal_rate * Sm
    return dPm_dt, dSm_dt


def samarium_reactivity(Sm: float) -> float:
    """Samarium reactivity. [M-10]  ρ_Sm = −K_SM · Sm  [dk/k]."""
    return -K_SM * Sm


def promethium_equilibrium(phi: float, Sigma_f: float = SIGMA_F) -> float:
    """Equilibrium Pm-149 (dPm/dt=0, no processing): Pm_eq = γ_Pm Σf φ / λ_Pm [atoms/cm^3]."""
    return GAMMA_PM * Sigma_f * phi / LAMBDA_PM


def samarium_equilibrium(Sigma_f: float = SIGMA_F) -> float:
    """
    Equilibrium Sm-149 (flux-independent for φ>0): Sm_eq = γ_Pm Σf / σ_Sm. [M-10]

    Independent of flux magnitude because production (∝φ) and burnout (∝φ) both scale linearly.
    """
    return GAMMA_PM * Sigma_f / SIGMA_SM
