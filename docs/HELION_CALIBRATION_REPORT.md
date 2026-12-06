# Helion Step 10 Calibration Report

Run `python -m physics.helion.calibration` to regenerate this table.

## [H-11a] C_τ definition (resolved once)

| Choice | Resolution |
|---|---|
| ρ_i speed | **Thermal** `√(2·m_D·T_i·keV_J)` — reproduces spec anchor ρ_i ≈ 2.29×10⁻³ m |
| Radius | **r_s** separatrix — not r_o = r_s/√2 ([H-3]) |

Derived: `C_τ = τ_E·ρ_i/r_s² = 2.54×10⁻⁵ s/m` → pinned at **2.5×10⁻⁵ s/m** (spec rounded value).

## Tuned coefficients (before → after)

| Coefficient | Before | After | Constrained by |
|---|---:|---:|---|
| `C_tau` | 2.5e-05 | 2.5e-05 | Trenta τ_E anchor [H-11a] |
| `f_merge_nominal` | 1 | 0.9 | Trenta burn-plateau T_i |
| `profile_fusion` | 1 | 1.071 | Cygnus MHD (R1 ~6.6% underestimate) |
| `profile_density` | 1 | 4.817 | Trenta peak/line n vs [H-4] volume average |
| `profile_length` | 1 | 1 | Racetrack axial length (unity at Trenta) |

## Anchor comparison (Step 10 gate)

### Trenta (5–10% per metric)

| Metric | Model | Target | Δ% | PASS/FAIL |
|---|---:|---:|---:|:---:|
| T_i | 8 keV | 8 keV | 0.0% | PASS |
| T_e | 1 keV | 1 keV | 0.0% | PASS |
| T_bulk | 9 keV | 9 keV | 0.0% | PASS |
| r_s | 0.06 m | 0.06 m | 0.0% | PASS |
| n_i | 8.00×10²² m⁻³ | 8×10²² m⁻³ | 0.0% | PASS |
| tau_E | 3.94×10⁻⁵ s | 4×10⁻⁵ s | 1.5% | PASS |

### Polaris (lower-bound envelope)

| Metric | Model | Target | PASS/FAIL |
|---|---:|---:|:---:|
| initial_diameter | 1.01 m | ≥1 m | PASS |
| B_w_peak | 15 T | ≥15 T | PASS |
| T_i_peak | >13 keV | ≥13 keV | PASS |

### Cygnus MHD (R1 ≤11%)

| Metric | Model | Target | Δ% | PASS/FAIL |
|---|---:|---:|---:|:---:|
| E_fus vs Cygnus | 3.364 J | 3.364 J | 0.0% | PASS |

**Overall Step 10 gate: PASS**
