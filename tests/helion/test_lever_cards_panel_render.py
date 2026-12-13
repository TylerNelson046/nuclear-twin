"""UI gate: Exploration lever charts render without exception."""

from __future__ import annotations

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest


def _panel_script() -> None:
    import streamlit as st

    import ui.helion_panel as hp
    from ui.helion_modes import EXPERIMENTAL
    from physics.helion.params import SinglePulseParams

    st.session_state["helion_profile"] = EXPERIMENTAL.key
    hp._init_session_state()
    st.session_state["helion_lever_eta_recover"] = 0.92
    st.session_state["helion_lever_ti_te"] = 5.0
    params = SinglePulseParams(n_points=60)
    hp._render_exploration_lever_charts(params)


def _run():
    at = AppTest.from_function(_panel_script)
    at.run(timeout=240)
    return at


def _all_text(at) -> str:
    chunks = []
    for getter in ("markdown", "caption", "metric", "subheader", "header", "warning", "info"):
        try:
            for el in getattr(at, getter):
                for attr in ("value", "body", "label"):
                    chunks.append(str(getattr(el, attr, "")))
        except Exception:
            pass
    return " ".join(chunks)


def test_panel_renders_without_exception():
    at = _run()
    assert not at.exception, [str(e) for e in at.exception]


def test_lever_contribution_metrics_present():
    text = _all_text(_run())
    low = text.lower()
    assert "q eng" in low or "δq" in low or "delta" in low or "Δq" in text.lower() or "ΔQ" in text
    assert "Recovery Efficiency" in text or "recovery" in low


def test_radiation_loss_present():
    text = _all_text(_run())
    low = text.lower()
    assert "radiation loss" in low or "electron temp" in low


def test_comparison_strip_three_columns_target_below_one():
    from ui.helion_modes import POLARIS, EXPERIMENTAL, effective_constants
    from physics.helion.params import SinglePulseParams
    from sim_runner import run_mode_a
    import ui.helion_lever_cards as lc

    base = SinglePulseParams(n_points=60)
    baseline = effective_constants(POLARIS)

    def traj(ratio):
        return run_mode_a(
            base, profile=EXPERIMENTAL, constant_overrides=baseline,
            lever_overrides={"ti_te_ratio": ratio},
        )

    f = traj(lc.TI_TE_RATIO_FLOOR)
    cur = traj(5.0)
    ceil = traj(lc.TI_TE_RATIO_CEILING)
    strip = lc.kpi_strip(f, cur, ceil, baseline, eta_recover=0.92, ti_te_current=5.0)

    assert strip.target.q_eng < lc.TARGET_Q_ENG, "target column must stay below Q_eng = 1"
    assert strip.target.q_eng >= strip.exploration.q_eng >= strip.faithful.q_eng


def test_sensitivity_ranks_l1_as_largest_mover():
    from ui.helion_modes import POLARIS, EXPERIMENTAL, effective_constants
    from physics.helion.params import SinglePulseParams
    from sim_runner import run_mode_a
    import ui.helion_lever_cards as lc

    base = SinglePulseParams(n_points=60)
    baseline = effective_constants(POLARIS)

    def traj(ratio):
        return run_mode_a(
            base, profile=EXPERIMENTAL, constant_overrides=baseline,
            lever_overrides={"ti_te_ratio": ratio},
        )

    f = traj(lc.TI_TE_RATIO_FLOOR)
    ceil = traj(lc.TI_TE_RATIO_CEILING)
    sens = lc.lever_sensitivities(f, ceil, baseline)
    plasma = [s for s in sens if s.lever_id in {"L1", "L2", "L3", "L4"}]
    assert plasma[0].lever_id == "L1", "L1 (recovery) must dominate among L1–L4"
    assert any(s.lever_id == lc.ETA_CIRCUIT_LEVER_ID for s in sens)
