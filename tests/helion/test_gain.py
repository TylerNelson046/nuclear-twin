"""Step 7 gate tests: [H-15] cycle energy budget and Q_eng.

FaithfulHelionSpec.md §9 Step 7 gate:
  (1) Energy conserves over the full cycle (capacitor → compression → fusion +
      losses → expansion → recovery).
  (2) Q_eng is computed from the energy ledger, never hard-coded.
  (3) Q_eng uses E_cap (wall-plug) in the denominator; Q_sci uses W_in.
"""

from __future__ import annotations

import numpy as np
import pytest

import config as cfg
from physics.helion.gain import (
    CycleEnergyBudget,
    compute_cycle_energy_budget,
    compute_ecap_partition,
    format_energy_accounting,
    integrate_stage_energies,
)
from physics.helion.single_pulse import (
    PulsePhaseId,
    PulseSchedule,
    initial_state,
    run_single_pulse,
    trenta_reference_state,
)


def _full_pulse_schedule() -> PulseSchedule:
    return PulseSchedule(
        B_w_0=2.0,
        B_w_peak=8.0,
        B_w_final=2.0,
        t_compress=2.0e-4,
        t_hold=4.0e-5,
        t_expand=2.0e-4,
    )


def _run_representative_pulse(n_points: int = 500):
    y0 = initial_state(
        B_w_0=2.0,
        r_s_0=0.12,
        elongation=2.0,
        v_merge=1.2e6,
        f_merge=0.9,
    )
    sched = _full_pulse_schedule()
    sol = run_single_pulse(y0, sched, n_points=n_points)
    # [H-11] adopt the effective (τ_E-clamped) schedule the integrator used, so the
    # energy-budget phase map matches the integrated trajectory (t_hold=40µs > τ_E here).
    return y0, sol.schedule, sol


# ===========================================================================
# Per-stage accounting
# ===========================================================================

def test_compression_delivers_W_in() -> None:
    """W_in > 0 during compression; W_exp ≈ 0 without expansion leg."""
    y0 = initial_state(
        B_w_0=2.0, r_s_0=0.15, elongation=2.0, v_merge=5.0e5, f_merge=0.9,
    )
    sched = PulseSchedule(2.0, 8.0, 2.0, 2.0e-4, 4.0e-5, 0.0)
    sol = run_single_pulse(y0, sched, n_points=200)
    stages = integrate_stage_energies(sol, sched, y0=y0)

    assert stages.W_in > 0.0
    assert stages.W_exp == pytest.approx(0.0, abs=1.0)


def test_expansion_returns_W_exp() -> None:
    """W_exp > 0 when expansion leg is present."""
    y0, sched, sol = _run_representative_pulse()
    stages = integrate_stage_energies(sol, sched, y0=y0)

    assert stages.W_in > 0.0
    assert stages.W_exp > 0.0


def test_burn_contributes_fusion_and_losses() -> None:
    """Burn hold produces fusion energy and loss terms."""
    y0, sched, sol = _run_representative_pulse()
    stages = integrate_stage_energies(sol, sched, y0=y0)

    assert stages.E_fus_total > 0.0
    assert stages.E_fus_charged_burn > 0.0
    assert stages.E_brem > 0.0
    assert stages.E_trans_i + stages.E_trans_e > 0.0


# ===========================================================================
# Gain metrics — computed, not assumed
# ===========================================================================

def test_Q_eng_computed_from_ledger() -> None:
    """Q_eng = η_DEC·(W_exp + E_fus_charged_coupled) / E_cap — not a constant."""
    y0, sched, sol = _run_representative_pulse()
    budget = compute_cycle_energy_budget(sol, sched, y0=y0)
    s = budget.stages

    expected_recovered = budget.eta_DEC * (s.W_exp + s.E_fus_charged_coupled)
    expected_Q_eng = expected_recovered / budget.E_cap
    expected_Q_sci = s.E_fus_total / s.W_in

    assert budget.E_recovered == pytest.approx(expected_recovered, rel=1e-9)
    assert budget.Q_eng == pytest.approx(expected_Q_eng, rel=1e-9)
    assert budget.Q_sci == pytest.approx(expected_Q_sci, rel=1e-9)


def test_Q_eng_uses_E_cap_not_W_in() -> None:
    """Headline Q_eng denominator is E_cap (wall-plug); Q_sci uses W_in."""
    y0, sched, sol = _run_representative_pulse()
    budget = compute_cycle_energy_budget(sol, sched, y0=y0)

    assert budget.E_cap == cfg.HELION_E_CAP
    assert budget.Q_eng == pytest.approx(budget.E_recovered / cfg.HELION_E_CAP, rel=1e-9)
    assert budget.Q_sci == pytest.approx(
        budget.stages.E_fus_total / budget.stages.W_in, rel=1e-9,
    )
    if budget.stages.W_in != budget.E_cap:
        assert budget.Q_eng != pytest.approx(budget.Q_sci, rel=0.01)


def test_Q_eng_changes_with_eta_DEC() -> None:
    """Q_eng scales with η_DEC — proves it is not hard-coded."""
    y0, sched, sol = _run_representative_pulse()
    b_lo = compute_cycle_energy_budget(sol, sched, y0=y0, eta_DEC=0.4)
    b_hi = compute_cycle_energy_budget(sol, sched, y0=y0, eta_DEC=0.9)

    assert b_hi.Q_eng > b_lo.Q_eng
    assert b_hi.Q_sci == pytest.approx(b_lo.Q_sci)


def test_W_in_bounded_by_E_cap_reporting() -> None:
    """E_coil_loss = max(0, E_cap − W_in) per §3.9."""
    y0, sched, sol = _run_representative_pulse()
    budget = compute_cycle_energy_budget(sol, sched, y0=y0)

    assert budget.E_coil_loss == pytest.approx(
        max(0.0, budget.E_cap - budget.stages.W_in), rel=1e-9,
    )


def test_ecap_partition_sums_to_E_cap() -> None:
    """[H-15] Three-way E_cap split closes exactly."""
    y0, sched, sol = _run_representative_pulse()
    budget = compute_cycle_energy_budget(sol, sched, y0=y0)
    p = budget.partition

    total = p.E_plasma_coupled + p.E_vacuum_field + p.E_circuit_loss
    assert total == pytest.approx(budget.E_cap, rel=1e-12)
    assert p.f_plasma + p.f_vacuum_field + p.f_circuit_loss == pytest.approx(1.0, rel=1e-12)
    assert p.E_plasma_coupled == pytest.approx(budget.stages.W_in, rel=1e-12)


def test_ecap_plasma_fraction_small_at_nominal() -> None:
    """R7b gate: most E_cap stays out of the plasma — plasma fraction is small."""
    from tests.support import run_preset

    result = run_preset("nominal")

    class Sol:
        t = result.t
        y = result.y

    budget = compute_cycle_energy_budget(Sol(), result.schedule, y0=result.y0)
    p = budget.partition

    assert p.f_plasma < 0.15, f"plasma fraction {p.f_plasma:.1%} — expected ≪ 1 per R7b"
    assert p.f_vacuum_field > p.f_plasma, "vacuum field should dominate over plasma coupling"


def test_ecap_partition_does_not_change_Q_eng() -> None:
    """Partition is presentation-only — Q_eng still E_recovered / E_cap."""
    y0, sched, sol = _run_representative_pulse()
    budget = compute_cycle_energy_budget(sol, sched, y0=y0)

    # Recompute partition independently — must not touch gain metrics.
    p = compute_ecap_partition(budget.E_cap, budget.stages.W_in, sol, sched)
    assert p.E_plasma_coupled + p.E_vacuum_field + p.E_circuit_loss == pytest.approx(
        budget.E_cap, rel=1e-12,
    )
    expected_Q = budget.E_recovered / budget.E_cap
    assert budget.Q_eng == pytest.approx(expected_Q, rel=1e-12)


# ===========================================================================
# Step 7 energy conservation gate
# ===========================================================================

def test_adiabatic_compression_energy_closes() -> None:
    """Compression leg: W_in ≈ ΔU (losses off; Step 2/7 adiabatic sub-gate)."""
    y0 = initial_state(
        B_w_0=2.0, r_s_0=0.12, elongation=2.0, v_merge=1.2e6, f_merge=0.9,
    )
    sched = PulseSchedule(2.0, 8.0, 2.0, 2.0e-4, 0.0, 0.0)
    sol = run_single_pulse(y0, sched, n_points=200)
    budget = compute_cycle_energy_budget(sol, sched, y0=y0)

    assert budget.relative_power_balance_residual < 0.02
    assert budget.stages.W_in == pytest.approx(
        budget.delta_U_i + budget.delta_U_e, rel=0.02,
    )


def test_adiabatic_expansion_energy_closes() -> None:
    """Expansion leg: W_exp ≈ |ΔU| (work returned to coils)."""
    y0 = initial_state(
        B_w_0=2.0, r_s_0=0.12, elongation=2.0, v_merge=1.2e6, f_merge=0.9,
    )
    sched = PulseSchedule(8.0, 8.0, 2.0, 0.0, 0.0, 2.0e-4)
    sol = run_single_pulse(y0, sched, n_points=200)
    budget = compute_cycle_energy_budget(sol, sched, y0=y0)

    assert budget.relative_power_balance_residual < 0.02
    assert budget.stages.W_exp == pytest.approx(
        -(budget.delta_U_i + budget.delta_U_e), rel=0.02,
    )


def test_first_law_over_full_cycle() -> None:
    """STEP 7 GATE: W_in − W_exp + E_fus = ΔU + implied_dissipation (trajectory closes)."""
    y0, sched, sol = _run_representative_pulse()
    budget = compute_cycle_energy_budget(sol, sched, y0=y0)
    s = budget.stages

    assert budget.implied_dissipation > 0.0
    assert budget.implied_dissipation == pytest.approx(
        s.W_in - s.W_exp + s.E_fus_total - (budget.delta_U_i + budget.delta_U_e),
        rel=1e-9,
    )
    explicit_losses = s.E_brem + s.E_trans_i + s.E_trans_e
    burn_only = sched.t_compress == 0.0 and sched.t_expand == 0.0
    if burn_only:
        assert explicit_losses <= budget.implied_dissipation * 1.05


def test_energy_conserves_trenta_burn_only_baseline() -> None:
    """Burn-only Trenta hold still closes (Step 6 regression; no W_exp)."""
    y0 = trenta_reference_state()
    sched = PulseSchedule(8.0, 8.0, 8.0, 0.0, 4.0e-5, 0.0)
    sol = run_single_pulse(y0, sched, n_points=200)
    budget = compute_cycle_energy_budget(sol, sched, y0=y0)

    assert budget.stages.W_in == pytest.approx(0.0, abs=1.0)
    assert budget.stages.W_exp == pytest.approx(0.0, abs=1.0)
    assert budget.relative_power_balance_residual < 0.12


def test_step7_gate_full_cycle_closure() -> None:
    """[H-15] STEP 7 GATE — full cycle with losses ON closes to < 1%."""
    # n_points=4000: the [H-11] τ_E clamp shortens this pulse's burn (~40→20 µs), so more
    # samples are needed to hold the same burn-window sampling density (closure error is
    # O(1/N_burn_samples), a numerical—not physical—effect; residual halves as N doubles).
    y0, sched, sol = _run_representative_pulse(n_points=4000)
    budget = compute_cycle_energy_budget(sol, sched, y0=y0)

    assert budget.relative_power_balance_residual < 0.01, (
        f"Cycle closure residual {budget.relative_power_balance_residual:.2%}"
    )


def test_step7_gate_reversible_compress_expand() -> None:
    """[H-15] STEP 7 GATE — losses OFF: reversible compression returns nearly all W_in."""
    y0 = initial_state(
        B_w_0=2.0, r_s_0=0.12, elongation=2.0, v_merge=1.2e6, f_merge=0.9,
    )
    sched = PulseSchedule(2.0, 8.0, 2.0, 2.0e-4, 0.0, 2.0e-4)
    sol = run_single_pulse(y0, sched, n_points=500)
    budget = compute_cycle_energy_budget(sol, sched, y0=y0)
    s = budget.stages

    slip = abs(s.W_in - s.W_exp) / s.W_in
    assert slip < 0.01, f"W_in/W_exp slip {slip:.2%}"
    assert budget.relative_power_balance_residual < 0.01


def test_step7_gate_nominal_preset_closure() -> None:
    """[H-15] STEP 7 GATE — nominal slider point closes to < 1%."""
    from physics.helion.presets import get_preset
    from sim_runner import run_mode_a

    preset = get_preset("nominal")
    params = preset.params.model_copy(update={"n_points": 2000})
    result = run_mode_a(params)

    class Sol:
        t = result.t
        y = result.y

    budget = compute_cycle_energy_budget(Sol(), result.schedule, y0=result.y0)
    assert budget.relative_power_balance_residual < 0.01


def test_step7_gate_accounting_report(capsys) -> None:
    """Emit per-stage ledger with Q_sci and Q_eng for manual gate inspection."""
    y0, sched, sol = _run_representative_pulse()
    budget = compute_cycle_energy_budget(sol, sched, y0=y0)

    report = format_energy_accounting(budget)
    print(report)

    assert "Q_sci" in report
    assert "Q_eng" in report
    assert budget.stages.W_in > 0.0
    assert budget.E_recovered > 0.0
    assert np.isfinite(budget.Q_sci)
    assert np.isfinite(budget.Q_eng)

    captured = capsys.readouterr()
    assert "Cycle energy accounting" in captured.out
