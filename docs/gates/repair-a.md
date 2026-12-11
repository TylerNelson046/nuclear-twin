# Gate: repair-a (Phase A — Cache, visible regressions, state integrity)

**Starting commit:** `51e0836ded5016c1781a20bfed7ef6bf5a8038cb` (`phase-r6` on `production`)  
**Ending commit (pre-A.6 / independent audit):** `66aee16`  
**Brief:** `RRepair.md` Phase A (+ A.6 residuals)  
**Status:** Independent audit = Partial. A.6 in progress. Do **not** tag `repair-a`.

**Pre-A.6 LOC vs `51e0836`:** **+1346 / −95** (11 files).  
**Pre-A.6 suite:** 1,038 passed, 0 failed, 3 xfailed, **8,193 warnings**.

---

## Checklist

| Step | Intent | Status |
|------|--------|--------|
| A1 | Failing tests first; record exact old failures | DONE |
| A2 | Physics-versioned scenario cache | DONE |
| A3 | Homepage HTML | DONE |
| A4 | Visible honesty footers | DONE |
| A5 | Switch state and error handling | DONE |
| Gate | Full suite + live checks; STOP | DONE — audit Partial |
| A.6 | Audit residuals (fingerprint completeness, generic errors, docs) | IN PROGRESS |

---

## A1 — Exact old failures (run against `51e0836` before fixes)

Command: `python -m pytest tests/test_repair_a.py -v --tb=short`  
Result on old tree: **8 failed, 2 passed**.

### Evidence pins (passed — document premises, not repairs)

| Test | Observation at `51e0836` |
|------|---------------------------|
| `test_a1_evidence_stale_vs_fresh_sbo_recorded_in_gate_doc` (was disk pin) | On-disk `cache/scenario_data/sbo.npz` end-state **Tf = 544.6488 °C**, **Tc = 539.3829 °C** (≈544.65 / 539.38). Fresh `_run_scenario_ode("sbo")` on HEAD physics: **Tf = 513.5037 °C**, **Tc = 509.0549 °C** (≈513.50 / 509.05). Disk manifest fingerprint `a4da3b54f3ccfb2a` matched `_fingerprint()` — stale cache was considered valid. |
| `test_homepage_all_four_cards_render_required_fields` | Four cards present with title/power/desc substrings; did not prove blank-line HTML integrity. |

### Failures (must pass after A2–A5) — exact messages on old code

| Test | Exact failure on old code |
|------|---------------------------|
| `test_decay_heat_coefficient_change_changes_scenario_fingerprint` | `AssertionError: scenario fingerprint ignored DECAY_HEAT_A change (both='a4da3b54f3ccfb2a')` |
| `test_decay_heat_formula_version_change_changes_scenario_fingerprint` | `AssertionError: scenario fingerprint ignored SCENARIO_PHYSICS_VERSION change (both='a4da3b54f3ccfb2a')` |
| `test_homepage_pwr_and_frc_cards_have_no_blank_line_inside_html` | `AssertionError: PWR card HTML has blank line(s) at [3]` — empty `type_html` interpolates a blank line inside the HTML block (FRC same construction). |
| `test_homepage_msr_subtitle_is_not_a_title_duplicate` | `AssertionError: MSR subtitle duplicates the card title (Molten Salt Reactor): ['MSRE-anchored Molten-Salt Reactor']` |
| `test_compact_kpi_grid_does_not_suppress_honesty_footers` | `assert 'passive' in visible.lower()` — `render_kpi_grid(..., compact=True)` forced `show_footer=False`; no `kl-footer` / no visible passive text. |
| `test_pwr_live_pressurizer_footer_visible_not_tooltip_only` | `AssertionError: compact mode suppressed pressurizer footer` — live PWR pressurizer card had no `kl-footer`; “passive” only in `kl-hover-tip`. |
| `test_sbo_msr_pwr_does_not_leave_scenario_under_operating_snapshot` | After SBO → MSR → PWR: `active_scenario_key is None`, but `last_transient_meta['is_scenario_end_state']` remained True with SBO sol `t_end=3600` and Tf/Tc 544.65/539.38; page showed **Operating snapshot**; charts still used 0–3600 s SBO trajectory. Failure: `assert 'Transient end-state' in body`. |
| `test_failed_scenario_load_does_not_leave_previous_solution_looking_current` | Forced `get_cached_scenario` raise with `/Users/kingkahuna/.../secret_solver.py:99` → user-visible error still contained `/Users/kingkahuna` and `secret_solver.py`; prior SCRAM solution left in session. |

### Root causes confirmed against live tree (no improvisation)

1. **`cache/scenarios.py:_fingerprint`** hashed scenario timing/worth constants + durations only — **no** decay coeffs / formula version / solver settings / source hash.
2. **`ui/homepage.py:_render_reactor_card`** interpolated possibly-empty `type_html` into an indented f-string; MSR type repeated the title phrase.
3. **`ui/kpi_card.py:render_kpi_grid`** with `compact=True` set `show_footer=False` for every card; `.kl-desc` ellipsis-hid footer text.
4. **`ui/app_sections.py:_clear_pwr_transient_overlay`** cleared `active_scenario_key` but **not** `last_transient_sol` / `last_transient_meta` / `last_transient_ode_fp`.
5. **`ui/transient.py`** scenario `except Exception` surfaced `str(exc)` (paths leak) and did not clear the previous solution; `.streamlit/config.toml` lacked `client.showErrorDetails = false`.

---

## A2 — Physics-versioned scenario cache

**Change:** `cache/scenarios.py:_fingerprint` now includes `DECAY_HEAT_A/ALPHA/T_MIN`, `DECAY_HEAT_FORMULA_VERSION`, `SCENARIO_PHYSICS_VERSION`, ODE solver settings, key kinetics/thermal/poison constants, full scenario definition snapshot, and a source hash of thermal/solver/library modules. Reads go through `import config as cfg` so monkeypatches apply.

**Proof (after fix):**
- Decay / version fingerprint tests PASS.
- Pre-A2 fingerprint `a4da3b54f3ccfb2a` rejected for synthetic stale disk (544.65/539.38 °C).
- Fresh `_run_scenario_ode("sbo")` → **513.5037 / 509.0549 °C**.
- Temp-dir cache invalidates when `SCENARIO_PHYSICS_VERSION` is bumped.

**Decision:** Introduced `SCENARIO_PHYSICS_VERSION = "repair-a.1"` and `DECAY_HEAT_FORMULA_VERSION = "ans5.1-finite-irradiation-r2.1"` in `config.py`. Did not commit regenerated `cache/scenario_data/` (gitignored).

---

## A3 — Homepage HTML

- Cards built from non-empty parts joined by `\n` (no blank-line interpolation).
- MSR type → `MSRE-anchored circulating-fuel core` (no title duplicate).
- Live: all four cards, zero blank lines inside HTML blocks.

---

## A4 — Visible honesty footers

- Compact KPI grid preserves `show_footer` (default True).
- `.kl-desc` wraps (no ellipsis hide).
- Pressurizer label: `Pressurizer pressure · passive`; footer carries passive/display-only text.
- Live: pressurizer footer + passive visible; centerline APPROXIMATION and xenon footer text visible outside tips.

---

## A5 — Switch state and error handling

- `_clear_pwr_transient_overlay` clears full derived PWR transient/scenario state.
- Family switch shows `st.spinner("Loading … twin…")` (no claim that greyed-DOM is fixed).
- Scenario/snapshot/integration failures: sanitize paths via `_user_safe_error`, clear derived sol, set `pwr_solve_failed` warning; developer `_LOG.exception` retained.
- `.streamlit/config.toml`: `[client] showErrorDetails = false`.

---

## Decisions Cursor made that this brief did not specify

- Fingerprint also hashes `physics/thermal_hydraulics.py`, `models/pwr/thermal.py`, `solvers/short_scale.py`, and `scenarios/library.py`.
- Included `K_XE`/`K_SM`/`RHO_EXCESS_BOC_PCM` and solver rtol/atol in the fingerprint payload.
- MSR subtitle replacement wording: `MSRE-anchored circulating-fuel core`.
- A1 stale-disk evidence pinned in this gate doc (and a gate-doc assertion test) because `cache/scenario_data/` is gitignored and gets recomputed after fingerprint changes.
- Switch strategy = **clear full derived state** (not preserve-with-label).
- Exception handling: catch specific types first, then sanitized unexpected `Exception`; always clear sol on failure.

---

## Commits

| Step | Commit | Message |
|------|--------|---------|
| A1 | `5837d2c` | `repair-a step-a.1: failing tests + gate failure log` |
| A2 | `32d12ed` | `repair-a step-a.2: physics-versioned scenario cache fingerprint` |
| A3 | `e1299f2` | `repair-a step-a.3: homepage card HTML without blank-line leak` |
| A4 | `89e73a2` | `repair-a step-a.4: keep honesty footers visible in compact KPIs` |
| A5 | `bbafce8` | `repair-a step-a.5: clear switch state + sanitize solve errors` |

---

## Full suite

| | Count |
|--|------:|
| Baseline (`51e0836` audit) | 1,026 passed, 0 failed, 3 xfailed, 8,092 warnings |
| After Phase A | **1,038 passed, 0 failed, 3 xfailed, 8,193 warnings** |

**Delta explained:** +12 tests from `tests/test_repair_a.py`. Warning count +101 — same Helion Bosch-Hale out-of-range and pytest-10 class-fixture deprecation classes observed at baseline; no new failure class.

---

## Live-app checks (exact values)

| Check | Result |
|-------|--------|
| Homepage four cards | PWR / MSR / Tokamak / FRC: title + meta + desc present; **0 blank lines** in card HTML; MSR meta `MSRE-anchored circulating-fuel core` (not title duplicate). |
| PWR footers / pressurizer | Label contains **passive**; `kl-footer` present; passive in visible footer (not tip-only); centerline APPROXIMATION + xenon footer visible. |
| SBO fresh | ODE + live load: **Tf = 513.5037 °C**, **Tc = 509.0549 °C**, t_end 3600 s; Transient end-state title while active. (Old stale pair was 544.65 / 539.38.) |
| SBO → MSR → PWR | `active_scenario_key=None`; sol is **300 s** slider ODE (not 3600); **Operating snapshot** only; no `0–3600`; `is_scenario_end_state` absent. |
| Forced failure | Error: `Scenario load failed — previous results cleared. (scenario boom at <path>)`; **no** `/Users/kingkahuna` or `secret_solver.py` in user text; warning about unavailable snapshot; prior SCRAM not left labelled as current scenario. |

---

## Remaining defects / unverified surfaces (by name)

- Greyed-DOM flash on reactor switch: spinner added; **not** claimed fixed (brief).
- Card-contract / status semantics (MSR Net Electric TRIP, deep-negative ρ as NORMAL, etc.): **Phase B**, not A.
- DNBR validity domain / zero-flow banner: **Phase C**.
- Scenario disclosure / one excess calibration / decay citation honesty: **Phase D**.
- Browser live Streamlit (non-AppTest) visual QA of homepage raw-tag rendering: AppTest + HTML construction verified; native browser pixel check not run in this session.

---

## Clean pass?

**Phase A is a clean pass for its scoped checklist** (A1–A5 + suite + live AppTest checks above). A green suite alone would not have been enough; the named A1 failures were shown on old code and pass now, and live values match the brief’s SBO targets.

**Not tagged `repair-a` yet** — awaiting Tyler approval per brief rule 8.
