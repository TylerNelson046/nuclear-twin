# NUCLEARTWIN — Project State Document

**Purpose:** Authoritative snapshot of the repository as it exists today. Pair with physics specs (`SPEC.md`, `FaithfulHelionSpec.md`, `MSRSpec.md`, `TokamakSpec.md`, `HelionTwoModeSpec.md`) and implementation rules (`CLAUDE.md`). Active refinement campaign: **`Refinement.md`**.

**Last updated:** 2026-12-06 (Phase 2 — PWR ODE single path; algebraic steady_state retired)

---

## 1. Executive Summary

NUCLEARTWIN is a **Streamlit multi-reactor digital twin / teaching simulator** with four reactor families plus a Compare view:

| Reactor | Spec | Physics location | UI | Status |
|---------|------|------------------|----|--------|
| **PWR** | `SPEC.md` (Eqs `I.x`) | `models/pwr/` + `solvers/short_scale.py` (ODE only) | `ui/transient.py`, `ui/lifetime.py` via `app.py` | Live: Transient + Lifetime modes |
| **MSR** | `MSRSpec.md` (`[M-n]`) | `physics/msr/` + `solvers/msr_*` | `ui/msr_dashboard.py` | Live: Transient + Lifetime |
| **Tokamak** | `TokamakSpec.md` (`[T-n]`) | `physics/tokamak/` + `solvers/tokamak_*` | `ui/tokamak_dashboard.py` | Live: Transient + Lifetime |
| **Helion FRC** | `FaithfulHelionSpec.md` (`[H-n]`) + `HelionTwoModeSpec.md` | **Canonical:** `physics/helion/` | `ui/helion_panel.py` | Live: Faithful/Exploration UI |
| **Compare** | — | Aggregates each family's models | `ui/reactor_comparison.py` | Live |

**Stack:** Python 3.10+, Streamlit **1.57.x** (pinned), SciPy `solve_ivp(method='Radau', rtol=1e-6, atol=1e-9)`, NumPy **≥2** (`np.trapezoid`), Plotly, pandas, pydantic, h5py. See `requirements.txt` / `pyproject.toml`. **SQLAlchemy is not used** and is not a dependency.

**Active campaign:** `Refinement.md` — teaching-first excision/repair (not a rewrite). Physics cores stay; dead mass, dual PWR paths, and PWR lifetime apparatus are phased for removal. Phases 8–9 are gated and must not start without Tyler's explicit go.

---

## 2. Authoritative Documentation Map

| File | Role |
|------|------|
| **`Refinement.md`** | Active implementation brief (phased excision/repair). Supersedes process/scope where it conflicts with older docs. |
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
├── app.py                      # Streamlit entry (~689 lines) — chooser + sidebar + routes
├── config.py                   # Re-exports physics/constants + solver layout + calibrations
├── conftest.py                 # pytest + AppTest harness (APP_PATH → repo-root app.py)
├── requirements.txt / pyproject.toml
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
├── models/pwr/                 # Spec-aligned PWR ODE modules (kinetics…rods…materials)
├── solvers/                    # short_scale, long_scale, zoom, msr_*, tokamak_*, helion_zoom
├── events/scheduler.py         # Lifetime event injection (PWR)
├── cache/                      # baseline.py (60-yr PWR session cache), scenarios
├── scenarios/library.py        # Transient scenario library
│
├── ui/                         # Active dashboard (homepage, four twins, Compare, charts)
├── helion_modes.py / helion_params.py / helion_presets.py   # Helion fidelity/params (Phase 7 collapses modes)
├── sim_runner.py               # Helion run orchestration
├── docs/
└── tests/                      # Physics + UI/render (AppTest via conftest.make_app_test)
# Excised in Phase 1: _archive/, legacy helion/ package, root sweep scripts
# (moved live orch into ui/helion_*.py), docs/SPEC_EXTENSIONS.md
```

**There is no `physics/pwr/` directory.** Spec-aligned PWR lives in `models/pwr/` + `solvers/short_scale.py`. Display helpers: `physics/reactivity.py`, `physics/thermal_hydraulics.py`.

---

## 4. Critical architectural facts

1. **PWR ODE single path (Phase 2 done).** Transient KPIs, critical searches, and the reactivity ledger all use `solvers/short_scale` / `models/pwr`. Algebraic `physics/steady_state.py` deleted.
2. **One Helion physics tree.** Canonical: `physics/helion/` (legacy `helion/` excised in Phase 1).
3. **Four UI families share `app.py`.** Transient/Lifetime for PWR/MSR/Tokamak and a Helion panel.
4. **`_archive/`** and legacy **`helion/`** excised in Phase 1 (recoverable from `pre-refine`).

---

## 5. PWR path (post–Phase 2)

### 5.1 Spec ODE path (sole Transient source)

- State length 13: `[n, C1–C6, T_fuel, T_cool, I, Xe, Pm, Sm]`
- Entry: `build_steady_state`, `ode_steady_snapshot`, `run_pwr_short` in `solvers/short_scale.py`
- Modules: `models/pwr/{kinetics,thermal,xenon,samarium,rods,...}.py`
- Criticality: import-time `_RHO_EXCESS_DK_K` in `short_scale` (see `docs/PHYSICS_ORIENTATION.md`)

### 5.2 Long-scale / lifetime (amputate in Phase 3)

- `solvers/long_scale.py`, `models/pwr/{burnup,refueling,materials,efficiency}`, `cache/baseline.py`, `ui/lifetime.py`, `events/`

---

## 6. Helion

| Layer | Location | Notes |
|-------|----------|-------|
| Canonical physics | `physics/helion/` | `[H-n]` citations; KPI baseline fixture in `tests/helion/fixtures/` |
| Fidelity / modes | `helion_modes.py`, `HelionTwoModeSpec.md` | Code still uses POLARIS/EXPERIMENTAL keys in places |
| Live UI | `ui/helion_panel.py`, `ui/helion_sections.py` | Honesty triad (dispute / ghost / gap) |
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
- **Phase 0 baseline (2026-12-06, streamlit 1.57.0 / numpy 2.4.6):**  
  `1528 passed, 3 xfailed, 1 xpassed, 0 failed` (`pytest tests/ -q`, ~196 s).

---

## 9. Agent guidance under Refinement.md

1. **One phase at a time**; stop at gates; wait for Tyler.
2. **Physics frozen** unless a phase explicitly directs a change.
3. **Never delete/weaken tests** to green the suite; update expectations only when behaviour legitimately changed under a phase instruction.
4. **No new reactor families / modes / lifetime features** outside Phases 8–9 (gated).
5. Where this file or `CLAUDE.md` still describe lifetime apparatus or dual paths, treat them as **inventory of what exists**, while `Refinement.md` defines **what to change next**.

---

## 10. Document maintenance

Update when: entry point / family set changes; Phase tags land; env pins change; dual-path or Helion excision completes; test baseline counts shift materially.
