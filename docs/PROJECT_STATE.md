# NUCLEARTWIN — Project State Document

**Purpose:** Authoritative snapshot of the repository as it exists today. Pair with physics specs (`SPEC.md`, `FaithfulHelionSpec.md`, `MSRSpec.md`, `TokamakSpec.md`, `HelionTwoModeSpec.md`) and implementation rules (`CLAUDE.md`).

**Last updated:** 2026-12-16 (RRepair Phase F — final cleanup; gate evidence in `docs/gates/phase-f.md`; per-card inventory in `docs/CARD_INVENTORY.md`)

---

## 0. Verification story (portfolio / gate narrative)

This twin is built so a reader can trust every on-screen number. The discipline is fixed:

1. **Specs first** — equations live in the governing markdown; code cites labels (`I.x`, `[M-n]`, `[T-n]`, `[H-n]`).
2. **Gated phases** — implement → suite green → stop for Tyler → tag. No silent physics invention.
3. **Two campaigns** — `Refinement.md` Phases 0–7 (excision / teaching-first repair, tags `pre-refine` … `phase-7`); `NewAdditions.md` R0–R6 (post-refinement honesty repair, tags `phase-r0` … `phase-r6`). Phase 8 (PWR Live Plant) is implemented (`9b32a0f`); Phase 9 (Helion 1D) remains gated.
4. **Calibrations are named** — fitted / BACKFIT / ILLUSTRATIVE constants are registered in root **`DERIVATIONS.md`** and surfaced as visible chips in the homepage equations guide (`ui/equations_guide.py` `CALIBRATION_CHIPS`), including `K_XE` → −2500 pcm and `K_SM` → −700 pcm.
5. **Branch story** — workshop on `production`; fast-forward `main` at each approved gate.

Evidence for a reviewer: tagged commits, this file’s suite counts, `DERIVATIONS.md`, and `pytest tests/ -q`.

---

## 1. Executive Summary

NUCLEARTWIN is a **Streamlit multi-reactor digital twin / teaching simulator** with four reactor families plus a Compare view:

| Reactor | Spec | Physics location | UI | Status |
|---------|------|------------------|----|--------|
| **PWR** | `SPEC.md` (Eqs `I.x`) | `models/pwr/` + `solvers/short_scale.py` (ODE only) | `ui/pwr_live.py`, `ui/transient.py` via `app.py` | Live: **Live Plant** (default) + **Snapshot & Scenarios** (Lifetime excised Phase 3) |
| **MSR** | `MSRSpec.md` (`[M-n]`) | `physics/msr/` + `solvers/msr_short.py` | `ui/msr_dashboard.py` | Live: single transient; enriched-U / thorium (U-233 delayed-neutron data, kinetics only) / Compare-cycles (Lifetime excised Phase 6.4) |
| **Tokamak** | `TokamakSpec.md` (`[T-n]`) | `physics/tokamak/` + `solvers/tokamak_short.py` | `ui/tokamak_dashboard.py` | Live: discharge; ITER / SPARC solo / Compare both (Lifetime excised Phase 6.4) |
| **Helion FRC** | `FaithfulHelionSpec.md` (`[H-n]`) + `HelionTwoModeSpec.md` | **Canonical:** `physics/helion/` | `ui/helion_panel.py` | Live: single-pulse Faithful ledger + Exploration with exactly three levers (L1 η_recover, L3 T_i/T_e, η_circuit); pulse anatomy. Repeat-pulse accounting, the ghost marker and the f_rep / L4 levers were excised/are not on the page |
| **Compare** | — | Aggregates each family's models | `ui/reactor_comparison.py` | Live |

**Stack:** Python 3.10+, Streamlit **1.57.x** (pinned), SciPy `solve_ivp(method='Radau', rtol=1e-6, atol=1e-9)`, NumPy **≥2** (`np.trapezoid`), Plotly, pydantic (pandas/h5py were removed in Phase F; SQLAlchemy was already absent before it and Numba was never a dependency — none of the four is a dependency). See `requirements.txt` / `pyproject.toml`. **SQLAlchemy is not used** and is not a dependency.

**Campaigns:**
- **`Refinement.md`** — Phases 0–7 complete (tags `pre-refine` … `phase-7`). Phase 8 was later implemented; Phase 9 remains gated.
- **`NewAdditions.md`** — R-series repair campaign (R0–R6 complete at `phase-r6`). Phase 8 (Live Plant) was later authorised and implemented (`9b32a0f`); Phase 9 stays gated.

---

## 2. Authoritative Documentation Map

| File | Role |
|------|------|
| **`README.md`** | Entry + short verification story for portfolio reviewers |
| **`NewAdditions.md`** | R-series implementation brief (post-refinement repair; R0–R6 done). |
| **`Refinement.md`** | Completed teaching-first excision/repair brief (Phases 0–7). |
| **`DERIVATIONS.md`** | Calibrations / BACKFIT / ILLUSTRATIVE register (R6) — not a second physics textbook |
| **`SPEC.md`** | PWR physics equations |
| **`FaithfulHelionSpec.md`** | Helion `[H-n]` physics |
| **`HelionTwoModeSpec.md`** | Helion Faithful vs Exploration UI / levers |
| **`MSRSpec.md`** | MSR `[M-n]` physics |
| **`TokamakSpec.md`** | Tokamak `[T-n]` physics |
| **`CLAUDE.md`** / **`cursorrules.md`** | Implementation invariants (Radau, constants vault, no UI-owned physics, equation citations) |
| **`docs/PHYSICS_ORIENTATION.md`** | PWR one-path ODE flow (Phase 2 rewrite) |
| **This file** | Current-state inventory + verification narrative (§0) |

---

## 3. Repository Layout (actual)

Repo root **is** the package root (there is no `nuclear_twin/` subdirectory).

```
NUCLEARTWIN/
├── app.py                      # Streamlit entry (~39 lines) — page config + route dispatch only
├── config.py                   # Re-exports physics/constants + solver layout + calibrations
├── conftest.py                 # pytest + AppTest harness (APP_PATH → repo-root app.py)
├── requirements.txt / pyproject.toml
├── README.md                   # Entry + verification story (R6)
├── DERIVATIONS.md              # Calibrations / back-fits register (R6)
├── NewAdditions.md             # R-series brief (R0–R6)
├── Refinement.md, SPEC.md, FaithfulHelionSpec.md, HelionTwoModeSpec.md,
│   MSRSpec.md, TokamakSpec.md, CLAUDE.md, cursorrules.md
│
├── physics/
│   ├── constants.py            # Design baseline & safety limits
│   ├── pwr_domain.py           # PWR validity domain + exact k_eff warn (1.002004)
│   ├── thermal_hydraulics.py   # DNBR, decay heat, centerline helpers
│   ├── helion/                 # Canonical Helion core ([H-n]) + params.py / presets.py (R4)
│   ├── msr/                    # Live MSR: kinetics, thermal, feedback, xenon, efficiency (load_follow deleted Phase F)
│   └── tokamak/                # Tokamak physics ([T-n]) — lifetime.py excised R4
│
├── models/pwr/                 # ODE modules: kinetics, thermal, xenon, samarium, rods, efficiency
├── solvers/                    # short_scale, pwr_live (Live Plant actuator/ODE driver), msr_short, tokamak_short, helion_modes
├── cache/                      # scenarios
├── scenarios/library.py        # Transient scenario library
│
├── ui/                         # Active dashboard (homepage, four twins, Compare, charts)
│   ├── app_sections.py         # Sidebar / session defaults / family routers
│   ├── pwr_live.py             # PWR Live Plant (Phase 8) page — stepping, actuators, hero chart, KPI cards
│   ├── transient.py            # PWR Snapshot & Scenarios page
│   ├── helion_panel.py         # Five-beat narrative entry
│   └── helion_*.py             # Helion UI helpers (gap table, lever cards, net-energy bar, η_recover sweep)
├── sim_runner.py
├── docs/
└── tests/
# Excised Phase 1: _archive/, legacy helion/, root sweep scripts
# Excised Phase 3: PWR long_scale, burnup/refueling/materials, events/, ui/lifetime.py, …
# Excised Phase 6.4: solvers/msr_long.py, solvers/tokamak_long.py; MSR/Tokamak lifetime UI
# Excised R4: dead UI panels; physics/{reactivity,transient}; MSR dead modules; Orion + Lifetime UI;
#             FRC Repeat horizon; root helion_*.py relocated
```

**There is no `physics/pwr/` directory.** Spec-aligned PWR lives in `models/pwr/` + `solvers/short_scale.py`. Display helpers: `physics/thermal_hydraulics.py`.

**Entry point:** `app.py` is entry-only (~39 lines). Sidebar, slider-reset bookkeeping, and reactor routing live in `ui/app_sections.py` (Phase 4).

---

## 4. Critical architectural facts

1. **PWR ODE single path (Phase 2).** Transient KPIs / ledger from `solvers/short_scale` + `models/pwr`.
2. **No plant-lifetime surface on any family (Phases 3 & 6.4).** PWR/MSR/Tokamak are short-scale / discharge teaching views only. Long-scale solvers `long_scale` / `msr_long` / `tokamak_long` deleted. Compare no longer shows electricity-over-design-life.
3. **One Helion physics tree.** Canonical: `physics/helion/` (legacy `helion/` excised in Phase 1). Live UI is the five-beat Lackner narrative; Orion / Single–Multi–Lifetime radios / Repeat horizon excised in R4. Density scale carries a calibrated-anchor disclosure (`profile_density`).
4. **Four UI families share `app.py` → `ui/app_sections.py`.**
5. **UI never owns physics.** No `solve_ivp` under `ui/` (Phase 4).

---

## 5. PWR path (post–Phase 3)

### 5.1 Spec ODE path (sole PWR source)

- State length 13: `[n, C1–C6, T_fuel, T_cool, I, Xe, Pm, Sm]`
- Entry: `build_steady_state`, `ode_steady_snapshot`, `run_pwr_short` in `solvers/short_scale.py`
- Modules: `models/pwr/{kinetics,thermal,xenon,samarium,rods,efficiency}.py`
- Criticality: import-time `_RHO_EXCESS_DK_K` in `short_scale` (see `docs/PHYSICS_ORIENTATION.md`)

### 5.2 Long-scale / lifetime — excised (all families)

- **Phase 3 (PWR) — excised, not live:** `solvers/long_scale.py`, `models/pwr/{burnup,refueling,materials}`, `cache/baseline.py`, `ui/lifetime.py`, `events/`, related UI/tests. `models/pwr/efficiency.py` kept (Carnot / η display).
- **Phase 6.4 (MSR/Tokamak/Compare):** `solvers/msr_long.py`, `solvers/tokamak_long.py`; MSR “Years of operation” tab; Tokamak lifetime UI; Compare design-life energy row. Physics modules under `physics/msr/` and `physics/tokamak/` (including unused long-scale helpers) were not modified.

---

## 6. Helion (post–Phase 7)

| Layer | Location | Notes |
|-------|----------|-------|
| Canonical physics | `physics/helion/` | `[H-n]` citations; KPI baseline fixture in `tests/helion/fixtures/` — **untouched in Phase 7** |
| Fidelity / modes | `solvers/helion_modes.py`, `HelionTwoModeSpec.md` | Faithful / Exploration (aliases over POLARIS / EXPERIMENTAL). Orion excised R4 |
| Params / presets | `physics/helion/params.py`, `physics/helion/presets.py` | Moved from repo root in R4 |
| Live UI | `ui/helion_panel.py`, `ui/helion_sections.py` | Five-beat narrative; dispute plot + gap table; three-lever strip; pulse-anatomy stepper (ghost marker deleted) |
| Legacy | ~~`helion/`~~ | **Excised in Phase 1** — display limits live in `config.py` |

Finding (not a bug): 0D does not sustain load-bearing T_i/T_e at burn density — Lackner-side reproduction. See `FaithfulHelionSpec.md` §3.4 / equipartition docstrings. Do not “fix” by altering [H-9] or closures.

---

## 7. Environment and commands

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt          # or: pip install -e ".[dev]"
streamlit run app.py                     # boots to homepage / reactor chooser
pytest tests/ -q                         # AppTest resolves app.py via conftest.APP_PATH
```

**Pinned (Phase 0):** `numpy>=2.0,<3`, `streamlit>=1.57,<1.58`, scipy/plotly/pydantic/pytest as in `requirements.txt` (h5py and pandas dropped in Phase F). Verified under numpy 2.4.6 / streamlit 1.57.0.

---

## 8. Test suite notes

- Physics suites (`models/`, `physics/helion/`, `physics/msr/`, `physics/tokamak/`, `tests/validation/`) are the gate for “do not change physics.”
- UI/render layer uses Streamlit `AppTest` through `conftest.make_app_test()` so `app.py` is always the repo-root file (Streamlit resolves relative paths against the calling test file otherwise).
- **Phase F baseline (2026-12-16):** **1144 passed, 3 xfailed, 0 failed** (start: 1190 / 3 xfailed / 10486 warnings; `95e3258` was 1 failed / 1148 passed and failed independent audit; `a0a37ca` was 1135 passed; corrective pass 2 (`c6d1028`) awaits re-audit; delta explained in `docs/gates/phase-f.md`); warnings 10486 → 2 (Bosch–Hale advisory now filtered narrowly by message+module; the 2 remaining are the intentional out-of-range cases).
- **Phase R6 baseline (2026-12-10):** **1026 passed, 3 xfailed, 0 failed** (`pytest tests/ -q`). +4 vs R5 from `tests/test_r6_derivations.py`. R6 adds `DERIVATIONS.md`, equations-guide calibration chips (`K_XE`/`K_SM`+), README + §0 verification narrative — no physics changes. Remaining xfails unchanged (Helion ledger + Trenta plateau).
- **Phase R5 baseline (2026-12-10):** **1022 passed, 3 xfailed, 0 failed** (`pytest tests/ -q`). +6 vs R4 from `tests/test_r5_polish.py`. Remaining xfails: Helion ledger + Trenta plateau envelopes.
- **R5:** pressurizer label; slider units / efficiency %; MSR xenon KPI + self-reg demo; tooltip/outcome wrap; chart cosmetics; homepage how-to; Lifetime-tab copy purged from equations guide / how-to.
- **R4:** **1016 passed** (−120 vs R3); dead UI/physics excised; Orion + Lifetime UI + Repeat horizon cut; `helion_*` relocated.
- **R3:** 1136 passed; KPI card contract `CLAUDE.md` §9.1; centerline APPROXIMATION; nameplate vs η-operating MWe.
- **Flag (carry):** W-3 DNBR rises as mass flux falls (`G^−0.212`) — LOFA direction unpatched.
- **R2:** Project 3-term finite-irradiation decay heat; Sm −700 pcm; Xe envelope to −4754 pcm.
- PWR flow below `FLOW_FRACTION_MIN` uses a defined no-forced-flow algebraic seed; Restore clears derived ODE state; scenarios do not rewrite operating sliders (R1).

---

## 9. Agent guidance

1. **One phase at a time** under the active brief (`RRepair.md` for the repair campaign); stop at gates; wait for Tyler. Dead-code rule: `scripts/app_graph_audit.py` + the justification dict in `tests/test_phase_f_cleanup.py` — anything unreachable from `app.py` is deleted or named there.
2. **Physics frozen** unless a phase explicitly directs a change (R2.1 decay-heat unification requires an approved diff first).
3. **Never delete/weaken tests** to green the suite; update expectations only when behaviour legitimately changed under a phase instruction. Physics tests may not be edited to make a physics change pass.
4. **No new reactor families / modes / lifetime features.** Phase 8 (Live Plant) is implemented; Phase 9 (Helion 1D) and game mode stay gated.
5. **Branch story:** workshop on `production`; fast-forward `main` to `production` at each approved phase gate. Tyler sets GitHub default branch to `main` in repo settings.

---

## 10. Document maintenance

Update when: entry point / family set changes; Phase / R-series tags land; env pins change; structure or suite counts shift materially; active brief changes (`Refinement.md` → `NewAdditions.md`).

---

## 11. Verification chain

**Verification chain (what is evidenced, and what is not).** Dec 8 full diagnostic and plan of attack → `NewAdditions.md` R-series (R0–R6, tags `phase-r0` … `phase-r6`) → independent audit of `phase-r6` (Step 0/R1/R2/R4/R5/R6 Partial; R3 Fail — see the `RRepair.md` header) → `RRepair.md` repair Phases A–E (gates in `docs/gates/repair-a.md` … `repair-e.md`; tag `repair-a`) → Phase 8 PWR Live Plant (`9b32a0f`) → Phase F final cleanup (`docs/gates/phase-f.md`). Phase F was independently audited once (physics and deletions confirmed exact; six blockers found) and repaired on the same branch; **the repair is verified by the suite and the gate record but has not yet received a second independent audit — it is not yet a clean pass.**
