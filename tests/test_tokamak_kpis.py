# tests/test_tokamak_kpis.py — Tokamak KPI-card + chart-consistency gates.
# The [T-n] physics is covered by test_tokamak_physics/_solver; this file covers the
# PRESENTATION layer, which previously had no tests: KPI values reported uncapped, status
# bands that do not fire at a machine's own published reference discharge, per-machine
# threshold scaling, and the POPCON map agreeing with the operating point drawn on it.
# Spec ref: TokamakSpec.md [T-12], [T-13], [T-14], [T-16], [T-18], [T-20], §3, §8.

from __future__ import annotations

import math

import numpy as np
import pytest

import config as cfg
from physics.tokamak import power_balance
from physics.tokamak.machines import get_machine
from physics.tokamak.power_balance import Q_IGNITED_SENTINEL
from solvers.tokamak_long import run_tokamak_long
from solvers.tokamak_short import (
    TokamakDrivers,
    reference_drivers,
    solve_operating_point,
)
from ui.kpi_card import StatusLevel, _format_display_value
from ui.tokamak_dashboard import (
    _availability_figure,
    _binding_component,
    _component_life_figure,
    _damage_figure,
    _disruption_boundaries,
    _fusion_gain_card,
    _life_card,
    _lifetime_kpi_cards,
    _lifetime_run,
    _lifetime_summary_cards,
    _tbr_sensitivity_figure,
    _TokTransientRun,
    _transient_kpi_cards,
)

MACHINES = [cfg.TOK_MACHINE_ITER, cfg.TOK_MACHINE_SPARC]


def _ref_run(machine_key: str) -> _TokTransientRun:
    """Settled reference-discharge run bundle (the default slider positions)."""
    drv = reference_drivers(machine_key)
    op = solve_operating_point(drv)
    return _TokTransientRun(
        machine_key=machine_key, drv=drv, op=op, sol=None,
        t=None, T_keV=None, P_fus_MW=None, Q=None,
    )


def _card(cards, label):
    return next(c for c in cards if c.label == label)


# ─────────────────────────────────────────────────────────────────────────────
# [T-12] Fusion gain Q — reported uncapped
# ─────────────────────────────────────────────────────────────────────────────

def test_fusion_gain_q_is_not_capped_at_99():
    """A reachable high-Q point must display its true Q, not a truncated sentinel. [T-12]"""
    from dataclasses import replace

    m = replace(get_machine(cfg.TOK_MACHINE_ITER), Ip=21.0, B0=6.9)
    drv = TokamakDrivers(machine=m, f_G=1.15, Z_eff=1.0, P_aux_MW=10.0, H98=1.5)
    op = solve_operating_point(drv)

    assert op.Q > 99.0, "fixture must sit above the old 99 cap to be a regression test"
    card = _fusion_gain_card(op)
    assert card.value == pytest.approx(op.Q), "Q card must carry the true, uncapped value"
    assert "99" != _format_display_value(card)
    # the rendered face shows the real number (thousands separator allowed)
    assert float(_format_display_value(card).replace(",", "")) == pytest.approx(op.Q, rel=1e-3)


@pytest.mark.parametrize("machine_key", MACHINES)
def test_fusion_gain_q_card_matches_physics_exactly(machine_key):
    """The Q KPI is P_fus/P_aux with no display transform applied. [T-12]"""
    run = _ref_run(machine_key)
    card = _card(_transient_kpi_cards(run, eta_electric=0.40), "Fusion gain")
    assert card.value == pytest.approx(run.op.P_fus / run.op.P_aux, rel=1e-9)


def test_fusion_gain_q_renders_infinity_at_ignition():
    """At ignition (P_aux -> 0) Q is formally infinite: show it, never the 1e9 sentinel. [T-12], INV-T9."""
    m = get_machine(cfg.TOK_MACHINE_ITER)
    d = power_balance.diagnostics(
        m, W=4.0e8, n_He=0.0, n_e=1.0e20, Z_eff=1.7, P_aux_MW=0.0, H98=1.0,
    )
    assert d.Q >= Q_IGNITED_SENTINEL
    card = _fusion_gain_card(d)
    assert _format_display_value(card) == "∞"
    assert card.status is StatusLevel.NORMAL, "ignition is the goal, not a fault"


# ─────────────────────────────────────────────────────────────────────────────
# [T-3]/[T-4]/[T-5] — a converged Q is not the same as an ACHIEVABLE Q
# ─────────────────────────────────────────────────────────────────────────────

def _q11k_point():
    """The extreme slider corner that converges to Q ~ 1e4 on a disrupting plasma."""
    from dataclasses import replace

    m = replace(get_machine(cfg.TOK_MACHINE_ITER), Ip=21.0, B0=6.9)
    drv = TokamakDrivers(machine=m, f_G=1.15, Z_eff=1.0, P_aux_MW=1.0, H98=1.5)
    return solve_operating_point(drv)


def test_extreme_q_point_is_converged_but_outside_the_operating_box():
    """
    The 0D balance [T-15] converges here (so the arithmetic is real), but the plasma sits
    above BOTH the Greenwald [T-3] and Troyon [T-4] boundaries — a real tokamak disrupts.
    Spec section 1: the limits are imposed, not solved, so the solver cannot refuse them.
    """
    op = _q11k_point()
    assert op.Q > 1.0e4
    assert abs(op.dW_dt) < 1e-6 * op.P_loss, "must be a genuinely settled solution"
    crossed = _disruption_boundaries(op)
    assert any("density too high" in c for c in crossed)
    assert any("plasma pressure too high" in c for c in crossed)


def test_unreachable_operating_point_never_reports_green_performance():
    """
    A KPI strip claiming 11 GW of fusion power on a plasma that disrupts must not render
    NORMAL — the banner and the cards would contradict each other on one screen.
    """
    op = _q11k_point()
    run = _TokTransientRun(
        machine_key=cfg.TOK_MACHINE_ITER, drv=None, op=op, sol=None,
        t=None, T_keV=None, P_fus_MW=None, Q=None,
    )
    # drv is only needed for the machine handle; rebuild it the way the dashboard does
    from dataclasses import replace
    m = replace(get_machine(cfg.TOK_MACHINE_ITER), Ip=21.0, B0=6.9)
    run.drv = TokamakDrivers(machine=m, f_G=1.15, Z_eff=1.0, P_aux_MW=1.0, H98=1.5)

    cards = _transient_kpi_cards(run, eta_electric=0.40)
    for label in ("Fusion gain", "Fusion power", "Net electric", "Triple product"):
        card = _card(cards, label)
        assert card.status is StatusLevel.TRIP, f"{label} reads green on a disrupting plasma"
        assert "UNREACHABLE" in card.description
    # the value itself is preserved, not blanked or capped
    assert _card(cards, "Fusion gain").value == pytest.approx(op.Q)


@pytest.mark.parametrize("machine_key", MACHINES)
def test_reference_discharge_is_inside_the_operating_box(machine_key):
    """The published reference points must be viable — no boundary crossed, no banner."""
    assert _disruption_boundaries(_ref_run(machine_key).op) == []


def _viable_ignited_point():
    """
    Max-viable-Q corner: Q ~ 3140 with NO boundary crossed (f_beta 0.92, f_G 1.00).

    This is the important case — a huge Q that is NOT explained away by disruption. The
    plasma has ignited, so P_fus no longer responds to P_aux and Q = P_fus/P_aux just
    reports the shrinking denominator.
    """
    from dataclasses import replace

    m = replace(get_machine(cfg.TOK_MACHINE_ITER), Ip=18.0, B0=6.9)
    return solve_operating_point(
        TokamakDrivers(machine=m, f_G=1.0, Z_eff=1.0, P_aux_MW=1.0, H98=1.0),
    )


def test_huge_q_is_reachable_inside_the_operating_box():
    """
    Q >> 100 is NOT only a disruption artifact: an ignited plasma inside every boundary
    still gives Q ~ 3000. The banner must not be the only explanation offered. [T-12]
    """
    op = _viable_ignited_point()
    assert op.Q > 1000.0
    assert _disruption_boundaries(op) == [], "this fixture must be a viable point"
    assert op.f_ign > 0.99, "the plasma has ignited — that is why Q explodes"


def test_near_ignition_q_is_labelled_as_denominator_dominated():
    """
    Near ignition P_fus is independent of P_aux, so Q = P_fus/P_aux only tracks the
    shrinking denominator. Report that rather than implying machine performance. [T-12]
    """
    card = _fusion_gain_card(_viable_ignited_point())
    assert "Near ignition" in card.description
    assert card.status is not StatusLevel.TRIP, "a viable ignited plasma is not a fault"


def test_p_fus_is_flat_in_p_aux_near_ignition():
    """
    The reason Q explodes: an ignited burn's fusion power does not respond to P_aux, so Q is
    ~P_fus/P_aux with a FIXED numerator — halve P_aux and Q doubles while the machine does
    nothing different. Documents the degeneracy that makes Q a poor figure of merit at
    ignition. [T-12]/[T-13]
    """
    from dataclasses import replace

    m = replace(get_machine(cfg.TOK_MACHINE_ITER), Ip=21.0, B0=6.9)
    pf, qs = [], []
    for paux in (1.0, 2.0, 4.0, 8.0):
        op = solve_operating_point(
            TokamakDrivers(machine=m, f_G=1.15, Z_eff=1.0, P_aux_MW=paux, H98=1.5),
        )
        pf.append(op.P_fus / 1e6)
        qs.append(op.Q)
    # P_fus varies < 1% while P_aux varies 8x ...
    assert (max(pf) - min(pf)) / min(pf) < 0.01
    # ... so Q is essentially just 1/P_aux: an 8x P_aux span gives an ~8x Q span.
    assert qs[0] / qs[-1] == pytest.approx(8.0, rel=0.02)


# ─────────────────────────────────────────────────────────────────────────────
# §3/§8 — a machine's own reference discharge must not raise alarms
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("machine_key", MACHINES)
def test_reference_discharge_raises_no_trip(machine_key):
    """
    ITER/SPARC at their published reference points (§3) are validated design states
    (anchors A1-A3, A6, A7, A9-A11). No KPI may render TRIP there.
    """
    run = _ref_run(machine_key)
    tripped = [
        c.label for c in _transient_kpi_cards(run, eta_electric=0.40)
        if c.status is StatusLevel.TRIP
    ]
    assert tripped == [], f"{machine_key} reference discharge falsely TRIPs: {tripped}"


@pytest.mark.parametrize("machine_key", MACHINES)
def test_sub_ignition_is_not_a_trip(machine_key):
    """
    Anchor A11: ITER (and SPARC) are DESIGNED sub-ignited — f_ign < 1 is intended, not a
    fault. At any settled point [T-15]=0, f_ign = f_a*Q/(1 + f_a*Q) < 1 identically, so a
    limit of 1.0 on this card would trip forever.
    """
    run = _ref_run(machine_key)
    card = _card(_transient_kpi_cards(run, eta_electric=0.40), "Ignition margin")
    assert run.op.f_ign < 1.0
    assert card.status is not StatusLevel.TRIP

    # The algebraic identity the card's framing rests on. Exact only where dW/dt is
    # exactly 0; the settled point carries a small residual, hence rel=1e-4.
    f_a = cfg.F_ALPHA_TOK
    assert run.op.f_ign == pytest.approx(
        f_a * run.op.Q / (1.0 + f_a * run.op.Q), rel=1e-4,
    )
    assert abs(run.op.dW_dt) < 1e-4 * run.op.P_loss, "operating point must be settled"


@pytest.mark.parametrize("machine_key", MACHINES)
def test_triple_product_below_ignition_is_not_a_trip(machine_key):
    """
    [T-14]: n·T·τ_E ≈ 3e21 is the ignition TARGET. Sitting below it is the normal
    sub-ignited state, so the card must warn, not trip (thresholds ordered for
    higher_is_safer: limit < warning).
    """
    run = _ref_run(machine_key)
    card = _card(_transient_kpi_cards(run, eta_electric=0.40), "Triple product")
    assert card.limit < card.warning_threshold, "higher_is_safer needs limit below warning"
    assert card.status is not StatusLevel.TRIP


@pytest.mark.parametrize("machine_key", MACHINES)
def test_machine_scaled_thresholds_track_the_reference_design(machine_key):
    """
    tau_E and P_fus differ ~4x between ITER and SPARC (§3), so their thresholds must be
    referenced to each machine's own design point rather than shared absolute numbers.
    """
    run = _ref_run(machine_key)
    m = get_machine(machine_key)
    cards = _transient_kpi_cards(run, eta_electric=0.40)

    tau = _card(cards, "Confinement time")
    assert tau.warning_threshold == pytest.approx(0.8 * m.tauE_ref)
    assert tau.status is StatusLevel.NORMAL

    pf = _card(cards, "Fusion power")
    assert pf.warning_threshold == pytest.approx(0.5 * m.P_fus_ref)
    assert pf.status is StatusLevel.NORMAL


def test_thresholds_actually_differ_between_machines():
    """Guards against a regression back to shared absolute thresholds."""
    a = _transient_kpi_cards(_ref_run(cfg.TOK_MACHINE_ITER), eta_electric=0.40)
    b = _transient_kpi_cards(_ref_run(cfg.TOK_MACHINE_SPARC), eta_electric=0.40)
    for label in ("Confinement time", "Fusion power", "Net electric"):
        assert _card(a, label).warning_threshold != _card(b, label).warning_threshold, label


# ─────────────────────────────────────────────────────────────────────────────
# [T-9] POPCON map must agree with the operating point plotted on it
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("machine_key", MACHINES)
def test_troyon_boundary_inversion_round_trips(machine_key):
    """
    [T-4] inversion: a plasma sitting exactly on the returned temperature must have
    f_beta == 1. Pure algebra on the Troyon limit — no new physics introduced.
    """
    from physics.tokamak import limits, losses

    m = get_machine(machine_key)
    n_G = limits.greenwald_density(m)
    for f_G in (0.3, 0.6, 0.9):
        n_e = f_G * n_G
        comp = losses.fuel_composition(n_e, 0.0, 1.7)
        T_lim = limits.temperature_at_beta_limit(m, n_e, comp.n_i)
        beta = limits.beta_toroidal(n_e, comp.n_i, T_lim, m.B0)
        assert limits.beta_fraction(m, beta) == pytest.approx(1.0, rel=1e-9)
    # boundary falls with density (beta ~ n*T): a denser plasma hits the limit cooler
    t_lo = limits.temperature_at_beta_limit(m, 0.3 * n_G,
                                            losses.fuel_composition(0.3 * n_G, 0.0, 1.7).n_i)
    t_hi = limits.temperature_at_beta_limit(m, 0.9 * n_G,
                                            losses.fuel_composition(0.9 * n_G, 0.0, 1.7).n_i)
    assert t_hi < t_lo


@pytest.mark.parametrize("machine_key", MACHINES)
def test_popcon_map_agrees_with_operating_point_star(machine_key):
    """
    The star is drawn at (f_G, T) of the settled point; the contour value underneath it
    must be that point's Q. This holds only if the map carries the same helium ash [T-9]
    the point settled with (an ash-free map reads ~25% high in Q).
    """
    drv = reference_drivers(machine_key)
    op = solve_operating_point(drv)
    p = power_balance.required_aux_power(
        drv.machine, drv.n_e, op.T_keV, Z_eff=drv.Z_eff, n_He=op.n_He, H98=drv.H98,
    )
    assert p.Q == pytest.approx(op.Q, rel=0.02)
    assert p.P_aux == pytest.approx(op.P_aux, rel=0.02)


# ─────────────────────────────────────────────────────────────────────────────
# Lifetime KPIs [T-16]..[T-20]
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("machine_key", MACHINES)
def test_cumulative_kpis_do_not_trip_at_year_zero(machine_key):
    """
    Cumulative integrals start at 0. Year 0 is the Lifetime tab's default, and being at zero
    there is not a fault — in either the snapshot strip or the lifetime summary row.
    """
    lt = run_tokamak_long(machine_key, years=30.0, TBR=1.08)
    cards = _lifetime_kpi_cards(lt, 0.0) + _lifetime_summary_cards(lt, 0.0)
    for label in ("Lifetime energy", "CO₂ avoided", "Wall damage"):
        card = _card(cards, label)
        assert card.status is not StatusLevel.TRIP, f"{label} falsely TRIPs at year 0"


@pytest.mark.parametrize("machine_key", MACHINES)
def test_subcritical_tritium_breeding_does_trip(machine_key):
    """[T-19]/A13: TBR < 1 is the self-sufficiency failure — the breeding KPI must show red."""
    lt = run_tokamak_long(machine_key, years=30.0, TBR=0.95)
    card = _card(_lifetime_kpi_cards(lt, 20.0), "Tritium breeding")
    assert card.value < 1.0
    assert card.status is StatusLevel.TRIP


def test_eta_electric_slider_reaches_the_lifetime_kpi():
    """[T-16]: the η_electric slider is shown on the Lifetime tab; it must drive its output."""
    lo = run_tokamak_long(cfg.TOK_MACHINE_ITER, years=30.0, TBR=1.08,
                          eta_electric=0.20)
    hi = run_tokamak_long(cfg.TOK_MACHINE_ITER, years=30.0, TBR=1.08,
                          eta_electric=0.50)
    assert hi["P_electric_MW"] == pytest.approx(2.5 * lo["P_electric_MW"], rel=1e-6)
    e_lo = _card(_lifetime_summary_cards(lo, 20.0), "Lifetime energy").value
    e_hi = _card(_lifetime_summary_cards(hi, 20.0), "Lifetime energy").value
    assert e_hi == pytest.approx(2.5 * e_lo, rel=1e-6)
    assert e_hi > e_lo > 0.0
    # Q_eng on the snapshot strip also scales with η (P_electric / P_recirc).
    q_lo = _card(_lifetime_kpi_cards(lo, 20.0), "Plant energy gain").value
    q_hi = _card(_lifetime_kpi_cards(hi, 20.0), "Plant energy gain").value
    assert q_hi == pytest.approx(2.5 * q_lo, rel=1e-6)


def test_brem_is_a_plasma_sink_but_not_a_plant_loss():
    """
    [T-16]: the subtracted term is P_brem_LOST, not P_brem. Bremsstrahlung is absorbed by the
    enclosing first wall and reaches the coolant like any other heat, so with the default
    lost-fraction of 0 the plant recovers P_fus + P_aux in full. Subtracting all of P_brem
    (the old behaviour) double-counted it and understated P_electric by ~5%.
    """
    from physics.tokamak import plant

    op = solve_operating_point(reference_drivers(cfg.TOK_MACHINE_ITER))
    bop = plant.plant_output(op.P_fus, op.P_aux, op.P_brem)

    assert cfg.BREM_LOST_FRAC_TOK == 0.0
    assert bop.P_brem_lost == 0.0
    assert bop.P_thermal == pytest.approx(op.P_fus + op.P_aux)
    # ... yet the PLASMA balance [T-15] still pays the full bremsstrahlung cost (INV-T2)
    assert op.P_brem > 0.0
    assert op.P_aux + op.P_alpha - op.P_brem - op.P_loss == pytest.approx(
        op.dW_dt, rel=1e-9, abs=1.0,
    )


def test_brem_lost_fraction_is_wired_through():
    """[T-16]: a non-zero lost fraction removes exactly that share of P_brem from the cycle."""
    from physics.tokamak import plant

    op = solve_operating_point(reference_drivers(cfg.TOK_MACHINE_ITER))
    half = plant.plant_output(op.P_fus, op.P_aux, op.P_brem, brem_lost_frac=0.5)
    assert half.P_brem_lost == pytest.approx(0.5 * op.P_brem)
    assert half.P_thermal == pytest.approx(op.P_fus + op.P_aux - 0.5 * op.P_brem)
    # fully-lost reproduces the old, over-conservative behaviour
    allo = plant.plant_output(op.P_fus, op.P_aux, op.P_brem, brem_lost_frac=1.0)
    assert allo.P_thermal == pytest.approx(op.P_fus + op.P_aux - op.P_brem)
    assert allo.P_electric < half.P_electric < plant.plant_output(
        op.P_fus, op.P_aux, op.P_brem,
    ).P_electric


def test_life_cards_report_infinite_life_as_infinity():
    """A zero-damage-rate life is infinite; truncating it to 99 yr would be a display lie."""
    finite = _life_card("First-wall life", 383.5, "x")
    assert finite.value == pytest.approx(383.5)
    assert _format_display_value(finite) == "383.5"

    infinite = _life_card("First-wall life", math.inf, "x")
    assert _format_display_value(infinite) == "∞"
    assert infinite.status is StatusLevel.NORMAL


@pytest.mark.parametrize("machine_key", MACHINES)
def test_magnet_dose_kpi_is_live(machine_key):
    """
    [T-20]: with K_MAG_DOSE_TOK set to the derived first-wall fluence scale, the TF-coil
    dose must accumulate measurably — a KPI pinned at 0.000 forever carries no information.
    """
    lt = run_tokamak_long(machine_key, years=30.0, TBR=1.08)
    assert lt["d_mag"][-1] > 1.0e20, "magnet dose is inert — check K_MAG_DOSE_TOK"
    assert math.isfinite(lt["magnet_life_yr"]) and lt["magnet_life_yr"] > 0.0
    # dose is monotone non-decreasing (a sink-free accumulator)
    import numpy as np
    assert np.all(np.diff(lt["d_mag"]) >= -1e-6)


def test_magnet_dose_scale_matches_the_14mev_neutron_flux_derivation():
    """
    K_MAG_DOSE_TOK must equal the unattenuated 14.1 MeV first-wall fluence per (MW/m²)·FPY:
    phi = 1e6 / (14.06 MeV in J), times FULL_POWER_YEAR_S. [T-20]
    """
    e_n_J = (1.0 - cfg.F_ALPHA_TOK) * cfg.E_DT_MEV_TOK * 1.602176634e-13
    expected = (1.0e6 / e_n_J) * cfg.FULL_POWER_YEAR_S
    assert cfg.K_MAG_DOSE_TOK == pytest.approx(expected, rel=0.02)


# ─────────────────────────────────────────────────────────────────────────────
# Lifetime tab: sustained flat-top drives the projection (PWR/MSR parity)
# ─────────────────────────────────────────────────────────────────────────────

def _lt(machine_key: str = cfg.TOK_MACHINE_ITER, **over) -> dict:
    """Life projection through the UI's own slider path, as render_tokamak_lifetime does."""
    inputs = {"TBR": 1.08, "eta_electric": 0.40, **over}
    return _lifetime_run(inputs, machine_key)


@pytest.mark.parametrize("machine_key", MACHINES)
def test_lifetime_defaults_reproduce_the_reference_discharge(machine_key):
    """
    With the flat-top sliders untouched, the projection must equal the machine's reference
    discharge — the lifetime tab's defaults may not silently describe a different plant.
    """
    ref = run_tokamak_long(machine_key, years=float(cfg.TOK_LIFETIME_YEARS), TBR=1.08)
    lt = _lt(machine_key)
    assert lt["P_fus_MW"] == pytest.approx(ref["P_fus_MW"], rel=1e-9)
    assert lt["gamma_n"] == pytest.approx(ref["gamma_n"], rel=1e-9)


def test_density_slider_reaches_every_aging_channel():
    """
    [T-7]/[T-17]/[T-18]: the sustained-flat-top sliders must re-project the whole life, the
    way the PWR/MSR sustained-power slider does. More density -> more fusion power -> more
    neutrons on the wall -> faster damage and shorter component life.
    """
    m = get_machine(cfg.TOK_MACHINE_ITER)
    lo = _lt(lt_f_G=0.6 * m.fG_ref)
    hi = _lt(lt_f_G=m.fG_ref)
    assert hi["P_fus_MW"] > lo["P_fus_MW"]
    assert hi["gamma_n"] > lo["gamma_n"]
    assert hi["dpa"][-1] > lo["dpa"][-1]
    assert hi["first_wall_life_yr"] < lo["first_wall_life_yr"]
    assert hi["e_elec"][-1] > lo["e_elec"][-1]


def test_heating_slider_reaches_the_engineering_gain():
    """
    [T-16]: P_aux is the Q_eng denominator. Raising it must raise the recirculating power —
    the lifetime tab's headline trade-off, and inert if the slider is not wired through.
    """
    lo = _lt(lt_P_aux_MW=30.0)
    hi = _lt(lt_P_aux_MW=90.0)
    assert hi["P_recirc_MW"] > lo["P_recirc_MW"]
    assert hi["P_recirc_MW"] == pytest.approx(90.0 / cfg.ETA_AUX_TOK, rel=1e-9)
    assert _card(_lifetime_kpi_cards(hi, 10.0), "Plant energy gain").value == pytest.approx(
        hi["Q_eng"], rel=1e-9,
    )


def test_binding_component_is_the_nonreplaceable_magnets():
    """
    [T-18]/[T-20]: the first wall is a swappable consumable (it drives availability, not
    end-of-life), so what actually ends the plant is the non-replaceable magnets — unless the
    coils outlast the design horizon, in which case nothing forces a shutdown.
    """
    # ITER: magnets last 383 yr, far past the 30-yr horizon -> design life governs, not the wall.
    comp, life = _binding_component(_lt(cfg.TOK_MACHINE_ITER))
    assert comp == "Design life"
    assert life == pytest.approx(float(cfg.TOK_LIFETIME_YEARS))
    # The wall's own life is NEVER the binding component now — it is replaced when it wears out.
    assert comp != "First wall"


def test_sparc_magnets_bind_before_the_horizon():
    """
    [T-20]: SPARC's thin blanket standoff means its coils take the dose limit long before the
    wall would need replacing — the reason a compact experiment is not a power plant. The
    non-replaceable magnets set its (very short) life; the wall is beside the point.
    """
    lt = _lt(cfg.TOK_MACHINE_SPARC)
    assert lt["magnet_life_yr"] < lt["first_wall_life_yr"]
    comp, life = _binding_component(lt)
    assert comp == "Magnets"
    assert life == pytest.approx(lt["magnet_life_yr"])


def test_component_limited_life_is_not_a_summary_tile():
    """
    The Component-limited life KPI was removed: its year count is dominated by two calibrated
    shield knobs ([CAL] t_blanket / λ_att), so it does not belong on the summary strip. What
    ends the plant now lives in the Magnet-dose chart and the component-detail block.
    """
    for machine in MACHINES:
        labels = [c.label for c in _lifetime_summary_cards(_lt(machine), 0.0)]
        assert "Component-limited life" not in labels
        assert labels == [
            "Lifetime energy", "Plant life remaining", "Tritium burned", "CO₂ avoided",
        ]


@pytest.mark.parametrize("machine_key", MACHINES)
def test_tritium_burned_summary_tile_matches_burn_rate(machine_key):
    """
    [T-19]: the burned-tritium tile is burn rate × capped years — accurate for both machines,
    no calibration knobs. Accrual stops at the binding end-of-plant (magnet life for SPARC),
    matching Lifetime energy / CO₂. Informational: it never trips.
    """
    lt = _lt(machine_key)
    _, life_end = _binding_component(lt)
    year = 12.0
    cap_year = min(year, life_end)
    card = _card(_lifetime_summary_cards(lt, year), "Tritium burned")
    assert card.value == pytest.approx(lt["t_burn_kg_per_yr"] * cap_year, rel=1e-9)
    assert card.value > 0.0
    assert card.status is StatusLevel.NORMAL
    # cumulative through the year: zero at startup, monotone increasing
    assert _card(_lifetime_summary_cards(lt, 0.0), "Tritium burned").value == pytest.approx(0.0)


# ─────────────────────────────────────────────────────────────────────────────
# Capacity factor is a DERIVED KPI, not a slider — [T-16] CF = availability × uptime × load
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("machine_key", MACHINES)
def test_capacity_factor_equals_availability_times_uptime_times_load(machine_key):
    """[T-16]: CF(t) = availability(t) × flat-top duty × load factor; = uptime·load at t=0."""
    lt = _lt(machine_key)
    u = lt["uptime_fraction"]
    load = lt["load_factor"]
    assert u == pytest.approx(cfg.TOK_UPTIME_FRACTION)
    assert 0.0 < load <= 1.0
    af = np.asarray(lt["availability_factor"])
    cf = np.asarray(lt["capacity_factor"])
    assert np.allclose(cf, af * u * load, rtol=1e-9)
    assert af[0] == pytest.approx(1.0)                    # no outage taken yet
    assert cf[0] == pytest.approx(u * load)              # CF starts at duty × load
    assert np.all(cf <= u + 1e-9)                         # can never exceed the duty ceiling


def test_capacity_factor_moves_with_the_flat_top_sliders():
    """
    The reported bug: the CF KPI must RESPOND to the flat-top sliders. A weaker discharge
    (lower density) delivers below rated, so its load factor — and therefore CF — must drop.
    A card that never moves when the sliders do carries no information.
    """
    m = get_machine(cfg.TOK_MACHINE_ITER)
    weak = _lt(lt_f_G=0.6 * m.fG_ref)
    strong = _lt(lt_f_G=m.fG_ref)
    assert weak["P_fus_MW"] < strong["P_fus_MW"]
    assert weak["load_factor"] < strong["load_factor"]
    # the KPI card at the default year must differ between the two discharges
    cf_weak = _card(_lifetime_kpi_cards(weak, 0.0), "Capacity factor").value
    cf_strong = _card(_lifetime_kpi_cards(strong, 0.0), "Capacity factor").value
    assert cf_weak < cf_strong - 1.0, "capacity factor did not move with the flat-top slider"


def test_capacity_factor_is_independent_of_eta_and_tbr():
    """CF is a duty/availability/load metric — the η_electric and TBR sliders must NOT move it."""
    base = _lt()
    assert _lt(eta_electric=0.20)["capacity_factor"][-1] == pytest.approx(
        base["capacity_factor"][-1], rel=1e-9)
    assert _lt(TBR=1.25)["capacity_factor"][-1] == pytest.approx(
        base["capacity_factor"][-1], rel=1e-9)


def test_capacity_factor_is_a_kpi_not_a_lever():
    """
    The whole point of this change: capacity factor is REPORTED, not dialed. It must appear as
    a KPI card equal to the derived CF at the selected year, and the run must take no `cf` input.
    """
    import inspect

    from solvers.tokamak_long import run_tokamak_long as _rtl

    assert "cf" not in inspect.signature(_rtl).parameters, "cf must not be a run input"
    lt = _lt()
    cf_year = float(np.interp(12.0, lt["t_years"], lt["capacity_factor"])) * 100.0
    card = _card(_lifetime_kpi_cards(lt, 12.0), "Capacity factor")
    assert card.value == pytest.approx(cf_year, rel=1e-6)
    assert card.status is not StatusLevel.TRIP           # a healthy CF is never a fault


def test_iter_wall_outlasts_the_horizon_so_availability_is_flat():
    """
    [T-18]: ITER's full blanket keeps the wall inside its dpa budget for the whole 30-yr life,
    so there are no replacement outages and availability stays 100% — CF is flat at duty × load.
    """
    lt = _lt(cfg.TOK_MACHINE_ITER)
    assert lt["wall_replacements"] == []
    assert np.allclose(lt["availability_factor"], 1.0)
    assert np.allclose(lt["capacity_factor"], lt["uptime_fraction"] * lt["load_factor"])


def test_sparc_wall_replacements_dent_availability():
    """
    [T-18]/[T-16]: SPARC's high wall loading forces periodic first-wall replacements, each a
    planned outage — so its availability (and therefore CF) falls below ITER's flat line.
    """
    import numpy as np

    lt = _lt(cfg.TOK_MACHINE_SPARC)
    assert len(lt["wall_replacements"]) >= 1
    af = np.asarray(lt["availability_factor"])
    assert af.min() < 0.999                                # the outages visibly dent availability
    assert af[-1] < 1.0                                    # and it never fully recovers to 100%
    assert af.min() > 0.9                                  # ...but only a little
    # AF is a cumulative average: it dips DURING each outage and recovers between them (a past
    # 60-day outage is a shrinking fraction of a growing life) — so it is not monotone.
    assert af[0] == pytest.approx(1.0)


def test_wall_dpa_sawtooths_and_never_exceeds_the_limit_by_much():
    """
    [T-18]: the CURRENT wall's damage resets on replacement. Cumulative dpa climbs past the
    limit (many walls), but the in-service wall must stay near its budget, sawtoothing down.
    """
    import numpy as np

    lt = _lt(cfg.TOK_MACHINE_SPARC)
    assert lt["dpa"][-1] > cfg.DPA_LIMIT_TOK               # cumulative crosses the limit (>1 wall)
    assert lt["wall_dpa"].max() <= cfg.DPA_LIMIT_TOK + 5.0  # but any single wall stays in budget
    assert np.min(np.diff(lt["wall_dpa"])) < 0.0           # and drops at least once (a reset)


def test_availability_figure_draws_availability_and_capacity():
    """The Plant-availability chart must draw both curves — the AF-vs-CF distinction is its job."""
    lt = _lt(cfg.TOK_MACHINE_SPARC)
    fig = _availability_figure(lt, 10.0)
    names = " ".join(t.name or "" for t in fig.data)
    assert "availability" in names and "capacity" in names
    assert len(fig.data) >= 2


def test_damage_figure_plots_the_sawtooth_wall_not_cumulative():
    """The damage chart plots the current wall (sawtooth), not the ever-climbing cumulative dpa."""
    import numpy as np

    lt = _lt(cfg.TOK_MACHINE_SPARC)
    fig = _damage_figure(lt, 10.0)
    y = np.asarray(fig.data[0].y)
    assert np.allclose(y, lt["wall_dpa"])
    assert y.max() <= cfg.DPA_LIMIT_TOK + 5.0


def test_lifetime_energy_is_cumulative_through_the_selected_year():
    """The summary energy tile integrates to the plant year, and is monotone in it."""
    lt = _lt()
    vals = [_card(_lifetime_summary_cards(lt, y), "Lifetime energy").value
            for y in (0.0, 10.0, 30.0)]
    assert vals[0] == pytest.approx(0.0, abs=1e-9)
    assert vals[0] < vals[1] < vals[2]


def test_design_life_remaining_counts_down_to_the_horizon():
    """
    "Plant life remaining" counts down to the binding end-of-plant — design horizon for
    ITER, magnet EOL for SPARC ([T-20]) — not always TOK_LIFETIME_YEARS.
    """
    lt = _lt()
    _, life_end = _binding_component(lt)
    at0 = _card(_lifetime_summary_cards(lt, 0.0), "Plant life remaining")
    at_eol = _card(_lifetime_summary_cards(lt, life_end), "Plant life remaining")
    assert at0.value == pytest.approx(life_end)
    assert at_eol.value == pytest.approx(0.0)


@pytest.mark.parametrize("selected", [0.9500000000000001, 1.05, 1.08])
def test_tbr_fan_draws_each_ratio_once_with_one_selection(selected):
    """
    [T-19] fan: one trace per breeding ratio, exactly one marked selected.

    The slider reports 0.95 as 0.9500000000000001, so deduping on raw float identity leaves
    the fan's 0.95 AND the slider's 0.95 in the set — the same curve drawn twice, with two
    legend rows both claiming to be the selection.
    """
    inputs = {"TBR": selected, "eta_electric": 0.40}
    fig = _tbr_sensitivity_figure(inputs, cfg.TOK_MACHINE_ITER, 10.0)
    names = [t.name for t in fig.data]
    assert len(names) == len(set(names)), f"duplicate traces: {names}"
    assert sum("(selected)" in n for n in names) == 1, f"not exactly one selection: {names}"
    assert f"{round(selected, 4):.2f}" in " ".join(names)


def test_component_life_bars_mark_truncation_and_keep_the_true_value():
    """
    The component-life axis stops just past the design horizon, so long lives are clipped.
    A clipped bar's DRAWN LENGTH is not its value — it must be marked (▸) and carry the true
    number, or a 383-yr magnet life reads as comparable to the 37-yr wall bar beside it.
    """
    lt = _lt(cfg.TOK_MACHINE_ITER)          # magnets ~383 yr: far past the axis
    fig = _component_life_figure(lt)
    bar = fig.data[0]
    clip = float(cfg.TOK_LIFETIME_YEARS) * 1.6
    labels = dict(zip(bar.y, bar.text))
    lengths = dict(zip(bar.y, bar.x))

    magnet_life = lt["magnet_life_yr"]
    assert magnet_life > clip, "expected an off-axis magnet life for this test"
    assert lengths["Magnets (life limit)"] == pytest.approx(clip), "clipped bar must stop at the axis"
    assert "▸" in labels["Magnets (life limit)"], "truncated bar is not marked as truncated"
    assert f"{magnet_life:.1f}" in labels["Magnets (life limit)"], "true value lost from the label"

    # A bar that fits is drawn at its real length and carries no truncation mark.
    assert lengths["First wall (replaced)"] == pytest.approx(lt["first_wall_life_yr"])
    assert "▸" not in labels["First wall (replaced)"]


def test_component_life_bars_show_infinite_life_as_infinity():
    """A zero-damage-rate life has no bar length; it is marked ∞, never drawn as a number."""
    lt = dict(_lt(cfg.TOK_MACHINE_ITER))
    lt["magnet_life_yr"] = math.inf
    fig = _component_life_figure(lt)
    labels = dict(zip(fig.data[0].y, fig.data[0].text))
    assert labels["Magnets (life limit)"].startswith("∞")


def test_unreachable_flat_top_never_reports_green_lifetime_performance():
    """
    The lifetime tab has its own operating-point sliders, so it inherits the transient tab's
    honesty rule: a discharge outside the disruption box must not claim green output.
    """
    lt = _lt(lt_f_G=1.15, lt_P_aux_MW=150.0, lt_H98=1.5)
    assert _disruption_boundaries(lt["op"]), "expected an out-of-box flat-top for this test"
    for label in ("Fusion power", "Plant energy gain", "Capacity factor"):
        card = _card(_lifetime_kpi_cards(lt, 10.0), label)
        assert card.status is StatusLevel.TRIP
        assert "UNREACHABLE" in card.description


def test_lifetime_snapshot_is_tokamak_native():
    """
    Lifetime strip must stay fusion-specific [T-16]–[T-19], not a PWR/MSR MWe clone.

    Six cards: fusion power, Q_eng, CF, wall load, wall dpa, tritium breeding.
    Magnet life is deliberately omitted — it never leaves green on ITER and skips the
    orange band on SPARC; the Magnet-dose chart carries the coil end-of-life story.
    """
    labels = [c.label for c in _lifetime_kpi_cards(_lt(), 10.0)]
    assert labels == [
        "Fusion power",
        "Plant energy gain",
        "Capacity factor",
        "Wall neutron load",
        "Wall damage",
        "Tritium breeding",
    ]
    assert "Magnet life" not in labels
    assert "Electrical power" not in labels
    assert "Boron" not in labels
    assert "Burnup" not in labels


def test_wall_neutron_load_kpi_warns_on_sparc_reference():
    """[T-17]/A12: SPARC's compact wall sits above 1 MW/m² at the reference flat-top."""
    card = _card(_lifetime_kpi_cards(_lt(cfg.TOK_MACHINE_SPARC), 0.0), "Wall neutron load")
    assert card.value > 1.0
    assert card.status is StatusLevel.WARNING
