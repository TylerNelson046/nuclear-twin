"""Closed-loop fuel breeding and tritium decay — Mode C long scales only.

Implements FaithfulHelionSpec.md §3.8 ([H-14]) lifetime-view terms:

    dN_³He,bred/dt = ½·n_D²·⟨σv⟩_DDn·V  (+ slow T→³He decay, lifetime view only)
    dN_T/dt        = production − burnup − λ_T·N_T   (decay active on long scales)

Pulse-scale integration ignores T→³He decay (12-yr half-life ≫ µs–ms pulse).
"""

from __future__ import annotations

from dataclasses import dataclass

import config as cfg
from physics.helion.reactivity import (
    sigma_v_dd_n_si,
    sigma_v_dd_p_si,
    sigma_v_dt_si,
)


@dataclass(frozen=True)
class BreedingRates:
    """[H-14] Volume-integrated breeding/decay rates [s⁻¹]."""

    dN_n_dt: float
    dN_T_prod_dt: float
    dN_T_net_dt: float
    dN_He3_bred_dt: float
    dN_T_decay_dt: float
    dN_He3_from_T_decay_dt: float


def tritium_decay_rate(N_T: float) -> float:
    """T→³He + e⁻ + ν̄_e decay rate. Mode C only; λ_T from config.

    Args:
        N_T: tritium inventory [atoms or counts]
    Returns:
        −λ_T·N_T [s⁻¹] (loss from tritium inventory)
    """
    return -cfg.HELION_LAMBDA_TRITIUM * max(float(N_T), 0.0)


def he3_from_tritium_decay(N_T: float) -> float:
    """³He production rate from tritium beta decay. Mode C only.

    Args:
        N_T: tritium inventory [atoms]
    Returns:
        +λ_T·N_T [s⁻¹] (gain to ³He inventory)
    """
    return cfg.HELION_LAMBDA_TRITIUM * max(float(N_T), 0.0)


def breeding_rates(
    n_D: float,
    n_He3: float,
    n_T: float,
    T_i_keV: float,
    V: float,
    *,
    include_tritium_decay: bool = False,
    N_T_inventory: float = 0.0,
) -> BreedingRates:
    """[H-14] Fusion breeding rates with optional T decay (Mode C long scales).

    Args:
        n_D, n_He3, n_T: species densities [m⁻³]
        T_i_keV: ion temperature [keV]
        V: separatrix volume [m³]
        include_tritium_decay: activate λ_T terms (lifetime view only)
        N_T_inventory: bulk tritium inventory for decay [atoms]
    Returns:
        BreedingRates with all channel rates [s⁻¹]
    """
    if T_i_keV <= 0.0 or V <= 0.0:
        return BreedingRates(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

    R_DDn = 0.5 * n_D ** 2 * sigma_v_dd_n_si(T_i_keV)
    R_DDp = 0.5 * n_D ** 2 * sigma_v_dd_p_si(T_i_keV)
    R_DT = n_D * n_T * sigma_v_dt_si(T_i_keV) if n_T > 0.0 else 0.0

    dN_n = (R_DDn + R_DT) * V
    dN_T_prod = R_DDp * V
    dN_T_net = (R_DDp - R_DT) * V
    dN_He3_bred = R_DDn * V

    dN_T_decay = 0.0
    dN_He3_decay = 0.0
    if include_tritium_decay:
        dN_T_decay = tritium_decay_rate(N_T_inventory)
        dN_He3_decay = he3_from_tritium_decay(N_T_inventory)
        dN_T_net += dN_T_decay

    return BreedingRates(
        dN_n_dt=dN_n,
        dN_T_prod_dt=dN_T_prod,
        dN_T_net_dt=dN_T_net,
        dN_He3_bred_dt=dN_He3_bred,
        dN_T_decay_dt=dN_T_decay,
        dN_He3_from_T_decay_dt=dN_He3_decay,
    )
