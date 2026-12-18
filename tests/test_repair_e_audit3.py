"""Phase E audit round-3 blockers — rendered AppTest / figure proofs."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("streamlit.testing.v1")
from streamlit.testing.v1 import AppTest

import config as cfg
from conftest import make_app_test
from physics.tokamak.machines import get_machine
from sim_runner import cycle_budget_for, dual_gain_for, nominal_single_pulse_params
from ui.helion_lever_cards import ETA_RECOVER_CEILING, ETA_RECOVER_DEFAULT, TI_TE_RATIO_CEILING
from solvers.helion_modes import EXPERIMENTAL, POLARIS, effective_constants
from ui.helion_net_energy_bar import _fmt_ledger_pct, build_net_energy_bar_data
from ui.helion_recovery_sweep import q_eng_at_recovery
from ui.helion_sections import build_exhibit_bundle, compute_polaris_snapshot
from ui.msr_dashboard import _reactivity_figure, _run_msr_transient
from ui.reactor_selector import REACTOR_MSR, REACTOR_TOKAMAK
from ui.tokamak_dashboard import (
    _compare_machine_runs,
    _power_balance_figure,
    _run_transient,
    _shot_terminated,
)
from sim_runner import run_mode_a


def _page_text(at) -> str:
    parts = []
    for getter in (
        "markdown", "caption", "info", "warning", "error", "success",
        "header", "subheader", "metric",
    ):
        for el in getattr(at, getter, []):
            for attr in ("value", "body", "label"):
                v = getattr(el, attr, None)
                if v:
                    parts.append(str(v))
    return "\n".join(parts)


# ── Helion ledger / labels / gap ──────────────────────────────────────────────


def test_e_helion_ledger_precision_and_exact_partition() -> None:
    params = nominal_single_pulse_params()
    faithful = compute_polaris_snapshot(params)
    budget = cycle_budget_for(faithful.result)
    data = build_net_energy_bar_data(
        budget, dual_gain_for(faithful.result), show_all_terms=True,
    )
    assert data.e_cap_partition_pct == pytest.approx(100.0, abs=1e-9)
    # Fusion tiny but rendered with scientific precision — not "0.0%".
    assert data.fusion_recovery_pct == pytest.approx(9.437e-05, rel=0.05)
    rendered = _fmt_ledger_pct(data.fusion_recovery_pct)
    assert "e-" in rendered.lower() or "e+" in rendered.lower()
    assert rendered != "0.0%"
    assert "0%" != rendered or data.fusion_recovery_pct == 0.0
    # Zero vacuum/coil recovery present at Faithful η_circuit=0.
    vac = next(s for s in data.sources if "Vacuum" in s.label)
    assert vac.pct == pytest.approx(0.0)
    plasma = next(s for s in data.sinks if "Plasma" in s.label)
    assert plasma.pct == pytest.approx(0.0, abs=1e-6)


def test_e_helion_rendered_labels_not_demonstrated_and_gap_honest() -> None:
    def _script() -> None:
        import streamlit as st
        import ui.helion_panel as hp

        st.session_state["helion_lever_eta_recover"] = 95
        st.session_state["helion_lever_eta_circuit"] = 90.0
        hp.render_helion_panel(include_sidebar=True)

    at = AppTest.from_function(_script)
    at.run(timeout=300)
    assert not at.exception, [str(e) for e in at.exception]
    body = _page_text(at)
    low = body.lower()

    assert "counterfactual" in low
    assert "faithful" in low
    assert "not demonstrated" in low or "hypothetical" in low
    assert "demonstrated floor" not in low
    assert "demonstrated / claimed ceiling" not in low

    # Faithful Q_eng still on the record; combined ceiling reported exactly.
    assert "0.03208" in body
    ceilings = at.session_state["helion_lab_gap_ceilings"]
    assert float(ceilings.q_combined) == pytest.approx(0.9331149315944139, abs=5e-4)
    assert f"{float(ceilings.q_combined):.6f}" in body
    assert "combined ceiling" in low
    assert "does not close" in low
    assert "insufficient" in low
    assert "E_cap partition" in body
    # T_i/T_e is never a slider label.
    assert not any("T_i/T_e" in str(s.label) for s in at.slider)
    assert not any("T_i/T_e" in str(s.label) for s in at.sidebar.slider)


def test_e_helion_gap_ti_te_and_combined_from_code() -> None:
    """Legacy ti_te override path still works; G.5 combined uses five dials."""
    from ui.helion_pulse_lab import compute_gap_ceilings

    params = nominal_single_pulse_params()
    faithful = compute_polaris_snapshot(params)
    baseline = effective_constants(POLARIS)
    # Spec-gate entry point retained (UI must not use it).
    traj = run_mode_a(
        faithful.params,
        profile=EXPERIMENTAL,
        constant_overrides=baseline,
        lever_overrides={"ti_te_ratio": TI_TE_RATIO_CEILING},
    )
    q_ti = q_eng_at_recovery(
        traj, eta_recover=ETA_RECOVER_DEFAULT, baseline=baseline, eta_circuit=0.0,
    )
    assert q_ti == pytest.approx(0.032084, abs=5e-6)

    ceilings = compute_gap_ceilings(faithful.result, params)
    assert ceilings.q_combined == pytest.approx(0.9331149315944139, abs=5e-4)
    assert ceilings.q_eta_circuit_alone == pytest.approx(0.923698762707082, abs=5e-4)
    assert ceilings.q_e_cap_alone == pytest.approx(0.16040920102256137, abs=5e-4)

    bundle = build_exhibit_bundle(
        params, eta_recover=0.95, ti_te=10.0, eta_circuit=0.95, faithful=faithful,
    )
    by = {c.lever_id: c.delta_q_eng for c in bundle.contributions}
    assert abs(by["L3"]) < 1e-4
    assert by["η_circuit"] > 0.5


# ── Tokamak terminated power balance ─────────────────────────────────────────


def test_e_tokamak_terminated_power_balance_omits_operating_t() -> None:
    m = get_machine(cfg.TOK_MACHINE_ITER)
    run = _run_transient(
        cfg.TOK_MACHINE_ITER, 1.15, m.Zeff_ref, m.P_aux_ref, 1.0, m.Ip, m.B0,
    )
    assert _shot_terminated(run.op)
    fig = _power_balance_figure(run)
    blob = str(fig.to_plotly_json())
    assert "operating T" not in blob
    assert "TERMINATED" in blob
    # Must not advertise the raw solver T as an operating marker.
    assert f"{run.op.T_keV:.3f}" not in blob or "omit" in blob.lower()
    # Curve names relabeled as mathematical maps.
    names = [str(getattr(tr, "name", "")) for tr in fig.data]
    assert any("TERMINATED" in n or "mathematical" in n.lower() for n in names)


def test_e_tokamak_compare_nondefault_zeff_clamp_rendered() -> None:
    """Non-default Compare Z_eff % that clamps is disclosed on the page."""
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_TOKAMAK
    at.session_state["active_reactor"] = REACTOR_TOKAMAK
    at.session_state["tok_machine"] = cfg.TOK_MACHINE_COMPARE
    at.session_state["tok_zeff_frac"] = 250  # 250% of design → SPARC 3.75 → clamp 3.0
    at.run()
    assert not at.exception
    body = _page_text(at)
    assert "clamped" in body.lower()
    assert "3.75" in body or "3.750" in body
    runs, clamps = _compare_machine_runs({
        "P_aux_frac": 1.0, "f_G_frac": 1.0, "Z_eff_frac": 2.5,
        "Ip_frac": 1.0, "B0_frac": 1.0, "H98": 1.0,
    })
    assert cfg.TOK_MACHINE_SPARC in clamps


# ── MSR single-cycle plug / xenon axis ───────────────────────────────────────


def test_e_msr_single_cycle_plug_on_secondary_axis() -> None:
    run = _run_msr_transient(
        power_frac=1.0, flow_frac=1.0, control_pcm=0.0,
        fuel_cycle=cfg.MSR_FUEL_CYCLE_ENRICHED_U, eps_strip=0.0,
    )
    fig = _reactivity_figure(run.sol.t, {run.fuel_cycle: run}, net_only=False)
    js = fig.to_plotly_json()
    layout = js["layout"]
    assert "yaxis2" in layout
    y1 = layout["yaxis"]["range"]
    y2 = layout["yaxis2"]["range"]
    # Primary stays near net/Δβ hundreds — not ±2726.
    assert y1[0] > -500
    assert y1[1] < 500
    assert "+204" in str(js) or "Δβ_circ = +204" in str(js)
    # Secondary holds plug (~2726) and xenon (~-2500); min span so no sub-pcm magnification.
    assert y2[1] - y2[0] >= 100.0
    # Plug trace uses y2.
    plug = next(tr for tr in fig.data if "plug" in str(tr.name).lower())
    assert getattr(plug, "yaxis", None) in ("y2", "yaxis2") or (
        js["data"][[i for i, tr in enumerate(fig.data) if "plug" in str(tr.name).lower()][0]]
        .get("yaxis") == "y2"
    )


def test_e_msr_single_cycle_apptest_offgas_off() -> None:
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_MSR
    at.session_state["active_reactor"] = REACTOR_MSR
    at.session_state["msr_offgas"] = False
    at.session_state["msr_fuel_cycle"] = cfg.MSR_FUEL_CYCLE_ENRICHED_U
    at.run()
    assert not at.exception
    body = _page_text(at)
    assert "off-gas" in body.lower() or "xenon" in body.lower()
