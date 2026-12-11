# Gate: repair-b (Phase B — Card contract and status semantics)

**Starting commit (Phase B):** `6bfafdc` (`repair-a`)  
**B gate attempt (audit Partial):** `d851d37`  
**B.6 starting tip:** `d851d37`  
**B.6 code tip (pre–B.6.5):** `5cead81`  
**B.6.5 base:** `5cead81` on `production`

**Brief:** `RRepair.md` Phase B + Appendix A Phase B + **Phase B.6 / B.6.5 audit residuals**  
**Status:** B.6.5 complete on `production` — awaiting independent re-audit. **Do not tag `repair-b`. Do not FF `main`.** Phase C prep is separate (`docs/gates/repair-c.md`).

**Pinning rule:** This gate file must **not** name its own commit SHA as “ending commit.” Record the **base** tip the work started from; the tip after push is `origin/production` at push time.

**LOC delta B.6 vs `d851d37`:** +430 / −108 (7 files code/tests) + gate doc (historical).  
**B.6.5 vs `5cead81`:** see git log `5cead81..HEAD` (tests + Compare denoms + CSS + inventory).

---

## Checklist

| Step | Intent | Status |
|------|--------|--------|
| B1–B5 | Card contract (first pass) | DONE — audit **Partial** at `d851d37` |
| B.6.1 | Failing rendered-HTML tests | DONE |
| B.6.2 | Performance cards: no safety badge | DONE |
| B.6.3 | Tokamak Gross/Net Electric informational | DONE |
| B.6.4 | Doppler / MTC / Rod Worth contract | DONE |
| B.6.5 | Complete every-card inventory + residuals | DONE (this file + `tests/test_repair_b65.py`) |
| B.6.6 | Reconcile TH DNBR status vs KPI | DONE |
| B.6.7 | Mixed-state banner operating-snapshot only | DONE |
| B.6.8 | 1271px badge/title/readout clipping | DONE (superseded layout fix in B.6.5.4) |
| B.6 gate | Suite + live @1271px + push; STOP | DONE — awaiting re-audit |

### B.6.5 residual checklist

| Step | Intent | Status |
|------|--------|--------|
| B.6.5.1 | Failing tests (inventory / k-print / Compare / CSS) | DONE — 3 failed / 1 passed on `5cead81` |
| B.6.5.2 | Inventory exactness + k threshold print | DONE |
| B.6.5.3 | Compare η denominators all families | DONE |
| B.6.5.4 | 1271px: no `overflow-wrap:anywhere` hyphenation | DONE |
| B.6.5.5 | Gate doc without HEAD self-reference loop | DONE |

### B.6.5 failing-before (exact, against `5cead81` + tests commit)

| Test | Failure |
|------|---------|
| `test_b65_compare_all_families_label_eta_denominator_or_na` | MSR/Tokamak/Helion `eta_denominator_label=""` |
| `test_b65_kpi_css_no_overflow_wrap_anywhere_on_titles` | `_KPI_CSS` contained `overflow-wrap: anywhere` (×3) |
| `test_b65_inventory_surfaces_exportable` | Theoretical Limits DNBR/k_eff lacked unit token `[-]` |
| `test_b65_keff_warn_trip_print_not_float_noise` | **passed** on base (`.3f` already); hardened with `round(v,3)` + pcm→k fixture |

---

## B4 / B.6 / B.6.5 — Every-card inventory (authoritative)

**Badge column meaning (corrected):**  
- **safety** → NORMAL/WARNING/TRIP/SUBCRITICAL/SHUTDOWN from thresholds  
- **performance** → `% of target` / `ABOVE TARGET · N%` / `TERMINATED` / `UNREACHABLE` — **never** a safety badge  
- **informational** → `% of ref` / `ABOVE NAMEPLATE · N%` / `INFO` / `N/A` / `TERMINATED` — **never** a safety badge  

Direction inclusivity for safety: `lower_is_safer` uses `≥` warn/trip; `higher_is_safer` uses `≤` warn/trip.

### Homepage (`ui/reactor_cards.REACTORS`)

| Key | Name | Power line (exact) | Source |
|-----|------|--------------------|--------|
| PWR | Generic PWR | `1060 MWe nameplate / 3400 MWth (twin operating MWe follows η — not a second nameplate)` | `P_RATED_ELEC`, `P_RATED_TH` |
| MSR | Molten Salt | `8.0 MWth · ~3.52 MWe at η=0.44 (hypothetical — not “4”)` | `P_RATED_MSR_TH`, η=0.44 project |
| Tokamak | Tokamak | `ITER 500 MW / SPARC 140 MW (D–T)` | machine refs |
| Helion | Helion FRC | `D–He³ pulsed fusion` | FaithfulHelionSpec family label |

### PWR Transient / snapshot

| Card | Unit | Kind | Direction | Warn | Trip / ref | Source | Badge |
|------|------|------|-----------|------|------------|--------|-------|
| k-effective | — | safety | lower_is_safer | **printed 1.002** (Decision 3 +200 pcm; exact k≈1.002004 rounded) | trip **1.005** (`K_EFF_TRIP`) | Eq I.1.1c / Decision 3 | safety |
| Net Reactivity | pcm | safety | lower_is_safer | +200 | +497.5 | Eq I.1.1c / project UI | safety |
| Electrical power | MWe | informational | — | — | nameplate 1060 | `P_RATED_ELEC` / 3400 MWth | **no safety** |
| DNBR | — | safety | higher_is_safer | SAFDL 1.30 | DNB 1.00 | W-3 approx / `DNBR_LIMIT` | safety |
| DNBR N/A | — | informational | — | SAFDL printed | DNB printed | validity / compute failure | **no safety** |
| Fuel centerline (approx) | °C | safety | lower_is_safer | 0.9× limit | centerline limit (1800 °C panel) | radial-profile APPROXIMATION | safety |
| Fuel average temp | °C | performance | — | — | melt ref 2840 °C | Eq I.1.4a avg node | **no safety** |
| Coolant average temp | °C | performance | — | — | T_sat ref | bulk average | **no safety** |
| Pressurizer pressure · passive | MPa | informational | — | — | rated 15.51 | display-only | **no safety** |
| Xenon worth | pcm | performance | — | — | project envelope | Eq I.1.5c | **no safety** |
| Doppler Feedback | pcm/°C | informational | — | — | none | Eq I.1.2 | **no safety** |
| MTC | pcm/°C | informational | — | — | none | Eq I.1.3 | **no safety** |
| Rod Worth | pcm/1% | informational | — | — | none | rod S-curve | **no safety** |

### MSR

| Card | Unit | Kind | Warn/trip or ref | Source | Badge |
|------|------|------|------------------|--------|-------|
| Thermal power | MW | performance | rated 8.0 (target %) | [M-8] | **no safety** |
| Net electric | MWe | informational | rated at η (indep. of power_frac) | [M-15] Decision 4 | **no safety** |
| Core heat rise | °C | performance | design target 60 | [M-8] illustrative | **no safety** |
| Delayed n in core | pcm | performance | min floor vs β_tot | [M-4] project | **no safety** |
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

### Helion — every metric individually (`HELION_KPI_DISPLAY_BY_KEY`)

Streamlit metric tiles — **no KPICard safety chrome**. Units from `_kpi_values_by_key`.

| Metric key | Display | Unit | Kind | Warn/trip | Source | Badge |
|------------|---------|------|------|-----------|--------|-------|
| Q_eng | Q eng | — | informational | none | [H-15] | none |
| Q_sci | Q sci | — | informational | none | [H-15] | none |
| T_i | Ion Temp | keV | informational | none | [H-6]/[H-7] | none |
| T_i / T_e | Ion vs Electron Temp Ratio | — | informational | none | [H-7]/[H-8] | none |
| T_e | Electron Temp | keV | informational | none | [H-8] | none |
| n_e | Electron Density | m⁻³ | informational | none | [H-1] | none |
| ⟨β⟩ | Plasma Beta | — | informational | none | [H-2] | none |
| x_s | Separatrix Ratio | — | informational | none | [H-3] | none |
| ρ_i | Ion Gyroradius | m | informational | none | [H-16] related | none |
| τ_E | Confinement Time | s | informational | none | [H-11] | none |
| P_fus | Fusion Power | W/m³ | informational | none | [H-13] | none |
| P_brem | Radiation Loss | W/m³ | informational | none | [H-10] | none |
| P_trans | Transport Loss | W/m³ | informational | none | [H-11] | none |
| P_ei | Ion–Electron Heat Transfer | W/m³ | informational | none | [H-9] | none |
| Neutron rate | Neutron Rate | s⁻¹ | informational | none | [H-14] | none |
| Neutrons / pulse | Neutrons per Pulse | — | informational | none | [H-14] | none |
| Tritium / pulse | Tritium per Pulse | — | informational | none | [H-14] | none |
| He3 production rate | He³ Production Rate | s⁻¹ | informational | none | [H-14] | none |
| E_fus (pulse) | Fusion Energy | J | informational | none | [H-14]/[H-15] | none |
| s* | Stability Margin | — | informational | none | [H-16] | none |
| Elongation | Elongation | — | informational | none | geometry / [H-3] | none |
| Lawson Φ | Lawson Triple Product | m⁻³·keV·s | informational | none | [H-17] | none |

### Compare (all families) — η denominators (B.6.5)

| Family | `eta_denominator_label` (exact) | η label | Notes |
|--------|----------------------------------|---------|-------|
| PWR | `rated 3400 MWth primary` | Rankine steam cycle (÷ rated 3400 MWth) | η = gross / rated |
| MSR | `operating 8.0 MWth primary (MSRE-rated × power_frac)` | high-temperature cycle (hypothetical) | η = net / operating primary |
| Tokamak | `operating thermal 515.2 MWth (fusion+aux heat)` | thermal cycle (hypothetical) | at ITER default discharge |
| Helion FRC | `N/A — η_direct proprietary (not modelled); Compare ratio uses pulse capacitor input 5.000 MW·avg, not a thermal primary` | pulse energy recovered (direct conversion) | explicit N/A + reason |

### Theoretical Limits — every row (exact live strings)

**PWR** (`_pwr_limit_groups`):

| Group | Label | Value | Source |
|-------|-------|-------|--------|
| Cycle & Efficiency | Carnot Efficiency | 44.5% | `eff_model.carnot_efficiency` |
| Thermal & Fuel | Fuel Centerline Limit | 1800 °C | `FUEL_CENTERLINE_TEMP_LIMIT_C` |
| Thermal & Fuel | Fuel Melt | 2840 °C | `FUEL_MELT_TEMP_C` |
| Thermal & Fuel | Doppler T_ref (cold) | 293 °C | `T_FUEL_REF` |
| Safety & CHF | DNBR Limit | 1.30 [-] | `DNBR_LIMIT` (SAFDL) |
| Safety & CHF | k_eff Trip Setpoint | 1.005 [-] | `K_EFF_TRIP` |
| Safety & CHF | Shutdown Margin Minimum | 1000 pcm | `SHUTDOWN_MARGIN_MIN_PCM` |
| Pressure & Protection | PORV setpoint | 2350 psia | `PORV_SETPOINT_PSIA` |
| Pressure & Protection | Reactor Trip Pressure | 2385 psia | `REACTOR_TRIP_SETPOINT_PSIA` |

**Helion** (`_helion_limit_groups`):

| Group | Label | Value | Source |
|-------|-------|-------|--------|
| Plasma & Compression | Design burn temperature | 100 keV | `HELION_T_BURN_KEV` |
| Plasma & Compression | Peak magnet field (β=1 limit) | 20 T | `HELION_B_MAX_T` |
| Plasma & Compression | Initial Z_eff (50/50 D–He³) | 1.67 [-] | `HELION_Z_EFF_0` |
| Reactivity & Fuel | D–He³ reactivity @ 100 keV | 1.72e-16 cm³/s | `sigma_v_dhe3(100)` |
| Reactivity & Fuel | Fuel mix | 50/50 D–He³ (fixed) | project / Faithful |
| Reactivity & Fuel | Model type | Point model | FaithfulHelionSpec 0D |
| Materials | First-wall DPA limit | 10 dpa | `DPA_COIL_LIMIT` |
| Materials | Instability / MHD modes | Not modeled | honesty label |

---

## Suite / live

**B.6 historical suite (at `5cead81` tip era):** 1,069 passed, 0 failed, 3 xfailed (see prior gate).  
**B.6.5 suite (with C1 still failing by design):** **1073 passed, 10 failed (all `test_repair_c1`), 3 xfailed, 8193 warnings**

**Live @ 1271×900 (B.6.5, CDP):**
- `window.innerWidth === 1271`
- KPI labels: `overflow-wrap: break-word`, `word-break: normal`, `hyphens: none` (no mid-word hyphenation)
- Grid at 1271px: **3 columns** (4–6 collapse ≤1360px); title/badge overlaps = 0; cards clipped past viewport = 0
- k-eff face: `warn 1.002 · trip 1.005`
- Fuel centerline title shortened to `Fuel centerline (approx)`

---

## Unresolved after B.6.5 (do not start without approval)

- Phase C production (C2–C5) — approved-diff only until Tyler approves `docs/gates/repair-c.md`
- Phase D–F / remaining Appendix A
- Phase 8/9 out of scope
- **No `repair-b` tag until independent re-audit clean pass**
- **No `main` fast-forward**
