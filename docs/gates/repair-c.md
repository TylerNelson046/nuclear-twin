# Gate: repair-c (Phase C — Validity domains, DNBR, centerline)

**Base tip:** `a00d97a` (B.6.5 / C prep)  
**Brief:** `RRepair.md` Phase C + Tyler amendments (this run)  
**Status:** C2–C5 **implemented** on `production`. Awaiting independent audit.  
**Do not tag. Do not FF `main`. Do not start Phase D.**

Pinning rule: do not embed this file’s own commit SHA as “ending commit.”

---

## Checklist

| Step | Intent | Status |
|------|--------|--------|
| C1 | Failing production-path tests (rewritten) | DONE — then green after C2–C5 |
| C2 | PWR invalid domain: hide KPIs + slider ODE | DONE |
| C3 | DNBR project envelope + scenario end flow/heat | DONE |
| C4 | Centerline steady-only; Compare bases | DONE |
| C5 | η correction deleted; explainer; MSR; B validity; k 1.002004 | DONE |
| Tokamak validity | Deferred to Phase E | DEFERRED |
| B inventory paperwork | Deferred to Phase F (k print fixed now) | DEFERRED |
| C gate | Suite green + live checks + push; STOP | DONE — awaiting audit |

---

## Tyler rulings (binding)

1. Invalid PWR domain: **hide** KPI faces and slider ODE. Show inputs, reason, predicted outlet, recovery. Invalid if commanded power > 0 and (flow ≤ 0 **or** predicted bulk outlet ≥ 344 °C). Power basis = commanded thermal (sidebar Power % × rated).
2. DNBR **project envelope only**: flow 50–100%, bulk outlet < 344 °C, finite positive total heat; actual flow + fission+decay. Else N/A. No 0.05 floor, no capped 10.00 NORMAL, non-finite never NORMAL.
3. Centerline: steady valid only, average-rod approx. Transient/SCRAM/SBO/LOFA → N/A. No new radial model. Compare labels honest.
4. **Delete** unsourced η outlet correction; dialed η is η. Keep Eq I.2.5c flow factor. Banner if η > Carnot.
5. Tokamak → Phase E.
6. B inventory → Phase F; **k warn prints 1.002004** (not 1.002).

---

## Domain table (exact bounds / provenance)

| Bound | Value | Provenance |
|-------|-------|------------|
| Steady invalid | `P_cmd > 0` and (`flow ≤ 0` or `T_out_pred ≥ 344 °C`) | Decision 2 + Tyler |
| Power basis | commanded `Power% × P_RATED_TH` | Tyler |
| T_sat | `SAT_TEMP_PRIMARY_C` = **344 °C** | config / primary pressure |
| DNBR flow | **[0.50, 1.00]** | Tyler project envelope |
| DNBR outlet | `< 344 °C` | single-phase project |
| DNBR heat | finite `P_fission + P_decay > 0` | Decision 1 + Tyler |
| MSR heat-rise flow | **≥ 0.20** | Phase C project envelope |
| η dialed | no outlet correction | Tyler |
| η flow factor | `(ṁ/ṁ_rated)^0.3` | Eq I.2.5c SPEC |
| Carnot | ≈ **0.445455** | Eq I.2.5a |
| k warn | **1.002004** | Decision 3 +200 pcm exact |

---

## Exact before / after

| Case | Before (`a00d97a`) | After (this run) |
|------|--------------------|------------------|
| Defaults P100/F100 | DNBR ≈ **1.662** NORMAL; KPIs shown | DNBR ≈ **1.662** SAFETY; domain valid; centerline average-rod approx shown |
| P100 / F0 | Calmish KPIs; no banner; ODE ran | **Invalid banner**; KPIs **hidden**; slider ODE **suppressed**; Tout pred **293.0 °C** |
| P100 / F1% | T_fuel≈4247 °C, ρ≈−189k carded | **Invalid** (Tout pred **3845.8 °C** ≥ 344); KPIs hidden; ODE suppressed |
| P100 / F10% | DNBR 1.662→**2.459** NORMAL | Domain **invalid** (Tout **648.3 °C**); DNBR path N/A if reached |
| Valid reduced P50/F50 | Worked | **Valid** Tout **328.5 °C**; KPIs + ODE allowed |
| Zero power | DNBR≈1.670 via crit_q NORMAL; always “large positive” copy | DNBR **N/A — total heat ≤ 0**; explainer follows ρ sign |
| Boron excursion (e.g. B→0 / large +ρ) | TRIP cards; ODE still ran | Validity banner + **ODE suppressed** (ρ/crit-search based, not B=0 alone) |
| η above Carnot (0.50) | Ordinary MWe; cold outlet boosted η | Dialed η=0.50 → MWe **1700** at rated; **η>Carnot banner**; cold=design MWe (**1122** both — correction gone) |
| MSR F1 | ΔT ≈ **28.0 °C** | **28.03 °C** |
| MSR F1% | Would show ~**2803 °C** as ordinary | Heat rise **N/A** + banner (flow < 20%) |
| MSR P0 | — | ΔT **0.0 °C** |
| LOFA / SCRAM / SBO DNBR | 10.00 NORMAL when sat/huge | **N/A** (envelope / sat / low flow) |
| LOFA / SCRAM / SBO centerline | Could sit below fuel avg | **N/A — transient/scenario** |
| k warn face | `1.002` | **`1.002004`** |

### Efficiency probe (after)

| State | Tout °C | η dial | MWe | implied η | > Carnot? |
|-------|---------|--------|-----|-----------|-----------|
| Any Tout @ η=0.33, F100 | unused | 0.33 | **1122.0** | 0.3300 | no |
| η=0.50 | unused | 0.50 | **1700.0** | 0.5000 | **yes** (banner) |

---

## C1 production-path tests

File: `tests/test_repair_c1.py` (rewritten). Covers: domain import wiring, 0%/1% invalid + suppress ODE, valid 50/50, DNBR N/A paths, LOFA DNBR N/A, zero-power DNBR N/A, scenario centerline N/A, steady centerline label, zero-power explainer sign, η correction deleted, MSR low-flow N/A, k 1.002004, mixed-state gate.

---

## Suite / live

**Suite:** **1089 passed, 0 failed, 3 xfailed** (warnings ~8190).

**Live checks (AppTest / Streamlit :8503):**

| Case | Result |
|------|--------|
| Defaults | no invalid banner; k warn **1.002004**; centerline shown |
| F0 / F1 / F10 @ P100 | **Invalid steady** banner; KPIs/ODE suppressed |
| P50/F50 | valid; k-eff KPIs present |
| P0 | zero-power explainer; DNBR N/A (heat≤0); defaults still “large positive” (ρ≈+4902) |
| B=0 | reactivity/boron validity + ODE suppressed |
| η=50% | η above Carnot banner |
| MSR F1% | heat-rise envelope banner + Core heat rise N/A |
| LOFA / SCRAM / SBO | DNBR N/A; centerline N/A; end-state snapshot |

---

## Unresolved

- Tokamak validity → Phase E  
- Full B inventory paperwork → Phase F  
- Phase D+ not started  
- No `repair-c` tag until independent audit  
- No `main` fast-forward  
