# ui/data_registry.py — Named datasets for the data panel dropdown.
#
# Phase 3: PWR long-scale / strategic / aging views removed with the lifetime apparatus.

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd


@dataclass
class DataView:
    """One selectable table in the data panel."""

    label: str
    columns: list[str]
    time_key: str
    csv_name: str
    builder: Callable[[], pd.DataFrame | None]


def _pwr_short_scale_df() -> pd.DataFrame | None:
    import streamlit as st
    from config import IDX_I, IDX_N, IDX_PM, IDX_SM, IDX_TCOOL, IDX_TFUEL, IDX_XE, P_RATED_TH, pcm

    sol = st.session_state.get("pwr_short_sol") or st.session_state.get("last_transient_sol")
    comps = st.session_state.get("pwr_short_comps")
    if sol is None:
        return None
    rho_total = (
        pcm(comps["total"]) if comps is not None
        else np.zeros_like(sol.t)
    )
    rho_xe = (
        pcm(comps["xenon"]) if comps is not None
        else np.zeros_like(sol.t)
    )
    return pd.DataFrame({
        "t_s": sol.t,
        "power_MWth": sol.y[IDX_N] * P_RATED_TH / 1e6,
        "T_fuel_C": sol.y[IDX_TFUEL],
        "T_cool_C": sol.y[IDX_TCOOL],
        "Xe": sol.y[IDX_XE],
        "Sm": sol.y[IDX_SM],
        "I": sol.y[IDX_I],
        "Pm": sol.y[IDX_PM],
        "rho_total_pcm": rho_total,
        "rho_xe_pcm": rho_xe,
    })


def _pwr_validity_df() -> pd.DataFrame:
    from ui.physics_docs import VALIDITY_ROWS

    rows = [r for r in VALIDITY_ROWS if r.get("reactor") in ("PWR", "Both")]
    return pd.DataFrame(rows)


def get_pwr_data_views() -> dict[str, DataView]:
    """Registry of PWR data tables for the dropdown (Transient-scale only)."""
    return {
        "short_transient": DataView(
            "Short-scale transient",
            ["t_s", "power_MWth", "T_fuel_C", "T_cool_C", "rho_total_pcm"],
            "t_s",
            "pwr_short_scale.csv",
            _pwr_short_scale_df,
        ),
        "validity": DataView(
            "Physics validity (PWR)",
            ["equation", "grounding", "caveat"],
            "equation",
            "pwr_validity.csv",
            _pwr_validity_df,
        ),
    }


def _helion_pulse_df() -> pd.DataFrame | None:
    import streamlit as st
    from config import HELION_IDX_N_D, HELION_IDX_N_HE3, HELION_IDX_W

    res = st.session_state.get("helion_single")
    if res is None:
        return None
    sol = res["sol"]
    return pd.DataFrame({
        "t_ms": sol.t * 1e3,
        "T_keV": res["temps"],
        "W_MJ": sol.y[HELION_IDX_W] / 1e6,
        "N_D": sol.y[HELION_IDX_N_D],
        "N_He3": sol.y[HELION_IDX_N_HE3],
    })


def _helion_npulse_df() -> pd.DataFrame | None:
    import streamlit as st

    res = st.session_state.get("helion_npulse")
    if res is None:
        return None
    return pd.DataFrame({
        "t_ms": res["t"] * 1e3,
        "T_keV": res["temps"],
    })


def _helion_lifetime_df() -> pd.DataFrame | None:
    import streamlit as st

    res = st.session_state.get("baseline_helion")
    if res is None:
        return None
    return pd.DataFrame({
        "t_years": res["t_years"],
        "N_D": res["N_D"],
        "N_He3": res["N_He3"],
        "dpa": res["dpa"],
        "Z_eff": res["Z_eff"],
        "P_fus_MW": res["P_fus_MW"],
        "P_elec_MW": res["P_elec_MW"],
    })


def _helion_validity_df() -> pd.DataFrame:
    from ui.physics_docs import VALIDITY_ROWS

    rows = [r for r in VALIDITY_ROWS if r.get("reactor") in ("Helion", "Helion FRC", "Both")]
    return pd.DataFrame(rows)


def get_helion_data_views() -> dict[str, DataView]:
    """Registry of Helion data tables."""
    return {
        "single_pulse": DataView(
            "Single pulse",
            ["t_ms", "T_keV", "W_MJ", "N_D", "N_He3"],
            "t_ms",
            "helion_single_pulse.csv",
            _helion_pulse_df,
        ),
        "n_pulse": DataView(
            "N-pulse train",
            ["t_ms", "T_keV"],
            "t_ms",
            "helion_npulse.csv",
            _helion_npulse_df,
        ),
        "lifetime_1yr": DataView(
            "1-year lifetime",
            ["t_years", "N_He3", "dpa", "Z_eff", "P_elec_MW"],
            "t_years",
            "helion_1yr_lifetime.csv",
            _helion_lifetime_df,
        ),
        "validity": DataView(
            "Physics validity (Helion)",
            ["equation", "grounding", "caveat"],
            "equation",
            "helion_validity.csv",
            _helion_validity_df,
        ),
    }
