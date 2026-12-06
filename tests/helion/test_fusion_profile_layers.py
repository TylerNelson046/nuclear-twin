"""Gap 1: raw [H-13] vs Step 10 calibrated fusion power layers."""

from __future__ import annotations

import pytest

import config as cfg
from physics.helion.fusion_power import fusion_power_density

_N_D = 5.0e21
_N_HE3 = 5.0e21
_T_I = 10.0


def test_raw_and_calibrated_differ_by_profile_factor_only() -> None:
    raw = fusion_power_density(_N_D, _N_HE3, 0.0, _T_I, calibrated=False)
    cal = fusion_power_density(_N_D, _N_HE3, 0.0, _T_I, calibrated=True)
    pf = cfg.HELION_PROFILE_FUSION
    assert cal.P_total == pytest.approx(raw.P_total * pf, rel=1e-12)
    assert cal.P_charged == pytest.approx(raw.P_charged * pf, rel=1e-12)
    assert cal.P_neutron == pytest.approx(raw.P_neutron * pf, rel=1e-12)


def test_raw_branch_sum_unchanged_by_calibration_flag() -> None:
    """Branch structure is identical; only scale changes."""
    raw = fusion_power_density(_N_D, _N_HE3, 0.0, _T_I, calibrated=False)
    cal = fusion_power_density(_N_D, _N_HE3, 0.0, _T_I, calibrated=True)
    pf = cfg.HELION_PROFILE_FUSION
    assert cal.P_dhe3 == pytest.approx(raw.P_dhe3 * pf, rel=1e-12)
    assert cal.P_ddn == pytest.approx(raw.P_ddn * pf, rel=1e-12)
