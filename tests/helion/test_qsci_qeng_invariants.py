"""Phase 4 — Q_sci vs Q_eng invariant split (HelionTwoModeSpec.md §6, §8; [H-15]).

Replaces the single "Q_eng < 1 everywhere" honesty gate with two independently
guarded axes:

  A. Q_sci < 1 — HARD, ALL modes, ALL lever settings. Never relaxed. Encodes the
     real, defensible finding: fusion gain is negligible on the plasma axis
     (Lackner/Nicolas correct). Q_sci >= 1 anywhere IS a bug.
  B. Faithful/Polaris: Q_eng < 1 RETAINED (eta_circuit = 0 there).
  C. Exploration: Q_eng MAY exceed 1 — but ONLY via eta_circuit > 0 (engineering
     circuit-recovery), never via the plasma levers alone.
  Control: with eta_circuit = 0, Exploration Q_eng ALSO stays < 1 — the plasma
     levers alone cannot manufacture gain (the whole thesis).

NOTE (project_helion_netpower_gap): with E_fus_charged_coupled == 0 the current
physics keeps Q_eng < 1 even at eta_circuit = 0.95 (bounded by
max(eta_rec, eta_circuit) <= 0.95). So invariant C is a *permission*, and the
ceiling itself is owned by test_eta_circuit.py gate 2. This module guards the
*direction* (eta_circuit is the ONLY axis that could ever lift Q_eng) and the hard
Q_sci ceiling.
"""

from __future__ import annotations

import pytest

import config as cfg
from solvers.helion_modes import EXPERIMENTAL, POLARIS, effective_constants
from physics.helion.params import SinglePulseParams
from physics.helion.gain import compute_cycle_energy_budget
from physics.helion.single_pulse import PulseSchedule, initial_state, run_single_pulse
from sim_runner import cycle_budget_for, run_mode_a

# Resolved Faithful §2d constants — the equalized baseline both modes compute on.
_FAITHFUL_CONSTS = effective_constants(POLARIS)
_NET_GAIN_LINE = 1.0
# (ratio, eta_recover, f_rep) — the single-pulse-relevant lever extremes.
_LEVER_CORNERS = (
    (cfg.TI_TE_RATIO_FLOOR,   cfg.ETA_RECOVER_CEILING, cfg.F_REP_CEILING_HZ),
    (5.0,                     cfg.ETA_RECOVER_CEILING, cfg.F_REP_DEFAULT_HZ),
    (cfg.TI_TE_RATIO_CEILING, cfg.ETA_RECOVER_CEILING, cfg.F_REP_CEILING_HZ),
)


def _exploration(ratio: float, eta_recover: float, f_rep: float, *, n_points: int = 100):
    """One Exploration single pulse with §2d constants equalized to Faithful and the
    three single-pulse-relevant levers dialed (L3 ratio, L1 eta_recover, L2 f_rep)."""
    return run_mode_a(
        SinglePulseParams(n_points=n_points),
        profile=EXPERIMENTAL,
        constant_overrides=_FAITHFUL_CONSTS,
        lever_overrides={
            "ti_te_ratio": float(ratio),
            "eta_recover": float(eta_recover),
            "f_rep": float(f_rep),
        },
    )


def _representative_pulse(n_points: int = 500):
    y0 = initial_state(B_w_0=2.0, r_s_0=0.12, elongation=2.0, v_merge=1.2e6, f_merge=0.9)
    sched = PulseSchedule(
        B_w_0=2.0, B_w_peak=8.0, B_w_final=2.0,
        t_compress=2.0e-4, t_hold=4.0e-5, t_expand=2.0e-4,
    )
    return y0, run_single_pulse(y0, sched, n_points=n_points)


# ===========================================================================
# Invariant A — Q_sci < 1 HARD, all modes / all lever settings (never relaxed)
# ===========================================================================

@pytest.mark.parametrize("ratio,eta,f_rep", _LEVER_CORNERS)
def test_A_q_sci_below_one_across_exploration_envelope(ratio, eta, f_rep):
    """Q_sci stays strictly below the net-gain line at every Exploration lever corner.

    This is the real, defensible finding: the plasma axis has negligible fusion gain.
    If any change ever makes Q_sci >= 1, that IS a bug — never weaken this assertion.
    """
    b = cycle_budget_for(_exploration(ratio, eta, f_rep))
    assert b.Q_sci < _NET_GAIN_LINE, (ratio, eta, f_rep, b.Q_sci)


def test_A_q_sci_below_one_faithful_and_across_eta_circuit():
    """Q_sci is invariant to eta_circuit (electrical recovery only) and stays < 1.

    eta_circuit touches only the E_recovered electrical term — never E_fus_total or
    W_in — so Q_sci is unmoved and remains the hard-bounded plasma-gain measure.
    """
    y0, sol = _representative_pulse()
    base = compute_cycle_energy_budget(sol, sol.schedule, y0=y0, eta_circuit=0.0)
    assert base.Q_sci < _NET_GAIN_LINE
    for e in (0.5, 0.95):
        b = compute_cycle_energy_budget(sol, sol.schedule, y0=y0, eta_circuit=e)
        assert b.Q_sci == base.Q_sci      # bit-identical — eta_circuit never touches Q_sci
        assert b.Q_sci < _NET_GAIN_LINE, (e, b.Q_sci)


# ===========================================================================
# Invariant B — Faithful/Polaris Q_eng < 1 (retained; eta_circuit = 0 there)
# ===========================================================================

def test_B_faithful_q_eng_below_one_and_eta_circuit_pinned_zero():
    """Faithful/Polaris keeps Q_eng < 1, and the reason is pinned: eta_circuit = 0."""
    b = cycle_budget_for(run_mode_a(SinglePulseParams(n_points=100), profile=POLARIS))
    assert b.eta_circuit == 0.0            # the reason B holds
    assert b.Q_eng < _NET_GAIN_LINE


# ===========================================================================
# Control — Exploration with eta_circuit = 0 ALSO stays < 1 (the thesis)
# ===========================================================================

def test_C_control_exploration_q_eng_below_one_when_eta_circuit_zero():
    """Plasma levers alone cannot manufacture gain: at eta_circuit = 0 the whole
    Exploration envelope stays below the net-gain line.

    cycle_budget_for never threads eta_circuit, so every Exploration run through the
    mode/lever machinery is the eta_circuit = 0 control by construction.
    """
    for ratio, eta, f_rep in _LEVER_CORNERS:
        b = cycle_budget_for(_exploration(ratio, eta, f_rep))
        assert b.eta_circuit == 0.0        # control condition
        assert b.Q_eng < _NET_GAIN_LINE, (ratio, eta, f_rep, b.Q_eng)


# ===========================================================================
# Invariant C — eta_circuit is the ONLY axis that could lift Q_eng
# ===========================================================================

def test_C_eta_circuit_is_the_only_lift_axis():
    """Same trajectory: eta_circuit > 0 raises Q_eng strictly above the eta_circuit = 0
    result. The plasma-only value stays below the net-gain line; the lift comes solely
    from engineering circuit-recovery.

    The *ceiling* on this axis (Q_eng bounded by max(eta_rec, eta_circuit) <= 0.95 while
    E_fus_charged_coupled == 0) is owned by test_eta_circuit.py gate 2 — this test only
    guards the direction: circuit-recovery is the lift, and it is NOT fusion gain.
    """
    y0, sol = _representative_pulse()
    q0 = compute_cycle_energy_budget(sol, sol.schedule, y0=y0, eta_circuit=0.0).Q_eng
    qc = compute_cycle_energy_budget(sol, sol.schedule, y0=y0, eta_circuit=0.95).Q_eng
    assert qc > q0                          # circuit recovery is the lift
    assert q0 < _NET_GAIN_LINE              # plasma-only stays below the line
