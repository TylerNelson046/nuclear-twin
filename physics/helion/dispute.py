"""Lackner dispute plot — rendering the contested critique from our own engine.

Derived-diagnostics layer (FaithfulHelionSpec.md §2c; HelionTwoModeSpec.md §5.3). Adds
NO state variable and NO ODE RHS term. It evaluates the two governing power densities
already in the model — ion→electron equipartition P_ei [H-9] (``equipartition_power``)
and fusion power P_fus [H-13] (``fusion_power_density``) — across a T_i sweep at
representative compressed burn density, EVALUATED AT THE ASSUMED GAIN RATIO
T_i/T_e = ``TI_TE_RATIO_CEILING`` (the Kirtley & Milroy value, S6, that Lackner contests).

This independently reproduces Lackner et al. (2026, S5 / R7a): granting the optimistic
ratio, classical e-i equipartition still drains the ion channel faster than fusion
refills it — P_ei > P_fus across the reactor-temperature band, by ~1 order at 100 keV
and ~2 orders at 40 keV (S5). That ordering is the structural reason the load-bearing
high T_i/T_e is disputed (the ratio cannot be a fixed point if its own drain dominates
the heating that would sustain it). This stays neutral: it is a 0D-closure reproduction
of a published controversy, NOT a verdict on the real device (FaithfulHelionSpec.md §1).

Density note: P_ei/P_fus is ~independent of the chosen burn density. P_ei ∝ n_e·n_i
(ν_ε^{ie} ∝ n_i in [H-9]) while P_fus ∝ n_i² ([H-13]), so the ratio ∝ n_e/n_i ≈ const
by quasineutrality [H-1]. ``HELION_DISPUTE_N_E_BURN`` therefore sets only the absolute
W/m³ scale of the plotted curves, not the contested ordering.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

import config as cfg
from physics.helion.equipartition import equipartition_power
from physics.helion.fusion_power import fusion_power_density

_DISPUTE_DISCLAIMER = (
    "Rendered from this model's own [H-9] (P_ei) and [H-13] (P_fus) at the assumed "
    "gain ratio T_i/T_e = "
    f"{cfg.TI_TE_RATIO_CEILING:.0f} (Kirtley & Milroy, S6). It reproduces the Lackner "
    "(2026, S5) critique — equipartition drain exceeds fusion power across the reactor "
    "band — the structural reason the high ratio is contested. A 0D-closure reproduction "
    "of a published dispute, NOT a verdict on Helion's physical device (§1)."
)


def burn_densities(n_e: float) -> tuple[float, float]:
    """[H-1] Split a burn electron density into D and ³He densities at the LOCKED mix.

    Quasineutrality n_e = Z_D·n_D + Z_He3·n_He3 with the §2d fuel-number fractions
    (``HELION_FUEL_MIX``): n_D = f_D·n_ion, n_He3 = f_He3·n_ion, so
        n_ion = n_e / (Z_D·f_D + Z_He3·f_He3).

    Args:
        n_e:  electron number density [m⁻³]
    Returns:
        (n_D, n_He3): ion number densities [m⁻³]
    """
    f_D = cfg.HELION_FUEL_MIX_D
    f_He3 = cfg.HELION_FUEL_MIX_HE3
    charge_weight = cfg.HELION_Z_D * f_D + cfg.HELION_Z_HE3 * f_He3
    n_ion = n_e / charge_weight
    return f_D * n_ion, f_He3 * n_ion


def dispute_curves(
    T_i_keV: NDArray[np.float64],
    ratio: float,
    n_e_burn: float,
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    """[H-9]/[H-13] Equipartition drain and fusion power across a T_i sweep. §5.3.

    For each T_i the electron temperature is the assumed-ratio split T_e = T_i/ratio
    (the contested gain assumption, not a model output), and both power densities are
    evaluated at the same burn-representative composition (``burn_densities(n_e_burn)``).
    P_fus uses the raw [H-13] branch sum (``calibrated=False``) so the comparison is the
    physics floor, not a profile-scaled engineering number.

    Args:
        T_i_keV:   ion-temperature grid [keV]
        ratio:     assumed T_i/T_e (the Lackner-contested gain assumption) [—]
        n_e_burn:  burn-representative electron density [m⁻³]
    Returns:
        (P_ei_Wm3, P_fus_Wm3, ratio_array): power densities [W/m³] and P_ei/P_fus [—]
    """
    if ratio <= 0.0:
        raise ValueError(f"assumed T_i/T_e ratio must be > 0, got {ratio}")
    n_D, n_He3 = burn_densities(n_e_burn)
    T_i_keV = np.asarray(T_i_keV, dtype=np.float64)

    P_ei = np.empty_like(T_i_keV)
    P_fus = np.empty_like(T_i_keV)
    for k, Ti in enumerate(T_i_keV):
        Te = float(Ti) / ratio
        P_ei[k] = equipartition_power(n_D, n_He3, 0.0, float(Ti), Te)
        P_fus[k] = fusion_power_density(n_D, n_He3, 0.0, float(Ti)).P_total

    with np.errstate(divide="ignore", invalid="ignore"):
        ratio_arr = np.where(P_fus > 0.0, P_ei / P_fus, np.inf)
    return P_ei, P_fus, ratio_arr


def ratio_at(T_i_keV: float, ratio: float, n_e_burn: float) -> float:
    """[H-9]/[H-13] P_ei/P_fus at a single T_i (for anchor-point sanity vs S5). §5.3.

    Args:
        T_i_keV:   ion temperature [keV]
        ratio:     assumed T_i/T_e [—]
        n_e_burn:  burn-representative electron density [m⁻³]
    Returns:
        P_ei/P_fus [—]; +inf if P_fus vanishes
    """
    pei, pfus, r = dispute_curves(np.array([T_i_keV], dtype=np.float64), ratio, n_e_burn)
    return float(r[0])


@dataclass(frozen=True)
class LacknerDispute:
    """§5.3 Lackner dispute plot — P_ei vs P_fus rendered from [H-9]/[H-13] at the
    assumed gain ratio, with the published S5 critique points for comparison."""

    T_i_keV: NDArray[np.float64]        # ion-temperature sweep [keV]
    P_ei_Wm3: NDArray[np.float64]       # [H-9] equipartition drain [W/m³]
    P_fus_Wm3: NDArray[np.float64]      # [H-13] fusion power [W/m³]
    ratio_array: NDArray[np.float64]    # P_ei/P_fus across the sweep [—]
    assumed_ratio: float                # T_i/T_e used (TI_TE_RATIO_CEILING, S6) [—]
    n_e_burn: float                     # burn-representative density [m⁻³]
    # Lackner's published figures (S5): (T_i, published P_ei/P_fus, this-model P_ei/P_fus)
    ref_40keV: tuple[float, float, float]
    ref_100keV: tuple[float, float, float]
    pei_exceeds_pfus_in_band: bool      # validation: P_ei > P_fus across the whole sweep
    disclaimer: str = _DISPUTE_DISCLAIMER


def evaluate_lackner_dispute(
    ratio: float = cfg.TI_TE_RATIO_CEILING,
    n_e_burn: float = cfg.HELION_DISPUTE_N_E_BURN,
    T_i_min_keV: float = cfg.HELION_DISPUTE_TI_MIN_KEV,
    T_i_max_keV: float = cfg.HELION_DISPUTE_TI_MAX_KEV,
    n_points: int = cfg.HELION_DISPUTE_N_POINTS,
) -> LacknerDispute:
    """§5.3 — render the Lackner dispute from [H-9]/[H-13] over the default T_i band.

    Defaults reproduce the published critique: the assumed gain ratio
    (``TI_TE_RATIO_CEILING``, S6) at burn density (``HELION_DISPUTE_N_E_BURN``) over the
    Bosch-Hale-validated T_i band. The two S5 anchor points (40 keV, 100 keV) are
    attached with both the published ratio and this model's computed ratio for sanity
    comparison (same order of magnitude expected — different closure assumptions).

    Args:
        ratio:        assumed T_i/T_e (the contested gain assumption) [—]
        n_e_burn:     burn-representative electron density [m⁻³]
        T_i_min_keV:  sweep lower bound [keV]
        T_i_max_keV:  sweep upper bound [keV]
        n_points:     sweep resolution [—]
    Returns:
        LacknerDispute with curves, anchor comparisons, and the band-ordering flag
    """
    T_i = np.linspace(T_i_min_keV, T_i_max_keV, int(n_points))
    P_ei, P_fus, ratio_arr = dispute_curves(T_i, ratio, n_e_burn)

    ref40_Ti, ref40_pub = cfg.HELION_LACKNER_REF_40KEV
    ref100_Ti, ref100_pub = cfg.HELION_LACKNER_REF_100KEV
    model_40 = ratio_at(ref40_Ti, ratio, n_e_burn)
    model_100 = ratio_at(ref100_Ti, ratio, n_e_burn)

    return LacknerDispute(
        T_i_keV=T_i,
        P_ei_Wm3=P_ei,
        P_fus_Wm3=P_fus,
        ratio_array=ratio_arr,
        assumed_ratio=float(ratio),
        n_e_burn=float(n_e_burn),
        ref_40keV=(float(ref40_Ti), float(ref40_pub), float(model_40)),
        ref_100keV=(float(ref100_Ti), float(ref100_pub), float(model_100)),
        pei_exceeds_pfus_in_band=bool(np.all(P_ei > P_fus)),
    )
