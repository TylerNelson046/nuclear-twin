# tests/test_kinetics.py — Phase 1 validation for 6-group point kinetics.
# Spec ref: Phase 1 validation box, Eqs I.1.1-I.1.4.
# Key target: a +20 pcm reactivity step settles power to ~10% above initial,
# via prompt jump + delayed-neutron rise + thermal (Doppler/moderator) feedback.

import numpy as np
from scipy.integrate import solve_ivp

from config import BETA_GROUPS, IDX_N, LAMBDA_GROUPS
from models.pwr.kinetics import precursor_equilibrium, six_group_kinetics
from solvers.short_scale import build_steady_state, run_pwr_short
from tests.support import make_rod_step

# The rod-step rod-worth demonstration is run at low power, where feedback is gentle
# enough that +20 pcm produces the ~10% ascension stated in the Phase-1 box (at rated
# power, strong feedback would limit the same step to ~1-2%).
TEST_POWER_FRACTION = 0.14
STEP_TIME = 10.0
STEP_RHO = 20e-5  # +20 pcm


def test_steady_state_is_critical():
    """build_steady_state must produce a just-critical state: dn/dt ~ 0 at t=0."""
    y0, bias = build_steady_state(TEST_POWER_FRACTION)
    # One short step with no external reactivity: power must not drift.
    sol = run_pwr_short((0.0, 5.0), y0, rho_bias=bias, t_eval=np.array([0.0, 5.0]))
    drift = abs(sol.y[IDX_N, -1] / y0[IDX_N] - 1.0)
    assert drift < 1e-3, f"steady state drifted {drift*100:.3f}% in 5 s — not critical"


def test_rod_step_settles_about_ten_percent_higher():
    """+20 pcm step -> power settles ~10% above initial (Phase-1 validation target)."""
    y0, bias = build_steady_state(TEST_POWER_FRACTION)
    n0 = y0[IDX_N]
    rod = make_rod_step(STEP_TIME, STEP_RHO)
    t_eval = np.linspace(0.0, 600.0, 400)
    sol = run_pwr_short((0.0, 600.0), y0, rho_ext_func=rod, rho_bias=bias, t_eval=t_eval)

    ratio = sol.y[IDX_N, -1] / n0
    assert 1.06 < ratio < 1.14, f"settled power {ratio:.3f}x initial, expected ~1.10x"

    # Must be settled, not still ramping: slope over the final 50 s is ~0.
    slope = (sol.y[IDX_N, -1] - sol.y[IDX_N, -34]) / (sol.t[-1] - sol.t[-34])
    assert abs(slope) < 1e-4, f"power not settled, slope={slope:.2e} /s"


def test_prompt_jump_precedes_delayed_rise():
    """Immediately after the step there is a small prompt jump, below the settled value."""
    y0, bias = build_steady_state(TEST_POWER_FRACTION)
    n0 = y0[IDX_N]
    rod = make_rod_step(STEP_TIME, STEP_RHO)
    t_eval = np.array([STEP_TIME + 0.05, 600.0])  # just after step, and settled
    sol = run_pwr_short((0.0, 600.0), y0, rho_ext_func=rod, rho_bias=bias, t_eval=t_eval)

    prompt_ratio = sol.y[IDX_N, 0] / n0
    settled_ratio = sol.y[IDX_N, 1] / n0
    # Prompt-jump approximation beta/(beta-rho) ~ 1.032 for +20 pcm.
    assert 1.01 < prompt_ratio < 1.05, f"prompt jump {prompt_ratio:.4f} out of range"
    assert settled_ratio > prompt_ratio, "delayed neutrons should raise power above prompt jump"


def test_negative_step_reduces_power():
    """A -20 pcm step settles power below initial (feedback sign sanity)."""
    y0, bias = build_steady_state(TEST_POWER_FRACTION)
    n0 = y0[IDX_N]
    rod = make_rod_step(STEP_TIME, -STEP_RHO)
    sol = run_pwr_short((0.0, 600.0), y0, rho_ext_func=rod, rho_bias=bias,
                        t_eval=np.array([0.0, 600.0]))
    assert sol.y[IDX_N, -1] / n0 < 0.97, "negative reactivity step should reduce power"


# ──────────────────────────────────────────────────────────────────────────────
# Inhour equation / reactivity response magnitude tests
# ──────────────────────────────────────────────────────────────────────────────

def test_bare_reactor_period_100pcm():
    """
    Bare-reactor stable period for +100 pcm matches inhour equation: T_s ≈ Λ_eff/ρ ≈ 85 s.

    Integrates the 6-group kinetics ODE with constant rho (no thermal feedback)
    and fits a log-linear slope to the late-time power trace.  The asymptotic
    period must lie within ±40% of the inhour-equation estimate.
    """
    rho = 100e-5          # +100 pcm in dk/k
    n0  = TEST_POWER_FRACTION
    C0  = precursor_equilibrium(n0)

    def rhs(t, y):
        n  = y[0]
        C  = np.asarray(y[1:])
        dn, dC = six_group_kinetics(n, C, rho)
        return [dn] + list(dC)

    t_span = (0.0, 600.0)
    t_eval = np.linspace(200.0, 600.0, 400)   # late-time window after delayed transient
    sol = solve_ivp(rhs, t_span, [n0] + list(C0),
                    method="Radau", rtol=1e-6, atol=1e-9, t_eval=t_eval)
    assert sol.success, "solve_ivp failed in bare-reactor inhour test"

    n_arr = sol.y[0]
    assert n_arr[-1] > 2.0 * n0, (
        f"+100 pcm bare reactor: power ratio {n_arr[-1]/n0:.2f} at t=600s — should be >2"
    )

    # Stable period from log-linear fit
    slope = float(np.polyfit(sol.t, np.log(n_arr), 1)[0])
    T_measured = 1.0 / slope

    # Inhour approximation: T_s ≈ Λ_eff / ρ, Λ_eff = Σ(βᵢ/λᵢ)
    Lambda_eff = float(np.dot(BETA_GROUPS, 1.0 / LAMBDA_GROUPS))
    T_expected = Lambda_eff / rho    # ≈ 84.8 s

    assert T_expected * 0.60 < T_measured < T_expected * 1.40, (
        f"Stable period {T_measured:.1f} s outside ±40% of inhour estimate {T_expected:.1f} s"
    )


def test_feedback_step_100pcm_power_rises_visibly():
    """
    +100 pcm step in the full thermal-feedback ODE must produce a clearly visible
    power increase — not floating-point noise.

    Checks: (a) prompt jump at 1 s after step is > 5% above initial;
            (b) settled power at t = 300 s is > 15% above initial.
    """
    y0, bias = build_steady_state(TEST_POWER_FRACTION)
    n0 = y0[IDX_N]
    rod = make_rod_step(STEP_TIME, 100e-5)   # +100 pcm
    t_eval = np.linspace(0.0, 300.0, 300)
    sol = run_pwr_short((0.0, 300.0), y0, rho_ext_func=rod,
                        rho_bias=bias, t_eval=t_eval)

    # Prompt jump visible 1 s after step
    prompt_idx = int(np.searchsorted(sol.t, STEP_TIME + 1.0))
    prompt_ratio = float(sol.y[IDX_N, prompt_idx]) / n0
    assert prompt_ratio > 1.05, (
        f"+100 pcm prompt jump {prompt_ratio:.3f}x initial — expected >1.05 within 1 s"
    )

    # Settled power well above initial (not noise)
    settled_ratio = float(sol.y[IDX_N, -1]) / n0
    assert settled_ratio > 1.15, (
        f"+100 pcm settled power {settled_ratio:.3f}x initial — expected >1.15 at t=300 s"
    )


def test_feedback_step_neg100pcm_power_falls():
    """
    -100 pcm step in the full thermal-feedback ODE must reduce power by at least 15%.
    Mirrors test_feedback_step_100pcm_power_rises_visibly for the negative direction.
    """
    y0, bias = build_steady_state(TEST_POWER_FRACTION)
    n0 = y0[IDX_N]
    rod = make_rod_step(STEP_TIME, -100e-5)  # -100 pcm
    sol = run_pwr_short((0.0, 300.0), y0, rho_ext_func=rod,
                        rho_bias=bias, t_eval=np.linspace(0.0, 300.0, 300))

    ratio = float(sol.y[IDX_N, -1]) / n0
    assert ratio < 0.85, (
        f"-100 pcm step: power ratio {ratio:.3f}x initial — expected <0.85 at t=300 s"
    )
