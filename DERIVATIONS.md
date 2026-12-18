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
3. every `path::marker` row must find its marker, and **every number in its Value cell (integers
   included, unit scalings allowed) must be a literal of the marker's own statement** (smallest enclosing
   AST statement) — not merely somewhere in the file;
4. every row with a **Chip** column label must have a chip for that equation in
   `ui/equations_guide.py::CALIBRATION_CHIPS` that names the symbol. Rows with `—` in the
   Chip column have **no equation-guide entry** (the quantity is a KPI/scenario/UI
   parameter); the reason is in the Role column.

5. **value level:** every config symbol named in a row must have its actual value(s) present in the
   row's Value cell (unit scalings such as pcm ↔ Δk/k, % ↔ fraction, min ↔ s allowed); the dict-valued
   `TOK_MACHINES` rows are checked key by key (`f_prof`, `A_wall` per machine); scenario durations are
   compared with `scenarios.library.SCENARIOS`.

**Scanner scope (honest limits).** Automatic *discovery* of un-registered calibrations covers only
the config / `physics/constants.py` vault (the labels above). Inline literals in model code are
registered by hand as `path::marker` rows (efficiency exponent, pressurizer slope, Doppler/MTC
clamps, flux shape, scenario durations, KPI warning/limit bands); a **new** inline literal is not found
automatically — the marker rows only guarantee that the registered ones still exist and match. Equation-guide
chips exist only for rows whose Chip column names an equation; **Live Plant (Phase 8) values have no
equation-guide chip** (they implement no new equation) — they are registered here as ILLUSTRATIVE and disclosed
on the Live Plant page, not in the equations guide.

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
| `physics/thermal_hydraulics.py::q_dnb_norm = (` | 1.0 | CALIBRATED | Simplified Tong W-3 leading constant (was 0.23 before calibration) absorbing omitted shape/grid/axial factors → limiting-rod DNBR ≈ 1.65 at rated | APPROXIMATION in-code; Tong 1967 form | Full W-3 with F_shape, F_grid, F_asy, heated-length correction | — (DNBR is a KPI; validity-domain label on the card) |
| `DECAY_HEAT_A`, `DECAY_HEAT_ALPHA` | (0.0662, 0.0177, 0.0018), (0.2, 0.4, 0.6) | EMPIRICAL | Project 3-term finite-irradiation decay-heat fit used by scenarios and the decay-heat chart | APPROXIMATION: project power-law fit, not ANS-5.1; version-stamped in `DECAY_HEAT_FORMULA_VERSION` | ANS-5.1 / ORIGEN fission-product summation | — (no guide entry; chart caption labels it a project fit) |
| `ROD_WORTH_TOTAL_PCM`, `ROD_WORTH_SINGLE_MAX_PCM` | 10,000 pcm, 550 pcm | EMPIRICAL | Total rod-bank worth and most-reactive-rod worth (shutdown margin, S-curve) | APPROXIMATION: midrange of generic 4-loop envelope; NRC SRP 4.1 | Rod-worth from a bank-resolved core model | — (rod S-curve is a UI quantity, labelled approximate) |
| `SCRAM_WORTH_PCM`, `REA_WORTH_PCM`, `SCRAM_DROP_TIME_S`, `LOFA_FLOW_TAU_S`, `LOFA_NATCIRC_FRAC`, `BORON_DILUTION_RATE_PPM_PER_S` | 8000 pcm, 550 pcm, 2.2 s, 10 s, 0.05, 0.05 ppm/s | ILLUSTRATIVE | Fixed reference **scenario presets** (Decision 5): representative, not plant-specific; disclosed in the scenario UI | WCAP-16009, NRC SRP 15.x (envelopes only) | Plant-specific accident analysis inputs | — (scenario block, not an equation) |
| `PWR_DEFAULT_BORON_PPM` | 1200 ppm | CALIBRATED | Default critical boron at the BOC/HFP excess above | consistent with `RHO_EXCESS_BOC_PCM` | Critical-boron search at any state | I.1.7 |
| `LIVE_AUTO_KP_PCT`, `LIVE_AUTO_KI_PCT_PER_S` | 35 %/unit, 2.5 %/(s·unit) | ILLUSTRATIVE | Phase 8 Rod-AUTO PI gains (move the visible commanded rod only) | none — tuned for visible response | Controller design from loop transfer function | — (Live Plant control, labelled illustrative) |
| `LIVE_LEAK_RATE_FRAC_PER_H`, `LIVE_CHARGING_RATE_FRAC_PER_H`, `LIVE_SI_RATE_FRAC_PER_H` | 10, 5, 20 %/h | ILLUSTRATIVE | Phase 8 primary-inventory surrogate rates (leak / charging / SI) | none — illustrative | Pressurizer/RCS inventory ODE with real makeup curves | — (Live Plant surrogate, labelled illustrative) |
| `LIVE_INVENTORY_KNEE_FRAC`, `LIVE_INVENTORY_EPS_FLOOR` | 0.85, 0.25 | ILLUSTRATIVE | Phase 8 simplified heat-sink effectiveness knee/floor ε(M) | none — illustrative | Steam-generator inventory-dependent heat transfer model | — (Live Plant surrogate, labelled illustrative) |
| `SCRAM_TRIP_TIME_S`, `REA_EJECT_TIME_S`, `REA_EVENT_TIME_S`, `LOFA_EVENT_TIME_S`, `BORON_EVENT_TIME_S` | 0 s, 0.1 s, 10 s, 5 s, 10 s | ILLUSTRATIVE | Scenario event timing (SCRAM trip, rod-ejection travel, REA / LOFA / boron-dilution onset) | none — scenario design choices | Plant-specific event timelines | — (scenario parameters, not an equation) |
| `BORON_DILUTION_FLOOR_PPM` | 0 ppm | ILLUSTRATIVE | Lower bound of the boron-dilution ramp | none — scenario design choice | Plant chemistry limit | — (scenario parameter, not an equation) |
| `SBO_EVENT_TIME_S`, `SBO_HEATSINK_DERATE_FRAC`, `SBO_DURATION_S`, `SBO_SG_DRYOUT_TAU_S` | 10 s, 0.1, 3600 s, 1800 s | ILLUSTRATIVE | Station-blackout onset, residual heat-sink fraction, run length and steam-generator dry-out time constant | none — scenario design choices | Plant-specific SBO analysis | — (scenario parameters, not an equation) |
| `scenarios/library.py::name="scram"` | 300 s | ILLUSTRATIVE | SCRAM run duration (`duration_s` in its `Scenario(...)`) | none — chosen to show the transient to its end state | Per-analysis run length | — (scenario parameter, not an equation) |
| `scenarios/library.py::name="rod_ejection"` | 60 s | ILLUSTRATIVE | Rod-ejection run duration | none — scenario design choice | Per-analysis run length | — (scenario parameter, not an equation) |
| `scenarios/library.py::name="lofa"` | 300 s | ILLUSTRATIVE | LOFA run duration | none — scenario design choice | Per-analysis run length | — (scenario parameter, not an equation) |
| `scenarios/library.py::name="boron_dilution"` | 600 s | ILLUSTRATIVE | Boron-dilution run duration (SBO uses `SBO_DURATION_S` above) | none — scenario design choice | Per-analysis run length | — (scenario parameter, not an equation) |
| `LIVE_LOAD_MIN_PCT`, `LIVE_LOAD_MAX_PCT`, `LIVE_LOAD_RAMP_PCT_PER_MIN` | 0 %, 110 %, 5 %/min | ILLUSTRATIVE | Phase 8 Live Plant load-demand clamp and actual load ramp rate | none — teaching actuator limits | Plant grid-code ramp limits | — (Live Plant actuator, not an equation) |
| `LIVE_ROD_RATE_PCT_PER_S`, `LIVE_AUTO_SLEW_SMOOTH_PCT` | 5 %/s, 0.2 % | ILLUSTRATIVE | Phase 8 rod travel-rate limit and the smoothing scale of the AUTO slew limiter | none — teaching actuator limits | Rod-drive design speed | — (Live Plant actuator, not an equation) |
| `LIVE_BORON_RATE_PPM_PER_MIN`, `LIVE_BORON_MIN_PPM`, `LIVE_BORON_MAX_PPM` | 10 ppm/min, 0 ppm, 2000 ppm | ILLUSTRATIVE | Phase 8 boron dilution/boration rate and the allowed concentration band | none — teaching actuator limits | CVCS design rates | — (Live Plant actuator, not an equation) |
| `LIVE_PUMP_TRIP_TAU_S`, `LIVE_PUMP_RESTART_TAU_S`, `LIVE_PUMP_NATCIRC_FRAC` | 10 s, 5 s, 0.05 | ILLUSTRATIVE | Phase 8 pump coast-down / restart time constants and natural-circulation flow floor | none — teaching actuator limits (trip τ shares the LOFA value) | RCP inertia and loop hydraulics | — (Live Plant actuator, not an equation) |
| `LIVE_LOW_FLOW_ALARM_FRAC` | 0.8 of rated flow | ILLUSTRATIVE | Phase 8 low primary-flow alarm crossing (an operator alert, not a protection setpoint) | none — teaching alarm level | Plant protection setpoints | — (Live Plant alarm, not an equation) |
| `LIVE_HERO_POWER_YMAX_PCT`, `LIVE_ACTION_HOLD_WINDOW_S` | 100 %, 30 s | ILLUSTRATIVE | Phase 8 hero-chart frame ceiling and the operator-action hold window | none — display / interaction choices | — | — (Live Plant display, not an equation) |
| `models/pwr/efficiency.py::flow_frac) ** 0.3` | exponent 0.3 | EMPIRICAL | η_SG flow correction in the live MWe: (ṁ/ṁ_rated)^0.3 (Eq I.2.5c) | SPEC Eq I.2.5c (as written) | Heat-exchanger performance curve | I.2.5a-c |
| `models/pwr/efficiency.py::0.01 * (float(T_cool_avg_C)` | 0.01 MPa/°C slope (≈10 kPa/°C) | ILLUSTRATIVE | Pressurizer pressure readout slope about the 2250 psia anchor — live and rendered as the “Pressurizer pressure · passive” KPI (APPROXIMATION, display only) | none — soft teaching slope | Pressurizer level/spray model | — (display-only KPI, no equation-guide entry) |
| `models/pwr/kinetics.py::np.maximum(T_fuel_C + 273.15, 400.0)` | 400 K | APPROXIMATION | Low-temperature guard on the Doppler coefficient α_D ∝ 1/√T | NUREG/CR-6665 (qualitative) | SPEC-constant α_D | I.1.2 |
| `models/pwr/kinetics.py::pu_factor = 1.0 + 0.12` | 0.12 per cycle (12 %) | APPROXIMATION | Burnup (Pu-239) correction `0.12·BU/BU_EOC` on α_D (SPEC A5 override) | NUREG/CR-6665 (qualitative) | SPEC-constant α_D | I.1.2 |
| `models/pwr/kinetics.py::_A_EOC = -40.0` | −40 pcm/°C | APPROXIMATION | Moderator coefficient at 0 ppm boron (boron-linear α_MTC; SPEC A5 override) | NUREG-1430 §4.3 (qualitative) | SPEC-constant α_MTC | I.1.3 |
| `models/pwr/kinetics.py::alpha_T = -0.02` | −0.02 pcm/°C² | APPROXIMATION | Moderator density (temperature) correction to α_MTC | NUREG-1430 §4.3 (qualitative) | SPEC-constant α_MTC | I.1.3 |
| `models/pwr/kinetics.py::np.clip(alpha_B + alpha_T, -50.0, 5.0)` | clip [−50, +5] pcm/°C | APPROXIMATION | Physical clamp on α_MTC | NUREG-1430 §4.3 (qualitative) | SPEC-constant α_MTC | I.1.3 |
| `models/pwr/flux_shape.py::_LAMBDA_ROD_M` | 1.0 m | ILLUSTRATIVE | Axial flux-shape teaching chart: rod-depression length (bare cosine) — APPROXIMATION, not a SPEC equation | none — illustrative | Nodal diffusion solve | — (teaching chart, no equation-guide entry) |
| `models/pwr/flux_shape.py::_MIGRATION_M` | 0.075 m | ILLUSTRATIVE | Axial flux-shape teaching chart: migration smoothing length | none — illustrative | Nodal diffusion solve | — (teaching chart, no equation-guide entry) |
| `DNBR_LIMIT` | 1.3 | ANCHORED | DNBR SAFDL: the DNBR card's **warn** line (trip is the physical DNB at 1.0 below) | SPEC / `physics/constants.py` acceptance value | Plant-specific SAFDL | — (KPI card limit; no equation-guide entry) |
| `ui/kpi_card.py::limit=1.0,  # physical DNB trip` | 1.0 | ANCHORED | DNBR card **trip** at physical DNB | W-3 definition (DNBR = 1 is DNB) | — | — (KPI card limit; no equation-guide entry) |
| `FUEL_CENTERLINE_TEMP_LIMIT_C` | 1800 °C | ANCHORED | Fuel-centerline card **trip** (warn at ×0.9 below) | SPEC acceptance value | Fuel-performance code limit | — (KPI card limit; no equation-guide entry) |
| `ui/kpi_card.py::warning_threshold=FUEL_CENTERLINE_TEMP_LIMIT_C * 0.9` | 0.9 | ILLUSTRATIVE | Centerline warn fraction of the limit | none — project UI band | Plant setpoints | — (KPI card band; no equation-guide entry) |
| `FUEL_MELT_TEMP_C`, `SAT_TEMP_PRIMARY_C` | 2840 °C, 344 °C | ANCHORED | Fuel-melt reference (Fuel temperature cards) and T_sat at 2250 psia (Coolant temperature cards) | SPEC / `physics/constants.py` | Burnup-dependent melt, pressure-dependent T_sat | — (KPI card limits; no equation-guide entry) |
| `XENON_PEAK_POISON_PCM` | 5000 pcm | ILLUSTRATIVE | Upper edge of the Xe worth band on the Xenon KPI (project envelope; post-shutdown peak ≈ −4754 pcm) | none — illustrative band | Plant xenon-override analysis | — (KPI card band; no equation-guide entry) |
| `ui/transient.py::warning_threshold=-2800.0` | −2800 pcm | ILLUSTRATIVE | Xenon-worth card warn level (higher-is-safer) | none — project UI band | Plant analysis | — (KPI card band; no equation-guide entry) |
| `ui/transient.py::"Fuel average temp"` | 0.9 | ILLUSTRATIVE | Snapshot fuel-average card warn = 0.9 × `FUEL_MELT_TEMP_C` | none — project UI band | Plant setpoints | — (KPI card band; no equation-guide entry) |
| `ui/transient.py::warning_threshold=SAT_TEMP_PRIMARY_C - 15.0` | 15 °C | ILLUSTRATIVE | Snapshot coolant-average card warn = T_sat − 15 °C | none — project UI band | Plant setpoints | — (KPI card band; no equation-guide entry) |
| `ui/pwr_live.py::label="Total Thermal Power"` | 100 % | ILLUSTRATIVE | Live hero power card: rated reference (no safety trip) | none — display reference | — | — (Live Plant KPI; no equation-guide entry) |
| `ui/pwr_live.py::label="Fuel Temperature"` | 0.9 | ILLUSTRATIVE | Live fuel card warn = 0.9 × `FUEL_MELT_TEMP_C`; limit = melt reference | none — project UI band | Plant setpoints | — (Live Plant KPI; no equation-guide entry) |
| `ui/pwr_live.py::label="Coolant Temperature"` | 15 °C | ILLUSTRATIVE | Live coolant card warn = T_sat − 15 °C; limit = T_sat | none — project UI band | Plant setpoints | — (Live Plant KPI; no equation-guide entry) |
| `ui/pwr_live.py::label="Coolant Flow"` | 20 % | ILLUSTRATIVE | Live flow card severe-low trip 20 % of rated; warn from `LIVE_LOW_FLOW_ALARM_FRAC` | none — teaching alarm level | Plant protection setpoints | — (Live Plant KPI; no equation-guide entry) |
| `ui/pwr_live.py::label="Primary Inventory"` | 50 % | ILLUSTRATIVE | Live inventory card trip at 50 % of nominal; warn at `LIVE_INVENTORY_KNEE_FRAC` | none — teaching alarm level | Plant protection setpoints | — (Live Plant KPI; no equation-guide entry) |
| `ui/kpi_card.py::REACTIVITY_TRIP_PCM = 497.5` | +497.5 pcm | ILLUSTRATIVE | Net-ρ / k_eff Decision-3 band: TRIP above (exclusive: ρ = 497.5 is WARNING) | RRepair Decision 3 (project UI band, not a plant setpoint) | Plant criticality limits | — (KPI band; no equation-guide entry) |
| `ui/kpi_card.py::REACTIVITY_WARN_PCM = 200.0` | +200 pcm | ILLUSTRATIVE | Decision-3 WARNING above (exclusive: ρ = 200 is NORMAL) | RRepair Decision 3 | Plant criticality limits | — (KPI band; no equation-guide entry) |
| `ui/kpi_card.py::REACTIVITY_SUBCRITICAL_PCM = -200.0` | −200 pcm | ILLUSTRATIVE | Decision-3 NORMAL down to (inclusive) −200; SUBCRITICAL below | RRepair Decision 3 | Plant criticality limits | — (KPI band; no equation-guide entry) |
| `ui/kpi_card.py::REACTIVITY_SHUTDOWN_PCM = -1000.0` | −1000 pcm | ILLUSTRATIVE | Decision-3 SHUTDOWN at or below (inclusive) −1000; never WARNING/TRIP | RRepair Decision 3 | Plant shutdown-margin limits | — (KPI band; no equation-guide entry) |

PWR items deleted or already resolved (not live; no row needed): the outlet-temperature
efficiency correction (deleted Phase C), burnup-linear `RHO_BURNUP_PCM_PER_MWDTU`, the
per-cycle `BU_EOC_CALIBRATED`, and the load-follow PI gains (`K_P/K_I_LOAD_FOLLOW`) — all
deleted in Phase F or earlier with the machinery that used them. The **pressurizer slope is
live and rendered** (the “Pressurizer pressure · passive” KPI) and is registered above.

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
| `F_REP_DEFAULT_HZ`, `F_REP_CEILING_HZ` | 1 Hz, 10 Hz | ILLUSTRATIVE | Declared-only f_rep lever bounds (the exhibit shows exactly three levers; f_rep is not on the page; not Helion-sourced) | HelionTwoModeSpec §3.2 | Thermal/capacitor duty limit | — (declared lever bound, not exposed; no equation) |
| `HELION_STABILITY_S_STAR_OVER_E_MAX`, `HELION_STABILITY_ELONGATION_MIN` | 3.0, 2.0 | EMPIRICAL | [H-16] tilt proxies | Belova / Tuszewski (spec R6) | Tilt-MHD eigenvalue | [H-16] |
| `HELION_SYS_OVERHEAD_MAGNET_MW`, `HELION_SYS_OVERHEAD_CONTROLS_MW`, `HELION_SYS_OVERHEAD_GRID_MW`, `HELION_P_PARASITIC_W` | 0.5, 0.1, 0.05 MW; sum 6.5×10⁵ W | ILLUSTRATIVE | Plant-overhead placeholders, **not displayed anywhere on the live page**: they feed only `HELION_P_PARASITIC_W` for system-level accounting when a caller sets `parasitic_active=True` (no live UI caller) and unread session-state defaults; no live consumer shows a number from them (not Helion-sourced) | none — placeholders | Engineering design data | — (not displayed; no equation-guide entry) |
| `ETA_CIRCUIT_MAX`, `ETA_CIRCUIT_SLIDER_MAX`, `ETA_CIRCUIT_DEFAULT`, `ETA_CIRCUIT_FLOOR` | 0.95, 0.975, 0, 0 | ANCHORED | η_circuit: demonstrated-physics ceiling (S10 “>95 %”) used for the beyond-demonstrated message; Exploration slider bound (a hair past it); Faithful lock 0; slider floor 0 | Helion About page (S10); HelionTwoModeSpec §3 | Demonstrated hardware limits | [H-15] |
| `ETA_RECOVER_CEILING`, `TI_TE_RATIO_CEILING` | 0.95, 10 | ILLUSTRATIVE | Exploration slider ceilings for η_recover (L1) and T_i/T_e (L3) — claimed, not demonstrated | HelionTwoModeSpec §3; Kirtley & Milroy assumption | Demonstrated hardware limits | — (Exploration slider bounds, no equation) |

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
| `TOK_MACHINES` (`f_prof`) | ITER 1.25, SPARC 2.0 | CALIBRATED | Profile peaking → ~465 MW / Q~9.3 (ITER), Q~11 / 140 MW (SPARC) | `[CAL]` A1–A3, A6–A7, A12 | Profile average of `n²⟨σv⟩` | [T-7] |
| `TOK_MACHINES` (`A_wall`) | ITER 680 m², SPARC 60 m² | CALIBRATED | First-wall area datum stored on the machine record; **consumed by no live computation** (neutron wall loading [T-17..20] is not implemented, so no displayed number depends on it) | `[CAL]` S8 | Published wall area or [T-1] surface | [T-1] |
| `PROFILE_PEAKING_TOK` | 1.2 | CALIBRATED | Fallback peaking [T-7] | TokamakSpec [T-7] | Delete once every machine has `f_prof` | [T-7] |
| `RHO_STAR_HE_TOK` | 5.0 | CALIBRATED | `τ_He/τ_E` [T-9]/[T-15] ash retention | `[CAL]` | Measured ash confinement ratio | [T-9] |
| `ETA_AUX_TOK` | 0.40 | CALIBRATED | Heating wall-plug efficiency [T-16] | `[CAL]` S8 | Published aux-system efficiency | [T-16] |
| `BETA_N_LIMIT_TOK` | 2.8 %·m·T/MA | EMPIRICAL | Troyon β_N boundary drawn on the operating map (diagnostic, imposed — not solved) | TokamakSpec S5 | MHD stability calculation | [T-4] |
| `Q95_MIN_TOK` | 2.0 | EMPIRICAL | Minimum safe q95 boundary (diagnostic, imposed — not solved) | TokamakSpec S5 | MHD stability calculation | [T-5] |
| `TOK_UPTIME_FRACTION`, `CF_TARGET_TOK` | 0.75, 0.75 | ILLUSTRATIVE | Flat-top duty fraction; Compare capacity-factor seed = uptime (availability 1) | none — hypothetical duty cycle | Operating history | [T-16] |
| `ui/tokamak_dashboard.py::"Density limit"` | warn 0.85, trip 1.0 | ILLUSTRATIVE | Greenwald-fraction card: WARNING at ≥ 0.85, TRIP at ≥ 1.0 (inclusive) | none — project UI band | Machine-specific margins | — (KPI card band, not an equation) |
| `ui/tokamak_dashboard.py::"Pressure limit"` | warn 0.8, trip 1.0 | ILLUSTRATIVE | Troyon-fraction card: WARNING at ≥ 0.8, TRIP at ≥ 1.0 (inclusive) | none — project UI band | Machine-specific margins | — (KPI card band, not an equation) |
| `ui/tokamak_dashboard.py::"Safety factor"` | warn 2.5 | ILLUSTRATIVE | q95 card: WARNING at ≤ 2.5 (trip is `Q95_MIN_TOK`, higher is safer, inclusive) | none — project UI band | Machine-specific margins | — (KPI card band, not an equation) |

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
