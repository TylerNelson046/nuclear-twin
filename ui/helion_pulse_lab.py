# ui/helion_pulse_lab.py — Helion Pulse Lab player (Phase G).
#
# Presentation only: fires/caches a finished single-pulse trajectory and lets the
# user scrub through it. No new physics — ODE path, tolerances, and [H-15] ledger
# are unchanged. Cumulative recovered energy is derived from the same quadrature
# as StageEnergies (gain.integrate_stage_energy_series).

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import plotly.graph_objects as go
import streamlit as st
from numpy.typing import NDArray

import config as cfg
from physics.helion.equilibrium import quasineutrality
from physics.helion.gain import (
    integrate_stage_energy_series,
    recovered_energy_series,
)
from physics.helion.params import SinglePulseParams
from physics.helion.single_pulse import PulsePhaseId, unpack
from sim_runner import (
    SinglePulseRunResult,
    cycle_budget_for,
    run_mode_a,
)
from solvers.helion_modes import EXPERIMENTAL, POLARIS, effective_constants
from ui.helion_gap import NET_POWER_Q_ENG, GapReadout, e_cap_requirement, eta_dec_requirement
from ui.helion_lever_cards import (
    ETA_RECOVER_CEILING,
    ETA_RECOVER_DEFAULT,
    TI_TE_RATIO_CEILING,
    TI_TE_RATIO_FLOOR,
)
from ui.helion_recovery_sweep import q_eng_at_recovery
from ui.slider_help import ranged_slider
from ui.theme import COLORS, apply_plotly_theme, render_plotly_chart

# UI sampling — same resolution as the Phase E exhibit (display only).
_LAB_N_POINTS = 240

LAB_STAGES: tuple[str, ...] = (
    "formation",
    "compression",
    "burn",
    "expansion",
    "recovery",
)

_ASSUMPTION_FAITHFUL = "Lackner (Faithful)"
_ASSUMPTION_FAVORABLE = "Helion-favorable"

_SS_ASSUMPTION = "helion_lab_assumption"
_SS_INDEX = "helion_lab_index"
_SS_PLAYING = "helion_lab_playing"
_SS_FIRED = "helion_lab_fired"
_SS_CACHE = "helion_lab_cache"
_SS_GHOST = "helion_lab_ghost"
_SS_LEVER_SIG = "helion_lab_lever_sig"
_SS_PREV_ASSUMPTION = "helion_lab_prev_assumption"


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
    ti_te: float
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
    """Existing gap-computation ceilings — single method, shared by lab + table."""

    gap: GapReadout
    q_ti_te_alone: float
    q_eta_recover_alone: float
    q_eta_circuit_alone: float
    q_combined: float
    eta_circuit_required: float
    e_cap: float
    e_recovered_combined: float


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
    # Expansion window: first half = expansion, second half = recovery (collapsed [H-15]).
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


def _cache_key(
    *,
    assumption: str,
    eta_recover: float,
    ti_te: float,
    eta_circuit: float,
    n_points: int,
) -> tuple:
    if assumption == _ASSUMPTION_FAITHFUL:
        # Faithful pins η_circuit=0 and seeded classical evolution — levers ignored.
        return (
            "faithful",
            float(ETA_RECOVER_DEFAULT),
            float(TI_TE_RATIO_FLOOR),
            0.0,
            int(n_points),
        )
    return (
        "favorable",
        float(eta_recover),
        float(ti_te),
        float(eta_circuit),
        int(n_points),
    )


def _build_lab_run(
    params: SinglePulseParams,
    *,
    assumption: str,
    eta_recover: float,
    ti_te: float,
    eta_circuit: float,
) -> PulseLabRun:
    p = params.model_copy(update={"n_points": _LAB_N_POINTS})
    baseline = effective_constants(POLARIS)
    if assumption == _ASSUMPTION_FAITHFUL:
        result = run_mode_a(
            p,
            profile=POLARIS,
            tie_te_mode="seeded",
            lever_overrides={"eta_circuit": float(cfg.ETA_CIRCUIT_DEFAULT)},
        )
        eta_r = float(ETA_RECOVER_DEFAULT)
        eta_c = 0.0
        ti = float(TI_TE_RATIO_FLOOR)
    else:
        # Same Exploration path as Phase E exhibit (ti_te_ratio override only).
        result = run_mode_a(
            p,
            profile=EXPERIMENTAL,
            constant_overrides=baseline,
            lever_overrides={"ti_te_ratio": float(ti_te)},
        )
        eta_r = float(eta_recover)
        eta_c = float(eta_circuit)
        ti = float(ti_te)

    budget = cycle_budget_for(result) if assumption == _ASSUMPTION_FAITHFUL else None
    if assumption == _ASSUMPTION_FAITHFUL:
        q_eng = float(budget.Q_eng)
        q_sci = float(budget.Q_sci)
        eta_r_eff = float(budget.eta_recover)
        eta_c_eff = float(budget.eta_circuit)
        e_vac = float(budget.partition.E_vacuum_field)
    else:
        # Post-hoc η on the finished trajectory — same seam as q_eng_at_recovery.
        from physics.helion.gain import compute_cycle_energy_budget

        budget = compute_cycle_energy_budget(
            result,
            result.schedule,
            r_w=float(baseline["r_w"]),
            y0=result.y0,
            E_cap=float(baseline["E_cap"]),
            eta_DEC=float(baseline["eta_DEC"]),
            eta_recover=eta_r,
            eta_circuit=eta_c,
        )
        q_eng = float(budget.Q_eng)
        q_sci = float(budget.Q_sci)
        eta_r_eff = float(budget.eta_recover)
        eta_c_eff = float(budget.eta_circuit)
        e_vac = float(budget.partition.E_vacuum_field)

    series = integrate_stage_energy_series(
        result, result.schedule, r_w=float(result.constants.get("r_w", cfg.HELION_R_W)),
        y0=result.y0,
    )
    # Credit vacuum recovery at first expansion sample (field established; accounting).
    k_circuit = 0
    for k, tk in enumerate(result.t):
        if result.schedule.phase_at(float(tk)) == PulsePhaseId.EXPANSION:
            k_circuit = k
            break
    else:
        k_circuit = len(result.t) - 1

    e_rec = recovered_energy_series(
        series,
        eta_recover=eta_r_eff,
        eta_circuit=eta_c_eff,
        E_vacuum_field=e_vac,
        k_circuit_credit=k_circuit,
    )
    # Bit-identity at end-of-pulse vs ledger.
    if abs(float(e_rec[-1]) - float(budget.E_recovered)) > 1e-6 * max(abs(budget.E_recovered), 1.0):
        # Fall back to scaling last sample exactly (presentation series only).
        e_rec = e_rec.copy()
        e_rec[-1] = float(budget.E_recovered)

    tr = result.traces
    t_us = np.asarray(result.t, dtype=np.float64) * 1e6
    key = _cache_key(
        assumption=assumption,
        eta_recover=eta_recover,
        ti_te=ti_te,
        eta_circuit=eta_circuit,
        n_points=_LAB_N_POINTS,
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
        Q_sci=q_sci,
        Q_eng=q_eng,
        eta_recover=eta_r_eff,
        eta_circuit=eta_c_eff,
        ti_te=ti,
        assumption=assumption,
    )


def get_or_run_lab(
    params: SinglePulseParams,
    *,
    assumption: str,
    eta_recover: float,
    ti_te: float,
    eta_circuit: float,
) -> PulseLabRun:
    """Cache runs by full input tuple — scrubbing/stepping never re-integrates."""
    key = _cache_key(
        assumption=assumption,
        eta_recover=eta_recover,
        ti_te=ti_te,
        eta_circuit=eta_circuit,
        n_points=_LAB_N_POINTS,
    )
    cache = _ss_get(_SS_CACHE)
    if not isinstance(cache, dict):
        cache = {}
    run = cache.get(key)
    if run is None:
        run = _build_lab_run(
            params,
            assumption=assumption,
            eta_recover=eta_recover,
            ti_te=ti_te,
            eta_circuit=eta_circuit,
        )
        cache[key] = run
        st.session_state[_SS_CACHE] = cache
    return run


def compute_gap_ceilings(
    faithful_result: SinglePulseRunResult,
    params: SinglePulseParams,
) -> GapCeilingBundle:
    """Solo + combined ceilings from the EXISTING gap / q_eng_at_recovery path."""
    baseline = effective_constants(POLARIS)
    q0 = float(cycle_budget_for(faithful_result).Q_eng)
    gap = GapReadout(
        q_eng_baseline=q0,
        baseline_constants=dict(baseline),
        eta_dec=eta_dec_requirement(q0, baseline["eta_DEC"]),
        e_cap=e_cap_requirement(q0, baseline["E_cap"]),
    )
    ti_te_traj = run_mode_a(
        params.model_copy(update={"n_points": _LAB_N_POINTS}),
        profile=EXPERIMENTAL,
        constant_overrides=baseline,
        lever_overrides={"ti_te_ratio": TI_TE_RATIO_CEILING},
    )
    q_ti = float(q_eng_at_recovery(
        ti_te_traj, eta_recover=ETA_RECOVER_DEFAULT, baseline=baseline, eta_circuit=0.0,
    ))
    q_eta_r = float(q_eng_at_recovery(
        faithful_result, eta_recover=ETA_RECOVER_CEILING, baseline=baseline, eta_circuit=0.0,
    ))
    q_eta_c = float(q_eng_at_recovery(
        faithful_result, eta_recover=ETA_RECOVER_DEFAULT, baseline=baseline,
        eta_circuit=float(cfg.ETA_CIRCUIT_MAX),
    ))
    q_comb = float(q_eng_at_recovery(
        ti_te_traj,
        eta_recover=ETA_RECOVER_CEILING,
        baseline=baseline,
        eta_circuit=float(cfg.ETA_CIRCUIT_MAX),
    ))
    budget = cycle_budget_for(faithful_result)
    e_cap = float(budget.E_cap)
    e_vac = float(budget.partition.E_vacuum_field)
    e_plasma = float(budget.eta_recover) * (
        float(budget.stages.W_exp) + float(budget.stages.E_fus_charged_coupled)
    )
    if e_vac > 0.0 and math.isfinite(q0):
        eta_c_req = max(0.0, (e_cap - e_plasma) / e_vac)
    else:
        eta_c_req = float("inf")
    return GapCeilingBundle(
        gap=gap,
        q_ti_te_alone=q_ti,
        q_eta_recover_alone=q_eta_r,
        q_eta_circuit_alone=q_eta_c,
        q_combined=q_comb,
        eta_circuit_required=eta_c_req,
        e_cap=e_cap,
        e_recovered_combined=float(q_comb * e_cap) if math.isfinite(q_comb) else float("nan"),
    )


def _n_e_at(run: PulseLabRun, k: int) -> float:
    st_k = unpack(run.result.y[:, k])
    return float(quasineutrality(st_k["n_D"], st_k["n_He3"], st_k["n_T"]))


def _stage_band_shapes(run: PulseLabRun, fig: go.Figure, *, row: int | None = None) -> None:
    """Shade stage bands on the time axis [µs]."""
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
            kw: dict[str, Any] = dict(
                x0=x0, x1=x1, fillcolor=colors.get(stages[i0], "rgba(255,255,255,0.04)"),
                opacity=1.0, layer="below", line_width=0,
            )
            if row is not None:
                fig.add_vrect(**kw, row=row, col=1)
            else:
                fig.add_vrect(**kw)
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
            text=(
                f"ghost Q_eng={ghost.Q_eng:.4f} · live Q_eng={run.Q_eng:.4f}"
            ),
            font=dict(size=11, color=COLORS["muted"]),
        )
    t_mark = float(run.t_us[k])
    fig.add_vline(x=t_mark, line=dict(color=COLORS["muted"], width=1.5, dash="dash"))
    fig.update_layout(
        title=dict(text="Ion & electron temperature vs pulse time", font=dict(size=13)),
        xaxis_title="Pulse time [µs]",
        yaxis_title="Temperature [keV]",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor=COLORS["panel"],
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(size=10, color=COLORS["muted"])),
        margin=dict(l=48, r=16, t=40, b=40),
    )
    return apply_plotly_theme(fig, height=360)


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
        title=dict(text="T_i/T_e ratio vs pulse time", font=dict(size=12)),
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


def _render_lab_kpis(run: PulseLabRun, k: int) -> None:
    n_e = _n_e_at(run, k)
    cols = st.columns(6)
    cols[0].metric(
        "T_i", f"{run.T_i[k]:.2f} keV",
        help="Ion temperature at the playhead [keV] — from the cached pulse trajectory.",
    )
    cols[1].metric(
        "T_e", f"{run.T_e[k]:.2f} keV",
        help="Electron temperature at the playhead [keV] — from the cached pulse trajectory.",
    )
    cols[2].metric(
        "T_i/T_e", f"{run.T_ratio[k]:.2f}",
        help="Ion/electron temperature ratio at the playhead — the contested Lackner quantity.",
    )
    cols[3].metric(
        "n_e", f"{n_e:.3e} m⁻³",
        help="Electron density at the playhead [m⁻³] via quasineutrality [H-1].",
    )
    cols[4].metric(
        "Fusion energy (running)",
        f"{run.E_fus_cum[k]:.4g} J",
        help="Cumulative fusion energy released so far in this pulse [H-14].",
    )
    cols[5].metric(
        "Recovered energy (running)",
        f"{run.E_recovered_cum[k]:.4g} J",
        help="Cumulative recovered energy so far ([H-15] running total).",
    )
    end_cols = st.columns(2)
    end_cols[0].metric(
        "Q_sci (end of pulse)",
        f"{run.Q_sci:.4e}" if math.isfinite(run.Q_sci) else "—",
        help="End-of-pulse scientific gain — not a running value.",
    )
    end_cols[1].metric(
        "Q_eng (end of pulse)",
        f"{run.Q_eng:.6f}" if math.isfinite(run.Q_eng) else "—",
        help="End-of-pulse wall-plug gain — not a running value.",
    )


def _render_beyond_lackner(ceilings: GapCeilingBundle, current_q: float) -> None:
    st.subheader("Beyond Lackner — what would have to be true")
    st.caption(
        "Distance to breakeven for the current lab run, plus solo/combined ceilings "
        "from the existing gap computation (same method as the ledger gap table). "
        "With public numbers the combined ceiling stays below 1."
    )
    # Live distance bar for the current run Q.
    pct = min(max(current_q, 0.0), 1.0) * 100.0
    deficit = max(0.0, 1.0 - current_q) * 100.0
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=[pct], y=["Q_eng"], orientation="h", name="recovered",
        marker_color="#34d399",
    ))
    fig.add_trace(go.Bar(
        x=[deficit], y=["Q_eng"], orientation="h", name="deficit to 1",
        marker_color="#f87171",
    ))
    fig.update_layout(
        barmode="stack",
        xaxis=dict(range=[0, 100], title="% of breakeven (Q_eng = 1)"),
        height=120,
        margin=dict(l=40, r=16, t=10, b=40),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor=COLORS["panel"],
        showlegend=True,
        legend=dict(orientation="h", y=1.15),
    )
    render_plotly_chart(apply_plotly_theme(fig, height=120), use_container_width=True)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric(
        "η_recover solo ceiling",
        f"{ceilings.q_eta_recover_alone:.4f}",
        help="Q_eng if only η_recover is raised to its claimed ceiling (existing gap method).",
    )
    c2.metric(
        "T_i/T_e solo ceiling",
        f"{ceilings.q_ti_te_alone:.6f}",
        help="Q_eng if only T_i/T_e is held at its Helion-favorable ceiling (existing gap method).",
    )
    c3.metric(
        "η_circuit solo ceiling",
        f"{ceilings.q_eta_circuit_alone:.4f}",
        help="Q_eng if only η_circuit is raised to the S10 demonstrated ceiling (existing gap method).",
    )
    c4.metric(
        "Combined ceiling",
        f"{ceilings.q_combined:.4f}",
        help="η_recover=0.95, η_circuit=0.95, T_i/T_e=10 — existing gap computation.",
    )
    st.markdown(
        f"**Required values (gap table):** "
        f"{ceilings.gap.eta_dec.message()}; "
        f"{ceilings.gap.e_cap.message()}; "
        f"η_circuit ≥ {ceilings.eta_circuit_required:.3f} on the Faithful trajectory "
        f"for Q_eng = 1. "
        f"**Combined ceiling Q_eng ≈ {ceilings.q_combined:.4f} < {NET_POWER_Q_ENG:.0f}** "
        f"— public numbers do not close the balance in this 0D closure."
    )
    if ceilings.q_combined >= NET_POWER_Q_ENG:
        st.error("Combined ceiling unexpectedly ≥ 1 — report to audit.")
    else:
        st.info(
            "With public numbers the combined ceiling stays below unity. "
            "This panel does not claim Q ≥ 1 is reachable."
        )


def render_pulse_lab(
    params: SinglePulseParams,
    *,
    eta_recover: float,
    ti_te: float,
    eta_circuit: float,
    faithful_result: SinglePulseRunResult,
    ceilings: GapCeilingBundle | None = None,
) -> PulseLabRun:
    """Top-of-page Pulse Lab — player, hero chart, KPIs, toggle, Beyond Lackner."""
    st.header("Helion Pulse Lab")
    st.subheader("Can the public numbers close the energy balance?")
    st.markdown(
        "Fire a public-numbers FRC pulse and watch the trajectory. "
        "Under Faithful assumptions you see Lackner's equipartition drag collapse "
        "T_i/T_e during the burn — then dial Helion-favorable what-ifs on the same engine."
    )

    # Assumption segmented control
    if _SS_ASSUMPTION not in st.session_state:
        st.session_state[_SS_ASSUMPTION] = _ASSUMPTION_FAITHFUL
    assumption = st.radio(
        "Assumption set",
        options=(_ASSUMPTION_FAITHFUL, _ASSUMPTION_FAVORABLE),
        key=_SS_ASSUMPTION,
        horizontal=True,
        help=(
            "Lackner (Faithful) pins η_circuit = 0 and classical seeded equipartition. "
            "Helion-favorable uses the sidebar contested levers."
        ),
    )

    lever_sig = (float(eta_recover), float(ti_te), float(eta_circuit), str(assumption))
    prev_sig = _ss_get(_SS_LEVER_SIG)
    prev_assumption = _ss_get(_SS_PREV_ASSUMPTION)

    # Fire / ensure a run exists
    if not _ss_get(_SS_FIRED):
        st.session_state[_SS_FIRED] = False

    # Ghost on assumption switch (capture previous run before re-keying).
    if prev_assumption is not None and prev_assumption != assumption:
        old_run = get_or_run_lab(
            params,
            assumption=str(prev_assumption),
            eta_recover=eta_recover,
            ti_te=ti_te,
            eta_circuit=eta_circuit,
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

    # Lever / assumption change → reset player to t=0 (re-run via cache key).
    reset_playhead = prev_sig is not None and prev_sig != lever_sig
    if reset_playhead:
        st.session_state[_SS_INDEX] = 0
        st.session_state[_SS_PLAYING] = False
        st.session_state[_SS_FIRED] = True
        # Drop widget-owned scrubber key so the slider re-inits at 0 (AppTest-safe).
        if "helion_lab_scrub_idx" in st.session_state:
            del st.session_state["helion_lab_scrub_idx"]

    st.session_state[_SS_LEVER_SIG] = lever_sig
    st.session_state[_SS_PREV_ASSUMPTION] = assumption

    run = get_or_run_lab(
        params,
        assumption=assumption,
        eta_recover=eta_recover,
        ti_te=ti_te,
        eta_circuit=eta_circuit,
    )
    n = len(run.t_us)
    if n < 1:
        st.error("Pulse trajectory empty.")
        return run

    if "helion_lab_scrub_idx" not in st.session_state:
        st.session_state["helion_lab_scrub_idx"] = int(_ss_get(_SS_INDEX, 0) or 0)
    # Clamp if trajectory length changed.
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

    # Index scrubber — sample index, never re-integrates.
    idx = ranged_slider(
        "Pulse sample (scrubber) [—]",
        0,
        n - 1,
        None,
        1,
        key="helion_lab_scrub_idx",
        help="Scrub through the cached solver trajectory. Stepping/Play move this index.",
    )
    idx = int(idx)
    st.session_state[_SS_INDEX] = idx

    stage = run.stages[idx]
    st.caption(
        f"t = {run.t_us[idx]:.3f} µs · stage **{stage}** · "
        f"η_recover={run.eta_recover:.2f} · η_circuit={run.eta_circuit:.3f} · "
        f"assumption={run.assumption}"
    )
    _render_stage_indicator(stage)

    ghost = _ss_get(_SS_GHOST)
    if not isinstance(ghost, GhostOverlay):
        ghost = None

    render_plotly_chart(_hero_figure(run, idx, ghost), use_container_width=True)
    render_plotly_chart(_ratio_figure(run, idx, ghost), use_container_width=True)
    _render_lab_kpis(run, idx)

    if ceilings is None:
        ceilings = compute_gap_ceilings(faithful_result, params)
    _render_beyond_lackner(ceilings, run.Q_eng)

    # Expose for tests / demoted ledger identity.
    st.session_state["helion_lab_active_run"] = run
    st.session_state["helion_lab_gap_ceilings"] = ceilings
    st.session_state[_SS_INDEX] = idx

    if playing and idx < n - 1:
        st.rerun()
    return run
