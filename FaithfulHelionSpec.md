# Helion FRC Module — Engineering Specification (Phase 2)

> **STATUS (Phase F, 2026-12-16):** the **0D physics build steps 0–7 and 10 are live** in `physics/helion/` and drive the single-pulse Faithful ledger. **Step 8 (UI reconciliation) is live** as the five-beat panel + three Exploration levers (L1 η_recover, L3 T_i/T_e, η_circuit; `HelionTwoModeSpec.md`). **Step 9 (Modes B multi-pulse & C lifetime/breeding) was deleted in Phase F** — its equations are specified here but not implemented or reachable. Some Step 1–10 gate reference implementations (`compression.py` — a **non-live** reference never cross-checked against the live pulse — `calibration.py`, …) are retained for their tests only; see `tests/test_phase_f_cleanup.py::_GATES`. The legacy `helion/` package named below was excised in Phase 1.

*Reduced-order (0D, single-node, volume-averaged) D-He³ field-reversed-configuration model. Physically faithful within the 0D adiabatic-compression framework; not a full-MHD simulation. Every equation is labeled `[H-n]`; every docstring in `physics/helion/` cites the label it implements. No magic numbers outside `config.py`.*

**Code path:** The canonical location for all new Helion physics modules is **`physics/helion/`**, consistent with the PWR module at **`physics/pwr/`**. Do not place new code in `helion/physics/` or anywhere inside the legacy `helion/` package.

**Legacy note:** The existing `helion/` package implements a prior spec and is not a reference for this implementation. Treat it as legacy.

### Spec hierarchy (June 2026)

| Document | Scope |
|---|---|
| **`FaithfulHelionSpec.md` (this file)** | `[H-n]` governing equations, state vector (§2a), driver map (§2b), KPI map (§2c), 10-step physics build (§9), calibration anchors (§8). **Authoritative for all physics in `physics/helion/`.** |
| **`HelionTwoModeSpec.md`** | Faithful vs Exploration **fidelity modes**, exploration levers L1–L4, UI presentation, disclaimers, and build gates. **Authoritative for UI/fidelity/parameterization.** Does **not** redefine any `[H-n]` equation. |
| **`HELION_IMPLEMENTATION_PLAN.md`** | Phased agent prompts; defers to both specs above. |

**Agent rule:** Implement `[H-n]` math from this file only. Implement mode selectors, lever cards, approach curves, and honest-framing copy from **`HelionTwoModeSpec.md`**. The current codebase still uses legacy profile names `polaris` / `experimental` — see `HelionTwoModeSpec.md` §6.1 for the migration map to `faithful` / `exploration`.

---

## 0. Primary References (the spec is built from these)

| # | Reference | Used for |
|---|---|---|
| R1 | Kirtley & Milroy, *Fundamental Scaling of Adiabatic Compression of FRC Thermonuclear Fusion Plasmas*, J. Fusion Energy (2023) 42:30 | Overall 0D Helion model structure; rigid-rotor profile; T_i≠T_e uniform; ≤11% MHD agreement |
| R2 | Spencer, Tuszewski & Linford, *Adiabatic compression of elongated field-reversed configurations*, Phys. Fluids 26(6), 1564 (1983) | Adiabatic compression scaling laws [H-6] |
| R3 | Bosch & Hale, *Improved formulas for fusion cross-sections and thermal reactivities*, Nucl. Fusion 32(4), 611 (1992) + 1993 erratum | Fusion reactivity [H-12] |
| R4 | NRL Plasma Formulary (current ed.), "Collisions and Transport" | Equipartition [H-9], Coulomb log |
| R5 | Wesson, *Tokamaks* (radiation chapter) | Bremsstrahlung [H-10] |
| R6 | Tuszewski, *Field reversed configurations*, Nucl. Fusion 28, 2033 (1988) | Equilibrium relations [H-2],[H-3]; stability proxies [H-16] |
| R7a | Lackner, Burhenn, Fietz, v. Müller, Ball, *Comments on the Paper "Fundamental Scaling…"*, J. Fusion Energy (2026) 45:12 | **Critique:** ion→electron equipartition erodes the assumed high T_i/T_e — the contested crux of the gain case |
| R7b | Nicolas, Goupil, Herbert, Ball, *The Challenge for Adiabatically Heated FRC Based D-³He Fusion*, J. Fusion Energy (2026) 45:24 | **Critique:** elongated thermodynamic cycle; τ_E > 10 ms required for B < 25 T; most magnetic energy goes to the vacuum field, not the plasma |
| R7c | Slough et al., *(adiabatically compressed FRC D-³He gain analysis)*, Nucl. Fusion 65:106019 (2025); corrected Nucl. Fusion 66:029501 (2026) | **Defense:** gain ~10 for the pulsed adiabatic-compression FRC cycle; the pro-device position contested by R7a/R7b |

All values below are transcribed/derived from R1–R6 and R7a–R7c. The model is "physically faithful within the rigid-rotor, volume-averaged 0D framework," accurate to ~11% vs. full 2D MHD (R1). Proprietary device numbers (η_DEC, capacitor energy) are fixed constants with UI disclaimers — they are *defined as inputs*, not holes.

### Live scientific debate (read before trusting any gain number)

The **T_i/T_e ≈ 10** assumption is the **contested crux** of the whole adiabatic-compression D-³He gain case — the gain figure is load-bearing on it, so it is where the literature actively disagrees:

- **Critique (R7a, Lackner et al.):** classical ion→electron equipartition *erodes* a high T_i/T_e — the ratio is a decaying transient, not a fixed point, so a sustained ≈10 cannot simply be assumed.
- **Critique (R7b, Nicolas et al.):** the elongated thermodynamic cycle needs τ_E > 10 ms for B < 25 T, and most of the stored magnetic energy ends up in the vacuum field rather than coupled to the plasma.
- **Defense (R7c, Slough et al.):** the pulsed cycle *completes faster than equipartition* (τ_pulse ≪ τ_ei), so the ratio survives the burn and gain ~10 stands. This mirrors **Helion's own public rebuttal** (see Helion's Polaris FAQ): the burn finishes before e-i coupling drains the ion temperature.

This spec stays neutral and **shows the dispute rather than picking a side**: it surfaces T_i/T_e(t) and the equipartition vs. pulse timescales (τ_ei vs. τ_pulse) as live diagnostics (§7). At **burn density** the faithful 0D model independently reproduces the Lackner-side collapse (τ_eq ~ µs ≪ t_hold; ratio → ~2.7) — see §3.4 Correction and `HelionTwoModeSpec.md` §2.

**UI framing** (how Q_eng is presented, Exploration levers, "approach toward 1" charts) lives in **`HelionTwoModeSpec.md`**, not here. This file defines Q_eng computation ([H-15]) only; it does not prescribe net-electricity marketing claims. Q_eng and Q_sci (§3.9) are model-internal ratios computed from the energy ledger.

---

## 1. Modeling Philosophy & 0D Boundary

| Principle | Consequence |
|---|---|
| 0D, single node, volume-averaged | Plasma = one set of volume-averaged numbers; rigid-rotor profile (R1) justifies the averaging to ~11%. |
| Obey conservation laws exactly | Particle, flux, and energy balance close to machine precision. |
| Parameterize what 0D can't resolve | Tilt/rotational MHD stability, merge geometry, edge profile → empirical scalings or stability *proxies* (Section 4, [H-16]), each named. |
| Two temperatures, never one | T_i and T_e are separate state variables. R1 establishes both are spatially uniform but **unequal** in a high-beta FRC. |

**NOT modeled** (carried from project scope): MHD stability *dynamics*, kinetic ion orbit effects, 2D/3D profiles, neutron transport, detailed coil-circuit dynamics beyond an energy budget, plasma chemistry (a D-He³ plasma has none of consequence — do not introduce any).

---

## 2. Quantity Classification

A slider is valid **iff** it maps to a Driver Input (2b). A KPI is valid **iff** it is a State Variable (2a) or Derived Diagnostic (2c). This is the audit that tells you whether your current UI is sound — run it at Step 8.

### 2a. State Variables (integrated by Radau; fixed index order — NEVER reorder)

| Idx | Symbol | Meaning | Units |
|---|---|---|---|
| 0 | n_D | Deuterium number density | m⁻³ |
| 1 | n_He3 | Helium-3 number density | m⁻³ |
| 2 | n_T | Tritium number density (D-D bred; ≈0 until burn) | m⁻³ |
| 3 | T_i | Ion temperature | keV |
| 4 | T_e | Electron temperature | keV |
| 5 | r_s | Separatrix radius | m |
| 6 | l_s | Separatrix length | m |
| 7 | psi_p | Trapped poloidal flux | Wb |
| 8 | E_fus_cum | Cumulative fusion energy released | J |
| 9 | N_n_cum | Cumulative neutron count | — |
| 10 | N_T_cum | Cumulative tritium produced | — |

Derived (NOT integrated): n_e by quasineutrality [H-1]; elongation E = l_s/(2·r_s).

### 2b. Driver Inputs → Slider Map

| Slider | Driver | Physical coupling |
|---|---|---|
| Fill density | n_0 | Initial densities; sets conserved N |
| Magnet strength | B_w,peak | Peak compression field → [H-6] |
| Pulse speed | v_merge | Supersonic-merge ion heating: kT_i,0 ≈ ⅓ m_i v_merge² (merge KE thermalizes to ions) |
| Pulse offset | f_merge ∈ (0,1] | Asymmetric firing → merge-symmetry **efficiency factor** on T_i,0 and T_i/T_e split. **0D caveat — see §7.** |
| Compression hold | t_hold | Duration B_w held at peak (burn window); bounded by τ_E |
| (Mode B) N pulses | N_pulses | = capacitor cycle count (lifetime limiter) |
| (Mode B) rep rate | f_rep | Pulse cadence |
| (Mode C) duration | t_years | Lifetime-view run length |

### 2c. Derived Diagnostics → KPI Map

n_e · ⟨β⟩ · x_s · ρ_i · τ_N · τ_E · P_fus · P_brem · P_trans · P_ei · Lawson triple product n_i·T_i·τ_E · charged/neutron energy split · s* and elongation (stability proxies) · Q_sci · **Q_eng (headline)** · neutrons/s · tritium/pulse.

### 2d. Fixed / Proprietary Constants (→ `config.py`, never user-editable)

| Constant | Symbol | Status |
|---|---|---|
| Capacitor input energy/pulse | E_cap | Device-rated; fixed |
| Direct-energy-conversion efficiency | η_DEC | **Proprietary; fixed + UI disclaimer** |
| Pre-heat temperature | T_preheat | Fixed |
| Wall/coil radius | r_w | Device geometry (public estimate; disclaimer) |
| Fuel mix | 50/50 D:He³ | Locked, not user-selectable |

---

## 3. Governing Equations (all filled, all validated)

Convention: temperatures in keV (converted to joules only inside rate kernels: 1 keV = 1.602176×10⁻¹⁶ J). Densities m⁻³. Reactivity ⟨σv⟩ from [H-12] returns cm³/s → multiply by 10⁻⁶ for m³/s. Positive ρ-style sign conventions documented at each use.

### 3.1 Equilibrium constraints (algebraic, every step)

**[H-1] Quasineutrality** (R6)
n_e = Z_D·n_D + Z_He3·n_He3 + Z_T·n_T = n_D + 2·n_He3 + n_T

**[H-2] Average-beta / axial force balance** (R1, R6 — derived from axial+radial force balance)
⟨β⟩ = 1 − x_s² / 2 ,   x_s = r_s / r_w ,   0 < x_s < 1
*Volume-averaged β over the midplane within the separatrix. As compression raises B_w and shrinks x_s, ⟨β⟩ → 1.*

**[H-3] Separatrix–axis relation** (R6)
r_s = √2 · r_o   (r_o = field-null / O-point radius)

**[H-4] High-beta radial pressure balance** (R1, R6) — the backbone tying B, n, T
Peak (at field null, β=1):  p_m = n_m·k_B·(T_i + T_e) = B_w² / (2·μ₀)
Volume-averaged:           ⟨p⟩ = ⟨β⟩ · B_w² / (2·μ₀) = n̄_i·k_B·T_i + n̄_e·k_B·T_e
*If B_w, n, and T ever float independently of this relation, it is a bug.*

### 3.2 Adiabatic compression (R2 — Spencer–Tuszewski–Linford)

**[H-5] Conserved quantities during compression** (compression faster than loss timescales)
1. Particle inventory:  N = n̄·V = const
2. Poloidal flux:        ψ_p = const   (compression ≪ resistive flux-decay time)
3. Adiabatic invariant:  p·Vᵞ = const,  γ = 5/3
where total separatrix energy E = ∫(p/(γ−1) + B²/2μ₀)dV and adiabatic work dE = dW = F_r·dr + F_z·dz (R2).

**[H-6] Adiabatic temperature scaling (headline, experimentally validated)**
T ∝ B_w^(4/5)
*This is the Spencer scaling, confirmed experimentally (electron and ion heating consistent with B⁴ᐟ⁵ during FRC magnetic compression). NOTE: a naïve flux-conservation estimate (r_s ∝ B_w^−½, n ∝ B_w^{3/2}, T ∝ n^{2/3} ∝ B_w) gives exponent 1, which is WRONG for an FRC — the 4/5 exponent reflects FRC-specific geometry and is the value to use. Transcribe the full {n, r_s, l_s, ⟨β⟩} exponent set from R2 Table for completeness; the load-bearing one is T ∝ B_w⁴ᐟ⁵.*
Implementation: drive B_w(t); update geometry from [H-5] (N, ψ_p const) + [H-2]; obtain compression heating either (a) explicitly via the work term P_comp = −p·(dV/dt)/V in the energy ODEs [H-7]/[H-8] **(preferred — closes energy balance)**, or (b) by applying [H-6] directly. Validate (a) reproduces (b) and the B⁴ᐟ⁵ law to <1% with losses off (Step 2 gate).

### 3.3 Energy balance (the core ODEs)

**[H-7] Ion energy:**
d/dt( (3/2)·n_i·k_B·T_i ) = P_comp,i − P_ei − P_trans,i + P_fus,i
**[H-8] Electron energy:**
d/dt( (3/2)·n_e·k_B·T_e ) = P_comp,e + P_ei − P_brem − P_trans,e + P_fus,e

- P_comp = −p·(dV/dt)/V per species (compression work; sign: heating when dV<0)
- P_ei = ion→electron equipartition [H-9]
- P_brem = Bremsstrahlung, electron channel only [H-10]
- P_trans,α = (3/2)·n_α·k_B·T_α / τ_E  (transport energy carriage [H-11])
- P_fus,i / P_fus,e = charged-fusion-product power partitioned to ions/electrons. Default split: deposit charged products to ions, redistribute to electrons via equipartition. (Refine with a slowing-down split later if desired.)

### 3.4 Ion–electron equipartition (R4 — NRL Formulary)

**[H-9]** Energy equilibration collision rate (NRL mixed units: masses in g, T in eV, n in cm⁻³, λ = Coulomb log → rate in s⁻¹):
ν_ε^{ie} = 1.8×10⁻¹⁹ · (m_e·m_i)^½ · Z_i² · n_i · λ_ei / (m_e·T_i + m_i·T_e)^{3/2}
Power density (SI, returns W/m³ with n in m⁻³, T in keV→J):
P_ei = (3/2) · n_e · k_B · (T_i − T_e) · ν_ε^{ie}
Coulomb log (electron-ion, NRL): λ_ei ≈ 24 − ln(√(n_e[cm⁻³]) / T_e[eV])  for T_e ≳ 10 eV.
**Implementation gotcha (not a hole):** NRL is mixed cgs-eV. Convert consistently and unit-test the rate against the validation anchor below.
*Physical role:* at FRC densities (10²¹–10²³ m⁻³) the e-i equipartition time is **1–100 ms — far longer than the µs–ms pulse (R1)**. This is *why* T_i/T_e stays high (~10): equipartition is a slow drain on the ratio, not a fast equilibrator. Do not treat T_i=T_e. (The high ratio is the load-bearing assumption of the Helion gain case and is the point contested by Lackner et al. (R7a) — so surface T_i/T_e as a live diagnostic.)

> **Correction (2026-06) — the slow-equipartition justification is density-scoped, and does NOT hold at burn:** [H-9] is correct and unchanged. But ν_ε^{ie} ∝ n_i, so the equipartition time is *density-dependent*, and the "1–100 ms ≫ pulse" claim above is only true at **pre-compression density (n_i ~ 10¹⁹–10²¹ m⁻³)**. At the **compressed burn density the model actually burns at (n_e ~ 10²³ m⁻³)** the same [H-9] gives **τ_eq ~ µs**, *shorter* than the burn hold (t_hold ~ 4×10⁻⁵ s ≈ one τ_E). Consequence, verified in the 0D model: seeding the exact §8 Trenta end-state (T_i/T_e = 8 keV / 1 keV) and holding burn collapses the ratio to **~2.75 within one t_hold** — i.e. the published high ratio is **not a fixed point of, and is not sustained by, classical e-i coupling at burn density**. Sustaining the load-bearing 8–10:1 ratio would require a mechanism *outside this 0D framework's scope* (continuous ion heating, sub-τ_eq burn, or anomalous electron transport). This **independently reproduces the Lackner-side of the contested R7a/R7b dispute** and is consistent with the §6 [H-9] confidence ("Med; ratio contested R7a"). **Framing bound:** this is a limitation of the 0D framework (which omits MHD/kinetic/profile physics by design, §1) and a reproduction of a published controversy — **NOT** a claim about whether the real device works.

### 3.5 Bremsstrahlung (R5 — Wesson)

**[H-10]**  P_brem = 5.35×10⁻³⁷ · Z_eff · n_e² · √(T_e[keV])   [W·m⁻³],  n_e in m⁻³
Z_eff = Σ_i n_i·Z_i² / Σ_i n_i·Z_i .  For 50/50 D:He³ → Z_eff = (1+4)/(1+2) = 5/3 ≈ 1.67.
*Expect this to be a dominant loss at D-He³ conditions. Note the favorable interplay: because brem ∝ √T_e and T_e ≪ T_i, the high T_i/T_e ratio suppresses radiation while preserving the ion-driven fusion rate — a core reason high-beta D-He³ works. Optional later refinement: add cyclotron/synchrotron at high B_w.*

### 3.6 Confinement & transport (R1, R2 — empirical LSX scaling)

**[H-11]**  τ_N = C_τ · r_s² / ρ_i ,   τ_E ≈ τ_φ ≈ τ_N   (FRC energy confinement is particle-loss-dominated)
where ρ_i = √(2·m_i·k_B·T_i) / (q·B_w)  (thermal-deuteron gyroradius in the external field).
Particle loss:  dN/dt = −N / τ_N .  Energy loss term feeds P_trans,α in [H-7]/[H-8].
*Fusion adds energy but not particles, so it does NOT extend the pulse — τ_E tracks particle loss (R7b).*

**[H-11a] Calibration of C_τ (worked, from Trenta anchor):**
Trenta end-state: r_s ≈ 0.06 m, B_w ≈ 8 T, T_i ≈ 8 keV, τ_E ≈ 4×10⁻⁵ s.
ρ_i = √(2·3.344e-27·8·1.602e-16) / (1.602e-19·8) ≈ 2.29×10⁻³ m.
C_τ = τ_E·ρ_i / r_s² = (4×10⁻⁵ · 2.29×10⁻³) / (0.06²) ≈ **2.5×10⁻⁵ s·m⁻¹**.
*Pin C_τ here, then verify against a second anchor (e.g., earlier-gen device) before trusting it. Flag: value depends on whether ρ_i uses thermal vs. mean-energy speed and r_s vs. r_o — fix the definition in code and recompute once.*

### 3.7 Fusion reactivity (R3 — Bosch-Hale, full coefficients)

**[H-12]** With T in keV:
B_G = π·α·Z₁·Z₂·√(2·m_r·c²)   [keV^½]   (α = 1/137.036)
θ = T / [ 1 − T·(C₂ + T·(C₄ + T·C₆)) / (1 + T·(C₃ + T·(C₅ + T·C₇))) ]
ξ = (B_G² / (4·θ))^{1/3}
⟨σv⟩ = C₁ · θ · √( ξ / (m_r·c²·T³) ) · exp(−3·ξ)   [cm³/s]   → ×10⁻⁶ for m³/s

Coefficients (R3, Table; validated):

| Coeff | D(d,n)³He | D(d,p)T | ³He(d,p)⁴He |
|---|---|---|---|
| C₁ | 5.43360×10⁻¹² | 5.65718×10⁻¹² | 5.51036×10⁻¹⁰ |
| C₂ | 5.85778×10⁻³ | 3.41267×10⁻³ | 6.41918×10⁻³ |
| C₃ | 7.68222×10⁻³ | 1.99167×10⁻³ | −2.02896×10⁻³ |
| C₄ | 0.0 | 0.0 | −1.91080×10⁻⁵ |
| C₅ | −2.96400×10⁻⁶ | 1.05060×10⁻⁵ | 1.35776×10⁻⁴ |
| C₆ | 0.0 | 0.0 | 0.0 |
| C₇ | 0.0 | 0.0 | 0.0 |
| m_r·c² (keV) | 937814 | 937814 | 1124572 |
| B_G (keV^½) | 31.3970 | 31.3970 | 68.7508 |
| Valid range (keV) | 0.2–100 | 0.2–100 | 0.5–190 |

**Validation table (⟨σv⟩ in cm³/s — Step 4 gate; must match within R-matrix tolerance):**

| T (keV) | D(d,n)³He | D(d,p)T | DD total | ³He(d,p)⁴He |
|---|---|---|---|---|
| 10 | 6.02×10⁻¹⁹ | 5.78×10⁻¹⁹ | 1.18×10⁻¹⁸ | 2.12×10⁻¹⁹ |
| 20 | 2.60×10⁻¹⁸ | 2.40×10⁻¹⁸ | 5.00×10⁻¹⁸ | 3.48×10⁻¹⁸ |
| 50 | — | — | 2.12×10⁻¹⁷ | 5.55×10⁻¹⁷ |
| 100 | — | — | 4.93×10⁻¹⁷ | 1.72×10⁻¹⁶ |

### 3.8 Fusion power & product accounting

Energy per reaction (charged unless noted):

| Reaction | Total | Products (MeV) | Neutron? |
|---|---|---|---|
| D + ³He → ⁴He + p | 18.35 MeV | ⁴He 3.67, p 14.68 | none (aneutronic) |
| D + D → ³He + n  | 3.27 MeV | ³He 0.82, **n 2.45** | yes |
| D + D → T + p | 4.03 MeV | T 1.01, p 3.02 | none |
| D + T → ⁴He + n  (secondary, bred T) | 17.59 MeV | ⁴He 3.52, **n 14.07** | yes |

D-D branching ratio ≈ 50:50 between the n and p channels at these temperatures (use 0.5/0.5; refine with R3 branch data if needed).

**[H-13] Fusion power density** (sum all active branches simultaneously):
P_fus = n_D·n_He3·⟨σv⟩_DHe3·E_DHe3
      + ½·n_D²·⟨σv⟩_DDn·E_DDn
      + ½·n_D²·⟨σv⟩_DDp·E_DDp
      + n_D·n_T·⟨σv⟩_DT·E_DT          (secondary, once n_T > 0)
(½ on D-D terms accounts for identical reactants.)
Charged (recoverable) power = everything except the neutron MeV fractions (2.45 of DDn; 14.07 of DT).
Neutron power = ½·n_D²·⟨σv⟩_DDn·(2.45 MeV) + n_D·n_T·⟨σv⟩_DT·(14.07 MeV).

**[H-14] Product accounting:**
dN_n/dt  = [ ½·n_D²·⟨σv⟩_DDn + n_D·n_T·⟨σv⟩_DT ]·V
dN_T/dt  = ½·n_D²·⟨σv⟩_DDp·V − n_D·n_T·⟨σv⟩_DT·V        (production − burnup)
dN_³He,bred/dt = ½·n_D²·⟨σv⟩_DDn·V                     (+ slow T→³He decay, lifetime view only)
*Closed-loop fuel cycle (D-D breeds ³He directly and T which decays to ³He) — track for Mode C, ignore decay on pulse timescale.*

### 3.9 Energy recovery & gain (pulsed-FRC gain definition, R7b/R7c)

**Two-axis framing (read before any gain number):**

| Axis | KPI | What it measures | Governing terms | Faithful Mode |
|---|---|---|---|---|
| **1 — Fusion / plasma physics** | Q_sci | Fusion yield vs compression work | T_i/T_e, W_in, E_fus; vacuum-field *plasma coupling* (R7b) | Contested; faithful 0D shows Q_sci ≪ 1 — **unchanged by η_circuit** |
| **2 — Engineering / circuit recovery** | Q_eng | Electrical energy returned vs E_cap | η_DEC·W_exp (plasma flux-change) + **η_circuit·E_vacuum_field** (resonant RLC round-trip) | Helion's net-power argument lives here (S10) |

Prior [H-15] conflated two distinct claims:
- **(a) R7b / Nicolas:** most stored magnetic energy resides in the vacuum/coil field rather than coupling to the **plasma** — a fusion-gain (axis 1) argument. **Keep.**
- **(b) (unstated implication):** vacuum-field energy is electrically unrecoverable. **False** for a resonant RLC pulsed-power circuit — the error this phase corrects.

**Circuit resonant recovery — physics rationale (S1, S10):** Helion describes the pulsed system as an RLC circuit: as much as ~90% of pulse energy ends up in magnetic fields, and "physics dictates the energy returns to the capacitors, though with some resistive losses" (S1). Helion has demonstrated **>95% round-trip magnetic energy recovery over 1M pulses** using IGBT switching (S10, helionenergy.com/about). The prior [H-15] treated the vacuum-field partition (~94% of E_cap in typical `compute_ecap_partition` outputs) as consumed loss. R7b's vacuum-field transparency is about **where B² is stored relative to the plasma**, not whether that stored energy can return to the capacitor bank on the resonant round-trip.

**[H-15]**

W_in = compression work delivered to plasma during compression (≤ E_cap; rest is non-plasma storage/loss)
W_exp = work the expanding plasma returns to the coils via flux change during expansion/recovery

**E_cap partition** (sums exactly to E_cap; presentation + η_circuit input; implementation: `compute_ecap_partition` in Step 7 `gain.py`):

| Term | Definition |
|---|---|
| E_plasma_coupled | W_in |
| E_non_plasma | E_cap − E_plasma_coupled |
| **E_vacuum_field** | E_non_plasma × f_vacuum — vacuum/coil B² outside plasma at peak B_w (R7b transparency) |
| E_circuit_loss | E_non_plasma − E_vacuum_field — resistive/switching dissipation not in vacuum-field storage |

**E_recovered** = η_DEC · ( W_exp + E_fus_charged_coupled ) + **η_circuit · E_vacuum_field**

where E_fus_charged_coupled is the charged-fusion energy coupled into the expansion leg (zero by design, Phase 8 verdict A — unchanged).

**η_circuit** [—]: fraction of E_vacuum_field electrically returned to the capacitor bank on the magnetic-energy round-trip.
- Classification: **DOCUMENTED** (public measured anchor; ceiling **0.95**, S10)
- **Faithful / Polaris mode: η_circuit = 0.0** (REQUIRED, non-negotiable) — preserves R7b-faithful control; vacuum-field energy is not credited as recovered. **Faithful-mode Q_eng is identical to pre–Phase-1 [H-15]** (second term vanishes).
- **Exploration mode:** bounded slider **[0.0, 0.95]** (S10). Distinct from L1 η_recover / η_DEC (plasma-coupled flux-change path).

Q_sci = E_fus_cum / W_in

**Q_eng = E_recovered / E_cap**   ← headline KPI: a **model-internal recovery ratio**, distinct from Q_sci. *Not a net-electricity / net-power claim* — Helion has retired that framing for Polaris, so Q_eng is reported strictly as a 0D-model diagnostic.

*Per R7c (Slough, the defense) and the cycle of R7b (Nicolas), define gain for the pulsed cycle, not the steady-state ratio: the FRC is heated by adiabatic compression with a large compressed/relaxed temperature ratio, enabling electromagnetic energy recovery on expansion. Axis 1 (Q_sci) is where R7a/R7b contest T_i/T_e erosion and plasma-side magnetic coupling; axis 2 (Q_eng) is where resonant circuit recovery (η_circuit) enters — see §0 "Live scientific debate."*

**η_circuit is a recovery channel, not a fourth loss term (retracts prior L263 foreclosure).** The prior note ("Coupling efficiency is not a separate term… Do not add it as a fourth loss term") conflated (a) and (b) above: Helion's FAQ "coupling efficiency" bundles plasma geometry, timing, impedance, switching, and pre-recovery losses to particles/radiation/walls — those remain in [H-10], [H-11], and η_DEC on the **plasma-coupled** path. **η_circuit** credits **resonant return of vacuum-field magnetic energy** already partitioned in E_vacuum_field; it does not re-count plasma losses or stack on η_DEC. See `HelionTwoModeSpec.md` §4 gap #9 (to be updated when L1 / gap copy is reconciled in a follow-on UI phase).

### 3.10 Stability proxies (0D diagnostics — NOT dynamics)

**[H-16]** The FRC is internally tilt-unstable in a few Alfvén times in ideal MHD (R1); it is held stable in practice by elongation, kinetic effects, and flow shear. In 0D we cannot evolve this, so expose proxies and flag departures from the empirically stable envelope:
- s* = r_s / ρ_i  (kinetic parameter; low s* → kinetic tilt stabilization)
- E = l_s / (2·r_s)  (elongation; higher → more tilt-stable)
Emit a UI warning when s*/E leave the validated band rather than silently returning numbers.

**[H-17] Lawson / triple product (diagnostic):** Φ = n_i · T_i · τ_E .

---

## 4. Phase Map (fill term-activity in Step 6)

A phase is real **only** if it activates a distinct term set; otherwise it is a UI label — collapse it.

| Phase | Active [H-n] | Driver behavior | Sets |
|---|---|---|---|
| Formation | [H-1..4] equilibrium | bias field on | n_0, ψ_p |
| Acceleration | + translation KE | accel coils | v_merge |
| Merge | + merge heating | two FRCs collide | **T_i,0** ≈ ⅓m_i v_merge²/k_B; T_i/T_e split (× f_merge) |
| Compression | [H-5,6,7,8,9]; B_w↑ | dB_w/dt > 0 | T ∝ B_w⁴ᐟ⁵ |
| Burn | full set incl. [H-13,14] | B_w held (t_hold) | E_fus, neutrons, T |
| Expansion | recovery terms | dB_w/dt < 0 | W_exp |
| Recovery | [H-15] | flux change → coil | E_recovered |

---

## 5. Reference Constants Block (→ `config.py`)

```python
# --- Physical (SI) ---
mu_0   = 1.25663706e-6      # T·m/A
k_B    = 1.380649e-23       # J/K
e      = 1.602176634e-19    # C
keV_J  = 1.602176634e-16    # J per keV
alpha  = 1/137.035999       # fine-structure
m_e    = 9.1093837e-31      # kg
m_D    = 3.343583e-27       # kg
m_T    = 5.007357e-27       # kg
m_He3  = 5.008234e-27       # kg
# --- Charges ---
Z_D, Z_T, Z_He3 = 1, 1, 2
# --- Fusion energy per reaction (MeV); n-fraction noted ---
E_DHe3 = 18.35;  E_DDn = 3.27 (n:2.45);  E_DDp = 4.03;  E_DT = 17.59 (n:14.07)
# --- Bosch-Hale tables --> see [H-12] (C1..C7, m_r c2, B_G, ranges) ---
# --- Radiation / transport ---
C_brem = 5.35e-37           # W·m^3 ... (Wesson)  P=C_brem*Zeff*ne^2*sqrt(Te_keV)
C_tau  = 2.5e-5             # s/m   (calibrated to Trenta; [H-11a] — verify)
# --- Device-rated (Polaris-class; public estimates + disclaimer) ---
r_w        = <coil/wall radius, m>      # public estimate; Polaris >0.5 m initial sep.
B_w_peak   = <up to ~15+ T>             # magnet-strength slider ceiling
E_cap      = <FIXED, proprietary>
eta_DEC    = <FIXED, proprietary + UI disclaimer>
eta_circuit = <DOCUMENTED, ceiling 0.95 (S10); Faithful/Polaris lock 0.0; Exploration slider [0, 0.95]>
T_preheat  = <FIXED>
fuel_mix   = (0.5 D, 0.5 He3)           # LOCKED
```

---

## 6. Physics Validity Review

| Eq | Captures | 0D omits | Confidence |
|---|---|---|---|
| [H-2] avg-β | global force balance, β→1 | radial profile | High (R1,R6) |
| [H-4] pressure balance | B–n–T coupling | profile shape | High |
| [H-6] T∝B⁴ᐟ⁵ | compression heating | profile-dep. efficiency, finite-rate losses during ramp | High (R2, experimental) |
| [H-9] equipartition | T_i/T_e relaxation | anomalous e-i coupling | Med (NRL classical; ratio contested R7a/R7b — see §3.4 correction: ratio collapses at burn density) |
| [H-10] brem | dominant electron loss | line/impurity radiation | High |
| [H-11] τ_N∝R²/ρ_i | particle-loss lifetime | stability-driven loss events | Med (empirical) |
| [H-12] Bosch-Hale | Maxwellian reactivity | non-Maxwellian tail | High (R3, ±few %) |
| [H-16] s*, E | stability *margin* | actual tilt growth | Proxy only |

---

## 7. UI Caveats to Display

- **Pulse-offset slider:** asymmetric firing is a merge-*geometry* effect 0D cannot resolve. Implemented as f_merge, an efficiency factor on merge heating / initial T_i:T_e — surfaced with an on-screen disclaimer, same honesty class as η_DEC. It does not resolve geometry.
- **T_i/T_e is a *transient*, not a constant:** the ratio is load-bearing for gain and contested in the literature (R7a Lackner critique; R7c Slough defense). It is **not** fixed at ≈10 — classical equipartition *erodes* it on the e-i timescale τ_ei (R7a), and at burn density τ_ei collapses to ~µs (§3.4 correction). Surface **T_i/T_e(t)** as a live time-series and the ratio **P_ei/P_fus** (equipartition drain vs. fusion gain) so the user can see the contested crux directly. Never hard-assume equality, and never assume a sustained ≈10.
- **v_merge (merge velocity):** disclaimed public estimate. The default (6.35e5 m/s ≈ 635 km/s) is grounded in the IPA supersonic-merging relative collision velocity ~600 km/s (Slough 2011, PRL), which thermalized to a few-keV ion temperature — giving a merge-built T_i/T_e ≈ 3, **not** ≈10. Polaris (gen-7) merge velocity is **unpublished** and may be higher; treat as a hypothetical device input, same honesty class as η_DEC. The contested ≈10 ratio is **not** reachable from any published merge velocity (would need ≳1.1e6 m/s per-plasmoid) — surface it as the live T_i/T_e(t) diagnostic above, never as a forced constant.
- **η_DEC, E_cap, r_w:** proprietary/estimated — disclaimers on the panel.
- **η_circuit:** DOCUMENTED ceiling 0.95 (S10 — demonstrated round-trip magnetic recovery). Faithful Mode pins **η_circuit = 0** so R7b vacuum-field transparency is shown but not credited as electrical recovery; Exploration exposes a bounded slider. Distinct from proprietary η_DEC.
- **Educational-purpose disclaimer** on the panel (project-wide).

---

## 8. Calibration Anchors (gates must hit these)

| Device | Anchors |
|---|---|
| Trenta | 9 keV bulk (8 keV ion / 1 keV electron); 8 T; r_s ≈ 6 cm; n ≈ 8×10²² m⁻³; τ_E ≈ 4×10⁻⁵ s |
| Polaris | >1 m initial FRC diameter; compression >15 T; >100 M°C (>~13 keV); recently 150 M°C with measurable D-T fusion |
| Model fidelity | match full-MHD (Cygnus) fusion performance within ~11% (R1) |

---

## 9. Project Roadmap — Plain Language, Step by Step

Each step builds ONE thing and has ONE test (gate) that must pass before moving on. A broken lower step makes every higher step lie.

| Step | Status |
|------|--------|
| **Step 0** — This document | ✅ Complete |
| **Step 1** — State vector + equilibrium | 🔲 Not started |
| **Step 2** — Compression core (sacred) | 🔲 Not started |
| **Step 3** — Split T_i, T_e | 🔲 Not started |
| **Step 4** — Reactivity | 🔲 Not started |
| **Step 5** — Losses | 🔲 Not started |
| **Step 6** — Full single pulse + phase test | 🔲 Not started |
| **Step 7** — Energy budget + Q_eng | 🔲 Not started |
| **Step 8** — Reconcile UI (LAST) | 🔲 Not started |
| **Step 9** — Modes B & C | 🔲 Not started |
| **Step 10** — Calibration pass | 🔲 Not started |

**Step 0 — This document.** *Done:* every equation labeled and filled (✔ this file), every quantity classified (§2). No code yet.

**Step 1 — State vector + equilibrium.** Code §2a vector and §5 constants; implement [H-1],[H-2],[H-3],[H-4] as pure functions: given B_w, ψ_p, N → consistent (n, T, r_s, ⟨β⟩). *Gate:* pressure balance closes and ⟨β⟩∈(0,1) across the input range. No time-stepping.

**Step 2 — Compression core (sacred).** Implement [H-5],[H-6] driven by B_w(t); single temperature; losses OFF. *Gate:* reproduces the B⁴ᐟ⁵ adiabatic scaling and the explicit-work form agree to <1%. This is your prompt-jump analogue — never let later steps break it.

**Step 3 — Split T_i, T_e.** Add separate temperatures + equipartition [H-9]; set T_i,0 from merge, T_i/T_e from f_merge. *Gate:* with no drive, T_i and T_e relax on the 1–100 ms equipartition time at pre-compression density. **Correction (2026-06):** at burn density (~10²³ m⁻³) τ_eq ~ µs < t_hold, so any seeded high ratio collapses within one hold — the faithful 0D outcome (~2.7) reproduces Lackner (S5). Sustaining ≈10 is an **Exploration Mode assumption** (L3 in `HelionTwoModeSpec.md`), not a Step 3 physics gate.

**Step 4 — Reactivity.** Implement [H-12] for all three branches. *Gate:* match the §3.7 validation table at 10/20/50/100 keV.

**Step 5 — Losses.** Add [H-10] brem and [H-11] confinement with τ_E≈τ_N; calibrate C_τ via [H-11a]. *Gate:* reproduce Trenta τ_E ≈ 4×10⁻⁵ s; confirm brem is a major loss.

**Step 6 — Full single pulse + phase test.** Combine into one derivative function; integrate with Radau; fill §4 term-activity per phase; collapse any non-physical "phase." *Gate:* whole-pulse energy balance closes AND the run reproduces the Trenta anchor point (§8).

**Step 7 — Energy budget + Q_eng.** Implement [H-15] capacitor→compression→fusion+losses→expansion→recovery. *Gate:* energy conserves over the cycle; Q_eng computed, never assumed.

**Step 8 — Reconcile UI (LAST).** Audit each slider against §2b and each KPI against §2a/§2c. Implement the two-mode fidelity architecture per **`HelionTwoModeSpec.md`** (Faithful floor + Exploration levers L1–L4). Add §7 disclaimers plus the two-mode banners in `HelionTwoModeSpec.md` §2.3/§3.5. Revise UI to fit physics, not the reverse. *Gate:* no slider drives an unused quantity; no KPI needs a fudge factor; constants-equalized Exploration ≡ Faithful (single-engine gate); Q_eng approach curve never crosses 1.

**Step 9 — Modes B & C.** N-pulse (rep rate; capacitor cycle count = lifetime limiter [H-15]) and Lifetime (timescale-zoom hierarchy; activate [H-14] ³He/T breeding + decay). *Gate:* multi-pulse energy/cycle accounting consistent with single-pulse.

**Step 10 — Calibration pass.** Tune free coefficients (C_τ, f_merge, profile factors) against all §8 anchors and the ~11% target. *Gate:* outputs sit inside the published envelope at the matching inputs.

---

*Phase 2 spec — complete. Steps 1–5 are independently testable pure functions; never debug the whole pulse at once. Revise as R2's full exponent set and any newer Polaris data are incorporated.*
