# tests/test_msr_state.py — MSR Step M0 gate: state vector + constants.
# Spec ref: MSRSpec.md §2a, §9 (gate M0).

import numpy as np

import config as c
from physics.msr import state as st


def test_state_length_18():
    """MSRSpec.md §2a — short-scale state vector is length 18."""
    assert c.MSR_STATE_LEN == 18
    y = st.initial_state()
    assert len(y) == 18


def test_state_index_layout():
    """MSRSpec.md §2a — canonical index order n, C_core(6), C_loop(6), T×3, I, Xe."""
    assert c.MSR_IDX_N == 0
    assert c.MSR_IDX_CC == slice(1, 7)
    assert c.MSR_IDX_CL == slice(7, 13)
    assert (c.MSR_IDX_TFUEL, c.MSR_IDX_TGRAPH, c.MSR_IDX_THX) == (13, 14, 15)
    assert (c.MSR_IDX_I, c.MSR_IDX_XE) == (16, 17)


def test_pack_unpack_roundtrip():
    """pack() then unpack() preserves every component."""
    Cc = np.arange(1, 7, dtype=float)
    Cl = np.arange(7, 13, dtype=float)
    y = st.pack(0.5, Cc, Cl, 640.0, 645.0, 630.0, 1.1, 2.2)
    s = st.unpack(y)
    assert s.n == 0.5
    np.testing.assert_array_equal(s.C_core, Cc)
    np.testing.assert_array_equal(s.C_loop, Cl)
    assert (s.T_fuel, s.T_graph, s.T_hx) == (640.0, 645.0, 630.0)
    assert (s.I, s.Xe) == (1.1, 2.2)


def test_required_constants_present():
    """MSRSpec.md §3 — key MSR constants exist and have sane signs/units."""
    assert c.P_RATED_MSR_TH == 8.0e6
    assert c.TAU_CORE_MSR > 0 and c.TAU_LOOP_MSR > 0
    assert c.ALPHA_FUEL_MSR < 0 and c.ALPHA_GRAPH_MSR < 0        # both feedbacks negative
    assert 0.0 < c.EPS_STRIP_MSR <= 1.0
    assert c.BETA_TOTAL_U233 < c.BETA_TOTAL                       # U-233 β < U-235 β
    assert abs(c.BETA_GROUPS_U233.sum() - c.BETA_TOTAL_U233) < 1e-9
    assert c.MSR_FUEL_CYCLE_DEFAULT == c.MSR_FUEL_CYCLE_ENRICHED_U


def test_rated_delta_t_anchor():
    """MSRSpec.md A3 — ṁ sized so rated-power core ΔT ≈ 28 degC."""
    dT = c.P_RATED_MSR_TH / (c.MDOT_SALT_MSR * c.CP_SALT_MSR)
    assert 24.0 <= dT <= 32.0
