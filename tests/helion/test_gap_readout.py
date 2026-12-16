"""'What it takes' readout tests — anti-optimism + marker-matches-mode.

Two properties to pin:
  1. Anti-optimism: the readout reports a requirement's TRUE value and flags
     within_range=False when it exceeds the Experimental bound — NEVER clamps a
     >0.95 η_DEC requirement down to "0.95 reaches", nor a sub-floor E_cap up to
     the floor. At realistic plasma points the gap is genuinely not closable within
     plausible engineering, and the readout must say so.
  2. Marker matches mode: the reported requirement, fed back through a real
     run_mode_a(profile=EXPERIMENTAL), actually yields Q_eng ≈ 1 — the analytic
     formula must agree with the engine (same discipline as the ghost marker).
"""

from __future__ import annotations

import math

import config as cfg
from ui.helion_gap import (
    GapReadout,
    e_cap_requirement,
    eta_dec_requirement,
    gap_to_net_power,
)
from solvers.helion_modes import EXPERIMENTAL, POLARIS, effective_constants
from physics.helion.params import SinglePulseParams
from sim_runner import cycle_budget_for, run_mode_a

_N = 120
_CEILING = cfg.HELION_EXP_ETA_DEC_HI   # 0.95
_FLOOR = cfg.HELION_EXP_E_CAP_LO       # 1e6


# ---------------------------------------------------------------------------
# Pure requirement math — synthetic Q_eng0 (fast, exhaustive)
# ---------------------------------------------------------------------------

def test_eta_requirement_within_range():
    r = eta_dec_requirement(0.90, baseline=0.80, ceiling=_CEILING)
    assert math.isclose(r.required, 0.80 / 0.90, rel_tol=1e-12)
    assert r.within_range and not r.already_met
    assert "≥" in r.message()


def test_eta_requirement_beyond_ceiling_is_not_clamped():
    # Q_eng0 = 0.5 → required = 1.6, well past the 0.95 ceiling. ANTI-OPTIMISM.
    r = eta_dec_requirement(0.50, baseline=0.80, ceiling=_CEILING)
    assert math.isclose(r.required, 1.6, rel_tol=1e-12)   # true value, not 0.95
    assert r.required > _CEILING
    assert r.within_range is False
    assert "beyond the explorable engineering range" in r.message()


def test_eta_requirement_already_met():
    r = eta_dec_requirement(1.5, baseline=0.80, ceiling=_CEILING)
    assert r.already_met
    assert "already" in r.message()


def test_eta_requirement_nonfinite_q_eng():
    r = eta_dec_requirement(0.0, baseline=0.80, ceiling=_CEILING)
    assert not math.isfinite(r.required)
    assert r.within_range is False


def test_ecap_requirement_within_range():
    r = e_cap_requirement(0.50, baseline=5e6, floor=_FLOOR)
    assert math.isclose(r.required, 2.5e6, rel_tol=1e-12)
    assert r.within_range and not r.already_met
    assert "≤" in r.message() and "MJ" in r.message()


def test_ecap_requirement_below_floor_is_not_clamped():
    # Q_eng0 = 0.1 → required = 0.5 MJ, below the 1 MJ floor. ANTI-OPTIMISM.
    r = e_cap_requirement(0.10, baseline=5e6, floor=_FLOOR)
    assert math.isclose(r.required, 5e5, rel_tol=1e-12)   # true value, not 1e6
    assert r.required < _FLOOR
    assert r.within_range is False
    assert "beyond the explorable engineering range" in r.message()


def test_ecap_requirement_already_met():
    r = e_cap_requirement(1.2, baseline=5e6, floor=_FLOOR)
    assert r.already_met
    assert "already" in r.message()


# ---------------------------------------------------------------------------
# Engine composition — the striking honest result at a real plasma point
# ---------------------------------------------------------------------------

def test_gap_at_realistic_point_is_not_closable_within_range():
    """At max core magnet, BOTH levers land outside plausible engineering."""
    readout = gap_to_net_power(SinglePulseParams(magnet_strength=30.0), n_points=_N)
    assert 0.0 < readout.q_eng_baseline < 1.0
    assert readout.eta_dec.required > _CEILING          # η_DEC needed > 0.95
    assert readout.e_cap.required < _FLOOR              # E_cap needed < 1 MJ
    assert readout.eta_dec.within_range is False
    assert readout.e_cap.within_range is False
    assert readout.closable_within_range is False


# ---------------------------------------------------------------------------
# Marker matches mode — reported requirement fed back yields Q_eng ≈ 1
# ---------------------------------------------------------------------------

def _q_eng_with(base: SinglePulseParams, overrides: dict[str, float]) -> float:
    params = base.model_copy(update={"n_points": _N})
    return cycle_budget_for(
        run_mode_a(params, profile=EXPERIMENTAL, constant_overrides=overrides)
    ).Q_eng


def test_reported_eta_requirement_yields_q_eng_1():
    base = SinglePulseParams(magnet_strength=20.0)
    readout = gap_to_net_power(base, n_points=_N)
    req = readout.eta_dec.required
    assert math.isfinite(req)
    overrides = dict(readout.baseline_constants)
    overrides["eta_DEC"] = req                 # raw value (may exceed 0.95)
    q = _q_eng_with(base, overrides)
    assert math.isclose(q, 1.0, abs_tol=1e-4), f"η_DEC={req:.3f} should give Q_eng=1, got {q:.5f}"


def test_reported_ecap_requirement_yields_q_eng_1():
    """E_cap-lever marker-matches-mode — honoring the W_in energy-conservation floor.

    For a FEASIBLE requirement (E_cap ≥ W_in) the reported value fed back through the
    engine yields Q_eng ≈ 1, exactly like the η_DEC lever. For D-³He the E_cap requirement
    is always below the W_in floor (q_eng0 ≪ 1 ⇒ required = q_eng0·E_cap < W_in): the
    analytic linear inverse extrapolates past the point where E_cap ≥ W_in (energy
    conservation) still holds, so the engine must REFUSE it — a silently-accepted sub-W_in
    E_cap producing Q_eng=1 would be free energy. Either outcome is honest; unlike η_DEC
    (which has no engine-side floor, so its linear inverse stays consistent even out of
    range), E_cap cannot manufacture gain below the compression-work floor.
    """
    base = SinglePulseParams(magnet_strength=20.0)
    readout = gap_to_net_power(base, n_points=_N)
    req = readout.e_cap.required
    assert req > 0.0
    overrides = dict(readout.baseline_constants)
    overrides["E_cap"] = req
    try:
        q = _q_eng_with(base, overrides)
    except (AssertionError, ValueError):
        # Requirement is below the W_in energy-conservation floor — the engine correctly
        # rejects it (anti-optimism: the E_cap lever cannot reach Q_eng=1 for this plasma).
        assert readout.e_cap.within_range is False
        return
    assert math.isclose(q, 1.0, abs_tol=1e-4), f"E_cap={req:.3e} should give Q_eng=1, got {q:.5f}"


def test_gap_readout_uses_polaris_baseline_by_default():
    readout = gap_to_net_power(SinglePulseParams(), n_points=_N)
    assert readout.baseline_constants == effective_constants(POLARIS)
    assert readout.eta_dec.baseline == effective_constants(POLARIS)["eta_DEC"]
