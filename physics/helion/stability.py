"""0D stability proxies and Lawson triple-product diagnostic.

Implements FaithfulHelionSpec.md §3.10 ([H-16], [H-17]).

[H-16] Kinetic parameter s* = r_s/ρ_i and elongation E = l_s/(2·r_s) are 0D
PROXIES — tilt MHD dynamics are not evolved. Departures from the empirically
validated envelope (config.HELION_STABILITY_*) return UI-facing warning strings;
values are still computed (never silently dropped).

[H-17] Lawson triple product Φ = n_i · T_i · τ_E [m⁻³·keV·s].
"""

from __future__ import annotations

from dataclasses import dataclass

import config as cfg
from physics.helion.transport import gyroradius_deuteron

_PROXY_DISCLAIMER = (
    "0D stability proxies only — s* and E do not evolve tilt MHD dynamics; "
    "warnings flag departures from the empirical FRC envelope (R6), not a "
    "full stability solve."
)


def kinetic_parameter(r_s: float, T_i_keV: float, B_w: float) -> float:
    """[H-16] Kinetic stability parameter s* = r_s / ρ_i. FaithfulHelionSpec.md §3.10.

    Low s* → stronger kinetic tilt stabilization. Uses the same thermal-deuteron
    ρ_i definition as [H-11] (transport.gyroradius_deuteron).

    Args:
        r_s:      separatrix radius [m]
        T_i_keV:  ion temperature [keV]
        B_w:      wall/compression magnetic field [T]
    Returns:
        s* [dimensionless]
    """
    rho_i = gyroradius_deuteron(T_i_keV, B_w)
    return float(r_s / rho_i)


def elongation(r_s: float, l_s: float) -> float:
    """[H-16] Separatrix elongation E = l_s / (2·r_s). FaithfulHelionSpec.md §3.10.

    Higher elongation → more tilt-stable in the MHD picture (R6). This is a
    geometric proxy, not a time-evolved stability calculation.

    Args:
        r_s: separatrix radius [m]
        l_s: separatrix length [m]
    Returns:
        E [dimensionless]
    """
    if r_s <= 0.0:
        raise ValueError(f"[H-16] r_s must be positive; got {r_s}")
    return float(l_s / (2.0 * r_s))


def s_star_over_elongation(s_star: float, elongation_E: float) -> float:
    """[H-16] Combined kinetic/geometry tilt proxy s*/E. FaithfulHelionSpec.md §3.10.

    Empirically validated FRC experiments cluster at s*/E ≲ HELION_STABILITY_S_STAR_OVER_E_MAX
    for kinetic-ion tilt stabilization (R6 literature).

    Args:
        s_star:       kinetic parameter r_s/ρ_i [dimensionless]
        elongation_E: elongation l_s/(2·r_s) [dimensionless]
    Returns:
        s*/E [dimensionless]
    """
    if elongation_E <= 0.0:
        raise ValueError(f"[H-16] elongation must be positive; got {elongation_E}")
    return float(s_star / elongation_E)


def lawson_triple_product(n_i: float, T_i_keV: float, tau_E: float) -> float:
    """[H-17] Lawson triple product Φ = n_i · T_i · τ_E. FaithfulHelionSpec.md §3.10.

    Diagnostic only — not a confinement or ignition criterion by itself in this
    pulsed FRC model.

    Args:
        n_i:     total ion number density [m⁻³]
        T_i_keV: ion temperature [keV]
        tau_E:   energy confinement time [s]
    Returns:
        Φ [m⁻³·keV·s]
    """
    return float(n_i * T_i_keV * tau_E)


@dataclass(frozen=True)
class StabilityProxies:
    """[H-16],[H-17] Stability and Lawson diagnostics for UI surfacing."""

    s_star: float
    elongation: float
    s_star_over_E: float
    lawson_triple_product: float | None
    in_band: bool
    warnings: tuple[str, ...]
    proxy_disclaimer: str = _PROXY_DISCLAIMER


def _stability_warnings(s_star: float, elongation_E: float, s_over_E: float) -> tuple[str, ...]:
    """Build UI-facing [H-16] band warnings (never silent)."""
    msgs: list[str] = []
    if elongation_E < cfg.HELION_STABILITY_ELONGATION_MIN:
        msgs.append(
            f"[H-16] Elongation E={elongation_E:.3f} is below the empirical minimum "
            f"{cfg.HELION_STABILITY_ELONGATION_MIN:.1f} — MHD tilt margin is degraded "
            f"(0D proxy; actual tilt dynamics not modeled)."
        )
    if s_over_E > cfg.HELION_STABILITY_S_STAR_OVER_E_MAX:
        msgs.append(
            f"[H-16] s*/E={s_over_E:.3f} exceeds the kinetic stabilization envelope "
            f"{cfg.HELION_STABILITY_S_STAR_OVER_E_MAX:.1f} (s*={s_star:.2f}, E={elongation_E:.3f}) "
            f"— outside the empirically validated FRC band (0D proxy only)."
        )
    return tuple(msgs)


def evaluate_stability_proxies(
    r_s: float,
    l_s: float,
    T_i_keV: float,
    B_w: float,
    n_i: float | None = None,
    tau_E: float | None = None,
) -> StabilityProxies:
    """[H-16],[H-17] Compute stability proxies and band warnings for one plasma state.

    Always returns numeric proxies even when out-of-band; warnings carry the
    UI-facing caveat per FaithfulHelionSpec.md §3.10 and §7.

    Args:
        r_s:      separatrix radius [m]
        l_s:      separatrix length [m]
        T_i_keV:  ion temperature [keV]
        B_w:      wall/compression magnetic field [T]
        n_i:      total ion density [m⁻³] (optional; enables [H-17])
        tau_E:    energy confinement time [s] (optional; enables [H-17])
    Returns:
        StabilityProxies with values, in_band flag, and warning messages
    """
    s_star = kinetic_parameter(r_s, T_i_keV, B_w)
    elongation_E = elongation(r_s, l_s)
    s_over_E = s_star_over_elongation(s_star, elongation_E)
    warnings = _stability_warnings(s_star, elongation_E, s_over_E)

    phi: float | None = None
    if n_i is not None and tau_E is not None:
        phi = lawson_triple_product(n_i, T_i_keV, tau_E)

    return StabilityProxies(
        s_star=s_star,
        elongation=elongation_E,
        s_star_over_E=s_over_E,
        lawson_triple_product=phi,
        in_band=len(warnings) == 0,
        warnings=warnings,
    )
