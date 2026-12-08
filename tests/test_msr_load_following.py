# tests/test_msr_load_following.py — MSR Step M11 gate: load following [M-22].
# Anchors A12-A17; invariants INV-M9 (no new feedback physics), INV-M10 (AF vs CF).
# The load-following model must reproduce the MSRE operating point from criticality alone —
# it is a reparametrization of the existing [M-7]/[M-8b] steady state, not a second model.

import numpy as np
import pytest

import config as c
from physics.msr import load_follow as lf
from solvers import msr_long as ml
from ui import msr_dashboard as d

ENRICHED = c.MSR_FUEL_CYCLE_ENRICHED_U
THORIUM = c.MSR_FUEL_CYCLE_THORIUM
SELF_REG = c.MSR_CONTROL_SELF_REGULATING
CONST_T = c.MSR_CONTROL_CONSTANT_T_OUT
TOL = 1e-9


# ---------- A12 / INV-M9: the rated point falls out of criticality ----------

@pytest.mark.parametrize("mode", [SELF_REG, CONST_T])
def test_rated_point_reproduces_msre_A12(mode):
    """A12: at n=1, f_flow=1 both control modes return the MSRE operating point."""
    p = lf.operating_point(1.0, 1.0, 0.0, mode)
    assert p["T_fuel_C"] == pytest.approx(c.T_FUEL_REF_MSR, abs=0.5)
    assert p["T_out_C"] == pytest.approx(c.T_OUT_MSR, abs=0.5)
    assert p["T_in_C"] == pytest.approx(c.T_IN_MSR, abs=0.5)


@pytest.mark.parametrize("mode", [SELF_REG, CONST_T])
def test_rated_point_needs_no_rod_trim_INV_M9(mode):
    """INV-M9: the rated point is critical by construction — ρ_ext ≈ 0 in both modes."""
    assert lf.operating_point(1.0, 1.0, 0.0, mode)["rho_ext_pcm"] == pytest.approx(0.0, abs=1.0)


def test_rated_core_delta_t_matches_anchor_A3():
    """A3 via [M-22e]: ΔT_core is derived from ṁ·Cp, not stored — must land on ≈28 °C."""
    assert lf.core_delta_t_C(1.0, 1.0) == pytest.approx(c.DELTA_T_RATED_MSR, abs=1.0)


def test_core_split_is_symmetric_about_the_average():
    """[M-22e]: T_out and T_in fan out symmetrically about the core average."""
    T_out, T_in = lf.core_temperatures_C(649.0, 1.0, 1.0)
    assert 0.5 * (T_out + T_in) == pytest.approx(649.0, abs=TOL)
    assert T_out - T_in == pytest.approx(lf.core_delta_t_C(1.0, 1.0), abs=TOL)


def test_graphite_rides_above_the_salt():
    """[M-22c]: gamma heating puts the graphite ABOVE the salt (intended, not a bug)."""
    assert lf.graphite_offset_C(1.0) > 0.0
    assert lf.graphite_offset_C(0.0) == pytest.approx(0.0, abs=TOL)
    # Scales linearly with power (it is R_fg·γ_g·P).
    assert lf.graphite_offset_C(0.5) == pytest.approx(0.5 * lf.graphite_offset_C(1.0), rel=1e-12)


# ---------- A13: self-regulation ----------

def test_self_regulating_drift_is_small_A13():
    """A13: with the rods parked, criticality pins T_fuel — drift < 5 °C over 100→25 %."""
    drift = abs(lf.self_regulating_fuel_temp_C(0.25) - lf.self_regulating_fuel_temp_C(1.0))
    assert drift < 5.0


def test_self_regulating_mode_never_moves_the_rods():
    """[M-22g]: ρ_ext is identically zero in SELF_REGULATING mode — that IS the mode."""
    for n in (0.25, 0.5, 0.75, 1.0):
        p = lf.operating_point(n, 1.0, 0.0, SELF_REG)
        assert p["rho_ext_pcm"] == pytest.approx(0.0, abs=1e-6)


def test_self_regulating_temp_rises_as_power_falls():
    """
    [M-22g]: the power-defect term is signed — dropping power RAISES the pinned average.

    The graphite sits above the salt by R_fg·γ_g·P; as P falls that offset shrinks, the
    graphite's negative feedback relaxes, and the salt must warm slightly to stay critical.
    """
    assert lf.self_regulating_fuel_temp_C(0.25) > lf.self_regulating_fuel_temp_C(1.0)


# ---------- A14: MSRE constant-outlet rod trim ----------

def test_constant_tout_rod_trim_is_a_limited_correction_A14():
    """A14: the MSRE scheme holds outlet T with < 150 pcm over 25-100 % power."""
    for n in (0.25, 0.5, 0.75, 1.0):
        p = lf.operating_point(n, 1.0, 0.0, CONST_T)
        assert abs(p["rho_ext_pcm"]) < 150.0


def test_constant_tout_actually_holds_the_outlet():
    """[M-22h]: the mode's defining constraint — T_out is pinned at every power."""
    for n in (0.25, 0.5, 0.75, 1.0):
        p = lf.operating_point(n, 1.0, 0.0, CONST_T)
        assert p["T_out_C"] == pytest.approx(c.T_OUT_MSR, abs=0.1)


def test_constant_tout_needs_positive_trim_at_reduced_power():
    """[M-22h]: holding a fixed outlet as ΔT collapses drags T_avg up ⇒ rods must ADD ρ."""
    assert lf.operating_point(0.5, 1.0, 0.0, CONST_T)["rho_ext_pcm"] > 0.0


def test_rod_trim_and_self_regulation_are_the_same_balance():
    """
    INV-M9: the two modes solve ONE equation for different unknowns.

    Feeding the self-regulating temperature back into rod_trim_pcm must return zero —
    proof the modes share the [M-22d] balance rather than being two separate models.
    """
    for n in (0.3, 0.6, 1.0):
        for dxe in (0.0, -5e-4, 3e-4):
            T = lf.self_regulating_fuel_temp_C(n, dxe)
            assert lf.rod_trim_pcm(T, n, dxe) == pytest.approx(0.0, abs=1e-6)


# ---------- A15: off-gas stripping is what makes self-regulation work ----------

def test_offgas_shrinks_the_day_xenon_swing_A15():
    """A15: the stripped day's xenon swing is ≥5× smaller than the unstripped chain."""
    stripped = lf.simulate_load_follow_day(1.0, 0.5, 1.0, c.EPS_STRIP_MSR, SELF_REG)
    unstripped = lf.simulate_load_follow_day(1.0, 0.5, 1.0, 0.0, SELF_REG)
    assert unstripped["xe_swing_pcm"] > 5.0 * stripped["xe_swing_pcm"]


def test_unstripped_xenon_breaks_self_regulation():
    """
    [M-22g]: without off-gas, absorbing the xenon swing needs an inoperable temperature
    excursion — which is exactly why the MSR sparges Xe out of the salt.
    """
    stripped = lf.simulate_load_follow_day(1.0, 0.5, 1.0, c.EPS_STRIP_MSR, SELF_REG)
    unstripped = lf.simulate_load_follow_day(1.0, 0.5, 1.0, 0.0, SELF_REG)
    assert stripped["T_fuel_swing_C"] < 15.0        # operable
    assert unstripped["T_fuel_swing_C"] > 50.0      # not operable — rods would be required


def test_offgas_strip_is_a_sink_only_INV_M5():
    """INV-M5 holds through the load-follow path: stripping can only REDUCE the Xe worth."""
    from physics.msr.xenon import xenon_equilibrium
    assert xenon_equilibrium(c.RATED_FLUX, eps_strip=1.0) < xenon_equilibrium(c.RATED_FLUX, eps_strip=0.0)


# ---------- A16: freeze margin ----------

def test_freeze_margin_holds_across_the_routine_envelope_A16():
    """A16: T_in stays above the salt liquidus for all routine load-following settings."""
    for n in (0.2, 0.5, 1.0):
        for f_flow in (0.5, 1.0, 1.5):
            for mode in (SELF_REG, CONST_T):
                assert lf.operating_point(n, f_flow, 0.0, mode)["freeze_margin_C"] > 0.0


def test_freeze_margin_is_tightest_at_high_power_and_low_flow():
    """[M-22e],[M-22f]: the cold leg is coldest where the core ΔT is widest."""
    wide = lf.operating_point(1.0, 0.5, 0.0, SELF_REG)["freeze_margin_C"]
    narrow = lf.operating_point(0.5, 1.0, 0.0, SELF_REG)["freeze_margin_C"]
    assert wide < narrow


def test_freeze_margin_uses_liquidus_not_solidus():
    """[M-22f]: the limit is the 450 °C liquidus (solids start there), not the 434 °C solidus."""
    assert lf.freeze_margin_C(500.0) == pytest.approx(500.0 - c.T_LIQUIDUS_MSR, abs=TOL)
    assert c.T_LIQUIDUS_MSR == 450.0


# ---------- [M-22j]: weekly aggregation ----------

def test_daily_average_is_the_12_3_6_3_weighting():
    """[M-22j]: (5·D_high + 3·D_low)/8 — 12 h peak, 2×3 h ramps, 6 h low."""
    assert lf.daily_average_frac(1.0, 0.5) == pytest.approx((5.0 * 1.0 + 3.0 * 0.5) / 8.0)
    assert lf.daily_average_frac(1.0, 1.0) == pytest.approx(1.0)      # no manoeuvre ⇒ baseload


def test_weekday_schedule_averages_higher_than_everyday():
    """[M-22j]: baseload weekends pull the weekly average up."""
    wd = lf.weekly_average_frac(1.0, 0.5, c.LF_SCHEDULE_WEEKDAY)
    ed = lf.weekly_average_frac(1.0, 0.5, c.LF_SCHEDULE_EVERYDAY)
    assert wd > ed
    assert ed == pytest.approx(lf.daily_average_frac(1.0, 0.5))       # 7/7 days ⇒ = daily


def test_effective_power_is_flat_when_not_load_following():
    """[M-22j]: the toggle off must return the commanded power untouched."""
    assert lf.effective_power_frac(0.8, 0.4, c.LF_SCHEDULE_WEEKDAY, False) == pytest.approx(0.8)


def test_matches_the_12_3_6_3_analytic_mean():
    """
    [M-22j]: daily average is the shared 12-3-6-3 energy mean (5·hi + 3·lo)/8.

    PWR lifetime helpers that used to pin the same formula were excised in Phase 3;
    the analytic mean is the cross-reactor contract now.
    """
    for hi, lo in ((1.0, 0.5), (0.9, 0.3), (0.75, 0.6)):
        expected = (5.0 * hi + 3.0 * lo) / 8.0
        assert lf.daily_average_frac(hi, lo) == pytest.approx(expected)
        assert lf.weekly_average_frac(hi, lo, c.LF_SCHEDULE_EVERYDAY) == pytest.approx(expected)
        weekday = (5.0 * expected + 2.0 * hi) / 7.0
        assert lf.weekly_average_frac(hi, lo, c.LF_SCHEDULE_WEEKDAY) == pytest.approx(weekday)


# ---------- The settled day ----------

def test_day_is_settled_and_periodic():
    """[M-22]: integrating several repeating days must leave a periodic day (start ≈ end)."""
    sim = lf.simulate_load_follow_day(1.0, 0.5, 1.0, c.EPS_STRIP_MSR, SELF_REG)
    assert sim["rho_xe_pcm"][0] == pytest.approx(sim["rho_xe_pcm"][-1], rel=0.02)
    assert sim["t_h"][0] == pytest.approx(0.0, abs=1e-6)
    assert sim["t_h"][-1] == pytest.approx(float(c.LF_DAY_HOURS), abs=1e-6)


def test_day_demand_follows_the_12_3_6_3_clock():
    """[M-22a]: peak across 08:00-20:00, low overnight, ramps between."""
    sim = lf.simulate_load_follow_day(1.0, 0.4, 1.0, c.EPS_STRIP_MSR, SELF_REG)
    t_h, p = np.asarray(sim["t_h"]), np.asarray(sim["power_pct"])
    assert p[np.argmin(np.abs(t_h - 12.0))] == pytest.approx(100.0, abs=0.5)   # midday peak
    assert p[np.argmin(np.abs(t_h - 2.0))] == pytest.approx(40.0, abs=0.5)     # night low
    assert sim["min_power_pct"] == pytest.approx(40.0, abs=0.5)


def test_day_energy_accounting_is_consistent():
    """[M-22]: foregone + delivered = baseload, and the average matches the closed form."""
    sim = lf.simulate_load_follow_day(1.0, 0.5, 1.0, c.EPS_STRIP_MSR, SELF_REG)
    assert sim["daily_energy_mwh_th"] + sim["foregone_mwh_th"] == pytest.approx(
        sim["baseload_energy_mwh_th"], rel=1e-9
    )
    assert sim["daily_avg_pct"] / 100.0 == pytest.approx(lf.daily_average_frac(1.0, 0.5), rel=1e-3)


def test_flat_demand_day_is_a_no_op():
    """[M-22]: D_low = D_high ⇒ baseload ⇒ no swing, no trim, no foregone energy."""
    sim = lf.simulate_load_follow_day(1.0, 1.0, 1.0, c.EPS_STRIP_MSR, SELF_REG)
    assert sim["daily_avg_pct"] == pytest.approx(100.0, abs=0.1)
    assert sim["foregone_mwh_th"] == pytest.approx(0.0, abs=1e-6)
    assert sim["T_fuel_swing_C"] == pytest.approx(0.0, abs=0.05)
    assert sim["xe_swing_pcm"] == pytest.approx(0.0, abs=1.0)


# ---------- INV-M10 / A17: the long-scale consequences ----------

def test_capacity_is_availability_times_power_INV_M10():
    """INV-M10: CF = AF·n exactly, at every power."""
    for n in (0.5, 0.75, 1.0):
        lt = ml.run_msr_long(years=30.0, n=n, fuel_cycle_name=ENRICHED)
        assert np.allclose(lt["capacity_factor"], lt["availability_factor"] * n, atol=TOL)


def test_availability_and_capacity_coincide_at_baseload_INV_M10():
    """INV-M10: the two only collapse into one number at n = 1 — which is why they split."""
    lt = ml.run_msr_long(years=30.0, n=1.0, fuel_cycle_name=ENRICHED)
    assert np.allclose(lt["capacity_factor"], lt["availability_factor"], atol=TOL)


def test_load_following_extends_graphite_life_A17():
    """A17: fluence scales with power, so reduced power ⇒ fewer replacement outages."""
    full = ml.run_msr_long(years=30.0, n=1.0, fuel_cycle_name=ENRICHED)
    reduced = ml.run_msr_long(years=30.0, n=0.5, fuel_cycle_name=ENRICHED)
    assert len(reduced["graphite_replacements"]) < len(full["graphite_replacements"])
    assert reduced["phi_graph"][-1] <= full["phi_graph"][-1] + TOL


def test_load_following_raises_availability_but_lowers_capacity():
    """
    [M-22j]: the signature MSR result — fewer graphite outages means the plant is MORE
    available even though it delivers less energy. A PWR cannot do this: its refuelling
    calendar is fixed, so reduced power lowers CF without buying any availability back.
    """
    full = ml.run_msr_long(years=30.0, n=1.0, fuel_cycle_name=ENRICHED)
    reduced = ml.run_msr_long(years=30.0, n=0.5, fuel_cycle_name=ENRICHED)
    assert reduced["availability_factor"][-1] > full["availability_factor"][-1]
    assert reduced["capacity_factor"][-1] < full["capacity_factor"][-1]


def test_corrosion_is_calendar_driven_not_power_driven():
    """
    [M-12b],[M-22j]: corrosion is set by salt TEMPERATURE, which self-regulation pins.

    So halving power leaves corrosion essentially unchanged while it halves the flux-driven
    graphite fluence — the asymmetry the lifetime view exists to show.
    """
    full = ml.run_msr_long(years=30.0, n=1.0, fuel_cycle_name=ENRICHED)
    reduced = ml.run_msr_long(years=30.0, n=0.5, fuel_cycle_name=ENRICHED)
    assert reduced["corrosion_um"][-1] == pytest.approx(full["corrosion_um"][-1], rel=0.05)
    assert reduced["phi_graph"][-1] < 0.75 * full["phi_graph"][-1]


def test_corrosion_monotone_and_within_allowance():
    """[M-12b]: depth only accumulates, and MSR general corrosion is not the life-limiter."""
    lt = ml.run_msr_long(years=30.0, n=1.0, fuel_cycle_name=ENRICHED)
    assert np.all(np.diff(lt["corrosion_um"]) >= -TOL)
    assert lt["corrosion_um"][0] == pytest.approx(0.0, abs=TOL)
    assert 0.0 < lt["corrosion_um"][-1] < c.MSR_CORROSION_ALLOWANCE_UM


def test_energy_identity_is_exact():
    """[M-11a]: burnup IS energy per tonne — E_th = BU_effective · M_HM, not a quadrature."""
    lt = ml.run_msr_long(years=30.0, n=0.8, fuel_cycle_name=ENRICHED)
    assert np.allclose(lt["energy_th_MWd"], lt["BU_effective"] * c.M_HM_MSR, rtol=1e-12)


def test_reduced_power_lowers_burnup_and_energy():
    """[M-11],[M-22j]: less power ⇒ less fuel energy extracted and less electricity."""
    full = ml.run_msr_long(years=30.0, n=1.0, fuel_cycle_name=ENRICHED)
    reduced = ml.run_msr_long(years=30.0, n=0.5, fuel_cycle_name=ENRICHED)
    assert reduced["BU_effective"][-1] < full["BU_effective"][-1]
    assert reduced["energy_th_MWd"][-1] < full["energy_th_MWd"][-1]


def test_long_state_vector_length_matches_config():
    """CLAUDE.md §5.4: the long-scale layout is fixed — corrosion added at idx 8."""
    y0 = ml.initial_long_state(ENRICHED)
    assert len(y0) == c.MSR_LONG_STATE_LEN == 9
    assert y0[c.MSR_LONG_IDX_CORR] == pytest.approx(0.0, abs=TOL)


def test_enriched_still_leaves_thorium_inert_INV_M8():
    """INV-M8 survives the state-vector change: ENRICHED_U keeps idx 5-7 at zero."""
    lt = ml.run_msr_long(years=10.0, n=0.7, fuel_cycle_name=ENRICHED)
    assert np.allclose(lt["N_Th"], 0.0)
    assert np.allclose(lt["N_Pa"], 0.0)
    assert np.allclose(lt["N_U3"], 0.0)


# ---------- UI wiring (Phase 6.1: deep LF / aging cards excised; wrappers stay) ----------

def test_ui_effective_power_matches_physics():
    """The app.py-facing wrapper must not drift from the physics it wraps (CLAUDE.md §9)."""
    assert d.msr_effective_power_pct(100.0, 50.0, c.LF_SCHEDULE_WEEKDAY, True) == pytest.approx(
        100.0 * lf.weekly_average_frac(1.0, 0.5, c.LF_SCHEDULE_WEEKDAY)
    )
    assert d.msr_effective_power_pct(80.0, 40.0, c.LF_SCHEDULE_WEEKDAY, False) == pytest.approx(80.0)
    assert d.msr_daily_average_pct(100.0, 50.0) == pytest.approx(81.25)


def test_burnup_summary_card_is_informational_not_an_alarm():
    """
    [M-11]: an MSR has no discharge burnup limit — liquid fuel is never discharged.

    Phase 6.1: years-of-operation summary keeps burnup informational.
    """
    lt = ml.run_msr_long(years=30.0, n=1.0, fuel_cycle_name=ENRICHED)
    card = {
        k.label: k
        for k in d._years_summary_cards(lt, 30.0, eta_thermal=0.44)
    }["Cumulative burnup"]
    assert card.value > c.BU_EOC / 1000.0
    assert card.status_override is not None


def test_years_summary_help_keys_resolve():
    """Summary KPI help keys must resolve (no silent empty tooltips)."""
    from ui.info_blurbs import BLURBS
    lt = ml.run_msr_long(years=30.0, n=0.8, fuel_cycle_name=THORIUM)
    for card in d._years_summary_cards(lt, 10.0, eta_thermal=0.44):
        if card.help_key is not None:
            assert BLURBS.get(card.help_key), f"missing blurb for {card.label!r}: {card.help_key}"
    for key in ("msr_lifetime_summary", "msr_lt_power_pct", "msr_plant_year"):
        assert BLURBS.get(key), f"missing blurb: {key}"


def test_night_low_above_peak_cannot_raise_the_average():
    """
    A "low" above the peak is not a manoeuvre — clamping it keeps the average ≤ the peak.

    Reachable from the sliders (sustained power 20 %, night low 90 %). Unclamped, the
    12-3-6-3 weighting would report a weekly average ABOVE the commanded peak and disagree
    with the day sim, which clamps internally.
    """
    assert lf.daily_average_frac(0.2, 0.9) == pytest.approx(0.2)
    assert lf.weekly_average_frac(0.2, 0.9, c.LF_SCHEDULE_WEEKDAY) == pytest.approx(0.2)
    assert lf.effective_power_frac(0.2, 0.9, c.LF_SCHEDULE_WEEKDAY, True) <= 0.2 + TOL


def test_aggregation_and_day_sim_agree_on_the_average():
    """The lifetime aggregation [M-22j] and the day view must report the SAME daily average."""
    for hi, lo in ((1.0, 0.5), (0.8, 0.3), (0.4, 0.9)):     # last case exercises the clamp
        sim = lf.simulate_load_follow_day(hi, lo, 1.0, c.EPS_STRIP_MSR, SELF_REG)
        assert sim["daily_avg_pct"] / 100.0 == pytest.approx(lf.daily_average_frac(hi, lo), rel=2e-3)
