# MSR Module — Engineering Specification (Faithful)

> **STATUS (Phase F):** M0–M10 (incl. M9b thorium) are live in `physics/msr/` + `solvers/msr_short.py`. **M8 long-scale burnup (`solvers/msr_long.py`), M9 long-scale aging, and M11 load following (`load_follow.py`, `[M-22]`) are NOT implemented/reachable** — their modules were excised (Phases 3, 6.4, F); the equations remain documented here only.

*Reduced-order (0D, lumped-node) molten-salt reactor model anchored to the Oak Ridge
**Molten-Salt Reactor Experiment (MSRE)** — a thermal, graphite-moderated, ⁷LiF-BeF₂-ZrF₄-UF₄
fuel-salt reactor. Physically faithful within the 0D point-kinetics + lumped-thermal framework;
not a spatial neutronics or CFD simulation. Every equation is labeled `[M-n]`; every docstring
in `physics/msr/` cites the label it implements. No magic numbers outside `config.py`.*

**Code path:** All new MSR physics modules live in **`physics/msr/`**, consistent with the PWR
module at `models/pwr/` and the Helion module at `physics/helion/`. Do not place MSR code in the
legacy `helion/` package.

**Spec hierarchy:** This file is authoritative for all MSR physics. It parallels `SPEC.md` (PWR)
and `FaithfulHelionSpec.md` (Helion). UI/graph/KPI presentation follows the PWR section pattern
(single Faithful mode, Transient + Lifetime views) — there is no separate MSR UI-mode spec because,
unlike the contested Helion fusion case, MSR physics is well-grounded and needs no dispute framing.

**Agent rule:** Implement `[M-n]` math from this file only. Do not invent physics; if a relationship
is not here, flag it (`# TODO: PHYSICS UNDEFINED`) and ask. Respect the gated build order (§9): do
not write Step N+1 until Step N's gate test passes.

---

## 0. Primary references (the spec is built from these)

| # | Reference | Used for |
|---|---|---|
| S1 | ORNL — *Molten-Salt Reactor Experiment (MSRE)* design & operating reports (ORNL-TM series); INL Virtual Test Bed MSRE model pages | Reference design: 8 MWth, salt composition, temperatures, geometry, circulation times |
| S2 | ORNL, *Temperature and Reactivity Coefficient Averaging in the MSRE* (OSTI 4768339) | Fuel-salt & graphite temperature reactivity coefficients [M-5],[M-6] |
| S3 | Prince et al. / ORNL, *Zero-Power Physics Experiments on the MSRE* (June 1965) | Circulation β_eff loss ≈ 212 pcm; isothermal temperature coefficient [M-4] |
| S4 | "A Review of Molten Salt Reactor Kinetics Models" (OSTI 1479811) | Circulating-fuel point-kinetics structure [M-1]–[M-3] |
| S5 | Luzzi et al., *Calculating the effective delayed neutron fraction in the MSFR* (Ann. Nucl. Energy, 2013); PAN 85:1391 (2022) | Effective delayed neutron fraction with circulating fuel [M-4] |
| S6 | *Benchmarking the MARS code for MSR applications using MSRE transient experiments* (Nucl. Eng. Tech., 2026) | Pump startup / coastdown / natural-circulation transient validation; τ_core≈9.4 s, τ_loop≈16.7 s |
| S7 | Robertson, *MSRE Design and Operations Report* (ORNL-TM-728); MSRE benchmark evaluation (OSTI 1617123) | Fuel-salt Cp, density, thermal-expansion, graphite mass, off-gas system |
| S8 | World Nuclear Association, *Molten Salt Reactors*; ORNL off-gas engineering study (Pub142799) | Off-gas ¹³⁵Xe stripping, online refueling, drain-tank passive safety, Hastelloy-N, graphite life |
| S9 | Singh et al., *Dynamics and control of molten-salt breeder reactor* (Nucl. Eng. Tech. 49:887, 2017); *Analysis of load-following operation characteristics of liquid fuel molten salt reactor* (Prog. Nucl. Energy, 2022); *Core outlet fuel temperature control of liquid MSR during load following* (Prog. Nucl. Energy, 2019) | Load-following: heat-removal-driven self-regulation, MSRE constant-outlet-temperature rod control, ≈5 %/min routine demand ramp [M-22] |
| S10 | ORNL-TM-728 / ORNL-TM-2316 MSRE salt property reports; ORNL/TM-2006/12 *Assessment of Candidate Molten Salt Coolants* | Fuel-salt solidus 434 °C / **liquidus 450 °C**; freeze-margin design practice [M-22e] |

All values below are transcribed/derived from S1–S8. The model is "physically faithful within the
0D lumped-node framework." Where a published value is unit-inconsistent or under-specified for a 0D
point model, we **calibrate to the stated validation target and flag it** (same discipline already
used for PWR K_Xe/K_Sm in `config.py`). Such calibrations are marked **[CAL]**.

---

## 1. Modeling philosophy & 0D boundary

| Principle | Consequence |
|---|---|
| 0D, lumped nodes, volume-averaged | Core = one neutron population + lumped fuel-salt / graphite / heat-exchanger temperatures. No spatial flux or CFD. |
| Fuel is the coolant | The fuel salt is a **flowing liquid** that carries fissile material, fission products, **and delayed-neutron precursors** around a closed loop. This single fact drives every MSR-unique behavior. |
| Obey conservation laws | Neutron, precursor, poison, and energy balances close; precursors are conserved across the two-region (core/loop) split. |
| Parameterize what 0D can't resolve | Spatial precursor drift → lumped two-region exchange [M-2],[M-3]; salt/graphite corrosion & fluence → empirical long-scale scalings, each named. |

**What makes an MSR ≠ a PWR (the physics that MUST appear):**
1. **Circulating-fuel kinetics** — precursors advect out of the core and partly decay in the external
   loop, reducing the effective delayed-neutron fraction (β_eff loss ≈ 212 pcm at MSRE nominal flow).
2. **Strong prompt negative feedback** — fuel-salt thermal expansion (density) is a *prompt* strongly
   negative reactivity coefficient; graphite is a slower, smaller negative coefficient. Self-regulating;
   no control rods needed for load-follow — power follows heat demand.
3. **Off-gas ¹³⁵Xe stripping** — helium sparging continuously strips dissolved Xe/Kr, so xenon
   reactivity worth is far below a PWR's and the post-shutdown xenon transient is largely suppressed.
4. **Online refueling** — continuous fuel/UF₄ makeup holds k≈1 with no 30-day outage → very high
   capacity factor; no BOC→EOC boron letdown or reactivity cliff.
5. **Passive safety** — a frozen-salt "freeze plug" melts on loss of cooling/power and the fuel salt
   drains by gravity to an ever-critical-safe, passively-cooled drain tank.

**NOT modeled:** spatial neutron transport, 2D/3D thermal-hydraulics/CFD, detailed salt radiochemistry
beyond redox potential and noble-gas/noble-metal removal, tritium permeation networks (a single lumped
production term only), coil/pump dynamics beyond a flow fraction. Do not introduce these.

---

## 2. Quantity classification

A slider is valid **iff** it maps to a Driver Input (§2b). A KPI is valid **iff** it is a State
Variable (§2a) or Derived Diagnostic (§2c).

### 2a. Short-scale state variables (integrated by Radau; fixed index order — NEVER reorder)

Length **18**. `y = [n, C1c..C6c, C1l..C6l, T_fuel, T_graph, T_hx]`

| Idx | Symbol | Meaning | Units |
|---|---|---|---|
| 0 | n | Neutron population / rated-power fraction | dimensionless |
| 1–6 | C1c…C6c | In-core delayed-precursor concentrations, groups 1–6 | dimensionless |
| 7–12 | C1l…C6l | In-loop (external) delayed-precursor concentrations, groups 1–6 | dimensionless |
| 13 | T_fuel | Lumped fuel-salt (core-average) temperature | °C |
| 14 | T_graph | Lumped graphite-moderator temperature | °C |
| 15 | T_hx | Lumped heat-exchanger / cold-leg salt temperature | °C |
| 16 | I | ¹³⁵I (iodine) concentration | dimensionless |
| 17 | Xe | ¹³⁵Xe (xenon) concentration | dimensionless |

Count check: n(1) + in-core precursors(6) + in-loop precursors(6) + temperatures(3) + poison(2) = **18**.

Promethium/Samarium (`[M-10]`) and — when the **THORIUM** fuel cycle is selected — the breeding-chain
nuclides Th-232 / Pa-233 / U-233 (`[M-19]`) are carried on the **long scale** only (slow, days–months);
frozen on the short scale per the timescale table, exactly as PWR freezes burnup/materials on MICRO/MESO.

### 2b. Driver inputs → slider map

| Slider / event | Driver | Physical coupling |
|---|---|---|
| **Fuel cycle** (selector) | fuel_cycle ∈ {ENRICHED_U, THORIUM} | Selects the delayed-neutron set (U-235 vs **U-233** groups) and enables the Th-232→Pa-233→U-233 breeding chain [M-18]–[M-21]. Default ENRICHED_U (MSRE-anchored); THORIUM is opt-in |
| Reactor power (%) | P_rated fraction | Sets rated fission power scale P₀ in [M-8] |
| Pump / flow fraction f_flow | 1/τ_core, 1/τ_loop scale with f_flow | **Signature control:** lowering flow lengthens transit times → returns precursors to core → recovers β_eff; raising flow → β_eff loss. Pump trip: f_flow→0 |
| External reactivity ρ_ext | ρ_ext(t) | Control-rod / regulating-rod insertion (MSRE had 3 control rods) |
| Load / heat demand ṁ_secondary | Secondary heat-removal in [M-8] | Load-follow: reactor self-adjusts power to match extracted heat via feedback |
| **Load following** (toggle) | grid demand D(t) in [M-22a] | Reference 12-3-6-3 day; ages the plant at the weekly average [M-22j]. OFF ⇒ flat baseload at the Power slider |
| Night-time low D_low (%) | D(t) trough in [M-22a] | Depth of the nightly manoeuvre; sets the daily/weekly average [M-22j] |
| Manoeuvre schedule | d in [M-22j] | Weekdays-only (5 d/wk, baseload weekends) or every day |
| **Control mode** (selector) | [M-22g] vs [M-22h] | SELF_REGULATING (rods parked, T floats) or CONSTANT_T_OUT (MSRE: rods pin outlet T) |
| Off-gas strip efficiency ε_strip | Xe removal rate in [M-9] | He sparge effectiveness; **also gates load-following self-regulation** [M-22g] |
| Fuel makeup rate (long scale) | UF₄ feed in [M-11] | Holds excess reactivity ≈ 0 |
| η_thermal (efficiency KPI) | [M-15] | User-set power-cycle efficiency (MSRE had no turbine — see [M-15] note) |

### 2c. Derived diagnostics (KPIs; not integrated)

β_eff(f_flow) and circulation loss Δβ [M-4]; core ΔT = T_fuel−T_hx [M-8]; fuel-salt temperature
coefficient [M-5]; off-gas Xe reactivity worth [M-9]; thermal power P(t) [M-8]; net electric power &
η_thermal [M-15]; conversion ratio [M-11]; burnup [M-11]; availability & capacity factor [M-17a],[M-17b];
graphite fast-fluence & remaining life [M-13]; redox U(IV)/U(III) & Hastelloy-N corrosion depth [M-12];
vessel fluence [M-14]; drain time & decay heat [M-16].
**Load following (when enabled):** core-average / outlet / inlet temperatures & freeze margin [M-22e],[M-22f];
rod trim required [M-22h]; day xenon swing [M-22g]; weekly-average power [M-22j]; ramp capability [M-22i].
**Thorium cycle (when selected):** breeding ratio [M-20]; Th-232 / Pa-233 / U-233 inventories [M-19];
Pa-233 "reserve" (post-shutdown U-233 build-in) [M-19],[M-21].

---

## 3. Reference design anchors (MSRE) — all live in `config.py`

| Quantity | Symbol | Value | Source |
|---|---|---|---|
| Rated thermal power (reference) | P_RATED_MSR | 8.0 MWth (design 10) | S1 |
| Fuel salt | — | ⁷LiF-BeF₂-ZrF₄-UF₄ (65-29.1-5-0.9 mol%) | S1,S7 |
| Fuel-salt density | ρ_salt | ≈ 2.146 g/cm³ (≈ 2146 kg/m³) at ~650 °C | S7 |
| Fuel-salt heat capacity | CP_SALT | ≈ 2010 J/(kg·°C) | S7 |
| Core inlet temperature | T_IN_MSR | ≈ 635 °C | S1 |
| Core outlet temperature | T_OUT_MSR | ≈ 663 °C | S1 |
| Rated core ΔT | — | ≈ 28 °C | S1 (validation target) |
| Core fuel residence time | TAU_CORE | ≈ 9.4 s (at nominal flow) | S6 |
| External-loop transit time | TAU_LOOP | ≈ 16.7 s (at nominal flow) | S6 |
| Total loop circulation time | — | ≈ 25 s | S1,S6 |
| Delayed-neutron groups | β_i, λ_i | Keepin U-235 6-group (reuse PWR `BETA_GROUPS`, `LAMBDA_GROUPS`) | S4 (A4) |
| β_total | β | 0.006502 | reuse config |
| Prompt generation time | Λ | 2.0×10⁻⁵ s (thermal; reuse `LAMBDA_PROMPT`) | reuse config |
| Circulation β_eff loss (target) | Δβ_circ | ≈ 212 pcm at nominal flow | S3,S5 (validation target) |
| Fuel-salt temperature coefficient | ALPHA_FUEL_MSR | ≈ −8.0 pcm/°C **[CAL]** (from −4.4×10⁻⁵/°F, S2) | S2 |
| Graphite temperature coefficient | ALPHA_GRAPH_MSR | ≈ −3.0 pcm/°C **[CAL]** (slower node; combined isothermal in MSRE band) | S2 |
| Graphite lumped mass | M_GRAPH_MSR | ≈ 3.6×10³ kg (MSRE ≈ 3.5–3.8 t graphite) | S1,S7 |
| Graphite heat capacity | CP_GRAPH | ≈ 1760 J/(kg·°C) | S7 |
| Effective Xe-removal time | TAU_STRIP | ≈ 2000 s **[CAL]** (folds He-sparge ~30–60 s + graphite Xe retention; calibrated to MSRE net Xe worth ~−420 pcm) | S8 |
| Graphite fast-fluence life | PHI_GRAPH_LIMIT | ≈ 3×10²² n/cm² (E>50 keV) before replacement | S8 |
| Vessel material | — | Hastelloy-N (INOR-8) | S1,S8 |
| Thermal efficiency (KPI default) | ETA_THERMAL_MSR | 0.44 (user-set; **not** an MSRE value — see [M-15]) | S8 |

**Thorium-cycle anchors (used only when fuel_cycle = THORIUM):**

| Quantity | Symbol | Value | Source |
|---|---|---|---|
| U-233 delayed groups | β_i^U233, λ_i^U233 | Keepin U-233 6-group; **β_total ≈ 0.00264** (~40% of U-235) | S4 (Keepin) |
| U-233 prompt generation time | Λ_U233 | ≈ 2.0×10⁻⁵ s (reuse thermal Λ) | S4 |
| Pa-233 half-life | λ_Pa | ln2 / (26.97 d) ≈ 2.97×10⁻⁷ s⁻¹ | nuclear data |
| Th-232 thermal capture xsec | σ_c,Th | ≈ 7.3 b (drives conversion) | nuclear data |
| U-233 fission/absorption η (thermal) | η_U233 | ≈ 2.29 (enables thermal breeding) | S8 |
| Target breeding ratio (thermal MSBR-like) | CR | ≈ 1.0–1.06 with Pa removal & reprocessing; < 1 without | S8 (validation band) |
| Pa-233 management | pa_to_decay_tank | bool: divert Pa to shielded tank (protect from flux) vs leave in-core | S8 |

**[CAL] note on temperature coefficients:** S2 reports the MSRE fuel coefficient ≈ −4.4×10⁻⁵ (Δk/k)/°F
(≈ −7.9×10⁻⁵/°C) and a graphite term of comparable order. We split the total isothermal coefficient into
a **prompt fuel-salt** part `ALPHA_FUEL_MSR` (acts immediately — the salt expands as it heats) and a
**delayed graphite** part `ALPHA_GRAPH_MSR` (acts as the graphite slowly heats). The split is calibrated
so (a) the fuel part alone gives prompt self-limiting stability and (b) the combined isothermal
coefficient sits in the measured MSRE band. Values are flagged and adjustable in `config.py`.

---

## 4. Timescale equation sets — never mix (mirrors PWR §5.2)

| Scale | Kinetics | Precursors | Xe/Sm | Burnup / makeup | Materials |
|---|---|---|---|---|---|
| MICRO / MESO (0–48 h) | Full ODE [M-1] | Full two-region ODE [M-2],[M-3] | Full Bateman + strip [M-9]; Sm frozen | Frozen | Frozen |
| DAILY / MONTHLY | Quasi-static k≈1 | β_eff algebraic [M-4] | Equilibrium (with strip) | ODE + makeup [M-11] active | Frozen |
| YEARLY (0–30 yr) | Quasi-static k≈1 | β_eff algebraic [M-4] | Equilibrium | ODE + makeup active | Aging ODEs [M-12],[M-13],[M-14] active |

Never call the full kinetics ODE at DAILY+. Never use the algebraic β_eff at MICRO/MESO.

**Load-following day view [M-22] — which row it sits on.** The 24 h manoeuvre resolves *hours*, so it is a
**MESO** view rendered on a day-long window, **not** a DAILY quasi-static step: it integrates the full
off-gas Xe/I Bateman [M-9] (the whole point is the non-equilibrium daily see-saw, which the DAILY
equilibrium row cannot represent) while treating kinetics and the thermal nodes as quasi-static (τ ~ s ≪
manoeuvre ~ h, hence [M-22b]). This mirrors the PWR's Eq LF.1 day view against `SPEC.md` §5.2. The
**lifetime aggregation** [M-22j] is separate and stays strictly on the YEARLY row: it feeds a single
weekly-average `n` to the long-scale run and never sees the within-day transient.

---

## Part M — MSR physics equations

### M.1 Short-scale kinetics (MICRO / MESO)

**[M-1] Circulating-fuel neutron density ODE**
```
dn/dt = [(ρ − β) / Λ] · n(t)  +  Σᵢ λᵢ · Cᵢᶜ(t)          i = 1..6
```
Identical prompt term to PWR [I.1.1a], but delayed neutrons are produced **only from the in-core
precursors** `Cᵢᶜ`. `β` is the *static* total delayed fraction; the circulation loss emerges naturally
from the precursor balance below (do **not** also subtract β_eff here — that would double-count).

**[M-2] In-core precursor balance (two-region lumped model)**
```
dCᵢᶜ/dt = (βᵢ/Λ)·n − λᵢ·Cᵢᶜ − Cᵢᶜ/τ_core + Cᵢˡ/τ_loop      i = 1..6
```
Terms: production (`βᵢ n/Λ`), radioactive decay (`−λᵢ Cᵢᶜ`), **advection out of core** to the loop
(`−Cᵢᶜ/τ_core`), **return from loop** after one transit (`+Cᵢˡ/τ_loop`).

**[M-3] In-loop precursor balance**
```
dCᵢˡ/dt = Cᵢᶜ/τ_core − λᵢ·Cᵢˡ − Cᵢˡ/τ_loop                  i = 1..6
```
Precursors enter the loop from the core (`+Cᵢᶜ/τ_core`), decay while circulating (`−λᵢ Cᵢˡ`; **lost**
delayed neutrons — they emit outside the core and do not contribute to fission), and return to the core
(`−Cᵢˡ/τ_loop`). Precursor number is conserved except for radioactive decay. No delay-differential term
→ solvable by Radau directly. Transit times scale with flow: `τ_core = TAU_CORE / f_flow`,
`τ_loop = TAU_LOOP / f_flow`; **f_flow → 0 (pump off) ⇒ τ → ∞ ⇒ exchange terms vanish ⇒ [M-2],[M-3]
reduce exactly to the stationary PWR precursor equation** (no circulation loss). This is a required limit.

**[M-4] Effective delayed-neutron fraction & circulation loss (algebraic, long-scale + diagnostic)**

Setting `dCᵢᶜ/dt = dCᵢˡ/dt = 0` at constant `n` in [M-2],[M-3] gives the closed form:
```
βᵢ,eff = βᵢ · (λᵢ + 1/τ_loop) / (λᵢ + 1/τ_loop + 1/τ_core)
β_eff  = Σᵢ βᵢ,eff
Δβ_circ = β − β_eff = Σᵢ βᵢ · (1/τ_core) / (λᵢ + 1/τ_loop + 1/τ_core)   [> 0, the reactivity loss]
```
**Validation:** with Keepin U-235 groups, τ_core=9.4 s, τ_loop=16.7 s ⇒ Δβ_circ ≈ **204 pcm**, matching
the MSRE measured ~212 pcm (S3) within calibration; a small τ_core trim (`TAU_CORE`≈8.8 s) hits 212 pcm.
`β_eff → β` as f_flow → 0 (pump off). Used as the quasi-static β_eff at DAILY+ and as a live diagnostic
(β_eff-vs-flow curve) on the short scale.

**Criticality condition (important):** at precursor equilibrium `Σλ_i C_i^core = β_eff·n/Λ`, so
`dn/dt = 0` in [M-1] requires **ρ = β − β_eff = Δβ_circ ≈ +204 pcm**, not ρ = 0. A circulating-fuel
reactor must therefore carry ≈ +Δβ_circ of built-in excess reactivity just to stay critical (the loss
is compensated) — analogous to a PWR's fresh-fuel excess. The solver builds this into its criticality
bias; if the pump trips, Δβ_circ → 0 and that built-in excess appears as a positive reactivity insertion.

**[M-5] Fuel-salt (density) reactivity feedback — PROMPT**
```
ρ_fuel(t) = α_fuel · [T_fuel(t) − T_fuel_ref]      α_fuel = ALPHA_FUEL_MSR ≈ −8.0 pcm/°C
```
The salt is fuel: heating expands it, fissile density drops → **immediate** negative reactivity. This is
the dominant, prompt self-limiting term. `T_fuel_ref` = nominal core-average (≈ (T_IN+T_OUT)/2 ≈ 649 °C).

> **⚠ DOCUMENTED APPROXIMATION — cycle-independent fuel-salt coefficient.**
> `ALPHA_FUEL_MSR` (≈ −8.0 pcm/°C, MSRE-anchored, S2) is applied **identically to both the
> ENRICHED_U (U-235) and THORIUM (Th-232/U-233) fuel cycles**. This is a simplification: the
> fuel-salt temperature coefficient has two physical parts — a salt-density/expansion term (nearly
> fuel-independent) and a **Doppler/resonance-broadening term that differs between salts**. A
> ²³⁸U-bearing (enriched-U) salt has a strong negative ²³⁸U resonance-capture Doppler contribution,
> whereas a ²³²Th/²³³U salt has a different (generally weaker, though still negative) ²³²Th-resonance
> Doppler term. Using one MSRE-derived value for both cycles therefore slightly misstates the prompt
> coefficient of the thorium cycle. It is retained because (a) MSRE is the only cycle with a measured
> value (S2), and (b) the qualitative self-limiting behavior [M-5] is preserved for both. **Scope to
> implement distinct coefficients** (e.g. `ALPHA_FUEL_MSR_U235` vs `ALPHA_FUEL_MSR_U233`, selected by
> `fuel_cycle` in `feedback.py`): low-effort config + selector change, no structural rework — worth
> doing if reviewers require cycle-accurate Doppler (Helion/TerraPower audiences may ask). Until then
> this is a **flagged, intentional approximation**, not an oversight.

**[M-6] Graphite temperature reactivity feedback — DELAYED**
```
ρ_graph(t) = α_graph · [T_graph(t) − T_graph_ref]  α_graph = ALPHA_GRAPH_MSR ≈ −3.0 pcm/°C
```
Graphite heats slowly (large thermal mass, heated by the salt) so this term lags — it shapes the
minutes-scale settling, not the prompt response.

**[M-7] Total reactivity**
```
ρ(t) = ρ_ext + ρ_fuel + ρ_graph + ρ_xe + ρ_sm + ρ_control
```
`ρ_control` = regulating/control-rod worth (MSRE had control rods for fine trim & shutdown, not for
routine load-follow). `ρ_sm` frozen on short scale.

### M.2 Short-scale thermal (MICRO / MESO)

**[M-8] Flowing-fuel three-node energy balance**
```
[M-8a] m_f·Cp_f · dT_fuel/dt  = P(t) − (T_fuel − T_graph)/R_fg − ṁ_f·Cp_f·(T_fuel − T_hx)
[M-8b] m_g·Cp_g · dT_graph/dt = (T_fuel − T_graph)/R_fg
[M-8c] m_h·Cp_h · dT_hx/dt    = ṁ_f·Cp_f·(T_fuel − T_hx) − Q_secondary(t)
P(t) = P₀ · (n(t)/n₀)
```
`P(t)` fission power deposited in the salt; `R_fg` fuel↔graphite thermal resistance; `ṁ_f·Cp_f·(T_fuel−T_hx)`
convective transport by the flowing salt to the heat exchanger; `Q_secondary` heat pulled to the secondary
loop (the **load** driver). Fuel-salt mass flow `ṁ_f` scales with `f_flow`. **Validation:** steady state at
rated power gives core ΔT = T_fuel − T_hx ≈ 28 °C (S1). A fraction of fission power γ_g (~6–7%, gamma
heating) may be deposited directly in graphite; carried as a config constant, default folded into `R_fg`.

### M.3 Fission-product poisons

**[M-9] Off-gas ¹³⁵I / ¹³⁵Xe with helium stripping**
```
[M-9a] dI/dt  = γ_I·Σf·φ − λ_I·I
[M-9b] dXe/dt = γ_Xe·Σf·φ + λ_I·I − λ_Xe·Xe − σ_Xe·φ·Xe − ε_strip·Xe/τ_strip
[M-9c] ρ_xe   = −K_Xe · Xe
```
The extra term `−ε_strip·Xe/τ_strip` is **continuous off-gas removal** by He sparging (S8): dissolved Xe
is stripped before it can absorb neutrons. Net effect: equilibrium Xe (and its reactivity worth) is far
below a PWR's, and the post-shutdown Xe peak is strongly suppressed. **Validation:** with nominal strip,
`|ρ_xe|` at rated power ≪ PWR equilibrium (~−2500 pcm); with ε_strip=0 it approaches the PWR-like value.
Iodine (`I`) is not stripped (it stays in the salt). Xe uptake into graphite pores may be added as a
second sink; default off (single lumped strip term), flag if enabled.

**[M-10] ¹⁴⁹Pm / ¹⁴⁹Sm (stable Sm) — long scale**
```
[M-10a] dPm/dt = γ_Pm·Σf·φ − λ_Pm·Pm − (removal by online processing)
[M-10b] dSm/dt = λ_Pm·Pm − σ_Sm·φ·Sm − (removal by online processing)
```
Sm-149 is **stable**: no decay term; removal is zero when φ=0 (same invariant as PWR §5.5). Online salt
processing gives an optional slow removal term (default 0 → identical to PWR Sm). Carried on the long scale.

### M.4 Long-scale: fuel cycle & aging (DAILY → YEARLY)

**[M-11] Burnup + online fuel makeup**
```
[M-11a] dBU/dt = P(t) / M_HM                              (MWd per t heavy metal)
[M-11b] dN_fiss/dt = −σ_a·φ·N_fiss + F_feed(t)            (online UF₄ makeup)
[M-11c] F_feed chosen so k_excess ≈ 0  ⇒  no BOC/EOC reactivity swing, no boron letdown
CR = (fissile produced) / (fissile destroyed)             (conversion ratio KPI; enriched-U ⇒ CR < 1)
```
Continuous makeup is the MSR fuel-cycle signature: **no refueling outage**, no soluble-boron letdown
curve, near-constant excess reactivity. Contrast this explicitly with the PWR 30-day outage.

**[M-12] Salt redox potential & corrosion (long scale)**
```
[M-12a] R_redox = [U(IV)] / [U(III)]                      (redox ratio; MSRE held ~60–100)
[M-12b] dCorr/dt = k_corr · f(R_redox, T_fuel)            (Hastelloy-N/graphite corrosion rate)
```
Fission drives the salt oxidizing (raises the U(IV)/U(III) ratio); periodic reduction (e.g. contacting
with Be metal) holds `R_redox` in a corrosion-safe band. Higher redox ratio ⇒ faster Cr leaching from
Hastelloy-N. Empirical scaling **[CAL]**; used for a maintenance/corrosion KPI, not for reactivity.

**[M-13] Graphite fast-fluence, dimensional change & replacement**
```
[M-13a] dΦ_g/dt = φ_fast (constant at rated power)        (accumulated fast fluence, n/cm²)
[M-13b] replacement event when Φ_g ≥ PHI_GRAPH_LIMIT      (graphite shrinks then re-swells; life ~4–8 yr)
```
Graphite undergoes irradiation-induced dimensional change; beyond a fluence limit it is replaced. Drives
periodic short maintenance outages layered on the 30-yr lifetime (still far higher capacity factor than a
PWR because the fuel itself is never discharged).

**[M-14] Hastelloy-N vessel fluence / embrittlement (long scale)**
```
dΦ_v/dt = φ_vessel ;  ΔDBTT_v = f(Φ_v)                    (analogous to PWR RPV embrittlement [I.4.1])
```
Reuse the PWR embrittlement *form* [I.4.1] with MSR vessel parameters; the vessel sees a softer, lower
flux than an LWR RPV. KPI only.

### M.5 Balance-of-plant & safety

**[M-15] Thermal efficiency & net electric power**
```
P_electric = η_thermal · P_thermal        η_thermal = user slider (default ETA_THERMAL_MSR = 0.44)
```
**Note:** the MSRE itself had **no turbine** (heat was dumped to air). η_thermal is a *hypothetical
power-cycle* efficiency for a commercial MSR at MSRE outlet temperature (~650 °C → supercritical steam or
Brayton). Show a UI caption stating this is a user assumption, not an MSRE-measured value.

**[M-16] Drain-tank / freeze-plug passive safety**
```
[M-16a] freeze-plug melts when T_plug ≥ T_melt (loss of active cooling/power)
[M-16b] fuel drains by gravity in t_drain to the drain tank (subcritical geometry, passively cooled)
[M-16c] decay heat: P_decay(t) = P₀ · project 3-term finite-irradiation correlation (reuse project decay-heat model)
```
Reuse the existing unified project 3-term finite-irradiation decay-heat correlation.
Drain time and post-drain decay-heat curve are safety KPIs. No spatial CFD — a lumped drain time + tank
heat balance only.

**[M-17] Availability factor & capacity factor**
```
[M-17a] AF = (uptime) / (elapsed time)             = 1 − Σ maintenance windows / elapsed   (availability)
[M-17b] CF = (energy generated) / (P_rated × elapsed time) = AF · n                        (capacity)
```
These are **distinct** and must be reported separately. `AF` [M-17a] measures whether the plant *could*
run: it is high because there is **no refueling outage** — only occasional graphite-replacement /
salt-chemistry maintenance windows [M-13]. Contrast against the PWR AF (dominated by 30-day refueling
outages). `CF` [M-17b] measures whether it *did* run at rated power, so under load following [M-22j] it
falls to `AF·n_weekly` — that shortfall is **deliberate grid curtailment, not lost availability**, and the
UI must say so. At baseload (n = 1) the two coincide, which is why they were conflated before [M-22].

### M.6 Thorium fuel cycle (optional — enabled by fuel_cycle = THORIUM)

The thorium option keeps **all** of §M.1–§M.5 unchanged in *form*; it only (a) swaps the delayed-neutron
set to **U-233** and (b) activates a long-scale breeding chain. This is why it is a clean toggle, not a
second reactor. Default is ENRICHED_U (MSRE-anchored, U-235). Physical basis: thermal ²³³U has η ≈ 2.29,
enough excess neutrons to breed from ²³²Th in a thermal spectrum — the reason thorium MSRs exist.

**[M-18] Fuel-cycle selection (parametrization, not a new ODE)**
```
if fuel_cycle == THORIUM:  (βᵢ, λᵢ, Λ) ← U-233 Keepin set   (β_total ≈ 0.00264)
else:                      (βᵢ, λᵢ, Λ) ← U-235 Keepin set   (β_total = 0.006502)
```
Consequence: with U-233 the *static* delayed fraction is ~40% of U-235, so kinetics are faster and the
**circulation β_eff loss [M-4] is recomputed from the U-233 groups** (smaller absolute pcm, but a larger
*fraction* of the already-small β — the reactor is more flow-sensitive). [M-1]–[M-3] are byte-identical
in structure; only the constants change.

**[M-19] Thorium breeding chain (long scale)**
```
[M-19a] dN_Th/dt  = −σ_a,Th·φ·N_Th + F_feed,Th(t)                         (²³²Th fertile; fed to hold inventory)
[M-19b] dN_Pa/dt  =  σ_c,Th·φ·N_Th − λ_Pa·N_Pa − (1−p_tank)·σ_a,Pa·φ·N_Pa (²³³Pa; τ½ = 27 d)
[M-19c] dN_U3/dt  =  λ_Pa·N_Pa − σ_a,U3·φ·N_U3 + F_feed,U3(t)             (²³³U fissile bred in)
```
`σ_c,Th` = ²³²Th capture; `λ_Pa` = ln2/27 d; `p_tank` ∈ {0,1} = Pa-233 diverted to a shielded decay tank
(protected from flux ⇒ its parasitic capture term `σ_a,Pa·φ·N_Pa` is removed). The **27-day Pa-233 lag**
means ²³³U keeps building for weeks after shutdown (φ→0 kills capture but λ_Pa·N_Pa continues) — a genuine
MSR-thorium signature ("protactinium reserve"). Fissile ²³³U feeds the fission rate that scales P(t).

**[M-20] Conversion / breeding ratio (KPI)**
```
CR(t) = (fissile production rate) / (fissile destruction rate)
      = [ σ_c,Th·φ·N_Th ] / [ σ_a,U3·φ·N_U3 ]        (steady-chain form; CR > 1 ⇒ net breeder)
```
Reported as the headline thorium KPI. With Pa-233 removed to the decay tank and fission products
reprocessed, a thermal thorium MSR approaches CR ≈ 1.0–1.06 (S8); leaving Pa in-core (parasitic capture)
and/or no reprocessing pushes CR < 1 (converter). This replaces the enriched-U conversion-ratio KPI [M-11]
(which is always < 1). For ENRICHED_U the whole of §M.6 is inert.

> **Design-basis note — what CR ≈ 1.05 assumes (single-fluid, no blanket).** The default
> `CR_TARGET_THORIUM = 1.05` corresponds to a **single-fluid, graphite-moderated, thermal-spectrum
> MSBR-class core — NOT a two-fluid or blanketed design.** The historic ORNL MSBR (single-fluid,
> single salt, no separate blanket) targeted CR ≈ 1.06; two-fluid fuel/blanket variants reach
> ≈ 1.07–1.08. So 1.05 is realistic for a single-fluid design and does **not** implicitly assume a
> blanket. It is, however, **contingent on aggressive continuous online reprocessing**: (i) Pa-233
> diverted to a shielded decay tank (`p_tank = 1`, [M-19b]) so it decays to U-233 outside the flux,
> and (ii) rapid fission-product removal (~10-day full-salt cycle in MSBR studies). Without that
> reprocessing a single-fluid thorium MSR is a converter (CR < 1). Note the 0D CR formula above omits
> parasitic absorption in fission products, carrier salt (⁷Li/Be/F), and structure, and neutron
> leakage; those net losses are **folded into the calibrated target** via the thorium-inventory sizing
> `initial_breeding_inventory()` ([M-20][CAL]), which sets CR(t=0) = `CR_TARGET_THORIUM`. CR ≈ 1.05 is
> therefore a **design-intent value anchored to single-fluid MSBR neutron economy (U-233 η ≈ 2.29)**,
> not a first-principles neutron-transport result — appropriate for a 0D twin, and honest about its
> reprocessing precondition.

**[M-21] Protactinium-management effect on reactivity reserve (long scale)**
```
Δρ_Pa-reserve(t) ∝ (U-233 that will still be born from the current Pa-233 inventory)
```
Diagnostic only (drives a "reactivity in the pipeline" KPI and the post-shutdown build-in plot). Not an
input to the short-scale ODE; the bred ²³³U enters via `N_U3` in [M-19c] on the long scale.

### M.7 Load following (heat-removal-driven, self-regulating)

Where a PWR load-follows by *commanding* power (rods + boron drive the core, and the xenon see-saw is the
operator's problem — PWR `SPEC.md` Eq LF.1), an MSR load-follows the opposite way round: **the load is the
driver and the reactor is the follower.** Heat removal at the secondary side (MSRE: radiator air-flow
doors; a commercial plant: once-through steam-generator feedwater flow) sets the demand, and the strongly
negative prompt fuel-salt coefficient [M-5] pulls core power to match it with little or no rod motion (S9).
This is the same self-limiting mechanism already gated by anchor **A5** — [M-22] only re-uses it on the
hours timescale. No new feedback physics is introduced.

**[M-22] Load-following manoeuvre (DAILY; quasi-static)**
```
[M-22a] Q_secondary(t) = P₀ · D(t)                        (grid demand D(t) drives heat removal — the DRIVER)
[M-22b] n(t) → D(t)                                        (power follows demand; τ_thermal ~ s ≪ manoeuvre ~ h)
[M-22c] steady [M-8b]  ⇒  T_graph = T_fuel + R_fg·γ_g·P(t)        (graphite rides above the salt)
[M-22d] criticality [M-7] with ρ = 0, referenced to the rated point:
        0 = (α_f+α_g)·(T_fuel − T_fuel,rated)
            + α_g·(ΔT_fg(n) − ΔT_fg(1)) + δρ_Xe(t) + ρ_ext(t)
        where ΔT_fg(n) = R_fg·γ_g·P₀·n  and  δρ_Xe(t) = ρ_Xe(t) − ρ_Xe,rated
[M-22e] core split:  ΔT_core(n, f_flow) = n·P₀ / (ṁ_f(f_flow)·Cp_f)
        T_out = T_fuel + ΔT_core/2 ;  T_in = T_fuel − ΔT_core/2
[M-22f] freeze margin:  M_freeze = T_in − T_liquidus  > 0 required   (T_liquidus = 450 °C, S10)
```

Two control modes, both documented for the MSRE / MSBR (S9) — the UI exposes them as a selector:

| Mode | Constraint | Solve [M-22d] for | Signature |
|---|---|---|---|
| **SELF_REGULATING** | ρ_ext ≡ 0 (rods parked) | `T_fuel` | Temperature floats; operator does nothing |
| **CONSTANT_T_OUT** (MSRE) | T_out ≡ T_out,rated | `ρ_ext` | Rods trim a *small* worth to pin outlet T |

```
[M-22g] SELF_REGULATING:  T_fuel(t) = T_fuel,rated − [α_g·(ΔT_fg(n) − ΔT_fg(1)) + δρ_Xe(t)] / (α_f+α_g)
[M-22h] CONSTANT_T_OUT :  T_fuel(t) = T_out,rated − ΔT_core(n, f_flow)/2
                          ρ_ext(t)  = −[(α_f+α_g)·(T_fuel − T_fuel,rated)
                                        + α_g·(ΔT_fg(n) − ΔT_fg(1)) + δρ_Xe(t)]
```

`ρ_Xe(t)` comes from the **off-gas** Bateman chain [M-9] at the prescribed flux φ(t) = n(t)·φ_rated —
integrated over several repeating days so the reported day is the settled periodic oscillation (same
settling discipline as PWR Eq LF.1). This is where the MSR's off-gas system earns its keep: with
ε_strip = 1 the day's xenon swing is ~10× smaller than the unstripped (PWR-like) chain, which is what
keeps the self-regulating temperature excursion [M-22g] bounded. **Setting ε_strip = 0 breaks
self-regulation** — the temperature swing needed to absorb an unstripped xenon swing is not operable, so
the reactor would need rods. That contrast is the point of the ε_strip toggle in the load-following view.

**[M-22i] Ramp-rate capability (KPI only)**
```
routine MSR load-follow demand ramp ≈ 5 %/min                          (S9)
```
Reported against the PWR's `RAMP_RATE` (1 %/hr, `SPEC.md` I.3.4) as a capability contrast. The MSR is not
xenon-limited (stripped) and has no solid fuel to worry about pellet-clad interaction, so the ramp is set
by balance-of-plant thermal stress, not by the core. **KPI only — [M-22] never enforces it.**

**[M-22j] Lifetime aggregation (YEARLY)**
```
n_daily(D_high, D_low)   = (5·D_high + 3·D_low)/8                      (12-3-6-3 reference day)
n_weekly(schedule)       = (d·n_daily + (7−d)·D_high)/7                (d = manoeuvre days/week)
long-scale run uses n = n_weekly                                        (feeds [M-11],[M-13],[M-14])
```
Same 12-3-6-3 reference manoeuvre and weekly-average aggregation as the PWR, so the two reactors are
compared on identical grid duty. The MSR consequence differs sharply: because graphite [M-13a] and vessel
[M-14] fluence rates scale with `n`, load following **lengthens graphite life and removes replacement
outages**, so *availability rises* while *capacity factor falls*. Corrosion [M-12b] is temperature-driven,
not flux-driven, so it accrues on the calendar and is **not** reduced by load following. These are
MSR-specific and must not be collapsed into a single "capacity factor" number — see [M-17].

---

## 8. Calibration anchors (regression targets)

| # | Target | Value | From |
|---|---|---|---|
| A1 | Circulation β_eff loss at nominal flow | ≈ 212 pcm (accept 190–215) | S3,S5 / [M-4] |
| A2 | β_eff loss at zero flow (pump off) | 0 pcm exactly | limit of [M-2],[M-3] |
| A3 | Rated-power core ΔT | ≈ 28 °C (accept 24–32) | S1 / [M-8] |
| A4 | Total loop circulation time | ≈ 25 s | S1 / τ_core+τ_loop |
| A5 | Prompt fuel-salt coefficient sign & self-limiting excursion | ρ_fuel < 0, power excursion self-terminates | S2 / [M-5] |
| A6 | Off-gas Xe worth vs PWR | \|ρ_xe\| ≪ 2500 pcm with nominal strip; → PWR-like as ε_strip→0 | S8 / [M-9] |
| A7 | Online refueling holds k≈1 | no BOC→EOC reactivity cliff; CF > 0.9 | [M-11],[M-17] |
| A8 | Graphite replacement fires at fluence limit | event at Φ_g ≥ PHI_GRAPH_LIMIT | [M-13] |
| A9 | Thorium breeding ratio (Pa removed + reprocessing) | CR ≈ 1.0–1.06; CR < 1 with Pa in-core / no reprocessing | S8 / [M-20] |
| A10 | Pa-233 post-shutdown reserve | ²³³U inventory keeps rising for weeks after φ→0 (27-d lag) | [M-19] |
| A11 | U-233 kinetics | β_total ≈ 0.00264; circulation loss [M-4] recomputed from U-233 groups | S4 / [M-18] |
| A12 | Self-regulation reproduces the MSRE operating point | at n=1, f_flow=1: T_fuel = 649 °C, T_out = 663 °C, T_in = 635 °C (each ±0.5) | S1 / [M-22d],[M-22e] |
| A13 | Self-regulating temperature drift is small | \|T_fuel(n=0.25) − T_fuel(n=1)\| < 5 °C with ρ_ext ≡ 0 (power-defect term only) | S9 / [M-22g] |
| A14 | MSRE constant-T_out rod trim is "a very limited correction" | \|ρ_ext\| < 150 pcm over 25–100 % power (vs PWR's boron + rods) | S9 / [M-22h] |
| A15 | Off-gas stripping is what makes self-regulation work | day xenon swing with ε_strip=1 is ≥ 5× smaller than ε_strip=0 | S8,S9 / [M-22g] |
| A16 | Freeze margin never violated in routine load following | T_in − 450 °C > 0 for all n ∈ [0.2, 1], f_flow ∈ [0.5, 1.5] | S10 / [M-22f] |
| A17 | Load following extends graphite life | replacement events over 30 yr at n_weekly < 1 ≤ events at n = 1 | [M-13],[M-22j] |

---

## 9. Gated build order (do not write Step N+1 until Step N's gate test passes)

| Step | Scope | Modules | Gate test |
|---|---|---|---|
| **M0** | Constants + state vector | `config.py` MSR block, `physics/msr/state.py` | State indices import; all MSR constants present; length-18 layout asserted |
| **M1** | Static point kinetics (no flow) | `kinetics.py` [M-1] | With τ→∞ (pump off), matches PWR six-group kinetics bit-for-bit (equilibrium precursors, prompt-jump) |
| **M2** | Two-region precursors | `kinetics.py` [M-2],[M-3] | Precursor conservation (decay-only) holds; steady state reproduces closed form [M-4] |
| **M3** | Circulation β_eff loss | `kinetics.py` [M-4] | **A1:** Δβ_circ ≈ 204–212 pcm at nominal flow; **A2:** → 0 at f_flow→0 |
| **M4** | Feedback + total reactivity | `feedback.py` [M-5],[M-6],[M-7] | Prompt fuel coeff negative; isothermal total in MSRE band |
| **M5** | Thermal three-node | `thermal.py` [M-8] | **A3:** steady rated-power core ΔT ≈ 28 °C; energy balance closes |
| **M6** | Coupled short-scale solve | `solvers/msr_short.py` | **A5:** step reactivity insertion → power excursion self-limits via [M-5]; `sol.success` |
| **M7** | Off-gas xenon | `xenon.py` [M-9]; `samarium.py` [M-10] | **A6:** Xe worth ≪ PWR with strip; → PWR-like without |
| **M8** | Burnup + online makeup | `burnup.py` [M-11]; `solvers/msr_long.py` | **A7:** k≈1 held over a cycle, CF>0.9, no reactivity cliff |
| **M9** | Long-scale aging | `salt_chemistry.py` [M-12], `materials.py` [M-13],[M-14] | **A8:** graphite replacement event fires; redox & vessel KPIs monotone/bounded |
| **M9b** | Thorium fuel cycle (opt-in) | `fuel_cycle.py` [M-18]–[M-21] (+ U-233 groups in `config.py`) | **A9/A10/A11:** breeding ratio in band; Pa-233 27-d reserve; U-233 kinetics/β_eff loss recomputed |
| **M10** | BOP & safety | `efficiency.py` [M-15], `safety.py` [M-16], `capacity.py` [M-17] | Drain-tank decay-heat curve reuses project 3-term correlation; η/CF KPIs sane |
| **M11** | Load following | `load_follow.py` [M-22]; `solvers/msr_long.py` (n, AF/CF split, corrosion) | **A12–A17:** MSRE operating point reproduced from criticality; self-regulating drift small; rod trim < 150 pcm; strip-vs-no-strip xenon contrast; freeze margin held; graphite life extends at reduced n |

UI (Phase 3) begins only after M10's gate passes. ENRICHED_U is the default cycle; the THORIUM path
(M9b) must leave the ENRICHED_U results byte-identical when not selected (§M.6 is inert under ENRICHED_U).

---

## 10. Invariants (assert in tests, mirrors PWR)

- **INV-M1:** f_flow → 0 ⇒ β_eff → β (circulation loss vanishes); ⇒ [M-2]/[M-3] ≡ stationary precursor eqn.
- **INV-M2:** Precursors conserved under decay-only (no fission, no boundary loss beyond λ).
- **INV-M3:** ρ_fuel is prompt and strictly negative for T_fuel > T_ref (self-limiting).
- **INV-M4:** Sm removal = 0 when φ = 0 (stable Sm, same as PWR §5.5).
- **INV-M5:** Off-gas strip term is a *sink* only (ε_strip·Xe/τ_strip ≥ 0); never a source.
- **INV-M6:** No refueling outage — burnup/reactivity have no PWR-style day-0 discontinuity.
- **INV-M7:** All ODE solves use Radau (rtol=1e-6, atol=1e-9); check `sol.success`, raise on failure.
- **INV-M8 (thorium):** with fuel_cycle=ENRICHED_U the breeding chain [M-19]–[M-21] is inert and results
  are identical to a build without it; with THORIUM, Pa-233 continues producing U-233 after φ→0 (27-d lag),
  U-233 inventory is non-negative, and CR is bounded (typically 0.8–1.1).
- **INV-M9 (load follow):** [M-22] introduces **no new feedback physics** — it re-uses α_fuel [M-5],
  α_graph [M-6], the [M-8b] steady graphite balance, and the off-gas chain [M-9]. At n=1, f_flow=1,
  δρ_Xe=0 both modes must return exactly the rated point (T_fuel = T_FUEL_REF_MSR, ρ_ext = 0) — [M-22]
  is a *reparametrization* of the steady state, not a second thermal model.
- **INV-M10 (AF vs CF):** availability [M-17a] and capacity [M-17b] are reported separately and satisfy
  CF = AF·n. Load following may only move CF; it must never be described as lost availability.
