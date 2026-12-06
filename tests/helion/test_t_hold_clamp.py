"""[H-11] τ_E is a DIAGNOSTIC, not a burn-window clamp (owner decision 2026-07-06).

The former FaithfulHelionSpec.md §2b "t_hold bounded by τ_E" runtime clamp was removed:
run_single_pulse now integrates the full requested t_hold. The burn-hold RHS already
decays density and temperature at the particle-loss rate τ_N ([H-11]), so the plasma
leaks away on its own and fusion tapers naturally — no hard cutoff is applied. τ_E
(burn-entry confinement time) is still computed and surfaced on the run as a diagnostic
(result.tau_E_clamp_s) for the KPI readout and Lawson product, but it never shortens the
integration. The interactive UI slider is bounded to a few τ_E (config.HELION_UI_T_HOLD_LO
..HI, ~10-50 µs) so the honored hold stays within a physically bounded overrun.
"""
import pytest

from physics.helion.single_pulse import (
    initial_state,
    PulseSchedule,
    run_single_pulse,
    burn_entry_confinement_time,
)
from physics.helion.gain import compute_cycle_energy_budget


def _y0():
    return initial_state(
        B_w_0=2.0, r_s_0=0.12, elongation=2.0, v_merge=1.2e6, f_merge=0.9,
    )


def _sched(t_hold):
    return PulseSchedule(
        B_w_0=2.0, B_w_peak=8.0, B_w_final=2.0,
        t_compress=2.0e-4, t_hold=t_hold, t_expand=2.0e-4,
    )


def test_hold_above_tau_E_is_honored_not_clamped():
    """A hold well above τ_E runs its full requested length — clamp removed."""
    y0 = _y0()
    tau_E = burn_entry_confinement_time(y0, _sched(4.0e-5))

    r = run_single_pulse(y0, _sched(10.0 * tau_E), n_points=400)

    assert r.t_hold_clamped is False
    # the full requested hold is integrated, NOT shortened to τ_E
    assert r.schedule.t_hold == pytest.approx(10.0 * tau_E, rel=1e-12)
    # τ_E is still reported as a diagnostic (not applied)
    assert r.tau_E_clamp == pytest.approx(tau_E, rel=1e-6)


def test_longer_hold_diverges_from_shorter_hold():
    """A longer hold is a genuinely different (longer) burn, not bit-identical to τ_E."""
    y0 = _y0()
    tau_E = burn_entry_confinement_time(y0, _sched(4.0e-5))

    r_at = run_single_pulse(y0, _sched(tau_E), n_points=400)
    r_10x = run_single_pulse(y0, _sched(10.0 * tau_E), n_points=400)

    # different requested windows ⇒ different integration end time
    assert r_10x.schedule.t_end > r_at.schedule.t_end
    # more burn time accumulates more fusion energy (tapering as the plasma decays)
    b_at = compute_cycle_energy_budget(r_at, r_at.schedule, y0=y0)
    b_10x = compute_cycle_energy_budget(r_10x, r_10x.schedule, y0=y0)
    assert b_10x.stages.E_fus_total >= b_at.stages.E_fus_total


def test_hold_below_tau_E_is_honored():
    y0 = _y0()
    tau_E = burn_entry_confinement_time(y0, _sched(4.0e-5))

    r = run_single_pulse(y0, _sched(0.5 * tau_E), n_points=400)
    assert r.t_hold_clamped is False
    assert r.schedule.t_hold == pytest.approx(0.5 * tau_E, rel=1e-12)
