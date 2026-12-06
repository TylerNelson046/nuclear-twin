# ui/schematic_pwr.py — Synthetic PWR core heatmap and cross-section (A1 illustrative).

from __future__ import annotations

import numpy as np
import plotly.graph_objects as go

from config import B_BOC, DELTA_OX_LIMIT, H_PICKUP_LIMIT, MDOT_RATED, T_FUEL_REF
from models.pwr import materials as mat_model
from solvers.short_scale import build_steady_state
from ui.theme import apply_plotly_theme

# APPROXIMATION: azimuthal modulation for visualization only (Assumption A1).
_AZIMUTH_MOD = 0.05


def _temperatures_from_state(
    snapshot: dict[str, float],
    *,
    short_sol=None,
) -> tuple[float, float]:
    """Return (T_fuel, T_cool) in °C from short ODE or steady-state estimate."""
    if short_sol is not None:
        from config import IDX_TCOOL, IDX_TFUEL
        return float(short_sol.y[IDX_TFUEL, -1]), float(short_sol.y[IDX_TCOOL, -1])

    pf = max(snapshot.get("power_frac", 0.5), 0.01)
    y0, _ = build_steady_state(pf, B_ppm=snapshot.get("B", B_BOC), mdot_kg_s=MDOT_RATED)
    from config import IDX_TCOOL, IDX_TFUEL
    return float(y0[IDX_TFUEL]), float(y0[IDX_TCOOL])


def build_core_heatmap(
    T_fuel: float,
    T_cool: float,
    *,
    n_r: int = 24,
    n_theta: int = 24,
) -> go.Figure:
    """
    Radial–azimuthal heatmap: center = fuel T, edge = coolant T.

    APPROXIMATION: mild sin(theta) variation for display only.
    """
    r = np.linspace(0.0, 1.0, n_r)
    theta = np.linspace(0.0, 2 * np.pi, n_theta, endpoint=False)
    R, TH = np.meshgrid(r, theta)
    T_base = T_cool + (T_fuel - T_cool) * (1.0 - R)
    Z = T_base * (1.0 + _AZIMUTH_MOD * np.sin(3.0 * TH))

    fig = go.Figure(
        data=go.Heatmap(
            x=r,
            y=theta,
            z=Z,
            colorscale=[
                [0.0, "#1a3a5c"],
                [0.35, "#4fd1ed"],
                [0.65, "#f3d033"],
                [1.0, "#e74c3c"],
            ],
            colorbar=dict(title="°C", len=0.6),
        )
    )
    fig.update_layout(
        title="Core temperature (illustrative)",
        xaxis_title="Radius (normalized)",
        yaxis_title="Azimuth [rad]",
        height=320,
    )
    return apply_plotly_theme(fig, height=320)


def build_reactor_schematic(
    snapshot: dict[str, float],
    *,
    T_fuel: float,
    T_cool: float,
    rod_fraction_in: float | None = None,
) -> go.Figure:
    """
    Cross-section schematic: core, control rods, damage ring.

    rod_fraction_in: 0 = fully withdrawn, 1 = fully inserted.
    """
    if rod_fraction_in is None:
        rod_fraction_in = max(0.0, min(1.0, 1.0 - snapshot.get("power_frac", 1.0)))

    t_days = snapshot.get("t_days", 0.0)
    cycle_days = 540.0
    t_in_cycle = t_days % (cycle_days + 30.0)
    delta_ox = mat_model.cladding_oxidation(max(0.0, t_in_cycle))
    damage_frac = min(1.0, delta_ox / DELTA_OX_LIMIT)
    dbtt = snapshot.get("delta_DBTT", 0.0)
    rpv_frac = min(1.0, dbtt / 80.0)

    fig = go.Figure()
    theta = np.linspace(0, 2 * np.pi, 80)
    r_core = 0.35
    x_c = r_core * np.cos(theta)
    y_c = r_core * np.sin(theta)
    mean_t = 0.5 * (T_fuel + T_cool)
    fig.add_trace(
        go.Scatter(
            x=x_c, y=y_c, fill="toself", fillcolor=f"rgba(243,160,51,{0.4 + 0.3 * mean_t / T_FUEL_REF})",
            line=dict(color="#4fd1ed", width=2), name="Core", showlegend=False,
        )
    )

    # Damage annulus (cladding)
    r_dmg = 0.42
    fig.add_trace(
        go.Scatter(
            x=r_dmg * np.cos(theta), y=r_dmg * np.sin(theta),
            fill="toself", fillcolor=f"rgba(243,160,51,{0.15 + 0.5 * damage_frac})",
            line=dict(color="#f3a033", width=1, dash="dot"), name="Cladding damage",
        )
    )

    # RPV ring
    r_rpv = 0.48
    fig.add_trace(
        go.Scatter(
            x=r_rpv * np.cos(theta), y=r_rpv * np.sin(theta),
            mode="lines",
            line=dict(color=f"rgba(231,76,60,{0.3 + 0.5 * rpv_frac})", width=3),
            name="RPV embrittlement",
        )
    )

    # Control rods (4)
    for i, ang in enumerate([0, np.pi / 2, np.pi, 3 * np.pi / 2]):
        cx, cy = 0.55 * np.cos(ang), 0.55 * np.sin(ang)
        depth = 0.25 * rod_fraction_in
        fig.add_shape(
            type="rect",
            x0=cx - 0.04, x1=cx + 0.04,
            y0=cy, y1=cy + depth,
            line=dict(color="#7a8fa6", width=1),
            fillcolor="rgba(122,143,166,0.8)",
        )

    fig.update_layout(
        title="Reactor cross-section (illustrative)",
        xaxis=dict(scaleanchor="y", showgrid=False, zeroline=False, visible=False),
        yaxis=dict(showgrid=False, zeroline=False, visible=False),
        height=320,
        showlegend=True,
        legend=dict(orientation="h", y=-0.12),
    )
    fig.add_annotation(
        text="N", x=0, y=0.55, showarrow=False, font=dict(color="#7a8fa6", size=10)
    )
    fig.add_annotation(
        text="S", x=0, y=-0.55, showarrow=False, font=dict(color="#7a8fa6", size=10)
    )
    return apply_plotly_theme(fig, height=320)


def render_pwr_schematics(
    snapshot: dict[str, float],
    *,
    short_sol=None,
    rod_fraction_in: float | None = None,
) -> None:
    """Render heatmap + schematic in two columns with A1 disclaimer."""
    import streamlit as st

    T_fuel, T_cool = _temperatures_from_state(snapshot, short_sol=short_sol)
    col_h, col_s = st.columns(2)
    with col_h:
        st.plotly_chart(build_core_heatmap(T_fuel, T_cool), width="stretch")
    with col_s:
        st.plotly_chart(
            build_reactor_schematic(snapshot, T_fuel=T_fuel, T_cool=T_cool, rod_fraction_in=rod_fraction_in),
            width="stretch",
        )
    st.markdown(
        '<p class="disclaimer-a1">Illustrative spatial view only — 0D point model (Assumption A1). '
        "Not a neutronics or CFD calculation.</p>",
        unsafe_allow_html=True,
    )
