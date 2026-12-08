# NUCLEARTWIN — Project State Document

**Purpose:** Authoritative snapshot of the repository as it exists today. Pair with physics specs (`SPEC.md`, `FaithfulHelionSpec.md`, `MSRSpec.md`, `TokamakSpec.md`, `HelionTwoModeSpec.md`) and implementation rules (`CLAUDE.md`). Active refinement campaign: **`Refinement.md`**.

**Last updated:** 2026-12-08 (Phase 6.4 — lifetime cut from all families, Tyler ruling)

---

## 1. Executive Summary

NUCLEARTWIN is a **Streamlit multi-reactor digital twin / teaching simulator** with four reactor families plus a Compare view:

| Reactor | Spec | Physics location | UI | Status |
|---------|------|------------------|----|--------|
| **PWR** | `SPEC.md` (Eqs `I.x`) | `models/pwr/` + `solvers/short_scale.py` (ODE only) | `ui/transient.py` via `app.py` | Live: Transient only (Lifetime excised Phase 3) |
| **MSR** | `MSRSpec.md` (`[M-n]`) | `physics/msr/` + `solvers/msr_short.py` | `ui/msr_dashboard.py` | Live: Transient only (Lifetime excised Phase 6.4) |
| **Tokamak** | `TokamakSpec.md` (`[T-n]`) | `physics/tokamak/` + `solvers/tokamak_short.py` | `ui/tokamak_dashboard.py` | Live: Discharge only (Lifetime excised Phase 6.4) |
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
├── models/pwr/                 # ODE modules: kinetics, thermal, xenon, samarium, rods, efficiency
├── solvers/                    # short_scale, zoom, msr_short, tokamak_short, helion_zoom
│                               # (no family long_scale — PWR Phase 3; MSR/Tokamak Phase 6.4)
├── cache/                      # scenarios (PWR 60-yr baseline excised Phase 3)
├── scenarios/library.py        # Transient scenario library
│
├── ui/                         # Active dashboard (homepage, four twins, Compare, charts)
├── helion_modes.py / helion_params.py / helion_presets.py
├── sim_runner.py
├── docs/
└── tests/
# Excised Phase 1: _archive/, legacy helion/, root sweep scripts
# Excised Phase 3: PWR long_scale, burnup/refueling/materials, events/, ui/lifetime.py, …
# Excised Phase 6.4: solvers/msr_long.py, solvers/tokamak_long.py; MSR/Tokamak lifetime UI; Compare lifetime-energy row
```

**There is no `physics/pwr/` directory.** Spec-aligned PWR lives in `models/pwr/` + `solvers/short_scale.py`. Display helpers: `physics/reactivity.py`, `physics/thermal_hydraulics.py`.

---

## 4. Critical architectural facts

1. **PWR ODE single path (Phase 2).** Transient KPIs / ledger from `solvers/short_scale` + `models/pwr`.
2. **No plant-lifetime surface on any family (Phases 3 & 6.4).** PWR/MSR/Tokamak are short-scale / discharge teaching views only. Long-scale solvers `long_scale` / `msr_long` / `tokamak_long` deleted. Compare no longer shows electricity-over-design-life. (Helion Mode C pulse-accounting lifetime in `physics/helion/` is separate — Phase 7 scope.)
3. **One Helion physics tree.** Canonical: `physics/helion/` (legacy `helion/` excised in Phase 1).
4. **Four UI families share `app.py`.**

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
