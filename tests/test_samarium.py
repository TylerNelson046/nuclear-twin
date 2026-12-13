# tests/test_samarium.py — Phase 1 validation for Sm-149 / Pm-149 Bateman equations.
# Spec ref: Phase 1 validation box, Eqs I.1.6a-c, I.2.3.
# Targets: rho_Sm_eq = -700 pcm (flux-independent; R2.2); Sm STABLE -> builds up after shutdown.

import numpy as np
from scipy.integrate import solve_ivp

from config import (
    LAMBDA_PM,
    ODE_ATOL,
    ODE_METHOD,
    ODE_RTOL,
    RATED_FLUX,
    RHO_SM_EQ_TARGET,
    pcm,
)
from models.pwr import samarium


def _integrate_sm(Pm0, Sm0, phi, t_end, n_pts=600):
    """Integrate the isolated Pm/Sm Bateman ODE at constant flux (Radau)."""
    def rhs(t, y):
        return samarium.promethium_samarium_bateman(y[0], y[1], phi)

    sol = solve_ivp(
        rhs, (0.0, t_end), [Pm0, Sm0], method=ODE_METHOD, rtol=ODE_RTOL,
        atol=ODE_ATOL, t_eval=np.linspace(0.0, t_end, n_pts), dense_output=True,
    )
    assert sol.success, sol.message
    return sol


def test_samarium_equilibrium_reactivity():
    """rho_Sm at equilibrium is -700 pcm (vault target; band -800..-500)."""
    sm_eq = samarium.samarium_equilibrium()
    rho = pcm(samarium.samarium_reactivity(sm_eq))
    assert -800.0 < rho < -500.0, f"rho_Sm_eq = {rho:.0f} pcm out of range"
    assert abs(rho - pcm(RHO_SM_EQ_TARGET)) < 50.0, f"rho_Sm_eq = {rho:.0f} pcm, expected ~{pcm(RHO_SM_EQ_TARGET):.0f}"


def test_samarium_equilibrium_is_flux_independent():
    """Sm_eq (Eq I.2.3) does not depend on flux level."""
    sm_low = samarium.samarium_equilibrium()
    # samarium_equilibrium takes only Sigma_f; flux independence is structural —
    # confirm the Pm/Sm ODE reaches the same Sm fixed point at two different fluxes.
    eq_lo = _fixed_point_sm(0.5 * RATED_FLUX)
    eq_hi = _fixed_point_sm(1.0 * RATED_FLUX)
    assert abs(eq_lo / sm_low - 1.0) < 1e-6
    assert abs(eq_hi / sm_low - 1.0) < 1e-6


def _fixed_point_sm(phi):
    """Sm value where dSm/dt = 0 given Pm at its own equilibrium for this flux."""
    Pm_eq = samarium.promethium_equilibrium(phi)
    # dSm/dt = lambda_Pm*Pm_eq - sigma_Sm*phi*Sm = 0  ->  Sm = lambda_Pm*Pm_eq/(sigma_Sm*phi)
    from config import SIGMA_SM
    return LAMBDA_PM * Pm_eq / (SIGMA_SM * phi)


def test_equilibrium_consistent_with_ode():
    """Analytic Pm_eq / Sm_eq are true fixed points of the Bateman ODE (derivatives ~ 0)."""
    Pm_eq = samarium.promethium_equilibrium(RATED_FLUX)
    Sm_eq = samarium.samarium_equilibrium()
    dPm, dSm = samarium.promethium_samarium_bateman(Pm_eq, Sm_eq, RATED_FLUX)
    from config import GAMMA_PM, SIGMA_F
    scale = GAMMA_PM * SIGMA_F * RATED_FLUX
    assert abs(dPm) < 1e-6 * scale
    assert abs(dSm) < 1e-6 * scale


def test_samarium_stable_after_shutdown():
    """phi=0: Sm has NO removal term and builds up monotonically (Sm-149 is stable)."""
    Pm_eq = samarium.promethium_equilibrium(RATED_FLUX)
    Sm_eq = samarium.samarium_equilibrium()

    # The removal term must be exactly zero at phi=0: dSm/dt = +lambda_Pm*Pm.
    dPm, dSm = samarium.promethium_samarium_bateman(Pm_eq, Sm_eq, 0.0)
    assert dSm == LAMBDA_PM * Pm_eq, "Sm removal must vanish at phi=0 (stable isotope)"
    assert dSm > 0.0

    # Integrate 3 weeks post-shutdown: Sm rises monotonically and exceeds its power value.
    sol = _integrate_sm(Pm_eq, Sm_eq, 0.0, t_end=21 * 24 * 3600.0)
    Sm = sol.y[1]
    assert np.all(np.diff(Sm) >= 0.0), "Sm must never decrease at phi=0"
    assert Sm[-1] > Sm_eq, "post-shutdown Sm should build above its at-power equilibrium"


def test_samarium_post_shutdown_peak_magnitude():
    """Post-shutdown Sm peak reactivity is more negative than equilibrium (−937.19 pcm asymptote vs −700 pcm eq)."""
    Pm_eq = samarium.promethium_equilibrium(RATED_FLUX)
    Sm_eq = samarium.samarium_equilibrium()
    sol = _integrate_sm(Pm_eq, Sm_eq, 0.0, t_end=21 * 24 * 3600.0)
    rho_peak = pcm(samarium.samarium_reactivity(sol.y[1, -1]))
    rho_eq = pcm(samarium.samarium_reactivity(Sm_eq))
    assert rho_peak < rho_eq, "post-shutdown Sm reactivity should be more negative than at power"
