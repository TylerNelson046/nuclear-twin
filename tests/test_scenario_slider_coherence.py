# tests/test_scenario_slider_coherence.py — Phase 5.10 regression.
#
# Rule: after a PWR safety scenario is loaded, any ODE-relevant sidebar
# slider change clears the scenario so KPI tiles and the reactivity ledger
# always share ONE state (never a mix of scenario endpoint + slider point).

from __future__ import annotations

import pytest

pytest.importorskip("streamlit.testing.v1")

from conftest import make_app_test
from ui.reactor_selector import REACTOR_PWR


def _ss_get(at, key, default=None):
    """AppTest session_state does not support dict.get — bracket + membership only."""
    if key in at.session_state:
        return at.session_state[key]
    return default


def test_slider_change_after_scenario_clears_active_scenario() -> None:
    """Changing boron after loading SCRAM clears active_scenario_key."""
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_PWR
    at.session_state["active_reactor"] = REACTOR_PWR
    at.session_state["pwr_view_mode"] = "snapshot"
    at.session_state["scenario_cache"] = {}
    at.run()
    assert not at.exception

    at.button(key="btn_scenario_scram").click().run()
    assert not at.exception
    assert _ss_get(at, "active_scenario_key") == "scram"

    # Retune an ODE-relevant slider → scenario must clear (Phase 5.10 rule).
    at.slider(key="pwr_boron_ppm").set_value(1500).run()
    assert not at.exception
    assert _ss_get(at, "active_scenario_key") is None
    assert _ss_get(at, "pending_scenario") is None


def test_scenario_kpis_and_ledger_share_scenario_state() -> None:
    """
    While a scenario is active (fingerprint still matches), the page keeps it.

    Guard against the load path immediately wiping the scenario on the same
    inputs that the scenario button just wrote into the sliders.
    """
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_PWR
    at.session_state["active_reactor"] = REACTOR_PWR
    at.session_state["pwr_view_mode"] = "snapshot"
    at.session_state["scenario_cache"] = {}
    at.run()
    assert not at.exception

    at.button(key="btn_scenario_scram").click().run()
    assert not at.exception
    assert _ss_get(at, "active_scenario_key") == "scram"

    # Rerun without touching sliders — scenario must remain.
    at.run()
    assert not at.exception
    assert _ss_get(at, "active_scenario_key") == "scram"
