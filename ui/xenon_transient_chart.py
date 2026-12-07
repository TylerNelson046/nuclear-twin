# ui/xenon_transient_chart.py — Xenon & Samarium transient visualization.
#
# Dual-panel Plotly chart for the OPERATIONAL mode dashboard.  Shows how
# fission-product poisons evolve after a power change, making xenon oscillations
# and the "iodine pit" physically visible.
#
# Panel 1 (top, 60 %): I-135 / Xe-135 / Sm-149 concentrations normalized to
#   their rated-power equilibrium values.  Equilibrium reference = 1.0.
# Panel 2 (bottom, 40 %): Xe-135 and Sm-149 reactivity worth [pcm].  Xe-135
#   precluded-restart zone shaded when |ρ_Xe| exceeds available rod worth.
#
# Three scenarios (toggle buttons):
#   Steady State  — all poisons at equilibrium; flat lines at 1.0 / -eq pcm.
#   Post-Shutdown — φ → 0 at t=0; Xe peaks (iodine pit) then decays over ~40 h.
#   Load Follow   — two 50 % power reductions showing forced Xe oscillation.
#
# Physics lives in physics/transient.py (solve_poison_bateman / poison_equilibria).
# This module only renders results (Refinement Phase 4 — UI never owns ODEs).

from __future__ import annotations

import time as _time

import numpy as np
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from config import (
    K_SM,
    K_XE,
    ROD_WORTH_TOTAL_PCM,
)
from physics.transient import (
    POISON_SCENARIO_LOAD_FOLLOW,
    POISON_SCENARIO_POST,
    POISON_SCENARIO_STEADY,
    poison_equilibria_at_rated,
    solve_poison_bateman,
)
from ui.theme import COLORS, apply_plotly_theme, render_plotly_chart

# ─── Scenario labels (match physics.transient POISON_SCENARIO_* ) ─────────────

_SS = POISON_SCENARIO_STEADY
_POST = POISON_SCENARIO_POST
_LF = POISON_SCENARIO_LOAD_FOLLOW
_SCENARIOS = [_SS, _POST, _LF]

# ─── Animation ────────────────────────────────────────────────────────────────

_ANIM_FRAMES = 24          # frames to reveal Post-Shutdown curve
_ANIM_DELAY = 0.07         # seconds per frame  ≈ 1.7 s total


# ─── Thin wrappers for tests / chart helpers ──────────────────────────────────

def _eq_at_rated() -> dict[str, float]:
    """Equilibrium I/Xe/Pm/Sm at rated flux. Eqs I.2.2, I.2.3 — physics API."""
    return poison_equilibria_at_rated()


@st.cache_data(ttl=300, show_spinner=False)
def _solve_bateman(
    scenario: str,
    t_end_h: float,
    n_eval: int = 2400,
) -> dict[str, np.ndarray]:
    """
    Cached teaching-chart Bateman solve. Eqs I.1.5a-b, I.1.6a-b.

    Delegates to physics.transient.solve_poison_bateman (Radau).
    """
    return solve_poison_bateman(scenario, t_end_h, n_eval=n_eval)


# ─── Figure builder ───────────────────────────────────────────────────────────

def _build_dual_panel(
    data: dict[str, np.ndarray],
    scenario: str,
    t_end_h: float,
    available_rod_pcm: float,
    anim_pct: int,             # 0-100, Post-Shutdown only
) -> go.Figure:
    """
    Build dual-panel Plotly figure: concentrations (top) + reactivity (bottom).

    Clip arrays to the animation reveal fraction for Post-Shutdown.

    Args:
        data:               ODE result dict from _solve_bateman().
        scenario:           active scenario label.
        t_end_h:            x-axis right limit [h].
        available_rod_pcm:  rod worth threshold for precluded-restart band [pcm].
        anim_pct:           reveal percentage [0–100] for Post-Shutdown animation.

    Returns:
        Plotly Figure with dark theme applied.
    """
    eq = _eq_at_rated()

    # Animation clip (left-to-right reveal in linear-hour space)
    t_h = data["t_h"]
    if scenario == _POST and anim_pct < 100:
        clip = max(1, int(len(t_h) * anim_pct / 100))
        t_h_p = t_h[:clip]
        I_p = data["I"][:clip]
        Xe_p = data["Xe"][:clip]
        Pm_p = data["Pm"][:clip]
        Sm_p = data["Sm"][:clip]
    else:
        t_h_p, I_p, Xe_p, Pm_p, Sm_p = t_h, data["I"], data["Xe"], data["Pm"], data["Sm"]

    # Normalized concentrations
    I_norm = I_p / eq["I_eq"]
    Xe_norm = Xe_p / eq["Xe_eq"]
    Sm_norm = Sm_p / eq["Sm_eq"]

    # Reactivity worth [pcm] — always negative (poisons)
    rho_Xe = -K_XE * Xe_p * 1e5
    rho_Sm = -K_SM * Sm_p * 1e5

    fig = make_subplots(
        rows=2, cols=1,
        shared_xaxes=True,
        row_heights=[0.60, 0.40],
        vertical_spacing=0.06,
        subplot_titles=[
            "Isotope Concentrations (relative to full-power equilibrium)",
            "Reactivity Worth (pcm)",
        ],
    )

    # ── Panel 1: concentrations ───────────────────────────────────────────────
    fig.add_trace(go.Scatter(
        x=t_h_p, y=I_norm,
        name="I-135", mode="lines",
        line=dict(color="#3498db", width=2, dash="dash"),
        hovertemplate="I-135: %{y:.3f} × eq<extra></extra>",
    ), row=1, col=1)

    fig.add_trace(go.Scatter(
        x=t_h_p, y=Xe_norm,
        name="Xe-135", mode="lines",
        line=dict(color=COLORS["cyan"], width=2.5),
        hovertemplate="Xe-135: %{y:.3f} × eq<extra></extra>",
    ), row=1, col=1)

    fig.add_trace(go.Scatter(
        x=t_h_p, y=Sm_norm,
        name="Sm-149", mode="lines",
        line=dict(color=COLORS["orange"], width=2),
        hovertemplate="Sm-149: %{y:.3f} × eq<extra></extra>",
    ), row=1, col=1)

    # Equilibrium reference at 1.0
    fig.add_hline(
        y=1.0, row=1, col=1,
        line=dict(color="#ffffff", width=1, dash="dot"),
        annotation_text="Equilibrium",
        annotation_position="right",
        annotation_font=dict(color="#ffffff", size=9),
    )

    # ── Panel 2: reactivity worth ─────────────────────────────────────────────
    fig.add_trace(go.Scatter(
        x=t_h_p, y=rho_Xe,
        name="Xenon Reactivity (pcm)", mode="lines",
        line=dict(color="#e74c3c", width=2.5),
        hovertemplate="ρ_Xe = %{y:+.0f} pcm<extra></extra>",
    ), row=2, col=1)

    fig.add_trace(go.Scatter(
        x=t_h_p, y=rho_Sm,
        name="Samarium Reactivity (pcm)", mode="lines",
        line=dict(color=COLORS["orange"], width=2),
        hovertemplate="ρ_Sm = %{y:+.0f} pcm<extra></extra>",
    ), row=2, col=1)

    # Precluded-restart shaded band: |ρ_Xe| > available_rod_pcm
    if len(rho_Xe) > 1:
        precluded = (-rho_Xe) > available_rod_pcm
        # Find contiguous precluded intervals and shade them
        in_window = False
        t_start_window = 0.0
        for k in range(len(t_h_p)):
            if precluded[k] and not in_window:
                t_start_window = float(t_h_p[k])
                in_window = True
            elif not precluded[k] and in_window:
                fig.add_vrect(
                    x0=t_start_window, x1=float(t_h_p[k]),
                    row=2, col=1,
                    fillcolor="rgba(231,76,60,0.20)",
                    layer="below", line_width=0,
                )
                in_window = False
        if in_window:
            fig.add_vrect(
                x0=t_start_window, x1=float(t_h_p[-1]),
                row=2, col=1,
                fillcolor="rgba(231,76,60,0.20)",
                layer="below", line_width=0,
            )

    # Horizontal reference at -available_rod_pcm (the restart threshold)
    fig.add_hline(
        y=-available_rod_pcm, row=2, col=1,
        line=dict(color="#e74c3c", width=1, dash="dot"),
        annotation_text=f"Rod worth limit {available_rod_pcm:.0f} pcm",
        annotation_position="right",
        annotation_font=dict(color="#e74c3c", size=9),
    )

    # ── Scenario-specific annotations ────────────────────────────────────────
    if scenario == _POST and len(rho_Xe) > 2 and anim_pct >= 80:
        _add_post_shutdown_annotations(fig, t_h_p, Xe_norm, rho_Xe, available_rod_pcm)

    if scenario == _LF and len(rho_Xe) > 2 and anim_pct == 100:
        _add_load_follow_annotations(fig, t_h_p, Xe_norm, rho_Xe)

    # ── Layout ────────────────────────────────────────────────────────────────
    scenario_suffix = " — animating…" if (scenario == _POST and anim_pct < 100) else ""
    fig.update_layout(
        title=dict(
            text=(
                f"Xenon & Samarium Transient — Iodine Pit"
                f"  ·  {scenario}{scenario_suffix}"
            ),
            font=dict(color=COLORS["text"], size=11),
        ),
        xaxis2=dict(
            title="Time (hours)",
            range=[0.0, t_end_h],
        ),
        yaxis=dict(
            title="Concentration (× equilibrium)",
            range=[0.0, None],
        ),
        yaxis2=dict(
            title="Reactivity (pcm)",
        ),
        legend=dict(
            orientation="h",
            x=0.0, y=-0.12,
            font=dict(color=COLORS["muted"], size=10),
            bgcolor="rgba(0,0,0,0)",
        ),
        showlegend=True,
    )

    return apply_plotly_theme(fig, height=580)


def _add_post_shutdown_annotations(
    fig: go.Figure,
    t_h: np.ndarray,
    Xe_norm: np.ndarray,
    rho_Xe: np.ndarray,
    available_rod_pcm: float,
) -> None:
    """
    Add Xe-peak, iodine-pit, and restart-possible annotations for Post-Shutdown.

    Annotations are placed on the respective subplot rows using y-references.

    Args:
        fig:               Plotly Figure with two rows.
        t_h:               time array [h].
        Xe_norm:           Xe-135 concentration normalized to rated-power equilibrium.
        rho_Xe:            Xe-135 reactivity [pcm], negative values.
        available_rod_pcm: restart threshold [pcm].
    """
    # Xe peak: most negative rho_Xe (maximum Xe concentration)
    peak_idx = int(np.argmin(rho_Xe))
    t_peak = float(t_h[peak_idx])
    rho_peak = float(rho_Xe[peak_idx])

    # Vertical dashed line at Xe peak (both panels)
    for _row_ref in ["y", "y2"]:
        fig.add_vline(
            x=t_peak,
            line=dict(color="#e74c3c", width=1.5, dash="dash"),
        )

    # Annotation on reactivity panel: "Xe Peak"
    fig.add_annotation(
        x=t_peak,
        y=rho_peak * 1.08,
        xref="x2", yref="y2",
        text=f"Xe Peak<br>{rho_peak:+.0f} pcm<br>t = {t_peak:.1f} h",
        showarrow=True, arrowhead=2, arrowsize=0.8,
        arrowcolor="#e74c3c", ax=40, ay=-35,
        font=dict(color="#e74c3c", size=9),
        bgcolor="rgba(18,24,32,0.85)",
        bordercolor="#e74c3c", borderwidth=1, borderpad=4,
    )

    # "Iodine Pit" label on concentration panel: region from t=0 to Xe peak
    mid_pit = t_peak * 0.40
    fig.add_annotation(
        x=mid_pit, y=float(np.interp(mid_pit, t_h, Xe_norm)) + 0.10,
        xref="x", yref="y",
        text="Iodine Pit",
        showarrow=False,
        font=dict(color=COLORS["cyan"], size=10, family="monospace"),
        bgcolor="rgba(18,24,32,0.70)",
        bordercolor=COLORS["cyan"], borderwidth=1,
    )

    # Arrow spanning the pit in concentration panel
    fig.add_annotation(
        x=0.04, y=1.03, xref="paper", yref="paper",
        ax=t_peak / max(t_h[-1], 1.0), ay=1.03,
        axref="paper", ayref="paper",
        showarrow=True, arrowhead=2,
        arrowcolor=COLORS["muted"], arrowwidth=1,
        text="",
    )

    # "Restart possible" marker: first time after the peak where |ρ_Xe| < rod worth
    precluded = (-rho_Xe) > available_rod_pcm
    restart_idx = None
    past_peak = False
    for k in range(len(t_h)):
        if k == peak_idx:
            past_peak = True
        if past_peak and not precluded[k]:
            restart_idx = k
            break

    if restart_idx is not None:
        t_restart = float(t_h[restart_idx])
        fig.add_vline(
            x=t_restart,
            line=dict(color=COLORS["green"], width=1.5, dash="dash"),
        )
        fig.add_annotation(
            x=t_restart, y=0.15,
            xref="x2", yref="paper",
            text=f"Restart possible\n t = {t_restart:.1f} h",
            showarrow=False,
            font=dict(color=COLORS["green"], size=9),
            bgcolor="rgba(18,24,32,0.80)",
            bordercolor=COLORS["green"], borderwidth=1, borderpad=3,
        )
    else:
        # Still precluded at end of simulation
        fig.add_annotation(
            x=float(t_h[-1]) * 0.92, y=0.15,
            xref="x2", yref="paper",
            text="Cannot override Xe\n— restart precluded",
            showarrow=False,
            font=dict(color="#e74c3c", size=9),
            bgcolor="rgba(18,24,32,0.85)",
            bordercolor="#e74c3c", borderwidth=1, borderpad=3,
        )


def _add_load_follow_annotations(
    fig: go.Figure,
    t_h: np.ndarray,
    Xe_norm: np.ndarray,
    rho_Xe: np.ndarray,
) -> None:
    """
    Add power-change markers and Xe-peak annotation for the Load Follow scenario.

    Vertical lines at each power step show cause-and-effect timing.
    The peak Xe-135 reactivity (pcm) is annotated on the lower reactivity panel.

    Args:
        fig:    Plotly Figure with two rows.
        t_h:    time array [h].
        Xe_norm: normalized Xe-135 concentration (vs. rated-power equilibrium).
        rho_Xe: Xe-135 reactivity array [pcm], values ≤ 0.
    """
    _power_steps = [6.0, 18.0, 24.0, 36.0]
    _step_labels = ["50 % ↓", "100 % ↑", "50 % ↓", "100 % ↑"]

    for t_step, label in zip(_power_steps, _step_labels):
        if t_step > float(t_h[-1]):
            break
        fig.add_vline(
            x=t_step,
            line=dict(color=COLORS["orange"], width=1, dash="dot"),
        )
        fig.add_annotation(
            x=t_step, y=0.97, xref="x", yref="paper",
            text=label, showarrow=False,
            font=dict(color=COLORS["orange"], size=9),
            bgcolor="rgba(18,24,32,0.70)",
        )

    # Concentration panel: label Xe oscillation peak
    xe_max_idx = int(np.argmax(Xe_norm))
    t_xe_max = float(t_h[xe_max_idx])
    xe_max_val = float(Xe_norm[xe_max_idx])
    if xe_max_val > 1.02:
        fig.add_annotation(
            x=t_xe_max, y=xe_max_val + 0.06,
            xref="x", yref="y",
            text=f"Xe peak\n({xe_max_val:.2f} × eq)",
            showarrow=True, arrowhead=2, ax=30, ay=-20,
            arrowcolor=COLORS["cyan"],
            font=dict(color=COLORS["cyan"], size=9),
            bgcolor="rgba(18,24,32,0.80)",
        )

    # Reactivity panel: annotate the peak Xe reactivity in pcm.
    # Find the most-negative point (maximum Xe poison during the load-follow).
    peak_idx = int(np.argmin(rho_Xe))
    t_peak = float(t_h[peak_idx])
    rho_peak = float(rho_Xe[peak_idx])
    fig.add_annotation(
        x=t_peak,
        y=rho_peak * 1.08,
        xref="x2", yref="y2",
        text=f"Xe Peak<br>{rho_peak:+.0f} pcm<br>t = {t_peak:.1f} h",
        showarrow=True, arrowhead=2, arrowsize=0.8,
        arrowcolor="#e74c3c", ax=40, ay=-35,
        font=dict(color="#e74c3c", size=9),
        bgcolor="rgba(18,24,32,0.85)",
        bordercolor="#e74c3c", borderwidth=1, borderpad=4,
    )
    # Vertical dashed line at Xe peak (both panels)
    fig.add_vline(
        x=t_peak,
        line=dict(color="#e74c3c", width=1.5, dash="dash"),
    )


# ─── Public Streamlit component ───────────────────────────────────────────────

def render_xenon_transient_chart(
    power_frac: float = 1.0,
    *,
    key_prefix: str = "xe_trans",
) -> None:
    """
    Render the Xenon & Samarium transient dual-panel chart.

    Integrates the full I/Xe/Pm/Sm Bateman chain (Eqs I.1.5a-b, I.1.6a-b)
    via physics.transient.solve_poison_bateman and displays concentrations
    + reactivity worth. Three scenarios selectable via toggle buttons.
    Post-Shutdown scenario animates buildup left-to-right.

    Args:
        power_frac: current cycle power fraction [dimensionless]; used for
                    context caption.  Scenarios always start from 100 %
                    rated-power equilibrium for physical clarity.
        key_prefix: Streamlit widget key prefix.
    """
    from ui.info_blurbs import blurb

    st.markdown(
        '<div class="panel-card">'
        '<h4>Xenon &amp; Samarium Transient</h4>',
        unsafe_allow_html=True,
    )
    st.caption(blurb("xenon_chart"))

    # ── Session-state keys ─────────────────────────────────────────────────────
    _k_scenario = f"{key_prefix}_scenario"
    _k_anim = f"{key_prefix}_anim_pct"
    _k_prev = f"{key_prefix}_prev_scenario"

    current_scenario: str = st.session_state.get(_k_scenario, _SS)
    anim_pct: int = int(st.session_state.get(_k_anim, 100))
    prev_scenario: str = st.session_state.get(_k_prev, current_scenario)
    _ = prev_scenario  # retained for session continuity / future transitions

    # ── Scenario toggle buttons ────────────────────────────────────────────────
    cols = st.columns(len(_SCENARIOS))
    for col, sc in zip(cols, _SCENARIOS):
        with col:
            is_active = (sc == current_scenario)
            if st.button(
                sc,
                key=f"{key_prefix}_btn_{sc.replace(' ', '_')}",
                type="primary" if is_active else "secondary",
                use_container_width=True,
            ):
                if sc != current_scenario:
                    st.session_state[_k_scenario] = sc
                    st.session_state[_k_prev] = current_scenario
                    # Reset animation for Post-Shutdown; others start fully revealed
                    st.session_state[_k_anim] = 0 if sc == _POST else 100
                    st.rerun()
                current_scenario = sc

    # ── Controls row ──────────────────────────────────────────────────────────
    ctrl_col, time_col = st.columns([2, 1])

    with ctrl_col:
        available_rod_pcm = float(st.slider(
            "Available rod worth [pcm]",
            min_value=500,
            max_value=int(ROD_WORTH_TOTAL_PCM),
            value=4000,
            step=250,
            key=f"{key_prefix}_rod_worth",
            help=(
                "Positive reactivity available by fully withdrawing control rods.  "
                "When |ρ_Xe| exceeds this value the reactor cannot be restarted "
                "(red shaded zone in the lower panel)."
            ),
        ))

    with time_col:
        t_end_h = float(st.selectbox(
            "Time range",
            options=[72.0, 120.0, 240.0, 720.0],
            index=0,
            format_func=lambda v: f"{v:.0f} h ({v / 24:.1f} d)",
            key=f"{key_prefix}_t_end",
            help="X-axis range.  72 h shows the iodine pit; 720 h shows full cycle.",
        ))

    # ── Context caption ────────────────────────────────────────────────────────
    st.caption(
        f"Cycle power = **{power_frac * 100:.0f} %** rated  ·  "
        f"Scenarios always start at 100 % rated-power equilibrium  ·  "
        f"Eqs I.1.5a-c, I.1.6a-c"
    )

    # ── ODE solve (cached, physics layer) ──────────────────────────────────────
    try:
        data = _solve_bateman(current_scenario, t_end_h)
    except RuntimeError as exc:
        st.error(f"ODE integration failed: {exc}")
        st.markdown("</div>", unsafe_allow_html=True)
        return

    # ── Build and display figure ───────────────────────────────────────────────
    fig = _build_dual_panel(data, current_scenario, t_end_h, available_rod_pcm, anim_pct)
    render_plotly_chart(fig, use_container_width=True)

    # ── Animation advance (Post-Shutdown only) ────────────────────────────────
    if current_scenario == _POST and anim_pct < 100:
        _time.sleep(_ANIM_DELAY)
        st.session_state[_k_anim] = min(100, anim_pct + max(1, 100 // _ANIM_FRAMES))
        st.rerun()

    # ── Scenario-specific summary text ────────────────────────────────────────
    eq = _eq_at_rated()
    if current_scenario == _POST:
        xe_peak_norm = float(np.max(data["Xe"] / eq["Xe_eq"]))
        rho_xe_peak = float(np.min(-K_XE * data["Xe"] * 1e5))
        t_peak_h = float(data["t_h"][int(np.argmax(data["Xe"]))])
        st.caption(
            f"Xe peak: **{xe_peak_norm:.2f} × eq** at t = **{t_peak_h:.1f} h**  ·  "
            f"ρ_Xe_peak = **{rho_xe_peak:.0f} pcm**  ·  "
            f"Sm-149 monotonically builds (Sm is stable — no decay, CLAUDE.md §5.5)"
        )
    elif current_scenario == _LF:
        xe_max_norm = float(np.max(data["Xe"] / eq["Xe_eq"]))
        xe_min_norm = float(np.min(data["Xe"] / eq["Xe_eq"]))
        st.caption(
            f"Xe swings from **{xe_min_norm:.2f}×** to **{xe_max_norm:.2f}×** equilibrium  ·  "
            "Power changes force reactivity swings that operators must compensate with boron / rods"
        )
    elif current_scenario == _SS:
        rho_xe_eq = float(-K_XE * eq["Xe_eq"] * 1e5)
        rho_sm_eq = float(-K_SM * eq["Sm_eq"] * 1e5)
        st.caption(
            f"Steady state: ρ_Xe = **{rho_xe_eq:.0f} pcm**  ·  "
            f"ρ_Sm = **{rho_sm_eq:.0f} pcm**  ·  "
            "Sum ≈ −3100 pcm absorbed by inherent fuel excess (bias)"
        )

    st.markdown("</div>", unsafe_allow_html=True)
