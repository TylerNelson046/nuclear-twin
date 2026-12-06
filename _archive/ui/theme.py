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
.limit-value { color: #f3a033; font-weight: 600; float: right; }
.limit-label { color: #7a8fa6; font-size: 0.85rem; }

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
</style>
"""


def inject_dark_theme() -> None:
    """Inject global dashboard CSS once per run."""
    if st.session_state.get("_theme_injected"):
        return
    st.markdown(DASHBOARD_CSS, unsafe_allow_html=True)
    st.session_state["_theme_injected"] = True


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
