# Helion FRC Module — Two-Mode Specification: Faithful Limit & Helion-Response Exploration

*Companion to `FaithfulHelionSpec.md` (the `[H-n]` governing-equation spec) and `docs/PROJECT_STATE.md`. This document defines the two-section UI/physics architecture for the Helion module: a **Faithful Mode** that demonstrates the honest limits of 0D modeling, and an **Exploration Mode** that models Helion's own published responses to the scientific critique. It does not redefine any `[H-n]` equation; it specifies how the existing physics core is exposed, parameterized, and displayed across the two modes. All external claims are sourced inline (S1–S9) and validated in §7.*

> **Phase F status (live build):** the live Helion exhibit shows **exactly three levers — L1 (η_recover), L3 (T_i/T_e) and η_circuit** — in a **single-pulse** run.
> **L2 (f_rep) is declared only (`ui/helion_lever_cards.py`) and is not on the page; the f_rep rows below are design record.** **L4 / Mode C (fuel-cycle breeding,
> multi-pulse, device-lifetime)** and Mode B (multi-pulse) were **deleted** as function-dead in
> Phase F — the L4 rows and the multi/lifetime profile rows below are retained as the design record only.
> Sections that mention `lifetime.py`, `helion_system_power.py`, or the Mode B/C runners describe code that no longer exists.
>
> **Spec hierarchy (read this first):**
> - **`FaithfulHelionSpec.md`** — authoritative for `[H-n]` equations, state vector, 10-step physics build, calibration anchors.
> - **`HelionTwoModeSpec.md` (this file)** — authoritative for **fidelity modes**, exploration levers L1–L4, UI presentation, disclaimers, and build gates that sit *on top of* the physics core.
> - **`HELION_IMPLEMENTATION_PLAN.md`** — phased agent prompts; defers to both specs above.
>
> **Code migration note (June 2026):** The repository still uses legacy profile keys `polaris` / `experimental` in `helion_modes.py` and the UI. When implementing this spec, rename to **`faithful`** / **`exploration`** and replace the Experimental η_DEC/E_cap/r_w knobs with the four Helion-sourced levers below. Until that migration lands, treat `POLARIS` ≈ Faithful Mode and `EXPERIMENTAL` ≈ partial/predecessor Exploration Mode — **do not extend the old knob set as the target architecture.**
>
> **UI deviation (owner decision, 2026-07-07) — PRESENTATION ONLY:** The live Helion UI is
> now a **single educational mode**: one guided, top-to-bottom narrative that walks the
> Lackner dispute in five beats (① technology → ② the critique → ③ the 0D result, fusion
> orders-of-magnitude too small → ④ Helion's rebuttals modeled as sourced *what-if* levers +
> the Orion scale beat → ⑤ why 0D cannot settle it). This supersedes the two-view Section
> radio and the separate fidelity selector in §5.1. **Nothing physical changes:** the single
> engine, the §6.2 engine-identity seam, the `[H-n]` equations, the L1–L4 levers and their
> bounds/sources, and all honest-framing gates (§8) are retained — Faithful and Exploration
> are now beats on one page rather than two modes. The `render_polaris_lackner_section` /
> `render_hypothetical_orion_section` functions remain in `ui/helion_sections.py` (reused by
> the narrative and by tests); the new orchestration is `render_helion_narrative` +
> `render_helion_narrative_sidebar`.

---

## 0. Purpose & One-Sentence Framing

**The goal is not to demonstrate Q > 1.** It is to show, honestly, (a) why a faithful classical 0D model lands well below net gain, and (b) how the specific levers Helion publicly argues for move the result *toward* — but not across — the Q_eng = 1 line.

> This is a **compression-recovery efficiency story, not a fusion-gain story.** Faithful Mode shows the floor; Exploration Mode shows the slope of the climb under Helion's stated assumptions. Neither mode adjudicates whether Helion's real device works — the 0D framework omits the MHD, kinetic, and profile physics that the actual dispute turns on (`FaithfulHelionSpec.md` §1).

---

## 1. Why Two Modes (the scientific dispute this models)

The architecture mirrors a live, named dispute in the peer-reviewed literature:

- **Kirtley & Milroy 2023 (S6, =R1)** — Helion's reduced-order model. Its promising gain projections depend on a large ion-electron temperature ratio (T_i/T_e ≈ 10) seeded by supersonic merge and preserved through adiabatic compression.
- **Lackner, *Comments on…* (2026) (S5)** — the critique. It accepts the model structure but argues the load-bearing T_i/T_e ≈ 10 cannot survive at reactor conditions: collisional ion→electron power transfer exceeds fusion power by **more than an order of magnitude at T_i = 100 keV, and by over two orders at T_i = 40 keV** (S5). If true, the ratio collapses and the gain case weakens.
- **Slough et al., *The Challenge for Adiabatically Heated FRC Based D-³He Fusion* (2026) (S4, =R7)** — reframes gain for the pulsed FRC: because τ_E ≈ τ_n (particle-loss-dominated) and the cycle is heated by adiabatic compression with a large compressed/relaxed temperature ratio, gain **must not** be defined the steady-state way; recovery on expansion is the mechanism (S4).

Our model, run faithfully, **independently reproduces the Lackner result**: at compressed burn density (~10²³ m⁻³) classical e-i equipartition equilibrates in ~µs ≪ t_hold, so any seeded high ratio collapses to ~2.7. That is the honest finding behind Faithful Mode. Exploration Mode then asks the Helion-aligned counterfactual: *if* the ratio holds (kinetic/profile effects outside 0D), and *if* recovery and rep-rate are pushed to Helion's stated targets, how far does Q_eng climb?

**Neither mode is "right."** Faithful Mode is what classical 0D closures produce; Exploration Mode is what Helion argues the real physics permits. Showing both, side by side, is the honest presentation of an unsettled question.

---

## 2. Section 1 — Faithful Mode (the 0D limit, with disclaimers)

### 2.1 What it is

The existing Polaris (D-He³) configuration with constants locked, run with all classical closures intact: ratio-neutral compression ([H-4]/[H-6]), species-equal confinement ([H-11]), classical NRL equipartition ([H-9]). No exposed efficiency knobs beyond the locked device constants.

### 2.2 What it demonstrates (and must say on-screen)

1. **Real fusion, not fusion gain.** The model produces genuine reactions, neutrons, and deposited charged-particle energy via [H-13]/[H-14], but E_fus is ~3 orders of magnitude below compression work, so Q_sci ≈ 9×10⁻⁴ and is negligible.
2. **The ratio collapses.** T_i/T_e settles near ~2.7, not the ~10 the gain case assumes — reproducing Lackner (S5). This is **structural**, not a tuning failure: it persists even when driven to the published Trenta end-state anchor (`FaithfulHelionSpec.md` §8).
3. **Q_eng < 1 everywhere, and why.** Because W_exp ≤ W_in ≤ E_cap and fusion is energetically negligible, recovered energy cannot exceed input in this closure. Global Q_eng max across the faithful envelope is ~0.75.

### 2.3 Required on-screen disclaimers (Faithful Mode)

- **Educational-purpose** disclaimer (project-wide).
- **0D-limit** disclaimer: "This result reflects classical 0D closures (equipartition, ratio-neutral compression, species-equal confinement). It reproduces the Lackner (2026) critique of the high-T_i/T_e assumption and is **not** a verdict on Helion's physical device, which involves MHD/kinetic/profile effects outside this model's scope."
- **Reference citation** on the ratio KPI: link to Lackner (S5) and Kirtley & Milroy (S6); state the ratio is contested and load-bearing.
- **η_DEC / E_cap / r_w** proprietary-estimate disclaimers (carried from `FaithfulHelionSpec.md` §7).

### 2.4 Faithful Mode is the control

It is the regression baseline. Constants-equalized runs must produce identical physics output to Exploration Mode when Exploration's knobs are set to Faithful's locked values (the existing single-engine gate test). This proves Exploration changes are *parameterization*, not a forked physics path.

---

## 3. Section 2 — Exploration Mode (Helion's response, modeled)

### 3.1 What it is

The same physics engine, with a bounded set of exposed parameters corresponding **one-to-one** to the levers Helion publicly names. Each lever has a stated source, a physical coupling into an existing `[H-n]` equation, and a hard bound that prevents gaming Q_eng into a fake net-power machine.

### 3.2 The four levers (each Helion-sourced)

| # | Lever | Helion's public claim | Couples into | Bound / honesty guard |
|---|---|---|---|---|
| L1 | **Recovery efficiency** η_recover (the "ηelec" of S1) | "As much as **90%** of the energy in the system ends up in the magnetic fields… we can recover most of the initial charge"; **net gain possible if 95% of input energy per pulse is recovered** (S1, S2, S3) | [H-15] E_recovered = η_DEC·(W_exp + charged fusion); raise the effective recovered fraction toward the 90–95% band | Ceiling at **95%** (Helion's own stated threshold, S2/S3). Cannot exceed — 100% recovery is unphysical and would trivially fake Q_eng. |
| L2 | **Repetition rate** f_rep | Polaris designed for higher rep rate than Trenta; system intended for **~1 Hz**, scaling toward **1–10 Hz**; "short bursts… add up to significant, commercial levels when operated at a high repetition rate" (S7, S8, S9) | Mode B / Mode C average-power accounting; amortizes fixed per-cycle overhead | Bound at a stated ceiling (e.g. 10 Hz) with a note that rep-rate raises **average power**, not per-pulse Q_eng. Must not silently inflate single-pulse Q_eng. |
| L3 | **T_i/T_e ratio** (the contested assumption) | Kirtley & Milroy's gain case assumes **T_i/T_e ≈ 10** from merge + compression (S6); Helion's position is that kinetic/profile effects sustain a high ratio that classical 0D under-predicts | Seeds the merge split; **overrides** the classical equipartition collapse as an explicit "what-if" | Bounded **(2.7, 10]**; labeled "parameterizes physics 0D cannot resolve — directly the Lackner-contested quantity (S5)." Never presented as a model output, only as an assumption dial. |
| L4 | **Fuel-cycle / cumulative pulses** (Mode C) | D-D breeds ³He and T which decays to ³He, a **renewable D-He³ fuel cycle**; continued pulses improve fuel inventory over device life (S8; [H-14]) | [H-14] product accounting over many pulses; ³He/T breeding + decay in lifetime view | Breeding gain is small per pulse; must show the *trend*, not claim it crosses breakeven. |

### 3.3 What Exploration Mode demonstrates (and must say on-screen)

- A **trend toward** Q_eng = 1 as L1→0.95, L3→10, and f_rep rises — explicitly **not** a crossing. The headline framing stays: "favorable assumptions close the gap; net gain still requires physics outside this 0D model."
- A **sensitivity ranking**: which lever moves Q_eng most. Per [H-15], **L1 (recovery) is the dominant lever** — recovered energy scales linearly with η_recover, and at ~90% input recovery the burden on fusion yield drops sharply (S1, S3). L3 (ratio) matters because it suppresses bremsstrahlung (P_brem ∝ √T_e, [H-10]) while preserving ion-driven fusion — the core of Helion's efficiency argument (S3).
- Each lever annotated with its **Helion source** and the **opposing view** (Lackner for L3; the η_in≈1 optimism flagged against Wurzel-Hsu's typical-efficiency tables, S2).

### 3.4 The gain identity Exploration Mode is built on (Wurzel-Hsu, which Helion itself cites)

Helion frames its non-ignition case directly through the Wurzel-Hsu definitions (S3 cites S2 explicitly). Use their engineering-gain relation as the spec backbone for L1:

> **Q_eng ≡ P_elec / P_recirc = (Q_sci + 1)·η_out·η_in**   (Wurzel-Hsu / standard form, S2)

with the pulsed-recovery reading: net electricity is possible at **Q_sci < 1** when η_elec (recovery) and η_E (heating) are both high, because most recovered heating energy recirculates while fusion energy goes to electricity (S2). This is exactly Helion's argument (S3) and exactly what L1 sweeps. **Keep [H-15] as the implementation; use this identity as the displayed explanation** so the UI math traces to the same paper Helion cites.

### 3.5 Required on-screen disclaimers (Exploration Mode)

- A prominent banner: **"Exploration Mode applies assumptions Helion argues for but a classical 0D model cannot itself produce. Values here are conditional ('if X holds, then…'), not model predictions."**
- L3 (ratio) carries the strongest label: it is the single contested quantity (S5) and must never read as a derived result.
- L1 ceiling note: 95% is Helion's own stated breakeven-recovery threshold (S2/S3), used as a hard cap so the mode trends toward but cannot trivially exceed Q_eng = 1.
- Carry η_DEC / E_cap / r_w and educational disclaimers.

---

## 4. What you might be missing (gaps to close before build)

1. **Per-pulse vs. average-power distinction (L2).** Rep rate does **not** change single-pulse Q_eng; it changes *average delivered power* and the economics of amortizing fixed overhead. The UI must show these as two different numbers or it will mislead. This is the most common way a rep-rate slider lies.
2. **Recovery double-counting (L1 vs. η_DEC).** η_recover (L1) and the existing proprietary η_DEC both touch [H-15]. Define one as the device-physics constant and the other as the exploratory dial, and make the code apply them in a single, non-duplicated term. Otherwise a reviewer will catch a 0.9 × 0.9 silent stack.
3. **The "95% recovery" is recovery of *input/recirculating* energy, not of fusion energy.** Helion's threshold is about recovering the capacitor charge that didn't go into fusion (S1, S3). Label it precisely so it isn't misread as "95% of fusion captured."
4. **Bremsstrahlung is the reason the ratio matters (L3 ↔ [H-10]).** The ratio lever's value is not direct — it works by keeping T_e low so P_brem ∝ √T_e stays suppressed while ion-driven fusion proceeds (S3). Surface P_brem as a live diagnostic in Exploration Mode so the *mechanism* of L3 is visible, not just its Q_eng effect.
5. **Neutron fraction honesty (D-He³ is "mostly," not fully, aneutronic).** D-D side reactions and bred-T burn produce neutrons; Helion states D-He³ releases ~5% of energy as fast neutrons (S9). Keep the neutron/tritium accounting ([H-14]) visible in both modes — it is a faithfulness check, and it tempers the "clean/aneutronic" framing.
6. **Lackner's quantitative claim should be a displayable overlay.** "ion→electron transfer > fusion power by 10× at 100 keV, 100× at 40 keV" (S5) is computable from your existing [H-9] and [H-13]. Plot P_ei vs. P_fus against T_i in Faithful Mode — this *is* the dispute, rendered from your own engine.
7. **Confinement requirement (Slough).** S4 states confinement times exceeding ~10 ms are required for peak fields below 25 T. Your τ_E (~10⁻⁴–10⁻³ s, Trenta-class) sits well below that — worth surfacing as a stated gap, since it's a quantitative target from the very paper that frames the gain definition.
8. **r_w is NOT a confinement lever — diagnosed, not implemented.** [H-2]'s `x_s = r_s/r_w` and [H-11]'s `τ_N = C_τ·r_s²/ρ_i` make it *look* like widening the wall/coil radius `r_w` should buy a real `r_w²` confinement benefit. As wired it does not: `confinement_time()` ([H-11], `physics/helion/transport.py`) takes `r_s` only — `r_w` never appears in the τ_N formula. `r_w` enters solely through `avg_beta(r_s, r_w)` ([H-2]) for the pressure-balance closure ([H-4]), and the initial separatrix radius `HELION_R_S_0` is a **fixed config constant**, never re-derived from `x_s_0·r_w`. So changing `r_w` moves the pressure/β trajectory (confirmed by `tests/helion/test_constant_threading.py::test_changing_r_w_moves_trajectory`) without delivering the open-ended `r_w²` confinement win the equations alone suggest. Closing this gap for real would require re-deriving `r_s_0 = x_s_0·r_w` from formation-flux conditions — which introduces a **second unsourced device parameter** (the formation `x_s_0`) — and even then the benefit would be bounded, not the unbounded `r_w²` scaling it appears to be from [H-11] in isolation. **Conclusion: `r_w` is excluded from L1–L4 (§3.2) and must never be exposed as a user-facing Exploration slider in this spec's target architecture.** It remains a locked §2d device constant in both modes, carried only for its proprietary-estimate disclaimer (§2.3/§3.5) — not as a tunable lever. This note is for implementers; it is not user-facing copy.
9. **"Coupling efficiency" is NOT a separate lever from η_DEC — same loss buckets, already modeled.** Helion's own FAQ describes coupling efficiency as depending on "plasma geometry, timing, magnetic field structure, circuit impedance, coil design, switching speed, and how much plasma energy is lost to particles, radiation, or walls before it can be recovered electromagnetically" (helionenergy.com/faq, verified 2026-07). That is exactly the [H-10] (radiation) + [H-11] (transport/particle loss) + η_DEC (circuit/coil recovery) terms already in the model — not a fourth, independent loss mechanism. If a future phase proposes a "coupling efficiency" slider or constant, it is the same double-counting risk as gap #2 above (L1 vs. η_DEC), one layer further out. Do not add it as a separate term.

---

## 5. Display & UX recommendations

### 5.1 Three-panel comparison is the strongest presentation

Rather than two isolated modes, render a **shared KPI strip** with three columns where it aids clarity: **Faithful** | **Exploration (current sliders)** | **Helion target (all levers at stated maxima)**. This makes the "trend toward 1" literal and visual, and it keeps Faithful as the anchor the eye returns to.

### 5.2 The hero visual: a Q_eng "approach curve"

A single line chart of **Q_eng vs. recovery fraction η_recover** (L1 swept 0→0.95), with:
- the Faithful operating point marked low on the curve,
- a horizontal dashed line at **Q_eng = 1** (the target, never reached),
- a second line for the high-ratio (L3 = 10) assumption sitting above the collapsed-ratio line,
- a shaded "outside 0D scope" band above the model's reachable ceiling (~0.75 faithful, higher under Exploration assumptions but still < 1).

This one chart carries the entire thesis: real climb, real slope, no crossing.

### 5.3 The dispute plot (Faithful Mode)

P_ei vs. P_fus as functions of T_i (from [H-9] and [H-13]), annotated with Lackner's 10×/100× crossover points (S5). This renders the actual scientific argument from your own physics core.

### 5.4 Lever cards (Exploration Mode)

Each of L1–L4 as a card: the slider, the Helion quote + source, the [H-n] it couples to, the opposing view, and a live mini-readout of its current Q_eng contribution. Sensitivity (which card moves the needle most) shown by a small bar so L1's dominance is self-evident.

### 5.5 Formatting discipline

- Keep the existing three-tier KPI architecture (headline / collapsible physics / debug).
- Q_eng stays the single headline metric in both modes; never show a "tuned" Q_eng without its assumption set attached.
- Every conditional number in Exploration Mode prefixed or badged "IF" so it never reads as a prediction.

---

## 6. Implementation notes (single-engine discipline)

- **One physics core, two parameter sets.** Exploration's levers are inputs to the same derivative function; no forked codepath. The constants-equalized gate test (Exploration knobs → Faithful values ⇒ identical output) is the standing regression that proves this.
- **L1/L3 as overrides, clearly flagged.** L3 must *override* the equipartition-driven ratio rather than feed back into [H-9] (which would just re-collapse it). Flag in code and docstring that this is an assumption injection, citing [H-9] and S5.
- **Honest-framing regression tests extend to Exploration Mode.** The six standing prose-regression tests (compression-recovery framing, no fusion-gain drift) must also assert that Exploration Mode emits conditional language ("if/assuming") and never claims Q_eng ≥ 1.
- **No denominator gaming.** E_cap stays fixed and locked in both modes; L1's ceiling at 0.95 and L3's at 10 are the only headroom, both Helion-sourced. Document each bound's source in `config.py`.
- **Diagnose-before-fix still holds.** Exploration Mode is additive parameterization, not a physics change; no `[H-n]` equation is modified by this document.

### 6.2 Engine-identity contract (A0-C — the single-engine seam, frozen)

The Faithful (Polaris/Lackner) and Exploration (Hypothetical/Helion) sections drive the
**same** derivative function and the **same** [H-15] gain seam. The physics core — the
[H-7]/[H-8] ion/electron energy ODEs, the [H-9] equipartition closure, and the [H-15]
recovery ledger — is **byte-for-byte identical across sections**. The *only* permitted
differences between sections are exposure/configuration, never code:

| Axis | Faithful (Polaris/Lackner) | Exploration (Hypothetical/Helion) |
|---|---|---|
| Exposed params | narrow grounded sliders; **no T_i/T_e slider** | adds the three live levers (held ratio, η_recovery, parasitic) |
| Ranges | published §8 envelope (clamped) | extended, §7-disclaimed bands |
| `tie_te_mode` | `"seeded"` — classical [H-9] from the merge-seeded T_i,0 | `"held"` — ratio pinned via the named injected term (§7, S5/S6) |
| Parasitic | inactive (single-pulse) | active in multi/lifetime (`HELION_P_PARASITIC_W`, S7/S8) |
| Modes | single-pulse only | single + multi + lifetime |
| Narrative | "0D collapse — reproduces Lackner" | "what 2/3D would sustain — Helion's argument" |

- **`tie_te_mode` is an engine parameter, not a fork** (single_pulse.py `TIE_TE_MODES`).
  `None` preserves the legacy L3 passthrough exactly; `"seeded"` forces the dial inert so
  the run is byte-identical to a Faithful run (cites [H-9]); `"held"` is the **same**
  beyond-0D sustainment ASSUMPTION as A0-C — the same honesty class as the proprietary
  η_DEC, Lackner-contested (S5/S6), and labeled as such on screen (cites [H-7], [H-8],
  [H-9]).
- **Dual-channel gain is the single source of truth** (gain.py `compute_dual_gain`,
  cites [H-15]). Two non-overlapping accumulators: `E_recov_comp = η·W_exp` (compression
  recovery) and `E_recov_fus = η·E_fus_charged_coupled` (≡ 0 under Phase-8 verdict A).
  `Q_eng_gross = (E_recov_comp + E_recov_fus)/E_cap` reproduces the legacy `E_recovered`
  Q_eng to bit precision; `Q_eng_recirc = E_recov_fus/E_unrecovered` is the fusion-vs-
  recirculated-wall-plug channel (zero by design in 0D). The gain seam reads ONLY the
  trajectory-derived budget and config — it never branches on `tie_te_mode`/`held`.
- **`Q_eng_system` is system-level only.** `Q_eng_system =
  (E_recov_comp+E_recov_fus)·f_rep / (E_cap·f_rep + P_parasitic)` is active only on
  Experimental multi/lifetime runs and is inactive (0) on single-pulse/Polaris. It is
  strictly `< Q_eng_gross` for any P_parasitic > 0 and approaches Q_eng_gross only as
  `P_parasitic/(E_cap·f_rep) → 0` — rep rate amortizes fixed loads, it never raises
  per-pulse Q.
- **v_merge anchor.** `v_merge` may exceed the ~635 km/s Slough (S4/2011 IPA) anchor
  **only in the Hypothetical/Exploration section**, where it is surfaced with the §7
  disclaimer. The Polaris/Faithful section **clamps** `v_merge` to the narrow published
  band around the anchor; it is never raised to force the contested T_i/T_e ratio.

### 6.1 Legacy code mapping (until migration)

| This spec | Current code (`helion_modes.py`) | Migration action |
|---|---|---|
| Faithful Mode | `POLARIS` profile key | Rename to `faithful`; keep locked §2d constants |
| Exploration Mode | `EXPERIMENTAL` profile key | Rename to `exploration`; replace η_DEC/E_cap/r_w sliders with L1–L4 |
| L1 η_recover sweep | `helion_eta_dec_sweep.py` (η_DEC sweep) | Repurpose as η_recover sweep; keep η_DEC locked |
| L2 f_rep | `helion_system_power.py`, Mode B/C inputs | Clarify per-pulse vs average-power split in UI |
| L3 T_i/T_e assumption | *(not implemented)* | Add `ti_te_assumed` override path in orchestrator |
| L4 fuel cycle | Mode C / `physics/helion/lifetime.py` | Surface breeding trend in Exploration lever card |
| r_w (legacy Experimental slider) | `ConstantSpec` in `helion_modes.py`; rendered in `ui/helion_panel.py` `_CONST_SLIDER_UI` | **Drop, do not migrate.** Not an L1–L4 lever (§4 item 8 — diagnosed, not implemented; no real confinement benefit as wired). Migration removes the slider; `r_w` becomes a locked §2d constant with no exposed dial in either mode. |

---

## 7. Source validation table

All Section-2 levers and Section-1 claims trace to a primary or peer-reviewed source. Verified June 2026.

| ID | Source | Specific claim used | Status |
|---|---|---|---|
| S1 | Helion blog, *More on Helion's pulsed approach to fusion* (Kirtley, Feb 2025) | "As much as 90% of the energy in the system ends up in the magnetic fields"; energy returns to capacitors with resistive losses; "captured fusion energy need only be greater than the system losses during each pulse" | ✔ direct quote verified |
| S2 | Wurzel & Hsu, *Progress toward fusion energy breakeven and gain…*, Phys. Plasmas 29, 062103 (2022) | Defines Q_sci (fusion power / applied heating) and Q_eng (grid electricity / recirculating electricity); net electricity at Q_sci < 1 possible with high η_elec and η_E; Q_eng = (Q_sci+1)·η_out·η_in | ✔ definitions verified; the paper Helion cites |
| S3 | Helion blog, *How to make fusion electricity without ignition* (Kirtley, Aug 2025) | "If 95% of the input energy after the pulse is recovered (ηelec) and the electricity-to-heating efficiency (ηE) is high, then net electricity (Qeng) is possible even when Qsci < 1"; cites Wurzel-Hsu; three factors = direct conversion, high beta, pulsed | ✔ direct quote; the 95% threshold |
| S4 | Slough et al., *The Challenge for Adiabatically Heated FRC Based D-³He Fusion*, J. Fusion Energy (2026) [=R7] | Pulsed-FRC gain must be defined differently; τ_E ≈ τ_n; large compressed/relaxed temperature ratio enables recovery; τ_E > ~10 ms required for peak fields < 25 T | ✔ abstract + body verified |
| S5 | Lackner, *Comments on "Fundamental Scaling…"*, J. Fusion Energy (2026) | T_i/T_e ≈ 10 is essential to the gain projection; collisional ion→electron transfer exceeds fusion power by >1 order at T_i=100 keV, >2 orders at T_i=40 keV | ✔ abstract verified — the contested point |
| S6 | Kirtley & Milroy, *Fundamental Scaling of Adiabatic Compression of FRC…*, J. Fusion Energy 42:30 (2023) [=R1] | The reduced-order model; T_i/T_e ≈ 10 from merge + compression; ≤11% MHD agreement | ✔ (=R1 in FaithfulHelionSpec.md) |
| S7 | Wikipedia, *Helion Energy* (cross-checked to Helion FAQ) | System intended to operate at ~1 Hz; D-He³ "mostly aneutronic," ~5% energy as fast neutrons | ✔ cross-checked to S9 |
| S8 | Helion FAQ (helionenergy.com/faq, 2026) | Polaris higher field & rep rate than Trenta; Trenta did 10,000 pulses / >100 M°C / >10 T / >1 ms lifetimes; Polaris >150 M°C with measurable D-T fusion; continuing to improve rep rate | ✔ verified |
| S9 | Helion *Technology* page + *fusion fuel* blog | D-He³ fuel; D-D breeds ³He and T (renewable cycle); direct magnetic energy recovery; ~5% neutron energy fraction | ✔ verified |
| S10 | Helion *About* page (helionenergy.com/about) | Demonstrated **>95% round-trip magnetic energy recovery** over **1M pulses** using **IGBT switching**; RLC resonant circuit returns stored magnetic-field energy to capacitors (with resistive losses) | ✔ direct claim verified |

**Accuracy caveats deliberately retained:**
- The 90% (S1) and 95% (S3) figures are Helion's own stated values, not independently verified device measurements. They are the *correct* numbers to use as L1's anchor and ceiling precisely *because* they are Helion's published claims and this is the mode that models Helion's argument.
- Q_eng = (Q_sci+1)·η_out·η_in (S2) is the standard steady-state form; the pulsed cycle implements recovery via [H-15]. Use the identity for the *displayed explanation*; use [H-15] for *computation*. Note the mapping in code so they don't silently diverge.
- The ~1 Hz / 1–10 Hz rep-rate figures (S7, S8) are design intent, not demonstrated sustained operation; label L2 accordingly.
- S10 is Helion's published demonstration claim for magnetic round-trip recovery, distinct from the 90%/95% *input-recovery* thresholds in S1/S3. η_circuit ceiling uses S10; Faithful Mode pins η_circuit = 0 so axis-1 (R7b) behavior is unchanged.

### 7.1 Cross-reference to FaithfulHelionSpec primary references

| This spec | FaithfulHelionSpec.md |
|---|---|
| S4, S5 (Slough, Lackner 2026) | R7a, R7b, R7c |
| S6 (Kirtley & Milroy 2023) | R1 |
| S2 (Wurzel-Hsu) | cited in [H-15] presentation layer only |
| S10 (Helion About) | η_circuit ceiling in [H-15] §3.9 |

---

## 8. Build gate (before this ships)

1. Faithful Mode reproduces the current Polaris KPIs unchanged (regression baseline).
2. Constants-equalized Exploration ≡ Faithful (single-engine gate).
3. Q_eng approach curve renders and **never crosses 1** across the full Exploration envelope; assert the global max in a test.
4. P_ei vs. P_fus dispute plot reproduces the Lackner crossover ordering (P_ei > P_fus in the reactor-temperature band).
5. Every Exploration KPI carries an "IF/assuming" badge; honest-framing prose tests pass for both modes.
6. Every lever card cites its source (S-ID) and its opposing view.

---

*Two-mode spec — complete. Faithful Mode is the honest 0D floor and the regression control; Exploration Mode is Helion's published counter-argument rendered as bounded, sourced, clearly-conditional parameterization. The thesis both modes serve: show the real climb toward Q_eng = 1 and the honest fact that this model does not cross it.*
