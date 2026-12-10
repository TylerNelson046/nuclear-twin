"""FaithfulHelionSpec.md Step 8 — UI reconciliation audit gate tests."""

from __future__ import annotations

import inspect

import pytest

from physics.helion.params import SinglePulseParams
from sim_runner import run_mode_a
from ui import helion_panel as panel


_REQUIRED_DRIVERS = frozenset({"n₀", "B_w,peak", "v_merge", "f_merge", "t_hold"})

_FORBIDDEN_SLIDER_DRIVERS = frozenset({
    "T_post", "T_pre", "η_DEC", "offset_ms", "eta_direct",
})

_FORBIDDEN_KPIS = frozenset({
    "Merge efficiency", "Peak T", "Peak β", "Peak n", "Peak B (β=1)",
})

def test_slider_map_covers_all_section_2b_drivers() -> None:
    drivers = {row[1] for row in panel.SLIDER_DRIVER_MAP}
    assert drivers == _REQUIRED_DRIVERS
    assert len(panel.SLIDER_DRIVER_MAP) == 5


def test_no_forbidden_slider_drivers() -> None:
    drivers = {row[1] for row in panel.SLIDER_DRIVER_MAP}
    assert drivers.isdisjoint(_FORBIDDEN_SLIDER_DRIVERS)


def test_slider_session_keys_match_params_model() -> None:
    assert len(panel._SLIDER_KEYS) == 5
    fields = set(SinglePulseParams.model_fields) - {"n_points"}
    assert fields == {
        "fill_density",
        "magnet_strength",
        "pulse_speed",
        "pulse_offset",
        "compression_hold",
    }


def test_kpi_map_has_no_fudge_factor_kpis() -> None:
    kpi_names = {row[0] for row in panel.KPI_EQUATION_MAP}
    assert kpi_names.isdisjoint(_FORBIDDEN_KPIS)
    assert "T_i / T_e" in kpi_names
    assert "Q_eng" in kpi_names


def test_kpi_map_cites_h_equations() -> None:
    for name, eq in panel.KPI_EQUATION_MAP:
        assert eq, f"KPI {name!r} missing equation citation"
        assert "[H-" in eq or "§2a" in eq or "R7" in eq, f"KPI {name!r}: {eq}"


def test_ti_te_live_diagnostic_not_assumed_equal() -> None:
    result = run_mode_a()
    diag = panel.extract_burn_peak_diagnostics(result)
    assert diag.T_i_keV > 0.0
    assert diag.T_e_keV > 0.0
    assert diag.Ti_over_Te != pytest.approx(1.0, rel=0.05)
    assert diag.Ti_over_Te > 1.0


def test_kpi_tiers_cover_all_audit_keys() -> None:
    tier_keys = {key for _, keys in panel.KPI_TIERS for key in keys}
    map_keys = {row[0] for row in panel.KPI_EQUATION_MAP}
    display_keys = set(panel.HELION_KPI_DISPLAY_BY_KEY)
    assert tier_keys == map_keys == display_keys
    assert len(tier_keys) == 22


def test_kpi_ui_sections_cover_detail_metrics() -> None:
    section_keys = {key for _, _, keys in panel.KPI_UI_SECTIONS for key in keys}
    assert section_keys.isdisjoint(set(panel._HEADLINE_KPI_KEYS))
    assert "P_fus" in section_keys
    assert "He3 production rate" in section_keys
    assert len(section_keys) == 17


def test_audit_mapping_tables_export() -> None:
    tables = panel.audit_mapping_tables()
    assert len(tables["sliders"]) == 5
    assert len(tables["kpis"]) == len(panel.KPI_EQUATION_MAP)
    assert len(tables["slider_session_keys"]) == 5
