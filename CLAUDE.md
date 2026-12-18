# CLAUDE.md — Nuclear Reactor Digital Twin
## Mandatory Pre-Implementation Reading for All Coding Sessions

> **READ THIS FILE IN FULL BEFORE WRITING A SINGLE LINE OF CODE.**
> This file governs every decision you make in this project. It does not repeat the physics spec — it tells you HOW to work within it.

---

## 1. Project Identity

This is a **Streamlit multi-reactor digital twin / teaching simulator** with four families:
- **PWR** — Generic pressurized water reactor (`SPEC.md`, Eqs `I.x`) — ODE twin in `models/pwr/`
- **MSR** — Molten salt reactor (`MSRSpec.md`, `[M-n]`) — `physics/msr/`
- **Tokamak** — Magnetic-confinement fusion (`TokamakSpec.md`, `[T-n]`) — `physics/tokamak/`
- **Helion FRC** — D–He3 field-reversed configuration (`FaithfulHelionSpec.md` `[H-n]`; UI/fidelity in `HelionTwoModeSpec.md`) — canonical physics in `physics/helion/`

Repair campaign: **`RRepair.md`** (Phases A–F; Phase F gate record in `docs/gates/phase-f.md`; per-card inventory `docs/CARD_INVENTORY.md`; calibrations register `DERIVATIONS.md`, machine-checked).

Active product campaign: **`NewAdditions.md`** (R-series post-refinement repair). Completed excision/repair: **`Refinement.md`** (Phases 0–7 tagged). Where process/scope conflict, `NewAdditions.md` wins for the active campaign; the physics invariants below remain binding unless a phase explicitly directs otherwise.

> **Helion:** Canonical core is **`physics/helion/`** per **`FaithfulHelionSpec.md`**. UI fidelity (Faithful vs Exploration, levers) is **`HelionTwoModeSpec.md`**. Legacy **`helion/`** was excised in Phase 1. Cite `[H-n]` in every `physics/helion/` docstring.

---

## 2. Mandatory First Steps — Every Session

Before writing any code, in any session, you must:

1. **Check `NewAdditions.md`** for the active R-series phase/gate; do not start the next phase without approval. (`Refinement.md` is historical for Phases 0–7.)
2. **Read the governing spec** — `SPEC.md` (PWR), `MSRSpec.md` (MSR), `TokamakSpec.md` (Tokamak), or `FaithfulHelionSpec.md` + `HelionTwoModeSpec.md` (Helion) — at least the relevant sections
3. **Identify the exact equation labels** you will implement (e.g., `I.1.1a`, `[M-n]`, `[T-n]`, `[H-6]`)
4. **Do not invent equations** — if a physical relationship is not in the spec, flag it and ask before implementing
5. **UI never owns physics** — no `solve_ivp`, worth curves, or feedback computation inside `ui/` (move behind model/solver APIs)

---

## 3. Stack & Environment

```
Language:     Python 3.10+
UI:           Streamlit (pinned — see requirements.txt / pyproject.toml)
ODE Solver:   scipy.integrate.solve_ivp  — method='Radau' ONLY, rtol=1e-6, atol=1e-9
Numerics:     NumPy >=2 (np.trapezoid), SciPy
Plotting:     Plotly (not matplotlib, not altair)
Caching:      st.session_state baselines (no SQLAlchemy)
Config:       All physical constants live in config.py / physics/constants.py
```

**No other ODE solvers. No other plotting libraries. No hardcoded physics constants outside the vault.**

---

## 4. Project Structure — Matches the Live Tree

Repo root **is** the package root (no `nuclear_twin/` subdirectory). See also `docs/PROJECT_STATE.md`.

```
NUCLEARTWIN/   # = repo root
├── app.py                 # Streamlit entry (~39 lines) — page config + route dispatch only
├── config.py              # Constants vault (re-exports physics/constants + calibrations)
├── conftest.py            # pytest + AppTest APP_PATH harness
├── requirements.txt / pyproject.toml
├── NewAdditions.md        # Active R-series repair brief
├── Refinement.md          # Completed Phases 0–7 excision/repair brief
├── SPEC.md, MSRSpec.md, TokamakSpec.md, FaithfulHelionSpec.md, HelionTwoModeSpec.md
│
├── physics/
│   ├── constants.py, pwr_domain.py, thermal_hydraulics.py   # (no physics/reactivity.py or physics/transient.py — excised)
│   ├── helion/            # Canonical Helion [H-n] core
│   ├── msr/               # MSR [M-n] core
│   └── tokamak/           # Tokamak [T-n] core
│   # NOTE: there is NO physics/pwr/ — PWR ODE modules live under models/pwr/
│
├── models/pwr/            # kinetics, thermal, xenon, samarium, rods, efficiency
├── solvers/               # short_scale, pwr_live, msr_short, tokamak_short, helion_modes
│                          # (PWR/MSR/Tokamak long-scale solvers excised Phases 3 & 6.4)
├── cache/                 # scenarios (PWR 60-yr baseline excised Phase 3; no baseline_pwr)
├── scenarios/             # Transient scenario library
├── ui/                    # Active Streamlit dashboards (all families)
├── solvers/helion_modes.py                                      # Faithful/Exploration profiles (R4)
├── physics/helion/params.py / presets.py                   # pulse params + presets (R4)
└── tests/   # legacy helion/ and _archive/ excised in Phase 1
```

> **Helion path:** All Helion physics goes in **`physics/helion/`**. Live UI orch helpers live under `ui/helion_*.py`.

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
elements without updating all consumers in `physics/helion/`. The legacy 8-state `helion/` package was
excised in Phase 1 (no such module exists); do not recreate it.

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
- **(Historical — excised Phase 3.)** The 60-year long-scale baseline no longer exists; there is no `baseline_pwr`. Do not recreate it.
- A full-session reset (`ui/app_sections.reset_full_session`, buttons `nav_reset_session` / `home_reset_session`) clears every session key; PWR Live Plant *Restore* only resets the Live Plant.
- Every slider is built through `ui/slider_help.ranged_slider` so its tooltip states range, unit and step.
- Short-scale simulations run on demand (Live Plant stepping, Snapshot & Scenarios buttons, per-family transient runs) — there is no timescale-zoom widget
- All plots use Plotly — no matplotlib

### 9.1 KPI card contract (R3 — binding)

Every KPI card (`ui/kpi_card.py`) must satisfy:

1. **Value + unit.** The body shows the measured/computed quantity with its unit. Do not show a different quantity under the same label (e.g. do not show `k−1` labelled “k-effective”).
2. **Threshold role is named.** The printed threshold line uses `limit_display_label` for what the number actually is:
   - `limit` / `SAFDL` / `trip` — real safety or design acceptance limit
   - `nameplate` — rated plant output
   - `min` / `min safe` — a floor (higher is safer)
   - `design target` / `ref` / `breakeven` — performance reference
   - `gauge max` — bar scale only (never printed as “limit”)
3. **Status is a stated function of value vs thresholds.** `direction` is either `lower_is_safer` or `higher_is_safer` and must match the physics. Where both over- and under-shoot matter (net ρ, k_eff), status is **two-sided**: supercritical TRIP/WARNING above stated pcm/k thresholds; deep subcritical is a non-alarm SHUTDOWN/SUBCRITICAL badge (never WARNING/TRIP), never judged against a one-sided +trip as if it were a ±band.
4. **No fake zeros.** Informational cards must not print `limit 0.00`. Use a real target or omit the limit readout.
5. **`value_override`** is for non-numeric states (`N/A`, `—`) only — never replace a computable number with the word `"Trip"` (trip belongs in the status badge).
6. **APPROXIMATION labels** stay on the card description when the value is a radial-profile or other non-ODE extension (e.g. fuel centerline).

### Timescale zoom widget — **removed**
The Year/Month/Day/Hour/Pulse zoom widgets belonged to the excised lifetime surfaces (Phases 3 & 6.4). Do not reintroduce them; PWR now has Live Plant + Snapshot & Scenarios views.

---

## 10. Event Injection System Rules

> **Historical (Phase 3):** the event scheduler / LOAD_FOLLOW machinery (`events/`) was excised and MSR `load_follow` was deleted in Phase F. These rules apply only if an event system is ever reintroduced; the PWR Live Plant (Phase 8) has its own actuator model in `solvers/pwr_live.py`.

- User events modify **input parameters only** — they never modify ODE function definitions
- The scheduler returns the current value of any parameter at time `t`:
  ```python
  mdot = scheduler.get_param('mdot', t_years, default=MDOT_RATED)
  ```
- Event effects are applied before each ODE evaluation, not inside the ODE
- (Historical — LOAD_FOLLOW machinery excised in Phase 3.)
- The PWR Live Plant has its own actuator limits (`LIVE_*` in `config.py`, registered in `DERIVATIONS.md`).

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
| Load following PI controller | *(excised Phase 3 — historical SPEC section only)* |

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
| Exploration Mode + levers (live on the page: exactly three levers — L1 η_recover, L3 T_i/T_e, η_circuit; L2 f_rep is declared only and not on the page; L4 deleted Phase F) | §3 |
| Q_eng approach curve, dispute plot, lever cards | §5 |
| Single-engine gate, honest-framing tests | §6, §8 |
| Source citations S1–S9 | §7 |
