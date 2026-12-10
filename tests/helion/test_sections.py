"""Gate tests for the faithful Polaris snapshot (ui/helion_sections.py).

The live Helion page is the five-beat narrative. These tests keep the
compute_polaris_snapshot contract: seeded single-pulse, parasitic inactive,
and slider threading. Hypothetical / Orion section gates were removed with
those orphan stacks.
"""

from __future__ import annotations

import numpy as np

import config as cfg
from sim_runner import HelionRunMode, nominal_single_pulse_params
from ui.helion_sections import compute_polaris_snapshot


def _params():
    return nominal_single_pulse_params()


def test_polaris_is_single_pulse_seeded_parasitic_inactive() -> None:
    snap = compute_polaris_snapshot(_params())
    assert snap.result.mode == HelionRunMode.SINGLE_PULSE
    assert snap.result.tie_te_mode == "seeded"
    assert snap.gain.Q_eng_system == 0.0          # parasitic inactive
    assert snap.gain.E_recov_fus > 0.0            # charged-fusion channel now live (tiny in 0D)
    assert snap.gain.fusion_contribution < 1e-4   # ~1e-6: fusion ~1000× too weak (Lackner S5)
    assert snap.gain.Q_eng_gross < 1.0            # honest 0D floor (physics-limited, not capped)


def test_polaris_kpis_respond_to_sliders() -> None:
    base = compute_polaris_snapshot(_params())
    hotter = compute_polaris_snapshot(
        _params().model_copy(update={"magnet_strength": cfg.HELION_POLARIS_B_W_PEAK_HI})
    )
    assert hotter.diag.T_i_keV != base.diag.T_i_keV
    # tau_eq vs t_hold callout data is populated
    assert np.isfinite(base.tau_ei_s) and base.t_hold_s > 0.0
