# Gate: repair-b (Phase B — Card contract and status semantics)

**Starting commit (Phase B):** `6bfafdc` (`repair-a`)  
**B gate attempt (audit Partial):** `d851d37`  
**B.6 starting tip:** `d851d37`  
**Ending commit (B.6):** `dad8ede93bbc4b9e9b07e80aa3628fa99e04f48b` (production tip; includes this pin)

**Brief:** `RRepair.md` Phase B + Appendix A Phase B + **Phase B.6 audit residuals**  
**Status:** B.6 complete — awaiting independent re-audit. **Do not tag `repair-b`. Do not FF `main`. Do not start Phase C.**

**LOC delta B.6 vs `d851d37`:** +430 / −108 (7 files code/tests) + gate doc.

---

## Checklist

| Step | Intent | Status |
|------|--------|--------|
| B1–B5 | Card contract (first pass) | DONE — audit **Partial** at `d851d37` |
| B.6.1 | Failing rendered-HTML tests | DONE |
| B.6.2 | Performance cards: no safety badge | DONE |
| B.6.3 | Tokamak Gross/Net Electric informational | DONE |
| B.6.4 | Doppler / MTC / Rod Worth contract | DONE |
| B.6.5 | Complete every-card inventory | DONE (this file) |
| B.6.6 | Reconcile TH DNBR status vs KPI | DONE |
| B.6.7 | Mixed-state banner operating-snapshot only | DONE |
| B.6.8 | 1271px badge/title/readout clipping | DONE |
| B.6 gate | Suite + live @1271px + push; STOP | DONE — awaiting re-audit |

---

## B.6 failing-before (exact, against `d851d37`)

| Test | Failure |
|------|---------|
| `test_b61_performance_card_html_has_no_safety_badge_even_at_200pct` | MSR Thermal @200% rendered `● NORMAL` |
| `test_b62_tokamak_gross_net_electric_are_informational_not_trip` | Gross/Net were `PERFORMANCE`; terminated used TRIP |
| `test_b63_pwr_doppler_mtc_rod_worth_contract_html` | Missing `pwr_coefficient_kpi_cards`; live cards printed `limit 0.00` |
| `test_b65_thermal_hydraulics_dnbr_status_matches_kpi_bands` | TH warn@1.50 / LIMIT@1.30 ≠ KPI warn@1.30 / trip@1.0 |
| `test_b66_mixed_state_banner_gated_to_operating_snapshot_only` | No `is_scenario_end_state` gate |
| `test_b67_above_ref_badge_keeps_percent_and_1271_css` | Missing wrap CSS; above-ref lacked percent |
| `test_b68_dnbr_na_is_informational_not_fake_warning` | Missing `make_dnbr_na_card` |

---

## B4 / B.6 — Every-card inventory (authoritative)

**Badge column meaning (corrected):**  
- **safety** → NORMAL/WARNING/TRIP/SUBCRITICAL/SHUTDOWN from thresholds  
- **performance** → `% of target` / `ABOVE TARGET · N%` / `TERMINATED` / `UNREACHABLE` — **never** a safety badge  
- **informational** → `% of ref` / `ABOVE NAMEPLATE · N%` / `INFO` / `N/A` / `TERMINATED` — **never** a safety badge  

Direction inclusivity for safety: `lower_is_safer` uses `≥` warn/trip; `higher_is_safer` uses `≤` warn/trip.

### PWR Transient / snapshot

| Card | Unit | Kind | Direction | Warn | Trip / ref | Inclusivity | Source | Badge |
|------|------|------|-----------|------|------------|-------------|--------|-------|
| k-effective | — | safety | lower_is_safer | ~1.002 | `K_EFF_TRIP` (~1.005) | Decision 3 via ρ | Eq I.1.1c | safety |
| Net Reactivity | pcm | safety | lower_is_safer | +200 | +497.5 | Decision 3 bands | Eq I.1.1c / project UI | safety |
| Electrical power | MWe | informational | — | — | nameplate 1060 | % / ABOVE NAMEPLATE · N% | `P_RATED_ELEC` / 3400 MWth story | **no safety** |
| DNBR | — | safety | higher_is_safer | SAFDL 1.30 | DNB 1.00 | ≤ inclusive | W-3 approx / `DNBR_LIMIT` | safety (both printed) |
| DNBR N/A | — | informational | — | SAFDL printed | DNB printed | N/A face | validity / compute failure | **no safety** |
| Fuel centerline · APPROXIMATION | °C | safety | lower_is_safer | 0.9× limit | centerline limit | ≥ | config centerline | safety |
| Fuel average temp | °C | performance | — | — | melt ref | % of target | Eq I.1.4a avg node | **no safety** |
| Coolant average temp | °C | performance | — | — | T_sat ref | % of target | bulk average (not hot-channel) | **no safety** |
| Pressurizer pressure · passive | MPa | informational | — | — | rated 15.51 | % of ref | display-only; PORV not modelled | **no safety** |
| Xenon worth | pcm | performance | — | — | project envelope | % of target | Eq I.1.5c / project band | **no safety** |
| Doppler Feedback | pcm/°C | informational | — | — | none (no limit 0.00) | INFO | Eq I.1.2 | **no safety** |
| MTC | pcm/°C | informational | — | — | none | INFO | Eq I.1.3 | **no safety** |
| Rod Worth | pcm/1% | informational | — | — | none | INFO | rod S-curve differential | **no safety** |

### MSR

| Card | Unit | Kind | Warn/trip or ref | Source | Badge |
|------|------|------|------------------|--------|-------|
| Thermal power | MW | performance | rated 8.0 (target %) | [M-8]; 110/120% illustrative only | **no safety** |
| Net electric | MWe | informational | rated at η (indep. of power_frac) | [M-15] Decision 4 | **no safety** |
| Core heat rise | °C | performance | design target 60 | [M-8] illustrative | **no safety** |
| Delayed neutrons in core | pcm | performance | min floor vs β_tot | [M-4] project | **no safety** |
| Loop loss | pcm | performance | design target 400 | [M-4] project | **no safety** |
| Xenon worth | pcm | performance | project envelope −3000 | [M-9] project | **no safety** |

### Tokamak

| Card | Unit | Kind | Warn | Trip / ref | Direction | Source | Badge |
|------|------|------|------|------------|-----------|--------|-------|
| Density limit f_G | — | safety | 0.85 | ceiling 1.0 | lower_is_safer | Greenwald [T-3] | safety |
| Pressure limit f_β | — | safety | 0.8 | ceiling 1.0 | lower_is_safer | Troyon | safety |
| Safety factor q95 | — | safety | 2.5 | `Q95_MIN_TOK` | higher_is_safer | [T-5] | safety |
| Fusion gain Q | — | performance | — | breakeven 1 | — | [T-12] | **no safety** |
| Fusion power | MW | performance | — | design target | — | machine P_fus_ref | **no safety** |
| Plasma temperature | keV | performance | — | design target | — | 0D | **no safety** |
| Confinement time | s | performance | — | design target | — | τ_E ref | **no safety** |
| Triple product | ×10²¹ keV·s·m⁻³ | performance | — | ignition ~3 | — | [T-14] | **no safety** |
| Ignition margin | — | performance | — | breakeven 1 | — | f_ign | **no safety** |
| Gross electric | MWe | informational | — | ref | — | Decision 4 | **no safety** |
| Net electric | MWe | informational | — | ref | — | Decision 4; terminated → N/A | **no safety** |

### Helion (per-metric — Streamlit metric tiles, not KPICard safety chrome)

| Metric key | Display | Unit | Kind | Warn/trip | Source | Badge |
|------------|---------|------|------|-----------|--------|-------|
| Q_eng | Q_eng | — | informational | none | [H-15] | none |
| Q_sci | Q_sci | — | informational | none | [H-15] | none |
| T_i | Ion Temp | keV | informational | none | [H-6]/[H-7] | none |
| T_i / T_e | Ti/Te | — | informational | none | energy ODEs | none |
| T_e | Electron Temp | keV | informational | none | [H-8] | none |
| n_e | Electron Density | m⁻³ | informational | none | [H-1] | none |
| ⟨β⟩ | Plasma Beta | — | informational | none | [H-2] | none |
| x_s | Separatrix Ratio | — | informational | none | [H-3] | none |
| ρ_i | Ion Gyroradius | m | informational | none | [H-16] related | none |
| τ_E | Confinement Time | s | informational | none | [H-11] | none |
| P_fus | Fusion Power | W/m³ | informational | none | [H-13] density | none |
| P_brem | Radiation Loss | W/m³ | informational | none | [H-10] | none |
| P_trans | Transport Loss | W/m³ | informational | none | [H-11] | none |
| P_ei | Ion–Electron Heat Transfer | W/m³ | informational | none | [H-9] | none |
| Neutron rate / Neutrons/pulse / Tritium/pulse / He³ rate / E_fus | accounting | mixed | informational | none | [H-14] | none |
| s* / Elongation / Lawson Φ | stability / Lawson | mixed | informational | none | [H-16]/[H-17] | none |

### Compare (all families) — denominators

| Family | Primary denominator | η label / disclosure |
|--------|---------------------|----------------------|
| PWR | **rated 3400 MWth** (`P_RATED_TH`) | `eta_denominator_label="rated 3400 MWth primary"`; η = gross/rated |
| MSR | operating/rated MSRE thermal (profile `P_primary_MW`) | high-temperature cycle (hypothetical) |
| Tokamak | thermal from plant output | thermal cycle (hypothetical) |
| Helion | pulse input energy | direct conversion (η_circuit user / Faithful 0) |

### Theoretical Limits panels

| Surface | Units | Kind | Notes |
|---------|-------|------|-------|
| PWR limits | °C, —, pcm, psia | informational | Fuel limits use °C; DNBR/k_eff/SDM/PORV listed; not live badges |
| Helion limits | keV, T, cm³/s, dpa | informational | Design refs only |

---

## Suite / live (B.6 gate)

**Suite at final HEAD:** **1,069 passed, 0 failed, 3 xfailed, 8,193 warnings**

**Live @ 1271×900 (browser CDP):**
- `window.innerWidth === 1271`
- Electrical badge: `ABOVE NAMEPLATE · 105%` (percent kept)
- DNBR face: `SAFDL 1.30 (warn) · DNB trip 1.00`
- k-eff / Net ρ faces print warn · trip
- Fuel average: `26% of target` (no NORMAL)
- Doppler / MTC / Rod Worth: `INFO` (no limit 0.00, no safety badge)
- Pressurizer: `100% of ref`

---

## Unresolved after B.6 (do not start)

- Phase C: DNBR/zero-flow validity domains, efficiency correction approved-diff, deeper mixed-state physics
- Phase D–F / remaining Appendix A
- Phase 8/9 out of scope
- **No `repair-b` tag until independent re-audit clean pass**
- **No `main` fast-forward**
