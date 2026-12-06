# physics/msr/salt_chemistry.py — MSR salt redox potential & corrosion (long scale).
# Fission drives the fuel salt oxidizing (raises the U(IV)/U(III) ratio); periodic
# reduction (e.g. contacting with Be metal) holds it in a corrosion-safe band. A higher
# redox ratio leaches Cr from the Hastelloy-N → faster corrosion. Diagnostic/KPI only —
# does not feed the reactivity balance. Spec ref: MSRSpec.md [M-12a],[M-12b].

from __future__ import annotations

import math

from config import K_CORR_MSR, REDOX_RATIO_SETPOINT_MSR


def redox_drift_rate(fission_rate_norm: float, reduction_rate: float) -> float:
    """
    Rate of change of the U(IV)/U(III) redox ratio. [M-12a]

    dR/dt = k_oxidize·(fission activity) − reduction_rate. Fission oxidizes the salt;
    operator reduction (Be additions) pulls it back toward the setpoint.

    Args:
        fission_rate_norm: fission activity as a fraction of rated [dimensionless]
        reduction_rate:    operator redox-control rate [ratio/s]
    Returns:
        dR/dt [ratio per s]
    """
    K_OXIDIZE = 1.0e-6  # oxidation gain per unit rated fission activity [ratio/s]  # [CAL]
    return K_OXIDIZE * fission_rate_norm - reduction_rate


def corrosion_rate(redox_ratio: float, T_fuel_C: float, T_ref_C: float = 700.0) -> float:
    """
    Hastelloy-N corrosion (Cr leaching) rate. [M-12b]

    dCorr/dt = K_corr · (R/R_setpoint) · exp((T−T_ref)/100). Rises with redox ratio (more
    oxidizing salt) and temperature (Arrhenius-like). Used for a maintenance/corrosion KPI.

    Args:
        redox_ratio: current U(IV)/U(III) ratio [dimensionless]
        T_fuel_C:    fuel-salt temperature [degC]
        T_ref_C:     reference temperature [degC]
    Returns:
        corrosion depth rate [µm/yr]
    """
    r_factor = max(redox_ratio, 0.0) / REDOX_RATIO_SETPOINT_MSR
    t_factor = math.exp((T_fuel_C - T_ref_C) / 100.0)
    return K_CORR_MSR * 1e3 * r_factor * t_factor
