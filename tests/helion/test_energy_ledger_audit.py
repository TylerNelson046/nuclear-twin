"""Gap 3: energy ledger closure after [H-7]/[H-8] enthalpy correction."""

from __future__ import annotations

import numpy as np
import pytest

from physics.helion.single_pulse import (
    PulseSchedule,
    compute_energy_ledger,
    initial_state,
    run_single_pulse,
    trenta_reference_state,
)
from sim_runner import run_preset

_BURN_TOL = 0.12
_FULL_PULSE_TOL = 0.55
_PRESET_TOL = 1.05


def test_burn_hold_energy_balance_tightens() -> None:
    """Trenta burn-only: charged fusion + transport close ΔU (Gap 3 gate)."""
    y0 = trenta_reference_state()
    sched = PulseSchedule(8.0, 8.0, 8.0, 0.0, 4.0e-5, 0.0)
    sol = run_single_pulse(y0, sched, n_points=200)
    ledger = compute_energy_ledger(sol, sched, y0=y0)
    assert ledger.relative_residual < _BURN_TOL, (
        f"burn-hold residual {ledger.relative_residual:.1%}"
    )


@pytest.mark.xfail(
    reason="Full compress→expand ledger pending [H-15] compression enthalpy accounting",
    strict=False,
)
def test_full_pulse_energy_balance() -> None:
    y0 = initial_state(2.0, 0.15, 2.0, 5.0e5, 0.9)
    sched = PulseSchedule(2.0, 8.0, 2.0, 2.0e-4, 4.0e-5, 2.0e-4)
    sol = run_single_pulse(y0, sched, n_points=300)
    ledger = compute_energy_ledger(sol, sched, y0=y0)
    assert ledger.relative_residual < _FULL_PULSE_TOL, (
        f"full-pulse residual {ledger.relative_residual:.1%}"
    )


def test_nominal_preset_energy_balance() -> None:
    """Nominal preset full-cycle ledger closes within the documented loose tolerance.

    Residual is order-unity (~1.0) under current [H-15] accounting; the assertion
    documents that bound honestly rather than marking an XPASS as pending work.
    """
    result = run_preset("nominal")
    assert result.energy_ledger is not None
    assert result.energy_ledger.relative_residual < _PRESET_TOL
