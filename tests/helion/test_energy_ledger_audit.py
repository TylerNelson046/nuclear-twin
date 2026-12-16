"""Gap 3: energy ledger closure after [H-7]/[H-8] enthalpy correction.

Phase E residual honesty: burn-hold stays a tight gate. Full-pulse / nominal
preset residuals are order-unity under current [H-15] accounting — tests must
NOT claim "closes" under a vacuous 105% tolerance that would pass a 100% residual.
"""

from __future__ import annotations

import pytest

from physics.helion.single_pulse import (
    PulseSchedule,
    compute_energy_ledger,
    initial_state,
    run_single_pulse,
    trenta_reference_state,
)
from tests.support import run_preset

_BURN_TOL = 0.12
# Full-pulse residual is order-unity (~1.0) pending compression enthalpy accounting.
_FULL_PULSE_ORDER_UNITY = (0.5, 1.15)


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
    strict=True,
)
def test_full_pulse_energy_balance_closes() -> None:
    """Aspirational close gate — currently xfail; do not weaken burn-hold."""
    y0 = initial_state(2.0, 0.15, 2.0, 5.0e5, 0.9)
    sched = PulseSchedule(2.0, 8.0, 2.0, 2.0e-4, 4.0e-5, 2.0e-4)
    sol = run_single_pulse(y0, sched, n_points=300)
    ledger = compute_energy_ledger(sol, sched, y0=y0)
    assert ledger.relative_residual < _BURN_TOL, (
        f"full-pulse residual {ledger.relative_residual:.1%}"
    )


def test_full_pulse_residual_is_order_unity_does_not_close() -> None:
    """Document that full-pulse residual is ~1.0 — not a closing claim (Phase E)."""
    y0 = initial_state(2.0, 0.15, 2.0, 5.0e5, 0.9)
    sched = PulseSchedule(2.0, 8.0, 2.0, 2.0e-4, 4.0e-5, 2.0e-4)
    sol = run_single_pulse(y0, sched, n_points=300)
    ledger = compute_energy_ledger(sol, sched, y0=y0)
    lo, hi = _FULL_PULSE_ORDER_UNITY
    assert lo <= ledger.relative_residual <= hi, (
        f"expected order-unity residual in [{lo}, {hi}], "
        f"got {ledger.relative_residual:.1%} — do not treat as closed"
    )


def test_nominal_preset_energy_balance_does_not_close() -> None:
    """Nominal preset full-cycle residual is order-unity; not a 'closes' claim.

    Phase E / Appendix A: a 100% residual must not pass under a 105% 'closes'
    tolerance. Burn-hold closure is gated separately above.
    """
    result = run_preset("nominal")
    assert result.energy_ledger is not None
    residual = float(result.energy_ledger.relative_residual)
    lo, hi = _FULL_PULSE_ORDER_UNITY
    assert lo <= residual <= hi, (
        f"nominal residual {residual:.1%} — expected order-unity "
        f"(does not close); not a vacuous <1.05 pass"
    )
