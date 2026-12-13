# ui/physics_docs.py — Static reference content for Phase 8 (SPEC.md).
# Metadata only; no physics computations.

from __future__ import annotations

from typing import TypedDict

from physics import constants as PC


class AssumptionRow(TypedDict):
    id: str
    text: str
    reactor: str       # "Both", "PWR", or "Helion"
    sections: list[str]  # view keys — see assumptions_for_view()


class ValidityRow(TypedDict):
    equation: str
    grounding: str
    caveat: str
    reactor: str          # "PWR", "Helion", or "Both"
    confidence: str       # "H", "M", or "L"


class EquationEntry(TypedDict):
    id: str
    title: str
    latex: str
    reactor: str


# Section keys used by assumptions_for_view():
#   PWR app/dashboard: transient | lifetime | strategic | operational
#   Helion: pulse | lifetime
_ALL_PWR = ["transient", "lifetime", "strategic", "operational"]
_ALL_HELION = ["pulse", "lifetime"]

ASSUMPTIONS: list[AssumptionRow] = [
    {
        "id": "A1",
        "text": "Zero-dimensional point model — no spatial flux distributions, no 3D geometry",
        "reactor": "Both",
        "sections": _ALL_PWR + _ALL_HELION,
    },
    {
        "id": "A2",
        "text": "ODE integration via solvers (Radau, rtol=1e-6, atol=1e-9)",
        "reactor": "Both",
        "sections": ["transient", "pulse"],
    },
    {
        "id": "A3",
        "text": "Single homogeneous core region, uniform neutron flux",
        "reactor": "PWR",
        "sections": ["transient", "operational"],
    },
    {
        "id": "A4",
        "text": "Keepin 6-group U-235 parametrization for all delayed neutrons",
        "reactor": "PWR",
        "sections": ["transient"],
    },
    {
        "id": "A5",
        "text": "Feedback coefficients (Doppler, moderator) treated as constants across operating range",
        "reactor": "PWR",
        "sections": ["transient", "operational"],
    },
    {
        "id": "A6",
        "text": "D-He3 fuel mix at 50/50 by number density for Helion twin",
        "reactor": "Helion",
        "sections": _ALL_HELION,
    },
    {
        "id": "A7",
        "text": (
            "τ_E computed from [H-11] confinement (τ_N = C_τ·r_s²/ρ_i, τ_E ≈ τ_N); "
            "compression via conserved quantities [H-5] and adiabatic scaling [H-6]"
        ),
        "reactor": "Helion",
        "sections": _ALL_HELION,
    },
    {
        "id": "A8",
        "text": "Long-timescale calculations may freeze or interpolate short-timescale variables",
        "reactor": "Both",
        "sections": ["lifetime", "strategic", "operational"],
    },
    {
        "id": "A9",
        "text": "Short-timescale calculations treat material properties and burnup as constants",
        "reactor": "Both",
        "sections": ["transient", "operational", "pulse"],
    },
    {
        "id": "A10",
        "text": (
            "Secondary-side Rankine cycle not simulated — P_elec = P_th × η_actual (Eq I.2.5b) "
            "from lumped η_SG(t) with fixed η_turbine and η_generator; no SG heat transfer, "
            "steam conditions, or turbine-generator transients (η_SG is not a dynamic steam model)"
        ),
        "reactor": "PWR",
        "sections": _ALL_PWR,
    },
    {
        "id": "A11",
        "text": (
            "η_DEC = 0.80 fixed proprietary constant with UI disclaimer ([H-15], §2d) — "
            "not user-editable"
        ),
        "reactor": "Helion",
        "sections": _ALL_HELION,
    },
    {
        "id": "A12",
        "text": "Refueling outage = 30-day simulated sequence (shutdown + refueling + physics tests + startup ramp); NOT instantaneous",
        "reactor": "PWR",
        "sections": ["lifetime", "strategic", "operational"],
    },
    {
        "id": "A13",
        "text": "Each refueling: 1/3 fuel replaced, burnup and Sm partially reset per mixing rule (Eq I.3.3a-c); SG tubes inspected",
        "reactor": "PWR",
        "sections": ["lifetime", "strategic", "operational"],
    },
    {
        "id": "A14",
        "text": "Samarium-149 modeled via Pm-149/Sm-149 Bateman chain; stable after shutdown, builds up over ~2 weeks",
        "reactor": "PWR",
        "sections": _ALL_PWR,
    },
    {
        "id": "A15",
        "text": "User events inject time-varying parameter modifications; do not alter underlying ODE structure",
        "reactor": "PWR",
        "sections": ["lifetime", "strategic"],
    },
]

# Active-equation-set context shown above the filtered assumption list.
SECTION_CONTEXT: dict[tuple[str, str], str] = {
    ("PWR", "transient"): (
        "Short timescale: full kinetics and thermal transients. Burnup and aging are held "
        "fixed. Electrical power is estimated from thermal power — the steam plant is not "
        "simulated step-by-step."
    ),
    ("PWR", "operational"): (
        "Day-to-month scale: reactor stays critical, poisons reach equilibrium, "
        "boron and burnup evolve over the fuel cycle."
    ),
    ("PWR", "strategic"): (
        "Year scale: tracks long-term aging — vessel embrittlement, steam-generator "
        "efficiency, and cumulative burnup."
    ),
    ("PWR", "lifetime"): (
        "Reads a precomputed 60-year baseline. Shows cycle trends without running "
        "live short transients."
    ),
    ("Helion", "pulse"): (
        "Pulse scale: plasma energy and fuel burn per pulse. τ_E from [H-11] "
        "confinement; η_DEC is a fixed proprietary constant (§2d)."
    ),
    ("Helion", "lifetime"): (
        "One-year scale: fuel inventory, wall damage, and plasma quality degradation "
        "between pulses."
    ),
}


def _normalize_reactor(reactor: str) -> str:
    """Map UI reactor label to 'PWR' or 'Helion'."""
    return "PWR" if reactor.upper().startswith("PWR") else "Helion"


def assumptions_for_view(reactor: str, section: str) -> list[AssumptionRow]:
    """
    Filter SPEC.md assumptions A1–A15 for the active reactor and view section.

    Args:
        reactor: 'PWR', 'Helion', or dashboard label containing those tokens
        section: view key — transient | lifetime | strategic | operational | pulse
    """
    tag = _normalize_reactor(reactor)
    section_key = section.lower()
    return [
        row
        for row in ASSUMPTIONS
        if row["reactor"] in (tag, "Both") and section_key in row["sections"]
    ]


def section_context(reactor: str, section: str) -> str | None:
    """Return the active-equation-set caption for a reactor/view pair, if defined."""
    return SECTION_CONTEXT.get((_normalize_reactor(reactor), section.lower()))

VALIDITY_ROWS: list[ValidityRow] = [
    # ── PWR: short-scale neutronics ─────────────────────────────────────────
    {"equation": "I.1.1 Point kinetics",   "grounding": "Exact for 0D from neutron transport",                       "caveat": "Spatial flux effects neglected; valid for well-mixed core",            "reactor": "PWR", "confidence": "H"},
    {"equation": "I.1.2 Doppler feedback", "grounding": "Resonance integral theory; experimentally validated for UO₂", "caveat": "Constant α_D; real value varies with temperature range",               "reactor": "PWR", "confidence": "M"},
    {"equation": "I.1.3 Moderator feedback","grounding": "Water density/cross-section physics; Dancoff correction",   "caveat": "Constant α_mod; real value varies with boron concentration",          "reactor": "PWR", "confidence": "M"},
    {"equation": "I.1.4 Thermal nodes",    "grounding": "First-law thermodynamics",                                   "caveat": "Lumped R_fc ignores radial temperature profile in fuel pellet",        "reactor": "PWR", "confidence": "M"},
    {"equation": "I.1.5 Xe/I Bateman",    "grounding": "Exact nuclear decay/transmutation equations",                "caveat": "Lumped flux; no spatial xenon oscillations modeled",                    "reactor": "PWR", "confidence": "H"},
    {"equation": "I.1.6 Sm/Pm Bateman",   "grounding": "Exact nuclear decay/transmutation equations",                "caveat": "Nd-149 approximated as direct Pm yield (valid: Nd t½ << Pm t½)",        "reactor": "PWR", "confidence": "H"},
    {"equation": "I.1.7 Boron worth",      "grounding": "Linearization of 1/v absorber reactivity",                  "caveat": f"Linearized; valid B < {PC.boron_max_ppm:.0f} ppm, nonlinear above",    "reactor": "PWR", "confidence": "M"},
    # ── PWR: safety / thermal-hydraulics ───────────────────────────────────
    {"equation": "DNBR (W-3 correlation)", "grounding": "Tong W-3 empirical CHF correlation; NRC-accepted",          "caveat": "Conservative at low quality; English unit conversion applied",          "reactor": "PWR", "confidence": "M"},
    {"equation": "Decay heat (3-term)",    "grounding": "Project 3-term finite-irradiation power-law fit (t_op = 1 yr, nominal curve)", "caveat": "Intended for t ≥ 10 s (~4.7% at 10 s, ~1.14% at 1 h); floored at t_min = 1 s (~8.36%); no +20% margin applied", "reactor": "PWR", "confidence": "M"},
    {"equation": "Point kin. transient",   "grounding": "Same as I.1.1 — 6-group Keepin parameters",                 "caveat": "Valid for small perturbations (Δρ < 0.5 β); not large excursions",      "reactor": "PWR", "confidence": "M"},
    {"equation": "Reactivity superpos.",   "grounding": "Linear feedback superposition (Eq I.1.1c)",                  "caveat": "Valid for small individual feedbacks; cross-coupling terms neglected",  "reactor": "PWR", "confidence": "H"},
    # ── PWR: long-scale cycle / efficiency ─────────────────────────────────
    {"equation": "I.2.1 Burnup",           "grounding": "Neutron capture/fission first principles",                  "caveat": "Higher actinides beyond Pu-239 not tracked",                            "reactor": "PWR", "confidence": "M"},
    {"equation": "I.2.4 Boron letdown",    "grounding": "Empirical first-order approximation",                       "caveat": "Real letdown is slightly nonlinear; good to within ~5% over cycle",      "reactor": "PWR", "confidence": "M"},
    {"equation": "I.2.5 Rankine efficiency","grounding": "Thermodynamics; Carnot × component efficiencies",          "caveat": "Turbine efficiency held constant; real η varies ±3% with load",          "reactor": "PWR", "confidence": "L"},
    {"equation": "I.3.4 Startup ramp",     "grounding": "NRC/industry standard: 1%/hr post-refueling limit",        "caveat": "Simplified; real startup has physics test hold points and plateaus",     "reactor": "PWR", "confidence": "L"},
    # ── PWR: aging / materials ──────────────────────────────────────────────
    {"equation": "I.4.1 Embrittlement",    "grounding": "Eason-Odette correlation; NRC-approved methodology",        "caveat": "Simplified; full model includes Cu, Ni, P content terms",               "reactor": "PWR", "confidence": "M"},
    {"equation": "I.4.2 η_SG decay",       "grounding": "Exponential approximation",                                 "caveat": "Empirically motivated; not derived from first principles",               "reactor": "PWR", "confidence": "L"},
    {"equation": "I.4.3 Clad oxidation",   "grounding": "Cubic rate law: validated for Zircaloy-4",                  "caveat": "Valid T < 650 K; breaks down at accident temperatures",                  "reactor": "PWR", "confidence": "M"},
    # ── Helion FRC ──────────────────────────────────────────────────────────
    {"equation": "II.1.1 Bosch-Hale",      "grounding": "Published fit to experimental D-He3 cross-sections",        "caveat": "Valid 50–500 keV; extrapolation outside range unreliable",              "reactor": "Helion", "confidence": "H"},
    {"equation": "II.1.2 Plasma balance",  "grounding": "First-law energy balance; exact at 0D",                     "caveat": "τ_E is input parameter; actual FRC confinement not modeled",            "reactor": "Helion", "confidence": "M"},
    {"equation": "II.1.2c Bremsstrahlung", "grounding": "Classical radiation physics; standard plasma formula",       "caveat": "Non-relativistic; valid T < 500 keV",                                   "reactor": "Helion", "confidence": "M"},
    {"equation": "II.1.4 Compression",     "grounding": "Adiabatic ideal gas; valid for fast compression (t << τ_E)","caveat": "Real FRC compression has finite losses; treated as lossless",           "reactor": "Helion", "confidence": "M"},
    {"equation": "II.2.1 Fuel inventory",  "grounding": "Bateman-style consumption with pulsed duty cycle",          "caveat": "Quasi-static burn at fixed T_burn on long scale",                       "reactor": "Helion", "confidence": "M"},
    {"equation": "II.2.7 Z_eff / τ_E decay","grounding": "Empirical linear model",                                   "caveat": "Placeholder; no validated public data for FRC wall erosion rates",      "reactor": "Helion", "confidence": "L"},
]

EQUATIONS: list[EquationEntry] = [
    {"id": "I.1.1a", "title": "Prompt neutron population", "latex": r"\frac{dn}{dt} = \frac{\rho - \beta}{\Lambda} n + \sum_i \lambda_i C_i", "reactor": "PWR"},
    {"id": "I.1.1b", "title": "Delayed precursors", "latex": r"\frac{dC_i}{dt} = \frac{\beta_i}{\Lambda} n - \lambda_i C_i", "reactor": "PWR"},
    {"id": "I.1.1c", "title": "Total reactivity", "latex": r"\rho = \rho_{ext} + \rho_D + \rho_{mod} + \rho_{Xe} + \rho_{Sm} + \rho_{boron}", "reactor": "PWR"},
    {"id": "I.1.2", "title": "Doppler feedback", "latex": r"\rho_D = \alpha_D (T_{fuel} - T_{fuel,ref})", "reactor": "PWR"},
    {"id": "I.1.3", "title": "Moderator feedback", "latex": r"\rho_{mod} = \alpha_{mod} (T_{mod} - T_{mod,ref})", "reactor": "PWR"},
    {"id": "I.1.4a", "title": "Fuel temperature", "latex": r"m_f C_{p,f} \frac{dT_f}{dt} = P - \frac{T_f - T_c}{R_{fc}}", "reactor": "PWR"},
    {"id": "I.1.4b", "title": "Coolant temperature", "latex": r"m_c C_{p,c} \frac{dT_c}{dt} = \frac{T_f - T_c}{R_{fc}} - \dot{m} C_{p,c}(T_c - T_{in})", "reactor": "PWR"},
    {"id": "I.1.5a-c", "title": "Xe-135 / I-135 Bateman", "latex": r"\dot{I} = \gamma_I \Sigma_f \phi - \lambda_I I;\quad \dot{Xe} = \gamma_{Xe}\Sigma_f\phi + \lambda_I I - \lambda_{Xe}Xe - \sigma_{Xe}\phi Xe", "reactor": "PWR"},
    {"id": "I.1.6a-c", "title": "Sm-149 / Pm-149 Bateman", "latex": r"\dot{Pm} = \gamma_{Pm}\Sigma_f\phi - \lambda_{Pm}Pm;\quad \dot{Sm} = \lambda_{Pm}Pm - \sigma_{Sm}\phi Sm", "reactor": "PWR"},
    {"id": "I.2.1a", "title": "Burnup", "latex": r"\frac{dBU}{dt} = \frac{P_{th}}{M_U \cdot E_{fission/kg}}", "reactor": "PWR"},
    {"id": "I.2.4", "title": "Boron letdown", "latex": r"B = B_{BOC}\left(1 - \frac{BU}{BU_{EOC}}\right)", "reactor": "PWR"},
    {"id": "I.2.5a", "title": "Thermal efficiency", "latex": r"\eta_{actual} = \eta_{Carnot,0} \cdot \eta_{turbine} \cdot \eta_{generator} \cdot \eta_{SG}(t)", "reactor": "PWR"},
    {"id": "I.3.4", "title": "Startup ramp", "latex": r"\frac{dP_{set}}{dt} = r_{ramp} P_{rated}\quad (1\%/hr)", "reactor": "PWR"},
    {"id": "I.4.1b", "title": "RPV embrittlement", "latex": r"\Delta DBTT = CF \cdot f(Cu,Ni) \cdot \Phi^{0.3028}", "reactor": "PWR"},
    {"id": "II.1.1c", "title": "D-He3 reactivity (Bosch-Hale)", "latex": r"\langle\sigma v\rangle_{DHe3} = C_1 \theta \sqrt{\xi/(m_rc^2 T^3)} e^{-3\xi}", "reactor": "Helion"},
    {"id": "II.1.2b", "title": "Plasma energy", "latex": r"\frac{dW}{dt} = P_{heat} - P_{loss} - P_{brem} - W/\tau_E", "reactor": "Helion"},
    {"id": "II.1.4a", "title": "Adiabatic compression", "latex": r"T_{final} = T_{initial}\,\varepsilon^{2/3}", "reactor": "Helion"},
    {"id": "II.2.1a-b", "title": "Fuel inventory", "latex": r"\dot{N}_D = -n_D n_{He3}\langle\sigma v\rangle V f_{pulse} + \dot{N}_{D,supply}", "reactor": "Helion"},
    {"id": "II.2.2", "title": "He-3 consumption", "latex": r"\dot{M}_{He3} = R_{pulse}\,N_{fus/pulse}\,M_{He3}/N_A", "reactor": "Helion"},
    {"id": "II.2.6b", "title": "Wall dpa", "latex": r"\frac{d(dpa)}{dt} = \Gamma_n \sigma_{damage}/E_{damage}", "reactor": "Helion"},
    {"id": "II.2.7a-b", "title": "Plasma degradation", "latex": r"Z_{eff} = 1 + k_Z dpa;\quad \tau_E = \tau_{E,0}(1 - k_\tau dpa)", "reactor": "Helion"},
]
