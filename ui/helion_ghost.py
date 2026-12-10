"""Ghost-marker engine sweep — engine-derived Q_eng crossing per core slider.

Pure orchestration over the single engine (no physics math, no Streamlit). For a
core slider, this sweeps it over the EXPERIMENTAL range using EXPERIMENTAL-DEFAULT
constants (the handoff state) while holding the other four sliders at their current
values, and finds the slider value where Q_eng first reaches the net-power target.

Two honesty invariants:
  1. Marker == mode. The sweep evaluator IS ``run_mode_a(profile=EXPERIMENTAL)`` +
     ``cycle_budget_for`` — the exact path a real Experimental switch takes. So a
     marker at value X means a real Experimental run at X gives Q_eng ≈ target; the
     marker never promises something the mode then breaks.
  2. "No crossing" is a first-class result → ``None``, NEVER clamped to the slider
     edge (which would falsely imply "just a bit further"). Same honesty class as
     the f_merge cap.

Physics note: with Experimental-DEFAULT constants Q_eng is dominated by the B_w²
electromagnetic-recovery term and tops out well below 1 across every core slider's
range, so the net-power marker (target = 1.0) is ``None`` at realistic operating
points. That null result is the gap the marker exists to surface — reaching net
power requires the unlocked §2d constants, not a core slider alone.
"""

from __future__ import annotations

import math
from collections.abc import Callable

from ui.helion_modes import EXPERIMENTAL
from physics.helion.params import SinglePulseParams
from sim_runner import cycle_budget_for, run_mode_a

# Net-power threshold for the headline marker. Q_eng = wall-plug engineering gain.
NET_POWER_Q_ENG: float = 1.0
# Sweep integration grid — modest for responsiveness; markers are cached by the UI.
_GHOST_N_POINTS: int = 120


def ghost_q_eng(
    base_params: SinglePulseParams,
    slider_key: str,
    value: float,
    *,
    n_points: int = _GHOST_N_POINTS,
) -> float:
    """Q_eng at one swept slider value via the EXACT Experimental mode path.

    Resolves constants and initial state identically to a real
    ``run_mode_a(profile=EXPERIMENTAL)`` so the marker cannot diverge from the
    mode. Engine failures at extreme params (e.g. full burn-up → n_e→0) return
    NaN rather than raising, so a sweep never crashes on a single bad point.
    """
    params = base_params.model_copy(update={slider_key: value, "n_points": n_points})
    try:
        result = run_mode_a(params, profile=EXPERIMENTAL)
        return float(cycle_budget_for(result).Q_eng)
    except Exception:
        return float("nan")


def find_q_eng_crossing(
    evaluator: Callable[[float], float],
    lo: float,
    hi: float,
    *,
    target: float = NET_POWER_Q_ENG,
    n_grid: int = 9,
    max_bisect: int = 40,
    x_rtol: float = 1e-3,
) -> float | None:
    """First up-crossing of ``target`` for ``evaluator`` over [lo, hi], or None.

    Coarse grid brackets the first interval where Q_eng rises through ``target``;
    bisection refines it. A non-finite Q_eng is treated as **below** target (a
    failed run is not net power), so a NaN region never fabricates a crossing.

    Returns:
        the slider value at the crossing; ``lo`` if already at/above target at the
        low edge; or ``None`` if the evaluator never reaches target across [lo, hi]
        (the honest "not reachable by this slider alone" — never clamped to ``hi``).
    """
    def g(x: float) -> float:
        q = evaluator(x)
        return (q - target) if math.isfinite(q) else float("-inf")

    xs = [lo + (hi - lo) * i / (n_grid - 1) for i in range(n_grid)]
    gs = [g(x) for x in xs]

    if gs[0] >= 0.0:
        return float(lo)  # already net-power at the low edge

    for i in range(n_grid - 1):
        if gs[i] < 0.0 <= gs[i + 1]:
            a, b = xs[i], xs[i + 1]
            for _ in range(max_bisect):
                m = 0.5 * (a + b)
                if abs(b - a) <= x_rtol * max(abs(m), 1.0):
                    return float(m)
                if g(m) >= 0.0:
                    b = m
                else:
                    a = m
            return float(0.5 * (a + b))

    return None  # never reaches target across the range


def compute_ghost_marker(
    base_params: SinglePulseParams,
    slider_key: str,
    *,
    target: float = NET_POWER_Q_ENG,
    n_points: int = _GHOST_N_POINTS,
) -> float | None:
    """Ghost crossing for one core slider, swept over its EXPERIMENTAL range."""
    spec = EXPERIMENTAL.sliders[slider_key]
    return find_q_eng_crossing(
        lambda v: ghost_q_eng(base_params, slider_key, v, n_points=n_points),
        spec.lo,
        spec.hi,
        target=target,
    )


def compute_ghost_markers(
    base_params: SinglePulseParams,
    *,
    target: float = NET_POWER_Q_ENG,
    n_points: int = _GHOST_N_POINTS,
) -> dict[str, float | None]:
    """Ghost crossings for all five core sliders (value or None per slider)."""
    return {
        key: compute_ghost_marker(base_params, key, target=target, n_points=n_points)
        for key in EXPERIMENTAL.sliders
    }
