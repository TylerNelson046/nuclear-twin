# helion/app/streamlit_app.py — Helion FRC Digital Twin Streamlit entry point.
# Run: streamlit run helion/app/streamlit_app.py

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import streamlit as st

from helion.app.ui_main import render_helion_app
from ui.theme import inject_dark_theme

st.set_page_config(
    page_title="Helion FRC Digital Twin",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_dark_theme()
render_helion_app()
