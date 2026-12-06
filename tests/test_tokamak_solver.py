# tests/test_tokamak_solver.py — Tokamak Steps T7-T10 gates: short-scale ODE, steady-state
# operating point, balance-of-plant, lifetime. Spec ref: TokamakSpec.md [T-15],[T-16],
# [T-17]..[T-20]; anchors A1,A2,A3,A5,A6,A7,A12,A13; invariants INV-T2,INV-T7,INV-T8,INV-T10.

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
from solvers.tokamak_long import run_tokamak_long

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


# ---------------- T10: lifetime [T-17]..[T-20] (A12, A13) ----------------

def test_iter_neutron_wall_loading():
    """T10 / A12: ITER first-wall neutron loading ~ 0.4-0.8 MW/m^2."""
    r = run_tokamak_long(ITER_KEY, years=5.0)
    assert 0.4 <= r["gamma_n"] <= 0.8, f"gamma_n={r['gamma_n']:.2f}"


def test_tritium_self_sufficiency(mono_years=10.0):
    """T10 / A13: TBR>1 -> inventory grows; TBR<1 -> not self-sufficient."""
    r_pos = run_tokamak_long(ITER_KEY, years=mono_years, TBR=1.08)
    r_neg = run_tokamak_long(ITER_KEY, years=mono_years, TBR=0.95)
    assert r_pos["tritium_self_sufficient"] is True
    assert r_neg["tritium_self_sufficient"] is False
    assert r_pos["t2_kg"][-1] > 0.0
    assert r_neg["t2_kg"][-1] <= 0.0


def test_damage_channels_monotone():
    """T10 [T-17],[T-18],[T-20]: fluence, dpa, magnet dose accumulate monotonically."""
    r = run_tokamak_long(ITER_KEY, years=20.0)
    for key in ("phi_n", "dpa", "d_mag", "e_elec"):
        arr = r[key]
        assert np.all(np.diff(arr) >= -1e-9), f"{key} not monotone"
    assert r["dpa"][-1] > 0.0


def test_sparc_higher_wall_loading_than_iter():
    """T10 [T-17]: compact SPARC has higher neutron wall loading than ITER."""
    ri = run_tokamak_long(ITER_KEY, years=5.0)
    rs = run_tokamak_long(SPARC_KEY, years=5.0)
    assert rs["gamma_n"] > ri["gamma_n"]
