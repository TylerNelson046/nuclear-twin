# physics/msr/burnup.py — MSR burnup with continuous online fuel makeup.
# The MSR signature fuel cycle: fresh UF4 is fed continuously to hold excess reactivity
# near zero, so there is NO refueling outage, NO soluble-boron letdown curve, and NO
# BOC→EOC reactivity cliff. Burnup accumulates smoothly; capacity factor stays high.
# Timescale: DAILY → YEARLY. Spec ref: MSRSpec.md [M-11a],[M-11b],[M-11c].

from __future__ import annotations

def burnup_rate(P_W: float, M_HM_tonnes: float) -> float:
    """
    Core-average burnup accumulation rate. [M-11a]  dBU/dt = P / M_HM.

    BU is in MWd/tU: (P[MW] / M_HM[t]) gives MW/tU = MWd/tU per day; /86400 → per second.

    Args:
        P_W:          thermal power [W]
        M_HM_tonnes:  heavy-metal mass in the salt [t]
    Returns:
        dBU/dt [MWd/tU per s]
    """
    P_MW = P_W / 1e6
    return (P_MW / M_HM_tonnes) / 86400.0


def makeup_feed_rate(burn_rate_atoms_s: float) -> float:
    """
    Online fissile makeup feed that exactly offsets burnout to hold k≈1. [M-11c]

    F_feed = fissile destruction rate ⇒ net fissile inventory (and excess reactivity)
    is held constant. This is what removes the PWR-style boron letdown / EOC cliff.

    Args:
        burn_rate_atoms_s: fissile destruction rate σ_a·φ·N [atoms/cm^3/s]
    Returns:
        F_feed [atoms/cm^3/s]
    """
    return burn_rate_atoms_s


def excess_reactivity_swing(feed_matches_burn: bool) -> float:
    """
    Excess-reactivity swing over a cycle. [M-11c]

    With continuous makeup matched to burnout, the swing is ~0 (no cliff). Returned as a
    diagnostic: 0.0 when makeup is on, a nonzero placeholder otherwise.

    Args:
        feed_matches_burn: True when online makeup offsets burnout
    Returns:
        Δρ_excess over a cycle [dk/k]
    """
    return 0.0 if feed_matches_burn else float("nan")


def conversion_ratio_enriched(sigma_c_u238_phi_N: float, sigma_a_fissile_phi_N: float) -> float:
    """
    Conversion ratio for the enriched-U cycle (always < 1). [M-11]

    CR = (fissile produced from U-238 capture) / (fissile destroyed). For the thorium
    breeder cycle use fuel_cycle.breeding_ratio() [M-20] instead.

    Args:
        sigma_c_u238_phi_N: fertile capture rate [atoms/cm^3/s]
        sigma_a_fissile_phi_N: fissile absorption rate [atoms/cm^3/s]
    Returns:
        CR [dimensionless]
    """
    if sigma_a_fissile_phi_N <= 0.0:
        return 0.0
    return sigma_c_u238_phi_N / sigma_a_fissile_phi_N
