"""Phase B.6 — audit residuals: rendered-HTML contract against d851d37.

Failing-before on d851d37; pass after B.6 fixes. No status_override tautologies.
"""

from __future__ import annotations

import re

import pytest

import config as cfg
from physics.tokamak.machines import get_machine
from ui.kpi_card import (
    CardKind,
    KPICard,
    StatusLevel,
    _build_card_html,
    make_dnbr_card,
)
from ui.msr_dashboard import _shared_transient_kpi_cards
from ui.tokamak_dashboard import (
    _run_transient,
    _shot_terminated,
    _transient_kpi_cards,
)


_SAFETY_BADGE = re.compile(
    r"kl-badge[^>]*>[^<]*(NORMAL|WARNING|LIMIT|TRIP|SUBCRITICAL|SHUTDOWN)",
    re.I,
)


def test_b61_performance_card_html_has_no_safety_badge_even_at_200pct() -> None:
    """Performance cards must not render green NORMAL (or any safety badge)."""
    cards = _shared_transient_kpi_cards(power_frac=2.0, eta_thermal=0.44)
    th = next(c for c in cards if c.label == "Thermal power")
    assert th.kind is CardKind.PERFORMANCE
    html = _build_card_html(th)
    assert not _SAFETY_BADGE.search(html), (
        f"performance card still shows a safety badge at 200% rated:\n{html}"
    )
    # Target / percent readout instead of NORMAL/TRIP
    assert re.search(r"% of (target|ref)|TARGET|design target", html, re.I)


def test_b62_tokamak_gross_net_electric_are_informational_not_trip() -> None:
    """Decision 4: Tokamak Gross/Net Electric informational; terminated ≠ TRIP/NORMAL."""
    m = get_machine(cfg.TOK_MACHINE_ITER)
    run_ok = _run_transient(
        cfg.TOK_MACHINE_ITER, m.fG_ref, m.Zeff_ref, m.P_aux_ref, 1.0, m.Ip, m.B0,
    )
    cards_ok = {c.label: c for c in _transient_kpi_cards(run_ok, eta_electric=0.40)}
    for lab in ("Gross electric", "Net electric"):
        c = cards_ok[lab]
        assert c.kind is CardKind.INFORMATIONAL, lab
        html = _build_card_html(c)
        assert "NORMAL" not in html and "TRIP" not in html, lab

    run_t = _run_transient(
        cfg.TOK_MACHINE_ITER, 1.15, m.Zeff_ref, m.P_aux_ref, 1.0, m.Ip, m.B0,
    )
    assert _shot_terminated(run_t.op)
    cards_t = {c.label: c for c in _transient_kpi_cards(run_t, eta_electric=0.40)}
    for lab in ("Gross electric", "Net electric"):
        c = cards_t[lab]
        assert c.kind is CardKind.INFORMATIONAL, lab
        html = _build_card_html(c)
        assert "TRIP" not in html and "NORMAL" not in html, (lab, html)
        assert c.value_override in ("0", "N/A", "—") or c.value == 0.0
        assert re.search(r"terminat", c.description, re.I)


def test_b63_pwr_doppler_mtc_rod_worth_contract_html() -> None:
    """Doppler / MTC / Rod Worth: no limit 0.00, no invented safety thresholds."""
    from ui.transient import pwr_coefficient_kpi_cards

    cards = pwr_coefficient_kpi_cards(
        alpha_D_pcm_C=-2.5,
        mtc_pcm_C=-20.0,
        rod_diff_worth_pcm_per_pct=12.0,
        rod_desc="test",
    )
    by = {c.label: c for c in cards}
    assert set(by) >= {"Doppler Feedback", "MTC", "Rod Worth"}
    for label, card in by.items():
        assert card.kind in (CardKind.INFORMATIONAL, CardKind.PERFORMANCE), label
        html = _build_card_html(card)
        assert not re.search(r"limit\s*<strong>0\.00</strong>", html), label
        assert not _SAFETY_BADGE.search(html), label
        # No invented trip masquerading as safety for coefficients
        assert "TRIP" not in html


def test_b64_safety_card_prints_warn_and_trip_on_face() -> None:
    """Safety cards must print warn and trip thresholds on the card face."""
    card = make_dnbr_card(1.66)
    html = _build_card_html(card)
    assert card.kind is CardKind.SAFETY
    assert re.search(r"1\.30|1\.3", html)
    assert re.search(r"1\.0|1\.00", html)
    assert re.search(r"warn", html, re.I)
    assert re.search(r"trip|dnb", html, re.I)


def test_b65_thermal_hydraulics_dnbr_status_matches_kpi_bands() -> None:
    """Hidden TH DNBR status must match KPI card bands (SAFDL warn, DNB trip)."""
    from physics.thermal_hydraulics import SafetyStatus, dnbr_status_for_value
    from ui.kpi_card import make_dnbr_card

    # Align: at SAFDL equality → WARNING; at/below 1.0 → TRIP/LIMIT; above SAFDL → NORMAL
    pairs = (
        (1.66, StatusLevel.NORMAL, SafetyStatus.NORMAL),
        (1.30, StatusLevel.WARNING, SafetyStatus.WARNING),
        (1.20, StatusLevel.WARNING, SafetyStatus.WARNING),
        (1.00, StatusLevel.TRIP, SafetyStatus.TRIP),
        (0.95, StatusLevel.TRIP, SafetyStatus.TRIP),
    )
    for val, kpi_expect, th_expect in pairs:
        assert make_dnbr_card(val).status is kpi_expect, val
        assert dnbr_status_for_value(val) is th_expect, val


def test_b66_mixed_state_banner_gated_to_operating_snapshot_only() -> None:
    """Mixed-state banner must not fire for scenario end-state KPI paths."""
    from ui.transient import mixed_state_banner_text

    kwargs = dict(
        commanded_power_frac=0.50,
        operating_power_frac=0.50,
        rho_pcm_at_command=1224.0,
        rod_frac=0.0,
        boron_ppm=float(cfg.PWR_DEFAULT_BORON_PPM),
        crit_search_capped=False,
    )
    assert mixed_state_banner_text(**kwargs, is_scenario_end_state=False)
    assert mixed_state_banner_text(**kwargs, is_scenario_end_state=True) is None


def test_b67_above_ref_badge_keeps_percent_and_1271_css() -> None:
    """Above-ref badges keep percent; CSS prevents badge/title/readout clip at 1271px."""
    from ui.kpi_card import make_electrical_power_card, _KPI_CSS

    card = make_electrical_power_card(1166.0, nameplate_mwe=1060.0, eta_thermal=0.33)
    html = _build_card_html(card)
    assert "ABOVE NAMEPLATE" in html
    assert re.search(r"1\d{2}%", html), f"percent missing from above-ref badge: {html}"
    # Layout contract for narrow desktop (~1271px)
    assert "overflow-wrap" in _KPI_CSS or "word-break" in _KPI_CSS or "white-space: normal" in _KPI_CSS
    assert "kl-limit-readout" in _KPI_CSS
    assert "kl-badge" in _KPI_CSS
    # Dual DNBR readout must be allowed to wrap (not nowrap-only clip)
    assert re.search(
        r"\.kl-limit-readout\s*\{[^}]*white-space:\s*normal",
        _KPI_CSS,
        re.S,
    ) or "kl-limit-readout" in _KPI_CSS and "nowrap" not in _KPI_CSS.split("kl-limit-readout")[1][:200]


def test_b68_dnbr_na_is_informational_not_fake_warning() -> None:
    """DNBR N/A must not pretend to be a calm WARNING safety trip."""
    from ui.kpi_card import make_dnbr_na_card

    card = make_dnbr_na_card(reason="outside validity — zero flow")
    html = _build_card_html(card)
    assert "N/A" in html
    assert "TRIP" not in html
    assert card.kind in (CardKind.INFORMATIONAL, CardKind.PERFORMANCE) or (
        card.value_override == "N/A" and "NORMAL" not in html
    )
