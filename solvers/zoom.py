# solvers/zoom.py — Timescale zoom orchestration (Phase 5).
# Selects the correct equation set per zoom level and never mixes timescale ODEs
# in a single solve_ivp call (SPEC coupling rules).

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

import numpy as np

from config import MDOT_RATED, P_RATED_TH, pcm
from solvers.short_scale import (
    build_steady_state,
    make_rod_step,
    reactivity_components,
    run_pwr_short,
)


class Timescale(str, Enum):
    """Active physics resolution for the current zoom level."""

    YEARLY = "YEARLY"
    MONTHLY = "MONTHLY"
    DAILY = "DAILY"
    MESO = "MESO"
    MICRO = "MICRO"


@dataclass(frozen=True)
class ZoomAnchor:
    """
    Absolute plant-time anchor for a zoomed view.

    Attributes:
        timescale:     active equation set
        t_anchor_s:    time from plant startup [s]
        t_anchor_years: plant age [years]
        year, month, day, hour, minute, second: calendar components at anchor
    """

    timescale: Timescale
    t_anchor_s: float
    t_anchor_years: float
    year: int
    month: int
    day: int
    hour: int
    minute: int
    second: int


def timescale_from_zoom_level(zoom_level: str) -> Timescale:
    """
    Map UI zoom-level label to Timescale enum.

    Args:
        zoom_level: one of 'Year', 'Month', 'Day', 'Hour', 'Minute', 'Second'

    Returns:
        Timescale for equation-set selection
    """
    mapping = {
        "Year": Timescale.YEARLY,
        "Month": Timescale.MONTHLY,
        "Day": Timescale.DAILY,
        "Hour": Timescale.MESO,
        "Minute": Timescale.MESO,
        "Second": Timescale.MICRO,
    }
    return mapping[zoom_level]


def calendar_to_seconds(
    year: int,
    month: int = 1,
    day: int = 1,
    hour: int = 0,
    minute: int = 0,
    second: int = 0,
) -> float:
    """
    Convert plant calendar components to seconds from startup.

    Uses a simplified 30-day month / 365-day year calendar consistent with
    the timeline sliders (not leap-year aware).

    Args:
        year, month, day, hour, minute, second: plant calendar at anchor

    Returns:
        t_anchor_s: elapsed time from plant startup [s]
    """
    days = year * 365 + (month - 1) * 30 + (day - 1)
    return float(days * 86400 + hour * 3600 + minute * 60 + second)


def make_anchor(
    zoom_level: str,
    year: int,
    month: int = 1,
    day: int = 1,
    hour: int = 0,
    minute: int = 0,
    second: int = 0,
) -> ZoomAnchor:
    """
    Build a ZoomAnchor from UI selections.

    Args:
        zoom_level: finest zoom selected in the timeline widget
        year..second: calendar position (unused components default per level)

    Returns:
        ZoomAnchor with timescale and absolute time
    """
    ts = timescale_from_zoom_level(zoom_level)
    t_s = calendar_to_seconds(year, month, day, hour, minute, second)
    return ZoomAnchor(
        timescale=ts,
        t_anchor_s=t_s,
        t_anchor_years=t_s / (365.25 * 86400.0),
        year=year,
        month=month,
        day=day,
        hour=hour,
        minute=minute,
        second=second,
    )


def window_half_width_years(timescale: Timescale) -> float:
    """
    Plot half-width around the anchor for long-scale baseline views [years].

    MESO/MICRO use narrow windows (short-scale physics uses separate plots).
    """
    return {
        Timescale.YEARLY: 5.0,
        Timescale.MONTHLY: 0.5,
        Timescale.DAILY: 30.0 / 365.25,
        Timescale.MESO: 2.0 / 365.25,    # ~2-day window
        Timescale.MICRO: 1.0 / 365.25,   # ~1-day window
    }[timescale]


def run_short_scale_at_anchor(
    snapshot: dict[str, float],
    *,
    duration_s: float = 300.0,
    step_time_s: float = 10.0,
    step_pcm: float = 20.0,
    n_eval: int = 600,
) -> tuple[Any, dict[str, np.ndarray], dict[str, str]]:
    """
    Run MICRO/MESO short-scale physics with long-scale inputs frozen at snapshot.

    Uses full 6-group kinetics + Xe/Sm Bateman (never quasi-static here).

    Args:
        snapshot:     interpolate_baseline() output at the anchor time
        duration_s:   integration length [s]
        step_time_s:  control-rod step time within the window [s]
        step_pcm:     rod step magnitude [pcm]
        n_eval:       number of output points

    Returns:
        sol:       scipy OdeResult from run_pwr_short
        comps:     reactivity component dict [dk/k arrays]
        summary:   settled-power metrics for the UI
    """
    pf = max(snapshot["power_frac"], 0.01)
    B_ppm = snapshot["B"]
    y0, bias = build_steady_state(pf, B_ppm=B_ppm, mdot_kg_s=MDOT_RATED)

    rod = make_rod_step(step_time_s, step_pcm * 1e-5)
    t_eval = np.linspace(0.0, duration_s, n_eval)
    sol = run_pwr_short(
        (0.0, duration_s),
        y0,
        rho_ext_func=rod,
        rho_bias=bias,
        mdot_kg_s=MDOT_RATED,
        B_ppm=B_ppm,
        t_eval=t_eval,
    )
    comps = reactivity_components(sol, rho_ext_func=rod, rho_bias=bias, B_ppm=B_ppm)

    n0 = y0[0]
    settled = float(sol.y[0, -1] / n0)
    summary = {
        "settled_pct": f"{settled * 100:.1f} % init",
        "delta_pct": f"{(settled - 1.0) * 100:+.1f} %",
        "power_frac_init": f"{pf * 100:.1f}",
        "B_ppm": f"{B_ppm:.0f}",
    }
    return sol, comps, summary


def short_scale_figures(
    sol: Any,
    comps: dict[str, np.ndarray],
    *,
    t_offset_s: float = 0.0,
) -> dict[str, Any]:
    """
    Build Plotly figures for a short-scale zoom result.

    Args:
        sol:         OdeResult from run_short_scale_at_anchor
        comps:       reactivity breakdown dict
        t_offset_s:  add to time axis so MICRO plots show absolute plant time [s]

    Returns:
        dict of plotly.graph_objects.Figure keyed by plot name
    """
    import plotly.graph_objects as go

    from config import IDX_N, IDX_TCOOL, IDX_TFUEL

    t = sol.t + t_offset_s
    power_mw = sol.y[IDX_N] * P_RATED_TH / 1e6

    fig_power = go.Figure()
    fig_power.add_trace(
        go.Scatter(x=t, y=power_mw, name="Thermal power", line=dict(color="#d62728"))
    )
    fig_power.update_layout(
        title="Reactor Thermal Power",
        xaxis_title="Time (seconds)",
        yaxis_title="Thermal Power (MW)",
        height=300,
        margin=dict(t=40, b=40),
    )

    fig_rho = go.Figure()
    _display_names = {
        "total": "Total",
        "external": "Control Rods",
        "doppler": "Doppler (Fuel Temp)",
        "moderator": "Moderator Temp",
        "xenon": "Xenon-135",
        "samarium": "Samarium-149",
    }
    for key, color in [
        ("total", "#000000"),
        ("external", "#1f77b4"),
        ("doppler", "#ff7f0e"),
        ("moderator", "#2ca02c"),
        ("xenon", "#9467bd"),
        ("samarium", "#8c564b"),
    ]:
        fig_rho.add_trace(
            go.Scatter(x=t, y=pcm(comps[key]), name=_display_names[key], line=dict(color=color))
        )
    fig_rho.update_layout(
        title="Reactivity Breakdown",
        xaxis_title="Time (seconds)",
        yaxis_title="Reactivity (pcm)",
        height=320,
        margin=dict(t=40, b=40),
    )

    fig_temp = go.Figure()
    fig_temp.add_trace(
        go.Scatter(x=t, y=sol.y[IDX_TFUEL], name="Fuel", line=dict(color="#d62728"))
    )
    fig_temp.add_trace(
        go.Scatter(x=t, y=sol.y[IDX_TCOOL], name="Coolant", line=dict(color="#1f77b4"))
    )
    fig_temp.update_layout(
        title="Fuel & Coolant Temperature",
        xaxis_title="Time (seconds)",
        yaxis_title="Temperature (°C)",
        height=300,
        margin=dict(t=40, b=40),
    )

    fig_poison = go.Figure()
    fig_poison.add_trace(
        go.Scatter(x=t, y=pcm(comps["xenon"]), name="Xe-135", line=dict(color="#9467bd"))
    )
    fig_poison.add_trace(
        go.Scatter(x=t, y=pcm(comps["samarium"]), name="Sm-149", line=dict(color="#8c564b"))
    )
    fig_poison.update_layout(
        title="Xenon & Samarium Poisoning",
        xaxis_title="Time (seconds)",
        yaxis_title="Reactivity Worth (pcm)",
        height=300,
        margin=dict(t=40, b=40),
    )

    return {
        "power": fig_power,
        "reactivity": fig_rho,
        "temperature": fig_temp,
        "poison": fig_poison,
    }
