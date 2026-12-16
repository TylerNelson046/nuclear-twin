"""Gate tests: orchestrator emits per-sample diagnostic traces (Polaris Mode A).

Returns T_i, T_e, T_i/T_e, P_ei, P_fus (+ charged/neutron split), and cumulative
E_fus as time series, WITHOUT regressing the Step-6 whole-pulse energy balance.
  (1) Traces emitted on every Mode A run; all series length == len(t), finite.
  (2) P_fus_total == P_fus_charged + P_fus_neutron (exhaustive §3.8 split).
  (3) T_ratio == T_i/T_e; E_fus_cum non-decreasing and equals state idx 8.
  (4) Step-6 burn-hold energy balance still closes (no regression).
"""

from __future__ import annotations

import numpy as np

from physics.helion.single_pulse import (
    IDX_E_FUS_CUM,
    PulseSchedule,
    PulseTraces,
    compute_energy_ledger,
    pulse_power_traces,
    run_single_pulse,
    trenta_reference_state,
)
from tests.support import run_preset

_PRESETS = ("nominal", "underdriven", "magnet_quench", "conservative", "aggressive")
_SERIES = ("t", "T_i", "T_e", "T_ratio", "P_ei", "P_fus_total",
           "P_fus_charged", "P_fus_neutron", "E_fus_cum")


def test_traces_emitted_every_run():
    """(1) Every Mode A run emits aligned, finite trace arrays."""
    for key in _PRESETS:
        r = run_preset(key)
        tr = r.traces
        assert isinstance(tr, PulseTraces), f"{key}: traces not emitted"
        n = len(r.t)
        for name in _SERIES:
            arr = getattr(tr, name)
            assert arr.shape == (n,), f"{key}.{name} shape {arr.shape} != ({n},)"
            assert np.all(np.isfinite(arr)), f"{key}.{name} non-finite"


def test_charged_neutron_split_exhaustive():
    """(2) P_fus_total = P_fus_charged + P_fus_neutron at every sample (§3.8)."""
    for key in _PRESETS:
        tr = run_preset(key).traces
        err = np.max(np.abs(tr.P_fus_total - (tr.P_fus_charged + tr.P_fus_neutron)))
        assert err < 1e-6, f"{key}: split residual {err:.2e}"
        assert np.all(tr.P_fus_charged >= 0.0) and np.all(tr.P_fus_neutron >= 0.0)


def test_ratio_and_efus_consistency():
    """(3) T_ratio = T_i/T_e; E_fus_cum monotonic and matches state idx 8."""
    for key in _PRESETS:
        r = run_preset(key)
        tr = r.traces
        np.testing.assert_allclose(tr.T_ratio, tr.T_i / np.maximum(tr.T_e, 1e-6), rtol=1e-12)
        assert np.all(np.diff(tr.E_fus_cum) >= -1e-9), f"{key}: E_fus_cum decreased"
        np.testing.assert_array_equal(tr.E_fus_cum, r.y[IDX_E_FUS_CUM, :])


def test_step6_burn_hold_balance_not_regressed():
    """(4) Trenta burn-hold energy balance still closes (Step-6 invariant)."""
    y0 = trenta_reference_state()
    sched = PulseSchedule(8.0, 8.0, 8.0, 0.0, 4.0e-5, 0.0)
    sol = run_single_pulse(y0, sched, n_points=200)
    ledger = compute_energy_ledger(sol, sched, y0=y0)
    assert ledger.relative_residual < 0.12, (
        f"Step-6 burn-hold residual regressed: {ledger.relative_residual:.1%}"
    )
    # Traces build off the same power_snapshot path → split stays exhaustive here too.
    tr = pulse_power_traces(sol, sched, y0=y0)
    assert np.max(np.abs(tr.P_fus_total - (tr.P_fus_charged + tr.P_fus_neutron))) < 1e-6
