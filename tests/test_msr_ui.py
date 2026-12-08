# tests/test_msr_ui.py — MSR UI smoke tests. Transient-only after Phase 6.4.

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
    at = _run()
    assert not at.exception
    assert any(t.value == "Molten Salt Reactor" for t in at.title)


def test_msr_no_lifetime_mode_radio():
    """Phase 6.4 — MSR is transient-only; no Years-of-operation mode switch."""
    at = _run()
    assert not at.exception
    mode_radios = [r for r in at.radio if r.label == "Simulation mode"]
    assert not mode_radios


def test_msr_offgas_toggle_off_renders():
    at = _run(msr_offgas=False)
    assert not at.exception


def test_msr_compare_cycles_renders():
    at = _run(msr_fuel_cycle=c.MSR_FUEL_CYCLE_COMPARE)
    assert not at.exception


def test_pwr_and_helion_still_render():
    for reactor in ("PWR", "Helion"):
        at = make_app_test(default_timeout=240)
        at.session_state["app_view"] = reactor
        at.session_state["active_reactor"] = reactor
        at.run()
        assert not at.exception, (reactor, at.exception)


def test_msr_transient_exposes_beta_flow_above_fold():
    at = _run()
    assert not at.exception
    assert len(at.get("plotly_chart")) >= 2
