# physics/msr/thermal.py — MSR flowing-fuel three-node thermal model.
# The fuel salt is the coolant: fission heat is deposited in the circulating salt,
# shared with the graphite, and carried to the heat exchanger where the secondary loop
# (the load) removes it. Lumped nodes: fuel-salt (core), graphite, heat-exchanger salt.
# Timescale: MICRO/MESO.
# Spec ref: MSRSpec.md [M-8a] (fuel salt), [M-8b] (graphite), [M-8c] (heat exchanger).

from __future__ import annotations

from config import (
    CP_GRAPH_MSR,
    CP_SALT_MSR,
    GAMMA_GRAPH_HEAT_MSR,
    M_GRAPH_MSR,
    M_SALT_CORE_MSR,
    M_SALT_HX_MSR,
    MDOT_SALT_MSR,
    P_RATED_MSR_TH,
    R_FG_MSR,
)


def fission_power(n: float, P0: float = P_RATED_MSR_TH) -> float:
    """
    Fission power deposited in the core at power fraction n. [M-8]

    Args:
        n:  neutron population / rated-power fraction [dimensionless]
        P0: rated thermal power [W]
    Returns:
        P: thermal power [W]
    """
    return P0 * n


def thermal_derivatives(
    T_fuel_C: float,
    T_graph_C: float,
    T_hx_C: float,
    P_W: float,
    Q_secondary_W: float,
    f_flow: float = 1.0,
) -> tuple[float, float, float]:
    """
    Three-node flowing-fuel energy balance. [M-8a,b,c]

    [M-8a] m_f Cp_f dT_fuel/dt  = P_core − (T_fuel−T_graph)/R_fg − ṁ_f Cp_f (T_fuel−T_hx)
    [M-8b] m_g Cp_g dT_graph/dt = P_graph + (T_fuel−T_graph)/R_fg
    [M-8c] m_h Cp_h dT_hx/dt    = ṁ_f Cp_f (T_fuel−T_hx) − Q_secondary

    A fraction GAMMA_GRAPH_HEAT of fission power is deposited directly in the graphite
    (gamma heating); the remainder heats the salt. Salt mass flow ṁ_f scales with f_flow.

    Args:
        T_fuel_C:      fuel-salt (core-average) temperature [degC]
        T_graph_C:     graphite temperature [degC]
        T_hx_C:        heat-exchanger / cold-leg salt temperature [degC]
        P_W:           total fission power [W]
        Q_secondary_W: heat removed by the secondary loop (the load) [W]
        f_flow:        pump/flow fraction [dimensionless]
    Returns:
        (dT_fuel/dt, dT_graph/dt, dT_hx/dt) in [degC/s]
    """
    mdot = MDOT_SALT_MSR * f_flow
    P_graph = GAMMA_GRAPH_HEAT_MSR * P_W        # direct gamma heating of graphite
    P_salt = P_W - P_graph
    q_fg = (T_fuel_C - T_graph_C) / R_FG_MSR     # fuel → graphite conduction [W]
    q_conv = mdot * CP_SALT_MSR * (T_fuel_C - T_hx_C)  # salt convection to HX [W]

    dT_fuel = (P_salt - q_fg - q_conv) / (M_SALT_CORE_MSR * CP_SALT_MSR)
    dT_graph = (P_graph + q_fg) / (M_GRAPH_MSR * CP_GRAPH_MSR)
    dT_hx = (q_conv - Q_secondary_W) / (M_SALT_HX_MSR * CP_SALT_MSR)
    return dT_fuel, dT_graph, dT_hx


def steady_secondary_demand(n: float, P0: float = P_RATED_MSR_TH) -> float:
    """
    Secondary-loop heat removal that balances fission power at power fraction n. [M-8c]

    At steady state the load pulls exactly the fission power. Used as the default
    Q_secondary so the plant sits at equilibrium unless the user perturbs the load.

    Args:
        n:  power fraction [dimensionless]
        P0: rated thermal power [W]
    Returns:
        Q_secondary [W]
    """
    return P0 * n
