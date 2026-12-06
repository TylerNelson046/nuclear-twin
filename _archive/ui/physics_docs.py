# ui/physics_docs.py — Static reference content for Phase 8 (SPEC.md).
# Metadata only; no physics computations.

from __future__ import annotations

from typing import TypedDict

from physics import constants as PC


class AssumptionRow(TypedDict):
    id: str
    text: str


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


ASSUMPTIONS: list[AssumptionRow] = [
    {"id": "A1", "text": "Zero-dimensional point model — no spatial flux distributions, no 3D geometry"},
    {"id": "A2", "text": "ODE integration via scipy.integrate.solve_ivp, method='Radau', rtol=1e-6, atol=1e-9"},
    {"id": "A3", "text": "Single homogeneous core region, uniform neutron flux"},
    {"id": "A4", "text": "Keepin 6-group U-235 parametrization for all delayed neutrons"},
    {"id": "A5", "text": "Feedback coefficients (Doppler, moderator) treated as constants across operating range"},
    {"id": "A6", "text": "D-He3 fuel mix at 50/50 by number density for Helion twin"},
    {"id": "A7", "text": "Helion confinement, compression specs, and direct energy conversion efficiency NOT modeled — user parameters only"},
    {"id": "A8", "text": "Long-timescale calculations may freeze or interpolate short-timescale variables"},
    {"id": "A9", "text": "Short-timescale calculations treat material properties and burnup as constants"},
    {"id": "A10", "text": "Steam generator modeled as single lumped efficiency η_SG(t) — no explicit SG geometry or tube model"},
    {"id": "A11", "text": "Helion direct energy conversion = user-supplied η_direct parameter; default 0.0; disclaimer shown in UI"},
    {"id": "A12", "text": "Refueling outage = 30-day simulated sequence (shutdown + refueling + physics tests + startup ramp); NOT instantaneous"},
    {"id": "A13", "text": "Each refueling: 1/3 fuel replaced, burnup and Sm partially reset per mixing rule (Eq I.3.3a-c); SG tubes inspected"},
    {"id": "A14", "text": "Samarium-149 modeled via Pm-149/Sm-149 Bateman chain; stable after shutdown, builds up over ~2 weeks"},
    {"id": "A15", "text": "User events inject time-varying parameter modifications; do not alter underlying ODE structure"},
]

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
    {"equation": "Decay heat (ANS-5.1)",   "grounding": "ANS-5.1-2014 three-term decay heat fit; industry standard", "caveat": "+20% uncertainty band applied; valid t > 10 s post-trip",              "reactor": "PWR", "confidence": "H"},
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
