# ui/variables_guide.py — Per-equation symbol definitions and per-family key constants.
#
# Companion to ui/equations_guide.py: that file explains what each equation DOES, this one
# says what the letters in it MEAN. Definitions are attached to the equation that uses them
# (EQUATION_SYMBOLS) on the Models & Validation view; there is no standalone glossary.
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
    SymbolDoc("η_SG", "Steam generator efficiency", "How well the steam plant converts heat. Held at its initial value in this model (no aging); only the flow correction of Eq I.2.5c moves it.", lambda: f"{cfg.ETA_SG_INIT} (constant; no aging model)"),
    SymbolDoc("r_ramp", "Startup ramp limit", "The fastest power may legally rise after refuelling.", lambda: f"{cfg.RAMP_RATE * 3600 * 100:.0f} %/hr"),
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
    SymbolDoc("D(t)", "Grid demand", "The load the plant is asked to serve in the documented load-following model [M-22] — not exposed in the UI; the live MSR page has no demand input.", "0 to 1"),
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


# ─────────────────────────────────────────────────────────────────────────────
# Supplementary symbols — letters that appear in an equation but have no entry above
# ─────────────────────────────────────────────────────────────────────────────

_PWR_EXTRA: tuple[SymbolDoc, ...] = (
    SymbolDoc("ρ_ext", "Rod reactivity", "The push from the control rods, set from outside the core.", "dk/k (shown in pcm)"),
    SymbolDoc("ρ_D", "Doppler reactivity", "The push from the fuel's own temperature.", "dk/k (shown in pcm)"),
    SymbolDoc("ρ_mod", "Moderator reactivity", "The push from the water's temperature.", "dk/k (shown in pcm)"),
    SymbolDoc("ρ_Xe,  ρ_Sm", "Poison reactivity", "What the xenon and samarium currently in the fuel cost the chain reaction.", "dk/k (shown in pcm)"),
    SymbolDoc("ρ_boron", "Boron reactivity", "What the dissolved boron costs the chain reaction.", "dk/k (shown in pcm)"),
    SymbolDoc("T_fuel,  T_fuel,ref", "Fuel temperature and reference", "The lumped fuel temperature now, and the temperature at which the Doppler term is zero.", "°C"),
    SymbolDoc("T_mod,  T_mod,ref", "Water temperature and reference", "The lumped moderator temperature now, and the temperature at which the moderator term is zero.", "°C"),
    SymbolDoc("T_f,  T_c", "Fuel / coolant temperature", "The two lumped temperatures the thermal model tracks.", "°C (state variables)"),
    SymbolDoc("m_f,  m_c", "Fuel / coolant mass", "Lumped masses that set how quickly each temperature can change.", lambda: f"{cfg.M_FUEL:,.0f} kg / {cfg.M_COOLANT:,.0f} kg"),
    SymbolDoc("C_p,f,  C_p,c", "Specific heat", "Energy needed to warm one kilogram by one degree, for the fuel and for the water.", "J/(kg·°C)"),
    SymbolDoc("T_in", "Core inlet temperature", "The temperature of the water entering the core.", "°C"),
    SymbolDoc("η_Carnot,0,  η_turbine,  η_gen", "Cycle, turbine and generator efficiencies", "The ideal heat-engine limit at the design temperatures, then the real losses in the turbine and the generator.", "fractions, 0 to 1"),
    SymbolDoc("P_elec,  P_th", "Electric / thermal power", "Electricity sent out versus heat made in the core.", "W (shown in MW)"),
    SymbolDoc("ṁ_rated", "Rated coolant flow", "The full-flow reference used by the flow correction.", lambda: _fmt(cfg.MDOT_RATED, "kg/s")),
    SymbolDoc("I,  Xe", "Iodine-135 / xenon-135", "How much of each nuclide is in the fuel. Iodine decays into xenon.", "atoms/cm³ (state variables)"),
    SymbolDoc("λ_I", "Iodine decay constant", "How fast iodine-135 decays into xenon-135.", lambda: _fmt(cfg.LAMBDA_I, "s⁻¹")),
    SymbolDoc("Pm,  Sm", "Promethium-149 / samarium-149", "How much of each nuclide is in the fuel. Promethium decays into samarium, which never decays.", "atoms/cm³ (state variables)"),
    SymbolDoc("γ_Pm", "Promethium yield", "The share of fissions that end up as promethium-149.", lambda: f"{cfg.GAMMA_PM:.4g}"),
    SymbolDoc("Xe_eq", "Equilibrium xenon", "The xenon level where production and removal balance at a steady flux.", "atoms/cm³"),
    SymbolDoc("Sm_eq", "Equilibrium samarium", "The samarium level where production and burn-off balance. The flux cancels out, so it is the same at any steady power.", "atoms/cm³"),
)

_MSR_EXTRA: tuple[SymbolDoc, ...] = (
    SymbolDoc("ρ_fuel", "Fuel-salt reactivity", "The push from the salt's temperature.", "dk/k (shown in pcm)"),
    SymbolDoc("ρ_graph", "Graphite reactivity", "The push from the graphite's temperature.", "dk/k (shown in pcm)"),
    SymbolDoc("ρ_ext,  ρ_xe,  ρ_sm,  ρ_control", "Other reactivity terms", "Externally added reactivity, the two poisons, and the control-rod step you set.", "dk/k (shown in pcm)"),
    SymbolDoc("T_fuel,  T_fuel,ref", "Salt temperature and reference", "The lumped fuel-salt temperature now, and the temperature at which its feedback is zero.", "°C"),
    SymbolDoc("T_graph,  T_graph,ref", "Graphite temperature and reference", "The lumped graphite temperature now, and the temperature at which its feedback is zero.", "°C"),
    SymbolDoc("T_fuel,  T_graph,  T_hx", "Node temperatures", "The three lumped temperatures: salt in the core, graphite, and salt in the heat exchanger.", "°C (state variables)"),
    SymbolDoc("m_f,  m_g,  m_h", "Node masses", "Lumped masses of core salt, graphite and heat-exchanger salt.", lambda: f"{cfg.M_SALT_CORE_MSR:,.0f} / {cfg.M_GRAPH_MSR:,.0f} / {cfg.M_SALT_HX_MSR:,.0f} kg"),
    SymbolDoc("C_p,f,  C_p,g,  C_p,h", "Specific heats", "Energy needed to warm one kilogram of each material by one degree.", "J/(kg·°C)"),
    SymbolDoc("Q_secondary", "Heat removed", "Heat carried away by the secondary loop through the heat exchanger.", "W"),
    SymbolDoc("I,  Xe", "Iodine-135 / xenon-135", "How much of each nuclide is in the salt. Iodine decays into xenon.", "atoms/cm³ (state variables)"),
    SymbolDoc("λ_I", "Iodine decay constant", "How fast iodine-135 decays into xenon-135.", lambda: _fmt(cfg.LAMBDA_I, "s⁻¹")),
    SymbolDoc("THORIUM,  ENRICHED_U", "Fuel-cycle setting", "Which delayed-neutron data the kinetics uses: uranium-233 bred from thorium, or uranium-235.", "selector"),
    SymbolDoc("P_electric,  P_thermal", "Electric / thermal power", "Electricity out versus heat made in the core.", "W (shown in MW)"),
    SymbolDoc("η_thermal", "Power-cycle efficiency", "The conversion efficiency you choose. The real MSRE had no turbine.", "slider"),
    SymbolDoc("α_f,  α_g", "Salt / graphite coefficients", "Short names for α_fuel and α_graph.", lambda: f"{cfg.ALPHA_FUEL_MSR * 1e5:.1f} / {cfg.ALPHA_GRAPH_MSR * 1e5:.1f} pcm/°C"),
    SymbolDoc("ΔT_fg", "Graphite-over-salt temperature", "How much hotter the graphite runs than the salt.", "°C"),
    SymbolDoc("δρ_Xe", "Xenon worth change", "How far the xenon worth has moved from its rated value.", "dk/k"),
    SymbolDoc("ρ_ext", "External reactivity", "Rod or control reactivity added from outside.", "dk/k"),
    SymbolDoc("T_in,  T_out", "Inlet / outlet salt temperature", "The salt temperature entering and leaving the core.", "°C"),
    SymbolDoc("T_fuel,rated,  T_rated", "Rated temperatures", "The salt temperatures at the rated operating point.", "°C"),
    SymbolDoc("M_freeze", "Freeze margin", "How far the coldest salt sits above its freezing point.", "°C"),
    SymbolDoc("Ṗ_MSR,  Ṗ_PWR", "Ramp rates", "How fast each kind of plant can change its power.", "%/min, %/hr"),
    SymbolDoc("D_high,  D_low,  d", "Demand levels", "High and low demand in a daily cycle, and the number of weekdays.", "fractions; days"),
    SymbolDoc("n_daily,  n_weekly", "Average power", "Average power fraction over a day or over a week.", "0 to 1"),
)

_TOKAMAK_EXTRA: tuple[SymbolDoc, ...] = (
    SymbolDoc("A_wall", "First-wall area", "Stored machine datum; no live computation uses it.", lambda: " / ".join(f"{cfg.TOK_MACHINES[k]['A_wall']:.0f} m² ({k})" for k in (cfg.TOK_MACHINE_ITER, cfg.TOK_MACHINE_SPARC))),
    SymbolDoc("W", "Stored energy", "The heat held in the plasma.", "J"),
    SymbolDoc("n_DT,  n_He,  n_imp", "Fuel, ash and impurity densities", "How many fuel ions, helium-ash ions and impurity ions there are per cubic metre.", "m⁻³"),
    SymbolDoc("Z_imp", "Impurity charge", "The charge of the impurity ion assumed in the plasma.", lambda: f"{cfg.Z_IMP_TOK:.0f}"),
    SymbolDoc("⟨σv⟩", "Fusion reactivity", "How often a pair of nuclei fuses at temperature T, averaged over their speeds (Bosch–Hale fit).", "m³/s"),
    SymbolDoc("P_fus", "Fusion power", "Total power released by fusion.", "W (shown in MW)"),
    SymbolDoc("P_α,  P_n", "Alpha / neutron power", "The part of fusion power carried by helium (stays in the plasma) and by neutrons (leaves).", "W"),
    SymbolDoc("P_aux", "Auxiliary heating", "External heating power — a slider.", "MW"),
    SymbolDoc("P_brem", "Bremsstrahlung", "X-ray radiation lost from the plasma.", "W"),
    SymbolDoc("P_trans", "Transport loss", "Heat leaking out across the magnetic field.", "W"),
    SymbolDoc("P_heat", "Heating power", "The total heating that the confinement law is evaluated at.", "MW"),
    SymbolDoc("n_19", "Density in fitted units", "Line-average electron density in units of 10¹⁹ m⁻³, as the fitted law expects.", "10¹⁹ m⁻³"),
    SymbolDoc("M_i", "Ion mass", "Average fuel-ion mass in atomic mass units.", "amu"),
    SymbolDoc("f_ign,  P_loss", "Ignition fraction / loss power", "Alpha heating divided by everything leaking out. At 1 or above the plasma heats itself.", "—"),
    SymbolDoc("Φ_Lawson,  n_i", "Triple product / ion density", "Density times temperature times confinement time — the scorecard for any fusion plasma.", "m⁻³·keV·s"),
    SymbolDoc("β_max,  f_β", "Pressure ceiling / fraction", "The highest plasma pressure the field can hold, and how close you are to it.", "f_β < 1 required"),
    SymbolDoc("P_elec,  P_thermal,  P_recirc", "Electric, thermal and recirculating power", "Electricity out, heat captured, and the electricity the plant feeds back to itself.", "W"),
    SymbolDoc("η_elec", "Power-cycle efficiency", "How much captured heat becomes electricity.", lambda: f"{cfg.ETA_ELECTRIC_TOK}"),
)

_HELION_EXTRA: tuple[SymbolDoc, ...] = (
    SymbolDoc("n_i,  n_e", "Ion / electron density", "How many ions and electrons there are per cubic metre.", "m⁻³"),
    SymbolDoc("n̄_i,  n̄_e", "Average densities", "Ion and electron densities averaged over the plasma volume.", "m⁻³"),
    SymbolDoc("r_0", "Field-null radius", "The radius inside the plasma where its own field passes through zero.", "m"),
    SymbolDoc("⟨p⟩", "Average pressure", "Plasma pressure averaged over the volume.", "Pa"),
    SymbolDoc("μ_0", "Magnetic constant", "The universal constant linking magnetic field to magnetic pressure.", lambda: _fmt(cfg.MU0, "H/m")),
    SymbolDoc("l_s", "Separatrix length", "How long the plasma is along its axis.", "m"),
    SymbolDoc("N,  p", "Particle count / pressure", "The total number of particles (held fixed while squeezing) and the plasma pressure.", "count; Pa"),
    SymbolDoc("P_comp", "Compression heating", "Heating from the magnetic squeeze, split between ions and electrons.", "W/m³"),
    SymbolDoc("P_ei", "Ion–electron transfer", "Heat flowing from the hotter ions to the cooler electrons by collisions.", "W/m³"),
    SymbolDoc("P_trans", "Transport loss", "Heat leaking out of the plasma, for ions and for electrons.", "W/m³"),
    SymbolDoc("P_fus,i,  P_fus,e", "Fusion heating shares", "Fusion-product heating delivered to the ions and to the electrons.", "W/m³"),
    SymbolDoc("P_brem", "Bremsstrahlung", "X-ray radiation lost by the electrons.", "W/m³"),
    SymbolDoc("C_brem", "Radiation constant", "The constant in the X-ray loss formula.", lambda: _fmt(cfg.HELION_C_BREM)),
    SymbolDoc("Z_eff", "Effective charge", "How strongly the plasma radiates compared with pure hydrogen. Helium-3's double charge raises it.", lambda: f"{cfg.HELION_Z_EFF_0} at start"),
    SymbolDoc("m_i,  q", "Ion mass / charge", "The mass and electric charge of the ion whose orbit sets the gyroradius.", "kg; C"),
    SymbolDoc("⟨σv⟩", "Fusion reactivity", "How often a pair of nuclei fuses at temperature T, averaged over their speeds, for each reaction branch.", "cm³/s (× 10⁻⁶ for m³/s)"),
    SymbolDoc("C_1,  θ,  ξ,  m_r c²", "Bosch–Hale fit terms", "Published fit coefficient and helper variables for each reaction.", "tabulated per reaction"),
    SymbolDoc("P_fus", "Fusion power density", "Fusion power released per cubic metre.", "W/m³"),
    SymbolDoc("E_DD", "Energy per D–D reaction", "Energy released by a deuterium–deuterium fusion, per branch.", "MeV"),
    SymbolDoc("N_n,  N_T", "Neutrons / tritium made", "Running counts of neutrons and tritium produced by the side reactions.", "count (state variables)"),
    SymbolDoc("Φ_Lawson", "Triple product", "Density times temperature times confinement time — the scorecard for any fusion plasma.", "m⁻³·keV·s"),
    SymbolDoc("E_rec,  E_fus", "Recovered / fusion energy", "Electrical energy returned to the capacitors, and fusion energy released, per pulse.", "J"),
    SymbolDoc("η_circuit", "Circuit recovery efficiency", "The share of leftover coil energy the circuit hands back. Locked at 0 in Faithful mode.", lambda: f"0 (Faithful); up to {cfg.ETA_CIRCUIT_SLIDER_MAX} in Exploration"),
    SymbolDoc("E_vac", "Vacuum field energy", "Magnetic energy stored in the field outside the plasma.", "J"),
)

EXTRA_SYMBOLS: dict[str, tuple[SymbolDoc, ...]] = {
    "PWR": _PWR_EXTRA,
    "MSR": _MSR_EXTRA,
    "Tokamak": _TOKAMAK_EXTRA,
    "Helion": _HELION_EXTRA,
}

# Which symbols each equation uses, keyed by EquationDoc.label. Every string must resolve
# through _lookup_chain(reactor); tests/test_homepage.py enforces that.
EQUATION_SYMBOLS: dict[str, tuple[str, ...]] = {
    # PWR
    "I.1.1a-b": ("n", "t", "ρ", "β", "βᵢ", "Λ", "λᵢ", "Cᵢ"),
    "I.1.1c": ("ρ", "ρ_ext", "ρ_D", "ρ_mod", "ρ_Xe,  ρ_Sm", "ρ_boron"),
    "I.1.2": ("ρ_D", "α_D", "T_fuel,  T_fuel,ref"),
    "I.1.3": ("ρ_mod", "α_mod", "T_mod,  T_mod,ref"),
    "I.1.7": ("ρ_boron", "w_B", "B"),
    "I.1.4a-b": ("T_f,  T_c", "m_f,  m_c", "C_p,f,  C_p,c", "P", "R_fc", "ṁ", "T_in"),
    "I.2.5a-c": ("η_Carnot,0,  η_turbine,  η_gen", "η_SG", "P_elec,  P_th", "ṁ", "ṁ_rated"),
    "I.1.5a-c": ("I,  Xe", "γ_I,  γ_Xe", "Σ_f", "φ", "λ_I", "λ_Xe", "σ_Xe", "K_Xe,  K_Sm", "ρ_Xe,  ρ_Sm"),
    "I.1.6a-c": ("Pm,  Sm", "γ_Pm", "Σ_f", "φ", "λ_Pm", "σ_Sm", "K_Xe,  K_Sm", "ρ_Xe,  ρ_Sm"),
    "I.2.2": ("Xe_eq", "γ_I,  γ_Xe", "Σ_f", "φ", "λ_Xe", "σ_Xe"),
    "I.2.3": ("Sm_eq", "γ_Pm", "Σ_f", "σ_Sm"),
    # MSR
    "[M-1]": ("n", "t", "ρ", "β", "Λ", "λᵢ", "Cᵢ_core,  Cᵢ_loop"),
    "[M-2] [M-3]": ("Cᵢ_core,  Cᵢ_loop", "βᵢ", "Λ", "λᵢ", "n", "τ_core", "τ_loop"),
    "[M-4]": ("β_eff", "βᵢ", "λᵢ", "τ_core", "τ_loop", "Δβ_circ", "β"),
    "[M-5]": ("ρ_fuel", "α_fuel", "T_fuel,  T_fuel,ref"),
    "[M-6]": ("ρ_graph", "α_graph", "T_graph,  T_graph,ref"),
    "[M-7]": ("ρ", "ρ_fuel", "ρ_graph", "ρ_ext,  ρ_xe,  ρ_sm,  ρ_control"),
    "[M-8a-c]": ("T_fuel,  T_graph,  T_hx", "m_f,  m_g,  m_h", "C_p,f,  C_p,g,  C_p,h", "P", "R_fg", "ṁ_f", "γ_g", "Q_secondary"),
    "[M-9a-c]": ("I,  Xe", "γ_I,  γ_Xe", "Σ_f", "φ", "λ_I", "λ_Xe", "σ_Xe", "ε_strip", "τ_strip", "K_Xe,  K_Sm"),
    "[M-18]": ("THORIUM,  ENRICHED_U", "βᵢ", "λᵢ", "Λ", "β"),
    "[M-15]": ("P_electric,  P_thermal", "η_thermal"),
    "[M-22a-b]": ("Q_secondary", "P_0", "D(t)", "n"),
    "[M-22c-e]": ("α_f,  α_g", "T_fuel,rated,  T_rated", "ΔT_fg", "δρ_Xe", "ρ_ext", "ΔT_core", "ṁ_f", "P_0", "T_in,  T_out"),
    "[M-22f]": ("M_freeze", "T_in,  T_out", "T_liquidus"),
    "[M-22g-h]": ("ρ_ext", "α_f,  α_g", "ΔT_fg", "δρ_Xe", "T_fuel,rated,  T_rated", "T_in,  T_out"),
    "[M-22i]": ("Ṗ_MSR,  Ṗ_PWR",),
    "[M-22j]": ("n_daily,  n_weekly", "D_high,  D_low,  d", "D(t)"),
    # Tokamak
    "[T-1]": ("V", "R_0", "a", "κ", "A_wall"),
    "[T-2]": ("W", "n_e", "k_B", "T", "V"),
    "[T-9]": ("n_e", "n_DT,  n_He,  n_imp", "Z_imp", "Z_eff"),
    "[T-6]": ("⟨σv⟩", "T"),
    "[T-7]": ("P_fus", "n_DT,  n_He,  n_imp", "⟨σv⟩", "E_DT", "V", "P_α,  P_n", "f_α"),
    "[T-15]": ("W", "P_α,  P_n", "P_aux", "P_brem", "P_trans", "n_DT,  n_He,  n_imp", "τ_He", "P_fus", "E_DT", "V"),
    "[T-8]": ("τ_E", "H_98", "C_98", "I_p", "B_0", "P_heat", "n_19", "R_0", "M_i", "κ", "ε"),
    "[T-10]": ("P_brem", "C_brem", "Z_eff", "n_e", "T", "V"),
    "[T-11]": ("P_trans", "W", "τ_E"),
    "[T-12]": ("Q", "P_fus", "P_aux"),
    "[T-13]": ("f_ign,  P_loss", "P_α,  P_n", "P_brem"),
    "[T-14]": ("Φ_Lawson,  n_i", "T", "τ_E"),
    "[T-3]": ("n_G,  f_G", "I_p", "a", "n_e"),
    "[T-4]": ("β_max,  f_β", "β,  β_N", "I_p", "a", "B_0"),
    "[T-5]": ("q95", "a", "B_0", "R_0", "I_p", "κ", "δ"),
    "[T-16]": ("P_elec,  P_thermal,  P_recirc", "η_elec", "Q_eng"),
    # Helion FRC
    "[H-1]": ("n_i,  n_e", "n_D,  n_He3,  n_T"),
    "[H-2] [H-3] [H-4]": ("⟨β⟩", "x_s", "r_s", "r_w", "r_0", "⟨p⟩", "B_w", "μ_0", "n̄_i,  n̄_e", "k_B", "T_i,  T_e"),
    "[H-16]": ("s*", "r_s", "ρ_i", "E", "l_s"),
    "[H-5] [H-6]": ("N,  p", "ψ_p", "V", "γ", "T", "B_w"),
    "[H-7] [H-8]": ("n_i,  n_e", "k_B", "T_i,  T_e", "P_comp", "P_ei", "P_trans", "P_fus,i,  P_fus,e", "P_brem"),
    "[H-9]": ("P_ei", "n_i,  n_e", "k_B", "T_i,  T_e", "ν_ie"),
    "[H-10]": ("P_brem", "C_brem", "Z_eff", "n_i,  n_e", "T_i,  T_e", "V"),
    "[H-11]": ("τ_N,  τ_E", "C_τ", "r_s", "ρ_i", "m_i,  q", "k_B", "T_i,  T_e", "B_w"),
    "[H-12]": ("⟨σv⟩", "C_1,  θ,  ξ,  m_r c²", "T"),
    "[H-13]": ("P_fus", "n_D,  n_He3,  n_T", "⟨σv⟩", "E_DHe3", "E_DD"),
    "[H-14]": ("N_n,  N_T", "n_D,  n_He3,  n_T", "⟨σv⟩", "V"),
    "[H-17]": ("Φ_Lawson", "n_i,  n_e", "T_i,  T_e", "τ_N,  τ_E"),
    "[H-15]": ("E_rec,  E_fus", "η_DEC", "W_in,  W_exp", "η_circuit", "E_vac", "Q_sci,  Q_eng", "E_cap"),
}


def _lookup_chain(reactor: str) -> tuple[tuple[SymbolDoc, ...], ...]:
    """Where an equation's symbols are looked up, most specific first."""
    own = REACTOR_SYMBOLS[reactor][1]
    shared = (PWR_SYMBOLS,) if reactor == "MSR" else ()  # MSR reuses the PWR kinetics/poison letters
    return (EXTRA_SYMBOLS[reactor], own, *shared, UNIVERSAL_SYMBOLS)


def find_symbol(reactor: str, symbol: str) -> SymbolDoc | None:
    """Resolve one symbol string for a reactor, or None if nothing defines it."""
    for group in _lookup_chain(reactor):
        for doc in group:
            if doc.symbol == symbol:
                return doc
    return None


def symbols_for_equation(reactor: str, label: str) -> tuple[SymbolDoc, ...]:
    """The definitions shown under one equation, in the order listed in EQUATION_SYMBOLS."""
    docs = (find_symbol(reactor, s) for s in EQUATION_SYMBOLS.get(label, ()))
    return tuple(d for d in docs if d is not None)


def key_constants_for(reactor: str) -> tuple[SymbolDoc, ...]:
    """A family's config-backed constants: the entries whose value is read live from config."""
    return tuple(d for d in REACTOR_SYMBOLS[reactor][1] if callable(d.value))


def resolve_value(doc: SymbolDoc) -> str:
    """Resolve a symbol's value, calling it if it reads live from config."""
    return doc.value() if callable(doc.value) else doc.value


VAR_CSS = """
<style>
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
/* Constants tables must never push the page sideways on a narrow screen. */
.var-scroll { overflow-x: auto; }
.var-eq-list {
    margin: 0.2rem 0 0.3rem 1.1rem;
    padding: 0;
    color: #c8d8e8;
    font-size: 0.82rem;
    line-height: 1.5;
}
.var-eq-list li { margin: 0.15rem 0; }
.var-eq-list .var-name, .var-eq-list .var-val { white-space: normal; }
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


def equation_symbols_html(reactor: str, label: str) -> str:
    """'Where' block for one equation card: each symbol, its name, meaning and value."""
    docs = symbols_for_equation(reactor, label)
    if not docs:
        return ""
    items = "".join(
        f'<li><span class="var-sym">{d.symbol}</span> '
        f'<span class="var-name">{d.name}</span> — {d.meaning} '
        f'<span class="var-val">[{resolve_value(d)}]</span></li>'
        for d in docs
    )
    return f'<ul class="var-eq-list">{items}</ul>'


def render_key_constants(reactor: str) -> None:
    """Table of a family's config-backed constants, each value read from config at render time."""
    inject_dark_theme()
    st.markdown(VAR_CSS, unsafe_allow_html=True)
    st.markdown(_symbol_rows(key_constants_for(reactor)), unsafe_allow_html=True)
