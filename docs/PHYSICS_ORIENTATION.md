# Physics Orientation — PWR one-path flow (Phase 2)

**Status:** Rewritten for Refinement Phase 2. The algebraic `physics/steady_state.py::run_pwr()` path is deleted. All Transient KPIs, critical searches, and the reactivity ledger share the ODE twin.

---

## 1. Single source of truth

| Layer | Role |
|---|---|
| `models/pwr/` | Equations (kinetics, thermal, Xe/Sm, rods S-curve) |
| `solvers/short_scale.py` | 13-state Radau ODE + `build_steady_state` / `ode_steady_snapshot` / critical searches |
| `solvers/short_scale.py::reactivity_components` / `reactivity_from_state` | Reactivity ledger (waterfall) from the ODE state — the only ledger path; `ui/transient.py::build_pwr_reactivity_ledger_items` only orders/labels it (`physics/reactivity.py` was excised in R4) |
| `physics/thermal_hydraulics.py` | DNBR / cladding display correlations |
| `ui/transient.py` | Widgets only — reads ODE snapshots / end-of-sol comps |

**Forbidden (Phase 2 gate):** computing PWR reactivity or equilibrium outside `models/`, `solvers/` (and `physics/thermal_hydraulics.py` for the DNBR display correlation).

---

## 2. Snapshot & Scenarios data flow (`ui/transient.py`; the Live Plant uses `solvers/pwr_live.py` over the same models)

```
Sidebar sliders
   │
   ├─► ode_steady_snapshot(force_critical=False)     → KPI strip (k-eff, ρ, temps)
   │         build_steady_state + reactivity_from_state
   │
   ├─► find_critical_{power,boron,rod}_*             → electrical / boron-for-k=1
   │
   └─► run_pwr_short (300 s) or cached scenario
             └─► reactivity_components / snapshot_from_ode_result(-1)
                   → KPI override when a scenario is active
                   → reactivity ledger bars (must sum to total within 1 pcm)
```

Fuel **centerline** is not an ODE state (pellet-average is the twin node, Eq I.1.4a). R3 wires `fuel_radial_profile` into the KPI strip as an **APPROXIMATION** (radial-profile extension) — never as a silent vanish, never as an unlabelled “exact” centerline.

---

## 3. One criticality mechanism (unified in Phase D.2)

Single import-time calibration in `solvers/short_scale.py` (matched identically by `config.RHO_EXCESS_BOC_PCM`):

```
_RHO_EXCESS_DK_K = −ρ_static(HFP, B=B_REF=1200 ppm, rods out)  ≈ +16,496.94 pcm
```

Both physical/slider snapshots (`force_critical=False`) and BOC/HFP scenarios (`force_critical=True` at `B = B_BOC = 1200 ppm`, rods withdrawn) share this single calibration with `rho_bias = 0.0`:

```
ρ_net = ρ_static + _RHO_EXCESS_DK_K + rho_bias
      = ρ_static + _RHO_EXCESS_DK_K   (when rho_bias = 0)
```

There is **no** UI hand back-calculation of Xe/Sm densities, **no** competing `+15,200` vs `+16,496.9 pcm` excess stories, and **no** "must not use rho_bias" workaround. The ledger `bias` key is `rho_bias + _RHO_EXCESS_DK_K` — the same term the ODE RHS adds.

At HFP with B = `PWR_DEFAULT_BORON_PPM = B_BOC = 1200 ppm`, `ρ_net = 0.00 pcm` (`k_eff = 1.00000`, critical power = 100.0% rated).

---

## 4. Control-rod S-curve

Worth lives in `models/pwr/rods.py`:

```
W(f) = W_total · [f − sin(2πf)/(2π)]     (returned as negative pcm / dk/k)
```

The ODE (`models/pwr/kinetics.py`/`solvers/short_scale.py`) and the UI ledger both call this module — no duplicate formula in `ui/`.

---

## 5. What was removed (Phase 2)

- `physics/steady_state.py` (`run_pwr` algebraic snapshot) — deleted; also deleted later: `physics/reactivity.py`, `physics/transient.py` (R4)
- Dual KPI path that could disagree in sign with the ODE after rod ejection
- UI criticality reconciliation / Xe–Sm pcm back-calc for Transient tiles

Lifetime apparatus (60-year baseline, burnup, aging, events) was excised in Refinement Phase 3. The PWR page has two views over the same ODE path: the **Live Plant** sandbox (default; Phase 8, actuator model in `solvers/pwr_live.py`) and **Snapshot & Scenarios** (steady snapshot + the five scripted transients). There is no lifetime surface on any family.
