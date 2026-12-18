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
from ui.helion_gap import (
    NET_POWER_Q_ENG,
    GapReadout,
    e_cap_requirement,
    eta_dec_requirement,
)
from ui.helion_lever_cards import (
    ETA_CIRCUIT_LEVER_ID,
    ETA_RECOVER_CEILING,
    ETA_RECOVER_DEFAULT,
    TI_TE_RATIO_FLOOR,
    lever_contributions,
)
from solvers.helion_modes import EXPERIMENTAL, POLARIS, effective_constants
from ui.helion_net_energy_bar import render_net_energy_bar
from ui.helion_panel import (
    BurnPeakDiagnostics,
    _eta_frac_from_session,
    _fmt_sci,
    _frac_to_pct_tenths,
    _render_lackner_dispute,
    extract_burn_peak_diagnostics,
    render_helion_pulse_kpis,
)
from ui.helion_recovery_sweep import q_eng_at_recovery
from ui.info_blurbs import blurb

# UI sampling resolution (display only — NOT a physics constant).
# Every exhibit surface (ledger, levers, gap) uses this same n_points.
_SECTION_N_POINTS = 240

_NARR_INIT_KEY = "_helion_narrative_inited"
_PERSISTED_LEVERS_KEY = "helion_persisted_levers"

# Mode 2 dials (exactly 5). T_i/T_e dial removed in Phase G.5; f_rep / L4 off the page.
_LEVER_PERSIST_MAP: dict[str, str] = {
    "eta_recover": "helion_lever_eta_recover",
    "eta_circuit": "helion_lever_eta_circuit",
    "eq_mult": "helion_lever_eq_mult",
    "conf_mult": "helion_lever_conf_mult",
    "e_cap_mj": "helion_lever_e_cap_mj",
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
    gain: DualGain
    ratio_burn_start: float
    ratio_burn_end: float
    tau_ei_s: float
    t_hold_s: float


@dataclass(frozen=True)
class HelionExhibitBundle:
    """One machine, one resolution, one Faithful result — shared by every surface."""

    params: SinglePulseParams
    faithful: PolarisSnapshot
    baseline: dict[str, float]
    eta_recover: float
    ti_te: float
    eta_circuit: float
    exploration_traj: SinglePulseRunResult
    contributions: tuple
    gap: GapReadout
    faithful_q_eng: float
    exploration_q_eng: float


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
    gain = dual_gain_for(result)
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


def _gap_from_faithful(faithful: PolarisSnapshot) -> GapReadout:
    """Analytic gap table from the SAME Faithful result (no second engine run)."""
    baseline = effective_constants(POLARIS)
    q0 = float(cycle_budget_for(faithful.result).Q_eng)
    return GapReadout(
        q_eng_baseline=q0,
        baseline_constants=dict(baseline),
        eta_dec=eta_dec_requirement(q0, baseline["eta_DEC"]),
        e_cap=e_cap_requirement(q0, baseline["E_cap"]),
    )


def build_exhibit_bundle(
    params: SinglePulseParams,
    *,
    eta_recover: float,
    ti_te: float,
    eta_circuit: float,
    faithful: PolarisSnapshot | None = None,
) -> HelionExhibitBundle:
    """Single shared bundle for ledger / assumptions / levers / gap."""
    faithful = faithful or compute_polaris_snapshot(params)
    baseline = effective_constants(POLARIS)
    # Exploration trajectory: only T_i/T_e changes the ODE path; η_* are post-hoc [H-15].
    exploration_traj = run_mode_a(
        faithful.params,
        profile=EXPERIMENTAL,
        constant_overrides=baseline,
        lever_overrides={"ti_te_ratio": float(ti_te)},
    )
    contribs = lever_contributions(
        faithful.result,
        exploration_traj,
        baseline,
        eta_recover=float(eta_recover),
        eta_circuit=float(eta_circuit),
    )
    # Drop L2/L4 from the exhibit contribution strip (not contested movers here).
    exhibit_contribs = tuple(
        c for c in contribs
        if c.lever_id in {"L1", "L3", ETA_CIRCUIT_LEVER_ID}
    )
    gap = _gap_from_faithful(faithful)
    faithful_q = float(q_eng_at_recovery(
        faithful.result,
        eta_recover=ETA_RECOVER_DEFAULT,
        baseline=baseline,
        eta_circuit=0.0,
    ))
    exploration_q = float(q_eng_at_recovery(
        exploration_traj,
        eta_recover=float(eta_recover),
        baseline=baseline,
        eta_circuit=float(eta_circuit),
    ))
    return HelionExhibitBundle(
        params=faithful.params,
        faithful=faithful,
        baseline=baseline,
        eta_recover=float(eta_recover),
        ti_te=float(ti_te),
        eta_circuit=float(eta_circuit),
        exploration_traj=exploration_traj,
        contributions=exhibit_contribs,
        gap=gap,
        faithful_q_eng=faithful_q,
        exploration_q_eng=exploration_q,
    )


# ---------------------------------------------------------------------------
# Lever persistence across family switches (non-widget keys)
# ---------------------------------------------------------------------------

def persist_helion_levers() -> None:
    """Copy current Helion Mode 2 dial values into non-widget session storage.

    Called only when *leaving* Helion (route_active_reactor). Never restore on
    same-family reruns.
    """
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
    """Sync persisted Mode 2 dials into widget keys — only when *entering* Helion."""
    stored = _ss_get(_PERSISTED_LEVERS_KEY)
    if not isinstance(stored, dict):
        return
    for persist_key, widget_key in _LEVER_PERSIST_MAP.items():
        if persist_key not in stored:
            continue
        val = float(stored[persist_key])
        if persist_key == "eta_recover":
            st.session_state[widget_key] = int(round(val * 100.0))
        elif persist_key == "eta_circuit":
            st.session_state[widget_key] = _frac_to_pct_tenths(val)
        else:
            st.session_state[widget_key] = val


def render_helion_narrative_sidebar() -> None:
    """Sidebar — Mode 1 labels / one-line notes only (no lever prose blocks).

    Mode 2 dials live on the Mode 2 screen. T_i/T_e is never a user input.
    Persistence is handled by route_active_reactor on family leave/enter.
    """
    if not _ss_get(_NARR_INIT_KEY):
        st.session_state[_NARR_INIT_KEY] = True

    st.markdown("**Helion**")
    st.caption("Mode 1 — Run the pulse · Mode 2 — What would it take")
    st.caption("Faithful: classical [H-9] · Favorable: Mode 2 dials")
    st.caption("T_i/T_e is an integration output, not a slider")
    st.caption("η_circuit Faithful pin = 0")


def _render_assumptions_block() -> None:
    """Lackner-faithful vs Helion-favorable — Mode 2 dials, no T_i/T_e input."""
    st.markdown(
        "| | Lackner-faithful | Helion-favorable (IF) |\n"
        "|---|---|---|\n"
        f"| η_recover | {ETA_RECOVER_DEFAULT:.2f} (locked device η) | "
        f"up to {ETA_RECOVER_CEILING:.2f} (claimed / hypothetical) |\n"
        f"| Equipartition mult. | 1.0 (classical [H-9]) | "
        f"down to {cfg.EQUIPARTITION_MULTIPLIER_FLOOR} (weaker drag) |\n"
        f"| Confinement mult. | 1.0 (model as-is [H-11]) | "
        f"up to {cfg.CONFINEMENT_MULTIPLIER_CEILING} (H-factor) |\n"
        f"| η_circuit | **0** (Decision 8 pin) | S10 demonstrated ≤ "
        f"{cfg.ETA_CIRCUIT_MAX:.2f}; hypothetical to "
        f"{cfg.ETA_CIRCUIT_SLIDER_MAX:.3f} |\n"
        f"| E_cap | {cfg.HELION_E_CAP / 1e6:.0f} MJ | accounting-only "
        f"{cfg.HELION_EXP_E_CAP_LO / 1e6:.0f}–{cfg.HELION_EXP_E_CAP_HI / 1e6:.0f} MJ |\n"
        f"| T_i/T_e | seeded → ~{TI_TE_RATIO_FLOOR:.1f} (integration output) | "
        f"same — never a user input |\n"
    )
    st.info(HYPOTHETICAL_SECTION_DISCLAIMER)


def _render_gap_table(bundle: HelionExhibitBundle, ceilings=None) -> None:
    """Gap table for the demoted record — Phase G.5 five-dial ceilings."""
    from ui.helion_pulse_lab import GapCeilingBundle, compute_gap_ceilings

    if ceilings is None:
        ceilings = compute_gap_ceilings(bundle.faithful.result, bundle.params)
    assert isinstance(ceilings, GapCeilingBundle)
    gap = ceilings.gap
    q0 = gap.q_eng_baseline
    eta_c_req = ceilings.eta_circuit_required
    eta_c_demo = float(cfg.ETA_CIRCUIT_MAX)
    q_combined = ceilings.q_combined

    st.caption(
        "Gap numbers use Faithful Q_eng as baseline, then disclosed counterfactuals "
        "(equipartition / confinement multipliers + post-hoc η_recover / η_circuit / E_cap). "
        "Solo ceilings that leave a dial short of Q_eng = 1 are insufficient alone."
    )
    st.markdown(
        "| Dial | Faithful floor | What would have to be true? |\n"
        "|---|---|---|\n"
        f"| Recovery η | {gap.eta_dec.baseline:.2f} (locked device η) | "
        f"{gap.eta_dec.message()} "
        f"(true analytic req η_DEC ≥ {gap.eta_dec.required:.3f}) |\n"
        f"| Wall-plug E_cap | {gap.e_cap.baseline / 1e6:.0f} MJ | "
        f"{gap.e_cap.message()} "
        f"(true analytic req E_cap ≤ {gap.e_cap.required / 1e6:.2f} MJ) |\n"
        f"| Equipartition mult. | 1.0 (classical [H-9]) | "
        f"solo floor → Q_eng ≈ {ceilings.q_eq_alone:.6f} "
        f"(vs Faithful {q0:.6f}); required "
        f"{_fmt_req_safe(ceilings.eq_required, lo=cfg.EQUIPARTITION_MULTIPLIER_FLOOR, hi=cfg.EQUIPARTITION_MULTIPLIER_CEILING)} |\n"
        f"| Confinement mult. | 1.0 (model as-is [H-11]) | "
        f"solo ceiling → Q_eng ≈ {ceilings.q_conf_alone:.6f}; "
        f"required {_fmt_req_safe(ceilings.conf_required, lo=cfg.CONFINEMENT_MULTIPLIER_FLOOR, hi=cfg.CONFINEMENT_MULTIPLIER_CEILING)} |\n"
        f"| η_circuit | 0 (Faithful pin) | "
        f"requires η_circuit ≥ {_fmt_req_safe(eta_c_req, lo=0.0, hi=float(cfg.ETA_CIRCUIT_SLIDER_MAX))} "
        f"on Faithful traj for Q_eng = 1; "
        f"S10 demonstrated ≤ {eta_c_demo:.2f} |"
    )
    st.markdown(
        f"**Combined ceiling (all five most favorable):** Q_eng = **{q_combined:.6f}** "
        f"(target {NET_POWER_Q_ENG:.0f}) — reported exactly as computed. "
        + (
            "Insufficient — does not close the energy balance."
            if q_combined < NET_POWER_Q_ENG
            else "At/above unity under those IF assumptions only — not a prediction."
        )
    )


def _fmt_req_safe(val: float, *, lo: float | None = None, hi: float | None = None) -> str:
    """Record gap-table required value; out-of-range never prints the raw number."""
    if not math.isfinite(val):
        return "unreachable"
    if lo is not None and val < float(lo) - 1e-12:
        return "beyond this dial's range"
    if hi is not None and val > float(hi) + 1e-12:
        return "beyond this dial's range"
    return f"{val:.4g}"


def render_helion_narrative() -> None:
    """Phase G.5 two-mode Helion lab + one collapsed record expander.

    Mode 1 — Run the pulse (no lever sliders). Mode 2 — What would it take
    (exactly five dials). Ledger / E_cap partition / gap / Lackner text live
    behind a single expander. Lever-card section removed (Mode 2 replaces it).
    """
    from ui.helion_pulse_lab import (
        MODE_GAP,
        MODE_RUN,
        _SS_MODE,
        compute_gap_ceilings,
        render_pulse_lab,
    )

    params = _narrative_base_params()
    faithful = _ensure_faithful_snapshot(params)

    # Exhibit bundle still seeds exploration at Faithful defaults (no T_i/T_e dial).
    bundle = build_exhibit_bundle(
        params,
        eta_recover=float(ETA_RECOVER_DEFAULT),
        ti_te=float(TI_TE_RATIO_FLOOR),
        eta_circuit=float(cfg.ETA_CIRCUIT_DEFAULT),
        faithful=faithful,
    )
    ceilings = compute_gap_ceilings(bundle.faithful.result, bundle.params)

    if _SS_MODE not in st.session_state:
        st.session_state[_SS_MODE] = MODE_RUN
    mode = st.radio(
        "Helion mode",
        options=(MODE_RUN, MODE_GAP),
        key=_SS_MODE,
        horizontal=True,
    )

    render_pulse_lab(
        params,
        faithful_result=bundle.faithful.result,
        ceilings=ceilings,
        mode=mode,
    )

    # ── The record — one collapsed expander (values unchanged, demoted) ──────
    with st.expander(
        "The record — full energy ledger & gap analysis", expanded=False,
    ):
        st.subheader("One pulse energy ledger (Faithful)")
        st.caption(
            f"Shared Faithful [H-15] cycle budget — n_points={_SECTION_N_POINTS}, "
            "η_circuit pinned at 0. Every E_cap partition term is shown."
        )
        q_sci = float(bundle.faithful.diag.Q_sci)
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
            help="1 / Q_sci — Faithful 0D fusion shortfall.",
        )
        cols[2].metric(
            "Q eng (recovered ÷ input)",
            f"{bundle.faithful_q_eng:.6f}",
            help=blurb("helion_kpi_q_eng_detail") or None,
        )
        budget = cycle_budget_for(bundle.faithful.result)
        render_net_energy_bar(
            budget,
            bundle.faithful.gain,
            key_prefix="faithful",
            always_show_fusion=True,
            show_all_terms=True,
        )
        render_helion_pulse_kpis(
            bundle.faithful.diag,
            hide_q_eng_headline=True,
            show_density_anchor_headline=True,
        )
        st.info(POLARIS_SECTION_DISCLAIMER)

        st.subheader("Lackner-faithful versus Helion-favorable assumptions")
        _render_assumptions_block()

        st.subheader("Gap analysis")
        _render_gap_table(bundle, ceilings=ceilings)

        st.subheader("The Lackner argument — full text")
        st.markdown(blurb("helion_intro"))
        st.markdown(blurb("helion_beat_critique"))
        _render_lackner_dispute()
        st.subheader("What public data cannot settle")
        st.markdown(blurb("helion_beat_why_0d"))
        st.warning(blurb("helion_ti_te_caveat"))
