# physics/tokamak/fusion.py — D-T fusion reactivity & power [T-6],[T-7].
# Spec ref: TokamakSpec.md [T-6] (Bosch-Hale <sigma v>, reused), [T-7] (P_fus/alpha/neutron).
# Invariant INV-T4: P_alpha + P_n = P_fus; f_alpha = E_alpha/E_DT is a pure constant.

from __future__ import annotations

from dataclasses import dataclass

from config import E_DT_J_TOK, F_ALPHA_TOK, PROFILE_PEAKING_TOK
from physics.helion.reactivity import sigma_v_dt_si


@dataclass(frozen=True)
class FusionPower:
    """Fusion power breakdown at one operating point. Spec [T-7]."""

    R_fus: float    # volumetric reaction rate [reactions/m^3/s]
    P_fus: float    # total fusion power [W]
    P_alpha: float  # alpha (self-heating) power [W]
    P_n: float      # neutron power (escapes to wall) [W]


def reactivity_dt(T_keV: float) -> float:
    """
    D-T thermal reactivity <sigma v>. Spec [T-6] (Bosch-Hale, S3).

    Reuses the validated Helion Bosch-Hale implementation ([H-12] == S3);
    do NOT re-derive.

    Args:
        T_keV: ion temperature [keV]
    Returns:
        <sigma v>_DT [m^3/s]
    """
    if T_keV <= 0.0:
        return 0.0
    return sigma_v_dt_si(T_keV)


def fusion_power(n_DT: float, T_keV: float, volume: float,
                 f_prof: float = PROFILE_PEAKING_TOK) -> FusionPower:
    """
    Fusion, alpha, and neutron power for a 50:50 D-T plasma. Spec [T-7].

    n_D = n_T = n_DT/2  ->  R_fus = f_prof * (n_DT^2 / 4) * <sigma v>_DT
    P_fus = R_fus * E_DT * V ;  P_alpha = f_alpha*P_fus ;  P_n = (1-f_alpha)*P_fus

    The profile-peaking factor f_prof ([CAL], config.PROFILE_PEAKING_TOK) corrects the flat
    volume-average for real peaked n,T profiles; it applies to the fusion rate (and hence to
    alpha production consistently, INV-T4). Neutron/alpha split is a pure constant.

    Args:
        n_DT:   deuterium+tritium fuel density [m^-3]
        T_keV:  temperature [keV]
        volume: plasma volume [m^3]
        f_prof: profile-peaking factor [-] (per-machine; default PROFILE_PEAKING_TOK)
    Returns:
        FusionPower breakdown [W].
    """
    sv = reactivity_dt(T_keV)
    R_fus = f_prof * 0.25 * n_DT**2 * sv     # reactions / m^3 / s (profile-corrected)
    P_fus = R_fus * E_DT_J_TOK * volume         # W
    P_alpha = F_ALPHA_TOK * P_fus
    P_n = (1.0 - F_ALPHA_TOK) * P_fus
    return FusionPower(R_fus=R_fus, P_fus=P_fus, P_alpha=P_alpha, P_n=P_n)
