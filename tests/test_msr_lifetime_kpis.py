# tests/test_msr_lifetime_kpis.py — Fix 2 gates: lifetime KPI wiring.
# Cumulative burnup must integrate thermal power × capacity factor × time (GWd/tU), and Vessel
# ΔDBTT must follow the fluence-based embrittlement correlation over the existing vessel-fluence
# series. Both must be nonzero and monotonically increasing over a 30-yr run. Spec [M-11],[M-14],[M-17].

import numpy as np
import pytest

import config as c
from physics.msr import capacity, materials
from solvers import msr_long as ml
from ui import msr_dashboard as d

ENRICHED = c.MSR_FUEL_CYCLE_ENRICHED_U
THORIUM = c.MSR_FUEL_CYCLE_THORIUM
TOL = 1e-9


@pytest.mark.parametrize("fuel_cycle", [ENRICHED, THORIUM])
def test_effective_burnup_nonzero_and_monotonic(fuel_cycle):
    """Cumulative burnup (capacity-factor-weighted) is nonzero and monotonically increasing."""
    lt = ml.run_msr_long(years=30.0, fuel_cycle_name=fuel_cycle)
    bu = lt["BU_effective"]
    assert bu[-1] > 0.0                                   # nonzero (not a placeholder)
    assert np.all(np.diff(bu) >= -TOL)                    # monotonically increasing
    # capacity factor genuinely reduces it below the full-power integral
    assert np.all(bu <= lt["BU"] + TOL)
    assert bu[-1] < lt["BU"][-1]                          # at least one outage occurred → CF < 1


@pytest.mark.parametrize("fuel_cycle", [ENRICHED, THORIUM])
def test_effective_burnup_equals_power_times_cf_times_time(fuel_cycle):
    """BU_effective(t) == (P_th/M_HM) × CF(t) × t — i.e. ∫ P·CF dt in MWd/tU. [M-11],[M-17]"""
    lt = ml.run_msr_long(years=30.0, fuel_cycle_name=fuel_cycle)
    p_mw = c.P_RATED_MSR_TH / 1e6
    days = lt["years"] * 365.25
    expected = (p_mw / c.M_HM_MSR) * lt["capacity_factor"] * days   # MWd/tU
    assert np.allclose(lt["BU_effective"], expected, rtol=1e-6, atol=1e-6)


def test_capacity_factor_in_band_and_high():
    """CF stays in (0,1] and lands near the MSR target (no refueling outage). [M-17]"""
    lt = ml.run_msr_long(years=30.0, fuel_cycle_name=ENRICHED)
    cf = lt["capacity_factor"]
    assert np.all(cf > 0.0) and np.all(cf <= 1.0 + TOL)
    assert cf[-1] > 0.9                                    # high CF: only maintenance windows


@pytest.mark.parametrize("fuel_cycle", [ENRICHED, THORIUM])
def test_vessel_dbtt_nonzero_and_monotonic(fuel_cycle):
    """Vessel ΔDBTT follows the fluence correlation over the vessel-fluence series; grows monotonically."""
    lt = ml.run_msr_long(years=30.0, fuel_cycle_name=fuel_cycle)
    dbtt = np.array([materials.vessel_dbtt_shift(p) for p in lt["phi_vessel"]])
    assert dbtt[-1] > 0.0                                  # nonzero at end of life
    assert np.all(np.diff(dbtt) >= -1e-6)                  # monotonically increasing
    # it is the fluence-based correlation, not a constant: ΔDBTT = coeff·(Φ/1e21)^0.5
    expected_end = c.MSR_DBTT_COEFF_C_PER_E21 * (lt["phi_vessel"][-1] / 1e21) ** 0.5
    assert dbtt[-1] == pytest.approx(expected_end, rel=1e-9)


def test_dbtt_coeff_sourced_from_config():
    """The embrittlement coefficient comes from config (not a hardcoded literal). [M-14]"""
    phi = 4.0e21
    assert materials.vessel_dbtt_shift(phi) == pytest.approx(
        c.MSR_DBTT_COEFF_C_PER_E21 * (phi / 1e21) ** 0.5, rel=1e-12
    )


def test_capacity_factor_series_monotone_operating_time():
    """Ramped-outage model ⇒ operating time (∝ BU_effective) never decreases across replacements."""
    years = np.linspace(0.0, 30.0, 361)
    replacements = [6.0, 12.0, 18.0, 24.0]                 # 4 outages
    cf = capacity.capacity_factor_series(years, replacements, c.MSR_GRAPHITE_REPLACE_DAYS)
    operating_days = cf * years * 365.25                   # ∝ BU_effective
    assert np.all(np.diff(operating_days) >= -1e-6)


# ---------- Prompt 6: Compare-Both lifetime KPI de-duplication ----------

def test_aging_kpis_are_fuel_agnostic():
    """Aging KPIs (CF, graphite life, ΔDBTT, corrosion) are identical for both cycles at
    constant power — justifying the single shared block in the Compare-Both lifetime view."""
    lt_u = ml.run_msr_long(years=30.0, fuel_cycle_name=ENRICHED)
    lt_th = ml.run_msr_long(years=30.0, fuel_cycle_name=THORIUM)
    for py in (5.0, 15.0, 25.0):
        vals_u = [card.value for card in d._lifetime_aging_cards(lt_u, py)]
        vals_th = [card.value for card in d._lifetime_aging_cards(lt_th, py)]
        # Identical to machine precision (the ~1e-14 residual is adaptive-solver step noise from
        # thorium's extra breeding-chain states, not a physical difference) → safe to render once.
        assert vals_u == pytest.approx(vals_th, rel=1e-9, abs=1e-9)


def test_breeding_is_the_only_cycle_specific_lifetime_tile():
    """The single-cycle strip differs between cycles ONLY by the breeding-ratio tile."""
    lt_u = ml.run_msr_long(years=10.0, fuel_cycle_name=ENRICHED)
    lt_th = ml.run_msr_long(years=10.0, fuel_cycle_name=THORIUM)
    labels_u = [card.label for card in d._lifetime_kpi_cards(lt_u, plant_year=5.0, fuel_cycle=ENRICHED)]
    labels_th = [card.label for card in d._lifetime_kpi_cards(lt_th, plant_year=5.0, fuel_cycle=THORIUM)]
    assert "Breeding ratio" not in labels_u                # enriched: no breeding tile
    assert labels_th == labels_u + ["Breeding ratio"]      # thorium adds exactly one tile
