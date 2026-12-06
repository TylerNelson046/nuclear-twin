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


def test_actual_efficiency_initial_near_33_percent():
    """Phase 3 reference: η_actual_initial ≈ 0.33."""
    eta = eff.actual_efficiency(ETA_SG_INIT)
    assert 0.30 < eta < 0.36


def test_electrical_power_scales_with_thermal():
    """Eq I.2.5b: P_elec = P_th * η_actual(η_SG)."""
    P_th = 3400e6
    eta = eff.actual_efficiency(ETA_SG_INIT)
    P_e = eff.electrical_power(P_th, eta_SG=ETA_SG_INIT)
    assert P_e == pytest.approx(P_th * eta, rel=1e-9)


def test_flow_derate_reduces_effective_eta():
    """Eq I.2.5c: reduced flow lowers η_SG contribution."""
    eta_full = eff.actual_efficiency(ETA_SG_INIT, mdot_frac=1.0)
    eta_low = eff.actual_efficiency(ETA_SG_INIT, mdot_frac=0.95)
    assert eta_low < eta_full


def test_sg_decay_rate_negative():
    """Eq I.4.2a: dη_SG/dt = -k_SG * η_SG < 0."""
    from config import K_SG_DECAY_PER_S
    assert -K_SG_DECAY_PER_S * ETA_SG_INIT < 0.0
