# models/pwr/rods.py — Control-rod S-curve worth. Eq I.1.1c
#
# W(f) = W_total · [f − sin(2π·f) / (2π)],  f ∈ [0, 1]
# Insertion removes reactivity (returned pcm / dk/k ≤ 0).

from __future__ import annotations

import math

from scipy.optimize import brentq

from config import ROD_WORTH_TOTAL_PCM


def rod_worth_pcm(
    rod_fraction_inserted: float,
    *,
    W_total_pcm: float = ROD_WORTH_TOTAL_PCM,
) -> float:
    """
    Control-rod reactivity via cosine-integral (S-curve) worth. Eq I.1.1c

    Args:
        rod_fraction_inserted: insertion fraction [0 = fully withdrawn, 1 = fully inserted]
        W_total_pcm: total bank worth magnitude [pcm] (≥ 0)

    Returns:
        rho_rods: rod reactivity contribution [pcm], ≤ 0
    """
    f = float(max(0.0, min(1.0, rod_fraction_inserted)))
    w_total = float(max(0.0, W_total_pcm))
    magnitude = w_total * (f - math.sin(2.0 * math.pi * f) / (2.0 * math.pi))
    return -magnitude


def rod_worth_dk_k(
    rod_fraction_inserted: float,
    *,
    W_total_pcm: float = ROD_WORTH_TOTAL_PCM,
) -> float:
    """
    Control-rod reactivity via S-curve. Eq I.1.1c

    Returns:
        rho_rods: rod reactivity [dk/k], ≤ 0
    """
    return rod_worth_pcm(rod_fraction_inserted, W_total_pcm=W_total_pcm) / 1e5


def rod_diff_worth_pcm_per_pct(
    rod_fraction_inserted: float,
    *,
    W_total_pcm: float = ROD_WORTH_TOTAL_PCM,
) -> float:
    """
    Differential rod worth at insertion fraction [pcm per 1 % insertion]. Eq I.1.1c

    Analytic derivative of the S-curve magnitude:
        dW/df = W_total · (1 − cos(2π·f))

    Args:
        rod_fraction_inserted: insertion fraction [0–1]
        W_total_pcm: total bank worth magnitude [pcm] (≥ 0)

    Returns:
        dW per 1 % insertion [pcm / %], ≥ 0
    """
    f = float(max(0.0, min(1.0, rod_fraction_inserted)))
    w_total = float(max(0.0, W_total_pcm))
    return w_total * (1.0 - math.cos(2.0 * math.pi * f)) * 0.01


def invert_rod_worth_pcm(
    rod_worth_pcm: float,
    *,
    W_total_pcm: float = ROD_WORTH_TOTAL_PCM,
) -> float:
    """
    Invert the S-curve to recover insertion fraction from rod worth. Eq I.1.1c

    Args:
        rod_worth_pcm: rod reactivity contribution [pcm], ≤ 0 (negative = inserted)
        W_total_pcm: total bank worth magnitude [pcm] (≥ 0)

    Returns:
        f: insertion fraction [0 = fully withdrawn, 1 = fully inserted]
    """
    w_total = float(max(0.0, W_total_pcm))
    if rod_worth_pcm >= -1e-9 or w_total <= 0.0:
        return 0.0
    magnitude = abs(float(rod_worth_pcm))
    if magnitude >= w_total:
        return 1.0

    def _obj(f: float) -> float:
        return w_total * (f - math.sin(2.0 * math.pi * f) / (2.0 * math.pi)) - magnitude

    try:
        return float(brentq(_obj, 0.0, 1.0, xtol=1e-6))
    except ValueError:
        return magnitude / w_total
