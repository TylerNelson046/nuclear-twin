# tests/test_msr_lifetime.py — MSR Steps M8-M10 gates: long-scale, thorium, BOP/safety.
# Spec ref: MSRSpec.md [M-10]..[M-21]; anchors A7/A8/A9/A10; invariants INV-M4/INV-M6/INV-M8.

import numpy as np
import pytest

import config as c
from physics.msr import capacity, fuel_cycle, materials, safety, samarium
from solvers import msr_long as ml

ENRICHED = c.MSR_FUEL_CYCLE_ENRICHED_U
THORIUM = c.MSR_FUEL_CYCLE_THORIUM


# ---------- Step M8: online refueling, no outage, high CF (A7, INV-M6) ----------

def test_no_refueling_outage_high_cf_A7():
    """A7/INV-M6: MSR CF is high (no refueling outage — only maintenance windows)."""
    # 30 yr with a couple of ~14-day graphite-replacement windows only
    lt = ml.run_msr_long(years=30.0, fuel_cycle_name=ENRICHED)
    n_repl = len(lt["graphite_replacements"])
    maintenance_days = n_repl * 14.0
    cf = capacity.capacity_factor_from_downtime(maintenance_days, 30.0 * 365.25)
    assert cf > 0.9
    # burnup accumulates smoothly (monotone, no reset cliff)
    bu = lt["BU"]
    assert np.all(np.diff(bu) >= -1e-9)


def test_samarium_stable_no_removal_at_zero_flux_INV_M4():
    """INV-M4: with φ=0 and no processing, Sm cannot decrease (stable)."""
    _, dSm = samarium.promethium_samarium_bateman(Pm=1e17, Sm=1e16, phi=0.0)
    assert dSm >= 0.0


# ---------- Step M9: graphite replacement + aging (A8) ----------

def test_graphite_replacement_fires_A8():
    """A8: graphite replacement events fire when fast fluence hits the limit."""
    lt = ml.run_msr_long(years=30.0, fuel_cycle_name=ENRICHED)
    assert len(lt["graphite_replacements"]) >= 1
    # fluence sawtooths: resets keep it at/under the limit
    assert np.max(lt["phi_graph"]) <= c.PHI_GRAPH_LIMIT_MSR * 1.01
    # remaining-life fraction stays in [0,1]
    assert lt["graphite_life_frac"].min() >= 0.0 and lt["graphite_life_frac"].max() <= 1.0


def test_vessel_fluence_monotone():
    """[M-14]: vessel fluence accumulates monotonically; DBTT shift grows."""
    lt = ml.run_msr_long(years=30.0, fuel_cycle_name=ENRICHED)
    pv = lt["phi_vessel"]
    assert np.all(np.diff(pv) >= -1e-6)
    assert materials.vessel_dbtt_shift(pv[-1]) > materials.vessel_dbtt_shift(pv[0])


# ---------- Step M9b: thorium breeding (A9, A10, INV-M8) ----------

def test_enriched_leaves_thorium_inert_INV_M8():
    """INV-M8: ENRICHED_U leaves the breeding chain (idx 5-7) at zero throughout."""
    lt = ml.run_msr_long(years=10.0, fuel_cycle_name=ENRICHED)
    assert np.allclose(lt["N_Th"], 0.0)
    assert np.allclose(lt["N_Pa"], 0.0)
    assert np.allclose(lt["N_U3"], 0.0)
    assert np.allclose(lt["breeding_ratio"], 0.0)


def test_thorium_breeding_ratio_in_band_A9():
    """A9: thorium breeding ratio sits in the design band (~1.0-1.06) with Pa removed."""
    lt = ml.run_msr_long(years=10.0, fuel_cycle_name=THORIUM)
    cr = lt["breeding_ratio"]
    assert np.all(cr > 0.0)
    assert 0.9 <= float(np.mean(cr)) <= 1.15


def test_protactinium_reserve_builds_after_shutdown_A10():
    """A10: after φ→0, Pa-233 keeps decaying to U-233 for weeks (27-d lag reserve)."""
    from scipy.integrate import solve_ivp
    # start with some Pa-233 and U-233, set flux to zero (shutdown)
    N_Th0 = 1e20
    N_Pa0 = 5e17
    N_U30 = c.N_U233_0_MSR
    y0 = [N_Th0, N_Pa0, N_U30]

    def rhs(t, y):
        return list(fuel_cycle.breeding_chain_derivatives(y[0], y[1], y[2], phi=0.0))

    sol = solve_ivp(rhs, (0.0, 60 * 86400.0), y0, method="Radau", rtol=1e-6, atol=1e-3)
    assert sol.success
    N_U3 = sol.y[2]
    # U-233 rises after shutdown (Pa decays into it); Pa falls
    assert N_U3[-1] > N_U3[0]
    assert sol.y[1][-1] < N_Pa0


def test_thorium_u233_kinetics_faster_A11():
    """A11: U-233 delayed fraction is ~40% of U-235 (faster kinetics)."""
    assert c.BETA_TOTAL_U233 / c.BETA_TOTAL == pytest.approx(0.406, abs=0.03)


# ---------- Step M10: BOP & safety ----------

def test_drain_tank_decay_heat_reuses_ans51():
    """[M-16c]: post-drain decay-heat reuses the ANS-5.1 correlation; positive & decreasing."""
    p10 = safety.decay_heat_after_drain(10.0)
    p3600 = safety.decay_heat_after_drain(3600.0)
    assert p10 > p3600 > 0.0
    # fraction at ~1 s is a few percent of rated
    assert 0.02 < safety.decay_heat_fraction_after_drain(1.0) < 0.15


def test_freeze_plug_triggers_on_overheat():
    """[M-16a]: freeze plug melts when it reaches the melt temperature."""
    assert not safety.freeze_plug_melted(c.T_FREEZE_PLUG_MELT_MSR - 50.0)
    assert safety.freeze_plug_melted(c.T_FREEZE_PLUG_MELT_MSR + 10.0)


def test_net_electric_power_uses_user_eta():
    """[M-15]: net electric = η_thermal × thermal (user-supplied η)."""
    from physics.msr import efficiency
    assert efficiency.net_electric_power(8e6, 0.44) == pytest.approx(3.52e6)
