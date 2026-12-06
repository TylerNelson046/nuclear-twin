# ui/reactivity_waterfall.py — Reactivity waterfall chart for TRANSIENT mode.
#
# Renders a horizontal bar chart (one bar per reactivity component) driven by
# an interactive time slider that selects any moment in the solved transient.
#
# Data source: comps dict from solvers/short_scale.reactivity_components() [dk/k].
# Physics:     physics/reactivity.py, Eq I.1.1c (extended with rod S-curve + burnup).
#
# Sign convention (positive = more reactive, per CLAUDE.md §7):
#   Doppler, moderator, void — negative at operating power (self-stabilising)
#   Boron                   — negative (neutron poison; relative to B_BOC reference)
#   Control rods            — 0 when withdrawn; negative when inserted (absorber)
#   Xenon-135, Samarium-149 — negative (fission-product poisons)
#   Burnup                  — 0 (frozen at MICRO/MESO timescale per CLAUDE.md §5.2)
#   Excess / Bias           — positive (criticality trim from build_steady_state)
#   TOTAL                   — ≈ 0 at steady state; nonzero amplitude during transient
#
# TOTAL deviation > 50 pcm triggers an amber alert annotation.

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from ui.theme import COLORS, apply_plotly_theme

# ─── Component display order — top to bottom per prompt specification ─────────
# (display_label, comps_key, color_when_negative)
# comps_key=None → value hardcoded to 0.0 (void, burnup frozen at TRANSIENT)
_COMPONENT_DEFS: tuple[tuple[str, str | None, str], ...] = (
    ("Fuel Temp (Doppler)",  "doppler",   "#e74c3c"),
    ("Moderator Temp",       "moderator", COLORS["green"]),
    ("Void Fraction",        None,        COLORS["muted"]),   # always 0, single-phase PWR
    ("Boron Worth",          "boron",     "#f1c40f"),
    ("Control Rods",         "external",  COLORS["cyan"]),
    ("Xenon-135",            "xenon",     "#9b59b6"),
    ("Samarium-149",         "samarium",  "#e67e22"),
    ("Burnup",               None,        "#7f8c8d"),          # frozen at MICRO/MESO scale
    ("Excess / Bias",        "bias",      "#2ecc71"),
)

_TOTAL_LABEL = "TOTAL ρ"
_ALERT_THRESHOLD_PCM = 50.0   # |ρ_total| above this → amber alert


# ─── Data extraction ──────────────────────────────────────────────────────────

def _snapshot_pcm(
    comps: dict,
    t_idx: int,
) -> tuple[list[str], list[float], float]:
    """
    Extract per-component reactivity [pcm] at time index t_idx.

    Void (single-phase PWR) and Burnup (frozen at MICRO/MESO per CLAUDE.md §5.2)
    are always 0. All comps arrays are in dk/k; multiply by 1e5 for pcm.

    Args:
        comps:  dict from solvers/short_scale.reactivity_components() [dk/k]
        t_idx:  index into sol.t

    Returns:
        (labels, vals_pcm, total_pcm) where labels and vals_pcm are parallel lists.
    """
    def _get(key: str | None) -> float:
        if key is None:
            return 0.0
        arr = comps.get(key)
        if arr is None:
            return 0.0
        raw = float(arr[t_idx]) if hasattr(arr, "__len__") else float(arr)
        return raw * 1e5  # dk/k → pcm

    labels = [label for label, _, _ in _COMPONENT_DEFS]
    vals   = [_get(key) for _, key, _ in _COMPONENT_DEFS]
    total  = _get("total")
    return labels, vals, total


# ─── Figure builder ───────────────────────────────────────────────────────────

def _build_figure(
    labels: list[str],
    vals_pcm: list[float],
    total_pcm: float,
    t_s: float,
) -> go.Figure:
    """
    Build horizontal waterfall Plotly figure. Eq I.1.1c.

    Y-axis (top → bottom): Doppler ... Bias | TOTAL ρ.
    Each bar extends from x = 0 to its signed pcm value.
    Running cumulative sum shown as a dotted cyan step-line.
    Background zones: red (CRITICAL, ρ > 0) and blue (SHUTDOWN, ρ < −1000 pcm).

    Args:
        labels:    component label strings, Doppler first (display top-to-bottom order)
        vals_pcm:  per-component reactivity [pcm], same order as labels
        total_pcm: total core reactivity [pcm]
        t_s:       snapshot time [s], used only in chart title

    Returns:
        Plotly Figure with dark theme applied.
    """
    total_alert = abs(total_pcm) > _ALERT_THRESHOLD_PCM
    neg_colors = [color for _, _, color in _COMPONENT_DEFS]

    # Component bar colors: green when positive (transient excursion), else signature
    bar_colors = [
        COLORS["green"] if v >= 0 else neg_colors[i]
        for i, v in enumerate(vals_pcm)
    ]
    total_color = COLORS["orange"] if total_alert else "#ffffff"

    # Hover: % of |total| budget for each bar
    budget = max(abs(total_pcm), 1.0)
    pct    = [abs(v) / budget * 100.0 for v in vals_pcm] + [100.0]

    # Running cumulative total (components only, stops before TOTAL row)
    cumulative: list[float] = []
    running = 0.0
    for v in vals_pcm:
        running += v
        cumulative.append(running)

    # Combined row lists (components + TOTAL in one Bar trace)
    all_labels = labels + [_TOTAL_LABEL]
    all_vals   = vals_pcm + [total_pcm]
    all_colors = bar_colors + [total_color]

    fig = go.Figure()

    # ── 1. Component + TOTAL bars ─────────────────────────────────────────────
    fig.add_trace(go.Bar(
        y=all_labels,
        x=all_vals,
        orientation="h",
        marker=dict(
            color=all_colors,
            line=dict(width=0),
            opacity=0.88,
        ),
        width=0.60,
        customdata=list(zip(all_vals, pct)),
        hovertemplate=(
            "<b>%{y}</b><br>"
            "ρ = %{customdata[0]:+.1f} pcm<br>"
            "%{customdata[1]:.1f}% of budget"
            "<extra></extra>"
        ),
        showlegend=False,
        name="Components",
    ))

    # ── 2. Running-total dotted line (component rows only) ────────────────────
    fig.add_trace(go.Scatter(
        y=labels,
        x=cumulative,
        mode="markers+lines",
        marker=dict(
            symbol="circle-open",
            size=9,
            color=COLORS["cyan"],
            line=dict(width=2, color=COLORS["cyan"]),
        ),
        line=dict(
            color=COLORS["cyan"],
            dash="dot",
            width=1.5,
        ),
        name="Running Σ",
        hovertemplate="Running Σ = %{x:+.1f} pcm<extra></extra>",
    ))

    # ── Background zones ──────────────────────────────────────────────────────
    # CRITICAL zone: ρ > 0 → subtle red tint on right side
    fig.add_vrect(
        x0=0, x1=2000,
        fillcolor="rgba(231, 76, 60, 0.07)",
        layer="below", line_width=0,
    )
    # SHUTDOWN zone: ρ < −1000 pcm → subtle blue tint
    fig.add_vrect(
        x0=-5000, x1=-1000,
        fillcolor="rgba(52, 152, 219, 0.07)",
        layer="below", line_width=0,
    )

    # ── Reference lines ───────────────────────────────────────────────────────
    # Zero-reactivity line = k=1.000 critical state (bright cyan, always visible)
    fig.add_vline(
        x=0,
        line=dict(color=COLORS["cyan"], width=2, dash="solid"),
        annotation_text="k = 1.000",
        annotation_position="top right",
        annotation_font=dict(color=COLORS["cyan"], size=10),
    )
    # −1000 pcm boundary (shutdown zone edge)
    fig.add_vline(
        x=-1000,
        line=dict(color="#3498db", width=1, dash="dot"),
        annotation_text="−1000 pcm",
        annotation_position="bottom right",
        annotation_font=dict(color="#3498db", size=9),
    )

    # ── Zone labels ───────────────────────────────────────────────────────────
    fig.add_annotation(
        text="CRITICAL", xref="x", yref="paper",
        x=1000, y=1.05, showarrow=False,
        font=dict(color="rgba(231,76,60,0.55)", size=9, family="monospace"),
    )
    fig.add_annotation(
        text="SHUTDOWN", xref="x", yref="paper",
        x=-3000, y=1.05, showarrow=False,
        font=dict(color="rgba(52,152,219,0.55)", size=9, family="monospace"),
    )

    # ── TOTAL alert annotation ────────────────────────────────────────────────
    if total_alert:
        fig.add_annotation(
            text=f"⚠  |ρ_total| = {abs(total_pcm):.1f} pcm  >  {_ALERT_THRESHOLD_PCM:.0f} pcm",
            xref="paper", yref="paper",
            x=0.02, y=0.02, showarrow=False,
            font=dict(color=COLORS["orange"], size=11),
            bgcolor="rgba(243,160,51,0.10)",
            bordercolor=COLORS["orange"],
            borderwidth=1, borderpad=5,
        )

    # ── Layout ────────────────────────────────────────────────────────────────
    rho_str    = f"{total_pcm:+.1f}"
    status_str = "⚠ TRANSIENT" if total_alert else "✓ NEAR-CRITICAL"
    title_col  = COLORS["orange"] if total_alert else COLORS["text"]

    fig.update_layout(
        title=dict(
            text=(
                f"Reactivity Budget  ·  Eq I.1.1c  ·  "
                f"t = {t_s:.2f} s  ·  "
                f"ρ_total = {rho_str} pcm  ·  {status_str}"
            ),
            font=dict(color=title_col, size=11),
        ),
        xaxis=dict(
            title="Reactivity ρ [pcm]",
            range=[-5000, 2000],
            tickformat="+d",
            zeroline=False,
            gridcolor=COLORS["border"],
        ),
        yaxis=dict(
            # autorange='reversed' → first element (Doppler) at top, TOTAL at bottom
            autorange="reversed",
            title="",
            gridcolor="rgba(0,0,0,0)",
        ),
        barmode="overlay",
        bargap=0.30,
        legend=dict(
            orientation="h",
            x=1.0, y=1.08, xanchor="right",
            font=dict(color=COLORS["muted"], size=10),
            bgcolor="rgba(0,0,0,0)",
        ),
        showlegend=True,
    )

    return apply_plotly_theme(fig, height=420)


# ─── Public Streamlit component ───────────────────────────────────────────────

def render_reactivity_waterfall_chart(
    sol,
    comps: dict | None,
    *,
    key_prefix: str = "rwf",
) -> None:
    """
    Render reactivity waterfall chart with interactive time slider.

    The slider selects a snapshot time within the solved transient.
    Bars update instantly from pre-computed comps arrays — no solver re-run.

    Args:
        sol:        OdeResult from solvers/short_scale.run_pwr_short; None → placeholder.
        comps:      dict from reactivity_components() [dk/k]; None → placeholder.
        key_prefix: Streamlit widget key prefix (avoids key collisions if called twice).
    """
    st.markdown(
        '<div class="panel-card"><h4>Reactivity Waterfall — Eq I.1.1c</h4>',
        unsafe_allow_html=True,
    )

    if sol is None or comps is None:
        st.info(
            "Run a **Transient (short-scale)** simulation to populate the reactivity "
            "waterfall.  Use **Control Center → RUN SIMULATION** with mode set to "
            "*Transient (short-scale)*."
        )
        st.markdown("</div>", unsafe_allow_html=True)
        return

    t    = sol.t
    n_pts = len(t)

    # ── Time slider ────────────────────────────────────────────────────────────
    t_idx = st.slider(
        "Snapshot time",
        min_value=0,
        max_value=n_pts - 1,
        value=n_pts - 1,       # default: end of transient (most interesting state)
        step=1,
        key=f"{key_prefix}_t_slider",
        help=(
            "Drag to inspect the reactivity budget at any moment in the transient.  "
            "Bars update immediately — no solver re-run required."
        ),
    )
    t_sel  = float(t[t_idx])
    n_frac = float(sol.y[0, t_idx])    # power fraction (IDX_N = 0 per config.py)

    st.caption(
        f"t = **{t_sel:.2f} s**  ({t_sel / 60:.2f} min)  ·  "
        f"Power = **{n_frac * 100:.1f} %** rated  ·  "
        f"Slide to inspect any transient moment"
    )

    # Publish snapshot time so the decay heat cursor can track it cross-component.
    st.session_state["pwr_transient_t_snap_s"] = t_sel

    # ── Build and display figure ───────────────────────────────────────────────
    labels, vals_pcm, total_pcm = _snapshot_pcm(comps, t_idx)
    fig = _build_figure(labels, vals_pcm, total_pcm, t_sel)
    st.plotly_chart(fig, use_container_width=True)

    st.markdown("</div>", unsafe_allow_html=True)
