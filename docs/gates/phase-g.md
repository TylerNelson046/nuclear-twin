# Gate: phase-g (Helion Pulse Lab)

**Base tip:** `ad731fd` (`production`)  
**Branch:** `phase-g-helion-pulse-lab`  
**Status:** Implementation complete. Awaiting independent audit.  
**Do not merge. Do not tag. Do not FF `main`. Do not start v1.0 / Phase 9 / 1D / game mode.**

Pinning rule: do not embed this file's own commit SHA as "ending commit."

---

## What changed

Helion page top is a hands-on **Pulse Lab** (Fire / Play / Pause / step / scrubber) over the existing single-pulse trajectory. Lecture copy and the Phase E ledger / gap record sit below. Physics integration, tolerances, and [H-15] accounting are unchanged.

| Surface | Behavior |
|---------|----------|
| Pulse player | Cached by full input tuple; scrubbing/stepping never re-integrates |
| Hero charts | T_i, T_e vs time + T_i/T_e ratio; stage bands; playhead marker |
| KPIs | Live at playhead; Q_sci / Q_eng marked end-of-pulse |
| Assumption toggle | Lackner (Faithful) ⇄ Helion-favorable; ghost overlay of previous T_i/T_e |
| Beyond Lackner | Distance-to-breakeven + solo/combined ceilings from existing gap method |
| Demoted record | One-pulse ledger, E_cap partition, sources/sinks, gap table (Phase E) |
| Lackner full text | Collapsed expander |

Additive physics surface only: `integrate_stage_energy_series` / `recovered_energy_series` in `physics/helion/gain.py` (same quadrature as `integrate_stage_energies`; finals match ledger).

---

## Physics identity (defaults — bit-identical to Phase E)

| Quantity | Before (Phase E / `ad731fd`) | After (Phase G lab Faithful) |
|----------|------------------------------|------------------------------|
| Faithful Q_eng | **0.032081840204512276** | **0.032081840204512276** |
| Faithful Q_sci | **3.220661979949628e-05** | **3.220661979949628e-05** |
| E_cap sources % | **3.2080896535044348** | **3.2080896535044348** |
| E_cap sinks % | **96.79191034649557** | **96.79191034649557** |
| Combined ceiling Q | **0.9297162072587098** | **0.9297162072587098** |
| Faithful η_circuit | **0** | **0** |

Cumulative fusion / recovered at end-of-pulse equal ledger totals; series non-decreasing.

---

## Suite result

```
1155 passed, 3 xfailed, 2 warnings in 290.96s
```

Count change vs Phase F tip baseline (~1151+): **+11** from `tests/test_phase_g_helion_pulse_lab.py` (Phase G gates). No physics-test edits.

---

## Not verified

- Browser / pixel QA (AppTest is not pixel QA — do not claim it).
- Play auto-advance timing aesthetics.
- Other families' visual layout beyond "no exception / unchanged tests".
- Phase 9 / 1D / game mode (out of scope).
