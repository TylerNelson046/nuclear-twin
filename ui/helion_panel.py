# ui/helion_panel.py — Helion narrative chart helpers and pulse KPIs.
# Data flow: UI → sim_runner → physics/helion only. No physics math in this module.

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import plotly.graph_objects as go
import streamlit as st

from ui.slider_help import ranged_slider
from plotly.subplots import make_subplots

import config as cfg
from solvers.helion_modes import EXPERIMENTAL, POLARIS
from physics.helion.dispute import LacknerDispute, evaluate_lackner_dispute
from physics.helion.equilibrium import avg_beta, quasineutrality
from physics.helion.single_pulse import (
    PulsePhaseId,
    plasma_volume,
    power_snapshot,
    display_state_for_kpi,
    unpack,
)
from physics.helion.stability import evaluate_stability_proxies
from physics.helion.transport import confinement_time, gyroradius_deuteron
from sim_runner import SinglePulseRunResult, cycle_budget_for
from ui.info_blurbs import blurb
from ui.theme import COLORS, apply_plotly_theme, inject_dark_theme, render_plotly_chart

# ---------------------------------------------------------------------------
# SPEC Step 8 audit maps (§2b sliders, §2c KPIs) — authoritative reference

SLIDER_DRIVER_MAP: tuple[tuple[str, str, str], ...] = (
    ("Fill density", "n₀", "Initial inventories; sets conserved N (§2b)"),
    ("Magnet strength", "B_w,peak", "Peak compression field → [H-6] (§2b)"),
    ("Pulse speed", "v_merge", "Merge KE → T_i,0 ≈ ⅓ m_i v_merge²/k_B (§2b)"),
    ("Pulse offset", "f_merge", "Merge-symmetry efficiency on T_i,0 / T_i:T_e split (§2b, §7)"),
    ("Compression hold", "t_hold", "Burn window duration; bounded by τ_E (§2b)"),
)

# User-facing labels and help keys — keyed by stable §2c audit id.
HELION_KPI_DISPLAY_BY_KEY: dict[str, tuple[str, str]] = {
    "Q_eng": ("Q eng", "helion_kpi_q_eng_detail"),
    "Q_sci": ("Q sci", "helion_kpi_q_sci"),
    "T_i": ("Ion Temp", "helion_kpi_t_i"),
    "T_i / T_e": ("Ion vs Electron Temp Ratio", "helion_kpi_ti_te"),
    "T_e": ("Electron Temp", "helion_kpi_t_e"),
    "n_e": ("Electron Density", "helion_kpi_n_e"),
    "⟨β⟩": ("Plasma Beta", "helion_kpi_beta"),
    "x_s": ("Separatrix Ratio", "helion_kpi_x_s"),
    "ρ_i": ("Ion Gyroradius", "helion_kpi_rho_i"),
    "τ_E": ("Confinement Time", "helion_kpi_tau_e"),
    "P_fus": ("Fusion Power", "helion_kpi_p_fus"),
    "P_brem": ("Radiation Loss", "helion_kpi_p_brem"),
    "P_trans": ("Transport Loss", "helion_kpi_p_trans"),
    "P_ei": ("Ion–Electron Heat Transfer", "helion_kpi_p_ei"),
    "Neutron rate": ("Neutron Rate", "helion_kpi_neutron_rate"),
    "Neutrons / pulse": ("Neutrons per Pulse", "helion_kpi_neutrons_pulse"),
    "Tritium / pulse": ("Tritium per Pulse", "helion_kpi_tritium_pulse"),
    "He3 production rate": ("He³ Production Rate", "helion_kpi_he3_rate"),
    "E_fus (pulse)": ("Fusion Energy", "helion_kpi_e_fus"),
    "s*": ("Stability Margin", "helion_kpi_s_star"),
    "Elongation": ("Elongation", "helion_kpi_elongation"),
    "Lawson Φ": ("Lawson Triple Product", "helion_kpi_lawson"),
}

# Audit tiers (internal Step 8 mapping — not shown in UI).
KPI_TIERS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Headline", ("Q_eng", "Q_sci", "T_i", "T_i / T_e")),
    ("Plasma state", ("T_e", "n_e", "⟨β⟩", "x_s", "ρ_i", "τ_E")),
    ("Power balance", ("P_fus", "P_brem", "P_trans", "P_ei")),
    ("Outputs", ("Neutron rate", "Neutrons / pulse", "Tritium / pulse", "He3 production rate", "E_fus (pulse)")),
    ("Stability", ("s*", "Elongation", "Lawson Φ")),
)

# UI collapsible sections (display order).
KPI_UI_SECTIONS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("Energy Balance", "helion_section_energy_balance", ("P_fus", "P_brem", "P_trans", "P_ei")),
    (
        "Plasma State",
        "helion_section_plasma_state",
        ("T_e", "n_e", "⟨β⟩", "x_s", "ρ_i", "τ_E"),
    ),
    (
        "Reaction Accounting",
        "helion_section_reaction",
        ("Neutron rate", "Neutrons / pulse", "Tritium / pulse", "He3 production rate", "E_fus (pulse)"),
    ),
    ("Stability", "helion_section_stability", ("s*", "Elongation")),
)

_HEADLINE_KPI_KEYS: tuple[str, ...] = ("Q_eng", "T_i", "T_i / T_e", "Lawson Φ")

_HEADLINE_KPI_BLURBS: dict[str, str] = {
    "Q_eng": "helion_kpi_q_eng_detail",
    "T_i": "helion_kpi_t_i_peak",
    "T_i / T_e": "helion_kpi_ti_te",
    "Lawson Φ": "helion_kpi_lawson",
}

_KPI_EQUATION_BY_KEY: dict[str, str] = {
    "Q_eng": "[H-15] E_recovered / E_cap (headline)",
    "Q_sci": "[H-15] E_fus / W_in",
    "T_i": "§2a state / [H-7]",
    "T_i / T_e": "§2a live ratio — load-bearing, contested (R7); never assumed equal",
    "T_e": "§2a state / [H-8]",
    "n_e": "[H-1] quasineutrality",
    "⟨β⟩": "[H-2] average-beta",
    "x_s": "[H-2] r_s / r_w",
    "ρ_i": "[H-11] thermal deuteron gyroradius",
    "τ_E": "[H-11] confinement time",
    "P_fus": "[H-13] fusion power density [W/m³]",
    "P_brem": "[H-10] bremsstrahlung",
    "P_trans": "[H-11] transport losses",
    "P_ei": "[H-9] equipartition",
    "Neutron rate": "[H-14] ⟨dN_n/dt⟩ (pulse avg)",
    "Neutrons / pulse": "[H-14] ΔN_n_cum",
    "Tritium / pulse": "[H-14] ΔN_T_cum",
    "He3 production rate": "[H-14] dN_He3_bred/dt",
    "E_fus (pulse)": "§2a E_fus_cum / [H-13]",
    "s*": "[H-16] stability proxy",
    "Elongation": "[H-16] l_s/(2·r_s)",
    "Lawson Φ": "[H-17] n_i·T_i·τ_E",
}

KPI_EQUATION_MAP: tuple[tuple[str, str], ...] = tuple(
    (key, _KPI_EQUATION_BY_KEY[key])
    for _, tier_keys in KPI_TIERS
    for key in tier_keys
)

_KPI_DISPLAY_LOOKUP: dict[str, tuple[str, str]] = dict(HELION_KPI_DISPLAY_BY_KEY)

# Session-state keys for the five §2b sliders (no other driver sliders permitted).
_SLIDER_KEYS = (
    "helion_fill_density",
    "helion_magnet_strength",
    "helion_pulse_speed",
    "helion_pulse_offset",
    "helion_compression_hold_us",
)

_RESULT_KEY_C = "helion_mode_c_result"


@dataclass(frozen=True)
class BurnPeakDiagnostics:
    """§2a state + §2c derived diagnostics at peak fusion power during burn."""

    t_s: float
    T_i_keV: float
    T_e_keV: float
    Ti_over_Te: float
    n_e_m3: float
    beta: float
    x_s: float
    rho_i_m: float
    tau_E_s: float
    P_fus_Wm3: float
    P_brem_Wm3: float
    P_trans_Wm3: float
    P_ei_Wm3: float
    lawson: float
    s_star: float
    elongation: float
    neutron_rate_s: float
    N_neutrons_pulse: float
    N_tritium_pulse: float
    E_fus_J: float
    he3_prod_rate_s: float
    Q_sci: float
    Q_eng: float
    stability_warnings: tuple[str, ...]


def _fmt_sci(v: float, places: int = 3) -> str:
    if not math.isfinite(v):
        return "—"
    if abs(v) >= 1e4 or (v != 0.0 and abs(v) < 1e-2):
        return f"{v:.{places}e}"
    return f"{v:.{places}f}"


def _init_session_state() -> None:
    defaults = {
        "helion_profile": POLARIS.key,
        "helion_fill_density": cfg.HELION_FILL_DENSITY_NOMINAL,
        "helion_magnet_strength": cfg.HELION_B_W_PEAK_NOMINAL,
        "helion_pulse_speed": cfg.HELION_V_MERGE_NOMINAL,
        "helion_pulse_offset": cfg.HELION_F_MERGE_NOMINAL,
        "helion_compression_hold_us": cfg.HELION_T_HOLD_NOMINAL * 1e6,
        "helion_eta_dec": EXPERIMENTAL.exposed_constants["eta_DEC"].default,
        "helion_e_cap": EXPERIMENTAL.exposed_constants["E_cap"].default,
        "helion_r_w": EXPERIMENTAL.exposed_constants["r_w"].default,
        # HelionTwoModeSpec.md §3.2 Exploration levers used by beat-④ charts.
        "helion_lever_eta_recover": cfg.ETA_RECOVER_DEFAULT,
        "helion_lever_eta_circuit": cfg.ETA_CIRCUIT_DEFAULT,
        "helion_lever_ti_te": cfg.TI_TE_RATIO_FLOOR,
        "helion_lever_f_rep": cfg.F_REP_DEFAULT_HZ,
        "helion_sys_overhead_magnet_mw": cfg.HELION_SYS_OVERHEAD_MAGNET_MW,
        "helion_sys_overhead_controls_mw": cfg.HELION_SYS_OVERHEAD_CONTROLS_MW,
        "helion_sys_overhead_grid_mw": cfg.HELION_SYS_OVERHEAD_GRID_MW,
        _RESULT_KEY_C: None,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def _ss_get(key: str, default=None):
    """session_state read that works under AppTest (no ``.get`` method there)."""
    if key in st.session_state:
        return st.session_state[key]
    return default


def _eta_frac_from_session(key: str, default_frac: float) -> float:
    """Read an efficiency session value as a 0–1 fraction (supports % widget storage)."""
    raw = _ss_get(key, default_frac)
    try:
        raw_f = float(raw)
    except (TypeError, ValueError):
        return float(default_frac)
    # Percent widget storage is > 1 (e.g. 95); legacy / test fractions stay ≤ 1.
    if raw_f > 1.0:
        return raw_f / 100.0
    return raw_f


def _peak_burn_index(result: SinglePulseRunResult) -> int:
    """Index of maximum P_fus during the burn phase."""
    schedule = result.schedule
    best_k = 0
    best_pfus = -1.0
    inventory = None
    V_0 = None
    from physics.helion.single_pulse import ParticleInventory

    inventory = ParticleInventory.from_state(result.y0)
    st0 = unpack(result.y0)
    V_0 = plasma_volume(st0["r_s"], st0["l_s"])

    for k, tk in enumerate(result.t):
        if schedule.phase_at(float(tk)) != PulsePhaseId.BURN:
            continue
        snap = power_snapshot(
            result.y[:, k], schedule, float(tk), cfg.HELION_R_W, V_0, inventory,
        )
        if snap.P_fus_total > best_pfus:
            best_pfus = snap.P_fus_total
            best_k = k
    return best_k


def extract_burn_peak_diagnostics(result: SinglePulseRunResult) -> BurnPeakDiagnostics:
    """Compute §2c diagnostics at peak fusion during burn (UI-facing, no fudge factors).

    Burn-peak T_i/T_e use :func:`display_state_for_kpi` — [H-4] projection gated to
    near-equilibrium samples.  On-manifold (compression end, burn-start) the [H-4]
    closure applies; off-manifold (lossy fixed-B hold) raw [H-7]/[H-8] T_i is reported
    because particle loss breaks the pressure-balance assumption (Phase-8.5 diagnosis).
    The ODE and σv always use the integrated raw state; this gate is display-only.
    """
    k = _peak_burn_index(result)
    tk = float(result.t[k])
    B_w = result.schedule.B_w(tk)
    yk = display_state_for_kpi(result.y[:, k], B_w, cfg.HELION_R_W)
    plasma = unpack(yk)
    schedule = result.schedule

    from physics.helion.fusion_power import product_rates
    from physics.helion.single_pulse import ParticleInventory

    inventory = ParticleInventory.from_state(result.y0)
    st0 = unpack(result.y0)
    V_0 = plasma_volume(st0["r_s"], st0["l_s"])
    snap = power_snapshot(yk, schedule, tk, cfg.HELION_R_W, V_0, inventory)
    V_peak = plasma_volume(plasma["r_s"], plasma["l_s"])
    prods = product_rates(plasma["n_D"], plasma["n_He3"], plasma["n_T"], plasma["T_i"], V_peak)

    n_i = plasma["n_D"] + plasma["n_He3"] + plasma["n_T"]
    # [H-1] volume-averaged n̄_e from §2a species densities (same as [H-4] kinetic side)
    n_e = quasineutrality(plasma["n_D"], plasma["n_He3"], plasma["n_T"])
    r_s = plasma["r_s"]
    x_s = r_s / cfg.HELION_R_W
    beta = avg_beta(r_s, cfg.HELION_R_W)
    rho_i = gyroradius_deuteron(plasma["T_i"], B_w)
    tau_E = confinement_time(r_s, plasma["T_i"], B_w)
    lawson = n_i * plasma["T_i"] * tau_E

    stab = evaluate_stability_proxies(
        r_s, plasma["l_s"], plasma["T_i"], B_w, n_i=n_i, tau_E=tau_E,
    )

    # Use the run's OWN resolved §2d constants (Experimental overrides or locked
    # Polaris values) so the headline Q_eng matches the active profile — never cfg
    # defaults. cycle_budget_for is the single seam that reads result.constants.
    budget = cycle_budget_for(result)

    E_fus = float(result.y[8, -1] - result.y[8, 0])
    N_n = float(result.y[9, -1] - result.y[9, 0])
    N_T = float(result.y[10, -1] - result.y[10, 0])
    t_pulse = float(result.t[-1] - result.t[0])
    neutron_rate = N_n / t_pulse if t_pulse > 0.0 else float("nan")

    Ti_over_Te = plasma["T_i"] / plasma["T_e"] if plasma["T_e"] > 0.0 else float("inf")

    return BurnPeakDiagnostics(
        t_s=tk,
        T_i_keV=plasma["T_i"],
        T_e_keV=plasma["T_e"],
        Ti_over_Te=Ti_over_Te,
        n_e_m3=n_e,
        beta=beta,
        x_s=x_s,
        rho_i_m=rho_i,
        tau_E_s=tau_E,
        P_fus_Wm3=snap.P_fus_total,
        P_brem_Wm3=snap.P_brem,
        P_trans_Wm3=snap.P_trans_i + snap.P_trans_e,
        P_ei_Wm3=snap.P_ei,
        lawson=lawson,
        s_star=stab.s_star,
        elongation=stab.elongation,
        neutron_rate_s=neutron_rate,
        N_neutrons_pulse=N_n,
        N_tritium_pulse=N_T,
        E_fus_J=E_fus,
        he3_prod_rate_s=float(prods.dN_He3_bred_dt),
        Q_sci=budget.Q_sci,
        Q_eng=budget.Q_eng,
        stability_warnings=stab.warnings,
    )


def _kpi_values_by_key(diag: BurnPeakDiagnostics) -> dict[str, tuple[str, str]]:
    """Formatted display values and units for all pulse KPIs."""
    return {
        "T_i": (f"{diag.T_i_keV:.2f}", "keV"),
        "T_e": (f"{diag.T_e_keV:.2f}", "keV"),
        "T_i / T_e": (f"{diag.Ti_over_Te:.2f}", "—"),
        "n_e": (_fmt_sci(diag.n_e_m3), "m⁻³"),
        "⟨β⟩": (f"{diag.beta:.3f}", "—"),
        "x_s": (f"{diag.x_s:.3f}", "—"),
        "ρ_i": (_fmt_sci(diag.rho_i_m, 2), "m"),
        "τ_E": (_fmt_sci(diag.tau_E_s, 2), "s"),
        "P_fus": (_fmt_sci(diag.P_fus_Wm3, 2), "W/m³"),
        "P_brem": (_fmt_sci(diag.P_brem_Wm3, 2), "W/m³"),
        "P_trans": (_fmt_sci(diag.P_trans_Wm3, 2), "W/m³"),
        "P_ei": (_fmt_sci(diag.P_ei_Wm3, 2), "W/m³"),
        "Lawson Φ": (_fmt_sci(diag.lawson, 2), "m⁻³·keV·s"),
        "Q_sci": (
            _fmt_sci(diag.Q_sci, 2) if math.isfinite(diag.Q_sci) else "—",
            "—",
        ),
        "Q_eng": (
            f"{diag.Q_eng:.3f}" if math.isfinite(diag.Q_eng) else "—",
            "—",
        ),
        "Neutron rate": (_fmt_sci(diag.neutron_rate_s, 2), "s⁻¹"),
        "Neutrons / pulse": (_fmt_sci(diag.N_neutrons_pulse, 2), "—"),
        "Tritium / pulse": (_fmt_sci(diag.N_tritium_pulse, 2), "—"),
        "He3 production rate": (_fmt_sci(diag.he3_prod_rate_s, 2), "s⁻¹"),
        "s*": (f"{diag.s_star:.2f}", "—"),
        "Elongation": (f"{diag.elongation:.2f}", "—"),
        "E_fus (pulse)": (_fmt_sci(diag.E_fus_J, 2), "J"),
    }


def _format_metric_value(val: str, unit: str) -> str:
    if unit and unit != "—":
        return f"{val} {unit}"
    return val


def _section_column_count(n_metrics: int) -> int:
    """One KPI per column — full-width row for every collapsible section."""
    return max(1, n_metrics)


def _frac_to_pct_tenths(frac: float) -> float:
    """Convert 0–1 fraction to percent with 0.1 precision (0.975 → 97.5, not 98).

    ``int(round(0.975 * 100))`` banker's-rounds to 98 — forbidden for the
    ETA_CIRCUIT_SLIDER_MAX display bound.
    """
    return round(float(frac) * 1000.0) / 10.0


def _render_eta_circuit_slider() -> float:
    """Circuit round-trip recovery slider [H-15], labelled in % (cross-family convention).

    Demonstrated ceiling is ETA_CIRCUIT_MAX (0.95 / 95%); the slider may go to
    ETA_CIRCUIT_SLIDER_MAX (0.975 / 97.5%) and that beyond-demonstrated band is labelled.
    """
    key = "helion_lever_eta_circuit"
    raw = _ss_get(key, cfg.ETA_CIRCUIT_DEFAULT)
    try:
        raw_f = float(raw)
    except (TypeError, ValueError):
        raw_f = float(cfg.ETA_CIRCUIT_DEFAULT)
    # Migrate legacy 0–1 fraction storage to percent widget storage.
    if raw_f <= 1.0:
        st.session_state[key] = _frac_to_pct_tenths(raw_f)
    elif abs(raw_f - round(raw_f)) < 1e-12:
        # Legacy integer percent (e.g. 90) — keep as float tenths.
        st.session_state[key] = float(int(round(raw_f)))
    lo_pct = _frac_to_pct_tenths(cfg.ETA_CIRCUIT_FLOOR)
    hi_pct = _frac_to_pct_tenths(cfg.ETA_CIRCUIT_SLIDER_MAX)  # 97.5 exactly
    demo_pct = _frac_to_pct_tenths(cfg.ETA_CIRCUIT_MAX)  # 95.0
    if abs(hi_pct - 97.5) > 1e-9:
        raise RuntimeError(f"η_circuit slider max must be 97.5%, got {hi_pct}")
    ranged_slider(
        "η_circuit — Magnetic circuit recovery [%]",
        min_value=float(lo_pct),
        max_value=float(hi_pct),
        step=0.5,
        key=key,
        format="%.1f%%",
        help=(
            "Magnetic circuit recovery (η_circuit) — round-trip magnetic energy "
            f"returned to the capacitors [H-15]. Demonstrated ceiling {demo_pct:g}% "
            f"(S10); slider may go to {hi_pct:g}% (beyond demonstrated / hypothetical). "
            "Exploration-only — never moves the Faithful baseline (Decision 8)."
        ),
    )
    frac = float(st.session_state[key]) / 100.0
    if frac > float(cfg.ETA_CIRCUIT_MAX) + 1e-12:
        st.caption(
            f"Beyond demonstrated ceiling ({demo_pct:g}%, S10) — hypothetical range only."
        )
    else:
        st.caption(f"Demonstrated band ≤ {demo_pct:g}% (S10).")
    return frac


def render_helion_pulse_kpis(
    diag: BurnPeakDiagnostics,
    *,
    hide_q_eng_headline: bool = False,
    show_density_anchor_headline: bool = False,
) -> None:
    """Headline KPI bubbles plus collapsible detail sections.

    Every metric carries its plain-language explanation as a hover tooltip, and every
    collapsible section is introduced by its own one-line description — both sourced from
    ``ui.info_blurbs`` via the blurb keys already registered in
    ``HELION_KPI_DISPLAY_BY_KEY`` / ``KPI_UI_SECTIONS``. Display only; no physics here.

    ``show_density_anchor_headline`` (Phase E) surfaces the calibrated density / Lawson
    anchor at the headline, not only inside the collapsed Plasma State expander.
    """
    values_by_key = _kpi_values_by_key(diag)

    headline_keys = (
        tuple(k for k in _HEADLINE_KPI_KEYS if not (hide_q_eng_headline and k == "Q_eng"))
    )
    cols = st.columns(max(1, len(headline_keys)))
    for col, audit_key in zip(cols, headline_keys):
        display_name, blurb_key = HELION_KPI_DISPLAY_BY_KEY[audit_key]
        val, unit = values_by_key[audit_key]
        with col:
            st.metric(
                display_name,
                _format_metric_value(val, unit),
                help=blurb(_HEADLINE_KPI_BLURBS.get(audit_key, blurb_key)) or None,
            )

    if show_density_anchor_headline:
        # Headline chip (Phase E) — calibrated density / Lawson anchor, not buried.
        n_e_val, n_e_unit = values_by_key.get("n_e", ("—", ""))
        st.markdown(
            f'<span style="display:inline-block;margin:0.35rem 0 0.6rem;padding:0.25rem '
            f'0.65rem;border:1px solid #3a5068;border-radius:4px;font-size:0.82rem;'
            f'color:#c5d4e3;background:rgba(79,209,237,0.10);">'
            f'<strong>Calibrated anchor</strong> · n_e = '
            f'{_format_metric_value(n_e_val, n_e_unit)} · '
            f'{blurb("helion_density_anchor")}</span>',
            unsafe_allow_html=True,
        )

    for section_title, section_blurb_key, section_keys in KPI_UI_SECTIONS:
        with st.expander(section_title, expanded=False):
            section_note = blurb(section_blurb_key)
            if section_note:
                st.caption(section_note)
            n_cols = _section_column_count(len(section_keys))
            metric_cols = st.columns(n_cols)
            for idx, audit_key in enumerate(section_keys):
                display_name, blurb_key = HELION_KPI_DISPLAY_BY_KEY[audit_key]
                val, unit = values_by_key[audit_key]
                with metric_cols[idx % n_cols]:
                    st.metric(
                        display_name,
                        _format_metric_value(val, unit),
                        help=blurb(blurb_key) or None,
                    )
            if "n_e" in section_keys and not show_density_anchor_headline:
                # Visible chip (R5) — not tooltip-only.
                st.markdown(
                    f'<span style="display:inline-block;margin-top:0.35rem;padding:0.2rem '
                    f'0.55rem;border:1px solid #3a5068;border-radius:4px;font-size:0.78rem;'
                    f'color:#c5d4e3;background:rgba(79,209,237,0.08);">'
                    f'{blurb("helion_density_anchor")}</span>',
                    unsafe_allow_html=True,
                )


# Back-compat alias for in-module callers.
_render_pulse_diagnostics = render_helion_pulse_kpis


def _styled_figure(fig: go.Figure, *, height: int = 420, title: str | None = None) -> go.Figure:
    if title:
        fig.update_layout(title=dict(text=title, font=dict(size=13, color=COLORS["muted"])))
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor=COLORS["panel"],
        showlegend=True,
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=COLORS["muted"], size=10)),
    )
    fig.update_xaxes(gridcolor=COLORS["border"], zerolinecolor=COLORS["border"])
    fig.update_yaxes(gridcolor=COLORS["border"], zerolinecolor=COLORS["border"])
    return apply_plotly_theme(fig, height=height)


def _render_lackner_dispute() -> None:
    """§5.3 dispute plot — the Lackner critique rendered from our own [H-9]/[H-13].

    Parametric (not from the run trajectory): sweeps T_i at burn density with T_e fixed
    by the assumed gain ratio T_i/T_e = TI_TE_RATIO_CEILING (the contested Kirtley &
    Milroy value, S6), and compares the equipartition drain P_ei [H-9] to fusion power
    P_fus [H-13]. Row 1 shows both power densities (log-y) with the P_ei>P_fus gap
    shaded; row 2 shows P_ei/P_fus with Lackner's published S5 markers (~10× @100 keV,
    ~100× @40 keV) as external reference diamonds. This is the dispute rendered from the
    engine — not a device claim (HelionTwoModeSpec.md §5.3, FaithfulHelionSpec.md §1).
    """
    d: LacknerDispute = evaluate_lackner_dispute()
    Ti = d.T_i_keV

    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True,
        subplot_titles=(
            "Heat Transfer vs Fusion Power — swept across ion temperature",
            "Heat Transfer / Fusion Power — swept across ion temperature",
        ),
        vertical_spacing=0.13,
    )
    fig.add_trace(
        go.Scatter(x=Ti, y=d.P_fus_Wm3, name="Fusion Power",
                   line=dict(color="#e74c3c", width=2)),
        row=1, col=1,
    )
    fig.add_trace(
        go.Scatter(x=Ti, y=d.P_ei_Wm3, name="Heat Transfer",
                   line=dict(color=COLORS["cyan"], width=2),
                   fill="tonexty", fillcolor="rgba(79,209,237,0.12)"),
        row=1, col=1,
    )
    fig.add_trace(
        go.Scatter(x=Ti, y=d.ratio_array, name="Heat Transfer / Fusion",
                   line=dict(color=COLORS["orange"], width=2)),
        row=2, col=1,
    )
    fig.add_hline(y=1.0, line=dict(color=COLORS["muted"], width=1, dash="dot"),
                  annotation_text="Equal", annotation_position="bottom right",
                  row=2, col=1)
    ref_Ti = [d.ref_40keV[0], d.ref_100keV[0]]
    ref_pub = [d.ref_40keV[1], d.ref_100keV[1]]
    fig.add_trace(
        go.Scatter(x=ref_Ti, y=ref_pub, mode="markers+text",
                   name="Lackner reference",
                   text=["~100× (40 keV)", "~10× (100 keV)"], textposition="top center",
                   textfont=dict(color=COLORS["muted"], size=10),
                   marker=dict(symbol="diamond", size=12, color=COLORS["green"],
                               line=dict(color=COLORS["bg"], width=1))),
        row=2, col=1,
    )
    fig.update_yaxes(title_text="Power density [W/m³]", type="log", row=1, col=1)
    fig.update_yaxes(title_text="Ratio", type="log", row=2, col=1)
    fig.update_xaxes(title_text="Ion Temp [keV]", row=2, col=1)
    _styled_figure(fig, height=520, title="The Dispute: Heat Transfer vs Fusion Across Ion Temperature")
    render_plotly_chart(fig, use_container_width=True)
    st.caption(
        "**How to read this:** the shaded gap in the top panel is how far ion→electron "
        "heat transfer ([H-9]) outruns fusion power ([H-13]) at each ion temperature. "
        "Below, the same thing as a ratio: anywhere it sits above the dotted *Equal* "
        "line, the drain that collapses T_i/T_e is winning. The green diamonds are "
        "Lackner's own published figures (S5) — our engine lands on them independently, "
        "which is the point: this is the critique reproduced, not asserted."
    )


_LEVER_SLIDER_LABELS: dict[str, str] = {
    "L1": "η_recover — Recovery Efficiency",
    "L2": "f_rep — Repetition Rate",
    "L3": "T_i/T_e — Ion vs Electron Temp Ratio",
    "η_circuit": "η_circuit — Magnetic Circuit Recovery",
}


def render_helion_panel(*, include_sidebar: bool = True) -> None:
    """Helion panel — thin entry to the Phase E Lackner exhibit.

    Presentation only: one question, one Faithful ledger, Faithful vs favorable
    assumptions, contested levers, gap table, conclusion. Physics engine and
    honest-framing gates are unchanged. Cadence / recovery-approach / system-power
    panels are not mounted (left on disk for Phase F).
    """
    inject_dark_theme()
    _init_session_state()

    if include_sidebar:
        with st.sidebar:
            from ui.helion_sections import render_helion_narrative_sidebar

            render_helion_narrative_sidebar()

    from ui.helion_sections import render_helion_narrative

    render_helion_narrative()


def audit_mapping_tables() -> dict[str, Any]:
    """Return §2b/§2c mapping tables for tests and documentation."""
    return {
        "sliders": [{"slider": s, "driver": d, "coupling": c} for s, d, c in SLIDER_DRIVER_MAP],
        "kpis": [{"kpi": k, "equation": eq} for k, eq in KPI_EQUATION_MAP],
        "slider_session_keys": list(_SLIDER_KEYS),
    }
