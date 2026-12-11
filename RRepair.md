# NUCLEARTWIN — R-Series Repair Brief for Cursor

**Repo:** TylerNelson046/nuclear-twin  
**Starting point:** `51e0836ded5016c1781a20bfed7ef6bf5a8038cb` (`phase-r6`)  
**Branches at audit:** `main == production == 51e0836`  
**Independent suite baseline:** 1,026 passed, 0 failed, 3 xfailed, 0 xpassed, 8,092 warnings  
**Audit verdict:** Step 0/R1/R2/R4/R5/R6 Partial; R3 Fail. No phase is a clean gate pass.

This brief repairs the R-series audit findings. **Phase 8 and Phase 9 are out of scope. Do not start them, stub them, or prepare code for them beyond preserving existing seams.**

---

## 0. Non-negotiable working rules

1. **One repair phase at a time.** Finish the assigned phase, STOP, and report. Do not start the next phase until Tyler approves the gate.
2. **Failing tests first.** For every behavior repair, first write a test that exercises the real production path and run it against the old code. Record the exact failure. Then fix the code and show the same test passing. A test that passes on both old and fixed code is no evidence.
3. **No tautological tests.** Do not clamp inside the test, pass `status_override` to prove status logic, call single-machine code to prove Compare, assert only a constant to prove a model, or use string presence as a substitute for behavior. Label/layout tests are separate from physics/logic tests.
4. **Physics changes need an approved diff before writing.** Where this brief says “approved diff first,” present the diagnosis, proposed diff, constants/bounds and their provenance, and before/after values. STOP for Tyler's approval.
5. **No display masks.** Do not cap, clamp, recolor, rename, or hide an absurd result to make it look fixed. Either model it honestly, label it outside validity, or stop and report.
6. **No invented sources or thresholds.** A numeric source claim needs an exact page/table/figure or stable primary URL. Project/illustrative bands must be labelled as such.
7. **Commit per step**, not one commit per phase. Format: `repair-<phase> step-<phase>.<n>: <description>`.
8. **Annotated tag per approved phase:** `repair-a`, `repair-b`, etc. The tag message must contain suite count, failing-before/passing-after tests, live checks, and unresolved items. No gate, no tag.
9. **Gate evidence lives in the repo.** Add `docs/gates/repair-<phase>.md` with the checklist, exact values, test names, old failures, new passes, live-app checks, and decisions made.
10. After Tyler approves a phase gate, fast-forward `main` to `production` and push branches/tags if Tyler asks for a push. Do not assume approval from a green suite.
11. Docs stay truthful in the same phase as the change. Do not claim “trust every number,” “complete,” or “excised” unless the gate evidence proves it.
12. If a premise in this brief does not reproduce against the live tree, STOP that step and report the evidence. Do not improvise around it.

---

## 1. Locked product/physics decisions

These decisions are settled for this repair campaign. Do not relitigate them inside code or tests.

### Decision 1 — DNBR: validity domain, not a new CHF correlation

- Do **not** implement a new CHF correlation in this campaign.
- Keep the existing simplified W-3-like approximation only inside an explicit single-phase project validity domain.
- Outside that domain, render **N/A — outside DNBR validity** with the reason. At minimum, DNBR is N/A when flow is zero, total heat is zero, predicted outlet is at/above saturation, or quality/inputs are outside the stated domain.
- Use actual flow and total fission + decay heat.
- Do not cap the value at 10 to hide it. A margin bar may saturate visually, but the printed valid value must be the computed value.
- Cursor must present the proposed domain bounds and provenance in the approved-diff step. If a bound is a conservative project envelope rather than correlation validation, label it exactly that way.

### Decision 2 — PWR zero/low flow: no valid steady state

- Do **not** build a new zero-flow transient model in this campaign.
- When commanded power/flow has no valid single-phase steady state — including zero forced flow at positive power or predicted outlet at/above saturation — show a visible invalid-domain banner and do not present algebraic steady-state KPIs or the slider ODE as ordinary results.
- Inputs and Restore remain available. Explain that heat-up is a transient problem, not a steady operating point.
- Zero commanded power may still show the zero-power snapshot.
- Reduced-power/reduced-flow combinations that remain inside the domain must still work.

### Decision 3 — Reactivity status: explicit states

Use these illustrative UI bands, labelled as project UI bands rather than plant setpoints:

- `rho > +497.5 pcm`: **TRIP**
- `+200 < rho <= +497.5 pcm`: **WARNING**
- `-200 <= rho <= +200 pcm`: **NORMAL**
- `-1000 < rho < -200 pcm`: **SUBCRITICAL**
- `rho <= -1000 pcm`: **SHUTDOWN**

k-effective uses the same state. Do not call deep negative reactivity NORMAL and do not call the old one-sided function two-sided.

### Decision 4 — Electrical output: informational

- Electrical power has **no safety badge**.
- Show value, unit, nameplate/rated reference, and percent of reference.
- Above nameplate may say “above nameplate,” but not NORMAL/TRIP.
- MSR rated electric at η is independent of current `power_frac`.
- Card architecture must support informational cards without forcing a safety status.

### Decision 5 — Scenarios: fixed reference presets, disclosed

- Keep fixed reference HFP scenario presets for reproducibility. Phase 8 will handle faults from a live state later.
- Disclose exact initial conditions on screen: power, boron, rods, flow, xenon/samarium basis, and any force-critical/calibration step.
- Snapshot and scenarios must use **one excess-reactivity calibration**. Cursor must diagnose which existing calibration is canonical and present an approved diff with before/after values before changing physics.
- Scenario KPIs, ledger, rod worth, coefficients, axial shape, DNBR, and centerline must all come from scenario state, actual end flow, and total heat where applicable.

### Decision 6 — Citations: exact source or honest project label

- Remove unsupported xenon “2500–5000+ pcm” and ANS-5.1-2014 provenance claims unless an exact source is found and approved.
- The xenon 5000 pcm bound may remain only as a labelled project/model envelope covering the computed −4,754.40 pcm peak.
- Decay heat must be described by its actual formula, assumptions, irradiation history, and calibration status. Remove the false “+20% band applied” claim.

### Decision 7 — Dead machinery: git history is the vault

- Delete function-dead lifetime/multi-pulse/fuel-cycle/breeding and other app-unreachable machinery after caller analysis, unless a live production caller is proven.
- Restore equations-guide entries only where they accurately describe live physics. Mark not-exposed machinery honestly or remove it; do not restore lifetime claims.

### Decision 8 — Helion faithful baseline

- Faithful beats ①–③ pin `eta_circuit = 0`, as config already requires.
- Exploration levers may move only the exploration/beat-④ accounting.
- Lever contributions must be isolated marginals, with η_circuit as its own lever.

---

## Phase A — Cache, visible regressions, and state integrity

### A1. Failing tests first

Write and run tests proving these old failures:

- Changing decay-heat coefficients/formula version does not change the scenario cache fingerprint at `51e0836`.
- Homepage PWR/FRC markdown contains a blank line inside the HTML block and renders raw `<p class="home-reactor-meta">` text.
- Compact PWR KPI grid suppresses honesty footers, including passive pressurizer text.
- SBO → MSR → PWR can leave scenario solution/charts under “Operating snapshot.”
- A forced snapshot/scenario failure can leave a previous solution unlabelled or expose raw error details.

Record failures in `docs/gates/repair-a.md` before production fixes.

### A2. Physics-versioned scenario cache

- Fix `cache/scenarios.py:60-83` so the fingerprint includes every input that can change a scenario solution: decay coefficients/formula version, relevant physics constants, solver settings, scenario definitions, and a deliberate physics/cache version or relevant source hash.
- Old caches must be ignored automatically. Do not commit cache files.
- Prove cached SBO no longer serves 544.65/539.38 °C when fresh HEAD physics gives about 513.50/509.05 °C, subject to later approved physics changes.
- Test cache invalidation by changing a relevant physics input/version in a temporary cache directory.

### A3. Homepage HTML

- Fix `ui/homepage.py:363-384` by building the card from non-empty parts or dedenting it. Never interpolate a possibly empty line into indented HTML.
- All four cards must render readable title, distinct subtitle/meta, power story, and description.
- Fix MSR subtitle duplication.

### A4. Visible honesty footers

- Stop compact mode from suppressing honesty-critical footers.
- Pressurizer label must visibly include “passive” or equivalent; passive/display-only explanation must not be tooltip-only.
- DNBR validity, η/nameplate/3400, centerline approximation, shutdown/subcritical, and xenon explanations must be visible where the card contract requires them.
- Test visible rendered nodes/text, not merely substrings in hidden HTML.

### A5. Switch state and error handling

- On reactor switch, either clear the full derived PWR scenario state or preserve it with its transient end-state label. Never plot a scenario under “Operating snapshot.”
- Add a placeholder/spinner before slow family rendering where Streamlit permits; do not claim the greyed-DOM artifact is fixed unless live QA proves it.
- Replace broad silent `Exception` handling with specific handling and visible, non-sensitive error states. A failed solve must not leave the previous solution looking current.
- Configure Streamlit error details so raw tracebacks/local paths do not render to users, while preserving developer logs.

### Phase A gate

- Every A1 test failed on old code and passes now.
- Full suite green; count/warnings explained.
- Live check: homepage all four cards, PWR footers/pressurizer, SBO fresh-cache values, SBO → MSR → PWR, forced failure state if safely reproducible.
- STOP and report. Do not start Phase B.

### A.6 — Independent audit residuals (before tag)

Independent audit of Phase A: **Partial**. Do **not** tag `repair-a` until A.6 gates and Tyler approve.

1. **Complete the scenario cache fingerprint.** Hash `config.py`, `cache/scenarios.py`, and every PWR model module used by scenarios, including kinetics, xenon, samarium, and rods. Tests must prove changes to `CP_FUEL`, `BETA_GROUPS`, and a kinetics source file invalidate the cache. The brief required every input that can change a scenario solution.
2. **Replace path-regex error sanitization** with a generic user-facing solve-failure message. Full exception details stay in developer logs only. Test `/Users`, `/home`, `/tmp`, `/opt`, and Windows path variants.
3. **Sync this brief** to the updated campaign brief, including **Appendix A** exact audit residual checklist.
4. **Clear `pwr_solve_failed` on family switch** and remove or specifically handle the silent centerline `Exception`.
5. **Correct `docs/gates/repair-a.md`:** final commit, final LOC **+1346/−95** before A.6, and warning count. Do not reassert unsupported ANS decay-heat provenance in the version string.

**A.6 gate:** failing tests first; Phase A tests + full suite green; STOP; no tag; no `main` fast-forward; no Phase B.

---

## Phase B — Card contract and status semantics

### B1. Failing tests first

Tests must fail on `51e0836` for:

- MSR default Net Electric 3.520 MWe reading TRIP.
- PWR electrical output at/below nameplate potentially TRIP and 1,688.5 MWe NORMAL.
- −23,537 pcm reading NORMAL.
- Hidden thresholds differing from printed thresholds.
- Boundary equality errors, including f_G 0.85, DNBR 1.30, q95, ignition/triple product where applicable.
- Compare PWR η using rated 3400 MWth while calling it operating efficiency.

### B2. Card architecture

- Add explicit card kinds: `safety`, `performance`, `informational`.
- Safety cards show value, unit, printed warning/trip thresholds, direction, and boundary inclusivity.
- Performance targets must not masquerade as safety limits.
- Informational cards have no safety badge.
- Forbid hidden status limits that differ from printed thresholds without printed explanation.
- Include Helion metrics in the contract.

### B3. Electrical and reactivity

- Implement Decisions 3 and 4 exactly.
- Test reactivity boundaries at +497.5, +200, −200, and −1000 pcm through the real status function, with no `status_override`.
- Test PWR/MSR electrical at 0/50/100/110% and η extremes. MSR rated reference must not scale with current power.

### B4. Threshold audit

Inventory every visible card across PWR, MSR, Tokamak, Helion, homepage, limits, and Compare in `docs/gates/repair-b.md`.

For each threshold, record:

- value and unit
- safety/performance/informational kind
- source, design target, or illustrative project band
- warning/trip boundaries
- whether the badge remains

Source, relabel, or remove badges for invented thresholds, including MSR 110/120%, heat-rise, β, circulation and xenon limits; PWR rod/xenon limits; Tokamak floors and Q warning. Align pressurizer status with stated PORV/trip setpoints or make it informational. Compare saturation with outlet/hot channel, not coolant average. Fuel average must not carry a melt safety badge as if it were peak fuel.

### B5. Bases and formatting

- One PWR power story everywhere: rated 3400 MWth, operating MWth, η, outlet correction, computed MWe, 1060 MWe nameplate.
- Compare must label rated versus operating denominators.
- Fix MSR MWth and 3.52 not “4,” k precision, negative zero, dimensionless units, triple-product unit, Theoretical Limits units, Helion power-density labels, and “not a gauge half” debris.

### Phase B gate

- Every-card checklist in repo.
- Boundary tests call real status functions.
- Live defaults and boundary checks for all families.
- STOP and report.

---

## Phase C — Validity domains, DNBR, and centerline

**Approved diff first for C2–C5.** Before writing production physics/presentation changes, present Tyler the diagnosis, domain bounds, provenance, proposed diff, and before/after table. STOP for approval.

### C1. Failing tests first

Tests must fail on old code for:

- 100% power / 0% flow showing ordinary calm KPIs and a 64.7× ODE excursion without invalid-domain banner.
- 100% power / 1% flow showing 4,247 °C fuel and −189,377 pcm NORMAL.
- Fixed 100% power, flow 100% → 10% DNBR rising 1.662 → 2.459.
- LOFA DNBR 10.00 NORMAL above saturation.
- Zero-power DNBR 1.670 NORMAL.
- SCRAM/SBO centerline below fuel average.
- Zero-power explainer claiming cold/dilute/large positive at −9,493 pcm.
- Boron = 0 and η above Carnot presenting ordinary NORMAL snapshot cards.
- MSR 0% flow showing unchanged core heat rise without banner/N/A.

### C2. PWR steady-state domain

Implement Decision 2. Domain checks happen before algebraic KPIs and slider ODE. The banner must state why the state is invalid and what would bring it back into domain. Do not clamp temperatures, reactivity, or power to make cards look sane.

### C3. DNBR validity

Implement Decision 1. DNBR uses actual flow and total heat. Default valid DNBR should remain about 1.67 unless the approved diff explains a change. Saturated, zero-flow, zero-heat, and LOFA end states must not read NORMAL.

### C4. Centerline coherence

- Label average-rod versus hot-rod/peaking honestly.
- In transients, use total-heat/stored-energy-consistent centerline or render N/A with reason.
- Valid centerline must never be below the corresponding fuel average.
- Compare “hottest” must use centerline or be renamed to the actual bases.

### C5. Other validity domains

- Zero-power explainer conditioned on actual sign, boron, rods, temperature, and clean-core poison basis. Defaults except power are about +4,901.9 pcm / k 1.05155; disturbed −9,493 pcm must not be called large positive.
- Prompt-supercritical/boron-zero and η-above-Carnot states get visible validity treatment, not calm NORMAL cards.
- MSR heat rise uses actual flow; no-flow is N/A/banner. State the ODE time base and frozen samarium limitation.
- Tokamak cold/hot extrapolation gets validity labels or N/A where the 0D model cannot support NORMAL badges.

### Phase C gate

- Approved diff recorded in `docs/gates/repair-c.md`.
- Domain table with exact bounds/provenance.
- Live checks at defaults, 0%/1%/10% flow, reduced power/flow valid case, zero power, boron zero, η above Carnot, MSR zero flow.
- STOP and report.

---

## Phase D — Scenario truth and provenance

### D1. Failing tests first

Tests must fail on old code for:

- Scenario preset/initial conditions not disclosed.
- Snapshot excess +15,200 pcm versus scenario +16,496.9 pcm.
- Ledger bars omitting void and not summing to Net.
- LOFA/SBO KPIs using rated flow or fission-only heat.
- Rod worth/coefficients/axial shape coming from sidebar instead of scenario state.
- SBO card flipping on solver-undershoot sign.
- Unsupported xenon/ANS claims and false +20% decay-band claim.

### D2. One calibration — approved diff first

Diagnose which excess calibration is canonical from config/spec/code. Present before/after snapshot and scenario values. STOP for Tyler's approval before changing physics.

### D3. Scenario state

Implement Decision 5:

- Visible fixed reference preset and exact initial conditions.
- One excess calibration.
- Complete ledger including void, or explicit zero/not-modelled term if that is the truth.
- Actual end flow, total heat, scenario rod/coefficients/axial/DNBR/centerline.
- Floor stored/displayed fission power consistently; DNBR validity depends on state, not solver-undershoot sign.
- Scenario windows labelled as chosen durations.

### D4. Decay heat and citations

- Fix or explicitly document early-time step/double-count, hidden one-year irradiation history, reversed fast/slow labels, stale config/SBO/MSR text, and unused constants.
- Implement Decision 6 for xenon and decay heat.
- Xenon test must run the model and verify peak/time/envelope/UI text, not only a constant.
- MSR bias test must verify figure traces over time, not only t=0 components.

### Phase D gate

- Fresh-cache values for all five scenarios.
- Ledger sums to Net within stated tolerance.
- Live run of SCRAM, Rod Ejection, LOFA, Boron Dilution, and SBO with sliders unchanged and presets visible.
- STOP and report.

---

## Phase E — Family coherence

### E1. Failing tests first

Tests must call actual production paths and fail on old code for:

- Tokamak Compare default SPARC collapse.
- Terminated Tokamak NORMAL temperature/confinement and rising burn chart.
- Tokamak Restore popping rather than writing explicit per-machine defaults.
- MSR Compare xenon absent while banner points to it.
- Helion η_circuit moving faithful Beat-3 Q_eng.
- Helion lever cards double-attributing circuit gain.
- Helion lever state resetting/T_i/T_e changing across switches.

### E2. Tokamak

- Compare applies per-machine fractions/refs for f_G, Z_eff, aux, current, field, and every shared control.
- Actual Compare defaults for ITER and SPARC must be coherent or explicitly outside validity.
- POPCON point visible or annotated off-range.
- Termination collapses or N/As temperature, confinement, ignition, and burn traces by trace identity, not fragile name substring.
- Restore writes explicit per-machine defaults.
- Fix legends, annotations, literal asterisks, “curve below,” SPARC 27.5 MWe precision, and boundary copy.

### E3. MSR

- Xenon card/traces in Compare or banner corrected.
- Self-regulation demo visibly updates without expander/state fragility where code can control it.
- Chart legends/axes readable; thorium remains visible.
- Cards use one time base; actual-flow heat rise and validity from Phase C remain intact.

### E4. Helion

Implement Decision 8:

- Faithful η_circuit pinned at 0.
- Isolated marginal lever contributions plus separate η_circuit lever; cards and chart reconcile.
- Demonstrated ceilings versus beyond-demonstrated slider range labelled.
- Calibrated anchor visible at headline density/Lawson surface, not only collapsed expander.
- η_recover/η_circuit shown as % if the cross-family convention is retained.
- Remove dangling repeat-this-pulse/year panel text and internal R7/spec leakage from user copy.
- Persist lever state in non-widget keys or otherwise prevent switch-away resets.

### Phase E gate

- Actual Compare defaults tested.
- Live ITER/SPARC/Compare/termination/Restore, MSR Compare/demo, Helion lever sweep.
- STOP and report.

---

## Phase F — Dead code, docs, derivations, polish, and final re-gate

### F1. Failing checks first

Record old-state evidence for:

- Function-dead modules and lifetime grep hits.
- Live “Transient/Lifetime view” and “Lifetime scale” text.
- Latent `NameError` at `ui/layout.py:314`.
- `sim_runner` importing `ui`.
- Missing derivations constants and chips.
- Slider ranges/steps not rendered.
- Tooltip focus sticking.
- Pytest-10 deprecation and lost MSR state pins.

### F2. Dead code and residue

Implement Decision 7:

- Caller/AST analysis from `app.py`, distinguishing production, test-only, and dead functions.
- Delete function-dead lifetime/multi-pulse/fuel-cycle/breeding, load-follow/zoom/sweep machinery and dead renderers unless a live caller is proven.
- Remove dead blurbs, assumptions, constants, KPI factories, and latent NameError.
- Fix layering so runners/physics do not import UI.
- Restore accurate live equations-guide entries; mark not-exposed entries honestly.
- Lifetime grep output must be listed and every remaining hit justified as historical, physical neutron lifetime, or intentional.

### F3. Derivations and chips

- Reconcile every live fitted, anchored, empirical, illustrative, or back-fit constant.
- At minimum address HELION_Z_EFF_0, solved MSR bias, MTC/Doppler, W-3 constant/F_q, scenario block, lumped masses, MSR MDOT/R_fg, E_cap/η_DEC/coupling, decay heat, Tokamak empirical limits, efficiency correction, K_XE/K_SM.
- Mark dead constants dead or delete them.
- Chip every live calibration at its equation; fix misplaced factors/chips.
- Add a grep-enforced reconciliation test that can fail when a labelled calibration is missing.

### F4. Docs and verification story

- Re-sync PROJECT_STATE, CLAUDE, cursorrules, PHYSICS_ORIENTATION, README, config comments, and NewAdditions status.
- Remove deleted-module references and wrong constants.
- Add the diagnostic → plan → R-series → independent audit → repair chain, with pushed-code verification and gate evidence links.
- Do not overclaim completeness.

### F5. Polish and test debt

- Every slider shows units, range, and step in label/caption or proven native rendering.
- Fix tooltip focus sticking and native-help policy; browser-verify.
- Chart legends, axes, clipping, ellipsis, auto-fit choices, and Compare labels reviewed live.
- Restore MSR 18-state layout/constants tests and other live invariants lost in R4.
- Fix pytest-10 fixtures, strict xfails where appropriate, warning filtering/scoping without hiding new warnings, stale config/comments, and diagnostic D5–D8 leftovers.
- Replace every tautological R gate test named in the audit.

### Phase F gate

- LOC/test-count/AST/lifetime-grep reconciliation in repo.
- Derivations reconciliation test passes and was shown failing before completion.
- Full suite green with warnings explained.
- Full live-app re-check, not only repaired items: homepage, PWR defaults/extremes/scenarios, MSR, Tokamak ITER/SPARC/Compare, Helion levers, Compare all, switching, Restore, tooltips.
- STOP and report. Phase 8 still requires Tyler's separate go.

---

## Required gate report format

Every phase report must state:

1. Starting and ending commits.
2. Steps completed and commit per step.
3. Tests that failed on old code, exact failure, and passing result now.
4. Full suite count, warnings, and count delta explained.
5. Live surfaces checked and exact values observed.
6. Physics diffs approved by Tyler, if any.
7. Files changed and LOC delta.
8. Decisions Cursor had to make that this brief did not specify.
9. Remaining defects and unverified surfaces, by name.
10. Whether the phase is actually a clean pass. A green suite alone is not a clean pass.

Do not bury partials. Do not call a phase complete because the code was written.

---

## Appendix A — Exact audit residual checklist

These items are part of the repair scope, not optional polish. Assign each item to the phase named below, record it in that phase's gate file, and clear it with a failing-before/passing-after test or live check. An item may be waived only by Tyler explicitly; Cursor may not silently drop it.

- **Phase B/C — PWR commanded-versus-operating mixed state:** P50 snapshot reactivity about +1,224 pcm while operating at 50%; rods at 50% retaining full-power temperatures while operating power is 0; boron-zero critical-search cap. Cards, temperatures, reactivity, and operating power must describe one state or the state must be labelled invalid/mixed with the reason.
- **Phase C — Efficiency correction:** diagnose the outlet-temperature correction sign, anchor, and lack of upper clamp. Present the mechanism and approved diff before changing it; add tests at cold, design, saturation, and above-Carnot states.
- **Phase D — Samarium provenance:** remove duplicate literals, replace the generic IAEA claim with an exact source or project label, and reconcile SPEC −1150 pcm versus model −937.19 pcm where that basis appears.
- **Phase E — MSR Δβ:** Compare must show each cycle's Δβ_circ line or state why it is omitted; fix the double-plus annotation; label circulation bias as a calibrated criticality plug; correct the stale `msr_short` ρ_net(0)=0 docstring.
- **Phase E — Helion residual test:** the former XPASS ledger test must not pass a 100% residual under a 105% tolerance. Replace it with a meaningful reconciliation test or remove the closing claim.
- **Phase E/F — Chart residuals:** rod-worth left margin, Compare auxiliary-heating MW label, Tokamak legend/annotation overlap, MSR legend/axis overlap, SPARC ticks, and chart auto-fit choices must be live-checked and recorded.
- **Phase F — Equations dead surfaces:** mark [M-22*] entries “documented model, not exposed in UI” or cut them; remove stale “tab” wording.
- **Phase F — Coverage losses:** restore tests for live `P_avg_net_W`, mirror-seam, waterfall reconciliation, shutdown margin, and temperature defect invariants. If a capability was intentionally deleted, record that deletion and its consequence in the gate file and docs.
- **Phase F — Diagnostic D5:** remove config reload on every rerun unless a measured need is documented; delete stale plant-year/load-following constants with no callers.
- **Phase F — Diagnostic D6:** fix stale comments, unused imports, deleted-module references in current docs/config, stale package entries, and dead info-blurb keys.
- **Phase F — Diagnostic D7:** scope/filter the 8,089 Bosch–Hale warnings so new warnings remain visible; do not globally suppress warnings.
- **Phase F — Diagnostic D8:** reconcile requirements Python header with `>=3.10`, remove unused Numba if still unimported, and justify or remove h5py's remaining use.
- **Phase F — Session reset:** provide a reachable full-session reset or record Tyler's explicit waiver. PWR Restore alone does not clear other-family state.
- **Phase F — Xfails:** make remaining xfails strict where the expected failure is deterministic, or explain why each cannot be strict.

Feature gaps are not repair errors: new MSR scenarios, Phase 8 live operation, and Phase 9 Helion 1D remain out of scope unless Tyler separately approves them.
