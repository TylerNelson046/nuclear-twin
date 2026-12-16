# physics/tokamak/state.py — Tokamak short-scale state-vector layout & helpers.
# Spec ref: TokamakSpec.md §2a — fixed index order (length 2), NEVER reorder.
#   y = [W, n_He]
# Timescale: MICRO / MESO (full ODE [T-15]). Density n_e is a controlled flat-top
# DRIVER (not a state); volume-averaged temperature T is DERIVED from W [T-2].
# Long-scale damage / inventory state was excised (Phase 6.4); this is the 2-state discharge ODE.

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from config import (
    TOK_IDX_NHE,
    TOK_IDX_W,
    TOK_STATE_LEN,
)


@dataclass(frozen=True)
class TokamakState:
    """Unpacked view of the length-2 tokamak short-scale state vector. Spec §2a."""

    W: float        # plasma thermal energy W = (3/2)(n_e+n_i) T V [J]
    n_He: float     # helium-4 ash number density [m^-3]


def unpack(y: np.ndarray) -> TokamakState:
    """
    Split the length-2 state vector into named components. Spec §2a.

    Args:
        y: tokamak short-scale state vector, length TOK_STATE_LEN (2)
    Returns:
        TokamakState view
    """
    if len(y) != TOK_STATE_LEN:
        raise ValueError(f"Tokamak state vector must be length {TOK_STATE_LEN}, got {len(y)}")
    return TokamakState(W=float(y[TOK_IDX_W]), n_He=float(y[TOK_IDX_NHE]))


def pack(W: float, n_He: float) -> np.ndarray:
    """Assemble a length-2 state vector in the canonical order. Spec §2a."""
    y = np.zeros(TOK_STATE_LEN, dtype=float)
    y[TOK_IDX_W] = W
    y[TOK_IDX_NHE] = n_He
    return y


def initial_state(W0: float, n_He0: float = 0.0) -> np.ndarray:
    """
    Build an initial short-scale state.

    Args:
        W0:     initial plasma thermal energy [J]
        n_He0:  initial helium-ash density [m^-3] (default 0 — clean start-up)
    Returns:
        y0: length-2 tokamak state vector
    """
    return pack(W0, n_He0)
