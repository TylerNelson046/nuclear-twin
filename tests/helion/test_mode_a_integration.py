"""Phase 10 integration test: Mode A single-pulse end to end via sim_runner."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

import config as cfg
from physics.helion.single_pulse import PulsePhaseId
from physics.helion.params import SinglePulseParams
from sim_runner import (
    HelionRunMode,
    SinglePulseParams,
    build_phase_narration,
    build_pulse_schedule,
    load_run_hdf5,
    nominal_single_pulse_params,
    run_mode_a,
    run_simulation,
    save_run_hdf5,
)


def test_pydantic_accepts_nominal_params() -> None:
    p = nominal_single_pulse_params()
    assert p.fill_density == cfg.HELION_FILL_DENSITY_NOMINAL
    assert p.magnet_strength == cfg.HELION_B_W_PEAK_NOMINAL


def test_pydantic_rejects_out_of_range_fill_density() -> None:
    with pytest.raises(ValidationError):
        SinglePulseParams(fill_density=cfg.HELION_FILL_DENSITY_MIN - 0.1)


def test_pydantic_rejects_out_of_range_magnet_strength() -> None:
    # Hard floor widened to the Experimental ceiling; the Polaris envelope is now
    # enforced per-profile (see test_mode_profiles), not by Pydantic.
    with pytest.raises(ValidationError):
        SinglePulseParams(magnet_strength=cfg.HELION_EXP_B_W_PEAK_HI + 1.0)


def test_pydantic_rejects_non_finite_pulse_speed() -> None:
    with pytest.raises(ValidationError):
        SinglePulseParams(pulse_speed=float("nan"))


def test_schedule_maps_sliders_to_B_w_driver() -> None:
    p = nominal_single_pulse_params()
    sched = build_pulse_schedule(p)
    assert sched.B_w_0 == cfg.HELION_B_W_0
    assert sched.B_w_peak == p.magnet_strength
    assert sched.t_hold == p.compression_hold
    assert sched.phase_at(0.0) == PulsePhaseId.COMPRESSION
    assert sched.B_w(sched.t_burn_start) == pytest.approx(p.magnet_strength)


def test_mode_a_nominal_run_completes() -> None:
    result = run_mode_a(nominal_single_pulse_params())
    assert result.success
    assert result.y.shape == (11, result.params.n_points)
    assert result.t.shape == (result.params.n_points,)
    assert result.energy_ledger is not None
    assert np.all(np.isfinite(result.y))


def test_phase_narration_emits_physical_and_collapsed_phases() -> None:
    result = run_mode_a(nominal_single_pulse_params())
    ids = {e.phase_id for e in result.phase_events}
    assert "compression" in ids
    assert "burn" in ids
    assert "expansion" in ids
    assert "formation" in ids
    assert "merge" in ids
    assert "recovery" in ids
    physical = [e for e in result.phase_events if not e.collapsed]
    assert len(physical) >= 3
    assert all(e.active_equations for e in physical)


def test_hdf5_round_trip(tmp_path: Path) -> None:
    original = run_mode_a(nominal_single_pulse_params())
    path = save_run_hdf5(original, tmp_path / "mode_a_nominal.h5")
    loaded = load_run_hdf5(path)

    assert loaded.mode == HelionRunMode.SINGLE_PULSE
    assert loaded.params.model_dump() == original.params.model_dump()
    assert np.allclose(loaded.t, original.t)
    assert np.allclose(loaded.y, original.y)
    assert np.allclose(loaded.y0, original.y0)
    assert len(loaded.phase_events) == len(original.phase_events)
    assert loaded.energy_ledger is not None
    assert loaded.energy_ledger.E_fus == pytest.approx(original.energy_ledger.E_fus)


def test_run_simulation_dispatches_mode_a() -> None:
    result = run_simulation(HelionRunMode.SINGLE_PULSE, nominal_single_pulse_params())
    assert result.success


def test_physics_layer_has_no_ui_or_orchestrator_imports() -> None:
    """FaithfulHelionSpec architecture gate: physics must stay pure."""
    root = Path(__file__).resolve().parents[1] / "physics" / "helion"
    forbidden = ("streamlit", "sim_runner", "ui.", "helion.app", "helion.modes")
    violations: list[str] = []
    for py in root.rglob("*.py"):
        text = py.read_text(encoding="utf-8")
        for token in forbidden:
            if token in text:
                violations.append(f"{py.name}: {token}")
    assert not violations, f"physics/helion import violations: {violations}"


def test_orchestrator_does_not_import_scipy_integrate() -> None:
    """Orchestrator delegates ODE integration to physics.run_single_pulse."""
    src = Path(__file__).resolve().parents[2] / "sim_runner.py"
    text = src.read_text(encoding="utf-8")
    assert "solve_ivp" not in text
    assert "single_pulse_derivative" not in text


def test_build_phase_narration_matches_schedule() -> None:
    sched = build_pulse_schedule(nominal_single_pulse_params())
    events = build_phase_narration(sched)
    burn = next(e for e in events if e.phase_id == "burn" and not e.collapsed)
    assert burn.t_start_s == pytest.approx(sched.t_burn_start)
    assert burn.t_end_s == pytest.approx(sched.t_expand_start)
