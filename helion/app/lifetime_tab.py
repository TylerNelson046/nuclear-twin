# helion/app/lifetime_tab.py — Streamlit lifetime tab for the Helion FRC twin.
# Mirrors ui/lifetime.py (PWR 60-year lifetime tab) at the Helion level.
# Shows 1-year fuel depletion, dpa, Z_eff/τ_E degradation, and power output.
# No physics here — reads baseline from st.session_state['helion_baseline'].

from __future__ import annotations


def render_lifetime_tab(plant_year: float, *, eta_direct: float = 0.0) -> None:
    """
    Render the Helion 1-year lifetime tab.

    Args:
        plant_year: core age anchor for the zoom slider [years]
        eta_direct: user-supplied direct conversion efficiency [dimensionless] (A11)
    """
    raise NotImplementedError
