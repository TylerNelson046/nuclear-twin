> **Phase F status:** this is the original build plan (historical). The live exhibit is single-pulse with three levers (L1, L3, η_circuit); Mode B/C, N-pulse, lifetime, f_rep and L4 breeding were deleted or are not on the page — see `HelionTwoModeSpec.md` header and `docs/PROJECT_STATE.md`.

# Helion FRC Module — Implementation Plan & Agent Prompts

*Companion to `FaithfulHelionSpec.md` (physics `[H-n]`) and **`HelionTwoModeSpec.md`** (Faithful/Exploration UI architecture). Follows the physics spec's Step 0–10 roadmap (§9), broken into smaller, individually-gated phases. Each phase has: (1) what you're building, (2) a ready-to-paste agent prompt, and (3) a validation prompt to run before moving on.*

**Spec hierarchy:**
- **`FaithfulHelionSpec.md`** — `[H-n]` equations, state vector, calibration. Read before any `physics/helion/` work.
- **`HelionTwoModeSpec.md`** — Faithful vs Exploration modes, levers L1–L4, UI gates, honest-framing tests. Read before any `helion_modes.py` / `ui/helion_panel.py` fidelity work.
- **This file** — phased prompts only; does not duplicate either spec.

**Code migration note:** The repo currently implements a **predecessor** fidelity layer (`POLARIS` / `EXPERIMENTAL` in `helion_modes.py` with η_DEC/E_cap/r_w exploration knobs). **`HelionTwoModeSpec.md` supersedes that architecture.** New UI work should target Faithful/Exploration + L1–L4, not extend the old Experimental constant sliders. See `HelionTwoModeSpec.md` §6.1 for the mapping table.

**How to use this:** Work top to bottom. Never start a phase until the previous phase's validation gate is green. Steps 1–5 produce independently testable pure functions — per the spec, never debug the whole pulse at once. Paste prompts verbatim into Cursor (for single-equation tuning/debugging) or Claude Code (for greenfield multi-file generation), matching the tool split in the project overview.

**Standing rules to remind the agent of (prepend to any prompt if it drifts):**
- All physical constants live in `config.py`. No magic numbers anywhere else.
- Every docstring cites the `[H-n]` spec label it implements.
- Radau is the mandatory stiff solver for all ODE integration.
- The §2a state-vector index ordering is fixed — never reorder it.
- Temperatures in keV; convert to joules only inside rate kernels (1 keV = 1.602176×10⁻¹⁶ J).
- Physics layer is pure: accepts numpy arrays, returns numpy arrays, no UI/orchestrator imports.
- Diagnostic-first: small, verifiable changes; validate before building higher.

---

## Phase 0 — Scaffolding & Constants

**Build:** the `physics/helion/` package skeleton, `config.py` constants block, and the test harness. No physics logic yet.

### Implementation prompt
```
Read FaithfulHelionSpec.md §2a, §2d, and §5 carefully before writing any code.

Create the physics/helion/ package scaffold for the Helion FRC module. Do NOT implement physics yet — only structure and constants.

1. Create these empty-but-importable modules with module-level docstrings stating their future responsibility and the [H-n] equations each will own:
   - physics/helion/__init__.py
   - physics/helion/equilibrium.py    ([H-1]..[H-4])
   - physics/helion/compression.py    ([H-5],[H-6])
   - physics/helion/energy_balance.py  ([H-7],[H-8])
   - physics/helion/equipartition.py   ([H-9])
   - physics/helion/radiation.py       ([H-10])
   - physics/helion/transport.py       ([H-11],[H-11a])
   - physics/helion/reactivity.py      ([H-12])
   - physics/helion/fusion_power.py    ([H-13],[H-14])
   - physics/helion/gain.py            ([H-15])
   - physics/helion/stability.py       ([H-16],[H-17])
   - physics/helion/state.py           (state-vector index constants + pack/unpack helpers)

2. In config.py, add a clearly delimited Helion constants block transcribed EXACTLY from SPEC §5: mu_0, k_B, e, keV_J, alpha, m_e, m_D, m_T, m_He3, the Z charges, the per-reaction fusion energies (with neutron fractions noted as comments), C_brem, C_tau. Add the Bosch-Hale coefficient tables from [H-12] (C1..C7, m_r*c^2, B_G, valid ranges) for all three branches: D(d,n)3He, D(d,p)T, 3He(d,p)4He. For the proprietary/device-rated constants (E_cap, eta_DEC, T_preheat, r_w, B_w_peak) define named placeholders with a clear "FIXED / proprietary / public-estimate — see SPEC §2d & §7" comment and a sensible Polaris-class estimate.

3. In physics/helion/state.py, define the 11 state-vector indices as named integer constants in the EXACT order of SPEC §2a (n_D=0, n_He3=1, n_T=2, T_i=3, T_e=4, r_s=5, l_s=6, psi_p=7, E_fus_cum=8, N_n_cum=9, N_T_cum=10). Add pack(...) and unpack(y) helpers and a comment that this ordering is fixed and must never be reordered.

4. Set up a tests/helion/ directory with pytest, one trivial passing test that imports every module and asserts the state-vector length is 11 and indices are contiguous 0..10.

Do not invent any constant not in the spec. If a value is missing, leave a TODO referencing the spec section rather than guessing.
```

### Validation prompt
```
Run pytest on tests/helion/. Confirm all modules import cleanly and the state-vector index test passes. Then print config.py's Helion block and cross-check every constant value and Bosch-Hale coefficient against FaithfulHelionSpec.md §5 and the [H-12] table — list any mismatch or any magic number you introduced outside config.py.
```

---

## Phase 1 — Equilibrium Constraints (SPEC Step 1)

**Build:** `[H-1]` quasineutrality, `[H-2]` average-beta, `[H-3]` separatrix–axis, `[H-4]` pressure balance, as pure algebraic functions. No time-stepping.

### Implementation prompt
```
Implement SPEC Step 1 in physics/helion/equilibrium.py. Read §3.1 ([H-1]..[H-4]) first.

Write pure functions (numpy in, numpy out, no side effects):
- quasineutrality(n_D, n_He3, n_T) -> n_e            # [H-1]: n_e = n_D + 2*n_He3 + n_T
- avg_beta(r_s, r_w) -> beta                          # [H-2]: beta = 1 - x_s^2/2, x_s = r_s/r_w, assert 0<x_s<1
- separatrix_from_null(r_o) -> r_s                    # [H-3]: r_s = sqrt(2)*r_o
- pressure_balance_residual(n_i, T_i, n_e, T_e, beta, B_w) -> residual
      # [H-4] volume-averaged: <beta>*B_w^2/(2*mu_0) - (n_i*k_B*T_i + n_e*k_B*T_e), should be ~0

Given (B_w, psi_p, N) and geometry, provide a solver that returns a consistent (n, T, r_s, <beta>) set. Each docstring cites its [H-n] label. Use only config.py constants.

Add tests in tests/helion/test_equilibrium.py: sweep B_w and N across the realistic input range and assert pressure balance closes to machine precision and beta is in (0,1) everywhere.
```

### Validation prompt
```
Run tests/helion/test_equilibrium.py. Confirm the SPEC Step 1 gate: pressure balance [H-4] closes and <beta> stays in (0,1) across the full input sweep. Show me the residual magnitudes (should be ~machine epsilon) and the beta range. If any residual is large, do not proceed — diagnose whether it's a unit conversion (keV->J) or a formula transcription error against §3.1.
```

---

## Phase 2 — Compression Core (SPEC Step 2 — "sacred")

**Build:** `[H-5]` conserved quantities and `[H-6]` adiabatic T∝B_w^(4/5) scaling, driven by B_w(t). Single temperature, losses OFF.

### Implementation prompt
```
Implement SPEC Step 2 in physics/helion/compression.py. Read §3.2 ([H-5],[H-6]) carefully, including the NOTE that the FRC exponent is 4/5, NOT the naive flux-conservation value of 1.

Single temperature, NO losses. Implement [H-5] conserved quantities (N = n*V const; psi_p const; p*V^gamma const with gamma=5/3) and update geometry from these plus [H-2]. Provide compression heating BOTH ways:
  (a) explicitly via the work term P_comp = -p*(dV/dt)/V fed into a single-T energy ODE (PREFERRED — closes energy balance), and
  (b) by applying the [H-6] scaling T ∝ B_w^(4/5) directly.
Drive B_w(t) as a ramp. Integrate (a) with Radau via solve_ivp.

Transcribe the full {n, r_s, l_s, <beta>} exponent set from R2 into a documented dict for completeness, but the load-bearing relation is T ∝ B_w^(4/5).

Add tests/helion/test_compression.py comparing form (a) against form (b).
```

### Validation prompt
```
Run tests/helion/test_compression.py. Confirm the SPEC Step 2 gate: with losses OFF, the explicit-work energy form (a) and the direct [H-6] scaling form (b) agree to <1%, and the run reproduces the B_w^(4/5) adiabatic law. Plot or tabulate T vs B_w on log-log and confirm the slope is 0.8 (NOT 1.0). This step is sacred — if it doesn't pass, stop and fix it before anything else, because every later step depends on it.
```

---

## Phase 3 — Two-Temperature Split & Equipartition (SPEC Step 3)

**Build:** separate `T_i`, `T_e` state variables, `[H-9]` ion–electron equipartition, merge-set initial `T_i,0` and the `f_merge` split.

### Implementation prompt
```
Implement SPEC Step 3. Read §3.4 ([H-9]) and the merge rows of §2b and §4.

In physics/helion/equipartition.py implement [H-9]: the NRL energy-equilibration rate nu_eps^ie (mixed cgs-eV units — convert carefully) and the SI power density P_ei = (3/2)*n_e*k_B*(T_i - T_e)*nu, plus the electron-ion Coulomb log lambda_ei = 24 - ln(sqrt(n_e[cm^-3])/T_e[eV]). Unit-test the rate explicitly — this is the documented "implementation gotcha," not a hole.

Split the energy balance into separate T_i and T_e channels. Set initial T_i,0 from merge heating (kT_i,0 ≈ (1/3) m_i v_merge^2) and apply f_merge as an efficiency factor on T_i,0 and the T_i/T_e split (per §2b and the §7 caveat — f_merge is a 0D efficiency factor, not geometry).

Add tests/helion/test_equipartition.py.
```

### Validation prompt
```
Run tests/helion/test_equipartition.py. Confirm the SPEC Step 3 gate: (1) with NO compression drive, T_i and T_e relax toward each other on the 1–100 ms equipartition timescale at pre-compression FRC densities (10^21–10^23 m^-3); (2) at burn density (~10^23 m^-3) any seeded high ratio collapses within t_hold to ~2.7 (Lackner reproduction — see FaithfulHelionSpec §3.4 Correction). Also confirm the equipartition rate unit-test passes against a hand-checked NRL value. Sustaining T_i/T_e ≈ 10 is NOT a Step 3 gate — it is Exploration Mode lever L3 per HelionTwoModeSpec.md.
```

---

## Phase 4 — Fusion Reactivity (SPEC Step 4)

**Build:** `[H-12]` Bosch-Hale reactivity for all three branches.

### Implementation prompt
```
Implement SPEC Step 4 in physics/helion/reactivity.py. Read §3.7 ([H-12]) and the coefficient + validation tables.

Implement the Bosch-Hale parameterization for all three branches — D(d,n)3He, D(d,p)T, 3He(d,p)4He — using the C1..C7, m_r*c^2, and B_G values already in config.py. Compute B_G, theta, xi, and <sigma v> exactly per the [H-12] formulas. Return cm^3/s and provide an m^3/s wrapper (×10^-6). Respect each branch's valid temperature range and warn outside it.

Add tests/helion/test_reactivity.py that checks every entry in the §3.7 validation table.
```

### Validation prompt
```
Run tests/helion/test_reactivity.py. Confirm the SPEC Step 4 gate: <sigma v> matches the §3.7 validation table at 10, 20, 50, and 100 keV for D(d,n)3He, D(d,p)T, DD total, and 3He(d,p)4He, within R-matrix tolerance (a few %). Print a comparison table of computed vs spec values with percent error. Any entry off by more than a few percent means a coefficient or formula transcription bug — find it before proceeding.
```

---

## Phase 5 — Losses: Bremsstrahlung & Confinement (SPEC Step 5)

**Build:** `[H-10]` bremsstrahlung, `[H-11]` confinement/transport with τ_E≈τ_N, and the `[H-11a]` C_τ calibration.

### Implementation prompt
```
Implement SPEC Step 5. Read §3.5 ([H-10]), §3.6 ([H-11],[H-11a]).

In radiation.py implement [H-10]: P_brem = C_brem * Z_eff * n_e^2 * sqrt(T_e[keV]), with Z_eff computed from the 50/50 D:He3 mix (= 5/3 ≈ 1.67 per spec). Electron channel only.

In transport.py implement [H-11]: rho_i = sqrt(2*m_i*k_B*T_i)/(q*B_w); tau_N = C_tau * r_s^2 / rho_i; tau_E ≈ tau_N. Particle loss dN/dt = -N/tau_N; energy transport term P_trans,alpha = (3/2)*n_alpha*k_B*T_alpha/tau_E. Reproduce the [H-11a] C_tau calibration arithmetic from the Trenta anchor as a documented unit test, and fix the rho_i definition (thermal vs mean-energy speed; r_s vs r_o) explicitly in code with a comment.

Add tests/helion/test_losses.py.
```

### Validation prompt
```
Run tests/helion/test_losses.py. Confirm the SPEC Step 5 gate: the confinement model reproduces the Trenta anchor tau_E ≈ 4×10^-5 s at its stated conditions (r_s≈0.06 m, B_w≈8 T, T_i≈8 keV), and bremsstrahlung is confirmed as a major loss channel at D-He3 conditions. Show the C_tau value you derived from [H-11a] and confirm it matches the spec's ~2.5×10^-5 s/m. Note explicitly which rho_i definition you used.
```

---

## Phase 6 — Fusion Power & Product Accounting

**Build:** `[H-13]` multi-branch fusion power and `[H-14]` neutron/tritium/He-3 product accounting. (Splits SPEC Step 6's prerequisites out before assembling the full pulse.)

### Implementation prompt
```
Implement [H-13] and [H-14] in physics/helion/fusion_power.py. Read §3.8 carefully.

[H-13]: sum ALL active branches simultaneously — D-He3 cross term, both D-D self-reaction terms (with the 1/2 identical-reactant factor), and the secondary D-T term once n_T>0. Use the per-reaction energies from config.py. Separate charged (recoverable) power from neutron power: neutron power = (1/2)*n_D^2*<sigmav>_DDn*2.45MeV + n_D*n_T*<sigmav>_DT*14.07MeV; everything else is charged. Partition charged fusion product power to ions (P_fus,i) with redistribution to electrons via equipartition, per §3.3.

[H-14]: dN_n/dt, dN_T/dt (production minus burnup), dN_He3_bred/dt. Track for the cumulative state indices 8,9,10. Ignore T->He3 decay on pulse timescale (lifetime view only).

Add tests/helion/test_fusion_power.py checking branch sums and the charged/neutron split bookkeeping.
```

### Validation prompt
```
Run tests/helion/test_fusion_power.py. Confirm: total P_fus equals the sum of all four branch contributions with correct 1/2 factors on the D-D terms; the charged + neutron power split is exhaustive and matches the per-reaction MeV partitioning in §3.8; and the product-accounting derivatives have the right signs (tritium = production - burnup). Sanity-check that the aneutronic D-He3 branch contributes zero to neutron power.
```

---

## Phase 7 — Full Single Pulse & Phase Map (SPEC Step 6)

**Build:** one combined derivative function integrated with Radau through the seven phases; fill the §4 phase term-activity map; collapse any non-physical "phase."

### Implementation prompt
```
Implement SPEC Step 6 — the full single-pulse derivative function. Read §3.3 ([H-7],[H-8]) and §4 (Phase Map).

Combine all prior pure functions into ONE derivative dy/dt over the §2a 11-element state vector. The ion and electron energy ODEs are [H-7]/[H-8], assembling P_comp, P_ei, P_brem, P_trans, P_fus per species. Drive B_w(t) through the seven phases (formation, acceleration, merge, compression, burn, expansion, recovery). Integrate with solve_ivp, method='Radau'.

For each phase, fill §4's term-activity: which [H-n] terms are active and what the driver does. CRITICAL: a phase is real only if it activates a distinct term set — if any "phase" activates nothing new, collapse it to a UI label and document that.

Add tests/helion/test_single_pulse.py.
```

### Validation prompt
```
Run tests/helion/test_single_pulse.py. Confirm the SPEC Step 6 gate: (1) whole-pulse energy balance closes (sum of compression work in, fusion, radiation, transport, and stored energy reconciles to within tolerance); and (2) the run reproduces the Trenta anchor point from §8 (9 keV bulk / 8 keV ion / 1 keV electron, 8 T, r_s≈6cm, n≈8×10^22, tau_E≈4×10^-5 s) at matching inputs. Show me the energy-balance ledger term by term, and confirm which of the seven phases survived the "distinct term set" test versus which collapsed to UI labels.
```

---

## Phase 8 — Energy Budget & Q_eng (SPEC Step 7)

**Build:** `[H-15]` capacitor→compression→fusion+losses→expansion→recovery chain and the headline Q_eng.

### Implementation prompt
```
Implement SPEC Step 7 in physics/helion/gain.py. Read §3.9 ([H-15]).

Track the full energy chain: W_in (compression work to plasma, <= E_cap), W_exp (work returned to coils via flux change on expansion/recovery), E_recovered = eta_DEC*(W_exp + charged-fusion energy coupled into expansion). Compute Q_sci = E_fus_cum/W_in and the HEADLINE Q_eng = E_recovered/E_cap. Q_eng must be COMPUTED from the cycle, never assumed. Use the fixed proprietary eta_DEC and E_cap from config.py.

Add tests/helion/test_gain.py.
```

### Validation prompt
```
Run tests/helion/test_gain.py. Confirm the SPEC Step 7 gate: energy conserves over the full cycle (capacitor in -> compression -> fusion+losses -> expansion -> recovery), and Q_eng is computed from the energy ledger rather than hard-coded. Show the per-stage energy accounting and both Q_sci and Q_eng. Confirm Q_eng uses E_cap (wall-plug) in the denominator, distinct from Q_sci.
```

---

## Phase 9 — Stability Proxies & Lawson Diagnostics

**Build:** `[H-16]` s* and elongation stability proxies with band warnings, `[H-17]` triple product. (Pulls SPEC §3.10 diagnostics out as their own gate.)

### Implementation prompt
```
Implement §3.10 ([H-16],[H-17]) in physics/helion/stability.py. Read §3.10 and §7.

[H-16]: s* = r_s/rho_i (kinetic parameter) and E = l_s/(2*r_s) (elongation). These are 0D PROXIES, not dynamics — we cannot evolve tilt in 0D. Emit a UI-facing warning when s*/E leave the empirically validated band rather than silently returning numbers.
[H-17]: Lawson triple product Phi = n_i * T_i * tau_E.

Add tests/helion/test_stability.py asserting proxies compute correctly and the band-warning fires at out-of-envelope inputs.
```

### Validation prompt
```
Run tests/helion/test_stability.py. Confirm s* and elongation compute correctly and the out-of-band warning triggers as designed (not silent). Confirm the triple product matches a hand computation. Verify these are surfaced as diagnostics/proxies with no claim of resolving actual tilt dynamics.
```

---

## Phase 10 — Orchestrator Integration (Mode A)

**Build:** wire the single-pulse engine into `sim_runner.py` behind the Mode A (Single Pulse) path, following the one-directional UI→Orchestrator→Physics data flow.

### Implementation prompt
```
Wire the Helion single-pulse engine into the orchestrator (sim_runner.py) for Mode A (Single Pulse). Read the ARCHITECTURE rules: data flows UI -> Orchestrator -> Physics only; physics never imports UI or orchestrator.

The orchestrator should accept a validated Pydantic parameter schema for the 5 core sliders (fill density, magnet strength, pulse speed, pulse offset, compression hold), build the B_w(t) / driver functions, call the physics derivative via solve_ivp(method='Radau'), manage state, and expose results plus the per-phase event narration. Add HDF5 save/load for the run. Do not put any physics math in the orchestrator.

Add an integration test that runs a nominal Mode A pulse end to end.
```

### Validation prompt
```
Run the Mode A integration test end to end with the Nominal preset. Confirm: the Pydantic schema validates/rejects inputs correctly, the orchestrator drives Radau without importing physics internals incorrectly, results round-trip through HDF5 save/load, and per-phase event narration is emitted. Confirm the physics layer still has zero UI/orchestrator imports (grep for violations).
```

---

## Phase 11 — Scenario Presets

**Build:** the five scenario presets — Nominal, Underdriven, Magnet Quench, Conservative, Aggressive Compression.

### Implementation prompt
```
Implement the five Helion scenario presets from the project overview: Nominal, Underdriven, Magnet Quench, Conservative, Aggressive Compression. Each preset is a named set of the 5 core slider values (+ driver shape where relevant, e.g. Magnet Quench = B_w collapse mid-pulse). Presets live in config.py / a presets module, not hard-coded in the UI. Each should produce physically distinct, sensible behavior.

Add a test that runs all five presets and asserts they complete and produce distinguishable outputs.
```

### Validation prompt
```
Run all five presets. Confirm each completes, energy balance closes for each, and they produce qualitatively distinct and physically sensible results (e.g. Underdriven -> low/no gain; Aggressive Compression -> higher T and fusion yield; Magnet Quench -> early loss of confinement). Flag any preset that produces nonphysical numbers or fails a stability-proxy band check.
```

---

## Phase 12 — UI Reconciliation Audit (SPEC Step 8 — LAST for single pulse)

**Build:** the §2 audit — every slider against §2b, every KPI against §2a/§2c — plus **`HelionTwoModeSpec.md`** two-mode architecture (Faithful floor + Exploration levers L1–L4). Supersedes the predecessor Polaris/Experimental η_DEC/E_cap/r_w knob design.

### Implementation prompt
```
Perform SPEC Step 8 — the UI reconciliation audit on helion_panel. Read:
  - FaithfulHelionSpec.md §2 (iff audit), §2b (slider map), §2c (KPI map), §7 (UI caveats)
  - HelionTwoModeSpec.md (Faithful vs Exploration modes, levers L1–L4, §5 UX, §8 build gates)

For EVERY slider in the Helion panel, verify it maps to a Driver Input in §2b; remove or fix any slider that drives an unused quantity. For EVERY KPI/readout, verify it is a State Variable (§2a) or Derived Diagnostic (§2c); remove any KPI that needs a fudge factor.

Implement the two-mode fidelity layer per HelionTwoModeSpec.md:
  - Faithful Mode: locked §2d constants, classical closures, dispute plot (P_ei vs P_fus)
  - Exploration Mode: L1 η_recover (0→0.95), L2 f_rep (average-power only), L3 T_i/T_e assumption dial, L4 Mode C breeding trend
  - Three-panel KPI strip: Faithful | Exploration (sliders) | Helion target (max levers)
  - Hero chart: Q_eng vs η_recover approach curve (never crosses 1)

Add all disclaimers from FaithfulHelionSpec §7 AND HelionTwoModeSpec §2.3/§3.5. Migrate profile keys from polaris/experimental to faithful/exploration.

Produce a table mapping each slider→driver, each KPI→source equation, and each lever→[H-n] coupling.
```

### Validation prompt
```
Confirm the SPEC Step 8 + HelionTwoModeSpec §8 gates:
  (1) no slider drives an unused quantity; no KPI needs a fudge factor
  (2) constants-equalized Exploration ≡ Faithful (bit-for-bit state + Q_eng)
  (3) Q_eng approach curve never crosses 1 across full Exploration envelope
  (4) P_ei vs P_fus dispute plot shows Lackner crossover ordering
  (5) Exploration KPIs carry IF/assuming badges; honest-framing prose tests pass
Show the full slider→driver, KPI→equation, and lever→[H-n] mapping tables.
```

---

## Phase 13 — Modes B & C (SPEC Step 9)

**Build:** Mode B (N-Pulse: repetition rate, capacitor cycle count = lifetime limiter) and Mode C (Lifetime: timescale-zoom hierarchy, He-3/T breeding + decay via `[H-14]`).

### Implementation prompt
```
Implement SPEC Step 9 — Modes B and C. Read §2b (Mode B/C inputs), §3.8 [H-14], and the project overview's multi-timescale architecture and Mode descriptions.

Mode B (N-Pulse): add the N_pulses and f_rep inputs. Run N single pulses at the repetition rate; accumulate energy and the capacitor cycle count, flagging capacitor cycle count as the real pulsed-system lifetime limiter per [H-15].

Mode C (Lifetime): 1-year core lifetime with the same MICRO/MESO/DAILY/MONTHLY/YEARLY timescale-zoom hierarchy as the PWR, including snapshot-based state handoff between tiers. Activate the [H-14] He-3/T breeding terms and the slow T->He3 decay (lifetime view only). Long scales use quasi-static/equilibrium forms per the coupling rules.

Add tests for multi-pulse energy/cycle accounting consistency vs single pulse.
```

### Validation prompt
```
Confirm the SPEC Step 9 gate: multi-pulse (Mode B) energy and capacitor-cycle accounting is consistent with the single-pulse result (N pulses ≈ N × single-pulse energy, within drift tolerance), and the capacitor cycle count is surfaced as the lifetime limiter. For Mode C, confirm the timescale-zoom hierarchy hands state off correctly between tiers via snapshots, breeding/decay terms activate only on the appropriate scales, and long-scale tiers use quasi-static forms (no transient kinetics ODEs running at decade scale).
```

---

## Phase 14 — Final Calibration Pass (SPEC Step 10)

**Build:** tune the free coefficients (`C_τ`, `f_merge`, profile factors) against all §8 anchors and the ~11% MHD-agreement target.

### Implementation prompt
```
Perform SPEC Step 10 — the final calibration pass. Read §8 (calibration anchors) and the §6 physics-validity table.

Tune ONLY the free/empirical coefficients allowed by the spec: C_tau, f_merge, and any profile factors. Do NOT touch validated first-principles equations (Bosch-Hale, brem, equipartition) or the locked/proprietary constants. Calibrate against all §8 anchors (Trenta, Polaris) and the ~11% full-MHD (Cygnus) agreement target from R1.

Produce a calibration report: each tuned coefficient's before/after value, which anchor constrained it, and the resulting model error vs each anchor.
```

### Validation prompt
```
Confirm the SPEC Step 10 gate: model outputs sit inside the published envelope at the matching inputs, and fusion-performance agreement with the full-MHD reference is within ~11% (R1). Show the calibration report with per-anchor errors. Confirm that only C_tau, f_merge, and profile factors were tuned — verify the first-principles equations and proprietary constants were untouched (diff config.py and the validated physics modules against the pre-calibration version).
```

---

## Final Full-System Verification

### Validation prompt
```
Run the entire tests/helion/ suite plus all integration tests. Then produce a final spec-compliance checklist: for each [H-1] through [H-17], state the implementing module, the docstring's cited label, and the passing gate that validates it. Confirm: (1) no magic numbers outside config.py (grep the helion physics package); (2) the §2a state-vector ordering is unchanged; (3) Radau is used for every ODE integration; (4) the physics layer has zero UI/orchestrator imports; (5) all §7 disclaimers render. List any [H-n] equation lacking a passing test as an open gap.
```

---

### Quick phase index

| Phase | SPEC Step | Gate |
|---|---|---|
| 0 | — | Scaffold imports; constants verified |
| 1 | 1 | [H-4] pressure balance closes; β∈(0,1) |
| 2 | 2 | T∝B_w^(4/5); work-form vs scaling agree <1% |
| 3 | 3 | T_i/T_e relax on 1–100 ms; ~10 ratio under fast compression |
| 4 | 4 | Bosch-Hale matches §3.7 table |
| 5 | 5 | Trenta τ_E≈4×10⁻⁵ s; brem is major loss |
| 6 | (6 prereq) | Branch sums + charged/neutron split correct |
| 7 | 6 | Whole-pulse energy closes; reproduces Trenta anchor |
| 8 | 7 | Cycle energy conserves; Q_eng computed |
| 9 | (3.10) | Stability proxies + band warnings |
| 10 | — | Mode A end-to-end through orchestrator |
| 11 | — | Five presets distinct & physical |
| 12 | 8 | No orphan slider; no fudge-factor KPI; disclaimers |
| 13 | 9 | Mode B/C accounting consistent |
| 14 | 10 | Within ~11% MHD; anchors matched |
