"""§2c gate tests: pulse-timescale derived diagnostics (the R7a/R7c horse race).

FaithfulHelionSpec.md §2c / §3.4 / §7:
  (1) τ_ei, τ_E, τ_burn, and τ_pulse/τ_ei are all emitted on every Mode A run.
  (2) Values are physical (positive, finite where defined).
  (3) Gate equivalence: τ_pulse/τ_ei < 1 ⟺ ratio_survives is True.
  (4) At compressed burn density (§3.4) the ratio flips to the Lackner-side
      collapse (τ_ei < τ_pulse ⇒ survives False).
  (5) Layer is derived-only — no state vector / ODE RHS change.
"""

from __future__ import annotations

import math

import numpy as np

from physics.helion.single_pulse import PulseSchedule, reaction_density_rates
from physics.helion.state import STATE_LEN, pack
from physics.helion.timescales import (
    PulseTimescales,
    burn_depletion_time,
    equipartition_time,
    evaluate_pulse_timescales,
    pulse_window,
)
from physics.helion.transport import confinement_time
from tests.support import run_preset

_PRESETS = ("nominal", "underdriven", "magnet_quench", "conservative", "aggressive")


def _seed_trajectory(n_D, n_He3, n_T, T_i, T_e, r_s):
    y0 = pack(n_D, n_He3, n_T, T_i, T_e, r_s, 10.0 * r_s, 0.09, 0.0, 0.0, 0.0)
    y = np.tile(y0.reshape(STATE_LEN, 1), (1, 3))
    t = np.array([0.0, 2.0e-5, 4.0e-5])
    sched = PulseSchedule(
        B_w_0=2.0, B_w_peak=8.0, B_w_final=2.0,
        t_compress=1.0e-5, t_hold=4.0e-5, t_expand=4.0e-5,
    )
    return t, y, sched


def test_all_four_emitted_every_run():
    """(1)(2) Every Mode A run emits four physical timescale diagnostics."""
    for key in _PRESETS:
        ts = run_preset(key).timescales
        assert isinstance(ts, PulseTimescales), f"{key}: timescales not emitted"
        assert ts.tau_ei > 0.0 and math.isfinite(ts.tau_ei), f"{key}: τ_ei unphysical"
        assert ts.tau_E > 0.0 and math.isfinite(ts.tau_E), f"{key}: τ_E unphysical"
        assert ts.tau_burn > 0.0, f"{key}: τ_burn unphysical"
        assert ts.tau_pulse > 0.0, f"{key}: τ_pulse unphysical"
        assert math.isfinite(ts.ratio_pulse_over_ei), f"{key}: ratio non-finite"


def test_gate_equivalence_holds():
    """(3) ratio_survives ⟺ τ_pulse/τ_ei < 1 on every run."""
    for key in _PRESETS:
        ts = run_preset(key).timescales
        assert ts.ratio_survives == (ts.ratio_pulse_over_ei < 1.0)
        assert math.isclose(
            ts.ratio_pulse_over_ei, ts.tau_pulse / ts.tau_ei, rel_tol=1e-12
        )


def test_pulse_window_is_hold_plus_expand():
    """τ_pulse = t_hold + t_expand (compression excluded, §0/§7 framing)."""
    _t, _y, sched = _seed_trajectory(4e22, 2e22, 0.0, 8.0, 1.0, 0.06)
    assert pulse_window(sched) == sched.t_hold + sched.t_expand


def test_burn_density_reproduces_lackner_collapse():
    """(4) §3.4: at compressed burn density τ_ei < τ_pulse ⇒ ratio does not survive."""
    t, y, sched = _seed_trajectory(4.0e22, 2.0e22, 0.0, 8.0, 1.0, 0.06)  # n_e ~ 8e22
    ts = evaluate_pulse_timescales(t, y, sched)
    assert ts.tau_ei < ts.tau_pulse
    assert ts.ratio_pulse_over_ei > 1.0
    assert ts.ratio_survives is False


def test_low_density_ratio_survives():
    """Pre-compression density gives τ_ei ≫ τ_pulse ⇒ ratio survives (R7c side)."""
    t, y, sched = _seed_trajectory(4.0e20, 2.0e20, 0.0, 8.0, 1.0, 0.20)  # n_e ~ 8e20
    ts = evaluate_pulse_timescales(t, y, sched)
    assert ts.tau_ei > ts.tau_pulse
    assert ts.ratio_survives is True


def test_components_match_underlying_equations():
    """τ_ei, τ_E, τ_burn equal their [H-9]/[H-11]/[H-13] sources at the burn state."""
    t, y, sched = _seed_trajectory(4.0e22, 2.0e22, 0.0, 8.0, 1.0, 0.06)
    ts = evaluate_pulse_timescales(t, y, sched)
    k = 0  # constant trajectory; any sample is the burn state
    n_D, n_He3, n_T = 4.0e22, 2.0e22, 0.0
    n_e = n_D + 2 * n_He3 + n_T
    assert math.isclose(ts.tau_ei, equipartition_time(n_D, n_He3, n_T, n_e, 8.0, 1.0))
    assert math.isclose(ts.tau_E, confinement_time(0.06, 8.0, sched.B_w(ts.t_burn_s)))
    assert math.isclose(ts.tau_burn, burn_depletion_time(n_D, n_He3, n_T, 8.0))


def test_burn_time_infinite_when_no_fusion():
    """τ_burn → ∞ when T_i = 0 (no reaction rate) — never negative depletion."""
    assert burn_depletion_time(4.0e22, 2.0e22, 0.0, 0.0) == float("inf")
    dn_D, dn_He3, _ = reaction_density_rates(4.0e22, 2.0e22, 0.0, 0.0)
    assert dn_D == 0.0 and dn_He3 == 0.0
