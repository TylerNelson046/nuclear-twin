# solvers/pwr_live.py — PWR Live Plant sandbox engine (Phase 8).
#
# Drives the canonical 13-state PWR short-scale ODE (solvers/short_scale._pwr_rhs,
# SPEC.md Eqs I.1.1–I.1.7) with event-aware Radau chunking, operator actuators
# (load demand ramp, manual/AUTO rods, boron dilute/hold/add, pump trip/restart,
# primary leak/charging/SI, manual SCRAM), held "Why it moved" reactivity baseline,
# crossing alarms, and history downsampling without losing event markers.
#
# No Streamlit imports here — UI calls this module only (CLAUDE.md §2, §8.4).

from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

import numpy as np
from scipy.integrate import solve_ivp

from config import (
    B_BOC,
    BETA_TOTAL,
    DECAY_HEAT_T_MIN_S,
    IDX_C,
    IDX_I,
    IDX_N,
    IDX_PM,
    IDX_SM,
    IDX_TCOOL,
    IDX_TFUEL,
    IDX_XE,
    LIVE_ACTION_HOLD_WINDOW_S,
    LIVE_AUTO_KI_PCT_PER_S,
    LIVE_AUTO_KP_PCT,
    LIVE_AUTO_SLEW_SMOOTH_PCT,
    LIVE_BORON_MAX_PPM,
    LIVE_BORON_MIN_PPM,
    LIVE_BORON_RATE_PPM_PER_S,
    LIVE_CHARGING_RATE_FRAC_PER_S,
    LIVE_HISTORY_MAX_POINTS,
    LIVE_INVENTORY_EPS_FLOOR,
    LIVE_INVENTORY_KNEE_FRAC,
    LIVE_LEAK_RATE_FRAC_PER_S,
    LIVE_LOAD_MAX_PCT,
    LIVE_LOAD_MIN_PCT,
    LIVE_LOAD_RAMP_PCT_PER_S,
    LIVE_LOW_FLOW_ALARM_FRAC,
    LIVE_MAX_STEP_LONG_S,
    LIVE_PUMP_NATCIRC_FRAC,
    LIVE_PUMP_RESTART_TAU_S,
    LIVE_PUMP_TRIP_TAU_S,
    LIVE_ROD_RATE_PCT_PER_S,
    LIVE_SI_RATE_FRAC_PER_S,
    LIVE_SPEED_OPTIONS,
    MDOT_RATED,
    ODE_ATOL,
    ODE_METHOD,
    ODE_RTOL,
    P_RATED_TH,
    PWR_STATE_LEN,
    SAT_TEMP_PRIMARY_C,
    SCRAM_DROP_TIME_S,
)
from models.pwr.rods import rod_worth_dk_k
from models.pwr.thermal import decay_heat_power
from solvers.short_scale import _pwr_rhs, build_steady_state, reactivity_from_state

_LOG = logging.getLogger(__name__)

BoronMode = Literal["dilute", "hold", "add"]
EventSeverity = Literal["info", "action", "alarm", "clear"]

# Ordered 7-component "Why it moved" delta keys (constant excess/bias cancels out).
WHY_MOVED_ITEMS: tuple[tuple[str, str], ...] = (
    ("external", "Ctrl Rods"),
    ("boron", "Boron"),
    ("doppler", "Doppler"),
    ("moderator", "Moderator"),
    ("xenon", "Xenon"),
    ("samarium", "Samarium"),
    ("void", "Void"),
)

# User-safe generic message on solver failure (never leak tracebacks/paths).
LIVE_SOLVER_FAILURE_MSG = (
    "Solver integration failed or produced a non-finite state. "
    "Simulation is paused and frozen at the last valid plant state. "
    "Use Restore to return to Hot Full Power."
)


def _smootherstep(x: float) -> float:
    """C2-continuous Perlin smootherstep on [0, 1] matching scenarios/library.py."""
    u = max(0.0, min(1.0, float(x)))
    return u * u * u * (u * (u * 6.0 - 15.0) + 10.0)


def format_sim_time(t_s: float) -> str:
    """Format simulated elapsed time [s] as HH:MM:SS (or Dd HH:MM:SS for >= 24h)."""
    total = max(0, int(round(float(t_s))))
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    mins, secs = divmod(rem, 60)
    if days > 0:
        return f"{days}d {hours:02d}:{mins:02d}:{secs:02d}"
    return f"{hours:02d}:{mins:02d}:{secs:02d}"


def inventory_heatsink_epsilon(inventory_frac: float) -> float:
    """
    Simplified primary-inventory heatsink coupling surrogate. APPROXIMATION — illustrative.

    At or above LIVE_INVENTORY_KNEE_FRAC (85%), epsilon = 1.0 (full heat transfer).
    Below 85%, epsilon = 0.25 + 0.75 * (M / 0.85), linearly degrading heat removal.

    Args:
        inventory_frac: primary coolant inventory fraction [0.0–1.0]

    Returns:
        epsilon: heatsink coupling multiplier [0.25–1.0]
    """
    m = max(0.0, min(1.0, float(inventory_frac)))
    knee = float(LIVE_INVENTORY_KNEE_FRAC)
    floor = float(LIVE_INVENTORY_EPS_FLOOR)
    if m >= knee:
        return 1.0
    return floor + (1.0 - floor) * (m / knee)


def effective_heatsink_frac(load_actual_pct: float, inventory_frac: float) -> float:
    """
    Effective secondary heatsink fraction coupled into Eq I.1.4b.

    heatsink_frac = (actual_load_demand / 100) * epsilon(inventory)

    Args:
        load_actual_pct: actual ramped load demand [% of rated, 0–110]
        inventory_frac:  primary inventory fraction [0–1]

    Returns:
        heatsink_frac: dimensionless multiplier passed to thermal_node_odes
    """
    return max(0.0, float(load_actual_pct) / 100.0) * inventory_heatsink_epsilon(inventory_frac)


def inventory_net_rate_per_s(
    *,
    leak_active: bool,
    charging_on: bool,
    si_on: bool,
) -> float:
    """
    Net primary inventory rate of change dM/dt [fraction/s].

    Obeys charging + SI - leak - outflow, with normal balanced letdown (net 0 when
    no makeup/leak is active). Illustrative rates from config.py.
    """
    rate = 0.0
    if charging_on:
        rate += float(LIVE_CHARGING_RATE_FRAC_PER_S)
    if si_on:
        rate += float(LIVE_SI_RATE_FRAC_PER_S)
    if leak_active:
        rate -= float(LIVE_LEAK_RATE_FRAC_PER_S)
    return rate


@dataclass(frozen=True)
class LiveEvent:
    """Timestamped operator action or alarm crossing."""

    t_s: float
    severity: EventSeverity
    label: str
    detail: str
    marker: bool = False  # show vertical event marker on hero/history charts


@dataclass(frozen=True)
class HistoryPoint:
    """Single sampled plant state for Live Plant trend plots."""

    t_s: float
    fission_pct: float
    decay_pct: float
    total_power_pct: float
    load_actual_pct: float
    load_cmd_pct: float
    rho_net_pcm: float
    T_fuel_C: float
    T_cool_C: float
    flow_pct: float
    inventory_pct: float
    rod_actual_pct: float
    boron_ppm: float


@dataclass
class LivePlantState:
    """Mutable session state for the PWR Live Plant sandbox."""

    t_s: float
    y: np.ndarray
    rho_bias: float
    # Exact log-neutronics coordinates (u = ln n, v_i = ln C_i) for positivity-preserving
    # Radau integration of the canonical 13-state ODE across deep shutdown & recriticality.
    log_n: float = 0.0
    log_C: np.ndarray = field(default_factory=lambda: np.zeros(6, dtype=float))

    # Operator controls & actual actuator positions
    load_cmd_pct: float = 100.0
    load_actual_pct: float = 100.0
    rod_cmd_pct: float = 0.0
    rod_actual_pct: float = 0.0
    rod_auto: bool = False
    rod_auto_bias_pct: float = 0.0
    rod_auto_integral: float = 0.0
    rod_auto_saturated: bool = False
    boron_ppm: float = float(B_BOC)
    boron_mode: BoronMode = "hold"
    pumps_on: bool = True
    flow_frac: float = 1.0
    inventory_frac: float = 1.0
    leak_active: bool = False
    charging_on: bool = False
    si_on: bool = False

    # SCRAM latch (latches reactivity controls only; recovery controls stay live)
    scrammed: bool = False
    t_scram_s: float | None = None
    scram_pre_trip_power_W: float = 0.0
    scram_rod_start_pct: float = 0.0

    # Playback controls
    running: bool = False
    speed_x: int = 1

    # Held "Why it moved" baseline (held during one continuous action; resets on a later
    # distinct command — including a later command on the same control — or on Restore).
    why_baseline_pcm: dict[str, float] = field(default_factory=dict)
    why_baseline_t_s: float = 0.0
    why_action_key: str = "initial"
    why_action_label: str = "Initial HFP"
    why_action_open: bool = False
    why_action_last_input_t_s: float = 0.0

    # Active alarm crossing flags
    alarm_low_flow: bool = False
    alarm_low_inventory: bool = False
    alarm_saturation: bool = False
    alarm_prompt_supercritical: bool = False

    # History and event log
    history: list[HistoryPoint] = field(default_factory=list)
    events: list[LiveEvent] = field(default_factory=list)

    # Solver failure freeze guard
    solver_failed: bool = False
    solver_error_msg: str | None = None
    last_advance_ms: float = 0.0


def current_decay_heat_W(state: LivePlantState, t_s: float | None = None) -> float:
    """Post-SCRAM fission-product decay heat [W] at time t_s (0 before SCRAM)."""
    if not state.scrammed or state.t_scram_s is None:
        return 0.0
    t = state.t_s if t_s is None else float(t_s)
    dt = t - float(state.t_scram_s)
    if dt <= 0.0:
        return 0.0
    return float(decay_heat_power(dt, state.scram_pre_trip_power_W))


def current_comps_pcm(state: LivePlantState) -> dict[str, float]:
    """Current reactivity ledger components [pcm] via canonical ODE path. Eq I.1.1c."""
    rho_ext = rod_worth_dk_k(state.rod_actual_pct / 100.0)
    comps_dk = reactivity_from_state(
        state.y,
        B_ppm=state.boron_ppm,
        rho_ext=rho_ext,
        rho_bias=state.rho_bias,
    )
    return {k: float(v) * 1e5 for k, v in comps_dk.items()}


def current_readouts(state: LivePlantState) -> dict[str, Any]:
    """
    Derive all live display quantities from the canonical ODE state vector.

    Returns a plain dict of scalars & flags consumed by ui/pwr_live.py.
    """
    fission_frac = max(0.0, float(state.y[IDX_N]))
    fission_W = fission_frac * float(P_RATED_TH)
    decay_W = current_decay_heat_W(state)
    total_W = fission_W + decay_W
    fission_pct = fission_frac * 100.0
    decay_pct = (decay_W / float(P_RATED_TH)) * 100.0
    total_pct = (total_W / float(P_RATED_TH)) * 100.0

    comps_pcm = current_comps_pcm(state)
    rho_net_pcm = float(comps_pcm["total"])
    T_fuel_C = float(state.y[IDX_TFUEL])
    T_cool_C = float(state.y[IDX_TCOOL])
    flow_pct = float(state.flow_frac) * 100.0
    inventory_pct = float(state.inventory_frac) * 100.0
    eps = inventory_heatsink_epsilon(state.inventory_frac)
    heatsink = effective_heatsink_frac(state.load_actual_pct, state.inventory_frac)

    out_of_envelope = T_cool_C >= float(SAT_TEMP_PRIMARY_C)
    prompt_supercritical = (rho_net_pcm / 1e5) >= float(BETA_TOTAL)
    low_flow = state.flow_frac < float(LIVE_LOW_FLOW_ALARM_FRAC)
    low_inventory = state.inventory_frac < float(LIVE_INVENTORY_KNEE_FRAC)

    active_alarms: list[str] = []
    if state.scrammed:
        active_alarms.append("SCRAM")
    if prompt_supercritical:
        active_alarms.append(
            f"PROMPT SUPERCRITICAL (ρ = {rho_net_pcm:+.0f} pcm ≥ β_eff = {BETA_TOTAL * 1e5:.1f} pcm)"
        )
    if out_of_envelope:
        active_alarms.append(
            f"COOLANT ≥ SATURATION (T_cool = {T_cool_C:.1f} °C ≥ {SAT_TEMP_PRIMARY_C:.1f} °C)"
        )
    if low_flow:
        active_alarms.append(f"LOW FLOW ({flow_pct:.1f}% < {LIVE_LOW_FLOW_ALARM_FRAC * 100:.0f}%)")
    if low_inventory:
        active_alarms.append(
            f"LOW INVENTORY ({inventory_pct:.1f}% < {LIVE_INVENTORY_KNEE_FRAC * 100:.0f}%)"
        )

    if state.solver_failed:
        plant_status = "SOLVER FROZEN"
    elif out_of_envelope:
        plant_status = "OUT OF ENVELOPE"
    elif state.scrammed:
        plant_status = "SCRAMMED"
    elif prompt_supercritical:
        plant_status = "PROMPT SUPERCRITICAL"
    elif state.running:
        plant_status = "RUNNING"
    elif state.t_s <= 1e-9 and abs(total_pct - 100.0) < 0.1 and abs(rho_net_pcm) < 1.0:
        plant_status = "HFP · PAUSED"
    else:
        plant_status = "PAUSED"

    return {
        "t_s": state.t_s,
        "t_str": format_sim_time(state.t_s),
        "fission_frac": fission_frac,
        "fission_pct": fission_pct,
        "fission_MW": fission_W / 1e6,
        "decay_pct": decay_pct,
        "decay_MW": decay_W / 1e6,
        "total_pct": total_pct,
        "total_MW": total_W / 1e6,
        "rho_net_pcm": rho_net_pcm,
        "comps_pcm": comps_pcm,
        "T_fuel_C": T_fuel_C,
        "T_cool_C": T_cool_C,
        "flow_pct": flow_pct,
        "inventory_pct": inventory_pct,
        "inventory_eps": eps,
        "heatsink_frac": heatsink,
        "out_of_envelope": out_of_envelope,
        "prompt_supercritical": prompt_supercritical,
        "low_flow": low_flow,
        "low_inventory": low_inventory,
        "active_alarms": active_alarms,
        "plant_status": plant_status,
    }


def why_it_moved_deltas_pcm(state: LivePlantState) -> dict[str, float]:
    """
    Reactivity changes [pcm] from the held baseline for the 7 physical mechanisms.

    Returns dict keyed by the 7 WHY_MOVED_ITEMS keys plus 'net_delta'.
    Sum of the 7 deltas equals 'net_delta' because excess/bias is invariant.
    """
    now = current_comps_pcm(state)
    base = state.why_baseline_pcm or now
    deltas: dict[str, float] = {}
    for key, _label in WHY_MOVED_ITEMS:
        deltas[key] = float(now.get(key, 0.0)) - float(base.get(key, 0.0))
    deltas["net_delta"] = float(now.get("total", 0.0)) - float(base.get("total", 0.0))
    return deltas


def _make_history_point(
    t_s: float,
    y: np.ndarray,
    *,
    decay_W: float,
    load_actual_pct: float,
    load_cmd_pct: float,
    rho_net_pcm: float,
    flow_frac: float,
    inventory_frac: float,
    rod_actual_pct: float,
    boron_ppm: float,
) -> HistoryPoint:
    fission_frac = max(0.0, float(y[IDX_N]))
    fission_pct = fission_frac * 100.0
    decay_pct = (max(0.0, float(decay_W)) / float(P_RATED_TH)) * 100.0
    return HistoryPoint(
        t_s=float(t_s),
        fission_pct=fission_pct,
        decay_pct=decay_pct,
        total_power_pct=fission_pct + decay_pct,
        load_actual_pct=float(load_actual_pct),
        load_cmd_pct=float(load_cmd_pct),
        rho_net_pcm=float(rho_net_pcm),
        T_fuel_C=float(y[IDX_TFUEL]),
        T_cool_C=float(y[IDX_TCOOL]),
        flow_pct=float(flow_frac) * 100.0,
        inventory_pct=float(inventory_frac) * 100.0,
        rod_actual_pct=float(rod_actual_pct),
        boron_ppm=float(boron_ppm),
    )


def create_initial_live_state() -> LivePlantState:
    """
    Create a fresh PWR Live Plant state paused at Hot Full Power (HFP).

    B = 1200 ppm, rods withdrawn (0%), 100% load/flow/inventory, AUTO off,
    equilibrium Xe/Sm, net reactivity = 0.0 pcm. Eqs I.1.1–I.1.7.
    """
    y0, rho_bias = build_steady_state(
        1.0,
        B_ppm=float(B_BOC),
        mdot_kg_s=float(MDOT_RATED),
        force_critical=False,
    )
    state = LivePlantState(
        t_s=0.0,
        y=np.array(y0, dtype=float),
        rho_bias=float(rho_bias),
        log_n=float(math.log(max(float(y0[IDX_N]), 1e-300))),
        log_C=np.log(np.maximum(np.asarray(y0[IDX_C], dtype=float), 1e-300)),
        load_cmd_pct=100.0,
        load_actual_pct=100.0,
        rod_cmd_pct=0.0,
        rod_actual_pct=0.0,
        rod_auto=False,
        rod_auto_bias_pct=0.0,
        rod_auto_integral=0.0,
        rod_auto_saturated=False,
        boron_ppm=float(B_BOC),
        boron_mode="hold",
        pumps_on=True,
        flow_frac=1.0,
        inventory_frac=1.0,
        leak_active=False,
        charging_on=False,
        si_on=False,
        scrammed=False,
        t_scram_s=None,
        scram_pre_trip_power_W=0.0,
        scram_rod_start_pct=0.0,
        running=False,
        speed_x=1,
    )
    comps = current_comps_pcm(state)
    state.why_baseline_pcm = dict(comps)
    state.why_baseline_t_s = 0.0
    state.why_action_key = "initial"
    state.why_action_label = "Initial HFP"
    state.history = [
        _make_history_point(
            0.0,
            state.y,
            decay_W=0.0,
            load_actual_pct=100.0,
            load_cmd_pct=100.0,
            rho_net_pcm=float(comps["total"]),
            flow_frac=1.0,
            inventory_frac=1.0,
            rod_actual_pct=0.0,
            boron_ppm=float(B_BOC),
        )
    ]
    state.events = [
        LiveEvent(
            t_s=0.0,
            severity="info",
            label="HFP Init",
            detail="Initialized paused at HFP (100% power, B=1200 ppm, rods 0%, AUTO Manual).",
            marker=False,
        )
    ]
    return state


def _append_event(
    state: LivePlantState,
    severity: EventSeverity,
    label: str,
    detail: str,
    *,
    t_s: float | None = None,
    marker: bool = False,
) -> None:
    """Append a timestamped event to the plant log."""
    state.events.append(
        LiveEvent(
            t_s=state.t_s if t_s is None else float(t_s),
            severity=severity,
            label=label,
            detail=detail,
            marker=marker,
        )
    )


def _should_reset_why_baseline(state: LivePlantState, action_key: str) -> bool:
    """
    Decide whether a user command starts a new distinct deliberate action.

    - Closed action (after initial HFP, Restore, or boron Hold) -> reset.
    - Different control/action key -> reset.
    - Continuous boron Dilute/Add while still open -> hold.
    - Continuous slider adjustments (rods / load_demand) within the continuous
      gesture window (LIVE_ACTION_HOLD_WINDOW_S) -> hold; a later command after
      simulated time has elapsed (>= LIVE_ACTION_HOLD_WINDOW_S) -> reset.
    - Discrete one-shot actions (SCRAM, pump trip/restart, leak, etc.) -> reset.
    """
    if (not state.why_action_open) or (action_key != state.why_action_key):
        return True
    if action_key in ("boron_dilute", "boron_add"):
        return False
    if action_key in ("rods", "load_demand"):
        elapsed = float(state.t_s) - float(state.why_action_last_input_t_s)
        return elapsed >= float(LIVE_ACTION_HOLD_WINDOW_S)
    return True


def _maybe_reset_why_baseline(
    state: LivePlantState,
    action_key: str,
    action_label: str,
) -> bool:
    """
    Snapshot 'Why it moved' baseline when a distinct deliberate action starts.

    Returns True if the baseline was freshly snapshotted, False if held.
    """
    reset = _should_reset_why_baseline(state, action_key)
    if reset:
        state.why_baseline_pcm = dict(current_comps_pcm(state))
        state.why_baseline_t_s = float(state.t_s)
        state.why_action_key = action_key
        state.why_action_label = action_label
        state.why_action_open = True
    state.why_action_last_input_t_s = float(state.t_s)
    return reset


def _disengage_auto_for_fault(state: LivePlantState, reason: str) -> None:
    """Disengage Rod AUTO to Manual on fault (SCRAM, pump trip, or leak) and log it."""
    if state.rod_auto:
        state.rod_auto = False
        state.rod_auto_saturated = False
        state.rod_cmd_pct = state.rod_actual_pct
        _append_event(
            state,
            "action",
            "AUTO → Manual",
            f"Rod AUTO disengaged to Manual ({reason}).",
            marker=False,
        )


# ---------------------------------------------------------------------------
# Operator action APIs (called by ui/pwr_live.py; never embed physics in UI)
# ---------------------------------------------------------------------------

def set_speed(state: LivePlantState, speed_x: int) -> None:
    """Select playback speed multiplier (1x, 60x, or 3600x)."""
    if int(speed_x) in LIVE_SPEED_OPTIONS:
        state.speed_x = int(speed_x)


def set_running(state: LivePlantState, running: bool) -> None:
    """Start or pause live playback (cannot run while solver is frozen)."""
    if running and state.solver_failed:
        state.running = False
        return
    state.running = bool(running)


def set_load_command(state: LivePlantState, load_cmd_pct: float) -> None:
    """Set commanded load demand [0–110%]; actual demand ramps at 5%/min."""
    clamped = max(float(LIVE_LOAD_MIN_PCT), min(float(LIVE_LOAD_MAX_PCT), float(load_cmd_pct)))
    if abs(clamped - state.load_cmd_pct) < 1e-6:
        return
    _maybe_reset_why_baseline(state, "load_demand", f"Load demand → {clamped:.0f}%")
    state.load_cmd_pct = clamped
    _append_event(
        state,
        "action",
        f"Load {clamped:.0f}%",
        f"Commanded load demand set to {clamped:.0f}% (ramps at 5%/min).",
        marker=True,
    )


def set_rod_command(state: LivePlantState, rod_cmd_pct: float) -> None:
    """Set commanded rod insertion [0–100%] in Manual mode; ignored if SCRAM or AUTO."""
    if state.scrammed or state.rod_auto:
        return
    clamped = max(0.0, min(100.0, float(rod_cmd_pct)))
    if abs(clamped - state.rod_cmd_pct) < 1e-6:
        return
    is_new_action = _maybe_reset_why_baseline(state, "rods", "Control rod move")
    state.rod_cmd_pct = clamped
    _append_event(
        state,
        "action",
        f"Rods {clamped:.0f}%",
        f"Commanded control rods set to {clamped:.1f}% (actual moves at 5%/s).",
        marker=is_new_action,
    )


def set_rod_auto(state: LivePlantState, auto_on: bool) -> None:
    """Toggle Rod AUTO (PI controller on visible commanded rods); disabled if SCRAMMED."""
    if state.scrammed:
        state.rod_auto = False
        state.rod_auto_saturated = False
        return
    target = bool(auto_on)
    if target == state.rod_auto:
        return
    if target:
        _maybe_reset_why_baseline(state, "rod_auto_on", "Rod AUTO enabled")
        # Bumpless transfer from current actual rod position.
        state.rod_auto = True
        state.rod_auto_bias_pct = float(state.rod_actual_pct)
        state.rod_auto_integral = 0.0
        state.rod_cmd_pct = float(state.rod_actual_pct)
        state.rod_auto_saturated = False
        _append_event(
            state,
            "action",
            "Rod AUTO ON",
            "Rod control switched to AUTO (PI controller moves visible commanded rods).",
            marker=True,
        )
    else:
        state.rod_auto = False
        state.rod_auto_saturated = False
        state.rod_cmd_pct = float(state.rod_actual_pct)
        _append_event(
            state,
            "action",
            "Rod Manual",
            "Rod control switched to Manual.",
            marker=False,
        )


def set_boron_mode(state: LivePlantState, mode: BoronMode) -> None:
    """Set boron system mode ('dilute', 'hold', 'add'); latched to 'hold' if SCRAMMED."""
    if state.scrammed:
        state.boron_mode = "hold"
        return
    if mode not in ("dilute", "hold", "add"):
        return
    if mode == state.boron_mode:
        return
    if mode == "dilute":
        _maybe_reset_why_baseline(state, "boron_dilute", "Boron dilution")
        _append_event(
            state,
            "action",
            "Boron Dilute",
            f"Boron dilution started (-10 ppm/min from {state.boron_ppm:.1f} ppm).",
            marker=True,
        )
    elif mode == "add":
        _maybe_reset_why_baseline(state, "boron_add", "Boron addition")
        _append_event(
            state,
            "action",
            "Boron Add",
            f"Boron addition started (+10 ppm/min from {state.boron_ppm:.1f} ppm).",
            marker=True,
        )
    else:
        # Stopping Dilute/Add back to Hold closes the completed boron action so a later
        # Dilute/Add starts a fresh baseline, while preserving the current baseline so
        # the user can watch the plant settle from the just-completed boron change.
        state.why_action_open = False
        _append_event(
            state,
            "action",
            "Boron Hold",
            f"Boron held at {state.boron_ppm:.1f} ppm.",
            marker=False,
        )
    state.boron_mode = mode


def trigger_scram(state: LivePlantState) -> None:
    """
    Manual SCRAM — drop rods to 100% over 2.2 s smootherstep, start decay heat from
    pre-trip fission power, latch reactivity controls only (recovery controls stay live).
    """
    if state.scrammed:
        return
    _maybe_reset_why_baseline(state, "scram", "Manual SCRAM")
    _disengage_auto_for_fault(state, "SCRAM")
    state.scrammed = True
    state.t_scram_s = float(state.t_s)
    state.scram_pre_trip_power_W = max(0.0, float(state.y[IDX_N])) * float(P_RATED_TH)
    state.scram_rod_start_pct = float(state.rod_actual_pct)
    state.rod_cmd_pct = 100.0
    state.boron_mode = "hold"
    _append_event(
        state,
        "alarm",
        "SCRAM",
        (
            f"Manual SCRAM initiated from {state.scram_pre_trip_power_W / 1e6:.1f} MWth fission; "
            f"rods inserting to 100% over {SCRAM_DROP_TIME_S:.1f} s (no extra worth double-count)."
        ),
        marker=True,
    )


def set_pumps(state: LivePlantState, pumps_on: bool) -> None:
    """Trip or restart primary coolant pumps; stays live during SCRAM."""
    target = bool(pumps_on)
    if target == state.pumps_on:
        return
    if not target:
        _maybe_reset_why_baseline(state, "pump_trip", "Pump trip")
        _disengage_auto_for_fault(state, "pump trip")
        state.pumps_on = False
        _append_event(
            state,
            "action",
            "Pump Trip",
            f"Primary pumps tripped; coasting down (τ={LIVE_PUMP_TRIP_TAU_S:.0f} s) to "
            f"{LIVE_PUMP_NATCIRC_FRAC * 100:.0f}% natural circulation.",
            marker=True,
        )
    else:
        _maybe_reset_why_baseline(state, "pump_restart", "Pump restart")
        state.pumps_on = True
        _append_event(
            state,
            "action",
            "Pump Restart",
            f"Primary pumps restarted (τ={LIVE_PUMP_RESTART_TAU_S:.0f} s toward 100% flow).",
            marker=True,
        )


def start_leak(state: LivePlantState) -> None:
    """Initiate illustrative 10%/hr primary coolant leak; disengages AUTO."""
    if state.leak_active:
        return
    _maybe_reset_why_baseline(state, "leak_start", "Primary leak")
    _disengage_auto_for_fault(state, "primary leak")
    state.leak_active = True
    _append_event(
        state,
        "action",
        "Primary Leak",
        "Primary coolant leak initiated (-10%/hr illustrative).",
        marker=True,
    )


def isolate_leak(state: LivePlantState) -> None:
    """Explicitly isolate an active primary coolant leak; stays live during SCRAM."""
    if not state.leak_active:
        return
    _maybe_reset_why_baseline(state, "leak_isolate", "Leak isolated")
    state.leak_active = False
    _append_event(
        state,
        "action",
        "Leak Isolated",
        f"Primary coolant leak isolated at {state.inventory_frac * 100:.1f}% inventory.",
        marker=True,
    )


def set_charging(state: LivePlantState, on: bool) -> None:
    """Toggle charging makeup (+5%/hr illustrative); stays live during SCRAM."""
    target = bool(on)
    if target == state.charging_on:
        return
    _maybe_reset_why_baseline(state, "charging", "Charging toggle")
    state.charging_on = target
    _append_event(
        state,
        "action",
        "Charging ON" if target else "Charging OFF",
        "Charging makeup enabled (+5%/hr)." if target else "Charging makeup stopped.",
        marker=False,
    )


def set_safety_injection(state: LivePlantState, on: bool) -> None:
    """Toggle safety injection (+20%/hr illustrative); stays live during SCRAM."""
    target = bool(on)
    if target == state.si_on:
        return
    _maybe_reset_why_baseline(state, "si", "Safety injection toggle")
    state.si_on = target
    _append_event(
        state,
        "action",
        "SI ON" if target else "SI OFF",
        "Safety injection enabled (+20%/hr)." if target else "Safety injection stopped.",
        marker=target,
    )


# ---------------------------------------------------------------------------
# Event-aware Radau integrator (uses canonical _pwr_rhs; no 0.05 s hour trap)
# ---------------------------------------------------------------------------

def _linear_clamped_value(v0: float, rate: float, dt: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v0 + rate * dt))


def _ramp_toward(v0: float, target: float, rate_mag: float, dt: float) -> float:
    diff = target - v0
    max_move = rate_mag * max(0.0, dt)
    if abs(diff) <= max_move:
        return target
    return v0 + math.copysign(max_move, diff)


def _flow_at(flow0: float, pumps_on: bool, dt: float) -> float:
    target = 1.0 if pumps_on else float(LIVE_PUMP_NATCIRC_FRAC)
    tau = float(LIVE_PUMP_RESTART_TAU_S) if pumps_on else float(LIVE_PUMP_TRIP_TAU_S)
    if dt <= 0.0 or abs(flow0 - target) < 1e-12:
        return flow0
    return target + (flow0 - target) * math.exp(-dt / tau)


def _scram_rod_pct_at(
    t_s: float,
    t_scram_s: float,
    start_pct: float,
) -> float:
    dt = t_s - t_scram_s
    if dt <= 0.0:
        return start_pct
    if dt >= float(SCRAM_DROP_TIME_S):
        return 100.0
    return start_pct + (100.0 - start_pct) * _smootherstep(dt / float(SCRAM_DROP_TIME_S))


def _collect_breakpoints(state: LivePlantState, t0: float, t1: float) -> list[float]:
    """Compute exact driver slope-change & fast-transient breakpoints inside (t0, t1)."""
    pts: set[float] = {t0, t1}
    dt_total = t1 - t0

    def _add(t_bp: float) -> None:
        if t0 + 1e-6 < t_bp < t1 - 1e-6:
            pts.add(float(t_bp))

    # Load ramp arrival
    if abs(state.load_cmd_pct - state.load_actual_pct) > 1e-9:
        _add(t0 + abs(state.load_cmd_pct - state.load_actual_pct) / float(LIVE_LOAD_RAMP_PCT_PER_S))

    # Manual rod arrival
    if (not state.scrammed) and (not state.rod_auto):
        if abs(state.rod_cmd_pct - state.rod_actual_pct) > 1e-9:
            _add(t0 + abs(state.rod_cmd_pct - state.rod_actual_pct) / float(LIVE_ROD_RATE_PCT_PER_S))

    # SCRAM drop completion and decay-heat 1 s floor knee
    if state.scrammed and state.t_scram_s is not None:
        _add(state.t_scram_s + float(DECAY_HEAT_T_MIN_S))
        _add(state.t_scram_s + float(SCRAM_DROP_TIME_S))
        _add(state.t_scram_s + 10.0)

    # Boron boundary hit (0 or 2000 ppm)
    if (not state.scrammed) and state.boron_mode != "hold":
        b_rate = (
            -float(LIVE_BORON_RATE_PPM_PER_S)
            if state.boron_mode == "dilute"
            else float(LIVE_BORON_RATE_PPM_PER_S)
        )
        if b_rate < 0.0 and state.boron_ppm > float(LIVE_BORON_MIN_PPM):
            _add(t0 + (state.boron_ppm - float(LIVE_BORON_MIN_PPM)) / abs(b_rate))
        elif b_rate > 0.0 and state.boron_ppm < float(LIVE_BORON_MAX_PPM):
            _add(t0 + (float(LIVE_BORON_MAX_PPM) - state.boron_ppm) / b_rate)

    # Inventory 85% surrogate knee and 0%/100% bounds
    inv_rate = inventory_net_rate_per_s(
        leak_active=state.leak_active,
        charging_on=state.charging_on,
        si_on=state.si_on,
    )
    if abs(inv_rate) > 1e-12:
        knee = float(LIVE_INVENTORY_KNEE_FRAC)
        if inv_rate < 0.0 and state.inventory_frac > knee:
            _add(t0 + (state.inventory_frac - knee) / abs(inv_rate))
        elif inv_rate > 0.0 and state.inventory_frac < knee:
            _add(t0 + (knee - state.inventory_frac) / inv_rate)
        if inv_rate < 0.0 and state.inventory_frac > 0.0:
            _add(t0 + state.inventory_frac / abs(inv_rate))
        elif inv_rate > 0.0 and state.inventory_frac < 1.0:
            _add(t0 + (1.0 - state.inventory_frac) / inv_rate)

    # Active pump transient early resolution splits (first 30 s & 120 s)
    flow_target = 1.0 if state.pumps_on else float(LIVE_PUMP_NATCIRC_FRAC)
    if abs(state.flow_frac - flow_target) > 0.01 and dt_total > 15.0:
        _add(t0 + 15.0)
        if dt_total > 60.0:
            _add(t0 + 60.0)

    return sorted(pts)


def _chunk_max_step(
    state: LivePlantState,
    t_a: float,
    t_b: float,
    *,
    rod_moving_manual: bool,
    pump_transient: bool,
) -> float:
    """
    Choose an event/state-aware Radau max_step for chunk [t_a, t_b].

    Resolves sharp actuator ramps (2.2 s SCRAM, 5%/s rods, pump coastdown) and caps
    long segments at LIVE_MAX_STEP_LONG_S (60 s) for +1h vs +1m chunk invariance
    while keeping ordinary +1h advances well under 500 ms.
    """
    dt = t_b - t_a
    if state.scrammed and state.t_scram_s is not None:
        if t_a < state.t_scram_s + float(SCRAM_DROP_TIME_S) + 0.5:
            return min(0.15, max(0.02, dt / 10.0))
    if rod_moving_manual:
        return min(0.5, max(0.05, dt / 8.0))
    if pump_transient and dt <= 60.0:
        return min(1.0, max(0.1, dt / 12.0))
    return float(LIVE_MAX_STEP_LONG_S)


_LOG_SHIFT = 20.0  # w = ln(x) - _LOG_SHIFT keeps |w| >= 5 across all reachable n, C_i (avoids num_jac/scale underflow at w=0)


def _eval_log_kinetics_rhs(
    t: float,
    w_13: np.ndarray,
    *,
    rho_ext_func: Callable[[float], float],
    rho_bias: float,
    flow_frac_func: Callable[[float], float],
    boron_func: Callable[[float], float],
    decay_heat_func: Callable[[float], float],
    heatsink_frac_func: Callable[[float], float],
) -> tuple[np.ndarray, float]:
    """
    Exact change-of-variables RHS for canonical 13-state _pwr_rhs in shifted
    log-neutronics coordinates (w_0 = ln n - _LOG_SHIFT, w_i = ln C_i - _LOG_SHIFT).

    Preserves strict positivity of (n, C1..C6) across deep subcritical shutdown and
    later recriticality without modifying any equation or clamping any state variable.
    The constant shift keeps all log states strictly away from 0 across reachable
    powers so Radau's numerical Jacobian and error scaling stay well-conditioned.
    """
    u = float(w_13[IDX_N]) + _LOG_SHIFT
    v = np.asarray(w_13[IDX_C], dtype=float) + _LOG_SHIFT
    if (not math.isfinite(u)) or (not np.all(np.isfinite(v))):
        return np.full_like(w_13, np.nan, dtype=float), float("nan")
    if u > 50.0 or bool(np.any(v > 50.0)):
        # Signal Radau's Newton solver to reject oversized trial step and halve h.
        return np.full_like(w_13, np.nan, dtype=float), float("nan")

    s = max(u, float(np.max(v)))
    s_min = min(u, float(np.min(v)))
    if (s - s_min) > 600.0:
        # Unphysical trial spread in Newton iteration; reject step cleanly without 0/0.
        return np.full_like(w_13, np.nan, dtype=float), float("nan")

    if s > -500.0 and s_min > -650.0:
        n_val = math.exp(u)
        c_val = np.exp(v)
        y = np.array(w_13, dtype=float)
        y[IDX_N] = n_val
        y[IDX_C] = c_val
        dy = _pwr_rhs(
            t, y, rho_ext_func, rho_bias, flow_frac_func, boron_func, decay_heat_func, heatsink_frac_func
        )
        dz = np.array(dy, dtype=float)
        dz[IDX_N] = dy[IDX_N] / n_val
        dz[IDX_C] = dy[IDX_C] / c_val
        return dz, n_val

    # Deep shutdown (n < 1e-217): thermal/poison equations see zero power/flux;
    # homogeneous linear point-kinetics shifted by s avoids float64 underflow exactly.
    y_zero = np.array(w_13, dtype=float)
    y_zero[IDX_N] = 0.0
    y_zero[IDX_C] = 0.0
    dy_phys = _pwr_rhs(
        t, y_zero, rho_ext_func, rho_bias, flow_frac_func, boron_func, decay_heat_func, heatsink_frac_func
    )
    n_sc = math.exp(u - s)
    c_sc = np.exp(v - s)
    y_sc = np.array(w_13, dtype=float)
    y_sc[IDX_N] = n_sc
    y_sc[IDX_C] = c_sc
    dy_kin = _pwr_rhs(
        t, y_sc, rho_ext_func, rho_bias, flow_frac_func, boron_func, decay_heat_func, heatsink_frac_func
    )
    dz = np.array(dy_phys, dtype=float)
    dz[IDX_N] = dy_kin[IDX_N] / n_sc
    dz[IDX_C] = dy_kin[IDX_C] / c_sc
    return dz, 0.0


def _reconstruct_canonical_state(w_13: np.ndarray) -> np.ndarray:
    """Map shifted log-neutronics state w_13 back to canonical length-13 PWR state vector y."""
    y = np.array(w_13, dtype=float)
    u = float(w_13[IDX_N]) + _LOG_SHIFT
    v = np.asarray(w_13[IDX_C], dtype=float) + _LOG_SHIFT
    if u > 50.0 or bool(np.any(v > 50.0)):
        raise FloatingPointError("Neutronics state exceeded safe exponential bound.")
    y[IDX_N] = math.exp(u) if u > -700.0 else 0.0
    y[IDX_C] = np.where(v > -700.0, np.exp(np.maximum(v, -700.0)), 0.0)
    return y


def _validate_physical_state(yk: np.ndarray) -> None:
    """
    Validate physical invariants of a canonical 13-state sample without silent clamping.

    Raises RuntimeError on any non-finite value, negative concentration/power, or
    unphysical non-positive temperature so the solver freezes honestly.
    """
    if not np.all(np.isfinite(yk)):
        raise RuntimeError("Non-finite ODE sample encountered.")
    if float(yk[IDX_N]) < 0.0 or bool(np.any(yk[IDX_C] < 0.0)):
        raise RuntimeError("Unphysical negative neutron/precursor population.")
    if (
        float(yk[IDX_I]) < 0.0
        or float(yk[IDX_XE]) < 0.0
        or float(yk[IDX_PM]) < 0.0
        or float(yk[IDX_SM]) < 0.0
    ):
        raise RuntimeError("Unphysical negative fission-product poison concentration.")
    if float(yk[IDX_TFUEL]) <= 0.0 or float(yk[IDX_TCOOL]) <= 0.0:
        raise RuntimeError("Unphysical non-positive fuel or coolant temperature.")


def _pwr_rhs_live_auto(
    t: float,
    z_aug: np.ndarray,
    *,
    rho_bias: float,
    bias_pct: float,
    load_actual_func: Callable[[float], float],
    flow_frac_func: Callable[[float], float],
    boron_func: Callable[[float], float],
    decay_heat_func: Callable[[float], float],
    heatsink_frac_func: Callable[[float], float],
) -> np.ndarray:
    """
    Augmented 15-state RHS for Rod AUTO mode in log-neutronics coordinates:
    canonical 13-state _pwr_rhs plus PI integral state eps_I (idx 13) and
    rate-limited visible rod position (idx 14).

    No invisible external reactivity: rho_ext is strictly rod_worth_dk_k(rod_actual/100).
    Anti-windup clamps eps_I integration whenever commanded rods saturate at 0% or 100%.
    """
    z_13 = z_aug[:PWR_STATE_LEN]
    eps_I = float(z_aug[PWR_STATE_LEN])
    rod_actual_pct = float(z_aug[PWR_STATE_LEN + 1])

    u = float(z_13[IDX_N]) + _LOG_SHIFT
    if (not math.isfinite(u)) or u > 50.0:
        # Overflow-trial guard (Phase F): Radau Newton trials can propose an absurd log-power;
        # math.exp would raise OverflowError before the base RHS rejects it. Same rejection
        # rule as _eval_log_kinetics_rhs — NaN makes Radau halve the step. No physics change.
        return np.full(PWR_STATE_LEN + 2, np.nan, dtype=float)
    n = math.exp(u) if u > -700.0 else 0.0
    demand_frac = max(0.0, float(load_actual_func(t)) / 100.0)
    err = n - demand_frac  # positive => power too high => insert rods

    u_unsat = bias_pct + float(LIVE_AUTO_KP_PCT) * err + float(LIVE_AUTO_KI_PCT_PER_S) * eps_I
    rod_cmd_pct = max(0.0, min(100.0, u_unsat))

    # Conditional integration anti-windup
    if (u_unsat >= 100.0 and err > 0.0) or (u_unsat <= 0.0 and err < 0.0):
        d_eps_I = 0.0
    else:
        d_eps_I = err

    # Smooth C∞ 5%/s rate-limited actuator tracking visible commanded rods
    rod_clamped = max(0.0, min(100.0, rod_actual_pct))
    diff = rod_cmd_pct - rod_clamped
    slew = float(LIVE_ROD_RATE_PCT_PER_S) * math.tanh(diff / float(LIVE_AUTO_SLEW_SMOOTH_PCT))
    if (rod_actual_pct <= 0.0 and slew < 0.0) or (rod_actual_pct >= 100.0 and slew > 0.0):
        slew = 0.0

    rho_ext = rod_worth_dk_k(rod_clamped / 100.0)
    dz_base, _ = _eval_log_kinetics_rhs(
        t,
        z_13,
        rho_ext_func=lambda _t: rho_ext,
        rho_bias=rho_bias,
        flow_frac_func=flow_frac_func,
        boron_func=boron_func,
        decay_heat_func=decay_heat_func,
        heatsink_frac_func=heatsink_frac_func,
    )

    dz_aug = np.empty(PWR_STATE_LEN + 2)
    dz_aug[:PWR_STATE_LEN] = dz_base
    dz_aug[PWR_STATE_LEN] = d_eps_I
    dz_aug[PWR_STATE_LEN + 1] = slew
    return dz_aug


def _update_alarm_crossings(
    state: LivePlantState,
    *,
    t_s: float,
    flow_frac: float,
    inventory_frac: float,
    T_cool_C: float,
    rho_net_pcm: float,
) -> None:
    """Detect and log meaningful alarm crossings and clears without self-healing."""
    low_flow = flow_frac < float(LIVE_LOW_FLOW_ALARM_FRAC)
    if low_flow and not state.alarm_low_flow:
        _append_event(
            state,
            "alarm",
            "Low Flow",
            f"Primary flow dropped below {LIVE_LOW_FLOW_ALARM_FRAC * 100:.0f}% ({flow_frac * 100:.1f}%).",
            t_s=t_s,
            marker=False,
        )
    elif (not low_flow) and state.alarm_low_flow:
        _append_event(
            state,
            "clear",
            "Flow Normal",
            f"Primary flow recovered above {LIVE_LOW_FLOW_ALARM_FRAC * 100:.0f}% ({flow_frac * 100:.1f}%).",
            t_s=t_s,
            marker=False,
        )
    state.alarm_low_flow = low_flow

    low_inv = inventory_frac < float(LIVE_INVENTORY_KNEE_FRAC)
    if low_inv and not state.alarm_low_inventory:
        _append_event(
            state,
            "alarm",
            "Inv < 85%",
            f"Primary inventory crossed below 85% surrogate knee ({inventory_frac * 100:.1f}%).",
            t_s=t_s,
            marker=True,
        )
    elif (not low_inv) and state.alarm_low_inventory:
        _append_event(
            state,
            "clear",
            "Inv ≥ 85%",
            f"Primary inventory recovered to ≥85% ({inventory_frac * 100:.1f}%).",
            t_s=t_s,
            marker=True,
        )
    state.alarm_low_inventory = low_inv

    sat = T_cool_C >= float(SAT_TEMP_PRIMARY_C)
    if sat and not state.alarm_saturation:
        _append_event(
            state,
            "alarm",
            "T_cool ≥ T_sat",
            f"Coolant reached saturation ({T_cool_C:.1f} °C ≥ {SAT_TEMP_PRIMARY_C:.1f} °C) — out of single-phase envelope.",
            t_s=t_s,
            marker=True,
        )
    elif (not sat) and state.alarm_saturation:
        _append_event(
            state,
            "clear",
            "T_cool < T_sat",
            f"Coolant returned below saturation ({T_cool_C:.1f} °C < {SAT_TEMP_PRIMARY_C:.1f} °C).",
            t_s=t_s,
            marker=False,
        )
    state.alarm_saturation = sat

    prompt = (rho_net_pcm / 1e5) >= float(BETA_TOTAL)
    if prompt and not state.alarm_prompt_supercritical:
        _append_event(
            state,
            "alarm",
            "Prompt ≥ β",
            f"Prompt-supercritical crossing: ρ = {rho_net_pcm:+.0f} pcm ≥ β_eff ({BETA_TOTAL * 1e5:.1f} pcm).",
            t_s=t_s,
            marker=True,
        )
    elif (not prompt) and state.alarm_prompt_supercritical:
        _append_event(
            state,
            "clear",
            "ρ < β_eff",
            f"Reactivity returned below prompt-critical (ρ = {rho_net_pcm:+.0f} pcm).",
            t_s=t_s,
            marker=False,
        )
    state.alarm_prompt_supercritical = prompt


def _downsample_history(
    history: list[HistoryPoint],
    max_points: int = LIVE_HISTORY_MAX_POINTS,
) -> list[HistoryPoint]:
    """
    Cap history length to max_points while preserving endpoints and local peaks.

    Event markers are stored separately in LivePlantState.events and are never dropped.
    """
    n = len(history)
    if n <= max_points:
        return history
    # Keep first point, latest ~40% at full fidelity, and thin the older 60%.
    keep_recent = max(50, int(max_points * 0.4))
    older = history[:-keep_recent]
    recent = history[-keep_recent:]
    target_older = max(20, max_points - keep_recent)
    if len(older) <= target_older:
        return older + recent

    # Bucket older points and retain min/max power or coolant extrema per bucket.
    n_buckets = max(1, target_older // 2)
    edges = np.linspace(0, len(older), n_buckets + 1, dtype=int)
    kept_idx: set[int] = {0, len(older) - 1}
    for b in range(n_buckets):
        lo, hi = int(edges[b]), int(edges[b + 1])
        if hi <= lo:
            continue
        seg = older[lo:hi]
        idx_pmax = lo + max(range(len(seg)), key=lambda i: seg[i].total_power_pct)
        idx_tcmax = lo + max(range(len(seg)), key=lambda i: seg[i].T_cool_C)
        kept_idx.add(idx_pmax)
        kept_idx.add(idx_tcmax)
        if len(kept_idx) >= target_older:
            break

    thinned_older = [older[i] for i in sorted(kept_idx)]
    return thinned_older + recent


def advance_live_plant(state: LivePlantState, dt_s: float) -> bool:
    """
    Advance the PWR Live Plant state by dt_s [s] using event-aware Radau chunks.

    On solver failure or any non-finite value, freezes the last valid state cleanly,
    pauses playback, records an honest error message, and returns False without raising.

    Args:
        state: LivePlantState to advance in place
        dt_s:  simulated time increment [s]; must be > 0

    Returns:
        True if integration succeeded, False if frozen on failure or no-op.
    """
    dt = float(dt_s)
    if dt <= 0.0 or state.solver_failed:
        return False

    t_wall0 = time.perf_counter()
    t0 = float(state.t_s)
    t1 = t0 + dt
    breakpoints = _collect_breakpoints(state, t0, t1)

    # Work on local copies so failure leaves `state` completely untouched & frozen.
    y_cur = np.array(state.y, dtype=float)
    z_cur = np.array(state.y, dtype=float)
    z_cur[IDX_N] = float(state.log_n) - _LOG_SHIFT
    z_cur[IDX_C] = np.array(state.log_C, dtype=float) - _LOG_SHIFT
    load_cur = float(state.load_actual_pct)
    rod_actual_cur = float(state.rod_actual_pct)
    rod_cmd_cur = float(state.rod_cmd_pct)
    auto_int_cur = float(state.rod_auto_integral)
    auto_sat_cur = bool(state.rod_auto_saturated)
    boron_cur = float(state.boron_ppm)
    flow_cur = float(state.flow_frac)
    inv_cur = float(state.inventory_frac)
    new_points: list[HistoryPoint] = []
    alarm_samples: list[tuple[float, float, float, float, float]] = []

    inv_rate = inventory_net_rate_per_s(
        leak_active=state.leak_active,
        charging_on=state.charging_on,
        si_on=state.si_on,
    )
    boron_rate = 0.0
    if not state.scrammed:
        if state.boron_mode == "dilute":
            boron_rate = -float(LIVE_BORON_RATE_PPM_PER_S)
        elif state.boron_mode == "add":
            boron_rate = float(LIVE_BORON_RATE_PPM_PER_S)

    n_chunks = len(breakpoints) - 1
    pts_per_chunk = max(8, min(32, 64 // max(1, n_chunks)))

    try:
        for idx in range(n_chunks):
            ta = float(breakpoints[idx])
            tb = float(breakpoints[idx + 1])
            cdt = tb - ta
            if cdt <= 1e-12:
                continue

            # Snapshot chunk-start actuator values into pure closures over [ta, tb].
            load_a = load_cur
            rod_a = rod_actual_cur
            boron_a = boron_cur
            flow_a = flow_cur
            inv_a = inv_cur
            load_cmd = state.load_cmd_pct
            rod_cmd = rod_cmd_cur
            pumps_on = state.pumps_on
            scrammed = state.scrammed
            t_scram = state.t_scram_s
            scram_p0 = state.scram_pre_trip_power_W
            scram_r0 = state.scram_rod_start_pct

            def _load_fn(t: float, _la=load_a, _ta=ta, _lc=load_cmd) -> float:
                return _ramp_toward(_la, _lc, float(LIVE_LOAD_RAMP_PCT_PER_S), t - _ta)

            def _flow_fn(t: float, _fa=flow_a, _ta=ta, _po=pumps_on) -> float:
                return _flow_at(_fa, _po, t - _ta)

            def _boron_fn(t: float, _ba=boron_a, _ta=ta, _br=boron_rate) -> float:
                return _linear_clamped_value(
                    _ba, _br, t - _ta, float(LIVE_BORON_MIN_PPM), float(LIVE_BORON_MAX_PPM)
                )

            def _inv_fn(t: float, _ia=inv_a, _ta=ta, _ir=inv_rate) -> float:
                return _linear_clamped_value(_ia, _ir, t - _ta, 0.0, 1.0)

            def _decay_fn(t: float, _sc=scrammed, _ts=t_scram, _p0=scram_p0) -> float:
                if (not _sc) or _ts is None:
                    return 0.0
                dt_sc = t - _ts
                return 0.0 if dt_sc <= 0.0 else float(decay_heat_power(dt_sc, _p0))

            def _heatsink_fn(t: float, _lf=_load_fn, _if=_inv_fn) -> float:
                return effective_heatsink_frac(_lf(t), _if(t))

            t_eval = np.linspace(ta, tb, pts_per_chunk + 1)
            flow_target = 1.0 if pumps_on else float(LIVE_PUMP_NATCIRC_FRAC)
            pump_transient = abs(flow_a - flow_target) > 0.01

            if state.rod_auto and not scrammed:
                z_aug0 = np.concatenate([z_cur, [auto_int_cur, rod_a]])
                max_step = _chunk_max_step(
                    state, ta, tb, rod_moving_manual=False, pump_transient=pump_transient
                )
                sol = solve_ivp(
                    lambda t, zv: _pwr_rhs_live_auto(
                        t,
                        zv,
                        rho_bias=state.rho_bias,
                        bias_pct=state.rod_auto_bias_pct,
                        load_actual_func=_load_fn,
                        flow_frac_func=_flow_fn,
                        boron_func=_boron_fn,
                        decay_heat_func=_decay_fn,
                        heatsink_frac_func=_heatsink_fn,
                    ),
                    (ta, tb),
                    z_aug0,
                    method=ODE_METHOD,
                    rtol=ODE_RTOL,
                    atol=ODE_ATOL,
                    t_eval=t_eval,
                    max_step=max_step,
                )
                if (not sol.success) or (not np.all(np.isfinite(sol.y))):
                    raise RuntimeError(f"AUTO Radau failure: {getattr(sol, 'message', 'non-finite')}")
                z_samples = sol.y[:PWR_STATE_LEN, :]
                rod_samples = np.clip(sol.y[PWR_STATE_LEN + 1, :], 0.0, 100.0)
                auto_int_cur = float(sol.y[PWR_STATE_LEN, -1])
                rod_actual_cur = float(rod_samples[-1])
                # Compute visible commanded rod position & saturation status at chunk end
                y_end_tmp = _reconstruct_canonical_state(z_samples[:, -1])
                n_end = float(y_end_tmp[IDX_N])
                dem_end = max(0.0, _load_fn(tb) / 100.0)
                err_end = n_end - dem_end
                u_end = (
                    state.rod_auto_bias_pct
                    + float(LIVE_AUTO_KP_PCT) * err_end
                    + float(LIVE_AUTO_KI_PCT_PER_S) * auto_int_cur
                )
                rod_cmd_cur = max(0.0, min(100.0, u_end))
                auto_sat_cur = (u_end <= 0.0 and err_end < -2e-3) or (
                    u_end >= 100.0 and err_end > 2e-3
                )
            else:
                if scrammed and t_scram is not None:
                    def _rod_pct_fn(t: float, _ts=t_scram, _r0=scram_r0) -> float:
                        return _scram_rod_pct_at(t, _ts, _r0)
                    rod_moving_manual = False
                else:
                    def _rod_pct_fn(t: float, _ra=rod_a, _ta=ta, _rc=rod_cmd) -> float:
                        return _ramp_toward(_ra, _rc, float(LIVE_ROD_RATE_PCT_PER_S), t - _ta)
                    rod_moving_manual = abs(rod_cmd - rod_a) > 1e-6

                def _rho_ext_fn(t: float, _rf=_rod_pct_fn) -> float:
                    return rod_worth_dk_k(_rf(t) / 100.0)

                max_step = _chunk_max_step(
                    state,
                    ta,
                    tb,
                    rod_moving_manual=rod_moving_manual,
                    pump_transient=pump_transient,
                )
                sol = solve_ivp(
                    lambda t, zv: _eval_log_kinetics_rhs(
                        t,
                        zv,
                        rho_ext_func=_rho_ext_fn,
                        rho_bias=state.rho_bias,
                        flow_frac_func=_flow_fn,
                        boron_func=_boron_fn,
                        decay_heat_func=_decay_fn,
                        heatsink_frac_func=_heatsink_fn,
                    )[0],
                    (ta, tb),
                    z_cur,
                    method=ODE_METHOD,
                    rtol=ODE_RTOL,
                    atol=ODE_ATOL,
                    t_eval=t_eval,
                    max_step=max_step,
                )
                if (not sol.success) or (not np.all(np.isfinite(sol.y))):
                    raise RuntimeError(f"Radau failure: {getattr(sol, 'message', 'non-finite')}")
                z_samples = sol.y
                rod_samples = np.array([_rod_pct_fn(float(ts)) for ts in sol.t], dtype=float)
                rod_actual_cur = float(rod_samples[-1])

            # Extract & validate chunk samples (skip index 0 to avoid duplicate timestamps)
            y_last = y_cur
            for k in range(1, len(sol.t)):
                tk = float(sol.t[k])
                yk = _reconstruct_canonical_state(z_samples[:, k])
                _validate_physical_state(yk)
                y_last = yk
                r_pct = float(rod_samples[k])
                b_k = _boron_fn(tk)
                f_k = _flow_fn(tk)
                inv_k = _inv_fn(tk)
                l_k = _load_fn(tk)
                dec_k = _decay_fn(tk)
                comps_k = reactivity_from_state(
                    yk,
                    B_ppm=b_k,
                    rho_ext=rod_worth_dk_k(r_pct / 100.0),
                    rho_bias=state.rho_bias,
                )
                rho_pcm_k = float(comps_k["total"]) * 1e5
                if not math.isfinite(rho_pcm_k):
                    raise RuntimeError("Non-finite reactivity encountered.")
                new_points.append(
                    _make_history_point(
                        tk,
                        yk,
                        decay_W=dec_k,
                        load_actual_pct=l_k,
                        load_cmd_pct=load_cmd,
                        rho_net_pcm=rho_pcm_k,
                        flow_frac=f_k,
                        inventory_frac=inv_k,
                        rod_actual_pct=r_pct,
                        boron_ppm=b_k,
                    )
                )
                alarm_samples.append((tk, f_k, inv_k, float(yk[IDX_TCOOL]), rho_pcm_k))

            z_cur = np.array(z_samples[:, -1], dtype=float)
            y_cur = np.array(y_last, dtype=float)
            load_cur = _load_fn(tb)
            boron_cur = _boron_fn(tb)
            flow_cur = _flow_fn(tb)
            inv_cur = _inv_fn(tb)

    except Exception as exc:  # noqa: BLE001 — freeze cleanly, never crash UI
        _LOG.exception("PWR Live Plant integration failed at t=%.2fs", state.t_s)
        _ = exc
        state.running = False
        state.solver_failed = True
        state.solver_error_msg = LIVE_SOLVER_FAILURE_MSG
        state.last_advance_ms = (time.perf_counter() - t_wall0) * 1000.0
        _append_event(
            state,
            "alarm",
            "Solver Frozen",
            "Integration failed or produced non-finite state; last valid state preserved.",
            marker=True,
        )
        return False

    # Commit validated end state atomically
    state.t_s = t1
    state.y = y_cur
    state.log_n = float(z_cur[IDX_N]) + _LOG_SHIFT
    state.log_C = np.array(z_cur[IDX_C], dtype=float) + _LOG_SHIFT
    state.load_actual_pct = load_cur
    state.rod_actual_pct = rod_actual_cur
    state.rod_cmd_pct = rod_cmd_cur
    state.rod_auto_integral = auto_int_cur
    state.rod_auto_saturated = auto_sat_cur
    state.boron_ppm = boron_cur
    state.flow_frac = flow_cur
    state.inventory_frac = inv_cur

    for tk, fk, ik, tck, rk in alarm_samples:
        _update_alarm_crossings(
            state,
            t_s=tk,
            flow_frac=fk,
            inventory_frac=ik,
            T_cool_C=tck,
            rho_net_pcm=rk,
        )

    state.history.extend(new_points)
    if len(state.history) > int(LIVE_HISTORY_MAX_POINTS):
        state.history = _downsample_history(state.history, int(LIVE_HISTORY_MAX_POINTS))

    state.last_advance_ms = (time.perf_counter() - t_wall0) * 1000.0
    return True
