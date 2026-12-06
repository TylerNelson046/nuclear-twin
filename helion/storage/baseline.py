# helion/storage/baseline.py — Pre-computes and caches the 1-year Helion baseline run.
# Mirrors cache/baseline.py used by the PWR (60-year baseline → session_state['pwr_baseline']).
# Result stored in st.session_state['helion_baseline'] for YEARLY/MONTHLY/DAILY zoom levels.
# Short-scale (MESO/MICRO) zoom uses interpolate_baseline() to freeze long-scale inputs.
# Spec refs: Eqs II.2.1–II.2.7 (quantities interpolated from the 1-year run).

from __future__ import annotations

from typing import Any

import numpy as np


def compute_baseline(
    sim_years: float = 1.0,
    *,
    eta_direct: float = 0.0,
    r_pulse_hz: float | None = None,
    pts_per_day: float = 2.0,
) -> dict[str, Any]:
    """
    Run the full 1-year Helion core lifetime baseline.

    Args:
        sim_years:   horizon [years]; None → helion/config default
        eta_direct:  user-supplied direct conversion efficiency [dimensionless] (A11)
        r_pulse_hz:  pulse repetition rate [Hz]; None → helion/config default
        pts_per_day: output resolution [points/day]

    Returns:
        dict from helion/core/lifetime_solver.run_lifetime with sim_years metadata
    """
    raise NotImplementedError


def ensure_baseline(
    session_state: Any,
    key: str = "helion_baseline",
    *,
    eta_direct: float = 0.0,
    force_recompute: bool = False,
) -> dict[str, Any]:
    """
    Return cached 1-year Helion baseline from session_state, computing once if absent.

    If eta_direct changes the baseline is recomputed automatically.

    Args:
        session_state:  Streamlit st.session_state
        key:            storage key in session_state
        eta_direct:     η_direct used when computing baseline (A11)
        force_recompute: discard cache and re-run

    Returns:
        baseline dict from compute_baseline
    """
    raise NotImplementedError


def interpolate_baseline(baseline: dict[str, Any], t_years: float) -> dict[str, float]:
    """
    Interpolate Helion baseline quantities at a given core age.

    Used by the MICRO/MESO short-scale zoom to freeze long-scale inputs (N_D, N_He3,
    Z_eff, τ_E, dpa) at the requested plant age. Mirrors cache/baseline.py::interpolate_baseline.

    Args:
        baseline: dict from compute_baseline
        t_years:  core age to query [years]; clamped to [t_years[0], t_years[-1]]

    Returns:
        snapshot dict with keys: t_years, t_days, N_D, N_He3, N_T, dpa,
                                 Z_eff, tau_E, P_fus_MW, P_elec_MW,
                                 Mdot_He3_g_s, N_fus_per_pulse
    """
    raise NotImplementedError


def baseline_window(
    baseline: dict[str, Any],
    t_center_years: float,
    half_width_years: float,
) -> dict[str, Any]:
    """
    Extract a time-windowed slice of the Helion baseline centred on t_center_years.

    Mirrors cache/baseline.py::pwr_baseline_window for the lifetime zoom chart.

    Args:
        baseline:           full baseline dict from compute_baseline
        t_center_years:     window centre [years]
        half_width_years:   half-width [years]

    Returns:
        dict of numpy arrays for the requested time window
    """
    raise NotImplementedError
