"""Extended single-engine gate for the §3.2 Exploration levers (HelionTwoModeSpec.md).

This phase wires L1 (eta_recover) into the single [H-15] recovery term and carries
L2 (f_rep) for average-power accounting only. The standing single-engine gate is
extended here:

  1. Exploration with ALL levers at their Faithful locked defaults reproduces the
     captured Faithful baseline (faithful_polaris_baseline.json) to machine tolerance.
  2. Sweeping f_rep changes average power but leaves single-pulse Q_eng BIT-IDENTICAL.
  3. L1 eta_recover is a *live* lever (not a silent no-op): raising it raises Q_eng,
     linearly, through the one recovery term.

If any of these fail, either the lever abstraction has leaked into the physics path
or f_rep has leaked into per-pulse Q_eng. Fix the leak — never weaken the assertion.
"""

from __future__ import annotations

import json
from pathlib import Path

import config as cfg
from ui.helion_modes import (
    EXPERIMENTAL,
    POLARIS,
    LeverSet,
    effective_levers,
)
from sim_runner import cycle_budget_for, run_mode_a

_BASELINE = json.loads(
    (Path(__file__).resolve().parents[1] / "baselines" / "faithful_polaris_baseline.json").read_text()
)

# Faithful §2d constants the baseline was captured on (eta_DEC=0.8, E_cap=5e6, r_w=0.5).
_FAITHFUL_CONSTS = {k: float(v) for k, v in _BASELINE["constants_2d"].items()}


def _exploration_at_faithful(lever_overrides=None):
    """Run the nominal pulse under Exploration with §2d constants equalized to Faithful."""
    return run_mode_a(
        preset=None,
        params=None,  # nominal default params == baseline params
        profile=EXPERIMENTAL,
        constant_overrides=_FAITHFUL_CONSTS,
        lever_overrides=lever_overrides,
    )


# ---------------------------------------------------------------------------
# GATE 1 — levers at Faithful defaults reproduce the Faithful baseline
# ---------------------------------------------------------------------------

def test_exploration_default_levers_reproduce_faithful_baseline():
    """Exploration, all levers at Faithful lock ⇒ baseline Q_eng / Q_sci to tolerance."""
    from sim_runner import nominal_single_pulse_params

    # Match the captured baseline grid exactly.
    params = nominal_single_pulse_params().model_copy(
        update={"n_points": int(_BASELINE["params"]["n_points"])}
    )
    result = run_mode_a(
        params=params,
        profile=EXPERIMENTAL,
        constant_overrides=_FAITHFUL_CONSTS,
    )
    budget = cycle_budget_for(result)

    assert budget.Q_eng == budget.Q_eng  # not NaN
    assert abs(budget.Q_eng - _BASELINE["kpis"]["Q_eng"]) <= 1e-9 * abs(_BASELINE["kpis"]["Q_eng"])
    assert abs(budget.Q_sci - _BASELINE["kpis"]["Q_sci"]) <= 1e-9 * abs(_BASELINE["kpis"]["Q_sci"])
    # The recovery factor used IS the device eta_DEC (no stacking, no dial movement).
    assert budget.eta_recover == _FAITHFUL_CONSTS["eta_DEC"]


def test_explicit_faithful_lever_overrides_match_no_overrides():
    """Passing the levers explicitly at their defaults must be a bit-for-bit no-op."""
    b_default = cycle_budget_for(_exploration_at_faithful(lever_overrides=None))
    b_explicit = cycle_budget_for(
        _exploration_at_faithful(
            lever_overrides={
                "eta_recover": float(cfg.ETA_RECOVER_DEFAULT),
                "f_rep": float(cfg.F_REP_DEFAULT_HZ),
            }
        )
    )
    assert b_explicit.Q_eng == b_default.Q_eng
    assert b_explicit.E_recovered == b_default.E_recovered


# ---------------------------------------------------------------------------
# GATE 2 — f_rep (L2) changes average power, NOT single-pulse Q_eng
# ---------------------------------------------------------------------------

def test_f_rep_sweep_leaves_single_pulse_q_eng_bit_identical():
    """L2 must never enter per-pulse Q_eng — bit-identical across the rep-rate band."""
    f_reps = (
        float(cfg.HELION_F_REP_MIN),
        float(cfg.F_REP_DEFAULT_HZ),
        float(cfg.F_REP_CEILING_HZ),
    )
    budgets = [
        cycle_budget_for(_exploration_at_faithful(lever_overrides={"f_rep": f}))
        for f in f_reps
    ]
    q0 = budgets[0].Q_eng
    e0 = budgets[0].E_recovered
    for b in budgets[1:]:
        assert b.Q_eng == q0          # bit-for-bit — no tolerance
        assert b.E_recovered == e0

    # ...but the average-power accounting (P_gross = E_recovered · f_rep) DOES move.
    p_gross = [b.E_recovered * f for b, f in zip(budgets, f_reps)]
    assert p_gross[0] < p_gross[1] < p_gross[2]


# ---------------------------------------------------------------------------
# GATE 3 — L1 eta_recover is a live, single-term lever (not a no-op, not stacked)
# ---------------------------------------------------------------------------

def test_eta_recover_is_live_and_linear_in_one_term():
    """Raising L1 raises Q_eng linearly: E_recovered = eta_recover · (W_exp + E_fus_ch)."""
    base = cycle_budget_for(_exploration_at_faithful())
    eta0 = base.eta_recover

    raised = cycle_budget_for(
        _exploration_at_faithful(lever_overrides={"eta_recover": float(cfg.ETA_RECOVER_CEILING)})
    )
    assert raised.Q_eng > base.Q_eng
    assert raised.eta_recover == float(cfg.ETA_RECOVER_CEILING)

    # Single multiplicative factor ⇒ Q_eng scales exactly with the recovery fraction,
    # proving there is no second (stacked) efficiency hiding in the term.
    ratio = raised.Q_eng / base.Q_eng
    expected = float(cfg.ETA_RECOVER_CEILING) / eta0
    assert abs(ratio - expected) <= 1e-9 * expected


def test_eta_recover_ceiling_keeps_q_eng_below_one():
    """Even at the 0.95 recovery ceiling, the faithful-grid Q_eng stays < 1 (honesty)."""
    raised = cycle_budget_for(
        _exploration_at_faithful(lever_overrides={"eta_recover": float(cfg.ETA_RECOVER_CEILING)})
    )
    assert raised.Q_eng < 1.0


# ---------------------------------------------------------------------------
# Resolver sanity
# ---------------------------------------------------------------------------

def test_effective_levers_defaults_equal_on_both_profiles():
    """Faithful == Exploration levers by default — the equalized starting point."""
    assert effective_levers(POLARIS) == effective_levers(EXPERIMENTAL)


def test_effective_levers_resolves_all_keys_and_rejects_unknown():
    import pytest

    resolved = effective_levers(EXPERIMENTAL)
    assert set(resolved) == {
        "eta_recover", "f_rep", "ti_te_ratio", "breeding_enabled", "eta_circuit",
    }
    with pytest.raises(KeyError):
        effective_levers(EXPERIMENTAL, overrides={"not_a_lever": 1.0})


def test_faithful_lever_defaults_are_the_locked_device_values():
    lv = LeverSet()
    assert lv.eta_recover == float(cfg.ETA_RECOVER_DEFAULT) == float(cfg.HELION_ETA_DEC)
    assert lv.f_rep == float(cfg.F_REP_DEFAULT_HZ)
    assert lv.ti_te_ratio == float(cfg.TI_TE_RATIO_FLOOR)
    assert lv.breeding_enabled == bool(cfg.BREEDING_ENABLED_DEFAULT)
