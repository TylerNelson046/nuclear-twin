# cache/baseline.py — Pre-computes and stores the 60-year PWR baseline simulation.
# Runs long_scale solver over the full plant lifetime (no user events, rated conditions).
# Result stored in st.session_state['baseline_pwr'] for YEARLY/MONTHLY/DAILY zoom levels.
# Short-scale (MESO/MICRO) runs use interpolate_baseline() for frozen long-scale inputs.

from __future__ import annotations

from typing import Any

import numpy as np

from config import (
    CYCLE_TOTAL_DAYS,
    PWR_LIFETIME_YEARS,
    SECONDS_PER_YEAR,
)


def compute_pwr_baseline(
    sim_years: float = PWR_LIFETIME_YEARS,
    enable_materials: bool = True,
    pts_per_day: float = 1.0,
) -> dict[str, Any]:
    """
    Run the full PWR long-scale baseline (Phase 5).

    Args:
        sim_years:        simulation horizon [years]
        enable_materials: include YEARLY material aging ODEs (Eqs I.4.x)
        pts_per_day:      output time resolution [points/day]

    Returns:
        dict from run_pwr_long plus metadata keys:
            'sim_years', 'n_cycles', 't_years'
    """
    from config import CYCLE_DAYS, OUTAGE_DAYS
    from solvers.long_scale import run_pwr_long

    cycle_total_days = float(CYCLE_DAYS + OUTAGE_DAYS)
    n_cycles = max(1, int(np.ceil(sim_years * 365.25 / cycle_total_days)))

    result = run_pwr_long(
        n_cycles=n_cycles,
        enable_materials=enable_materials,
        pts_per_day=pts_per_day,
    )
    result["sim_years"] = sim_years
    result["n_cycles"] = n_cycles
    result["t_years"] = result["t_days"] / 365.25
    return result


def compute_pwr_baseline_at_power(
    power_fraction: float,
    sim_years: float = PWR_LIFETIME_YEARS,
    enable_materials: bool = True,
    pts_per_day: float = 1.0,
) -> dict[str, Any]:
    """
    Full 60-year PWR baseline for a *sustained* commanded power fraction.

    Same structure as compute_pwr_baseline(), but every operating cycle runs at
    ``power_fraction`` of rated power for the whole plant life.  The refueling
    calendar is held fixed (fixed 18-month cycles + 30-day outages), so at
    reduced power the accumulated burnup, RPV fluence, electrical energy, and
    capacity factor all scale down proportionally while cycle/outage boundaries
    stay put (Eqs I.2.1a, I.4.1a; SPEC §I.3 fixed schedule).

    P_elec_MW here still uses the solver's internal physics efficiency; the UI
    re-derives P_elec from P_th_MW and the unified BOL-anchored efficiency so the
    lifetime-energy KPI matches the MWe KPI (see ui/lifetime._apply_operating_efficiency).

    Args:
        power_fraction:   sustained commanded thermal power fraction [0, 1]
        sim_years:        simulation horizon [years]
        enable_materials: include YEARLY material aging ODEs (Eqs I.4.x)
        pts_per_day:      output time resolution [points/day]

    Returns:
        dict from run_pwr_long plus 'sim_years', 'n_cycles', 't_years'
    """
    from config import CYCLE_DAYS, OUTAGE_DAYS
    from solvers.long_scale import run_pwr_long

    cycle_total_days = float(CYCLE_DAYS + OUTAGE_DAYS)
    n_cycles = max(1, int(np.ceil(sim_years * 365.25 / cycle_total_days)))

    result = run_pwr_long(
        n_cycles=n_cycles,
        power_fraction=float(max(0.0, min(1.0, power_fraction))),
        enable_materials=enable_materials,
        pts_per_day=pts_per_day,
    )
    result["sim_years"] = sim_years
    result["n_cycles"] = n_cycles
    result["t_years"] = result["t_days"] / 365.25
    return result


def ensure_baseline_pwr(
    session_state: Any,
    key: str = "baseline_pwr",
    sim_years: float = PWR_LIFETIME_YEARS,
    force_recompute: bool = False,
) -> dict[str, Any]:
    """
    Return the cached 60-year baseline, computing it once if missing.

    Args:
        session_state:  Streamlit session_state mapping
        key:            storage key in session_state
        sim_years:      horizon when computing a new baseline [years]
        force_recompute: discard cache and re-run

    Returns:
        baseline dict (same structure as compute_pwr_baseline)
    """
    # Schema bump forces recompute when long-scale bookkeeping changes (e.g. post-
    # refuel boron tagged to the incoming cycle — v2).
    _SCHEMA = 2
    cached = session_state.get(key)
    stale = cached is not None and int(cached.get("_schema", 0)) != _SCHEMA
    if force_recompute or key not in session_state or stale:
        result = compute_pwr_baseline(sim_years=sim_years)
        result["_schema"] = _SCHEMA
        session_state[key] = result
    return session_state[key]


def interpolate_baseline(baseline: dict[str, Any], t_years: float) -> dict[str, float]:
    """
    Linearly interpolate baseline long-scale quantities at plant age t_years.

    Args:
        baseline: dict from compute_pwr_baseline / ensure_baseline_pwr
        t_years:  plant age [years]

    Returns:
        Snapshot with B, BU, delta_BU, power_frac, eta_SG, cycle, P_elec_MW, P_th_MW,
        delta_DBTT, fluence, t_years, t_days.
    """
    t_y = np.asarray(baseline["t_years"], dtype=float)
    t_query = float(np.clip(t_years, t_y[0], t_y[-1]))

    def _interp(name: str) -> float:
        return float(np.interp(t_query, t_y, baseline[name]))

    cycle = int(_interp("cycle"))
    return {
        "t_years": t_query,
        "t_days": t_query * 365.25,
        "B": _interp("B"),
        "BU": _interp("BU"),
        "delta_BU": _interp("delta_BU"),
        "power_frac": _interp("power_frac"),
        "eta_SG": _interp("eta_SG"),
        "P_elec_MW": _interp("P_elec_MW"),
        "P_th_MW": _interp("P_th_MW"),
        "cycle": cycle,
        "delta_DBTT": _interp("delta_DBTT"),
        "fluence": _interp("fluence"),
    }


def baseline_window(
    baseline: dict[str, Any],
    t_center_years: float,
    half_width_years: float,
) -> dict[str, np.ndarray]:
    """
    Extract a time slice of the baseline centred on t_center_years.

    Args:
        baseline:           full baseline dict
        t_center_years:     window centre [years]
        half_width_years:   half-width of the window [years]

    Returns:
        dict of numpy arrays for the same keys as baseline (subset of time series)
    """
    t_y = np.asarray(baseline["t_years"], dtype=float)
    mask = (t_y >= t_center_years - half_width_years) & (
        t_y <= t_center_years + half_width_years
    )
    if not np.any(mask):
        idx = int(np.argmin(np.abs(t_y - t_center_years)))
        mask = np.zeros_like(t_y, dtype=bool)
        mask[max(0, idx - 1) : min(len(t_y), idx + 2)] = True

    out: dict[str, np.ndarray] = {}
    for key, val in baseline.items():
        if key in ("sim_years", "n_cycles", "CF"):
            continue
        if isinstance(val, np.ndarray) and len(val) == len(t_y):
            out[key] = val[mask]
        elif isinstance(val, list) and len(val) == len(t_y):
            out[key] = np.asarray(val)[mask]
    out["CF"] = baseline.get("CF")
    out["sim_years"] = baseline.get("sim_years")
    out["n_cycles"] = baseline.get("n_cycles")
    return out


def expected_cycle_at_years(t_years: float) -> int:
    """
    Expected 1-based fuel-cycle index at plant age t_years (for Phase 5 validation).

    Args:
        t_years: plant age [years]

    Returns:
        cycle number (1-based), minimum 1
    """
    t_days = t_years * 365.25
    return max(1, int(t_days // CYCLE_TOTAL_DAYS) + 1)
