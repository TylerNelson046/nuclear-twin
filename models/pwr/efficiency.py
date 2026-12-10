# models/pwr/efficiency.py — Rankine cycle thermal efficiency with lumped η_SG.
# Implements:
#   Eq I.2.5a — overall efficiency: η_actual = η_Carnot × η_turbine × η_generator × η_SG(t)
#               At reduced flow: η_SG → η_SG × (ṁ/ṁ_rated)^0.3  (Eq I.2.5c)
#   Eq I.2.5b — electrical power: P_elec = P_th × η_actual
#
# Temperature inputs for the Carnot limit are in Kelvin (T_HOT, T_COLD from config).
# η_SG(t) is a long-scale state variable (frozen at ETA_SG_INIT in Phase 2;
# evolves under Eq I.4.2a in Phase 3).
#
# plant_electrical_mwe() is the single electrical-output definition for Transient,
# Compare, and any other PWR surface (Refinement Phase 5.5).

from __future__ import annotations

from config import (
    ETA_GENERATOR,
    ETA_SG_INIT,
    ETA_TURBINE,
    P_RATED_TH,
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


def plant_electrical_mwe(
    power_frac: float,
    flow_frac: float,
    outlet_temp_C: float,
    eta_thermal: float,
    *,
    eta_sg_factor: float = 1.0,
    p_rated_th_W: float = P_RATED_TH,
) -> float:
    """
    Net electrical output [MWe] for dashboard / Compare surfaces. Eqs I.2.5a–c

    η_elec = η_thermal_BOL × (η_SG(t)/η_SG,0) × (ṁ/ṁ_rated)^0.3 × outlet_correction

    outlet_correction is an APPROXIMATION (empirical 0.001/°C about 325.5 °C,
    clamped at 0.85) — not a SPEC equation (R2.4).

    This is the single MWe definition shared by PWR Transient and Compare
    (Refinement Phase 5.5). Transient operates at BOL (eta_sg_factor=1.0).

    Args:
        power_frac:     sustainable thermal power fraction [0–1]
        flow_frac:      coolant flow fraction [0–1]
        outlet_temp_C:  core outlet temperature [°C]
        eta_thermal:    BOL overall cycle efficiency [dimensionless]
        eta_sg_factor:  η_SG(t)/η_SG,0 aging factor [dimensionless]; 1.0 at BOL
        p_rated_th_W:   rated thermal power [W]

    Returns:
        P_elec: net electrical power [MWe]
    """
    thermal_mw = float(power_frac) * (float(p_rated_th_W) / 1e6)
    flow_sg_factor = float(flow_frac) ** 0.3
    # APPROXIMATION: empirical SG outlet-temperature correction — 0.001/°C
    # slope about a 325.5 °C anchor, floored at 0.85. Teaching factor only;
    # not a SPEC equation (same honesty standard as primary_pressure_mpa).
    outlet_correction = max(0.85, 1.0 - 0.001 * (float(outlet_temp_C) - 325.5))
    return (
        thermal_mw
        * float(eta_thermal)
        * float(eta_sg_factor)
        * flow_sg_factor
        * outlet_correction
    )


def primary_pressure_mpa(T_cool_avg_C: float) -> float:
    """
    Passive primary-pressure readout [MPa] for teaching KPIs (Phase 5.2).

    Anchored at design primary pressure (≈15.51 MPa) at rated average coolant
    temperature. Follows coolant average with a weak linear slope — display only,
    not a thermal-hydraulics equation. Marked APPROXIMATION.

    Args:
        T_cool_avg_C: core-average coolant temperature [°C]

    Returns:
        P_MPa: displayed primary pressure [MPa]
    """
    from config import PRIMARY_PRESSURE_PSIA, T_INLET, T_OUTLET_DESIGN

    # 1 psi = 6.894757e-3 MPa; 2250 psia → 15.513 MPa
    p_rated_mpa = float(PRIMARY_PRESSURE_PSIA) * 6.894757e-3
    t_rated = 0.5 * (float(T_INLET) + float(T_OUTLET_DESIGN))
    # APPROXIMATION: soft teaching slope (~10 kPa/°C), not a SPEC equation
    return p_rated_mpa + 0.01 * (float(T_cool_avg_C) - t_rated)
