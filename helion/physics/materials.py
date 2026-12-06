# helion/physics/materials.py — First-wall radiation damage and confinement degradation.
# Mirrors models/pwr/materials.py (RPV embrittlement, cladding oxidation) at Helion level.
# Timescale: YEARLY — active in the 1-year lifetime long-scale ODE.
# Spec refs: Eqs II.2.6a-b (neutron wall loading, dpa rate);
#            Eqs II.2.7a-b (Z_eff and τ_E degradation with dpa).

from __future__ import annotations

import math

from helion.config import (
    E_DD_HE3N_J,
    E_DAMAGE_J,
    HELION_TAU_E_S,
    HELION_Z_EFF_0,
    K_TAU,
    K_ZEFF,
    R_WALL_CM,
    SIGMA_DAMAGE_CM2,
    TAU_E_MIN_FRAC,
)

# 75% of D+D→He3+n Q-value carried by the neutron (charge-neutral, leaves plasma)
_F_NEUTRON_DD: float = 0.75
_E_NEUTRON_DD_J: float = _F_NEUTRON_DD * E_DD_HE3N_J  # energy per D-D neutron [J]


def neutron_wall_loading(P_n_W: float) -> float:
    """
    First-wall neutron power loading from D-D side-reaction neutrons. Eq II.2.6a

    Γ_n = P_n / (4π R_wall²)    [W/cm²]

    Used with dpa_rate() as: d(dpa)/dt = Γ_n × σ_damage / E_damage  [s⁻¹].
    Dimensional analysis: [W/cm²] × [cm²] / [J] = [W/J] = [s⁻¹] ✓

    Args:
        P_n_W: time-averaged D-D neutron power escaping to first wall [W]

    Returns:
        Gamma_n: neutron power wall loading [W/cm²]
    """
    if P_n_W <= 0.0:
        return 0.0
    area_cm2 = 4.0 * math.pi * R_WALL_CM ** 2
    return P_n_W / area_cm2    # [W/cm²]


def dpa_rate(Gamma_n: float) -> float:
    """
    Displacement-per-atom accumulation rate in the first wall. Eq II.2.6b

    d(dpa)/dt = Γ_n × σ_damage / E_damage    [s⁻¹]

    Args:
        Gamma_n: neutron wall loading [n/cm²·s]

    Returns:
        dpa_per_s: dpa rate [s⁻¹]
    """
    return Gamma_n * SIGMA_DAMAGE_CM2 / E_DAMAGE_J


def effective_z_eff(dpa: float) -> float:
    """
    Effective ion charge Z_eff as a function of accumulated wall damage. Eq II.2.7a

    Z_eff(dpa) = Z_eff_0 + K_ZEFF × dpa    (linear impurity influx model)

    Args:
        dpa: cumulative first-wall dpa [dimensionless, ≥ 0]

    Returns:
        Z_eff: effective ionic charge [dimensionless, ≥ 1]
    """
    return max(HELION_Z_EFF_0 + K_ZEFF * max(dpa, 0.0), 1.0)


def confinement_time(dpa: float) -> float:
    """
    Energy confinement time τ_E degraded by first-wall damage. Eq II.2.7b

    τ_E(dpa) = τ_E_0 × max(TAU_E_MIN_FRAC, 1 − K_TAU × dpa)

    Args:
        dpa: cumulative first-wall dpa [dimensionless, ≥ 0]

    Returns:
        tau_E_s: effective energy confinement time [s]
    """
    fraction = max(TAU_E_MIN_FRAC, 1.0 - K_TAU * max(dpa, 0.0))
    return HELION_TAU_E_S * fraction


def component_cycle_fractions(
    total_pulses: float,
) -> dict[str, float]:
    """
    Remaining life fractions for cycling-limited components. 3G.2

    Tracks magnet coil charge/discharge cycles, capacitor bank cycles, and
    crowbar switch operations against their rated design lives.

    APPROXIMATION: rated cycle lives are engineering estimates with no public
    Helion data. See helion/config.py MAGNET_CYCLES_RATED et al.

    Args:
        total_pulses: cumulative FRC pulse count [dimensionless]

    Returns:
        dict with keys: magnet, capacitor, switch — remaining life fractions [0, 1]
    """
    from helion.config import (
        CAP_CYCLES_RATED,
        MAGNET_CYCLES_RATED,
        SWITCH_CYCLES_RATED,
    )
    return {
        "magnet":    max(1.0 - total_pulses / MAGNET_CYCLES_RATED,   0.0),
        "capacitor": max(1.0 - total_pulses / CAP_CYCLES_RATED,      0.0),
        "switch":    max(1.0 - total_pulses / SWITCH_CYCLES_RATED,   0.0),
    }
