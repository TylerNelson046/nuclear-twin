"""Helion FRC pulse state vector — index constants and pack/unpack helpers.

FaithfulHelionSpec.md §2a defines an 11-element state integrated by Radau.
This ordering is FIXED and must never be reordered.

State layout:
    y = [n_D, n_He3, n_T, T_i, T_e, r_s, l_s, psi_p, E_fus_cum, N_n_cum, N_T_cum]
"""

from __future__ import annotations

from typing import TypedDict

import numpy as np
from numpy.typing import NDArray

# --- State-vector indices (FaithfulHelionSpec.md §2a) — NEVER reorder ---
IDX_N_D = 0        # n_D
IDX_N_HE3 = 1      # n_He3
IDX_N_T = 2        # n_T
IDX_T_I = 3        # T_i
IDX_T_E = 4        # T_e
IDX_R_S = 5        # r_s
IDX_L_S = 6        # l_s
IDX_PSI_P = 7      # psi_p
IDX_E_FUS_CUM = 8  # E_fus_cum
IDX_N_N_CUM = 9    # N_n_cum
IDX_N_T_CUM = 10   # N_T_cum

STATE_LEN = 11

_STATE_INDEX_NAMES: tuple[str, ...] = (
    "n_D",
    "n_He3",
    "n_T",
    "T_i",
    "T_e",
    "r_s",
    "l_s",
    "psi_p",
    "E_fus_cum",
    "N_n_cum",
    "N_T_cum",
)


class HelionState(TypedDict):
    """Named view of the §2a state vector."""

    n_D: float
    n_He3: float
    n_T: float
    T_i: float
    T_e: float
    r_s: float
    l_s: float
    psi_p: float
    E_fus_cum: float
    N_n_cum: float
    N_T_cum: float


def pack(
    n_D: float,
    n_He3: float,
    n_T: float,
    T_i: float,
    T_e: float,
    r_s: float,
    l_s: float,
    psi_p: float,
    E_fus_cum: float,
    N_n_cum: float,
    N_T_cum: float,
) -> NDArray[np.float64]:
    """Assemble the §2a state vector in fixed index order.

    Args:
        n_D: deuterium number density [m⁻³]
        n_He3: helium-3 number density [m⁻³]
        n_T: tritium number density [m⁻³]
        T_i: ion temperature [keV]
        T_e: electron temperature [keV]
        r_s: separatrix radius [m]
        l_s: separatrix length [m]
        psi_p: trapped poloidal flux [Wb]
        E_fus_cum: cumulative fusion energy released [J]
        N_n_cum: cumulative neutron count [—]
        N_T_cum: cumulative tritium produced [—]

    Returns:
        State vector ``y`` of length ``STATE_LEN``.
    """
    return np.array(
        [
            n_D,
            n_He3,
            n_T,
            T_i,
            T_e,
            r_s,
            l_s,
            psi_p,
            E_fus_cum,
            N_n_cum,
            N_T_cum,
        ],
        dtype=np.float64,
    )


def unpack(y: NDArray[np.float64]) -> HelionState:
    """Split the §2a state vector into named fields.

    Args:
        y: State vector of length ``STATE_LEN``.

    Returns:
        Dictionary keyed by state symbol.
    """
    if y.shape != (STATE_LEN,):
        raise ValueError(f"expected state length {STATE_LEN}, got shape {y.shape}")
    return HelionState(**dict(zip(_STATE_INDEX_NAMES, y, strict=True)))
