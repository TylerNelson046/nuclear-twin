# physics/msr/capacity.py — MSR capacity factor.
# High because there is NO refueling outage (online refueling) — only occasional
# graphite-replacement / salt-chemistry maintenance windows. Contrast with the PWR CF,
# which is dominated by 30-day refueling outages. Spec ref: MSRSpec.md [M-17a],[M-17b].

from __future__ import annotations

import numpy as np

from config import CF_TARGET_MSR


def capacity_factor(energy_generated_MWd: float, P_rated_MW: float, elapsed_days: float) -> float:
    """
    Capacity factor. [M-17b]  CF = energy generated / (P_rated · elapsed time).

    Args:
        energy_generated_MWd: cumulative energy [MWd]
        P_rated_MW:           rated thermal power [MW]
        elapsed_days:         elapsed calendar time [d]
    Returns:
        CF [dimensionless, 0..1]
    """
    denom = P_rated_MW * elapsed_days
    if denom <= 0.0:
        return 0.0
    return energy_generated_MWd / denom


def capacity_factor_from_downtime(maintenance_days: float, total_days: float) -> float:
    """
    Availability-style capacity from planned downtime only (full power otherwise). [M-17a]

    For an MSR the only planned downtime is graphite-replacement / salt-chemistry windows;
    there is no refueling outage.

    Args:
        maintenance_days: total planned maintenance downtime [d]
        total_days:       total operating horizon [d]
    Returns:
        CF [dimensionless, 0..1]
    """
    if total_days <= 0.0:
        return 0.0
    return max(0.0, 1.0 - maintenance_days / total_days)


def capacity_factor_series(
    years: np.ndarray,
    graphite_replacements: list[float],
    days_per_replacement: float,
) -> np.ndarray:
    """
    Capacity-factor time series from cumulative planned graphite-replacement downtime.
    [M-17a],[M-17b]

    Each graphite replacement takes the reactor down for `days_per_replacement`. The outage
    is modeled as a real window that RAMPS over its duration (not an instantaneous step), so
    cumulative operating time — and therefore capacity-weighted burnup — never moves backward:
        maint_days(t) = Σ_r clip(elapsed_days(t) − t_repl_r, 0, days_per_replacement)
        CF(t)         = 1 − maint_days(t) / elapsed_days(t)
    Multiplying full-power cumulative burnup by CF(t) yields the exact capacity-weighted
    burnup ∫ P·CF dt (P constant ⇒ BU_full ∝ elapsed_days ⇒ BU_full·CF ∝ operating_days,
    which is monotonically non-decreasing).

    Args:
        years:                 output grid [yr]
        graphite_replacements: replacement times [yr]
        days_per_replacement:  planned outage length per replacement [d]
    Returns:
        CF(t) aligned to `years` [dimensionless, 0..1]; CF_TARGET_MSR at t=0 (elapsed=0)
    """
    years_arr = np.asarray(years, dtype=float)
    repl_days = np.asarray(list(graphite_replacements), dtype=float) * 365.25
    elapsed_days = years_arr * 365.25
    if repl_days.size:
        maint_days = np.array([
            float(np.sum(np.clip(ed - repl_days, 0.0, days_per_replacement)))
            for ed in elapsed_days
        ])
    else:
        maint_days = np.zeros_like(years_arr)
    safe_elapsed = np.where(elapsed_days > 0.0, elapsed_days, 1.0)   # avoid 0/0 at t=0
    return np.where(
        elapsed_days > 0.0,
        np.maximum(0.0, 1.0 - maint_days / safe_elapsed),
        CF_TARGET_MSR,
    )
