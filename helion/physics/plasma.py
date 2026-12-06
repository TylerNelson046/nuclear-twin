# helion/physics/plasma.py — FRC plasma energy balance ODE and temperature diagnostics.
# Mirrors models/pwr/thermal.py (thermal node ODEs) at the Helion level.
# Timescale: MICRO/MESO — full ODE active inside the pulse window.
# Spec refs: Eqs II.1.2a-c (plasma energy balance); Eq II.1.3 (temperature ODE).

from __future__ import annotations

from helion.config import E_DHE3_J, KEV_TO_J

# n_e / n_i ratio for quasi-neutral 50/50 D(Z=1) / He-3(Z=2) mix:
# n_e = n_D·1 + n_He3·2 = n_i/2 + n_i = 3/2 · n_i
_N_E_RATIO: float = 1.5


def plasma_energy(n: float, T_keV: float, volume_cm3: float) -> float:
    """
    Thermal plasma energy from density, temperature, and volume. Eq II.1.2a

    W = (3/2) · n · k_B · T · V

    Args:
        n:          ion number density [cm⁻³]
        T_keV:      ion temperature [keV]
        volume_cm3: plasma volume [cm³]

    Returns:
        W: plasma thermal energy [J]
    """
    # k_B·T in SI: T_keV [keV] × KEV_TO_J [J/keV] = [J]
    return 1.5 * n * T_keV * KEV_TO_J * volume_cm3


def temperature_from_energy(W: float, N_D: float, N_He3: float) -> float:
    """
    Ion temperature from plasma energy and particle inventories. Inverse of Eq II.1.2a

    T = W / (3/2 · N_tot · k_B)

    Args:
        W:     plasma thermal energy [J]
        N_D:   deuterium atom count [atoms]
        N_He3: He-3 atom count [atoms]

    Returns:
        T_keV: ion temperature [keV]
    """
    N_tot = max(N_D + N_He3, 1.0)
    return max(W, 0.0) / (1.5 * N_tot * KEV_TO_J)


def total_ion_density(N_D: float, N_He3: float, volume_cm3: float) -> float:
    """
    Total ion number density from bulk inventories and plasma volume.

    Args:
        N_D:        deuterium atom count [atoms]
        N_He3:      He-3 atom count [atoms]
        volume_cm3: plasma volume [cm³]

    Returns:
        n_i: total ion density [cm⁻³]
    """
    return (N_D + N_He3) / max(volume_cm3, 1.0)


def plasma_energy_rhs(
    W: float,
    N_D: float,
    N_He3: float,
    P_heat_W: float,
    P_loss_charged_W: float,
    tau_E_s: float,
    Z_eff: float,
    volume_cm3: float,
) -> tuple[float, float, float, float]:
    """
    RHS of the plasma energy balance ODE. Eqs II.1.2b-c

    dW/dt = P_fus_charged + P_heat − W/τ_E − P_brem − P_loss_charged

    For D-He3, all products (He4 + p) are charged, so P_fus_charged = P_fus_total.

    Args:
        W:               plasma thermal energy [J]
        N_D:             deuterium inventory [atoms]
        N_He3:           He-3 inventory [atoms]
        P_heat_W:        auxiliary heating power [W]
        P_loss_charged_W: external charged-particle loss [W]
        tau_E_s:         energy confinement time τ_E [s]
        Z_eff:           effective ion charge [dimensionless]
        volume_cm3:      plasma volume [cm³]

    Returns:
        dW_dt:   dW/dt [W]
        P_fus_W: D-He3 fusion power (all charged) [W]
        P_brem:  bremsstrahlung loss power [W]
        T_keV:   current plasma temperature [keV]
    """
    from helion.physics.losses import p_bremsstrahlung
    from helion.physics.reactivity import bosch_hale_sigma_v

    T_keV = temperature_from_energy(W, N_D, N_He3)
    n_i = total_ion_density(N_D, N_He3, volume_cm3)
    n_e = _N_E_RATIO * n_i

    # D-He3 fusion power (Eq II.1.1d); 50/50 mix → n_D = n_He3 = n_i/2
    n_half = 0.5 * n_i
    R_DHe3 = n_half * n_half * bosch_hale_sigma_v(T_keV) * volume_cm3  # [reactions/s]
    P_fus_W = R_DHe3 * E_DHE3_J  # D+He3→He4+p: all products charged [W]

    # Bremsstrahlung (Eq II.1.2c)
    P_brem = p_bremsstrahlung(n_e, T_keV, Z_eff) * volume_cm3  # [W]

    # Transport loss (Eq II.1.2b: W/τ_E term)
    P_transport = W / tau_E_s if tau_E_s > 0.0 else 0.0

    # dW/dt (Eq II.1.2b)
    dW_dt = P_fus_W + P_heat_W - P_loss_charged_W - P_brem - P_transport

    return dW_dt, P_fus_W, P_brem, T_keV
