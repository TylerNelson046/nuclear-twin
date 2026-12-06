"""Helion Mode A §2c KPI characterization baseline gate.

Detects unintended KPI drift against the committed JSON fixture. Intentional
physics changes require regenerating the baseline:

  python scripts/helion_characterization_snapshot.py --write
"""

from __future__ import annotations

import math

import pytest

from helion_characterization import (
    CURRENT_INPUT_PARAMS,
    KPI_FIELD_ORDER,
    assert_matches_baseline,
    build_characterization_snapshot,
    diagnostics_to_kpi_dict,
    load_characterization_snapshot,
)
from helion_modes import EXPERIMENTAL
from sim_runner import run_mode_a, run_preset
from ui.helion_panel import extract_burn_peak_diagnostics


def test_characterization_snapshot_matches_baseline() -> None:
    """All §2c KPIs match the committed pre-change baseline (strict float match)."""
    assert_matches_baseline()


def test_baseline_fixture_covers_all_kpi_fields() -> None:
    baseline = load_characterization_snapshot()
    for scenario_key in ("nominal_design", "current_inputs"):
        kpis = baseline["scenarios"][scenario_key]["kpis"]
        assert set(kpis) == set(KPI_FIELD_ORDER)


def test_current_input_params_match_documented_sliders() -> None:
    p = CURRENT_INPUT_PARAMS
    assert p.fill_density == pytest.approx(0.70)
    assert p.magnet_strength == pytest.approx(8.0)
    assert p.pulse_speed == pytest.approx(1.2e6)
    assert p.pulse_offset == pytest.approx(0.90)
    assert p.compression_hold == pytest.approx(40e-6)


@pytest.mark.parametrize("runner", ["nominal_design", "current_inputs"])
def test_live_runs_integrate_successfully(runner: str) -> None:
    if runner == "nominal_design":
        result = run_preset("nominal")
    else:
        # current_inputs is Experimental-class (v_merge 1.2e6 > Polaris envelope).
        result = run_mode_a(CURRENT_INPUT_PARAMS, profile=EXPERIMENTAL)
    assert result.success, result.message
    diag = extract_burn_peak_diagnostics(result)
    kpis = diagnostics_to_kpi_dict(diag)
    assert set(kpis) == set(KPI_FIELD_ORDER)
    for key, val in kpis.items():
        assert math.isfinite(val), f"{key} is not finite: {val!r}"


def test_snapshot_builder_has_both_scenarios() -> None:
    snap = build_characterization_snapshot()
    assert set(snap["scenarios"]) == {"nominal_design", "current_inputs"}
