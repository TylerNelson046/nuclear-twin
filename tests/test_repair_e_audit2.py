"""Phase E independent-audit blockers — rendered AppTest proofs.

Replaces shallow probe presence-checks with exact retention, reconciliation,
Compare KPIs, termination traces, and MSR axis assertions.
"""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("streamlit.testing.v1")
from streamlit.testing.v1 import AppTest

import config as cfg
from conftest import make_app_test
from physics.tokamak.machines import get_machine
from sim_runner import cycle_budget_for, dual_gain_for, nominal_single_pulse_params
from ui.helion_net_energy_bar import build_net_energy_bar_data
from ui.helion_sections import build_exhibit_bundle, compute_polaris_snapshot
from ui.msr_dashboard import _reactivity_figure, _run_msr_transient
from ui.reactor_selector import REACTOR_HELION, REACTOR_MSR, REACTOR_PWR, REACTOR_TOKAMAK
from ui.tokamak_dashboard import (
    _collapse_terminated_burn_traces,
    _compare_machine_runs,
    _run_transient,
    _shot_terminated,
    _transient_figure,
    _transient_kpi_cards,
)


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


# ── Helion: slider ownership + retention + exploration movement ──────────────


def test_e_helion_slider_max_is_97_5_not_98() -> None:
    from ui.helion_panel import _frac_to_pct_tenths

    assert _frac_to_pct_tenths(cfg.ETA_CIRCUIT_SLIDER_MAX) == pytest.approx(97.5)
    # Banker's-rounding trap that previously produced 98:
    assert int(round(0.975 * 100.0)) == 98


def test_e_helion_levers_retain_across_family_switch_and_move_exploration() -> None:
    """Set every contested lever non-default → rerun → leave → return → exact retention.

    Exploration Q_eng must move vs Faithful; Faithful stays pinned at η_circuit=0.
    """
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_HELION
    at.session_state["active_reactor"] = REACTOR_HELION
    # Non-default contested levers (percent storage for η_*).
    at.session_state["helion_lever_eta_recover"] = 95
    at.session_state["helion_lever_eta_circuit"] = 90.0
    at.session_state["helion_lever_ti_te"] = 8.0
    at.run()
    assert not at.exception, [str(e) for e in at.exception]

    # Slider widgets must show the seeded non-defaults (not restored to 0).
    circ = next(
        s for s in at.sidebar.slider
        if "η_circuit" in str(s.label) or "circuit" in str(s.label).lower()
    )
    assert float(circ.value) == pytest.approx(90.0)
    assert float(circ.max) == pytest.approx(97.5)

    recover = next(
        s for s in at.sidebar.slider
        if "η_recover" in str(s.label) or "recover" in str(s.label).lower()
    )
    assert int(recover.value) == 95

    ti = next(
        s for s in at.sidebar.slider
        if "T_i/T_e" in str(s.label) or "Ion vs" in str(s.label)
    )
    assert float(ti.value) == pytest.approx(8.0)

    # No f_rep / breeding widgets on the exhibit (mention-as-omitted copy is OK).
    assert not any(
        "f_rep" in str(s.label).lower() or "repetition" in str(s.label).lower()
        for s in at.sidebar.slider
    )
    assert not any("breeding" in str(s.label).lower() for s in at.sidebar.slider)
    assert not any(
        getattr(w, "key", None) == "helion_lever_breeding" for w in getattr(at.sidebar, "checkbox", [])
    )

    metrics = {str(m.label): m for m in at.metric}
    assert "Q eng (recovered ÷ input)" in metrics
    faithful_q = float(str(metrics["Q eng (recovered ÷ input)"].value))
    assert "IF · exploration Q eng" in metrics
    explor_q = float(str(metrics["IF · exploration Q eng"].value))
    assert explor_q > faithful_q + 0.1, (
        f"exploration must move vs Faithful: {explor_q} vs {faithful_q}"
    )

    # Move η_circuit further and rerun — must stick at 97.5, not snap to 0.
    circ.set_value(97.5)
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    circ2 = next(
        s for s in at.sidebar.slider
        if "η_circuit" in str(s.label) or "circuit" in str(s.label).lower()
    )
    assert float(circ2.value) == pytest.approx(97.5)
    metrics2 = {str(m.label): m for m in at.metric}
    faithful_q2 = float(str(metrics2["Q eng (recovered ÷ input)"].value))
    assert faithful_q2 == pytest.approx(faithful_q, abs=1e-9)

    # Family switch away/back via production app path.
    at.session_state["app_view"] = REACTOR_PWR
    at.session_state["active_reactor"] = REACTOR_PWR
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    assert "helion_persisted_levers" in at.session_state
    persisted = at.session_state["helion_persisted_levers"]
    assert isinstance(persisted, dict)
    assert float(persisted["ti_te"]) == pytest.approx(8.0)
    assert float(persisted["eta_circuit"]) == pytest.approx(0.975)
    assert float(persisted["eta_recover"]) == pytest.approx(0.95)

    # Simulate Streamlit discarding unmounted family widget keys.
    for k in (
        "helion_lever_eta_recover",
        "helion_lever_eta_circuit",
        "helion_lever_ti_te",
    ):
        if k in at.session_state:
            del at.session_state[k]

    at.session_state["app_view"] = REACTOR_HELION
    at.session_state["active_reactor"] = REACTOR_HELION
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    assert float(at.session_state["helion_lever_ti_te"]) == pytest.approx(8.0)
    assert float(at.session_state["helion_lever_eta_circuit"]) == pytest.approx(97.5)
    assert int(at.session_state["helion_lever_eta_recover"]) == 95
    circ3 = next(
        s for s in at.sidebar.slider
        if "η_circuit" in str(s.label) or "circuit" in str(s.label).lower()
    )
    assert float(circ3.value) == pytest.approx(97.5)


def test_e_helion_one_bundle_ledger_reconciles_with_fusion() -> None:
    """Faithful ledger: E_cap partition ≡ 100%; fusion aside with useful precision."""
    params = nominal_single_pulse_params()
    faithful = compute_polaris_snapshot(params)
    bundle = build_exhibit_bundle(
        params, eta_recover=0.95, ti_te=8.0, eta_circuit=0.90, faithful=faithful,
    )
    assert bundle.faithful.result is faithful.result
    assert bundle.params.n_points == faithful.params.n_points
    assert bundle.gap.q_eng_baseline == pytest.approx(bundle.faithful_q_eng, rel=1e-9)

    budget = cycle_budget_for(bundle.faithful.result)
    gain = dual_gain_for(bundle.faithful.result)
    data = build_net_energy_bar_data(
        budget, gain, always_show_fusion=True, show_all_terms=True,
    )
    # Fusion is NOT an E_cap partition slice.
    assert "Fusion Recovery" not in [s.label for s in data.sources]
    assert data.fusion_recovery_pct > 0.0
    assert data.fusion_recovery_pct < 0.01  # tiny but nonzero (~9e-5%)
    # Every E_cap term present (including zeros).
    src_labels = {s.label for s in data.sources}
    snk_labels = {s.label for s in data.sinks}
    assert "Compression Recovery" in src_labels
    assert "Vacuum / Coil Field Recovery" in src_labels
    assert "Vacuum / Coil Field (unrecovered)" in snk_labels
    assert "Plasma Cycle Losses" in snk_labels
    # Recovered bar matches Q_eng·100
    assert data.pct_recovered == pytest.approx(min(data.q_eng, 1.0) * 100.0, rel=1e-9)
    assert data.e_cap_partition_pct == pytest.approx(100.0, abs=1e-6)
    ids = {c.lever_id for c in bundle.contributions}
    assert ids == {"L1", "L3", "η_circuit"}


def test_e_helion_gap_table_names_eta_circuit_and_combined_at_95() -> None:
    """Rendered gap table includes η_circuit requirement + combined-bound @ .95."""

    def _script() -> None:
        import streamlit as st
        import ui.helion_panel as hp

        st.session_state["helion_lever_eta_recover"] = 95
        st.session_state["helion_lever_eta_circuit"] = 90.0
        st.session_state["helion_lever_ti_te"] = 8.0
        hp.render_helion_panel(include_sidebar=True)

    at = AppTest.from_function(_script)
    at.run(timeout=300)
    assert not at.exception, [str(e) for e in at.exception]
    body = _page_text(at)
    assert "requires η_circuit" in body or "η_circuit ≥" in body
    assert "η_circuit = 0.95" in body
    assert "Combined-bound" in body or "combined-bound" in body.lower()
    assert "97.5" in body or "0.975" in body
    # Contested strip is exactly three levers — no L4 breeding card / f_rep slider.
    assert not any(
        "f_rep" in str(s.label).lower() or "repetition" in str(s.label).lower()
        for s in at.sidebar.slider
    )
    assert "L4 —" not in body
    assert "η_recover ΔQ eng" in body or "η_recover" in body
    assert "η_circuit ΔQ eng" in body or "η_circuit" in body


# ── Tokamak: Compare KPIs + termination traces ───────────────────────────────


def test_e_tokamak_compare_kpis_and_house_from_actual() -> None:
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_TOKAMAK
    at.session_state["active_reactor"] = REACTOR_TOKAMAK
    at.session_state["tok_machine"] = cfg.TOK_MACHINE_COMPARE
    at.run()
    assert not at.exception
    body = _page_text(at)
    # House-load subtitle uses computed values (SPARC 27.5, ITER 125.0 at η_aux=0.4).
    assert "27.5" in body
    assert "125" in body
    runs, clamps = _compare_machine_runs({
        "P_aux_frac": 1.0, "f_G_frac": 1.0, "Z_eff_frac": 1.0,
        "Ip_frac": 1.0, "B0_frac": 1.0, "H98": 1.0,
    })
    assert clamps == {}  # 100% design is inside [1.0, 3.0]
    cards = {
        c.label: c
        for c in _transient_kpi_cards(
            runs[cfg.TOK_MACHINE_SPARC], eta_electric=cfg.TOK_DEFAULT_ETA_ELECTRIC,
        )
    }
    assert cards["Fusion gain"].value == pytest.approx(10.39, abs=0.2)
    assert cards["Fusion power"].value == pytest.approx(114.3, abs=2.0)


def test_e_tokamak_zeff_clamp_disclosed_when_out_of_domain() -> None:
    """% of design that would push Z_eff outside [1,3] is disclosed, not silent."""
    runs, clamps = _compare_machine_runs({
        "P_aux_frac": 1.0, "f_G_frac": 1.0, "Z_eff_frac": 2.5,  # SPARC 1.5*2.5=3.75 → 3.0
        "Ip_frac": 1.0, "B0_frac": 1.0, "H98": 1.0,
    })
    assert cfg.TOK_MACHINE_SPARC in clamps
    z_raw, z_eff = clamps[cfg.TOK_MACHINE_SPARC]
    assert z_raw == pytest.approx(3.75)
    assert z_eff == pytest.approx(3.0)
    assert runs[cfg.TOK_MACHINE_SPARC].op.Z_eff == pytest.approx(3.0)


def test_e_tokamak_termination_zeroes_t_and_pfus_traces() -> None:
    m = get_machine(cfg.TOK_MACHINE_ITER)
    run = _run_transient(
        cfg.TOK_MACHINE_ITER, 1.0, m.Zeff_ref, m.P_aux_ref, 1.0, m.Ip, m.B0,
    )
    assert _shot_terminated(run.op)
    fig = _transient_figure({cfg.TOK_MACHINE_ITER: run})
    _collapse_terminated_burn_traces(fig, {cfg.TOK_MACHINE_ITER: run})
    for tr in fig.data:
        name = str(getattr(tr, "name", ""))
        if "P_fus" in name or "T [keV]" in name:
            assert np.all(np.asarray(tr.y, dtype=float) == 0.0), name


# ── MSR: xenon secondary axis keeps Δβ readable ──────────────────────────────


def test_e_msr_reactivity_xenon_on_secondary_axis() -> None:
    run_u = _run_msr_transient(
        power_frac=1.0, flow_frac=1.0, control_pcm=0.0,
        fuel_cycle=cfg.MSR_FUEL_CYCLE_ENRICHED_U, eps_strip=0.0,
    )
    run_th = _run_msr_transient(
        power_frac=1.0, flow_frac=1.0, control_pcm=0.0,
        fuel_cycle=cfg.MSR_FUEL_CYCLE_THORIUM, eps_strip=0.0,
    )
    fig = _reactivity_figure(
        run_u.sol.t,
        {run_u.fuel_cycle: run_u, run_th.fuel_cycle: run_th},
        net_only=True,
    )
    js = fig.to_plotly_json()
    layout = js.get("layout", {})
    assert "yaxis2" in layout, "xenon must use a secondary axis"
    yrange = layout["yaxis"].get("range")
    assert yrange is not None
    # Net/Δβ band must stay near hundreds of pcm, not ±2500.
    assert yrange[0] > -800
    assert yrange[1] < 800
    blob = str(js)
    assert "Δβ_circ = +204" in blob or "+204" in blob
    assert "+96" in blob or "Δβ_circ = +96" in blob


def test_e_msr_demo_control_pcm_updates() -> None:
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_MSR
    at.session_state["active_reactor"] = REACTOR_MSR
    at.run()
    assert not at.exception
    at.button(key="msr_demo_self_reg").click().run()
    assert not at.exception
    assert at.session_state["msr_control_pcm"] == 100
    body = _page_text(at)
    assert "Self-regulation demo" in body or "self-regulation" in body.lower()
