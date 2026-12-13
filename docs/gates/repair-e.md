# Gate: repair-e (Phase E — Family coherence)

**Base tip:** `37fd9da` (`production`)  
**Brief:** `RRepair.md` Phase E + Decision 8 + Appendix A (MSR Δβ, Helion residual)  
**Status:** E.1–E.6 **implemented** on cloud branch. Awaiting independent audit.  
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

---

## Commits (logical)

1. `0b62821` — `repair-e step-e.1: failing AppTests for tokamak/MSR Phase E`
2. `2ed281b` — `repair-e step-e.2: tokamak Compare fractions, terminate, restore, annotations`
3. `e951d91` — `repair-e step-e.3: MSR Compare xenon/Δβ, demo, docstring, legends`
4. `8bec95e` — `repair-e step-e.4: Helion faithful η_circuit pin + isolated lever marginals`
5. `1ce2d3e` — `repair-e step-e.5: Helion Lackner exhibit UI simplification`
6. `504b69e` — `repair-e step-e.6: Helion residual test honesty + AppTests`
7. Integration merges onto `cursor/phase-e-family-coherence-8570`

---

## Code-generated gate values (no physics equation changes)

### Tokamak Compare defaults (100% of each machine’s design)

| Machine | f_G | Z_eff | P_aux [MW] | T [keV] | Q | P_fus [MW] |
|---------|-----|-------|------------|---------|---|------------|
| ITER | 0.85 | 1.7 | 50.0 | **8.9584** | **9.3046** | **465.23** |
| SPARC (AFTER) | 0.37 | 1.5 | 11.0 | **7.2684** | **10.3901** | **114.29** |
| SPARC (BEFORE — shared ITER abs) | 0.85 | 1.7 | 11.0 | 0.9414 | 0.0053 | 0.06 |

SPARC house load display: **27.5 MWe** (`P_aux_ref/η_aux = 11/0.4`). Was ≈28 via `.0f`.

Z_eff when applying % of design is clamped to UI range **[1.0, 3.0]** (display/control plumbing only).

### Terminated ITER (`f_G=1.15`)

Plasma temperature / Confinement time / Ignition margin / Fusion power → `value=0`, `value_override=0`, description `TERMINATED — …`. Density limit TRIP; Pressure limit remains NORMAL (Troyon not crossed). Burn `P_fus` traces collapsed by meta/`P_fus` identity (single + Compare).

### Helion Decision 8

| Quantity | BEFORE | AFTER |
|----------|--------|-------|
| Faithful Q_eng @ η_circuit arg/slider 0.9 | ~0.877 (leaked) | **0.032082** (pinned = η_circuit=0) |
| L1 ΔQ @ η_recover=0.95, η_circuit=0.9 | +0.851 (double-count) | **+0.006** |
| L3 ΔQ @ T_i/T_e=8, η_circuit=0.9 | +0.845 (double-count) | **~0** |
| η_circuit separate marginal @ 0.9 | missing | **+0.845** |

Full-pulse / preset residual: no longer asserts “closes” under 105% with ~100% residual. Burn-hold remains `< 12%`. Preset residual documented as order-unity band (does not close).

### Physics diffs

**None** to governing equations or vault constants. Compare input plumbing (fractions × machine refs) only. Helion accounting attribution fixed in UI orchestration (`lever_contributions` / faithful pin); 0D engine unchanged.

---

## Failing-before / passing-after tests

| Test | Old failure | Now |
|------|-------------|-----|
| `test_e2_compare_defaults_*` | SPARC Q≈0.01 / T≈0.94 | SPARC Q≈10.39 / T≈7.27 |
| `test_e2_terminated_*` | Temp/τ/ignition healthy; burn rose | Collapsed TERMINATED; P_fus zeroed by identity |
| `test_e2_reset_*` | Machine keys popped | Explicit per-machine defaults written |
| `test_e2_popcon_annotates_off_range_temperature` | Star clipped silently | Off-range annotation |
| `test_e3_compare_*` / docstring / demo | Xenon absent + dishonest banner; `++`; ρ_net(0)=0 docstring; expander closed | Fixed |
| `test_e4_*` / `test_e5_*` (Helion) | Faithful moved; double-count; sprawl; 1.05 residual claim | Pinned; isolated; exhibit; honest residual |

---

## Suite / live checks

- Full suite on integration tip (pre-gate-doc fixup): **1153 passed, 3 xfailed, 0 failed**, 10331 warnings (Bosch–Hale [H-12] range noise — Phase F D7).
- Phase E AppTests: `tests/test_repair_e.py` + `tests/test_repair_e_helion.py` green (incl. seeded T_i/T_e survives first sidebar mount).
- Probe matrix (`scripts/phase_e_probe_matrix.py`): **22/22 passed** — ITER, SPARC (27.5 MWe), Compare defaults, termination, Restore, MSR Compare/demo/low flow, Helion faithful/favorable, every contested lever low/default/high, family-switch persistence, homepage, PWR defaults. Zero traceback; no absurd NORMAL on terminated plasma performance; Helion ledger Faithful invariant under η_circuit sweep.
- Browser pixel QA: **deferred** (unavailable) — not claimed from AppTest. Chart residuals (Compare aux label → `% of design`, legend margins, SPARC 27.5 / pulse framing, MSR legend `b=110`) code-fixed where controllable.

---

## Decisions Cursor made (brief-unspecified)

1. Compare f_G / Z_eff / aux use `% of design` shared fraction keys (`tok_fg_frac`, etc.); f_G max raised so SPARC can still cross Greenwald (~270%+ of 0.37).
2. Helion surface replaced with one Lackner exhibit (Tyler ruling) rather than patching five-beat sprawl in place; dead sweep modules left on disk for Phase F.
3. η_recover / η_circuit sidebar shown as **%** (cross-family convention).
4. Residual “closes” claim removed; order-unity residual documented rather than inventing new enthalpy accounting (physics change would need approved diff).

---

## Remaining / deferred

- Browser pixel QA for legend/annotation overlap and SPARC tick cosmetics.
- Phase F: dead Helion sweep/lifetime module deletion, docs polish, session reset, xfails, D5–D8.
- Phase 8 / 9: out of scope.
