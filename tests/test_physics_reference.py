# tests/test_physics_reference.py — Phase 8: SPEC reference constants & phase validations.

"""Consolidated reference-value checks against SPEC.md summary and phase boxes."""

import numpy as np
import pytest

from config import (
    BETA_TOTAL,
    LAMBDA_PROMPT,
    RHO_SM_EQ_TARGET,
    RHO_XE_EQ_TARGET,
    T_FUEL_REF,
    pcm,
)
from physics import constants as PC
from models.pwr import efficiency, kinetics, samarium, xenon


# --- Config / SPEC constants ---

def test_config_beta_total_matches_spec():
    assert BETA_TOTAL == pytest.approx(0.006502, rel=1e-6)
    assert PC.beta_eff == pytest.approx(0.0065, rel=1e-3)


def test_config_prompt_generation_time():
    assert LAMBDA_PROMPT == pytest.approx(PC.prompt_neutron_lifetime_s, rel=1e-9)


# --- Phase 1 PWR ---

def test_xe_equilibrium_pcm_target():
    phi = 3.0e13
    Xe = xenon.xenon_equilibrium(phi)
    rho = xenon.xenon_reactivity(Xe)
    assert pcm(rho) == pytest.approx(pcm(RHO_XE_EQ_TARGET), rel=0.05)


def test_sm_equilibrium_pcm_target():
    Sm = samarium.samarium_equilibrium()
    rho = samarium.samarium_reactivity(Sm)
    assert pcm(rho) == pytest.approx(pcm(RHO_SM_EQ_TARGET), rel=0.05)


def test_doppler_pcm_per_degree():
    """α_D from physics.constants (design baseline)."""
    rho = kinetics.doppler_feedback(T_FUEL_REF + 10.0)
    assert pcm(rho) == pytest.approx(PC.alpha_D_pcm_per_C * 10.0, rel=0.1)



# --- Phase 8 documentation data ---

def test_physics_docs_catalog_complete():
    from ui.physics_docs import ASSUMPTIONS, EQUATIONS, VALIDITY_ROWS
    assert len(ASSUMPTIONS) == 15
    assert len(VALIDITY_ROWS) >= 18
    assert len(EQUATIONS) >= 18


def test_csv_export_roundtrip():
    from ui.export_csv import timeseries_to_csv
    data = {"t_days": [0.0, 1.0], "B": [1200.0, 1100.0]}
    csv_text = timeseries_to_csv(data, ["B"])
    assert "t_days" in csv_text
    assert "1200" in csv_text
