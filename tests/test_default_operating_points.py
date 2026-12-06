# tests/test_default_operating_points.py — the sidebar defaults are a physics claim.
#
# Every reactor section must open on a plant that is STABLE and holding the most power that
# operating point can honestly deliver.  That is not a styling choice: PWR_DEFAULT_BORON_PPM
# is the root of a criticality equation, MSR_DEFAULT_CONTROL_PCM is the only step that leaves
# the core undisturbed, and the tokamak defaults are each machine's published design point.
# These tests pin the claim so a future edit to config.py has to justify itself, and guard the
# "Restore default sliders" button against drifting out of step with the sidebar it resets.

import pytest

pytest.importorskip("streamlit.testing.v1")
from streamlit.testing.v1 import AppTest  # noqa: E402

import config as c  # noqa: E402
from conftest import make_app_test  # noqa: E402
from physics.tokamak import plant  # noqa: E402
from physics.tokamak.machines import get_machine  # noqa: E402
from solvers.tokamak_short import TokamakDrivers, solve_operating_point  # noqa: E402
from ui.msr_dashboard import _run_msr_transient  # noqa: E402
from ui.reactor_selector import REACTOR_MSR, REACTOR_PWR, REACTOR_TOKAMAK  # noqa: E402
from ui.transient import (  # noqa: E402
    _criticality_status_from_rho,
    _find_critical_power_fraction,
    _k_eff_from_rho_pcm,
    _net_rho_pcm_at_power,
    _operating_status,
)

_RHO_EXCESS_BOC_DK_K: float = c.RHO_EXCESS_BOC_PCM / 1e5


def _pwr_rho_at_default(boron_ppm: float, power_frac: float = 1.0) -> float:
    """Net reactivity [pcm] at the default PWR operating point (rods out, rated flow)."""
    return _net_rho_pcm_at_power(
        power_frac,
        rod_worth_pcm=0.0,
        boron_ppm=boron_ppm,
        flow_frac=c.PWR_DEFAULT_COOLANT_FLOW_PCT / 100.0,
        rod_frac=c.PWR_DEFAULT_ROD_INSERTION_PCT / 100.0,
        rho_excess_dk_k=_RHO_EXCESS_BOC_DK_K,
    )


# ─────────────────────────────────────────────────────────────────────────────
# PWR — the default boron is the concentration that holds k = 1 at rated power
# ─────────────────────────────────────────────────────────────────────────────

def test_pwr_default_boron_holds_criticality_at_rated_power():
    """Eq I.1.1c/I.1.7 — rods out at 100 % power, the core sits on k = 1 within ±50 pcm."""
    rho = _pwr_rho_at_default(c.PWR_DEFAULT_BORON_PPM)
    assert abs(rho) < 50.0, f"default boron is {rho:+.0f} pcm off critical at rated power"
    k_eff = _k_eff_from_rho_pcm(rho)
    assert 0.9995 < k_eff < 1.0005, f"k_eff = {k_eff:.6f} at the default operating point"


def test_pwr_default_boron_is_the_lowest_non_supercritical_whole_ppm():
    """
    Pins the default from BOTH sides, so it cannot drift without failing.

    One ppm lower is supercritical at rated power (the UI would label the opening
    screen "Supercritical"); one ppm higher gives away reactivity — and therefore
    critical power — for nothing.
    """
    assert _pwr_rho_at_default(c.PWR_DEFAULT_BORON_PPM) <= 0.0, "default is supercritical"
    assert _pwr_rho_at_default(c.PWR_DEFAULT_BORON_PPM - 1) > 0.0, (
        "a lower boron is still subcritical — the default is giving away critical power"
    )


def test_pwr_defaults_reach_rated_power():
    """
    The plant can actually hold its own rating at the default sliders.

    Regression guard on the reason this changed: the old 1200 ppm default (B_BOC, the
    letdown-curve start) held the core critical only at ~68 % power, so the opening
    screen showed a reactor that could not reach the power it was commanded to.
    """
    crit_power_frac, capped = _find_critical_power_fraction(
        rod_worth_pcm=0.0,
        boron_ppm=float(c.PWR_DEFAULT_BORON_PPM),
        flow_frac=c.PWR_DEFAULT_COOLANT_FLOW_PCT / 100.0,
        rod_frac=c.PWR_DEFAULT_ROD_INSERTION_PCT / 100.0,
        rho_excess_dk_k=_RHO_EXCESS_BOC_DK_K,
    )
    assert not capped
    commanded = c.PWR_DEFAULT_POWER_PCT / 100.0
    # Within half a percent of the commanded rating — displayed as 100 %.
    assert crit_power_frac == pytest.approx(commanded, abs=0.005)


def test_pwr_defaults_are_inside_every_safety_limit():
    """Stable means stable: DNBR above the SAFDL and fuel well below the centerline limit."""
    from physics.thermal_hydraulics import dnbr, fuel_centerline_temp
    from ui.transient import _G_RATED_KG_M2S, _Q_LINEAR_RATED_KW_M, _outlet_temp_from_power

    power_frac = c.PWR_DEFAULT_POWER_PCT / 100.0
    flow_frac = c.PWR_DEFAULT_COOLANT_FLOW_PCT / 100.0
    T_out = _outlet_temp_from_power(power_frac * float(c.P_RATED_TH), flow_frac)
    q_linear = power_frac * _Q_LINEAR_RATED_KW_M
    h_local = c.SAT_LIQUID_ENTHALPY_KJ_KG - (c.CP_COOLANT / 1000.0) * (
        c.SAT_TEMP_PRIMARY_C - T_out
    )
    dnbr_value = dnbr(
        q_linear_kW_m=q_linear,
        P_psia=c.PRIMARY_PRESSURE_PSIA,
        G_kg_m2s=_G_RATED_KG_M2S,
        h_local_kJ_kg=h_local,
        flow_frac=flow_frac,
    ).value
    T_centerline = fuel_centerline_temp(q_linear, T_out).value

    assert dnbr_value > c.DNBR_LIMIT, f"DNBR {dnbr_value:.2f} below the SAFDL at the default"
    assert T_centerline < 0.9 * c.FUEL_CENTERLINE_TEMP_LIMIT_C
    k_eff = _k_eff_from_rho_pcm(_pwr_rho_at_default(c.PWR_DEFAULT_BORON_PPM))
    assert _operating_status(k_eff, dnbr_value, T_centerline) == "NORMAL"


def test_pwr_default_criticality_badge_is_normal():
    """The opening KPI strip must not greet the user with a WARNING/TRIP badge."""
    from ui.kpi_card import StatusLevel

    status = _criticality_status_from_rho(_pwr_rho_at_default(c.PWR_DEFAULT_BORON_PPM))
    assert status == StatusLevel.NORMAL


def test_pwr_default_efficiency_stays_inside_the_credible_rankine_band():
    """
    η is a user assumption, so "maximum reasonable" is a physics bound, not the slider's.

    A saturated-steam PWR cycle does not exceed ~34 %; the modelled plant's own nameplate
    is 3400 MWth / 1060 MWe = 31.2 %. The default must not drift up into the slider's
    0.50 ceiling just to make the MWe headline larger.
    """
    nameplate = float(c.P_RATED_ELEC) / float(c.P_RATED_TH)
    assert nameplate <= c.PWR_DEFAULT_ETA_THERMAL <= 0.34


# ─────────────────────────────────────────────────────────────────────────────
# MSR — the default is the undisturbed reactor, not a rod step
# ─────────────────────────────────────────────────────────────────────────────

def test_msr_default_control_step_leaves_the_reactor_undisturbed():
    """
    [M-9] — at the default sliders power stays flat at rated: no prompt jump, no drift.

    The MSR self-regulates back to n = 1 from any step, so a non-zero default would still
    *settle*; what it would not be is undisturbed. The old +100 pcm default spiked power to
    1.86x rated before the salt's temperature feedback caught it.
    """
    run = _run_msr_transient(
        power_frac=c.MSR_DEFAULT_POWER_PCT / 100.0,
        flow_frac=c.MSR_DEFAULT_FLOW_PCT / 100.0,
        control_pcm=float(c.MSR_DEFAULT_CONTROL_PCM),
        fuel_cycle=c.MSR_FUEL_CYCLE_ENRICHED_U,
        eps_strip=1.0 if c.MSR_DEFAULT_OFFGAS_ON else 0.0,
    )
    assert run.n.max() == pytest.approx(1.0, abs=0.01), "power overshoots at the default"
    assert run.n[-1] == pytest.approx(1.0, abs=0.01), "power does not settle at rated"
    # Fuel salt sits at its design outlet temperature, not a step-elevated one.
    assert run.T_fuel[-1] == pytest.approx(run.T_fuel[0], abs=1.0)


def test_msr_transient_copy_describes_the_default_steady_state():
    """
    The explanation must match what the plant is doing.

    At the default the section previously promised "Prompt fuel-salt temperature feedback
    arrests the excursion" — an excursion the user has not asked for. Both the section blurb
    and the power-chart blurb switch on the step, so the opening page reads as steady.
    """
    from ui.info_blurbs import blurb
    from ui.msr_dashboard import _step_blurb

    key = _step_blurb(
        float(c.MSR_DEFAULT_CONTROL_PCM),
        "msr_self_limiting_section",
        "msr_self_limiting_section_steady",
    )
    assert key == "msr_self_limiting_section_steady"
    assert "excursion" not in blurb(key).split("Move the")[0]
    # A real step still gets the excursion copy.
    assert _step_blurb(100.0, "msr_self_limiting_section", "msr_self_limiting_section_steady") == (
        "msr_self_limiting_section"
    )


def test_msr_steady_copy_reaches_the_rendered_page():
    """Guard the wiring, not just the string: the steady blurb must actually be emitted."""
    at = _run(REACTOR_MSR, msr_active_tab="transient")
    body = " ".join(m.value for m in at.markdown)
    assert "Move the Control-rod step slider off zero" in body


@pytest.mark.parametrize("fuel_cycle", [c.MSR_FUEL_CYCLE_ENRICHED_U, c.MSR_FUEL_CYCLE_THORIUM])
def test_msr_defaults_are_steady_for_both_fuel_cycles(fuel_cycle):
    """Fuel cycle is not reset by the defaults button, so both must open steady."""
    run = _run_msr_transient(
        power_frac=c.MSR_DEFAULT_POWER_PCT / 100.0,
        flow_frac=c.MSR_DEFAULT_FLOW_PCT / 100.0,
        control_pcm=float(c.MSR_DEFAULT_CONTROL_PCM),
        fuel_cycle=fuel_cycle,
        eps_strip=1.0 if c.MSR_DEFAULT_OFFGAS_ON else 0.0,
    )
    assert run.n[-1] == pytest.approx(1.0, abs=0.01)


# ─────────────────────────────────────────────────────────────────────────────
# Tokamak — the defaults are each machine's published reference design
# ─────────────────────────────────────────────────────────────────────────────

def _tok_operating_point(machine_key: str):
    m = get_machine(machine_key)
    drv = TokamakDrivers(
        machine=m,
        f_G=m.fG_ref,
        Z_eff=m.Zeff_ref,
        P_aux_MW=m.P_aux_ref,
        H98=c.TOK_DEFAULT_H98,
    )
    return m, solve_operating_point(drv)


@pytest.mark.parametrize("machine_key", [c.TOK_MACHINE_ITER, c.TOK_MACHINE_SPARC])
def test_tokamak_defaults_are_inside_the_disruption_box(machine_key):
    """[T-3]/[T-4]/[T-5] — the opening operating point is one a real machine can hold."""
    _m, d = _tok_operating_point(machine_key)
    assert d.f_G <= 1.0, f"Greenwald fraction {d.f_G:.2f} above the density limit"
    assert d.f_beta <= 1.0, f"beta at {d.f_beta:.2f} of the Troyon limit"
    assert d.q95 >= c.Q95_MIN_TOK, f"q95 = {d.q95:.2f}"


@pytest.mark.parametrize("machine_key", [c.TOK_MACHINE_ITER, c.TOK_MACHINE_SPARC])
def test_tokamak_defaults_reproduce_the_published_anchor(machine_key):
    """
    The default sliders must land on the machine's design performance.

    This is what makes the reference point the right "maximum reasonable power": the
    sliders reach further (150 MW of aux heating takes ITER past 1100 MW of fusion), but
    that is heating hardware neither machine has installed, and the published anchors
    would no longer be what the app shows on open.
    """
    m, d = _tok_operating_point(machine_key)
    assert d.P_fus / 1e6 == pytest.approx(m.P_fus_ref, rel=0.25)
    assert d.Q == pytest.approx(m.Q_ref, rel=0.25)


@pytest.mark.parametrize("machine_key", [c.TOK_MACHINE_ITER, c.TOK_MACHINE_SPARC])
def test_tokamak_defaults_produce_net_electricity(machine_key):
    """[T-16] — gross electric exceeds the recirculating power at the default η."""
    _m, d = _tok_operating_point(machine_key)
    po = plant.plant_output(
        d.P_fus, d.P_aux, d.P_brem, eta_electric=c.TOK_DEFAULT_ETA_ELECTRIC,
    )
    assert po.Q_eng > 1.0, f"Q_eng = {po.Q_eng:.2f} at the default operating point"


def test_tokamak_default_tbr_closes_the_fuel_cycle():
    """[T-19] — the blanket breeds more tritium than the plasma burns, with margin."""
    assert c.TOK_DEFAULT_TBR > c.TBR_TARGET_TOK


# ─────────────────────────────────────────────────────────────────────────────
# "Restore default sliders" — the reset covers the sidebar it claims to reset
# ─────────────────────────────────────────────────────────────────────────────

# Widget keys that select WHAT you are looking at rather than how the plant is set.
# Deliberately untouched by the reset button (see app.py), so they are excluded from
# the coverage check below rather than being an oversight.
_VIEW_SELECTION_KEYS: frozenset[str] = frozenset({
    "active_reactor", "active_tab", "msr_active_tab", "tok_active_tab",
    "msr_fuel_cycle", "tok_machine",
})

# Session-state combinations needed to render every conditional sidebar widget.
_PWR_STATES = [
    {"active_tab": "transient"},
    {"active_tab": "lifetime"},
    {"active_tab": "lifetime", "pwr_load_following": True},
]
_MSR_STATES = [
    {"msr_active_tab": "transient"},
    {"msr_active_tab": "lifetime"},
    {"msr_active_tab": "lifetime", "msr_load_following": True},
]
_TOK_STATES = [
    {"tok_active_tab": "transient", "tok_machine": c.TOK_MACHINE_ITER},
    {"tok_active_tab": "transient", "tok_machine": c.TOK_MACHINE_SPARC},
    {"tok_active_tab": "transient", "tok_machine": c.TOK_MACHINE_COMPARE},
    {"tok_active_tab": "lifetime", "tok_machine": c.TOK_MACHINE_ITER},
    {"tok_active_tab": "lifetime", "tok_machine": c.TOK_MACHINE_SPARC},
]


def _run(reactor: str, **session) -> AppTest:
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = reactor
    at.session_state["active_reactor"] = reactor
    for k, v in session.items():
        at.session_state[k] = v
    at.run()
    assert not at.exception
    return at


def _sidebar_input_keys(at: AppTest) -> set[str]:
    """Every keyed sidebar input widget in this run, minus the view selectors."""
    sb = at.sidebar
    keys = {
        w.key
        for group in (sb.slider, sb.toggle, sb.radio, sb.selectbox, sb.number_input)
        for w in group
        if w.key
    }
    return keys - _VIEW_SELECTION_KEYS


def _rendered_keys(reactor: str, states: list[dict]) -> set[str]:
    found: set[str] = set()
    for state in states:
        found |= _sidebar_input_keys(_run(reactor, **state))
    return found


@pytest.mark.parametrize(
    "reactor, states, reset_keys",
    [
        (REACTOR_PWR, _PWR_STATES, "_PWR_SLIDER_KEYS"),
        (REACTOR_MSR, _MSR_STATES, "_MSR_SLIDER_KEYS"),
        (REACTOR_TOKAMAK, _TOK_STATES, "_TOK_SLIDER_KEYS"),
    ],
)
def test_reset_key_list_matches_the_sidebar_it_resets(reactor, states, reset_keys):
    """
    Two-sided: nothing the sidebar renders escapes the reset, and nothing in the reset
    list is stale.  A slider added to app.py without being registered would otherwise
    silently survive a "Restore defaults" click.
    """
    import app

    declared = set(getattr(app, reset_keys))
    rendered = _rendered_keys(reactor, states)
    assert rendered <= declared, f"sidebar inputs the reset button misses: {rendered - declared}"
    assert declared <= rendered, f"reset keys no widget renders: {declared - rendered}"


def test_reset_restores_pwr_defaults():
    at = _run(REACTOR_PWR, active_tab="transient")
    at.slider(key="pwr_boron_ppm").set_value(1800).run()
    at.slider(key="power_pct").set_value(42).run()
    at.slider(key="rod_insertion_pct").set_value(30).run()
    at.button(key="pwr_reset_defaults").click().run()

    assert not at.exception
    assert at.slider(key="pwr_boron_ppm").value == c.PWR_DEFAULT_BORON_PPM
    assert at.slider(key="power_pct").value == c.PWR_DEFAULT_POWER_PCT
    assert at.slider(key="rod_insertion_pct").value == c.PWR_DEFAULT_ROD_INSERTION_PCT
    assert at.slider(key="coolant_flow_pct").value == c.PWR_DEFAULT_COOLANT_FLOW_PCT


def test_reset_restores_msr_defaults():
    at = _run(REACTOR_MSR, msr_active_tab="transient")
    at.slider(key="msr_control_pcm").set_value(-300).run()
    at.slider(key="msr_power_pct").set_value(30).run()
    at.toggle(key="msr_offgas").set_value(False).run()
    at.button(key="msr_reset_defaults").click().run()

    assert not at.exception
    assert at.slider(key="msr_control_pcm").value == c.MSR_DEFAULT_CONTROL_PCM
    assert at.slider(key="msr_power_pct").value == c.MSR_DEFAULT_POWER_PCT
    assert at.toggle(key="msr_offgas").value is c.MSR_DEFAULT_OFFGAS_ON


def test_reset_restores_tokamak_defaults_for_the_active_machine():
    """Tokamak sliders are per-machine keyed, so the reset must clear the machine's own copy."""
    machine = c.TOK_MACHINE_SPARC
    m = get_machine(machine)
    at = _run(REACTOR_TOKAMAK, tok_active_tab="transient", tok_machine=machine)
    at.slider(key=f"tok_paux_{machine}").set_value(140.0).run()
    at.slider(key="tok_h98").set_value(1.5).run()
    at.button(key="tok_reset_defaults").click().run()

    assert not at.exception
    assert at.slider(key=f"tok_paux_{machine}").value == pytest.approx(m.P_aux_ref)
    assert at.slider(key=f"tok_fg_{machine}").value == pytest.approx(m.fG_ref)
    assert at.slider(key="tok_h98").value == pytest.approx(c.TOK_DEFAULT_H98)


def test_reset_leaves_the_view_selection_alone():
    """A reset restores the plant, not the page: mode and machine survive the click."""
    at = _run(REACTOR_TOKAMAK, tok_active_tab="lifetime", tok_machine=c.TOK_MACHINE_SPARC)
    at.button(key="tok_reset_defaults").click().run()

    assert not at.exception
    assert at.session_state["tok_active_tab"] == "lifetime"
    assert at.session_state["tok_machine"] == c.TOK_MACHINE_SPARC


@pytest.mark.parametrize(
    "reactor, tab_key, button_key",
    [
        (REACTOR_PWR, "active_tab", "pwr_reset_defaults"),
        (REACTOR_MSR, "msr_active_tab", "msr_reset_defaults"),
        (REACTOR_TOKAMAK, "tok_active_tab", "tok_reset_defaults"),
    ],
)
@pytest.mark.parametrize("tab", ["transient", "lifetime"])
def test_reset_button_is_present_in_every_section_and_mode(reactor, tab_key, button_key, tab):
    at = _run(reactor, **{tab_key: tab})
    assert any(b.key == button_key for b in at.sidebar.button), (
        f"no reset button in {reactor} / {tab}"
    )
