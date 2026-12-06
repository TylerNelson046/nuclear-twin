"""UI gate: Polaris section renders core diagnostics without exception.

Physics is untouched: the shared-engine equivalence is covered by
tests/helion/test_mode_profiles.py; this file asserts only the UI surface.
"""

from __future__ import annotations

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest


def _panel_script() -> None:  # runs inside the AppTest sandbox
    import ui.helion_sections as hs
    from sim_runner import nominal_single_pulse_params
    import streamlit as st

    st.session_state["polaris_snapshot"] = hs.compute_polaris_snapshot(
        nominal_single_pulse_params(),
    )
    hs.render_polaris_lackner_section()


def _run():
    at = AppTest.from_function(_panel_script)
    at.run(timeout=60)
    return at


def test_polaris_panel_renders_without_exception():
    at = _run()
    assert not at.exception, [str(e) for e in at.exception]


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


def test_headline_kpis_present():
    text = _all_text(_run())
    assert "Q eng" in text or "Q eng" in text.lower() or "q eng" in text.lower()
    assert "Ion Temp" in text
    assert "Lawson" in text


def test_contested_ratios_promoted():
    text = _all_text(_run())
    assert "Ion vs Electron Temp Ratio" in text or "Ion / Electron" in text
    assert "Heat Transfer / Fusion Power" in text or "Heat Transfer" in text


def test_ecap_partition_displayed():
    text = _all_text(_run())
    assert "Plasma" in text
    assert "Vacuum" in text or "Vacuum Field" in text
