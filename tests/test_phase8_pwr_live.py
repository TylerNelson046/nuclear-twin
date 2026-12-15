"""Phase 8 — Rendered AppTest & physics verification for PWR Live Plant sandbox.

Exercises real production UI paths via Streamlit AppTest (not helper-only tests):
- HFP hold & initial contract (6 KPIs only, no DNBR/MWe/centerline/score/presets)
- Load 100->90% in Manual and AUTO
- AUTO saturation at 110% with rods out + anti-windup
- Faults (pump trip, leak, SCRAM) disengage AUTO and log it
- Rod and boron disturbances + self-stabilization
- SCRAM through decay heat and xenon (no double-count worth)
- Pump trip/restart (5% nat circ tau=10s, restart tau=5s) + out-of-envelope banner
- Primary leak below 85% surrogate knee & recovery + SCRAM-during-leak recovery
- Sustained dilution out-of-envelope banner & prompt-supercritical threshold rho >= beta_eff
- Held "Why it moved" baseline across continuous controls + reconciling full ledger
- Every speed (1x, 60x, 3600x), every step (+10s, +1m, +1h), Pause, Restore
- Family switch away/back preserves and pauses Live Plant state
- Snapshot & homepage regression
- Solver-failure & non-finite freeze banner + Restore recovery
- Benchmarks (+10s, +1m, +1h < 500 ms) and history downsampling preserving event markers
"""

from __future__ import annotations

import re
import time
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("streamlit.testing.v1")

import config as cfg
from conftest import make_app_test
from models.pwr.rods import rod_worth_dk_k
from solvers import pwr_live as lp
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


def _assert_clean_render(at) -> None:
    """Verify no exception and no raw unrendered HTML tags leaked into plain text widgets."""
    assert not at.exception, f"AppTest exception: {at.exception}"
    for el in (*at.warning, *at.error, *at.info, *at.caption):
        val = getattr(el, "value", "") or ""
        assert "<div" not in val and "<span" not in val, f"Raw HTML leaked: {val[:120]}"


# ── 1. Initial HFP state, 6 KPIs only, first PWR view, HFP hold ──────────────


def test_p8_initial_hfp_layout_six_kpis_and_hold() -> None:
    at = _open_pwr_live()
    _assert_clean_render(at)

    # Live Plant is the first PWR tab; Snapshot & Scenarios is beside it.
    assert len(at.tabs) >= 2
    assert at.tabs[0].label == "Live Plant"
    assert at.tabs[1].label == "Snapshot & Scenarios"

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

    # Plain no-RPS statement & Manual SCRAM visible
    txt = _all_text(at)
    assert "no automatic protection system" in txt.lower()
    assert at.button(key="pwr_live_btn_scram") is not None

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


# ── 2. Load 100->90% in Manual and AUTO + AUTO saturation at 110% ────────────


def test_p8_load_100_to_90_manual_and_auto() -> None:
    # Manual mode: load drops to 90%, moderator feedback settles power below 100%
    at = _open_pwr_live()
    at.slider(key="pwr_live_load_cmd").set_value(90.0).run()
    at.button(key="pwr_live_step_1m").click().run()
    st_mid = at.session_state[LIVE_STATE_KEY]
    # 5%/min ramp -> at 60 s actual load is 95%, not instantaneous 90%
    assert st_mid.load_actual_pct == pytest.approx(95.0, abs=0.2)

    at.button(key="pwr_live_step_1h").click().run()
    _assert_clean_render(at)
    st_man = at.session_state[LIVE_STATE_KEY]
    r_man = lp.current_readouts(st_man)
    assert st_man.load_actual_pct == pytest.approx(90.0, abs=0.1)
    assert st_man.rod_actual_pct == pytest.approx(0.0, abs=1e-6)
    assert 90.0 < r_man["total_pct"] < 98.5  # moderator feedback pulls power down, not guaranteed 90%
    assert abs(r_man["rho_net_pcm"]) < 5.0

    # AUTO mode: PI moves visible commanded rods to hold fission power at 90%
    at.button(key="pwr_live_btn_restore").click().run()
    at.toggle(key="pwr_live_rod_auto").set_value(True).run()
    at.slider(key="pwr_live_load_cmd").set_value(90.0).run()
    at.button(key="pwr_live_step_1m").click().run()
    at.button(key="pwr_live_step_1m").click().run()
    at.button(key="pwr_live_step_1m").click().run()
    at.button(key="pwr_live_step_1m").click().run()
    _assert_clean_render(at)
    st_auto = at.session_state[LIVE_STATE_KEY]
    r_auto = lp.current_readouts(st_auto)
    assert st_auto.rod_auto is True
    assert st_auto.rod_auto_saturated is False
    assert st_auto.rod_cmd_pct > 2.0
    assert st_auto.rod_actual_pct > 2.0
    assert r_auto["fission_pct"] == pytest.approx(90.0, abs=1.5)
    # No invisible reactivity: external worth matches visible actual rod S-curve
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
    assert r_sat["fission_pct"] < 109.0  # Doppler prevents reaching 110% at B=1200 with rods out
    assert "SATURATED" in _all_text(at)

    # Anti-windup check: commanding load back down to 90% engages rods promptly
    at.slider(key="pwr_live_load_cmd").set_value(90.0).run()
    for _ in range(5):
        at.button(key="pwr_live_step_1m").click().run()
    st_rec = at.session_state[LIVE_STATE_KEY]
    assert st_rec.rod_auto_saturated is False
    assert st_rec.rod_actual_pct > 2.0
    assert lp.current_readouts(st_rec)["fission_pct"] == pytest.approx(90.0, abs=2.0)


# ── 3. Fault disengages AUTO (pump trip, leak, SCRAM) ────────────────────────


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


# ── 4. Rod & boron disturbances + held "Why it moved" baseline + ledger ──────


def test_p8_rod_boron_disturbances_and_held_why_baseline() -> None:
    at = _open_pwr_live()
    st0 = at.session_state[LIVE_STATE_KEY]
    base_hfp = dict(st0.why_baseline_pcm)

    # First rod drag 0 -> 15% starts "rods" action and snapshots baseline at t=0
    at.slider(key="pwr_live_rod_cmd").set_value(15.0).run()
    at.button(key="pwr_live_step_10s").click().run()
    st1 = at.session_state[LIVE_STATE_KEY]
    assert st1.why_action_key == "rods"
    assert st1.why_baseline_t_s == pytest.approx(0.0)
    assert st1.rod_actual_pct == pytest.approx(15.0, abs=0.1)

    # Continued rod drag 15 -> 25% MUST NOT reset the held baseline
    at.slider(key="pwr_live_rod_cmd").set_value(25.0).run()
    at.button(key="pwr_live_step_1m").click().run()
    _assert_clean_render(at)
    st2 = at.session_state[LIVE_STATE_KEY]
    assert st2.why_action_key == "rods"
    assert st2.why_baseline_t_s == pytest.approx(0.0)
    assert st2.why_baseline_pcm["external"] == pytest.approx(base_hfp["external"], abs=1e-6)
    deltas = lp.why_it_moved_deltas_pcm(st2)
    assert deltas["external"] < -500.0  # rods inserted negative worth
    assert deltas["doppler"] > 100.0    # fuel cooled -> positive Doppler self-stabilizing
    assert deltas["moderator"] > 50.0   # coolant cooled -> positive moderator self-stabilizing

    # Full reconciling ledger sums to Net rho within < 1 pcm
    comps = lp.current_comps_pcm(st2)
    _lbls, _keys, vals = build_pwr_reactivity_ledger_items(comps)
    assert abs(sum(vals) - comps["total"]) < 1.0

    # Next distinct deliberate action: Boron Add -> resets baseline at current time (70 s)
    at.radio(key="pwr_live_boron_mode").set_value("add").run()
    st3 = at.session_state[LIVE_STATE_KEY]
    assert st3.why_action_key == "boron_add"
    assert st3.why_baseline_t_s == pytest.approx(70.0)

    # Advancing while Add is active keeps baseline held at t=70 s
    at.button(key="pwr_live_step_1m").click().run()
    at.button(key="pwr_live_step_1m").click().run()
    st4 = at.session_state[LIVE_STATE_KEY]
    assert st4.why_baseline_t_s == pytest.approx(70.0)
    assert st4.boron_ppm == pytest.approx(1220.0, abs=0.2)
    assert lp.why_it_moved_deltas_pcm(st4)["boron"] == pytest.approx(-200.0, abs=2.0)

    # Switching back to Hold preserves the Add baseline so settling remains visible
    at.radio(key="pwr_live_boron_mode").set_value("hold").run()
    assert at.session_state[LIVE_STATE_KEY].why_baseline_t_s == pytest.approx(70.0)


# ── 5. SCRAM through decay heat & xenon (no double-count worth) ──────────────


def test_p8_scram_decay_heat_and_xenon() -> None:
    at = _open_pwr_live()
    at.button(key="pwr_live_btn_scram").click().run()
    at.button(key="pwr_live_step_10s").click().run()
    _assert_clean_render(at)

    st10 = at.session_state[LIVE_STATE_KEY]
    r10 = lp.current_readouts(st10)
    assert st10.scrammed is True
    assert st10.rod_actual_pct == pytest.approx(100.0, abs=0.01)
    # Exactly -10,000 pcm S-curve full bank worth — NO extra shutdown-worth double count
    assert r10["comps_pcm"]["external"] == pytest.approx(-cfg.ROD_WORTH_TOTAL_PCM, abs=1.0)
    assert r10["fission_pct"] < 5.0
    assert 4.0 < r10["decay_pct"] < 5.5  # ~4.70% at 10 s

    # Net reactivity KPI must be SHUTDOWN, never NORMAL
    grid = _live_tab_kpi_html(at)
    rho_card = _card_in_grid(grid, "Net Reactivity")
    assert "SHUTDOWN" in rho_card and "NORMAL" not in rho_card

    # Reactivity controls latched; recovery & time controls stay live
    assert at.slider(key="pwr_live_rod_cmd").disabled is True
    assert at.toggle(key="pwr_live_rod_auto").disabled is True
    assert at.radio(key="pwr_live_boron_mode").disabled is True
    assert at.button(key="pwr_live_btn_pumps").disabled is False
    assert at.button(key="pwr_live_btn_leak").disabled is False
    assert at.toggle(key="pwr_live_si").disabled is False

    # Advance +1h -> decay heat decays toward ~1.14%, xenon poison builds strongly negative
    at.button(key="pwr_live_step_1h").click().run()
    _assert_clean_render(at)
    st1h = at.session_state[LIVE_STATE_KEY]
    r1h = lp.current_readouts(st1h)
    assert 0.9 < r1h["decay_pct"] < 1.4
    assert r1h["fission_pct"] < 0.01
    assert lp.why_it_moved_deltas_pcm(st1h)["xenon"] < -400.0


# ── 6. Pump trip & restart + persistent out-of-envelope banner ───────────────


def test_p8_pump_trip_restart_and_out_of_envelope_banner() -> None:
    at = _open_pwr_live()
    at.button(key="pwr_live_btn_pumps").click().run()
    at.button(key="pwr_live_step_1m").click().run()
    _assert_clean_render(at)

    st_trip = at.session_state[LIVE_STATE_KEY]
    r_trip = lp.current_readouts(st_trip)
    assert st_trip.pumps_on is False
    assert r_trip["flow_pct"] == pytest.approx(5.2, abs=0.5)
    assert r_trip["fission_pct"] < 20.0  # feedback/void cuts fission sharply
    assert r_trip["out_of_envelope"] is True
    assert r_trip["T_cool_C"] >= cfg.SAT_TEMP_PRIMARY_C

    # Persistent out-of-envelope banner rendered in st.warning
    warn_txt = " ".join(getattr(w, "value", "") or "" for w in at.warning).lower()
    assert "saturation" in warn_txt and "extrapolation" in warn_txt

    # Flow & Coolant cards must NOT render NORMAL during pump trip at saturation
    grid = _live_tab_kpi_html(at)
    flow_card = _card_in_grid(grid, "Coolant Flow")
    cool_card = _card_in_grid(grid, "Coolant Temperature")
    assert "NORMAL" not in flow_card
    assert "TRIP" in cool_card and "NORMAL" not in cool_card

    # Restart pumps -> flow recovers (tau=5 s), coolant cools below T_sat, banner clears
    at.button(key="pwr_live_btn_pumps").click().run()
    at.button(key="pwr_live_step_1m").click().run()
    _assert_clean_render(at)
    r_rec = lp.current_readouts(at.session_state[LIVE_STATE_KEY])
    assert r_rec["flow_pct"] > 99.0
    assert r_rec["out_of_envelope"] is False
    assert r_rec["T_cool_C"] < cfg.SAT_TEMP_PRIMARY_C
    warn_after = " ".join(getattr(w, "value", "") or "" for w in at.warning).lower()
    assert "out of single-phase envelope" not in warn_after


# ── 7. Leak below 85% & recovery + SCRAM-during-leak recovery ────────────────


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

    # SCRAM during active leak -> recovery controls MUST stay live!
    at.button(key="pwr_live_btn_scram").click().run()
    at.button(key="pwr_live_btn_leak").click().run()  # Isolate Leak while SCRAMMED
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


# ── 8. Sustained dilution out-of-envelope banner + prompt >= beta_eff rule ───


def test_p8_sustained_dilution_out_of_envelope_and_prompt_threshold() -> None:
    at = _open_pwr_live()
    at.radio(key="pwr_live_boron_mode").set_value("dilute").run()
    # Stepping +1h while diluting drops boron by 600 ppm (10 ppm/min) without clamping or auto-trip
    at.button(key="pwr_live_step_1h").click().run()
    _assert_clean_render(at)

    st_dil = at.session_state[LIVE_STATE_KEY]
    r_dil = lp.current_readouts(st_dil)
    assert st_dil.boron_ppm == pytest.approx(600.0, abs=0.5)
    assert r_dil["total_pct"] > 150.0
    assert r_dil["out_of_envelope"] is True
    warn_txt = " ".join(getattr(w, "value", "") or "" for w in at.warning).lower()
    assert "saturation" in warn_txt and "extrapolation" in warn_txt
    # No automatic trip happened
    assert st_dil.scrammed is False

    # Prompt-supercritical alarm MUST fire ONLY at rho >= beta_eff (650.2 pcm), not below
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


# ── 9. Every speed (1x/60x/3600x), Play/Pause, Restore, Family Switch ────────


def test_p8_speeds_play_pause_restore_and_family_switch() -> None:
    at = _open_pwr_live()

    # 1x Play ticks +1 s
    at.selectbox(key="pwr_live_speed").set_value(1).run()
    at.button(key="pwr_live_btn_play_pause").click().run()
    _assert_clean_render(at)
    assert at.session_state[LIVE_STATE_KEY].running is True
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(1.0, abs=1e-6)

    # 60x ticks +60 s on next rerun
    at.selectbox(key="pwr_live_speed").set_value(60).run()
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(61.0, abs=1e-6)

    # 3600x ticks +3600 s on next rerun
    at.selectbox(key="pwr_live_speed").set_value(3600).run()
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(3661.0, abs=1e-6)

    # Pause freezes playback time across reruns
    at.button(key="pwr_live_btn_play_pause").click().run()
    assert at.session_state[LIVE_STATE_KEY].running is False
    t_paused = at.session_state[LIVE_STATE_KEY].t_s
    at.run()
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(t_paused, abs=1e-6)

    # Resume running, then switch family away -> preserves state AND pauses playback
    at.button(key="pwr_live_btn_play_pause").click().run()
    assert at.session_state[LIVE_STATE_KEY].running is True
    t_before_switch = at.session_state[LIVE_STATE_KEY].t_s
    at.session_state["active_reactor"] = REACTOR_MSR
    at.session_state["app_view"] = REACTOR_MSR
    at.run()
    _assert_clean_render(at)
    assert at.session_state[LIVE_STATE_KEY].running is False
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(t_before_switch, abs=1e-6)

    # Switch back to PWR -> preserved and stays paused
    at.session_state["active_reactor"] = REACTOR_PWR
    at.session_state["app_view"] = REACTOR_PWR
    at.run()
    _assert_clean_render(at)
    assert at.session_state[LIVE_STATE_KEY].running is False
    assert at.session_state[LIVE_STATE_KEY].t_s == pytest.approx(t_before_switch, abs=1e-6)

    # Restore returns cleanly to paused HFP at t = 0
    at.button(key="pwr_live_btn_restore").click().run()
    _assert_clean_render(at)
    st_res = at.session_state[LIVE_STATE_KEY]
    assert st_res.t_s == pytest.approx(0.0)
    assert st_res.running is False
    assert st_res.boron_ppm == pytest.approx(1200.0)
    assert st_res.rod_actual_pct == pytest.approx(0.0)


# ── 10. Solver-failure freeze banner + non-finite guard + Restore ────────────


def test_p8_solver_failure_freezes_last_valid_state_with_banner(monkeypatch) -> None:
    at = _open_pwr_live()
    at.button(key="pwr_live_step_10s").click().run()
    st_valid = at.session_state[LIVE_STATE_KEY]
    t_valid = st_valid.t_s
    y_valid = st_valid.y.copy()

    def _boom(*_args, **_kwargs):
        return SimpleNamespace(success=False, message="forced test failure", t=np.array([t_valid]), y=y_valid[:, None])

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

    # Non-finite state returned with success=True also freezes cleanly without clamping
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
    assert st_nan.t_s == pytest.approx(0.0)
    assert np.allclose(st_nan.y, y_before)


# ── 11. Benchmarks (+10s, +1m, +1h < 500 ms) & history downsampling ──────────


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

    # Repeated advances cap history cleanly without losing event markers
    lp.set_rod_auto(state, False)
    lp.set_rod_command(state, 10.0)
    for _ in range(40):
        assert lp.advance_live_plant(state, 10.0) is True
    assert len(state.history) <= cfg.LIVE_HISTORY_MAX_POINTS
    marker_labels = [ev.label for ev in state.events if ev.marker]
    assert any("Load 90%" in lbl for lbl in marker_labels)
    assert any("Rods 10%" in lbl for lbl in marker_labels)


# ── 12. Snapshot & Homepage regression alongside Live Plant ──────────────────


def test_p8_homepage_and_snapshot_coexist_with_live_plant() -> None:
    # Homepage renders cleanly and opens PWR -> Live Plant first view
    at = make_app_test(default_timeout=240)
    at.run()
    _assert_clean_render(at)
    at.button(key=f"home_open_{REACTOR_PWR}").click().run()
    _assert_clean_render(at)
    assert at.tabs[0].label == "Live Plant"
    assert at.tabs[1].label == "Snapshot & Scenarios"

    # Snapshot controls & scenarios still work untouched
    at.button(key="btn_scenario_scram").click().run()
    _assert_clean_render(at)
    assert at.session_state["active_scenario_key"] == "scram"
    # Live Plant state remains independent & un-scrammed!
    assert at.session_state[LIVE_STATE_KEY].scrammed is False
