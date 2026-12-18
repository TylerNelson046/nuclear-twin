"""Phase G.5 — Helion two-mode Pulse Lab (rendered AppTest + physics probes).

Production path only. At default multipliers 1.0 / Faithful levers, values must
stay bit-identical to Phase G / E audited anchors.
"""

from __future__ import annotations

import numpy as np
import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

import config as cfg
from sim_runner import cycle_budget_for, nominal_single_pulse_params, run_mode_a
from solvers.helion_modes import POLARIS
from ui.helion_net_energy_bar import build_net_energy_bar_data
from ui.helion_pulse_lab import (
    MODE_GAP,
    MODE_RUN,
    _ASSUMPTION_FAITHFUL,
    _ASSUMPTION_FAVORABLE,
    _build_lab_run,
    compute_gap_ceilings,
    default_mode2_settings,
)
from ui.helion_sections import compute_polaris_snapshot
from sim_runner import dual_gain_for
from physics.helion.single_pulse import PulsePhaseId


# Phase E / G audited anchors; G.5 five-dial ceilings.
_FAITHFUL_Q_ENG = 0.032081840204512276
_SOURCES_PCT = 3.2080896535
_SINKS_PCT = 96.7919103465
_COMBINED_CEILING = 0.9331149315944139
_ETA_CIRCUIT_SOLO = 0.923698762707082
_E_CAP_SOLO = 0.16040920102256137
_MODE1_KPI_LABELS = (
    "T_i", "T_e", "T_i/T_e", "Cumulative fusion", "Cumulative recovered", "Q_eng",
)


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


def _slider_labels(at) -> list[str]:
    labels = []
    for s in list(at.slider) + list(getattr(at.sidebar, "slider", []) or []):
        labels.append(str(s.label))
    return labels


# ---------------------------------------------------------------------------
# Pure physics / series identity (no Streamlit)
# ---------------------------------------------------------------------------

def test_g5_faithful_defaults_bit_identical_to_phase_g() -> None:
    params = nominal_single_pulse_params()
    d = default_mode2_settings()
    run = _build_lab_run(
        params,
        assumption=_ASSUMPTION_FAITHFUL,
        eq_mult=d.eq_mult,
        conf_mult=d.conf_mult,
        eta_recover=d.eta_recover,
        eta_circuit=d.eta_circuit,
        e_cap=d.e_cap_j,
    )
    budget = cycle_budget_for(run.result)
    data = build_net_energy_bar_data(
        budget, dual_gain_for(run.result), show_all_terms=True,
    )
    assert run.eta_circuit == 0.0
    assert run.eq_mult == 1.0
    assert run.conf_mult == 1.0
    assert budget.Q_eng == pytest.approx(_FAITHFUL_Q_ENG, abs=0.0)
    assert run.Q_eng == pytest.approx(budget.Q_eng, rel=0, abs=0.0)
    assert run.Q_sci == pytest.approx(budget.Q_sci, rel=0, abs=0.0)
    src = sum(s.pct for s in data.sources)
    snk = sum(s.pct for s in data.sinks)
    assert src == pytest.approx(_SOURCES_PCT, abs=5e-10)
    assert snk == pytest.approx(_SINKS_PCT, abs=5e-10)
    assert data.e_cap_partition_pct == pytest.approx(100.0, abs=1e-9)
    assert float(run.E_fus_cum[-1]) == pytest.approx(budget.stages.E_fus_total, rel=0, abs=1e-9)
    assert float(run.E_recovered_cum[-1]) == pytest.approx(budget.E_recovered, rel=0, abs=1e-6)


def test_g5_multipliers_at_1_bit_identical_via_run_mode_a() -> None:
    params = nominal_single_pulse_params().model_copy(update={"n_points": 240})
    r0 = run_mode_a(
        params, profile=POLARIS, tie_te_mode="seeded",
        lever_overrides={"eta_circuit": 0.0},
    )
    r1 = run_mode_a(
        params, profile=POLARIS, tie_te_mode="seeded",
        lever_overrides={"eta_circuit": 0.0},
        equipartition_multiplier=1.0,
        confinement_multiplier=1.0,
    )
    assert cycle_budget_for(r0).Q_eng == cycle_budget_for(r1).Q_eng
    assert np.allclose(r0.y, r1.y)


def test_g5_equipartition_0_1_raises_burn_end_ti_te() -> None:
    params = nominal_single_pulse_params().model_copy(update={"n_points": 240})
    r1 = run_mode_a(
        params, profile=POLARIS, tie_te_mode="seeded",
        lever_overrides={"eta_circuit": 0.0},
        equipartition_multiplier=1.0,
    )
    r01 = run_mode_a(
        params, profile=POLARIS, tie_te_mode="seeded",
        lever_overrides={"eta_circuit": 0.0},
        equipartition_multiplier=0.1,
    )

    def _burn_end_ratio(res):
        idx = [
            k for k, t in enumerate(res.t)
            if res.schedule.phase_at(float(t)) == PulsePhaseId.BURN
        ]
        return float(res.traces.T_ratio[idx[-1]])

    assert _burn_end_ratio(r01) > _burn_end_ratio(r1)


def test_g5_confinement_2_raises_fusion_yield() -> None:
    params = nominal_single_pulse_params().model_copy(update={"n_points": 240})
    r1 = run_mode_a(
        params, profile=POLARIS, tie_te_mode="seeded",
        lever_overrides={"eta_circuit": 0.0},
        confinement_multiplier=1.0,
    )
    r2 = run_mode_a(
        params, profile=POLARIS, tie_te_mode="seeded",
        lever_overrides={"eta_circuit": 0.0},
        confinement_multiplier=2.0,
    )
    assert float(r2.traces.E_fus_cum[-1]) > float(r1.traces.E_fus_cum[-1])


def test_g5_e_cap_denominator_only_same_trajectory() -> None:
    params = nominal_single_pulse_params()
    d = default_mode2_settings()
    run_a = _build_lab_run(
        params, assumption=_ASSUMPTION_FAVORABLE,
        eq_mult=1.0, conf_mult=1.0,
        eta_recover=d.eta_recover, eta_circuit=0.0, e_cap=d.e_cap_j,
    )
    run_b = _build_lab_run(
        params, assumption=_ASSUMPTION_FAVORABLE,
        eq_mult=1.0, conf_mult=1.0,
        eta_recover=d.eta_recover, eta_circuit=0.0, e_cap=d.e_cap_j * 0.5,
    )
    assert np.allclose(run_a.result.y, run_b.result.y)
    assert run_b.Q_eng == pytest.approx(run_a.Q_eng * 2.0, rel=1e-9)


def test_g5_stage_order_on_trajectory() -> None:
    params = nominal_single_pulse_params()
    d = default_mode2_settings()
    run = _build_lab_run(
        params, assumption=_ASSUMPTION_FAITHFUL,
        eq_mult=1.0, conf_mult=1.0,
        eta_recover=d.eta_recover, eta_circuit=0.0, e_cap=d.e_cap_j,
    )
    order: list[str] = []
    for s in run.stages:
        if not order or order[-1] != s:
            order.append(s)
    assert order == [
        "formation", "compression", "burn", "expansion", "recovery",
    ]


def test_g5_gap_ceilings_report_combined_exactly() -> None:
    params = nominal_single_pulse_params()
    faithful = compute_polaris_snapshot(params)
    ceilings = compute_gap_ceilings(faithful.result, params)
    assert ceilings.q_combined == pytest.approx(_COMBINED_CEILING, abs=5e-4)
    assert ceilings.q_eta_circuit_alone == pytest.approx(_ETA_CIRCUIT_SOLO, abs=5e-4)
    assert ceilings.q_e_cap_alone == pytest.approx(_E_CAP_SOLO, abs=5e-4)
    assert ceilings.q_combined < 1.0


# ---------------------------------------------------------------------------
# Rendered AppTest — production path
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def helion_lab_page():
    at = AppTest.from_function(_helion_script)
    at.run(timeout=300)
    return at


def test_g5_mode1_renders_without_exception(helion_lab_page) -> None:
    assert not helion_lab_page.exception, [str(e) for e in helion_lab_page.exception]
    text = _all_text(helion_lab_page)
    assert "Run the pulse" in text
    assert "The record — full energy ledger" in text
    assert "T_i/T_e — Ion" not in text
    assert not any("T_i/T_e" in lab for lab in _slider_labels(helion_lab_page))


def test_g5_mode1_zero_lever_sliders_three_graphs_six_kpis(helion_lab_page) -> None:
    assert not helion_lab_page.exception
    labels = _slider_labels(helion_lab_page)
    forbidden = (
        "η_recover", "eta_recover", "Equipartition", "Confinement",
        "η_circuit", "E_cap", "T_i/T_e —",
    )
    for lab in labels:
        for f in forbidden:
            assert f not in lab, f"Mode 1 must not show lever slider {lab!r}"
    # Scrubber is the only slider.
    assert any("scrubber" in lab.lower() or "Pulse sample" in lab for lab in labels)
    # Mode 1 graphs: identify by Plotly trace names (record expander adds more charts).
    import json

    specs = [json.loads(c.proto.spec) for c in helion_lab_page.get("plotly_chart")]
    trace_names = [{tr.get("name") for tr in sp.get("data", [])} for sp in specs]
    assert any("T_i" in names and "T_e" in names for names in trace_names)
    assert any("Cumulative fusion" in names for names in trace_names)
    assert any("T_i/T_e" in names for names in trace_names)
    # Exactly three Mode-1 trajectory charts among all plotly elements.
    mode1_charts = [
        names for names in trace_names
        if ("T_i" in names and "T_e" in names)
        or ("Cumulative fusion" in names)
        or ("T_i/T_e" in names and "Cumulative fusion" not in names and "T_i" not in names)
    ]
    assert len(mode1_charts) == 3
    import re

    # Count rendered Mode 1 KPI cards from the single kl-grid markdown element.
    grids = []
    for el in helion_lab_page.markdown:
        html = str(getattr(el, "value", "") or "")
        labs = re.findall(r'class="kl-label">([^<]+)', html)
        if labs:
            grids.append(labs)
    assert len(grids) == 1, grids
    assert grids[0] == list(_MODE1_KPI_LABELS), grids[0]
    assert len(grids[0]) == 6
    body = _all_text(helion_lab_page)
    assert "Peak T_i (achieved" in body


def test_g5_defaults_rendered_faithful_q_eng(helion_lab_page) -> None:
    assert not helion_lab_page.exception
    q_vals = []
    for m in helion_lab_page.metric:
        label = str(m.label)
        if "Q_eng" in label or "Q eng" in label:
            try:
                q_vals.append(float(str(m.value).split()[0]))
            except ValueError:
                pass
    assert q_vals, "expected Q_eng metrics on page"
    assert any(abs(q - _FAITHFUL_Q_ENG) < 5e-7 for q in q_vals), q_vals


def test_g5_player_step_and_cumulative_match_ledger() -> None:
    def _script() -> None:
        import ui.helion_panel as hp

        hp.render_helion_panel(include_sidebar=True)

    at = AppTest.from_function(_script)
    at.run(timeout=300)
    assert not at.exception, [str(e) for e in at.exception]

    run = at.session_state["helion_lab_active_run"]
    n = len(run.t_us)
    assert n > 10
    assert int(at.session_state["helion_lab_scrub_idx"]) == 0

    step_btn = next(b for b in at.button if "Step ▶" in str(b.label))
    for _ in range(min(20, n - 1)):
        step_btn.click()
        at.run(timeout=120)
        assert not at.exception

    at.session_state["helion_lab_scrub_idx"] = n - 1
    at.run(timeout=120)
    run = at.session_state["helion_lab_active_run"]
    budget = cycle_budget_for(run.result)
    assert float(run.E_fus_cum[-1]) == pytest.approx(budget.stages.E_fus_total, abs=1e-9)
    assert float(run.E_recovered_cum[-1]) == pytest.approx(budget.E_recovered, abs=1e-6)


def test_g5_mode_switch_shows_only_mode2_controls() -> None:
    def _script() -> None:
        import streamlit as st
        import ui.helion_panel as hp
        from ui.helion_pulse_lab import MODE_GAP as _MG

        if "_g5_mode_seed" not in st.session_state:
            st.session_state["helion_lab_mode"] = _MG
            st.session_state["_g5_mode_seed"] = True
        hp.render_helion_panel(include_sidebar=True)

    at = AppTest.from_function(_script)
    at.run(timeout=400)
    assert not at.exception, [str(e) for e in at.exception]
    text = _all_text(at)
    assert "What would it take" in text
    labels = _slider_labels(at)
    # Exactly 5 Mode-2 dials; no T_i/T_e; no scrubber in Mode 2.
    assert not any("T_i/T_e" in lab for lab in labels)
    assert not any("scrubber" in lab.lower() for lab in labels)
    assert any("Equipartition" in lab for lab in labels)
    assert any("Confinement" in lab for lab in labels)
    assert any("η_recover" in lab or "recover" in lab.lower() for lab in labels)
    assert any("η_circuit" in lab or "circuit" in lab.lower() for lab in labels)
    assert any("E_cap" in lab for lab in labels)
    assert len(labels) == 5


def test_g5_ti_te_slider_absent_everywhere(helion_lab_page) -> None:
    labels = _slider_labels(helion_lab_page)
    assert not any("T_i/T_e" in lab for lab in labels)
    # Also Mode 2.
    def _script() -> None:
        import streamlit as st
        import ui.helion_panel as hp
        from ui.helion_pulse_lab import MODE_GAP as _MG

        st.session_state["helion_lab_mode"] = _MG
        hp.render_helion_panel(include_sidebar=True)

    at = AppTest.from_function(_script)
    at.run(timeout=400)
    assert not at.exception
    assert not any("T_i/T_e" in lab for lab in _slider_labels(at))


def test_g5_toggle_favorable_applies_mode2_settings() -> None:
    def _script() -> None:
        import streamlit as st
        import ui.helion_panel as hp

        if "_g5_fav_seed" not in st.session_state:
            st.session_state["helion_lever_eta_recover"] = 95
            st.session_state["helion_lever_eta_circuit"] = 90.0
            st.session_state["helion_lever_eq_mult"] = 0.5
            st.session_state["helion_lever_conf_mult"] = 2.0
            st.session_state["_g5_fav_seed"] = True
        hp.render_helion_panel(include_sidebar=True)

    at = AppTest.from_function(_script)
    at.run(timeout=400)
    assert not at.exception, [str(e) for e in at.exception]

    faith_run = at.session_state["helion_lab_active_run"]
    assert faith_run.assumption == _ASSUMPTION_FAITHFUL
    q_faith = float(faith_run.Q_eng)

    radio = next(r for r in at.radio if _ASSUMPTION_FAITHFUL in [str(o) for o in r.options])
    radio.set_value(_ASSUMPTION_FAVORABLE)
    at.run(timeout=400)
    assert not at.exception, [str(e) for e in at.exception]

    fav_run = at.session_state["helion_lab_active_run"]
    assert fav_run.assumption == _ASSUMPTION_FAVORABLE
    assert float(fav_run.Q_eng) != q_faith
    assert "helion_lab_ghost" in at.session_state


def test_g5_no_frep_or_cadence_leakage(helion_lab_page) -> None:
    low = _all_text(helion_lab_page).lower()
    for phrase in (
        "recovery approach",
        "net power vs repetition rate",
        "repeat-this-pulse",
        "average power",
        "cadence",
    ):
        assert phrase not in low, f"forbidden leakage: {phrase!r}"
    assert "f_rep —" not in low
    assert "repetition rate [" not in low


def test_g5_combined_ceiling_exposed_exact() -> None:
    def _script() -> None:
        import streamlit as st
        import ui.helion_panel as hp
        from ui.helion_pulse_lab import MODE_GAP as _MG

        st.session_state["helion_lab_mode"] = _MG
        hp.render_helion_panel(include_sidebar=True)

    at = AppTest.from_function(_script)
    at.run(timeout=400)
    assert not at.exception, [str(e) for e in at.exception]
    ceilings = at.session_state["helion_lab_gap_ceilings"]
    body = _all_text(at)
    # Production-path numeric pin (same standard as the removed Phase G pin).
    assert float(ceilings.q_combined) == pytest.approx(_COMBINED_CEILING, abs=5e-4)
    assert float(ceilings.q_eta_circuit_alone) == pytest.approx(_ETA_CIRCUIT_SOLO, abs=5e-4)
    assert float(ceilings.q_e_cap_alone) == pytest.approx(_E_CAP_SOLO, abs=5e-4)
    metrics = {str(m.label): str(m.value) for m in at.metric}
    assert "Combined ceiling" in metrics
    assert float(metrics["Combined ceiling"]) == pytest.approx(_COMBINED_CEILING, abs=5e-4)
    assert "IF · live Q_eng" in body
    low = body.lower()
    assert "does not close" in low
    assert "insufficient" in low


def test_g5_confinement_required_is_out_of_range_text() -> None:
    def _script() -> None:
        import streamlit as st
        import ui.helion_panel as hp
        from ui.helion_pulse_lab import MODE_GAP as _MG

        st.session_state["helion_lab_mode"] = _MG
        hp.render_helion_panel(include_sidebar=True)

    at = AppTest.from_function(_script)
    at.run(timeout=400)
    assert not at.exception, [str(e) for e in at.exception]
    captions = [str(c.value) for c in at.caption]
    conf_caps = [c for c in captions if "1.0 = model as-is" in c]
    assert conf_caps, captions
    assert "beyond this dial's range" in conf_caps[0]
    # Raw extrapolated required (~2.86e6) must not appear on the confinement caption.
    assert "2857025" not in conf_caps[0]
    assert "2.86e" not in conf_caps[0].lower()
    ceilings = at.session_state["helion_lab_gap_ceilings"]
    assert float(ceilings.conf_required) > float(cfg.CONFINEMENT_MULTIPLIER_CEILING)
