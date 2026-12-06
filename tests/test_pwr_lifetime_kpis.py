# tests/test_pwr_lifetime_kpis.py — Lifetime KPI wiring and summary clipping.

from __future__ import annotations

import numpy as np
import pytest

from cache.baseline import (
    compute_pwr_baseline,
    compute_pwr_baseline_at_power,
    interpolate_baseline,
)
from config import CO2_DISPLACEMENT_MT_PER_TWH, ETA_SG_INIT, P_RATED_TH
from models.pwr.efficiency import actual_efficiency, carnot_efficiency
from ui.kpi_card import make_cycle_efficiency_card
from ui.lifetime import (
    _apply_operating_efficiency,
    _assess_lifetime_operating_point,
    _compute_lifetime_summary,
    _cumulative_energy_twh,
    _recommended_boron_ppm,
)
from ui.transient import _electric_mwe, _outlet_temp_from_power


@pytest.fixture(scope="module")
def baseline_10yr():
    return compute_pwr_baseline(sim_years=10.0, enable_materials=True)


@pytest.fixture(scope="module")
def run_full_12yr():
    return compute_pwr_baseline_at_power(1.0, sim_years=12.0)


@pytest.fixture(scope="module")
def run_half_12yr():
    return compute_pwr_baseline_at_power(0.5, sim_years=12.0)


def test_reduced_power_scales_burnup_fluence_energy(run_full_12yr, run_half_12yr):
    """Sustained half power → ~half the burnup, fluence, and lifetime energy."""
    sf = interpolate_baseline(run_full_12yr, 10.0)
    sh = interpolate_baseline(run_half_12yr, 10.0)
    # Fixed refuel schedule: same cycle boundaries, lower accumulation.
    assert sh["BU"] < 0.6 * sf["BU"]
    assert sh["fluence"] == pytest.approx(0.5 * sf["fluence"], rel=0.1)
    e_full = _cumulative_energy_twh(
        _apply_operating_efficiency(run_full_12yr, eta_thermal=0.33, flow_frac=1.0), 12.0
    )
    e_half = _cumulative_energy_twh(
        _apply_operating_efficiency(run_half_12yr, eta_thermal=0.33, flow_frac=1.0), 12.0
    )
    assert e_half == pytest.approx(0.5 * e_full, rel=0.1)


def test_lifetime_energy_matches_mwe_kpi_formula(run_full_12yr):
    """Lifetime P_elec_MW must equal the instantaneous MWe-KPI formula point-by-point."""
    eta_thermal, flow = 0.36, 1.0
    bl = _apply_operating_efficiency(run_full_12yr, eta_thermal=eta_thermal, flow_frac=flow)
    s = interpolate_baseline(bl, 7.0)
    pf = float(s["power_frac"])
    eta_sg_factor = float(s["eta_SG"]) / ETA_SG_INIT
    T_out = _outlet_temp_from_power(pf * float(P_RATED_TH), flow)
    mwe_kpi = _electric_mwe(pf, flow, T_out, eta_thermal, eta_sg_factor=eta_sg_factor)
    assert float(s["P_elec_MW"]) == pytest.approx(mwe_kpi, rel=1e-6)


def test_lifetime_efficiency_anchored_on_bol_slider(run_full_12yr):
    """At BOL the aged efficiency equals the η_thermal slider; it degrades with age."""
    eta_thermal = 0.33
    bl = _apply_operating_efficiency(run_full_12yr, eta_thermal=eta_thermal, flow_frac=1.0)
    s0 = interpolate_baseline(bl, 0.0)
    s8 = interpolate_baseline(bl, 8.0)
    eta0 = eta_thermal * float(s0["eta_SG"]) / ETA_SG_INIT
    eta8 = eta_thermal * float(s8["eta_SG"]) / ETA_SG_INIT
    assert eta0 == pytest.approx(eta_thermal, rel=1e-3)   # η_SG(0) = η_SG,0
    assert eta8 < eta0


def test_excess_reactivity_is_cycle_relative():
    """Core excess resets each reload: ΔBU=0 → BOC value, ΔBU=EOC → BOC−SWING."""
    from config import BU_EOC_CALIBRATED, RHO_EXCESS_BOC_PCM, RHO_EXCESS_SWING_PCM
    from ui.lifetime import _rho_excess_dk_k

    assert _rho_excess_dk_k(0.0) * 1e5 == pytest.approx(RHO_EXCESS_BOC_PCM)
    assert _rho_excess_dk_k(BU_EOC_CALIBRATED) * 1e5 == pytest.approx(
        RHO_EXCESS_BOC_PCM - RHO_EXCESS_SWING_PCM
    )
    # A fresh reload (ΔBU=0) carries full BOC excess regardless of plant age; the
    # absolute 3-cycle discharge burnup (~2×EOC) must NOT be what drives excess.
    assert _rho_excess_dk_k(0.0) > _rho_excess_dk_k(0.5 * BU_EOC_CALIBRATED)


def test_lifetime_gate_never_blocks_at_recommended_boron(baseline_10yr):
    """Auto-synced (recommended) boron yields a steady point at every operating year."""
    from cache.baseline import interpolate_baseline
    from ui.lifetime import _assess_lifetime_operating_point, recommended_operating_boron

    for yr in (0.5, 2.0, 3.0, 4.5, 6.0, 8.0):
        snap = interpolate_baseline(baseline_10yr, yr)
        if float(snap["power_frac"]) < 0.05:
            continue  # refueling outage — separate handling
        b = recommended_operating_boron(baseline_10yr, yr)
        assert b is not None, f"year {yr}: no recommended boron"
        inputs = {
            "power_pct": 100, "rod_insertion_pct": 0, "boron_ppm": b,
            "coolant_flow_pct": 100, "eta_thermal": 0.33,
        }
        ok, msg, _ctx = _assess_lifetime_operating_point(inputs, snap)
        assert ok, f"year {yr} blocked at recommended boron {b}: {msg}"


def test_recommended_boron_equals_baseline_letdown(baseline_10yr):
    """Derived operating boron IS the baseline letdown snap['B'] (KPI = chart = readout)."""
    from cache.baseline import interpolate_baseline
    from ui.lifetime import recommended_operating_boron

    for yr in (0.5, 3.0, 6.0, 8.0):
        snap = interpolate_baseline(baseline_10yr, yr)
        b = recommended_operating_boron(baseline_10yr, yr)
        assert b == pytest.approx(round(float(snap["B"])), abs=1)


def test_poison_transient_scales_with_power():
    """Xe equilibrium worth drops at reduced flux; Sm equilibrium is flux-independent."""
    from ui.lifetime import _simulate_boc_poison_transient

    p100 = _simulate_boc_poison_transient(2, power_frac=1.0)
    p50 = _simulate_boc_poison_transient(2, power_frac=0.5)
    xe100, xe50 = abs(p100["rho_xe_pcm"][-1]), abs(p50["rho_xe_pcm"][-1])
    assert xe50 < xe100                      # lower flux → less Xe (Eq I.2.2)
    assert -2700 < p100["rho_xe_pcm"][-1] < -2300   # SPEC anchor ρ_Xe_eq ≈ -2500 pcm
    sm100, sm50 = p100["rho_sm_pcm"][-1], p50["rho_sm_pcm"][-1]
    assert sm50 == pytest.approx(sm100, rel=0.05)   # Sm flux-independent (Eq I.2.3)


def test_lifetime_energy_progress_never_exceeds_projection(baseline_10yr):
    """Cumulative energy ≤ projected full-life energy; projection is the full-life integral."""
    from ui.lifetime import _compute_lifetime_summary, _cumulative_energy_twh
    from config import PWR_LIFETIME_YEARS

    s = _compute_lifetime_summary(baseline_10yr, plant_year=5.0)
    assert 0.0 <= s["total_twh"] <= s["projected_eol_twh"] + 1e-9
    assert s["projected_eol_twh"] == pytest.approx(
        _cumulative_energy_twh(baseline_10yr, float(PWR_LIFETIME_YEARS)), rel=1e-9
    )


def test_cycle_efficiency_card_bol_anchor():
    """eta_bol anchors the warning/limit ticks on the slider BOL, not the physics value."""
    card = make_cycle_efficiency_card(0.33, eta_sg=ETA_SG_INIT, flow_frac=1.0, eta_bol=0.33)
    assert card.value == pytest.approx(33.0, rel=1e-4)
    assert card.warning_threshold == pytest.approx(0.95 * 33.0, rel=1e-4)
    assert card.limit == pytest.approx(0.90 * 33.0, rel=1e-4)


def test_cycle_efficiency_card_uses_carnot_axis():
    """Cycle efficiency bar spans to Carnot (~45 %), not η_SG component (~82 %)."""
    eta_actual = actual_efficiency(ETA_SG_INIT, 1.0)
    card = make_cycle_efficiency_card(eta_actual, eta_sg=ETA_SG_INIT, flow_frac=1.0)
    assert card.value == pytest.approx(eta_actual * 100.0, rel=1e-4)
    assert card.display_max == pytest.approx(carnot_efficiency() * 100.0, rel=1e-4)
    assert card.display_max < 50.0
    assert card.value < card.display_max


def test_co2_and_energy_clip_to_plant_year(baseline_10yr):
    """Summary totals must grow with plant year, not show full 60-yr projection."""
    early = _compute_lifetime_summary(baseline_10yr, plant_year=2.0)
    late = _compute_lifetime_summary(baseline_10yr, plant_year=8.0)
    full = _compute_lifetime_summary(baseline_10yr, plant_year=60.0)

    assert early["total_twh"] < late["total_twh"] < full["total_twh"]
    assert early["co2_avoided_mt"] == pytest.approx(
        early["total_twh"] * CO2_DISPLACEMENT_MT_PER_TWH,
    )
    assert late["co2_avoided_mt"] < full["co2_avoided_mt"]


def test_cumulative_energy_matches_trapezoid(baseline_10yr):
    """Energy helper integrates P_elec_MW through the selected year."""
    t_y = np.asarray(baseline_10yr["t_years"], dtype=float)
    p_mw = np.asarray(baseline_10yr["P_elec_MW"], dtype=float)
    plant_year = 3.5
    t_hi = plant_year
    mask = t_y <= t_hi
    t_hours = t_y[mask] * 8760.0
    p_seg = p_mw[mask]
    if t_y[mask][-1] < t_hi:
        p_seg = np.append(p_seg, float(np.interp(t_hi, t_y, p_mw)))
        t_hours = np.append(t_hours, t_hi * 8760.0)
    expected = float(np.trapezoid(p_seg, t_hours)) / 1e6
    assert _cumulative_energy_twh(baseline_10yr, plant_year) == pytest.approx(expected, rel=1e-4)


def test_transient_default_sliders_pass_at_boc(baseline_10yr):
    """Transient defaults (1200 ppm B, 100 % power) must pass at plant year 0."""
    from cache.baseline import interpolate_baseline

    snap = interpolate_baseline(baseline_10yr, 0.0)
    inputs = {
        "power_pct": 100,
        "rod_insertion_pct": 0,
        "boron_ppm": 1200,
        "coolant_flow_pct": 100,
        "eta_thermal": 0.33,
    }
    ok, msg, ctx = _assess_lifetime_operating_point(inputs, snap)
    assert ok, msg
    assert abs(float(ctx["rho_pcm"])) <= 50.0


def test_critical_boron_near_rated_not_false_supercritical_block(baseline_10yr):
    """Boron tuned for k=1 at rated must not block when |ρ| ≤ 50 pcm (Transient parity)."""
    from cache.baseline import interpolate_baseline

    snap = interpolate_baseline(baseline_10yr, 0.0)
    b_rec = _recommended_boron_ppm(snap)
    assert b_rec is not None
    inputs = {
        "power_pct": 100,
        "rod_insertion_pct": 0,
        "boron_ppm": b_rec,
        "coolant_flow_pct": 100,
        "eta_thermal": 0.33,
    }
    ok, msg, ctx = _assess_lifetime_operating_point(inputs, snap)
    assert ok, msg
    assert abs(float(ctx["rho_pcm"])) <= 50.0


def test_unstable_operating_point_blocks(baseline_10yr):
    """Wrong boron for burnup must fail the steady-state gate."""
    from cache.baseline import interpolate_baseline

    snap = interpolate_baseline(baseline_10yr, 5.0)
    inputs = {
        "power_pct": 100,
        "rod_insertion_pct": 0,
        "boron_ppm": 1200,
        "coolant_flow_pct": 100,
        "eta_thermal": 0.33,
    }
    ok, msg, _ctx = _assess_lifetime_operating_point(inputs, snap)
    assert not ok
    assert "steady state" in msg.lower() or "ρ" in msg


def test_cycle_efficiency_degrades_with_age(baseline_10yr):
    """η_actual drops as η_SG ages — not flat at ~80 % overall."""
    from cache.baseline import interpolate_baseline

    snap0 = interpolate_baseline(baseline_10yr, 0.0)
    snap8 = interpolate_baseline(baseline_10yr, 8.0)
    eta0 = actual_efficiency(float(snap0["eta_SG"]), 1.0)
    eta8 = actual_efficiency(float(snap8["eta_SG"]), 1.0)
    assert eta8 < eta0
    assert eta0 < 0.35
    assert eta8 < 0.35
