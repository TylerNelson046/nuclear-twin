# tests/test_msr_thermal.py — MSR Steps M4-M5 gates: feedback + thermal.
# Spec ref: MSRSpec.md [M-5],[M-6],[M-7],[M-8]; anchors A3/A5; invariant INV-M3.

import pytest

import config as c
from physics.msr import feedback as fb
from physics.msr import thermal as th


# ---------- Step M4: feedback (INV-M3, A5) ----------

def test_fuel_feedback_prompt_negative():
    """[M-5]/INV-M3: fuel-salt feedback is negative for T>ref, zero at ref, linear."""
    assert fb.fuel_salt_feedback(c.T_FUEL_REF_MSR) == pytest.approx(0.0)
    assert fb.fuel_salt_feedback(c.T_FUEL_REF_MSR + 10.0) < 0.0
    assert fb.fuel_salt_feedback(c.T_FUEL_REF_MSR - 10.0) > 0.0
    # magnitude matches α_fuel
    assert fb.fuel_salt_feedback(c.T_FUEL_REF_MSR + 10.0) == pytest.approx(c.ALPHA_FUEL_MSR * 10.0)


def test_fuel_feedback_dominates_graphite():
    """[M-5]>[M-6]: prompt fuel coefficient is stronger than the graphite coefficient."""
    assert abs(c.ALPHA_FUEL_MSR) > abs(c.ALPHA_GRAPH_MSR)


def test_total_reactivity_sum():
    """[M-7]: total reactivity is the plain sum of contributions."""
    r = fb.total_reactivity(1e-4, -2e-4, -1e-4, -5e-5, -1e-5, 3e-5)
    assert r == pytest.approx(1e-4 - 2e-4 - 1e-4 - 5e-5 - 1e-5 + 3e-5)


# ---------- Step M5: thermal (A3) ----------

def test_rated_delta_t_steady_A3():
    """A3: at a constructed steady state, core ΔT = T_fuel − T_hx ≈ 28 degC and derivatives → 0."""
    P = c.P_RATED_MSR_TH
    dT_core = P / (c.MDOT_SALT_MSR * c.CP_SALT_MSR)          # ≈ 28 degC
    T_fuel = c.T_FUEL_REF_MSR
    T_hx = T_fuel - dT_core
    T_graph = T_fuel + c.GAMMA_GRAPH_HEAT_MSR * P * c.R_FG_MSR  # graphite sits slightly hotter
    dTf, dTg, dTh = th.thermal_derivatives(T_fuel, T_graph, T_hx, P, Q_secondary_W=P, f_flow=1.0)
    assert 24.0 <= dT_core <= 32.0
    assert dTf == pytest.approx(0.0, abs=1e-6)
    assert dTg == pytest.approx(0.0, abs=1e-6)
    assert dTh == pytest.approx(0.0, abs=1e-6)


def test_power_increase_heats_fuel():
    """[M-8a]: raising fission power above the load heats the fuel salt."""
    P = c.P_RATED_MSR_TH
    T_fuel = c.T_FUEL_REF_MSR
    T_hx = T_fuel - P / (c.MDOT_SALT_MSR * c.CP_SALT_MSR)
    T_graph = T_fuel + c.GAMMA_GRAPH_HEAT_MSR * P * c.R_FG_MSR
    dTf, _, _ = th.thermal_derivatives(T_fuel, T_graph, T_hx, 1.1 * P, Q_secondary_W=P, f_flow=1.0)
    assert dTf > 0.0


def test_fission_power_scales_with_n():
    """[M-8]: fission power is linear in the power fraction n."""
    assert th.fission_power(0.5) == pytest.approx(0.5 * c.P_RATED_MSR_TH)
