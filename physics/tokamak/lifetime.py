# physics/tokamak/lifetime.py — Long-scale neutron economy & component life [T-17]..[T-20].
# Spec ref: TokamakSpec.md [T-17] (first-wall neutron loading), [T-18] (dpa), [T-19] (tritium
# breeding & inventory), [T-20] (magnet neutron dose). These set the tokamak reactor lifetime
# (neutron damage / tritium self-sufficiency), NOT fuel burnup. Rates are per full-power-year.

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from config import (
    D_MAG_LIMIT_TOK,
    DPA_LIMIT_TOK,
    E_DT_J_TOK,
    K_DPA_TOK,
    K_MAG_DOSE_TOK,
    LAMBDA_ATT_MAG_TOK,
    TBR_TARGET_TOK,
)
from physics.tokamak.machines import Machine

_DAYS_PER_YEAR: float = 365.25


def neutron_wall_loading(P_n: float, machine: Machine) -> float:
    """
    First-wall 14 MeV neutron loading. Spec [T-17].

    Gamma_n = P_n / A_wall

    Args:
        P_n:     neutron power [W]
        machine: reference-design parameter set (uses calibrated A_wall)
    Returns:
        Gamma_n: neutron wall loading [MW/m^2]
    """
    if machine.A_wall <= 0.0:
        return 0.0
    return (P_n / 1.0e6) / machine.A_wall


def dpa_rate(gamma_n: float) -> float:
    """
    First-wall displacement-damage rate. Spec [T-18].

    d(dpa)/dt = k_dpa * Gamma_n   [dpa per full-power-year]

    Args:
        gamma_n: neutron wall loading [MW/m^2]
    Returns:
        dpa accumulated per full-power-year [dpa/FPY]
    """
    return K_DPA_TOK * gamma_n


def first_wall_life_years(gamma_n: float) -> float:
    """Years of full-power operation until the first wall reaches DPA_LIMIT. Spec [T-18]."""
    rate = dpa_rate(gamma_n)
    return DPA_LIMIT_TOK / rate if rate > 0.0 else float("inf")


def first_wall_replacements(wall_life_cal_yr: float, horizon_yr: float) -> list[float]:
    """
    Calendar years at which the first wall reaches its dpa limit and is REPLACED. Spec [T-18].

    Unlike the superconducting coils [T-20], the first-wall/blanket is a swappable consumable —
    reaching DPA_LIMIT triggers a planned replacement outage, not the end of the plant. This is
    the tokamak analogue of the MSR graphite-replacement schedule ([M-17]); the replacements it
    returns drive the availability factor, not a hard life limit.

    Args:
        wall_life_cal_yr: calendar years of one wall before it hits DPA_LIMIT (= FPY / duty)
        horizon_yr:       plant horizon [yr]
    Returns:
        replacement calendar years strictly inside (0, horizon) — empty if the wall outlasts it
    """
    if not math.isfinite(wall_life_cal_yr) or wall_life_cal_yr <= 0.0:
        return []
    reps: list[float] = []
    k = 1
    while k * wall_life_cal_yr < horizon_yr:
        reps.append(k * wall_life_cal_yr)
        k += 1
    return reps


def availability_series(
    years: np.ndarray,
    replacements: list[float],
    days_per_replacement: float,
) -> np.ndarray:
    """
    Availability factor AF(t) = 1 − cumulative replacement-outage days / elapsed days. Spec [T-16].

    Each first-wall replacement takes the plant down for `days_per_replacement`. The outage is
    modeled as a real window that RAMPS over its duration (not an instantaneous step), so
    cumulative uptime — and any uptime-weighted integral (energy, tritium burned) — never moves
    backward. Identical construction to the MSR graphite-availability model
    (`physics.msr.capacity.capacity_factor_series`), so the two reactors' Plant-availability
    charts are read the same way.

        maint_days(t) = Σ_r clip(elapsed_days(t) − t_repl_r, 0, days_per_replacement)
        AF(t)         = 1 − maint_days(t) / elapsed_days(t)

    Args:
        years:                output grid [yr]
        replacements:         replacement calendar years [yr] (from first_wall_replacements)
        days_per_replacement: planned outage length per replacement [d]
    Returns:
        AF(t) aligned to `years` [0..1]; 1.0 at t=0 (no outage taken yet)
    """
    years_arr = np.asarray(years, dtype=float)
    elapsed_days = years_arr * _DAYS_PER_YEAR
    repl_days = np.asarray(list(replacements), dtype=float) * _DAYS_PER_YEAR
    if repl_days.size:
        maint_days = np.array([
            float(np.sum(np.clip(ed - repl_days, 0.0, days_per_replacement)))
            for ed in elapsed_days
        ])
    else:
        maint_days = np.zeros_like(years_arr)
    safe_elapsed = np.where(elapsed_days > 0.0, elapsed_days, 1.0)   # avoid 0/0 at t=0
    return np.where(elapsed_days > 0.0, np.maximum(0.0, 1.0 - maint_days / safe_elapsed), 1.0)


def tritium_burn_rate(P_fus: float) -> float:
    """
    Tritium consumption rate. Spec [T-19].

    burn rate = P_fus / E_DT   [D-T reactions/s = tritium atoms burned/s]

    Args:
        P_fus: fusion power [W]
    Returns:
        tritium atoms burned per second [s^-1]
    """
    return P_fus / E_DT_J_TOK


def tritium_inventory_rate(P_fus: float, TBR: float = TBR_TARGET_TOK) -> float:
    """
    Net tritium inventory growth rate (decay handled on the long-scale stepper). Spec [T-19].

    dT2/dt (breeding part) = (TBR - 1) * burn_rate

    Self-sufficiency requires TBR >= 1 (inventory non-decreasing before decay).

    Args:
        P_fus: fusion power [W]
        TBR:   tritium breeding ratio [-]
    Returns:
        net tritium atoms bred-minus-burned per second [s^-1] (decay applied separately)
    """
    return (TBR - 1.0) * tritium_burn_rate(P_fus)


@dataclass(frozen=True)
class MagnetDose:
    """Superconducting-magnet neutron dose diagnostics. Spec [T-20]."""

    dose_rate: float    # attenuated fast-neutron dose rate at the TF coil [n/m^2 per FPY]
    life_years: float   # full-power-years until D_MAG_LIMIT


def magnet_dose(gamma_n: float, machine: Machine) -> MagnetDose:
    """
    Attenuated fast-neutron dose at the toroidal-field coil. Spec [T-20].

    dose_rate = Gamma_n * exp(-t_blanket / lambda_att) * k_mag

    Args:
        gamma_n: neutron wall loading [MW/m^2]
        machine: reference-design parameter set (uses blanket standoff t_blanket)
    Returns:
        MagnetDose with per-FPY dose rate and years-to-limit.
    """
    atten = math.exp(-machine.t_blanket / LAMBDA_ATT_MAG_TOK)
    rate = gamma_n * atten * K_MAG_DOSE_TOK
    life = D_MAG_LIMIT_TOK / rate if rate > 0.0 else float("inf")
    return MagnetDose(dose_rate=rate, life_years=life)


def tritium_self_sufficient(TBR: float = TBR_TARGET_TOK) -> bool:
    """True iff the blanket breeds its own tritium (TBR >= 1). Spec [T-19] (A13)."""
    return TBR >= 1.0
