# Phase F gate — final cleanup (RRepair.md Phase F + Appendix A Phase F)

Branch `phase-f-final-cleanup`, started from production `9b32a0f`. Scope: Phase F only. No Phase 9, game mode,
deployment, merge or tag. Physics, Snapshot behaviour and Live Plant physics are unchanged; the only config value
that moved is `LIVE_HERO_POWER_YMAX_PCT` (115 → 100, a chart frame).

**Verdict: not yet accepted — awaiting independent re-audit.** `95e3258` failed audit 1 (1 failed test, wrong counts,
overclaimed dead-code result, incomplete inventory/register, stale docs, weak tests, unchecked below-the-fold QA);
`a0a37ca` was re-audited and a narrower set of defects (inventory double capture, register guard holes, wrong
justification files/steps, stale docs, a test that did not exist, no committed browser evidence) was fixed in
corrective pass 2 below. This record does not declare Phase F accepted.

## Commits (exact)

| Commit | Content |
|---|---|
| `6ee44bc` | F1 — delete function-dead lifetime / multi-pulse / load-follow / sweep machinery + audit tooling |
| `b656b43` | F1/F4 — dead constants/blurbs/assumptions, layering, deps, scoped warnings, slider tooltips, Helion fixes |
| `824b719` | F2/F3 — derivations register + chips, card inventory, docs resync, gate record |
| `95e3258` | F4 — polish, tooltip focus fix, Tokamak bar range, hero frame, tautological tests replaced (**audit 1: 1 failed test**) |
| `7ee39db` `c34c920` `a96de7c` `7e2c766` `a0a37ca` | Corrective pass 1 (six audit blockers; suite green at `a0a37ca`: 1135 passed, 3 xfailed) |
| `8537bdd` `154c727` `02815b7` `c6d1028` | Corrective pass 2 (this record's blockers 1–4; see below) |
| *(final commit on the branch)* | Browser evidence `docs/gates/phase-f-qa/` + this gate record |

## Numbers (measured, same method both sides)

Convention: "production" = tracked-or-untracked `*.py` excluding `tests/`, `scripts/` and `conftest.py`
(`scripts/_files.py::py_files`). "Test defs" = `def test_*` matched by `git grep` (incl. methods), identity = (file, name).

| | Start `9b32a0f` | `95e3258` | `a0a37ca` | Now (`c6d1028`) |
|---|---|---|---|---|
| Production `.py` | 33,573 lines / 96 files | 26,866 | 26,396 | **26,404 lines / 84 files** |
| `pytest -q` | 1190 passed, 3 xfailed | **1 failed**, 1148 passed, 3 xfailed | 1135 passed, 3 xfailed | **1144 passed, 3 xfailed, 0 failed** (225 s) |
| Test defs | 911 | 834 | 821 | 830 |
| Warnings | 10,486 | 2 | 2 | 2 |

Test-def deltas vs `9b32a0f`: `95e3258` = 123 deleted / 46 added; `a0a37ca` = **146 deleted / 55 added** as audited
(my own (file, name) multiset count gives 145 / 55 — I could not locate the one-def difference, so I report the
audited figure); now = 145 deleted / 64 added by my method. Moves between files count as delete + add.

Corrections to the first record: the shutdown-margin **card never existed** (only a dead display-mode branch,
now deleted, and the visible “limit” row, which remains); SQLAlchemy was **already absent before Phase F** and Numba
was never a dependency (only `h5py` and `pandas` were removed in Phase F); live Helion levers are L1 (η_recover),
L3 (T_i/T_e) and η_circuit — `f_rep` is declared only, never on the page.

**Warning delta (10,486 → 2):** the Bosch–Hale `[H-12]` out-of-range advisory fired in sweeps. It is **kept in
physics** and filtered in `pyproject.toml` only by exact message + module; a test proves it is still raised. The 2
remaining are intentional out-of-range cases in `tests/helion/test_reactivity.py`.

## Decisions (stated, not buried)

- **Decision 7 (delete, git history is the vault) — waived by Tyler for the 30 retained, test-reached spec-gate
  references** (21 called by tests; 9 internals reached only through them). They stay. Justifications now cite the
  **correct FaithfulHelionSpec steps** (equilibrium = Step 1, compression = 2, equipartition = 3, reactivity = 4,
  losses/C_τ = 5, energy budget & cold-recovery guardrail = **7**, calibration = 10 — verified against the spec's
  build list by `test_retained_gate_references_are_justified_with_the_right_step_and_test_file`), the test file that
  actually names each def, and a same-module reference closure proving each internal is reached from a test-named def.
- **`physics/helion/compression.py` is a NON-LIVE reference**: the live pulse never imports it, it integrates
  [H-5]/[H-6] in its own RHS, and **no test cross-checks it against the live pulse**. Labelled in its docstring and
  enforced by a test (only `tests/helion/test_compression.py` may import it).
- `A_wall` (Tokamak) and the Helion overhead constants are **not live**: `A_wall` is consumed by no computation (wall
  loading `[T-17..20]` is not implemented); the overheads feed nothing displayed (only `HELION_P_PARASITIC_W` for the
  `parasitic_active=True` API with no live UI caller, and unread session defaults). Register rows and the `[T-1]` chip
  now say so; a test fails if either becomes consumed without updating the rows.
- Kept as-is (flagged, not changed): the k_eff card's `K_EFF_TRIP = 1.005` is printed as `1.005`, while its status
  boundary is exactly ρ = 497.5 pcm ⇔ k = 1.004999874 — same band, rounded print.

## Corrective pass 2 — what changed

1. **Inventory.** Capture is cleared between the initial render and the scenario click (each scenario row set was 12
   default + 12 scenario cards; 227 → **167** rows). Net-ρ / k_eff rows print the exact two-sided bands, status
   function (`reactivity_status_from_rho_pcm`) and inclusivity: **TRIP ρ > +497.5; WARNING +200 < ρ ≤ +497.5; NORMAL
   −200 ≤ ρ ≤ +200; SUBCRITICAL −1000 < ρ < −200; SHUTDOWN ρ ≤ −1000** (k: 1.004999874 / 1.002004008 / 0.998003992 /
   0.9900990099). The blanket “inclusive” claim is gone: plain cards print `KPICard._status_from_bar`'s own rule; a
   new column lists the warn/limit **ticks drawn on non-status cards** (e.g. MSR thermal 8.8 / 9.6 MW). The net-ρ
   card used to print its 497.5 trip as “498”; it now prints `497.5` (test added). Drift test kept.
2. **Derivations.** Marker rows are now checked at their **named statement** (smallest AST statement; integers
   included; a literal from elsewhere in the file fails — guarded by a test of the guard). `TOK_MACHINES` values are
   checked key by key. Scenario durations are compared with `scenarios.library.SCENARIOS`. Added: `BORON_EVENT_TIME_S`,
   per-scenario durations, `ETA_CIRCUIT_*`, the PWR KPI/Live/DNBR/centerline/Xe/net-ρ bands. **Live Plant chips:** none
   exist (no equation) — the earlier claim is withdrawn; Live values are registered as ILLUSTRATIVE and disclosed on
   the Live Plant page. Scanner scope: it discovers only vault constants; inline literals are covered only where a
   marker row was registered by hand (stated in `DERIVATIONS.md`).
3. **Docs.** `PHYSICS_ORIENTATION`, `CLAUDE.md`, `cursorrules.md` no longer list deleted `physics/reactivity.py` /
   `physics/transient.py` / ghost / root-mode modules as live; `FaithfulHelionSpec.md` (+ MSR/Tokamak specs) carry a
   status header; `PROJECT_STATE` includes `pwr_live`; guide residuals removed (η_SG plant-life, MSR grid-driver D(t),
   f_rep in the how-to); `requirements.txt` SQLAlchemy wording corrected. The stale-claim guard is now structural: any
   `*.py` path in the live docs must exist, and any deleted module / ghost / repeat-pulse reference must sit on a
   line that says it is gone.
4. **Tests.** `test_tokamak_compare_page_is_the_compare_page_not_a_single_machine` renders Compare and asserts it
   differs from the SPARC-only and ITER-only pages and exposes “% of design” sliders (the earlier record named a test
   that did not exist in the tree). `test_waterfall_reconciles_with_a_saturated_coolant_so_the_void_bar_is_nonzero`
   drives T_cool above T_sat (void ≠ 0) and reconciles the bars to the production RHS; it also fails if the void bar
   is dropped.
5. **Browser evidence (committed).** `docs/gates/phase-f-qa/` — **45 desktop screenshots at 1440×900** (headless
   Chrome over CDP, `scripts/browser_qa.py`, tree = `c6d1028`, clean) + `manifest.json` (viewport, scroll offsets,
   Plotly axis ranges, legend-inside-canvas flags, tooltip computed styles, exception / raw-HTML / NaN checks, all
   clean). Surfaces, each scrolled top to bottom: homepage; **PWR Live hero** (y-axis exactly 0–100; tooltip
   `visible/1` on hover → `hidden/0` after click + mouse-leave); **PWR scenarios** SCRAM and rod ejection; **PWR
   extremes** prompt-supercritical, invalid-domain banner, deep-subcritical; MSR; Tokamak ITER, **limit-bar chart at
   an over-limit state** (tallest bar 1.47, axis 0–1.759, label not clipped), SPARC solo, Compare; **Helion** incl. a
   focus shot of the net-energy legend (inside the canvas); Compare-all. Not covered: narrow/mobile widths.

## Earlier corrective pass (kept for the record)

Non-vacuous file discovery and a noqa-aware name audit (`scripts/_files.py`); strict app-reachability audit — 52
app-unreachable defs found, 22 deleted or moved to `tests/support.py`, 30 retained (above); full card inventory;
value-level derivations check; docs resync; non-tautological waterfall test; Helion legend geometry.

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
AppTest (every family, switching, Restore, Reset) is **not pixel QA**. Pixel evidence is committed in
`docs/gates/phase-f-qa/` (see “Corrective pass 2”, item 5): real headless Chrome at 1440×900, 45 screenshots +
`manifest.json`, regenerable with `python scripts/browser_qa.py`.

## Not verified / remaining
- Pixel QA is a point-in-time check at 1440×900 only (no narrow/mobile widths).
- Cosmetic, pre-existing: PWR Live Plant “Mode: MANUAL/LATCHED” label floats beside the Rod AUTO toggle.
- The 30 retained spec-gate references (incl. the 9 internals) are kept under Tyler's waiver of literal Decision 7.
- Commits are grouped by area; only the branch head is a verified-green tree.
