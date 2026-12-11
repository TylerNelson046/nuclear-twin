"""Phase B (RRepair.md) — card contract & status semantics.

B1: these tests must FAIL on Phase A HEAD (6bfafdc / repair-a) and PASS after B2–B5.
No status_override tautologies; production builders and real status functions only.
"""

from __future__ import annotations

import re

import pytest

import config as cfg
from ui.kpi_card import (
    KPICard,
    StatusLevel,
    _build_card_html,
    make_dnbr_card,
    make_keff_card,
    make_reactivity_card,
)
from ui.msr_dashboard import _shared_transient_kpi_cards
from ui.tokamak_dashboard import _margin_kpi_cards, _run_transient, _transient_kpi_cards
from physics.tokamak.machines import get_machine


# ─── B1 / Decision 3–4 premises ───────────────────────────────────────────────


def test_b1_msr_default_net_electric_must_not_trip_at_nameplate() -> None:
    """MSR default Net Electric ≈ 3.520 MWe must not read TRIP (Decision 4)."""
    cards = _shared_transient_kpi_cards(power_frac=1.0, eta_thermal=0.44)
    net = next(c for c in cards if c.label == "Net electric")
    assert net.value == pytest.approx(3.52, abs=0.01)
    assert net.status is not StatusLevel.TRIP, (
        f"MSR Net electric {net.value} MWe tripped against limit={net.limit}"
    )
    from ui.kpi_card import CardKind
    assert getattr(net, "kind", None) is CardKind.INFORMATIONAL


def test_b1_pwr_electrical_nameplate_must_not_use_safety_trip() -> None:
    """PWR electrical at/below nameplate must not TRIP; 1688.5 must not read NORMAL safety."""
    from ui.kpi_card import CardKind, make_electrical_power_card

    nameplate = float(cfg.P_RATED_ELEC) / 1e6
    at_plate = make_electrical_power_card(nameplate, nameplate_mwe=nameplate, eta_thermal=0.33)
    below = make_electrical_power_card(nameplate * 0.5, nameplate_mwe=nameplate, eta_thermal=0.33)
    high = make_electrical_power_card(1688.5, nameplate_mwe=nameplate, eta_thermal=0.50)

    # Informational cards may keep an internal non-safety status; badges must not say TRIP/NORMAL.
    assert at_plate.kind is CardKind.INFORMATIONAL
    assert below.kind is CardKind.INFORMATIONAL
    assert high.kind is CardKind.INFORMATIONAL
    for card in (at_plate, below, high):
        html = _build_card_html(card)
        assert "TRIP" not in html
        assert "NORMAL" not in html
    assert "nameplate" in _build_card_html(at_plate).lower()
    html_high = _build_card_html(high)
    assert "above nameplate" in html_high.lower()


def test_b1_deep_negative_reactivity_is_not_normal() -> None:
    """−23,537 pcm must not read NORMAL (Decision 3 → SHUTDOWN)."""
    from ui.transient import reactivity_status_from_rho_pcm

    status = reactivity_status_from_rho_pcm(-23537.0)
    assert status is not StatusLevel.NORMAL
    assert status is StatusLevel.SHUTDOWN
    card = make_reactivity_card(-23537.0)  # no status_override
    assert card.status is StatusLevel.SHUTDOWN
    assert "NORMAL" not in _build_card_html(card)
    assert "SHUTDOWN" in _build_card_html(card)


def test_b1_hidden_status_threshold_must_match_printed_or_be_explained() -> None:
    """Status trip threshold must equal printed threshold unless both roles are visible."""
    card = make_dnbr_card(1.30)
    html = _build_card_html(card)
    readout_m = re.search(r'kl-limit-readout">(.*?)</div>', html, re.S)
    assert readout_m, "expected a printed threshold readout"
    readout = readout_m.group(1)
    printed = card.limit if card.limit_display is None else float(card.limit_display)
    status_trip = float(card.limit)
    if abs(printed - status_trip) > 1e-9:
        assert re.search(r"1\.0|1\.00", readout), (
            f"hidden status trip {status_trip} missing from printed readout: {readout!r}"
        )
        assert re.search(r"dnb|trip", readout, re.I), (
            f"dual thresholds need role labels in readout, got {readout!r}"
        )
    assert card.status is StatusLevel.WARNING


def test_b1_boundary_equality_f_g_dnbr_q95_triple_ignition() -> None:
    """Inclusive boundary checks through real builders / status functions."""
    from ui.kpi_card import CardKind

    m = get_machine(cfg.TOK_MACHINE_ITER)
    run_hi = _run_transient(
        cfg.TOK_MACHINE_ITER, 0.85, m.Zeff_ref, m.P_aux_ref, 1.0, m.Ip, m.B0,
    )
    margins = {c.label: c for c in _margin_kpi_cards(run_hi.op)}
    assert margins["Density limit"].value == pytest.approx(0.85, abs=0.02)
    assert margins["Density limit"].status is StatusLevel.WARNING

    assert make_dnbr_card(1.30).status is StatusLevel.WARNING

    q_eq = KPICard(
        "Safety factor", float(cfg.Q95_MIN_TOK), "",
        limit=float(cfg.Q95_MIN_TOK), warning_threshold=2.5,
        direction="higher_is_safer", description="q95",
        limit_display=float(cfg.Q95_MIN_TOK),
        limit_display_label="min safe",
    )
    assert q_eq.status is StatusLevel.TRIP

    run_lo = _run_transient(
        cfg.TOK_MACHINE_ITER, 0.5, m.Zeff_ref, m.P_aux_ref, 1.0, m.Ip, m.B0,
    )
    cards = {c.label: c for c in _transient_kpi_cards(run_lo, eta_electric=0.40)}
    triple = cards["Triple product"]
    ign = cards["Ignition margin"]
    assert triple.kind in (CardKind.PERFORMANCE, CardKind.INFORMATIONAL)
    assert ign.kind in (CardKind.PERFORMANCE, CardKind.INFORMATIONAL)
    assert triple.status not in (StatusLevel.WARNING, StatusLevel.TRIP, StatusLevel.LIMIT)
    assert ign.status not in (StatusLevel.WARNING, StatusLevel.TRIP, StatusLevel.LIMIT)


def test_b1_compare_pwr_eta_labels_rated_vs_operating_denominator() -> None:
    """Compare must label rated vs operating denominators for PWR η."""
    from ui.reactor_comparison import build_comparison, design_point_rows

    profiles = build_comparison()
    pwr = next(p for p in profiles if p.short == "PWR")
    assert pwr.P_primary_MW == pytest.approx(3400.0)
    rows = dict(design_point_rows(profiles))
    idx = list(profiles).index(pwr)
    eta_cell = rows["Conversion efficiency"][idx]
    denom = getattr(pwr, "eta_denominator_label", "")
    blob = f"{denom} {pwr.eta_label} {eta_cell} {pwr.primary_basis}".lower()
    assert "rated" in blob, (
        "Compare PWR η divides by rated 3400 MWth but does not label the rated denominator"
    )


def test_b3_reactivity_boundaries_no_override() -> None:
    """Decision 3 bands via real status function — no status_override."""
    from ui.transient import reactivity_status_from_rho_pcm

    assert reactivity_status_from_rho_pcm(497.6) is StatusLevel.TRIP
    assert reactivity_status_from_rho_pcm(497.5) is StatusLevel.WARNING
    assert reactivity_status_from_rho_pcm(200.1) is StatusLevel.WARNING
    assert reactivity_status_from_rho_pcm(200.0) is StatusLevel.NORMAL
    assert reactivity_status_from_rho_pcm(0.0) is StatusLevel.NORMAL
    assert reactivity_status_from_rho_pcm(-200.0) is StatusLevel.NORMAL
    assert reactivity_status_from_rho_pcm(-200.1) is StatusLevel.SUBCRITICAL
    assert reactivity_status_from_rho_pcm(-999.9) is StatusLevel.SUBCRITICAL
    assert reactivity_status_from_rho_pcm(-1000.0) is StatusLevel.SHUTDOWN

    for rho, expect in (
        (497.6, StatusLevel.TRIP),
        (300.0, StatusLevel.WARNING),
        (0.0, StatusLevel.NORMAL),
        (-500.0, StatusLevel.SUBCRITICAL),
        (-23537.0, StatusLevel.SHUTDOWN),
    ):
        assert make_reactivity_card(rho).status is expect
        k = 1.0 / (1.0 - rho / 1e5)
        assert make_keff_card(k).status is expect


def test_b3_electrical_power_frac_and_eta_extremes() -> None:
    """PWR/MSR electrical at 0/50/100/110% and η extremes — informational, rated≠power_frac."""
    from ui.kpi_card import CardKind, make_electrical_power_card

    nameplate = float(cfg.P_RATED_ELEC) / 1e6
    for frac in (0.0, 0.5, 1.0, 1.1):
        mwe = nameplate * frac
        card = make_electrical_power_card(mwe, nameplate_mwe=nameplate, eta_thermal=0.33)
        assert card.kind is CardKind.INFORMATIONAL
        assert card.status not in (StatusLevel.TRIP, StatusLevel.WARNING, StatusLevel.LIMIT)

    c50 = _shared_transient_kpi_cards(power_frac=0.5, eta_thermal=0.44)
    c100 = _shared_transient_kpi_cards(power_frac=1.0, eta_thermal=0.44)
    net50 = next(c for c in c50 if c.label == "Net electric")
    net100 = next(c for c in c100 if c.label == "Net electric")
    rated50 = net50.limit_display if net50.limit_display is not None else net50.limit
    rated100 = net100.limit_display if net100.limit_display is not None else net100.limit
    assert rated50 == pytest.approx(rated100, rel=1e-9)
    assert rated100 == pytest.approx(3.52, abs=0.01)
    assert net50.value == pytest.approx(net100.value * 0.5, rel=1e-6)


def test_b5_appendix_a_mixed_commanded_operating_labelled() -> None:
    """Appendix A Phase B: mixed commanded-vs-operating state must be labelled."""
    from ui.transient import mixed_state_banner_text

    text = mixed_state_banner_text(
        commanded_power_frac=0.50,
        operating_power_frac=0.50,
        rho_pcm_at_command=1224.0,
        rod_frac=0.0,
        boron_ppm=float(cfg.PWR_DEFAULT_BORON_PPM),
        crit_search_capped=False,
    )
    assert text, "mixed/invalid state must produce a visible label"
    assert re.search(r"mixed|invalid|commanded|operating", text, re.I)

    rods_mixed = mixed_state_banner_text(
        commanded_power_frac=0.50,
        operating_power_frac=0.0,
        rho_pcm_at_command=-5000.0,
        rod_frac=0.50,
        boron_ppm=float(cfg.PWR_DEFAULT_BORON_PPM),
        crit_search_capped=False,
        fuel_temp_implies_full_power=True,
    )
    assert rods_mixed and re.search(r"mixed|invalid|rod|operating", rods_mixed, re.I)

    boron_cap = mixed_state_banner_text(
        commanded_power_frac=1.0,
        operating_power_frac=1.0,
        rho_pcm_at_command=5000.0,
        rod_frac=0.0,
        boron_ppm=0.0,
        crit_search_capped=True,
    )
    assert boron_cap and re.search(r"boron|cap|mixed|invalid", boron_cap, re.I)
