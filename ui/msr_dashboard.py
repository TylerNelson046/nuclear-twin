# ui/msr_dashboard.py — Molten Salt Reactor dashboard (Transient + years-of-operation).
# Data flow: UI → solvers/physics.msr only. Every plot is Plotly with unit-labeled axes.
# Governing spec: MSRSpec.md ([M-n]). Phase 6: teaching weight — long-scale depth trimmed.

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
from solvers.msr_long import run_msr_long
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
    make_informational_card,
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

# Round the sustained power to 5 % buckets for the cache key.
_LIFE_POWER_QUANTUM: float = 0.05

# Below this, a control-rod step is indistinguishable from no step at all.
_CONTROL_STEP_EPS_PCM: float = 1.0


# ─────────────────────────────────────────────────────────────────────────────
# Cached long-scale baseline — years-of-operation summary only (Phase 6.1)
# ─────────────────────────────────────────────────────────────────────────────

@st.cache_data(show_spinner=False)
def _msr_lifetime_baseline(fuel_cycle: str, power_frac: float = 1.0) -> dict[str, Any]:
    """30-yr long-scale run at a sustained power fraction (cached). Spec [M-11]..[M-19]."""
    return run_msr_long(
        years=float(cfg.MSR_LIFETIME_YEARS), n=power_frac, fuel_cycle_name=fuel_cycle,
    )


def _lifetime_run(fuel_cycle: str, power_frac: float) -> dict[str, Any]:
    """Cached long-scale run at the 5 %-quantised sustained power."""
    pf = round(
        round(float(np.clip(power_frac, 0.05, 1.0)) / _LIFE_POWER_QUANTUM)
        * _LIFE_POWER_QUANTUM,
        3,
    )
    return _msr_lifetime_baseline(fuel_cycle, pf)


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


def _lifetime_idx(lt: dict[str, Any], plant_year: float) -> int:
    """Nearest sample index for plant_year on the long-scale grid."""
    years = np.asarray(lt["years"], dtype=float)
    return int(np.argmin(np.abs(years - float(plant_year))))


def _cumulative_energy_twh_e(
    lt: dict[str, Any], plant_year: float, eta_thermal: float,
) -> float:
    """
    Cumulative NET ELECTRICAL energy through plant_year [TWh]. [M-11],[M-15]

    Exact: burnup energy (MWd) × 24 h/d × η_thermal → TWhₑ.
    """
    idx = _lifetime_idx(lt, plant_year)
    energy_mwd_th = float(lt["energy_th_MWd"][idx])
    return energy_mwd_th * 24.0 * float(eta_thermal) / 1e6


# ─────────────────────────────────────────────────────────────────────────────
# Transient run bundle
# ─────────────────────────────────────────────────────────────────────────────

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


def _shared_transient_kpi_cards(
    *,
    power_frac: float,
    eta_thermal: float,
) -> list[KPICard]:
    """KPI cards identical for both fuel cycles at the same operating point."""
    p_th = cfg.P_RATED_MSR_TH * power_frac
    p_e_mwe = msr_eff.net_electric_power(p_th, eta_thermal) / 1e6
    p_e_rated_mwe = (cfg.P_RATED_MSR_TH / 1e6) * eta_thermal * max(power_frac, 1e-6)
    dT_core = power_frac * cfg.P_RATED_MSR_TH / (cfg.MDOT_SALT_MSR * cfg.CP_SALT_MSR)
    return [
        KPICard(
            "Thermal power", p_th / 1e6, "MW",
            limit=cfg.P_RATED_MSR_TH / 1e6 * 1.2,
            warning_threshold=cfg.P_RATED_MSR_TH / 1e6 * 1.1,
            direction="lower_is_safer",
            description="Fission power in the salt [M-8]",
            display_max=cfg.P_RATED_MSR_TH / 1e6 * 1.3,
        ),
        KPICard(
            "Net electric", p_e_mwe, "MWe",
            limit=p_e_rated_mwe * 0.50,
            warning_threshold=p_e_rated_mwe * 0.85,
            direction="higher_is_safer",
            description="Thermal power × your power-cycle efficiency (hypothetical) [M-15]",
            display_max=electric_power_display_max_mwe(cfg.P_RATED_MSR_TH),
        ),
        KPICard(
            "Core heat rise", dT_core, "°C", limit=60.0, warning_threshold=45.0,
            direction="lower_is_safer",
            description="Salt temperature rise across the core (outlet − inlet) [M-8]",
            display_max=70.0,
        ),
    ]


def _circulating_fuel_cards(run: _MsrTransientRun, *, compare: bool) -> list[KPICard]:
    """Delayed-neutron-in-core and lost-to-loop KPI cards — single source for both views."""
    tag = _CYCLE_META[run.fuel_cycle]["short"]
    beta_label = f"Delayed neutrons · {tag}" if compare else "Delayed neutrons in core"
    circ_label = f"Lost outside core · {tag}" if compare else "Lost outside the core"
    circ_desc = (
        "Delayed neutrons that decay in the external salt loop [M-4]" if compare
        else "Delayed neutrons that leave the core and decay in the loop [M-4]"
    )
    return [
        KPICard(
            beta_label, run.beta_pcm, "pcm",
            limit=0.20 * run.beta_tot_pcm,
            warning_threshold=0.35 * run.beta_tot_pcm,
            direction="higher_is_safer",
            description=f"No-flow baseline {run.beta_tot_pcm:.0f} pcm [M-4]",
            display_max=run.beta_tot_pcm * 1.05,
        ),
        KPICard(
            circ_label, run.circ_loss, "pcm",
            limit=400.0, warning_threshold=300.0,
            direction="lower_is_safer",
            description=circ_desc,
            display_max=450.0,
        ),
    ]


def _cycle_transient_kpi_cards(run: _MsrTransientRun) -> list[KPICard]:
    """Fuel-cycle-specific circulating-fuel KPI cards (Compare-Both view)."""
    return _circulating_fuel_cards(run, compare=True)


def _single_transient_kpi_cards(
    run: _MsrTransientRun, *, eta_thermal: float, power_frac: float,
) -> list[KPICard]:
    """Full transient KPI strip for a single selected fuel cycle."""
    shared = _shared_transient_kpi_cards(power_frac=power_frac, eta_thermal=eta_thermal)
    return shared + _circulating_fuel_cards(run, compare=False)


# ─────────────────────────────────────────────────────────────────────────────
# Transient figures
# ─────────────────────────────────────────────────────────────────────────────

def _base_fig(title: str, xlab: str, ylab: str, height: int = 300) -> go.Figure:
    fig = go.Figure()
    fig.update_layout(xaxis_title=xlab, yaxis_title=ylab)
    fig = apply_plotly_theme(fig, height=height)
    fig.update_layout(
        title=dict(text=title, y=0.98, yanchor="top", pad=dict(b=14)),
        margin=dict(t=78),
        legend=dict(
            bgcolor="rgba(0,0,0,0)",
            font=dict(color=_C["muted"], size=10),
            orientation="h",
            yanchor="bottom",
            y=1.02,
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
    for fc in fuel_cycles:
        meta = _CYCLE_META[fc]
        beta_eff = np.array([msr_kin.beta_effective(f, fc) * 1e5 for f in flows])
        _, _, beta_tot = msr_kin.delayed_neutron_set(fc)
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
        for fc, run in runs.items():
            meta = _CYCLE_META[fc]
            fig.add_trace(go.Scatter(
                x=t, y=run.comps["total"], mode="lines",
                line=dict(color=meta["color"], width=2.5),
                name=f"Net · {meta['short']}",
            ))
        return fig

    run = next(iter(runs.values()))
    palette = {
        "external": _C["text"], "fuel": _C["orange"], "graphite": _C["cyan"],
        "xenon": _C["green"], "total": "#e74c3c",
    }
    labels = {
        "external": "Control rod", "fuel": "Fuel salt (fast feedback)",
        "graphite": "Graphite (slower feedback)", "xenon": "Xenon poison", "total": "Net",
    }
    for key in ("external", "fuel", "graphite", "xenon", "total"):
        width = 3 if key == "total" else 1.8
        fig.add_trace(go.Scatter(
            x=t, y=run.comps[key], mode="lines",
            line=dict(color=palette[key], width=width), name=labels[key],
        ))
    return fig


# ─────────────────────────────────────────────────────────────────────────────
# Transient view — Phase 6.1: trio + β_eff-vs-flow above the fold
# ─────────────────────────────────────────────────────────────────────────────

def render_msr_transient(inputs: dict[str, Any]) -> None:
    """
    Short-scale MSR dashboard: flow ↔ β_eff ↔ power trio, β_eff-vs-flow chart,
    off-gas, both fuel cycles, and the self-limiting transient. Spec [M-1]..[M-9].
    """
    power_frac = inputs["power_pct"] / 100.0
    flow_frac = max(cfg.FLOW_FRACTION_MIN, inputs["flow_pct"] / 100.0)
    control_pcm = float(inputs["control_pcm"])
    eps_strip = 1.0 if inputs["offgas_on"] else 0.0
    eta_thermal = inputs["eta_thermal"]
    compare = bool(inputs.get("compare_cycles", False))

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
            _shared_transient_kpi_cards(power_frac=power_frac, eta_thermal=eta_thermal),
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
        _single_transient_kpi_cards(run, eta_thermal=eta_thermal, power_frac=power_frac),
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

    with st.expander("Temperatures & reactivity", expanded=False):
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


# ─────────────────────────────────────────────────────────────────────────────
# Years-of-operation summary (Phase 6.1) — replaces deep lifetime / LF / graphite UI
# ─────────────────────────────────────────────────────────────────────────────

def _years_summary_cards(
    lt: dict[str, Any],
    plant_year: float,
    *,
    eta_thermal: float,
) -> list[KPICard]:
    """Compact years-of-operation KPIs: energy, CF, burnup — no aging strip."""
    idx = _lifetime_idx(lt, plant_year)
    total_twh = _cumulative_energy_twh_e(lt, plant_year, eta_thermal)
    eol_twh = _cumulative_energy_twh_e(lt, float(cfg.MSR_LIFETIME_YEARS), eta_thermal)
    cum_cf_pct = float(lt["capacity_factor"][idx]) * 100.0
    bu_gwd = float(lt["BU_effective"][idx]) / 1000.0
    n_repl = len(lt.get("graphite_replacements", []))
    return [
        make_informational_card(
            "Lifetime energy", total_twh, "TWhₑ",
            f"Cumulative through year {plant_year:.0f} — "
            f"{100.0 * total_twh / max(eol_twh, 1e-9):.0f}% of projected "
            f"{eol_twh:.2f} TWhₑ at EOL",
            display_max=max(eol_twh, 1e-6), help_key="msr_lifetime_energy",
        ),
        KPICard(
            "Average capacity factor", cum_cf_pct, "%",
            limit=70.0, warning_threshold=85.0, direction="higher_is_safer",
            description="Average capacity factor since startup",
            display_max=100.0, help_key="msr_cum_cf",
        ),
        make_informational_card(
            "Cumulative burnup", bu_gwd, "GWd/tU",
            f"{bu_gwd / (cfg.BU_EOC / 1000.0):.1f}× a PWR's {cfg.BU_EOC / 1000.0:.0f} GWd/tU "
            f"discharge — liquid fuel is never discharged [M-11]",
            display_max=max(bu_gwd * 1.2, 1.0), help_key="msr_burnup",
        ),
        make_informational_card(
            "Graphite replacements", float(n_repl), "",
            "Count of graphite-moderator replacements over the full projection "
            "(detail charts excised in Phase 6)",
            display_max=max(float(n_repl) + 1.0, 4.0),
        ),
    ]


def _breeding_ratio_at(lt: dict[str, Any], plant_year: float) -> float | None:
    """Thorium breeding ratio at plant_year, if the series exists."""
    if "breeding_ratio" not in lt:
        return None
    idx = _lifetime_idx(lt, plant_year)
    return float(lt["breeding_ratio"][idx])


def render_msr_lifetime(inputs: dict[str, Any], plant_year: float) -> None:
    """
    Years-of-operation summary — total energy and cycle comparison. Phase 6.1.

    Deep graphite / load-follow day / aging chart UI excised; physics solvers unchanged.
    """
    eta_thermal = float(inputs["eta_thermal"])
    power_frac = float(inputs.get("power_pct", 100.0)) / 100.0
    fuel_cycle = str(inputs["fuel_cycle"])

    render_chart_title(
        "Years of operation",
        "msr_lifetime_summary",
    )
    st.caption(
        "Simple lifetime energy summary at the sustained power you set. "
        "Graphite-replacement timelines and load-follow day views were trimmed in Phase 6 — "
        "the teaching focus is the circulating-fuel transient on the other tab."
    )

    lt = _lifetime_run(fuel_cycle, power_frac)
    render_kpi_grid(
        _years_summary_cards(lt, plant_year, eta_thermal=eta_thermal),
        cols_desktop=4,
    )

    br = _breeding_ratio_at(lt, plant_year)
    if fuel_cycle == cfg.MSR_FUEL_CYCLE_THORIUM and br is not None:
        st.metric("Breeding ratio", f"{br:.3f}", help="Thorium cycle [M-12] at selected year")

    # Cycle comparison — same sustained power, both fuel cycles
    render_chart_title("Fuel-cycle comparison", "msr_lifetime_summary")
    rows = []
    for fc in _ALL_FUEL_CYCLES:
        lt_fc = _lifetime_run(fc, power_frac)
        twh = _cumulative_energy_twh_e(lt_fc, plant_year, eta_thermal)
        twh_eol = _cumulative_energy_twh_e(
            lt_fc, float(cfg.MSR_LIFETIME_YEARS), eta_thermal,
        )
        idx = _lifetime_idx(lt_fc, plant_year)
        cf = float(lt_fc["capacity_factor"][idx]) * 100.0
        meta = _CYCLE_META[fc]
        br_fc = _breeding_ratio_at(lt_fc, plant_year)
        rows.append({
            "Cycle": meta["label"],
            f"Energy through yr {plant_year:.0f} [TWhₑ]": round(twh, 3),
            "Projected EOL [TWhₑ]": round(twh_eol, 3),
            "Avg CF [%]": round(cf, 1),
            "Breeding ratio": "—" if br_fc is None else f"{br_fc:.3f}",
        })
    st.dataframe(rows, use_container_width=True, hide_index=True)
