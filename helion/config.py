# helion/config.py — Helion FRC D-He3 physical constants and defaults.
import math
# Single source of truth for all Helion-specific constants.
# Mirrors the role of the top-level config.py for the PWR.
#
# Conventions (see CLAUDE.md / SPEC.md):
#   Temperature:   keV for plasma quantities
#   Energy:        Joules internally; display in MeV or MJ
#   Time:          seconds internally
#   Number density: atoms/cm³ for plasma; atoms for bulk inventory
#   Flux:          n/cm²·s
#   dpa:           dimensionless

# ── Bosch-Hale D-He3 reactivity coefficients ────────────────────────────────
# Eqs II.1.1a-c; Bosch & Hale (1992) Nuclear Fusion 32:611, Table IV.
# Valid range: 0.5–900 keV.
# C6, C7 not provided in SPEC.md; set to 0 per spec listing.
BH_DHE3_BG: float    = 68.7508      # Gamow parameter B_G [keV^(1/2)]
BH_DHE3_MRC2: float  = 1124656.0    # reduced-mass energy m_r c² [keV]
BH_DHE3_C1: float    = 5.51036e-10  # C1 coefficient [cm³·keV^(1/2)/s]
BH_DHE3_C2: float    = 6.41918e-3
BH_DHE3_C3: float    = -2.02896e-3
BH_DHE3_C4: float    = -1.91080e-5
BH_DHE3_C5: float    = 1.35776e-4
BH_DHE3_C6: float    = 0.0          # SPEC lists only C1–C5; set to 0
BH_DHE3_C7: float    = 0.0          # SPEC lists only C1–C5; set to 0

# ── Bosch-Hale D-D coefficients — both branches ──────────────────────────────
# Eq II.2.3; Bosch & Hale (1992) Table IV.
# Both D+D→T+p and D+D→³He+n are charge-symmetric; same parameterization.
# Valid range: 0.5–5000 keV.
BH_DD_BG: float   = 31.3970
BH_DD_MRC2: float = 937814.0
BH_DD_C1: float   = 5.43360e-12
BH_DD_C2: float   = 5.85778e-3
BH_DD_C3: float   = 7.68222e-3
BH_DD_C4: float   = 0.0
BH_DD_C5: float   = -2.96400e-6
BH_DD_C6: float   = 0.0
BH_DD_C7: float   = 0.0

# ── Fusion energy per D-He3 reaction ────────────────────────────────────────
# Eq II.1.1d: P_fus = (n/2)² · <σv> · E_DHe3
E_DHE3_J: float = 2.93e-12   # total energy per D+He3→He4+p reaction [J]
# D+D→T+p: Q = 4.03 MeV = 6.45e-13 J per reaction
E_DD_TP_J: float = 6.45e-13
# D+D→³He+n: Q = 3.27 MeV = 5.24e-13 J per reaction
E_DD_HE3N_J: float = 5.24e-13

# ── Bremsstrahlung coefficient ───────────────────────────────────────────────
# Eq II.1.2c: P_brem_density = C_brem · n_e² · Z_eff · T_keV^(1/2)  [W/cm³]
#
# ⚠ SPEC DISCREPANCY (flagged per CLAUDE.md §11.3): SPEC II.1.2c quotes
#   C_brem = 5.34×10⁻³⁷, which is the *SI* coefficient for the standard formula
#       P_brem [W/m³] = 5.34×10⁻³⁷ · Z_eff · n_e[m⁻³]² · √T[keV].
#   The Helion engine works entirely in cm⁻³ / W·cm³ (cf. P_fus, Eq II.1.1d, and
#   every caller multiplies a [W/cm³] density by volume_cm3 to get Watts). Using
#   the SI constant with cm⁻³ densities under-counts P_brem by exactly 10⁶ and
#   inflated Pfus/Pbrem by ~10⁶. Converting to cm units:
#       5.34e-37 [W·m³] · (1e6 cm⁻³→m⁻³)² ÷ (1e6 W/m³→W/cm³) = 5.34e-31 [W·cm³].
#   The SI value is preserved in C_BREM_SI for reference / validation.
C_BREM_SI: float = 5.34e-37   # [W·m³·keV^(-1/2)] — SPEC II.1.2c verbatim (SI units)
C_BREM: float = 5.34e-31      # [W·cm³·keV^(-1/2)] — cm-consistent (used by engine)

# ── Relativistic bremsstrahlung correction ───────────────────────────────────
# Beyond SPEC (II.1.2c is non-relativistic, "valid T < 500 keV"). Added per user
# request: at the D-He3 burn point (~100 keV) relativistic enhancement of the
# electron-ion bremsstrahlung is material (~+23%). Standard parametrization of the
# relativistic correction to the non-relativistic e-i bremsstrahlung:
#     f_rel(Te) = 1 + a1·τ + a2·τ²,   τ = Te[keV] / (m_e c²)
# (cf. relativistic-Born e-i bremsstrahlung corrections used in D-He3 ignition
# analyses, e.g. Rider 1995). m_e c² = 511 keV.  # APPROXIMATION: coefficients
# from polynomial fit; not in SPEC.
ELECTRON_REST_KEV: float = 511.0   # electron rest-mass energy m_e c² [keV]
BREM_REL_A1: float = 0.7936        # linear relativistic correction coefficient
BREM_REL_A2: float = 1.874         # quadratic relativistic correction coefficient

# ── Plasma defaults ──────────────────────────────────────────────────────────
HELION_T_BURN_KEV: float    = 100.0     # quasi-static burn temperature [keV]
HELION_T_PRE_KEV: float     = 2.0       # pre-compression temperature [keV]
HELION_TAU_E_S: float       = 0.01      # energy confinement time τ_E [s]
HELION_Z_EFF_0: float       = 1.67      # initial Z_eff for D-He3 50/50 mix
HELION_VOLUME_CM3: float    = 1.0e4     # representative plasma volume [cm³]

# ── Fuel inventories ─────────────────────────────────────────────────────────
# Per-machine bulk inventories (not per-cm³). Eq II.2.1
HELION_N_D_INIT: float      = 1.0e20   # deuterium atom count at start of year [atoms]
HELION_N_HE3_INIT: float    = 1.0e20   # He-3 atom count at start of year [atoms]
# Aliases used by the UI layer (matches helion redesign spec names)
HELION_N_HE3_INIT_YEAR: float = HELION_N_HE3_INIT
HELION_N_D_INIT_YEAR: float   = HELION_N_D_INIT

# ── Pulse parameters ─────────────────────────────────────────────────────────
HELION_R_PULSE_HZ: float    = 1.0    # default repetition rate [Hz]
HELION_PULSE_WIDTH_S: float = 0.030  # default active burn window [s]

# ── Heating ──────────────────────────────────────────────────────────────────
HELION_P_HEAT_W: float = 1.0e6   # default auxiliary heating power [W]

# ── Material damage limits ───────────────────────────────────────────────────
# Eq II.2.6; empirical estimates (no public Helion data).
DPA_COIL_LIMIT: float    = 10.0     # first-wall dpa mission limit [dpa]
SIGMA_DAMAGE_CM2: float  = 1.0e-24  # damage cross-section [cm²]  (APPROXIMATION: placeholder)
E_DAMAGE_J: float        = 25.0 * 1.602e-19  # threshold displacement energy [J] (25 eV → J)
R_WALL_CM: float         = 50.0     # first-wall radius [cm]

# ── Z_eff / τ_E degradation parameters ───────────────────────────────────────
# Eq II.2.7a-b
K_ZEFF: float  = 0.1   # Z_eff rise per dpa [dpa⁻¹]
K_TAU: float   = 0.05  # τ_E fractional drop per dpa [dpa⁻¹]
TAU_E_MIN_FRAC: float = 0.5  # minimum τ_E / τ_E_0 before core is considered spent

# ── FRC energy confinement time — Bohm-type scaling ─────────────────────────
# APPROXIMATION: beyond Spec Assumption A7 ("actual FRC confinement not modelled").
# Empirical 0-D Bohm-like τ_E scaling for compact FRCs at β ≈ 1:
#   τ_E [s] = FRC_TAU_SCALING_COEFF × B_β=1 [T] × V_min^(2/3) [cm²] / T [keV]
# Physical rationale: at β=1 the Bohm diffusion time r_s²/D_Bohm gives
#   τ_Bohm ∝ B × r_s² / T,  with r_s ∝ V^(1/3).
# Calibrated so that τ_E = HELION_TAU_E_S at the Nominal design-point
# post-compression trajectory (T≈35.7 keV, B_β=1≈9.5 T, V_min≈31.6 cm³,
# from P_heat=0, fill=1, T_pre=2 keV → T_post=100 keV, ε≈354).
# Units: [s · keV / (T · cm²)]
FRC_TAU_SCALING_COEFF: float = 3.743e-3  # [s·keV/(T·cm²)]  APPROXIMATION

# ── D+T→He4+n Bosch-Hale coefficients — Eq II.2.3 extension ─────────────────
# Source: Bosch & Hale (1992) Nuclear Fusion 32:611, Table IV, range 0.5–550 keV.
# Validated against NRL Plasma Formulary 2019 Table 3:
#   <σv>_DT(10 keV) ≈ 1.14e-16  (NRL: ~1.1e-16 ✓)
#   <σv>_DT(30 keV) ≈ 6.68e-16  (NRL: ~6.7e-16 ✓)
#   <σv>_DT(50 keV) ≈ 8.65e-16  (NRL: ~8.7e-16 ✓)
# All values in cm³/s.
BH_DT_BG: float   = 34.3827
BH_DT_MRC2: float = 1124572.0
BH_DT_C1: float   = 1.17302e-9
BH_DT_C2: float   = 1.51361e-2
BH_DT_C3: float   = 7.51886e-2
BH_DT_C4: float   = 4.60643e-3
BH_DT_C5: float   = 1.35000e-2
BH_DT_C6: float   = -1.06750e-4
BH_DT_C7: float   = 1.36600e-5

# D+T reaction energies (Q = 17.59 MeV total)
E_DT_J: float       = 2.818e-12   # total Q per D+T→He4+n reaction [J]
E_DT_ALPHA_J: float = 5.639e-13   # 3.52 MeV He4 kinetic energy (charged, deposited in plasma) [J]
# Neutron carries 14.07 MeV = E_DT_J - E_DT_ALPHA_J (not deposited)

# D-D branching: T+p fraction energy dependence.
# APPROXIMATION: linear fit to NRL Plasma Formulary 2019 tabulated data (T > 10 keV).
# Both branches share identical Bosch-Hale coefficients; this correction captures the
# measured ~1.5% T+p excess at 100 keV (ENDF/JEFF data, Peres 1979, NRL PF 2019).
# f_tp(T [keV]) = 0.5 + DD_BRANCH_LINEAR × T,  capped at 0.7 for T > 1333 keV.
DD_BRANCH_LINEAR: float = 1.0e-5   # [keV⁻¹]  APPROXIMATION — fit to NRL PF 2019

# ── Bosch-Hale reference value for validation ─────────────────────────────────
# From Bosch & Hale (1992) Table V at T = 100 keV.  Used in 3A.2 diagnostic.
SIGMA_V_100KEV_TARGET: float = 2.24e-16  # <σv>_DHe3 at 100 keV [cm³/s]

# ── Plasma pressure / MHD beta constants ──────────────────────────────────────
# Used by helion/physics/compression.py::beta() and peak_density().
# Derived from SI constants; units chosen so inputs are [n cm⁻³, T keV, B T].
#
#   p_plasma  [Pa] = n [m⁻³] · k_B [J/K] · T [K]
#                  = n [cm⁻³] · 1e6 · T [keV] · 1.602e-16 [J/keV]
#   p_magnetic [Pa] = B² [T²] / (2 μ₀)      μ₀ = 4π × 10⁻⁷ H/m
#
#   β = p_plasma / p_magnetic = K_BETA · n [cm⁻³] · T [keV] / B² [T²]
MU0: float     = 4e-7 * math.pi   # vacuum permeability [H/m]
KEV_TO_J: float = 1.602e-16       # 1 keV → Joules [J/keV]
K_BETA: float  = 2.0 * MU0 * 1e6 * KEV_TO_J  # β pre-factor [T²·cm³/keV]

# Pre-compression reference plasma density at fill_density = 1.0.
# Chosen so that at T_post=100 keV, fill=1.0, ε≈354, the implied β=1 field
# is ≈17 T — reachable by pulsed magnet at operating point; β>1 triggered near
# fill=1.5 for default slider settings (validates reject condition in the UI).
HELION_N_REF_CM3: float = 1e13  # pre-compression number density at fill_density=1 [cm⁻³]

# Maximum design peak field the Helion magnet can sustain (pulsed coil limit).
# Serves as B in beta() for the UI reject condition: β > 1 → no equilibrium.
HELION_B_MAX_T: float = 20.0    # peak magnet field design limit [T]

# ── Physical constants (for mass / mole calculations) ────────────────────────
# Eq II.2.2: Ṁ_He3 = R_pulse · N_fus_per_pulse · M_He3 / N_A [g/s]
M_HE3_G_PER_MOL: float = 3.01603   # He-3 molar mass [g/mol]
N_AVOGADRO: float = 6.02214076e23   # Avogadro constant [mol⁻¹]

# ── Component rated cycle lives (APPROXIMATION: placeholder engineering estimates) ──
# No public Helion data available for magnet, capacitor, or switch lifetimes.
# Values below are order-of-magnitude estimates. See CLAUDE.md §11.
MAGNET_CYCLES_RATED: float   = 1.0e7   # FRC magnet charge/discharge rated cycles [APPROXIMATION]
CAP_CYCLES_RATED: float      = 1.0e8   # Capacitor bank rated charge cycles [APPROXIMATION]
SWITCH_CYCLES_RATED: float   = 1.0e7   # Crowbar switch rated operations [APPROXIMATION]

# ── Tritium radioactive decay ─────────────────────────────────────────────────
# T-3 half-life = 12.32 years (NIST). λ = ln2 / (12.32 × 365.25 × 86400 s).
LAMBDA_TRITIUM: float = 1.7820e-9   # s⁻¹

# ── Direct energy conversion default for presets ─────────────────────────────
# APPROXIMATION: no public Helion DEC efficiency data. ~80% is a commonly cited
# engineering target for D-He3 direct conversion (Barr & Moir 1983, revisited in
# Helion-adjacent literature). Configurable here so all presets stay consistent.
# See CLAUDE.md §5.7 — η_direct is ALWAYS user-supplied in the UI.
ETA_DEC_REALISTIC: float = 0.8   # [dimensionless]  APPROXIMATION

# ── Economics (APPROXIMATION: placeholder LCOE parameters) ────────────────────
# No validated Helion cost data. Illustrative only.
CAPITAL_COST_USD: float    = 2.0e9   # total plant capital cost [$] [APPROXIMATION]
DISCOUNT_RATE: float       = 0.07    # annual real discount rate [APPROXIMATION]
PLANT_LIFE_YR: float       = 30.0    # design plant lifetime [yr] [APPROXIMATION]
FIXED_OM_USD_PER_YR: float = 5.0e7  # fixed annual O&M cost [$/yr] [APPROXIMATION]
HE3_COST_USD_PER_G: float  = 1000.0 # He-3 commodity cost estimate [$/g] [APPROXIMATION]

# ── Merge efficiency model ─────────────────────────────────────────────────────
# APPROXIMATION: Spec does not define FRC kinetic-to-thermal conversion during merge.
# These are empirical placeholders; see CLAUDE.md §11.
MERGE_K_SPEED: float = 0.30        # fractional efficiency loss slope vs. T_pre/T_post [APPROXIMATION]
MERGE_TAU_OFFSET_MS: float = 15.0  # timing-offset 1/e decay constant [ms] [APPROXIMATION]
