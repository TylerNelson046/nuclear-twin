# tests/test_strategic_aging_chart.py — Unit tests for ui/strategic_aging_chart.py
#
# Validates the pure-function helpers that prepare data for the 5-track chart.
# No Streamlit or Plotly rendering is called — purely tests data logic.

from __future__ import annotations

import numpy as np
import pytest

from config import (
    BU_EOC_CALIBRATED,
    CYCLE_DAYS,
    CYCLE_TOTAL_DAYS,
    OUTAGE_DAYS,
    PWR_LIFETIME_YEARS,
)
from ui.strategic_aging_chart import (
    _BORON_EOC_WARN_PPM,
    _CF_AMBER_PCT,
    _CF_GREEN_PCT,
    _LICENSE_EXT_YR,
    _LICENSE_ORIG_YR,
    _RPV_LIMIT_C,
    _RPV_WARN_C,
    _SURVEILLANCE_YEARS,
    _boron_color,
    _cf_bar_color,
    _compute_annual_cf,
    _detect_operating_periods,
    strategic_summary_df,
)


# ─── Fixtures ────────────────────────────────────────────────────────────────

def _mock_baseline(n_cycles: int = 3) -> dict:
    """
    Build a minimal synthetic baseline that mimics run_pwr_long output.
    Each cycle = CYCLE_DAYS at full power, then OUTAGE_DAYS at zero power.
    """
    cycle_total = int(CYCLE_TOTAL_DAYS)
    n_days = n_cycles * cycle_total
    t_days = np.arange(0, n_days, 1.0, dtype=float)  # 1 pt/day
    t_years = t_days / 365.25

    power_frac = np.ones(len(t_days))
    cycle_arr  = np.ones(len(t_days), dtype=int)
    B_arr      = np.ones(len(t_days)) * 1200.0
    dbtt_arr   = np.zeros(len(t_days))

    for c in range(n_cycles):
        start_d = c * cycle_total
        # Operating phase
        ops_end = start_d + int(CYCLE_DAYS)
        outage_end = start_d + cycle_total
        power_frac[ops_end:outage_end] = 0.0
        cycle_arr[start_d:outage_end] = c + 1
        # Boron linearly decreases during operating phase
        ops_idx = np.arange(start_d, ops_end)
        B_arr[ops_idx] = np.linspace(1200, 50, len(ops_idx))
        # Boron reset at next BOC
        if outage_end < len(B_arr):
            B_arr[outage_end] = 1200.0
        # ΔDBTT grows slowly
        dbtt_arr[start_d:outage_end] = (c + 1) * 8.0

    # delta_ox_um, eta_SG, P_elec_MW stubs
    return {
        "t_days":       t_days,
        "t_years":      t_years,
        "power_frac":   power_frac,
        "cycle":        cycle_arr,
        "B":            B_arr,
        "delta_DBTT":   dbtt_arr,
        "eta_SG":       np.full(len(t_days), 0.82),
        "P_elec_MW":    np.full(len(t_days), 1118.0),
        "delta_ox_um":  np.linspace(0, 60, len(t_days)),
        "delta_BU":     np.zeros(len(t_days)),
        "BU":           np.linspace(0, BU_EOC_CALIBRATED, len(t_days)),
        "fluence":      np.linspace(0, 1e19, len(t_days)),
        "n_cycles":     n_cycles,
        "sim_years":    t_years[-1],
        "CF":           0.95,
    }


# ─── _detect_operating_periods ────────────────────────────────────────────────

def test_detect_finds_n_cycles(tmp_path):
    """One operating block detected per fuel cycle."""
    bl = _mock_baseline(n_cycles=3)
    periods = _detect_operating_periods(bl)
    assert len(periods) == 3, (
        f"Expected 3 operating periods for 3 cycles, got {len(periods)}"
    )


def test_detect_periods_positive_duration():
    """Every detected period must have t_start < t_end."""
    bl = _mock_baseline(n_cycles=4)
    for t_start, t_end, _, _ in _detect_operating_periods(bl):
        assert t_start < t_end, f"Period start {t_start:.3f} >= end {t_end:.3f}"


def test_detect_mean_boron_in_range():
    """Mean boron in each operating period must be in [0, 1500] ppm."""
    bl = _mock_baseline(n_cycles=3)
    for _, _, mean_B, _ in _detect_operating_periods(bl):
        assert 0 <= mean_B <= 1500.0, f"mean_B {mean_B:.0f} out of [0, 1500] ppm"


def test_detect_cycle_numbers_ascending():
    """Detected cycle numbers must be strictly ascending (1, 2, 3, …)."""
    bl = _mock_baseline(n_cycles=4)
    cycles = [c for *_, c in _detect_operating_periods(bl)]
    assert cycles == sorted(set(cycles)), f"Cycle numbers not ascending: {cycles}"


def test_detect_outage_gaps_exist():
    """Each cycle's operating end must be before the next cycle's start."""
    bl = _mock_baseline(n_cycles=3)
    periods = _detect_operating_periods(bl)
    for i in range(len(periods) - 1):
        _, t_end_cur, _, _ = periods[i]
        t_start_nxt, *_ = periods[i + 1]
        assert t_end_cur < t_start_nxt, (
            f"No outage gap between cycle {i+1} end ({t_end_cur:.3f}) "
            f"and cycle {i+2} start ({t_start_nxt:.3f})"
        )


# ─── _compute_annual_cf ───────────────────────────────────────────────────────

def test_annual_cf_non_empty():
    """Annual CF list must not be empty for a multi-year baseline."""
    bl = _mock_baseline(n_cycles=4)
    cf = _compute_annual_cf(bl)
    assert len(cf) > 0


def test_annual_cf_values_in_percent_range():
    """All annual CF values must be in [0, 100] %."""
    bl = _mock_baseline(n_cycles=4)
    for yr, cf in _compute_annual_cf(bl):
        assert 0.0 <= cf <= 100.0, f"CF {cf:.2f}% out of [0,100] at year {yr}"


def test_annual_cf_years_ascending():
    """Year indices in annual CF must be strictly ascending."""
    bl = _mock_baseline(n_cycles=4)
    years = [yr for yr, _ in _compute_annual_cf(bl)]
    assert years == sorted(years), f"CF years not ascending: {years}"


def test_annual_cf_with_full_power_approaches_cycle_fraction():
    """
    At rated power (only outage reduces CF), annual CF should be roughly
    CYCLE_DAYS / CYCLE_TOTAL_DAYS ≈ 94.7 %.
    """
    bl = _mock_baseline(n_cycles=5)
    cf_list = [cf for yr, cf in _compute_annual_cf(bl)]
    mean_cf = float(np.nanmean(cf_list))
    expected = CYCLE_DAYS / CYCLE_TOTAL_DAYS * 100.0  # ~94.7 %
    # Allow ±10 % tolerance (years spanning two cycles will average differently)
    assert abs(mean_cf - expected) < 10.0, (
        f"Mean annual CF {mean_cf:.1f}% far from expected {expected:.1f}%"
    )


# ─── _boron_color ────────────────────────────────────────────────────────────

def test_boron_color_returns_rgba_string():
    """_boron_color must return a valid rgba(...) CSS string."""
    color = _boron_color(600.0)
    assert color.startswith("rgba("), f"Expected rgba string, got {color!r}"


def test_boron_color_distinct_for_boc_vs_eoc():
    """BOC (high B) and EOC (low B) must produce different colours."""
    col_boc = _boron_color(1200.0)
    col_eoc = _boron_color(10.0)
    assert col_boc != col_eoc, "BOC and EOC boron colours must differ"


def test_boron_color_clamps_negative():
    """Negative boron (unphysical) must not crash — same as 0 ppm."""
    assert _boron_color(-100.0) == _boron_color(0.0)


def test_boron_color_clamps_above_1200():
    """Boron above 1200 ppm must be clamped to the same colour as 1200 ppm."""
    assert _boron_color(2000.0) == _boron_color(1200.0)


# ─── _cf_bar_color ───────────────────────────────────────────────────────────

def test_cf_bar_color_green_above_threshold():
    """CF above 92 % → green bar."""
    assert _cf_bar_color(95.0) == "#3dd68c", "Expected green for CF > 92%"


def test_cf_bar_color_amber_in_middle():
    """CF between 85 % and 92 % → amber bar."""
    assert _cf_bar_color(88.0) == "#f3a033", "Expected amber for CF 85–92%"


def test_cf_bar_color_red_below_threshold():
    """CF below 85 % → red bar."""
    assert _cf_bar_color(80.0) == "#e74c3c", "Expected red for CF < 85%"


def test_cf_bar_color_boundary_green():
    """Exactly 92 % → green."""
    assert _cf_bar_color(92.0) == "#3dd68c"


def test_cf_bar_color_boundary_amber():
    """Exactly 85 % → amber."""
    assert _cf_bar_color(85.0) == "#f3a033"


# ─── strategic_summary_df ─────────────────────────────────────────────────────

def test_strategic_df_has_required_columns():
    """strategic_summary_df must include all five-track columns."""
    bl = _mock_baseline(n_cycles=4)
    df = strategic_summary_df(bl)
    required = ["t_years", "cycle", "B_ppm", "delta_DBTT_C", "eta_SG",
                "P_elec_MW", "cf_pct_annual", "delta_ox_um"]
    for col in required:
        assert col in df.columns, f"Missing column {col!r}"


def test_strategic_df_not_empty():
    """strategic_summary_df must produce at least one row."""
    bl = _mock_baseline(n_cycles=3)
    df = strategic_summary_df(bl)
    assert len(df) > 0


def test_strategic_df_t_years_ascending():
    """t_years column must be strictly ascending."""
    bl = _mock_baseline(n_cycles=4)
    df = strategic_summary_df(bl)
    diffs = df["t_years"].diff().dropna()
    assert (diffs >= 0).all(), "t_years must be non-decreasing"


def test_strategic_df_B_ppm_in_range():
    """Boron values must be in [0, 1500] ppm."""
    bl = _mock_baseline(n_cycles=4)
    df = strategic_summary_df(bl)
    assert df["B_ppm"].between(0, 1500).all(), "B_ppm must be in [0, 1500]"


# ─── Display constants (physics sanity) ───────────────────────────────────────

def test_boron_eoc_warn_positive():
    """EOC boron warning threshold must be positive."""
    assert _BORON_EOC_WARN_PPM > 0.0


def test_rpv_warn_below_limit():
    """ΔDBTT warning threshold must be below the limit."""
    assert _RPV_WARN_C < _RPV_LIMIT_C


def test_licence_original_below_extended():
    """Original licence must expire before extended licence."""
    assert _LICENSE_ORIG_YR < _LICENSE_EXT_YR


def test_licence_within_plant_lifetime():
    """Extended licence must not exceed PWR_LIFETIME_YEARS."""
    assert _LICENSE_EXT_YR <= PWR_LIFETIME_YEARS + 0.1


def test_cf_green_above_amber():
    """Green CF threshold must exceed amber threshold."""
    assert _CF_GREEN_PCT > _CF_AMBER_PCT


def test_surveillance_years_ascending():
    """Surveillance capsule pull years must be in ascending order."""
    assert list(_SURVEILLANCE_YEARS) == sorted(_SURVEILLANCE_YEARS)
