"""
tests/test_physics_invariants.py

Short-scale physics invariant checks (INV1–INV4) for the nuclear reactor digital twin.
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

# Allow running as a script from any working directory.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import (
    B_BOC,
    BETA_TOTAL,
    CP_COOLANT,
    IDX_N,
    IDX_TCOOL,
    INV_ENERGY_BALANCE_RESIDUAL,
    INV_PROMPT_JUMP_TOL,
    INV_RHO_POWER_WINDOW_S,
    MDOT_RATED,
    P_RATED_TH,
    REA_EVENT_TIME_S,
    REA_WORTH_PCM,
    SAT_TEMP_PRIMARY_C,
    T_INLET,
)
from scenarios.library import BORON_DILUTION, LOFA, REA, SCRAM, SBO
from solvers.short_scale import build_steady_state, reactivity_components, run_pwr_short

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


# ── __main__: print PASS/FAIL table with measured values ──────────────────────

if __name__ == "__main__":
    TESTS = [
        ("INV1", "Reactivity–power consistency",    test_inv1_rho_power_consistency),
        ("INV2", "Single source of truth",          test_inv2_single_source_of_truth),
        ("INV3", "Steady-state energy balance",     test_inv3_steady_state_energy_balance),
        ("INV4", "Rod-ejection prompt jump",        test_inv4_rod_ejection_prompt_jump),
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
