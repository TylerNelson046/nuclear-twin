"""§5.3 gate tests: the Lackner dispute plot rendered from our own [H-9]/[H-13].

HelionTwoModeSpec.md §5.3 / FaithfulHelionSpec.md §3.4 / S5:
  (1) Ordering — across the reactor-temperature band P_ei > P_fus (matches Lackner).
      FAIL condition: P_fus > P_ei anywhere in band would contradict the established
      finding and must be investigated before proceeding.
  (2) Magnitude — the computed P_ei/P_fus is within the right ORDER OF MAGNITUDE of
      Lackner's published S5 figures (~10× at 100 keV, ~100× at 40 keV). Sanity, not
      exact: closure assumptions differ.
  (3) Derived-only — no state vector / ODE RHS change; pure parametric diagnostic that
      reuses the SAME equipartition_power [H-9] and fusion_power_density [H-13] engine.
  (4) Density-independence of the ratio (P_ei ∝ n_e·n_i, P_fus ∝ n_i², ratio ∝ n_e/n_i):
      the contested ordering does not depend on the chosen burn density.
"""

from __future__ import annotations

import math

import numpy as np

import config as cfg
from physics.helion.dispute import (
    LacknerDispute,
    burn_densities,
    dispute_curves,
    evaluate_lackner_dispute,
    ratio_at,
)
from physics.helion.equilibrium import quasineutrality


def test_burn_densities_reconstruct_n_e():
    """[H-1] burn_densities splits n_e back into D/³He at the locked mix."""
    n_e = cfg.HELION_DISPUTE_N_E_BURN
    n_D, n_He3 = burn_densities(n_e)
    assert n_D > 0.0 and n_He3 > 0.0
    assert math.isclose(quasineutrality(n_D, n_He3, 0.0), n_e, rel_tol=1e-12)
    # locked 50/50 fuel mix → equal ion densities
    assert math.isclose(n_D, n_He3, rel_tol=1e-12)


def test_pei_exceeds_pfus_across_band():
    """(1) Ordering gate — P_ei > P_fus across the whole reactor band (Lackner side)."""
    d = evaluate_lackner_dispute()
    assert d.assumed_ratio == cfg.TI_TE_RATIO_CEILING
    assert bool(np.all(d.P_ei_Wm3 > d.P_fus_Wm3)), (
        "P_fus exceeds P_ei somewhere in band — contradicts Lackner (S5); investigate"
    )
    assert d.pei_exceeds_pfus_in_band is True
    assert bool(np.all(d.ratio_array > 1.0))


def test_magnitudes_match_s5_order_of_magnitude():
    """(2) Magnitude gate — computed ratio within an order of magnitude of S5 anchors."""
    d = evaluate_lackner_dispute()
    _, pub40, model40 = d.ref_40keV
    _, pub100, model100 = d.ref_100keV
    # "within the right order of magnitude" → |log10(model/published)| < 1
    assert abs(math.log10(model40 / pub40)) < 1.0, f"40 keV: model {model40} vs S5 {pub40}"
    assert abs(math.log10(model100 / pub100)) < 1.0, f"100 keV: model {model100} vs S5 {pub100}"
    # 100 keV anchor should be a tight reproduction (~10×)
    assert 5.0 < model100 < 20.0
    # 40 keV anchor is the larger ratio (drain dominates more at lower T_i)
    assert model40 > model100


def test_ratio_is_density_independent():
    """(4) The contested ordering/ratio is ~independent of the burn density chosen.

    P_ei ∝ n_e·n_i and P_fus ∝ n_i², so P_ei/P_fus ∝ n_e/n_i ≈ const by [H-1]. The only
    residual dependence is logarithmic, through the Coulomb log λ_ei ∝ ln√n_e [H-9]:
    two decades of density shift the ratio by <20%, not the 100× the powers move.
    """
    r_lo = ratio_at(60.0, cfg.TI_TE_RATIO_CEILING, 1.0e22)
    r_hi = ratio_at(60.0, cfg.TI_TE_RATIO_CEILING, 1.0e24)
    assert math.isclose(r_lo, r_hi, rel_tol=0.20)
    # ordering (P_ei > P_fus) is preserved at both density extremes
    assert r_lo > 1.0 and r_hi > 1.0


def test_curves_shapes_and_finiteness():
    """(3) Diagnostic emits finite, positive, correctly-shaped curves."""
    d = evaluate_lackner_dispute()
    n = cfg.HELION_DISPUTE_N_POINTS
    assert d.T_i_keV.shape == (n,) == d.P_ei_Wm3.shape == d.P_fus_Wm3.shape
    assert np.all(np.isfinite(d.P_ei_Wm3)) and np.all(d.P_ei_Wm3 > 0.0)
    assert np.all(np.isfinite(d.P_fus_Wm3)) and np.all(d.P_fus_Wm3 > 0.0)
    assert isinstance(d, LacknerDispute)
    assert "S5" in d.disclaimer and "device" in d.disclaimer


def test_zero_ratio_rejected():
    """Guard — a non-positive assumed ratio is rejected (no silent divide)."""
    Ti = np.array([40.0, 100.0])
    try:
        dispute_curves(Ti, 0.0, cfg.HELION_DISPUTE_N_E_BURN)
    except ValueError:
        return
    raise AssertionError("expected ValueError for ratio <= 0")
