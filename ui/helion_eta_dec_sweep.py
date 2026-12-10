"""η_DEC sensitivity sweep — Q_eng vs direct-conversion efficiency [H-15].

Pure orchestration (no physics math, no Streamlit). At a fixed plasma trajectory
(core §2b sliders + r_w), sweeps η_DEC over the Experimental engineering band
[η_lo, η_hi] with η_hi capped at the thermodynamic/direct-EM theoretical ceiling.

Honesty invariants (Experimental-mode gate):
  1. Trajectory fixed — one ``run_mode_a`` at Polaris §2d baseline constants;
     η_DEC and E_cap affect only the [H-15] recovery budget, never the ODE RHS.
  2. Breakeven shown, not asserted — horizontal Q_eng = 1 line plus the analytic
     η_DEC required for breakeven; never implies the device reaches it.
  3. Helion's claimed regime annotated at the locked Polaris η_DEC (proprietary
     fixed input, §2d/§7), not as a modeled achievement.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

import config as cfg
from .helion_gap import NET_POWER_Q_ENG, eta_dec_requirement
from ui.helion_modes import EXPERIMENTAL, POLARIS, effective_constants
from physics.helion.params import SinglePulseParams
from physics.helion.gain import compute_cycle_energy_budget
from sim_runner import cycle_budget_for, run_mode_a

BREAKEVEN_Q_ENG: float = NET_POWER_Q_ENG
ETA_DEC_THEORETICAL_MAX: float = float(cfg.HELION_EXP_ETA_DEC_HI)
HELION_CLAIMED_ETA_DEC: float = float(cfg.HELION_ETA_DEC)

ETA_DEC_SWEEP_DISCLAIMER: str = (
    "Experimental sensitivity analysis — Q_eng vs η_DEC at a fixed plasma trajectory. "
    "The breakeven line (Q_eng = 1) and the required η_DEC are structural requirements "
    "shown for transparency, not claims that breakeven is achieved. η_DEC is the "
    "direct-conversion recovery lever [H-15]; Helion's proprietary value is a fixed "
    "device input (§2d), not a modeled result."
)

_ETA_SWEEP_N_POINTS: int = 50
_ETA_ODE_N_POINTS: int = 80


@dataclass(frozen=True)
class EtaDecSweepPoint:
    """One η_DEC sample on the recovery lever curve."""

    eta_DEC: float
    Q_eng: float


@dataclass(frozen=True)
class EtaDecSweepResult:
    """Q_eng vs η_DEC sweep with breakeven requirement (shown, not asserted)."""

    points: tuple[EtaDecSweepPoint, ...]
    q_eng_baseline: float
    q_eng_at_claimed: float
    claimed_eta_DEC: float
    eta_DEC_required: float
    breakeven_within_ceiling: bool
    theoretical_max: float
    disclaimer: str = ETA_DEC_SWEEP_DISCLAIMER


def _eta_grid(*, n_points: int) -> tuple[float, ...]:
    lo = float(cfg.HELION_EXP_ETA_DEC_LO)
    hi = ETA_DEC_THEORETICAL_MAX
    return tuple(float(x) for x in np.linspace(lo, hi, n_points))


def q_eng_at_eta(result, *, eta_DEC: float, baseline: dict[str, float]) -> float:
    """[H-15] Q_eng at one η_DEC on a finished trajectory (E_cap held at baseline)."""
    budget = compute_cycle_energy_budget(
        result,
        result.schedule,
        r_w=baseline["r_w"],
        y0=result.y0,
        E_cap=baseline["E_cap"],
        eta_DEC=eta_DEC,
    )
    return float(budget.Q_eng)


def sweep_eta_dec(
    base_params: SinglePulseParams,
    *,
    n_points: int = _ETA_SWEEP_N_POINTS,
    n_ode_points: int = _ETA_ODE_N_POINTS,
) -> EtaDecSweepResult:
    """Sweep η_DEC and collect Q_eng at fixed plasma trajectory (Polaris baseline)."""
    baseline = effective_constants(POLARIS)
    params = base_params.model_copy(update={"n_points": n_ode_points})
    result = run_mode_a(params, profile=EXPERIMENTAL, constant_overrides=baseline)
    q_baseline = float(cycle_budget_for(result).Q_eng)
    req = eta_dec_requirement(q_baseline, baseline["eta_DEC"], ceiling=ETA_DEC_THEORETICAL_MAX)

    points: list[EtaDecSweepPoint] = []
    for eta in _eta_grid(n_points=n_points):
        q = q_eng_at_eta(result, eta_DEC=eta, baseline=baseline)
        points.append(EtaDecSweepPoint(eta_DEC=eta, Q_eng=q))

    q_claimed = q_eng_at_eta(result, eta_DEC=HELION_CLAIMED_ETA_DEC, baseline=baseline)
    return EtaDecSweepResult(
        points=tuple(points),
        q_eng_baseline=q_baseline,
        q_eng_at_claimed=q_claimed,
        claimed_eta_DEC=HELION_CLAIMED_ETA_DEC,
        eta_DEC_required=float(req.required),
        breakeven_within_ceiling=req.within_range,
        theoretical_max=ETA_DEC_THEORETICAL_MAX,
    )
