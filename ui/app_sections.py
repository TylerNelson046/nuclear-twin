# ui/app_sections.py — Sidebar construction and per-reactor section routers.
#
# Moved out of app.py in Refinement Phase 4 so the entry point stays thin.
# No physics here — only Streamlit widgets and calls into ui/* dashboards.

from __future__ import annotations

from typing import Any

import streamlit as st

from ui.slider_help import ranged_slider

from cache.scenarios import ensure_scenarios_cached
from config import (
    MSR_DEFAULT_CONTROL_PCM,
    MSR_DEFAULT_ETA_THERMAL,
    MSR_DEFAULT_FLOW_PCT,
    MSR_DEFAULT_OFFGAS_ON,
    MSR_DEFAULT_POWER_PCT,
    MSR_FUEL_CYCLE_COMPARE,
    MSR_FUEL_CYCLE_ENRICHED_U,
    MSR_FUEL_CYCLE_THORIUM,
    PWR_DEFAULT_BORON_PPM,
    PWR_DEFAULT_COOLANT_FLOW_PCT,
    PWR_DEFAULT_ETA_THERMAL,
    PWR_DEFAULT_POWER_PCT,
    PWR_DEFAULT_ROD_INSERTION_PCT,
    TOK_COMPARE_FG_FRAC_PCT_MAX,
    TOK_DEFAULT_B0_FRAC_PCT,
    TOK_DEFAULT_ETA_ELECTRIC,
    TOK_DEFAULT_FG_FRAC_PCT,
    TOK_DEFAULT_H98,
    TOK_DEFAULT_IP_FRAC_PCT,
    TOK_DEFAULT_PAUX_FRAC_PCT,
    TOK_DEFAULT_ZEFF_FRAC_PCT,
    TOK_MACHINE_COMPARE,
    TOK_MACHINE_ITER,
    TOK_MACHINE_SPARC,
    TOK_MACHINES,
)
from ui.helion_panel import render_helion_panel
from ui.homepage import VIEW_HOME, VIEW_MODELS, open_models_view, render_homepage
from ui.info_blurbs import blurb
from ui.layout import render_side_reference_panels
from ui.models_validation import render_models_validation
from ui.msr_dashboard import render_msr_transient
from ui.pwr_live import pause_live_plant_if_present, render_pwr_live_plant
from ui.reactor_comparison import render_reactor_comparison
from ui.reactor_selector import (
    REACTOR_COMPARE,
    REACTOR_HELION,
    REACTOR_MSR,
    REACTOR_PWR,
    REACTOR_TOKAMAK,
    render_reactor_selector,
)
from ui.tokamak_dashboard import render_tokamak_transient
from ui.transient import render_transient_tab

ACTIVE_TRANSIENT = "transient"
PWR_VIEW_LIVE = "live"
PWR_VIEW_SNAPSHOT = "snapshot"

# Widget keys cleared by "Restore default sliders". Deliberately NOT reset:
# Simulation mode, MSR fuel cycle, tokamak machine (view selectors, not setpoints).

_PWR_SLIDER_KEYS: tuple[str, ...] = (
    "pwr_eta_thermal", "power_pct", "rod_insertion_pct", "pwr_boron_ppm",
    "coolant_flow_pct",
)

_MSR_SLIDER_KEYS: tuple[str, ...] = (
    "msr_eta_thermal", "msr_power_pct", "msr_flow_pct", "msr_control_pcm", "msr_offgas",
)

_TOK_SLIDER_KEYS: tuple[str, ...] = (
    "tok_eta_electric", "tok_h98",
    "tok_ip_frac", "tok_b0_frac",
    "tok_paux_frac", "tok_fg_frac", "tok_zeff_frac",
) + tuple(
    f"{base}_{machine}"
    for machine in (TOK_MACHINE_ITER, TOK_MACHINE_SPARC)
    for base in ("tok_paux", "tok_fg", "tok_zeff", "tok_ip", "tok_b0")
)


def _sidebar_section(title: str) -> None:
    """Bold sidebar section heading without a panel-card box."""
    st.markdown(f'<p class="sidebar-section-label">{title}:</p>', unsafe_allow_html=True)


def _efficiency_pct_slider(
    label: str,
    *,
    lo_frac: float,
    hi_frac: float,
    default_frac: float,
    key: str,
    help: str | None = None,
) -> float:
    """Sidebar efficiency slider labelled in %; returns dimensionless fraction.

    Migrates legacy session values stored as 0–1 fractions so AppTests and old
    sessions keep working after the R5 % labelling change.
    """
    raw = st.session_state.get(key, default_frac)
    try:
        raw_f = float(raw)
    except (TypeError, ValueError):
        raw_f = float(default_frac)
    if raw_f <= 1.0:
        st.session_state[key] = int(round(raw_f * 100.0))
    pct = ranged_slider(
        label,
        int(round(lo_frac * 100.0)),
        int(round(hi_frac * 100.0)),
        None,  # default comes from the session_state value set above (no value= + Session-State warning)
        1,
        key=key,
        help=help,
        format="%d%%",
    )
    return float(pct) / 100.0


def _clear_pwr_transient_overlay() -> None:
    """
    Drop all derived PWR scenario / transient state on family switch (repair-a / A5).

    Clearing only active_scenario_key left last_transient_sol in place, so
    SBO → MSR → PWR could replot a 3600 s scenario under \"Operating snapshot\".
    """
    for k in (
        "active_scenario_key",
        "active_scenario",
        "pending_scenario",
        "scenario_end_state",
        "scenario_cache_active",
        "last_transient_ode_fp",
        "last_transient_sol",
        "last_transient_meta",
        "last_transient_inputs",
        "pwr_solve_failed",
    ):
        st.session_state.pop(k, None)


# Fixed (non machine-scoped) widget defaults. Machine-scoped tokamak keys are
# written explicitly from TOK_MACHINES refs (Phase E — never pop).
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
    "tok_eta_electric": TOK_DEFAULT_ETA_ELECTRIC,
    "tok_h98": TOK_DEFAULT_H98,
    "tok_ip_frac": TOK_DEFAULT_IP_FRAC_PCT,
    "tok_b0_frac": TOK_DEFAULT_B0_FRAC_PCT,
    "tok_paux_frac": TOK_DEFAULT_PAUX_FRAC_PCT,
    "tok_fg_frac": TOK_DEFAULT_FG_FRAC_PCT,
    "tok_zeff_frac": TOK_DEFAULT_ZEFF_FRAC_PCT,
}

# Per-machine absolute slider bases → TOK_MACHINES field names.
_TOK_MACHINE_DEFAULT_FIELDS: dict[str, str] = {
    "tok_paux": "P_aux_ref",
    "tok_fg": "fG_ref",
    "tok_zeff": "Zeff_ref",
    "tok_ip": "Ip",
    "tok_b0": "B0",
}


def _tok_machine_default_value(key: str) -> float | None:
    """Return the TOK_MACHINES reference for a per-machine slider key, or None."""
    for base, field in _TOK_MACHINE_DEFAULT_FIELDS.items():
        prefix = f"{base}_"
        if key.startswith(prefix):
            machine = key[len(prefix):]
            if machine in TOK_MACHINES:
                return float(TOK_MACHINES[machine][field])
    return None


def _reset_sliders_to_defaults(keys: tuple[str, ...]) -> None:
    """
    Restore widget values before the next render (Phase 5.10 / Phase E).

    Known keys are written to their config defaults so Streamlit sliders show
    those values on the next run. Machine-scoped tokamak keys are written
    explicitly from TOK_MACHINES refs (not popped). Compare % of design fracs
    are written to 100 when present. Also clears any PWR safety-scenario
    overlay so KPIs follow the restored sliders.
    """
    for key in keys:
        if key in _SLIDER_DEFAULTS:
            st.session_state[key] = _SLIDER_DEFAULTS[key]
            continue
        tok_val = _tok_machine_default_value(key)
        if tok_val is not None:
            st.session_state[key] = tok_val
            continue
        st.session_state.pop(key, None)

    # Compare frac defaults — write when the key exists (even if not in ``keys``).
    for frac_key, default in (
        ("tok_paux_frac", TOK_DEFAULT_PAUX_FRAC_PCT),
        ("tok_fg_frac", TOK_DEFAULT_FG_FRAC_PCT),
        ("tok_zeff_frac", TOK_DEFAULT_ZEFF_FRAC_PCT),
        ("tok_ip_frac", TOK_DEFAULT_IP_FRAC_PCT),
        ("tok_b0_frac", TOK_DEFAULT_B0_FRAC_PCT),
    ):
        if frac_key in st.session_state or frac_key in keys:
            st.session_state[frac_key] = default

    # Drop scenario overlay and ALL derived ODE / KPI state so Transient
    # recomputes purely from the restored slider inputs (R1.2).
    st.session_state.pop("active_scenario_key", None)
    st.session_state.pop("active_scenario", None)
    st.session_state.pop("pending_scenario", None)
    st.session_state.pop("last_transient_ode_fp", None)
    st.session_state.pop("last_transient_sol", None)
    st.session_state.pop("last_transient_meta", None)
    st.session_state.pop("last_transient_inputs", None)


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
    eta_thermal = _efficiency_pct_slider(
        "Power-cycle efficiency [%]",
        lo_frac=0.25, hi_frac=0.50, default_frac=PWR_DEFAULT_ETA_THERMAL,
        key="pwr_eta_thermal", help=blurb("pwr_eta_thermal"),
    )

    _sidebar_section("Operating inputs")
    power_pct = ranged_slider(
        "Power [%]", 0, 100, PWR_DEFAULT_POWER_PCT, key="power_pct", help=blurb("power_pct"),
    )
    rod_insertion_pct = ranged_slider(
        "Rod insertion [%]", 0, 100, PWR_DEFAULT_ROD_INSERTION_PCT, step=1,
        key="rod_insertion_pct", help=blurb("rod_insertion"),
    )
    boron_ppm = ranged_slider(
        "Boron [ppm]", 0, 2000, PWR_DEFAULT_BORON_PPM, key="pwr_boron_ppm",
        help=blurb("boron_ppm"),
    )
    coolant_flow_pct = ranged_slider(
        "Coolant flow [%]", 0, 100, PWR_DEFAULT_COOLANT_FLOW_PCT, key="coolant_flow_pct",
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
    pause_live_plant_if_present()
    st.session_state["app_view"] = VIEW_HOME


def _open_models_from_sidebar() -> None:
    pause_live_plant_if_present()
    open_models_view()


def reset_full_session() -> None:
    """Clear EVERY session key (all reactor families, Live Plant, scenarios, levers) to first load.

    PWR Live Plant Restore only resets the Live Plant; this is the one control that also clears
    MSR / Tokamak / Helion slider state, scenario selection and cached baselines (Phase F).
    Runs as a button callback, so the following rerun starts from ``ensure_session_defaults``.
    """
    st.session_state.clear()


def render_session_reset(*, key: str) -> None:
    """Full-session reset button (reachable from the homepage and from every reactor sidebar)."""
    st.button(
        "↺ Reset session",
        key=key,
        on_click=reset_full_session,
        use_container_width=True,
        help=(
            "Clear all sliders, scenario selections, levers and Live Plant state for every "
            "reactor and return to the homepage. (PWR Live Plant ‘Restore’ only resets the Live Plant.)"
        ),
    )


def render_sidebar_nav() -> str:
    """Home control and reactor switcher. Returns active reactor label."""
    if st.button("← Home", key="nav_home", use_container_width=True):
        _go_home()
        st.rerun()
    render_session_reset(key="nav_reset_session")
    st.button(
        "Models & Validation", key="nav_models", use_container_width=True,
        on_click=_open_models_from_sidebar,
    )
    st.divider()
    active_reactor = render_reactor_selector()
    if st.session_state.get("app_view") != active_reactor:
        st.session_state["app_view"] = active_reactor
    st.divider()
    return active_reactor


def render_pwr_section() -> None:
    """PWR section — Live Plant sandbox (first view) + unchanged Snapshot & Scenarios."""
    st.session_state["active_tab"] = ACTIVE_TRANSIENT

    st.title("Pressurized Water Reactor")
    pwr_view = st.radio(
        "PWR view",
        options=[PWR_VIEW_LIVE, PWR_VIEW_SNAPSHOT],
        format_func=lambda v: {
            PWR_VIEW_LIVE: "Live Plant",
            PWR_VIEW_SNAPSHOT: "Snapshot & Scenarios",
        }[v],
        horizontal=True,
        key="pwr_view_mode",
        label_visibility="collapsed",
    )

    if pwr_view == PWR_VIEW_LIVE:
        render_pwr_live_plant()
        return

    # Switching to Snapshot & Scenarios preserves and pauses Live Plant state.
    pause_live_plant_if_present()

    if "scenario_cache" not in st.session_state:
        with st.spinner("Loading safety scenario library..."):
            ensure_scenarios_cached(st.session_state)

    with st.sidebar:
        transient_inputs = _render_pwr_operating_sliders()
        _render_reset_defaults_button(_PWR_SLIDER_KEYS, key="pwr_reset_defaults")
        st.divider()
        render_side_reference_panels("PWR", ACTIVE_TRANSIENT)

    render_transient_tab(transient_inputs)


def render_msr_section() -> None:
    """Molten Salt Reactor section — Transient only (Phase 6.4: lifetime cut)."""
    st.session_state["msr_active_tab"] = ACTIVE_TRANSIENT

    with st.sidebar:
        _sidebar_section("Reactor configuration")
        fuel_cycle_options = [
            MSR_FUEL_CYCLE_ENRICHED_U,
            MSR_FUEL_CYCLE_THORIUM,
            MSR_FUEL_CYCLE_COMPARE,
        ]
        fuel_cycle_labels = {
            MSR_FUEL_CYCLE_ENRICHED_U: "Enriched uranium (MSRE)",
            MSR_FUEL_CYCLE_THORIUM: "Thorium (U-233 kinetics)",
            MSR_FUEL_CYCLE_COMPARE: "Compare both",
        }
        fuel_cycle_mode = st.radio(
            "Fuel cycle",
            options=fuel_cycle_options,
            format_func=lambda fc: fuel_cycle_labels[fc],
            key="msr_fuel_cycle",
            help=blurb("msr_fuel_cycle"),
        )
        compare_cycles = fuel_cycle_mode == MSR_FUEL_CYCLE_COMPARE
        fuel_cycle = (
            MSR_FUEL_CYCLE_ENRICHED_U if compare_cycles else fuel_cycle_mode
        )
        eta_thermal = _efficiency_pct_slider(
            "Power-cycle efficiency [%]",
            lo_frac=0.25, hi_frac=0.50, default_frac=MSR_DEFAULT_ETA_THERMAL,
            key="msr_eta_thermal", help=blurb("msr_eta_thermal"),
        )

        inputs: dict[str, Any] = {
            "fuel_cycle": fuel_cycle,
            "compare_cycles": compare_cycles,
            "eta_thermal": eta_thermal,
        }

        _sidebar_section("Operating point")
        inputs["power_pct"] = ranged_slider(
            "Power [%]", 0, 100, MSR_DEFAULT_POWER_PCT, key="msr_power_pct",
            help=blurb("msr_power_pct"),
        )
        inputs["flow_pct"] = ranged_slider(
            "Pump / salt flow [%]", 0, 150, MSR_DEFAULT_FLOW_PCT, key="msr_flow_pct",
            help=blurb("msr_flow_pct"),
        )
        inputs["control_pcm"] = ranged_slider(
            "Control-rod step [pcm]", -300, 300, MSR_DEFAULT_CONTROL_PCM, 10,
            key="msr_control_pcm", help=blurb("msr_control_pcm"),
        )

        def _msr_demonstrate_self_regulation() -> None:
            st.session_state["msr_control_pcm"] = 100
            st.session_state["msr_demo_self_reg_flash"] = True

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
        inputs["demo_flash"] = bool(st.session_state.pop("msr_demo_self_reg_flash", False))

        _render_reset_defaults_button(_MSR_SLIDER_KEYS, key="msr_reset_defaults")

    st.title("Molten Salt Reactor")
    render_msr_transient(inputs)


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
    """Tokamak discharge view only (Phase 6.2) — lifetime / component-life UI cut."""
    from physics.tokamak.machines import get_machine

    st.session_state["tok_active_tab"] = ACTIVE_TRANSIENT

    with st.sidebar:
        _sidebar_section("Machine")
        machine_options = [TOK_MACHINE_ITER, TOK_MACHINE_SPARC, TOK_MACHINE_COMPARE]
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
        compare = machine_mode == TOK_MACHINE_COMPARE
        machine_key = TOK_MACHINE_ITER if compare else machine_mode
        m = get_machine(machine_key)

        _sidebar_section("Reactor configuration")
        eta_electric = _efficiency_pct_slider(
            "Power-cycle efficiency [%]",
            lo_frac=0.20, hi_frac=0.50, default_frac=TOK_DEFAULT_ETA_ELECTRIC,
            key="tok_eta_electric", help=blurb("tok_eta_electric"),
        )

        inputs: dict[str, Any] = {
            "machine": machine_key,
            "compare_machines": compare,
            "eta_electric": eta_electric,
        }

        _sidebar_section("Operating point")
        inputs["H98"] = ranged_slider(
            "Confinement quality H98 [—]", 0.5, 1.5, TOK_DEFAULT_H98, 0.05,
            key="tok_h98", help=blurb("tok_h98"),
        )
        if compare:
            # Phase E: Compare uses % of each machine's design for aux / f_G / Z_eff /
            # Ip / B0 so SPARC keeps its own refs at 100% (not ITER absolutes).
            inputs["P_aux_frac"] = ranged_slider(
                "Auxiliary heating [% of design]", 10, 300, TOK_DEFAULT_PAUX_FRAC_PCT, 5,
                key="tok_paux_frac", help=blurb("tok_paux"),
            ) / 100.0
            # f_G % high enough that Greenwald can still be crossed on SPARC (ref 0.37).
            inputs["f_G_frac"] = ranged_slider(
                "Plasma density f_G [% of design]",
                20, TOK_COMPARE_FG_FRAC_PCT_MAX, TOK_DEFAULT_FG_FRAC_PCT, 5,
                key="tok_fg_frac", help=blurb("tok_fg"),
            ) / 100.0
            inputs["Z_eff_frac"] = ranged_slider(
                "Impurity level Z_eff [% of design]", 50, 200, TOK_DEFAULT_ZEFF_FRAC_PCT, 5,
                key="tok_zeff_frac", help=blurb("tok_zeff"),
            ) / 100.0
            inputs["Ip_frac"] = ranged_slider(
                "Plasma current [% of design]", 40, 140, TOK_DEFAULT_IP_FRAC_PCT, 5,
                key="tok_ip_frac", help=blurb("tok_ip"),
            ) / 100.0
            inputs["B0_frac"] = ranged_slider(
                "Magnetic field [% of design]", 60, 130, TOK_DEFAULT_B0_FRAC_PCT, 5,
                key="tok_b0_frac", help=blurb("tok_b0"),
            ) / 100.0
        else:
            inputs["P_aux_MW"] = ranged_slider(
                "Auxiliary heating [MW]", 1.0, 150.0, float(m.P_aux_ref), 1.0,
                key=_tok_key("tok_paux", machine_key), help=blurb("tok_paux"),
            )
            # f_G kept so learners can push past Greenwald (Phase 6.3 pedagogy).
            inputs["f_G"] = ranged_slider(
                "Plasma density f_G [—]", 0.10, 1.15, float(m.fG_ref), 0.01,
                key=_tok_key("tok_fg", machine_key), help=blurb("tok_fg"),
            )
            inputs["Z_eff"] = ranged_slider(
                "Impurity level Z_eff [—]", 1.0, 3.0, float(m.Zeff_ref), 0.1,
                key=_tok_key("tok_zeff", machine_key), help=blurb("tok_zeff"),
            )
            inputs["Ip"] = ranged_slider(
                "Plasma current [MA]",
                round(0.4 * m.Ip, 1), round(1.4 * m.Ip, 1), float(m.Ip), 0.1,
                key=_tok_key("tok_ip", machine_key), help=blurb("tok_ip"),
            )
            inputs["B0"] = ranged_slider(
                "Magnetic field [T]",
                round(0.6 * m.B0, 1), round(1.3 * m.B0, 1), float(m.B0), 0.1,
                key=_tok_key("tok_b0", machine_key), help=blurb("tok_b0"),
            )

        _render_reset_defaults_button(_TOK_SLIDER_KEYS, key="tok_reset_defaults")

    st.title("Tokamak — Magnetic-Confinement Fusion")
    render_tokamak_transient(inputs)


def route_active_reactor(active_reactor: str) -> None:
    """Dispatch the main pane for the selected reactor (or Compare / Helion)."""
    # R5 / repair-a A5: PWR scenario + derived ODE state live only on the PWR path.
    # Phase 8: Live Plant state is preserved and paused when switching families.
    if active_reactor != REACTOR_PWR:
        pause_live_plant_if_present()
        _clear_pwr_transient_overlay()

    prev = st.session_state.get("_routed_reactor")
    switching = prev is not None and prev != active_reactor
    st.session_state["_routed_reactor"] = active_reactor

    # Phase E Helion state ownership: restore ONLY when entering Helion from
    # another family; persist ONLY when leaving. Never restore on same-family
    # reruns — that overwrites live widget values (e.g. η_circuit 90% → 0%).
    if switching and prev == REACTOR_HELION and active_reactor != REACTOR_HELION:
        from ui.helion_sections import persist_helion_levers

        persist_helion_levers()
    if switching and active_reactor == REACTOR_HELION:
        from ui.helion_sections import restore_helion_levers

        restore_helion_levers()

    def _dispatch() -> None:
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
            _ = REACTOR_PWR  # explicit family for readability
            render_pwr_section()

    # Placeholder while a different family mounts (does not claim to fix greyed-DOM).
    if switching:
        with st.spinner(f"Loading {active_reactor} twin…"):
            _dispatch()
    else:
        _dispatch()


def ensure_session_defaults() -> None:
    """Initialize session keys used by routing (home view + active reactor)."""
    if "app_view" not in st.session_state:
        st.session_state["app_view"] = VIEW_HOME
    if "active_reactor" not in st.session_state:
        st.session_state["active_reactor"] = REACTOR_PWR


def render_home_or_stop() -> bool:
    """
    If on the homepage or the Models & Validation view, render it and return True
    (caller should stop). Otherwise return False.
    """
    if st.session_state["app_view"] == VIEW_HOME:
        render_homepage()
        _, mid, _ = st.columns([2, 1, 2])
        with mid:
            render_session_reset(key="home_reset_session")
        return True
    if st.session_state["app_view"] == VIEW_MODELS:
        render_models_validation()
        return True
    return False
