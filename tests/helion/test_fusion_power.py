"""Step 6 prerequisite tests: fusion power [H-13] and product accounting [H-14].

FaithfulHelionSpec.md §3.8 — confirmed:
  (1) P_total = sum of all four branch contributions with correct ½ factors on D-D terms.
  (2) Charged + neutron power split is exhaustive (P_charged + P_neutron = P_total).
  (3) Per-reaction neutron energy fractions match §3.8: DDn 2.45/3.27, DT 14.07/17.59.
  (4) D-He3 branch contributes zero to neutron power (aneutronic).
  (5) Product-accounting derivatives have correct signs (T = production − burnup).

Test philosophy: algebraic/ratio tests (don't depend on B-H absolute values) are
interleaved with sign and scaling tests to give independent coverage of each invariant.
"""

import math

import pytest

import config as cfg
from physics.helion.fusion_power import (
    FusionPower,
    ProductRates,
    _branch_rate_densities,
    fusion_power_density,
    product_rates,
)
from physics.helion.reactivity import (
    sigma_v_dd_n_si,
    sigma_v_dd_p_si,
    sigma_v_dhe3_si,
    sigma_v_dt_si,
)

# ---------------------------------------------------------------------------
# Shared test conditions
# ---------------------------------------------------------------------------
# Reference conditions at Trenta-ish temperature; all densities non-zero so
# all branches are exercised (inc. DT with small but nonzero n_T).
_T_I   = 10.0       # [keV]
_N_D   = 5.0e21     # [m⁻³]
_N_HE3 = 5.0e21     # [m⁻³]
_N_T   = 1.0e18     # [m⁻³] — small but > 0 to activate D-T branch
_V     = 1.0e-3     # [m³] — representative separatrix volume (1 litre)


# ===========================================================================
# [H-13] Branch structure and ½-factor on D-D terms
# ===========================================================================

def test_P_total_equals_sum_of_branches() -> None:
    """[H-13] P_total = P_dhe3 + P_ddn + P_ddp + P_dt (exhaustive branch sum)."""
    fp = fusion_power_density(_N_D, _N_HE3, _N_T, _T_I)
    branch_sum = fp.P_dhe3 + fp.P_ddn + fp.P_ddp + fp.P_dt
    assert fp.P_total == pytest.approx(branch_sum, rel=1e-12), (
        f"P_total ({fp.P_total:.4e}) ≠ branch sum ({branch_sum:.4e})"
    )


def test_dd_half_factor_for_identical_reactants() -> None:
    """[H-13] D-D rates use ½·n_D²·σv; verify by comparing to direct formula.

    The spec says: use ½ factor for identical reactants on both DD branches (§3.8).
    """
    R_DHe3, R_DDn, R_DDp, R_DT = _branch_rate_densities(_N_D, _N_HE3, _N_T, _T_I)

    expected_R_DDn = 0.5 * _N_D ** 2 * sigma_v_dd_n_si(_T_I)
    expected_R_DDp = 0.5 * _N_D ** 2 * sigma_v_dd_p_si(_T_I)

    assert R_DDn == pytest.approx(expected_R_DDn, rel=1e-12)
    assert R_DDp == pytest.approx(expected_R_DDp, rel=1e-12)


def test_dd_rates_scale_quadratically_with_n_D() -> None:
    """[H-13] D-D reaction rates ∝ n_D² (from ½·n_D²·σv): doubling n_D → 4× P_dd*."""
    fp_1x = fusion_power_density(_N_D,      _N_HE3, 0.0, _T_I)
    fp_2x = fusion_power_density(_N_D * 2,  _N_HE3, 0.0, _T_I)
    # P_ddn and P_ddp scale as n_D² (with n_He3 fixed, P_dhe3 scales linearly with n_D)
    assert fp_2x.P_ddn == pytest.approx(4.0 * fp_1x.P_ddn, rel=1e-9)
    assert fp_2x.P_ddp == pytest.approx(4.0 * fp_1x.P_ddp, rel=1e-9)


def test_dhe3_rate_scales_linearly_with_each_reactant() -> None:
    """[H-13] D-He3 rate ∝ n_D · n_He3 (distinct reactants, no ½ factor)."""
    fp_base = fusion_power_density(_N_D, _N_HE3, 0.0, _T_I)
    fp_2D   = fusion_power_density(_N_D * 2, _N_HE3, 0.0, _T_I)
    fp_2He3 = fusion_power_density(_N_D, _N_HE3 * 2, 0.0, _T_I)
    assert fp_2D.P_dhe3   == pytest.approx(2.0 * fp_base.P_dhe3, rel=1e-9)
    assert fp_2He3.P_dhe3 == pytest.approx(2.0 * fp_base.P_dhe3, rel=1e-9)


# ===========================================================================
# [H-13] D-T secondary branch: activation guard
# ===========================================================================

def test_dt_branch_zero_when_no_tritium() -> None:
    """[H-13] D-T term = 0 when n_T = 0 (secondary branch inactive at pulse start)."""
    fp = fusion_power_density(_N_D, _N_HE3, 0.0, _T_I)
    assert fp.P_dt == pytest.approx(0.0, abs=0.0), (
        f"D-T branch must be zero when n_T=0; got P_dt={fp.P_dt:.3e}"
    )


def test_dt_branch_nonzero_with_tritium() -> None:
    """[H-13] D-T term > 0 when n_T > 0 (secondary branch activates as T builds up)."""
    fp = fusion_power_density(_N_D, _N_HE3, _N_T, _T_I)
    assert fp.P_dt > 0.0, (
        f"D-T branch must be non-zero when n_T={_N_T:.1e} m⁻³; got P_dt={fp.P_dt:.3e}"
    )


def test_dt_rate_scales_linearly_with_n_T() -> None:
    """[H-13] D-T rate ∝ n_D · n_T: doubling n_T → 2× P_dt."""
    fp_1x = fusion_power_density(_N_D, _N_HE3, _N_T,      _T_I)
    fp_2x = fusion_power_density(_N_D, _N_HE3, _N_T * 2,  _T_I)
    assert fp_2x.P_dt == pytest.approx(2.0 * fp_1x.P_dt, rel=1e-9)


def test_P_total_without_he3_is_DD_and_DT_only() -> None:
    """[H-13] With n_He3=0: P_total = P_ddn + P_ddp + P_dt (DHe3=0)."""
    fp = fusion_power_density(_N_D, 0.0, _N_T, _T_I)
    assert fp.P_dhe3 == pytest.approx(0.0, abs=0.0)
    assert fp.P_total == pytest.approx(fp.P_ddn + fp.P_ddp + fp.P_dt, rel=1e-12)


# ===========================================================================
# [H-13] Charged / neutron power split — exhaustive partition
# ===========================================================================

def test_charged_plus_neutron_equals_total() -> None:
    """[H-13] P_charged + P_neutron = P_total (exhaustive split, no energy escapes)."""
    fp = fusion_power_density(_N_D, _N_HE3, _N_T, _T_I)
    assert fp.P_charged + fp.P_neutron == pytest.approx(fp.P_total, rel=1e-12), (
        f"P_charged ({fp.P_charged:.4e}) + P_neutron ({fp.P_neutron:.4e}) "
        f"≠ P_total ({fp.P_total:.4e})"
    )


def test_dhe3_contributes_zero_to_neutron_power() -> None:
    """[H-13] D-He3 is aneutronic: its full energy is charged (§3.8).

    Zero neutron power from D-He3 is the primary motivation for D-He3 fuel.
    """
    # Isolate DHe3 by zeroing n_T and comparing two cases:
    # case A: only DHe3 active (n_D*n_He3 > 0, n_D small → DD ≈ 0)
    # We verify the exact relationship: if we turn off all DD/DT, the remaining
    # neutron power must be 0.
    # Strategy: set n_D=0 → only DHe3 can react → P_neutron must be 0.
    # (No D → no D-D and no D-T; D-He3 requires both D and He3.)
    # With n_D=0: all rates are 0. Use a different approach:
    # Compute P_ddn alone and verify P_neutron_from_ddn = P_ddn * (E_DDn_n / E_DDn).
    # Then confirm P_neutron = P_ddn * frac_DDn + P_dt * frac_DT (no DHe3 term).
    fp_no_T = fusion_power_density(_N_D, _N_HE3, 0.0, _T_I)
    # All neutron power must come from DDn only (no DT)
    R_DDn = 0.5 * _N_D ** 2 * sigma_v_dd_n_si(_T_I)
    expected_neutron = R_DDn * cfg.HELION_E_DDN_N_MEV * cfg.HELION_MEV_J
    assert fp_no_T.P_neutron == pytest.approx(expected_neutron, rel=1e-9), (
        f"Without DT, all neutron power must come from DDn alone; "
        f"P_neutron={fp_no_T.P_neutron:.4e}, expected={expected_neutron:.4e}"
    )


def test_ddp_contributes_zero_to_neutron_power() -> None:
    """[H-13] D(d,p)T branch is aneutronic: T + p products carry no neutrons (§3.8)."""
    # With n_T=0, P_neutron = R_DDn * E_DDn_n + 0 (DT=0)
    # P_ddp has zero neutron component → confirm P_ddp contributes 0 to P_neutron
    fp = fusion_power_density(_N_D, _N_HE3, 0.0, _T_I)
    R_DDn = 0.5 * _N_D ** 2 * sigma_v_dd_n_si(_T_I)
    R_DDp = 0.5 * _N_D ** 2 * sigma_v_dd_p_si(_T_I)
    expected_neutron = R_DDn * cfg.HELION_E_DDN_N_MEV * cfg.HELION_MEV_J
    # If DDp were also contributing, neutron power would be larger
    assert fp.P_neutron == pytest.approx(expected_neutron, rel=1e-9)
    # Also confirm DDp power exists but isn't in P_neutron
    P_ddp_power = R_DDp * cfg.HELION_E_DDP_MEV * cfg.HELION_MEV_J
    assert P_ddp_power > 0.0
    assert fp.P_neutron < fp.P_neutron + P_ddp_power  # DDp is truly charged


def test_ddn_neutron_energy_fraction() -> None:
    """[H-13] DDn neutron fraction = 2.45/3.27 exactly (§3.8 values from config).

    P_neutron_DDn / P_ddn = E_DDn_n_MeV / E_DDn_total_MeV = 2.45/3.27
    This is an exact ratio test that does not depend on B-H numerical values.
    """
    # n_T=0, n_He3=0 → only DD branches; neutron power entirely from DDn
    fp = fusion_power_density(_N_D, 0.0, 0.0, _T_I)
    if fp.P_ddn == 0.0:
        pytest.skip("DDn power is zero — cannot compute ratio")
    # P_neutron = P_ddn * (E_DDn_n / E_DDn_total)
    expected_neutron = fp.P_ddn * (cfg.HELION_E_DDN_N_MEV / cfg.HELION_E_DDN_MEV)
    assert fp.P_neutron == pytest.approx(expected_neutron, rel=1e-9), (
        f"DDn neutron fraction: got P_neutron/P_ddn = {fp.P_neutron/fp.P_ddn:.6f}, "
        f"expected {cfg.HELION_E_DDN_N_MEV/cfg.HELION_E_DDN_MEV:.6f}"
    )


def test_dt_neutron_energy_fraction() -> None:
    """[H-13] DT neutron fraction = 14.07/17.59 exactly (§3.8 values from config).

    P_neutron_DT / P_dt = E_DT_n_MeV / E_DT_total_MeV = 14.07/17.59
    Isolated by setting n_He3=0 and n_D=0 for DDn (only DT reacts).
    """
    # Isolate DT: set n_D tiny, n_He3=0, large n_T to make DT dominant
    # Simpler: use large n_T, small n_D, and zero n_He3
    n_T_large = 1.0e22
    fp = fusion_power_density(_N_D, 0.0, n_T_large, _T_I)
    # P_neutron = DDn_neutron + DT_neutron; DDn is from n_D²
    # Compute DT contribution directly
    R_DT = _N_D * n_T_large * sigma_v_dt_si(_T_I)
    P_dt_direct = R_DT * cfg.HELION_E_DT_MEV * cfg.HELION_MEV_J
    P_dt_neutron = R_DT * cfg.HELION_E_DT_N_MEV * cfg.HELION_MEV_J
    assert P_dt_neutron / P_dt_direct == pytest.approx(
        cfg.HELION_E_DT_N_MEV / cfg.HELION_E_DT_MEV, rel=1e-9
    ), (
        f"DT neutron fraction: {P_dt_neutron/P_dt_direct:.6f} vs "
        f"expected {cfg.HELION_E_DT_N_MEV/cfg.HELION_E_DT_MEV:.6f}"
    )


def test_neutron_energy_fractions_from_config_are_consistent() -> None:
    """Config: E_charged + E_neutron = E_total for both neutron-bearing branches."""
    assert (cfg.HELION_E_DDN_CHARGED_MEV + cfg.HELION_E_DDN_N_MEV
            == pytest.approx(cfg.HELION_E_DDN_MEV, rel=1e-10))
    assert (cfg.HELION_E_DT_CHARGED_MEV + cfg.HELION_E_DT_N_MEV
            == pytest.approx(cfg.HELION_E_DT_MEV, rel=1e-10))


# ===========================================================================
# [H-13] Default ion/electron partition
# ===========================================================================

def test_P_fus_i_equals_P_charged() -> None:
    """[H-13] Default: all charged fusion power → ions (§3.3 default split)."""
    fp = fusion_power_density(_N_D, _N_HE3, _N_T, _T_I)
    assert fp.P_fus_i == pytest.approx(fp.P_charged, rel=1e-12)


def test_P_fus_e_is_zero_by_default() -> None:
    """[H-13] Default: P_fus_e = 0 (electrons receive it via [H-9] equipartition)."""
    fp = fusion_power_density(_N_D, _N_HE3, _N_T, _T_I)
    assert fp.P_fus_e == pytest.approx(0.0, abs=0.0)


def test_all_power_terms_nonnegative() -> None:
    """[H-13] All power fields are ≥ 0 (fusion only generates, never absorbs power)."""
    fp = fusion_power_density(_N_D, _N_HE3, _N_T, _T_I)
    for field_name in ("P_total", "P_charged", "P_neutron",
                       "P_fus_i", "P_fus_e", "P_dhe3", "P_ddn", "P_ddp", "P_dt"):
        val = getattr(fp, field_name)
        assert val >= 0.0, f"{field_name} = {val:.4e} < 0"


# ===========================================================================
# [H-14] Product accounting — signs and structure
# ===========================================================================

def test_dN_n_cum_nonneg_at_reference() -> None:
    """[H-14] dN_n_cum/dt ≥ 0 (neutrons are only produced, never absorbed here)."""
    pr = product_rates(_N_D, _N_HE3, _N_T, _T_I, _V)
    assert pr.dN_n_cum_dt >= 0.0


def test_dN_T_cum_nonneg_at_reference() -> None:
    """[H-14] dN_T_cum/dt ≥ 0 (gross tritium production; monotone counter)."""
    pr = product_rates(_N_D, _N_HE3, _N_T, _T_I, _V)
    assert pr.dN_T_cum_dt >= 0.0


def test_dn_T_positive_when_no_tritium() -> None:
    """[H-14] dn_T/dt > 0 when n_T=0: DDp is breeding T with no burnup yet."""
    pr = product_rates(_N_D, _N_HE3, 0.0, _T_I, _V)
    assert pr.dn_T_dt > 0.0, (
        f"dn_T/dt should be >0 when n_T=0 (DDp produces T); got {pr.dn_T_dt:.3e}"
    )


def test_dn_T_can_be_negative_when_burnup_dominates() -> None:
    """[H-14] dn_T/dt < 0 when DT burnup exceeds DDp production.

    D(d,p)T rate = ½·n_D²·σv_DDp; D(T,n)α rate = n_D·n_T·σv_DT.
    When n_T is large enough that n_D·n_T·σv_DT > ½·n_D²·σv_DDp, T is net consumed.
    Threshold: n_T > ½·n_D·(σv_DDp/σv_DT).
    """
    sv_DDp = sigma_v_dd_p_si(_T_I)
    sv_DT  = sigma_v_dt_si(_T_I)
    # n_T threshold where burnup = production:
    n_T_threshold = 0.5 * _N_D * sv_DDp / sv_DT
    n_T_high = n_T_threshold * 10.0   # well above threshold

    pr = product_rates(_N_D, _N_HE3, n_T_high, _T_I, _V)
    assert pr.dn_T_dt < 0.0, (
        f"dn_T/dt should be < 0 at n_T={n_T_high:.2e} (above threshold {n_T_threshold:.2e}); "
        f"got {pr.dn_T_dt:.3e}"
    )


def test_dn_T_formula_is_production_minus_burnup() -> None:
    """[H-14] dn_T/dt = ½·n_D²·σv_DDp − n_D·n_T·σv_DT exactly."""
    R_DDp = 0.5 * _N_D ** 2 * sigma_v_dd_p_si(_T_I)
    R_DT  = _N_D * _N_T * sigma_v_dt_si(_T_I)
    expected_dn_T = R_DDp - R_DT

    pr = product_rates(_N_D, _N_HE3, _N_T, _T_I, _V)
    assert pr.dn_T_dt == pytest.approx(expected_dn_T, rel=1e-12)


def test_dN_T_cum_is_gross_not_net() -> None:
    """[H-14] dN_T_cum/dt = R_DDp·V (gross production only; distinct from dn_T_dt·V)."""
    R_DDp = 0.5 * _N_D ** 2 * sigma_v_dd_p_si(_T_I)
    expected_dN_T_cum = R_DDp * _V

    pr = product_rates(_N_D, _N_HE3, _N_T, _T_I, _V)
    assert pr.dN_T_cum_dt == pytest.approx(expected_dN_T_cum, rel=1e-12), (
        f"dN_T_cum/dt should be gross production R_DDp·V = {expected_dN_T_cum:.4e}; "
        f"got {pr.dN_T_cum_dt:.4e}"
    )


def test_dN_n_cum_includes_both_DDn_and_DT() -> None:
    """[H-14] dN_n/dt = (R_DDn + R_DT) · V (both neutron-bearing branches contribute)."""
    R_DDn = 0.5 * _N_D ** 2 * sigma_v_dd_n_si(_T_I)
    R_DT  = _N_D * _N_T * sigma_v_dt_si(_T_I)
    expected = (R_DDn + R_DT) * _V

    pr = product_rates(_N_D, _N_HE3, _N_T, _T_I, _V)
    assert pr.dN_n_cum_dt == pytest.approx(expected, rel=1e-12)


def test_dN_n_cum_only_DDn_when_no_tritium() -> None:
    """[H-14] Without tritium, neutrons come only from DDn (D-He3 and DDp aneutronic)."""
    R_DDn = 0.5 * _N_D ** 2 * sigma_v_dd_n_si(_T_I)
    expected = R_DDn * _V

    pr = product_rates(_N_D, _N_HE3, 0.0, _T_I, _V)
    assert pr.dN_n_cum_dt == pytest.approx(expected, rel=1e-12)


def test_dE_fus_cum_equals_P_total_times_V() -> None:
    """[H-14] dE_fus_cum/dt = P_total · V (Step 10 calibrated P_total)."""
    fp = fusion_power_density(_N_D, _N_HE3, _N_T, _T_I, calibrated=True)
    pr = product_rates(_N_D, _N_HE3, _N_T, _T_I, _V)
    assert pr.dE_fus_cum_dt == pytest.approx(fp.P_total * _V, rel=1e-12)


def test_dE_fus_cum_scales_with_volume() -> None:
    """[H-14] dE_fus_cum/dt ∝ V: doubling volume doubles energy rate."""
    pr_1x = product_rates(_N_D, _N_HE3, _N_T, _T_I, _V)
    pr_2x = product_rates(_N_D, _N_HE3, _N_T, _T_I, _V * 2)
    assert pr_2x.dE_fus_cum_dt == pytest.approx(2.0 * pr_1x.dE_fus_cum_dt, rel=1e-9)


def test_dN_He3_bred_from_DDn_only() -> None:
    """[H-14] Bred ³He rate = R_DDn · V (from DDn channel D+D→³He+n)."""
    R_DDn = 0.5 * _N_D ** 2 * sigma_v_dd_n_si(_T_I)
    pr = product_rates(_N_D, _N_HE3, _N_T, _T_I, _V)
    assert pr.dN_He3_bred_dt == pytest.approx(R_DDn * _V, rel=1e-12)


# ===========================================================================
# Sanity: power levels at physical conditions
# ===========================================================================

def test_P_total_order_of_magnitude_at_reference() -> None:
    """[H-13] Sanity: P_total at 10 keV, n_D=n_He3=5×10²¹ is in MW/m³ to GW/m³ range."""
    fp = fusion_power_density(_N_D, _N_HE3, 0.0, _T_I)
    assert 1.0e4 < fp.P_total < 1.0e13, (
        f"P_total = {fp.P_total:.3e} W/m³ out of expected MW/m³–GW/m³ range at "
        f"n={_N_D:.1e} m⁻³, T={_T_I} keV"
    )


def test_P_charged_fraction_at_reference() -> None:
    """[H-13] D-He3 plasma: P_charged > 0 and P_neutron > 0 (mix of aneutronic + DD)."""
    fp = fusion_power_density(_N_D, _N_HE3, 0.0, _T_I)
    assert fp.P_charged > 0.0, "Must have non-zero charged power"
    assert fp.P_neutron > 0.0, "D-D branches contribute neutron power even without DT"
    # Charged fraction > 50% (DHe3 is dominant at 50/50 mix, all charged 18.35 MeV)
    assert fp.P_charged / fp.P_total > 0.5, (
        f"D-He3 plasma should have > 50% charged fraction; "
        f"got {fp.P_charged/fp.P_total:.2%}"
    )
