# tests/test_efficiency.py — Rankine / η_SG efficiency (Eq I.2.5).

import pytest

from config import ETA_GENERATOR, ETA_SG_INIT, ETA_TURBINE, T_COLD, T_HOT
from models.pwr import efficiency as eff


def test_carnot_efficiency_uses_kelvin():
    """Eq I.2.5a: Carnot term uses T_hot, T_cold in Kelvin."""
    eta_c = eff.carnot_efficiency(T_HOT, T_COLD)
    expected = 1.0 - T_COLD / T_HOT
    assert eta_c == pytest.approx(expected, rel=1e-6)
    assert 0.40 < eta_c < 0.50


def test_plant_mwe_at_rated_matches_dialed_efficiency():
    """Eq I.2.5b/c: rated power, rated flow, BOL → P_th × η_dialed (live plant_electrical_mwe)."""
    from config import P_RATED_TH
    mwe = eff.plant_electrical_mwe(1.0, 1.0, 0.0, 0.33)
    assert mwe == pytest.approx(0.33 * float(P_RATED_TH) / 1e6, rel=1e-9)


def test_flow_derate_reduces_effective_eta():
    """Eq I.2.5c: reduced flow lowers η_SG contribution (factor flow_frac**0.3)."""
    full = eff.plant_electrical_mwe(1.0, 1.0, 0.0, 0.33)
    low = eff.plant_electrical_mwe(1.0, 0.95, 0.0, 0.33)
    assert low < full
    assert low / full == pytest.approx(0.95 ** 0.3, rel=1e-9)


def test_sg_decay_rate_negative():
    """Eq I.4.2a: dη_SG/dt = -k_SG * η_SG < 0."""
    from config import K_SG_DECAY_PER_S
    assert -K_SG_DECAY_PER_S * ETA_SG_INIT < 0.0
