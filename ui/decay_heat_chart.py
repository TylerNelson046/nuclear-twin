# ui/decay_heat_chart.py — Post-SCRAM decay heat visualization for TRANSIENT mode.
#
# Log-log line chart conveying why "off ≠ safe": fission-product beta/gamma decay
# keeps a shut-down reactor generating megawatts of heat for days to weeks.
#
# Chart features:
#   - Log-log axes: X = 1 s → 10⁶ s (≈11.6 days);  Y = 0.01 % → 200 % of P_rated
#   - Three traces: ANS-5.1 nominal, ANS-5.1 +20 % conservative, live-position dot
#   - Four horizontal cooling-regime bands (colored reference zones)
#   - TMI-2 historical annotation at ≈ 90 min post-trip
#   - Absolute MWth callouts at 1 hr and 24 hr
#   - Time cursor linked to the waterfall-chart snapshot slider
#   - SCRAM button with left-to-right reveal animation (log-space, ≈ 2 s)
#   - Info expander explaining decay heat physics
#
# Physics source: ANS-5.1-2014 simplified 3-term power-law fit (APPROXIMATION,
# not in SPEC.md).  Valid for t > 10 s; extrapolated to 1 s for display continuity.
# Formula: P_decay/P0 = Σ_j A_j · t^(−α_j)
# Constants DECAY_HEAT_A, DECAY_HEAT_ALPHA, DECAY_HEAT_UNCERTAINTY_FACTOR from config.py.

from __future__ import annotations

import time as _time

import numpy as np
import plotly.graph_objects as go
import streamlit as st

from config import (
    DECAY_HEAT_A,
    DECAY_HEAT_ALPHA,
    DECAY_HEAT_UNCERTAINTY_FACTOR,
    P_RATED_TH,
)
from ui.theme import COLORS, apply_plotly_theme, render_plotly_chart

# ─── ANS-5.1 helpers ──────────────────────────────────────────────────────────

def _ans_decay_pct(t_s: float) -> float:
    """
    ANS-5.1-2014 3-term decay heat at time t_s post-trip, returned as % of P0.

    APPROXIMATION — not in SPEC.md.
    Validated range: t > 10 s.  Extrapolated to 1 s for chart display.

    Args:
        t_s: time post-trip [s]

    Returns:
        P_decay / P0 [%]
    """
    t = max(1.0, float(t_s))
    frac = sum(float(A) * t ** (-float(alpha))
               for A, alpha in zip(DECAY_HEAT_A, DECAY_HEAT_ALPHA))
    return frac * 100.0  # fraction → percent


def _ans_decay_pct_array(t_arr: np.ndarray) -> np.ndarray:
    """Vectorised ANS-5.1 decay heat [%] for an array of post-trip times."""
    t_clamp = np.maximum(t_arr, 1.0)
    frac = np.zeros_like(t_clamp)
    for A, alpha in zip(DECAY_HEAT_A, DECAY_HEAT_ALPHA):
        frac += float(A) * t_clamp ** (-float(alpha))
    return frac * 100.0


def _format_duration(t_s: float) -> str:
    """Human-readable duration from seconds. Used in chart annotations."""
    if t_s < 60.0:
        return f"{t_s:.0f} s"
    if t_s < 3600.0:
        return f"{t_s / 60:.1f} min"
    if t_s < 86400.0:
        return f"{t_s / 3600:.1f} hr"
    return f"{t_s / 86400:.1f} days"


# ─── Chart constants ──────────────────────────────────────────────────────────

_T_MIN_S = 1.0        # chart left edge [s]
_T_MAX_S = 1.0e6      # chart right edge [s] ≈ 11.6 days
_T_CURVE  = np.logspace(0.0, 6.0, 600)   # 1 s → 1 × 10⁶ s (log-spaced)

# Historical reference: TMI-2, 28 March 1979.  Operators isolated ECCS at
# ≈ 174 min post-trip; commonly cited in public literature as "90 min".
# We mark 90 min (5400 s) as the representative "critical decision point".
_T_TMI2_S = 5400.0    # 90 min post-trip [s]

# Custom tick marks for the X-axis (log scale)
_XTICK_VALS   = [1, 60, 3600, 28800, 86400, 604800]
_XTICK_LABELS = ["1 s", "1 min", "1 hr", "8 hr", "24 hr", "7 days"]

# Y-axis: 0.01 % to 200 % (log).  Includes rated power (100 %) in range.
_YTICK_VALS   = [0.01, 0.1, 1.0, 10.0, 100.0]
_YTICK_LABELS = ["0.01 %", "0.1 %", "1 %", "10 %", "100 %"]

# Animation: 20 frames, 0.08 s/frame ≈ 1.6 s total reveal time
_ANIM_FRAMES      = 20
_ANIM_FRAME_DELAY = 0.08  # seconds per frame


# ─── Figure builder ───────────────────────────────────────────────────────────

def _build_figure(
    *,
    scram_fired: bool,
    anim_pct: int,          # 0-100, animation progress (100 = complete)
    t_cursor_s: float,      # vertical cursor position [s post-trip]
    p_rated_th_W: float,
) -> go.Figure:
    """
    Build the full decay heat log-log Plotly figure.

    Args:
        scram_fired:   True once the SCRAM button has been pressed.
        anim_pct:      Reveal percentage [0–100] for the left-to-right animation.
        t_cursor_s:    Position of the time cursor [s post-trip].
        p_rated_th_W:  Rated thermal power [W] for absolute MWth callouts.

    Returns:
        Plotly Figure with dark theme applied.
    """
    fig = go.Figure()

    # ── Background cooling-regime bands (bottom → top) ────────────────────────
    # Values in % of P0; log-y axis accepts these directly.
    _bands = [
        (0.01,  0.10,  "rgba(46,204,113,0.13)",  "Natural convection adequate"),
        (0.10,  1.00,  "rgba(52,152,219,0.10)",  "Passive cooling sufficient"),
        (1.00,  3.00,  "rgba(230,126,34,0.13)",  "Forced cooling required"),
        (3.00,  200.0, "rgba(231,76,60,0.10)",   "Active cooling critical — ECCS required"),
    ]
    for y0, y1, color, label in _bands:
        fig.add_hrect(
            y0=y0, y1=y1,
            fillcolor=color,
            layer="below",
            line_width=0,
            annotation_text=label,
            annotation_position="right",
            annotation_font=dict(size=9, color="rgba(200,210,220,0.70)"),
        )

    # ── Pre-SCRAM flat line at rated power (100 %) ────────────────────────────
    if not scram_fired:
        fig.add_trace(go.Scatter(
            x=_T_CURVE,
            y=np.full_like(_T_CURVE, 100.0),
            mode="lines",
            name="Operating power (pre-SCRAM)",
            line=dict(color=COLORS["green"], width=3, dash="solid"),
            hovertemplate="Pre-SCRAM: 100 % rated power<extra></extra>",
        ))
        # Annotation explaining what will happen
        fig.add_annotation(
            text="← Press SCRAM to see decay heat",
            xref="paper", yref="paper",
            x=0.50, y=0.50,
            showarrow=False,
            font=dict(color=COLORS["muted"], size=12, family="monospace"),
        )

    # ── Post-SCRAM decay curves (revealed left-to-right during animation) ─────
    if scram_fired:
        # Determine how much of the curve to reveal (log-space animation)
        if anim_pct < 100:
            log_max_reveal = (anim_pct / 100.0) * 6.0   # 0 → log10(1e6) = 6
            t_max_reveal   = 10.0 ** log_max_reveal
            mask           = _T_CURVE <= max(t_max_reveal, 1.0)
            t_plot         = _T_CURVE[mask]
        else:
            t_plot = _T_CURVE

        if len(t_plot) > 0:
            frac_best = _ans_decay_pct_array(t_plot)
            frac_cons = frac_best * (1.0 + DECAY_HEAT_UNCERTAINTY_FACTOR)

            # 1. Nominal ANS-5.1 (solid cyan)
            fig.add_trace(go.Scatter(
                x=t_plot, y=frac_best,
                mode="lines",
                name="ANS-5.1 nominal",
                line=dict(color=COLORS["cyan"], width=2.5),
                hovertemplate=(
                    "<b>ANS-5.1 nominal</b><br>"
                    "t = %{x:.1f} s<br>"
                    "P_decay = %{y:.3f} % P₀"
                    "<extra></extra>"
                ),
            ))

            # 2. Conservative +20 % (dashed amber)
            fig.add_trace(go.Scatter(
                x=t_plot, y=frac_cons,
                mode="lines",
                name="ANS-5.1 +20 % (conservative)",
                line=dict(color=COLORS["orange"], width=1.5, dash="dash"),
                hovertemplate=(
                    "<b>ANS-5.1 +20 % bound</b><br>"
                    "t = %{x:.1f} s<br>"
                    "P_decay = %{y:.3f} % P₀"
                    "<extra></extra>"
                ),
            ))

        # ── 3. Live-position dot (bright white) ───────────────────────────────
        if anim_pct == 100:
            t_cur = max(_T_MIN_S, min(_T_MAX_S, t_cursor_s))
            pct_cur = _ans_decay_pct(t_cur)
            mwth_cur = pct_cur / 100.0 * p_rated_th_W / 1e6

            fig.add_trace(go.Scatter(
                x=[t_cur], y=[pct_cur],
                mode="markers",
                name="Current position",
                marker=dict(
                    symbol="circle",
                    size=14,
                    color="#ffffff",
                    line=dict(width=2.5, color=COLORS["cyan"]),
                ),
                hovertemplate=(
                    f"<b>t = {_format_duration(t_cur)}</b><br>"
                    f"P_decay = {pct_cur:.3f} % P₀<br>"
                    f"= {mwth_cur:.1f} MW_th"
                    "<extra></extra>"
                ),
            ))

        # ── TMI-2 historical marker ───────────────────────────────────────────
        if anim_pct == 100:
            pct_tmi = _ans_decay_pct(_T_TMI2_S)
            mwth_tmi = pct_tmi / 100.0 * p_rated_th_W / 1e6
            fig.add_trace(go.Scatter(
                x=[_T_TMI2_S], y=[pct_tmi],
                mode="markers+text",
                name="TMI-2 ≈ 90 min",
                marker=dict(symbol="x", size=12, color="#e74c3c", line=dict(width=2.5)),
                text=["TMI-2 ≈ 90 min"],
                textposition="top right",
                textfont=dict(color="#e74c3c", size=9),
                hovertemplate=(
                    f"<b>TMI-2 reference</b><br>"
                    f"t = {_format_duration(_T_TMI2_S)}<br>"
                    f"P_decay ≈ {pct_tmi:.2f} % P₀ = {mwth_tmi:.0f} MW_th<br>"
                    "Operators isolated ECCS ≈ 174 min post-trip"
                    "<extra></extra>"
                ),
                showlegend=True,
            ))

        # ── 1-hr and 24-hr absolute power annotations ─────────────────────────
        if anim_pct == 100:
            for t_mark_s, label_t in [(3600.0, "1 hr"), (86400.0, "24 hr")]:
                pct_m  = _ans_decay_pct(t_mark_s)
                mwth_m = pct_m / 100.0 * p_rated_th_W / 1e6
                fig.add_annotation(
                    x=np.log10(t_mark_s),
                    y=np.log10(pct_m),
                    xref="x", yref="y",
                    text=f"{label_t}<br>{pct_m:.2f}%<br>{mwth_m:.0f} MW_th",
                    showarrow=True,
                    arrowhead=2,
                    arrowsize=0.8,
                    arrowcolor=COLORS["muted"],
                    ax=35, ay=-35,
                    font=dict(color=COLORS["text"], size=9),
                    bgcolor="rgba(18,24,32,0.80)",
                    bordercolor=COLORS["border"],
                    borderwidth=1,
                    borderpad=4,
                )

        # ── Vertical time cursor ──────────────────────────────────────────────
        if anim_pct == 100:
            t_cur = max(_T_MIN_S, min(_T_MAX_S, t_cursor_s))
            pct_cur = _ans_decay_pct(t_cur)
            mwth_cur = pct_cur / 100.0 * p_rated_th_W / 1e6
            fig.add_vline(
                x=t_cur,
                line=dict(color="#ffffff", width=1.5, dash="dash"),
                annotation_text=(
                    f"{_format_duration(t_cur)}\n"
                    f"{pct_cur:.3f} % P₀\n"
                    f"{mwth_cur:.1f} MW_th"
                ),
                annotation_position="top left",
                annotation_font=dict(color="#ffffff", size=9),
                annotation_bgcolor="rgba(18,24,32,0.80)",
                annotation_bordercolor=COLORS["muted"],
                annotation_borderwidth=1,
            )

    # ── Note: valid range limit ───────────────────────────────────────────────
    if scram_fired and anim_pct == 100:
        fig.add_vrect(
            x0=1.0, x1=10.0,
            fillcolor="rgba(243,160,51,0.08)",
            layer="below", line_width=0,
            annotation_text="t<10 s: extrapolated",
            annotation_position="top left",
            annotation_font=dict(size=8, color=COLORS["muted"]),
        )

    # ── Layout ────────────────────────────────────────────────────────────────
    scram_label = "Post-SCRAM" if scram_fired else "Pre-SCRAM — rated power"
    fig.update_layout(
        title=dict(
            text=(
                "Decay Heat After Shutdown — ANS-5.1-2014  ·  "
                f"{scram_label}"
            ),
            font=dict(color=COLORS["text"], size=11),
        ),
        xaxis=dict(
            type="log",
            title="Time After Shutdown (seconds)",
            range=[0.0, 6.0],           # log10(1) = 0, log10(1e6) = 6
            tickvals=_XTICK_VALS,
            ticktext=_XTICK_LABELS,
            gridcolor=COLORS["border"],
        ),
        yaxis=dict(
            type="log",
            title="Decay Heat (% of Rated Power)",
            range=[-2.0, 2.35],         # log10(0.01) = -2, log10(220) ≈ 2.34
            tickvals=_YTICK_VALS,
            ticktext=_YTICK_LABELS,
            gridcolor=COLORS["border"],
        ),
        legend=dict(
            orientation="h",
            x=0.0, y=-0.18,
            font=dict(color=COLORS["muted"], size=10),
            bgcolor="rgba(0,0,0,0)",
        ),
        showlegend=True,
    )

    return apply_plotly_theme(fig, height=460)


# ─── Public Streamlit component ───────────────────────────────────────────────

def render_decay_heat_chart(
    sol=None,
    *,
    key_prefix: str = "dh",
) -> None:
    """
    Render the post-SCRAM decay heat chart with SCRAM button and time cursor.

    The time cursor is driven by the waterfall-chart snapshot time stored in
    st.session_state['pwr_transient_t_snap_s'].  Falls back to sol.t[-1] if
    the waterfall has not been interacted with.

    Args:
        sol:        OdeResult from run_pwr_short; used only for cursor default.
        key_prefix: Streamlit widget key prefix (prevents collisions).
    """
    from ui.info_blurbs import blurb

    st.markdown(
        '<div class="panel-card"><h4>Post-SCRAM Decay Heat</h4>',
        unsafe_allow_html=True,
    )
    st.caption(blurb("decay_heat_chart"))

    # ── Session-state keys ─────────────────────────────────────────────────────
    _k_fired  = f"{key_prefix}_scram_fired"
    _k_anim   = f"{key_prefix}_anim_pct"
    _k_t0     = f"{key_prefix}_scram_t0_s"

    scram_fired: bool = bool(st.session_state.get(_k_fired, False))
    anim_pct:    int  = int(st.session_state.get(_k_anim, 100 if scram_fired else 0))

    # ── SCRAM / Reset button row ───────────────────────────────────────────────
    btn_col, info_col = st.columns([5, 1])

    with btn_col:
        if not scram_fired:
            if st.button(
                "⚡ INITIATE SCRAM",
                type="primary",
                key=f"{key_prefix}_scram_btn",
                use_container_width=True,
                help="Simulates a reactor trip — shows post-shutdown decay heat curve.",
            ):
                st.session_state[_k_fired] = True
                st.session_state[_k_t0]    = float(sol.t[-1]) if sol is not None else 0.0
                st.session_state[_k_anim]  = 0
                st.rerun()
        else:
            col_rst, col_status = st.columns([1, 2])
            with col_rst:
                if st.button(
                    "↺ Reset",
                    key=f"{key_prefix}_reset_btn",
                    use_container_width=True,
                    help="Clear SCRAM state and return to rated-power display.",
                ):
                    st.session_state[_k_fired] = False
                    st.session_state[_k_anim]  = 0
                    st.rerun()
            with col_status:
                if anim_pct < 100:
                    st.caption(f"⚡ SCRAM — revealing curve… {anim_pct} %")
                else:
                    st.caption("✓ SCRAM complete — decay heat persists")

    with info_col:
        with st.popover("ℹ", help="Why does decay heat exist?"):
            st.markdown(
                "**Why does decay heat exist?**  \n"
                "Fission-product nuclei created during reactor operation are unstable "
                "and emit beta and gamma radiation as they decay toward stability — a "
                "process completely independent of fission itself.  \n"
                "Immediately after shutdown, this decay power exceeds **6 % of rated** "
                "thermal output and falls slowly (roughly as t⁻⁰·²), reaching ~1.2 % "
                "at one hour and ~0.4 % at 24 hours — still tens of megawatts for a "
                "large PWR.  \n"
                "Failure to maintain coolant flow in this regime — as demonstrated at "
                "**TMI-2 (1979)** and **Fukushima Daiichi (2011)** — leads to "
                "uncovery of the core and severe fuel damage even with the reactor "
                "fully shut down."
            )

    # ── Time cursor (read from cross-component session state) ─────────────────
    # Written by ui/reactivity_waterfall.py whenever the snapshot slider moves.
    default_t_s = float(sol.t[-1]) if sol is not None else 10.0
    t_cursor_s  = float(st.session_state.get("pwr_transient_t_snap_s", default_t_s))

    # Clamp to chart range and show summary caption when SCRAM is active
    if scram_fired and anim_pct == 100:
        t_cur_clamped = max(_T_MIN_S, min(_T_MAX_S, t_cursor_s))
        pct_cur  = _ans_decay_pct(t_cur_clamped)
        mwth_cur = pct_cur / 100.0 * P_RATED_TH / 1e6
        st.caption(
            f"Cursor: **{_format_duration(t_cur_clamped)}** post-trip  ·  "
            f"P_decay = **{pct_cur:.3f} %** P₀  ·  "
            f"**{mwth_cur:.1f} MW_th**  "
            "(drag waterfall slider to advance)"
        )

    # ── Build and display figure ───────────────────────────────────────────────
    fig = _build_figure(
        scram_fired=scram_fired,
        anim_pct=anim_pct,
        t_cursor_s=t_cursor_s,
        p_rated_th_W=P_RATED_TH,
    )
    render_plotly_chart(fig, use_container_width=True)

    # ── Animation advance (triggers rerun until anim_pct reaches 100) ─────────
    if scram_fired and anim_pct < 100:
        _time.sleep(_ANIM_FRAME_DELAY)
        st.session_state[_k_anim] = min(100, anim_pct + (100 // _ANIM_FRAMES))
        st.rerun()

    st.markdown("</div>", unsafe_allow_html=True)
