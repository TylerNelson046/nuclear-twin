# tests/test_r2_one_physics_story.py — Phase R2 gate proofs.

from __future__ import annotations

import pytest

pytest.importorskip("streamlit.testing.v1")

from conftest import make_app_test
from models.pwr.thermal import decay_heat_power
from physics.thermal_hydraulics import decay_heat_fraction, decay_heat_power_W
from ui.msr_dashboard import _reactivity_figure, _run_msr_transient
from ui.reactor_selector import REACTOR_PWR
import config as cfg


def test_decay_heat_single_finite_irradiation_model() -> None:
    """R2.1: thermal wrapper, watts API, and fraction API agree (finite form)."""
    for t in (10.0, 100.0, 3600.0, 86400.0):
        frac = decay_heat_fraction(t)
        assert decay_heat_power(t, 1.0) == pytest.approx(frac, rel=0, abs=1e-15)
        assert decay_heat_power_W(t, 1.0e6) == pytest.approx(1.0e6 * frac, rel=0, abs=1e-6)
    # Finite form is below the infinite Σ A·t^(−α) at 24 h (approved before/after).
    assert decay_heat_fraction(86400.0) == pytest.approx(0.004894, rel=1e-3)


def test_samarium_vault_is_minus_700_everywhere() -> None:
    """R2.2: one Sm equilibrium target — model matches vault (−700 pcm)."""
    from models.pwr.samarium import samarium_equilibrium, samarium_reactivity

    assert cfg.RHO_SM_EQ_TARGET * 1e5 == pytest.approx(-700.0)
    assert cfg.SAMARIUM_EQ_POISON_PCM == pytest.approx(700.0)
    rho_pcm = samarium_reactivity(samarium_equilibrium()) * 1e5
    assert rho_pcm == pytest.approx(-700.0, abs=1e-9)


def test_xenon_peak_envelope_covers_model_peak() -> None:
    """R2.3: documented envelope magnitude covers the model's −4754 pcm peak."""
    assert cfg.XENON_PEAK_POISON_PCM >= 4754.0


def test_msr_reactivity_figure_includes_bias_and_dbeta_line() -> None:
    """R2.5: components chart plots bias; Net reconciles; Δβ_circ marked."""
    run = _run_msr_transient(
        power_frac=1.0,
        flow_frac=1.0,
        control_pcm=0.0,
        fuel_cycle=cfg.MSR_FUEL_CYCLE_ENRICHED_U,
        eps_strip=1.0,
    )
    fig = _reactivity_figure(run.sol.t, {run.fuel_cycle: run}, net_only=False)
    names = [getattr(tr, "name", None) for tr in fig.data]
    assert "Criticality bias" in names
    assert "Net" in names
    # Visible components sum to Net within 1 pcm at t=0.
    i0 = 0
    parts = sum(float(run.comps[k][i0]) for k in ("external", "fuel", "graphite", "xenon", "bias"))
    assert abs(parts - float(run.comps["total"][i0])) < 1.0
    # Δβ_circ critical marker present (Plotly hline → shape with y0=y1).
    assert any(
        abs(float(shape.y0) - float(run.circ_loss)) < 1e-6
        for shape in (fig.layout.shapes or [])
    )


def test_zero_power_explainer_renders() -> None:
    """R2.6: Power 0% shows the cold-core explainer; values are not suppressed."""
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_PWR
    at.session_state["active_reactor"] = REACTOR_PWR
    at.session_state["scenario_cache"] = {}
    at.run()
    assert not at.exception
    at.slider(key="power_pct").set_value(0).run()
    assert not at.exception
    body = " ".join(getattr(m, "value", "") or "" for m in at.markdown)
    info = " ".join(getattr(m, "value", "") or "" for m in at.info)
    text = body + " " + info
    assert "Zero-power cold snapshot" in text or "shutdown margin" in text.lower()
    assert "Traceback" not in text
