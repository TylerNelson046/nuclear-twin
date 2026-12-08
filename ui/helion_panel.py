# ui/helion_panel.py — FaithfulHelionSpec.md Step 8–9 UI (Modes A, B, C).
# Data flow: UI → sim_runner → physics/helion only. No physics math in this module.

from __future__ import annotations

import datetime
import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import config as cfg
from .helion_cadence_sweep import (
    CROSSOVER_RATIO,
    CADENCE_SWEEP_DISCLAIMER,
    CadenceSweepResult,
    sweep_cadence,
)
from .helion_eta_dec_sweep import (
    BREAKEVEN_Q_ENG,
    ETA_DEC_SWEEP_DISCLAIMER,
    ETA_DEC_THEORETICAL_MAX,
    HELION_CLAIMED_ETA_DEC,
    EtaDecSweepResult,
    sweep_eta_dec,
)
from .helion_system_power import (
    HELION_OPERATING_F_REP_HZ,
    SYSTEM_POWER_DISCLAIMER,
    SystemOverhead,
    SystemPowerResult,
    compute_system_power,
    default_system_overhead,
)
from .helion_recovery_sweep import (
    APPROACH_CURVE_CAPTION,
    APPROACH_CURVE_DISCLAIMER,
    RecoverySweepResult,
    TARGET_Q_ENG,
    sweep_recovery,
)
from .helion_two_axis_readout import (
    ETA_CIRCUIT_DISCLAIMER,
    FUSION_DELTA_NOTE,
    Q_ENG_COLD_NOTE,
    Q_ENG_ENGINEERING_NOTE,
    Q_SCI_FUSION_AXIS_NOTE,
    TWO_AXIS_THRESHOLD_CAPTION,
    TwoAxisGainReadout,
    build_two_axis_readout,
)
from .helion_lever_cards import (
    ETA_RECOVER_CEILING,
    ETA_RECOVER_DEFAULT,
    EXPLORATION_BANNER,
    F_REP_CEILING_HZ,
    KPI_STRIP_CAPTION,
    L3_CONTESTABILITY_LABEL,
    LEVER_CARDS,
    P_BREM_DIAGNOSTIC_CAPTION,
    TI_TE_RATIO_CEILING,
    TI_TE_RATIO_FLOOR,
    kpi_strip,
    lever_contributions,
    lever_sensitivities,
    l4_fuel_inventory_readout,
)
from helion_modes import EXPERIMENTAL, POLARIS, ModeProfile, effective_constants, get_profile
from helion_params import LifetimeParams, MultiPulseParams, SinglePulseParams
from helion_presets import HELION_SCENARIO_PRESETS, ScenarioPreset, get_preset
from physics.helion.dispute import LacknerDispute, evaluate_lackner_dispute
from physics.helion.gain import DualGain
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
from sim_runner import (
    LifetimeRunBundle,
    MultiPulseRunResult,
    SinglePulseRunResult,
    cycle_budget_for,
    dual_gain_for,
    run_mode_a,
    run_mode_b,
    run_mode_c,
    run_preset,
)
from ui.helion_net_energy_bar import render_net_energy_bar
from ui.info_blurbs import blurb, render_chart_title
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
    "P_fus": "[H-13] fusion power density",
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

_MODE_SINGLE = "Single Pulse"
_MODE_MULTI = "MultiPulse"
_MODE_LIFETIME = "Lifetime"
_MODES = (_MODE_SINGLE, _MODE_MULTI, _MODE_LIFETIME)

# Fidelity profiles (helion_modes §2b/§2d) — orthogonal to the run-mode radio.
# Default is Polaris (faithful); Experimental is the what-if layer. Labels are the
# user-facing radio options; the map carries them back to ModeProfile keys.
_PROFILE_LABELS: dict[str, str] = {
    POLARIS.key: "Helion Polaris",
    EXPERIMENTAL.key: "Experimental",
}
_PROFILE_BY_LABEL: dict[str, ModeProfile] = {
    _PROFILE_LABELS[POLARIS.key]: POLARIS,
    _PROFILE_LABELS[EXPERIMENTAL.key]: EXPERIMENTAL,
}

# §2b core sliders: panel session key, display↔SI scale, and Streamlit render
# options. min/max/default are pulled from the ACTIVE profile's SliderSpec at render
# time (Polaris = §8 envelope, Experimental = extended), so one table serves both.
_CORE_SLIDER_UI: tuple[dict[str, Any], ...] = (
    {"field": "fill_density", "session": "helion_fill_density", "scale": 1.0, "unit": "",
     "label": "Fill Density", "step": 0.05, "fmt": None},
    {"field": "magnet_strength", "session": "helion_magnet_strength", "scale": 1.0, "unit": "T",
     "label": "Magnet Strength", "step": 0.5, "fmt": None},
    {"field": "pulse_speed", "session": "helion_pulse_speed", "scale": 1.0, "unit": "m/s",
     "label": "Merge Speed", "step": 1.0e5, "fmt": "%.1e"},
    {"field": "pulse_offset", "session": "helion_pulse_offset", "scale": 1.0, "unit": "",
     "label": "Merge Efficiency", "step": 0.05, "fmt": None},
    {"field": "compression_hold", "session": "helion_compression_hold_us", "scale": 1.0e6, "unit": "µs",
     "label": "Hold Time", "step": 1.0, "fmt": None},
)

_CONST_SLIDER_UI: dict[str, dict[str, Any]] = {
    "eta_DEC": {"session": "helion_eta_dec",
                "label": "Recovery Efficiency", "step": 0.01, "fmt": "%.2f"},
    "E_cap": {"session": "helion_e_cap",
              "label": "Capacitor Energy", "step": 1.0e5, "fmt": "%.2e"},
    "r_w": {"session": "helion_r_w",
            "label": "Wall Radius", "step": 0.05, "fmt": "%.2f"},
}

_RESULT_KEY = "helion_mode_a_result"
_LAST_RUN_KEY = "helion_mode_a_last_run"
_RESULT_KEY_B = "helion_mode_b_result"
_LAST_RUN_KEY_B = "helion_mode_b_last_run"
_RESULT_KEY_C = "helion_mode_c_result"
_LAST_RUN_KEY_C = "helion_mode_c_last_run"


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


def _scaled_plot_series(y: np.ndarray, *, unit: str) -> tuple[np.ndarray, str]:
    """Rescale large-magnitude arrays so Plotly y-axis ticks stay readable."""
    arr = np.asarray(y, dtype=float)
    if arr.size == 0:
        return arr, unit
    peak = float(np.max(np.abs(arr)))
    if peak <= 0.0 or not math.isfinite(peak):
        return arr, unit
    exp = int(math.floor(math.log10(peak)))
    if exp < 3:
        return arr, unit
    scale = 10.0 ** exp
    return arr / scale, f"{unit} (×10^{exp})"


def _render_metrics_row(
    metrics: tuple[tuple[str, str, str], ...],
) -> None:
    """Render one row of metrics; third tuple item is help text (plain or blurb key)."""
    cols = st.columns(len(metrics))
    for col, (label, value, help_key) in zip(cols, metrics):
        with col:
            help_text = blurb(help_key) or help_key
            st.metric(label, value, help=help_text)

def _params_from_session() -> SinglePulseParams:
    """Build validated §2b params from sidebar session state."""
    return SinglePulseParams(
        fill_density=float(st.session_state["helion_fill_density"]),
        magnet_strength=float(st.session_state["helion_magnet_strength"]),
        pulse_speed=float(st.session_state["helion_pulse_speed"]),
        pulse_offset=float(st.session_state["helion_pulse_offset"]),
        compression_hold=float(st.session_state["helion_compression_hold_us"]) * 1e-6,
    )


def _apply_preset_to_session(preset: ScenarioPreset) -> None:
    p = preset.params
    st.session_state["helion_fill_density"] = p.fill_density
    st.session_state["helion_magnet_strength"] = p.magnet_strength
    st.session_state["helion_pulse_speed"] = p.pulse_speed
    st.session_state["helion_pulse_offset"] = p.pulse_offset
    st.session_state["helion_compression_hold_us"] = p.compression_hold * 1e6


def _apply_helion_preset(preset_key: str) -> None:
    """on_click callback — must run before sidebar sliders bind session-state keys."""
    preset = get_preset(preset_key)
    _apply_preset_to_session(preset)
    st.session_state[_RESULT_KEY] = run_preset(preset_key)
    st.session_state[_LAST_RUN_KEY] = datetime.datetime.now().isoformat(timespec="seconds")


def _init_session_state() -> None:
    defaults = {
        "helion_mode": _MODE_SINGLE,
        "helion_profile": POLARIS.key,
        "helion_profile_label": _PROFILE_LABELS[POLARIS.key],
        "helion_fill_density": cfg.HELION_FILL_DENSITY_NOMINAL,
        "helion_magnet_strength": cfg.HELION_B_W_PEAK_NOMINAL,
        "helion_pulse_speed": cfg.HELION_V_MERGE_NOMINAL,
        "helion_pulse_offset": cfg.HELION_F_MERGE_NOMINAL,
        "helion_compression_hold_us": cfg.HELION_T_HOLD_NOMINAL * 1e6,
        "helion_eta_dec": EXPERIMENTAL.exposed_constants["eta_DEC"].default,
        "helion_e_cap": EXPERIMENTAL.exposed_constants["E_cap"].default,
        "helion_r_w": EXPERIMENTAL.exposed_constants["r_w"].default,
        # HelionTwoModeSpec.md §3.2 Exploration levers L1–L4 (lever-card sliders).
        "helion_lever_eta_recover": cfg.ETA_RECOVER_DEFAULT,
        "helion_lever_eta_circuit": cfg.ETA_CIRCUIT_DEFAULT,
        "helion_lever_ti_te": cfg.TI_TE_RATIO_FLOOR,
        "helion_lever_f_rep": cfg.F_REP_DEFAULT_HZ,
        "helion_lever_breeding": bool(cfg.BREEDING_ENABLED_DEFAULT),
        "helion_n_pulses": cfg.HELION_N_PULSES_NOMINAL,
        "helion_rep_rate_hz": cfg.HELION_F_REP_NOMINAL,
        "helion_run_duration_years": cfg.HELION_LIFETIME_YEARS_DEFAULT,
        "helion_sys_overhead_magnet_mw": cfg.HELION_SYS_OVERHEAD_MAGNET_MW,
        "helion_sys_overhead_controls_mw": cfg.HELION_SYS_OVERHEAD_CONTROLS_MW,
        "helion_sys_overhead_grid_mw": cfg.HELION_SYS_OVERHEAD_GRID_MW,
        _RESULT_KEY: None,
        _LAST_RUN_KEY: None,
        _RESULT_KEY_B: None,
        _LAST_RUN_KEY_B: None,
        _RESULT_KEY_C: None,
        _LAST_RUN_KEY_C: None,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def _render_preset_buttons() -> None:
    """One-click scenario presets in the main panel (mirrors PWR Safety Scenarios)."""
    st.markdown("**Scenario presets**")
    cols = st.columns(len(HELION_SCENARIO_PRESETS))
    for col, key in zip(cols, HELION_SCENARIO_PRESETS):
        preset = get_preset(key)
        with col:
            st.button(
                preset.name,
                key=f"helion_preset_{key}",
                on_click=_apply_helion_preset,
                args=(key,),
                help=preset.description,
                use_container_width=True,
            )


def _multi_params_from_session() -> MultiPulseParams:
    return MultiPulseParams(
        pulse=_params_from_session(),
        n_pulses=int(st.session_state["helion_n_pulses"]),
        f_rep=float(st.session_state["helion_rep_rate_hz"]),
    )


def _lifetime_params_from_session() -> LifetimeParams:
    return LifetimeParams(
        pulse=_params_from_session(),
        t_years=float(st.session_state["helion_run_duration_years"]),
        f_rep=float(st.session_state["helion_rep_rate_hz"]),
    )


def _lever_overrides_from_session() -> dict[str, float]:
    """Resolved §3.2 lever values from Exploration card session keys."""
    return {
        "eta_recover": float(st.session_state.get("helion_lever_eta_recover", cfg.ETA_RECOVER_DEFAULT)),
        "eta_circuit": float(st.session_state.get("helion_lever_eta_circuit", cfg.ETA_CIRCUIT_DEFAULT)),
        "f_rep": float(st.session_state.get("helion_lever_f_rep", cfg.F_REP_DEFAULT_HZ)),
        "ti_te_ratio": float(st.session_state.get("helion_lever_ti_te", cfg.TI_TE_RATIO_FLOOR)),
        "breeding_enabled": bool(st.session_state.get(
            "helion_lever_breeding", cfg.BREEDING_ENABLED_DEFAULT,
        )),
    }


def _active_profile() -> ModeProfile:
    """Resolve the ModeProfile chosen in the sidebar (defaults to Polaris)."""
    return get_profile(st.session_state.get("helion_profile", POLARIS.key))


def _clamp(value: float, lo: float, hi: float) -> float:
    """Clamp ``value`` into [lo, hi] (used to keep stale session values in range)."""
    return min(max(value, lo), hi)


def _render_bounded_slider(spec: Any, ui: dict[str, Any]) -> None:
    """Render one st.slider with bounds/default from a §2b/§2d spec.

    Pulls [lo, hi] (× display scale) from ``spec`` and clamps any stale session
    value into the range *before* instantiating the widget, so tightening a range
    on a profile switch never makes Streamlit raise.
    """
    scale = ui.get("scale", 1.0)
    lo, hi = spec.lo * scale, spec.hi * scale
    cur = float(st.session_state.get(ui["session"], spec.default * scale))
    st.session_state[ui["session"]] = _clamp(cur, lo, hi)
    kwargs: dict[str, Any] = {
        "min_value": lo, "max_value": hi, "step": ui["step"],
        "key": ui["session"],
    }
    if ui.get("fmt"):
        kwargs["format"] = ui["fmt"]
    st.slider(ui["label"], **kwargs)


def _render_core_sliders(profile: ModeProfile) -> None:
    """Five core driver sliders; bounds resolved from the active fidelity profile."""
    for ui in _CORE_SLIDER_UI:
        spec = profile.sliders[ui["field"]]
        _render_bounded_slider(spec, ui)


def _render_exposed_constants(profile: ModeProfile) -> None:
    """Experimental-only constant sliders (η_DEC, E_cap, r_w)."""
    st.markdown('<div class="panel-card"><h4>Advanced constants</h4>', unsafe_allow_html=True)
    for key, ui in _CONST_SLIDER_UI.items():
        _render_bounded_slider(profile.exposed_constants[key], ui)
    st.caption(
        "These overrides apply to **Single Pulse** runs only. "
        "MultiPulse and Lifetime use the default reference values."
    )
    st.markdown("</div>", unsafe_allow_html=True)


def _constant_overrides_from_session(profile: ModeProfile) -> dict[str, float] | None:
    """Live §2d overrides from the Experimental constant sliders (None under Polaris)."""
    if not profile.is_experimental:
        return None
    return {
        "eta_DEC": float(st.session_state["helion_eta_dec"]),
        "E_cap": float(st.session_state["helion_e_cap"]),
        "r_w": float(st.session_state["helion_r_w"]),
    }


def render_helion_fidelity_selector() -> ModeProfile:
    """Fidelity-mode selector — Polaris (faithful) vs Experimental (what-if).

    Orthogonal to the simulation-mode radio (single/multi/lifetime): this chooses
    *which physics constants are locked and how wide the §2b sliders open*, not the
    timescale. Stores the chosen ModeProfile key in ``session_state['helion_profile']``
    and returns the profile so downstream rendering resolves ranges/constants from it.

    Framing is deliberate (project content principle): Experimental is the mode that
    *measures the size of the net-power gap and names what would have to break* — it is
    NOT a win/unlock reward. The sweep result is load-bearing here: across the entire
    explorable engineering envelope the model stays below net power (Q_eng < 1), so the
    copy says exactly that and the affordance never reads as a shortcut to success.
    """
    st.markdown('<div class="panel-card"><h4>Fidelity mode</h4>', unsafe_allow_html=True)
    label = st.radio(
        "Fidelity mode",
        options=[_PROFILE_LABELS[POLARIS.key], _PROFILE_LABELS[EXPERIMENTAL.key]],
        key="helion_profile_label",
        label_visibility="collapsed",
    )
    profile = _PROFILE_BY_LABEL.get(label, POLARIS)
    st.session_state["helion_profile"] = profile.key
    st.markdown("</div>", unsafe_allow_html=True)
    return profile


def render_helion_sidebar() -> str:
    """Render Helion sidebar controls. Returns active simulation mode label."""
    profile = render_helion_fidelity_selector()
    st.markdown('<div class="panel-card"><h4>Simulation mode</h4>', unsafe_allow_html=True)
    mode: str = st.radio(
        "Simulation mode",
        options=_MODES,
        key="helion_mode",
        label_visibility="collapsed",
    )
    st.markdown("</div>", unsafe_allow_html=True)

    st.markdown('<div class="panel-card"><h4>Core parameters</h4>', unsafe_allow_html=True)
    _render_core_sliders(profile)
    st.markdown("</div>", unsafe_allow_html=True)

    if profile.is_experimental:
        _render_exposed_constants(profile)

    if mode == _MODE_MULTI:
        st.markdown('<div class="panel-card"><h4>Train parameters</h4>', unsafe_allow_html=True)
        st.number_input(
            "Pulse Count",
            min_value=cfg.HELION_N_PULSES_MIN,
            max_value=cfg.HELION_N_PULSES_MAX,
            step=1,
            key="helion_n_pulses",
            help="Number of identical pulses in the train.",
        )
        st.number_input(
            "Repetition Rate",
            min_value=cfg.HELION_F_REP_MIN,
            max_value=cfg.HELION_F_REP_MAX,
            step=0.1,
            format="%.2f",
            key="helion_rep_rate_hz",
            help="Pulse repetition rate [Hz].",
        )
        st.markdown("</div>", unsafe_allow_html=True)

    elif mode == _MODE_LIFETIME:
        st.markdown('<div class="panel-card"><h4>Lifetime parameters</h4>', unsafe_allow_html=True)
        st.number_input(
            "Repetition Rate",
            min_value=cfg.HELION_F_REP_MIN,
            max_value=cfg.HELION_F_REP_MAX,
            step=0.1,
            format="%.2f",
            key="helion_rep_rate_hz",
            help="Pulse repetition rate [Hz] driving breeding and cycle count.",
        )
        st.slider(
            "Run Duration",
            min_value=cfg.HELION_LIFETIME_YEARS_MIN,
            max_value=cfg.HELION_LIFETIME_YEARS,
            step=1.0,
            key="helion_run_duration_years",
            help=f"Core lifetime horizon [yr]. Range {cfg.HELION_LIFETIME_YEARS_MIN:.0f}–{cfg.HELION_LIFETIME_YEARS:.0f} yr (Mode C [H-14]).",
        )
        st.markdown("</div>", unsafe_allow_html=True)

    st.divider()
    view_section = "lifetime" if mode == _MODE_LIFETIME else "pulse"
    render_theoretical_limits_helion(key_suffix=f"helion_{view_section}")
    return mode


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


def _exploration_budget_from_session(result: SinglePulseRunResult) -> Any:
    """[H-15] budget with live Exploration levers (η_recover, η_circuit) from session."""
    from .helion_two_axis_readout import cycle_budget_at_levers

    c = result.constants or effective_constants(EXPERIMENTAL)
    levers = _lever_overrides_from_session()
    return cycle_budget_at_levers(
        result,
        c,
        eta_recover=levers["eta_recover"],
        eta_circuit=levers["eta_circuit"],
    )


def _render_two_axis_gain_readout(readout: TwoAxisGainReadout) -> None:
    """Exploration-only three-number readout — Q_sci, Q_eng, Q_eng_cold always together."""
    st.markdown(
        '<div class="panel-card"><h4>Two-axis gain readout [H-15]</h4>',
        unsafe_allow_html=True,
    )
    c1, c2, c3 = st.columns(3)
    with c1:
        st.metric(
            "Q_sci (fusion gain)",
            f"{readout.Q_sci:.4f}" if math.isfinite(readout.Q_sci) else "—",
            help=Q_SCI_FUSION_AXIS_NOTE,
        )
        st.caption(Q_SCI_FUSION_AXIS_NOTE)
    with c2:
        st.metric(
            "Q_eng (wall-plug)",
            f"{readout.Q_eng:.4f}" if math.isfinite(readout.Q_eng) else "—",
            help=Q_ENG_ENGINEERING_NOTE,
        )
        st.caption(Q_ENG_ENGINEERING_NOTE)
    with c3:
        st.metric(
            "Q_eng_cold (blank pulse)",
            f"{readout.Q_eng_cold:.4f}" if math.isfinite(readout.Q_eng_cold) else "—",
            help=Q_ENG_COLD_NOTE,
        )
        st.caption(Q_ENG_COLD_NOTE)

    d1, d2 = st.columns(2)
    with d1:
        st.metric(
            "ΔQ_eng above cold baseline",
            f"{readout.fusion_recovery_delta_q:+.4f}"
            if math.isfinite(readout.fusion_recovery_delta_q) else "—",
            help=FUSION_DELTA_NOTE,
        )
        st.caption(FUSION_DELTA_NOTE)
    with d2:
        st.metric(
            "η_circuit (current)",
            f"{readout.eta_circuit_current:.2f}",
            help=ETA_CIRCUIT_DISCLAIMER,
        )

    if readout.Q_eng > 1.0 and math.isfinite(readout.Q_eng):
        st.warning(
            f"Q_eng = {readout.Q_eng:.3f} > 1 is an **engineering / circuit-recovery** "
            f"claim (η_circuit), NOT fusion gain. Q_sci = {readout.Q_sci:.4f} stays ≪ 1; "
            f"the fusion-specific lift above the cold baseline is "
            f"ΔQ_eng = {readout.fusion_recovery_delta_q:+.4f}."
        )

    # Threshold locator
    eta_star = readout.eta_circuit_threshold
    if eta_star is None:
        thresh_msg = "η_circuit threshold for Q_eng = 1: not defined (E_vacuum_field = 0)."
    elif readout.threshold_already_met:
        thresh_msg = (
            f"η_circuit for Q_eng = 1: ≤ 0 at current levers "
            f"(Q_eng = {readout.Q_eng:.3f} already includes the plasma path)."
        )
    elif readout.threshold_within_ceiling:
        thresh_msg = (
            f"η_circuit for Q_eng = 1 at current levers: **{eta_star:.3f}** "
            f"(current slider: {readout.eta_circuit_current:.2f})"
        )
    else:
        thresh_msg = (
            f"η_circuit for Q_eng = 1 at current levers: **{eta_star:.3f}** — "
            f"beyond demonstrated ceiling ({cfg.ETA_CIRCUIT_MAX:.2f}, S10)"
        )
    st.markdown(thresh_msg)
    st.caption(TWO_AXIS_THRESHOLD_CAPTION)
    st.markdown("</div>", unsafe_allow_html=True)


def _render_eta_circuit_slider() -> float:
    """Circuit round-trip recovery slider [H-15]."""
    cur = _clamp(
        float(st.session_state.get("helion_lever_eta_circuit", cfg.ETA_CIRCUIT_DEFAULT)),
        cfg.ETA_CIRCUIT_FLOOR,
        cfg.ETA_CIRCUIT_SLIDER_MAX,
    )
    st.session_state["helion_lever_eta_circuit"] = cur
    st.slider(
        "Magnetic circuit recovery",
        min_value=float(cfg.ETA_CIRCUIT_FLOOR),
        max_value=float(cfg.ETA_CIRCUIT_SLIDER_MAX),
        step=0.01,
        key="helion_lever_eta_circuit",
        help=(
            "Magnetic circuit recovery (η_circuit) — round-trip magnetic energy "
            "returned to the capacitors [H-15]. Changing this re-runs the "
            "demonstration automatically."
        ),
    )
    return float(st.session_state["helion_lever_eta_circuit"])


def render_helion_pulse_kpis(diag: BurnPeakDiagnostics, *, hide_q_eng_headline: bool = False) -> None:
    """Headline KPI bubbles plus collapsible detail sections.

    Every metric carries its plain-language explanation as a hover tooltip, and every
    collapsible section is introduced by its own one-line description — both sourced from
    ``ui.info_blurbs`` via the blurb keys already registered in
    ``HELION_KPI_DISPLAY_BY_KEY`` / ``KPI_UI_SECTIONS``. Display only; no physics here.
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
            if "n_e" in section_keys:
                st.caption(blurb("helion_density_anchor"))


def render_helion_run_kpis(
    result: SinglePulseRunResult,
    diag: BurnPeakDiagnostics,
    *,
    dual_gain: DualGain | None = None,
    key_prefix: str = "helion",
    after_kpis: Any | None = None,
    show_two_axis: bool = False,
) -> None:
    """Net-energy bar (top) then Standard Mode A/B/C KPI layout."""
    budget = (
        _exploration_budget_from_session(result)
        if show_two_axis
        else cycle_budget_for(result)
    )
    if show_two_axis:
        _render_two_axis_gain_readout(build_two_axis_readout(budget))
        bar_gain = None
    else:
        bar_gain = dual_gain if dual_gain is not None else dual_gain_for(result)
    render_net_energy_bar(
        budget, bar_gain, key_prefix=key_prefix, suppress_headline=show_two_axis,
    )
    render_helion_pulse_kpis(diag, hide_q_eng_headline=show_two_axis)
    if after_kpis is not None:
        after_kpis()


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


def _render_trajectory_plots(result: SinglePulseRunResult) -> None:
    """Time-resolved plots: B_w, T_i/T_e (both), P_fus."""
    t_us = result.t * 1e6
    T_i = result.y[3, :]
    T_e = result.y[4, :]
    B_w = np.array([result.schedule.B_w(float(tk)) for tk in result.t])

    inventory = None
    V_0 = None
    from physics.helion.single_pulse import ParticleInventory

    inventory = ParticleInventory.from_state(result.y0)
    st0 = unpack(result.y0)
    V_0 = plasma_volume(st0["r_s"], st0["l_s"])
    P_fus = np.array([
        power_snapshot(result.y[:, k], result.schedule, float(result.t[k]), cfg.HELION_R_W, V_0, inventory).P_fus_total
        for k in range(len(result.t))
    ])

    fig = make_subplots(
        rows=1, cols=3,
        subplot_titles=(
            "Compression field",
            "Plasma temperatures",
            "Fusion heating",
        ),
        horizontal_spacing=0.08,
    )
    fig.add_trace(
        go.Scatter(
            x=t_us, y=B_w, name="Compression field",
            line=dict(color=COLORS["cyan"], width=2),
        ),
        row=1, col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=t_us, y=T_i, name="Ion temperature",
            line=dict(color=COLORS["orange"], width=2),
        ),
        row=1, col=2,
    )
    fig.add_trace(
        go.Scatter(
            x=t_us, y=T_e, name="Electron temperature",
            line=dict(color=COLORS["green"], width=2),
        ),
        row=1, col=2,
    )
    fig.add_trace(
        go.Scatter(
            x=t_us, y=P_fus, name="Fusion heating",
            line=dict(color="#e74c3c", width=2),
        ),
        row=1, col=3,
    )
    fig.update_xaxes(title_text="Pulse time [µs]")
    fig.update_yaxes(title_text="Field strength [T]", row=1, col=1)
    fig.update_yaxes(title_text="Temperature [keV]", row=1, col=2)
    fig.update_yaxes(title_text="Power density [W/m³]", row=1, col=3)
    _styled_figure(fig, height=360, title="Pulse Trajectory")
    render_plotly_chart(fig, use_container_width=True)


def _render_contested_ratios(result: SinglePulseRunResult, diag: BurnPeakDiagnostics) -> None:
    """Ion/electron ratio and heat-transfer vs fusion power over the pulse."""
    tr = getattr(result, "traces", None)
    if tr is None:
        return

    t_us = tr.t * 1e6
    fig = make_subplots(
        rows=1, cols=2,
        subplot_titles=(
            "Ion vs Electron Temp Ratio — during this pulse",
            "Heat Transfer vs Fusion Power — during this pulse",
        ),
        horizontal_spacing=0.1,
    )
    fig.add_trace(
        go.Scatter(x=t_us, y=tr.T_ratio, name="Ion / Electron",
                   line=dict(color=COLORS["orange"], width=2)),
        row=1, col=1,
    )
    fig.add_trace(
        go.Scatter(x=t_us, y=tr.P_ei, name="Heat Transfer",
                   line=dict(color=COLORS["cyan"], width=2)),
        row=1, col=2,
    )
    fig.add_trace(
        go.Scatter(x=t_us, y=tr.P_fus_total, name="Fusion Power",
                   line=dict(color="#e74c3c", width=2)),
        row=1, col=2,
    )
    fig.update_xaxes(title_text="Pulse time [µs]")
    fig.update_yaxes(title_text="Ratio", row=1, col=1)
    fig.update_yaxes(title_text="Power density [W/m³]", row=1, col=2)
    _styled_figure(fig, height=340, title="This Pulse: Ratio Collapse & Power Balance")
    render_plotly_chart(fig, use_container_width=True)
    st.caption(
        "Measured along **this run's own trajectory** — the ratio the model actually "
        "produces, and where the heat-transfer drain sits against fusion power as the "
        "pulse burns. The chart above sweeps ion temperature instead, to locate the "
        "crossover Lackner names."
    )

    pei_over_pfus = diag.P_ei_Wm3 / diag.P_fus_Wm3 if diag.P_fus_Wm3 > 0.0 else float("inf")
    cols = st.columns(2)
    with cols[0]:
        st.metric(
            "Ion vs Electron Temp Ratio",
            f"{diag.Ti_over_Te:.2f}",
            help=blurb("helion_kpi_ti_te") or None,
        )
    with cols[1]:
        st.metric(
            "Heat Transfer / Fusion Power",
            _fmt_sci(pei_over_pfus, 2) if math.isfinite(pei_over_pfus) else "—",
            help="Ion→electron collisional transfer [H-9] divided by fusion power [H-13] "
                 "at burn peak. Lackner's (S5) contested claim is that this ratio stays "
                 "far above 1 at reactor conditions — values ≫ 1 mean the drain that "
                 "collapses T_i/T_e dwarfs the fusion power being produced.",
        )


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


def _render_ecap_partition(result: SinglePulseRunResult) -> None:
    """Capacitor energy split into plasma, vacuum field, and circuit loss."""
    budget = cycle_budget_for(result)
    part = budget.partition

    labels = (
        "Plasma",
        "Vacuum / Coil Field",
        "Circuit Loss",
    )
    values = (
        part.E_plasma_coupled,
        part.E_vacuum_field,
        part.E_circuit_loss,
    )
    colors = (COLORS["green"], COLORS["cyan"], COLORS["orange"])
    fig = go.Figure(
        data=[
            go.Pie(
                labels=labels,
                values=values,
                hole=0.45,
                marker=dict(colors=colors, line=dict(color=COLORS["bg"], width=2)),
                textinfo="percent+label",
                textfont=dict(size=11, color=COLORS["text"]),
                hovertemplate="%{label}<br>%{value:.3e} J<br>%{percent}<extra></extra>",
            )
        ],
    )
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor=COLORS["panel"],
        showlegend=False,
        margin=dict(t=40, b=20, l=20, r=20),
        height=300,
        title=dict(text="Capacitor Energy Partition", font=dict(size=13, color=COLORS["muted"])),
    )
    render_plotly_chart(fig, use_container_width=True)

    cols = st.columns(4)
    with cols[0]:
        st.metric("Plasma", f"{100.0 * part.f_plasma:.1f}%")
    with cols[1]:
        st.metric("Vacuum Field", f"{100.0 * part.f_vacuum_field:.1f}%")
    with cols[2]:
        st.metric("Circuit Loss", f"{100.0 * part.f_circuit_loss:.1f}%")
    with cols[3]:
        st.metric("Q eng", f"{budget.Q_eng:.3f}" if math.isfinite(budget.Q_eng) else "—")


def _render_model_boundary(result: SinglePulseRunResult) -> None:
    """No-op — model-boundary prose removed from the UI."""
    return


def _render_cadence_sensitivity(base_params: SinglePulseParams) -> None:
    """Cadence sweep — fusion yield and Q eng vs pulse / equipartition timescale."""
    st.markdown("**Cadence Sensitivity**")

    cache_key = "helion_cadence_sweep_result"
    param_key = (
        base_params.fill_density,
        base_params.magnet_strength,
        base_params.pulse_speed,
        base_params.pulse_offset,
    )
    if st.session_state.get("helion_cadence_sweep_params") != param_key:
        st.session_state[cache_key] = None
        st.session_state["helion_cadence_sweep_params"] = param_key

    if st.button("Run cadence sweep", key="helion_run_cadence_sweep"):
        with st.spinner("Sweeping t_hold vs τ_pulse/τ_ei (Polaris engine)…"):
            st.session_state[cache_key] = sweep_cadence(base_params)
            st.rerun()

    result: CadenceSweepResult | None = st.session_state.get(cache_key)
    if result is None or not result.points:
        st.info("Press **Run cadence sweep** to plot fusion yield and Q eng vs hold time.")
        return

    ratios = [p.ratio_pulse_over_ei for p in result.points]
    e_fus = [p.E_fus_J for p in result.points]
    q_eng = [p.Q_eng for p in result.points]

    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        subplot_titles=("Fusion Yield", "Q eng"),
        vertical_spacing=0.12,
    )
    fig.add_trace(
        go.Scatter(
            x=ratios,
            y=e_fus,
            mode="lines+markers",
            name="E_fus",
            line=dict(color=COLORS["orange"], width=2),
            marker=dict(size=6),
        ),
        row=1,
        col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=ratios,
            y=q_eng,
            mode="lines+markers",
            name="Q_eng",
            line=dict(color=COLORS["cyan"], width=2),
            marker=dict(size=6),
        ),
        row=2,
        col=1,
    )

    for row in (1, 2):
        fig.add_vline(
            x=CROSSOVER_RATIO,
            line=dict(color=COLORS["muted"], width=1.5, dash="dash"),
            row=row,
            col=1,
        )

    if result.crossover is not None:
        cx = result.crossover
        fig.add_trace(
            go.Scatter(
                x=[cx.ratio_pulse_over_ei],
                y=[cx.E_fus_J],
                mode="markers",
                name="Crossover (E_fus)",
                marker=dict(color="#f1c40f", size=12, symbol="star"),
                showlegend=True,
            ),
            row=1,
            col=1,
        )
        fig.add_trace(
            go.Scatter(
                x=[cx.ratio_pulse_over_ei],
                y=[cx.Q_eng],
                mode="markers",
                name="Crossover (Q_eng)",
                marker=dict(color="#f1c40f", size=12, symbol="star"),
                showlegend=True,
            ),
            row=2,
            col=1,
        )

    x_max = max(ratios + [CROSSOVER_RATIO * 1.05])
    x_min = min(min(ratios) * 0.9, CROSSOVER_RATIO * 0.5)
    fig.update_xaxes(
        title_text="Pulse Time / Equipartition Time",
        range=[x_min, x_max],
        row=2,
        col=1,
    )
    fig.update_yaxes(title_text="Fusion Energy [J]", row=1, col=1)
    fig.update_yaxes(title_text="Q eng", row=2, col=1)
    _styled_figure(fig, height=480, title="Cadence Sensitivity")
    render_plotly_chart(fig, use_container_width=True)


def _lever_trajectory(base_params: SinglePulseParams, *, ti_te_ratio: float):
    """Run (and session-cache) a fixed-plasma trajectory at a dialed T_i/T_e ratio (L3 [H-9]).

    The same ``run_mode_a`` seam the panel and sweeps use, at the Polaris §2d baseline; only
    the L3 override moves (HelionTwoModeSpec.md §6 single-engine discipline). Cached by the
    five §2b plasma sliders + the rounded ratio so moving L1 (post-hoc) never triggers an ODE
    re-run and repeated L3 values hit the cache.
    """
    cache: dict = st.session_state.setdefault("helion_lever_traj_cache", {})
    key = (
        round(base_params.fill_density, 6),
        round(base_params.magnet_strength, 6),
        round(base_params.pulse_speed, 6),
        round(base_params.pulse_offset, 6),
        round(base_params.compression_hold, 12),
        round(float(ti_te_ratio), 3),
    )
    if key not in cache:
        baseline = effective_constants(POLARIS)
        cache[key] = run_mode_a(
            base_params,
            profile=EXPERIMENTAL,
            constant_overrides=baseline,
            lever_overrides={"ti_te_ratio": float(ti_te_ratio)},
        )
    return cache[key]


_LEVER_SLIDER_LABELS: dict[str, str] = {
    "L1": "Recovery Efficiency",
    "L2": "Repetition Rate",
    "L3": "Ion vs Electron Temp Ratio",
    "L4": "Fuel Breeding",
}


def _render_exploration_lever_sliders() -> None:
    """L1–L4 lever sliders for the sidebar."""
    slider_keys = {
        "L1": "helion_lever_eta_recover",
        "L2": "helion_lever_f_rep",
        "L3": "helion_lever_ti_te",
        "L4": "helion_lever_breeding",
    }
    for card in LEVER_CARDS:
        sk = slider_keys[card.lever_id]
        label = _LEVER_SLIDER_LABELS.get(card.lever_id, card.name)
        if card.key == "breeding_enabled":
            st.checkbox(label, key=sk)
        else:
            cur = _clamp(
                float(st.session_state.get(sk, card.slider_default)),
                card.slider_lo, card.slider_hi,
            )
            st.session_state[sk] = cur
            st.slider(
                label,
                min_value=float(card.slider_lo), max_value=float(card.slider_hi),
                step=0.01 if card.key != "f_rep" else 0.1,
                key=sk,
            )


def _render_exploration_lever_charts(base_params: SinglePulseParams) -> None:
    """L1–L4 comparison charts — sensitivity, KPI strip, radiation loss."""
    baseline = effective_constants(POLARIS)
    eta_recover_cur = float(st.session_state["helion_lever_eta_recover"])
    ti_te_cur = float(st.session_state["helion_lever_ti_te"])
    eta_circuit_cur = float(st.session_state.get("helion_lever_eta_circuit", cfg.ETA_CIRCUIT_DEFAULT))

    with st.spinner("Resolving lever comparison…"):
        faithful_traj = _lever_trajectory(base_params, ti_te_ratio=TI_TE_RATIO_FLOOR)
        current_traj = _lever_trajectory(base_params, ti_te_ratio=ti_te_cur)
        ceiling_traj = _lever_trajectory(base_params, ti_te_ratio=TI_TE_RATIO_CEILING)

    contribs = lever_contributions(
        faithful_traj, current_traj, baseline,
        eta_recover=eta_recover_cur, eta_circuit=eta_circuit_cur,
    )
    contrib_by_id = {c.lever_id: c for c in contribs}

    st.markdown("**Q eng Contribution**")
    st.caption(
        "Each lever's change in per-pulse Q_eng against the faithful 0D baseline, at its "
        "**current sidebar setting**. The levers open *at* that baseline (η_recover starts "
        "at the locked η_DEC), so these read 0.0000 until you move them — that is the "
        "starting line, not a missing result. Move a slider, or read the **Target** column "
        "below, to see where Helion's stated maxima land."
    )
    cc = st.columns(len(LEVER_CARDS))
    for col, card in zip(cc, LEVER_CARDS):
        with col:
            c = contrib_by_id[card.lever_id]
            label = _LEVER_SLIDER_LABELS.get(card.lever_id, card.name)
            if card.lever_id == "L4":
                lt_bundle = st.session_state.get(_RESULT_KEY_C)
                if lt_bundle is not None:
                    ro = l4_fuel_inventory_readout(lt_bundle.lifetime)
                    st.metric(
                        f"{label} ΔHe³", f"{ro.delta_N_He3_bulk:.2e}",
                        help="Net change in bulk ³He inventory over the lifetime run "
                             "[H-14] — the breeding trend, not a gain claim.",
                    )
                else:
                    # No lifetime run in this view. L4 is a cumulative-inventory lever and
                    # contributes nothing to per-pulse Q_eng, so say that rather than
                    # showing a bare dash that reads as a broken readout.
                    st.metric(
                        f"{label} ΔQ eng", "n/a",
                        help="L4 breeds ³He/T across many pulses [H-14]; it does not move "
                             "per-pulse Q_eng, so there is no single-pulse contribution "
                             "to report. Its effect is a lifetime inventory trend — see "
                             "the L4 card above.",
                    )
            elif card.moves_per_pulse_qeng:
                st.metric(
                    f"{label} ΔQ eng", f"{c.delta_q_eng:+.4f}",
                    help="Change in per-pulse Q_eng [H-15] contributed by this lever at "
                         "its current setting, measured against the faithful 0D baseline.",
                )
            else:
                st.metric(
                    f"{label} ΔQ eng", "0.0000",
                    help="Exactly zero by construction: repetition rate raises AVERAGE "
                         "power, never per-pulse Q_eng (HelionTwoModeSpec §4.1).",
                )

    _render_lever_sensitivity(faithful_traj, ceiling_traj, baseline)
    _render_comparison_kpi_strip(
        faithful_traj, current_traj, ceiling_traj, baseline,
        eta_recover=eta_recover_cur, ti_te_current=ti_te_cur,
        eta_circuit=eta_circuit_cur,
    )
    _render_brem_diagnostic(faithful_traj, current_traj, ceiling_traj)


def _render_exploration_lever_cards(base_params: SinglePulseParams) -> None:
    """L1–L4 lever cards + sensitivity bar + comparison KPI strip + P_brem diagnostic.

    HelionTwoModeSpec.md §5.4 (lever cards), §5.1 (three-column strip), §4.4 (P_brem). Pure
    presentation: every Q_eng number comes from ``helion_lever_cards`` (one [H-15] seam, no
    forked path). Each card = slider + Helion quote/S-ID + coupled [H-n] + opposing view +
    live Q_eng contribution; L3 carries the strongest contestability label (S5).
    """
    _render_exploration_lever_sliders()
    _render_exploration_lever_charts(base_params)


def _render_lever_sensitivity(faithful_traj, ceiling_traj, baseline: dict) -> None:
    """Sensitivity bar: Q eng swing per lever."""
    sens = lever_sensitivities(faithful_traj, ceiling_traj, baseline)
    labels = [_LEVER_SLIDER_LABELS.get(s.lever_id, s.name) for s in sens]
    deltas = [s.delta_q_eng for s in sens]
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=deltas,
            y=labels,
            orientation="h",
            marker=dict(color=COLORS["cyan"]),
            text=[f"{d:+.4f}" for d in deltas],
            textposition="outside",
        )
    )
    fig.update_xaxes(title_text="ΔQ eng")
    fig.update_yaxes(autorange="reversed")
    _styled_figure(fig, height=300, title="Lever Sensitivity")
    render_plotly_chart(fig, use_container_width=True)


def _render_comparison_kpi_strip(
    faithful_traj, current_traj, ceiling_traj, baseline: dict,
    *, eta_recover: float, ti_te_current: float, eta_circuit: float = 0.0,
) -> None:
    """Three-column Q eng strip — Faithful | Current | Target."""
    strip = kpi_strip(
        faithful_traj, current_traj, ceiling_traj, baseline,
        eta_recover=eta_recover, ti_te_current=ti_te_current,
        eta_circuit=eta_circuit,
    )
    st.markdown("**Q eng Comparison**")
    st.caption(
        "The three-column anchor (HelionTwoModeSpec §5.1): the honest 0D floor, wherever "
        "your sliders currently sit, and where Helion's own stated maxima would land. "
        "The right-hand column is conditional — an **IF**, never a prediction."
    )
    cols = st.columns(3)
    # §5.1 column naming; the Target column is badged IF per §5.5 (every conditional
    # Exploration number reads as an assumption, never as a model output).
    display_labels = (
        "Faithful (0D floor)",
        "Current sliders",
        "IF · all levers at Helion's maxima",
    )
    column_helps = (
        "The faithful classical 0D result with every closure intact — the regression "
        "baseline this page is anchored to. Reproduces the Lackner (S5) critique.",
        "Q_eng at your current sidebar lever settings. Opens equal to the faithful floor "
        "because the levers start at their baseline values.",
        "CONDITIONAL: Q_eng if every lever held Helion's own published maxima "
        "(η_recover = 0.95, T_i/T_e = 10). Not a prediction, and not achieved — it stays "
        "below the Q_eng = 1 line, which is the finding.",
    )
    for col, column, label, col_help in zip(
        cols, (strip.faithful, strip.exploration, strip.target),
        display_labels, column_helps,
    ):
        with col:
            st.metric(label, f"{column.q_eng:.4f}", help=col_help)
            st.metric(
                "Q sci",
                f"{column.q_sci:.4f}" if math.isfinite(column.q_sci) else "—",
                help=blurb("helion_kpi_q_sci") or None,
            )


def _render_brem_diagnostic(faithful_traj, current_traj, ceiling_traj) -> None:
    """Radiation loss at Polaris, current, and target temperature ratios."""
    f_diag = extract_burn_peak_diagnostics(faithful_traj)
    c_diag = extract_burn_peak_diagnostics(current_traj)
    t_diag = extract_burn_peak_diagnostics(ceiling_traj)
    st.markdown("**Radiation Loss**")
    st.caption(
        "*Why the contested ratio matters* (HelionTwoModeSpec §4.4): L3 does not help by "
        "making fusion directly — it works by keeping electrons **cold**, and "
        "bremsstrahlung scales as √T_e ([H-10]). Holding a higher T_i/T_e drops the "
        "electron temperature and suppresses this radiation loss while hot ions keep "
        "fusing. That mechanism is Helion's efficiency argument (S3), shown here live."
    )
    cols = st.columns(3)
    labels = (
        ("Faithful (0D floor)", f_diag),
        ("Current sliders", c_diag),
        ("IF · levers at maxima", t_diag),
    )
    for col, (label, diag) in zip(cols, labels):
        with col:
            st.metric(
                f"{label} — Electron Temp", f"{diag.T_e_keV:.2f} keV",
                help=blurb("helion_kpi_t_e") or None,
            )
            st.metric(
                "Radiation Loss", f"{_fmt_sci(diag.P_brem_Wm3, 2)} W/m³",
                help=blurb("helion_kpi_p_brem") or None,
            )


def _render_recovery_approach_curve(base_params: SinglePulseParams) -> None:
    """Exploration hero visual — Q_eng vs recovery fraction η_recover (L1) [H-15].

    HelionTwoModeSpec.md §5.2: the approach curve. Q_eng climbs with the recovery dial but
    never crosses the Q_eng = 1 target. [H-15] computes each point; the Wurzel-Hsu identity
    (S2) is the displayed explanation. Every value is badged conditional ("IF recovery = X").
    """
    st.markdown("**Recovery Approach**")

    cache_key = "helion_recovery_sweep_result"
    param_key = (
        base_params.fill_density,
        base_params.magnet_strength,
        base_params.pulse_speed,
        base_params.pulse_offset,
        base_params.compression_hold,
    )
    if st.session_state.get("helion_recovery_sweep_params") != param_key:
        st.session_state[cache_key] = None
        st.session_state["helion_recovery_sweep_params"] = param_key

    if st.button("Run recovery sweep", key="helion_run_recovery_sweep"):
        with st.spinner("Sweeping η_recover 0 → 0.95 vs Q_eng at fixed plasma trajectory…"):
            st.session_state[cache_key] = sweep_recovery(base_params)
            st.rerun()

    result: RecoverySweepResult | None = st.session_state.get(cache_key)
    if result is None or not result.points:
        st.info("Press **Run recovery sweep** to plot Q eng vs recovery efficiency.")
        return

    etas = [p.eta_recover for p in result.points]
    q_eng = [p.Q_eng for p in result.points]

    fig = go.Figure()
    # Shaded "outside 0D scope" band — above the model's reachable ceiling (§5.2).
    band_top = max(result.target_Q_eng * 1.1, result.model_ceiling * 1.5)
    fig.add_hrect(
        y0=result.model_ceiling,
        y1=band_top,
        line_width=0,
        fillcolor=COLORS["muted"],
        opacity=0.12,
        annotation_text="outside 0D scope",
        annotation_position="top left",
    )
    fig.add_trace(
        go.Scatter(
            x=etas,
            y=q_eng,
            mode="lines+markers",
            name="Q eng",
            line=dict(color=COLORS["cyan"], width=2),
            marker=dict(size=5),
        ),
    )
    fig.add_hline(
        y=result.target_Q_eng,
        line=dict(color=COLORS["muted"], width=1.5, dash="dash"),
        annotation_text="Q eng = 1",
        annotation_position="top right",
    )
    fig.add_trace(
        go.Scatter(
            x=[result.faithful_eta_recover],
            y=[result.faithful_Q_eng],
            mode="markers",
            name="Polaris",
            marker=dict(color=COLORS["orange"], size=12, symbol="diamond"),
        ),
    )
    fig.add_vline(
        x=result.eta_recover_ceiling,
        line=dict(color=COLORS["muted"], width=1.0, dash="dot"),
        annotation_text=f"Ceiling = {result.eta_recover_ceiling:.2f}",
        annotation_position="bottom right",
    )
    fig.update_xaxes(
        title_text="Recovery Efficiency",
        range=[result.eta_recover_floor - 0.02, result.eta_recover_ceiling + 0.02],
    )
    fig.update_yaxes(title_text="Q eng", range=[0.0, band_top])
    _styled_figure(fig, height=440, title="Q eng vs Recovery Efficiency")
    render_plotly_chart(fig, use_container_width=True)


def _render_eta_dec_sensitivity(base_params: SinglePulseParams) -> None:
    """Recovery-efficiency sweep — Q eng vs recovery efficiency."""
    st.markdown("**Recovery Efficiency Sweep**")

    cache_key = "helion_eta_dec_sweep_result"
    param_key = (
        base_params.fill_density,
        base_params.magnet_strength,
        base_params.pulse_speed,
        base_params.pulse_offset,
        base_params.compression_hold,
    )
    if st.session_state.get("helion_eta_dec_sweep_params") != param_key:
        st.session_state[cache_key] = None
        st.session_state["helion_eta_dec_sweep_params"] = param_key

    if st.button("Run recovery efficiency sweep", key="helion_run_eta_dec_sweep"):
        with st.spinner("Sweeping recovery efficiency vs Q eng…"):
            st.session_state[cache_key] = sweep_eta_dec(base_params)
            st.rerun()

    result: EtaDecSweepResult | None = st.session_state.get(cache_key)
    if result is None or not result.points:
        st.info("Press **Run recovery efficiency sweep** to plot Q eng vs recovery efficiency.")
        return

    etas = [p.eta_DEC for p in result.points]
    q_eng = [p.Q_eng for p in result.points]

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=etas,
            y=q_eng,
            mode="lines+markers",
            name="Q_eng",
            line=dict(color=COLORS["cyan"], width=2),
            marker=dict(size=6),
        ),
    )
    fig.add_hline(
        y=BREAKEVEN_Q_ENG,
        line=dict(color=COLORS["muted"], width=1.5, dash="dash"),
        annotation_text="Q eng = 1",
        annotation_position="top right",
    )
    fig.add_vline(
        x=result.claimed_eta_DEC,
        line=dict(color=COLORS["orange"], width=1.5, dash="dot"),
        annotation_text=f"Baseline = {result.claimed_eta_DEC:.2f}",
        annotation_position="top left",
    )
    fig.add_vline(
        x=result.theoretical_max,
        line=dict(color="#e74c3c", width=1.0, dash="dash"),
        annotation_text=f"Max = {result.theoretical_max:.2f}",
        annotation_position="bottom right",
    )

    if math.isfinite(result.eta_DEC_required) and result.eta_DEC_required > 0.0:
        if result.eta_DEC_required <= result.theoretical_max * 1.2:
            fig.add_trace(
                go.Scatter(
                    x=[min(result.eta_DEC_required, result.theoretical_max)],
                    y=[BREAKEVEN_Q_ENG],
                    mode="markers",
                    name="Required",
                    marker=dict(color="#f1c40f", size=12, symbol="star"),
                ),
            )

    fig.update_xaxes(
        title_text="Recovery Efficiency",
        range=[cfg.HELION_EXP_ETA_DEC_LO * 0.98, result.theoretical_max * 1.02],
    )
    fig.update_yaxes(title_text="Q eng")
    _styled_figure(fig, height=420, title="Q eng vs Recovery Efficiency")
    render_plotly_chart(fig, use_container_width=True)


def _system_overhead_from_session() -> SystemOverhead:
    """User-adjustable fixed plant overheads (engineering estimates, Experimental only)."""
    lo = cfg.HELION_SYS_OVERHEAD_MIN_MW
    hi = cfg.HELION_SYS_OVERHEAD_MAX_MW
    return SystemOverhead(
        magnet_recharge_MW=_clamp(
            float(st.session_state["helion_sys_overhead_magnet_mw"]), lo, hi,
        ),
        controls_MW=_clamp(
            float(st.session_state["helion_sys_overhead_controls_mw"]), lo, hi,
        ),
        grid_interface_MW=_clamp(
            float(st.session_state["helion_sys_overhead_grid_mw"]), lo, hi,
        ),
    )


def _render_system_power(base_params: SinglePulseParams, profile: ModeProfile) -> None:
    """System net power vs repetition rate."""
    st.markdown("**System Power**")
    oc1, oc2, oc3 = st.columns(3)
    with oc1:
        st.number_input(
            "Magnet Recharge",
            min_value=cfg.HELION_SYS_OVERHEAD_MIN_MW,
            max_value=cfg.HELION_SYS_OVERHEAD_MAX_MW,
            step=0.05,
            format="%.2f",
            key="helion_sys_overhead_magnet_mw",
        )
    with oc2:
        st.number_input(
            "Controls",
            min_value=cfg.HELION_SYS_OVERHEAD_MIN_MW,
            max_value=cfg.HELION_SYS_OVERHEAD_MAX_MW,
            step=0.05,
            format="%.2f",
            key="helion_sys_overhead_controls_mw",
        )
    with oc3:
        st.number_input(
            "Grid Interface",
            min_value=cfg.HELION_SYS_OVERHEAD_MIN_MW,
            max_value=cfg.HELION_SYS_OVERHEAD_MAX_MW,
            step=0.05,
            format="%.2f",
            key="helion_sys_overhead_grid_mw",
        )

    overhead = _system_overhead_from_session()
    overrides = _constant_overrides_from_session(profile)
    cache_key = "helion_system_power_result"
    param_key = (
        base_params.fill_density,
        base_params.magnet_strength,
        base_params.pulse_speed,
        base_params.pulse_offset,
        base_params.compression_hold,
        overhead.total_MW,
        tuple(sorted((overrides or {}).items())),
    )
    if st.session_state.get("helion_system_power_params") != param_key:
        st.session_state[cache_key] = None
        st.session_state["helion_system_power_params"] = param_key

    if st.button("Run system power sweep", key="helion_run_system_power"):
        with st.spinner("Computing net power vs f_rep (per-pulse Q_eng fixed)…"):
            st.session_state[cache_key] = compute_system_power(
                base_params,
                overhead,
                constant_overrides=overrides,
            )
            st.rerun()

    result: SystemPowerResult | None = st.session_state.get(cache_key)
    if result is None or not result.points:
        st.info("Press **Run system power sweep** to plot net power vs repetition rate.")
        return

    f_rep = [p.f_rep_hz for p in result.points]
    p_net_mw = [p.P_net_W / 1.0e6 for p in result.points]
    p_gross_mw = [p.P_gross_W / 1.0e6 for p in result.points]

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=f_rep,
            y=p_gross_mw,
            mode="lines",
            name="Gross pulse power",
            line=dict(color=COLORS["orange"], width=1.5, dash="dot"),
        ),
    )
    fig.add_trace(
        go.Scatter(
            x=f_rep,
            y=p_net_mw,
            mode="lines+markers",
            name="Net system power",
            line=dict(color=COLORS["cyan"], width=2),
            marker=dict(size=5),
        ),
    )
    fig.add_hline(y=0.0, line=dict(color=COLORS["muted"], width=1.0, dash="dash"))
    fig.add_vline(
        x=result.operating_f_rep_hz,
        line=dict(color=COLORS["green"], width=1.5, dash="dot"),
        annotation_text=(
            f"Helion ~{result.operating_f_rep_hz:.0f} Hz operating point"
        ),
        annotation_position="top left",
    )

    if result.f_rep_breakeven_hz is not None:
        f_br = result.f_rep_breakeven_hz
        if cfg.HELION_F_REP_MIN <= f_br <= cfg.HELION_F_REP_MAX:
            fig.add_vline(
                x=f_br,
                line=dict(color="#f1c40f", width=1.0, dash="dash"),
                annotation_text=f"f_rep breakeven ≈ {f_br:.2f} Hz",
                annotation_position="bottom right",
            )

    fig.update_xaxes(title_text="Repetition Rate [Hz]", type="log")
    fig.update_yaxes(title_text="Power [MW]")
    _styled_figure(fig, height=420, title="Net Power vs Repetition Rate")
    render_plotly_chart(fig, use_container_width=True)


def _render_single_pulse_panel() -> None:
    """Mode A — single pulse results."""
    st.markdown('<div class="panel-card"><h4>Single pulse results</h4>', unsafe_allow_html=True)

    result: SinglePulseRunResult | None = st.session_state.get(_RESULT_KEY)

    col_run, col_clear = st.columns([1, 5])
    with col_run:
        run_clicked = st.button("Run pulse", key="helion_run_mode_a", type="primary")
    with col_clear:
        if st.button("Clear", key="helion_clear_mode_a"):
            st.session_state[_RESULT_KEY] = None
            st.session_state[_LAST_RUN_KEY] = None
            st.rerun()

    if run_clicked:
        try:
            params = _params_from_session()
            profile = _active_profile()
            overrides = _constant_overrides_from_session(profile)
            lever_ov = _lever_overrides_from_session() if profile.is_experimental else None
            with st.spinner("Integrating FRC pulse ODE (Radau)…"):
                result = run_mode_a(
                    params,
                    profile=profile,
                    constant_overrides=overrides,
                    lever_overrides=lever_ov,
                )
            if not result.success:
                st.error(f"ODE integration failed: {result.message}")
            else:
                st.session_state[_RESULT_KEY] = result
                st.session_state[_LAST_RUN_KEY] = datetime.datetime.now().isoformat(timespec="seconds")
                st.rerun()
        except Exception as exc:
            st.error(f"Run failed: {exc}")

    result = st.session_state.get(_RESULT_KEY)
    if result is None:
        st.info("Adjust pulse parameters in the sidebar, then press **Run pulse**.")
    else:
        diag = extract_burn_peak_diagnostics(result)
        render_helion_run_kpis(
            result,
            diag,
            key_prefix="helion_mode_a",
            show_two_axis=_active_profile().is_experimental,
        )
        _render_trajectory_plots(result)
        # Polaris (faithful) mode: promote the contested-gain diagnostics and the
        # structural Model Boundary to prominent, non-collapsed displays (§7, R7a/R7b).
        if _active_profile().key == POLARIS.key:
            _render_contested_ratios(result, diag)
            _render_lackner_dispute()
            _render_ecap_partition(result)
            _render_model_boundary(result)
        if st.session_state.get(_LAST_RUN_KEY):
            st.caption(f"Last run: {st.session_state[_LAST_RUN_KEY]}")

    st.markdown("</div>", unsafe_allow_html=True)

    if _active_profile().is_experimental:
        st.divider()
        profile = _active_profile()
        params = _params_from_session()
        _render_exploration_lever_cards(params)
        st.divider()
        _render_recovery_approach_curve(params)
        _render_cadence_sensitivity(params)
        _render_eta_dec_sensitivity(params)
        _render_system_power(params, profile)


def _render_train_summary(multi: Any) -> None:
    """Collapsible train totals — Mode B only."""
    with st.expander("Train summary", expanded=False):
        _render_metrics_row((
            ("Pulse count", f"{multi.n_pulses:,}", "helion_train_pulse_count"),
            ("Repetition rate", f"{multi.f_rep:.2f} Hz", "helion_rep_rate"),
            ("Train duration", f"{multi.total_time_s:.2f} s", "helion_train_duration"),
            ("Capacitor cycles", f"{multi.capacitor_cycles:,}", "helion_train_cap_cycles"),
        ))
        _render_metrics_row((
            ("Capacitor life used", f"{100.0 * multi.capacitor_life_fraction:.2f}%", "helion_train_cap_life"),
            ("Total fusion energy", _fmt_sci(multi.E_fus_total, 2), "helion_kpi_e_fus"),
            ("Total neutrons", _fmt_sci(multi.N_neutrons_total, 2), "helion_kpi_neutrons_pulse"),
            ("Total tritium", _fmt_sci(multi.N_tritium_total, 2), "helion_kpi_tritium_pulse"),
        ))


def _render_lifetime_summary(lt: Any, snap: Any) -> None:
    """Collapsible lifetime totals — Mode C only."""
    with st.expander("Lifetime summary", expanded=False):
        _render_metrics_row((
            ("Sim duration", f"{lt.sim_years:.1f} yr", "helion_lifetime_duration"),
            ("Capacitor cycles", f"{snap.N_cap_cycles:,.0f}", "helion_train_cap_cycles"),
            ("Capacitor life used", f"{100.0 * lt.capacitor_life_fraction:.2f}%", "helion_train_cap_life"),
            ("Lifetime limiter", lt.lifetime_limiter.replace("_", " "), "helion_lifetime_limiter"),
        ))
        _render_metrics_row((
            ("Cumulative neutrons", _fmt_sci(snap.N_n_cum, 2), "helion_kpi_neutrons_pulse"),
            ("Tritium bred (cum.)", _fmt_sci(snap.N_T_prod_cum, 2), "helion_kpi_tritium_pulse"),
            ("³He bred D-D (cum.)", _fmt_sci(snap.N_He3_bred_cum, 2), "helion_kpi_he3_rate"),
            ("Fuel cycle closed", "yes" if lt.fuel_cycle_closed else "no", "helion_lifetime_limiter"),
        ))
        _render_metrics_row((
            ("Total fusion energy", _fmt_sci(lt.E_fus_total, 2), "helion_kpi_e_fus"),
            ("T inventory (incl. decay)", _fmt_sci(snap.N_T, 2), "helion_kpi_tritium_pulse"),
            ("D-T fusion fraction (final)", f"{100.0 * lt.f_dt[-1]:.2f}%", "helion_kpi_p_fus"),
        ))


def _render_lifetime_fusion_split(lt: Any) -> None:
    """Growing D-T branch and neutron/charged split over core life [H-13]/[H-14]."""
    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True,
        subplot_titles=("Fusion branch fractions", "Instantaneous fusion power"),
        vertical_spacing=0.12,
    )
    fig.add_trace(
        go.Scatter(x=lt.t_years, y=lt.f_dt, name="D-T fraction", line=dict(color=COLORS["orange"], width=2)),
        row=1, col=1,
    )
    fig.add_trace(
        go.Scatter(x=lt.t_years, y=lt.f_neutron, name="Neutron fraction", line=dict(color="#9b59b6", width=2)),
        row=1, col=1,
    )
    fig.add_trace(
        go.Scatter(x=lt.t_years, y=lt.f_charged, name="Charged fraction", line=dict(color=COLORS["green"], width=2)),
        row=1, col=1,
    )
    p_mw = lt.P_fus_W / 1.0e6
    fig.add_trace(
        go.Scatter(x=lt.t_years, y=p_mw, name="P_fus", line=dict(color=COLORS["cyan"], width=2)),
        row=2, col=1,
    )
    fig.update_xaxes(title_text="Core age [yr]", row=2, col=1)
    fig.update_yaxes(title_text="Fraction of P_fus [—]", row=1, col=1)
    fig.update_yaxes(title_text="Fusion power [MW]", row=2, col=1)
    _styled_figure(fig, height=420, title="Fusion Mix Over Lifetime")
    render_plotly_chart(fig, use_container_width=True)


def _render_lifetime_trajectories(lt: Any) -> None:
    """Core inventory trajectories with scaled y-axes for readability."""
    panels: tuple[tuple[int, int, Any, str, str, str], ...] = (
        (1, 1, lt.N_D, "Deuterium bulk", "particles", COLORS["cyan"]),
        (1, 2, lt.N_He3, "Helium-3 bulk", "particles", COLORS["green"]),
        (1, 3, lt.N_T, "Tritium inventory", "particles", COLORS["orange"]),
        (2, 1, lt.N_He3_bred_cum, "³He bred (D-D)", "particles", "#2ecc71"),
        (2, 2, lt.N_T_prod_cum, "T bred (gross)", "particles", "#f39c12"),
        (2, 3, lt.N_cap_cycles, "Capacitor cycles", "cycles", "#e74c3c"),
    )
    fig = make_subplots(
        rows=2,
        cols=3,
        subplot_titles=tuple(title for _, _, _, title, _, _ in panels),
        vertical_spacing=0.14,
        horizontal_spacing=0.06,
    )
    for row, col, y_raw, _title, unit, color in panels:
        y_scaled, y_label = _scaled_plot_series(np.asarray(y_raw, dtype=float), unit=unit)
        fig.add_trace(
            go.Scatter(
                x=lt.t_years,
                y=y_scaled,
                name=_title,
                line=dict(color=color, width=2),
                showlegend=False,
            ),
            row=row,
            col=col,
        )
        fig.update_yaxes(title_text=y_label, tickformat=".2f", row=row, col=col)
    fig.update_xaxes(title_text="Core age [yr]")
    _styled_figure(fig, height=520, title="Core Inventory Over Lifetime")
    render_plotly_chart(fig, use_container_width=True)


def _render_multi_pulse_panel() -> None:
    """Mode B — N-pulse accumulation results."""
    st.markdown('<div class="panel-card"><h4>MultiPulse results</h4>', unsafe_allow_html=True)

    col_run, col_clear = st.columns([1, 5])
    with col_run:
        run_clicked = st.button("Run train", key="helion_run_mode_b", type="primary")
    with col_clear:
        if st.button("Clear", key="helion_clear_mode_b"):
            st.session_state[_RESULT_KEY_B] = None
            st.session_state[_LAST_RUN_KEY_B] = None
            st.rerun()

    if run_clicked:
        try:
            mp = _multi_params_from_session()
            with st.spinner(f"Integrating {mp.n_pulses} FRC pulses at {mp.f_rep:.1f} Hz…"):
                result = run_mode_b(mp, profile=_active_profile())
            st.session_state[_RESULT_KEY_B] = result
            st.session_state[_LAST_RUN_KEY_B] = datetime.datetime.now().isoformat(timespec="seconds")
            st.rerun()
        except Exception as exc:
            st.error(f"MultiPulse run failed: {exc}")

    result: MultiPulseRunResult | None = st.session_state.get(_RESULT_KEY_B)
    if result is None:
        st.info("Set train parameters in the sidebar, then press **Run train**.")
    else:
        multi = result.multi
        diag = extract_burn_peak_diagnostics(result.single_reference)
        render_helion_run_kpis(
            result.single_reference,
            diag,
            key_prefix="helion_mode_b",
        )
        _render_trajectory_plots(result.single_reference)
        _render_train_summary(multi)
        if st.session_state.get(_LAST_RUN_KEY_B):
            st.caption(f"Last run: {st.session_state[_LAST_RUN_KEY_B]}")

    st.markdown("</div>", unsafe_allow_html=True)


def _render_lifetime_panel() -> None:
    """Mode C — quasi-static core lifetime results."""
    st.markdown('<div class="panel-card"><h4>Lifetime results</h4>', unsafe_allow_html=True)

    col_run, col_clear = st.columns([1, 5])
    with col_run:
        run_clicked = st.button("Run lifetime", key="helion_run_mode_c", type="primary")
    with col_clear:
        if st.button("Clear", key="helion_clear_mode_c"):
            st.session_state[_RESULT_KEY_C] = None
            st.session_state[_LAST_RUN_KEY_C] = None
            st.rerun()

    if run_clicked:
        try:
            lp = _lifetime_params_from_session()
            with st.spinner(f"Running {lp.t_years:.1f}-year lifetime simulation…"):
                result = run_mode_c(
                    lp,
                    profile=_active_profile(),
                    lever_overrides=_lever_overrides_from_session(),
                )
            st.session_state[_RESULT_KEY_C] = result
            st.session_state[_LAST_RUN_KEY_C] = datetime.datetime.now().isoformat(timespec="seconds")
            st.rerun()
        except Exception as exc:
            st.error(f"Lifetime run failed: {exc}")

    result: LifetimeRunBundle | None = st.session_state.get(_RESULT_KEY_C)
    if result is None:
        st.info("Set lifetime parameters in the sidebar, then press **Run lifetime**.")
    else:
        lt = result.lifetime
        snap = lt.final_snapshot
        diag = extract_burn_peak_diagnostics(result.reference_pulse)
        render_helion_run_kpis(
            result.reference_pulse,
            diag,
            key_prefix="helion_mode_c",
        )
        _render_lifetime_trajectories(lt)
        _render_lifetime_fusion_split(lt)
        _render_lifetime_summary(lt, snap)
        if st.session_state.get(_LAST_RUN_KEY_C):
            st.caption(f"Last run: {st.session_state[_LAST_RUN_KEY_C]}")

    st.markdown("</div>", unsafe_allow_html=True)


# Top-level narrative labels retained for legacy section functions / tests. The live UI is
# now a SINGLE educational mode (the five-beat Lackner-dispute walkthrough); these keys no
# longer gate a Section radio.
_VIEW_POLARIS = "Polaris / Lackner"
_VIEW_HYP_ORION = "Hypothetical / Orion"
_VIEWS = (_VIEW_POLARIS, _VIEW_HYP_ORION)


def render_helion_panel(*, include_sidebar: bool = True) -> None:
    """Helion panel — a single educational walkthrough of the Lackner dispute.

    Collapses the former two-view (Faithful / Exploration) UI into one guided narrative
    page (HelionTwoModeSpec.md superseded on presentation only — the physics engine, the
    §6.2 engine-identity seam, and the honest-framing gates are unchanged). Sidebar carries
    only the three rebuttal levers + circuit recovery; the page auto-computes on load.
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
