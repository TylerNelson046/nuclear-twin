# ui/msr_dashboard.py — Molten Salt Reactor dashboard (Transient only).
# Data flow: UI → solvers/physics.msr only. Every plot is Plotly with unit-labeled axes.
# Governing spec: MSRSpec.md ([M-n]). Phase 6.4: lifetime surface cut (Tyler ruling).

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import plotly.graph_objects as go
import streamlit as st

import config as cfg
from physics.msr import efficiency as msr_eff
from physics.msr import kinetics as msr_kin
from physics.msr import load_follow as msr_lf
from physics.msr import xenon as msr_xe
from solvers.msr_short import (
    build_steady_state_msr,
    make_rod_step,
    reactivity_components,
    run_msr_short,
)
from ui.info_blurbs import render_chart_title
from ui.kpi_card import (
    KPICard,
    electric_power_display_max_mwe,
    render_kpi_grid,
)
from ui.theme import COLORS, apply_plotly_theme, render_plotly_chart

_C = COLORS

_ALL_FUEL_CYCLES: tuple[str, ...] = (
    cfg.MSR_FUEL_CYCLE_ENRICHED_U,
    cfg.MSR_FUEL_CYCLE_THORIUM,
)
_CYCLE_META: dict[str, dict[str, str]] = {
    cfg.MSR_FUEL_CYCLE_ENRICHED_U: {
        "short": "Uranium",
        "label": "Enriched uranium",
        "color": _C["cyan"],
    },
    cfg.MSR_FUEL_CYCLE_THORIUM: {
        "short": "Thorium",
        "label": "Thorium cycle",
        "color": _C["green"],
    },
}

# Below this, a control-rod step is indistinguishable from no step at all.
_CONTROL_STEP_EPS_PCM: float = 1.0


@dataclass
class _MsrTransientRun:
    """Short-scale MSR transient result bundle for one fuel cycle."""

    fuel_cycle: str
    beta_pcm: float
    beta_tot_pcm: float
    circ_loss: float
    sol: Any
    n: np.ndarray
    T_fuel: np.ndarray
    T_graph: np.ndarray
    T_hx: np.ndarray
    C_core_tot: np.ndarray
    C_loop_tot: np.ndarray
    comps: dict[str, np.ndarray]


def _run_msr_transient(
    *,
    power_frac: float,
    flow_frac: float,
    control_pcm: float,
    fuel_cycle: str,
    eps_strip: float,
) -> _MsrTransientRun:
    """Run the self-limiting control-rod step transient for one fuel cycle."""
    beta_eff = msr_kin.beta_effective(flow_frac, fuel_cycle)
    circ_loss = msr_kin.circulation_loss_pcm(flow_frac, fuel_cycle)
    _, _, beta_tot = msr_kin.delayed_neutron_set(fuel_cycle)
    y0, bias = build_steady_state_msr(power_frac, flow_frac, fuel_cycle, eps_strip)
    rod = make_rod_step(t_step_s=5.0, delta_rho=control_pcm * 1e-5)
    t_eval = np.linspace(0.0, 120.0, 600)
    sol = run_msr_short(
        (0.0, 120.0), y0, rho_ext_func=rod, rho_bias=bias,
        f_flow=flow_frac, fuel_cycle=fuel_cycle, eps_strip=eps_strip, t_eval=t_eval,
    )
    return _MsrTransientRun(
        fuel_cycle=fuel_cycle,
        beta_pcm=beta_eff * 1e5,
        beta_tot_pcm=beta_tot * 1e5,
        circ_loss=circ_loss,
        sol=sol,
        n=sol.y[cfg.MSR_IDX_N],
        T_fuel=sol.y[cfg.MSR_IDX_TFUEL],
        T_graph=sol.y[cfg.MSR_IDX_TGRAPH],
        T_hx=sol.y[cfg.MSR_IDX_THX],
        C_core_tot=sol.y[cfg.MSR_IDX_CC].sum(axis=0),
        C_loop_tot=sol.y[cfg.MSR_IDX_CL].sum(axis=0),
        comps=reactivity_components(sol, rho_ext_func=rod, rho_bias=bias),
    )


def _step_blurb(control_pcm: float, stepped: str, steady: str) -> str:
    """Blurb key for whichever thing the reactor is actually doing."""
    return stepped if abs(control_pcm) >= _CONTROL_STEP_EPS_PCM else steady


def msr_core_heat_rise_C(*, power_frac: float, flow_frac: float) -> float | None:
    """
    Core salt ΔT [°C] using actual flow [M-8].

    Project envelope: flow ≥ ``MSR_HEAT_RISE_FLOW_MIN`` (20%) and power > 0.
    Outside envelope → ``None`` (caller shows N/A / banner). Zero power → 0.0.
    """
    from physics.pwr_domain import MSR_HEAT_RISE_FLOW_MIN

    pf = float(power_frac)
    ff = float(flow_frac)
    if pf <= 0.0:
        return 0.0
    if ff < float(MSR_HEAT_RISE_FLOW_MIN):
        return None
    mdot = ff * float(cfg.MDOT_SALT_MSR)
    return pf * float(cfg.P_RATED_MSR_TH) / (mdot * float(cfg.CP_SALT_MSR))


def msr_heat_rise_banner(*, power_frac: float, flow_frac: float) -> str | None:
    """Banner when heat-rise is outside the MSR low-flow project envelope."""
    from physics.pwr_domain import MSR_HEAT_RISE_FLOW_MIN

    if float(power_frac) <= 0.0:
        return None
    if float(flow_frac) < float(MSR_HEAT_RISE_FLOW_MIN):
        return (
            f"**MSR heat rise outside project envelope.** Flow "
            f"{float(flow_frac) * 100:.1f}% < {MSR_HEAT_RISE_FLOW_MIN * 100:.0f}% — "
            "ΔT is not shown as an ordinary KPI (would be thousands of °C at "
            "near-zero flow). Raise salt flow or set power to 0%."
        )
    return None


def _shared_transient_kpi_cards(
    *,
    power_frac: float,
    eta_thermal: float,
    flow_frac: float = 1.0,
) -> list[KPICard]:
    """KPI cards identical for both fuel cycles at the same operating point."""
    from ui.kpi_card import CardKind, make_electrical_power_card, make_informational_card

    p_th = cfg.P_RATED_MSR_TH * power_frac
    p_e_mwe = msr_eff.net_electric_power(p_th, eta_thermal) / 1e6
    # Decision 4 — rated electric at η is independent of current power_frac.
    p_e_rated_mwe = (cfg.P_RATED_MSR_TH / 1e6) * eta_thermal
    dT_core = msr_core_heat_rise_C(power_frac=power_frac, flow_frac=flow_frac)
    cards: list[KPICard] = [
        KPICard(
            "Thermal power", p_th / 1e6, "MW",
            limit=cfg.P_RATED_MSR_TH / 1e6 * 1.2,
            warning_threshold=cfg.P_RATED_MSR_TH / 1e6 * 1.1,
            direction="lower_is_safer",
            description=(
                "Fission power in the salt [M-8] · illustrative project envelope "
                "110/120% of rated (not a plant trip setpoint)"
            ),
            display_max=cfg.P_RATED_MSR_TH / 1e6 * 1.3,
            kind=CardKind.PERFORMANCE,
            limit_display=cfg.P_RATED_MSR_TH / 1e6,
            limit_display_label="rated",
        ),
        make_electrical_power_card(
            p_e_mwe,
            nameplate_mwe=p_e_rated_mwe,
            eta_thermal=eta_thermal,
            label="Net electric",
            rated_label="rated at η",
            description=(
                "Thermal power × your power-cycle efficiency (hypothetical) [M-15] · "
                f"rated electric at this η is {p_e_rated_mwe:.3f} MWe (independent of power_frac)"
            ),
            display_max=electric_power_display_max_mwe(cfg.P_RATED_MSR_TH),
            help_key=None,
        ),
    ]
    if dT_core is None:
        cards.append(
            make_informational_card(
                "Core heat rise",
                0.0,
                "°C",
                (
                    "N/A — salt flow outside project envelope (≥20% of rated) "
                    "[M-8]. ODE time base is the short-scale MSR solve; "
                    "samarium is frozen in this twin."
                ),
                display_max=70.0,
                show_margin_bar=False,
                value_override="N/A",
            )
        )
    else:
        cards.append(
            KPICard(
                "Core heat rise", dT_core, "°C", limit=60.0, warning_threshold=45.0,
                direction="lower_is_safer",
                description=(
                    f"Salt ΔT = P / (ṁ·cp) at {float(flow_frac) * 100:.0f}% flow [M-8] · "
                    "illustrative project band · short-scale ODE; Sm frozen"
                ),
                display_max=70.0,
                kind=CardKind.PERFORMANCE,
                limit_display_label="design target",
            )
        )
    return cards


def _circulating_fuel_cards(run: _MsrTransientRun, *, compare: bool) -> list[KPICard]:
    """Delayed-neutron-in-core and lost-to-loop KPI cards — single source for both views."""
    tag = _CYCLE_META[run.fuel_cycle]["short"]
    beta_label = f"Delayed n · {tag}" if compare else "Delayed n in core"
    circ_label = f"Loop loss · {tag}" if compare else "Loop loss"
    circ_desc = (
        "Delayed neutrons that decay in the external salt loop [M-4]" if compare
        else "Delayed neutrons that leave the core and decay in the loop [M-4]"
    )
    from ui.kpi_card import CardKind

    cards = [
        KPICard(
            beta_label, run.beta_pcm, "pcm",
            limit=0.20 * run.beta_tot_pcm,
            warning_threshold=0.35 * run.beta_tot_pcm,
            direction="higher_is_safer",
            description=(
                f"In-core delayed-neutron worth [M-4] · no-flow baseline "
                f"{run.beta_tot_pcm:.0f} pcm — illustrative floor (project band), not a plant trip"
            ),
            display_max=run.beta_tot_pcm * 1.05,
            limit_display=0.20 * run.beta_tot_pcm,
            limit_display_label="min",
            kind=CardKind.PERFORMANCE,
        ),
        KPICard(
            circ_label, run.circ_loss, "pcm",
            limit=400.0, warning_threshold=300.0,
            direction="lower_is_safer",
            description=(
                f"{circ_desc} · illustrative project band 300/400 pcm (not a plant trip)"
            ),
            display_max=450.0,
            kind=CardKind.PERFORMANCE,
            limit_display_label="design target",
        ),
    ]
    sol = getattr(run, "sol", None)
    # Phase E: show Xenon worth in Compare as well (banner must not point at absent cards).
    if sol is not None and getattr(sol, "y", None) is not None:
        xe = float(sol.y[cfg.MSR_IDX_XE, -1])
        rho_xe_pcm = float(msr_xe.xenon_reactivity(xe)) * 1e5
        xe_label = f"Xenon worth · {tag}" if compare else "Xenon worth"
        cards.append(
            KPICard(
                xe_label,
                rho_xe_pcm,
                "pcm",
                limit=-3000.0,
                warning_threshold=-2000.0,
                direction="higher_is_safer",
                description=(
                    "Xe-135 reactivity at the transient end-state [M-9] — moves with the "
                    "off-gas xenon-removal toggle (strip on → less poison); "
                    "−2000/−3000 pcm are illustrative project bands"
                ),
                display_min=-3500.0,
                display_max=0.0,
                kind=CardKind.PERFORMANCE,
                limit_display_label="project envelope",
            )
        )
    return cards


def _cycle_transient_kpi_cards(run: _MsrTransientRun) -> list[KPICard]:
    """Fuel-cycle-specific circulating-fuel KPI cards (Compare-Both view)."""
    return _circulating_fuel_cards(run, compare=True)


def _single_transient_kpi_cards(
    run: _MsrTransientRun,
    *,
    eta_thermal: float,
    power_frac: float,
    flow_frac: float = 1.0,
) -> list[KPICard]:
    """Full transient KPI strip for a single selected fuel cycle."""
    shared = _shared_transient_kpi_cards(
        power_frac=power_frac, eta_thermal=eta_thermal, flow_frac=flow_frac,
    )
    return shared + _circulating_fuel_cards(run, compare=False)


def msr_effective_power_pct(
    power_pct: float,
    low_pct: float,
    schedule: str,
    load_following: bool,
) -> float:
    """
    Sustained-equivalent power [% rated]. [M-22j]

    Thin wrapper over physics.msr.load_follow so callers never import physics
    directly (CLAUDE.md §9). Retained for API stability; Phase 6 UI no longer
    exposes load-following controls.
    """
    return 100.0 * msr_lf.effective_power_frac(
        float(power_pct) / 100.0, float(low_pct) / 100.0, schedule, load_following,
    )


def msr_daily_average_pct(power_pct: float, low_pct: float) -> float:
    """Energy-average power [% rated] over one 12-3-6-3 manoeuvre day. [M-22j]"""
    return 100.0 * msr_lf.daily_average_frac(
        float(power_pct) / 100.0, float(low_pct) / 100.0,
    )


def _base_fig(title: str, xlab: str, ylab: str, height: int = 300) -> go.Figure:
    fig = go.Figure()
    fig.update_layout(xaxis_title=xlab, yaxis_title=ylab)
    fig = apply_plotly_theme(fig, height=height)
    # Phase E: larger bottom margin + lower legend to reduce overlap with axes.
    fig.update_layout(
        title=dict(text=title, y=0.98, yanchor="top", pad=dict(b=8)),
        margin=dict(t=56, b=110),
        legend=dict(
            bgcolor="rgba(0,0,0,0)",
            font=dict(color=_C["muted"], size=10),
            orientation="h",
            yanchor="top",
            y=-0.38,
            xanchor="left",
            x=0.0,
        ),
    )
    return fig


def _beta_flow_figure(f_now: float, fuel_cycles: list[str]) -> go.Figure:
    compare = len(fuel_cycles) > 1
    title = "Delayed neutrons available vs salt flow"
    if compare:
        title += " — both cycles"
    fig = _base_fig(title, "Salt flow [fraction of rated]", "Delayed neutrons in core [pcm]")
    flows = np.linspace(0.0, 2.0, 80)
    y_max = 0.0
    for fc in fuel_cycles:
        meta = _CYCLE_META[fc]
        beta_eff = np.array([msr_kin.beta_effective(f, fc) * 1e5 for f in flows])
        _, _, beta_tot = msr_kin.delayed_neutron_set(fc)
        y_max = max(y_max, float(beta_tot * 1e5), float(np.max(beta_eff)))
        fig.add_hline(
            y=beta_tot * 1e5,
            line_dash="dot",
            line_color=meta["color"],
            annotation_text=f"No-flow baseline · {meta['short']}",
            annotation_font_size=9,
        )
        fig.add_trace(go.Scatter(
            x=flows, y=beta_eff, mode="lines",
            line=dict(color=meta["color"], width=2.5),
            name=meta["label"],
        ))
        fig.add_trace(go.Scatter(
            x=[f_now], y=[msr_kin.beta_effective(f_now, fc) * 1e5],
            mode="markers",
            marker=dict(color=meta["color"], size=10, line=dict(width=1, color="#fff")),
            name=f"{meta['short']} at current flow",
            showlegend=compare,
        ))
    # Compare: pin y-range so the thorium curve (~264 pcm) stays visible under uranium (~650).
    if compare and y_max > 0.0:
        fig.update_yaxes(range=[0.0, y_max * 1.12])
    return fig


def _precursor_figure(
    t: np.ndarray,
    runs: dict[str, _MsrTransientRun],
    *,
    in_core_only: bool,
) -> go.Figure:
    compare = len(runs) > 1
    fig = _base_fig("Delayed-neutron inventory", "Time [s]", "Precursor amount [–]")
    for fc, run in runs.items():
        meta = _CYCLE_META[fc]
        fig.add_trace(go.Scatter(
            x=t, y=run.C_core_tot, mode="lines",
            line=dict(color=meta["color"], width=2.5),
            name=f"In the core · {meta['short']}",
        ))
        if not in_core_only and not compare:
            fig.add_trace(go.Scatter(
                x=t, y=run.C_loop_tot, mode="lines",
                line=dict(color=_C["orange"], width=2.0),
                name="In the external loop (lost)",
            ))
        elif compare:
            fig.add_trace(go.Scatter(
                x=t, y=run.C_loop_tot, mode="lines",
                line=dict(color=meta["color"], width=1.5, dash="dash"),
                name=f"In the external loop · {meta['short']}",
            ))
    return fig


def _y_range_minspan(arr: np.ndarray, *, floor: float, pad: float = 0.08) -> list[float]:
    """Y-axis limits with a minimum span so flat traces are not over-magnified."""
    lo, hi = float(np.min(arr)), float(np.max(arr))
    span = hi - lo
    if span < floor:
        center = 0.5 * (lo + hi)
        return [max(0.0, center - floor / 2.0), center + floor / 2.0]
    return [lo - pad * span, hi + pad * span]


def _power_figure(
    t: np.ndarray,
    runs: dict[str, _MsrTransientRun],
    *,
    control_pcm: float = 0.0,
) -> go.Figure:
    compare = len(runs) > 1
    title = (
        "Reactor power (steady hold)"
        if abs(control_pcm) < 1.0
        else "Reactor power (self-limiting)"
    )
    if compare:
        title += " — both cycles"
    fig = _base_fig(title, "Time [s]", "Power [fraction of rated]")
    y_all: list[np.ndarray] = []
    for fc, run in runs.items():
        meta = _CYCLE_META[fc]
        y_all.append(run.n)
        fig.add_trace(go.Scatter(
            x=t, y=run.n, mode="lines",
            line=dict(color=meta["color"], width=2.5),
            name=meta["label"],
        ))
    stacked = np.concatenate(y_all)
    fig.update_yaxes(range=_y_range_minspan(stacked, floor=0.12), tickformat=".3f")
    if abs(control_pcm) >= 1.0:
        from ui.theme import add_event_marker
        add_event_marker(fig, 5.0, f"{control_pcm:+.0f} pcm step")
    return fig


def _temperature_figure(
    t: np.ndarray,
    runs: dict[str, _MsrTransientRun],
    *,
    compare_mode: bool,
) -> go.Figure:
    if compare_mode:
        fig = _base_fig("Fuel salt temperature — both cycles", "Time [s]", "Temperature [°C]")
        y_all: list[np.ndarray] = []
        for fc, run in runs.items():
            meta = _CYCLE_META[fc]
            y_all.append(run.T_fuel)
            fig.add_trace(go.Scatter(
                x=t, y=run.T_fuel, mode="lines",
                line=dict(color=meta["color"], width=2.5),
                name=f"Fuel salt · {meta['short']}",
            ))
        stacked = np.concatenate(y_all)
        fig.update_yaxes(range=_y_range_minspan(stacked, floor=8.0), tickformat=".1f")
        return fig

    run = next(iter(runs.values()))
    fig = _base_fig("Temperatures", "Time [s]", "Temperature [°C]")
    fig.add_trace(go.Scatter(
        x=t, y=run.T_fuel, mode="lines", line=dict(color=_C["orange"], width=2.5),
        name="Fuel salt (core)",
    ))
    fig.add_trace(go.Scatter(
        x=t, y=run.T_graph, mode="lines", line=dict(color=_C["cyan"], width=2),
        name="Graphite moderator",
    ))
    fig.add_trace(go.Scatter(
        x=t, y=run.T_hx, mode="lines", line=dict(color=_C["green"], width=2),
        name="Heat-exchanger salt",
    ))
    return fig


def _reactivity_figure(
    t: np.ndarray,
    runs: dict[str, _MsrTransientRun],
    *,
    net_only: bool,
) -> go.Figure:
    compare = len(runs) > 1
    if net_only:
        title = "Net reactivity — both cycles" if compare else "What drives reactivity"
        ylab = "Net reactivity [pcm]"
    else:
        title = "What drives reactivity"
        ylab = "Reactivity [pcm]"
    fig = _base_fig(title, "Time [s]", ylab, height=300)
    if net_only:
        # Net + Δβ_circ on the primary axis (∼±few×100 pcm). Xenon (∼−2500 pcm)
        # would squash those — put it on a secondary axis so +204/+96 stay readable.
        for fc, run in runs.items():
            meta = _CYCLE_META[fc]
            fig.add_trace(go.Scatter(
                x=t, y=run.comps["total"], mode="lines",
                line=dict(color=meta["color"], width=2.5),
                name=f"Net · {meta['short']}",
            ))
            fig.add_trace(go.Scatter(
                x=t, y=run.comps["xenon"], mode="lines",
                line=dict(color=meta["color"], width=1.4, dash="dot"),
                name=f"Xenon · {meta['short']}",
                yaxis="y2",
            ))
        # Per-cycle Δβ_circ critical hlines (circulation offset) on the net axis.
        for fc, run in runs.items():
            meta = _CYCLE_META[fc]
            dbeta_circ_pcm = float(run.circ_loss)
            fig.add_hline(
                y=dbeta_circ_pcm,
                line=dict(color=meta["color"], width=1.5, dash="dash"),
                annotation_text=(
                    f"Δβ_circ = {dbeta_circ_pcm:+.0f} pcm (critical) · {meta['short']}"
                ),
                annotation_position="top left",
                annotation_font=dict(color=meta["color"], size=10),
            )
        # Autoscale the net axis around net + Δβ (not xenon).
        net_vals = []
        xe_vals = []
        for run in runs.values():
            net_vals.extend(float(v) for v in run.comps["total"])
            net_vals.append(float(run.circ_loss))
            xe_vals.extend(float(v) for v in run.comps["xenon"])
        if net_vals:
            lo, hi = min(net_vals), max(net_vals)
            pad = max(20.0, 0.15 * (hi - lo if hi > lo else 100.0))
            # Xenon secondary: minimum span so ~0.5 pcm drift is not magnified.
            xe_lo, xe_hi = (min(xe_vals), max(xe_vals)) if xe_vals else (-100.0, 0.0)
            if (xe_hi - xe_lo) < 100.0:
                mid = 0.5 * (xe_lo + xe_hi)
                xe_lo, xe_hi = mid - 50.0, mid + 50.0
            xe_pad = max(20.0, 0.05 * (xe_hi - xe_lo))
            fig.update_layout(
                yaxis=dict(title="Net / Δβ_circ [pcm]", range=[lo - pad, hi + pad]),
                yaxis2=dict(
                    title="Xenon [pcm]",
                    overlaying="y",
                    side="right",
                    showgrid=False,
                    range=[xe_lo - xe_pad, xe_hi + xe_pad],
                ),
            )
        return fig

    run = next(iter(runs.values()))
    # Primary: net + thermal feedbacks + Δβ_circ (∼±few×100 pcm).
    # Secondary: calibrated criticality plug (~+2700 pcm off-gas-off) AND xenon
    # (~−2500 pcm) — either would squash net/Δβ if left on the primary axis.
    palette = {
        "external": _C["text"], "fuel": _C["orange"], "graphite": _C["cyan"],
        "xenon": _C["green"], "bias": "#9b59b6", "total": "#e74c3c",
    }
    labels = {
        "external": "Control rod", "fuel": "Fuel salt (fast feedback)",
        "graphite": "Graphite (slower feedback)", "xenon": "Xenon poison",
        "bias": "Calibrated criticality plug", "total": "Net",
    }
    for key in ("external", "fuel", "graphite", "total"):
        width = 3 if key == "total" else 1.8
        fig.add_trace(go.Scatter(
            x=t, y=run.comps[key], mode="lines",
            line=dict(color=palette[key], width=width), name=labels[key],
        ))
    fig.add_trace(go.Scatter(
        x=t, y=run.comps["bias"], mode="lines",
        line=dict(color=palette["bias"], width=1.6, dash="dot"),
        name=labels["bias"],
        yaxis="y2",
    ))
    fig.add_trace(go.Scatter(
        x=t, y=run.comps["xenon"], mode="lines",
        line=dict(color=palette["xenon"], width=1.8, dash="dot"),
        name=labels["xenon"],
        yaxis="y2",
    ))
    # Mark Δβ_circ critical level (circulation offset; ≈ +204 pcm at rated U-235 flow).
    dbeta_circ_pcm = float(run.circ_loss)
    fig.add_hline(
        y=dbeta_circ_pcm,
        line=dict(color="#f3a033", width=1.5, dash="dash"),
        annotation_text=f"Δβ_circ = {dbeta_circ_pcm:+.0f} pcm (critical)",
        annotation_position="top left",
        annotation_font=dict(color="#f3a033", size=10),
    )
    net_vals = [float(v) for v in run.comps["total"]] + [
        float(v) for key in ("external", "fuel", "graphite") for v in run.comps[key]
    ] + [dbeta_circ_pcm]
    lo, hi = min(net_vals), max(net_vals)
    pad = max(20.0, 0.15 * (hi - lo if hi > lo else 100.0))
    # Secondary axis: plug + xenon. Minimum span so a ~0.5 pcm xenon drift is not magnified.
    sec_vals = [float(v) for v in run.comps["bias"]] + [
        float(v) for v in run.comps["xenon"]
    ]
    sec_lo, sec_hi = min(sec_vals), max(sec_vals)
    sec_span = sec_hi - sec_lo
    min_sec_span = 100.0  # pcm — do not autoscale a sub-pcm xenon wiggle to full height
    if sec_span < min_sec_span:
        mid = 0.5 * (sec_lo + sec_hi)
        sec_lo, sec_hi = mid - 0.5 * min_sec_span, mid + 0.5 * min_sec_span
    sec_pad = max(20.0, 0.05 * (sec_hi - sec_lo))
    fig.update_layout(
        yaxis=dict(title="Net / feedbacks / Δβ_circ [pcm]", range=[lo - pad, hi + pad]),
        yaxis2=dict(
            title="Plug / Xenon [pcm]",
            overlaying="y",
            side="right",
            showgrid=False,
            range=[sec_lo - sec_pad, sec_hi + sec_pad],
        ),
    )
    return fig


def render_msr_transient(inputs: dict[str, Any]) -> None:
    """
    Short-scale MSR dashboard: flow ↔ β_eff ↔ power trio, β_eff-vs-flow chart,
    off-gas, both fuel cycles, and the self-limiting transient. Spec [M-1]..[M-9].
    """
    power_frac = inputs["power_pct"] / 100.0
    flow_frac_cmd = float(inputs["flow_pct"]) / 100.0
    # ODE keeps a tiny floor so τ does not diverge; heat-rise KPI uses commanded flow.
    flow_frac = max(cfg.FLOW_FRACTION_MIN, flow_frac_cmd)
    control_pcm = float(inputs["control_pcm"])
    eps_strip = 1.0 if inputs["offgas_on"] else 0.0
    eta_thermal = inputs["eta_thermal"]
    compare = bool(inputs.get("compare_cycles", False))

    _hr_banner = msr_heat_rise_banner(power_frac=power_frac, flow_frac=flow_frac_cmd)
    if _hr_banner:
        st.warning(_hr_banner)
    st.caption(
        "MSR short-scale ODE time base **0–120 s** · samarium frozen in this twin · "
        "core heat-rise uses actual commanded flow (project envelope ≥20%)."
    )

    if inputs.get("demo_flash") and abs(control_pcm) >= _CONTROL_STEP_EPS_PCM:
        st.success(
            f"**Self-regulation demo:** +{control_pcm:.0f} pcm rod step applied at t = 5 s. "
            "Watch the power chart settle under fuel-salt temperature feedback — "
            "no operator trim required."
        )
    elif not inputs.get("offgas_on", True):
        if compare:
            st.info(
                "Off-gas xenon removal is **off** — xenon builds like a PWR. "
                "Compare the per-cycle **Xenon worth** cards and the xenon traces "
                "on the reactivity chart with stripping on."
            )
        else:
            st.info(
                "Off-gas xenon removal is **off** — xenon builds like a PWR. "
                "Compare the **Xenon worth** card (and the xenon trace below) with stripping on."
            )

    if compare:
        runs = {
            fc: _run_msr_transient(
                power_frac=power_frac,
                flow_frac=flow_frac,
                control_pcm=control_pcm,
                fuel_cycle=fc,
                eps_strip=eps_strip,
            )
            for fc in _ALL_FUEL_CYCLES
        }
        render_chart_title("Operating snapshot", "msr_transient_kpi_strip")
        render_kpi_grid(
            _shared_transient_kpi_cards(
                power_frac=power_frac, eta_thermal=eta_thermal, flow_frac=flow_frac_cmd,
            ),
            cols_desktop=3,
        )
        compare_cards: list[KPICard] = []
        for fc in _ALL_FUEL_CYCLES:
            compare_cards.extend(_cycle_transient_kpi_cards(runs[fc]))
        render_kpi_grid(compare_cards, cols_desktop=4)

        cycles = list(_ALL_FUEL_CYCLES)
        # Phase 6.1 — circulating-fuel trio chart stays above the fold (not in a drawer).
        render_chart_title("How salt flow affects control", "msr_circulating_fuel_section")
        col1, col2 = st.columns(2)
        with col1:
            render_chart_title("Delayed neutrons vs salt flow", "msr_beta_flow_chart")
            render_plotly_chart(_beta_flow_figure(flow_frac, cycles), use_container_width=True)
        with col2:
            render_chart_title("Delayed-neutron inventory", "msr_precursor_chart")
            render_plotly_chart(
                _precursor_figure(runs[cycles[0]].sol.t, runs, in_core_only=False),
                use_container_width=True,
            )

        render_chart_title(
            "Self-regulating transient",
            _step_blurb(
                control_pcm, "msr_self_limiting_section", "msr_self_limiting_section_steady",
            ),
        )
        col3, col4 = st.columns(2)
        with col3:
            render_chart_title(
                "Reactor power",
                _step_blurb(control_pcm, "msr_power_chart", "msr_power_chart_steady"),
            )
            render_plotly_chart(
                _power_figure(runs[cycles[0]].sol.t, runs, control_pcm=control_pcm),
                use_container_width=True,
            )
        with col4:
            render_chart_title("Fuel salt temperature", "msr_temperature_chart")
            render_plotly_chart(
                _temperature_figure(runs[cycles[0]].sol.t, runs, compare_mode=True),
                use_container_width=True,
            )
        render_chart_title("Net reactivity balance", "msr_reactivity_chart")
        render_plotly_chart(
            _reactivity_figure(runs[cycles[0]].sol.t, runs, net_only=True),
            use_container_width=True,
        )
        return

    fuel_cycle = inputs["fuel_cycle"]
    run = _run_msr_transient(
        power_frac=power_frac,
        flow_frac=flow_frac,
        control_pcm=control_pcm,
        fuel_cycle=fuel_cycle,
        eps_strip=eps_strip,
    )

    # 1) KPI trio — power + β_eff / circulation loss
    render_chart_title("Operating snapshot", "msr_transient_kpi_strip")
    render_kpi_grid(
        _single_transient_kpi_cards(
            run,
            eta_thermal=eta_thermal,
            power_frac=power_frac,
            flow_frac=flow_frac_cmd,
        ),
        cols_desktop=5,
    )

    # 2) Signature β_eff-vs-flow above the fold (Phase 6.1 — not buried in a drawer)
    render_chart_title("How salt flow affects control", "msr_circulating_fuel_section")
    col_a, col_b = st.columns(2)
    with col_a:
        render_chart_title("Delayed neutrons vs salt flow", "msr_beta_flow_chart")
        render_plotly_chart(
            _beta_flow_figure(flow_frac, [fuel_cycle]),
            use_container_width=True,
            key="msr_beta_flow",
        )
    with col_b:
        render_chart_title("Delayed-neutron inventory", "msr_precursor_chart")
        render_plotly_chart(
            _precursor_figure(run.sol.t, {fuel_cycle: run}, in_core_only=False),
            use_container_width=True,
            key="msr_precursors",
        )

    # 3) Hero power chart
    render_chart_title(
        "Self-regulating transient",
        _step_blurb(
            control_pcm, "msr_self_limiting_section", "msr_self_limiting_section_steady",
        ),
    )
    render_chart_title(
        "Reactor power",
        _step_blurb(control_pcm, "msr_power_chart", "msr_power_chart_steady"),
    )
    render_plotly_chart(
        _power_figure(run.sol.t, {fuel_cycle: run}, control_pcm=control_pcm),
        use_container_width=True,
        key="msr_hero_power",
    )

    # Phase E: open temperatures & reactivity when a control step / demo is active
    # so self-regulation is visible without relying on a collapsed expander.
    _expand_temps = (
        abs(control_pcm) >= _CONTROL_STEP_EPS_PCM or bool(inputs.get("demo_flash"))
    )
    with st.expander("Temperatures & reactivity", expanded=_expand_temps):
        render_chart_title("Temperatures", "msr_temperature_chart")
        render_plotly_chart(
            _temperature_figure(run.sol.t, {fuel_cycle: run}, compare_mode=False),
            use_container_width=True,
            key="msr_temps",
        )
        render_chart_title("Net reactivity balance", "msr_reactivity_chart")
        render_plotly_chart(
            _reactivity_figure(run.sol.t, {fuel_cycle: run}, net_only=False),
            use_container_width=True,
            key="msr_reactivity",
        )


