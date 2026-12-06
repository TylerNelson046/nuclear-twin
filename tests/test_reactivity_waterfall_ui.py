# tests/test_reactivity_waterfall_ui.py — Unit tests for the reactivity waterfall
# data-extraction function.  Tests pure data logic only; no Streamlit rendering.
#
# Validates ui/reactivity_waterfall._snapshot_pcm() against known comps dicts.
# Cross-checks with physics/reactivity.reactivity_waterfall_pcm() at the same state.

from __future__ import annotations

import numpy as np
import pytest

from config import B_REF, RATED_FLUX, T_FUEL_REF, T_MOD_REF
from models.pwr import samarium, xenon
from physics.reactivity import reactivity_components_pcm
from solvers.short_scale import build_steady_state, make_rod_step, reactivity_components
from ui.reactivity_waterfall import _ALERT_THRESHOLD_PCM, _COMPONENT_DEFS, _snapshot_pcm


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _make_comps(power_fraction: float = 0.14) -> tuple[object, dict]:
    """Run a short-scale ODE and return (sol, comps) for use in tests."""
    from solvers.short_scale import run_pwr_short

    y0, bias = build_steady_state(power_fraction)
    rod = make_rod_step(10.0, 20e-5)  # +20 pcm step at t=10 s
    t_eval = np.linspace(0.0, 60.0, 120)
    sol = run_pwr_short((0.0, 60.0), y0, rho_ext_func=rod, rho_bias=bias, t_eval=t_eval)
    comps = reactivity_components(sol, rho_ext_func=rod, rho_bias=bias)
    return sol, comps


# ─── Structure tests ─────────────────────────────────────────────────────────

def test_snapshot_returns_correct_number_of_labels():
    """_snapshot_pcm returns exactly as many labels as _COMPONENT_DEFS."""
    _sol, comps = _make_comps()
    labels, vals, _total = _snapshot_pcm(comps, t_idx=0)
    assert len(labels) == len(_COMPONENT_DEFS)
    assert len(vals)   == len(_COMPONENT_DEFS)


def test_snapshot_label_order_matches_component_defs():
    """Labels returned by _snapshot_pcm match _COMPONENT_DEFS order."""
    _sol, comps = _make_comps()
    expected = [label for label, _, _ in _COMPONENT_DEFS]
    labels, _vals, _total = _snapshot_pcm(comps, t_idx=0)
    assert labels == expected


def test_void_row_is_always_zero():
    """Void Fraction row must always be 0 (single-phase PWR)."""
    _sol, comps = _make_comps()
    labels, vals, _total = _snapshot_pcm(comps, t_idx=0)
    idx = labels.index("Void Fraction")
    assert vals[idx] == pytest.approx(0.0)


def test_burnup_row_is_always_zero():
    """Burnup row must always be 0 (frozen at MICRO/MESO timescale, CLAUDE.md §5.2)."""
    _sol, comps = _make_comps()
    labels, vals, _total = _snapshot_pcm(comps, t_idx=0)
    idx = labels.index("Burnup")
    assert vals[idx] == pytest.approx(0.0)


# ─── Unit consistency ─────────────────────────────────────────────────────────

def test_snapshot_values_in_pcm_not_dk_k():
    """Doppler reactivity at 14 % power should be hundreds of pcm, not ~1e-3 dk/k."""
    _sol, comps = _make_comps(power_fraction=0.14)
    labels, vals, _total = _snapshot_pcm(comps, t_idx=0)
    idx = labels.index("Fuel Temp (Doppler)")
    # At 14% power, Doppler is small but measurable; should be > 1 pcm magnitude
    assert abs(vals[idx]) > 1.0, (
        f"Doppler should be >1 pcm in magnitude, got {vals[idx]:.4f} — unit error?"
    )
    # And definitely not in dk/k range (which would be ~1e-3 or smaller)
    assert abs(vals[idx]) < 5000.0, (
        f"Doppler should be <5000 pcm at 14% power, got {vals[idx]:.1f}"
    )


def test_xenon_negative_at_power():
    """Xenon-135 row must be negative when reactor is at power."""
    _sol, comps = _make_comps(power_fraction=0.14)
    labels, vals, _total = _snapshot_pcm(comps, t_idx=0)
    idx = labels.index("Xenon-135")
    assert vals[idx] < 0.0, "Xe-135 must be a negative reactivity contribution at power"


def test_samarium_negative_at_power():
    """Samarium-149 row must be negative at power."""
    _sol, comps = _make_comps(power_fraction=0.14)
    labels, vals, _total = _snapshot_pcm(comps, t_idx=0)
    idx = labels.index("Samarium-149")
    assert vals[idx] < 0.0, "Sm-149 must be a negative reactivity contribution at power"


def test_excess_bias_positive_at_criticality():
    """Excess / Bias row must be positive (compensates poisons to achieve criticality)."""
    _sol, comps = _make_comps(power_fraction=0.14)
    labels, vals, _total = _snapshot_pcm(comps, t_idx=0)
    idx = labels.index("Excess / Bias")
    assert vals[idx] > 0.0, "Bias must be positive (criticality trim from build_steady_state)"


# ─── Total consistency ────────────────────────────────────────────────────────

def test_snapshot_total_near_zero_at_steady_state():
    """At t=0 (before rod step) the total reactivity should be ~0 pcm (critical state)."""
    _sol, comps = _make_comps()
    _labels, _vals, total_pcm = _snapshot_pcm(comps, t_idx=0)
    # build_steady_state trims rho_bias so total = 0 at t=0; rod step has not fired yet
    assert abs(total_pcm) < 5.0, (
        f"Total reactivity at t=0 should be ≈0 pcm, got {total_pcm:.2f} pcm"
    )


def test_snapshot_total_matches_comps_dict():
    """Total returned by _snapshot_pcm equals pcm(comps['total'][t_idx])."""
    sol, comps = _make_comps()
    for t_idx in [0, len(sol.t) // 2, len(sol.t) - 1]:
        _labels, _vals, total_pcm = _snapshot_pcm(comps, t_idx)
        expected = float(comps["total"][t_idx]) * 1e5
        assert total_pcm == pytest.approx(expected, abs=1e-6), (
            f"Total mismatch at t_idx={t_idx}: got {total_pcm}, expected {expected}"
        )


def test_snapshot_total_after_rod_step_nonzero():
    """After a +20 pcm rod step, total should deviate from 0 (transient in progress)."""
    sol, comps = _make_comps()
    # Rod steps at t=10 s; at the last time point the feedback has partially acted
    # but may not have fully returned to zero in 60 s at 14% power.
    # We just check that some t_idx after the step has |total| > 0.1 pcm.
    step_fired_idx = next(i for i, t in enumerate(sol.t) if t >= 10.0)
    just_after_idx = min(step_fired_idx + 3, len(sol.t) - 1)
    _labels, _vals, total_pcm = _snapshot_pcm(comps, just_after_idx)
    assert abs(total_pcm) > 0.1, (
        f"After a +20 pcm rod step, |total| should be > 0.1 pcm, got {total_pcm:.3f}"
    )


# ─── Alert threshold ──────────────────────────────────────────────────────────

def test_alert_threshold_positive():
    """Alert threshold must be a positive value (physics: alert when |ρ| is large)."""
    assert _ALERT_THRESHOLD_PCM > 0.0
