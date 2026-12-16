# tests/test_r3_honest_cards.py — Phase R3 card-contract gates.

from __future__ import annotations

import pytest

pytest.importorskip("streamlit.testing.v1")

from config import K_EFF_TRIP, P_RATED_ELEC, P_RATED_TH
from conftest import make_app_test
from models.pwr.thermal import fuel_radial_profile
from ui.kpi_card import (
    StatusLevel,
    _build_card_html,
    make_dnbr_card,
    make_keff_card,
    make_reactivity_card,
)
from ui.reactor_selector import REACTOR_PWR
from ui.tokamak_dashboard import _transient_kpi_cards, _run_transient
from physics.tokamak.machines import get_machine
import config as cfg


def test_keff_card_shows_absolute_k_not_delta() -> None:
    """Absolute k is displayed; status comes from the real two-sided status function (no override)."""
    card = make_keff_card(1.0023)
    assert card.status is StatusLevel.WARNING  # +229 pcm: above the warning band, below trip
    html = _build_card_html(card)
    assert "1.00230" in html
    assert "Δk" not in html
    assert "trip" in html.lower()
    assert f"{float(K_EFF_TRIP):.3f}" in html


def test_keff_status_is_two_sided_through_the_real_function() -> None:
    """Boundaries through make_keff_card itself: deep subcritical is SHUTDOWN, never a +trip judgement."""
    expected = [
        (0.90, StatusLevel.SHUTDOWN),
        (1.0000, StatusLevel.NORMAL),
        (1.0015, StatusLevel.NORMAL),
        (1.0023, StatusLevel.WARNING),
        (float(K_EFF_TRIP) + 1e-6, StatusLevel.TRIP),
    ]
    for k, status in expected:
        assert make_keff_card(k).status is status, f"k_eff={k}"


def test_reactivity_deep_subcritical_is_shutdown_not_normal() -> None:
    """Decision 3 — deep negative ρ is SHUTDOWN, not NORMAL (no status_override)."""
    card = make_reactivity_card(-23537.0)
    assert card.status is StatusLevel.SHUTDOWN
    html = _build_card_html(card)
    assert "supercritical trip" in html
    assert "SHUTDOWN" in html
    assert "NORMAL" not in html


def test_dnbr_out_of_domain_is_n_a_not_capped() -> None:
    """Phase C: huge/out-of-envelope DNBR must not print capped 10.00 as NORMAL."""
    from ui.transient import dnbr_card_for_state
    from ui.kpi_card import _build_card_html

    # Post-SCRAM-like tiny heat at low flow → outside project envelope → N/A
    card = dnbr_card_for_state(
        flow_frac=0.05,
        T_outlet_C=348.0,
        total_heat_W=1e3,
        q_linear_kW_m=1e-6,
        G_rated=1.0,
    )
    html = _build_card_html(card)
    assert "N/A" in html
    assert "NORMAL" not in html
    assert "10.00" not in html


def test_centerline_radial_profile_is_finite() -> None:
    Tcl, Tavg, Tsurf = fuel_radial_profile(float(P_RATED_TH), 325.0)
    assert Tcl > Tavg > Tsurf
    assert Tcl < 3000.0


def test_pwr_page_shows_centerline_and_nameplate() -> None:
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_PWR
    at.session_state["active_reactor"] = REACTOR_PWR
    at.session_state["pwr_view_mode"] = "snapshot"
    at.session_state["scenario_cache"] = {}
    at.run()
    assert not at.exception
    body = " ".join(getattr(m, "value", "") or "" for m in at.markdown)
    assert "Fuel centerline (approx)" in body or "Fuel centerline · APPROXIMATION" in body
    assert "nameplate" in body.lower()
    nameplate = float(P_RATED_ELEC) / 1e6
    assert f"{nameplate:.0f}" in body


def test_compare_mode_sparc_house_load_uses_sparc_aux() -> None:
    """R3.2: SPARC net must use SPARC aux (≈28 MWe house), not ITER's 125."""
    from physics.tokamak import plant

    iter_m = get_machine(cfg.TOK_MACHINE_ITER)
    sparc_m = get_machine(cfg.TOK_MACHINE_SPARC)
    # Design aux fraction = 1.0
    run_s = _run_transient(
        cfg.TOK_MACHINE_SPARC, sparc_m.fG_ref, sparc_m.Zeff_ref,
        sparc_m.P_aux_ref, 1.0, sparc_m.Ip, sparc_m.B0,
    )
    bop = plant.plant_output(run_s.op.P_fus, run_s.op.P_aux, run_s.op.P_brem, eta_electric=0.40)
    house_mwe = bop.P_recirc / 1e6
    assert house_mwe == pytest.approx(sparc_m.P_aux_ref / cfg.ETA_AUX_TOK, rel=1e-6)
    assert house_mwe < 40.0  # SPARC ~28, not ITER ~125
    assert iter_m.P_aux_ref / cfg.ETA_AUX_TOK > 100.0
