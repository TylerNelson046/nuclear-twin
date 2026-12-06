# physics/msr/xenon.py — Off-gas Xe-135 / I-135 for a molten salt reactor.
# Identical Bateman chain to the PWR, PLUS a continuous helium-strip removal term:
# dissolved Xe is sparged out of the salt before it can absorb neutrons. Net effect —
# equilibrium Xe (and its reactivity worth) is far below a PWR's, and the post-shutdown
# xenon transient is strongly suppressed. Iodine stays in the salt (not stripped).
# Reuses the PWR nuclear data and poison worth K_XE (single source of truth).
# Spec ref: MSRSpec.md [M-9a] (iodine), [M-9b] (xenon + strip), [M-9c] (reactivity).

from __future__ import annotations

from config import (
    EPS_STRIP_MSR,
    GAMMA_I,
    GAMMA_XE,
    K_XE,
    LAMBDA_I,
    LAMBDA_XE,
    RATED_FLUX,
    SIGMA_F,
    SIGMA_XE,
    TAU_STRIP_MSR,
)


def flux(n: float, rated_flux: float = RATED_FLUX) -> float:
    """Thermal flux at power fraction n. [M-9]  φ = φ_rated · n  [n/cm^2/s]."""
    return rated_flux * n


def xenon_iodine_offgas(
    I: float,
    Xe: float,
    phi: float,
    eps_strip: float = EPS_STRIP_MSR,
    tau_strip: float = TAU_STRIP_MSR,
    Sigma_f: float = SIGMA_F,
) -> tuple[float, float]:
    """
    Off-gas iodine / xenon Bateman ODEs with helium stripping. [M-9a],[M-9b]

    dI/dt  = γ_I Σf φ − λ_I I
    dXe/dt = γ_Xe Σf φ + λ_I I − λ_Xe Xe − σ_Xe φ Xe − ε_strip·Xe/τ_strip

    The final term is continuous off-gas removal (a SINK only, ε_strip ≥ 0 — INV-M5).
    With ε_strip = 0 this is byte-identical to the PWR Bateman chain.

    Args:
        I:         I-135 number density [atoms/cm^3]
        Xe:        Xe-135 number density [atoms/cm^3]
        phi:       thermal flux [n/cm^2/s]
        eps_strip: off-gas strip efficiency [dimensionless, 0..1]
        tau_strip: strip time constant [s]
        Sigma_f:   macroscopic fission cross-section [cm^-1]
    Returns:
        (dI/dt, dXe/dt) [atoms/cm^3/s]
    """
    dI_dt = GAMMA_I * Sigma_f * phi - LAMBDA_I * I
    dXe_dt = (
        GAMMA_XE * Sigma_f * phi
        + LAMBDA_I * I
        - LAMBDA_XE * Xe
        - SIGMA_XE * phi * Xe
        - eps_strip * Xe / tau_strip
    )
    return dI_dt, dXe_dt


def xenon_reactivity(Xe: float) -> float:
    """Xenon reactivity. [M-9c]  ρ_Xe = −K_XE · Xe  [dk/k]."""
    return -K_XE * Xe


def xenon_equilibrium(
    phi: float,
    eps_strip: float = EPS_STRIP_MSR,
    tau_strip: float = TAU_STRIP_MSR,
    Sigma_f: float = SIGMA_F,
) -> float:
    """
    Equilibrium Xe-135 with stripping (long-scale). [M-9b] with dI/dt = dXe/dt = 0.

    Xe_eq = (γ_I + γ_Xe) Σf φ / (λ_Xe + σ_Xe φ + ε_strip/τ_strip)

    The extra ε_strip/τ_strip in the denominator is why the MSR Xe inventory (and worth)
    is far below the PWR value; ε_strip → 0 recovers the PWR equilibrium.

    Args:
        phi:       thermal flux [n/cm^2/s]
        eps_strip: strip efficiency [dimensionless]
        tau_strip: strip time constant [s]
        Sigma_f:   macroscopic fission cross-section [cm^-1]
    Returns:
        Xe_eq [atoms/cm^3]
    """
    return (GAMMA_I + GAMMA_XE) * Sigma_f * phi / (
        LAMBDA_XE + SIGMA_XE * phi + eps_strip / tau_strip
    )


def iodine_equilibrium(phi: float, Sigma_f: float = SIGMA_F) -> float:
    """Equilibrium I-135 (not stripped). [M-9a]  I_eq = γ_I Σf φ / λ_I  [atoms/cm^3]."""
    return GAMMA_I * Sigma_f * phi / LAMBDA_I
