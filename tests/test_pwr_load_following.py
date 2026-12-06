# tests/test_pwr_load_following.py — PWR load-following (Eq LF.1) lifetime feature.
# Covers the 12-3-6-3 averaging helpers, the time-varying-setpoint day-cycle solver,
# the day KPIs, and the lifetime-aggregate impact of manoeuvring vs baseload.

from __future__ import annotations

import numpy as np
import pytest

from cache.baseline import compute_pwr_baseline_at_power
from config import (
    HOURS_PER_YEAR,
    LF_DAY_CYCLE_PTS,
    LF_SCHEDULE_EVERYDAY,
    LF_SCHEDULE_WEEKDAY,
)
from solvers.short_scale import (
    build_steady_state,
    run_pwr_short_load_follow,
    run_pwr_short_load_follow_profile,
)
from ui.lifetime import (
    _lf_phase_hours,
    _lf_day_setpoint_func,
    lf_daily_average_frac,
    lf_effective_power_pct,
    lf_weekly_average_frac,
    simulate_lf_day,
)


# ── 12-3-6-3 averaging helpers ────────────────────────────────────────────────

def test_daily_average_formula():
    """(5·p_high + 3·p_low)/8 for the reference cycle."""
    assert lf_daily_average_frac(1.0, 0.5) == pytest.approx(0.8125)
    assert lf_daily_average_frac(0.8, 0.4) == pytest.approx((5 * 0.8 + 3 * 0.4) / 8)


def test_daily_average_baseload_when_no_dip():
    assert lf_daily_average_frac(1.0, 1.0) == pytest.approx(1.0)
    assert lf_daily_average_frac(0.7, 0.7) == pytest.approx(0.7)


def test_daily_average_monotonic_in_low():
    a = lf_daily_average_frac(1.0, 0.3)
    b = lf_daily_average_frac(1.0, 0.5)
    c = lf_daily_average_frac(1.0, 0.7)
    assert a < b < c


def test_weekly_average_weekday_above_everyday():
    """Baseload weekend days pull the weekly average above the daily manoeuvre mean."""
    wd = lf_weekly_average_frac(1.0, 0.5, LF_SCHEDULE_WEEKDAY)
    ed = lf_weekly_average_frac(1.0, 0.5, LF_SCHEDULE_EVERYDAY)
    assert wd > ed
    assert ed == pytest.approx(lf_daily_average_frac(1.0, 0.5))
    assert wd == pytest.approx(86.61 / 100.0, abs=1e-3)


def test_weekly_average_bounds_and_baseload():
    for sched in (LF_SCHEDULE_WEEKDAY, LF_SCHEDULE_EVERYDAY):
        assert 0.5 < lf_weekly_average_frac(1.0, 0.5, sched) < 1.0
    assert lf_weekly_average_frac(1.0, 1.0, LF_SCHEDULE_WEEKDAY) == pytest.approx(1.0)


def test_effective_power_off_returns_command():
    assert lf_effective_power_pct(100, 50, LF_SCHEDULE_WEEKDAY, False) == 100.0
    assert lf_effective_power_pct(80, 40, LF_SCHEDULE_EVERYDAY, False) == 80.0


def test_effective_power_on_below_peak():
    eff = lf_effective_power_pct(100, 50, LF_SCHEDULE_WEEKDAY, True)
    assert 80.0 < eff < 100.0
    assert eff == pytest.approx(86.61, abs=0.05)


# ── daily setpoint profile ────────────────────────────────────────────────────

def test_setpoint_profile_segments():
    """Clock-anchored 12-3-6-3: peak 08-20, down 20-23, low 23-05 (wraps), up 05-08."""
    f = _lf_day_setpoint_func(1.0, 0.5)
    up0, pk0, dn0, lo0 = _lf_phase_hours()
    assert (up0, pk0, dn0, lo0) == (5.0, 8.0, 20.0, 23.0)
    assert f(0.0) == pytest.approx(0.5)                       # 00:00 night low
    assert f(2.5 * 3600.0) == pytest.approx(0.5)              # 02:30 night low
    assert f((up0 + pk0) / 2.0 * 3600.0) == pytest.approx(0.75, abs=0.02)  # mid ramp-up
    assert f(14.0 * 3600.0) == pytest.approx(1.0)             # 14:00 peak
    assert f((dn0 + lo0) / 2.0 * 3600.0) == pytest.approx(0.75, abs=0.02)  # mid ramp-down
    assert f(23.5 * 3600.0) == pytest.approx(0.5)             # 23:30 night low
    # Periodic: one full day later reproduces the same value.
    assert f(24.0 * 3600.0) == pytest.approx(f(0.0))


# ── time-varying-setpoint solver ──────────────────────────────────────────────

def test_profile_solver_matches_scalar_for_constant_setpoint():
    """A constant setpoint callable must reproduce the scalar load-follow solver exactly."""
    y0, bias = build_steady_state(0.8)
    t_eval = np.linspace(0.0, 3 * 3600.0, 200)
    a = run_pwr_short_load_follow(
        (0.0, 3 * 3600.0), y0, p_setpoint=1.0, rho_bias=bias, t_eval=t_eval,
    )
    b = run_pwr_short_load_follow_profile(
        (0.0, 3 * 3600.0), y0, lambda _t: 1.0, rho_bias=bias, t_eval=t_eval,
    )
    assert np.allclose(a.y, b.y, rtol=1e-6, atol=1e-9)


# ── full day-cycle simulation ─────────────────────────────────────────────────

@pytest.fixture(scope="module")
def day_100_50():
    return simulate_lf_day(100, 50, 1.0)


def test_day_sim_shapes(day_100_50):
    for k in ("t_h", "power_pct", "setpoint_pct", "rho_xe_pcm",
              "rho_ext_pcm", "T_fuel_C", "T_cool_C"):
        assert len(day_100_50[k]) == LF_DAY_CYCLE_PTS


def test_day_sim_power_follows_clock_schedule(day_100_50):
    """Dispatched power follows the 12-3-6-3 clock and never exceeds rated."""
    t = np.asarray(day_100_50["t_h"])
    p = np.asarray(day_100_50["power_pct"])

    def at(h: float) -> float:
        return float(p[int(np.argmin(np.abs(t - h)))])

    assert at(2.0) == pytest.approx(50.0, abs=1.0)      # 02:00 night low
    assert at(14.0) == pytest.approx(100.0, abs=1.0)    # 14:00 daytime peak
    assert at(23.5) == pytest.approx(50.0, abs=1.0)     # 23:30 back to night low
    assert p.max() == pytest.approx(100.0, abs=0.5)     # never above rated
    # Power is dispatched to the grid demand, so the two are identical.
    assert np.allclose(p, day_100_50["setpoint_pct"])


def test_day_sim_average_matches_analytic(day_100_50):
    # (5·peak + 3·low)/8 = 81.25 % — exact for dispatched demand.
    assert day_100_50["daily_avg_pct"] == pytest.approx(81.25, abs=0.5)
    assert day_100_50["energy_vs_baseload_pct"] == pytest.approx(
        day_100_50["daily_avg_pct"], abs=0.5,
    )


def test_day_sim_is_a_clock_day(day_100_50):
    """The displayed day spans a full clock (00:00 → 24:00)."""
    t = np.asarray(day_100_50["t_h"])
    assert t[0] == pytest.approx(0.0)
    assert t[-1] == pytest.approx(24.0)


def test_day_sim_starts_at_night_low(day_100_50):
    """Midnight sits in the night-low window, so power starts at the low setpoint."""
    assert day_100_50["power_pct"][0] == pytest.approx(50.0, abs=1.0)


def test_day_sim_positive_swings(day_100_50):
    assert day_100_50["xe_swing_pcm"] > 0.0
    assert day_100_50["rho_ext_range_pcm"] > 0.0
    assert day_100_50["foregone_mwh_th"] > 0.0
    assert 0.0 < day_100_50["min_power_pct"] <= 55.0


def test_day_sim_xenon_builds_overnight(day_100_50):
    """Xenon peaks overnight (during the 23:00-05:00 low) and burns out by midday."""
    t = np.asarray(day_100_50["t_h"])
    rho = np.asarray(day_100_50["rho_xe_pcm"])
    t_peak = float(t[int(np.argmin(rho))])   # most-negative → xenon peak
    t_pit = float(t[int(np.argmax(rho))])    # least-negative → burn-out pit
    assert 0.0 <= t_peak <= 6.0              # early-morning xenon peak
    assert 8.0 <= t_pit <= 18.0              # daytime burn-out pit


def test_day_sim_deeper_reduction_bigger_swing():
    shallow = simulate_lf_day(100, 70, 1.0)
    deep = simulate_lf_day(100, 30, 1.0)
    assert deep["xe_swing_pcm"] > shallow["xe_swing_pcm"]
    assert deep["foregone_mwh_th"] > shallow["foregone_mwh_th"]
    assert deep["daily_avg_pct"] < shallow["daily_avg_pct"]


def test_day_sim_reduced_flow_finite():
    sim = simulate_lf_day(100, 50, 0.6)
    assert np.all(np.isfinite(sim["power_pct"]))
    assert np.all(np.isfinite(sim["T_fuel_C"]))


def test_day_sim_low_above_peak_is_clamped():
    """A night low above the peak collapses to a flat baseload day at the peak."""
    sim = simulate_lf_day(60, 90, 1.0)
    assert sim["min_power_pct"] > 40.0
    assert sim["daily_avg_pct"] == pytest.approx(60.0, abs=2.0)


# ── lifetime-aggregate impact (reduced average power on a fixed schedule) ──────

@pytest.fixture(scope="module")
def baseload_12yr():
    return compute_pwr_baseline_at_power(1.0, sim_years=12.0)


@pytest.fixture(scope="module")
def lf_12yr():
    frac = lf_weekly_average_frac(1.0, 0.5, LF_SCHEDULE_WEEKDAY)
    return compute_pwr_baseline_at_power(frac, sim_years=12.0)


def _energy_twh(bl):
    t_h = np.asarray(bl["t_years"]) * HOURS_PER_YEAR
    return float(np.trapezoid(np.asarray(bl["P_elec_MW"]), t_h)) / 1e6


def test_lf_lowers_lifetime_energy(baseload_12yr, lf_12yr):
    e_full = _energy_twh(baseload_12yr)
    e_lf = _energy_twh(lf_12yr)
    assert e_lf < e_full
    # Energy scales with weekly-average power on a fixed refuel schedule.
    assert e_lf / e_full == pytest.approx(0.866, abs=0.03)


def test_lf_lowers_eoc_burnup(baseload_12yr, lf_12yr):
    assert max(lf_12yr["delta_BU"]) < max(baseload_12yr["delta_BU"])


def test_lf_lowers_rpv_fluence(baseload_12yr, lf_12yr):
    assert lf_12yr["fluence"][-1] < baseload_12yr["fluence"][-1]
