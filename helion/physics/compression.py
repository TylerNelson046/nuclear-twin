# helion/physics/compression.py — Adiabatic FRC compression model.
# No PWR analog — specific to the Helion pulsed-FRC cycle.
# Timescale: MICRO — pre-pulse compression step (instantaneous relative to burn window).
# Spec refs: Eqs II.1.4a-c (adiabatic compression ratio, temperature, energy scaling).

from __future__ import annotations

import math

from helion.config import HELION_B_MAX_T, HELION_N_REF_CM3, K_BETA


def compression_ratio_from_temperatures(T_i_keV: float, T_f_keV: float) -> float:
    """
    Volume compression ratio ε = V_i/V_f required to reach T_f from T_i. Eq II.1.4b

    T_f = T_i · ε^(2/3)  →  ε = (T_f / T_i)^(3/2)

    Args:
        T_i_keV: initial (pre-compression) temperature [keV]
        T_f_keV: target (post-compression) temperature [keV]

    Returns:
        epsilon: volume compression ratio V_i/V_f [dimensionless, ≥ 1]
    """
    return (T_f_keV / T_i_keV) ** 1.5


def compressed_temperature(T_i_keV: float, epsilon: float) -> float:
    """
    Post-compression ion temperature after adiabatic compression. Eq II.1.4a

    T_f = T_i · ε^(2/3)

    Args:
        T_i_keV: initial temperature [keV]
        epsilon:  volume compression ratio V_i/V_f [dimensionless]

    Returns:
        T_f_keV: post-compression temperature [keV]
    """
    return T_i_keV * epsilon ** (2.0 / 3.0)


def compressed_energy(W_i: float, epsilon: float) -> float:
    """
    Post-compression plasma energy after adiabatic compression. Eq II.1.4c

    W_f = W_i · ε^(2/3)  (same exponent as temperature; particle count N conserved)

    Args:
        W_i:     pre-compression plasma energy [J]
        epsilon: volume compression ratio V_i/V_f [dimensionless]

    Returns:
        W_f: post-compression plasma energy [J]
    """
    return W_i * epsilon ** (2.0 / 3.0)


# ── 3B.1 ──────────────────────────────────────────────────────────────────────

def peak_temperature(Ti0_keV: float, compression_ratio: float) -> float:
    """
    Peak ion temperature from adiabatic compression. Eq II.1.4a

    T_peak = Ti0 · ε^(2/3)

    Args:
        Ti0_keV:          pre-compression ion temperature [keV]
        compression_ratio: volume compression ratio ε = V_i/V_f [dimensionless]

    Returns:
        T_peak_keV: post-compression ion temperature [keV]
    """
    return compressed_temperature(Ti0_keV, compression_ratio)


# ── 3B.2 ──────────────────────────────────────────────────────────────────────

def peak_density(B_peak_T: float, Ti_keV: float, Te_keV: float) -> float:
    """
    Maximum plasma density at β = 1 pressure balance. Derived from FRC equilibrium.

    At β ≡ 1 (FRC characteristic):  n · k_B · (Ti + Te) = B² / 2μ₀

    Inverted:  n = B² / (K_BETA · (Ti + Te))

    where K_BETA = 2μ₀ · [1e6 cm⁻³/m⁻³] · [1.602e-16 J/keV]

    Args:
        B_peak_T: peak magnetic field [T]
        Ti_keV:   ion temperature [keV]
        Te_keV:   electron temperature [keV]

    Returns:
        n_max_cm3: maximum density at β = 1 [cm⁻³]
    """
    return B_peak_T ** 2 / (K_BETA * (Ti_keV + Te_keV))


# ── 3B.3 ──────────────────────────────────────────────────────────────────────

def required_field_beta1(
    n_cm3: float,
    Ti_keV: float,
    Te_keV: float | None = None,
) -> float:
    """
    Magnetic field required for β = 1 pressure balance. Inverse of peak_density().

    B_β=1 = sqrt(K_BETA · n · (Ti + Te))

    Args:
        n_cm3:  ion number density [cm⁻³]
        Ti_keV: ion temperature [keV]
        Te_keV: electron temperature [keV]; None → Ti (single-T approximation A1)

    Returns:
        B_T: field required for β = 1 [T]
    """
    Te = Ti_keV if Te_keV is None else Te_keV
    return math.sqrt(K_BETA * n_cm3 * (Ti_keV + Te))


def beta_from_required_field(B_required_T: float, B_limit_T: float) -> float:
    """
    Plasma β relative to a magnet field limit when β = 1 requires B_required.

    β = (B_required / B_limit)²

    Args:
        B_required_T: field required for β = 1 at current n, T [T]
        B_limit_T:    design magnet peak field [T]

    Returns:
        beta: plasma β relative to B_limit [dimensionless]
    """
    if B_limit_T <= 0.0:
        return float("inf")
    return (B_required_T / B_limit_T) ** 2


def ideal_adiabatic_peak_conditions(
    T_pre_keV: float,
    T_post_keV: float,
    fill: float,
    *,
    B_limit_T: float = HELION_B_MAX_T,
) -> dict[str, float]:
    """
    Static pre-compression peak conditions assuming ideal adiabatic compression (Eq II.1.4).

    Used for pre-run UI estimates. Neglects radiative/confinement losses during the
    compression ramp — actual ODE peak T and β are typically much lower.

    Args:
        T_pre_keV:  pre-compression ion temperature [keV]
        T_post_keV: target post-compression temperature (T_post) [keV]
        fill:       fill density factor [dimensionless]
        B_limit_T:  magnet peak field for β evaluation [T]

    Returns:
        dict with keys: epsilon, T_peak_keV, n_pre_cm3, n_peak_cm3,
        B_at_beta1_T, beta_at_Bmax
    """
    epsilon = compression_ratio_from_temperatures(T_pre_keV, T_post_keV)
    T_peak = peak_temperature(T_pre_keV, epsilon)
    n_pre = fill * HELION_N_REF_CM3
    n_peak = n_pre * epsilon
    B_at_beta1 = required_field_beta1(n_peak, T_peak)
    beta_at_Bmax = beta_from_required_field(B_at_beta1, B_limit_T)
    return {
        "epsilon": epsilon,
        "T_peak_keV": T_peak,
        "n_pre_cm3": n_pre,
        "n_peak_cm3": n_peak,
        "B_at_beta1_T": B_at_beta1,
        "beta_at_Bmax": beta_at_Bmax,
    }


def beta(n_cm3: float, Ti_keV: float, Te_keV: float, B_T: float) -> float:
    """
    Plasma beta — ratio of plasma pressure to magnetic pressure.

    β = 2μ₀ · n · k_B · (Ti + Te) / B²  =  K_BETA · n · (Ti + Te) / B²

    β > 1 → plasma pressure exceeds magnetic confinement → equilibrium lost.

    Args:
        n_cm3:  ion number density [cm⁻³]
        Ti_keV: ion temperature [keV]
        Te_keV: electron temperature [keV]
        B_T:    magnetic field [T]

    Returns:
        beta: plasma beta [dimensionless]
    """
    return K_BETA * n_cm3 * (Ti_keV + Te_keV) / (B_T ** 2)
