"""η_DEC sweep gate tests — Q_eng vs recovery lever, breakeven shown not asserted."""

from __future__ import annotations

import math

import pytest

import config as cfg
from ui.helion_eta_dec_sweep import (
    BREAKEVEN_Q_ENG,
    ETA_DEC_SWEEP_DISCLAIMER,
    ETA_DEC_THEORETICAL_MAX,
    HELION_CLAIMED_ETA_DEC,
    sweep_eta_dec,
)
from ui.helion_gap import gap_to_net_power
from ui.helion_modes import EXPERIMENTAL, POLARIS
from physics.helion.params import SinglePulseParams

_N = 80


def test_eta_dec_bounded_at_theoretical_max():
    assert ETA_DEC_THEORETICAL_MAX == pytest.approx(cfg.HELION_EXP_ETA_DEC_HI)
    assert ETA_DEC_THEORETICAL_MAX == 0.95


def test_polaris_locks_eta_dec_experimental_exposes_it():
    assert "eta_DEC" not in POLARIS.exposed_constants
    assert "eta_DEC" in EXPERIMENTAL.exposed_constants
    spec = EXPERIMENTAL.exposed_constants["eta_DEC"]
    assert spec.hi == pytest.approx(ETA_DEC_THEORETICAL_MAX)


def test_disclaimer_breakeven_not_asserted():
    text = ETA_DEC_SWEEP_DISCLAIMER.lower()
    assert "not claims" in text or "not asserted" in text or "shown for transparency" in text
    assert "η_dec" in text or "eta" in text
    assert "lever" in text


def test_sweep_produces_monotonic_q_eng():
    base = SinglePulseParams(n_points=_N)
    result = sweep_eta_dec(base, n_points=20)
    assert len(result.points) == 20
    etas = [p.eta_DEC for p in result.points]
    qs = [p.Q_eng for p in result.points]
    assert etas == sorted(etas)
    assert qs == sorted(qs)
    assert result.points[0].eta_DEC == pytest.approx(cfg.HELION_EXP_ETA_DEC_LO, rel=1e-9)
    assert result.points[-1].eta_DEC == pytest.approx(ETA_DEC_THEORETICAL_MAX, rel=1e-9)


def test_q_eng_scales_linearly_with_eta_dec():
    """Q_eng ∝ η_DEC at fixed trajectory — recovery lever identity."""
    base = SinglePulseParams(n_points=_N)
    result = sweep_eta_dec(base, n_points=10)
    lo, hi = result.points[0], result.points[-1]
    if lo.Q_eng > 0.0:
        ratio_q = hi.Q_eng / lo.Q_eng
        ratio_eta = hi.eta_DEC / lo.eta_DEC
        assert ratio_q == pytest.approx(ratio_eta, rel=1e-9)


def test_breakeven_requirement_matches_gap_readout():
    base = SinglePulseParams(n_points=_N)
    sweep = sweep_eta_dec(base, n_points=12)
    gap = gap_to_net_power(base, n_points=_N)
    assert sweep.q_eng_baseline == pytest.approx(gap.q_eng_baseline, rel=1e-9)
    assert sweep.eta_DEC_required == pytest.approx(gap.eta_dec.required, rel=1e-9)
    assert sweep.breakeven_within_ceiling == gap.eta_dec.within_range


def test_claimed_eta_is_polaris_locked_value():
    assert HELION_CLAIMED_ETA_DEC == pytest.approx(cfg.HELION_ETA_DEC)


def test_breakeven_line_constant():
    assert BREAKEVEN_Q_ENG == 1.0


def test_required_eta_finite_at_nominal():
    base = SinglePulseParams(n_points=_N)
    result = sweep_eta_dec(base, n_points=8)
    assert math.isfinite(result.eta_DEC_required)
    assert result.eta_DEC_required > HELION_CLAIMED_ETA_DEC
