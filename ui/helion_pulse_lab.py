# ui/helion_pulse_lab.py — Helion two-mode Pulse Lab (Phase G.5).
#
# Mode 1 "Run the pulse": Lackner / 0D player — no lever sliders.
# Mode 2 "What would it take": five exploration dials (two ODE multipliers +
# three accounting levers). Defaults at multipliers 1.0 stay bit-identical to
# Phase G Faithful. T_i/T_e is never a user input.

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable

import numpy as np
import plotly.graph_objects as go
import streamlit as st
from numpy.typing import NDArray
from scipy.optimize import brentq

import config as cfg
from physics.helion.gain import (
    compute_cycle_energy_budget,
    integrate_stage_energy_series,
    recovered_energy_series,
)
from physics.helion.params import SinglePulseParams
from physics.helion.single_pulse import PulsePhaseId
from sim_runner import (
    SinglePulseRunResult,
    cycle_budget_for,
    run_mode_a,
)
from solvers.helion_modes import POLARIS, effective_constants
from ui.helion_gap import NET_POWER_Q_ENG, GapReadout, e_cap_requirement, eta_dec_requirement
from ui.helion_lever_cards import ETA_RECOVER_CEILING, ETA_RECOVER_DEFAULT
from ui.helion_recovery_sweep import q_eng_at_recovery
from ui.kpi_card import CardKind, KPICard, make_informational_card, render_kpi_grid
from ui.slider_help import ranged_slider
from ui.theme import COLORS, apply_plotly_theme, render_plotly_chart

# UI sampling — same resolution as the Phase E / G exhibit (display only).
_LAB_N_POINTS = 240

LAB_STAGES: tuple[str, ...] = (
    "formation",
    "compression",
    "burn",
    "expansion",
    "recovery",
)

MODE_RUN = "Run the pulse"
MODE_GAP = "What would it take"

_ASSUMPTION_FAITHFUL = "Lackner (Faithful)"
_ASSUMPTION_FAVORABLE = "Helion-favorable"

_SS_MODE = "helion_lab_mode"
_SS_ASSUMPTION = "helion_lab_assumption"
_SS_INDEX = "helion_lab_index"
_SS_PLAYING = "helion_lab_playing"
_SS_FIRED = "helion_lab_fired"
_SS_CACHE = "helion_lab_cache"
_SS_GHOST = "helion_lab_ghost"
_SS_LEVER_SIG = "helion_lab_lever_sig"
_SS_PREV_ASSUMPTION = "helion_lab_prev_assumption"

# Mode 2 session keys (widgets own values).
KEY_EQ = "helion_lever_eq_mult"
KEY_CONF = "helion_lever_conf_mult"
KEY_ETA_R = "helion_lever_eta_recover"
KEY_ETA_C = "helion_lever_eta_circuit"
KEY_E_CAP = "helion_lever_e_cap_mj"


@dataclass(frozen=True)
class PulseLabRun:
    """Cached lab run: finished trajectory + additive recovered series."""

    key: tuple
    result: SinglePulseRunResult
    t_us: NDArray[np.float64]
    T_i: NDArray[np.float64]
    T_e: NDArray[np.float64]
    T_ratio: NDArray[np.float64]
    E_fus_cum: NDArray[np.float64]
    E_recovered_cum: NDArray[np.float64]
    stages: tuple[str, ...]
    Q_sci: float
    Q_eng: float
    eta_recover: float
    eta_circuit: float
    e_cap: float
    eq_mult: float
    conf_mult: float
    assumption: str


@dataclass(frozen=True)
class GhostOverlay:
    """Previous-run T_i/T_e ghost + final Q labels after an assumption switch."""

    t_us: NDArray[np.float64]
    T_i: NDArray[np.float64]
    T_e: NDArray[np.float64]
    T_ratio: NDArray[np.float64]
    Q_sci: float
    Q_eng: float
    assumption: str


@dataclass(frozen=True)
class GapCeilingBundle:
    """Solo + combined ceilings from the gap method (Phase G.5 five dials)."""

    gap: GapReadout
    q_eq_alone: float
    q_conf_alone: float
    q_eta_recover_alone: float
    q_eta_circuit_alone: float
    q_e_cap_alone: float
    q_combined: float
    eq_required: float
    conf_required: float
    eta_circuit_required: float
    e_cap: float
    e_recovered_combined: float
    # Legacy aliases kept so Phase E/G gap-table call sites still resolve.
    q_ti_te_alone: float = 0.0


@dataclass(frozen=True)
class Mode2Settings:
    """Current Mode 2 dial values (fractions / MJ / multipliers)."""

    eq_mult: float
    conf_mult: float
    eta_recover: float
    eta_circuit: float
    e_cap_j: float


def _ss_get(key: str, default: Any = None) -> Any:
    if key in st.session_state:
        return st.session_state[key]
    return default


def lab_stage_at(schedule, t: float, *, t0: float, t_end: float) -> str:
    """UI stage label on the solver timeline (formation/recovery are labels only)."""
    if t <= t0 + 1e-18:
        return "formation"
    phase = schedule.phase_at(float(t))
    if phase == PulsePhaseId.COMPRESSION:
        return "compression"
    if phase == PulsePhaseId.BURN:
        return "burn"
    t_exp0 = float(schedule.t_expand_start)
    mid = 0.5 * (t_exp0 + float(t_end))
    if float(t) < mid:
        return "expansion"
    return "recovery"


def _stage_series(result: SinglePulseRunResult) -> tuple[str, ...]:
    t = np.asarray(result.t, dtype=np.float64)
    t0 = float(t[0]) if len(t) else 0.0
    t_end = float(result.schedule.t_end)
    return tuple(lab_stage_at(result.schedule, float(tk), t0=t0, t_end=t_end) for tk in t)


def default_mode2_settings() -> Mode2Settings:
    return Mode2Settings(
        eq_mult=float(cfg.EQUIPARTITION_MULTIPLIER_DEFAULT),
        conf_mult=float(cfg.CONFINEMENT_MULTIPLIER_DEFAULT),
        eta_recover=float(ETA_RECOVER_DEFAULT),
        eta_circuit=float(cfg.ETA_CIRCUIT_DEFAULT),
        e_cap_j=float(cfg.HELION_E_CAP),
    )


def read_mode2_settings() -> Mode2Settings:
    """Read Mode 2 dials from session (defaults = Faithful)."""
    d = default_mode2_settings()
    eq = float(_ss_get(KEY_EQ, d.eq_mult))
    conf = float(_ss_get(KEY_CONF, d.conf_mult))
    # η_recover may be stored as percent (widget) or fraction.
    raw_r = _ss_get(KEY_ETA_R, d.eta_recover)
    try:
        raw_r_f = float(raw_r)
    except (TypeError, ValueError):
        raw_r_f = d.eta_recover
    eta_r = raw_r_f / 100.0 if raw_r_f > 1.0 else raw_r_f
    raw_c = _ss_get(KEY_ETA_C, d.eta_circuit)
    try:
        raw_c_f = float(raw_c)
    except (TypeError, ValueError):
        raw_c_f = d.eta_circuit
    eta_c = raw_c_f / 100.0 if raw_c_f > 1.0 else raw_c_f
    raw_ec = _ss_get(KEY_E_CAP, d.e_cap_j / 1e6)
    try:
        e_cap_mj = float(raw_ec)
    except (TypeError, ValueError):
        e_cap_mj = d.e_cap_j / 1e6
    if e_cap_mj > 100.0:  # legacy joules storage
        e_cap_j = e_cap_mj
    else:
        e_cap_j = e_cap_mj * 1e6
    return Mode2Settings(
        eq_mult=eq,
        conf_mult=conf,
        eta_recover=eta_r,
        eta_circuit=eta_c,
        e_cap_j=e_cap_j,
    )


def _traj_cache_key(
    *,
    assumption: str,
    eq_mult: float,
    conf_mult: float,
    n_points: int,
) -> tuple:
    """ODE trajectory key — E_cap / η accounting excluded (denominator / post-hoc)."""
    if assumption == _ASSUMPTION_FAITHFUL:
        return ("faithful", 1.0, 1.0, int(n_points))
    return (
        "favorable",
        float(eq_mult),
        float(conf_mult),
        int(n_points),
    )


def _account_key(
    *,
    eta_recover: float,
    eta_circuit: float,
    e_cap: float,
) -> tuple:
    return (float(eta_recover), float(eta_circuit), float(e_cap))


def _run_ode(
    params: SinglePulseParams,
    *,
    assumption: str,
    eq_mult: float,
    conf_mult: float,
) -> SinglePulseRunResult:
    p = params.model_copy(update={"n_points": _LAB_N_POINTS})
    if assumption == _ASSUMPTION_FAITHFUL:
        return run_mode_a(
            p,
            profile=POLARIS,
            tie_te_mode="seeded",
            lever_overrides={"eta_circuit": float(cfg.ETA_CIRCUIT_DEFAULT)},
            equipartition_multiplier=1.0,
            confinement_multiplier=1.0,
        )
    # Favorable: Mode 2 multipliers on the same Faithful ODE path (no T_i/T_e dial).
    return run_mode_a(
        p,
        profile=POLARIS,
        tie_te_mode="seeded",
        lever_overrides={"eta_circuit": float(cfg.ETA_CIRCUIT_DEFAULT)},
        equipartition_multiplier=float(eq_mult),
        confinement_multiplier=float(conf_mult),
    )


def _budget_for(
    result: SinglePulseRunResult,
    *,
    eta_recover: float,
    eta_circuit: float,
    e_cap: float,
):
    baseline = effective_constants(POLARIS)
    return compute_cycle_energy_budget(
        result,
        result.schedule,
        r_w=float(baseline["r_w"]),
        y0=result.y0,
        E_cap=float(e_cap),
        eta_DEC=float(baseline["eta_DEC"]),
        eta_recover=float(eta_recover),
        eta_circuit=float(eta_circuit),
    )


def _build_lab_run(
    params: SinglePulseParams,
    *,
    assumption: str,
    eq_mult: float,
    conf_mult: float,
    eta_recover: float,
    eta_circuit: float,
    e_cap: float,
) -> PulseLabRun:
    if assumption == _ASSUMPTION_FAITHFUL:
        eq_m, conf_m = 1.0, 1.0
        eta_r = float(ETA_RECOVER_DEFAULT)
        eta_c = 0.0
        e_cap_eff = float(effective_constants(POLARIS)["E_cap"])
    else:
        eq_m, conf_m = float(eq_mult), float(conf_mult)
        eta_r = float(eta_recover)
        eta_c = float(eta_circuit)
        e_cap_eff = float(e_cap)

    result = _run_ode(
        params, assumption=assumption, eq_mult=eq_m, conf_mult=conf_m,
    )
    budget = _budget_for(
        result, eta_recover=eta_r, eta_circuit=eta_c, e_cap=e_cap_eff,
    )
    # Faithful identity path: use cycle_budget_for so bit-match Phase G.
    if assumption == _ASSUMPTION_FAITHFUL:
        budget = cycle_budget_for(result)
        eta_r = float(budget.eta_recover)
        eta_c = float(budget.eta_circuit)
        e_cap_eff = float(budget.E_cap)

    series = integrate_stage_energy_series(
        result, result.schedule,
        r_w=float(result.constants.get("r_w", cfg.HELION_R_W)),
        y0=result.y0,
    )
    k_circuit = 0
    for k, tk in enumerate(result.t):
        if result.schedule.phase_at(float(tk)) == PulsePhaseId.EXPANSION:
            k_circuit = k
            break
    else:
        k_circuit = len(result.t) - 1

    e_vac = float(budget.partition.E_vacuum_field)
    e_rec = recovered_energy_series(
        series,
        eta_recover=float(budget.eta_recover),
        eta_circuit=float(budget.eta_circuit),
        E_vacuum_field=e_vac,
        k_circuit_credit=k_circuit,
    )
    if abs(float(e_rec[-1]) - float(budget.E_recovered)) > 1e-6 * max(
        abs(budget.E_recovered), 1.0,
    ):
        e_rec = e_rec.copy()
        e_rec[-1] = float(budget.E_recovered)

    tr = result.traces
    t_us = np.asarray(result.t, dtype=np.float64) * 1e6
    key = (
        *_traj_cache_key(
            assumption=assumption, eq_mult=eq_m, conf_mult=conf_m,
            n_points=_LAB_N_POINTS,
        ),
        *_account_key(eta_recover=eta_r, eta_circuit=eta_c, e_cap=e_cap_eff),
    )
    return PulseLabRun(
        key=key,
        result=result,
        t_us=t_us,
        T_i=np.asarray(tr.T_i, dtype=np.float64),
        T_e=np.asarray(tr.T_e, dtype=np.float64),
        T_ratio=np.asarray(tr.T_ratio, dtype=np.float64),
        E_fus_cum=np.asarray(tr.E_fus_cum, dtype=np.float64),
        E_recovered_cum=np.asarray(e_rec, dtype=np.float64),
        stages=_stage_series(result),
        Q_sci=float(budget.Q_sci),
        Q_eng=float(budget.Q_eng),
        eta_recover=float(budget.eta_recover),
        eta_circuit=float(budget.eta_circuit),
        e_cap=float(e_cap_eff),
        eq_mult=eq_m,
        conf_mult=conf_m,
        assumption=assumption,
    )


def get_or_run_lab(
    params: SinglePulseParams,
    *,
    assumption: str,
    settings: Mode2Settings,
) -> PulseLabRun:
    """Cache runs by ODE + accounting tuple — scrubbing never re-integrates."""
    if assumption == _ASSUMPTION_FAITHFUL:
        eq_m, conf_m = 1.0, 1.0
        eta_r = float(ETA_RECOVER_DEFAULT)
        eta_c = 0.0
        e_cap = float(effective_constants(POLARIS)["E_cap"])
    else:
        eq_m = settings.eq_mult
        conf_m = settings.conf_mult
        eta_r = settings.eta_recover
        eta_c = settings.eta_circuit
        e_cap = settings.e_cap_j

    key = (
        *_traj_cache_key(
            assumption=assumption, eq_mult=eq_m, conf_mult=conf_m,
            n_points=_LAB_N_POINTS,
        ),
        *_account_key(eta_recover=eta_r, eta_circuit=eta_c, e_cap=e_cap),
    )
    cache = _ss_get(_SS_CACHE)
    if not isinstance(cache, dict):
        cache = {}
    run = cache.get(key)
    if run is None:
        # Reuse ODE result if only accounting changed.
        traj_key = _traj_cache_key(
            assumption=assumption, eq_mult=eq_m, conf_mult=conf_m,
            n_points=_LAB_N_POINTS,
        )
        ode_hit = None
        for cached in cache.values():
            if isinstance(cached, PulseLabRun) and cached.key[:4] == traj_key:
                ode_hit = cached.result
                break
        if ode_hit is not None and assumption != _ASSUMPTION_FAITHFUL:
            run = _lab_run_from_result(
                ode_hit,
                assumption=assumption,
                eq_m=eq_m,
                conf_m=conf_m,
                eta_recover=eta_r,
                eta_circuit=eta_c,
                e_cap=e_cap,
            )
        else:
            run = _build_lab_run(
                params,
                assumption=assumption,
                eq_mult=eq_m,
                conf_mult=conf_m,
                eta_recover=eta_r,
                eta_circuit=eta_c,
                e_cap=e_cap,
            )
        cache[key] = run
        st.session_state[_SS_CACHE] = cache
    return run


def _lab_run_from_result(
    result: SinglePulseRunResult,
    *,
    assumption: str,
    eq_m: float,
    conf_m: float,
    eta_recover: float,
    eta_circuit: float,
    e_cap: float,
) -> PulseLabRun:
    """Rebuild accounting series on a finished trajectory (E_cap / η only)."""
    budget = _budget_for(
        result, eta_recover=eta_recover, eta_circuit=eta_circuit, e_cap=e_cap,
    )
    series = integrate_stage_energy_series(
        result, result.schedule,
        r_w=float(result.constants.get("r_w", cfg.HELION_R_W)),
        y0=result.y0,
    )
    k_circuit = 0
    for k, tk in enumerate(result.t):
        if result.schedule.phase_at(float(tk)) == PulsePhaseId.EXPANSION:
            k_circuit = k
            break
    else:
        k_circuit = len(result.t) - 1
    e_rec = recovered_energy_series(
        series,
        eta_recover=float(budget.eta_recover),
        eta_circuit=float(budget.eta_circuit),
        E_vacuum_field=float(budget.partition.E_vacuum_field),
        k_circuit_credit=k_circuit,
    )
    if abs(float(e_rec[-1]) - float(budget.E_recovered)) > 1e-6 * max(
        abs(budget.E_recovered), 1.0,
    ):
        e_rec = e_rec.copy()
        e_rec[-1] = float(budget.E_recovered)
    tr = result.traces
    key = (
        *_traj_cache_key(
            assumption=assumption, eq_mult=eq_m, conf_mult=conf_m,
            n_points=_LAB_N_POINTS,
        ),
        *_account_key(
            eta_recover=float(budget.eta_recover),
            eta_circuit=float(budget.eta_circuit),
            e_cap=float(e_cap),
        ),
    )
    return PulseLabRun(
        key=key,
        result=result,
        t_us=np.asarray(result.t, dtype=np.float64) * 1e6,
        T_i=np.asarray(tr.T_i, dtype=np.float64),
        T_e=np.asarray(tr.T_e, dtype=np.float64),
        T_ratio=np.asarray(tr.T_ratio, dtype=np.float64),
        E_fus_cum=np.asarray(tr.E_fus_cum, dtype=np.float64),
        E_recovered_cum=np.asarray(e_rec, dtype=np.float64),
        stages=_stage_series(result),
        Q_sci=float(budget.Q_sci),
        Q_eng=float(budget.Q_eng),
        eta_recover=float(budget.eta_recover),
        eta_circuit=float(budget.eta_circuit),
        e_cap=float(e_cap),
        eq_mult=eq_m,
        conf_mult=conf_m,
        assumption=assumption,
    )


def _q_eng_at_multipliers(
    params: SinglePulseParams,
    *,
    eq_mult: float,
    conf_mult: float,
    eta_recover: float,
    eta_circuit: float,
    e_cap: float,
) -> float:
    result = _run_ode(
        params,
        assumption=_ASSUMPTION_FAVORABLE,
        eq_mult=eq_mult,
        conf_mult=conf_mult,
    )
    return float(_budget_for(
        result, eta_recover=eta_recover, eta_circuit=eta_circuit, e_cap=e_cap,
    ).Q_eng)


def _solo_root(
    q_at: Callable[[float], float],
    lo: float,
    hi: float,
    *,
    higher_is_better: bool,
) -> float:
    """Gap-method solo root-find for Q_eng = 1. Returns true required value.

    If Q never reaches 1 inside [lo, hi], returns a value outside the band
    (below lo or above hi) so the UI can mark it unreachable.
    """
    q_lo = float(q_at(lo))
    q_hi = float(q_at(hi))
    if higher_is_better:
        # Q increases with x (confinement, η, …)
        if q_hi < NET_POWER_Q_ENG:
            # Need beyond hi — extrapolate linearly if possible.
            if q_hi <= q_lo + 1e-18:
                return float("inf")
            # linear: q_lo + (q_hi-q_lo)*(x-lo)/(hi-lo) = 1
            return lo + (NET_POWER_Q_ENG - q_lo) * (hi - lo) / (q_hi - q_lo)
        if q_lo >= NET_POWER_Q_ENG:
            return lo
        return float(brentq(lambda x: q_at(x) - NET_POWER_Q_ENG, lo, hi))
    # Q increases as x decreases (equipartition multiplier, E_cap)
    if q_lo < NET_POWER_Q_ENG:
        if q_lo >= q_hi - 1e-18:
            return 0.0  # unreachable even at floor
        # extrapolate below lo
        return lo + (NET_POWER_Q_ENG - q_lo) * (hi - lo) / (q_lo - q_hi)
    if q_hi >= NET_POWER_Q_ENG:
        return hi
    return float(brentq(lambda x: q_at(x) - NET_POWER_Q_ENG, lo, hi))


def compute_gap_ceilings(
    faithful_result: SinglePulseRunResult,
    params: SinglePulseParams,
) -> GapCeilingBundle:
    """Solo + combined ceilings — gap method; multipliers via solo root-find."""
    baseline = effective_constants(POLARIS)
    q0 = float(cycle_budget_for(faithful_result).Q_eng)
    gap = GapReadout(
        q_eng_baseline=q0,
        baseline_constants=dict(baseline),
        eta_dec=eta_dec_requirement(q0, baseline["eta_DEC"]),
        e_cap=e_cap_requirement(q0, baseline["E_cap"]),
    )
    e_cap0 = float(baseline["E_cap"])
    eta_r0 = float(ETA_RECOVER_DEFAULT)
    eta_c0 = 0.0

    # Solo ceilings at most-favorable end of each dial (everything else Faithful).
    q_eq = _q_eng_at_multipliers(
        params,
        eq_mult=float(cfg.EQUIPARTITION_MULTIPLIER_FLOOR),
        conf_mult=1.0,
        eta_recover=eta_r0,
        eta_circuit=eta_c0,
        e_cap=e_cap0,
    )
    q_conf = _q_eng_at_multipliers(
        params,
        eq_mult=1.0,
        conf_mult=float(cfg.CONFINEMENT_MULTIPLIER_CEILING),
        eta_recover=eta_r0,
        eta_circuit=eta_c0,
        e_cap=e_cap0,
    )
    q_eta_r = float(q_eng_at_recovery(
        faithful_result, eta_recover=ETA_RECOVER_CEILING, baseline=baseline,
        eta_circuit=0.0,
    ))
    q_eta_c = float(q_eng_at_recovery(
        faithful_result, eta_recover=eta_r0, baseline=baseline,
        eta_circuit=float(cfg.ETA_CIRCUIT_MAX),
    ))
    # E_cap solo: denominator only on Faithful recovered energy.
    bud0 = cycle_budget_for(faithful_result)
    e_rec0 = float(bud0.E_recovered)
    e_cap_floor = float(cfg.HELION_EXP_E_CAP_LO)
    q_e_cap = e_rec0 / e_cap_floor if e_cap_floor > 0 else float("nan")

    # Combined: all five at most favorable.
    q_comb = _q_eng_at_multipliers(
        params,
        eq_mult=float(cfg.EQUIPARTITION_MULTIPLIER_FLOOR),
        conf_mult=float(cfg.CONFINEMENT_MULTIPLIER_CEILING),
        eta_recover=float(ETA_RECOVER_CEILING),
        eta_circuit=float(cfg.ETA_CIRCUIT_MAX),
        e_cap=e_cap_floor,
    )

    # Required values (gap method).
    eq_req = _solo_root(
        lambda f: _q_eng_at_multipliers(
            params, eq_mult=f, conf_mult=1.0,
            eta_recover=eta_r0, eta_circuit=eta_c0, e_cap=e_cap0,
        ),
        float(cfg.EQUIPARTITION_MULTIPLIER_FLOOR),
        float(cfg.EQUIPARTITION_MULTIPLIER_CEILING),
        higher_is_better=False,
    )
    conf_req = _solo_root(
        lambda h: _q_eng_at_multipliers(
            params, eq_mult=1.0, conf_mult=h,
            eta_recover=eta_r0, eta_circuit=eta_c0, e_cap=e_cap0,
        ),
        float(cfg.CONFINEMENT_MULTIPLIER_FLOOR),
        float(cfg.CONFINEMENT_MULTIPLIER_CEILING),
        higher_is_better=True,
    )
    e_vac = float(bud0.partition.E_vacuum_field)
    e_plasma = float(bud0.eta_recover) * (
        float(bud0.stages.W_exp) + float(bud0.stages.E_fus_charged_coupled)
    )
    if e_vac > 0.0 and math.isfinite(q0):
        eta_c_req = max(0.0, (e_cap0 - e_plasma) / e_vac)
    else:
        eta_c_req = float("inf")

    return GapCeilingBundle(
        gap=gap,
        q_eq_alone=q_eq,
        q_conf_alone=q_conf,
        q_eta_recover_alone=q_eta_r,
        q_eta_circuit_alone=q_eta_c,
        q_e_cap_alone=q_e_cap,
        q_combined=q_comb,
        eq_required=eq_req,
        conf_required=conf_req,
        eta_circuit_required=eta_c_req,
        e_cap=e_cap0,
        e_recovered_combined=float(q_comb * e_cap_floor) if math.isfinite(q_comb) else float("nan"),
        q_ti_te_alone=q_eq,  # legacy alias → equipartition solo (T_i/T_e dial removed)
    )


# ---------------------------------------------------------------------------
# Figures
# ---------------------------------------------------------------------------

def _stage_band_shapes(run: PulseLabRun, fig: go.Figure) -> None:
    colors = {
        "formation": "rgba(148,163,184,0.12)",
        "compression": "rgba(56,189,248,0.10)",
        "burn": "rgba(251,146,60,0.12)",
        "expansion": "rgba(52,211,153,0.10)",
        "recovery": "rgba(167,139,250,0.12)",
    }
    t = run.t_us
    stages = run.stages
    if len(t) < 2:
        return
    i0 = 0
    for i in range(1, len(stages) + 1):
        if i == len(stages) or stages[i] != stages[i0]:
            x0, x1 = float(t[i0]), float(t[min(i, len(t) - 1)])
            fig.add_vrect(
                x0=x0, x1=x1,
                fillcolor=colors.get(stages[i0], "rgba(255,255,255,0.04)"),
                opacity=1.0, layer="below", line_width=0,
            )
            i0 = i


def _hero_figure(run: PulseLabRun, k: int, ghost: GhostOverlay | None) -> go.Figure:
    fig = go.Figure()
    _stage_band_shapes(run, fig)
    fig.add_trace(go.Scatter(
        x=run.t_us, y=run.T_i, name="T_i",
        line=dict(color="#f97316", width=2.2),
    ))
    fig.add_trace(go.Scatter(
        x=run.t_us, y=run.T_e, name="T_e",
        line=dict(color="#38bdf8", width=2.2),
    ))
    if ghost is not None:
        fig.add_trace(go.Scatter(
            x=ghost.t_us, y=ghost.T_i, name=f"ghost T_i ({ghost.assumption})",
            line=dict(color="rgba(249,115,22,0.35)", width=1.5, dash="dot"),
        ))
        fig.add_trace(go.Scatter(
            x=ghost.t_us, y=ghost.T_e, name=f"ghost T_e ({ghost.assumption})",
            line=dict(color="rgba(56,189,248,0.35)", width=1.5, dash="dot"),
        ))
        fig.add_annotation(
            xref="paper", yref="paper", x=0.99, y=0.98, showarrow=False,
            align="right",
            text=f"ghost Q_eng={ghost.Q_eng:.4f} · live Q_eng={run.Q_eng:.4f}",
            font=dict(size=11, color=COLORS["muted"]),
        )
    fig.add_vline(
        x=float(run.t_us[k]),
        line=dict(color=COLORS["muted"], width=1.5, dash="dash"),
    )
    fig.update_layout(
        title=dict(text="T_i and T_e vs pulse time", font=dict(size=13)),
        xaxis_title="Pulse time [µs]",
        yaxis_title="Temperature [keV]",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor=COLORS["panel"],
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(size=10, color=COLORS["muted"])),
        margin=dict(l=48, r=16, t=40, b=40),
    )
    return apply_plotly_theme(fig, height=340)


def _energy_figure(run: PulseLabRun, k: int) -> go.Figure:
    fig = go.Figure()
    _stage_band_shapes(run, fig)
    fig.add_trace(go.Scatter(
        x=run.t_us, y=run.E_fus_cum, name="Cumulative fusion",
        line=dict(color="#f97316", width=2.0),
    ))
    fig.add_trace(go.Scatter(
        x=run.t_us, y=run.E_recovered_cum, name="Cumulative recovered",
        line=dict(color="#34d399", width=2.0),
    ))
    e_cap = float(run.e_cap)
    fig.add_hline(
        y=e_cap, line=dict(color="#94a3b8", width=1.5, dash="dot"),
        annotation_text=f"E_cap = {e_cap / 1e6:.2f} MJ",
        annotation_position="top left",
    )
    gap = e_cap - float(run.E_recovered_cum[-1])
    fig.add_annotation(
        x=float(run.t_us[-1]), y=e_cap,
        text=f"end-of-pulse gap {gap / 1e6:.3f} MJ",
        showarrow=True, arrowhead=2, ax=-60, ay=-30,
        font=dict(size=11, color=COLORS["muted"]),
    )
    fig.add_vline(
        x=float(run.t_us[k]),
        line=dict(color=COLORS["muted"], width=1.5, dash="dash"),
    )
    # Log scale when E_cap ≫ recovered (typical Faithful).
    use_log = e_cap > 20.0 * max(float(run.E_recovered_cum[-1]), 1.0)
    fig.update_layout(
        title=dict(text="Cumulative energy vs pulse time", font=dict(size=13)),
        xaxis_title="Pulse time [µs]",
        yaxis_title="Energy [J]",
        yaxis_type="log" if use_log else "linear",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor=COLORS["panel"],
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(size=10, color=COLORS["muted"])),
        margin=dict(l=48, r=16, t=40, b=40),
    )
    return apply_plotly_theme(fig, height=300)


def _ratio_figure(run: PulseLabRun, k: int, ghost: GhostOverlay | None) -> go.Figure:
    fig = go.Figure()
    _stage_band_shapes(run, fig)
    fig.add_trace(go.Scatter(
        x=run.t_us, y=run.T_ratio, name="T_i/T_e",
        line=dict(color="#a78bfa", width=2.0),
    ))
    if ghost is not None:
        fig.add_trace(go.Scatter(
            x=ghost.t_us, y=ghost.T_ratio, name="ghost T_i/T_e",
            line=dict(color="rgba(167,139,250,0.35)", width=1.4, dash="dot"),
        ))
    fig.add_vline(
        x=float(run.t_us[k]),
        line=dict(color=COLORS["muted"], width=1.5, dash="dash"),
    )
    fig.update_layout(
        title=dict(text="T_i/T_e ratio vs pulse time (integration output)", font=dict(size=12)),
        xaxis_title="Pulse time [µs]",
        yaxis_title="T_i / T_e [—]",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor=COLORS["panel"],
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(size=10, color=COLORS["muted"])),
        margin=dict(l=48, r=16, t=36, b=40),
    )
    return apply_plotly_theme(fig, height=240)


def _render_stage_indicator(stage: str) -> None:
    chips = []
    for name in LAB_STAGES:
        active = name == stage
        bg = "rgba(56,189,248,0.25)" if active else "rgba(255,255,255,0.04)"
        border = "#38bdf8" if active else "#3a5068"
        weight = "700" if active else "400"
        chips.append(
            f'<span style="display:inline-block;margin:0 0.25rem 0.25rem 0;padding:0.2rem '
            f'0.55rem;border:1px solid {border};border-radius:4px;font-size:0.78rem;'
            f'font-weight:{weight};color:#e2e8f0;background:{bg};">{name}</span>'
        )
    st.markdown(" ".join(chips), unsafe_allow_html=True)


def _mode1_kpi_cards(run: PulseLabRun, k: int) -> list[KPICard]:
    peak_ti = float(np.max(run.T_i)) if len(run.T_i) else float("nan")
    cards = [
        make_informational_card(
            "T_i", float(run.T_i[k]), "keV",
            "Ion temperature at the playhead.",
            display_max=max(peak_ti * 1.1, 1.0),
            reference_value=peak_ti if math.isfinite(peak_ti) else None,
        ),
        make_informational_card(
            "T_e", float(run.T_e[k]), "keV",
            "Electron temperature at the playhead.",
            display_max=max(peak_ti * 1.1, 1.0),
        ),
        make_informational_card(
            "T_i/T_e", float(run.T_ratio[k]), "—",
            "Ion/electron temperature ratio — integration output, not an input.",
            display_max=max(float(run.T_ratio[k]) * 1.5, 5.0),
        ),
        make_informational_card(
            "Cumulative fusion", float(run.E_fus_cum[k]), "J",
            "Running fusion yield [H-14] at the playhead.",
            display_max=max(float(run.E_fus_cum[-1]) * 1.15, 1.0),
        ),
        make_informational_card(
            "Cumulative recovered", float(run.E_recovered_cum[k]), "J",
            "Running recovered energy [H-15] at the playhead.",
            display_max=max(float(run.e_cap) * 1.05, 1.0),
            reference_value=float(run.e_cap),
        ),
        KPICard(
            label="Q_eng",
            value=float(run.Q_eng),
            unit="—",
            limit=1.0,
            warning_threshold=0.5,
            direction="higher_is_safer",
            description="End-of-pulse wall-plug gain (not a running value).",
            kind=CardKind.PERFORMANCE,
            limit_display=1.0,
            limit_display_label="breakeven",
            display_max=1.15,
            reference_value=1.0,
        ),
    ]
    # Peak T_i as end-of-pulse readout row companion (achieved value).
    return cards


def _render_mode1_kpis(run: PulseLabRun, k: int) -> None:
    render_kpi_grid(_mode1_kpi_cards(run, k), cols_desktop=3, compact=True)
    peak_ti = float(np.max(run.T_i)) if len(run.T_i) else float("nan")
    st.caption(
        f"Peak T_i (achieved, end-of-pulse) = {peak_ti:.2f} keV · "
        f"Q_eng labelled end-of-pulse."
    )


# ---------------------------------------------------------------------------
# Mode 2 controls + readout
# ---------------------------------------------------------------------------

def _frac_to_pct_tenths(frac: float) -> float:
    return round(float(frac) * 1000.0) / 10.0


_OUT_OF_RANGE = "beyond this dial's range"


def _fmt_req(val: float, *, kind: str) -> str:
    """Required-value caption for a Mode 2 dial. Out-of-range never prints the raw number."""
    if not math.isfinite(val):
        return "unreachable"
    if kind == "eq":
        lo = float(cfg.EQUIPARTITION_MULTIPLIER_FLOOR)
        hi = float(cfg.EQUIPARTITION_MULTIPLIER_CEILING)
        if val < lo - 1e-12 or val > hi + 1e-12:
            return _OUT_OF_RANGE
        return f"{val:.3g}"
    if kind == "conf":
        lo = float(cfg.CONFINEMENT_MULTIPLIER_FLOOR)
        hi = float(cfg.CONFINEMENT_MULTIPLIER_CEILING)
        if val < lo - 1e-12 or val > hi + 1e-12:
            return _OUT_OF_RANGE
        return f"{val:.3g}"
    if kind == "eta":
        # η_recover dial 0–95%.
        hi = float(cfg.ETA_RECOVER_CEILING)
        if val < -1e-12 or val > hi + 1e-12:
            return _OUT_OF_RANGE
        return f"{val:.3f}"
    if kind == "eta_circuit":
        hi = float(cfg.ETA_CIRCUIT_SLIDER_MAX)
        if val < -1e-12 or val > hi + 1e-12:
            return _OUT_OF_RANGE
        return f"{val:.3f}"
    if kind == "e_cap":
        lo = float(cfg.HELION_EXP_E_CAP_LO)
        hi = float(cfg.HELION_EXP_E_CAP_HI)
        if val < lo - 1e-9 or val > hi + 1e-9:
            return _OUT_OF_RANGE
        return f"{val / 1e6:.3g} MJ"
    return f"{val:.4g}"


def _resend_to_browser(key: str) -> None:
    """Rewrite a slider's session value (unchanged) just before the slider is drawn.

    Streamlit only sends a keyed widget's session value to the browser when that key was
    written in the current run; a value seeded on an earlier run (Mode 1) is otherwise
    dropped and the browser shows the slider minimum while the server computes with the
    seeded value. Rewriting the current value never resets a value the user has moved.
    """
    if key in st.session_state:
        st.session_state[key] = st.session_state[key]


def render_mode2_sliders(ceilings: GapCeilingBundle) -> Mode2Settings:
    """Exactly five Mode 2 dials with required-value captions."""
    st.subheader("What would it take")
    st.caption(
        "Five dials on the same engine. Required values use the gap method "
        "(solo root-find, everything else at Faithful)."
    )

    # 1. Equipartition multiplier
    _resend_to_browser(KEY_EQ)
    ranged_slider(
        "Equipartition multiplier [—]",
        float(cfg.EQUIPARTITION_MULTIPLIER_FLOOR),
        float(cfg.EQUIPARTITION_MULTIPLIER_CEILING),
        key=KEY_EQ,
        step=float(cfg.EQUIPARTITION_MULTIPLIER_STEP),
        help=(
            "How much weaker than classical the ion–electron drag would have to be. "
            "1.0 = classical [H-9]. Scales the exchange term inside the pulse ODE."
        ),
    )
    st.caption(
        f"1.0 = classical. Required for Q_eng = 1: "
        f"{_fmt_req(ceilings.eq_required, kind='eq')}. "
        f"Solo ceiling Q_eng = {ceilings.q_eq_alone:.6f}."
    )

    # 2. Confinement multiplier
    _resend_to_browser(KEY_CONF)
    ranged_slider(
        "Confinement multiplier [—]",
        float(cfg.CONFINEMENT_MULTIPLIER_FLOOR),
        float(cfg.CONFINEMENT_MULTIPLIER_CEILING),
        key=KEY_CONF,
        step=float(cfg.CONFINEMENT_MULTIPLIER_STEP),
        help=(
            "Energy confinement vs the model's transport losses (H-factor style). "
            "1.0 = model as-is. Scales [H-11] loss terms by 1/H."
        ),
    )
    st.caption(
        f"1.0 = model as-is. Required for Q_eng = 1: "
        f"{_fmt_req(ceilings.conf_required, kind='conf')}. "
        f"Solo ceiling Q_eng = {ceilings.q_conf_alone:.6f}."
    )

    # 3. eta_recover (== eta_DEC)
    if KEY_ETA_R not in st.session_state:
        st.session_state[KEY_ETA_R] = int(round(ETA_RECOVER_DEFAULT * 100.0))
    raw = _ss_get(KEY_ETA_R, ETA_RECOVER_DEFAULT)
    try:
        raw_f = float(raw)
    except (TypeError, ValueError):
        raw_f = float(ETA_RECOVER_DEFAULT)
    if raw_f <= 1.0:
        st.session_state[KEY_ETA_R] = int(round(raw_f * 100.0))
    ranged_slider(
        "η_recover — direct conversion claim [%]",
        0,
        int(round(ETA_RECOVER_CEILING * 100.0)),
        key=KEY_ETA_R,
        step=1,
        format="%d%%",
        help=(
            "η_recover IS η_DEC — direct-conversion claim. "
            "Claimed ceiling 95%. No second slider."
        ),
    )
    st.caption(
        f"Claimed ceiling 95%. Required: {_fmt_req(ceilings.gap.eta_dec.required, kind='eta')}. "
        f"Solo ceiling Q_eng = {ceilings.q_eta_recover_alone:.4f}."
    )

    # 4. eta_circuit
    if KEY_ETA_C not in st.session_state:
        st.session_state[KEY_ETA_C] = _frac_to_pct_tenths(cfg.ETA_CIRCUIT_DEFAULT)
    raw_c = _ss_get(KEY_ETA_C, 0.0)
    try:
        raw_c_f = float(raw_c)
    except (TypeError, ValueError):
        raw_c_f = 0.0
    if raw_c_f <= 1.0:
        st.session_state[KEY_ETA_C] = _frac_to_pct_tenths(raw_c_f)
    demo_pct = _frac_to_pct_tenths(cfg.ETA_CIRCUIT_MAX)
    hi_pct = _frac_to_pct_tenths(cfg.ETA_CIRCUIT_SLIDER_MAX)
    ranged_slider(
        "η_circuit — magnetic recovery claim [%]",
        _frac_to_pct_tenths(cfg.ETA_CIRCUIT_FLOOR),
        hi_pct,
        key=KEY_ETA_C,
        step=0.5,
        format="%.1f%%",
        help=(
            f"Magnetic circuit recovery [H-15]. Demonstrated ceiling {demo_pct:g}% (S10); "
            f"slider to {hi_pct:g}%."
        ),
    )
    st.caption(
        f"Demonstrated ceiling {demo_pct:g}%. Required: "
        f"{_fmt_req(ceilings.eta_circuit_required, kind='eta_circuit')}. "
        f"Solo ceiling Q_eng = {ceilings.q_eta_circuit_alone:.4f}."
    )

    # 5. E_cap — accounting only
    e_cap_lo_mj = float(cfg.HELION_EXP_E_CAP_LO) / 1e6
    e_cap_hi_mj = float(cfg.HELION_EXP_E_CAP_HI) / 1e6
    e_cap_def_mj = float(cfg.HELION_E_CAP) / 1e6
    if KEY_E_CAP not in st.session_state:
        st.session_state[KEY_E_CAP] = e_cap_def_mj
    _resend_to_browser(KEY_E_CAP)
    ranged_slider(
        "E_cap — accounting only [MJ]",
        e_cap_lo_mj,
        e_cap_hi_mj,
        key=KEY_E_CAP,
        step=0.25,
        help=(
            "Accounting only: holds the pulse trajectory fixed, changes only the "
            "denominator. Required E_cap is below the 1 MJ floor."
        ),
    )
    st.caption(
        f"Accounting only — trajectory fixed, denominator only. "
        f"Required: {_fmt_req(ceilings.gap.e_cap.required, kind='e_cap')}. "
        f"Solo at 1 MJ floor: Q_eng = {ceilings.q_e_cap_alone:.4f}."
    )

    return read_mode2_settings()


def _render_mode2_readout(
    settings: Mode2Settings,
    params: SinglePulseParams,
    ceilings: GapCeilingBundle,
) -> float:
    """Live Q_eng, solo ceilings, combined ceiling, distance bar — no legend clutter."""
    q_live = _q_eng_at_multipliers(
        params,
        eq_mult=settings.eq_mult,
        conf_mult=settings.conf_mult,
        eta_recover=settings.eta_recover,
        eta_circuit=settings.eta_circuit,
        e_cap=settings.e_cap_j,
    )
    c1, c2, c3 = st.columns(3)
    c1.metric(
        "IF · live Q_eng",
        f"{q_live:.6f}",
        help="Conditional Q_eng at the current Mode 2 dials — not a model prediction.",
    )
    c2.metric(
        "Combined ceiling",
        f"{ceilings.q_combined:.6f}",
        help="All five dials at their most favorable — exact computed value.",
    )
    c3.metric(
        "Distance to breakeven",
        f"{max(0.0, 1.0 - q_live):.6f}",
        help="max(0, 1 − live Q_eng).",
    )
    st.caption(
        f"Solo ceilings — eq: {ceilings.q_eq_alone:.6f} · "
        f"conf: {ceilings.q_conf_alone:.6f} · "
        f"η_recover: {ceilings.q_eta_recover_alone:.4f} · "
        f"η_circuit: {ceilings.q_eta_circuit_alone:.4f} · "
        f"E_cap@1 MJ: {ceilings.q_e_cap_alone:.4f}."
    )
    if ceilings.q_combined < NET_POWER_Q_ENG:
        st.info(
            "Combined ceiling stays below breakeven — public numbers do not close "
            "the energy balance in this 0D closure. Insufficient to reach Q_eng = 1."
        )
    else:
        st.info(
            "Combined ceiling is at or above unity only under those IF dials — "
            "not a prediction."
        )
    # Distance bar — no stacked legend.
    pct = min(max(q_live, 0.0), 1.0) * 100.0
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=[pct], y=[" "], orientation="h",
        marker_color="#34d399", showlegend=False,
        hovertemplate=f"Q_eng = {q_live:.6f}<extra></extra>",
    ))
    fig.add_vline(x=100.0, line=dict(color="#f87171", width=2, dash="dot"))
    fig.update_layout(
        xaxis=dict(range=[0, 100], title="Q_eng as % of breakeven"),
        height=90,
        margin=dict(l=10, r=16, t=8, b=36),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor=COLORS["panel"],
        showlegend=False,
    )
    render_plotly_chart(apply_plotly_theme(fig, height=90), use_container_width=True)
    st.session_state["helion_lab_mode2_q_eng"] = q_live
    return q_live


# ---------------------------------------------------------------------------
# Mode 1 player
# ---------------------------------------------------------------------------

def _render_mode1_player(
    params: SinglePulseParams,
    settings: Mode2Settings,
    faithful_result: SinglePulseRunResult,
    ceilings: GapCeilingBundle,
) -> PulseLabRun:
    st.header("Run the pulse")
    st.markdown(
        "Public-numbers FRC pulse under Lackner 0D closure. "
        "Faithful pins classical equipartition; Helion-favorable applies Mode 2 dials."
    )

    if _SS_ASSUMPTION not in st.session_state:
        st.session_state[_SS_ASSUMPTION] = _ASSUMPTION_FAITHFUL
    assumption = st.radio(
        "Assumption",
        options=(_ASSUMPTION_FAITHFUL, _ASSUMPTION_FAVORABLE),
        key=_SS_ASSUMPTION,
        horizontal=True,
        help="Favorable applies Mode 2's current lever/multiplier settings.",
    )

    lever_sig = (
        float(settings.eq_mult),
        float(settings.conf_mult),
        float(settings.eta_recover),
        float(settings.eta_circuit),
        float(settings.e_cap_j),
        str(assumption),
    )
    prev_sig = _ss_get(_SS_LEVER_SIG)
    prev_assumption = _ss_get(_SS_PREV_ASSUMPTION)

    if prev_assumption is not None and prev_assumption != assumption:
        old_run = get_or_run_lab(
            params, assumption=str(prev_assumption), settings=settings,
        )
        st.session_state[_SS_GHOST] = GhostOverlay(
            t_us=old_run.t_us.copy(),
            T_i=old_run.T_i.copy(),
            T_e=old_run.T_e.copy(),
            T_ratio=old_run.T_ratio.copy(),
            Q_sci=old_run.Q_sci,
            Q_eng=old_run.Q_eng,
            assumption=str(prev_assumption),
        )
        st.session_state[_SS_INDEX] = 0
        st.session_state[_SS_PLAYING] = False
        st.session_state[_SS_FIRED] = True
        if "helion_lab_scrub_idx" in st.session_state:
            del st.session_state["helion_lab_scrub_idx"]

    if prev_sig is not None and prev_sig != lever_sig:
        st.session_state[_SS_INDEX] = 0
        st.session_state[_SS_PLAYING] = False
        st.session_state[_SS_FIRED] = True
        if "helion_lab_scrub_idx" in st.session_state:
            del st.session_state["helion_lab_scrub_idx"]

    st.session_state[_SS_LEVER_SIG] = lever_sig
    st.session_state[_SS_PREV_ASSUMPTION] = assumption

    run = get_or_run_lab(params, assumption=assumption, settings=settings)
    n = len(run.t_us)
    if n < 1:
        st.error("Pulse trajectory empty.")
        return run

    if "helion_lab_scrub_idx" not in st.session_state:
        st.session_state["helion_lab_scrub_idx"] = int(_ss_get(_SS_INDEX, 0) or 0)
    st.session_state["helion_lab_scrub_idx"] = int(
        max(0, min(int(st.session_state["helion_lab_scrub_idx"]), n - 1))
    )

    ctrl = st.columns([1, 1, 1, 1, 1, 3])
    if ctrl[0].button("⚡ Fire", key="helion_lab_fire", use_container_width=True):
        st.session_state[_SS_FIRED] = True
        st.session_state[_SS_INDEX] = 0
        st.session_state["helion_lab_scrub_idx"] = 0
        st.session_state[_SS_PLAYING] = False
    playing = bool(_ss_get(_SS_PLAYING, False))
    play_label = "⏸ Pause" if playing else "▶ Play"
    if ctrl[1].button(play_label, key="helion_lab_play", use_container_width=True):
        st.session_state[_SS_PLAYING] = not playing
        st.session_state[_SS_FIRED] = True
        playing = not playing
    if ctrl[2].button("◀ Step", key="helion_lab_step_back", use_container_width=True):
        st.session_state["helion_lab_scrub_idx"] = max(
            0, int(st.session_state["helion_lab_scrub_idx"]) - 1,
        )
        st.session_state[_SS_PLAYING] = False
        playing = False
        st.session_state[_SS_FIRED] = True
    if ctrl[3].button("Step ▶", key="helion_lab_step_fwd", use_container_width=True):
        st.session_state["helion_lab_scrub_idx"] = min(
            n - 1, int(st.session_state["helion_lab_scrub_idx"]) + 1,
        )
        st.session_state[_SS_PLAYING] = False
        playing = False
        st.session_state[_SS_FIRED] = True

    st.session_state[_SS_FIRED] = True

    if playing:
        nxt = min(n - 1, int(st.session_state["helion_lab_scrub_idx"]) + 1)
        st.session_state["helion_lab_scrub_idx"] = nxt
        if nxt >= n - 1:
            st.session_state[_SS_PLAYING] = False
            playing = False

    idx = ranged_slider(
        "Pulse sample (scrubber) [—]",
        0, n - 1, None, 1,
        key="helion_lab_scrub_idx",
        help="Scrub the cached trajectory. Play/Step move this index.",
    )
    idx = int(idx)
    st.session_state[_SS_INDEX] = idx

    stage = run.stages[idx]
    st.caption(f"t = {run.t_us[idx]:.3f} µs · stage **{stage}**")
    _render_stage_indicator(stage)

    ghost = _ss_get(_SS_GHOST)
    if not isinstance(ghost, GhostOverlay):
        ghost = None

    render_plotly_chart(_hero_figure(run, idx, ghost), use_container_width=True)
    render_plotly_chart(_energy_figure(run, idx), use_container_width=True)
    render_plotly_chart(_ratio_figure(run, idx, ghost), use_container_width=True)
    _render_mode1_kpis(run, idx)

    st.session_state["helion_lab_active_run"] = run
    st.session_state["helion_lab_gap_ceilings"] = ceilings
    st.session_state[_SS_INDEX] = idx

    if playing and idx < n - 1:
        st.rerun()
    return run


# ---------------------------------------------------------------------------
# Public entry
# ---------------------------------------------------------------------------

def render_pulse_lab(
    params: SinglePulseParams,
    *,
    faithful_result: SinglePulseRunResult,
    ceilings: GapCeilingBundle | None = None,
    mode: str | None = None,
) -> PulseLabRun | None:
    """Two-mode Helion lab. Mode owns the screen; record lives in the caller expander."""
    if ceilings is None:
        ceilings = compute_gap_ceilings(faithful_result, params)
    st.session_state["helion_lab_gap_ceilings"] = ceilings

    if mode is None:
        if _SS_MODE not in st.session_state:
            st.session_state[_SS_MODE] = MODE_RUN
        mode = st.radio(
            "Helion mode",
            options=(MODE_RUN, MODE_GAP),
            key=_SS_MODE,
            horizontal=True,
        )

    # Seed Mode 2 defaults once.
    d = default_mode2_settings()
    if KEY_EQ not in st.session_state:
        st.session_state[KEY_EQ] = d.eq_mult
    if KEY_CONF not in st.session_state:
        st.session_state[KEY_CONF] = d.conf_mult
    if KEY_E_CAP not in st.session_state:
        st.session_state[KEY_E_CAP] = d.e_cap_j / 1e6

    if mode == MODE_GAP:
        settings = render_mode2_sliders(ceilings)
        _render_mode2_readout(settings, params, ceilings)
        # Keep a Faithful active run for ledger identity tests when Mode 2 is open.
        run = get_or_run_lab(
            params, assumption=_ASSUMPTION_FAITHFUL, settings=settings,
        )
        st.session_state["helion_lab_active_run"] = run
        return run

    settings = read_mode2_settings()
    return _render_mode1_player(params, settings, faithful_result, ceilings)
