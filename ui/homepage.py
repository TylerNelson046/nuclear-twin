# ui/homepage.py — Landing page with reactor selection and program documentation.

from __future__ import annotations

import streamlit as st

from ui.equations_guide import equation_count, render_equations_for
from ui.info_blurbs import blurb
from ui.model_assumptions import render_assumptions_inline
from ui.reactor_cards import REACTORS
from ui.variables_guide import render_variables_reference, symbol_count
from ui.reactor_selector import (
    REACTOR_COMPARE,
    REACTOR_HELION,
    REACTOR_MSR,
    REACTOR_PWR,
    REACTOR_TOKAMAK,
)
from ui.theme import inject_dark_theme

VIEW_HOME = "home"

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
    padding: 1.5rem 1.25rem 1rem;
    text-align: center;
    min-height: 10rem;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    margin-bottom: 0.5rem;
    transition: border-color 0.15s, box-shadow 0.15s;
}
.home-reactor-card:hover {
    border-color: #4fd1ed;
    box-shadow: 0 0 20px rgba(79, 209, 237, 0.18);
}
/* Stack HTML card + invisible Streamlit button in each twin column */
.home-twin-entry-zone + div [data-testid="column"] > div,
.home-twin-entry-zone + div [data-testid="column"] [data-testid="stVerticalBlock"] {
    display: grid;
    grid-template-areas: "stack";
    position: relative;
}
.home-twin-entry-zone + div [data-testid="column"] > div > [data-testid="stElementContainer"],
.home-twin-entry-zone + div [data-testid="column"] [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"] {
    grid-area: stack;
}
.home-twin-entry-zone + div [data-testid="column"] .home-reactor-card {
    pointer-events: none;
}
.home-twin-entry-zone + div [data-testid="column"] [data-testid="stButton"] {
    z-index: 2;
    align-self: stretch;
    margin: 0 0 0.5rem 0;
}
.home-twin-entry-zone + div [data-testid="column"] [data-testid="stButton"] > button {
    width: 100%;
    min-height: 10rem;
    height: 100%;
    opacity: 0;
    color: transparent !important;
    font-size: 0 !important;
    line-height: 0 !important;
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
    padding: 0 !important;
    margin: 0 !important;
    cursor: pointer !important;
}
.home-twin-entry-zone + div [data-testid="column"]:has([data-testid="stButton"] > button:hover) .home-reactor-card,
.home-twin-entry-zone + div [data-testid="column"]:has([data-testid="stButton"] > button:focus-visible) .home-reactor-card {
    border-color: #4fd1ed;
    box-shadow: 0 0 20px rgba(79, 209, 237, 0.18);
}
.home-reactor-name {
    font-family: 'Rajdhani', sans-serif;
    font-size: 1.2rem;
    font-weight: 700;
    letter-spacing: 0.04em;
    color: #4fd1ed;
    margin: 0 0 0.35rem 0;
}
.home-reactor-meta {
    color: #7a8fa6;
    font-size: 0.82rem;
    line-height: 1.45;
    margin: 0;
}
.home-reactor-desc {
    color: #a8bccf;
    font-size: 0.8rem;
    line-height: 1.4;
    margin: 0.75rem 0 0 0;
}
.home-section {
    background: rgba(18, 24, 32, 0.75);
    border: 1px solid #1e2a38;
    border-radius: 10px;
    padding: 1.25rem 1.5rem;
    margin-bottom: 1rem;
}
.home-section h3 {
    font-family: 'Rajdhani', sans-serif;
    font-size: 0.95rem;
    font-weight: 700;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: #4fd1ed;
    margin: 0 0 0.75rem 0;
}
.home-section p, .home-section li {
    color: #c8d8e8;
    font-size: 0.9rem;
    line-height: 1.55;
}
.home-section ul {
    margin: 0.5rem 0 0 1.1rem;
    padding: 0;
}
.home-science-col {
    border-left: 2px solid rgba(79, 209, 237, 0.35);
    padding-left: 1rem;
}
.home-science-col h3 {
    margin-bottom: 0.75rem;
}
.home-science-col p {
    font-size: 0.85rem;
    margin: 0 0 0.65rem 0;
}
/* Section headings above each group of dropdowns */
.home-block-title {
    font-family: 'Rajdhani', sans-serif;
    font-size: 1.05rem;
    font-weight: 700;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: #4fd1ed;
    margin: 2.25rem 0 0.35rem 0;
}
.home-block-sub {
    color: #7a8fa6;
    font-size: 0.85rem;
    line-height: 1.5;
    margin: 0 0 0.85rem 0;
}
.home-science-item {
    color: #c8d8e8;
    font-size: 0.86rem;
    line-height: 1.55;
    margin: 0 0 0.7rem 0;
}
.home-science-item strong {
    color: #e8eef4;
    font-weight: 600;
}
.home-footer {
    text-align: center;
    color: #5a6f82;
    font-size: 0.75rem;
    margin-top: 2rem;
}
section[data-testid="stSidebar"] {
    display: none;
}
section[data-testid="stMain"] > div {
    max-width: 100%;
}
</style>
"""

SCIENCE_PWR = [
    (
        "How it makes heat",
        "Uranium fuel sits in solid ceramic pellets inside metal tubes, and water flows past to "
        "carry the heat away. That water does double duty: it cools the fuel, and it slows "
        "neutrons down to the speed where they can actually split uranium. Lose the water and the "
        "chain reaction stops on its own.",
    ),
    (
        "How it stays controlled",
        "Under 1% of neutrons arrive seconds after the fission that made them — and that tiny "
        "delay is the entire reason a reactor can be steered rather than exploding or dying. On "
        "top of that, heating the fuel or the water both slow the reaction down automatically, so "
        "the core pushes back against its own power rises before any operator reacts.",
    ),
    (
        "What fights back",
        "Fission creates two substances that soak up neutrons: xenon-135 and samarium-149. Xenon "
        "is the troublemaker — after a shutdown it keeps building even though nothing is burning "
        "it away, which can lock a reactor out of restarting for a day. Samarium is stable and "
        "simply accumulates until neutrons burn it off.",
    ),
    (
        "The fuel cycle",
        "Fresh fuel has far more reactivity than needed, so boron dissolved in the water soaks up "
        "the excess. As fuel burns, boron is diluted to match. When there is no boron left to "
        "remove, the cycle is over and the plant shuts down for about a month to swap roughly a "
        "third of its fuel.",
    ),
    (
        "Growing old",
        "Neutrons make the steel pressure vessel progressively more brittle over decades, steam "
        "generators foul, and fuel tubes corrode. The vessel is the one part that can never be "
        "replaced — which is what ultimately ends the plant's life.",
    ),
]

SCIENCE_MSR = [
    (
        "How it makes heat",
        "There is no solid fuel. Uranium is dissolved into a molten fluoride salt that is itself "
        "the coolant, pumped around a loop and through a graphite core. The fuel and the coolant "
        "are the same liquid — and almost every difference from a conventional reactor follows "
        "from that one fact.",
    ),
    (
        "How it stays controlled",
        "Heat the salt and it expands, physically pushing uranium out of the core, so the reaction "
        "slows instantly. This feedback is so strong that the reactor regulates itself: pull more "
        "heat out at the far end and power rises to match, with the control rods parked. The load "
        "leads and the reactor follows.",
    ),
    (
        "The circulating-fuel catch",
        "Because the fuel flows, the delayed neutrons that make a reactor controllable are carried "
        "out of the core before they appear — many are released in a pipe where they do nothing. "
        "Roughly 200 pcm of control is lost purely to circulation, and it returns if the pump "
        "stops. This is genuinely unique to liquid fuel.",
    ),
    (
        "Poisons and refuelling",
        "Xenon is a gas, and you can bubble a gas out of a liquid — helium sparging strips it out "
        "continuously, so the poison that torments a PWR is largely gone. Fresh fuel is stirred "
        "in as needed, so there is no fuel cycle, no boron curve, and no refuelling shutdown.",
    ),
    (
        "Safety and growing old",
        "A deliberately frozen plug of salt sits below the core. Lose power and it melts, letting "
        "the fuel drain by gravity into a tank where it cannot sustain a reaction — no operator, "
        "no signal, no pump required. What wears out instead is the graphite, which swells under "
        "radiation and must be swapped; that is the plant's only planned outage.",
    ),
]

SCIENCE_TOKAMAK = [
    (
        "How it makes heat",
        "Nothing splits here — atoms are forced together instead. A deuterium-tritium gas is "
        "heated past 100 million degrees, hotter than the core of the sun, until nuclei slam "
        "together hard enough to fuse. There is no fuel assembly and no chain reaction; stop "
        "heating it and it simply stops.",
    ),
    (
        "How it's held",
        "At those temperatures nothing solid can touch the fuel, so it is suspended in a magnetic "
        "field shaped like a doughnut, never touching a wall. The engineering problem is not "
        "keeping it going — it is keeping the heat in long enough to be worth the effort.",
    ),
    (
        "Why it can't run away",
        "A tokamak holds only seconds of fuel at a time, so a runaway is impossible in the way it "
        "is for a fission reactor. Better still, heating it harder makes it leak heat faster, so "
        "the burn naturally self-limits. The danger is the opposite one: it going out.",
    ),
    (
        "The box it must stay inside",
        "There are hard boundaries on how dense, how hot, and how strongly-shaped the plasma can "
        "be. Cross one and the plasma can vanish in milliseconds, dumping its energy into the "
        "machine. This twin draws those boundaries so you can see them — it does not simulate "
        "what happens when you cross one.",
    ),
    (
        "What wears out",
        "80% of the energy leaves as fast neutrons that pass straight through the plasma and "
        "hammer the wall, damaging it, breeding the tritium the plant needs to keep running, and "
        "slowly ruining the superconducting magnets. In fusion the fuel never runs out — the "
        "machine wears out.",
    ),
]

SCIENCE_FRC = [
    (
        "How it makes heat",
        "Two rings of plasma are fired at each other, collide, merge, and are then crushed by "
        "magnets until they are hot enough to fuse. It is pulsed rather than continuous — the "
        "whole cycle repeats, more like an engine firing than a furnace burning.",
    ),
    (
        "The unusual fuel",
        "Deuterium and helium-3 instead of the usual deuterium-tritium. The appeal is that this "
        "reaction releases its energy as charged particles rather than neutrons. The catch is "
        "that it is much harder to ignite, and helium-3's extra electrons make the plasma radiate "
        "away far more of its heat.",
    ),
    (
        "Its own magnetic bottle",
        "A field-reversed configuration is a plasma that generates the magnetic field which "
        "confines it — a self-contained bottle rather than one built from external coils. That is "
        "what makes the squeeze-and-release cycle possible.",
    ),
    (
        "Getting energy back",
        "Rather than boiling water, the expanding plasma pushes back on the magnets and induces "
        "current directly, skipping the steam plant entirely. How efficiently that works is "
        "Helion's proprietary information and is not published — so this twin refuses to guess "
        "it. You supply that number, and every result says plainly that it was your assumption.",
    ),
    (
        "Honest about neutrons",
        "The main reaction is nearly neutron-free, but deuterium also fuses with itself, and "
        "those side reactions do make neutrons and tritium whether you want them or not. This "
        "twin counts them. The machine is low-neutron, not neutron-free.",
    ),
]


def _open_reactor_twin(reactor: str) -> None:
    st.session_state["app_view"] = reactor
    st.session_state["active_reactor"] = reactor


def _render_reactor_card(reactor_key: str, short_name: str) -> None:
    info = REACTORS[reactor_key]
    # Build from non-empty parts only — never interpolate a blank line into HTML
    # (Streamlit markdown treats blank lines as block breaks and can render raw tags).
    type_line = str(info.get("type") or "").strip()
    parts = [
        '<div class="home-reactor-card">',
        "<div>",
        f'<p class="home-reactor-name">{short_name}</p>',
    ]
    if type_line and type_line.lower() != short_name.strip().lower():
        parts.append(f'<p class="home-reactor-meta">{type_line}</p>')
    parts.extend(
        [
            f'<p class="home-reactor-meta">{info["power"]}</p>',
            f'<p class="home-reactor-desc">{info["desc"]}</p>',
            "</div>",
            "</div>",
        ]
    )
    st.markdown("\n".join(parts), unsafe_allow_html=True)
    st.button(
        f"Open {short_name} twin",
        key=f"home_open_{reactor_key}",
        on_click=_open_reactor_twin,
        args=(reactor_key,),
        use_container_width=True,
        type="secondary",
        help=f"Open {short_name} twin",
    )


# Science dropdowns: (reactor key for assumptions, dropdown label, bullet content).
_SCIENCE_SECTIONS: tuple[tuple[str, str, list[tuple[str, str]]], ...] = (
    ("PWR", "Pressurized Water Reactor", SCIENCE_PWR),
    ("MSR", "Molten Salt Reactor", SCIENCE_MSR),
    ("Tokamak", "Tokamak (Magnetic Fusion)", SCIENCE_TOKAMAK),
    ("Helion", "Field-Reversed Configuration", SCIENCE_FRC),
)


def _science_html(items: list[tuple[str, str]]) -> str:
    return "".join(
        f'<p class="home-science-item"><strong>{heading}.</strong> {text}</p>'
        for heading, text in items
    )


def _render_science_dropdowns() -> None:
    """One dropdown per reactor: how the science works + its assumptions & limitations."""
    st.markdown(
        '<p class="home-block-title">How the science works</p>'
        '<p class="home-block-sub">What each machine actually does, in plain language — and, '
        "just as importantly, what this simulation does not pretend to know.</p>",
        unsafe_allow_html=True,
    )
    for reactor_key, label, items in _SCIENCE_SECTIONS:
        with st.expander(label, expanded=False):
            st.markdown(_science_html(items), unsafe_allow_html=True)
            render_assumptions_inline(reactor_key)


def _render_equation_dropdowns() -> None:
    """One dropdown per reactor: every equation the twin solves, explained in plain language."""
    st.markdown(
        '<p class="home-block-title">Equations and explanations</p>'
        '<p class="home-block-sub">Every equation this twin solves — the real thing, followed '
        "by what it says in plain words, what it changes on screen, and why it is there at "
        "all. No physics background needed; the symbols are all defined in "
        "<strong>Variables &amp; constants</strong> below.</p>",
        unsafe_allow_html=True,
    )
    for reactor_key, label, _ in _SCIENCE_SECTIONS:
        with st.expander(f"{label} — {equation_count(reactor_key)} equations", expanded=False):
            render_equations_for(reactor_key)


def _render_variables_dropdown() -> None:
    """Bottom-of-page glossary: every symbol, its meaning, and its live value."""
    st.markdown(
        '<p class="home-block-title">Variables &amp; constants</p>'
        '<p class="home-block-sub">A reference for every symbol above — including a short '
        "primer on reading the notation itself. Values are read straight from the model, so "
        "they are the numbers it actually uses.</p>",
        unsafe_allow_html=True,
    )
    with st.expander(f"Symbol reference — {symbol_count()} entries", expanded=False):
        render_variables_reference()


def render_homepage() -> None:
    """Render the landing page: title, reactor entry points, and documentation."""
    inject_dark_theme()
    st.markdown(_HOMEPAGE_CSS, unsafe_allow_html=True)

    st.markdown('<div class="home-wrap">', unsafe_allow_html=True)

    st.markdown(
        """
        <div class="home-hero">
            <h1 class="home-title">Nuclear Reactor Digital Twin</h1>
            <p class="home-tagline">
                Interactive multi-timescale simulation for a generic PWR, a molten-salt
                reactor, a magnetic-confinement tokamak, and a Helion-class FRC
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown('<p class="home-nav-label">Choose a reactor twin</p>', unsafe_allow_html=True)
    st.markdown('<div class="home-twin-entry-zone" aria-hidden="true"></div>', unsafe_allow_html=True)
    row1_a, row1_b = st.columns(2, gap="large")
    with row1_a:
        _render_reactor_card(REACTOR_PWR, "Pressurized Water Reactor")
    with row1_b:
        _render_reactor_card(REACTOR_MSR, "Molten Salt Reactor")
    row2_a, row2_b = st.columns(2, gap="large")
    with row2_a:
        _render_reactor_card(REACTOR_TOKAMAK, "Tokamak (Magnetic Fusion)")
    with row2_b:
        _render_reactor_card(REACTOR_HELION, "Field-Reversed Configuration")

    st.markdown(
        """
        <p class="home-block-sub" style="margin:0.85rem 0 0.25rem;">
            <strong>How to drive this.</strong> Open a twin, then use the sidebar sliders —
            every readout and chart updates from those inputs. Hover any <strong>?</strong>
            for a plain-language note; Compare overlays the four families side by side.
        </p>
        """,
        unsafe_allow_html=True,
    )

    # Peer of the four twins, but a different kind of page — a fixed reference card rather
    # than a simulator — so it sits outside the twin-entry zone with its own heading.
    st.markdown(
        '<p class="home-nav-label">Or see all four at once</p>', unsafe_allow_html=True,
    )
    st.button(
        "Compare all four reactors →",
        key="home_open_compare",
        on_click=_open_reactor_twin,
        args=(REACTOR_COMPARE,),
        use_container_width=True,
        type="secondary",
        help=blurb("cmp_intro"),
    )

    _render_science_dropdowns()
    _render_equation_dropdowns()
    _render_variables_dropdown()

    st.markdown("</div>", unsafe_allow_html=True)
