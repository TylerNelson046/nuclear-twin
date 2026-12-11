# ui/reactor_cards.py — Reactor type info cards (PWR / Helion only).

from __future__ import annotations

import streamlit as st

from physics import constants as PC

REACTORS = {
    "PWR": {
        "name": "Generic PWR",
        "type": "Pressurized Water Reactor",
        "power": (
            f"{PC.rated_electrical_power_MWe:.0f} MWe nameplate / "
            f"{PC.rated_thermal_power_MWth:.0f} MWth "
            f"(twin operating MWe follows η — not a second nameplate)"
        ),
        "desc": "ODE transient twin — kinetics, Xe/Sm poisons, and thermal feedback.",
    },
    "MSR": {
        "name": "Molten Salt",
        "type": "MSRE-anchored circulating-fuel core",
        "power": "8.0 MWth · ~3.52 MWe at η=0.44 (hypothetical — not “4”)",
        "desc": "Circulating-fuel kinetics, off-gas Xe, online refueling, thorium option.",
    },
    "Tokamak": {
        "name": "Tokamak",
        "type": "Magnetic-Confinement Fusion",
        "power": "ITER 500 MW / SPARC 140 MW (D–T)",
        "desc": "0D power balance, IPB98(y,2) confinement, POPCON.",
    },
    "Helion": {
        "name": "Helion FRC",
        "type": "Field-Reversed Configuration",
        "power": "D–He³ pulsed fusion",
        "desc": "Bosch–Hale reactivity and pulsed fuel-inventory ODEs (Faithful / Exploration).",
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
        </div>
        """,
        unsafe_allow_html=True,
    )
