# DERIVATIONS.md — Calibrations and back-fits register

**Scope:** constants that are **fitted, anchored, BACKFIT, ILLUSTRATIVE, or CALIBRATED**
rather than first-principles derived. Not a second physics textbook.

**Rule:** live code + cited sources are ground truth. This file changes only when a
register constant changes. Published empirical laws transcribed as-is (Keepin groups,
Bosch–Hale, IPB98 exponents) are listed once under “Published fits” — they are not
project back-fits.

**Values:** evaluated from `config.py` / `physics/constants.py` at tag `phase-r6`.

---

## How to read a row

| Column | Meaning |
|--------|---------|
| Symbol | Vault / config name |
| Value | Live numeric value |
| Kind | CALIBRATED / BACKFIT / ANCHORED / EMPIRICAL / ILLUSTRATIVE |
| Target / role | What the fit forces |
| Source | Citation or `none` |
| To replace | What a derivation would need |

---

## PWR — poison worth & cycle scale

| Symbol | Value | Kind | Target / role | Source | To replace |
|--------|-------|------|---------------|--------|------------|
| `RHO_XE_EQ_TARGET` | −2500 pcm | CALIBRATED | Eq I.2.2 equilibrium Xe worth at rated flux | SPEC Phase-1 target | Compute `K = σ_a,Xe/(ν Σ_f)` and let Eq I.2.2 set worth |
| `RHO_SM_EQ_TARGET` | −700 pcm | CALIBRATED | Eq I.2.3 equilibrium Sm worth (R2.2) | IAEA band ~600–700 pcm; vault pins −700 | Same microscopic worth for Sm |
| **`K_XE`** | **1.307292×10⁻¹⁷** dk/k per atom/cm³ | CALIBRATED | Scales `ρ_Xe = −K_XE·Xe` to hit −2500 pcm | `config.py` CALIBRATION NOTE (SPEC ~3×10⁻²⁴ rejected as scale-inconsistent) | Microscopic `σ_a/(ν Σ_f)` on the same `Σ_f`, `φ` as Bateman |
| **`K_SM`** | **2.539823×10⁻¹⁹** dk/k per atom/cm³ | CALIBRATED | Scales `ρ_Sm = −K_SM·Sm` to hit −700 pcm | same CALIBRATION NOTE | Microscopic `σ_a/(ν Σ_f)` for Sm |
| `BU_EOC_CALIBRATED` | 22950 MWd/tU | CALIBRATED | Per-cycle burnup for boron letdown / EOC detect (`P·t/M_U`) | `config.py` CALIBRATION NOTE; `BU_EOC=45000` remains discharge limit | Multi-batch depletion reactivity curve |
| `RHO_EXCESS_BOC_PCM` | 15200 pcm | CALIBRATED | Booked BOC excess (Xe+Sm+boron budget) | `config.py` fuel-excess note | Lattice excess including HFP Doppler/moderator defects |
| `_RHO_EXCESS_DK_K` | ~+16497 pcm | CALIBRATED | Import-time bias so short-scale HFP is critical | `solvers/short_scale.py`; `docs/PHYSICS_ORIENTATION.md` | Fold temperature defects into the excess budget |
| Pressurizer slope | 0.01 MPa/°C about 311 °C | EMPIRICAL | Passive pressure vs coolant average (anchor 15.513 MPa / 2250 psia) | Anchor: NRC GDC-14 design P; slope: APPROXIMATION | Inventory/heater/spray pressurizer ODE |
| Outlet η correction | 0.001/°C, 325.5 °C, floor 0.85 | EMPIRICAL | Steam-generator outlet factor on MWe | APPROXIMATION (R2.4) | Rankine heat balance vs throttle T |
| `K_P_LOAD_FOLLOW` / `K_I_LOAD_FOLLOW` | 1e−2 / 1e−5 | CALIBRATED | Load-follow PI gains | Tuned to ~1%/hr ramp | Gains from ramp limit + kinetics response |
| `RHO_BURNUP_PCM_PER_MWDTU` | −0.05 pcm per MWd/tU | EMPIRICAL | Linear depletion reactivity stand-in | APPROXIMATION | `dρ/dBU` from fissile ODEs |

---

## Helion — Step 10 / Trenta

| Symbol | Value | Kind | Target / role | Source | To replace |
|--------|-------|------|---------------|--------|------------|
| `HELION_C_TAU` | 2.5×10⁻⁵ s/m | CALIBRATED | [H-11] confinement prefactor | FaithfulHelionSpec §3.6 / Trenta τ_E | `derive_c_tau_from_anchor` or transport closure |
| `HELION_PROFILE_DENSITY` | 4.817 | CALIBRATED | Peak/line vs [H-4] volume average | Trenta §8 / Step 10 history | FRC equilibrium form factor |
| `HELION_PROFILE_FUSION` | 1.071 | CALIBRATED | [H-13] power multiplier (Cygnus band) | R1 Table 1 | Volume average of `n²⟨σv⟩` on profiles |
| `HELION_PROFILE_LENGTH` | 1.0 | EMPIRICAL | Racetrack length factor (unity at Trenta) | R1 §3 | Effective length from racetrack geometry |
| `HELION_F_MERGE_NOMINAL` | 0.9 | CALIBRATED | Merge-heating efficiency | Step 10 history (was 1.0) | MHD merge efficiency |
| Polaris `v_merge` back-fit | 2.0×10⁶ m/s | BACKFIT | Polaris-anchor merge speed for ~13 keV T_i | Comment: BACK-FIT, NOT SOURCED | Score at published merge speed |
| `HELION_T_PREHEAT` | 1.0 keV | ANCHORED | Electron seed at merge = Trenta T_e | FaithfulHelionSpec §8 | Integrate T_e from preheat power |
| `HELION_T_BURN_KEV` / `HELION_B_MAX_T` / `DPA_COIL_LIMIT` | 100 keV / 20 T / 10 dpa | ILLUSTRATIVE | Display-only Theoretical Limits labels | Legacy SPEC Part II | Drop or derive from pulse / materials |
| `F_REP_CEILING_HZ` | 10 Hz | ILLUSTRATIVE | L2 slider ceiling (not Helion-sourced) | HelionTwoModeSpec §3.2 | Thermal/capacitor duty limit |
| `HELION_STABILITY_S_STAR_OVER_E_MAX` / `_ELONGATION_MIN` | 3.0 / 2.0 | EMPIRICAL | [H-16] tilt proxies | Belova / Tuszewski (spec R6) | Tilt-MHD eigenvalue |

---

## MSR — `[CAL]` vault tags

| Symbol | Value | Kind | Target / role | Source | To replace |
|--------|-------|------|---------------|--------|------------|
| `ALPHA_FUEL_MSR` | −8.0×10⁻⁵ /°C | CALIBRATED | Prompt fuel-salt temperature coeff | MSRSpec S2 `[CAL]` | Measured isothermal split |
| `ALPHA_GRAPH_MSR` | −3.0×10⁻⁵ /°C | CALIBRATED | Delayed graphite coeff | same | same |
| `TAU_STRIP_MSR` | 2000 s | CALIBRATED | Lumped Xe removal (worth ~−420 pcm) | `[CAL]`; not raw He-sparge 30–60 s | Two-region dissolved + graphite inventory |
| `K_CORR_MSR` | 1.0×10⁻³ µm/yr | CALIBRATED | Corrosion rate scale [M-12b] | `[CAL]` | Coupon redox/T rate law |
| `MSR_CORROSION_ALLOWANCE_UM` | 100 µm | CALIBRATED | Corrosion KPI limit | `[CAL]` | Qualified materials allowance |
| `DBETA_CIRC_TARGET_PCM` | 212 pcm | ANCHORED | MSRE delayed-neutron circulation loss (A1) | MSRSpec S3 | Precursor transport from hydraulics |

---

## Tokamak — `[CAL]` vault tags

| Symbol | Value | Kind | Target / role | Source | To replace |
|--------|-------|------|---------------|--------|------------|
| ITER `f_prof` | 1.25 | CALIBRATED | Profile peaking → ~465 MW / Q~9.3 / τ_E band | `[CAL]` A1–A3, A12 | Profile average of `n²⟨σv⟩` |
| SPARC `f_prof` | 2.0 | CALIBRATED | Peaking for Q~11 / 140 MW | `[CAL]` A6/A7 | same on SPARC equilibrium |
| `PROFILE_PEAKING_TOK` | 1.2 | CALIBRATED | Fallback peaking [T-7] | TokamakSpec [T-7] | Delete once every machine has `f_prof` |
| ITER / SPARC `A_wall` | 680 / 60 m² | CALIBRATED | First-wall area for neutron load | `[CAL]` S8 | Published wall area or [T-1] surface |
| `RHO_STAR_HE_TOK` | 5.0 | CALIBRATED | `τ_He/τ_E` [T-15] | `[CAL]` | Measured ash confinement ratio |
| `ETA_AUX_TOK` | 0.40 | CALIBRATED | Heating wall-plug efficiency [T-16] | `[CAL]` S8 | Published aux-system efficiency |
| `TOK_WALL_REPLACE_DAYS` | 60 d | CALIBRATED | Wall-replacement outage in CF | `[CAL]` | Remote-handling schedule |
| `K_DPA_TOK` | 10 dpa/FPY/(MW/m²) | CALIBRATED | First-wall dpa rate | `[CAL]` S8 | Spectrum-folded dpa XS |
| `LAMBDA_ATT_MAG_TOK` | 0.10 m | CALIBRATED | Shield attenuation for magnet dose | `[CAL]` S8 | Shield transport calculation |

---

## Published fits (transcribed — not project back-fits)

| Law | Where | Note |
|-----|-------|------|
| Keepin 6-group β, λ | `config` / kinetics | Published delayed-neutron data |
| Bosch–Hale ⟨σv⟩ | Helion [H-12], Tokamak [T-6] | Bosch & Hale 1992 Table IV |
| IPB98(y,2) | Tokamak [T-8] | ITER physics basis confinement scaling |
| Tong W-3 (simplified) | `physics/thermal_hydraulics.dnbr` | Leading constant adjusted for missing shape/grid factors — CALIBRATED local |
| IAPWS-IF97 linear T_sat | `t_sat_psia` | Two-point fit — EMPIRICAL local |

---

## In-app disclosure map (R6.2)

Chips live in `ui/equations_guide.py` → `CALIBRATION_CHIPS` (rendered under the equation head).

| Chip text (abbrev.) | Equation guide entry |
|---------------------|----------------------|
| `K_XE` → −2500 pcm | `I.1.5a-c`, `[M-9a-c]` |
| `K_SM` → −700 pcm | `I.1.6a-c` |
| `HELION_PROFILE_DENSITY` | `[H-2] [H-3] [H-4]` |
| `HELION_C_TAU` | `[H-11]` |
| `HELION_PROFILE_FUSION` | `[H-13]` |
| ITER/SPARC `f_prof` | `[T-2]`, `[T-7]` |
