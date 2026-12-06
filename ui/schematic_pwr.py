# ui/schematic_pwr.py — Synthetic PWR core heatmap and cross-section (A1 illustrative).

from __future__ import annotations

import numpy as np
import plotly.graph_objects as go

from config import (
    ACTIVE_FUEL_HEIGHT_M,
    B_BOC,
    DELTA_OX_LIMIT,
    H_PICKUP_LIMIT,
    IDX_N,
    MDOT_RATED,
    ROD_WORTH_TOTAL_PCM,
    T_FUEL_REF,
)
from models.pwr import materials as mat_model
from solvers.short_scale import build_steady_state
from ui.theme import COLORS, apply_plotly_theme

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
        title="Core Temperature (illustrative)",
        xaxis_title="Radius (normalized)",
        yaxis_title="Angle (radians)",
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
        title="Reactor Cross-Section (illustrative)",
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
        '<p class="disclaimer-a1">Illustrative core view from the simple 0D model — '
        "not a detailed engineering drawing.</p>",
        unsafe_allow_html=True,
    )


# ─────────────────────────────────────────────────────────────────────────────
# 1D axial flux profile (A1 spatial proxy)
# ─────────────────────────────────────────────────────────────────────────────

# APPROXIMATION: fast-group relaxation length in the rodded zone.
# Fast-neutron migration into a strongly absorbing rod region decays exponentially
# with a characteristic length ~0.1-0.3 m (diffusion-theory estimate).
# Value NOT in SPEC.md — illustrative constant for the A1 visualization layer only.
_LAMBDA_ROD_M: float = 0.15   # exponential decay length under the rods [m]


def build_axial_flux_profile(
    n_normalized: float,
    rod_fraction_in: float,
    *,
    n_z: int = 100,
) -> go.Figure:
    """
    1D axial neutron flux profile for visualization.

    APPROXIMATION (Assumption A1 of SPEC.md — 0D spatial proxy only):
    This is a purely illustrative chart.  The simulation is zero-dimensional;
    no spatial neutron transport is solved.  Spatial shape is inferred from
    standard reactor-physics conventions.

    Two-region model anchored at the rod tip (z = 0 at midplane, z_tip = H/2 − f·H):

        Unrodded (−H/2 ≤ z ≤ z_tip):   φ(z) = cos(π·z / H)
            → zero at both extrapolated boundaries (±H/2), peak at z = 0

        Rodded (z_tip < z ≤ +H/2):     φ(z) = cos(π·z_tip/H) · exp(−(z − z_tip) / λ)
            → matched at rod tip; decays with relaxation length λ = 0.15 m

        φ(z) ≥ 0 by construction everywhere.

    AO is derived from the resulting shape:
        AO = (P_top − P_bot) / (P_top + P_bot)
        where P_top = ∑φ(z > 0), P_bot = ∑φ(z ≤ 0)

    Normalization: peak(φ) set to n_normalized  (IDX_N from the solver state vector,
    i.e., the current neutron power fraction from the running ODE).

    Units: x-axis is dimensionless (normalized flux); y-axis is axial position [m].

    NOTE: AO = +0.000 in rod-ejection (and all un-rodded) scenarios because the
    shape is a fixed cosine scaled by the scalar n(t) from the point-kinetics ODE —
    no spatial modes are tracked.  Real rod ejection drives local axial and
    radial/azimuthal flux peaking near the ejected rod that this view does not resolve.

    Args:
        n_normalized:    IDX_N value from the ODE solution [dimensionless, 0–1+].
                         Obtained from sol.y[IDX_N, -1] for a running transient.
        rod_fraction_in: rod bank insertion fraction [0 = fully withdrawn, 1 = fully in].
                         Maps linearly to the fraction of core height covered by rods.
        n_z:             axial mesh resolution (default 100 points).

    Returns:
        Plotly Figure — horizontal profile (x = normalized flux, y = axial position [m]).
        Labeled "Axial Flux Shape (A1 approximation — 0D spatial)".
    """
    H = float(ACTIVE_FUEL_HEIGHT_M)
    H_half = H / 2.0

    # Axial mesh — z = 0 at midplane, positive toward the top
    z = np.linspace(-H_half, H_half, n_z)
    f = float(max(0.0, min(1.0, rod_fraction_in)))
    z_tip = H_half - f * H                       # rod tip position [m from midplane]

    # ── 1. Bare unrodded cosine — exactly zero at ±H/2 (extrapolated boundaries) ──
    phi_bare = np.cos(np.pi * z / H)             # no clip needed: always ≥ 0 on [−H/2, H/2]

    # ── 2. Two-region model anchored at the rod tip ───────────────────────────
    phi_actual = np.empty(n_z)
    unrodded_mask = z <= z_tip
    rodded_mask   = ~unrodded_mask

    # Unrodded (bottom → rod tip): bare cosine shape preserved
    phi_actual[unrodded_mask] = phi_bare[unrodded_mask]

    # Rodded (rod tip → top): continuous at z_tip, then exponential decay
    phi_tip = float(np.cos(np.pi * z_tip / H))   # flux value at the rod tip
    phi_actual[rodded_mask] = phi_tip * np.exp(
        -(z[rodded_mask] - z_tip) / _LAMBDA_ROD_M
    )
    # phi ≥ 0 by construction: cos ≥ 0 on [−H/2, H/2]; phi_tip ≥ 0; exp > 0.

    # ── 3. AO from shape (not imposed) ───────────────────────────────────────
    top_mask = z > 0.0
    _P_top = float(phi_actual[top_mask].sum())
    _P_bot = float(phi_actual[~top_mask].sum())
    ao = (_P_top - _P_bot) / max(_P_top + _P_bot, 1e-12)

    # ── 4. Normalize: peak(φ) = n_normalized ─────────────────────────────────
    n_frac = max(float(n_normalized), 0.0)
    phi_peak = max(float(phi_actual.max()), 1e-10)
    phi_plot = phi_actual / phi_peak * n_frac
    phi_ref  = phi_bare   / float(phi_bare.max()) * n_frac

    # ── Build figure ──────────────────────────────────────────────────────────
    fig = go.Figure()

    # Rodded zone: amber shaded background + dashed rod-tip line
    if f > 0.0:
        fig.add_hrect(
            y0=z_tip, y1=H_half,
            fillcolor="rgba(243,160,51,0.12)",
            layer="below",
            line_width=0,
            annotation_text=f"Rods {f*100:.0f}% in",
            annotation_position="top left",
            annotation_font=dict(color="#f3a033", size=8),
        )
        fig.add_hline(
            y=z_tip,
            line=dict(color="#f3a033", width=1, dash="dot"),
        )

    # Core top and bottom boundaries
    for y_bound in (-H_half, H_half):
        fig.add_hline(y=y_bound, line=dict(color=COLORS["border"], width=1.5))

    # Unrodded reference cosine (shown when rods are meaningfully inserted)
    if f > 0.01:
        fig.add_trace(go.Scatter(
            x=phi_ref, y=z,
            name="Unrodded flux shape",
            mode="lines",
            line=dict(color=COLORS["muted"], width=1, dash="dash"),
            hovertemplate="φ_bare = %{x:.4f}<br>z = %{y:.2f} m<extra></extra>",
        ))

    # Actual flux shape — two-region model (filled area toward x = 0)
    fig.add_trace(go.Scatter(
        x=phi_plot, y=z,
        name=f"Flux shape (axial offset {ao:+.3f})",
        mode="lines",
        line=dict(color=COLORS["cyan"], width=2.5),
        fill="tozerox",
        fillcolor="rgba(79,209,237,0.10)",
        hovertemplate="φ(z) = %{x:.4f}<br>z = %{y:.2f} m<extra></extra>",
    ))

    # Peak-flux annotation
    peak_idx = int(np.argmax(phi_plot))
    z_peak   = float(z[peak_idx])
    phi_peak_val = float(phi_plot[peak_idx])
    fig.add_annotation(
        x=phi_peak_val, y=z_peak,
        text=f"n(t)={n_frac:.3f}  AO={ao:+.3f}",
        showarrow=True, arrowhead=2, arrowsize=0.7,
        ax=35, ay=-25,
        font=dict(color=COLORS["cyan"], size=9),
        bgcolor="rgba(18,24,32,0.85)",
        bordercolor=COLORS["cyan"], borderwidth=1,
    )

    # ── Layout ────────────────────────────────────────────────────────────────
    x_max = max(n_frac * 1.18, 0.05)
    fig.update_layout(
        title=dict(
            text="Axial Neutron Flux Shape",
            font=dict(color=COLORS["text"], size=11),
        ),
        xaxis=dict(
            title="Normalized Flux (peak = current power)",
            range=[0.0, x_max],
            zeroline=True,
            zerolinecolor=COLORS["border"],
        ),
        yaxis=dict(
            title="Height in Core (m)",
            range=[-H_half * 1.1, H_half * 1.1],
            tickvals=[-H_half, -H_half * 0.5, 0.0, H_half * 0.5, H_half],
            ticktext=[
                f"Bottom<br>({-H_half:.2f} m)",
                "",
                "Mid",
                "",
                f"Top<br>({H_half:.2f} m)",
            ],
        ),
        showlegend=True,
        legend=dict(
            orientation="h", y=-0.22,
            font=dict(color=COLORS["muted"], size=9),
            bgcolor="rgba(0,0,0,0)",
        ),
    )
    return apply_plotly_theme(fig, height=440)


def render_axial_flux_chart(
    short_sol,
    rod_fraction_in: float = 0.0,
    *,
    key_prefix: str = "axial_flux",
) -> None:
    """
    Render the 1D axial flux profile in the current Streamlit context (TRANSIENT mode).

    Updates live whenever short_sol or rod_fraction_in changes.  When no
    simulation has been run yet (short_sol is None), shows the unrodded
    chopped-cosine at n = 1.0 as a reference shape.

    Args:
        short_sol:       scipy OdeResult from run_pwr_short (or None).
                         IDX_N extracted from sol.y[IDX_N, -1].
        rod_fraction_in: rod bank insertion fraction [0–1], matches the
                         value used by render_pwr_schematics.
        key_prefix:      Streamlit widget key prefix (avoids key collisions).
    """
    import streamlit as st

    # Extract current neutron power fraction from solver state
    if short_sol is not None:
        n_frac = float(short_sol.y[IDX_N, -1])
    else:
        n_frac = 1.0   # reference: full-power unrodded cosine

    fig = build_axial_flux_profile(n_frac, rod_fraction_in, n_z=120)
    st.plotly_chart(fig, use_container_width=True, key=f"{key_prefix}_plot")
