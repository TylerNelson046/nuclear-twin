# tests/test_xenon.py — Phase 1 validation for Xe-135 / I-135 Bateman equations.
# Spec ref: Phase 1 validation box, Eqs I.1.5a-c, I.2.2.
# Targets: rho_Xe_eq ~ -2500 pcm at rated flux; post-shutdown "iodine pit" Xe peak.

import numpy as np
from scipy.integrate import solve_ivp

from config import (
    ODE_ATOL,
    ODE_METHOD,
    ODE_RTOL,
    RATED_FLUX,
    pcm,
)
from models.pwr import xenon


def _integrate_xe(I0, Xe0, phi, t_end, n_pts=400):
    """Integrate the isolated I/Xe Bateman ODE at constant flux (Radau)."""
    def rhs(t, y):
        return xenon.xenon_iodine_bateman(y[0], y[1], phi)

    sol = solve_ivp(
        rhs, (0.0, t_end), [I0, Xe0], method=ODE_METHOD, rtol=ODE_RTOL,
        atol=ODE_ATOL, t_eval=np.linspace(0.0, t_end, n_pts), dense_output=True,
    )
    assert sol.success, sol.message
    return sol


def test_xenon_equilibrium_reactivity():
    """rho_Xe at rated-flux equilibrium is ~ -2500 pcm (spec range -3000..-2000)."""
    xe_eq = xenon.xenon_equilibrium(RATED_FLUX)
    rho = pcm(xenon.xenon_reactivity(xe_eq))
    assert -3000.0 < rho < -2000.0, f"rho_Xe_eq = {rho:.0f} pcm out of range"
    assert abs(rho - (-2500.0)) < 50.0, f"rho_Xe_eq = {rho:.0f} pcm, expected ~-2500"


def test_equilibrium_consistent_with_ode():
    """Analytic I_eq / Xe_eq are true fixed points of the Bateman ODE (derivatives ~ 0)."""
    I_eq = xenon.iodine_equilibrium(RATED_FLUX)
    Xe_eq = xenon.xenon_equilibrium(RATED_FLUX)
    dI, dXe = xenon.xenon_iodine_bateman(I_eq, Xe_eq, RATED_FLUX)
    # Compare against the production scale gamma*Sigma_f*phi.
    from config import GAMMA_I, SIGMA_F
    scale = GAMMA_I * SIGMA_F * RATED_FLUX
    assert abs(dI) < 1e-6 * scale
    assert abs(dXe) < 1e-6 * scale


def test_bateman_converges_to_equilibrium():
    """Full I/Xe ODE from zero at rated flux converges to the analytic Xe equilibrium."""
    Xe_eq = xenon.xenon_equilibrium(RATED_FLUX)
    sol = _integrate_xe(0.0, 0.0, RATED_FLUX, t_end=48 * 3600.0)  # 48 h
    Xe_final = sol.y[1, -1]
    assert abs(Xe_final / Xe_eq - 1.0) < 0.01, "Xe did not converge to equilibrium in 48 h"
    rho = pcm(xenon.xenon_reactivity(Xe_final))
    assert -3000.0 < rho < -2000.0


def test_post_shutdown_xenon_peak():
    """After shutdown (phi=0) Xe peaks above its equilibrium value 6-11 h later (iodine pit)."""
    I_eq = xenon.iodine_equilibrium(RATED_FLUX)
    Xe_eq = xenon.xenon_equilibrium(RATED_FLUX)
    sol = _integrate_xe(I_eq, Xe_eq, 0.0, t_end=60 * 3600.0, n_pts=1200)

    Xe = sol.y[1]
    peak_idx = int(np.argmax(Xe))
    peak_time_h = sol.t[peak_idx] / 3600.0
    assert Xe[peak_idx] > Xe_eq, "post-shutdown Xe should overshoot equilibrium"
    assert 4.0 < peak_time_h < 14.0, f"Xe peak at {peak_time_h:.1f} h, expected ~6-11 h"
    # Long after shutdown Xe decays well below the equilibrium (no production left).
    assert Xe[-1] < 0.5 * Xe_eq, "Xe should decay away long after shutdown"
