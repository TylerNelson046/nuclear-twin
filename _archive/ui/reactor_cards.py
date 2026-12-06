# ui/reactor_cards.py — Reactor type info cards (PWR / Helion only).

from __future__ import annotations

import streamlit as st

from physics import constants as PC

REACTORS = {
    "PWR": {
        "name": "Generic PWR",
        "type": "Pressurized Water Reactor",
        "power": (
            f"{PC.rated_electrical_power_MWe:.0f} MWe / "
            f"{PC.rated_thermal_power_MWth:.0f} MWth"
        ),
        "desc": "60-year point-kinetics twin with burnup, Xe/Sm, and material aging.",
    },
    "Helion": {
        "name": "Helion FRC",
        "type": "Field-Reversed Configuration",
        "power": "D–He³ pulsed fusion",
        "desc": "1-year core lifetime; Bosch–Hale reactivity and fuel inventory ODEs.",
    },
}


def render_reactor_card(active: str) -> None:
    """
    Render the active reactor summary card.

    Args:
        active: 'PWR' or 'Helion'
    """
    info = REACTORS.get(active, REACTORS["PWR"])
    cls = "reactor-card reactor-card-active"
    st.markdown(
        f"""
        <div class="{cls}">
            <div class="name">● {info['name']}</div>
            <div class="meta">{info['type']}</div>
            <div class="meta">{info['power']}</div>
            <div class="meta" style="margin-top:0.35rem;">{info['desc']}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
