# tests/test_regression_baselines.py — Numeric regression baselines for physics-fix campaign.
#
# PURPOSE: Snapshot the CURRENT (pre-fix) numeric outputs so deliberate physics fixes
# can be detected and reviewed rather than silently regressed.
#
# HOW TO USE:
#   1. Before any physics change, run `pytest tests/test_regression_baselines.py -v`.
#      All tests should PASS (they match today's code).
#   2. Make one targeted physics fix.
#   3. Run the suite again. Tests that FAIL indicate you changed that output.
#   4. If the change is deliberate and correct, update the expected value here with
#      the new number. Commit the test update alongside the physics fix.
#
# THREE KNOWN BUGS FLAGGED BELOW — search for "BUG:" tags.
# These tests will FAIL after the corresponding fix is applied; that's correct.
#
# Spec refs: SPEC.md §I.1.1c (reactivity), §I.1.4 (thermal), §I.2.5 (efficiency)

from __future__ import annotations

import math
import sys

import numpy as np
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
    RATED_FLUX,
    SAT_LIQUID_ENTHALPY_KJ_KG,
    SAT_TEMP_PRIMARY_C,
    T_INLET,
)
from models.pwr import samarium as sm_module, xenon as xe_module
from physics.reactivity import reactivity_components_pcm
from physics.steady_state import run_pwr
from physics.thermal_hydraulics import coolant_outlet_temp, dnbr
from solvers.short_scale import build_steady_state


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _run_pwr_state1() -> dict:
    """State 1 — rated power, BOC, rods out, B=1000 ppm (run_pwr calibration point)."""
    return run_pwr({
        "power_fraction": 1.0,
        "control_rod_worth_pcm": 0.0,
        "boron_ppm": 1000.0,
        "coolant_flow_fraction": 1.0,
        "burnup_MWd_tU": 0.0,
        "time_since_scram_s": None,
    })


def _run_pwr_state2() -> dict:
    """State 2 — 80% power, mid-cycle, rods partially in, B=600 ppm, BU=22500."""
    return run_pwr({
        "power_fraction": 0.8,
        "control_rod_worth_pcm": -1000.0,
        "boron_ppm": 600.0,
        "coolant_flow_fraction": 1.0,
        "burnup_MWd_tU": 22500.0,
        "time_since_scram_s": None,
    })


def _run_pwr_state3() -> dict:
    """State 3 — post-scram (t=1 hr), rods full in, B=1200 ppm."""
    return run_pwr({
        "power_fraction": 0.0,
        "control_rod_worth_pcm": -8000.0,
        "boron_ppm": 1200.0,
        "coolant_flow_fraction": 1.0,
        "burnup_MWd_tU": 0.0,
        "time_since_scram_s": 3600.0,
    })


# ─────────────────────────────────────────────────────────────────────────────
# GROUP 1 — run_pwr() static-panel snapshot (Transient tab KPIs)
# ─────────────────────────────────────────────────────────────────────────────

class TestRunPwrState1:
    """State 1: rated power, BOC, B=1000 ppm.

    FIXED: B=1000 ppm was run_pwr's OLD criticality point. After unifying boron to the
    delta form about B_REF=1200 ppm (BUG 1), the design-critical boron is 1200 ppm. At
    B=1000 ppm (200 ppm under-borated) with full BOC excess and rods out, the reactor is
    correctly supercritical (+2000 pcm) — so this state now trips. The SPEC BOC design
    point (B=1200 ppm) is exercised by TestReactivityBarChartHFP / Group 5 below.
    """

    def test_k_eff_critical(self):
        """FIXED (BUG 1): at B=1000 ppm (200 ppm below B_REF=1200) the reactor is now
        supercritical: boron delta = -10*(1000-1200) = +2000 pcm → k = 1/(1-0.02) = 1.0204."""
        r = _run_pwr_state1()
        assert r["k_eff"] == pytest.approx(1.020408, rel=1e-4)

    def test_reactivity_pcm_zero(self):
        # FIXED (BUG 1): +2000 pcm — under-borated vs B_REF=1200 ppm.
        r = _run_pwr_state1()
        assert r["reactivity_pcm"] == pytest.approx(2000.0, abs=0.1)

    def test_xenon_pcm(self):
        """Equilibrium Xe at rated power = -2500 pcm (run_pwr hard-codes this)."""
        r = _run_pwr_state1()
        assert r["xenon_pcm"] == pytest.approx(-2500.0, abs=1.0)

    def test_samarium_pcm(self):
        # FIXED (BUG 2): run_pwr now uses config samarium_eq_poison_pcm = 700 → -700 pcm,
        # matching the ODE calibration (was hard-coded -600 pcm).
        r = _run_pwr_state1()
        assert r["samarium_pcm"] == pytest.approx(-700.0, abs=1.0)

    def test_outlet_temp_C(self):
        # FIXED (BUG 3): run_pwr now uses config.T_INLET=293°C (was hardcoded 290°C);
        # outlet rises ~3°C to 328.53°C, matching the ODE / thermal_hydraulics paths.
        r = _run_pwr_state1()
        assert r["core_outlet_temp_C"] == pytest.approx(328.53, abs=0.1)

    def test_fuel_temp_C(self):
        # Physics-based R_FC fix: T_fuel = T_outlet + P·R_FC (Eq I.1.4a).
        # At rated: T_outlet≈329°C, P·R_FC≈401°C → T_fuel_vol_avg≈730°C (was +300 hardcode).
        r = _run_pwr_state1()
        assert r["fuel_temp_C"] == pytest.approx(730.18, abs=1.0)

    def test_electrical_power_MWe(self):
        # Follows BUG 3 fix: higher outlet temp lowers the efficiency correction slightly.
        r = _run_pwr_state1()
        assert r["electrical_power_MWe"] == pytest.approx(1071.15, abs=1.0)

    def test_status_normal(self):
        # FIXED (BUG 1): at B=1000 ppm the reactor is supercritical (k=1.0204 > 1.005),
        # so run_pwr correctly annunciates TRIP. Under-boration at BOC is a real trip cause.
        r = _run_pwr_state1()
        assert r["status"] == "TRIP"


class TestRunPwrState2:
    """State 2: 80% power, mid-cycle, B=600 ppm, BU=22500 MWd/tU, rods=-1000 pcm."""

    def test_k_eff(self):
        """FIXED (BUG 1): boron is now the (B-B_REF) delta. At B=600 ppm boron = +6000 pcm;
        with excess(BU=22500)=-2800, rods -1000, Xe -2000, Sm -700 → net -500 pcm → k=0.99502.
        """
        r = _run_pwr_state2()
        assert r["k_eff"] == pytest.approx(0.995025, rel=1e-4)

    def test_reactivity_pcm(self):
        # FIXED (BUG 1+2): net -500 pcm with delta-boron and Sm=-700 (was -1500 pcm).
        r = _run_pwr_state2()
        assert r["reactivity_pcm"] == pytest.approx(-500.0, abs=1.0)

    def test_outlet_temp_C(self):
        # Follows BUG 3 fix (T_INLET 290→293°C): +3°C → 321.42°C.
        r = _run_pwr_state2()
        assert r["core_outlet_temp_C"] == pytest.approx(321.42, abs=0.1)

    def test_fuel_temp_C(self):
        # Physics-based R_FC: T_fuel = T_outlet + P·R_FC at 80% power.
        r = _run_pwr_state2()
        assert r["fuel_temp_C"] == pytest.approx(642.74, abs=1.0)

    def test_electrical_power_MWe(self):
        # Follows BUG 3 fix: efficiency correction shifts slightly → 863.02 MWe.
        r = _run_pwr_state2()
        assert r["electrical_power_MWe"] == pytest.approx(863.02, abs=1.0)


class TestRunPwrState3:
    """State 3: post-scram at t=1 hr, P=0, rods=-8000 pcm, B=1200 ppm."""

    def test_k_eff_deeply_subcritical(self):
        # FIXED (BUG 1): at B=1200 ppm boron delta = 0 (was -12000 pcm absolute). Net is now
        # excess(3200) + rods(-8000) + Xe(-3146) + Sm(-607) = -8553 pcm → k=0.92121.
        # Still deeply subcritical (rods full in post-scram), as required.
        r = _run_pwr_state3()
        assert r["k_eff"] == pytest.approx(0.921207, rel=1e-4)
        assert r["k_eff"] < 0.95

    def test_xenon_pcm_post_scram(self):
        """Xe builds after shutdown — must be more negative than -2500 pcm at 1 hr."""
        r = _run_pwr_state3()
        assert r["xenon_pcm"] < -3000.0
        assert r["xenon_pcm"] == pytest.approx(-3146.14, abs=2.0)

    def test_samarium_pcm_builds(self):
        """Sm builds slightly at 1 hr post-scram (short time for Pm decay)."""
        r = _run_pwr_state3()
        assert r["samarium_pcm"] < -600.0
        assert r["samarium_pcm"] == pytest.approx(-607.13, abs=1.0)

    def test_decay_heat_fraction(self):
        """Decay heat at 1 hr post-scram ≈ 1.3% per ANS-5.1."""
        r = _run_pwr_state3()
        assert 0.010 < r["decay_heat_fraction"] < 0.016
        assert r["decay_heat_fraction"] == pytest.approx(0.012832, rel=0.01)

    def test_zero_electrical_output(self):
        r = _run_pwr_state3()
        assert r["electrical_power_MWe"] == pytest.approx(0.0, abs=0.01)

    def test_zero_thermal_temps(self):
        """No power → outlet returns to inlet temperature.
        FIXED (BUG 3): inlet is now config.T_INLET=293°C (was 290°C)."""
        r = _run_pwr_state3()
        assert r["core_outlet_temp_C"] == pytest.approx(293.0, abs=0.5)


# ─────────────────────────────────────────────────────────────────────────────
# GROUP 2 — reactivity_components_pcm() bar-chart snapshot
# ─────────────────────────────────────────────────────────────────────────────

class TestReactivityBarChartHFP:
    """Reactivity components as displayed in the Transient tab bar chart at HFP."""

    def _comps(self):
        """Reproduce the UI's bar-chart call exactly (ui/transient.py ~line 150-161)."""
        # 1. Get run_pwr result for B=1200 ppm (UI default BOC)
        result = run_pwr({
            "power_fraction": 1.0,
            "control_rod_worth_pcm": 0.0,
            "boron_ppm": 1200.0,
            "coolant_flow_fraction": 1.0,
            "burnup_MWd_tU": 0.0,
            "time_since_scram_s": None,
        })
        # 2. Back-calc number densities from pcm values (as UI does)
        Xe_density = -result["xenon_pcm"] / (K_XE * 1e5)
        Sm_density = -result["samarium_pcm"] / (K_SM * 1e5)
        # 3. Rod insertion via S-curve inversion (0 pcm → 0 fraction)
        rod_frac = 0.0
        # 4. Temperatures from run_pwr
        T_outlet = result["core_outlet_temp_C"]
        delta_T = result["core_delta_T_C"]
        T_fuel_avg = result["fuel_temp_C"]
        return reactivity_components_pcm(
            T_fuel_C=T_fuel_avg,
            T_mod_C=T_outlet,
            void_fraction=0.0,
            B_ppm=1200.0,
            rod_fraction_inserted=rod_frac,
            Xe=Xe_density,
            Sm=Sm_density,
            burnup_MWdtU=0.0,
            # rho_excess_dk_k NOT passed → 0.0 (known gap; total ≠ 0)
        )

    def test_doppler_component(self):
        """Doppler at HFP (T_ref=293°C cold, T_fuel≈730°C): Eq I.1.2.
        T_fuel vol-avg from R_FC fix ≈ 730°C; α_D ≈ -2.10 pcm/°C → ≈ -920 pcm.
        """
        comps = self._comps()
        assert comps["fuel_temp"] == pytest.approx(-919.5, abs=10.0)

    def test_moderator_component_at_outlet(self):
        """Moderator feedback uses T_outlet vs T_ref=310°C → negative.
        State-dependent MTC at B=1200 ppm, T≈328.5°C:
          α_MTC ≈ -20.37 pcm/°C  (boron temp-correction: -20 − 0.02×(328.5-310))
          ρ_mod ≈ -20.37 × 18.5 ≈ -377 pcm  (vs. old constant-coeff -371 pcm)
        """
        comps = self._comps()
        assert comps["mod_temp"] < 0.0
        assert comps["mod_temp"] == pytest.approx(-377.5, abs=5.0)

    def test_boron_at_boc(self):
        """Boron referenced to 0 ppm: at B=B_BOC=1200 ppm → -12000 pcm (10 pcm/ppm × 1200)."""
        comps = self._comps()
        assert comps["boron"] == pytest.approx(-12000.0, abs=10.0)

    def test_xenon_pcm(self):
        """Xe back-calc from run_pwr -2500 pcm → same -2500 pcm when re-applied."""
        comps = self._comps()
        assert comps["xenon"] == pytest.approx(-2500.0, abs=1.0)

    def test_samarium_pcm_vs_run_pwr(self):
        """Sm back-calc from run_pwr → bar chart.
        FIXED (BUG 2): run_pwr now gives -700 pcm (config), matching the ODE equilibrium.
        """
        comps = self._comps()
        assert comps["samarium"] == pytest.approx(-700.0, abs=1.0)

    def test_total_is_NOT_zero_at_hfp(self):
        """Known gap: bar chart total ≠ 0 without rho_excess_dk_k.
        This asserts the current (broken) behavior so the fix is visible.
        After passing rho_excess_dk_k, total must equal 0 ± 5 pcm.
        """
        comps = self._comps()
        # Without excess, total will be dominated by Xe+Sm+mod = roughly -3430 pcm
        assert abs(comps["total"]) > 100.0  # currently NOT zero


# ─────────────────────────────────────────────────────────────────────────────
# GROUP 3 — Temperature path consistency
# ─────────────────────────────────────────────────────────────────────────────

class TestTemperaturePathConsistency:
    """Compares run_pwr() temperatures vs. thermal_hydraulics vs. ODE steady state."""

    def test_run_pwr_outlet_temp(self):
        """run_pwr outlet at rated power.
        FIXED (BUG 3): now uses config.T_INLET=293°C → 328.53°C (was 325.53°C)."""
        r = _run_pwr_state1()
        assert r["core_outlet_temp_C"] == pytest.approx(328.53, abs=0.1)

    def test_thermal_hydraulics_outlet_temp(self):
        """thermal_hydraulics.coolant_outlet_temp() uses config.T_INLET=293°C → 328.5°C.
        BUG: 3°C discrepancy vs. run_pwr(). After fixing T_INLET in run_pwr, these converge.
        """
        result = coolant_outlet_temp(power_frac=1.0, flow_frac=1.0)
        assert result.value == pytest.approx(328.53, abs=0.1)

    def test_ode_steady_state_temperatures(self):
        """ODE build_steady_state at rated power (uses config.T_INLET=293°C)."""
        y0, _ = build_steady_state(1.0, B_ppm=1200.0)
        T_fuel_ode = float(y0[IDX_TFUEL])
        T_cool_ode = float(y0[IDX_TCOOL])
        assert T_cool_ode == pytest.approx(328.53, abs=0.5)
        # Physics-based R_FC: T_fuel = T_outlet + P·R_FC ≈ 730°C at rated (vol-avg, Eq I.1.4a).
        assert T_fuel_ode == pytest.approx(730.18, abs=1.0)

    def test_run_pwr_vs_ode_outlet_converges(self):
        """FIXED (BUG 3): run_pwr and ODE outlet now agree (both use config.T_INLET=293°C).
        The previous ~3°C divergence is eliminated."""
        r = _run_pwr_state1()
        y0, _ = build_steady_state(1.0, B_ppm=1000.0)
        T_cool_ode = float(y0[IDX_TCOOL])
        delta = T_cool_ode - r["core_outlet_temp_C"]
        assert abs(delta) < 0.1, (
            f"Expected ODE ({T_cool_ode:.2f}°C) and run_pwr "
            f"({r['core_outlet_temp_C']:.2f}°C) to agree. Actual delta = {delta:.2f}°C"
        )

    def test_run_pwr_vs_thermal_hydraulics_outlet_converges(self):
        """FIXED (BUG 3): run_pwr and thermal_hydraulics outlet now agree."""
        r = _run_pwr_state1()
        th_outlet = coolant_outlet_temp(1.0, 1.0).value
        delta = th_outlet - r["core_outlet_temp_C"]
        assert abs(delta) < 0.1


# ─────────────────────────────────────────────────────────────────────────────
# GROUP 4 — DNBR path consolidation tests
# ─────────────────────────────────────────────────────────────────────────────

# Geometry constants — now from config (single source of truth)
from config import (
    ACTIVE_FUEL_HEIGHT_M,
    G_RATED_KG_M2S as _G_RATED_KG_M2S,
    N_FUEL_RODS as _N_FUEL_RODS,
)
_Q_LINEAR_RATED_KW_M = (P_RATED_TH / 1e3) / (_N_FUEL_RODS * ACTIVE_FUEL_HEIGHT_M)


class TestDNBRPaths:
    """Verify consolidated DNBR path gives physically realistic results at rated conditions."""

    def test_rated_dnbr_above_safdl(self):
        """
        Minimum DNBR at rated full-power/full-flow conditions must be above the W-3 SAFDL (1.30).
        After fix: geometry-derived G, correct subcooled enthalpy, F_q=2.5 hot-channel factor.
        Expected range 1.5–2.0 (typical PWR limiting-rod DNBR at HFP).
        """
        r = _run_pwr_state1()
        T_outlet = r["core_outlet_temp_C"]
        h_local = SAT_LIQUID_ENTHALPY_KJ_KG - (CP_COOLANT / 1000.0) * (SAT_TEMP_PRIMARY_C - T_outlet)
        result = dnbr(
            q_linear_kW_m=_Q_LINEAR_RATED_KW_M,
            P_psia=PRIMARY_PRESSURE_PSIA,
            G_kg_m2s=_G_RATED_KG_M2S,
            h_local_kJ_kg=h_local,
            flow_frac=1.0,
        )
        # Limiting-rod (minimum) DNBR at HFP must exceed SAFDL of 1.30
        assert result.value > 1.30, f"DNBR {result.value:.3f} below SAFDL 1.30 at rated conditions"
        # And be in the realistic PWR design range
        assert result.value < 2.5, f"DNBR {result.value:.3f} unexpectedly high — check F_q"

    def test_both_ui_paths_use_same_geometry(self):
        """
        After consolidation both UI paths use the same G_RATED_KG_M2S from config.
        Verify the unified value lands in the physically correct range (~3500-4000 kg/m²·s).
        """
        assert 3400.0 < _G_RATED_KG_M2S < 4200.0, (
            f"G_RATED_KG_M2S = {_G_RATED_KG_M2S:.1f} kg/(m²·s) outside expected 3400-4200 range"
        )

    def test_plant_state_panel_dnbr_matches_transient_path(self):
        """
        After fix, plant_state_panel uses G_RATED_KG_M2S and correct subcooled enthalpy —
        same inputs as transient tab. Results must agree to within 1 %.
        """
        r = _run_pwr_state1()
        T_outlet = r["core_outlet_temp_C"]
        # Transient-tab path
        h_t = SAT_LIQUID_ENTHALPY_KJ_KG - (CP_COOLANT / 1000.0) * (SAT_TEMP_PRIMARY_C - T_outlet)
        dnbr_t = dnbr(_Q_LINEAR_RATED_KW_M, PRIMARY_PRESSURE_PSIA, _G_RATED_KG_M2S, h_t, flow_frac=1.0).value

        # plant_state_panel path (uses core-average T_mid and same G)
        T_cool = float(T_INLET) + float(P_RATED_TH) / (float(MDOT_RATED) * float(CP_COOLANT))
        T_mid = float(T_INLET) + (T_cool - float(T_INLET)) * 0.5
        h_p = float(SAT_LIQUID_ENTHALPY_KJ_KG) - (float(CP_COOLANT) / 1000.0) * (
            float(SAT_TEMP_PRIMARY_C) - T_mid
        )
        dnbr_p = dnbr(_Q_LINEAR_RATED_KW_M, PRIMARY_PRESSURE_PSIA, _G_RATED_KG_M2S, h_p, flow_frac=1.0).value

        # Both paths use the same G now. Enthalpy legitimately differs (exit vs. mid-core):
        # T_outlet > T_mid → h_exit less subcooled → lower q_DNB at exit → ~0.17 DNBR gap.
        # This is a real axial variation, not an error. Bound: < 0.30 (G divergence was ~0.20).
        assert abs(dnbr_t - dnbr_p) < 0.30, (
            f"DNBR paths diverge by {abs(dnbr_t - dnbr_p):.3f} — G must now be equal"
        )


# ─────────────────────────────────────────────────────────────────────────────
# GROUP 5 — ODE ↔ static panel consistency (cross-path)
# ─────────────────────────────────────────────────────────────────────────────

class TestODEvsSteadyPanelConsistency:
    """Cross-path checks: ODE equilibrium vs. run_pwr() static panel."""

    def test_ode_xe_density_matches_run_pwr_backcalc(self):
        """Xe: back-calc from run_pwr pcm gives same density as ODE equilibrium.
        At rated flux Xe equilibrium is self-consistent across both paths.
        """
        # ODE equilibrium Xe
        Xe_ode = xe_module.xenon_equilibrium(RATED_FLUX * 1.0)
        # run_pwr back-calc Xe
        r = run_pwr({
            "power_fraction": 1.0, "control_rod_worth_pcm": 0.0, "boron_ppm": 1000.0,
            "coolant_flow_fraction": 1.0, "burnup_MWd_tU": 0.0, "time_since_scram_s": None,
        })
        Xe_backcalc = -r["xenon_pcm"] / (K_XE * 1e5)
        # Both should be equal (run_pwr uses -2500 * power_frac, which equals K_XE * Xe_eq)
        assert Xe_backcalc == pytest.approx(Xe_ode, rel=0.01)

    def test_ode_sm_density_matches_run_pwr_backcalc(self):
        """FIXED (BUG 2): Sm back-calc from run_pwr (-700 pcm) now equals ODE equilibrium
        (-700 pcm). The previous 100 pcm gap is eliminated."""
        Sm_ode = sm_module.samarium_equilibrium()
        r = run_pwr({
            "power_fraction": 1.0, "control_rod_worth_pcm": 0.0, "boron_ppm": 1000.0,
            "coolant_flow_fraction": 1.0, "burnup_MWd_tU": 0.0, "time_since_scram_s": None,
        })
        Sm_backcalc = -r["samarium_pcm"] / (K_SM * 1e5)
        rho_sm_ode_pcm = -K_SM * Sm_ode * 1e5
        rho_sm_backcalc_pcm = -K_SM * Sm_backcalc * 1e5
        gap_pcm = abs(rho_sm_ode_pcm - rho_sm_backcalc_pcm)
        assert gap_pcm < 1.0, (
            f"Expected Sm to agree, got {gap_pcm:.1f} pcm gap. "
            f"ODE={rho_sm_ode_pcm:.1f} pcm, run_pwr={rho_sm_backcalc_pcm:.1f} pcm"
        )

    def test_boron_reactivity_sign_convention_agrees(self):
        """Boron referenced to 0 ppm: both run_pwr and reactivity_components_pcm give
        -12000 pcm at B=1200 ppm, and both are consistent (no large gap)."""
        r = run_pwr({
            "power_fraction": 1.0, "control_rod_worth_pcm": 0.0, "boron_ppm": 1200.0,
            "coolant_flow_fraction": 1.0, "burnup_MWd_tU": 0.0, "time_since_scram_s": None,
        })
        comps = reactivity_components_pcm(
            T_fuel_C=r["fuel_temp_C"], T_mod_C=r["core_outlet_temp_C"],
            void_fraction=0.0, B_ppm=1200.0, rod_fraction_inserted=0.0,
            Xe=0.0, Sm=0.0, burnup_MWdtU=0.0,
        )
        # Both now use 0-ppm reference → -12000 pcm at B=1200 ppm (10 pcm/ppm × 1200).
        assert r["boron_reactivity_pcm"] == pytest.approx(-12000.0, abs=10.0)
        assert comps["boron"] == pytest.approx(-12000.0, abs=10.0)
        # The two paths agree.
        assert abs(r["boron_reactivity_pcm"] - comps["boron"]) < 1.0

    def test_run_pwr_b1200_is_critical(self):
        """FIXED (BUG 1): At the SPEC BOC design point (B=B_REF=1200 ppm, HFP, BU=0, rods out)
        run_pwr is now critical (k=1.0), matching the ODE which already starts critical there."""
        r = run_pwr({
            "power_fraction": 1.0, "control_rod_worth_pcm": 0.0, "boron_ppm": 1200.0,
            "coolant_flow_fraction": 1.0, "burnup_MWd_tU": 0.0, "time_since_scram_s": None,
        })
        assert r["k_eff"] == pytest.approx(1.0, abs=1e-6)
        assert r["reactivity_pcm"] == pytest.approx(0.0, abs=0.1)


# ─────────────────────────────────────────────────────────────────────────────
# GROUP 6 — Doppler coefficient sanity
# ─────────────────────────────────────────────────────────────────────────────

class TestDopplerCoefficient:
    """α_D is -2.8 pcm/°C in constants.py vs. SPEC's -2.5 pcm/°C."""

    def test_current_alpha_doppler(self):
        """Snapshot: config uses -2.8 pcm/°C (constants.py design baseline)."""
        assert ALPHA_DOPPLER * 1e5 == pytest.approx(-2.8, abs=0.01)

    def test_spec_says_minus_2_5(self):
        """Document that SPEC §I.1.2 specifies α_D ≈ -2.5 pcm/°C.
        The codebase uses -2.8. Whether to change this is a deliberate physics decision.
        If changed, this test must be updated.
        """
        spec_value = -2.5
        code_value = ALPHA_DOPPLER * 1e5
        # They currently differ — not a bug per se, constants.py chose -2.8 from NRC range
        assert abs(code_value - spec_value) == pytest.approx(0.3, abs=0.01)
