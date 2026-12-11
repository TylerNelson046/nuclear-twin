# Gate: repair-a (Phase A — Cache, visible regressions, state integrity)

**Starting commit:** `51e0836ded5016c1781a20bfed7ef6bf5a8038cb` (`phase-r6` on `production`)  
**Pre-A.6 ending commit (independent audit):** `66aee16`  
**A.6 ending commit:** _(see Commits; HEAD after A.6.4 docs)_  
**Brief:** `RRepair.md` Phase A (+ A.6)  
**Status:** Independent audit = **Partial**. A.6 code residuals done — awaiting Tyler. **Do not tag `repair-a`.**

**Pre-A.6 LOC vs `51e0836`:** **+1,346 / −95** (11 files) — corrected (earlier gate text wrongly said +1,286).  
**Pre-A.6 suite:** 1,038 passed, 0 failed, 3 xfailed, **8,193 warnings**.  
**Post-A.6 suite:** **1,051 passed, 0 failed, 3 xfailed, 8,193 warnings** (+13 A.6 tests; warning count unchanged).

---

## Checklist

| Step | Intent | Status |
|------|--------|--------|
| A1 | Failing tests first; record exact old failures | DONE |
| A2 | Physics-versioned scenario cache | DONE |
| A3 | Homepage HTML | DONE |
| A4 | Visible honesty footers | DONE |
| A5 | Switch state and error handling | DONE |
| Gate | Full suite + live checks | DONE — audit Partial |
| A.6.1 | Failing tests for audit residuals | DONE |
| A.6.2 | Complete fingerprint (CP_FUEL, BETA_GROUPS, sources) | DONE |
| A.6.3 | Generic solve-failure message; switch/centerline | DONE |
| A.6.4 | Docs / RRepair sync | DONE (Appendix A blocked — see below) |
| A.6 gate | Suite + STOP | DONE — awaiting Tyler |

---

## A1 — Exact old failures (against `51e0836`)

See prior sections historically recorded. Summary: 8 failed / 2 passed on old tree for fingerprint decay gap, homepage blank lines + MSR subtitle, compact footers, SBO→MSR→PWR leak, forced-failure path leak. Stale SBO disk **544.6488 / 539.3829 °C** vs fresh **513.5037 / 509.0549 °C**; pre-A2 fingerprint `a4da3b54f3ccfb2a`.

---

## A2–A5 (summary)

- Fingerprint gained decay coeffs / formula version / solver / scenario defs / partial source hash (incomplete per audit — closed in A.6).
- Homepage cards built from non-empty parts; MSR subtitle de-duplicated.
- Compact KPIs keep honesty footers; pressurizer shows passive.
- Family switch clears derived transient state; spinner on switch; `client.showErrorDetails = false`.
- Path-regex sanitization was interim (A5) — **replaced in A.6** by generic message.

---

## A.6 — Independent audit residuals

### A.6.1 failing tests (exact old failures on `66aee16` / pre-fix)

| Test | Exact failure |
|------|----------------|
| `test_a6_cp_fuel_change_changes_scenario_fingerprint` | `AssertionError: scenario fingerprint ignored CP_FUEL change` |
| `test_a6_beta_groups_change_changes_scenario_fingerprint` | `AssertionError: scenario fingerprint ignored BETA_GROUPS change` |
| `test_a6_fingerprint_sources_include_config_cache_and_pwr_models` | `missing: ['config.py', 'kinetics.py', 'rods.py', 'samarium.py', 'scenarios.py', 'xenon.py']` |
| `test_a6_kinetics_source_bytes_change_invalidates_fingerprint` | `AssertionError: kinetics.py not in _FINGERPRINT_SOURCE_FILES` |
| `test_a6_user_facing_solve_error_is_generic_for_path_variants[...]` | `ImportError: cannot import name 'USER_SAFE_SOLVE_FAILURE'` (path-regex still returned exception text) |
| `test_a6_live_forced_failure_shows_only_generic_message` | same ImportError / non-generic error copy |
| `test_a6_family_switch_clears_pwr_solve_failed` | `pwr_solve_failed` not cleared by `_clear_pwr_transient_overlay` |
| `test_a6_centerline_has_no_bare_silent_exception` | bare `except Exception: T_centerline = nan` still present |

### A.6.2 fingerprint completeness

`_FINGERPRINT_SOURCE_FILES` now includes: `config.py`, `cache/scenarios.py`, `physics/thermal_hydraulics.py`, `models/pwr/{kinetics,xenon,samarium,rods,thermal}.py`, `solvers/short_scale.py`, `scenarios/library.py`.

Payload also includes `CP_FUEL`, `CP_COOLANT`, `M_FUEL`, `M_COOLANT`, `R_FC`, `BETA_GROUPS`, `LAMBDA_GROUPS`.

`SCENARIO_PHYSICS_VERSION = "repair-a.6"`.  
`DECAY_HEAT_FORMULA_VERSION = "finite-irradiation-3term-r2.1"` — **project formula-id only; no ANS provenance claim.**

### A.6.3 generic errors

`USER_SAFE_SOLVE_FAILURE = "Solve failed. Details are available in the application logs."`  
`_user_safe_error(exc)` returns that constant; callers `_LOG.exception` the real error.

### A.6.4 switch + centerline

`_clear_pwr_transient_overlay` pops `pwr_solve_failed`.  
Centerline uses `(RuntimeError, ValueError, ZeroDivisionError, TypeError)` + `_LOG.warning`.

### A.6.5 Appendix A sync

**Blocked:** updated brief attachment with canonical Appendix A was not in the workspace. `RRepair.md` records A.6 residuals and an Appendix A placeholder that refuses to invent the checklist. Re-attach to complete.

---

## Decisions Cursor made that this brief did not specify

- Also fingerprint `LAMBDA_GROUPS`, `CP_COOLANT`, `M_FUEL`, `M_COOLANT`, `R_FC` (thermal/kinetics companions of CP_FUEL / BETA_GROUPS).
- Kept `thermal_hydraulics.py` / `short_scale.py` / `library.py` in the source hash set from A2.
- Generic message wording as quoted above.
- Appendix A not fabricated.

---

## Commits

| Step | Commit | Message |
|------|--------|---------|
| A1 | `5837d2c` | failing tests + gate failure log |
| A2 | `32d12ed` | physics-versioned scenario cache fingerprint |
| A3 | `e1299f2` | homepage card HTML without blank-line leak |
| A4 | `89e73a2` | keep honesty footers visible in compact KPIs |
| A5 | `bbafce8` | clear switch state + sanitize solve errors |
| A gate | `66aee16` | record Phase A suite counts and live-check values |
| A.6.1 | `eaee078` | failing tests for A.6 audit residuals |
| A.6.2 | `b1079a4` | complete scenario fingerprint sources and thermal/kinetics inputs |
| A.6.3 | `118ffa1` | generic solve-failure copy; clear failed flag on switch |
| A.6.4 | _(this)_ | RRepair A.6 + gate doc corrections |

---

## Live-app checks (Phase A — still valid after A.6)

| Check | Result at A gate / reconfirmed intent |
|-------|--------|
| Homepage | Four cards; 0 blank lines; MSR meta not title-duplicate |
| PWR footers | Pressurizer passive visible in label/footer |
| SBO fresh | **513.5037 / 509.0549 °C** (not 544.65 / 539.38) |
| SBO→MSR→PWR | Derived state cleared; 300 s operating ODE |
| Forced failure | Generic message only; no path/exception text |

---

## Remaining defects / unverified

- **Appendix A exact checklist text** not synced (attachment missing).
- Greyed-DOM on switch not claimed fixed.
- Phase B–F untouched.
- No `repair-a` tag; `main` not fast-forwarded.

---

## Clean pass?

**Phase A + A.6 code residuals: yes for the scoped A.6 checklist items that could be verified.**  
**Campaign tag `repair-a`: not a clean close** until Tyler supplies Appendix A (or explicitly waives) and approves. Independent audit remains **Partial** until that sign-off.
