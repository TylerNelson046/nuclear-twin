# DERIVATIONS.md — Calibrations and back-fits register

**Scope:** constants that are **fitted, anchored, BACKFIT, ILLUSTRATIVE, EMPIRICAL, or CALIBRATED**
rather than first-principles derived. Not a second physics textbook.

**Rule:** live code + cited sources are ground truth. This file changes only when a
register constant changes. Published empirical laws transcribed as-is (Keepin groups,
Bosch–Hale, IPB98 exponents) are listed once under “Published fits” — they are not
project back-fits.

**Status (Phase F):** this register was reconciled against the live tree at Phase F. It is
**machine-checked** by `tests/test_phase_f_derivations.py`:

1. every backticked config symbol below must exist and be referenced by production code
   (no dead rows);
2. every vault constant whose own line / directly-preceding comment carries a calibration
   label (`[CAL]`, CALIBRATED, BACK-FIT, ANCHORED, EMPIRICAL, ILLUSTRATIVE, APPROXIMATION,
   “criticality plug”) must appear in this register (this test fails when a labelled
   calibration is missing);
3. every `path::marker` row must find its marker text in that file;
4. every row with a **Chip** column label must have a chip for that equation in
   `ui/equations_guide.py::CALIBRATION_CHIPS` that names the symbol. Rows with `—` in the
   Chip column have **no equation-guide entry** (the quantity is a KPI/scenario/UI
   parameter); the reason is in the Role column.

It does not claim every approximation in the repository is listed — only the labelled and
named ones above. Dead constants were **deleted** in Phase F (git history is the vault,
RRepair Decision 7), not marked.

---

## How to read a row

| Column | Meaning |
|--------|---------|
| Symbol | Vault / config name (backticked), or `path::marker` for an inline calibration site |
| Value | Live numeric value |
| Kind | CALIBRATED / BACKFIT / ANCHORED / EMPIRICAL / ILLUSTRATIVE |
| Target / role | What the fit forces |
| Source | Citation or `none` |
| To replace | What a derivation would need |
| Chip | Equation-guide label carrying the in-app chip, or `—` |

---

## PWR — poison worth, feedback, thermal, scenarios

| Symbol | Value | Kind | Target / role | Source | To replace | Chip |
|--------|-------|------|---------------|--------|------------|------|
| `RHO_XE_EQ_TARGET` | −2500 pcm | CALIBRATED | Eq I.2.2 equilibrium Xe worth at rated flux | SPEC Phase-1 target | Compute `K = σ_a,Xe/(ν Σ_f)` and let Eq I.2.2 set worth | I.1.5a-c |
| `RHO_SM_EQ_TARGET` | −700 pcm | CALIBRATED | Eq I.2.3 equilibrium Sm worth (R2.2) | Project calibration target (−700 pcm eq; live shutdown asymptote −937.19 pcm) | Same microscopic worth for Sm | I.1.6a-c |
| `K_XE` | 1.307292×10⁻¹⁷ dk/k per atom/cm³ | CALIBRATED | Scales `ρ_Xe = −K_XE·Xe` to hit −2500 pcm | `config.py` CALIBRATION NOTE (SPEC ~3×10⁻²⁴ rejected as scale-inconsistent) | Microscopic `σ_a/(ν Σ_f)` for Xe | I.1.5a-c |
| `K_SM` | 2.539823×10⁻¹⁹ dk/k per atom/cm³ | CALIBRATED | Scales `ρ_Sm = −K_SM·Sm` to hit −700 pcm | same CALIBRATION NOTE | Microscopic `σ_a/(ν Σ_f)` for Sm | I.1.6a-c |
| `RATED_FLUX` | 3×10¹³ n/cm²·s | CALIBRATED | Rated flux at which the poison targets are evaluated | Project rated-flux anchor | Core-average flux from power / (Σ_f V) | I.1.5a-c |
| `RHO_EXCESS_BOC_PCM` | +16,496.94 pcm | CALIBRATED | Unified BOC/HFP fuel excess so ρ = 0 at the rated, poisoned, borated HFP point (Phase D.2) | `config.py`; `solvers/short_scale.py`; `docs/PHYSICS_ORIENTATION.md` | Core-physics burnup/enrichment reactivity budget | I.1.1c |
| `ALPHA_DOPPLER` | −2.8×10⁻⁵ dk/k/°C | ANCHORED | Fuel Doppler coefficient (generic PWR band) | `physics/constants.py` project values; band: generic 4-loop PWR | Fuel-temperature reactivity from cross-section Doppler broadening | I.1.2 |
| `ALPHA_MOD` | −2.0×10⁻⁴ dk/k/°C | ANCHORED | Moderator coefficient; HFP-scaled MTC (−20.37 pcm/°C at the HFP coolant reference) via `_ALPHA_MOD_HFP_PCM` | same | Moderator density/boron coefficient from lattice physics | I.1.3 |
| `M_FUEL`, `M_COOLANT` | 9.0×10⁴ kg, 1.0×10⁵ kg | CALIBRATED | Lumped in-core fuel/coolant masses sized for τ_fuel ≈ 3.5 s, τ_cool ≈ 5.4 s | `config.py` comment block (generic 4-loop PWR order of magnitude) | Component-resolved core model | I.1.4a-b |
| `F_Q_HOT_CHANNEL` | 2.5 | EMPIRICAL | Hot-channel peaking applied in the DNBR denominator | APPROXIMATION: representative 17×17 design value | Core-follow peaking from a 3-D flux map | — (DNBR is a KPI with a validity domain; no guide entry) |
| `physics/thermal_hydraulics.py::leading constant calibrated` | 1.0 (from 0.23) | CALIBRATED | Simplified Tong W-3 leading constant absorbing omitted shape/grid/axial factors → limiting-rod DNBR ≈ 1.65 at rated | APPROXIMATION in-code; Tong 1967 form | Full W-3 with F_shape, F_grid, F_asy, heated-length correction | — (DNBR is a KPI; validity-domain label on the card) |
| `DECAY_HEAT_A`, `DECAY_HEAT_ALPHA` | (0.0662, 0.0177, 0.0018), (0.2, 0.4, 0.6) | EMPIRICAL | Project 3-term finite-irradiation decay-heat fit used by scenarios and the decay-heat chart | APPROXIMATION: project power-law fit, not ANS-5.1; version-stamped in `DECAY_HEAT_FORMULA_VERSION` | ANS-5.1 / ORIGEN fission-product summation | — (no guide entry; chart caption labels it a project fit) |
| `ROD_WORTH_TOTAL_PCM`, `ROD_WORTH_SINGLE_MAX_PCM` | 10,000 pcm, 550 pcm | EMPIRICAL | Total rod-bank worth and most-reactive-rod worth (shutdown margin, S-curve) | APPROXIMATION: midrange of generic 4-loop envelope; NRC SRP 4.1 | Rod-worth from a bank-resolved core model | — (rod S-curve is a UI quantity, labelled approximate) |
| `SCRAM_WORTH_PCM`, `REA_WORTH_PCM`, `SCRAM_DROP_TIME_S`, `LOFA_FLOW_TAU_S`, `LOFA_NATCIRC_FRAC`, `BORON_DILUTION_RATE_PPM_PER_S` | 8000 pcm, 550 pcm, 2.2 s, 10 s, 0.05, 0.05 ppm/s | ILLUSTRATIVE | Fixed reference **scenario presets** (Decision 5): representative, not plant-specific; disclosed in the scenario UI | WCAP-16009, NRC SRP 15.x (envelopes only) | Plant-specific accident analysis inputs | — (scenario block, not an equation) |
| `PWR_DEFAULT_BORON_PPM` | 1200 ppm | CALIBRATED | Default critical boron at the BOC/HFP excess above | consistent with `RHO_EXCESS_BOC_PCM` | Critical-boron search at any state | I.1.7 |
| `LIVE_AUTO_KP_PCT`, `LIVE_AUTO_KI_PCT_PER_S` | 35 %/unit, 2.5 %/(s·unit) | ILLUSTRATIVE | Phase 8 Rod-AUTO PI gains (move the visible commanded rod only) | none — tuned for visible response | Controller design from loop transfer function | — (Live Plant control, labelled illustrative) |
| `LIVE_LEAK_RATE_FRAC_PER_H`, `LIVE_CHARGING_RATE_FRAC_PER_H`, `LIVE_SI_RATE_FRAC_PER_H` | 10, 5, 20 %/h | ILLUSTRATIVE | Phase 8 primary-inventory surrogate rates (leak / charging / SI) | none — illustrative | Pressurizer/RCS inventory ODE with real makeup curves | — (Live Plant surrogate, labelled illustrative) |
| `LIVE_INVENTORY_KNEE_FRAC`, `LIVE_INVENTORY_EPS_FLOOR` | 0.85, 0.25 | ILLUSTRATIVE | Phase 8 simplified heat-sink effectiveness knee/floor ε(M) | none — illustrative | Steam-generator inventory-dependent heat transfer model | — (Live Plant surrogate, labelled illustrative) |

PWR items deleted or already resolved (not live; no row needed): the outlet-temperature
efficiency correction (deleted Phase C), burnup-linear `RHO_BURNUP_PCM_PER_MWDTU`, the
per-cycle `BU_EOC_CALIBRATED`, the load-follow PI gains (`K_P/K_I_LOAD_FOLLOW`), pressurizer
slope (no live caller) — all deleted in Phase F or earlier with the machinery that used them.

---

## Helion — Step 10 / Trenta and the [H-15] ledger

| Symbol | Value | Kind | Target / role | Source | To replace | Chip |
|--------|-------|------|---------------|--------|------------|------|
| `HELION_C_TAU` | 2.5×10⁻⁵ s/m | CALIBRATED | [H-11] confinement prefactor | FaithfulHelionSpec §3.6 / Trenta τ_E | transport closure | [H-11] |
| `HELION_PROFILE_DENSITY` | 4.817 | CALIBRATED | Peak/line vs [H-4] volume average | Trenta §8 / Step 10 history | FRC equilibrium form factor | [H-2] [H-3] [H-4] |
| `HELION_PROFILE_FUSION` | 1.071 | CALIBRATED | [H-13] power multiplier (Cygnus band) | R1 Table 1 | Volume average of `n²⟨σv⟩` on profiles | [H-13] |
| `HELION_PROFILE_LENGTH` | 1.0 | EMPIRICAL | Racetrack length factor (unity at Trenta) | R1 §3 | Effective length from racetrack geometry | [H-13] |
| `HELION_F_MERGE_NOMINAL` | 0.9 | CALIBRATED | Merge-heating efficiency | Step 10 history (was 1.0) | MHD merge efficiency | [H-9] |
| `physics/helion/calibration.py::BACK-FIT, NOT SOURCED` | 2.0×10⁶ m/s | BACKFIT | Polaris-anchor merge speed for ~13 keV T_i (reference-only, test/report path; not a live slider default) | Comment in code | Score at the published merge speed | — (reference report only, not an equation in the guide) |
| `HELION_T_PREHEAT` | 1.0 keV | ANCHORED | Electron seed at merge = Trenta T_e | FaithfulHelionSpec §8 | Integrate T_e from preheat power | [H-9] |
| `HELION_Z_EFF_0` | 1.67 | ANCHORED | Initial Z_eff for the 50/50 D–He³ mix (bremsstrahlung) | derived from the locked fuel mix; label in `config.py` | Evolve Z_eff with He ash and impurity inventory | [H-10] |
| `HELION_E_CAP`, `HELION_ETA_DEC` | 5.0 MJ, 0.8 | ANCHORED | Capacitor energy per pulse and direct-conversion efficiency — **proprietary, not modeled**; Faithful locks; η_direct stays user-supplied | `config.py` proprietary-device note; HelionTwoModeSpec §3 | Disclosed device data | [H-15] |
| `CHARGED_FUSION_RECOVERY_COUPLING` | 1.0 | EMPIRICAL | Fraction of charged-fusion energy credited into the [H-15] recovery term | FaithfulHelionSpec §3.9 closure choice | Direct-conversion expansion model | [H-15] |
| `HELION_T_BURN_KEV`, `HELION_B_MAX_T`, `DPA_COIL_LIMIT` | 100 keV, 20 T, 10 dpa | ILLUSTRATIVE | Display-only Theoretical Limits labels | Legacy SPEC Part II | Drop or derive from pulse / materials | — (Theoretical Limits labels, not an equation) |
| `F_REP_DEFAULT_HZ`, `F_REP_CEILING_HZ` | 1 Hz, 10 Hz | ILLUSTRATIVE | L2 slider default and ceiling (not Helion-sourced) | HelionTwoModeSpec §3.2 | Thermal/capacitor duty limit | — (L2 slider bound, no equation) |
| `HELION_STABILITY_S_STAR_OVER_E_MAX`, `HELION_STABILITY_ELONGATION_MIN` | 3.0, 2.0 | EMPIRICAL | [H-16] tilt proxies | Belova / Tuszewski (spec R6) | Tilt-MHD eigenvalue | [H-16] |

---

## MSR — `[CAL]` vault tags

| Symbol | Value | Kind | Target / role | Source | To replace | Chip |
|--------|-------|------|---------------|--------|------------|------|
| `ALPHA_FUEL_MSR` | −8.0×10⁻⁵ /°C | CALIBRATED | Prompt fuel-salt temperature coeff | MSRSpec S2 `[CAL]` | Measured isothermal split | [M-5] |
| `ALPHA_GRAPH_MSR` | −3.0×10⁻⁵ /°C | CALIBRATED | Delayed graphite coeff | same | same | [M-6] |
| `TAU_STRIP_MSR` | 2000 s | CALIBRATED | Lumped Xe removal (worth ~−420 pcm) | `[CAL]`; not raw He-sparge 30–60 s | Two-region dissolved + graphite inventory | [M-9a-c] |
| `TAU_CORE_MSR` | 9.4 s | CALIBRATED | Fuel-in-core residence time at nominal flow | MARS/MSRE benchmark (S6); Δβ_circ closed-form check ≈ 204 vs 212 pcm | Transit time from hydraulics | [M-4] |
| `M_SALT_CORE_MSR`, `M_SALT_HX_MSR`, `M_GRAPH_MSR` | 3000, 1500, 3600 kg | CALIBRATED | Lumped node masses (graphite ≈ 3.5–3.8 t per S1; salt nodes sized to the thermal time constants) | MSRSpec S1/S7 | Component-resolved thermal model | [M-8a-c] |
| `MDOT_SALT_MSR`, `R_FG_MSR` | 142 kg/s, 1.5×10⁻⁵ °C/W | CALIBRATED | MDOT sized so rated core ΔT = P/(ṁ Cp) ≈ 28 °C; R_fg sets the fuel↔graphite lag | `config.py` comment (A3) | Loop hydraulics; graphite conduction model | [M-8a-c] |
| `P_RATED_MSR_TH` | 8 MWth | ANCHORED | MSRE rated thermal power | MSRSpec S1 | — | [M-8a-c] |
| `solvers/msr_short.py::calibrated criticality plug` | solved per state (dk/k) | CALIBRATED | `rho_bias` solved so the reference steady state is exactly critical (labelled “Calibrated criticality plug” on the chart); not a physical reactivity | MSRSpec `[M-7]` closure | Measured excess-reactivity budget | [M-7] |

---

## Tokamak — `[CAL]` vault tags and empirical limits

| Symbol | Value | Kind | Target / role | Source | To replace | Chip |
|--------|-------|------|---------------|--------|------------|------|
| `TOK_MACHINES` (`f_prof`) | ITER 1.25, SPARC 2.0 | CALIBRATED | Profile peaking → ~465 MW / Q~9.3 (ITER), Q~11 / 140 MW (SPARC) | `[CAL]` A1–A3, A6–A7, A12 | Profile average of `n²⟨σv⟩` | [T-2] |
| `TOK_MACHINES` (`A_wall`) | ITER 680 m², SPARC 60 m² | CALIBRATED | First-wall area for neutron wall loading | `[CAL]` S8 | Published wall area or [T-1] surface | [T-7] |
| `PROFILE_PEAKING_TOK` | 1.2 | CALIBRATED | Fallback peaking [T-7] | TokamakSpec [T-7] | Delete once every machine has `f_prof` | [T-7] |
| `RHO_STAR_HE_TOK` | 5.0 | CALIBRATED | `τ_He/τ_E` [T-9]/[T-15] ash retention | `[CAL]` | Measured ash confinement ratio | [T-9] |
| `ETA_AUX_TOK` | 0.40 | CALIBRATED | Heating wall-plug efficiency [T-16] | `[CAL]` S8 | Published aux-system efficiency | [T-16] |
| `BETA_N_LIMIT_TOK`, `Q95_MIN_TOK` | 2.8 %·m·T/MA, 2.0 | EMPIRICAL | Troyon β_N and q95 boundaries drawn on the operating map (diagnostic, imposed — not solved) | TokamakSpec S5 | MHD stability calculation | [T-4] |

Greenwald density [T-3] uses the published Greenwald scaling `n_G = I_p/(π a²)`; it is a
transcribed empirical law (see Published fits), not a project back-fit.

---

## Published fits (transcribed — not project back-fits)

| Law | Where | Note |
|-----|-------|------|
| Keepin 6-group β, λ | `config` / kinetics | Published delayed-neutron data |
| Bosch–Hale ⟨σv⟩ | Helion [H-12], Tokamak [T-6] | Bosch & Hale 1992 Table IV |
| IPB98(y,2) | Tokamak [T-8] | ITER physics basis confinement scaling |
| Greenwald density limit | Tokamak [T-3] | Greenwald 2002 scaling |
| Tong W-3 (simplified) | `physics/thermal_hydraulics.dnbr` | Form transcribed; its **leading constant** is the CALIBRATED row above |
| IAPWS-IF97 linear T_sat | `t_sat_psia` | Two-point fit — EMPIRICAL local |

---

## In-app disclosure map (R6.2 + Phase F)

Chips live in `ui/equations_guide.py` → `CALIBRATION_CHIPS` (rendered under the equation
head). Entries for equations whose model is documented but not exposed in the UI carry a
**“documented model — not exposed in UI”** chip (`NOT_EXPOSED_NOTES`). The **Chip** column
above is the authoritative map; `tests/test_phase_f_derivations.py` enforces it.
