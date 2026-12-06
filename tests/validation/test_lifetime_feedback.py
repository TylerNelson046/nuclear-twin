# LEGACY — frozen helion/ package (pre-FaithfulHelionSpec). Authoritative gates: tests/helion/
# tests/validation/test_lifetime_feedback.py — audit findings 3 & 4 regression cover.
#
# Finding 3: Z_eff / τ_E degradation (Eq II.2.7) must feed back into the lifetime
#            fuel-burn and dpa rates — the lifetime ODE rates become dpa-dependent.
# Finding 4: helion.core.pulse_solver.run_n_pulses must be a working, time-resolved
#            N-pulse integrator (no longer a NotImplementedError stub).

from __future__ import annotations

import numpy as np
import pytest

pytestmark = pytest.mark.legacy_helion

import helion.modes.lifetime as lifetime
from helion.core.pulse_solver import run_n_pulses
from helion.core.lifetime_solver import _lifetime_rhs, LONG_IDX_DPA, LONG_STATE_LEN
from helion.physics.materials import effective_z_eff, confinement_time


class TestDegradationFeedbackGrid:
    """Finding 3 — Eq II.2.7 coupling into the 1-year lifetime ODE rates."""

    @pytest.fixture(scope="class")
    def result(self):
        return lifetime.run(sim_years=1.0, eta_direct=0.6)

    def test_grid_is_built(self, result):
        ppr = result["per_pulse_rates"]
        assert "dpa_grid" in ppr, "degradation-feedback grid must be present"
        for k in ("r_dN_D_bulk_grid", "r_dN_He3_bulk_grid",
                  "r_N_T_prod_grid", "dpa_rate_grid"):
            assert k in ppr and len(ppr[k]) == len(ppr["dpa_grid"])

    def test_grid_spans_from_zero(self, result):
        g = result["per_pulse_rates"]["dpa_grid"]
        assert g[0] == 0.0 and g[-1] > 0.0 and np.all(np.diff(g) > 0.0)

    def test_burn_rate_declines_with_damage(self, result):
        """As dpa rises, Z_eff↑ and τ_E↓ cool the burn → He-3 burn rate must not rise."""
        rate = result["per_pulse_rates"]["r_dN_He3_bulk_grid"]
        assert rate[-1] <= rate[0] * (1.0 + 1e-9), (
            f"burn rate should be non-increasing with dpa: {rate[0]:.4e} → {rate[-1]:.4e}"
        )

    def test_dpa_rate_declines_with_damage(self, result):
        dpr = result["per_pulse_rates"]["dpa_rate_grid"]
        assert dpr[-1] <= dpr[0] * (1.0 + 1e-9)

    def test_z_eff_baseline_is_helion_mix(self, result):
        """Z_eff starts at the 50/50 D-He3 value 1.67, not the pure-H 1.0 (finding 2)."""
        assert result["Z_eff_initial"] == pytest.approx(1.67, abs=1e-2)

    def test_rhs_interpolates_rates_at_current_dpa(self):
        """RHS must read rates from the grid at the running dpa, not a frozen scalar."""
        grid = np.array([0.0, 1.0, 2.0])
        params = {
            "r_dN_D_bulk": 10.0, "r_dN_He3_bulk": 10.0,
            "r_N_T_prod": 1.0, "dpa_rate_s": 0.5,
            "N_D_supply": 0.0, "N_He3_supply": 0.0,
            "dpa_grid": grid,
            "r_dN_D_bulk_grid":   np.array([10.0, 6.0, 2.0]),
            "r_dN_He3_bulk_grid": np.array([10.0, 6.0, 2.0]),
            "r_N_T_prod_grid":    np.array([1.0, 0.6, 0.2]),
            "dpa_rate_grid":      np.array([0.5, 0.3, 0.1]),
        }
        y = np.zeros(LONG_STATE_LEN)
        y[LONG_IDX_DPA] = 1.0   # mid-grid → interpolated rate = 6.0, dpa_rate = 0.3
        dydt = _lifetime_rhs(0.0, y, params)
        assert dydt[0] == pytest.approx(-6.0)   # dN_D/dt
        assert dydt[1] == pytest.approx(-6.0)   # dN_He3/dt
        assert dydt[3] == pytest.approx(0.3)    # d(dpa)/dt

    def test_scalar_fallback_without_grid(self):
        """No grid → constant scalar rates (backward compatible)."""
        params = {
            "r_dN_D_bulk": 10.0, "r_dN_He3_bulk": 8.0,
            "r_N_T_prod": 1.0, "dpa_rate_s": 0.5,
            "N_D_supply": 0.0, "N_He3_supply": 0.0,
        }
        y = np.zeros(LONG_STATE_LEN)
        y[LONG_IDX_DPA] = 99.0   # irrelevant without a grid
        dydt = _lifetime_rhs(0.0, y, params)
        assert dydt[0] == pytest.approx(-10.0)
        assert dydt[3] == pytest.approx(0.5)


class TestRunNPulses:
    """Finding 4 — time-resolved N-pulse sequence integrator."""

    def test_runs_requested_pulse_count(self):
        res = run_n_pulses(5, 1.0, 2.0, 100.0, 0.030, eta_direct=0.5)
        assert res["n_pulses_run"] == 5
        assert res["fuel_limited"] is False

    def test_pulse_boundaries_match_period(self):
        res = run_n_pulses(4, 2.0, 2.0, 100.0, 0.030)
        assert np.allclose(res["pulse_boundaries_s"], [0.0, 2.0, 4.0, 6.0, 8.0])

    def test_trajectory_reaches_burn_temperature(self):
        res = run_n_pulses(3, 1.0, 2.0, 100.0, 0.030)
        # Compression losses keep peak T well below T_post; verify significant heating only.
        assert res["T_keV"].max() > 20.0

    def test_totals_scale_with_pulse_count(self):
        r1 = run_n_pulses(1, 1.0, 2.0, 100.0, 0.030, eta_direct=0.5)
        r3 = run_n_pulses(3, 1.0, 2.0, 100.0, 0.030, eta_direct=0.5)
        assert r3["E_fus_total_J"] == pytest.approx(3.0 * r1["E_fus_total_J"], rel=1e-9)
        assert r3["N_neutrons_total"] == pytest.approx(3.0 * r1["N_neutrons_total"], rel=1e-9)

    def test_bulk_fuel_depletes(self):
        res = run_n_pulses(5, 1.0, 2.0, 100.0, 0.030, N_He3_bulk=1.0e20)
        assert res["N_He3_bulk_final"] < 1.0e20

    def test_fuel_limited_stops_early(self):
        res = run_n_pulses(10, 1.0, 2.0, 100.0, 0.030, N_He3_bulk=5.0e13)
        assert res["fuel_limited"] is True
        assert res["n_pulses_run"] < 10

    def test_period_must_exceed_pulse_duration(self):
        with pytest.raises(ValueError):
            run_n_pulses(3, 1e-9, 2.0, 100.0, 0.030)

    def test_rejects_nonpositive_pulse_count(self):
        with pytest.raises(ValueError):
            run_n_pulses(0, 1.0, 2.0, 100.0, 0.030)
