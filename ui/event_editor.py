"""
ui/event_editor.py — Streamlit UI for creating and managing timeline events.

Provides render_event_editor() which draws the add-event form and the current
event list.  All state is persisted in st.session_state['event_scheduler']
as an EventScheduler instance.

Phase 4 integration: pwr_dashboard._render_event_injection() calls
render_event_editor() and get_session_scheduler().
"""

from __future__ import annotations

import streamlit as st

from events.scheduler import EventScheduler, EventType


def get_session_scheduler() -> EventScheduler:
    """Return (or create) the EventScheduler stored in st.session_state."""
    if "event_scheduler" not in st.session_state:
        st.session_state["event_scheduler"] = EventScheduler()
    return st.session_state["event_scheduler"]


def render_event_editor() -> EventScheduler:
    """
    Render the event-editor UI and return the current EventScheduler.

    Draws:
      - An expandable form to add new events to the timeline.
      - A list of all scheduled events with Remove buttons.
      - A "Clear all" button.

    Returns:
        scheduler: current EventScheduler (mutated in-place by form actions)
    """
    scheduler = get_session_scheduler()

    st.subheader("Event timeline")

    # ----------------------------------------------------------------
    # Add-event form
    # ----------------------------------------------------------------
    with st.expander("Add new event", expanded=len(scheduler.events) == 0):
        col1, col2, col3 = st.columns([2, 1, 1])
        evt_type_str = col1.selectbox(
            "Event type",
            options=[e.value for e in EventType],
            key="evt_type_select",
        )
        t_start = col2.number_input(
            "Start time [years]",
            min_value=0.0, max_value=60.0, value=10.0, step=1.0,
            key="evt_t_start",
        )
        raw_duration = col3.number_input(
            "Duration [years]  (0 = permanent)",
            min_value=0.0, max_value=60.0, value=1.0, step=0.5,
            key="evt_duration",
        )
        duration_val: float | None = None if raw_duration <= 0.0 else float(raw_duration)

        # Event-type-specific parameter widgets
        params: dict = {}
        label = ""

        if evt_type_str == EventType.LOAD_FOLLOW:
            p_set_pct = st.slider(
                "Power setpoint [% rated]",
                min_value=10, max_value=100, value=80, step=5,
                key="evt_lf_setpoint",
            )
            params["power_setpoint"] = p_set_pct / 100.0
            label = f"LOAD_FOLLOW → {p_set_pct}% rated"

        elif evt_type_str == EventType.FLOW_RATE:
            mdot_pct = st.slider(
                "Coolant flow [% rated]",
                min_value=50, max_value=110, value=95, step=5,
                key="evt_fr_mdot",
            )
            params["mdot_frac"] = mdot_pct / 100.0
            label = f"FLOW_RATE → {mdot_pct}% rated"

        elif evt_type_str == EventType.ROD_STEP:
            rod_pcm = st.number_input(
                "Reactivity step [pcm]",
                min_value=-500, max_value=500, value=20, step=5,
                key="evt_rod_pcm",
            )
            params["rho_ext"] = float(rod_pcm) * 1e-5   # pcm → dk/k
            label = f"ROD_STEP {rod_pcm:+d} pcm"

        elif evt_type_str == EventType.BORON_CHANGE:
            b_ppm = st.number_input(
                "Boron setpoint [ppm]",
                min_value=0, max_value=2500, value=1000, step=50,
                key="evt_boron_ppm",
            )
            params["B_ppm"] = float(b_ppm)
            label = f"BORON → {b_ppm} ppm"

        elif evt_type_str == EventType.POWER_UPRATE:
            uprate_pct = st.number_input(
                "Rated power multiplier [% of original]",
                min_value=95.0, max_value=110.0, value=105.0, step=0.5,
                key="evt_uprate_pct",
            )
            params["P_rated_frac"] = uprate_pct / 100.0
            label = f"UPRATE → {uprate_pct:.1f}% of P_rated"

        elif evt_type_str == EventType.UNPLANNED_OUTAGE:
            params["power_setpoint"] = 0.0
            label = "UNPLANNED_OUTAGE (P = 0)"

        else:  # CUSTOM
            c_name = st.text_input(
                "Parameter name", value="power_setpoint", key="evt_custom_name"
            )
            c_val = st.number_input("Value", value=1.0, key="evt_custom_val")
            params[c_name] = float(c_val)
            label = f"CUSTOM: {c_name} = {c_val}"

        if st.button("Add event", key="evt_add_btn") and params:
            scheduler.add_event(evt_type_str, float(t_start), params, duration_val, label)
            st.rerun()

    # ----------------------------------------------------------------
    # Current event list
    # ----------------------------------------------------------------
    if not scheduler.events:
        st.info("No events scheduled. Use the form above to add events.")
    else:
        st.write(f"**{len(scheduler.events)} event(s) scheduled:**")
        for i, evt in enumerate(scheduler.events):
            dur_str = (
                f"{evt.duration_years:.1f} yr" if evt.duration_years is not None else "permanent"
            )
            row_a, row_b = st.columns([5, 1])
            row_a.markdown(
                f"**{i + 1}.** `{evt.event_type.value}` — "
                f"year {evt.t_start_years:.1f}, {dur_str} | "
                f"{evt.label or str(evt.params)}"
            )
            if row_b.button("Remove", key=f"evt_remove_{i}"):
                scheduler.remove_event(i)
                st.rerun()

        if st.button("Clear all events", key="evt_clear_all"):
            scheduler.clear()
            st.rerun()

    return scheduler
