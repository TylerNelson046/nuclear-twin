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

# ---------------------------------------------------------------------------
# Marker matches mode — reported requirement fed back yields Q_eng ≈ 1
# ---------------------------------------------------------------------------

def _q_eng_with(base: SinglePulseParams, overrides: dict[str, float]) -> float:
    params = base.model_copy(update={"n_points": _N})
    return cycle_budget_for(
        run_mode_a(params, profile=EXPERIMENTAL, constant_overrides=overrides)
    ).Q_eng

