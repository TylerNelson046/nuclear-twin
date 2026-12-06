# physics/msr/feedback.py — MSR reactivity feedback and total reactivity.
# The fuel salt is the coolant: heating expands it and drops fissile density, giving a
# PROMPT strongly-negative coefficient (the dominant self-limiting term). Graphite heats
# slowly (large thermal mass) → a smaller, DELAYED negative coefficient.
# Spec ref: MSRSpec.md [M-5] (fuel-salt density feedback), [M-6] (graphite feedback),
#           [M-7] (total reactivity).

from __future__ import annotations

from config import (
    ALPHA_FUEL_MSR,
    ALPHA_GRAPH_MSR,
    T_FUEL_REF_MSR,
    T_GRAPH_REF_MSR,
)


def fuel_salt_feedback(T_fuel_C: float, T_ref_C: float = T_FUEL_REF_MSR) -> float:
    """
    Fuel-salt (density / thermal-expansion) reactivity feedback — PROMPT. [M-5]

    ρ_fuel = α_fuel · (T_fuel − T_ref), α_fuel < 0. Acts immediately: the salt expands
    as it heats, fissile density falls, reactivity drops. This is the primary MSR
    self-limiting mechanism.

    Args:
        T_fuel_C: fuel-salt temperature [degC]
        T_ref_C:  reference fuel-salt temperature [degC]
    Returns:
        rho_fuel: reactivity [dk/k], negative for T_fuel > T_ref
    """
    return ALPHA_FUEL_MSR * (T_fuel_C - T_ref_C)


def graphite_feedback(T_graph_C: float, T_ref_C: float = T_GRAPH_REF_MSR) -> float:
    """
    Graphite temperature reactivity feedback — DELAYED. [M-6]

    ρ_graph = α_graph · (T_graph − T_ref), α_graph < 0. Lags the prompt fuel response
    because the graphite heats slowly through its large thermal mass.

    Args:
        T_graph_C: graphite temperature [degC]
        T_ref_C:   reference graphite temperature [degC]
    Returns:
        rho_graph: reactivity [dk/k]
    """
    return ALPHA_GRAPH_MSR * (T_graph_C - T_ref_C)


def total_reactivity(
    rho_ext: float,
    rho_fuel: float,
    rho_graph: float,
    rho_xe: float,
    rho_sm: float,
    rho_control: float = 0.0,
) -> float:
    """
    Total core reactivity — sum of external, feedback, and poison contributions. [M-7]

    ρ = ρ_ext + ρ_fuel + ρ_graph + ρ_xe + ρ_sm + ρ_control.
    ρ_control is regulating/control-rod worth (fine trim & shutdown, not routine
    load-follow — the reactor self-regulates via ρ_fuel).

    Returns:
        rho: total reactivity [dk/k]
    """
    return rho_ext + rho_fuel + rho_graph + rho_xe + rho_sm + rho_control
