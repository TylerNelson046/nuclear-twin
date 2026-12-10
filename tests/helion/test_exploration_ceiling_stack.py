"""Exploration ceiling-stack preset — reports stacked-ceiling Q_eng; targets nothing."""

from __future__ import annotations

import pytest

import config as cfg
from ui.helion_modes import EXPERIMENTAL, effective_constants
from physics.helion.presets import HELION_EXPLORATION_PRESETS
from physics.helion.multi_pulse import run_n_pulses
from sim_runner import build_initial_state_vector, build_pulse_schedule, cycle_budget_for, run_mode_a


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


def test_ceiling_stack_mode_b_matches_single_pulse_minus_ti_te():
    """ti_te_ratio has no parameter path into Mode B (run_n_pulses never forwards it) —
    documented gap, not silently patched. Q_eng still matches single-pulse closely,
    confirming ti_te_ratio is a near-no-op on Q_eng (E_fus_charged_coupled == 0)."""
    preset = HELION_EXPLORATION_PRESETS["ceiling_stack"]
    consts = effective_constants(EXPERIMENTAL, preset.constant_overrides)
    schedule = build_pulse_schedule(preset.params)
    y0 = build_initial_state_vector(preset.params, r_w=consts["r_w"], T_preheat_keV=consts["T_preheat"])
    multi = run_n_pulses(
        10, cfg.HELION_F_REP_NOMINAL, y0, schedule, n_points=200,
        E_cap=consts["E_cap"], eta_DEC=preset.lever_overrides["eta_recover"],
    )
    assert multi.mean_Q_eng == pytest.approx(0.0382, rel=0.05)
    assert multi.mean_Q_eng < 1.0
