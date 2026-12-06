# models/pwr/flux_shape.py — Illustrative axial flux shape for teaching charts.
#
# APPROXIMATION: not a SPEC.md equation. Provides a two-region bare-cosine /
# exponentially suppressed axial profile with migration-length smoothing so the
# Transient dashboard can show rod-induced axial offset without owning physics.

from __future__ import annotations

import numpy as np

# Relaxation length in the rodded zone [m] — AO ~ −0.5 to −0.6 at full insertion.
_LAMBDA_ROD_M: float = 1.0
# Neutron migration length for Gaussian smoothing [m].
_MIGRATION_M: float = 0.075


def _gaussian_smooth_1d(arr: np.ndarray, sigma_samples: float) -> np.ndarray:
    """
    Discrete Gaussian convolution approximating scipy.ndimage.gaussian_filter1d.

    Args:
        arr: 1-D array to smooth
        sigma_samples: Gaussian σ in sample units (must be ≥ 0)

    Returns:
        Smoothed array, same shape as arr (edge: nearest via reflect pad)
    """
    if sigma_samples <= 0.0:
        return np.asarray(arr, dtype=float).copy()
    radius = max(1, int(np.ceil(3.0 * sigma_samples)))
    x = np.arange(-radius, radius + 1, dtype=float)
    kernel = np.exp(-0.5 * (x / sigma_samples) ** 2)
    kernel /= kernel.sum()
    padded = np.pad(np.asarray(arr, dtype=float), radius, mode="edge")
    return np.convolve(padded, kernel, mode="valid")


def axial_flux_shape(
    rod_frac: float,
    fuel_height_m: float,
    n_points: int = 100,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, float, float]:
    """
    Two-region axial flux shape with rod tip and axial offset.

    APPROXIMATION: bare cosine unrodded; exponential suppression above the tip;
    Gaussian migration-length smoothing. Not a SPEC.md equation — teaching only.

    Args:
        rod_frac: rod insertion fraction [0–1], 0 = fully withdrawn
        fuel_height_m: active fuel height H [m]
        n_points: number of axial nodes

    Returns:
        z_m: axial midplane-centered mesh [m]
        phi_bare: bare unrodded cosine shape (unnormalized peak ~1)
        phi_actual: rodded + smoothed shape (clipped ≥ 0, unnormalized)
        z_tip_m: rod tip position from midplane [m]
        ao: axial offset (P_top − P_bot) / P_total [dimensionless]
    """
    H = float(fuel_height_m)
    z = np.linspace(-H / 2.0, H / 2.0, int(n_points))
    dz = float(z[1] - z[0])

    phi_bare = np.cos(np.pi * z / H)

    f_ax = float(np.clip(rod_frac, 0.0, 1.0))
    z_tip = H / 2.0 - f_ax * H

    phi_actual = np.empty(len(z))
    unrod = z <= z_tip
    rod = ~unrod
    phi_actual[unrod] = phi_bare[unrod]
    phi_actual[rod] = phi_bare[rod] * np.exp(-(z[rod] - z_tip) / _LAMBDA_ROD_M)

    phi_actual = _gaussian_smooth_1d(phi_actual, sigma_samples=_MIGRATION_M / dz)
    np.clip(phi_actual, 0.0, None, out=phi_actual)

    top = z > 0.0
    P_top = float(phi_actual[top].sum())
    P_bot = float(phi_actual[~top].sum())
    ao = (P_top - P_bot) / max(P_top + P_bot, 1e-12)

    return z, phi_bare, phi_actual, float(z_tip), float(ao)
