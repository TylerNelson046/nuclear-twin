# ui/reactor_selector.py — PWR / Helion reactor type switch.

from __future__ import annotations

import streamlit as st

from ui.info_blurbs import blurb
from ui.theme import COLORS

REACTOR_PWR = "PWR"
REACTOR_HELION = "Helion"
REACTOR_MSR = "MSR"
REACTOR_TOKAMAK = "Tokamak"
# Not a reactor type — the cross-reactor comparison view. It lives in this switch because
# this is the app's navigation surface, and the comparison is a peer of the four twins.
REACTOR_COMPARE = "Compare"
REACTOR_OPTIONS = (
    REACTOR_PWR, REACTOR_MSR, REACTOR_TOKAMAK, REACTOR_HELION, REACTOR_COMPARE,
)

_REACTOR_LABELS = {
    REACTOR_PWR: "Generic PWR",
    REACTOR_MSR: "Molten Salt",
    REACTOR_TOKAMAK: "Tokamak",
    REACTOR_HELION: "Helion FRC",
    REACTOR_COMPARE: "Compare all",
}


def render_reactor_selector() -> str:
    """
    Render horizontal PWR / Helion switch at the top of the sidebar.

    Returns:
        Active reactor label: 'PWR' or 'Helion'
    """
    st.markdown(
        f"""
        <div style="
            font-family:'Rajdhani',sans-serif;
            font-size:0.72rem;
            font-weight:600;
            letter-spacing:0.1em;
            color:{COLORS['muted']};
            margin-bottom:0.35rem;
        ">REACTOR TYPE</div>
        """,
        unsafe_allow_html=True,
    )
    choice = st.radio(
        "Reactor type",
        options=list(REACTOR_OPTIONS),
        format_func=lambda reactor: _REACTOR_LABELS.get(reactor, reactor),
        horizontal=True,
        key="active_reactor",
        help=blurb("reactor_select"),
        label_visibility="collapsed",
    )
    return choice
