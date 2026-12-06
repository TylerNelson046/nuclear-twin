# ui/sidebar.py — Sidebar title and how-to guide (app.py entry point).

from __future__ import annotations

import streamlit as st

from ui.info_blurbs import HOW_TO_USE_STEPS, blurb
from ui.theme import COLORS, inject_dark_theme


def render_sidebar_intro() -> None:
    """Sidebar title and collapsible how-to guide."""
    inject_dark_theme()
    st.markdown(
        f"""
        <div style="margin-bottom:0.75rem;">
            <div style="
                font-family:'Rajdhani',sans-serif;
                font-size:1.15rem;
                font-weight:700;
                letter-spacing:0.06em;
                color:{COLORS['text']};
                line-height:1.25;
            ">{blurb("sidebar_title")}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    with st.expander("How to use", expanded=False):
        st.caption(blurb("how_to_use_intro"))
        for i, step in enumerate(HOW_TO_USE_STEPS, start=1):
            st.markdown(f"{i}. {step}")
