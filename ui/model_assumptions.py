# ui/model_assumptions.py — User-facing model assumptions for the homepage.

from __future__ import annotations

import streamlit as st

from ui.theme import inject_dark_theme

_ASSUMPTIONS_CSS = """
<style>
.home-assump-wrap {
    margin-top: 0.75rem;
}
.home-assump-item {
    display: flex;
    gap: 0.55rem;
    margin-bottom: 0.65rem;
    line-height: 1.45;
}
.home-assump-item:last-child { margin-bottom: 0; }
.home-assump-num {
    flex-shrink: 0;
    font-family: 'Rajdhani', sans-serif;
    font-weight: 700;
    color: #4fd1ed;
    min-width: 1.2rem;
}
.home-assump-text {
    color: #c8d8e8;
    font-size: 0.84rem;
}
.home-assump-text strong {
    color: #e8eef4;
    font-weight: 600;
}
.home-assump-heading {
    font-family: 'Rajdhani', sans-serif;
    font-size: 0.78rem;
    font-weight: 700;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: #7a8fa6;
    margin: 1.4rem 0 0.2rem 0;
    padding-top: 0.9rem;
    border-top: 1px solid #1e2a38;
}
</style>
"""

PWR_ASSUMPTIONS: tuple[tuple[str, str], ...] = (
    (
        "Point reactor model",
        "The core is treated as one uniform region — no spatial variation in flux or "
        "temperature across the assembly.",
    ),
    (
        "Transient integration",
        "Short transients use a stiff ODE solver with fixed accuracy settings so results "
        "are repeatable run to run.",
    ),
    (
        "Delayed neutrons",
        "Six-group delayed-neutron data captures how power responds after a reactivity change.",
    ),
    (
        "Feedback coefficients",
        "Doppler and moderator temperature coefficients are held constant over the operating "
        "range shown in the dashboard.",
    ),
    (
        "Steam plant simplified",
        "Electrical output is estimated from thermal power and component efficiencies — "
        "individual steam-generator tubes and turbine stages are not simulated.",
    ),
    (
        "Refueling outage",
        "Fuel replacement follows a multi-week outage sequence with shutdown, reload, and "
        "controlled restart — not an instant reset.",
    ),
    (
        "Samarium buildup",
        "Samarium-149 continues to increase after shutdown and typically peaks on the order "
        "of weeks.",
    ),
    (
        "Poison equilibrium",
        "At daily and longer timescales, xenon and samarium are approximated at equilibrium "
        "rather than with full short-term kinetics.",
    ),
    (
        "Aging frozen in transients",
        "Burnup, boron, and material aging stay fixed during a short transient run.",
    ),
    (
        "Scheduled events",
        "User-scheduled events adjust inputs such as power, flow, and boron without changing "
        "the underlying physics equations.",
    ),
)

HELION_ASSUMPTIONS: tuple[tuple[str, str], ...] = (
    (
        "Volume-averaged plasma",
        "The FRC is represented as a zero-dimensional point — detailed magnetic geometry "
        "and spatial profiles are not resolved.",
    ),
    (
        "Fixed fuel mix",
        "Deuterium and helium-3 are held at a 50/50 mix by particle count.",
    ),
    (
        "Separate temperatures",
        "Ion and electron temperatures evolve independently rather than being forced equal.",
    ),
    (
        "Pulsed operation",
        "Each pulse runs through fill, merge, compression, burn, and expansion phases.",
    ),
    (
        "Confinement model",
        "Energy confinement time is computed from device size and particle gyroradius, "
        "which bounds the burn window.",
    ),
    (
        "Stability indicators",
        "Shape and stability metrics flag risky conditions without simulating full MHD "
        "tilt or transport modes.",
    ),
    (
        "Direct conversion",
        "Electrical recovery efficiency is a fixed model input — not computed from first "
        "principles.",
    ),
    (
        "Lifetime scale",
        "Year-long runs track bulk fuel inventories and component wear using simplified "
        "rate equations between pulses.",
    ),
    (
        "Short vs long scales",
        "Pulse integrations use full plasma dynamics; lifetime mode uses quasi-static "
        "inventory updates.",
    ),
)


MSR_ASSUMPTIONS: tuple[tuple[str, str], ...] = (
    (
        "One well-mixed core",
        "The core is treated as a single region with lumped salt, graphite, and heat-exchanger "
        "temperatures. Flux and temperature do not vary from place to place.",
    ),
    (
        "The fuel is the coolant",
        "The fuel is a flowing liquid salt that carries the uranium, the fission products, and "
        "the delayed neutrons around a loop. Nearly every difference from a solid-fuel reactor "
        "traces back to this one fact.",
    ),
    (
        "Two-region loop",
        "The loop is split into just two zones — in-core and out-of-core — rather than tracking "
        "where each parcel of salt is. That is enough to capture the delayed neutrons that drift "
        "out of the core and decay where they cannot help.",
    ),
    (
        "Online refuelling",
        "Fresh fuel is assumed to be added continuously at whatever rate holds the reaction "
        "steady, so there is no refuelling shutdown and no start-of-cycle to end-of-cycle swing.",
    ),
    (
        "Xenon stripping",
        "Helium bubbling removes dissolved xenon at a single lumped rate. The real off-gas system "
        "is a plant of its own; here it is one efficiency and one time constant.",
    ),
    (
        "Load following",
        "Power follows the heat the plant removes, and temperature feedback does the work. This is "
        "solved as a steady balance at each moment, which is fair over hours but does not resolve "
        "the seconds-long response to a sudden demand change.",
    ),
    (
        "Corrosion is empirical",
        "Metal loss from the vessel is a fitted rate driven by salt temperature, not a chemistry "
        "model. It captures the trend, not the mechanism.",
    ),
    (
        "Graphite replacement",
        "Graphite is swapped once radiation damage reaches a set limit, and the swap is treated as "
        "a fixed-length planned outage.",
    ),
    (
        "Thorium is optional",
        "Breeding thorium into uranium-233 is a separate mode. With it off, none of that chemistry "
        "runs and results are identical to a build without it.",
    ),
    (
        "Efficiency is your assumption",
        "The real MSRE had no turbine — it dumped its heat to the air. Any electrical output shown "
        "here uses a power-cycle efficiency you choose, not a measured value.",
    ),
    (
        "Not modelled",
        "Neutron transport through space, 2-D or 3-D flow, detailed salt chemistry beyond the redox "
        "balance, tritium movement through pipe walls, and pump dynamics beyond a flow setting.",
    ),
)

TOKAMAK_ASSUMPTIONS: tuple[tuple[str, str], ...] = (
    (
        "One average plasma",
        "The plasma is a single reservoir of heat at one average temperature and density. Real "
        "tokamaks are much hotter in the centre than the edge; that shape is not resolved.",
    ),
    (
        "Confinement is measured, not derived",
        "How long heat stays in the plasma comes from a formula fitted to decades of real machine "
        "data, not from first-principles turbulence. This is exactly how ITER and SPARC are "
        "designed, but it means results outside that database are extrapolations.",
    ),
    (
        "Self-limiting by design",
        "That same formula says harder heating leaks heat faster, which is what keeps the burn "
        "stable here — the fusion equivalent of a fuel-temperature feedback.",
    ),
    (
        "Limits are drawn, not simulated",
        "Density, pressure, and current limits are shown as boundaries you can cross on a chart. "
        "The code does not simulate what actually happens when you cross one.",
    ),
    (
        "Disruptions are absent",
        "A real tokamak that crosses a limit can lose its plasma in milliseconds and damage itself. "
        "Nothing here models that event — the limit lines are warnings, not consequences.",
    ),
    (
        "Fixed fuel mix",
        "Deuterium and tritium are held at a 50/50 mix, with helium ash accumulating and diluting "
        "the fuel.",
    ),
    (
        "Per-machine calibration",
        "A single shaping factor is tuned per machine so the model reproduces that machine's "
        "published performance. It is fitted, and it is flagged as such.",
    ),
    (
        "Wall damage is empirical",
        "Neutron damage, tritium breeding, and magnet dose are fitted rate laws over long "
        "timescales, not detailed neutron transport through the blanket.",
    ),
    (
        "Not modelled",
        "Radial profiles, magnetic equilibrium and instabilities, disruptions and runaway "
        "electrons, heating-beam physics, the divertor and exhaust region, and edge pedestal "
        "behaviour.",
    ),
)

_ASSUMPTION_SETS: dict[str, tuple[tuple[str, str], ...]] = {
    "PWR": PWR_ASSUMPTIONS,
    "MSR": MSR_ASSUMPTIONS,
    "TOKAMAK": TOKAMAK_ASSUMPTIONS,
    "HELION": HELION_ASSUMPTIONS,
}


def assumptions_for(reactor: str) -> tuple[tuple[str, str], ...]:
    """
    Assumption list for a reactor key.

    Args:
        reactor: 'PWR', 'MSR', 'Tokamak', or 'Helion' (case-insensitive)
    Returns:
        tuple of (title, text) pairs
    """
    key = reactor.strip().upper()
    if key.startswith("PWR"):
        return PWR_ASSUMPTIONS
    if key.startswith("MSR"):
        return MSR_ASSUMPTIONS
    if key.startswith("TOK"):
        return TOKAMAK_ASSUMPTIONS
    return HELION_ASSUMPTIONS


def _assumptions_html(items: tuple[tuple[str, str], ...]) -> str:
    parts = ['<div class="home-assump-wrap">']
    for idx, (title, text) in enumerate(items, start=1):
        parts.append(
            f'<div class="home-assump-item">'
            f'<span class="home-assump-num">{idx}.</span>'
            f'<span class="home-assump-text"><strong>{title}.</strong> {text}</span>'
            f"</div>"
        )
    parts.append("</div>")
    return "".join(parts)


def render_assumptions_inline(reactor: str) -> None:
    """
    Assumptions list with no expander of its own.

    Used inside the homepage science dropdowns — those are already collapsed, so a second
    nested dropdown would just add a click for no benefit.

    Args:
        reactor: 'PWR', 'MSR', 'Tokamak', or 'Helion'
    """
    inject_dark_theme()
    st.markdown(_ASSUMPTIONS_CSS, unsafe_allow_html=True)
    items = assumptions_for(reactor)
    st.markdown(
        f'<p class="home-assump-heading">Model assumptions &amp; limitations '
        f'({len(items)})</p>{_assumptions_html(items)}',
        unsafe_allow_html=True,
    )


def render_homepage_assumptions(reactor: str, *, key_suffix: str) -> None:
    """Collapsible assumptions list (standalone use outside the science dropdowns)."""
    inject_dark_theme()
    st.markdown(_ASSUMPTIONS_CSS, unsafe_allow_html=True)
    items = assumptions_for(reactor)
    with st.expander(
        f"Model assumptions & limitations ({len(items)})",
        expanded=False,
        key=f"home_assump_{key_suffix}",
    ):
        st.markdown(_assumptions_html(items), unsafe_allow_html=True)
