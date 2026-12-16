"""STANDING §8 Trenta-anchor guard — external ground truth, NOT a snapshot.

The characterization snapshot (test_characterization_snapshot.py) catches *drift*
against a committed golden fixture. But a snapshot regenerated against a future bug
passes silently. This test is the guard against enshrining an error: it asserts the
recalibrated model reproduces the §8 Trenta anchor (T_i 8 keV, T_e 1 keV, r_s 0.06 m,
n_i 8×10²² m⁻³, τ_E 4×10⁻⁵ s) — values from the real device, not from our own output.

Context (2026-06-25): the prior characterization baseline carried a nominal burn-peak
T_i of 40.2 keV with τ_E 31% off the Trenta anchor — an over-heated artifact later
corrected by the Step-10 v_merge retune. Had only the snapshot existed, a re-regen
would have re-blessed the error. This anchor test would not.
"""

from __future__ import annotations

import warnings

import pytest

from solvers.helion_modes import EXPERIMENTAL
from physics.helion.calibration import evaluate_trenta_anchor
from sim_runner import run_mode_a
from tests.support import run_preset
from ui.helion_panel import extract_burn_peak_diagnostics

# §8 ground-truth tolerance. τ_E (the load-bearing C_τ-calibrated output) lands ~1.5%
# off Trenta; the input-pinned anchors (T_i, T_e, r_s, n_i) are exact. 2% is the guard.
_ANCHOR_RTOL = 0.02

# §8 Polaris nominal burn-peak band (~13 keV; "100–150 M°C"). Guards the nominal
# operating point against regressing toward the old 40 keV over-heat.
_POLARIS_T_I_LO_KEV = 11.0
_POLARIS_T_I_HI_KEV = 16.0


def test_trenta_anchor_reproduced_within_2pct():
    """Every §8 Trenta metric reproduced to ≤2% — external ground truth."""
    ev = evaluate_trenta_anchor()
    assert ev.all_within_envelope, [
        (m.name, m.model, m.target, m.relative_error) for m in ev.metrics
    ]
    for m in ev.metrics:
        assert m.relative_error <= _ANCHOR_RTOL, (
            f"§8 Trenta anchor '{m.name}': model={m.model:.4g} {m.unit} "
            f"target={m.target:.4g} relerr={m.relative_error:.2%} > {_ANCHOR_RTOL:.0%}"
        )


def test_trenta_tau_e_is_the_load_bearing_check():
    """τ_E is the real physics assertion (C_τ calibration), not an input echo."""
    ev = evaluate_trenta_anchor()
    tau = next(m for m in ev.metrics if m.name == "tau_E")
    assert tau.relative_error <= _ANCHOR_RTOL, (
        f"τ_E off Trenta anchor: {tau.model:.3e} s vs {tau.target:.3e} s "
        f"({tau.relative_error:.2%}) — C_τ / [H-11] confinement may have drifted."
    )


def test_nominal_burn_peak_t_i_in_polaris_band():
    """Recalibrated nominal preset sits in the §8 ~13 keV band — not the old 40 keV.

    This is the explicit guard against the historical regression: if a future change
    pushes nominal burn-peak T_i back toward the over-heated regime, this fails even
    if the snapshot is regenerated against it.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        diag = extract_burn_peak_diagnostics(run_preset("nominal"))
    assert _POLARIS_T_I_LO_KEV <= diag.T_i_keV <= _POLARIS_T_I_HI_KEV, (
        f"nominal burn-peak T_i = {diag.T_i_keV:.2f} keV outside §8 Polaris band "
        f"[{_POLARIS_T_I_LO_KEV}, {_POLARIS_T_I_HI_KEV}] keV"
    )


def test_old_operating_point_still_overheats():
    """Sanity on the diagnosis: at the OLD v_merge (1.2e6) the model is hot (>30 keV).

    Confirms the 40→13 keV move was the v_merge retune, not a loss-channel bug — the
    physics still produces the hot regime when driven at the old operating point.
    """
    from physics.helion.params import SinglePulseParams

    params = SinglePulseParams(pulse_speed=1.2e6, n_points=300)  # old operating point
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        diag = extract_burn_peak_diagnostics(run_mode_a(params, profile=EXPERIMENTAL))
    assert diag.T_i_keV > 30.0, (
        f"expected the old v_merge=1.2e6 point to stay hot; got {diag.T_i_keV:.2f} keV"
    )
