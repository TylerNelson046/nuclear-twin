# ui/theme.py — Dark control-room styling and Plotly layout helpers.

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

COLORS = {
    "bg": "#0a0e14",
    "panel": "#121820",
    "border": "#1e2a38",
    "cyan": "#4fd1ed",
    "orange": "#f3a033",
    "green": "#3dd68c",
    "text": "#e8eef4",
    "muted": "#7a8fa6",
}

DASHBOARD_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&family=Rajdhani:wght@500;700&display=swap');

html, body, [data-testid="stAppViewContainer"] {
    background-color: #0a0e14;
    color: #e8eef4;
    font-family: 'Inter', sans-serif;
}

[data-testid="stHeader"] { background: transparent; }

.dashboard-header h1 {
    font-family: 'Rajdhani', sans-serif;
    font-size: 1.75rem;
    font-weight: 700;
    letter-spacing: 0.08em;
    color: #e8eef4;
    margin: 0;
}
.dashboard-header .subtitle {
    color: #4fd1ed;
    font-size: 0.85rem;
    margin-top: 0.15rem;
}
.status-online {
    color: #3dd68c;
    font-size: 0.9rem;
}
.status-sim {
    color: #7a8fa6;
    font-size: 0.8rem;
    font-family: monospace;
}

.panel-card {
    background: rgba(18, 24, 32, 0.85);
    border: 1px solid #1e2a38;
    border-radius: 8px;
    padding: 0.75rem 1rem;
    margin-bottom: 0.75rem;
    box-shadow: 0 0 12px rgba(79, 209, 237, 0.08);
}
.panel-card h3, .panel-card h4 {
    font-family: 'Rajdhani', sans-serif;
    font-size: 0.75rem;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: #7a8fa6;
    margin: 0 0 0.5rem 0;
}

/* Sidebar section labels (PWR / MSR — no panel-card wrapper) */
.sidebar-section-label {
    font-weight: 700;
    font-size: 0.95rem;
    color: #c5d4e3;
    margin: 0.75rem 0 0.35rem 0;
}
.limit-value { color: #f3a033; font-weight: 600; }
.limit-label { color: #c5d4e3; font-size: 0.82rem; }

/* Grouped theoretical limits (sidebar / left column) */
.limit-group { margin-bottom: 1.25rem; }
.limit-group:last-child { margin-bottom: 0; }
.limit-group + .limit-group { margin-top: 0.75rem; }
.limit-group-title {
    font-size: 0.82rem;
    font-weight: 700;
    letter-spacing: 0.02em;
    color: #4fd1ed;
    margin: 0 0 0.45rem;
    padding-bottom: 0.25rem;
    border-bottom: 1px solid rgba(30, 42, 56, 0.6);
}
.limit-group-title:first-child { margin-top: 0; }
.limit-line {
    padding: 0.15rem 0;
    font-size: 0.8rem;
    line-height: 1.45;
}
.limit-line .limit-label { float: none; }
.limit-line .limit-value { float: none; }

.assump-item {
    display: flex;
    gap: 0.45rem;
    align-items: flex-start;
    padding: 0.3rem 0;
    border-bottom: 1px solid rgba(30, 42, 56, 0.45);
    font-size: 0.76rem;
    line-height: 1.4;
    color: #c8d8e8;
}
.assump-item:last-child { border-bottom: none; }
.assump-num {
    color: #4fd1ed;
    font-weight: 700;
    min-width: 1.25rem;
    flex-shrink: 0;
}
.assump-text { flex: 1; }
.assump-ref {
    display: block;
    font-size: 0.65rem;
    color: #5a6f82;
    margin-top: 0.1rem;
}

.kpi-card {
    background: rgba(18, 24, 32, 0.9);
    border: 1px solid #1e2a38;
    border-radius: 6px;
    padding: 0.6rem 0.75rem;
    min-height: 5rem;
}
.kpi-title {
    font-size: 0.7rem;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: #7a8fa6;
}
.kpi-value {
    font-size: 1.35rem;
    font-weight: 700;
    color: #4fd1ed;
    margin: 0.25rem 0;
}
.kpi-bar {
    height: 3px;
    background: #1e2a38;
    border-radius: 2px;
    margin-top: 0.35rem;
    overflow: hidden;
}
.kpi-bar-fill {
    height: 100%;
    background: linear-gradient(90deg, #4fd1ed, #3dd68c);
    border-radius: 2px;
}

.helion-headline-kpi {
    background: rgba(18, 24, 32, 0.95);
    border: 1px solid rgba(79, 209, 237, 0.28);
    border-radius: 10px;
    padding: 0.85rem 1rem 0.65rem;
    margin-bottom: 0.35rem;
    box-shadow: 0 0 22px rgba(79, 209, 237, 0.1);
}
.helion-headline-kpi [data-testid="stMetricLabel"] {
    font-size: 0.72rem !important;
    letter-spacing: 0.06em;
    text-transform: uppercase;
}
.helion-headline-kpi [data-testid="stMetricValue"] {
    font-size: 2rem !important;
    color: #4fd1ed !important;
}

/* Model Boundary — a prominent framed result box, NOT a buried tooltip. */
.helion-boundary {
    background: rgba(22, 30, 40, 0.92);
    border: 1px solid rgba(243, 160, 51, 0.45);
    border-left: 4px solid #f3a033;
    border-radius: 8px;
    padding: 0.9rem 1.1rem;
    margin: 0.75rem 0;
    box-shadow: 0 0 18px rgba(243, 160, 51, 0.08);
}
.helion-boundary h4 {
    font-family: 'Rajdhani', sans-serif;
    font-size: 0.82rem;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: #f3a033;
    margin: 0 0 0.45rem 0;
}
.helion-boundary p { color: #c5d4e3; font-size: 0.85rem; margin: 0 0 0.4rem 0; }
.helion-boundary .cite { color: #7a8fa6; font-size: 0.76rem; }
.helion-boundary .secondary {
    margin-top: 0.55rem; padding-top: 0.5rem;
    border-top: 1px solid rgba(122, 143, 166, 0.25);
}

.reactor-card-active {
    border: 2px solid #4fd1ed !important;
    box-shadow: 0 0 16px rgba(79, 209, 237, 0.35);
}
.reactor-card {
    background: rgba(18, 24, 32, 0.9);
    border: 1px solid #1e2a38;
    border-radius: 8px;
    padding: 0.75rem;
    margin-bottom: 0.5rem;
}
.reactor-card .name { color: #4fd1ed; font-weight: 700; }
.reactor-card .meta { color: #7a8fa6; font-size: 0.8rem; }

.timeline-ticks {
    display: flex;
    justify-content: space-between;
    font-size: 0.7rem;
    color: #7a8fa6;
    margin-top: -0.5rem;
    padding: 0 0.25rem;
}

.disclaimer-a1 {
    color: #7a8fa6;
    font-size: 0.75rem;
    font-style: italic;
    margin-top: 0.25rem;
}

div[data-testid="stTabs"] button {
    font-family: 'Rajdhani', sans-serif;
    letter-spacing: 0.06em;
}

/* ── Timescale mode buttons ─────────────────────────────────────────── */
/* Primary (active mode) button — cyan glow */
button[kind="primary"] {
    border: 1px solid #4fd1ed !important;
    box-shadow: 0 0 10px rgba(79, 209, 237, 0.25) !important;
    font-family: 'Rajdhani', sans-serif !important;
    font-weight: 600 !important;
    letter-spacing: 0.06em !important;
    white-space: pre-line !important;
    line-height: 1.35 !important;
}
/* Secondary (inactive) mode buttons */
button[kind="secondary"] {
    font-family: 'Rajdhani', sans-serif !important;
    letter-spacing: 0.06em !important;
    white-space: pre-line !important;
    line-height: 1.35 !important;
    opacity: 0.75;
}
button[kind="secondary"]:hover {
    opacity: 1.0;
    border-color: #4fd1ed !important;
}

/* Let hover info blurbs escape Streamlit column / block clip regions.
   Do NOT set overflow:visible on [data-testid="stMain"] / stAppViewContainer —
   those are Streamlit's scroll roots; forcing visible disables page scrolling. */
div[data-testid="stVerticalBlock"],
div[data-testid="stHorizontalBlock"],
div[data-testid="column"],
div[data-testid="stMarkdownContainer"],
div[data-testid="stElementContainer"],
.element-container {
    overflow: visible !important;
}

/* Keep the main pane and sidebar scrollable. */
[data-testid="stMain"],
section.main,
[data-testid="stSidebarContent"] {
    overflow-x: hidden !important;
    overflow-y: auto !important;
}

.kl-hover-tip,
.nt-hover-tip {
    z-index: 10050 !important;
}
</style>
"""


def inject_dark_theme() -> None:
    """Inject global dashboard CSS on every rerun (Streamlit does not persist prior injections)."""
    st.markdown(DASHBOARD_CSS, unsafe_allow_html=True)


def apply_plotly_theme(fig: go.Figure, *, height: int | None = None) -> go.Figure:
    """Apply dark control-room layout to a Plotly figure."""
    layout = dict(
        template="plotly_dark",
        paper_bgcolor=COLORS["bg"],
        plot_bgcolor=COLORS["panel"],
        font=dict(color=COLORS["text"], size=11),
        margin=dict(t=44, b=40, l=48, r=24),
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=COLORS["muted"])),
    )
    if height is not None:
        layout["height"] = height
    fig.update_layout(**layout)
    fig.update_xaxes(gridcolor=COLORS["border"], zerolinecolor=COLORS["border"])
    fig.update_yaxes(gridcolor=COLORS["border"], zerolinecolor=COLORS["border"])
    return fig


# Refinement Phase 5.4 — modebar off on every chart; single render entry point.
PLOTLY_DISPLAY_CONFIG: dict[str, object] = {"displayModeBar": False}


def render_plotly_chart(fig: go.Figure, **kwargs) -> None:
    """
    Streamlit Plotly render with Phase-5 chart rules.

    Always sets displayModeBar=False. Maps legacy use_container_width to width=.
    """
    config = dict(kwargs.pop("config", {}) or {})
    merged = {**PLOTLY_DISPLAY_CONFIG, **config}
    if "width" not in kwargs and "use_container_width" in kwargs:
        stretch = bool(kwargs.pop("use_container_width"))
        kwargs["width"] = "stretch" if stretch else "content"
    elif "use_container_width" in kwargs:
        kwargs.pop("use_container_width")
    st.plotly_chart(fig, config=merged, **kwargs)


def add_event_marker(
    fig: go.Figure,
    t_event_s: float,
    label: str,
    *,
    color: str | None = None,
) -> None:
    """
    Vertical event marker + label at a scenario/step instant (Phase 5.4).

    Args:
        fig: Plotly figure
        t_event_s: event time [s]
        label: short annotation text
        color: line/annotation color; defaults to theme orange
    """
    col = color or COLORS["orange"]
    fig.add_vline(
        x=float(t_event_s),
        line=dict(color=col, width=1.5, dash="dash"),
    )
    fig.add_annotation(
        x=float(t_event_s),
        y=1.02,
        yref="paper",
        text=label,
        showarrow=False,
        font=dict(color=col, size=10),
        bgcolor="rgba(18,24,32,0.75)",
        xanchor="left",
    )
