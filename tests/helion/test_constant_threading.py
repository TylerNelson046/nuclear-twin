"""Directional seam test — the CONVERSE of the mode-profile gate.

The gate (test_mode_profiles) proves: constants equalized ⇒ identical physics.
This proves the other half: constants differ ⇒ physics differs IN THE CORRECT
DIRECTION. Sign/monotonicity, not mere sensitivity — a sign error must fail here,
not slip through as "Q_eng moved".

  - raising η_DEC  raises Q_eng        (recovery efficiency, numerator)
  - lowering E_cap raises Q_eng        (wall-plug denominator lever)
  - changing r_w   moves the trajectory (geometry enters [H-2]/[H-4], so y differs)

Without this seam, an Experimental run would validate leniently then silently
compute on the locked constants — a demo that looks like it works and doesn't.
"""

from __future__ import annotations

import math

import numpy as np

from solvers.helion_modes import EXPERIMENTAL, POLARIS, effective_constants
from physics.helion.params import SinglePulseParams
from sim_runner import cycle_budget_for, run_mode_a

# Nominal in-envelope point with a real burn/expansion so W_exp + E_fus > 0.
_PARAMS = SinglePulseParams(n_points=200)


def _q_eng(**overrides: float) -> float:
    result = run_mode_a(_PARAMS, profile=EXPERIMENTAL, constant_overrides=overrides)
    return cycle_budget_for(result).Q_eng


def test_raising_eta_dec_raises_q_eng():
    """∂Q_eng/∂η_DEC > 0 — numerator scales with recovery efficiency."""
    q_low = _q_eng(eta_DEC=0.60)
    q_high = _q_eng(eta_DEC=0.90)
    assert math.isfinite(q_low) and math.isfinite(q_high)
    assert q_high > q_low, f"η_DEC↑ must raise Q_eng: {q_low:.4g} → {q_high:.4g}"
    # Q_eng ∝ η_DEC at fixed trajectory (r_w, E_cap held) — ratio tracks 0.9/0.6.
    assert math.isclose(q_high / q_low, 0.90 / 0.60, rel_tol=1e-6)


def test_lowering_e_cap_raises_q_eng():
    """∂Q_eng/∂E_cap < 0 — the wall-plug denominator lever (named in Mode-2 narrative)."""
    q_big_cap = _q_eng(E_cap=8.0e6)
    q_small_cap = _q_eng(E_cap=2.0e6)
    assert math.isfinite(q_big_cap) and math.isfinite(q_small_cap)
    assert q_small_cap > q_big_cap, (
        f"E_cap↓ must raise Q_eng: {q_big_cap:.4g} (8 MJ) → {q_small_cap:.4g} (2 MJ)"
    )
    # Q_eng ∝ 1/E_cap at fixed trajectory — ratio tracks 8/2 = 4.
    assert math.isclose(q_small_cap / q_big_cap, 8.0 / 2.0, rel_tol=1e-6)


def test_changing_r_w_moves_trajectory():
    """r_w enters the ODE ([H-2]/[H-4]); different r_w ⇒ different state vector."""
    y_small = run_mode_a(_PARAMS, profile=EXPERIMENTAL, constant_overrides={"r_w": 0.40}).y
    y_large = run_mode_a(_PARAMS, profile=EXPERIMENTAL, constant_overrides={"r_w": 0.60}).y
    assert y_small.shape == y_large.shape
    assert not np.allclose(y_small, y_large), "r_w change must move the trajectory"


def test_polaris_run_uses_locked_constants():
    """Default Polaris run computes on the §2d locked values."""
    result = run_mode_a(_PARAMS)  # default profile = POLARIS
    assert result.constants == effective_constants(POLARIS)


def test_experimental_defaults_applied_without_overrides():
    """Experimental without overrides computes on the handoff-default constants."""
    result = run_mode_a(_PARAMS, profile=EXPERIMENTAL)
    assert result.constants == effective_constants(EXPERIMENTAL)
    # Distinct from Polaris — the seam is live, not a no-op.
    assert result.constants != effective_constants(POLARIS)
