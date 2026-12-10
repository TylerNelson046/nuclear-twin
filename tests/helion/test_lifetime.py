"""Step 9 gate tests — Mode C lifetime timescale hierarchy and breeding.

FaithfulHelionSpec.md §9 Step 9 gate (Mode C):
  - Snapshot handoff between zoom tiers
  - [H-14] breeding/decay active on long scales only
  - DAILY/MONTHLY/YEARLY use quasi-static forms (no pulse kinetics ODE)
  - Lifetime totals reconcile with Mode B per-pulse accounting × pulse count
"""

from __future__ import annotations

import numpy as np
import pytest

import config as cfg
from physics.helion.params import LifetimeParams, SinglePulseParams
from physics.helion.presets import get_preset
from physics.helion.breeding import breeding_rates, tritium_decay_rate
from physics.helion.lifetime import (
    HelionTimescale,
    PerPulseRates,
    build_long_initial_state,
    check_mode_c_gate,
    run_lifetime,
    timescale_uses_pulse_ode,
    timescale_uses_quasi_static,
)
from sim_runner import build_initial_state_vector, build_pulse_schedule, run_mode_c
from solvers.helion_zoom import (
    derive_burn_template,
    derive_per_pulse_rates,
    helion_timescale_from_zoom,
    interpolate_lifetime_snapshot,
    make_zoom_context,
    run_short_scale_at_snapshot,
)
from solvers.zoom import make_anchor


def _sample_rates() -> PerPulseRates:
    return PerPulseRates(
        r_dN_D=1.0e15,
        r_dN_He3=5.0e14,
        r_N_He3_bred=2.0e14,
        r_N_T_prod=1.0e12,
        r_N_T_dt_burn=0.0,
        r_N_n=2.0e11,
        r_E_fus=1.0e4,
    )


def _interp_args(result, t_anchor: float, ts: HelionTimescale, f_rep: float = 1.0):
    """Pack lifetime arrays for interpolate_lifetime_snapshot."""
    return interpolate_lifetime_snapshot(
        result.t_s,
        result.N_D,
        result.N_He3,
        result.N_T,
        result.N_cap_cycles,
        result.N_n_cum,
        result.N_T_prod_cum,
        result.N_He3_bred_cum,
        t_anchor,
        f_rep,
        ts,
    )


def test_tritium_decay_rate_sign() -> None:
    """T decay removes tritium inventory on Mode C scales."""
    rate = tritium_decay_rate(1.0e18)
    assert rate < 0.0
    assert rate == pytest.approx(-cfg.HELION_LAMBDA_TRITIUM * 1.0e18)


def test_breeding_rates_no_decay_on_pulse_scale() -> None:
    """Pulse-scale call omits λ_T decay term."""
    br = breeding_rates(1e22, 1e22, 0.0, 8.0, 0.01, include_tritium_decay=False)
    assert br.dN_T_decay_dt == 0.0
    assert br.dN_He3_from_T_decay_dt == 0.0


def test_breeding_rates_decay_on_lifetime_scale() -> None:
    """Mode C activates T→³He decay channels."""
    br = breeding_rates(
        1e22, 1e22, 0.0, 8.0, 0.01,
        include_tritium_decay=True,
        N_T_inventory=1.0e20,
    )
    assert br.dN_T_decay_dt < 0.0
    assert br.dN_He3_from_T_decay_dt > 0.0
    assert br.dN_He3_from_T_decay_dt == pytest.approx(-br.dN_T_decay_dt)


def test_lifetime_integration_completes() -> None:
    result = run_lifetime(1.0, 1.0, _sample_rates(), n_points=50)
    assert len(result.t_s) == 50
    assert result.N_D[-1] < result.N_D[0]
    assert result.N_T[-1] > 0.0
    assert result.N_n_cum[-1] > 0.0
    assert result.N_T_prod_cum[-1] > 0.0
    assert result.N_cap_cycles[-1] == pytest.approx(1.0 * cfg.SECONDS_PER_YEAR, rel=0.01)


def test_capacitor_cycles_accumulate_at_f_rep() -> None:
    f_rep = 2.0
    sim_yr = 0.5
    result = run_lifetime(sim_yr, f_rep, _sample_rates(), n_points=30)
    expected = f_rep * sim_yr * cfg.SECONDS_PER_YEAR
    assert result.final_snapshot.N_cap_cycles == pytest.approx(expected, rel=0.01)


def test_timescale_coupling_rules() -> None:
    """MICRO/MESO → pulse ODE; DAILY+ → quasi-static only."""
    assert timescale_uses_pulse_ode(HelionTimescale.MICRO)
    assert timescale_uses_pulse_ode(HelionTimescale.MESO)
    assert not timescale_uses_pulse_ode(HelionTimescale.DAILY)

    assert timescale_uses_quasi_static(HelionTimescale.YEARLY)
    assert timescale_uses_quasi_static(HelionTimescale.MONTHLY)
    assert timescale_uses_quasi_static(HelionTimescale.DAILY)
    assert not timescale_uses_quasi_static(HelionTimescale.MICRO)


def test_helion_timescale_from_zoom_matches_pwr_hierarchy() -> None:
    assert helion_timescale_from_zoom("Year") == HelionTimescale.YEARLY
    assert helion_timescale_from_zoom("Day") == HelionTimescale.DAILY
    assert helion_timescale_from_zoom("Second") == HelionTimescale.MICRO


def test_snapshot_interpolation_handoff() -> None:
    """Snapshot at anchor time interpolates long-scale state correctly."""
    result = run_lifetime(1.0, 1.0, _sample_rates(), n_points=100)
    t_mid = 0.5 * cfg.SECONDS_PER_YEAR
    snap = _interp_args(result, t_mid, HelionTimescale.MONTHLY)
    assert snap.t_s == pytest.approx(t_mid)
    assert snap.timescale == HelionTimescale.MONTHLY
    assert snap.N_D_bulk < cfg.HELION_BULK_N_D_0


def test_zoom_context_selects_equation_set() -> None:
    result = run_lifetime(1.0, 1.0, _sample_rates(), n_points=50)
    anchor_day = make_anchor("Day", year=0, month=6, day=15)
    ctx = make_zoom_context(anchor_day, result, f_rep=1.0)
    assert ctx.uses_quasi_static
    assert not ctx.uses_pulse_ode

    anchor_sec = make_anchor("Second", year=0, month=6, day=15, hour=12, minute=30, second=15)
    ctx_micro = make_zoom_context(anchor_sec, result, f_rep=1.0)
    assert ctx_micro.uses_pulse_ode
    assert not ctx_micro.uses_quasi_static


def test_short_scale_forbidden_at_daily_zoom() -> None:
    y0 = build_long_initial_state()
    t_end = cfg.SECONDS_PER_YEAR
    snap = interpolate_lifetime_snapshot(
        np.array([0.0, t_end]),
        np.array([cfg.HELION_BULK_N_D_0, cfg.HELION_BULK_N_D_0 * 0.9]),
        np.array([cfg.HELION_BULK_N_HE3_0, cfg.HELION_BULK_N_HE3_0 * 0.9]),
        np.array([0.0, 1.0e15]),
        np.array([0.0, t_end]),
        np.array([0.0, 1.0e12]),
        np.array([0.0, 1.0e12]),
        np.array([0.0, 1.0e11]),
        0.0,
        1.0,
        HelionTimescale.DAILY,
    )
    with pytest.raises(ValueError, match="forbidden"):
        run_short_scale_at_snapshot(SinglePulseParams(n_points=80), snap, n_points=80)


def test_short_scale_runs_at_micro_zoom() -> None:
    result = run_lifetime(1.0, 1.0, _sample_rates(), n_points=20)
    anchor = make_anchor("Second", year=0, month=1, day=1, hour=0, minute=0, second=0)
    ctx = make_zoom_context(anchor, result, f_rep=1.0)
    sol, t, y = run_short_scale_at_snapshot(
        SinglePulseParams(n_points=100),
        ctx.snapshot,
        n_points=100,
    )
    assert len(t) == 100
    assert y.shape[0] == 11


def test_mode_c_orchestrator_end_to_end() -> None:
    lp = LifetimeParams(
        pulse=SinglePulseParams(n_points=100),
        t_years=1.0,
        f_rep=1.0,
        n_points=50,
    )
    bundle = run_mode_c(lp)
    assert bundle.success
    assert bundle.lifetime.sim_years == lp.t_years
    assert bundle.reference_pulse.success
    assert bundle.lifetime.final_snapshot.N_cap_cycles > 0.0
    assert bundle.lifetime.final_snapshot.N_n_cum > 0.0


def test_derive_per_pulse_rates_from_representative_pulse() -> None:
    rates = derive_per_pulse_rates(SinglePulseParams(n_points=80), f_rep=1.0, n_points=80)
    assert rates.r_E_fus >= 0.0
    assert rates.r_N_T_prod >= 0.0
    assert rates.r_N_He3_bred >= 0.0


def test_lifetime_he3_bulk_increases_with_bred_channel() -> None:
    """[H-14] DDn→³He bred rate adds to bulk N_He3 on Mode C scales."""
    deplete = _sample_rates()
    bred_only = PerPulseRates(
        r_dN_D=0.0,
        r_dN_He3=0.0,
        r_N_He3_bred=1.0e15,
        r_N_T_prod=0.0,
        r_N_T_dt_burn=0.0,
        r_N_n=0.0,
        r_E_fus=0.0,
    )
    r_deplete = run_lifetime(0.01, 1.0, deplete, n_points=20)
    r_bred = run_lifetime(0.01, 1.0, bred_only, n_points=20)
    assert r_bred.N_He3[-1] > r_deplete.N_He3[-1]


def test_cumulative_neutrons_monotone() -> None:
    """[H-14] N_n_cum is non-decreasing over the lifetime horizon."""
    result = run_lifetime(1.0, 1.0, _sample_rates(), n_points=100)
    assert np.all(np.diff(result.N_n_cum) >= -1e-6)


def test_step9_gate_mode_c_nominal(capsys) -> None:
    """[H-14] STEP 9 GATE — lifetime vs Mode B scaling; print PASS/FAIL."""
    preset = get_preset("nominal")
    params = preset.params
    schedule = build_pulse_schedule(params, preset=preset)
    y0 = build_initial_state_vector(params)
    n_points = min(params.n_points, 300)

    template = derive_burn_template(params, f_rep=cfg.HELION_F_REP_NOMINAL, n_points=n_points)

    gate_1yr = check_mode_c_gate(
        y0, schedule, burn_template=template,
        sim_years=1.0,
        f_rep=cfg.HELION_F_REP_NOMINAL,
        n_points=365,
        n_points_pulse=n_points,
    )
    print(gate_1yr.report)

    assert gate_1yr.passed
    assert gate_1yr.lifetime.fuel_cycle_closed
    assert "VERDICT: PASS" in gate_1yr.report
    assert gate_1yr.lifetime.final_snapshot.N_n_cum > 0.0
    assert gate_1yr.lifetime.capacitor_life_fraction > 0.0
    assert gate_1yr.lifetime.lifetime_limiter == "capacitor_cycles"

    n_pulses = 10
    sim_years_short = n_pulses / (cfg.HELION_F_REP_NOMINAL * cfg.SECONDS_PER_YEAR)
    gate_short = check_mode_c_gate(
        y0, schedule, burn_template=template,
        sim_years=sim_years_short,
        f_rep=cfg.HELION_F_REP_NOMINAL,
        n_points=50,
        n_points_pulse=n_points,
        mode_b_max_pulses=20,
    )
    assert gate_short.passed
    assert gate_short.mode_b_equiv is not None
    assert gate_short.mode_b_equiv.n_pulses == n_pulses

    captured = capsys.readouterr()
    assert "Step 9 GATE" in captured.out
    assert "PASS" in captured.out


def test_mode_c_25yr_fuel_cycle_and_dt_growth() -> None:
    """25-yr run: fuel cycle closes; D-T fusion fraction grows with bred tritium."""
    params = SinglePulseParams(n_points=100)
    template = derive_burn_template(params, f_rep=1.0, n_points=100)
    result = run_lifetime(25.0, 1.0, burn_template=template, n_points=120)
    assert result.fuel_cycle_closed
    assert result.N_He3_bred_cum[-1] > 0.0
    assert result.N_T_prod_cum[-1] > 0.0
    assert result.f_dt[-1] >= result.f_dt[0]
    assert result.final_snapshot.N_He3_bred_cum > 0.0
    assert result.capacitor_life_fraction > 0.2


def test_l4_breeding_toggle_controls_h14_fuel_cycle() -> None:
    """L4 ``breeding_enabled`` gates [H-14] breeding/decay without moving baseline fusion."""
    params = SinglePulseParams(n_points=100)
    template = derive_burn_template(params, f_rep=1.0, n_points=100)
    bred_on = run_lifetime(0.1, 1.0, burn_template=template, n_points=30, breeding_enabled=True)
    bred_off = run_lifetime(0.1, 1.0, burn_template=template, n_points=30, breeding_enabled=False)
    assert bred_on.N_He3_bred_cum[-1] > bred_off.N_He3_bred_cum[-1]
    assert bred_on.N_T_prod_cum[-1] > bred_off.N_T_prod_cum[-1]
    assert bred_off.N_T[-1] == pytest.approx(0.0)
    assert bred_on.N_n_cum[-1] == pytest.approx(bred_off.N_n_cum[-1])
