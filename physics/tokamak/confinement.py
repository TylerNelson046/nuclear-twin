# physics/tokamak/confinement.py — IPB98(y,2) energy-confinement scaling [T-8].
# Spec ref: TokamakSpec.md [T-8] (S2). ELMy H-mode multi-machine regression.
# Invariant INV-T3: tau_E strictly decreasing in P_heat (power degradation, exp -0.69).

from __future__ import annotations

from config import (
    IPB98_COEFF,
    IPB98_EXP_B,
    IPB98_EXP_EPS,
    IPB98_EXP_IP,
    IPB98_EXP_KAPPA,
    IPB98_EXP_M,
    IPB98_EXP_N,
    IPB98_EXP_P,
    IPB98_EXP_R,
    M_I_DT_AMU,
)
from physics.tokamak.machines import Machine

# Floor on heating power fed to the scaling law: P_heat -> 0 sends tau_E -> inf
# (unphysical). Keep a small positive floor so a de-energized plasma stays finite.
_P_HEAT_FLOOR_MW: float = 0.1


def confinement_time(machine: Machine, n_e: float, P_heat_MW: float, H98: float = 1.0) -> float:
    """
    Energy confinement time from the IPB98(y,2) ELMy H-mode scaling. Spec [T-8] (S2).

    tau_E = H98 * C_98 * Ip^0.93 * B0^0.15 * P_heat^-0.69 * n19^0.41
                       * R0^1.97 * M_i^0.19 * kappa^0.78 * eps^0.58

    P_heat is the net power crossing the plasma (loss power) in MW; the -0.69 exponent
    is the power-degradation self-limiting mechanism (INV-T3).

    Args:
        machine:   reference-design parameter set
        n_e:       electron density [m^-3]
        P_heat_MW: net heating (loss) power [MW]
        H98:       H-mode confinement quality multiplier [-] (1.0 = standard H-mode)
    Returns:
        tau_E: energy confinement time [s]
    """
    P = max(P_heat_MW, _P_HEAT_FLOOR_MW)
    n19 = n_e / 1.0e19
    tau = (
        IPB98_COEFF
        * machine.Ip**IPB98_EXP_IP
        * machine.B0**IPB98_EXP_B
        * P**IPB98_EXP_P
        * n19**IPB98_EXP_N
        * machine.R0**IPB98_EXP_R
        * M_I_DT_AMU**IPB98_EXP_M
        * machine.kappa**IPB98_EXP_KAPPA
        * machine.epsilon**IPB98_EXP_EPS
    )
    return H98 * tau
