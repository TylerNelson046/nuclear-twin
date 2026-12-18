"""Exploration ceiling-stack preset — reports stacked-ceiling Q_eng; targets nothing."""

from __future__ import annotations

import pytest

from solvers.helion_modes import EXPERIMENTAL
from physics.helion.presets import HELION_EXPLORATION_PRESETS
from sim_runner import cycle_budget_for, run_mode_a


def test_ceiling_stack_single_pulse_reports_actual_q_eng():
    preset = HELION_EXPLORATION_PRESETS["ceiling_stack"]
    result = run_mode_a(
        preset.params, profile=EXPERIMENTAL,
        constant_overrides=preset.constant_overrides,
        lever_overrides=preset.lever_overrides,
    )
    budget = cycle_budget_for(result)
    assert budget.Q_eng == pytest.approx(0.0383, rel=0.05)
    assert budget.eta_circuit == 0.0     # plasma-levers-only: the η_circuit = 0 control
    assert budget.Q_eng < 1.0            # invariant C control (η_circuit = 0)
    assert budget.Q_sci < 1.0            # invariant A (HARD): plasma gain negligible


