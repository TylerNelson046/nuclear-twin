# physics/msr/materials.py — MSR long-scale aging: graphite & Hastelloy-N vessel.
# Graphite undergoes irradiation-induced dimensional change and is REPLACED at a fluence
# limit (periodic maintenance windows — the MSR's only planned outages). The Hastelloy-N
# vessel accumulates fluence/embrittlement like an LWR RPV but at a softer, lower flux.
# Timescale: YEARLY. Spec ref: MSRSpec.md [M-13a],[M-13b] (graphite), [M-14] (vessel).

from __future__ import annotations

from config import (
    MSR_DBTT_COEFF_C_PER_E21,
    PHI_FAST_MSR,
    PHI_GRAPH_LIMIT_MSR,
    PHI_VESSEL_RATE_MSR,
)


def graphite_fluence_rate(n: float, phi_fast_rated: float = PHI_FAST_MSR) -> float:
    """Graphite fast-fluence accumulation rate at power fraction n. [M-13a]  [n/cm^2/s]."""
    return phi_fast_rated * n


def graphite_needs_replacement(phi_graph: float, limit: float = PHI_GRAPH_LIMIT_MSR) -> bool:
    """Graphite replacement trigger. [M-13b]  True when fast fluence ≥ limit."""
    return phi_graph >= limit


def graphite_remaining_life_fraction(phi_graph: float, limit: float = PHI_GRAPH_LIMIT_MSR) -> float:
    """
    Remaining graphite life as a fraction (1 = fresh, 0 = at replacement limit). [M-13]

    Args:
        phi_graph: accumulated fast fluence [n/cm^2]
        limit:     replacement fluence limit [n/cm^2]
    Returns:
        remaining life fraction [dimensionless, 0..1]
    """
    return max(0.0, 1.0 - phi_graph / limit)


def vessel_fluence_rate(n: float, phi_vessel_rated: float = PHI_VESSEL_RATE_MSR) -> float:
    """Hastelloy-N vessel fast-fluence rate at power fraction n. [M-14]  [n/cm^2/s]."""
    return phi_vessel_rated * n


def vessel_dbtt_shift(phi_vessel: float, coeff_C_per_e21: float = MSR_DBTT_COEFF_C_PER_E21) -> float:
    """
    Vessel ductile-brittle transition-temperature shift (embrittlement). [M-14]

    ΔDBTT = coeff · (Φ_vessel / 1e21)^0.5  — same functional form as PWR RPV [I.4.1], with
    a smaller coefficient (Hastelloy-N in a softer, lower MSR flux than an LWR RPV).

    Args:
        phi_vessel:       accumulated vessel fast fluence [n/cm^2]
        coeff_C_per_e21:  embrittlement coefficient [degC per (1e21 n/cm^2)^0.5]
    Returns:
        ΔDBTT [degC]
    """
    return coeff_C_per_e21 * (max(phi_vessel, 0.0) / 1e21) ** 0.5
