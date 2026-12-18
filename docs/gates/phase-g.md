# Gate: phase-g.5 (Helion two-mode rebuild)

**Base tip:** Phase G audit PASSED at `48e2d64` on `phase-g-helion-pulse-lab`  
**Branch:** `phase-g-helion-pulse-lab` (PR #4 — do not merge)  
**Status:** Implementation complete. Awaiting independent audit.  
**Do not merge. Do not touch `production` or `main`. Do not tag.**

Pinning rule: do not embed this file's own commit SHA as "ending commit."

---

## What changed (Phase G.5)

Helion is restructured into **exactly two modes**, one job per screen. Lecture sprawl and the Phase G lever-card strip are gone. The audited ledger / E_cap partition / gap / Lackner text live behind **one** collapsed expander.

| Mode | Job | Controls |
|------|-----|----------|
| **1 — Run the pulse** | Lackner / 0D player | Faithful ⇄ Helion-favorable toggle; Fire / Play / Step; scrubber + stage chips. **No lever sliders.** |
| **2 — What would it take** | Gap dials | Exactly **5** sliders (equipartition mult., confinement mult., η_recover, η_circuit, E_cap). |

### Mode 1 graphs (exactly 3)
1. T_i and T_e vs pulse time (ghost overlay kept)
2. Cumulative fusion + recovered vs time, horizontal E_cap, end-of-pulse gap label
3. T_i/T_e ratio vs time (**integration output**, never a user input)

### Mode 1 KPIs (exactly 6, PWR card grammar, playhead values)
T_i, T_e, T_i/T_e, cumulative fusion, cumulative recovered, Q_eng (end-of-pulse). Peak T_i as readout. No n_e / Q_sci main cards.

### Mode 2 dials (exactly 5)
1. Equipartition multiplier (0.05–1.0, default 1.0) — single factor on classical [H-9] P_ei
2. Confinement multiplier (0.25–4.0, default 1.0) — H-factor; [H-11] losses × 1/H
3. η_recover (0–95%, default 80%) — **is** η_DEC; no second slider
4. η_circuit (0–97.5%, default 0; 95% demonstrated ceiling marked)
5. E_cap (1–10 MJ, default 5 MJ) — **accounting only** (denominator); trajectory cache not rebuilt

T_i/T_e slider **removed from the UI** everywhere. Spec-gate `ti_te_ratio_override` / `repartition_ti_te` entry points remain in physics for tests; UI does not call them.

Favorable (Mode 1) applies Mode 2's current dial settings. Faithful ignores them (multipliers forced to 1.0, η_circuit = 0).

### The record
Single expander: **"The record — full energy ledger & gap analysis"** — ledger, E_cap partition, gap table, full Lackner text. Values unchanged; presentation demoted. Separate lever-card section removed (Mode 2 replaces it).

---

## Physics identity (defaults — bit-identical to Phase G / E)

At multipliers **exactly 1.0** and Faithful lever defaults:

| Quantity | Phase G (`48e2d64`) | Phase G.5 Faithful |
|----------|---------------------|--------------------|
| Faithful Q_eng | **0.032081840204512276** | **0.032081840204512276** |
| Faithful Q_sci | **3.220661979949628e-05** | **3.220661979949628e-05** |
| E_cap sources % | **3.2080896535044348** | **3.2080896535044348** |
| E_cap sinks % | **96.79191034649557** | **96.79191034649557** |
| Faithful η_circuit | **0** | **0** |

Cumulative fusion / recovered at end-of-pulse equal ledger totals.

**Combined ceiling** is now the five-dial most-favorable point (eq floor × conf ceiling × η_recover=0.95 × η_circuit=0.95 × E_cap=1 MJ). Reported **exactly as computed**: **0.9331149315944139** (no softening). Different method than Phase G's T_i/T_e-hold combined (~0.9297); do not expect that number.

---

## Physics guardrails (the two multipliers)

- Each is **one** multiplicative factor on an **existing** term ([H-9] P_ei; [H-11] transport + density-loss).
- No new terms, no retuned constants, no tolerance changes.
- Bounds registered in `config.py` as project-chosen exploration bounds.
- Required values via the **same gap method** (solo root-find, everything else at Faithful).

---

## Suite result

```
1160 passed, 3 xfailed, 2 warnings in 322.11s
```

Count change vs Phase G tip (~1155+): G.5 gates rewrite `tests/test_phase_g_helion_pulse_lab.py` and adjust Phase E Helion UI tests for the two-mode layout / removed T_i/T_e slider. No physics-test edits beyond multiplier wiring defaults.

---

## Not verified

- Browser / pixel QA (AppTest is not pixel QA).
- Play auto-advance aesthetics.
- Other families' visual layout beyond "no exception / unchanged tests".
- Phase 9 / 1D / game mode (out of scope).
