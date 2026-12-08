# tests/test_tokamak_solver.py — Tokamak Steps T7-T9 gates: short-scale ODE, steady-state
# operating point, balance-of-plant. Lifetime (T10) excised Phase 6.4.
# Spec ref: TokamakSpec.md [T-15],[T-16].

import numpy as np
import pytest

import config as c
from physics.tokamak import plant, power_balance
from solvers.tokamak_short import (
    build_initial_state,
    make_aux_step,
    reference_drivers,
    run_tokamak_short,
    solve_operating_point,
)

ITER_KEY = c.TOK_MACHINE_ITER
SPARC_KEY = c.TOK_MACHINE_SPARC


# ---------------- T7: short-scale ODE + self-limiting (A5) ----------------

def test_short_solve_success_and_radau():
    """T7 / INV-T8: short-scale integration succeeds with Radau; state stays finite/positive."""
    drv = reference_drivers(ITER_KEY)
    sol = run_tokamak_short(drv, t_end_s=60.0)
    assert sol.success
    assert np.all(np.isfinite(sol.y))
    assert np.all(sol.y[0] >= 0.0)   # W >= 0
    assert np.all(sol.y[1] >= 0.0)   # n_He >= 0


def test_self_limiting_burn_no_runaway():
    """T7 / A5: a P_aux step drives W up to a settled point (power degradation self-limits)."""
    drv = reference_drivers(ITER_KEY)
    y0 = build_initial_state(drv, T0_keV=6.0)
    step = make_aux_step(5.0, 30.0, 70.0)
    sol = run_tokamak_short(drv, y0=y0, t_end_s=90.0, p_aux_func=step)
    assert sol.success
    W = sol.y[0]
    # settles: last 10% of the trace is nearly flat (no runaway, no collapse)
    tail = W[int(0.9 * len(W)):]
    assert tail.max() > 0.0
    assert (tail.max() - tail.min()) / tail.mean() < 0.02


# ---------------- T8: steady-state operating point (anchors A1,A2,A3,A6,A7) ----------------

def test_iter_operating_point_anchors():
    """T8 / A1,A2,A3: ITER reference point Q~10, P_fus~500 MW, tau_E~3.7 s."""
    d = solve_operating_point(reference_drivers(ITER_KEY))
    assert 400e6 <= d.P_fus <= 600e6, f"P_fus={d.P_fus/1e6:.0f} MW"       # A1
    assert 8.0 <= d.Q <= 12.0, f"Q={d.Q:.1f}"                             # A2
    assert 3.0 <= d.tau_E <= 4.3, f"tau_E={d.tau_E:.2f}"                  # A3


def test_sparc_operating_point_anchors():
    """T8 / A6,A7: SPARC reference point Q~11, P_fus~140 MW."""
    d = solve_operating_point(reference_drivers(SPARC_KEY))
    assert 100e6 <= d.P_fus <= 180e6, f"P_fus={d.P_fus/1e6:.0f} MW"       # A7
    assert 8.0 <= d.Q <= 14.0, f"Q={d.Q:.1f}"                            # A6


def test_operating_point_power_balance_closes():
    """T8 / INV-T2: at steady state P_aux + P_alpha = P_brem + P_loss (dW/dt -> 0)."""
    d = solve_operating_point(reference_drivers(ITER_KEY))
    lhs = d.P_aux + d.P_alpha
    rhs = d.P_brem + d.P_loss
    assert lhs == pytest.approx(rhs, rel=2e-3)
    assert abs(d.dW_dt) / d.P_fus < 2e-3


def test_higher_Paux_gives_hotter_plasma():
    """T8 [T-15]: more auxiliary heating -> higher settled temperature (physical monotonicity)."""
    drv = reference_drivers(ITER_KEY)
    lo = solve_operating_point(drv._replace(P_aux_MW=30.0)) if hasattr(drv, "_replace") else None
    from dataclasses import replace
    d_lo = solve_operating_point(replace(drv, P_aux_MW=30.0))
    d_hi = solve_operating_point(replace(drv, P_aux_MW=70.0))
    assert d_hi.T_keV > d_lo.T_keV


def test_compare_machines_independent():
    """INV-T10: ITER and SPARC operating points are independent (only machine constants differ)."""
    di = solve_operating_point(reference_drivers(ITER_KEY))
    ds = solve_operating_point(reference_drivers(SPARC_KEY))
    assert di.P_fus != ds.P_fus
    assert di.q95 != ds.q95


# ---------------- T9: balance of plant [T-16] ----------------

def test_plant_engineering_gain():
    """T9 [T-16]: Q_eng = P_electric / P_recirc; scales as expected."""
    d = solve_operating_point(reference_drivers(ITER_KEY))
    bop = plant.plant_output(d.P_fus, d.P_aux, d.P_brem)
    assert bop.P_electric > 0.0
    assert bop.P_recirc == pytest.approx(d.P_aux / c.ETA_AUX_TOK, rel=1e-9)
    assert bop.Q_eng > 0.0


