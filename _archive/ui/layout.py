# ui/layout.py — Dashboard shell: header, KPI strip, theoretical limits.

from __future__ import annotations

import time
from typing import Any

import streamlit as st

from config import (
    B_BOC,
    BU_EOC,
    BU_EOC_CALIBRATED,
    DELTA_OX_LIMIT,
    DNBR_LIMIT,
    DPA_COIL_LIMIT,
    FUEL_CENTERLINE_TEMP_LIMIT_C,
    FUEL_MELT_TEMP_C,
    HELION_N_D_INIT_YEAR,
    HELION_N_HE3_INIT_YEAR,
    H_PICKUP_LIMIT,
    K_EFF_TRIP,
    PORV_SETPOINT_PSIA,
    PULSE_DURATION_S,
    RATED_FLUX,
    REACTOR_TRIP_SETPOINT_PSIA,
    SHUTDOWN_MARGIN_MIN_PCM,
    SIGMA_V_100KEV_TARGET,
    TAU_E_0,
    TAU_E_MIN_FRAC,
    T_FUEL_REF,
    pcm,
)
from models.pwr import efficiency as eff_model
from models.pwr import xenon as xe_model
from ui.theme import COLORS


def ensure_sim_run_id() -> str:
    """Return or create a session simulation id for the header."""
    if "sim_run_id" not in st.session_state:
        st.session_state["sim_run_id"] = f"sim-{int(time.time() * 1000)}"
    return st.session_state["sim_run_id"]


def render_dashboard_header(*, baseline_ready: bool, reactor_label: str) -> None:
    """Top header row: reactor type, plant age, simulation ID, system status."""
    sim_id = ensure_sim_run_id()

    # Read shared plant age from session_state (set by render_timescale_context on
    # each previous render; 0 on the very first load before the slider appears).
    plant_age_yr = int(st.session_state.get("pwr_plant_age_years", 0))
    age_str = f"Age {plant_age_yr} yr" if reactor_label == "PWR" else ""

    col_title, col_status = st.columns([3, 1])
    with col_title:
        subtitle_parts = ["Core Physics Visualization System", reactor_label]
        if age_str:
            subtitle_parts.append(age_str)
        subtitle = " · ".join(subtitle_parts)
        st.markdown(
            f"""
            <div class="dashboard-header">
                <h1>NUCLEAR SIMULATION DASHBOARD</h1>
                <div class="subtitle">{subtitle}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with col_status:
        status = (
            '<span class="status-online">● System Online</span>'
            if baseline_ready
            else '<span style="color:#f3a033">● Initializing…</span>'
        )
        st.markdown(
            f'<div style="text-align:right;padding-top:0.5rem;">'
            f'<div class="status-sim">SIM: {sim_id}</div>{status}</div>',
            unsafe_allow_html=True,
        )


def render_theoretical_limits_pwr() -> None:
    """Static PWR theoretical limits from physics.constants (not live sim outputs)."""
    eta_c = eff_model.carnot_efficiency() * 100.0
    rows = [
        ("Carnot efficiency", f"{eta_c:.1f} %"),
        ("Fuel burnup limit", f"{BU_EOC:.0f} MWd/tU"),
        ("Cycle burnup target", f"{BU_EOC_CALIBRATED:.0f} MWd/tU"),
        ("Cladding oxide limit", f"{DELTA_OX_LIMIT:.0f} μm"),
        ("H pickup limit", f"{H_PICKUP_LIMIT:.0f} wppm"),
        ("Fuel centerline limit", f"{FUEL_CENTERLINE_TEMP_LIMIT_C:.0f} °C"),
        ("Fuel melt (UO₂)", f"{FUEL_MELT_TEMP_C:.0f} °C"),
        ("DNBR limit", f"{DNBR_LIMIT:.2f}"),
        ("k_eff trip", f"{K_EFF_TRIP:.3f}"),
        ("Shutdown margin min", f"{SHUTDOWN_MARGIN_MIN_PCM:.0f} pcm"),
        ("PORV setpoint", f"{PORV_SETPOINT_PSIA:.0f} psia"),
        ("Reactor trip pressure", f"{REACTOR_TRIP_SETPOINT_PSIA:.0f} psia"),
        ("Peak fuel (design ref.)", f"{T_FUEL_REF:.0f} °C"),
    ]
    _render_limits_panel(rows)


def render_theoretical_limits_helion() -> None:
    """Static Helion theoretical limits from config."""
    tau_floor_ms = TAU_E_MIN_FRAC * TAU_E_0 * 1e3
    rows = [
        ("Coil dpa limit", f"{DPA_COIL_LIMIT:.2f} dpa"),
        ("τ_E floor", f"{tau_floor_ms:.2f} ms"),
        ("⟨σv⟩ ref @ 100 keV", f"{SIGMA_V_100KEV_TARGET:.1e} cm³/s"),
        ("Pulse duration", f"{PULSE_DURATION_S * 1e3:.1f} ms"),
    ]
    _render_limits_panel(rows)


def _render_limits_panel(rows: list[tuple[str, str]]) -> None:
    st.markdown('<div class="panel-card"><h4>⚠ Theoretical Limits</h4>', unsafe_allow_html=True)
    for label, value in rows:
        st.markdown(
            f'<div><span class="limit-label">{label}</span>'
            f'<span class="limit-value">{value}</span></div>',
            unsafe_allow_html=True,
        )
    st.markdown(
        '<p style="font-size:0.7rem;color:#7a8fa6;margin:0.5rem 0 0;">'
        "Bounds from spec constants (A1 point model).</p></div>",
        unsafe_allow_html=True,
    )


def _kpi_html(title: str, value: str, pct: float | None = None) -> str:
    bar = ""
    if pct is not None:
        w = min(100.0, max(0.0, pct))
        bar = (
            f'<div class="kpi-bar"><div class="kpi-bar-fill" style="width:{w:.0f}%"></div></div>'
        )
    return (
        f'<div class="kpi-card"><div class="kpi-title">{title}</div>'
        f'<div class="kpi-value">{value}</div>{bar}</div>'
    )


def render_pwr_kpis(snapshot: dict[str, float], *, mdot_frac: float = 1.0) -> None:
    """Six PWR KPI cards from baseline snapshot at timeline anchor."""
    from config import K_XE

    bu = snapshot.get("BU", 0.0)
    fuel_pct = max(0.0, (1.0 - bu / BU_EOC_CALIBRATED) * 100.0) if BU_EOC_CALIBRATED > 0 else 100.0
    eta = eff_model.actual_efficiency(snapshot.get("eta_SG", 0.82), mdot_frac=mdot_frac) * 100.0

    phi = RATED_FLUX * max(snapshot.get("power_frac", 1.0), 0.01)
    xe_eq = xe_model.xenon_equilibrium(phi)
    rho_xe_pcm = abs(-K_XE * xe_eq) * 1e5  # display pcm magnitude

    keff = "1.000"
    short = st.session_state.get("pwr_short_comps")
    if short is not None:
        rho_tot = float(short["total"][-1]) if hasattr(short["total"], "__len__") else float(short["total"])
        keff = f"{1.0 + rho_tot:.4f}"

    p_elec = snapshot.get("P_elec_MW", 0.0)
    dbtt = snapshot.get("delta_DBTT", 0.0)

    cards = [
        ("Fuel state", f"{fuel_pct:.1f} %", fuel_pct),
        ("Thermal efficiency", f"{eta:.1f} %", eta),
        ("Xe-135 poison", f"{rho_xe_pcm:.0f} pcm", min(100.0, rho_xe_pcm / 30.0)),
        ("k-effective", keff, None),
        ("Electrical power", f"{p_elec:.0f} MW", min(100.0, p_elec / 12.0)),
        ("RPV ΔDBTT", f"{dbtt:.1f} °C", min(100.0, dbtt / 80.0 * 100)),
    ]
    cols = st.columns(len(cards))
    for col, (title, val, pct) in zip(cols, cards):
        with col:
            st.markdown(_kpi_html(title, val, pct), unsafe_allow_html=True)


def render_helion_kpis(snapshot: dict[str, float], *, T_plasma_keV: float | None = None) -> None:
    """Helion KPI strip from interpolated baseline."""
    n_he3 = snapshot.get("N_He3", HELION_N_HE3_INIT_YEAR)
    n_d = snapshot.get("N_D", HELION_N_D_INIT_YEAR)
    he3_pct = 100.0 * n_he3 / HELION_N_HE3_INIT_YEAR if HELION_N_HE3_INIT_YEAR > 0 else 0.0
    d_pct = 100.0 * n_d / HELION_N_D_INIT_YEAR if HELION_N_D_INIT_YEAR > 0 else 0.0
    T_kev = T_plasma_keV if T_plasma_keV is not None else snapshot.get("T_burn_keV", 100.0)
    z_eff = snapshot.get("Z_eff", 1.0)
    dpa = snapshot.get("dpa", 0.0)
    p_elec = snapshot.get("P_elec_MW", 0.0)

    cards = [
        ("He³ inventory", f"{he3_pct:.1f} %", he3_pct),
        ("D inventory", f"{d_pct:.1f} %", d_pct),
        ("Plasma T", f"{T_kev:.0f} keV", min(100.0, T_kev / 150.0 * 100)),
        ("Z_eff", f"{z_eff:.3f}", None),
        ("Wall dpa", f"{dpa:.4f}", min(100.0, dpa / DPA_COIL_LIMIT * 100)),
        ("Avg P_elec", f"{p_elec:.3f} MW", min(100.0, p_elec * 10)),
    ]
    cols = st.columns(len(cards))
    for col, (title, val, pct) in zip(cols, cards):
        with col:
            st.markdown(_kpi_html(title, val, pct), unsafe_allow_html=True)


def render_main_charts_area(figures: list[Any], *, caption: str | None = None) -> None:
    """Plot time-series figures below the dashboard grid."""
    if caption:
        st.caption(caption)
    for fig in figures:
        if fig is not None:
            st.plotly_chart(fig, width="stretch", key=None)
