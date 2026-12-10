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
    FUEL_CENTERLINE_TEMP_LIMIT_C,
    FUEL_MELT_TEMP_C,
    H_PICKUP_LIMIT,
    K_EFF_TRIP,
    PORV_SETPOINT_PSIA,
    RATED_FLUX,
    REACTOR_TRIP_SETPOINT_PSIA,
    SHUTDOWN_MARGIN_MIN_PCM,
    T_FUEL_REF,
    pcm,
)
from models.pwr import efficiency as eff_model
from models.pwr import xenon as xe_model
from ui.physics_docs import assumptions_for_view, section_context
from ui.theme import COLORS, inject_dark_theme, render_plotly_chart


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


def _format_limit_int(value: float) -> str:
    """Format a limit integer with thousands separators for sidebar display."""
    return f"{int(round(value)):,}"


def _pwr_limit_groups() -> list[tuple[str, list[tuple[str, str]]]]:
    """PWR theoretical limits grouped by topic (physics.constants / config)."""
    eta_c = eff_model.carnot_efficiency() * 100.0
    return [
        (
            "Cycle & Efficiency",
            [
                ("Carnot Efficiency", f"{eta_c:.1f}%"),
                ("Fuel Burnup Limit", f"{_format_limit_int(BU_EOC)} MWd/tU"),
                ("Cycle Burnup Target", f"{_format_limit_int(BU_EOC_CALIBRATED)} MWd/tU"),
            ],
        ),
        (
            "Thermal & Fuel",
            [
                ("Fuel Centerline Limit", f"{FUEL_CENTERLINE_TEMP_LIMIT_C:.0f} C"),
                ("Fuel Melt", f"{FUEL_MELT_TEMP_C:.0f} C"),
                ("Doppler T_ref (cold)", f"{T_FUEL_REF:.0f} C"),
            ],
        ),
        (
            "Safety & CHF",
            [
                ("DNBR Limit", f"{DNBR_LIMIT:.2f}"),
                ("k_eff Trip Setpoint", f"{K_EFF_TRIP:.3f}"),
                ("Shutdown Margin Minimum", f"{SHUTDOWN_MARGIN_MIN_PCM:.0f} pcm"),
            ],
        ),
        (
            "Materials",
            [
                ("Cladding Oxide Limit", f"{DELTA_OX_LIMIT:.0f} um"),
                ("H pickup Limit", f"{H_PICKUP_LIMIT:.0f} wppm"),
            ],
        ),
        (
            "Pressure & Protection",
            [
                ("PORV setpoint", f"{PORV_SETPOINT_PSIA:.0f} psia"),
                ("Reactor Trip Pressure", f"{REACTOR_TRIP_SETPOINT_PSIA:.0f} psia"),
            ],
        ),
    ]



def _count_limit_rows(groups: list[tuple[str, list[tuple[str, str]]]]) -> int:
    return sum(len(rows) for _, rows in groups)


def _render_limits_panel(
    groups: list[tuple[str, list[tuple[str, str]]]],
    *,
    expander_label: str,
    key: str,
) -> None:
    """Grouped theoretical limits inside a collapsed expander."""
    # Streamlit ≤1.54 expander has no `key=` — label uniqueness is enough here.
    _ = key
    with st.expander(expander_label, expanded=False):
        parts: list[str] = []
        for group_title, rows in groups:
            parts.append(f'<div class="limit-group"><div class="limit-group-title">{group_title}</div>')
            for label, value in rows:
                parts.append(
                    f'<div class="limit-line">'
                    f'<span class="limit-label">{label}:</span> '
                    f'<span class="limit-value">{value}</span>'
                    f"</div>"
                )
            parts.append("</div>")
        parts.append(
            '<p style="font-size:0.68rem;color:#7a8fa6;margin:0.5rem 0 0;line-height:1.35;">'
            "Design and safety reference values — not live simulation outputs.</p>"
        )
        st.markdown("".join(parts), unsafe_allow_html=True)


def render_theoretical_limits_pwr(*, key_suffix: str = "pwr") -> None:
    """Static PWR theoretical limits in a grouped, collapsible panel."""
    groups = _pwr_limit_groups()
    n = _count_limit_rows(groups)
    _render_limits_panel(
        groups,
        expander_label=f"⚠ Theoretical Limits ({n})",
        key=f"limits_{key_suffix}",
    )


def _helion_limit_groups() -> list[tuple[str, list[tuple[str, str]]]]:
    """Helion FRC design limits from config.py (illustrative, not proprietary)."""
    from config import (
        DPA_COIL_LIMIT,
        HELION_B_MAX_T,
        HELION_T_BURN_KEV,
        HELION_Z_EFF_0,
    )
    from physics.helion.reactivity import sigma_v_dhe3

    sv_dhe3_100_keV = sigma_v_dhe3(100.0)

    return [
        (
            "Plasma & Compression",
            [
                ("Design burn temperature", f"{HELION_T_BURN_KEV:.0f} keV"),
                ("Peak magnet field (β=1 limit)", f"{HELION_B_MAX_T:.0f} T"),
                ("Initial Z_eff (50/50 D–He³)", f"{HELION_Z_EFF_0:.2f}"),
            ],
        ),
        (
            "Reactivity & Fuel",
            [
                ("D–He³ reactivity @ 100 keV", f"{sv_dhe3_100_keV:.2e} cm³/s"),
                ("Fuel mix", "50/50 D–He³ (fixed)"),
                ("Model type", "Point model"),
            ],
        ),
        (
            "Materials & Lifetime",
            [
                ("First-wall DPA limit", f"{DPA_COIL_LIMIT:.0f} dpa"),
                ("Core lifetime horizon", "1.0 yr"),
                ("Instability / MHD modes", "Not modeled"),
            ],
        ),
    ]


def render_theoretical_limits_helion(*, key_suffix: str = "helion") -> None:
    """Static Helion theoretical limits in a grouped, collapsible panel."""
    groups = _helion_limit_groups()
    n = _count_limit_rows(groups)
    _render_limits_panel(
        groups,
        expander_label=f"⚠ Theoretical Limits ({n})",
        key=f"limits_{key_suffix}",
    )


def render_helion_model_limitations_panel(*, key_suffix: str = "helion") -> None:
    """
    Model assumptions and limitations — Helion-specific summary panel.

    Matches PWR assumptions expander placement/style (sidebar reference panels).
    """
    items = [
        "Zero-dimensional point model — no spatial flux or FRC geometry (A1).",
        "Fixed 50/50 D–He³ fuel mix by number density (A6).",
        "τ_E computed from [H-11] (τ_N = C_τ·r_s²/ρ_i, τ_E ≈ τ_N); burn hold bounded by computed τ_E (A7).",
        "No MHD instability, tilt, or transport physics — β>1 flagged only.",
        "η_DEC = 0.80 fixed proprietary constant with UI disclaimer — not user-editable ([H-15], §2d).",
    ]
    with st.expander(
        f"Model assumptions and limitations ({len(items)})",
        expanded=False,
        key=f"helion_limits_{key_suffix}",
    ):
        parts: list[str] = []
        for idx, text in enumerate(items, start=1):
            parts.append(
                f'<div class="assump-item">'
                f'<span class="assump-num">{idx}.</span>'
                f'<span class="assump-text">{text}</span>'
                f"</div>"
            )
        parts.append(
            '<p style="font-size:0.68rem;color:#7a8fa6;margin:0.5rem 0 0;">'
            "Educational twin only — not a design or licensing tool.</p>"
        )
        st.markdown("".join(parts), unsafe_allow_html=True)



def render_assumptions_side_panel(
    reactor: str,
    section: str,
    *,
    key_suffix: str | None = None,
) -> None:
    """
    Assumptions active for the current reactor type and view section.

    Numbered 1…N sequentially for this view (SPEC ids shown as secondary refs).

    Args:
        reactor: 'PWR' or 'Helion' (or label containing those tokens)
        section: transient | lifetime | strategic | operational | pulse
        key_suffix: unique Streamlit widget key suffix
    """
    rows = assumptions_for_view(reactor, section)
    context = section_context(reactor, section)
    suffix = key_suffix or f"{reactor}_{section}".lower().replace(" ", "_")
    label = f"Assumptions ({len(rows)})"

    with st.expander(label, expanded=False, key=f"assump_{suffix}"):
        if context:
            st.caption(context)
        if not rows:
            st.caption("No assumptions tagged for this view.")
            return
        parts: list[str] = []
        for idx, row in enumerate(rows, start=1):
            parts.append(
                f'<div class="assump-item">'
                f'<span class="assump-num">{idx}.</span>'
                f'<span class="assump-text">{row["text"]}'
                f'<span class="assump-ref"> · SPEC {row["id"]}</span></span>'
                f"</div>"
            )
        parts.append(
            '<p style="font-size:0.68rem;color:#7a8fa6;margin:0.5rem 0 0;">'
            "Simplifying rules that apply to this reactor and view.</p>"
        )
        st.markdown("".join(parts), unsafe_allow_html=True)


def render_side_reference_panels(reactor: str, section: str) -> None:
    """Theoretical limits only — assumptions live on the homepage."""
    inject_dark_theme()
    key_suffix = f"{reactor}_{section}".lower().replace(" ", "_")
    tag = "Helion" if reactor.upper().startswith("HELION") or reactor == "Helion" else "PWR"
    if tag == "Helion":
        render_theoretical_limits_helion(key_suffix=key_suffix)
    else:
        render_theoretical_limits_pwr(key_suffix=key_suffix)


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
        keff = f"{1.0 / (1.0 - rho_tot):.4f}" if abs(rho_tot) < 0.99 else "∞"

    p_elec = snapshot.get("P_elec_MW", 0.0)
    dbtt = snapshot.get("delta_DBTT", 0.0)

    cards = [
        ("Fuel state", f"{fuel_pct:.1f} %", fuel_pct),
        ("Thermal efficiency", f"{eta:.1f} %", eta),
        ("Xe-135 poison", f"{rho_xe_pcm:.0f} pcm", min(100.0, rho_xe_pcm / 30.0)),
        ("k-effective", keff, None),
        ("Electrical power", f"{p_elec:.0f} MW", min(100.0, p_elec / 12.0)),
        ("Vessel Embrittlement", f"{dbtt:.1f} °C", min(100.0, dbtt / 80.0 * 100)),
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
            render_plotly_chart(fig, width="stretch", key=None)
