"""Helion FRC scenario presets — FaithfulHelionSpec.md Phase 11.

Named bundles of the five §2b core slider values plus optional driver shapes.
Not UI code: consumed by ``sim_runner`` and surfaced to the panel via import.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Final

import config as cfg
from physics.helion.params import SinglePulseParams


class DriverShape(str, Enum):
    """B_w(t) driver variant beyond the standard compress → hold → expand ramp."""

    STANDARD = "standard"
    MAGNET_QUENCH = "magnet_quench"


@dataclass(frozen=True)
class ScenarioPreset:
    """One-click scenario: sliders + optional mid-pulse driver shape."""

    key: str
    name: str
    description: str
    params: SinglePulseParams
    driver_shape: DriverShape = DriverShape.STANDARD


def _params(**kwargs: float | int) -> SinglePulseParams:
    """Build validated params (n_points fixed for preset runs)."""
    return SinglePulseParams(n_points=300, **kwargs)


HELION_SCENARIO_PRESETS: Final[dict[str, ScenarioPreset]] = {
    "nominal": ScenarioPreset(
        key="nominal",
        name="Polaris Reference",
        description=(
            "Polaris-class burn anchor: B_w,peak=8 T, v_merge≈6.4×10⁵ m/s, fill=0.7, "
            "τ_E-scale burn hold — reference operating point (~13 keV burn-peak T_i, §8)."
        ),
        params=_params(
            fill_density=cfg.HELION_FILL_DENSITY_NOMINAL,
            magnet_strength=cfg.HELION_B_W_PEAK_NOMINAL,
            pulse_speed=cfg.HELION_V_MERGE_NOMINAL,
            pulse_offset=cfg.HELION_F_MERGE_NOMINAL,
            compression_hold=cfg.HELION_T_HOLD_NOMINAL,
        ),
    ),
    "underdriven": ScenarioPreset(
        key="underdriven",
        name="Underdriven",
        description=(
            "Low compression (B_w,peak=4 T) and slow merge (v_merge=4×10⁵ m/s) — "
            "below nominal burn-peak T_i; insufficient heating for significant fusion yield."
        ),
        params=_params(
            fill_density=1.0,
            magnet_strength=4.0,
            pulse_speed=4.0e5,
            pulse_offset=0.8,
            compression_hold=1.0e-5,
        ),
    ),
    "magnet_quench": ScenarioPreset(
        key="magnet_quench",
        name="Magnet quench",
        description=(
            "Nominal compression then B_w collapse at 65% of the compression ramp — "
            "early loss of confinement; fusion energy suppressed vs nominal."
        ),
        params=_params(
            fill_density=cfg.HELION_FILL_DENSITY_NOMINAL,
            magnet_strength=cfg.HELION_B_W_PEAK_NOMINAL,
            pulse_speed=cfg.HELION_V_MERGE_NOMINAL,
            pulse_offset=cfg.HELION_F_MERGE_NOMINAL,
            compression_hold=cfg.HELION_T_HOLD_NOMINAL,
        ),
        driver_shape=DriverShape.MAGNET_QUENCH,
    ),
    "conservative": ScenarioPreset(
        key="conservative",
        name="Conservative compression",
        description=(
            "Moderate compression (B_w,peak=6 T) and slower merge (v_merge=5.5×10⁵ m/s) — "
            "below nominal burn-peak T_i; reduced fusion yield."
        ),
        params=_params(
            fill_density=1.0,
            magnet_strength=6.0,
            pulse_speed=5.5e5,
            pulse_offset=1.0,
            compression_hold=2.0e-5,
        ),
    ),
    "aggressive": ScenarioPreset(
        key="aggressive",
        name="Aggressive compression",
        description=(
            "High compression (B_w,peak=12 T) and fast merge (v_merge=7×10⁵ m/s) — "
            "above nominal burn-peak T_i and fusion yield. "
            "⚠ Exceeds §8 Polaris-class burn envelope (~11–15 keV T_i); stress-test only."
        ),
        params=_params(
            fill_density=1.0,
            magnet_strength=12.0,
            pulse_speed=7.0e5,
            pulse_offset=1.0,
            compression_hold=6.0e-5,
        ),
    ),
}

PRESET_KEYS: Final[tuple[str, ...]] = tuple(HELION_SCENARIO_PRESETS.keys())


def get_preset(key: str) -> ScenarioPreset:
    """Return a named scenario preset."""
    try:
        return HELION_SCENARIO_PRESETS[key]
    except KeyError as exc:
        known = ", ".join(PRESET_KEYS)
        raise KeyError(f"Unknown Helion preset {key!r}; known: {known}") from exc


def list_presets() -> tuple[ScenarioPreset, ...]:
    """All scenario presets in display order."""
    return tuple(HELION_SCENARIO_PRESETS[k] for k in PRESET_KEYS)


@dataclass(frozen=True)
class ExplorationPreset:
    """Exploration/Hypothetical-mode preset carrying lever/constant overrides on top
    of the five §2b core sliders. Distinct from ScenarioPreset (Polaris-locked preset
    carousel, HelionTwoModeSpec.md #8 audit: "presets run at Polaris reference
    constants regardless of active fidelity mode") — this registry is NOT wired into
    that UI carousel; Experimental-only, reporting what existing sourced ceilings
    produce when stacked, not a new physics assumption.
    """

    key: str
    name: str
    description: str
    params: SinglePulseParams
    lever_overrides: dict[str, float]
    constant_overrides: dict[str, float]


HELION_EXPLORATION_PRESETS: Final[dict[str, ExplorationPreset]] = {
    "ceiling_stack": ExplorationPreset(
        key="ceiling_stack",
        name="Exploration ceiling stack",
        description=(
            "All individually-sourced Exploration ceilings at once: eta_recover=0.95 "
            "(L1, S1/S3), ti_te_ratio=10.0 (L3, S6), v_merge=1.13e6 m/s (Hypothetical "
            "ceiling, HELION_EXP_V_MERGE_HI). magnet_strength/fill_density/pulse_offset/"
            "compression_hold/C_tau/r_w stay at Polaris/Trenta defaults — untouched. "
            "Q_eng ~0.038 in both single-pulse and Mode B — far below the ~0.75 "
            "envelope-wide ceiling, because magnet_strength (the one lever with real "
            "Q_eng leverage) is deliberately excluded from this stack."
        ),
        params=SinglePulseParams(
            fill_density=cfg.HELION_FILL_DENSITY_NOMINAL,
            magnet_strength=cfg.HELION_B_W_PEAK_NOMINAL,
            pulse_speed=cfg.HELION_EXP_V_MERGE_HI,
            pulse_offset=cfg.HELION_F_MERGE_NOMINAL,
            compression_hold=cfg.HELION_T_HOLD_NOMINAL,
            n_points=300,
        ),
        lever_overrides={
            "eta_recover": cfg.ETA_RECOVER_CEILING,
            "ti_te_ratio": cfg.TI_TE_RATIO_CEILING,
        },
        constant_overrides={
            "E_cap": cfg.HELION_E_CAP,
            "r_w": cfg.HELION_R_W,
            "T_preheat": cfg.HELION_T_PREHEAT,
        },
    ),
}
