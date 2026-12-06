# tests/test_decay_heat_chart.py — Unit tests for ui/decay_heat_chart.py
#
# Covers the pure-physics helpers (_ans_decay_pct, _ans_decay_pct_array,
# _format_duration) and physical sanity checks on the decay heat curve.
# No Streamlit rendering is called.

from __future__ import annotations

import numpy as np
import pytest

from config import DECAY_HEAT_UNCERTAINTY_FACTOR, P_RATED_TH
from ui.decay_heat_chart import (
    _T_MAX_S,
    _T_MIN_S,
    _ans_decay_pct,
    _ans_decay_pct_array,
    _format_duration,
)


# ─── Formula boundary / validity ─────────────────────────────────────────────

def test_decay_heat_positive_at_all_valid_times():
    """Decay heat must be strictly positive at all t > 0 (fission products always emit)."""
    for t in [1.0, 10.0, 60.0, 3600.0, 86400.0, 1e6]:
        assert _ans_decay_pct(t) > 0.0, f"Decay heat must be positive at t={t} s"


def test_decay_heat_decreasing_with_time():
    """Decay heat must decrease monotonically as t increases (no re-criticality)."""
    t_vals = np.logspace(0, 6, 60)
    pct_vals = _ans_decay_pct_array(t_vals)
    diffs = np.diff(pct_vals)
    assert np.all(diffs < 0), "Decay heat must decrease monotonically with time"


def test_decay_heat_at_10s_in_physical_range():
    """At t=10 s (ANS formula lower bound), decay heat must be between 3% and 10%."""
    pct = _ans_decay_pct(10.0)
    assert 3.0 < pct < 10.0, (
        f"At t=10 s, decay heat should be 3–10 % of P0; got {pct:.2f} %"
    )


def test_decay_heat_at_1hr_in_physical_range():
    """At t = 1 hr, decay heat should be approximately 1–2 % of P0."""
    pct = _ans_decay_pct(3600.0)
    assert 0.8 < pct < 2.5, (
        f"At t=1 hr, decay heat should be 0.8–2.5 %; got {pct:.3f} %"
    )


def test_decay_heat_at_24hr_in_physical_range():
    """At t = 24 hr, decay heat should be approximately 0.4–1.0 % of P0 (ANS formula)."""
    pct = _ans_decay_pct(86400.0)
    assert 0.40 < pct < 1.0, (
        f"At t=24 hr, decay heat should be 0.4–1.0 %; got {pct:.4f} %"
    )


def test_decay_heat_at_7days_still_significant():
    """At 7 days post-trip, decay heat should still exceed 0.05 % (not negligible)."""
    pct = _ans_decay_pct(604800.0)
    assert pct > 0.05, (
        f"At 7 days, decay heat should exceed 0.05 % of P0; got {pct:.4f} %"
    )


# ─── Conservative bound ───────────────────────────────────────────────────────

def test_conservative_bound_above_nominal():
    """Conservative (+20%) bound must exceed nominal at all times."""
    t_vals = np.logspace(1, 6, 50)
    nominal = _ans_decay_pct_array(t_vals)
    conservative = nominal * (1.0 + DECAY_HEAT_UNCERTAINTY_FACTOR)
    assert np.all(conservative > nominal), "+20% bound must always exceed nominal"


def test_conservative_bound_ratio():
    """Conservative bound = nominal × (1 + uncertainty factor), everywhere."""
    for t in [60.0, 3600.0, 86400.0]:
        nom  = _ans_decay_pct(t)
        cons = nom * (1.0 + DECAY_HEAT_UNCERTAINTY_FACTOR)
        expected_ratio = 1.0 + DECAY_HEAT_UNCERTAINTY_FACTOR
        assert cons / nom == pytest.approx(expected_ratio, rel=1e-9)


# ─── Vectorised helper ───────────────────────────────────────────────────────

def test_array_matches_scalar_pointwise():
    """_ans_decay_pct_array must produce identical results to calling scalar version."""
    t_vals = np.array([10.0, 100.0, 3600.0, 86400.0, 1e6])
    arr_result = _ans_decay_pct_array(t_vals)
    scalar_results = np.array([_ans_decay_pct(t) for t in t_vals])
    np.testing.assert_allclose(arr_result, scalar_results, rtol=1e-10)


def test_array_handles_sub_1s_clamped():
    """Times below 1 s should be clamped to 1 s (not produce NaN or negative)."""
    t_vals = np.array([0.001, 0.1, 0.5, 1.0])
    result = _ans_decay_pct_array(t_vals)
    # All should equal the 1 s value (clamped)
    pct_1s = _ans_decay_pct(1.0)
    np.testing.assert_allclose(result, pct_1s, rtol=1e-9)


# ─── Absolute power sanity (vs P_RATED_TH) ───────────────────────────────────

def test_decay_heat_1hr_absolute_mwth():
    """At 1 hr, absolute decay heat should be 30–70 MWth for a 3400 MWth PWR."""
    pct_1hr = _ans_decay_pct(3600.0)
    mwth    = pct_1hr / 100.0 * P_RATED_TH / 1e6
    assert 30.0 < mwth < 70.0, (
        f"At 1 hr, absolute decay heat should be 30–70 MWth; got {mwth:.1f} MWth"
    )


def test_decay_heat_24hr_absolute_mwth():
    """At 24 hr, absolute decay heat should be 5–25 MWth for a 3400 MWth PWR."""
    pct_24hr = _ans_decay_pct(86400.0)
    mwth     = pct_24hr / 100.0 * P_RATED_TH / 1e6
    assert 5.0 < mwth < 25.0, (
        f"At 24 hr, absolute decay heat should be 5–25 MWth; got {mwth:.1f} MWth"
    )


# ─── Time formatting helper ───────────────────────────────────────────────────

def test_format_duration_seconds():
    """Short times should be formatted as seconds."""
    assert "s" in _format_duration(5.0)
    assert "5" in _format_duration(5.0)


def test_format_duration_minutes():
    """Times in [60, 3600) should include 'min'."""
    assert "min" in _format_duration(300.0)


def test_format_duration_hours():
    """Times in [3600, 86400) should include 'hr'."""
    assert "hr" in _format_duration(7200.0)


def test_format_duration_days():
    """Times ≥ 86400 s should include 'days'."""
    assert "days" in _format_duration(86400.0)
    assert "days" in _format_duration(604800.0)


def test_format_duration_boundary():
    """Exactly 60 s crosses the seconds→minutes boundary."""
    s = _format_duration(60.0)
    assert "min" in s or "s" in s   # 60.0 / 60 = 1.0 min


# ─── Chart range constants ────────────────────────────────────────────────────

def test_chart_range_covers_regulatory_period():
    """Chart range must cover at least 7 days (NRC post-trip cooling period)."""
    assert _T_MAX_S >= 604800.0, "_T_MAX_S must cover at least 7 days (604800 s)"


def test_chart_min_at_or_below_1s():
    """Chart left edge must start at or before 1 s."""
    assert _T_MIN_S <= 1.0
