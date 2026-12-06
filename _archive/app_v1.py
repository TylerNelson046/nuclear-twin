# app.py — Streamlit entry point.
# Top-level PWR / Helion navigation; delegates to ui dashboards. No physics here.

import streamlit as st

from ui.documentation import render_reference_sidebar
from ui import helion_dashboard as _helion_ui
from ui import pwr_dashboard as _pwr_ui
from ui.theme import inject_dark_theme

render_pwr_dashboard = _pwr_ui.render_pwr_dashboard
render_helion_dashboard = getattr(
    _helion_ui,
    "render_helion_dashboard",
    getattr(_helion_ui, "render_helion", None),
)
if render_helion_dashboard is None:
    raise ImportError(
        "ui/helion_dashboard.py must define render_helion_dashboard() "
        "(or legacy render_helion())."
    )

st.set_page_config(
    page_title="Nuclear Simulation Dashboard",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_dark_theme()

reactor_nav = st.radio(
    "Reactor",
    ["PWR", "Helion FRC"],
    horizontal=True,
    label_visibility="collapsed",
    key="reactor_nav",
)
st.session_state["active_reactor"] = "Helion" if reactor_nav == "Helion FRC" else "PWR"

render_reference_sidebar(reactor_nav)

if reactor_nav == "PWR":
    render_pwr_dashboard()
else:
    render_helion_dashboard()
