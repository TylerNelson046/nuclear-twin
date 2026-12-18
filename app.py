# app.py — Streamlit entry point only. No physics here.
#
# Phase F (D5): the per-rerun ``importlib.reload(config)`` was removed — no code mutates
# config at runtime and a reload cannot update names other modules already imported.
#
# Refinement Phase 4: sidebar, slider-reset, and section routers live in
# ui/app_sections.py. This file only configures the page and dispatches.

from __future__ import annotations

import streamlit as st

from ui.app_sections import (
    ensure_session_defaults,
    render_home_or_stop,
    render_sidebar_nav,
    route_active_reactor,
)
from ui.theme import inject_dark_theme

st.set_page_config(
    page_title="Nuclear Reactor Digital Twin",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_dark_theme()
ensure_session_defaults()

if render_home_or_stop():
    st.stop()

with st.sidebar:
    active_reactor = render_sidebar_nav()

route_active_reactor(active_reactor)
