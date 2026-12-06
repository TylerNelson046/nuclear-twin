# app.py — Streamlit entry point only. No physics here.

from __future__ import annotations

import importlib
from typing import Any

import config as _config

importlib.reload(_config)

import streamlit as st

from cache.baseline import ensure_baseline_pwr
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
    PWR_DEFAULT_LOAD_FOLLOWING,
    PWR_DEFAULT_PLANT_YEAR,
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
from ui.reactor_comparison import render_reactor_comparison
from ui.reactor_selector import (
    REACTOR_COMPARE,
    REACTOR_HELION,
    REACTOR_MSR,
    REACTOR_PWR,
    REACTOR_TOKAMAK,
    render_reactor_selector,
)
from ui.msr_dashboard import (
    render_msr_lifetime,
    render_msr_transient,
)
from ui.tokamak_dashboard import render_tokamak_lifetime, render_tokamak_transient
from ui.lifetime import (
    lf_effective_power_pct,
    recommended_operating_boron,
    render_lifetime_tab,
)
from ui.transient import render_transient_tab
from ui.theme import inject_dark_theme

ACTIVE_TRANSIENT = "transient"
ACTIVE_LIFETIME = "lifetime"
_PWR_MODES = (ACTIVE_TRANSIENT, ACTIVE_LIFETIME)
_PWR_MODE_LABELS: dict[str, str] = {
    ACTIVE_TRANSIENT: "Transient",
    ACTIVE_LIFETIME: "Lifetime",
}


def _sidebar_section(title: str) -> None:
    """Bold sidebar section heading without a panel-card box."""
    st.markdown(f'<p class="sidebar-section-label">{title}:</p>', unsafe_allow_html=True)


# ─────────────────────────────────────────────────────────────────────────────
# "Restore default sliders" — per-reactor reset to the config.py operating point
# ─────────────────────────────────────────────────────────────────────────────
#
# Every widget key a section owns.  Deleting a key drops Streamlit back to the
# widget's `value=` argument, which is the config.py default — so this list is
# the ONLY thing that has to stay in step with the sidebar, never a second copy
# of the values themselves.
#
# Deliberately NOT reset: "Simulation mode" (Transient/Lifetime), MSR "Fuel cycle"
# and tokamak "Machine".  Those choose what you are looking at, not how the plant
# is set; snapping a user off the SPARC page while they are reading it would be a
# surprise, not a reset.  Tokamak operating sliders are per-machine keyed (see
# _tok_key), so both machines' copies are cleared.

_PWR_SLIDER_KEYS: tuple[str, ...] = (
    "pwr_eta_thermal", "power_pct", "rod_insertion_pct", "pwr_boron_ppm",
    "coolant_flow_pct", "plant_year",
    "pwr_load_following", "pwr_lf_low_pct", "pwr_lf_schedule",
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


def _clear_slider_keys(keys: tuple[str, ...]) -> None:
    """Drop widget state so the next run rebuilds each widget at its config default."""
    for key in keys:
        st.session_state.pop(key, None)


def _render_reset_defaults_button(keys: tuple[str, ...], *, key: str) -> None:
    """
    "Restore default sliders" control for one reactor section.

    Runs as an on_click callback, not inline: callbacks fire before the script
    re-executes, so session_state is cleared while no widget has been instantiated
    yet.  Clearing inline would hit Streamlit's "cannot be modified after the
    widget is instantiated" guard for every slider rendered above the button.
    """
    st.button(
        "↺ Restore default sliders",
        key=key,
        use_container_width=True,
        on_click=_clear_slider_keys,
        args=(keys,),
        help=blurb("reset_default_sliders"),
    )


def _render_pwr_lifetime_sliders() -> dict[str, Any]:
    """
    Lifetime-mode operating inputs: sustained baseload power, cycle efficiency, flow.

    Boron and control rods are deliberately NOT user controls here.  Over a fuel
    cycle the soluble boron is the *dependent* variable operators dilute along the
    letdown curve to hold criticality, and control rods run withdrawn at power;
    both are derived from the operating point and shown as read-outs in the main
    panel (Boron KPI + fuel-cycle letdown chart), never held constant as a slider.
    """
    _sidebar_section("Reactor configuration")
    eta_thermal = st.slider(
        "Power Cycle Efficiency", 0.25, 0.50, PWR_DEFAULT_ETA_THERMAL, 0.01,
        key="pwr_eta_thermal",
        help=blurb("pwr_eta_thermal"),
    )

    _sidebar_section("Grid operation")
    load_following = st.toggle(
        "Load following", value=PWR_DEFAULT_LOAD_FOLLOWING, key="pwr_load_following",
        help=blurb("pwr_load_following"),
    )

    _sidebar_section("Operating inputs")
    power_pct = st.slider(
        "Daytime peak power (%)" if load_following else "Power (%)",
        0, 100, PWR_DEFAULT_POWER_PCT, key="power_pct", help=blurb("power_pct"),
    )

    lf_low_pct = LF_P_LOW_DEFAULT_PCT
    lf_schedule = LF_SCHEDULE_WEEKDAY
    if load_following:
        lf_low_pct = st.slider(
            "Night-time low power (%)",
            LF_P_LOW_MIN_PCT, LF_P_LOW_MAX_PCT, LF_P_LOW_DEFAULT_PCT,
            key="pwr_lf_low_pct", help=blurb("pwr_lf_low_pct"),
        )
        lf_low_pct = min(lf_low_pct, power_pct)   # night low cannot exceed the peak
        lf_schedule = st.radio(
            "Manoeuvre schedule",
            options=[LF_SCHEDULE_WEEKDAY, LF_SCHEDULE_EVERYDAY],
            format_func=lambda s: {
                LF_SCHEDULE_WEEKDAY: "Weekdays (5/7)",
                LF_SCHEDULE_EVERYDAY: "Every day (7/7)",
            }[s],
            key="pwr_lf_schedule", help=blurb("pwr_lf_schedule"),
        )
        eff_pct = lf_effective_power_pct(power_pct, lf_low_pct, lf_schedule, True)
        st.caption(
            f"12-3-6-3 cycle · weekly-average **{eff_pct:.0f}%** power "
            f"(daily {lf_low_pct}%↔{power_pct}%)"
        )

    coolant_flow_pct = st.slider(
        "Coolant flow (%)", 0, 100, PWR_DEFAULT_COOLANT_FLOW_PCT, key="coolant_flow_pct",
        help=blurb("coolant_flow_pct"),
    )
    return {
        "power_pct":          power_pct,
        "rod_insertion_pct":  0,        # rods withdrawn at power (derived, not a control)
        "boron_ppm":          None,     # derived critical letdown — filled by caller
        "coolant_flow_pct":   coolant_flow_pct,
        "eta_thermal":        eta_thermal,
        "load_following":     load_following,
        "lf_low_pct":         lf_low_pct,
        "lf_schedule":        lf_schedule,
    }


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
        "power_pct":          power_pct,
        "rod_insertion_pct":  rod_insertion_pct,
        "boron_ppm":          boron_ppm,
        "coolant_flow_pct":   coolant_flow_pct,
        "eta_thermal":        eta_thermal,
    }


def _go_home() -> None:
    st.session_state["app_view"] = VIEW_HOME


def _render_sidebar_nav() -> str:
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


def _render_pwr_section() -> None:
    if "active_tab" not in st.session_state:
        st.session_state["active_tab"] = ACTIVE_TRANSIENT

    if "pwr_baseline" not in st.session_state:
        with st.spinner("Computing 60-year baseline..."):
            ensure_baseline_pwr(st.session_state, key="pwr_baseline")

    if "scenario_cache" not in st.session_state:
        with st.spinner("Loading safety scenario library..."):
            ensure_scenarios_cached(st.session_state)

    baseline_pwr: dict[str, Any] = st.session_state["pwr_baseline"]

    with st.sidebar:
        _sidebar_section("Simulation mode")
        st.radio(
            "Simulation mode",
            options=list(_PWR_MODES),
            format_func=lambda mode: _PWR_MODE_LABELS[mode],
            key="active_tab",
            label_visibility="collapsed",
        )

        transient_inputs: dict[str, Any] = {}
        plant_year = 0.0
        active_tab = st.session_state["active_tab"]

        if active_tab == ACTIVE_TRANSIENT:
            transient_inputs = _render_pwr_operating_sliders()
        elif active_tab == ACTIVE_LIFETIME:
            _sidebar_section("Lifetime parameters")
            plant_year = st.slider(
                "Plant year",
                min_value=0.0,
                max_value=60.0,
                value=PWR_DEFAULT_PLANT_YEAR,
                step=0.25,
                key="plant_year",
                help=blurb("plant_year"),
            )
            transient_inputs = _render_pwr_lifetime_sliders()
            # Boron is DERIVED, not a control: the critical letdown that holds k=1 at
            # this plant year / power / flow (rods withdrawn).  Under load following the
            # letdown tracks the *weekly-average* power (same operating point the tab ages),
            # so the Boron KPI and fuel-cycle chart stay on one curve.
            _lf_on = bool(transient_inputs.get("load_following", False))
            _eff_pct = lf_effective_power_pct(
                transient_inputs["power_pct"],
                transient_inputs.get("lf_low_pct", LF_P_LOW_DEFAULT_PCT),
                transient_inputs.get("lf_schedule", LF_SCHEDULE_WEEKDAY),
                _lf_on,
            )
            b_crit = recommended_operating_boron(
                baseline_pwr,
                plant_year,
                power_pct=int(round(_eff_pct)),
                rod_insertion_pct=0,
                coolant_flow_pct=int(transient_inputs["coolant_flow_pct"]),
            )
            transient_inputs["boron_ppm"] = float(b_crit) if b_crit is not None else 0.0

        _render_reset_defaults_button(_PWR_SLIDER_KEYS, key="pwr_reset_defaults")

        st.divider()
        _view_section = ACTIVE_TRANSIENT if active_tab == ACTIVE_TRANSIENT else ACTIVE_LIFETIME
        render_side_reference_panels("PWR", _view_section)

    st.title("Pressurized Water Reactor")

    if active_tab == ACTIVE_TRANSIENT:
        render_transient_tab(transient_inputs)
    else:
        render_lifetime_tab(baseline_pwr, plant_year, transient_inputs)


def _render_msr_section() -> None:
    """Molten Salt Reactor section — Transient + Lifetime, mirroring the PWR layout."""
    if "msr_active_tab" not in st.session_state:
        st.session_state["msr_active_tab"] = ACTIVE_TRANSIENT

    with st.sidebar:
        _sidebar_section("Simulation mode")
        st.radio(
            "Simulation mode",
            options=list(_PWR_MODES),
            format_func=lambda mode: _PWR_MODE_LABELS[mode],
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


def _render_tokamak_section() -> None:
    """Tokamak (magnetic-confinement fusion) section — Transient + Lifetime, PWR/MSR layout."""
    from physics.tokamak.machines import get_machine

    if "tok_active_tab" not in st.session_state:
        st.session_state["tok_active_tab"] = ACTIVE_TRANSIENT

    with st.sidebar:
        _sidebar_section("Simulation mode")
        st.radio(
            "Simulation mode",
            options=list(_PWR_MODES),
            format_func=lambda mode: _PWR_MODE_LABELS[mode],
            key="tok_active_tab",
            label_visibility="collapsed",
        )
        active_tab = st.session_state["tok_active_tab"]

        _sidebar_section("Machine")
        # Compare-both is transient-only (overlays two short-scale runs at one operating
        # point). Lifetime re-projects a single machine's whole life; drop Compare if it
        # was left selected when switching into Lifetime.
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
            # Defaults are each machine's published reference design (P_aux_ref, fG_ref,
            # Zeff_ref, Ip, B0) at H98 = 1.0 — the most fusion power that machine can
            # actually hold, and the point that reproduces its published anchors
            # (ITER 465 MW / Q≈9.3, SPARC 114 MW / Q≈10.4), inside the [T-3]/[T-4]/[T-5] box.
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
                # Absolute MA/T ranges do not overlap (ITER ~15 MA / 5.3 T vs SPARC
                # ~8.7 MA / 12.2 T). A shared fraction of each machine's design value
                # keeps both levers available and moves both machines together.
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
            # Capacity factor is NOT a slider — [T-16] makes it a DERIVED KPI (availability ×
            # flat-top duty), the same way the PWR/MSR lifetime tabs derive it from the run.
            # It appears in the snapshot strip and the Plant-availability chart, not here.

            # Sustained flat-top discharge — the whole life is re-projected at this operating
            # point, so P_fus, neutron wall loading and every aging channel move with it.
            # The tokamak's equivalent of the PWR/MSR "sustained power" slider.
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


st.set_page_config(
    page_title="Nuclear Reactor Digital Twin",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_dark_theme()

if "app_view" not in st.session_state:
    st.session_state["app_view"] = VIEW_HOME

if "active_reactor" not in st.session_state:
    st.session_state["active_reactor"] = REACTOR_PWR

if st.session_state["app_view"] == VIEW_HOME:
    render_homepage()
    st.stop()

with st.sidebar:
    active_reactor = _render_sidebar_nav()

if active_reactor == REACTOR_COMPARE:
    st.title("Four Reactors, Side by Side")
    render_reactor_comparison()
elif active_reactor == REACTOR_HELION:
    st.title("Helion Field-Reversed Configuration")
    render_helion_panel(include_sidebar=True)
elif active_reactor == REACTOR_MSR:
    _render_msr_section()
elif active_reactor == REACTOR_TOKAMAK:
    _render_tokamak_section()
else:
    _render_pwr_section()
