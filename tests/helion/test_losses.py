"""Step 5 gate tests: Bremsstrahlung [H-10] and confinement/transport [H-11], [H-11a].

FaithfulHelionSpec.md §9 Step 5 gate:
  (1) Reproduce the Trenta anchor: τ_E ≈ 4×10⁻⁵ s at r_s≈0.06 m, B_w≈8 T, T_i≈8 keV.
  (2) Confirm bremsstrahlung is a major loss channel at D-He³ conditions.
  (3) Reproduce the [H-11a] C_τ calibration arithmetic from the Trenta anchor as a
      documented unit test; confirm C_τ ≈ 2.5×10⁻⁵ s/m.
  (4) State which ρ_i definition is used (thermal √2, not mean-energy √3).

Trenta device conditions (FaithfulHelionSpec.md §8):
    r_s  ≈ 0.06 m
    B_w  ≈ 8 T
    T_i  ≈ 8 keV,  T_e ≈ 1 keV    (9 keV bulk; 8 keV ion / 1 keV electron)
    n    ≈ 8×10²² m⁻³ (interpreted as total ion density n_i; 50/50 D:He³ → n_D=n_He3=4×10²²)
    τ_E  ≈ 4×10⁻⁵ s

[H-11a] Calibration arithmetic (worked, from spec §3.6 — reproduced below):
    ρ_i = √(2 · m_D · 8·keV_J) / (e · 8) ≈ 2.29×10⁻³ m    [thermal √2 definition]
    C_τ = τ_E · ρ_i / r_s² = (4×10⁻⁵ · 2.29×10⁻³) / (0.06²) ≈ 2.54×10⁻⁵ s/m
    → rounded to 2.5×10⁻⁵ s/m in config (1.5% below exact; within 5% test tolerance)
"""

import math

import pytest

import config as cfg
from physics.helion.radiation import bremsstrahlung_power, z_effective
from physics.helion.transport import (
    confinement_time,
    density_loss_rate,
    gyroradius_deuteron,
    transport_power,
)

# ---------------------------------------------------------------------------
# Trenta anchor conditions (FaithfulHelionSpec.md §8)
# ---------------------------------------------------------------------------
_TRENTA_R_S    = 0.06      # separatrix radius [m]
_TRENTA_B_W    = 8.0       # compression field [T]
_TRENTA_T_I    = 8.0       # ion temperature [keV]
_TRENTA_T_E    = 1.0       # electron temperature [keV]
_TRENTA_TAU_E  = 4.0e-5    # confinement time target [s]

# 50/50 D:He³ at n_i = 8×10²² → n_D = n_He3 = 4×10²² m⁻³; n_e = 1.2×10²³ m⁻³
_TRENTA_N_D    = 4.0e22    # [m⁻³]
_TRENTA_N_HE3  = 4.0e22    # [m⁻³]
_TRENTA_N_E    = 1.2e23    # [m⁻³]  (= n_D + 2·n_He3 by [H-1])

# [H-11a] hand-computed ρ_i at Trenta conditions (reproduced from spec §3.6):
# ρ_i = √(2 · 3.343583e-27 · 8 · 1.602176634e-16) / (1.602176634e-19 · 8)
_TRENTA_RHO_I  = 2.284e-3  # [m] — spec quotes ≈ 2.29e-3 m (rounded; our value to 4 sig. fig.)

# Derived C_τ from Trenta: τ_E · ρ_i / r_s²
_C_TAU_DERIVED = _TRENTA_TAU_E * _TRENTA_RHO_I / _TRENTA_R_S ** 2   # ≈ 2.54×10⁻⁵ s/m


# ===========================================================================
# [H-10] Z_eff
# ===========================================================================

def test_z_eff_50_50_D_He3_exact() -> None:
    """[H-10] Z_eff = 5/3 for a pure 50/50 D:He³ plasma (spec §3.5)."""
    z = z_effective(1.0e22, 1.0e22, 0.0)
    assert z == pytest.approx(5.0 / 3.0, rel=1e-9), (
        f"Z_eff for 50/50 D:He³ should be 5/3 ≈ 1.667; got {z:.6f}"
    )


def test_z_eff_pure_D() -> None:
    """[H-10] Z_eff = 1 for a pure deuterium plasma (Z_D = 1)."""
    z = z_effective(1.0e22, 0.0, 0.0)
    assert z == pytest.approx(1.0, rel=1e-9)


def test_z_eff_pure_He3() -> None:
    """[H-10] Z_eff = 2 for a pure He³ plasma (Z_He3 = 2)."""
    z = z_effective(0.0, 1.0e22, 0.0)
    assert z == pytest.approx(2.0, rel=1e-9)


def test_z_eff_increases_with_He3_fraction() -> None:
    """[H-10] Z_eff increases as He³ fraction rises (higher average Z²/Z)."""
    z_D_rich  = z_effective(9.0e22, 1.0e22, 0.0)
    z_equal   = z_effective(5.0e22, 5.0e22, 0.0)
    z_He3_rich = z_effective(1.0e22, 9.0e22, 0.0)
    assert 1.0 < z_D_rich < z_equal < z_He3_rich < 2.0


# ===========================================================================
# [H-10] Bremsstrahlung power density
# ===========================================================================

def test_brem_positive_at_trenta_conditions() -> None:
    """[H-10] P_brem > 0 at Trenta D-He³ conditions."""
    P = bremsstrahlung_power(_TRENTA_N_D, _TRENTA_N_HE3, 0.0, _TRENTA_T_E)
    assert P > 0.0


def test_brem_zero_at_zero_Te() -> None:
    """[H-10] P_brem = 0 when T_e ≤ 0 (guard against sqrt of negative)."""
    P = bremsstrahlung_power(_TRENTA_N_D, _TRENTA_N_HE3, 0.0, 0.0)
    assert P == 0.0
    P_neg = bremsstrahlung_power(_TRENTA_N_D, _TRENTA_N_HE3, 0.0, -1.0)
    assert P_neg == 0.0


def test_brem_scales_as_ne_squared() -> None:
    """[H-10] Doubling n_e → 4× P_brem (P_brem ∝ n_e²)."""
    P_1x = bremsstrahlung_power(1.0e22, 1.0e22, 0.0, 1.0)
    P_2x = bremsstrahlung_power(2.0e22, 2.0e22, 0.0, 1.0)
    # n_e doubles (n_e = n_D + 2·n_He3), so P_brem should × 4
    assert P_2x / P_1x == pytest.approx(4.0, rel=1e-6), (
        f"P_brem should be 4× when n doubled; got ratio {P_2x/P_1x:.4f}"
    )


def test_brem_scales_as_sqrt_Te() -> None:
    """[H-10] P_brem ∝ √T_e: 4× T_e → 2× P_brem."""
    P_1 = bremsstrahlung_power(_TRENTA_N_D, _TRENTA_N_HE3, 0.0, 1.0)
    P_4 = bremsstrahlung_power(_TRENTA_N_D, _TRENTA_N_HE3, 0.0, 4.0)
    assert P_4 / P_1 == pytest.approx(2.0, rel=1e-9), (
        f"P_brem ∝ √T_e: 4× T_e should give 2× P_brem; got {P_4/P_1:.4f}"
    )


def test_brem_major_loss_at_trenta() -> None:
    """[H-10] STEP 5 GATE: bremsstrahlung is a major loss at D-He³ Trenta conditions.

    At n_D = n_He3 = 4×10²² m⁻³, T_e = 1 keV, Z_eff = 5/3:
        P_brem = 5.35e-37 · (5/3) · (1.2e23)² · 1 ≈ 1.28×10¹⁰ W/m³  (12.8 GW/m³)

    This is significant (not negligible): it represents a major electron energy drain.
    Per spec §3.5, brem is expected to be a dominant loss at D-He³ conditions; the
    favorable T_i/T_e ≈ 10 ratio suppresses it but does not eliminate it.
    Threshold: P_brem > 1 GW/m³ = 10⁹ W/m³ at Trenta conditions.
    """
    P = bremsstrahlung_power(_TRENTA_N_D, _TRENTA_N_HE3, 0.0, _TRENTA_T_E)
    assert P > 1.0e9, (
        f"[H-10] STEP 5 GATE FAIL: P_brem = {P:.3e} W/m³ at Trenta conditions; "
        f"expected > 1 GW/m³. Bremsstrahlung must be a major loss channel."
    )


def test_brem_suppressed_by_high_Ti_Te_ratio() -> None:
    """[H-10] High T_i/T_e ratio suppresses brem (√T_e factor).

    At T_i/T_e = 10 (T_e = 1 keV), P_brem is √10 ≈ 3.16× lower than at T_e = T_i = 10 keV.
    This is why the FRC D-He³ scheme works: keeping T_e low reduces radiation
    while T_i drives fusion (per spec §3.5 and R7 discussion).
    """
    # Same n; compare T_e = 1 keV (FRC) vs T_e = 10 keV (fully equilibrated)
    P_frc   = bremsstrahlung_power(_TRENTA_N_D, _TRENTA_N_HE3, 0.0, T_e_keV=1.0)
    P_equil = bremsstrahlung_power(_TRENTA_N_D, _TRENTA_N_HE3, 0.0, T_e_keV=10.0)
    ratio = P_equil / P_frc
    assert ratio == pytest.approx(math.sqrt(10.0), rel=1e-9), (
        f"P_brem ratio (T_e=10)/(T_e=1) should be √10 ≈ 3.16; got {ratio:.4f}"
    )


# ===========================================================================
# [H-11a] Gyroradius and C_τ calibration arithmetic (Trenta anchor)
# ===========================================================================

def test_gyroradius_trenta_anchor() -> None:
    """[H-11a] ρ_i ≈ 2.29×10⁻³ m at T_i=8 keV, B_w=8 T (thermal √2 definition).

    Spec §3.6 [H-11a] worked anchor:
        ρ_i = √(2 · 3.344e-27 · 8 · 1.602e-16) / (1.602e-19 · 8) ≈ 2.29×10⁻³ m

    This test verifies our formula (using config constants) reproduces the spec value
    to 1%. Confirms: thermal (√2) definition is used, not mean-energy (√3).
    """
    rho_i = gyroradius_deuteron(_TRENTA_T_I, _TRENTA_B_W)
    assert rho_i == pytest.approx(2.29e-3, rel=0.01), (
        f"[H-11a] ρ_i = {rho_i:.4e} m at T_i=8 keV, B_w=8 T; expected ≈ 2.29e-3 m (±1%). "
        f"Check: using thermal √2 definition, not mean-energy √3."
    )


def test_gyroradius_scales_inversely_with_Bw() -> None:
    """[H-11] ρ_i ∝ 1/B_w: doubling B_w halves ρ_i."""
    rho_4T  = gyroradius_deuteron(8.0, 4.0)
    rho_8T  = gyroradius_deuteron(8.0, 8.0)
    assert rho_4T / rho_8T == pytest.approx(2.0, rel=1e-9)


def test_gyroradius_scales_as_sqrt_Ti() -> None:
    """[H-11] ρ_i ∝ √T_i: 4× T_i → 2× ρ_i."""
    rho_2 = gyroradius_deuteron(2.0, 8.0)
    rho_8 = gyroradius_deuteron(8.0, 8.0)
    assert rho_8 / rho_2 == pytest.approx(math.sqrt(4.0), rel=1e-9)


def test_c_tau_calibration_arithmetic() -> None:
    """[H-11a] Reproduce C_τ calibration arithmetic from the Trenta anchor.

    From FaithfulHelionSpec.md §3.6 [H-11a]:
        ρ_i ≈ 2.29×10⁻³ m  at  T_i=8 keV, B_w=8 T
        C_τ = τ_E · ρ_i / r_s² = (4×10⁻⁵ · 2.29×10⁻³) / (0.06²) ≈ 2.54×10⁻⁵ s/m
        → pinned to 2.5×10⁻⁵ s/m in config (rounded from 2.54e-5; 1.5% below exact).

    This test:
      (a) Derives C_τ from gyroradius_deuteron() and the Trenta anchor.
      (b) Confirms the derived value matches config.HELION_C_TAU to 5%
          (accounting for the spec's intentional rounding).
      (c) Reports the derived value so it can be pinned or updated with a new anchor.

    ρ_i definition used: thermal (√2) — see module docstring for the explicit comparison.
    r_s used (not r_o): 0.06 m at the separatrix — see module docstring.
    """
    rho_i = gyroradius_deuteron(_TRENTA_T_I, _TRENTA_B_W)
    c_tau_derived = _TRENTA_TAU_E * rho_i / _TRENTA_R_S ** 2   # s/m

    # (a) Derived ρ_i must match the spec's hand-calculated value to 1%
    assert rho_i == pytest.approx(2.29e-3, rel=0.01), (
        f"[H-11a] ρ_i = {rho_i:.4e} m; spec quotes ≈ 2.29e-3 m"
    )

    # (b) Derived C_τ must match config HELION_C_TAU to 5% (rounding tolerance)
    assert c_tau_derived == pytest.approx(cfg.HELION_C_TAU, rel=0.05), (
        f"[H-11a] Derived C_τ = {c_tau_derived:.3e} s/m; "
        f"config HELION_C_TAU = {cfg.HELION_C_TAU:.3e} s/m. "
        f"Discrepancy > 5% — re-pin C_TAU if a better anchor is available."
    )

    # (c) Derived value is close to the spec's quoted ≈ 2.5×10⁻⁵
    assert c_tau_derived == pytest.approx(2.5e-5, rel=0.05), (
        f"[H-11a] Derived C_τ = {c_tau_derived:.3e} s/m; spec quotes ~2.5e-5 s/m"
    )


# ===========================================================================
# [H-11] Confinement time — STEP 5 GATE
# ===========================================================================

def test_confinement_time_trenta_anchor() -> None:
    """[H-11] STEP 5 GATE: τ_E ≈ 4×10⁻⁵ s at Trenta conditions.

    FaithfulHelionSpec.md §8 anchor:
        r_s = 0.06 m, B_w = 8 T, T_i = 8 keV  →  τ_E ≈ 4×10⁻⁵ s

    C_τ = 2.5e-5 s/m (config) was rounded from the exact ~2.54e-5 s/m, so
    τ_E from the code will be ~3.94e-5 s (1.5% below the anchor). The 5%
    tolerance covers both this rounding and the spec's own ±uncertainty in the
    quoted 4×10⁻⁵ s (the Trenta anchor is not a hard simulation target).
    """
    tau_E = confinement_time(_TRENTA_R_S, _TRENTA_T_I, _TRENTA_B_W)
    assert tau_E == pytest.approx(_TRENTA_TAU_E, rel=0.05), (
        f"[H-11] STEP 5 GATE FAIL: τ_E = {tau_E:.3e} s at Trenta conditions; "
        f"expected ≈ 4×10⁻⁵ s (±5%). "
        f"rho_i = {gyroradius_deuteron(_TRENTA_T_I, _TRENTA_B_W):.4e} m, "
        f"C_tau = {cfg.HELION_C_TAU:.3e} s/m."
    )


def test_tau_N_scales_as_rs_squared() -> None:
    """[H-11] τ_N ∝ r_s²: doubling r_s → 4× τ_N (at fixed T_i, B_w)."""
    tau_1 = confinement_time(0.03, _TRENTA_T_I, _TRENTA_B_W)
    tau_2 = confinement_time(0.06, _TRENTA_T_I, _TRENTA_B_W)
    assert tau_2 / tau_1 == pytest.approx(4.0, rel=1e-9)


def test_tau_N_increases_with_Bw() -> None:
    """[H-11] Higher B_w → smaller ρ_i → longer τ_N (compression improves confinement)."""
    tau_low  = confinement_time(_TRENTA_R_S, _TRENTA_T_I, 4.0)
    tau_high = confinement_time(_TRENTA_R_S, _TRENTA_T_I, 8.0)
    assert tau_high > tau_low, (
        f"τ_N should increase with B_w; got τ(4T)={tau_low:.3e}, τ(8T)={tau_high:.3e}"
    )


def test_tau_N_decreases_with_Ti() -> None:
    """[H-11] Higher T_i → larger ρ_i → shorter τ_N (hotter plasma escapes faster)."""
    tau_cool = confinement_time(_TRENTA_R_S, 4.0, _TRENTA_B_W)
    tau_hot  = confinement_time(_TRENTA_R_S, 16.0, _TRENTA_B_W)
    assert tau_hot < tau_cool


# ===========================================================================
# Transport power and particle loss
# ===========================================================================

def test_transport_power_positive() -> None:
    """[H-11] P_trans > 0 for positive density and temperature (energy leaving plasma)."""
    tau_E = confinement_time(_TRENTA_R_S, _TRENTA_T_I, _TRENTA_B_W)
    P = transport_power(1.0e22, 5.0, tau_E)
    assert P > 0.0


def test_transport_power_scales_with_density() -> None:
    """[H-11] P_trans ∝ n_α: doubling density doubles transport loss."""
    tau_E = confinement_time(_TRENTA_R_S, _TRENTA_T_I, _TRENTA_B_W)
    P1 = transport_power(1.0e22, 5.0, tau_E)
    P2 = transport_power(2.0e22, 5.0, tau_E)
    assert P2 / P1 == pytest.approx(2.0, rel=1e-9)


def test_transport_power_scales_with_temperature() -> None:
    """[H-11] P_trans ∝ T_α: 4× temperature → 4× transport loss."""
    tau_E = confinement_time(_TRENTA_R_S, _TRENTA_T_I, _TRENTA_B_W)
    P1 = transport_power(1.0e22, 2.0, tau_E)
    P2 = transport_power(1.0e22, 8.0, tau_E)
    assert P2 / P1 == pytest.approx(4.0, rel=1e-9)


def test_density_loss_rate_negative() -> None:
    """[H-11] dn/dt = −n/τ_N is always ≤ 0 (particles leave, they do not arrive)."""
    tau_N = confinement_time(_TRENTA_R_S, _TRENTA_T_I, _TRENTA_B_W)
    dn = density_loss_rate(1.0e22, tau_N)
    assert dn < 0.0


def test_density_loss_rate_zero_at_zero_density() -> None:
    """[H-11] dn/dt = 0 when n = 0 (empty plasma has no transport loss)."""
    tau_N = confinement_time(_TRENTA_R_S, _TRENTA_T_I, _TRENTA_B_W)
    dn = density_loss_rate(0.0, tau_N)
    assert dn == pytest.approx(0.0, abs=1.0)


def test_density_loss_rate_formula() -> None:
    """[H-11] dn/dt = −n/τ_N exactly."""
    n = 5.0e22
    tau_N = 3.0e-5
    dn = density_loss_rate(n, tau_N)
    assert dn == pytest.approx(-n / tau_N, rel=1e-12)
