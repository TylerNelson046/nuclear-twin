# models/pwr/burnup.py — Fuel depletion ODEs and boron letdown for DAILY/MONTHLY timescale.
# Implements:
#   Eq I.2.1a — burnup ODE: dBU/dt = P_th / (M_U × E_MWD_TO_J)  [MWd/tU/s]
#   Eq I.2.1b — U-235 depletion ODE: dN_U235/dt = -sigma_f_U235 × phi × N_U235
#   Eq I.2.1c — Pu-239 buildup ODE: dN_Pu239/dt = sigma_c_U238 × phi × N_U238
#                                                  - lambda_Pu × N_Pu239
#                                                  - sigma_f_Pu × phi × N_Pu239
#   Eq I.2.4  — boron letdown (algebraic): B = B_BOC × [1 - delta_BU / BU_EOC_CALIBRATED]
#
# All functions are DAILY/MONTHLY scale: kinetics are quasi-static, Xe/Sm at analytic equilibrium.
# N_U238 is treated as approximately constant at N_U238_0 (depletion timescale >> cycle length).

from __future__ import annotations

from config import (
    B_BOC,
    B_BOC_FIRST_CORE,
    BA_LETDOWN_EXP_FIRST_CORE,
    BU_EOC_CALIBRATED,
    E_MWD_TO_J,
    EQUIL_CYCLE_ONSET,
    LAMBDA_PU239,
    M_U_TONNES,
    N_U238_0,
    SIGMA_C_U238,
    SIGMA_F_PU239,
    SIGMA_F_U235,
)


def burnup_rate(P_th_W: float) -> float:
    """
    Burnup accumulation rate at a given thermal power. Eq I.2.1a

    dBU/dt = P_th / (M_U × E_MWD_TO_J)

    Args:
        P_th_W: core thermal power [W]

    Returns:
        dBU_dt: burnup rate [MWd/tU/s]
    """
    return P_th_W / (M_U_TONNES * E_MWD_TO_J)


def u235_depletion_rate(N_U235: float, phi: float) -> float:
    """
    U-235 fission depletion. Eq I.2.1b

    dN_U235/dt = -sigma_f_U235 × phi × N_U235

    Args:
        N_U235: U-235 number density [atoms/cm³]
        phi:    core-average neutron flux [n/cm²/s]

    Returns:
        dN_U235_dt: d(N_U235)/dt [atoms/cm³/s]
    """
    return -SIGMA_F_U235 * phi * N_U235


def pu239_buildup_rate(N_Pu239: float, phi: float) -> float:
    """
    Pu-239 production from U-238 capture minus Pu-239 loss. Eq I.2.1c

    dN_Pu239/dt = sigma_c_U238 × phi × N_U238 - lambda_Pu × N_Pu239 - sigma_f_Pu × phi × N_Pu239

    U-238 number density is held fixed at N_U238_0 (depletion negligible over one cycle).

    Args:
        N_Pu239: Pu-239 number density [atoms/cm³]
        phi:     core-average neutron flux [n/cm²/s]

    Returns:
        dN_Pu239_dt: d(N_Pu239)/dt [atoms/cm³/s]
    """
    production = SIGMA_C_U238 * phi * N_U238_0
    decay_loss = LAMBDA_PU239 * N_Pu239
    fission_loss = SIGMA_F_PU239 * phi * N_Pu239
    return production - decay_loss - fission_loss


def boron_boc_for_cycle(cycle: int) -> float:
    """
    BOC critical boron for the given fuel-cycle number. Eq I.2.4 (extended)

    Cycle 1 (all-fresh fuel) requires markedly higher soluble boron to hold down
    the larger excess reactivity.  Cycles 2 … EQUIL_CYCLE_ONSET−1 are linearly
    interpolated; cycles ≥ EQUIL_CYCLE_ONSET use the standard equilibrium B_BOC.

    Args:
        cycle: 1-based fuel cycle number [integer]

    Returns:
        B_boc: BOC critical boron for this cycle [ppm]
    """
    if cycle <= 1:
        return B_BOC_FIRST_CORE
    if cycle >= EQUIL_CYCLE_ONSET:
        return B_BOC
    frac = float(cycle - 1) / float(EQUIL_CYCLE_ONSET - 1)
    return B_BOC_FIRST_CORE + frac * (B_BOC - B_BOC_FIRST_CORE)


def letdown_shape_for_cycle(cycle: int) -> float:
    """
    Boron-letdown shape exponent for the given fuel-cycle number. Eq I.2.4 (extended)

    APPROXIMATION: first-core burnable absorbers (Gd₂O₃) burn out in the first
    ~30 % of the cycle, requiring faster soluble-boron reduction early on.  An
    exponent > 1 captures this concave initial drop.  Equilibrium cycles (no BA
    loading) use exponent = 1.0, recovering the linear spec formula exactly.

    Args:
        cycle: 1-based fuel cycle number [integer]

    Returns:
        shape_exp: letdown exponent [dimensionless]; 1.0 for equilibrium cycles
    """
    if cycle <= 1:
        return BA_LETDOWN_EXP_FIRST_CORE
    if cycle >= EQUIL_CYCLE_ONSET:
        return 1.0
    frac = float(cycle - 1) / float(EQUIL_CYCLE_ONSET - 1)
    return BA_LETDOWN_EXP_FIRST_CORE + frac * (1.0 - BA_LETDOWN_EXP_FIRST_CORE)


def boron_letdown(
    delta_BU: float,
    B_boc: float = B_BOC,
    shape_exp: float = 1.0,
    residual_ppm: float = 0.0,
) -> float:
    """
    Soluble boron concentration as function of incremental burnup since BOC. Eq I.2.4

    B = residual_ppm + (B_boc − residual_ppm) × max(0, 1 − delta_BU / BU_EOC_CALIBRATED)^shape_exp

    For equilibrium cycles shape_exp = 1 (linear, per spec) and residual_ppm = 0.
    With ENABLE_BORON_NONLINEAR: shape_exp = BORON_LETDOWN_EQ_SHAPE_EXP (> 1 gives downward
    curvature — drops faster early, slower near EOC) and residual_ppm = B_EOC_RESIDUAL_PPM.

    delta_BU = BU(t) − BU_BOC_ref is the burnup accumulated since the last refueling reset.

    Args:
        delta_BU:     burnup since start of current fuel cycle [MWd/tU]
        B_boc:        BOC critical boron for this cycle [ppm]; default equilibrium value
        shape_exp:    letdown shape exponent [dimensionless]; 1.0 = linear (equilibrium)
        residual_ppm: EOC boron floor [ppm]; 0.0 = reaches exactly zero at EOC

    Returns:
        B: dissolved boron concentration [ppm]
    """
    frac = max(0.0, 1.0 - delta_BU / BU_EOC_CALIBRATED)
    return residual_ppm + (B_boc - residual_ppm) * (frac ** shape_exp)
