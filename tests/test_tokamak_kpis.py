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
from solvers.tokamak_short import TokamakDrivers, solve_operating_point
from tests.support import reference_drivers
from ui.kpi_card import StatusLevel, _format_display_value
from ui.tokamak_dashboard import (
    _disruption_boundaries,
    _fusion_gain_card,
    _shot_terminated,
    _terminating_limits,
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
    """
    A viable high-Q point must display its true Q, not a truncated sentinel. [T-12]

    Phase 6.3: points outside Greenwald/Troyon collapse the displayed Q to 0 — so this
    fixture stays inside the operating box (see also the terminated-shot tests below).
    """
    op = _viable_ignited_point()
    assert op.Q > 99.0, "fixture must sit above the old 99 cap to be a regression test"
    assert not _shot_terminated(op)
    card = _fusion_gain_card(op)
    assert card.value == pytest.approx(op.Q), "Q card must carry the true, uncapped value"
    assert "99" != _format_display_value(card)
    shown = _format_display_value(card)
    if shown != "∞":
        assert float(shown.replace(",", "")) == pytest.approx(op.Q, rel=1e-3)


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
    assert any("Greenwald" in c for c in crossed)
    assert any("Troyon" in c for c in crossed)
    assert _shot_terminated(op)


def test_unreachable_operating_point_never_reports_green_performance():
    """
    Phase 6.3: Greenwald/Troyon terminate the shot — performance KPIs collapse to 0
    and never render NORMAL.
    """
    op = _q11k_point()
    run = _TokTransientRun(
        machine_key=cfg.TOK_MACHINE_ITER, drv=None, op=op, sol=None,
        t=None, T_keV=None, P_fus_MW=None, Q=None,
    )
    from dataclasses import replace
    m = replace(get_machine(cfg.TOK_MACHINE_ITER), Ip=21.0, B0=6.9)
    run.drv = TokamakDrivers(machine=m, f_G=1.15, Z_eff=1.0, P_aux_MW=1.0, H98=1.5)

    from ui.kpi_card import _build_card_html
    cards = _transient_kpi_cards(run, eta_electric=0.40)
    for label in ("Fusion gain", "Fusion power", "Net electric", "Triple product"):
        card = _card(cards, label)
        html = _build_card_html(card)
        # B.6 — performance/informational: no safety NORMAL/TRIP badge; terminated label.
        assert "NORMAL" not in html, f"{label} reads green on a disrupting plasma"
        assert "TRIP" not in html, f"{label} must not show a safety TRIP badge"
        assert "TERMINATED" in card.description or "TERMINATED" in html
        assert card.value == pytest.approx(0.0) or card.value_override in ("0", "N/A")


@pytest.mark.parametrize("machine_key", MACHINES)
def test_reference_discharge_is_inside_the_operating_box(machine_key):
    """The published reference points must be viable — no boundary crossed, no banner."""
    assert _disruption_boundaries(_ref_run(machine_key).op) == []


def _viable_ignited_point():
    """
    Max-viable-Q corner: Q ~ 3100 with NO boundary crossed (f_beta ~0.91, f_G 0.99).

    Phase E audit: the inclusive project UI band treats f_G >= 1.0 as TRIP + terminated,
    so this fixture sits just inside (0.99) rather than on the Greenwald wall. Huge Q here
    is NOT explained away by disruption — the plasma has ignited, so P_fus no longer
    responds to P_aux and Q = P_fus/P_aux just reports the shrinking denominator.
    """
    from dataclasses import replace

    m = replace(get_machine(cfg.TOK_MACHINE_ITER), Ip=18.0, B0=6.9)
    return solve_operating_point(
        TokamakDrivers(machine=m, f_G=0.99, Z_eff=1.0, P_aux_MW=1.0, H98=1.0),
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
# Phase 6.3 — discharge termination on Greenwald / Troyon
# ─────────────────────────────────────────────────────────────────────────────

def test_greenwald_overdrive_terminates_and_collapses_power():
    """f_G > 1 ends the shot; fusion / electric KPIs display 0 (not huge arithmetic)."""
    from dataclasses import replace
    m = get_machine(cfg.TOK_MACHINE_ITER)
    drv = TokamakDrivers(machine=m, f_G=1.10, Z_eff=m.Zeff_ref, P_aux_MW=m.P_aux_ref, H98=1.0)
    op = solve_operating_point(drv)
    assert op.f_G > 1.0
    assert any("Greenwald" in t for t in _terminating_limits(op))
    assert _shot_terminated(op)
    run = _TokTransientRun(
        machine_key=cfg.TOK_MACHINE_ITER, drv=drv, op=op, sol=None,
        t=None, T_keV=None, P_fus_MW=None, Q=None,
    )
    from ui.kpi_card import CardKind, _build_card_html
    cards = {c.label: c for c in _transient_kpi_cards(run, eta_electric=0.40)}
    assert cards["Fusion power"].value == pytest.approx(0.0)
    assert cards["Gross electric"].value == pytest.approx(0.0) or cards["Gross electric"].value_override == "N/A"
    assert cards["Fusion gain"].value == pytest.approx(0.0)
    assert cards["Gross electric"].kind is CardKind.INFORMATIONAL
    html_pf = _build_card_html(cards["Fusion power"])
    assert "NORMAL" not in html_pf and "TRIP" not in html_pf
    assert "TERMINATED" in cards["Fusion power"].description


def test_margins_lead_the_kpi_strip():
    """Phase 6.2: Greenwald / Troyon / q95 lead the discharge strip."""
    run = _ref_run(cfg.TOK_MACHINE_ITER)
    labels = [c.label for c in _transient_kpi_cards(run, eta_electric=0.40)]
    assert labels[:3] == ["Density limit", "Pressure limit", "Safety factor"]
