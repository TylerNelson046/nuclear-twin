# ui/helion_sections.py — Five-beat Helion narrative over the single engine.
#
# The live page is one guided walkthrough (HelionTwoModeSpec.md presentation).
# Every number flows through sim_runner / physics/helion. This module owns the
# faithful snapshot and the beat orchestration; chart helpers live in helion_panel.

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import streamlit as st

import config as cfg
from physics.helion.gain import DualGain
from physics.helion.params import SinglePulseParams
from physics.helion.single_pulse import PulsePhaseId
from sim_runner import (
    SinglePulseRunResult,
    cycle_budget_for,
    dual_gain_for,
    nominal_single_pulse_params,
    run_mode_a,
)
from ui.helion_lever_cards import LEVER_CARDS
from ui.helion_modes import POLARIS
from ui.helion_net_energy_bar import render_net_energy_bar
from ui.helion_panel import (
    BurnPeakDiagnostics,
    _fmt_sci,
    _render_contested_ratios,
    _render_eta_circuit_slider,
    _render_exploration_lever_charts,
    _render_lackner_dispute,
    _render_recovery_approach_curve,
    _render_trajectory_plots,
    extract_burn_peak_diagnostics,
    render_helion_pulse_kpis,
)
from ui.info_blurbs import blurb

# UI sampling resolution (display only — NOT a physics constant).
_SECTION_N_POINTS = 240

POLARIS_SECTION_DISCLAIMER = (
    "Faithful 0D limit. The T_i/T_e ratio is SEEDED at merge (v_merge·f_merge) and "
    "then evolves by classical [H-9] equipartition — the model cannot generate a "
    "sustained high ratio, only inherit and erode the seeded one. There is deliberately "
    "no T_i/T_e slider: its absence is the point. This independently reproduces Lackner "
    "(S5); it is a limitation of the 0D framework, not a verdict on device viability."
)

HYPOTHETICAL_SECTION_DISCLAIMER = (
    "Exploration mode — Helion's published counter-argument rendered as bounded, "
    "sourced, conditional parameterization. Every lever is an IF/assuming input, not a "
    "model output. The held T_i/T_e ratio represents what 2D/3D profile & kinetic "
    "physics is *claimed* to sustain against equipartition (Lackner-contested, S5/S6); "
    "0D cannot produce it. The goal is to LOCATE where the argument would close — the "
    "engine never manufactures Q_eng ≥ 1."
)


def _burn_indices(result: SinglePulseRunResult) -> list[int]:
    sched = result.schedule
    return [
        k for k, tk in enumerate(result.t)
        if sched.phase_at(float(tk)) == PulsePhaseId.BURN
    ]


def burn_window_ratio(result: SinglePulseRunResult) -> tuple[float, float]:
    """T_i/T_e at start-of-burn and end-of-burn from the run's own traces ([H-7]/[H-8])."""
    idx = _burn_indices(result)
    tr = getattr(result, "traces", None)
    if not idx or tr is None:
        return float("nan"), float("nan")
    return float(tr.T_ratio[idx[0]]), float(tr.T_ratio[idx[-1]])


@dataclass(frozen=True)
class PolarisSnapshot:
    params: SinglePulseParams
    result: SinglePulseRunResult
    diag: BurnPeakDiagnostics
    gain: DualGain                 # parasitic inactive ⇒ Q_eng_system == 0
    ratio_burn_start: float
    ratio_burn_end: float
    tau_ei_s: float
    t_hold_s: float


def compute_polaris_snapshot(
    params: SinglePulseParams,
    *,
    eta_circuit: float = 0.0,
) -> PolarisSnapshot:
    """Faithful single-pulse run: tie_te_mode='seeded', POLARIS, parasitic inactive.

    Decision 8 / Phase E: Faithful always pins ``eta_circuit = 0``. The keyword is
    accepted for call-site compatibility but ignored — exploration levers never move
    the Faithful Beat / Polaris snapshot results.
    """
    _ = float(eta_circuit)  # ignored — Faithful lock (Decision 8)
    p = params.model_copy(update={"n_points": _SECTION_N_POINTS})
    result = run_mode_a(
        p,
        profile=POLARIS,
        tie_te_mode="seeded",
        lever_overrides={"eta_circuit": float(cfg.ETA_CIRCUIT_DEFAULT)},
    )
    diag = extract_burn_peak_diagnostics(result)
    gain = dual_gain_for(result)                       # parasitic_active=False (default)
    rs, re = burn_window_ratio(result)
    ts = result.timescales
    return PolarisSnapshot(
        params=p,
        result=result,
        diag=diag,
        gain=gain,
        ratio_burn_start=rs,
        ratio_burn_end=re,
        tau_ei_s=float(ts.tau_ei),
        t_hold_s=float(result.schedule.t_hold),
    )


def _render_section_kpi_block(
    result: SinglePulseRunResult,
    diag: BurnPeakDiagnostics,
    *,
    dual_gain: DualGain | None,
    key_prefix: str,
    after_kpis: Any | None = None,
    hide_q_eng_headline: bool = False,
) -> None:
    """Net-energy bar (top), headline KPIs, then collapsible detail sections.

    ``hide_q_eng_headline`` drops Q_eng from the headline row for callers that already
    display it with fuller context immediately above (beat ③), so the same number is not
    printed twice on one screen. Display only — the value and its [H-15] seam are
    unchanged either way.
    """
    budget = cycle_budget_for(result)
    bar_gain = dual_gain if dual_gain is not None else dual_gain_for(result)
    render_net_energy_bar(budget, bar_gain, key_prefix=key_prefix)
    render_helion_pulse_kpis(diag, hide_q_eng_headline=hide_q_eng_headline)
    if after_kpis is not None:
        after_kpis()


# ===========================================================================
# Single-mode educational narrative — the five-beat "Lackner dispute" page.
#
# The five beats:
#   ① How the FRC works        — technology (real modeled pulse)
#   ② The Lackner critique      — P_ei vs P_fus + ratio collapse (from our engine)
#   ③ The 0D result             — Q_sci ≈ 9e-4, fusion ~1000× too small
#   ④ Helion's rebuttals modeled — sourced levers + approach curve
#   ⑤ Why 0D can't settle it     — kinetic/profile/MHD physics outside scope
# ===========================================================================

_NARR_INIT_KEY = "_helion_narrative_inited"


def _narrative_base_params() -> SinglePulseParams:
    """Nominal single-pulse params used for every beat (lever-independent)."""
    return nominal_single_pulse_params()


def _ensure_faithful_snapshot(
    params: SinglePulseParams, *, force: bool = False,
) -> PolarisSnapshot:
    """Faithful (seeded, Polaris) snapshot — always pins η_circuit = 0 (Decision 8)."""
    pinned = float(cfg.ETA_CIRCUIT_DEFAULT)
    snap = st.session_state.get("polaris_snapshot")
    cached_eta = st.session_state.get("polaris_snapshot_eta_circuit")
    if force or snap is None or cached_eta != pinned:
        snap = compute_polaris_snapshot(params, eta_circuit=pinned)
        st.session_state["polaris_snapshot"] = snap
        st.session_state["polaris_snapshot_eta_circuit"] = pinned
    return snap


def _phase_blurb_key(phase_id: str) -> str:
    return f"helion_phase_{phase_id}"


def _render_pulse_anatomy(result: SinglePulseRunResult) -> None:
    """Phase-stepper view of the existing pulse narration map."""
    st.subheader("Pulse anatomy")
    st.caption(
        "Formation → Compression → Burn → Expansion → Recovery on the same pulse trace. "
        "Each step highlights which [H-n] terms are live in that phase."
    )
    physical = [e for e in result.phase_events if not e.collapsed]
    phase_map = {e.phase_id: e for e in physical}
    sequence = (
        ("formation", "Formation", None),
        ("compression", "Compression", phase_map.get("compression")),
        ("burn", "Burn", phase_map.get("burn")),
        ("expansion", "Expansion", phase_map.get("expansion")),
        ("recovery", "Recovery", None),
    )
    tabs = st.tabs([label for _, label, _ in sequence])
    for tab, (phase_id, label, event) in zip(tabs, sequence):
        with tab:
            st.markdown(blurb(_phase_blurb_key(phase_id)))
            if event is None:
                if phase_id == "formation":
                    formation = next((e for e in result.phase_events if e.phase_id == "formation"), None)
                    if formation is not None:
                        st.caption(formation.role)
                else:
                    recovery = next((e for e in result.phase_events if e.phase_id == "recovery"), None)
                    if recovery is not None:
                        st.caption(recovery.role)
                continue
            duration_us = 1.0e6 * (event.t_end_s - event.t_start_s)
            st.caption(
                f"{label} window: {event.t_start_s * 1.0e6:.1f}-{event.t_end_s * 1.0e6:.1f} µs "
                f"({duration_us:.1f} µs)"
            )
            if event.active_equations:
                st.markdown(
                    "**Active terms:** " + ", ".join(event.active_equations)
                )
            if event.driver:
                st.markdown(f"**Driver:** {event.driver}")
            if event.role:
                st.markdown(f"**What this phase is doing:** {event.role}")


def render_helion_narrative_sidebar() -> None:
    """Light sidebar for the single-mode narrative.

    The faithful pulse auto-computes on load. Beat-④ exploration controls drive the
    comparison charts live on rerun.
    """
    # One-time: seed the contested-ratio dial at its ceiling so the rebuttals demo opens
    # on the "IF the high ratio holds" case rather than the collapsed floor.
    if not st.session_state.get(_NARR_INIT_KEY):
        st.session_state["helion_lever_ti_te"] = cfg.TI_TE_RATIO_CEILING
        st.session_state[_NARR_INIT_KEY] = True

    st.markdown("**Helion's rebuttal levers**")
    st.caption(
        "Conditional (IF) inputs on the same engine — not model predictions. These live "
        "controls drive the **lever cards and comparison charts in beat ④**. They do not "
        "touch the faithful baseline in beats ①–③. Each bound is Helion's own published "
        "figure, so the demo can trend toward the net-energy line without being able to "
        "fake crossing it."
    )
    st.slider(
        "η_recover — Direct conversion efficiency [—]",
        cfg.ETA_RECOVER_SWEEP_FLOOR, cfg.ETA_RECOVER_CEILING,
        key="helion_lever_eta_recover", step=0.01,
        help="Direct conversion efficiency (η_recover) — L1 (S1/S2/S3). Hard-capped "
             "at 0.95 — Helion's own stated breakeven-recovery threshold — so the demo "
             "trends toward but cannot fake Q_eng = 1. ⚠ Helion's direct energy "
             "conversion efficiency is proprietary and not modelled. This is a "
             "hypothetical input only.",
    )
    st.slider(
        "T_i/T_e — Ion vs electron temp ratio [—]",
        cfg.TI_TE_RATIO_FLOOR, cfg.TI_TE_RATIO_CEILING,
        key="helion_lever_ti_te", step=0.1,
        help="L3 (S6; contested by Lackner S5). An assumption injection that OVERRIDES the "
             "[H-9] equipartition collapse — never a model output.",
    )
    st.slider(
        "f_rep — Repetition rate [Hz]",
        cfg.F_REP_DEFAULT_HZ, cfg.F_REP_CEILING_HZ,
        key="helion_lever_f_rep", step=0.1,
        help="L2 (S7/S8). Raises AVERAGE power only — per-pulse Q_eng is invariant under it.",
    )
    # Slider label carries the plain-language name — no duplicate heading.
    _render_eta_circuit_slider()
    st.caption(
        "Exploration-only. Faithful baseline pins η_circuit = 0 (Decision 8); moving "
        "this slider never changes the Faithful ledger."
    )


def _render_beat_tech(faithful: PolarisSnapshot) -> None:
    st.header("① How the Helion FRC works")
    st.markdown(blurb("helion_beat_tech"))
    _render_trajectory_plots(faithful.result)
    st.divider()
    _render_pulse_anatomy(faithful.result)


def _render_beat_critique(faithful: PolarisSnapshot) -> None:
    st.header("② The Lackner critique — what's disputed")
    st.markdown(blurb("helion_beat_critique"))
    _render_lackner_dispute()
    _render_contested_ratios(faithful.result, faithful.diag)
    st.info(POLARIS_SECTION_DISCLAIMER)


def _render_beat_0d_demo(faithful: PolarisSnapshot) -> None:
    st.header("③ The 0D result — fusion is orders of magnitude too small")
    st.markdown(blurb("helion_beat_0d_demo"))
    q_sci = float(faithful.diag.Q_sci)
    shortfall = (1.0 / q_sci) if q_sci > 0.0 else float("inf")
    cols = st.columns(3)
    cols[0].metric(
        "Q sci (fusion ÷ heating)",
        _fmt_sci(q_sci, 2),
        help=blurb("helion_kpi_q_sci") or None,
    )
    cols[1].metric(
        "Fusion shortfall vs breakeven",
        f"~{shortfall:,.0f}×" if math.isfinite(shortfall) else "—",
        help="How many times larger the fusion yield would have to be for Q_sci to reach "
             "1 (i.e. 1 / Q_sci). This is the headline finding of the faithful 0D run: "
             "fusion is not a little short, it is short by orders of magnitude.",
    )
    cols[2].metric(
        "Q eng (recovered ÷ input)",
        f"{float(faithful.diag.Q_eng):.4f}",
        help=blurb("helion_kpi_q_eng_detail") or None,
    )
    st.caption(
        "Read these together: **Q_sci** is the fusion story and it is negligible here. "
        "**Q_eng** is well above Q_sci only because it is almost entirely *magnetic "
        "compression-recovery* — energy handed back by the coils, not made by fusion. "
        "Neither reaches 1 in this closure."
    )
    st.divider()
    # Q_eng is already the third metric above, with fuller framing — don't print it twice.
    _render_section_kpi_block(
        faithful.result, faithful.diag, dual_gain=faithful.gain, key_prefix="faithful",
        hide_q_eng_headline=True,
    )
    st.warning(blurb("helion_ti_te_caveat"))


def _render_lever_rebuttal_cards() -> None:
    """Each L1–L4 rebuttal as narrative: Helion's claim + source + the opposing view.
    Surfaces the LeverCard quote/opposing-view copy (previously data-only)."""
    st.markdown("**Helion's rebuttals, one per lever**")
    for card in LEVER_CARDS:
        with st.expander(
            f"{card.lever_id} — {card.name}   ·   couples into {card.h_eq}"
        ):
            st.markdown(
                f"**Helion's claim** ({', '.join(card.sources)}): {card.helion_quote}"
            )
            st.markdown(f"**Couples into the model:** {card.couples}")
            st.markdown(
                f"**Opposing view** ({', '.join(card.opposing_sources)}): "
                f"{card.opposing_view}"
            )
            if not card.moves_per_pulse_qeng:
                st.caption(
                    "⚠ Does **not** raise per-pulse Q_eng in this model — see opposing view."
                )


def _render_beat_rebuttals(base_params: SinglePulseParams) -> None:
    st.header("④ Helion's rebuttals, modeled")
    st.markdown(blurb("helion_beat_rebuttals"))
    # The "every lever is a conditional IF" contract governs the levers below, so it is
    # stated here — where the reader meets them — rather than at the foot of the beat.
    st.info(HYPOTHETICAL_SECTION_DISCLAIMER)
    _render_lever_rebuttal_cards()
    st.divider()
    _render_recovery_approach_curve(base_params)
    _render_exploration_lever_charts(base_params)


def _render_beat_why_0d() -> None:
    st.header("⑤ Why 0D can't settle it")
    st.markdown(blurb("helion_beat_why_0d"))


# Reading map — orientation only. Every claim here restates a beat below; it introduces
# no number and no framing that the beat blurbs and [H-n] engine do not already carry.
_READING_MAP_MD = (
    "**How to read this page** — five beats, top to bottom. Numbers update live; "
    "hover any metric for a plain-language explanation of what it means.\n\n"
    "| | Beat | What it answers |\n"
    "|---|---|---|\n"
    "| ① | How the FRC works | What the machine does, shown on one real modeled pulse |\n"
    "| ② | The Lackner critique | What is actually disputed, reproduced from our own engine |\n"
    "| ③ | The 0D result | What the faithful model returns — and how far short fusion falls |\n"
    "| ④ | Helion's rebuttals | How far Helion's own stated levers close the gap |\n"
    "| ⑤ | Why 0D can't settle it | Which physics this framework leaves out, and why that matters |\n"
)


def _render_reading_map() -> None:
    """Orientation block for the walkthrough — presentation only."""
    st.markdown(_READING_MAP_MD)
    st.caption(
        "The levers in the sidebar drive beat ④ only; beats ①–③ are the faithful "
        "baseline and do not move."
    )


def render_helion_narrative() -> None:
    """Single-mode educational Helion page — the five-beat Lackner-dispute walkthrough.

    Auto-computes the faithful snapshot on first load (lever-independent; Decision 8
    pins η_circuit = 0), then renders beats ①–⑤ top to bottom. The rebuttal levers in
    the sidebar drive beat ④'s comparison charts live on rerun; nothing forces the
    reader to click Run. Faithful beats never read the session η_circuit slider."""
    params = _narrative_base_params()
    faithful = _ensure_faithful_snapshot(params)

    st.markdown(blurb("helion_intro"))
    _render_reading_map()
    st.divider()
    _render_beat_tech(faithful)
    st.divider()
    _render_beat_critique(faithful)
    st.divider()
    _render_beat_0d_demo(faithful)
    st.divider()
    _render_beat_rebuttals(params)
    st.divider()
    _render_beat_why_0d()
