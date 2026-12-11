# Gate: repair-b (Phase B — Card contract and status semantics)

**Starting commit:** `6bfafdc1bccf735b9cada83c8dd0eefa5754d867` (`repair-a` / `production`)  
**Brief:** `RRepair.md` Phase B + Appendix A Phase B mixed-state labeling  
**Status:** IN PROGRESS — B1 failing tests recorded against Phase A code.

---

## Checklist

| Step | Intent | Status |
|------|--------|--------|
| B1 | Failing tests first | IN PROGRESS |
| B2 | Card kinds safety/performance/informational | PENDING |
| B3 | Decisions 3–4 reactivity + electrical | PENDING |
| B4 | Threshold audit inventory | PENDING |
| B5 | Bases/formatting + Appendix A mixed-state labels | PENDING |
| B gate | Full suite + live checks; STOP | PENDING |

---

## B1 — Failing-before (exact, against `6bfafdc`)

Suite command: `python -m pytest tests/test_repair_b.py -q --tb=line`

| Test | Failure on Phase A (`6bfafdc`) |
|------|--------------------------------|
| `test_b1_msr_default_net_electric_must_not_trip_at_nameplate` | `AssertionError: MSR Net electric 3.52 MWe tripped against limit=3.52` (`StatusLevel.TRIP`) |
| `test_b1_pwr_electrical_nameplate_must_not_use_safety_trip` | `ImportError: cannot import name 'CardKind' / 'make_electrical_power_card'` |
| `test_b1_deep_negative_reactivity_is_not_normal` | `ImportError: cannot import name 'reactivity_status_from_rho_pcm'`; Phase A `_criticality_status_from_rho(-23537)` returns `NORMAL` |
| `test_b1_hidden_status_threshold_must_match_printed_or_be_explained` | `AssertionError: hidden status trip 1.0 missing from printed readout: 'SAFDL <strong>1.30</strong>'` |
| `test_b1_boundary_equality_f_g_dnbr_q95_triple_ignition` | `ImportError: cannot import name 'CardKind'`; Triple product / Ignition margin sit below target as `WARNING` via hidden floors |
| `test_b1_compare_pwr_eta_labels_rated_vs_operating_denominator` | `AssertionError: Compare PWR η divides by rated 3400 MWth but does not label the rated denominator` |
| `test_b3_reactivity_boundaries_no_override` | Missing `reactivity_status_from_rho_pcm` / `StatusLevel.SUBCRITICAL` / `SHUTDOWN`; deep-neg card stays `NORMAL` |
| `test_b3_electrical_power_frac_and_eta_extremes` | Missing informational electrical builder; MSR `limit_display` scales with `power_frac` |
| `test_b5_appendix_a_mixed_commanded_operating_labelled` | `ImportError: cannot import name 'mixed_state_banner_text'` |

**Premise check:** MSR Net Electric TRIP at value==limit with `higher_is_safer` **reproduced**. PWR electrical at nameplate TRIP / 1688.5 NORMAL **reproduced**. Deep −ρ NORMAL **reproduced**. Hidden DNBR trip 1.0 vs printed SAFDL 1.30 **reproduced**. Compare η unlabelled rated denominator **reproduced**.

---

## Appendix A (Phase B assignment)

- **PWR commanded-versus-operating mixed state** — label invalid/mixed with reason when cards/temps/ρ/operating power disagree (P50 +1224 pcm, rods@50% with full-power temps at operating 0, boron-zero critical-search cap). Cleared in B5 with failing-before/passing-after test `test_b5_appendix_a_mixed_commanded_operating_labelled`. Remaining validity-domain work stays Phase C.

---

## Unresolved after Phase B (do not start)

Phase C–F per `RRepair.md` / Appendix A. No `repair-b` tag until Tyler approves. No `main` fast-forward after Phase B.
