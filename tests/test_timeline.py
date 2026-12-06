# tests/test_timeline.py — Phase 5 timescale zoom validation.
# Spec ref: Phase 5 validation box.
#   - Yr 30 month 6 → boron reflects ~30-yr cycle count (not year-1 BOC).
#   - Zoom to second → +20 pcm rod step shows kinetics physics (~10% power rise).

import numpy as np
import pytest

from cache.baseline import (
    compute_pwr_baseline,
    expected_cycle_at_years,
    interpolate_baseline,
)
from config import B_BOC, CYCLE_TOTAL_DAYS, IDX_N
from solvers.short_scale import build_steady_state, make_rod_step, run_pwr_short
from solvers.zoom import (
    Timescale,
    calendar_to_seconds,
    make_anchor,
    run_short_scale_at_anchor,
    timescale_from_zoom_level,
    window_half_width_years,
)

# Phase 5 validation anchor: year 30, month 6
TEST_YEAR = 30
TEST_MONTH = 6
TEST_DAY = 15
TEST_POWER_FRACTION = 0.14
STEP_TIME = 10.0
STEP_RHO = 20e-5


@pytest.fixture(scope="module")
def baseline_40yr():
    """40-year baseline — enough cycles for year-30 validation without full 60-yr cost."""
    return compute_pwr_baseline(sim_years=40.0, enable_materials=True, pts_per_day=1.0)


def test_timescale_mapping():
    """Zoom level labels map to the correct Timescale enum."""
    assert timescale_from_zoom_level("Year") == Timescale.YEARLY
    assert timescale_from_zoom_level("Month") == Timescale.MONTHLY
    assert timescale_from_zoom_level("Day") == Timescale.DAILY
    assert timescale_from_zoom_level("Hour") == Timescale.MESO
    assert timescale_from_zoom_level("Second") == Timescale.MICRO


def test_calendar_to_seconds_year_30_month_6():
    """Plant calendar converts consistently for the Phase-5 validation anchor."""
    t_s = calendar_to_seconds(TEST_YEAR, TEST_MONTH, TEST_DAY)
    assert t_s == (30 * 365 + (6 - 1) * 30 + (15 - 1)) * 86400


def test_anchor_micro_timescale():
    """Second-level zoom selects MICRO timescale."""
    anchor = make_anchor("Second", 30, 6, 15, 12, 0, 5)
    assert anchor.timescale == Timescale.MICRO
    assert anchor.second == 5


def test_boron_reflects_cycle_count_at_year_30_month_6(baseline_40yr):
    """
    Phase 5: boron at yr 30 month 6 must reflect many fuel cycles, not fresh BOC.

    At mid-cycle boron is below B_BOC; at BOC it equals B_BOC. In either case the
    interpolated value must differ from a hypothetical year-1 BOC-only snapshot and
    the cycle index must be >> 1.
    """
    t_years = calendar_to_seconds(TEST_YEAR, TEST_MONTH, TEST_DAY) / (365.25 * 86400.0)
    snap = interpolate_baseline(baseline_40yr, t_years)

    exp_cycle = expected_cycle_at_years(t_years)
    assert snap["cycle"] >= exp_cycle - 1, (
        f"cycle={snap['cycle']} expected ~{exp_cycle} at {t_years:.1f} yr"
    )
    assert snap["cycle"] >= 15, f"At 30 yr expected >=15 cycles, got {snap['cycle']}"

    # Not a fresh-core snapshot: either mid-cycle letdown or post-EOC near zero.
    assert snap["B"] <= B_BOC + 1.0, f"B={snap['B']:.0f} ppm exceeds BOC"
    year1_snap = interpolate_baseline(baseline_40yr, 0.5)
    assert abs(snap["B"] - year1_snap["B"]) > 1.0 or snap["cycle"] != year1_snap["cycle"], (
        "Boron at yr 30 should differ from year-1 conditions"
    )


def test_window_half_width_yearly():
    """YEARLY zoom uses a multi-year plot window."""
    assert window_half_width_years(Timescale.YEARLY) == 5.0


def test_window_half_width_all_timescales():
    """Every Timescale enum value has a defined baseline window width."""
    for ts in Timescale:
        assert window_half_width_years(ts) > 0.0


def test_rod_step_at_micro_zoom(baseline_40yr):
    """
    Phase 5: short-scale rod step at a late-life anchor shows kinetics (~10% rise).

    Long-scale boron and power fraction are frozen from the baseline snapshot.
    """
    t_years = calendar_to_seconds(TEST_YEAR, TEST_MONTH, TEST_DAY) / (365.25 * 86400.0)
    snap = interpolate_baseline(baseline_40yr, t_years)

    # Override to low power for the Phase-1/5 rod-step demonstration (gentler feedback).
    snap_low = dict(snap)
    snap_low["power_frac"] = TEST_POWER_FRACTION

    sol, _comps, _summary = run_short_scale_at_anchor(
        snap_low,
        duration_s=600.0,
        step_time_s=STEP_TIME,
        step_pcm=20.0,
    )

    y0, bias = build_steady_state(TEST_POWER_FRACTION, B_ppm=snap["B"])
    n0 = y0[IDX_N]
    ratio = sol.y[IDX_N, -1] / n0
    assert 1.06 < ratio < 1.14, (
        f"rod step at yr-30 anchor settled {ratio:.3f}x, expected ~1.10x"
    )

    # Confirm kinetics ran (not quasi-static): prompt jump visible just after step.
    rod = make_rod_step(STEP_TIME, STEP_RHO)
    t_eval = np.array([STEP_TIME + 0.05, 600.0])
    sol2 = run_pwr_short(
        (0.0, 600.0), y0, rho_ext_func=rod, rho_bias=bias, B_ppm=snap["B"], t_eval=t_eval
    )
    assert sol2.y[IDX_N, 0] > n0 * 1.01
