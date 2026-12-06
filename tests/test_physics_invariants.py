"""
tests/test_physics_invariants.py

8 physics invariant checks for the nuclear reactor digital twin.
Encodes design-level correctness properties that should hold regardless of
scenario parameters — not just regression checks.

Run via: pytest tests/test_physics_invariants.py -v
Or:      python tests/test_physics_invariants.py   (prints PASS/FAIL table)

All numerical thresholds are sourced from config.py (INV_* constants) so
they can be tuned without touching this file.
"""
from __future__ import annotations

import os
import sys
import traceback

import numpy as np
import pytest
from scipy.stats import linregress

# Allow running as a script from any working directory.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import (
    B_BOC,
    BETA_TOTAL,
    CP_COOLANT,
    CYCLE_DAYS,
    IDX_N,
    IDX_TCOOL,
    INV_DISCHARGE_BU_MAX_GWDTU,
    INV_DISCHARGE_BU_MIN_GWDTU,
    INV_ENERGY_BALANCE_RESIDUAL,
    INV_FLUENCE_R2_MIN,
    INV_PROMPT_JUMP_TOL,
    INV_RHO_POWER_WINDOW_S,
    LONG_IDX_BU,
    LONG_IDX_ETA_SG,
    LONG_IDX_FLUENCE,
    MDOT_RATED,
    P_RATED_TH,
    REA_EVENT_TIME_S,
    REA_WORTH_PCM,
    SAT_TEMP_PRIMARY_C,
    T_INLET,
)
from scenarios.library import BORON_DILUTION, LOFA, REA, SCRAM, SBO
from solvers.long_scale import run_pwr_long
from solvers.short_scale import build_steady_state, reactivity_components, run_pwr_short

# Number of fuel cycles for lifetime invariants.
# Must be ≥ 6 so the 3-batch BU mixing rule converges above the INV-6 lower bound.
# Must be ≥ 14 (≈22 yr) so the year-20 SG replacement event fires for INV-7.
_LONG_N_CYCLES = 14


# ── Shared helpers ─────────────────────────────────────────────────────────────

def _run_scenario(scenario, t_eval=None):
    """Build HFP initial state and integrate a named scenario.

    Returns (sol, reactivity_components_dict, rho_bias).
    reactivity_components receives the scenario's boron_func (when present) so that
    comps["total"] exactly mirrors the ODE net reactivity for all scenarios including
    time-varying boron cases such as BORON_DILUTION.
    """
    presets = scenario.presets
    pf = presets["power_pct"] / 100.0
    B_ppm = float(presets["boron_ppm"])
    y0, rho_bias = build_steady_state(power_fraction=pf, B_ppm=B_ppm, force_critical=True)

    rho_ext_func = scenario.build_rho_ext() if scenario.build_rho_ext else None
    flow_frac_func = scenario.build_flow_frac() if scenario.build_flow_frac else None
    boron_func = scenario.build_boron() if scenario.build_boron else None
    decay_heat_func = scenario.build_decay_heat() if scenario.build_decay_heat else None
    heatsink_frac_func = scenario.build_heatsink_frac() if scenario.build_heatsink_frac else None

    if t_eval is None:
        t_eval = np.linspace(0.0, scenario.duration_s, 3000)

    sol = run_pwr_short(
        (0.0, scenario.duration_s),
        y0,
        rho_ext_func=rho_ext_func,
        rho_bias=rho_bias,
        t_eval=t_eval,
        flow_frac_func=flow_frac_func,
        boron_func=boron_func,
        decay_heat_func=decay_heat_func,
        heatsink_frac_func=heatsink_frac_func,
    )
    comps = reactivity_components(
        sol, rho_ext_func=rho_ext_func, rho_bias=rho_bias, B_ppm=B_ppm,
        boron_func=boron_func,
    )
    return sol, comps, rho_bias


def _lifetime_data():
    """Run a lifetime simulation with SG fouling and replacement; cached at module level."""
    if not hasattr(_lifetime_data, "_cache"):
        _lifetime_data._cache = run_pwr_long(
            n_cycles=_LONG_N_CYCLES,
            enable_materials=True,
            pts_per_day=1.0,
            sg_replacement_years=[20.0],
            enable_sg_fouling=True,
        )
    return _lifetime_data._cache


# ── Invariant 1: Reactivity–power consistency ──────────────────────────────────

def test_inv1_rho_power_consistency():
    """
    Inv-1 — Over any window where power is decaying for >INV_RHO_POWER_WINDOW_S,
    net ρ must be < 0.  Over any window where power is rising for >INV_RHO_POWER_WINDOW_S,
    net ρ must be > 0.

    SCRAM provides the decay window (rods fully in at ~12 s, simulation to 300 s).
    BORON_DILUTION provides the rise window (boron draining from t=10 s to end).

    reactivity_components() now accepts boron_func for time-varying scenarios so
    comps["total"] exactly mirrors the ODE net reactivity for both SCRAM and BORON_DILUTION.
    """
    # ---- Decay window: SCRAM, after rods fully inserted ----
    sol_s, comps_s, _ = _run_scenario(SCRAM)
    rho_s = comps_s["total"]
    t_s = sol_s.t

    rod_in_t = 12.0  # SCRAM_TRIP_TIME_S + SCRAM_DROP_TIME_S ≈ 12 s
    i0 = np.searchsorted(t_s, rod_in_t)
    t_decay = t_s[i0:]
    rho_decay = rho_s[i0:]
    duration_decay = float(t_decay[-1] - t_decay[0])

    assert duration_decay >= INV_RHO_POWER_WINDOW_S, (
        f"Decay window only {duration_decay:.1f} s < {INV_RHO_POWER_WINDOW_S} s"
    )
    frac_neg = float(np.mean(rho_decay < 0))
    assert np.all(rho_decay < 0), (
        f"INV1-SCRAM: {100*(1-frac_neg):.1f}% of ρ in decay window ≥ 0; "
        f"max ρ = {float(rho_decay.max())*1e5:.1f} pcm"
    )

    # ---- Rise window: BORON_DILUTION, from 60 s until end ----
    # _run_scenario passes boron_func to reactivity_components(), so comps["total"]
    # correctly reflects the time-varying boron reactivity and matches the ODE.
    sol_b, comps_b, _ = _run_scenario(BORON_DILUTION)
    rho_b = comps_b["total"]
    t_b = sol_b.t

    i1 = np.searchsorted(t_b, 60.0)
    rho_rise = rho_b[i1:]
    duration_rise = float(t_b[-1] - t_b[i1])

    assert duration_rise >= INV_RHO_POWER_WINDOW_S, (
        f"Rise window only {duration_rise:.1f} s < {INV_RHO_POWER_WINDOW_S} s"
    )
    frac_pos = float(np.mean(rho_rise > 0))
    assert np.all(rho_rise > 0), (
        f"INV1-BORON_DIL: {100*(1-frac_pos):.1f}% of ρ in rise window ≤ 0; "
        f"min ρ = {float(rho_rise.min())*1e5:.1f} pcm"
    )


# ── Invariant 2: Single source of truth ───────────────────────────────────────

def test_inv2_single_source_of_truth():
    """
    Inv-2 — reactivity_components()["total"] must equal the element-wise sum of all
    named component arrays (tol 1e-6 dk/k).  Checked on SCRAM (constant boron) and
    BORON_DILUTION (time-varying boron via boron_func).

    reactivity_components() is the single source of truth for all time-series plots
    and diagnostic displays.  The static snapshot bar chart (physics/reactivity.py:
    reactivity_components_pcm) uses a slightly different boron model (nonlinear above
    2000 ppm) for its display-only snapshot — that is intentional and does not affect
    the ODE or the time-series rho plot.
    """
    for scenario in (SCRAM, BORON_DILUTION):
        sol, comps, _ = _run_scenario(scenario)
        total = comps["total"]
        summed = (
            comps["external"]
            + comps["doppler"]
            + comps["moderator"]
            + comps["xenon"]
            + comps["samarium"]
            + comps["boron"]
            + comps["void"]
            + comps["bias"]
        )
        max_dev = float(np.max(np.abs(total - summed)))
        print(f"\n  {scenario.name}: max component-sum deviation = {max_dev:.2e} dk/k")
        assert max_dev < 1e-6, (
            f"INV2-{scenario.name}: components don't sum to total; "
            f"max deviation = {max_dev:.2e} dk/k"
        )


# ── Invariant 3: Steady-state energy balance ──────────────────────────────────

def test_inv3_steady_state_energy_balance():
    """
    Inv-3 — At the final time step of each scenario, energy balance must hold:
      (n·P_rated + P_decay) / P_rated  ≈  heatsink_frac × flow_frac × (T_cool − T_in) / ΔT_rated
    Residual < INV_ENERGY_BALANCE_RESIDUAL.

    LOFA (reaches natural-circ equilibrium by 300 s) is the primary PASS candidate.
    SCRAM / SBO (decaying decay heat, not yet at SS) are expected to FAIL here.
    """
    DT_RATED = P_RATED_TH / (MDOT_RATED * CP_COOLANT)
    scenarios = [SCRAM, REA, LOFA, BORON_DILUTION, SBO]
    residuals = {}
    sols: dict = {}

    for sc in scenarios:
        sol, _, _ = _run_scenario(sc)
        sols[sc.name] = sol
        t_f = float(sol.t[-1])
        n_f = float(sol.y[IDX_N, -1])
        T_cool_f = float(sol.y[IDX_TCOOL, -1])

        ff = sc.build_flow_frac()(t_f) if sc.build_flow_frac else 1.0
        hf = sc.build_heatsink_frac()(t_f) if sc.build_heatsink_frac else 1.0
        Pd = sc.build_decay_heat()(t_f) if sc.build_decay_heat else 0.0

        n_total = n_f + Pd / P_RATED_TH
        residual = abs(n_total - hf * ff * (T_cool_f - T_INLET) / DT_RATED)
        residuals[sc.name] = residual

    header = f"\n  {'Scenario':<20} {'Residual':>10}  (limit {INV_ENERGY_BALANCE_RESIDUAL})"
    rows = [header]
    for name, r in residuals.items():
        status = "PASS" if r < INV_ENERGY_BALANCE_RESIDUAL else "FAIL"
        rows.append(f"  {name:<20} {r:>10.4f}  {status}")
    print("\n".join(rows))

    lofa_r = residuals["lofa"]
    assert lofa_r < INV_ENERGY_BALANCE_RESIDUAL, (
        f"INV3-LOFA energy balance residual = {lofa_r:.4f} "
        f"(limit {INV_ENERGY_BALANCE_RESIDUAL})"
    )

    # Saturation guard: LOFA must raise T_cool to within 1°C of T_sat (two-phase onset).
    # With void feedback active, the ODE self-limits the excursion; the peak verifies
    # that the thermal physics (ΔT ∝ P/flow) actually drove the coolant to saturation.
    lofa_T_cool_peak = float(sols["lofa"].y[IDX_TCOOL].max())
    lofa_T_cool_final = float(sols["lofa"].y[IDX_TCOOL, -1])
    print(
        f"\n  LOFA T_cool: peak = {lofa_T_cool_peak:.1f}°C  "
        f"final = {lofa_T_cool_final:.1f}°C  "
        f"T_sat = {SAT_TEMP_PRIMARY_C:.1f}°C"
    )
    assert lofa_T_cool_peak >= SAT_TEMP_PRIMARY_C - 1.0, (
        f"INV3-LOFA: peak T_cool = {lofa_T_cool_peak:.1f}°C did not approach saturation "
        f"T_sat = {SAT_TEMP_PRIMARY_C:.1f}°C — flow-coastdown thermal physics not engaged"
    )


# ── Invariant 4: Rod-ejection prompt jump ─────────────────────────────────────

def test_inv4_rod_ejection_prompt_jump():
    """
    Inv-4 — Peak power ratio P_peak/P0 immediately after the REA rod ejection must be
    within ±INV_PROMPT_JUMP_TOL of the analytic prompt-jump estimate β/(β−ρ_ext).

    Uses 50 000 points over the 5-second excursion window for sub-millisecond resolution.
    """
    rho_ext = REA_WORTH_PCM / 1e5
    analytic = BETA_TOTAL / (BETA_TOTAL - rho_ext)

    t_pre = np.linspace(0.0, REA_EVENT_TIME_S - 0.5, 200)
    t_fine = np.linspace(REA_EVENT_TIME_S - 0.5, REA_EVENT_TIME_S + 5.0, 50_000)
    t_post = np.linspace(REA_EVENT_TIME_S + 5.0, REA.duration_s, 500)
    t_eval = np.unique(np.concatenate([t_pre, t_fine, t_post]))

    sol, _, _ = _run_scenario(REA, t_eval=t_eval)
    n = sol.y[IDX_N]
    P0 = float(n[0])

    i_start = int(np.searchsorted(sol.t, REA_EVENT_TIME_S))
    i_end = int(np.searchsorted(sol.t, REA_EVENT_TIME_S + 5.0))
    peak_ratio = float(n[i_start:i_end].max()) / P0

    lo = analytic * (1.0 - INV_PROMPT_JUMP_TOL)
    hi = analytic * (1.0 + INV_PROMPT_JUMP_TOL)
    print(
        f"\n  Analytic β/(β−ρ) = {analytic:.3f}  "
        f"Simulated peak = {peak_ratio:.3f}  "
        f"Tolerance ±{INV_PROMPT_JUMP_TOL*100:.0f}%  "
        f"Window [{lo:.3f}, {hi:.3f}]"
    )
    assert lo <= peak_ratio <= hi, (
        f"INV4: peak power ratio {peak_ratio:.3f} outside [{lo:.3f}, {hi:.3f}] "
        f"(analytic = {analytic:.3f})"
    )


# ── Invariant 5: RPV fluence monotonic and linear in EFPD ─────────────────────

def test_inv5_fluence_monotonic_linear():
    """
    Inv-5 — Cumulative RPV beltline fluence must be:
      (a) Monotonically non-decreasing (frozen during outages, never negative).
      (b) Linear in EFPD — R² of linear regression must exceed INV_FLUENCE_R2_MIN.
    """
    data = _lifetime_data()
    fluence = data["fluence"]
    pf = data["power_frac"]
    t_days = data["t_days"]

    # (a) Monotonicity — allow tiny floating-point noise (1e-3 n/cm² threshold).
    dF = np.diff(fluence)
    assert np.all(dF >= -1e-3), (
        f"INV5-monotone: fluence decreased; min Δfluence = {float(dF.min()):.3e} n/cm²"
    )

    # (b) Linearity vs EFPD.
    dt = np.diff(t_days)
    pf_mid = 0.5 * (pf[:-1] + pf[1:])
    efpd = np.concatenate([[0.0], np.cumsum(pf_mid * dt)])

    mask = pf > 0.01
    if mask.sum() < 10:
        pytest.skip("Fewer than 10 operating points — R² check skipped")

    _, _, r, _, _ = linregress(efpd[mask], fluence[mask])
    r2 = float(r ** 2)
    print(f"\n  Fluence vs EFPD R² = {r2:.6f}  (min {INV_FLUENCE_R2_MIN})")
    assert r2 >= INV_FLUENCE_R2_MIN, (
        f"INV5: fluence-vs-EFPD R² = {r2:.6f} < {INV_FLUENCE_R2_MIN}"
    )


# ── Invariant 6: Equilibrium discharge burnup in [45, 58] GWd/tU ──────────────

def test_inv6_discharge_burnup_range():
    """
    Inv-6 — Equilibrium per-cycle discharge burnup (core-average BU at EOC, before the
    refueling reset) must lie in [INV_DISCHARGE_BU_MIN_GWDTU, INV_DISCHARGE_BU_MAX_GWDTU].

    Uses the EOC burnup of the last *complete* operating cycle.  The final refueling
    outage's power-ascension tail (Phase 3-4, ~8 days) is tagged with the incoming
    cycle number (long_scale.py — so boron uses that cycle's B_BOC), so the highest
    cycle label is a short partial ramp, not a full cycle; reading it directly would
    sample the ascension burnup instead of a converged discharge value.  The 3-batch
    mixing rule BU_new = (2/3)·BU_prev converges the core-average EOC burnup to
    ≈ 2·BU_EOC_CALIBRATED ≈ 46 GWd/tU, inside [45, 58].
    """
    data = _lifetime_data()
    BU = data["BU"]
    cycles = data["cycle"]
    t_days = data["t_days"]

    # A complete cycle spans a full operating phase (~CYCLE_DAYS); the trailing
    # power-ascension tail spans only a few days, so exclude short partial cycles.
    def _span_days(c: int) -> float:
        mask = cycles == c
        return float(t_days[mask].max() - t_days[mask].min())

    complete = [int(c) for c in np.unique(cycles) if _span_days(int(c)) >= 0.5 * CYCLE_DAYS]
    assert complete, "INV6: no complete operating cycle found in lifetime run"
    last_cyc = max(complete)
    BU_eoc = float(BU[cycles == last_cyc].max())
    BU_eoc_gwd = BU_eoc / 1000.0

    print(
        f"\n  Cycle {last_cyc} EOC burnup = {BU_eoc_gwd:.2f} GWd/tU  "
        f"(range [{INV_DISCHARGE_BU_MIN_GWDTU}, {INV_DISCHARGE_BU_MAX_GWDTU}])"
    )
    assert INV_DISCHARGE_BU_MIN_GWDTU <= BU_eoc_gwd <= INV_DISCHARGE_BU_MAX_GWDTU, (
        f"INV6: EOC burnup {BU_eoc_gwd:.2f} GWd/tU outside "
        f"[{INV_DISCHARGE_BU_MIN_GWDTU}, {INV_DISCHARGE_BU_MAX_GWDTU}]"
    )


# ── Invariant 7: η_SG contains ≥1 upward step (SG replacement) ────────────────

def test_inv7_eta_sg_upward_step():
    """
    Inv-7 — η_SG must exhibit at least one upward step of > 1e-4 over the lifetime run,
    indicating a steam-generator replacement event.

    _lifetime_data() enables enable_sg_fouling=True and sg_replacement_years=[20.0].
    Fast fouling (K_SG_FOULING=0.025/yr, tau=2yr) drives η_SG below the reset level
    (0.95×ETA_SG_INIT=0.779) by year 20, so the replacement is an upward step.
    """
    data = _lifetime_data()
    eta = data["eta_SG"]

    d_eta = np.diff(eta)
    n_steps = int(np.sum(d_eta > 1e-4))
    print(
        f"\n  η_SG range [{float(eta.min()):.5f}, {float(eta.max()):.5f}]  "
        f"upward steps > 1e-4: {n_steps}"
    )
    assert n_steps >= 1, (
        f"INV7: no η_SG upward steps in {_LONG_N_CYCLES}-cycle run "
        f"(max_d_eta = {float(d_eta.max()):.2e})"
    )


# ── Invariant 8: Boron-letdown arrays differ between cycles ───────────────────

def test_inv8_boron_letdown_differs():
    """
    Inv-8 — The boron-letdown array for cycle 1 and the last available cycle must NOT
    be identical (max |B_c1 − B_cn| > 1 ppm).

    The current boron formula B = B_BOC × (1 − delta_BU / BU_EOC_CALIBRATED) uses only
    incremental burnup delta_BU which resets to 0 at every BOC.  Because B_BOC and
    BU_EOC_CALIBRATED are constants, all cycles produce IDENTICAL boron profiles —
    so this invariant is expected to FAIL.
    """
    data = _lifetime_data()
    B = data["B"]
    cycles = data["cycle"]
    pf = data["power_frac"]

    last_cyc = int(cycles.max())
    mask_c1 = (cycles == 1) & (pf > 0.99)
    mask_cn = (cycles == last_cyc) & (pf > 0.99)
    B_c1 = B[mask_c1]
    B_cn = B[mask_cn]

    common = min(len(B_c1), len(B_cn))
    if common < 5:
        pytest.skip(f"Too few operating points to compare (c1={len(B_c1)}, last={len(B_cn)})")

    max_diff = float(np.max(np.abs(B_c1[:common] - B_cn[:common])))
    print(
        f"\n  Cycle 1 boron: {float(B_c1[0]):.1f} → {float(B_c1[-1]):.1f} ppm"
        f"\n  Cycle {last_cyc} boron: {float(B_cn[0]):.1f} → {float(B_cn[-1]):.1f} ppm"
        f"\n  Max |difference| = {max_diff:.3f} ppm"
    )
    assert max_diff > 1.0, (
        f"INV8: cycle-1 and cycle-{last_cyc} boron arrays are identical "
        f"(max diff = {max_diff:.3f} ppm). "
        f"boron_letdown() uses delta_BU only — resets identically each cycle."
    )


# ── __main__: print PASS/FAIL table with measured values ──────────────────────

if __name__ == "__main__":
    TESTS = [
        ("INV1", "Reactivity–power consistency",    test_inv1_rho_power_consistency),
        ("INV2", "Single source of truth",          test_inv2_single_source_of_truth),
        ("INV3", "Steady-state energy balance",     test_inv3_steady_state_energy_balance),
        ("INV4", "Rod-ejection prompt jump",        test_inv4_rod_ejection_prompt_jump),
        ("INV5", "Fluence monotonic + linear",      test_inv5_fluence_monotonic_linear),
        ("INV6", "Discharge burnup in range",       test_inv6_discharge_burnup_range),
        ("INV7", "η_SG upward step (SG replacement)", test_inv7_eta_sg_upward_step),
        ("INV8", "Boron letdown differs by cycle",  test_inv8_boron_letdown_differs),
    ]

    print("\n" + "=" * 78)
    print(f"{'#':<6}  {'Invariant':<40}  {'Status':>6}  Measured value / note")
    print("=" * 78)

    results = []
    for code, name, fn in TESTS:
        try:
            fn()
            results.append((code, name, "PASS", ""))
            print(f"{code:<6}  {name:<40}  {'PASS':>6}")
        except AssertionError as exc:
            msg = str(exc).replace("\n", " ")
            results.append((code, name, "FAIL", msg))
            print(f"{code:<6}  {name:<40}  {'FAIL':>6}  {msg}")
        except Exception as exc:
            msg = f"{type(exc).__name__}: {exc}"
            results.append((code, name, "ERROR", msg))
            print(f"{code:<6}  {name:<40}  {'ERROR':>6}  {msg}")
            traceback.print_exc()

    n_pass = sum(1 for *_, s, _ in results if s == "PASS")
    n_fail = len(results) - n_pass
    print("=" * 78)
    print(f"Summary: {n_pass}/{len(results)} PASS   {n_fail} FAIL/ERROR")
