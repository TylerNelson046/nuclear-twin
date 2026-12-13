# Gate: repair-d (Phase D — Scenario truth, reactivity ledger, decay heat & provenance)

**Base tip:** `f856d01` (`production`) + C.6 fixes (`b06f391`)  
**Brief:** `RRepair.md` Phase D + Appendix A  
**Status:** D.1–D.8 **implemented** on cloud branch. Awaiting independent audit.  
**Do not tag. Do not FF `main`.**

Pinning rule: do not embed this file's own commit SHA as "ending commit."

---

## Checklist

| Item | Requirement | Status |
|------|-------------|--------|
| D.1 | Disclose each scenario's fixed HFP preset (`rod_worth_pcm`/`flow_pct` keys), exact `t=0` ICs, chosen duration; sliders unchanged; scenario electrical N/A (`turbine/load state not modelled`) | DONE |
| D.2 | Unify excess reactivity around ODE HFP BOC calibration (`+16,496.94 pcm`, `B_BOC = 1200 ppm`); flag all before/after net physics changes | DONE |
| D.3 | PWR reactivity ledger includes `Void` bar (`−235.77 pcm` LOFA, `−8,997.05 pcm` SBO) and sums to Net (`gap = 0.0000 pcm`) | DONE |
| D.4 | Scenario KPIs, MTC, rod worth, axial shape use scenario end-state only (actual end flow, floored fission + decay heat, scenario rods/boron) | DONE |
| D.5 | Consistent fission-power floor (`np.maximum(n, 0.0)`); SBO Radau undershoot (`−3.892e−15`) floored cleanly; scenario durations labelled `(chosen duration)` | DONE |
| D.6 | Decay heat: reversed slow/fast labels fixed; `DECAY_HEAT_T_MIN_S` & `DECAY_HEAT_T_OP_DEFAULT_S` from `config.py`; unused `DECAY_HEAT_UNCERTAINTY_FACTOR` and false `+20%` claim removed; early-time `t_min = 1 s` (~8.36%) step and `t_op = 1 yr` documented; stale SBO text updated | DONE |
| D.7 | Unsupported `ANS-5.1-2014`, xenon `"2500–5000+"`, and `"IAEA poison equilibrium handbook"` claims removed; duplicate Sm `-700.0` literal derived; `SPEC.md` Sm shutdown peak reconciled to live model (`−937.19 pcm` asymptote) | DONE |
| D.8 | Model-running Bateman ODE xenon test (`−4,754.40 pcm` at `8.50 h`); MSR reactivity figure plotted `fig.data` traces reconcile with `Criticality bias` over all `t` (`0` and `+100 pcm`) | DONE |

---

## D.2 Excess Reactivity Unification — Code-Proven Physics Change

### Root cause proven from code
Before Phase D.2, two incompatible excess-reactivity calibrations coexisted:
- `config.py` set `RHO_EXCESS_BOC_PCM = +15,200 pcm` (sum of `Xe 2500 + Sm 700 + Boron 12000`), omitting HFP Doppler (`−919.52 pcm`) and HFP moderator (`−377.42 pcm`) = **`−1,296.94 pcm`**.
- `solvers/short_scale.py` (`_RHO_EXCESS_DK_K`) calibrated exact HFP BOC criticality (`100% power`, `100% flow`, `B_BOC = 1200 ppm`, `rods = 0%`, equilibrium Xe/Sm) at **`+16,496.937802 pcm`**, which all 5 scenarios used via `force_critical=True`.
- `build_steady_state(..., force_critical=False)` injected an artificial `rho_bias = −1,296.94 pcm` solely for legacy algebraic snapshots, forcing default boron to `1067 ppm` instead of `B_BOC = 1200 ppm`.

### Unification
- `config.py`: `RHO_EXCESS_BOC_PCM` computed analytically from the exact HFP BOC balance = **`16,496.937802 pcm`** (`0.000000 pcm` difference vs `solvers/short_scale.RHO_EXCESS_HFP_BOC_PCM`).
- `config.py`: `PWR_DEFAULT_BORON_PPM = int(round(B_BOC))` = **`1200 ppm`**; `SCENARIO_PHYSICS_VERSION = "repair-d.1"`.
- `solvers/short_scale.py`: `build_steady_state(..., force_critical=False)` sets `rho_bias = 0.0`.
- `tests/baseline_transient.json`: regenerated with `rho_bias = 0.0`.

### Exact Before / After Net Reactivity Table (generated from code)

| State | Before D.2 (`+15,200 pcm`, default `B=1067`) | After D.2 (`+16,496.94 pcm`, default `B=1200`) | Δρ [pcm] | Notes |
|-------|----------------------------------------------|------------------------------------------------|----------|-------|
| Default HFP (`P100/F100/R0`, default B) | `−8.01 pcm` (`k = 0.999920`) at `B=1067` | **`0.00 pcm` (`k = 1.000000`)** at `B=1200` | `+8.01` | Exact BOC HFP criticality; KPIs from code: DNBR `1.662` (was `1.670`), centerline `825.7 °C` (was `823.6 °C`), MWe `1122.0` at η=0.33 (was `1117.6`); η=0.50 → `1700.0` MWe |
| HFP `B=1200, Rods=0%` | `−1,296.94 pcm` (`bias +15,200`) | **`0.00 pcm`** (`bias +16,496.94`) | `+1,296.94` | Matches all 5 scenario `t=0` ICs exactly |
| HFP `B=1067, Rods=0%` | `−8.01 pcm` | **`+1,288.93 pcm`** | `+1,296.94` | Prompt-supercritical (`≥ 650.2 pcm`) |
| HFP `B=1000, Rods=0%` | `+641.30 pcm` | **`+1,938.24 pcm`** | `+1,296.94` | Prompt-supercritical |
| HFP `B=1150, Rods=0%` | `−812.38 pcm` | **`+484.56 pcm`** | `+1,296.94` | Delayed-supercritical (`+200 < ρ < 650.2 pcm`; ODE runs) |
| HFP `B=130, Rods=100%` | `−927.35 pcm` | **`+369.59 pcm`** | `+1,296.94` | Delayed-supercritical (`+200 < ρ < 650.2 pcm`; ODE runs) |
| HFP `B=0, Rods=100%` | `+332.51 pcm` (delayed) | **`+1,629.45 pcm` (prompt `≥ β_eff`)** | `+1,296.94` | Prompt-supercritical ODE suppressed |
| HFP `B=0, Rods=0%` | `+10,332.51 pcm` | **`+11,629.45 pcm`** | `+1,296.94` | Prompt-supercritical ODE suppressed |
| Zero power `P0/F100/R0` at default B | `+4,901.90 pcm` (`k = 1.05155`) at `B=1067` | **`+4,831.16 pcm` (`k = 1.050764`)** at `B=1200` | `−70.74` | Cold BOC core; zero-power explainer active |
| All 5 transient scenarios (`scram`, `rod_ejection`, `lofa`, `boron_dilution`, `sbo`) | `force_critical=True` at `B=1200` | **100% UNCHANGED** | `0.00` | Scenarios already used `+16,496.94 pcm` |

---

## Fresh-Cache Five-Scenario Table (generated from code, non-default sliders `P65/F75/B850/R40`)

All 5 scenarios start from fixed HFP BOC preset (`100% / 3400 MWth`, `1200 ppm B_BOC`, `rods 0%`, `flow 100% / 17,400 kg/s`, `Xe −2500 / Sm −700 pcm`, `ρ_net(0) = 0 pcm`). Sidebar sliders remain unchanged (`65% / 75% / 850 ppm / 40%`).

| Scenario | Chosen dur | `n_end` (floored) | Raw `min(n)` | `P_fis` [MWth] | `P_dec` [MWth] | End flow | End B [ppm] | End rod | Void [pcm] | Net [pcm] | Ledger gap | DNBR card | Centerline card |
|----------|------------|-------------------|--------------|----------------|----------------|----------|-------------|---------|------------|-----------|------------|-----------|-----------------|
| `scram` | `300 s` | `0.000088` | `+8.793e−05` | `0.30` | `71.09` | `100.0%` | `1200.0` | `−8000.0 pcm (66.4%)` | `0.00` | `−6,464.52` | `0.0000` | `N/A (N/A)` | `N/A (N/A)` |
| `rod_ejection` | `60 s` | `1.384305` | `+1.000e+00` | `4706.64` | `0.00` | `100.0%` | `1200.0` | `+550.0 pcm (ejected)` | `0.00` | `+10.79` | `0.0000` | `N/A (N/A)` | `N/A (N/A)` |
| `lofa` | `300 s` | `0.077271` | `+6.311e−02` | `262.72` | `0.00` | `5.0%` | `1200.0` | `0.0 pcm (0.0%)` | `−235.77` | `−8.17` | `0.0000` | `N/A (N/A)` | `N/A (N/A)` |
| `boron_dilution` | `600 s` | `1.205110` | `+1.000e+00` | `4097.37` | `0.00` | `100.0%` | `1170.5` | `0.0 pcm (0.0%)` | `0.00` | `+2.52` | `0.0000` | `N/A (N/A)` | `N/A (N/A)` |
| `sbo` | `3600 s` | `0.000000` | `−3.892e−15` | `0.00` | `38.92` | `5.0%` | `1200.0` | `−8000.0 pcm (66.4%)` | `−8,997.05` | `−21,605.28` | `0.0000` | `N/A (N/A)` | `N/A (N/A)` |

---

## Decay Heat, Xenon, and Samarium Code-Generated Reference Values

- **Project 3-term finite-irradiation decay heat (`t_op = DECAY_HEAT_T_OP_DEFAULT_S = 3.15e7 s ≈ 1 yr`, `t_min = DECAY_HEAT_T_MIN_S = 1.0 s`, no `+20%` multiplier):**
  - `t = 0.1 s, 0.5 s, 1.0 s`: **`8.3587%`** (early-time `t_min = 1.0 s` floor)
  - `t = 10.0 s`: **`4.7155%`**
  - `t = 100.0 s`: **`2.7161%`**
  - `t = 300.0 s`: **`2.0910%`** (`71.09 MWth` at `3400 MWth` rated)
  - `t = 3600.0 s` (1 h): **`1.1440%`** (`38.92 MWth` at `t_since_trip = 3590 s` in SBO)
  - `t = 86400.0 s` (24 h): **`0.4894%`**
- **Xe-135 Bateman ODE (`models/pwr/xenon.py`, `RATED_FLUX = 3e13 n/cm²·s`, Radau):**
  - Equilibrium: **`−2,500.00 pcm`**
  - Post-shutdown peak: **`−4,754.40 pcm`** at **`8.50 h`**
  - Project ceiling (`XENON_PEAK_POISON_PCM`): **`5,000.0 pcm`**
- **Sm-149 Bateman ODE (`models/pwr/samarium.py`, `RATED_FLUX = 3e13 n/cm²·s`, Radau):**
  - Equilibrium: **`−700.00 pcm`** (single source: `samarium_eq_poison_pcm_sim = -samarium_eq_poison_pcm`)
  - 30-day post-shutdown: **`−937.17 pcm`**; asymptote (`Sm0 + Pm0`): **`−937.19 pcm`**

---

## Rendered AppTest Self-Audit Probe Matrix (All Passed)

| Probe | Cards | DNBR | Fuel Centerline | Fuel Avg | Net Reactivity | Invalid / Prompt / ODE |
|-------|-------|------|-----------------|----------|----------------|------------------------|
| PWR Default `P100/F100/B1200/R0` | 12 | `1.662` (`NORMAL`) | `825.7 °C` (`NORMAL`) | `730.2 °C` | `0 pcm` (`NORMAL`) | Valid / No / Runs |
| PWR `P100 / Flow 0%` | 0 | Suppressed | Suppressed | Suppressed | Suppressed | Invalid (`unbounded` outlet) |
| PWR `P100 / Flow 1%, 10%, 49%, 50%` | 0 | Suppressed | Suppressed | Suppressed | Suppressed | Invalid (`Tout ≥ 344 °C`) |
| PWR `P100 / Flow 70%` | 12 | `1.992` (`NORMAL`) | `N/A` (`N/A`) | `745.4 °C` | `−345.3 pcm` (`SUBCRITICAL`) | Valid (mixed `86% ≠ 100%`) |
| PWR `P100 / Flow 100%` | 12 | `1.662` (`NORMAL`) | `825.7 °C` (`NORMAL`) | `730.2 °C` | `0 pcm` (`NORMAL`) | Valid / No / Runs |
| PWR Valid reduced `P50/F50/B1280` | 12 | `3.849` (`NORMAL`) | `562.9 °C` (`NORMAL`) | `529.4 °C` | `+19.12 pcm` (`NORMAL`) | Valid / No / Runs |
| PWR Reduced default B `P50/F50/B1200` | 12 | `N/A` (prompt) | `N/A` (prompt) | `529.4 °C` | `+794.4 pcm` (`TRIP`) | Valid / Prompt (`≥ 650.2`) / ODE off |
| PWR Prompt `P1/F100/B1200` | 12 | `N/A` (prompt) | `N/A` (prompt) | low power | prompt (`TRIP`) | Valid / Prompt / ODE off |
| PWR Zero power `P0/F100/B1200` | 12 | `N/A` (`N/A`) | `293.0 °C` or N/A | `293.0 °C` | `+4,831 pcm` (`TRIP`) | Valid + cold explainer / Prompt / ODE off |
| PWR Mixed rods `P100/F100/B1200/R100` | 12 | `N/A` (`N/A`) | `N/A` (`N/A`) | `730.2 °C` | `−10,000 pcm` (`SHUTDOWN`) | Valid (incoherent Tcl suppressed) |
| PWR Delayed `B=1150 / R0` | 12 | `1.662` (`NORMAL`) | `825.7 °C` (`NORMAL`) | `730.2 °C` | `+484.6 pcm` (`WARNING`) | Delayed (`< 650.2`) / ODE runs |
| PWR Delayed `B=130 / R100` | 12 | `1.662` (`NORMAL`) | `825.7 °C` (`NORMAL`) | `730.2 °C` | `+369.6 pcm` (`WARNING`) | Delayed (`< 650.2`) / ODE runs |
| PWR Prompt `B=0 / R100` | 12 | `N/A` (prompt) | `N/A` (prompt) | `730.2 °C` | `+1,629 pcm` (`TRIP`) | Prompt (`≥ 650.2`) / ODE off |
| PWR Prompt `B=0 / R0` | 12 | `N/A` (prompt) | `N/A` (prompt) | `730.2 °C` | `+11,629 pcm` (`TRIP`) | Prompt (`≥ 650.2`) / ODE off |
| MSR `Flow 0%` & `Flow 1%` | 6 | — | — | — | — | `Core heat rise = N/A (N/A)` + envelope warning; caption shows **0–120 s** |
| All 5 PWR scenarios (fresh cache) | 12 | `N/A` (`N/A`) | `N/A` (`N/A`) | Scenario end | Scenario end | Electrical **N/A** (`turbine/load state not modelled`); total thermal MWth visible; η unused; sliders unchanged; presets use `rod_worth_pcm`/`flow_pct`; ledger `gap = 0.0000` |

Zero tracebacks, zero raw HTML leaks in callouts, zero prompt/capped `NORMAL` on DNBR/centerline, and scenario electrical never converts decay heat to MWe.
