# Tokamak Module — Engineering Specification (Faithful)

> **STATUS (Phase F):** T0–T9 are live in `physics/tokamak/` + `solvers/tokamak_short.py`. **T10 long-scale lifetime (`lifetime.py`, `solvers/tokamak_long.py`, `[T-17]`–`[T-20]`) was excised** and is not reachable; the equations remain documented here only (so e.g. `A_wall` is a stored datum no live computation uses).

*Reduced-order (0D, volume-averaged) magnetic-confinement tokamak model anchored to the
**ITER** (R = 6.2 m, B = 5.3 T, Iₚ = 15 MA, Q ≈ 10, 500 MW) and **SPARC** (R = 1.85 m,
B = 12.2 T, Iₚ = 8.7 MA, Q ≈ 11) D–T reference discharges. Physically faithful within the
0D global-power-balance framework used by standard POPCON / systems codes; not a 1½-D
transport, MHD-equilibrium, or gyrokinetic simulation. Every equation is labeled `[T-n]`;
every docstring in `physics/tokamak/` cites the label it implements. No magic numbers
outside `config.py`.*

**Code path:** All new tokamak physics modules live in **`physics/tokamak/`**, consistent
with PWR (`models/pwr/`), Helion (`physics/helion/`), and MSR (`physics/msr/`). Do not place
tokamak code in the legacy `helion/` package.

**Spec hierarchy:** This file is authoritative for all tokamak physics. It parallels `SPEC.md`
(PWR), `FaithfulHelionSpec.md` (Helion), and `MSRSpec.md` (MSR). UI/graph/KPI presentation
follows the PWR/MSR section pattern (single **Faithful** mode, Transient + Lifetime views) —
there is no separate tokamak UI-mode spec because, like the MSR and unlike the contested Helion
FRC case, magnetic-confinement tokamak physics is well-grounded (ITER/SPARC are engineered on
exactly these 0D scalings) and needs no dispute framing.

**Agent rule:** Implement `[T-n]` math from this file only. Do not invent physics; if a
relationship is not here, flag it (`# TODO: PHYSICS UNDEFINED`) and ask. Respect the gated
build order (§9): do not write Step N+1 until Step N's gate test passes.

---

## 0. Primary references (the spec is built from these)

| # | Reference | Used for |
|---|---|---|
| S1 | ITER Physics Basis, *Nucl. Fusion* 39 (1999) 2137, Ch. 1–2 ("Overview" + "Transport & confinement"); ITER Research Plan | Reference design (R, a, B, Iₚ, κ, Q, 500 MW); H-mode confinement basis |
| S2 | ITER Physics Basis Ch. 2, *IPB98(y,2)* ELMy H-mode energy-confinement scaling law | Confinement time τ_E [T-8] |
| S3 | Bosch & Hale, *Nucl. Fusion* 32 (1992) 611, "Improved formulas for fusion cross-sections and thermal reactivities" | D–T thermal reactivity ⟨σv⟩ [T-6] (reuses `physics/helion/reactivity.sigma_v_dt_si`) |
| S4 | Greenwald et al., *Nucl. Fusion* 28 (1988) 2199; Greenwald, *PPCF* 44 (2002) R27 | Greenwald density limit [T-3] |
| S5 | Troyon et al., *PPCF* 26 (1984) 209; Wesson, *Tokamaks* (4th ed.) §6 | Troyon normalized-β limit [T-4]; cylindrical safety factor / q95 [T-5] |
| S6 | Wesson, *Tokamaks* (4th ed.), §1.5, §4.25 | Bremsstrahlung [T-10]; thermal energy, plasma volume/geometry [T-1] |
| S7 | Creely et al., *Overview of the SPARC tokamak*, J. Plasma Phys. 86 (2020) 865860502; SPARC Primary Reference Discharge (cfsPOPCON) | SPARC reference anchors; POPCON methodology |
| S8 | Freidberg, *Plasma Physics and Fusion Energy* (2007), Ch. 14; ITER neutronics / DEMO blanket studies | First-wall neutron loading, dpa, tritium breeding ratio, magnet dose [T-17]–[T-20] |
| S9 | Stix, *Plasma Phys.* 14 (1972) 367; project 3-term finite-irradiation decay-heat correlation | Alpha slowing-down heating split note; post-shutdown decay heat |

All values below are transcribed/derived from S1–S9. The model is "physically faithful within the
0D volume-averaged framework." Where a published value is under-specified for a 0D point model, we
**calibrate to the stated validation target and flag it** (same discipline used for PWR K_Xe/K_Sm and
MSR τ_strip in `config.py`). Such calibrations are marked **[CAL]**.

---

## 1. Modeling philosophy & 0D boundary

| Principle | Consequence |
|---|---|
| 0D, volume-averaged | Plasma = one thermal-energy reservoir at a single volume-averaged temperature T and density n. No radial profiles, no MHD equilibrium, no CFD. |
| Magnetic confinement, empirical transport | Cross-field heat transport is not solved from first principles; it is captured by the **empirical IPB98(y,2) H-mode confinement scaling** [T-8] — exactly how ITER/SPARC are designed. |
| Obey power & particle balance | Plasma thermal-energy balance and helium-ash particle balance close; every source/sink is named. |
| Self-limiting via power degradation | τ_E ∝ P_heat^−0.69: more heating → shorter confinement → the burn self-regulates. This is the tokamak analog of the MSR prompt-negative feedback (and the PWR Doppler feedback). |
| Parameterize what 0D can't resolve | Operational limits (Greenwald density, Troyon β, safety factor q95) are imposed as **diagnostic boundaries** [T-3]–[T-5], not solved; long-scale neutron damage / tritium breeding are empirical scalings, each named. |

**What makes a tokamak ≠ a PWR/MSR (the physics that MUST appear):**
1. **Magnetic (not thermal-fission) confinement** — a 50:50 D–T plasma at ~10–20 keV is confined by a
   toroidal + poloidal magnetic field; there is no critical mass, no delayed neutrons, no reactivity ρ.
2. **Fusion gain Q & ignition** — the figure of merit is `Q = P_fusion / P_aux`; when alpha self-heating
   `P_α` alone sustains the plasma (`P_α ≥ P_loss`), the plasma **ignites** (Q → ∞). Lawson triple
   product `n·T·τ_E` measures proximity to this.
3. **Empirical confinement scaling** — τ_E is set by IPB98(y,2), a regression over the multi-machine
   H-mode database, giving the **power-degradation** self-limiting behavior.
4. **Operational limits** — a tokamak can only run inside a box bounded by the Greenwald density limit,
   the Troyon β limit, and q95 ≳ 2; crossing a boundary risks a disruption. These frame the whole
   operating space (the POPCON plot).
5. **14 MeV neutron economy** — 80% of D–T fusion energy leaves as 14.1 MeV neutrons that damage the
   first wall (dpa), must breed their own tritium in a blanket (TBR > 1), and dose the superconducting
   magnets — these set the reactor lifetime, not fuel burnup.

**NOT modeled:** radial profiles / 1½-D transport, MHD equilibrium & stability eigenmodes, disruptions
& runaway electrons, RF/NBI deposition physics, divertor detachment / scrape-off-layer, pedestal /
ELM dynamics, neoclassical tearing modes, current-drive efficiency profiles. Do not introduce these —
the limits above are imposed as boundaries, not simulated.

---

## 2. Quantity classification

A slider is valid **iff** it maps to a Driver Input (§2b). A KPI is valid **iff** it is a State
Variable (§2a) or Derived Diagnostic (§2c).

### 2a. Short-scale state variables (integrated by Radau; fixed index order — NEVER reorder)

Length **2**. `y = [W, n_He]`

| Idx | Symbol | Meaning | Units |
|---|---|---|---|
| 0 | W | Plasma thermal energy, `W = (3/2)(n_e + n_i)·T·V` | J |
| 1 | n_He | Helium-4 ash number density (fusion product accumulation) | m⁻³ |

Count check: thermal energy(1) + helium ash(1) = **2**. The tokamak 0D power balance is genuinely
low-dimensional (single volume-averaged temperature); density `n_e` is a **controlled flattop driver**
(§2b), held constant on the short scale — this is how ITER/SPARC operate (density feedback holds a set
line-average). Volume-averaged temperature `T = W / [(3/2)(n_e + n_i)V]` is **derived**, not integrated.
Ion/electron temperatures are taken equal (T_i = T_e = T) per the 0D single-temperature convention.

Long-scale nuclides/damage (`[T-17]`–`[T-20]`: neutron fluence, dpa, tritium inventory, magnet dose)
live on the **long scale** only (years); frozen on the short scale per the timescale table (§4), exactly
as PWR freezes materials on MICRO/MESO.

### 2b. Driver inputs → slider map

| Slider / event | Driver | Physical coupling |
|---|---|---|
| **Machine** (selector) | machine ∈ {ITER, SPARC} | Selects geometry (R, a, κ, δ), reference field/current ranges, wall area, magnet standoff. Default ITER. COMPARE overlays both. |
| Auxiliary heating P_aux (MW) | P_aux in [T-12] | External heating (NBI + RF). The Q denominator; P_aux → 0 at ignition. **Signature control.** |
| Plasma current Iₚ (MA) | Iₚ in [T-3],[T-5],[T-8] | Raises confinement (τ_E ∝ Iₚ^0.93) and the Greenwald limit; lowers q95 (disruption risk). |
| Toroidal field B_T (T) | B in [T-4],[T-5],[T-8] | Sets the Troyon β headroom and q95; weak direct confinement gain (τ_E ∝ B^0.15). |
| Density (Greenwald fraction f_G) | n_e = f_G·n_G [T-3] | Line-average density as a fraction of the Greenwald limit; drives fusion power (∝ n²) and τ_E (∝ n^0.41). |
| Confinement factor H₉₈ | H·τ_IPB98 [T-8] | H-mode quality multiplier on IPB98(y,2). H=1 is the standard-H-mode design point. |
| Impurity Z_eff | Z_eff in [T-9],[T-10] | Fuel dilution + bremsstrahlung; higher Z_eff radiates more and dilutes the D–T fuel. |
| Helium-ash confinement ratio ρ* = τ_He/τ_E | τ_He in [T-15] | How well ash is exhausted; poor exhaust accumulates He, dilutes fuel and radiates. |
| η_electric (efficiency KPI) | [T-16] | User-set thermal-to-electric conversion efficiency (balance-of-plant). |
| (Transient) P_aux step / ramp event | P_aux(t) | Heating step used to show the self-limiting burn approach to steady state. |

### 2c. Derived diagnostics (KPIs; not integrated)

Plasma volume & surface [T-1]; volume-averaged temperature T [T-2]; Greenwald limit & fraction f_G
[T-3]; Troyon β limit & normalized β_N, β fraction [T-4]; safety factor q95 [T-5]; D–T reactivity ⟨σv⟩
[T-6]; fusion / alpha / neutron power P_fus, P_α, P_n [T-7]; confinement time τ_E [T-8]; transport loss
P_loss [T-9]; bremsstrahlung P_brem [T-10]; radiated fraction f_rad; fusion gain **Q** and engineering
gain **Q_eng** [T-12],[T-16]; ignition margin f_ign = P_α/(P_loss+P_brem) [T-13]; **Lawson triple
product n·T·τ_E** [T-14]; net electric power P_e [T-16]; neutron first-wall loading Γ_n [T-17]; first-wall
dpa rate [T-18]; tritium breeding ratio TBR & inventory [T-19]; magnet neutron dose [T-20]; capacity
factor CF [T-16].

---

## 3. Reference design anchors — all live in `config.py`

**Machine geometry & operating point (per machine).** Values are the published reference discharges.

| Quantity | Symbol | ITER | SPARC | Source |
|---|---|---|---|---|
| Major radius | R₀ | 6.2 m | 1.85 m | S1, S7 |
| Minor radius | a | 2.0 m | 0.57 m | S1, S7 |
| Elongation | κ | 1.85 | 1.97 | S1, S7 |
| Triangularity (95% surface) | δ₉₅ | 0.33 | 0.40 | S1, S7 |
| Toroidal field (axis) | B₀ | 5.3 T | 12.2 T | S1, S7 |
| Plasma current | Iₚ | 15 MA | 8.7 MA | S1, S7 |
| Nominal aux. heating | P_aux,ref | 50 MW | 11 MW | S1, S7 |
| Target fusion gain | Q_ref | ≈ 10 | ≈ 11 | S1, S7 (validation) |
| Target fusion power | P_fus,ref | ≈ 500 MW | ≈ 140 MW | S1, S7 (validation) |
| Reference τ_E | τ_E,ref | ≈ 3.7 s | ≈ 0.77 s | S1, S7 (validation) |
| First-wall area (approx.) | A_wall | ≈ 680 m² | ≈ 60 m² | S8 (derived from geometry) |

**Universal physics constants (machine-independent).**

| Quantity | Symbol | Value | Source |
|---|---|---|---|
| D–T total fusion energy | E_DT | 17.59 MeV | S3 |
| Alpha (⁴He) birth energy | E_α | 3.52 MeV (0.2004·E_DT) | S3 |
| Neutron birth energy | E_n | 14.07 MeV (0.7996·E_DT) | S3 |
| IPB98(y,2) coefficient | C_98 | 0.0562 | S2 |
| IPB98(y,2) exponents | (αI,αB,αP,αn,αR,αM,ακ,αε) | (0.93, 0.15, −0.69, 0.41, 1.97, 0.19, 0.78, 0.58) | S2 |
| Effective ion mass (D–T) | M_i | 2.5 amu | S2 |
| Bremsstrahlung coefficient | C_brem | 5.35×10⁻³⁷ W·m³·keV^−½ | S6 |
| Troyon normalized-β limit | β_N,limit | 2.8 (%·m·T/MA) | S5 |
| Greenwald pre-factor | — | n_G[10²⁰ m⁻³] = Iₚ[MA]/(π a²[m²]) | S4 |
| Minimum safe q95 | q95_min | 2.0 (disruption boundary) | S5 |
| Alpha energy fraction to plasma | f_α = E_α/E_DT | 0.2004 | S3 |

**δ₉₅ convention.** `δ` is consumed **only** by q95 [T-5], whose shaping correction is
conventionally evaluated on the **95% flux surface**, so both machines carry δ₉₅ — not the
separatrix value. S1/S7 quote δ_sep = 0.485 (ITER) and 0.54 (SPARC); ITER's 0.33 was already
δ₉₅, and SPARC's entry is 0.40 for consistency. Feeding δ_sep = 0.54 into [T-5] over-drives its
δ²/δ³ terms and yields q95 = 3.95, outside the validation band below. κ is *not* affected — it is
the volume-average elongation used by [T-1] and [T-8].

**[CAL] notes.** (a) `A_wall` (first-wall area) is computed from the toroidal-shell geometry
[T-1] and trimmed to the published machine value. It is bounded below by the plasma surface area
(a first wall cannot be smaller than the plasma it encloses): ITER geometric ≈ 728 m² → 680 m²
(~7% trim); SPARC geometric ≈ 65 m² → 60 m² (same ~7% trim). (b) Helium-ash confinement `τ_He = ρ*·τ_E` with
default `ρ* = 5` (well-exhausted H-mode; adjustable). (c) `η_electric` default 0.40 is a hypothetical
balance-of-plant efficiency — **neither ITER nor SPARC produces net electricity**; a UI caption states
this, exactly as MSR does for its turbine-less η_thermal [M-15].

---

## 4. Timescale equation sets — never mix (mirrors PWR §5.2, MSR §4)

| Scale | Power balance | Fusion/ash | Damage / breeding |
|---|---|---|---|
| MICRO / MESO (0–100 s) | Full ODE [T-15] (W evolves; self-consistent τ_E) | Full ⟨σv⟩ [T-6], ash ODE | Frozen |
| DAILY / discharge (flat-top) | Steady state [T-15]=0 (root solve) | Equilibrium ash | Frozen |
| YEARLY (0–lifetime) | Steady operating point per year | Equilibrium | Aging ODEs [T-17]–[T-20] active |

Never call the full power-balance ODE at YEARLY scale. Never use the steady-state root solver to resolve
a MICRO/MESO transient. A tokamak "shot" is seconds–minutes; plant lifetime is neutron-fluence-limited
years — the two scales share physics form but never the same integrator, exactly as PWR/MSR.

---

## Part T — Tokamak physics equations

### T.1 Geometry & derived plasma quantities

**[T-1] Plasma volume & first-wall area (toroidal shell)**
```
V     = 2·π²·R₀·a²·κ                              [m³]   (elongated torus)
A_wall = 4·π²·R₀·a·√((1+κ²)/2)                     [m²]   (revolved elliptical surface, trimmed [CAL])
```
`V` sets every power **density → total power** conversion; `A_wall` sets the neutron wall loading [T-17].

**[T-2] Volume-averaged temperature (state → KPI)**
```
T = W / [ (3/2)·(n_e + n_i)·V ]                    [keV]  (single-temperature 0D; T_i = T_e = T)
```
`n_i = n_DT + n_He + n_imp` is the total ion density from quasineutrality [T-9]. Inverse of `W = (3/2)(n_e+n_i)T V`.

### T.2 Operational limits (diagnostic boundaries — imposed, not solved)

**[T-3] Greenwald density limit & fraction**
```
n_G   = Iₚ / (π·a²)              [10²⁰ m⁻³]  (Iₚ in MA, a in m)      → SI: n_G,SI = n_G·10²⁰ [m⁻³]
n_e   = f_G · n_G,SI            (density driver; f_G = Greenwald fraction, slider 0–1.2)
f_G   = n_e / n_G,SI            (KPI; f_G > 1 ⇒ disruption risk)
```

**[T-4] Troyon normalized-β limit**
```
β      = ⟨p⟩ / (B₀²/2μ₀) ,   ⟨p⟩ = (n_e+n_i)·T   (volume-averaged total pressure)   [T-2 units → Pa]
β_N    = β[%] · a[m]·B₀[T] / Iₚ[MA]                (normalized β; KPI)
β_max  = β_N,limit · Iₚ / (a·B₀)   [%]             (Troyon limit)
f_β    = β[%] / β_max              (KPI; f_β > 1 ⇒ pressure-driven MHD disruption)
```

**[T-5] Safety factor q95 (cylindrical estimate with shaping)**
```
q95 = (5·a²·B₀ / (R₀·Iₚ)) · [ (1 + κ²·(1 + 2δ² − 1.2δ³)) / 2 ]        (a[m], B₀[T], R₀[m], Iₚ[MA])
```
`q95 ≥ q95_min (=2)` for stable operation; lowering Iₚ raises q95 (safer, less confinement) and vice
versa. **Validation:** ITER ⇒ q95 ≈ 3.0; SPARC ⇒ q95 ≈ 3.4–3.9.

### T.3 Fusion power

**[T-6] D–T thermal reactivity (Bosch–Hale)**
```
⟨σv⟩_DT(T) = sigma_v_dt_si(T)     [m³/s]     (reuse physics/helion/reactivity.sigma_v_dt_si, S3)
```
Do **not** re-derive Bosch–Hale; reuse the validated Helion implementation ([H-12] ≡ S3).

**[T-7] Fusion, alpha, and neutron power**
```
n_DT = f_DT · n_e ;   n_D = n_T = n_DT / 2         (50:50 D–T; dilution f_DT from [T-9])
P_fus = (n_D·n_T)·⟨σv⟩_DT(T)·E_DT·V   = (n_DT²/4)·⟨σv⟩_DT·E_DT·V     [W]
P_α   = f_α · P_fus                    (0.2004·P_fus; alphas confined → heat the plasma)
P_n   = (1 − f_α) · P_fus              (0.7996·P_fus; 14 MeV neutrons escape to the wall)
```

### T.4 Confinement

**[T-8] Energy confinement time — IPB98(y,2) ELMy H-mode scaling**
```
τ_E = H₉₈ · C_98 · Iₚ^0.93 · B₀^0.15 · P_heat^−0.69 · n₁₉^0.41 · R₀^1.97 · M_i^0.19 · κ^0.78 · ε^0.58   [s]
      (Iₚ[MA], B₀[T], P_heat[MW], n₁₉ = n_e/10¹⁹ [m⁻³], R₀[m], M_i[amu], κ, ε = a/R₀)
```
`P_heat` = net heating power crossing the plasma (the loss power) = `P_aux + P_α − P_brem`, floored at a
small positive value. τ_E depends on P_heat which depends on τ_E — this **self-consistency is resolved
inside the ODE/root-solve** each evaluation and is the source of the power-degradation self-limiting
behavior. **Validation:** ITER ⇒ τ_E ≈ 3.7 s (accept 3.0–4.3) at H₉₈ = 1.

### T.5 Loss channels

**[T-9] Fuel dilution & quasineutrality**
```
Quasineutrality:  n_e = n_DT + 2·n_He + Z_imp·n_imp
Z_eff definition: Z_eff = (n_DT + 4·n_He + Z_imp²·n_imp) / n_e
Solve the two relations for (n_imp, n_DT) given (n_e, n_He, Z_eff, Z_imp):
    n_imp = n_e·(Z_eff − 1 − 2·(n_He/n_e)·(Z_He−1... )) / (Z_imp² − Z_imp)     [see module; Z_He=2]
    n_DT  = n_e − 2·n_He − Z_imp·n_imp ;   f_DT = n_DT / n_e
```
Helium ash (Z=2) and a lumped impurity (default carbon/tungsten proxy `Z_imp`) both dilute the D–T fuel
and raise Z_eff. `f_DT < 1` reduces P_fus quadratically — an intrinsic burn-limiting effect.

**[T-10] Bremsstrahlung radiation**
```
P_brem = C_brem · Z_eff · n_e² · √T · V           [W]   (n_e[m⁻³], T[keV], C_brem = 5.35e-37)
```
Electron free-free radiation; the dominant core radiation sink at reactor temperatures. Scales with
Z_eff and n² — the reason high density / high impurity content quenches the burn.

**[T-11] Transport (conduction/convection) loss**
```
P_loss = W / τ_E                                   [W]
```
The confinement loss; the term the IPB98 scaling [T-8] governs.

### T.6 Power balance, gain & Lawson

**[T-12] Fusion gain**
```
Q = P_fus / P_aux            (P_aux > 0);   Q → ∞ as P_aux → 0 at ignition
```

**[T-13] Ignition margin**
```
f_ign = P_α / (P_loss + P_brem)         (f_ign ≥ 1 ⇒ alpha self-heating sustains the plasma → ignited)
```

**[T-14] Lawson triple product**
```
Λ = n_e · T · τ_E              [keV·s·m⁻³]   (D–T ignition ≈ 3×10²¹; POPCON headline KPI)
```

**[T-15] Short-scale plasma power balance & ash (the ODE; MICRO/MESO)**
```
[T-15a] dW/dt    = P_aux(t) + P_α − P_brem − P_loss
                 = P_aux(t) + f_α·P_fus − P_brem − W/τ_E
[T-15b] dn_He/dt = R_fus − n_He/τ_He ,   R_fus = (n_DT²/4)·⟨σv⟩_DT      [m⁻³·s⁻¹] ,  τ_He = ρ*·τ_E
```
`R_fus` is the volumetric fusion (=alpha production) rate; each D–T reaction makes one ⁴He. `τ_He` is
the ash particle-confinement time. Steady state (`dW/dt = dn_He/dt = 0`) defines the flat-top operating
point solved on the DAILY scale. **Validation A5:** a P_aux step drives W up until the power-degraded τ_E
[T-8] balances the heating — the burn self-limits (no thermal runaway for sub-ignited points); `sol.success`.

### T.7 Balance-of-plant & lifetime

**[T-16] Net electric power, engineering gain & capacity factor**
```
P_brem_lost = f_brem_lost · P_brem                (f_brem_lost = BREM_LOST_FRAC_TOK, default 0)
P_thermal   = P_fus + P_aux − P_brem_lost         (fusion + injected heating recovered as heat)
P_electric  = η_electric · P_thermal              (η_electric = user slider, default 0.40)
P_recirc    = P_aux / η_aux                        (wall-plug power to run the heating; η_aux ≈ 0.4 [CAL])
Q_eng       = P_electric / P_recirc                (engineering gain; > 1 ⇒ net electricity)
CF          = availability × (uptime fraction)     (capacity factor KPI)
```
**`P_brem_lost` is not `P_brem`.** Bremsstrahlung [T-10] is a sink for the **plasma** — [T-15]
subtracts it in full — but not for the **plant**: the radiation is absorbed by the enclosing first
wall and reaches the coolant like any other heat. Hence `f_brem_lost = 0` by default; only
radiation escaping uncooled ports/gaps would be lost. Subtracting the whole of `P_brem` here
double-counts it and understates `P_electric` by ~5%.
**Note:** neither ITER nor SPARC generates net electricity; `η_electric`, `η_aux`, and P_electric are a
*hypothetical* commercial power-cycle overlay, captioned as a user assumption (as MSR [M-15] does).

**[T-17] First-wall neutron loading (long scale)**
```
Γ_n = P_n / A_wall                                 [MW/m²]   (14 MeV neutron wall flux)
Φ_n(t) = ∫ Γ_n dt                                  [MW·yr/m²]  (accumulated first-wall fluence)
```

**[T-18] First-wall displacement damage (long scale)**
```
d(dpa)/dt = k_dpa · Γ_n                             (dpa per full-power-year per MW/m² ≈ 10, [CAL] S8)
replacement / life limit when dpa ≥ DPA_LIMIT       (structural steel ≈ 150–200 dpa)
```

**[T-19] Tritium breeding ratio & inventory (long scale)**
```
TBR = (tritium bred in blanket) / (tritium burned)   (self-sufficiency requires TBR ≥ 1.05 [CAL] S8)
dT₂/dt = (TBR − 1)·(burn rate) − λ_T·T₂              (net tritium inventory; λ_T = ln2/12.3 yr decay)
burn rate = P_fus / E_DT                              (D–T reactions per second → tritium consumed)
```

**[T-20] Superconducting-magnet neutron dose (long scale)**
```
dD_mag/dt = Γ_n · exp(−t_blanket / λ_att) · k_mag    (attenuated fast-neutron fluence at the TF coil)
life / insulation limit when D_mag ≥ D_MAG_LIMIT      (HTS/insulator ≈ 10¹⁹–10²³ n/m², [CAL] S8)
```
Neutron damage to the first wall (dpa [T-18]), tritium self-sufficiency [T-19], and magnet dose [T-20]
— **not fuel burnup** — set the tokamak reactor lifetime. This is the fusion analog of PWR RPV
embrittlement [I.4.1]; reuse the project 3-term finite-irradiation decay-heat correlation
for the post-shutdown / disruption thermal transient.

---

## 8. Calibration anchors (regression targets)

| # | Target | Value | From |
|---|---|---|---|
| A1 | ITER steady-state fusion power at reference point | ≈ 500 MW (accept 400–600) | S1 / [T-15] |
| A2 | ITER fusion gain Q at P_aux = 50 MW, H₉₈ = 1 | ≈ 10 (accept 8–12) | S1 / [T-12] |
| A3 | ITER energy confinement time τ_E | ≈ 3.7 s (accept 3.0–4.3) | S1,S2 / [T-8] |
| A4 | ITER safety factor q95 | ≈ 3.0 (accept 2.7–3.4) | S5 / [T-5] |
| A5 | Self-limiting burn: P_aux step → W settles, no runaway (sub-ignited) | dW/dt → 0, τ_E degrades with P | [T-8],[T-15] |
| A6 | SPARC fusion gain Q at reference point | ≈ 11 (accept 8–14) | S7 / [T-12] |
| A7 | SPARC fusion power | ≈ 140 MW (accept 100–180) | S7 / [T-15] |
| A8 | Greenwald density limit at ITER | n_G ≈ 1.2×10²⁰ m⁻³ (Iₚ/πa²) | S4 / [T-3] |
| A9 | Troyon β limit sanity | β_N,operating < 2.8 at reference points | S5 / [T-4] |
| A10 | Bremsstrahlung ≪ transport loss at reference T | P_brem/P_loss < 0.5 (ITER, Z_eff≈1.7) | S6 / [T-10] |
| A11 | Ignition margin ordering | f_ign(ITER) < 1 < f_ign(pure-ignition point) | [T-13] |
| A12 | First-wall neutron loading (ITER) | Γ_n ≈ 0.5–0.8 MW/m² | S8 / [T-17] |
| A13 | Tritium self-sufficiency requires TBR ≥ 1.05 | inventory grows iff TBR>1 | S8 / [T-19] |

---

## 9. Gated build order (do not write Step N+1 until Step N's gate test passes)

| Step | Scope | Modules | Gate test |
|---|---|---|---|
| **T0** | Constants + state vector + machine registry | `config.py` TOKAMAK block, `physics/tokamak/state.py`, `machines.py` | State indices import; all constants present; length-2 layout asserted; ITER/SPARC registries load |
| **T1** | Geometry & derived quantities | `geometry.py` [T-1],[T-2] | ITER V ≈ 830–900 m³; A_wall ≈ 680 m²; T-from-W round-trips |
| **T2** | Operational limits | `limits.py` [T-3],[T-4],[T-5] | **A4:** ITER q95 ≈ 3.0; **A8:** n_G ≈ 1.2e20; Troyon/Greenwald fractions computed |
| **T3** | Fusion power | `fusion.py` [T-6],[T-7] | ⟨σv⟩_DT matches Bosch-Hale; P_α + P_n = P_fus; f_α = 0.2004 |
| **T4** | Confinement scaling | `confinement.py` [T-8] | **A3:** ITER τ_E ≈ 3.7 s at H=1, reference P/n; monotonic in Iₚ,B,n |
| **T5** | Loss channels | `losses.py` [T-9],[T-10],[T-11] | **A10:** P_brem/P_loss < 0.5; quasineutrality/dilution consistent; f_DT ≤ 1 |
| **T6** | Power balance, gain, Lawson | `power_balance.py` [T-12],[T-13],[T-14] | Q, f_ign, Λ computed; self-consistent τ_E(P_heat) fixed point converges |
| **T7** | Short-scale coupled solve | `solvers/tokamak_short.py` [T-15] | **A5:** P_aux step → self-limiting settle; `sol.success`; Radau rtol/atol |
| **T8** | Steady-state operating-point solver | `solvers/tokamak_short.py::solve_operating_point` | **A1/A2/A6/A7:** ITER Q≈10/500 MW, SPARC Q≈11/140 MW |
| **T9** | Balance-of-plant | `plant.py` [T-16] | Q_eng, P_electric, CF sane; captions flag hypothetical η |
| **T10** | Long-scale lifetime | `lifetime.py` [T-17]–[T-20]; `solvers/tokamak_long.py` | **A12/A13:** Γ_n ≈ 0.5–0.8 MW/m²; TBR>1 ⇒ inventory grows; dpa/magnet-dose monotone |

UI (Phase 3) begins only after T10's gate passes. ITER is the default machine; SPARC must reuse the
identical equation set (only per-machine constants change), and COMPARE overlays both.

---

## 10. Invariants (assert in tests, mirrors PWR/MSR)

- **INV-T1:** No reactivity ρ, no delayed neutrons, no critical mass anywhere in `physics/tokamak/`
  (magnetic confinement, not neutron multiplication).
- **INV-T2:** Power balance closes — at steady state `P_aux + P_α = P_brem + P_loss` exactly.
- **INV-T3:** τ_E is strictly decreasing in P_heat (power degradation, exponent −0.69 < 0) — the
  self-limiting mechanism.
- **INV-T4:** P_α + P_n = P_fus, and f_α = E_α/E_DT is a pure constant (energy conservation).
- **INV-T5:** f_DT ≤ 1 and n_DT ≥ 0 always (dilution can only remove fuel); f_DT = 1 iff n_He = n_imp = 0.
- **INV-T6:** Bremsstrahlung is a sink only (P_brem ≥ 0); never a source.
- **INV-T7:** Helium ash removal = 0 only if τ_He → ∞; ash source R_fus ≥ 0; n_He ≥ 0.
- **INV-T8:** All ODE solves use Radau (rtol=1e-6, atol=1e-9); check `sol.success`, raise on failure.
- **INV-T9:** Q → ∞ (or capped sentinel) as P_aux → 0; Q is finite and positive for P_aux > 0.
- **INV-T10:** COMPARE mode leaves each machine's single-machine results byte-identical (machine
  constants are the only difference).
