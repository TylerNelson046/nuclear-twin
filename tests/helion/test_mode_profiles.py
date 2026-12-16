"""Gate test for the ModeProfile fidelity layer (FaithfulHelionSpec §2b/§2d/§7).

THE SACRED GATE (do not weaken): switching profile must change only
config / ranges / labels — never the physics. Proof: run one identical
SinglePulseParams through both POLARIS and EXPERIMENTAL with all §2d constants
equalized, and assert **bit-for-bit equal state output** plus equal Q_eng.

If this gate ever fails, the mode abstraction has leaked into the physics engine.
Fix the leak — never adjust the assertion.
"""

from __future__ import annotations

import math

import numpy as np

import config as cfg
from solvers.helion_modes import (
    CONSTANT_KEYS,
    EXPERIMENTAL,
    POLARIS,
    EnvelopeViolation,
    effective_constants,
    get_profile,
    validate_against_profile,
)
from physics.helion.params import SinglePulseParams
from physics.helion.gain import compute_cycle_energy_budget
from physics.helion.single_pulse import initial_state, run_single_pulse
from sim_runner import build_pulse_schedule

# Equalized §2d constants — what both profiles must resolve to for the gate.
_EQUAL_CONSTANTS = {
    "r_w": float(cfg.HELION_R_W),
    "E_cap": float(cfg.HELION_E_CAP),
    "eta_DEC": float(cfg.HELION_ETA_DEC),
    "T_preheat": float(cfg.HELION_T_PREHEAT),
}


def _run_engine(params: SinglePulseParams, consts: dict[str, float]):
    """Drive the single engine end to end with explicit §2d constants.

    This is exactly the seam the orchestrator will later use: the profile supplies
    the constants; the engine functions (already parameterized) consume them. No
    profile object enters the physics — only resolved floats.
    """
    schedule = build_pulse_schedule(params)
    y0 = initial_state(
        B_w_0=cfg.HELION_B_W_0,
        r_s_0=cfg.HELION_R_S_0,
        elongation=cfg.HELION_ELONGATION,
        v_merge=params.pulse_speed,
        f_merge=params.pulse_offset,
        fill_density=params.fill_density,
        r_w=consts["r_w"],
        T_preheat_keV=consts["T_preheat"],
    )
    sol = run_single_pulse(y0, schedule, r_w=consts["r_w"], n_points=params.n_points)
    budget = compute_cycle_energy_budget(
        sol, schedule, r_w=consts["r_w"], y0=y0,
        E_cap=consts["E_cap"], eta_DEC=consts["eta_DEC"],
    )
    return sol, budget


# ---------------------------------------------------------------------------
# THE GATE
# ---------------------------------------------------------------------------

def test_gate_profile_switch_is_config_only_bit_for_bit():
    """Equalized constants ⇒ identical state vector through both profiles."""
    params = SinglePulseParams(n_points=120)  # nominal sliders; modest grid for speed

    c_pol = effective_constants(POLARIS, overrides=_EQUAL_CONSTANTS)
    c_exp = effective_constants(EXPERIMENTAL, overrides=_EQUAL_CONSTANTS)
    # The profile API must resolve to identical constants once equalized.
    assert c_pol == c_exp

    sol_pol, _ = _run_engine(params, c_pol)
    sol_exp, _ = _run_engine(params, c_exp)

    np.testing.assert_array_equal(sol_pol.t, sol_exp.t)
    np.testing.assert_array_equal(sol_pol.y, sol_exp.y)  # bit-for-bit — no tolerance


def test_gate_profile_switch_q_eng_equal_when_equalized():
    """Equalized constants ⇒ identical headline Q_eng (and Q_sci)."""
    params = SinglePulseParams(n_points=120)
    c_pol = effective_constants(POLARIS, overrides=_EQUAL_CONSTANTS)
    c_exp = effective_constants(EXPERIMENTAL, overrides=_EQUAL_CONSTANTS)

    _, b_pol = _run_engine(params, c_pol)
    _, b_exp = _run_engine(params, c_exp)

    for a, b in ((b_pol.Q_eng, b_exp.Q_eng), (b_pol.Q_sci, b_exp.Q_sci)):
        if math.isnan(a) or math.isnan(b):
            assert math.isnan(a) and math.isnan(b)
        else:
            assert a == b


# ---------------------------------------------------------------------------
# Abstraction sanity — the layer must not be a silent no-op
# ---------------------------------------------------------------------------

def test_experimental_defaults_differ_from_polaris_locked():
    """Without equalizing overrides, Experimental resolves a distinct handoff state."""
    c_pol = effective_constants(POLARIS)
    c_exp = effective_constants(EXPERIMENTAL)
    assert c_pol != c_exp
    # The exposed constants are exactly the three the task unlocks.
    assert set(EXPERIMENTAL.exposed_constants) == {"eta_DEC", "E_cap", "r_w"}
    assert not POLARIS.exposed_constants
    # T_preheat stays locked in BOTH profiles.
    assert "T_preheat" not in EXPERIMENTAL.exposed_constants
    assert c_pol["T_preheat"] == c_exp["T_preheat"]


def test_effective_constants_resolves_all_keys():
    for profile in (POLARIS, EXPERIMENTAL):
        resolved = effective_constants(profile)
        assert set(resolved) == set(CONSTANT_KEYS)
        assert all(math.isfinite(v) for v in resolved.values())


def test_effective_constants_rejects_unknown_override():
    import pytest

    with pytest.raises(KeyError):
        effective_constants(EXPERIMENTAL, overrides={"not_a_constant": 1.0})


# ---------------------------------------------------------------------------
# Profile-keyed envelope validation (requirement: real step, not just UI bounds)
# ---------------------------------------------------------------------------

# t_hold has headroom under the *current* Pydantic bound (le = HELION_T_HOLD_MAX
# = 0.1 s) while sitting beyond the Polaris envelope (hi = 6×10⁻⁵ s). This lets the
# envelope check be exercised now, before the Pydantic-widening phase lands.
_BEYOND_ENVELOPE_T_HOLD = 1.0e-4  # s — valid Pydantic-wise, beyond Polaris envelope


def test_polaris_rejects_out_of_envelope_value_strict():
    import pytest

    # t_hold above the τ_E-bounded Polaris ceiling is valid Pydantic-wise but
    # out of the Polaris envelope — must be rejected, never silently accepted.
    params = SinglePulseParams(compression_hold=_BEYOND_ENVELOPE_T_HOLD)
    with pytest.raises(EnvelopeViolation):
        validate_against_profile(POLARIS, params, strict=True)


def test_polaris_accepts_in_envelope_value():
    params = SinglePulseParams(compression_hold=cfg.HELION_T_HOLD_NOMINAL)
    assert validate_against_profile(POLARIS, params, strict=True) == []


def test_experimental_flags_beyond_envelope_without_raising():
    params = SinglePulseParams(compression_hold=_BEYOND_ENVELOPE_T_HOLD)
    msgs = validate_against_profile(EXPERIMENTAL, params, strict=False)
    assert any("beyond published envelope" in m for m in msgs)


def test_experimental_in_envelope_is_clean():
    params = SinglePulseParams(compression_hold=cfg.HELION_T_HOLD_NOMINAL)
    assert validate_against_profile(EXPERIMENTAL, params, strict=False) == []


def test_get_profile_roundtrip():
    assert get_profile("polaris") is POLARIS
    assert get_profile("experimental") is EXPERIMENTAL


# ---------------------------------------------------------------------------
# Atomic-pairing proof: the widened Pydantic floor and the strict Polaris
# guardrail land together. A value between the Polaris ceiling (15 T) and the
# Experimental ceiling (30 T) is constructible ONLY because the floor dropped —
# and the default-Polaris orchestrator path must still reject it.
# ---------------------------------------------------------------------------

# Midway between Polaris and Experimental magnet ceilings: needs the widened floor.
_BEYOND_POLARIS_B_W = 0.5 * (cfg.HELION_POLARIS_B_W_PEAK_HI + cfg.HELION_EXP_B_W_PEAK_HI)


def test_widened_floor_allows_construction_beyond_polaris():
    """The Pydantic floor widened: an Experimental-class value is constructible."""
    params = SinglePulseParams(magnet_strength=_BEYOND_POLARIS_B_W)
    assert params.magnet_strength == _BEYOND_POLARIS_B_W
    assert _BEYOND_POLARIS_B_W > cfg.HELION_POLARIS_B_W_PEAK_HI


def test_programmatic_out_of_envelope_polaris_run_raises():
    """Bypassing UI bounds: a default-Polaris run rejects the out-of-envelope value."""
    import pytest

    from sim_runner import run_mode_a

    params = SinglePulseParams(magnet_strength=_BEYOND_POLARIS_B_W, n_points=80)
    with pytest.raises(EnvelopeViolation):
        run_mode_a(params)  # default profile = POLARIS, strict guardrail


def test_programmatic_out_of_envelope_experimental_run_warns_not_raises():
    """The same value under Experimental runs and surfaces a beyond-envelope warning."""
    from sim_runner import run_mode_a

    params = SinglePulseParams(magnet_strength=_BEYOND_POLARIS_B_W, n_points=80)
    result = run_mode_a(params, profile=EXPERIMENTAL)
    assert result.success, result.message
    assert any("beyond published envelope" in m for m in result.envelope_warnings)
