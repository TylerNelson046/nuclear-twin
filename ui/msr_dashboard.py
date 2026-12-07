# ui/msr_dashboard.py — Molten Salt Reactor dashboard (Transient + Lifetime). No physics here.
# Data flow: UI → solvers/physics.msr only. Every plot is Plotly with unit-labeled axes.
# Governing spec: MSRSpec.md ([M-n]).

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import plotly.graph_objects as go
import streamlit as st

import config as cfg
from physics.msr import kinetics as msr_kin
from physics.msr import efficiency as msr_eff
from physics.msr import load_follow as msr_lf
from physics.msr.materials import vessel_dbtt_shift
from solvers.msr_short import (
    build_steady_state_msr,
    make_rod_step,
    reactivity_components,
    run_msr_short,
)
from solvers.msr_long import run_msr_long
from ui.info_blurbs import render_chart_title
from ui.kpi_card import (
    KPICard,
    StatusLevel,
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


# ─────────────────────────────────────────────────────────────────────────────
# Cached long-scale baseline (30-yr) — computed once per fuel cycle
# ─────────────────────────────────────────────────────────────────────────────

# Round the sustained power to 5 % buckets for the cache key, so nudging the slider only
# re-solves the ~1 s long-scale run when it lands in a new bucket (mirrors the PWR's
# _LIFE_POWER_QUANTUM).
_LIFE_POWER_QUANTUM: float = 0.05


@st.cache_data(show_spinner=False)
def _msr_lifetime_baseline(fuel_cycle: str, power_frac: float = 1.0) -> dict[str, Any]:
    """
    30-yr long-scale run at a sustained power fraction (cached). Spec [M-11]..[M-19].

    Under load following ``power_frac`` is the weekly-average demand [M-22j], so burnup,
    graphite/vessel fluence, availability and capacity all reflect the manoeuvre.
    """
    return run_msr_long(years=float(cfg.MSR_LIFETIME_YEARS), n=power_frac, fuel_cycle_name=fuel_cycle)


def _lifetime_run(fuel_cycle: str, power_frac: float) -> dict[str, Any]:
    """Cached long-scale run at the 5 %-quantised sustained power. [M-22j]"""
    pf = round(round(float(np.clip(power_frac, 0.05, 1.0)) / _LIFE_POWER_QUANTUM) * _LIFE_POWER_QUANTUM, 3)
    return _msr_lifetime_baseline(fuel_cycle, pf)


def msr_effective_power_pct(
    power_pct: float,
    low_pct: float,
    schedule: str,
    load_following: bool,
) -> float:
    """
    Sustained-equivalent power [% rated] driving the life projection. [M-22j]

    Thin UI-layer wrapper over physics.msr.load_follow so app.py never imports physics
    directly (CLAUDE.md §9). Mirrors the PWR's ui.lifetime.lf_effective_power_pct.
    """
    return 100.0 * msr_lf.effective_power_frac(
        float(power_pct) / 100.0, float(low_pct) / 100.0, schedule, load_following,
    )


def msr_daily_average_pct(power_pct: float, low_pct: float) -> float:
    """Energy-average power [% rated] over one 12-3-6-3 manoeuvre day. [M-22j]"""
    return 100.0 * msr_lf.daily_average_frac(float(power_pct) / 100.0, float(low_pct) / 100.0)


def _lifetime_effective_pf(inputs: dict[str, Any]) -> tuple[float, bool]:
    """
    Sustained-equivalent power fraction for the life projection, and the LF flag. [M-22j]

    Single source shared by the KPI strip, every chart, and the banner, so they cannot
    drift apart. Returns the weekly average when load following, else the flat power.
    """
    load_following = bool(inputs.get("load_following", False))
    pf = msr_lf.effective_power_frac(
        float(inputs.get("power_pct", 100.0)) / 100.0,
        float(inputs.get("lf_low_pct", cfg.LF_P_LOW_DEFAULT_PCT)) / 100.0,
        str(inputs.get("lf_schedule", cfg.LF_SCHEDULE_WEEKDAY)),
        load_following,
    )
    return pf, load_following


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


# Below this, a control-rod step is indistinguishable from no step at all (the slider's own
# granularity is 10 pcm), so the transient section describes a reactor holding steady instead.
_CONTROL_STEP_EPS_PCM: float = 1.0


def _step_blurb(control_pcm: float, stepped: str, steady: str) -> str:
    """
    Blurb key for whichever thing the reactor is actually doing.

    The control-rod step defaults to MSR_DEFAULT_CONTROL_PCM = 0 — an undisturbed plant at
    rated power — so the copy must not promise an excursion the user has not asked for yet.
    """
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
    """
    Delayed-neutron-in-core and lost-to-loop KPI cards — the SINGLE source of these two
    tiles for BOTH the single-cycle and Compare-Both transient views.

    Both values are read straight from `run.beta_pcm` / `run.circ_loss`, populated once in
    `_run_msr_transient` from `msr_kin.beta_effective` / `msr_kin.circulation_loss_pcm` [M-4].
    Routing both views through this one builder guarantees the tiles can never diverge from
    each other or from the delayed-neutrons-vs-flow graph (which also calls `beta_effective`).
    Only the labels differ between views; the numbers are identical for identical inputs.
    """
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


def _single_transient_kpi_cards(run: _MsrTransientRun, *, eta_thermal: float, power_frac: float) -> list[KPICard]:
    """Full transient KPI strip for a single selected fuel cycle."""
    shared = _shared_transient_kpi_cards(power_frac=power_frac, eta_thermal=eta_thermal)
    return shared + _circulating_fuel_cards(run, compare=False)


# ─────────────────────────────────────────────────────────────────────────────
# Transient view
# ─────────────────────────────────────────────────────────────────────────────

def render_msr_transient(inputs: dict[str, Any]) -> None:
    """
    Short-scale MSR dashboard: KPIs, the signature β_eff-vs-flow curve, a self-limiting
    transient, and the reactivity / precursor-drift breakdown. Spec [M-1]..[M-9].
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

    render_chart_title("Operating snapshot", "msr_transient_kpi_strip")
    render_kpi_grid(
        _single_transient_kpi_cards(run, eta_thermal=eta_thermal, power_frac=power_frac),
        cols_desktop=5,
    )

    # Phase 5.4 — hero power chart full width; secondary charts in drawers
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

    with st.expander("How salt flow affects control", expanded=False):
        render_chart_title("Delayed neutrons vs salt flow", "msr_beta_flow_chart")
        render_plotly_chart(
            _beta_flow_figure(flow_frac, [fuel_cycle]),
            use_container_width=True,
            key="msr_beta_flow",
        )
        render_chart_title("Delayed-neutron inventory", "msr_precursor_chart")
        render_plotly_chart(
            _precursor_figure(run.sol.t, {fuel_cycle: run}, in_core_only=False),
            use_container_width=True,
            key="msr_precursors",
        )


# ─────────────────────────────────────────────────────────────────────────────
# Lifetime view
# ─────────────────────────────────────────────────────────────────────────────

def _lifetime_idx(lt: dict[str, Any], plant_year: float) -> int:
    """Grid index for the plant-year snapshot."""
    yrs = lt["years"]
    return int(np.clip(np.searchsorted(yrs, plant_year), 0, len(yrs) - 1))


def _operating_point_cards(
    lt: dict[str, Any],
    *,
    eta_thermal: float,
    peak_pf: float,
    flow_frac: float,
) -> list[KPICard]:
    """
    Operating-point KPIs at the lifetime settings: electrical output and freeze margin.

    Both are fuel-agnostic (they depend only on power / flow / η), so they live alongside
    the aging block and stay valid in the Compare-Both view.

    Freeze margin [M-22f] is evaluated at the PEAK power the plant actually reaches — not
    the weekly average — because the cold leg is coldest where the core ΔT is widest, so
    peak power is the binding case. Under load following the weekly average would understate
    the constraint.

    Args:
        lt:          long-scale run (supplies the sustained power fraction)
        eta_thermal: user power-cycle efficiency [dimensionless] — see the [M-15] disclaimer
        peak_pf:     highest power fraction reached in operation [dimensionless]
        flow_frac:   pump / salt-flow fraction [dimensionless]
    """
    pf = float(lt.get("power_frac", 1.0))
    p_e_mwe = msr_eff.net_electric_power(cfg.P_RATED_MSR_TH * pf, eta_thermal) / 1e6
    op = msr_lf.operating_point(peak_pf, flow_frac, 0.0, cfg.MSR_CONTROL_MODE_DEFAULT)
    margin = float(op["freeze_margin_C"])

    return [
        KPICard(
            "Electrical power", p_e_mwe, "MWe",
            limit=0.0, warning_threshold=0.0, direction="higher_is_safer",
            description=(
                f"{pf * 100:.0f}% thermal power × {eta_thermal * 100:.0f}% efficiency "
                f"— hypothetical power cycle, not an MSRE value [M-15]"
            ),
            display_max=electric_power_display_max_mwe(cfg.P_RATED_MSR_TH),
            help_key="msr_lt_electric_power",
            status_override=StatusLevel.NORMAL,
        ),
        # [M-22f] MSR-specific: below the liquidus the salt starts precipitating solids.
        # A PWR has no analogue — this is why the flow slider matters over plant life.
        KPICard(
            "Freeze margin", margin, "°C",
            limit=0.0, warning_threshold=float(cfg.MSR_FREEZE_MARGIN_DESIGN_C),
            direction="higher_is_safer",
            description=(
                f"Cold leg {op['T_in_C']:.0f} °C vs {cfg.T_LIQUIDUS_MSR:.0f} °C freeze point at "
                f"{peak_pf * 100:.0f}% power / {flow_frac * 100:.0f}% flow "
                f"(core heat rise {op['delta_T_core_C']:.0f} °C) [M-22f]"
            ),
            display_max=250.0, help_key="msr_lt_freeze_margin",
        ),
    ]


def _lifetime_aging_cards(
    lt: dict[str, Any],
    plant_year: float,
    *,
    load_following: bool = False,
) -> list[KPICard]:
    """
    Fuel-AGNOSTIC aging KPIs (capacity, graphite life, ΔDBTT, corrosion).

    At a given power these depend only on power fraction and time — the ENRICHED_U and THORIUM
    baselines produce identical values — so the Compare-Both view renders this block ONCE
    (shared) rather than duplicating it per cycle. Only the breeding ratio is cycle-specific.

    Availability [M-17a] is omitted from the snapshot strip: at baseload it equals capacity
    factor, and the AF-vs-CF distinction lives in the Plant availability chart. Cumulative
    burnup lives in the lifetime summary row (life-to-date integral, not a point aging state).

    Args:
        lt:             long-scale run from _lifetime_run
        plant_year:     plant age [yr]
        load_following: whether the CF shortfall is deliberate curtailment [M-22j]
    """
    idx = _lifetime_idx(lt, plant_year)
    cf = float(lt["capacity_factor"][idx])          # [M-17b] did it run at rated?
    graph_life = float(lt["graphite_life_frac"][idx])
    dbtt = vessel_dbtt_shift(float(lt["phi_vessel"][idx]))
    corr = float(lt["corrosion_um"][idx])
    pf = float(lt.get("power_frac", 1.0))
    n_repl = len(lt["graphite_replacements"])

    return [
        # [M-17b] Capacity = AF·n. Under load following the shortfall is CHOSEN, so it must
        # not read as a fault (INV-M10) — same honesty rule as the PWR's load-following CF.
        KPICard(
            "Capacity factor", cf * 100.0, "%", limit=70.0, warning_threshold=85.0,
            direction="higher_is_safer",
            description=(
                f"Load-following weekly avg {pf * 100:.0f}% — grid-curtailed, not lost availability [M-17b]"
                if load_following else
                f"Energy delivered ÷ rated × time; only {n_repl} graphite window"
                f"{'s' if n_repl != 1 else ''} in {cfg.MSR_LIFETIME_YEARS} yr [M-17b]"
            ),
            display_max=100.0, help_key="msr_capacity_factor",
            status_override=StatusLevel.NORMAL if load_following else None,
        ),
        KPICard(
            "Graphite life", graph_life * 100.0, "%", limit=0.0, warning_threshold=20.0,
            direction="higher_is_safer",
            description="Remaining before the next replacement window [M-13]",
            display_max=100.0, help_key="msr_graphite_life",
        ),
        KPICard(
            "Vessel embrittlement", dbtt, "°C", limit=80.0, warning_threshold=40.0,
            direction="lower_is_safer",
            description="Vessel steel toughness shift from neutron damage [M-14]",
            help_key="msr_vessel_dbtt",
        ),
        # [M-12b] Cr leaching. Temperature-driven ⇒ accrues on the calendar, so load
        # following does NOT reduce it (unlike the flux-driven fluences).
        KPICard(
            "Salt corrosion", corr, "µm",
            limit=float(cfg.MSR_CORROSION_ALLOWANCE_UM),
            warning_threshold=0.7 * float(cfg.MSR_CORROSION_ALLOWANCE_UM),
            direction="lower_is_safer",
            description=(
                f"Cr depletion, {100.0 * corr / cfg.MSR_CORROSION_ALLOWANCE_UM:.0f}% of "
                f"{cfg.MSR_CORROSION_ALLOWANCE_UM:.0f} µm allowance — calendar-driven [M-12b]"
            ),
            display_max=float(cfg.MSR_CORROSION_ALLOWANCE_UM) * 1.2,
            help_key="msr_corrosion",
        ),
    ]


def _breeding_kpi_card(lt: dict[str, Any], plant_year: float) -> KPICard:
    """Thorium breeding-ratio KPI — the one cycle-specific lifetime tile. [M-20]"""
    idx = _lifetime_idx(lt, plant_year)
    return KPICard(
        "Breeding ratio", float(lt["breeding_ratio"][idx]), "—", limit=0.9,
        warning_threshold=0.98, direction="higher_is_safer",
        description="Thorium converting into fissile uranium-233 [M-20]", display_max=1.15,
    )


def _lifetime_kpi_cards(
    lt: dict[str, Any],
    *,
    plant_year: float,
    fuel_cycle: str,
    load_following: bool = False,
    eta_thermal: float = cfg.ETA_THERMAL_MSR,
    peak_pf: float = 1.0,
    flow_frac: float = 1.0,
) -> list[KPICard]:
    """Lifetime KPI strip for one fuel cycle at plant_year (single-cycle view)."""
    cards = _operating_point_cards(
        lt, eta_thermal=eta_thermal, peak_pf=peak_pf, flow_frac=flow_frac,
    )
    cards += _lifetime_aging_cards(lt, plant_year, load_following=load_following)
    if fuel_cycle == cfg.MSR_FUEL_CYCLE_THORIUM:
        cards.append(_breeding_kpi_card(lt, plant_year))
    return cards


def _cumulative_energy_twh_e(lt: dict[str, Any], plant_year: float, eta_thermal: float) -> float:
    """
    Cumulative NET ELECTRICAL energy through plant_year [TWh]. [M-11],[M-15]

    Exact, not a quadrature: burnup is energy per tonne of heavy metal [M-11a], so the
    solver's cumulative thermal energy (MWd) × 24 h/d × η_thermal is the electrical output.

    Args:
        lt:          long-scale run
        plant_year:  plant age [yr]
        eta_thermal: user power-cycle efficiency [dimensionless] (see [M-15] disclaimer)
    Returns:
        cumulative electrical energy [TWh]
    """
    idx = _lifetime_idx(lt, plant_year)
    energy_mwd_th = float(lt["energy_th_MWd"][idx])
    return energy_mwd_th * 24.0 * float(eta_thermal) / 1e6      # MWd → MWh → TWh


def _lifetime_summary_cards(
    lt: dict[str, Any],
    plant_year: float,
    *,
    eta_thermal: float,
    load_following: bool,
) -> list[KPICard]:
    """
    Secondary KPI row — projected lifetime summary (mirrors the PWR lifetime tab).

    Energy, CO₂, and cumulative burnup integrate only through the selected plant year; the
    energy card fills toward the projected end-of-life output at the CURRENT operating power,
    so it reads as progress-to-lifetime-output rather than sitting perpetually below a fixed
    target.
    """
    idx = _lifetime_idx(lt, plant_year)
    total_twh = _cumulative_energy_twh_e(lt, plant_year, eta_thermal)
    eol_twh = _cumulative_energy_twh_e(lt, float(cfg.MSR_LIFETIME_YEARS), eta_thermal)
    cum_cf_pct = float(lt["capacity_factor"][idx]) * 100.0
    bu_gwd = float(lt["BU_effective"][idx]) / 1000.0

    eol_year = cfg.MSR_COMMISSIONING_YEAR + int(cfg.MSR_LIFETIME_YEARS)
    remaining_years = float(cfg.MSR_LIFETIME_YEARS) - float(plant_year)
    co2_avoided_mt = total_twh * cfg.CO2_DISPLACEMENT_MT_PER_TWH

    return [
        make_informational_card(
            "Lifetime energy", total_twh, "TWhₑ",
            f"Cumulative through selected year — {100.0 * total_twh / max(eol_twh, 1e-9):.0f}% "
            f"of projected {eol_twh:.2f} TWhₑ lifetime output",
            display_max=max(eol_twh, 1e-6), help_key="msr_lifetime_energy",
        ),
        KPICard(
            "Licensed life remaining", remaining_years, "yr",
            limit=0.0, warning_threshold=5.0, direction="higher_is_safer",
            description=f"Projected EOL {eol_year}",
            display_max=float(cfg.MSR_LIFETIME_YEARS), help_key="msr_life_remaining",
        ),
        KPICard(
            "Cumulative avg CF", cum_cf_pct, "%",
            limit=70.0, warning_threshold=85.0, direction="higher_is_safer",
            description=(
                "Load-following average since startup (grid-curtailed by choice)"
                if load_following else "Average capacity factor since startup"
            ),
            display_max=100.0, help_key="msr_cum_cf",
            status_override=StatusLevel.NORMAL if load_following else None,
        ),
        # Burnup is INFORMATIONAL for an MSR: liquid fuel is continuously cleaned and never
        # discharged [M-11], so there is no cladding or fission-gas limit to alarm against.
        make_informational_card(
            "Cumulative burnup", bu_gwd, "GWd/tU",
            f"{bu_gwd / (cfg.BU_EOC / 1000.0):.1f}× a PWR's {cfg.BU_EOC / 1000.0:.0f} GWd/tU "
            f"discharge — liquid fuel is never discharged [M-11]",
            display_max=max(bu_gwd * 1.2, 1.0), help_key="msr_burnup",
        ),
        make_informational_card(
            "CO₂ avoided", co2_avoided_mt, "Mt",
            "Coal displacement through selected plant year",
            display_max=max(co2_avoided_mt * 1.2, 1e-6), help_key="msr_co2",
        ),
    ]


def _near_graphite_replacement(lt: dict[str, Any], plant_year: float) -> float | None:
    """Replacement year within ±1 yr of plant_year, else None (drives the detail block)."""
    for yr in lt["graphite_replacements"]:
        if abs(float(yr) - float(plant_year)) <= 1.0:
            return float(yr)
    return None


def _render_lf_banner(
    inputs: dict[str, Any],
    effective_pf: float,
    control_mode: str,
) -> None:
    """Load-following mode banner — states what was aged at what power, and why CF fell."""
    peak = float(inputs.get("power_pct", 100.0))
    low = float(inputs.get("lf_low_pct", cfg.LF_P_LOW_DEFAULT_PCT))
    sched = {
        cfg.LF_SCHEDULE_WEEKDAY: "on weekdays (baseload weekends)",
        cfg.LF_SCHEDULE_EVERYDAY: "every day",
    }.get(str(inputs.get("lf_schedule", cfg.LF_SCHEDULE_WEEKDAY)), "")
    mode_label = (
        "self-regulating (rods parked)"
        if control_mode == cfg.MSR_CONTROL_SELF_REGULATING
        else "hold outlet temperature (MSRE-style rod control)"
    )
    st.info(
        f"**Load-following mode** — reference 12-3-6-3 daily cycle, **{peak:.0f}% ↔ {low:.0f}%**, "
        f"manoeuvring {sched}, under **{mode_label}**. In an MSR the **load is the driver**: "
        f"secondary heat removal sets demand and the reactor follows it through prompt negative "
        f"fuel-salt feedback. The plant is aged at its **weekly-average {effective_pf * 100:.0f}% "
        f"power**, so burnup, graphite and vessel neutron exposure all fall short of baseload — which "
        f"**lengthens graphite life and removes replacement outages**, pushing *availability up* even as "
        f"*capacity factor* falls. That capacity shortfall is **deliberate grid curtailment, not lost "
        f"availability**. Open the **Load-following day** view for the manoeuvre itself."
    )


def render_msr_lifetime(inputs: dict[str, Any], plant_year: float) -> None:
    """
    30-yr long-scale MSR dashboard: online refueling, graphite replacement, breeding,
    aging, and load following. Spec [M-11]..[M-17], [M-22]. plant_year selects the snapshot.

    Structure mirrors the PWR lifetime tab: KPI strip → lifetime summary → chart switcher
    → conditional outage detail. The whole life is re-run at the sustained-equivalent power
    (the weekly average under load following, [M-22j]) so every trajectory reflects the
    sliders rather than a fixed 100 %-power baseline.
    """
    compare = bool(inputs.get("compare_cycles", False))
    fuel_cycle = inputs["fuel_cycle"]
    eta_thermal = float(inputs.get("eta_thermal", cfg.ETA_THERMAL_MSR))
    control_mode = str(inputs.get("control_mode", cfg.MSR_CONTROL_MODE_DEFAULT))
    effective_pf, load_following = _lifetime_effective_pf(inputs)

    if compare:
        if load_following:
            _render_lf_banner(inputs, effective_pf, control_mode)
        _render_lifetime_compare(inputs, plant_year, effective_pf, load_following)
        return

    with st.spinner(
        "Projecting plant life at the load-following weekly average…"
        if load_following else "Projecting plant life at the selected operating power…"
    ):
        lt = _lifetime_run(fuel_cycle, effective_pf)

    if load_following:
        _render_lf_banner(inputs, effective_pf, control_mode)

    # ─── SECTION 1 — KPI strip + lifetime summary ────────────────────────────
    render_chart_title("Lifetime snapshot", "msr_lifetime_kpi_strip")
    render_kpi_grid(
        _lifetime_kpi_cards(
            lt, plant_year=plant_year, fuel_cycle=fuel_cycle, load_following=load_following,
            eta_thermal=eta_thermal,
            peak_pf=float(inputs.get("power_pct", 100.0)) / 100.0,
            flow_frac=float(inputs.get("flow_pct", 100.0)) / 100.0,
        ),
        cols_desktop=4,
    )
    render_chart_title("Lifetime summary", "msr_lifetime_summary")
    render_kpi_grid(
        _lifetime_summary_cards(
            lt, plant_year, eta_thermal=eta_thermal, load_following=load_following,
        ),
        cols_desktop=5,
    )

    st.divider()

    # ─── SECTION 2 — chart switcher (story views of plant life) ──────────────
    render_chart_title("How the plant behaves over time", "msr_chart_mode")
    views = ["Fuel & salt", "Graphite & materials", "Plant availability"]
    if fuel_cycle == cfg.MSR_FUEL_CYCLE_THORIUM:
        views.append("Thorium breeding")
    if load_following:
        views.append("Load-following day")

    if st.session_state.get("msr_lifetime_chart_mode") not in views:
        st.session_state["msr_lifetime_chart_mode"] = views[0]
    chart_mode = st.radio(
        "View", views, horizontal=True,
        key="msr_lifetime_chart_mode", label_visibility="collapsed",
    )

    if chart_mode == "Fuel & salt":
        render_chart_title(
            "Fuel energy extracted — no refuelling sawtooth", "msr_burnup_chart",
        )
        render_plotly_chart(_burnup_figure(lt, plant_year), use_container_width=True)
        render_chart_title(
            "Vessel alloy corrosion — the clock load following cannot slow",
            "msr_corrosion_chart",
        )
        render_plotly_chart(_corrosion_figure(lt, plant_year), use_container_width=True)

    elif chart_mode == "Graphite & materials":
        col1, col2 = st.columns(2)
        with col1:
            render_chart_title("Graphite neutron exposure & replacement", "msr_graphite_chart")
            render_plotly_chart(_graphite_figure(lt, plant_year), use_container_width=True)
        with col2:
            render_chart_title("Vessel neutron exposure", "msr_vessel_chart")
            render_plotly_chart(_vessel_figure(lt, plant_year), use_container_width=True)
        render_chart_title("Vessel steel embrittlement", "msr_dbtt_chart")
        render_plotly_chart(_dbtt_figure(lt, plant_year), use_container_width=True)

    elif chart_mode == "Plant availability":
        render_chart_title(
            "Availability vs capacity — two different questions", "msr_availability_chart",
        )
        render_plotly_chart(
            _availability_figure(lt, plant_year, load_following=load_following),
            use_container_width=True,
        )

    elif chart_mode == "Thorium breeding":
        render_chart_title("Thorium breeding inventories", "msr_breeding_chart")
        render_plotly_chart(_breeding_figure(lt, plant_year), use_container_width=True)

    elif chart_mode == "Load-following day":
        render_chart_title(
            "Inside one load-following day — what the lifetime view averages away",
            "msr_lf_day_view",
        )
        with st.spinner("Simulating one 12-3-6-3 load-following day…"):
            sim = _get_lf_day_sim(
                float(inputs.get("power_pct", 100.0)),
                float(inputs.get("lf_low_pct", cfg.LF_P_LOW_DEFAULT_PCT)),
                float(inputs.get("flow_pct", 100.0)) / 100.0,
                cfg.EPS_STRIP_MSR if bool(inputs.get("offgas_on", True)) else 0.0,
                control_mode,
            )
        _render_lf_day_view(sim, eta_thermal)

    # ─── SECTION 3 — graphite replacement detail (conditional) ───────────────
    repl_yr = _near_graphite_replacement(lt, plant_year)
    if repl_yr is not None:
        st.divider()
        render_chart_title("Graphite replacement window", "msr_graphite_sequence")
        st.info(
            f"**Graphite replacement around year {repl_yr:.1f}** — the moderator has reached its "
            f"neutron-exposure limit ({cfg.PHI_GRAPH_LIMIT_MSR:.1e} n/cm², [M-13b]) and is swapped out over "
            f"~{cfg.MSR_GRAPHITE_REPLACE_DAYS:.0f} days. This is the MSR's **only** planned outage: the "
            f"fuel salt itself is never discharged — it is drained, held, and returned. Contrast the PWR, "
            f"which stops for ~30 days every ~18 months purely to change solid fuel."
        )


def _render_lifetime_compare(
    inputs: dict[str, Any],
    plant_year: float,
    effective_pf: float,
    load_following: bool,
) -> None:
    """Compare-Both lifetime view: shared aging block + cycle-specific breeding. [M-18]"""
    lt_u = _lifetime_run(cfg.MSR_FUEL_CYCLE_ENRICHED_U, effective_pf)
    lt_th = _lifetime_run(cfg.MSR_FUEL_CYCLE_THORIUM, effective_pf)

    render_chart_title("Lifetime snapshot", "msr_lifetime_kpi_strip")
    # Aging KPIs are fuel-agnostic at a given power (identical for both cycles) — render the
    # shared block ONCE instead of duplicating it per fuel cycle. [M-13],[M-14],[M-17]
    render_kpi_grid(
        _operating_point_cards(
            lt_th,
            eta_thermal=float(inputs.get("eta_thermal", cfg.ETA_THERMAL_MSR)),
            peak_pf=float(inputs.get("power_pct", 100.0)) / 100.0,
            flow_frac=float(inputs.get("flow_pct", 100.0)) / 100.0,
        )
        + _lifetime_aging_cards(lt_th, plant_year, load_following=load_following),
        cols_desktop=4,
    )
    render_chart_title("Lifetime summary", "msr_lifetime_summary")
    render_kpi_grid(
        _lifetime_summary_cards(
            lt_th, plant_year,
            eta_thermal=float(inputs.get("eta_thermal", cfg.ETA_THERMAL_MSR)),
            load_following=load_following,
        ),
        cols_desktop=5,
    )
    render_chart_title("Thorium breeding KPI", "msr_breeding_chart")
    render_kpi_grid([_breeding_kpi_card(lt_th, plant_year)], cols_desktop=4)

    col1, col2 = st.columns(2)
    with col1:
        render_chart_title("Graphite neutron exposure", "msr_graphite_chart")
        render_plotly_chart(
            _graphite_figure(lt_u, plant_year, overlay_lt=lt_th), use_container_width=True,
        )
    with col2:
        render_chart_title("Vessel neutron exposure", "msr_vessel_chart")
        render_plotly_chart(
            _vessel_figure(lt_u, plant_year, overlay_lt=lt_th), use_container_width=True,
        )
    render_chart_title("Thorium breeding inventories", "msr_breeding_chart")
    render_plotly_chart(_breeding_figure(lt_th, plant_year), use_container_width=True)


# ─────────────────────────────────────────────────────────────────────────────
# Figures
# ─────────────────────────────────────────────────────────────────────────────

def _base_fig(title: str, xlab: str, ylab: str, height: int = 300) -> go.Figure:
    fig = go.Figure()
    fig.update_layout(xaxis_title=xlab, yaxis_title=ylab)
    fig = apply_plotly_theme(fig, height=height)
    # Extra top margin + title pad so the Plotly title sits clear of the
    # horizontal legend (theme default t=44 is too tight for both).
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
    # Phase 5.4 / 5.6 — mark the control-rod step when non-zero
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


def _graphite_figure(
    lt: dict[str, Any],
    plant_year: float,
    *,
    overlay_lt: dict[str, Any] | None = None,
) -> go.Figure:
    fig = _base_fig(
        "Graphite neutron exposure & replacement",
        "Plant year [yr]",
        "Neutron exposure [n/cm²]",
    )
    fig.add_hline(
        y=cfg.PHI_GRAPH_LIMIT_MSR, line_dash="dot", line_color="#e74c3c",
        annotation_text="replacement limit",
    )
    meta_u = _CYCLE_META[cfg.MSR_FUEL_CYCLE_ENRICHED_U]
    fig.add_trace(go.Scatter(
        x=lt["years"], y=lt["phi_graph"], mode="lines",
        line=dict(color=meta_u["color"], width=2.5),
        name=meta_u["label"] if overlay_lt is not None else "Neutron exposure",
    ))
    if overlay_lt is not None:
        meta_th = _CYCLE_META[cfg.MSR_FUEL_CYCLE_THORIUM]
        fig.add_trace(go.Scatter(
            x=overlay_lt["years"], y=overlay_lt["phi_graph"], mode="lines",
            line=dict(color=meta_th["color"], width=2.0, dash="dash"),
            name=meta_th["label"],
        ))
    for yr in lt["graphite_replacements"]:
        fig.add_vline(x=yr, line_dash="dash", line_color=_C["green"])
    fig.add_vline(x=plant_year, line_color=_C["orange"], line_width=2)
    return fig


def _vessel_figure(
    lt: dict[str, Any],
    plant_year: float,
    *,
    overlay_lt: dict[str, Any] | None = None,
) -> go.Figure:
    fig = _base_fig("Vessel neutron exposure", "Plant year [yr]", "Neutron exposure [n/cm²]")
    meta_u = _CYCLE_META[cfg.MSR_FUEL_CYCLE_ENRICHED_U]
    fig.add_trace(go.Scatter(
        x=lt["years"], y=lt["phi_vessel"], mode="lines",
        line=dict(color=meta_u["color"], width=2.5),
        name=meta_u["label"] if overlay_lt is not None else "Vessel neutron exposure",
    ))
    if overlay_lt is not None:
        meta_th = _CYCLE_META[cfg.MSR_FUEL_CYCLE_THORIUM]
        fig.add_trace(go.Scatter(
            x=overlay_lt["years"], y=overlay_lt["phi_vessel"], mode="lines",
            line=dict(color=meta_th["color"], width=2.0, dash="dash"),
            name=meta_th["label"],
        ))
    fig.add_vline(x=plant_year, line_color=_C["orange"], line_width=2)
    return fig


def _breeding_figure(lt: dict[str, Any], plant_year: float) -> go.Figure:
    fig = _base_fig(
        "Thorium breeding inventories",
        "Plant year [yr]",
        "Inventory [atoms/cm³]",
    )
    fig.add_trace(go.Scatter(
        x=lt["years"], y=lt["N_U3"], mode="lines",
        line=dict(color=_C["green"], width=2.5), name="Uranium-233 (fissile)",
    ))
    fig.add_trace(go.Scatter(
        x=lt["years"], y=lt["N_Pa"], mode="lines",
        line=dict(color=_C["orange"], width=2), name="Protactinium-233 (intermediate)",
    ))
    fig.add_vline(x=plant_year, line_color=_C["orange"], line_width=2)
    return fig


def _shade_graphite_windows(fig: go.Figure, lt: dict[str, Any]) -> None:
    """Shade each graphite-replacement maintenance window — the MSR's only planned outage."""
    days_yr = float(cfg.MSR_GRAPHITE_REPLACE_DAYS) / 365.25
    for yr in lt["graphite_replacements"]:
        fig.add_vrect(
            x0=float(yr), x1=float(yr) + days_yr,
            fillcolor="rgba(122, 143, 166, 0.16)", line_width=0, layer="below",
        )


def _burnup_figure(lt: dict[str, Any], plant_year: float) -> go.Figure:
    """
    Cumulative burnup over plant life. [M-11]

    The story is what is ABSENT: no BOC/EOC sawtooth and no boron letdown curve, because
    online makeup holds excess reactivity flat and the fuel is never discharged (INV-M6).
    """
    fig = _base_fig(
        "Cumulative burnup — online refuelling, no discharge",
        "Plant year [yr]", "Burnup [GWd/tU]",
    )
    _shade_graphite_windows(fig, lt)
    bu_gwd = np.asarray(lt["BU_effective"], dtype=float) / 1000.0
    fig.add_trace(go.Scatter(
        x=lt["years"], y=bu_gwd, mode="lines",
        line=dict(color=_C["cyan"], width=2.5), fill="tozeroy",
        fillcolor="rgba(79, 209, 237, 0.08)", name="MSR (this run)",
    ))
    # PWR discharge limit as the reference the MSR sails past — the [M-11] contrast.
    fig.add_hline(
        y=cfg.BU_EOC / 1000.0, line_dash="dot", line_color=_C["orange"],
        annotation_text=f"PWR discharge limit · {cfg.BU_EOC / 1000.0:.0f} GWd/tU",
        annotation_font_size=9,
    )
    fig.add_vline(x=plant_year, line_color=_C["orange"], line_width=2)
    return fig


def _corrosion_figure(lt: dict[str, Any], plant_year: float) -> go.Figure:
    """
    Hastelloy-N Cr-depletion depth over plant life. [M-12b]

    Temperature-driven, so it accrues on the CALENDAR — the one life-limiter load
    following cannot slow (contrast graphite/vessel fluence, which scale with power).
    """
    fig = _base_fig(
        "Vessel alloy corrosion (chromium depletion)",
        "Plant year [yr]",
        "Corrosion depth [µm]",
    )
    _shade_graphite_windows(fig, lt)
    fig.add_trace(go.Scatter(
        x=lt["years"], y=lt["corrosion_um"], mode="lines",
        line=dict(color=_C["green"], width=2.5), name="Corrosion depth",
    ))
    fig.add_hline(
        y=float(cfg.MSR_CORROSION_ALLOWANCE_UM), line_dash="dot", line_color="#e74c3c",
        annotation_text=f"design allowance · {cfg.MSR_CORROSION_ALLOWANCE_UM:.0f} µm",
        annotation_font_size=9,
    )
    fig.add_vline(x=plant_year, line_color=_C["orange"], line_width=2)
    fig.update_yaxes(rangemode="tozero")
    return fig


def _dbtt_figure(lt: dict[str, Any], plant_year: float) -> go.Figure:
    """Vessel ΔDBTT over plant life from the fluence correlation. [M-14]"""
    fig = _base_fig(
        "Vessel steel embrittlement", "Plant year [yr]", "Toughness shift [°C]",
    )
    dbtt = np.array([vessel_dbtt_shift(float(p)) for p in lt["phi_vessel"]])
    fig.add_trace(go.Scatter(
        x=lt["years"], y=dbtt, mode="lines",
        line=dict(color=_C["cyan"], width=2.5), name="Toughness shift",
    ))
    fig.add_hline(
        y=40.0, line_dash="dot", line_color="#f39c12",
        annotation_text="concern · 40 °C", annotation_font_size=9,
    )
    fig.add_hline(
        y=80.0, line_dash="dot", line_color="#e74c3c",
        annotation_text="limit · 80 °C", annotation_font_size=9,
    )
    fig.add_vline(x=plant_year, line_color=_C["orange"], line_width=2)
    fig.update_yaxes(rangemode="tozero")
    return fig


def _availability_figure(
    lt: dict[str, Any],
    plant_year: float,
    *,
    load_following: bool,
) -> go.Figure:
    """
    Availability [M-17a] vs capacity [M-17b] over plant life.

    Two different questions, and the reason they must not be one number (INV-M10):
    availability is what the plant COULD deliver (near-100 %: no refuelling outage exists
    to take); capacity is what it DID deliver. Under load following the gap between them
    is the operator's own dispatch choice, not a fault.
    """
    fig = _base_fig(
        "Availability vs capacity", "Plant year [yr]", "Share of time [%]",
    )
    _shade_graphite_windows(fig, lt)
    af = np.asarray(lt["availability_factor"], dtype=float) * 100.0
    cf = np.asarray(lt["capacity_factor"], dtype=float) * 100.0
    fig.add_trace(go.Scatter(
        x=lt["years"], y=af, mode="lines",
        line=dict(color=_C["green"], width=2.5),
        name="Availability (could run) [M-17a]",
    ))
    fig.add_trace(go.Scatter(
        x=lt["years"], y=cf, mode="lines",
        line=dict(color=_C["cyan"], width=2.5),
        fill="tonexty", fillcolor="rgba(243, 160, 51, 0.10)",
        name="Capacity (did run at rated) [M-17b]",
    ))
    if load_following:
        fig.add_annotation(
            x=float(np.max(lt["years"])) * 0.62,
            y=0.5 * (float(np.mean(af)) + float(np.mean(cf))),
            text="gap = chosen grid curtailment,<br>not lost availability",
            showarrow=False, font=dict(size=9, color=_C["muted"]),
            bgcolor="rgba(12,17,23,0.65)",
        )
    fig.add_vline(x=plant_year, line_color=_C["orange"], line_width=2)
    fig.update_yaxes(range=[0.0, 105.0], ticksuffix="%")
    return fig


# ─────────────────────────────────────────────────────────────────────────────
# Load-following day view — MSRSpec.md [M-22]
# ─────────────────────────────────────────────────────────────────────────────

# v1: heat-removal-driven self-regulating day per [M-22]. Bumping this key abandons any
# stale sim cached in a live session_state from an earlier code version.
_LF_DAY_CACHE_KEY = "_msr_lf_day_sim_v1"
_LF_DAY_CACHE_MAX = 8


def _get_lf_day_sim(
    peak_pct: float,
    low_pct: float,
    flow_frac: float,
    eps_strip: float,
    control_mode: str,
) -> dict[str, Any]:
    """
    Cached settled load-following day keyed on the sliders that change it. [M-22]

    The Radau solve only re-runs when a slider moves to a new bucket, so switching plant
    year or chart view stays instant. Cache lives in session_state.
    """
    cache: dict[tuple[Any, ...], dict[str, Any]] = st.session_state.setdefault(_LF_DAY_CACHE_KEY, {})
    key = (
        int(round(peak_pct)), int(round(low_pct)),
        round(float(flow_frac), 2), round(float(eps_strip), 3), control_mode,
    )
    sim = cache.get(key)
    if sim is None:
        sim = msr_lf.simulate_load_follow_day(
            peak_pct / 100.0, low_pct / 100.0, flow_frac, eps_strip, control_mode,
        )
        cache[key] = sim
        while len(cache) > _LF_DAY_CACHE_MAX:
            cache.pop(next(iter(cache)))
    return sim


def _lf_shade_night(fig: go.Figure) -> None:
    """Shade the night-time low-demand window (wraps midnight)."""
    for x0, x1 in (
        (0.0, float(cfg.LF_CLOCK_RAMP_UP_START_H)),
        (float(cfg.LF_CLOCK_LOW_START_H), float(cfg.LF_DAY_HOURS)),
    ):
        fig.add_vrect(
            x0=x0, x1=x1, fillcolor="rgba(122, 143, 166, 0.12)",
            line_width=0, layer="below",
        )


def _lf_clock_axis(fig: go.Figure) -> None:
    """Label the day-cycle x-axis as a 24 h clock."""
    fig.update_xaxes(
        range=[0.0, float(cfg.LF_DAY_HOURS)],
        tickmode="array",
        tickvals=[0, 3, 6, 9, 12, 15, 18, 21, 24],
        ticktext=["00:00", "03:00", "06:00", "09:00", "12:00",
                  "15:00", "18:00", "21:00", "24:00"],
    )


def _lf_demand_figure(sim: dict[str, Any]) -> go.Figure:
    """The 12-3-6-3 grid demand the secondary side extracts — the DRIVER. [M-22a],[M-22b]"""
    fig = _base_fig(
        "Grid demand drives heat removal — the reactor follows",
        "Time of day", "Power [% rated]",
    )
    _lf_shade_night(fig)
    fig.add_trace(go.Scatter(
        x=sim["t_h"], y=sim["power_pct"], mode="lines",
        line=dict(color=_C["orange"], width=2.5), fill="tozeroy",
        fillcolor="rgba(243, 160, 51, 0.08)", name="Thermal power (follows demand)",
    ))
    fig.add_hline(
        y=float(sim["daily_avg_pct"]), line_dash="dot", line_color=_C["green"],
        annotation_text=f"daily average · {sim['daily_avg_pct']:.0f}%",
        annotation_font_size=9,
    )
    fig.update_yaxes(range=[0.0, 108.0], ticksuffix="%")
    _lf_clock_axis(fig)
    return fig


def _lf_temperature_figure(sim: dict[str, Any]) -> go.Figure:
    """
    Core temperatures over the manoeuvre. [M-22e],[M-22f]

    The self-regulation picture: criticality pins the core AVERAGE, so the outlet and
    inlet legs fan out around a nearly-flat mean as power rises. The freeze limit sits far
    below the cold leg — routine load following never approaches it.
    """
    fig = _base_fig(
        "Core temperatures — outlet and inlet fan out around a pinned average",
        "Time of day", "Temperature [°C]",
    )
    _lf_shade_night(fig)
    for key, color, name in (
        ("T_out_C", _C["orange"], "Core outlet (hot leg)"),
        ("T_fuel_C", _C["cyan"], "Core average (held by criticality)"),
        ("T_in_C", _C["green"], "Core inlet (cold leg)"),
    ):
        fig.add_trace(go.Scatter(
            x=sim["t_h"], y=sim[key], mode="lines",
            line=dict(color=color, width=2.2), name=name,
        ))
    fig.add_hline(
        y=float(cfg.T_LIQUIDUS_MSR), line_dash="dot", line_color="#e74c3c",
        annotation_text=f"salt freeze point · {cfg.T_LIQUIDUS_MSR:.0f} °C",
        annotation_font_size=9,
    )
    lo = min(float(np.min(sim["T_in_C"])), float(cfg.T_LIQUIDUS_MSR))
    fig.update_yaxes(range=[lo - 15.0, float(np.max(sim["T_out_C"])) + 12.0])
    _lf_clock_axis(fig)
    return fig


def _lf_xenon_figure(sim: dict[str, Any]) -> go.Figure:
    """
    Off-gas xenon see-saw over the manoeuvre. [M-9],[M-22g]

    Overlays the unstripped (PWR-like) chain at the same demand so the off-gas system's
    contribution is visible rather than asserted — this is the A15 contrast.
    """
    fig = _base_fig(
        "Xenon poison — what the off-gas system removes",
        "Time of day", "Xenon poison reactivity [pcm]",
    )
    _lf_shade_night(fig)
    stripped = float(sim["eps_strip"]) > 0.0
    fig.add_trace(go.Scatter(
        x=sim["t_h"], y=sim["rho_xe_pcm"], mode="lines",
        line=dict(color=_C["cyan"], width=2.5),
        name="This run (off-gas on)" if stripped else "This run (off-gas off)",
    ))
    # Reference trace: the same day with the strip OFF (the PWR-like chain).
    if stripped:
        ref = _get_lf_day_sim(
            float(sim["d_high_pct"]), float(sim["d_low_pct"]), 1.0, 0.0, sim["control_mode"],
        )
        fig.add_trace(go.Scatter(
            x=ref["t_h"], y=ref["rho_xe_pcm"], mode="lines",
            line=dict(color=_C["muted"], width=1.8, dash="dash"),
            name="Same day, off-gas off (PWR-like)",
        ))
    _lf_clock_axis(fig)
    return fig


def _lf_reactivity_figure(sim: dict[str, Any]) -> go.Figure:
    """
    The reactivity balance operators must manage. [M-22g],[M-22h]

    In SELF_REGULATING mode this is flat zero — temperature feedback pays for the whole
    manoeuvre and the rods never move. That flat line IS the result.
    """
    self_reg = sim["control_mode"] == cfg.MSR_CONTROL_SELF_REGULATING
    fig = _base_fig(
        "Operator reactivity trim"
        + (" — flat zero: the rods never move" if self_reg else " (holding outlet temperature)"),
        "Time of day", "Operator reactivity trim [pcm]",
    )
    _lf_shade_night(fig)
    fig.add_hline(y=0.0, line_dash="dot", line_color=_C["muted"])
    fig.add_trace(go.Scatter(
        x=sim["t_h"], y=sim["rho_ext_pcm"], mode="lines",
        line=dict(color=_C["green"], width=2.5), name="Control-rod adjustment",
    ))
    # PWR reference band: the same manoeuvre needs hundreds of pcm of boron + rods.
    fig.update_yaxes(range=_y_range_minspan(np.asarray(sim["rho_ext_pcm"]), floor=40.0))
    _lf_clock_axis(fig)
    return fig


def _lf_day_cards(sim: dict[str, Any], eta_thermal: float) -> list[KPICard]:
    """KPI strip for one settled MSR load-following day. [M-22]"""
    self_reg = sim["control_mode"] == cfg.MSR_CONTROL_SELF_REGULATING
    foregone_mwh_e = float(sim["foregone_mwh_th"]) * float(eta_thermal)
    margin = float(sim["min_freeze_margin_C"])

    return [
        make_informational_card(
            "Daily average power", float(sim["daily_avg_pct"]), "% rated",
            f"Swings {sim['d_low_pct']:.0f}%→{sim['d_high_pct']:.0f}% over the day",
            display_max=100.0, help_key="msr_lf_daily_avg",
        ),
        make_informational_card(
            "Generation foregone", foregone_mwh_e, "MWh/day",
            "Electricity not produced by manoeuvring (vs baseload)",
            display_max=max(foregone_mwh_e * 1.25, 1e-6), help_key="msr_lf_foregone",
        ),
        # The headline: how little reactivity the operator has to supply.
        KPICard(
            "Rod trim needed", float(sim["rho_ext_max_abs_pcm"]), "pcm",
            limit=150.0, warning_threshold=100.0, direction="lower_is_safer",
            description=(
                "Zero — temperature feedback follows the load unaided [M-22g]"
                if self_reg else
                "Peak control-rod correction to hold outlet temperature [M-22h]"
            ),
            display_max=160.0, help_key="msr_lf_rod_trim",
            status_override=StatusLevel.NORMAL if self_reg else None,
        ),
        make_informational_card(
            "Peak xenon swing", float(sim["xe_swing_pcm"]), "pcm",
            "Xenon poison swing over the day — off-gas keeps this small [M-9]",
            display_max=max(float(sim["xe_swing_pcm"]) * 1.25, 1.0),
            help_key="msr_lf_xe_swing",
        ),
        make_informational_card(
            "Core temp swing", float(sim["T_fuel_swing_C"]), "°C",
            "How far the core-average salt temperature drifts over the day [M-22d]",
            display_max=max(float(sim["T_fuel_swing_C"]) * 1.25, 1.0),
            help_key="msr_lf_temp_swing",
        ),
        # [M-22f] the MSR-specific hard constraint a PWR simply does not have.
        KPICard(
            "Freeze margin", margin, "°C",
            limit=0.0, warning_threshold=float(cfg.MSR_FREEZE_MARGIN_DESIGN_C),
            direction="higher_is_safer",
            description=(
                f"Coldest salt above the {cfg.T_LIQUIDUS_MSR:.0f} °C freeze point [M-22f]"
            ),
            display_max=250.0, help_key="msr_lf_freeze_margin",
        ),
    ]


def _render_lf_day_view(sim: dict[str, Any], eta_thermal: float) -> None:
    """KPI strip + charts + narrative for the MSR load-following day detail. [M-22]"""
    render_kpi_grid(_lf_day_cards(sim, eta_thermal), cols_desktop=6)

    render_plotly_chart(_lf_demand_figure(sim), use_container_width=True)

    c1, c2 = st.columns(2)
    with c1:
        render_chart_title("Xenon poison stays small — off-gas at work", "msr_lf_xenon")
        render_plotly_chart(_lf_xenon_figure(sim), use_container_width=True)
    with c2:
        render_chart_title("Operator reactivity trim", "msr_lf_reactivity")
        render_plotly_chart(_lf_reactivity_figure(sim), use_container_width=True)

    render_chart_title("Core temperatures over the day", "msr_lf_temps")
    render_plotly_chart(_lf_temperature_figure(sim), use_container_width=True)

    self_reg = sim["control_mode"] == cfg.MSR_CONTROL_SELF_REGULATING
    ramp_ratio = cfg.MSR_RAMP_RATE_PCT_PER_MIN / (cfg.RAMP_RATE * 100.0 * 60.0)
    st.caption(
        "**Why this matters — an MSR load-follows the opposite way round from a PWR.** A PWR "
        "*commands* power: operators drive the core with rods and soluble boron and then fight the "
        "xenon see-saw the manoeuvre creates. An MSR makes the **load the driver** — the secondary "
        "side (MSRE: radiator air-flow doors) decides how much heat to pull, and the prompt negative "
        "fuel-salt coefficient [M-5] pulls power to match. "
        + (
            f"With the rods parked, criticality **pins** the core-average temperature, so the whole "
            f"manoeuvre costs **{sim['rho_ext_max_abs_pcm']:.0f} pcm** of operator reactivity and the "
            f"core average drifts just **{sim['T_fuel_swing_C']:.1f} °C** [M-22g]."
            if self_reg else
            f"Under the MSRE's constant-outlet scheme the rods trim a peak of "
            f"**{sim['rho_ext_max_abs_pcm']:.0f} pcm** — a *very limited correction* next to the PWR's "
            f"boron-plus-rods juggling [M-22h]."
        )
        + f" The off-gas system is what makes this work: it holds the day's xenon swing to "
        f"**{sim['xe_swing_pcm']:.0f} pcm** — switch **Off-gas xenon removal** off in the sidebar "
        f"and watch the dashed reference trace show what the core would have to absorb instead. "
        f"The salt also never approaches freezing ({sim['min_freeze_margin_C']:.0f} °C of margin), "
        f"and because there is no solid fuel and no xenon limit, the MSR's routine ramp is "
        f"~{cfg.MSR_RAMP_RATE_PCT_PER_MIN:.0f} %/min against a PWR's {cfg.RAMP_RATE * 100.0 * 60.0:.2f} %/min "
        f"— about **{ramp_ratio:.0f}× faster**. (Shown: the settled periodic day.)"
    )
