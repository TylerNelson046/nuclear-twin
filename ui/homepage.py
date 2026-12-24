# ui/homepage.py — Landing page: title, one card per reactor family, the models link, Compare.

from __future__ import annotations

import streamlit as st

from ui.info_blurbs import blurb
from ui.reactor_cards import REACTORS
from ui.reactor_selector import (
    REACTOR_COMPARE,
    REACTOR_HELION,
    REACTOR_MSR,
    REACTOR_PWR,
    REACTOR_TOKAMAK,
)
from ui.theme import inject_dark_theme

VIEW_HOME = "home"
VIEW_MODELS = "models"

APP_TITLE = "Nuclear Reactor Simulators"
MODELS_LINK_LABEL = "How these models work — and how they've been checked →"

_HOMEPAGE_CSS = """
<style>
.home-wrap {
    max-width: 920px;
    margin: 0 auto;
    padding: 1.5rem 0 3rem;
}
.home-hero {
    text-align: center;
    margin-bottom: 2.5rem;
}
.home-title {
    font-family: 'Rajdhani', sans-serif;
    font-size: 2.6rem;
    font-weight: 700;
    letter-spacing: 0.06em;
    color: #e8eef4;
    margin: 0;
    line-height: 1.15;
}
.home-tagline {
    color: #4fd1ed;
    font-size: 1rem;
    margin-top: 0.6rem;
    letter-spacing: 0.04em;
}
.home-nav-label {
    font-family: 'Rajdhani', sans-serif;
    font-size: 0.72rem;
    font-weight: 600;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: #7a8fa6;
    text-align: center;
    margin-bottom: 1rem;
}
.home-reactor-card {
    background: rgba(18, 24, 32, 0.95);
    border: 1px solid #1e2a38;
    border-radius: 10px;
    padding: 1.5rem 1.25rem;
    text-align: center;
    min-height: 8rem;
    display: flex;
    flex-direction: column;
    justify-content: center;
    transition: border-color 0.15s, box-shadow 0.15s;
}
/* Each card lives in a keyed container (st-key-home_card_<family>). Its one button is
   stretched over the whole card and made transparent, so the card is the click target. */
[class*="st-key-home_card_"] {
    position: relative;
}
[class*="st-key-home_card_"] .home-reactor-card {
    pointer-events: none;
}
/* Streamlit gives markdown a -1rem bottom margin, which lets the card overflow its
   container (and so the stretched button) by 1rem at the bottom. */
[class*="st-key-home_card_"] [data-testid="stMarkdownContainer"] {
    margin-bottom: 0;
}
[class*="st-key-home_card_"] [class*="st-key-home_open_"] {
    position: absolute;
    inset: 0;
    z-index: 2;
}
[class*="st-key-home_card_"] [class*="st-key-home_open_"] [data-testid="stButton"],
[class*="st-key-home_card_"] [class*="st-key-home_open_"] button {
    width: 100%;
    height: 100%;
}
[class*="st-key-home_card_"] [class*="st-key-home_open_"] button {
    opacity: 0;
    cursor: pointer;
    border: none;
    padding: 0;
}
[class*="st-key-home_card_"]:has(button:hover) .home-reactor-card,
[class*="st-key-home_card_"]:has(button:focus-visible) .home-reactor-card {
    border-color: #4fd1ed;
    box-shadow: 0 0 20px rgba(79, 209, 237, 0.18);
}
.home-reactor-name {
    font-family: 'Rajdhani', sans-serif;
    font-size: 1.2rem;
    font-weight: 700;
    letter-spacing: 0.04em;
    color: #4fd1ed;
    margin: 0 0 0.5rem 0;
}
.home-reactor-desc {
    color: #a8bccf;
    font-size: 0.85rem;
    line-height: 1.45;
    margin: 0;
}
.st-key-home_open_models {
    display: flex;
    justify-content: center;
    margin: 0.5rem 0 1.25rem;
}
section[data-testid="stSidebar"] {
    display: none;
}
section[data-testid="stMain"] > div {
    max-width: 100%;
}
</style>
"""


def _open_reactor(reactor: str) -> None:
    st.session_state["app_view"] = reactor
    st.session_state["active_reactor"] = reactor


def open_models_view() -> None:
    """Button callback: switch the main pane to the Models & Validation view."""
    st.session_state["app_view"] = VIEW_MODELS


def _render_reactor_card(reactor_key: str) -> None:
    """One card per family; the whole card is a single button (no separate Open control)."""
    info = REACTORS[reactor_key]
    with st.container(key=f"home_card_{reactor_key}"):
        st.markdown(
            '<div class="home-reactor-card">'
            f'<p class="home-reactor-name">{info["name"]}</p>'
            f'<p class="home-reactor-desc">{info["line"]}</p>'
            "</div>",
            unsafe_allow_html=True,
        )
        st.button(
            info["name"],
            key=f"home_open_{reactor_key}",
            on_click=_open_reactor,
            args=(reactor_key,),
            use_container_width=True,
        )


def render_homepage() -> None:
    """Render the landing page: title, the four reactor cards, the models link, Compare."""
    inject_dark_theme()
    st.markdown(_HOMEPAGE_CSS, unsafe_allow_html=True)

    st.markdown('<div class="home-wrap">', unsafe_allow_html=True)

    st.markdown(
        f"""
        <div class="home-hero">
            <h1 class="home-title">{APP_TITLE}</h1>
            <p class="home-tagline">
                Interactive multi-timescale simulation for a generic PWR, a molten-salt
                reactor, a magnetic-confinement tokamak, and a Helion-class FRC
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown('<p class="home-nav-label">Choose a reactor type</p>', unsafe_allow_html=True)
    row1_a, row1_b = st.columns(2, gap="large")
    with row1_a:
        _render_reactor_card(REACTOR_PWR)
    with row1_b:
        _render_reactor_card(REACTOR_MSR)
    row2_a, row2_b = st.columns(2, gap="large")
    with row2_a:
        _render_reactor_card(REACTOR_TOKAMAK)
    with row2_b:
        _render_reactor_card(REACTOR_HELION)

    st.button(
        MODELS_LINK_LABEL,
        key="home_open_models",
        on_click=open_models_view,
        type="tertiary",
    )

    # Peer of the four simulators, but a different kind of page — a fixed reference card
    # rather than a simulator — so it sits below the cards with its own heading.
    st.markdown(
        '<p class="home-nav-label">Or see all four at once</p>', unsafe_allow_html=True,
    )
    st.button(
        "Compare all four reactors →",
        key="home_open_compare",
        on_click=_open_reactor,
        args=(REACTOR_COMPARE,),
        use_container_width=True,
        type="secondary",
        help=blurb("cmp_intro"),
    )

    st.markdown("</div>", unsafe_allow_html=True)
