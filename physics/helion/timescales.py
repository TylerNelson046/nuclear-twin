"""Pulse-timescale derived diagnostics — the equipartition-vs-pulse "horse race".

Derived-diagnostics layer (FaithfulHelionSpec.md §2c). This module adds NO state
variable and NO ODE RHS term — it post-processes a finished trajectory into the
characteristic timescales that frame the live R7a/R7c dispute (§0, §7):

    τ_ei   = 1 / ν_ε^{ie}                  equipartition (e-i coupling) time     [H-9]
    τ_E    = C_τ · r_s² / ρ_i              energy-confinement time               [H-11]
    τ_burn = n_fuel / |dn_fuel/dt|_fus     characteristic fusion-depletion time  [H-13]/[H-14]
    τ_pulse = t_hold + t_expand            burn-hold + expansion window          (§2b drivers)

and the dimensionless crux of the debate,

    τ_pulse / τ_ei

evaluated at the burn-representative state (peak electron density — the compressed
density the model actually burns at, per the §3.4 correction). Per R7c (Slough,
the defense) the pulsed cycle survives the ratio erosion **iff** it completes
faster than equipartition: τ_pulse ≪ τ_ei. So τ_pulse/τ_ei < 1 ⟺ the load-bearing
T_i/T_e ratio survives the pulse. At burn density [H-9] gives τ_ei ~ µs ≲ τ_pulse,
which reproduces the Lackner-side (R7a) collapse — this diagnostic surfaces exactly
that, neutrally, without picking a side (§0).

τ_burn is constructed from the [H-13]/[H-14] branch reaction rates already in the
model (no new physics): it is the e-folding time of the primary D-He³ fuel
inventory n_fuel = n_D + n_He3 under fusion consumption.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

import config as cfg
from physics.helion.equilibrium import quasineutrality
from physics.helion.equipartition import equipartition_rate
from physics.helion.single_pulse import PulseSchedule, reaction_density_rates
from physics.helion.state import (
    IDX_N_D,
    IDX_N_HE3,
    IDX_N_T,
    IDX_R_S,
    IDX_T_E,
    IDX_T_I,
    STATE_LEN,
)
from physics.helion.transport import confinement_time

_TIMESCALE_DISCLAIMER = (
    "Derived §2c diagnostic — τ_ei, τ_E, τ_burn evaluated at the burn-representative "
    "state (peak n_e, the compressed burn density per §3.4). τ_pulse/τ_ei < 1 means "
    "the pulse completes before classical e-i equipartition erodes T_i/T_e (R7c "
    "defense); ≥ 1 reproduces the Lackner-side ratio collapse (R7a). This surfaces "
    "the contested crux neutrally — it is not a claim about the real device."
)


def equipartition_time(
    n_D: float,
    n_He3: float,
    n_T: float,
    n_e: float,
    T_i_keV: float,
    T_e_keV: float,
) -> float:
    """[H-9] Ion-electron equipartition time τ_ei = 1/ν_ε^{ie}. FaithfulHelionSpec.md §3.4.

    The characteristic time for classical Coulomb e-i coupling to drain the
    T_i/T_e ratio. Density-scoped: ∝ 1/n_i, so it collapses to ~µs at compressed
    burn density (§3.4 correction).

    Args:
        n_D:      deuterium number density [m⁻³]
        n_He3:    helium-3 number density [m⁻³]
        n_T:      tritium number density [m⁻³]
        n_e:      electron number density [m⁻³]
        T_i_keV:  ion temperature [keV]
        T_e_keV:  electron temperature [keV]
    Returns:
        τ_ei [s]; +inf when the equipartition rate vanishes (no coupling)
    """
    nu = equipartition_rate(n_D, n_He3, n_T, n_e, T_i_keV, T_e_keV)
    if nu <= 0.0:
        return float("inf")
    return float(1.0 / nu)


def burn_depletion_time(
    n_D: float,
    n_He3: float,
    n_T: float,
    T_i_keV: float,
) -> float:
    """[H-13],[H-14] Characteristic fusion-depletion time of the D-He³ fuel. §2c diagnostic.

    e-folding time of the primary fuel inventory n_fuel = n_D + n_He3 under the
    fusion sink terms (no new physics — uses the [H-13] branch reaction rates):
        τ_burn = (n_D + n_He3) / |(dn_D/dt + dn_He3/dt)|_fusion .
    Long τ_burn vs. the pulse window ⇒ negligible fuel burn-up per pulse.

    Args:
        n_D:      deuterium number density [m⁻³]
        n_He3:    helium-3 number density [m⁻³]
        n_T:      tritium number density [m⁻³]
        T_i_keV:  ion temperature [keV]
    Returns:
        τ_burn [s]; +inf when there is no net fuel depletion (φ-style zero rate)
    """
    n_fuel = n_D + n_He3
    if n_fuel <= 0.0:
        return float("inf")
    dn_D, dn_He3, _dn_T = reaction_density_rates(n_D, n_He3, n_T, T_i_keV)
    depletion = abs(dn_D + dn_He3)
    if depletion <= 0.0:
        return float("inf")
    return float(n_fuel / depletion)


def pulse_window(schedule: PulseSchedule) -> float:
    """Pulse timescale τ_pulse = compression-hold + expansion. FaithfulHelionSpec.md §2b.

    The window over which the compressed T_i/T_e ratio must survive (burn-hold plus
    expansion/recovery). Compression is the heating leg and is excluded by the §0/§7
    framing of the race.

    Args:
        schedule: the run's B_w(t) piecewise schedule
    Returns:
        τ_pulse [s] = t_hold + t_expand
    """
    return float(schedule.t_hold + schedule.t_expand)


@dataclass(frozen=True)
class PulseTimescales:
    """§2c derived timescale diagnostics — emitted every run (the R7a/R7c horse race)."""

    tau_ei: float                 # [s] [H-9] equipartition time at burn state
    tau_E: float                  # [s] [H-11] energy-confinement time at burn state
    tau_burn: float               # [s] [H-13]/[H-14] fusion-depletion time at burn state
    tau_pulse: float              # [s] t_hold + t_expand (§2b)
    ratio_pulse_over_ei: float    # [—] τ_pulse / τ_ei (dimensionless crux)
    ratio_survives: bool          # τ_pulse/τ_ei < 1 ⟺ T_i/T_e ratio survives the pulse
    # Burn-representative state context (peak n_e sample)
    t_burn_s: float               # [s] time of the evaluated burn-representative state
    n_e_burn: float               # [m⁻³] electron density at that state
    T_i_burn: float               # [keV] ion temperature at that state
    T_e_burn: float               # [keV] electron temperature at that state
    disclaimer: str = _TIMESCALE_DISCLAIMER


def evaluate_pulse_timescales(
    t: NDArray[np.float64],
    y: NDArray[np.float64],
    schedule: PulseSchedule,
    r_w: float = cfg.HELION_R_W,
) -> PulseTimescales:
    """§2c — emit τ_ei, τ_E, τ_burn and τ_pulse/τ_ei for one finished pulse run.

    Evaluates the three state-dependent timescales at the burn-representative
    sample (peak electron density — the compressed density the model actually
    burns at, §3.4), where the equipartition-vs-pulse race is decided. τ_pulse is
    a property of the driver schedule alone.

    Args:
        t:        trajectory time samples [s], shape (n,)
        y:        §2a state trajectory, shape (STATE_LEN, n)
        schedule: the run's B_w(t) schedule (supplies τ_pulse and B_w at burn)
        r_w:      wall radius [m]
    Returns:
        PulseTimescales with all four diagnostics and the burn-state context
    """
    y = np.asarray(y, dtype=np.float64)
    if y.shape[0] != STATE_LEN:
        raise ValueError(f"expected state rows {STATE_LEN}, got {y.shape}")
    if y.shape[1] == 0:
        raise ValueError("empty trajectory — cannot derive timescales")

    # [H-1] n_e trajectory (vectorized; quasineutrality() coerces to scalar so
    # apply the same Z-weighted sum elementwise here).
    n_e_traj = (
        cfg.HELION_Z_D * y[IDX_N_D, :]
        + cfg.HELION_Z_HE3 * y[IDX_N_HE3, :]
        + cfg.HELION_Z_T * y[IDX_N_T, :]
    )
    k = int(np.argmax(n_e_traj))  # burn-representative: peak compressed density (§3.4)

    n_D = float(y[IDX_N_D, k])
    n_He3 = float(y[IDX_N_HE3, k])
    n_T = float(y[IDX_N_T, k])
    n_e = quasineutrality(n_D, n_He3, n_T)
    T_i = float(y[IDX_T_I, k])
    T_e = float(y[IDX_T_E, k])
    r_s = float(y[IDX_R_S, k])
    t_burn = float(t[k])
    B_w = schedule.B_w(t_burn)

    tau_ei = equipartition_time(n_D, n_He3, n_T, n_e, T_i, T_e)
    tau_E = confinement_time(r_s, T_i, B_w)
    tau_burn = burn_depletion_time(n_D, n_He3, n_T, T_i)
    tau_pulse = pulse_window(schedule)

    ratio = tau_pulse / tau_ei if tau_ei > 0.0 else float("inf")

    return PulseTimescales(
        tau_ei=tau_ei,
        tau_E=tau_E,
        tau_burn=tau_burn,
        tau_pulse=tau_pulse,
        ratio_pulse_over_ei=float(ratio),
        ratio_survives=bool(ratio < 1.0),
        t_burn_s=t_burn,
        n_e_burn=n_e,
        T_i_burn=T_i,
        T_e_burn=T_e,
    )
