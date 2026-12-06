# tests/test_msr_ui.py — MSR UI smoke tests (Phase 3). Renders the app end-to-end via
# Streamlit AppTest and asserts no exception. No physics here — guards the UI wiring.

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


def test_msr_lifetime_enriched_renders():
    at = _run(msr_active_tab="lifetime", msr_fuel_cycle=c.MSR_FUEL_CYCLE_ENRICHED_U)
    assert not at.exception


def test_msr_lifetime_thorium_renders():
    """Thorium lifetime view (breeding chain KPIs + plots) renders without exception."""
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


def test_msr_lifetime_compare_not_available():
    """Lifetime mode must not offer Compare both; a leftover COMPARE selection falls back."""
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


# ── Lifetime revamp + load following [M-22] ───────────────────────────────────

def _lifetime(**session) -> AppTest:
    return _run(msr_active_tab="lifetime", **session)


@pytest.mark.parametrize(
    "view", ["Fuel & salt", "Graphite & materials", "Plant availability"],
)
def test_msr_lifetime_chart_views_render(view):
    """Every lifetime chart view renders from the same baseline without exception."""
    at = _lifetime(msr_fuel_cycle=c.MSR_FUEL_CYCLE_ENRICHED_U, msr_lifetime_chart_mode=view)
    assert not at.exception, (view, at.exception)
    assert len(at.get("plotly_chart")) >= 1


def test_msr_lifetime_thorium_breeding_view_renders():
    at = _lifetime(
        msr_fuel_cycle=c.MSR_FUEL_CYCLE_THORIUM, msr_lifetime_chart_mode="Thorium breeding",
    )
    assert not at.exception


def test_msr_lifetime_reduced_power_renders():
    """The sustained-power slider re-runs the whole life projection [M-22j]."""
    at = _lifetime(msr_fuel_cycle=c.MSR_FUEL_CYCLE_ENRICHED_U, msr_lt_power_pct=60, msr_plant_year=10.0)
    assert not at.exception


def test_msr_lifetime_load_following_renders():
    at = _lifetime(
        msr_fuel_cycle=c.MSR_FUEL_CYCLE_ENRICHED_U, msr_load_following=True,
        msr_lf_low_pct=50, msr_plant_year=10.0,
    )
    assert not at.exception


@pytest.mark.parametrize(
    "control_mode", [c.MSR_CONTROL_SELF_REGULATING, c.MSR_CONTROL_CONSTANT_T_OUT],
)
def test_msr_load_following_day_view_renders(control_mode):
    """Both documented control modes render the day view [M-22g],[M-22h]."""
    at = _lifetime(
        msr_fuel_cycle=c.MSR_FUEL_CYCLE_ENRICHED_U, msr_load_following=True,
        msr_control_mode=control_mode, msr_lifetime_chart_mode="Load-following day",
    )
    assert not at.exception, (control_mode, at.exception)
    assert len(at.get("plotly_chart")) >= 4      # demand + xenon + reactivity + temps


def test_msr_load_following_day_offgas_off_renders():
    """Off-gas OFF is the honest counterfactual — it must render, not crash [M-22g]."""
    at = _lifetime(
        msr_fuel_cycle=c.MSR_FUEL_CYCLE_ENRICHED_U, msr_load_following=True,
        msr_lt_offgas=False, msr_lifetime_chart_mode="Load-following day",
    )
    assert not at.exception


def test_msr_load_following_day_view_absent_when_baseload():
    """The day view is only offered while load following is on (nothing to show otherwise)."""
    at = _lifetime(msr_fuel_cycle=c.MSR_FUEL_CYCLE_ENRICHED_U, msr_load_following=False)
    assert not at.exception
    views = [r for r in at.radio if r.label == "View"]
    assert views and "Load-following day" not in views[0].options


def test_msr_lifetime_low_flow_renders():
    """Low flow widens core ΔT and tightens freeze margin [M-22e],[M-22f]."""
    at = _lifetime(
        msr_fuel_cycle=c.MSR_FUEL_CYCLE_ENRICHED_U, msr_lt_flow_pct=50,
        msr_load_following=True, msr_lifetime_chart_mode="Load-following day",
    )
    assert not at.exception


def test_msr_lifetime_compare_falls_back_at_reduced_power():
    """Leftover Compare selection in Lifetime falls back; reduced-power life still renders."""
    at = _lifetime(
        msr_fuel_cycle=c.MSR_FUEL_CYCLE_COMPARE, msr_lt_power_pct=70, msr_plant_year=20.0,
    )
    assert not at.exception
    assert at.session_state["msr_fuel_cycle"] == c.MSR_FUEL_CYCLE_ENRICHED_U
    fuel_radios = [r for r in at.radio if r.label == "Fuel cycle"]
    assert fuel_radios and c.MSR_FUEL_CYCLE_COMPARE not in fuel_radios[0].options
