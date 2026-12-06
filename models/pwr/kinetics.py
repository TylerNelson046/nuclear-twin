# models/pwr/kinetics.py — Point kinetics equations with 6 delayed neutron groups.
# Implements the neutron density ODE (n) and 6 delayed precursor ODEs (C1-C6),
# plus the reactivity-feedback terms that feed the total reactivity (Eq I.1.1c).
# Timescale: MICRO/MESO — full ODE system.
# Spec ref: Eqs I.1.1a-c (kinetics + total reactivity), I.1.2 (Doppler),
#           I.1.3 (moderator), I.1.7 (boron).

from __future__ import annotations

import math

import numpy as np

from config import (
    ALPHA_DOPPLER,
    ALPHA_MOD,
    BETA_GROUPS,
    BETA_TOTAL,
    BORON_WORTH_MAG,
    B_REF,
    BU_EOC,
    LAMBDA_GROUPS,
    LAMBDA_PROMPT,
    T_FUEL_REF,
    T_MOD_REF,
)


def six_group_kinetics(n: float, C: np.ndarray, rho: float) -> tuple[float, np.ndarray]:
    """
    Six-group point kinetics: prompt neutrons + 6 delayed precursor groups.
    Eqs I.1.1a-b

    Args:
        n:   neutron population / rated-power fraction [dimensionless]
        C:   delayed precursor concentrations C1..C6, length 6 [dimensionless]
        rho: total reactivity [dk/k]

    Returns:
        dn_dt:  d(n)/dt [1/s]
        dC_dt:  d(C_i)/dt, length 6 [1/s]
    """
    dn_dt = (rho - BETA_TOTAL) / LAMBDA_PROMPT * n + float(np.dot(LAMBDA_GROUPS, C))
    dC_dt = BETA_GROUPS / LAMBDA_PROMPT * n - LAMBDA_GROUPS * C
    return dn_dt, dC_dt


def precursor_equilibrium(n: float) -> np.ndarray:
    """
    Steady-state precursor concentrations for a given power level (dC_i/dt = 0).
    From Eq I.1.1b: C_i = beta_i * n / (Lambda * lambda_i).

    Args:
        n: neutron population / rated-power fraction [dimensionless]

    Returns:
        C: equilibrium precursor concentrations C1..C6, length 6 [dimensionless]
    """
    return BETA_GROUPS * n / (LAMBDA_PROMPT * LAMBDA_GROUPS)


def alpha_doppler_pcm_C(T_fuel_C: float, burnup_MWdtU: float = 0.0) -> float:
    """
    State-dependent Doppler coefficient [pcm/°C]. Eq I.1.2 — coefficient term.

    Temperature dependence from resonance integral theory: α_D ∝ 1/√T_K.
    Calibrated so α_D(T_FUEL_REF, BU=0) = ALPHA_DOPPLER × 1e5 = -2.8 pcm/°C.

    APPROXIMATION (SPEC A5 override): SPEC treats α_D as constant across the operating
    range. This adds the physically grounded temperature and burnup dependences.
    Burnup correction: Pu-239 buildup increases |α_D| ~12% per cycle (more resonant
    absorbers); linear in burnup fraction (benchmark: NRC NUREG/CR-6665).

    Args:
        T_fuel_C:     fuel average temperature [°C]
        burnup_MWdtU: fuel burnup [MWd/tU]; 0.0 for short-scale (BU frozen per A9)

    Returns:
        α_D: Doppler coefficient [pcm/°C], negative
    """
    T_K = np.maximum(T_fuel_C + 273.15, 400.0)        # scalar or array; guard unphysical low T
    T_ref_K = float(T_FUEL_REF) + 273.15              # 873.15 K
    alpha_pcm = float(ALPHA_DOPPLER) * 1e5 * np.sqrt(T_ref_K / T_K)
    pu_factor = 1.0 + 0.12 * float(max(burnup_MWdtU, 0.0)) / float(BU_EOC)
    return alpha_pcm * pu_factor


def alpha_mod_pcm_C(B_ppm: float, T_mod_C: float = T_MOD_REF) -> float:
    """
    State-dependent moderator temperature coefficient [pcm/°C]. Eq I.1.3 — coefficient term.

    Primary dependence is soluble boron: higher B → harder spectrum → less negative MTC.
    Calibrated to PWR design basis:
      B = 0 ppm (EOC) → α_MTC ≈ -40 pcm/°C (water density dominates)
      B = 1200 ppm (BOC ref) → α_MTC ≈ -20 pcm/°C  (= ALPHA_MOD × 1e5 ✓)

    Correlation: α_MTC(B) = -40 + B × (20/1200) pcm/°C  (linear in B)
    Temperature correction: -0.02 pcm/°C per °C above T_MOD_REF (second-order density effect).

    APPROXIMATION (SPEC A5 override): SPEC treats MTC as constant (-20 pcm/°C).
    This adds the physically motivated boron and moderator-temperature dependences.
    Reference: NRC NUREG-1430, Section 4.3 (Westinghouse 4-loop PWR physics analysis).

    Args:
        B_ppm:   soluble boron concentration [ppm]
        T_mod_C: moderator (coolant) temperature [°C]

    Returns:
        α_MTC: moderator temperature coefficient [pcm/°C], negative (positive at very high B)
    """
    # Boron dependence: linear from -40 pcm/°C at B=0 to -20 pcm/°C at B=B_REF
    _A_EOC = -40.0                                 # MTC at B=0, EOC [pcm/°C]
    _A_BOC = float(ALPHA_MOD) * 1e5               # MTC at B_REF, BOC [pcm/°C] = -20
    slope = (_A_BOC - _A_EOC) / float(B_REF)      # 20/1200 = 0.01667 pcm/°C per ppm
    alpha_B = _A_EOC + max(B_ppm, 0.0) * slope
    # Temperature correction: more negative at higher T_mod (density effect)
    alpha_T = -0.02 * (T_mod_C - float(T_MOD_REF))
    # Physical bounds: clamped to [-50, +5] pcm/°C  (np.clip works for scalars and arrays)
    return np.clip(alpha_B + alpha_T, -50.0, 5.0)


def doppler_feedback(
    T_fuel_C: float,
    T_ref_C: float = T_FUEL_REF,
    burnup_MWdtU: float = 0.0,
) -> float:
    """
    Doppler (fuel temperature) reactivity feedback. Eq I.1.2

    Uses state-dependent coefficient α_D(T_fuel, BU) via alpha_doppler_pcm_C().
    At the reference state (T_fuel = T_FUEL_REF, BU = 0), α_D = ALPHA_DOPPLER × 1e5
    and the function is numerically identical to the constant-coefficient form.

    Args:
        T_fuel_C:     fuel temperature [degC]
        T_ref_C:      reference fuel temperature [degC]
        burnup_MWdtU: burnup [MWd/tU]; default 0.0 (frozen in short-scale per A9)

    Returns:
        rho_D: Doppler reactivity [dk/k]
    """
    alpha_dk_k = alpha_doppler_pcm_C(T_fuel_C, burnup_MWdtU) * 1e-5
    return alpha_dk_k * (T_fuel_C - T_ref_C)


def moderator_feedback(
    T_cool_C: float,
    T_ref_C: float = T_MOD_REF,
    B_ppm: float = B_REF,
) -> float:
    """
    Moderator (coolant temperature) reactivity feedback. Eq I.1.3

    Uses state-dependent coefficient α_MTC(B_ppm, T_cool) via alpha_mod_pcm_C().
    At the reference state (T_cool = T_MOD_REF, B = B_REF), α_MTC = ALPHA_MOD × 1e5
    and the function is numerically identical to the constant-coefficient form.

    Args:
        T_cool_C: coolant/moderator temperature [degC]
        T_ref_C:  reference moderator temperature [degC]
        B_ppm:    soluble boron concentration [ppm]; default B_REF (1200 ppm)

    Returns:
        rho_mod: moderator reactivity [dk/k]
    """
    alpha_dk_k = alpha_mod_pcm_C(B_ppm, T_cool_C) * 1e-5
    return alpha_dk_k * (T_cool_C - T_ref_C)


def boron_reactivity(B_ppm: float) -> float:
    """
    Soluble-boron reactivity referenced to 0 ppm. Eq I.1.7

    Boron is a neutron poison: dRho/dB = -BORON_WORTH_MAG < 0 always.
    With B_ref = 0, rho_boron <= 0 for all physical concentrations.
    The fresh-fuel excess reactivity that offsets boron at BOC lives in
    RHO_EXCESS_BOC_PCM (config.py), not here.

    dRho/dB = -10 pcm/ppm (= BORON_WORTH_MAG × 1e5)

    Args:
        B_ppm: soluble boron concentration [ppm] (>= 0)

    Returns:
        rho_boron: boron reactivity [dk/k], always <= 0
    """
    return -BORON_WORTH_MAG * B_ppm


def total_reactivity(
    rho_ext: float,
    rho_D: float,
    rho_mod: float,
    rho_xe: float,
    rho_sm: float,
    rho_boron: float,
) -> float:
    """
    Total core reactivity — sum of external and feedback contributions. Eq I.1.1c

    Returns:
        rho: total reactivity [dk/k]
    """
    return rho_ext + rho_D + rho_mod + rho_xe + rho_sm + rho_boron
