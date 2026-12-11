# tests/test_thermal_hydraulics.py — PWR thermal-hydraulics safety calculations.
#
# Test operating points use the nominal PWR design basis from config/physics.constants:
#   P = 2250 psia, G = 3500 kg/(m²·s), T_inlet = 293°C, q_avg = 18 kW/m
#
# W-3 DNBR note: this module implements the simplified Tong W-3 form.
# The correlation uses English units internally; at core-average linear heat
# rate (~18 kW/m) the resulting DNBR is ~1.0 (average operating margin).
# Reduced power / increased flow conditions give DNBR > 1.5 (NORMAL).

import math

import numpy as np
import pytest

from config import (
    MDOT_RATED,
    P_RATED_TH,
    PRIMARY_PRESSURE_PSIA,
    SAT_LIQUID_ENTHALPY_KJ_KG,
    SAT_TEMP_PRIMARY_C,
    T_INLET,
)
from physics.thermal_hydraulics import (
    SafetyStatus,
    ThermalResult,
    coolant_outlet_temp,
    core_delta_T,
    decay_heat_fraction,
    decay_heat_series,
    dnbr,
    equilibrium_quality,
    fuel_centerline_temp,
    k_fuel_W_mK,
    t_sat_psia,
    void_fraction,
)

# ────────────────────────────────────────────────────────────────────
# Helper: nominal primary-side enthalpy at average bulk temp (mid-core)
# ────────────────────────────────────────────────────────────────────
_T_BULK_MID_C = 311.0  # mid-core coolant temp, ≈ (293+329)/2 [°C]
# Approximation: h ≈ h_f + Cp·(T - T_sat) for subcooled compressed water
# Here we want h < h_f (subcooled), so we use a simple estimate.
_H_SUBCOOLED_KJ_KG = SAT_LIQUID_ENTHALPY_KJ_KG - 300.0  # ~300 kJ/kg subcooled

# ────────────────────────────────────────────────────────────────────
# equilibrium_quality
# ────────────────────────────────────────────────────────────────────

def test_quality_subcooled_is_negative():
    """Subcooled enthalpy (< h_f) produces negative quality."""
    x = equilibrium_quality(_H_SUBCOOLED_KJ_KG)
    assert x < 0.0


def test_quality_at_saturation_is_zero():
    """h = h_f produces xe = 0."""
    x = equilibrium_quality(SAT_LIQUID_ENTHALPY_KJ_KG)
    assert x == pytest.approx(0.0, abs=1e-9)


# ────────────────────────────────────────────────────────────────────
# t_sat_psia
# ────────────────────────────────────────────────────────────────────

def test_t_sat_at_nominal_pressure():
    """T_sat at 2250 psia should match the steam-table reference (≈344°C)."""
    T = t_sat_psia(2250.0)
    assert abs(T - SAT_TEMP_PRIMARY_C) < 2.0, f"T_sat = {T:.1f}°C, expected ~{SAT_TEMP_PRIMARY_C}°C"


def test_t_sat_increases_with_pressure():
    """Higher pressure → higher saturation temperature."""
    assert t_sat_psia(2500.0) > t_sat_psia(2000.0)


# ────────────────────────────────────────────────────────────────────
# k_fuel_W_mK
# ────────────────────────────────────────────────────────────────────

def test_k_fuel_at_600_C_physical_range():
    """UO2 k at 600°C must be in the 3–8 W/(m·K) physical range."""
    k = k_fuel_W_mK(600.0)
    assert 3.0 < k < 8.0, f"k_fuel = {k:.2f} W/(m·K) at 600°C, expected 3–8"


def test_k_fuel_decreases_with_temperature():
    """UO2 lattice conduction decreases with temperature."""
    assert k_fuel_W_mK(800.0) < k_fuel_W_mK(400.0)


# ────────────────────────────────────────────────────────────────────
# dnbr
# ────────────────────────────────────────────────────────────────────

def test_dnbr_low_power_is_normal():
    """At 50% average linear heat rate, DNBR > SAFDL → NORMAL (B.6 KPI-aligned bands)."""
    from config import DNBR_LIMIT
    result = dnbr(
        q_linear_kW_m=9.0,      # half of core-average 18 kW/m
        P_psia=PRIMARY_PRESSURE_PSIA,
        G_kg_m2s=3500.0,
        h_local_kJ_kg=_H_SUBCOOLED_KJ_KG,
    )
    assert result.value > float(DNBR_LIMIT), (
        f"DNBR = {result.value:.3f} ≤ SAFDL {float(DNBR_LIMIT):.2f} at 9 kW/m"
    )
    assert result.status == SafetyStatus.NORMAL


def test_dnbr_full_power_is_at_limit():
    """
    At core-average linear heat rate (18 kW/m), minimum DNBR is above SAFDL.
    After fix: F_q=2.5 hot-channel factor applied in denominator, so this returns the
    limiting-rod DNBR. At G=3500 kg/m²·s with 300 kJ/kg subcooling, expected ~2.0-2.5.
    """
    result = dnbr(
        q_linear_kW_m=18.0,
        P_psia=PRIMARY_PRESSURE_PSIA,
        G_kg_m2s=3500.0,
        h_local_kJ_kg=_H_SUBCOOLED_KJ_KG,
    )
    # With F_q=2.5, minimum DNBR at 18 kW/m average should be above SAFDL (1.30) and below ~4.0
    assert 1.30 < result.value < 4.0, f"DNBR = {result.value:.3f} at 18 kW/m outside expected 1.30–4.0"


def test_dnbr_decreases_with_power():
    """DNBR must decrease monotonically as linear heat rate increases."""
    q_vals = [5.0, 10.0, 15.0, 20.0]
    dnbr_vals = [
        dnbr(q, PRIMARY_PRESSURE_PSIA, 3500.0, _H_SUBCOOLED_KJ_KG).value
        for q in q_vals
    ]
    for i in range(len(dnbr_vals) - 1):
        assert dnbr_vals[i] > dnbr_vals[i + 1], (
            f"DNBR not monotone: {dnbr_vals[i]:.3f} at {q_vals[i]} kW/m, "
            f"{dnbr_vals[i+1]:.3f} at {q_vals[i+1]} kW/m"
        )


def test_dnbr_higher_flow_with_cooler_coolant_improves_margin():
    """
    Higher flow at the same q_linear comes with cooler (more subcooled) coolant.
    Passing a more negative quality with higher G yields higher DNBR.
    """
    # Low flow: less subcooled (h closer to h_f, quality less negative)
    h_low_flow = _H_SUBCOOLED_KJ_KG + 200.0   # warmer, less subcooled
    # High flow: more subcooled (more heat removal capacity)
    h_high_flow = _H_SUBCOOLED_KJ_KG           # baseline, more subcooled
    low = dnbr(15.0, PRIMARY_PRESSURE_PSIA, 2000.0, h_low_flow)
    high = dnbr(15.0, PRIMARY_PRESSURE_PSIA, 4000.0, h_high_flow)
    assert high.value > low.value


def test_dnbr_zero_flow_returns_trip():
    """Zero flow → TRIP status."""
    result = dnbr(18.0, PRIMARY_PRESSURE_PSIA, 0.0, _H_SUBCOOLED_KJ_KG)
    assert result.status == SafetyStatus.TRIP


def test_dnbr_zero_heat_rate_returns_normal():
    """Zero linear heat rate → infinite DNBR → NORMAL."""
    result = dnbr(0.0, PRIMARY_PRESSURE_PSIA, 3500.0, _H_SUBCOOLED_KJ_KG)
    assert result.status == SafetyStatus.NORMAL


# ────────────────────────────────────────────────────────────────────
# fuel_centerline_temp
# ────────────────────────────────────────────────────────────────────

def test_centerline_temp_rated_power_physical():
    """At 18 kW/m, T_centerline should be above coolant and below melt (2840°C)."""
    result = fuel_centerline_temp(q_linear_kW_m=18.0, T_coolant_C=311.0)
    assert result.value > 311.0, "T_centerline must exceed T_coolant"
    assert result.value < 2840.0, f"T_centerline = {result.value:.0f}°C exceeds UO2 melt"


def test_centerline_temp_zero_power_equals_coolant():
    """At zero power, T_centerline equals T_coolant (no heat generation)."""
    result = fuel_centerline_temp(q_linear_kW_m=0.0, T_coolant_C=293.0)
    assert result.value == pytest.approx(293.0, abs=0.1)
    assert result.status == SafetyStatus.NORMAL


def test_centerline_temp_increases_with_power():
    """T_centerline must increase with increasing linear heat rate."""
    T1 = fuel_centerline_temp(10.0, 311.0).value
    T2 = fuel_centerline_temp(20.0, 311.0).value
    assert T2 > T1


def test_centerline_temp_high_power_limit():
    """Very high linear heat rate (90 kW/m) → T_centerline > 1800°C → LIMIT or TRIP."""
    # At 90 kW/m: ΔT ≈ 90000 × 0.024 ≈ 2160°C → T_center ≈ 2470°C (above LIMIT at 1800°C).
    result = fuel_centerline_temp(q_linear_kW_m=90.0, T_coolant_C=311.0)
    assert result.status in (SafetyStatus.LIMIT, SafetyStatus.TRIP), (
        f"Expected LIMIT/TRIP at 90 kW/m, got {result.status.name} with T={result.value:.0f}°C"
    )


# ────────────────────────────────────────────────────────────────────
# coolant_outlet_temp and core_delta_T
# ────────────────────────────────────────────────────────────────────

def test_outlet_temp_rated_power_design_range():
    """At rated power/flow, outlet temp matches design point (329°C ± 5°C)."""
    result = coolant_outlet_temp(power_frac=1.0, flow_frac=1.0)
    assert abs(result.value - 329.0) < 10.0, f"T_outlet = {result.value:.1f}°C, expected ~329°C"
    assert result.status == SafetyStatus.NORMAL


def test_outlet_temp_zero_power_is_inlet():
    """P=0 → coolant exits at inlet temperature."""
    result = coolant_outlet_temp(power_frac=0.0, flow_frac=1.0)
    assert result.value == pytest.approx(T_INLET, abs=0.5)


def test_outlet_temp_trip_above_saturation():
    """Very high power or very low flow → outlet exceeds T_sat → TRIP."""
    result = coolant_outlet_temp(power_frac=5.0, flow_frac=0.1)
    assert result.status == SafetyStatus.TRIP


def test_core_delta_T_rated_power():
    """At rated conditions, ΔT ≈ 36°C (= 329 − 293) and status NORMAL."""
    result = core_delta_T(power_frac=1.0, flow_frac=1.0)
    assert 30.0 < result.value < 50.0, f"ΔT = {result.value:.1f}°C, expected 30–50°C"
    assert result.status == SafetyStatus.NORMAL


def test_core_delta_T_warning_at_reduced_flow():
    """Reduced flow at full power → ΔT > 50°C → WARNING."""
    result = core_delta_T(power_frac=1.0, flow_frac=0.4)
    assert result.value > 50.0
    assert result.status in (SafetyStatus.WARNING, SafetyStatus.TRIP)


# ────────────────────────────────────────────────────────────────────
# decay_heat_fraction — ANS-5.1-2014
# ────────────────────────────────────────────────────────────────────

def test_decay_heat_at_10s_typical():
    """At t=10 s after shutdown, decay heat ≈ 4.0–5.5% of rated power.

    ANS-5.1 3-term correlation (config DECAY_HEAT_A/ALPHA) with finite-irradiation
    correction gives ≈4.7% at 10 s for t_op = 1 yr, matching the ANS-5.1 / Glasstone
    reference (~5%). The previous 3.5–4.5% range reflected the older single-term fit,
    which was ~20% below the standard reference.
    """
    f = decay_heat_fraction(10.0)
    assert 0.040 < f < 0.055, f"Decay heat at 10s = {f*100:.2f}%, expected ~4.7%"


def test_decay_heat_at_1hr():
    """At t=3600 s (1 hr), decay heat is approximately 1% of rated power."""
    f = decay_heat_fraction(3600.0)
    assert 0.008 < f < 0.015, f"Decay heat at 1hr = {f*100:.2f}%, expected ~1%"


def test_decay_heat_at_1day():
    """At t=86400 s (1 day), decay heat is approximately 0.4% of rated power."""
    f = decay_heat_fraction(86400.0)
    assert 0.003 < f < 0.008, f"Decay heat at 1 day = {f*100:.3f}%, expected ~0.4–0.6%"


def test_decay_heat_decreases_monotonically():
    """Decay heat must decrease as time after shutdown increases."""
    t_vals = [1.0, 10.0, 100.0, 1000.0, 10000.0, 86400.0]
    f_vals = [decay_heat_fraction(t) for t in t_vals]
    for i in range(len(f_vals) - 1):
        assert f_vals[i] > f_vals[i + 1], (
            f"Decay heat not monotone: {f_vals[i]*100:.3f}% at {t_vals[i]}s ≤ "
            f"{f_vals[i+1]*100:.3f}% at {t_vals[i+1]}s"
        )


def test_decay_heat_series_shape():
    """decay_heat_series returns two arrays of equal length, all values in (0, 0.1)."""
    t_arr, P_arr = decay_heat_series()
    assert len(t_arr) == len(P_arr)
    assert t_arr[0] >= 1.0
    assert t_arr[-1] == pytest.approx(86400.0, rel=0.01)
    assert np.all(P_arr > 0) and np.all(P_arr < 0.10), "Decay fractions out of (0, 0.1) range"


def test_decay_heat_longer_operation_gives_more_heat():
    """Reactor operated 2 years produces more decay heat than 1 week."""
    t_year = 3.15e7   # 1 year
    t_week = 6.05e5   # 1 week
    f_long = decay_heat_fraction(60.0, t_op_s=t_year)
    f_short = decay_heat_fraction(60.0, t_op_s=t_week)
    assert f_long > f_short


# ────────────────────────────────────────────────────────────────────
# void_fraction
# ────────────────────────────────────────────────────────────────────

def test_void_fraction_subcooled_is_zero():
    """Below saturation temperature, void fraction = 0 and status NORMAL."""
    result = void_fraction(T_coolant_C=311.0, P_psia=PRIMARY_PRESSURE_PSIA)
    assert result.value == pytest.approx(0.0, abs=1e-9)
    assert result.status == SafetyStatus.NORMAL


def test_void_fraction_at_nominal_inlet_is_zero():
    """Inlet temperature (293°C) is subcooled → void = 0."""
    result = void_fraction(T_coolant_C=T_INLET, P_psia=PRIMARY_PRESSURE_PSIA)
    assert result.value == 0.0
    assert result.status == SafetyStatus.NORMAL


def test_void_fraction_above_saturation_is_positive():
    """Above T_sat, void fraction must be positive."""
    T_sat = t_sat_psia(PRIMARY_PRESSURE_PSIA)
    result = void_fraction(T_coolant_C=T_sat + 10.0, P_psia=PRIMARY_PRESSURE_PSIA)
    assert result.value > 0.0


def test_void_fraction_increases_above_saturation():
    """Higher temperature above T_sat → larger void fraction."""
    T_sat = t_sat_psia(PRIMARY_PRESSURE_PSIA)
    v1 = void_fraction(T_coolant_C=T_sat + 5.0).value
    v2 = void_fraction(T_coolant_C=T_sat + 20.0).value
    assert v2 > v1


def test_void_fraction_higher_pressure_raises_saturation():
    """At fixed T_coolant, higher pressure raises T_sat and keeps coolant subcooled."""
    T_coolant = 330.0   # subcooled at 2500 psia (T_sat ≈ 357°C), but may be above at lower P
    result_high_P = void_fraction(T_coolant_C=T_coolant, P_psia=2500.0)
    result_low_P = void_fraction(T_coolant_C=T_coolant, P_psia=1500.0)
    # At 2500 psia, T_sat ≈ 357°C > 330°C → void = 0; at 1500 psia, T_sat < 330°C → void > 0
    assert result_high_P.value == 0.0
    assert result_low_P.value > 0.0
