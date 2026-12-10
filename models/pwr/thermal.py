# models/pwr/thermal.py — Single-node fuel + coolant thermal hydraulics.
# Implements the 2-node thermal ODE: T_fuel and T_cool as state variables.
# Couples to kinetics via Doppler (T_fuel) and moderator (T_cool) feedback.
# Coolant mass flow (mdot) is time-varying — injected by events/scheduler.py (Phase 4).
# Spec ref: Eqs I.1.4a-b. Internal units: degC.

from __future__ import annotations

import math as _math

from config import (
    ACTIVE_FUEL_HEIGHT_M,
    CP_COOLANT,
    CP_FUEL,
    DECAY_HEAT_A,
    DECAY_HEAT_ALPHA,
    DECAY_HEAT_T_MIN_S,
    FLOW_FRACTION_MIN,
    FUEL_PELLET_RADIUS_M,
    FUEL_ROD_OUTER_RADIUS_M,
    GAP_CONDUCTANCE_W_M2_C,
    H_FILM,
    K_CLAD,
    M_COOLANT,
    M_FUEL,
    MDOT_RATED,
    N_FUEL_RODS,
    R_CLAD_IN,
    R_FC,
    T_INLET,
)


def decay_heat_power(t_since_trip_s: float, P0_W: float) -> float:
    """
    ANS-5.1-2014 simplified 3-term fission-product decay-heat correlation.
    APPROXIMATION: not in SPEC.md; sourced from ANS-5.1-2014. Valid for t ≥ 10 s.

    P_decay / P0 = Σ_j  A_j · t_eff^(−alpha_j)

    t is floored at DECAY_HEAT_T_MIN_S to avoid the t→0 singularity.
    At t_eff = 1 s the fraction is ~8.6 %; at t = 3600 s it is ~1.3 %.

    Args:
        t_since_trip_s: time elapsed since reactor trip [s]; must be ≥ 0
        P0_W:           pre-trip fission power [W]

    Returns:
        P_decay_W: fission-product decay-heat power [W]
    """
    t_eff = max(t_since_trip_s, DECAY_HEAT_T_MIN_S)
    fraction = sum(
        float(a) * t_eff ** (-float(alpha))
        for a, alpha in zip(DECAY_HEAT_A, DECAY_HEAT_ALPHA)
    )
    return P0_W * fraction


def thermal_node_odes(
    T_fuel_C: float,
    T_cool_C: float,
    P_W: float,
    mdot_kg_s: float = MDOT_RATED,
    *,
    decay_heat_W: float = 0.0,
    heatsink_frac: float = 1.0,
) -> tuple[float, float]:
    """
    Two-node (fuel, coolant) heat-balance ODEs. Eqs I.1.4a-b

    Fuel:    m_f·Cp_f·dT_f/dt = (P_W + decay_heat_W) − (T_f − T_c)/R_fc
    Coolant: m_c·Cp_c·dT_c/dt = (T_f − T_c)/R_fc − heatsink_frac·mdot·Cp_c·(T_c − T_in)

    decay_heat_W adds fission-product decay heat to the fuel node (always zero for
    normal runs; populated by decay_heat_power() for SCRAM/SBO scenarios).
    heatsink_frac scales the secondary-side heat-removal capacity (1.0 = full;
    < 1.0 = degraded, e.g. SBO passive cooling only).

    When both optional args are at their defaults (0.0 and 1.0) the equations
    are numerically identical to the original two-arg form — the baseline
    regression is unaffected.

    Args:
        T_fuel_C:     fuel temperature [degC]
        T_cool_C:     coolant temperature [degC]
        P_W:          fission power [W]  (= P_RATED_TH * n)
        mdot_kg_s:    coolant mass flow rate [kg/s]
        decay_heat_W: fission-product decay-heat power added to fuel node [W]; default 0
        heatsink_frac: fraction of nominal secondary heat-removal capacity [0, 1]; default 1

    Returns:
        dT_fuel_dt: d(T_fuel)/dt [degC/s]
        dT_cool_dt: d(T_cool)/dt [degC/s]
    """
    q_fc = (T_fuel_C - T_cool_C) / R_FC  # fuel -> coolant heat rate [W]
    dT_fuel_dt = (P_W + decay_heat_W - q_fc) / (M_FUEL * CP_FUEL)
    dT_cool_dt = (q_fc - heatsink_frac * mdot_kg_s * CP_COOLANT * (T_cool_C - T_INLET)) / (
        M_COOLANT * CP_COOLANT
    )
    return dT_fuel_dt, dT_cool_dt


def fuel_radial_profile(
    P_W: float, T_cool_C: float
) -> tuple[float, float, float]:
    """
    1-D cylindrical fuel temperature profile at average linear power. Eq I.1.4a (extension)

    Computes the three characteristic temperatures in the radial conduction stack:
      coolant → film → cladding → gap → pellet surface → volume-average → centerline

    k_fuel is evaluated at the pellet surface temperature (better approximation than
    using T_coolant; full iteration would require a nonlinear solver).

    Args:
        P_W:      core thermal power [W]
        T_cool_C: coolant node temperature (outlet) [°C]

    Returns:
        T_centerline [°C], T_vol_avg [°C], T_surface [°C]
    """
    from physics.thermal_hydraulics import k_fuel_W_mK

    q_prime = P_W / (N_FUEL_RODS * ACTIVE_FUEL_HEIGHT_M)  # avg linear heat rate [W/m]

    dT_film = q_prime / (2.0 * _math.pi * FUEL_ROD_OUTER_RADIUS_M * H_FILM)
    dT_clad = (q_prime / (2.0 * _math.pi * K_CLAD)
               * _math.log(FUEL_ROD_OUTER_RADIUS_M / R_CLAD_IN))
    dT_gap  = q_prime / (2.0 * _math.pi * FUEL_PELLET_RADIUS_M * GAP_CONDUCTANCE_W_M2_C)
    T_surface = T_cool_C + dT_film + dT_clad + dT_gap

    k_f = k_fuel_W_mK(T_surface)
    T_vol_avg    = T_surface + q_prime / (8.0 * _math.pi * k_f)
    T_centerline = T_surface + q_prime / (4.0 * _math.pi * k_f)
    return T_centerline, T_vol_avg, T_surface


def steady_state_temps(
    P_W: float, mdot_kg_s: float = MDOT_RATED
) -> tuple[float, float]:
    """
    Steady-state fuel/coolant temperatures (dT/dt = 0 in Eqs I.1.4a-b).

    Setting both derivatives to zero gives:
        T_cool = T_in + P/(mdot*Cp_c)
        T_fuel = T_cool + P*R_fc

    When forced flow is below ``FLOW_FRACTION_MIN`` of rated (~pump off), no
    forced-flow algebraic steady state exists for P > 0. Mirror the MSR pump-off
    guard: return a defined no-forced-flow seed (coolant at inlet; fuel still
    coupled by R_fc). The ODE evolves heat-up under zero-flow cooling.

    Args:
        P_W:       core thermal power [W]
        mdot_kg_s: coolant mass flow rate [kg/s]

    Returns:
        T_fuel_C: steady-state fuel temperature [degC]
        T_cool_C: steady-state coolant temperature [degC]
    """
    mdot = float(mdot_kg_s)
    if mdot < FLOW_FRACTION_MIN * float(MDOT_RATED):
        # No forced flow — defined seed, never divide by ~0.
        T_cool_C = float(T_INLET)
        T_fuel_C = T_cool_C + float(P_W) * R_FC
        return T_fuel_C, T_cool_C

    T_cool_C = T_INLET + P_W / (mdot * CP_COOLANT)
    T_fuel_C = T_cool_C + P_W * R_FC
    return T_fuel_C, T_cool_C
