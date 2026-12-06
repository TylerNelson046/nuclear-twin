# LEGACY — frozen helion/ package (pre-FaithfulHelionSpec). Authoritative gates: tests/helion/
# tests/validation/test_compression.py — 4.2: Compression-physics anchor.
#
# Validates adiabatic compression laws (Eqs II.1.4a-c) against FRC theory.
#
# On Trenta/Polaris comparison
# ────────────────────────────
# The task asks to compare against published Trenta/Polaris B-field and
# compression-ratio data. Those machines ran on D-T or D-D (not D-He3), so any
# fuel-specific Q comparison is invalid. We validate the compression LAW'S SHAPE only.
#
# Trenta (Helion Gen-6, 2021): press releases report ≥100× plasma energy over
# predecessor. Specific B-fields and compression ratios remain proprietary.
# Polaris (Gen-7, targeting net electricity): no published operational data.
#
# Reference data used here:
#   • Adiabatic FRC compression theory: T_f = T_i × ε^(2/3)    [Eq II.1.4a]
#   • FRC β=1 pressure balance:        B² = K_BETA × n × T     [K_BETA from config]
#   • β=1 B-vs-T scaling:             B ∝ n^(1/2) × T^(1/2),
#     and at fixed fuel (n∝ε, T∝ε^(2/3)): B ∝ ε^(5/6) ∝ T^(5/4)
#
# No pass/fail tolerances are asserted for the Trenta trend comparison (no
# public numbers). Tolerances are set only on the analytical round-trips below.

from __future__ import annotations

import math

import pytest

pytestmark = pytest.mark.legacy_helion

from helion.config import HELION_B_MAX_T, HELION_N_REF_CM3, HELION_T_PRE_KEV, K_BETA
from helion.physics.compression import (
    beta,
    compressed_temperature,
    compression_ratio_from_temperatures,
    peak_density,
    peak_temperature,
)


class TestAdiabaticCompression:
    """Eqs II.1.4a-b: T_f = T_i × ε^(2/3), ε = (T_f/T_i)^(3/2)"""

    def test_round_trip_temperature_ratio(self):
        """ε = f(T_i, T_f), then T_f = g(T_i, ε) should recover T_f."""
        T_i, T_f = HELION_T_PRE_KEV, 100.0   # 2 → 100 keV design point
        eps = compression_ratio_from_temperatures(T_i, T_f)
        T_f_recovered = compressed_temperature(T_i, eps)
        assert T_f_recovered == pytest.approx(T_f, rel=1e-9)

    def test_compression_ratio_at_design_point(self):
        """ε = (100/2)^(3/2) = 353.55 at design pre/post temperatures."""
        eps = compression_ratio_from_temperatures(HELION_T_PRE_KEV, 100.0)
        expected = (100.0 / HELION_T_PRE_KEV) ** 1.5
        assert eps == pytest.approx(expected, rel=1e-9)
        assert eps == pytest.approx(353.55, rel=1e-3)

    def test_no_compression_returns_same_temperature(self):
        """ε=1 → T_f = T_i (identity)."""
        T_i = 5.0
        T_f = compressed_temperature(T_i, 1.0)
        assert T_f == pytest.approx(T_i, rel=1e-12)

    def test_compression_ratio_greater_than_one(self):
        """Any T_f > T_i must give ε > 1."""
        eps = compression_ratio_from_temperatures(2.0, 50.0)
        assert eps > 1.0

    def test_monotonic_temperature_with_compression_ratio(self):
        """Higher ε → higher T_f for fixed T_i."""
        T_i = HELION_T_PRE_KEV
        eps_values = [10, 50, 100, 200, 353, 500]
        T_f_values = [compressed_temperature(T_i, e) for e in eps_values]
        for i in range(len(T_f_values) - 1):
            assert T_f_values[i] < T_f_values[i + 1]

    def test_peak_temperature_alias_matches(self):
        """peak_temperature() is an alias for compressed_temperature()."""
        T_i, eps = 2.0, 100.0
        assert peak_temperature(T_i, eps) == pytest.approx(
            compressed_temperature(T_i, eps), rel=1e-12
        )


class TestBetaAndPressureBalance:
    """FRC β=1 equilibrium: n_max = B²/(K_BETA × T). Derived from II.1.4."""

    def test_peak_density_scales_as_B_squared(self):
        """n_max ∝ B² at fixed T (from β=1 condition)."""
        T = 100.0
        n5T  = peak_density(5.0,  T, T)
        n10T = peak_density(10.0, T, T)
        n20T = peak_density(20.0, T, T)
        ratio_10_5  = n10T / n5T
        ratio_20_10 = n20T / n10T
        assert ratio_10_5  == pytest.approx(4.0, rel=1e-6), "n ∝ B²: doubling B → 4× n"
        assert ratio_20_10 == pytest.approx(4.0, rel=1e-6)

    def test_peak_density_scales_inversely_with_T(self):
        """n_max ∝ 1/T at fixed B (from β=1 condition)."""
        B = HELION_B_MAX_T
        n50  = peak_density(B, 50.0,  50.0)
        n100 = peak_density(B, 100.0, 100.0)
        # Ti + Te = 2T in both cases; doubling T → half n
        assert n50 / n100 == pytest.approx(2.0, rel=1e-6)

    def test_beta_unity_at_design_equilibrium(self):
        """β = 1 when n = n_max(B, T) — by definition of the pressure-balance formula."""
        B = HELION_B_MAX_T
        T = 100.0
        n_max = peak_density(B, T, T)
        beta_val = beta(n_max, T, T, B)
        assert beta_val == pytest.approx(1.0, rel=1e-9)

    def test_beta_exceeds_unity_above_design_density(self):
        """n > n_max → β > 1 (plasma pressure exceeds magnetic pressure → instability)."""
        B = HELION_B_MAX_T
        T = 100.0
        n_max = peak_density(B, T, T)
        assert beta(n_max * 2.0, T, T, B) > 1.0

    def test_beta_below_unity_at_low_density(self):
        """n < n_max → β < 1."""
        B = HELION_B_MAX_T
        T = 100.0
        n_max = peak_density(B, T, T)
        assert beta(n_max * 0.5, T, T, B) == pytest.approx(0.5, rel=1e-9)


class TestBvsTScaling:
    """
    FRC β=1 B-vs-T trend: B ∝ T^(5/4) for adiabatically compressed plasma.

    Derivation: at β=1, B² = K_BETA×n×T; with n∝ε and T∝ε^(2/3),
    eliminating ε gives B ∝ ε^(5/6) and T∝ε^(2/3) → B∝T^(5/4).

    Trenta/Polaris comparison note
    ───────────────────────────────
    Helion's Trenta (Gen-6) and Polaris (Gen-7) machines demonstrate FRC merging
    and compression. Specific B-field vs T data are proprietary and not available
    in peer-reviewed literature. This test validates the SHAPE of the B-vs-T trend
    from FRC theory — not fuel-specific Q or absolute field magnitudes.

    Independent FRC references with similar compression ratios:
    • Slough & Votroubek (2012): FRC θ-pinch compression, field-reversed equilibria.
    • Tuszewski (1988): FRC review, adiabatic compression scaling.
    """

    @staticmethod
    def _B_at_beta1(n_i: float, T_i: float, eps: float) -> float:
        """Compute B at β=1 for plasma adiabatically compressed from (n_i, T_i) by ε."""
        n_f = n_i * eps
        T_f = T_i * eps ** (2.0 / 3.0)
        return math.sqrt(K_BETA * n_f * 2.0 * T_f)   # factor 2 for Ti+Te = 2T

    def test_B_scaling_exponent_vs_T(self):
        """
        Empirically verify B ∝ T^(5/4) by computing log-slope across compression ratios.

        For a factor-of-4 increase in ε (from eps_a to eps_b = 4×eps_a):
          T ratio = (eps_b/eps_a)^(2/3) = 4^(2/3) ≈ 2.520
          B ratio = (eps_b/eps_a)^(5/6) = 4^(5/6) ≈ 3.175
          B ratio / T ratio^(5/4) should equal 1 → validates the scaling.
        """
        n_i = HELION_N_REF_CM3
        T_i = HELION_T_PRE_KEV

        eps_a = 50.0
        eps_b = 200.0

        B_a = self._B_at_beta1(n_i, T_i, eps_a)
        B_b = self._B_at_beta1(n_i, T_i, eps_b)
        T_a = compressed_temperature(T_i, eps_a)
        T_b = compressed_temperature(T_i, eps_b)

        # Log-slope: d(log B)/d(log T) — should be 5/4 = 1.25
        log_slope = math.log(B_b / B_a) / math.log(T_b / T_a)
        print(
            f"\nB-vs-T log-slope at ε=(50→200): {log_slope:.4f} "
            f"(theory 5/4 = 1.25) — Trenta-like compression range"
        )
        assert log_slope == pytest.approx(5.0 / 4.0, rel=1e-6), (
            f"B ∝ T^(5/4) scaling failed: log-slope = {log_slope:.4f}"
        )

    def test_print_trend_trenta_comparison(self, capsys):
        """
        Print B vs T trend over a Trenta-like compression range (ε = 10–500).

        NOTE: Trenta/Polaris absolute B-field values are proprietary. This test
        validates the shape only — no assertion against external data is possible.
        """
        n_i = HELION_N_REF_CM3
        T_i = HELION_T_PRE_KEV

        print(
            "\n=== FRC compression trend: B required at β=1 vs T_f ==="
            "\n  (Shape validation only — Trenta/Polaris absolute data not publicly available)"
            "\n"
            f"  T_i = {T_i} keV,  n_i = {n_i:.1e} cm⁻³\n"
        )
        print(f"  {'ε':>8}  {'T_f [keV]':>12}  {'B_β=1 [T]':>12}  {'n_f [cm⁻³]':>14}")
        for eps in [10, 20, 50, 100, 200, 350, 500]:
            T_f = compressed_temperature(T_i, eps)
            B   = self._B_at_beta1(n_i, T_i, eps)
            n_f = n_i * eps
            print(f"  {eps:>8}  {T_f:>12.1f}  {B:>12.3f}  {n_f:>14.3e}")
        print()

        captured = capsys.readouterr()
        assert "B_β=1" in captured.out          # printed correctly
        assert "Trenta" in captured.out          # disclaimer present
