# physics/tokamak/plant.py — Balance-of-plant: net electric power & engineering gain [T-16].
# Spec ref: TokamakSpec.md [T-16] (S8). HYPOTHETICAL power-cycle overlay: neither ITER nor
# SPARC produces net electricity; eta_electric/eta_aux are user assumptions (UI caption).

from __future__ import annotations

from dataclasses import dataclass

from config import BREM_LOST_FRAC_TOK, ETA_AUX_TOK, ETA_ELECTRIC_TOK


@dataclass(frozen=True)
class PlantOutput:
    """Balance-of-plant power flows. Spec [T-16]. All powers [W]."""

    P_thermal: float    # recoverable thermal power [W]
    P_electric: float   # gross electric power [W]
    P_recirc: float     # wall-plug power to run the heating system [W]
    Q_eng: float        # engineering gain P_electric / P_recirc [-]
    P_brem_lost: float  # bremsstrahlung NOT recovered by the thermal cycle [W]


def plant_output(
    P_fus: float,
    P_aux: float,
    P_brem: float,
    *,
    eta_electric: float = ETA_ELECTRIC_TOK,
    eta_aux: float = ETA_AUX_TOK,
    brem_lost_frac: float = BREM_LOST_FRAC_TOK,
) -> PlantOutput:
    """
    Net electric power, engineering gain. Spec [T-16].

    P_brem_lost = brem_lost_frac * P_brem           (radiation NOT recovered by the plant)
    P_thermal   = P_fus + P_aux - P_brem_lost       (fusion + injected heating recovered as heat)
    P_electric  = eta_electric * P_thermal
    P_recirc    = P_aux / eta_aux                    (wall-plug power for the heating system)
    Q_eng       = P_electric / P_recirc              (> 1 => net electricity)

    Bremsstrahlung is a sink for the PLASMA ([T-15] subtracts it in full) but not for the
    PLANT: the radiation is absorbed by the enclosing first wall and reaches the coolant like
    any other heat, so brem_lost_frac defaults to 0. Subtracting all of P_brem here would
    double-count it as a loss and understate P_electric by ~5%.

    Note: this is a hypothetical commercial power-cycle overlay; ITER/SPARC do not generate
    net electricity. eta_electric and eta_aux are user assumptions.

    Args:
        P_fus:          fusion power [W]
        P_aux:          auxiliary heating power [W]
        P_brem:         bremsstrahlung radiated power [W]
        eta_electric:   thermal->electric conversion efficiency [-]
        eta_aux:        heating-system wall-plug efficiency [-]
        brem_lost_frac: fraction of P_brem not recovered by the cycle [-] (0 = all recovered)
    Returns:
        PlantOutput bundle.
    """
    P_brem_lost = brem_lost_frac * P_brem
    P_thermal = max(P_fus + P_aux - P_brem_lost, 0.0)
    P_electric = eta_electric * P_thermal
    P_recirc = P_aux / eta_aux if eta_aux > 0.0 else float("inf")
    Q_eng = P_electric / P_recirc if P_recirc > 0.0 else 0.0
    return PlantOutput(
        P_thermal=P_thermal, P_electric=P_electric, P_recirc=P_recirc, Q_eng=Q_eng,
        P_brem_lost=P_brem_lost,
    )
