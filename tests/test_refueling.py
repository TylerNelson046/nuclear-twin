# tests/test_refueling.py — Phase 2 validation for refueling outage sequence.
# Spec ref: Phase 2 validation box, Section I.3, Eqs I.3.3a-c, I.3.4.

import numpy as np
import pytest

from config import (
    B_BOC,
    B_BOC_FIRST_CORE,
    BATCH_MIXING_FACTOR,
    BU_EOC_CALIBRATED,
    OUTAGE_DAYS,
    RAMP_RATE,
)
from models.pwr import refueling
from models.pwr.samarium import samarium_equilibrium


# ---------------------------------------------------------------------------
# Phase boundary / duration tests
# ---------------------------------------------------------------------------

def test_outage_total_duration():
    """Total outage = OUTAGE_DAYS = 30 days = 2 592 000 s."""
    assert abs(refueling.OUTAGE_DAYS_S - OUTAGE_DAYS * 86400.0) < 1.0


def test_phase_boundaries_ordered():
    """Phase boundaries are ordered: 0 < Phase2_end < Phase3_end < OUTAGE_END."""
    assert 0 < refueling.T_PHASE1_END_S
    assert refueling.T_PHASE1_END_S < refueling.T_PHASE2_END_S
    assert refueling.T_PHASE2_END_S < refueling.T_PHASE3_END_S
    assert refueling.T_PHASE3_END_S < refueling.OUTAGE_DAYS_S


# ---------------------------------------------------------------------------
# outage_power_fraction tests
# ---------------------------------------------------------------------------

def test_power_zero_during_shutdown():
    """Phases 1 and 2 (0 – 22 days): power fraction = 0."""
    for t_days in [0.0, 1.0, 2.0, 10.0, 21.9]:
        pf = refueling.outage_power_fraction(t_days * 86400.0)
        assert pf == 0.0, f"P != 0 at outage day {t_days}"


def test_power_low_during_physics_tests():
    """Phase 3 (22–24 days): power fraction = 0.025 (<5%). Section I.3.1"""
    pf = refueling.outage_power_fraction(23.0 * 86400.0)
    assert abs(pf - 0.025) < 1e-9


def test_ramp_starts_at_2_5_pct():
    """Phase 4 begins at 2.5% power. Eq I.3.4"""
    pf_start = refueling.outage_power_fraction(refueling.T_PHASE3_END_S)
    assert abs(pf_start - 0.025) < 1e-9


def test_ramp_reaches_full_power():
    """Phase 4 ramp reaches 100% before outage ends. Eq I.3.4"""
    # Time to reach 100% from 2.5%: (1.0 - 0.025) / RAMP_RATE
    t_full = refueling.T_PHASE3_END_S + refueling.time_to_full_power_s()
    assert t_full <= refueling.OUTAGE_DAYS_S, (
        f"Full power not reached before outage end: t_full = {t_full/86400:.2f} d"
    )
    pf = refueling.outage_power_fraction(t_full)
    assert abs(pf - 1.0) < 1e-6


def test_ramp_duration_approx_96h():
    """Power ramp from 2.5% to 100% at 1%/hr ≈ 97.5 h. Spec target ~96 h. Eq I.3.4"""
    t_full_h = refueling.time_to_full_power_s() / 3600.0
    assert 90.0 < t_full_h < 105.0, (
        f"Ramp duration = {t_full_h:.1f} h, expected ~97 h (~96 h per spec)"
    )


def test_power_capped_at_one():
    """Power fraction never exceeds 1.0 at any outage time. Eq I.3.4"""
    t_scan = np.linspace(0.0, refueling.OUTAGE_DAYS_S * 1.2, 500)
    for t in t_scan:
        pf = refueling.outage_power_fraction(t)
        assert pf <= 1.0 + 1e-12, f"power_frac = {pf} > 1.0 at t = {t/86400:.2f} d"


# ---------------------------------------------------------------------------
# apply_fuel_replacement tests
# ---------------------------------------------------------------------------

def test_bu_reset_batch_mixing():
    """BU_new = BATCH_MIXING_FACTOR × BU_prev. Eq I.3.3a (corrected 3-batch reload).

    SPEC writes (2/3), but a 3-batch reload retains 2/3 of the core averaging 1.5Δ, so
    the new BOC core-average is Δ = 0.5×(2Δ) — BATCH_MIXING_FACTOR = 0.5, not 2/3 (see
    refueling.apply_fuel_replacement SPEC-DEVIATION). This keeps the equilibrium EOC at
    the ~45.9 GWd/tU validation target rather than an unphysical ~68.9."""
    BU_prev = BU_EOC_CALIBRATED
    sm_eq = samarium_equilibrium()
    reset = refueling.apply_fuel_replacement(BU_prev, sm_eq, 0.0)
    expected = BATCH_MIXING_FACTOR * BU_prev
    assert abs(reset['BU'] - expected) < 1e-9


def test_boron_reset_to_boc():
    """Boron reset to B_BOC = 1200 ppm. Eq I.3.3b"""
    sm_eq = samarium_equilibrium()
    reset = refueling.apply_fuel_replacement(BU_EOC_CALIBRATED, sm_eq, 0.0)
    assert abs(reset['B'] - B_BOC) < 1e-9


def test_sm_reset_batch_mixing():
    """Sm_new = BATCH_MIXING_FACTOR × Sm_eq_prev. Eq I.3.3c (corrected 3-batch reload).

    Same batch-mixing correction as BU (see test_bu_reset_batch_mixing): the fresh 1/3
    carries Sm=0, the retained 2/3 carries the prior equilibrium Sm."""
    sm_eq = samarium_equilibrium()
    reset = refueling.apply_fuel_replacement(BU_EOC_CALIBRATED, sm_eq, 0.0)
    assert abs(reset['Sm'] - BATCH_MIXING_FACTOR * sm_eq) < 1e-30


def test_fresh_fuel_zero_bu():
    """Reset with BU_prev = 0 (fresh core) leaves BU = 0. Eq I.3.3a"""
    sm_eq = samarium_equilibrium()
    reset = refueling.apply_fuel_replacement(0.0, sm_eq, 0.0)
    assert reset['BU'] == 0.0


# ---------------------------------------------------------------------------
# Integration test — outage within full cycle
# ---------------------------------------------------------------------------

def test_boron_resets_to_boc_after_refueling():
    """After refueling, boron rises back toward the *incoming* cycle's B_BOC.

    Day-22 fuel reset starts the next cycle's boron letdown (Eqs I.2.4, I.3.3b).
    For a 1-cycle run the post-outage ramp is tagged as cycle 2, so boron tracks
    boron_boc_for_cycle(2), not the first-core value.
    """
    from models.pwr.burnup import boron_boc_for_cycle
    from solvers.long_scale import run_pwr_long

    result = run_pwr_long(n_cycles=1)
    B = result['B']
    B_next = boron_boc_for_cycle(2)

    # Last output point is end of power ascension for the incoming cycle.
    # The ramp only adds a small amount of burnup, so B stays near B_next.
    B_ramp_end = B[-1]
    assert B_ramp_end > 0.90 * B_next, (
        f"Boron at end of ramp = {B_ramp_end:.0f} ppm, "
        f"expected > 90% of cycle-2 B_BOC ({B_next:.0f} ppm)"
    )
    # Must not spike to first-core boron after the first reload
    assert B_ramp_end < 0.95 * B_BOC_FIRST_CORE, (
        f"Boron at end of ramp = {B_ramp_end:.0f} ppm still near first-core "
        f"B_BOC_FIRST_CORE={B_BOC_FIRST_CORE:.0f} — cycle tagging bug?"
    )
