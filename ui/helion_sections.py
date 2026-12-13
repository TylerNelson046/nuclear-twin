# ui/helion_sections.py — Lackner exhibit over the single Helion engine.
#
# Phase E / Decision 8: one elegant exhibit. Preserve physics/helion/ and the
# Faithful η_circuit=0 pin. Dead cadence/recovery/system-power panels stay on
# disk (Phase F) but are not rendered here.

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
from ui.helion_gap import gap_to_net_power
from ui.helion_lever_cards import LEVER_CARDS
from ui.helion_modes import POLARIS
from ui.helion_net_energy_bar import render_net_energy_bar
from ui.helion_panel import (
    BurnPeakDiagnostics,
    _eta_frac_from_session,
    _fmt_sci,
    _render_contested_ratios,
    _render_eta_circuit_slider,
    _render_exploration_lever_charts,
    _render_lackner_dispute,
    extract_burn_peak_diagnostics,
    render_helion_pulse_kpis,
)
from ui.info_blurbs import blurb

# UI sampling resolution (display only — NOT a physics constant).
_SECTION_N_POINTS = 240

_NARR_INIT_KEY = "_helion_narrative_inited"
_PERSISTED_LEVERS_KEY = "helion_persisted_levers"

_LEVER_PERSIST_MAP: dict[str, str] = {
    "eta_recover": "helion_lever_eta_recover",
    "eta_circuit": "helion_lever_eta_circuit",
    "ti_te": "helion_lever_ti_te",
    "f_rep": "helion_lever_f_rep",
}

POLARIS_SECTION_DISCLAIMER = (
    "Faithful 0D limit. The T_i/T_e ratio is SEEDED at merge and then evolves by "
    "classical equipartition — the model cannot generate a sustained high ratio, only "
    "inherit and erode the seeded one. There is deliberately no T_i/T_e override in "
    "the Faithful ledger: its absence is the point. This independently reproduces "
    "Lackner (2026); it is a limitation of the 0D framework, not a verdict on device "
    "viability."
)

HYPOTHETICAL_SECTION_DISCLAIMER = (
    "Helion-favorable assumptions — bounded, sourced, conditional parameterization. "
    "Every lever is an IF/assuming input, not a model output. Holding a high T_i/T_e "
    "represents what 2D/3D profile & kinetic physics is *claimed* to sustain against "
    "equipartition; 0D cannot produce it. The goal is to LOCATE where the public "
    "argument would close — the engine never manufactures net electrical gain."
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
    """Net-energy bar (top), headline KPIs, then collapsible detail sections."""
    budget = cycle_budget_for(result)
    bar_gain = dual_gain if dual_gain is not None else dual_gain_for(result)
    render_net_energy_bar(budget, bar_gain, key_prefix=key_prefix)
    render_helion_pulse_kpis(
        diag,
        hide_q_eng_headline=hide_q_eng_headline,
        show_density_anchor_headline=True,
    )
    if after_kpis is not None:
        after_kpis()


def _narrative_base_params() -> SinglePulseParams:
    """Nominal single-pulse params used for the exhibit (lever-independent)."""
    return nominal_single_pulse_params()


def _ss_get(key: str, default: Any = None) -> Any:
    """session_state read that works under AppTest (no ``.get`` method there)."""
    if key in st.session_state:
        return st.session_state[key]
    return default


def _ensure_faithful_snapshot(
    params: SinglePulseParams, *, force: bool = False,
) -> PolarisSnapshot:
    """Faithful (seeded, Polaris) snapshot — always pins η_circuit = 0 (Decision 8)."""
    pinned = float(cfg.ETA_CIRCUIT_DEFAULT)
    snap = _ss_get("polaris_snapshot")
    cached_eta = _ss_get("polaris_snapshot_eta_circuit")
    if force or snap is None or cached_eta != pinned:
        snap = compute_polaris_snapshot(params, eta_circuit=pinned)
        st.session_state["polaris_snapshot"] = snap
        st.session_state["polaris_snapshot_eta_circuit"] = pinned
    return snap


# ---------------------------------------------------------------------------
# Lever persistence across family switches (non-widget keys)
# ---------------------------------------------------------------------------

def persist_helion_levers() -> None:
    """Copy current Helion lever widget values into non-widget session storage."""
    stored: dict[str, float] = {}
    for persist_key, widget_key in _LEVER_PERSIST_MAP.items():
        if persist_key in ("eta_recover", "eta_circuit"):
            default = (
                cfg.ETA_RECOVER_DEFAULT if persist_key == "eta_recover"
                else cfg.ETA_CIRCUIT_DEFAULT
            )
            stored[persist_key] = _eta_frac_from_session(widget_key, default)
        elif widget_key in st.session_state:
            stored[persist_key] = float(st.session_state[widget_key])
    if stored:
        st.session_state[_PERSISTED_LEVERS_KEY] = stored


def restore_helion_levers() -> None:
    """Sync persisted levers into widget keys before Helion widgets instantiate."""
    stored = _ss_get(_PERSISTED_LEVERS_KEY)
    if not isinstance(stored, dict):
        return
    for persist_key, widget_key in _LEVER_PERSIST_MAP.items():
        if persist_key not in stored:
            continue
        val = float(stored[persist_key])
        if persist_key in ("eta_recover", "eta_circuit"):
            # Widget storage is percent (cross-family convention).
            st.session_state[widget_key] = int(round(val * 100.0))
        else:
            st.session_state[widget_key] = val


def _eta_pct_slider(
    label: str,
    *,
    lo_frac: float,
    hi_frac: float,
    default_frac: float,
    key: str,
    help: str | None = None,
) -> float:
    """Efficiency slider labelled in %; returns dimensionless fraction."""
    raw = _ss_get(key, default_frac)
    try:
        raw_f = float(raw)
    except (TypeError, ValueError):
        raw_f = float(default_frac)
    if raw_f <= 1.0:
        st.session_state[key] = int(round(raw_f * 100.0))
    pct = st.slider(
        label,
        int(round(lo_frac * 100.0)),
        int(round(hi_frac * 100.0)),
        int(round(float(default_frac) * 100.0)),
        1,
        key=key,
        help=help,
        format="%d%%",
    )
    return float(pct) / 100.0


def render_helion_narrative_sidebar() -> None:
    """Sidebar for the Lackner exhibit — contested levers only (Decision 8).

    Exploration levers never move the Faithful ledger. State is mirrored into
    ``helion_persisted_levers`` so family switches do not reset T_i/T_e.
    """
    restore_helion_levers()

    # First visit with no persisted/widget state: open T_i/T_e at the Helion-favorable
    # ceiling. Never overwrite an already-set widget value or a restored persistence blob
    # (family-switch persistence / AppTest seeds must stick).
    if not _ss_get(_NARR_INIT_KEY):
        if (
            _PERSISTED_LEVERS_KEY not in st.session_state
            and "helion_lever_ti_te" not in st.session_state
        ):
            st.session_state["helion_lever_ti_te"] = cfg.TI_TE_RATIO_CEILING
        st.session_state[_NARR_INIT_KEY] = True

    st.markdown("**Contested levers**")
    st.caption(
        "Conditional (IF) inputs on the same engine — not model predictions. They "
        "drive the Helion-favorable column and lever cards only. They do **not** "
        "touch the Faithful ledger (η_circuit pinned at 0 there)."
    )
    _eta_pct_slider(
        "η_recover — Direct conversion efficiency [%]",
        lo_frac=cfg.ETA_RECOVER_SWEEP_FLOOR,
        hi_frac=cfg.ETA_RECOVER_CEILING,
        default_frac=cfg.ETA_RECOVER_DEFAULT,
        key="helion_lever_eta_recover",
        help=(
            "Direct conversion efficiency (η_recover). Hard-capped at 95% — Helion's "
            "own stated breakeven-recovery threshold. ⚠ Helion's direct energy "
            "conversion efficiency is proprietary and not modelled. This is a "
            "hypothetical input only."
        ),
    )
    st.slider(
        "T_i/T_e — Ion vs electron temp ratio [—]",
        cfg.TI_TE_RATIO_FLOOR, cfg.TI_TE_RATIO_CEILING,
        key="helion_lever_ti_te", step=0.1,
        help=(
            "Contested assumption (Lackner 2026). An assumption injection that "
            "OVERRIDES classical equipartition collapse — never a model output."
        ),
    )
    st.slider(
        "f_rep — Repetition rate [Hz]",
        cfg.F_REP_DEFAULT_HZ, cfg.F_REP_CEILING_HZ,
        key="helion_lever_f_rep", step=0.1,
        help=(
            "Average-power only — per-pulse Q_eng is invariant (ΔQ = 0). Shown so "
            "cadence claims are not confused with per-pulse gain."
        ),
    )
    _render_eta_circuit_slider()
    st.caption(
        "Exploration-only. Faithful baseline pins η_circuit = 0 (Decision 8); moving "
        "this slider never changes the Faithful ledger."
    )
    persist_helion_levers()


def _render_lever_assumption_cards() -> None:
    """Short L1 / L3 / η_circuit cards — Helion claim vs opposing view."""
    wanted = {"L1", "L3"}
    for card in LEVER_CARDS:
        if card.lever_id not in wanted:
            continue
        with st.expander(f"{card.lever_id} — {card.name}"):
            st.markdown(
                f"**Helion-favorable claim** ({', '.join(card.sources)}): "
                f"{card.helion_quote}"
            )
            st.markdown(
                f"**Opposing view** ({', '.join(card.opposing_sources)}): "
                f"{card.opposing_view}"
            )
    with st.expander("η_circuit — Magnetic circuit recovery"):
        st.markdown(
            f"**Helion-favorable claim** (S10): round-trip magnetic recovery up to "
            f"~{cfg.ETA_CIRCUIT_MAX * 100:.0f}% demonstrated; slider may explore up to "
            f"{cfg.ETA_CIRCUIT_SLIDER_MAX * 100:.1f}% (beyond demonstrated)."
        )
        st.markdown(
            "**Faithful lock:** η_circuit = 0 in the Lackner-faithful ledger so "
            "exploration never moves the baseline (Decision 8)."
        )


def _render_gap_table(params: SinglePulseParams) -> None:
    """'What would have to be true?' gap table from the analytic readout."""
    gap = gap_to_net_power(params)
    st.markdown(
        "| Lever | Faithful / public floor | What would have to be true? |\n"
        "|---|---|---|\n"
        f"| Recovery η | {gap.eta_dec.baseline:.2f} (locked device η) | "
        f"{gap.eta_dec.message()} |\n"
        f"| Wall-plug E_cap | {gap.e_cap.baseline / 1e6:.0f} MJ | "
        f"{gap.e_cap.message()} |\n"
        f"| T_i/T_e | collapses toward ~{cfg.TI_TE_RATIO_FLOOR:.1f} in 0D | "
        f"hold ≈ {cfg.TI_TE_RATIO_CEILING:.0f} against equipartition "
        f"(physics outside this model) |\n"
        f"| η_circuit | 0 (Faithful pin) | demonstrated ≤ {cfg.ETA_CIRCUIT_MAX:.2f}; "
        f"beyond-demonstrated slider to {cfg.ETA_CIRCUIT_SLIDER_MAX:.3f} |"
    )
    if not gap.closable_within_range:
        st.caption(
            f"At this plasma point Q_eng ≈ {gap.q_eng_baseline:.4f}. Closing net "
            "energy is **not** reachable inside the explorable engineering bounds "
            "with this 0D closure — that is the finding, not a prediction."
        )


def render_helion_narrative() -> None:
    """Lackner exhibit — one screen, Decision 8 / Phase E order.

    1. Question
    2. One pulse energy ledger (Faithful)
    3. Lackner-faithful vs Helion-favorable assumptions
    4. Contested levers (isolated marginals)
    5. Gap table
    6. Short conclusion
    """
    params = _narrative_base_params()
    faithful = _ensure_faithful_snapshot(params)

    # 1. Question
    st.header("Can the public numbers close the energy balance?")
    st.markdown(blurb("helion_intro"))

    # 2. One pulse energy ledger
    st.subheader("One pulse energy ledger (Faithful)")
    st.caption(
        "Single [H-15] cycle budget for the Lackner-faithful 0D pulse. "
        "η_circuit is pinned at 0 here — exploration sliders do not rewrite this ledger."
    )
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
        help=(
            "How many times larger the fusion yield would have to be for Q_sci to "
            "reach 1 (1 / Q_sci). Faithful 0D: fusion is short by orders of magnitude."
        ),
    )
    cols[2].metric(
        "Q eng (recovered ÷ input)",
        f"{float(faithful.diag.Q_eng):.4f}",
        help=blurb("helion_kpi_q_eng_detail") or None,
    )
    _render_section_kpi_block(
        faithful.result, faithful.diag, dual_gain=faithful.gain, key_prefix="faithful",
        hide_q_eng_headline=True,
    )
    st.info(POLARIS_SECTION_DISCLAIMER)

    st.divider()

    # 3. Faithful vs Helion-favorable
    st.subheader("Lackner-faithful versus Helion-favorable assumptions")
    st.markdown(blurb("helion_beat_critique"))
    _render_lackner_dispute()
    _render_contested_ratios(faithful.result, faithful.diag)
    st.info(HYPOTHETICAL_SECTION_DISCLAIMER)
    _render_lever_assumption_cards()

    st.divider()

    # 4. Contested levers only (isolated marginals + comparison strip; no cadence /
    # recovery-approach / system-power sweeps — those stay on disk for Phase F).
    st.subheader("Contested levers that move the answer")
    st.markdown(blurb("helion_beat_rebuttals"))
    _render_exploration_lever_charts(params)

    st.divider()

    # 5. Gap table
    st.subheader("What would have to be true?")
    _render_gap_table(params)

    st.divider()

    # 6. Conclusion
    st.subheader("What public data cannot settle")
    st.markdown(blurb("helion_beat_why_0d"))
    st.warning(blurb("helion_ti_te_caveat"))
