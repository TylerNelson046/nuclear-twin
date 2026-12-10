"""Helion FRC simulation orchestrator — Modes A, B, and C.

FaithfulHelionSpec.md Phase 10+: UI → Orchestrator → Physics data flow only.
Accepts validated slider parameters, builds B_w(t) drivers, calls physics
entry points (Radau), and exposes trajectories plus per-phase event narration.
No physics math lives here.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Mapping

import h5py
import numpy as np
from numpy.typing import NDArray

import config as cfg
from ui.helion_modes import (
    POLARIS,
    ModeProfile,
    effective_constants,
    effective_levers,
    validate_against_profile,
)
from physics.helion.params import LifetimeParams, MultiPulseParams, SinglePulseParams
from physics.helion.presets import DriverShape, ScenarioPreset, get_preset
from physics.helion.gain import compute_cycle_energy_budget, compute_dual_gain
from physics.helion.lifetime import LifetimeRunResult, run_lifetime
from physics.helion.multi_pulse import MultiPulseResult, run_n_pulses
from physics.helion.single_pulse import (
    COLLAPSED_PHASE_LABELS,
    PHYSICAL_PHASE_TERMS,
    PulsePhaseId,
    PulseSchedule,
    compute_energy_ledger,
    initial_state,
    pulse_power_traces,
    run_single_pulse,
)
from physics.helion.timescales import evaluate_pulse_timescales


class HelionRunMode(str, Enum):
    """Operating mode selector."""

    SINGLE_PULSE = "single_pulse"
    MULTI_PULSE = "multi_pulse"
    LIFETIME = "lifetime"


def nominal_single_pulse_params() -> SinglePulseParams:
    """Nominal design-point slider bundle (alias for ``nominal`` preset)."""
    return get_preset("nominal").params


def _enforce_profile(
    params: SinglePulseParams,
    profile: ModeProfile,
) -> tuple[str, ...]:
    """Profile-keyed §2b envelope guardrail at the orchestrator boundary.

    Polaris (faithful): strict — an out-of-envelope value raises EnvelopeViolation,
    so a run fed out-of-range sliders programmatically is rejected, never silently
    accepted. Experimental: lenient — beyond-envelope values are returned as
    warnings for the UI to surface, not errors.

    Returns:
        tuple of "beyond published envelope" warning strings (empty for an
        in-envelope Polaris run).
    """
    strict = not profile.is_experimental
    return tuple(validate_against_profile(profile, params, strict=strict))


def build_pulse_schedule(
    params: SinglePulseParams,
    preset: ScenarioPreset | None = None,
) -> PulseSchedule:
    """Map validated sliders to the piecewise-linear B_w(t) driver schedule."""
    t_quench: float | None = None
    t_quench_ramp = 0.0
    if preset is not None and preset.driver_shape == DriverShape.MAGNET_QUENCH:
        t_quench = cfg.HELION_T_COMPRESS * cfg.HELION_QUENCH_FRAC_COMPRESS
        t_quench_ramp = cfg.HELION_QUENCH_RAMP_S
    return PulseSchedule(
        B_w_0=cfg.HELION_B_W_0,
        B_w_peak=params.magnet_strength,
        B_w_final=cfg.HELION_B_W_0,
        t_compress=cfg.HELION_T_COMPRESS,
        t_hold=params.compression_hold,
        t_expand=cfg.HELION_T_EXPAND,
        t_quench=t_quench,
        t_quench_ramp=t_quench_ramp,
    )


def build_initial_state_vector(
    params: SinglePulseParams,
    r_w: float = cfg.HELION_R_W,
    T_preheat_keV: float = cfg.HELION_T_PREHEAT,
) -> NDArray[np.float64]:
    """Invoke physics initial-state builder from §2b driver inputs.

    ``r_w`` and ``T_preheat_keV`` are §2d constants supplied by the active
    ModeProfile (locked under Polaris; exposable under Experimental). They default
    to the locked config values so existing callers are unchanged.
    """
    return initial_state(
        B_w_0=cfg.HELION_B_W_0,
        r_s_0=cfg.HELION_R_S_0,
        elongation=cfg.HELION_ELONGATION,
        v_merge=params.pulse_speed,
        f_merge=params.pulse_offset,
        fill_density=params.fill_density,
        r_w=r_w,
        T_preheat_keV=T_preheat_keV,
    )


@dataclass(frozen=True)
class PhaseEvent:
    """Per-phase narration entry for UI timeline."""

    phase_id: str
    label: str
    t_start_s: float
    t_end_s: float
    role: str
    driver: str
    active_equations: tuple[str, ...] = ()
    collapsed: bool = False


def build_phase_narration(schedule: PulseSchedule) -> tuple[PhaseEvent, ...]:
    """Emit per-phase event narration for all §4 phases (physical + collapsed)."""
    events: list[PhaseEvent] = []

    for collapsed in COLLAPSED_PHASE_LABELS:
        events.append(
            PhaseEvent(
                phase_id=collapsed.name,
                label=collapsed.name.replace("_", " ").title(),
                t_start_s=0.0,
                t_end_s=0.0,
                role=collapsed.role,
                driver=f"collapsed → {collapsed.collapsed_into}",
                active_equations=(),
                collapsed=True,
            )
        )

    physical_windows: list[tuple[PulsePhaseId, float, float]] = []
    t0 = 0.0
    if schedule.t_compress > 0.0:
        physical_windows.append((PulsePhaseId.COMPRESSION, t0, schedule.t_compress))
        t0 = schedule.t_compress
    if schedule.t_hold > 0.0 or schedule.has_quench:
        physical_windows.append(
            (PulsePhaseId.BURN, t0, schedule.t_burn_end),
        )
        t0 = schedule.t_expand_start
    if schedule.t_expand > 0.0:
        physical_windows.append((PulsePhaseId.EXPANSION, t0, schedule.t_end))

    for phase_id, t_start, t_end in physical_windows:
        meta = PHYSICAL_PHASE_TERMS[phase_id]
        events.append(
            PhaseEvent(
                phase_id=phase_id.value,
                label=phase_id.value.title(),
                t_start_s=t_start,
                t_end_s=t_end,
                role=str(meta.get("sets", "")),
                driver=str(meta.get("driver", "")),
                active_equations=tuple(meta.get("active_H", ())),
                collapsed=False,
            )
        )

    events.append(
        PhaseEvent(
            phase_id="recovery",
            label="Recovery",
            t_start_s=schedule.t_end,
            t_end_s=schedule.t_end,
            role=COLLAPSED_PHASE_LABELS[-1].role,
            driver=f"collapsed → {COLLAPSED_PHASE_LABELS[-1].collapsed_into}",
            active_equations=(),
            collapsed=True,
        )
    )
    return tuple(events)


@dataclass
class SinglePulseRunResult:
    """Mode A run bundle exposed to the UI layer."""

    mode: HelionRunMode
    params: SinglePulseParams
    schedule: PulseSchedule
    y0: NDArray[np.float64]
    t: NDArray[np.float64]
    y: NDArray[np.float64]
    phase_events: tuple[PhaseEvent, ...] = field(default_factory=tuple)
    energy_ledger: Any | None = None
    success: bool = True
    message: str = "ok"
    preset_key: str | None = None
    envelope_warnings: tuple[str, ...] = field(default_factory=tuple)
    # Resolved §2d constants {r_w, E_cap, eta_DEC, T_preheat} this run computed on.
    # r_w / T_preheat shaped the trajectory; E_cap / eta_DEC feed Q_eng downstream.
    constants: dict[str, float] = field(default_factory=dict)
    # Resolved §3.2 levers {eta_recover, f_rep, ti_te_ratio, breeding_enabled, eta_circuit}.
    # eta_recover (L1) feeds the [H-15] recovery term in cycle_budget_for; eta_circuit
    # feeds the vacuum-field round-trip term (Exploration only, pinned 0 Faithful);
    # f_rep (L2) feeds average-power accounting only — never per-pulse Q_eng.
    levers: dict[str, float] = field(default_factory=dict)
    # §2c derived timescale diagnostics (τ_ei, τ_E, τ_burn, τ_pulse/τ_ei) — the
    # equipartition-vs-pulse "horse race"; emitted on every Mode A run.
    timescales: Any | None = None
    # Per-sample diagnostic traces (T_i, T_e, T_i/T_e, P_ei, P_fus + charged/neutron
    # split, cumulative E_fus); derived from the trajectory, emitted every run.
    traces: Any | None = None
    # §4/[H-9] T_i–T_e closure selector this run integrated under (single_pulse.py
    # TIE_TE_MODES). None = legacy passthrough; "seeded" = classical from merge-seed;
    # "held" = explicit §7 sustainment assumption. Recorded for narration/audit only —
    # it shaped the trajectory, never the gain seam (compute_dual_gain ignores it).
    tie_te_mode: str | None = None
    # [H-11] τ_E burn-window clamp bookkeeping (FaithfulHelionSpec.md §2b). The
    # integrated schedule.t_hold is min(t_hold_requested_s, tau_E_clamp_s).
    t_hold_requested_s: float | None = None
    tau_E_clamp_s: float | None = None
    t_hold_clamped: bool = False

    @property
    def t_end_s(self) -> float:
        return float(self.schedule.t_end)


@dataclass
class MultiPulseRunResult:
    """Mode B run bundle exposed to the UI layer."""

    mode: HelionRunMode
    params: MultiPulseParams
    schedule: PulseSchedule
    y0: NDArray[np.float64]
    multi: MultiPulseResult
    single_reference: SinglePulseRunResult
    success: bool = True
    message: str = "ok"


@dataclass
class LifetimeRunBundle:
    """Mode C run bundle exposed to the UI layer."""

    mode: HelionRunMode
    params: LifetimeParams
    lifetime: LifetimeRunResult
    reference_pulse: SinglePulseRunResult
    success: bool = True
    message: str = "ok"


def run_mode_b(
    params: MultiPulseParams | None = None,
    profile: ModeProfile = POLARIS,
) -> MultiPulseRunResult:
    """Execute Mode B — N identical pulses with energy / cycle accumulation [H-15]."""
    mp = params or MultiPulseParams()
    p = mp.pulse
    _enforce_profile(p, profile)
    schedule = build_pulse_schedule(p)
    y0 = build_initial_state_vector(p)
    n_points = min(p.n_points, 300)
    multi = run_n_pulses(
        mp.n_pulses,
        mp.f_rep,
        y0,
        schedule,
        n_points=n_points,
    )
    single_ref = run_mode_a(p.model_copy(update={"n_points": n_points}), profile=profile)
    return MultiPulseRunResult(
        mode=HelionRunMode.MULTI_PULSE,
        params=mp,
        schedule=schedule,
        y0=y0,
        multi=multi,
        single_reference=single_ref,
    )


def run_mode_c(
    params: LifetimeParams | None = None,
    profile: ModeProfile = POLARIS,
    lever_overrides: Mapping[str, float] | None = None,
) -> LifetimeRunBundle:
    """Execute Mode C — quasi-static core lifetime with [H-14] breeding + T decay."""
    from ui.helion_modes import effective_levers

    lp = params or LifetimeParams()
    _enforce_profile(lp.pulse, profile)
    levers = effective_levers(profile, lever_overrides)
    breeding_enabled = bool(levers["breeding_enabled"])
    from solvers.helion_zoom import derive_burn_template

    template = derive_burn_template(
        lp.pulse, lp.f_rep, n_points=min(lp.pulse.n_points, 200),
    )
    lifetime = run_lifetime(
        lp.t_years,
        lp.f_rep,
        burn_template=template,
        n_points=lp.n_points,
        breeding_enabled=breeding_enabled,
    )
    ref_pulse = run_mode_a(lp.pulse, profile=profile)
    return LifetimeRunBundle(
        mode=HelionRunMode.LIFETIME,
        params=lp,
        lifetime=lifetime,
        reference_pulse=ref_pulse,
    )


def run_mode_a(
    params: SinglePulseParams | None = None,
    preset: ScenarioPreset | None = None,
    profile: ModeProfile = POLARIS,
    constant_overrides: Mapping[str, float] | None = None,
    lever_overrides: Mapping[str, float] | None = None,
    tie_te_mode: str | None = None,
) -> SinglePulseRunResult:
    """Execute one Mode A single-pulse simulation end to end.

    ``profile`` (+ optional ``constant_overrides``, e.g. live Mode-2 constant
    sliders) resolves the §2d constants the engine computes on. r_w / T_preheat
    shape the trajectory; E_cap / eta_DEC are stored for the Q_eng budget
    (see :func:`cycle_budget_for`).

    ``lever_overrides`` resolves the §3.2 Exploration levers (HelionTwoModeSpec.md).
    Only eta_recover (L1) affects the single-pulse Q_eng — via the [H-15] recovery
    term in :func:`cycle_budget_for`. f_rep (L2) is carried but never touches the
    trajectory or per-pulse Q_eng; it amortizes average power downstream. With every
    lever at its Faithful default the run is identical to a no-lever run (the gate).

    ``tie_te_mode`` (single_pulse.py ``TIE_TE_MODES``) selects the §4/[H-9] T_i–T_e
    closure as an engine parameter — it is NOT a forked codepath. Default None preserves
    today's behavior exactly. "seeded" forces the classical merge-seeded evolution (== a
    Faithful run when the L3 dial is inert); "held" pins the contested ratio as the §7
    named assumption. It shapes only the trajectory, never :func:`dual_gain_for`.
    """
    if preset is not None:
        p = preset.params
    else:
        p = params or nominal_single_pulse_params()
    warnings = _enforce_profile(p, profile)
    consts = effective_constants(profile, constant_overrides)
    levers = effective_levers(profile, lever_overrides)
    schedule = build_pulse_schedule(p, preset=preset)
    y0 = build_initial_state_vector(
        p, r_w=consts["r_w"], T_preheat_keV=consts["T_preheat"],
    )
    sol = run_single_pulse(
        y0, schedule, r_w=consts["r_w"], n_points=p.n_points,
        ti_te_ratio_override=levers["ti_te_ratio"],  # L3 [H-9] override (inactive at floor)
        tie_te_mode=tie_te_mode,                      # §4/[H-9] closure selector (None=legacy)
    )
    # [H-11] Adopt the τ_E-clamped burn window the integrator actually used, so every
    # downstream consumer (ledger, narration, timescales, traces, result.schedule)
    # matches the integrated trajectory's phase map.
    t_hold_requested_s = float(getattr(sol, "t_hold_requested", schedule.t_hold))
    tau_E_clamp_s = float(getattr(sol, "tau_E_clamp", float("nan")))
    t_hold_clamped = bool(getattr(sol, "t_hold_clamped", False))
    schedule = getattr(sol, "schedule", schedule)
    ledger = compute_energy_ledger(sol, schedule, r_w=consts["r_w"], y0=y0)
    events = build_phase_narration(schedule)
    timescales = evaluate_pulse_timescales(
        np.asarray(sol.t, dtype=np.float64),
        np.asarray(sol.y, dtype=np.float64),
        schedule,
        r_w=consts["r_w"],
    )
    traces = pulse_power_traces(sol, schedule, r_w=consts["r_w"], y0=y0)
    return SinglePulseRunResult(
        mode=HelionRunMode.SINGLE_PULSE,
        params=p,
        schedule=schedule,
        y0=y0,
        t=np.asarray(sol.t, dtype=np.float64),
        y=np.asarray(sol.y, dtype=np.float64),
        phase_events=events,
        energy_ledger=ledger,
        success=bool(sol.success),
        message=str(sol.message),
        preset_key=preset.key if preset is not None else None,
        envelope_warnings=warnings,
        constants=consts,
        levers=levers,
        timescales=timescales,
        traces=traces,
        tie_te_mode=tie_te_mode,
        t_hold_requested_s=t_hold_requested_s,
        tau_E_clamp_s=tau_E_clamp_s,
        t_hold_clamped=t_hold_clamped,
    )


def cycle_budget_for(result: SinglePulseRunResult):
    """[H-15] Q_eng / Q_sci budget computed on the run's own §2d constants.

    Uses the E_cap, eta_DEC, and r_w the trajectory was produced with, so the
    headline gain is consistent with the profile (locked Polaris values, or the
    Experimental constant-slider overrides). The single seam the UI and the
    ghost-marker sweep both call — neither re-reads cfg defaults.

    L1 eta_recover (the §3.2 recovery lever) rides this same seam into the single
    [H-15] recovery term. At its Faithful default the dial DEFERS to the run's device
    eta_DEC (passing None) — so it neither changes a Faithful run nor shadows an
    Experimental eta_DEC sweep. A moved L1 dial overrides eta_DEC as the single
    recovery factor (no 0.9×0.9 stack; HelionTwoModeSpec.md §4.2 #2).
    """
    c = result.constants or effective_constants(POLARIS)
    eta_recover = (result.levers or {}).get("eta_recover")
    if eta_recover is not None and float(eta_recover) == float(cfg.ETA_RECOVER_DEFAULT):
        eta_recover = None  # un-moved dial → defer to device eta_DEC
    eta_circuit = float((result.levers or {}).get("eta_circuit", cfg.ETA_CIRCUIT_DEFAULT))
    return compute_cycle_energy_budget(
        result, result.schedule,
        r_w=c["r_w"], y0=result.y0,
        E_cap=c["E_cap"], eta_DEC=c["eta_DEC"],
        eta_recover=eta_recover,
        eta_circuit=eta_circuit,
    )


def dual_gain_for(
    result: SinglePulseRunResult,
    *,
    f_rep: float | None = None,
    parasitic_active: bool = False,
    P_parasitic: float | None = None,
):
    """[H-15] Two-channel wall-plug gain for a run — the dual-channel mirror of
    :func:`cycle_budget_for` (HelionTwoModeSpec.md §3.4).

    Builds the [H-15] budget on the run's own §2d constants (via ``cycle_budget_for``)
    then derives the non-overlapping recovery channels with
    :func:`physics.helion.gain.compute_dual_gain`. The dual-gain seam reads ONLY the
    trajectory-derived budget and config — it never branches on ``result.tie_te_mode``
    (single-engine gate). ``parasitic_active`` defaults False (single-pulse / Polaris:
    Q_eng_system inactive = 0); multi/lifetime callers pass True with an ``f_rep``.
    """
    budget = cycle_budget_for(result)
    return compute_dual_gain(
        budget,
        f_rep=f_rep,
        parasitic_active=parasitic_active,
        P_parasitic=P_parasitic,
    )


def run_preset(key: str) -> SinglePulseRunResult:
    """Run a named scenario preset end to end."""
    return run_mode_a(preset=get_preset(key))


def _phase_events_to_json(events: tuple[PhaseEvent, ...]) -> str:
    payload = [
        {
            "phase_id": e.phase_id,
            "label": e.label,
            "t_start_s": e.t_start_s,
            "t_end_s": e.t_end_s,
            "role": e.role,
            "driver": e.driver,
            "active_equations": list(e.active_equations),
            "collapsed": e.collapsed,
        }
        for e in events
    ]
    return json.dumps(payload)


def _phase_events_from_json(raw: str) -> tuple[PhaseEvent, ...]:
    payload = json.loads(raw)
    return tuple(
        PhaseEvent(
            phase_id=item["phase_id"],
            label=item["label"],
            t_start_s=float(item["t_start_s"]),
            t_end_s=float(item["t_end_s"]),
            role=item["role"],
            driver=item["driver"],
            active_equations=tuple(item.get("active_equations", ())),
            collapsed=bool(item.get("collapsed", False)),
        )
        for item in payload
    )


def save_run_hdf5(result: SinglePulseRunResult, path: str | Path) -> Path:
    """Persist a Mode A run to HDF5 (trajectory, params, phase narration)."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    p = result.params
    with h5py.File(out, "w") as f:
        f.attrs["mode"] = result.mode.value
        f.attrs["success"] = int(result.success)
        f.attrs["message"] = result.message
        f.attrs["created_utc"] = datetime.now(timezone.utc).isoformat()
        if result.preset_key is not None:
            f.attrs["preset_key"] = result.preset_key
        f.create_dataset("t", data=result.t, compression="gzip")
        f.create_dataset("y", data=result.y, compression="gzip")
        f.create_dataset("y0", data=result.y0, compression="gzip")
        grp = f.create_group("params")
        grp.attrs["fill_density"] = p.fill_density
        grp.attrs["magnet_strength"] = p.magnet_strength
        grp.attrs["pulse_speed"] = p.pulse_speed
        grp.attrs["pulse_offset"] = p.pulse_offset
        grp.attrs["compression_hold"] = p.compression_hold
        grp.attrs["n_points"] = p.n_points
        sched = f.create_group("schedule")
        sched.attrs["B_w_0"] = result.schedule.B_w_0
        sched.attrs["B_w_peak"] = result.schedule.B_w_peak
        sched.attrs["B_w_final"] = result.schedule.B_w_final
        sched.attrs["t_compress"] = result.schedule.t_compress
        sched.attrs["t_hold"] = result.schedule.t_hold
        sched.attrs["t_expand"] = result.schedule.t_expand
        if result.schedule.t_quench is not None:
            sched.attrs["t_quench"] = result.schedule.t_quench
            sched.attrs["t_quench_ramp"] = result.schedule.t_quench_ramp
        f.attrs["phase_events_json"] = _phase_events_to_json(result.phase_events)
        if result.energy_ledger is not None:
            led = f.create_group("energy_ledger")
            for key in (
                "W_comp_in", "W_comp_out", "E_fus", "E_brem",
                "E_trans_i", "E_trans_e", "E_ei_net_to_e",
                "delta_U_i", "delta_U_e", "residual", "relative_residual",
            ):
                led.attrs[key] = float(getattr(result.energy_ledger, key))
    return out


def load_run_hdf5(path: str | Path) -> SinglePulseRunResult:
    """Load a Mode A run previously saved with :func:`save_run_hdf5`."""
    src = Path(path)
    with h5py.File(src, "r") as f:
        params = SinglePulseParams(
            fill_density=float(f["params"].attrs["fill_density"]),
            magnet_strength=float(f["params"].attrs["magnet_strength"]),
            pulse_speed=float(f["params"].attrs["pulse_speed"]),
            pulse_offset=float(f["params"].attrs["pulse_offset"]),
            compression_hold=float(f["params"].attrs["compression_hold"]),
            n_points=int(f["params"].attrs["n_points"]),
        )
        schedule = PulseSchedule(
            B_w_0=float(f["schedule"].attrs["B_w_0"]),
            B_w_peak=float(f["schedule"].attrs["B_w_peak"]),
            B_w_final=float(f["schedule"].attrs["B_w_final"]),
            t_compress=float(f["schedule"].attrs["t_compress"]),
            t_hold=float(f["schedule"].attrs["t_hold"]),
            t_expand=float(f["schedule"].attrs["t_expand"]),
            t_quench=float(f["schedule"].attrs["t_quench"]) if "t_quench" in f["schedule"].attrs else None,
            t_quench_ramp=float(f["schedule"].attrs.get("t_quench_ramp", 0.0)),
        )
        t = np.asarray(f["t"][:], dtype=np.float64)
        y = np.asarray(f["y"][:], dtype=np.float64)
        y0 = np.asarray(f["y0"][:], dtype=np.float64)
        events = _phase_events_from_json(f.attrs["phase_events_json"])
        mode = HelionRunMode(str(f.attrs.get("mode", HelionRunMode.SINGLE_PULSE.value)))
        success = bool(int(f.attrs.get("success", 1)))
        message = str(f.attrs.get("message", "loaded"))
        preset_key = str(f.attrs["preset_key"]) if "preset_key" in f.attrs else None
        ledger = None
        if "energy_ledger" in f:
            led_grp = f["energy_ledger"]
            from physics.helion.single_pulse import EnergyLedger

            ledger = EnergyLedger(
                W_comp_in=float(led_grp.attrs["W_comp_in"]),
                W_comp_out=float(led_grp.attrs["W_comp_out"]),
                E_fus=float(led_grp.attrs["E_fus"]),
                E_brem=float(led_grp.attrs["E_brem"]),
                E_trans_i=float(led_grp.attrs["E_trans_i"]),
                E_trans_e=float(led_grp.attrs["E_trans_e"]),
                E_ei_net_to_e=float(led_grp.attrs["E_ei_net_to_e"]),
                delta_U_i=float(led_grp.attrs["delta_U_i"]),
                delta_U_e=float(led_grp.attrs["delta_U_e"]),
                residual=float(led_grp.attrs["residual"]),
                relative_residual=float(led_grp.attrs["relative_residual"]),
            )
    return SinglePulseRunResult(
        mode=mode,
        params=params,
        schedule=schedule,
        y0=y0,
        t=t,
        y=y,
        phase_events=events,
        energy_ledger=ledger,
        success=success,
        message=message,
        preset_key=preset_key,
    )


def run_simulation(
    mode: HelionRunMode,
    params: SinglePulseParams | None = None,
    preset_key: str | None = None,
    multi_params: MultiPulseParams | None = None,
    lifetime_params: LifetimeParams | None = None,
    profile: ModeProfile = POLARIS,
) -> SinglePulseRunResult | MultiPulseRunResult | LifetimeRunBundle:
    """Top-level orchestrator entry — dispatches by operating mode.

    ``profile`` selects the fidelity guardrail (default POLARIS, strict). Presets
    are Polaris-class by construction, so ``run_preset`` keeps the default.
    """
    if mode == HelionRunMode.SINGLE_PULSE:
        if preset_key is not None:
            return run_preset(preset_key)
        return run_mode_a(params, profile=profile)
    if mode == HelionRunMode.MULTI_PULSE:
        return run_mode_b(multi_params, profile=profile)
    if mode == HelionRunMode.LIFETIME:
        return run_mode_c(lifetime_params, profile=profile)
    raise NotImplementedError(f"Mode {mode!r} is not wired")
