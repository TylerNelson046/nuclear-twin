# physics/msr/safety.py — MSR passive safety: freeze-plug / drain-tank.
# On loss of active cooling/power, a frozen-salt "freeze plug" melts and the fuel salt
# drains by gravity to a subcritical, passively-cooled drain tank. Decay heat is then
# removed passively. Reuses the project's ANS-5.1 decay-heat correlation (single source
# of truth — physics.thermal_hydraulics.decay_heat_fraction via
# models.pwr.thermal.decay_heat_power). Spec ref: MSRSpec.md [M-16a],[M-16b],[M-16c].

from __future__ import annotations

from config import P_RATED_MSR_TH, T_DRAIN_TIME_S_MSR, T_FREEZE_PLUG_MELT_MSR
from models.pwr.thermal import decay_heat_power


def freeze_plug_melted(T_plug_C: float, T_melt_C: float = T_FREEZE_PLUG_MELT_MSR) -> bool:
    """Freeze-plug melt trigger. [M-16a]  True when the plug reaches its melt temperature."""
    return T_plug_C >= T_melt_C


def drain_time_s() -> float:
    """Gravity drain time to the drain tank. [M-16b]  [s]."""
    return T_DRAIN_TIME_S_MSR


def decay_heat_after_drain(t_since_drain_s: float, n_pre: float = 1.0) -> float:
    """
    Passive decay-heat power in the drain tank. [M-16c]

    Reuses the unified ANS-5.1 3-term fission-product decay-heat correlation. P0 is the
    pre-drain fission power (rated × pre-trip power fraction).

    Args:
        t_since_drain_s: time since the salt drained [s]
        n_pre:           pre-trip power fraction [dimensionless]
    Returns:
        P_decay [W]
    """
    return decay_heat_power(t_since_drain_s, P_RATED_MSR_TH * n_pre)


def decay_heat_fraction_after_drain(t_since_drain_s: float) -> float:
    """Decay-heat as a fraction of pre-trip fission power. [M-16c]  [dimensionless]."""
    return decay_heat_power(t_since_drain_s, 1.0)
