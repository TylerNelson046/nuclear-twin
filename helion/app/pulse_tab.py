# helion/app/pulse_tab.py — Streamlit pulse-mode tab for the Helion FRC twin.
# Mirrors ui/transient.py (PWR transient tab) at the Helion level.
# Renders single-pulse and multi-pulse results; reads inputs from sidebar via inputs dict.
# No physics here — calls helion/modes/single_pulse.py or multi_pulse.py.

from __future__ import annotations

from typing import Any


def render_pulse_tab(inputs: dict[str, Any]) -> None:
    """
    Render the Helion pulse tab (single and multi-pulse views).

    Args:
        inputs: dict from app.py sidebar with keys:
                  eta_direct [dimensionless], T_pre_keV, T_post_keV,
                  rep_rate_hz, P_heat_W, pulse_s, n_pulses, plant_year
    """
    raise NotImplementedError
