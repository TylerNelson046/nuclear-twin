# LEGACY — frozen helion/ package (pre-FaithfulHelionSpec). Authoritative gates: tests/helion/
# tests/validation/test_bremsstrahlung.py — Bremsstrahlung unit/units regression.
#
# Guards the fix for the cm³ vs m³ unit error in config.C_BREM (Eq II.1.2c):
# SPEC quotes the SI coefficient 5.34e-37 (n_e[m⁻³], W/m³) but the Helion engine
# works in cm⁻³ / W·cm³, so the cm-consistent value is 5.34e-31. Using the SI
# constant with cm⁻³ densities under-counts P_brem by 10⁶ and made Pfus/Pbrem read
# ~6 orders of magnitude too high. See helion/config.py "SPEC DISCREPANCY" note.
#
# Standard formula (cm units):  P_brem[W/cm³] = 5.34e-31 · Z_eff · n_e[cm⁻³]² · √T[keV]
# Z_eff carries the ion-charge weighting (He-3 is Z=2 → Z_eff≈1.67 for 50/50 D-He3).

from __future__ import annotations

import math

import pytest

pytestmark = pytest.mark.legacy_helion

from helion.config import C_BREM, C_BREM_SI, ELECTRON_REST_KEV
from helion.physics.energy_balance import pfus_pbrem_ratio
from helion.physics.losses import p_bremsstrahlung, relativistic_correction

# 50/50 D(Z=1)/He-3(Z=2) effective charge: ΣnᵢZᵢ²/n_e = 2.5n / 1.5n = 5/3.
Z_EFF_DHE3 = 5.0 / 3.0


def test_c_brem_is_cm_consistent() -> None:
    """C_BREM is the SI coefficient converted to cm units (×10⁶)."""
    # 5.34e-37 [W·m³] · (1e6)² cm⁻³→m⁻³ ÷ 1e6 W/m³→W/cm³ = 5.34e-31 [W·cm³]
    assert C_BREM == pytest.approx(C_BREM_SI * 1e6, rel=1e-12)


def test_brem_matches_standard_formula_in_cm_units() -> None:
    """At n_e=1e14 cm⁻³, T=100 keV the density matches the standard cm formula."""
    n_e, T = 1.0e14, 100.0  # 1e14 cm⁻³ == 1e20 m⁻³
    expected_classical = 5.34e-31 * Z_EFF_DHE3 * n_e * n_e * math.sqrt(T)  # W/cm³
    got = p_bremsstrahlung(n_e, T, Z_EFF_DHE3)
    # got includes the relativistic factor; divide it back out for the classical check
    assert got / relativistic_correction(T) == pytest.approx(expected_classical, rel=1e-9)


def test_relativistic_correction_material_above_100kev() -> None:
    """f_rel ≈ 1 at low T, materially > 1 at the burn point (~+23% at 100 keV)."""
    assert relativistic_correction(0.0) == pytest.approx(1.0)
    assert relativistic_correction(100.0) > 1.2
    # monotonically increasing with temperature
    assert relativistic_correction(200.0) > relativistic_correction(100.0)
    # sanity: tied to electron rest mass
    assert ELECTRON_REST_KEV == pytest.approx(511.0)


def test_pfus_pbrem_ratio_order_unity_at_burn_point() -> None:
    """
    Primary regression: at n_e=1e20 m⁻³, T=100 keV, 50/50 D-He3,
    Pfus/Pbrem must come out order 1–10 (was ~6.5e6 before the unit fix).
    """
    n_e_cm3 = 1.0e14            # 1e20 m⁻³
    n_i = n_e_cm3 / 1.5         # n_e = 1.5·n_i for 50/50 D-He3 quasi-neutrality
    ratio = pfus_pbrem_ratio(n_i, 100.0, Z_EFF_DHE3)
    assert 1.0 <= ratio <= 10.0, f"Pfus/Pbrem = {ratio:.3g}, expected order 1–10"
