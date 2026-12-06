"""Honesty-regression coverage for the Orion-Class Projection mode.

Extends the six standing framing/honesty guards (mirrored from
tests/helion/test_exploration_framing.py) to the new, separate Orion mode:

  Mode-specific guards (EXTENDED here for Orion):
    • Q_eng never crosses 1 across the full Orion envelope (both size interps,
      η_direct at ceiling, T_i/T_e at bound).                          → test 1
    • Section prose is conditional and never claims Q_eng ≥ 1.         → test 5
    • Every ESTIMATED/INFERRED device constant carries a disclaimer.   → test 6
    • Timeline-slip + co-founder honesty note is present.             → test 7

  Generic engine guards (already profile-agnostic — CONFIRMED for Orion):
    • Single engine: Orion equalized to Polaris constants ⇒ identical output. → test 2
    • f_rep (L2) never enters per-pulse Q_eng.                         → test 3
    • Q_eng ≡ E_recovered / E_cap exactly.                            → test 4

  Plus: Orion is a distinct labeled mode (not "Hypothetical"); the size toggle
  exposes both interpretations.                                       → tests 8, 9
"""

from __future__ import annotations

import numpy as np

import config as cfg
from helion_modes import (
    ORION_LINEAR_2X,
    ORION_SIZE_INTERPRETATIONS,
    ORION_VOLUME_2X,
    POLARIS,
    effective_constants,
)
from sim_runner import cycle_budget_for, nominal_single_pulse_params, run_mode_a
from ui import helion_panel as hp
from ui import helion_sections as hs

_ORION_PROFILES = (ORION_LINEAR_2X, ORION_VOLUME_2X)
_NET_GAIN_LINE = 1.0
_MACHINE_EPS = 1e-12


def _orion_budget(profile, *, eta: float, ratio: float, f_rep: float = 1.0):
    r = run_mode_a(
        nominal_single_pulse_params().model_copy(update={"n_points": 100}),
        profile=profile,
        tie_te_mode="held",
        lever_overrides={"eta_recover": eta, "ti_te_ratio": ratio, "f_rep": f_rep},
    )
    return cycle_budget_for(r)


def _orion_q_eng(profile, *, eta: float, ratio: float, f_rep: float = 1.0) -> float:
    return _orion_budget(profile, eta=eta, ratio=ratio, f_rep=f_rep).Q_eng


# --- Test 1 — Q_eng max across the full Orion envelope stays strictly < 1 ---
def test_orion_q_eng_max_across_envelope_is_below_one() -> None:
    eta_hi = cfg.HELION_HYP_ETA_DEC_HI          # η_direct ceiling (NOT extended for Orion)
    ratio_hi = cfg.HELION_HYP_TI_TE_RATIO_HI    # T_i/T_e upper bound
    global_max = 0.0
    q_sci_max = 0.0
    for prof in _ORION_PROFILES:
        for eta in (cfg.HELION_HYP_ETA_DEC_LO, eta_hi):
            for ratio in (cfg.HELION_HYP_TI_TE_RATIO_LO, ratio_hi):
                b = _orion_budget(prof, eta=eta, ratio=ratio)
                global_max = max(global_max, b.Q_eng)
                q_sci_max = max(q_sci_max, b.Q_sci)
    # Invariant B/control: Orion envelope Q_eng < 1 (η_circuit = 0 on this axis).
    assert global_max < _NET_GAIN_LINE, (
        f"Orion envelope Q_eng max {global_max:.4g} reached the net-gain line — "
        "must never be presented as achievable/expected."
    )
    # Invariant A (HARD): plasma-axis fusion gain stays negligible everywhere.
    assert q_sci_max < _NET_GAIN_LINE, (
        f"Orion envelope Q_sci max {q_sci_max:.4g} reached 1 — fusion gain is not "
        "achievable on the plasma axis (this would be a bug)."
    )


# --- Test 2 — single engine: Orion equalized to Polaris constants ⇒ identical ---
def test_orion_reduces_to_polaris_engine_when_constants_equalized() -> None:
    """Orion is the SAME engine, different §2d config: override its scaled r_w/E_cap
    back to Polaris values and the state output must match Polaris bit-for-bit."""
    p = nominal_single_pulse_params()
    polaris = run_mode_a(p, profile=POLARIS)
    equalized = run_mode_a(
        p, profile=ORION_LINEAR_2X,
        constant_overrides=effective_constants(POLARIS),
    )
    np.testing.assert_array_equal(polaris.t, equalized.t)
    np.testing.assert_array_equal(polaris.y, equalized.y)  # bit-for-bit, no tolerance


# --- Test 3 — f_rep (L2) never touches per-pulse Q_eng (Orion) ---
def test_orion_single_pulse_q_eng_invariant_to_f_rep() -> None:
    q_lo = _orion_q_eng(ORION_VOLUME_2X, eta=0.85, ratio=10.0, f_rep=cfg.HELION_HYP_F_REP_LO)
    q_hi = _orion_q_eng(ORION_VOLUME_2X, eta=0.85, ratio=10.0, f_rep=cfg.F_REP_CEILING_HZ)
    assert q_lo == q_hi, f"f_rep leaked into per-pulse Orion Q_eng: {q_lo} vs {q_hi}"


# --- Test 4 — Q_eng ≡ E_recovered / E_cap exactly (Orion) ---
def test_orion_energy_balance_identity_is_exact() -> None:
    r = run_mode_a(
        nominal_single_pulse_params(),
        profile=ORION_LINEAR_2X,
        tie_te_mode="held",
        lever_overrides={"eta_recover": cfg.HELION_HYP_ETA_DEC_HI, "ti_te_ratio": 10.0},
    )
    b = cycle_budget_for(r)
    assert abs(b.E_recovered / b.E_cap - b.Q_eng) <= _MACHINE_EPS * max(abs(b.Q_eng), 1.0)


# --- Test 5 — section prose is conditional and never claims Q_eng ≥ 1 ---
def test_orion_prose_is_conditional_and_never_claims_q_eng_ge_1() -> None:
    text = " ".join([
        hs.ORION_SECTION_DISCLAIMER,
        hs.ORION_ESTIMATED_CONSTANTS_DISCLAIMER,
        hs.ORION_TIMELINE_DISCLAIMER,
        hs.ORION_HONEST_FINDING_MD,
    ])
    low = text.lower()
    # conditional / non-claiming framing present
    assert "if" in low
    assert "not presented as achievable" in low or "neither confirmed nor expected" in low
    assert "far below" in low
    # never asserts a net-gain crossing
    forbidden = [
        "q_eng >= 1", "q_eng ≥ 1", "net gain achieved", "reaches net energy",
        "achieves net", "net energy is confirmed", "will reach unity", "crosses unity",
        "net electricity is confirmed", "net electricity achieved",
        # Phase 4: never frame the gain axis as fusion gain — it is engineering recovery.
        "fusion gain", "net fusion",
    ]
    for phrase in forbidden:
        assert phrase not in low, f"Orion prose must not claim net gain: {phrase!r}"


# --- Test 6 — every ESTIMATED/INFERRED constant carries a disclaimer ---
def test_orion_estimated_inferred_constants_are_disclaimed() -> None:
    low = hs.ORION_ESTIMATED_CONSTANTS_DISCLAIMER.lower()
    assert "not" in low and "helion-published" in low         # explicit "not Helion-published"
    # radius / aspect ratio + capacitor energy → ESTIMATED
    assert "radius" in low and "estimated" in low
    assert "e_cap" in low or "capacitor" in low
    # field + cadence → INFERRED
    assert "inferred" in low
    assert "15 t" in low or "≥15 t" in low
    assert "1 hz" in low or "cadence" in low


# --- Test 7 — timeline slip + co-founder honesty note present ---
def test_orion_timeline_slip_and_cofounder_disclaimer_present() -> None:
    low = hs.ORION_TIMELINE_DISCLAIMER.lower()
    assert "2024" in low                       # the missed net-electricity target
    assert "co-founder" in low or "cofounder" in low
    assert "physics" in low
    assert "unproven" in low or "does not assert" in low


# --- Test 8 — Orion is a distinct labeled mode (NOT "Hypothetical") ---
def test_orion_is_a_distinct_labeled_mode() -> None:
    import ui.helion_sections as hs

    assert hs._HYP_SUB_ORION == "Orion"
    assert hs._HYP_SUB_ORION in hs._HYP_SUBMODES
    assert "hypothetical" not in hs._HYP_SUB_ORION.lower()
    assert hs._HYP_SUB_ORION != hs._HYP_SUB_HYPOTHETICAL
    assert hp._VIEW_HYP_ORION == "Hypothetical / Orion"
    assert hp._VIEW_HYP_ORION in hp._VIEWS


# --- Test 9 — size toggle exposes both interpretations (not hidden in config) ---
def test_orion_size_toggle_exposes_both_interpretations() -> None:
    keys = set(ORION_SIZE_INTERPRETATIONS)
    assert keys == {"linear_2x", "volume_2x"}
    assert set(hs._ORION_PROFILE_BY_SIZE) == keys
    c_lin = effective_constants(ORION_LINEAR_2X)
    c_vol = effective_constants(ORION_VOLUME_2X)
    assert c_lin["r_w"] != c_vol["r_w"]        # distinct geometry per interpretation
    assert c_lin["E_cap"] != c_vol["E_cap"]    # distinct capacitor scaling
