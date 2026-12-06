"""Phase 2/3 gate tests: [H-15] resonant-circuit recovery (η_circuit·E_vacuum_field).

FaithfulHelionSpec.md §3.9 amendment. The recovery ledger is:

    E_recovered = η_rec·(W_exp + E_fus_charged_coupled) + η_circuit·E_vacuum_field

Phase 2 adds the no-plasma "blank shot" guardrail (compute_cold_recovery_baseline /
compute_cold_recovery_diagnostic); Phase 3 wires η_circuit·E_vacuum_field into
compute_cycle_energy_budget. Gates:

  1. Faithful/Polaris (η_circuit=0.0) → Q_eng byte-identical to pre-amendment.
  2. REFRAMED (option 1): the channel is *active and material* — Q_eng rises with
     η_circuit toward, but never past, the recovery-efficiency ceiling max(η_rec,
     η_circuit) ≤ 0.95. Q_eng > 1.0 is intentionally NOT asserted: it is structurally
     unreachable while E_fus_charged_coupled ≡ 0 (verdict A) — η_circuit recovers
     vacuum-field energy already inside E_cap (lossy passthrough, not a source), and
     adiabatic compression is ~reversible (W_exp ≲ W_in), so no net gain exists. See
     project_helion_netpower_gap.
  3. Q_sci unchanged across η_circuit (electrical-recovery term only; never touches
     E_fus_total or W_in).
  4. fusion_recovery_delta (Phase 2) stays the distinct fusion measure, separate from
     gross Q_eng.
"""

from __future__ import annotations

import numpy as np
import pytest

import config as cfg
from physics.helion.gain import (
    compute_cold_recovery_baseline,
    compute_cold_recovery_diagnostic,
    compute_cycle_energy_budget,
)
from physics.helion.single_pulse import (
    PulseSchedule,
    initial_state,
    run_single_pulse,
)


def _run_representative_pulse(n_points: int = 500):
    y0 = initial_state(
        B_w_0=2.0, r_s_0=0.12, elongation=2.0, v_merge=1.2e6, f_merge=0.9,
    )
    sched = PulseSchedule(
        B_w_0=2.0, B_w_peak=8.0, B_w_final=2.0,
        t_compress=2.0e-4, t_hold=4.0e-5, t_expand=2.0e-4,
    )
    sol = run_single_pulse(y0, sched, n_points=n_points)
    return y0, sol.schedule, sol


# ===========================================================================
# Gate 1 — Faithful/Polaris η_circuit=0.0 is byte-identical to pre-amendment
# ===========================================================================

def test_gate1_faithful_default_pins_eta_circuit_zero() -> None:
    """η_circuit resolves to config default 0.0 in Faithful/Polaris."""
    y0, sched, sol = _run_representative_pulse()
    budget = compute_cycle_energy_budget(sol, sched, y0=y0)
    assert cfg.ETA_CIRCUIT_DEFAULT == 0.0
    assert budget.eta_circuit == 0.0


def test_gate1_faithful_Q_eng_byte_identical() -> None:
    """Faithful E_recovered/Q_eng == plasma-only ledger (second term vanishes exactly)."""
    y0, sched, sol = _run_representative_pulse()
    budget = compute_cycle_energy_budget(sol, sched, y0=y0)
    s = budget.stages

    # Pre-amendment formula (no η_circuit term).
    plasma_only = budget.eta_recover * (s.W_exp + s.E_fus_charged_coupled)
    # The added term must be exactly 0.0 — not merely negligible.
    assert budget.eta_circuit * budget.partition.E_vacuum_field == 0.0
    assert budget.E_recovered == plasma_only
    assert budget.Q_eng == plasma_only / budget.E_cap

    # Passing η_circuit=0.0 explicitly is bit-identical to the default.
    explicit = compute_cycle_energy_budget(sol, sched, y0=y0, eta_circuit=0.0)
    assert explicit.E_recovered == budget.E_recovered
    assert explicit.Q_eng == budget.Q_eng


# ===========================================================================
# Gate 2 (REFRAMED) — channel is active and material, bounded by the recovery ceiling
# ===========================================================================

def test_gate2_Q_eng_rises_monotonically_with_eta_circuit() -> None:
    """Q_eng increases strictly and materially as η_circuit opens up."""
    y0, sched, sol = _run_representative_pulse()
    q = [
        compute_cycle_energy_budget(sol, sched, y0=y0, eta_circuit=e).Q_eng
        for e in (0.0, 0.25, 0.5, 0.95)
    ]
    assert all(q[i + 1] > q[i] for i in range(len(q) - 1)), q
    # Material: the channel lifts Q_eng from ~0.017 to ~0.9 — not a rounding effect.
    assert q[-1] - q[0] > 0.5


def test_gate2_Q_eng_bounded_by_recovery_ceiling_never_exceeds_one() -> None:
    """Q_eng approaches but cannot exceed max(η_rec, η_circuit) ≤ 0.95 < 1.0.

    Structural bound: with E_fus_charged_coupled ≡ 0 and ~reversible compression the two
    recovery terms partition the same E_cap, so Q_eng is a convex combination bounded by
    the larger efficiency. Swept across a favorable envelope (high field, E_cap floor,
    both η at ceiling) it stays < 1.0 — the honest ceiling, not a bug.
    """
    eta = 0.95
    for B_peak in (8.0, 16.0, 30.0):
        y0 = initial_state(
            B_w_0=2.0, r_s_0=0.12, elongation=2.0, v_merge=1.2e6, f_merge=0.9,
        )
        sched = PulseSchedule(
            B_w_0=2.0, B_w_peak=B_peak, B_w_final=2.0,
            t_compress=2.0e-4, t_hold=4.0e-5, t_expand=2.0e-4,
        )
        sol = run_single_pulse(y0, sched)
        for E_cap in (1.0e6, 3.0e6):
            b = compute_cycle_energy_budget(
                sol, sol.schedule, y0=y0, E_cap=E_cap,
                eta_recover=eta, eta_circuit=eta,
            )
            ceiling = max(b.eta_recover, b.eta_circuit)
            assert b.Q_eng < 1.0, (B_peak, E_cap, b.Q_eng)
            assert b.Q_eng <= ceiling + 1e-3, (B_peak, E_cap, b.Q_eng, ceiling)


def test_gate2_exploration_materially_above_faithful() -> None:
    """At the exploration corner Q_eng far exceeds the Faithful value (channel works)."""
    y0, sched, sol = _run_representative_pulse()
    faithful = compute_cycle_energy_budget(sol, sched, y0=y0).Q_eng
    explore = compute_cycle_energy_budget(sol, sched, y0=y0, eta_circuit=0.95).Q_eng
    assert explore > faithful + 0.5


# ===========================================================================
# Gate 3 — Q_sci is invariant under η_circuit (electrical recovery only)
# ===========================================================================

def test_gate3_Q_sci_unchanged_by_eta_circuit() -> None:
    """η_circuit touches only electrical recovery — Q_sci, E_fus, W_in are untouched."""
    y0, sched, sol = _run_representative_pulse()
    base = compute_cycle_energy_budget(sol, sched, y0=y0, eta_circuit=0.0)
    for e in (0.25, 0.5, 0.95):
        b = compute_cycle_energy_budget(sol, sched, y0=y0, eta_circuit=e)
        assert b.Q_sci == base.Q_sci           # bit-identical, not approx
        assert b.stages.E_fus_total == base.stages.E_fus_total
        assert b.stages.W_in == base.stages.W_in


# ===========================================================================
# Gate 4 — Phase-2 cold baseline remains the distinct fusion measure
# ===========================================================================

def test_gate4_cold_baseline_primitive_and_invariant() -> None:
    """E_vacuum_field ≤ E_cap; blank-shot recovery is exactly η_circuit·E_vacuum_field."""
    y0, sched, sol = _run_representative_pulse()
    b = compute_cycle_energy_budget(sol, sched, y0=y0)
    assert b.partition.E_vacuum_field <= b.E_cap
    assert compute_cold_recovery_baseline(b.E_cap, b.partition.E_vacuum_field, 0.95) == (
        0.95 * b.partition.E_vacuum_field
    )


def test_gate4_fusion_recovery_delta_is_distinct_measure() -> None:
    """fusion_recovery_delta = E_recovered_with_plasma − E_recovered_cold, ≠ gross Q_eng."""
    y0, sched, sol = _run_representative_pulse()
    b = compute_cycle_energy_budget(sol, sched, y0=y0)
    diag = compute_cold_recovery_diagnostic(b, eta_circuit=0.95)

    assert diag.E_recovered_cold == 0.95 * b.partition.E_vacuum_field
    assert diag.Q_eng_cold == pytest.approx(diag.E_recovered_cold / b.E_cap, rel=1e-12)
    assert diag.fusion_recovery_delta == pytest.approx(
        diag.E_recovered_with_plasma - diag.E_recovered_cold, rel=1e-12,
    )
    # The blank-shot score is high by design (mostly inductive ringing) and is a
    # SEPARATE quantity from the plasma/fusion contribution above it.
    assert diag.Q_eng_cold > 0.85
    assert diag.fusion_recovery_delta == pytest.approx(b.E_recovered, rel=1e-9)


def test_gate4_faithful_cold_diagnostic_is_zero() -> None:
    """With the Faithful η_circuit default (0.0) the blank shot scores nothing."""
    y0, sched, sol = _run_representative_pulse()
    b = compute_cycle_energy_budget(sol, sched, y0=y0)
    diag = compute_cold_recovery_diagnostic(b)
    assert diag.eta_circuit == 0.0
    assert diag.E_recovered_cold == 0.0
    assert diag.Q_eng_cold == 0.0
