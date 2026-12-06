# physics/tokamak/losses.py — Fuel dilution, bremsstrahlung, transport loss [T-9]..[T-11].
# Spec ref: TokamakSpec.md [T-9] (quasineutrality/dilution), [T-10] (bremsstrahlung),
#           [T-11] (transport). Invariants INV-T5 (f_DT<=1), INV-T6 (P_brem>=0 sink).

from __future__ import annotations

from dataclasses import dataclass

import math

from config import C_BREM_TOK, Z_HE_TOK, Z_IMP_TOK


@dataclass(frozen=True)
class Composition:
    """Plasma composition from quasineutrality + Z_eff. Spec [T-9]."""

    n_DT: float     # deuterium+tritium fuel density [m^-3]
    n_imp: float    # lumped impurity density [m^-3]
    n_He: float     # helium-ash density [m^-3]
    n_i: float      # total ion density n_DT + n_He + n_imp [m^-3]
    f_DT: float     # fuel fraction n_DT / n_e [-] (<= 1, INV-T5)


def fuel_composition(n_e: float, n_He: float, Z_eff: float,
                     Z_imp: float = Z_IMP_TOK) -> Composition:
    """
    Solve quasineutrality + Z_eff for the D-T fuel dilution. Spec [T-9].

    Charge balance:   n_e = n_DT + Z_He*n_He + Z_imp*n_imp
    Z_eff:            Z_eff*n_e = n_DT + Z_He^2*n_He + Z_imp^2*n_imp
    Eliminate n_DT:   n_imp = [(Z_eff-1)*n_e - (Z_He^2 - Z_He)*n_He] / (Z_imp^2 - Z_imp)

    Helium ash (Z=2) and a lumped impurity (Z_imp) both dilute the fuel and raise Z_eff.
    Guards: n_imp, n_DT clamped to >= 0 (dilution can only remove fuel, INV-T5).

    Args:
        n_e:   electron (line-average) density [m^-3]
        n_He:  helium-ash density [m^-3]
        Z_eff: effective charge [-] (>= 1)
        Z_imp: lumped impurity charge [-]
    Returns:
        Composition with n_DT, n_imp, n_i, f_DT.
    """
    z_he = Z_HE_TOK
    he_term = (z_he**2 - z_he) * n_He          # helium's contribution to Z_eff excess
    denom = Z_imp**2 - Z_imp
    n_imp = ((Z_eff - 1.0) * n_e - he_term) / denom if denom > 0.0 else 0.0
    n_imp = max(n_imp, 0.0)
    n_DT = n_e - z_he * n_He - Z_imp * n_imp
    n_DT = max(n_DT, 0.0)
    n_i = n_DT + n_He + n_imp
    f_DT = n_DT / n_e if n_e > 0.0 else 0.0
    return Composition(n_DT=n_DT, n_imp=n_imp, n_He=n_He, n_i=n_i, f_DT=f_DT)


def bremsstrahlung_power(n_e: float, T_keV: float, Z_eff: float, volume: float) -> float:
    """
    Total bremsstrahlung radiated power. Spec [T-10] (Wesson, S6). Sink only (INV-T6).

    P_brem = C_brem * Z_eff * n_e^2 * sqrt(T) * V

    Args:
        n_e:    electron density [m^-3]
        T_keV:  electron temperature [keV]
        Z_eff:  effective charge [-]
        volume: plasma volume [m^3]
    Returns:
        P_brem: radiated power [W] (>= 0)
    """
    if T_keV <= 0.0:
        return 0.0
    return C_BREM_TOK * Z_eff * n_e**2 * math.sqrt(T_keV) * volume


def transport_loss(W: float, tau_E: float) -> float:
    """
    Conduction/convection (confinement) loss. Spec [T-11].

    P_loss = W / tau_E

    Args:
        W:     plasma thermal energy [J]
        tau_E: energy confinement time [s]
    Returns:
        P_loss: transport loss power [W]
    """
    if tau_E <= 0.0:
        raise ValueError(f"tau_E must be positive, got {tau_E}")
    return W / tau_E
