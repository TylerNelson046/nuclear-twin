"""Phase 9 gate tests: [H-16] stability proxies and [H-17] Lawson triple product.

FaithfulHelionSpec.md §3.10:
  (1) s* = r_s/ρ_i and E = l_s/(2·r_s) compute correctly.
  (2) Out-of-envelope inputs emit explicit band warnings (not silent).
  (3) Φ = n_i · T_i · τ_E matches hand computation.
  (4) Diagnostics are labeled as 0D proxies — no tilt dynamics claim.
"""

from __future__ import annotations

import pytest

import config as cfg
from physics.helion.stability import (
    StabilityProxies,
    elongation,
    evaluate_stability_proxies,
    kinetic_parameter,
    lawson_triple_product,
    s_star_over_elongation,
)
from physics.helion.transport import confinement_time, gyroradius_deuteron

# Trenta anchor (FaithfulHelionSpec.md §8) — large-radius, kinetic-tilt warning expected
_TRENTA_R_S = 0.06
_TRENTA_B_W = 8.0
_TRENTA_T_I = 8.0
_TRENTA_L_S = 0.24          # E = 2.0
_TRENTA_N_I = 8.0e22
_TRENTA_TAU_E = 4.0e-5


# ===========================================================================
# [H-16] s* and elongation — hand arithmetic
# ===========================================================================

def test_kinetic_parameter_matches_hand_rho_i() -> None:
    """s* = r_s / ρ_i with [H-11] thermal-deuteron gyroradius."""
    rho_i = gyroradius_deuteron(_TRENTA_T_I, _TRENTA_B_W)
    expected = _TRENTA_R_S / rho_i
    got = kinetic_parameter(_TRENTA_R_S, _TRENTA_T_I, _TRENTA_B_W)
    assert got == pytest.approx(expected, rel=1e-12)
    assert got == pytest.approx(26.2, rel=0.02)


def test_elongation_matches_definition() -> None:
    """E = l_s / (2·r_s)."""
    assert elongation(_TRENTA_R_S, _TRENTA_L_S) == pytest.approx(2.0, rel=1e-12)


def test_s_star_over_elongation_ratio() -> None:
    s_star = kinetic_parameter(_TRENTA_R_S, _TRENTA_T_I, _TRENTA_B_W)
    E = elongation(_TRENTA_R_S, _TRENTA_L_S)
    assert s_star_over_elongation(s_star, E) == pytest.approx(s_star / E, rel=1e-12)


# ===========================================================================
# [H-17] Lawson triple product
# ===========================================================================

def test_lawson_triple_product_hand_computation() -> None:
    """Φ = n_i · T_i · τ_E at Trenta anchor."""
    expected = _TRENTA_N_I * _TRENTA_T_I * _TRENTA_TAU_E
    got = lawson_triple_product(_TRENTA_N_I, _TRENTA_T_I, _TRENTA_TAU_E)
    assert got == pytest.approx(expected, rel=1e-12)
    assert got == pytest.approx(2.56e19, rel=1e-3)


def test_evaluate_includes_lawson_when_densities_supplied() -> None:
    tau = confinement_time(_TRENTA_R_S, _TRENTA_T_I, _TRENTA_B_W)
    diag = evaluate_stability_proxies(
        _TRENTA_R_S, _TRENTA_L_S, _TRENTA_T_I, _TRENTA_B_W,
        n_i=_TRENTA_N_I, tau_E=tau,
    )
    assert diag.lawson_triple_product is not None
    assert diag.lawson_triple_product == pytest.approx(
        _TRENTA_N_I * _TRENTA_T_I * tau, rel=1e-12,
    )


# ===========================================================================
# [H-16] band warnings — must fire, not stay silent
# ===========================================================================

def test_trenta_triggers_s_star_over_E_warning() -> None:
    """Large-radius Trenta sits outside s*/E ≲ 3 kinetic envelope."""
    diag = evaluate_stability_proxies(
        _TRENTA_R_S, _TRENTA_L_S, _TRENTA_T_I, _TRENTA_B_W,
    )
    assert not diag.in_band
    assert len(diag.warnings) >= 1
    assert any("s*/E" in w for w in diag.warnings)


def test_low_elongation_triggers_warning() -> None:
    """E < HELION_STABILITY_ELONGATION_MIN warns on MHD tilt margin."""
    diag = evaluate_stability_proxies(
        r_s=0.06,
        l_s=0.06,          # E = 0.5
        T_i_keV=2.0,
        B_w=2.0,
    )
    assert not diag.in_band
    assert any("Elongation" in w for w in diag.warnings)


def test_kinetic_envelope_in_band_no_warnings() -> None:
    """Small, elongated configuration inside s*/E envelope."""
    r_s = 0.02
    l_s = 0.32          # E = 8
    T_i_keV = 2.0
    B_w = 2.0
    diag = evaluate_stability_proxies(r_s, l_s, T_i_keV, B_w)
    assert diag.s_star_over_E <= cfg.HELION_STABILITY_S_STAR_OVER_E_MAX
    assert diag.elongation >= cfg.HELION_STABILITY_ELONGATION_MIN
    assert diag.in_band
    assert diag.warnings == ()


# ===========================================================================
# Proxy labeling — no claim of resolving tilt dynamics
# ===========================================================================

def test_proxy_disclaimer_present() -> None:
    diag = evaluate_stability_proxies(0.06, 0.24, 8.0, 8.0)
    assert isinstance(diag, StabilityProxies)
    assert "0D stability proxies" in diag.proxy_disclaimer
    assert "do not evolve tilt" in diag.proxy_disclaimer.lower()


def test_elongation_rejects_nonpositive_radius() -> None:
    with pytest.raises(ValueError, match="r_s must be positive"):
        elongation(0.0, 0.1)


def test_s_star_over_elongation_rejects_nonpositive_E() -> None:
    with pytest.raises(ValueError, match="elongation must be positive"):
        s_star_over_elongation(1.0, 0.0)
