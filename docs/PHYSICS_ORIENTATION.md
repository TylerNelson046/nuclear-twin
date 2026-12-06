# Physics Orientation Report
## Nuclear Reactor Digital Twin — Pre-Fix Campaign Reference

Generated: 2026-06-05. Companion test file: `tests/test_regression_baselines.py` (39 tests, all passing on the pre-fix codebase).

---

## 1. Physics Spec Summary

**Reactivity model (Eq I.1.1c):**
```
ρ = ρ_ext + ρ_D + ρ_mod + ρ_Xe + ρ_Sm + ρ_boron
```

**Point-kinetics solver:** 13-state ODE — `[n, C1–C6, T_fuel, T_cool, I, Xe, Pm, Sm]`.
Integrated with `scipy.solve_ivp(method='Radau', rtol=1e-6, atol=1e-9)`.
Doppler and moderator feed back into ρ at every ODE step.

**Thermal model (Eqs I.1.4a-b):** Two-node fuel/coolant heat balance.
- Steady state: `T_cool = T_in + P/(ṁ·Cp_c)`, `T_fuel = T_cool + P·R_FC`
- R_FC is derived in `config.py` so that `T_fuel = T_FUEL_REF = 600°C` at rated power.

**Timescale separation:**
- MICRO/MESO: full 13-state ODE (kinetics + thermal + Xe/I/Sm/Pm Bateman)
- DAILY+: quasi-static; only burnup and material ODEs active
- Never mix equation sets in a single `solve_ivp` call (SPEC coupling rules)

**Transient tab flow:**
1. Static KPIs (k-eff, T, MWe, DNBR, Status) → `physics/steady_state.py::run_pwr()`
2. Reactivity bar chart → `physics/reactivity.py::reactivity_components_pcm()` (called with densities back-calculated from `run_pwr()` pcm values)
3. Auto-run 300 s transient (on slider change) → `solvers/short_scale.py::build_steady_state()` + `run_pwr_short()`

**Lifetime tab flow:**
- Pure read of `st.session_state["pwr_baseline"]` pre-computed at startup by `cache/baseline.py` → `solvers/long_scale.py`
- No reactivity or temperature ODE runs in `ui/lifetime.py`; it plots stored boron, burnup, η_SG, ΔDBTT arrays

---

## 2. Function Map

| Quantity | File | Function / Lines |
|---|---|---|
| k-eff, net reactivity (steady panel) | `physics/steady_state.py` | `run_pwr()` L118–123 |
| Reactivity bar chart components | `physics/reactivity.py` | `reactivity_components_pcm()` |
| Reactivity fed into transient ODE | `solvers/short_scale.py` | `_pwr_rhs()` L79–87 via `kinetics.total_reactivity()` |
| Fuel/coolant temps — steady (run_pwr path) | `physics/steady_state.py` | `run_pwr()` L131–141 |
| Fuel/coolant temps — steady (th. hydraulics) | `physics/thermal_hydraulics.py` | `coolant_outlet_temp()` |
| Fuel/coolant temps — ODE steady state | `models/pwr/thermal.py` | `steady_state_temps()` |
| Fuel/coolant temps — transient time series | `solvers/short_scale.py` | `_pwr_rhs()` via `thermal.thermal_node_odes()` |
| DNBR (Transient tab KPI strip) | `ui/transient.py` | `render_transient_tab()` L171–187 |
| DNBR (plant-state temperature panel) | `ui/plant_state_panel.py` | `compute_live_dnbr()` |
| Electrical power | `physics/steady_state.py` | `run_pwr()` L155 |
| Xe/I Bateman (short scale) | `models/pwr/xenon.py` | `xenon_iodine_bateman()`, `xenon_equilibrium()` |
| Sm/Pm Bateman (short scale) | `models/pwr/samarium.py` | `promethium_samarium_bateman()`, `samarium_equilibrium()` |
| Boron reactivity (ODE path) | `models/pwr/kinetics.py` | `boron_reactivity()` — delta from `B_REF` |
| Boron reactivity (steady panel) | `physics/steady_state.py` | `run_pwr()` L90 — absolute `−10×B_ppm` |

---

## 3. Known Bugs — Divergences Between Calculation Paths

### BUG 1 — Boron reactivity reference convention (CRITICAL)

| Path | Formula | Value at B=1200 ppm |
|---|---|---|
| `run_pwr()` static panel | `rho_boron = -10.0 × B_ppm` (absolute) | **-12 000 pcm** |
| ODE (`kinetics.boron_reactivity`) | `rho_boron = -BORON_WORTH_MAG × (B_ppm - B_REF)` | **0 pcm** |
| Bar chart (`reactivity_components_pcm`) | delta from B_REF=1200 | **0 pcm** |

**Consequence:** At the SPEC BOC boron of 1200 ppm, `run_pwr()` gives k_eff = 0.98 (subcritical). The Transient panel KPIs are wrong at the design operating point. The ODE correctly starts critical.

**`run_pwr()` was calibrated for B=1000 ppm** as its internal criticality reference, not B_BOC=1200 ppm.

**Fix:** Change `run_pwr()` boron formula to use `(B_ppm - B_REF)` delta, then recalibrate the excess reactivity constants to maintain criticality at B=1200 ppm.

---

### BUG 2 — Samarium equilibrium worth mismatch

| Path | Sm equilibrium worth |
|---|---|
| `run_pwr()` | hardcoded **-600 pcm** |
| ODE via `samarium_equilibrium()` | calibrated to **-700 pcm** (from `physics/constants.py::samarium_eq_poison_pcm_sim = -700`) |

**Consequence:** Bar chart shows -600 pcm; the ODE the reactor actually runs starts with -700 pcm of Sm. 100 pcm reactivity discrepancy between the display and the simulation.

**Fix:** Change `run_pwr()` hardcoded -600 to pull from `config.SAMARIUM_EQ_POISON_PCM` or recalculate from equilibrium density.

---

### BUG 3 — Coolant inlet temperature

| Path | T_inlet used |
|---|---|
| `run_pwr()` | hardcoded **290.0 °C** |
| `config.T_INLET` (from `physics/constants.py`) | **293.0 °C** |
| ODE (`build_steady_state`) | **293.0 °C** |
| `thermal_hydraulics.coolant_outlet_temp()` | **293.0 °C** |

**Consequence:** `run_pwr()` T_outlet = 325.5 °C; ODE T_cool = 328.5 °C. The static KPI strip and the transient time-series diverge by 3°C on outlet temperature from the first time step.

**Fix:** Replace hardcoded `INLET_TEMP_C = 290.0` in `run_pwr()` with `from config import T_INLET`.

---

### BUG 4 — DNBR mass flux computed two incompatible ways

| Path | Subchannel area formula | G at rated flow | DNBR at rated power |
|---|---|---|---|
| `ui/transient.py` | Derived from geometry: `D_h × π × D_rod / 4` per rod | **3 885 kg/(m²·s)** | **0.97** (BELOW trip limit 1.30) |
| `ui/plant_state_panel.py` | Hardcoded `0.094 m²/assembly` | **959 kg/(m²·s)** | **1.17** |

Also: the local coolant enthalpy formula differs between paths.

**Consequence:** The Transient tab DNBR reads as a trip-level event at normal rated power. The two panels give completely different DNBR values for the same operating point.

**Fix:** Consolidate to one subchannel area derived from geometry constants in `config.py`; unify the enthalpy formula.

---

### BUG 5 — Bar chart total ≠ 0 at criticality

`reactivity_components_pcm()` is called in `ui/transient.py` without passing `rho_excess_dk_k`. Without the fuel excess term the bar chart total reads roughly -3 400 pcm at HFP instead of 0. The chart's individual bars are correct; the total bar is misleading.

**Fix:** Pass `rho_excess_dk_k=rho_bias` from `build_steady_state()` to the bar chart call.

---

### NOTE — Doppler coefficient: code vs. SPEC

`physics/constants.py` uses **α_D = -2.8 pcm/°C** (NRC design-envelope mid-range). SPEC §I.1.2 specifies **-2.5 pcm/°C**. The ODE and bar chart both use -2.8 consistently (internally consistent). This is a design decision, not a bug, but should be acknowledged when comparing simulation output to the SPEC validation targets.

---

## 4. Existing Test Coverage

| Area | Existing file | Coverage |
|---|---|---|
| `reactivity_components_pcm()` | `test_reactivity_budget.py` | Thorough |
| ODE criticality, rod step | `test_kinetics.py` | Good |
| `thermal_hydraulics.py` (DNBR, temps, decay heat) | `test_thermal_hydraulics.py` | Thorough |
| Xe/Sm equilibrium, Doppler, boron letdown | `test_physics_reference.py` | Good |
| Helion Bosch-Hale | `test_reactivity.py` | Basic |
| **`run_pwr()` static-panel KPIs** | **None → `test_regression_baselines.py`** | New |
| **Cross-path temperature divergence** | **None → `test_regression_baselines.py`** | New |
| **Cross-path DNBR divergence** | **None → `test_regression_baselines.py`** | New |
| **Sm/boron sign-convention divergences** | **None → `test_regression_baselines.py`** | New |

---

## 5. Regression Test Protocol

`tests/test_regression_baselines.py` — **39 tests, all green on the pre-fix codebase.**

Tests that document known bugs are annotated with `# BUG:` comments. They will **fail** after the corresponding fix is applied. That failure is intentional: update the expected value to the new (correct) number and commit the update alongside the physics fix.

**Workflow for each fix:**
1. Run `pytest tests/test_regression_baselines.py -v` → all 39 pass (baseline confirmed)
2. Apply one targeted physics fix
3. Run suite again → note which tests fail
4. Verify the failing tests correspond to the intended change
5. Update expected values → commit test update with physics fix

---

## 6. Three-Path Reactivity Architecture (Summary Diagram)

```
Sidebar sliders
      │
      ├──► physics/steady_state.py::run_pwr()
      │         absolute boron, T_in=290, Sm=-600 hardcoded
      │         └──► KPI strip: k-eff, ρ_pcm, T_outlet, T_fuel, MWe, Status
      │
      ├──► physics/reactivity.py::reactivity_components_pcm()
      │         delta-boron from B_REF, feeds on back-calc densities from run_pwr
      │         └──► Reactivity bar chart (Doppler, Mod, Boron, Rods, Xe, Sm)
      │              NOTE: total ≠ 0 without rho_excess_dk_k
      │
      └──► solvers/short_scale.py::build_steady_state() + run_pwr_short()
                models/pwr/kinetics.py  — delta-boron, T_ref from config
                models/pwr/thermal.py   — T_in=293 from config, R_FC from config
                models/pwr/xenon.py     — full Bateman, Xe_eq=-2500 pcm
                models/pwr/samarium.py  — full Bateman, Sm_eq=-700 pcm
                └──► 300s transient time-series plots
```

The three paths use **different boron conventions**, **different T_inlet**, and **different Sm equilibrium values**. Fixing them to share a single source of truth is the goal of the physics-fix campaign.
