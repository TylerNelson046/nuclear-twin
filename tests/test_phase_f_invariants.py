"""Phase F — restored live invariants lost in R4 (RRepair Appendix A "Coverage losses").

Every test here runs against the LIVE physics path:
  - Helion [H-15] dual-gain seam: P_avg_net_W identity and the single-budget mirror seam.
  - PWR reactivity ledger: waterfall reconciliation, temperature defect, shutdown margin.
  - MSR 18-state layout, constants coherence, and the criticality-plug steady state.

Deleted-capability record (no test possible): the PWR "shutdown-margin KPI card" factory and
the load-following / lifetime views were deleted (Phases 3, 6.4, F). The shutdown-margin
physics is still asserted below on the live ODE snapshot (rods-in, hot-zero-power ledger).
"""

from __future__ import annotations

import math

import numpy as np
import pytest

import config as cfg
from physics.helion.params import SinglePulseParams
from sim_runner import cycle_budget_for, dual_gain_for, run_mode_a
from solvers.msr_short import build_steady_state_msr
from solvers.short_scale import ode_steady_snapshot

_WATERFALL_KEYS = ("external", "doppler", "moderator", "xenon", "samarium", "boron", "void", "bias")


# ── Helion [H-15] ────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
def helion_result():
    return run_mode_a(SinglePulseParams(n_points=120))


def test_p_avg_net_w_is_the_watts_mirror_of_q_eng_system(helion_result) -> None:
    """[H-15] P_avg_net = (Q_eng_system − 1)·(E_cap·f_rep + P_parasitic) exactly when active."""
    for f_rep in (0.5, 1.0, 5.0):
        g = dual_gain_for(helion_result, f_rep=f_rep, parasitic_active=True)
        denom = g.E_cap * f_rep + g.P_parasitic
        assert g.P_avg_net_W == pytest.approx((g.Q_eng_system - 1.0) * denom, rel=1e-9)
        recovered = (g.E_recov_comp + g.E_recov_fus + g.E_recov_circuit) * f_rep
        assert g.P_avg_net_W == pytest.approx(recovered - denom, rel=1e-9)


def test_p_avg_net_w_is_nan_when_inactive(helion_result) -> None:
    assert math.isnan(dual_gain_for(helion_result).P_avg_net_W)
    assert math.isnan(dual_gain_for(helion_result, f_rep=1.0, parasitic_active=False).P_avg_net_W)


def test_dual_gain_mirror_seam_reproduces_the_single_budget(helion_result) -> None:
    """One accounting path: Q_eng_gross equals the CycleEnergyBudget Q_eng to bit precision."""
    budget = cycle_budget_for(helion_result)
    g = dual_gain_for(helion_result)
    assert g.Q_eng_gross == pytest.approx(budget.Q_eng, rel=1e-12, abs=0.0)
    assert g.E_cap == pytest.approx(budget.E_cap, rel=1e-12)


# ── PWR reactivity ledger ────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "pf,rod,boron",
    [(1.0, 0.0, 1200.0), (0.5, 0.0, 1200.0), (0.05, 0.0, 1200.0), (0.05, 1.0, 1200.0), (1.0, 0.3, 900.0)],
)
def test_waterfall_components_reconcile_to_total(pf: float, rod: float, boron: float) -> None:
    """The waterfall bars must reproduce the net ρ that the ODE actually uses. The reference is NOT the
    ledger's own 'total' (defined as the component sum): it is dn/dt from the production RHS, which
    assembles ρ independently inside `_pwr_rhs`. Point kinetics (Eq I.1.1a):
        dn/dt = ((ρ − β)/Λ)·n + Σ λ_i C_i   ⇒   ρ_implied = β + Λ·(dn/dt − Σ λ_i C_i)/n,
    so Σ bars must equal ρ_implied (to the stiff-division tolerance)."""
    import numpy as np

    from config import BETA_TOTAL, LAMBDA_GROUPS, LAMBDA_PROMPT, MDOT_RATED
    from solvers.short_scale import IDX_C, IDX_N, _pwr_rhs

    snap = ode_steady_snapshot(pf, B_ppm=boron, rod_fraction=rod)
    y = np.array(snap.y0, dtype=float)
    dy = _pwr_rhs(
        0.0, y, lambda t: snap.rho_ext, snap.rho_bias,
        lambda t: snap.mdot_kg_s / float(MDOT_RATED), lambda t: boron, lambda t: 0.0, lambda t: 1.0,
    )
    n = float(y[IDX_N])
    delayed = float(np.dot(np.asarray(LAMBDA_GROUPS, dtype=float), y[IDX_C]))
    rho_implied_pcm = 1e5 * (float(BETA_TOTAL) + float(LAMBDA_PROMPT) * (float(dy[IDX_N]) - delayed) / n)
    bars_pcm = sum(snap.comps_pcm()[k] for k in _WATERFALL_KEYS)
    assert bars_pcm == pytest.approx(rho_implied_pcm, abs=0.5), (bars_pcm, rho_implied_pcm)


def test_waterfall_reconciles_with_a_saturated_coolant_so_the_void_bar_is_nonzero() -> None:
    """The cases above never leave single-phase water, so their void bar is 0 and a missing/mis-signed void
    term could not fail them. Here the coolant node is pushed above T_sat (two-phase onset): the void bar is
    non-zero and the bars must still reproduce the ρ the production RHS actually uses (point kinetics)."""
    from config import (BETA_TOTAL, LAMBDA_GROUPS, LAMBDA_PROMPT, MDOT_RATED, SAT_TEMP_PRIMARY_C)
    from solvers.short_scale import IDX_C, IDX_N, IDX_TCOOL, _pwr_rhs, reactivity_from_state

    snap = ode_steady_snapshot(1.0, B_ppm=1200.0, rod_fraction=0.0)
    y = np.array(snap.y0, dtype=float)
    y[IDX_TCOOL] = float(SAT_TEMP_PRIMARY_C) + 6.0  # saturated / boiling onset
    comps = reactivity_from_state(y, B_ppm=1200.0, rho_ext=snap.rho_ext, rho_bias=snap.rho_bias)
    assert comps["void"] != 0.0, "test premise: the void bar must be non-zero at T_cool > T_sat"
    dy = _pwr_rhs(
        0.0, y, lambda t: snap.rho_ext, snap.rho_bias,
        lambda t: snap.mdot_kg_s / float(MDOT_RATED), lambda t: 1200.0, lambda t: 0.0, lambda t: 1.0,
    )
    delayed = float(np.dot(np.asarray(LAMBDA_GROUPS, dtype=float), y[IDX_C]))
    rho_implied_pcm = 1e5 * (float(BETA_TOTAL) + float(LAMBDA_PROMPT) * (float(dy[IDX_N]) - delayed) / float(y[IDX_N]))
    bars_pcm = 1e5 * sum(comps[k] for k in _WATERFALL_KEYS)
    assert bars_pcm == pytest.approx(rho_implied_pcm, abs=0.5), (bars_pcm, rho_implied_pcm)
    # and dropping the void bar would break the reconciliation (the test can fail)
    assert abs((bars_pcm - 1e5 * comps["void"]) - rho_implied_pcm) > 1.0


def test_hfp_defect_and_critical_ledger() -> None:
    """HFP/BOC: ρ_net = 0; Doppler defect ≈ −900…−950 pcm (config note); defect is negative."""
    comps = ode_steady_snapshot(1.0, force_critical=False).comps_pcm()
    assert comps["total"] == pytest.approx(0.0, abs=1e-6)
    assert -1000.0 < comps["doppler"] < -850.0
    zp = ode_steady_snapshot(0.0).comps_pcm()
    defect = (comps["doppler"] + comps["moderator"]) - (zp["doppler"] + zp["moderator"])
    assert -2200.0 < defect < -1200.0, f"temperature defect {defect:.0f} pcm outside the PWR band"


def test_shutdown_margin_rods_in_hot_zero_power() -> None:
    """All rods in at zero power, BOC boron: net ρ ≤ −SHUTDOWN_MARGIN_MIN_PCM (margin ≥ minimum)."""
    snap = ode_steady_snapshot(0.0, rod_fraction=1.0).comps_pcm()
    margin = -snap["total"]
    assert margin >= cfg.SHUTDOWN_MARGIN_MIN_PCM
    # and rods out at the same state is NOT a shutdown (sanity: margin comes from the rods)
    assert ode_steady_snapshot(0.0, rod_fraction=0.0).comps_pcm()["total"] > snap["total"]


# ── MSR 18-state layout / constants ─────────────────────────────────────────
def test_msr_state_layout_is_18_and_indices_partition_it() -> None:
    assert cfg.MSR_STATE_LEN == 18
    idx = [cfg.MSR_IDX_N, cfg.MSR_IDX_TFUEL, cfg.MSR_IDX_TGRAPH, cfg.MSR_IDX_THX, cfg.MSR_IDX_I, cfg.MSR_IDX_XE]
    idx += list(range(*cfg.MSR_IDX_CC.indices(18))) + list(range(*cfg.MSR_IDX_CL.indices(18)))
    assert sorted(idx) == list(range(18))
    y0, _ = build_steady_state_msr(1.0, 1.0, cfg.MSR_FUEL_CYCLE_ENRICHED_U, 1.0)
    assert y0.shape == (18,) and np.all(np.isfinite(y0))


def test_msr_constants_are_coherent_with_the_rated_design() -> None:
    """MDOT sized so rated ΔT = P/(ṁ·Cp) ≈ 28 °C; T_ref is the mid of T_in/T_out; masses > 0."""
    dT = cfg.P_RATED_MSR_TH / (cfg.MDOT_SALT_MSR * cfg.CP_SALT_MSR)
    assert dT == pytest.approx(cfg.DELTA_T_RATED_MSR, abs=0.5)
    assert cfg.T_FUEL_REF_MSR == pytest.approx(649.0)
    assert min(cfg.M_SALT_CORE_MSR, cfg.M_SALT_HX_MSR, cfg.M_GRAPH_MSR) > 0.0
    assert cfg.ALPHA_FUEL_MSR < 0.0 and cfg.ALPHA_GRAPH_MSR < 0.0


def test_msr_steady_state_is_critical_with_the_plug() -> None:
    """The criticality plug makes rho_ext = 0 exactly critical: dn/dt = 0 in the steady state."""
    from solvers.msr_short import _msr_rhs

    y0, bias = build_steady_state_msr(1.0, 1.0, cfg.MSR_FUEL_CYCLE_ENRICHED_U, 1.0)
    dy = _msr_rhs(
        0.0, y0, lambda t: 0.0, bias, lambda t: 1.0, lambda t: cfg.P_RATED_MSR_TH,
        cfg.MSR_FUEL_CYCLE_ENRICHED_U, 1.0,
    )
    assert abs(dy[cfg.MSR_IDX_N]) < 1e-6 * max(1.0, abs(y0[cfg.MSR_IDX_N]))
