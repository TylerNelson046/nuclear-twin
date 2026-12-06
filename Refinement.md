# NUCLEARTWIN Refinement — Cursor Implementation Brief

**Repo:** `TylerNelson046/nuclear-twin` (the working Streamlit multi-reactor digital twin, pushed 2026-12-06)
**Purpose:** Refine this codebase into a teaching-first reactor-behaviour simulator by excision and repair — NOT a rewrite. The physics cores are sound and stay. What changes: dead mass is deleted, the PWR gets exactly one source of truth, layering violations are repaired, and every family is brought under one UI grammar.
**Basis:** full code analysis of 2026-12-06 (`old-project-analysis-2026-12-06.md`) plus a live walkthrough of the running app. File paths and line references below are from that analysis; verify each against the live code before editing — live code wins if they disagree.

---

## 0. Governing rules (apply to EVERY phase)

1. **One phase at a time.** Do not start a phase until the previous phase's gate has passed AND Tyler has approved moving on. At each gate: STOP, report, wait.
2. **Commits and tags.** Commit at every completed step inside a phase with message format `phase-<N> step-<N.M>: <description>`. Work-in-progress commits are prefixed `wip:` and are never tagged. When a phase's gate passes, tag the repo `phase-<N>`; the tag commit must include the phase's test results summary. **No gate, no tag.** Never rewrite history (no force-push, no rebase) over a tagged state.
3. **Physics is frozen unless a phase says otherwise.** Do not change any equation, constant value, state vector, or solver setting in `models/`, `physics/msr/`, `physics/tokamak/`, or `physics/helion/` except where a phase explicitly directs it. Equation citations (`[H-n]`, `[M-n]`, `[T-n]`, `Eq. I.x`) in docstrings must survive every edit — never renumber them.
4. **Invariants (from CLAUDE.md, still binding):** Radau only (`solve_ivp(method='Radau', rtol=1e-6, atol=1e-9)`), solvers raise on `sol.success == False`; fixed state vectors with pack/unpack guards; all constants live in `config.py` / `physics/constants.py` — no new hard-coded physics constants anywhere else; **UI never owns physics** (no `solve_ivp`, no worth/feedback computation in `ui/`); Helion η (direct-conversion efficiency) is user-supplied only, never a hard-coded "truth" value.
5. **Never delete or weaken a test to make the suite pass.** If a test fails because behaviour legitimately changed under a phase's instructions, update the test's expectation, state why in the commit message, and list it in the phase report. Physics tests (kinetics, xenon, thermal, MSR, Helion physics, `tests/validation/`) must pass unmodified unless a phase explicitly changes the physics they verify.
6. **No new dependencies** without Tyler's approval. No new reactor families, no new modes, no lifetime features — later phases for those exist (§Phases 8–9) and are gated on Tyler's separate go.
7. **Phase report format** (delivered at every gate): files changed (with +/- line counts), test results (command run + pass/fail counts), any grep proofs the phase requires, any decision you had to make that this brief did not specify (flag it — do not bury it), and the exact commit hash + tag applied.

**Before Phase 1 begins:** tag the untouched current state `pre-refine`. Every deletion in this brief is recoverable from that tag and from git history — that is the safety net that makes the excision safe.

---

## Phase 0 — Make the repo reproducible and its docs truthful

**Goal:** a fresh clone installs and runs; the test suite's state is known; the governance docs describe the repo that actually exists.

**Do:**
- 0.1 Create a `pyproject.toml` (or complete `requirements.txt` into a pinned manifest) that pins: `numpy>=2.0` (live code calls `np.trapezoid` in 9 files, incl. `solvers/long_scale.py`, `physics/msr/load_follow.py`, `physics/helion/lifetime.py` — the current `numpy>=1.26` is a verified breakage), a tested Streamlit version range (the render-test layer is sensitive to Streamlit behaviour — pin the version the suite passes under and record it), and the existing scipy/plotly/pandas set. Remove SQLAlchemy (listed, never used).
- 0.2 Fix the UI/render test layer's fragility: `AppTest.from_file("app.py")` path resolution differs across Streamlit versions (tests die with `FileNotFoundError` before app code runs). Make the test harness resolve `app.py` relative to the repo root regardless of Streamlit version.
- 0.3 Run the full suite. Baseline expectation from analysis: ~1,458 passed / ~70 failed, ALL failures in the UI/render layer (`tests/test_msr_ui.py`, `test_tokamak_ui.py`, `test_default_operating_points.py`, `test_reactor_comparison.py`, `test_homepage.py`, `test_strategic_aging_chart.py`, `test_tokamak_kpis.py`). Physics suites must be green. Get the render layer green under the pinned environment, or produce a signed-off known-failure list with a cause per failure.
- 0.4 Rewrite `docs/PROJECT_STATE.md` status to reality (it currently claims MSR "not started", `physics/helion/` "does not exist yet", `app.py` "minimal" — all false). Correct the structure map in `CLAUDE.md` and `cursorrules.md` (they show a non-existent `physics/pwr/`, list two reactor types instead of four, omit MSR/Tokamak/root layers) — the two files must agree with each other and with the tree.

**Check:** fresh venv from the manifest → `pip install` → app boots to the chooser page; full suite run recorded.
**Gate:** suite green (or signed-off failure list); docs match the tree (spot-check five claims); tag `phase-0`.

---

## Phase 1 — Excision I: delete the dead mass

**Goal:** one Helion, one UI generation, no sweep-script shadow layer. Physics behaviour of the live app must be byte-for-byte unchanged.

**Do:**
- 1.1 Delete `_archive/` entirely (7,837 LOC, a full prior UI generation duplicating live module names). It remains in git history under `pre-refine`.
- 1.2 Delete the frozen legacy Helion package `helion/` (6,084 LOC). FIRST resolve its one live dependency: `ui/layout.py` imports constants from `helion.config` — migrate those constants into `config.py` (with their sources) and update the import. Then delete, including `helion/storage/baseline.py` (four `NotImplementedError` stubs).
- 1.3 Delete the 11 root-level `helion_*.py` orchestration scripts (2,627 LOC: cadence/eta/recovery sweeps, characterization, lever cards, two-axis readout) and `scripts/helion_characterization_snapshot.py`. If any function in them is imported by live UI code, move THAT function into `ui/helion_panel.py` or `sim_runner.py` first and note it in the report.
- 1.4 Delete `docs/SPEC_EXTENSIONS.md` (stub pointing at a file not in the repo). Remove from `SPEC.md` the superseded Part II Helion assumptions (A7/A11) — replace with a one-line pointer to `FaithfulHelionSpec.md`.

**Check:** `grep -rn "from helion import\|import helion\|from _archive\|import _archive" --include="*.py" .` returns nothing outside git history; app boots; all four twins + Compare render (render tests); Helion canonical physics tests pass unchanged.
**Gate:** zero dangling imports; canonical Helion KPI baseline fixture (`tests/helion/fixtures/helion_kpi_baseline.json`) matches exactly; tag `phase-1`.

---

## Phase 2 — PWR: one source of truth

**Goal:** the PWR has exactly ONE physics path — the ODE twin (`models/pwr/` + `solvers/short_scale.py`). The algebraic snapshot layer stops being a second physics. This fixes the observed defect where, after a rod-ejection scenario, the KPI tiles (algebraic steady state) moved opposite to the transient the charts and text described.

**Do:**
- 2.1 Replace the KPI snapshot in `ui/transient.py`: it currently comes from `physics/steady_state.py::run_pwr()` + `reactivity_components_pcm()`. New behaviour: KPIs are taken from the ODE path — the existing 300 s auto-run for transient values, and an ODE-to-equilibrium run (integrate until drift < 0.1% over 5 s, the standard `build_steady_state` already satisfies) for steady values. k-eff / net reactivity must have exactly one mechanical meaning everywhere on the page.
- 2.2 Retire `physics/steady_state.py` as a physics path. If any unique display quantity exists only there, re-derive it from the ODE state. Delete the file when nothing imports it. (Its hard-coded decay constants `_LAM_XE` etc. disappear with it — all constants from the vault.)
- 2.3 Keep `physics/reactivity.py`'s waterfall/ledger as a DISPLAY of the ODE state (it is the best teaching object in the repo), including the existing self-check: bars must sum to displayed net reactivity within 1 pcm or the red banner shows. The waterfall reads ODE state; it computes no parallel physics.
- 2.4 Move the rod S-curve worth computation `W(f) = W_total·[f − sin(2πf)/2π]` out of `ui/transient.py` into `models/pwr/` (it is physics). UI passes insertion fraction; model returns worth.
- 2.5 Resolve the two criticality mechanisms into one documented mechanism: the UI's hand back-calculation of Xe/Sm densities and its "must not use rho_bias" workaround, and `solvers/short_scale.py`'s import-time `_RHO_EXCESS_DK_K` calibration. Keep the solver's self-consistent calibration (it is the ODE's own), remove the UI-layer reconciliation, and document the single mechanism in `docs/PHYSICS_ORIENTATION.md` (rewrite that doc to describe the one-path flow).
- 2.6 Fix the silently-vanishing KPI: `physics/thermal_hydraulics.py::k_fuel_W_mK` raises `NotImplementedError` by design and `ui/transient.py` (~line 899) swallows it with a broad `except Exception`, so the fuel-temperature KPI disappears with no explanation. Rule going forward: **a KPI never silently vanishes.** Either compute the value through the ODE thermal model's own conductivity assumption, or render the tile with an explicit "not modelled" label. Implement the label option unless the ODE path already produces the number.

**Check:** rod-ejection scenario — KPI tiles, charts, and outcome text now agree in direction and magnitude class (add a regression test asserting the post-ejection snapshot reactivity sign matches the transient's); waterfall self-check banner test passes; physics tests pass.
**Gate:** one `grep` proof — no file outside `models/`, `solvers/`, `physics/reactivity.py` (display), `physics/thermal_hydraulics.py` (DNBR correlations used by display) computes PWR reactivity or equilibrium; tag `phase-2`.

---

## Phase 3 — PWR: amputate the 60-year lifetime apparatus

**Goal:** the PWR teaches reactor BEHAVIOUR. Plant-management simulation (burnup, aging, embrittlement, outages, capacity factor) is removed. This is the largest single cut and the one that makes the PWR page one timescale.

**Do — delete:**
- `solvers/long_scale.py` (PWR long-scale stepper), `models/pwr/burnup.py`, `models/pwr/refueling.py`, `models/pwr/materials.py`, `models/pwr/efficiency.py` (if used only by lifetime), `cache/baseline.py`
- `events/` and `ui/event_editor.py` (lifetime event scheduler)
- `ui/lifetime.py` (2,241 lines) and the Lifetime mode from the PWR page, including its PI load-following controller
- Tests that exist solely for the deleted apparatus (list each in the report; do not touch transient/physics tests)

**Keep:** everything in Phase 2's PWR (ODE transient, waterfall, scenario library `scenarios/library.py` — SCRAM / rod ejection / LOFA / boron dilution / SBO), xenon post-shutdown transient with restart-precluded window, equations guide.

**Check:** PWR page renders with Transient only; no import of any deleted module anywhere; full suite green.
**Gate:** PWR LOC after phase reported (expect the family's surface to shrink by roughly half); tag `phase-3`.

*Explicitly NOT in this phase:* a "one fuel cycle / boron letdown" view. It may return later as a designed mode (see Phase 8 note) — do not leave a stub for it.

---

## Phase 4 — Layering repair and a thin entry point

**Goal:** the architecture the docs promise is the architecture the code has.

**Do:**
- 4.1 Remove every remaining `solve_ivp` call from `ui/` (known: `ui/xenon_transient_chart.py`, `ui/documentation.py`; find all). Move each integration behind a solver/model function with a named API; UI calls the API and renders results.
- 4.2 Slim `app.py` (689 lines) to entry-point-only (target < 150 lines): move sidebar construction and slider-reset bookkeeping into `ui/layout.py` / a session-state helper module.
- 4.3 Sweep for remaining UI-side physics (worth curves, feedback computations, equilibrium searches) anywhere in `ui/` — move each behind the model layer, as in step 2.4.

**Check:** `grep -rn "solve_ivp" ui/` returns nothing; `grep` for `scipy` imports in `ui/` returns nothing.
**Gate:** both greps clean; suite green; tag `phase-4`.

---

## Phase 5 — One UI grammar (all families)

**Goal:** every family speaks the same visual language. The patterns already exist in the app — this phase spreads the best of them and removes the inconsistencies found in the live walkthrough.

**Do:**
- 5.1 **KPI grammar = value / limit / status.** Adopt the Tokamak page's margin pattern (value + NORMAL/WARNING status chip against its limit) as the standard KPI tile for all families.
- 5.2 **PWR KPI set, exactly:** k-eff; net reactivity WITH its component breakdown (the waterfall panel sits with the KPIs, not buried in charts); electrical output (MWe); DNBR (with its 1.30 limit as status); ONE fuel temperature (pellet-average — remove the centerline tile); coolant average temperature; **pressure** (add the tile: passive readout following coolant temperature, anchored 15.51 MPa at rated T — display only, labelled as a readout); xenon worth (pcm). REMOVE from the transient view: burnup tile, second fuel-temperature tile.
- 5.3 **One home per control.** No control may exist in both the sidebar and the main page (the PWR currently duplicates power/flow/inlet-temperature sliders). Decide per page: controls in the sidebar, readouts and charts in the main area — apply uniformly.
- 5.4 **Chart rules (all families):** Plotly modebar OFF (`displayModeBar: false`) on every chart; chart time window must equal the transient-duration setting that produced it (the PWR currently charts 0–30 s of a 300 s transient — fix the window to the setting); every scenario/step chart gets an event marker (vertical line + label at the moment of the step/trip/ejection); one HERO chart per view at full width, all other charts inside collapsed expanders ("drawers") below it.
- 5.5 **Cross-page number consistency.** Electrical output must come from ONE function everywhere (the PWR currently shows 1,116 MWe on the Transient page vs 1,119 in Lifetime/Compare). On the Tokamak page, show gross AND net with the house-load line item explicit (its page shows 206 MWe where Compare shows 81 MW net — both must be visible and labelled on both pages).
- 5.6 **MSR resting state.** At default settings every MSR chart is a flat line and the page reads as dead. Add a one-click **"Demonstrate self-regulation"** preset button that applies a +100 pcm control step and shows the power settling itself. Do NOT change the default slider values.
- 5.7 **Helion control clarity.** Rename the two confusable controls: "Recovery efficiency η_recover" → **"Direct conversion efficiency (η_recover)"**; "Circuit Recovery" → **"Magnetic circuit recovery (η_circuit)"**. Remove the two-stage behaviour where η_circuit silently does nothing until a "Recompute demonstration" button is pressed — changing η_circuit re-runs the demonstration automatically, like every other lever.
- 5.8 Remove the PWR Lifetime/transient chart mixing (automatically resolved by Phase 3 — verify no page renders two timescales).

**Check:** updated render/UI tests for each changed page; a page-by-page visual checklist in the phase report (screenshot or tile inventory per page).
**Gate:** Tyler reviews each family's page once; tag `phase-5`.

---

## Phase 6 — MSR and Tokamak: trim to teaching weight

**Goal:** both families are already close; this is a trim, not a rebuild. Physics cores (`physics/msr/`, `physics/tokamak/`) are NOT modified except step 6.3's use of existing limits code.

**Do:**
- 6.1 MSR: shrink the long-scale depth — `physics/msr/load_follow.py` and the graphite-replacement segmentation in `solvers/msr_long.py` reduce to a simple years-of-operation summary (total energy, cycle comparison). Keep front and centre in `ui/msr_dashboard.py`: the flow ↔ β_eff ↔ power trio, the β_eff-vs-flow chart, the off-gas toggle, both fuel cycles. The dashboard (1,566 lines) should shrink substantially; target the trio visible without scrolling.
- 6.2 Tokamak: simplify `ui/tokamak_dashboard.py` (1,354 lines) to ONE discharge view: machine picker (ITER/SPARC/compare-at-same-settings), the I_p / B_0 / H98 sliders, and a single "how close to the walls am I?" margins display (Greenwald, Troyon, q95 from `physics/tokamak/limits.py`) using the Phase-5 KPI grammar. Component-life lifetime tiles move behind an expander or are cut — report which.
- 6.3 Tokamak: let the learner break it. Pushing density past the Greenwald limit (or beta past Troyon) terminates the discharge: power collapses, and an explainer box states which limit was crossed and why it ends the shot. Use the existing `limits.py` outputs; the collapse is a display/termination rule on the existing power-balance solution, not new physics.

**Check:** MSR and Tokamak physics tests pass unmodified; β_eff-vs-flow behaviour unchanged (650 pcm at no flow → ~380 pcm at 150% flow, per the live app).
**Gate:** both dashboards render under the Phase-5 grammar; tag `phase-6`.

---

## Phase 7 — Helion: collapse the machinery, surface the anatomy

**Goal:** keep the canonical engine and the honesty triad (dispute plot, ghost marker, gap readout) exactly as they are physically; halve the configuration machinery around them; make the pulse itself teach.

**Do:**
- 7.1 Do NOT modify `physics/helion/` physics modules (state, single_pulse, gain, equilibrium, transport, fusion_power, radiation, equipartition, dispute). The KPI baseline fixture must match at the gate.
- 7.2 Collapse the fidelity system in `helion_modes.py`: two profiles stay (Faithful locks sourced values; Exploration unlocks), but the constant-override / Orion size-interpretation machinery goes. Exploration = the same five levers (η_recover, f_rep, T_i/T_e, breeding, η_circuit) with wider bounds. Nothing else is unlockable.
- 7.3 Modes B/C (multi-pulse, lifetime breeding) become ONE "repeat this pulse" accounting view: pulses/year, average power, He-3 breeding balance over time — a single panel, not two mode stacks. (`physics/helion/lifetime.py`'s breeding accounting may be reused; its UI stack may not.)
- 7.4 **Surface the pulse anatomy.** `single_pulse.py` already computes the phase term-activity map (`PHYSICAL_PHASE_TERMS`). Build a phase-stepper view on the pulse trajectory: Formation → Compression → Burn → Expansion → Recovery, highlighting which terms are live in each phase and one plain-English line per phase (text into `ui/info_blurbs.py`, test-pinned like the equations guide).
- 7.5 **Label the calibration.** The density profile factor `profile_density = 4.817` (absolute density is anchored to Trenta/Polaris, not derived) gets a visible "calibrated anchor" chip wherever absolute density is displayed, linking to the calibration note. Temperatures/confinement are derived; density scale is anchored — the UI must say so.

**Check:** `tests/helion/` physics + framing + ledger-audit tests pass; ghost marker invariant test (marker never promises what the mode then breaks) passes.
**Gate:** KPI baseline fixture matches; tag `phase-7`.

---

## Phase 8 — GATED: Live-operation mode (PWR) — DO NOT START without Tyler's explicit go

The excision leaves every family as "snapshots you configure." The original purpose of this project was operating a plant over time. When Tyler approves this phase, a separate detailed brief will be issued (it exists as the v2.4 bare-bones PWR spec: Live Plant view, sim clock with 1×/60×/3600×, rate-limited rod/boron actuators acting on THIS phase-2 ODE core, reactivity waterfall as hero, fault injector: RCP trip / dropped rod / leak with the inventory→cooling coupling). Until that brief is issued: no live-mode code, no stubs.

## Phase 9 — GATED: Helion 1D Profile Pulse Lab — DO NOT START without Tyler's explicit go

Tyler's stated direction: the 0D stays as the Lackner exhibit; a 1D radial-profile pulse lab (~50–100 cells) is the machine half that might demonstrate generation, with ablation toggles (0D → +profiles → +local equipartition → +fast-ion heating) and a "what it takes" gap table. A design exists in the superseded v1.2 NUCLEARTWIN spec and will be re-issued as a brief for this repo when approved. Until then: nothing.

---

## Definition of done (whole brief)

- One physics path per family; one Helion; no `_archive/`, no legacy package, no root sweep scripts.
- PWR = ODE transient + waterfall + scenarios; no lifetime apparatus.
- No `solve_ivp` or physics computation anywhere under `ui/`; `app.py` is an entry point.
- Every page: Phase-5 KPI grammar, one home per control, hero chart + drawers, event markers, consistent numbers across pages.
- Full test suite green under a pinned, committed environment manifest; docs (`PROJECT_STATE.md`, `CLAUDE.md`, `cursorrules.md`) describe the repo as it is.
- Tags `pre-refine`, `phase-0` … `phase-7` present; every phase gate reported in the §0.7 format.
