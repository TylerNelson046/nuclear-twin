# Gate: repair-e (Phase E — Family coherence)

**Base tip:** `37fd9da` (`production`)  
**Brief:** `RRepair.md` Phase E + Decision 8 + Appendix A (MSR Δβ, Helion residual)  
**Status:** E.1–E.6 **implemented**; independent-audit blockers (slider ownership, one-run exhibit, 3 levers, η_circuit 97.5%, tokamak terminate/POPCON/f_G, Z_eff disclose, MSR xenon axis) fixed with rendered AppTest proof. Awaiting independent audit.  
**Do not tag. Do not FF `main`. Do not start Phase F / 8 / 9.**

Pinning rule: do not embed this file's own commit SHA as "ending commit."

---

## Checklist

| Item | Requirement | Status |
|------|-------------|--------|
| E.1 | Failing-first production-path tests for Compare SPARC collapse, terminated KPIs/burn, Restore, MSR xenon, Helion η_circuit/levers/persistence | DONE |
| E.2 | Tokamak Compare per-machine fractions/refs; coherent ITER/SPARC defaults; POPCON off-range; terminate by identity; Restore explicit writes; legend/copy fixes | DONE |
| E.3 | MSR Compare xenon + Δβ_circ; double-plus fix; calibrated criticality plug; msr_short docstring; demo expander; legends; 120 s; Phase C flow intact | DONE |
| E.4 | Helion Decision 8: faithful η_circuit=0; isolated marginals; η_circuit own lever | DONE |
| E.5 | Lackner exhibit UI (question → ledger → assumptions → levers → gap → conclusion); persist levers; strip sweeps/R7 leakage; calibrated anchor headline | DONE |
| E.6 | Residual test honesty (no 100% residual under 105% “closes”); Helion AppTests | DONE |
| Appx A | MSR Δβ + Helion residual cleared; chart residuals live-checked where code-controllable (pixel QA deferred) | DONE / DEFERRED pixel |
| Audit | Slider ownership (restore only on enter); one shared exhibit bundle; exactly 3 contested levers; η_circuit max 97.5%; gap η_circuit/TiTe/combined @ .95; terminate T+P_fus; POPCON omit when terminated; f_G≥1; Z_eff disclose; house-load from actuals; MSR xenon y2; deep AppTests | DONE |

---

## Commits (logical)

1. `0b62821` — `repair-e step-e.1: failing AppTests for tokamak/MSR Phase E`
2. `2ed281b` — `repair-e step-e.2: tokamak Compare fractions, terminate, restore, annotations`
3. `e951d91` — `repair-e step-e.3: MSR Compare xenon/Δβ, demo, docstring, legends`
4. `8bec95e` — `repair-e step-e.4: Helion faithful η_circuit pin + isolated lever marginals`
5. `1ce2d3e` — `repair-e step-e.5: Helion Lackner exhibit UI simplification`
6. `504b69e` — `repair-e step-e.6: Helion residual test honesty + AppTests`
7. `3b72fe9` — `repair-e step-e.gate: persistence fix, probe matrix, gate evidence`
8. Audit-blocker fixups on `cursor/phase-e-family-coherence-8570` (this tip)

---

## Code-generated gate values (no physics equation changes)

Generated from live helpers (not hand-copied).

### Tokamak Compare defaults (100% of each machine’s design)

| Machine | f_G | Z_eff | P_aux [MW] | T [keV] | Q | P_fus [MW] | House [MWe] |
|---------|-----|-------|------------|---------|---|------------|-------------|
| ITER | 0.85 | 1.7 | 50.0 | **8.9584** | **9.3046** | **465.23** | **125.0** |
| SPARC | 0.37 | 1.5 | 11.0 | **7.2684** | **10.3901** | **114.29** | **27.5** |

House-load subtitle uses `plant_output(...).P_recirc` per machine (not hardcoded 27.5/125).  
Z_eff % of design that exits UI domain **[1.0, 3.0]** returns `(raw, applied)` clamps — disclosed in Compare UI (never silent). At 100% design, clamps = `{}`.

### Terminated ITER

| Case | Result |
|------|--------|
| `f_G=1.15` | Temp / Confinement / Ignition / Fusion → 0 + `TERMINATED`; Density TRIP; burn **T and P_fus** traces zeroed by meta qty |
| `f_G=1.000` | Inclusive: Density TRIP **and** `_shot_terminated` True; Plasma temperature → 0 |
| POPCON when terminated | Operating-point star **omitted**; annotation contains `TERMINATED` |

### Helion Decision 8 + audit

| Quantity | Value |
|----------|-------|
| Faithful Q_eng (η_circuit pinned 0) | **0.032082** |
| Exploration Q_eng @ η_recover=0.95, T_i/T_e=8, η_circuit=0.9 | **0.882789** |
| L1 ΔQ (isolated) | **+0.006015** |
| L3 ΔQ (isolated) | **~0** |
| η_circuit ΔQ @ 0.9 (isolated) | **+0.844690** |
| Contested levers on exhibit | **exactly 3** (η_recover, T_i/T_e, η_circuit) — f_rep / L4 breeding off page |
| η_circuit slider max | **97.5%** (`_frac_to_pct_tenths(0.975)`; `int(round(0.975*100))=98` trap avoided) |
| Faithful baseline η_circuit | **0** |
| Ledger | Fusion Recovery always shown; sources+sinks ≈ **100.0001%** of E_cap; one shared `HelionExhibitBundle` |
| Gap table | η_circuit requirement + T_i/T_e closure + combined-bound @ η_recover=.95, η_circuit=.95, T_i/T_e=10 |
| Slider ownership | `restore_helion_levers` only on family **enter**; persist only on **leave**; same-family rerun never overwrites widgets |

### MSR Compare (xenon axis)

Xenon on **yaxis2**; primary net/Δβ autoscale stays readable (`Δβ_circ ≈ +204 / +96` pcm visible; primary range within ±800 pcm, not ±2500).

### Physics diffs

**None** to governing equations or vault constants. UI plumbing / display / ownership only.

---

## Deep AppTest proofs (audit)

| Test | Assertion |
|------|-----------|
| `test_e_helion_levers_retain_across_family_switch_and_move_exploration` | Every lever non-default → rerun → PWR → drop widgets → Helion; exact retention; exploration moves; Faithful Q invariant; slider max 97.5 |
| `test_e_helion_one_bundle_ledger_reconciles_with_fusion` | Shared Faithful result; Fusion present; src+sink≈100%; lever ids = {L1,L3,η_circuit} |
| `test_e_helion_gap_table_names_eta_circuit_and_combined_at_95` | Rendered gap names η_circuit req + combined @ .95 |
| `test_e_tokamak_*` | Compare KPIs; house from actuals; Z_eff clamp disclosed; T+P_fus zeroed; f_G=1 TRIP+terminate; POPCON omit |
| `test_e_msr_*` | Xenon secondary axis; demo control_pcm=100 |

Do **not** claim legend/pixel QA from AppTest.

---

## Suite / live checks

- Full suite: see tip commit message / CI after push.
- Probe matrix (`scripts/phase_e_probe_matrix.py`): deep retention + η_circuit 97.5 high.
- Browser pixel QA: **deferred** — not claimed from AppTest.

---

## Remaining / deferred

- Browser pixel QA for legend/annotation overlap and SPARC tick cosmetics.
- Phase F: dead Helion sweep/lifetime module deletion, docs polish, session reset, xfails, D5–D8.
- Phase 8 / 9: out of scope.
