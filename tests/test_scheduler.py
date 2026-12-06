"""
tests/test_scheduler.py — Phase 4 validation tests for the event injection system.

Phase 4 validation targets (SPEC.md Phase 4 box):
  1. LOAD_FOLLOW (80% → 100%): PI controller drives power up; Xe-135 shows a
     visible transient. Eq LF.1.
  2. FLOW_RATE 0.95: P_elec drops ~1.5% relative to no-event baseline (Eq I.2.5c).
"""

from __future__ import annotations

import numpy as np
import pytest

from config import IDX_N, IDX_XE, RATED_FLUX
from events.scheduler import Event, EventScheduler, EventType


# ---------------------------------------------------------------------------
# Unit tests — EventScheduler API
# ---------------------------------------------------------------------------

def test_scheduler_empty_defaults():
    sched = EventScheduler()
    assert sched.get_param("power_setpoint", 10.0, 1.0) == 1.0
    assert sched.active_events(5.0) == []
    assert sched.event_boundaries() == []
    assert sched.get_rho_ext(1.0) == 0.0


def test_scheduler_add_and_count():
    sched = EventScheduler()
    sched.add_event("FLOW_RATE", t_start_years=5.0, params={"mdot_frac": 0.9})
    assert len(sched.events) == 1


def test_scheduler_remove():
    sched = EventScheduler()
    sched.add_event("FLOW_RATE", t_start_years=5.0, params={"mdot_frac": 0.9})
    sched.remove_event(0)
    assert len(sched.events) == 0


def test_scheduler_clear():
    sched = EventScheduler()
    sched.add_event("FLOW_RATE", t_start_years=1.0, params={"mdot_frac": 0.9})
    sched.add_event("LOAD_FOLLOW", t_start_years=2.0, params={"power_setpoint": 0.8})
    sched.clear()
    assert len(sched.events) == 0


def test_event_not_active_before_start():
    """Event must NOT fire before t_start_years."""
    sched = EventScheduler()
    sched.add_event("FLOW_RATE", t_start_years=10.0, params={"mdot_frac": 0.9})
    assert sched.get_param("mdot_frac", 9.99, 1.0) == pytest.approx(1.0)


def test_event_active_at_start():
    sched = EventScheduler()
    sched.add_event("FLOW_RATE", t_start_years=10.0, params={"mdot_frac": 0.9})
    assert sched.get_param("mdot_frac", 10.0, 1.0) == pytest.approx(0.9)


def test_event_active_during_window():
    sched = EventScheduler()
    sched.add_event(
        "FLOW_RATE", t_start_years=10.0, params={"mdot_frac": 0.9}, duration_years=5.0
    )
    assert sched.get_param("mdot_frac", 12.5, 1.0) == pytest.approx(0.9)


def test_event_not_active_after_end():
    """Finite-duration event must NOT fire after t_start + duration."""
    sched = EventScheduler()
    sched.add_event(
        "FLOW_RATE", t_start_years=10.0, params={"mdot_frac": 0.9}, duration_years=5.0
    )
    assert sched.get_param("mdot_frac", 15.0, 1.0) == pytest.approx(1.0)


def test_permanent_event_active_far_future():
    """duration_years=None means the event is active indefinitely."""
    sched = EventScheduler()
    sched.add_event("LOAD_FOLLOW", t_start_years=0.0, params={"power_setpoint": 0.8})
    assert sched.get_param("power_setpoint", 99.0, 1.0) == pytest.approx(0.8)


def test_latest_event_wins():
    """If two events set the same parameter, the one with higher t_start_years wins."""
    sched = EventScheduler()
    sched.add_event("FLOW_RATE", t_start_years=0.0, params={"mdot_frac": 0.9})
    sched.add_event("FLOW_RATE", t_start_years=5.0, params={"mdot_frac": 0.85})
    assert sched.get_param("mdot_frac", 10.0, 1.0) == pytest.approx(0.85)


def test_rod_step_accumulation():
    """Multiple simultaneous ROD_STEP events accumulate their rho_ext values."""
    sched = EventScheduler()
    sched.add_event("ROD_STEP", t_start_years=0.0, params={"rho_ext": 20e-5})
    sched.add_event("ROD_STEP", t_start_years=0.0, params={"rho_ext": 15e-5})
    assert sched.get_rho_ext(1.0) == pytest.approx(35e-5)


def test_event_boundaries():
    sched = EventScheduler()
    sched.add_event(
        "FLOW_RATE", t_start_years=10.0, params={"mdot_frac": 0.95}, duration_years=5.0
    )
    sched.add_event("LOAD_FOLLOW", t_start_years=20.0, params={"power_setpoint": 0.8})
    b = sched.event_boundaries()
    assert 10.0 in b
    assert 15.0 in b
    assert 20.0 in b


def test_event_type_string_construction():
    """EventScheduler should accept event_type as a plain string."""
    sched = EventScheduler()
    sched.add_event("LOAD_FOLLOW", 5.0, {"power_setpoint": 0.8})
    assert sched.events[0].event_type == EventType.LOAD_FOLLOW


# ---------------------------------------------------------------------------
# Phase 4 validation 1: FLOW_RATE 0.95 → P_elec drops ~1.5%  (Eq I.2.5c)
# ---------------------------------------------------------------------------

def test_flow_rate_event_pelec_drop():
    """
    Phase 4 validation: FLOW_RATE 0.95 event → P_elec drops ~1.53% (Eq I.2.5c).

    η_SG_adj = η_SG * (mdot_frac)^0.3
    At mdot_frac = 0.95:  ratio = 0.95^0.3 ≈ 0.9847  → 1.53% drop.
    """
    from solvers.long_scale import run_pwr_long, run_pwr_long_with_events

    n_cycles = 1
    res_base = run_pwr_long(n_cycles=n_cycles)

    sched = EventScheduler()
    sched.add_event("FLOW_RATE", t_start_years=0.0, params={"mdot_frac": 0.95})
    res_ev = run_pwr_long_with_events(sched, n_cycles=n_cycles)

    # Compare during normal operation only (exclude outage windows where P=0)
    op_mask = res_base['power_frac'] > 0.5
    p_base = res_base['P_elec_MW'][op_mask]
    p_ev = res_ev['P_elec_MW'][op_mask]

    ratio = p_ev / p_base
    expected = 0.95 ** 0.3   # ≈ 0.98472

    assert np.allclose(ratio, expected, rtol=0.01), (
        f"P_elec ratio should be {expected:.5f} ({(1 - expected) * 100:.2f}% drop), "
        f"got {ratio.mean():.5f} ({(1 - ratio.mean()) * 100:.2f}%)"
    )


def test_flow_rate_event_does_not_change_burnup():
    """FLOW_RATE events must not alter the burnup trajectory (parameters only)."""
    from solvers.long_scale import run_pwr_long, run_pwr_long_with_events

    res_base = run_pwr_long(n_cycles=1)

    sched = EventScheduler()
    sched.add_event("FLOW_RATE", t_start_years=0.0, params={"mdot_frac": 0.95})
    res_ev = run_pwr_long_with_events(sched, n_cycles=1)

    # Burnup arrays should be identical (events modify outputs, not the ODE)
    assert np.allclose(res_base['BU'], res_ev['BU'], rtol=1e-10), (
        "FLOW_RATE event must not alter burnup trajectory"
    )


def test_unplanned_outage_event_zeroes_power():
    """UNPLANNED_OUTAGE (power_setpoint=0) must zero out P_elec during the window."""
    from solvers.long_scale import run_pwr_long_with_events

    sched = EventScheduler()
    # Outage from year 0.1 to year 0.2 (within the first operating cycle)
    sched.add_event(
        "UNPLANNED_OUTAGE",
        t_start_years=0.1,
        params={"power_setpoint": 0.0},
        duration_years=0.1,
    )
    res = run_pwr_long_with_events(sched, n_cycles=1)

    t_years = res['t_days'] / 365.25
    outage_mask = (t_years >= 0.1) & (t_years < 0.2)
    if outage_mask.any():
        assert np.all(res['P_elec_MW'][outage_mask] == pytest.approx(0.0, abs=1e-6)), (
            "UNPLANNED_OUTAGE should zero out P_elec"
        )


# ---------------------------------------------------------------------------
# Phase 4 validation 2: LOAD_FOLLOW 80% → 100% shows Xe transient  (Eq LF.1)
# ---------------------------------------------------------------------------

def test_load_follow_power_increases():
    """
    PI controller must drive power upward when setpoint > initial power. Eq LF.1.
    """
    from solvers.short_scale import build_steady_state, run_pwr_short_load_follow

    y0, bias = build_steady_state(0.8)
    t_eval = np.linspace(0.0, 86400.0, 500)   # 24 hours

    sol = run_pwr_short_load_follow(
        (0.0, 86400.0), y0, p_setpoint=1.0, rho_bias=bias, t_eval=t_eval
    )

    n_arr = sol.y[IDX_N]
    assert n_arr[-1] > n_arr[0], (
        f"Power must increase toward setpoint; initial={n_arr[0]*100:.1f}%, "
        f"final={n_arr[-1]*100:.1f}%"
    )
    assert n_arr[-1] > 0.85, (
        f"Power should reach > 85% within 24 h; got {n_arr[-1]*100:.1f}%"
    )


def test_load_follow_xe_transient():
    """
    Phase 4 validation: LOAD_FOLLOW 80% → 100% shows visible Xe-135 transient.

    Xe must deviate from its initial 80%-power equilibrium and trend toward
    the 100%-power equilibrium as flux increases.
    """
    from models.pwr.xenon import xenon_equilibrium
    from solvers.short_scale import build_steady_state, run_pwr_short_load_follow

    y0, bias = build_steady_state(0.8)
    t_eval = np.linspace(0.0, 86400.0, 500)   # 24 hours

    sol = run_pwr_short_load_follow(
        (0.0, 86400.0), y0, p_setpoint=1.0, rho_bias=bias, t_eval=t_eval
    )

    xe_arr = sol.y[IDX_XE]

    # Xe should not be frozen — relative standard deviation > 0.1 %
    xe_rel_std = np.std(xe_arr) / xe_arr[0]
    assert xe_rel_std > 0.001, (
        f"Xe should show transient dynamics; relative std = {xe_rel_std:.5f}"
    )

    # Xe should trend toward the 100%-power equilibrium over 24 hours
    xe_eq_100 = xenon_equilibrium(RATED_FLUX * 1.0)
    xe_initial = xe_arr[0]
    xe_final = xe_arr[-1]

    dist_initial = abs(xe_initial - xe_eq_100)
    dist_final = abs(xe_final - xe_eq_100)
    assert dist_final < dist_initial, (
        "Xe should trend toward 100%-power equilibrium over 24 hours; "
        f"initial dist = {dist_initial:.3e}, final dist = {dist_final:.3e}"
    )


def test_load_follow_pi_integrator_state():
    """PI integrator state (index 13) must be non-zero after the reactor ramps."""
    from solvers.short_scale import build_steady_state, run_pwr_short_load_follow

    y0, bias = build_steady_state(0.8)
    t_eval = np.linspace(0.0, 3600.0, 100)   # 1 hour

    sol = run_pwr_short_load_follow(
        (0.0, 3600.0), y0, p_setpoint=1.0, rho_bias=bias, t_eval=t_eval
    )

    # eps_I is the 14th state (index 13); must grow positive (setpoint > power)
    eps_I = sol.y[13]
    assert eps_I[-1] > 0.0, (
        "PI integrator state eps_I must accumulate positive error "
        f"(P_set > P); got eps_I[-1] = {eps_I[-1]:.6f}"
    )


def test_load_follow_decrease_power():
    """PI controller must reduce power when setpoint < initial power."""
    from solvers.short_scale import build_steady_state, run_pwr_short_load_follow

    y0, bias = build_steady_state(1.0)
    t_eval = np.linspace(0.0, 14400.0, 200)   # 4 hours

    sol = run_pwr_short_load_follow(
        (0.0, 14400.0), y0, p_setpoint=0.8, rho_bias=bias, t_eval=t_eval
    )

    n_arr = sol.y[IDX_N]
    assert n_arr[-1] < n_arr[0], (
        f"Power must decrease toward setpoint; initial={n_arr[0]*100:.1f}%, "
        f"final={n_arr[-1]*100:.1f}%"
    )
