"""Phase 0 gate: package imports and §2a state-vector layout."""

import importlib

import numpy as np
import pytest

from physics.helion import state
from physics.helion.state import (
    IDX_E_FUS_CUM,
    IDX_L_S,
    IDX_N_D,
    IDX_N_HE3,
    IDX_N_N_CUM,
    IDX_N_T,
    IDX_N_T_CUM,
    IDX_PSI_P,
    IDX_R_S,
    IDX_T_E,
    IDX_T_I,
    STATE_LEN,
)

HELION_MODULES = [
    "physics.helion",
    "physics.helion.compression",
    "physics.helion.energy_balance",
    "physics.helion.equipartition",
    "physics.helion.equilibrium",
    "physics.helion.fusion_power",
    "physics.helion.gain",
    "physics.helion.radiation",
    "physics.helion.reactivity",
    "physics.helion.stability",
    "physics.helion.state",
    "physics.helion.transport",
]


@pytest.mark.parametrize("module_name", HELION_MODULES)
def test_helion_module_imports(module_name: str) -> None:
    """Every scaffold module must import without error."""
    importlib.import_module(module_name)


def test_state_vector_length_is_eleven() -> None:
    """FaithfulHelionSpec.md §2a — integrated state has 11 elements."""
    assert STATE_LEN == 11


def test_state_indices_are_contiguous_zero_through_ten() -> None:
    """§2a index order is fixed: n_D=0 .. N_T_cum=10."""
    indices = [
        IDX_N_D,
        IDX_N_HE3,
        IDX_N_T,
        IDX_T_I,
        IDX_T_E,
        IDX_R_S,
        IDX_L_S,
        IDX_PSI_P,
        IDX_E_FUS_CUM,
        IDX_N_N_CUM,
        IDX_N_T_CUM,
    ]
    assert indices == list(range(STATE_LEN))


def test_pack_unpack_round_trip() -> None:
    """pack/unpack helpers preserve §2a ordering."""
    y = state.pack(
        n_D=1.0e22,
        n_He3=1.0e22,
        n_T=0.0,
        T_i=8.0,
        T_e=1.0,
        r_s=0.06,
        l_s=0.5,
        psi_p=0.01,
        E_fus_cum=0.0,
        N_n_cum=0.0,
        N_T_cum=0.0,
    )
    assert y.shape == (STATE_LEN,)
    unpacked = state.unpack(y)
    assert unpacked["n_D"] == pytest.approx(1.0e22)
    assert unpacked["T_i"] == pytest.approx(8.0)
    assert unpacked["N_T_cum"] == pytest.approx(0.0)
