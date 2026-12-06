# tests/test_msr_transient.py — MSR Steps M6-M7 gates: coupled solve + off-gas xenon.
# Spec ref: MSRSpec.md [M-1]..[M-9]; anchors A5 (self-limiting), A6 (Xe suppression); INV-M5.

import numpy as np
import pytest

import config as c
from physics.msr import xenon
from solvers import msr_short as ms

ENRICHED = c.MSR_FUEL_CYCLE_ENRICHED_U


# ---------- Step M6: coupled solve, self-limiting excursion (A5) ----------

def test_steady_state_holds():
    """M6: an unperturbed critical steady state stays put (n≈1, T≈ref) over 60 s."""
    y0, bias = ms.build_steady_state_msr(power_fraction=1.0)
    sol = ms.run_msr_short((0.0, 60.0), y0, rho_bias=bias)
    assert sol.success
    n = sol.y[c.MSR_IDX_N]
    assert np.max(np.abs(n - 1.0)) < 0.02                     # power holds within 2%
    Tf = sol.y[c.MSR_IDX_TFUEL]
    assert np.max(np.abs(Tf - c.T_FUEL_REF_MSR)) < 2.0        # fuel temp holds near reference


def test_reactivity_insertion_self_limits_A5():
    """A5/INV-M3: a +150 pcm insertion causes a BOUNDED excursion that settles (self-limiting)."""
    y0, bias = ms.build_steady_state_msr(power_fraction=1.0)
    rod = ms.make_rod_step(t_step_s=1.0, delta_rho=150e-5)
    t_eval = np.linspace(0.0, 120.0, 600)
    sol = ms.run_msr_short((0.0, 120.0), y0, rho_ext_func=rod, rho_bias=bias, t_eval=t_eval)
    assert sol.success
    n = sol.y[c.MSR_IDX_N]
    Tf = sol.y[c.MSR_IDX_TFUEL]
    n_peak = float(np.max(n))
    n_final = float(n[-1])
    # excursion happened, stayed bounded (no runaway), and the prompt fuel feedback pulled it back
    assert 1.0 < n_peak < 3.0                                  # bounded prompt jump, not a runaway
    assert n_final < n_peak                                     # settles back down
    assert Tf[-1] > Tf[0] + 1.0                                 # fuel heated → negative feedback engaged


def test_pump_trip_recovers_beta_eff():
    """M6: tripping the pump (f_flow→0) recovers β_eff (returns circulation-lost precursors)."""
    y0, bias = ms.build_steady_state_msr(power_fraction=1.0)
    # flow decays from 1 → 0 over ~10 s (pump coastdown)
    coast = lambda t: float(np.exp(-t / 5.0))
    sol = ms.run_msr_short((0.0, 60.0), y0, rho_bias=bias, flow_frac_func=coast)
    assert sol.success
    # returning precursors add positive reactivity → a mild power rise then re-settle; bounded
    n = sol.y[c.MSR_IDX_N]
    assert np.all(np.isfinite(n)) and float(np.max(n)) < 3.0


# ---------- Step M7: off-gas xenon suppression (A6, INV-M5) ----------

def test_xenon_worth_suppressed_nominal_A6():
    """A6: nominal off-gas stripping gives Xe worth ≪ PWR (~-2500 pcm), in the MSRE band."""
    phi = xenon.flux(1.0)
    xe = xenon.xenon_equilibrium(phi)                          # nominal strip
    rho = xenon.xenon_reactivity(xe) * 1e5                     # pcm
    assert -700.0 < rho < -250.0                               # MSRE observed band ~0.3-0.7%


def test_xenon_worth_recovers_pwr_without_strip_A6():
    """A6: with ε_strip=0 the Xe worth returns to the PWR-like value (~-2500 pcm)."""
    phi = xenon.flux(1.0)
    xe = xenon.xenon_equilibrium(phi, eps_strip=0.0)
    rho = xenon.xenon_reactivity(xe) * 1e5
    assert rho < -2000.0
    # stripping must strongly reduce the worth
    xe_strip = xenon.xenon_equilibrium(phi, eps_strip=1.0)
    assert abs(xenon.xenon_reactivity(xe_strip)) < 0.3 * abs(xenon.xenon_reactivity(xe))


def test_strip_is_sink_only_INV_M5():
    """INV-M5: the strip term only removes Xe (never a source) — more strip ⇒ less Xe."""
    phi = xenon.flux(1.0)
    xe_lo = xenon.xenon_equilibrium(phi, eps_strip=0.0)
    xe_hi = xenon.xenon_equilibrium(phi, eps_strip=1.0)
    assert xe_hi < xe_lo
