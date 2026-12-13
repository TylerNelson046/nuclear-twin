# Gate: repair-c (Phase C — Validity domains, DNBR, centerline + C.6 fixes)

**Base tip:** `f856d01` (`production`)  
**Brief:** `RRepair.md` Phase C + C.6 fixes  
**Status:** C2–C6 **implemented** on cloud branch. Awaiting independent audit.  
**Do not tag. Do not FF `main`.**

Pinning rule: do not embed this file's own commit SHA as "ending commit."

---

## Checklist

| Step | Intent | Status |
|------|--------|--------|
| C1 | Failing production-path tests (`tests/test_repair_c1.py`) | DONE |
| C2 | PWR invalid domain: hide KPIs + slider ODE | DONE |
| C3 | DNBR project envelope + scenario end flow/heat | DONE |
| C4 | Centerline steady-only; Compare bases | DONE |
| C5 | η correction deleted; explainer; MSR; B validity; k 1.002004 | DONE |
| C.6.1 | Mixed rods-100%: centerline N/A when bases incoherent or `Tcl < T_fuel_avg` | DONE |
| C.6.2 | Prompt-supercritical only when `ρ ≥ β_eff` (`650.2 pcm`); delayed-supercritical (`+200 < ρ < β_eff`) runs ODE | DONE |
| C.6.3 | DNBR steady-state only; all transient scenarios incl. SCRAM → N/A with reason | DONE |
| C.6.4 | Gate values verified directly from code execution | DONE |
| C.6.5 | Rendered AppTest coverage (`tests/test_repair_c6.py`): invalid suppression, valid reduced P50/F50/B1280, prompt DNBR+CL N/A (P50/F50/B1200, B0, P1), mixed rods, SCRAM, B=0/rods 100%, true prompt, MSR low flow | DONE |
| Tokamak validity | Deferred to Phase E | DEFERRED |
| B inventory paperwork | Deferred to Phase F (k print fixed now) | DEFERRED |

---

## Domain table (exact bounds / provenance — generated from code)

| Bound | Value | Provenance |
|-------|-------|------------|
| Steady invalid | `P_cmd > 0` and (`flow ≤ 0` or `T_out_pred ≥ 344 °C`) | Decision 2 + Phase C ruling |
| Power basis | commanded `Power% × P_RATED_TH` | Phase C ruling |
| `T_sat` | `SAT_TEMP_PRIMARY_C` = **344 °C** | `config.py` / 2250 psia primary |
| DNBR mode | **Steady operating snapshots only** (all transient scenarios incl. SCRAM → N/A) | C.6.3 |
| DNBR flow | **[0.50, 1.00]** | Phase C project envelope |
| DNBR outlet | `< 344 °C` | single-phase project envelope |
| DNBR heat | finite `P_fission + P_decay > 0` | Decision 1 + Phase C |
| Prompt-supercritical | `ρ ≥ β_eff` = **650.2 pcm** (`BETA_TOTAL × 1e5`) | Eq I.1.1a Keepin 6-group (C.6.2) |
| Delayed-supercritical | `+200 pcm < ρ < 650.2 pcm` (WARNING/TRIP badge; ODE runs) | Decision 3 + C.6.2 |
| Centerline coherence | Steady valid only AND `|P_cmd − P_op| ≤ 2%` AND `T_cl ≥ T_fuel_avg` | C.6.1 |
| MSR heat-rise flow | **≥ 0.20** | Phase C project envelope |
| η dialed | no outlet correction | Phase C ruling |
| η flow factor | `(ṁ/ṁ_rated)^0.3` | Eq I.2.5c (`SPEC.md`) |
| Carnot (`carnot_efficiency()`) | **0.445455** | Eq I.2.5a |
| `k` warn (`K_EFF_WARN_EXACT`) | **1.002004** | Decision 3 `+200 pcm` exact |

---

## Code-verified before / after (C.6 + D.2 calibration)

Defaults below are generated from live helpers (`dnbr_card_for_state`, `fuel_radial_profile`, `P_RATED_TH × η`). Phase D.2 unifies excess reactivity (`+15,200` → `+16,496.937802 pcm`) and default boron (`1067` → `1200 ppm`); see `docs/gates/repair-d.md`.

| Case | Old rendered defaults (pre-repair) | New rendered defaults (code-verified) |
|------|------------------------------------|----------------------------------------|
| Defaults HFP KPIs | `DNBR = 1.670`, centerline `823.6 °C`, `MWe = 1117.6` (η=0.33) | **`DNBR = 1.662`**, centerline **`825.7 °C`**, **`MWe = 1122.0`** (η=0.33); at η=0.50 → **`MWe = 1700.0`** |
| Defaults P100/F100 post-D.2 B=1200 | (legacy B=1067: `ρ = −8.01 pcm`, `k = 0.999920`) | `ρ = 0.00 pcm`, `k = 1.000000`, `Tf = 730.18 °C`, `Tc = 328.53 °C`, `Tcl = 825.74 °C`, `DNBR = 1.662`; domain valid; centerline coherent |
| P100 / F0% | Banner printed `Tout pred 293.0 °C` | **Invalid banner** (`Tout = inf`, printed as `unbounded (no forced flow — transient heat-up)`); KPIs hidden; ODE suppressed |
| P100 / F1% | Invalid (`Tout = 3845.77 °C`) | **Invalid** (`Tout = 3845.77 °C ≥ 344 °C`); KPIs hidden; ODE suppressed |
| P100 / F10% | Invalid (`Tout = 648.28 °C`) | **Invalid** (`Tout = 648.28 °C ≥ 344 °C`); KPIs hidden; ODE suppressed |
| P100 / F49% & F50% | Invalid (`365.51 °C`, `364.06 °C`) | **Invalid** (`365.51 °C`, `364.06 °C ≥ 344 °C`); KPIs hidden; ODE suppressed |
| P100 / F70% | Valid (`Tout = 343.75 °C < 344 °C`) | **Valid** (`Tout = 343.75 °C < 344 °C`); KPIs shown |
| Valid reduced P50/F50 | Valid (`Tout = 328.53 °C`) | **Valid** (`Tout = 328.53 °C`); KPIs shown |
| Zero power P0 (B=1067) | `ρ = +4901.90 pcm`, `k = 1.05155`, DNBR N/A | Unchanged; explainer conditioned on actual sign |
| Mixed Rods=100% (P100/F100/B=1067) | **BUG:** `Tcl = 328.53 °C NORMAL` below `Tf = 730.18 °C` | **Fixed:** Centerline **N/A** (incoherent power/thermal basis: commanded 100% vs operating 0%); DNBR **N/A** |
| Delayed-supercritical B=0 / Rods=100% (`ρ = +332.51 pcm < β_eff = 650.2`) | **BUG:** Flagged `"Prompt-supercritical"` and suppressed 300 s ODE | **Fixed:** Not labelled prompt-supercritical; 300 s slider ODE runs |
| True prompt-supercritical B=0 / Rods=0% (`ρ = +10,332.51 pcm ≥ β_eff`) | Flagged prompt + ODE suppressed | Flagged **Prompt-supercritical (`ρ ≥ β_eff = 650.2 pcm`)**; ODE suppressed |
| SCRAM end state (`t = 300 s`) | **BUG:** Rendered `DNBR = 95.42 NORMAL` | **Fixed:** DNBR **N/A** (`transient/scenario end-state (scram) — DNBR is steady-state only`); centerline **N/A** |
| All 5 scenarios DNBR & centerline | SCRAM/REA/Boron-Dil could compute finite DNBR | **All 5 scenarios (`scram`, `rod_ejection`, `lofa`, `boron_dilution`, `sbo`):** DNBR **N/A** and centerline **N/A** with reason |
| η above Carnot (0.50) | Pre-repair η×P path differed (`1117.6` at 0.33) | Code-generated: `MWe = 1700.0` at η=0.50 vs `1122.0` at η=0.33; Carnot banner (`0.50 > 0.445455`) |
| MSR F100 / F1% / F0% / P0 | `28.03 °C` / N/A / N/A / `0.00 °C` | Verified via rendered AppTest (`28.0289 °C` at F100; N/A + banner at F1% and F0%; no `2803 °C`) |

---

## C.6 Tests

- `tests/test_repair_c1.py` (16 passed) + `tests/test_repair_c6.py` (14 passed) = **30 passed**.
- Failing-first run of `tests/test_repair_c6.py` on unmodified `f856d01`: **11 failed, 2 passed** (proving mixed-rods centerline NORMAL below fuel avg, prompt threshold at +200 vs `β_eff`, SCRAM DNBR 95.42 NORMAL, zero-flow `293.0 °C` banner).
- Post-fix run: **30 passed, 0 failed**.
