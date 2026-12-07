# ui/tokamak_dashboard.py — Tokamak dashboard (Transient + Lifetime). No physics here.
# Data flow: UI -> solvers/physics.tokamak only. Every plot is Plotly with unit-labeled axes.
# Governing spec: TokamakSpec.md ([T-n]).

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
import plotly.graph_objects as go
import streamlit as st

import config as cfg
from physics.tokamak import geometry, limits, losses, plant, power_balance
from physics.tokamak.machines import get_machine
from physics.tokamak.power_balance import Q_IGNITED_SENTINEL
from solvers.tokamak_short import (
    TokamakDrivers,
    build_initial_state,
    make_aux_step,
    run_tokamak_short,
    solve_operating_point,
)
from solvers.tokamak_long import run_tokamak_long
from ui.info_blurbs import blurb, render_chart_title
from ui.kpi_card import KPICard, StatusLevel, make_informational_card, render_kpi_grid
from ui.theme import COLORS, apply_plotly_theme, render_plotly_chart

_C = COLORS

# Colour-scale ceiling for the POPCON contour fill ONLY (Q -> inf at the ignition
# boundary, and a contour needs finite z). Sits above the top drawn contour (20) so it
# never clips a labelled line. This is a rendering bound, not a physics cap: the Q KPI
# and the Q traces are reported uncapped.
_POPCON_Q_CEILING: float = 50.0

# Above this ignition margin, alpha self-heating carries the burn and P_fus is effectively
# independent of P_aux — so Q = P_fus/P_aux is dominated by its shrinking denominator rather
# than by machine performance, and the card says so. [T-12], [T-13]
_Q_DENOMINATOR_DOMINATED_FIGN: float = 0.95

_ALL_MACHINES: tuple[str, ...] = (cfg.TOK_MACHINE_ITER, cfg.TOK_MACHINE_SPARC)
_MACHINE_META: dict[str, dict[str, str]] = {
    cfg.TOK_MACHINE_ITER: {"label": "ITER", "color": _C["cyan"]},
    cfg.TOK_MACHINE_SPARC: {"label": "SPARC", "color": _C["orange"]},
}


# ─────────────────────────────────────────────────────────────────────────────
# Run bundles
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class _TokTransientRun:
    """Short-scale tokamak result bundle for one machine."""

    machine_key: str
    drv: TokamakDrivers
    op: power_balance.TokamakDiagnostics   # settled operating point
    sol: Any                                # P_aux-step transient
    t: np.ndarray
    T_keV: np.ndarray
    P_fus_MW: np.ndarray
    Q: np.ndarray


def _make_drivers(machine_key: str, f_G: float, Z_eff: float, P_aux_MW: float,
                  H98: float, Ip: float, B0: float) -> TokamakDrivers:
    """Build drivers, overriding the machine's plasma current & field with slider values."""
    m = replace(get_machine(machine_key), Ip=Ip, B0=B0)
    return TokamakDrivers(machine=m, f_G=f_G, Z_eff=Z_eff, P_aux_MW=P_aux_MW, H98=H98)


def _time_series(drv: TokamakDrivers, sol: Any) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Derive T, P_fus, Q traces from a short-scale solution."""
    V = geometry.plasma_volume(drv.machine)
    T = np.empty_like(sol.t)
    Pf = np.empty_like(sol.t)
    Q = np.empty_like(sol.t)
    for i in range(len(sol.t)):
        W, nHe = float(sol.y[0, i]), float(sol.y[1, i])
        d = power_balance.diagnostics(
            drv.machine, W, nHe, n_e=drv.n_e, Z_eff=drv.Z_eff,
            P_aux_MW=drv.P_aux_MW, H98=drv.H98,
        )
        T[i], Pf[i], Q[i] = d.T_keV, d.P_fus / 1e6, d.Q
    return T, Pf, Q


@st.cache_data(show_spinner=False)
def _run_transient(machine_key: str, f_G: float, Z_eff: float,
                   P_aux_MW: float, H98: float, Ip: float, B0: float) -> _TokTransientRun:
    """Settle the operating point and run a P_aux-step self-limiting transient (cached)."""
    drv = _make_drivers(machine_key, f_G, Z_eff, P_aux_MW, H98, Ip, B0)
    op = solve_operating_point(drv)
    # Transient: start cold-ish, step aux from 40% to 100% of the setpoint at t=5 s.
    y0 = build_initial_state(drv, T0_keV=4.0)
    step = make_aux_step(5.0, 0.4 * P_aux_MW, P_aux_MW)
    sol = run_tokamak_short(drv, y0=y0, t_end_s=80.0, n_eval=400, p_aux_func=step)
    T, Pf, Q = _time_series(drv, sol)
    return _TokTransientRun(
        machine_key=machine_key, drv=drv, op=op, sol=sol,
        t=sol.t, T_keV=T, P_fus_MW=Pf, Q=Q,
    )


# ─────────────────────────────────────────────────────────────────────────────
# KPI cards
# ─────────────────────────────────────────────────────────────────────────────

def _disruption_boundaries(d: power_balance.TokamakDiagnostics) -> list[str]:
    """
    Operational boundaries [T-3]/[T-4]/[T-5] crossed at this operating point.

    Spec section 1: a tokamak can only run INSIDE the box bounded by the Greenwald density
    limit, the Troyon beta limit and q95 >= 2; crossing one risks a disruption. The 0D power
    balance does not know about these boundaries (they are imposed, not solved), so it will
    happily report a settled, converged operating point for a plasma that a real machine
    cannot hold. Anything reported outside the box must be labelled as unreachable.

    Returns:
        Human-readable descriptions of each crossed boundary (empty => point is viable).
    """
    out: list[str] = []
    if d.f_G > 1.0:
        out.append(f"density too high for a stable plasma ({d.f_G:.2f}× the ceiling)")
    if d.f_beta > 1.0:
        out.append(f"plasma pressure too high ({d.f_beta:.2f}× the magnetic limit)")
    if d.q95 < cfg.Q95_MIN_TOK:
        out.append(
            f"magnetic field lines too twisted to hold "
            f"(safety factor {d.q95:.2f}, need ≥ {cfg.Q95_MIN_TOK:.0f})"
        )
    return out


def _render_disruption_banner(d: power_balance.TokamakDiagnostics, machine_key: str) -> None:
    """Warn when the KPI strip below describes a plasma a real tokamak would disrupt."""
    crossed = _disruption_boundaries(d)
    if not crossed:
        return
    st.error(
        f"**Operating point outside what {machine_key} can hold — "
        f"these KPIs are not achievable.**\n\n"
        + "\n".join(f"- {c}" for c in crossed)
        + "\n\nThe model still finds a settled math solution here, but a real tokamak "
        "would disrupt before reaching this state. Treat the fusion power and gain below as "
        "arithmetic, not as machine performance."
    )


def _unreachable(card: KPICard, crossed: list[str]) -> KPICard:
    """
    Mark a performance claim that the plasma cannot actually deliver.

    A card asserting an achievement (fusion power, gain, net electric) must not render green
    while the operating point sits outside the disruption boundary — the banner and the card
    would contradict each other on one screen. Value is preserved; only the framing changes.
    """
    if not crossed:
        return card
    card.description = "UNREACHABLE — plasma disrupts (" + "; ".join(crossed) + ")"
    card.status = StatusLevel.TRIP
    return card


def _fusion_gain_card(d: power_balance.TokamakDiagnostics) -> KPICard:
    """
    Fusion-gain Q card [T-12]. Q is reported UNCAPPED.

    The only non-finite case is true ignition (P_aux -> 0), where physics returns
    Q_IGNITED_SENTINEL for a formally infinite Q; that is shown as "∞" rather than as a
    number. Every other Q — including the Q > 100 corners reachable from the H₉₈ / Iₚ / B
    sliders — is displayed at its computed value.

    A large Q is NOT by itself evidence of a good machine: near ignition P_fus stops
    depending on P_aux, so Q = P_fus/P_aux simply tracks the shrinking denominator, and
    outside the operating box it describes a plasma that disrupts. Both cases are labelled.
    """
    ignited = d.Q >= Q_IGNITED_SENTINEL
    crossed = _disruption_boundaries(d)

    if crossed:
        # The plasma disrupts here, so the gain is arithmetic, not performance. Never green.
        desc = "UNREACHABLE — plasma disrupts (" + "; ".join(crossed) + ")"
        status = StatusLevel.TRIP
    elif d.f_ign >= _Q_DENOMINATOR_DOMINATED_FIGN:
        # Near ignition P_fus stops depending on P_aux, so Q = P_fus/P_aux just reports how
        # small the denominator is. Say so rather than presenting it as machine performance.
        desc = (
            f"Near ignition (self-heating {d.f_ign:.1%}) — Q rises mainly because "
            f"external heating is tiny, not because fusion jumped"
        )
        status = None
    else:
        desc = "Fusion power out divided by the heating you put in"
        status = StatusLevel.NORMAL if ignited else None

    return KPICard(
        "Fusion gain",
        value=d.Q,
        unit="",
        limit=1.0,                  # Q = 1 is scientific breakeven
        warning_threshold=5.0,
        direction="higher_is_safer",
        description=desc,
        help_key="tok_kpi_q",
        value_override="∞" if ignited else None,
        # Bar tracks the real value; axis grows with it so high-Q points stay readable.
        display_max=10.0 if ignited else max(15.0, d.Q * 1.2),
        status_override=status,
    )


def _transient_kpi_cards(run: _TokTransientRun, *, eta_electric: float) -> list[KPICard]:
    d = run.op
    m = run.drv.machine
    bop = plant.plant_output(d.P_fus, d.P_aux, d.P_brem, eta_electric=eta_electric)
    # Thresholds for machine-scale quantities are referenced to THIS machine's published
    # design point (§3), not to absolute numbers: ITER and SPARC differ by ~4x in tau_E and
    # ~4x in P_fus, so a shared absolute threshold would flag SPARC's own reference
    # discharge while never being reachable for ITER.
    p_e_ref_MW = eta_electric * m.P_fus_ref
    crossed = _disruption_boundaries(d)
    # Phase 5.5 — gross / house-load / net (house load = heating wall-plug)
    _p_gross = bop.P_electric / 1e6
    _p_recirc = bop.P_recirc / 1e6
    _p_net = _p_gross - _p_recirc
    return [
        _fusion_gain_card(d),
        _unreachable(KPICard(
            "Fusion power", d.P_fus / 1e6, "MW",
            limit=0.1 * m.P_fus_ref, warning_threshold=0.5 * m.P_fus_ref,
            direction="higher_is_safer",
            description=f"Heat from D–T fusion · design target {m.P_fus_ref:.0f} MW",
            help_key="tok_kpi_pfus",
            display_max=max(1.3 * m.P_fus_ref, d.P_fus / 1e6 * 1.2),
        ), crossed),
        # No spec-defined temperature limit exists for a D-T tokamak (the real pressure
        # boundary is the Troyon beta card), so T is reported informationally rather than
        # against an invented "limit".
        make_informational_card(
            "Plasma temperature", d.T_keV, "keV",
            description="Average plasma temperature (1 keV ≈ 11.6 million °C)",
            display_max=max(30.0, d.T_keV * 1.2),
            help_key="tok_kpi_temp",
        ),
        KPICard(
            "Confinement time", d.tau_E, "s",
            limit=0.5 * m.tauE_ref, warning_threshold=0.8 * m.tauE_ref,
            direction="higher_is_safer",
            description=f"How long heat stays in · design target {m.tauE_ref:.2f} s",
            help_key="tok_kpi_tau",
            display_max=max(1.5 * m.tauE_ref, d.tau_E * 1.2),
        ),
        _unreachable(KPICard(
            "Triple product", d.triple / 1e21, "×10²¹",
            limit=0.0, warning_threshold=3.0, direction="higher_is_safer",
            description="Density × temperature × confinement — ignition needs ≈ 3",
            help_key="tok_kpi_triple",
            display_max=max(5.0, d.triple / 1e21 * 1.2),
        ), crossed),
        # Sub-ignition is the DESIGN INTENT for both ITER and SPARC (anchor A11), so
        # f_ign < 1 is amber "externally heated", never a TRIP. At a settled operating
        # point [T-15]=0 this reduces to f_ign = f_a*Q/(1 + f_a*Q) < 1 identically.
        KPICard(
            "Ignition margin", d.f_ign, "",
            limit=0.0, warning_threshold=1.0, direction="higher_is_safer",
            description="Self-heating vs heat loss — ≥ 1 means the burn sustains itself",
            help_key="tok_kpi_ignition",
            display_max=1.2,
        ),
        KPICard(
            "Density limit", d.f_G, "", limit=1.0, warning_threshold=0.85,
            direction="lower_is_safer",
            description="How close density is to the disruption ceiling (1.0 = limit)",
            help_key="tok_kpi_greenwald",
            display_max=1.2,
        ),
        KPICard(
            "Pressure limit", d.f_beta, "", limit=1.0, warning_threshold=0.8,
            direction="lower_is_safer",
            description="How close plasma pressure is to the magnetic limit (1.0 = limit)",
            help_key="tok_kpi_troyon",
            display_max=1.2,
        ),
        KPICard(
            "Safety factor", d.q95, "", limit=cfg.Q95_MIN_TOK, warning_threshold=2.5,
            direction="higher_is_safer",
            description="Magnetic twist margin — below about 2 the plasma can tear",
            help_key="tok_kpi_q95",
            display_max=5.0,
        ),
        _unreachable(KPICard(
            "Gross electric", _p_gross, "MWe",
            limit=0.1 * p_e_ref_MW, warning_threshold=0.5 * p_e_ref_MW,
            direction="higher_is_safer",
            description=(
                f"Thermal→electric at your cycle efficiency · Q_eng {bop.Q_eng:.2f}"
            ),
            help_key="tok_kpi_electric",
            display_max=max(1.3 * p_e_ref_MW, _p_gross * 1.2),
            limit_display_label="ref",
            limit_display=p_e_ref_MW,
        ), crossed),
        _unreachable(KPICard(
            "Net electric", _p_net, "MWe",
            limit=0.0, warning_threshold=0.1 * p_e_ref_MW,
            direction="higher_is_safer",
            description=(
                f"Gross − house load ({_p_recirc:.0f} MWe heating wall-plug)"
            ),
            help_key="tok_kpi_electric",
            display_min=min(-50.0, _p_net * 1.1),
            display_max=max(1.3 * p_e_ref_MW, abs(_p_net) * 1.2, 50.0),
            limit_display=0.0,
            limit_display_label="breakeven",
        ), crossed),
    ]


# ─────────────────────────────────────────────────────────────────────────────
# Figures
# ─────────────────────────────────────────────────────────────────────────────

def _popcon_figure(run: _TokTransientRun) -> go.Figure:
    """POPCON: Q contours over (density, temperature) with the operating point & limits."""
    drv = run.drv
    m = drv.machine
    n_G = limits.greenwald_density(m)
    fG_grid = np.linspace(0.1, 1.15, 60)
    T_grid = np.linspace(2.0, 28.0, 60)
    Z = np.empty((len(T_grid), len(fG_grid)))
    for j, fG in enumerate(fG_grid):
        n_e = fG * n_G
        for i, T in enumerate(T_grid):
            # Carry the operating point's helium ash into the map: the star is plotted on
            # these contours, so the map must be built with the same fuel dilution [T-9]
            # the star was settled with (ash-free contours read ~25% high in Q).
            p = power_balance.required_aux_power(
                m, n_e, T, Z_eff=drv.Z_eff, n_He=run.op.n_He, H98=drv.H98,
            )
            Z[i, j] = _POPCON_Q_CEILING if p.ignited else min(p.Q, _POPCON_Q_CEILING)
    fig = go.Figure(
        go.Contour(
            x=fG_grid, y=T_grid, z=Z,
            colorscale="Viridis",
            contours=dict(start=2, end=20, size=2, showlabels=True,
                          labelfont=dict(size=10, color="#e8eef4")),
            colorbar=dict(title="Q"),
            line=dict(width=0.5),
        )
    )
    # operating point
    fig.add_trace(go.Scatter(
        x=[run.op.f_G], y=[run.op.T_keV], mode="markers",
        marker=dict(size=13, color=_C["orange"], symbol="star",
                    line=dict(width=1, color="#0a0e14")),
        name="Operating point",
    ))
    # Troyon beta boundary [T-4]: beta ~ n*T, so the pressure limit is a curve across the
    # (n, T) plane. Points ABOVE it are MHD-disruptive. Without it the map's whole upper
    # region reads as high-Q "good" when it is in fact unreachable.
    T_beta = [
        limits.temperature_at_beta_limit(
            m, fG * n_G, losses.fuel_composition(fG * n_G, run.op.n_He, drv.Z_eff).n_i,
        )
        for fG in fG_grid
    ]
    fig.add_trace(go.Scatter(
        x=fG_grid, y=T_beta, mode="lines", name="Pressure limit",
        line=dict(color="#e05260", dash="dash", width=2),
    ))
    # Greenwald limit
    fig.add_vline(x=1.0, line=dict(color=_C["orange"], dash="dash", width=1.5),
                  annotation_text="Greenwald limit", annotation_position="top")
    fig.update_layout(
        xaxis_title="Greenwald fraction  n_e / n_G  [-]",
        yaxis_title="Temperature  T [keV]",
        yaxis=dict(range=[float(T_grid[0]), float(T_grid[-1])]),
        showlegend=True,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
    )
    return apply_plotly_theme(fig, height=430)


def _power_balance_figure(run: _TokTransientRun) -> go.Figure:
    """Alpha-heating vs loss (transport+brem) vs T at the operating density — ignition view."""
    drv = run.drv
    m = drv.machine
    V = geometry.plasma_volume(m)
    n_e = drv.n_e
    Ts = np.linspace(2.0, 25.0, 120)
    P_alpha, P_loss_tot, P_heat_tot = [], [], []
    for T in Ts:
        comp = losses.fuel_composition(n_e, run.op.n_He, drv.Z_eff)
        W = geometry.W_from_temperature(T, n_e, comp.n_i, V)
        d = power_balance.diagnostics(m, W, run.op.n_He, n_e=n_e, Z_eff=drv.Z_eff,
                                      P_aux_MW=drv.P_aux_MW, H98=drv.H98)
        P_alpha.append(d.P_alpha / 1e6)
        P_loss_tot.append((d.P_loss + d.P_brem) / 1e6)
        P_heat_tot.append((d.P_alpha + d.P_aux) / 1e6)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=Ts, y=P_heat_tot, name="Heating (P_α + P_aux)",
                             line=dict(color=_C["orange"], width=2.5)))
    fig.add_trace(go.Scatter(x=Ts, y=P_loss_tot, name="Loss (P_transport + P_brem)",
                             line=dict(color=_C["cyan"], width=2.5)))
    fig.add_trace(go.Scatter(x=Ts, y=P_alpha, name="α self-heating",
                             line=dict(color=_C["green"], width=1.6, dash="dot")))
    fig.add_vline(x=run.op.T_keV, line=dict(color=_C["muted"], dash="dash", width=1),
                  annotation_text="operating T", annotation_position="top")
    fig.update_layout(xaxis_title="Temperature  T [keV]", yaxis_title="Power [MW]",
                      legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0))
    return apply_plotly_theme(fig, height=380)


def _transient_figure(runs: dict[str, _TokTransientRun]) -> go.Figure:
    """Self-limiting burn: temperature & fusion power settling after a P_aux step."""
    fig = go.Figure()
    for key, run in runs.items():
        col = _MACHINE_META[key]["color"]
        fig.add_trace(go.Scatter(x=run.t, y=run.T_keV, name=f"{key} · T [keV]",
                                 line=dict(color=col, width=2.2)))
        fig.add_trace(go.Scatter(x=run.t, y=run.P_fus_MW, name=f"{key} · P_fus [MW]",
                                 line=dict(color=col, width=1.6, dash="dot"), yaxis="y2"))
    fig.add_vline(x=5.0, line=dict(color=_C["muted"], dash="dash", width=1),
                  annotation_text="P_aux step", annotation_position="top")
    fig.update_layout(
        xaxis_title="Time [s]",
        yaxis=dict(title="Temperature [keV]"),
        yaxis2=dict(title="Fusion power [MW]", overlaying="y", side="right", showgrid=False),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
    )
    return apply_plotly_theme(fig, height=380)


def _transient_pulse_caption(machine_key: str) -> str:
    """
    How to read the self-limiting burn window for each machine — pulse-length framing.

    The 0D burn settle [T-15] is identical physics for both machines (INV-T10); what differs is
    how long the real device can HOLD that flat-top. ITER is engineered for long, quasi-steady
    pulses, so its settled point stands in for continuous operation; SPARC is a compact pulsed
    experiment whose flat-top lasts seconds-to-tens-of-seconds per shot with long dwell between
    shots — the settle here is a demonstration window, not a sustained steady state.
    """
    if machine_key == cfg.TOK_MACHINE_SPARC:
        return (
            "**SPARC is a pulsed experiment.** Its flat-top burn lasts only "
            "seconds-to-tens-of-seconds per shot, with long dwell between shots — the curve "
            "shows the 0D burn settling [T-15] on a common demonstration window, not a "
            "sustained steady state. The lifetime tab's duty cycle reflects this."
        )
    return (
        "**ITER is designed for long, quasi-steady pulses** (flat-tops of order hundreds of "
        "seconds), so this settled operating point is a good stand-in for continuous operation."
    )


def _limit_bars_figure(run: _TokTransientRun) -> go.Figure:
    """Operating-space margins: fraction of each disruptive limit (1.0 = boundary)."""
    d = run.op
    q95_margin = cfg.Q95_MIN_TOK / d.q95 if d.q95 > 0 else 1.0
    labels = ["Density<br>ceiling", "Pressure<br>limit", "Magnetic<br>twist floor"]
    vals = [d.f_G, d.f_beta, q95_margin]
    colors = [_C["green"] if v < 0.85 else (_C["orange"] if v < 1.0 else "#e05260")
              for v in vals]
    fig = go.Figure(go.Bar(x=labels, y=vals, marker_color=colors,
                           text=[f"{v:.2f}" for v in vals], textposition="outside"))
    fig.add_hline(y=1.0, line=dict(color="#e05260", dash="dash", width=1.5),
                  annotation_text="disruption boundary")
    fig.update_layout(xaxis_title="Operating-space limit",
                      yaxis_title="Fraction of limit", yaxis=dict(range=[0, 1.3]),
                      showlegend=False)
    return apply_plotly_theme(fig, height=340)


# ─────────────────────────────────────────────────────────────────────────────
# Transient view
# ─────────────────────────────────────────────────────────────────────────────

def render_tokamak_transient(inputs: dict[str, Any]) -> None:
    """Short-scale tokamak dashboard: KPIs, POPCON, power balance, self-limiting burn."""
    compare = bool(inputs.get("compare_machines", False))
    eta_electric = inputs["eta_electric"]

    if compare:
        # Shared drivers apply to both machines. Current/field are fractions of each
        # machine's design value so the same slider setting is meaningful for both.
        ip_frac = float(inputs.get("Ip_frac", 1.0))
        b0_frac = float(inputs.get("B0_frac", 1.0))
        runs = {
            k: _run_transient(
                k, inputs["f_G"], inputs["Z_eff"], inputs["P_aux_MW"], inputs["H98"],
                get_machine(k).Ip * ip_frac, get_machine(k).B0 * b0_frac,
            )
            for k in _ALL_MACHINES
        }
        render_chart_title("Operating snapshot", "tok_kpi_strip",
                           subtitle="ITER vs SPARC at the same slider settings")
        for k in _ALL_MACHINES:
            st.caption(f"**{k}**")
            _render_disruption_banner(runs[k].op, k)
            render_kpi_grid(_transient_kpi_cards(runs[k], eta_electric=eta_electric),
                            cols_desktop=5)
        render_chart_title("Self-regulating burn", "tok_transient_chart")
        render_plotly_chart(_transient_figure(runs), use_container_width=True)
        for k in _ALL_MACHINES:
            st.caption(_transient_pulse_caption(k))
        col1, col2 = st.columns(2)
        with col1:
            render_chart_title("POPCON · ITER", "tok_popcon_chart")
            render_plotly_chart(_popcon_figure(runs[cfg.TOK_MACHINE_ITER]), use_container_width=True)
        with col2:
            render_chart_title("POPCON · SPARC", "tok_popcon_chart")
            render_plotly_chart(_popcon_figure(runs[cfg.TOK_MACHINE_SPARC]), use_container_width=True)
        return

    machine_key = inputs["machine"]
    run = _run_transient(machine_key, inputs["f_G"], inputs["Z_eff"],
                         inputs["P_aux_MW"], inputs["H98"], inputs["Ip"], inputs["B0"])

    render_chart_title("Operating snapshot", "tok_kpi_strip")
    _render_disruption_banner(run.op, machine_key)
    render_kpi_grid(_transient_kpi_cards(run, eta_electric=eta_electric), cols_desktop=5)

    render_chart_title("Plasma operating contour (POPCON)", "tok_popcon_section")
    col1, col2 = st.columns((3, 2))
    with col1:
        render_chart_title("Fusion-gain map", "tok_popcon_chart")
        render_plotly_chart(_popcon_figure(run), use_container_width=True)
    with col2:
        render_chart_title("Power balance vs T", "tok_power_balance_chart")
        render_plotly_chart(_power_balance_figure(run), use_container_width=True)

    render_chart_title("Self-regulating burn", "tok_self_limiting_section")
    col3, col4 = st.columns((3, 2))
    with col3:
        render_chart_title("Temperature & fusion power", "tok_transient_chart")
        render_plotly_chart(_transient_figure({machine_key: run}), use_container_width=True)
        st.caption(_transient_pulse_caption(machine_key))
    with col4:
        render_chart_title("Operating-space margins", "tok_limits_chart")
        render_plotly_chart(_limit_bars_figure(run), use_container_width=True)


# ─────────────────────────────────────────────────────────────────────────────
# Lifetime view
# ─────────────────────────────────────────────────────────────────────────────

# Bump when run_tokamak_long's return schema changes. @st.cache_data hashes this
# decorated function's body, not imported solvers — so a solver-only key add
# (e.g. load_factor) otherwise leaves stale dicts in the Streamlit cache.
_LIFETIME_CACHE_SCHEMA = 2  # v2: load_factor; CF = AF · uptime · load [T-16]


@st.cache_data(show_spinner=False)
def _lifetime_baseline(machine_key: str, TBR: float, eta_electric: float,
                       P_aux_MW: float, f_G: float, H98: float) -> dict[str, Any]:
    """
    Full-horizon long-scale run at the selected flat-top discharge (cached). [T-16]..[T-20].

    The whole plant life is re-projected from the lifetime sliders — mirroring the PWR/MSR
    lifetime tabs, where the life is re-run at the sustained operating power. A tokamak has
    no "power %" knob: the flat-top is set by the discharge (P_aux, density, confinement),
    which fixes P_fus and therefore the neutron wall loading Γ_n [T-17] that drives every
    aging channel. Capacity factor is NOT a lever here: [T-16] makes it a derived output
    (availability × uptime), the same way the PWR/MSR tabs derive it. Iₚ/B/Z_eff stay at the
    machine reference; they are transient-tab controls and would confound the aging story
    with disruption-boundary effects.
    """
    _ = _LIFETIME_CACHE_SCHEMA
    m = get_machine(machine_key)
    drv = TokamakDrivers(
        machine=m, f_G=f_G, Z_eff=m.Zeff_ref, P_aux_MW=P_aux_MW, H98=H98,
    )
    return run_tokamak_long(
        machine_key, drivers=drv, years=float(cfg.TOK_LIFETIME_YEARS),
        TBR=TBR, eta_electric=eta_electric,
    )


def _lifetime_run(inputs: dict[str, Any], machine_key: str) -> dict[str, Any]:
    """Cached life projection at the lifetime sliders, for one concrete machine."""
    m = get_machine(machine_key)
    return _lifetime_baseline(
        machine_key,
        float(inputs["TBR"]),
        float(inputs["eta_electric"]),
        float(inputs.get("lt_P_aux_MW", m.P_aux_ref)),
        float(inputs.get("lt_f_G", m.fG_ref)),
        float(inputs.get("lt_H98", 1.0)),
    )


def _interp(lt: dict[str, Any], key: str, year: float) -> float:
    return float(np.interp(year, lt["t_years"], lt[key]))


def _mw_yr_to_twh(mw_yr: float) -> float:
    """Convert cumulative MW·yr [T-16] to TWh for the energy KPIs."""
    return mw_yr * 24.0 * 365.25 / 1.0e6


def _life_card(
    label: str, years: float, description: str, *, help_key: str | None = None,
) -> KPICard:
    """
    Component years-to-limit card. Reported UNCAPPED.

    An infinite life (zero neutron loading — a quenched plasma does no damage) is shown as
    "∞" rather than truncated to a finite number, and a long-but-finite life is shown at
    its real value. Absolute 5/10 yr thresholds — fine for interactive life tiles, NOT for
    the Component-limited summary (SPARC magnets ≈ 0.3 yr would TRIP forever).
    """
    finite = math.isfinite(years)
    return KPICard(
        label, value=years if finite else 0.0, unit="yr",
        limit=5.0, warning_threshold=10.0, direction="higher_is_safer",
        description=description,
        help_key=help_key,
        value_override=None if finite else "∞",
        display_max=max(60.0, years * 1.2) if finite else 60.0,
        status_override=None if finite else StatusLevel.NORMAL,
    )


def _operating_point_cards(lt: dict[str, Any], year: float) -> list[KPICard]:
    """
    Flat-top operating-point KPIs — tokamak plant metrics from [T-16], lean strip.

    Fusion power and Q_eng are properties of the selected flat-top (not year); capacity
    factor moves with plant year through availability. Electrical MWe is left to the
    lifetime-energy summary (η × fusion) so the strip stays fusion-native rather than
    echoing the PWR/MSR MWe tile. Performance claims are UNREACHABLE outside the
    [T-3]/[T-4]/[T-5] disruption box.
    """
    d = lt["op"]
    m = get_machine(lt["machine"])
    crossed = _disruption_boundaries(d)
    cf_year = _interp(lt, "capacity_factor", year)
    u = float(lt["uptime_fraction"])
    load_pct = float(lt["load_factor"]) * 100.0
    n_repl = len(lt["wall_replacements"])
    return [
        _unreachable(KPICard(
            "Fusion power", lt["P_fus_MW"], "MW",
            limit=0.1 * m.P_fus_ref, warning_threshold=0.5 * m.P_fus_ref,
            direction="higher_is_safer",
            description=f"Sustained flat-top heat · design target {m.P_fus_ref:.0f} MW",
            help_key="tok_kpi_pfus",
            display_max=max(1.3 * m.P_fus_ref, lt["P_fus_MW"] * 1.2),
        ), crossed),
        # Q_eng is the whole-plant fusion question [T-16]: electricity out vs heating
        # wall-plug draw. Below 1 the plant is a net consumer — not a fission analogue.
        _unreachable(KPICard(
            "Plant energy gain", lt["Q_eng"], "",
            limit=1.0, warning_threshold=2.0, direction="higher_is_safer",
            description=(
                f"Electricity out ÷ {lt['P_recirc_MW']:.0f} MW drawn back by the heating "
                f"system — below 1 the plant is a net consumer"
            ),
            help_key="tok_lt_kpi_qeng",
            display_max=max(3.0, lt["Q_eng"] * 1.2),
        ), crossed),
        # [T-16] CF = availability × uptime × load — DERIVED; pulsed duty is tokamak-native.
        _unreachable(KPICard(
            "Capacity factor", cf_year * 100.0, "%",
            limit=40.0, warning_threshold=55.0, direction="higher_is_safer",
            description=(
                f"Energy delivered ÷ rated × time = availability × {u:.0%} duty × "
                f"{load_pct:.0f}% of rated fusion output (caps at the {u:.0%} duty ceiling); "
                + (
                    f"{n_repl} first-wall replacement{'s' if n_repl != 1 else ''} in "
                    f"{cfg.TOK_LIFETIME_YEARS} yr [T-16]"
                    if n_repl
                    else f"the wall outlasts the {cfg.TOK_LIFETIME_YEARS}-yr life [T-16]"
                )
            ),
            help_key="tok_lt_kpi_capacity_factor",
            display_max=100.0,
        ), crossed),
    ]


def _lifetime_aging_cards(lt: dict[str, Any], year: float) -> list[KPICard]:
    """
    Tokamak life-limit KPIs at the selected plant year. [T-17]–[T-19].

    Wall neutron load [T-17] responds to the flat-top sliders (A12); wall dpa [T-18] tracks
    the plant-year slider; tritium breeding [T-19] is the self-sufficiency knife-edge.
    Magnet *life* is omitted — for ITER it never leaves green across the slider box, for
    SPARC it jumps green↔red, and its year count is dominated by calibrated shield knobs; it
    lives in the Magnet-dose chart and the component-detail block instead.
    """
    wall_dpa = _interp(lt, "wall_dpa", year)
    return [
        KPICard(
            "Wall neutron load", lt["gamma_n"], "MW/m²", limit=2.0, warning_threshold=1.0,
            direction="lower_is_safer",
            description="Neutron power hitting each square metre of the first wall",
            help_key="tok_kpi_wall_load",
            display_max=3.5,
        ),
        # Current wall's damage (resets on each replacement) — [T-18].
        KPICard(
            "Wall damage", wall_dpa, "dpa", limit=cfg.DPA_LIMIT_TOK,
            warning_threshold=0.8 * cfg.DPA_LIMIT_TOK, direction="lower_is_safer",
            description="How battered the current wall is — replaced at the limit",
            help_key="tok_kpi_dpa",
            display_max=cfg.DPA_LIMIT_TOK * 1.1,
        ),
        # [T-19] / A13: TBR ≥ 1.05 is the self-sufficiency knife-edge.
        KPICard(
            "Tritium breeding", lt["tbr"], "", limit=1.0, warning_threshold=1.05,
            direction="higher_is_safer",
            description="Tritium made per tritium burned — need ≥ 1.05 to stay fueled",
            help_key="tok_kpi_tbr",
            display_max=1.3,
        ),
    ]


def _lifetime_kpi_cards(lt: dict[str, Any], year: float) -> list[KPICard]:
    """Lifetime snapshot (6): fusion output + neutron/fuel-cycle life limits [T-16]–[T-20]."""
    return _operating_point_cards(lt, year) + _lifetime_aging_cards(lt, year)


def _binding_component(lt: dict[str, Any]) -> tuple[str, float]:
    """
    What actually ends the plant, and when. [T-18]/[T-20].

    The two neutron-damage limits are NOT symmetric: the first wall is a swappable consumable
    ([T-18] says *replacement* limit — it drives availability, not end-of-life), whereas the
    superconducting coils are not designed to be swapped ([T-20] says *life* limit). So the
    plant's true life is set by the magnets — unless they outlast the design horizon, in which
    case nothing forces a shutdown and the design life governs. Naming it is the tab's headline.
    """
    magnet = float(lt["magnet_life_yr"])
    horizon = float(cfg.TOK_LIFETIME_YEARS)
    if math.isfinite(magnet) and magnet <= horizon:
        return ("Magnets", magnet)
    return ("Design life", horizon)


def _magnet_eol_year(lt: dict[str, Any]) -> float | None:
    """
    Calendar year the non-replaceable TF coils reach D_MAG_LIMIT, if inside the horizon. [T-20].

    The magnets are not a swappable consumable ([T-20] life limit, not [T-18] replacement), so
    once the insulation dose limit is reached the plant is dead — every long-scale trajectory to
    the right of this year is unphysical (it projects a machine that no longer exists). This is
    the honest end-of-plant for a compact, thinly-shielded machine like SPARC. ITER's coils
    outlast the design horizon, so there is no in-window end-of-life and this returns None.
    """
    magnet = float(lt["magnet_life_yr"])
    horizon = float(cfg.TOK_LIFETIME_YEARS)
    return magnet if math.isfinite(magnet) and magnet <= horizon else None


def _lifetime_summary_cards(lt: dict[str, Any], year: float) -> list[KPICard]:
    """
    Projected lifetime summary — mirrors the PWR summary row, tokamak content.

    Energy, tritium burned and CO₂ integrate through the selected plant year, but never past
    the magnet end-of-life ([T-20]): the coils are not replaceable, so a magnet-limited machine
    (SPARC) stops producing there — accruing energy to the 30-yr horizon would bank output from
    a plant that no longer exists. The cumulative totals are therefore capped at the binding
    life, and "Plant life remaining" counts down to it rather than to the design horizon.
    """
    horizon = float(cfg.TOK_LIFETIME_YEARS)
    binding_name, life_end = _binding_component(lt)      # ("Magnets", t_eol) or ("Design life", H)
    cap_year = min(float(year), life_end)                # nothing accrues past end-of-plant
    twh = _mw_yr_to_twh(_interp(lt, "e_elec", cap_year))
    eol_twh = _mw_yr_to_twh(_interp(lt, "e_elec", life_end))
    co2_avoided_mt = twh * cfg.CO2_DISPLACEMENT_MT_PER_TWH
    t_burned = float(lt["t_burn_kg_per_yr"]) * cap_year

    if binding_name == "Magnets":
        energy_note = (
            f"Cumulative through year {cap_year:.1f} — {100.0 * twh / max(eol_twh, 1e-9):.0f}% "
            f"of the {eol_twh:.2f} TWhₑ the plant makes before its magnets die (~yr "
            f"{life_end:.1f}), at η = {lt['eta_electric']:.0%}"
        )
        life_desc = (
            f"Magnet-dose limited [T-20], not the {int(horizon)}-yr horizon — the "
            f"non-replaceable coils end the plant at ~yr {life_end:.1f}"
        )
    else:
        energy_note = (
            f"Cumulative through selected year — {100.0 * twh / max(eol_twh, 1e-9):.0f}% of "
            f"projected {eol_twh:.1f} TWhₑ output at η = {lt['eta_electric']:.0%}"
        )
        life_desc = f"Projected EOL {cfg.TOK_COMMISSIONING_YEAR + int(horizon)}"

    return [
        make_informational_card(
            "Lifetime energy", twh, "TWhₑ", energy_note,
            display_max=max(eol_twh, 1e-6), help_key="tok_lifetime_energy",
        ),
        KPICard(
            "Plant life remaining", max(0.0, life_end - float(year)), "yr",
            limit=0.0, warning_threshold=5.0, direction="higher_is_safer",
            description=life_desc,
            display_max=horizon, help_key="tok_life_remaining",
        ),
        # Cumulative fuel consumed — burn rate × years, no calibration knobs, identical
        # construction for both machines. The world's civil tritium stockpile is ~20 kg, which
        # is why the blanket has to breed its own [T-19]. Informational: TBR is the constraint.
        make_informational_card(
            "Tritium burned", t_burned, "kg",
            f"{lt['t_burn_kg_per_yr']:.1f} kg/yr at this flat-top — against a world civil "
            f"stockpile of order 20 kg, which is why the blanket must breed its own [T-19]",
            display_max=max(t_burned * 1.2, 1.0), help_key="tok_tritium_burned",
        ),
        make_informational_card(
            "CO₂ avoided", co2_avoided_mt, "Mt",
            "Coal displacement through selected plant year",
            display_max=max(co2_avoided_mt * 1.2, 1e-6), help_key="tok_co2",
        ),
    ]


# ─────────────────────────────────────────────────────────────────────────────
# Lifetime figures
# ─────────────────────────────────────────────────────────────────────────────

def _machine_color(lt: dict[str, Any]) -> str:
    return _MACHINE_META[lt["machine"]]["color"]


def _year_marker(fig: go.Figure, year: float) -> None:
    """Dotted rule at the selected plant year — the snapshot the KPI strip describes."""
    fig.add_vline(x=year, line=dict(color=_C["muted"], dash="dot", width=1))


def _damage_figure(lt: dict[str, Any], year: float,
                   overlay_lt: dict[str, Any] | None = None) -> go.Figure:
    """
    First-wall displacement damage vs plant year, against the replacement limit. [T-18].

    Plots the CURRENT wall's dpa (sawtooth): each replacement installs a fresh wall at zero, so
    the trace climbs to the limit and drops — cumulative dpa would sail past the limit as if one
    wall took it all. The replacement outages are shaded (the availability hits behind CF).
    """
    fig = go.Figure()
    for run in (lt, overlay_lt):
        if run is None:
            continue
        _shade_wall_windows(fig, run)
        fig.add_trace(go.Scatter(
            x=run["t_years"], y=run["wall_dpa"], name=f"{run['machine']} current-wall dpa",
            line=dict(color=_machine_color(run), width=2.2),
        ))
    fig.add_hline(y=cfg.DPA_LIMIT_TOK, line=dict(color="#e05260", dash="dash", width=1.5),
                  annotation_text="dpa limit (replace wall)")
    _shade_beyond_magnet_life(fig, lt, overlay_lt)
    _year_marker(fig, year)
    fig.update_layout(xaxis_title="Plant year", yaxis_title="Current-wall damage [dpa]",
                      showlegend=True, legend=dict(orientation="h", y=1.02, x=0))
    return apply_plotly_theme(fig, height=360)


def _magnet_dose_figure(lt: dict[str, Any], year: float,
                        overlay_lt: dict[str, Any] | None = None) -> go.Figure:
    """
    Integrated TF-coil neutron dose vs plant year, against the insulation limit. [T-20].

    Log y: the blanket standoff enters as exp(−t_blanket/λ_att), so a shielded plant and a
    bare experiment differ by orders of magnitude and share no readable linear axis. The
    year-0 zero drops out of a log axis on its own; the message is where each curve crosses
    the limit, which stays exact.
    """
    fig = go.Figure()
    for run in (lt, overlay_lt):
        if run is None:
            continue
        fig.add_trace(go.Scatter(
            x=run["t_years"], y=run["d_mag"], name=f"{run['machine']} magnet dose",
            line=dict(color=_machine_color(run), width=2.2),
        ))
    fig.add_hline(y=cfg.D_MAG_LIMIT_TOK, line=dict(color="#e05260", dash="dash", width=1.5),
                  annotation_text="insulation dose limit")
    _shade_beyond_magnet_life(fig, lt, overlay_lt)
    _year_marker(fig, year)
    fig.update_layout(xaxis_title="Plant year",
                      yaxis_title="Fast-neutron dose at TF coil [n/m²]",
                      yaxis_type="log",
                      showlegend=True, legend=dict(orientation="h", y=1.02, x=0))
    return apply_plotly_theme(fig, height=360)


def _component_life_figure(lt: dict[str, Any],
                           overlay_lt: dict[str, Any] | None = None) -> go.Figure:
    """
    Component life against the design horizon — the wall's REPLACEMENT interval vs the magnets'
    end-of-life. [T-18]/[T-20].

    The two are not the same event: the first-wall bar is how often the swappable blanket is
    replaced (a maintenance outage), while the magnet bar is the true plant life — the coils
    are not replaceable. The axis stops just past the horizon: component lives span three orders
    of magnitude (a bare experiment's coils vs a shielded plant's), and an axis wide enough for
    the longest would squash every bar that actually matters into the origin.

    A bar past the axis is therefore TRUNCATED, and truncation is marked — its label carries
    the true value and a "▸". Without that mark the drawn length is a lie: a 383-yr magnet
    life clipped to the axis reads as comparable to a real 37-yr wall interval sitting beside
    it. An infinite life (no neutron loading at all) is marked "∞" for the same reason.
    """
    runs = [r for r in (lt, overlay_lt) if r is not None]
    horizon = float(cfg.TOK_LIFETIME_YEARS)
    clip = horizon * 1.6

    def _label(v: float) -> str:
        if not math.isfinite(v):
            return "∞ ▸"
        return f"{v:.1f} yr ▸" if v > clip else f"{v:.1f} yr"

    fig = go.Figure()
    for run in runs:
        lives = [float(run["first_wall_life_yr"]), float(run["magnet_life_yr"])]
        fig.add_trace(go.Bar(
            y=["First wall (replaced)", "Magnets (life limit)"],
            x=[min(v, clip) if math.isfinite(v) else clip for v in lives],
            text=[_label(v) for v in lives],
            textposition="auto",
            name=run["machine"],
            orientation="h",
            marker_color=_machine_color(run),
            hovertemplate="%{y}<br>%{text}<extra>%{fullData.name}</extra>",
        ))
    fig.add_vline(x=horizon, line=dict(color="#e05260", dash="dash", width=1.5),
                  annotation_text=f"{horizon:.0f}-yr design life")
    fig.update_layout(
        xaxis_title="Calendar life at this duty [yr] · ▸ = runs off the axis",
        yaxis_title="", barmode="group", xaxis_range=[0.0, clip],
        showlegend=len(runs) > 1,
        legend=dict(orientation="h", y=1.02, x=0),
    )
    return apply_plotly_theme(fig, height=300)


def _tritium_figure(lt: dict[str, Any], year: float,
                    overlay_lt: dict[str, Any] | None = None) -> go.Figure:
    """Net bred-minus-burned tritium inventory vs plant year. [T-19]."""
    fig = go.Figure()
    single = overlay_lt is None
    for run in (lt, overlay_lt):
        if run is None:
            continue
        fig.add_trace(go.Scatter(
            x=run["t_years"], y=run["t2_kg"],
            name=f"{run['machine']} net tritium",
            line=dict(color=_C["green"] if single else _machine_color(run), width=2.2),
            fill="tozeroy" if single else None,
        ))
    fig.add_hline(y=0.0, line=dict(color=_C["muted"], width=1),
                  annotation_text="break-even — below this the plant runs out of fuel")
    _shade_beyond_magnet_life(fig, lt, overlay_lt)
    _year_marker(fig, year)
    fig.update_layout(xaxis_title="Plant year", yaxis_title="Net bred tritium [kg]",
                      showlegend=True, legend=dict(orientation="h", y=1.02, x=0))
    return apply_plotly_theme(fig, height=360)


# TBR values swept in the self-sufficiency fan: two either side of break-even, plus the
# [T-19] self-sufficiency target. Chosen to bracket TBR = 1 — the sign change is the point.
_TBR_FAN: tuple[float, ...] = (0.95, 1.0, 1.02, cfg.TBR_TARGET_TOK, 1.15)


def _tbr_sensitivity_figure(inputs: dict[str, Any], machine_key: str,
                            year: float) -> go.Figure:
    """
    Tritium inventory over plant life across a TBR sweep — the [T-19] knife-edge (A13).

    Every trace is a real long-scale run at the selected flat-top, so the fan cannot drift
    from the inventory chart beside it. TBR < 1 drains, TBR = 1 flatlines (bred exactly
    balances burned, and decay has nothing banked to eat), TBR > 1 banks a startup inventory.
    """
    fig = go.Figure()
    selected = round(float(inputs["TBR"]), 4)
    # Dedup on the slider's own grid, not on raw float identity: the slider reports 0.95 as
    # 0.9500000000000001, which is a distinct set member from the fan's 0.95 and would draw
    # the identical curve twice, with two legend rows both claiming to be the selection.
    for tbr in sorted({*(round(t, 4) for t in _TBR_FAN), selected}):
        run = _lifetime_run({**inputs, "TBR": tbr}, machine_key)
        is_sel = tbr == selected
        fig.add_trace(go.Scatter(
            x=run["t_years"], y=run["t2_kg"],
            name=f"TBR = {tbr:.2f}" + (" (selected)" if is_sel else ""),
            line=dict(
                color=_C["cyan"] if is_sel else _C["muted"],
                width=3.0 if is_sel else 1.4,
                dash=None if is_sel else "dot",
            ),
        ))
    fig.add_hline(y=0.0, line=dict(color="#e05260", dash="dash", width=1.5))
    _year_marker(fig, year)
    fig.update_layout(xaxis_title="Plant year", yaxis_title="Net bred tritium [kg]",
                      showlegend=True, legend=dict(orientation="h", y=1.02, x=0))
    return apply_plotly_theme(fig, height=360)


def _energy_figure(lt: dict[str, Any], year: float,
                   overlay_lt: dict[str, Any] | None = None) -> go.Figure:
    """Cumulative hypothetical electrical output vs plant year. [T-16]."""
    fig = go.Figure()
    single = overlay_lt is None
    for run in (lt, overlay_lt):
        if run is None:
            continue
        fig.add_trace(go.Scatter(
            x=run["t_years"], y=[_mw_yr_to_twh(v) for v in run["e_elec"]],
            name=f"{run['machine']} cumulative TWhₑ",
            line=dict(color=_C["cyan"] if single else _machine_color(run), width=2.2),
            fill="tozeroy" if single else None,
        ))
    _shade_beyond_magnet_life(fig, lt, overlay_lt)
    _year_marker(fig, year)
    fig.update_layout(xaxis_title="Plant year",
                      yaxis_title=f"Cumulative electricity [TWhₑ] at η = {lt['eta_electric']:.0%}",
                      showlegend=True, legend=dict(orientation="h", y=1.02, x=0))
    return apply_plotly_theme(fig, height=360)


def _power_flow_figure(lt: dict[str, Any]) -> go.Figure:
    """
    Flat-top plant power balance [T-16] — where the fusion power ends up.

    The Q_eng story in one picture: gross electricity is what the cycle makes from fusion +
    injected heating; recirculating power is what the heating system draws back off the same
    busbar. Net is the difference, and it is what "net electricity" actually means.
    """
    net = float(lt["P_net_MW"])
    bars = [
        ("Fusion power", lt["P_fus_MW"], _C["orange"]),
        ("+ Heating injected", lt["P_aux_MW"], _C["muted"]),
        ("= Recoverable heat", lt["P_thermal_MW"], _C["orange"]),
        (f"→ Gross electric (η {lt['eta_electric']:.0%})", lt["P_electric_MW"], _C["cyan"]),
        ("− Recirculated to heating", -lt["P_recirc_MW"], "#e05260"),
        ("= Net to grid", net, _C["green"] if net > 0 else "#e05260"),
    ]
    fig = go.Figure(go.Bar(
        x=[b[0] for b in bars],
        y=[float(b[1]) for b in bars],
        marker_color=[b[2] for b in bars],
        text=[f"{float(b[1]):.0f}" for b in bars],
        textposition="auto",
    ))
    fig.add_hline(y=0.0, line=dict(color=_C["muted"], width=1))
    fig.update_layout(xaxis_title="", yaxis_title="Power [MW]", showlegend=False)
    return apply_plotly_theme(fig, height=360)


def _shade_wall_windows(fig: go.Figure, lt: dict[str, Any]) -> None:
    """Shade each first-wall replacement outage — the availability hits, [T-18]."""
    width_yr = float(cfg.TOK_WALL_REPLACE_DAYS) / 365.25
    for r in lt["wall_replacements"]:
        fig.add_vrect(
            x0=r, x1=r + width_yr, line_width=0,
            fillcolor="rgba(243, 160, 51, 0.16)",
        )


def _shade_beyond_magnet_life(fig: go.Figure, *runs: dict[str, Any] | None) -> None:
    """
    Grey out the plant-year region past the magnet end-of-life, and mark it. [T-20].

    The TF coils are not replaceable, so beyond D_MAG_LIMIT the plant no longer exists —
    shading that region keeps a magnet-limited machine (SPARC) honest without altering any
    [T-n] result: the trajectories are still the real long-scale runs, we only stop claiming
    the plant operates past its own death. ITER's coils outlast the horizon (no in-window EOL),
    so nothing is drawn. In COMPARE the earliest end-of-life governs the shaded region.
    """
    horizon = float(cfg.TOK_LIFETIME_YEARS)
    eols = [e for e in (_magnet_eol_year(r) for r in runs if r is not None) if e is not None]
    if not eols:
        return
    eol = min(eols)
    fig.add_vrect(
        x0=eol, x1=horizon, line_width=0,
        fillcolor="rgba(224, 82, 96, 0.10)", layer="below",
    )
    fig.add_vline(
        x=eol, line=dict(color="#e05260", dash="dash", width=1.5),
        annotation_text="magnet end-of-life", annotation_position="top",
    )


def _availability_figure(lt: dict[str, Any], year: float,
                         overlay_lt: dict[str, Any] | None = None) -> go.Figure:
    """
    Availability [T-16] vs capacity factor over plant life — two different questions.

    Availability is what the plant COULD deliver (100% minus the first-wall replacement
    outages [T-18]); capacity is what it DID deliver = availability × flat-top duty × the load
    factor (P_fus vs the machine's rated design). The gap between them is the pulsed-tokamak
    duty cycle — dwell and ramp between shots — plus any below-rated flat-top, both intrinsic to
    the operating choice, not a fault. Same construction and reading as the MSR Plant
    availability chart, so the two reactors compare directly.
    """
    fig = go.Figure()
    single = overlay_lt is None
    for run in (lt, overlay_lt):
        if run is None:
            continue
        _shade_wall_windows(fig, run)
        af = np.asarray(run["availability_factor"], dtype=float) * 100.0
        cf = np.asarray(run["capacity_factor"], dtype=float) * 100.0
        col = _C["green"] if single else _machine_color(run)
        tag = "" if single else f"{run['machine']} "
        fig.add_trace(go.Scatter(
            x=run["t_years"], y=af, name=f"{tag}availability (could run)",
            line=dict(color=col, width=2.5),
        ))
        fig.add_trace(go.Scatter(
            x=run["t_years"], y=cf, name=f"{tag}capacity (did run at rated)",
            line=dict(color=_C["cyan"] if single else col, width=2.5,
                      dash=None if single else "dot"),
            fill="tonexty" if single else None,
            fillcolor="rgba(243, 160, 51, 0.10)" if single else None,
        ))
    if single:
        mid = 0.5 * (float(np.mean(lt["availability_factor"]))
                     + float(np.mean(lt["capacity_factor"]))) * 100.0
        fig.add_annotation(
            x=float(np.max(lt["t_years"])) * 0.60, y=mid,
            text="gap = pulsed duty cycle + below-rated<br>flat-top, not lost availability",
            showarrow=False, font=dict(size=9, color=_C["muted"]),
            bgcolor="rgba(12,17,23,0.65)",
        )
    _shade_beyond_magnet_life(fig, lt, overlay_lt)
    _year_marker(fig, year)
    fig.update_layout(xaxis_title="Plant year", yaxis_title="Share of time [%]",
                      showlegend=True, legend=dict(orientation="h", y=1.02, x=0))
    fig.update_yaxes(range=[0.0, 105.0], ticksuffix="%")
    return apply_plotly_theme(fig, height=360)


# ─────────────────────────────────────────────────────────────────────────────
# Lifetime render
# ─────────────────────────────────────────────────────────────────────────────

def _render_lifetime_banners(lt: dict[str, Any]) -> None:
    """Framing that must precede the KPIs: unreachable flat-top, and a draining fuel cycle."""
    _render_disruption_banner(lt["op"], lt["machine"])
    if not lt["tritium_self_sufficient"]:
        st.warning(
            f"**Tritium breeding below break-even (TBR = {lt['tbr']:.2f})** — the blanket "
            f"makes less tritium than the plasma burns, so the inventory drains at "
            f"{lt['t_burn_kg_per_yr'] * (1.0 - lt['tbr']):.1f} kg/yr and the plant eventually "
            f"stops for lack of fuel [T-19]. Nothing else on this page fails first: the wall "
            f"and magnets are fine. Self-sufficiency needs TBR ≥ "
            f"{cfg.TBR_TARGET_TOK:.2f}."
        )


def _render_component_detail(lt: dict[str, Any], plant_year: float) -> None:
    """
    Component-replacement / end-of-life detail — fires when the selected year sits near a limit.

    Mirrors the PWR refueling-outage and MSR graphite-replacement blocks: the conditional
    in-context explanation of the scheduled interventions this reactor type has. The two
    neutron-damage limits are NOT the same event: the first wall is *replaced* (a recurring
    outage that drives availability, [T-18]), while the magnets are *not* replaceable, so
    reaching their dose limit ends the plant ([T-20]).
    """
    gamma_n = float(lt["gamma_n"])
    duty = float(lt["uptime_fraction"])
    wall_years = [r for r in lt["wall_replacements"] if abs(r - plant_year) <= 1.0]
    magnet = float(lt["magnet_life_yr"])
    magnet_near = math.isfinite(magnet) and abs(magnet - plant_year) <= 1.0
    if not wall_years and not magnet_near:
        return

    st.divider()
    render_chart_title("Component replacement window", "tok_replacement_window")
    if wall_years:
        st.info(
            f"**First-wall replacement around year {wall_years[0]:.1f}** "
            f"({cfg.DPA_LIMIT_TOK:g} dpa, at Γ_n = {gamma_n:.2f} MW/m² and {duty:.0%} duty) — "
            f"the steel's atoms have been knocked out of their lattice sites so many times "
            f"that it has lost the ductility to be a pressure boundary, so the blanket module "
            f"is swapped for a fresh one.\n\n"
            f"This is a **scheduled outage, not the end of the plant** — the fusion analogue of "
            f"an MSR graphite change: it costs availability (the {cfg.TOK_WALL_REPLACE_DAYS:.0f}-day "
            f"window pulls the capacity factor down) but the plant runs on afterward."
        )
    if magnet_near:
        st.info(
            f"**End of plant life around year {magnet:.1f}** — the superconducting-magnet "
            f"insulation reaches its {cfg.D_MAG_LIMIT_TOK:g} n/m² dose limit [T-20]. Unlike the "
            f"first wall, the coils are **not designed to be swapped**, so this is what actually "
            f"ends the plant.\n\n"
            f"This is the fusion analogue of PWR vessel embrittlement: the neutrons that carry "
            f"{100 * (1 - cfg.F_ALPHA_TOK):.0f}% of the fusion energy out to the blanket are the "
            f"same neutrons that destroy it. A tokamak's life is set here — **not** by running "
            f"out of fuel, which is what ends a PWR cycle."
        )


def _lifetime_subtitle(lt: dict[str, Any]) -> str:
    return (
        f"Flat-top at {lt['P_fus_MW']:.0f} MW fusion · Γ_n = {lt['gamma_n']:.2f} MW/m² · "
        f"{lt['uptime_fraction']:.0%} duty → CF ≈ {lt['cf']:.0%} — the whole life is "
        f"re-projected from the lifetime sliders"
    )


def _render_magnet_life_caption(*runs: dict[str, Any]) -> None:
    """
    Honesty note under the magnet-dose chart for any magnet-limited machine (SPARC). [T-20].

    The magnet life is a CONTINUOUS-operation dose limit at the plant-style duty — not a
    wall-clock prediction of the machine's real experimental campaign. SPARC runs as a pulsed
    experiment at a far lower true duty, so its calendar campaign is much longer than this
    number; what the number honestly says is that a compact, thinly-shielded machine is
    magnet-dose-limited where a large, well-shielded one (ITER) is not. Silent for ITER.
    """
    iter_standoff = get_machine(cfg.TOK_MACHINE_ITER).t_blanket
    for run in runs:
        eol = _magnet_eol_year(run)
        if eol is None:
            continue
        standoff = get_machine(run["machine"]).t_blanket
        st.caption(
            f"⚠ **{run['machine']} is magnet-dose-limited at ~yr {eol:.1f}** of *continuous* "
            f"operation ({run['uptime_fraction']:.0%} duty) [T-20] — a compact machine with a "
            f"{standoff:.1f} m blanket/shield standoff vs ITER's {iter_standoff:.1f} m takes "
            f"orders of magnitude more neutron dose at the coils. This is the continuous-"
            f"operation dose limit, **not** a wall-clock prediction: SPARC is a *pulsed "
            f"experiment*, not a continuous power plant, so its real campaign runs far longer. "
            f"The number is a design constraint on shielding, not a countdown clock."
        )


def render_tokamak_lifetime(inputs: dict[str, Any], plant_year: float) -> None:
    """
    Long-scale tokamak dashboard: neutron economy, component life, tritium, plant output.
    Spec [T-16]..[T-20]. plant_year selects the snapshot.

    Structure mirrors the PWR/MSR lifetime tabs: banners → KPI strip → lifetime summary →
    chart switcher → conditional component detail. The whole life is re-projected from the
    lifetime sliders (the flat-top discharge, TBR and duty), so every trajectory reflects
    them rather than a fixed reference-discharge baseline.
    """
    if bool(inputs.get("compare_machines", False)):
        _render_lifetime_compare(inputs, plant_year)
        return

    machine_key = inputs["machine"]
    with st.spinner("Projecting plant life at the selected flat-top discharge…"):
        lt = _lifetime_run(inputs, machine_key)

    _render_lifetime_banners(lt)

    # ─── SECTION 1 — KPI strip + lifetime summary ────────────────────────────
    render_chart_title(
        f"Lifetime snapshot · year {plant_year:.1f}", "tok_lifetime_kpi_strip",
        subtitle=_lifetime_subtitle(lt),
    )
    render_kpi_grid(_lifetime_kpi_cards(lt, plant_year), cols_desktop=6)
    render_chart_title("Lifetime summary", "tok_lifetime_summary")
    render_kpi_grid(_lifetime_summary_cards(lt, plant_year), cols_desktop=4)

    st.divider()

    # ─── SECTION 2 — chart switcher (story views of plant life) ──────────────
    render_chart_title("How the plant behaves over time", "tok_chart_mode")
    views = ["Neutron damage & materials", "Tritium fuel cycle", "Plant output",
             "Plant availability"]
    if st.session_state.get("tok_lifetime_chart_mode") not in views:
        st.session_state["tok_lifetime_chart_mode"] = views[0]
    chart_mode = st.radio(
        "View", views, horizontal=True,
        key="tok_lifetime_chart_mode", label_visibility="collapsed",
    )

    if chart_mode == "Neutron damage & materials":
        col1, col2 = st.columns(2)
        with col1:
            render_chart_title("First-wall neutron damage", "tok_damage_chart")
            render_plotly_chart(_damage_figure(lt, plant_year), use_container_width=True)
        with col2:
            render_chart_title("Magnet neutron dose", "tok_magnet_dose_chart")
            render_plotly_chart(_magnet_dose_figure(lt, plant_year), use_container_width=True)
        _render_magnet_life_caption(lt)
        render_chart_title(
            "Component life — the wall is replaced, the magnets are not", "tok_component_life_chart",
        )
        render_plotly_chart(_component_life_figure(lt), use_container_width=True)

    elif chart_mode == "Tritium fuel cycle":
        render_chart_title("Tritium self-sufficiency", "tok_tritium_chart")
        render_plotly_chart(_tritium_figure(lt, plant_year), use_container_width=True)
        render_chart_title(
            "The breeding knife-edge — TBR above or below 1 decides the plant",
            "tok_tbr_sensitivity_chart",
        )
        render_plotly_chart(
            _tbr_sensitivity_figure(inputs, machine_key, plant_year),
            use_container_width=True,
        )

    elif chart_mode == "Plant output":
        render_chart_title("Cumulative electricity", "tok_energy_chart")
        render_plotly_chart(_energy_figure(lt, plant_year), use_container_width=True)
        render_chart_title(
            "Where the fusion power actually goes", "tok_power_flow_chart",
        )
        render_plotly_chart(_power_flow_figure(lt), use_container_width=True)

    elif chart_mode == "Plant availability":
        render_chart_title(
            "Availability vs capacity — two different questions", "tok_availability_chart",
        )
        render_plotly_chart(_availability_figure(lt, plant_year), use_container_width=True)

    # ─── SECTION 3 — component replacement detail (conditional) ──────────────
    _render_component_detail(lt, plant_year)


def _render_lifetime_compare(inputs: dict[str, Any], plant_year: float) -> None:
    """
    Compare-Both lifetime view: per-machine KPI strips + overlaid trajectories.

    Nothing is shared between the strips here (unlike the MSR's fuel-agnostic aging block):
    ITER and SPARC differ in wall area and blanket standoff, so every aging channel differs.
    The charts overlay both so the comparison is read off one axis.
    """
    lt_iter = _lifetime_run(inputs, cfg.TOK_MACHINE_ITER)
    lt_sparc = _lifetime_run(inputs, cfg.TOK_MACHINE_SPARC)

    for lt in (lt_iter, lt_sparc):
        render_chart_title(
            f"{lt['machine']} · lifetime snapshot · year {plant_year:.1f}",
            "tok_lifetime_kpi_strip", subtitle=_lifetime_subtitle(lt),
        )
        render_kpi_grid(_lifetime_kpi_cards(lt, plant_year), cols_desktop=6)
        render_kpi_grid(_lifetime_summary_cards(lt, plant_year), cols_desktop=4)

    st.divider()
    col1, col2 = st.columns(2)
    with col1:
        render_chart_title("First-wall neutron damage", "tok_damage_chart")
        render_plotly_chart(_damage_figure(lt_iter, plant_year, overlay_lt=lt_sparc),
                        use_container_width=True)
    with col2:
        render_chart_title("Magnet neutron dose", "tok_magnet_dose_chart")
        render_plotly_chart(_magnet_dose_figure(lt_iter, plant_year, overlay_lt=lt_sparc),
                        use_container_width=True)
    _render_magnet_life_caption(lt_iter, lt_sparc)
    render_chart_title(
        "Component life — the wall is replaced, the magnets are not", "tok_component_life_chart",
    )
    render_plotly_chart(_component_life_figure(lt_iter, overlay_lt=lt_sparc),
                    use_container_width=True)
    col3, col4 = st.columns(2)
    with col3:
        render_chart_title("Tritium self-sufficiency", "tok_tritium_chart")
        render_plotly_chart(_tritium_figure(lt_iter, plant_year, overlay_lt=lt_sparc),
                        use_container_width=True)
    with col4:
        render_chart_title("Cumulative electricity", "tok_energy_chart")
        render_plotly_chart(_energy_figure(lt_iter, plant_year, overlay_lt=lt_sparc),
                        use_container_width=True)
    render_chart_title(
        "Availability vs capacity — two different questions", "tok_availability_chart",
    )
    render_plotly_chart(_availability_figure(lt_iter, plant_year, overlay_lt=lt_sparc),
                    use_container_width=True)
