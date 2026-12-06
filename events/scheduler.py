"""
events/scheduler.py — Event scheduler for time-varying parameter injection.

Phase 4 implementation. Maintains a timeline of named events and exposes
get_param(name, t_years, default) to resolve the active parameter value at
any simulation time.

Events modify input parameters only; they never alter ODE function signatures
or structure (Assumption A15, SPEC.md User Event Injection System).

Supported event types and the parameters they override:
    LOAD_FOLLOW      -> 'power_setpoint'  [dimensionless fraction 0..1]
    FLOW_RATE        -> 'mdot_frac'       [dimensionless fraction 0..1]
    ROD_STEP         -> 'rho_ext'         [dk/k]
    BORON_CHANGE     -> 'B_ppm'           [ppm]
    POWER_UPRATE     -> 'P_rated_frac'    [dimensionless multiplier]
    UNPLANNED_OUTAGE -> 'power_setpoint'  forced to 0.0
    CUSTOM           -> any parameter name + value
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class EventType(str, Enum):
    """User event types — SPEC.md User Event Injection System."""

    LOAD_FOLLOW = "LOAD_FOLLOW"
    FLOW_RATE = "FLOW_RATE"
    ROD_STEP = "ROD_STEP"
    BORON_CHANGE = "BORON_CHANGE"
    POWER_UPRATE = "POWER_UPRATE"
    UNPLANNED_OUTAGE = "UNPLANNED_OUTAGE"
    CUSTOM = "CUSTOM"


@dataclass
class Event:
    """
    A single user-scheduled operational event.

    Args:
        event_type:     one of EventType.*
        t_start_years:  activation time [years from simulation start]
        params:         dict of {param_name: value} active during the event window
        duration_years: active duration [years]; None = permanent step change
        label:          human-readable display label (UI only)
    """

    event_type: EventType
    t_start_years: float
    params: dict[str, Any]
    duration_years: float | None = None
    label: str = ""

    def is_active(self, t_years: float) -> bool:
        """Return True if this event is active at t_years."""
        if t_years < self.t_start_years:
            return False
        if self.duration_years is not None:
            if t_years >= self.t_start_years + self.duration_years:
                return False
        return True


class EventScheduler:
    """
    Timeline of user events; resolves parameter values at any simulation time.

    If multiple active events override the same parameter, the one with the
    latest t_start_years (most-recently scheduled) takes precedence.

    Usage::

        sched = EventScheduler()
        sched.add_event("FLOW_RATE", t_start_years=25.0,
                        params={"mdot_frac": 0.95}, duration_years=5.0)
        mdot = sched.get_param("mdot_frac", t_years=26.0, default=1.0)
        # returns 0.95
    """

    def __init__(self) -> None:
        self.events: list[Event] = []

    # ------------------------------------------------------------------
    # Mutation API
    # ------------------------------------------------------------------

    def add_event(
        self,
        event_type: str | EventType,
        t_start_years: float,
        params: dict[str, Any],
        duration_years: float | None = None,
        label: str = "",
    ) -> None:
        """
        Append an event to the timeline.

        Args:
            event_type:     EventType string or enum
            t_start_years:  start time [years]
            params:         parameter overrides active during the event window
            duration_years: duration [years]; None = permanent change
            label:          optional UI display label
        """
        etype = EventType(event_type) if isinstance(event_type, str) else event_type
        self.events.append(
            Event(etype, float(t_start_years), params, duration_years, label)
        )

    def remove_event(self, idx: int) -> None:
        """Remove the event at list position idx."""
        self.events.pop(idx)

    def clear(self) -> None:
        """Remove all events."""
        self.events.clear()

    # ------------------------------------------------------------------
    # Query API
    # ------------------------------------------------------------------

    def get_param(self, name: str, t_years: float, default: Any) -> Any:
        """
        Return the current value of named parameter at simulation time t_years.

        User Event Injection System — SPEC.md Phase 4.

        Args:
            name:     parameter name (e.g. 'power_setpoint', 'mdot_frac', 'rho_ext')
            t_years:  simulation time [years]
            default:  fallback value if no active event overrides `name`

        Returns:
            resolved parameter value (same type/units as default)
        """
        value = default
        latest_start = -1.0
        for evt in self.events:
            if evt.is_active(t_years) and name in evt.params:
                if evt.t_start_years > latest_start:
                    latest_start = evt.t_start_years
                    value = evt.params[name]
        return value

    def get_rho_ext(self, t_years: float) -> float:
        """
        Return total external reactivity from all active ROD_STEP events [dk/k].

        Multiple simultaneous rod steps are additive.
        """
        total = 0.0
        for evt in self.events:
            if evt.event_type == EventType.ROD_STEP and evt.is_active(t_years):
                total += float(evt.params.get("rho_ext", 0.0))
        return total

    def active_events(self, t_years: float) -> list[Event]:
        """Return all events active at t_years."""
        return [e for e in self.events if e.is_active(t_years)]

    def event_boundaries(self) -> list[float]:
        """
        Sorted list of all event start/end times [years].
        Useful for breaking solver segments at event boundaries.
        """
        times: set[float] = set()
        for e in self.events:
            times.add(e.t_start_years)
            if e.duration_years is not None:
                times.add(e.t_start_years + e.duration_years)
        return sorted(times)

    def __repr__(self) -> str:  # pragma: no cover
        return f"EventScheduler(n_events={len(self.events)})"
