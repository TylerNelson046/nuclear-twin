# ui/equations_guide.py — Plain-English catalog of every equation the twin solves.
#
# This is the READER-FACING companion to the specs: one entry per governing equation
# (grouped where the spec itself groups them), written for someone who has never opened a
# reactor-physics textbook. No LaTeX, no jargon left unexplained.
#
# Content only — no physics is computed here. Every `label` must exist in its governing
# spec and be cited by real code; tests/test_homepage.py enforces both, so this file
# cannot drift into describing equations the twin does not actually solve.
#
# Governing specs:  PWR → SPEC.md (I.x, LF.x) · MSR → MSRSpec.md [M-n]
#                   Tokamak → TokamakSpec.md [T-n] · Helion FRC → FaithfulHelionSpec.md [H-n]

from __future__ import annotations

from typing import NamedTuple

import streamlit as st

from ui.theme import inject_dark_theme


class EquationDoc(NamedTuple):
    """One reader-facing equation entry."""

    label: str      # spec equation label, e.g. "I.1.1a-c" or "[M-4]"
    name: str       # plain-English name — what a non-specialist would call it
    formula: str    # the actual equation, LaTeX, transcribed from the governing spec
    reads: str      # the formula read aloud in words — the bridge for a non-specialist
    does: str       # what the equation actually computes
    affects: str    # what changes in the app because of it
    why: str        # why it is in the model at all


# A group is (theme, entries). Themes follow the story order of each reactor's dashboard.
EquationGroup = tuple[str, tuple[EquationDoc, ...]]


# ─────────────────────────────────────────────────────────────────────────────
# PWR — SPEC.md Part I + Load Following
# ─────────────────────────────────────────────────────────────────────────────

PWR_EQUATIONS: tuple[EquationGroup, ...] = (
    (
        "Controlling the chain reaction",
        (
            EquationDoc(
                "I.1.1a-b",
                "Six-group point kinetics — how fast power changes",
                "\\frac{dn}{dt}=\\frac{\\rho-\\beta}{\\Lambda}\\,n+\\sum_{i=1}^{6}\\lambda_i C_i\\qquad\\quad\\frac{dC_i}{dt}=\\frac{\\beta_i}{\\Lambda}\\,n-\\lambda_i C_i",
                "The neutron count changes according to how far the reaction sits from balance, divided by how long a neutron lives — plus everything the six delayed families happen to be releasing right now. Each family fills up from fissions and drains away as it decays.",
                "Tracks the neutron population plus six families of delayed neutrons, which "
                "arrive seconds to minutes after the fission that created them instead of "
                "instantly.",
                "Every power reading on the Transient tab, and how quickly the reactor answers "
                "a control-rod movement.",
                "Those delayed neutrons are under 1% of the total, yet they are the entire "
                "reason a reactor can be steered by a human. Without them power would change "
                "faster than any operator or machine could respond, and the reactor would be "
                "uncontrollable.",
            ),
            EquationDoc(
                "I.1.1c",
                "Total reactivity — the running balance",
                "\\rho=\\rho_{ext}+\\rho_{D}+\\rho_{mod}+\\rho_{Xe}+\\rho_{Sm}+\\rho_{boron}",
                "The overall push on the reaction is just the sum of every separate push: rods, hot fuel, hot water, the two poisons, and boron.",
                "Adds up everything pushing the reaction faster or slower: control rods, fuel "
                "temperature, coolant temperature, absorbing poisons, boron, and the fuel's own "
                "surplus.",
                "The reactivity and k-effective readouts, and the sign of every power change.",
                "It collapses a dozen competing effects into one number that tells you whether "
                "power is about to rise, fall, or hold. Zero means steady.",
            ),
            EquationDoc(
                "I.1.2",
                "Doppler feedback — the instant brake",
                "\\rho_{D}=\\alpha_{D}\\,\\bigl(T_{fuel}-T_{fuel,ref}\\bigr)",
                "The hotter the fuel is above its reference, the harder the reaction is pushed down — because the multiplier out front is negative.",
                "As the fuel heats, its uranium atoms jiggle faster and swallow more neutrons "
                "that would otherwise have split an atom, so heating alone slows the reaction.",
                "Fuel temperature, and the way a power spike stops itself before rods can move.",
                "This is the fastest safety mechanism a reactor has: it acts in the fuel itself, "
                "within microseconds, and it always pushes the same way — down. It is why a "
                "well-designed core is self-limiting rather than dependent on a machine reacting "
                "in time.",
            ),
            EquationDoc(
                "I.1.3",
                "Moderator feedback — the coolant's vote",
                "\\rho_{mod}=\\alpha_{mod}\\,\\bigl(T_{mod}-T_{mod,ref}\\bigr)",
                "Same idea for the water: heat it above its reference and the reaction is pushed down, again because the multiplier is negative.",
                "Hotter water is thinner water, and thin water is worse at slowing neutrons down "
                "to the speed where they split uranium — so heating the coolant also slows the "
                "reaction.",
                "Coolant and outlet temperature, and the reactor's response to a flow change.",
                "It is the second self-correcting brake, and keeping it negative is a licensing "
                "requirement. It is slower than Doppler because the heat must first cross from "
                "the fuel into the water.",
            ),
            EquationDoc(
                "I.1.7",
                "Boron — chemistry as a control rod",
                "\\rho_{boron}=-\\,w_{B}\\cdot B",
                "Every part-per-million of boron in the water subtracts a fixed amount of push. More boron, less reaction — in a straight line.",
                "Boron dissolved in the coolant absorbs neutrons everywhere at once, in "
                "proportion to how much is dissolved.",
                "The boron slider and the boron readout on both tabs.",
                "Rods are strong but local; they bend the power shape wherever they sit. Boron "
                "is weak but perfectly even, which makes it the right tool for the slow, "
                "core-wide trim that fuel burn-up demands over months.",
            ),
        ),
    ),
    (
        "Heat and temperature",
        (
            EquationDoc(
                "I.1.4a-b",
                "Two-node heat balance — fuel and coolant",
                "m_f C_{p,f}\\frac{dT_f}{dt}=P-\\frac{T_f-T_c}{R_{fc}}"
                "\n"
                "m_c C_{p,c}\\frac{dT_c}{dt}=\\frac{T_f-T_c}{R_{fc}}-\\dot{m}\\,C_{p,c}\\bigl(T_c-T_{in}\\bigr)",
                "The fuel heats up from fission and cools by handing heat to the water. The water heats up from the fuel and cools by flowing away and being replaced by cold water coming in.",
                "Follows heat from where fission makes it (inside the fuel) into the coolant and "
                "out to the steam plant, as two connected reservoirs.",
                "Fuel and coolant temperatures, outlet temperature, and the margin to boiling.",
                "Temperature is not just an output — it feeds straight back into Doppler and "
                "moderator feedback. Getting the heat path right is what makes those brakes "
                "behave correctly.",
            ),
            EquationDoc(
                "I.2.5a-c",
                "Turning heat into electricity",
                "\\eta_{actual}=\\eta_{Carnot,0}\\cdot\\eta_{turbine}\\cdot\\eta_{gen}\\cdot\\eta_{SG}(t)"
                "\n"
                "P_{elec}=P_{th}\\cdot\\eta_{actual}\\qquad\\quad\\eta_{SG}\\rightarrow\\eta_{SG}\\Bigl(\\tfrac{\\dot m}{\\dot m_{rated}}\\Bigr)^{0.3}",
                "Multiply together every efficiency in the chain — the best any heat engine could do, times the turbine, times the generator, times the ageing steam generator — then multiply that by the reactor's heat to get electricity.",
                "Converts thermal power into electrical output using the steam plant's "
                "efficiency, which is capped by the temperature difference it works across.",
                "The megawatt-electric readout and lifetime energy totals.",
                "A reactor is a heat source; the money is made in the steam plant. This keeps "
                "the electrical number honest rather than assuming a fixed conversion.",
            ),
        ),
    ),
    (
        "Poisons that fight the reaction",
        (
            EquationDoc(
                "I.1.5a-c",
                "Xenon-135 — the poison that outlives the shutdown",
                "\\frac{dI}{dt}=\\gamma_I\\Sigma_f\\phi-\\lambda_I I"
                "\n"
                "\\frac{dXe}{dt}=\\gamma_{Xe}\\Sigma_f\\phi+\\lambda_I I-\\lambda_{Xe}Xe-\\sigma_{Xe}\\phi\\,Xe"
                "\n"
                "\\rho_{Xe}=-K_{Xe}\\cdot Xe",
                "Iodine is made by fission and decays away. Xenon is made by fission AND by that decaying iodine, and it leaves two ways: decaying on its own, or being eaten by neutrons. Kill the neutrons and only one exit remains — which is why xenon piles up after a shutdown.",
                "Tracks iodine-135 decaying into xenon-135, the single most neutron-hungry "
                "substance in the core, and the two ways xenon leaves: decaying, or being burned "
                "up by the neutrons it absorbs.",
                "The xenon reactivity trace, the post-shutdown xenon peak, and the load-following "
                "see-saw.",
                "Xenon is why a tripped reactor can be impossible to restart for a day: with the "
                "flux gone, nothing burns the xenon away but iodine keeps decaying into more of "
                "it. Misjudging this contributed to Chernobyl. It has to be modelled properly.",
            ),
            EquationDoc(
                "I.1.6a-c",
                "Samarium-149 — the poison that never leaves",
                "\\frac{dPm}{dt}=\\gamma_{Pm}\\Sigma_f\\phi-\\lambda_{Pm}Pm"
                "\n"
                "\\frac{dSm}{dt}=\\lambda_{Pm}Pm-\\sigma_{Sm}\\phi\\,Sm"
                "\n"
                "\\rho_{Sm}=-K_{Sm}\\cdot Sm",
                "Promethium is made by fission and decays into samarium. Samarium has no decay term at all — its only exit is being eaten by neutrons. Switch the neutrons off and it simply accumulates.",
                "Tracks promethium-149 decaying into samarium-149, which unlike xenon is stable "
                "and can only be removed by neutrons burning it away.",
                "The samarium trace, and the reactivity you must have in hand after an outage.",
                "Because samarium is stable, shutting down does not clear it — it builds to a "
                "peak and stays. Modelling it as decaying would understate how much reactivity "
                "a restart needs.",
            ),
            EquationDoc(
                "I.2.2",
                "Xenon shortcut for long runs",
                "Xe_{eq}=\\frac{(\\gamma_I+\\gamma_{Xe})\\,\\Sigma_f\\,\\phi}{\\lambda_{Xe}+\\sigma_{Xe}\\,\\phi}",
                "Set the xenon equation's rate of change to zero and solve: everything being made equals everything leaving. That settled value is what you get after a day at steady power.",
                "Replaces the full xenon chain with its settled value, valid once the reactor has "
                "held steady power for a day or more.",
                "Lifetime-tab trends across months and years.",
                "Solving the full chain across 60 years would take hours and tell you nothing "
                "extra — over those spans xenon is always at its settled value anyway.",
            ),
            EquationDoc(
                "I.2.3",
                "Samarium shortcut for long runs",
                "Sm_{eq}=\\frac{\\gamma_{Pm}\\,\\Sigma_f}{\\sigma_{Sm}}",
                "Do the same for samarium, and the flux cancels out entirely — so the settled amount is the same whether you run at full power or half power. A genuinely surprising result.",
                "The same idea for samarium: its settled value at a given power.",
                "Lifetime-tab poison trends.",
                "Same reason as xenon — the fast detail averages out over months, so keeping it "
                "would cost time and buy nothing.",
            ),
        ),
    ),
    (
        "The fuel cycle",
        (
            EquationDoc(
                "I.2.1a-c",
                "Burn-up — the fuel wearing out",
                "\\frac{dBU}{dt}=\\frac{P_{th}}{M_U\\cdot E_{fission/kg}}"
                "\n"
                "\\frac{dN_{U235}}{dt}=-\\sigma_f\\,\\phi\\,N_{U235}\\qquad\\frac{dN_{Pu239}}{dt}=\\sigma_c\\phi N_{U238}-\\sigma_f\\phi N_{Pu239}",
                "Energy pulled per tonne of fuel just accumulates with power over time. Meanwhile uranium-235 is steadily used up, and plutonium is quietly bred from uranium-238 and then burned as well.",
                "Counts energy pulled from each tonne of uranium, which is the honest measure of "
                "how used-up the fuel is.",
                "The burn-up readout, when refuelling is due, and how much surplus reactivity is "
                "left.",
                "Fuel does not run out suddenly; it fades. Burn-up is the odometer that decides "
                "when a cycle must end.",
            ),
            EquationDoc(
                "I.2.4",
                "Boron let-down — following the fuel down",
                "B(t)=B_{BOC}\\left[\\,1-\\frac{BU(t)}{BU_{EOC}}\\,\\right]",
                "Boron starts at its beginning-of-cycle value and falls in a straight line to zero as the fuel burns toward its end-of-cycle limit. Run out of boron to remove and the cycle is over.",
                "Steadily dilutes boron as fuel burns, so the shrinking surplus and the shrinking "
                "poison cancel out and the reaction stays exactly balanced.",
                "The boron curve over a cycle, and the sawtooth on the Lifetime tab.",
                "This is the single clearest picture of a solid-fuel cycle: fresh fuel needs "
                "heavy poisoning, worn fuel needs none, and the day you run out of boron to "
                "remove is the day the cycle ends.",
            ),
        ),
    ),
    (
        "Refuelling",
        (
            EquationDoc(
                "I.3.1",
                "The 30-day outage",
                "\\text{Phase 1: }0\\text{–}2\\,\\text{d}\\;\\;\\rightarrow\\;\\;\\text{Phase 2: }2\\text{–}22\\,\\text{d}\\;\\;\\rightarrow\\;\\;\\text{Phase 3: }22\\text{–}24\\,\\text{d}\\;\\;\\rightarrow\\;\\;\\text{Phase 4: }24\\text{–}30\\,\\text{d}",
                "Thirty days in four stages: shut down, swap the fuel, run low-power physics tests, then climb slowly back to full power.",
                "Walks through the real refuelling sequence in four stages: shut down, swap fuel, "
                "low-power testing, then a slow climb back to full power.",
                "The outage gap on the Lifetime tab and the capacity-factor dip it causes.",
                "Refuelling is not a reset button. It is a month with the plant earning nothing, "
                "and that month is most of why a PWR's capacity factor is what it is.",
            ),
            EquationDoc(
                "I.3.2",
                "What poisons do while shut down",
                "Xe(t),\\;Sm(t)\\;\\;\\text{from [I.1.5], [I.1.6] with }\\phi=0",
                "It is not a separate model — it is the very same poison equations with the neutron flux set to zero. Removing that one term is what makes xenon peak and samarium climb.",
                "Follows xenon and samarium through the shutdown, when neutrons are no longer "
                "burning either of them away.",
                "The poison peaks shown during an outage.",
                "It shows why the timing of a restart is constrained by physics rather than by "
                "how fast the work gets done.",
            ),
            EquationDoc(
                "I.3.3a-c",
                "What a fuel swap resets",
                "BU_{new}=\\tfrac{2}{3}\\,BU_{prev}\\qquad{}B(t_{BOC})=B_{BOC}\\qquad{}Sm_{new}=\\tfrac{2}{3}\\,Sm_{prev}",
                "Only a third of the fuel is swapped, so the new cycle keeps two-thirds of the old burn-up and two-thirds of the old samarium. Boron alone goes back to full.",
                "Sets the new cycle's starting burn-up, boron, and samarium once fresh fuel is "
                "loaded — at the end of the swap, not at the start of the outage.",
                "The start of each new cycle on the Lifetime tab.",
                "Only about a third of the fuel is replaced at a time, so a new cycle starts from "
                "a blend of fresh and part-used fuel, not from zero.",
            ),
            EquationDoc(
                "I.3.4",
                "The 1%-per-hour climb back",
                "\\frac{dP_{set}}{dt}=r_{ramp}\\cdot P_{rated},\\qquad r_{ramp}=1\\,\\%/\\text{hr}=2.78\\times10^{-6}\\;\\text{s}^{-1}",
                "Power may only rise at a fixed, deliberately slow rate — one percent of full power per hour, so a full day from cold to full output.",
                "Caps how fast power may rise after refuelling — a full day from zero to full "
                "power.",
                "The power ramp after every outage.",
                "Push fresh ceramic fuel too fast and it expands into its metal tube and cracks "
                "it. The limit is a real industry rule protecting real hardware.",
            ),
        ),
    ),
    (
        "Following the grid",
        (
            EquationDoc(
                "LF.1",
                "The load-following controller",
                "\\rho_{ext}(t)=K_P\\left[P_{set}(t)-P(t)\\right]+K_I\\!\\int\\!\\left[P_{set}-P\\right]dt",
                "Look at the gap between the power you want and the power you have. React to the gap now, and also to how long it has been there. Add both together, and that is how much to move the rods and boron.",
                "A controller that watches the gap between the power the grid wants and the power "
                "the reactor is making, and trims rods and boron to close it.",
                "The load-following day view: the daily power swing and the reactivity operators "
                "must manage.",
                "It shows the real cost of following demand in a solid-fuel reactor. Big swings "
                "need boron, which takes ~30 minutes to move — so a PWR chases the grid, it does "
                "not track it. Compare the MSR, which needs almost no intervention at all.",
            ),
            EquationDoc(
                "LF.2",
                "Power defect — the price of changing power",
                "\\rho_{defect}=\\alpha_D\\,\\Delta T_{fuel}+\\alpha_{mod}\\,\\Delta T_{mod}",
                "Going up in power heats the fuel and the water, and both of those push the reaction down. Add the two together and that is the price you must pay in advance to move at all.",
                "Totals the reactivity that Doppler and moderator feedback silently take away as "
                "the core heats up on the way to full power.",
                "How much reactivity must be in hand before a power increase.",
                "The same feedbacks that make the reactor safe also fight every power rise. This "
                "is what an operator must pay to move, and it is why you cannot simply demand "
                "more power.",
            ),
        ),
    ),
    (
        "Growing old",
        (
            EquationDoc(
                "I.4.1a-b",
                "Vessel embrittlement — the clock that ends the plant",
                "\\frac{d\\Phi}{dt}=\\phi_{RPV}\\qquad\\quad\\Delta DBTT=CF\\cdot f(Cu,Ni)\\cdot\\Phi^{0.3028}",
                "Neutron exposure just piles up over the years. The steel's brittleness grows with that exposure — but raised to a power well under one, so damage accrues fast early and then slows.",
                "Adds up neutron damage to the steel pressure vessel and converts it into the "
                "temperature below which the steel turns brittle instead of tough.",
                "Vessel fluence and embrittlement readouts, and licensed life remaining.",
                "The vessel is the one component that can never be replaced, so its slow "
                "embrittlement sets the plant's true lifetime. This uses the same correlation "
                "regulators use.",
            ),
            EquationDoc(
                "I.4.2a-b",
                "Steam plant fouling",
                "\\frac{d\\eta_{SG}}{dt}=-k_{SG}\\cdot\\eta_{SG}\\qquad\\quad\\eta_{SG}^{+}=\\eta_{SG}^{-}\\left(1-0.5\\,\\Delta f_{plug}\\right)",
                "Efficiency decays by a fixed fraction of itself each year — a slow, steady fade. Plugging leaky tubes at an outage knocks it down a further step.",
                "Slowly reduces steam-generator efficiency as tubes foul and plug over decades.",
                "Electrical output drifting down over plant life even at constant reactor power.",
                "It is why an old plant makes less electricity from the same heat — a real "
                "revenue effect that a fixed efficiency would hide.",
            ),
            EquationDoc(
                "I.4.3a-b",
                "Fuel cladding corroding",
                "\\delta_{ox}(t)=A_{ox}\\,t^{1/3}\\qquad\\quad{}H_{pickup}=f_H\\cdot\\delta_{ox}",
                "The oxide layer grows as the cube root of time — quick at first, then progressively slower as the layer shields the metal beneath. Hydrogen soaked up by the metal tracks that thickness.",
                "Grows the oxide layer on the metal tubes holding the fuel, following a rate law "
                "measured for that alloy.",
                "The cladding oxide readout and its safety margin.",
                "Those tubes are the first barrier between fuel and coolant. The oxide thickness "
                "is a licensing limit and helps decide how long fuel may stay in the core.",
            ),
            EquationDoc(
                "I.4.4",
                "Concrete shield aging",
                "f'_{c}(t)=f'_{c,0}\\cdot\\exp\\!\\left(-k_{rad}\\,\\Phi_{\\gamma}(t)\\right)",
                "The concrete's strength decays exponentially with the radiation dose it has absorbed.",
                "Tracks radiation and heat dose to the concrete biological shield around the "
                "vessel.",
                "A long-term aging readout on the Lifetime tab.",
                "Concrete is easy to forget because it never moves, but it also cannot be "
                "replaced, so its dose matters for life extension past 40 years.",
            ),
        ),
    ),
)


# ─────────────────────────────────────────────────────────────────────────────
# MSR — MSRSpec.md [M-n]
# ─────────────────────────────────────────────────────────────────────────────

MSR_EQUATIONS: tuple[EquationGroup, ...] = (
    (
        "Kinetics when the fuel flows",
        (
            EquationDoc(
                "[M-1]",
                "Neutron population with flowing fuel",
                "\\frac{dn}{dt}=\\frac{\\rho-\\beta}{\\Lambda}\\,n+\\sum_{i=1}^{6}\\lambda_i C_i^{\\,core}",
                "Identical to the PWR's version but for one detail that changes everything: the sum counts only the delayed-neutron parents still inside the core. Whatever has flowed down the pipe does not count.",
                "Tracks the neutron population, but counts delayed neutrons only from fuel "
                "currently inside the core.",
                "Every power reading on the MSR Transient tab.",
                "In a solid-fuel reactor every delayed neutron is born where its parent fissioned. "
                "Here the parent has flowed down the pipe. This equation is where that difference "
                "enters.",
            ),
            EquationDoc(
                "[M-2] [M-3]",
                "Delayed neutrons riding around the loop",
                "\\frac{dC_i^{core}}{dt}=\\frac{\\beta_i}{\\Lambda}n-\\lambda_i C_i^{core}-\\frac{C_i^{core}}{\\tau_{core}}+\\frac{C_i^{loop}}{\\tau_{loop}}"
                "\n"
                "\\frac{dC_i^{loop}}{dt}=\\frac{C_i^{core}}{\\tau_{core}}-\\lambda_i C_i^{loop}-\\frac{C_i^{loop}}{\\tau_{loop}}",
                "Delayed-neutron parents are made in the core, decay wherever they are, wash out to the loop, and wash back in again. The two transit times are just how long the salt spends in each half of the circuit.",
                "Splits the loop into in-core and out-of-core and moves the delayed-neutron "
                "parents between them at the pump's speed.",
                "The precursor chart, and how the reactor responds to a pump change.",
                "The parents take about 25 seconds to go around, and many decay while outside the "
                "core — where the neutron they release is simply lost.",
            ),
            EquationDoc(
                "[M-4]",
                "Delayed neutrons lost to circulation",
                "\\beta_{i,eff}=\\beta_i\\cdot\\frac{\\lambda_i+1/\\tau_{loop}}{\\lambda_i+1/\\tau_{loop}+1/\\tau_{core}}\\qquad\\Delta\\beta_{circ}=\\beta-\\beta_{eff}",
                "Freeze the flowing balance and solve it: each family keeps only the fraction that manages to decay before being swept out. What is left over is the control you lost purely to pumping.",
                "Works out what fraction of delayed neutrons are wasted at a given flow rate.",
                "The effective-delayed-fraction readout and its flow curve.",
                "Roughly 200 pcm of control is lost purely because the fuel moves — and it comes "
                "back if the pump stops. That is a genuinely strange, MSR-only behaviour, and it "
                "matches the real MSRE measurement.",
            ),
        ),
    ),
    (
        "Why it self-regulates",
        (
            EquationDoc(
                "[M-5]",
                "Fuel-salt feedback — the instant brake",
                "\\rho_{fuel}=\\alpha_{fuel}\\,\\bigl(T_{fuel}-T_{fuel,ref}\\bigr)",
                "The same shape as a PWR's fuel feedback, but roughly three times stronger — because here the fuel expanding IS the fuel leaving the core.",
                "As the salt heats it expands, pushing uranium out of the core, so the reaction "
                "slows immediately.",
                "The self-limiting behaviour on the Transient tab, and load following.",
                "This is the MSR's defining safety feature and it is stronger and faster than a "
                "PWR's, because the fuel expanding IS the fuel leaving. It is why the reactor can "
                "follow demand with the control rods parked.",
            ),
            EquationDoc(
                "[M-6]",
                "Graphite feedback — the slow vote",
                "\\rho_{graph}=\\alpha_{graph}\\,\\bigl(T_{graph}-T_{graph,ref}\\bigr)",
                "The graphite's own contribution, smaller than the salt's and arriving later because graphite is heavy and slow to warm.",
                "The graphite moderator's own temperature effect, which lags because graphite is "
                "heavy and slow to heat.",
                "The reactivity breakdown, and the slower part of a transient.",
                "It is smaller and later than the salt's response, which matters: the fast brake "
                "acts first, and the graphite only catches up seconds later.",
            ),
            EquationDoc(
                "[M-7]",
                "Total reactivity",
                "\\rho=\\rho_{ext}+\\rho_{fuel}+\\rho_{graph}+\\rho_{xe}+\\rho_{sm}+\\rho_{control}",
                "Add up every push on the reaction, exactly as the PWR does — only the ingredients differ.",
                "Adds up rods, salt temperature, graphite temperature, and poisons.",
                "The reactivity readout and the criticality balance.",
                "As in a PWR, one number that says which way power is heading.",
            ),
            EquationDoc(
                "[M-8a-c]",
                "Three-node heat balance",
                "m_f C_{p,f}\\frac{dT_{fuel}}{dt}=P-\\frac{T_{fuel}-T_{graph}}{R_{fg}}-\\dot{m}_f C_{p,f}\\bigl(T_{fuel}-T_{hx}\\bigr)"
                "\n"
                "m_g C_{p,g}\\frac{dT_{graph}}{dt}=\\gamma_g P+\\frac{T_{fuel}-T_{graph}}{R_{fg}}"
                "\n"
                "m_h C_{p,h}\\frac{dT_{hx}}{dt}=\\dot{m}_f C_{p,f}\\bigl(T_{fuel}-T_{hx}\\bigr)-Q_{secondary}",
                "Three connected tanks of heat. The salt is heated by fission and cooled by the graphite and by flowing onward. The graphite is heated directly by radiation and by the salt. The heat exchanger takes what the salt brings and gives it to the load.",
                "Follows heat through the salt in the core, the graphite, and the heat exchanger "
                "where the load takes it away.",
                "All MSR temperatures and the core temperature rise.",
                "The graphite ends up slightly hotter than the salt, because radiation deposits "
                "heat directly in it. That is intended physics, not an error.",
            ),
        ),
    ),
    (
        "Poisons — and getting rid of them",
        (
            EquationDoc(
                "[M-9a-c]",
                "Xenon, and bubbling it out",
                "\\frac{dI}{dt}=\\gamma_I\\Sigma_f\\phi-\\lambda_I I"
                "\n"
                "\\frac{dXe}{dt}=\\gamma_{Xe}\\Sigma_f\\phi+\\lambda_I I-\\lambda_{Xe}Xe-\\sigma_{Xe}\\phi Xe\\;\\underbrace{-\\;\\varepsilon_{strip}\\frac{Xe}{\\tau_{strip}}}_{\\text{off-gas}}"
                "\n"
                "\\rho_{xe}=-K_{Xe}\\cdot Xe",
                "The PWR's xenon equations with exactly one term added on the end: a third exit door, opened by bubbling helium through the salt. Set the stripping to zero and that term vanishes, leaving the PWR's chain untouched.",
                "The same xenon chain a PWR has, plus one extra term: helium bubbled through the "
                "salt strips dissolved xenon out continuously.",
                "The xenon readout, and the off-gas toggle.",
                "This is a liquid-fuel superpower. A gas can be bubbled out of a liquid; it "
                "cannot be bubbled out of a solid pellet. Turn stripping off and the MSR's xenon "
                "behaves like a PWR's — the toggle demonstrates exactly what the plant buys.",
            ),
            EquationDoc(
                "[M-10a-b]",
                "Samarium",
                "\\frac{dPm}{dt}=\\gamma_{Pm}\\Sigma_f\\phi-\\lambda_{Pm}Pm\\qquad\\frac{dSm}{dt}=\\lambda_{Pm}Pm-\\sigma_{Sm}\\phi\\,Sm",
                "Promethium decays into samarium, and samarium only leaves by being eaten by neutrons — identical to the PWR by design.",
                "The stable poison, same as a PWR, with optional slow removal by salt cleanup.",
                "The samarium readout on the Lifetime tab.",
                "Kept identical to the PWR on purpose, so any difference you see comes from the "
                "MSR's chemistry rather than from a different model.",
            ),
        ),
    ),
    (
        "Fuel that never leaves",
        (
            EquationDoc(
                "[M-11a-c]",
                "Burn-up with continuous top-up",
                "\\frac{dBU}{dt}=\\frac{P}{M_{HM}}\\qquad\\frac{dN_{fiss}}{dt}=-\\sigma_a\\phi N_{fiss}+F_{feed}(t)"
                "\n"
                "F_{feed}\\;\\text{chosen so}\\;k_{excess}\\approx0",
                "Energy per tonne piles up as usual. But fuel is burned away and topped up at the same time, with the top-up rate set to whatever holds the reaction exactly balanced — so there is never a start or an end to a cycle.",
                "Counts energy per tonne of fuel while fresh fuel is fed in at whatever rate "
                "holds the reaction steady.",
                "The burn-up curve on the Lifetime tab — a smooth climb with no sawtooth.",
                "This is the whole fuel-cycle argument for molten salt. There is no cycle to end, "
                "no boron curve, and no refuelling shutdown. The missing sawtooth IS the result.",
            ),
            EquationDoc(
                "[M-18]",
                "Choosing the fuel",
                "\\text{THORIUM}\\Rightarrow(\\beta_i,\\lambda_i,\\Lambda)\\leftarrow{}^{233}\\text{U}\\;\\;(\\beta\\approx0.00264)"
                "\n"
                "\\text{ENRICHED\\_U}\\Rightarrow(\\beta_i,\\lambda_i,\\Lambda)\\leftarrow{}^{235}\\text{U}\\;\\;(\\beta=0.006502)",
                "Not a new equation at all — just a different set of numbers dropped into the same ones. Uranium-233 gives only about 40% as many delayed neutrons, so the reactor becomes twitchier.",
                "Swaps the delayed-neutron data between uranium-235 and uranium-233 and switches "
                "the breeding chain on.",
                "The fuel-cycle selector, and every kinetics number downstream of it.",
                "Uranium-233 gives only about 40% as many delayed neutrons, so a thorium machine "
                "is inherently twitchier. Same equations, different constants.",
            ),
            EquationDoc(
                "[M-19a-c]",
                "Breeding thorium into fuel",
                "\\frac{dN_{Th}}{dt}=-\\sigma_a\\phi N_{Th}+F_{feed,Th}"
                "\n"
                "\\frac{dN_{Pa}}{dt}=\\sigma_c\\phi N_{Th}-\\lambda_{Pa}N_{Pa}-(1-p_{tank})\\sigma_a\\phi N_{Pa}"
                "\n"
                "\\frac{dN_{U3}}{dt}=\\lambda_{Pa}N_{Pa}-\\sigma_a\\phi N_{U3}",
                "Thorium catches a neutron and becomes protactinium. Protactinium takes about a month to decay into usable uranium-233. Pull the protactinium out of the neutron flux while it waits and it survives that month — leave it in and some of it is destroyed before it ever becomes fuel.",
                "Follows thorium absorbing a neutron, becoming protactinium, then decaying into "
                "usable uranium-233 over about a month.",
                "The breeding-chain chart in thorium mode.",
                "Thorium is not fuel — it is a rock that becomes fuel. The 27-day wait is real "
                "and has a real consequence: fuel keeps appearing for weeks after shutdown.",
            ),
            EquationDoc(
                "[M-20]",
                "Breeding ratio",
                "CR=\\frac{\\sigma_{c,Th}\\,\\phi\\,N_{Th}}{\\sigma_{a,U3}\\,\\phi\\,N_{U3}}",
                "Fuel being created divided by fuel being destroyed. Above one, the reactor is making more than it burns.",
                "Divides fuel created by fuel destroyed.",
                "The breeding-ratio readout.",
                "Above 1.0 the reactor makes more fuel than it burns. This is the number the "
                "entire thorium argument rests on — and it is contingent on aggressive online "
                "reprocessing, which the model states plainly rather than hides.",
            ),
            EquationDoc(
                "[M-21]",
                "Reactivity in the pipeline",
                "\\Delta\\rho_{Pa\\text{-}reserve}\\;\\propto\\;N_{Pa}",
                "However much protactinium is sitting in the tank right now is fuel that has not arrived yet — reactivity already in the pipeline.",
                "Estimates the fuel still to be born from protactinium already made.",
                "A post-shutdown readout in thorium mode.",
                "A shut-down thorium reactor keeps gaining fuel for weeks. That is reactivity you "
                "must account for before restarting.",
            ),
        ),
    ),
    (
        "Growing old",
        (
            EquationDoc(
                "[M-12a-b]",
                "Salt chemistry and metal loss",
                "R_{redox}=\\frac{[U(IV)]}{[U(III)]}\\qquad\\frac{d\\,Corr}{dt}=k_{corr}\\cdot\\frac{R_{redox}}{R_{set}}\\cdot\\exp\\!\\left(\\frac{T_{fuel}-T_{ref}}{100}\\right)",
                "How aggressive the salt is toward metal depends on its chemistry, which operators hold steady — and on temperature, which climbs sharply in the exponential. Since temperature barely moves here, this ticks along at a near-constant rate.",
                "Tracks how oxidising the salt is and converts that into metal slowly leached out "
                "of the vessel wall.",
                "The corrosion readout and its lifetime chart.",
                "Corrosion is driven by temperature, and temperature barely moves here — so this "
                "runs on the calendar. It is the one aging clock that load following cannot slow "
                "down.",
            ),
            EquationDoc(
                "[M-13a-b]",
                "Graphite damage and replacement",
                "\\frac{d\\Phi_g}{dt}=\\phi_{fast}\\cdot n\\qquad\\quad\\text{replace when}\\;\\;\\Phi_g\\geq\\Phi_{g,limit}",
                "Radiation damage to the graphite builds in proportion to power — run at half power and it accrues half as fast. Hit the limit and the graphite is swapped, resetting the count to zero.",
                "Accumulates radiation damage in the graphite and swaps it once a limit is hit.",
                "The graphite-life readout, the sawtooth fluence chart, and outage windows.",
                "Graphite swells and cracks under radiation. Replacing it is the MSR's only "
                "planned outage — and because damage tracks power, running at reduced power "
                "genuinely postpones it.",
            ),
            EquationDoc(
                "[M-14]",
                "Vessel embrittlement",
                "\\frac{d\\Phi_v}{dt}=\\phi_{vessel}\\cdot n\\qquad\\quad\\Delta DBTT_v=k_v\\sqrt{\\Phi_v/10^{21}}",
                "Vessel exposure accumulates with power, and brittleness grows as its square root — fast at first, then slower.",
                "Neutron damage to the vessel alloy, using the same form as the PWR with a "
                "smaller coefficient.",
                "The vessel readouts on the Lifetime tab.",
                "Deliberately the same shape as the PWR equation so the two can be compared "
                "honestly. The MSR vessel sees a gentler neutron environment.",
            ),
        ),
    ),
    (
        "Plant and safety",
        (
            EquationDoc(
                "[M-15]",
                "Heat to electricity",
                "P_{electric}=\\eta_{thermal}\\cdot P_{thermal}",
                "Heat times an efficiency. That efficiency is a number you supply, not one the model claims to know.",
                "Multiplies thermal power by an efficiency you choose.",
                "The megawatt-electric readout.",
                "The real MSRE had no turbine at all — it dumped its heat to the air. Rather than "
                "invent an efficiency, the model asks you for one and labels it as yours.",
            ),
            EquationDoc(
                "[M-16a-c]",
                "The freeze plug and drain tank",
                "\\text{melt when}\\;T_{plug}\\geq T_{melt}\\;\\;\\rightarrow\\;\\;\\text{drain in}\\;t_{drain}\\;\\;\\rightarrow\\;\\;P_{decay}(t)=P_0\\cdot f_{ANS\\text{-}5.1}(t)",
                "Too hot, and the plug melts. The fuel falls into a tank shaped so it cannot sustain a reaction. What is left is decay heat, which fades along a standard curve.",
                "Melts a deliberately frozen salt plug when cooling is lost, drains the fuel into "
                "a tank that cannot sustain a reaction, and tracks the leftover heat.",
                "The passive-safety readouts.",
                "Safety by gravity and a melting plug, needing no power, no operator, and no "
                "signal. If the plant loses electricity the fuel simply falls somewhere safe.",
            ),
            EquationDoc(
                "[M-17a-b]",
                "Availability and capacity factor",
                "AF=1-\\frac{\\sum\\text{maintenance}}{\\text{elapsed}}\\qquad\\quad{}CF=AF\\cdot n",
                "Availability is the share of time the plant could have run. Capacity is that same share times how hard you actually ran it. They only match when you run flat out.",
                "Two separate numbers: could the plant have run, and did it actually run at full "
                "power.",
                "Both factor readouts and the availability chart.",
                "They are only the same number at steady full power. Keeping them apart is what "
                "lets the twin say honestly that a load-following shortfall is a choice, not a "
                "breakdown.",
            ),
        ),
    ),
    (
        "Following the grid",
        (
            EquationDoc(
                "[M-22a-b]",
                "The load drives, the reactor follows",
                "Q_{secondary}(t)=P_0\\cdot D(t)\\qquad\\Longrightarrow\\qquad{}n(t)\\rightarrow D(t)",
                "The grid's demand sets how much heat gets pulled out. Reactor power then simply goes wherever that demand puts it — no one commands the reactor at all.",
                "The grid's demand sets how much heat the plant pulls out, and reactor power "
                "follows it.",
                "The daily power curve in the load-following day view.",
                "This is backwards from a PWR, and it is the heart of the MSR operating story. "
                "Nobody commands the reactor; they command the steam plant, and the reactor "
                "answers.",
            ),
            EquationDoc(
                "[M-22c-e]",
                "Temperature pinned by criticality",
                "0=(\\alpha_f+\\alpha_g)\\bigl(T_{fuel}-T_{fuel,rated}\\bigr)+\\alpha_g\\Delta T_{fg}+\\delta\\rho_{Xe}+\\rho_{ext}"
                "\n"
                "\\Delta T_{core}=\\frac{n\\,P_0}{\\dot{m}_f C_{p,f}}\\qquad{}T_{out}=T_{fuel}+\\tfrac{\\Delta T_{core}}{2}\\qquad{}T_{in}=T_{fuel}-\\tfrac{\\Delta T_{core}}{2}",
                "The core must stay exactly balanced, and the only free quantity is temperature — so temperature is forced to wherever balance demands. The hot and cold legs then sit an equal distance either side of that average, spreading apart as power rises.",
                "Solves the balance that says the core must stay exactly critical, which fixes "
                "the average salt temperature and lets the hot and cold legs spread around it.",
                "The temperature chart in the day view, and the core temperature swing.",
                "The strongest check in the whole MSR model: solving this at full power "
                "reproduces the real MSRE's measured temperatures — 649 °C average, 663 out, 635 "
                "in — without being told them.",
            ),
            EquationDoc(
                "[M-22f]",
                "Freeze margin",
                "M_{freeze}=T_{in}-T_{liquidus}\\;>\\;0",
                "How far the coldest salt in the loop sits above the temperature where it starts to solidify. This must never reach zero.",
                "Measures how far the coldest salt sits above the temperature where it starts "
                "turning solid.",
                "The freeze-margin readout on both the Lifetime tab and the day view.",
                "A hazard with no PWR equivalent. The fuel is only fuel while it is liquid — let "
                "it freeze in a pipe and the plant is finished.",
            ),
            EquationDoc(
                "[M-22g-h]",
                "Two ways to run the manoeuvre",
                "\\textbf{Rods parked:}\\;\\;\\rho_{ext}\\equiv0\\;\\Rightarrow\\;T_{fuel}=T_{rated}-\\frac{\\alpha_g\\Delta T_{fg}+\\delta\\rho_{Xe}}{\\alpha_f+\\alpha_g}"
                "\n"
                "\\textbf{Outlet held:}\\;\\;T_{out}\\equiv T_{rated}\\;\\Rightarrow\\;\\rho_{ext}=-\\bigl[(\\alpha_f+\\alpha_g)\\Delta T_{fuel}+\\alpha_g\\Delta T_{fg}+\\delta\\rho_{Xe}\\bigr]",
                "One equation, two ways to use it. Fix the rods at zero and solve for temperature. Or fix the outlet temperature and solve for the rods. Same physics, different unknown.",
                "Either park the rods and let temperature float, or trim the rods to hold the "
                "outlet temperature steady — the same balance solved for a different unknown.",
                "The control-mode selector and the rod-trim readout.",
                "Both are documented real schemes. Parked rods need zero operator action; the "
                "MSRE's own scheme needs under 100 pcm. Either way it is a rounding error next to "
                "a PWR's boron-and-rod juggling.",
            ),
            EquationDoc(
                "[M-22i]",
                "How fast it can ramp",
                "\\dot{P}_{MSR}\\approx5\\;\\%/\\text{min}\\qquad\\text{vs}\\qquad\\dot{P}_{PWR}=1\\;\\%/\\text{hr}",
                "Roughly three hundred times faster than a PWR can move.",
                "Reports the routine ramp rate an MSR can sustain.",
                "A comparison figure in the day view.",
                "About 5% per minute against a PWR's 1% per hour — roughly 300× faster, because "
                "there is no solid fuel to crack and no xenon to fight.",
            ),
            EquationDoc(
                "[M-22j]",
                "Averaging the day into a lifetime",
                "n_{daily}=\\frac{5\\,D_{high}+3\\,D_{low}}{8}\\qquad{}n_{weekly}=\\frac{d\\cdot n_{daily}+(7-d)\\,D_{high}}{7}",
                "Twelve hours high, six hours low, and three-hour ramps between — average that out and you get the day. Average the manoeuvring days against the flat weekend days and you get the week.",
                "Reduces the daily swing to one weekly-average power and ages the plant at that.",
                "Every lifetime number when load following is on.",
                "Uses the identical daily pattern as the PWR, so the two reactors face the same "
                "grid duty and the comparison actually means something.",
            ),
        ),
    ),
)


# ─────────────────────────────────────────────────────────────────────────────
# Tokamak — TokamakSpec.md [T-n]
# ─────────────────────────────────────────────────────────────────────────────

TOKAMAK_EQUATIONS: tuple[EquationGroup, ...] = (
    (
        "The machine and the plasma",
        (
            EquationDoc(
                "[T-1]",
                "Plasma size",
                "V=2\\pi^2 R_0\\,a^2\\kappa\\qquad\\quad{}A_{wall}=4\\pi^2 R_0\\,a\\sqrt{\\tfrac{1+\\kappa^2}{2}}",
                "Standard geometry for a doughnut: volume grows with the square of the minor radius, while wall area grows only linearly with it. Bigger machines therefore get more fusion per unit of wall damage.",
                "Works out the plasma's volume and the wall area around it from the machine's "
                "shape.",
                "Every power density, and the neutron load on the wall.",
                "Fusion power scales with volume but damage scales with wall area, so the ratio "
                "between them shapes the whole design.",
            ),
            EquationDoc(
                "[T-2]",
                "Average temperature",
                "W=3\\,n_e\\,k_B\\,T\\,V\\qquad\\Longrightarrow\\qquad{}T=\\frac{W}{3\\,n_e\\,k_B\\,V}",
                "Stored energy is just particles times temperature times volume — so knowing the energy and the density hands you the temperature.",
                "Converts the plasma's stored energy into one representative temperature.",
                "The temperature readout and the fusion rate.",
                "A real plasma is far hotter in the middle than at the edge. This model carries "
                "one average and applies a correction factor for the difference.",
            ),
            EquationDoc(
                "[T-9]",
                "Fuel dilution by ash",
                "n_e=n_{DT}+2n_{He}+Z_{imp}n_{imp}\\qquad{}Z_{eff}=\\frac{n_{DT}+4n_{He}+Z_{imp}^2 n_{imp}}{n_e}",
                "Count the electrons: hydrogen brings one each, helium two, impurities more. The second line weights each by charge squared — which is what radiation actually cares about.",
                "Accounts for helium ash from fusion crowding out the deuterium and tritium.",
                "The fuel-purity readout and the fusion rate.",
                "Fusion pollutes its own fuel with its own exhaust. Remove the ash too slowly and "
                "the plasma chokes on it.",
            ),
        ),
    ),
    (
        "Making fusion power",
        (
            EquationDoc(
                "[T-6]",
                "How readily D and T fuse",
                "\\langle\\sigma v\\rangle_{DT}(T)\\;\\;\\text{(Bosch–Hale fit)}",
                "A formula fitted to measured nuclear data that tells you how eagerly deuterium and tritium fuse at a given temperature. It rises extraordinarily steeply with temperature.",
                "Gives the fusion rate at a given temperature, from a standard fit to measured "
                "nuclear data.",
                "Every fusion power number, and the temperature you must reach to get any.",
                "This is measured physics, not theory, and it is extremely temperature-sensitive "
                "— which is why hitting roughly 10-20 keV matters so much.",
            ),
            EquationDoc(
                "[T-7]",
                "Splitting the fusion power",
                "P_{fus}=\\frac{n_{DT}^2}{4}\\langle\\sigma v\\rangle_{DT}E_{DT}V"
                "\n"
                "P_{\\alpha}=0.2004\\,P_{fus}\\qquad\\quad{}P_{n}=0.7996\\,P_{fus}",
                "Fusion power depends on density squared — pack them twice as tight and you get four times the reactions. Of what comes out, a fifth stays in as helium and heats the plasma; four fifths leaves instantly as neutrons.",
                "Divides fusion output into helium nuclei that stay and heat the plasma, and "
                "neutrons that leave immediately.",
                "The power split, self-heating, and wall loading.",
                "80% of the energy leaves as neutrons that cannot be used to sustain the burn — "
                "only the other 20% stays behind to keep it going. This split governs everything.",
            ),
            EquationDoc(
                "[T-15]",
                "Plasma power balance",
                "\\frac{dW}{dt}=P_{\\alpha}+P_{aux}-P_{brem}-P_{trans}\\qquad\\quad\\frac{dn_{He}}{dt}=\\frac{P_{fus}}{E_{DT}V}-\\frac{n_{He}}{\\tau_{He}}",
                "Stored energy rises with helium self-heating and whatever heating you inject, and falls through radiation and leakage. Meanwhile helium ash accumulates from fusion and is pumped away.",
                "The central bookkeeping: heating in, radiation and transport out, ash building "
                "up.",
                "Every Transient-tab trace.",
                "This is the tokamak's equivalent of point kinetics — the one equation the rest "
                "feeds into.",
            ),
        ),
    ),
    (
        "Losing it again",
        (
            EquationDoc(
                "[T-8]",
                "Confinement time — the fitted heart of the model",
                "\\tau_E=H_{98}\\,C_{98}\\,I_p^{0.93}B_0^{0.15}\\,\\underbrace{P_{heat}^{-0.69}}_{\\text{self-limiting}}n_{19}^{0.41}R_0^{1.97}M_i^{0.19}\\kappa^{0.78}\\varepsilon^{0.58}",
                "Every design knob raised to a power fitted from real machines. The one that matters most is the heating power — its exponent is negative, so heating harder actively makes confinement worse. That is what keeps the burn from running away.",
                "Predicts how long heat stays in the plasma, using a formula fitted to data from "
                "many real machines.",
                "Confinement time, gain, and the entire operating map.",
                "Nobody can calculate this from first principles yet, so ITER and SPARC are "
                "designed with this same fit. It also carries the key behaviour: heat harder and "
                "confinement gets worse, so the burn self-limits.",
            ),
            EquationDoc(
                "[T-10]",
                "Radiation losses",
                "P_{brem}=C_{brem}\\,Z_{eff}\\,n_e^2\\,\\sqrt{T}\\,V",
                "Radiation loss climbs with density squared and with the square root of temperature — and it is multiplied by the charge factor, which is why impurities are so damaging.",
                "Energy lost as X-rays when electrons are deflected by ions.",
                "The loss breakdown and the minimum temperature to sustain a burn.",
                "An unavoidable leak that gets worse with impurities. It sets a floor on how cold "
                "a working plasma can be.",
            ),
            EquationDoc(
                "[T-11]",
                "Transport losses",
                "P_{trans}=\\frac{W}{\\tau_E}",
                "Stored energy divided by how long it stays. The shorter the confinement, the faster heat pours out.",
                "Heat leaking across the magnetic field, derived from the confinement time.",
                "The dominant loss term in the balance.",
                "This is the main way energy escapes, and beating it is essentially the whole "
                "engineering problem of magnetic fusion.",
            ),
        ),
    ),
    (
        "Is it working?",
        (
            EquationDoc(
                "[T-12]",
                "Fusion gain Q",
                "Q=\\frac{P_{fus}}{P_{aux}}",
                "Fusion power out over heating power in. One means you broke even on the plasma; a power station needs far more than that.",
                "Fusion power out divided by heating power in.",
                "The headline gain readout.",
                "The number the entire field is judged on. Q = 1 is break-even; a power plant "
                "needs far more.",
            ),
            EquationDoc(
                "[T-13]",
                "Ignition margin",
                "f_{ign}=\\frac{P_{\\alpha}}{P_{loss}+P_{brem}}\\;\\geq\\;1",
                "Compare the plasma's own self-heating against everything draining it. Reach one and it sustains itself with no help at all.",
                "Compares helium self-heating against total losses.",
                "The ignition readout and the operating map.",
                "Reach it and the plasma heats itself with no external power at all — the goal "
                "line for fusion.",
            ),
            EquationDoc(
                "[T-14]",
                "Lawson triple product",
                "\\Phi_{Lawson}=n_i\\cdot T\\cdot\\tau_E",
                "Density times temperature times how long you hold it. Three things you can trade off against each other — but the product is what decides whether it works.",
                "Multiplies density, temperature, and confinement time.",
                "The triple-product readout.",
                "The oldest scorecard in fusion, and it lets wildly different machines be "
                "compared on one axis.",
            ),
        ),
    ),
    (
        "The box you must stay inside",
        (
            EquationDoc(
                "[T-3]",
                "Greenwald density limit",
                "n_G=\\frac{I_p}{\\pi a^2}\\qquad\\quad{}f_G=\\frac{n_e}{n_{G}}\\;<\\;1",
                "There is a maximum density a tokamak can hold, set by its current and size. Exceed it and machines are observed to lose their plasma.",
                "The density above which tokamaks are observed to lose their plasma.",
                "A boundary line on the operating map.",
                "Empirical but remarkably reliable. Cross it and you likely disrupt — so it caps "
                "your fusion power whether you like it or not.",
            ),
            EquationDoc(
                "[T-4]",
                "Troyon pressure limit",
                "\\beta_{max}=\\beta_N\\frac{I_p}{a\\,B_0}\\qquad\\quad{}f_{\\beta}=\\frac{\\beta}{\\beta_{max}}\\;<\\;1",
                "The magnetic bottle can only hold so much pressure before the plasma pushes its way out.",
                "The pressure a given magnetic field can actually hold.",
                "A boundary line on the operating map.",
                "The magnetic field is a bottle with a strength limit. Push past it and the "
                "plasma finds a way out.",
            ),
            EquationDoc(
                "[T-5]",
                "Safety factor",
                "q_{95}=\\frac{5a^2B_0}{R_0 I_p}\\cdot\\frac{1+\\kappa^2\\left(1+2\\delta^2-1.2\\delta^3\\right)}{2}\\;\\gtrsim\\;2",
                "A measure of how tightly the magnetic field lines wind around the doughnut. Wind them too tightly and the plasma becomes violently unstable.",
                "Measures how the magnetic field lines wind around the torus.",
                "A boundary line on the operating map.",
                "Wind them too tightly and the plasma becomes violently unstable. The name is "
                "literal: it is a safety margin.",
            ),
        ),
    ),
    (
        "Plant and lifetime",
        (
            EquationDoc(
                "[T-16]",
                "Net electricity and capacity factor",
                "P_{elec}=\\eta_{elec}\\,P_{thermal}\\qquad{}Q_{eng}=\\frac{P_{elec}}{P_{recirc}}\\qquad{}CF=\\text{availability}\\times\\text{uptime}",
                "Turn the heat into electricity, then subtract what the machine itself consumes to run its heating. Only if what is left exceeds what you drew does the plant deliver power. Capacity factor is a RESULT, not a dial: it is how available the plant is (minus its first-wall replacement outages) times the flat-top duty it can sustain between shots.",
                "Subtracts the plant's own large power draw from what it generates, and derives "
                "the capacity factor from availability and duty.",
                "The net-electric, engineering-gain and capacity-factor readouts.",
                "A tokamak's magnets, heating, and cooling consume enormous power. Scientific gain "
                "flatters; net-electric is the honest number — and capacity factor is derived, "
                "the same as for the PWR and MSR, never dialed in.",
            ),
            EquationDoc(
                "[T-17] [T-18]",
                "Neutron damage to the wall",
                "\\Gamma_n=\\frac{P_n}{A_{wall}}\\qquad\\Phi_n=\\int\\Gamma_n\\,dt\\qquad\\frac{d(dpa)}{dt}=k_{dpa}\\,\\Gamma_n",
                "Spread the neutron power over the wall area to get the load per square metre, add it up over time, and convert it into how many atoms get knocked out of place.",
                "Accumulates 14 MeV neutron dose and converts it into atoms knocked out of place "
                "in the wall.",
                "Wall loading and damage readouts.",
                "In fusion it is the wall that wears out, not the fuel. This is what sets the "
                "plant's real lifetime.",
            ),
            EquationDoc(
                "[T-19]",
                "Breeding its own tritium",
                "TBR=\\frac{\\text{tritium bred}}{\\text{tritium burned}}\\;\\geq\\;1\\qquad\\frac{dT_2}{dt}=(TBR-1)\\cdot\\dot{N}_{burn}-\\lambda_T T_2",
                "Bred over burned. Below one, the stockpile drains — and since it also decays away on its own, the plant eventually runs dry.",
                "Tracks tritium bred in the blanket versus tritium burned.",
                "The breeding-ratio readout.",
                "Tritium barely exists on Earth, so a D-T plant must make its own or it stops. "
                "Below 1.0 the plant eventually runs dry.",
            ),
            EquationDoc(
                "[T-20]",
                "Magnet dose",
                "\\frac{dD_{mag}}{dt}=\\Gamma_n\\cdot\\exp\\!\\left(-\\frac{t_{blanket}}{\\lambda_{att}}\\right)\\cdot k_{mag}",
                "Neutron dose reaching the magnets, cut down exponentially by whatever thickness of blanket sits in the way. Thicker shielding buys enormous protection.",
                "Accumulates neutron dose reaching the superconducting magnets.",
                "The magnet-dose readout and the machine's projected lifetime.",
                "Radiation eventually ruins superconductors, and the magnets are the most "
                "expensive and least replaceable parts of the machine.",
            ),
        ),
    ),
)


# ─────────────────────────────────────────────────────────────────────────────
# Helion FRC — FaithfulHelionSpec.md [H-n]
# ─────────────────────────────────────────────────────────────────────────────

HELION_EQUATIONS: tuple[EquationGroup, ...] = (
    (
        "Holding the plasma together",
        (
            EquationDoc(
                "[H-1]",
                "Charge balance",
                "n_e=n_D+2\\,n_{He3}+n_T",
                "Count up the electrons the ions bring with them. Helium-3 brings two apiece — which is exactly why this fuel radiates away so much energy.",
                "Counts electrons from the ion mix, since helium-3 brings two each and deuterium "
                "one.",
                "Density, radiation losses, and pressure.",
                "Helium-3 fuel means more electrons per ion than a normal plasma, which drives up "
                "radiation losses — a real disadvantage of this fuel choice.",
            ),
            EquationDoc(
                "[H-2] [H-3] [H-4]",
                "The plasma's own magnetic bottle",
                "\\langle\\beta\\rangle=1-\\frac{x_s^2}{2},\\quad x_s=\\frac{r_s}{r_w}"
                "\n"
                "r_s=\\sqrt{2}\\,r_0\\qquad\\quad\\langle p\\rangle=\\langle\\beta\\rangle\\frac{B_w^2}{2\\mu_0}=\\bar{n}_i k_B T_i+\\bar{n}_e k_B T_e",
                "The plasma's shape follows from one balance: the pressure pushing out has to equal the magnetic pressure pushing in. Fix that and the size settles itself.",
                "Balances plasma pressure against magnetic pressure to fix the plasma's shape and "
                "size.",
                "Plasma radius and every density that depends on it.",
                "A field-reversed configuration is unusual: the plasma generates the field that "
                "confines it. These equations are what make it a self-contained bottle.",
            ),
            EquationDoc(
                "[H-16]",
                "Stability warnings",
                "s^{*}=\\frac{r_s}{\\rho_i}\\qquad\\quad{}E=\\frac{l_s}{2\\,r_s}",
                "Two simple shape ratios. Small values of the first and large values of the second are the territory where this kind of plasma is known to hold together.",
                "Simple indicators that flag plasma shapes known to be fragile.",
                "Stability warnings in the pulse view.",
                "Full instability physics is far beyond a model like this, so rather than pretend, "
                "it flags risky territory and says so.",
            ),
        ),
    ),
    (
        "Squeeze, burn, expand",
        (
            EquationDoc(
                "[H-5] [H-6]",
                "Compression heating",
                "N=\\text{const},\\quad\\psi_p=\\text{const},\\quad p\\,V^{\\gamma}=\\text{const}\\;\\;(\\gamma=\\tfrac{5}{3})"
                "\n"
                "\\Longrightarrow\\qquad T\\;\\propto\\;B_w^{4/5}",
                "Squeeze a gas without letting anything leak and it heats up — the same reason a bicycle pump gets warm. Work through the bookkeeping and temperature ends up following the magnetic field raised to the four-fifths power.",
                "Squeezing the plasma with magnets heats it, conserving particles and magnetic "
                "flux.",
                "Peak temperature — and therefore whether fusion happens at all.",
                "This is Helion's central idea and the part best backed by their published "
                "results: heat by squeezing rather than by shooting beams into it.",
            ),
            EquationDoc(
                "[H-7] [H-8]",
                "Ion and electron energy, tracked apart",
                "\\frac{d}{dt}\\!\\left(\\tfrac{3}{2}n_i k_B T_i\\right)=P_{comp,i}-P_{ei}-P_{trans,i}+P_{fus,i}"
                "\n"
                "\\frac{d}{dt}\\!\\left(\\tfrac{3}{2}n_e k_B T_e\\right)=P_{comp,e}+P_{ei}-P_{brem}-P_{trans,e}+P_{fus,e}",
                "Two separate energy accounts. Both gain from squeezing and from fusion, and both leak. The crucial difference: only the electrons radiate, and the term that trades heat between them appears in one account as a loss and the other as a gain.",
                "Two separate energy budgets, because ions and electrons are heated and cooled "
                "differently.",
                "Both temperature traces through a pulse.",
                "Forcing them equal would be a serious error here. Fusion happens between ions, "
                "while radiation is lost by electrons — so keeping ions hot and electrons cool is "
                "exactly the goal.",
            ),
            EquationDoc(
                "[H-9]",
                "Ions and electrons trading heat",
                "P_{ei}=\\tfrac{3}{2}\\,n_e\\,k_B\\,(T_i-T_e)\\cdot\\nu_{\\varepsilon}^{ie}",
                "Heat flows from the hotter species to the colder one, at a rate set by how often they collide. The bigger the temperature gap, the harder nature works to close it.",
                "The rate at which collisions drag the two temperatures back together.",
                "How long ions can stay hotter than electrons.",
                "This is the leak in the plan above: nature always tries to equalise them, and "
                "this sets how long you have before it does.",
            ),
            EquationDoc(
                "[H-10]",
                "Radiation losses",
                "P_{brem}=C_{brem}\\,Z_{eff}\\,n_e^2\\,\\sqrt{T_e}\\,V",
                "The electrons radiate away X-rays at a rate that climbs with density squared and with the charge factor — and helium-3 pushes that charge factor up.",
                "X-ray losses from electrons, which grow sharply with helium-3's extra charge.",
                "The energy balance and achievable gain.",
                "The core difficulty of this fuel: helium-3 radiates away much more than "
                "deuterium-tritium would, and you cannot switch it off.",
            ),
            EquationDoc(
                "[H-11]",
                "How long the plasma lasts",
                "\\tau_N=C_{\\tau}\\frac{r_s^2}{\\rho_i},\\qquad\\rho_i=\\frac{\\sqrt{2\\,m_i k_B T_i}}{q\\,B_w}\\qquad\\tau_E\\approx\\tau_N",
                "How long the plasma lasts scales with its size squared divided by how wide the particles' orbits are. Bigger plasma and tighter orbits both help.",
                "Estimates confinement from the machine's size and the particles' orbits.",
                "The usable burn window — how much fusion one pulse can deliver.",
                "Sets how long there is to make fusion before the plasma disperses.",
            ),
        ),
    ),
    (
        "Making and counting fusion",
        (
            EquationDoc(
                "[H-12]",
                "How readily the fuels fuse",
                "\\langle\\sigma v\\rangle=C_1\\,\\theta\\,\\sqrt{\\frac{\\xi}{m_r c^2 T^3}}\\;e^{-3\\xi}\\qquad\\text{(Bosch–Hale)}",
                "A fitted formula for how eagerly two nuclei fuse at a given temperature. The exponential out at the end is why fusion is so brutally sensitive to temperature.",
                "Fusion rates for D-He³ and the D-D side reactions, from standard fits to measured "
                "data.",
                "Every fusion power number, plus the neutron and tritium tallies.",
                "Reproduces the published data to better than 0.3%, which anchors the whole model "
                "in measurement rather than assumption.",
            ),
            EquationDoc(
                "[H-13]",
                "Fusion power",
                "P_{fus}=n_D\\,n_{He3}\\,\\langle\\sigma v\\rangle_{DHe3}\\,E_{DHe3}\\;+\\;\\tfrac{1}{2}n_D^2\\langle\\sigma v\\rangle_{DD}\\,E_{DD}",
                "Fusion power is how many of each ingredient you have, multiplied together, times how eagerly they react, times the energy per reaction. The second term is deuterium fusing with itself — which happens whether you want it to or not.",
                "Turns those rates into power for each reaction channel.",
                "Fusion power traces and total yield.",
                "D-He³ is the intended reaction, but deuterium also fuses with itself, and that "
                "is not optional.",
            ),
            EquationDoc(
                "[H-14]",
                "Counting neutrons and tritium",
                "\\frac{dN_n}{dt}=\\left[\\tfrac{1}{2}n_D^2\\langle\\sigma v\\rangle_{DDn}+n_D n_T\\langle\\sigma v\\rangle_{DT}\\right]V"
                "\n"
                "\\frac{dN_T}{dt}=\\tfrac{1}{2}n_D^2\\langle\\sigma v\\rangle_{DDp}V-n_D n_T\\langle\\sigma v\\rangle_{DT}V",
                "Count the neutrons and tritium the side reactions make. The tritium then fuses with deuterium itself, making yet more neutrons — which is the honest accounting behind calling this fuel low-neutron rather than neutron-free.",
                "Tallies the neutrons and tritium the D-D side reactions unavoidably produce.",
                "Neutron output and tritium inventory.",
                "The honesty check on 'aneutronic' fusion. D-He³ makes almost no neutrons, but "
                "the D-D reactions alongside it do — so the machine is low-neutron, not "
                "no-neutron.",
            ),
            EquationDoc(
                "[H-17]",
                "Lawson triple product",
                "\\Phi_{Lawson}=n_i\\cdot T_i\\cdot\\tau_E",
                "Density times temperature times confinement time — the same scorecard every fusion machine is measured against.",
                "The same density-temperature-confinement scorecard used across fusion.",
                "The triple-product readout.",
                "Lets this machine be placed on the same axis as a tokamak.",
            ),
        ),
    ),
    (
        "Getting energy back out",
        (
            EquationDoc(
                "[H-15]",
                "Energy recovery and engineering gain",
                "E_{rec}=\\eta_{DEC}\\bigl(W_{exp}+E_{fus,charged}\\bigr)+\\eta_{circuit}E_{vac}"
                "\n"
                "Q_{sci}=\\frac{E_{fus}}{W_{in}}\\qquad\\qquad\\boxed{\\;Q_{eng}=\\frac{E_{rec}}{E_{cap}}\\;}",
                "Add up the energy you get back — from the plasma pushing on the coils and from the charged particles — multiply by how well you recover it, and divide by what you put into the capacitors. Above one would mean the machine feeds itself.",
                "Compares electrical energy recovered against what the capacitors put in.",
                "The engineering-gain readout and the net-energy breakdown.",
                "The number that decides whether the concept is a power plant or an experiment. "
                "The recovery efficiency is proprietary and unpublished, so the model refuses to "
                "guess it: you supply it, and the twin labels it as your assumption.",
            ),
        ),
    ),
)


REACTOR_EQUATIONS: dict[str, tuple[EquationGroup, ...]] = {
    "PWR": PWR_EQUATIONS,
    "MSR": MSR_EQUATIONS,
    "Tokamak": TOKAMAK_EQUATIONS,
    "Helion": HELION_EQUATIONS,
}

# Where each reactor's equation labels are defined — shown as the section's provenance.
SPEC_SOURCES: dict[str, str] = {
    "PWR": "SPEC.md — equations I.x and LF.x",
    "MSR": "MSRSpec.md — equations [M-n]",
    "Tokamak": "TokamakSpec.md — equations [T-n]",
    "Helion": "FaithfulHelionSpec.md — equations [H-n]",
}


def equation_count(reactor: str) -> int:
    """Number of catalogued equation entries for a reactor."""
    return sum(len(entries) for _, entries in REACTOR_EQUATIONS[reactor])


def all_labels(reactor: str) -> list[str]:
    """Every spec label catalogued for a reactor, in display order."""
    return [
        doc.label
        for _, entries in REACTOR_EQUATIONS[reactor]
        for doc in entries
    ]


_EQ_CSS = """
<style>
.eq-group-title {
    font-family: 'Rajdhani', sans-serif;
    font-size: 0.8rem;
    font-weight: 700;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: #7a8fa6;
    margin: 1.6rem 0 0.7rem 0;
    padding-bottom: 0.35rem;
    border-bottom: 1px solid #1e2a38;
}
.eq-head {
    display: flex;
    align-items: baseline;
    gap: 0.5rem;
    flex-wrap: wrap;
    margin: 0 0 0.1rem 0;
}
.eq-label {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.7rem;
    color: #4fd1ed;
    background: rgba(79, 209, 237, 0.1);
    border: 1px solid rgba(79, 209, 237, 0.25);
    border-radius: 3px;
    padding: 0.1rem 0.35rem;
    white-space: nowrap;
}
.eq-name {
    font-weight: 600;
    color: #e8eef4;
    font-size: 0.95rem;
}
/* The formula sits on its own recessed slab so it reads as a quoted object,
   and scrolls sideways rather than forcing the page to. */
.eq-reads {
    color: #a8bccf;
    font-size: 0.83rem;
    line-height: 1.55;
    font-style: italic;
    margin: 0.1rem 0 0.7rem 0;
    padding-left: 0.6rem;
    border-left: 2px solid rgba(79, 209, 237, 0.3);
}
.eq-reads .eq-tag { font-style: normal; }
.eq-row {
    color: #c8d8e8;
    font-size: 0.84rem;
    line-height: 1.5;
    margin: 0.3rem 0;
}
.eq-tag {
    color: #7a8fa6;
    font-weight: 600;
    text-transform: uppercase;
    font-size: 0.68rem;
    letter-spacing: 0.08em;
    margin-right: 0.35rem;
}
/* Keep long formulas inside the card instead of stretching the page. */
[data-testid="stExpanderDetails"] .katex-display {
    overflow-x: auto;
    overflow-y: hidden;
    padding: 0.15rem 0;
    margin: 0.35rem 0;
}
</style>
"""


def _head_html(doc: EquationDoc) -> str:
    return (
        f'<div class="eq-head">'
        f'<span class="eq-label">{doc.label}</span>'
        f'<span class="eq-name">{doc.name}</span>'
        f"</div>"
    )


def _body_html(doc: EquationDoc) -> str:
    return (
        f'<p class="eq-reads"><span class="eq-tag">Reads as</span>{doc.reads}</p>'
        f'<p class="eq-row"><span class="eq-tag">What it does</span>{doc.does}</p>'
        f'<p class="eq-row"><span class="eq-tag">What it affects</span>{doc.affects}</p>'
        f'<p class="eq-row"><span class="eq-tag">Why it&#39;s used</span>{doc.why}</p>'
    )


def render_equations_for(reactor: str) -> None:
    """
    Render the plain-English equation catalog for one reactor.

    Each entry is a bordered card: label + name, the real typeset equation, a plain-words
    reading of that equation, then what it does / affects / why. The formula is rendered
    with st.latex rather than embedded in the HTML because LaTeX inside a raw HTML block
    is not passed to the math renderer.

    Args:
        reactor: 'PWR', 'MSR', 'Tokamak', or 'Helion'
    """
    inject_dark_theme()
    st.markdown(_EQ_CSS, unsafe_allow_html=True)
    for group_title, entries in REACTOR_EQUATIONS[reactor]:
        st.markdown(f'<p class="eq-group-title">{group_title}</p>', unsafe_allow_html=True)
        for doc in entries:
            with st.container(border=True):
                st.markdown(_head_html(doc), unsafe_allow_html=True)
                for line in doc.formula.split("\n"):
                    st.latex(line)
                st.markdown(_body_html(doc), unsafe_allow_html=True)
    st.caption(
        f"Symbols are defined in **Variables & constants** at the foot of this page. "
        f"Source of truth: {SPEC_SOURCES[reactor]}"
    )
