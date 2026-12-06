"""Step 2 gate tests: adiabatic compression [H-5],[H-6].

FaithfulHelionSpec.md §9 Step 2 gate:
  Form (a) [energy ODE] and form (b) [direct B_w^(4/5) scaling] agree to <1%.
  T ∝ B_w^(4/5) confirmed on log-log (slope = 0.8, NOT 1.0).
  This step is sacred — every later step depends on it.
"""

import numpy as np
import pytest

import config as cfg
from physics.helion.compression import (
    R2_SCALING_EXPONENTS,
    compression_ode_rhs,
    derive_compression_state,
    make_linear_ramp,
    run_compression,
    temperature_from_scaling,
)

# ---------------------------------------------------------------------------
# Standard test parameters — small x_s so form (a) ≈ form (b) within spec
# x_s_0 = r_s_0/r_w = 0.1 → correction to exponent < 0.2%
# ---------------------------------------------------------------------------
_B_W_0 = 2.0         # initial field [T]
_B_W_PEAK = 8.0      # peak field [T]  (4× compression)
_T_0 = 0.1           # initial temperature [keV]
_R_W = cfg.HELION_R_W  # 0.5 m

# psi_p gives r_s_0 = 0.05 m (x_s_0 = 0.10) — high-β, very close to β=1
_R_S_0 = 0.05        # initial separatrix radius [m]
_R_O_0 = _R_S_0 / np.sqrt(2.0)
_PSI_P = _B_W_0 * np.pi * _R_O_0 ** 2   # ≈ 7.85e-3 Wb

# Choose N_i so initial n_i is ~1e23 m⁻³ (Trenta order-of-magnitude)
_N_I = 1.0e21        # total ion inventory [count]
_T_RAMP = 1.0e-3     # ramp duration [s] (1 ms — fast vs τ_E)


# ---------------------------------------------------------------------------
# R2 exponent table
# ---------------------------------------------------------------------------

def test_r2_table_contains_all_keys() -> None:
    """R2_SCALING_EXPONENTS must document n, r_s, l_s, T, V, beta, elongation."""
    required = {"r_s", "l_s", "V", "n", "T", "beta", "elongation"}
    assert required.issubset(R2_SCALING_EXPONENTS.keys())


def test_r2_t_exponent_is_four_fifths() -> None:
    """[H-6] Load-bearing exponent: T ∝ B_w^(4/5), NOT B_w^1."""
    assert R2_SCALING_EXPONENTS["T"] == pytest.approx(4.0 / 5.0)


def test_r2_exponents_self_consistent() -> None:
    """R2 exponents obey V = π·r_s²·l_s → α_V = 2·α_r + α_l."""
    alpha_V = R2_SCALING_EXPONENTS["V"]
    alpha_r = R2_SCALING_EXPONENTS["r_s"]
    alpha_l = R2_SCALING_EXPONENTS["l_s"]
    assert 2.0 * alpha_r + alpha_l == pytest.approx(alpha_V, rel=1e-10)


def test_r2_particle_conservation() -> None:
    """[H-5] N=n·V=const → α_n + α_V = 0."""
    assert R2_SCALING_EXPONENTS["n"] + R2_SCALING_EXPONENTS["V"] == pytest.approx(0.0)


def test_r2_adiabatic_consistency() -> None:
    """p·V^(5/3)=const with p=n·keV_J·T → α_p = α_n + α_T = -5/3·α_V."""
    alpha_n = R2_SCALING_EXPONENTS["n"]
    alpha_T = R2_SCALING_EXPONENTS["T"]
    alpha_V = R2_SCALING_EXPONENTS["V"]
    # p ∝ B_w^(alpha_n+alpha_T); p·V^(5/3)=const → alpha_n+alpha_T = -(5/3)*alpha_V
    assert alpha_n + alpha_T == pytest.approx(-(5.0 / 3.0) * alpha_V, rel=1e-10)


# ---------------------------------------------------------------------------
# make_linear_ramp
# ---------------------------------------------------------------------------

def test_linear_ramp_start_end() -> None:
    """Ramp starts at B_w_0 and reaches B_w_peak at t_ramp."""
    B_f, _ = make_linear_ramp(2.0, 8.0, 1e-3)
    assert B_f(0.0) == pytest.approx(2.0)
    assert B_f(1e-3) == pytest.approx(8.0)


def test_linear_ramp_rate() -> None:
    """dB_w/dt is constant during ramp."""
    _, dB_f = make_linear_ramp(2.0, 8.0, 1e-3)
    assert dB_f(0.0) == pytest.approx(6000.0)
    assert dB_f(5e-4) == pytest.approx(6000.0)


def test_linear_ramp_holds_at_peak() -> None:
    """After t_ramp the field is held constant (dB_w/dt = 0)."""
    B_f, dB_f = make_linear_ramp(2.0, 8.0, 1e-3)
    assert B_f(2e-3) == pytest.approx(8.0)
    assert dB_f(2e-3) == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# STEP 2 GATE — form (a) vs form (b) agreement, and B_w^(4/5) log-log slope
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def compression_sol():
    """Run form (a) once and cache the result for all gate tests."""
    return run_compression(
        B_w_0=_B_W_0,
        B_w_peak=_B_W_PEAK,
        T_0=_T_0,
        psi_p=_PSI_P,
        N_i=_N_I,
        r_w=_R_W,
        t_ramp=_T_RAMP,
    )


def test_ode_integration_succeeds(compression_sol) -> None:
    """solve_ivp must succeed and return n_points time values."""
    assert compression_sol.success
    assert len(compression_sol.t) == 300


def test_temperature_increases_monotonically(compression_sol) -> None:
    """Temperature must increase monotonically during compression (dT/dt > 0)."""
    T = compression_sol.y[0]
    assert np.all(np.diff(T) > 0)


def test_form_a_and_b_agree_to_1pct(compression_sol) -> None:
    """Step 2 gate: form (a) and form (b) agree to <1% at ALL time points.

    Uses small x_s_0=0.10 so the high-β approximation in form (b) is very accurate.
    """
    B_w_func, _ = make_linear_ramp(_B_W_0, _B_W_PEAK, _T_RAMP)
    B_w_arr = np.array([B_w_func(t) for t in compression_sol.t])
    T_a = compression_sol.y[0]
    T_b = temperature_from_scaling(_T_0, _B_W_0, B_w_arr)

    rel_err = np.abs(T_a - T_b) / T_b
    max_err = float(np.max(rel_err))
    assert max_err < 0.01, (
        f"Step 2 gate FAILED: max relative error between form (a) and (b) = {max_err:.4%} > 1%"
    )


def test_log_log_slope_is_0pt8(compression_sol) -> None:
    """Step 2 gate: log-log slope of T vs B_w must be 0.8 (NOT 1.0).

    Fits ln(T) = slope·ln(B_w) + intercept over the middle 80% of the ramp
    (avoids ramp-start/end numerical effects at the boundaries).
    """
    B_w_func, _ = make_linear_ramp(_B_W_0, _B_W_PEAK, _T_RAMP)
    B_w_arr = np.array([B_w_func(t) for t in compression_sol.t])
    T_arr = compression_sol.y[0]

    # Use middle 80% of points to avoid edge effects
    n = len(T_arr)
    i0, i1 = int(0.1 * n), int(0.9 * n)
    log_B = np.log(B_w_arr[i0:i1])
    log_T = np.log(T_arr[i0:i1])

    slope, _ = np.polyfit(log_B, log_T, 1)
    assert abs(slope - 0.8) < 0.01, (
        f"Step 2 gate FAILED: log-log slope = {slope:.4f}, expected 0.8 ± 0.01"
    )


def test_slope_not_naive_1pt0(compression_sol) -> None:
    """[H-6] NOTE: confirm exponent is 4/5, not the naive value of 1."""
    B_w_func, _ = make_linear_ramp(_B_W_0, _B_W_PEAK, _T_RAMP)
    B_w_arr = np.array([B_w_func(t) for t in compression_sol.t])
    T_arr = compression_sol.y[0]

    n = len(T_arr)
    i0, i1 = int(0.1 * n), int(0.9 * n)
    slope, _ = np.polyfit(np.log(B_w_arr[i0:i1]), np.log(T_arr[i0:i1]), 1)
    assert abs(slope - 1.0) > 0.1, (
        f"Slope {slope:.4f} is suspiciously close to 1.0 (naive value) — check [H-6]"
    )


def test_final_temperature_matches_b45_formula(compression_sol) -> None:
    """T_final = T_0·(B_w_peak/B_w_0)^(4/5) within 0.5%."""
    T_final_a = float(compression_sol.y[0, -1])
    T_final_b = float(temperature_from_scaling(_T_0, _B_W_0, _B_W_PEAK))
    rel_err = abs(T_final_a - T_final_b) / T_final_b
    assert rel_err < 0.005, (
        f"Final T: form(a)={T_final_a:.5f} keV, form(b)={T_final_b:.5f} keV, "
        f"rel_err={rel_err:.4%}"
    )


# ---------------------------------------------------------------------------
# Conserved quantities — [H-5]
# ---------------------------------------------------------------------------

def test_particle_inventory_constant(compression_sol) -> None:
    """[H-5] N_i = n_i·V = const across the full compression ramp."""
    B_w_func, _ = make_linear_ramp(_B_W_0, _B_W_PEAK, _T_RAMP)
    T_arr = compression_sol.y[0]

    N_check = []
    for t, T_keV in zip(compression_sol.t, T_arr):
        B_w = B_w_func(t)
        st = derive_compression_state(T_keV, B_w, _PSI_P, _N_I, _R_W)
        N_check.append(st["n_i"] * st["V"])

    N_arr = np.array(N_check)
    rel_var = (np.max(N_arr) - np.min(N_arr)) / np.mean(N_arr)
    assert rel_var < 1e-6, (
        f"[H-5] Particle inventory not conserved: rel variation = {rel_var:.2e}"
    )


def test_poloidal_flux_conserved(compression_sol) -> None:
    """[H-5] ψ_p = B_w·π·r_o² = const — purely algebraic, should hold to machine precision."""
    B_w_func, _ = make_linear_ramp(_B_W_0, _B_W_PEAK, _T_RAMP)

    psi_check = []
    for t, T_keV in zip(compression_sol.t, compression_sol.y[0]):
        B_w = B_w_func(t)
        st = derive_compression_state(T_keV, B_w, _PSI_P, _N_I, _R_W)
        r_o = st["r_s"] / np.sqrt(2.0)
        psi_check.append(B_w * np.pi * r_o ** 2)

    psi_arr = np.array(psi_check)
    rel_var = (np.max(psi_arr) - np.min(psi_arr)) / np.mean(psi_arr)
    assert rel_var < 1e-6, (
        f"[H-5] Poloidal flux not conserved: rel variation = {rel_var:.2e}"
    )


def test_adiabatic_invariant_conserved(compression_sol) -> None:
    """[H-5] p·V^(5/3) = const — adiabatic invariant conserved to < 0.1%."""
    B_w_func, _ = make_linear_ramp(_B_W_0, _B_W_PEAK, _T_RAMP)
    T_arr = compression_sol.y[0]

    pV_gamma = []
    for t, T_keV in zip(compression_sol.t, T_arr):
        B_w = B_w_func(t)
        st = derive_compression_state(T_keV, B_w, _PSI_P, _N_I, _R_W)
        p = st["p_mag"]
        V = st["V"]
        pV_gamma.append(p * V ** (5.0 / 3.0))

    pVg = np.array(pV_gamma)
    rel_var = (np.max(pVg) - np.min(pVg)) / np.mean(pVg)
    assert rel_var < 1e-3, (
        f"[H-5] p·V^(5/3) not conserved: rel variation = {rel_var:.2e}"
    )


# ---------------------------------------------------------------------------
# Geometry scaling — R2 exponents
# ---------------------------------------------------------------------------

def test_r_s_scales_as_B_minus_half(compression_sol) -> None:
    """[H-5]+[H-3] r_s ∝ B_w^(-1/2): log-log slope = -0.5."""
    B_w_func, _ = make_linear_ramp(_B_W_0, _B_W_PEAK, _T_RAMP)
    n = len(compression_sol.t)
    i0, i1 = int(0.1 * n), int(0.9 * n)

    B_w_arr = np.array([B_w_func(t) for t in compression_sol.t[i0:i1]])
    r_s_arr = np.array([
        derive_compression_state(T_keV, B_w_func(t), _PSI_P, _N_I, _R_W)["r_s"]
        for t, T_keV in zip(compression_sol.t[i0:i1], compression_sol.y[0, i0:i1])
    ])

    slope, _ = np.polyfit(np.log(B_w_arr), np.log(r_s_arr), 1)
    assert abs(slope - (-0.5)) < 0.01, f"r_s exponent = {slope:.4f}, expected -0.5"


def test_density_scales_as_B_six_fifths(compression_sol) -> None:
    """[H-5] n_i ∝ B_w^(6/5): log-log slope = 1.2."""
    B_w_func, _ = make_linear_ramp(_B_W_0, _B_W_PEAK, _T_RAMP)
    n = len(compression_sol.t)
    i0, i1 = int(0.1 * n), int(0.9 * n)

    B_w_arr = np.array([B_w_func(t) for t in compression_sol.t[i0:i1]])
    n_arr = np.array([
        derive_compression_state(T_keV, B_w_func(t), _PSI_P, _N_I, _R_W)["n_i"]
        for t, T_keV in zip(compression_sol.t[i0:i1], compression_sol.y[0, i0:i1])
    ])

    slope, _ = np.polyfit(np.log(B_w_arr), np.log(n_arr), 1)
    assert abs(slope - 1.2) < 0.02, f"n_i exponent = {slope:.4f}, expected 1.2"


def test_l_s_scales_as_B_minus_one_fifth(compression_sol) -> None:
    """[H-5] l_s ∝ B_w^(-1/5): log-log slope = -0.2."""
    B_w_func, _ = make_linear_ramp(_B_W_0, _B_W_PEAK, _T_RAMP)
    n = len(compression_sol.t)
    i0, i1 = int(0.1 * n), int(0.9 * n)

    B_w_arr = np.array([B_w_func(t) for t in compression_sol.t[i0:i1]])
    l_s_arr = np.array([
        derive_compression_state(T_keV, B_w_func(t), _PSI_P, _N_I, _R_W)["l_s"]
        for t, T_keV in zip(compression_sol.t[i0:i1], compression_sol.y[0, i0:i1])
    ])

    slope, _ = np.polyfit(np.log(B_w_arr), np.log(l_s_arr), 1)
    assert abs(slope - (-0.2)) < 0.02, f"l_s exponent = {slope:.4f}, expected -0.2"


# ---------------------------------------------------------------------------
# Larger compression ratio — robustness
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("compression_ratio", [2.0, 4.0, 6.0, 8.0])
def test_b45_scaling_across_compression_ratios(compression_ratio: float) -> None:
    """Form (a) reproduces T∝B_w^(4/5) for different compression ratios, all < 1% error."""
    B_w_peak = _B_W_0 * compression_ratio
    # Ensure r_s stays inside r_w at peak: r_s_peak = r_s_0/sqrt(ratio)
    r_s_peak = _R_S_0 / np.sqrt(compression_ratio)
    if r_s_peak >= _R_W:
        pytest.skip(f"r_s_peak = {r_s_peak:.3f} m ≥ r_w = {_R_W} m at ratio={compression_ratio}")

    sol = run_compression(_B_W_0, B_w_peak, _T_0, _PSI_P, _N_I, _R_W, _T_RAMP)
    B_w_func, _ = make_linear_ramp(_B_W_0, B_w_peak, _T_RAMP)
    B_w_arr = np.array([B_w_func(t) for t in sol.t])
    T_b = temperature_from_scaling(_T_0, _B_W_0, B_w_arr)
    rel_err = np.max(np.abs(sol.y[0] - T_b) / T_b)
    assert rel_err < 0.01, f"ratio={compression_ratio}×: max error = {rel_err:.4%}"


def test_form_b_temperature_formula_values() -> None:
    """[H-6] Spot-check form (b): T_0*(B_w/B_w_0)^(4/5) at known compression ratios."""
    T_0 = 0.1
    B_w_0 = 2.0
    assert temperature_from_scaling(T_0, B_w_0, 2.0) == pytest.approx(0.1, rel=1e-10)
    # 4× compression: T = 0.1 * 4^0.8 = 0.1 * 3.031 = 0.3031
    assert temperature_from_scaling(T_0, B_w_0, 8.0) == pytest.approx(0.1 * 4.0 ** 0.8, rel=1e-8)
    # Array input
    B_arr = np.array([2.0, 4.0, 8.0])
    T_arr = temperature_from_scaling(T_0, B_w_0, B_arr)
    assert T_arr[0] == pytest.approx(0.1)
    assert T_arr[2] == pytest.approx(0.1 * 4.0 ** 0.8, rel=1e-8)
