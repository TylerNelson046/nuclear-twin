"""A0-C gate tests: tie_te_mode parameter + dual-channel [H-15] gain.

Covers the six A0-C gates (HelionTwoModeSpec.md §6.2 engine-identity contract):
  1. Bit-for-bit: tie_te_mode="seeded", parasitic inactive, dial inert ⇒ byte-identical
     to a Faithful run on the same inputs.
  2. compute_dual_gain reads ONLY trajectory + config — no tie_te_mode/held/section flag.
  3. Q_eng_system < Q_eng_gross for all f_rep; → Q_eng_gross as P_parasitic/(E_cap·f_rep)→0.
  4. Reconciliation: legacy E_recovered == E_recov_comp + E_recov_fus (charged-fusion
     channel now live but tiny in 0D); Q_eng_gross reproduces legacy Q_eng to bit precision.
  (5 existing 38 + six framing tests; 6 magic-number grep — both run outside this file.)
"""

from __future__ import annotations

import inspect

import numpy as np
import pytest

import config as cfg
from physics.helion.gain import compute_dual_gain
from sim_runner import cycle_budget_for, dual_gain_for, run_mode_a, run_preset

_N_POINTS = 240


def _nominal_result(tie_te_mode: str | None = None):
    from physics.helion.params import SinglePulseParams
    from sim_runner import nominal_single_pulse_params

    base = nominal_single_pulse_params()
    p = base.model_copy(update={"n_points": _N_POINTS})
    return run_mode_a(p, tie_te_mode=tie_te_mode)


# ===========================================================================
# Gate 1 — bit-for-bit seeded ≡ Faithful (dial inert, parasitic inactive)
# ===========================================================================

def test_gate1_seeded_is_byte_identical_to_faithful() -> None:
    """tie_te_mode='seeded' reproduces a Faithful (None) run bit-for-bit."""
    faithful = _nominal_result(tie_te_mode=None)
    seeded = _nominal_result(tie_te_mode="seeded")

    assert np.array_equal(faithful.t, seeded.t)
    assert np.array_equal(faithful.y, seeded.y)

    g_faithful = dual_gain_for(faithful)        # parasitic inactive (default)
    g_seeded = dual_gain_for(seeded)
    assert g_faithful.Q_eng_gross == g_seeded.Q_eng_gross
    assert g_faithful.E_recov_comp == g_seeded.E_recov_comp
    assert g_seeded.Q_eng_system == 0.0          # inactive on single-pulse


def test_gate1_seeded_parasitic_inactive_by_default() -> None:
    """Single-pulse dual gain has Q_eng_system == 0 (inactive)."""
    g = dual_gain_for(_nominal_result(tie_te_mode="seeded"))
    assert g.parasitic_active is False
    assert g.Q_eng_system == 0.0


# ===========================================================================
# Gate 2 — dual gain reads only trajectory + config (no section flag)
# ===========================================================================

def test_gate2_dual_gain_has_no_tie_te_or_section_branch() -> None:
    """compute_dual_gain BODY (docstring excluded) has no tie_te/held/section branch."""
    import ast
    import textwrap

    tree = ast.parse(textwrap.dedent(inspect.getsource(compute_dual_gain)))
    fn = tree.body[0]
    body = fn.body[1:] if ast.get_docstring(fn) is not None else fn.body
    body_src = "\n".join(ast.unparse(node) for node in body).lower()
    for token in ("tie_te_mode", "held", "seeded", "section"):
        assert token not in body_src, f"compute_dual_gain body must not reference {token!r}"
    # Its only inputs are the budget + config-fed parasitic knobs.
    params = set(inspect.signature(compute_dual_gain).parameters)
    assert params == {"budget", "f_rep", "parasitic_active", "P_parasitic"}


def test_gate2_dual_gain_invariant_to_run_tie_te_mode_at_fixed_trajectory() -> None:
    """Re-tagging a result's tie_te_mode does not change its dual gain (config-only read)."""
    result = _nominal_result(tie_te_mode="seeded")
    g0 = dual_gain_for(result)
    result.tie_te_mode = "held"          # narration tag only — must not move the gain
    g1 = dual_gain_for(result)
    assert g0.Q_eng_gross == g1.Q_eng_gross
    assert g0.E_recov_comp == g1.E_recov_comp


# ===========================================================================
# Gate 3 — Q_eng_system < Q_eng_gross, and → Q_eng_gross as parasitic → 0
# ===========================================================================

def test_gate3_system_below_gross_for_all_f_rep() -> None:
    budget = cycle_budget_for(_nominal_result(tie_te_mode="seeded"))
    for f_rep in (0.01, 0.1, 1.0, 10.0, 100.0):
        g = compute_dual_gain(budget, f_rep=f_rep, parasitic_active=True)
        assert g.Q_eng_system < g.Q_eng_gross, f"f_rep={f_rep}"
        assert g.Q_eng_system > 0.0


def test_gate3_system_approaches_gross_as_parasitic_negligible() -> None:
    budget = cycle_budget_for(_nominal_result(tie_te_mode="seeded"))
    g_big = compute_dual_gain(budget, f_rep=1.0, parasitic_active=True, P_parasitic=cfg.HELION_E_CAP * 100.0)
    g_small = compute_dual_gain(budget, f_rep=1.0, parasitic_active=True, P_parasitic=cfg.HELION_E_CAP * 1.0e-6)
    ratio_big = g_big.Q_eng_system / g_big.Q_eng_gross
    ratio_small = g_small.Q_eng_system / g_small.Q_eng_gross
    assert ratio_small > ratio_big
    assert ratio_small == pytest.approx(1.0, abs=1.0e-5)


# ===========================================================================
# Gate 4 — reconciliation against the legacy E_recovered seam
# ===========================================================================

def test_gate4_reconciliation_against_legacy_E_recovered() -> None:
    budget = cycle_budget_for(_nominal_result(tie_te_mode="seeded"))
    g = compute_dual_gain(budget)

    # Structural identity: legacy E_recovered == E_recov_comp + E_recov_fus (+circuit=0 here).
    assert g.E_recov_comp + g.E_recov_fus == pytest.approx(budget.E_recovered, rel=1e-12)
    # The charged-fusion channel is now LIVE (E_fus_charged_coupled = COUPLING·E_fus_charged_burn)
    # — a small positive fraction in faithful 0D, no longer zero-by-design.
    assert g.E_recov_fus > 0.0
    assert g.fusion_contribution < 1e-4          # ~1e-6: D-³He fusion is ~1000× too weak (S5)
    # Q_eng_gross reproduces legacy Q_eng to machine precision (1-ulp FP reassociation now
    # that the nonzero fusion term is summed separately rather than folded into one product).
    assert g.Q_eng_gross == pytest.approx(budget.Q_eng, rel=1e-12)
    # Q_eng_recirc is the (now tiny, nonzero) fusion-vs-recirculated channel.
    assert 0.0 < g.Q_eng_recirc < 1e-4


# ===========================================================================
# Config (part D) — P_parasitic derives from the sourced S7/S8 overheads
# ===========================================================================

def test_gate4_dual_gain_includes_circuit_recovery_channel() -> None:
    """[H-15] §3.9 regression: Q_eng_gross reproduces budget.Q_eng even when the
    vacuum-field circuit recovery channel (η_circuit) is open — not just at the lock."""
    from physics.helion.gain import compute_cycle_energy_budget

    result = _nominal_result(tie_te_mode="seeded")
    c = result.constants
    for e in (0.0, 0.25, 0.5, 0.95):
        budget = compute_cycle_energy_budget(
            result, result.schedule, r_w=c["r_w"], y0=result.y0,
            E_cap=c["E_cap"], eta_DEC=c["eta_DEC"], eta_circuit=e,
        )
        g = compute_dual_gain(budget)
        assert g.E_recov_circuit == pytest.approx(e * budget.partition.E_vacuum_field, rel=1e-12)
        # Three non-overlapping channels reconcile to the legacy recovered energy.
        assert (g.E_recov_comp + g.E_recov_fus + g.E_recov_circuit) == pytest.approx(
            budget.E_recovered, rel=1e-12,
        )
        assert g.Q_eng_gross == pytest.approx(budget.Q_eng, rel=1e-12)
    # The channel is material: opening η_circuit lifts Q_eng_gross far above the lock.
    b_lock = compute_cycle_energy_budget(
        result, result.schedule, r_w=c["r_w"], y0=result.y0,
        E_cap=c["E_cap"], eta_DEC=c["eta_DEC"], eta_circuit=0.0,
    )
    b_open = compute_cycle_energy_budget(
        result, result.schedule, r_w=c["r_w"], y0=result.y0,
        E_cap=c["E_cap"], eta_DEC=c["eta_DEC"], eta_circuit=0.95,
    )
    assert compute_dual_gain(b_open).Q_eng_gross > compute_dual_gain(b_lock).Q_eng_gross + 0.5


def test_p_parasitic_matches_sourced_overheads() -> None:
    from ui.helion_system_power import default_system_overhead

    expected = (
        cfg.HELION_SYS_OVERHEAD_MAGNET_MW
        + cfg.HELION_SYS_OVERHEAD_CONTROLS_MW
        + cfg.HELION_SYS_OVERHEAD_GRID_MW
    ) * 1.0e6
    assert cfg.HELION_P_PARASITIC_W == expected
    assert cfg.HELION_P_PARASITIC_W == pytest.approx(default_system_overhead().total_W)


def test_invalid_tie_te_mode_raises() -> None:
    from physics.helion.single_pulse import PulseSchedule, initial_state, run_single_pulse

    y0 = initial_state(B_w_0=2.0, r_s_0=0.15, elongation=2.0, v_merge=5.0e5, f_merge=0.9)
    sched = PulseSchedule(2.0, 8.0, 2.0, 2.0e-4, 4.0e-5, 0.0)
    with pytest.raises(ValueError):
        run_single_pulse(y0, sched, n_points=50, tie_te_mode="bogus")
