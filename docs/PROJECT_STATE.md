# NUCLEARTWIN — Project State Document

**Purpose:** Authoritative snapshot of the repository as it exists today. Pair with physics specs (`SPEC.md`, `FaithfulHelionSpec.md`, `MSRSpec.md`, `TokamakSpec.md`, `HelionTwoModeSpec.md`) and implementation rules (`CLAUDE.md`).

**Last updated:** 2026-12-10 (Phase R3 — honest cards; active campaign `NewAdditions.md`)

---

## 1. Executive Summary

NUCLEARTWIN is a **Streamlit multi-reactor digital twin / teaching simulator** with four reactor families plus a Compare view:

| Reactor | Spec | Physics location | UI | Status |
|---------|------|------------------|----|--------|
| **PWR** | `SPEC.md` (Eqs `I.x`) | `models/pwr/` + `solvers/short_scale.py` (ODE only) | `ui/transient.py` via `app.py` | Live: Transient only (Lifetime excised Phase 3) |
| **MSR** | `MSRSpec.md` (`[M-n]`) | `physics/msr/` + `solvers/msr_short.py` | `ui/msr_dashboard.py` | Live: Transient only (Lifetime excised Phase 6.4) |
| **Tokamak** | `TokamakSpec.md` (`[T-n]`) | `physics/tokamak/` + `solvers/tokamak_short.py` | `ui/tokamak_dashboard.py` | Live: Discharge only (Lifetime excised Phase 6.4) |
| **Helion FRC** | `FaithfulHelionSpec.md` (`[H-n]`) + `HelionTwoModeSpec.md` | **Canonical:** `physics/helion/` | `ui/helion_panel.py` | Live: Faithful/Exploration; pulse anatomy + repeat-pulse accounting (Phase 7) |
| **Compare** | — | Aggregates each family's models | `ui/reactor_comparison.py` | Live |

**Stack:** Python 3.10+, Streamlit **1.57.x** (pinned), SciPy `solve_ivp(method='Radau', rtol=1e-6, atol=1e-9)`, NumPy **≥2** (`np.trapezoid`), Plotly, pandas, pydantic, h5py. See `requirements.txt` / `pyproject.toml`. **SQLAlchemy is not used** and is not a dependency.

**Campaigns:**
- **`Refinement.md`** — Phases 0–7 complete (tags `pre-refine` … `phase-7`). Phases 8–9 remain gated.
- **`NewAdditions.md`** — active R-series repair campaign (Step 0 / R1–R6). Phase 8 (Live Plant) stays gated on Tyler's separate go after R1–R5.

---

## 2. Authoritative Documentation Map

| File | Role |
|------|------|
| **`NewAdditions.md`** | Active R-series implementation brief (post-refinement repair). |
| **`Refinement.md`** | Completed teaching-first excision/repair brief (Phases 0–7). |
| **`SPEC.md`** | PWR physics equations |
| **`FaithfulHelionSpec.md`** | Helion `[H-n]` physics |
| **`HelionTwoModeSpec.md`** | Helion Faithful vs Exploration UI / levers |
| **`MSRSpec.md`** | MSR `[M-n]` physics |
| **`TokamakSpec.md`** | Tokamak `[T-n]` physics |
| **`CLAUDE.md`** / **`cursorrules.md`** | Implementation invariants (Radau, constants vault, no UI-owned physics, equation citations) |
| **`docs/PHYSICS_ORIENTATION.md`** | PWR one-path ODE flow (Phase 2 rewrite) |
| **This file** | Current-state inventory |

---

## 3. Repository Layout (actual)

Repo root **is** the package root (there is no `nuclear_twin/` subdirectory).

```
NUCLEARTWIN/
├── app.py                      # Streamlit entry (~39 lines) — page config + route dispatch only
├── config.py                   # Re-exports physics/constants + solver layout + calibrations
├── conftest.py                 # pytest + AppTest harness (APP_PATH → repo-root app.py)
├── requirements.txt / pyproject.toml
├── NewAdditions.md             # Active R-series brief
├── Refinement.md, SPEC.md, FaithfulHelionSpec.md, HelionTwoModeSpec.md,
│   MSRSpec.md, TokamakSpec.md, CLAUDE.md, cursorrules.md
│
├── physics/
│   ├── constants.py            # Design baseline & safety limits
│   ├── reactivity.py           # Waterfall display helpers (not a second KPI path)
│   ├── thermal_hydraulics.py   # DNBR, decay heat, centerline helpers
│   ├── transient.py            # SCRAM / Xe shutdown / RIA helpers → short_scale
│   ├── helion/                 # Canonical Helion core ([H-n])
│   ├── msr/                    # MSR physics ([M-n])
│   └── tokamak/                # Tokamak physics ([T-n])
│
├── models/pwr/                 # ODE modules: kinetics, thermal, xenon, samarium, rods, efficiency
├── solvers/                    # short_scale, zoom, msr_short, tokamak_short, helion_zoom
│                               # (no family long_scale — PWR Phase 3; MSR/Tokamak Phase 6.4)
├── cache/                      # scenarios (PWR 60-yr baseline excised Phase 3)
├── scenarios/library.py        # Transient scenario library
│
├── ui/                         # Active dashboard (homepage, four twins, Compare, charts)
│   ├── app_sections.py         # Sidebar / session defaults / family routers (Phase 4)
│   ├── helion_panel.py         # Helion Faithful/Exploration + pulse anatomy / repeat accounting
│   └── helion_*.py             # Helion UI helpers (gap, ghost, lever cards, sweeps, …)
├── helion_modes.py / helion_params.py / helion_presets.py   # root fidelity/params (R4 will relocate)
├── sim_runner.py
├── docs/
└── tests/
# Excised Phase 1: _archive/, legacy helion/, root sweep scripts
# Excised Phase 3: PWR long_scale, burnup/refueling/materials, events/, ui/lifetime.py, …
# Excised Phase 6.4: solvers/msr_long.py, solvers/tokamak_long.py; MSR/Tokamak lifetime UI; Compare lifetime-energy row
# Phase 7: Helion UI collapsed to Faithful/Exploration + pulse anatomy + one repeat-pulse panel
```

**There is no `physics/pwr/` directory.** Spec-aligned PWR lives in `models/pwr/` + `solvers/short_scale.py`. Display helpers: `physics/reactivity.py`, `physics/thermal_hydraulics.py`.

**Entry point:** `app.py` is entry-only (~39 lines). Sidebar, slider-reset bookkeeping, and reactor routing live in `ui/app_sections.py` (Phase 4).

---

## 4. Critical architectural facts

1. **PWR ODE single path (Phase 2).** Transient KPIs / ledger from `solvers/short_scale` + `models/pwr`.
2. **No plant-lifetime surface on any family (Phases 3 & 6.4).** PWR/MSR/Tokamak are short-scale / discharge teaching views only. Long-scale solvers `long_scale` / `msr_long` / `tokamak_long` deleted. Compare no longer shows electricity-over-design-life.
3. **One Helion physics tree.** Canonical: `physics/helion/` (legacy `helion/` excised in Phase 1). Phase 7 keeps that core untouched; UI surfaces pulse anatomy (`PHYSICAL_PHASE_TERMS`) and one "repeat this pulse" accounting view. Density scale carries a calibrated-anchor disclosure (`profile_density`).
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

- **Phase 3 (PWR):** `solvers/long_scale.py`, `models/pwr/{burnup,refueling,materials}`, `cache/baseline.py`, `ui/lifetime.py`, `events/`, related UI/tests. `models/pwr/efficiency.py` kept (Carnot / η display).
- **Phase 6.4 (MSR/Tokamak/Compare):** `solvers/msr_long.py`, `solvers/tokamak_long.py`; MSR “Years of operation” tab; Tokamak lifetime UI; Compare design-life energy row. Physics modules under `physics/msr/` and `physics/tokamak/` (including unused long-scale helpers) were not modified.

---

## 6. Helion (post–Phase 7)

| Layer | Location | Notes |
|-------|----------|-------|
| Canonical physics | `physics/helion/` | `[H-n]` citations; KPI baseline fixture in `tests/helion/fixtures/` — **untouched in Phase 7** |
| Fidelity / modes | `helion_modes.py`, `HelionTwoModeSpec.md` | Live UI names: Faithful / Exploration (aliases over POLARIS / EXPERIMENTAL keys). Orion size-interpretation stack still present in code — targeted for R4 deletion |
| Live UI | `ui/helion_panel.py`, `ui/helion_sections.py` | Honesty triad (dispute / ghost / gap); pulse-anatomy stepper; one repeat-pulse accounting panel |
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

**Pinned (Phase 0):** `numpy>=2.0,<3`, `streamlit>=1.57,<1.58`, scipy/plotly/pandas/pydantic/h5py/pytest as in `requirements.txt`. Verified under numpy 2.4.6 / streamlit 1.57.0.

---

## 8. Test suite notes

- Physics suites (`models/`, `physics/helion/`, `physics/msr/`, `physics/tokamak/`, `tests/validation/`) are the gate for “do not change physics.”
- UI/render layer uses Streamlit `AppTest` through `conftest.make_app_test()` so `app.py` is always the repo-root file (Streamlit resolves relative paths against the calling test file otherwise).
- **Phase R3 baseline (2026-12-10):** **1136 passed, 3 xfailed, 0 xpassed, 0 failed** (`pytest tests/ -q`). +6 vs R2 from `tests/test_r3_honest_cards.py`. Remaining xfails unchanged (Helion ledger + Trenta plateau envelopes).
- **R3.1:** KPI card contract in `CLAUDE.md` §9.1 (value+unit; named threshold; two-sided status; no fake `limit 0.00`; no `value_override="Trip"`).
- **R3.2–R3.4:** nameplate vs operating MWe labelled; absolute k_eff; two-sided ρ; DNBR display cap; centerline APPROXIMATION card; Tokamak per-machine aux/house load in Compare; Theoretical Limits “Peak Fuel 293” → Doppler T_ref; k_eff trip prints 1.005.
- **Flag (not patched):** W-3 DNBR rises as mass flux falls (`G^−0.212`) — LOFA direction is a physics question; display is capped only.
- **R2 baseline:** 1130 passed (+5 `test_r2_one_physics_story`); ANS-5.1 finite-irradiation decay heat; Sm −700 pcm; Xe envelope to −4754 pcm.
- PWR flow below `FLOW_FRACTION_MIN` uses a defined no-forced-flow algebraic seed; Restore clears derived ODE state; scenarios do not rewrite operating sliders (R1).

---

## 9. Agent guidance

1. **One phase at a time** under `NewAdditions.md`; stop at gates; wait for Tyler.
2. **Physics frozen** unless a phase explicitly directs a change (R2.1 decay-heat unification requires an approved diff first).
3. **Never delete/weaken tests** to green the suite; update expectations only when behaviour legitimately changed under a phase instruction. Physics tests may not be edited to make a physics change pass.
4. **No new reactor families / modes / lifetime features.** Phase 8 (Live Plant) and Phase 9 (Helion 1D) stay gated.
5. **Branch story:** workshop on `production`; fast-forward `main` to `production` at each approved phase gate. Tyler sets GitHub default branch to `main` in repo settings.

---

## 10. Document maintenance

Update when: entry point / family set changes; Phase / R-series tags land; env pins change; structure or suite counts shift materially; active brief changes (`Refinement.md` → `NewAdditions.md`).
