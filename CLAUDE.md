# CLAUDE.md — Nuclear Reactor Digital Twin
## Mandatory Pre-Implementation Reading for All Coding Sessions

> **READ THIS FILE IN FULL BEFORE WRITING A SINGLE LINE OF CODE.**
> This file governs every decision you make in this project. It does not repeat the physics spec — it tells you HOW to work within it.

---

## 1. Project Identity

This is a **multi-timescale nuclear reactor digital twin** supporting two reactor types:
- **PWR** — Generic pressurized water reactor, 60-year lifetime simulation
- **Helion FRC** — Field-reversed configuration D-He3 fusion reactor, 1-year core lifetime

Physics specifications are reactor-specific:
- **PWR** — **`SPEC.md`** (equations `I.x`, phases 0–8)
- **Helion FRC physics** — **`FaithfulHelionSpec.md`** (equations `[H-n]`, 10-step gated build)
- **Helion FRC UI / fidelity modes** — **`HelionTwoModeSpec.md`** (Faithful vs Exploration, levers L1–L4; does not redefine `[H-n]`)

This file tells you how to implement them. It does not repeat either spec.

> **Helion physics rewrite (active):** The Helion physics core lives in **`physics/helion/`** per **`FaithfulHelionSpec.md`**. UI fidelity modes (Faithful vs Exploration, levers L1–L4) are specified in **`HelionTwoModeSpec.md`** — read it before any `helion_modes.py` or `ui/helion_panel.py` work. The existing **`helion/`** package implements an older spec (`SPEC.md` Phase 6–7) and is **frozen legacy** — do not extend or modify it. Every new file in `physics/helion/` must cite its governing equation label `[H-n]` in its docstring. Respect the **10-step gated build order** in `FaithfulHelionSpec.md` — do not write Step N+1 code until Step N's gate test passes.

---

## 2. Mandatory First Steps — Every Session

Before writing any code, in any session, you must:

1. **Read the governing spec** — `SPEC.md` (PWR) or `FaithfulHelionSpec.md` + `HelionTwoModeSpec.md` (Helion) — or at minimum the sections relevant to what you are implementing
2. **Check which Phase / Step you are in** — PWR: Phase 0–8 in `SPEC.md`; Helion physics: Steps 0–10 in `FaithfulHelionSpec.md`; Helion UI/fidelity: `HelionTwoModeSpec.md` §8 build gates
3. **Confirm Phase 0 is already running** before implementing any PWR physics (if not, implement Phase 0 first)
4. **Identify the exact equation labels** you will implement (e.g., `I.1.1a` for PWR; `[H-6]` for Helion)
5. **Do not invent equations** — if a physical relationship is not in the spec, flag it and ask before implementing

---

## 3. Stack & Environment

```
Language:     Python 3.10+
UI:           Streamlit
ODE Solver:   scipy.integrate.solve_ivp  — method='Radau' ONLY, rtol=1e-6, atol=1e-9
Numerics:     NumPy, SciPy
Plotting:     Plotly (not matplotlib, not altair)
Caching:      SQLite via SQLAlchemy (Phase 5+ baseline cache)
Config:       All physical constants live exclusively in config.py
```

**No other ODE solvers. No other plotting libraries. No hardcoded constants outside config.py.**

---

## 4. Project Structure — Do Not Deviate

```
nuclear_twin/
├── app.py                      # Streamlit entry point only — no physics here
├── config.py                   # ALL physical constants — single source of truth
├── requirements.txt
├── SPEC.md                     # PWR physics specification — READ BEFORE PWR CODING
├── FaithfulHelionSpec.md       # Helion [H-n] physics — READ BEFORE physics/helion/ CODING
├── HelionTwoModeSpec.md        # Helion Faithful/Exploration UI architecture — READ BEFORE fidelity/UI work
├── CLAUDE.md                   # This file
├── cursorrules.md              # Cursor IDE rules (mirrors this file)
│
├── physics/
│   ├── pwr/                    # PWR physics (spec-aligned)
│   └── helion/                 # NEW Helion physics core ([H-n] per FaithfulHelionSpec)
│
├── models/
│   └── pwr/
│       ├── __init__.py
│       ├── kinetics.py         # Eqs I.1.1a-c — Point kinetics ODEs
│       ├── thermal.py          # Eqs I.1.4a-b — Thermal node ODEs
│       ├── xenon.py            # Eqs I.1.5a-c — Xe/I Bateman
│       ├── samarium.py         # Eqs I.1.6a-c — Sm/Pm Bateman (Sm is STABLE)
│       ├── burnup.py           # Eqs I.2.1a-c, I.2.4 — Burnup + boron letdown
│       ├── efficiency.py       # Eqs I.2.5a-c — Rankine / lumped η_SG
│       ├── refueling.py        # Section I.3 — Full 30-day outage sequence
│       └── materials.py        # Eqs I.4.1–I.4.4 — Embrittlement, η_SG decay, cladding
│
├── helion/                     # FROZEN LEGACY — older SPEC.md Phase 6–7 implementation; do not modify
│
├── solvers/
│   ├── __init__.py
│   ├── short_scale.py          # solve_ivp Radau wrapper — 13-state PWR vector
│   └── long_scale.py           # Quasi-static stepper — burnup, aging, refueling events
│
├── events/
│   ├── __init__.py
│   └── scheduler.py            # User event injection — LOAD_FOLLOW, FLOW_RATE, etc.
│
├── ui/
│   ├── __init__.py
│   ├── timeline.py             # Timescale zoom widget — MICRO through YEARLY
│   ├── event_editor.py         # UI for scheduling user events on timeline
│   ├── pwr_dashboard.py        # PWR plots and controls
│   └── helion_dashboard.py     # Helion plots and controls
│
└── cache/
    ├── __init__.py
    └── baseline.py             # Pre-compute and cache 60-yr baseline run (Phase 5+)
```

> **Helion path convention:** All **new** Helion physics modules go in **`physics/helion/`**
> (not `helion/physics/` and not anywhere inside the legacy `helion/` package).
> The legacy `helion/` tree (`helion/core/`, `helion/physics/`, `helion/app/`, etc.) remains
> in the repo for reference and existing UI hooks but is **frozen** — do not add or modify files there.

---

## 5. Physics Rules — Non-Negotiable

### 5.1 Equation Fidelity
- **PWR:** Every physics function must implement the equation **exactly as written** in `SPEC.md`
- **PWR:** Every physics function must have a docstring citing the equation number: `# Eq I.1.1a — Point kinetics`
- **Helion (`physics/helion/` only):** Every physics function must implement the equation **exactly as written** in `FaithfulHelionSpec.md`
- **Helion:** Every physics function must have a docstring citing the equation label: `# [H-6] — Adiabatic temperature scaling`
- Do not simplify, approximate, or substitute equations unless the spec explicitly permits it
- If the spec says use Radau, use Radau. If it says 6-group Keepin, use all 6 groups
- **Helion gated build:** Do not implement Step N+1 in `FaithfulHelionSpec.md` until Step N's gate test passes

### 5.2 Timescale Equation Sets — Never Mix
The correct equation set for each timescale is defined in the spec. The rules are:

| Scale | Kinetics | Xe/Sm | Burnup | Materials |
|-------|----------|-------|--------|-----------|
| MICRO / MESO | Full ODE [I.1.1] | Full Bateman [I.1.5, I.1.6] | Frozen | Frozen |
| DAILY | Quasi-static | Analytic equilibrium [I.2.2, I.2.3] | ODE active | Frozen |
| MONTHLY | Quasi-static | Analytic equilibrium | ODE active | Frozen |
| YEARLY | Quasi-static | Analytic equilibrium | ODE active | ODE active |

**Never call the full kinetics ODE at DAILY+ timescale. Never use the quasi-static approximation at MICRO/MESO.**

### 5.3 ODE State Vector — PWR Short Scale
```python
# Length 13 — do not add or remove elements without updating all consumers
y = [n, C1, C2, C3, C4, C5, C6, T_fuel, T_cool, I, Xe, Pm, Sm]
#    0   1   2   3   4   5   6   7       8       9  10  11  12
```

### 5.4 ODE State Vector — Helion (`physics/helion/` per FaithfulHelionSpec.md)
The new Helion state vector is defined in `FaithfulHelionSpec.md` §2a. Do not add/remove
elements without updating all consumers in `physics/helion/`. The legacy 8-state vector in
`helion/core/pulse_solver.py` is **not** the reference for new work.

```python
# Pulse (short scale) — Length 11  (FaithfulHelionSpec.md §2a)
y = [n_D, n_He3, n_T, T_i, T_e, r_s, l_s, psi_p, E_fus_cum, N_n_cum, N_T_cum]
#    0    1      2    3    4    5    6    7       8         9        10
# Derived (not integrated): n_e [H-1]; elongation E = l_s / (2·r_s)
```

### 5.5 Samarium-149 Is Stable
- `Sm-149` **cannot decrease** when `φ = 0` (no neutron flux)
- In the Sm ODE (`dSm/dt = λ_Pm·Pm - σ_Sm·φ·Sm`), the removal term is zero when the reactor is shut down
- **Always verify** the φ=0 case produces zero removal, not negative removal
- After a 30-day outage, Sm will be at its peak value — this is physically correct

### 5.6 Refueling Is Never Instantaneous
- The refueling outage is a **4-phase 30-day sequence** defined in Section I.3 of the spec
- At no point should burnup, boron, or Sm be reset instantaneously to new-cycle values
- The reset rules (`BU_new`, `B_BOC`, `Sm_new`) apply at the **end of Phase 2** (day 22), not at day 0
- The startup ramp rate is `2.78×10⁻⁶ fraction/second` (1%/hr) — do not exceed this

### 5.7 Helion η_direct Is Always User-Supplied
```python
# CORRECT
eta_direct = st.slider("Direct conversion efficiency (η_direct)", 0.0, 1.0, 0.0)
# Always show this disclaimer next to the slider:
# "⚠ Helion's direct energy conversion efficiency is proprietary and not modeled.
#    This is a hypothetical input only."

# WRONG — never do this
ETA_DIRECT = 0.6  # hardcoded anywhere
```

---

## 6. Constants — Single Source of Truth

**All physical constants live in `config.py` and nowhere else.**

```python
# CORRECT — import from config
from config import BETA_GROUPS, LAMBDA_GROUPS, LAMBDA_PROMPT

# WRONG — never hardcode constants inline
lambda_i = 2.87e-5  # in the middle of xenon.py
```

If you need a constant that isn't in `config.py`, add it there first with a comment citing the source equation.

Key constants that are most often accidentally hardcoded (don't do it):

```python
# These must come from config.py, always:
BETA_TOTAL    = 0.006502
LAMBDA_PROMPT = 2.0e-5      # s
ALPHA_DOPPLER = -2.5e-5     # Δk/k per °C
ALPHA_MOD     = -20e-5      # Δk/k per °C
GAMMA_I       = 0.0639
LAMBDA_XE     = 2.09e-5     # s⁻¹
SIGMA_XE      = 2.6e-18     # cm²
GAMMA_PM      = 0.0111
LAMBDA_PM     = 3.626e-6    # s⁻¹
SIGMA_SM      = 4.1e-20     # cm²
B_BOC         = 1200.0      # ppm
BU_EOC        = 45000.0     # MWd/tU
RAMP_RATE     = 2.78e-6     # fraction/second (1%/hr)
ETA_SG_INIT   = 0.82
```

---

## 7. Units — Be Explicit Always

Every function signature must document units. Use these conventions without exception:

| Quantity | Unit in code | Notes |
|---------|--------------|-------|
| Reactivity `ρ` | dimensionless Δk/k | Multiply by 1×10⁵ for pcm display ONLY |
| Temperature (thermal model) | °C | |
| Temperature (efficiency calc) | K | |
| Temperature (plasma) | keV | |
| Time | seconds internally | Convert for display only |
| Power | Watts (W) | Display in MW |
| Burnup | MWd/tU | |
| Flux | n/cm²·s | |
| Boron | ppm | |
| Mass flow | kg/s | |
| Fluence | n/cm² | |
| ΔDBTT | °C | |
| dpa | dimensionless | |

```python
# CORRECT — units in docstring
def doppler_feedback(T_fuel_C: float, T_ref_C: float) -> float:
    """
    Doppler reactivity feedback. Eq I.1.2
    Args:
        T_fuel_C: fuel temperature [°C]
        T_ref_C:  reference fuel temperature [°C]
    Returns:
        rho_D: Doppler reactivity [dimensionless Δk/k]
    """

# WRONG — no units
def doppler(T, Tref):
    return ALPHA_DOPPLER * (T - Tref)
```

---

## 8. Code Quality Standards

### 8.1 Every physics function must have:
- A docstring citing the governing equation — `SPEC.md` number (PWR) or `[H-n]` label (Helion in `physics/helion/`)
- Input/output units documented
- A brief physical description (one sentence)
- Type hints on all arguments and return values

### 8.2 Validation assertions in tests:
Every Phase has a stated validation test in the spec. Implement these as `pytest` tests in `tests/`:
```python
def test_xenon_equilibrium():
    """Eq I.2.2 — Xe equilibrium at full power flux"""
    # At rated flux, ρ_Xe_eq should be approximately -2500 pcm
    xe_eq = xenon_equilibrium(phi=RATED_FLUX)
    rho_xe = -K_XE * xe_eq
    assert -3000e-5 < rho_xe < -2000e-5, f"Xe equilibrium reactivity out of range: {rho_xe*1e5:.0f} pcm"
```

### 8.3 No silent failures:
- ODE integrations must check `sol.success` and raise `RuntimeError` if integration failed
- Refueling phase transitions must log the phase change
- All Plotly figures must have axis labels with units

### 8.4 Function size:
- Physics functions: ≤ 50 lines. If longer, split into sub-functions
- No function should mix timescale equation sets
- UI functions and physics functions live in separate files — never mix

---

## 9. Streamlit UI Rules

- `app.py` is the entry point only — it imports and calls UI modules, nothing else
- All Streamlit widgets live in `ui/` modules
- Physics is never called directly from `app.py` — always through `ui/` → `solvers/` → `models/`
- Use `st.session_state` to persist simulation state between widget interactions
- The baseline 60-year long-scale run is pre-computed once at startup and stored in `st.session_state['baseline_pwr']`
- Short-scale simulations run on demand when user zooms in
- All plots use Plotly — no matplotlib

### Timescale zoom widget behavior:
```
Year slider always visible (0–60 yr PWR, 0–1 yr Helion)
Month slider appears when year is selected
Day slider appears when month is selected
Hour/Minute sliders appear when day is selected
Pulse selector appears for Helion when hour is selected
```

---

## 10. Event Injection System Rules

- User events modify **input parameters only** — they never modify ODE function definitions
- The scheduler returns the current value of any parameter at time `t`:
  ```python
  mdot = scheduler.get_param('mdot', t_years, default=MDOT_RATED)
  ```
- Event effects are applied before each ODE evaluation, not inside the ODE
- LOAD_FOLLOW uses the PI controller defined in the spec (Load Following Model section)
- Power ascension rate during LOAD_FOLLOW is also limited to RAMP_RATE for large changes

---

## 11. What to Do When Uncertain

If you encounter a situation not covered by the spec or this file:

1. **Do not invent physics** — flag it with a `# TODO: PHYSICS UNDEFINED` comment
2. **Do not approximate without noting it** — if you must approximate, add `# APPROXIMATION: [reason]`
3. **Do not change equation constants** — if a constant seems wrong, flag it, don't change it silently
4. **Ask before adding new dependencies** — the stack is fixed unless explicitly changed

---

## 12. Phase Completion Checklist

Before marking a Phase complete, verify:

- [ ] All equations in the Phase are implemented with correct equation number citations
- [ ] All constants imported from `config.py` — zero hardcoded values
- [ ] All units documented in function signatures
- [ ] Phase validation test passes (exact test defined in spec Phase box)
- [ ] `streamlit run app.py` runs without errors
- [ ] No physics logic in `app.py` or `ui/` files
- [ ] No matplotlib usage anywhere

---

## 13. Quick Reference — Spec Equation Map

| What you're implementing | Where in spec |
|--------------------------|---------------|
| Neutron population ODE | I.1.1a-b |
| Total reactivity | I.1.1c |
| Doppler feedback | I.1.2 |
| Moderator feedback | I.1.3 |
| Fuel/coolant thermal ODEs | I.1.4a-b |
| Xenon/Iodine Bateman | I.1.5a-c |
| Samarium/Promethium Bateman | I.1.6a-c |
| Boron reactivity | I.1.7 |
| Burnup ODE | I.2.1a-c |
| Xe equilibrium (long scale) | I.2.2 |
| Sm equilibrium (long scale) | I.2.3 |
| Boron letdown | I.2.4 |
| Thermal efficiency | I.2.5a-c |
| Refueling outage schedule | I.3.1 |
| Fuel replacement reset rules | I.3.3a-c |
| Startup ramp rate | I.3.4 |
| RPV embrittlement | I.4.1a-b |
| η_SG degradation | I.4.2a-b |
| Cladding oxidation | I.4.3a-b |
| Capacity factor | I.5.1–I.5.2 |
| Load following PI controller | Load Following Model section (`SPEC.md`) |

**Helion (`FaithfulHelionSpec.md` — implement only in `physics/helion/`):**

| What you're implementing | Where in spec |
|--------------------------|---------------|
| Quasineutrality | [H-1] |
| Average-beta / force balance | [H-2] |
| Separatrix–axis relation | [H-3] |
| Pressure balance | [H-4] |
| Conserved quantities (compression) | [H-5] |
| Adiabatic temperature scaling | [H-6] |
| Ion / electron energy ODEs | [H-7], [H-8] |
| Ion–electron equipartition | [H-9] |
| Bremsstrahlung | [H-10] |
| Confinement / transport | [H-11] |
| Fusion reactivity (Bosch-Hale) | [H-12] |
| Fusion power density | [H-13] |
| Product accounting | [H-14] |
| Energy recovery / Q_eng | [H-15] |
| Stability proxies | [H-16] |
| Lawson triple product | [H-17] |

**Helion UI / fidelity (`HelionTwoModeSpec.md` — not in `physics/helion/`):**

| What you're implementing | Where in spec |
|--------------------------|---------------|
| Faithful Mode (0D floor, regression baseline) | §2 |
| Exploration Mode + levers L1–L4 | §3 |
| Q_eng approach curve, dispute plot, lever cards | §5 |
| Single-engine gate, honest-framing tests | §6, §8 |
| Source citations S1–S9 | §7 |
