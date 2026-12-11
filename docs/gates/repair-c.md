# Gate: repair-c (Phase C — Validity domains, DNBR, centerline)

**Base tip:** `5cead81` (B.6 complete) + B.6.5 commits on `production`  
**Brief:** `RRepair.md` Phase C + Appendix A (PWR mixed-state / efficiency correction)  
**Status:** **C1 failing tests recorded. C2–C5 APPROVED-DIFF ONLY — no production physics applied.**  
**STOP for Tyler approval before any C2–C5 code.**

Pinning rule: do not embed this file’s own commit SHA as “ending commit.”

---

## Checklist

| Step | Intent | Status |
|------|--------|--------|
| C1 | Failing tests against current code | DONE — 10 failed (see below) |
| C2 | PWR steady-state domain (Decision 2) | **PENDING APPROVAL** — diff below |
| C3 | DNBR validity (Decision 1) | **PENDING APPROVAL** — diff below |
| C4 | Centerline coherence | **PENDING APPROVAL** — diff below |
| C5 | Other validity (zero-power explainer, B=0, η>Carnot, MSR flow, Tokamak) | **PENDING APPROVAL** — diff below |
| C gate | Approved diff + live checks | **WAITING** |

---

## C1 — Exact failures (current production)

Suite command: `pytest tests/test_repair_c1.py` → **10 failed, 0 passed**.  
Full suite at prep tip: **1073 passed, 10 failed (C1 only), 3 xfailed**.

| Test | Exact failure |
|------|---------------|
| `test_c1_invalid_domain_api_exists_for_zero_flow_at_power` | `AssertionError: missing pwr_steady_domain_status — 100%/0% flow still presents ordinary KPIs` |
| `test_c1_100pct_power_1pct_flow_not_ordinary_normal_snapshot` | `AssertionError: assert False` (`hasattr(..., 'pwr_steady_domain_status')`); snap measured `T_fuel≈4247 °C`, `ρ≈−189377 pcm` |
| `test_c1_dnbr_does_not_rise_when_flow_drops_into_saturation` | `ImportError: cannot import name 'dnbr_validity'`; measured DNBR **1.662 → 2.459** at P100% F100%→10% with `T_out≈648 °C ≥ T_sat` |
| `test_c1_lofa_end_dnbr_not_normal_above_saturation` | `ImportError: dnbr_validity`; LOFA end measured `T_cool≈348 °C` (sat), raw DNBR ≫10, card **value=10.0 · NORMAL** |
| `test_c1_zero_power_dnbr_not_default_hfp_normal` | `ImportError: dnbr_validity`; zero-cmd UI path uses **crit power** → DNBR **≈1.670 NORMAL** |
| `test_c1_scram_sbo_centerline_not_below_fuel_average[scram]` | `centerline 293.79 °C < fuel average 302.21 °C` |
| `test_c1_scram_sbo_centerline_not_below_fuel_average[sbo]` | `centerline 509.05 °C < fuel average 513.50 °C` |
| `test_c1_zero_power_explainer_not_large_positive_when_rho_negative` | missing `zero_power_explainer_text`; live `st.info` always says “large positive” whenever `power_frac≤0` |
| `test_c1_boron_zero_and_eta_above_carnot_get_validity_treatment` | missing `pwr_snapshot_validity` |
| `test_c1_msr_zero_flow_heat_rise_not_unchanged_without_banner` | missing `msr_core_heat_rise_C`; live `dT_core = P/(mdot_rated·cp)` **ignores flow**; slider floored at `FLOW_FRACTION_MIN` |

### Measured baselines (current code)

| Case | Observation |
|------|-------------|
| Defaults (P100/F100) | DNBR ≈ **1.662** NORMAL; fuel avg ≈ 730 °C; centerline approx ≈ 826 °C |
| P100 / F0 | ODE snap `T_fuel≈695 °C`, `T_cool≈293 °C`, `ρ≈+842 pcm`, `k≈1.008` — **no invalid-domain banner**; DNBR path → 0 TRIP via G≈0 |
| P100 / F1% | `T_fuel≈4247 °C`, `T_cool≈3846 °C`, `ρ≈−189377 pcm` — absurd algebraic/ODE steady state still carded |
| P100 F100→10% DNBR | **1.662 → 2.459** (correlation `G^(−0.212)` outside single-phase domain) |
| Zero power DNBR | UI uses `crit_power_frac` for q → **≈1.670 NORMAL** |
| LOFA end | sat + DNBR display clamp **10.00 NORMAL** |
| SCRAM/SBO | profile centerline **below** ODE fuel average |
| Zero-power defaults | `ρ≈+4902 pcm`, `k≈1.05155` (matches brief); disturbed negative ρ still gets “large positive” copy |
| B=0 @ P100 | `ρ≈+10333 pcm` → TRIP badge, but no validity banner |
| MSR heat rise | independent of `flow_frac` |

---

## Diagnosis (C2–C5)

### Decision 2 — PWR steady domain
R1 guards division-by-zero at mdot≈0 by freezing a calmish thermal node, which **masks** “no valid single-phase steady state at positive power / zero forced flow.” Algebraic outlet `P/(ṁ·cp)` at low flow exceeds `T_sat` while W-3 still returns a finite DNBR that **improves** as G drops. Domain checks must run **before** algebraic KPIs and slider ODE presentation.

### Decision 1 — DNBR
Simplified Tong W-3 (`physics/thermal_hydraulics.dnbr`) is only meaningful in a **single-phase subcooled** project envelope. Outside it, keep the correlation code but render **N/A — outside DNBR validity** with reason. Do not cap the printed value at 10 to look calm (margin bar may saturate; printed valid value stays raw).

### Centerline
`fuel_radial_profile(P_th, T_cool)` uses commanded/fission power only. Post-SCRAM/SBO the ODE fuel node still holds stored energy while `n→0`, so profile centerline collapses toward `T_cool` and can sit **below** fuel average. Fix: total-heat/stored-energy-consistent centerline, or N/A with reason in those states. Compare “hottest” must use centerline or be renamed.

### Zero-power explainer
Unconditional “large positive / dilute-boron” copy. Must condition on actual `ρ` sign, boron, rods, temperature, poison basis.

### MSR heat rise
`dT = P_th / (MDOT_SALT_MSR · CP)` ignores flow. At no-flow: N/A + banner. State ODE time base / frozen Sm limitation in copy.

### Efficiency correction (Appendix A — Phase C)
```python
outlet_correction = max(0.85, 1.0 - 0.001 * (outlet_temp_C - 325.5))
```
- **Sign:** hotter outlet **lowers** η (teaching factor; opposite of usual Rankine intuition).
- **Anchor:** 325.5 °C (near design outlet).
- **Floor only:** 0.85 — **no upper clamp**, so cold outlet yields correction **> 1** (293 °C → 1.0325).
- Combined with high η slider can exceed Carnot with no validity flag.

---

## Proposed domain bounds and provenance

| Bound | Value | Provenance / label |
|-------|-------|--------------------|
| DNBR min flow | `flow_frac ≥ 0.05` | **Project envelope** — matches `LOFA_NATCIRC_FRAC` floor; not a Tong validation limit |
| DNBR saturation | `T_outlet < SAT_TEMP_PRIMARY_C` (`344 °C`) | Thermodynamic single-phase requirement for this W-3 teaching form |
| DNBR zero heat | `total_heat_W = P_fission + P_decay > 0` | Decision 1; zero-heat → N/A |
| DNBR quality | keep existing `x_e` clamp; out-of-domain if predicted outlet ≥ sat | Project |
| Steady domain zero/low flow | `power_frac > 0` and (`flow_frac ≤ 0` or `T_outlet_pred ≥ T_sat`) → **invalid** | Decision 2 |
| Steady domain reduced valid | e.g. P50/F50 or P100/F40 if `T_out < T_sat` still **valid** | Decision 2 “reduced-power/flow that remain inside domain” |
| Default DNBR | remain ≈ **1.66–1.67** at HFP | No correlation retune unless approved |
| η Carnot | `carnot_efficiency()` ≈ **0.445** | Eq I.2.5a / config `T_HOT`/`T_COLD` |
| η outlet correction upper | propose **clamp ≤ 1.0** | Project honesty; does not reverse sign without separate approval |
| MSR no-flow | `flow_frac ≤ FLOW_FRACTION_MIN` → heat-rise N/A | Mirror Decision 2 spirit for MSR |

---

## Proposed production diff (NOT APPLIED)

### C2 — `ui/transient.py` (+ small helper module if needed)
- Add `pwr_steady_domain_status(power_frac, flow_frac, …) -> DomainStatus(valid, reason, recovery)`.
- Before KPI strip / slider ODE presentation: if invalid, show **banner** (why + how to recover); still allow inputs/Restore; **do not clamp** T/ρ/power to look sane.
- Zero commanded power remains the zero-power snapshot path (Decision 2).

### C3 — `physics/thermal_hydraulics.py` + Transient DNBR card path
- Add `dnbr_validity(...)` returning `(in_domain, reason)`.
- Callers: if out of domain → `make_dnbr_na_card(reason=…)`; never print 10.00 NORMAL for LOFA/sat/zero-heat.
- Use **actual flow** and **total heat** (fission + decay) for q_linear when scenario end-state.
- Zero-power: do **not** substitute `crit_power_frac` into DNBR.

### C4 — centerline
- Label average-rod vs hot-rod/peaking.
- Transient path: total-heat/stored-energy-consistent centerline **or** N/A with reason when profile would fall below fuel average.
- Compare “hottest” → centerline or rename.

### C5 — other validity
- `zero_power_explainer_text(...)` conditioned on ρ sign / B / rods / T / poisons.
- `pwr_snapshot_validity` for B=0 (prompt supercritical) and η>Carnot.
- `msr_core_heat_rise_C(power, flow)` using actual `ṁ`; None at no-flow + banner; disclose ODE time base / frozen Sm.
- Tokamak cold/hot extrapolation: validity label or N/A where 0D cannot support NORMAL.

### Efficiency (Appendix A) — optional companion diff
- Keep APPROXIMATION label.
- Propose `outlet_correction = min(1.0, max(0.85, 1.0 - 0.001*(T-325.5)))` (upper clamp only) **unless** Tyler prefers sign reversal — present both options; **do not apply** until approved.
- Validity banner when dialed η or implied η > Carnot.

---

## Before / after table (defaults & required live cases)

Values marked **after** are the **intended** post-approval behavior (not yet in code).

| Case | Before (current) | After (proposed) |
|------|------------------|------------------|
| Defaults P100/F100 | DNBR ≈1.662 NORMAL; centerline > fuel avg | **Unchanged** DNBR ≈1.66–1.67 NORMAL; domain valid |
| P100 / F0 | Calmish T + ρ≈+842; no domain banner | **Invalid-domain banner**; KPIs not presented as ordinary steady; DNBR N/A (zero/low flow) |
| P100 / F1% | T_fuel≈4247 °C, ρ≈−189k pcm, cards still drawn | **Invalid-domain banner** (outlet ≫ sat / low flow); no calm NORMAL story |
| P100 F100→10% | DNBR 1.662→**2.459** NORMAL | DNBR **N/A — outlet ≥ sat** (and/or flow below project floor) |
| Valid reduced (e.g. P50/F50) | Works | **Still works** if `T_out < T_sat` and flow in domain |
| Zero power | DNBR≈1.670 NORMAL via crit_q; explainer “large positive” | DNBR **N/A — zero heat**; explainer matches actual ρ (defaults +4902 ok; −9493 not “large positive”) |
| Boron = 0 | TRIP on ρ only | TRIP **+** validity / prompt-supercritical treatment |
| η above Carnot | Ordinary MWe cards | Validity banner; informational electrical unchanged (Decision 4) |
| MSR F0 | Same ΔT as rated flow (formula ignores ṁ) | Heat rise **N/A** + banner |
| LOFA end | DNBR 10.00 NORMAL above sat | DNBR **N/A — saturated / outside validity** |
| SCRAM / SBO | Centerline < fuel average | Centerline ≥ fuel avg **or** N/A with reason |

### Efficiency correction probe (current)

| State | Tout °C | η dial | correction | implied η | > Carnot (0.445)? |
|-------|---------|--------|------------|-----------|-------------------|
| Cold | 293 | 0.33 | 1.0325 | 0.3407 | no |
| Design | 325.5 | 0.33 | 1.0000 | 0.3300 | no |
| Sat | 344 | 0.33 | 0.9815 | 0.3239 | no |
| η=0.50 design | 325.5 | 0.50 | 1.0000 | 0.5000 | **yes** |
| η=0.50 cold | 293 | 0.50 | 1.0325 | 0.5163 | **yes** |

---

## Live check plan (after approval + C2–C5 land)

- Defaults; 0% / 1% / 10% flow at 100% power; valid reduced power/flow; zero power; boron 0; η above Carnot; MSR zero flow; LOFA / SCRAM / SBO DNBR + centerline.

---

## Decisions for Tyler (flagged)

1. DNBR min-flow floor **0.05** (LOFA NC) vs stricter **0.10** project envelope?
2. Efficiency: **upper-clamp only** vs **sign reversal** of outlet correction?
3. Invalid domain: hide KPI numeric faces vs show raw numbers under banner (brief says do not clamp to look sane — prefer **show raw + banner**)?
4. SCRAM/SBO centerline: recompute from stored energy vs **N/A** when profile incoherent?

---

## Unresolved / out of scope

- No C2–C5 production edits until approval.
- Phase D+ not started.
- No `repair-c` tag; no `main` FF.
