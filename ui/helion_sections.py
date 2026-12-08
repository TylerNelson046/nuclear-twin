# ui/helion_sections.py — Two parallel narrative sections over the SAME engine.
#
# Prompt 2: Polaris / Lackner (faithful 0D)   — tie_te_mode="seeded", single-pulse,
#           parasitic inactive. The [H-9] ratio collapse IS the critique.
# Prompt 3: Hypothetical / Helion (exploration) — tie_te_mode="held", single+multi+
#           lifetime, parasitic active in multi/lifetime. Locates where the argument
#           closes; never manufactures Q>1.
#
# Single shared engine: every value flows through sim_runner (run_mode_a/b/c,
# dual_gain_for) and physics/helion — NO physics math here, NO forked codepath. The
# only difference between the two sections is exposure/config (HelionTwoModeSpec.md
# §6.2 engine-identity contract): exposed params, ranges, tie_te_mode, parasitic
# active y/n, modes, narrative. The [H-15] charged-fusion channel (E_recov_fus) is now
# live but negligible in 0D D-³He (fusion ~1000× too weak); no gap-filling waterfall.

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import config as cfg
from .helion_lever_cards import LEVER_CARDS
from helion_params import LifetimeParams, MultiPulseParams, SinglePulseParams
from helion_modes import (
    EXPERIMENTAL,
    ORION_LINEAR_2X,
    ORION_SIZE_INTERPRETATIONS,
    ORION_VOLUME_2X,
    POLARIS,
    effective_constants,
)
from physics.helion.gain import DualGain
from physics.helion.single_pulse import (
    ParticleInventory,
    PulsePhaseId,
    plasma_volume,
    power_snapshot,
    unpack,
)
from sim_runner import (
    SinglePulseRunResult,
    cycle_budget_for,
    dual_gain_for,
    nominal_single_pulse_params,
    run_mode_a,
    run_mode_b,
    run_mode_c,
)
from ui.helion_panel import (
    BurnPeakDiagnostics,
    _fmt_sci,
    _render_cadence_sensitivity,
    _render_contested_ratios,
    _render_ecap_partition,
    _render_eta_dec_sensitivity,
    _render_exploration_lever_charts,
    _render_lackner_dispute,
    _render_lifetime_fusion_split,
    _render_lifetime_summary,
    _render_lifetime_trajectories,
    _render_recovery_approach_curve,
    _render_system_power,
    _render_train_summary,
    _render_trajectory_plots,
    _render_eta_circuit_slider,
    _styled_figure,
    extract_burn_peak_diagnostics,
    render_helion_pulse_kpis,
)
from ui.helion_net_energy_bar import render_net_energy_bar
from ui.info_blurbs import blurb
from ui.theme import COLORS, render_plotly_chart

# UI sampling resolutions (display only — NOT physics constants).
_RATIO_SWEEP_N = 9          # held-ratio sweep points (graph 1, Hypothetical)
_F_REP_SWEEP_N = 48         # rep-rate sweep points (graph 3, Hypothetical)
_SECTION_N_POINTS = 240     # ODE output samples per section run

# v_merge ~635 km/s anchor (Slough 2011 IPA / S4) — Polaris clamps to it; Hypothetical
# may exceed it (disclaimed, §7). Sourced from config; not redefined here.
_V_MERGE_ANCHOR = cfg.HELION_V_MERGE_NOMINAL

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

# ---------------------------------------------------------------------------
# Orion-Class Projection — a SEPARATE labeled mode (distinct from Hypothetical).
# It models a DIFFERENT, larger, UNBUILT machine (Helion's 8th-gen commercial
# "Orion"), NOT a contested-physics what-if applied to Polaris. Mechanism-identical
# to Polaris (same [H-n]); only the device scale (r_w) and capacitor energy (E_cap)
# are re-parameterized via the ORION_* ModeProfiles. Same single engine, no new physics.
# ---------------------------------------------------------------------------
ORION_SECTION_DISCLAIMER = (
    "Orion-Class Projection — a hypothetical model of Helion's next, larger, UNBUILT "
    "device (8th-gen 'Orion', announced for net electricity), NOT a contested-physics "
    "what-if on Polaris. Same FRC mechanism as Polaris (identical [H-n] equations); only "
    "the device scale (r_w) and capacitor energy per pulse (E_cap) are re-parameterized. "
    "Q_eng is computed by the same single engine and is NOT presented as achievable or "
    "expected — it lands far below the net-energy line across the whole envelope, and "
    "that is reported as-is."
)

# Item 3 — every ESTIMATED / INFERRED Orion constant carries an on-screen disclaimer,
# same treatment as the η_DEC / r_w proprietary-estimate disclaimers.
ORION_ESTIMATED_CONSTANTS_DISCLAIMER = (
    "⚠ None of Orion's device numbers are Helion-published. Classification (research "
    "pass): wall/coil radius r_w and aspect ratio are ESTIMATED (geometric self-"
    "similarity scaled from Polaris — no public Orion radius); capacitor energy per pulse "
    "E_cap is ESTIMATED (Polaris' 50 MJ scaled by plasma-volume ratio — an engineering "
    "placeholder, not a Helion figure); magnet field ≥15 T is INFERRED (Helion's general "
    "'>15 T' technology claim, not Orion-specific); ~1 Hz cadence is INFERRED (Helion's "
    "stated commercial target). These are hypothetical inputs, not measured device specs."
)

# Item 4 — timeline-slip + co-founder honesty note, same honesty class as Lackner.
ORION_TIMELINE_DISCLAIMER = (
    "⚠ Honesty note (same class as the Lackner caveat in Faithful mode): Orion is unbuilt "
    "and the net-electricity goal has ALREADY slipped once — Helion's original 2024 net-"
    "electricity demonstration target was missed — and a Helion co-founder has publicly "
    "questioned whether the physics closes. Treat the net-electricity target as unproven; "
    "this projection does not assert it will be met."
)

# Item 5 — displayed under the KPIs. Conditional throughout; never claims Q_eng ≥ 1.
ORION_HONEST_FINDING_MD = (
    "- **Mechanism-identical to Polaris.** Orion reuses every [H-n] equation; only r_w "
    "and E_cap are re-parameterized for the larger device — no new physics, no forked "
    "codepath.\n"
    "- **Q_eng lands far below 1 across the whole envelope** — both size interpretations, "
    "η_direct at its slider ceiling, and T_i/T_e held at its upper bound. Reported as-is; "
    "nothing is tuned to approach unity.\n"
    "- **A bigger machine is *further* from net energy here, not closer:** the scaled "
    "capacitor energy per pulse (E_cap ≈ 100–400 MJ vs Polaris' 5 MJ) grows with device "
    "size while the recovered expansion work W_exp does not, so per-pulse Q_eng = "
    "η·W_exp/E_cap shrinks.\n"
    "- **The r_s²-confinement channel contributes ≈ 0** to the Orion-vs-Polaris "
    "difference: r_w does not enter r_s in this 0D model (HelionTwoModeSpec §4.8), so the "
    "confinement time is unchanged; the entire difference is the E_cap denominator.\n"
    "- **Net electricity is neither confirmed nor expected** by this projection — see the "
    "timeline / co-founder caveat above."
)

# Maps the size-interpretation toggle key → the ORION_* ModeProfile (scaled r_w / E_cap).
_ORION_PROFILE_BY_SIZE = {
    "linear_2x": ORION_LINEAR_2X,
    "volume_2x": ORION_VOLUME_2X,
}

_ORION_KEYS = {
    "size": "orion_size_interp",
    "ratio": "orion_ti_te_ratio",
    "eta": "orion_eta_direct",
    "mode": "orion_run_mode",
    "frep": "orion_f_rep",
}
_ORION_MODES = ("Single pulse", "Multi-pulse")


# ===========================================================================
# Shared data-layer helpers (pure; testable) — reuse the single engine.
# ===========================================================================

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


def power_balance_traces(result: SinglePulseRunResult) -> dict[str, np.ndarray]:
    """Per-sample power-density ledger [W/m³] from the SAME power_snapshot the energy
    ledger uses: P_comp, P_fus, P_brem, P_ei, P_trans (no new physics)."""
    inventory = ParticleInventory.from_state(result.y0)
    st0 = unpack(result.y0)
    V_0 = plasma_volume(st0["r_s"], st0["l_s"])
    n = len(result.t)
    out = {k: np.zeros(n) for k in ("P_comp", "P_fus", "P_brem", "P_ei", "P_trans")}
    for k in range(n):
        snap = power_snapshot(
            result.y[:, k], result.schedule, float(result.t[k]), cfg.HELION_R_W, V_0, inventory,
        )
        out["P_comp"][k] = abs(snap.P_comp_i + snap.P_comp_e)
        out["P_fus"][k] = snap.P_fus_total
        out["P_brem"][k] = snap.P_brem
        out["P_ei"][k] = abs(snap.P_ei)
        out["P_trans"][k] = snap.P_trans_i + snap.P_trans_e
    return out


# ===========================================================================
# Prompt 2 — Polaris / Lackner snapshot (tie_te_mode="seeded")
# ===========================================================================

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
    """Faithful single-pulse run: tie_te_mode='seeded', POLARIS, parasitic inactive."""
    p = params.model_copy(update={"n_points": _SECTION_N_POINTS})
    result = run_mode_a(
        p,
        profile=POLARIS,
        tie_te_mode="seeded",
        lever_overrides={"eta_circuit": float(eta_circuit)},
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


# ===========================================================================
# Prompt 3 — Hypothetical / Helion snapshot (tie_te_mode="held")
# ===========================================================================

@dataclass(frozen=True)
class HypotheticalSnapshot:
    params: SinglePulseParams
    result: SinglePulseRunResult
    diag: BurnPeakDiagnostics
    gain: DualGain
    ti_te_ratio: float
    eta_recover: float
    roundtrip_loss: float          # (1 − η²) round-trip loss shown live
    f_rep: float
    parasitic_active: bool


@dataclass(frozen=True)
class RepeatPulseAccountingSnapshot:
    """One-panel cadence + breeding accounting built from a single pulse."""

    pulse: HypotheticalSnapshot
    lifetime: Any
    pulses_per_year: float
    avg_recovered_power_W: float
    avg_input_power_W: float
    avg_net_power_W: float


def _held_lever_overrides(
    *,
    ti_te_ratio: float,
    eta_recover: float,
    f_rep: float,
    eta_circuit: float = 0.0,
    breeding_enabled: bool | None = None,
) -> dict[str, float]:
    ov: dict[str, float] = {
        "ti_te_ratio": float(ti_te_ratio),
        "eta_recover": float(eta_recover),
        "f_rep": float(f_rep),
        "eta_circuit": float(eta_circuit),
    }
    # L4 [H-14] fuel-cycle toggle. Only consumed by run_mode_c (run_mode_a ignores it),
    # so passing it here is harmless for single-pulse runs and makes the checkbox live
    # for Lifetime runs. Omitted (None) → effective_levers falls back to the profile
    # default, preserving prior behavior for callers that do not set it.
    if breeding_enabled is not None:
        ov["breeding_enabled"] = bool(breeding_enabled)
    return ov


def compute_hypothetical_snapshot(
    params: SinglePulseParams,
    *,
    ti_te_ratio: float,
    eta_recover: float,
    f_rep: float,
    parasitic_active: bool,
    eta_circuit: float = 0.0,
    constant_overrides: dict[str, float] | None = None,
    n_points: int = _SECTION_N_POINTS,
) -> HypotheticalSnapshot:
    """Exploration single-pulse run: tie_te_mode='held' with the three live levers.

    ENGINE FINDING (honest): the held ratio acts through the EXISTING [H-7]/[H-8] burn
    balance — hotter ions raise P_fus and Q_sci and suppress brem. The [H-15] charged-fusion
    coupling now routes that fusion energy into Q_eng (E_recov_fus > 0), so the ratio has a
    real but MINUSCULE effect on Q_eng_gross — in faithful 0D D-³He, fusion is ~1000× too
    weak (Lackner S5), so Q_eng barely moves and does NOT climb toward unity. Compression
    recovery W_exp is still set by magnetic-pressure balance (B_w-driven adiabatic
    decompression), not the burn-exit thermal split. η_recover scales the single [H-15]
    recovery factor.
    """
    p = params.model_copy(update={"n_points": n_points})
    levers = _held_lever_overrides(
        ti_te_ratio=ti_te_ratio,
        eta_recover=eta_recover,
        f_rep=f_rep,
        eta_circuit=eta_circuit,
    )
    result = run_mode_a(
        p, profile=EXPERIMENTAL, tie_te_mode="held",
        lever_overrides=levers, constant_overrides=constant_overrides,
    )
    diag = extract_burn_peak_diagnostics(result)
    gain = dual_gain_for(result, f_rep=f_rep, parasitic_active=parasitic_active)
    return HypotheticalSnapshot(
        params=p,
        result=result,
        diag=diag,
        gain=gain,
        ti_te_ratio=float(ti_te_ratio),
        eta_recover=float(eta_recover),
        roundtrip_loss=1.0 - float(eta_recover) ** 2,
        f_rep=float(f_rep),
        parasitic_active=bool(parasitic_active),
    )


def sweep_held_ratio(
    params: SinglePulseParams,
    *,
    eta_recover: float,
    f_rep: float,
    eta_circuit: float = 0.0,
    constant_overrides: dict[str, float] | None = None,
    n: int = _RATIO_SWEEP_N,
) -> dict[str, np.ndarray]:
    """Sweep the sustained T_i/T_e dial floor→ceiling; record Q_eng_gross, P_fus, P_brem.

    ENGINE FINDING: P_fus rises and P_brem falls across the sweep (the burn window opens),
    but Q_eng_gross stays ~FLAT — the [H-15] charged-fusion coupling (E_recov_fus > 0) does
    route the extra fusion into Q_eng, but in 0D D-³He fusion is ~1000× too weak for it to
    matter, so even granting the contested ratio the wall-plug gain does not climb toward
    unity. Compression recovery W_exp remains magnetic-pressure-limited.

    ``eta_circuit`` and ``constant_overrides`` (e.g. the E_cap slider) are threaded through
    so the plotted Q_eng_gross curve is computed at the SAME [H-15] operating point as the
    section headline KPI — otherwise the curve would sit at the default E_cap / η_circuit=0
    and disagree with the headline once those sliders move. P_fus/P_brem are per-pulse
    plasma diagnostics and are unaffected by either."""
    ratios = np.linspace(cfg.HELION_HYP_TI_TE_RATIO_LO, cfg.HELION_HYP_TI_TE_RATIO_HI, n)
    q_gross = np.zeros(n)
    p_fus = np.zeros(n)
    p_brem = np.zeros(n)
    for i, r in enumerate(ratios):
        snap = compute_hypothetical_snapshot(
            params, ti_te_ratio=float(r), eta_recover=eta_recover, f_rep=f_rep,
            parasitic_active=False, eta_circuit=eta_circuit,
            constant_overrides=constant_overrides, n_points=160,
        )
        q_gross[i] = snap.gain.Q_eng_gross
        p_fus[i] = snap.diag.P_fus_Wm3
        p_brem[i] = snap.diag.P_brem_Wm3
    return {"ratio": ratios, "Q_eng_gross": q_gross, "P_fus": p_fus, "P_brem": p_brem}


def avg_wall_plug_vs_f_rep(
    snap: HypotheticalSnapshot,
    *,
    n: int = _F_REP_SWEEP_N,
) -> dict[str, np.ndarray]:
    """Avg wall-plug power vs rep rate at fixed parasitic overhead — NOT a per-pulse-Q
    plot. Per-pulse Q_eng_gross is invariant; f_rep only amortizes the fixed load.

        P_gross(f_rep) = E_recov · f_rep
        P_net(f_rep)   = P_gross − P_parasitic
        Q_eng_system(f_rep) = E_recov·f_rep / (E_cap·f_rep + P_parasitic)  → Q_eng_gross
    """
    g = snap.gain
    E_recov = g.E_recov_comp + g.E_recov_fus
    f = np.logspace(np.log10(cfg.HELION_F_REP_MIN), np.log10(cfg.HELION_F_REP_MAX), n)
    p_gross = E_recov * f
    p_net = p_gross - g.P_parasitic
    q_system = (E_recov * f) / (g.E_cap * f + g.P_parasitic)
    # WHOLE-PLANT net power [H-15]: P_avg_net_W = (Q_eng_system − 1)·(E_cap·f + P_parasitic),
    # the Watts mirror of physics.helion.gain.DualGain.P_avg_net_W — same numerator/
    # denominator as q_system above, vectorized rather than re-querying the property per
    # point. UNLIKE p_net (which omits the E_cap·f capacitor-recharge draw and only nets
    # against the small fixed overhead), this is the honest whole-plant figure: it can
    # only be negative whenever Q_eng_gross < 1, and gets MORE negative as f rises (more
    # pulses/second multiplies a per-pulse loss, it never amortizes one away).
    p_avg_net = p_gross - (g.E_cap * f + g.P_parasitic)
    return {
        "f_rep": f,
        "P_gross_W": p_gross,
        "P_net_W": p_net,
        "P_avg_net_W": p_avg_net,
        "Q_eng_system": q_system,
        "Q_eng_gross_ceiling": np.full(n, g.Q_eng_gross),
    }


def mirror_seam_compare(params: SinglePulseParams) -> dict[str, float]:
    """GATE: held@floor (~2.7) + parasitic→0, constants equalized to Polaris, reproduces
    the seeded Polaris Q_eng_gross to machine precision — same engine, mirror seam."""
    seeded = compute_polaris_snapshot(params)
    polaris_consts = effective_constants(POLARIS)
    held = compute_hypothetical_snapshot(
        params,
        ti_te_ratio=cfg.TI_TE_RATIO_FLOOR,     # the seeded collapse value
        eta_recover=cfg.ETA_RECOVER_DEFAULT,    # == device η_DEC (no double count)
        f_rep=cfg.HELION_F_REP_NOMINAL,
        parasitic_active=False,                 # parasitic → 0 (inactive)
        constant_overrides=polaris_consts,      # equalize §2d constants
        n_points=_SECTION_N_POINTS,
    )
    q_seeded = float(seeded.gain.Q_eng_gross)
    q_held = float(held.gain.Q_eng_gross)
    return {
        "Q_eng_gross_seeded": q_seeded,
        "Q_eng_gross_held_floor": q_held,
        "abs_diff": abs(q_seeded - q_held),
    }


# ===========================================================================
# Prompt 2 — render: Polaris / Lackner section
# ===========================================================================

_POLARIS_KEYS = {
    "fill": "polaris_fill_density",
    "bw": "polaris_magnet_strength",
    "vmerge": "polaris_pulse_speed",
    "thold": "polaris_compression_hold_us",
}


_HYP_SUB_HYPOTHETICAL = "Hypothetical"
_HYP_SUB_ORION = "Orion"
_HYP_SUBMODES = (_HYP_SUB_HYPOTHETICAL, _HYP_SUB_ORION)

# Session keys for multi/lifetime runs in the Hypothetical section.
_HYP_RESULT_B = "hyp_multi_result"
_HYP_RESULT_C = "hyp_lifetime_result"
_HYP_N_PULSES = "hyp_n_pulses"
_HYP_LIFETIME_YEARS = "hyp_lifetime_years"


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


def _polaris_params_from_session() -> SinglePulseParams:
    """Read Polaris §2b sliders from session (sidebar widgets)."""
    return SinglePulseParams(
        fill_density=float(st.session_state[_POLARIS_KEYS["fill"]]),
        magnet_strength=float(st.session_state[_POLARIS_KEYS["bw"]]),
        pulse_speed=float(st.session_state[_POLARIS_KEYS["vmerge"]]),
        # Merge-efficiency slider removed (owner decision 2026-07-06) — f_merge fixed at
        # its nominal default (SinglePulseParams.pulse_offset default).
        compression_hold=float(st.session_state[_POLARIS_KEYS["thold"]]) * 1e-6,
    )


def render_polaris_sidebar() -> None:
    """Sidebar controls for Polaris / Lackner — pulse parameters + circuit recovery."""
    st.markdown("**Pulse Parameters**")
    st.slider(
        "Fill Density", cfg.HELION_POLARIS_FILL_LO, cfg.HELION_POLARIS_FILL_HI,
        value=cfg.HELION_FILL_DENSITY_NOMINAL, key=_POLARIS_KEYS["fill"], step=0.05,
    )
    st.slider(
        "Magnet Strength", cfg.HELION_POLARIS_B_W_PEAK_LO, cfg.HELION_POLARIS_B_W_PEAK_HI,
        value=cfg.HELION_B_W_PEAK_NOMINAL, key=_POLARIS_KEYS["bw"], step=0.5,
    )
    st.slider(
        "Hold Time (µs)",
        cfg.HELION_UI_T_HOLD_LO * 1e6, cfg.HELION_UI_T_HOLD_HI * 1e6,
        value=cfg.HELION_T_HOLD_NOMINAL * 1e6, key=_POLARIS_KEYS["thold"], step=1.0,
        help="Burn-window hold. τ_E (burn-entry confinement time) is shown in the KPI "
             "panel — holding well past τ_E lets the plasma decay during the hold.",
    )
    st.slider(
        "Merge Speed",
        cfg.HELION_POLARIS_V_MERGE_LO, cfg.HELION_POLARIS_V_MERGE_HI,
        value=cfg.HELION_V_MERGE_NOMINAL, key=_POLARIS_KEYS["vmerge"], step=1.0e4, format="%.2e",
    )

    _render_eta_circuit_slider()

    if st.button("Run Pulse", key="polaris_run", type="primary", use_container_width=True):
        params = _polaris_params_from_session()
        eta_circuit = float(st.session_state.get("helion_lever_eta_circuit", cfg.ETA_CIRCUIT_DEFAULT))
        with st.spinner("Running pulse…"):
            st.session_state["polaris_snapshot"] = compute_polaris_snapshot(
                params, eta_circuit=eta_circuit,
            )


def _polaris_sliders() -> SinglePulseParams:
    """Legacy entry — returns params from sidebar session keys."""
    return _polaris_params_from_session()


def _render_polaris_collapse_plot(snap: PolarisSnapshot) -> None:
    """Graph 1 — T_i(t), T_e(t), ratio overlaid; burn-hold shaded; τ_eq vs t_hold."""
    result = snap.result
    t_us = result.t * 1e6
    tr = result.traces
    sched = result.schedule
    burn0_us = sched.t_burn_start * 1e6
    burn1_us = sched.t_burn_end * 1e6

    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(go.Scatter(x=t_us, y=tr.T_i, name="Ion Temp",
                             line=dict(color=COLORS["orange"], width=2)), secondary_y=False)
    fig.add_trace(go.Scatter(x=t_us, y=tr.T_e, name="Electron Temp",
                             line=dict(color=COLORS["green"], width=2)), secondary_y=False)
    fig.add_trace(go.Scatter(x=t_us, y=tr.T_ratio, name="Ion / Electron",
                             line=dict(color=COLORS["cyan"], width=2, dash="dot")), secondary_y=True)
    fig.add_vrect(x0=burn0_us, x1=burn1_us, fillcolor=COLORS["muted"], opacity=0.12,
                  line_width=0, annotation_text="Hold", annotation_position="top left")
    fig.update_xaxes(title_text="Pulse time [µs]")
    fig.update_yaxes(title_text="Temperature [keV]", secondary_y=False)
    fig.update_yaxes(title_text="Ion vs Electron Temp Ratio", secondary_y=True)
    _styled_figure(fig, height=380, title="Temperature Ratio Over Pulse")
    render_plotly_chart(fig, use_container_width=True)


def _render_recirc_waterfall(snap: PolarisSnapshot) -> None:
    """Graph 2 — recirculating energy waterfall: E_cap → compression + [H-15] §3.9 vacuum-
    field circuit recovery → (fusion, tiny). The circuit-recovery step is 0 at the
    Faithful/Polaris lock (η_circuit = 0) and material when the slider opens it.

    Every step is the SAME quantity that enters Q_eng ([H-15]): the three recovery bars
    are E_recov_comp, E_recov_circuit, E_recov_fus, so the "Recovered" total equals
    Q_eng_gross · E_cap exactly and matches the headline. The Fusion bar is the RECOVERED
    charged-fusion energy (η·E_fus_charged_coupled = g.E_recov_fus), NOT diag.E_fus_J —
    the latter is the gross fusion yield (neutrons + uncoupled charged) which never enters
    the wall-plug budget, so plotting it here would overstate the recovered total."""
    g = snap.gain
    # Energy actually recovered into the [H-15] wall-plug budget (matches Q_eng_gross·E_cap).
    e_recov_fus = g.E_recov_fus
    e_recovered = g.E_recov_comp + g.E_recov_circuit + e_recov_fus
    e_unrecovered = g.E_cap - g.E_recov_comp   # magnitude of the loss step
    fig = go.Figure(go.Waterfall(
        orientation="v",
        measure=["absolute", "relative", "relative", "relative", "total"],
        x=["Capacitor Input", "Unrecovered", "Circuit Recovery", "Fusion", "Recovered"],
        y=[g.E_cap, -e_unrecovered, g.E_recov_circuit, e_recov_fus, 0.0],
        text=[_fmt_sci(g.E_cap, 2), _fmt_sci(e_unrecovered, 2),
              _fmt_sci(g.E_recov_circuit, 2), _fmt_sci(e_recov_fus, 2), _fmt_sci(e_recovered, 2)],
        connector=dict(line=dict(color=COLORS["border"])),
        decreasing=dict(marker=dict(color="#e74c3c")),
        increasing=dict(marker=dict(color=COLORS["green"])),
        totals=dict(marker=dict(color=COLORS["cyan"])),
    ))
    fig.update_yaxes(title_text="Energy per pulse [J]")
    _styled_figure(fig, height=360, title="Energy Recovery")
    render_plotly_chart(fig, use_container_width=True)


def _render_power_balance_log(snap: PolarisSnapshot) -> None:
    """Graph 3 — log-axis power-balance trace: P_comp, P_fus, P_brem, P_ei, P_trans."""
    result = snap.result
    t_us = result.t * 1e6
    pb = power_balance_traces(result)
    fig = go.Figure()
    series = (
        ("Compression", COLORS["cyan"], "P_comp"),
        ("Fusion", "#e74c3c", "P_fus"),
        ("Radiation", "#9b59b6", "P_brem"),
        ("Heat Transfer", COLORS["orange"], "P_ei"),
        ("Transport", COLORS["green"], "P_trans"),
    )
    for name, color, key in series:
        fig.add_trace(go.Scatter(x=t_us, y=pb[key], name=name,
                                 line=dict(color=color, width=2)))
    fig.update_xaxes(title_text="Pulse time [µs]")
    fig.update_yaxes(title_text="Power density [W/m³]", type="log")
    _styled_figure(fig, height=360, title="Power Balance")
    render_plotly_chart(fig, use_container_width=True)


def _render_polaris_standard_graphs(result: SinglePulseRunResult, diag: BurnPeakDiagnostics) -> None:
    """Polaris charts — trajectory, ratios, Lackner, energy partition, findings."""
    _render_trajectory_plots(result)
    _render_contested_ratios(result, diag)
    _render_lackner_dispute()
    _render_ecap_partition(result)
    snap = st.session_state.get("polaris_snapshot")
    if snap is not None:
        _render_polaris_collapse_plot(snap)
        _render_recirc_waterfall(snap)
        _render_power_balance_log(snap)


def render_polaris_lackner_section() -> None:
    """Polaris / Lackner section — sidebar controls, unified results layout."""
    st.subheader("Polaris / Lackner")

    snap: PolarisSnapshot | None = st.session_state.get("polaris_snapshot")
    if snap is None:
        st.info("Set parameters in the sidebar, then **Run Pulse**.")
        return

    _render_section_kpi_block(
        snap.result,
        snap.diag,
        dual_gain=snap.gain,
        key_prefix="polaris",
    )
    st.divider()
    _render_polaris_standard_graphs(snap.result, snap.diag)


# ===========================================================================
# Prompt 3 — render: Hypothetical / Helion section
# ===========================================================================

_HYP_KEYS = {
    "fill": "hyp_fill_density",
    "bw": "hyp_magnet_strength",
    "vmerge": "hyp_pulse_speed",
    "thold": "hyp_compression_hold_us",
    "ratio": "hyp_ti_te_ratio",
    "eta": "hyp_eta_recover",
    "frep": "hyp_f_rep",
    "mode": "hyp_mode",
}

_HYP_MODES = ("Single pulse", "Multi-pulse", "Lifetime")


def _hyp_params_from_session() -> SinglePulseParams:
    return SinglePulseParams(
        fill_density=float(st.session_state[_HYP_KEYS["fill"]]),
        magnet_strength=float(st.session_state[_HYP_KEYS["bw"]]),
        pulse_speed=float(st.session_state[_HYP_KEYS["vmerge"]]),
        # Merge-efficiency slider removed (owner decision 2026-07-06) — f_merge fixed at
        # its nominal default (SinglePulseParams.pulse_offset default).
        compression_hold=float(st.session_state[_HYP_KEYS["thold"]]) * 1e-6,
    )


def _render_hyp_pulse_sliders_sidebar() -> None:
    """Hypothetical pulse sliders — sidebar only."""
    st.slider(
        "Fill Density", cfg.HELION_HYP_FILL_LO, cfg.HELION_HYP_FILL_HI,
        value=cfg.HELION_FILL_DENSITY_NOMINAL, key=_HYP_KEYS["fill"], step=0.05,
    )
    st.slider(
        "Magnet Strength", cfg.HELION_HYP_B_W_PEAK_LO, cfg.HELION_HYP_B_W_PEAK_HI,
        value=cfg.HELION_B_W_PEAK_NOMINAL, key=_HYP_KEYS["bw"], step=0.5,
    )
    st.slider(
        "Hold Time (µs)",
        cfg.HELION_UI_T_HOLD_LO * 1e6, cfg.HELION_UI_T_HOLD_HI * 1e6,
        value=cfg.HELION_T_HOLD_NOMINAL * 1e6, key=_HYP_KEYS["thold"], step=1.0,
        help="Burn-window hold. τ_E (burn-entry confinement time) is shown in the KPI "
             "panel — holding well past τ_E lets the plasma decay during the hold.",
    )
    st.slider(
        "Merge Speed", cfg.HELION_HYP_V_MERGE_LO, cfg.HELION_HYP_V_MERGE_HI,
        value=cfg.HELION_V_MERGE_NOMINAL, key=_HYP_KEYS["vmerge"], step=1.0e4, format="%.2e",
    )


def _render_hyp_lever_sliders_sidebar() -> tuple[float, float, float, str]:
    """Hypothetical levers + mode — sidebar only."""
    ratio = st.slider(
        "Ion vs Electron Temp Ratio",
        cfg.HELION_HYP_TI_TE_RATIO_LO, cfg.HELION_HYP_TI_TE_RATIO_HI,
        value=cfg.TI_TE_RATIO_CEILING, key=_HYP_KEYS["ratio"], step=0.1,
    )
    eta = st.slider(
        "Recovery Efficiency",
        cfg.HELION_HYP_ETA_DEC_LO, cfg.HELION_HYP_ETA_DEC_HI,
        value=cfg.HELION_ETA_DEC, key=_HYP_KEYS["eta"], step=0.0001, format="%.4f",
    )
    mode = st.radio("Run Mode", _HYP_MODES, key=_HYP_KEYS["mode"])
    f_rep = cfg.HELION_F_REP_NOMINAL
    if mode != _HYP_MODES[0]:
        f_rep = st.slider(
            "Repetition Rate",
            cfg.HELION_HYP_F_REP_LO, cfg.F_REP_CEILING_HZ,
            value=cfg.HELION_F_REP_NOMINAL, key=_HYP_KEYS["frep"],
            step=0.1, format="%.4f",
        )
    if mode == _HYP_MODES[1]:
        st.number_input(
            "Pulse Count", min_value=cfg.HELION_N_PULSES_MIN, max_value=cfg.HELION_N_PULSES_MAX,
            value=10, step=1, key=_HYP_N_PULSES,
        )
    elif mode == _HYP_MODES[2]:
        st.slider(
            "Run Duration", cfg.HELION_LIFETIME_YEARS_MIN, cfg.HELION_LIFETIME_YEARS,
            value=1.0, step=0.25, key=_HYP_LIFETIME_YEARS,
        )
        # L4 [H-14] fuel-cycle toggle — only affects the Lifetime run (³He/T breeding +
        # tritium decay). Reuses the canonical lever key so the L4 readout stays in sync.
        st.checkbox(
            "Fuel Breeding (³He/T)", key="helion_lever_breeding",
            help="Enable [H-14] D-D ³He breeding, tritium breeding, and tritium decay "
                 "over core life. Off → closed-inventory burn only.",
        )

    # §2d device constant E_cap — capacitor energy per pulse. This is the DENOMINATOR of
    # Q_eng ([H-15]: Q_eng = E_recovered / E_cap), so it is the single most direct lever on
    # the headline gain. Exposed in Exploration only; presented in MJ. Proprietary/unmodeled
    # (§7): this is a hypothetical engineering input, NOT a Helion device value.
    st.markdown("**Device Constant (Exploration)**")
    st.slider(
        "Capacitor Energy / Pulse [MJ]",
        cfg.HELION_EXP_E_CAP_LO / 1e6, cfg.HELION_EXP_E_CAP_HI / 1e6,
        value=cfg.HELION_E_CAP / 1e6, key="hyp_e_cap_mj", step=0.1, format="%.2f",
        help="E_cap sets the Q_eng denominator ([H-15]). Lower capacitor input per pulse "
             "raises Q_eng directly. ⚠ Proprietary/unmodeled — a hypothetical input only (§7).",
    )
    return float(ratio), float(eta), float(f_rep), str(mode)


def _run_hypothetical_from_sidebar() -> None:
    """Execute the Hypothetical sub-mode run selected in the sidebar."""
    params = _hyp_params_from_session()
    ratio = float(st.session_state[_HYP_KEYS["ratio"]])
    eta = float(st.session_state[_HYP_KEYS["eta"]])
    f_rep = float(st.session_state.get(_HYP_KEYS["frep"], cfg.HELION_F_REP_NOMINAL))
    mode = str(st.session_state[_HYP_KEYS["mode"]])
    eta_circuit = float(st.session_state.get("helion_lever_eta_circuit", cfg.ETA_CIRCUIT_DEFAULT))
    breeding_enabled = bool(st.session_state.get("helion_lever_breeding", cfg.BREEDING_ENABLED_DEFAULT))
    e_cap = float(st.session_state.get("hyp_e_cap_mj", cfg.HELION_E_CAP / 1e6)) * 1e6
    const_ov = {"E_cap": e_cap}
    parasitic_active = mode != _HYP_MODES[0]
    st.session_state["hyp_lever_cache"] = (eta, f_rep, eta_circuit)
    # Mirror the live hyp_* lever values into the canonical L1/L3 keys the shared
    # comparison charts (_render_exploration_lever_charts / L4 readout) read, so those
    # charts reflect the current slider positions rather than stale defaults.
    st.session_state["helion_lever_eta_recover"] = eta
    st.session_state["helion_lever_ti_te"] = ratio
    st.session_state["helion_lever_f_rep"] = f_rep
    st.session_state.pop(_HYP_RESULT_B, None)
    st.session_state.pop(_HYP_RESULT_C, None)

    levers = _held_lever_overrides(
        ti_te_ratio=ratio, eta_recover=eta, f_rep=f_rep, eta_circuit=eta_circuit,
        breeding_enabled=breeding_enabled,
    )
    if mode == _HYP_MODES[1]:
        mp = MultiPulseParams(
            pulse=params.model_copy(update={"n_points": _SECTION_N_POINTS}),
            n_pulses=int(st.session_state[_HYP_N_PULSES]),
            f_rep=f_rep,
        )
        st.session_state[_HYP_RESULT_B] = run_mode_b(mp, profile=EXPERIMENTAL)
    elif mode == _HYP_MODES[2]:
        lp = LifetimeParams(
            pulse=params.model_copy(update={"n_points": _SECTION_N_POINTS}),
            t_years=float(st.session_state[_HYP_LIFETIME_YEARS]),
            f_rep=f_rep,
        )
        st.session_state[_HYP_RESULT_C] = run_mode_c(
            lp, profile=EXPERIMENTAL, lever_overrides=levers,
        )

    st.session_state["hyp_snapshot"] = compute_hypothetical_snapshot(
        params, ti_te_ratio=ratio, eta_recover=eta, f_rep=f_rep,
        parasitic_active=parasitic_active, eta_circuit=eta_circuit,
        constant_overrides=const_ov,
    )


def render_hypothetical_orion_sidebar() -> None:
    """Sidebar for Hypothetical / Orion — sub-mode selector, sliders, circuit recovery, run."""
    submode = st.radio(
        "Mode",
        _HYP_SUBMODES,
        key="hyp_orion_submode",
    )

    if submode == _HYP_SUB_ORION:
        _render_orion_sidebar_controls()
        return

    st.markdown("**Pulse Parameters**")
    _render_hyp_pulse_sliders_sidebar()

    st.markdown("**Levers**")
    # Single canonical set of lever sliders. The previous duplicate
    # `_render_exploration_lever_sliders()` call rendered a second identical set of
    # Recovery/Rep-rate/Ratio sliders (helion_lever_* keys) that the run ignored — the
    # run reads the hyp_* keys — so those twins never moved the KPIs/Q_eng/net-energy
    # bar. Removed; the L1–L4 comparison charts now mirror these live values.
    _render_hyp_lever_sliders_sidebar()

    _render_eta_circuit_slider()

    if st.button("Run Pulse", key="hyp_run", type="primary", use_container_width=True):
        with st.spinner("Running pulse…"):
            _run_hypothetical_from_sidebar()


def _hyp_base_sliders() -> SinglePulseParams:
    """Legacy — returns params from session."""
    return _hyp_params_from_session()


def _hyp_levers() -> tuple[float, float, float, float, str]:
    """Legacy inline levers — prefer sidebar path."""
    ratio = float(st.session_state.get(_HYP_KEYS["ratio"], cfg.TI_TE_RATIO_CEILING))
    eta = float(st.session_state.get(_HYP_KEYS["eta"], cfg.HELION_ETA_DEC))
    f_rep = float(st.session_state.get(_HYP_KEYS["frep"], cfg.HELION_F_REP_NOMINAL))
    eta_circuit = float(st.session_state.get("helion_lever_eta_circuit", cfg.ETA_CIRCUIT_DEFAULT))
    mode = str(st.session_state.get(_HYP_KEYS["mode"], _HYP_MODES[0]))
    return ratio, eta, f_rep, eta_circuit, mode


def _render_hyp_ratio_sweep(
    params: SinglePulseParams, eta: float, f_rep: float,
    *, eta_circuit: float = 0.0, e_cap_j: float | None = None,
) -> None:
    """Graph 1 — Q_eng_gross vs sustained T_i/T_e with Q=1 line and ~2.7 collapse band.

    Computed at the section's live [H-15] operating point (E_cap slider + η_circuit) so the
    curve level matches the headline KPI rather than the default-E_cap / η_circuit=0 floor."""
    overrides = {"E_cap": float(e_cap_j)} if e_cap_j is not None else None
    sw = sweep_held_ratio(
        params, eta_recover=eta, f_rep=f_rep,
        eta_circuit=eta_circuit, constant_overrides=overrides,
    )
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=sw["ratio"], y=sw["Q_eng_gross"], name="Q eng",
                             line=dict(color=COLORS["cyan"], width=3)))
    fig.add_hline(y=1.0, line=dict(color="#e74c3c", dash="dash"),
                  annotation_text="Q eng = 1", annotation_position="top left")
    fig.add_vrect(x0=cfg.TI_TE_RATIO_FLOOR, x1=cfg.TI_TE_RATIO_FLOOR + 0.05,
                  fillcolor=COLORS["muted"], opacity=0.25, line_width=0,
                  annotation_text="Polaris (~2.7)", annotation_position="top right")
    fig.update_xaxes(title_text="Ion vs Electron Temp Ratio")
    fig.update_yaxes(title_text="Q eng")
    _styled_figure(fig, height=360, title="Q eng vs Temperature Ratio")
    render_plotly_chart(fig, use_container_width=True)


def _render_hyp_fus_vs_brem(params: SinglePulseParams, eta: float, f_rep: float) -> None:
    """Graph 2 — fusion power vs brem power as T_e is held down (window opening)."""
    sw = sweep_held_ratio(params, eta_recover=eta, f_rep=f_rep)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=sw["ratio"], y=sw["P_fus"], name="Fusion Power",
                             line=dict(color="#e74c3c", width=2)))
    fig.add_trace(go.Scatter(x=sw["ratio"], y=sw["P_brem"], name="Radiation Loss",
                             line=dict(color="#9b59b6", width=2)))
    fig.update_xaxes(title_text="Ion vs Electron Temp Ratio")
    fig.update_yaxes(title_text="Power density [W/m³]", type="log")
    _styled_figure(fig, height=340, title="Fusion Power vs Radiation Loss")
    render_plotly_chart(fig, use_container_width=True)


def _render_hyp_wallplug(snap: HypotheticalSnapshot) -> None:
    """Graph 3 — whole-plant P_avg_net vs rep rate (NOT a per-pulse-Q plot).

    f_rep above the single Helion-stated point (~1 Hz, S7) is illustrative only — Helion
    states design intent of "continuing to improve rep rate" (S8) but no second concrete
    number, so there is no sourced ceiling to anchor a corner at the way L1/L3 have one.
    f_rep changes ONLY this whole-plant figure; per-pulse Q_eng_gross is invariant under
    it by construction (test_single_pulse_q_eng_invariant_to_f_rep /
    test_f_rep_does_not_move_q_eng_gross).
    """
    sw = avg_wall_plug_vs_f_rep(snap)
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(go.Scatter(x=sw["f_rep"], y=sw["P_avg_net_W"], name="Net Power",
                             line=dict(color=COLORS["green"], width=2)), secondary_y=False)
    fig.add_trace(go.Scatter(x=sw["f_rep"], y=sw["P_net_W"], name="Recovered − Overhead",
                             line=dict(color=COLORS["muted"], width=1, dash="dot")), secondary_y=False)
    fig.add_trace(go.Scatter(x=sw["f_rep"], y=sw["Q_eng_system"], name="System Q eng",
                             line=dict(color=COLORS["cyan"], width=2)), secondary_y=True)
    fig.add_trace(go.Scatter(x=sw["f_rep"], y=sw["Q_eng_gross_ceiling"], name="Pulse Q eng",
                             line=dict(color="#e74c3c", width=1, dash="dash")), secondary_y=True)
    fig.add_hline(y=0.0, line=dict(color=COLORS["muted"], width=1.0, dash="dash"), secondary_y=False)
    fig.add_vline(
        x=cfg.HELION_F_REP_NOMINAL,
        line=dict(color=COLORS["orange"], width=1.5, dash="dot"),
        annotation_text=f"~{cfg.HELION_F_REP_NOMINAL:.0f} Hz",
        annotation_position="top right",
    )
    fig.update_xaxes(title_text="Repetition Rate [Hz]", type="log")
    fig.update_yaxes(title_text="Power [W]", secondary_y=False)
    fig.update_yaxes(title_text="Q eng", secondary_y=True)
    _styled_figure(fig, height=340, title="Net Power vs Repetition Rate")
    render_plotly_chart(fig, use_container_width=True)


def _render_hyp_two_channel_waterfall(snap: HypotheticalSnapshot) -> None:
    """Energy recovery waterfall — E_cap minus the unrecovered loss lands on the total
    recovered energy across all [H-15] channels (compression + fusion + η_circuit vacuum-
    field recovery). The final "Recovered" total = Q_eng_gross · E_cap, matching the
    headline KPI: capacitor input drops by the unrecovered remainder to the recovered floor."""
    g = snap.gain
    e_recovered = g.E_recov_comp + g.E_recov_circuit + g.E_recov_fus
    e_unrecovered = g.E_cap - e_recovered
    fig = go.Figure(go.Waterfall(
        orientation="v",
        measure=["absolute", "relative", "total"],
        x=["Capacitor Input", "Unrecovered", "Recovered"],
        y=[g.E_cap, -e_unrecovered, 0.0],
        text=[_fmt_sci(g.E_cap, 2), _fmt_sci(e_unrecovered, 2), _fmt_sci(e_recovered, 2)],
        connector=dict(line=dict(color=COLORS["border"])),
        decreasing=dict(marker=dict(color="#e74c3c")),
        totals=dict(marker=dict(color=COLORS["green"])),
    ))
    fig.update_yaxes(title_text="Energy per pulse [J]")
    _styled_figure(fig, height=340, title="Energy Recovery")
    render_plotly_chart(fig, use_container_width=True)


def _render_hyp_standard_graphs(snap: HypotheticalSnapshot) -> None:
    """Hypothetical charts — levers, sweeps, and findings."""
    params = snap.params
    eta_c, frep_c, eta_circ_c = st.session_state.get(
        "hyp_lever_cache", (snap.eta_recover, snap.f_rep, 0.0)
    )
    # E_cap from the run's own gain (reflects the live E_cap slider) so the ratio-sweep
    # Q_eng curve is anchored to the same [H-15] denominator as the headline KPI.
    e_cap_j = float(snap.gain.E_cap)
    from helion_modes import EXPERIMENTAL

    _render_exploration_lever_charts(params)
    _render_recovery_approach_curve(params)
    _render_cadence_sensitivity(params)
    _render_eta_dec_sensitivity(params)
    _render_system_power(params, EXPERIMENTAL)
    _render_hyp_ratio_sweep(params, eta_c, frep_c, eta_circuit=eta_circ_c, e_cap_j=e_cap_j)
    _render_hyp_fus_vs_brem(params, eta_c, frep_c)
    if snap.parasitic_active:
        _render_hyp_wallplug(snap)
    _render_hyp_two_channel_waterfall(snap)

    multi = st.session_state.get(_HYP_RESULT_B)
    if multi is not None:
        _render_train_summary(multi)

    lt_bundle = st.session_state.get(_HYP_RESULT_C)
    if lt_bundle is not None:
        lt = lt_bundle.lifetime
        _render_lifetime_trajectories(lt)
        _render_lifetime_fusion_split(lt)
        _render_lifetime_summary(lt, lt.final_snapshot)


def render_hypothetical_helion_section() -> None:
    """Hypothetical exploration — main content (sidebar controls separate)."""
    st.subheader("Hypothetical")

    snap: HypotheticalSnapshot | None = st.session_state.get("hyp_snapshot")
    if snap is None:
        st.info("Set parameters in the sidebar, then **Run Pulse**.")
        return

    _render_section_kpi_block(
        snap.result,
        snap.diag,
        dual_gain=snap.gain,
        key_prefix="hypothetical",
    )
    st.divider()
    _render_hyp_standard_graphs(snap)


def render_hypothetical_orion_section() -> None:
    """Hypothetical / Orion — routes to the active sub-mode main panel."""
    submode = st.session_state.get("hyp_orion_submode", _HYP_SUB_HYPOTHETICAL)
    if submode == _HYP_SUB_ORION:
        render_orion_projection_section()
    else:
        render_hypothetical_helion_section()


# ===========================================================================
# Orion-Class Projection section — separate labeled mode over the SAME engine.
# ===========================================================================


def compute_orion_snapshot(
    params: SinglePulseParams,
    *,
    profile,
    ti_te_ratio: float,
    eta_recover: float,
    f_rep: float,
    parasitic_active: bool,
    eta_circuit: float = 0.0,
    n_points: int = _SECTION_N_POINTS,
) -> HypotheticalSnapshot:
    """Run one Orion-class pulse on the SAME engine, with the scaled ORION_* profile."""
    p = params.model_copy(update={"n_points": n_points})
    levers = _held_lever_overrides(
        ti_te_ratio=ti_te_ratio, eta_recover=eta_recover, f_rep=f_rep, eta_circuit=eta_circuit,
    )
    result = run_mode_a(p, profile=profile, tie_te_mode="held", lever_overrides=levers)
    diag = extract_burn_peak_diagnostics(result)
    gain = dual_gain_for(result, f_rep=f_rep, parasitic_active=parasitic_active)
    return HypotheticalSnapshot(
        params=p,
        result=result,
        diag=diag,
        gain=gain,
        ti_te_ratio=float(ti_te_ratio),
        eta_recover=float(eta_recover),
        roundtrip_loss=1.0 - float(eta_recover) ** 2,
        f_rep=float(f_rep),
        parasitic_active=bool(parasitic_active),
    )


def _orion_size_toggle_sidebar() -> str:
    """Size interpretation toggle — sidebar variant."""
    keys = list(ORION_SIZE_INTERPRETATIONS)
    labels = {k: v.label for k, v in ORION_SIZE_INTERPRETATIONS.items()}
    choice = st.radio(
        "Device Size",
        keys,
        key=_ORION_KEYS["size"],
        format_func=lambda k: labels[k],
    )
    return str(choice)


def _render_orion_sidebar_controls() -> None:
    """Orion sub-mode sidebar — size, levers, circuit recovery, run."""
    st.markdown("**Device Size**")
    size_key = _orion_size_toggle_sidebar()
    profile = _ORION_PROFILE_BY_SIZE[size_key]

    st.markdown("**Levers**")
    st.slider(
        "Ion vs Electron Temp Ratio",
        cfg.HELION_HYP_TI_TE_RATIO_LO, cfg.HELION_HYP_TI_TE_RATIO_HI,
        value=cfg.TI_TE_RATIO_CEILING, key=_ORION_KEYS["ratio"], step=0.1,
    )
    eta = st.slider(
        "Recovery Efficiency",
        cfg.HELION_HYP_ETA_DEC_LO, cfg.HELION_HYP_ETA_DEC_HI,
        value=cfg.HELION_ETA_DEC, key=_ORION_KEYS["eta"], step=0.0001, format="%.4f",
    )
    mode = st.radio("Run Mode", _ORION_MODES, key=_ORION_KEYS["mode"])
    if mode != _ORION_MODES[0]:
        st.slider(
            "Repetition Rate",
            cfg.HELION_HYP_F_REP_LO, cfg.F_REP_CEILING_HZ,
            value=cfg.ORION_F_REP_HZ, key=_ORION_KEYS["frep"], step=0.1, format="%.4f",
        )

    _render_eta_circuit_slider()

    if st.button("Run Pulse", key="orion_run", type="primary", use_container_width=True):
        ratio = float(st.session_state[_ORION_KEYS["ratio"]])
        f_rep = float(st.session_state.get(_ORION_KEYS["frep"], cfg.ORION_F_REP_HZ))
        eta_circuit = float(st.session_state.get("helion_lever_eta_circuit", cfg.ETA_CIRCUIT_DEFAULT))
        parasitic_active = mode != _ORION_MODES[0]
        params = nominal_single_pulse_params()
        with st.spinner("Running pulse…"):
            st.session_state["orion_snapshot"] = compute_orion_snapshot(
                params, profile=profile, ti_te_ratio=ratio, eta_recover=eta,
                f_rep=f_rep, parasitic_active=parasitic_active, eta_circuit=eta_circuit,
            )


def _orion_size_toggle() -> str:
    """Legacy inline size toggle."""
    return _orion_size_toggle_sidebar()


def _orion_levers() -> tuple[float, float, float, str]:
    """Legacy — read Orion levers from session."""
    ratio = float(st.session_state.get(_ORION_KEYS["ratio"], cfg.TI_TE_RATIO_CEILING))
    eta = float(st.session_state.get(_ORION_KEYS["eta"], cfg.HELION_ETA_DEC))
    f_rep = float(st.session_state.get(_ORION_KEYS["frep"], cfg.ORION_F_REP_HZ))
    mode = str(st.session_state.get(_ORION_KEYS["mode"], _ORION_MODES[0]))
    return ratio, eta, f_rep, mode


def render_orion_projection_section() -> None:
    """Orion-Class Projection — main content (sidebar controls separate)."""
    st.subheader("Orion")

    snap: HypotheticalSnapshot | None = st.session_state.get("orion_snapshot")
    if snap is None:
        st.info("Set parameters in the sidebar, then **Run Pulse**.")
        return

    _render_section_kpi_block(
        snap.result,
        snap.diag,
        dual_gain=snap.gain,
        key_prefix="orion",
    )
    st.divider()
    _render_trajectory_plots(snap.result)
    _render_contested_ratios(snap.result, snap.diag)
    _render_ecap_partition(snap.result)


# ===========================================================================
# Single-mode educational narrative — the five-beat "Lackner dispute" page.
#
# Collapses the former two-view (Polaris/Lackner + Hypothetical/Orion) UI into
# one guided walkthrough. It drives the SAME single engine and reuses the SAME
# graph renderers as the section functions above; only presentation/orchestration
# is new. HelionTwoModeSpec.md is superseded on PRESENTATION only — no [H-n]
# equation, the §6.2 engine-identity seam, or the honest-framing gates change.
# The five beats:
#   ① How the FRC works        — technology (real modeled pulse)
#   ② The Lackner critique      — P_ei vs P_fus + ratio collapse (from our engine)
#   ③ The 0D result             — Q_sci ≈ 9e-4, fusion ~1000× too small
#   ④ Helion's rebuttals modeled — sourced levers + approach curve + Orion scale
#   ⑤ Why 0D can't settle it     — kinetic/profile/MHD physics outside scope
# ===========================================================================

_NARR_INIT_KEY = "_helion_narrative_inited"


def _narrative_base_params() -> SinglePulseParams:
    """Nominal single-pulse params used for every beat (lever-independent)."""
    return nominal_single_pulse_params()


def _ensure_faithful_snapshot(
    params: SinglePulseParams, *, eta_circuit: float, force: bool = False,
) -> PolarisSnapshot:
    """Faithful (seeded, Polaris) snapshot — beats ①②③. Cached by η_circuit (Phase 5.7)."""
    snap = st.session_state.get("polaris_snapshot")
    cached_eta = st.session_state.get("polaris_snapshot_eta_circuit")
    if force or snap is None or cached_eta != float(eta_circuit):
        snap = compute_polaris_snapshot(params, eta_circuit=eta_circuit)
        st.session_state["polaris_snapshot"] = snap
        st.session_state["polaris_snapshot_eta_circuit"] = float(eta_circuit)
    return snap


def _ensure_orion_snapshot(
    params: SinglePulseParams, *, eta_circuit: float, force: bool = False,
) -> HypotheticalSnapshot:
    """Orion (scaled-device) snapshot for beat ④, run at FAVORABLE assumptions
    (contested ratio + recovery both at their ceilings) to make the point that even so
    Q_eng lands far below 1. Cached by η_circuit — auto-reruns on slider change (Phase 5.7)."""
    snap = st.session_state.get("orion_snapshot")
    cached_eta = st.session_state.get("orion_snapshot_eta_circuit")
    if force or snap is None or cached_eta != float(eta_circuit):
        snap = compute_orion_snapshot(
            params,
            profile=ORION_VOLUME_2X,
            ti_te_ratio=cfg.TI_TE_RATIO_CEILING,
            eta_recover=cfg.ETA_RECOVER_CEILING,
            f_rep=cfg.HELION_F_REP_NOMINAL,
            parasitic_active=False,
            eta_circuit=eta_circuit,
        )
        st.session_state["orion_snapshot"] = snap
        st.session_state["orion_snapshot_eta_circuit"] = float(eta_circuit)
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


def _repeat_accounting_from_session(
    base_params: SinglePulseParams,
    *,
    eta_circuit: float,
) -> RepeatPulseAccountingSnapshot:
    """Reuse the same pulse in one cadence + breeding accounting view."""
    years = float(st.session_state.get("helion_repeat_years", 1.0))
    levers = {
        "eta_recover": float(st.session_state.get("helion_lever_eta_recover", cfg.ETA_RECOVER_DEFAULT)),
        "eta_circuit": float(eta_circuit),
        "f_rep": float(st.session_state.get("helion_lever_f_rep", cfg.F_REP_DEFAULT_HZ)),
        "ti_te_ratio": float(st.session_state.get("helion_lever_ti_te", cfg.TI_TE_RATIO_FLOOR)),
        "breeding_enabled": bool(st.session_state.get("helion_lever_breeding", cfg.BREEDING_ENABLED_DEFAULT)),
    }
    pulse = compute_hypothetical_snapshot(
        base_params,
        ti_te_ratio=levers["ti_te_ratio"],
        eta_recover=levers["eta_recover"],
        f_rep=levers["f_rep"],
        parasitic_active=True,
        eta_circuit=levers["eta_circuit"],
    )
    bundle = run_mode_c(
        LifetimeParams(
            pulse=base_params.model_copy(update={"n_points": 180}),
            t_years=years,
            f_rep=levers["f_rep"],
            n_points=160,
        ),
        profile=EXPERIMENTAL,
        lever_overrides=levers,
    )
    avg_recovered = (
        pulse.gain.E_recov_comp + pulse.gain.E_recov_fus + pulse.gain.E_recov_circuit
    ) * levers["f_rep"]
    avg_input = pulse.gain.E_cap * levers["f_rep"] + pulse.gain.P_parasitic
    return RepeatPulseAccountingSnapshot(
        pulse=pulse,
        lifetime=bundle.lifetime,
        pulses_per_year=levers["f_rep"] * cfg.SECONDS_PER_YEAR,
        avg_recovered_power_W=avg_recovered,
        avg_input_power_W=avg_input,
        avg_net_power_W=float(pulse.gain.P_avg_net_W),
    )


def _render_repeat_accounting(base_params: SinglePulseParams, *, eta_circuit: float) -> None:
    """Single accounting panel replacing separate multi-pulse/lifetime UI stacks."""
    st.subheader("Repeat this pulse")
    st.caption(blurb("helion_repeat_accounting"))
    snap = _repeat_accounting_from_session(base_params, eta_circuit=eta_circuit)
    lifetime = snap.lifetime
    final = lifetime.final_snapshot
    c1, c2, c3, c4 = st.columns(4)
    c1.metric(
        "Pulses / year",
        f"{snap.pulses_per_year:,.0f}",
        help="Repetition rate multiplied by one calendar year.",
    )
    c2.metric(
        "Average recovered power",
        f"{snap.avg_recovered_power_W / 1.0e6:.2f} MW",
        help="Recovered compression + circuit + charged-fusion energy, averaged at the chosen cadence.",
    )
    c3.metric(
        "Average wall-plug net",
        f"{snap.avg_net_power_W / 1.0e6:.2f} MW",
        help="Whole-plant average power after capacitor recharge and parasitic loads.",
    )
    c4.metric(
        "³He balance after horizon",
        _fmt_sci(final.N_He3_bulk - cfg.HELION_BULK_N_HE3_0, 2),
        help="Change in bulk helium-3 inventory over the selected repeat horizon.",
    )
    st.caption(
        f"Current horizon: {lifetime.sim_years:.1f} yr. Fuel breeding is "
        f"{'ON' if st.session_state.get('helion_lever_breeding', cfg.BREEDING_ENABLED_DEFAULT) else 'OFF'}."
    )
    _render_lifetime_trajectories(lifetime)


def render_helion_narrative_sidebar() -> None:
    """Light sidebar for the single-mode narrative.

    The faithful pulse auto-computes on load, so the page renders fully without any
    click; the beat-④ exploration controls drive the comparison and repeat-accounting
    panels live on rerun.
    """
    # One-time: seed the contested-ratio dial at its ceiling so the rebuttals demo opens
    # on the "IF the high ratio holds" case rather than the collapsed floor.
    if not st.session_state.get(_NARR_INIT_KEY):
        st.session_state["helion_lever_ti_te"] = cfg.TI_TE_RATIO_CEILING
        st.session_state[_NARR_INIT_KEY] = True

    st.markdown("**Helion's rebuttal levers**")
    st.caption(
        "Conditional (IF) inputs on the same engine — not model predictions. These live "
        "controls drive the **lever cards, comparison charts, and repeat-this-pulse "
        "accounting in beat ④**. They do not touch the faithful baseline in beats ①–③. "
        "Each bound is Helion's own published figure, so the demo can trend toward the "
        "net-energy line without being able to fake crossing it."
    )
    st.slider(
        "Direct conversion efficiency",
        cfg.ETA_RECOVER_SWEEP_FLOOR, cfg.ETA_RECOVER_CEILING,
        key="helion_lever_eta_recover", step=0.01,
        help="Direct conversion efficiency (η_recover) — L1 (S1/S2/S3). Hard-capped "
             "at 0.95 — Helion's own stated breakeven-recovery threshold — so the demo "
             "trends toward but cannot fake Q_eng = 1. ⚠ Helion's direct energy "
             "conversion efficiency is proprietary and not modelled. This is a "
             "hypothetical input only.",
    )
    st.slider(
        "Ion vs electron temp ratio T_i/T_e",
        cfg.TI_TE_RATIO_FLOOR, cfg.TI_TE_RATIO_CEILING,
        key="helion_lever_ti_te", step=0.1,
        help="L3 (S6; contested by Lackner S5). An assumption injection that OVERRIDES the "
             "[H-9] equipartition collapse — never a model output.",
    )
    st.slider(
        "Repetition rate f_rep [Hz]",
        cfg.F_REP_DEFAULT_HZ, cfg.F_REP_CEILING_HZ,
        key="helion_lever_f_rep", step=0.1,
        help="L2 (S7/S8). Raises AVERAGE power only — per-pulse Q_eng is invariant under it.",
    )
    st.checkbox(
        "Enable fuel breeding",
        key="helion_lever_breeding",
        help="L4 [H-14]. Turns long-scale ³He / tritium breeding bookkeeping on or off in "
             "the repeat-this-pulse accounting panel.",
    )
    st.slider(
        "Repeat horizon [yr]",
        min_value=float(cfg.HELION_LIFETIME_YEARS_MIN),
        max_value=5.0,
        key="helion_repeat_years",
        step=0.5,
        help="How long to repeat the current pulse in the accounting view.",
    )
    # Slider label carries the plain-language name — no duplicate heading.
    _render_eta_circuit_slider()
    st.caption(
        "Feeds the faithful pulse accounting and the repeat-this-pulse panel; changing "
        "the slider recomputes them automatically."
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


def _render_beat_rebuttals(base_params: SinglePulseParams, *, eta_circuit: float) -> None:
    st.header("④ Helion's rebuttals, modeled")
    st.markdown(blurb("helion_beat_rebuttals"))
    # The "every lever is a conditional IF" contract governs the levers below, so it is
    # stated here — where the reader meets them — rather than at the foot of the beat.
    st.info(HYPOTHETICAL_SECTION_DISCLAIMER)
    _render_lever_rebuttal_cards()
    st.divider()
    _render_recovery_approach_curve(base_params)
    _render_exploration_lever_charts(base_params)
    st.divider()
    _render_repeat_accounting(base_params, eta_circuit=eta_circuit)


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

    Auto-computes the faithful and Orion snapshots on first load (lever-independent), then
    renders beats ①–⑤ top to bottom. The rebuttal levers in the sidebar drive beat ④'s
    comparison charts live on rerun; nothing forces the reader to click Run."""
    params = _narrative_base_params()
    eta_circuit = float(
        st.session_state.get("helion_lever_eta_circuit", cfg.ETA_CIRCUIT_DEFAULT)
    )
    faithful = _ensure_faithful_snapshot(params, eta_circuit=eta_circuit)

    st.markdown(blurb("helion_intro"))
    _render_reading_map()
    st.divider()
    _render_beat_tech(faithful)
    st.divider()
    _render_beat_critique(faithful)
    st.divider()
    _render_beat_0d_demo(faithful)
    st.divider()
    _render_beat_rebuttals(params, eta_circuit=eta_circuit)
    st.divider()
    _render_beat_why_0d()
