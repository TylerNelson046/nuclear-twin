"""Gate tests for the two parallel A0-C sections (ui/helion_sections.py).

Prompt 2 (Polaris/Lackner) gate: single-pulse only via tie_te_mode='seeded';
parasitic inactive; KPIs respond to sliders; threading is real.
Prompt 3 (Hypothetical/Helion) gate: mirror seam matches Polaris to machine precision;
the held-ratio slider drives burn physics (not unused); Q_eng_gross never crosses 1.
The six framing tests live in test_helion_framing.py and are unaffected by this module.
"""

from __future__ import annotations

import numpy as np
import pytest

import config as cfg
from sim_runner import HelionRunMode, nominal_single_pulse_params
from ui.helion_sections import (
    avg_wall_plug_vs_f_rep,
    compute_hypothetical_snapshot,
    compute_polaris_snapshot,
    mirror_seam_compare,
    sweep_held_ratio,
)


def _params():
    return nominal_single_pulse_params()


# ---------------------------------------------------------------------------
# Prompt 2 — Polaris / Lackner
# ---------------------------------------------------------------------------

def test_polaris_is_single_pulse_seeded_parasitic_inactive() -> None:
    snap = compute_polaris_snapshot(_params())
    assert snap.result.mode == HelionRunMode.SINGLE_PULSE
    assert snap.result.tie_te_mode == "seeded"
    assert snap.gain.Q_eng_system == 0.0          # parasitic inactive
    assert snap.gain.E_recov_fus > 0.0            # charged-fusion channel now live (tiny in 0D)
    assert snap.gain.fusion_contribution < 1e-4   # ~1e-6: fusion ~1000× too weak (Lackner S5)
    assert snap.gain.Q_eng_gross < 1.0            # honest 0D floor (physics-limited, not capped)


def test_polaris_threading_changes_inputs_and_outputs() -> None:
    """Entering the section runs the seeded engine — distinct from a held-high run."""
    p = _params()
    seeded = compute_polaris_snapshot(p)
    held = compute_hypothetical_snapshot(
        p, ti_te_ratio=cfg.TI_TE_RATIO_CEILING, eta_recover=cfg.ETA_RECOVER_DEFAULT,
        f_rep=cfg.HELION_F_REP_NOMINAL, parasitic_active=False, n_points=160,
    )
    assert seeded.result.tie_te_mode == "seeded"
    assert held.result.tie_te_mode == "held"
    # Held high ratio reaches a hotter burn peak — outputs genuinely change.
    assert held.diag.T_i_keV > seeded.diag.T_i_keV


def test_polaris_kpis_respond_to_sliders() -> None:
    base = compute_polaris_snapshot(_params())
    hotter = compute_polaris_snapshot(
        _params().model_copy(update={"magnet_strength": cfg.HELION_POLARIS_B_W_PEAK_HI})
    )
    assert hotter.diag.T_i_keV != base.diag.T_i_keV
    # tau_eq vs t_hold callout data is populated
    assert np.isfinite(base.tau_ei_s) and base.t_hold_s > 0.0


@pytest.mark.parametrize("eta_circuit", [0.0, 0.5])
def test_recirc_waterfall_total_equals_headline_q_eng(eta_circuit: float) -> None:
    """Graph 2 (Energy Recovery waterfall) must reconcile with the headline Q_eng.

    The three recovery steps (compression, circuit, fusion) sum to the "Recovered"
    total, which must equal Q_eng_gross · E_cap — the same recovered energy the KPI /
    net-energy bar report. Regression for the earlier bug where the Fusion bar used the
    gross fusion yield (diag.E_fus_J) instead of the recovered charged-fusion energy
    (E_recov_fus) and the total omitted fusion entirely.
    """
    from ui.helion_sections import _render_recirc_waterfall
    import ui.helion_sections as sec

    captured: dict = {}
    orig = sec.st.plotly_chart
    sec.st.plotly_chart = lambda fig, **k: captured.setdefault("fig", fig)
    try:
        snap = compute_polaris_snapshot(_params(), eta_circuit=eta_circuit)
        _render_recirc_waterfall(snap)
    finally:
        sec.st.plotly_chart = orig

    wf = captured["fig"].data[0]
    y = list(wf.y)
    running_total = y[0] + y[1] + y[2] + y[3]  # E_cap − unrec + circuit + fusion
    g = snap.gain
    assert running_total == pytest.approx(g.Q_eng_gross * g.E_cap, rel=1e-9)
    # Fusion step is the RECOVERED charged-fusion energy, never the gross yield.
    assert y[3] == pytest.approx(g.E_recov_fus, rel=1e-12)
    assert y[3] < snap.diag.E_fus_J   # gross yield strictly exceeds recovered fusion


# ---------------------------------------------------------------------------
# Prompt 3 — Hypothetical / Helion
# ---------------------------------------------------------------------------

def test_mirror_seam_matches_polaris_to_machine_precision() -> None:
    """held@floor (~2.7) + parasitic→0, constants equalized ⇒ ≈ seeded Polaris.

    Now that charged fusion couples into Q_eng ([H-15] E_fus_charged_coupled), the held
    OVERRIDE path and the seeded NATURAL-evolution path differ by the tiny trajectory
    difference in fusion yield (~1e-6 relative) rather than being bit-identical — the
    single-engine seam still agrees to a tight physical tolerance, just not to 1 ulp.
    """
    m = mirror_seam_compare(_params())
    assert m["abs_diff"] < 1.0e-6, m


def test_held_ratio_slider_drives_burn_physics() -> None:
    """The sustained-ratio slider is NOT unused: it moves P_fus / P_brem / Q_sci."""
    sw = sweep_held_ratio(_params(), eta_recover=cfg.ETA_RECOVER_CEILING, f_rep=1.0, n=4)
    assert sw["P_fus"][-1] > sw["P_fus"][0]       # hotter ions → more fusion
    assert sw["P_brem"][-1] < sw["P_brem"][0]     # lower T_e → suppressed brem


def test_hypothetical_q_eng_gross_never_crosses_unity() -> None:
    sw = sweep_held_ratio(_params(), eta_recover=cfg.ETA_RECOVER_CEILING, f_rep=1.0, n=5)
    assert float(np.max(sw["Q_eng_gross"])) < 1.0


def test_q_eng_recirc_is_small_positive_fusion_channel() -> None:
    """Q_eng_recirc (fusion vs. recirculated wall-plug) is now live but tiny in 0D —
    the charged-fusion channel it measures is no longer zero-by-design, yet D-³He fusion
    is far too weak to make it material (Lackner S5)."""
    snap = compute_hypothetical_snapshot(
        _params(), ti_te_ratio=8.0, eta_recover=0.9, f_rep=10.0,
        parasitic_active=True, n_points=160,
    )
    assert 0.0 < snap.gain.Q_eng_recirc < 1e-3
    assert snap.gain.Q_eng_system < snap.gain.Q_eng_gross


def test_two_channel_waterfall_total_is_recovered_energy() -> None:
    """The Hypothetical Energy Recovery waterfall must land on the RECOVERED energy
    (= Q_eng_gross · E_cap), with the loss step labeled Unrecovered — regression for the
    earlier swapped labels where the total bar sat at the recovered height but was named
    'Unrecovered' and carried the unrecovered text."""
    from ui.helion_sections import _render_hyp_two_channel_waterfall
    import ui.helion_sections as sec

    captured: dict = {}
    orig = sec.st.plotly_chart
    sec.st.plotly_chart = lambda fig, **k: captured.setdefault("fig", fig)
    try:
        snap = compute_hypothetical_snapshot(
            _params(), ti_te_ratio=cfg.TI_TE_RATIO_CEILING, eta_recover=cfg.HELION_ETA_DEC,
            f_rep=cfg.HELION_F_REP_NOMINAL, parasitic_active=True, eta_circuit=0.5,
            n_points=160,
        )
        _render_hyp_two_channel_waterfall(snap)
    finally:
        sec.st.plotly_chart = orig

    wf = captured["fig"].data[0]
    g = snap.gain
    e_recovered = g.E_recov_comp + g.E_recov_circuit + g.E_recov_fus
    assert list(wf.x) == ["Capacitor Input", "Unrecovered", "Recovered"]
    # Final total bar height (running sum) is the recovered energy == Q_eng_gross·E_cap.
    assert wf.y[0] + wf.y[1] == pytest.approx(e_recovered, rel=1e-9)
    assert e_recovered == pytest.approx(g.Q_eng_gross * g.E_cap, rel=1e-9)
    # Middle step is the loss (strictly negative), not a fake "recovery" increase.
    assert wf.y[1] < 0.0


def test_ratio_sweep_honors_eta_circuit_and_e_cap() -> None:
    """Graph 1 (Q_eng vs T_i/T_e) must be computed at the section's live [H-15] operating
    point. Opening η_circuit or shrinking E_cap raises Q_eng across the whole sweep — a
    regression guard against the curve silently pinning to default E_cap / η_circuit=0
    (which made it disagree with the headline KPI by ~9×)."""
    p = _params()
    base = sweep_held_ratio(p, eta_recover=cfg.HELION_ETA_DEC, f_rep=1.0, n=4)
    with_circuit = sweep_held_ratio(
        p, eta_recover=cfg.HELION_ETA_DEC, f_rep=1.0, eta_circuit=0.5, n=4,
    )
    # η_circuit credits vacuum-field recovery → Q_eng_gross rises everywhere.
    assert float(np.min(with_circuit["Q_eng_gross"])) > float(np.max(base["Q_eng_gross"]))
    # A smaller E_cap denominator raises Q_eng_gross too ([H-15] Q = E_recov / E_cap).
    smaller_cap = sweep_held_ratio(
        p, eta_recover=cfg.HELION_ETA_DEC, f_rep=1.0,
        constant_overrides={"E_cap": cfg.HELION_E_CAP / 2.0}, n=4,
    )
    assert float(np.min(smaller_cap["Q_eng_gross"])) > float(np.max(base["Q_eng_gross"]))
    # P_fus / P_brem are per-pulse plasma diagnostics — unaffected by either lever.
    assert np.allclose(base["P_fus"], with_circuit["P_fus"])
    assert np.allclose(base["P_brem"], smaller_cap["P_brem"])


# ---------------------------------------------------------------------------
# Consolidated Hypothetical envelope — whole-plant P_avg_net honesty (§3.2 L1-L3 corner;
# r_w/"size scaling" and L4 breeding are out of scope, never exposed levers in this section)
# ---------------------------------------------------------------------------

def _consolidated_corner_snapshot(f_rep: float):
    """L1, L3 at their Helion-sourced ceilings; r_w/E_cap/T_preheat locked Faithful."""
    from helion_modes import POLARIS, effective_constants

    return compute_hypothetical_snapshot(
        _params(),
        ti_te_ratio=cfg.TI_TE_RATIO_CEILING,
        eta_recover=cfg.ETA_RECOVER_CEILING,
        f_rep=f_rep,
        parasitic_active=True,
        constant_overrides=effective_constants(POLARIS),
        n_points=160,
    )


def test_p_avg_net_never_crosses_zero_at_consolidated_corner() -> None:
    """Whole-plant P_avg_net (NOT the narrower P_net_W) stays negative everywhere: the
    capacitor recharge cost (E_cap·f_rep) dominates the small fixed overhead, so it must
    never be mistaken for a path to net power."""
    snap = _consolidated_corner_snapshot(cfg.HELION_F_REP_NOMINAL)
    sw = avg_wall_plug_vs_f_rep(snap)
    assert np.all(sw["P_avg_net_W"] < 0.0), sw["P_avg_net_W"]
    # And it gets WORSE (more negative), not better, as f_rep rises — more pulses/second
    # multiplies a per-pulse loss rather than amortizing it away.
    assert np.all(np.diff(sw["P_avg_net_W"]) <= 0.0)


def test_p_avg_net_w_matches_dual_gain_property_identity() -> None:
    """avg_wall_plug_vs_f_rep's vectorized P_avg_net_W and
    physics.helion.gain.DualGain.P_avg_net_W are the SAME formula — no second path."""
    snap = _consolidated_corner_snapshot(cfg.HELION_F_REP_NOMINAL)
    sw = avg_wall_plug_vs_f_rep(snap, n=5)
    for f, p_avg_net in zip(sw["f_rep"], sw["P_avg_net_W"]):
        g = compute_hypothetical_snapshot(
            _params(), ti_te_ratio=cfg.TI_TE_RATIO_CEILING, eta_recover=cfg.ETA_RECOVER_CEILING,
            f_rep=float(f), parasitic_active=True,
            constant_overrides=snap.result.constants, n_points=160,
        ).gain
        assert g.P_avg_net_W == pytest.approx(float(p_avg_net), rel=1e-9)


def test_f_rep_never_moves_q_eng_gross_at_consolidated_corner() -> None:
    """L2 (f_rep) must never leak into per-pulse Q_eng_gross at the L1/L3 ceiling corner."""
    low = _consolidated_corner_snapshot(cfg.HELION_F_REP_MIN)
    high = _consolidated_corner_snapshot(cfg.HELION_F_REP_MAX)
    assert low.gain.Q_eng_gross == high.gain.Q_eng_gross
