"""Step 9 gate tests — Mode B multi-pulse energy and cycle accounting.

FaithfulHelionSpec.md §9 Step 9 gate:
  N-pulse energy and capacitor-cycle accounting consistent with single-pulse
  (N × single-pulse energy within drift tolerance); capacitor cycle count
  surfaced as lifetime limiter [H-15].
"""

from __future__ import annotations

import numpy as np
import pytest

import config as cfg
from physics.helion.params import MultiPulseParams, SinglePulseParams
from physics.helion.presets import get_preset
from physics.helion.multi_pulse import (
    MultiPulseResult,
    check_step9_gate,
    run_n_pulses,
    run_single_pulse_metrics,
)
from physics.helion.single_pulse import PulseSchedule, initial_state
from sim_runner import build_initial_state_vector, build_pulse_schedule, run_mode_b


def _fast_schedule() -> PulseSchedule:
    return PulseSchedule(
        B_w_0=2.0,
        B_w_peak=8.0,
        B_w_final=2.0,
        t_compress=2.0e-4,
        t_hold=4.0e-5,
        t_expand=2.0e-4,
    )


def _fast_y0():
    return initial_state(
        B_w_0=2.0,
        r_s_0=0.12,
        elongation=2.0,
        v_merge=1.2e6,
        f_merge=0.9,
        fill_density=0.7,
    )


def test_single_pulse_metrics_finite() -> None:
    metrics, _ = run_single_pulse_metrics(_fast_y0(), _fast_schedule(), n_points=150)
    assert metrics.E_fus >= 0.0
    assert np.isfinite(metrics.Q_eng)
    assert metrics.E_cap == pytest.approx(cfg.HELION_E_CAP)


def test_n_pulses_energy_scales_linearly() -> None:
    """N × single-pulse E_fus ≈ multi-pulse total (within tolerance)."""
    y0 = _fast_y0()
    sched = _fast_schedule()
    n = 5
    f_rep = 2.0

    single, _ = run_single_pulse_metrics(y0, sched, n_points=150)
    multi = run_n_pulses(n, f_rep, y0, sched, n_points=150)

    expected = n * single.E_fus
    assert multi.E_fus_total == pytest.approx(expected, rel=1e-4)
    assert multi.E_recovered_total == pytest.approx(n * single.E_recovered, rel=1e-4)
    assert multi.W_in_total == pytest.approx(n * single.W_in, rel=1e-4)
    assert multi.N_neutrons_total == pytest.approx(n * single.N_neutrons, rel=1e-4)
    assert multi.N_tritium_total == pytest.approx(n * single.N_tritium, rel=1e-4)


def test_capacitor_cycles_equal_n_pulses() -> None:
    """[H-15] capacitor cycle count = N_pulses (lifetime limiter)."""
    multi = run_n_pulses(12, 1.0, _fast_y0(), _fast_schedule(), n_points=100)
    assert multi.capacitor_cycles == 12
    assert multi.lifetime_limiter == "capacitor_cycles"
    assert multi.capacitor_life_fraction == pytest.approx(12 / cfg.HELION_CAP_CYCLES_RATED)


def test_per_pulse_metrics_identical_for_identical_inputs() -> None:
    """Each pulse in a homogeneous sequence matches the first."""
    multi = run_n_pulses(3, 1.0, _fast_y0(), _fast_schedule(), n_points=100)
    e0 = multi.per_pulse[0].E_fus
    for m in multi.per_pulse[1:]:
        assert m.E_fus == pytest.approx(e0, rel=1e-4)
        assert m.Q_eng == pytest.approx(multi.per_pulse[0].Q_eng, rel=1e-4)


def test_total_time_from_rep_rate() -> None:
    n, f = 20, 4.0
    multi = run_n_pulses(n, f, _fast_y0(), _fast_schedule(), n_points=80)
    assert multi.total_time_s == pytest.approx(n / f)


def test_rejects_invalid_inputs() -> None:
    y0 = _fast_y0()
    sched = _fast_schedule()
    with pytest.raises(ValueError, match="n_pulses"):
        run_n_pulses(0, 1.0, y0, sched)
    with pytest.raises(ValueError, match="f_rep"):
        run_n_pulses(3, 0.0, y0, sched)


def test_mode_b_orchestrator_end_to_end() -> None:
    """sim_runner.run_mode_b completes and matches physics-layer accounting."""
    mp = MultiPulseParams(
        pulse=SinglePulseParams(n_points=120),
        n_pulses=4,
        f_rep=1.5,
    )
    result = run_mode_b(mp)
    assert result.success
    assert isinstance(result.multi, MultiPulseResult)
    single = result.single_reference
    assert result.multi.E_fus_total == pytest.approx(
        mp.n_pulses * single.energy_ledger.E_fus, rel=1e-4,
    )
    assert result.multi.capacitor_cycles == mp.n_pulses


def test_step9_gate_n1_vs_n10_nominal(capsys) -> None:
    """[H-15]/[H-14] STEP 9 GATE — N=1 vs N=10 at nominal §2b inputs; print PASS/FAIL."""
    preset = get_preset("nominal")
    params = preset.params
    schedule = build_pulse_schedule(params, preset=preset)
    y0 = build_initial_state_vector(params)

    gate = check_step9_gate(
        y0,
        schedule,
        n_points=params.n_points,
        n_train=10,
        f_rep=cfg.HELION_F_REP_NOMINAL,
    )
    print(gate.report)

    assert "VERDICT: PASS" in gate.report
    assert gate.passed
    assert gate.multi_n10.capacitor_cycles == 10
    assert gate.multi_n10.W_in_total == pytest.approx(10.0 * gate.single.W_in, rel=1e-4)

    captured = capsys.readouterr()
    assert "Step 9 GATE" in captured.out
    assert "PASS" in captured.out
