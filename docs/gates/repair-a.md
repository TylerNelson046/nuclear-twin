# Gate: repair-a (Phase A — Cache, visible regressions, state integrity)

**Starting commit:** `51e0836ded5016c1781a20bfed7ef6bf5a8038cb` (`phase-r6` on `production`)  
**Pre-A.6 ending commit (first independent audit):** `66aee16`  
**A.6 ending commit:** `5c28ed8`  
**A.6.5 ending commit:** `87034d8` (code/docs); gate-pin may follow as HEAD  

**Brief:** `RRepair.md` Phase A (+ A.6 / A.6.5)  
**Status:** Independent audit = **Partial**. A.6.5 complete — awaiting Tyler. **Do not tag `repair-a`.**

**Pre-A.6 LOC vs `51e0836`:** **+1,346 / −95** (11 files).  
**Pre-A.6 suite:** 1,038 passed, 0 failed, 3 xfailed, **8,193 warnings**.  
**Post-A.6 suite (`5c28ed8`):** 1,051 passed, 0 failed, 3 xfailed, 8,193 warnings.  
**Post-A.6.5 suite:** **1,052 passed, 0 failed, 3 xfailed, 8,193 warnings** (+1 A.6.5 test).

---

## Checklist

| Step | Intent | Status |
|------|--------|--------|
| A1–A5 + A gate | See prior sections | DONE — audit Partial |
| A.6.1–A.6.4 | Audit residuals | DONE |
| A.6 gate | Suite + STOP | DONE at `5c28ed8` |
| A.6.5.1 | Failing test: `physics/constants.py` fingerprint | DONE |
| A.6.5.2 | Hash `physics/constants.py`; import-graph statement | DONE |
| A.6.5.3 | Appendix A verbatim; gate HEAD wording; browser QA unverified | DONE |
| A.6.5 gate | Phase A tests + full suite; STOP | DONE — awaiting Tyler |

---

## A1 evidence (retained)

On-disk audit SBO end-state at `51e0836`: **Tf = 544.6488 °C**, **Tc = 539.3829 °C** (≈544.65 / 539.38). Fresh HEAD ODE: **Tf = 513.5037 °C**, **Tc = 509.0549 °C** (≈513.50 / 509.05). Pre-A2 fingerprint `a4da3b54f3ccfb2a`.

---

## A.6.5 — `physics/constants.py` fingerprint + Appendix A

### Failing-before (exact)

| Test | Failure on `5c28ed8` / pre-fix |
|------|--------------------------------|
| `test_a65_physics_constants_fuel_temp_ref_bytes_invalidate_fingerprint` | `AssertionError: physics/constants.py not in _FINGERPRINT_SOURCE_FILES` |
| `test_a6_fingerprint_sources_include_config_cache_and_pwr_models` | `fingerprint source list missing: ['constants.py']` |

### Fix

- Added `physics/constants.py` to `_FINGERPRINT_SOURCE_FILES`.
- Bumped `SCENARIO_PHYSICS_VERSION` to `"repair-a.6.5"`.
- Appendix A in `RRepair.md` replaced with Tyler's exact checklist (verbatim).

### Scenario import-graph trace (A.6.5)

AST walk from `cache/scenarios.py` → `scenarios/library.py` → `solvers/short_scale.py` → PWR models / config / physics. **Local modules that can change a scenario ODE solution:**

| Module | Role | Fingerprinted? |
|--------|------|----------------|
| `cache/scenarios.py` | cache + fingerprint + ODE launch | yes |
| `config.py` | constants vault / re-exports | yes |
| `physics/constants.py` | design baseline incl. `fuel_temp_ref_C` → `T_FUEL_REF` | **yes (A.6.5)** |
| `physics/thermal_hydraulics.py` | decay-heat correlation used by scenarios | yes |
| `models/pwr/kinetics.py` | point kinetics + feedbacks | yes |
| `models/pwr/xenon.py` | Xe/I Bateman | yes |
| `models/pwr/samarium.py` | Sm/Pm Bateman | yes |
| `models/pwr/rods.py` | rod worth (scenario drivers / short-scale) | yes |
| `models/pwr/thermal.py` | fuel/coolant ODEs + decay_heat wrapper | yes |
| `solvers/short_scale.py` | Radau assembly / steady state | yes |
| `scenarios/library.py` | scenario defs + drivers | yes |

**Other local modules on the import graph that cannot change a scenario solution** (package docstrings / re-exports only — not hashed):

- `models/pwr/__init__.py` — comment-only package marker
- `physics/__init__.py` — re-exports `constants` only

**Local modules intentionally not on the scenario ODE path** (UI / other families / unused by `run_pwr_short`): e.g. `models/pwr/efficiency.py`, `models/pwr/flux_shape.py`, MSR/Tokamak/Helion trees, `ui/*`. Changing them cannot alter a cached scenario solution; they are not hashed.

**Statement:** After A.6.5, every local module that can change a scenario ODE solution is in `_FINGERPRINT_SOURCE_FILES` (plus the payload constants). No other first-party module on the traced graph can change a scenario solution without being either hashed or a trivial `__init__` as listed above.

---

## Commits (A.6.5)

| Step | Commit | Message |
|------|--------|---------|
| A.6.5.1 | `353007a` | failing test for physics/constants fingerprint gap |
| A.6.5.2 | `87034d8` | hash physics/constants.py; Appendix A verbatim |

---

## Live-app checks

| Check | Status |
|-------|--------|
| AppTest homepage / PWR footers / SBO / switch / forced failure | Verified in Phase A / A.6 (AppTest) |
| **Browser live QA** (native Streamlit in a real browser: homepage raw-tag rendering, footer readability, switch spinner/greyed-DOM) | **Unverified** — not run in this campaign |

---

## Remaining / unverified

- Browser live QA (named above).
- Greyed-DOM on switch not claimed fixed.
- Appendix A items assigned to Phases B–F (not started).
- No `repair-a` tag; `main` not fast-forwarded.

---

## Clean pass?

**A.6.5 scoped items: yes** once suite is green.  
**Tag `repair-a`: still not a clean close** until Tyler approves after this Partial audit cycle. Independent audit remains **Partial** until sign-off.
