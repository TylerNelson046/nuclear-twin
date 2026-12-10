# config.py — Single source of truth for ALL physical constants and global parameters.
# Every model file imports from here. Hardcoding any constant outside this file is forbidden.
#
# PWR design baseline, safety limits, and physics constants live in physics/constants.py
# and are re-exported here with backward-compatible names. Solver layout
# constants remain defined in this file.
#
# Conventions (see CLAUDE.md / SPEC.md):
#   - Reactivity rho: dimensionless dk/k internally; multiply by 1e5 for pcm DISPLAY only.
#   - Temperatures: degrees C for the thermal model; K for efficiency; keV for plasma.
#   - Time: seconds internally.
#   - Flux: n/cm^2/s.  Number densities: atoms/cm^3.
#
# Equation references (e.g. "Eq I.1.1a") point to SPEC.md.

import numpy as np

from physics import constants as PC

# ======================================================================
# Neutron kinetics — Keepin 6-group U-235 parametrization (Assumption A4)
# Eqs I.1.1a-b
# ======================================================================
BETA_GROUPS = np.array(
    [0.000215, 0.001424, 0.001274, 0.002568, 0.000748, 0.000273]
)  # delayed neutron fractions beta_i [dimensionless]
LAMBDA_GROUPS = np.array(
    [0.0124, 0.0305, 0.111, 0.301, 1.14, 3.01]
)  # delayed precursor decay constants lambda_i [s^-1]
BETA_TOTAL = 0.006502   # sum of beta_i [dimensionless]; PC.beta_eff ≈ 0.0065 rounded
LAMBDA_PROMPT = PC.prompt_neutron_lifetime_s  # prompt neutron generation time Lambda [s]

# ======================================================================
# Reactivity feedback coefficients
# Eq I.1.2 (Doppler), I.1.3 (moderator), I.1.7 (boron)
# Stored as dk/k per unit; "-2.5 pcm/degC" == -2.5e-5 dk/k per degC.
# ======================================================================
ALPHA_DOPPLER = PC.alpha_D_pcm_per_C * 1e-5   # fuel Doppler coefficient alpha_D [dk/k per degC]
ALPHA_MOD = PC.alpha_mod_pcm_per_C * 1e-5     # moderator temperature coefficient [dk/k per degC]
ALPHA_VOID = PC.alpha_void_pcm_per_percent * 1e-5  # void coefficient [dk/k per % void] (unused in single-phase PWR)
T_FUEL_REF = PC.fuel_temp_ref_C               # Doppler reference fuel temperature [degC]
T_MOD_REF = PC.moderator_temp_ref_C           # moderator reference (coolant) temperature [degC]

# Boron worth. SPEC Eq I.1.7 writes rho_boron = -MTC_B*(B-B_ref) with MTC_B ~ -10 pcm/ppm,
# which double-negates to a (physically wrong) POSITIVE worth. Boron is a neutron poison,
# so the worth dRho/dB must be NEGATIVE. We store the magnitude and apply the correct sign
# in models/pwr/kinetics.py: rho_boron = -BORON_WORTH_MAG*(B-B_ref)  => dRho/dB = -10 pcm/ppm.
BORON_WORTH_MAG = PC.boron_worth_pcm_per_ppm * 1e-5  # |dRho/dB| [dk/k per ppm]
B_REF = PC.boron_boc_ppm                             # boron reference concentration [ppm]
BORON_MAX_PPM = PC.boron_max_ppm                     # soluble boron upper bound [ppm]

# ======================================================================
# Fission source — sets the absolute scale of the Xe/Sm Bateman chains.
# SPEC does not pin Sigma_f or the rated flux numerically (generic point model,
# Assumptions A1/A3). We use standard large-PWR values; the Xe/Sm reactivity
# coefficients below are calibrated to these so equilibrium reactivities match
# the Phase-1 validation targets.
# ======================================================================
RATED_FLUX = PC.rated_flux_n_cm2_s   # core-average thermal flux at rated power [n/cm^2/s]
SIGMA_F = PC.sigma_f_cm_inv          # macroscopic fission cross-section Sigma_f [cm^-1]

# ======================================================================
# Xenon-135 / Iodine-135 — Eqs I.1.5a-c, I.2.2
# ======================================================================
GAMMA_I = PC.I135_yield                        # I-135 fission yield [dimensionless]
GAMMA_XE = PC.Xe135_yield_direct               # Xe-135 direct fission yield [dimensionless]
LAMBDA_I = PC.I135_decay_constant_per_s        # I-135 decay constant [s^-1]
LAMBDA_XE = PC.Xe135_decay_constant_per_s      # Xe-135 decay constant [s^-1]
SIGMA_XE = PC.Xe135_absorption_xs_barn * PC.BARN_TO_CM2  # Xe-135 absorption [cm^2]

# ======================================================================
# Promethium-149 / Samarium-149 — Eqs I.1.6a-c, I.2.3
# Sm-149 is STABLE: no decay term, ever (Assumption A14).
# ======================================================================
GAMMA_PM = PC.Pm149_yield                              # Pm-149 fission yield [dimensionless]
LAMBDA_PM = PC.Pm149_decay_constant_per_s              # Pm-149 decay constant [s^-1]
SIGMA_SM = PC.Sm149_absorption_xs_barn * PC.BARN_TO_CM2  # Sm-149 absorption [cm^2]

# ----------------------------------------------------------------------
# Poison reactivity coefficients K_XE, K_SM  (Eqs I.1.5c, I.1.6c:
# rho_Xe = -K_XE*Xe ; rho_Sm = -K_SM*Sm).
#
# CALIBRATION NOTE (flagged per CLAUDE.md sec.11): SPEC's nominal
# K_Xe ~ 3.0e-24 and K_Sm ~ 2.0e-25 ("pcm·cm^3") are NOT dimensionally
# consistent with realistic number densities (~1e15-1e16 cm^-3) — they
# under-predict by ~1e6. The physically grounded worth is K = sigma_a/(nu*Sigma_f)
# ~ 1e-17 cm^3 for Xe. We therefore CALIBRATE K so the analytic equilibrium
# reactivities (Eqs I.2.2 / I.2.3) hit the Phase-1 targets exactly:
#   rho_Xe_eq = -2500 pcm,  rho_Sm_eq = -700 pcm  (at rated flux; R2.2 — matches
#   physics/constants.samarium_eq_poison_pcm / samarium_eq_poison_pcm_sim).
# The Bateman *dynamics* (peak timing, burnout) are set by the spec decay
# constants/cross-sections and are unaffected by this scale calibration.
# ----------------------------------------------------------------------
RHO_XE_EQ_TARGET = PC.xenon_eq_poison_pcm * 1e-5       # Phase-1 target equilibrium Xe [dk/k]
RHO_SM_EQ_TARGET = PC.samarium_eq_poison_pcm_sim * 1e-5  # equilibrium Sm target [dk/k]
XENON_PEAK_POISON_PCM = PC.xenon_peak_poison_pcm
SAMARIUM_EQ_POISON_PCM = PC.samarium_eq_poison_pcm

# Equilibrium densities at rated flux (Eqs I.2.2 / I.2.3) used for calibration:
_XE_EQ_RATED = (GAMMA_I + GAMMA_XE) * SIGMA_F * RATED_FLUX / (LAMBDA_XE + SIGMA_XE * RATED_FLUX)
_SM_EQ_RATED = GAMMA_PM * SIGMA_F / SIGMA_SM
K_XE = -RHO_XE_EQ_TARGET / _XE_EQ_RATED   # ~1.245e-17 [dk/k per (atom/cm^3)]
K_SM = -RHO_SM_EQ_TARGET / _SM_EQ_RATED   # ~2.216e-25 [dk/k per (atom/cm^3)]

# ======================================================================
# PWR thermal-hydraulics — Eqs I.1.4a-b
# ======================================================================
P_RATED_TH = PC.rated_thermal_power_MWth * 1e6    # rated core thermal power P_0 [W]
P_RATED_ELEC = PC.rated_electrical_power_MWe * 1e6  # rated electrical power [W]
CP_FUEL = 330.0       # UO2 specific heat Cp_f [J/(kg·degC)]
CP_COOLANT = 5500.0   # coolant specific heat Cp_c [J/(kg·degC)] (hot pressurized water)
T_INLET = PC.core_inlet_temp_C                    # coolant inlet temperature T_in [degC]
T_OUTLET_DESIGN = PC.core_outlet_temp_C            # design outlet temperature [degC]
MDOT_RATED = PC.rated_coolant_flow_kg_s           # rated coolant mass flow mdot [kg/s]
PRIMARY_PRESSURE_PSIA = PC.primary_pressure_psia
FUEL_ASSEMBLIES = PC.fuel_assemblies
ACTIVE_FUEL_HEIGHT_M = PC.active_fuel_height_m
EQUIVALENT_CORE_DIAMETER_M = PC.equivalent_core_diameter_m

# Lumped node masses — NOT pinned by SPEC (single-node A1 simplification).
# Sized to give realistic thermal time constants for a generic 3400 MWth PWR:
#   tau_fuel    = M_FUEL*CP_FUEL*R_FC        ~ 3.5 s  (fast Doppler)
#   tau_coolant = M_COOLANT/MDOT_RATED       ~ 5.4 s
M_FUEL = 9.0e4        # in-core fuel (UO2) mass m_f [kg] (~90 t)
M_COOLANT = 1.0e5     # in-vessel coolant mass m_c [kg] (~100 t)

# Additional thermal constants for the physics-based fuel rod resistance chain.
K_FUEL = PC.fuel_thermal_conductivity_W_mK    # UO2 effective k [W/(m·K)] for lumped model
K_CLAD = PC.clad_thermal_conductivity_W_mK    # Zircaloy-4 conductivity [W/(m·K)]
CLAD_THICKNESS_M = PC.clad_thickness_m        # cladding wall thickness [m]
H_FILM = PC.coolant_film_htc_W_m2_C           # coolant film heat transfer coefficient [W/(m²·°C)]
R_CLAD_IN: float = PC.fuel_rod_outer_radius_m - PC.clad_thickness_m  # inner cladding radius [m]

# Physics-based lumped fuel→coolant thermal resistance R_FC [°C/W]. Eq I.1.4a
# 1-D cylindrical resistance chain: vol_avg → surface → gap → clad → film → coolant.
# At rated power: T_fuel_vol_avg ≈ T_outlet + P·R_FC ≈ 729–732 °C (vs. old 600 °C),
# giving Doppler defect ≈ −900 to −950 pcm at HFP (physically realistic for large PWR).
#
#   R_internal = 1/(8π k_fuel L)           — pellet vol-avg to surface
#   R_gap      = 1/(2π r_pellet h_gap L)   — gap conductance
#   R_clad     = ln(r_out/r_in)/(2π k_clad L) — cladding conduction
#   R_film     = 1/(2π r_out h_film L)    — film resistance to bulk coolant
#   L = N_fuel_pins × H_active [m] (total active fuel length in the core)
_L_FUEL_M: float = float(PC.fuel_assemblies * PC.fuel_rods_per_assembly) * PC.active_fuel_height_m
R_FC: float = (
    1.0 / (8.0 * float(np.pi) * K_FUEL * _L_FUEL_M)
    + 1.0 / (2.0 * float(np.pi) * PC.fuel_pellet_radius_m * PC.gap_conductance_W_m2_C * _L_FUEL_M)
    + float(np.log(PC.fuel_rod_outer_radius_m / R_CLAD_IN)) / (2.0 * float(np.pi) * K_CLAD * _L_FUEL_M)
    + 1.0 / (2.0 * float(np.pi) * PC.fuel_rod_outer_radius_m * H_FILM * _L_FUEL_M)
)

# ======================================================================
# Burnup / efficiency / refueling (Phases 2-3; listed for single-source use)
# ======================================================================
B_BOC = PC.boron_boc_ppm                        # beginning-of-cycle boron, equilibrium cycles [ppm]
# First-core (Cycle 1) boron letdown parameters — Eq I.2.4 extended for all-fresh loading.
B_BOC_FIRST_CORE = PC.boron_boc_first_core_ppm  # Cycle 1 BOC critical boron [ppm]
ENRICH_FIRST_CORE = PC.first_core_enrichment     # Cycle 1 U-235 enrichment [mass fraction]
BA_WORTH_FIRST_CORE_PCM = PC.ba_worth_first_core_pcm  # Cycle 1 burnable-absorber worth [pcm]
BA_LETDOWN_EXP_FIRST_CORE = PC.ba_letdown_exponent    # Cycle 1 letdown shape exponent [−]
EQUIL_CYCLE_ONSET = PC.equil_cycle_onset         # first cycle with equilibrium B_BOC
BU_EOC = PC.peak_burnup_limit_MWd_tU            # assembly discharge burnup limit [MWd/tU]
BU_CYCLE_TARGET = PC.cycle_burnup_target_MWd_tU  # per-cycle burnup target [MWd/tU]
CYCLE_DAYS = 540      # fuel cycle length [days]
OUTAGE_DAYS = 30      # refueling outage length [days]
RAMP_RATE = 2.78e-6   # post-refueling power ascension rate [fraction/s] (1%/hr)
M_U_TONNES = 80.0     # heavy-metal loading [tU] (burnup, Eq I.2.1a)

# 3-batch reload bookkeeping — Eq I.3.3a (corrected)
# BATCH_RELOAD_FRACTION: fraction of core replaced at each outage (1/3 for 3-batch).
# BATCH_MIXING_FACTOR:   new BOC core-average = BATCH_MIXING_FACTOR × EOC core-average.
#   Derivation: at equilibrium, 3 batches present with burnups [0, Δ, 2Δ]; the
#   discharged batch (at 3Δ) leaves, the remaining two average to 1.5Δ, so
#   new BOC core-avg = (1/3)×0 + (2/3)×1.5Δ = Δ = (1/2)×2Δ = (1/2)×BU_EOC_core_avg.
#   The spec's (2/3) factor is wrong: it multiplies by the FULL core-average EOC
#   (2Δ) instead of the average of the RETAINED fuel (1.5Δ), giving 2× too high.
BATCH_RELOAD_FRACTION: float = 1.0 / 3.0      # fraction of fuel replaced per outage [−]
BATCH_MIXING_FACTOR:   float = 0.5            # BU_new = BATCH_MIXING_FACTOR × BU_EOC [−]

# Specific power: derived, but kept here so all burnup self-consistency checks
# can reference a single value.  Self-consistency: ΔBU ≈ SPECIFIC_POWER × CYCLE_DAYS.
# With M_U=80 tU: 42.5 MW/tU × 540 d = 22 950 MWd/tU = BU_EOC_CALIBRATED ✓
SPECIFIC_POWER_MW_PER_TU: float = float(P_RATED_TH) / 1e6 / M_U_TONNES  # [MW/tU]

# Estimated discharged-batch burnup at equilibrium (3-batch point model).
# Each of the 3 batches gains BU_EOC_CALIBRATED per cycle, so the batch leaving
# after 3 cycles has accumulated ≈ 3 × BU_EOC_CALIBRATED ≈ 68.9 GWd/tU.
# This exceeds realistic assembly limits (~50-55 GWd/tU) because M_U=80 tU
# gives a specific power (42.5 MW/tU) somewhat above the typical 33-38 MW/tU
# for a ~100 tU core.  Flagged as APPROXIMATION per CLAUDE.md §11.
# The core-average EOC burnup (= what INV-6 tests) converges to 2×BU_EOC_CALIBRATED
# ≈ 45.9 GWd/tU, which is within the physical target range.
BATCH_DISCHARGE_BU_EQUIL_MWDTU: float = 3.0 * float(P_RATED_TH) / 1e6 * CYCLE_DAYS / M_U_TONNES

ETA_TURBINE = 0.88    # turbine efficiency [dimensionless]   (Eq I.2.5a)
ETA_GENERATOR = 0.985 # generator efficiency [dimensionless]
ETA_SG_INIT = 0.82    # initial lumped steam-generator efficiency eta_SG(0)
K_SG_DECAY = 5e-4     # eta_SG decay rate k_SG [per year] (Eq I.4.2a)
T_HOT = 550.0         # hot-leg temperature for Carnot [K]
T_COLD = 305.0        # cold-leg temperature for Carnot [K]

# ======================================================================
# Short-scale state-vector layout (PWR, length 13) — fixed order.
#   [n, C1, C2, C3, C4, C5, C6, T_fuel, T_cool, I, Xe, Pm, Sm]
# ======================================================================
PWR_STATE_LEN = 13
IDX_N = 0
IDX_C = slice(1, 7)   # C1..C6
IDX_TFUEL = 7
IDX_TCOOL = 8
IDX_I = 9
IDX_XE = 10
IDX_PM = 11
IDX_SM = 12

# ODE solver settings — non-negotiable (Assumption A2).
ODE_METHOD = "Radau"
ODE_RTOL = 1e-6
ODE_ATOL = 1e-9


# ======================================================================
# Burnup + nuclide tracking constants — Eqs I.2.1a-c  (Phase 2+)
# ======================================================================
E_FISSION_J = 3.204e-11      # energy per fission [J]  (200 MeV)
E_MWD_TO_J = 8.64e10         # 1 MWd = 8.64e10 J  (unit conversion)
N_AVOGADRO = 6.022e23        # Avogadro's number [atoms/mol]
A_U235 = 235.0               # U-235 molar mass [g/mol]
A_U238 = 238.0               # U-238 molar mass [g/mol]
ENRICH_INIT = 0.04           # initial U-235 enrichment [mass fraction]  (~4% typical PWR)

SIGMA_F_U235 = 500e-24       # U-235 fission cross-section [cm²]  (thermal, Eq I.2.1b)
SIGMA_C_U238 = 2.7e-24       # U-238 radiative capture cross-section [cm²]  (thermal, Eq I.2.1c)
SIGMA_F_PU239 = 750e-24      # Pu-239 fission cross-section [cm²]  (thermal, Eq I.2.1c)
LAMBDA_PU239 = 9.11e-13      # Pu-239 decay constant [s⁻¹]  (t½ = 24 110 yr)

# Core volume — derived from rated power, Sigma_f, rated flux, and fission energy (Assumption A3).
# Used only for nuclide number-density initialisation; not a separate tunable parameter.
V_CORE_CM3 = P_RATED_TH / (SIGMA_F * RATED_FLUX * E_FISSION_J)  # [cm³]

# Initial number densities at BOC (first cycle, fresh 4% enriched UO₂ fuel).
# Derived: N = (mass_fraction × M_U × N_A) / (molar_mass × V_core)
N_U235_0 = (ENRICH_INIT * M_U_TONNES * 1e6 / A_U235) * N_AVOGADRO / V_CORE_CM3  # [atoms/cm³]
N_U238_0 = ((1.0 - ENRICH_INIT) * M_U_TONNES * 1e6 / A_U238) * N_AVOGADRO / V_CORE_CM3
N_PU239_0 = 0.0              # fresh fuel has no Pu-239 [atoms/cm³]

# CALIBRATION NOTE (per CLAUDE.md §11): SPEC's BU_EOC = 45 000 MWd/tU is the assembly
# discharge burnup after three 18-month cycles.  The per-cycle burnup with M_U = 80 tU
# and P_rated = 3400 MW over 540 days is P_rated × CYCLE_DAYS / M_U ≈ 22 950 MWd/tU.
# BU_EOC_CALIBRATED is used for the boron letdown formula (Eq I.2.4) and EOC detection so
# the Phase-2 validation target (B → 0 at day 540) is met.
# BU_EOC (= 45 000) is kept for reference as the spec's nominal three-cycle discharge burnup.
BU_EOC_CALIBRATED = float(P_RATED_TH) / 1e6 * CYCLE_DAYS / M_U_TONNES  # [MWd/tU per cycle]

# eta_SG decay rate in per-second units (for the long-scale ODE, Eq I.4.2a Phase 3)
K_SG_DECAY_PER_S = K_SG_DECAY / (365.25 * 86400.0)   # [s⁻¹] derived from K_SG_DECAY [yr⁻¹]

# Non-linear η_SG fast-fouling model (opt-in via enable_sg_fouling in run_pwr_long)
# k_eff(t_sg) = K_SG_DECAY + K_SG_FOULING × exp(−t_sg_yr / K_SG_FOULING_TAU_YR)
# With K_SG_FOULING=0.025/yr and tau=2yr, the integral from 0→20yr ≈ 0.06, so
# η_SG(20yr) ≈ 0.82 × exp(−0.06) = 0.772 which is below ETA_SG_REPLACE_FRAC × ETA_SG_INIT
# = 0.779, ensuring SG replacement is a measurable upward step.  Eq I.4.2a extension.
K_SG_FOULING: float = 0.025          # fast initial fouling rate [yr⁻¹]
K_SG_FOULING_TAU_YR: float = 2.0     # fouling e-folding time [yr]
K_SG_FOULING_PER_S: float = K_SG_FOULING / (365.25 * 86400.0)  # [s⁻¹]

# SG full-replacement event schedule — config-driven (SPEC §I.4.2 note)
# η_SG resets to ETA_SG_REPLACE_FRAC × ETA_SG_INIT = 0.779 after replacement.
# Requires enable_sg_fouling=True so the pre-replacement value is below 0.779.
SG_REPLACEMENT_YEARS_DEFAULT: list = [20.0]  # plant ages at which SG is replaced [yr]
ETA_SG_REPLACE_FRAC: float = 0.95           # SPEC §I.4.2: reset to 0.95 × ETA_SG_INIT

# ======================================================================
# Load-following PI controller gains — Eq LF.1 (Phase 4)
# rho_ext(t) = K_P * [P_set - P(t)] + K_I * integral([P_set - P] dt)
# K_P [dk/k per unit power-fraction error]
# K_I [dk/k per (power-fraction · s)]
# Tuned so a 20% power step ramps at roughly 1 %/hr (RAMP_RATE).
# ======================================================================
K_P_LOAD_FOLLOW = 1.0e-2   # proportional gain
K_I_LOAD_FOLLOW = 1.0e-5   # integral gain

# ======================================================================
# Load-following daily manoeuvre — reference "12-3-6-3" cycle
# Source: European Utility Requirements (EUR) / IAEA reference load cycle
# for PWR grid manoeuvring (12 h high, 3 h ramp down, 6 h low, 3 h ramp up).
# Anchored to a real 24 h clock (hours from midnight):
#     08:00-20:00  daytime peak            (12 h)
#     20:00-23:00  evening ramp down       (3 h)
#     23:00-05:00  night-time low          (6 h, wraps midnight)
#     05:00-08:00  morning ramp up         (3 h)
# The night-low window straddles midnight, so the displayed day is the settled
# periodic response (see LF_SETTLE_DAYS) rather than a single run from steady state.
# These govern the day-cycle detail simulation (Eq LF.1 PI controller) and the
# lifetime weekly-average power used to age the plant under load following.
# ======================================================================
LF_DAY_HOURS: float = 24.0                 # one clock day [h]
LF_CLOCK_RAMP_UP_START_H: float = 5.0      # 05:00 — start morning ramp up
LF_CLOCK_PEAK_START_H: float = 8.0         # 08:00 — reach daytime peak
LF_CLOCK_RAMP_DOWN_START_H: float = 20.0   # 20:00 — start evening ramp down
LF_CLOCK_LOW_START_H: float = 23.0         # 23:00 — reach night-time low
# Implied durations: peak 12 h, ramp-down 3 h, night low 6 h, ramp-up 3 h (12-3-6-3),
# so the daily energy-average power is (5·peak + 3·low)/8.
LF_SETTLE_DAYS: int = 4                     # integrate this many periodic days; display the last

LF_P_LOW_DEFAULT_PCT: int = 50             # default night-time low power [% rated]
LF_P_LOW_MIN_PCT: int = 20                 # deepest routine load-follow reduction [% rated]
LF_P_LOW_MAX_PCT: int = 90                 # shallowest reduction offered [% rated]

# Weekly manoeuvre schedule — fraction of days the unit follows the grid; on the
# remaining days it returns to flat baseload at the commanded (peak) power.
LF_SCHEDULE_WEEKDAY: str = "weekday"       # 5 manoeuvre days / week
LF_SCHEDULE_EVERYDAY: str = "everyday"     # 7 manoeuvre days / week
LF_MANOEUVRE_DAYS_PER_WEEK: dict[str, int] = {
    LF_SCHEDULE_WEEKDAY: 5,
    LF_SCHEDULE_EVERYDAY: 7,
}

LF_DAY_CYCLE_PTS: int = 1441               # 24 h at 1-minute output resolution

# ======================================================================
# Long-scale ODE state-vector layout (Phase 2+) — fixed order, length 5
#   [BU, N_U235, N_Pu239, eta_SG, fluence_RPV]
#    0   1       2        3       4
# Phase 2 used length 4; Phase 3 added fluence_RPV as element 4.
# With enable_materials=False, dy[4]=0 so fluence stays at 0 (backward-compatible).
# ======================================================================
LONG_STATE_LEN = 5
LONG_IDX_BU = 0        # burnup since last refueling reset [MWd/tU]
LONG_IDX_N_U235 = 1    # U-235 number density [atoms/cm³]
LONG_IDX_N_PU239 = 2   # Pu-239 number density [atoms/cm³]
LONG_IDX_ETA_SG = 3    # steam-generator efficiency η_SG [dimensionless]
LONG_IDX_FLUENCE = 4   # cumulative RPV beltline neutron fluence [n/cm²]


# ======================================================================
# Material Degradation Constants — Phase 3 (YEARLY timescale)
# Eqs I.4.1a-b (RPV embrittlement), I.4.2b (SG refueling update),
#     I.4.3a-b (cladding oxidation), I.4.4 (concrete shield aging)
# ======================================================================

# RPV radiation embrittlement — Reg. Guide 1.99 Rev. 2 (Eqs I.4.1a-b)
PHI_RPV_FACTOR = PC.rpv_fluence_factor     # fast-flux fraction at RPV beltline (Eq I.4.1a)
CF_RPV = PC.rpv_embrittlement_CF          # RG 1.99 Rev.2 chemistry factor CF [°C] (Eq I.4.1b)
FLUENCE_EXP = PC.rpv_fluence_exponent     # legacy fixed exponent (Eq I.4.1b SPEC form); see dbtt_shift()
EMBRITTLEMENT_COEFFICIENT = PC.embrittlement_coefficient  # design placeholder (0 = use CF_RPV)
# RPV beltline weld composition for RG 1.99 Rev.2 CF look-up (Table 1)
RPV_CU_WT_PCT = PC.rpv_cu_wt_pct          # Cu content [wt%] — low-Cu base metal (Eq I.4.1b)
RPV_NI_WT_PCT = PC.rpv_ni_wt_pct          # Ni content [wt%] — A508 Cl.2 representative

# Cladding oxidation — cubic rate law valid T < 650 K (Eqs I.4.3a-b, Zircaloy-4)
A_OX = PC.zircaloy_oxidation_A_ox         # oxidation rate constant [μm/day^(1/3)] (Eq I.4.3a)
CLAD_OXIDATION_RATE_CONSTANT = PC.clad_oxidation_rate_constant  # design placeholder (0 = use A_OX)
F_H = PC.hydrogen_pickup_f_H              # hydrogen pickup coefficient [wppm/μm] (Eq I.4.3b)
DELTA_OX_LIMIT = PC.clad_oxide_limit_um   # cladding failure criterion — oxide [μm]
H_PICKUP_LIMIT = PC.H_pickup_limit_wppm   # cladding failure criterion — H pickup [wppm]

# Fuel rod geometry (re-exported for thermal-hydraulics module)
FUEL_PELLET_RADIUS_M = PC.fuel_pellet_radius_m          # UO2 pellet outer radius [m]
FUEL_ROD_OUTER_RADIUS_M = PC.fuel_rod_outer_radius_m    # cladding outer radius [m]
HYDRAULIC_DIAMETER_M = PC.hydraulic_diameter_m          # subchannel hydraulic diameter [m]
GAP_CONDUCTANCE_W_M2_C = PC.gap_conductance_W_m2_C     # fuel-clad gap conductance [W/(m²·°C)]

# Derived subchannel flow geometry — 17×17 PWR (264 fuel rods = 289 positions − 25 guide tubes)
# APPROXIMATION: uniform interior-subchannel formula; actual flow area ~1% higher due to edge
# and corner subchannels. Per CLAUDE.md §5.1 — geometry not in SPEC (point model, A1).
N_RODS_PER_ASSEMBLY: int = 264
N_FUEL_RODS: int = FUEL_ASSEMBLIES * N_RODS_PER_ASSEMBLY
_D_ROD_M: float = 2.0 * PC.fuel_rod_outer_radius_m
# A_sub = D_h × π × D_rod / 4  (interior subchannel: D_h = 4·A_sub / (π·D_rod))
A_SUBCHANNEL_M2: float = PC.hydraulic_diameter_m * 3.14159265 * _D_ROD_M / 4.0
A_TOTAL_FLOW_M2: float = float(N_FUEL_RODS) * A_SUBCHANNEL_M2  # total core flow area [m²]
G_RATED_KG_M2S: float = PC.rated_coolant_flow_kg_s / A_TOTAL_FLOW_M2  # ~3884 kg/(m²·s)

# Average rod linear heat rate at rated power [kW/m] (shared reference for DNBR callers)
Q_LINEAR_RATED_KW_M: float = PC.rated_thermal_power_MWth * 1e3 / (float(N_FUEL_RODS) * PC.active_fuel_height_m)

# Hot-channel total peaking factor for minimum DNBR (axial × radial/local combined).
# APPROXIMATION: representative 17×17 PWR design value; actual F_q is plant- and cycle-specific.
# Converts average-rod surface flux to limiting-rod flux in the DNBR denominator,
# so dnbr() returns the minimum (most conservative) DNBR rather than the average-rod DNBR.
F_Q_HOT_CHANNEL: float = 2.5

# Steam properties at primary pressure (for W-3 quality computation)
SAT_LIQUID_ENTHALPY_KJ_KG = PC.sat_liquid_enthalpy_kJ_kg  # h_f at 2250 psia [kJ/kg]
LATENT_HEAT_KJ_KG = PC.latent_heat_kJ_kg                  # h_fg at 2250 psia [kJ/kg]
SAT_TEMP_PRIMARY_C = PC.sat_temp_primary_C                 # T_sat at 2250 psia [°C]

# W-3 English unit conversion factors
KG_M2S_TO_LB_HRFT2 = PC.kg_m2s_to_lb_hrft2  # 1 kg/(m²·s) = 737.338 lb/(hr·ft²)
BTU_HRFT2_TO_W_M2 = PC.btu_hrft2_to_W_m2    # 1 BTU/(hr·ft²) = 3.15459 W/m²

# Safety limits (re-exported from physics.constants for UI / limit checks)
DNBR_LIMIT = PC.DNBR_limit
FUEL_CENTERLINE_TEMP_LIMIT_C = PC.fuel_centerline_temp_limit_C
FUEL_MELT_TEMP_C = PC.fuel_melt_temp_C
PORV_SETPOINT_PSIA = PC.PORV_setpoint_psia
REACTOR_TRIP_SETPOINT_PSIA = PC.reactor_trip_setpoint_psia
K_EFF_TRIP = PC.k_eff_trip
SHUTDOWN_MARGIN_MIN_PCM = PC.shutdown_margin_min_pcm  # SDM TRIP limit [pcm] (NRC SRP 4.1)

# ======================================================================
# Reactivity accounting — physics/reactivity.py (shutdown margin, rod worth, burnup)
# Source: NRC SRP 4.1 (rod worth / SDM), NRC SRP 9.2 (boron nonlinearity),
#         generic PWR design envelope values.
# These are approximation parameters — not derived from first-principles spec equations.
# ======================================================================

# Control rod worth (S-curve model, Eq I.1.1c external reactivity)
# APPROXIMATION: midrange of generic 4-loop PWR design envelope (8000–12000 pcm all-in).
ROD_WORTH_TOTAL_PCM = 10000.0       # total rod worth, all banks fully inserted [pcm]
# APPROXIMATION: midrange of single-rod worth range (300–800 pcm); NRC SRP 4.1 MRSS limit.
ROD_WORTH_SINGLE_MAX_PCM = 550.0    # most-reactive single rod worth (MRSS condition) [pcm]

# Shutdown margin thresholds (NRC SRP 4.1 / 10 CFR 50 Appendix A GDC-26)
SDM_WARNING_PCM = 1300.0            # SDM warning threshold [pcm]; TRIP at SHUTDOWN_MARGIN_MIN_PCM

# Burnup reactivity coefficient (linear approximation, Eq I.2.1)
# APPROXIMATION: -0.05 pcm/MWd/tU linearises the nonlinear reactivity loss from fuel depletion.
# Valid over a single 18-month cycle; underestimates at high burnup.
RHO_BURNUP_PCM_PER_MWDTU = -0.05   # burnup reactivity coefficient [pcm / MWd/tU]

# Cold zero-power reference temperature for temperature defect calculation (Eq LF.2)
T_COLD_ZERO_POWER_C = 20.0          # cold shutdown reference temperature [°C]

# Fuel excess reactivity calibration — shared with solvers/short_scale force_critical=False path so
# share one formula. Eq I.2.4: the BOC excess offsets equilibrium Xe+Sm+boron so the
# reactor is exactly critical at HFP, B=B_BOC=1200 ppm, rods withdrawn, burnup=0.
#   excess(BU) = RHO_EXCESS_BOC_PCM - RHO_EXCESS_SWING_PCM * (BU / BU_EOC)
# Boron worth is now referenced to 0 ppm (always negative), so at BOC the excess must
# absorb both the Xe+Sm poisons (3200 pcm) AND the boron worth at 1200 ppm (12000 pcm).
RHO_EXCESS_BOC_PCM: float = (abs(PC.xenon_eq_poison_pcm) + PC.samarium_eq_poison_pcm
                              + PC.boron_worth_pcm_per_ppm * PC.boron_boc_ppm)  # 15200 pcm
RHO_EXCESS_SWING_PCM: float = PC.boron_worth_pcm_per_ppm * PC.boron_boc_ppm          # 12000 pcm

# Concrete biological shield aging (Eq I.4.4)
# APPROXIMATION: k_rad not specified in SPEC.md; value from radiation-damage literature.
FC0_MPA = 35.0              # initial concrete compressive strength f'_c_0 [MPa]
K_RAD_CONCRETE = 2.4e-21   # radiation sensitivity constant [cm²/n]  (placeholder, Eq I.4.4)

# η_SG refueling tube-plugging update (Eq I.4.2b)
DELTA_F_PLUG_DEFAULT = 0.0  # default SG tube plugging fraction per outage [dimensionless]

# ======================================================================
# SCRAM and accident sequence constants — physics/transient.py
# APPROXIMATION: none of these are defined in SPEC.md.
# Sources: WCAP-16009 (rod insertion), ANS-5.1-2014 (decay heat), NRC SRP 15.4 (RIA).
# ======================================================================

# Control rod insertion time during SCRAM [s]
# APPROXIMATION: typical 4-loop PWR gravity-driven rod drop; SPEC does not specify.
SCRAM_ROD_INSERTION_TIME_S: float = 2.2

# ANS-5.1-2014 simplified 3-term decay heat correlation valid for t > 10 s post-trip.
# P_decay / P0 = sum_j( DECAY_HEAT_A[j] * t^(-DECAY_HEAT_ALPHA[j]) )
# APPROXIMATION: not in SPEC.md; sourced from ANS-5.1-2014.
DECAY_HEAT_A = np.array([0.0662, 0.0177, 0.0018])   # amplitude coefficients [dimensionless]
DECAY_HEAT_ALPHA = np.array([0.2, 0.4, 0.6])          # time-power exponents [dimensionless]
DECAY_HEAT_UNCERTAINTY_FACTOR: float = 0.20            # conservative +20% upper-bound band
DECAY_HEAT_T_MIN_S: float = 1.0
# Minimum time-since-trip [s] for the ANS-5.1 t^(-alpha) correlation.
# The power-law diverges at t→0; flooring at 1 s caps the initial fraction at ~8.6%.
# The correlation is formally valid for t ≥ 10 s; 1 s is conservative but continuous.

# RIA (control rod ejection) — default ejected rod worth uses ROD_WORTH_SINGLE_MAX_PCM.
# Kept as a separate named alias so transient module imports one symbol.
RIA_EJECTED_ROD_WORTH_PCM: float = ROD_WORTH_SINGLE_MAX_PCM  # max single rod [pcm] (NRC SRP 15.4)

# ======================================================================
# Timescale zoom — Phase 5 (PWR 60-year lifetime navigation)
# ======================================================================
PWR_LIFETIME_YEARS = 60       # full PWR plant simulation horizon [yr]
COMMISSIONING_YEAR = 2020     # reference commercial operation date [calendar yr]
CO2_DISPLACEMENT_MT_PER_TWH = 0.82  # coal displacement factor [Mt CO₂/TWh]
HOURS_PER_YEAR = 8760.0       # hours per calendar year [hr/yr]
SECONDS_PER_DAY = 86400.0
SECONDS_PER_YEAR = 365.25 * SECONDS_PER_DAY
CYCLE_TOTAL_DAYS = float(CYCLE_DAYS + OUTAGE_DAYS)  # one fuel cycle + outage [days]


# ======================================================================
# SCENARIOS — Transient event parameters for SCRAM, REA, LOFA, boron
# dilution, and SBO.  No scenario logic is implemented here; these
# constants are reserved for physics/transient.py (Phase N+1).
#
# Shape functions used in transient scenarios:
#   SCRAM / SBO rod insertion:
#     rho_ext(t) = -SCRAM_WORTH_PCM * smootherstep((t-t_trip)/SCRAM_DROP_TIME_S)
#     for t_trip <= t <= t_trip + SCRAM_DROP_TIME_S; full worth after that.
#   REA rod ejection:
#     rho_ext(t) = +REA_WORTH_PCM * smootherstep((t-t_event)/REA_EJECT_TIME_S)
#     for t_event <= t <= t_event + REA_EJECT_TIME_S; full worth after that.
#   LOFA flow coastdown:
#     flow_frac(t) = LOFA_NATCIRC_FRAC + (1-LOFA_NATCIRC_FRAC)*exp(-(t-t_event)/LOFA_FLOW_TAU_S)
#   Boron dilution:
#     boron(t) = max(BORON_DILUTION_FLOOR_PPM, B0 - BORON_DILUTION_RATE_PPM_PER_S*(t-t_event))
#
# Sources: WCAP-16009 (rod insertion), NRC SRP 15.4 (RIA/REA),
#          NUREG-0800 SRP 15.2 (LOFA), NRC SRP 15.6 (boron dilution).
# All values are representative / placeholder — user-tunable.
# ======================================================================

# SCRAM / SBO — complete control-rod insertion (gravity drop)
SCRAM_WORTH_PCM: float = 8000.0
# APPROXIMATION: 80 % of total rod worth, 1 stuck rod (MRSS); all rods available
# in SBO SCRAM. Range: 7000–9500 pcm depending on stuck-rod assumption (NRC SRP 4.1).
SCRAM_DROP_TIME_S: float = 2.2
# Rod insertion time [s] — same physical basis as SCRAM_ROD_INSERTION_TIME_S above.
# Kept as a separate SCENARIOS alias so scenario builders import one block.
SCRAM_TRIP_TIME_S: float = 0.0
# Time of the SCRAM trip signal relative to simulation t=0 [s].
# 0 s = trip fires at simulation start; the pre-event steady state is the flat
# region before t=0 (shown implicitly by the initial conditions, not simulated).

# REA — single rod ejection accident (Chapter 15.4 RIA)
REA_WORTH_PCM: float = ROD_WORTH_SINGLE_MAX_PCM
# Ejected rod worth = most-reactive single rod (MRSS, 550 pcm) [pcm].
# Doppler — not rho_ext — provides the turnaround at the power peak (NRC SRP 15.4.8).
REA_EJECT_TIME_S: float = 0.1
# Mechanical ejection duration [s]; ~100 ms is a conservative bounding value.
REA_EVENT_TIME_S: float = 10.0
# Time of the rod ejection relative to simulation t=0 [s].
REA_INIT_POWER_FRAC: float = 1.0
# Initial power fraction at the time of ejection [dimensionless]; 1.0 = full power.

# LOFA — loss of forced flow / pump trip (Chapter 15.2 events)
LOFA_FLOW_TAU_S: float = 10.0
# Primary pump rotor coast-down time constant tau [s] (Eq in scenario section).
# Typical 4-loop PWR range: 8–15 s (WCAP-7908).
LOFA_NATCIRC_FRAC: float = 0.05
# Natural-circulation fraction f_nc [dimensionless]; steady-state flow with no pumps.
# ~5 % for a 4-loop PWR; increases with driving ΔT (conservative floor here).
LOFA_EVENT_TIME_S: float = 5.0
# Time of the pump trip signal relative to simulation t=0 [s].

# Boron dilution (Chapter 15.6 uncontrolled boron dilution)
BORON_DILUTION_RATE_PPM_PER_S: float = 0.05
# Boron dilution rate [ppm/s] (~3 ppm/min); conservative RCP seal leakoff estimate.
# Actual charging-pump dilution can be 1–10 ppm/s; 0.05 is a slow, detectable event.
BORON_DILUTION_FLOOR_PPM: float = 0.0
# Minimum boron concentration [ppm]; 0 = fully demineralized water dilution.
BORON_EVENT_TIME_S: float = 10.0
# Time the dilution starts relative to simulation t=0 [s].

# SBO — station blackout (Chapter 15.8 loss of AC power; NRC NUREG-1032)
SBO_EVENT_TIME_S: float = 10.0
# Time of the blackout (loss of all AC) relative to simulation t=0 [s].
# SCRAM occurs simultaneously; rod insertion uses SCRAM_WORTH_PCM / SCRAM_DROP_TIME_S.
SBO_HEATSINK_DERATE_FRAC: float = 0.10
# Initial natural-circulation heat-sink fraction immediately after pump trip [dimensionless].
# 10 % = passive natural-circulation contribution at t = SBO_EVENT_TIME_S.
# When SBO_HEATUP_ENABLED=True this decays exponentially; when False it is held constant.
SBO_DURATION_S: float = 3600.0
# Duration of the SBO scenario to simulate [s] (1 hour default).

# SBO heatup model (Option B) — degrading secondary heat sink
# Toggle SBO_HEATUP_ENABLED=False to revert to the short-term fixed-heatsink model.
SBO_HEATUP_ENABLED: bool = True
# When True the SG secondary heat-sink decays exponentially from SBO_HEATSINK_DERATE_FRAC
# toward zero after the blackout, capturing steam-generator inventory boiloff and the
# subsequent core heatup. When False the heat-sink fraction is held at
# SBO_HEATSINK_DERATE_FRAC for the full simulation (reactivity-only short-term model).
SBO_SG_DRYOUT_TAU_S: float = 1800.0
# Time constant for secondary heat-sink degradation [s]. APPROXIMATION: not in SPEC.md.
# Models SG inventory depletion under natural-circulation decay-heat removal.
# 1800 s (~30 min) is representative of a large PWR SG at nat-circ conditions
# (source: NUREG/CR-6967 passive SBO analysis). Tunable via this constant only.

# Transient UI — default plot x-axis window [s]
# Safety scenarios integrate to 60–3600 s, but the decisive dynamics occur in
# the first ~30 s; charts default to this window with a full-duration toggle.
TRANSIENT_PLOT_WINDOW_S: float = 30.0


# ======================================================================
# Realism-improvement feature flags — each defaults to False so the
# baseline harness (test_burnup, test_physics_invariants) is unaffected.
# Set to True individually to compare against the vanilla run.
#
# 1. Forced-loss rate — Eq I.5.1 extension
#    Reduces effective operating power by FORCED_LOSS_RATE, capturing
#    unplanned outages and derates scattered across a real fleet year.
#    Target: lifetime CF ~90–92% vs. the ~94.7% from scheduled outages alone.
ENABLE_FORCED_LOSS: bool = False
FORCED_LOSS_RATE: float = 0.03          # 3% → effective pf ≈ 0.97 → lifetime CF ≈ 91.8%

# 2. EOC power coastdown — Eq I.2.4 extension
#    Tapers power linearly over the final fraction of each operating cycle as
#    critical boron approaches zero.  Prevents the unrealistic cliff from
#    100 % to 0 at EOC.
ENABLE_EOC_COASTDOWN: bool = False
EOC_COASTDOWN_START_FRAC: float = 0.92  # begin taper at 92 % of BU_EOC_CALIBRATED [−]
EOC_COASTDOWN_MIN_POWER: float = 0.90   # minimum power fraction at EOC [−]

# 3. Boron letdown nonlinearity — Eq I.2.4 extension
#    Adds (a) slight downward curvature via shape_exp > 1 for equilibrium
#    cycles, and (b) a small EOC residual so B does not reach exactly 0.
#    Physical basis: boron worth per ppm decreases at low boron due to
#    neutron-spectrum softening; a small residual reflects the need to keep
#    the moderator slightly poisoned for shutdown margin.
ENABLE_BORON_NONLINEAR: bool = False
BORON_LETDOWN_EQ_SHAPE_EXP: float = 1.05  # equilibrium-cycle letdown shape exponent [−]
B_EOC_RESIDUAL_PPM: float = 25.0           # EOC boron residual [ppm]


# ======================================================================
# Helion FRC — side-panel display limits (migrated from legacy helion/config.py)
# Phase 1 excision: ui/layout.py previously imported these from helion.config.
# Illustrative design-limit labels only — NOT FaithfulHelionSpec §5 engine anchors.
# Sources: SPEC.md Part II legacy / helion/config.py comments (Eq II.2.6 dpa;
# peak pulsed magnet ~20 T; 50/50 D–He³ Z_eff≈1.67; design burn T=100 keV).
# ======================================================================
HELION_T_BURN_KEV: float = 100.0      # design burn temperature label [keV]
HELION_B_MAX_T: float = 20.0          # peak magnet field β=1 limit label [T]
HELION_Z_EFF_0: float = 1.67          # initial Z_eff for 50/50 D–He³ [—]
DPA_COIL_LIMIT: float = 10.0          # first-wall / coil dpa mission limit [dpa]


# ======================================================================
# Helion FRC — FaithfulHelionSpec.md §5 reference constants
# All new Helion physics in physics/helion/ imports from this block only.
# Values transcribed exactly from §5 and [H-12]; no literals elsewhere.
# ======================================================================

# --- Physical (SI) — FaithfulHelionSpec.md §5 ---
HELION_MU_0 = 1.25663706e-6       # mu_0 [T·m/A]
HELION_K_B = 1.380649e-23         # k_B [J/K]
HELION_E = 1.602176634e-19        # e [C]
HELION_KEV_J = 1.602176634e-16    # keV_J [J per keV]
HELION_ALPHA = 1 / 137.035999     # alpha [fine-structure constant]
HELION_M_E = 9.1093837e-31        # m_e [kg]
HELION_M_D = 3.343583e-27         # m_D [kg]
HELION_M_T = 5.007357e-27         # m_T [kg]
HELION_M_HE3 = 5.008234e-27       # m_He3 [kg]
# §2b/§4 merge ion-heating mass: 50/50 D:He³ number-average m_i for kT_i,0 = f_merge·⅓·m_i·v_merge²
HELION_M_I_MERGE = 0.5 * (HELION_M_D + HELION_M_HE3)  # m_i [kg]

# --- Charges — FaithfulHelionSpec.md §5 ---
HELION_Z_D = 1
HELION_Z_T = 1
HELION_Z_HE3 = 2

# --- Unit conversion ---
HELION_MEV_J = 1.602176634e-13    # [J per MeV] = 1e6 * HELION_E = 1e3 * HELION_KEV_J

# --- Fusion energy per reaction (MeV); per FaithfulHelionSpec.md §3.8 ---
HELION_E_DHE3_MEV = 18.35         # E_DHe3: D + ³He → ⁴He + p  (aneutronic, all charged)
HELION_E_DDN_MEV = 3.27           # E_DDn:  D + D → ³He + n     (total)
HELION_E_DDP_MEV = 4.03           # E_DDp:  D + D → T + p        (all charged: T 1.01, p 3.02)
HELION_E_DT_MEV = 17.59           # E_DT:   D + T → ⁴He + n     (total)

# Neutron energy fractions from §3.8 (used to split neutron vs charged power in [H-13]):
HELION_E_DDN_N_MEV = 2.45         # neutron share of DDn reaction [MeV]
HELION_E_DDN_CHARGED_MEV = HELION_E_DDN_MEV - HELION_E_DDN_N_MEV  # = 0.82 MeV (³He product)
HELION_E_DT_N_MEV = 14.07         # neutron share of DT reaction [MeV]
HELION_E_DT_CHARGED_MEV = HELION_E_DT_MEV - HELION_E_DT_N_MEV     # = 3.52 MeV (⁴He product)

# --- D(T,n)⁴He Bosch-Hale coefficients — R3 Table IV, range 0.5-190 keV ---
# Secondary D-T branch; n_T ≈ 0 initially but grows via D(d,p)T breeding.
# Coefficients from Bosch & Hale (1992) Table IV (same R3 reference as §3.7 branches).
HELION_BH_DT = {
    "C1": 1.17302e-9,
    "C2": 1.51361e-2,
    "C3": 7.51886e-2,
    "C4": 4.60643e-3,
    "C5": 1.35000e-2,
    "C6": -1.06750e-4,
    "C7": 1.36600e-5,
    "m_r_c2_keV": 1124656.0,
    "B_G_keV_sqrt": 34.3827,
    "T_min_keV": 0.5,
    "T_max_keV": 190.0,
}  # D(T,n)⁴He

# --- Radiation / transport — FaithfulHelionSpec.md §5, [H-10], [H-11a] ---
HELION_C_BREM = 5.35e-37          # C_brem [W·m³·keV^(-1/2)] P=C_brem*Zeff*ne²*sqrt(Te_keV)
# [H-11a] C_τ = τ_E·ρ_i/r_s² at Trenta (r_s=0.06 m, B_w=8 T, T_i=8 keV, τ_E=4×10⁻⁵ s).
# ρ_i uses thermal speed (√2·m_D·T_i·keV_J), NOT mean-energy (√3); r_s separatrix, NOT r_o.
# Arithmetic gives C_τ ≈ 2.54×10⁻⁵ s/m; pinned at 2.5×10⁻⁵ (spec §3.6 rounded value).
HELION_C_TAU = 2.5e-5             # C_tau [s/m] calibrated to Trenta; [H-11a]

# --- Step 10 calibration — free/empirical profile factors (§8, R1 Table 1) ---
# 0D volume-averaged model vs peak/line diagnostics and Cygnus MHD (≤11% band).
# Do NOT apply to first-principles kernels (Bosch-Hale, brem, equipartition).
HELION_PROFILE_FUSION = 1.071       # fusion power vs Cygnus MHD (R1 RR-VSB ~6.6% underestimate)
HELION_PROFILE_DENSITY = 4.817      # peak/line n vs [H-4] volume average (Trenta §8 anchor)
HELION_PROFILE_LENGTH = 1.0         # racetrack effective axial length [—] (R1 §3; unity at Trenta)

# --- Equipartition [H-9] — NRL Plasma Formulary (R4) ---
# Prefactor in the NRL energy-equilibration formula (mixed cgs-eV units).
# Inputs: masses in g, T in eV, n in cm⁻³ → rate ν_ε^{ie} in s⁻¹.
HELION_NRL_EPS_IE = 1.8e-19       # NRL equipartition prefactor [g^(-1/2)·eV^(-3/2)·cm³·s⁻¹]

# --- Bosch-Hale tables [H-12] (C1..C7, m_r·c², B_G, valid ranges) ---
HELION_BH_DD_N = {
    "C1": 5.43360e-12,
    "C2": 5.85778e-3,
    "C3": 7.68222e-3,
    "C4": 0.0,
    "C5": -2.96400e-6,
    "C6": 0.0,
    "C7": 0.0,
    "m_r_c2_keV": 937814.0,
    "B_G_keV_sqrt": 31.3970,
    "T_min_keV": 0.2,
    "T_max_keV": 100.0,
}  # D(d,n)³He

HELION_BH_DD_P = {
    "C1": 5.65718e-12,
    "C2": 3.41267e-3,
    "C3": 1.99167e-3,
    "C4": 0.0,
    "C5": 1.05060e-5,
    "C6": 0.0,
    "C7": 0.0,
    "m_r_c2_keV": 937814.0,
    "B_G_keV_sqrt": 31.3970,
    "T_min_keV": 0.2,
    "T_max_keV": 100.0,
}  # D(d,p)T

HELION_BH_HE3D = {
    "C1": 5.51036e-10,
    "C2": 6.41918e-3,
    "C3": -2.02896e-3,
    "C4": -1.91080e-5,
    "C5": 1.35776e-4,
    "C6": 0.0,
    "C7": 0.0,
    "m_r_c2_keV": 1124572.0,
    "B_G_keV_sqrt": 68.7508,
    "T_min_keV": 0.5,
    "T_max_keV": 190.0,
}  # ³He(d,p)⁴He

# --- [H-4] display projection gate — Phase-8.5 diagnosis (verdict c) ------------
# Relative tolerance on |[H-4] residual| / p_mag for the raw [H-7]/[H-8] (T_i, T_e)
# before applying project_h4_temperatures in the KPI/display seam.  Valid only while
# the state sits on the pressure manifold p = β·B_w²/(2μ₀); during a fixed-B lossy
# burn hold, transport + burnup drain particles and the equilibrium closure back-solves
# T ∝ 1/n — inflating displayed T_i while σv and the ODE use the integrated raw T_i.
H4_PROJECTION_PRESSURE_TOL = 0.05  # [H-4]/[H-7]/[H-8]; display-only, not ODE path

# --- Device-rated (Polaris-class; public estimates + disclaimer) — §2d & §7 ---
# FIXED / proprietary / public-estimate — see SPEC §2d & §7
HELION_R_W = 0.5                  # r_w [m]; coil/wall radius; Polaris >0.5 m initial sep.
HELION_B_W_PEAK = 15.0            # B_w_peak [T]; magnet-strength slider ceiling (~15+ T)
HELION_E_CAP = 5.0e6              # E_cap [J]; capacitor input energy/pulse — proprietary
HELION_ETA_DEC = 0.8              # eta_DEC [—]; direct-energy-conversion efficiency — proprietary
HELION_T_PREHEAT = 1.0            # T_preheat [keV] — §8 Trenta electron anchor; seeds T_e,0 at merge
HELION_FUEL_MIX = (0.5, 0.5)      # fuel_mix: (0.5 D, 0.5 He³) — LOCKED. Steady-state
                                  # TARGET composition (Helion FAQ: "long-term commercial
                                  # fuel cycle is based on deuterium and helium-3"); D-D/D-T
                                  # used during testing/validation, phased down as devices
                                  # qualify for higher parameters. Not a measured operational
                                  # ratio — no numeric commercial ratio is published beyond
                                  # this 50/50 target framing.
HELION_FUEL_MIX_D = HELION_FUEL_MIX[0]
HELION_FUEL_MIX_HE3 = HELION_FUEL_MIX[1]

# --- Stability proxy envelopes [H-16] — FaithfulHelionSpec.md §3.10 (R6 Tuszewski) ---
# 0D diagnostics only; do not interpret as resolving tilt MHD dynamics.
# Elongation E = l_s/(2·r_s): higher → more tilt-stable in MHD (R6).
HELION_STABILITY_ELONGATION_MIN = 2.0
# Kinetic tilt parameter s*/E = (r_s/ρ_i)/E; empirically stable FRCs obey s*/E ≲ 3
# (Belova et al., kinetic-ion tilt scaling cited in R6 literature review).
HELION_STABILITY_S_STAR_OVER_E_MAX = 3.0

# --- Mode A orchestrator defaults — FaithfulHelionSpec.md §2b (fixed geometry / timing) ---
HELION_B_W_0 = 2.0                  # B_w bias field at formation [T]
HELION_R_S_0 = 0.15                 # initial separatrix radius [m] (~0.30 m diameter)
HELION_ELONGATION = 2.0             # E = l_s/(2·r_s) [—]
HELION_T_COMPRESS = 5.0e-5          # compression ramp duration [s]
HELION_T_EXPAND = 5.0e-5            # expansion ramp duration [s]
# Nominal preset (Phase 10 integration test; Phase 11 expands to five presets)
# B_w,peak stays Trenta-class 8 T; burn-peak T_i (~13 keV) EMERGES from the sourced
# merge velocity + adiabatic compression — it is a consequence, not the justification.
HELION_FILL_DENSITY_NOMINAL = 0.7   # fill-density slider [—]
HELION_B_W_PEAK_NOMINAL = 8.0       # magnet-strength slider → B_w,peak [T]
# v_merge = 6.35e5 m/s ≈ 635 km/s — grounded in the IPA supersonic-merging relative
# collision velocity of ~600 km/s (Slough et al., Phys. Rev. Lett. 2011), which
# thermalized to a few-keV ion temperature at merge. Via kT_i,0 = f·⅓·m̄_i·v_merge²
# [H-9] this gives T_i,0 ≈ 3.15 keV, i.e. a merge-built T_i/T_e ≈ 3 against the
# 1 keV electron preheat — consistent with measured FRC merge kinetics.
# DISCLAIMED PUBLIC ESTIMATE: Polaris (gen-7) merge velocity is unpublished and may
# exceed 2011 IPA; treat as a hypothetical device input (see FaithfulHelionSpec §7).
# NOTE: the high T_i/T_e≈10 of Kirtley–Milroy is NOT reachable from this grounded
# merge velocity (would need ≳1.1e6 m/s per-plasmoid); it is the contested R7a
# assumption. Do NOT raise v_merge to force it. Convention: v_merge is the
# per-plasmoid (CM-frame) speed in ⅓·m·v² — feeding a relative speed over-counts 4×.
HELION_V_MERGE_NOMINAL = 6.35e5     # pulse-speed slider → v_merge [m/s]; IPA-grounded (Slough 2011)
HELION_F_MERGE_NOMINAL = 0.9        # pulse-offset slider default → f_merge [—] (Step 10: Trenta T_i)
HELION_T_HOLD_NOMINAL = 4.0e-5      # compression-hold slider → t_hold [s]
# Slider validation bounds (§2b driver inputs)
HELION_FILL_DENSITY_MIN = 0.2
HELION_FILL_DENSITY_MAX = 2.0
HELION_B_W_PEAK_MIN = 0.5
HELION_V_MERGE_MIN = 1.0e5          # v_merge lower bound [m/s]
HELION_V_MERGE_MAX = 3.0e6          # v_merge upper bound [m/s]
HELION_F_MERGE_MIN = 0.05
HELION_F_MERGE_MAX = 1.0
HELION_T_HOLD_MIN = 1.0e-6          # t_hold lower bound [s]
HELION_T_HOLD_MAX = 0.1             # t_hold upper bound [s]
# Magnet-quench driver shape (Phase 11 — B_w collapse mid-pulse)
HELION_QUENCH_INTO_BURN_S = 0.5e-6  # time into burn before coil quench [s]
HELION_QUENCH_RAMP_S = 1.0e-6       # B_w collapse ramp duration [s]
HELION_QUENCH_FRAC_COMPRESS = 0.65  # magnet quench: collapse at this fraction of compression ramp

# Mode B / Mode C — FaithfulHelionSpec.md §2b Step 9
HELION_LIFETIME_YEARS = 30.0           # core lifetime horizon max [yr] (Mode C; 20–30 yr runs)
HELION_LIFETIME_YEARS_DEFAULT = 25.0   # default Mode C run length [yr]
HELION_LIFETIME_YEARS_MIN = 1.0        # minimum Mode C horizon [yr]
HELION_F_REP_NOMINAL = 1.0            # f_rep pulse repetition rate [Hz]
HELION_N_PULSES_NOMINAL = 10          # N_pulses default (Mode B)
HELION_F_REP_MIN = 0.01               # f_rep lower bound [Hz]
HELION_F_REP_MAX = 100.0              # f_rep upper bound [Hz]
HELION_N_PULSES_MIN = 1               # N_pulses lower bound [—]
HELION_N_PULSES_MAX = 10_000          # N_pulses upper bound [—]
# T-3 half-life = 12.32 yr (NIST): λ = ln2 / (12.32 × 365.25 × 86400 s)
HELION_LAMBDA_TRITIUM = 1.7820e-9     # tritium decay constant [s⁻¹] — Mode C only
# Capacitor bank rated charge cycles [APPROXIMATION — no public Helion data]
HELION_CAP_CYCLES_RATED = 1.0e8       # capacitor cycle lifetime limiter [H-15]

# System-level fixed overhead (Experimental mode only) — engineering estimates, §7.
# Not physics-modeled: constant plant parasitic load subtracted from f_rep-scaled
# gross pulse power. Per-pulse Q_eng is invariant under f_rep; only amortization changes.
HELION_SYS_OVERHEAD_MAGNET_MW = 0.50    # magnet recharge / coil supply [MW]
HELION_SYS_OVERHEAD_CONTROLS_MW = 0.10  # pulsed controls / diagnostics [MW]
HELION_SYS_OVERHEAD_GRID_MW = 0.05      # grid interface / power conditioning [MW]
HELION_SYS_OVERHEAD_MIN_MW = 0.0        # overhead slider floor [MW]
HELION_SYS_OVERHEAD_MAX_MW = 50.0       # overhead slider ceiling [MW]

# Fixed plant parasitic load P_parasitic [W] — sum of the §7 (S7/S8) engineering
# overhead estimates above, in watts. Used as the constant subtracted/added term in
# the system-level Q_eng_system denominator (physics/helion/gain.py:compute_dual_gain,
# HelionTwoModeSpec.md §3.4): Q_eng_system = (E_recov)·f_rep / (E_cap·f_rep + P_parasitic).
# DISCLAIMER: this is NOT a modeled physics parasitic from the 0D closure — it is a
# user-adjustable plant engineering estimate (magnet recharge + controls + grid),
# active only on Experimental multi/lifetime runs; per-pulse Q_eng is invariant of it.
# Matches ui.helion_system_power.default_system_overhead().total_W by construction (S7/S8).
HELION_P_PARASITIC_W = (
    HELION_SYS_OVERHEAD_MAGNET_MW
    + HELION_SYS_OVERHEAD_CONTROLS_MW
    + HELION_SYS_OVERHEAD_GRID_MW
) * 1.0e6

# ---------------------------------------------------------------------------
# ModeProfile fidelity layer — Polaris vs Experimental (FaithfulHelionSpec §2b/§2d/§7)
# TARGET ARCHITECTURE: HelionTwoModeSpec.md (faithful/exploration + levers L1–L4).
# Current polaris/experimental keys are legacy/predecessor — see HelionTwoModeSpec.md §6.1.
# ---------------------------------------------------------------------------
# These constants configure the *ranges and locked-vs-exposed status* of the
# SAME five §2b core sliders and the SAME §2d constants. They carry NO physics:
# switching profile changes only which values flow into the (single) engine.
#
# POLARIS_* = realistic published envelope (§8 Polaris/Trenta anchors). In Polaris
#   mode the slider range IS this envelope, and out-of-envelope values are REJECTED.
# EXP_*     = Experimental extended ranges (past the published envelope). Used both
#   as the Mode-2 slider bounds and as the "beyond published envelope" flag band.
#
# The EXP_* slider maxima define the Pydantic hard bounds (widest path); the
# POLARIS envelope is re-enforced per-profile in validation, NOT only in the UI.

# --- Polaris realistic envelope (Mode 1 slider range == flag band) — §8 anchors ---
HELION_POLARIS_FILL_LO = 0.2          # n₀ factor — formation-inventory band [—]
HELION_POLARIS_FILL_HI = 2.0
HELION_POLARIS_B_W_PEAK_LO = 0.5      # B_w,peak [T]; §8 Polaris compression up to ~15 T
HELION_POLARIS_B_W_PEAK_HI = 15.0
HELION_POLARIS_V_MERGE_LO = 1.0e5     # v_merge [m/s]; merge-KE → T_i,0 (Trenta-class)
HELION_POLARIS_V_MERGE_HI = 1.0e6
HELION_POLARIS_F_MERGE_LO = 0.05      # f_merge [—]; efficiency factor, physically capped at 1
HELION_POLARIS_F_MERGE_HI = 1.0
HELION_POLARIS_T_HOLD_LO = 1.0e-6     # t_hold [s]; burn window bounded by τ_E ≈ 4×10⁻⁵ s (§8)
HELION_POLARIS_T_HOLD_HI = 6.0e-5     # ≈ 1.5 τ_E — holding ≫ τ_E is unphysical (plasma decays)

# Interactive burn-hold (t_hold) SLIDER bounds — owner decision 2026-07-06. The τ_E
# runtime clamp was removed (run_single_pulse now honors t_hold in full; the burn RHS
# decays the plasma at τ_N on its own). To keep the honored hold within a physically
# bounded overrun of the ~16–48 µs burn-entry τ_E, the interactive slider (Polaris and
# Hypothetical sections) is bounded to ~10–50 µs. NOT the Pydantic hard bound
# (HELION_EXP_T_HOLD_LO/HI, kept wide for presets/regression), only the widget range.
HELION_UI_T_HOLD_LO = 1.0e-5          # 10 µs — interactive t_hold slider floor [s]
HELION_UI_T_HOLD_HI = 5.0e-5          # 50 µs — interactive t_hold slider ceiling [s] (~1–3 τ_E)

# --- Experimental extended ranges (Mode 2 slider bounds; past the envelope) ---
# EXPLORATORY engineering ranges, NOT device specs — surfaced with §7 disclaimer.
HELION_EXP_FILL_LO = 0.2
HELION_EXP_FILL_HI = 5.0
HELION_EXP_B_W_PEAK_LO = 0.5
HELION_EXP_B_W_PEAK_HI = 30.0         # beyond the ~15 T published ceiling
HELION_EXP_V_MERGE_LO = 1.0e5
# Ceiling is NOT a Slough 2025 figure — that paper (R7c, staged-compression CFR2)
# reports a single-FRC translation speed (~100-150 km/s), a different quantity
# from v_merge and lower than the existing 635 km/s anchor; it cannot bound this
# slider. Instead: back-calculated via [H-9] (kT_i,0 = f_merge·⅓·m̄_i·v_merge²)
# from the contested T_i/T_e ≈ TI_TE_RATIO_CEILING (Kirtley & Milroy 2023, S6/R1)
# against the HELION_T_PREHEAT electron floor, at the same f_merge/m̄_i used for
# the 635 km/s -> 3.15 keV anchor calc above: 6.35e5 * sqrt(10/3.153) ≈ 1.13e6 m/s.
# This is the velocity the disputed ratio would require, not a published or
# measured merge velocity — never presented as a device spec (§7).
HELION_EXP_V_MERGE_HI = 1.13e6
HELION_EXP_F_MERGE_LO = 0.05
HELION_EXP_F_MERGE_HI = 1.0           # efficiency cannot exceed 1 — no extension possible
HELION_EXP_T_HOLD_LO = 1.0e-6
HELION_EXP_T_HOLD_HI = 2.0e-4

# ---------------------------------------------------------------------------
# Hypothetical (Exploration) section slider bounds — HelionTwoModeSpec.md
# Used ONLY by ui/helion_sections.py::_hyp_base_sliders/_hyp_levers. Kept separate
# from HELION_EXP_* (legacy Standard/Experimental profile) and the Pydantic hard
# bounds so retuning the Hypothetical UI never disturbs the Standard panel,
# validation, or the Faithful/Polaris ranges. "Base" defaults reuse the §2b
# HELION_*_NOMINAL values above, now wired via value= in the UI.
# ---------------------------------------------------------------------------
# #1 Fill density — dimensionless n₀ scale factor [—], NOT an absolute m⁻³ density.
# R1 (Kirtley & Milroy 2023): post-merged FRCs run ~1e21–1e22 m⁻³. There is NO
# sourced basis to push the *factor* higher in Hypothetical — a higher-density
# what-if must come from B_w,peak (compresses n up per [H-5]/[H-6]), not from
# inflating n₀. Therefore NOT widened past the Faithful/Polaris factor band.
HELION_HYP_FILL_LO = HELION_POLARIS_FILL_LO   # 0.2 — no widening below Faithful
HELION_HYP_FILL_HI = HELION_POLARIS_FILL_HI   # 2.0 — no widening above Faithful (R1)

# #2 Magnet strength B_w,peak [T] — Hypothetical ceiling only (Faithful stays 15 T).
# Base 8 T = Trenta (arXiv 2501.03425). Min 4 T = Grande demonstrated field.
# Max 20 T = R9: Helion-affiliated hybrid-sim paper projecting Q~2 at external
# fields "potentially pulsed up to 20 T" (recommend adding to SPEC.md as R9).
HELION_HYP_B_W_PEAK_LO = 4.0
HELION_HYP_B_W_PEAK_HI = 20.0

# #3 Merge velocity v_merge [m/s]. Code convention is per-plasmoid (CM-frame) speed
# in ⅓·m·v² (def-a; feeding a relative speed over-counts 4×, see v_merge notes above).
# Min 300 km/s = early-IPA "claimed 300 km/s" single-FRC translation (def-a,
# Wikipedia) — consistent with (a), so NO doubling. Max is PROVISIONAL 2×-base
# (no sourced ceiling exists); lower confidence than the other bounds (labeled in UI).
HELION_HYP_V_MERGE_LO = 3.0e5
HELION_HYP_V_MERGE_HI = 1.27e6     # PROVISIONAL — 2× base, pending a better source

# #4 Merge efficiency f_merge [—] — internal 0D efficiency proxy (§7: asymmetric
# firing is a merge-geometry effect 0D cannot resolve, implemented as an efficiency
# factor), NOT literature-sourced. Base 0.9, min 0.5; max is the spec's own (0,1]
# mathematical ceiling — cannot be pushed past 1.0.
HELION_HYP_F_MERGE_LO = 0.5
HELION_HYP_F_MERGE_HI = 1.0

# #7 η_DEC (== the Hypothetical η_recovery lever — same physical knob per user).
# Base = existing fixed proprietary HELION_ETA_DEC (0.8, §2d — unchanged).
# Hypothetical slider only — Standard / lever-card ceiling stays ETA_RECOVER_CEILING (0.95).
HELION_HYP_ETA_DEC_LO = 0.75            # 75% — Hypothetical section floor
HELION_HYP_ETA_DEC_HI = 0.975           # 97.5% — Hypothetical ceiling: a hair beyond
                                        # Helion's stated 95% direct-conversion goal
                                        # (S2/S3), NOT the physically implausible ~100%.

# #6 Sustained T_i/T_e — Hypothetical held-ratio slider only (tie_te_mode="held").
# Canonical L3 band (TI_TE_RATIO_FLOOR/CEILING) unchanged for Faithful / lever cards.
HELION_HYP_TI_TE_RATIO_LO = 1.0
HELION_HYP_TI_TE_RATIO_HI = 15.0

# #8 Repetition rate f_rep [Hz] — Hypothetical slider bounds only (Pydantic/Standard
# HELION_F_REP_MIN/MAX untouched). Base 1 Hz = Polaris design target (S7). Min
# 0.00167 Hz = 1 pulse/10 min (Helion retrospective "once every 10 minutes", S8).
# Max reuses F_REP_CEILING_HZ (10 Hz) — roadmap "10 Hz for continuous power"
# (Grokipedia — secondary / lower-confidence than Helion's own materials).
HELION_HYP_F_REP_LO = 1.0 / 600.0     # 1 pulse per 10 minutes ≈ 0.00167 Hz

# --- Experimental exposed §2d constants: locked value lives above; bounds here ---
# η_DEC favorable direction is HIGH (more recovery → higher Q_eng); ceiling is a
#   thermodynamic/direct-EM-conversion limit, deliberately NOT the trivial 1.0.
HELION_EXP_ETA_DEC_LO = 0.5
HELION_EXP_ETA_DEC_HI = 0.95          # theoretical direct-EM-conversion ceiling [—]
HELION_EXP_ETA_DEC_DEFAULT = 0.85     # handoff default (used by ghost-marker sweep)
# E_cap favorable direction is LOW (less wall-plug per pulse → higher Q_eng);
#   floor is an aggressive capacitor-bank engineering minimum (must stay ≥ W_in).
HELION_EXP_E_CAP_LO = 1.0e6           # J — engineering floor
HELION_EXP_E_CAP_HI = 1.0e7           # J
HELION_EXP_E_CAP_DEFAULT = 3.0e6      # J — handoff default (used by ghost-marker sweep)
# r_w plausible geometry range; no single favorable direction (couples [H-2]/[H-4]).
HELION_EXP_R_W_LO = 0.3               # m
HELION_EXP_R_W_HI = 1.0               # m
HELION_EXP_R_W_DEFAULT = 0.5          # m — handoff default == Polaris locked value
# Bulk fuel reserves for Mode C lifetime ODE [atoms]
HELION_BULK_N_D_0 = 1.0e24            # initial machine D reserve [atoms]
HELION_BULK_N_HE3_0 = 1.0e24          # initial machine ³He reserve [atoms]
# Effective recycling volume for bulk T → plasma n_T coupling [H-14] [m³]
# Machine bred tritium is not instantaneously concentrated in the ~10 L separatrix;
# this volume sets the multi-year D–T ramp without pulse-scale runaway.
HELION_BULK_V_EFF = 1.0               # m³ — APPROXIMATION: closed-loop recycle volume

# ======================================================================
# ORION-CLASS PROJECTION — Helion 8th-gen commercial device (constants only)
# ----------------------------------------------------------------------
# CONSTANTS ONLY — not yet wired into any physics or UI. Orion is a scaled-up,
# MECHANISM-IDENTICAL version of Polaris (same FRC formation → merge → adiabatic
# compression → expansion → Faraday-induction recovery chain; no new physics), so
# the existing [H-n] equations apply UNMODIFIED — this block only re-parameterizes.
# Do NOT overwrite the Polaris/Trenta HELION_* constants above.
#
# Each constant is classified inline:
#   DOCUMENTED — public Helion statement (source cited)
#   INFERRED   — derived from a documented ratio or Helion's general tech claims
#   ESTIMATED  — no public basis; defensible engineering placeholder (basis stated)
# None of these values were reverse-engineered from a target Q_eng.
# ======================================================================

# --- Net electric output (DOCUMENTED) ---------------------------------
# ~50 MWe to grid — Helion July 2025 Orion announcement + Microsoft PPA
# (multiple outlets: Wikipedia, TechCrunch, PowerMag). The one firmly public number.
ORION_NET_ELECTRIC_MWE = 50.0         # net electrical output target [MWe] — DOCUMENTED

# --- Public scaling anchors (DOCUMENTED) ------------------------------
# Polaris public dimensions used as the scaling basis for all Orion geometry below.
ORION_POLARIS_LENGTH_REF_M = 19.0     # Polaris length ~19 m [m] — DOCUMENTED (Helion/GeekWire "60-ft" tour)
ORION_POLARIS_E_CAP_REF_J = 50.0e6    # Polaris capacitor bank 50 MJ/pulse [J] — DOCUMENTED (Helion public figure)
# NOTE: this 50 MJ is the PUBLIC Polaris capacitor figure, distinct from the 0D-model
# proprietary placeholder HELION_E_CAP (5 MJ) above; used here only as a scaling anchor.

# --- Overall size vs Polaris: "twice the size" (DOCUMENTED but AMBIGUOUS) ---
# Helion states Orion is "twice the size of Polaris" (Wikipedia, citing July 2025
# announcement) WITHOUT specifying length vs. volume. Both interpretations are
# implemented as named constants so the projection mode can EXPOSE the choice to
# the user — neither is silently selected. Aspect ratio held constant (self-similar
# geometric scaling), so a linear factor L implies a volume factor L³.
ORION_SIZE_FACTOR_LINEAR_2X = 2.0                 # interp. A: "twice" = linear length ×2 [—] — DOCUMENTED-ambiguous
ORION_SIZE_FACTOR_VOL_2X = 2.0 ** (1.0 / 3.0)     # interp. B: "twice" = volume ×2 → linear ×1.26 [—] — DOCUMENTED-ambiguous

# --- Length under each interpretation (INFERRED from documented ratio) ---
ORION_LENGTH_LINEAR_2X = ORION_POLARIS_LENGTH_REF_M * ORION_SIZE_FACTOR_LINEAR_2X  # ≈38 m [m] — INFERRED (interp. A)
ORION_LENGTH_VOL_2X = ORION_POLARIS_LENGTH_REF_M * ORION_SIZE_FACTOR_VOL_2X        # ≈24 m [m] — INFERRED (interp. B)

# --- Wall/coil radius under each interpretation (ESTIMATED) -----------
# No public Orion radius. ESTIMATED by holding Polaris's aspect ratio constant
# (geometric self-similarity) and scaling the Polaris coil/wall radius HELION_R_W
# (0.5 m) by whichever linear factor is active.
ORION_R_W_LINEAR_2X = HELION_R_W * ORION_SIZE_FACTOR_LINEAR_2X   # ≈1.0 m [m] — ESTIMATED (interp. A, self-similar)
ORION_R_W_VOL_2X = HELION_R_W * ORION_SIZE_FACTOR_VOL_2X         # ≈0.63 m [m] — ESTIMATED (interp. B, self-similar)

# --- Magnet field (INFERRED) ------------------------------------------
# No Orion-specific figure published. INFERRED from Helion's general ">15 T pulsed
# magnets" technology claim (helionenergy.com/technology); same mechanism class as Polaris.
ORION_B_W_PEAK_T = 15.0               # pulsed compression field target ≥15 T [T] — INFERRED

# --- Pulse cadence (INFERRED) -----------------------------------------
# INFERRED from Helion's stated ~1 Hz commercial-operation cadence target (S7);
# no Orion-specific cadence is published.
ORION_F_REP_HZ = 1.0                  # pulse repetition-rate target ~1 Hz [Hz] — INFERRED

# --- Capacitor energy per pulse (ESTIMATED — engineering placeholder) ---
# NOT a Helion-published Orion number. ESTIMATED by scaling the DOCUMENTED Polaris
# 50 MJ/pulse (ORION_POLARIS_E_CAP_REF_J) by the plasma VOLUME ratio under whichever
# size interpretation is active (self-similar → volume ratio = linear_factor³):
#   interp. A (length ×2)  → volume ×8 → ≈400 MJ
#   interp. B (volume ×2)  → volume ×2 → ≈100 MJ
# Flagged explicitly as an engineering placeholder, consistent with pulsed-power /
# capacitor-bank scaling norms — NOT reverse-engineered from any Q_eng target.
ORION_E_CAP_LINEAR_2X_J = ORION_POLARIS_E_CAP_REF_J * (ORION_SIZE_FACTOR_LINEAR_2X ** 3)  # ≈4.0e8 J — ESTIMATED (interp. A)
ORION_E_CAP_VOL_2X_J = ORION_POLARIS_E_CAP_REF_J * (ORION_SIZE_FACTOR_VOL_2X ** 3)        # ≈1.0e8 J — ESTIMATED (interp. B)

# --- η_direct / direct-energy-conversion efficiency ------------------
# DELIBERATELY NOT DEFINED. Helion's direct-energy-conversion efficiency is
# proprietary and unpublished for Orion (as for Polaris). Per CLAUDE.md §5.7 it must
# remain a USER-SUPPLIED slider with the existing proprietary disclaimer — the SAME
# mechanism as Polaris/Hypothetical mode (HELION_ETA_DEC / the η_recover lever).
# NO numeric Orion η_direct constant exists in this block by design. Do not add one.

# ======================================================================
# EXPLORATION MODE LEVERS (HelionTwoModeSpec.md §3.2)
# ----------------------------------------------------------------------
# Declaration-only: the four Helion-sourced levers L1–L4 and their bounds.
# These are NOT yet wired into any physics — this phase declares values only.
# Every lever feeds the SAME single engine as parameters; no forked codepath.
# Each constant cites its [H-n] coupling and its S-ID source (HelionTwoModeSpec.md §7).
# Faithful Mode == Exploration with every lever pinned to its *_DEFAULT below;
# that constants-equalized identity is the standing single-engine regression gate.
# ======================================================================

# --- L1 — Recovery efficiency η_recover --------------------------------
# Couples to [H-15]: E_recovered = η_DEC·(W_exp + charged fusion). L1 raises the
# *effective recovered fraction*; it is the exploratory dial that shares the [H-15]
# recovery term with the proprietary device constant HELION_ETA_DEC (§4 concern #2:
# the two must apply in a single, non-duplicated term — do NOT stack 0.9×0.9).
# Source: S1 (≤90% energy returns to fields), S2/S3 (net gain at 95% input recovery).
ETA_RECOVER_DEFAULT = HELION_ETA_DEC  # L1 baseline = Faithful locked η_DEC (0.8) [H-15] (S1)
ETA_RECOVER_CEILING = 0.95            # L1 cap — Helion's stated net-gain recovery
                                      # threshold; hard cap so the mode trends toward
                                      # but cannot trivially fake Q_eng=1 [H-15] (S2, S3)
ETA_RECOVER_SWEEP_FLOOR = 0.0         # L1 approach-curve start — zero recovery (no
                                      # energy returned to the coils) [H-15] (S1).
                                      # HelionTwoModeSpec.md §5.2 sweeps L1 0 → ceiling.

# --- η_circuit — resonant RLC vacuum-field recovery ([H-15] second channel) -----
# Fraction of E_vacuum_field (E_cap partition; FaithfulHelionSpec.md §3.9) returned
# to the capacitor bank on the magnetic-energy round-trip. Distinct from η_DEC
# (plasma flux-change direct conversion on W_exp).
# Source: S10 — Helion About page, >95% round-trip magnetic energy recovery
# demonstrated over 1M pulses, IGBT switching (helionenergy.com/about).
# Faithful/Polaris mode MUST pin η_circuit = 0.0 — preserves R7b-faithful control;
# Faithful-mode Q_eng unchanged from pre–Phase-1 [H-15] (second term identically zero).
ETA_CIRCUIT_MAX = 0.95                # [H-15] demonstrated-physics ceiling (S10: Helion
                                      # states ">95%" round-trip). Used for the honest
                                      # "beyond demonstrated ceiling" threshold logic —
                                      # NOT the slider bound (see ETA_CIRCUIT_SLIDER_MAX).
ETA_CIRCUIT_SLIDER_MAX = 0.975        # Hypothetical/Exploration slider upper bound — a
                                      # hair past the S10 0.95 figure (S10 itself says
                                      # ">95%"), so 0.95–0.975 is flagged as beyond what
                                      # Helion has publicly demonstrated. [H-15]
ETA_CIRCUIT_DEFAULT = 0.0             # Faithful/Polaris lock — REQUIRED [H-15]
ETA_CIRCUIT_FLOOR = 0.0               # Exploration slider lower bound [H-15]

# --- Charged-fusion-into-expansion coupling ([H-15] additive term) -----
# [H-15]: E_recovered = η·(W_exp + E_fus_charged_coupled) + η_circuit·E_vacuum_field,
# where E_fus_charged_coupled = CHARGED_FUSION_RECOVERY_COUPLING · E_fus_charged_burn.
#
# This is now a physical COUPLING FRACTION [0,1] on the charged (non-neutron) fusion
# energy deposited in the plasma during the burn hold, NOT a hardcoded zero.
#
# WHY IT IS NO LONGER ZERO (supersedes the prior "verdict A" foreclosure — project owner
# decision: obey physics, let the sliders determine Q_eng, allow Q_eng > 1 IF physics ever
# supports it): the 0D adiabatic closure forces W_exp ≡ W_in structurally — the expansion
# leg re-pins temperature to the [H-4] pressure-balance manifold (sync_adiabatic_state),
# discarding the burn-hold state. Empirically W_exp/W_in = 1.000000 across a 100× fusion
# sweep, so fusion energy does NOT already feed W_exp (the old rationale was false for this
# implementation). Crediting E_fus_charged_burn here is therefore NOT double-counting: it
# routes the otherwise-discarded charged-fusion energy into the SAME single E_recovered
# seam (no second recovery path). No artificial ceiling — Q_eng may cross 1 iff fusion is
# strong enough. In faithful 0D D-³He it never is (fusion ~1000× too weak; Lackner S5), so
# Faithful/Polaris Q_eng is unchanged to ~4 decimals and the honest baseline is preserved.
#
# NOTE: this credits gross charged fusion; it does NOT debit the concurrent burn-hold
# brems/transport losses from recovery (those remain in the [H-10]/[H-11] diagnostics and
# the cycle-closure residual). A future fully-energy-conserving variant would use net
# ΔU_burn instead — a larger change deferred by design.
CHARGED_FUSION_RECOVERY_COUPLING = 1.0  # [H-15] coupling fraction [—]; S1, S5

# --- L3 — T_i/T_e ratio (the contested assumption) ---------------------
# Couples to [H-9]: L3 *overrides* the classical equipartition collapse as an explicit
# "what-if" assumption injection (§4 concern #1: must override, not feed back into [H-9],
# which would just re-collapse it). It is never a model output — only an assumption dial.
# FLOOR is the classical-closure result this model independently produces (~2.7),
# reproducing Lackner (S5). CEILING is the Kirtley & Milroy gain assumption, the single
# load-bearing quantity Lackner contests. Bounded (2.7, 10] per §3.2.
TI_TE_RATIO_FLOOR = 2.7               # L3 floor — classical equipartition collapse [H-9] (S5)
TI_TE_RATIO_CEILING = 10.0            # L3 cap — Kirtley & Milroy gain assumption;
                                      # Lackner-contested [H-9]/[H-10] (S5, S6)

# --- Lackner dispute plot (rendered from our own engine) — HelionTwoModeSpec.md §5.3 ---
# Reproduces Lackner et al. (2026, S5 / R7a) directly from [H-9] and [H-13]: across a
# T_i sweep at compressed burn density, compare the ion→electron equipartition drain
# P_ei [H-9] against fusion power P_fus [H-13], EVALUATED AT THE ASSUMED GAIN RATIO
# T_i/T_e = TI_TE_RATIO_CEILING (the contested Kirtley & Milroy value, S6). Lackner
# grants that optimistic ratio and shows P_ei still exceeds P_fus by ~1 order at
# 100 keV and ~2 orders at 40 keV — the structural reason the high ratio is disputed.
# Honest framing: a 0D-closure reproduction of a published controversy, NOT a device
# verdict (FaithfulHelionSpec.md §1, §3.4 correction).
HELION_DISPUTE_N_E_BURN = 1.0e23      # representative compressed burn density n_e [m⁻³]
                                      # (§3.4 correction). P_ei/P_fus is ~independent of
                                      # this value (P_ei ∝ n_e·n_i, P_fus ∝ n_i², ratio
                                      # ∝ n_e/n_i ≈ const by [H-1]); it sets only the
                                      # absolute W/m³ scale of the plotted curves.
HELION_DISPUTE_TI_MIN_KEV = 10.0      # dispute T_i sweep lower bound [keV]
HELION_DISPUTE_TI_MAX_KEV = 100.0     # dispute T_i sweep upper bound [keV] — Bosch-Hale
                                      # D-D validated ceiling [H-12] (R3); above it the
                                      # ⟨σv⟩ kernels warn as extrapolated
HELION_DISPUTE_N_POINTS = 60          # T_i sweep resolution [—] (presentation grid)
# Lackner's published critique figures (S5): (T_i [keV], P_ei/P_fus). Plotted as
# external reference markers — the peer-reviewed claim, NOT this model's output.
HELION_LACKNER_REF_40KEV = (40.0, 100.0)     # "≳2 orders at T_i=40 keV" (S5)
HELION_LACKNER_REF_100KEV = (100.0, 10.0)    # "≳1 order at T_i=100 keV" (S5)

# --- L2 — Repetition rate f_rep ----------------------------------------
# Couples to [H-15] Mode B / Mode C average-power accounting only. f_rep amortizes
# fixed per-cycle overhead; it raises *average power*, NOT per-pulse Q_eng (§4 concern #1:
# the per-pulse vs average-power distinction must stay explicit — must not silently
# inflate single-pulse Q_eng).
# Sourcing note: unlike L1 (95% ceiling, S2/S3) and L3 (10:1 ceiling, S6), Helion states
# only the single concrete operating point "~1 Hz" (S7) plus the vaguer "continuing to
# improve rep rate" (S8) — there is no second sourced number to anchor a ceiling at.
# F_REP_CEILING_HZ is therefore a plausible ENGINEERING slider bound, not a Helion-sourced
# figure; every f_rep value above F_REP_DEFAULT_HZ (the one sourced point) must be labeled
# illustrative / not-Helion-sourced in any UI copy that surfaces it (HelionTwoModeSpec.md
# §3.2 L2 row, §8 build gate).
F_REP_DEFAULT_HZ = 1.0                # L2 sourced point — Helion design intent ~1 Hz [H-15] (S7)
F_REP_CEILING_HZ = 10.0               # L2 illustrative slider bound — NOT independently
                                      # Helion-sourced as a specific ceiling (S8 is directional
                                      # only: "continuing to improve rep rate")

# --- L4 — Fuel-cycle / cumulative pulses (Mode C breeding) -------------
# Couples to [H-14]: D-D breeds ³He and T (→³He via decay), a renewable D-He³ fuel
# cycle whose inventory improves over device life. The flag toggles the breeding+decay
# fuel-cycle view in the Exploration Mode C lifetime lever card. Breeding gain is small
# per pulse — must show the *trend*, never claim it crosses breakeven (§3.2 L4 bound).
BREEDING_ENABLED_DEFAULT = False      # L4 toggle — ³He/T breeding+decay fuel cycle [H-14] (S8, S9)


def pcm(rho: float) -> float:
    """Convert reactivity from dimensionless dk/k to pcm (display only)."""
    return rho * 1e5


# ======================================================================
# Physics invariant test thresholds — tests/test_physics_invariants.py
# All values are tunable here; no literals in the test file.
# ======================================================================
INV_RHO_POWER_WINDOW_S: float = 5.0
# Minimum continuous window [s] over which power must be monotonically rising/falling
# before the rho-sign check is applied (Invariant 1).

INV_ENERGY_BALANCE_RESIDUAL: float = 0.05
# Maximum |P_norm - flow_frac × ΔT_norm| at the final simulation time step [dimensionless],
# expressed as a fraction of rated power (Invariant 3).

INV_PROMPT_JUMP_TOL: float = 0.20
# Allowed fractional deviation from the analytic prompt-jump ratio β/(β−ρ) (Invariant 4).
# ±20 % accounts for the finite insertion time and early Doppler response.

INV_FLUENCE_R2_MIN: float = 0.999
# Minimum R² for a linear fit of RPV fluence vs EFPD (Invariant 5).

INV_DISCHARGE_BU_MIN_GWDTU: float = 45.0
# Lower bound of acceptable equilibrium discharge burnup [GWd/tU] (Invariant 6).

INV_DISCHARGE_BU_MAX_GWDTU: float = 58.0
# Upper bound of acceptable equilibrium discharge burnup [GWd/tU] (Invariant 6).


# ##############################################################################
# ############################  MSR (Molten Salt Reactor)  #####################
# ##############################################################################
# Governing spec: MSRSpec.md  (labeled equations [M-n]).  MSRE-anchored, thermal,
# graphite-moderated, 7LiF-BeF2-ZrF4-UF4 fuel salt.  Single source of truth for
# every MSR constant; nothing here may be hardcoded in physics/msr/.
# Sources S1-S8 per MSRSpec.md §0.  [CAL] = calibrated-and-flagged value.
# ==============================================================================

# ----------------------------------------------------------------------
# MSR reference design anchors — MSRSpec.md §3 (S1, S7)
# ----------------------------------------------------------------------
P_RATED_MSR_TH: float = 8.0e6         # rated thermal power P_0 [W] (MSRE 8 MWth; design 10)
M_HM_MSR: float = 0.22                 # heavy-metal (U) mass dissolved in the salt [t] (MSRE ~218 kg U)
RHO_SALT_MSR: float = 2146.0          # fuel-salt density [kg/m^3] at ~650 degC (S7)
CP_SALT_MSR: float = 2010.0           # fuel-salt specific heat Cp_f [J/(kg·degC)] (S7)
T_IN_MSR: float = 635.0               # core inlet temperature [degC] (S1)
T_OUT_MSR: float = 663.0              # core outlet temperature [degC] (S1)
T_FUEL_REF_MSR: float = 649.0         # core-average reference T_fuel [degC] ≈ (T_IN+T_OUT)/2
T_GRAPH_REF_MSR: float = 649.0        # graphite reference temperature [degC]
DELTA_T_RATED_MSR: float = 28.0       # target rated-power core ΔT [degC] (S1, validation A3)

# ----------------------------------------------------------------------
# MSR circulating-fuel kinetics — MSRSpec.md [M-1]..[M-4] (S4, S5, S6)
# Reuse the PWR Keepin U-235 delayed-neutron set (BETA_GROUPS, LAMBDA_GROUPS,
# BETA_TOTAL, LAMBDA_PROMPT) for the enriched-U cycle.  Nominal transit times
# from the MARS/MSRE benchmark (S6); τ scales as τ_nominal / f_flow at runtime.
# Closed-form check [M-4]: with these τ and U-235 groups, Δβ_circ ≈ 204 pcm,
# matching the MSRE measured ~212 pcm (S3) within calibration.
# ----------------------------------------------------------------------
TAU_CORE_MSR: float = 9.4             # fuel-in-core residence time at nominal flow [s] (S6)
TAU_LOOP_MSR: float = 16.7            # external-loop transit time at nominal flow [s] (S6)
DBETA_CIRC_TARGET_PCM: float = 212.0  # measured MSRE circulation β_eff loss [pcm] (S3, validation A1)
FLOW_FRACTION_NOMINAL: float = 1.0    # nominal pump/flow fraction f_flow [dimensionless]
FLOW_FRACTION_MIN: float = 1e-3       # floor for f_flow; below this the pump is "off" (τ→∞)

# ----------------------------------------------------------------------
# MSR reactivity feedback — MSRSpec.md [M-5],[M-6] (S2).  Stored as dk/k per degC.
# [CAL]: S2 gives fuel ≈ -4.4e-5/degF (≈ -7.9e-5/degC); split into a PROMPT fuel-salt
# part and a DELAYED graphite part so the combined isothermal coefficient sits in the
# measured MSRE band while the prompt part alone gives self-limiting stability.
# ----------------------------------------------------------------------
ALPHA_FUEL_MSR: float = -8.0e-5       # fuel-salt (density) coefficient α_fuel [dk/k per degC], PROMPT [CAL]
ALPHA_GRAPH_MSR: float = -3.0e-5      # graphite coefficient α_graph [dk/k per degC], DELAYED [CAL]

# ----------------------------------------------------------------------
# MSR thermal — MSRSpec.md [M-8].  Lumped fuel-salt (core) / graphite / heat-exchanger nodes.
# MDOT sized so steady rated-power core ΔT = P/(mdot·Cp) ≈ 28 degC (A3).
# ----------------------------------------------------------------------
M_SALT_CORE_MSR: float = 3000.0       # in-core fuel-salt mass m_f [kg]
M_SALT_HX_MSR: float = 1500.0         # heat-exchanger/cold-leg salt mass m_h [kg]
M_GRAPH_MSR: float = 3600.0           # graphite moderator mass m_g [kg] (S1, ~3.5-3.8 t)
CP_GRAPH_MSR: float = 1760.0          # graphite specific heat Cp_g [J/(kg·degC)] (S7)
MDOT_SALT_MSR: float = 142.0          # rated fuel-salt mass flow ṁ_f [kg/s] (→ ΔT≈28 degC at 8 MWth)
R_FG_MSR: float = 1.5e-5              # lumped fuel↔graphite thermal resistance R_fg [degC/W]
GAMMA_GRAPH_HEAT_MSR: float = 0.06    # fraction of fission power deposited directly in graphite (S7)

# ----------------------------------------------------------------------
# MSR off-gas xenon/iodine — MSRSpec.md [M-9] (S8).
# Reuse PWR fission-source + Xe/I/Sm nuclear data and poison worths (K_XE, K_SM);
# the ONLY MSR-unique term is continuous He-strip removal of dissolved Xe.
# Without stripping (EPS_STRIP=0) the Xe worth → PWR-like (~-2500 pcm); with nominal
# stripping it is ≪ that (validation A6).
# ----------------------------------------------------------------------
# [CAL]: the raw He-sparge strip time is fast (~30-60 s, S8), but stripping THAT hard would
# collapse the Xe worth to ~-11 pcm — far below the MSRE observed net Xe poisoning of
# ~0.3-0.7% δk/k.  The observed residual comes largely from Xe that lodges in the graphite
# pores (not stripped).  This single lumped term therefore represents the EFFECTIVE Xe-removal
# time (off-gas + graphite retention combined), calibrated so the nominal-strip Xe worth lands
# at ~-420 pcm (in the MSRE band).  ε_strip=0 recovers the PWR-like unstripped worth (~-2500 pcm).
TAU_STRIP_MSR: float = 2000.0         # [CAL] effective Xe-removal time constant τ_strip [s]
EPS_STRIP_MSR: float = 1.0            # off-gas strip efficiency ε_strip [dimensionless, 0..1]

# ----------------------------------------------------------------------
# MSR thorium fuel cycle — MSRSpec.md [M-18]..[M-21] (S4, S8).  Used only when
# fuel_cycle = THORIUM.  U-233 Keepin 6-group delayed-neutron set (β_total ≈ 40% of U-235).
# ----------------------------------------------------------------------
_A_U233 = np.array([0.086, 0.299, 0.252, 0.278, 0.051, 0.034])  # U-233 relative group abundances (Keepin, Σ=1)
BETA_TOTAL_U233: float = 0.00264      # U-233 total delayed fraction [dimensionless] (Keepin)
BETA_GROUPS_U233 = _A_U233 * BETA_TOTAL_U233                     # absolute β_i for U-233
LAMBDA_GROUPS_U233 = np.array([0.0126, 0.0337, 0.139, 0.325, 1.13, 2.50])  # U-233 λ_i [s^-1] (Keepin)

LAMBDA_PA233: float = 0.6931 / (26.97 * 86400.0)  # Pa-233 decay constant [s^-1] (t½ = 26.97 d)
SIGMA_C_TH232: float = 7.3e-24        # Th-232 thermal capture cross-section [cm^2] (~7.3 b)
SIGMA_A_U233: float = 530e-24         # U-233 thermal absorption cross-section [cm^2] (fission+capture)
SIGMA_A_PA233: float = 41e-24         # Pa-233 thermal absorption cross-section [cm^2] (parasitic)
ETA_U233_THERMAL: float = 2.29        # U-233 neutrons produced per absorption (enables thermal breeding, S8)
N_U233_0_MSR: float = 1.0e19          # initial U-233 fissile number density [atoms/cm^3] (THORIUM BOL)
CR_TARGET_THORIUM: float = 1.05       # target breeding ratio, Pa-removed + reprocessed [dimensionless] (A9)
PA_TO_DECAY_TANK_DEFAULT: bool = True  # divert Pa-233 to shielded decay tank (protect from flux) [M-19b]

MSR_FUEL_CYCLE_ENRICHED_U: str = "ENRICHED_U"   # default: MSRE-anchored U-235
MSR_FUEL_CYCLE_THORIUM: str = "THORIUM"          # opt-in: Th-232 → U-233 breeder
MSR_FUEL_CYCLE_COMPARE: str = "COMPARE"          # UI: overlay Enriched U and Thorium
MSR_FUEL_CYCLE_DEFAULT: str = MSR_FUEL_CYCLE_ENRICHED_U

# ----------------------------------------------------------------------
# MSR long-scale aging — MSRSpec.md [M-12],[M-13],[M-14] (S8).
# ----------------------------------------------------------------------
PHI_GRAPH_LIMIT_MSR: float = 3.0e22   # graphite fast-fluence replacement limit [n/cm^2, E>50 keV] (S8)
GRAPHITE_LIFE_YR_MSR: float = 6.0     # nominal graphite service life before replacement [yr] (S8, ~4-8)
PHI_FAST_MSR: float = PHI_GRAPH_LIMIT_MSR / (GRAPHITE_LIFE_YR_MSR * 365.25 * 86400.0)  # fast-flux rate [n/cm^2/s]
REDOX_RATIO_SETPOINT_MSR: float = 80.0   # target U(IV)/U(III) redox ratio (MSRE held ~60-100) [M-12a]
K_CORR_MSR: float = 1.0e-3            # [CAL] corrosion-rate scale (Hastelloy-N Cr leaching) [µm/yr per unit]
MSR_CORROSION_ALLOWANCE_UM: float = 100.0  # [CAL] design Cr-depletion allowance over plant life [µm].
                                      # MSRE measured very low GENERAL corrosion (Cr depletion of order
                                      # tens of µm over its life); the alloy's real life-limiter was
                                      # Te intergranular cracking + irradiation, NOT general corrosion —
                                      # which is why this KPI is expected to stay well inside its
                                      # allowance while graphite/vessel fluence dominate. [M-12b]
PHI_VESSEL_RATE_MSR: float = 5.0e11   # vessel-position fast-flux [n/cm^2/s] (softer/lower than LWR RPV) [M-14]
MSR_DBTT_COEFF_C_PER_E21: float = 12.0   # Hastelloy-N embrittlement coeff [degC/(1e21 n/cm^2)^0.5] [M-14]
                                         # (softer than LWR RPV; ΔDBTT = coeff·(Φ/1e21)^0.5)
MSR_GRAPHITE_REPLACE_DAYS: float = 14.0  # planned outage per graphite-replacement window [d] [M-17]

# ----------------------------------------------------------------------
# MSR balance-of-plant & safety — MSRSpec.md [M-15],[M-16],[M-17] (S8).
# ----------------------------------------------------------------------
ETA_THERMAL_MSR: float = 0.44         # hypothetical power-cycle efficiency [dimensionless] — USER input,
                                      # NOT an MSRE value (MSRE had no turbine); disclaimer shown in UI [M-15]
T_FREEZE_PLUG_MELT_MSR: float = 650.0  # freeze-plug melt temperature [degC] (drain trigger) [M-16a]
T_DRAIN_TIME_S_MSR: float = 900.0     # gravity drain time to drain tank [s] (~15 min) [M-16b]
CF_TARGET_MSR: float = 0.90           # expected MSR availability factor (no refueling outage) [M-17a]


# ─────────────────────────────────────────────────────────────────────────────
# MSR load following — MSRSpec.md [M-22] (S9, S10).  Heat-removal-driven and
# self-regulating: the load is the driver, the reactor follows via the prompt
# negative fuel-salt coefficient ALPHA_FUEL_MSR [M-5].  Reuses the shared 12-3-6-3
# grid-demand clock constants (LF_* above) so PWR and MSR face identical grid duty.
# ─────────────────────────────────────────────────────────────────────────────
T_LIQUIDUS_MSR: float = 450.0         # fuel-salt liquidus (freeze limit) [degC] (S10; solidus is 434) [M-22f]
MSR_FREEZE_MARGIN_DESIGN_C: float = 100.0  # design-practice margin above liquidus [degC] (S10) [M-22f]
MSR_RAMP_RATE_PCT_PER_MIN: float = 5.0     # routine load-follow demand ramp [%/min] (S9) — KPI only [M-22i]

# Load-following control modes [M-22g],[M-22h] — see MSRSpec.md §M.7 table.
MSR_CONTROL_SELF_REGULATING: str = "SELF_REGULATING"  # rods parked (rho_ext=0); T floats [M-22g]
MSR_CONTROL_CONSTANT_T_OUT: str = "CONSTANT_T_OUT"    # MSRE scheme: rods pin T_out [M-22h]
MSR_CONTROL_MODE_DEFAULT: str = MSR_CONTROL_SELF_REGULATING


# ─────────────────────────────────────────────────────────────────────────────
# MSR plant-lifetime framing — mirrors PWR_LIFETIME_YEARS / COMMISSIONING_YEAR.
# ─────────────────────────────────────────────────────────────────────────────
MSR_LIFETIME_YEARS: int = 30          # MSR long-scale simulation horizon [yr]
MSR_COMMISSIONING_YEAR: int = 2030    # reference commercial operation date [calendar yr]

# ----------------------------------------------------------------------
# MSR short-scale state-vector layout (length 18) — MSRSpec.md §2a — fixed order.
#   [n, C1c..C6c, C1l..C6l, T_fuel, T_graph, T_hx, I, Xe]
# ----------------------------------------------------------------------
MSR_STATE_LEN: int = 18
MSR_IDX_N = 0
MSR_IDX_CC = slice(1, 7)     # in-core precursors C1c..C6c
MSR_IDX_CL = slice(7, 13)    # in-loop  precursors C1l..C6l
MSR_IDX_TFUEL = 13
MSR_IDX_TGRAPH = 14
MSR_IDX_THX = 15
MSR_IDX_I = 16
MSR_IDX_XE = 17

# ----------------------------------------------------------------------
# MSR long-scale state-vector layout (length 8) — MSRSpec.md §2a (long-scale nuclides).
#   [BU, N_Pm, N_Sm, Phi_graph, Phi_vessel, N_Th232, N_Pa233, N_U233]
# Thorium nuclides (idx 5-7) are inert (dy=0) when fuel_cycle = ENRICHED_U.
# ----------------------------------------------------------------------
MSR_LONG_STATE_LEN: int = 9
MSR_LONG_IDX_BU = 0          # core-average burnup [MWd/tU]
MSR_LONG_IDX_PM = 1          # Pm-149 number density [atoms/cm^3]
MSR_LONG_IDX_SM = 2          # Sm-149 number density [atoms/cm^3]
MSR_LONG_IDX_PHI_GRAPH = 3   # graphite fast fluence [n/cm^2]
MSR_LONG_IDX_PHI_VESSEL = 4  # vessel fast fluence [n/cm^2]
MSR_LONG_IDX_N_TH232 = 5     # Th-232 number density [atoms/cm^3]  (THORIUM only)
MSR_LONG_IDX_N_PA233 = 6     # Pa-233 number density [atoms/cm^3]  (THORIUM only)
MSR_LONG_IDX_N_U233 = 7      # U-233  number density [atoms/cm^3]  (THORIUM only)
MSR_LONG_IDX_CORR = 8        # Hastelloy-N cumulative corrosion depth [µm]  [M-12b]
# MSR reuses ODE_METHOD / ODE_RTOL / ODE_ATOL (Radau) per MSRSpec.md §3.


# ############################  TOKAMAK (Magnetic-Confinement Fusion)  #########
# =============================================================================
# Governing spec: TokamakSpec.md  (labeled equations [T-n]).  ITER/SPARC-anchored,
# 0D volume-averaged D-T burning-plasma power balance.  This block is the single
# source of truth for every tokamak constant; nothing may be hardcoded in
# physics/tokamak/.  Sources S1-S9 per TokamakSpec.md §0.  [CAL] = calibrated value.
# =============================================================================

# ----------------------------------------------------------------------
# Machine registry keys — TokamakSpec.md §2b, §3
# ----------------------------------------------------------------------
TOK_MACHINE_ITER: str = "ITER"          # default: R6.2/B5.3/Ip15/Q10/500 MW (S1)
TOK_MACHINE_SPARC: str = "SPARC"         # high-field compact: R1.85/B12.2/Ip8.7/Q11 (S7)
TOK_MACHINE_COMPARE: str = "COMPARE"     # UI: overlay ITER and SPARC
TOK_MACHINE_DEFAULT: str = TOK_MACHINE_ITER

# Per-machine reference design anchors — TokamakSpec.md §3 (S1, S7).
# Dict of machine -> parameter set. Consumed by physics/tokamak/machines.py.
TOK_MACHINES: dict = {
    TOK_MACHINE_ITER: {
        "label": "ITER",
        "R0": 6.2,          # major radius [m]
        "a": 2.0,           # minor radius [m]
        "kappa": 1.85,      # elongation [-]
        # Triangularity at the 95% flux surface (delta_95), NOT at the separatrix
        # (ITER delta_sep ~ 0.485). Consumed only by q95 [T-5], whose shaping correction is
        # conventionally evaluated on the 95% surface. Keep both machines on this convention.
        "delta": 0.33,      # triangularity delta_95 [-]
        "B0": 5.3,          # on-axis toroidal field [T]
        "Ip": 15.0,         # plasma current [MA]
        "P_aux_ref": 50.0,  # nominal auxiliary heating [MW]
        "A_wall": 680.0,    # first-wall area [m^2] (S8, [CAL] to published)
        "t_blanket": 1.0,   # blanket+shield standoff to TF coil [m] (magnet dose [T-20])
        "Q_ref": 10.0,      # target fusion gain (validation A2)
        "P_fus_ref": 500.0, # target fusion power [MW] (validation A1)
        "tauE_ref": 3.7,    # reference confinement time [s] (validation A3)
        "f_prof": 1.25,     # profile-peaking factor [CAL] — settles ITER ref to P_fus≈465 MW,
                            # Q≈9.3, tau_E≈3.1 s, Gamma_n≈0.55 MW/m² (all inside A1/A2/A3/A12 bands).
                            # 1.3 would hit 500 MW/Q10 exactly but drops tau_E below the A3 floor (3.0 s);
                            # 1.25 is the value that keeps every ITER anchor satisfied at once.
        "fG_ref": 0.85,     # reference Greenwald fraction (default density slider)
        "Zeff_ref": 1.7,    # reference effective charge (default impurity slider)
    },
    TOK_MACHINE_SPARC: {
        "label": "SPARC",
        "R0": 1.85,
        "a": 0.57,
        "kappa": 1.97,
        # delta_95, matching the ITER entry's convention (see note there). S7 quotes the
        # SEPARATRIX value delta_sep = 0.54; the 95% surface is ~0.40. Using 0.54 here drove
        # the delta^2/delta^3 shaping terms in [T-5] too hard and put SPARC's q95 at 3.95,
        # outside the spec's own 3.4-3.9 validation band (published SPARC q95 ~ 3.4).
        "delta": 0.40,      # triangularity delta_95 [-] (delta_sep = 0.54, S7)
        "B0": 12.2,
        "Ip": 8.7,
        "P_aux_ref": 11.0,
        "A_wall": 60.0,     # first-wall area [m^2] (S8, [CAL] ≈ geometric plasma surface [T-1]≈65 m²,
                            # trimmed ~7% like ITER). Must be ≥ plasma surface — a first wall cannot be
                            # smaller than the plasma it encloses. (Prior 30.0 was unphysical: it doubled
                            # the 14 MeV neutron wall loading Γ_n and first-wall dpa.)
        "t_blanket": 0.4,   # compact machine, thinner standoff
        "Q_ref": 11.0,
        "P_fus_ref": 140.0,
        "tauE_ref": 0.77,
        "f_prof": 2.0,      # profile-peaking factor [CAL] — calibrated to Q~11/140 MW (A6,A7)
        "fG_ref": 0.37,     # reference Greenwald fraction (SPARC PRD runs well below n_G)
        "Zeff_ref": 1.5,
    },
}

# ----------------------------------------------------------------------
# Universal fusion / plasma physics constants — TokamakSpec.md §3 (S2,S3,S5,S6)
# ----------------------------------------------------------------------
E_DT_MEV_TOK: float = 17.59           # D-T total fusion energy [MeV] (S3)
F_ALPHA_TOK: float = 0.2004           # alpha energy fraction E_alpha/E_DT [-] (S3); E_alpha=3.52 MeV
E_DT_J_TOK: float = 17.59 * 1.602176634e-13   # D-T fusion energy [J] (17.59 MeV -> J)
KEV_TO_J_TOK: float = 1.602176634e-16         # energy conversion [J per keV] (pressure/W <-> T)
# Plasma temperature in kelvin, for putting a 9 keV plasma on the same axis as a 730 °C fuel
# pellet (cross-reactor comparison only — the physics never leaves keV).  Derived, not fitted:
#   1 keV / k_B = 1.602176634e-16 [J] / 1.380649e-23 [J/K]
KEV_TO_KELVIN: float = 1.602176634e-16 / 1.380649e-23   # [K per keV] = 1.16045e7

# IPB98(y,2) ELMy H-mode energy-confinement scaling — TokamakSpec.md [T-8] (S2)
IPB98_COEFF: float = 0.0562           # scaling pre-factor C_98 [-]
IPB98_EXP_IP: float = 0.93            # plasma current exponent
IPB98_EXP_B: float = 0.15             # toroidal field exponent
IPB98_EXP_P: float = -0.69            # heating-power exponent (power degradation)
IPB98_EXP_N: float = 0.41             # density exponent (n in 1e19 m^-3)
IPB98_EXP_R: float = 1.97             # major-radius exponent
IPB98_EXP_M: float = 0.19             # ion-mass exponent
IPB98_EXP_KAPPA: float = 0.78         # elongation exponent
IPB98_EXP_EPS: float = 0.58           # inverse-aspect-ratio exponent
M_I_DT_AMU: float = 2.5               # effective ion mass for 50:50 D-T [amu] (S2)

# Bremsstrahlung — TokamakSpec.md [T-10] (S6, Wesson)
C_BREM_TOK: float = 5.35e-37          # P_brem = C_brem*Z_eff*n_e^2*sqrt(T_keV)*V [W]; n[m^-3], T[keV]

# Operational limits — TokamakSpec.md [T-3],[T-4],[T-5] (S4,S5)
BETA_N_LIMIT_TOK: float = 2.8         # Troyon normalized-beta limit [%.m.T/MA] (S5)
Q95_MIN_TOK: float = 2.0              # minimum safe safety factor (disruption boundary) (S5)
Z_IMP_TOK: float = 6.0               # lumped impurity charge (carbon proxy) for dilution [T-9]
Z_HE_TOK: float = 2.0                 # helium-ash charge (fusion product)
MU0: float = 1.25663706212e-6         # vacuum permeability [H/m] (Troyon pressure normalization)

# Helium-ash confinement — TokamakSpec.md [T-15] ([CAL])
RHO_STAR_HE_TOK: float = 5.0          # tau_He / tau_E ratio (ash exhaust quality) [-]

# Profile-peaking factor — TokamakSpec.md [T-7] ([CAL]).  A flat 0D volume-average
# underpredicts fusion power because real n,T profiles are peaked and <sigma v>_DT rises
# steeply with T; standard 0D systems codes multiply the volume-averaged reaction rate by
# a profile enhancement factor.  This is the machine-independent DEFAULT/fallback; each
# machine carries its own calibrated 'f_prof' in TOK_MACHINES (ITER 1.2, SPARC 2.0),
# reflecting different pedestal/peaking (validation A1,A2,A6,A7).
PROFILE_PEAKING_TOK: float = 1.2      # <n^2 sigma_v(T)>_vol / (<n>^2 sigma_v(<T>)) [-] [CAL] default

# ----------------------------------------------------------------------
# Balance-of-plant & efficiency — TokamakSpec.md [T-16] (S8).  HYPOTHETICAL
# power-cycle overlay: neither ITER nor SPARC produces net electricity.
# ----------------------------------------------------------------------
ETA_ELECTRIC_TOK: float = 0.40        # thermal->electric conversion [-], USER input (caption in UI)
ETA_AUX_TOK: float = 0.40             # heating-system wall-plug efficiency [-] ([CAL]) for P_recirc

# [T-16] CF = availability × (uptime fraction). Capacity factor is a DERIVED KPI, not a user
# knob — mirroring the MSR/PWR lifetime tabs where CF falls out of the run rather than being
# dialed in. The two factors:
#   TOK_UPTIME_FRACTION — the flat-top duty a plant sustains between shots (dwell/ramp
#       overhead is intrinsic to a pulsed tokamak, not a fault). Drives every neutron-aging
#       rate: full-power-equivalent years per calendar year. This is what the old `cf` slider
#       physically meant.
#   availability        — 1 − (planned first-wall REPLACEMENT outage days / elapsed days),
#       derived from the [T-18] wall-replacement schedule the way the MSR derives it from the
#       graphite-replacement schedule ([M-17]). Computed by the long-scale solver.
# CF = availability × uptime; at t=0 (no outage taken yet) CF = uptime = CF_TARGET_TOK.
TOK_UPTIME_FRACTION: float = 0.75     # flat-top uptime/duty fraction [-] [T-16] (aging driver)
TOK_WALL_REPLACE_DAYS: float = 60.0   # planned outage per first-wall/blanket replacement [d] [CAL]
CF_TARGET_TOK: float = TOK_UPTIME_FRACTION  # capacity-factor seed at t=0 (= uptime, AF=1) [T-16]

# Fraction of bremsstrahlung [T-10] that is LOST from the thermal cycle, i.e. the
# "P_brem_lost" term in [T-16]: P_thermal = P_fus + P_aux - BREM_LOST_FRAC_TOK * P_brem.
# Zero because bremsstrahlung is not a plant loss: the plasma is enclosed by the first wall,
# which absorbs the radiation and passes it to the coolant like any other heat. It is a loss
# to the PLASMA's power balance [T-15] (where it is subtracted in full) but not to the plant.
# Raise this only to model radiation escaping uncooled ports/gaps.
BREM_LOST_FRAC_TOK: float = 0.0

# ----------------------------------------------------------------------
# Long-scale lifetime & neutron economy — TokamakSpec.md [T-17]..[T-20] (S8)
# ----------------------------------------------------------------------
K_DPA_TOK: float = 10.0               # first-wall dpa per full-power-year per (MW/m^2) [CAL] (S8)
DPA_LIMIT_TOK: float = 150.0          # structural-steel dpa replacement limit [dpa] (S8)
TBR_TARGET_TOK: float = 1.05          # tritium breeding ratio for self-sufficiency [-] (S8)
LAMBDA_T_TOK: float = 0.6931 / (12.32 * 365.25 * 86400.0)  # tritium decay const [s^-1] (T1/2=12.32 yr)
LAMBDA_ATT_MAG_TOK: float = 0.10      # neutron attenuation length in blanket/shield [m] [CAL] (S8)
# Unattenuated first-wall fast-neutron fluence per (MW/m^2) of 14.1 MeV wall loading per
# full-power-year [n/m^2 per (MW/m^2)/FPY] (S8). Derived, not fitted:
#   phi   = 1e6 [W/m^2] / (14.06 [MeV] * 1.602176634e-13 [J/MeV]) = 4.44e17 n/m^2/s
#   scale = phi * FULL_POWER_YEAR_S (3.156e7 s)                   = 1.40e25 n/m^2 per FPY
# The blanket/shield attenuation exp(-t_blanket/LAMBDA_ATT_MAG_TOK) is applied separately
# in [T-20], so this constant must stay the *unattenuated* wall value.
K_MAG_DOSE_TOK: float = 1.40e25
D_MAG_LIMIT_TOK: float = 1.0e23       # superconductor/insulator neutron-dose limit [n/m^2] (S8)
FULL_POWER_YEAR_S: float = 365.25 * 86400.0   # seconds in a full-power year

# Plant-lifetime framing — mirrors PWR_LIFETIME_YEARS / MSR_LIFETIME_YEARS. Part of the same
# HYPOTHETICAL commercial power-plant overlay as ETA_ELECTRIC_TOK [T-16]: ITER and SPARC are
# experiments with no design life or commercial operation date. The horizon is the [T-18]/[T-20]
# neutron-damage window a fusion plant would be designed around, not a published machine value.
TOK_LIFETIME_YEARS: int = 30          # tokamak long-scale simulation horizon [yr]
TOK_COMMISSIONING_YEAR: int = 2040    # reference commercial operation date [calendar yr]

# ----------------------------------------------------------------------
# Tokamak short-scale state-vector layout (length 2) — TokamakSpec.md §2a — fixed order.
#   y = [W, n_He]
# Density n_e is a controlled flat-top DRIVER (not a state); T is derived from W.
# ----------------------------------------------------------------------
TOK_STATE_LEN: int = 2
TOK_IDX_W = 0          # plasma thermal energy W = (3/2)(n_e+n_i) T V  [J]
TOK_IDX_NHE = 1        # helium-4 ash number density [m^-3]

# ----------------------------------------------------------------------
# Tokamak long-scale state-vector layout (length 5) — TokamakSpec.md §2c (lifetime).
#   [Phi_n, dpa, T2_inv, D_mag, E_elec]
# ----------------------------------------------------------------------
TOK_LONG_STATE_LEN: int = 5
TOK_LONG_IDX_PHI_N = 0     # first-wall neutron fluence [MW.yr/m^2]
TOK_LONG_IDX_DPA = 1       # first-wall displacement damage [dpa]
TOK_LONG_IDX_T2 = 2        # tritium inventory [kg-equivalent, arbitrary normalized]
TOK_LONG_IDX_DMAG = 3      # integrated magnet neutron dose [n/m^2]
TOK_LONG_IDX_EELEC = 4     # cumulative electrical energy [MW.yr] (capacity factor)
# Tokamak reuses ODE_METHOD / ODE_RTOL / ODE_ATOL (Radau) per TokamakSpec.md §4.


# ======================================================================
# SIDEBAR DEFAULT OPERATING POINTS  (PWR / MSR / Tokamak)
# ----------------------------------------------------------------------
# One rule governs every value below: opening a reactor section must land on a
# plant that is STABLE (settled, inside every safety/operational limit) and
# producing the most power that operating point can honestly hold.  "Honestly"
# rules out settings that only look better because the model will not refuse
# them — running a tokamak past its installed heating, or assuming a power cycle
# no plant of that type achieves.
#
# These are the `value=` arguments for the app.py sidebar widgets and the values
# the "Restore default sliders" button returns to.  Nothing else may hardcode a
# slider default (CLAUDE.md §6).
# ======================================================================

# --- PWR --------------------------------------------------------------
# Rankine cycle efficiency.  The modelled plant is 3400 MWth / 1060 MWe = 31.2 %
# nameplate; 0.33 is the realistic top of the large-PWR band (saturated steam,
# ~5.5 MPa throttle).  The slider reaches 0.50, but nothing above ~0.34 exists in
# a water-cooled plant, so the default sits at the credible ceiling, not the
# slider's.  Eq I.2.5a.
PWR_DEFAULT_ETA_THERMAL: float = 0.33
PWR_DEFAULT_POWER_PCT: int = 100          # rated thermal power [% of P_RATED_TH]
PWR_DEFAULT_ROD_INSERTION_PCT: int = 0    # rods withdrawn at power (normal PWR operation)
# Soluble boron that holds the core critical at 100 % power with the rods out.
# Root of Eq I.1.1c total reactivity = 0, evaluated at the rated-power thermal
# state (T_fuel/T_mod feedback), BOC burnup, equilibrium Xe/Sm, 100 % flow:
#   B_crit = 1066.2 ppm  ->  rho(100 % power) = 0
# Rounded UP to the next whole ppm so the default is never supercritical:
#   1067 ppm -> rho = -8 pcm, k_eff = 0.99992, critical power 99.8 % of rated.
# (The previous 1200 ppm default was the BOC letdown value B_BOC, which holds the
# core critical only at 68 % power — the plant could not reach its own rating.)
# Eqs I.1.1c, I.1.7.  Pinned by tests/test_default_operating_points.py.
PWR_DEFAULT_BORON_PPM: int = 1067
PWR_DEFAULT_COOLANT_FLOW_PCT: int = 100   # rated primary flow — max DNBR margin
PWR_DEFAULT_PLANT_YEAR: float = 0.0       # beginning of life — no aging penalty yet
PWR_DEFAULT_LOAD_FOLLOWING: bool = False  # flat baseload = maximum energy delivered

# --- MSR --------------------------------------------------------------
MSR_DEFAULT_ETA_THERMAL: float = ETA_THERMAL_MSR   # 0.44 — high-temperature cycle [M-20]
MSR_DEFAULT_POWER_PCT: int = 100          # rated thermal power [% of P_RATED_TH_MSR]
MSR_DEFAULT_FLOW_PCT: int = 100           # design salt circulation rate [M-2]
# External control-rod step injected at t = 5 s.  Zero is the only value that
# leaves the reactor at a settled steady state: the MSR is self-regulating, so a
# step returns to n = 1.0 either way, but +100 pcm spikes power to 1.86x rated in
# the prompt jump and settles the fuel salt 9.4 C hotter.  The user adds a step
# to watch self-regulation; the default is the undisturbed plant.  [M-9]
MSR_DEFAULT_CONTROL_PCM: int = 0
MSR_DEFAULT_OFFGAS_ON: bool = True        # off-gas stripping on — the MSR's Xe advantage [M-11]
MSR_DEFAULT_PLANT_YEAR: float = 0.0
MSR_DEFAULT_LOAD_FOLLOWING: bool = False  # flat baseload = maximum energy delivered

# --- Tokamak ----------------------------------------------------------
# Per-machine defaults (P_aux, f_G, Z_eff, Ip, B0) are NOT repeated here: they are
# each machine's published reference design, already carried in TOK_MACHINES as
# P_aux_ref / fG_ref / Zeff_ref / Ip / B0.  That reference point IS the maximum
# reasonable power — ITER settles there at 465 MW fusion / Q = 9.3 and SPARC at
# 114 MW / Q = 10.4, both inside the Greenwald / Troyon / q95 box [T-3..T-5].
# The sliders reach much further (150 MW of aux heating takes ITER to 1145 MW),
# but ITER has ~73 MW of heating installed and SPARC ~25 MW, so those corners are
# hardware the machine does not have, not performance it is holding back.
TOK_DEFAULT_ETA_ELECTRIC: float = ETA_ELECTRIC_TOK   # 0.40 — hypothetical cycle [T-16]
TOK_DEFAULT_H98: float = 1.0              # IPB98(y,2) baseline confinement [T-8]; >1 is optimistic
# Blanket tritium breeding ratio.  Above TBR_TARGET_TOK (1.05) so the fuel cycle
# closes with margin, at the realistic end of published blanket designs [T-19].
TOK_DEFAULT_TBR: float = 1.08
TOK_DEFAULT_PLANT_YEAR: float = 0.0
TOK_DEFAULT_IP_FRAC_PCT: int = 100        # Compare mode: plasma current at design value
TOK_DEFAULT_B0_FRAC_PCT: int = 100        # Compare mode: toroidal field at design value
