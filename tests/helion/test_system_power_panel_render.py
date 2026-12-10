"""UI gate: system power panel renders without exception."""

from __future__ import annotations

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest


def _panel_script() -> None:
    import streamlit as st

    import ui.helion_panel as hp
    from ui.helion_modes import EXPERIMENTAL
    from physics.helion.params import SinglePulseParams
    from ui.helion_system_power import compute_system_power, default_system_overhead

    st.session_state["helion_profile"] = EXPERIMENTAL.key
    hp._init_session_state()
    params = SinglePulseParams(n_points=60)
    overhead = default_system_overhead()
    st.session_state["helion_sys_overhead_magnet_mw"] = overhead.magnet_recharge_MW
    st.session_state["helion_sys_overhead_controls_mw"] = overhead.controls_MW
    st.session_state["helion_sys_overhead_grid_mw"] = overhead.grid_interface_MW
    result = compute_system_power(params, overhead)
    st.session_state["helion_system_power_result"] = result
    st.session_state["helion_system_power_params"] = (
        params.fill_density,
        params.magnet_strength,
        params.pulse_speed,
        params.pulse_offset,
        params.compression_hold,
        overhead.total_MW,
        (),
    )
    hp._render_system_power(params, EXPERIMENTAL)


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


def test_system_power_panel_renders_without_exception():
    at = _run()
    assert not at.exception, [str(e) for e in at.exception]


def test_system_power_heading_present():
    text = _all_text(_run()).lower()
    assert "system power" in text
