# ui/app_sections.py — Sidebar construction and per-reactor section routers.
#
# Moved out of app.py in Refinement Phase 4 so the entry point stays thin.
# No physics here — only Streamlit widgets and calls into ui/* dashboards.

from __future__ import annotations

from typing import Any

import streamlit as st

from cache.scenarios import ensure_scenarios_cached
from config import (
    LF_P_LOW_DEFAULT_PCT,
    LF_P_LOW_MAX_PCT,
    LF_P_LOW_MIN_PCT,
    LF_SCHEDULE_EVERYDAY,
    LF_SCHEDULE_WEEKDAY,
    MSR_CONTROL_CONSTANT_T_OUT,
    MSR_CONTROL_SELF_REGULATING,
    MSR_DEFAULT_CONTROL_PCM,
    MSR_DEFAULT_ETA_THERMAL,
    MSR_DEFAULT_FLOW_PCT,
    MSR_DEFAULT_LOAD_FOLLOWING,
    MSR_DEFAULT_OFFGAS_ON,
    MSR_DEFAULT_PLANT_YEAR,
    MSR_DEFAULT_POWER_PCT,
    MSR_FUEL_CYCLE_COMPARE,
    MSR_FUEL_CYCLE_ENRICHED_U,
    MSR_FUEL_CYCLE_THORIUM,
    MSR_LIFETIME_YEARS,
    PWR_DEFAULT_BORON_PPM,
    PWR_DEFAULT_COOLANT_FLOW_PCT,
    PWR_DEFAULT_ETA_THERMAL,
    PWR_DEFAULT_POWER_PCT,
    PWR_DEFAULT_ROD_INSERTION_PCT,
    TOK_DEFAULT_B0_FRAC_PCT,
    TOK_DEFAULT_ETA_ELECTRIC,
    TOK_DEFAULT_H98,
    TOK_DEFAULT_IP_FRAC_PCT,
    TOK_DEFAULT_PLANT_YEAR,
    TOK_DEFAULT_TBR,
    TOK_LIFETIME_YEARS,
    TOK_MACHINE_COMPARE,
    TOK_MACHINE_ITER,
    TOK_MACHINE_SPARC,
)
from ui.helion_panel import render_helion_panel
from ui.homepage import VIEW_HOME, render_homepage
from ui.info_blurbs import blurb
from ui.layout import render_side_reference_panels
from ui.msr_dashboard import render_msr_lifetime, render_msr_transient
from ui.reactor_comparison import render_reactor_comparison
from ui.reactor_selector import (
    REACTOR_COMPARE,
    REACTOR_HELION,
    REACTOR_MSR,
    REACTOR_PWR,
    REACTOR_TOKAMAK,
    render_reactor_selector,
)
from ui.tokamak_dashboard import render_tokamak_lifetime, render_tokamak_transient
from ui.transient import render_transient_tab

ACTIVE_TRANSIENT = "transient"
ACTIVE_LIFETIME = "lifetime"  # MSR / Tokamak only — PWR lifetime excised in Phase 3
_MODE_LABELS: dict[str, str] = {
    ACTIVE_TRANSIENT: "Transient",
    ACTIVE_LIFETIME: "Lifetime",
}
_MSR_TOK_MODES = (ACTIVE_TRANSIENT, ACTIVE_LIFETIME)

# Widget keys cleared by "Restore default sliders". Deliberately NOT reset:
# Simulation mode, MSR fuel cycle, tokamak machine (view selectors, not setpoints).

_PWR_SLIDER_KEYS: tuple[str, ...] = (
    "pwr_eta_thermal", "power_pct", "rod_insertion_pct", "pwr_boron_ppm",
    "coolant_flow_pct",
)

_MSR_SLIDER_KEYS: tuple[str, ...] = (
    "msr_eta_thermal", "msr_power_pct", "msr_flow_pct", "msr_control_pcm", "msr_offgas",
    "msr_plant_year", "msr_lt_power_pct", "msr_lt_flow_pct", "msr_lt_offgas",
    "msr_load_following", "msr_lf_low_pct", "msr_lf_schedule", "msr_control_mode",
)

_TOK_SLIDER_KEYS: tuple[str, ...] = (
    "tok_eta_electric", "tok_h98", "tok_lt_h98", "tok_tbr", "tok_plant_year",
    "tok_ip_frac", "tok_b0_frac",
) + tuple(
    f"{base}_{machine}"
    for machine in (TOK_MACHINE_ITER, TOK_MACHINE_SPARC)
    for base in ("tok_paux", "tok_fg", "tok_zeff", "tok_ip", "tok_b0",
                 "tok_lt_paux", "tok_lt_fg")
)


def _sidebar_section(title: str) -> None:
    """Bold sidebar section heading without a panel-card box."""
    st.markdown(f'<p class="sidebar-section-label">{title}:</p>', unsafe_allow_html=True)


# Fixed (non machine-scoped) widget defaults. Machine-scoped tokamak keys are
# popped instead so each slider's ``value=`` (machine reference) applies.
_SLIDER_DEFAULTS: dict[str, Any] = {
    "pwr_eta_thermal": PWR_DEFAULT_ETA_THERMAL,
    "power_pct": PWR_DEFAULT_POWER_PCT,
    "rod_insertion_pct": PWR_DEFAULT_ROD_INSERTION_PCT,
    "pwr_boron_ppm": PWR_DEFAULT_BORON_PPM,
    "coolant_flow_pct": PWR_DEFAULT_COOLANT_FLOW_PCT,
    "msr_eta_thermal": MSR_DEFAULT_ETA_THERMAL,
    "msr_power_pct": MSR_DEFAULT_POWER_PCT,
    "msr_flow_pct": MSR_DEFAULT_FLOW_PCT,
    "msr_control_pcm": MSR_DEFAULT_CONTROL_PCM,
    "msr_offgas": MSR_DEFAULT_OFFGAS_ON,
    "msr_plant_year": MSR_DEFAULT_PLANT_YEAR,
    "msr_lt_power_pct": MSR_DEFAULT_POWER_PCT,
    "msr_lt_flow_pct": MSR_DEFAULT_FLOW_PCT,
    "msr_lt_offgas": MSR_DEFAULT_OFFGAS_ON,
    "msr_load_following": MSR_DEFAULT_LOAD_FOLLOWING,
    "msr_lf_low_pct": LF_P_LOW_DEFAULT_PCT,
    "msr_lf_schedule": LF_SCHEDULE_WEEKDAY,
    "msr_control_mode": MSR_CONTROL_SELF_REGULATING,
    "tok_eta_electric": TOK_DEFAULT_ETA_ELECTRIC,
    "tok_h98": TOK_DEFAULT_H98,
    "tok_lt_h98": TOK_DEFAULT_H98,
    "tok_tbr": TOK_DEFAULT_TBR,
    "tok_plant_year": TOK_DEFAULT_PLANT_YEAR,
    "tok_ip_frac": TOK_DEFAULT_IP_FRAC_PCT,
    "tok_b0_frac": TOK_DEFAULT_B0_FRAC_PCT,
}


def _reset_sliders_to_defaults(keys: tuple[str, ...]) -> None:
    """
    Restore widget values before the next render (Phase 5.10).

    Known keys are written to their config defaults so Streamlit sliders show
    those values on the next run. Machine-scoped keys are popped so each
    widget's ``value=`` argument (machine reference) applies. Also clears any
    PWR safety-scenario overlay so KPIs follow the restored sliders.
    """
    for key in keys:
        if key in _SLIDER_DEFAULTS:
            st.session_state[key] = _SLIDER_DEFAULTS[key]
        else:
            st.session_state.pop(key, None)
    # Drop scenario overlay / stale ODE fingerprint so Transient recomputes.
    st.session_state.pop("active_scenario_key", None)
    st.session_state.pop("active_scenario", None)
    st.session_state.pop("pending_scenario", None)
    st.session_state.pop("last_transient_ode_fp", None)


def _render_reset_defaults_button(keys: tuple[str, ...], *, key: str) -> None:
    """
    "Restore default sliders" control for one reactor section.

    Runs as an on_click callback, not inline: callbacks fire before the script
    re-executes, so session_state is updated while no widget has been
    instantiated yet.  Writing inline would hit Streamlit's "cannot be modified
    after the widget is instantiated" guard for every slider above the button.
    """
    st.button(
        "↺ Restore default sliders",
        key=key,
        use_container_width=True,
        on_click=_reset_sliders_to_defaults,
        args=(keys,),
        help=blurb("reset_default_sliders"),
    )


def _render_pwr_operating_sliders() -> dict[str, Any]:
    """
    Operating inputs for the Transient (snapshot) mode — dial anything freely.

    Defaults open the core exactly critical at rated power: rods out, rated flow,
    and the boron concentration that holds k = 1 there (PWR_DEFAULT_BORON_PPM).
    """
    _sidebar_section("Reactor configuration")
    eta_thermal = st.slider(
        "Power Cycle Efficiency", 0.25, 0.50, PWR_DEFAULT_ETA_THERMAL, 0.01,
        key="pwr_eta_thermal",
        help=blurb("pwr_eta_thermal"),
    )

    _sidebar_section("Operating inputs")
    power_pct = st.slider(
        "Power (%)", 0, 100, PWR_DEFAULT_POWER_PCT, key="power_pct", help=blurb("power_pct"),
    )
    rod_insertion_pct = st.slider(
        "Rod insertion [%]", 0, 100, PWR_DEFAULT_ROD_INSERTION_PCT, step=1,
        key="rod_insertion_pct", help=blurb("rod_insertion"),
    )
    boron_ppm = st.slider(
        "Boron (ppm)", 0, 2000, PWR_DEFAULT_BORON_PPM, key="pwr_boron_ppm",
        help=blurb("boron_ppm"),
    )
    coolant_flow_pct = st.slider(
        "Coolant flow (%)", 0, 100, PWR_DEFAULT_COOLANT_FLOW_PCT, key="coolant_flow_pct",
        help=blurb("coolant_flow_pct"),
    )
    return {
        "power_pct": power_pct,
        "rod_insertion_pct": rod_insertion_pct,
        "boron_ppm": boron_ppm,
        "coolant_flow_pct": coolant_flow_pct,
        "eta_thermal": eta_thermal,
    }


def _go_home() -> None:
    st.session_state["app_view"] = VIEW_HOME


def render_sidebar_nav() -> str:
    """Home control and reactor switcher. Returns active reactor label."""
    if st.button("← Home", key="nav_home", use_container_width=True):
        _go_home()
        st.rerun()
    st.divider()
    active_reactor = render_reactor_selector()
    if st.session_state.get("app_view") != active_reactor:
        st.session_state["app_view"] = active_reactor
    st.divider()
    return active_reactor


def render_pwr_section() -> None:
    """PWR Transient only — 60-year lifetime apparatus excised in Refinement Phase 3."""
    st.session_state["active_tab"] = ACTIVE_TRANSIENT

    if "scenario_cache" not in st.session_state:
        with st.spinner("Loading safety scenario library..."):
            ensure_scenarios_cached(st.session_state)

    with st.sidebar:
        transient_inputs = _render_pwr_operating_sliders()
        _render_reset_defaults_button(_PWR_SLIDER_KEYS, key="pwr_reset_defaults")
        st.divider()
        render_side_reference_panels("PWR", ACTIVE_TRANSIENT)

    st.title("Pressurized Water Reactor")
    render_transient_tab(transient_inputs)


def render_msr_section() -> None:
    """Molten Salt Reactor section — Transient + Lifetime, mirroring the PWR layout."""
    if "msr_active_tab" not in st.session_state:
        st.session_state["msr_active_tab"] = ACTIVE_TRANSIENT

    with st.sidebar:
        _sidebar_section("Simulation mode")
        st.radio(
            "Simulation mode",
            options=list(_MSR_TOK_MODES),
            format_func=lambda mode: _MODE_LABELS[mode],
            key="msr_active_tab",
            label_visibility="collapsed",
        )

        active_tab = st.session_state["msr_active_tab"]

        _sidebar_section("Reactor configuration")
        # Compare-both is transient-only (overlays two short-scale kinetics runs).
        # Lifetime picks a single fuel cycle; drop Compare if it was left selected.
        fuel_cycle_options = [MSR_FUEL_CYCLE_ENRICHED_U, MSR_FUEL_CYCLE_THORIUM]
        if active_tab == ACTIVE_TRANSIENT:
            fuel_cycle_options.append(MSR_FUEL_CYCLE_COMPARE)
        elif st.session_state.get("msr_fuel_cycle") == MSR_FUEL_CYCLE_COMPARE:
            st.session_state["msr_fuel_cycle"] = MSR_FUEL_CYCLE_ENRICHED_U

        fuel_cycle_labels = {
            MSR_FUEL_CYCLE_ENRICHED_U: "Enriched uranium (MSRE)",
            MSR_FUEL_CYCLE_THORIUM: "Thorium breeding cycle",
            MSR_FUEL_CYCLE_COMPARE: "Compare both",
        }
        fuel_cycle_mode = st.radio(
            "Fuel cycle",
            options=fuel_cycle_options,
            format_func=lambda fc: fuel_cycle_labels[fc],
            key="msr_fuel_cycle",
            help=blurb("msr_fuel_cycle"),
        )
        compare_cycles = (
            active_tab == ACTIVE_TRANSIENT and fuel_cycle_mode == MSR_FUEL_CYCLE_COMPARE
        )
        fuel_cycle = (
            MSR_FUEL_CYCLE_ENRICHED_U
            if compare_cycles
            else fuel_cycle_mode
        )
        eta_thermal = st.slider(
            "Power-cycle efficiency", 0.25, 0.50, MSR_DEFAULT_ETA_THERMAL, 0.01,
            key="msr_eta_thermal", help=blurb("msr_eta_thermal"),
        )

        inputs: dict[str, Any] = {
            "fuel_cycle": fuel_cycle,
            "compare_cycles": compare_cycles,
            "eta_thermal": eta_thermal,
        }
        plant_year = 0.0

        if active_tab == ACTIVE_TRANSIENT:
            _sidebar_section("Transient inputs")
            inputs["power_pct"] = st.slider(
                "Power (%)", 0, 100, MSR_DEFAULT_POWER_PCT, key="msr_power_pct",
                help=blurb("msr_power_pct"),
            )
            inputs["flow_pct"] = st.slider(
                "Pump / salt flow (%)", 0, 150, MSR_DEFAULT_FLOW_PCT, key="msr_flow_pct",
                help=blurb("msr_flow_pct"),
            )
            # Defaults to 0 pcm — an undisturbed reactor holding rated power.  Move it
            # off zero to watch the salt's own temperature feedback absorb the step.
            inputs["control_pcm"] = st.slider(
                "Control-rod step", -300, 300, MSR_DEFAULT_CONTROL_PCM, 10,
                key="msr_control_pcm", help=blurb("msr_control_pcm"),
            )
            # Phase 5.6 — one-click self-regulation demo; does NOT change defaults.
            def _msr_demonstrate_self_regulation() -> None:
                st.session_state["msr_control_pcm"] = 100

            st.button(
                "Demonstrate self-regulation",
                key="msr_demo_self_reg",
                use_container_width=True,
                on_click=_msr_demonstrate_self_regulation,
                help=(
                    "Applies a +100 pcm control-rod step so you can watch fuel-salt "
                    "temperature feedback settle the power on its own. Defaults unchanged."
                ),
            )
            inputs["offgas_on"] = st.toggle(
                "Off-gas xenon removal", value=MSR_DEFAULT_OFFGAS_ON, key="msr_offgas",
                help=blurb("msr_offgas"),
            )
        else:
            _sidebar_section("Lifetime parameters")
            plant_year = st.slider(
                "Plant year", 0.0, float(MSR_LIFETIME_YEARS), MSR_DEFAULT_PLANT_YEAR, 0.5,
                key="msr_plant_year", help=blurb("msr_plant_year"),
            )
            # Sustained operating power — the whole 30-yr life is re-run at this power (or
            # at its load-following weekly average), so burnup, fluence, availability and
            # energy all move with it. [M-22j]
            inputs["power_pct"] = st.slider(
                "Sustained power (%)", 20, 100, MSR_DEFAULT_POWER_PCT, 5,
                key="msr_lt_power_pct", help=blurb("msr_lt_power_pct"),
            )
            inputs["flow_pct"] = st.slider(
                "Pump / salt flow (%)", 50, 150, MSR_DEFAULT_FLOW_PCT, 5,
                key="msr_lt_flow_pct", help=blurb("msr_lt_flow_pct"),
            )
            inputs["offgas_on"] = st.toggle(
                "Off-gas xenon removal", value=MSR_DEFAULT_OFFGAS_ON, key="msr_lt_offgas",
                help=blurb("msr_lt_offgas"),
            )

            _sidebar_section("Load following")
            inputs["load_following"] = st.toggle(
                "Follow grid demand", value=MSR_DEFAULT_LOAD_FOLLOWING,
                key="msr_load_following", help=blurb("msr_load_following"),
            )
            if inputs["load_following"]:
                _low = st.slider(
                    "Night-time low (%)",
                    LF_P_LOW_MIN_PCT, LF_P_LOW_MAX_PCT, LF_P_LOW_DEFAULT_PCT, 5,
                    key="msr_lf_low_pct", help=blurb("msr_lf_low_pct"),
                )
                # Night low cannot exceed the daytime peak (same guard as the PWR sidebar).
                inputs["lf_low_pct"] = min(_low, inputs["power_pct"])
                inputs["lf_schedule"] = st.radio(
                    "Manoeuvre schedule",
                    options=[LF_SCHEDULE_WEEKDAY, LF_SCHEDULE_EVERYDAY],
                    format_func=lambda s: {
                        LF_SCHEDULE_WEEKDAY: "Weekdays (baseload weekends)",
                        LF_SCHEDULE_EVERYDAY: "Every day",
                    }[s],
                    key="msr_lf_schedule", help=blurb("msr_lf_schedule"),
                )
                inputs["control_mode"] = st.radio(
                    "Control mode",
                    options=[MSR_CONTROL_SELF_REGULATING, MSR_CONTROL_CONSTANT_T_OUT],
                    format_func=lambda m: {
                        MSR_CONTROL_SELF_REGULATING: "Self-regulating (rods parked)",
                        MSR_CONTROL_CONSTANT_T_OUT: "Hold outlet temperature (MSRE style)",
                    }[m],
                    key="msr_control_mode", help=blurb("msr_control_mode"),
                )

        _render_reset_defaults_button(_MSR_SLIDER_KEYS, key="msr_reset_defaults")

    st.title("Molten Salt Reactor")

    if active_tab == ACTIVE_TRANSIENT:
        render_msr_transient(inputs)
    else:
        render_msr_lifetime(inputs, plant_year)


def _tok_key(base: str, machine_key: str) -> str:
    """
    Per-machine widget key for sliders whose default is a machine reference value.

    Streamlit ignores a widget's ``value=`` default once its ``key`` exists in session_state,
    so a single shared key would carry ITER's 50 MW P_aux across to SPARC (whose reference is
    11 MW) — silently driving SPARC at ~5x its published discharge and reporting ~650 MW
    against its 140 MW anchor (A7). Scoping the key by machine gives each one its own slider
    state, defaulted to its own reference design (§3).
    """
    return f"{base}_{machine_key}"


def render_tokamak_section() -> None:
    """Tokamak (magnetic-confinement fusion) section — Transient + Lifetime."""
    from physics.tokamak.machines import get_machine

    if "tok_active_tab" not in st.session_state:
        st.session_state["tok_active_tab"] = ACTIVE_TRANSIENT

    with st.sidebar:
        _sidebar_section("Simulation mode")
        st.radio(
            "Simulation mode",
            options=list(_MSR_TOK_MODES),
            format_func=lambda mode: _MODE_LABELS[mode],
            key="tok_active_tab",
            label_visibility="collapsed",
        )
        active_tab = st.session_state["tok_active_tab"]

        _sidebar_section("Machine")
        # Compare-both is transient-only. Lifetime re-projects a single machine;
        # drop Compare if it was left selected when switching into Lifetime.
        machine_options = [TOK_MACHINE_ITER, TOK_MACHINE_SPARC]
        if active_tab == ACTIVE_TRANSIENT:
            machine_options.append(TOK_MACHINE_COMPARE)
        elif st.session_state.get("tok_machine") == TOK_MACHINE_COMPARE:
            st.session_state["tok_machine"] = TOK_MACHINE_ITER

        machine_mode = st.radio(
            "Machine",
            options=machine_options,
            format_func=lambda k: {
                TOK_MACHINE_ITER: "ITER",
                TOK_MACHINE_SPARC: "SPARC",
                TOK_MACHINE_COMPARE: "Compare both",
            }[k],
            key="tok_machine",
            help=blurb("tok_machine"),
            label_visibility="collapsed",
        )
        compare = (
            active_tab == ACTIVE_TRANSIENT and machine_mode == TOK_MACHINE_COMPARE
        )
        machine_key = TOK_MACHINE_ITER if compare else machine_mode
        m = get_machine(machine_key)

        _sidebar_section("Reactor configuration")
        eta_electric = st.slider(
            "Power-cycle efficiency", 0.20, 0.50, TOK_DEFAULT_ETA_ELECTRIC, 0.01,
            key="tok_eta_electric", help=blurb("tok_eta_electric"),
        )

        inputs: dict[str, Any] = {
            "machine": machine_key,
            "compare_machines": compare,
            "eta_electric": eta_electric,
        }
        plant_year = 0.0

        if active_tab == ACTIVE_TRANSIENT:
            # Defaults are each machine's published reference design at H98 = 1.0.
            _sidebar_section("Operating point")
            inputs["P_aux_MW"] = st.slider(
                "Auxiliary heating [MW]", 1.0, 150.0, float(m.P_aux_ref), 1.0,
                key=_tok_key("tok_paux", machine_key), help=blurb("tok_paux"),
            )
            inputs["f_G"] = st.slider(
                "Plasma density", 0.10, 1.15, float(m.fG_ref), 0.01,
                key=_tok_key("tok_fg", machine_key), help=blurb("tok_fg"),
            )
            inputs["H98"] = st.slider(
                "Confinement quality", 0.5, 1.5, TOK_DEFAULT_H98, 0.05,
                key="tok_h98", help=blurb("tok_h98"),
            )
            inputs["Z_eff"] = st.slider(
                "Impurity level", 1.0, 3.0, float(m.Zeff_ref), 0.1,
                key=_tok_key("tok_zeff", machine_key), help=blurb("tok_zeff"),
            )
            if compare:
                inputs["Ip_frac"] = st.slider(
                    "Plasma current [% of design]", 40, 140, TOK_DEFAULT_IP_FRAC_PCT, 5,
                    key="tok_ip_frac", help=blurb("tok_ip"),
                ) / 100.0
                inputs["B0_frac"] = st.slider(
                    "Magnetic field [% of design]", 60, 130, TOK_DEFAULT_B0_FRAC_PCT, 5,
                    key="tok_b0_frac", help=blurb("tok_b0"),
                ) / 100.0
            else:
                inputs["Ip"] = st.slider(
                    "Plasma current [MA]",
                    round(0.4 * m.Ip, 1), round(1.4 * m.Ip, 1), float(m.Ip), 0.1,
                    key=_tok_key("tok_ip", machine_key), help=blurb("tok_ip"),
                )
                inputs["B0"] = st.slider(
                    "Magnetic field [T]",
                    round(0.6 * m.B0, 1), round(1.3 * m.B0, 1), float(m.B0), 0.1,
                    key=_tok_key("tok_b0", machine_key), help=blurb("tok_b0"),
                )
        else:
            _sidebar_section("Lifetime parameters")
            plant_year = st.slider(
                "Plant year", 0.0, float(TOK_LIFETIME_YEARS), TOK_DEFAULT_PLANT_YEAR, 0.5,
                key="tok_plant_year", help=blurb("tok_plant_year"),
            )
            inputs["TBR"] = st.slider(
                "Tritium breeding ratio", 0.90, 1.30, TOK_DEFAULT_TBR, 0.01,
                key="tok_tbr", help=blurb("tok_tbr"),
            )

            _sidebar_section("Sustained flat-top")
            inputs["lt_P_aux_MW"] = st.slider(
                "Auxiliary heating [MW]", 1.0, 150.0, float(m.P_aux_ref), 1.0,
                key=_tok_key("tok_lt_paux", machine_key), help=blurb("tok_lt_paux"),
            )
            inputs["lt_f_G"] = st.slider(
                "Plasma density", 0.10, 1.15, float(m.fG_ref), 0.01,
                key=_tok_key("tok_lt_fg", machine_key), help=blurb("tok_lt_fg"),
            )
            inputs["lt_H98"] = st.slider(
                "Confinement quality", 0.5, 1.5, TOK_DEFAULT_H98, 0.05,
                key="tok_lt_h98", help=blurb("tok_lt_h98"),
            )

        _render_reset_defaults_button(_TOK_SLIDER_KEYS, key="tok_reset_defaults")

    st.title("Tokamak — Magnetic-Confinement Fusion")

    if active_tab == ACTIVE_TRANSIENT:
        render_tokamak_transient(inputs)
    else:
        render_tokamak_lifetime(inputs, plant_year)


def route_active_reactor(active_reactor: str) -> None:
    """Dispatch the main pane for the selected reactor (or Compare / Helion)."""
    if active_reactor == REACTOR_COMPARE:
        st.title("Four Reactors, Side by Side")
        render_reactor_comparison()
    elif active_reactor == REACTOR_HELION:
        st.title("Helion Field-Reversed Configuration")
        render_helion_panel(include_sidebar=True)
    elif active_reactor == REACTOR_MSR:
        render_msr_section()
    elif active_reactor == REACTOR_TOKAMAK:
        render_tokamak_section()
    else:
        # Default / PWR
        _ = REACTOR_PWR  # explicit family for readability
        render_pwr_section()


def ensure_session_defaults() -> None:
    """Initialize session keys used by routing (home view + active reactor)."""
    if "app_view" not in st.session_state:
        st.session_state["app_view"] = VIEW_HOME
    if "active_reactor" not in st.session_state:
        st.session_state["active_reactor"] = REACTOR_PWR


def render_home_or_stop() -> bool:
    """
    If on the homepage, render it and return True (caller should stop).
    Otherwise return False.
    """
    if st.session_state["app_view"] == VIEW_HOME:
        render_homepage()
        return True
    return False
