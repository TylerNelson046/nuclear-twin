"""Cadence sensitivity sweep gate tests — τ_pulse/τ_ei crossover (R7a/R7c).

Gate (PASS/FAIL):
  (1) Crossover at τ_pulse/τ_ei = 1 is defined and annotatable.
  (2) Sweep evaluator matches run_mode_a(profile=POLARIS) at in-envelope t_hold.
  (3) E_fus and Q_eng vary monotonically with t_hold in the valid sweep band.
  (4) Disclaimer states exploratory Helion-mechanism framing, not net power.
"""

from __future__ import annotations

import math

import pytest

from ui.helion_cadence_sweep import (
    CROSSOVER_RATIO,
    CADENCE_SWEEP_DISCLAIMER,
    CadenceSweepPoint,
    interpolate_crossover,
    sweep_cadence,
    _run_cadence_point,
)
from ui.helion_modes import POLARIS
from physics.helion.params import SinglePulseParams
from sim_runner import cycle_budget_for, run_mode_a

_N = 80


def test_crossover_ratio_is_unity():
    """R7c ⟷ R7a boundary is τ_pulse/τ_ei = 1."""
    assert CROSSOVER_RATIO == 1.0


def test_disclaimer_denies_net_power_claim():
    text = CADENCE_SWEEP_DISCLAIMER.lower()
    assert "does not prove net power" in text
    assert "helion" in text
    assert "lackner" in text or "r7a" in text


def test_sweep_produces_physical_points():
    base = SinglePulseParams(n_points=_N)
    result = sweep_cadence(base, n_points=12)
    assert len(result.points) >= 8
    for pt in result.points:
        assert pt.tau_ei_s > 0.0 and math.isfinite(pt.tau_ei_s)
        assert pt.tau_pulse_s > 0.0
        assert math.isfinite(pt.ratio_pulse_over_ei)
        assert pt.ratio_survives == (pt.ratio_pulse_over_ei < 1.0)
        assert pt.E_fus_J >= 0.0
        assert math.isfinite(pt.Q_eng)


def test_sweep_evaluator_matches_polaris_engine():
    """In-envelope t_hold: cadence point == direct Polaris run (gate identity)."""
    base = SinglePulseParams(n_points=_N)
    t_hold = 4.0e-5
    via_sweep = _run_cadence_point(base, t_hold, n_points=_N)
    assert via_sweep is not None
    direct = run_mode_a(
        base.model_copy(update={"compression_hold": t_hold, "n_points": _N}),
        profile=POLARIS,
    )
    assert direct.success
    ts = direct.timescales
    budget = cycle_budget_for(direct)
    E_fus = float(direct.y[8, -1] - direct.y[8, 0])
    assert via_sweep.ratio_pulse_over_ei == pytest.approx(ts.ratio_pulse_over_ei, rel=1e-12)
    assert via_sweep.E_fus_J == pytest.approx(E_fus, rel=1e-12)
    assert via_sweep.Q_eng == pytest.approx(budget.Q_eng, rel=1e-12)


def test_e_fus_increases_with_t_hold_in_sweep():
    """Longer burn hold ⇒ more time-integrated fusion yield (nominal band)."""
    base = SinglePulseParams(n_points=_N)
    result = sweep_cadence(base, n_points=10, t_hold_hi=6.0e-5)
    ratios = [p.t_hold_s for p in result.points]
    e_fus = [p.E_fus_J for p in result.points]
    assert ratios == sorted(ratios)
    assert e_fus == sorted(e_fus)


def test_interpolate_crossover_finds_bracket():
    """Synthetic bracket straddling ratio = 1 returns interpolated crossover."""
    low = CadenceSweepPoint(
        t_hold_s=1e-5, tau_pulse_s=5e-5, tau_ei_s=1e-4,
        ratio_pulse_over_ei=0.5, ratio_survives=True,
        E_fus_J=1.0, Q_eng=0.03,
    )
    high = CadenceSweepPoint(
        t_hold_s=2e-4, tau_pulse_s=2.5e-4, tau_ei_s=1e-4,
        ratio_pulse_over_ei=2.5, ratio_survives=False,
        E_fus_J=5.0, Q_eng=0.04,
    )
    cross = interpolate_crossover((low, high))
    assert cross is not None
    assert cross.ratio_pulse_over_ei == pytest.approx(1.0)
    assert 1e-5 < cross.t_hold_s < 2e-4


def test_interpolate_crossover_none_when_not_bracketed():
    pts = (
        CadenceSweepPoint(
            t_hold_s=1e-5, tau_pulse_s=5e-5, tau_ei_s=1e-3,
            ratio_pulse_over_ei=0.05, ratio_survives=True,
            E_fus_J=1.0, Q_eng=0.03,
        ),
        CadenceSweepPoint(
            t_hold_s=4e-5, tau_pulse_s=9e-5, tau_ei_s=1e-3,
            ratio_pulse_over_ei=0.09, ratio_survives=True,
            E_fus_J=6.0, Q_eng=0.03,
        ),
    )
    assert interpolate_crossover(pts) is None
