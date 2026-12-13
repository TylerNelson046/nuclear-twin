# tests/test_regression_baselines.py — Numeric regression baselines (ODE path).
#
# Phase 2: algebraic physics/steady_state.run_pwr() retired. Baselines pin the
# ODE twin (solvers/short_scale.ode_steady_snapshot) that drives Transient KPIs.
#
# Spec refs: SPEC.md §I.1.1c (reactivity), §I.1.4 (thermal), §I.2.5 (efficiency)

from __future__ import annotations

import sys

import pytest

sys.path.insert(0, ".")

from config import (
    ALPHA_DOPPLER,
    CP_COOLANT,
    IDX_TCOOL,
    IDX_TFUEL,
    K_SM,
    K_XE,
    MDOT_RATED,
    P_RATED_TH,
    PRIMARY_PRESSURE_PSIA,
    PWR_DEFAULT_BORON_PPM,
    RATED_FLUX,
    SAT_LIQUID_ENTHALPY_KJ_KG,
    SAT_TEMP_PRIMARY_C,
    T_INLET,
)
from models.pwr import samarium as sm_module, xenon as xe_module
from physics.thermal_hydraulics import coolant_outlet_temp, dnbr
from solvers.short_scale import build_steady_state, ode_steady_snapshot


def _ode_hfp(boron_ppm: float = 1200.0, power_frac: float = 1.0):
    return ode_steady_snapshot(
        power_frac, B_ppm=boron_ppm, rod_fraction=0.0, force_critical=False,
    )


# ─────────────────────────────────────────────────────────────────────────────
# GROUP 1 — ODE steady snapshot (Transient tab KPIs)
# ─────────────────────────────────────────────────────────────────────────────

class TestOdeSnapshotDefaultCritical:
    """Default operating boron holds near-critical at HFP (ODE path)."""

    def test_default_boron_near_critical(self):
        s = _ode_hfp(float(PWR_DEFAULT_BORON_PPM))
        assert abs(s.rho_net_pcm) < 50.0
        assert s.k_eff == pytest.approx(1.0, abs=5e-4)

    def test_b_ref_is_critical_and_overborated_is_subcritical_at_hfp(self):
        """Phase D.2 unified calibration: B_REF=1200 is critical (ρ=0); B=1350 is subcritical."""
        s_ref = _ode_hfp(1200.0)
        assert abs(s_ref.rho_net_pcm) < 1.0
        assert s_ref.k_eff == pytest.approx(1.0, abs=1e-5)
        s_hi = _ode_hfp(1350.0)
        assert s_hi.rho_net_pcm < -1000.0
        assert s_hi.k_eff < 1.0

    def test_underborated_is_supercritical(self):
        s = _ode_hfp(1000.0)
        assert s.rho_net_pcm > 500.0
        assert s.k_eff > 1.0

    def test_outlet_and_fuel_temps(self):
        s = _ode_hfp(1200.0)
        assert s.T_cool_C == pytest.approx(328.53, abs=0.5)
        assert s.T_fuel_C == pytest.approx(730.18, abs=1.0)


class TestOdeSnapshotPartPower:
    """80 % power ODE snapshot temperatures."""

    def test_temps_scale_with_power(self):
        s = _ode_hfp(1200.0, power_frac=0.8)
        assert s.T_cool_C == pytest.approx(321.42, abs=1.0)
        assert s.T_fuel_C < 700.0
        assert s.T_fuel_C > 600.0


# ─────────────────────────────────────────────────────────────────────────────
# GROUP 2 — ODE reactivity ledger
# ─────────────────────────────────────────────────────────────────────────────

class TestOdeReactivityLedgerHFP:
    """Ledger components from the ODE twin at HFP, rods out."""

    def test_ledger_sums_to_total(self):
        comps = _ode_hfp(float(PWR_DEFAULT_BORON_PPM)).comps_pcm()
        keys = ("doppler", "moderator", "void", "boron", "external", "xenon", "samarium", "bias")
        assert abs(sum(comps[k] for k in keys) - comps["total"]) < 1.0

    def test_doppler_negative(self):
        comps = _ode_hfp(1200.0).comps_pcm()
        assert comps["doppler"] < -800.0

    def test_xenon_near_eq_poison(self):
        comps = _ode_hfp(1200.0).comps_pcm()
        assert comps["xenon"] == pytest.approx(-2500.0, abs=50.0)

    def test_samarium_near_eq_poison(self):
        comps = _ode_hfp(1200.0).comps_pcm()
        assert comps["samarium"] == pytest.approx(-700.0, abs=20.0)


# ─────────────────────────────────────────────────────────────────────────────
# GROUP 3 — Temperature path consistency
# ─────────────────────────────────────────────────────────────────────────────

class TestTemperaturePathConsistency:
    """ODE / thermal_hydraulics outlet agreement."""

    def test_thermal_hydraulics_outlet_temp(self):
        result = coolant_outlet_temp(power_frac=1.0, flow_frac=1.0)
        assert result.value == pytest.approx(328.53, abs=0.1)

    def test_ode_steady_state_temperatures(self):
        y0, _ = build_steady_state(1.0, B_ppm=1200.0)
        assert float(y0[IDX_TCOOL]) == pytest.approx(328.53, abs=0.5)
        assert float(y0[IDX_TFUEL]) == pytest.approx(730.18, abs=1.0)

    def test_ode_matches_thermal_hydraulics_outlet(self):
        s = _ode_hfp(1200.0)
        th = coolant_outlet_temp(1.0, 1.0).value
        assert abs(s.T_cool_C - th) < 0.1


# ─────────────────────────────────────────────────────────────────────────────
# GROUP 4 — DNBR
# ─────────────────────────────────────────────────────────────────────────────

from config import (
    ACTIVE_FUEL_HEIGHT_M,
    G_RATED_KG_M2S as _G_RATED_KG_M2S,
    N_FUEL_RODS as _N_FUEL_RODS,
)
_Q_LINEAR_RATED_KW_M = (P_RATED_TH / 1e3) / (_N_FUEL_RODS * ACTIVE_FUEL_HEIGHT_M)


class TestDNBRPaths:
    def test_rated_dnbr_above_safdl(self):
        s = _ode_hfp(1200.0)
        T_outlet = s.T_cool_C
        h_local = SAT_LIQUID_ENTHALPY_KJ_KG - (CP_COOLANT / 1000.0) * (SAT_TEMP_PRIMARY_C - T_outlet)
        result = dnbr(
            q_linear_kW_m=_Q_LINEAR_RATED_KW_M,
            P_psia=PRIMARY_PRESSURE_PSIA,
            G_kg_m2s=_G_RATED_KG_M2S,
            h_local_kJ_kg=h_local,
            flow_frac=1.0,
        )
        assert result.value > 1.30
        assert result.value < 2.5

    def test_geometry_in_range(self):
        assert 3400.0 < _G_RATED_KG_M2S < 4200.0


# ─────────────────────────────────────────────────────────────────────────────
# GROUP 5 — ODE poison consistency
# ─────────────────────────────────────────────────────────────────────────────

class TestOdePoisonConsistency:
    def test_ode_xe_matches_equilibrium(self):
        Xe_ode = xe_module.xenon_equilibrium(RATED_FLUX * 1.0)
        s = _ode_hfp(1200.0)
        assert s.Xe == pytest.approx(Xe_ode, rel=0.01)

    def test_ode_sm_matches_equilibrium(self):
        Sm_eq = sm_module.samarium_equilibrium()
        s = _ode_hfp(1200.0)
        assert s.Sm == pytest.approx(Sm_eq, rel=0.01)
        assert -K_SM * s.Sm * 1e5 == pytest.approx(-700.0, abs=20.0)

    def test_boron_at_bref_is_full_worth(self):
        """ODE boron is referenced to 0 ppm (Eq I.1.7): −10 pcm/ppm × 1200 = −12000."""
        comps = _ode_hfp(1200.0).comps_pcm()
        assert comps["boron"] == pytest.approx(-12000.0, abs=1.0)


# ─────────────────────────────────────────────────────────────────────────────
# GROUP 6 — Doppler coefficient sanity
# ─────────────────────────────────────────────────────────────────────────────

class TestDopplerCoefficient:
    def test_current_alpha_doppler(self):
        assert ALPHA_DOPPLER * 1e5 == pytest.approx(-2.8, abs=0.01)

    def test_spec_says_minus_2_5(self):
        spec_value = -2.5
        code_value = ALPHA_DOPPLER * 1e5
        assert abs(code_value - spec_value) == pytest.approx(0.3, abs=0.01)
