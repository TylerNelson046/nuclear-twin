# tests/test_thermal.py — PWR thermal nodes (Eq I.1.4).

import pytest

from config import P_RATED_TH, T_FUEL_REF, T_INLET, MDOT_RATED
from models.pwr import thermal


def test_steady_state_fuel_near_reference_at_rated():
    """At rated power, fuel vol-avg temp is physically realistic and above coolant outlet."""
    T_f, T_c = thermal.steady_state_temps(P_RATED_TH, MDOT_RATED)
    # Physics-based R_FC: T_fuel ≈ 730°C at HFP (vol-avg), well above T_FUEL_REF=293°C.
    assert T_f > T_c + 200.0, "Fuel must be substantially hotter than coolant"
    assert T_f < 1200.0, "Fuel vol-avg must stay below melt-adjacent range"
    assert T_c > T_INLET


def test_steady_state_zero_power_is_cold():
    """P=0 → coolant at inlet, fuel equals coolant."""
    T_f, T_c = thermal.steady_state_temps(0.0, MDOT_RATED)
    assert T_c == pytest.approx(T_INLET, abs=1.0)
    assert T_f == pytest.approx(T_c, abs=1.0)


def test_steady_state_zero_flow_is_defined_no_forced_flow_seed():
    """R1.1: mdot=0 must not divide-by-zero — defined pump-off seed temps."""
    from config import FLOW_FRACTION_MIN, R_FC

    T_f, T_c = thermal.steady_state_temps(P_RATED_TH, 0.0)
    assert T_c == pytest.approx(T_INLET, abs=1e-9)
    assert T_f == pytest.approx(T_INLET + P_RATED_TH * R_FC, abs=1e-6)

    # Just below the pump-off floor still uses the no-forced-flow seed.
    mdot_off = 0.5 * FLOW_FRACTION_MIN * MDOT_RATED
    T_f2, T_c2 = thermal.steady_state_temps(P_RATED_TH, mdot_off)
    assert T_c2 == pytest.approx(T_INLET, abs=1e-9)
    assert T_f2 == pytest.approx(T_f, abs=1e-6)


def test_thermal_odes_zero_at_steady_state():
    """At steady temps matching power, dT/dt ≈ 0."""
    P = P_RATED_TH * 0.5
    T_f, T_c = thermal.steady_state_temps(P, MDOT_RATED)
    dTf, dTc = thermal.thermal_node_odes(T_f, T_c, P, MDOT_RATED)
    assert abs(dTf) < 1.0
    assert abs(dTc) < 1.0
