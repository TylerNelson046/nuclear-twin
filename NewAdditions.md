# NUCLEARTWIN — R-Series Cursor Brief (Plan of Attack execution)

**Repo:** TylerNelson046/nuclear-twin · **Working branch:** `production`
**Starting point:** HEAD `17e31b0` (tag `phase-7`). Suite baseline: **1119 passed, 3 xfailed, 1 xpassed, 0 failed**.
**Sources:** the Dec 8, 2026 full diagnostic and plan of attack (held by Tyler/Muse — this brief is self-contained; everything you need is below).

This brief executes the post-refinement repair campaign: Step 0 → R1 → R2 → R3 → R4 → R5 → R6.
**Phase 8 (Live Plant + fault injector) is NOT in this brief** *(status update: implemented later, see `RRepair.md` / `docs/PROJECT_STATE.md`)*.

---

## How we work (non-negotiable)

- **One phase at a time.** Finish a phase, STOP, and report. Do not start the next phase until Tyler approves the gate.
- **Commit at every step gate**, message format: `phase-r<N> step-<N.M>: <description>` (Step 0 uses `step-0: <description>`). In-step work may use `wip:` commits.
- **Tag at every phase completion:** `phase-r0`, `phase-r1`, … `phase-r6`. **No gate, no tag.**
- **After each phase's gate is approved and tagged:** fast-forward `main` to `production` (`git checkout main && git merge --ff-only production && git push origin main production --tags`). `main` always shows the latest verified state; `production` is the workshop.
- **Physics changes need an approved diff BEFORE writing.** Where a step says "approved diff first," present the diff plus the required before/after numbers and STOP. Do not apply until Tyler approves.
- **Never tune physics to match a document.** Live code + cited sources are ground truth; documents get corrected to match physics, never the reverse. (Precedent: Phase 6 β_eff — brief said ~380, code said 415.1, code won.)
- **Tests follow product for UI/labels only — never for physics values.** A physics test may not be edited to make a physics change pass. If a physics change breaks a physics test, STOP and report.
- **Docs stay truthful in the same commit range as the change:** `docs/PROJECT_STATE.md`, `CLAUDE.md`, `cursorrules.md` are re-synced whenever structure or counts change.
- **Suite count in every gate report**, with any count change explained test-by-test (deletions belong to deleted code; additions are named).
- Gate reports state: steps done, files changed (LOC delta), suite count, the phase's specific gate proofs (named per phase below), and every decision you had to make that this brief did not specify — flagged, not buried.

## Tyler's rulings (locked Dec 8, 2026 — do not relitigate)

1. **Branch story:** merge `production` → `main` (fast-forward), `main` becomes the default branch, phase work continues on `production` with a fast-forward of `main` at each phase gate.
2. **Xenon:** the documented envelope (2,500–3,500 pcm) is **stale**; the model's −4,754 pcm post-shutdown peak stands. Update the envelope documentation **with a cited source**. If you cannot find a citable source, STOP and report — do not invent one, and do not touch the model.
3. **Zero-power snapshot:** **explainer, no clamp.** The +3,534 pcm / k 1.037 cold snapshot is presented as-is with an honest explanation (cold, dilute-boron, BOC core judged with HFP-calibrated excess; this is why shutdown margin exists). Never suppress model output because it looks odd.
4. **FRC "Repeat horizon [yr]" slider: CUT.** Consistent with the Dec 8 ruling that lifetime is removed from every family.
5. **Centerline: WIRE IT** during R3, as a card under the new card contract, labelled as the radial-profile **APPROXIMATION** it is. The current state (code computes it, zero callers, UI says "not modelled") is the worst of the three and must not survive R3.
6. **Derivations disclosure: BOTH** — a literal `DERIVATIONS.md` scoped to calibrations and back-fits only (the constants register — not a second physics textbook), AND the calibration disclosures surfaced in the equations guide where readers actually are (visible chips, including the K_XE / K_SM disclosure currently trapped in a code comment).
7. **Phase 8 stays last and stays gated** *(historical ruling for this brief — Phase 8, the PWR Live Plant, was later authorised and implemented at `9b32a0f` after R6 and the `RRepair.md` Phases A–E; Phase 9 remains gated)*. R1–R5 (plus R6 disclosure) executed under this brief.

---

## Step 0 — Repo hygiene

**Do:**
- 0.1 Fast-forward `main` to `production` and push both branches. (Tyler separately sets `main` as the GitHub default branch in repo settings — note it in your report as a Tyler action; do not treat the phase as blocked on it.)
- 0.2 Retro-tag `phase-6` on commit `8a1aa9d` and push tags. (The Phase 6 gate required the tag; the commit exists, the tag doesn't.)
- 0.3 Fix the stale xfail marker on the Helion ledger test — it XPASSes now; the marker misdescribes the state. Remove or correct the marker so the suite reports honestly.
- 0.4 Re-sync `docs/PROJECT_STATE.md`: it claims app.py is ~689 lines (it is ~29) and its header predates Phase 7. Bring the whole document current with the phase-7 tree.

**Check / Gate:** `main` == `production` at the same commit; `phase-6` tag present on 8a1aa9d; suite green with the xfail corrected (expect 1119 passed, 3 xfailed, 0 xpassed or an explained equivalent); PROJECT_STATE.md contains no stale claims you can find.
**Tag:** `phase-r0`.

---

## Phase R1 — Crash & state integrity

**Do:**
- R1.1 **Flow = 0 crash (critical).** `physics` PWR thermal path (`thermal.py:155`) divides by mdot with no guard; the MSR path guards this exact case. Mirror that guard in the PWR path: flow below ~1% becomes a defined no-forced-flow state inside `build_steady_state` / `steady_state_temps`. Do NOT just narrow the slider — a learner must be able to park the pumps. Also ensure a raw traceback (with local file paths) can never render to the page.
- R1.2 **Restore must restore.** Thermal/poison state currently latches: after a rod insertion, Restore resets sliders but fuel/coolant temps and feedbacks stay disturbed through reloads and scenarios. Root-cause it: snapshot values become a pure function of current inputs, OR Restore (plus a reachable session reset) clears ALL derived state. Either way, prove it with the acceptance test below.
- R1.3 **Scenarios must not mutate operating inputs.** Rod Ejection silently rewrote the Boron slider 1067 → 1200 ppm, persisted. Scenarios run on a copy of the inputs; a post-scenario snapshot is labelled as a transient end-state, not the operating point.
- R1.4 Clamp the SBO power-fraction solver undershoot (−7.6e-15) at 0.

**Check / Gate:**
- Flow = 0 renders a defined state, no exception (add an AppTest case at flow = 0 so it cannot regress).
- Acceptance test: disturb (rod insertion) → Restore → every readout back to the documented defaults, bit-for-bit. Add this as a test.
- Scenario runs leave every slider value untouched (test or scripted proof).
- Suite green; count change explained.
**Tag:** `phase-r1`.

---

## Phase R2 — One physics story

**Do:**
- R2.1 **Decay heat unification (physics change — APPROVED DIFF FIRST).** Two live correlations diverge up to **+43% at 24 h**, while `physics/transient.py`'s docstring claims they are one model. Present Tyler a diff that: picks the **finite-irradiation-corrected** correlation as the single model, routes scenarios + display through it, deletes or deprecates the other, and makes the docstring true. Include before/after decay-heat values at **10 s / 100 s / 1 h / 24 h** in the proposal. STOP for approval before applying.
- R2.2 **Samarium target.** The vault states **−600 pcm** (config calibration note) and **−700 pcm** (constants) as the equilibrium target. Determine from the code which value the model actually uses; the other file is corrected to match. One number, everywhere. (Documentation correction — not a physics change. If the two files feed different code paths, STOP and report instead.)
- R2.3 **Xenon envelope (per Ruling 2).** Update the documented design envelope wherever it is stated (spec/docs/UI text) to cover the model's −4,754 pcm post-shutdown peak, **with a cited source** for the corrected range. Model code untouched. No source → STOP and report.
- R2.4 **Unlabelled empirical term.** `efficiency.py:107` outlet correction (0.001/°C, 325.5 anchor, 0.85 clamp) gets a source or an APPROXIMATION label, to the same standard the pressure slope already meets.
- R2.5 **MSR chart reconciliation.** The physics is verified correct (+204 pcm circulation offset at critical is right for circulating fuel), but the components chart doesn't plot the bias trace, so visible traces can't sum to Net. Plot the bias trace and mark the +Δβ_circ critical level on-axis — bring the MSR up to the standard the PWR ledger already enforces (reconciles to 1 pcm, on-screen).
- R2.6 **Zero-power explainer (per Ruling 3).** At Power 0% (ρ = +3,534 pcm, k = 1.037, TRIP badge), add the explainer: cold, dilute-boron BOC core judged with HFP-calibrated excess reactivity; physically arguable; this is why shutdown margin (boron + rods) exists. No clamping, no suppression. (Badge semantics themselves are R3's job — coordinate the text with the card contract if R3 lands first in your local sequencing; it does not, so write the explainer to stand on its own.)

**Check / Gate:**
- Exactly one decay-heat function remains live (grep proof in the report).
- Gate report includes the R2.1 before/after table (10 s / 100 s / 1 h / 24 h).
- Exactly one samarium target value in the codebase (grep proof).
- Xenon envelope updated with citation, or the step is reported blocked-on-source.
- MSR chart traces visibly sum to Net.
- Suite green; any physics-test impact from R2.1 was pre-approved with the diff.
**Tag:** `phase-r2`.

---

## Phase R3 — Honest cards

**Do:**
- R3.1 **Write the card contract first** (in SPEC or CLAUDE.md, so it cannot drift): every card shows value + unit; "limit" is a real physical/design limit or is renamed to what it actually is (gauge scale, design target, reference); status is a stated function of value vs limit — two-sided where the physics is two-sided.
- R3.2 **Fix the known offenders** (verify each in the live app, not just in code):
  - Electrical Power "limit" = exactly half the value (PWR and MSR) — a gauge scale; rename it or replace with the real nameplate.
  - K-effective card shows k−1 labelled as k-effective — show k, or label Δk honestly.
  - Net reactivity −23,537 pcm reading NORMAL against a ±498 limit — two-sided status.
  - DNBR unclamped (22,794 after SCRAM; rises when flow is lost) — clamp the display and sanity-check the LOFA direction; if the direction is a physics question, STOP and report rather than patching the display to hide it.
  - Electrical Power showing the word "Trip" or "−0.0000 MWe" instead of a number.
  - Tokamak: Fusion power "limit" is actually aux-heating power; Plasma temp / Triple product / Ignition margin show limit 0.00; Density flags WARNING below its limit with the margin rule unexplained; Safety factor uses the opposite convention (over = good) with no signposting.
  - Tokamak Compare computes SPARC net with ITER's 125 MWe house load instead of SPARC's 28 — one house load per machine, in both modes.
  - MSR: Delayed-neutrons card NORMAL at 3.4× its stated "limit" — the limit or the status is wrong; fix per the contract.
  - PWR Theoretical Limits internal contradictions: Peak Fuel 293 °C vs the snapshot's own 512.6 °C; k_eff trip setpoint 1.005 vs the card's 1.00.
- R3.3 **Centerline card (per Ruling 5).** Wire `fuel_radial_profile`'s centerline temperature into the PWR card strip under the contract, labelled APPROXIMATION (radial-profile extension). The "not modelled" text goes away because it is now modelled — and labelled as the approximation it is.
- R3.4 **Reconcile the power bases.** Homepage says 1060 MWe nameplate; the twin defaults to 1114 MWe; limits say 3400 MWth. One story, stated once, labelled (nameplate vs computed operating point) wherever the numbers appear.

**Check / Gate:** the card contract exists in writing; a checklist pass over **every card in all four families** against the contract (list them in the report); every R3.2 offender verified fixed in the live app; centerline card present and labelled; 1060 vs 1114 reconciled or explicitly labelled. Suite green.
**Tag:** `phase-r3`.

---

## Phase R4 — The great deletion

Deletion-only phase. **No behaviour changes.** Each deletion lands with the tests that existed only to keep it alive.

**Do:**
- R4.1 **Fully dead modules (~2,100 lines):** `ui/documentation.py`, `ui/plant_state_panel.py`, `ui/data_registry.py`, `ui/timeline.py`, `ui/data_panel.py`, `ui/sidebar.py`, `physics/tokamak/lifetime.py`, the six dead MSR physics modules (identify by caller analysis; list them in the report before deleting).
- R4.2 **App-unreachable, test-kept modules (~3,850 lines):** `ui/alarm_panel.py` (still has an "Aging" section), `physics/transient.py`, `physics/reactivity.py`, `ui/xenon_transient_chart.py`, `ui/decay_heat_chart.py`, `ui/reactivity_waterfall.py`, `ui/export_csv.py` — delete, OR where a module is genuinely the better implementation, swap it in and delete the other (the decay-heat charts tie into R2.1's outcome — follow it). Any swap is a behaviour risk: flag it in the report before doing it.
  - **Caution:** R2 may change what is live (e.g. `physics/transient.py` is named in R2.1). Re-run the caller analysis at R4 start against the post-R2 tree; this list is a starting hypothesis, not an order.
- R4.3 **Helion machinery:** delete the Orion size-interpretation + constant-override stack (`helion_modes.py` Orion block; `ui/helion_sections.py` Hypothetical/Orion stack) and the old Single/Multi/Lifetime mode stack inside `ui/helion_panel.py` (2,154 lines). This is the last place a "Lifetime" surface exists in code after the Dec 8 ruling — it goes entirely.
- R4.4 **Collect the root deferral (owed since Phase 1):** move `helion_modes.py` / `helion_params.py` / `helion_presets.py` into the package structure — or delete what R4.3 makes dead and move the rest. No `helion_*.py` files remain at repo root after this step.
- R4.5 **Lifetime-era residue:** AGING constants section + dead KPI card factories (keep `BU_EOC` — genuinely used); stale lifetime blurbs in `info_blurbs.py`; homepage card wording ("neutron-limited life", "1-year core lifetime"); PWR Restore help text ("Transient/Lifetime view"); PWR Theoretical Limits burnup lines; **and the FRC "Repeat horizon [yr]" slider (per Ruling 4 — cut it, with anything that exists only to serve it).**
  - (Homepage equations-guide references to the deleted Lifetime tabs are user-facing honesty, handled in R5 — do not duplicate; if you find them trivially fixable here, note them for R5 instead.)

**Check / Gate:** line count before/after in the report; AST reachability re-run shows zero fully-dead modules; `grep -ri "lifetime"` returns only intentional hits (list them); no `helion_*.py` at root; suite green with FEWER tests and the count change explained test-group by test-group.
**Tag:** `phase-r4`.

---

## Phase R5 — Polish pass

Batched cosmetics and small honesty fixes. **Do:**
- **Pressurizer surfacing:** physics verified clean (passive readout, 15.513 MPa anchor, labelled approximation) but the UI never calls it a pressurizer — it's the "Primary Pressure" card. Label it as the pressurizer readout it is, passive/display-only note visible (not tooltip-only).
- **Homepage equations guide:** remove/replace references to the deleted Lifetime tabs (user-facing stale content carried over from R4.5).
- **Every slider:** units in the label, min/max labels rendered, step size where it matters. Efficiency sliders show % not bare decimals. MSR rod-step gets its unit (pcm). Tokamak density/confinement/impurity get units (Z_eff stated). Helion levers get their symbols back in visible labels; the "calibrated anchor" becomes a visible chip, not just a tooltip.
- **Tooltips** that stick and cover content (all families): fix rendering so help dismisses and never truncates the section below it; scenario Outcome text stops truncating mid-word.
- **Stale render on reactor switch:** PWR safety scenarios + Theoretical Limits briefly render on the MSR page after switching. Fix the render ordering/state keying.
- **MSR no-op controls:** the off-gas xenon-removal toggle has no visible effect (no xenon readout exists in MSR) — wire it to a readout or remove it. "Demonstrate self-regulation" must visibly update on click.
- **Chart cosmetics:** clipped axis labels (axial flux), truncated card titles (MSR "LOST OUTSIDE TH…"), Tokamak bar labels missing spaces ("Densityceiling"), legend overlaps, the MSR vs-flow chart range that makes the thorium curve invisible in Compare mode, SPARC burn chart running 0–120 s against its own "seconds-to-tens-of-seconds" text, blackout header (0–3600 s) vs axis (0–3500 s).
- **Homepage:** card subtitles duplicate the card titles — fix; add a two-line "how to drive this" under the reactor cards (no usage instructions exist anywhere today).

**Check / Gate:** a live-app checklist pass over every item above (the same method as the diagnostic's hands-on pass), with screenshots or AppTest assertions for the fixed cosmetics. Suite green.
**Tag:** `phase-r5`.

---

## Phase R6 — Derivations disclosure + verification story

**Do:**
- R6.1 **`DERIVATIONS.md`** (per Ruling 6): scoped to **calibrations and back-fits only** — every register constant that is fitted, anchored, or empirical rather than derived, with its value, its source or its BACKFIT label, and what it would take to replace it with a derivation. Includes the K_XE / K_SM calibration disclosure. Short by design: it changes only when a constant changes.
- R6.2 **Equations-guide surfacing:** the same calibrations appear in the in-app equations guide as visible chips/labels next to the quantities they affect — a reader of the app can see which numbers are calibrated without opening the repo.
- R6.3 **Verification story:** document the campaign's gate discipline in the repo (verified against pushed code, tagged phases, this diagnostic → plan → R-series chain) — `docs/PROJECT_STATE.md` kept current is most of this; add the short narrative where a portfolio reviewer will find it (README or PROJECT_STATE header).

**Check / Gate:** DERIVATIONS.md exists and covers every register entry labelled BACKFIT/ILLUSTRATIVE/calibrated (grep the register, reconcile the lists in the report); the equations guide visibly discloses K_XE/K_SM; PROJECT_STATE.md current. Suite green.
**Tag:** `phase-r6`.

**Then STOP.** Phase 8 (Live Plant + fault injector: RCP trip, dropped rod, leak, inventory→cooling coupling) is the capstone and starts only on Tyler's separate explicit go, under its own brief.

---

## Standing reminders

- If any step's premise turns out false against the live tree (a file already gone, a caller you didn't expect, a number that doesn't reproduce), STOP that step and report — do not improvise around it. Every prior phase's best moments came from exactly that honesty (Phase 1's deferral flag, Phase 6's β_eff correction).
- LOC deltas and suite counts are reported, never rounded into a narrative.
- The deliverable of this campaign is a teaching simulator whose every visible number can be trusted. When a shortcut conflicts with that, the shortcut loses.

---

## Status note (Phase F corrective pass)

This brief is complete and historical. Subsequent chain: Dec 8 full diagnostic and plan of attack → `NewAdditions.md` R-series (R0–R6, tags `phase-r0` … `phase-r6`) → independent audit of `phase-r6` (Step 0/R1/R2/R4/R5/R6 Partial; R3 Fail — see the `RRepair.md` header) → `RRepair.md` repair Phases A–E (gates in `docs/gates/repair-a.md` … `repair-e.md`; tag `repair-a`) → Phase 8 PWR Live Plant (`9b32a0f`) → Phase F final cleanup (`docs/gates/phase-f.md`). Phase F was independently audited once (physics and deletions confirmed exact; six blockers found) and repaired on the same branch; **the repair is verified by the suite and the gate record but has not yet received a second independent audit — it is not yet a clean pass.**
