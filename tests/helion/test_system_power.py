"""System net power vs f_rep gate tests — Q_eng invariant, overhead explicit."""

from __future__ import annotations

import pytest

import config as cfg
from ui.helion_system_power import (
    HELION_OPERATING_F_REP_HZ,
    SYSTEM_POWER_DISCLAIMER,
    SystemOverhead,
    compute_system_power,
    default_system_overhead,
)
from physics.helion.params import SinglePulseParams

_N = 80


def test_operating_point_is_one_hz():
    assert HELION_OPERATING_F_REP_HZ == pytest.approx(1.0)


def test_disclaimer_labels_overhead_as_engineering_estimate():
    text = SYSTEM_POWER_DISCLAIMER.lower()
    assert "engineering estimate" in text
    assert "does not vary with f_rep" in text or "invariant" in text
    assert "not asserted" in text or "not modeled physics" in text


def test_q_eng_invariant_across_f_rep_sweep():
    base = SinglePulseParams(n_points=_N)
    overhead = default_system_overhead()
    result = compute_system_power(base, overhead, n_points=25)
    q_set = {p.Q_eng for p in result.points}
    assert len(q_set) == 1
    assert result.q_eng == pytest.approx(next(iter(q_set)), rel=1e-12)


def test_p_gross_scales_linearly_with_f_rep():
    base = SinglePulseParams(n_points=_N)
    overhead = SystemOverhead(0.0, 0.0, 0.0)
    result = compute_system_power(base, overhead, n_points=20)
    ratios = []
    for i in range(1, len(result.points)):
        f_ratio = result.points[i].f_rep_hz / result.points[0].f_rep_hz
        p_ratio = result.points[i].P_gross_W / result.points[0].P_gross_W
        ratios.append(p_ratio / f_ratio)
    for r in ratios:
        assert r == pytest.approx(1.0, rel=1e-9)


def test_p_net_equals_gross_minus_fixed_overhead():
    base = SinglePulseParams(n_points=_N)
    overhead = default_system_overhead()
    result = compute_system_power(base, overhead, n_points=15)
    for pt in result.points:
        expected = pt.P_gross_W - overhead.total_W
        assert pt.P_net_W == pytest.approx(expected, rel=1e-12)


def test_f_rep_breakeven_from_energy_balance():
    base = SinglePulseParams(n_points=_N)
    overhead = default_system_overhead()
    result = compute_system_power(base, overhead, n_points=10)
    assert result.f_rep_breakeven_hz is not None
    assert result.f_rep_breakeven_hz == pytest.approx(
        overhead.total_W / result.E_recovered_J, rel=1e-9,
    )


def test_default_overhead_from_config():
    oh = default_system_overhead()
    assert oh.magnet_recharge_MW == pytest.approx(cfg.HELION_SYS_OVERHEAD_MAGNET_MW)
    assert oh.total_MW == pytest.approx(
        cfg.HELION_SYS_OVERHEAD_MAGNET_MW
        + cfg.HELION_SYS_OVERHEAD_CONTROLS_MW
        + cfg.HELION_SYS_OVERHEAD_GRID_MW,
    )


def test_zero_overhead_gives_positive_net_at_one_hz():
    base = SinglePulseParams(n_points=_N)
    result = compute_system_power(
        base, SystemOverhead(0.0, 0.0, 0.0), n_points=30,
    )
    pt_1hz = min(result.points, key=lambda p: abs(p.f_rep_hz - 1.0))
    if result.E_recovered_J > 0.0:
        assert pt_1hz.P_net_W > 0.0
