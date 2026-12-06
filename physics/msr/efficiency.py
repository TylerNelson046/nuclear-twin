# physics/msr/efficiency.py — MSR balance-of-plant thermal efficiency.
# NOTE: the MSRE itself had NO turbine (heat was dumped to air). η_thermal is a
# HYPOTHETICAL power-cycle efficiency for a commercial MSR at MSRE outlet temperature
# (~650 degC → supercritical steam or Brayton). It is a USER input with a UI disclaimer,
# NOT an MSRE-measured value (same honesty pattern as Helion's η_direct).
# Spec ref: MSRSpec.md [M-15].

from __future__ import annotations

from config import ETA_THERMAL_MSR, P_RATED_MSR_TH


def net_electric_power(P_thermal_W: float, eta_thermal: float = ETA_THERMAL_MSR) -> float:
    """
    Net electric power. [M-15]  P_electric = η_thermal · P_thermal.

    Args:
        P_thermal_W: thermal power [W]
        eta_thermal: user-supplied power-cycle efficiency [dimensionless] (see module note)
    Returns:
        P_electric [W]
    """
    return eta_thermal * P_thermal_W


def rated_electric_power(eta_thermal: float = ETA_THERMAL_MSR) -> float:
    """Rated net electric power [W] at the reference thermal power. [M-15]"""
    return net_electric_power(P_RATED_MSR_TH, eta_thermal)
