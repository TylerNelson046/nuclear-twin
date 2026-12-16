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

from ui.slider_help import ranged_slider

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
    LEVER_CARDS,
    TI_TE_RATIO_CEILING,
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
    _render_eta_circuit_slider,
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

# Contested levers on the exhibit (exactly 3). f_rep / L4 breeding are off the page.
_LEVER_PERSIST_MAP: dict[str, str] = {
    "eta_recover": "helion_lever_eta_recover",
    "eta_circuit": "helion_lever_eta_circuit",
    "ti_te": "helion_lever_ti_te",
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
    """Copy current Helion lever widget values into non-widget session storage.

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
    """Sync persisted levers into widget keys — only when *entering* Helion."""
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


def _eta_pct_slider(
    label: str,
    *,
    lo_frac: float,
    hi_frac: float,
    default_frac: float,
    key: str,
    help: str | None = None,
    demonstrated_frac: float | None = None,
) -> float:
    """Efficiency slider labelled in %; returns dimensionless fraction."""
    raw = _ss_get(key, default_frac)
    try:
        raw_f = float(raw)
    except (TypeError, ValueError):
        raw_f = float(default_frac)
    if raw_f <= 1.0:
        st.session_state[key] = int(round(raw_f * 100.0))
    pct = ranged_slider(
        label,
        int(round(lo_frac * 100.0)),
        int(round(hi_frac * 100.0)),
        None,  # default comes from the session_state value set above (no value= + Session-State warning)
        1,
        key=key,
        help=help,
        format="%d%%",
    )
    frac = float(pct) / 100.0
    if demonstrated_frac is not None:
        demo_pct = int(round(demonstrated_frac * 100.0))
        if frac > float(demonstrated_frac) + 1e-12:
            st.caption(f"Beyond demonstrated ({demo_pct}%) — hypothetical.")
        else:
            st.caption(f"Demonstrated band ≤ {demo_pct}%.")
    return frac


def render_helion_narrative_sidebar() -> None:
    """Sidebar — exactly three contested levers (η_recover, T_i/T_e, η_circuit).

    State ownership: widgets own values on same-family reruns. Persistence is
    handled exclusively by route_active_reactor on family leave/enter.
    """
    # First visit with no persisted/widget state: open T_i/T_e at favorable ceiling.
    if not _ss_get(_NARR_INIT_KEY):
        if (
            _PERSISTED_LEVERS_KEY not in st.session_state
            and "helion_lever_ti_te" not in st.session_state
        ):
            st.session_state["helion_lever_ti_te"] = cfg.TI_TE_RATIO_CEILING
        st.session_state[_NARR_INIT_KEY] = True

    st.markdown("**Contested levers (3)**")
    st.caption(
        "Conditional (IF) inputs on the same engine — not model predictions. They "
        "drive the Helion-favorable column only. They do **not** touch the Faithful "
        "ledger (η_circuit pinned at 0 there). f_rep / breeding are omitted — they "
        "do not move per-pulse Q_eng in this exhibit."
    )
    _eta_pct_slider(
        "η_recover — Direct conversion efficiency [%]",
        lo_frac=cfg.ETA_RECOVER_SWEEP_FLOOR,
        hi_frac=cfg.ETA_RECOVER_CEILING,
        default_frac=cfg.ETA_RECOVER_DEFAULT,
        key="helion_lever_eta_recover",
        demonstrated_frac=None,  # ≤95% is a claimed/hypothetical ceiling, not demonstrated
        help=(
            "Direct conversion efficiency (η_recover). Hard-capped at 95% — Helion's "
            "stated breakeven-recovery *claim* (hypothetical / proprietary — not a "
            "demonstrated device measurement in this twin). "
            "⚠ Helion's direct energy conversion efficiency is proprietary and not "
            "modelled. This is a hypothetical input only."
        ),
    )
    st.caption(
        f"Hypothetical / claimed band ≤ {int(round(cfg.ETA_RECOVER_CEILING * 100))}% "
        "(not demonstrated device behavior)."
    )
    ranged_slider(
        "T_i/T_e — Ion vs electron temp ratio [—]",
        cfg.TI_TE_RATIO_FLOOR, cfg.TI_TE_RATIO_CEILING,
        key="helion_lever_ti_te", step=0.1,
        help=(
            "Contested assumption (Lackner 2026). Floor ≈ classical 0D equipartition "
            f"collapse ({cfg.TI_TE_RATIO_FLOOR:.1f}) — a model assumption, not "
            f"demonstrated device behavior; ceiling {cfg.TI_TE_RATIO_CEILING:.0f} is "
            "Helion-favorable / hypothetical. An assumption injection that OVERRIDES "
            "classical equipartition — never a model output."
        ),
    )
    st.caption(
        f"0D assumption floor ≈ {cfg.TI_TE_RATIO_FLOOR:.1f} (classical collapse in this "
        f"model — not demonstrated device behavior); Helion-favorable / hypothetical "
        f"up to {cfg.TI_TE_RATIO_CEILING:.0f}."
    )
    _render_eta_circuit_slider()
    st.caption(
        "Exploration-only. Faithful baseline pins η_circuit = 0 (Decision 8); moving "
        "this slider never changes the Faithful ledger."
    )


def _render_assumptions_block() -> None:
    """Lackner-faithful vs Helion-favorable — clearly separated, no KPI sprawl."""
    st.markdown(
        "| | Lackner-faithful | Helion-favorable (IF) |\n"
        "|---|---|---|\n"
        f"| η_recover | {ETA_RECOVER_DEFAULT:.2f} (locked device η in this twin) | "
        f"up to {ETA_RECOVER_CEILING:.2f} (claimed / hypothetical — not demonstrated) |\n"
        f"| T_i/T_e | seeded, collapses toward ~{TI_TE_RATIO_FLOOR:.1f} "
        f"(0D model assumption, not demonstrated device behavior) | "
        f"held at up to {TI_TE_RATIO_CEILING:.0f} (outside 0D / hypothetical) |\n"
        f"| η_circuit | **0** (Decision 8 pin) | S10 demonstrated ≤ "
        f"{cfg.ETA_CIRCUIT_MAX:.2f}; hypothetical to "
        f"{cfg.ETA_CIRCUIT_SLIDER_MAX:.3f} |\n"
    )
    st.info(HYPOTHETICAL_SECTION_DISCLAIMER)
    with st.expander("Sources for each contested lever"):
        for card in LEVER_CARDS:
            if card.lever_id not in {"L1", "L3"}:
                continue
            st.markdown(
                f"**{card.lever_id} — {card.name}** ({', '.join(card.sources)}): "
                f"{card.helion_quote}"
            )
            st.markdown(
                f"Opposing ({', '.join(card.opposing_sources)}): {card.opposing_view}"
            )
        st.markdown(
            f"**η_circuit** (S10): demonstrated ≤ {cfg.ETA_CIRCUIT_MAX * 100:.0f}%; "
            f"slider explores to {cfg.ETA_CIRCUIT_SLIDER_MAX * 100:.1f}% "
            "(beyond demonstrated / hypothetical). Faithful lock = 0. "
            "Do not treat claimed η_recover / T_i/T_e ceilings as demonstrated."
        )


def _render_lever_strip(bundle: HelionExhibitBundle) -> None:
    """Exactly the three contested levers' isolated ΔQ_eng — honest about tiny L3."""
    st.metric(
        "IF · exploration Q eng",
        f"{bundle.exploration_q_eng:.4f}",
        help=(
            f"CONDITIONAL counterfactual: Q_eng IF η_recover={bundle.eta_recover:.2f}, "
            f"T_i/T_e={bundle.ti_te:.1f}, η_circuit={bundle.eta_circuit:.3f} "
            f"(separate Exploration trajectory — not the Faithful ledger run). "
            f"Faithful floor Q_eng = {bundle.faithful_q_eng:.4f} (η_circuit pinned at 0)."
        ),
    )
    by_id = {c.lever_id: c for c in bundle.contributions}
    labels = {
        "L1": "η_recover",
        "L3": "T_i/T_e",
        ETA_CIRCUIT_LEVER_ID: "η_circuit",
    }
    cols = st.columns(3)
    for col, lid in zip(cols, ("L1", "L3", ETA_CIRCUIT_LEVER_ID)):
        with col:
            c = by_id[lid]
            # L3 is typically ≪ 0.001 — show enough digits to not round to +0.0000.
            fmt = f"{c.delta_q_eng:+.6f}" if abs(c.delta_q_eng) < 0.001 else f"{c.delta_q_eng:+.4f}"
            st.metric(
                f"{labels[lid]} ΔQ eng",
                fmt,
                help=(
                    "Isolated change in per-pulse Q_eng from this lever alone against "
                    "the Faithful 0D baseline."
                ),
            )
    delta_total = sum(c.delta_q_eng for c in bundle.contributions)
    observed = bundle.exploration_q_eng - bundle.faithful_q_eng
    l3 = by_id["L3"].delta_q_eng
    st.caption(
        f"Isolated marginals (vs Faithful): Σ ΔQ = {delta_total:+.4f}; "
        f"exploration − Faithful = {observed:+.4f}. "
        f"T_i/T_e's modeled effect is tiny (ΔQ ≈ {l3:+.6f}) — η_circuit dominates; "
        "do not read all three as material movers."
    )


def _render_gap_table(bundle: HelionExhibitBundle) -> None:
    """'What would have to be true?' — Ti/Te Q, true η/E_cap reqs, combined energy derivation."""
    gap = bundle.gap
    q0 = gap.q_eng_baseline
    budget = cycle_budget_for(bundle.faithful.result)
    e_cap = float(budget.E_cap)
    e_vac = float(budget.partition.E_vacuum_field)
    e_plasma = float(budget.eta_recover) * (
        float(budget.stages.W_exp) + float(budget.stages.E_fus_charged_coupled)
    )
    if e_vac > 0.0 and math.isfinite(q0):
        eta_c_req = max(0.0, (e_cap - e_plasma) / e_vac)
    else:
        eta_c_req = float("inf")
    eta_c_demo = float(cfg.ETA_CIRCUIT_MAX)
    eta_c_hyp = float(cfg.ETA_CIRCUIT_SLIDER_MAX)

    # Counterfactual: T_i/T_e alone at ceiling, Faithful η_recover / η_circuit=0.
    ti_te_traj = run_mode_a(
        bundle.params,
        profile=EXPERIMENTAL,
        constant_overrides=bundle.baseline,
        lever_overrides={"ti_te_ratio": TI_TE_RATIO_CEILING},
    )
    q_ti_te_alone = float(q_eng_at_recovery(
        ti_te_traj,
        eta_recover=ETA_RECOVER_DEFAULT,
        baseline=bundle.baseline,
        eta_circuit=0.0,
    ))

    # Combined IF ceilings (η_recover=0.95, η_circuit=0.95, T_i/T_e=10).
    q_combined = float(q_eng_at_recovery(
        ti_te_traj,
        eta_recover=ETA_RECOVER_CEILING,
        baseline=bundle.baseline,
        eta_circuit=eta_c_demo,
    ))
    e_rec_comb = float(q_combined * e_cap) if math.isfinite(q_combined) else float("nan")

    st.caption(
        "Gap numbers use the shared Faithful Q_eng as the baseline, then disclosed "
        "counterfactual trajectories (T_i/T_e ODE path + post-hoc η_recover / η_circuit) "
        "— not a claim that one pulse result feeds every cell."
    )
    st.markdown(
        "| Lever | Faithful floor | What would have to be true? |\n"
        "|---|---|---|\n"
        f"| Recovery η | {gap.eta_dec.baseline:.2f} (locked device η) | "
        f"{gap.eta_dec.message()} "
        f"(true analytic req η_DEC ≥ {gap.eta_dec.required:.3f}) |\n"
        f"| Wall-plug E_cap | {gap.e_cap.baseline / 1e6:.0f} MJ | "
        f"{gap.e_cap.message()} "
        f"(true analytic req E_cap ≤ {gap.e_cap.required / 1e6:.2f} MJ) |\n"
        f"| T_i/T_e | collapses toward ~{TI_TE_RATIO_FLOOR:.1f} in 0D | "
        f"hold {TI_TE_RATIO_CEILING:.0f} → Q_eng ≈ {q_ti_te_alone:.6f} "
        f"(vs Faithful {q0:.6f}) — insufficient alone; ΔQ ≈ "
        f"{q_ti_te_alone - q0:+.6f} |\n"
        f"| η_circuit | 0 (Faithful pin) | "
        f"requires η_circuit ≥ {eta_c_req:.3f} on Faithful traj for Q_eng = 1; "
        f"S10 demonstrated ≤ {eta_c_demo:.2f}; hypothetical to {eta_c_hyp:.3f} |"
    )
    st.markdown(
        f"**Combined-bound derivation (IF, disclosed counterfactual):** "
        f"η_recover = {ETA_RECOVER_CEILING:.2f} (claimed / hypothetical), "
        f"η_circuit = {eta_c_demo:.2f} (S10 demonstrated ceiling), "
        f"T_i/T_e = {TI_TE_RATIO_CEILING:.0f} → "
        f"E_recovered ≈ {e_rec_comb / 1e6:.4f} MJ on E_cap = {e_cap / 1e6:.0f} MJ → "
        f"Q_eng = E_recovered/E_cap ≈ **{q_combined:.4f}** "
        f"(target {NET_POWER_Q_ENG:.0f}). "
        + (
            "Still below unity — claimed / S10 ceilings do not close the gap in this "
            "0D closure."
            if q_combined < NET_POWER_Q_ENG
            else "At/above unity under those IF assumptions only — not a prediction."
        )
    )
    if not gap.closable_within_range and eta_c_req > eta_c_hyp:
        st.caption(
            f"At this plasma point Faithful Q_eng ≈ {q0:.4f}. Closing net energy is "
            "**not** reachable inside the explorable engineering bounds with this 0D "
            "closure — that is the finding, not a prediction."
        )


def render_helion_narrative() -> None:
    """Lackner exhibit — shared Faithful ledger + disclosed counterfactuals.

    1. Question
    2. One pulse energy ledger (Faithful) — every E_cap term + fusion aside
    3. Lackner-faithful vs Helion-favorable assumptions
    4. Exactly 3 contested levers (isolated marginals; L3 honesty)
    5. Gap table (Ti/Te Q, η/E_cap reqs, combined @ .95)
    6. Short conclusion
    """
    params = _narrative_base_params()
    faithful = _ensure_faithful_snapshot(params)

    eta_recover = _eta_frac_from_session(
        "helion_lever_eta_recover", cfg.ETA_RECOVER_DEFAULT,
    )
    ti_te = float(_ss_get("helion_lever_ti_te", cfg.TI_TE_RATIO_FLOOR))
    eta_circuit = _eta_frac_from_session(
        "helion_lever_eta_circuit", cfg.ETA_CIRCUIT_DEFAULT,
    )
    bundle = build_exhibit_bundle(
        params,
        eta_recover=eta_recover,
        ti_te=ti_te,
        eta_circuit=eta_circuit,
        faithful=faithful,
    )

    # 1. Question
    st.header("Can the public numbers close the energy balance?")
    st.markdown(blurb("helion_intro"))

    # 2. One pulse energy ledger
    st.subheader("One pulse energy ledger (Faithful)")
    st.caption(
        f"Shared Faithful [H-15] cycle budget — same machine, n_points={_SECTION_N_POINTS}, "
        "η_circuit pinned at 0. The ledger below is this Faithful result only. "
        "Exploration lever strip and gap table use **disclosed counterfactual** "
        "trajectories (T_i/T_e ODE path and/or post-hoc η_recover / η_circuit) — "
        "legitimate what-ifs, not a second claim that one pulse result feeds every surface. "
        "Every E_cap partition term is shown (including zeros); fusion recovery is reported "
        "separately because it is fusion yield, not an E_cap slice."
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
        help=(
            "How many times larger the fusion yield would have to be for Q_sci to "
            "reach 1 (1 / Q_sci). Faithful 0D: fusion is short by orders of magnitude."
        ),
    )
    cols[2].metric(
        "Q eng (recovered ÷ input)",
        f"{bundle.faithful_q_eng:.4f}",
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

    st.divider()

    # 3. Faithful vs Helion-favorable
    st.subheader("Lackner-faithful versus Helion-favorable assumptions")
    st.markdown(blurb("helion_beat_critique"))
    _render_lackner_dispute()
    _render_assumptions_block()

    st.divider()

    # 4. Contested levers only (no sensitivity / radiation / Q-strip sprawl)
    st.subheader("Contested levers that move the answer")
    st.markdown(
        "Three contested IF levers on this engine: η_recover, T_i/T_e, and η_circuit. "
        "Isolated marginals below — η_circuit dominates; T_i/T_e's modeled ΔQ is tiny."
    )
    _render_lever_strip(bundle)

    st.divider()

    # 5. Gap table
    st.subheader("What would have to be true?")
    _render_gap_table(bundle)

    st.divider()

    # 6. Conclusion
    st.subheader("What public data cannot settle")
    st.markdown(blurb("helion_beat_why_0d"))
    st.warning(blurb("helion_ti_te_caveat"))
