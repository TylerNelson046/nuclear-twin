"""Fusion reactivity via Bosch–Hale parametrization.

Implements FaithfulHelionSpec.md §3.7 ([H-12]): Maxwellian-averaged reactivity
⟨σv⟩ for all three fusion branches active in a D-He3 FRC plasma.

[H-12] Bosch-Hale formula (R3 — Bosch & Hale, Nucl. Fusion 32(4), 611 (1992)):
    B_G  = π · α · Z₁ · Z₂ · √(2 · m_r · c²)          [keV^(1/2); from table]
    θ    = T / [1 − T·(C₂ + T·(C₄ + T·C₆)) / (1 + T·(C₃ + T·(C₅ + T·C₇)))]
    ξ    = (B_G² / (4·θ))^(1/3)
    ⟨σv⟩ = C₁ · θ · √(ξ / (m_r·c²·T³)) · exp(−3·ξ)    [cm³/s]
    → multiply by 1e-6 for m³/s

All coefficients, m_r·c², and B_G values are loaded from config.py (HELION_BH_*).
Temperature T must be in keV. A warning is emitted when T falls outside each
branch's validated range (0.2–100 keV for DD; 0.5–190 keV for D-He3).
"""

from __future__ import annotations

import math
import warnings

import config as cfg


def _bosch_hale_single(T_keV: float, coeffs: dict) -> float:
    """[H-12] Core Bosch-Hale evaluation for one branch [cm³/s].

    Args:
        T_keV:  ion temperature [keV]
        coeffs: Bosch-Hale coefficient dict from config.py (HELION_BH_*)
    Returns:
        ⟨σv⟩ [cm³/s]
    Raises:
        ValueError if T_keV ≤ 0
    """
    if T_keV <= 0.0:
        raise ValueError(f"[H-12] T_keV must be positive; got {T_keV}")

    C1 = coeffs["C1"]
    C2 = coeffs["C2"]
    C3 = coeffs["C3"]
    C4 = coeffs["C4"]
    C5 = coeffs["C5"]
    C6 = coeffs["C6"]
    C7 = coeffs["C7"]
    m_r_c2 = coeffs["m_r_c2_keV"]
    B_G    = coeffs["B_G_keV_sqrt"]

    # θ: effective temperature (Horner's scheme per Bosch-Hale Eq. 12)
    num = T_keV * (C2 + T_keV * (C4 + T_keV * C6))
    den = 1.0 + T_keV * (C3 + T_keV * (C5 + T_keV * C7))
    theta = T_keV / (1.0 - num / den)

    # ξ: Gamow-peak energy ratio
    xi = (B_G ** 2 / (4.0 * theta)) ** (1.0 / 3.0)

    # ⟨σv⟩ [cm³/s]
    sigv = C1 * theta * math.sqrt(xi / (m_r_c2 * T_keV ** 3)) * math.exp(-3.0 * xi)
    return sigv


def _warn_if_out_of_range(T_keV: float, branch: str, coeffs: dict) -> None:
    T_min = coeffs["T_min_keV"]
    T_max = coeffs["T_max_keV"]
    if not (T_min <= T_keV <= T_max):
        warnings.warn(
            f"[H-12] {branch}: T={T_keV} keV is outside validated range "
            f"[{T_min}, {T_max}] keV — result may be inaccurate.",
            stacklevel=3,
        )


def sigma_v_dd_n(T_keV: float) -> float:
    """[H-12] ⟨σv⟩ for D(d,n)³He branch [cm³/s].

    Args:
        T_keV: ion temperature [keV], valid range 0.2–100 keV
    Returns:
        ⟨σv⟩ [cm³/s]
    """
    _warn_if_out_of_range(T_keV, "D(d,n)³He", cfg.HELION_BH_DD_N)
    return _bosch_hale_single(T_keV, cfg.HELION_BH_DD_N)


def sigma_v_dd_p(T_keV: float) -> float:
    """[H-12] ⟨σv⟩ for D(d,p)T branch [cm³/s].

    Args:
        T_keV: ion temperature [keV], valid range 0.2–100 keV
    Returns:
        ⟨σv⟩ [cm³/s]
    """
    _warn_if_out_of_range(T_keV, "D(d,p)T", cfg.HELION_BH_DD_P)
    return _bosch_hale_single(T_keV, cfg.HELION_BH_DD_P)


def sigma_v_dhe3(T_keV: float) -> float:
    """[H-12] ⟨σv⟩ for ³He(d,p)⁴He branch [cm³/s].

    Args:
        T_keV: ion temperature [keV], valid range 0.5–190 keV
    Returns:
        ⟨σv⟩ [cm³/s]
    """
    _warn_if_out_of_range(T_keV, "³He(d,p)⁴He", cfg.HELION_BH_HE3D)
    return _bosch_hale_single(T_keV, cfg.HELION_BH_HE3D)


def sigma_v_dd_total(T_keV: float) -> float:
    """[H-12] Total DD reactivity ⟨σv⟩_DD = ⟨σv⟩_DDn + ⟨σv⟩_DDp [cm³/s].

    Both DD branches have equal cross-sections at these temperatures (50:50 branching).

    Args:
        T_keV: ion temperature [keV], valid range 0.2–100 keV
    Returns:
        ⟨σv⟩_DD_total [cm³/s]
    """
    return sigma_v_dd_n(T_keV) + sigma_v_dd_p(T_keV)


def sigma_v_dd_n_si(T_keV: float) -> float:
    """[H-12] ⟨σv⟩ for D(d,n)³He [m³/s]. SI wrapper: result × 10⁻⁶."""
    return sigma_v_dd_n(T_keV) * 1.0e-6


def sigma_v_dd_p_si(T_keV: float) -> float:
    """[H-12] ⟨σv⟩ for D(d,p)T [m³/s]. SI wrapper: result × 10⁻⁶."""
    return sigma_v_dd_p(T_keV) * 1.0e-6


def sigma_v_dhe3_si(T_keV: float) -> float:
    """[H-12] ⟨σv⟩ for ³He(d,p)⁴He [m³/s]. SI wrapper: result × 10⁻⁶."""
    return sigma_v_dhe3(T_keV) * 1.0e-6


def sigma_v_dd_total_si(T_keV: float) -> float:
    """[H-12] Total DD reactivity [m³/s]. SI wrapper: result × 10⁻⁶."""
    return sigma_v_dd_total(T_keV) * 1.0e-6


def sigma_v_dt(T_keV: float) -> float:
    """[H-12] ⟨σv⟩ for D(T,n)⁴He secondary branch [cm³/s].

    Bosch-Hale coefficients from R3 Table IV (config.HELION_BH_DT).
    This branch is zero at t=0 (n_T ≈ 0) but grows as tritium is bred via D(d,p)T.
    Valid range 0.5–190 keV.

    Args:
        T_keV: ion temperature [keV]
    Returns:
        ⟨σv⟩ [cm³/s]
    """
    _warn_if_out_of_range(T_keV, "D(T,n)⁴He", cfg.HELION_BH_DT)
    return _bosch_hale_single(T_keV, cfg.HELION_BH_DT)


def sigma_v_dt_si(T_keV: float) -> float:
    """[H-12] ⟨σv⟩ for D(T,n)⁴He [m³/s]. SI wrapper: result × 10⁻⁶."""
    return sigma_v_dt(T_keV) * 1.0e-6
