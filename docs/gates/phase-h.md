# Gate: phase-h (homepage rebuild + Models & Validation view)

**Base:** `production` at `36480fa` (verified HEAD before branching)  
**Branch:** `phase-h-homepage-models-page`  
**Status:** Awaiting independent audit.  
**Do not merge. Do not tag. Do not touch `main`.** No v1.0 work (README / CI / license / deployment).

Pinning rule: this file does not embed its own commit SHA.

---

## What changed

### Homepage (`ui/homepage.py`, `ui/reactor_cards.py`, `app.py`)
- Title and browser page title: **"Nuclear Reactor Simulators"**. Section heading: **"Choose a reactor type"**. No "twin" wording on any homepage text, button label or card button help.
- Each card is a keyed container (`st-key-home_card_<family>`) holding the card HTML and **one** button (`home_open_<family>`, label = family name). CSS stretches that button transparently over the whole card. The separate "Open … twin" buttons are gone; each card has exactly one control.
- Card content is exactly the family name + the one-liner from the brief, verbatim. The PWR line takes "3,400" from `physics.constants.rated_thermal_power_MWth`. The old meta/power/desc lines and their parenthetical audit notes are deleted.
- Deleted: the "How to drive this" paragraph, the How-the-science-works dropdowns, the equations dropdowns, the assumptions content, and the Symbol reference glossary.
- The page now contains: title, subtitle (unchanged), four cards, one link line **"How these models work — and how they've been checked →"** (`home_open_models`, tertiary button), and the Compare block (heading, label, key, callback and help unchanged).

### Models & Validation view (`ui/models_validation.py`, routed by `ui/app_sections.py`)
- `VIEW_MODELS = "models"` sits next to `VIEW_HOME` in `ui/homepage.py`. `render_home_or_stop` routes it in the same way as the homepage. You can reach it from the homepage link and from a new sidebar button (`nav_models`) on every family page, which is where the Compare radio option also lives. It is not Streamlit multipage: no `st.navigation`, no `pages/`.
- Each family (PWR, MSR, Tokamak, FRC) gets a header and five dropdowns:
  1. **How it works.** The plain-language science text, moved from the homepage (`SCIENCE_*`). In the moved text, "twin" now reads "simulator".
  2. **Equations (N).** `render_equations_for` from `ui/equations_guide.py`. Spec labels, calibration chips, NOT-EXPOSED chips and the spec-source caption are unchanged. Each card gains a **Where** list of per-equation variable definitions (`ui/variables_guide.EQUATION_SYMBOLS`). The list reuses the glossary entries plus small per-family supplements (`EXTRA_SYMBOLS`), and config-backed values still resolve live.
  3. **Assumptions (N).** `render_assumptions_inline`, moved from the homepage. Its heading now reads "Model assumptions" because limitations have their own dropdown.
  4. **Limitations and validity envelope.** New plain-language text (`LIMITATIONS`). It restates scope already stated in the specs, DERIVATIONS.md and the assumptions; it makes no new physical claims.
  5. **Key constants.** The family's config-backed glossary entries (`value` callable), rendered via `resolve_value` at render time. This is the same live mechanism as before, with no copied numbers.
- The standalone glossary is gone as a surface on both pages: `render_variables_reference`, the notation primer (`NOTATION`) and `symbol_count` are deleted.
- Boilerplate removed: "Values are read live from …" (glossary caption), "Symbols are defined in …" (equations caption), "Every equation this twin solves …" (homepage). The live-read mechanisms are unchanged.
- **Verification** section: the reference-case table, a "Not yet validated" list, and a short "How the app was checked" paragraph. The paragraph cites `docs/gates/phase-g.md`: **1161 passed, 3 xfailed**, dated 2026-12-18. That date comes from the commit that merged the record to production, because the record itself carries no date.

### Reference cases (model value computed live; reference quoted from an in-repo source)

| Family | Quantity | Live model value | Reference | Source | Type |
|---|---|---|---|---|---|
| PWR | Equilibrium Xe worth at rated flux | −2,500 pcm | ≈ −2500 pcm | SPEC.md Phase 1 validation (Eq I.2.2); DERIVATIONS.md `RHO_XE_EQ_TARGET` | Calibration target (K_XE fitted) |
| PWR | Equilibrium Sm worth | −700 pcm | ≈ −700 pcm | SPEC.md Phase 1 validation (Eq I.2.3); DERIVATIONS.md `RHO_SM_EQ_TARGET` | Calibration target (K_SM fitted) |
| MSR | Circulation loss Δβ_circ, nominal flow, U-235 | 204 pcm | ≈ 212 pcm (accept 190–215) | MSRSpec.md S3 (ORNL MSRE zero-power experiments, 1965), anchor A1 [M-4] | Independent check |
| Tokamak | ITER P_fus at design point | 465 MW | ≈ 500 MW (accept 400–600) | TokamakSpec.md S1, anchor A1 | Calibration target (f_prof) |
| Tokamak | ITER Q at design point | 9.30 | ≈ 10 (accept 8–12) | TokamakSpec.md S1, anchor A2 | Calibration target (f_prof) |
| Tokamak | ITER τ_E | 3.13 s | ≈ 3.7 s (accept 3.0–4.3) | TokamakSpec.md S1, S2 (IPB98(y,2)), anchor A3 | Independent check |
| Tokamak | ITER q95 | 2.86 | ≈ 3.0 (accept 2.7–3.4) | TokamakSpec.md S5, anchor A4 | Independent check |
| Tokamak | SPARC Q at design point | 10.39 | ≈ 11 (accept 8–14) | TokamakSpec.md S7, anchor A6 | Calibration target (f_prof) |
| Tokamak | SPARC P_fus at design point | 114 MW | ≈ 140 MW (accept 100–180) | TokamakSpec.md S7, anchor A7 | Calibration target (f_prof) |
| FRC | D–³He ⟨σv⟩ at 50 keV | 5.554e-17 cm³/s | 5.55×10⁻¹⁷ cm³/s | FaithfulHelionSpec.md §3.7 validation table (Bosch & Hale 1992) | Independent check |
| FRC | D–D total ⟨σv⟩ at 50 keV | 2.117e-17 cm³/s | 2.12×10⁻¹⁷ cm³/s | FaithfulHelionSpec.md §3.7 validation table (Bosch & Hale 1992) | Independent check |

PWR and tokamak reference numbers render from config (`RHO_*_EQ_TARGET`, `TOK_MACHINES[...]['P_fus_ref' | 'Q_ref' | 'tauE_ref']`). The acceptance bands and the other references are quoted verbatim from the spec files. `tests/test_phase_h_homepage_models.py::test_every_reference_value_is_quoted_from_an_in_repo_source` checks that each quoted token exists in the cited file.

**Left out deliberately:** the Trenta τ_E calibration (FaithfulHelionSpec [H-11a]). Its anchor inputs (r_s, B_w, T_i) exist only in a private dict in `physics/helion/calibration.py`, and copying them into the UI would hard-code physics numbers.

**"Not yet validated" list on the page:** PWR accident transients; PWR DNBR and decay heat; MSR self-regulated temperatures (MSRSpec A12; no live code since the [M-22] machinery was removed); MSR off-gas Xe worth; tokamak neutron wall loading (A12; not implemented); FRC Q_eng and the Trenta T_i/T_e ratio.

### Test edits (adapted, not loosened)
- `tests/test_homepage.py`: the catalog label-integrity tests are unchanged. Rendering tests now target the Models & Validation view: exact 5 × 4 dropdown structure, the latex-line count, a spec label and every calibration chip per card, one Where list per equation, a live α_D value, and the spec-source captions. New checks: every equation lists symbols and every symbol resolves; no orphan labels; key constants render with their live values; no glossary or boilerplate on either page; the homepage has zero dropdowns and zero latex. The symbol-count test now counts universal + family + supplement symbols, still with the ≥ 100 bound. The notation group was removed together with its data.
- `tests/test_r5_polish.py`: "How to drive this" must now be **absent**, and exactly one models link must be present.
- `tests/test_repair_a.py`: card HTML has no blank lines, exactly one name and one description, and no meta lines. The MSR line must not duplicate the title. The required-content needles are updated to the new one-liners, with the PWR MWth figure read from constants.
- `tests/test_repair_b65.py`: card records expose `name` and `line`.
- `tests/test_phase_f_cleanup.py`: `physics.helion.reactivity.sigma_v_dd_total` is now reached from `app.py` through the reference table, so its "unreachable but justified" entry is removed and the retained count goes from 30 to 29. `sigma_v_dd_total_si` stays justified.
- New file: `tests/test_phase_h_homepage_models.py`, with 17 rendered and unit tests covering items 11 and 10 of the brief.
- `docs/CARD_INVENTORY.md` was regenerated; only the homepage-card section changed.
- `scripts/phase_e_probe_matrix.py`: the homepage probe now looks for the new title and the new card class.

### Files changed
`app.py`, `ui/homepage.py`, `ui/reactor_cards.py`, `ui/app_sections.py`, `ui/equations_guide.py`, `ui/variables_guide.py`, `ui/model_assumptions.py`, `ui/models_validation.py` (new), `tests/test_homepage.py`, `tests/test_phase_h_homepage_models.py` (new), `tests/test_r5_polish.py`, `tests/test_repair_a.py`, `tests/test_repair_b65.py`, `tests/test_phase_f_cleanup.py`, `scripts/card_inventory.py`, `scripts/phase_e_probe_matrix.py`, `docs/CARD_INVENTORY.md`, `docs/gates/phase-h.md` (this file).

**No physics changes:** zero files changed under `physics/`, `models/`, `solvers/`, `scenarios/`, `cache/`, or in `config.py`.

---

## Suite result

```
1185 passed, 3 xfailed, 2 warnings in 321.70s
```

The first full run had one failure (the `test_phase_f_cleanup` reachability audit, fixed as described above). This is the result of the single re-run after that fix.

---

## Not verified

- **Browser / pixel QA.** AppTest is not pixel QA. Not checked: that the transparent card button actually covers the whole card, the hover highlight, the tertiary link styling and centring, and the layout of the Models page on narrow screens.
- **Keyboard and screen-reader behaviour** of the whole-card button.
- **Per-equation symbol lists** were checked for resolvability, not reviewed line by line for completeness against every symbol in each formula.
- **Limitations text** is new prose. It is meant to restate scope already documented in the specs and DERIVATIONS.md, but it has not been checked by an independent reviewer.
- Other families and Compare were verified only through the unchanged test suites ("no exception / existing assertions pass").
