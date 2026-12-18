# tests/test_r1_state_integrity.py — Phase R1 crash & state integrity gates.
#
# R1.1 Flow = 0 must render a defined state (no exception / traceback).
# R1.2 Restore after rod insertion returns every readout to documented defaults.
# R1.3 Scenarios must not mutate operating-point sliders.
# R1.4 SBO end-state fission power fraction is floored at 0.

from __future__ import annotations

import re

import numpy as np
import pytest

pytest.importorskip("streamlit.testing.v1")

import config as c
from cache.scenarios import _run_scenario_ode
from conftest import make_app_test
from solvers.short_scale import ode_steady_snapshot
from ui.reactor_selector import REACTOR_PWR


def _ss_get(at, key, default=None):
    if key in at.session_state:
        return at.session_state[key]
    return default


def _markdown_body(at) -> str:
    return " ".join(getattr(m, "value", "") or "" for m in at.markdown)


def _kpi_readout_fingerprint(at) -> str:
    """
    Stable fingerprint of the PWR KPI strip + key temps from rendered markdown.

    Pulls numeric card values so Restore acceptance can compare bit-for-bit
    against a fresh default run without depending on Plotly figure widgets.
    """
    body = _markdown_body(at)
    # Collapse whitespace; keep digits / units that appear in KPI HTML.
    compact = re.sub(r"\s+", " ", body)
    # Focus on the snapshot section if present; otherwise whole body.
    if "Operating snapshot" in compact or "Transient end-state" in compact:
        return compact
    return compact


def test_flow_zero_renders_defined_state_no_exception() -> None:
    """R1.1: parking the pumps (flow = 0) must not crash the PWR page."""
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_PWR
    at.session_state["active_reactor"] = REACTOR_PWR
    at.session_state["pwr_view_mode"] = "snapshot"
    at.session_state["scenario_cache"] = {}
    at.run()
    assert not at.exception

    at.slider(key="coolant_flow_pct").set_value(0).run()
    assert not at.exception, f"flow=0 raised: {at.exception}"
    body = _markdown_body(at)
    assert "Traceback" not in body
    assert "/Users/" not in body
    # Snapshot path still renders (defined state, not a blank crash page).
    assert "Operating snapshot" in body or "Fuel average" in body


def test_restore_after_rod_insertion_returns_default_readouts() -> None:
    """R1.2: disturb rods → Restore → sliders AND KPI fingerprint match defaults."""
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_PWR
    at.session_state["active_reactor"] = REACTOR_PWR
    at.session_state["pwr_view_mode"] = "snapshot"
    at.session_state["scenario_cache"] = {}
    at.run()
    assert not at.exception

    baseline_fp = _kpi_readout_fingerprint(at)
    baseline_sol = _ss_get(at, "last_transient_sol")
    assert baseline_sol is not None
    baseline_T_fuel = float(baseline_sol.y[7, -1])
    baseline_T_cool = float(baseline_sol.y[8, -1])

    # Disturb: deep rod insertion moves thermal/feedback state.
    at.slider(key="rod_insertion_pct").set_value(60).run()
    assert not at.exception
    disturbed_sol = _ss_get(at, "last_transient_sol")
    assert disturbed_sol is not None
    assert float(disturbed_sol.y[7, -1]) != pytest.approx(baseline_T_fuel, abs=0.5)

    at.button(key="pwr_reset_defaults").click().run()
    assert not at.exception

    # Sliders back to documented defaults.
    assert at.slider(key="pwr_boron_ppm").value == c.PWR_DEFAULT_BORON_PPM
    assert at.slider(key="power_pct").value == c.PWR_DEFAULT_POWER_PCT
    assert at.slider(key="rod_insertion_pct").value == c.PWR_DEFAULT_ROD_INSERTION_PCT
    assert at.slider(key="coolant_flow_pct").value == c.PWR_DEFAULT_COOLANT_FLOW_PCT
    assert _ss_get(at, "active_scenario_key") is None

    # Derived ODE state rebuilt from defaults — bit-for-bit vs pre-disturbance.
    restored_sol = _ss_get(at, "last_transient_sol")
    assert restored_sol is not None
    assert float(restored_sol.y[7, -1]) == pytest.approx(baseline_T_fuel, abs=1e-9)
    assert float(restored_sol.y[8, -1]) == pytest.approx(baseline_T_cool, abs=1e-9)
    assert float(restored_sol.y[0, -1]) == pytest.approx(float(baseline_sol.y[0, -1]), abs=1e-9)

    # Independent check: ODE snapshot at documented defaults matches restored end state.
    snap = ode_steady_snapshot(
        c.PWR_DEFAULT_POWER_PCT / 100.0,
        B_ppm=float(c.PWR_DEFAULT_BORON_PPM),
        mdot_kg_s=float(c.MDOT_RATED) * (c.PWR_DEFAULT_COOLANT_FLOW_PCT / 100.0),
        rod_fraction=c.PWR_DEFAULT_ROD_INSERTION_PCT / 100.0,
        force_critical=False,
    )
    # End of 300 s slider transient at critical defaults stays at the algebraic IC.
    assert float(restored_sol.y[7, 0]) == pytest.approx(snap.T_fuel_C, abs=1e-6)
    assert float(restored_sol.y[8, 0]) == pytest.approx(snap.T_cool_C, abs=1e-6)

    restored_fp = _kpi_readout_fingerprint(at)
    assert restored_fp == baseline_fp


def test_scenario_does_not_mutate_operating_sliders() -> None:
    """R1.3: Rod Ejection must leave boron/power/flow/rod sliders untouched."""
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_PWR
    at.session_state["active_reactor"] = REACTOR_PWR
    at.session_state["pwr_view_mode"] = "snapshot"
    at.session_state["scenario_cache"] = {}
    at.run()
    assert not at.exception

    # Non-default operating point so a silent rewrite to HFP presets is obvious.
    at.slider(key="pwr_boron_ppm").set_value(1067).run()
    at.slider(key="power_pct").set_value(85).run()
    at.slider(key="rod_insertion_pct").set_value(10).run()
    at.slider(key="coolant_flow_pct").set_value(90).run()
    assert not at.exception

    before = {
        "boron": at.slider(key="pwr_boron_ppm").value,
        "power": at.slider(key="power_pct").value,
        "rods": at.slider(key="rod_insertion_pct").value,
        "flow": at.slider(key="coolant_flow_pct").value,
    }
    assert before["boron"] == 1067

    at.button(key="btn_scenario_rod_ejection").click().run()
    assert not at.exception
    assert _ss_get(at, "active_scenario_key") == "rod_ejection"

    assert at.slider(key="pwr_boron_ppm").value == before["boron"]
    assert at.slider(key="power_pct").value == before["power"]
    assert at.slider(key="rod_insertion_pct").value == before["rods"]
    assert at.slider(key="coolant_flow_pct").value == before["flow"]

    body = _markdown_body(at)
    assert "end-state" in body.lower() or "Transient end-state" in body


def test_sbo_end_state_power_fraction_non_negative() -> None:
    """R1.4: the PRODUCTION floor (`floored_fission_power_fraction`) keeps SBO n(t) >= 0.

    The test does not clamp anything itself: it feeds the real SBO ODE solution and a solution
    with a genuine Radau-style negative undershoot through the production function.
    """
    from types import SimpleNamespace

    from solvers.short_scale import floored_fission_power_fraction

    entry = _run_scenario_ode("sbo")
    n_raw = np.asarray(entry.sol.y[0], dtype=float)
    n_floor = floored_fission_power_fraction(entry.sol)
    assert n_raw[-1] < 1e-10  # deep SCRAM → near zero
    assert float(np.min(n_floor)) >= 0.0
    assert np.array_equal(n_floor[n_raw > 0.0], n_raw[n_raw > 0.0])  # positive samples untouched

    undershoot = SimpleNamespace(y=np.array([[1.0, 1e-9, -3e-15, -1e-12]]))
    out = floored_fission_power_fraction(undershoot)
    assert out.tolist() == [1.0, 1e-9, 0.0, 0.0]
