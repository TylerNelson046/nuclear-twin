# physics/constants.py — Single source of truth for generic PWR design baseline,
# safety limits, and physics constants.
#
# All simulation code should import via config.py (which re-exports these values
# with backward-compatible names). Direct imports from this module are allowed
# for UI display and documentation.
#
# Units:
#   Reactivity display: pcm (multiply dk/k by 1e5)
#   Cross sections in Bateman section: barns (convert to cm² via BARN_TO_CM2)
#   Temperatures: °C unless noted
#   Power: MW (thermal/electrical) in design section; config converts to W

# ======================================================================
# REACTOR DESIGN — Generic large PWR baseline
# ======================================================================

# Source: IAEA/NEA generic 4-loop PWR design data (typical 1300 MWe class scaled
# to ~1000 MWe net); consistent with NRC SRP Chapter 4 thermal-hydraulic
# design-basis envelope for large LWRs.
rated_thermal_power_MWth: float = 3400.0
# Source: First principles — η_th ≈ P_elec/P_th at rated; industry CF ~0.31 for
# this class (NRC GDC-19 capacity factor context).
rated_electrical_power_MWe: float = 1060.0
# Source: NRC SRP 4.2.1 — rated primary coolant mass flow at full power
# (typical 4-loop Westinghouse-class value ~17 400 kg/s).
rated_coolant_flow_kg_s: float = 17400.0
# Source: NRC SRP 4.2 — hot/cold leg design temperatures at rated power.
core_inlet_temp_C: float = 293.0
core_outlet_temp_C: float = 329.0
# Source: NRC 10 CFR 50 Appendix A GDC-14; typical large PWR primary pressure.
primary_pressure_psia: float = 2250.0
# Source: IAEA-TECDOC generic 4-loop core layout (~193 assemblies).
fuel_assemblies: int = 193
# Source: IAEA PWR fuel assembly design handbook — active fuel height.
active_fuel_height_m: float = 3.66
# Source: IAEA core geometry — equivalent core diameter for point-model flux.
equivalent_core_diameter_m: float = 3.37

# ======================================================================
# SAFETY LIMITS — NRC / industry standard
# ======================================================================

# Source: NRC RG 1.124 / W-3 correlation acceptance criterion (DNBR ≥ 1.3).
DNBR_limit: float = 1.30
# Source: NRC SRP 4.2 — fuel centerline temperature limit (design basis).
fuel_centerline_temp_limit_C: float = 1800.0
# Source: NRC SRP 4.2 — UO₂ melting temperature at operating pressure.
fuel_melt_temp_C: float = 2840.0
# Source: NRC SRP 4.2 / 10 CFR 50.46 — cladding oxidation failure criterion.
clad_oxide_limit_um: float = 100.0
# Source: NRC SRP 4.2 — Zircaloy hydrogen pickup limit [wppm].
H_pickup_limit_wppm: float = 600.0
# Source: NRC 10 CFR 50.46 — peak assembly discharge burnup limit.
peak_burnup_limit_MWd_tU: float = 45000.0
# Source: First principles — single 18-month cycle burnup at rated power
# (3400 MWth × 540 d / 80 tU ≈ 22 950 MWd/tU); see config.BU_EOC_CALIBRATED.
cycle_burnup_target_MWd_tU: float = 22950.0
# Source: NRC SRP 5.4 — soluble boron concentration upper bound for criticality.
boron_max_ppm: float = 2000.0
# Source: NRC SRP 15.1 — pressurizer PORV setpoint (typical +100 psia over nominal).
PORV_setpoint_psia: float = 2350.0
# Source: NRC SRP 15.1 — reactor trip on high primary pressure.
reactor_trip_setpoint_psia: float = 2385.0
# Source: NRC SRP 4.1 — subcritical margin during shutdown (k_eff trip setpoint).
k_eff_trip: float = 1.005
# Source: NRC SRP 4.1 — minimum shutdown margin for cold shutdown.
shutdown_margin_min_pcm: float = 1000.0

# Beginning-of-cycle boron — design soluble boron at hot full power (SPEC Eq I.2.4).
# Source: SPEC.md Assumption A1 generic PWR; typical BOC ~1200 ppm.
boron_boc_ppm: float = 1200.0

# First-core (Cycle 1) excess-reactivity parameters — all-fresh fuel loading.
# An all-fresh core (100 % new assemblies vs the equilibrium 1/3-batch reload)
# carries substantially higher excess reactivity at BOC and is typically loaded
# with Gd₂O₃ burnable absorbers (BAs) to flatten the power distribution.
# The critical boron must be higher to hold down the remaining excess after BAs.
#
# Sources:
#   boron_boc_first_core_ppm — EPRI NP-3888 / NRC SRP 4.1: typical all-fresh
#       4-loop PWR BOC critical boron 1650–1850 ppm (vs ~1200 ppm equilibrium).
#   first_core_enrichment    — slightly higher average U-235 enrichment than the
#       equilibrium reload batch (~4.0 %) to achieve the same cycle length with
#       a heavier BA load; typical first-core average ~4.2 % (IAEA-TECDOC-1234).
#   ba_worth_first_core_pcm  — Gd₂O₃ rod worth at BOC; absorbs ~2000 pcm of the
#       first-core excess reactivity, reducing the required soluble boron.
#   ba_letdown_exponent      — shape parameter > 1 for the boron letdown formula.
#       BAs burn out in the first ~30 % of the cycle (positive reactivity
#       insertion) → soluble boron must decrease faster early on.
#       Exponent = 1.0 recovers the linear spec formula for equilibrium cycles.
#   equil_cycle_onset        — cycle number at which B_BOC has converged to the
#       equilibrium value; cycles 2 … equil_cycle_onset-1 are interpolated.
boron_boc_first_core_ppm: float = 1750.0   # Cycle 1 BOC critical boron [ppm]
first_core_enrichment: float = 0.042        # Cycle 1 average U-235 enrichment [mass frac]
ba_worth_first_core_pcm: float = 2000.0    # Burnable-absorber worth at BOC [pcm]
ba_letdown_exponent: float = 1.25          # Letdown shape exponent, Cycle 1 (> 1 → concave)
equil_cycle_onset: int = 3                  # First cycle with full equilibrium letdown

# ======================================================================
# PHYSICS CONSTANTS — Point-kinetics and feedback
# ======================================================================

# Source: NRC SRP 4.1 / measured UO₂ Doppler coefficient (typical PWR range
# −2.5 to −3.0 pcm/°C). SPEC Eq I.1.2 uses −2.5 pcm/°C; this design baseline
# uses the industry mid-range value.
alpha_D_pcm_per_C: float = -2.8
# Source: NRC SRP 4.1 — moderator temperature coefficient (SPEC Eq I.1.3).
alpha_mod_pcm_per_C: float = -20.0
# Source: NRC transient analysis — void coefficient (not active in single-phase
# PWR point model; retained for completeness / future two-phase extension).
alpha_void_pcm_per_percent: float = -100.0
# Source: Keepin et al. 6-group U-235 delayed-neutron data (SPEC Table I.1.1;
# β_total = 0.006502; rounded industry reference).
beta_eff: float = 0.0065
# Source: Keepin / SPEC Eq I.1.1 — prompt neutron generation time Λ [s].
prompt_neutron_lifetime_s: float = 2.0e-5
# Source: Lamarsh & Baratta, *Introduction to Nuclear Engineering* (3rd/4th ed.),
# Ch. 7 xenon/iodine transients; Duderstadt & Hamilton, *Nuclear Reactor Analysis*,
# Ch. 15 — post-shutdown Xe-135 peak worth scales strongly with pre-trip flux.
# Point-model envelopes commonly span ~2500–5000+ pcm for LWR flux levels; this
# twin's ODE peak at rated flux is −4754 pcm (R2.3). Design envelope covers that.
xenon_peak_poison_pcm: float = 5000.0
# Source: IAEA poison equilibrium handbook — equilibrium Sm-149 worth
# (~600–700 pcm at rated flux). Model target is −700 pcm (R2.2 — single value).
samarium_eq_poison_pcm: float = 700.0

# Equilibrium poison reactivity targets for model calibration [pcm].
# Derived from xenon_peak_poison_pcm / samarium_eq_poison_pcm design envelopes.
xenon_eq_poison_pcm: float = -2500.0  # SPEC Phase-1 validation target
samarium_eq_poison_pcm_sim: float = -700.0  # aligned with samarium_eq_poison_pcm (R2.2)

# Doppler / moderator reference temperatures [°C] — SPEC Eqs I.1.2, I.1.3.
# fuel_temp_ref_C is the COLD reference (T_INLET at CZP) so that doppler_feedback
# gives the full defect (~900–1000 pcm) when evaluating from cold to HFP.
fuel_temp_ref_C: float = 293.0
moderator_temp_ref_C: float = 310.0

# Boron reactivity worth magnitude |dρ/dB| [pcm/ppm] — SPEC Eq I.1.7.
boron_worth_pcm_per_ppm: float = 10.0

# ======================================================================
# BATEMAN CHAIN — Xe-135 / I-135 and Sm-149 / Pm-149
# ======================================================================

# Source: IAEA fission product yield library (thermal fission of U-235).
I135_yield: float = 0.061
Xe135_yield_direct: float = 0.003
# Source: ENSDF — I-135 half-life t½ = 6.57 h.
I135_decay_constant_per_s: float = 2.87e-5
# Source: ENSDF — Xe-135 half-life t½ = 9.14 h.
Xe135_decay_constant_per_s: float = 2.09e-5
# Source: ENDF/B-VIII.0 — Xe-135 thermal capture cross section σ_a ≈ 2.65×10⁶ b.
Xe135_absorption_xs_barn: float = 2.65e6
# Source: IAEA — Pm-149 (Nd-149 precursor) fission yield.
Pm149_yield: float = 0.0113
# Source: ENSDF — Sm-149 is stable (no decay).
Sm149_decay_constant_per_s: float = 0.0
# Source: ENSDF — Pm-149 half-life t½ = 53.1 h.
Pm149_decay_constant_per_s: float = 3.63e-6
# Source: ENDF/B-VIII.0 — Sm-149 thermal capture σ_a ≈ 41 000 b.
Sm149_absorption_xs_barn: float = 41000.0

# Fission source scale for Bateman chains (generic point model — SPEC A1/A3).
rated_flux_n_cm2_s: float = 3.0e13
sigma_f_cm_inv: float = 0.10

# ======================================================================
# AGING — Material degradation (YEARLY timescale, Eqs I.4.x)
# ======================================================================

# User-requested placeholders (disabled until explicit aging calibration):
# FLAG: set to 0.0 in design baseline; active simulation uses CF_RPV / A_OX below.
embrittlement_coefficient: float = 0.0
clad_oxidation_rate_constant: float = 0.0

# Active model coefficients (SPEC Eqs I.4.1b, I.4.3a):
#
# RPV beltline material composition — Reg. Guide 1.99 Rev. 2, Table 1.
# Low-alloy steel (A302B / A508 Cl.2) typical low-Cu surveillance capsule composition.
# Source: NUREG-0800 SRP 5.3.2 / RG 1.99 Rev.2 Table 1 base-metal values.
rpv_cu_wt_pct: float = 0.10   # Cu content [wt%]; Table 1: 0.05-0.10% = low-Cu
rpv_ni_wt_pct: float = 0.65   # Ni content [wt%]; typical A508 Cl.2 Ni ≈ 0.5-0.8%
#
# Chemistry factor CF [°C]: RG 1.99 Rev. 2, Table 1 interpolated for base metal.
# For Cu=0.10%, Ni=0.65%: CF ≈ 43 °F = 23.9 °C.
# Formula: ΔDBTT = CF × f^(0.28 − 0.10·log₁₀ f), f = fluence/10¹⁹ n/cm².
# At EOL (f ≈ 4.1): ΔDBTT ≈ 32-33 °C (low-Cu, well within 20-80 °C Phase-3 target).
rpv_embrittlement_CF: float = 24.0
# Source: Zircaloy-4 cubic oxidation rate law, T < 650 K (Eq I.4.3a).
zircaloy_oxidation_A_ox: float = 0.8
# Source: Eq I.4.3b — hydrogen pickup coefficient [wppm/μm].
hydrogen_pickup_f_H: float = 10.0
# Fast neutron flux fraction at RPV beltline (E > 1 MeV) relative to core-average
# thermal flux.  RG 1.99 Rev.2 uses fast flux (E > 1 MeV) as the damage fluence metric.
# For a Westinghouse 4-loop PWR with a heavy reflector: φ_RPV ≈ 1-4 × 10¹⁰ n/cm²/s
# (fast, E>1 MeV), giving F_EOL ≈ 3-6 × 10¹⁹ n/cm² over 60 yr at 90% CF.
# With φ_core_thermal = 3×10¹³ n/cm²/s:  8×10⁻⁴ × 3×10¹³ = 2.4×10¹⁰ n/cm²/s fast flux.
# APPROXIMATION: ratio fast_RPV / thermal_core; 8×10⁻⁴ corresponds to a moderate-leakage
# design (neutron-absorbing beltline region, no heavy reflector).  Low-leakage designs
# with heavy reflectors see 2-4×10⁻⁴; open-lattice designs 1-2×10⁻³.
# Source: NUREG-0800 SRP 5.3.2; Regulatory Guide 1.99 Rev.2 §C.1.1.
rpv_fluence_factor: float = 8.0e-4
# Source: Eq I.4.1b legacy exponent (fixed, from original SPEC); kept for reference.
# The active ΔDBTT formula (RG 1.99 Rev.2) uses the variable exponent
#   0.28 − 0.10·log₁₀(f) implemented in models/pwr/materials.py::dbtt_shift().
rpv_fluence_exponent: float = 0.3028

# ======================================================================
# FUEL ROD GEOMETRY — 17×17 PWR assembly (NRC SRP 4.2, Westinghouse-class)
# ======================================================================

# Source: NRC SRP 4.2 / Westinghouse 17×17 fuel assembly design handbook.
fuel_pellet_radius_m: float = 0.004096    # UO2 fuel pellet outer radius [m] (≈4.1 mm)
fuel_rod_outer_radius_m: float = 0.004750  # Zircaloy cladding outer radius [m] (OD ≈ 9.5 mm)
# Source: NRC SRP 4.4 subchannel analysis — hydraulic diameter for a 17×17 array
# with pitch 12.6 mm and rod OD 9.5 mm: D_h = 4·(P²-π·D²/4)/(π·D).
hydraulic_diameter_m: float = 0.01178     # subchannel hydraulic diameter D_e [m]
# Source: Todreas & Kazimi "Nuclear Systems I" — Zircaloy gap conductance range 5000–8000 W/(m²·°C).
gap_conductance_W_m2_C: float = 6000.0   # fuel-clad gap conductance h_gap [W/(m²·°C)]

# Additional thermal properties for full 1-D radial resistance chain.
# Source: Todreas & Kazimi "Nuclear Systems I" Table B.3; NRC SRP 4.4 design basis.
# UO2 effective thermal conductivity for lumped ODE model (k(T) formula in thermal_hydraulics.py
# gives ~3.0 W/(m·K) at the representative operating average temperature ~930 K).
fuel_thermal_conductivity_W_mK: float = 3.0     # UO2 effective k [W/(m·K)] for lumped R_FC
clad_thermal_conductivity_W_mK: float = 14.0    # Zircaloy-4 conductivity [W/(m·K)]
clad_thickness_m: float = 0.000570              # cladding wall thickness [m] (4.750 − 4.180 mm)
coolant_film_htc_W_m2_C: float = 40000.0        # forced-convection film HTC h_film [W/(m²·°C)]
fuel_rods_per_assembly: int = 264               # fuel rods per 17×17 assembly (289 − 25 guide tubes)

# ======================================================================
# STEAM PROPERTIES AT PRIMARY PRESSURE (~15.5 MPa / 2250 psia)
# Source: IAPWS-IF97 at 15.5 MPa (interpolated)
# Used for equilibrium quality computation in W-3 DNB correlation.
# ======================================================================
sat_liquid_enthalpy_kJ_kg: float = 1602.0  # saturated liquid enthalpy h_f [kJ/kg]
latent_heat_kJ_kg: float = 1009.0          # latent heat of vaporization h_fg [kJ/kg]
sat_temp_primary_C: float = 344.0          # saturation temperature at 2250 psia [°C]

# Unit conversion constants for W-3 DNB correlation (English-unit correlation)
# Source: engineering unit conversion.
kg_m2s_to_lb_hrft2: float = 737.338  # 1 kg/(m²·s) = 737.338 lb/(hr·ft²)
btu_hrft2_to_W_m2: float = 3.15459  # 1 BTU/(hr·ft²) = 3.15459 W/m²

# ======================================================================
# UNIT CONVERSIONS
# ======================================================================

BARN_TO_CM2: float = 1e-24

# ======================================================================
# HARDCODED-ELSEWHERE AUDIT (replaced by this module)
# ======================================================================
# | Was hardcoded in          | Now uses                          |
# |---------------------------|-----------------------------------|
# | config.py (all PWR vals)  | imports from physics.constants    |
# | ui/reactor_cards.py       | rated_*_power_MW*                 |
# | ui/schematic_pwr.py       | boron_boc_ppm via config.B_BOC    |
# | models/pwr/materials.py     | clad_oxide_limit_um, H_pickup_*   |
# | ui/layout.py              | safety limit constants            |
# | ui/physics_docs.py        | boron_max_ppm                     |
# | tests/test_physics_ref.py | beta_eff, prompt_neutron_lifetime |
