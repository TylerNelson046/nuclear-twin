# tests/test_burnup.py — Phase 2 validation for burnup, boron letdown, and capacity factor.
# Spec ref: Phase 2 validation box, Eqs I.2.1a-c, I.2.4.

import numpy as np
import pytest

from config import (
    B_BOC,
    B_EOC_RESIDUAL_PPM,
    BU_EOC_CALIBRATED,
    CYCLE_DAYS,
    EOC_COASTDOWN_MIN_POWER,
    EOC_COASTDOWN_START_FRAC,
    FORCED_LOSS_RATE,
    M_U_TONNES,
    OUTAGE_DAYS,
    P_RATED_TH,
)
from models.pwr import burnup


# ---------------------------------------------------------------------------
# Unit tests — individual model functions
# ---------------------------------------------------------------------------

def test_burnup_rate_at_rated_power():
    """dBU/dt at rated power × 540 d should equal BU_EOC_CALIBRATED. Eq I.2.1a"""
    rate_per_s = burnup.burnup_rate(P_RATED_TH)
    BU_one_cycle = rate_per_s * CYCLE_DAYS * 86400.0
    assert abs(BU_one_cycle / BU_EOC_CALIBRATED - 1.0) < 1e-6, (
        f"Expected BU={BU_EOC_CALIBRATED:.1f} MWd/tU, got {BU_one_cycle:.1f}"
    )


def test_burnup_rate_zero_at_zero_power():
    """dBU/dt = 0 when P_th = 0 (shutdown). Eq I.2.1a"""
    assert burnup.burnup_rate(0.0) == 0.0


def test_boron_zero_at_eoc():
    """B(delta_BU = BU_EOC_CALIBRATED) ≈ 0 ppm. Eq I.2.4 — Phase 2 validation target."""
    B = burnup.boron_letdown(BU_EOC_CALIBRATED)
    assert abs(B) < 1e-9, f"Boron at EOC = {B:.6f} ppm, expected 0"


def test_boron_boc_at_zero_burnup():
    """B(delta_BU = 0) = B_BOC = 1200 ppm. Eq I.2.4"""
    B = burnup.boron_letdown(0.0)
    assert abs(B - B_BOC) < 1e-9, f"B at BOC = {B:.1f} ppm, expected {B_BOC}"


def test_boron_monotone_decreasing():
    """Boron decreases monotonically with burnup (never goes negative). Eq I.2.4"""
    delta_BUs = np.linspace(0.0, BU_EOC_CALIBRATED * 1.1, 50)
    Bs = [burnup.boron_letdown(dbu) for dbu in delta_BUs]
    assert all(b >= 0.0 for b in Bs), "Boron must never be negative"
    # Clamp at 0: all values after EOC are 0
    clipped = [b for b in Bs if b > 0]
    assert clipped == sorted(clipped, reverse=True), "Boron must be monotone decreasing"


def test_u235_depletion_zero_at_zero_flux():
    """dN_U235/dt = 0 when phi = 0. Eq I.2.1b"""
    assert burnup.u235_depletion_rate(1e20, 0.0) == 0.0


def test_u235_depletion_negative():
    """dN_U235/dt < 0 at any positive flux (U-235 is consumed by fission). Eq I.2.1b"""
    from config import N_U235_0, RATED_FLUX
    rate = burnup.u235_depletion_rate(N_U235_0, RATED_FLUX)
    assert rate < 0.0, "U-235 depletion rate must be negative"


def test_pu239_growth_from_zero():
    """dN_Pu239/dt > 0 at phi > 0 when N_Pu239 = 0 (initial buildup). Eq I.2.1c"""
    from config import RATED_FLUX
    rate = burnup.pu239_buildup_rate(0.0, RATED_FLUX)
    assert rate > 0.0, "Pu-239 must build up from zero at rated flux"


# ---------------------------------------------------------------------------
# Integration test — full 18-month cycle
# ---------------------------------------------------------------------------

def test_full_cycle_boron_at_eoc():
    """Boron reaches ~0 ppm at end of 540-day operating cycle. Phase 2 validation."""
    from solvers.long_scale import run_pwr_long

    result = run_pwr_long(n_cycles=1)
    t_days = result['t_days']
    B = result['B']

    # Find the last point in the operating period (t ≤ CYCLE_DAYS)
    op_mask = t_days <= CYCLE_DAYS
    B_eoc = B[op_mask][-1]
    assert B_eoc < 5.0, f"Boron at EOC = {B_eoc:.1f} ppm, expected ~0"
    assert B_eoc >= 0.0


def test_capacity_factor_within_range():
    """CF with one 30-day outage in a 540-day cycle is between 90% and 97%. Phase 2 validation."""
    from solvers.long_scale import run_pwr_long

    result = run_pwr_long(n_cycles=1)
    CF = result['CF']
    assert 0.90 <= CF <= 0.97, (
        f"CF = {CF * 100:.1f}%, expected ~93-94% (range 90-97%)"
    )


def test_burnup_monotone_during_operation():
    """Burnup only accumulates when power > 0 — never decreases. Eq I.2.1a"""
    from solvers.long_scale import run_pwr_long

    result = run_pwr_long(n_cycles=1)
    BU = result['BU']
    # BU must be non-decreasing before the refueling reset and non-decreasing after.
    # The reset introduces a step-down; accept that one drop.
    diffs = np.diff(BU)
    n_decreases = int(np.sum(diffs < -1.0))   # allow floating-point noise
    assert n_decreases <= 1, f"BU decreased {n_decreases} times (at most 1 reset allowed)"


# ---------------------------------------------------------------------------
# Realism-improvement feature-flag tests (config flags default to False;
# these tests invoke run_pwr_long with explicit flag=True so they are
# independent of whatever is set in config.py).
# ---------------------------------------------------------------------------

class TestForcedLoss:
    """ENABLE_FORCED_LOSS — non-outage CF reduction to fleet-realistic ~90-92%."""

    def test_cf_lower_than_baseline(self):
        """Forced-loss CF must be strictly below the baseline CF."""
        from solvers.long_scale import run_pwr_long
        baseline = run_pwr_long(n_cycles=2, enable_forced_loss=False)
        with_loss = run_pwr_long(n_cycles=2, enable_forced_loss=True)
        assert with_loss['CF'] < baseline['CF'], (
            f"Forced-loss CF ({with_loss['CF']*100:.2f}%) should be below "
            f"baseline ({baseline['CF']*100:.2f}%)"
        )

    def test_cf_fleet_realistic_range(self):
        """With FORCED_LOSS_RATE=3%, lifetime CF should land in [89%, 93%]."""
        from solvers.long_scale import run_pwr_long
        result = run_pwr_long(n_cycles=4, enable_forced_loss=True)
        CF = result['CF']
        assert 0.89 <= CF <= 0.93, (
            f"Forced-loss CF = {CF*100:.2f}%, expected fleet-realistic 89–93%"
        )

    def test_power_frac_reduced(self):
        """During steady-state operating segments, power_frac must equal (1−FORCED_LOSS_RATE)."""
        from solvers.long_scale import run_pwr_long
        result = run_pwr_long(n_cycles=1, enable_forced_loss=True, power_fraction=1.0)
        t = result['t_days']
        pf = result['power_frac']
        # Use only the operating-cycle window (day 0 → CYCLE_DAYS) to exclude the
        # post-outage power-ascension ramp that legitimately reaches 1.0.
        op = pf[(t <= CYCLE_DAYS) & (pf > 0.1)]
        expected = 1.0 - FORCED_LOSS_RATE
        assert float(op.max()) <= expected + 1e-9, (
            f"Steady-state power frac {op.max():.6f} exceeds 1-FORCED_LOSS_RATE={expected:.4f}"
        )
        assert float(op.min()) >= expected - 1e-9, (
            f"Steady-state power frac {op.min():.6f} below 1-FORCED_LOSS_RATE={expected:.4f}"
        )

    def test_bu_and_boron_consistent(self):
        """Forced-loss run: BU at cycle end is proportionally lower, boron higher than zero."""
        from solvers.long_scale import run_pwr_long
        result = run_pwr_long(n_cycles=1, enable_forced_loss=True)
        t = result['t_days']
        B = result['B']
        op_mask = (t <= CYCLE_DAYS) & (result['power_frac'] > 0.1)
        B_eoc = float(B[op_mask][-1])
        # With forced loss the cycle ends before BU reaches BU_EOC → boron not fully depleted
        expected_residual = B_BOC * FORCED_LOSS_RATE  # rough lower bound
        assert B_eoc > expected_residual * 0.5, (
            f"EOC boron {B_eoc:.1f} ppm unexpectedly low for forced-loss run"
        )
        assert B_eoc >= 0.0, "Boron must never go negative"


class TestEOCCoastdown:
    """ENABLE_EOC_COASTDOWN — power taper over final weeks instead of cliff to zero."""

    def test_power_tapers_at_eoc(self):
        """Power_frac must decrease monotonically during the coastdown window."""
        from solvers.long_scale import run_pwr_long
        result = run_pwr_long(n_cycles=1, enable_eoc_coastdown=True, pts_per_day=4.0)
        t = result['t_days']
        pf = result['power_frac']
        # Identify the coastdown window: t > EOC_COASTDOWN_START_FRAC × CYCLE_DAYS
        coast_start_day = EOC_COASTDOWN_START_FRAC * CYCLE_DAYS
        coast_mask = (t > coast_start_day) & (t <= CYCLE_DAYS)
        pf_coast = pf[coast_mask]
        assert len(pf_coast) >= 2, "Not enough coastdown points to check monotonicity"
        # Power must decrease (or be flat) during coastdown — diffs all ≤ tiny noise
        diffs = np.diff(pf_coast)
        assert np.all(diffs <= 1e-9), (
            f"Power increased during coastdown; max increase = {float(diffs.max()):.4e}"
        )

    def test_eoc_power_at_or_below_min(self):
        """Final operating power fraction must be at or below EOC_COASTDOWN_MIN_POWER."""
        from solvers.long_scale import run_pwr_long
        result = run_pwr_long(n_cycles=1, enable_eoc_coastdown=True)
        t = result['t_days']
        pf = result['power_frac']
        op_mask = (t <= CYCLE_DAYS) & (pf > 0.01)
        p_final = float(pf[op_mask][-1])
        assert p_final <= EOC_COASTDOWN_MIN_POWER + 1e-6, (
            f"EOC power {p_final:.4f} exceeds EOC_COASTDOWN_MIN_POWER={EOC_COASTDOWN_MIN_POWER}"
        )

    def test_cf_slightly_lower_than_constant_power(self):
        """Coastdown CF must be slightly below the constant-power baseline."""
        from solvers.long_scale import run_pwr_long
        baseline = run_pwr_long(n_cycles=2, enable_eoc_coastdown=False)
        coastdown = run_pwr_long(n_cycles=2, enable_eoc_coastdown=True)
        assert coastdown['CF'] < baseline['CF'], (
            f"Coastdown CF ({coastdown['CF']*100:.2f}%) should be below "
            f"baseline ({baseline['CF']*100:.2f}%)"
        )

    def test_bu_monotone_during_coastdown(self):
        """BU must still accumulate (≥0 slope) during the coastdown segment."""
        from solvers.long_scale import run_pwr_long
        result = run_pwr_long(n_cycles=1, enable_eoc_coastdown=True, pts_per_day=4.0)
        t = result['t_days']
        BU = result['BU']
        coast_start_day = EOC_COASTDOWN_START_FRAC * CYCLE_DAYS
        coast_mask = (t > coast_start_day) & (t <= CYCLE_DAYS)
        diffs = np.diff(BU[coast_mask])
        assert np.all(diffs >= -1e-6), (
            f"BU decreased during coastdown; min diff = {float(diffs.min()):.2e}"
        )


class TestBoronNonlinear:
    """ENABLE_BORON_NONLINEAR — curvature + EOC residual for equilibrium cycles."""

    def test_residual_boron_function_direct(self):
        """boron_letdown with residual_ppm > 0 returns residual at delta_BU = BU_EOC_CALIBRATED."""
        B = burnup.boron_letdown(BU_EOC_CALIBRATED, residual_ppm=B_EOC_RESIDUAL_PPM)
        assert abs(B - B_EOC_RESIDUAL_PPM) < 1e-6, (
            f"Expected EOC residual {B_EOC_RESIDUAL_PPM} ppm, got {B:.4f}"
        )

    def test_boc_unaffected_by_residual(self):
        """boron_letdown at delta_BU=0 must equal B_boc regardless of residual."""
        B = burnup.boron_letdown(0.0, B_boc=B_BOC, residual_ppm=B_EOC_RESIDUAL_PPM)
        assert abs(B - B_BOC) < 1e-6, f"BOC boron {B:.2f} ppm, expected {B_BOC}"

    def test_nonlinear_run_eoc_residual(self):
        """With enable_boron_nonlinear, EOC boron must be near B_EOC_RESIDUAL_PPM, not zero."""
        from solvers.long_scale import run_pwr_long
        result = run_pwr_long(n_cycles=3, enable_boron_nonlinear=True)
        B = result['B']
        cyc = result['cycle']
        pf = result['power_frac']
        delta_bu = result['delta_BU']
        # Cycle 3 is equilibrium.  Find the true EOC point as the maximum delta_BU
        # within the operating phase — avoids the post-outage ramp (delta_BU ≈ 0).
        mask_c3 = (cyc == 3) & (pf > 0.1)
        idx_eoc = int(np.argmax(delta_bu[mask_c3]))
        B_eoc = float(B[mask_c3][idx_eoc])
        assert abs(B_eoc - B_EOC_RESIDUAL_PPM) < 15.0, (
            f"Nonlinear EOC boron {B_eoc:.1f} ppm, expected ~{B_EOC_RESIDUAL_PPM} ppm"
        )

    def test_curvature_below_linear(self):
        """With shape_exp > 1, the midpoint boron is below the linear interpolant."""
        from config import BORON_LETDOWN_EQ_SHAPE_EXP
        mid_bu = BU_EOC_CALIBRATED / 2.0
        B_linear = burnup.boron_letdown(mid_bu, shape_exp=1.0, residual_ppm=0.0)
        B_curved = burnup.boron_letdown(mid_bu, shape_exp=BORON_LETDOWN_EQ_SHAPE_EXP, residual_ppm=0.0)
        assert B_curved < B_linear, (
            f"shape_exp={BORON_LETDOWN_EQ_SHAPE_EXP} should give midpoint boron "
            f"{B_curved:.2f} < linear {B_linear:.2f} ppm"
        )

    def test_nonlinear_boron_still_monotone(self):
        """Boron must be non-increasing over the cycle even with nonlinear letdown."""
        from config import BORON_LETDOWN_EQ_SHAPE_EXP
        delta_bus = np.linspace(0.0, BU_EOC_CALIBRATED, 100)
        Bs = [burnup.boron_letdown(d, shape_exp=BORON_LETDOWN_EQ_SHAPE_EXP,
                                    residual_ppm=B_EOC_RESIDUAL_PPM) for d in delta_bus]
        diffs = np.diff(Bs)
        assert np.all(diffs <= 1e-9), (
            f"Nonlinear boron is not monotone; max increase = {float(diffs.max()):.4e}"
        )
