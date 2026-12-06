"""Step 4 gate tests: Bosch-Hale fusion reactivity [H-12].

FaithfulHelionSpec.md §9 Step 4 gate:
  Match every entry in the §3.7 validation table at 10/20/50/100 keV
  within R-matrix tolerance (Bosch & Hale quote ≲2% for DD, ≲4% for D-He3;
  tolerance set to 5% to cover the tabulated precision).

All reference values are from the §3.7 table in FaithfulHelionSpec.md.
Units: ⟨σv⟩ in cm³/s unless noted.
"""

import warnings

import pytest

from physics.helion.reactivity import (
    sigma_v_dd_n,
    sigma_v_dd_p,
    sigma_v_dd_total,
    sigma_v_dhe3,
    sigma_v_dd_n_si,
    sigma_v_dd_p_si,
    sigma_v_dhe3_si,
    sigma_v_dd_total_si,
)

# ---------------------------------------------------------------------------
# §3.7 validation table (cm³/s) — Step 4 gate
# ---------------------------------------------------------------------------
# | T (keV) | D(d,n)³He    | D(d,p)T      | DD total     | ³He(d,p)⁴He  |
# | 10      | 6.02×10⁻¹⁹  | 5.78×10⁻¹⁹  | 1.18×10⁻¹⁸  | 2.12×10⁻¹⁹  |
# | 20      | 2.60×10⁻¹⁸  | 2.40×10⁻¹⁸  | 5.00×10⁻¹⁸  | 3.48×10⁻¹⁸  |
# | 50      | —            | —            | 2.12×10⁻¹⁷  | 5.55×10⁻¹⁷  |
# | 100     | —            | —            | 4.93×10⁻¹⁷  | 1.72×10⁻¹⁶  |

_TOL = 0.05   # 5% — R-matrix tolerance per spec Step 4 gate

# DD branch table entries with individual branch values
_DD_N_TABLE = [(10.0, 6.02e-19), (20.0, 2.60e-18)]
_DD_P_TABLE = [(10.0, 5.78e-19), (20.0, 2.40e-18)]
_DD_TOTAL_TABLE = [
    (10.0, 1.18e-18),
    (20.0, 5.00e-18),
    (50.0, 2.12e-17),
    (100.0, 4.93e-17),
]
_DHE3_TABLE = [
    (10.0, 2.12e-19),
    (20.0, 3.48e-18),
    (50.0, 5.55e-17),
    (100.0, 1.72e-16),
]


# ===========================================================================
# STEP 4 GATE — §3.7 validation table (non-negotiable)
# ===========================================================================

@pytest.mark.parametrize("T_keV,expected", _DD_N_TABLE)
def test_dd_n_matches_spec_table(T_keV: float, expected: float) -> None:
    """Step 4 gate [H-12]: D(d,n)³He matches §3.7 table within 5%."""
    got = sigma_v_dd_n(T_keV)
    assert got == pytest.approx(expected, rel=_TOL), (
        f"D(d,n)³He at {T_keV} keV: got {got:.3e}, expected {expected:.3e} cm³/s"
    )


@pytest.mark.parametrize("T_keV,expected", _DD_P_TABLE)
def test_dd_p_matches_spec_table(T_keV: float, expected: float) -> None:
    """Step 4 gate [H-12]: D(d,p)T matches §3.7 table within 5%."""
    got = sigma_v_dd_p(T_keV)
    assert got == pytest.approx(expected, rel=_TOL), (
        f"D(d,p)T at {T_keV} keV: got {got:.3e}, expected {expected:.3e} cm³/s"
    )


@pytest.mark.parametrize("T_keV,expected", _DD_TOTAL_TABLE)
def test_dd_total_matches_spec_table(T_keV: float, expected: float) -> None:
    """Step 4 gate [H-12]: DD total = DDn + DDp matches §3.7 table within 5%."""
    got = sigma_v_dd_total(T_keV)
    assert got == pytest.approx(expected, rel=_TOL), (
        f"DD total at {T_keV} keV: got {got:.3e}, expected {expected:.3e} cm³/s"
    )


@pytest.mark.parametrize("T_keV,expected", _DHE3_TABLE)
def test_dhe3_matches_spec_table(T_keV: float, expected: float) -> None:
    """Step 4 gate [H-12]: ³He(d,p)⁴He matches §3.7 table within 5%."""
    got = sigma_v_dhe3(T_keV)
    assert got == pytest.approx(expected, rel=_TOL), (
        f"³He(d,p)⁴He at {T_keV} keV: got {got:.3e}, expected {expected:.3e} cm³/s"
    )


# ===========================================================================
# DD branching ratio — ~50:50 at relevant temperatures
# ===========================================================================

@pytest.mark.parametrize("T_keV", [10.0, 20.0])
def test_dd_branching_ratio_near_fifty_fifty(T_keV: float) -> None:
    """[H-12]: DDn / DDp ≈ 1 at 10–20 keV (both branches equally likely)."""
    ratio = sigma_v_dd_n(T_keV) / sigma_v_dd_p(T_keV)
    assert ratio == pytest.approx(1.0, rel=0.10), (
        f"DD branching ratio at {T_keV} keV: {ratio:.4f}, expected near 1.0"
    )


def test_dd_total_equals_sum_of_branches() -> None:
    """[H-12]: DD total is exactly DDn + DDp (algebraic identity, no tolerance)."""
    for T in [5.0, 10.0, 20.0, 50.0, 80.0]:
        total = sigma_v_dd_total(T)
        summed = sigma_v_dd_n(T) + sigma_v_dd_p(T)
        assert total == pytest.approx(summed, rel=1e-12), (
            f"sigma_v_dd_total != DDn + DDp at T={T} keV"
        )


# ===========================================================================
# Monotonicity: ⟨σv⟩ is strictly increasing over the FRC operating range
# ===========================================================================

@pytest.mark.parametrize("func", [sigma_v_dd_n, sigma_v_dd_p, sigma_v_dd_total, sigma_v_dhe3])
def test_sigma_v_monotonically_increasing(func) -> None:
    """[H-12]: ⟨σv⟩ is monotonically increasing from 1 to 100 keV."""
    T_arr = [1.0, 2.0, 5.0, 10.0, 20.0, 50.0, 100.0]
    vals = [func(T) for T in T_arr]
    for i in range(len(vals) - 1):
        assert vals[i] < vals[i + 1], (
            f"{func.__name__}: not monotone at T={T_arr[i]}→{T_arr[i+1]} keV "
            f"({vals[i]:.3e} → {vals[i+1]:.3e})"
        )


# ===========================================================================
# Physical bounds: ⟨σv⟩ must be positive
# ===========================================================================

@pytest.mark.parametrize("T_keV", [0.5, 1.0, 5.0, 10.0, 20.0, 50.0, 100.0])
def test_sigma_v_positive_over_range(T_keV: float) -> None:
    """[H-12]: All branches return positive ⟨σv⟩ over the FRC operating range."""
    assert sigma_v_dd_n(T_keV) > 0.0
    assert sigma_v_dd_p(T_keV) > 0.0
    assert sigma_v_dd_total(T_keV) > 0.0
    assert sigma_v_dhe3(T_keV) > 0.0


# ===========================================================================
# SI wrappers: m³/s = cm³/s × 1e-6 exactly
# ===========================================================================

@pytest.mark.parametrize("T_keV", [10.0, 20.0, 50.0])
def test_si_wrapper_dd_n(T_keV: float) -> None:
    """SI wrapper returns cm³/s × 1e-6 to machine precision."""
    assert sigma_v_dd_n_si(T_keV) == pytest.approx(sigma_v_dd_n(T_keV) * 1.0e-6, rel=1e-12)


@pytest.mark.parametrize("T_keV", [10.0, 20.0, 50.0])
def test_si_wrapper_dd_p(T_keV: float) -> None:
    assert sigma_v_dd_p_si(T_keV) == pytest.approx(sigma_v_dd_p(T_keV) * 1.0e-6, rel=1e-12)


@pytest.mark.parametrize("T_keV", [10.0, 20.0, 50.0])
def test_si_wrapper_dhe3(T_keV: float) -> None:
    assert sigma_v_dhe3_si(T_keV) == pytest.approx(sigma_v_dhe3(T_keV) * 1.0e-6, rel=1e-12)


@pytest.mark.parametrize("T_keV", [10.0, 20.0, 50.0])
def test_si_wrapper_dd_total(T_keV: float) -> None:
    assert sigma_v_dd_total_si(T_keV) == pytest.approx(sigma_v_dd_total(T_keV) * 1.0e-6, rel=1e-12)


# ===========================================================================
# Out-of-range warning
# ===========================================================================

def test_dd_warns_below_T_min() -> None:
    """[H-12]: Warning emitted when T < 0.2 keV (below DD valid range)."""
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        sigma_v_dd_n(0.1)
    assert len(w) == 1
    assert "[H-12]" in str(w[0].message)


def test_dhe3_warns_above_T_max() -> None:
    """[H-12]: Warning emitted when T > 190 keV (above D-He3 valid range)."""
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        sigma_v_dhe3(200.0)
    assert len(w) == 1
    assert "[H-12]" in str(w[0].message)


def test_no_warning_within_valid_range() -> None:
    """[H-12]: No warning when T is inside the validated range."""
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        sigma_v_dd_n(10.0)
        sigma_v_dd_p(10.0)
        sigma_v_dhe3(10.0)
    assert len(w) == 0, f"Unexpected warnings: {[str(x.message) for x in w]}"


# ===========================================================================
# ValueError on non-physical input
# ===========================================================================

def test_raises_on_zero_temperature() -> None:
    """[H-12]: ValueError raised for T = 0 keV."""
    with pytest.raises(ValueError, match=r"\[H-12\]"):
        sigma_v_dd_n(0.0)


def test_raises_on_negative_temperature() -> None:
    """[H-12]: ValueError raised for T < 0 keV."""
    with pytest.raises(ValueError, match=r"\[H-12\]"):
        sigma_v_dhe3(-5.0)


# ===========================================================================
# Cross-branch ordering: D-He3 > DD at high T (Helion's operating regime)
# ===========================================================================

@pytest.mark.parametrize("T_keV", [50.0, 100.0])
def test_dhe3_dominates_dd_at_high_T(T_keV: float) -> None:
    """³He(d,p)⁴He reactivity exceeds DD total at ≥50 keV (D-He3 FRC regime)."""
    sv_dhe3 = sigma_v_dhe3(T_keV)
    sv_dd   = sigma_v_dd_total(T_keV)
    assert sv_dhe3 > sv_dd, (
        f"At {T_keV} keV, ³He(d,p)⁴He ({sv_dhe3:.3e}) should exceed DD ({sv_dd:.3e})"
    )


def test_dd_dominates_dhe3_at_low_T() -> None:
    """DD reactivity exceeds ³He(d,p)⁴He at low T (Gamow barriers differ)."""
    T_keV = 5.0
    assert sigma_v_dd_total(T_keV) > sigma_v_dhe3(T_keV)
