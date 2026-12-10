"""UI gate: Exploration recovery approach curve renders without exception."""

from __future__ import annotations

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest


def _panel_script() -> None:
    import streamlit as st

    import ui.helion_panel as hp
    from ui.helion_modes import EXPERIMENTAL
    from physics.helion.params import SinglePulseParams
    from ui.helion_recovery_sweep import sweep_recovery

    st.session_state["helion_profile"] = EXPERIMENTAL.key
    params = SinglePulseParams(n_points=80)
    st.session_state["helion_recovery_sweep_result"] = sweep_recovery(params, n_points=20)
    st.session_state["helion_recovery_sweep_params"] = (
        params.fill_density,
        params.magnet_strength,
        params.pulse_speed,
        params.pulse_offset,
        params.compression_hold,
    )
    hp._render_recovery_approach_curve(params)


def _run():
    at = AppTest.from_function(_panel_script)
    at.run(timeout=120)
    return at


def _all_text(at) -> str:
    chunks = []
    for getter in ("markdown", "caption", "metric", "subheader", "header"):
        try:
            for el in getattr(at, getter):
                for attr in ("value", "body", "label"):
                    chunks.append(str(getattr(el, attr, "")))
        except Exception:
            pass
    return " ".join(chunks)


def test_recovery_panel_renders_without_exception():
    at = _run()
    assert not at.exception, [str(e) for e in at.exception]


def test_recovery_approach_heading_present():
    text = _all_text(_run())
    low = text.lower()
    assert "recovery" in low
