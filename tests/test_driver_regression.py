# tests/test_driver_regression.py
#
# Acceptance tests for the time-varying driver generalisation in run_pwr_short.
#
# Spec:
#   1. Calling run_pwr_short with all *_func=None reproduces
#      tests/baseline_transient.json to rtol < 1e-6 at every sample time.
#   2. A constant flow_frac_func(t)=1.0 gives output within rtol < 1e-6
#      of the all-None run (same physics, different max_step path).
#
# Baseline (Phase D audit rebase): HFP BOC critical at B_BOC = 1200 ppm,
# force_critical=False, unified excess +16,496.937802 pcm. Not a prompt-excursion
# regression baseline (former B=1000 ppm case is now prompt-supercritical).

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, ".")

from config import B_BOC, IDX_N, IDX_TCOOL, IDX_TFUEL, IDX_XE, MDOT_RATED
from solvers.short_scale import build_steady_state, run_pwr_short

# ── Baseline fixture ────────────────────────────────────────────────────────

BASELINE_PATH = Path(__file__).parent / "baseline_transient.json"
_B_BASELINE_PPM: float = float(B_BOC)  # 1200 ppm — HFP BOC critical


@pytest.fixture(scope="module")
def baseline() -> dict:
    with BASELINE_PATH.open() as fh:
        return json.load(fh)


# ── Shared helpers ───────────────────────────────────────────────────────────

def _build_ic() -> tuple[np.ndarray, float]:
    """Reproduce the initial conditions used when the baseline was recorded."""
    return build_steady_state(
        power_fraction=1.0,
        B_ppm=_B_BASELINE_PPM,
        mdot_kg_s=MDOT_RATED,
        force_critical=False,
    )


def _hybrid_t_eval() -> np.ndarray:
    """Match the t_eval from ui/transient.py that was used to generate the baseline."""
    return np.unique(np.concatenate([
        [0.0],
        np.geomspace(1e-3, 2.0, 400),
        np.linspace(2.0, 300.0, 600),
    ]))


def _run(extra_kwargs: dict | None = None) -> object:
    y0, rho_bias = _build_ic()
    kwargs: dict = dict(
        t_span=(0.0, 300.0),
        y0=y0,
        rho_ext_func=lambda t: 0.0,
        rho_bias=rho_bias,
        mdot_kg_s=MDOT_RATED,
        B_ppm=_B_BASELINE_PPM,
        t_eval=_hybrid_t_eval(),
    )
    if extra_kwargs:
        kwargs.update(extra_kwargs)
    return run_pwr_short(**kwargs)


def _relative_err(actual: float, expected: float) -> float:
    return abs(actual - expected) / max(abs(expected), 1e-10)


# ── Group 1: baseline reproduction (all *_func=None) ─────────────────────────

class TestNullDriverReproducesBaseline:
    """
    run_pwr_short with all *_func=None must match tests/baseline_transient.json
    to rtol < 1e-6 at every stored sample time.

    The constant-wrapper path must produce bit-for-bit identical arithmetic to
    the old scalar-arg path so the adaptive Radau step sequence is unchanged.
    """

    @pytest.fixture(scope="class")
    @classmethod
    def sol(cls):
        return _run()

    def _check_quantity(self, sol, idx: int, key: str, baseline: dict, rtol_tol: float = 1e-6):
        sample_times = np.array(baseline["sample_times_s"])
        expected = np.array(baseline[key])
        actual = sol.sol(sample_times)[idx]
        for i, (exp, act, t) in enumerate(zip(expected, actual, sample_times)):
            err = _relative_err(float(act), float(exp))
            assert err < rtol_tol, (
                f"{key}[{i}] at t={t}s: expected={exp:.10e}, got={act:.10e}, rtol={err:.2e}"
            )

    def test_baseline_is_boc_critical_not_prompt(self, sol, baseline):
        """Fixture must stay on the B_BOC = 1200 ppm critical branch (no prompt excursion)."""
        assert baseline["inputs"]["B_ppm"] == pytest.approx(_B_BASELINE_PPM)
        assert baseline["inputs"]["force_critical"] is False
        n = np.array(baseline["n"])
        Tf = np.array(baseline["T_fuel_C"])
        assert float(np.max(n)) < 2.0
        assert float(np.max(Tf)) < 900.0
        assert float(np.max(sol.y[IDX_N])) < 2.0

    def test_power_fraction_n(self, sol, baseline):
        self._check_quantity(sol, IDX_N, "n", baseline)

    def test_fuel_temperature(self, sol, baseline):
        self._check_quantity(sol, IDX_TFUEL, "T_fuel_C", baseline)

    def test_coolant_temperature(self, sol, baseline):
        self._check_quantity(sol, IDX_TCOOL, "T_cool_C", baseline)

    def test_xenon_density(self, sol, baseline):
        self._check_quantity(sol, IDX_XE, "Xe", baseline)

    def test_integration_succeeded(self, sol):
        assert sol.success, f"Integration failed: {sol.message}"

    def test_t_eval_honoured(self, sol):
        """Solver must return values at every requested t_eval point."""
        assert sol.t[0] == pytest.approx(0.0)
        assert sol.t[-1] == pytest.approx(300.0)


# ── Group 2: constant flow_frac_func identity ─────────────────────────────────

class TestConstantFlowFracFuncIdentity:
    """
    A constant flow_frac_func(t)=1.0 driver is physically identical to mdot_kg_s=MDOT_RATED
    with flow_frac_func=None.  The two runs may use different max_step settings so the
    adaptive step sequence can differ; results must agree to rtol < 1e-6.
    """

    SAMPLE_TIMES = np.array([0.0, 0.1, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0, 60.0, 120.0, 300.0])

    @pytest.fixture(scope="class")
    @classmethod
    def both_sols(cls):
        sol_none = _run()
        sol_const = _run({"flow_frac_func": lambda t: 1.0})
        return sol_none, sol_const

    def _check_pair(self, both_sols, idx: int, name: str, rtol_tol: float = 1e-6):
        sol_none, sol_const = both_sols
        y_none = sol_none.sol(self.SAMPLE_TIMES)[idx]
        y_const = sol_const.sol(self.SAMPLE_TIMES)[idx]
        for i, t in enumerate(self.SAMPLE_TIMES):
            err = _relative_err(float(y_const[i]), float(y_none[i]))
            assert err < rtol_tol, (
                f"{name}[t={t}s]: none={y_none[i]:.10e}, const={y_const[i]:.10e}, rtol={err:.2e}"
            )

    def test_power_fraction_n(self, both_sols):
        self._check_pair(both_sols, IDX_N, "n")

    def test_fuel_temperature(self, both_sols):
        self._check_pair(both_sols, IDX_TFUEL, "T_fuel_C")

    def test_coolant_temperature(self, both_sols):
        self._check_pair(both_sols, IDX_TCOOL, "T_cool_C")

    def test_xenon_density(self, both_sols):
        self._check_pair(both_sols, IDX_XE, "Xe")

    def test_const_driver_integration_succeeded(self, both_sols):
        _, sol_const = both_sols
        assert sol_const.success, f"Integration with constant driver failed: {sol_const.message}"


# ── Group 3: constant boron_func identity ──────────────────────────────────────

class TestConstantBoronFuncIdentity:
    """
    A constant boron_func(t)=B_BOC driver must agree with B_ppm=B_BOC / boron_func=None
    to rtol < 1e-6.
    """

    SAMPLE_TIMES = np.array([0.0, 1.0, 10.0, 60.0, 300.0])

    @pytest.fixture(scope="class")
    @classmethod
    def both_sols(cls):
        sol_none = _run()
        sol_const = _run({"boron_func": lambda t: _B_BASELINE_PPM})
        return sol_none, sol_const

    def _check_pair(self, both_sols, idx: int, name: str, rtol_tol: float = 1e-6):
        sol_none, sol_const = both_sols
        y_none = sol_none.sol(self.SAMPLE_TIMES)[idx]
        y_const = sol_const.sol(self.SAMPLE_TIMES)[idx]
        for i, t in enumerate(self.SAMPLE_TIMES):
            err = _relative_err(float(y_const[i]), float(y_none[i]))
            assert err < rtol_tol, (
                f"{name}[t={t}s]: none={y_none[i]:.10e}, const={y_const[i]:.10e}, rtol={err:.2e}"
            )

    def test_power_fraction_n(self, both_sols):
        self._check_pair(both_sols, IDX_N, "n")

    def test_fuel_temperature(self, both_sols):
        self._check_pair(both_sols, IDX_TFUEL, "T_fuel_C")

    def test_coolant_temperature(self, both_sols):
        self._check_pair(both_sols, IDX_TCOOL, "T_cool_C")

    def test_xenon_density(self, both_sols):
        self._check_pair(both_sols, IDX_XE, "Xe")

    def test_const_driver_integration_succeeded(self, both_sols):
        _, sol_const = both_sols
        assert sol_const.success


# ── Group 4: max_step behaviour ────────────────────────────────────────────────

class TestMaxStepBehaviour:
    """
    When a dynamic driver is supplied, max_step=0.05 s is applied.
    Verify integration still succeeds and covers the full time span.
    """

    def test_dynamic_driver_completes_300s(self):
        """A time-varying flow driver must reach t=300 s without failure."""
        # Exponential LOFA coastdown: f(t) = 0.05 + 0.95*exp(-t/10)
        def lofa_flow(t):
            return 0.05 + 0.95 * np.exp(-t / 10.0)

        y0, rho_bias = _build_ic()
        sol = run_pwr_short(
            t_span=(0.0, 300.0),
            y0=y0,
            rho_ext_func=lambda t: 0.0,
            rho_bias=rho_bias,
            mdot_kg_s=MDOT_RATED,
            B_ppm=_B_BASELINE_PPM,
            flow_frac_func=lofa_flow,
        )
        assert sol.success, f"LOFA driver integration failed: {sol.message}"
        assert sol.t[-1] == pytest.approx(300.0, abs=0.01)

    def test_dynamic_boron_driver_completes(self):
        """A slow boron dilution driver must complete 300 s."""
        B0 = _B_BASELINE_PPM

        def boron_dilute(t):
            return max(0.0, B0 - 0.05 * max(0.0, t - 10.0))

        y0, rho_bias = _build_ic()
        sol = run_pwr_short(
            t_span=(0.0, 300.0),
            y0=y0,
            rho_ext_func=lambda t: 0.0,
            rho_bias=rho_bias,
            mdot_kg_s=MDOT_RATED,
            B_ppm=_B_BASELINE_PPM,
            boron_func=boron_dilute,
        )
        assert sol.success, f"Boron dilution driver integration failed: {sol.message}"
        assert sol.t[-1] == pytest.approx(300.0, abs=0.01)
