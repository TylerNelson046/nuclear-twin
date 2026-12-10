# Physics Orientation — PWR one-path flow (Phase 2)

**Status:** Rewritten for Refinement Phase 2. The algebraic `physics/steady_state.py::run_pwr()` path is deleted. All Transient KPIs, critical searches, and the reactivity ledger share the ODE twin.

---

## 1. Single source of truth

| Layer | Role |
|---|---|
| `models/pwr/` | Equations (kinetics, thermal, Xe/Sm, rods S-curve) |
| `solvers/short_scale.py` | 13-state Radau ODE + `build_steady_state` / `ode_steady_snapshot` / critical searches |
| `physics/reactivity.py` | **Display** waterfall helpers (`reactivity_components_pcm`) — may mirror ODE terms for teaching; not a second Transient KPI path |
| `physics/thermal_hydraulics.py` | DNBR / cladding display correlations |
| `ui/transient.py` | Widgets only — reads ODE snapshots / end-of-sol comps |

**Forbidden (Phase 2 gate):** computing PWR reactivity or equilibrium outside `models/`, `solvers/`, `physics/reactivity.py` (display), `physics/thermal_hydraulics.py` (DNBR display).

---

## 2. Transient tab data flow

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

## 3. One criticality mechanism

Import-time calibration in `solvers/short_scale.py`:

```
_RHO_EXCESS_DK_K = −ρ_static(HFP, B=B_REF, rods out)
```

so that `force_critical=True` starts the ODE at ρ_net = 0 (scenario IC).

Physical / slider snapshots use `force_critical=False`:

```
rho_bias = RHO_EXCESS_BOC_PCM/1e5 − _RHO_EXCESS_DK_K
ρ_net   = ρ_static + _RHO_EXCESS_DK_K + rho_bias
        = ρ_static + RHO_EXCESS_BOC_PCM/1e5
```

There is **no** UI hand back-calculation of Xe/Sm densities and **no** "must not use rho_bias" workaround. The ledger `bias` key is `rho_bias + _RHO_EXCESS_DK_K` — the same term the ODE RHS adds.

At HFP with B = `PWR_DEFAULT_BORON_PPM` (~1067 ppm), |ρ_net| < 50 pcm. At B_REF = 1200 ppm HFP, physical net ρ is ~−1300 pcm (Doppler + MTC vs the BOC excess definition) — critical power is then ~47 % rated.

---

## 4. Control-rod S-curve

Worth lives in `models/pwr/rods.py`:

```
W(f) = W_total · [f − sin(2πf)/(2π)]     (returned as negative pcm / dk/k)
```

UI and `physics/reactivity.py` both call this module — no duplicate formula in `ui/`.

---

## 5. What was removed (Phase 2)

- `physics/steady_state.py` (`run_pwr` algebraic snapshot)
- Dual KPI path that could disagree in sign with the ODE after rod ejection
- UI criticality reconciliation / Xe–Sm pcm back-calc for Transient tiles

Lifetime apparatus (60-year baseline, burnup, aging, events) was excised in Refinement Phase 3. The PWR page is Transient-only.
