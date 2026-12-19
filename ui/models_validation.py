# ui/models_validation.py — "Models & Validation" view.
#
# One section per reactor family (how it works, equations with per-equation symbol
# definitions, assumptions, limitations, key constants), then a verification section that
# compares live model outputs with reference values already cited in the repo's specs.
#
# No physics is defined here: model values come from the same physics / solver functions the
# simulators use. Reference values and sources are quoted from SPEC.md, MSRSpec.md,
# TokamakSpec.md and FaithfulHelionSpec.md only.

from __future__ import annotations

from functools import lru_cache
from typing import Callable, NamedTuple

import streamlit as st

import config as cfg
from ui.equations_guide import equation_count, render_equations_for
from ui.homepage import VIEW_HOME
from ui.model_assumptions import assumptions_for, render_assumptions_inline
from ui.theme import inject_dark_theme
from ui.variables_guide import render_key_constants

MODELS_TITLE = "Models & Validation"

FAMILIES: tuple[tuple[str, str], ...] = (
    ("PWR", "Pressurized Water Reactor"),
    ("MSR", "Molten Salt Reactor"),
    ("Tokamak", "Tokamak (Magnetic Fusion)"),
    ("Helion", "Field-Reversed Configuration"),
)

# ─────────────────────────────────────────────────────────────────────────────
# How each machine works — plain language (moved from the homepage)
# ─────────────────────────────────────────────────────────────────────────────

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
        "slows instantly. This feedback is so strong that the reactor regulates itself, settling "
        "at whatever power balances the heat being removed, with no rod motion needed for small changes.",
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
        "no signal, no pump required. Nothing "
        "is modelled as wearing out here: this simulator covers the seconds-to-hours "
        "response, not the plant's aging.",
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
        "machine. This simulator draws those boundaries so you can see them — it does not simulate "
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
        "Helion's proprietary information and is not published — so this simulator refuses to guess "
        "it. You supply that number, and every result says plainly that it was your assumption.",
    ),
    (
        "Honest about neutrons",
        "The main reaction is nearly neutron-free, but deuterium also fuses with itself, and "
        "those side reactions do make neutrons and tritium whether you want them or not. This "
        "simulator counts them. The machine is low-neutron, not neutron-free.",
    ),
]

SCIENCE: dict[str, list[tuple[str, str]]] = {
    "PWR": SCIENCE_PWR,
    "MSR": SCIENCE_MSR,
    "Tokamak": SCIENCE_TOKAMAK,
    "Helion": SCIENCE_FRC,
}

# ─────────────────────────────────────────────────────────────────────────────
# Limitations / validity envelope — where each model stops being trustworthy
# ─────────────────────────────────────────────────────────────────────────────

LIMITATIONS: dict[str, tuple[tuple[str, str], ...]] = {
    "PWR": (
        ("Timescale", "Seconds to about an hour. Fuel burn-up, refuelling and decades-long "
         "material aging are not simulated — those quantities are held fixed."),
        ("Operating range", f"Built around a {cfg.P_RATED_TH / 1e6:,.0f} MWth core near its "
         "rated, start-of-cycle condition. Snapshot combinations of power, boron and flow far from that point are "
         "flagged on screen as outside the valid domain instead of being given a number."),
        ("One-point core", "Power and temperature are core averages. Hot spots, flux tilts and "
         "anything that depends on where in the core something happens are out of reach."),
        ("Safety margins", "The boiling-margin (DNBR) readout uses a simplified correlation with "
         "a calibrated constant; treat it as a teaching indicator, not a licensing number."),
        ("Accident scenarios", "SCRAM, rod ejection, loss of flow, boron dilution and blackout "
         "are representative presets, not the analysis of any specific plant."),
    ),
    "MSR": (
        ("Timescale", "Seconds to hours. Graphite aging, fuel reprocessing and long-term "
         "breeding are not simulated."),
        ("Reference plant", "Anchored to the 8 MWth Molten-Salt Reactor Experiment. Larger "
         "power-plant designs would differ in geometry, flow and feedback strength."),
        ("Feedback strength", "The salt and graphite temperature coefficients are calibrated "
         "values, so the size of the self-regulating response is approximate."),
        ("Load following", "The load-following equations are documented for completeness but "
         "not solved in the live app; the page has no grid-demand input."),
        ("Electricity", "Any electrical output uses an efficiency you choose — the real MSRE "
         "never made electricity."),
    ),
    "Tokamak": (
        ("Steady burn only", "Each result is a steady flat-top operating point. Start-up, "
         "shut-down and how the plasma gets from one state to another are not modelled."),
        ("Inside the database", "Confinement comes from a law fitted to existing machines; "
         "results far outside ITER- and SPARC-like conditions are extrapolations."),
        ("Calibrated to two designs", "A profile factor is fitted per machine so the defaults "
         "land on each design's published fusion power and gain."),
        ("Limits are lines", "Density, pressure and safety-factor limits are drawn as warnings. "
         "Crossing one does not trigger a disruption in the model."),
        ("No wall or blanket", "Neutron wall loading, material damage and tritium breeding are "
         "not computed."),
    ),
    "Helion": (
        ("One pulse", "A single compression pulse, averaged over the plasma volume. Pulse "
         "trains, repetition rate and machine wear are not simulated."),
        ("Published physics floor", "Faithful mode uses classical, published physics only. "
         "Exploration dials show what would have to be true — never a prediction."),
        ("Unknown device numbers", "Helion's energy-recovery efficiency and capacitor energy are "
         "proprietary. The model uses an assumption you can see and change, never a known value."),
        ("Temperature split", "The large ion-to-electron temperature ratio reported for Trenta "
         "is not sustained by classical collisions at burn density in this model."),
        ("No stability simulation", "Shape and stability are checked with simple indicators; "
         "tilt and other magnetic instabilities are not simulated."),
    ),
}

# ─────────────────────────────────────────────────────────────────────────────
# Verification — live model values against in-repo cited references
# ─────────────────────────────────────────────────────────────────────────────

_BOSCH_HALE_CHECK_T_KEV = 50.0
CALIBRATION = "Calibration target"
CHECK = "Independent check"


class ReferenceCase(NamedTuple):
    """One verification row. ``compute`` returns the live model value in ``unit``."""

    family: str
    quantity: str
    compute: Callable[[], float]
    fmt: str            # format spec applied to the live value
    unit: str
    reference: str      # reference value as quoted by the source
    source: str         # in-repo citation
    kind: str           # CALIBRATION (a constant is fitted to it) or CHECK


def _pwr_xe_pcm() -> float:
    from models.pwr import xenon

    return xenon.xenon_reactivity(xenon.xenon_equilibrium(cfg.RATED_FLUX)) * 1e5


def _pwr_sm_pcm() -> float:
    from models.pwr import samarium

    return samarium.samarium_reactivity(samarium.samarium_equilibrium()) * 1e5


def _msr_circulation_pcm() -> float:
    from physics.msr.kinetics import circulation_loss_pcm

    return circulation_loss_pcm(1.0, cfg.MSR_FUEL_CYCLE_ENRICHED_U)


@lru_cache(maxsize=None)
def tokamak_design_point(machine_key: str):
    """Steady operating point at a machine's default (design) sliders — the page's opening state."""
    from physics.tokamak.machines import get_machine
    from solvers.tokamak_short import TokamakDrivers, solve_operating_point

    m = get_machine(machine_key)
    return solve_operating_point(
        TokamakDrivers(
            machine=m, f_G=m.fG_ref, Z_eff=m.Zeff_ref, P_aux_MW=m.P_aux_ref, H98=cfg.TOK_DEFAULT_H98,
        )
    )


def _tok_ref(machine_key: str, field: str) -> float:
    return float(cfg.TOK_MACHINES[machine_key][field])


def _sigma_v_dhe3() -> float:
    from physics.helion.reactivity import sigma_v_dhe3

    return sigma_v_dhe3(_BOSCH_HALE_CHECK_T_KEV)


def _sigma_v_dd() -> float:
    from physics.helion.reactivity import sigma_v_dd_total

    return sigma_v_dd_total(_BOSCH_HALE_CHECK_T_KEV)


_ITER, _SPARC = cfg.TOK_MACHINE_ITER, cfg.TOK_MACHINE_SPARC

REFERENCE_CASES: tuple[ReferenceCase, ...] = (
    ReferenceCase(
        "PWR", "Equilibrium xenon worth at rated flux", _pwr_xe_pcm, ",.0f", "pcm",
        f"≈ {cfg.RHO_XE_EQ_TARGET * 1e5:,.0f} pcm",
        "SPEC.md Phase 1 validation (Eq I.2.2); DERIVATIONS.md RHO_XE_EQ_TARGET", CALIBRATION,
    ),
    ReferenceCase(
        "PWR", "Equilibrium samarium worth", _pwr_sm_pcm, ",.0f", "pcm",
        f"≈ {cfg.RHO_SM_EQ_TARGET * 1e5:,.0f} pcm",
        "SPEC.md Phase 1 validation (Eq I.2.3); DERIVATIONS.md RHO_SM_EQ_TARGET", CALIBRATION,
    ),
    ReferenceCase(
        "MSR", "Delayed-neutron control lost to circulation, nominal flow (U-235)",
        _msr_circulation_pcm, ".0f", "pcm", "≈ 212 pcm (accepted 190–215)",
        "MSRSpec.md S3 — ORNL zero-power experiments on the MSRE (1965); anchor A1 [M-4]", CHECK,
    ),
    ReferenceCase(
        "Tokamak", "ITER fusion power at the design point",
        lambda: tokamak_design_point(_ITER).P_fus / 1e6, ".0f", "MW",
        f"≈ {_tok_ref(_ITER, 'P_fus_ref'):.0f} MW (accepted 400–600)",
        "TokamakSpec.md S1 — ITER Physics Basis (1999); anchor A1", CALIBRATION,
    ),
    ReferenceCase(
        "Tokamak", "ITER fusion gain Q at the design point",
        lambda: tokamak_design_point(_ITER).Q, ".2f", "",
        f"≈ {_tok_ref(_ITER, 'Q_ref'):.0f} (accepted 8–12)",
        "TokamakSpec.md S1 — ITER Physics Basis (1999); anchor A2", CALIBRATION,
    ),
    ReferenceCase(
        "Tokamak", "ITER energy confinement time",
        lambda: tokamak_design_point(_ITER).tau_E, ".2f", "s",
        f"≈ {_tok_ref(_ITER, 'tauE_ref'):.1f} s (accepted 3.0–4.3)",
        "TokamakSpec.md S1, S2 — IPB98(y,2) scaling; anchor A3", CHECK,
    ),
    ReferenceCase(
        "Tokamak", "ITER safety factor q95",
        lambda: tokamak_design_point(_ITER).q95, ".2f", "",
        "≈ 3.0 (accepted 2.7–3.4)",
        "TokamakSpec.md S5 — Troyon et al. (1984), Wesson; anchor A4", CHECK,
    ),
    ReferenceCase(
        "Tokamak", "SPARC fusion gain Q at the design point",
        lambda: tokamak_design_point(_SPARC).Q, ".2f", "",
        f"≈ {_tok_ref(_SPARC, 'Q_ref'):.0f} (accepted 8–14)",
        "TokamakSpec.md S7 — Creely et al., J. Plasma Phys. (2020); anchor A6", CALIBRATION,
    ),
    ReferenceCase(
        "Tokamak", "SPARC fusion power at the design point",
        lambda: tokamak_design_point(_SPARC).P_fus / 1e6, ".0f", "MW",
        f"≈ {_tok_ref(_SPARC, 'P_fus_ref'):.0f} MW (accepted 100–180)",
        "TokamakSpec.md S7 — Creely et al., J. Plasma Phys. (2020); anchor A7", CALIBRATION,
    ),
    ReferenceCase(
        "FRC", f"D–³He fusion reactivity at {_BOSCH_HALE_CHECK_T_KEV:.0f} keV",
        _sigma_v_dhe3, ".3e", "cm³/s", "5.55e-17 cm³/s",
        "FaithfulHelionSpec.md §3.7 validation table — Bosch & Hale (1992)", CHECK,
    ),
    ReferenceCase(
        "FRC", f"D–D fusion reactivity (both branches) at {_BOSCH_HALE_CHECK_T_KEV:.0f} keV",
        _sigma_v_dd, ".3e", "cm³/s", "2.12e-17 cm³/s",
        "FaithfulHelionSpec.md §3.7 validation table — Bosch & Hale (1992)", CHECK,
    ),
)

NOT_YET_VALIDATED: tuple[str, ...] = (
    "PWR accident transients (SCRAM, rod ejection, loss of flow, boron dilution, station "
    "blackout): the scenario inputs are representative presets, and the repo cites no measured "
    "plant transient to compare against.",
    "PWR boiling margin (DNBR) and decay heat: both use simplified project fits with no in-repo "
    "reference value.",
    "MSR self-regulated operating temperatures (MSRSpec.md anchor A12): the equations are "
    "documented, but no live code computes them any more, so there is nothing to compare.",
    "MSR xenon worth with off-gas stripping: set by a calibrated time constant; no published "
    "value is cited in the repo.",
    "Tokamak neutron wall loading (TokamakSpec.md anchor A12): not implemented.",
    "Field-reversed configuration energy gain (Q_eng) and the Trenta ion-to-electron "
    "temperature ratio: the recovery efficiency and capacitor energy are proprietary, and the "
    "spec records that this model does not sustain the published 8:1 temperature ratio.",
)


def model_value(case: ReferenceCase) -> float:
    """Live model value for one reference case."""
    return float(case.compute())


def format_model_value(case: ReferenceCase) -> str:
    """Live model value formatted for the table."""
    return f"{format(model_value(case), case.fmt)} {case.unit}".strip()


# (gate record path, suite result as recorded there, date the record was merged to production)
LATEST_GATE: tuple[str, str, str] = ("docs/gates/phase-g.md", "1161 passed, 3 xfailed", "2026-12-18")


# ─────────────────────────────────────────────────────────────────────────────
# Rendering
# ─────────────────────────────────────────────────────────────────────────────

_MODELS_CSS = """
<style>
.mv-item { color: #c8d8e8; font-size: 0.86rem; line-height: 1.55; margin: 0 0 0.6rem 0; }
.mv-item strong { color: #e8eef4; font-weight: 600; }
section[data-testid="stSidebar"] { display: none; }
</style>
"""


def _items_html(items) -> str:
    return "".join(
        f'<p class="mv-item"><strong>{heading}.</strong> {text}</p>' for heading, text in items
    )


def _go_home() -> None:
    st.session_state["app_view"] = VIEW_HOME


def _render_family(reactor: str, title: str) -> None:
    st.header(title)
    with st.expander("How it works", expanded=False):
        st.markdown(_items_html(SCIENCE[reactor]), unsafe_allow_html=True)
    with st.expander(f"Equations ({equation_count(reactor)})", expanded=False):
        render_equations_for(reactor)
    with st.expander(f"Assumptions ({len(assumptions_for(reactor))})", expanded=False):
        render_assumptions_inline(reactor)
    with st.expander("Limitations and validity envelope", expanded=False):
        st.markdown(_items_html(LIMITATIONS[reactor]), unsafe_allow_html=True)
    with st.expander("Key constants", expanded=False):
        render_key_constants(reactor)


def _render_verification() -> None:
    st.header("Verification")
    st.subheader("Reference cases")
    st.table(
        [
            {
                "Family": c.family,
                "Quantity": c.quantity,
                "Model value": format_model_value(c),
                "Reference value": c.reference,
                "Source": c.source,
                "Type": c.kind,
            }
            for c in REFERENCE_CASES
        ]
    )
    st.caption(
        f"{CALIBRATION}: a model constant was fitted so this value comes out right, so agreement "
        f"is expected. {CHECK}: nothing was fitted to this value."
    )
    st.subheader("Not yet validated")
    st.markdown("\n".join(f"- {item}" for item in NOT_YET_VALIDATED))
    st.subheader("How the app was checked")
    path, result, date = LATEST_GATE
    st.markdown(
        "The app was built in gated phases: each phase ends with a written gate record and an "
        "independent audit before it is merged. Automated tests check every documented equation "
        "against its spec and the code that solves it, every displayed constant against the "
        "model's configuration, and the rendered pages of all four simulators. "
        f"The most recent gate record (`{path}`, {date}) reports the full test suite as "
        f"**{result}** (expected failures mark known limitations)."
    )


def render_models_validation() -> None:
    """Render the Models & Validation view: four family sections, then verification."""
    inject_dark_theme()
    st.markdown(_MODELS_CSS, unsafe_allow_html=True)
    st.button("← Home", key="models_home", on_click=_go_home)
    st.title(MODELS_TITLE)
    st.markdown(
        "What each simulator solves, what it assumes, where it stops being trustworthy, and how "
        "its numbers compare with published reference cases."
    )
    for reactor, title in FAMILIES:
        _render_family(reactor, title)
    _render_verification()
