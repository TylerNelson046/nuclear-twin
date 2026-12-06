# NUCLEARTWIN — Project State Document

**Purpose:** Authoritative snapshot of the repository as it exists today, intended for AI agents that generate implementation prompts. Read this before planning work; pair it with `SPEC.md` (physics) and `CLAUDE.md` (implementation rules).

**Last updated:** 2026-06-29 (Helion two-mode spec added; fidelity architecture documented)

---

## 1. Executive Summary

NUCLEARTWIN is a **multi-timescale nuclear reactor digital twin** for:

| Reactor | Horizon | Short-scale physics | Long-scale physics | Status |
|---------|---------|---------------------|-------------------|--------|
| **PWR** (generic large LWR) | 60 years | 6-group point kinetics, 2-node thermal, Xe/I/Sm Bateman (13-state ODE) | Burnup, boron letdown, 30-day refueling outage, η_SG / RPV / cladding aging | **Phase 1 complete, no changes planned** |
| **Helion FRC** (D–He³ fusion) | 1 year | FaithfulHelionSpec 11-state ODE | Fuel breeding, lifetime modes (Steps 9–10) | **Physics core largely built**; **two-mode UI spec defined, not yet migrated** (see §1.1) |
| **MSR** (molten salt) | TBD | Not started | Not started | **Phase 3 planned, not started** |

### 1.1 Helion Module Status

**Physics core:** Legacy package at `helion/` implements `SPEC.md` Phase 6–7 and is **frozen** — do not extend or modify. New physics core at `physics/helion/` per **`FaithfulHelionSpec.md`**. Steps 1–10 largely implemented with passing gate tests in `tests/helion/`.

**UI / fidelity architecture (June 2026):** **`HelionTwoModeSpec.md`** is now the authoritative spec for Faithful vs Exploration modes, exploration levers L1–L4, and honest-framing UI. The **code still uses predecessor names** `POLARIS` / `EXPERIMENTAL` in `helion_modes.py` with η_DEC/E_cap/r_w exploration knobs — **do not treat that as the target architecture.** Migration map: `HelionTwoModeSpec.md` §6.1.

| Spec file | Governs |
|---|---|
| `FaithfulHelionSpec.md` | `[H-n]` equations, state vector, calibration anchors |
| `HelionTwoModeSpec.md` | Faithful floor + Exploration levers, UI presentation, build gates |
| `HELION_IMPLEMENTATION_PLAN.md` | Phased agent prompts (defers to both) |

The existing `helion/` package is not a reference for the new implementation.

**Stack (fixed):** Python 3.10+, Streamlit, SciPy `solve_ivp` (`method='Radau'`, `rtol=1e-6`, `atol=1e-9`), NumPy, Plotly. **No matplotlib.**

**Critical architectural fact:** The repo currently has **two parallel PWR physics paths** and **two UI generations**. Agents must not assume a single entry point or a single source of truth for “the app.”

| Layer | Role | Status |
|-------|------|--------|
| `models/` + `solvers/` + `events/` + `cache/` | Spec-aligned ODE digital twin (Phases 1–7) | **Implemented; heavily tested** |
| `physics/` | Simplified steady-state + safety/transient helpers | **Active in current `app.py`**; overlaps spec models |
| `app.py` (root) | Streamlit entry | **Minimal 3-column dashboard** calling `physics.run_pwr` only |
| `_archive/ui/` + `_archive/app_v1.py` | Full operational dashboard | **Complete but not wired** — imports `ui.*` which no longer exists at repo root |

---

## 2. Authoritative Documentation Map

| File | Role | Notes |
|------|------|-------|
| **`SPEC.md`** | PWR physics equations, phases 0–8, assumptions A1–A15, validation targets | **Authoritative for PWR** (Rev 2.0). Lives at repo root. |
| **`FaithfulHelionSpec.md`** | Helion physics equations `[H-n]`, 10-step gated build, state vector, calibration | **Authoritative for `physics/helion/`** — does not define UI fidelity modes. |
| **`HelionTwoModeSpec.md`** | Faithful vs Exploration modes, levers L1–L4, UI/UX, honest-framing gates | **Authoritative for Helion fidelity/UI work** — does not redefine `[H-n]`. |
| **`HELION_IMPLEMENTATION_PLAN.md`** | Phased agent prompts for Helion build | Defers to both Helion specs above. |
| **`CLAUDE.md`** | Implementation rules, directory contract, units, phase checklist | PWR → `SPEC.md`; Helion physics → `FaithfulHelionSpec.md`; Helion UI → `HelionTwoModeSpec.md`; legacy `helion/` frozen. |
| **`cursorrules.md`** | Cursor IDE mirror of `CLAUDE.md` | Same path and spec conventions as `CLAUDE.md`. |
| **`docs/UI_REDESIGN_PLAN.md`** | Target dashboard layout | Full `ui/` package exists at repo root; see §7. |
| **This file** | Current-state inventory for agents | Does not replace spec files for equation text. |

**Agent rule:** PWR physics cites equation numbers from **`SPEC.md`**. Helion physics in **`physics/helion/`** cites **`[H-n]`** labels from **`FaithfulHelionSpec.md`**. Helion fidelity modes, exploration levers, and UI honest-framing cite **`HelionTwoModeSpec.md`**. Do not extend the legacy **`helion/`** package.

---

## 3. Repository Layout (Actual vs Planned)

`CLAUDE.md` describes a `nuclear_twin/` package subdirectory. **The real repo root is `NUCLEARTWIN/`** with modules at top level.

```
NUCLEARTWIN/
├── app.py                    # Streamlit entry (PWR + Helion via ui/)
├── config.py                 # Re-exports physics/constants + solver layout + calibrations
├── requirements.txt
├── SPEC.md, FaithfulHelionSpec.md, HelionTwoModeSpec.md, CLAUDE.md, cursorrules.md
├── .streamlit/config.toml    # Dark theme tokens
│
├── physics/                  # Parallel “fast” PWR layer + future Helion core
│   ├── constants.py          # Design baseline & safety limits (primary constant source)
│   ├── steady_state.py       # run_pwr() — algebraic PWR calculator
│   ├── reactivity.py         # SDM, waterfall, rod S-curve
│   ├── thermal_hydraulics.py # DNBR, centerline T, decay heat, void fraction
│   ├── transient.py          # SCRAM, xenon shutdown, RIA (uses solvers/short_scale)
│   ├── pwr/                  # (planned) spec-aligned PWR physics modules
│   └── helion/               # NEW Helion physics core per FaithfulHelionSpec (Steps 1–10)
│
├── models/
│   └── pwr/                  # kinetics, thermal, xenon, samarium, burnup, efficiency, refueling, materials
│
├── helion/                   # FROZEN LEGACY — SPEC.md Phase 6–7; do not extend or modify
│   ├── physics/              # reactivity, plasma, compression, fuel, energy, materials, …
│   ├── core/                 # pulse_solver, lifetime_solver
│   ├── modes/                # single_pulse, multi_pulse, lifetime
│   ├── app/                  # Helion Streamlit UI
│   └── config.py             # Helion-specific constants (legacy)
│
├── solvers/
│   ├── short_scale.py        # PWR 13-state Radau integration (+ legacy Helion hooks)
│   ├── long_scale.py         # PWR 5-state long + legacy Helion 4-state long + refueling phases
│   └── zoom.py               # Timescale selection, anchor, short runs at zoom points
│
├── events/scheduler.py       # Phase 4 event injection
├── cache/baseline.py         # 60-yr PWR + 1-yr Helion baseline precompute (session_state, not SQLite)
│
├── ui/                       # Active Streamlit dashboard (20+ modules)
│   ├── pwr_dashboard.py, helion_dashboard.py (if present), timeline.py, …
│   └── …
│
├── _archive/
│   └── app_v1.py             # Earlier dashboard entry variant
│
├── docs/
│   ├── PROJECT_STATE.md      # This file
│   └── UI_REDESIGN_PLAN.md
│
└── tests/                    # Test modules (see §8)
```

**Notable vs older docs:**

- No `models/helion/` — Helion physics was consolidated into the legacy `helion/` package; new work goes to `physics/helion/`.
- **`physics/helion/`** does not exist yet (Step 1 not started); directory is the canonical target path.
- **SQLite / SQLAlchemy** listed in `requirements.txt` but **not used** in project code; baseline caching is `st.session_state` only.

---

## 4. Implementation Phases — Status Matrix

Phases are defined in `SPEC.md` § Implementation Phases. Evidence is from passing tests in `tests/` (excluding broken UI imports).

| Phase | Goal | Backend status | UI status | Primary validation |
|-------|------|----------------|-----------|-------------------|
| **0** | Scaffold, empty plots, PWR/Helion selector | Structure exists; **active `app.py` regressed** to single-reactor minimal UI | No Helion in `app.py`; no phase tabs | Manual: `streamlit run app.py` runs |
| **1** | PWR short-scale ODE (0–300 s), rod step, Xe/Sm | **Done** — `models/pwr/*`, `solvers/short_scale.py` | Archived UI had Phase 1 plots | `tests/test_kinetics.py`, `test_xenon.py`, `test_samarium.py` |
| **2** | 18-month cycle, 30-day outage, boron→0, CF | **Done** — `long_scale.py`, `refueling.py` | Archived | `tests/test_burnup.py`, `test_refueling.py` |
| **3** | 60-yr aging, ΔDBTT, η_SG decay | **Done** — `materials.py`, `enable_materials` | Archived strategic charts | `tests/test_materials_pwr.py`, `test_efficiency.py` |
| **4** | Event injection, load follow, flow | **Done** — `events/scheduler.py`, `run_pwr_long_with_events`, PI in `short_scale` | `_archive/ui/event_editor.py` | `tests/test_scheduler.py` |
| **5** | Timescale zoom, equation set per level | **Done** — `solvers/zoom.py`, `cache/baseline.py` | `_archive/ui/timeline.py`, `timescale_context.py` | `tests/test_timeline.py` |
| **6** | Helion pulse, Bosch–Hale, compression | **Legacy done** — frozen `helion/` package; **rewrite not started** (`physics/helion/`) | Legacy `helion/app/` | Legacy: `tests/test_helion_phase6.py`, etc. |
| **7** | Helion 1-yr lifetime | **Legacy done** — frozen `helion/`; rewrite Steps 9–10 pending | Legacy | Legacy: `tests/test_helion_phase7.py` |
| **8** | Tests, docs panel, CSV export, validity table | **Partial** — tests broad; **UI docs/export in `_archive/ui/`** | Broken imports (`ui` missing) | 5 collection errors + 6 failures tied to `ui.*` |

**Interpretation for prompt generation:** Physics/solvers for Phases **1–7 are largely complete**. The main gap is **integrating** them into a single production UI and reconciling the **`physics/`** shortcut with **`models/`**.

---

## 5. Dual Physics Architecture (Must Understand)

### 5.1 Spec-aligned path: `models/` + `solvers/`

This is the digital twin described in `SPEC.md`.

**PWR short-scale state (length 13)** — `config.py`:

```python
y = [n, C1, C2, C3, C4, C5, C6, T_fuel, T_cool, I, Xe, Pm, Sm]
# indices: IDX_N=0, IDX_C=slice(1,7), IDX_TFUEL=7, IDX_TCOOL=8, IDX_I=9, IDX_XE=10, IDX_PM=11, IDX_SM=12
```

**PWR long-scale state (length 5)**:

```python
y = [BU, N_U235, N_Pu239, eta_SG, fluence_RPV]
```

**Helion short-scale (legacy, `helion/core/pulse_solver.py`):** 8-state `[W, N_D, N_He3, N_T, N_n, V, E_heat, E_elec]` — frozen.

**Helion short-scale (target, `FaithfulHelionSpec.md` §2a):** 11-state `[n_D, n_He3, n_T, T_i, T_e, r_s, l_s, psi_p, E_fus_cum, N_n_cum, N_T_cum]` — to be implemented in `physics/helion/`.

**Helion long-scale (legacy):** `[N_D_bulk, N_He3_bulk, N_T, dpa]` — frozen.

**Key entry points:**

| Function | File | Use when |
|----------|------|----------|
| `run_pwr_short(...)` | `solvers/short_scale.py` | MICRO/MESO transients, rod steps, load follow |
| `build_steady_state(...)` | `solvers/short_scale.py` | Critical initial condition with boron/rod trim |
| `run_pwr_long(...)` | `solvers/long_scale.py` | Fuel cycles, outage, burnup, optional materials |
| `run_pwr_long_with_events(scheduler, ...)` | `solvers/long_scale.py` | Phase 4 scheduled parameters |
| `run_helion_short` / `run_helion_n_pulses` | `solvers/short_scale.py` | Single / repeated pulses |
| `run_helion_long(...)` | `solvers/long_scale.py` | 1-year core lifetime |
| `run_short_scale_at_anchor(...)` | `solvers/zoom.py` | Phase 5 zoomed short run with frozen long-scale snapshot |
| `compute_pwr_baseline` / `ensure_baseline_pwr` | `cache/baseline.py` | 60-year precompute for UI scrubber |

**Timescale coupling (non-negotiable):**

| Scale | Kinetics | Xe/Sm | Burnup | Materials |
|-------|----------|-------|--------|-----------|
| MICRO / MESO | Full ODE I.1.1 | Full Bateman I.1.5–I.1.6 | Frozen | Frozen |
| DAILY+ | Quasi-static k_eff=1 | Analytic equilibria I.2.2–I.2.3 | ODE active | Frozen until YEARLY |
| YEARLY | Quasi-static | Analytic | ODE active | ODE active (I.4.x) |

Never mix equation sets in one `solve_ivp` call.

### 5.2 Fast path: `physics/`

Added for a **simple operational calculator** and safety monitoring. **Not a drop-in replacement** for `solvers/`.

| Module | Entry | Behavior |
|--------|-------|----------|
| `steady_state.py` | `run_pwr(inputs) -> dict` | Algebraic reactivity balance, linear Xe/Sm vs power, post-scram analytic Xe/Sm transients, lumped thermal & η; **hardcodes some constants inline** (e.g. `RATED_THERMAL_MW`, `B_BOC` implicit via 1000 ppm slider default) |
| `reactivity.py` | `reactivity_components_pcm`, `shutdown_margin_pcm`, … | S-curve rod worth, burnup linearization; uses `config` |
| `thermal_hydraulics.py` | `dnbr`, `fuel_centerline_temp`, `decay_heat_fraction`, … | W-3 DNBR, ANS-5.1 decay heat; **TODO at line ~206** for undefined second term in a formula |
| `transient.py` | `run_scram`, `run_ria`, `xenon_shutdown_transient` | **Delegates ODE core to `solvers/short_scale`** |

**`app.py` today** only calls `physics.run_pwr` with sliders — it does **not** call `run_pwr_short`, baselines, Helion, or events.

### 5.3 Constants layering

```
physics/constants.py   ← design baseline, safety limits, poison pcm targets
        ↓ imported by
config.py              ← SPEC equation constants, state indices, calibrations, APPROXIMATION notes
        ↓ imported by
models/*, solvers/*, physics/reactivity.py, physics/thermal_hydraulics.py
```

**Calibration notes agents must preserve** (see `config.py` comments):

- **K_XE / K_SM:** Scaled so equilibrium poisons hit **−2500 pcm Xe**, **−600 pcm Sm** at rated flux (spec nominal K values are dimensionally inconsistent with realistic number densities).
- **BU_EOC vs BU_EOC_CALIBRATED:** Spec lists 45 000 MWd/tU discharge; per-cycle letdown uses **`BU_EOC_CALIBRATED`** ≈ 22 950 MWd/tU for 540-day cycle at 3400 MWth / 80 tU.
- **Boron sign:** `BORON_WORTH_MAG` stores magnitude; `kinetics.boron_reactivity` applies **negative** worth (poison).
- **α_D in `physics/constants.py` (−2.8 pcm/°C)** vs **SPEC/CLAUDE (−2.5)** — `config.ALPHA_DOPPLER` follows `physics.constants`.

**Rule from `CLAUDE.md`:** Do not hardcode physical constants in model files; add to `physics/constants.py` and re-export through `config.py`. **`physics/steady_state.py` currently violates this** with inline MW, flow, and efficiency numbers — treat as tech debt if consolidating stacks.

---

## 6. Module Inventory

### 6.1 `models/pwr/`

| File | Equations (SPEC) | Exported capabilities |
|------|------------------|----------------------|
| `kinetics.py` | I.1.1a–c, I.1.2, I.1.3, I.1.7 | `six_group_kinetics`, feedbacks, `total_reactivity` |
| `thermal.py` | I.1.4a–b | `thermal_node_odes`, `steady_state_temps` |
| `xenon.py` | I.1.5a–c, I.2.2 | Bateman, equilibria, `xenon_reactivity` |
| `samarium.py` | I.1.6a–c, I.2.3 | Bateman; **Sm stable at φ=0** |
| `burnup.py` | I.2.1a–c, I.2.4 | `burnup_rate`, nuclide ODEs, `boron_letdown` |
| `efficiency.py` | I.2.5a–c | Rankine chain, `electrical_power` |
| `refueling.py` | I.3 | 4-phase outage, `outage_power_fraction`, `apply_fuel_replacement` at **day 22** |
| `materials.py` | I.4.1–I.4.4 | RPV embrittlement, η_SG update, cladding oxidation, concrete |

### 6.2 Legacy Helion (`helion/` — frozen)

| File | Equations (SPEC.md II.x) | Notes |
|------|-----------|-------|
| `helion/physics/reactivity.py` | II.1.1a–d | Bosch–Hale σv, D–D branches |
| `helion/physics/plasma.py` | II.1.2–II.1.3 | Energy balance, bremsstrahlung |
| `helion/physics/compression.py` | II.1.4a–c | Adiabatic ε, T_final |
| `helion/physics/fuel.py` | II.2.1–II.2.3 | Inventories, D–D side reactions |
| `helion/physics/energy.py` | II.2.4–II.2.5 | Pulse energy, average electrical power |
| `helion/physics/materials.py` | II.2.6–II.2.7 | dpa, Z_eff, τ_E degradation |

**Do not extend this package.** New Helion physics belongs in `physics/helion/` per `FaithfulHelionSpec.md`.

### 6.3 `physics/helion/` (rewrite target)

Not yet created. Steps 1–10 in `FaithfulHelionSpec.md` §9 define the build order and gate tests.

### 6.4 `events/scheduler.py`

Event types: `LOAD_FOLLOW`, `FLOW_RATE`, `ROD_STEP`, `BORON_CHANGE`, `POWER_UPRATE`, `UNPLANNED_OUTAGE`, `CUSTOM`.

- `get_param(name, t_years, default)` — latest active event wins on conflicts.
- Events change **inputs only**, never ODE structure (A15).

Load-following PI: `K_P_LOAD_FOLLOW`, `K_I_LOAD_FOLLOW` in `config.py`; large ΔP uses boron + rods per spec (implemented in long-scale event path / short-scale `run_pwr_short_load_follow`).

### 6.5 `cache/baseline.py`

- `compute_pwr_baseline` / `ensure_baseline_pwr` — full `run_pwr_long` over ~60 years.
- `interpolate_baseline` — linear interp of BU, B, η_SG, fluence, etc. at scrub time.
- Helion analog: `compute_helion_baseline`, `ensure_baseline_helion`, `interpolate_helion_baseline`.
- `expected_cycle_index_at_year` — Phase 5 validation helper.

---

## 7. Current UI State

### 7.1 Active: `app.py` (~69 lines)

- Layout: 3 columns (inputs | metrics | reactivity bar chart).
- Inputs: power %, rod worth pcm, boron ppm, coolant flow %, static “Plant age: 0 years”.
- Physics: **`from physics import run_pwr`** only.
- Outputs: k_eff, reactivity, Xe/Sm pcm, outlet T, ΔT, η, MWe, status (NORMAL/WARNING/TRIP).
- **No Plotly** in active app (uses `st.bar_chart`).
- **No Helion**, timeline, baseline, events, or ODE transients.

### 7.2 Archived full dashboard: `_archive/`

Restore path for rich UI:

1. Move or symlink `_archive/ui` → `ui/`
2. Replace or branch `app.py` from `_archive/app_v1.py`

**`_archive/ui/` highlights:**

| Module | Responsibility |
|--------|----------------|
| `pwr_dashboard.py` / `helion_dashboard.py` | Main orchestrators; call solvers + cache |
| `timescale_context.py` | STRATEGIC / OPERATIONAL / TRANSIENT modes |
| `timeline.py` / `timeline_bar.py` | Phase 5 zoom sliders |
| `layout.py`, `theme.py`, `kpi_card.py` | Mockup-aligned dark dashboard |
| `schematic_pwr.py`, `schematic_helion.py` | Synthetic 0D spatial proxies (A1) |
| `reactivity_waterfall.py`, `xenon_transient_chart.py`, `decay_heat_chart.py`, `strategic_aging_chart.py` | Plotly charts |
| `alarm_panel.py` | DNBR, ΔT, SDM trips via `physics/thermal_hydraulics` + `reactivity` |
| `documentation.py`, `physics_docs.py` | Phase 8 validity table & assumptions |
| `export_csv.py` | CSV export |
| `event_editor.py` | Schedule events on timeline |
| `data_registry.py`, `data_panel.py` | Dataset picker + tables |

`docs/UI_REDESIGN_PLAN.md` describes this target; implementation exists under `_archive/` but is **disconnected** from root `app.py`.

---

## 8. Test Suite

**Run (excluding broken UI imports):**

```bash
cd /Users/kingkahuna/NUCLEARTWIN
.venv/bin/pytest tests/ \
  --ignore=tests/test_decay_heat_chart.py \
  --ignore=tests/test_documentation.py \
  --ignore=tests/test_reactivity_waterfall_ui.py \
  --ignore=tests/test_strategic_aging_chart.py \
  --ignore=tests/test_xenon_transient_chart.py
```

**Last observed:** **195 passed**, **6 failed**, **5 collection errors** (UI modules missing).

| Test file | Focus |
|-----------|--------|
| `test_kinetics.py`, `test_thermal.py`, `test_xenon.py`, `test_samarium.py` | Phase 1 |
| `test_burnup.py`, `test_refueling.py` | Phase 2 |
| `test_materials_pwr.py`, `test_efficiency.py` | Phase 3 |
| `test_scheduler.py` | Phase 4 |
| `test_timeline.py` | Phase 5 |
| `test_helion_phase6.py`, `test_compression.py`, `test_plasma.py`, `test_reactivity.py`, `test_fuel_helion.py` | Phase 6 |
| `test_helion_phase7.py` | Phase 7 |
| `test_physics_reference.py` | Cross-phase reference values |
| `test_reactivity_budget.py`, `test_thermal_hydraulics.py` | `physics/` layer |
| `test_physics_consistency.py` | Integration / alarm / plant age (**4 failures** — `ui` imports) |
| `test_*_chart.py`, `test_documentation.py` | **Collection errors** — import `_archive` UI paths as `ui` |

**Phase validation targets (from SPEC — use in prompts):**

- Phase 1: +20 pcm rod step @ 10 s → ~10% power rise; ρ_Xe_eq ≈ −2500 pcm; ρ_Sm_eq ≈ −600 pcm.
- Phase 2: B → ~0 at EOC; CF ≈ 93–94%; startup ramp ~96 h to full power.
- Phase 3: Year 40 ΔDBTT ≈ 20–80°C; η_SG drop ~1.5–2% abs; stable CF.
- Phase 4: LOAD_FOLLOW shows Xe transient; FLOW_RATE 0.95 → ~1.5% P_elec drop.
- Phase 5: Yr 30 mon 6 boron reflects cycle history; second-level rod step shows kinetics.
- Phase 6: ⟨σv⟩ order 10⁻¹⁷–10⁻¹⁶ cm³/s @ 100 keV; ε ≈ 31.6 for 10→100 keV.
- Phase 7: He³ consumption consistent; Z_eff rises; dpa < coil limit.

---

## 9. Known Gaps, Tech Debt, and Pitfalls

### 9.1 Structural

1. **Split brain:** `app.py` / `physics.steady_state` vs full twin in `models/` + `solvers/` — agents should state which stack they extend.
2. **Helion rewrite:** New physics only in `physics/helion/` per `FaithfulHelionSpec.md`; legacy `helion/` is frozen.
3. **SQLite unused** despite `requirements.txt` — baseline is in-memory Session State only.

### 9.2 Physics / constants

1. **`physics/steady_state.py`** — calibrated algebraic excess reactivity (13100→3100 pcm) may **diverge** from `build_steady_state` + `models` trim logic; do not assume identical k_eff without cross-checking.
2. **`physics/steady_state.py`** — inline constants (not via `config.py`).
3. **`physics/thermal_hydraulics.py:206`** — `# TODO: PHYSICS UNDEFINED` for a second term in a correlation.
4. **Helion η_direct** — must remain user slider, default 0.0, with disclaimer (A11); never hardcode in models.
5. **Samarium at φ=0** — removal term must vanish; outage must **not** instant-reset Sm (reset at end of outage Phase 2 only).
6. **Refueling** — 30-day, 4-phase sequence mandatory; `RAMP_RATE = 2.78e-6` fraction/s max ascent.

### 9.2a RESULT — T_i/T_e ratio not sustained at burn density (not an open bug)

**Status: a finding, not a defect to fix.** Classical, spec-faithful 0D does **not** sustain the load-bearing T_i/T_e ratio at burn density; the model **independently reproduces the Lackner-side of the contested R7 dispute**. This is a 0D-framework limitation and a published-controversy reproduction — **NOT a verdict on real-device viability** (0D omits MHD/kinetic/profile physics by design, and proprietary constants are public estimates).

Mechanism: [H-9] equipartition is correct and unchanged, but ν_ε^{ie} ∝ n_i, so the "1–100 ms ≫ pulse" justification holds only at pre-compression density (10¹⁹–10²¹ m⁻³). At compressed burn density (~10²³ m⁻³) τ_eq ~ µs < t_hold, so the ratio relaxes within one burn hold. The compression ([H-4]/[H-6]) and equal-τ_E transport ([H-11]) closures are exactly ratio-neutral; equipartition is the sole significant ratio-mover. Do **not** "fix" by altering those closures, [H-9] math, or any constant.

Two regimes by burn density:
- **Polaris Nominal (n_e ~ 10²²):** equipartition slow-ish (τ_eq ~ 1 ms ≫ t_hold); ratio mostly tracks the merge seed. Cap here is **calibration + envelope** — merge under-seeds (~3.15) and the strict POLARIS v_merge ≤ 1.0×10⁶ m/s caps the merge ratio at ~7.8 → burn ratio ~6.2 (deliberately **not** retuned; the gap is structural, not a preset bug).
- **Trenta (n_e ~ 10²³):** equipartition fast (τ_eq ~ 12 µs); **structural collapse** of any seeded ratio (8:1 → ~2.75 within one t_hold).

Surfaced honestly in: `FaithfulHelionSpec.md` §3.4 Correction (2026-06) + §6 table; `HelionTwoModeSpec.md` §2 (Faithful Mode floor); `physics/helion/equipartition.py` docstring; UI caveat under the temperature plot (`ui/helion_panel.py`, blurb `helion_ti_te_caveat`).

### 9.3 Approximations (documented in code)

- Rod worth S-curve (`physics/reactivity.py`) — not SPEC Eq I.1.1.
- SCRAM 2.2 s, ANS-5.1 decay heat, RIA step — `physics/transient.py` marked APPROXIMATION.
- Concrete aging `K_RAD_CONCRETE`, Helion `K_ZEFF`/`K_TAU`, damage σ — placeholders per SPEC validity table.
- Bosch–Hale σv at 100 keV: spec “~3×10⁻¹⁷” vs published ~1.72×10⁻¹⁶ — tests allow order-of-magnitude band.

---

## 10. Environment and Commands

```bash
# Create / use venv (repo may ship .venv on Python 3.14)
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# Minimal UI (current)
.venv/bin/streamlit run app.py

# Full archived UI (after restoring ui/)
# cp -r _archive/ui ui && cp _archive/app_v1.py app_full.py
# .venv/bin/streamlit run app_full.py

# Tests
.venv/bin/pytest tests/ -q
```

**Dependencies:** `numpy`, `scipy`, `streamlit`, `plotly`, `SQLAlchemy`, `pytest` (see `requirements.txt`).

---

## 11. Agent Prompt Generation Guide

When generating prompts for downstream agents, include:

### 11.1 Scope block (always)

- **Target reactor:** PWR | Helion | both
- **Target phase:** 0–8 from §4
- **Target layer:** `models/solvers` (spec ODE) | `physics/` (fast) | `ui` (Streamlit) | `tests`
- **Timescale:** MICRO | MESO | DAILY | MONTHLY | YEARLY — determines equation set

### 11.2 Files to read first

| Task type | Read first |
|-----------|------------|
| Any PWR physics change | `SPEC.md` section + matching `models/pwr/*.py` |
| Any new Helion physics | `FaithfulHelionSpec.md` + `physics/helion/` (do not touch legacy `helion/`) |
| Helion fidelity / UI modes | `HelionTwoModeSpec.md` + `helion_modes.py` / `ui/helion_panel.py` |
| ODE / integration | `solvers/short_scale.py` or `long_scale.py`, `config.py` state indices |
| Constants | `physics/constants.py` → `config.py` |
| UI restore | `_archive/ui/pwr_dashboard.py`, `docs/UI_REDESIGN_PLAN.md`, `cache/baseline.py` |
| Events | `events/scheduler.py`, `run_pwr_long_with_events` |
| Steady-state app behavior | `physics/steady_state.py`, root `app.py` |

### 11.3 Non-negotiable implementation constraints

- ODE: **`solve_ivp(..., method='Radau', rtol=1e-6, atol=1e-9)`**; check `sol.success` → `RuntimeError`.
- Reactivity internal: **dk/k**; display pcm only as ×10⁵.
- Temperature units: **°C** thermal, **K** efficiency, **keV** plasma.
- Plotting: **Plotly only** in UI modules.
- `app.py`: entry point only — **no new physics** in `app.py` per `CLAUDE.md`.
- Every new physics function: docstring with **equation number**, units, type hints.

### 11.4 Suggested prompt templates

**Restore full dashboard**

> Restore `ui/` from `_archive/ui/`. Wire `app.py` to `_archive/app_v1.py` pattern: `ensure_baseline_pwr` / `ensure_baseline_helion`, `render_pwr_dashboard` / `render_helion_dashboard`, `inject_dark_theme`. Fix imports in `tests/test_*_chart.py`. Do not duplicate physics; call existing `solvers` and `cache`. Verify `pytest` UI tests collect. Acceptance: PWR/Helion tabs, timeline, baseline spinner, Phase 5 zoom runs `run_short_scale_at_anchor`.

**Unify steady-state with ODE stack**

> Replace `physics/steady_state.run_pwr` internals to call `build_steady_state` + algebraic long-scale snapshot OR document intentional divergence. Move hardcoded constants to `config.py`. Keep `run_pwr` dict API stable for `app.py`. Add test comparing k_eff at HFP within 5 pcm between paths.

**Phase 8 completion**

> Move `ui/physics_docs.py`, `ui/documentation.py`, `ui/export_csv.py` to active `ui/`. Add sidebar reference panel. Ensure `VALIDITY_ROWS` matches SPEC validity table. Pass `test_physics_reference.py` and `test_documentation.py`.

**New feature example (load follow on minimal app)**

> Extend root `app.py` to schedule a `LOAD_FOLLOW` event via `EventScheduler`, run `run_pwr_short_load_follow` on button press, Plotly plot n(t). Do not modify `_pwr_rhs` structure; inject `rho_ext` via existing short_scale API.

---

## 12. Refueling Sequence Reference (Agents)

Section I.3 — implemented in `models/pwr/refueling.py` + `solvers/long_scale.py`:

| Phase | Days | Power | Key actions |
|-------|------|-------|-------------|
| 1 Shutdown | 0–2 | 0 | Xe/Sm transients at φ=0 |
| 2 Refueling | 2–22 | 0 | At **end** (day 22): Eqs I.3.3a–c fuel mix reset |
| 3 Physics tests | 22–24 | ~2.5% | Low-power tests |
| 4 Ramp | 24–30 | 2.5% → 100% | `RAMP_RATE` (1%/hr) |

---

## 13. Helion-Specific Agent Notes

**Authoritative specs:**
- [`FaithfulHelionSpec.md`](../FaithfulHelionSpec.md) — `[H-n]` physics, 10-step gated build; all new physics in `physics/helion/`.
- [`HelionTwoModeSpec.md`](../HelionTwoModeSpec.md) — Faithful vs Exploration fidelity modes, levers L1–L4, UI gates. **Default reference for Helion UI work going forward.**

- **Legacy `helion/` package:** frozen — implements `SPEC.md` Phase 6–7; do not add or modify files.
- **New physics implementation:** `physics/helion/` only; cite `[H-n]` equation labels in every physics function docstring.
- **Fidelity layer (migration pending):** code uses `POLARIS`/`EXPERIMENTAL` profile keys; target is `faithful`/`exploration` per `HelionTwoModeSpec.md` §6.1. Do not extend the old η_DEC/E_cap/r_w Experimental knobs as the long-term design.
- **Gated build:** do not write Step N+1 until Step N's gate test passes (`FaithfulHelionSpec.md` §9).
- **Constants:** no magic numbers in `physics/helion/` — all values from `config.py`.
- Fuel mix **50/50** D/He³ by number density (FaithfulHelionSpec §2d).
- **η_DEC / E_cap:** fixed proprietary inputs with UI disclaimers — L1 η_recover in Exploration Mode is a separate exploratory dial per `HelionTwoModeSpec.md` §3.2 / §4.2.
- The legacy `helion/` package is **not** a reference for the new implementation.

---

## 14. Quick Reference — Where to Implement What

| Feature | Primary location |
|---------|------------------|
| Point kinetics ODE | `models/pwr/kinetics.py`, assembled in `solvers/short_scale.py` |
| Xenon/Sm transients | `models/pwr/xenon.py`, `samarium.py` |
| Fuel cycle / boron | `models/pwr/burnup.py`, `solvers/long_scale.py` |
| Refueling outage | `models/pwr/refueling.py`, segments in `run_pwr_long` |
| Aging | `models/pwr/materials.py`, `enable_materials=True` |
| User events | `events/scheduler.py`, `run_pwr_long_with_events` |
| Zoom | `solvers/zoom.py`, UI timeline in `_archive/ui/` |
| Helion pulse (legacy) | `helion/core/pulse_solver.py` · UI: `helion/app/` |
| Helion lifetime (legacy) | `helion/core/lifetime_solver.py` · UI: `helion/app/` |
| Helion rewrite (physics) | `physics/helion/` per `FaithfulHelionSpec.md` |
| Helion fidelity / UI (target) | `HelionTwoModeSpec.md` → `helion_modes.py`, `ui/helion_panel.py` |
| DNBR / safety panel | `physics/thermal_hydraulics.py`, `_archive/ui/alarm_panel.py` |
| Simple reactivity UI | `physics/steady_state.py`, `app.py` |

---

## 15. Document Maintenance

Update this file when:

- `app.py` entry point or UI package location changes
- Phase completion status shifts (especially Phase 0/8)
- New modules added outside `CLAUDE.md` tree
- Test pass/fail counts change materially
- `SPEC.md` revision or rename of spec file

**Do not** duplicate full equation listings here — link to `SPEC.md` and cite equation numbers in implementation prompts instead.
