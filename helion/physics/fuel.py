# helion/physics/fuel.py — He-3 / D fuel inventory and D-D side reactions.
# Mirrors models/pwr/xenon.py + samarium.py (Bateman chains) at the Helion level.
# Timescale: MICRO/MESO (short ODE) and DAILY/MONTHLY/YEARLY (long-scale quasi-static).
# Spec refs: Eqs II.2.1a-b (fuel depletion ODEs); Eq II.2.2 (He-3 consumption);
#            Eq II.2.3 (D-D side reactions).

from __future__ import annotations

import numpy as np

_HE3_MOLAR_MASS_G_MOL: float = 3.016   # g/mol
_AVOGADRO: float = 6.022e23            # mol⁻¹


def fuel_depletion_rates(
    N_D: float,
    N_He3: float,
    T_keV: float,
    *,
    active: bool = True,
    volume_cm3: float | None = None,
) -> tuple[float, float, float]:
    """
    Short-scale D and He-3 depletion rates during a single pulse burn. Eqs II.2.1a-b

    dN_D/dt   = −R_DHe3 − R_DD_tp − R_DD_he3n
    dN_He3/dt = −R_DHe3

    D-D reactions (Eq II.2.3) are identical-particle reactions → ½ factor to avoid
    double-counting; both branches consume D.

    Args:
        N_D:        deuterium atom count in plasma [atoms]
        N_He3:      He-3 atom count in plasma [atoms]
        T_keV:      ion temperature [keV]
        active:     False during cool-down (no fusion, no depletion)
        volume_cm3: plasma volume [cm³]; None → helion/config default

    Returns:
        dN_D_dt:   dN_D/dt [atoms/s]
        dN_He3_dt: dN_He3/dt [atoms/s]
        N_fus_dt:  total D-He3 fusion reaction rate [reactions/s]
    """
    from helion.config import HELION_VOLUME_CM3
    from helion.physics.reactivity import (
        bosch_hale_sigma_v,
        bosch_hale_sigma_v_dd_he3n,
        bosch_hale_sigma_v_dd_tp,
    )

    if not active or T_keV <= 0.0:
        return 0.0, 0.0, 0.0

    V = volume_cm3 if volume_cm3 is not None else HELION_VOLUME_CM3
    V_safe = max(V, 1.0)
    n_D = N_D / V_safe
    n_He3 = N_He3 / V_safe

    sv_DHe3 = bosch_hale_sigma_v(T_keV)
    sv_DD_tp = bosch_hale_sigma_v_dd_tp(T_keV)
    sv_DD_he3n = bosch_hale_sigma_v_dd_he3n(T_keV)

    # Eq II.2.1: D-He3 cross-reaction (distinguishable species — no ½ factor)
    R_DHe3 = n_D * n_He3 * sv_DHe3 * V_safe         # [reactions/s]
    # Eq II.2.3: D-D branches (identical particles → ½ factor prevents double-counting)
    R_DD_tp = 0.5 * n_D ** 2 * sv_DD_tp * V_safe    # [reactions/s]
    R_DD_he3n = 0.5 * n_D ** 2 * sv_DD_he3n * V_safe  # [reactions/s]

    dN_D_dt = -(R_DHe3 + R_DD_tp + R_DD_he3n)  # Eq II.2.1a
    dN_He3_dt = -R_DHe3                          # Eq II.2.1b

    return dN_D_dt, dN_He3_dt, float(R_DHe3)


def long_scale_fuel_derivatives(
    N_D: float,
    N_He3: float,
    T_burn_keV: float,
    duty: float,
    N_D_supply: float,
    N_He3_supply: float,
) -> tuple[float, float, float]:
    """
    Quasi-static long-scale fuel depletion derivatives for the 1-year lifetime ODE. Eq II.2.1

    Averages over the pulse duty cycle; plasma ODE not re-run at each long-scale point.

    Args:
        N_D:          machine deuterium inventory [atoms]
        N_He3:        machine He-3 inventory [atoms]
        T_burn_keV:   burn temperature (quasi-static) [keV]
        duty:         pulse duty fraction (= R_pulse × pulse_width_s) [dimensionless]
        N_D_supply:   external D feed rate [atoms/s]
        N_He3_supply: external He-3 feed rate [atoms/s]

    Returns:
        dN_D_dt:   dN_D/dt [atoms/s]
        dN_He3_dt: dN_He3/dt [atoms/s]
        R_fus:     time-averaged D-He3 reaction rate [reactions/s]
    """
    dN_D_dt_pulse, dN_He3_dt_pulse, R_fus = fuel_depletion_rates(
        N_D, N_He3, T_burn_keV, active=True
    )
    return (
        dN_D_dt_pulse * duty + N_D_supply,
        dN_He3_dt_pulse * duty + N_He3_supply,
        R_fus * duty,
    )


def pulse_duty_fraction(r_pulse_hz: float, pulse_width_s: float) -> float:
    """
    Fraction of time the plasma is in active burn. Eq II.2.5 supporting

    duty = R_pulse × pulse_width_s

    Args:
        r_pulse_hz:   pulse repetition rate [Hz]
        pulse_width_s: active burn window per pulse [s]

    Returns:
        duty: dimensionless duty fraction [0, 1)
    """
    return min(r_pulse_hz * pulse_width_s, 1.0)


def fusions_per_pulse(
    N_D: float,
    N_He3: float,
    T_burn_keV: float,
    pulse_width_s: float,
) -> float:
    """
    Estimate of D-He3 fusion reactions occurring in one pulse. Eq II.2.2

    Uses static (non-ODE) burn at quasi-static post-compression conditions.

    Args:
        N_D:          plasma D inventory [atoms]
        N_He3:        plasma He-3 inventory [atoms]
        T_burn_keV:   burn temperature [keV]
        pulse_width_s: burn window duration [s]

    Returns:
        N_fus: fusion reactions per pulse [reactions]
    """
    _, _, R_fus = fuel_depletion_rates(N_D, N_He3, T_burn_keV, active=True)
    return R_fus * pulse_width_s


def he3_mass_flow_rate(r_pulse_hz: float, N_fus_per_pulse: float) -> float:
    """
    He-3 consumption mass flow rate at a given pulse rate. Eq II.2.2

    Ṁ_He3 = R_pulse · N_fus_per_pulse · M_He3 / N_A    [g/s]

    Args:
        r_pulse_hz:      pulse repetition rate [Hz]
        N_fus_per_pulse: D-He3 fusions per pulse [reactions]

    Returns:
        mdot_He3: He-3 consumption rate [g/s]
    """
    return r_pulse_hz * N_fus_per_pulse * _HE3_MOLAR_MASS_G_MOL / _AVOGADRO


def dd_neutron_power(N_D: float, T_burn_keV: float, duty: float) -> float:
    """
    Time-averaged neutron power from D-D side reactions. Eq II.2.3

    Used as input to the first-wall damage model (materials.py).

    Args:
        N_D:       deuterium inventory [atoms]
        T_burn_keV: burn temperature [keV]
        duty:      pulse duty fraction [dimensionless]

    Returns:
        P_n_W: time-averaged D-D neutron power [W]
    """
    from helion.config import E_DD_HE3N_J
    from helion.physics.reactivity import bosch_hale_sigma_v_dd_he3n
    from helion.config import HELION_VOLUME_CM3

    V = HELION_VOLUME_CM3
    n_D = N_D / V
    R_DD_he3n = 0.5 * n_D ** 2 * bosch_hale_sigma_v_dd_he3n(T_burn_keV) * V
    # ~75% of D+D→He3+n energy carried by neutron
    P_n_per_reaction = 0.75 * E_DD_HE3N_J
    return R_DD_he3n * P_n_per_reaction * duty


def tritium_buildup_rate(N_D: float, T_burn_keV: float, duty: float) -> float:
    """
    Tritium production rate from D-D branch 1 (T + p). Eq II.2.3

    Args:
        N_D:       deuterium inventory [atoms]
        T_burn_keV: burn temperature [keV]
        duty:      pulse duty fraction [dimensionless]

    Returns:
        dN_T_dt: tritium buildup rate [atoms/s]
    """
    from helion.physics.reactivity import bosch_hale_sigma_v_dd_tp
    from helion.config import HELION_VOLUME_CM3

    V = HELION_VOLUME_CM3
    n_D = N_D / V
    R_DD_tp = 0.5 * n_D ** 2 * bosch_hale_sigma_v_dd_tp(T_burn_keV) * V
    return R_DD_tp * duty
