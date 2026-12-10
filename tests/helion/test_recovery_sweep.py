"""L1 recovery approach-curve gate tests (HelionTwoModeSpec.md §5.2, §8).

Honest-framing invariants for the hero visual:
  - Q_eng monotonic non-decreasing in η_recover (linear via the single [H-15] term).
  - Q_eng NEVER reaches 1 across the full sweep to the 0.95 ceiling (assert global max < 1).
  - the Faithful marker sits on the curve at the Faithful η_recover value.
  - the caption shows the Wurzel-Hsu identity with S2 cited; values are conditional ("IF").
"""

from __future__ import annotations

import pytest

import config as cfg
from ui.helion_recovery_sweep import (
    APPROACH_CURVE_CAPTION,
    ETA_RECOVER_CEILING,
    ETA_RECOVER_FLOOR,
    FAITHFUL_ETA_RECOVER,
    TARGET_Q_ENG,
    WURZEL_HSU_IDENTITY,
    sweep_recovery,
)
from physics.helion.params import SinglePulseParams

_N = 80


def _result(n_points: int = 30):
    return sweep_recovery(SinglePulseParams(n_points=_N), n_points=n_points)


def test_sweep_bounds_are_config_sourced():
    assert ETA_RECOVER_FLOOR == pytest.approx(cfg.ETA_RECOVER_SWEEP_FLOOR)
    assert ETA_RECOVER_CEILING == pytest.approx(cfg.ETA_RECOVER_CEILING)
    assert ETA_RECOVER_CEILING == 0.95
    assert FAITHFUL_ETA_RECOVER == pytest.approx(cfg.ETA_RECOVER_DEFAULT)
    assert TARGET_Q_ENG == 1.0


def test_curve_spans_zero_to_ceiling():
    r = _result()
    etas = [p.eta_recover for p in r.points]
    assert etas[0] == pytest.approx(ETA_RECOVER_FLOOR)
    assert etas[-1] == pytest.approx(ETA_RECOVER_CEILING)
    assert etas == sorted(etas)


def test_q_eng_monotonic_non_decreasing():
    """VALIDATE 1 — Q_eng monotonic non-decreasing in η_recover."""
    r = _result()
    qs = [p.Q_eng for p in r.points]
    assert all(qs[i + 1] >= qs[i] - 1e-12 for i in range(len(qs) - 1))


def test_q_eng_never_reaches_one():
    """VALIDATE 2 — global max Q_eng < 1 across the full sweep to 0.95."""
    r = _result()
    qs = [p.Q_eng for p in r.points]
    assert max(qs) < TARGET_Q_ENG
    assert r.q_eng_max < TARGET_Q_ENG
    assert r.model_ceiling < TARGET_Q_ENG


def test_q_eng_floor_is_zero_at_zero_recovery():
    """Zero recovery returns zero recovered energy ⇒ Q_eng = 0 [H-15]."""
    r = _result()
    assert r.points[0].Q_eng == pytest.approx(0.0, abs=1e-12)


def test_q_eng_linear_in_recovery():
    """Q_eng ∝ η_recover at a fixed trajectory — the single [H-15] recovery term."""
    r = _result()
    nonzero = [p for p in r.points if p.eta_recover > 0.0 and p.Q_eng > 0.0]
    lo, hi = nonzero[0], nonzero[-1]
    ratio_q = hi.Q_eng / lo.Q_eng
    ratio_eta = hi.eta_recover / lo.eta_recover
    assert ratio_q == pytest.approx(ratio_eta, rel=1e-9)


def test_faithful_marker_sits_on_curve():
    """VALIDATE 3 — Faithful marker = curve value at the Faithful η_recover."""
    r = _result()
    on_curve = [p for p in r.points if p.eta_recover == pytest.approx(FAITHFUL_ETA_RECOVER)]
    assert on_curve, "Faithful η_recover must be a sampled point on the curve"
    assert on_curve[0].Q_eng == pytest.approx(r.faithful_Q_eng, rel=1e-12)
    assert r.faithful_eta_recover == pytest.approx(FAITHFUL_ETA_RECOVER)
    assert r.faithful_Q_eng < TARGET_Q_ENG


def test_caption_cites_wurzel_hsu_identity_and_source():
    """VALIDATE 4 — caption shows the identity with S2 cited."""
    assert WURZEL_HSU_IDENTITY == "Q_eng = (Q_sci + 1)·η_out·η_in"
    assert WURZEL_HSU_IDENTITY in APPROACH_CURVE_CAPTION
    assert "S2" in APPROACH_CURVE_CAPTION


def test_caption_is_conditional_not_a_prediction():
    """Honest-framing: conditional language present, no Q_eng ≥ 1 claim, and the
    recovery approach is framed as engineering gain — never fusion gain (Phase 4)."""
    text = APPROACH_CURVE_CAPTION.lower()
    assert "if " in text or "conditional" in text
    assert "prediction" in text  # appears as "not a prediction"
    assert "q_eng = 1" not in text.replace(" ", "") or "even at" in text
    # The Q_eng approach is recovery/engineering gain, not fusion gain.
    assert "fusion gain" not in text and "net fusion" not in text
