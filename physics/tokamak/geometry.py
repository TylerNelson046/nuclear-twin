# physics/tokamak/geometry.py — Plasma geometry & temperature<->energy [T-1],[T-2].
# Spec ref: TokamakSpec.md [T-1] (volume, first-wall area), [T-2] (T from W).
# 0D volume-averaged: an elongated torus of major radius R0, minor radius a, elongation kappa.

from __future__ import annotations

import math

from config import KEV_TO_J_TOK
from physics.tokamak.machines import Machine


def plasma_volume(machine: Machine) -> float:
    """
    Plasma volume of an elongated torus. Spec [T-1].

    V = 2*pi^2 * R0 * a^2 * kappa

    Args:
        machine: reference-design parameter set
    Returns:
        V: plasma volume [m^3]  (ITER ~ 900 m^3)
    """
    return 2.0 * math.pi**2 * machine.R0 * machine.a**2 * machine.kappa


def first_wall_area(machine: Machine) -> float:
    """
    Geometric first-wall (plasma surface) area of the revolved elliptical torus. Spec [T-1].

    A = 4*pi^2 * R0 * a * sqrt((1 + kappa^2)/2)

    Neutron-loading [T-17] uses the machine's calibrated `A_wall` (published value); this
    formula is the geometric diagnostic it is trimmed to.

    Args:
        machine: reference-design parameter set
    Returns:
        A: plasma surface area [m^2]
    """
    return 4.0 * math.pi**2 * machine.R0 * machine.a * math.sqrt((1.0 + machine.kappa**2) / 2.0)


def temperature_from_W(W: float, n_e: float, n_i: float, volume: float) -> float:
    """
    Volume-averaged temperature from thermal energy. Spec [T-2] (inverse of W definition).

    W = (3/2)*(n_e + n_i)*T*V   ->   T = W / [ (3/2)*(n_e + n_i)*V ]

    Args:
        W:      plasma thermal energy [J]
        n_e:    electron density [m^-3]
        n_i:    total ion density [m^-3]
        volume: plasma volume [m^3]
    Returns:
        T: volume-averaged temperature [keV] (single-temperature 0D; T_i = T_e = T)
    """
    denom = 1.5 * (n_e + n_i) * volume * KEV_TO_J_TOK
    if denom <= 0.0:
        return 0.0
    return W / denom


def W_from_temperature(T_keV: float, n_e: float, n_i: float, volume: float) -> float:
    """
    Thermal energy from temperature. Spec [T-2].

    Args:
        T_keV:  volume-averaged temperature [keV]
        n_e:    electron density [m^-3]
        n_i:    total ion density [m^-3]
        volume: plasma volume [m^3]
    Returns:
        W: plasma thermal energy [J]
    """
    return 1.5 * (n_e + n_i) * T_keV * KEV_TO_J_TOK * volume
