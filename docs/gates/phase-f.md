# Phase F gate — final cleanup (RRepair.md Phase F + Appendix A Phase F)

Branch `phase-f-final-cleanup`, started from production `9b32a0f` (clean tree). Scope: Phase F only.
No Phase 9, game mode, deployment, packaging, merge or tag. Physics, Snapshot behaviour and Live Plant
physics are unchanged; the only config value that moved is `LIVE_HERO_POWER_YMAX_PCT` (115 → 100, a chart frame).

## Numbers (reported, not rounded into a narrative)

| | Start `9b32a0f` | End |
|---|---|---|
| Production `.py` (excl. tests/scripts) | 33,573 lines / 96 files | 26,866 lines / 84 files (−6,707) |
| Test `.py` | 17,595 lines / 98 files | 16,598 lines / 89 files |
| `pytest -q` | 1190 passed, 3 xfailed, 0 failed | **1149 passed, 3 xfailed, 0 failed** |
| Warnings | 10,486 | **2** |

**Test-count delta (−41 passed):** −119 test defs removed with the machinery they exclusively tested
(MSR load-following 29, Helion lifetime 18, η_DEC/cadence/system-power/ghost/multi-pulse sweeps ≈ 55, dead
panel-render tests, `test_documentation`, 4 stale KPI-threshold tests of the deleted shutdown-margin card);
+42 test defs added (`test_phase_f_{cleanup,derivations,invariants,polish}.py`, one R3 boundary test).
Net with parametrisation: 1193 → 1152 collected. No test of live behaviour was weakened; tests of
deleted code were deleted or re-pointed at the live equivalent (see “Tests replaced” below).

**Warning delta (10,486 → 2):** 8,089+ were the Bosch–Hale `[H-12]` out-of-range advisory fired in sweeps. The
advisory is **kept in physics** and filtered in `pyproject.toml` only by exact message + module; a test proves the
advisory is still raised and that `pytest.warns` still sees it. The 2 remaining are the intentional out-of-range
calls in `tests/helion/test_reactivity.py` — visible on purpose, which shows the filter is scoped.

## F1 Dead code (caller/AST analysis: `scripts/dead_code_audit.py`, `name_audit.py`, `dead_constants_audit.py`, `dead_blurbs_audit.py`)

Deleted (26 files): `physics/helion/{breeding,fuel_cycle,lifetime,multi_pulse}.py`, `physics/msr/load_follow.py`,
`solvers/{zoom,helion_zoom}.py`, `ui/{helion_cadence_sweep,helion_eta_dec_sweep,helion_ghost,helion_system_power,
helion_two_axis_readout,physics_docs}.py` and their tests. Also removed: dead constants, dead blurb keys, dead
assumptions, dead KPI factories, dead renderers inside live modules (`_render_exploration_lever_charts`,
`lever_sensitivities`, `kpi_strip`, `_render_trajectory_plots`, …), the per-rerun `importlib.reload(config)`,
unused deps (`h5py`, `pandas`, SQLAlchemy, Numba never imported). Latent NameErrors/unused imports: zero
(`test_no_latent_name_errors_and_no_unused_imports_in_production`). Layering: `solvers/helion_modes.py` moved out of
`ui/`; `sim_runner`/`config`/physics/solvers import nothing from `ui` (tested).
Remaining test-only functions (4 documented helpers) are the spec-gate reference implementations (Helion step gates,
PWR thermal-hydraulics, efficiency Eq I.2.5, cold-recovery guardrail) — kept by design, enumerated in the test.
Every remaining “lifetime” grep hit is physical (`prompt_neutron_lifetime`, capacitor/pulse lifetime) or a
historical/“excised” comment (`_LIFETIME_OK` allowlist in `test_phase_f_cleanup.py`).

### Capabilities deleted (consequence recorded)
- **Helion Mode B (multi-pulse), Mode C (lifetime/breeding), lever L4 (fuel cycle).** Live Helion is single-pulse with
  L1 (η_recover), L2 (f_rep, average-power only), L3 (T_i/T_e) and η_circuit. HelionTwoModeSpec.md now says so.
- **MSR load-following view and `[M-22a–j]` implementation.** The equations stay in the guide, chipped
  “documented model — not exposed in UI”; the homepage citation test exempts exactly those labels.
- **PWR shutdown-margin KPI card / its display mode; Helion HDF5 save/load (`h5py`).**
All were unreachable from `app.py` before deletion (verified by the audit; `tests/test_phase_f_cleanup.py`).

## F2 Derivations / chips
`DERIVATIONS.md` rewritten as a 7-column register. `tests/test_phase_f_derivations.py` (27 tests) parses it: every
symbol exists and is used in production, every `path::marker` is found, every Chip-column row has a chip in
`ui/equations_guide.py::CALIBRATION_CHIPS`, and **every vault constant labelled CAL/CALIBRATED/BACK-FIT/ANCHORED/EMPIRICAL/
ILLUSTRATIVE/APPROXIMATION must appear in the register** — that test was run failing first (before the register/chips
were completed) and passes now. Chips added at the equations for HELION_Z_EFF_0, MSR solved bias, MTC/Doppler, W-3/F_q,
lumped masses, MSR MDOT/R_fg, E_cap/η_DEC/coupling, decay heat, Tokamak empirical limits, efficiency correction,
K_XE/K_SM and the Phase 8 illustrative values.

## F3 Inventory / docs
`docs/CARD_INVENTORY.md` is generated from the production `KPICard` objects (`scripts/card_inventory.py`) plus Helion
metrics, Theoretical Limits and Compare rows. README/CLAUDE.md/cursorrules/PROJECT_STATE/HelionTwoModeSpec/config comments
re-synced; deleted-module and stale-tab references removed or marked historical.

## F4 Polish / test debt
| Item | Old-state evidence → fix |
|---|---|
| Slider range/unit/step | tooltips lacked step/range → `ui/slider_help.ranged_slider` on all 24 sliders; AppTest on PWR Live/Snapshot, MSR, Tokamak ITER+Compare, Helion asserts tooltip numbers equal the widget's real min/max/step and unit equals the label unit |
| Tooltip focus sticking | **Real Chrome, old build:** after a mouse click + moving away the tooltip stayed `visible/opacity 1`. New: `hidden/0`. (`:focus` → `:focus-visible`; keyboard focus still works) |
| Tokamak limit bar clipped | fixed `[0,1.3]` clipped a 2.4× bar; axis now `max(1.3, 1.2·max)`; test uses 2.4× |
| Full-session reset | none reachable → `↺ Reset session` on the homepage and every reactor sidebar; AppTest proves PWR/Tokamak/Helion/MSR keys are cleared and defaults return |
| Helion `η_recover` slider | **Found in real-browser QA, present in production:** Streamlit “default value + Session State API” warning banner in the sidebar → default now comes from session state; a test fails on that banner for every family |
| Helion net-energy bar | **Found in real-browser QA, present in production:** legend overlapped/clipped the Q_eng = 1 annotation → horizontal legend below the axis, taller figure; test |
| MSR 18-state layout, `P_avg_net_W`, mirror seam, waterfall reconciliation, shutdown margin, temperature defect | restored/re-pointed as live invariants in `test_phase_f_invariants.py` (13) |
| pytest-10 class fixtures, strict xfails, Bosch–Hale scope, D5–D8 | done (config reload removed; requirements header reconciled; unused deps removed; strict xfails with deterministic expectation) |
| Phase 8: hero frame | fixed 0–100 %, extended ×1.12 only when data exceed it (`_hero_y_hi`, tested) |
| Phase 8: AUTO overflow trial | **old:** `OverflowError: math range error` from `_pwr_rhs_live_auto` at log-power > ~709; **new:** NaN rejection identical to the manual RHS rule (no physics change), parametrised test |
| Phase 8: event-marker cap / alarm timestamps | older markers were silently dropped → chart note “Latest N of M event markers shown”; Event log states alarms are stamped at the first solver sample where seen (not interpolated) and the 30-row cap. No decay heat added to manual rod shutdown. |

### Tests replaced (tautological / dead-target)
`test_keff_card_shows_absolute_k_not_delta` no longer uses `status_override` and a new two-sided boundary test uses
the real `make_keff_card`; the SBO “non-negative” test no longer clamps inside the test (it exercises
`floored_fission_power_fraction` with a real undershoot); `test_r6_derivations` string-presence tests were removed in
favour of the behavioural register reconciliation; the Helion gate-5 and L1-dominance tests now run through the live
page / `lever_contributions` instead of deleted helpers.

## Live verification
AppTest: every family + switching + Restore + Reset (`test_phase_f_polish.py`, existing suites). **Real browser:** headless
Google Chrome driven over CDP at **1440×900** (the IDE-embedded browser could not render a desktop width), served from
`streamlit run app.py`. Checked and screenshotted: homepage; PWR Live Plant default, +1 h, Manual SCRAM, Restore;
PWR Snapshot & Scenarios (top); MSR (top); Tokamak ITER, SPARC, Compare both (top); Helion (top + energy ledger);
Compare all; Reset session → homepage; tooltip click/leave on production-old vs new builds. On each: no exception
element, no raw `<div`/`<span`/`class="kl-`, no `Traceback`/`NaN`/`undefined`/paths in visible text, no clipped sidebar
controls.

## Not verified / remaining
- Pixel review was **top-of-page + the Helion ledger only**; below-the-fold charts on PWR Snapshot, MSR, Tokamak and Compare,
  PWR scenarios, extreme slider values and the Tokamak limit-bar chart in the browser were **not** pixel-checked
  (covered by AppTest and figure-level tests only).
- A visible layout oddity remains in PWR Live Plant: “Mode: MANUAL/LATCHED” label floats beside the Rod AUTO toggle.
  Cosmetic, pre-existing, untouched.
- Commits are grouped by area; only the branch head is a verified-green tree.
