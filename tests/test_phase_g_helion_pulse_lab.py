"""Phase G — Helion Pulse Lab (rendered AppTest + physics-identity probes).

Production path only. No pixel QA claims. Physics must stay bit-identical to
Phase E audited defaults at Faithful settings.
"""

from __future__ import annotations

import numpy as np
import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

import config as cfg
from sim_runner import cycle_budget_for, nominal_single_pulse_params
from ui.helion_net_energy_bar import build_net_energy_bar_data
from ui.helion_pulse_lab import (
    _ASSUMPTION_FAITHFUL,
    _ASSUMPTION_FAVORABLE,
    _build_lab_run,
    compute_gap_ceilings,
)
from ui.helion_sections import compute_polaris_snapshot
from sim_runner import dual_gain_for


# Phase E audited anchors (repair-e.md / user brief).
_FAITHFUL_Q_ENG = 0.032082
_SOURCES_PCT = 3.2080896535
_SINKS_PCT = 96.7919103465
_COMBINED_CEILING = 0.9297


def _all_text(at) -> str:
    chunks: list[str] = []
    for getter in (
        "markdown", "caption", "info", "warning", "header", "subheader",
        "metric", "button", "expander",
    ):
        for el in getattr(at, getter, []):
            for attr in ("value", "body", "label"):
                v = getattr(el, attr, None)
                if v:
                    chunks.append(str(v))
    return "\n".join(chunks)


def _helion_script() -> None:
    import ui.helion_panel as hp

    hp.render_helion_panel(include_sidebar=True)


# ---------------------------------------------------------------------------
# Pure physics / series identity (no Streamlit)
# ---------------------------------------------------------------------------

def test_g_faithful_defaults_bit_identical_to_phase_e() -> None:
    params = nominal_single_pulse_params()
    run = _build_lab_run(
        params,
        assumption=_ASSUMPTION_FAITHFUL,
        eta_recover=cfg.ETA_RECOVER_DEFAULT,
        ti_te=cfg.TI_TE_RATIO_FLOOR,
        eta_circuit=0.0,
    )
    budget = cycle_budget_for(run.result)
    data = build_net_energy_bar_data(
        budget, dual_gain_for(run.result), show_all_terms=True,
    )
    assert run.eta_circuit == 0.0
    assert budget.Q_eng == pytest.approx(_FAITHFUL_Q_ENG, abs=5e-7)
    assert run.Q_eng == pytest.approx(budget.Q_eng, rel=0, abs=0.0)
    assert run.Q_sci == pytest.approx(budget.Q_sci, rel=0, abs=0.0)
    src = sum(s.pct for s in data.sources)
    snk = sum(s.pct for s in data.sinks)
    assert src == pytest.approx(_SOURCES_PCT, abs=5e-10)
    assert snk == pytest.approx(_SINKS_PCT, abs=5e-10)
    assert data.e_cap_partition_pct == pytest.approx(100.0, abs=1e-9)
    # Cumulative series match ledger totals at end-of-pulse.
    assert float(run.E_fus_cum[-1]) == pytest.approx(budget.stages.E_fus_total, rel=0, abs=1e-9)
    assert float(run.E_recovered_cum[-1]) == pytest.approx(budget.E_recovered, rel=0, abs=1e-6)
    assert np.all(np.diff(run.E_fus_cum) >= -1e-9)
    assert np.all(np.diff(run.E_recovered_cum) >= -1e-9)


def test_g_gap_combined_ceiling_from_existing_method() -> None:
    params = nominal_single_pulse_params()
    faithful = compute_polaris_snapshot(params)
    ceilings = compute_gap_ceilings(faithful.result, params)
    assert ceilings.q_combined == pytest.approx(_COMBINED_CEILING, abs=5e-4)
    assert ceilings.q_combined < 1.0


def test_g_favorable_q_higher_than_faithful() -> None:
    params = nominal_single_pulse_params()
    faith = _build_lab_run(
        params, assumption=_ASSUMPTION_FAITHFUL,
        eta_recover=0.8, ti_te=2.7, eta_circuit=0.0,
    )
    fav = _build_lab_run(
        params, assumption=_ASSUMPTION_FAVORABLE,
        eta_recover=0.95, ti_te=10.0, eta_circuit=0.90,
    )
    assert fav.Q_eng > faith.Q_eng
    assert faith.eta_circuit == 0.0


def test_g_stage_order_on_trajectory() -> None:
    params = nominal_single_pulse_params()
    run = _build_lab_run(
        params, assumption=_ASSUMPTION_FAITHFUL,
        eta_recover=0.8, ti_te=2.7, eta_circuit=0.0,
    )
    order: list[str] = []
    for s in run.stages:
        if not order or order[-1] != s:
            order.append(s)
    assert order == [
        "formation", "compression", "burn", "expansion", "recovery",
    ]


# ---------------------------------------------------------------------------
# Rendered AppTest — production path
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def helion_lab_page():
    at = AppTest.from_function(_helion_script)
    at.run(timeout=300)
    return at


def test_g_lab_renders_without_exception(helion_lab_page) -> None:
    assert not helion_lab_page.exception, [str(e) for e in helion_lab_page.exception]
    text = _all_text(helion_lab_page)
    for phrase in (
        "Helion Pulse Lab",
        "Can the public numbers close the energy balance?",
        "Beyond Lackner",
        "One pulse energy ledger",
        "The Lackner argument — full text",
        "What would have to be true?",
    ):
        assert phrase in text, f"missing: {phrase}"


def test_g_defaults_rendered_faithful_q_eng(helion_lab_page) -> None:
    """Rendered Faithful ledger Q_eng matches Phase E audited value."""
    assert not helion_lab_page.exception
    q_vals = []
    for m in helion_lab_page.metric:
        label = str(m.label)
        if "Q eng (recovered" in label or "Q_eng (end of pulse)" in label:
            try:
                q_vals.append(float(str(m.value).split()[0]))
            except ValueError:
                pass
    assert q_vals, "expected Q_eng metrics on page"
    # At least one metric is the Faithful end-of-pulse / ledger value.
    assert any(abs(q - _FAITHFUL_Q_ENG) < 5e-7 for q in q_vals), q_vals


def test_g_player_step_advances_stage_and_scrub_changes_kpi() -> None:
    def _script() -> None:
        import streamlit as st
        import ui.helion_panel as hp

        hp.render_helion_panel(include_sidebar=True)

    at = AppTest.from_function(_script)
    at.run(timeout=300)
    assert not at.exception, [str(e) for e in at.exception]

    run = at.session_state["helion_lab_active_run"]
    n = len(run.t_us)
    assert n > 10

    # Start at 0 — formation.
    assert int(at.session_state["helion_lab_scrub_idx"]) == 0
    assert run.stages[0] == "formation"

    # Step forward several times through compression → burn.
    step_btn = next(b for b in at.button if "Step ▶" in str(b.label))
    seen_stages: list[str] = [run.stages[0]]
    for _ in range(min(40, n - 1)):
        step_btn.click()
        at.run(timeout=120)
        assert not at.exception
        idx = int(at.session_state["helion_lab_scrub_idx"])
        stage = run.stages[idx]
        if stage != seen_stages[-1]:
            seen_stages.append(stage)
        if "burn" in seen_stages and idx > 0:
            break
    assert "compression" in seen_stages or "burn" in seen_stages

    # Scrub to mid-burn: KPI T_i should differ from t=0.
    burn_idx = next(i for i, s in enumerate(run.stages) if s == "burn")
    mid = burn_idx + max(1, (n - burn_idx) // 4)
    mid = min(mid, n - 1)
    at.session_state["helion_lab_scrub_idx"] = mid
    at.run(timeout=120)
    assert not at.exception
    assert int(at.session_state["helion_lab_scrub_idx"]) == mid

    # Collect T_i metric at mid-burn.
    def _ti(at_page):
        for m in at_page.metric:
            if str(m.label) == "T_i":
                return float(str(m.value).split()[0])
        return None

    ti_mid = _ti(at)
    assert ti_mid is not None
    at.session_state["helion_lab_scrub_idx"] = 0
    at.run(timeout=120)
    ti0 = _ti(at)
    assert ti0 is not None
    assert ti_mid != ti0

    # End-of-pulse cumulatives equal ledger.
    at.session_state["helion_lab_scrub_idx"] = n - 1
    at.run(timeout=120)
    run = at.session_state["helion_lab_active_run"]
    budget = cycle_budget_for(run.result)
    assert float(run.E_fus_cum[-1]) == pytest.approx(budget.stages.E_fus_total, abs=1e-9)
    assert float(run.E_recovered_cum[-1]) == pytest.approx(budget.E_recovered, abs=1e-6)


def test_g_toggle_favorable_ghost_and_eta_circuit_pin() -> None:
    def _script() -> None:
        import streamlit as st
        import ui.helion_panel as hp

        st.session_state["helion_lever_eta_recover"] = 95
        st.session_state["helion_lever_eta_circuit"] = 90.0
        st.session_state["helion_lever_ti_te"] = 10.0
        hp.render_helion_panel(include_sidebar=True)

    at = AppTest.from_function(_script)
    at.run(timeout=300)
    assert not at.exception, [str(e) for e in at.exception]

    faith_run = at.session_state["helion_lab_active_run"]
    assert faith_run.assumption == _ASSUMPTION_FAITHFUL
    assert faith_run.eta_circuit == 0.0
    q_faith = float(faith_run.Q_eng)

    # Switch to Helion-favorable.
    radio = at.radio[0]
    radio.set_value(_ASSUMPTION_FAVORABLE)
    at.run(timeout=300)
    assert not at.exception, [str(e) for e in at.exception]

    fav_run = at.session_state["helion_lab_active_run"]
    assert fav_run.assumption == _ASSUMPTION_FAVORABLE
    assert float(fav_run.Q_eng) > q_faith
    assert "helion_lab_ghost" in at.session_state
    ghost = at.session_state["helion_lab_ghost"]
    assert abs(float(ghost.Q_eng) - q_faith) < 1e-12
    # Player reset on toggle.
    assert int(at.session_state["helion_lab_scrub_idx"]) == 0


def test_g_lever_change_resets_player_time() -> None:
    def _script() -> None:
        import streamlit as st
        import ui.helion_panel as hp
        from ui.helion_pulse_lab import _ASSUMPTION_FAVORABLE as _FAV

        # Seed once only — re-assigning on every rerun would clobber AppTest set_value.
        if "_g_lever_seeded" not in st.session_state:
            st.session_state["helion_lab_assumption"] = _FAV
            st.session_state["helion_lever_eta_recover"] = 80
            st.session_state["helion_lever_ti_te"] = 8.0
            st.session_state["helion_lever_eta_circuit"] = 0.0
            st.session_state["_g_lever_seeded"] = True
        hp.render_helion_panel(include_sidebar=True)

    at = AppTest.from_function(_script)
    at.run(timeout=300)
    assert not at.exception, [str(e) for e in at.exception]

    n = len(at.session_state["helion_lab_active_run"].t_us)
    at.session_state["helion_lab_scrub_idx"] = min(20, n - 1)
    at.run(timeout=120)
    assert int(at.session_state["helion_lab_scrub_idx"]) == min(20, n - 1)

    slider = next(
        s for s in at.sidebar.slider
        if "η_recover" in str(s.label) or "recover" in str(s.label).lower()
    )
    slider.set_value(95)
    at.run(timeout=300)
    assert not at.exception, [str(e) for e in at.exception]
    assert float(at.session_state["helion_lever_eta_recover"]) == pytest.approx(95)
    assert int(at.session_state["helion_lab_scrub_idx"]) == 0
    assert int(at.session_state["helion_lab_index"]) == 0


def test_g_beyond_lackner_combined_ceiling_matches_gap() -> None:
    def _script() -> None:
        import ui.helion_panel as hp

        hp.render_helion_panel(include_sidebar=True)

    at = AppTest.from_function(_script)
    at.run(timeout=300)
    assert not at.exception, [str(e) for e in at.exception]
    ceilings = at.session_state["helion_lab_gap_ceilings"]
    assert float(ceilings.q_combined) == pytest.approx(_COMBINED_CEILING, abs=5e-4)
    assert float(ceilings.q_combined) < 1.0
    body = _all_text(at)
    assert "0.9297" in body
    assert "below unity" in body.lower() or "stays below" in body.lower()


def test_g_no_frep_or_cadence_leakage(helion_lab_page) -> None:
    low = _all_text(helion_lab_page).lower()
    for phrase in (
        "recovery approach",
        "net power vs repetition rate",
        "repeat-this-pulse",
        "average power",
        "cadence",
    ):
        assert phrase not in low, f"forbidden leakage: {phrase!r}"
    # Sidebar may disclose that f_rep is omitted — forbid a live f_rep slider/view.
    assert "f_rep —" not in low
    assert "repetition rate [" not in low
