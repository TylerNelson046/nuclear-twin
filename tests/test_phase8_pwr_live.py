"""Phase 8 — Rendered AppTest & physics verification for PWR Live Plant sandbox.

Exercises real production UI paths via Streamlit AppTest (not helper-only tests):
- HFP hold & initial contract (Live Plant first; NO Snapshot sidebar/body/duplicate controls)
- Running clock at 1x/60x/3600x: ONLY scheduled fragment ticks advance time; control edits,
  SCRAM, +10s, and Pause preserve exact simulated times
- Solver chunk invariance & physical-state validation without silent clamping:
  leak 24h (+1h vs +1m), near-zero recovery, pump trip, SCRAM, load 0%
- Load 100->90% in Manual and AUTO + AUTO saturation at 110% with rods out + anti-windup
- Faults (pump trip, leak, SCRAM) disengage AUTO and log it
- Rod and boron disturbances + Why-it-moved baseline (held within continuous action;
  resets on rod 15%->+1h->rod 25%, later load command, and dilute/hold/dilute)
- SCRAM through decay heat & xenon (no double-count worth)
- Pump trip/restart + persistent out-of-envelope banner
- Primary leak below 85% surrogate knee & recovery + SCRAM-during-leak recovery
- Sustained dilution out-of-envelope banner & prompt-supercritical threshold rho >= beta_eff
- Restore, family switch away/back preserves & pauses Live Plant
- Snapshot & homepage regression when Snapshot & Scenarios is selected
- Solver-failure, non-finite, and negative-state freeze guard + Restore recovery
- Benchmarks (+10s, +1m, +1h < 500 ms) and history downsampling preserving event markers
"""

from __future__ import annotations

import time
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("streamlit.testing.v1")

import config as cfg
from conftest import make_app_test
from models.pwr.rods import rod_worth_dk_k
from solvers import pwr_live as lp
from ui.app_sections import PWR_VIEW_LIVE, PWR_VIEW_SNAPSHOT
from ui.pwr_live import LIVE_STATE_KEY
from ui.reactor_selector import REACTOR_MSR, REACTOR_PWR
from ui.transient import build_pwr_reactivity_ledger_items


def _open_pwr_live():
    """Open PWR directly via production app.py route; Live Plant is the first view."""
    at = make_app_test(default_timeout=240)
    at.session_state["app_view"] = REACTOR_PWR
    at.session_state["active_reactor"] = REACTOR_PWR
    at.session_state["scenario_cache"] = {}
    at.run()
    assert not at.exception, f"Unexpected exception: {at.exception}"
    return at


def _all_text(at) -> str:
    parts = [
        *(getattr(m, "value", "") or "" for m in at.markdown),
        *(getattr(w, "value", "") or "" for w in at.warning),
        *(getattr(i, "value", "") or "" for i in at.info),
        *(getattr(e, "value", "") or "" for e in at.error),
        *(getattr(s, "value", "") or "" for s in at.success),
        *(getattr(c, "value", "") or "" for c in at.caption),
    ]
    return "\n".join(parts)


def _live_tab_kpi_html(at) -> str:
    """Return the markdown HTML containing the 6-column Live Plant KPI grid."""
    for m in at.markdown:
        val = getattr(m, "value", "") or ""
        if "kl-grid-6" in val and "Total Thermal Power" in val:
            return val
    return ""


def _card_in_grid(grid_html: str, label_substr: str) -> str:
    chunks = grid_html.split('<div class="kl-card ')
    for ch in chunks[1:]:
        if label_substr in ch:
            return '<div class="kl-card ' + ch
    return ""


def _widget_keys(elements) -> set[str]:
    return {getattr(el, "key", None) for el in elements}


def _assert_clean_render(at) -> None:
    """Verify no exception and no raw unrendered HTML tags leaked into plain text widgets."""
    assert not at.exception, f"AppTest exception: {at.exception}"
    for el in (*at.warning, *at.error, *at.info, *at.caption):
        val = getattr(el, "value", "") or ""
        assert "<div" not in val and "<span" not in val, f"Raw HTML leaked: {val[:120]}"


# ── 1. Initial HFP, 6 KPIs only, NO Snapshot sidebar/body/duplicate controls ─


def test_p8_initial_hfp_layout_no_snapshot_duplicates_and_hold() -> None:
    at = _open_pwr_live()
    _assert_clean_render(at)

    # Live Plant is the default first PWR view; Snapshot & Scenarios is the second option.
    view_radio = at.radio(key="pwr_view_mode")
    assert view_radio.value == PWR_VIEW_LIVE
    assert list(view_radio.options) == ["Live Plant", "Snapshot & Scenarios"]

    # Fix #4: Live Plant MUST NOT render Snapshot sidebar sliders or Snapshot body controls.
    slider_keys = _widget_keys(at.slider)
    btn_keys = _widget_keys(at.button)
    for forbidden_slider in (
        "power_pct",
        "rod_insertion_pct",
        "pwr_boron_ppm",
        "coolant_flow_pct",
        "pwr_eta_thermal",
    ):
        assert forbidden_slider not in slider_keys, f"Snapshot slider leaked on Live: {forbidden_slider}"
    for forbidden_btn in ("pwr_reset_defaults", "btn_scenario_scram", "btn_scenario_lofa"):
        assert forbidden_btn not in btn_keys, f"Snapshot button leaked on Live: {forbidden_btn}"

    txt = _all_text(at)
    assert "Operating snapshot" not in txt
    assert "Safety scenarios" not in txt
    assert "no automatic protection system" in txt.lower()
    assert at.button(key="pwr_live_btn_scram") is not None

    state = at.session_state[LIVE_STATE_KEY]
    assert state.running is False
    assert state.t_s == pytest.approx(0.0)
    assert state.boron_ppm == pytest.approx(1200.0)
    assert state.rod_actual_pct == pytest.approx(0.0)
    assert state.rod_auto is False
    assert state.load_actual_pct == pytest.approx(100.0)
    assert state.flow_frac == pytest.approx(1.0)
    assert state.inventory_frac == pytest.approx(1.0)
    r0 = lp.current_readouts(state)
    assert abs(r0["rho_net_pcm"]) < 0.1
    assert r0["total_pct"] == pytest.approx(100.0, abs=0.05)

    # Exactly 6 KPI cards in Live Plant; no DNBR, MWe, centerline, score, objectives.
    grid = _live_tab_kpi_html(at)
    assert grid, "Live Plant 6-KPI grid missing"
    cards = grid.split('<div class="kl-card ')[1:]
    assert len(cards) == 6
    for expected in (
        "Total Thermal Power",
        "Net Reactivity",
        "Fuel Temperature",
        "Coolant Temperature",
        "Coolant Flow",
        "Primary Inventory",
    ):
        assert expected in grid
    for forbidden in ("DNBR", "MWe", "centerline", "Score", "Objective"):
        assert forbidden.lower() not in grid.lower()

    # Hold steady at HFP across +10s, +1m, +1h
    for btn_key, expected_t in (
        ("pwr_live_step_10s", 10.0),
        ("pwr_live_step_1m", 70.0),
        ("pwr_live_step_1h", 3670.0),
    ):
        at.button(key=btn_key).click().run()
        _assert_clean_render(at)
        st_now = at.session_state[LIVE_STATE_KEY]
        assert st_now.t_s == pytest.approx(expected_t, abs=1e-6)
        r = lp.current_readouts(st_now)
        assert r["total_pct"] == pytest.approx(100.0, abs=0.1)
        assert abs(r["rho_net_pcm"]) < 0.5


# ── 2. Running clock at 3600x: ONLY scheduled ticks advance time (Fix #1) ────


def test_p8_running_clock_3600x_exact_times_for_controls_scram_step_and_pause() -> None:
    at = _open_pwr_live()

    # Set speed to 3600x and click Play -> Play itself must NOT advance a tick
    at.selectbox(key="pwr_live_speed").set_value(3600).run()
    at.button(key="pwr_live_btn_play_pause").click().run()
    _assert_clean_render(at)
    assert at.session_state[LIVE_STATE_KEY].running is True
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(0.0, abs=1e-9)

    # Scheduled fragment tick (no widget interaction) advances exactly +3600 s
    at.run()
    _assert_clean_render(at)
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(3600.0, abs=1e-9)

    # Control change while running at 3600x MUST NOT advance a tick
    at.slider(key="pwr_live_load_cmd").set_value(90.0).run()
    _assert_clean_render(at)
    assert at.session_state[LIVE_STATE_KEY].load_cmd_pct == pytest.approx(90.0)
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(3600.0, abs=1e-9)

    # Manual SCRAM while running at 3600x MUST NOT advance a tick
    at.button(key="pwr_live_btn_scram").click().run()
    _assert_clean_render(at)
    assert at.session_state[LIVE_STATE_KEY].scrammed is True
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(3600.0, abs=1e-9)

    # +10s Step while running at 3600x adds EXACTLY +10 s (never 3610 s)
    at.button(key="pwr_live_step_10s").click().run()
    _assert_clean_render(at)
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(3610.0, abs=1e-9)

    # Pause while running at 3600x stops at EXACT displayed time (3610.0 s)
    at.button(key="pwr_live_btn_play_pause").click().run()
    _assert_clean_render(at)
    assert at.session_state[LIVE_STATE_KEY].running is False
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(3610.0, abs=1e-9)
    assert "01:00:10" in _all_text(at)

    # Subsequent reruns while paused hold exact time
    at.run()
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(3610.0, abs=1e-9)


# ── 3. Load 100->90% in Manual and AUTO + AUTO saturation at 110% ────────────


def test_p8_load_100_to_90_manual_and_auto() -> None:
    at = _open_pwr_live()
    at.slider(key="pwr_live_load_cmd").set_value(90.0).run()
    at.button(key="pwr_live_step_1m").click().run()
    st_mid = at.session_state[LIVE_STATE_KEY]
    assert st_mid.load_actual_pct == pytest.approx(95.0, abs=0.2)

    at.button(key="pwr_live_step_1h").click().run()
    _assert_clean_render(at)
    st_man = at.session_state[LIVE_STATE_KEY]
    r_man = lp.current_readouts(st_man)
    assert st_man.load_actual_pct == pytest.approx(90.0, abs=0.1)
    assert st_man.rod_actual_pct == pytest.approx(0.0, abs=1e-6)
    assert 90.0 < r_man["total_pct"] < 98.5
    assert abs(r_man["rho_net_pcm"]) < 5.0

    # AUTO mode: PI moves visible commanded rods to hold fission power at 90%
    at.button(key="pwr_live_btn_restore").click().run()
    at.toggle(key="pwr_live_rod_auto").set_value(True).run()
    at.slider(key="pwr_live_load_cmd").set_value(90.0).run()
    for _ in range(4):
        at.button(key="pwr_live_step_1m").click().run()
    _assert_clean_render(at)
    st_auto = at.session_state[LIVE_STATE_KEY]
    r_auto = lp.current_readouts(st_auto)
    assert st_auto.rod_auto is True
    assert st_auto.rod_auto_saturated is False
    assert st_auto.rod_cmd_pct > 2.0
    assert st_auto.rod_actual_pct > 2.0
    assert r_auto["fission_pct"] == pytest.approx(90.0, abs=1.5)
    assert r_auto["comps_pcm"]["external"] == pytest.approx(
        rod_worth_dk_k(st_auto.rod_actual_pct / 100.0) * 1e5, abs=0.05
    )


def test_p8_auto_saturation_at_110_with_rods_out() -> None:
    at = _open_pwr_live()
    at.toggle(key="pwr_live_rod_auto").set_value(True).run()
    at.slider(key="pwr_live_load_cmd").set_value(110.0).run()
    for _ in range(4):
        at.button(key="pwr_live_step_1m").click().run()
    _assert_clean_render(at)

    st_sat = at.session_state[LIVE_STATE_KEY]
    r_sat = lp.current_readouts(st_sat)
    assert st_sat.load_actual_pct == pytest.approx(110.0, abs=0.1)
    assert st_sat.rod_cmd_pct == pytest.approx(0.0, abs=0.05)
    assert st_sat.rod_actual_pct == pytest.approx(0.0, abs=0.05)
    assert st_sat.rod_auto_saturated is True
    assert r_sat["fission_pct"] < 109.0
    assert "SATURATED" in _all_text(at)

    # Anti-windup: returning load to 90% engages rods promptly
    at.slider(key="pwr_live_load_cmd").set_value(90.0).run()
    for _ in range(5):
        at.button(key="pwr_live_step_1m").click().run()
    st_rec = at.session_state[LIVE_STATE_KEY]
    assert st_rec.rod_auto_saturated is False
    assert st_rec.rod_actual_pct > 2.0
    assert lp.current_readouts(st_rec)["fission_pct"] == pytest.approx(90.0, abs=2.0)


# ── 4. Fault disengages AUTO (pump trip, leak, SCRAM) ────────────────────────


@pytest.mark.parametrize(
    "fault_btn_key,expected_reason",
    [
        ("pwr_live_btn_pumps", "pump trip"),
        ("pwr_live_btn_leak", "primary leak"),
        ("pwr_live_btn_scram", "scram"),
    ],
)
def test_p8_fault_disengages_auto_and_logs(fault_btn_key: str, expected_reason: str) -> None:
    at = _open_pwr_live()
    at.toggle(key="pwr_live_rod_auto").set_value(True).run()
    assert at.session_state[LIVE_STATE_KEY].rod_auto is True

    at.button(key=fault_btn_key).click().run()
    _assert_clean_render(at)

    st_now = at.session_state[LIVE_STATE_KEY]
    assert st_now.rod_auto is False
    assert at.toggle(key="pwr_live_rod_auto").value is False
    assert any(
        "auto disengaged" in ev.detail.lower() and expected_reason in ev.detail.lower()
        for ev in st_now.events
    )


# ── 5. Rod & boron disturbances + Why-it-moved baseline semantics (Fix #3) ──


def test_p8_why_it_moved_continuous_hold_and_later_same_control_reset() -> None:
    at = _open_pwr_live()
    st0 = at.session_state[LIVE_STATE_KEY]
    base_hfp = dict(st0.why_baseline_pcm)

    # Continuous rod drag 0 -> 15% then 15 -> 20% at t=0 / +10s holds baseline at t=0
    at.slider(key="pwr_live_rod_cmd").set_value(15.0).run()
    at.button(key="pwr_live_step_10s").click().run()
    at.slider(key="pwr_live_rod_cmd").set_value(20.0).run()
    st_drag = at.session_state[LIVE_STATE_KEY]
    assert st_drag.why_action_key == "rods"
    assert st_drag.why_baseline_t_s == pytest.approx(0.0)
    assert st_drag.why_baseline_pcm["external"] == pytest.approx(base_hfp["external"], abs=1e-6)

    # Reconciling full ledger sums to Net rho within < 1 pcm
    comps = lp.current_comps_pcm(st_drag)
    _lbls, _keys, vals = build_pwr_reactivity_ledger_items(comps)
    assert abs(sum(vals) - comps["total"]) < 1.0

    # Fix #3a: rod 15% -> +1h -> rod 25% (later distinct command on same rod control) RESETS baseline
    at.button(key="pwr_live_btn_restore").click().run()
    at.slider(key="pwr_live_rod_cmd").set_value(15.0).run()
    at.button(key="pwr_live_step_1h").click().run()
    assert at.session_state[LIVE_STATE_KEY].why_baseline_t_s == pytest.approx(0.0)
    at.slider(key="pwr_live_rod_cmd").set_value(25.0).run()
    st_r2 = at.session_state[LIVE_STATE_KEY]
    assert st_r2.why_baseline_t_s == pytest.approx(3600.0)
    assert st_r2.why_baseline_pcm["external"] == pytest.approx(
        rod_worth_dk_k(0.15) * 1e5, abs=0.5
    )

    # Fix #3b: load 90% -> +1h -> load 80% (later distinct load command) RESETS baseline
    at.button(key="pwr_live_btn_restore").click().run()
    at.slider(key="pwr_live_load_cmd").set_value(90.0).run()
    at.button(key="pwr_live_step_1h").click().run()
    assert at.session_state[LIVE_STATE_KEY].why_baseline_t_s == pytest.approx(0.0)
    at.slider(key="pwr_live_load_cmd").set_value(80.0).run()
    assert at.session_state[LIVE_STATE_KEY].why_baseline_t_s == pytest.approx(3600.0)

    # Fix #3c: dilute -> +1m (held) -> hold (preserved while settling) -> +1m -> dilute (RESETS)
    at.button(key="pwr_live_btn_restore").click().run()
    at.radio(key="pwr_live_boron_mode").set_value("dilute").run()
    at.button(key="pwr_live_step_1m").click().run()
    at.button(key="pwr_live_step_1m").click().run()
    assert at.session_state[LIVE_STATE_KEY].why_baseline_t_s == pytest.approx(0.0)
    assert at.session_state[LIVE_STATE_KEY].boron_ppm == pytest.approx(1180.0, abs=0.2)

    at.radio(key="pwr_live_boron_mode").set_value("hold").run()
    at.button(key="pwr_live_step_1m").click().run()
    assert at.session_state[LIVE_STATE_KEY].why_baseline_t_s == pytest.approx(0.0)

    at.radio(key="pwr_live_boron_mode").set_value("dilute").run()
    st_d2 = at.session_state[LIVE_STATE_KEY]
    assert st_d2.why_baseline_t_s == pytest.approx(180.0)
    at.button(key="pwr_live_step_1m").click().run()
    assert lp.why_it_moved_deltas_pcm(at.session_state[LIVE_STATE_KEY])["boron"] == pytest.approx(
        +100.0, abs=2.0
    )


# ── 6. SCRAM through decay heat & xenon (no double-count worth) ──────────────


def test_p8_scram_decay_heat_and_xenon() -> None:
    at = _open_pwr_live()
    at.button(key="pwr_live_btn_scram").click().run()
    at.button(key="pwr_live_step_10s").click().run()
    _assert_clean_render(at)

    st10 = at.session_state[LIVE_STATE_KEY]
    r10 = lp.current_readouts(st10)
    assert st10.scrammed is True
    assert st10.rod_actual_pct == pytest.approx(100.0, abs=0.01)
    assert r10["comps_pcm"]["external"] == pytest.approx(-cfg.ROD_WORTH_TOTAL_PCM, abs=1.0)
    assert r10["fission_pct"] < 5.0
    assert 4.0 < r10["decay_pct"] < 5.5

    grid = _live_tab_kpi_html(at)
    rho_card = _card_in_grid(grid, "Net Reactivity")
    assert "SHUTDOWN" in rho_card and "NORMAL" not in rho_card

    assert at.slider(key="pwr_live_rod_cmd").disabled is True
    assert at.toggle(key="pwr_live_rod_auto").disabled is True
    assert at.radio(key="pwr_live_boron_mode").disabled is True
    assert at.button(key="pwr_live_btn_pumps").disabled is False
    assert at.button(key="pwr_live_btn_leak").disabled is False
    assert at.toggle(key="pwr_live_si").disabled is False

    at.button(key="pwr_live_step_1h").click().run()
    _assert_clean_render(at)
    st1h = at.session_state[LIVE_STATE_KEY]
    r1h = lp.current_readouts(st1h)
    assert 0.9 < r1h["decay_pct"] < 1.4
    assert r1h["fission_pct"] < 0.01
    assert lp.why_it_moved_deltas_pcm(st1h)["xenon"] < -400.0


# ── 7. Pump trip & restart + persistent out-of-envelope banner ───────────────


def test_p8_pump_trip_restart_and_out_of_envelope_banner() -> None:
    at = _open_pwr_live()
    at.button(key="pwr_live_btn_pumps").click().run()
    at.button(key="pwr_live_step_1m").click().run()
    _assert_clean_render(at)

    st_trip = at.session_state[LIVE_STATE_KEY]
    r_trip = lp.current_readouts(st_trip)
    assert st_trip.pumps_on is False
    assert r_trip["flow_pct"] == pytest.approx(5.2, abs=0.5)
    assert r_trip["fission_pct"] < 20.0
    assert r_trip["out_of_envelope"] is True
    assert r_trip["T_cool_C"] >= cfg.SAT_TEMP_PRIMARY_C

    warn_txt = " ".join(getattr(w, "value", "") or "" for w in at.warning).lower()
    assert "saturation" in warn_txt and "extrapolation" in warn_txt

    grid = _live_tab_kpi_html(at)
    assert "NORMAL" not in _card_in_grid(grid, "Coolant Flow")
    cool_card = _card_in_grid(grid, "Coolant Temperature")
    assert "TRIP" in cool_card and "NORMAL" not in cool_card

    at.button(key="pwr_live_btn_pumps").click().run()
    at.button(key="pwr_live_step_1m").click().run()
    _assert_clean_render(at)
    r_rec = lp.current_readouts(at.session_state[LIVE_STATE_KEY])
    assert r_rec["flow_pct"] > 99.0
    assert r_rec["out_of_envelope"] is False
    assert r_rec["T_cool_C"] < cfg.SAT_TEMP_PRIMARY_C
    warn_after = " ".join(getattr(w, "value", "") or "" for w in at.warning).lower()
    assert "out of single-phase envelope" not in warn_after


# ── 8. Leak below 85% & recovery + SCRAM-during-leak recovery ────────────────


def test_p8_leak_below_85_and_scram_during_leak_recovery() -> None:
    at = _open_pwr_live()
    at.button(key="pwr_live_btn_leak").click().run()
    at.button(key="pwr_live_step_1h").click().run()
    at.button(key="pwr_live_step_1h").click().run()
    _assert_clean_render(at)

    st_lk = at.session_state[LIVE_STATE_KEY]
    r_lk = lp.current_readouts(st_lk)
    assert r_lk["inventory_pct"] == pytest.approx(80.0, abs=0.2)
    assert r_lk["low_inventory"] is True
    assert r_lk["inventory_eps"] == pytest.approx(0.25 + 0.75 * (0.80 / 0.85), abs=1e-3)
    grid = _live_tab_kpi_html(at)
    inv_card = _card_in_grid(grid, "Primary Inventory")
    assert "WARNING" in inv_card and "NORMAL" not in inv_card
    assert "surrogate" in _all_text(at).lower() and "85%" in _all_text(at)

    # SCRAM during active leak -> recovery controls remain live
    at.button(key="pwr_live_btn_scram").click().run()
    at.button(key="pwr_live_btn_leak").click().run()
    at.toggle(key="pwr_live_si").set_value(True).run()
    at.button(key="pwr_live_step_1h").click().run()
    _assert_clean_render(at)

    st_rec = at.session_state[LIVE_STATE_KEY]
    r_rec = lp.current_readouts(st_rec)
    assert st_rec.scrammed is True
    assert st_rec.leak_active is False
    assert r_rec["inventory_pct"] == pytest.approx(100.0, abs=0.1)
    assert r_rec["inventory_eps"] == pytest.approx(1.0, abs=1e-6)
    assert r_rec["low_inventory"] is False


# ── 9. Sustained dilution out-of-envelope banner + prompt >= beta_eff rule ───


def test_p8_sustained_dilution_out_of_envelope_and_prompt_threshold() -> None:
    at = _open_pwr_live()
    at.radio(key="pwr_live_boron_mode").set_value("dilute").run()
    at.button(key="pwr_live_step_1h").click().run()
    _assert_clean_render(at)

    st_dil = at.session_state[LIVE_STATE_KEY]
    r_dil = lp.current_readouts(st_dil)
    assert st_dil.boron_ppm == pytest.approx(600.0, abs=0.5)
    assert r_dil["total_pct"] > 150.0
    assert r_dil["out_of_envelope"] is True
    warn_txt = " ".join(getattr(w, "value", "") or "" for w in at.warning).lower()
    assert "saturation" in warn_txt and "extrapolation" in warn_txt
    assert st_dil.scrammed is False

    # Prompt-supercritical alarm fires ONLY at rho >= beta_eff
    st_chk = lp.create_initial_live_state()
    lp._update_alarm_crossings(
        st_chk, t_s=1.0, flow_frac=1.0, inventory_frac=1.0, T_cool_C=320.0, rho_net_pcm=600.0
    )
    assert st_chk.alarm_prompt_supercritical is False
    lp._update_alarm_crossings(
        st_chk,
        t_s=2.0,
        flow_frac=1.0,
        inventory_frac=1.0,
        T_cool_C=320.0,
        rho_net_pcm=cfg.BETA_TOTAL * 1e5 + 1.0,
    )
    assert st_chk.alarm_prompt_supercritical is True


# ── 10. Speeds 1x/60x, Restore, and family switch away/back ──────────────────


def test_p8_speeds_1x_60x_restore_and_family_switch() -> None:
    at = _open_pwr_live()

    # 1x scheduled tick advances +1 s
    at.selectbox(key="pwr_live_speed").set_value(1).run()
    at.button(key="pwr_live_btn_play_pause").click().run()
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(0.0, abs=1e-9)
    at.run()
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(1.0, abs=1e-9)

    # Speed change to 60x does not advance; next scheduled tick advances +60 s
    at.selectbox(key="pwr_live_speed").set_value(60).run()
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(1.0, abs=1e-9)
    at.run()
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(61.0, abs=1e-9)

    # Family switch away while running preserves state AND pauses playback
    t_before_switch = at.session_state[LIVE_STATE_KEY].t_s
    at.session_state["active_reactor"] = REACTOR_MSR
    at.session_state["app_view"] = REACTOR_MSR
    at.run()
    _assert_clean_render(at)
    assert at.session_state[LIVE_STATE_KEY].running is False
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(t_before_switch, abs=1e-9)

    # Switch back to PWR -> preserved and stays paused
    at.session_state["active_reactor"] = REACTOR_PWR
    at.session_state["app_view"] = REACTOR_PWR
    at.run()
    _assert_clean_render(at)
    assert at.session_state[LIVE_STATE_KEY].running is False
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(t_before_switch, abs=1e-9)

    # Restore returns cleanly to paused HFP at t = 0
    at.button(key="pwr_live_btn_restore").click().run()
    _assert_clean_render(at)
    st_res = at.session_state[LIVE_STATE_KEY]
    assert st_res.t_s == pytest.approx(0.0)
    assert st_res.running is False
    assert st_res.boron_ppm == pytest.approx(1200.0)
    assert st_res.rod_actual_pct == pytest.approx(0.0)


# ── 11. Chunk invariance: 24h leak (+1h vs +1m), near-zero, pump, SCRAM, load 0


def test_p8_chunk_invariance_leak_24h_plus_1h_vs_plus_1m() -> None:
    """Fix #2: 24h leak via 24x +1h matches 1440x +1m with zero negative I or Xe blowup."""
    s_1h = lp.create_initial_live_state()
    lp.start_leak(s_1h)
    for _ in range(24):
        assert lp.advance_live_plant(s_1h, 3600.0) is True
        assert s_1h.y[cfg.IDX_N] >= 0.0
        assert s_1h.y[cfg.IDX_I] >= 0.0
        assert s_1h.y[cfg.IDX_XE] >= 0.0

    s_1m = lp.create_initial_live_state()
    lp.start_leak(s_1m)
    for _ in range(24 * 60):
        assert lp.advance_live_plant(s_1m, 60.0) is True

    r_1h = lp.current_readouts(s_1h)
    r_1m = lp.current_readouts(s_1m)
    assert r_1h["comps_pcm"]["xenon"] == pytest.approx(r_1m["comps_pcm"]["xenon"], abs=5.0)
    assert r_1h["comps_pcm"]["xenon"] > -5000.0
    assert r_1h["fission_pct"] == pytest.approx(r_1m["fission_pct"], abs=0.1)
    assert r_1h["T_cool_C"] == pytest.approx(r_1m["T_cool_C"], abs=0.1)
    assert s_1h.y[cfg.IDX_I] == pytest.approx(s_1m.y[cfg.IDX_I], rel=1e-4)


def test_p8_chunk_invariance_near_zero_recovery_pump_scram_and_load_zero() -> None:
    """Fix #2: chunk invariance across near-zero recovery, pump trip, SCRAM, and load 0%."""
    # (a) Near-zero recovery: rods 50% for 2h -> withdraw to 0% -> 2h recovery (+1h vs +1m)
    def _near_zero_run(step_s: float) -> dict:
        s = lp.create_initial_live_state()
        lp.set_rod_command(s, 50.0)
        for _ in range(int(round(7200.0 / step_s))):
            assert lp.advance_live_plant(s, step_s) is True
        assert s.y[cfg.IDX_N] < 1e-6
        lp.set_rod_command(s, 0.0)
        for _ in range(int(round(7200.0 / step_s))):
            assert lp.advance_live_plant(s, step_s) is True
        return lp.current_readouts(s)

    nz_1h = _near_zero_run(3600.0)
    nz_1m = _near_zero_run(60.0)
    assert nz_1h["fission_pct"] == pytest.approx(nz_1m["fission_pct"], abs=0.5)
    assert nz_1h["T_cool_C"] == pytest.approx(nz_1m["T_cool_C"], abs=0.5)

    # (b) Pump trip: 60x +1m vs 1x +1h
    s_pt_1h = lp.create_initial_live_state()
    lp.set_pumps(s_pt_1h, False)
    assert lp.advance_live_plant(s_pt_1h, 3600.0) is True
    s_pt_1m = lp.create_initial_live_state()
    lp.set_pumps(s_pt_1m, False)
    for _ in range(60):
        assert lp.advance_live_plant(s_pt_1m, 60.0) is True
    assert lp.current_readouts(s_pt_1h)["fission_pct"] == pytest.approx(
        lp.current_readouts(s_pt_1m)["fission_pct"], abs=0.2
    )
    assert lp.current_readouts(s_pt_1h)["T_cool_C"] == pytest.approx(
        lp.current_readouts(s_pt_1m)["T_cool_C"], abs=0.2
    )

    # (c) SCRAM: 60x +1m vs 1x +1h
    s_sc_1h = lp.create_initial_live_state()
    lp.trigger_scram(s_sc_1h)
    assert lp.advance_live_plant(s_sc_1h, 3600.0) is True
    s_sc_1m = lp.create_initial_live_state()
    lp.trigger_scram(s_sc_1m)
    for _ in range(60):
        assert lp.advance_live_plant(s_sc_1m, 60.0) is True
    assert lp.current_readouts(s_sc_1h)["total_pct"] == pytest.approx(
        lp.current_readouts(s_sc_1m)["total_pct"], abs=0.05
    )
    assert lp.current_readouts(s_sc_1h)["comps_pcm"]["xenon"] == pytest.approx(
        lp.current_readouts(s_sc_1m)["comps_pcm"]["xenon"], abs=2.0
    )

    # (d) Load 0%: 60x +1m vs 1x +1h
    s_l0_1h = lp.create_initial_live_state()
    lp.set_load_command(s_l0_1h, 0.0)
    assert lp.advance_live_plant(s_l0_1h, 3600.0) is True
    s_l0_1m = lp.create_initial_live_state()
    lp.set_load_command(s_l0_1m, 0.0)
    for _ in range(60):
        assert lp.advance_live_plant(s_l0_1m, 60.0) is True
    assert lp.current_readouts(s_l0_1h)["fission_pct"] == pytest.approx(
        lp.current_readouts(s_l0_1m)["fission_pct"], abs=0.2
    )
    assert lp.current_readouts(s_l0_1h)["T_cool_C"] == pytest.approx(
        lp.current_readouts(s_l0_1m)["T_cool_C"], abs=0.2
    )


# ── 12. Solver failure, non-finite, and physical-state validation freeze ─────


def test_p8_solver_failure_nonfinite_and_unphysical_state_freeze(monkeypatch) -> None:
    at = _open_pwr_live()
    at.button(key="pwr_live_step_10s").click().run()
    st_valid = at.session_state[LIVE_STATE_KEY]
    t_valid = st_valid.t_s
    y_valid = st_valid.y.copy()

    def _boom(*_args, **_kwargs):
        return SimpleNamespace(
            success=False, message="forced test failure", t=np.array([t_valid]), y=y_valid[:, None]
        )

    monkeypatch.setattr(lp, "solve_ivp", _boom)
    at.button(key="pwr_live_step_10s").click().run()
    _assert_clean_render(at)

    st_frozen = at.session_state[LIVE_STATE_KEY]
    assert st_frozen.solver_failed is True
    assert st_frozen.running is False
    assert st_frozen.t_s == pytest.approx(t_valid)
    assert np.allclose(st_frozen.y, y_valid)
    err_txt = " ".join(getattr(e, "value", "") or "" for e in at.error).lower()
    assert "frozen" in err_txt and "restore" in err_txt

    # Restore recovers cleanly
    monkeypatch.undo()
    at.button(key="pwr_live_btn_restore").click().run()
    _assert_clean_render(at)
    assert at.session_state[LIVE_STATE_KEY].solver_failed is False
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(0.0)

    # Non-finite state with success=True freezes without silent clamping
    st_nan = lp.create_initial_live_state()
    y_before = st_nan.y.copy()
    bad_y = np.full((cfg.PWR_STATE_LEN, 2), np.nan)
    monkeypatch.setattr(
        lp,
        "solve_ivp",
        lambda *_a, **_k: SimpleNamespace(success=True, message="ok", t=np.array([0.0, 10.0]), y=bad_y),
    )
    assert lp.advance_live_plant(st_nan, 10.0) is False
    assert st_nan.solver_failed is True
    assert np.allclose(st_nan.y, y_before)

    # Unphysical negative iodine returned by solver freezes cleanly — NO silent clamping
    st_neg = lp.create_initial_live_state()
    y_before_neg = st_neg.y.copy()
    z_bad = np.column_stack([st_neg.y, st_neg.y])
    z_bad[cfg.IDX_N, :] = st_neg.log_n - lp._LOG_SHIFT
    z_bad[cfg.IDX_C, :] = (st_neg.log_C - lp._LOG_SHIFT)[:, None]
    z_bad[cfg.IDX_I, 1] = -1.0e12
    monkeypatch.setattr(
        lp,
        "solve_ivp",
        lambda *_a, **_k: SimpleNamespace(success=True, message="ok", t=np.array([0.0, 10.0]), y=z_bad),
    )
    assert lp.advance_live_plant(st_neg, 10.0) is False
    assert st_neg.solver_failed is True
    assert st_neg.t_s == pytest.approx(0.0)
    assert np.allclose(st_neg.y, y_before_neg)


# ── 13. Benchmarks (+10s, +1m, +1h < 500 ms) & history downsampling ──────────


def test_p8_performance_benchmarks_and_history_cap() -> None:
    state = lp.create_initial_live_state()
    lp.set_load_command(state, 90.0)
    lp.set_rod_auto(state, True)

    for dt in (10.0, 60.0, 3600.0):
        t0 = time.perf_counter()
        ok = lp.advance_live_plant(state, dt)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert ok is True
        assert elapsed_ms < 500.0, f"Advance +{dt}s took {elapsed_ms:.1f} ms (target < 500 ms)"

    lp.set_rod_auto(state, False)
    lp.set_rod_command(state, 10.0)
    for _ in range(40):
        assert lp.advance_live_plant(state, 10.0) is True
    assert len(state.history) <= cfg.LIVE_HISTORY_MAX_POINTS
    marker_labels = [ev.label for ev in state.events if ev.marker]
    assert any("Load 90%" in lbl for lbl in marker_labels)
    assert any("Rods 10%" in lbl for lbl in marker_labels)


# ── 14. Homepage & Snapshot unchanged when selected (Fix #4) ─────────────────


def test_p8_homepage_and_snapshot_unchanged_when_selected() -> None:
    at = make_app_test(default_timeout=240)
    at.run()
    _assert_clean_render(at)
    at.button(key=f"home_open_{REACTOR_PWR}").click().run()
    _assert_clean_render(at)

    # Opens into Live Plant with zero Snapshot controls
    assert at.radio(key="pwr_view_mode").value == PWR_VIEW_LIVE
    assert "power_pct" not in _widget_keys(at.slider)
    assert "btn_scenario_scram" not in _widget_keys(at.button)

    # Advance Live Plant +10s, then select Snapshot & Scenarios
    at.button(key="pwr_live_step_10s").click().run()
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(10.0)

    at.radio(key="pwr_view_mode").set_value(PWR_VIEW_SNAPSHOT).run()
    _assert_clean_render(at)

    # Snapshot sidebar & body render unchanged; Live Plant controls absent while in Snapshot
    assert "power_pct" in _widget_keys(at.slider)
    assert "pwr_boron_ppm" in _widget_keys(at.slider)
    assert "pwr_reset_defaults" in _widget_keys(at.button)
    assert "pwr_live_btn_scram" not in _widget_keys(at.button)

    at.button(key="btn_scenario_scram").click().run()
    _assert_clean_render(at)
    assert at.session_state["active_scenario_key"] == "scram"
    # Live Plant state preserved & un-scrammed!
    assert at.session_state[LIVE_STATE_KEY].scrammed is False
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(10.0)
