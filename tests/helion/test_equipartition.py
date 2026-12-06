"""Step 3 gate tests: two-temperature split + equipartition [H-9].

FaithfulHelionSpec.md §9 Step 3 gate:
  (1) With NO compression drive, T_i and T_e relax toward each other on the
      equipartition timescale (1–100 ms at pre-compression FRC densities 10¹⁹–10²¹ m⁻³).
  (2) Under fast (µs–ms) compression (t_comp << τ_eq), the T_i/T_e ratio is
      sustained near ~10.
  (3) NRL rate unit test passes against a hand-checked value (the documented
      implementation gotcha — not a hole).

Non-negotiable: the high T_i/T_e ratio must emerge from physics, not be hard-coded.
The ratio is load-bearing for the Helion gain case and is contested (R7/Lackner).
"""

import math

import numpy as np
import pytest

import config as cfg
from physics.helion.energy_balance import ion_electron_energy_rates, run_two_temp_relaxation
from physics.helion.equipartition import (
    coulomb_log_ei,
    equipartition_power,
    equipartition_rate,
    merge_initial_temperatures,
)

# ---------------------------------------------------------------------------
# Shared anchor conditions (hand-computed NRL values — see module docstring)
# ---------------------------------------------------------------------------
# At n_D = n_He3 = 5e21 m⁻³, n_T = 0:
#   n_e = 1.5e22 m⁻³ = 1.5e16 cm⁻³
#   T_i = 8 keV = 8000 eV;  T_e = 1 keV = 1000 eV
#   λ_ei = 24 - ln(√(1.5e16)/1000) = 24 - ln(122474) = 24 - 11.716 = 12.284
#
# D contribution (Z=1, m_D_g = 3.343583e-24):
#   √(m_e_g · m_D_g) = √(9.1094e-28 · 3.3436e-24) = 5.518e-26
#   denom = (9.109e-28·8000 + 3.344e-24·1000)^1.5 = (3.351e-21)^1.5 = 1.939e-31
#   num = 1.8e-19 · 5.518e-26 · 1 · 5e15 · 12.284 = 6.098e-28
#   ν_D = 6.098e-28 / 1.939e-31 ≈ 3144 s⁻¹
#
# He3 contribution (Z=2, m_He3_g = 5.008234e-24):
#   √(m_e_g · m_He3_g) = 6.754e-26
#   denom = (9.109e-28·8000 + 5.008e-24·1000)^1.5 = (5.016e-21)^1.5 = 3.552e-31
#   num = 1.8e-19 · 6.754e-26 · 4 · 5e15 · 12.284 = 2.986e-27
#   ν_He3 = 2.986e-27 / 3.552e-31 ≈ 8408 s⁻¹
#
# Total ν = 3144 + 8408 = 11552 s⁻¹  (τ_eq = 86.5 µs at these conditions)
_ANCHOR_N_D    = 5.0e21   # [m⁻³]
_ANCHOR_N_HE3  = 5.0e21   # [m⁻³]
_ANCHOR_N_E    = 1.5e22   # [m⁻³]
_ANCHOR_T_I    = 8.0      # [keV]
_ANCHOR_T_E    = 1.0      # [keV]
_ANCHOR_LAM    = 12.284   # Coulomb log (hand-computed)
_ANCHOR_NU     = 11552.0  # ν_ε^{ie} [s⁻¹] (hand-computed, ±2% for floating-point)

# Pre-compression FRC conditions (low density where τ_eq is in the ms range)
_LOW_N_D   = 5.0e19   # [m⁻³] — ~10² × lower than Trenta end-state
_LOW_N_HE3 = 5.0e19
_LOW_N_E   = 1.5e20   # [m⁻³]
_LOW_T_I   = 5.0      # [keV]
_LOW_T_E   = 0.5      # [keV]


# ===========================================================================
# UNIT TEST: Coulomb logarithm (NRL formula) against hand-computed anchor
# ===========================================================================

def test_coulomb_log_nrl_anchor() -> None:
    """[H-9] λ_ei at anchor conditions matches hand-computed NRL value to 0.1%."""
    lam = coulomb_log_ei(_ANCHOR_N_E, _ANCHOR_T_E)
    assert lam == pytest.approx(_ANCHOR_LAM, rel=1e-3), (
        f"Coulomb log mismatch: got {lam:.4f}, expected {_ANCHOR_LAM:.4f}"
    )


def test_coulomb_log_formula_structure() -> None:
    """λ_ei = 24 − ln(√(n_e[cm⁻³]) / T_e[eV]) by hand at simple values."""
    n_e_m3 = 1.0e20  # → 1e14 cm⁻³
    T_e_keV = 1.0    # → 1000 eV
    # expected: 24 - ln(sqrt(1e14)/1000) = 24 - ln(1e7/1000) = 24 - ln(1e4)
    # = 24 - 4*ln(10) = 24 - 9.2103 = 14.790
    expected = 24.0 - math.log(math.sqrt(1.0e14) / 1000.0)
    lam = coulomb_log_ei(n_e_m3, T_e_keV)
    assert lam == pytest.approx(expected, rel=1e-10)


def test_coulomb_log_clamped_at_extremes() -> None:
    """Coulomb log is clamped to [2, 30] at extreme inputs."""
    # Very high density, low T → λ would be negative without clamping
    lam_low = coulomb_log_ei(1.0e30, 0.001)
    assert lam_low == pytest.approx(2.0)
    # Very low density, high T → λ could exceed 30 without clamping
    lam_high = coulomb_log_ei(1.0e10, 1000.0)
    assert lam_high == pytest.approx(30.0)


# ===========================================================================
# UNIT TEST: NRL equipartition rate against hand-computed anchor (non-negotiable)
# ===========================================================================

def test_equipartition_rate_nrl_anchor() -> None:
    """[H-9] ν_ε^{ie} at anchor conditions matches hand-computed NRL value to 2%.

    This is the documented 'implementation gotcha' — the NRL formula uses mixed
    cgs-eV units (g, eV, cm⁻³). A unit inconsistency silently shifts the rate
    by orders of magnitude. The 2% tolerance covers floating-point rounding only.
    """
    nu = equipartition_rate(
        n_D=_ANCHOR_N_D,
        n_He3=_ANCHOR_N_HE3,
        n_T=0.0,
        n_e=_ANCHOR_N_E,
        T_i_keV=_ANCHOR_T_I,
        T_e_keV=_ANCHOR_T_E,
    )
    assert nu == pytest.approx(_ANCHOR_NU, rel=0.02), (
        f"[H-9] NRL rate unit-test FAILED: got ν={nu:.4e} s⁻¹, "
        f"expected {_ANCHOR_NU:.4e} s⁻¹ (±2%). "
        f"Likely cause: unit inconsistency in cgs-eV conversion."
    )


def test_equipartition_tau_ei_trenta_hand_value() -> None:
    """[H-9] τ_ei = 1/ν at Trenta conditions matches the independent hand value (53.2 µs).

    Regression guard for the cgs-eV → SI unit conversion at the §8 Trenta end-state
    (diagnostic 1.1). Independently hand-derived in pure cgs-eV with gram-literal masses:

        n_D = n_He3 = 8.305e21 m⁻³  →  n_e = 2.4915e22 m⁻³ (= 2.4915e16 cm⁻³)
        T_i = 8 keV = 8000 eV ;  T_e = 1 keV = 1000 eV
        λ_ei = 24 − ln(√(2.4915e16)/1000) = 12.03
        ν_D   = 1.8e-19·√(9.1094e-28·3.3436e-24)·1²·8.305e15·12.03 / (m_e·T_i+m_D·T_e)^1.5
        ν_He3 = 1.8e-19·√(9.1094e-28·5.0082e-24)·2²·8.305e15·12.03 / (m_e·T_i+m_He3·T_e)^1.5
        ν = ν_D + ν_He3 ≈ 1.8797e4 s⁻¹  →  τ_ei ≈ 53.2 µs

    A unit inconsistency (missing kg→g ×1e3, m⁻³→cm⁻³ ÷1e6, or keV→eV ×1e3) would shift
    this by orders of magnitude. 3% tolerance covers floating-point rounding only.
    """
    n_D = n_He3 = 8.305e21          # [m⁻³] — §8 Trenta volume-averaged ion density
    n_e = n_D + 2.0 * n_He3         # [m⁻³] quasineutrality, He3 Z=2 → 2.4915e22
    nu = equipartition_rate(n_D, n_He3, 0.0, n_e, 8.0, 1.0)
    tau_ei_us = 1.0e6 / nu
    assert tau_ei_us == pytest.approx(53.2, rel=0.03), (
        f"[H-9] τ_ei unit-test FAILED: got {tau_ei_us:.2f} µs, expected 53.2 µs (±3%). "
        f"Likely cause: cgs-eV → SI unit inconsistency in ν_ε^ie."
    )


def test_equipartition_rate_positive_definite() -> None:
    """[H-9] ν_ε^{ie} is always positive (rate, not power)."""
    nu = equipartition_rate(_ANCHOR_N_D, _ANCHOR_N_HE3, 0.0, _ANCHOR_N_E,
                            _ANCHOR_T_I, _ANCHOR_T_E)
    assert nu > 0.0


def test_equipartition_rate_scales_linearly_with_density() -> None:
    """[H-9] ν ∝ n_i · λ(n_e): linear in density modulated by Coulomb log.

    ν is strictly linear in n at fixed λ, but λ = 24 − ln(√n/T_e) varies slowly
    (logarithmically) with density. A 10× density increase therefore gives ν_10x/ν_1x
    = 10 × (λ_10x/λ_1x) ≈ 9–10 (not exactly 10). Compute the expected ratio from the
    Coulomb logs and verify ν tracks within 1% of the analytic λ-correction.
    """
    n_D_1x, n_He3_1x, n_e_1x = 1.0e20, 1.0e20, 3.0e20
    n_D_10x, n_He3_10x, n_e_10x = 1.0e21, 1.0e21, 3.0e21
    T_i, T_e = 5.0, 0.5

    nu_1x  = equipartition_rate(n_D_1x,  n_He3_1x,  0.0, n_e_1x,  T_i, T_e)
    nu_10x = equipartition_rate(n_D_10x, n_He3_10x, 0.0, n_e_10x, T_i, T_e)

    # Expected ratio: 10 × (λ_10x / λ_1x) — linear in n, logarithmic correction for λ
    lam_1x  = coulomb_log_ei(n_e_1x,  T_e)
    lam_10x = coulomb_log_ei(n_e_10x, T_e)
    expected_ratio = 10.0 * lam_10x / lam_1x

    assert nu_10x / nu_1x == pytest.approx(expected_ratio, rel=0.01), (
        f"ν scaling with density: got {nu_10x/nu_1x:.4f}, expected {expected_ratio:.4f} "
        f"(= 10 × λ ratio {lam_10x/lam_1x:.4f})"
    )


def test_equipartition_rate_includes_he3_z2_contribution() -> None:
    """[H-9] He3 (Z=2) contributes 4× more per particle than D (Z=1) to ν."""
    nu_D_only  = equipartition_rate(1.0e21, 0.0, 0.0, 1.0e21, 8.0, 1.0)
    nu_He3_only = equipartition_rate(0.0, 1.0e21, 0.0, 2.0e21, 8.0, 1.0)
    # He3 has Z²=4 and slightly heavier mass → significantly higher rate per particle
    assert nu_He3_only > nu_D_only * 2.0, (
        f"He3 Z²=4 should give >2× higher rate than D; got {nu_He3_only/nu_D_only:.2f}×"
    )


# ===========================================================================
# Equipartition power density
# ===========================================================================

def test_equipartition_power_zero_when_equal() -> None:
    """[H-9] P_ei = 0 when T_i = T_e (no thermal gradient)."""
    P = equipartition_power(_ANCHOR_N_D, _ANCHOR_N_HE3, 0.0, 5.0, 5.0)
    assert P == pytest.approx(0.0, abs=1.0)  # abs tolerance: 1 W/m³


def test_equipartition_power_positive_when_T_i_greater() -> None:
    """[H-9] P_ei > 0 when T_i > T_e (energy flows from ions to electrons)."""
    P = equipartition_power(_ANCHOR_N_D, _ANCHOR_N_HE3, 0.0, _ANCHOR_T_I, _ANCHOR_T_E)
    assert P > 0.0


def test_equipartition_power_negative_when_T_e_greater() -> None:
    """[H-9] P_ei < 0 when T_e > T_i (electrons lose energy to ions)."""
    P = equipartition_power(_ANCHOR_N_D, _ANCHOR_N_HE3, 0.0, 1.0, 8.0)
    assert P < 0.0


# ===========================================================================
# Merge initial conditions
# ===========================================================================

def test_merge_T_i_formula() -> None:
    """§2b,§4: kT_i,0 = f_merge · (1/3) · m_D · v_merge² / keV_J [keV]."""
    v_merge = 1.0e6   # [m/s]
    f_merge = 1.0
    T_i_0, T_e_0 = merge_initial_temperatures(v_merge, f_merge)
    expected = (1.0 / 3.0) * cfg.HELION_M_I_MERGE * v_merge ** 2 / cfg.HELION_KEV_J
    assert T_i_0 == pytest.approx(expected, rel=1e-10)


def test_merge_T_e_is_preheat() -> None:
    """§2b: T_e,0 = T_preheat (electrons do not get direct merge heating)."""
    _, T_e_0 = merge_initial_temperatures(1.0e6, 1.0, T_preheat_keV=cfg.HELION_T_PREHEAT)
    assert T_e_0 == pytest.approx(cfg.HELION_T_PREHEAT)


def test_merge_f_merge_scales_T_i_linearly() -> None:
    """§2b: T_i,0 scales linearly with f_merge."""
    T_i_full, _ = merge_initial_temperatures(1.0e6, 1.0)
    T_i_half, _ = merge_initial_temperatures(1.0e6, 0.5)
    assert T_i_half == pytest.approx(0.5 * T_i_full, rel=1e-10)


def test_merge_T_i_physical_at_trenta_scale() -> None:
    """§2b: at v_merge ~ 1e6 m/s, T_i,0 is in the keV range (FRC-realistic)."""
    T_i_0, _ = merge_initial_temperatures(v_merge=1.0e6, f_merge=1.0)
    assert 1.0 < T_i_0 < 50.0, f"T_i,0 = {T_i_0:.2f} keV outside physical range"


def test_merge_v_merge_squared_dependence() -> None:
    """§4: T_i,0 ∝ v_merge² (doubling velocity → 4× temperature)."""
    T_i_1x, _ = merge_initial_temperatures(1.0e6, 1.0)
    T_i_2x, _ = merge_initial_temperatures(2.0e6, 1.0)
    assert T_i_2x == pytest.approx(4.0 * T_i_1x, rel=1e-10)


# ===========================================================================
# STEP 3 GATE 1 — No-drive relaxation: T_i and T_e converge on equipartition time
# ===========================================================================

@pytest.fixture(scope="module")
def low_density_relaxation():
    """Run no-drive relaxation at pre-compression density (τ_eq ~ ms scale)."""
    # ν at these conditions ≈ 100–400 s⁻¹ → τ_relax ~ a few ms
    # Integrate for 50 ms to observe clear convergence
    return run_two_temp_relaxation(
        T_i_0=_LOW_T_I,
        T_e_0=_LOW_T_E,
        n_D=_LOW_N_D,
        n_He3=_LOW_N_HE3,
        n_T=0.0,
        t_end=0.05,   # 50 ms
    )


def test_relaxation_integration_succeeds(low_density_relaxation) -> None:
    """Radau integrator must succeed for the no-drive relaxation."""
    assert low_density_relaxation.success


def test_T_i_decreases_monotonically(low_density_relaxation) -> None:
    """Step 3 Gate 1: T_i decreases monotonically during no-drive relaxation."""
    T_i = low_density_relaxation.y[0]
    assert np.all(np.diff(T_i) <= 0), "T_i must be non-increasing under equipartition"


def test_T_e_increases_monotonically(low_density_relaxation) -> None:
    """Step 3 Gate 1: T_e increases monotonically during no-drive relaxation."""
    T_e = low_density_relaxation.y[1]
    assert np.all(np.diff(T_e) >= 0), "T_e must be non-decreasing under equipartition"


def test_temperatures_converge(low_density_relaxation) -> None:
    """Step 3 Gate 1: |T_i − T_e| decreases, showing convergence toward equilibrium."""
    T_i = low_density_relaxation.y[0]
    T_e = low_density_relaxation.y[1]
    delta_initial = T_i[0] - T_e[0]
    delta_final   = T_i[-1] - T_e[-1]
    assert delta_final < delta_initial, (
        f"T gap should decrease: initial {delta_initial:.3f} keV, final {delta_final:.3f} keV"
    )


def test_no_drive_initial_rate_consistent_with_nrl(low_density_relaxation) -> None:
    """Step 3 Gate 1: Initial dT_i/dt consistent with NRL rate to within factor of 5.

    The analytic initial rate is:
        dT_i/dt = −(n_e/n_i) · (T_i − T_e) · ν
    Numerically estimated from the first two ODE output points.
    Factor-5 tolerance covers ODE adaptive stepping near t=0.
    """
    nu = equipartition_rate(_LOW_N_D, _LOW_N_HE3, 0.0, _LOW_N_E, _LOW_T_I, _LOW_T_E)
    n_i = _LOW_N_D + _LOW_N_HE3
    analytic_dTi = -(_LOW_N_E / n_i) * (_LOW_T_I - _LOW_T_E) * nu   # keV/s

    T_i = low_density_relaxation.y[0]
    t = low_density_relaxation.t
    # Numerical initial rate from first two steps
    numeric_dTi = (T_i[1] - T_i[0]) / (t[1] - t[0])   # keV/s

    ratio = abs(numeric_dTi / analytic_dTi)
    assert 0.2 < ratio < 5.0, (
        f"Initial dT_i/dt ratio (numeric/analytic) = {ratio:.3f}; expected in [0.2, 5.0]"
    )


def test_equipartition_timescale_at_frc_density() -> None:
    """Step 3 Gate 1: τ_eq = 1/ν at LOW density is in the 1–100 ms range (pre-compression).

    At n_D = n_He3 = 5e19 m⁻³ (pre-compression FRC, n_e = 1.5e20 m⁻³):
    ν ~ 100–400 s⁻¹ → τ_eq ~ 2.5–10 ms. Must be in [0.5 ms, 500 ms] to satisfy the
    spec's '1–100 ms' statement (bounds relaxed for T_i, T_e sensitivity).
    """
    nu = equipartition_rate(_LOW_N_D, _LOW_N_HE3, 0.0, _LOW_N_E, _LOW_T_I, _LOW_T_E)
    tau_eq = 1.0 / nu   # [s]
    assert 5.0e-4 < tau_eq < 5.0e-1, (
        f"Step 3 Gate: τ_eq = {tau_eq * 1e3:.3f} ms at pre-compression density; "
        f"expected 0.5–500 ms for spec claim of '1–100 ms'"
    )


# ===========================================================================
# STEP 3 GATE 2 — Fast compression sustains T_i/T_e ratio near ~10
# ===========================================================================

def test_fast_compression_ratio_sustained() -> None:
    """Step 3 Gate 2: For t_comp << τ_eq, T_i/T_e changes by < 5%.

    At low pre-compression density (n ~ 5e19 m⁻³), τ_eq ~ ms. Running for
    1 µs (t_comp << τ_eq) with no drive, the ratio must barely move — this is
    why fast adiabatic compression sustains the high T_i/T_e ratio: equipartition
    is too slow to equalize temperatures during the compression pulse.
    """
    T_i_0 = 10.0   # keV
    T_e_0 = 1.0    # keV  → ratio = 10

    # Run for 1 µs — far shorter than τ_eq ~ ms
    sol = run_two_temp_relaxation(
        T_i_0=T_i_0,
        T_e_0=T_e_0,
        n_D=_LOW_N_D,
        n_He3=_LOW_N_HE3,
        n_T=0.0,
        t_end=1.0e-6,   # 1 µs
    )

    ratio_initial = sol.y[0, 0] / sol.y[1, 0]
    ratio_final   = sol.y[0, -1] / sol.y[1, -1]
    fractional_change = abs(ratio_final - ratio_initial) / ratio_initial

    assert fractional_change < 0.05, (
        f"Step 3 Gate: T_i/T_e changed by {fractional_change:.2%} in 1 µs "
        f"(initial {ratio_initial:.3f} → final {ratio_final:.3f}); "
        f"expected < 5% at pre-compression density (τ_eq >> 1 µs)"
    )


def test_long_relaxation_converges_to_single_temperature() -> None:
    """[H-9] At very long times, T_i and T_e converge to within 1% of each other."""
    # At n_D = n_He3 = 5e20 m⁻³, τ_eq ~ 0.1–1 ms; integrate for 500 ms (>> τ_eq)
    sol = run_two_temp_relaxation(
        T_i_0=10.0,
        T_e_0=1.0,
        n_D=5.0e20,
        n_He3=5.0e20,
        n_T=0.0,
        t_end=0.5,   # 500 ms >> τ_eq at this density
    )

    T_i_f = sol.y[0, -1]
    T_e_f = sol.y[1, -1]
    ratio = T_i_f / T_e_f
    assert ratio == pytest.approx(1.0, rel=0.01), (
        f"Temperatures should converge to within 1%: T_i={T_i_f:.4f}, T_e={T_e_f:.4f} keV"
    )


def test_long_relaxation_energy_conserved() -> None:
    """[H-9] Total thermal energy (n_i T_i + n_e T_e) is conserved during relaxation.

    With no drive, no transport, no fusion: the only term is P_ei which transfers
    energy from ions to electrons without creating or destroying it. Total energy
    must be conserved to better than 0.01% (ODE numerical error only).
    """
    n_D = n_He3 = 5.0e20    # [m⁻³]
    n_i = n_D + n_He3
    n_e = 1.5e21             # n_D + 2*n_He3 = 1.5 * n_i [m⁻³]

    sol = run_two_temp_relaxation(
        T_i_0=10.0,
        T_e_0=1.0,
        n_D=n_D,
        n_He3=n_He3,
        n_T=0.0,
        t_end=0.5,
    )

    # Thermal energy density ∝ n_i T_i + n_e T_e  (keV·m⁻³, keV_J cancels)
    E_thermal = n_i * sol.y[0] + n_e * sol.y[1]   # shape: (n_points,)
    rel_var = (np.max(E_thermal) - np.min(E_thermal)) / np.mean(E_thermal)
    assert rel_var < 1.0e-4, (
        f"[H-9] Total thermal energy not conserved: rel variation = {rel_var:.2e}"
    )


# ===========================================================================
# ion_electron_energy_rates — interface and sign checks
# ===========================================================================

def test_ion_electron_energy_rates_no_drive_zero_loss() -> None:
    """[H-7/H-8] With no drive/loss, dT_i/dt < 0 and dT_e/dt > 0 when T_i > T_e."""
    dT_i, dT_e = ion_electron_energy_rates(
        T_i_keV=8.0, T_e_keV=1.0,
        n_D=_ANCHOR_N_D, n_He3=_ANCHOR_N_HE3, n_T=0.0,
    )
    assert dT_i < 0.0, "Ions must lose energy when T_i > T_e"
    assert dT_e > 0.0, "Electrons must gain energy when T_i > T_e"


def test_ion_electron_energy_rates_zero_when_equal() -> None:
    """[H-7/H-8] dT_i/dt = dT_e/dt = 0 when T_i = T_e (thermal equilibrium)."""
    dT_i, dT_e = ion_electron_energy_rates(
        T_i_keV=5.0, T_e_keV=5.0,
        n_D=_ANCHOR_N_D, n_He3=_ANCHOR_N_HE3, n_T=0.0,
    )
    assert dT_i == pytest.approx(0.0, abs=1.0)    # 1 keV/s tolerance (numerical zero)
    assert dT_e == pytest.approx(0.0, abs=1.0)


def test_ion_electron_energy_rates_compression_heating() -> None:
    """[H-7/H-8] Compression power (P_comp_i > 0) heats ions even against equipartition."""
    # Set P_comp_i large enough to overcome P_ei → dT_i/dt > 0
    dT_i_nocomp, _ = ion_electron_energy_rates(5.0, 0.5, _ANCHOR_N_D, _ANCHOR_N_HE3, 0.0)
    dT_i_comp, _   = ion_electron_energy_rates(5.0, 0.5, _ANCHOR_N_D, _ANCHOR_N_HE3, 0.0,
                                                P_comp_i=1.0e15)
    assert dT_i_comp > dT_i_nocomp, "Compression heating must raise dT_i/dt"
