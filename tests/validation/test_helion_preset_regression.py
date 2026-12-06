# LEGACY — frozen helion/ package (pre-FaithfulHelionSpec). Authoritative gates: tests/helion/
# tests/validation/test_helion_preset_regression.py
# Pytest suite for the six Helion physics invariant checks across all five presets.
#
# Every test raises a loud AssertionError on failure — no silent passes.
# Run via:
#   pytest tests/validation/test_helion_preset_regression.py -v
#   pytest tests/validation/test_helion_preset_regression.py -v --tb=short
#
# Each check is a separate pytest parametrized case so failures point to exactly
# which preset × invariant broke.

from __future__ import annotations

import math
import os
import sys

import pytest

pytestmark = pytest.mark.legacy_helion

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from helion.app.presets import HELION_PRESETS
from helion.validation.physics_regression import run_preset_regression


# ── Collect all (preset_key, check_dict) pairs at import time ────────────────
# This ensures parametrize IDs are stable and errors are visible without running
# collection itself (which also runs the ODE solves).

def _collect_all_checks() -> list[tuple[str, str, dict]]:
    """Return [(preset_key, check_name, check_dict), ...] for all presets."""
    rows: list[tuple[str, str, dict]] = []
    for preset_key, preset in HELION_PRESETS.items():
        checks = run_preset_regression(preset_key, preset.values)
        for c in checks:
            rows.append((preset_key, c["name"], c))
    return rows


_ALL_CHECKS = _collect_all_checks()

# ── Parametrized IDs — "preset::check_name" (truncated for readability) ──────
_IDS = [
    f"{preset_key}::{name[:60]}"
    for preset_key, name, _ in _ALL_CHECKS
]


@pytest.mark.parametrize("preset_key,check_name,check", _ALL_CHECKS, ids=_IDS)
def test_helion_physics_invariant(preset_key: str, check_name: str, check: dict) -> None:
    """
    Fail loudly if any physics invariant is violated for a Helion preset.

    Each parametrized case maps to one (preset, invariant) pair. On failure the
    AssertionError message includes:
      - which preset and check failed
      - what was expected vs. what was computed
      - the full diagnostic breakdown (energy terms, ratio values, etc.)

    See helion/validation/physics_regression.py for invariant definitions and
    physical justification.
    """
    if check_name.endswith("[SKIPPED]") or "SKIPPED" in check.get("message", ""):
        # Conditional check whose trigger condition was not met — always passes.
        pytest.skip(reason=check.get("message", "condition not met"))

    assert check["passed"], (
        f"\n"
        f"  Preset  : {preset_key}\n"
        f"  Check   : {check_name}\n"
        f"  Group   : {check['group']}\n"
        f"  Expected: {check['expected']}\n"
        f"  Actual  : {check['actual']}\n"
        f"  Unit    : {check['unit']}\n"
        f"  Detail  : {check['message']}\n"
    )
