"""Cadence sensitivity sweep — τ_pulse/τ_ei vs fusion yield and Q_eng.

Pure orchestration over the single Polaris engine (no physics math, no Streamlit).
Sweeps compression hold ``t_hold`` (burn-window duration) while holding the other
four §2b sliders fixed, and records time-integrated fusion energy and [H-15] Q_eng
against the derived §2c diagnostic τ_pulse/τ_ei.

Honesty invariants (Experimental-mode gate):
  1. Evaluator == Polaris engine. Each point is ``run_mode_a(profile=POLARIS)``
     when ``t_hold`` lies in the Polaris envelope; beyond that envelope the sweep
     uses ``profile=EXPERIMENTAL`` with explicit ``constant_overrides`` set to the
     locked Polaris §2d values so per-pulse physics stays bit-identical.
  2. Crossover at τ_pulse/τ_ei = 1 is always annotated — the R7c (Slough / Helion
     FAQ cadence defense) ⟷ R7a (Lackner equipartition erosion) boundary. When the
     sweep bracket crosses 1, the interpolated point is returned; otherwise the
     boundary line still marks the structural crossover.
  3. Disclaimer is first-class — this explores Helion's claimed mechanism; it does
     not prove net power.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

import config as cfg
from ui.helion_modes import EXPERIMENTAL, POLARIS
from physics.helion.params import SinglePulseParams
from sim_runner import cycle_budget_for, run_mode_a

# R7c ⟷ R7a boundary — pulse outruns equipartition iff τ_pulse/τ_ei < 1 (§2c).
CROSSOVER_RATIO: float = 1.0

CADENCE_SWEEP_DISCLAIMER: str = (
    "Experimental sensitivity analysis only — explores Helion's published cadence "
    "defense (the burn finishes before classical e–i equipartition erodes T_i/T_e; "
    "Helion Polaris FAQ / Sci-Am 2026) versus the Lackner et al. (R7a) critique. "
    "Per-pulse physics is identical to the Polaris engine (locked §2d constants). "
    "This does not prove net power."
)

# Polaris §2d constants forced on every sweep point (engine identity with Mode 1).
_POLARIS_CONSTANT_OVERRIDES: dict[str, float] = {
    k: float(POLARIS.locked_constants[k])
    for k in ("r_w", "E_cap", "eta_DEC")
}

# ODE integration points per sweep sample — modest for responsiveness.
_CADENCE_ODE_N_POINTS: int = 80
# t_hold samples across the sweep.
_CADENCE_N_POINTS: int = 25
# Upper t_hold [s] before long holds destabilize the 0D burn (empirical cap).
_T_HOLD_SWEEP_HI_CAP: float = 3.0e-4


@dataclass(frozen=True)
class CadenceSweepPoint:
    """One cadence-sweep sample."""

    t_hold_s: float
    tau_pulse_s: float
    tau_ei_s: float
    ratio_pulse_over_ei: float
    ratio_survives: bool
    E_fus_J: float
    Q_eng: float


@dataclass(frozen=True)
class CadenceSweepResult:
    """Full sweep plus optional interpolated crossover at τ_pulse/τ_ei = 1."""

    points: tuple[CadenceSweepPoint, ...]
    crossover_ratio: float
    crossover: CadenceSweepPoint | None
    disclaimer: str = CADENCE_SWEEP_DISCLAIMER


def _run_cadence_point(
    base_params: SinglePulseParams,
    t_hold: float,
    *,
    n_points: int,
) -> CadenceSweepPoint | None:
    """Evaluate one ``t_hold`` via the Polaris-identical engine path.

    Returns ``None`` when the ODE fails (long holds that exhaust fuel, etc.).
    """
    params = base_params.model_copy(update={"compression_hold": t_hold, "n_points": n_points})
    try:
        if POLARIS.sliders["compression_hold"].in_range(t_hold):
            result = run_mode_a(params, profile=POLARIS)
        else:
            result = run_mode_a(
                params,
                profile=EXPERIMENTAL,
                constant_overrides=_POLARIS_CONSTANT_OVERRIDES,
            )
    except Exception:
        return None
    if not result.success:
        return None
    ts = result.timescales
    if ts is None or not math.isfinite(ts.ratio_pulse_over_ei):
        return None
    budget = cycle_budget_for(result)
    E_fus = float(result.y[8, -1] - result.y[8, 0])
    return CadenceSweepPoint(
        t_hold_s=t_hold,
        tau_pulse_s=ts.tau_pulse,
        tau_ei_s=ts.tau_ei,
        ratio_pulse_over_ei=ts.ratio_pulse_over_ei,
        ratio_survives=ts.ratio_survives,
        E_fus_J=E_fus,
        Q_eng=float(budget.Q_eng),
    )


def _t_hold_grid(
    *,
    lo: float | None = None,
    hi: float | None = None,
    n_points: int,
) -> tuple[float, ...]:
    """Log-spaced ``t_hold`` samples from Polaris lo to capped experimental hi."""
    t_lo = float(lo if lo is not None else cfg.HELION_POLARIS_T_HOLD_LO)
    t_hi = float(hi if hi is not None else cfg.HELION_EXP_T_HOLD_HI)
    t_hi = min(t_hi, _T_HOLD_SWEEP_HI_CAP)
    if t_hi <= t_lo:
        t_hi = t_lo * 10.0
    xs = np.logspace(math.log10(t_lo), math.log10(t_hi), n_points)
    return tuple(float(x) for x in xs)


def interpolate_crossover(
    points: tuple[CadenceSweepPoint, ...],
    *,
    target: float = CROSSOVER_RATIO,
) -> CadenceSweepPoint | None:
    """Linear interpolation of the first bracket where ratio crosses ``target``.

    Returns ``None`` if no adjacent pair straddles ``target``.
    """
    if len(points) < 2:
        return None
    ordered = sorted(points, key=lambda p: p.ratio_pulse_over_ei)
    for left, right in zip(ordered, ordered[1:]):
        r0, r1 = left.ratio_pulse_over_ei, right.ratio_pulse_over_ei
        if r0 == r1:
            continue
        if (r0 - target) * (r1 - target) > 0.0:
            continue
        # Fraction along ratio axis toward target.
        frac = (target - r0) / (r1 - r0)

        def _lerp(a: float, b: float) -> float:
            return a + frac * (b - a)

        return CadenceSweepPoint(
            t_hold_s=_lerp(left.t_hold_s, right.t_hold_s),
            tau_pulse_s=_lerp(left.tau_pulse_s, right.tau_pulse_s),
            tau_ei_s=_lerp(left.tau_ei_s, right.tau_ei_s),
            ratio_pulse_over_ei=target,
            ratio_survives=target < CROSSOVER_RATIO,
            E_fus_J=_lerp(left.E_fus_J, right.E_fus_J),
            Q_eng=_lerp(left.Q_eng, right.Q_eng),
        )
    return None


def sweep_cadence(
    base_params: SinglePulseParams,
    *,
    n_points: int = _CADENCE_N_POINTS,
    t_hold_lo: float | None = None,
    t_hold_hi: float | None = None,
) -> CadenceSweepResult:
    """Sweep ``t_hold`` and collect fusion yield / Q_eng vs τ_pulse/τ_ei."""
    samples: list[CadenceSweepPoint] = []
    for t_hold in _t_hold_grid(lo=t_hold_lo, hi=t_hold_hi, n_points=n_points):
        pt = _run_cadence_point(
            base_params, t_hold, n_points=_CADENCE_ODE_N_POINTS,
        )
        if pt is not None:
            samples.append(pt)
    crossover = interpolate_crossover(tuple(samples))
    return CadenceSweepResult(
        points=tuple(samples),
        crossover_ratio=CROSSOVER_RATIO,
        crossover=crossover,
    )
