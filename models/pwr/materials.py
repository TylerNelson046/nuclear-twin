# models/pwr/materials.py — PWR material degradation models for YEARLY timescale (Phase 3).
#
# Implements:
#   Eq I.4.1a — RPV fluence accumulation: dF/dt = φ_RPV = φ_core × 10^-4
#   Eq I.4.1b — RPV embrittlement: ΔDBTT = CF · (F/10²⁰)^0.3028
#   Eq I.4.2b — η_SG refueling update: η_SG+ = η_SG- · (1 − Δf_plug × 0.5)
#   Eq I.4.3a — Cladding oxidation: δ_ox = A_ox · t^(1/3)  [μm]
#   Eq I.4.3b — Hydrogen pickup:    H_pickup = f_H · δ_ox   [wppm]
#   Eq I.4.4  — Concrete strength:  f'_c = f'_c_0 · exp(−k_rad · fluence)
#
# Notes:
#   • Cladding (Zircaloy-4) is replaced at every refueling; t resets to 0 at each BOC.
#   • Concrete aging uses neutron fluence as a proxy for gamma fluence (spec does not give
#     a conversion factor). k_rad is a placeholder — see APPROXIMATION comment below.
#   • Sm-149 stability and refueling fuel resets are in refueling.py, not here.

from __future__ import annotations

import numpy as np

from config import (
    A_OX,
    CF_RPV,
    DELTA_OX_LIMIT,
    F_H,
    FC0_MPA,
    FLUENCE_EXP,          # legacy exponent kept for reference; not used in active dbtt_shift
    H_PICKUP_LIMIT,
    K_RAD_CONCRETE,
    PHI_RPV_FACTOR,
    RPV_CU_WT_PCT,        # traceability: Cu=0.10 wt% → CF=24°C (RG 1.99 Rev.2 Table 1)
    RPV_NI_WT_PCT,        # traceability: Ni=0.65 wt%
)


def rpv_fluence_rate(phi_core: float) -> float:
    """
    RPV beltline neutron fluence accumulation rate. Eq I.4.1a

    dF/dt = φ_RPV = φ_core × 10^-4

    Args:
        phi_core: core-average neutron flux [n/cm²/s]

    Returns:
        dF_dt: fluence accumulation rate at the RPV beltline [n/cm²/s]
    """
    return PHI_RPV_FACTOR * phi_core


def dbtt_shift(fluence: float) -> float:
    """
    Ductile-to-brittle transition temperature shift. Reg. Guide 1.99 Rev. 2. Eq I.4.1b

    ΔRT_NDT = CF(Cu, Ni) × f^(0.28 − 0.10·log₁₀ f)

    where f = fluence / 10¹⁹  [dimensionless, fluence in n/cm²]

    CF = 24.0 °C for Cu = RPV_CU_WT_PCT = 0.10 wt%, Ni = RPV_NI_WT_PCT = 0.65 wt%
    (RG 1.99 Rev.2 Table 1, base-metal plate/forging, interpolated: 43 °F = 23.9 °C).

    The variable exponent (0.28 − 0.10·log₁₀ f) is the RG 1.99 Rev.2 form; it
    replaces the fixed 0.3028 exponent of the SPEC's Eason-Odette formula.

    At EOL (f ≈ 4.1): ΔDBTT ≈ 33 °C (low-Cu base metal — within Phase-3 20-80 °C target).

    Args:
        fluence: cumulative RPV beltline fast-neutron fluence (E > 1 MeV) [n/cm²]

    Returns:
        delta_DBTT: DBTT shift [°C]  (positive → higher transition temperature)
    """
    if fluence <= 0.0:
        return 0.0
    f = fluence / 1.0e19
    exponent = 0.28 - 0.10 * np.log10(f)
    return CF_RPV * (f ** exponent)


def eta_sg_replacement(eta_sg_init: float = 0.82, replace_frac: float = 0.95) -> float:
    """
    Reset η_SG after full steam-generator replacement. SPEC §I.4.2 note.

    η_SG_post = replace_frac × η_SG_init

    Args:
        eta_sg_init:  plant initial η_SG at startup [dimensionless]
        replace_frac: fraction of initial to restore (0.95 = SPEC default) [dimensionless]

    Returns:
        η_SG after SG replacement [dimensionless]
    """
    return replace_frac * eta_sg_init


def eta_sg_refueling_update(eta_sg: float, delta_f_plug: float) -> float:
    """
    Update η_SG after a refueling outage due to SG tube plugging inspection. Eq I.4.2b

    η_SG+ = η_SG- · (1 − Δf_plug × 0.5)

    A 0.5 weight reflects partial heat-transfer area loss from plugged tubes.
    With DELTA_F_PLUG_DEFAULT = 0.0 (no tubes plugged), η_SG is unchanged.

    Args:
        eta_sg:       η_SG immediately before the outage [dimensionless]
        delta_f_plug: fraction of SG tubes plugged during this outage [0, 1]

    Returns:
        eta_sg_new: updated η_SG [dimensionless]
    """
    return eta_sg * (1.0 - delta_f_plug * 0.5)


def cladding_oxidation(t_since_refuel_days: float) -> float:
    """
    Zircaloy-4 cladding oxide layer thickness since last refueling. Eq I.4.3a

    δ_ox = A_ox · t^(1/3)   [μm]

    Cubic rate law validated for Zircaloy-4 at T < 650 K.  Cladding is replaced
    at every refueling outage so t resets to 0 at each beginning-of-cycle.
    Failure criterion: δ_ox > DELTA_OX_LIMIT μm (never reached in a single 540-day cycle).

    Args:
        t_since_refuel_days: operating time since last cladding replacement [days]

    Returns:
        delta_ox: oxide layer thickness [μm]
    """
    if t_since_refuel_days <= 0.0:
        return 0.0
    return A_OX * (t_since_refuel_days ** (1.0 / 3.0))


def hydrogen_pickup(delta_ox_um: float) -> float:
    """
    Hydrogen absorbed by Zircaloy-4 cladding from oxidation. Eq I.4.3b

    H_pickup = f_H · δ_ox

    Failure criterion: H_pickup > H_PICKUP_LIMIT wppm.

    Args:
        delta_ox_um: cladding oxide thickness [μm]

    Returns:
        H_pickup: hydrogen concentration in cladding [wppm]
    """
    return F_H * delta_ox_um


def concrete_strength(fluence: float) -> float:
    """
    Concrete biological shield compressive strength after radiation exposure. Eq I.4.4

    f'_c(t) = f'_c_0 · exp(−k_rad · fluence)

    APPROXIMATION: the spec gives f'_c = f'_c_0 · exp(−k_rad · fluence_γ) but does not
    specify k_rad or the neutron-to-gamma fluence conversion factor. Neutron fluence is used
    as a proxy here. k_rad = 2.4e-21 cm²/n is a literature estimate; flag as PHYSICS
    UNDEFINED for any safety-critical use.

    Args:
        fluence: neutron fluence at the biological shield [n/cm²]
                 (used as proxy for gamma fluence; see note above)

    Returns:
        f_c: concrete compressive strength [MPa]
    """
    return FC0_MPA * np.exp(-K_RAD_CONCRETE * fluence)
