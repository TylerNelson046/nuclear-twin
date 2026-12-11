# Gate: repair-a (Phase A — Cache, visible regressions, state integrity)

**Starting commit:** `51e0836ded5016c1781a20bfed7ef6bf5a8038cb` (`phase-r6` on `production`)  
**Brief:** `RRepair.md` Phase A  
**Status:** A1 failing tests recorded against old code — production fixes follow in A2–A5.

---

## Checklist

| Step | Intent | Status |
|------|--------|--------|
| A1 | Failing tests first; record exact old failures | DONE |
| A2 | Physics-versioned scenario cache | DONE |
| A3 | Homepage HTML | DONE |
| A4 | Visible honesty footers | DONE |
| A5 | Switch state and error handling | DONE |
| Gate | Full suite + live checks; STOP | pending |

---

## A1 — Exact old failures (run against `51e0836` before fixes)

Command: `python -m pytest tests/test_repair_a.py -v --tb=short`  
Result on old tree: **8 failed, 2 passed**.

### Evidence pins (passed — document premises, not repairs)

| Test | Observation at `51e0836` |
|------|---------------------------|
| `test_a1_evidence_on_disk_sbo_is_stale_vs_fresh_head` | On-disk `cache/scenario_data/sbo.npz` end-state **Tf = 544.6488 °C**, **Tc = 539.3829 °C** (≈544.65 / 539.38). Fresh `_run_scenario_ode("sbo")` on HEAD physics: **Tf = 513.5037 °C**, **Tc = 509.0549 °C** (≈513.50 / 509.05). Disk manifest fingerprint `a4da3b54f3ccfb2a` matches `_fingerprint()` — stale cache is considered valid. |
| `test_homepage_all_four_cards_render_required_fields` | Four cards present with title/power/desc substrings; does not prove blank-line HTML integrity. |

### Failures (must pass after A2–A5)

| Test | Exact failure on old code |
|------|---------------------------|
| `test_decay_heat_coefficient_change_changes_scenario_fingerprint` | `AssertionError: scenario fingerprint ignored DECAY_HEAT_A change (both='a4da3b54f3ccfb2a')` |
| `test_decay_heat_formula_version_change_changes_scenario_fingerprint` | `AssertionError: scenario fingerprint ignored SCENARIO_PHYSICS_VERSION change (both='a4da3b54f3ccfb2a')` |
| `test_homepage_pwr_and_frc_cards_have_no_blank_line_inside_html` | `AssertionError: PWR card HTML has blank line(s) at [3]` — empty `type_html` interpolates a blank line inside the HTML block (FRC same construction). |
| `test_homepage_msr_subtitle_is_not_a_title_duplicate` | `AssertionError: MSR subtitle duplicates the card title (Molten Salt Reactor): ['MSRE-anchored Molten-Salt Reactor']` |
| `test_compact_kpi_grid_does_not_suppress_honesty_footers` | `assert 'passive' in visible.lower()` — `render_kpi_grid(..., compact=True)` forces `show_footer=False`; no `kl-footer` / no visible passive text. |
| `test_pwr_live_pressurizer_footer_visible_not_tooltip_only` | `AssertionError: compact mode suppressed pressurizer footer` — live PWR pressurizer card has no `kl-footer`; “passive” exists only in `kl-hover-tip`. |
| `test_sbo_msr_pwr_does_not_leave_scenario_under_operating_snapshot` | After SBO → MSR → PWR: `active_scenario_key is None`, but `last_transient_meta['is_scenario_end_state']` remains True with SBO sol `t_end=3600` and Tf/Tc 544.65/539.38; page shows **Operating snapshot** (not Transient end-state); charts still use 0–3600 s SBO trajectory. Failure: `assert 'Transient end-state' in body`. |
| `test_failed_scenario_load_does_not_leave_previous_solution_looking_current` | Forced `get_cached_scenario` raise with `/Users/kingkahuna/.../secret_solver.py:99` → user-visible error still contains `/Users/kingkahuna` and `secret_solver.py`; prior SCRAM solution left in session. |

### Root causes confirmed against live tree (no improvisation)

1. **`cache/scenarios.py:_fingerprint`** (lines 59–83) hashes scenario timing/worth constants + durations only — **no** `DECAY_HEAT_A` / `DECAY_HEAT_ALPHA` / formula version / solver settings / source hash.
2. **`ui/homepage.py:_render_reactor_card`** interpolates possibly-empty `type_html` into an indented f-string, leaving a blank line for PWR/FRC; MSR `REACTORS["MSR"]["type"]` repeats the title phrase.
3. **`ui/kpi_card.py:render_kpi_grid`** with `compact=True` sets `show_footer=False` for every card.
4. **`ui/app_sections.py:_clear_pwr_transient_overlay`** clears `active_scenario_key` / `pending_scenario` but **not** `last_transient_sol` / `last_transient_meta` / `last_transient_ode_fp`.
5. **`ui/transient.py`** scenario `except Exception` surfaces `str(exc)` (paths leak) and does not clear or relabel the previous solution; `.streamlit/config.toml` has no `client.showErrorDetails = false`.

---

## A2 — Physics-versioned scenario cache

**Change:** `cache/scenarios.py:_fingerprint` now includes `DECAY_HEAT_A/ALPHA/T_MIN`, `DECAY_HEAT_FORMULA_VERSION`, `SCENARIO_PHYSICS_VERSION`, ODE solver settings, key kinetics/thermal/poison constants, full scenario definition snapshot, and a source hash of thermal/solver/library modules. Reads go through `import config as cfg` so monkeypatches apply.

**Proof:**
- Decay / version fingerprint tests now PASS.
- Audit disk manifest `a4da3b54f3ccfb2a` ≠ new fingerprint → `_disk_cache_valid()` is False (stale 544.65/539.38 °C not served).
- Fresh `_run_scenario_ode("sbo")` → **513.50 / 509.05 °C**.
- Temp-dir cache invalidates when `SCENARIO_PHYSICS_VERSION` is bumped.

**Decision:** Introduced `SCENARIO_PHYSICS_VERSION = "repair-a.1"` and `DECAY_HEAT_FORMULA_VERSION = "ans5.1-finite-irradiation-r2.1"` in `config.py` as the deliberate cache/physics version knobs the brief required. Did not commit regenerated `cache/scenario_data/` (gitignored).

---

## Decisions Cursor made that the brief did not specify

- Fingerprint also hashes `physics/thermal_hydraulics.py`, `models/pwr/thermal.py`, `solvers/short_scale.py`, and `scenarios/library.py` so RHS/driver edits invalidate cache without a constant change.
- Included `K_XE`/`K_SM`/`RHO_EXCESS_BOC_PCM` and solver rtol/atol in the payload (affect scenario end-states).

---

## Commits

| Step | Commit | Message |
|------|--------|---------|
| A1 | `5837d2c` | `repair-a step-a.1: failing tests + gate failure log` |
| A2 | _(this commit)_ | `repair-a step-a.2: physics-versioned scenario cache fingerprint` |
| A3 | _(this commit)_ | `repair-a step-a.3: homepage card HTML without blank-line leak` |
| A4 | _(this commit)_ | `repair-a step-a.4: keep honesty footers visible in compact KPIs` |
| A5 | _(this commit)_ | `repair-a step-a.5: clear switch state + sanitize solve errors` |

---

## Live-app checks (gate)

_(pending after A2–A5)_

- [ ] Homepage all four cards readable; no raw tags; MSR subtitle not duplicative
- [ ] PWR footers / pressurizer passive visible
- [ ] SBO fresh-cache values ≈ 513.50 / 509.05 °C (subject to later physics)
- [ ] SBO → MSR → PWR: no scenario under Operating snapshot
- [ ] Forced failure state if safely reproducible
