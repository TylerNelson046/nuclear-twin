# tests/test_xenon_transient_chart.py — Unit tests for ui/xenon_transient_chart.py
#
# Validates the Bateman ODE integration and physics helpers independently of
# any Streamlit rendering.  No st.* calls are made.
#
# Key physics checks:
#   - Steady State: concentrations stay at equilibrium (flat lines)
#   - Post-Shutdown: Xe rises above equilibrium (iodine pit), peaks ~6-15 h,
#     then decays; Sm-149 monotonically builds (stable nuclide, no decay term)
#   - Load Follow: Xe rises during power reduction, swings above equilibrium
#   - Normalization: all traces start at 1.0 (initial equilibrium at rated power)

from __future__ import annotations

import numpy as np
import pytest

from config import (
    K_SM,
    K_XE,
    RATED_FLUX,
    ROD_WORTH_TOTAL_PCM,
)
from models.pwr.samarium import samarium_equilibrium
from models.pwr.xenon import xenon_equilibrium
from physics.transient import (
    _phi_load_follow,
    _phi_post_shutdown,
    _phi_steady,
)
from ui.xenon_transient_chart import (
    _LF,
    _POST,
    _SS,
    _eq_at_rated,
    _solve_bateman,
)


# ─── Equilibrium helper ───────────────────────────────────────────────────────

def test_eq_at_rated_keys():
    """_eq_at_rated must return all four nuclide equilibrium densities."""
    eq = _eq_at_rated()
    for key in ("I_eq", "Xe_eq", "Pm_eq", "Sm_eq"):
        assert key in eq, f"Missing key {key!r}"


def test_eq_at_rated_values_positive():
    """All equilibrium densities must be strictly positive."""
    eq = _eq_at_rated()
    for key, val in eq.items():
        assert val > 0.0, f"{key} must be positive, got {val}"


def test_xe_eq_matches_model():
    """_eq_at_rated Xe_eq must agree with models/pwr/xenon.xenon_equilibrium."""
    eq = _eq_at_rated()
    xe_ref = xenon_equilibrium(RATED_FLUX)
    assert eq["Xe_eq"] == pytest.approx(xe_ref, rel=1e-9)


def test_sm_eq_matches_model():
    """_eq_at_rated Sm_eq must agree with models/pwr/samarium.samarium_equilibrium."""
    eq = _eq_at_rated()
    sm_ref = samarium_equilibrium()
    assert eq["Sm_eq"] == pytest.approx(sm_ref, rel=1e-9)


# ─── Flux profile functions ───────────────────────────────────────────────────

def test_phi_steady_is_rated():
    """Steady-State flux must equal RATED_FLUX at all times."""
    for t in [0.0, 3600.0, 86400.0]:
        assert _phi_steady(t) == pytest.approx(float(RATED_FLUX), rel=1e-9)


def test_phi_post_shutdown_is_zero():
    """Post-Shutdown flux must be exactly zero at all times."""
    for t in [0.0, 1.0, 1e6]:
        assert _phi_post_shutdown(t) == 0.0


def test_phi_load_follow_ranges():
    """Load-Follow flux must be within [50 %, 100 %] of rated at all times."""
    t_h_vals = np.linspace(0, 72, 200)
    for t_h in t_h_vals:
        phi = _phi_load_follow(t_h * 3600.0)
        assert float(RATED_FLUX) * 0.50 <= phi <= float(RATED_FLUX) * 1.001, (
            f"phi out of [50%,100%] at t={t_h:.1f}h: {phi:.3e}"
        )


# ─── ODE: Steady State ────────────────────────────────────────────────────────

def test_steady_state_concentrations_stay_at_equilibrium():
    """In Steady State all nuclides must remain at equilibrium (normalized = 1.0)."""
    data = _solve_bateman(_SS, t_end_h=24.0)
    eq   = _eq_at_rated()
    # Tolerance: ODE numerical drift expected < 0.1 % over 24 h
    np.testing.assert_allclose(data["I"],  eq["I_eq"],  rtol=1e-3, err_msg="I drifts from eq")
    np.testing.assert_allclose(data["Xe"], eq["Xe_eq"], rtol=1e-3, err_msg="Xe drifts from eq")
    np.testing.assert_allclose(data["Sm"], eq["Sm_eq"], rtol=1e-3, err_msg="Sm drifts from eq")


def test_steady_state_time_array_starts_at_zero():
    """First element of t_h must be 0."""
    data = _solve_bateman(_SS, t_end_h=24.0)
    assert float(data["t_h"][0]) == pytest.approx(0.0, abs=1e-9)


def test_steady_state_time_array_ends_at_t_end():
    """Last element of t_h must equal the requested t_end_h."""
    t_end = 48.0
    data = _solve_bateman(_SS, t_end_h=t_end)
    assert float(data["t_h"][-1]) == pytest.approx(t_end, rel=1e-4)


# ─── ODE: Post-Shutdown ───────────────────────────────────────────────────────

def test_post_shutdown_xe_rises_above_equilibrium():
    """Post-Shutdown: Xe must rise ABOVE its rated-power equilibrium (iodine pit)."""
    data = _solve_bateman(_POST, t_end_h=72.0)
    eq   = _eq_at_rated()
    xe_max = float(np.max(data["Xe"]))
    assert xe_max > eq["Xe_eq"], (
        f"Post-shutdown Xe ({xe_max:.3e}) must exceed rated equilibrium ({eq['Xe_eq']:.3e})"
    )


def test_post_shutdown_xe_peak_time():
    """Post-Shutdown Xe peak must occur between 6 h and 20 h (iodine pit window)."""
    data = _solve_bateman(_POST, t_end_h=72.0)
    peak_idx = int(np.argmax(data["Xe"]))
    t_peak_h = float(data["t_h"][peak_idx])
    assert 6.0 <= t_peak_h <= 20.0, (
        f"Xe peak at {t_peak_h:.1f} h — expected 6–20 h (iodine pit)"
    )


def test_post_shutdown_xe_decays_after_peak():
    """Post-Shutdown: Xe must fall monotonically after the peak."""
    data = _solve_bateman(_POST, t_end_h=72.0)
    peak_idx = int(np.argmax(data["Xe"]))
    xe_after_peak = data["Xe"][peak_idx:]
    diffs = np.diff(xe_after_peak)
    assert np.all(diffs <= 0.0), "Xe must decrease monotonically after peak"


def test_post_shutdown_iodine_decays_monotonically():
    """Post-Shutdown: I-135 must decay monotonically from t=0 (no production at phi=0)."""
    data = _solve_bateman(_POST, t_end_h=72.0)
    diffs = np.diff(data["I"])
    assert np.all(diffs <= 1e-3 * float(data["I"][0])), (
        "I-135 must decay monotonically post-shutdown"
    )


def test_post_shutdown_sm_monotonically_builds():
    """Sm-149 is STABLE: must never decrease when phi=0. CLAUDE.md §5.5."""
    data = _solve_bateman(_POST, t_end_h=72.0)
    diffs = np.diff(data["Sm"])
    # Numerical tolerance: small negative diffs (< 0.01 %) are acceptable
    assert np.all(diffs >= -1e-4 * float(data["Sm"][0])), (
        "Sm-149 must not decrease post-shutdown — it is a stable nuclide"
    )


def test_post_shutdown_xe_drops_below_initial_by_72h():
    """By 72 h post-shutdown, Xe should be well below its rated-power equilibrium."""
    data = _solve_bateman(_POST, t_end_h=72.0)
    eq   = _eq_at_rated()
    xe_final = float(data["Xe"][-1])
    assert xe_final < eq["Xe_eq"], (
        f"At 72 h post-shutdown, Xe ({xe_final:.3e}) should be below rated eq ({eq['Xe_eq']:.3e})"
    )


def test_post_shutdown_initial_normalization_is_one():
    """All normalized concentrations must equal 1.0 at t=0."""
    data = _solve_bateman(_POST, t_end_h=72.0)
    eq   = _eq_at_rated()
    assert data["I"][0]  / eq["I_eq"]  == pytest.approx(1.0, rel=1e-4)
    assert data["Xe"][0] / eq["Xe_eq"] == pytest.approx(1.0, rel=1e-4)
    assert data["Sm"][0] / eq["Sm_eq"] == pytest.approx(1.0, rel=1e-4)


# ─── ODE: Load Follow ─────────────────────────────────────────────────────────

def test_load_follow_xe_rises_during_power_reduction():
    """During power reduction (6–18 h), Xe should rise above its initial equilibrium."""
    data = _solve_bateman(_LF, t_end_h=72.0)
    eq   = _eq_at_rated()
    # Check at t ≈ 15 h (during 50% power phase)
    idx_15h = int(np.argmin(np.abs(data["t_h"] - 15.0)))
    xe_at_15h = float(data["Xe"][idx_15h])
    assert xe_at_15h > eq["Xe_eq"], (
        f"During load follow, Xe at 15 h ({xe_at_15h:.3e}) should exceed rated eq ({eq['Xe_eq']:.3e})"
    )


def test_load_follow_xe_swings_exist():
    """Load Follow: Xe must show both above-equilibrium and below-equilibrium values."""
    data = _solve_bateman(_LF, t_end_h=72.0)
    eq   = _eq_at_rated()
    xe_norm = data["Xe"] / eq["Xe_eq"]
    assert np.any(xe_norm > 1.01), "Xe must go above rated equilibrium during load follow"
    assert np.any(xe_norm < 0.99), "Xe must go below rated equilibrium during load follow recovery"


def test_load_follow_initial_normalization():
    """Load Follow: normalized concentrations must all be 1.0 at t=0."""
    data = _solve_bateman(_LF, t_end_h=72.0)
    eq   = _eq_at_rated()
    assert data["I"][0]  / eq["I_eq"]  == pytest.approx(1.0, rel=1e-4)
    assert data["Xe"][0] / eq["Xe_eq"] == pytest.approx(1.0, rel=1e-4)


# ─── Reactivity worth sanity ──────────────────────────────────────────────────

def test_post_shutdown_xe_reactivity_at_peak_exceeds_eq():
    """Peak post-shutdown Xe reactivity must be more negative than equilibrium worth."""
    data    = _solve_bateman(_POST, t_end_h=72.0)
    eq      = _eq_at_rated()
    rho_eq  = -K_XE * eq["Xe_eq"] * 1e5        # negative
    rho_peak = float(np.min(-K_XE * data["Xe"] * 1e5))   # most negative
    assert rho_peak < rho_eq, (
        f"Post-shutdown Xe peak reactivity ({rho_peak:.0f} pcm) must be more negative "
        f"than equilibrium ({rho_eq:.0f} pcm)"
    )


def test_xe_reactivity_negative_at_all_times():
    """Xe-135 reactivity must always be ≤ 0 (it is a pure absorber)."""
    data = _solve_bateman(_POST, t_end_h=72.0)
    rho_Xe = -K_XE * data["Xe"] * 1e5
    assert np.all(rho_Xe <= 0.0), "Xe reactivity must be non-positive"


def test_sm_reactivity_negative_at_all_times():
    """Sm-149 reactivity must always be ≤ 0 (it is a pure absorber)."""
    data = _solve_bateman(_POST, t_end_h=72.0)
    rho_Sm = -K_SM * data["Sm"] * 1e5
    assert np.all(rho_Sm <= 0.0), "Sm reactivity must be non-positive"
