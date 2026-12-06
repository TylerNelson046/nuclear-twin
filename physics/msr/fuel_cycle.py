# physics/msr/fuel_cycle.py — MSR thorium fuel cycle (Th-232 → Pa-233 → U-233).
# Optional, enabled only when fuel_cycle = THORIUM. Adds a long-scale breeding chain on
# top of the (unchanged-in-form) short-scale kinetics, which switch to the U-233 delayed
# set via kinetics.delayed_neutron_set() [M-18]. Thermal U-233 (η≈2.29) can breed from
# Th-232 in a thermal spectrum — the reason thorium MSRs exist.
# Timescale: DAILY → YEARLY. Spec ref: MSRSpec.md [M-18]..[M-21].

from __future__ import annotations

from config import (
    CR_TARGET_THORIUM,
    LAMBDA_PA233,
    SIGMA_A_PA233,
    SIGMA_A_U233,
    SIGMA_C_TH232,
)


def breeding_chain_derivatives(
    N_Th: float,
    N_Pa: float,
    N_U3: float,
    phi: float,
    F_feed_Th: float = 0.0,
    F_feed_U3: float = 0.0,
    pa_to_decay_tank: bool = True,
) -> tuple[float, float, float]:
    """
    Th-232 → Pa-233 → U-233 breeding chain (long scale). [M-19a],[M-19b],[M-19c]

    dN_Th/dt = −σ_a,Th φ N_Th + F_feed_Th
    dN_Pa/dt =  σ_c,Th φ N_Th − λ_Pa N_Pa − (1−p_tank)·σ_a,Pa φ N_Pa
    dN_U3/dt =  λ_Pa N_Pa − σ_a,U3 φ N_U3 + F_feed_U3

    The 27-day Pa-233 half-life (λ_Pa) means U-233 keeps building for WEEKS after shutdown
    (φ→0 stops capture but λ_Pa·N_Pa continues) — the "protactinium reserve". Diverting Pa
    to a shielded decay tank (pa_to_decay_tank=True) removes its parasitic capture term,
    improving the breeding ratio ("the protactinium problem").

    Args:
        N_Th, N_Pa, N_U3:  number densities [atoms/cm^3]
        phi:               thermal flux [n/cm^2/s]
        F_feed_Th:         Th-232 feed rate [atoms/cm^3/s]
        F_feed_U3:         U-233 external feed rate [atoms/cm^3/s]
        pa_to_decay_tank:  divert Pa-233 out of the flux (removes parasitic capture)
    Returns:
        (dN_Th/dt, dN_Pa/dt, dN_U3/dt) [atoms/cm^3/s]
    """
    p_tank = 1.0 if pa_to_decay_tank else 0.0
    dN_Th = -SIGMA_C_TH232 * phi * N_Th + F_feed_Th
    dN_Pa = SIGMA_C_TH232 * phi * N_Th - LAMBDA_PA233 * N_Pa - (1.0 - p_tank) * SIGMA_A_PA233 * phi * N_Pa
    dN_U3 = LAMBDA_PA233 * N_Pa - SIGMA_A_U233 * phi * N_U3 + F_feed_U3
    return dN_Th, dN_Pa, dN_U3


def breeding_ratio(N_Th: float, N_U3: float, phi: float) -> float:
    """
    Conversion / breeding ratio. [M-20]  CR = (Th capture) / (U-233 absorption).

    CR = σ_c,Th φ N_Th / (σ_a,U3 φ N_U3). CR > 1 ⇒ net breeder. The thorium inventory
    N_Th is a design choice sized to the target CR (neutron-economy-limited); see
    initial_breeding_inventory().

    Args:
        N_Th, N_U3: number densities [atoms/cm^3]
        phi:        thermal flux [n/cm^2/s]
    Returns:
        CR [dimensionless]; 0 if no fissile present
    """
    denom = SIGMA_A_U233 * phi * N_U3
    if denom <= 0.0:
        return 0.0
    return SIGMA_C_TH232 * phi * N_Th / denom


def initial_breeding_inventory(N_U3_0: float, cr_target: float = CR_TARGET_THORIUM) -> float:
    """
    Thorium inventory sized to a target beginning-of-life breeding ratio. [M-20] [CAL]

    In a 0D point model CR is fundamentally set by neutron economy (thermal U-233 η≈2.29
    leaves ~1.05 neutrons for breeding after losses). We encode that design intent by
    sizing the loaded thorium so CR(t=0) = cr_target:
        N_Th_0 = cr_target · σ_a,U3 · N_U3_0 / σ_c,Th

    Args:
        N_U3_0:    initial U-233 (fissile) number density [atoms/cm^3]
        cr_target: target beginning-of-life breeding ratio [dimensionless]
    Returns:
        N_Th_0 [atoms/cm^3]
    """
    return cr_target * SIGMA_A_U233 * N_U3_0 / SIGMA_C_TH232


def protactinium_reserve_reactivity(N_Pa: float, k_worth: float) -> float:
    """
    "Reactivity in the pipeline" from the current Pa-233 that will still decay to U-233. [M-21]

    Diagnostic only (drives the post-shutdown build-in KPI); NOT a short-scale ODE input.

    Args:
        N_Pa:    Pa-233 number density [atoms/cm^3]
        k_worth: reactivity worth per unit U-233 density that Pa will become [dk/k per atom/cm^3]
    Returns:
        Δρ reserve [dk/k]
    """
    return k_worth * N_Pa
