# Gate: phase-h5 (two display-layer quick fixes + one report-only check)

**Base:** `production` at `14d58fa`  
**Branch:** `phase-h5-quick-fixes`  
**Status:** Awaiting human audit.  
**Do not merge. No PR. Do not touch `main`.**

Pinning rule: this file does not embed its own commit SHA.

No physics, solver, scenario, cache or `config.py` change. No default, range, step or config
value changed. No existing test changed.

---

## What changed, file by file

- **`ui/helion_pulse_lab.py`** — new helper `_resend_to_browser(key)`, which writes a key's
  current session value back unchanged. In `render_mode2_sliders` it runs immediately before
  the Equipartition, Confinement and E_cap sliders are drawn. Nothing else changed in this file.
- **`ui/homepage.py`** — one CSS rule in `_HOMEPAGE_CSS`:
  `[class*="st-key-home_card_"] [data-testid="stMarkdownContainer"] { margin-bottom: 0; }`.
  Card text, markup, button and the other styles are unchanged.
- **`tests/test_phase_h5_quick_fixes.py`** (new, additive, 4 tests) — slider message sent to the
  browser on the real route (Mode 1 → Mode 2), bit-identical values on that route, a moved
  slider survives a later rerun, and the card CSS rule is present.
- **`ui/slider_help.py`** — not touched.

## Fix 1 — Helion Mode 2 sliders showed their range minimums

**Mechanism (working diagnosis confirmed, with one refinement).** Streamlit 1.57
`SessionState.register_widget` sets `value_changed` only when the widget's key was written in
the *current* run (`is_new_state_value` checks `_new_session_state`). The slider sets
`set_value = True` in the message to the browser only when `value_changed` is True. Without it,
the browser ignores the message's `value` and draws its `default`. With `value=None` that is the
range minimum.

The three keys are seeded in session state on an earlier run, while the user is in "Run the
pulse" (`helion_panel._init_session_state` and the "Seed Mode 2 defaults once" block in
`render_lab`). At the end of that run, Streamlit moves them to `_old_state`. When Mode 2 then
creates the sliders, `value_changed` is False, so the message carries `value=[1.0]`,
`default=[0.05]` (Equipartition), `[1.0]`/`[0.25]` (Confinement) and `[5.0]`/`[1.0]` (E_cap),
with `set_value = False`. The server computes with 1.0 / 1.0 / 5 MJ while the browser shows the
minimums.

Refinement: η_recover displays correctly only because its seed is a fraction (0.8), and the
`raw_f <= 1.0` branch rewrites it as 80 in the same run. η_circuit's default (0 %) equals its
floor, so it looks right either way.

**Fix.** Re-assign each key's current value in the same run, just before its slider. That makes
`value_changed` True, so the browser is sent the server's value. The value written is whatever
is already there: the default on first open, or the user's value after they move a slider. So a
moved value is never reset by a later rerun.

**Evidence.**
- Message to the browser on the real route: on `14d58fa`, `set_value` is False for all three
  sliders. On this branch it is True, with values 1.0 / 1.0 / 5.0. The new test fails on the
  base build ("browser would draw default [0.05]") and passes here.
- Values: on that route, live Q_eng == `0.032081840204512276` and the combined five-dial ceiling
  == `0.9331149315944139`, both exact equality.
- Browser (performed by the agent, against a local branch server on port 8502, Chrome via the
  IDE browser): fresh session → Home → FRC card → "What would it take" read Equipartition 1.00,
  Confinement 1.00, η_recover 80 %, η_circuit 0.0 %, E_cap 5.00, with live Q_eng 0.032082 and
  combined ceiling 0.933115. Confinement moved to 1.50, then E_cap to 4.50: Confinement stayed at
  1.50, and Q_eng became 0.035647 (= 0.032082 × 5 / 4.5).

**AppTest cannot verify the browser display.** AppTest reads server-side values, which were
never wrong. The new test checks the message the server sends, not what the browser draws.

**Owner's manual check.** Open a fresh browser session (new tab or Reset session) → Home → click
the Field-Reversed Configuration card → select "What would it take". Read the three slider
values. Expected: Equipartition **1.00**, Confinement **1.00**, E_cap **5.00** (η_recover 80 %,
η_circuit 0.0 %). Then move E_cap and confirm Equipartition and Confinement do not jump.

**Not fixed (pre-existing, out of scope).** If you leave Mode 2 for "Run the pulse" and come
back, moved values return to defaults. Reproduced on the server with AppTest on both `14d58fa`
and this branch: Streamlit discards state for widgets not drawn in a run, and `render_lab`
re-seeds the defaults. After this fix, the display and the server agree on those defaults.

## Fix 2 — homepage card bottom strip was not clickable

**Cause, measured in the rendered page.** Streamlit's `stMarkdownContainer` carries
`margin-bottom: -16px`. The card HTML (130 px tall) therefore overflowed its markdown element
container (114 px), and so the keyed card container. The transparent button is stretched with
`inset: 0` over that container, so the bottom 16 px of every card had no button over it
(base build: card y = 177–307, button y = 177–291).

**Fix.** Zero that margin inside the card containers only. The container now ends where the
card ends, and the button covers it.

**Verification (rendered page, branch server, all four cards).** Container, card and button
bounding boxes are identical for each card (e.g. FRC 483,169 → 822,299). `elementFromPoint`
lands on the card's own button at the centre, at all four edge midpoints 1 px inside the edge,
and at all four corners 3 px inside. Probes 1 px inside a corner land outside both shapes: the
button radius is 8 px and the card radius 10 px, so the button covers all of the card's painted
area. The button labels hit were the card's own family name for every card.

**Visible side effect.** The cards used to overflow their containers by 16 px, so vertically
stacked cards nearly touched. Each card now occupies its container, so the two rows are
separated by the standard 16 px column gap. Nothing else moves. The owner will click-test.

## Report-only — PWR Live Plant initial state (no changes made)

**Path.** `ui/pwr_live.ensure_live_state` → `solvers/pwr_live.create_initial_live_state` →
`build_steady_state(1.0, B_ppm=B_BOC, mdot_kg_s=MDOT_RATED, force_critical=False)`.
`create_initial_live_state` documents the result as "paused at Hot Full Power (HFP)".

**Initialized state.** Yes, the HFP steady state:
- n = 1.0, t = 0 s, `running=False`
- 100 % load / flow / inventory, B = 1200 ppm, rods 0 % (withdrawn), AUTO off, pumps on
- no leak, equilibrium Xe/Sm, net ρ = 0 pcm
- status "HFP · PAUSED", no active alarms

**Expected first-load KPI values** (computed from `current_readouts` + `build_live_kpi_cards`):

| KPI | First-load value |
|---|---|
| Total Thermal Power | 100.0 % (3,400 MWth · fission 100.0 % + decay 0.0 %) |
| Net Reactivity | 0 pcm, NORMAL |
| Fuel Temperature | 730.2 °C (730.1777976299483) |
| Coolant Temperature | 328.5 °C (328.5276907001045), NORMAL |
| Coolant Flow | 100.0 %, NORMAL |
| Primary Inventory | 100.0 % (ε = 1.00), NORMAL |

A fresh browser session on the branch server (Live Plant code identical to `14d58fa`) showed
exactly these six values. The reported first-load reading of fuel 25.0 °C and zero flow was not
reproduced.

## Test counts

| | Result |
|---|---|
| Before (Phase H audit baseline, `14d58fa`) | 1185 passed, 3 xfailed |
| After (this branch, full suite, one run) | **1189 passed, 3 xfailed** (+4 new, additive) |
