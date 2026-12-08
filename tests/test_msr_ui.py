# tests/test_msr_ui.py — MSR UI smoke tests. Renders the app end-to-end via
# Streamlit AppTest and asserts no exception. No physics here — guards the UI wiring.
# Phase 6.1: lifetime deep charts / LF day views excised → years-of-operation summary.

import pytest

pytest.importorskip("streamlit.testing.v1")
from streamlit.testing.v1 import AppTest  # noqa: E402

import config as c  # noqa: E402
from conftest import make_app_test  # noqa: E402


def _run(**session) -> AppTest:
    at = make_app_test(default_timeout=240)
    at.session_state["app_view"] = "MSR"
    at.session_state["active_reactor"] = "MSR"
    for k, v in session.items():
        at.session_state[k] = v
    at.run()
    return at


def test_msr_transient_renders():
    """MSR transient view renders without exception; title present."""
    at = _run(msr_active_tab="transient")
    assert not at.exception
    assert any(t.value == "Molten Salt Reactor" for t in at.title)


def test_msr_years_of_operation_enriched_renders():
    at = _run(msr_active_tab="lifetime", msr_fuel_cycle=c.MSR_FUEL_CYCLE_ENRICHED_U)
    assert not at.exception
    body = " ".join(m.value for m in at.markdown)
    assert "Years of operation" in body


def test_msr_years_of_operation_thorium_renders():
    """Thorium years-of-operation summary (breeding metric) renders without exception."""
    at = _run(msr_active_tab="lifetime", msr_fuel_cycle=c.MSR_FUEL_CYCLE_THORIUM)
    assert not at.exception


def test_msr_offgas_toggle_off_renders():
    """Transient with off-gas stripping disabled (PWR-like Xe) still renders."""
    at = _run(msr_active_tab="transient", msr_offgas=False)
    assert not at.exception


def test_msr_compare_cycles_renders():
    """Compare-both fuel cycle mode overlays U-235 and Thorium without exception."""
    at = _run(msr_active_tab="transient", msr_fuel_cycle=c.MSR_FUEL_CYCLE_COMPARE)
    assert not at.exception


def test_msr_years_compare_not_available():
    """Years-of-operation must not offer Compare both; leftover COMPARE falls back."""
    at = _run(msr_active_tab="lifetime", msr_fuel_cycle=c.MSR_FUEL_CYCLE_COMPARE)
    assert not at.exception
    fuel_radios = [r for r in at.radio if r.label == "Fuel cycle"]
    assert fuel_radios
    assert c.MSR_FUEL_CYCLE_COMPARE not in fuel_radios[0].options
    assert at.session_state["msr_fuel_cycle"] == c.MSR_FUEL_CYCLE_ENRICHED_U


def test_pwr_and_helion_still_render():
    """Selector change must not break the existing reactor sections."""
    for reactor in ("PWR", "Helion"):
        at = make_app_test(default_timeout=240)
        at.session_state["app_view"] = reactor
        at.session_state["active_reactor"] = reactor
        at.run()
        assert not at.exception, (reactor, at.exception)


def test_msr_years_reduced_power_renders():
    """The sustained-power slider re-runs the projection for the summary."""
    at = _run(
        msr_active_tab="lifetime",
        msr_fuel_cycle=c.MSR_FUEL_CYCLE_ENRICHED_U,
        msr_lt_power_pct=60,
        msr_plant_year=10.0,
    )
    assert not at.exception


def test_msr_years_compare_falls_back_at_reduced_power():
    """Leftover Compare selection falls back; reduced-power summary still renders."""
    at = _run(
        msr_active_tab="lifetime",
        msr_fuel_cycle=c.MSR_FUEL_CYCLE_COMPARE,
        msr_lt_power_pct=70,
        msr_plant_year=20.0,
    )
    assert not at.exception
    assert at.session_state["msr_fuel_cycle"] == c.MSR_FUEL_CYCLE_ENRICHED_U
    fuel_radios = [r for r in at.radio if r.label == "Fuel cycle"]
    assert fuel_radios and c.MSR_FUEL_CYCLE_COMPARE not in fuel_radios[0].options


def test_msr_transient_exposes_beta_flow_above_fold():
    """Phase 6.1: β_eff-vs-flow chart is on the main page (not only inside a drawer)."""
    at = _run(msr_active_tab="transient")
    assert not at.exception
    assert len(at.get("plotly_chart")) >= 2  # β_eff-flow + precursors + hero power…
