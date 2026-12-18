# .cursorrules — Nuclear Reactor Digital Twin
# Cursor IDE Rules — Read Before Implementing Any Code
# These rules apply to every file in this project without exception.

## MANDATORY: Read Before Every Coding Session

Before touching any code, read:
1. `NewAdditions.md` — active R-series repair campaign (phase gates); `Refinement.md` is historical (Phases 0–7)
2. The governing physics spec for the family you touch: `SPEC.md` (PWR), `MSRSpec.md` (MSR), `TokamakSpec.md` (Tokamak), `FaithfulHelionSpec.md` + `HelionTwoModeSpec.md` (Helion)
3. `CLAUDE.md` — Implementation rules, structure, standards (this file mirrors it)
4. `docs/PROJECT_STATE.md` — live tree inventory

If you have not read those files, do not write code.

> **Helion:** Canonical physics lives in **`physics/helion/`**. Legacy `helion/` was excised in Phase 1 — do not recreate it.

---

## Project Overview

Streamlit multi-reactor digital twin / teaching simulator (four families):
- PWR (`SPEC.md`) — ODE twin in `models/pwr/`
- MSR (`MSRSpec.md`) — `physics/msr/`
- Tokamak (`TokamakSpec.md`) — `physics/tokamak/`
- Helion FRC (`FaithfulHelionSpec.md` + `HelionTwoModeSpec.md`) — `physics/helion/`

Active campaign: **`NewAdditions.md`** (R-series repair). Process/scope conflicts → NewAdditions wins; physics invariants below remain binding unless a phase directs otherwise. `Refinement.md` documents completed Phases 0–7.

---

## Stack — Fixed, No Deviations

- Language: Python 3.10+
- UI: Streamlit only (version pinned in `requirements.txt` / `pyproject.toml`)
- ODE solver: scipy.integrate.solve_ivp, method='Radau', rtol=1e-6, atol=1e-9
- Plotting: Plotly only (no matplotlib, no altair, no seaborn)
- Numerics: NumPy >=2 (`np.trapezoid`), SciPy
- Constants: `config.py` / `physics/constants.py` only — never hardcode physics constants elsewhere
- No SQLAlchemy (unused; removed from manifest)

---

## Directory Structure — Matches the Live Tree

Repo root is the package root (no `nuclear_twin/` subdirectory). Full inventory: `docs/PROJECT_STATE.md`.

```
NUCLEARTWIN/
├── app.py                 # Entry (~39 lines) — page config + route dispatch only
├── config.py              # Constants vault
├── conftest.py            # AppTest APP_PATH harness
├── NewAdditions.md        # Active R-series brief
├── Refinement.md          # Completed Phases 0–7 brief
├── SPEC.md, MSRSpec.md, TokamakSpec.md, FaithfulHelionSpec.md, HelionTwoModeSpec.md
├── physics/
│   ├── constants.py, pwr_domain.py, thermal_hydraulics.py   # (no physics/reactivity.py or physics/transient.py — excised)
│   ├── helion/            # Canonical Helion [H-n]
│   ├── msr/               # MSR [M-n]
│   └── tokamak/           # Tokamak [T-n]
│   # NO physics/pwr/ — PWR ODE modules are under models/pwr/
├── models/pwr/            # kinetics, thermal, xenon, samarium, rods, efficiency
├── solvers/               # short_scale, pwr_live, msr_*, tokamak_*, helion_modes
├── cache/                 # scenarios (PWR 60-yr baseline excised Phase 3; no baseline_pwr)
├── scenarios/             # Transient scenario library
├── ui/                    # Active dashboards (all families)
├── solvers/helion_modes.py · physics/helion/{params,presets}.py
└── tests/   # legacy helion/ and _archive/ excised in Phase 1
```

### Helion Path Rules
- **Helion physics:** `physics/helion/` only — cite `[H-n]` from `FaithfulHelionSpec.md`
- **Helion fidelity / UI modes:** `HelionTwoModeSpec.md`
- **Live Helion orch UI helpers:** `ui/helion_*.py` (gap table, lever cards, net-energy bar, η_recover sweep, sections/panel); modes in `solvers/helion_modes.py`, params/presets in `physics/helion/`. No ghost/cadence/sweep UI and no root-level mode modules exist.
- **No magic numbers** in `physics/helion/` — constants from `config.py`

---

## Physics Rules

### Equation Citations Required
Every physics function must cite its governing equation in its docstring:
- **PWR:** equation number from `SPEC.md` (e.g., `Eqs I.1.5a-b`)
- **Helion (`physics/helion/`):** equation label from `FaithfulHelionSpec.md` (e.g., `[H-12]`)

```python
def xenon_bateman(I, Xe, phi, Sigma_f):
    """
    Xenon-135 / Iodine-135 Bateman equations. Eqs I.1.5a-b
    Returns dI_dt, dXe_dt.
    """
```

```python
def bosch_hale_reactivity(T_keV: float) -> float:
    """
    D-He3 fusion reactivity. [H-12]
    Returns <sigma*v> [m³/s].
    """
```

### ODE Solver — Non-Negotiable
```python
# ALWAYS
sol = solve_ivp(rhs, t_span, y0, method='Radau', rtol=1e-6, atol=1e-9, dense_output=True)
if not sol.success:
    raise RuntimeError(f"ODE integration failed: {sol.message}")

# NEVER
sol = solve_ivp(rhs, t_span, y0, method='RK45')   # wrong solver
sol = solve_ivp(rhs, t_span, y0)                   # default solver = wrong
```

### PWR Short-Scale ODE State Vector — Length 13, Fixed Order
```python
y = [n, C1, C2, C3, C4, C5, C6, T_fuel, T_cool, I, Xe, Pm, Sm]
#    0   1   2   3   4   5   6   7       8       9  10  11  12
```

### Helion Short-Scale ODE State Vector — Length 11, Fixed Order (`FaithfulHelionSpec.md` §2a)
```python
y = [n_D, n_He3, n_T, T_i, T_e, r_s, l_s, psi_p, E_fus_cum, N_n_cum, N_T_cum]
#    0    1      2    3    4    5    6    7       8         9        10
```
The legacy 8-state vector in `helion/core/pulse_solver.py` is not the reference for new work.

### Timescale Equation Switching — Never Mix Sets
| Scale | Kinetics | Xe/Sm | Burnup | Materials |
|-------|----------|-------|--------|-----------|
| MICRO/MESO | Full ODE [I.1.1] | Full Bateman | Frozen | Frozen |
| DAILY | Quasi-static | Analytic eq [I.2.2, I.2.3] | ODE | Frozen |
| MONTHLY | Quasi-static | Analytic eq | ODE | Frozen |
| YEARLY | Quasi-static | Analytic eq | ODE | ODE |

### Samarium-149 Is a Stable Isotope
- When phi = 0: dSm/dt = lambda_Pm * Pm (production only — NO removal term)
- Sm will build up over ~2 weeks after shutdown. This is physically correct behavior.
- Never add a decay term to Sm-149.

### Refueling Outage — 4-Phase 30-Day Sequence
```
Phase 1 (Day 0–2):   Shutdown. P → 0. Xe/Sm transients run.
Phase 2 (Day 2–22):  Fuel replacement. 1/3 new fuel. Boron/Sm reset per spec Eqs I.3.3a-c.
Phase 3 (Day 22–24): Physics tests at <5% power.
Phase 4 (Day 24–30): Power ascension at 1%/hr (RAMP_RATE = 2.78e-6 fraction/second).
```
This sequence is NEVER compressed into an instantaneous reset.

### Helion η_direct — Always User Input
```python
# CORRECT — slider with disclaimer
eta_direct = st.slider("η_direct (user-supplied)", 0.0, 1.0, 0.0)
st.caption("⚠ Helion direct energy conversion efficiency is proprietary. This is hypothetical.")

# WRONG — never do this
ETA_DIRECT = 0.6  # anywhere in the codebase
```

---

## Constants — config.py Is The Only Source

```python
# CORRECT
from config import ALPHA_DOPPLER, LAMBDA_XE, SIGMA_XE

# WRONG — will be rejected
lambda_xe = 2.09e-5  # hardcoded in xenon.py
alpha_D = -2.5e-5    # hardcoded in kinetics.py
```

---

## Units Convention — Document in Every Function Signature

| Quantity | Unit | Display |
|---------|------|---------|
| Reactivity | dimensionless Δk/k | ×1e5 for pcm |
| Temperature (thermal) | °C | °C |
| Temperature (efficiency) | K | K |
| Temperature (plasma) | keV | keV |
| Time (internal) | seconds | convert for display |
| Power | Watts | display as MW |
| Burnup | MWd/tU | MWd/tU |
| Flux | n/cm²·s | n/cm²·s |
| Boron | ppm | ppm |
| Mass flow | kg/s | kg/s |
| Fluence | n/cm² | n/cm² |

---

## Code Style Standards

### Function Docstring Template — Physics Functions
```python
def function_name(arg1: type, arg2: type) -> type:
    """
    One-sentence physical description.
    Eq I.1.1a from SPEC.md          # PWR
    [H-6] from FaithfulHelionSpec.md  # Helion

    Args:
        arg1: description [unit]
        arg2: description [unit]

    Returns:
        result: description [unit]
    """
```

### No Physics in UI Files
```python
# CORRECT — ui calls solver which calls model
# ui/transient.py (live PWR page)
from solvers.short_scale import run_pwr_short

# WRONG — physics in UI
# ui/transient.py (live PWR page)
n_new = n + (rho - beta) / Lambda * n * dt  # never
```

### No Matplotlib
```python
import matplotlib.pyplot as plt  # NEVER — use Plotly
import plotly.graph_objects as go  # CORRECT
```

### ODE Integration Success Check — Always
```python
sol = solve_ivp(...)
if not sol.success:
    raise RuntimeError(f"Integration failed at t={sol.t[-1]:.3f}s: {sol.message}")
```

---

## Validation Tests — Required Per Phase

Each Phase has a specific numerical validation in the spec. Implement as pytest tests:

> **Historical table** — Phases 2–5 (burnup, refueling, lifetime, events/LOAD_FOLLOW) were excised in
> Refinement Phase 3 / Phase F; their validation rows are retained only as the original spec record.

| Phase | Key Validation |
|-------|---------------|
| 1 | +20 pcm step → power settles ~110% initial; ρ_Xe_eq ≈ −2500 pcm; ρ_Sm_eq ≈ −700 pcm |
| 2 | 540-day cycle boron → ~0 ppm at EOC; CF ≈ 93–94%; startup ramp ≈ 96 h |
| 3 | Year 40: ΔDBTT 20–80°C; η_SG degraded ~1.5–2% absolute |
| 4 | LOAD_FOLLOW 80% shows Xe transient; FLOW_RATE 0.95 → P_elec drops ~1.5% |
| 5 | Yr 30 boron reflects 30-yr cycle count; zoom to second shows rod step kinetics |
| 6 | At T=100 keV: <σv>_DHe3 ≈ 3×10⁻¹⁷ cm³/s; 10→100 keV requires ε ≈ 31.6 |
| 7 | He3 consumption consistent with fusion power; Z_eff > 1.0 by end of year |

---

## Streamlit Architecture

```python
# app.py — correct pattern
import streamlit as st
from ui.pwr_dashboard import render_pwr
from ui.helion_dashboard import render_helion

reactor = st.sidebar.selectbox("Reactor", ["PWR", "Helion FRC"])
if reactor == "PWR":
    render_pwr()
else:
    render_helion()
```

- (Historical — excised Phase 3.) There is no 60-year baseline and no `baseline_pwr`; do not recreate it.
- Short-scale runs: computed on demand (Live Plant stepping / scenario buttons / transient runs); no timescale-zoom widget
- All state between widget interactions: `st.session_state`
- All plots: Plotly figures with labeled axes including units

---

## Event Injection — Rules

```python
# Events modify parameters, not ODE structure
# CORRECT
mdot = scheduler.get_param('mdot', t_years, default=MDOT_RATED)
rhs_result = thermal_ode(T_f, T_c, P, mdot, ...)  # mdot is time-varying

# WRONG — never modify the ODE function itself based on events
def thermal_ode_load_following(...):  # separate ODE for load following
    ...
```

---

## Common Mistakes to Avoid

1. **Using RK45 instead of Radau** — stiff nuclear ODEs will diverge
2. **Hardcoding any constant** — always `from config import X`
3. **Instantaneous refueling reset** — always 4-phase 30-day sequence
4. **Adding radioactive decay to Sm-149** — it is stable, no decay
5. **Calling full kinetics ODE at DAILY timescale** — use quasi-static
6. **Using matplotlib** — Plotly only
7. **Physics logic in app.py or ui/ files** — models/ and solvers/ only
8. **Missing sol.success check** — always verify ODE integration succeeded
9. **Eta_direct hardcoded** — always user slider with disclaimer
10. **Missing equation citation in docstring** — every physics function needs it
11. **Wrong temperature unit in efficiency calc** — must be Kelvin, not Celsius
12. **Reactivity in pcm internally** — internal units are dimensionless Δk/k; pcm is display only

---

## Before Marking Any Task Complete

- [ ] Read relevant spec section(s) for what was implemented
- [ ] All equations cite spec equation numbers in docstrings
- [ ] All constants from config.py — zero inline values
- [ ] Units documented in all function signatures
- [ ] Phase validation test passes
- [ ] `streamlit run app.py` runs without errors or warnings
- [ ] No matplotlib imports anywhere
- [ ] No physics in app.py or ui/ files
- [ ] ODE sol.success checked after every solve_ivp call
- [ ] η_direct is user slider, never hardcoded