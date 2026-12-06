"""Step 1 gate tests: equilibrium constraints [H-1]..[H-4].

FaithfulHelionSpec.md §9 Step 1 gate:
  Pressure balance [H-4] closes and ⟨β⟩ ∈ (0,1) across the full input sweep.
  Residual magnitudes should be ~machine epsilon (< 1e-10 relative).
"""

import numpy as np
import pytest

import config as cfg
from physics.helion.equilibrium import (
    avg_beta,
    h4_closed_temperatures,
    pressure_balance_residual,
    quasineutrality,
    separatrix_from_null,
    solve_equilibrium,
)
from physics.helion.state import unpack


# ---------------------------------------------------------------------------
# [H-1] Quasineutrality
# ---------------------------------------------------------------------------


def test_quasineutrality_pure_deuterium() -> None:
    """[H-1]: pure D plasma — n_e equals n_D."""
    n_e = quasineutrality(n_D=1.0e22, n_He3=0.0, n_T=0.0)
    assert n_e == pytest.approx(1.0e22)


def test_quasineutrality_fifty_fifty_d_he3() -> None:
    """[H-1]: 50/50 D:He³ — n_e = n_D + 2·n_He3 = 0.5·n + 1.0·n = 1.5·n."""
    n = 1.0e22
    n_e = quasineutrality(n_D=0.5 * n, n_He3=0.5 * n, n_T=0.0)
    assert n_e == pytest.approx(1.5 * n)


def test_quasineutrality_with_tritium() -> None:
    """[H-1]: Z_T=1 — tritium contributes equally to n_D per particle."""
    n_e = quasineutrality(n_D=1.0e21, n_He3=2.0e21, n_T=3.0e21)
    expected = 1.0e21 + 2.0 * 2.0e21 + 1.0 * 3.0e21  # 1+4+3 = 8e21
    assert n_e == pytest.approx(expected)


def test_quasineutrality_uses_config_charges() -> None:
    """[H-1]: coefficient for He3 must match HELION_Z_HE3 = 2."""
    assert cfg.HELION_Z_HE3 == 2
    assert cfg.HELION_Z_D == 1
    assert cfg.HELION_Z_T == 1


# ---------------------------------------------------------------------------
# [H-2] Average-beta
# ---------------------------------------------------------------------------


def test_avg_beta_formula_at_midpoint() -> None:
    """[H-2]: ⟨β⟩ = 1 - x_s²/2 with x_s = 0.5 → 1 - 0.125 = 0.875."""
    r_w = 1.0
    r_s = 0.5
    assert avg_beta(r_s, r_w) == pytest.approx(0.875)


def test_avg_beta_small_x_approaches_one() -> None:
    """[H-2]: very small x_s → ⟨β⟩ ≈ 1 (fully compressed)."""
    beta = avg_beta(r_s=0.01, r_w=1.0)
    assert beta == pytest.approx(1.0, abs=1e-3)


def test_avg_beta_in_open_interval() -> None:
    """[H-2]: ⟨β⟩ must be in (0, 1) for all physical x_s ∈ (0, 1)."""
    r_w = cfg.HELION_R_W
    for r_s in np.linspace(0.01, r_w - 0.01, 50):
        beta = avg_beta(r_s, r_w)
        assert 0.0 < beta < 1.0, f"beta={beta:.6f} out of (0,1) at r_s={r_s:.4f} m"


def test_avg_beta_raises_on_r_s_equals_r_w() -> None:
    """[H-2]: x_s = 1 is unphysical — must raise ValueError."""
    with pytest.raises(ValueError, match=r"\[H-2\]"):
        avg_beta(r_s=0.5, r_w=0.5)


def test_avg_beta_raises_on_r_s_exceeds_r_w() -> None:
    """[H-2]: x_s > 1 (plasma outside coil) must raise ValueError."""
    with pytest.raises(ValueError, match=r"\[H-2\]"):
        avg_beta(r_s=0.6, r_w=0.5)


def test_avg_beta_raises_on_zero_r_s() -> None:
    """[H-2]: x_s = 0 is unphysical — must raise ValueError."""
    with pytest.raises(ValueError):
        avg_beta(r_s=0.0, r_w=0.5)


# ---------------------------------------------------------------------------
# [H-3] Separatrix–axis relation
# ---------------------------------------------------------------------------


def test_separatrix_from_null_formula() -> None:
    """[H-3]: r_s = √2 · r_o exactly."""
    r_o = 0.1
    r_s = separatrix_from_null(r_o)
    assert r_s == pytest.approx(np.sqrt(2.0) * r_o)


def test_separatrix_from_null_trenta_scale() -> None:
    """[H-3]: Trenta r_s ≈ 0.06 m → r_o ≈ 0.0424 m."""
    r_o = 0.06 / np.sqrt(2.0)
    r_s = separatrix_from_null(r_o)
    assert r_s == pytest.approx(0.06)


# ---------------------------------------------------------------------------
# [H-4] Pressure balance residual
# ---------------------------------------------------------------------------


def test_pressure_balance_residual_zero_by_construction() -> None:
    """[H-4]: residual is ~0 when plasma pressure equals magnetic pressure."""
    B_w = 8.0  # T
    beta = 0.9
    p_mag = beta * B_w ** 2 / (2.0 * cfg.HELION_MU_0)

    # Choose n_i, n_e and back-calculate T to make balance exact
    n_i = 8.0e22
    n_e = 1.5 * n_i  # 50/50 D:He3 quasineutrality
    T_ratio = 10.0
    # p_mag = (n_i * T_ratio + n_e) * keV_J * T_e
    T_e = p_mag / (cfg.HELION_KEV_J * (n_i * T_ratio + n_e))
    T_i = T_ratio * T_e

    residual = pressure_balance_residual(n_i, T_i, n_e, T_e, beta, B_w)
    assert abs(residual) / p_mag < 1e-10, f"residual/p_mag = {abs(residual)/p_mag:.2e}"


def test_pressure_balance_residual_positive_when_plasma_underpressured() -> None:
    """[H-4]: if plasma pressure < magnetic pressure, residual > 0."""
    B_w = 8.0
    beta = 0.9
    residual = pressure_balance_residual(
        n_i=1.0e20,  # very low density
        T_i=1.0,
        n_e=1.5e20,
        T_e=0.1,
        beta=beta,
        B_w=B_w,
    )
    assert residual > 0.0


def test_h4_closed_temperatures_match_residual() -> None:
    """[H-4] closed temperatures zero the residual for arbitrary fill and T_ratio."""
    B_w = 8.0
    r_s = 0.075
    n_i = 2.9e21
    n_e = 1.5 * n_i
    T_ratio = 4.5
    beta = avg_beta(r_s, cfg.HELION_R_W)
    T_i, T_e = h4_closed_temperatures(n_i, n_e, T_ratio, B_w, r_s)
    res = pressure_balance_residual(n_i, T_i, n_e, T_e, beta, B_w)
    p_mag = beta * B_w ** 2 / (2.0 * cfg.HELION_MU_0)
    assert abs(res) / p_mag < 1e-10


def test_initial_state_preserves_merge_temperatures_at_fill_density() -> None:
    """[H-9] §4 Merge: fill_density scales n only; T_i,0 and T_e,0 stay at merge values."""
    from physics.helion.equipartition import merge_initial_temperatures
    from physics.helion.single_pulse import initial_state

    v_merge = 1.2e6
    f_merge = 0.9
    fill_density = 0.7
    T_i_merge, T_e_merge = merge_initial_temperatures(v_merge, f_merge)

    y0 = initial_state(
        B_w_0=2.0,
        r_s_0=0.15,
        elongation=2.0,
        v_merge=v_merge,
        f_merge=f_merge,
        fill_density=fill_density,
    )
    st = unpack(y0)
    assert st["T_i"] == pytest.approx(T_i_merge, rel=1e-12)
    assert st["T_e"] == pytest.approx(T_e_merge, rel=1e-12)

    n_i = st["n_D"] + st["n_He3"] + st["n_T"]
    n_e = quasineutrality(st["n_D"], st["n_He3"], st["n_T"])
    beta = avg_beta(st["r_s"], cfg.HELION_R_W)
    res = pressure_balance_residual(n_i, st["T_i"], n_e, st["T_e"], beta, 2.0)
    p_mag = beta * 2.0 ** 2 / (2.0 * cfg.HELION_MU_0)
    # fill_density < 1 → plasma pressure = fill · p_mag (underfilled formation inventory).
    assert res / p_mag == pytest.approx(1.0 - fill_density, rel=1e-10)


# ---------------------------------------------------------------------------
# solve_equilibrium — Step 1 gate: full sweep
# ---------------------------------------------------------------------------

# Realistic B_w range (initial bias + compression up to Polaris peak)
B_W_SWEEP = [2.0, 4.0, 6.0, 8.0, 10.0, 12.0, 15.0]  # [T]

# Total ion inventory sweep: spans Trenta-scale (few×10²⁰) to moderate (10²²)
# With r_s ~ 0.1 m, l_s = 0.5 m → V ≈ 0.016 m³, so N=1e20 → n≈6e21 m⁻³
N_SWEEP = [1.0e19, 1.0e20, 5.0e20, 1.0e21, 5.0e21]  # [count]

# Fixed geometry for the sweep
_L_S = 0.5     # separatrix length [m]
_R_W = cfg.HELION_R_W  # 0.5 m


def _psi_p_for_r_s(B_w: float, r_s: float) -> float:
    """Helper: psi_p consistent with r_s at given B_w (from psi_p = B_w·π·r_o²)."""
    r_o = r_s / np.sqrt(2.0)
    return B_w * np.pi * r_o ** 2


@pytest.mark.parametrize("B_w", B_W_SWEEP)
@pytest.mark.parametrize("N", N_SWEEP)
def test_pressure_balance_closes_to_machine_precision(B_w: float, N: float) -> None:
    """Step 1 gate: [H-4] closes to machine precision across realistic (B_w, N) pairs.

    psi_p is chosen so r_s = 0.15 m for every point in the sweep,
    keeping x_s = 0.3 well inside (0,1). Residual magnitude must be
    < 1e-10 relative to the magnetic pressure (machine-epsilon class).
    """
    r_s_target = 0.15  # m — well inside r_w=0.5 m for all sweep points
    psi_p = _psi_p_for_r_s(B_w, r_s_target)

    eq = solve_equilibrium(B_w=B_w, psi_p=psi_p, N=N, l_s=_L_S, T_ratio=10.0)

    rel_residual = abs(eq["residual"]) / eq["p_mag"]
    assert rel_residual < 1e-10, (
        f"[H-4] pressure balance did not close: "
        f"B_w={B_w} T, N={N:.1e}, rel_residual={rel_residual:.2e}"
    )


@pytest.mark.parametrize("B_w", B_W_SWEEP)
@pytest.mark.parametrize("N", N_SWEEP)
def test_avg_beta_in_unit_interval_across_sweep(B_w: float, N: float) -> None:
    """Step 1 gate: ⟨β⟩ ∈ (0,1) for all (B_w, N) sweep points."""
    r_s_target = 0.15
    psi_p = _psi_p_for_r_s(B_w, r_s_target)

    eq = solve_equilibrium(B_w=B_w, psi_p=psi_p, N=N, l_s=_L_S, T_ratio=10.0)

    beta = eq["avg_beta"]
    assert 0.0 < beta < 1.0, (
        f"[H-2] ⟨β⟩={beta:.6f} outside (0,1) at B_w={B_w} T, N={N:.1e}"
    )


@pytest.mark.parametrize("r_s_target", [0.05, 0.10, 0.15, 0.20, 0.30, 0.40])
def test_beta_range_across_r_s_values(r_s_target: float) -> None:
    """[H-2]: ⟨β⟩ stays in (0,1) for r_s from 5 cm to 40 cm (all < r_w=0.5 m)."""
    B_w = 8.0
    psi_p = _psi_p_for_r_s(B_w, r_s_target)
    N = 1.0e20

    eq = solve_equilibrium(B_w=B_w, psi_p=psi_p, N=N, l_s=_L_S, T_ratio=10.0)
    assert 0.0 < eq["avg_beta"] < 1.0


def test_quasineutrality_holds_in_solver_output() -> None:
    """[H-1]: n_e from solver equals n_D + 2·n_He3 + n_T."""
    eq = solve_equilibrium(B_w=8.0, psi_p=0.045, N=1.0e20, l_s=_L_S)
    n_e_check = quasineutrality(eq["n_D"], eq["n_He3"], eq["n_T"])
    assert eq["n_e"] == pytest.approx(n_e_check, rel=1e-12)


def test_separatrix_from_null_holds_in_solver_output() -> None:
    """[H-3]: r_s from solver equals √2 · r_o."""
    eq = solve_equilibrium(B_w=8.0, psi_p=0.045, N=1.0e20, l_s=_L_S)
    assert eq["r_s"] == pytest.approx(np.sqrt(2.0) * eq["r_o"], rel=1e-12)


def test_fifty_fifty_fuel_mix_locked() -> None:
    """§2d: solver enforces n_D = n_He3 = n_i/2 (fuel mix locked)."""
    eq = solve_equilibrium(B_w=8.0, psi_p=0.045, N=1.0e20, l_s=_L_S)
    assert eq["n_D"] == pytest.approx(eq["n_He3"], rel=1e-12)
    assert eq["n_T"] == pytest.approx(0.0, abs=1e-30)


def test_solver_raises_on_x_s_ge_one() -> None:
    """[H-2]: solver raises ValueError when psi_p yields r_s ≥ r_w."""
    B_w = 8.0
    # Set r_s_target = r_w exactly → x_s = 1 → avg_beta should raise
    r_s_target = cfg.HELION_R_W
    psi_p = _psi_p_for_r_s(B_w, r_s_target)
    with pytest.raises(ValueError, match=r"\[H-2\]"):
        solve_equilibrium(B_w=B_w, psi_p=psi_p, N=1.0e20, l_s=_L_S)


def test_solver_raises_on_zero_B_w() -> None:
    """[H-4]: B_w = 0 T is unphysical — solver must raise ValueError."""
    with pytest.raises(ValueError):
        solve_equilibrium(B_w=0.0, psi_p=0.045, N=1.0e20, l_s=_L_S)


def test_trenta_anchor_temperatures_are_physical() -> None:
    """Calibration anchor §8: Trenta-like conditions yield T_i/T_e ~ 8."""
    # Trenta end-state: r_s ≈ 0.06 m, B_w ≈ 8 T, n ≈ 8e22 m⁻³, τ_E ≈ 4e-5 s
    B_w = 8.0
    r_s_target = 0.06
    l_s = 0.5

    # N from Trenta density: n_i = 8e22 m⁻³ → N = n_i * V
    n_i_target = 8.0e22
    V = np.pi * r_s_target ** 2 * l_s
    N = n_i_target * V

    psi_p = _psi_p_for_r_s(B_w, r_s_target)
    eq = solve_equilibrium(B_w=B_w, psi_p=psi_p, N=N, l_s=l_s, T_ratio=8.0)

    assert eq["T_i"] > 0.0, "T_i must be positive"
    assert eq["T_e"] > 0.0, "T_e must be positive"
    assert eq["T_i"] > eq["T_e"], "T_i > T_e expected in FRC"
    assert 0.0 < eq["avg_beta"] < 1.0
    assert abs(eq["residual"]) / eq["p_mag"] < 1e-10
