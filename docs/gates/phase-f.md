# Phase F gate — final cleanup (RRepair.md Phase F + Appendix A Phase F)

Branch `phase-f-final-cleanup`, started from production `9b32a0f`. Scope: Phase F only. No Phase 9, game mode,
deployment, merge or tag. Physics, Snapshot behaviour and Live Plant physics are unchanged; the only config value
that moved is `LIVE_HERO_POWER_YMAX_PCT` (115 → 100, a chart frame).

**Verdict: NOT yet a clean pass.** The first submission (`95e3258`) failed an independent audit (1 failed test, wrong
counts, overclaimed dead-code result, incomplete inventory/register, stale docs, weak tests, unchecked below-the-fold
QA). The corrective pass below addresses each blocker; it awaits independent re-audit. This record does not declare
Phase F accepted.

## Commits

| Commit | Content |
|---|---|
| `6ee44bc` | F1 — delete function-dead lifetime / multi-pulse / load-follow / sweep machinery + audit tooling |
| `b656b43` | F1/F4 — dead constants/blurbs/assumptions, layering, deps, scoped warnings, slider tooltips, Helion fixes |
| `824b719` | F2/F3 — derivations register + chips, card inventory, docs resync, gate record |
| `95e3258` | F4 — polish, tooltip focus fix, Tokamak bar range, hero frame, replaced tautological tests (**audited: not green**) |
| corrective commits | the six audit blockers (see “Corrective pass”); hashes are in `git log phase-f-final-cleanup` after `95e3258` |

## Numbers (measured, same method both sides)

| | Start `9b32a0f` | `95e3258` (audited) | Now |
|---|---|---|---|
| Production `.py` (excl. tests/scripts) | 33,573 lines / 96 files | 26,866 lines | 26,442 lines |
| `pytest -q` | 1190 passed, 3 xfailed | **1 failed**, 1148 passed, 3 xfailed | **1135 passed, 3 xfailed, 0 failed** |
| Warnings | 10,486 | 2 | 2 |
| Test defs (`def test_*`, `git grep`) | 911 | 834 | 821 |

Test-def identity delta, matched by (file, name): `9b32a0f → 95e3258` = **123 deleted / 46 added**;
`9b32a0f → now` = **145 deleted / 55 added** (moves between files count as delete+add). Passed count falls
1190 → 1135 because tests of deleted machinery were deleted with it and parametrised/duplicated tests were collapsed
(`1148 → 1135` in the corrective pass: dead-helper tests and string-presence tests removed; 11 behavioural tests added).

Corrections to the earlier record: the shutdown-margin **card never existed** (only a dead display-mode branch and
the visible “limit” row, which remains); SQLAlchemy and Numba were **already absent** (only `h5py`, `pandas` were
removed); the live Helion levers are L1 (η_recover), L3 (T_i/T_e) and η_circuit — `f_rep` is not a live lever.

**Warning delta (10,486 → 2):** the Bosch–Hale `[H-12]` out-of-range advisory fired in sweeps. It is **kept in
physics** and filtered in `pyproject.toml` only by exact message + module; a test proves it is still raised. The 2
remaining are intentional out-of-range cases in `tests/helion/test_reactivity.py`.

## Corrective pass (audit blockers)

1. **Gate/suite.** `scripts/name_audit.py` now honours `noqa`. `scripts/_files.py::py_files` takes the union of
   tracked + untracked git files with a filesystem-walk fallback and a minimum-count guard, so a missing `.git` or
   untracked files can no longer make a guard vacuous (`test_file_discovery_is_not_vacuous_and_sees_untracked_files`).
   One further regression found by the final full run (`test_r6_derivations`, chip moved from `[T-2]` to `[T-7]`)
   was fixed by correcting the test to the right equation labels.
2. **Dead code.** `scripts/app_graph_audit.py` resolves imports/aliases/re-exports; bare imports, `__main__` and name
   collisions earn no credit. First honest result: **52** app-unreachable production defs (not “4 helpers”). 22 were
   deleted or moved to `tests/support.py`; **30 are retained, each with a named spec-gate justification and its
   exercising test** in `_RETAINED_SPEC_GATE_REFERENCES` (`tests/test_phase_f_cleanup.py`): 21 are test-only
   (Helion Steps 4–10 gate references, `trenta_reference_state`, cold-recovery guardrail, `_k_fuel_phonon_term`) and
   **9 are not even called by a test as an entry point** — they are dataclass/helper internals of those same gate
   modules (`AnchorMetric`, `AnchorEvaluation`, `CalibrationReport`, `_rel_err`, `_metric`, `effective_line_density`,
   `_x_s_sq`, `compression_ode_rhs`, `ColdRecoveryBaseline`). They are kept only as parts of the spec-gate reference
   implementations, not because they are live. This is a decision for the reviewer; deleting them would require
   deleting the Step 4–10 gate tests. Dead shutdown-margin branches (`display_mode`) deleted. Residual MSR
   load-following / corrosion / graphite claims removed from the homepage and guides (`test_live_docs_carry_no_stale_claims`).
3. **Card inventory.** `docs/CARD_INVENTORY.md` is regenerated from the real production render path for the
   homepage, PWR (scenario / N/A / invalid variants), MSR (incl. compare-cycle), Tokamak ITER, SPARC solo, Compare
   cascade and Helion, with exact limits, warn/trip, unit, kind, source and status function, direction and
   inclusivity; no SPARC dedupe; k warn is printed as 1.002004; informational cards print no fake warn/NORMAL; Helion has
   a kind/source/threshold contract. `test_card_inventory_regeneration_has_no_drift` fails if it goes stale.
4. **Derivations.** Pressurizer slope is recorded as live. Added scenario constants, Phase 8 illustrative values,
   `flow_frac**0.3`, inline Doppler/MTC clamps, flux shape, Helion overheads/ceiling, Tokamak uptime/CF/limits;
   efficiency/Live Plant chips added; Q95/f_prof chips fixed. `test_register_values_match_the_live_config_values`
   machine-checks values, and `test_marker_rows_literals_appear_in_their_files` checks hand-registered inline
   literals. **Scope:** the scanner discovers only labelled *vault* constants; inline literals are covered only where
   a `path::marker` row was registered by hand.
5. **Docs.** README, PHYSICS_ORIENTATION, NewAdditions, PROJECT_STATE, CLAUDE.md, cursorrules, Helion docs and
   UI_REDESIGN_PLAN resynced (Phase 8 is shipped, not gated; no zoom/ghost/repeat-pulse/sweeps/60-year baseline;
   deep-subcritical is SHUTDOWN/NORMAL not WARNING; no live f_rep). The verification chain is recorded without
   overclaiming: Dec 8 diagnostic → plan → `NewAdditions.md` R0–R6 → independent audit of `phase-r6` → `RRepair.md`
   A–E → Phase 8 (`9b32a0f`) → Phase F → independent audit (6 blockers) → this repair → **re-audit pending**.
6. **Tests/legend/QA.** The Tokamak Compare test now asserts the Compare page was rendered (not SPARC single). The
   waterfall test reconciles components against the production `_pwr_rhs` instead of a sum defined as the total.
   Helion net-energy legend geometry is now computed and tested to sit inside the canvas (old `y=-0.9` in a 190 px
   figure was off-canvas).

## F1 Deleted capabilities (consequence recorded)
Deleted (26 files): `physics/helion/{breeding,fuel_cycle,lifetime,multi_pulse}.py`, `physics/msr/load_follow.py`,
`solvers/{zoom,helion_zoom}.py`, `ui/{helion_cadence_sweep,helion_eta_dec_sweep,helion_ghost,helion_system_power,
helion_two_axis_readout,physics_docs}.py` and their tests; dead constants (`pcm`, `LAMBDA_PA233`, `CR_TARGET_THORIUM`,
`PHI_GRAPH_LIMIT_MSR`, …), blurb keys, assumptions, KPI factories, per-rerun `importlib.reload(config)`, deps `h5py`, `pandas`.
- Helion Mode B (multi-pulse), Mode C (lifetime/breeding), lever L4 (fuel cycle); live Helion is single-pulse with
  L1, L3 and η_circuit.
- MSR load-following view and `[M-22a–j]` implementation (equations stay in the guide, chipped “documented model —
  not exposed in UI”). Helion HDF5 save/load.
All were unreachable from `app.py` (audit-verified). Layering: `solvers/helion_modes.py` moved out of `ui/`; `sim_runner`,
`config`, physics, solvers import nothing from `ui` (tested).

## F4 Polish / test debt
| Item | Evidence → fix |
|---|---|
| Slider range/unit/step | tooltips lacked step/range → `ui/slider_help.ranged_slider` on all sliders; AppTest compares tooltip numbers to the real widget min/max/step |
| Tooltip focus sticking | **Real Chrome, old build:** after click + leave the tooltip stayed `visible/opacity 1`; new: `hidden/0` (`:focus-visible`) |
| Tokamak limit bar clipped | fixed `[0,1.3]` clipped a 2.4× bar → axis `max(1.3, 1.2·max)` |
| Full-session reset | added on homepage and every reactor sidebar; tested |
| Helion `η_recover` banner | Streamlit default+Session-State warning → default from session state; tested for every family |
| Helion net-energy legend | overlapped/clipped (and later found off-canvas by geometry) → legend below axis, explicit geometry test |
| Phase 8 hero frame | fixed 0–100 %, extended ×1.12 only when data exceed it |
| Phase 8 AUTO overflow | `OverflowError` at log-power > ~709 → NaN rejection identical to manual RHS (no physics change) |
| Event markers / alarms | cap disclosed on chart; alarms stamped at the first solver sample where seen |

## Live verification
AppTest (every family, switching, Restore, Reset) — **not pixel QA**. **Real browser:** headless Google Chrome over CDP
at **1440×900** desktop (the IDE-embedded browser cannot render a desktop width). Checked in the corrective pass,
including below the fold: PWR Live Plant hero (axis 0–100), PWR Snapshot scenarios and N/A / invalid-domain states,
extreme slider values, the Tokamak limit-bar chart (not clipped), tooltip click/leave (hidden after leave), and the
Helion net-energy legend (inside the canvas). First pass also covered homepage, MSR, Tokamak ITER/SPARC/Compare,
Helion ledger, Reset → homepage. No exception element, raw HTML, `Traceback`/`NaN`/`undefined` in visible text.

## Not verified / remaining
- Pixel QA is a point-in-time check at 1440×900 only (no narrow/mobile widths).
- Cosmetic, pre-existing: PWR Live Plant “Mode: MANUAL/LATCHED” label floats beside the Rod AUTO toggle.
- The 9 internals listed under dead code are retained by decision, pending reviewer agreement.
- Commits are grouped by area; only the branch head is a verified-green tree.
