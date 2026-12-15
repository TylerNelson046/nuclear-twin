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
    """R2.3 / D.8: run Bateman ODE post-shutdown; verify peak worth, peak time, and project envelope."""
    import numpy as np
    from scipy.integrate import solve_ivp
    from models.pwr import xenon

    I_eq = xenon.iodine_equilibrium(cfg.RATED_FLUX)
    Xe_eq = xenon.xenon_equilibrium(cfg.RATED_FLUX)
    sol = solve_ivp(
        lambda _t, y: list(xenon.xenon_iodine_bateman(y[0], y[1], 0.0)),
        (0.0, 24.0 * 3600.0),
        [I_eq, Xe_eq],
        method="Radau",
        t_eval=np.linspace(0.0, 24.0 * 3600.0, 2401),
        rtol=1e-6,
        atol=1e-9,
    )
    assert sol.success
    rho_xe_pcm = np.array([xenon.xenon_reactivity(x) * 1e5 for x in sol.y[1]])
    idx_peak = int(np.argmin(rho_xe_pcm))
    peak_pcm = float(rho_xe_pcm[idx_peak])
    peak_hr = float(sol.t[idx_peak]) / 3600.0

    assert peak_pcm == pytest.approx(-4754.40, abs=10.0)
    assert 8.0 <= peak_hr <= 9.0
    assert cfg.XENON_PEAK_POISON_PCM >= abs(peak_pcm)


@pytest.mark.parametrize("control_pcm", [0.0, 100.0])
def test_msr_reactivity_figure_includes_bias_and_dbeta_line(control_pcm: float) -> None:
    """R2.5 / D.8: plotted fig.data traces include Criticality bias & sum to Net over ALL time."""
    import numpy as np

    run = _run_msr_transient(
        power_frac=1.0,
        flow_frac=1.0,
        control_pcm=control_pcm,
        fuel_cycle=cfg.MSR_FUEL_CYCLE_ENRICHED_U,
        eps_strip=1.0,
    )
    fig = _reactivity_figure(run.sol.t, {run.fuel_cycle: run}, net_only=False)
    by_name = {getattr(tr, "name", None): np.asarray(tr.y, dtype=float) for tr in fig.data}
    required = (
        "Control rod",
        "Fuel salt (fast feedback)",
        "Graphite (slower feedback)",
        "Xenon poison",
        "Calibrated criticality plug",
        "Net",
    )
    for name in required:
        assert name in by_name, f"Missing plotted trace {name!r}"
        assert len(by_name[name]) == len(run.sol.t)
    # Plotted component traces sum to plotted Net trace across ALL time points.
    summed = sum(by_name[k] for k in required[:-1])
    max_err = float(np.max(np.abs(summed - by_name["Net"])))
    assert max_err < 1.0, f"Plotted MSR traces diverge from Net by {max_err:.3f} pcm"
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
    at.session_state["pwr_view_mode"] = "snapshot"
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
