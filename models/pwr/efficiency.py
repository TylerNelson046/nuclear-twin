# models/pwr/efficiency.py — Rankine cycle thermal efficiency with lumped η_SG.
# Implements:
#   Eq I.2.5a — overall efficiency: η_actual = η_Carnot × η_turbine × η_generator × η_SG(t)
#               At reduced flow: η_SG → η_SG × (ṁ/ṁ_rated)^0.3  (Eq I.2.5c)
#   Eq I.2.5b — electrical power: P_elec = P_th × η_actual
#
# Temperature inputs for the Carnot limit are in Kelvin (T_HOT, T_COLD from config).
# η_SG(t) is a long-scale state variable (frozen at ETA_SG_INIT in Phase 2;
# evolves under Eq I.4.2a in Phase 3).

from __future__ import annotations

from config import (
    ETA_GENERATOR,
    ETA_SG_INIT,
    ETA_TURBINE,
    T_COLD,
    T_HOT,
)


def carnot_efficiency(T_hot_K: float = T_HOT, T_cold_K: float = T_COLD) -> float:
    """
    Ideal Carnot thermal efficiency at nominal hot- and cold-leg temperatures. Eq I.2.5a

    η_Carnot = 1 − T_cold / T_hot

    Args:
        T_hot_K:  hot-leg (steam) temperature [K]
        T_cold_K: cold-leg (condenser) temperature [K]

    Returns:
        eta_Carnot: ideal Carnot efficiency [dimensionless]
    """
    return 1.0 - T_cold_K / T_hot_K


def actual_efficiency(eta_SG: float = ETA_SG_INIT, mdot_frac: float = 1.0) -> float:
    """
    Overall plant thermal-to-electrical efficiency. Eqs I.2.5a, I.2.5c

    η_actual = η_Carnot × η_turbine × η_generator × η_SG_adj
    where η_SG_adj = η_SG × (ṁ/ṁ_rated)^0.3  (flow correction, Eq I.2.5c)

    Args:
        eta_SG:    current steam-generator lumped efficiency [dimensionless]
        mdot_frac: coolant mass-flow fraction of rated (1.0 = rated) [dimensionless]

    Returns:
        eta_actual: overall efficiency [dimensionless]
    """
    eta_SG_adj = eta_SG * (mdot_frac ** 0.3)
    return carnot_efficiency() * ETA_TURBINE * ETA_GENERATOR * eta_SG_adj


def electrical_power(P_th_W: float, eta_SG: float = ETA_SG_INIT, mdot_frac: float = 1.0) -> float:
    """
    Net electrical power output. Eq I.2.5b

    P_elec = P_th × η_actual

    Args:
        P_th_W:    core thermal power [W]
        eta_SG:    current steam-generator lumped efficiency [dimensionless]
        mdot_frac: coolant mass-flow fraction of rated [dimensionless]

    Returns:
        P_elec: electrical power [W]
    """
    return P_th_W * actual_efficiency(eta_SG, mdot_frac)
