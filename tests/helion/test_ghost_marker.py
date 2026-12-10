"""Ghost-marker sweep tests — honesty of the engine-derived crossing.

Two requirements, both about the marker being honest (it's where a quiet
assumption becomes a visible promise to the user):

  1. Marker == mode: a crossing at slider value X, fed into a real
     run_mode_a(profile=EXPERIMENTAL) at X, gives Q_eng ≈ target. If the sweep
     resolved constants or initial state any differently than the Experimental
     run, the marker would promise what the mode then breaks.
  2. "No crossing" is first-class → None, never clamped to the slider's max edge.

Physics reality (see helion_ghost docstring): with Experimental-DEFAULT constants
Q_eng tops out well below 1 on every core slider, so the net-power marker
(target = 1.0) is None at realistic points. The marker↔mode consistency is the
same property at any target, so requirement 1 is proven at a *reachable* target
(magnet_strength crosses ~0.15) and the real target=1.0 is proven to return None.
"""

from __future__ import annotations

import math

from ui.helion_ghost import (
    NET_POWER_Q_ENG,
    compute_ghost_marker,
    find_q_eng_crossing,
    ghost_q_eng,
)
from physics.helion.params import SinglePulseParams
from ui.helion_modes import EXPERIMENTAL
from sim_runner import cycle_budget_for, run_mode_a

_N = 120  # match the sweep's integration grid so independent runs reproduce it


# ---------------------------------------------------------------------------
# Root-finder logic (synthetic evaluators — fast, no engine)
# ---------------------------------------------------------------------------

def test_root_finder_finds_monotonic_crossing():
    # Q_eng = v / 10 crosses 1.0 at v = 10.
    x = find_q_eng_crossing(lambda v: v / 10.0, 0.0, 20.0, target=1.0)
    assert x is not None
    assert math.isclose(x, 10.0, rel_tol=1e-3)


def test_root_finder_no_crossing_returns_none_not_edge():
    # Always below target → None, NOT the hi edge (20.0).
    x = find_q_eng_crossing(lambda v: 0.1, 0.0, 20.0, target=1.0)
    assert x is None


def test_root_finder_already_above_returns_lo():
    x = find_q_eng_crossing(lambda v: 5.0, 0.0, 20.0, target=1.0)
    assert x == 0.0


def test_root_finder_nan_region_does_not_fabricate_crossing():
    # Below 5: small positive (<target). Above 5: NaN (failed runs). Must be None,
    # never a false crossing where the function went non-finite.
    def ev(v: float) -> float:
        return v / 100.0 if v <= 5.0 else float("nan")

    assert find_q_eng_crossing(ev, 0.0, 20.0, target=1.0) is None


# ---------------------------------------------------------------------------
# Requirement 1 — marker matches the mode (real engine, reachable target)
# ---------------------------------------------------------------------------

def test_marker_matches_experimental_run_at_reachable_target():
    base = SinglePulseParams()
    spec = EXPERIMENTAL.sliders["magnet_strength"]
    target = 0.15  # reachable: magnet sweep spans ~0.06 → ~0.22

    x = find_q_eng_crossing(
        lambda v: ghost_q_eng(base, "magnet_strength", v, n_points=_N),
        spec.lo, spec.hi, target=target,
    )
    assert x is not None, "expected a reachable crossing for the matching test"

    # Independent real Experimental run at the crossing — same story as the marker.
    params = base.model_copy(update={"magnet_strength": x, "n_points": _N})
    q_mode = cycle_budget_for(run_mode_a(params, profile=EXPERIMENTAL)).Q_eng
    assert math.isclose(q_mode, target, abs_tol=0.01), (
        f"marker promises Q_eng≈{target} at magnet={x:.3f} but mode gives {q_mode:.4f}"
    )


def test_sweep_evaluator_is_the_mode_path():
    """ghost_q_eng(X) is bit-identical to a real run_mode_a(EXPERIMENTAL) at X."""
    base = SinglePulseParams()
    x = 18.0
    via_sweep = ghost_q_eng(base, "magnet_strength", x, n_points=_N)
    params = base.model_copy(update={"magnet_strength": x, "n_points": _N})
    via_mode = cycle_budget_for(run_mode_a(params, profile=EXPERIMENTAL)).Q_eng
    assert via_sweep == via_mode


# ---------------------------------------------------------------------------
# Requirement 2 — net-power (target=1.0) is not reachable by a core slider alone
# ---------------------------------------------------------------------------

def test_net_power_marker_is_none_not_clamped():
    base = SinglePulseParams()
    marker = compute_ghost_marker(base, "magnet_strength", target=NET_POWER_Q_ENG, n_points=_N)
    assert marker is None  # honest "not reachable by this slider alone"
    # And explicitly NOT the slider's max edge.
    assert marker != EXPERIMENTAL.sliders["magnet_strength"].hi


def test_flat_lever_has_no_net_power_crossing():
    # pulse_speed is ~flat in Q_eng → certainly no net-power crossing.
    base = SinglePulseParams()
    assert compute_ghost_marker(base, "pulse_speed", target=NET_POWER_Q_ENG, n_points=_N) is None
