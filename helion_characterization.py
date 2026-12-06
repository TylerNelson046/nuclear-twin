"""Helion Mode A §2c KPI characterization snapshots (FaithfulHelionSpec.md).

Baseline regression harness only — no physics. Runs the existing single-pulse
orchestrator and reuses ``ui.helion_panel.extract_burn_peak_diagnostics`` so KPI
definitions match the Step 8 audit table exactly.
"""

from __future__ import annotations

import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from helion_params import SinglePulseParams
from helion_modes import EXPERIMENTAL
from helion_presets import get_preset
from sim_runner import SinglePulseRunResult, run_mode_a, run_preset
from ui.helion_panel import BurnPeakDiagnostics, extract_burn_peak_diagnostics

# Explicit §2b slider bundle documented as the pre-change operating point.
CURRENT_INPUT_PARAMS = SinglePulseParams(
    fill_density=0.70,
    magnet_strength=8.0,
    pulse_speed=1.2e6,
    pulse_offset=0.90,
    compression_hold=40e-6,
)

DEFAULT_BASELINE_PATH = (
    Path(__file__).resolve().parent / "tests" / "helion" / "fixtures" / "helion_kpi_baseline.json"
)

KPI_FIELD_ORDER: tuple[str, ...] = (
    "T_i_keV",
    "T_e_keV",
    "T_i_over_T_e",
    "n_e_m3",
    "beta_avg",
    "x_s",
    "rho_i_m",
    "tau_E_s",
    "P_fus_Wm3",
    "P_brem_Wm3",
    "P_trans_Wm3",
    "P_ei_Wm3",
    "lawson",
    "Q_sci",
    "Q_eng",
    "neutron_rate_s",
    "tritium_per_pulse",
    "s_star",
    "elongation",
    "E_fus_J",
)


def diagnostics_to_kpi_dict(diag: BurnPeakDiagnostics) -> dict[str, float]:
    """Map BurnPeakDiagnostics to stable JSON keys (§2c KPI list)."""
    return {
        "T_i_keV": float(diag.T_i_keV),
        "T_e_keV": float(diag.T_e_keV),
        "T_i_over_T_e": float(diag.Ti_over_Te),
        "n_e_m3": float(diag.n_e_m3),
        "beta_avg": float(diag.beta),
        "x_s": float(diag.x_s),
        "rho_i_m": float(diag.rho_i_m),
        "tau_E_s": float(diag.tau_E_s),
        "P_fus_Wm3": float(diag.P_fus_Wm3),
        "P_brem_Wm3": float(diag.P_brem_Wm3),
        "P_trans_Wm3": float(diag.P_trans_Wm3),
        "P_ei_Wm3": float(diag.P_ei_Wm3),
        "lawson": float(diag.lawson),
        "Q_sci": float(diag.Q_sci),
        "Q_eng": float(diag.Q_eng),
        "neutron_rate_s": float(diag.neutron_rate_s),
        "tritium_per_pulse": float(diag.N_tritium_pulse),
        "s_star": float(diag.s_star),
        "elongation": float(diag.elongation),
        "E_fus_J": float(diag.E_fus_J),
    }


def params_to_dict(params: SinglePulseParams) -> dict[str, float | int]:
    """Serialize §2b driver inputs for the snapshot header."""
    return {
        "fill_density": params.fill_density,
        "magnet_strength": params.magnet_strength,
        "pulse_speed": params.pulse_speed,
        "pulse_offset": params.pulse_offset,
        "compression_hold_s": params.compression_hold,
        "compression_hold_us": params.compression_hold * 1e6,
        "n_points": params.n_points,
    }


def scenario_from_result(
    *,
    key: str,
    label: str,
    source: str,
    result: SinglePulseRunResult,
) -> dict[str, Any]:
    """One scenario block: drivers, integration meta, §2c KPIs at burn peak."""
    diag = extract_burn_peak_diagnostics(result)
    return {
        "key": key,
        "label": label,
        "source": source,
        "params": params_to_dict(result.params),
        "integration": {
            "success": result.success,
            "message": result.message,
            "preset_key": result.preset_key,
            "burn_peak_t_s": float(diag.t_s),
        },
        "kpis": diagnostics_to_kpi_dict(diag),
    }


def build_characterization_snapshot() -> dict[str, Any]:
    """Run Nominal design preset and explicit current-input set; collect §2c KPIs."""
    nominal_result = run_preset("nominal")
    # v_merge = 1.2e6 m/s is beyond the Polaris envelope → an Experimental-class
    # operating point. Physics is identical to Polaris (gate-guaranteed); the
    # Experimental profile only relaxes the envelope guard from raise to warn.
    current_result = run_mode_a(CURRENT_INPUT_PARAMS, profile=EXPERIMENTAL)

    return {
        "metadata": {
            "purpose": (
                "Pre-change Helion Mode A characterization baseline. Diff KPI blocks "
                "after physics or orchestrator edits to detect unintended drift."
            ),
            "spec_section": "FaithfulHelionSpec.md §2c",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "python_version": sys.version,
            "platform": platform.platform(),
            "kpi_fields": list(KPI_FIELD_ORDER),
            "notes": (
                "nominal_design uses helion_presets nominal (n_points=300). "
                "current_inputs uses explicit §2b sliders with UI-default n_points=500. "
                "Slider values are identical at baseline; integration grids differ."
            ),
            "regen_rationale": (
                "Regenerated 2026-06-25 after Step-10 calibration. The prior baseline "
                "had nominal burn-peak T_i = 40.2 keV — an over-heated artifact of the "
                "old nominal operating point (v_merge ≈ 1.2e6 m/s, preserved as the "
                "current_inputs scenario). Nominal v_merge was retuned 1.2e6 → 6.35e5 "
                "m/s to the §8 Polaris anchor; since merge KE T_i,0 ∝ v_merge², the "
                "3.57× energy ratio accounts for the bulk of the 40 → 13.4 keV move. "
                "The prior baseline's nominal τ_E (2.75e-5 s) was 31% off the Trenta "
                "anchor (4e-5 s); the recalibrated model reproduces Trenta to ≤1.5% "
                "(see test_trenta_anchor). transport.py/calibration.py (C_τ / [H-4] "
                "re-anchoring) supplied a smaller secondary correction (~+20% T_i at "
                "fixed v_merge). The new fixture captures correct, §8-anchored physics; "
                "the old fixture was the error. Diagnosis verdict (a)."
            ),
        },
        "scenarios": {
            "nominal_design": scenario_from_result(
                key="nominal_design",
                label=get_preset("nominal").name,
                source="preset:nominal",
                result=nominal_result,
            ),
            "current_inputs": scenario_from_result(
                key="current_inputs",
                label="Current input set",
                source="explicit:current_inputs",
                result=current_result,
            ),
        },
    }


def write_characterization_snapshot(path: str | Path | None = None) -> Path:
    """Run both scenarios and write JSON snapshot."""
    out = Path(path) if path is not None else DEFAULT_BASELINE_PATH
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = build_characterization_snapshot()
    out.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    return out


def load_characterization_snapshot(path: str | Path | None = None) -> dict[str, Any]:
    """Load a committed baseline JSON file."""
    p = Path(path) if path is not None else DEFAULT_BASELINE_PATH
    return json.loads(p.read_text(encoding="utf-8"))


def compare_kpi_dicts(
    expected: dict[str, float],
    actual: dict[str, float],
    *,
    rtol: float = 1e-9,
    atol: float = 0.0,
    scenario: str = "",
) -> list[str]:
    """Return human-readable diffs for KPI keys (empty list == match)."""
    diffs: list[str] = []
    prefix = f"{scenario}: " if scenario else ""
    for key in KPI_FIELD_ORDER:
        exp = expected[key]
        act = actual[key]
        if not np.isfinite(exp) and not np.isfinite(act):
            continue
        if not np.isfinite(exp) or not np.isfinite(act):
            diffs.append(f"{prefix}{key}: expected {exp!r}, got {act!r}")
            continue
        if not np.isclose(exp, act, rtol=rtol, atol=atol):
            diffs.append(
                f"{prefix}{key}: expected {exp:.12g}, got {act:.12g} "
                f"(Δ={act - exp:+.6g}, rel={(act - exp) / exp if exp != 0 else float('nan'):+.3e})"
            )
    return diffs


def assert_matches_baseline(
    baseline_path: str | Path | None = None,
    *,
    rtol: float = 1e-9,
    atol: float = 0.0,
) -> None:
    """Raise AssertionError if live runs diverge from the committed baseline."""
    baseline = load_characterization_snapshot(baseline_path)
    live = build_characterization_snapshot()
    all_diffs: list[str] = []
    for key in ("nominal_design", "current_inputs"):
        exp_kpis = baseline["scenarios"][key]["kpis"]
        act_kpis = live["scenarios"][key]["kpis"]
        all_diffs.extend(
            compare_kpi_dicts(exp_kpis, act_kpis, rtol=rtol, atol=atol, scenario=key)
        )
    if all_diffs:
        joined = "\n".join(f"  - {d}" for d in all_diffs)
        raise AssertionError(
            "Helion characterization snapshot drift detected.\n"
            f"{joined}\n"
            "If changes are intentional, regenerate with:\n"
            "  python scripts/helion_characterization_snapshot.py --write"
        )
