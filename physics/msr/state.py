# physics/msr/state.py — MSR short-scale state-vector layout & helpers.
# Spec ref: MSRSpec.md §2a — fixed index order (length 18), NEVER reorder.
#   y = [n, C1c..C6c, C1l..C6l, T_fuel, T_graph, T_hx, I, Xe]
# Timescale: MICRO / MESO (full ODE). Long-scale nuclides live in state_long().

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from config import (
    MSR_IDX_CC,
    MSR_IDX_CL,
    MSR_IDX_I,
    MSR_IDX_N,
    MSR_IDX_TFUEL,
    MSR_IDX_TGRAPH,
    MSR_IDX_THX,
    MSR_IDX_XE,
    MSR_STATE_LEN,
    T_FUEL_REF_MSR,
    T_GRAPH_REF_MSR,
    T_IN_MSR,
)


@dataclass(frozen=True)
class MSRState:
    """Unpacked view of the length-18 MSR short-scale state vector. Spec §2a."""

    n: float                # neutron population / rated-power fraction [dimensionless]
    C_core: np.ndarray      # in-core precursors C1c..C6c, length 6 [dimensionless]
    C_loop: np.ndarray      # in-loop precursors C1l..C6l, length 6 [dimensionless]
    T_fuel: float           # lumped fuel-salt (core-average) temperature [degC]
    T_graph: float          # lumped graphite temperature [degC]
    T_hx: float             # lumped heat-exchanger / cold-leg salt temperature [degC]
    I: float                # I-135 number density [atoms/cm^3]
    Xe: float               # Xe-135 number density [atoms/cm^3]


def unpack(y: np.ndarray) -> MSRState:
    """
    Split the length-18 state vector into named components. Spec §2a.

    Args:
        y: MSR short-scale state vector, length MSR_STATE_LEN (18)
    Returns:
        MSRState view (arrays are slices/views of y)
    """
    if len(y) != MSR_STATE_LEN:
        raise ValueError(f"MSR state vector must be length {MSR_STATE_LEN}, got {len(y)}")
    return MSRState(
        n=float(y[MSR_IDX_N]),
        C_core=np.asarray(y[MSR_IDX_CC], dtype=float),
        C_loop=np.asarray(y[MSR_IDX_CL], dtype=float),
        T_fuel=float(y[MSR_IDX_TFUEL]),
        T_graph=float(y[MSR_IDX_TGRAPH]),
        T_hx=float(y[MSR_IDX_THX]),
        I=float(y[MSR_IDX_I]),
        Xe=float(y[MSR_IDX_XE]),
    )


def pack(
    n: float,
    C_core: np.ndarray,
    C_loop: np.ndarray,
    T_fuel: float,
    T_graph: float,
    T_hx: float,
    I: float,
    Xe: float,
) -> np.ndarray:
    """Assemble a length-18 state vector in the canonical order. Spec §2a."""
    y = np.zeros(MSR_STATE_LEN, dtype=float)
    y[MSR_IDX_N] = n
    y[MSR_IDX_CC] = C_core
    y[MSR_IDX_CL] = C_loop
    y[MSR_IDX_TFUEL] = T_fuel
    y[MSR_IDX_TGRAPH] = T_graph
    y[MSR_IDX_THX] = T_hx
    y[MSR_IDX_I] = I
    y[MSR_IDX_XE] = Xe
    return y


def initial_state(
    n0: float = 1.0,
    C_core: np.ndarray | None = None,
    C_loop: np.ndarray | None = None,
    T_fuel: float = T_FUEL_REF_MSR,
    T_graph: float = T_GRAPH_REF_MSR,
    T_hx: float = T_IN_MSR,
    I0: float = 0.0,
    Xe0: float = 0.0,
) -> np.ndarray:
    """
    Build an initial short-scale state. Precursors default to zero and are meant to be
    overwritten by the equilibrium builder in kinetics.py once [M-2]/[M-3] exist.

    Args:
        n0:      initial power fraction [dimensionless]
        C_core:  in-core precursors, length 6 (default zeros)
        C_loop:  in-loop precursors, length 6 (default zeros)
        T_fuel:  fuel-salt temperature [degC]
        T_graph: graphite temperature [degC]
        T_hx:    heat-exchanger salt temperature [degC]
        I0, Xe0: initial iodine / xenon [dimensionless]
    Returns:
        y0: length-18 MSR state vector
    """
    Cc = np.zeros(6) if C_core is None else np.asarray(C_core, dtype=float)
    Cl = np.zeros(6) if C_loop is None else np.asarray(C_loop, dtype=float)
    return pack(n0, Cc, Cl, T_fuel, T_graph, T_hx, I0, Xe0)
