"""L1 recovery sweep — Q_eng vs recovery fraction η_recover (the "approach curve") [H-15].

The headline visual of HelionTwoModeSpec.md §5.2. Pure orchestration (no physics math,
no Streamlit). At a fixed plasma trajectory (the Faithful Polaris §2d baseline), sweeps the
L1 recovery dial η_recover over [ETA_RECOVER_SWEEP_FLOOR, ETA_RECOVER_CEILING] = [0, 0.95]
and reads Q_eng off the existing [H-15] energy-budget path at each point.

η_recover feeds the SINGLE [H-15] recovery term (HelionTwoModeSpec.md §4.2 #2):
    E_recovered = η_recover · (W_exp + E_fus_charged_coupled)
W_exp, E_fus_charged_coupled, and E_cap are properties of the fixed trajectory, so Q_eng is
linear (hence monotonic non-decreasing) in η_recover. Nothing here re-derives that formula —
every point calls ``compute_cycle_energy_budget``, the same engine seam Faithful Mode uses.

Honesty invariants (HelionTwoModeSpec.md §5.2, §8 gate):
  1. Trajectory fixed — one ``run_mode_a`` at the Polaris §2d baseline; η_recover affects
     only the [H-15] recovery budget, never the ODE RHS. This is a compression-recovery
     efficiency story, not a fusion-gain story.
  2. Q_eng < 1 everywhere — the target line Q_eng = 1 is shown (annotated "not reached"),
     never asserted. Across the full sweep to the 0.95 ceiling Q_eng does NOT reach 1.
  3. Every value is conditional — each point means "IF recovery = η_recover", never a
     prediction about the real device (§7).

The displayed explanation uses the Wurzel-Hsu engineering-gain identity that Helion itself
cites (S2): Q_eng = (Q_sci + 1)·η_out·η_in. [H-15] is the COMPUTATION; the identity is the
EXPLANATION (HelionTwoModeSpec.md §3.4, §8 mapping note).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

import config as cfg
from .helion_gap import NET_POWER_Q_ENG
from ui.helion_modes import EXPERIMENTAL, POLARIS, effective_constants
from physics.helion.params import SinglePulseParams
from physics.helion.gain import compute_cycle_energy_budget
from sim_runner import run_mode_a

# Target net-gain line — shown, never asserted (§5.2).
TARGET_Q_ENG: float = NET_POWER_Q_ENG
# L1 sweep bounds — Helion-sourced recovery band [H-15] (S1, S2, S3).
ETA_RECOVER_FLOOR: float = float(cfg.ETA_RECOVER_SWEEP_FLOOR)
ETA_RECOVER_CEILING: float = float(cfg.ETA_RECOVER_CEILING)
# Faithful operating point — the locked device recovery fraction (== η_DEC) [H-15] (S1).
FAITHFUL_ETA_RECOVER: float = float(cfg.ETA_RECOVER_DEFAULT)

# Wurzel-Hsu identity (S2) — the displayed EXPLANATION; [H-15] is the computation.
WURZEL_HSU_IDENTITY: str = "Q_eng = (Q_sci + 1)·η_out·η_in"
APPROACH_CURVE_CAPTION: str = (
    f"{WURZEL_HSU_IDENTITY} (Wurzel-Hsu engineering gain, the relation Helion itself "
    "cites — S2). [H-15] is the computation behind each point; this identity is the "
    "explanation of why high recovery (η_out·η_in) lets net electricity approach Q_eng = 1 "
    "even at Q_sci < 1. Every value is conditional: it holds IF recovery = the swept "
    "η_recover — not a prediction about the real device (§7)."
)
APPROACH_CURVE_DISCLAIMER: str = (
    "Approach curve — Q_eng vs recovery fraction η_recover at a fixed plasma trajectory "
    "(HelionTwoModeSpec.md §5.2). This is a compression-recovery efficiency story: η_recover "
    "is the L1 recovery dial [H-15] (S1, S3), swept to Helion's own stated 95% threshold. "
    "The Q_eng = 1 line is the target, shown but never reached in this 0D model."
)

_RECOVER_SWEEP_N_POINTS: int = 50
_RECOVER_ODE_N_POINTS: int = 80


@dataclass(frozen=True)
class RecoverySweepPoint:
    """One η_recover sample on the L1 approach curve [H-15]."""

    eta_recover: float
    Q_eng: float


@dataclass(frozen=True)
class RecoverySweepResult:
    """Q_eng-vs-η_recover approach curve with the Faithful anchor and model ceiling.

    ``model_ceiling`` is the top of the reachable curve (Q_eng at the η_recover ceiling);
    everything above it is "outside 0D scope". ``q_eng_max`` is the global maximum over the
    sweep — asserted < TARGET_Q_ENG by the §8 honest-framing gate.
    """

    points: tuple[RecoverySweepPoint, ...]
    faithful_eta_recover: float
    faithful_Q_eng: float
    q_eng_max: float
    model_ceiling: float
    target_Q_eng: float = TARGET_Q_ENG
    eta_recover_floor: float = ETA_RECOVER_FLOOR
    eta_recover_ceiling: float = ETA_RECOVER_CEILING
    identity: str = WURZEL_HSU_IDENTITY
    caption: str = APPROACH_CURVE_CAPTION
    disclaimer: str = APPROACH_CURVE_DISCLAIMER


def _eta_grid(*, n_points: int) -> tuple[float, ...]:
    """η_recover sweep grid 0 → ceiling (§5.2), with the Faithful point included."""
    grid = np.linspace(ETA_RECOVER_FLOOR, ETA_RECOVER_CEILING, n_points)
    # Ensure the Faithful operating point lands exactly on the curve (consistency check).
    grid = np.unique(np.append(grid, FAITHFUL_ETA_RECOVER))
    return tuple(float(x) for x in grid)


def q_eng_at_recovery(
    result,
    *,
    eta_recover: float,
    baseline: dict[str, float],
    eta_circuit: float = 0.0,
) -> float:
    """[H-15] Q_eng at one η_recover on a finished trajectory (E_cap / r_w held at baseline).

    Calls the same ``compute_cycle_energy_budget`` seam the engine uses everywhere; the L1
    dial overrides the device recovery factor as the SINGLE [H-15] recovery term (no
    η_DEC·η_recover stack — HelionTwoModeSpec.md §4.2 #2). ``eta_circuit`` credits the
    resonant vacuum-field round-trip (axis 2); defaults to 0.0 (Faithful control).

    Args:
        result:      finished single-pulse trajectory (.t, .y, .schedule, .y0).
        eta_recover: L1 recovery fraction in [0, 0.95] [—] (S1, S2, S3).
        baseline:    resolved §2d constants {r_w, E_cap, eta_DEC, ...}.
        eta_circuit: resonant circuit round-trip fraction of E_vacuum_field [—] (S10).
    Returns:
        Q_eng [—] at this recovery fraction.
    """
    budget = compute_cycle_energy_budget(
        result,
        result.schedule,
        r_w=baseline["r_w"],
        y0=result.y0,
        E_cap=baseline["E_cap"],
        eta_DEC=baseline["eta_DEC"],
        eta_recover=eta_recover,
        eta_circuit=float(eta_circuit),
    )
    return float(budget.Q_eng)


def sweep_recovery(
    base_params: SinglePulseParams,
    *,
    n_points: int = _RECOVER_SWEEP_N_POINTS,
    n_ode_points: int = _RECOVER_ODE_N_POINTS,
) -> RecoverySweepResult:
    """Sweep L1 η_recover 0 → 0.95 and collect Q_eng at a fixed Faithful trajectory [H-15].

    One trajectory is integrated at the Polaris §2d baseline; the recovery dial is then
    swept post-hoc through the [H-15] budget, so the curve isolates the L1 effect with no
    change to the plasma physics. The Faithful operating point (η_recover = ETA_RECOVER_
    DEFAULT) lies on the returned curve by construction.

    Args:
        base_params:  §2b core sliders defining the plasma trajectory.
        n_points:     η_recover grid resolution.
        n_ode_points: ODE output points for the single fixed trajectory.
    Returns:
        RecoverySweepResult with the approach curve, Faithful anchor, and model ceiling.
    """
    baseline = effective_constants(POLARIS)
    params = base_params.model_copy(update={"n_points": n_ode_points})
    result = run_mode_a(params, profile=EXPERIMENTAL, constant_overrides=baseline)

    points: list[RecoverySweepPoint] = []
    for eta in _eta_grid(n_points=n_points):
        q = q_eng_at_recovery(result, eta_recover=eta, baseline=baseline)
        points.append(RecoverySweepPoint(eta_recover=eta, Q_eng=q))

    faithful_q = q_eng_at_recovery(
        result, eta_recover=FAITHFUL_ETA_RECOVER, baseline=baseline,
    )
    q_eng_max = max(p.Q_eng for p in points)
    # Reachable ceiling = Q_eng at the η_recover cap (top of the curve); above it is
    # outside the 0D model's scope (§5.2 shaded band).
    model_ceiling = q_eng_at_recovery(
        result, eta_recover=ETA_RECOVER_CEILING, baseline=baseline,
    )
    return RecoverySweepResult(
        points=tuple(points),
        faithful_eta_recover=FAITHFUL_ETA_RECOVER,
        faithful_Q_eng=faithful_q,
        q_eng_max=q_eng_max,
        model_ceiling=model_ceiling,
    )
