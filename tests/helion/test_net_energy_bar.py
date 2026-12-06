"""Unit tests for ui/helion_net_energy_bar.py [H-15]."""

from __future__ import annotations

import math

from sim_runner import cycle_budget_for, dual_gain_for, run_mode_a
from ui.helion_net_energy_bar import build_net_energy_bar_data


def test_net_energy_bar_below_unity() -> None:
    result = run_mode_a()
    budget = cycle_budget_for(result)
    gain = dual_gain_for(result)
    data = build_net_energy_bar_data(budget, gain)
    assert data.q_eng < 1.0
    assert data.pct_recovered > 0.0
    assert data.pct_deficit > 0.0
    assert math.isclose(data.pct_recovered + data.pct_deficit, 100.0, rel_tol=0, abs_tol=0.05)
    assert data.sources
    assert data.sinks


def test_net_energy_bar_recovered_matches_q_eng() -> None:
    result = run_mode_a()
    budget = cycle_budget_for(result)
    gain = dual_gain_for(result)
    data = build_net_energy_bar_data(budget, gain)
    assert math.isclose(data.pct_recovered, data.q_eng * 100.0, rel_tol=1e-9)


def test_net_energy_bar_breakdown_sums_to_ecap() -> None:
    """Breakdown slices partition E_cap without double-counting unrecovered input."""
    result = run_mode_a()
    budget = cycle_budget_for(result)
    gain = dual_gain_for(result)
    data = build_net_energy_bar_data(budget, gain)
    total = sum(item.pct for item in data.sources) + sum(item.pct for item in data.sinks)
    assert math.isclose(total, 100.0, rel_tol=0, abs_tol=0.1)
    labels = [item.label for item in data.sinks]
    assert "Unrecovered input" not in labels


def _budget_with_eta_circuit(eta_circuit: float):
    """[H-15] budget with the §3.9 vacuum-field circuit recovery opened up."""
    from physics.helion.gain import compute_cycle_energy_budget, compute_dual_gain

    result = run_mode_a()
    c = result.constants
    budget = compute_cycle_energy_budget(
        result, result.schedule, r_w=c["r_w"], y0=result.y0,
        E_cap=c["E_cap"], eta_DEC=c["eta_DEC"], eta_circuit=eta_circuit,
    )
    return budget, compute_dual_gain(budget)


def test_net_energy_bar_credits_vacuum_field_recovery() -> None:
    """[H-15] §3.9 regression: with η_circuit>0 the recovered vacuum/coil field appears as
    a GREEN SOURCE and only its unrecovered remainder remains a sink — not a 100% loss."""
    budget, gain = _budget_with_eta_circuit(0.9)
    data = build_net_energy_bar_data(budget, gain)

    recov = {s.label: s.pct for s in data.sources}
    sink = {s.label: s.pct for s in data.sinks}
    assert recov.get("Vacuum / Coil Field Recovery", 0.0) > 50.0  # the big slice is credited
    # The remaining sink is only the unrecovered (1−η_circuit) share, far below the full field.
    assert 0.0 < sink.get("Vacuum / Coil Field (unrecovered)", 0.0) < 15.0
    # Headline tracks the physics budget (not the stale two-channel gain).
    assert math.isclose(data.q_eng, budget.Q_eng, rel_tol=1e-9)
    assert data.q_eng > 0.8  # was ~0.03 before the recovery channel was credited


def test_net_energy_bar_partition_holds_with_circuit_recovery() -> None:
    """Slices still sum to 100% of E_cap once the vacuum field is split source/sink."""
    budget, gain = _budget_with_eta_circuit(0.9)
    data = build_net_energy_bar_data(budget, gain)
    total = sum(item.pct for item in data.sources) + sum(item.pct for item in data.sinks)
    assert math.isclose(total, 100.0, rel_tol=0, abs_tol=0.1)
    # Green source total equals the recovered fraction (Q_eng) exactly.
    assert math.isclose(sum(s.pct for s in data.sources), data.pct_recovered, abs_tol=0.05)
