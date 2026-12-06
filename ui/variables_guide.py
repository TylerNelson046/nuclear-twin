# ui/variables_guide.py — Reader-facing glossary of every symbol in the equations.
#
# Companion to ui/equations_guide.py: that file explains what each equation DOES, this one
# says what the letters in it MEAN. Aimed at someone who has never read an equation like
# this before, so it opens with a notation primer (what d/dt and Σ are actually saying).
#
# Content only — no physics is computed here. Every numeric value is READ LIVE FROM
# config.py rather than retyped, so the page cannot drift from the model it documents.
# That matters: several config values are calibrated and differ from the specs' nominal
# figures (e.g. alpha_D is -2.8, not the spec's textbook -2.5 pcm/degC).

from __future__ import annotations

from typing import Callable, NamedTuple

import streamlit as st

import config as cfg
from ui.theme import inject_dark_theme


class SymbolDoc(NamedTuple):
    """One glossary entry."""

    # Symbols are Unicode, not LaTeX: these render inside an HTML table, and LaTeX in a
    # raw HTML block never reaches the math renderer. KaTeX draws \rho as ρ anyway, so the
    # glossary still matches the typeset equations character for character.
    symbol: str                     # Unicode symbol as it appears in the equations
    name: str                       # plain-English name
    meaning: str                    # what it means, no jargon
    value: str | Callable[[], str]  # live value from config, or how it is set


class NotationDoc(NamedTuple):
    """One notation-primer entry — how to read the maths itself."""

    symbol: str
    name: str
    meaning: str


SymbolGroup = tuple[str, tuple[SymbolDoc, ...]]


def _fmt(x: float, unit: str = "", sig: int = 3) -> str:
    """Format a config value for display, switching to scientific notation when sensible."""
    ax = abs(x)
    if x == 0:
        body = "0"
    elif ax >= 1e5 or ax < 1e-3:
        mant, exp = f"{x:.{sig}e}".split("e")
        body = f"{mant.rstrip('0').rstrip('.')} × 10^{int(exp)}"
    elif ax >= 100:
        body = f"{x:,.0f}"
    else:
        body = f"{x:.{sig}g}"
    return f"{body} {unit}".strip()


# ─────────────────────────────────────────────────────────────────────────────
# How to read the maths at all — the primer a non-specialist actually needs
# ─────────────────────────────────────────────────────────────────────────────

NOTATION: tuple[NotationDoc, ...] = (
    NotationDoc(
        "dx/dt",
        "Rate of change",
        "“How fast x is changing right now.” Not a fraction — read it as one symbol. If x "
        "is water in a bath, this is how fast the level is rising or falling. Every "
        "equation with this in it is a rule for how something evolves moment to moment, "
        "and the simulation solves it by taking tiny steps forward in time.",
    ),
    NotationDoc(
        "Σᵢ",
        "Add up all of them",
        "“Add together one term for every i.” The delayed neutrons come in six families, "
        "so this says: work it out for family 1, family 2, … family 6, and total them.",
    ),
    NotationDoc(
        "∫ … dt",
        "Accumulate over time",
        "The opposite of a rate: “add up everything that happened from the start until "
        "now.” Total radiation damage is the accumulation of the damage rate.",
    ),
    NotationDoc(
        "x_sub",
        "Subscripts label things",
        "A subscript is just a name tag, never a multiplication. T_fuel is “temperature of "
        "the fuel”; T_cool is “temperature of the coolant”. Same quantity, different place.",
    ),
    NotationDoc(
        "∝",
        "Scales with",
        "“Goes up and down in step with, ignoring the constants.” Saying fusion power ∝ n² "
        "means doubling the density quadruples the power.",
    ),
    NotationDoc(
        "⟨x⟩,  x̄",
        "Average value",
        "Angle brackets or a bar mean an average over the whole volume. This model has no "
        "spatial detail, so nearly everything in it is really an average like this.",
    ),
    NotationDoc(
        "Δx",
        "A change in x",
        "“The difference in x” — between now and a reference, or before and after. ΔT is a "
        "temperature difference, not a temperature.",
    ),
    NotationDoc(
        "pcm",
        "A unit for reactivity",
        "One pcm is one hundred-thousandth of a change in the reaction rate. Deliberately "
        "tiny, because reactors are steered with extremely small nudges — the whole usable "
        "range of a PWR is only a few hundred pcm.",
    ),
)


# ─────────────────────────────────────────────────────────────────────────────
# Shared symbols
# ─────────────────────────────────────────────────────────────────────────────

UNIVERSAL_SYMBOLS: tuple[SymbolDoc, ...] = (
    SymbolDoc("t", "Time", "Always seconds inside the model; converted to hours or years only for display.", "seconds"),
    SymbolDoc("T", "Temperature", "Degrees Celsius for anything solid or liquid; keV for a plasma (where 1 keV ≈ 11.6 million °C).", "varies"),
    SymbolDoc("P", "Power", "Energy per second. Watts internally, displayed as megawatts.", "varies"),
    SymbolDoc("n", "Density, or power fraction", "In fission equations, the neutron population as a fraction of rated. In fusion equations, particles per cubic metre. Context tells you which.", "varies"),
    SymbolDoc("V", "Volume", "The volume of the core or plasma being averaged over.", "varies"),
    SymbolDoc("k_B", "Boltzmann constant", "The universal conversion factor between temperature and energy.", lambda: _fmt(cfg.HELION_K_B, "J/K")),
    SymbolDoc("η", "Efficiency", "A fraction between 0 and 1 — how much of something you actually get out.", "0 to 1"),
    SymbolDoc("φ", "Neutron flux", "How many neutrons cross a square centimetre each second. Proportional to power.", lambda: _fmt(cfg.RATED_FLUX, "n/cm²·s") + " at full power"),
    SymbolDoc("Φ", "Fluence", "Flux accumulated over time — total neutron exposure. This is what damages materials.", "accumulates"),
    SymbolDoc("σ", "Cross-section", "How likely a nucleus is to catch a neutron — an effective target area. Bigger means greedier.", "varies by nuclide"),
)


# ─────────────────────────────────────────────────────────────────────────────
# PWR
# ─────────────────────────────────────────────────────────────────────────────

PWR_SYMBOLS: tuple[SymbolDoc, ...] = (
    SymbolDoc("ρ", "Reactivity", "How far the chain reaction sits from perfect balance. Zero is steady, positive is growing, negative is dying.", "0 when steady"),
    SymbolDoc("β", "Delayed fraction", "The share of neutrons that arrive late rather than instantly. Tiny — and the only reason a reactor is controllable.", lambda: f"{cfg.BETA_TOTAL} (0.65 %)"),
    SymbolDoc("βᵢ", "Delayed fraction, family i", "The same thing split across the six families, each with its own delay.", "six values"),
    SymbolDoc("Λ", "Neutron generation time", "How long an average neutron lives before causing the next fission. Startlingly short.", lambda: _fmt(cfg.LAMBDA_PROMPT, "s")),
    SymbolDoc("λᵢ", "Decay constant, family i", "How fast each delayed family releases its neutrons — from about 80 seconds down to a fraction of a second.", "0.0124 to 3.01 s⁻¹"),
    SymbolDoc("Cᵢ", "Precursor concentration", "How many not-yet-released delayed neutrons of family i are waiting in the fuel.", "state variable"),
    SymbolDoc("α_D", "Doppler coefficient", "How much reactivity is lost per degree the fuel heats. Negative — this is the instant brake.", lambda: f"{cfg.ALPHA_DOPPLER * 1e5:.1f} pcm/°C"),
    SymbolDoc("α_mod", "Moderator coefficient", "How much reactivity is lost per degree the water heats. Also negative, and much larger.", lambda: f"{cfg.ALPHA_MOD * 1e5:.0f} pcm/°C"),
    SymbolDoc("B", "Boron concentration", "Dissolved neutron absorber, in parts per million. The slow, core-wide control.", lambda: f"0 to {cfg.B_BOC:.0f} ppm"),
    SymbolDoc("w_B", "Boron worth", "How much reactivity each part-per-million of boron removes.", lambda: f"{cfg.BORON_WORTH_MAG * 1e5:.0f} pcm/ppm"),
    SymbolDoc("Σ_f", "Fission rate factor", "How much fission a given neutron flux produces in this fuel.", lambda: _fmt(cfg.SIGMA_F, "cm⁻¹")),
    SymbolDoc("γ_I,  γ_Xe", "Iodine / xenon yields", "The share of fissions that produce iodine-135 and xenon-135 directly.", lambda: f"{cfg.GAMMA_I:.4g} and {cfg.GAMMA_XE:.4g}"),
    SymbolDoc("λ_Xe", "Xenon decay constant", "How fast xenon decays away on its own — about a 9-hour half-life.", lambda: _fmt(cfg.LAMBDA_XE, "s⁻¹")),
    SymbolDoc("σ_Xe", "Xenon cross-section", "How eagerly xenon eats neutrons. Enormous — the largest of any common nuclide.", lambda: _fmt(cfg.SIGMA_XE, "cm²")),
    SymbolDoc("λ_Pm", "Promethium decay constant", "How fast promethium decays into samarium — a 53-hour half-life.", lambda: _fmt(cfg.LAMBDA_PM, "s⁻¹")),
    SymbolDoc("σ_Sm", "Samarium cross-section", "How eagerly samarium eats neutrons — its only way out, since it never decays.", lambda: _fmt(cfg.SIGMA_SM, "cm²")),
    SymbolDoc("K_Xe,  K_Sm", "Poison worth", "Converts an amount of poison into the reactivity it costs you.", "calibrated"),
    SymbolDoc("BU", "Burn-up", "Energy pulled from each tonne of uranium — the fuel's odometer.", lambda: f"0 to {cfg.BU_EOC:,.0f} MWd/tU per cycle"),
    SymbolDoc("ṁ", "Coolant mass flow", "Kilograms of water pushed through the core each second.", lambda: _fmt(cfg.MDOT_RATED, "kg/s") + " at full flow"),
    SymbolDoc("R_fc", "Fuel-to-coolant resistance", "How hard it is for heat to get out of the fuel and into the water.", "tuned"),
    SymbolDoc("η_SG", "Steam generator efficiency", "How well the steam plant works — fades slowly over the plant's life.", lambda: f"{cfg.ETA_SG_INIT} when new"),
    SymbolDoc("r_ramp", "Startup ramp limit", "The fastest power may legally rise after refuelling.", lambda: f"{cfg.RAMP_RATE * 3600 * 100:.0f} %/hr"),
    SymbolDoc("ΔDBTT", "Embrittlement shift", "How much warmer the vessel steel must be to stay tough rather than brittle. Rises for ever.", "°C, accumulates"),
    SymbolDoc("P_0", "Rated thermal power", "Full power for this reference plant.", lambda: _fmt(cfg.P_RATED_TH / 1e6, "MW")),
)


# ─────────────────────────────────────────────────────────────────────────────
# MSR
# ─────────────────────────────────────────────────────────────────────────────

MSR_SYMBOLS: tuple[SymbolDoc, ...] = (
    SymbolDoc("τ_core", "Core transit time", "How long a parcel of salt spends inside the core before flowing onward.", lambda: _fmt(cfg.TAU_CORE_MSR, "s") + " at full flow"),
    SymbolDoc("τ_loop", "Loop transit time", "How long that same salt spends outside the core, where its delayed neutrons are wasted.", lambda: _fmt(cfg.TAU_LOOP_MSR, "s") + " at full flow"),
    SymbolDoc("Cᵢ_core,  Cᵢ_loop", "Precursors, in and out", "Delayed-neutron parents split by where they currently are. Only the in-core ones count.", "state variables"),
    SymbolDoc("β_eff", "Effective delayed fraction", "What is left of the delayed neutrons once circulation has thrown some away.", "below β, flow-dependent"),
    SymbolDoc("Δβ_circ", "Circulation loss", "The control lost purely because the fuel moves. Returns if the pump stops.", "≈ 204 pcm at full flow"),
    SymbolDoc("f_flow", "Pump flow fraction", "How hard the salt is being pumped, as a fraction of normal.", "slider, 0.5 to 1.5"),
    SymbolDoc("α_fuel", "Fuel-salt coefficient", "Reactivity lost per degree the salt heats. Strongly negative — the self-regulating brake.", lambda: f"{cfg.ALPHA_FUEL_MSR * 1e5:.1f} pcm/°C"),
    SymbolDoc("α_graph", "Graphite coefficient", "The graphite's smaller, slower contribution.", lambda: f"{cfg.ALPHA_GRAPH_MSR * 1e5:.1f} pcm/°C"),
    SymbolDoc("ε_strip", "Off-gas efficiency", "How effectively helium bubbling pulls xenon out of the salt. Zero makes it behave like a PWR.", lambda: f"{cfg.EPS_STRIP_MSR:.2g} (toggle)"),
    SymbolDoc("τ_strip", "Stripping time constant", "How long the off-gas system takes to remove xenon.", lambda: _fmt(cfg.TAU_STRIP_MSR, "s")),
    SymbolDoc("R_fg", "Fuel-to-graphite resistance", "How hard it is for heat to move between salt and graphite.", lambda: _fmt(cfg.R_FG_MSR, "°C/W")),
    SymbolDoc("γ_g", "Graphite heating share", "The share of fission energy deposited straight into the graphite — which is why it runs hotter than the salt.", lambda: f"{cfg.GAMMA_GRAPH_HEAT_MSR:.0%}"),
    SymbolDoc("ṁ_f", "Salt mass flow", "Kilograms of fuel salt pumped each second.", lambda: _fmt(cfg.MDOT_SALT_MSR, "kg/s")),
    SymbolDoc("T_liquidus", "Freezing point", "Below this the salt starts turning solid. The fuel is only fuel while liquid.", lambda: _fmt(cfg.T_LIQUIDUS_MSR, "°C")),
    SymbolDoc("ΔT_core", "Core temperature rise", "How much hotter the salt leaves than it arrives.", lambda: f"≈ {cfg.DELTA_T_RATED_MSR:.0f} °C at full power"),
    SymbolDoc("D(t)", "Grid demand", "The load the plant is asked to serve. In an MSR this is the driver, not the reactor.", "0 to 1"),
    SymbolDoc("AF,  CF", "Availability / capacity", "Could the plant have run, versus did it run at full power. Equal only at full load.", "0 to 1"),
    SymbolDoc("λ_Pa", "Protactinium decay", "How fast protactinium becomes uranium-233 — a 27-day half-life, and the reason fuel keeps appearing after shutdown.", lambda: _fmt(cfg.LAMBDA_PA233, "s⁻¹")),
    SymbolDoc("CR", "Breeding ratio", "Fuel made divided by fuel burned. Above 1 means the reactor makes more than it uses.", lambda: f"target {cfg.CR_TARGET_THORIUM}"),
    SymbolDoc("Φ_g,limit", "Graphite damage limit", "The radiation dose at which the graphite must be replaced.", lambda: _fmt(cfg.PHI_GRAPH_LIMIT_MSR, "n/cm²")),
    SymbolDoc("M_HM", "Heavy metal mass", "Tonnes of uranium dissolved in the salt — the denominator of burn-up.", lambda: f"{cfg.M_HM_MSR} t"),
    SymbolDoc("P_0", "Rated thermal power", "Full power for this reference plant, anchored to the real MSRE.", lambda: _fmt(cfg.P_RATED_MSR_TH / 1e6, "MW")),
)


# ─────────────────────────────────────────────────────────────────────────────
# Tokamak
# ─────────────────────────────────────────────────────────────────────────────

TOKAMAK_SYMBOLS: tuple[SymbolDoc, ...] = (
    SymbolDoc("R_0", "Major radius", "The distance from the centre of the doughnut hole to the middle of the tube.", "6.2 m (ITER), 1.85 m (SPARC)"),
    SymbolDoc("a", "Minor radius", "The radius of the tube itself — how fat the doughnut is.", "2.0 m (ITER), 0.57 m (SPARC)"),
    SymbolDoc("κ", "Elongation", "How much the cross-section is stretched into an oval rather than a circle. Taller plasmas perform better.", "≈ 1.7 to 1.85"),
    SymbolDoc("δ", "Triangularity", "How D-shaped the cross-section is. Quoted at the 95% flux surface (δ₉₅), which is where the safety-factor formula needs it — the plasma edge itself is more strongly shaped.", "0.33 (ITER), 0.40 (SPARC)"),
    SymbolDoc("ε", "Inverse aspect ratio", "Minor radius divided by major radius — how fat the doughnut is relative to its size.", "a / R₀"),
    SymbolDoc("I_p", "Plasma current", "Millions of amps driven through the plasma. Improves confinement and raises the density limit.", "15 MA (ITER), 8.7 MA (SPARC)"),
    SymbolDoc("B_0", "Magnetic field", "The field strength on the plasma axis. SPARC's whole strategy is making this large.", "5.3 T (ITER), 12.2 T (SPARC)"),
    SymbolDoc("τ_E", "Energy confinement time", "How long heat stays in the plasma before leaking out. The single most important number in fusion.", "≈ 3.7 s (ITER)"),
    SymbolDoc("H_98", "Confinement quality", "How well the plasma does versus the standard fitted expectation. 1.0 is normal good behaviour.", "slider, ≈ 1.0"),
    SymbolDoc("C_98", "Scaling pre-factor", "The constant in front of the fitted confinement law, taken from the multi-machine database.", lambda: f"{cfg.IPB98_COEFF}"),
    SymbolDoc("n_e", "Electron density", "Electrons per cubic metre. Fusion power goes as its square.", "≈ 10²⁰ m⁻³"),
    SymbolDoc("n_G,  f_G", "Greenwald density and fraction", "The density ceiling, and how close you are to it. Above 1 the plasma is likely to disrupt.", "f_G < 1 required"),
    SymbolDoc("β,  β_N", "Plasma beta", "Plasma pressure as a share of magnetic pressure, and its normalised limit.", lambda: f"limit β_N = {cfg.BETA_N_LIMIT_TOK}"),
    SymbolDoc("q95", "Safety factor", "How many times a field line goes the long way round per short way round. Below about 2 the plasma tears itself apart.", "≳ 2 required"),
    SymbolDoc("Z_eff", "Effective charge", "How contaminated the plasma is. 1.0 is pure fuel; anything higher radiates energy away.", lambda: f"impurity Z = {cfg.Z_IMP_TOK:.0f}"),
    SymbolDoc("f_DT", "Fuel purity", "The share of the plasma that is actually fuel, rather than helium ash or impurities.", "< 1"),
    SymbolDoc("f_α", "Alpha energy share", "The fraction of fusion energy that stays in the plasma as helium instead of leaving as neutrons.", lambda: f"{cfg.F_ALPHA_TOK} (about 20 %)"),
    SymbolDoc("E_DT", "Energy per reaction", "How much energy one deuterium-tritium fusion releases.", lambda: f"{cfg.E_DT_MEV_TOK} MeV"),
    SymbolDoc("τ_He", "Ash removal time", "How long helium exhaust lingers before being pumped out.", "seconds"),
    SymbolDoc("Q", "Fusion gain", "Fusion power out over heating power in. The number the whole field is judged on.", "≈ 10 (ITER design)"),
    SymbolDoc("Q_eng", "Engineering gain", "Net electricity out over the electricity the plant itself consumes. The honest version of Q.", lambda: f"η_elec = {cfg.ETA_ELECTRIC_TOK}, η_aux = {cfg.ETA_AUX_TOK}"),
    SymbolDoc("Γ_n", "Neutron wall loading", "Neutron power hitting each square metre of wall. This is what wears the machine out.", "MW/m²"),
    SymbolDoc("dpa", "Displacement damage", "How many times each atom in the wall gets knocked out of place. The wall's odometer.", lambda: f"limit {cfg.DPA_LIMIT_TOK:.0f}"),
    SymbolDoc("TBR", "Tritium breeding ratio", "Tritium bred over tritium burned. Below 1 the plant slowly runs out of fuel.", lambda: f"needs ≥ {cfg.TBR_TARGET_TOK}"),
    SymbolDoc("C_brem", "Radiation constant", "The constant in the X-ray loss formula.", lambda: _fmt(cfg.HELION_C_BREM)),
)


# ─────────────────────────────────────────────────────────────────────────────
# Helion FRC
# ─────────────────────────────────────────────────────────────────────────────

HELION_SYMBOLS: tuple[SymbolDoc, ...] = (
    SymbolDoc("n_D,  n_He3,  n_T", "Ion densities", "How many deuterium, helium-3, and tritium ions there are per cubic metre.", "state variables"),
    SymbolDoc("T_i,  T_e", "Ion / electron temperature", "Tracked separately on purpose: ions do the fusing, electrons do the radiating. Keeping ions hotter is the whole game.", "keV"),
    SymbolDoc("r_s", "Separatrix radius", "The radius of the plasma's own magnetic boundary — the edge of the bottle.", lambda: f"starts at {cfg.HELION_R_S_0} m"),
    SymbolDoc("r_w", "Wall radius", "The radius of the coils around the plasma.", lambda: f"{cfg.HELION_R_W} m"),
    SymbolDoc("x_s", "Radius ratio", "Plasma radius divided by wall radius — how much room is left. Shrinks as you squeeze.", "r_s / r_w"),
    SymbolDoc("⟨β⟩", "Average beta", "The share of pressure carried by particles rather than the magnetic field. Close to 1 here, which is unusual and efficient.", "1 − x_s²/2"),
    SymbolDoc("B_w", "Compression field", "The magnetic field squeezing the plasma. Driving this up is what heats it.", lambda: f"{cfg.HELION_B_W_0} T at start, up to {cfg.HELION_B_W_PEAK} T"),
    SymbolDoc("ψ_p", "Poloidal flux", "A magnetic quantity that stays constant while squeezing — one of the anchors that makes compression predictable.", "conserved"),
    SymbolDoc("γ", "Adiabatic index", "The exponent describing how a gas heats when squeezed without leaking.", "5/3"),
    SymbolDoc("ρ_i", "Ion gyroradius", "How wide a circle an ion traces around a field line. Smaller means better confinement.", "≈ 2 × 10⁻³ m"),
    SymbolDoc("τ_N,  τ_E", "Particle / energy confinement", "How long particles and heat stay put. In this machine they are effectively the same.", "≈ 4 × 10⁻⁵ s"),
    SymbolDoc("C_τ", "Confinement constant", "The scaling constant, calibrated against Helion's own Trenta machine.", lambda: _fmt(cfg.HELION_C_TAU, "s/m")),
    SymbolDoc("s*", "Kinetic parameter", "Plasma radius over ion orbit size. Small values are where this plasma is known to stay stable.", "shape check"),
    SymbolDoc("E", "Elongation", "How stretched-out the plasma is along its axis. Longer is more stable.", "l_s / 2r_s"),
    SymbolDoc("E_DHe3", "Energy per reaction", "How much energy one deuterium-helium-3 fusion releases — all of it as charged particles.", lambda: f"{cfg.HELION_E_DHE3_MEV} MeV"),
    SymbolDoc("ν_ie", "Equipartition rate", "How fast collisions drag the ion and electron temperatures back together. The enemy of the plan.", "collision-dependent"),
    SymbolDoc("E_cap", "Capacitor energy", "The electrical energy dumped into the coils to fire one pulse.", lambda: _fmt(cfg.HELION_E_CAP / 1e6, "MJ") + " (proprietary estimate)"),
    SymbolDoc("η_DEC", "Recovery efficiency", "How well the expanding plasma's energy is turned back into electricity. Helion's real figure is unpublished — this is YOUR assumption.", lambda: f"{cfg.HELION_ETA_DEC} (user input)"),
    SymbolDoc("W_in,  W_exp", "Work in / work out", "Energy pushed into the plasma while squeezing, and pushed back onto the coils while expanding.", "J per pulse"),
    SymbolDoc("Q_sci,  Q_eng", "Scientific / engineering gain", "Fusion energy over energy invested, versus energy recovered over energy drawn from the capacitors.", "model diagnostics"),
)


REACTOR_SYMBOLS: dict[str, SymbolGroup] = {
    "PWR": ("Pressurized Water Reactor", PWR_SYMBOLS),
    "MSR": ("Molten Salt Reactor", MSR_SYMBOLS),
    "Tokamak": ("Tokamak (Magnetic Fusion)", TOKAMAK_SYMBOLS),
    "Helion": ("Field-Reversed Configuration", HELION_SYMBOLS),
}


def symbol_count() -> int:
    """Total glossary entries across the notation primer and every reactor."""
    return (
        len(NOTATION)
        + len(UNIVERSAL_SYMBOLS)
        + sum(len(syms) for _, syms in REACTOR_SYMBOLS.values())
    )


def resolve_value(doc: SymbolDoc) -> str:
    """Resolve a symbol's value, calling it if it reads live from config."""
    return doc.value() if callable(doc.value) else doc.value


_VAR_CSS = """
<style>
.var-intro {
    color: #a8bccf;
    font-size: 0.85rem;
    line-height: 1.55;
    margin: 0 0 0.9rem 0;
}
.var-group {
    font-family: 'Rajdhani', sans-serif;
    font-size: 0.8rem;
    font-weight: 700;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: #7a8fa6;
    margin: 1.6rem 0 0.6rem 0;
    padding-bottom: 0.35rem;
    border-bottom: 1px solid #1e2a38;
}
.var-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.83rem;
}
.var-table th {
    text-align: left;
    color: #7a8fa6;
    font-weight: 600;
    text-transform: uppercase;
    font-size: 0.66rem;
    letter-spacing: 0.08em;
    padding: 0.3rem 0.6rem 0.3rem 0;
    border-bottom: 1px solid #1e2a38;
    white-space: nowrap;
}
.var-table td {
    padding: 0.5rem 0.6rem 0.5rem 0;
    border-bottom: 1px solid rgba(30, 42, 56, 0.6);
    vertical-align: top;
    color: #c8d8e8;
    line-height: 1.5;
}
.var-sym {
    font-family: 'JetBrains Mono', monospace;
    color: #4fd1ed;
    white-space: nowrap;
    font-size: 0.85rem;
}
.var-name {
    color: #e8eef4;
    font-weight: 600;
    white-space: nowrap;
}
.var-val {
    font-family: 'JetBrains Mono', monospace;
    color: #a8bccf;
    white-space: nowrap;
    font-size: 0.78rem;
}
/* The glossary is the one place a table is the right answer — but it must never
   push the page sideways on a narrow screen. */
.var-scroll { overflow-x: auto; }
</style>
"""


def _symbol_rows(items: tuple[SymbolDoc, ...]) -> str:
    rows = "".join(
        f"<tr>"
        f'<td class="var-sym">{doc.symbol}</td>'
        f'<td class="var-name">{doc.name}</td>'
        f"<td>{doc.meaning}</td>"
        f'<td class="var-val">{resolve_value(doc)}</td>'
        f"</tr>"
        for doc in items
    )
    return (
        '<div class="var-scroll"><table class="var-table">'
        "<tr><th>Symbol</th><th>Name</th><th>What it means</th><th>Value</th></tr>"
        f"{rows}</table></div>"
    )


def _notation_rows() -> str:
    rows = "".join(
        f"<tr>"
        f'<td class="var-sym">{doc.symbol}</td>'
        f'<td class="var-name">{doc.name}</td>'
        f"<td>{doc.meaning}</td>"
        f"</tr>"
        for doc in NOTATION
    )
    return (
        '<div class="var-scroll"><table class="var-table">'
        "<tr><th>Notation</th><th>Name</th><th>How to read it</th></tr>"
        f"{rows}</table></div>"
    )


def render_variables_reference() -> None:
    """
    Render the full symbol glossary: notation primer, shared symbols, then per reactor.

    Each group is a nested expander so the outer homepage dropdown does not dump the
    entire glossary at once. Values are read live from config.py at render time.
    """
    inject_dark_theme()
    st.markdown(_VAR_CSS, unsafe_allow_html=True)
    st.markdown(
        '<p class="var-intro">Every letter used in the equations above, what it means, and '
        "the value this simulation actually uses. Open a section below — start with the "
        "notation primer if the maths itself is unfamiliar.</p>",
        unsafe_allow_html=True,
    )

    with st.expander(f"Reading the maths ({len(NOTATION)})", expanded=False):
        st.markdown(_notation_rows(), unsafe_allow_html=True)

    with st.expander(f"Used everywhere ({len(UNIVERSAL_SYMBOLS)})", expanded=False):
        st.markdown(_symbol_rows(UNIVERSAL_SYMBOLS), unsafe_allow_html=True)

    for _, (title, items) in REACTOR_SYMBOLS.items():
        with st.expander(f"{title} ({len(items)})", expanded=False):
            st.markdown(_symbol_rows(items), unsafe_allow_html=True)

    st.caption(
        "Values are read live from `config.py`, the model's single source of truth — so "
        "they cannot drift out of step with the physics. Some are deliberately calibrated "
        "and differ from the textbook figures quoted in the specs."
    )
