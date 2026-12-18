# Gate: phase-g.5 (Helion two-mode rebuild)

**Base tip:** Phase G audit PASSED at `48e2d64` on `phase-g-helion-pulse-lab`  
**Branch:** `phase-g-helion-pulse-lab` (PR #4 — do not merge)  
**Status:** Narrow correction after G.5. Awaiting independent re-audit.  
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

**T_i/T_e input:** The UI exposes no T_i/T_e slider or other T_i/T_e control in either mode. `build_exhibit_bundle` still passes a **fixed floor** override internally (`lever_overrides={"ti_te_ratio": TI_TE_RATIO_FLOOR}` via the narrative's constant `ti_te=TI_TE_RATIO_FLOOR`) so the leftover exhibit-bundle exploration trajectory stays at the classical floor; that path is not a user input. Spec-gate `ti_te_ratio_override` / `repartition_ti_te` entry points remain in physics for tests; the live Helion UI does not call them.

Favorable (Mode 1) applies Mode 2's current dial settings. Faithful ignores them (multipliers forced to 1.0, η_circuit = 0).

### The record
Single expander: **"The record — full energy ledger & gap analysis"** — ledger, E_cap partition, gap table, full Lackner text. Values unchanged; presentation demoted. Separate lever-card section removed (Mode 2 replaces it).

### Required-value display
Mode 2 slider captions (and the record gap table) print **"beyond this dial's range"** when the computed required value falls outside that dial. The raw extrapolated number is not shown (confinement required ≈ 2.86×10^6 is the load-bearing case).

### `power_snapshot` and multiplier runs
**No displayed Pulse Lab trace uses `power_snapshot` P_trans / P_ei.** Mode 1 charts read `result.traces.T_i`, `T_e`, `T_ratio`, and `E_fus_cum` only (`ui/helion_pulse_lab.py` `_build_lab_run` / `_hero_figure` / `_energy_figure` / `_ratio_figure`). Record Transport Loss / Ion–Electron Heat Transfer cards come from `extract_burn_peak_diagnostics` → `power_snapshot` on **`bundle.faithful`** only (`ui/helion_sections.py` `render_helion_narrative` → `render_helion_pulse_kpis(bundle.faithful.diag)`). Faithful pins both multipliers at 1.0, so those displayed cards are classical ×1 by construction. `pulse_power_traces` still fills `traces.P_ei` via unscaled `power_snapshot`; the Helion UI does not plot that series.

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

**Combined ceiling** (five-dial most-favorable): **0.9331149315944139**. Pinned in tests at ±5e-4.  
**η_circuit solo ceiling:** **0.923698762707082**. **E_cap solo ceiling (1 MJ floor):** **0.16040920102256137**.

---

## Physics guardrails (the two multipliers)

- Each is **one** multiplicative factor on an **existing** term ([H-9] P_ei; [H-11] transport + density-loss).
- No new terms, no retuned constants, no tolerance changes.
- Bounds registered in `config.py` as project-chosen exploration bounds.
- Required values via the **same gap method** (solo root-find, everything else at Faithful).

---

## Suite result

```
1161 passed, 3 xfailed, 2 warnings in 329.48s
```

**Test edits (exact):**
- Combined-ceiling pin **moved** from Phase G/E `0.9297` (T_i/T_e-hold method) to G.5 five-dial **`0.9331149315944139`** (±5e-4), plus η_circuit and E_cap solo ceiling pins.
- Phase E honesty-copy guards restored on the two-mode record/Mode 2 copy (`insufficient` / `does not close`).
- Near-vacuous OR-asserts in `test_repair_e_audit2.py` and `tests/test_phase_g_helion_pulse_lab.py` replaced with single conditions.
- Mode 1 "exactly 6 KPIs" now counts `kl-label` KPI cards, not substring presence.
- Rendered test added: confinement required displays as out-of-range text.

No physics ODE / constant / tolerance edits in this correction.

---

## Not verified

- Browser / pixel QA (AppTest is not pixel QA).
- Play auto-advance aesthetics.
- Other families' visual layout beyond "no exception / unchanged tests".
- Phase 9 / 1D / game mode (out of scope).
