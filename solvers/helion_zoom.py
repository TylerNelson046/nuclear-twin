"""Helion timescale zoom orchestration — Mode C (FaithfulHelionSpec.md Step 9).

Selects the correct equation set per zoom level and never mixes transient
pulse kinetics with long-scale breeding ODEs in a single solve_ivp call.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

import config as cfg
from physics.helion.params import SinglePulseParams
from physics.helion.lifetime import (
    HelionTimescale,
    LifetimeSnapshot,
    PerPulseRates,
    snapshot_from_state,
    timescale_uses_pulse_ode,
    timescale_uses_quasi_static,
)
from physics.helion.multi_pulse import per_pulse_bulk_depletion
from physics.helion.single_pulse import PulseSchedule, initial_state, run_single_pulse
from solvers.zoom import Timescale, ZoomAnchor


def _build_schedule(params: SinglePulseParams) -> PulseSchedule:
    """Map validated sliders to B_w(t) driver (orchestrator-free for import hygiene)."""
    return PulseSchedule(
        B_w_0=cfg.HELION_B_W_0,
        B_w_peak=params.magnet_strength,
        B_w_final=cfg.HELION_B_W_0,
        t_compress=cfg.HELION_T_COMPRESS,
        t_hold=params.compression_hold,
        t_expand=cfg.HELION_T_EXPAND,
    )


def _build_y0(params: SinglePulseParams) -> NDArray[np.float64]:
    """§2a initial state from validated driver inputs."""
    return initial_state(
        B_w_0=cfg.HELION_B_W_0,
        r_s_0=cfg.HELION_R_S_0,
        elongation=cfg.HELION_ELONGATION,
        v_merge=params.pulse_speed,
        f_merge=params.pulse_offset,
        fill_density=params.fill_density,
    )


def helion_timescale_from_zoom(zoom_level: str) -> HelionTimescale:
    """Map UI zoom-level label to HelionTimescale enum."""
    mapping = {
        "Year": HelionTimescale.YEARLY,
        "Month": HelionTimescale.MONTHLY,
        "Day": HelionTimescale.DAILY,
        "Hour": HelionTimescale.MESO,
        "Minute": HelionTimescale.MESO,
        "Second": HelionTimescale.MICRO,
    }
    return mapping[zoom_level]


def helion_timescale_from_anchor(anchor: ZoomAnchor) -> HelionTimescale:
    """Convert PWR Timescale anchor to HelionTimescale."""
    mapping = {
        Timescale.YEARLY: HelionTimescale.YEARLY,
        Timescale.MONTHLY: HelionTimescale.MONTHLY,
        Timescale.DAILY: HelionTimescale.DAILY,
        Timescale.MESO: HelionTimescale.MESO,
        Timescale.MICRO: HelionTimescale.MICRO,
    }
    return mapping[anchor.timescale]


@dataclass(frozen=True)
class HelionZoomContext:
    """Snapshot + equation-set selection for one zoom anchor."""

    anchor: ZoomAnchor
    timescale: HelionTimescale
    snapshot: LifetimeSnapshot
    uses_pulse_ode: bool
    uses_quasi_static: bool


def derive_per_pulse_rates(
    params: SinglePulseParams,
    f_rep: float,
    *,
    n_points: int = 200,
) -> PerPulseRates:
    """Run one representative pulse and reduce to quasi-static bulk rates."""
    schedule = _build_schedule(params)
    y0 = _build_y0(params)
    sol = run_single_pulse(y0, schedule, n_points=n_points)
    raw = per_pulse_bulk_depletion(
        y0, sol.y[:, -1], f_rep,
        sol_t=sol.t, sol_y=sol.y, schedule=schedule,
    )
    return PerPulseRates(
        r_dN_D=raw["r_dN_D"],
        r_dN_He3=raw["r_dN_He3"],
        r_N_He3_bred=raw["r_N_He3_bred"],
        r_N_T_prod=raw["r_N_T_prod"],
        r_N_T_dt_burn=raw.get("r_N_T_dt_burn", 0.0),
        r_N_n=raw["r_N_n"],
        r_E_fus=raw["r_E_fus"],
    )


def derive_burn_template(
    params: SinglePulseParams,
    f_rep: float,
    *,
    n_points: int = 200,
):
    """Run one representative pulse and extract burn-peak ``BurnTemplate``."""
    from physics.helion.fuel_cycle import BurnTemplate, derive_burn_template_from_pulse

    schedule = _build_schedule(params)
    y0 = _build_y0(params)
    sol = run_single_pulse(y0, schedule, n_points=n_points)
    return derive_burn_template_from_pulse(sol.t, sol.y, schedule, f_rep)


def interpolate_lifetime_snapshot(
    t_s: NDArray[np.float64],
    N_D: NDArray[np.float64],
    N_He3: NDArray[np.float64],
    N_T: NDArray[np.float64],
    N_cap: NDArray[np.float64],
    N_n_cum: NDArray[np.float64],
    N_T_prod_cum: NDArray[np.float64],
    N_He3_bred_cum: NDArray[np.float64],
    t_anchor_s: float,
    f_rep: float,
    timescale: HelionTimescale,
) -> LifetimeSnapshot:
    """Linear interpolation of long-scale state at ``t_anchor_s``."""
    y = np.array([
        float(np.interp(t_anchor_s, t_s, N_D)),
        float(np.interp(t_anchor_s, t_s, N_He3)),
        float(np.interp(t_anchor_s, t_s, N_T)),
        float(np.interp(t_anchor_s, t_s, N_cap)),
        float(np.interp(t_anchor_s, t_s, N_n_cum)),
        float(np.interp(t_anchor_s, t_s, N_T_prod_cum)),
        float(np.interp(t_anchor_s, t_s, N_He3_bred_cum)),
    ])
    return snapshot_from_state(y, t_anchor_s, f_rep, timescale)


def run_short_scale_at_snapshot(
    params: SinglePulseParams,
    snapshot: LifetimeSnapshot,
    *,
    n_points: int = 300,
) -> tuple[Any, NDArray[np.float64], NDArray[np.float64]]:
    """MICRO/MESO: full §2a pulse ODE with long-scale fuel state frozen at snapshot.

    The bulk fuel inventories in ``snapshot`` are diagnostic context only —
    each pulse loads fresh plasma from ``params`` (Mode A initial state).
    Transient kinetics never advance the 1-year breeding ODE here.

    Args:
        params:   validated §2b driver inputs
        snapshot: fuel/cycle state at anchor (metadata for UI handoff)
        n_points: integration output samples
    Returns:
        (sol, t, y) — scipy OdeResult-compatible time series
    """
    if not timescale_uses_pulse_ode(snapshot.timescale):
        raise ValueError(
            f"short-scale pulse ODE forbidden at {snapshot.timescale.value}; "
            "use quasi-static lifetime integrator instead"
        )
    schedule = _build_schedule(params)
    y0 = _build_y0(params)
    sol = run_single_pulse(y0, schedule, n_points=n_points)
    return sol, np.asarray(sol.t, dtype=np.float64), np.asarray(sol.y, dtype=np.float64)


def make_zoom_context(
    anchor: ZoomAnchor,
    lifetime_result: Any,
    f_rep: float,
) -> HelionZoomContext:
    """Build zoom context with interpolated snapshot at anchor time."""
    ts = helion_timescale_from_anchor(anchor)
    snap = interpolate_lifetime_snapshot(
        lifetime_result.t_s,
        lifetime_result.N_D,
        lifetime_result.N_He3,
        lifetime_result.N_T,
        lifetime_result.N_cap_cycles,
        lifetime_result.N_n_cum,
        lifetime_result.N_T_prod_cum,
        lifetime_result.N_He3_bred_cum,
        anchor.t_anchor_s,
        f_rep,
        ts,
    )
    return HelionZoomContext(
        anchor=anchor,
        timescale=ts,
        snapshot=snap,
        uses_pulse_ode=timescale_uses_pulse_ode(ts),
        uses_quasi_static=timescale_uses_quasi_static(ts),
    )
