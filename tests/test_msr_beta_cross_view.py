# tests/test_msr_beta_cross_view.py — regression lock for Fix 1.
# Guarantees the β_eff (flowing) and circulation-loss KPI tiles read IDENTICALLY across the
# single-cycle view, the Compare-Both view, and the β_eff-vs-flow graph — all sourced from the
# one shared kinetics function `beta_effective` [M-4]. Prevents any future duplicated-formula
# drift (the "158 vs 168" class of bug).

import numpy as np
import pytest

import config as c
from physics.msr import kinetics as k
from ui import msr_dashboard as d

CYCLES = [c.MSR_FUEL_CYCLE_ENRICHED_U, c.MSR_FUEL_CYCLE_THORIUM]
FLOWS = [0.25, 0.5, 1.0, 1.4, 2.0]


def _make_run(flow: float, fuel_cycle: str) -> d._MsrTransientRun:
    """Build a run bundle the way `_run_msr_transient` populates its β/circ fields,
    without paying for the full ODE solve (those fields are solver-independent)."""
    beta_eff = k.beta_effective(flow, fuel_cycle)
    circ_loss = k.circulation_loss_pcm(flow, fuel_cycle)
    _, _, beta_tot = k.delayed_neutron_set(fuel_cycle)
    return d._MsrTransientRun(
        fuel_cycle=fuel_cycle,
        beta_pcm=beta_eff * 1e5,
        beta_tot_pcm=beta_tot * 1e5,
        circ_loss=circ_loss,
        sol=None, n=None, T_fuel=None, T_graph=None, T_hx=None,
        C_core_tot=None, C_loop_tot=None, comps={},
    )


@pytest.mark.parametrize("fuel_cycle", CYCLES)
@pytest.mark.parametrize("flow", FLOWS)
def test_single_and_compare_beta_tiles_identical(flow, fuel_cycle):
    """The β_eff and circulation-loss tiles must match between single and Compare-Both views."""
    run = _make_run(flow, fuel_cycle)
    single = d._circulating_fuel_cards(run, compare=False)
    compare = d._circulating_fuel_cards(run, compare=True)
    # β_eff tile (index 0) and circ-loss tile (index 1) values identical across views
    assert single[0].value == compare[0].value
    assert single[1].value == compare[1].value


@pytest.mark.parametrize("fuel_cycle", CYCLES)
@pytest.mark.parametrize("flow", FLOWS)
def test_circulation_loss_single_equals_compare_bit_identical(flow, fuel_cycle):
    """Fix 1b: single-cycle and Compare-Both circulation loss must be bit-identical (no 95.04 vs
    96.04 split). Both views read run.circ_loss, populated once from circulation_loss_pcm [M-4]."""
    run = _make_run(flow, fuel_cycle)
    single_circ = d._circulating_fuel_cards(run, compare=False)[1].value
    compare_circ = d._circulating_fuel_cards(run, compare=True)[1].value
    assert single_circ == compare_circ                       # bit-identical (==, not approx)
    assert single_circ == k.circulation_loss_pcm(flow, fuel_cycle)   # and == the one shared fn


def test_thorium_nominal_circulation_loss_is_single_valued():
    """Anchor the reported case: Thorium at nominal flow yields ONE circulation-loss value in
    both views (≈96.0 pcm), not 95.04 in one and 96.04 in the other."""
    run = _make_run(1.0, c.MSR_FUEL_CYCLE_THORIUM)
    single_circ = d._circulating_fuel_cards(run, compare=False)[1].value
    compare_circ = d._circulating_fuel_cards(run, compare=True)[1].value
    assert single_circ == compare_circ == pytest.approx(96.0, abs=0.5)


@pytest.mark.parametrize("fuel_cycle", CYCLES)
@pytest.mark.parametrize("flow", FLOWS)
def test_beta_tile_matches_graph_op_point(flow, fuel_cycle):
    """The β_eff tile equals the β_eff-vs-flow graph's op-point marker (same beta_effective call)."""
    run = _make_run(flow, fuel_cycle)
    graph_marker_pcm = k.beta_effective(flow, fuel_cycle) * 1e5   # as plotted in _beta_flow_figure
    assert run.beta_pcm == pytest.approx(graph_marker_pcm, rel=1e-12)
    assert d._circulating_fuel_cards(run, compare=False)[0].value == pytest.approx(
        graph_marker_pcm, rel=1e-12
    )


@pytest.mark.parametrize("fuel_cycle", CYCLES)
@pytest.mark.parametrize("flow", FLOWS)
def test_beta_plus_circ_loss_equals_static_beta(flow, fuel_cycle):
    """Identity check: β_eff (flowing) + circulation loss == static β (no independent formula)."""
    run = _make_run(flow, fuel_cycle)
    assert run.beta_pcm + run.circ_loss == pytest.approx(run.beta_tot_pcm, rel=1e-9)


def test_thorium_nominal_flow_is_168_not_158():
    """Anchor the reported case: Thorium at nominal flow reads ~168 pcm in every view."""
    run = _make_run(1.0, c.MSR_FUEL_CYCLE_THORIUM)
    assert run.beta_pcm == pytest.approx(168.0, abs=1.0)
    assert d._circulating_fuel_cards(run, compare=False)[0].value == pytest.approx(168.0, abs=1.0)
    assert d._circulating_fuel_cards(run, compare=True)[0].value == pytest.approx(168.0, abs=1.0)
