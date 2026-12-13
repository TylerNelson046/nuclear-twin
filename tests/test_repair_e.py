"""Phase E — Tokamak + MSR family coherence (RRepair.md E1–E3).

Failing-first tests against production AppTest paths and the same compare /
termination / restore helpers the UI calls. Helion (E4) is out of scope here.
"""

from __future__ import annotations

import re
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("streamlit.testing.v1")

import config as cfg
from conftest import make_app_test
from physics.tokamak.machines import get_machine
from ui.kpi_card import StatusLevel, _build_card_html
from ui.msr_dashboard import (
    _circulating_fuel_cards,
    _reactivity_figure,
    _run_msr_transient,
)
from ui.reactor_selector import REACTOR_MSR, REACTOR_TOKAMAK
from ui.tokamak_dashboard import (
    _collapse_performance,
    _popcon_figure,
    _run_transient,
    _shot_terminated,
    _transient_figure,
    _transient_kpi_cards,
)


def _page_text(at) -> str:
    parts = [
        *(getattr(m, "value", "") or "" for m in at.markdown),
        *(getattr(w, "value", "") or "" for w in at.warning),
        *(getattr(i, "value", "") or "" for i in at.info),
        *(getattr(e, "value", "") or "" for e in at.error),
        *(getattr(s, "value", "") or "" for s in at.success),
        *(getattr(c, "value", "") or "" for c in at.caption),
    ]
    return " ".join(parts)


def _open_tokamak(**session):
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_TOKAMAK
    at.session_state["active_reactor"] = REACTOR_TOKAMAK
    for k, v in session.items():
        at.session_state[k] = v
    at.run()
    assert not at.exception
    return at


def _open_msr(**session):
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_MSR
    at.session_state["active_reactor"] = REACTOR_MSR
    for k, v in session.items():
        at.session_state[k] = v
    at.run()
    assert not at.exception
    return at


def _compare_runs_from_ui_inputs(inputs: dict):
    """Mirror render_tokamak_transient Compare path — production compare physics."""
    from ui import tokamak_dashboard as td

    if hasattr(td, "_compare_machine_runs"):
        out = td._compare_machine_runs(inputs)
        return out[0] if isinstance(out, tuple) else out

    # Legacy buggy path: shared absolute ITER f_G / Z_eff + aux frac from ITER MW.
    ip_frac = float(inputs.get("Ip_frac", 1.0))
    b0_frac = float(inputs.get("B0_frac", 1.0))
    iter_aux_ref = float(get_machine(cfg.TOK_MACHINE_ITER).P_aux_ref)
    aux_frac = (
        float(inputs["P_aux_MW"]) / iter_aux_ref if iter_aux_ref > 0.0 else 1.0
    )
    return {
        k: _run_transient(
            k,
            inputs["f_G"],
            inputs["Z_eff"],
            get_machine(k).P_aux_ref * aux_frac,
            inputs["H98"],
            get_machine(k).Ip * ip_frac,
            get_machine(k).B0 * b0_frac,
        )
        for k in (cfg.TOK_MACHINE_ITER, cfg.TOK_MACHINE_SPARC)
    }


# ── E2 Tokamak: Compare defaults must not collapse SPARC ─────────────────────


def test_e2_compare_defaults_sparc_not_collapsed_unit() -> None:
    """At 100% design fractions, SPARC must keep its own refs → T~7.27 keV, Q~10.4."""
    sparc = get_machine(cfg.TOK_MACHINE_SPARC)
    iter_m = get_machine(cfg.TOK_MACHINE_ITER)

    # Production Compare inputs after Phase E: % of design fracs (defaults = 100%).
    inputs_frac = {
        "P_aux_frac": 1.0,
        "f_G_frac": 1.0,
        "Z_eff_frac": 1.0,
        "Ip_frac": 1.0,
        "B0_frac": 1.0,
        "H98": cfg.TOK_DEFAULT_H98,
        "compare_machines": True,
    }
    # Legacy Compare inputs that share absolute ITER density/impurity.
    inputs_legacy = {
        "P_aux_MW": float(iter_m.P_aux_ref),
        "f_G": float(iter_m.fG_ref),
        "Z_eff": float(iter_m.Zeff_ref),
        "Ip_frac": 1.0,
        "B0_frac": 1.0,
        "H98": cfg.TOK_DEFAULT_H98,
        "compare_machines": True,
    }

    from ui import tokamak_dashboard as td

    assert hasattr(td, "_compare_machine_runs"), (
        "Compare must expose _compare_machine_runs so per-machine fractions are applied"
    )
    runs, _clamps = td._compare_machine_runs(inputs_frac)
    op = runs[cfg.TOK_MACHINE_SPARC].op
    assert op.T_keV == pytest.approx(7.27, abs=0.15)
    assert op.Q == pytest.approx(10.4, abs=0.4)
    assert op.f_G == pytest.approx(sparc.fG_ref, rel=1e-9)
    assert op.Z_eff == pytest.approx(sparc.Zeff_ref, rel=1e-9)
    assert op.P_aux / 1e6 == pytest.approx(sparc.P_aux_ref, rel=1e-9)

    # Guard: sharing absolute ITER f_G/Z_eff really does collapse SPARC (gate evidence).
    legacy = {
        k: _run_transient(
            k,
            inputs_legacy["f_G"],
            inputs_legacy["Z_eff"],
            get_machine(k).P_aux_ref * 1.0,
            inputs_legacy["H98"],
            get_machine(k).Ip,
            get_machine(k).B0,
        )
        for k in (cfg.TOK_MACHINE_ITER, cfg.TOK_MACHINE_SPARC)
    }
    assert legacy[cfg.TOK_MACHINE_SPARC].op.Q < 0.1
    assert legacy[cfg.TOK_MACHINE_SPARC].op.T_keV == pytest.approx(0.94, abs=0.1)


def test_e2_compare_defaults_apptest_sparc_alive() -> None:
    """AppTest Compare-both at defaults: SPARC must not render a collapsed Q/P_fus story."""
    at = _open_tokamak(tok_machine=cfg.TOK_MACHINE_COMPARE)
    body = _page_text(at)
    assert "fractions" in body.lower() or "% of" in body.lower() or "design" in body.lower()
    # Literal markdown *fractions* must not survive html.escape as asterisks.
    assert "*fractions*" not in body
    # SPARC house load is exactly 27.5 MWe at design aux (11/0.4), not ≈28.
    assert "27.5" in body
    from ui import tokamak_dashboard as td

    assert hasattr(td, "_compare_machine_runs")
    # Prefer reading frac sliders when present (Phase E keys).
    inputs = {
        "H98": float(at.slider(key="tok_h98").value),
        "compare_machines": True,
        "eta_electric": cfg.TOK_DEFAULT_ETA_ELECTRIC,
    }
    for key, field in (
        ("tok_paux_frac", "P_aux_frac"),
        ("tok_fg_frac", "f_G_frac"),
        ("tok_zeff_frac", "Z_eff_frac"),
        ("tok_ip_frac", "Ip_frac"),
        ("tok_b0_frac", "B0_frac"),
    ):
        try:
            inputs[field] = float(at.slider(key=key).value) / 100.0
        except Exception:
            pytest.fail(f"Compare sidebar missing % of design slider key={key}")

    runs, _clamps = td._compare_machine_runs(inputs)
    cards = {
        c.label: c
        for c in _transient_kpi_cards(
            runs[cfg.TOK_MACHINE_SPARC], eta_electric=cfg.TOK_DEFAULT_ETA_ELECTRIC
        )
    }
    assert cards["Fusion gain"].value == pytest.approx(10.4, abs=0.4)
    assert cards["Fusion power"].value == pytest.approx(114.3, abs=5.0)
    # Collapsed SPARC gate evidence: Q must not be the ~0.01 ITER-absolute story.
    assert cards["Fusion gain"].value > 1.0


# ── E2 Tokamak: terminated plasma performance must collapse ──────────────────


def test_e2_terminated_collapses_temp_confinement_ignition() -> None:
    """Terminated shot: Plasma temperature / Confinement / Ignition must not look healthy."""
    m = get_machine(cfg.TOK_MACHINE_ITER)
    run = _run_transient(
        cfg.TOK_MACHINE_ITER, 1.15, m.Zeff_ref, m.P_aux_ref, 1.0, m.Ip, m.B0,
    )
    assert _shot_terminated(run.op)
    cards = {c.label: c for c in _transient_kpi_cards(run, eta_electric=0.40)}
    for label in ("Plasma temperature", "Confinement time", "Ignition margin"):
        card = cards[label]
        html = _build_card_html(card)
        assert "TERMINATED" in card.description or "TERMINATED" in html, label
        assert card.value == pytest.approx(0.0) or card.value_override in ("0", "N/A", "—")
        # Must not advertise a healthy non-zero operating plasma.
        if card.value_override is None:
            assert card.value == pytest.approx(0.0), label


def test_e2_burn_chart_collapses_pfus_by_trace_identity() -> None:
    """T and P_fus traces collapse by meta qty — not fragile 'fusion' substring."""
    from ui import tokamak_dashboard as td

    m = get_machine(cfg.TOK_MACHINE_ITER)
    run = _run_transient(
        cfg.TOK_MACHINE_ITER, 1.15, m.Zeff_ref, m.P_aux_ref, 1.0, m.Ip, m.B0,
    )
    assert _shot_terminated(run.op)
    fig = _transient_figure({cfg.TOK_MACHINE_ITER: run})
    # Precondition: names are P_fus, so "fusion" in name.lower() is False.
    pfus_traces = [
        tr for tr in fig.data
        if "P_fus" in str(getattr(tr, "name", ""))
    ]
    t_traces = [
        tr for tr in fig.data
        if "T [keV]" in str(getattr(tr, "name", ""))
    ]
    assert pfus_traces, "expected a P_fus trace"
    assert t_traces, "expected a T [keV] trace"
    assert all("fusion" not in str(tr.name).lower() for tr in pfus_traces)

    assert hasattr(td, "_collapse_terminated_burn_traces")
    td._collapse_terminated_burn_traces(fig, {cfg.TOK_MACHINE_ITER: run})
    for tr in list(pfus_traces) + list(t_traces):
        y = np.asarray(tr.y, dtype=float)
        assert np.all(y == 0.0), f"{tr.name} not collapsed after termination"


def test_e2_fg_equals_one_is_trip_and_terminated() -> None:
    """f_G = 1.000: Density TRIP and discharge termination must agree (inclusive)."""
    m = get_machine(cfg.TOK_MACHINE_ITER)
    run = _run_transient(
        cfg.TOK_MACHINE_ITER, 1.0, m.Zeff_ref, m.P_aux_ref, 1.0, m.Ip, m.B0,
    )
    assert run.op.f_G == pytest.approx(1.0)
    assert _shot_terminated(run.op), "f_G=1.000 must terminate (inclusive band)"
    cards = {c.label: c for c in _transient_kpi_cards(run, eta_electric=0.40)}
    assert cards["Density limit"].status == StatusLevel.TRIP
    assert cards["Plasma temperature"].value == pytest.approx(0.0)


def test_e2_popcon_omits_star_when_terminated() -> None:
    m = get_machine(cfg.TOK_MACHINE_ITER)
    run = _run_transient(
        cfg.TOK_MACHINE_ITER, 1.15, m.Zeff_ref, m.P_aux_ref, 1.0, m.Ip, m.B0,
    )
    fig = _popcon_figure(run)
    names = [str(getattr(tr, "name", "")) for tr in fig.data]
    assert "Operating point" not in names
    blob = str(fig.to_plotly_json())
    assert "TERMINATED" in blob


def test_e2_terminated_apptest_banner_and_no_healthy_temp() -> None:
    at = _open_tokamak(
        tok_machine=cfg.TOK_MACHINE_ITER,
        **{f"tok_fg_{cfg.TOK_MACHINE_ITER}": 1.15},
    )
    errs = " ".join(e.value for e in at.error)
    assert "Discharge terminated" in errs or "Greenwald" in errs
    body = _page_text(at)
    assert "TERMINATED" in body
    # Healthy ITER reference T is ~9 keV — terminated cards must not still sell that.
    # Collapse writes value_override "0" into the KPI HTML.
    assert re.search(r"Plasma temperature[\s\S]{0,400}>\s*0\s*<", body) or (
        "Plasma temperature" in body and "TERMINATED" in body
    )


# ── E2 Tokamak: Restore writes explicit per-machine defaults ─────────────────


def test_e2_reset_writes_explicit_per_machine_defaults(monkeypatch) -> None:
    """Restore must WRITE TOK_MACHINES refs — not pop machine-scoped keys."""
    import streamlit as st

    from ui.app_sections import _TOK_SLIDER_KEYS, _reset_sliders_to_defaults

    state: dict = {
        "tok_eta_electric": 0.35,
        "tok_h98": 1.4,
        "tok_ip_frac": 80,
        "tok_b0_frac": 90,
        "tok_paux_frac": 150,
        "tok_fg_frac": 200,
        "tok_zeff_frac": 120,
    }
    for machine in (cfg.TOK_MACHINE_ITER, cfg.TOK_MACHINE_SPARC):
        m = cfg.TOK_MACHINES[machine]
        state[f"tok_paux_{machine}"] = 140.0
        state[f"tok_fg_{machine}"] = 1.10
        state[f"tok_zeff_{machine}"] = 2.5
        state[f"tok_ip_{machine}"] = 0.5 * float(m["Ip"])
        state[f"tok_b0_{machine}"] = 0.5 * float(m["B0"])

    monkeypatch.setattr(st, "session_state", state, raising=False)
    # Some Streamlit builds use a SessionState proxy — ensure attribute access works.
    if not hasattr(st, "session_state") or st.session_state is not state:
        monkeypatch.setattr(st, "session_state", state)

    _reset_sliders_to_defaults(_TOK_SLIDER_KEYS)

    for machine in (cfg.TOK_MACHINE_ITER, cfg.TOK_MACHINE_SPARC):
        m = cfg.TOK_MACHINES[machine]
        assert f"tok_paux_{machine}" in state, "popped instead of explicit write"
        assert state[f"tok_paux_{machine}"] == pytest.approx(float(m["P_aux_ref"]))
        assert state[f"tok_fg_{machine}"] == pytest.approx(float(m["fG_ref"]))
        assert state[f"tok_zeff_{machine}"] == pytest.approx(float(m["Zeff_ref"]))
        assert state[f"tok_ip_{machine}"] == pytest.approx(float(m["Ip"]))
        assert state[f"tok_b0_{machine}"] == pytest.approx(float(m["B0"]))

    # Compare frac defaults written when keys exist.
    for key in ("tok_paux_frac", "tok_fg_frac", "tok_zeff_frac", "tok_ip_frac", "tok_b0_frac"):
        assert key in state
        assert int(state[key]) == 100


def test_e2_reset_apptest_sparc_explicit_values() -> None:
    machine = cfg.TOK_MACHINE_SPARC
    m = get_machine(machine)
    at = _open_tokamak(tok_machine=machine)
    at.slider(key=f"tok_paux_{machine}").set_value(140.0).run()
    at.button(key="tok_reset_defaults").click().run()
    assert not at.exception
    assert at.session_state[f"tok_paux_{machine}"] == pytest.approx(m.P_aux_ref)
    assert at.session_state[f"tok_fg_{machine}"] == pytest.approx(m.fG_ref)
    assert at.session_state[f"tok_zeff_{machine}"] == pytest.approx(m.Zeff_ref)


# ── E2 Tokamak: POPCON off-range annotation ──────────────────────────────────


def test_e2_popcon_annotates_off_range_temperature() -> None:
    """When operating T is outside [2, 28] keV, annotate off-range (do not silent-clip)."""
    m = get_machine(cfg.TOK_MACHINE_ITER)
    run = _run_transient(
        cfg.TOK_MACHINE_ITER, m.fG_ref, m.Zeff_ref, m.P_aux_ref, 1.0, m.Ip, m.B0,
    )
    # Force an off-scale temperature on the settled diagnostics object.
    run.op = SimpleNamespace(**{**run.op.__dict__, "T_keV": 35.0})
    fig = _popcon_figure(run)
    texts = []
    for ann in fig.layout.annotations or []:
        texts.append(str(getattr(ann, "text", "") or ""))
    blob = " ".join(texts).lower()
    assert "off" in blob and ("range" in blob or "scale" in blob), (
        f"expected off-range annotation, got {texts!r}"
    )


# ── E3 MSR: Compare xenon cards / banner / Δβ_circ ────────────────────────────


def test_e3_compare_shows_xenon_worth_cards() -> None:
    """Compare must show Xenon worth per cycle (banner must not point at absent xenon)."""
    run_u = _run_msr_transient(
        power_frac=1.0, flow_frac=1.0, control_pcm=0.0,
        fuel_cycle=cfg.MSR_FUEL_CYCLE_ENRICHED_U, eps_strip=0.0,
    )
    cards = _circulating_fuel_cards(run_u, compare=True)
    labels = [c.label for c in cards]
    assert any("Xenon" in lab for lab in labels), f"no xenon card in compare: {labels}"


def test_e3_compare_apptest_xenon_or_honest_banner() -> None:
    at = _open_msr(
        msr_fuel_cycle=cfg.MSR_FUEL_CYCLE_COMPARE,
        msr_offgas=False,
    )
    body = _page_text(at)
    # Banner alone saying "Xenon worth" does not count — require a real KPI card
    # (kl-label) or a plotted xenon trace, not only the info banner sentence.
    has_xenon_kpi = bool(re.search(
        r'kl-label[^>]*>\s*Xenon worth', body, flags=re.IGNORECASE,
    ))
    assert has_xenon_kpi, (
        "Compare must render Xenon worth KPI cards (banner text alone is not enough)"
    )
    # Banner must not point at an absent xenon trace.
    if "xenon trace below" in body.lower():
        assert "Xenon poison" in body or re.search(r"Xenon\s*·", body)


def test_e3_reactivity_dbeta_annotation_and_bias_label() -> None:
    """No double-plus on Δβ_circ; bias labelled as calibrated criticality plug; compare hlines."""
    run_u = _run_msr_transient(
        power_frac=1.0, flow_frac=1.0, control_pcm=0.0,
        fuel_cycle=cfg.MSR_FUEL_CYCLE_ENRICHED_U, eps_strip=1.0,
    )
    run_th = _run_msr_transient(
        power_frac=1.0, flow_frac=1.0, control_pcm=0.0,
        fuel_cycle=cfg.MSR_FUEL_CYCLE_THORIUM, eps_strip=1.0,
    )
    fig_single = _reactivity_figure(
        run_u.sol.t, {run_u.fuel_cycle: run_u}, net_only=False,
    )
    by_name = {getattr(tr, "name", ""): tr for tr in fig_single.data}
    assert "Calibrated criticality plug" in by_name
    assert "Criticality bias" not in by_name

    blob = str(fig_single.to_plotly_json())
    # Double-plus bug was annotation_text=f"+Δβ_circ = {x:+.0f}" → "+Δβ_circ = +204".
    assert "+Δβ_circ" not in blob
    assert "Δβ_circ =" in blob
    assert re.search(r"Δβ_circ = [+\-]?\d+", blob)

    fig_cmp = _reactivity_figure(
        run_u.sol.t,
        {run_u.fuel_cycle: run_u, run_th.fuel_cycle: run_th},
        net_only=True,
    )
    js_cmp = str(fig_cmp.to_plotly_json())
    assert "Δβ_circ" in js_cmp
    # Both cycles' circulation losses should appear as distinct hlines.
    assert abs(float(run_u.circ_loss) - float(run_th.circ_loss)) > 1.0
    assert f"{run_u.circ_loss:.0f}" in js_cmp or f"{run_u.circ_loss:+.0f}" in js_cmp
    assert f"{run_th.circ_loss:.0f}" in js_cmp or f"{run_th.circ_loss:+.0f}" in js_cmp


def test_e3_msr_short_docstring_rho_net_is_dbeta() -> None:
    import inspect
    from solvers.msr_short import build_steady_state_msr

    doc = inspect.getdoc(build_steady_state_msr) or ""
    assert "Δβ_circ" in doc or "dbeta_circ" in doc.lower() or "Δβ" in doc
    assert "ρ_net(t=0) = 0" not in doc and "rho_net(t=0) = 0" not in doc


def test_e3_self_regulation_demo_expands_temps() -> None:
    """Temperatures & reactivity expander must open when a control step / demo is active."""
    import pathlib

    src = (pathlib.Path(__file__).resolve().parent.parent / "ui" / "msr_dashboard.py").read_text(
        encoding="utf-8"
    )
    assert "Temperatures & reactivity" in src
    # Must expand when |control|>=eps or demo_flash — not hard-coded expanded=False only.
    assert re.search(
        r"expander\(\s*[\"']Temperatures & reactivity[\"'].*expanded\s*=",
        src,
    )
    assert "demo_flash" in src or "_CONTROL_STEP_EPS_PCM" in src
    # Hard fail if the only expander call is expanded=False with no condition nearby.
    assert "expanded=False" not in src or "expanded=_expand" in src or "expanded=(" in src


def test_e3_self_regulation_apptest_temps_visible() -> None:
    at = _open_msr(msr_control_pcm=100)
    body = _page_text(at)
    # With expander forced open, temperature / reactivity chart titles should be present.
    assert "Temperature" in body or "reactivity" in body.lower()
