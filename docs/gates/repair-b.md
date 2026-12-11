# Gate: repair-b (Phase B — Card contract and status semantics)

**Starting commit:** `6bfafdc1bccf735b9cada83c8dd0eefa5754d867` (`repair-a` / `production`)  
**Brief:** `RRepair.md` Phase B + Appendix A Phase B mixed-state labeling  
**Status:** GATE READY — awaiting Tyler. **Do not tag `repair-b`. Do not fast-forward `main`.**

---

## Checklist

| Step | Intent | Status |
|------|--------|--------|
| B1 | Failing tests first | DONE |
| B2 | Card kinds safety/performance/informational | DONE |
| B3 | Decisions 3–4 reactivity + electrical | DONE |
| B4 | Threshold audit inventory | DONE (this file) |
| B5 | Bases/formatting + Appendix A mixed-state labels | DONE |
| B gate | Full suite + live checks; STOP | DONE — awaiting Tyler |

---

## B1 — Failing-before (exact, against `6bfafdc`)

Suite command: `python -m pytest tests/test_repair_b.py -q --tb=line`

| Test | Failure on Phase A (`6bfafdc`) |
|------|--------------------------------|
| `test_b1_msr_default_net_electric_must_not_trip_at_nameplate` | `AssertionError: MSR Net electric 3.52 MWe tripped against limit=3.52` (`StatusLevel.TRIP`) |
| `test_b1_pwr_electrical_nameplate_must_not_use_safety_trip` | Missing `CardKind` / `make_electrical_power_card` |
| `test_b1_deep_negative_reactivity_is_not_normal` | Missing Decision 3 API; `_criticality_status_from_rho(-23537)` → `NORMAL` |
| `test_b1_hidden_status_threshold_must_match_printed_or_be_explained` | DNBR printed `SAFDL 1.30` while status trip stayed hidden at `1.0` |
| `test_b1_boundary_equality_f_g_dnbr_q95_triple_ignition` | Triple/ignition used hidden floors → `WARNING` below target |
| `test_b1_compare_pwr_eta_labels_rated_vs_operating_denominator` | η ÷ rated 3400 without “rated” label |
| `test_b3_reactivity_boundaries_no_override` | No SUBCRITICAL/SHUTDOWN bands |
| `test_b3_electrical_power_frac_and_eta_extremes` | MSR rated scaled with `power_frac` |
| `test_b5_appendix_a_mixed_commanded_operating_labelled` | Missing `mixed_state_banner_text` |

**Premise check:** all listed premises **reproduced** on Phase A code before fixes.

---

## Passing-after (same tests)

All `tests/test_repair_b.py` tests pass on HEAD after B2–B5.

Key boundaries (Decision 3, no `status_override`):

| ρ [pcm] | Status |
|---------|--------|
| > +497.5 | TRIP |
| +200 < ρ ≤ +497.5 | WARNING |
| −200 ≤ ρ ≤ +200 | NORMAL |
| −1000 < ρ < −200 | SUBCRITICAL |
| ≤ −1000 | SHUTDOWN |

Electrical (Decision 4): informational — `% of ref` / `ABOVE NAMEPLATE`; never NORMAL/TRIP badge.

---

## B4 — Threshold inventory (every visible card family)

Legend: **kind** = safety / performance / informational; **badge** = whether a safety status badge remains.

### PWR Transient / snapshot

| Card | Unit | Kind | Source / band | Warn / trip (or ref) | Badge |
|------|------|------|---------------|----------------------|-------|
| k-effective | — | safety | Decision 3 via ρ=(k−1)/k; trip `K_EFF_TRIP` | bands as Decision 3 | yes |
| Net Reactivity | pcm | safety | Decision 3 project UI bands | +200 / +497.5; subcrit/shutdown floors | yes |
| Electrical power | MWe | informational | nameplate `P_RATED_ELEC` (1060 MWe); rated 3400 MWth story | % of nameplate | **no** |
| DNBR | — | safety | SAFDL `DNBR_LIMIT` 1.30 warn; DNB trip 1.0 (both printed) | ≤1.30 warn; ≤1.0 trip | yes |
| Fuel centerline · APPROXIMATION | °C | safety | centerline limit config | 0.9× / limit | yes |
| Fuel average temp | °C | performance | melt is **reference only** (not peak) | melt ref printed | no safety trip from melt-as-peak |
| Coolant average temp | °C | performance | T_sat is **ref**; saturation belongs on outlet/hot channel | T_sat ref | no plant-sat trip on average |
| Pressurizer pressure · passive | MPa | informational | rated 15.51 MPa; PORV/trip **not modelled** | % of rated | **no** |
| Xenon worth | pcm | performance | project envelope `XENON_PEAK_POISON_PCM` | illustrative envelope | no invent trip |

### MSR

| Card | Unit | Kind | Source / band | Notes | Badge |
|------|------|------|---------------|-------|-------|
| Thermal power | MW | performance | illustrative 110/120% of rated | not plant trip | no |
| Net electric | MWe | informational | rated at η **independent of power_frac** (~3.52 @ 0.44) | Decision 4 | **no** |
| Core heat rise | °C | performance | illustrative 45/60 °C band | not plant trip | no |
| Delayed neutrons in core | pcm | performance | illustrative floor vs β_tot | project band | no |
| Loop loss | pcm | performance | illustrative 300/400 pcm | project band | no |
| Xenon worth | pcm | performance | illustrative −2000/−3000 | project band | no |

### Tokamak

| Card | Unit | Kind | Source / band | Notes | Badge |
|------|------|------|---------------|-------|-------|
| Density limit f_G | — | safety | Greenwald ceiling 1.0; warn 0.85 inclusive | disruption | yes |
| Pressure limit f_β | — | safety | Troyon ceiling 1.0; warn 0.8 | disruption | yes |
| Safety factor q95 | — | safety | `Q95_MIN_TOK` inclusive floor; warn 2.5 | disruption | yes |
| Fusion gain Q | — | performance | breakeven ref | not safety floor | disruption collapse may TRIP |
| Fusion power | MW | performance | design target | | collapse may TRIP |
| Plasma temperature | keV | performance | design target | | no |
| Confinement time | s | performance | design target | | no |
| Triple product | ×10²¹ keV·s·m⁻³ | performance | ignition ~3 | below target ≠ WARNING | collapse may TRIP |
| Ignition margin | — | performance | breakeven 1 | below target ≠ WARNING | no |
| Gross / Net electric | MWe | performance | ref / breakeven | | collapse may TRIP |

### Helion

| Surface | Unit | Kind | Notes |
|---------|------|------|-------|
| Pulse KPIs (P_fus, …) | W/m³ etc. | informational / performance | `[H-13]` fusion power density labelled W/m³; no invented safety trips in Phase B |
| Theoretical Limits panel | mixed | informational | °C units corrected; design refs only |

### Homepage / Compare / Limits

| Surface | Notes |
|---------|-------|
| Homepage reactor cards | PWR nameplate/3400 story; MSR **8.0 MWth · ~3.52 MWe at η=0.44** (not “4”) |
| Compare conversion η | PWR labelled **÷ rated 3400 MWth** via `eta_denominator_label` |
| Theoretical Limits (PWR) | °C units on fuel limits; DNBR/k_eff/SDM/PORV rows retain units |

---

## B5 — Bases, formatting, Appendix A

- PWR power story: rated 3400 MWth, operating MWth, η, outlet correction, computed MWe, 1060 MWe nameplate (electrical card footer).
- Compare rated vs operating denominators labelled.
- MSR 3.52 (not “4”); k_eff five-decimal display; signed-zero collapsed; dimensionless units on tokamak margins; triple-product unit string; Theoretical Limits °C; Helion P_fus density label; removed “not a gauge half” debris.
- Appendix A mixed-state: `mixed_state_banner_text` + visible `st.warning` on PWR snapshot when commanded/operating/ρ/rods/boron-cap disagree. Full validity domains remain Phase C.

---

## Live checks (Phase B)

| Check | Result |
|-------|--------|
| PWR default KPIs | k/ρ NORMAL near critical; electrical informational (% of nameplate); no nameplate TRIP |
| PWR deep negative ρ | SHUTDOWN badge (not NORMAL) |
| MSR default Net electric ~3.52 | informational; not TRIP; rated fixed vs power_frac |
| Tokamak f_G=0.85 | WARNING; triple/ignition below target not WARNING |
| Compare PWR η cell | contains “rated” / 3400 denominator label |
| Mixed-state banner | API + snapshot warning path for P50/rods/boron-cap cases |

Browser live QA: exercise defaults on PWR/MSR/Tokamak/Helion + Compare after suite green (record below at gate).

---

## Suite count (gate)

**1,061 passed, 0 failed, 3 xfailed, 8,193 warnings** (full suite after B4/B5 at `c748ff9`; subsequent gate commits are evidence/badge-epsilon only — `tests/test_repair_b.py` + R3 cards green).

**Ending commit:** `5de00be` (this file; production branch tip)

Live browser (localhost:8503): homepage MSR `8.0 MWth · ~3.52 MWe`; PWR electrical `ABOVE NAMEPLATE` at 1,114 MWe / nameplate 1060 (informational); DNBR prints `SAFDL 1.30 (warn) · DNB trip 1.00`; MSR Net electric `3.520` with `100% of ref` (not TRIP).

---

## Decisions Cursor made (brief-specified)

- Extended `StatusLevel` with SUBCRITICAL / SHUTDOWN (Decision 3).
- `CardKind` + informational badge = `% of ref` / `ABOVE NAMEPLATE` (Decision 4).
- DNBR keeps dual thresholds but **prints both** (SAFDL warn · DNB trip).
- Tokamak electric stays performance (disruption collapse can still TRIP); PWR/MSR electric are informational.
- Pressurizer made informational (PORV/trip setpoints not modelled in the twin).

---

## Unresolved (Phase C–F / Appendix A) — do not start

- Phase C: DNBR/zero-flow validity, efficiency correction approved-diff, deeper mixed-state validity domains.
- Phase D: scenario truth/provenance; Sm provenance.
- Phase E: MSR Δβ / Helion residual / chart residuals.
- Phase F: dead surfaces, coverage, D5–D8, session reset, xfails.
- Phase 8/9 out of scope.

**No `repair-b` tag. No `main` fast-forward after Phase B until Tyler approves.**
