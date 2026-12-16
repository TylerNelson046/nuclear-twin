> **Historical plan.** The timescale-zoom rows described here belonged to the excised lifetime surfaces (Phases 3 & 6.4) and no longer exist; see `docs/PROJECT_STATE.md` for the live UI.

# Implementation status

**Completed** — Dashboard UI redesign implemented per this plan (see `ui/` modules and `app.py`).

---
# Nuclear Simulation Dashboard UI Redesign

## Goal

Replace the current **6 phase tabs per reactor** layout with a **single operational dashboard per reactor** that visually matches your mockups while preserving all existing inputs, solvers, and Plotly time-series. Physics stays in `models/` and `solvers/`; UI only reorganizes, styles, and adds **synthetic** spatial views (explicitly labeled per Assumption A1).

## Current vs Target

```mermaid
flowchart TB
  subgraph today [Current app.py]
    SB[Sidebar: reactor selectbox]
    SB --> PWR6[PWR: 6 phase tabs]
    SB --> H6[Helion: 6 phase tabs]
    TL[Timeline only in tab 5]
  end

  subgraph target [Target layout]
    HDR[Header + status]
    TABS[Top tabs: PWR | Helion]
    TABS --> TL2[Global timeline bar]
    TABS --> GRID[3-column dashboard]
    GRID --> L[Left: reactor card + limits]
    GRID --> C[Center: heatmap + schematic]
    GRID --> R[Right: controls + Run]
    GRID --> KPI[KPI strip]
    GRID --> DATA[Data dropdown + table/charts]
  end
```

| Area | Today | Target |
|------|--------|--------|
| Navigation | Sidebar reactor + 6 tabs each | **Top tabs**: PWR, Helion FRC |
| Timeline | Buried in Phase 5 tab | **Full-width bar under header** on every view |
| Inputs | Split across sidebar + tabs | **Right “Control Center”** column (existing sliders) |
| Charts/tables | Stacked full-width per tab | **Dropdown**: user picks dataset → table + optional chart |
| Core view | None | **Plotly heatmap + schematic** (0D-derived proxy) |
| Limits | Only chart hlines | **Theoretical Limits** panel (from `config.py`) |

---

## Architecture (new UI modules)

Keep [`app.py`](app.py) as a thin router. Add focused UI building blocks; **refactor** existing dashboards into callable “data providers” rather than duplicating physics.

```
ui/
├── theme.py              # CSS tokens, inject_dark_theme(), plotly template
├── layout.py             # header, 3-column shell, KPI cards, limits panel
├── timeline_bar.py       # horizontal timeline (wraps timeline.py logic)
├── reactor_cards.py      # PWR / Helion selection cards (2 only)
├── schematic_pwr.py      # synthetic core heatmap + cross-section
├── schematic_helion.py   # FRC torus / pulse-state schematic
├── data_registry.py      # named table definitions + column metadata
├── data_panel.py         # selectbox + st.dataframe + plot toggle
├── pwr_dashboard.py      # slimmed: render_pwr_dashboard() orchestrator
└── helion_dashboard.py   # slimmed: render_helion_dashboard()
```

**Refactor strategy for [`ui/pwr_dashboard.py`](ui/pwr_dashboard.py) / [`ui/helion_dashboard.py`](ui/helion_dashboard.py):**
- Extract existing `_render_*` bodies into **named functions** that return `(metrics_dict, figures_list, table_dict)` without calling `st.tabs`.
- New orchestrators call those functions based on timeline anchor + run state.
- Delete the 6-tab `st.tabs([...])` wrappers once parity is verified.

---

## Visual design (mockup alignment)

Inject once per page via [`ui/theme.py`](ui/theme.py) + Streamlit `st.markdown(unsafe_allow_html=True)`:

- **Background**: `#0a0e14`, scanline optional gradient
- **Accent**: cyan `#4fd1ed`, warning orange `#f3a033`, online green `#3dd68c`
- **Cards**: semi-transparent panels, 1px border, soft glow (`box-shadow`)
- **Typography**: system stack with `Inter` / `Rajdhani` via Google Fonts link in CSS

Add [`.streamlit/config.toml`](.streamlit/config.toml):

```toml
[theme]
base = "dark"
primaryColor = "#4fd1ed"
backgroundColor = "#0a0e14"
secondaryBackgroundColor = "#121820"
textColor = "#e8eef4"
```

Shared Plotly layout helper: dark template, cyan/orange traces, axis units in titles (per CLAUDE.md §8.3).

---

## Page layout (per reactor tab)

### 1. Header ([`ui/layout.py`](ui/layout.py))

- Title: **NUCLEAR SIMULATION DASHBOARD**
- Subtitle: Core Physics Visualization System
- Right: `SIM: {session_id}` + green **System Online** when baseline loaded
- Reuse existing baseline spinners from `ensure_baseline_pwr` / `ensure_baseline_helion`

### 2. Global timeline ([`ui/timeline_bar.py`](ui/timeline_bar.py))

Promote [`ui/timeline.py`](ui/timeline.py) to a **horizontal control strip** (mockup-style):

- **Row 1**: Primary scrubber — plant age in **years** (0–60 PWR, 0–1 Helion) with decade tick labels via `st.slider` + `st.columns` captions
- **Row 2** (collapsible or always visible when zoom ≠ Year): finer sliders (month/day/hour/minute/second) + **Zoom to** selectbox (existing `ZOOM_LEVELS`)
- Helion: pulse # slider when Hour+ (existing `helion_r_pulse` logic)
- Store `ZoomAnchor` in `st.session_state['zoom_anchor']` so KPIs, schematic, and data panel all read the same instant
- On scrub change: call [`cache/baseline.py`](cache/baseline.py) `interpolate_baseline()` / `interpolate_helion_baseline()` — no re-run of full baseline

Remove duplicate timeline UIs from old Phase 5 tabs after migration.

### 3. Three-column body

| Column | Width | Content |
|--------|-------|---------|
| Left (~20%) | Reactor card + Theoretical Limits | Selected reactor info; static limits from config |
| Center (~55%) | Core visualization | Heatmap + schematic (see below) |
| Right (~25%) | Control Center | All **current** input widgets |

### 4. Reactor cards ([`ui/reactor_cards.py`](ui/reactor_cards.py))

User chose **two cards only**:

- **Generic PWR** — 3400 MWth / ~1000 MWe, pressurized water reactor blurb
- **Helion FRC** — D–He³ fusion, 1-yr core lifetime blurb

Cards mirror mockup styling (cyan border when active). Selection syncs with top tab (no separate BWR/SMR/HTGR).

### 5. Theoretical Limits ([`ui/layout.py`](ui/layout.py))

Static reference values from [`config.py`](config.py) + efficiency model — **not** live simulation outputs:

**PWR panel (4–5 rows, orange values):**

| Label | Source |
|-------|--------|
| Carnot efficiency | `models.pwr.efficiency.carnot_efficiency()` × 100 % |
| Fuel burnup limit | `BU_EOC` MWd/tU (spec nominal discharge) |
| Cycle burnup target | `BU_EOC_CALIBRATED` MWd/tU |
| Cladding oxide limit | `DELTA_OX_LIMIT` μm |
| H pickup limit | `H_PICKUP_LIMIT` wppm |

Optional row: peak fuel reference `T_FUEL_REF` °C (not a failure limit, labeled as design reference).

**Helion panel:**

| Label | Source |
|-------|--------|
| Coil dpa limit | `DPA_COIL_LIMIT` |
| τ_E floor | `TAU_E_MIN_FRAC × TAU_E_0` |
| Bosch–Hale reference | `SIGMA_V_100KEV_TARGET` at 100 keV |
| Pulse duration | `PULSE_DURATION_S` |

Footer caption: *“Theoretical bounds from spec constants (A1 point model).”*

### 6. KPI strip (4–6 cards)

Values update from **interpolated baseline snapshot** at timeline anchor (+ short-scale overlay when a transient run is active).

**PWR KPIs (6):**

1. **Fuel state** — `(1 - BU/BU_EOC_CALIBRATED) × 100` % remaining in cycle  
2. **Thermal efficiency** — `actual_efficiency(eta_SG, mdot_frac)` × 100 %  
3. **Xe-135 poison** — `|ρ_Xe|` in pcm from analytic equilibrium at anchor flux (reuse `xenon.xenon_equilibrium` + `pcm`)  
4. **k-effective proxy** — `1.000` at quasi-static long scale; during short-scale run show `1 + ρ_total` from last `reactivity_components`  
5. **Electrical power** — `P_elec_MW` from snapshot  
6. **RPV embrittlement** — `ΔDBTT` °C (YEARLY materials)

Each card: title, large value, thin progress bar (value / limit where applicable).

**Helion KPIs (5–6):**

1. **He³ inventory** — % of `HELION_N_HE3_INIT_YEAR`  
2. **D inventory** — % of `HELION_N_D_INIT_YEAR`  
3. **Plasma T** — keV from last pulse solve or compression target  
4. **Z_eff** — from snapshot  
5. **Wall dpa** — vs `DPA_COIL_LIMIT` bar  
6. **Avg electrical power** — `P_elec` from 1-yr baseline interpolation  

### 7. Central visualization (synthetic, A1-compliant)

New modules **do not add spatial physics**. Map 0D state → illustrative geometry with a visible disclaimer under the figure.

#### PWR ([`ui/schematic_pwr.py`](ui/schematic_pwr.py))

**A. Radial core heatmap** (`go.Heatmap`, 24×24 grid):

- Radial coordinate: center = `T_fuel`, edge = `T_cool` (from short-scale `sol.y` if running, else steady estimate from `build_steady_state` at anchor `power_frac`)
- Azimuthal variation: mild `sin(θ)` modulation (±5 %) — cosmetic only, documented as `# APPROXIMATION: visual only`
- Color scale: blue → cyan → yellow → red; legend “Cold → Hot”

**B. Reactor cross-section schematic** (`go.Scatter` + shapes):

- Core circle colored by mean temperature
- **Control rods**: 4–8 rectangles; insertion depth = `rod_visual_fraction` derived from:
  - Long scale: `1 - power_frac` (shutdown = rods in)
  - Short scale / events: add `rho_ext` from last rod step or scheduler
- **Damage overlay**: annular ring opacity ∝ `delta_ox / DELTA_OX_LIMIT` (from `materials.cladding_oxidation(t_since_refuel)` at anchor) + optional RPV ring for `ΔDBTT`

#### Helion ([`ui/schematic_helion.py`](ui/schematic_helion.py))

- Torus / FRC ellipse with **plasma temperature** color fill from pulse ODE or `T_BURN_TARGET_KEV`
- **Fuel burn**: inner glow ∝ `1 - N_He3/N_He3_init`
- **Wall damage**: outer ring color ∝ `dpa / DPA_COIL_LIMIT`
- Pulse phase indicator when at Hour/Second zoom

Both schematics sit in the **center column**; heatmap above or left of cross-section per mockup.

### 8. Control Center (right column)

Consolidate **all existing widgets** without removing capability:

**PWR** (from [`_sidebar_controls`](ui/pwr_dashboard.py), fuel-cycle/aging sidebars, event editor, zoom demo):

- Short-scale: initial power %, rod step pcm, step time, duration, coolant flow %
- Fuel cycles, aging years, SG plugged %, run buttons
- Event editor (`render_event_editor`) in expander
- Load-follow controls in expander
- **RUN SIMULATION** primary button: runs appropriate mode based on `st.session_state['pwr_run_mode']` selectbox (Transient | Fuel cycle | Aging | Events | Anchor short-scale)

**Helion** (existing sidebar block in [`helion_dashboard.py`](ui/helion_dashboard.py)):

- η_direct + disclaimer, pulse rate, T_pre, T_burn, P_heat, pulse width, N-pulse
- Run modes: Single pulse | N-pulse | Lifetime refresh

Move widgets from `st.sidebar` to right column **or** keep sidebar only for documentation expander — prefer **right column** for mockup fidelity; leave sidebar for Phase 8 reference docs only.

### 9. Data panel — dropdown tables ([`ui/data_registry.py`](ui/data_registry.py) + [`ui/data_panel.py`](ui/data_panel.py))

`st.selectbox("View data", options=registry.keys())` → `st.dataframe` + optional mini Plotly sparkline.

**PWR registry entries** (each backed by existing solver output / baseline):

| Key | Source | Columns |
|-----|--------|---------|
| Baseline @ anchor window | `baseline_window()` | B, BU, P_elec_MW, eta_SG, power_frac |
| Short-scale transient | `sol.y` + `comps` | t, power, T_fuel, T_cool, Xe, Sm, rho_* |
| Fuel cycle (18 mo) | `run_pwr_long` cache | t_days, B, BU, P_elec, outage flags |
| 60-yr aging | aging cache | delta_DBTT, eta_SG, delta_ox, f_c |
| Events comparison | event run cache | P_elec baseline vs events |
| Documentation validity | `physics_docs.VALIDITY_ROWS` | equation, grounding, caveat |

**Helion registry:** pulse time series, N-pulse train, 1-yr lifetime, baseline window, reactivity curve sample, validity subset.

Retain [`ui/export_csv.py`](ui/export_csv.py) as **Download CSV** button under the active table.

### 10. Documentation placement

- Keep [`render_reference_sidebar`](ui/documentation.py) in sidebar expander (Assumptions / Equations / Validity).
- Remove per-reactor **Documentation** tab; add validity table to data dropdown.
- Optional footer link: “Full documentation” → expander.

---

## Session state contract

Centralize keys in `ui/layout.py` or `app.py`:

```python
# Shared
"zoom_anchor"       # ZoomAnchor
"active_reactor"    # "PWR" | "Helion"
"sim_run_id"        # timestamp for header SIM id

# PWR
"pwr_run_mode"
"pwr_last_snapshot" # interpolate_baseline result
"pwr_short_sol"     # optional transient result

# Helion  
"helion_last_snapshot"
"helion_pulse_sol"
```

On **RUN SIMULATION**: set `sim_run_id`, populate caches (existing keys like `pwr_long_{n}`, `p5_short_*`), refresh KPIs and schematics.

---

## Implementation phases

### Phase A — Shell and theme (no physics changes)
- Add `theme.py`, `layout.py`, `.streamlit/config.toml`
- Rewrite [`app.py`](app.py): top tabs PWR | Helion; remove sidebar reactor selectbox
- Header + 3-column placeholder grid

### Phase B — Timeline and snapshot wiring
- `timeline_bar.py` wrapping `render_pwr_timeline` / `render_helion_timeline`
- Wire `interpolate_baseline` on every anchor change
- KPI + limits panels reading snapshot

### Phase C — Schematics
- `schematic_pwr.py`, `schematic_helion.py` with A1 disclaimer
- Integrate into center column

### Phase D — Controls migration
- Move all PWR/Helion inputs to right column
- Single RUN button with mode selector
- Preserve event editor and all run buttons’ behavior via mode dispatch

### Phase E — Data registry
- `data_registry.py` + `data_panel.py`
- Port each former tab’s tabular/export content

### Phase F — Cleanup
- Remove 6-tab structure from dashboards
- Update [`tests/test_timeline.py`](tests/test_timeline.py) if widget keys change (`key_prefix` → `timeline_bar`)
- Add lightweight UI smoke test: import `render_pwr_dashboard` without Streamlit runtime (optional, mock session_state)

---

## Files touched (summary)

| File | Action |
|------|--------|
| [`app.py`](app.py) | Top-level tabs, theme inject, delegate to new renderers |
| [`ui/pwr_dashboard.py`](ui/pwr_dashboard.py) | Major refactor → orchestrator + extracted providers |
| [`ui/helion_dashboard.py`](ui/helion_dashboard.py) | Same |
| [`ui/timeline.py`](ui/timeline.py) | Keep logic; optional split “model” vs “view” |
| New `ui/*.py` modules | theme, layout, timeline_bar, cards, schematics, data_* |
| `.streamlit/config.toml` | New |
| `docs/UI_REDESIGN_PLAN.md` | Copy of this plan for repo reference (created on implementation) |

**Not modified:** `models/`, `solvers/`, `config.py` (except optional tiny helper `THEORETICAL_LIMITS` dict if desired), `events/`, `cache/`.

---

## Risks and mitigations

| Risk | Mitigation |
|------|------------|
| Streamlit cannot match mockup pixel-perfect | CSS + Plotly dark theme; accept Streamlit widget chrome |
| 0D model ≠ real spatial distribution | Prominent “illustrative only (A1)” caption on all schematics |
| Rerun cost on every slider move | Timeline scrub only interpolates baseline; RUN button gates heavy ODEs |
| Widget key collisions after layout move | Namespaced keys: `pwr_tl_year`, `helion_ctrl_eta_direct` |
| Large refactor breaks tests | Keep solver tests unchanged; update timeline widget keys only |

---

## Validation checklist

- [x] `streamlit run app.py` — both tabs load, baseline precompute unchanged
- [x] Timeline scrub updates KPIs and schematic without full re-simulation
- [x] All former phase-tab capabilities reachable (controls + data dropdown)
- [x] η_direct disclaimer still visible on Helion
- [x] Plotly only; no matplotlib
- [x] No physics in `app.py`
- [x] Theoretical limits match `config.py` / efficiency functions
