"""System-level net power vs f_rep — fixed overhead amortized across cadence.

Pure orchestration (no physics math, no Streamlit). Runs the per-pulse engine once,
extracts [H-15] Q_eng and E_recovered, then sweeps repetition rate f_rep:

    P_gross(f_rep) = E_recovered · f_rep          [W]
    P_net(f_rep)   = P_gross(f_rep) − P_overhead  [W]

where P_overhead is the sum of user-supplied fixed plant loads (magnet recharge,
controls, grid interface) labeled as engineering estimates.

Honesty invariants (Experimental-mode gate):
  1. Per-pulse Q_eng is invariant under f_rep — one ODE integration; f_rep enters
     only as a scalar multiplier on E_recovered, never re-runs the physics.
  2. Overhead terms are explicit, user-adjustable engineering estimates (§7), not
     modeled parasitics from the 0D closure.
  3. The ~1 Hz Helion operating point (HELION_F_REP_NOMINAL) is marked on the curve.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

import numpy as np

import config as cfg
from ui.helion_modes import EXPERIMENTAL, effective_constants
from physics.helion.params import SinglePulseParams
from sim_runner import cycle_budget_for, run_mode_a

HELION_OPERATING_F_REP_HZ: float = float(cfg.HELION_F_REP_NOMINAL)

SYSTEM_POWER_DISCLAIMER: str = (
    "Experimental system-level estimate only. Per-pulse Q_eng comes from the [H-15] "
    "cycle budget and does not vary with f_rep. Fixed overheads (magnet recharge, "
    "controls, grid interface) are user-adjustable engineering estimates — not "
    "modeled physics. Net power is shown for transparency, not asserted as achieved."
)

_SYS_N_POINTS: int = 60
_SYS_ODE_N_POINTS: int = 80


@dataclass(frozen=True)
class SystemOverhead:
    """Fixed plant parasitic loads — engineering estimates [MW], not modeled physics."""

    magnet_recharge_MW: float
    controls_MW: float
    grid_interface_MW: float

    @property
    def total_MW(self) -> float:
        return self.magnet_recharge_MW + self.controls_MW + self.grid_interface_MW

    @property
    def total_W(self) -> float:
        return self.total_MW * 1.0e6


def default_system_overhead() -> SystemOverhead:
    """Polaris-class default overhead estimates from config.py."""
    return SystemOverhead(
        magnet_recharge_MW=float(cfg.HELION_SYS_OVERHEAD_MAGNET_MW),
        controls_MW=float(cfg.HELION_SYS_OVERHEAD_CONTROLS_MW),
        grid_interface_MW=float(cfg.HELION_SYS_OVERHEAD_GRID_MW),
    )


@dataclass(frozen=True)
class SystemPowerPoint:
    """One f_rep sample on the system-power curve."""

    f_rep_hz: float
    P_gross_W: float
    P_net_W: float
    Q_eng: float


@dataclass(frozen=True)
class SystemPowerResult:
    """Net system power vs f_rep at fixed per-pulse Q_eng."""

    q_eng: float
    E_recovered_J: float
    E_cap_J: float
    overhead: SystemOverhead
    points: tuple[SystemPowerPoint, ...]
    operating_f_rep_hz: float
    f_rep_breakeven_hz: float | None
    disclaimer: str = SYSTEM_POWER_DISCLAIMER


def _f_rep_grid(*, n_points: int) -> tuple[float, ...]:
    lo = float(cfg.HELION_F_REP_MIN)
    hi = float(cfg.HELION_F_REP_MAX)
    return tuple(float(x) for x in np.logspace(np.log10(lo), np.log10(hi), n_points))


def compute_system_power(
    base_params: SinglePulseParams,
    overhead: SystemOverhead,
    *,
    constant_overrides: Mapping[str, float] | None = None,
    n_points: int = _SYS_N_POINTS,
    n_ode_points: int = _SYS_ODE_N_POINTS,
) -> SystemPowerResult:
    """Sweep f_rep; per-pulse Q_eng fixed from a single engine run."""
    baseline = effective_constants(EXPERIMENTAL, constant_overrides)
    params = base_params.model_copy(update={"n_points": n_ode_points})
    result = run_mode_a(params, profile=EXPERIMENTAL, constant_overrides=baseline)
    budget = cycle_budget_for(result)
    q_eng = float(budget.Q_eng)
    e_rec = float(budget.E_recovered)
    e_cap = float(budget.E_cap)
    p_overhead = overhead.total_W

    points: list[SystemPowerPoint] = []
    for f_rep in _f_rep_grid(n_points=n_points):
        p_gross = e_rec * f_rep
        p_net = p_gross - p_overhead
        points.append(
            SystemPowerPoint(
                f_rep_hz=f_rep,
                P_gross_W=p_gross,
                P_net_W=p_net,
                Q_eng=q_eng,
            )
        )

    f_rep_break: float | None
    if e_rec > 0.0 and p_overhead > 0.0:
        f_rep_break = p_overhead / e_rec
    else:
        f_rep_break = None

    return SystemPowerResult(
        q_eng=q_eng,
        E_recovered_J=e_rec,
        E_cap_J=e_cap,
        overhead=overhead,
        points=tuple(points),
        operating_f_rep_hz=HELION_OPERATING_F_REP_HZ,
        f_rep_breakeven_hz=f_rep_break,
    )
