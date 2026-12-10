"""Validated §2b driver inputs for Helion Modes A, B, and C."""

from __future__ import annotations

import numpy as np
from pydantic import BaseModel, Field, field_validator

import config as cfg


class SinglePulseParams(BaseModel):
    """Validated §2b driver inputs for the five core Mode A sliders.

    Hard bounds are the **widest legitimate (Experimental) range** so every code
    path can construct any in-mode value. The tighter Polaris envelope is NOT a
    Pydantic bound — it is enforced per-profile by
    ``ui.helion_modes.validate_against_profile`` (strict for Polaris), so a Polaris
    run fed an out-of-envelope value is rejected, not silently accepted.
    """

    fill_density: float = Field(
        default=cfg.HELION_FILL_DENSITY_NOMINAL,
        ge=cfg.HELION_EXP_FILL_LO,
        le=cfg.HELION_EXP_FILL_HI,
        description="n₀ scale factor on formation inventories [—]",
    )
    magnet_strength: float = Field(
        default=cfg.HELION_B_W_PEAK_NOMINAL,
        ge=cfg.HELION_EXP_B_W_PEAK_LO,
        le=cfg.HELION_EXP_B_W_PEAK_HI,
        description="Peak compression field B_w,peak [T]",
    )
    pulse_speed: float = Field(
        default=cfg.HELION_V_MERGE_NOMINAL,
        # Hard construction bound, deliberately wider than the Hypothetical-mode UI
        # ceiling (HELION_EXP_V_MERGE_HI) — this Field must still admit legitimate
        # historical/regression values (e.g. helion_characterization.py's preserved
        # pre-retune v_merge=1.2e6 operating point) that predate that UI ceiling.
        ge=cfg.HELION_V_MERGE_MIN,
        le=cfg.HELION_V_MERGE_MAX,
        description="Supersonic merge velocity v_merge [m/s]",
    )
    pulse_offset: float = Field(
        default=cfg.HELION_F_MERGE_NOMINAL,
        ge=cfg.HELION_EXP_F_MERGE_LO,
        le=cfg.HELION_EXP_F_MERGE_HI,
        description="Merge-symmetry efficiency f_merge [—] (§7 caveat)",
    )
    compression_hold: float = Field(
        default=cfg.HELION_T_HOLD_NOMINAL,
        ge=cfg.HELION_EXP_T_HOLD_LO,
        le=cfg.HELION_EXP_T_HOLD_HI,
        description="Burn-window hold t_hold [s]",
    )
    n_points: int = Field(default=500, ge=10, le=50_000)

    @field_validator("fill_density", "magnet_strength", "pulse_speed", "pulse_offset", "compression_hold")
    @classmethod
    def _finite_positive(cls, v: float) -> float:
        if not np.isfinite(v):
            raise ValueError("must be finite")
        return float(v)


class MultiPulseParams(BaseModel):
    """Mode B — N-pulse driver inputs (§2b)."""

    pulse: SinglePulseParams = Field(default_factory=SinglePulseParams)
    n_pulses: int = Field(
        default=cfg.HELION_N_PULSES_NOMINAL,
        ge=cfg.HELION_N_PULSES_MIN,
        le=cfg.HELION_N_PULSES_MAX,
        description="N_pulses = capacitor cycle count [—]",
    )
    f_rep: float = Field(
        default=cfg.HELION_F_REP_NOMINAL,
        ge=cfg.HELION_F_REP_MIN,
        le=cfg.HELION_F_REP_MAX,
        description="Pulse repetition rate f_rep [Hz]",
    )


class LifetimeParams(BaseModel):
    """Mode C — 1-year lifetime driver inputs (§2b)."""

    pulse: SinglePulseParams = Field(default_factory=SinglePulseParams)
    t_years: float = Field(
        default=cfg.HELION_LIFETIME_YEARS_DEFAULT,
        gt=0.0,
        le=cfg.HELION_LIFETIME_YEARS,
        description="Lifetime-view run length [yr]",
    )
    f_rep: float = Field(
        default=cfg.HELION_F_REP_NOMINAL,
        ge=cfg.HELION_F_REP_MIN,
        le=cfg.HELION_F_REP_MAX,
        description="Pulse repetition rate f_rep [Hz]",
    )
    n_points: int = Field(default=365, ge=10, le=50_000)

    @field_validator("f_rep")
    @classmethod
    def _finite_f_rep(cls, v: float) -> float:
        if not np.isfinite(v):
            raise ValueError("f_rep must be finite")
        return float(v)
