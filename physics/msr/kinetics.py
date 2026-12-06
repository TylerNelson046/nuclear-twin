# physics/msr/kinetics.py — Circulating-fuel point kinetics for a molten salt reactor.
# The fuel salt carries delayed-neutron precursors around the loop, so precursors
# advect out of the core and partly decay externally → the effective delayed fraction
# is reduced (the MSR "circulation loss").  Modeled with a lumped two-region
# (in-core / in-loop) precursor system — pure ODE, Radau-safe, no delay term.
# Timescale: MICRO/MESO — full ODE system.
# Spec ref: MSRSpec.md [M-1] (neutron density), [M-2] (in-core precursors),
#           [M-3] (in-loop precursors), [M-4] (β_eff / circulation loss), [M-18] (fuel-cycle set).

from __future__ import annotations

import numpy as np

from config import (
    BETA_GROUPS,
    BETA_GROUPS_U233,
    BETA_TOTAL,
    BETA_TOTAL_U233,
    FLOW_FRACTION_MIN,
    LAMBDA_GROUPS,
    LAMBDA_GROUPS_U233,
    LAMBDA_PROMPT,
    MSR_FUEL_CYCLE_THORIUM,
    TAU_CORE_MSR,
    TAU_LOOP_MSR,
)


def delayed_neutron_set(fuel_cycle: str) -> tuple[np.ndarray, np.ndarray, float]:
    """
    Select the Keepin delayed-neutron parametrization for the active fuel cycle. [M-18]

    ENRICHED_U → U-235 groups (β_total = 0.006502).
    THORIUM    → U-233 groups (β_total ≈ 0.00264, ~40% of U-235 → faster kinetics).
    [M-1]-[M-3] are structurally identical; only these constants change.

    Args:
        fuel_cycle: MSR_FUEL_CYCLE_ENRICHED_U or MSR_FUEL_CYCLE_THORIUM
    Returns:
        (beta_groups, lambda_groups, beta_total) for the selected cycle
    """
    if fuel_cycle == MSR_FUEL_CYCLE_THORIUM:
        return BETA_GROUPS_U233, LAMBDA_GROUPS_U233, BETA_TOTAL_U233
    return BETA_GROUPS, LAMBDA_GROUPS, BETA_TOTAL


def transit_times(f_flow: float) -> tuple[float, float]:
    """
    Core residence and external-loop transit times at flow fraction f_flow. [M-3]

    τ = τ_nominal / f_flow. As f_flow → 0 (pump off), τ → ∞ and the exchange terms in
    [M-2]/[M-3] vanish, recovering the stationary (PWR-like) precursor equation.

    Args:
        f_flow: pump/flow fraction [dimensionless]; 0 = pump off
    Returns:
        (tau_core, tau_loop) in seconds; np.inf when the pump is effectively off
    """
    if f_flow <= FLOW_FRACTION_MIN:
        return np.inf, np.inf
    return TAU_CORE_MSR / f_flow, TAU_LOOP_MSR / f_flow


def circulating_kinetics(
    n: float,
    C_core: np.ndarray,
    C_loop: np.ndarray,
    rho: float,
    f_flow: float,
    fuel_cycle: str,
) -> tuple[float, np.ndarray, np.ndarray]:
    """
    Circulating-fuel six-group point kinetics. [M-1], [M-2], [M-3]

    [M-1] dn/dt   = ((ρ − β)/Λ)·n + Σ λ_i C_i^core          (delayed source from IN-CORE precursors only)
    [M-2] dCc/dt  = (β_i/Λ)·n − λ_i C_i^core − C_i^core/τ_core + C_i^loop/τ_loop
    [M-3] dCl/dt  = C_i^core/τ_core − λ_i C_i^loop − C_i^loop/τ_loop

    β here is the STATIC total delayed fraction; the circulation loss emerges from the
    precursor balance (do not also subtract β_eff — that double-counts).

    Args:
        n:          neutron population / rated-power fraction [dimensionless]
        C_core:     in-core precursor concentrations, length 6 [dimensionless]
        C_loop:     in-loop precursor concentrations, length 6 [dimensionless]
        rho:        total reactivity [dk/k]
        f_flow:     pump/flow fraction [dimensionless]
        fuel_cycle: active fuel cycle (selects β/λ set) [M-18]
    Returns:
        dn_dt:      d(n)/dt [1/s]
        dCc_dt:     d(C_i^core)/dt, length 6 [1/s]
        dCl_dt:     d(C_i^loop)/dt, length 6 [1/s]
    """
    beta_i, lambda_i, beta_tot = delayed_neutron_set(fuel_cycle)
    tau_core, tau_loop = transit_times(f_flow)
    inv_tc = 0.0 if np.isinf(tau_core) else 1.0 / tau_core
    inv_tl = 0.0 if np.isinf(tau_loop) else 1.0 / tau_loop

    # [M-1] neutron density — delayed source from in-core precursors only
    dn_dt = (rho - beta_tot) / LAMBDA_PROMPT * n + float(np.dot(lambda_i, C_core))
    # [M-2] in-core precursors: production − decay − advect-out + return-from-loop
    dCc_dt = beta_i / LAMBDA_PROMPT * n - lambda_i * C_core - inv_tc * C_core + inv_tl * C_loop
    # [M-3] in-loop precursors: inflow-from-core − decay − return-to-core
    dCl_dt = inv_tc * C_core - lambda_i * C_loop - inv_tl * C_loop
    return dn_dt, dCc_dt, dCl_dt


def precursor_equilibrium(
    n: float, f_flow: float, fuel_cycle: str
) -> tuple[np.ndarray, np.ndarray]:
    """
    Steady-state in-core and in-loop precursor concentrations at power n. [M-2],[M-3] set to 0.

    Solving dCc/dt = dCl/dt = 0 (see [M-4] derivation):
        C_i^loop = (C_i^core/τ_core) / (λ_i + 1/τ_loop)
        C_i^core = (β_i n/Λ) / (λ_i · [1 + (1/τ_core)/(λ_i + 1/τ_loop)])
    In the pump-off limit this reduces to the PWR form C_i = β_i n /(Λ λ_i).

    Args:
        n:          power fraction [dimensionless]
        f_flow:     flow fraction [dimensionless]
        fuel_cycle: active fuel cycle [M-18]
    Returns:
        (C_core_eq, C_loop_eq), each length 6 [dimensionless]
    """
    beta_i, lambda_i, _ = delayed_neutron_set(fuel_cycle)
    tau_core, tau_loop = transit_times(f_flow)
    inv_tc = 0.0 if np.isinf(tau_core) else 1.0 / tau_core
    inv_tl = 0.0 if np.isinf(tau_loop) else 1.0 / tau_loop

    C_core_eq = (beta_i * n / LAMBDA_PROMPT) / (lambda_i * (1.0 + inv_tc / (lambda_i + inv_tl)))
    C_loop_eq = (C_core_eq * inv_tc) / (lambda_i + inv_tl)
    return C_core_eq, C_loop_eq


def beta_effective(f_flow: float, fuel_cycle: str) -> float:
    """
    Effective delayed-neutron fraction with circulating fuel. [M-4]

    β_i,eff = β_i · (λ_i + 1/τ_loop) / (λ_i + 1/τ_loop + 1/τ_core);  β_eff = Σ β_i,eff.
    → β_total as f_flow → 0 (pump off; no circulation loss).

    Args:
        f_flow:     flow fraction [dimensionless]
        fuel_cycle: active fuel cycle [M-18]
    Returns:
        β_eff [dimensionless]
    """
    beta_i, lambda_i, beta_tot = delayed_neutron_set(fuel_cycle)
    tau_core, tau_loop = transit_times(f_flow)
    if np.isinf(tau_core):
        return float(beta_tot)
    inv_tc = 1.0 / tau_core
    inv_tl = 0.0 if np.isinf(tau_loop) else 1.0 / tau_loop
    beta_eff_i = beta_i * (lambda_i + inv_tl) / (lambda_i + inv_tl + inv_tc)
    return float(np.sum(beta_eff_i))


def circulation_loss_pcm(f_flow: float, fuel_cycle: str) -> float:
    """
    Reactivity lost to precursor circulation, in pcm (positive number). [M-4]

    Δβ_circ = β_total − β_eff(f_flow).  ≈ 204 pcm for U-235 at nominal flow (MSRE ~212).

    Args:
        f_flow:     flow fraction [dimensionless]
        fuel_cycle: active fuel cycle [M-18]
    Returns:
        Δβ_circ [pcm]
    """
    _, _, beta_tot = delayed_neutron_set(fuel_cycle)
    return (float(beta_tot) - beta_effective(f_flow, fuel_cycle)) * 1e5
