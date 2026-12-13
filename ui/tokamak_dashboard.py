# ui/tokamak_dashboard.py — Tokamak discharge dashboard. No physics here.
# Data flow: UI -> solvers/physics.tokamak only. Every plot is Plotly with unit-labeled axes.
# Governing spec: TokamakSpec.md ([T-n]). Phase 6: one discharge view; lifetime UI cut.

from __future__ import annotations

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
from ui.info_blurbs import render_chart_title
from ui.kpi_card import (
    CardKind,
    KPICard,
    StatusLevel,
    make_informational_card,
    render_kpi_grid,
)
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

def _terminating_limits(d: power_balance.TokamakDiagnostics) -> list[str]:
    """
    Greenwald / Troyon crossings that end the shot (Phase 6.3 display rule).

    q95 is reported separately as a warning — the brief terminates only on density/beta.
    Uses existing limits diagnostics [T-3], [T-4]; no new physics.
    """
    out: list[str] = []
    # Inclusive boundary: matches Density/Pressure KPI TRIP at/above 1.0 so
    # f_G = 1.000 is both TRIP and terminated (Phase E audit alignment).
    if d.f_G >= 1.0:
        out.append(
            f"Greenwald density limit [T-3] — density is {d.f_G:.2f}× the ceiling"
        )
    if d.f_beta >= 1.0:
        out.append(
            f"Troyon beta limit [T-4] — plasma pressure is {d.f_beta:.2f}× the magnetic limit"
        )
    return out


def _disruption_boundaries(d: power_balance.TokamakDiagnostics) -> list[str]:
    """
    Operational boundaries [T-3],[T-4],[T-5] crossed at this operating point.

    Spec section 1: a tokamak can only run INSIDE the box bounded by the Greenwald density
    limit, the Troyon beta limit and q95 >= 2; crossing one risks a disruption. The 0D power
    balance does not know about these boundaries (they are imposed, not solved), so it will
    happily report a settled, converged operating point for a plasma that a real machine
    cannot hold.

    Returns:
        Human-readable descriptions of each crossed boundary (empty => point is viable).
    """
    out = list(_terminating_limits(d))
    if d.q95 < cfg.Q95_MIN_TOK:
        out.append(
            f"magnetic field lines too twisted to hold "
            f"(safety factor {d.q95:.2f}, need ≥ {cfg.Q95_MIN_TOK:.0f})"
        )
    return out


def _shot_terminated(d: power_balance.TokamakDiagnostics) -> bool:
    """True when Greenwald or Troyon is crossed — discharge ends (Phase 6.3)."""
    return bool(_terminating_limits(d))


def _render_disruption_banner(d: power_balance.TokamakDiagnostics, machine_key: str) -> None:
    """Explain limit crossings; terminate the shot on Greenwald/Troyon (Phase 6.3)."""
    terminating = _terminating_limits(d)
    crossed = _disruption_boundaries(d)
    if not crossed:
        return
    if terminating:
        names = []
        for t in terminating:
            if "Greenwald" in t:
                names.append("Greenwald density")
            elif "Troyon" in t:
                names.append("Troyon beta")
        which = " and ".join(names)
        st.error(
            f"**Discharge terminated on {machine_key} — {which} limit crossed.**\n\n"
            + "\n".join(f"- {c}" for c in crossed)
            + "\n\nPushing past the Greenwald density ceiling or the Troyon pressure "
            "limit ends the shot: fusion power collapses to zero on this page. The 0D "
            "power-balance solver still returns a mathematical operating point, but a "
            "real tokamak would disrupt — so the KPIs below show a terminated discharge, "
            "not plant performance."
        )
        return
    st.warning(
        f"**Operating point outside what {machine_key} can hold (q95 margin).**\n\n"
        + "\n".join(f"- {c}" for c in crossed)
        + "\n\nSafety-factor excursions are flagged here; Greenwald/Troyon crossings "
        "terminate the discharge."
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


def _collapse_performance(card: KPICard, *, terminated: bool, crossed: list[str]) -> KPICard:
    """Zero displayed fusion performance when the discharge is terminated."""
    card = _unreachable(card, crossed)
    if terminated:
        card.value = 0.0
        card.value_override = "0"
        card.description = "TERMINATED — discharge ended (" + "; ".join(crossed) + ")"
        # B.6 — performance cards never carry a safety TRIP badge; label only.
        card.status_override = None
        card.status = StatusLevel.NORMAL
    return card


def _collapse_informational_electric(
    card: KPICard, *, terminated: bool, crossed: list[str],
) -> KPICard:
    """Decision 4 / B.6 — electric KPIs are informational; terminated → 0/N/A + label."""
    if crossed and not terminated:
        card.description = "UNREACHABLE — plasma disrupts (" + "; ".join(crossed) + ")"
    if terminated:
        card.value = 0.0
        card.value_override = "N/A"
        card.description = "TERMINATED — discharge ended (" + "; ".join(crossed) + ")"
    card.kind = CardKind.INFORMATIONAL
    card.status_override = None
    card.status = StatusLevel.NORMAL
    return card


def _fusion_gain_card(d: power_balance.TokamakDiagnostics) -> KPICard:
    """
    Fusion-gain Q card [T-12]. Q is reported UNCAPPED.

    The only non-finite case is true ignition (P_aux -> 0), where physics returns
    Q_IGNITED_SENTINEL for a formally infinite Q; that is shown as "∞" rather than as a
    number. Every other Q — including the Q > 100 corners reachable from the H98 / Ip / B
    sliders — is displayed at its computed value.

    Phase 6.3: when Greenwald/Troyon terminate the shot, Q collapses to 0 on the display.
    """
    ignited = d.Q >= Q_IGNITED_SENTINEL
    crossed = _disruption_boundaries(d)
    terminated = _shot_terminated(d)

    if terminated:
        desc = "TERMINATED — discharge ended (" + "; ".join(crossed) + ")"
        status = StatusLevel.TRIP
        value = 0.0
        override = "0"
        ignited = False
    elif crossed:
        desc = "UNREACHABLE — plasma disrupts (" + "; ".join(crossed) + ")"
        status = StatusLevel.TRIP
        value = d.Q
        override = "∞" if ignited else None
    elif d.f_ign >= _Q_DENOMINATOR_DOMINATED_FIGN:
        desc = (
            f"Near ignition (self-heating {d.f_ign:.1%}) — Q rises mainly because "
            f"external heating is tiny, not because fusion jumped"
        )
        status = None
        value = d.Q
        override = "∞" if ignited else None
    else:
        desc = "Fusion power out divided by the heating you put in"
        status = StatusLevel.NORMAL if ignited else None
        value = d.Q
        override = "∞" if ignited else None

    return KPICard(
        "Fusion gain",
        value=value,
        unit="",
        limit=1.0,
        warning_threshold=5.0,
        direction="higher_is_safer",
        description=desc,
        help_key="tok_kpi_q",
        value_override=override,
        display_max=10.0 if ignited else max(15.0, float(value) * 1.2, 1.0),
        status_override=status if status is not None else StatusLevel.NORMAL,
        kind=CardKind.PERFORMANCE,
        limit_display=1.0,
        limit_display_label="breakeven",
    )


def _margin_kpi_cards(d: power_balance.TokamakDiagnostics) -> list[KPICard]:
    """How close to the walls — Greenwald / Troyon / q95 (Phase 6.2 KPI grammar)."""
    return [
        KPICard(
            "Density limit", d.f_G, "—", limit=1.0, warning_threshold=0.85,
            direction="lower_is_safer",
            description=(
                "Greenwald fraction f_G — WARNING at/above 0.85 of the disruption ceiling; "
                "TRIP at/above 1.0 (inclusive project UI bands)"
            ),
            help_key="tok_kpi_greenwald",
            display_max=1.2,
            limit_display=1.0,
            limit_display_label="ceiling",
            kind=CardKind.SAFETY,
        ),
        KPICard(
            "Pressure limit", d.f_beta, "—", limit=1.0, warning_threshold=0.8,
            direction="lower_is_safer",
            description=(
                "Troyon fraction — WARNING at/above 0.8; TRIP at/above 1.0 "
                "(inclusive project UI bands)"
            ),
            help_key="tok_kpi_troyon",
            display_max=1.2,
            limit_display=1.0,
            limit_display_label="ceiling",
            kind=CardKind.SAFETY,
        ),
        KPICard(
            "Safety factor", d.q95, "—", limit=cfg.Q95_MIN_TOK, warning_threshold=2.5,
            direction="higher_is_safer",
            description=(
                "Magnetic twist q95 — higher is safer; TRIP at/below min safe "
                f"({cfg.Q95_MIN_TOK:g}) inclusive"
            ),
            help_key="tok_kpi_q95",
            display_max=5.0,
            limit_display=cfg.Q95_MIN_TOK,
            limit_display_label="min safe",
            kind=CardKind.SAFETY,
        ),
    ]


def _transient_kpi_cards(run: _TokTransientRun, *, eta_electric: float) -> list[KPICard]:
    """Full discharge KPI strip: margins first, then performance (collapsed if terminated)."""
    d = run.op
    m = run.drv.machine
    bop = plant.plant_output(d.P_fus, d.P_aux, d.P_brem, eta_electric=eta_electric)
    p_e_ref_MW = eta_electric * m.P_fus_ref
    crossed = _disruption_boundaries(d)
    terminated = _shot_terminated(d)
    _p_gross = 0.0 if terminated else bop.P_electric / 1e6
    _p_recirc = bop.P_recirc / 1e6
    _p_net = 0.0 if terminated else (_p_gross - _p_recirc)
    p_fus_mw = 0.0 if terminated else d.P_fus / 1e6

    performance = [
        _fusion_gain_card(d),
        _collapse_performance(KPICard(
            "Fusion power", p_fus_mw if terminated else d.P_fus / 1e6, "MW",
            limit=0.1 * m.P_fus_ref, warning_threshold=0.5 * m.P_fus_ref,
            direction="higher_is_safer",
            description=f"Heat from D–T fusion · design target {m.P_fus_ref:.0f} MW",
            help_key="tok_kpi_pfus",
            display_max=max(1.3 * m.P_fus_ref, (d.P_fus / 1e6) * 1.2),
            limit_display=m.P_fus_ref,
            limit_display_label="design target",
            kind=CardKind.PERFORMANCE,
        ), terminated=terminated, crossed=crossed),
        _collapse_performance(KPICard(
            "Plasma temperature", 0.0 if terminated else d.T_keV, "keV",
            limit=1.0, warning_threshold=5.0,
            direction="higher_is_safer",
            description="Average plasma temperature (1 keV ≈ 11.6 million °C)",
            help_key="tok_kpi_temp",
            display_max=max(30.0, d.T_keV * 1.2),
            limit_display=10.0,
            limit_display_label="design target",
            kind=CardKind.PERFORMANCE,
        ), terminated=terminated, crossed=crossed),
        _collapse_performance(KPICard(
            "Confinement time", 0.0 if terminated else d.tau_E, "s",
            limit=0.5 * m.tauE_ref, warning_threshold=0.8 * m.tauE_ref,
            direction="higher_is_safer",
            description=f"How long heat stays in · design target {m.tauE_ref:.2f} s",
            help_key="tok_kpi_tau",
            display_max=max(1.5 * m.tauE_ref, d.tau_E * 1.2),
            limit_display=m.tauE_ref,
            limit_display_label="design target",
            kind=CardKind.PERFORMANCE,
        ), terminated=terminated, crossed=crossed),
        _collapse_performance(KPICard(
            "Triple product", 0.0 if terminated else d.triple / 1e21, "×10²¹ keV·s·m⁻³",
            limit=0.0, warning_threshold=3.0, direction="higher_is_safer",
            description="Density × temperature × confinement — ignition needs ≈ 3×10²¹",
            help_key="tok_kpi_triple",
            display_max=max(5.0, d.triple / 1e21 * 1.2),
            limit_display=3.0,
            limit_display_label="ignition ~",
            kind=CardKind.PERFORMANCE,
        ), terminated=terminated, crossed=crossed),
        _collapse_performance(KPICard(
            "Ignition margin", 0.0 if terminated else d.f_ign, "—",
            limit=0.0, warning_threshold=1.0, direction="higher_is_safer",
            description="Self-heating vs heat loss — ≥ 1 means the burn sustains itself",
            help_key="tok_kpi_ignition",
            display_max=1.2,
            limit_display=1.0,
            limit_display_label="breakeven",
            kind=CardKind.PERFORMANCE,
        ), terminated=terminated, crossed=crossed),
        _collapse_informational_electric(KPICard(
            "Gross electric", _p_gross, "MWe",
            limit=max(p_e_ref_MW, 1e-9), warning_threshold=max(p_e_ref_MW, 1e-9),
            direction="higher_is_safer",
            description=(
                f"Thermal→electric at your cycle efficiency · Q_eng {0.0 if terminated else bop.Q_eng:.2f}"
            ),
            help_key="tok_kpi_electric",
            display_max=max(1.3 * p_e_ref_MW, abs(_p_gross) * 1.2, 1.0),
            limit_display_label="ref",
            limit_display=p_e_ref_MW,
            kind=CardKind.INFORMATIONAL,
            reference_value=p_e_ref_MW if p_e_ref_MW > 0 else None,
        ), terminated=terminated, crossed=crossed),
        _collapse_informational_electric(KPICard(
            "Net electric", _p_net, "MWe",
            limit=max(p_e_ref_MW, 1e-9), warning_threshold=max(p_e_ref_MW, 1e-9),
            direction="higher_is_safer",
            description=(
                f"Gross − house load ({_p_recirc:.1f} MWe heating wall-plug)"
            ),
            help_key="tok_kpi_electric",
            display_min=min(-50.0, _p_net * 1.1 if _p_net else -50.0),
            display_max=max(1.3 * p_e_ref_MW, abs(_p_net) * 1.2, 50.0),
            limit_display=p_e_ref_MW,
            limit_display_label="ref",
            kind=CardKind.INFORMATIONAL,
            reference_value=p_e_ref_MW if p_e_ref_MW > 0 else None,
        ), terminated=terminated, crossed=crossed),
    ]
    return _margin_kpi_cards(d) + performance


def _popcon_figure(run: _TokTransientRun) -> go.Figure:
    """POPCON: Q contours over (density, temperature) with the operating point & limits."""
    drv = run.drv
    m = drv.machine
    n_G = limits.greenwald_density(m)
    fG_grid = np.linspace(0.1, 1.15, 60)
    T_lo, T_hi = 2.0, 28.0
    T_grid = np.linspace(T_lo, T_hi, 60)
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
    # Operating point — omit/annotate when terminated; else mark off-range T.
    terminated = _shot_terminated(run.op)
    T_op = float(run.op.T_keV)
    off_range = T_op < T_lo or T_op > T_hi
    if terminated:
        fig.add_annotation(
            xref="paper", yref="paper", x=0.5, y=0.95,
            text="Operating point omitted — discharge TERMINATED (not a viable POPCON star)",
            showarrow=False, font=dict(color="#e05260", size=12),
            bgcolor="rgba(10,14,20,0.75)",
        )
    else:
        T_plot = float(np.clip(T_op, T_lo, T_hi))
        fig.add_trace(go.Scatter(
            x=[run.op.f_G], y=[T_plot], mode="markers",
            marker=dict(size=13, color=_C["orange"], symbol="star",
                        line=dict(width=1, color="#0a0e14")),
            name="Operating point",
        ))
        if off_range:
            fig.add_annotation(
                x=float(run.op.f_G),
                y=T_plot,
                text=f"Operating T = {T_op:.2f} keV (off-range)",
                showarrow=True,
                arrowhead=2,
                ax=40,
                ay=-30 if T_op > T_hi else 30,
                font=dict(color=_C["orange"], size=11),
                bgcolor="rgba(10,14,20,0.65)",
            )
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
        yaxis=dict(range=[T_lo, T_hi]),
        showlegend=True,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
    )
    return apply_plotly_theme(fig, height=430)


def _power_balance_figure(run: _TokTransientRun) -> go.Figure:
    """Alpha-heating vs loss (transport+brem) vs T at the operating density — ignition view.

    When the discharge is terminated, omit the operating-T marker (a terminated plasma
    has no viable operating temperature to advertise). Curves stay as mathematical
    power-balance maps at the attempted density — annotated as non-operating.
    """
    drv = run.drv
    m = drv.machine
    V = geometry.plasma_volume(m)
    n_e = drv.n_e
    terminated = _shot_terminated(run.op)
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
    heat_name = (
        "Heating map (mathematical — discharge TERMINATED)"
        if terminated else "Heating (P_α + P_aux)"
    )
    loss_name = (
        "Loss map (mathematical — discharge TERMINATED)"
        if terminated else "Loss (P_transport + P_brem)"
    )
    fig.add_trace(go.Scatter(x=Ts, y=P_heat_tot, name=heat_name,
                             line=dict(color=_C["orange"], width=2.5)))
    fig.add_trace(go.Scatter(x=Ts, y=P_loss_tot, name=loss_name,
                             line=dict(color=_C["cyan"], width=2.5)))
    fig.add_trace(go.Scatter(x=Ts, y=P_alpha, name="α self-heating",
                             line=dict(color=_C["green"], width=1.6, dash="dot")))
    if terminated:
        # No operating-T star/line — terminated plasma has no viable operating point.
        fig.add_annotation(
            xref="paper", yref="paper", x=0.5, y=1.08,
            text="Operating T omitted — discharge TERMINATED (no viable operating plasma)",
            showarrow=False, font=dict(size=11, color="#e05260"),
        )
    else:
        fig.add_vline(
            x=run.op.T_keV, line=dict(color=_C["muted"], dash="dash", width=1),
            annotation_text="operating T", annotation_position="top",
        )
    fig.update_layout(xaxis_title="Temperature  T [keV]", yaxis_title="Power [MW]",
                      legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0))
    return apply_plotly_theme(fig, height=380)


_TERMINATED_BURN_QTYS: frozenset[str] = frozenset({"P_fus", "T"})


def _trace_qty(tr: Any) -> str | None:
    """Trace identity for burn collapse — meta qty first, then exact name markers."""
    meta = getattr(tr, "meta", None)
    if isinstance(meta, dict) and meta.get("qty"):
        return str(meta["qty"])
    name = str(getattr(tr, "name", "") or "")
    if "P_fus" in name:
        return "P_fus"
    if "T [keV]" in name or name.endswith("· T"):
        return "T"
    return None


def _collapse_terminated_burn_traces(
    fig: go.Figure, runs: dict[str, _TokTransientRun],
) -> go.Figure:
    """Zero T and P_fus for terminated machines — by trace identity, not name heuristics."""
    terminated = {k for k, run in runs.items() if _shot_terminated(run.op)}
    if not terminated:
        return fig
    for tr in fig.data:
        qty = _trace_qty(tr)
        if qty not in _TERMINATED_BURN_QTYS:
            continue
        meta = getattr(tr, "meta", None)
        machine = meta.get("machine") if isinstance(meta, dict) else None
        if machine is None:
            name = str(getattr(tr, "name", "") or "")
            machine = name.split("·", 1)[0].strip() if "·" in name else None
        if machine in terminated:
            tr.y = [0.0] * len(tr.y)
    return fig


def _transient_figure(runs: dict[str, _TokTransientRun]) -> go.Figure:
    """Self-limiting burn: temperature & fusion power settling after a P_aux step."""
    fig = go.Figure()
    for key, run in runs.items():
        col = _MACHINE_META[key]["color"]
        fig.add_trace(go.Scatter(
            x=run.t, y=run.T_keV, name=f"{key} · T [keV]",
            line=dict(color=col, width=2.2),
            meta={"qty": "T", "machine": key},
        ))
        fig.add_trace(go.Scatter(
            x=run.t, y=run.P_fus_MW, name=f"{key} · P_fus [MW]",
            line=dict(color=col, width=1.6, dash="dot"), yaxis="y2",
            meta={"qty": "P_fus", "machine": key},
        ))
    fig.add_vline(x=5.0, line=dict(color=_C["muted"], dash="dash", width=1),
                  annotation_text="P_aux step", annotation_position="top")
    if cfg.TOK_MACHINE_SPARC in runs:
        # Shared 0–80 s settle window: call out SPARC pulsed flat-top framing.
        fig.add_annotation(
            xref="paper", yref="paper", x=0.99, y=0.02,
            text="SPARC: 0–80 s demo window (pulsed flat-top, not sustained)",
            showarrow=False, xanchor="right", yanchor="bottom",
            font=dict(size=10, color=_C["muted"]),
        )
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
            "seconds-to-tens-of-seconds per shot, with long dwell between shots — this is "
            "the 0D burn settling [T-15] on a **0–80 s** demonstration window "
            "(not a sustained steady state, and not the 120 s operating-point settle)."
        )
    return (
        "**ITER is designed for long, quasi-steady pulses** (flat-tops of order hundreds of "
        "seconds), so this settled operating point is a good stand-in for continuous operation."
    )


def _limit_bars_figure(run: _TokTransientRun) -> go.Figure:
    """Operating-space margins: fraction of each disruptive limit (1.0 = boundary)."""
    d = run.op
    q95_margin = cfg.Q95_MIN_TOK / d.q95 if d.q95 > 0 else 1.0
    labels = ["Density ceiling", "Pressure limit", "Magnetic twist floor"]
    vals = [d.f_G, d.f_beta, q95_margin]
    colors = [_C["green"] if v < 0.85 else (_C["orange"] if v < 1.0 else "#e05260")
              for v in vals]
    fig = go.Figure(go.Bar(x=labels, y=vals, marker_color=colors,
                           text=[f"{v:.2f}" for v in vals], textposition="outside"))
    fig.add_hline(
        y=1.0, line=dict(color="#e05260", dash="dash", width=1.5),
        annotation_text="disruption boundary (inclusive project UI band)",
    )
    fig.update_layout(xaxis_title="Operating-space limit",
                      yaxis_title="Fraction of limit", yaxis=dict(range=[0, 1.3]),
                      showlegend=False)
    return apply_plotly_theme(fig, height=340)


# ─────────────────────────────────────────────────────────────────────────────
# Transient view
# ─────────────────────────────────────────────────────────────────────────────

def _compare_machine_runs(
    inputs: dict[str, Any],
) -> tuple[dict[str, _TokTransientRun], dict[str, tuple[float, float]]]:
    """
    Build ITER + SPARC runs from Compare % of design fractions (Phase E).

    Each machine applies the shared fractions to its own design refs
    (fG_ref, Zeff_ref, P_aux_ref, Ip, B0). At 100% defaults SPARC keeps
    f_G=0.37, Z_eff=1.5, P_aux=11 MW → T~7.27 keV, Q~10.4 — not ITER absolutes.

    Returns ``(runs, zeff_clamps)`` where clamps map machine → (raw, applied) when
    the UI domain [1.0, 3.0] clips % of design (disclosed, never silent).
    """
    paux_frac = float(inputs.get("P_aux_frac", 1.0))
    fg_frac = float(inputs.get("f_G_frac", 1.0))
    zeff_frac = float(inputs.get("Z_eff_frac", 1.0))
    ip_frac = float(inputs.get("Ip_frac", 1.0))
    b0_frac = float(inputs.get("B0_frac", 1.0))
    h98 = float(inputs["H98"])
    runs: dict[str, _TokTransientRun] = {}
    clamps: dict[str, tuple[float, float]] = {}
    for k in _ALL_MACHINES:
        m = get_machine(k)
        # Z_eff UI slider domain is [1.0, 3.0]; disclose clamp when % of design exits it.
        z_raw = float(m.Zeff_ref) * zeff_frac
        z_eff = max(1.0, min(3.0, z_raw))
        if abs(z_eff - z_raw) > 1e-12:
            clamps[k] = (z_raw, z_eff)
        runs[k] = _run_transient(
            k,
            float(m.fG_ref) * fg_frac,
            z_eff,
            float(m.P_aux_ref) * paux_frac,
            h98,
            float(m.Ip) * ip_frac,
            float(m.B0) * b0_frac,
        )
    return runs, clamps


def render_tokamak_transient(inputs: dict[str, Any]) -> None:
    """
    One discharge view (Phase 6.2): machine picker + Ip/B0/H98 (+ density),
    margins KPI strip, and charts. Greenwald/Troyon terminate the shot (Phase 6.3).
    Component-life lifetime UI cut — report: cut (not expander).
    """
    compare = bool(inputs.get("compare_machines", False))
    eta_electric = inputs["eta_electric"]

    if compare:
        runs, clamps = _compare_machine_runs(inputs)
        # House load from each machine's actual aux / η_aux (not hardcoded 27.5/125).
        house_bits = []
        for k in _ALL_MACHINES:
            bop_k = plant.plant_output(
                runs[k].op.P_fus, runs[k].op.P_aux, runs[k].op.P_brem,
                eta_electric=eta_electric,
            )
            house_bits.append(f"{k} {bop_k.P_recirc / 1e6:.1f} MWe")
        render_chart_title(
            "How close to the walls am I?", "tok_kpi_strip",
            subtitle=(
                "ITER vs SPARC at the same fractions of each machine's design — "
                "aux/house-load is per-machine (" + "; ".join(house_bits) + ")"
            ),
        )
        for k in _ALL_MACHINES:
            st.caption(f"**{k}**")
            if k in clamps:
                z_raw, z_eff = clamps[k]
                st.caption(
                    f"Z_eff clamped for UI domain [1.0, 3.0]: "
                    f"raw {z_raw:.3f} → applied {z_eff:.3f} (disclosed, not hidden)."
                )
            _render_disruption_banner(runs[k].op, k)
            render_kpi_grid(_transient_kpi_cards(runs[k], eta_electric=eta_electric),
                            cols_desktop=4)
        render_chart_title("Self-regulating burn", "tok_transient_chart")
        burn = _collapse_terminated_burn_traces(_transient_figure(runs), runs)
        render_plotly_chart(burn, use_container_width=True)
        for k in _ALL_MACHINES:
            st.caption(_transient_pulse_caption(k))
        with st.expander("POPCON maps", expanded=False):
            col1, col2 = st.columns(2)
            with col1:
                render_chart_title("POPCON · ITER", "tok_popcon_chart")
                render_plotly_chart(
                    _popcon_figure(runs[cfg.TOK_MACHINE_ITER]), use_container_width=True,
                )
            with col2:
                render_chart_title("POPCON · SPARC", "tok_popcon_chart")
                render_plotly_chart(
                    _popcon_figure(runs[cfg.TOK_MACHINE_SPARC]), use_container_width=True,
                )
        return

    machine_key = inputs["machine"]
    run = _run_transient(
        machine_key, inputs["f_G"], inputs["Z_eff"],
        inputs["P_aux_MW"], inputs["H98"], inputs["Ip"], inputs["B0"],
    )

    render_chart_title(
        "How close to the walls am I?", "tok_kpi_strip",
        subtitle="Greenwald density · Troyon pressure · safety factor q95",
    )
    _render_disruption_banner(run.op, machine_key)
    render_kpi_grid(_transient_kpi_cards(run, eta_electric=eta_electric), cols_desktop=4)

    # Hero: operating-space margins + self-regulating burn
    render_chart_title("Self-regulating burn", "tok_self_limiting_section")
    col3, col4 = st.columns((3, 2))
    with col3:
        render_chart_title("Temperature & fusion power", "tok_transient_chart")
        fig = _collapse_terminated_burn_traces(
            _transient_figure({machine_key: run}), {machine_key: run},
        )
        render_plotly_chart(fig, use_container_width=True)
        st.caption(_transient_pulse_caption(machine_key))
    with col4:
        render_chart_title("Operating-space margins", "tok_limits_chart")
        render_plotly_chart(_limit_bars_figure(run), use_container_width=True)

    with st.expander("POPCON & power balance", expanded=False):
        render_chart_title("Plasma operating contour (POPCON)", "tok_popcon_section")
        col1, col2 = st.columns((3, 2))
        with col1:
            render_chart_title("Fusion-gain map", "tok_popcon_chart")
            render_plotly_chart(_popcon_figure(run), use_container_width=True)
        with col2:
            render_chart_title("Power balance vs T", "tok_power_balance_chart")
            render_plotly_chart(_power_balance_figure(run), use_container_width=True)

