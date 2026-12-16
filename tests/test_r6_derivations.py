"""R6 — live K_XE/K_SM worth targets + equations-guide calibration chips.

The former string-presence tests of DERIVATIONS.md / README were replaced in Phase F by the
behavioural register reconciliation in ``tests/test_phase_f_derivations.py``.
"""

from __future__ import annotations

from pathlib import Path

from config import K_SM, K_XE, RHO_SM_EQ_TARGET, RHO_XE_EQ_TARGET
from ui.equations_guide import CALIBRATION_CHIPS

REPO = Path(__file__).resolve().parent.parent
DERIVATIONS = REPO / "DERIVATIONS.md"


def test_derivations_matches_live_k_worth_targets() -> None:
    """DERIVATIONS.md targets must match the vault that defines K_XE / K_SM."""
    assert abs(RHO_XE_EQ_TARGET * 1e5 - (-2500.0)) < 1e-9
    assert abs(RHO_SM_EQ_TARGET * 1e5 - (-700.0)) < 1e-9
    assert abs(K_XE - 1.307292e-17) / 1.307292e-17 < 1e-4
    assert abs(K_SM - 2.539823e-19) / 2.539823e-19 < 1e-4
    text = DERIVATIONS.read_text(encoding="utf-8")
    assert "−2500 pcm" in text or "-2500 pcm" in text
    assert "−700 pcm" in text or "-700 pcm" in text


def test_equations_guide_discloses_k_xe_k_sm() -> None:
    """R6.2 — a reader of the app sees K_XE / K_SM without opening the repo."""
    xe = CALIBRATION_CHIPS["I.1.5a-c"]
    sm = CALIBRATION_CHIPS["I.1.6a-c"]
    msr = CALIBRATION_CHIPS["[M-9a-c]"]
    assert any("K_XE" in c and "2500" in c for c in xe)
    assert any("K_SM" in c and "700" in c for c in sm)
    assert any("K_XE" in c for c in msr)
    # Helion / Tokamak peaking chips present for register coverage.
    assert "CALIBRATED" in CALIBRATION_CHIPS["[H-11]"][0]
    # f_prof is consumed by fusion power [T-7] (not the [T-2] temperature relation); q95 floor is [T-5].
    assert "f_prof" in CALIBRATION_CHIPS["[T-7]"][0]
    assert "[T-2]" not in CALIBRATION_CHIPS
    assert "Q95_MIN_TOK" in CALIBRATION_CHIPS["[T-5]"][0]
