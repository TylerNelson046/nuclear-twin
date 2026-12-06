# helion/app/presets.py — One-click sidebar scenario presets (fixed 50/50 D-He³ mix).
# Mirrors PWR transient scenario buttons (ui/transient.py::_apply_scenario).

from __future__ import annotations

from dataclasses import dataclass

import streamlit as st

from helion.config import ETA_DEC_REALISTIC, HELION_T_BURN_KEV, HELION_T_PRE_KEV


@dataclass(frozen=True)
class HelionPreset:
    """Sidebar slider preset bundle."""

    name: str
    description: str
    values: dict[str, float | int]


HELION_PRESETS: dict[str, HelionPreset] = {
    "nominal": HelionPreset(
        name="Nominal design",
        description="Default FRC operating point: T_pre=2 keV → T_post=100 keV, fill=0.7 (static β≈0.5, safely below β=1).",
        values={
            "helion_fill_density": 0.7,
            "helion_magnet_strength_kev": int(HELION_T_BURN_KEV),
            "helion_pulse_speed_kev": HELION_T_PRE_KEV,
            "helion_pulse_offset_ms": 0.0,
            "helion_hold_duration_ms": 30,
            "helion_eta_dec": ETA_DEC_REALISTIC,
        },
    ),
    "underdriven": HelionPreset(
        name="Underdriven",
        description="Low compression (T_post=50 keV, T_pre=4 keV, hold=10 ms) — insufficient heating for net fusion. Q_sci < 0 (SC-1 edge case).",
        values={
            "helion_fill_density": 1.0,
            "helion_magnet_strength_kev": 50,
            "helion_pulse_speed_kev": 4.0,
            "helion_pulse_offset_ms": 0.0,
            "helion_hold_duration_ms": 10,
            "helion_eta_dec": ETA_DEC_REALISTIC,
        },
    ),
    "magnet_quench": HelionPreset(
        name="Magnet quench",
        description="1 ms hold — magnet quench mid-pulse (SC-3 edge case). Fusion energy suppressed.",
        values={
            "helion_fill_density": 1.0,
            "helion_magnet_strength_kev": int(HELION_T_BURN_KEV),
            "helion_pulse_speed_kev": HELION_T_PRE_KEV,
            "helion_pulse_offset_ms": 0.0,
            "helion_hold_duration_ms": 1,
            "helion_eta_dec": ETA_DEC_REALISTIC,
        },
    ),
    "conservative": HelionPreset(
        name="Conservative compression",
        description="Lower compression ratio (T_post=75 keV, T_pre=5 keV) — reduced β and fusion yield.",
        values={
            "helion_fill_density": 1.0,
            "helion_magnet_strength_kev": 75,
            "helion_pulse_speed_kev": 5.0,
            "helion_pulse_offset_ms": 0.0,
            "helion_hold_duration_ms": 30,
            "helion_eta_dec": ETA_DEC_REALISTIC,
        },
    ),
    "aggressive": HelionPreset(
        name="Aggressive compression",
        description="Higher compression ratio (T_post=150 keV, T_pre=1 keV) — higher peak T and β.",
        values={
            "helion_fill_density": 1.0,
            "helion_magnet_strength_kev": 150,
            "helion_pulse_speed_kev": 1.0,
            "helion_pulse_offset_ms": 0.0,
            "helion_hold_duration_ms": 30,
            "helion_eta_dec": ETA_DEC_REALISTIC,
        },
    ),
}


def apply_preset(key: str) -> None:
    """on_click callback — copy preset slider values into session_state."""
    preset = HELION_PRESETS[key]
    for slider_key, value in preset.values.items():
        st.session_state[slider_key] = value
    st.session_state["helion_active_preset"] = preset.name
    # Clear cached trajectories so the table re-renders with the new parameters
    # rather than showing stale ODE results from a previous parameter set.
    for traj_key in ("sp_trajectory", "mp_trajectory", "lt_trajectory"):
        st.session_state[traj_key] = None


def render_preset_buttons(*, key_prefix: str = "helion") -> None:
    """Render one-click preset buttons in the sidebar (PWR Safety Scenarios pattern)."""
    st.markdown(
        '<div class="panel-card"><h4>Scenario presets</h4>',
        unsafe_allow_html=True,
    )
    st.caption("One-click parameter sets within the fixed 50/50 D–He³ fuel mix.")
    cols = st.columns(2)
    items = list(HELION_PRESETS.items())
    for idx, (preset_key, preset) in enumerate(items):
        with cols[idx % 2]:
            st.button(
                preset.name,
                key=f"{key_prefix}_preset_{preset_key}",
                on_click=apply_preset,
                args=(preset_key,),
                help=preset.description,
                use_container_width=True,
            )
    active = st.session_state.get("helion_active_preset")
    if active:
        st.caption(f"Active preset: **{active}**")
    st.markdown("</div>", unsafe_allow_html=True)
