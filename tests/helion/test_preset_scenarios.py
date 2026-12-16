"""Phase 11 gate tests: five Helion scenario presets."""

from __future__ import annotations

import numpy as np
import pytest

from physics.helion.presets import HELION_SCENARIO_PRESETS, PRESET_KEYS, get_preset
from physics.helion.gain import compute_cycle_energy_budget
from physics.helion.single_pulse import unpack
from physics.helion.stability import evaluate_stability_proxies
from physics.helion.state import IDX_E_FUS_CUM, IDX_T_I
from physics.helion.transport import confinement_time
from tests.support import run_preset

# Full-pulse residual is order-unity (~1.0) under current [H-15] accounting.
# Phase E: do NOT claim closure with a vacuous 105% tolerance.
_FULL_PULSE_RESIDUAL_BAND = (0.5, 1.15)


def _peak_T_i(result) -> float:
    return float(np.max(result.y[IDX_T_I]))


def _E_fus(result) -> float:
    assert result.energy_ledger is not None
    return float(result.energy_ledger.E_fus)


@pytest.mark.parametrize("key", PRESET_KEYS)
def test_preset_completes(key: str) -> None:
    result = run_preset(key)
    assert result.success, f"{key}: {result.message}"
    assert result.preset_key == key
    assert np.all(np.isfinite(result.y))
    assert result.energy_ledger is not None
    residual = float(result.energy_ledger.relative_residual)
    lo, hi = _FULL_PULSE_RESIDUAL_BAND
    assert lo <= residual <= hi, (
        f"{key}: expected order-unity residual in [{lo}, {hi}] "
        f"(does not close), got {residual:.1%}"
    )


@pytest.mark.parametrize("key", PRESET_KEYS)
def test_preset_has_five_slider_values(key: str) -> None:
    preset = get_preset(key)
    p = preset.params
    assert 0.0 < p.fill_density
    assert 0.0 < p.magnet_strength
    assert 0.0 < p.pulse_speed
    assert 0.0 < p.pulse_offset <= 1.0
    assert 0.0 < p.compression_hold


def test_all_five_presets_registered() -> None:
    assert set(PRESET_KEYS) == {
        "nominal", "underdriven", "magnet_quench", "conservative", "aggressive",
    }
    assert len(HELION_SCENARIO_PRESETS) == 5


def test_presets_produce_distinguishable_fusion_yield() -> None:
    results = {key: run_preset(key) for key in PRESET_KEYS}
    e_fus = {key: _E_fus(r) for key, r in results.items()}

    assert e_fus["aggressive"] > e_fus["underdriven"], (
        f"aggressive E_fus {e_fus['aggressive']:.3e} should exceed "
        f"underdriven {e_fus['underdriven']:.3e}"
    )
    assert e_fus["nominal"] > e_fus["underdriven"]
    assert e_fus["magnet_quench"] < e_fus["nominal"], (
        f"quench E_fus {e_fus['magnet_quench']:.3e} should be below "
        f"nominal {e_fus['nominal']:.3e}"
    )
    assert len({round(v, 12) for v in e_fus.values()}) == 5, (
        f"all five presets should yield distinct E_fus: {e_fus}"
    )


def test_presets_produce_distinguishable_peak_temperature() -> None:
    results = {key: run_preset(key) for key in PRESET_KEYS}
    t_peak = {key: _peak_T_i(r) for key, r in results.items()}

    assert t_peak["aggressive"] > t_peak["conservative"]
    assert t_peak["nominal"] > t_peak["underdriven"]
    assert len({round(v, 6) for v in t_peak.values()}) == 5, (
        f"all five presets should yield distinct T_i,peak: {t_peak}"
    )


def test_magnet_quench_uses_quench_driver() -> None:
    result = run_preset("magnet_quench")
    assert result.schedule.has_quench
    assert result.schedule.t_quench is not None
    assert result.schedule.t_quench < result.schedule.t_compress


def test_underdriven_low_gain_vs_aggressive() -> None:
    r_under = run_preset("underdriven")
    r_aggr = run_preset("aggressive")
    budget_under = compute_cycle_energy_budget(
        type("S", (), {"t": r_under.t, "y": r_under.y})(),
        r_under.schedule,
        y0=r_under.y0,
    )
    budget_aggr = compute_cycle_energy_budget(
        type("S", (), {"t": r_aggr.t, "y": r_aggr.y})(),
        r_aggr.schedule,
        y0=r_aggr.y0,
    )
    assert budget_aggr.Q_sci > budget_under.Q_sci
    assert budget_aggr.stages.E_fus_total > budget_under.stages.E_fus_total


def test_preset_trajectories_are_physical() -> None:
    """Flag nonphysical state (negative densities / temperatures)."""
    for key in PRESET_KEYS:
        result = run_preset(key)
        st_final = unpack(result.y[:, -1])
        assert st_final["n_D"] >= 0.0
        assert st_final["n_He3"] >= 0.0
        assert st_final["T_i"] > 0.0
        assert st_final["T_e"] > 0.0
        assert float(result.y[IDX_E_FUS_CUM, -1]) >= 0.0


def test_stability_proxy_warnings_are_surfaced_not_silent() -> None:
    """When a preset leaves the empirical band, warnings cite [H-16] explicitly."""
    for key in PRESET_KEYS:
        result = run_preset(key)
        st = unpack(result.y[:, np.argmax(result.y[IDX_T_I])])
        n_i = st["n_D"] + st["n_He3"] + st["n_T"]
        B_w = result.schedule.B_w(float(result.t[np.argmax(result.y[IDX_T_I])]))
        tau = confinement_time(st["r_s"], st["T_i"], B_w)
        diag = evaluate_stability_proxies(
            st["r_s"], st["l_s"], st["T_i"], B_w, n_i=n_i, tau_E=tau,
        )
        assert diag.proxy_disclaimer
        for msg in diag.warnings:
            assert "[H-16]" in msg, f"{key}: warning must cite [H-16]"
