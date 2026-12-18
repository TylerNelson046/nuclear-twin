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
    decay_heat_fraction,
    dnbr,
    equilibrium_quality,
    k_fuel_W_mK,
    t_sat_psia,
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

# ────────────────────────────────────────────────────────────────────
# coolant_outlet_temp and core_delta_T
# ────────────────────────────────────────────────────────────────────

# ────────────────────────────────────────────────────────────────────
# decay_heat_fraction — project 3-term finite-irradiation correlation
# ────────────────────────────────────────────────────────────────────

def test_decay_heat_at_10s_typical():
    """At t=10 s after shutdown, decay heat ≈ 4.0–5.5% of rated power.

    Project 3-term correlation (config DECAY_HEAT_A/ALPHA) with finite-irradiation
    correction gives ≈4.70% at 10 s for t_op = 1 yr.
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


# k_fuel_W_mK (live: models/pwr/thermal.fuel_radial_profile lazy-imports it)

def test_k_fuel_at_600_C_physical_range():
    """UO2 k at 600°C must be in the 3–8 W/(m·K) physical range."""
    k = k_fuel_W_mK(600.0)
    assert 3.0 < k < 8.0, f"k_fuel = {k:.2f} W/(m·K) at 600°C, expected 3–8"


def test_k_fuel_decreases_with_temperature():
    """UO2 lattice conduction decreases with temperature."""
    assert k_fuel_W_mK(800.0) < k_fuel_W_mK(400.0)
