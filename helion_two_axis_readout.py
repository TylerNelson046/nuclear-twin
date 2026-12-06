"""Two-axis Q_sci / Q_eng readout helpers — HelionTwoModeSpec.md §3.9, FaithfulHelionSpec §3.9.

Pure orchestration (no Streamlit). Builds the Exploration three-number readout and the
η_circuit threshold locator from an existing [H-15] ``CycleEnergyBudget`` — no forked
physics, no duplicated recovery formula.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import config as cfg
from physics.helion.gain import (
    CycleEnergyBudget,
    compute_cold_recovery_diagnostic,
    compute_cycle_energy_budget,
)

ETA_CIRCUIT_DISCLAIMER: str = (
    "Proprietary/measured. Ceiling 0.95 = Helion's demonstrated subscale round-trip "
    "recovery (>95%, 1M pulses, IGBT). DOCUMENTED, S-tag S10."
)

TWO_AXIS_THRESHOLD_CAPTION: str = (
    "Net electrical gain depends on this circuit-efficiency threshold — not on the "
    "contested plasma physics. Even granting T_i/T_e in full, fusion gain (Q_sci) stays "
    "negligible; the ballgame is circuit round-trip efficiency."
)

Q_SCI_FUSION_AXIS_NOTE: str = (
    "Fusion gain (Q_sci) — axis 1. Stays ≪ 1 regardless of Exploration levers; "
    "unchanged by η_circuit."
)

Q_ENG_ENGINEERING_NOTE: str = (
    "Wall-plug engineering gain (Q_eng) — axis 2. Any Q_eng > 1 is an ENGINEERING "
    "claim (circuit recovery), not a fusion-physics claim."
)

Q_ENG_COLD_NOTE: str = (
    "Q_eng_cold — what an empty pulse returns (η_circuit·E_vacuum_field / E_cap only)."
)

FUSION_DELTA_NOTE: str = (
    "Fusion-specific contribution above the cold inductive baseline "
    "(E_recovered_plasma_path − E_recovered_cold)."
)


@dataclass(frozen=True)
class TwoAxisGainReadout:
    """Three-number Exploration readout — always shown together [H-15]."""

    Q_sci: float
    Q_eng: float
    Q_eng_cold: float
    fusion_recovery_delta: float       # [J]
    fusion_recovery_delta_q: float     # ΔQ_eng above cold baseline [—]
    eta_circuit_threshold: float | None
    threshold_within_ceiling: bool
    threshold_already_met: bool
    eta_circuit_current: float
    target_q_eng: float = 1.0


def eta_circuit_for_q_eng(
    budget: CycleEnergyBudget,
    *,
    target: float = 1.0,
) -> float | None:
    """Solve η_circuit where Q_eng = *target* with η_recover and trajectory held fixed.

    [H-15]: Q_eng = (η_rec·(W_exp + E_fus_ch) + η_circ·E_vac) / E_cap = target.
    """
    E_vac = float(budget.partition.E_vacuum_field)
    E_cap = float(budget.E_cap)
    if E_vac <= 0.0 or E_cap <= 0.0:
        return None
    plasma_rec = float(budget.eta_recover) * (
        float(budget.stages.W_exp) + float(budget.stages.E_fus_charged_coupled)
    )
    return (target * E_cap - plasma_rec) / E_vac


def build_two_axis_readout(budget: CycleEnergyBudget) -> TwoAxisGainReadout:
    """Derive the co-displayed Q_sci / Q_eng / cold-baseline strip from one budget."""
    cold = compute_cold_recovery_diagnostic(budget, eta_circuit=budget.eta_circuit)
    E_cap = float(budget.E_cap)
    delta_q = (
        cold.fusion_recovery_delta / E_cap if E_cap > 0.0 else float("nan")
    )
    eta_star = eta_circuit_for_q_eng(budget, target=1.0)
    within = (
        eta_star is not None
        and 0.0 < eta_star <= float(cfg.ETA_CIRCUIT_MAX)
    )
    already = eta_star is not None and eta_star <= 0.0
    return TwoAxisGainReadout(
        Q_sci=float(budget.Q_sci),
        Q_eng=float(budget.Q_eng),
        Q_eng_cold=float(cold.Q_eng_cold),
        fusion_recovery_delta=float(cold.fusion_recovery_delta),
        fusion_recovery_delta_q=float(delta_q),
        eta_circuit_threshold=eta_star,
        threshold_within_ceiling=within,
        threshold_already_met=already,
        eta_circuit_current=float(budget.eta_circuit),
    )


def cycle_budget_at_levers(
    result,
    baseline: dict[str, float],
    *,
    eta_recover: float | None = None,
    eta_circuit: float = 0.0,
) -> CycleEnergyBudget:
    """Post-hoc [H-15] budget on a finished trajectory (Exploration lever cards).

    Same seam as ``sim_runner.cycle_budget_for``, with explicit η_recover / η_circuit for
    cached trajectories that were integrated without those levers on the result bundle.
    """
    if eta_recover is not None and float(eta_recover) == float(cfg.ETA_RECOVER_DEFAULT):
        eta_recover = None
    return compute_cycle_energy_budget(
        result,
        result.schedule,
        r_w=baseline["r_w"],
        y0=result.y0,
        E_cap=baseline["E_cap"],
        eta_DEC=baseline["eta_DEC"],
        eta_recover=eta_recover,
        eta_circuit=float(eta_circuit),
    )


def _fmt_q(v: float, places: int = 4) -> str:
    if not math.isfinite(v):
        return "—"
    return f"{v:.{places}f}"
