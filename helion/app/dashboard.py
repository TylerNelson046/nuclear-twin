# helion/app/dashboard.py — Shared Helion dashboard chrome (header, KPI strip, limits).
# Mirrors ui/pwr_dashboard.py (PWR dashboard header and KPI cards) at the Helion level.
# Called by pulse_tab and lifetime_tab to render the top-of-page status strip.

from __future__ import annotations

from typing import Any


def render_dashboard_header(*, baseline_ready: bool) -> None:
    """
    Top header row: reactor type label, core age, simulation ID, system status.

    Args:
        baseline_ready: True once helion/storage/baseline.ensure_baseline() has completed
    """
    raise NotImplementedError


def render_kpis(
    snapshot: dict[str, float],
    *,
    T_plasma_keV: float | None = None,
    P_elec_MW: float | None = None,
    Q_eng: float | None = None,
) -> None:
    """
    Helion KPI strip — must align with helion/app/kpi_registry.py for active mode.

    Args:
        snapshot:     interpolated baseline state at current anchor
        T_plasma_keV: peak plasma temperature from short-scale run [keV]
        P_elec_MW:    net electrical power [MW]
        Q_eng:        wall-plug or scientific Q [dimensionless] per active KPI set
    """
    raise NotImplementedError
