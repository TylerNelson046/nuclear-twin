"""L1 recovery honest-framing invariants (HelionTwoModeSpec.md §5.2, §8).

Phase F: the unmounted approach-curve sweep was deleted; the invariants now run
directly on the live [H-15] seam ``q_eng_at_recovery`` that the exhibit uses.
  - Q_eng monotonic non-decreasing and linear in η_recover (single [H-15] term).
  - Q_eng zero at zero recovery; NEVER reaches 1 up to the 0.95 ceiling.
"""

from __future__ import annotations

import numpy as np
import pytest

import config as cfg
from physics.helion.params import SinglePulseParams
from sim_runner import run_mode_a
from ui.helion_recovery_sweep import q_eng_at_recovery

_ETAS = np.linspace(0.0, cfg.ETA_RECOVER_CEILING, 20)


@pytest.fixture(scope="module")
def curve():
    result = run_mode_a(SinglePulseParams(n_points=80))
    base = dict(result.constants)
    return [q_eng_at_recovery(result, eta_recover=float(e), baseline=base) for e in _ETAS]


def test_ceiling_is_config_sourced():
    assert cfg.ETA_RECOVER_CEILING == 0.95


def test_q_eng_monotonic_non_decreasing(curve):
    assert all(curve[i + 1] >= curve[i] - 1e-12 for i in range(len(curve) - 1))


def test_q_eng_never_reaches_one(curve):
    assert max(curve) < 1.0


def test_q_eng_zero_at_zero_recovery(curve):
    """Zero recovery returns zero recovered energy ⇒ Q_eng = 0 [H-15]."""
    assert curve[0] == pytest.approx(0.0, abs=1e-12)


def test_q_eng_linear_in_recovery(curve):
    """Q_eng ∝ η_recover at a fixed trajectory — the single [H-15] recovery term."""
    lo, hi = 1, len(curve) - 1
    assert curve[hi] / curve[lo] == pytest.approx(_ETAS[hi] / _ETAS[lo], rel=1e-9)
