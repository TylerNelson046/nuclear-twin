"""Phase C.6 — failing-first tests & AppTest gates for C.6 fixes.

Covers all five C.6 requirements:
  1. Mixed rods-100%: centerline must not render NORMAL below fuel average;
     must render N/A with reason unless power/thermal bases are coherent.
  2. Prompt-supercritical only when rho >= beta_eff (650.2 pcm):
     between +200 pcm and beta_eff must NOT be labelled prompt-supercritical
     or suppress the slider ODE; test boron 0 / rods 100% and a true prompt case.
  3. DNBR is steady-state only: transient scenario end states, including SCRAM,
     must render N/A with reason (no caps, no absurd NORMAL).
  4. Phase C gate values match live code.
  5. AppTest rendered checks: invalid suppression, valid reduced case,
     mixed rods, SCRAM, MSR low flow.
"""

from __future__ import annotations

import re

import pytest

pytest.importorskip("streamlit.testing.v1")

import config as cfg
from cache.scenarios import get_cached_scenario, scenario_run_meta
from conftest import make_app_test
from physics.pwr_domain import (
    boron_prompt_excursion,
    dnbr_project_validity,
    predicted_bulk_outlet_C,
)
from scenarios.library import SCENARIOS
from solvers.short_scale import find_critical_power_fraction, ode_steady_snapshot
from ui.kpi_card import CardKind, StatusLevel, _build_card_html
from ui.reactor_selector import REACTOR_MSR, REACTOR_PWR
from ui.transient import (
    _G_RATED_KG_M2S,
    _Q_LINEAR_RATED_KW_M,
    centerline_card_for_state,
    dnbr_card_for_state,
)


def _strip_html(raw: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw)).strip()


def _page_text(at) -> str:
    parts = [
        *(getattr(m, "value", "") or "" for m in at.markdown),
        *(getattr(w, "value", "") or "" for w in at.warning),
        *(getattr(i, "value", "") or "" for i in at.info),
        *(getattr(e, "value", "") or "" for e in at.error),
        *(getattr(s, "value", "") or "" for s in at.success),
    ]
    return " ".join(parts)


def _card_block(markdown_items, label_substr: str) -> str:
    """Extract the individual KPI card HTML block containing label_substr."""
    for m in markdown_items:
        val = getattr(m, "value", "") or ""
        if '<div class="kl-card ' not in val or label_substr not in val:
            continue
        chunks = val.split('<div class="kl-card ')
        for chunk in chunks[1:]:
            if label_substr in chunk:
                return '<div class="kl-card ' + chunk
    return ""


# ── C.6.1: Mixed rods-100% centerline coherence ──────────────────────────────


def test_c6_mixed_rods_100pct_centerline_is_na_not_normal_below_fuel_avg() -> None:
    """At P100/F100/Rods100%, operating power=0 while T_fuel_avg≈730 °C → N/A."""
    snap = ode_steady_snapshot(
        1.0,
        B_ppm=float(cfg.PWR_DEFAULT_BORON_PPM),
        rod_fraction=1.0,
        force_critical=False,
    )
    crit_pf, _ = find_critical_power_fraction(
        B_ppm=float(cfg.PWR_DEFAULT_BORON_PPM),
        flow_frac=1.0,
        rod_fraction=1.0,
    )
    assert crit_pf < 0.05
    assert snap.T_fuel_C > 700.0

    card = centerline_card_for_state(
        is_scenario_end_state=False,
        scenario_key=None,
        power_frac=crit_pf,
        T_cool_C=float(snap.T_cool_C),
        domain_valid=True,
        commanded_power_frac=1.0,
        T_fuel_avg_C=float(snap.T_fuel_C),
    )
    html = _build_card_html(card)
    assert card.value_override == "N/A"
    assert card.kind is CardKind.INFORMATIONAL
    assert "N/A" in html
    assert "NORMAL" not in html
    assert "coherent" in card.description.lower() or "incoherent" in card.description.lower() or "basis" in card.description.lower()


# ── C.6.2: Prompt-supercritical threshold = beta_eff (650.2 pcm) ─────────────


def test_c6_prompt_supercritical_only_at_or_above_beta_eff() -> None:
    """Between +200 pcm and beta_eff (650.2 pcm) is delayed-supercritical, not prompt."""
    beta_pcm = float(cfg.BETA_TOTAL) * 1e5
    assert beta_pcm == pytest.approx(650.2, abs=0.5)

    # Delayed-supercritical (+200 < rho < beta_eff): must NOT flag prompt / suppress ODE
    for rho_delayed in (201.0, 332.51, 500.0, beta_pcm - 0.5):
        flag, reason = boron_prompt_excursion(
            rho_pcm=rho_delayed,
            crit_search_capped=False,
            supercritical=True,
        )
        assert flag is False, f"rho={rho_delayed:+.1f} pcm (< beta_eff) wrongly flagged: {reason}"
        assert "prompt" not in reason.lower()

    # True prompt-supercritical (rho >= beta_eff): MUST flag and label prompt-supercritical
    for rho_prompt in (beta_pcm, beta_pcm + 50.0, 2000.0, 10332.5):
        flag, reason = boron_prompt_excursion(
            rho_pcm=rho_prompt,
            crit_search_capped=False,
            supercritical=True,
        )
        assert flag is True, f"rho={rho_prompt:+.1f} pcm (>= beta_eff) must flag"
        assert "prompt" in reason.lower()
        assert f"{beta_pcm:.1f}" in reason or "β" in reason or "beta" in reason.lower()


def test_c6_boron_zero_rods_100_and_true_prompt_case() -> None:
    """Verify Boron=0/Rods=100% classification matches rho vs beta_eff, and B=0/Rods=0% is prompt."""
    beta_pcm = float(cfg.BETA_TOTAL) * 1e5

    snap_b0_r100 = ode_steady_snapshot(1.0, B_ppm=0.0, rod_fraction=1.0, force_critical=False)
    crit_b0_r100, cap_b0_r100 = find_critical_power_fraction(B_ppm=0.0, flow_frac=1.0, rod_fraction=1.0)
    flag_100, reason_100 = boron_prompt_excursion(
        rho_pcm=snap_b0_r100.rho_net_pcm,
        crit_search_capped=cap_b0_r100,
        supercritical=crit_b0_r100 > 1.0,
    )
    if snap_b0_r100.rho_net_pcm < beta_pcm and not cap_b0_r100:
        assert flag_100 is False
        assert "prompt" not in reason_100.lower()
    else:
        assert flag_100 is True

    # True prompt-supercritical case: B=0, Rods=0%
    snap_prompt = ode_steady_snapshot(1.0, B_ppm=0.0, rod_fraction=0.0, force_critical=False)
    assert snap_prompt.rho_net_pcm >= beta_pcm
    crit_p, cap_p = find_critical_power_fraction(B_ppm=0.0, flow_frac=1.0, rod_fraction=0.0)
    flag_p, reason_p = boron_prompt_excursion(
        rho_pcm=snap_prompt.rho_net_pcm,
        crit_search_capped=cap_p,
        supercritical=crit_p > 1.0,
    )
    assert flag_p is True
    assert "prompt" in reason_p.lower() or "capped" in reason_p.lower()


# ── C.6.3: DNBR steady-state only (all transient scenarios incl. SCRAM → N/A) ─


@pytest.mark.parametrize("sc_key", list(SCENARIOS.keys()))
def test_c6_dnbr_all_scenario_end_states_are_na(sc_key: str) -> None:
    """DNBR is steady-state only — every transient scenario end state (incl. SCRAM) is N/A."""
    sc = SCENARIOS[sc_key]
    entry = get_cached_scenario(sc_key, {})
    meta = scenario_run_meta(entry, sc)
    sol = entry.sol
    t_end = float(sol.t[-1])
    n_end = max(0.0, float(sol.y[cfg.IDX_N, -1]))
    dh_f = meta.get("decay_heat_func")
    dh_W = float(dh_f(t_end)) if dh_f is not None else 0.0
    total_W = n_end * float(cfg.P_RATED_TH) + dh_W
    q_lin = (total_W / float(cfg.P_RATED_TH)) * _Q_LINEAR_RATED_KW_M
    T_out = float(sol.y[cfg.IDX_TCOOL, -1])
    ff = float(meta["end_flow_frac"])

    v = dnbr_project_validity(
        flow_frac=ff,
        T_outlet_C=T_out,
        total_heat_W=total_W,
        is_scenario_end_state=True,
        scenario_key=sc_key,
    )
    assert v.in_domain is False
    assert "steady" in v.reason.lower() or "transient" in v.reason.lower() or "scenario" in v.reason.lower()

    card = dnbr_card_for_state(
        flow_frac=ff,
        T_outlet_C=T_out,
        total_heat_W=total_W,
        q_linear_kW_m=q_lin,
        G_rated=_G_RATED_KG_M2S,
        is_scenario_end_state=True,
        scenario_key=sc_key,
    )
    html = _build_card_html(card)
    assert card.value_override == "N/A"
    assert "N/A" in html
    assert "NORMAL" not in html
    assert "10.00" not in html


# ── C.6.4: Gate values from live code ─────────────────────────────────────────


def test_c6_gate_default_dnbr_centerline_mwe_from_code() -> None:
    """Defaults: DNBR 1.662, centerline 825.7 °C, MWe 1122.0 @η=0.33 / 1700.0 @η=0.50."""
    from models.pwr.thermal import fuel_radial_profile
    from ui.transient import _outlet_temp_from_power

    tout = _outlet_temp_from_power(float(cfg.P_RATED_TH), 1.0)
    dnbr_card = dnbr_card_for_state(
        flow_frac=1.0,
        T_outlet_C=tout,
        total_heat_W=float(cfg.P_RATED_TH),
        q_linear_kW_m=float(_Q_LINEAR_RATED_KW_M),
        G_rated=float(_G_RATED_KG_M2S),
    )
    snap = ode_steady_snapshot(
        1.0, B_ppm=float(cfg.B_BOC), rod_fraction=0.0, force_critical=False
    )
    tcl, _, _ = fuel_radial_profile(float(cfg.P_RATED_TH), float(snap.T_cool_C))
    mwe_33 = float(cfg.P_RATED_TH) * 0.33 / 1e6
    mwe_50 = float(cfg.P_RATED_TH) * 0.50 / 1e6

    assert dnbr_card.value == pytest.approx(1.662, abs=0.001)
    assert tcl == pytest.approx(825.7, abs=0.1)
    assert mwe_33 == pytest.approx(1122.0, abs=0.05)
    assert mwe_50 == pytest.approx(1700.0, abs=0.05)
    # Documented old defaults must not be re-claimed as current
    assert dnbr_card.value != pytest.approx(1.670, abs=0.0005)
    assert tcl != pytest.approx(823.6, abs=0.05)
    assert mwe_33 != pytest.approx(1117.6, abs=0.05)


# ── C.6.5: Rendered AppTest coverage ─────────────────────────────────────────


def _open_pwr():
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_PWR
    at.session_state["active_reactor"] = REACTOR_PWR
    at.session_state["pwr_view_mode"] = "snapshot"
    at.session_state["scenario_cache"] = {}
    at.run()
    assert not at.exception
    return at


def test_c6_apptest_defaults_dnbr_centerline_normal() -> None:
    """Rendered AppTest: default HFP B1200 shows finite DNBR + centerline NORMAL."""
    at = _open_pwr()
    assert not at.exception
    txt = _page_text(at)
    assert "Traceback" not in txt
    assert "Prompt-supercritical" not in txt
    dnbr_html = _card_block(at.markdown, "DNBR")
    cl_html = _card_block(at.markdown, "Fuel centerline")
    assert dnbr_html and "NORMAL" in dnbr_html and "N/A" not in dnbr_html
    assert cl_html and "NORMAL" in cl_html and "N/A" not in cl_html
    assert "1.66" in dnbr_html or "1.662" in dnbr_html


def test_c6_apptest_invalid_flow_suppression() -> None:
    """Rendered AppTest: F=0% and F=10% at P=100% hide KPIs & suppress ODE."""
    for flow_pct in (0, 10):
        at = _open_pwr()
        at.slider(key="coolant_flow_pct").set_value(flow_pct).run()
        assert not at.exception
        txt = _page_text(at)
        assert "Invalid steady operating domain" in txt
        assert "suppressed" in txt.lower()
        # KPI cards must be hidden (not rendered in the main KPI grid)
        assert _card_block(at.markdown, "DNBR") == ""
        assert _card_block(at.markdown, "k-effective") == ""
        assert "Traceback" not in txt
        if flow_pct == 0:
            # Must not print predicted outlet = 293.0 °C at zero flow!
            assert "Predicted bulk outlet: **293.0 °C**" not in txt
            assert "unbounded" in txt.lower()


def test_c6_apptest_valid_reduced_p50_f50() -> None:
    """Rendered AppTest: P=50%/F=50%/B=1280 is delayed/critical-valid; DNBR+centerline NORMAL."""
    at = _open_pwr()
    at.slider(key="power_pct").set_value(50).run()
    at.slider(key="coolant_flow_pct").set_value(50).run()
    at.slider(key="pwr_boron_ppm").set_value(1280).run()
    assert not at.exception
    txt = _page_text(at)
    assert "Invalid steady operating domain" not in txt
    assert "Prompt-supercritical" not in txt
    assert "k-effective" in txt
    assert "DNBR" in txt
    assert "Traceback" not in txt
    dnbr_html = _card_block(at.markdown, "DNBR")
    cl_html = _card_block(at.markdown, "Fuel centerline")
    assert dnbr_html and "NORMAL" in dnbr_html and "N/A" not in dnbr_html
    assert cl_html and "NORMAL" in cl_html and "N/A" not in cl_html


@pytest.mark.parametrize(
    "power_pct,flow_pct,boron_ppm,rods_pct,label",
    [
        (50, 50, 1200, 0, "P50/F50/B1200"),
        (100, 100, 0, 0, "B0"),
        (1, 100, 1200, 0, "P1"),
    ],
)
def test_c6_apptest_prompt_dnbr_and_centerline_na(
    power_pct: int,
    flow_pct: int,
    boron_ppm: int,
    rods_pct: int,
    label: str,
) -> None:
    """Prompt/capped states must render DNBR + centerline N/A (never NORMAL)."""
    at = _open_pwr()
    if power_pct != 100:
        at.slider(key="power_pct").set_value(power_pct).run()
    if flow_pct != 100:
        at.slider(key="coolant_flow_pct").set_value(flow_pct).run()
    if boron_ppm != 1200:
        at.slider(key="pwr_boron_ppm").set_value(boron_ppm).run()
    if rods_pct != 0:
        at.slider(key="rod_insertion_pct").set_value(rods_pct).run()
    assert not at.exception, f"{label} raised"
    txt = _page_text(at)
    assert "Traceback" not in txt
    assert "Prompt-supercritical" in txt, f"{label} must be prompt-supercritical"
    dnbr_html = _card_block(at.markdown, "DNBR")
    cl_html = _card_block(at.markdown, "Fuel centerline")
    assert dnbr_html, f"{label}: DNBR card missing"
    assert "N/A" in dnbr_html and "NORMAL" not in dnbr_html, f"{label}: DNBR={dnbr_html[:120]}"
    assert cl_html, f"{label}: centerline card missing"
    assert "N/A" in cl_html and "NORMAL" not in cl_html, f"{label}: centerline={cl_html[:120]}"


def test_c6_apptest_mixed_rods_100pct() -> None:
    """Rendered AppTest: Rods=100% at P=100% renders mixed banner and centerline N/A."""
    at = _open_pwr()
    at.slider(key="rod_insertion_pct").set_value(100).run()
    assert not at.exception
    txt = _page_text(at)
    assert "Traceback" not in txt
    cl_html = _card_block(at.markdown, "Fuel centerline")
    assert cl_html, "Fuel centerline card missing from rendered page"
    assert "N/A" in cl_html
    assert "NORMAL" not in cl_html


def test_c6_apptest_scram_dnbr_and_centerline_na() -> None:
    """Rendered AppTest: SCRAM renders DNBR N/A and centerline N/A (not 95.4 NORMAL)."""
    at = _open_pwr()
    at.button(key="btn_scenario_scram").click().run()
    assert not at.exception
    txt = _page_text(at)
    assert "Traceback" not in txt
    dnbr_html = _card_block(at.markdown, "DNBR")
    assert dnbr_html, "DNBR card missing on SCRAM"
    assert "N/A" in dnbr_html
    assert "NORMAL" not in dnbr_html
    assert "95." not in dnbr_html
    cl_html = _card_block(at.markdown, "Fuel centerline")
    assert cl_html, "Centerline card missing on SCRAM"
    assert "N/A" in cl_html
    assert "NORMAL" not in cl_html


def test_c6_apptest_boron_zero_rods_100_and_true_prompt() -> None:
    """Rendered AppTest: delayed-supercritical (< beta_eff) does NOT suppress ODE or say Prompt;
    true prompt-supercritical (>= beta_eff, e.g. B=0/Rods=0%) DOES label prompt and suppress ODE.
    """
    beta_pcm = float(cfg.BETA_TOTAL) * 1e5

    # Case A0: Explicit delayed-supercritical (+200 < rho < beta_eff):
    # B=1150, Rods=0% gives rho ≈ +484.6 pcm (< 650.2 pcm) — MUST NOT say Prompt or suppress ODE!
    at_del = _open_pwr()
    at_del.slider(key="pwr_boron_ppm").set_value(1150).run()
    assert not at_del.exception
    txt_del = _page_text(at_del)
    assert "Traceback" not in txt_del
    snap_del = ode_steady_snapshot(1.0, B_ppm=1150.0, rod_fraction=0.0, force_critical=False)
    assert 200.0 < snap_del.rho_net_pcm < beta_pcm
    assert "Prompt-supercritical" not in txt_del
    assert "300 s slider ODE suppressed" not in txt_del

    # Case A: B=0, Rods=100%
    at_100 = _open_pwr()
    at_100.slider(key="pwr_boron_ppm").set_value(0).run()
    at_100.slider(key="rod_insertion_pct").set_value(100).run()
    assert not at_100.exception
    txt_100 = _page_text(at_100)
    assert "Traceback" not in txt_100
    snap_100 = ode_steady_snapshot(1.0, B_ppm=0.0, rod_fraction=1.0, force_critical=False)
    if snap_100.rho_net_pcm < beta_pcm:
        assert "Prompt-supercritical" not in txt_100
        assert "300 s slider ODE suppressed" not in txt_100
    else:
        assert "Prompt-supercritical" in txt_100
        assert "300 s slider ODE suppressed" in txt_100

    # Case B: True prompt-supercritical (B=0, Rods=0%)
    at_prompt = _open_pwr()
    at_prompt.slider(key="pwr_boron_ppm").set_value(0).run()
    assert not at_prompt.exception
    txt_p = _page_text(at_prompt)
    assert "Traceback" not in txt_p
    assert "Prompt-supercritical" in txt_p
    assert "300 s slider ODE suppressed" in txt_p


def test_c6_apptest_msr_low_flow() -> None:
    """Rendered AppTest: MSR flow=1% and 0% render heat-rise envelope banner and N/A."""
    for flow_pct in (1, 0):
        at = make_app_test(default_timeout=300)
        at.session_state["app_view"] = REACTOR_MSR
        at.session_state["active_reactor"] = REACTOR_MSR
        at.run()
        assert not at.exception
        at.slider(key="msr_flow_pct").set_value(flow_pct).run()
        assert not at.exception
        txt = _page_text(at)
        assert "Traceback" not in txt
        assert "2803" not in txt
        hr_html = _card_block(at.markdown, "Core heat rise")
        assert hr_html, f"Core heat rise card missing at MSR flow={flow_pct}%"
        assert "N/A" in hr_html
        assert any("heat rise" in (getattr(w, "value", "") or "").lower() or "flow" in (getattr(w, "value", "") or "").lower() for w in at.warning)
