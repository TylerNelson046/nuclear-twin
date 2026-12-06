# ui/data_registry.py — Named datasets for the data panel dropdown.

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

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


def _pwr_baseline_window_df() -> pd.DataFrame | None:
    import streamlit as st
    from cache.baseline import baseline_window, ensure_baseline_pwr
    from solvers.zoom import window_half_width_years

    anchor = st.session_state.get("zoom_anchor")
    if anchor is None or "baseline_pwr" not in st.session_state:
        return None
    baseline = ensure_baseline_pwr(st.session_state)
    half_w = window_half_width_years(anchor.timescale)
    window = baseline_window(baseline, anchor.t_anchor_years, half_w)
    cols = ["t_years", "B", "BU", "P_elec_MW", "power_frac", "eta_SG"]
    if "delta_DBTT" in window:
        cols.append("delta_DBTT")
    data = {c: np.asarray(window[c]) for c in cols if c in window}
    return pd.DataFrame(data)


def _pwr_short_scale_df() -> pd.DataFrame | None:
    import streamlit as st
    from config import IDX_I, IDX_N, IDX_PM, IDX_SM, IDX_TCOOL, IDX_TFUEL, IDX_XE, P_RATED_TH, pcm

    sol = st.session_state.get("pwr_short_sol")
    comps = st.session_state.get("pwr_short_comps")
    if sol is None:
        return None
    return pd.DataFrame({
        "t_s": sol.t,
        "power_MWth": sol.y[IDX_N] * P_RATED_TH / 1e6,
        "T_fuel_C": sol.y[IDX_TFUEL],
        "T_cool_C": sol.y[IDX_TCOOL],
        "Xe": sol.y[IDX_XE],
        "Sm": sol.y[IDX_SM],
        "I": sol.y[IDX_I],
        "Pm": sol.y[IDX_PM],
        "rho_total_pcm": pcm(comps["total"]) if comps else np.zeros_like(sol.t),
        "rho_xe_pcm": pcm(comps["xenon"]) if comps else np.zeros_like(sol.t),
    })


def _pwr_fuel_cycle_df() -> pd.DataFrame | None:
    import streamlit as st

    n_cycles = st.session_state.get("pwr_ctrl_cycles", 1)
    key = f"pwr_long_{n_cycles}"
    res = st.session_state.get(key)
    if res is None:
        return None
    return pd.DataFrame({
        "t_days": res["t_days"],
        "B_ppm": res["B"],
        "BU_MWd_tU": res["BU"],
        "P_elec_MW": res["P_elec_MW"],
        "power_frac": res["power_frac"],
        "eta_SG": res["eta_SG"],
    })


def _pwr_aging_df() -> pd.DataFrame | None:
    import streamlit as st

    sim_years = st.session_state.get("pwr_ctrl_aging_years", 40)
    plug = st.session_state.get("pwr_ctrl_plug_pct", 0.0)
    key = f"pwr_aging_{sim_years}_{plug:.1f}"
    res = st.session_state.get(key)
    if res is None:
        return None
    return pd.DataFrame({
        "t_years": res["t_days"] / 365.25,
        "delta_DBTT_C": res["delta_DBTT"],
        "eta_SG": res["eta_SG"],
        "P_elec_MW": res["P_elec_MW"],
        "delta_ox_um": res["delta_ox_um"],
        "fc_MPa": res["fc_MPa"],
        "fluence": res["fluence"],
    })


def _pwr_events_df() -> pd.DataFrame | None:
    import streamlit as st

    n_cycles = st.session_state.get("pwr_ctrl_ev_cycles", 1)
    from ui.event_editor import get_session_scheduler

    scheduler = get_session_scheduler()
    evt_fp = str([(e.event_type, e.t_start_years, e.duration_years, e.params) for e in scheduler.events])
    key = f"pwr_events_{n_cycles}_{hash(evt_fp)}"
    res = st.session_state.get(key)
    if res is None:
        return None
    df = pd.DataFrame({
        "t_days": res["t_days"],
        "P_elec_MW": res["P_elec_MW"],
        "power_frac": res["power_frac"],
    })
    if "mdot_frac" in res:
        df["mdot_frac"] = res["mdot_frac"]
    return df


def _pwr_strategic_summary_df() -> pd.DataFrame | None:
    import streamlit as st
    from ui.strategic_aging_chart import strategic_summary_df

    baseline = st.session_state.get("baseline_pwr")
    if baseline is None:
        return None
    return strategic_summary_df(baseline)


def _pwr_validity_df() -> pd.DataFrame:
    from ui.physics_docs import VALIDITY_ROWS

    rows = [r for r in VALIDITY_ROWS if r.get("reactor") in ("PWR", "Both")]
    return pd.DataFrame(rows)


def get_pwr_data_views() -> dict[str, DataView]:
    """Registry of PWR data tables for the dropdown."""
    return {
        "baseline_window": DataView(
            "Baseline @ timeline window",
            ["t_years", "B", "BU", "P_elec_MW", "power_frac", "eta_SG"],
            "t_years",
            "pwr_baseline_window.csv",
            _pwr_baseline_window_df,
        ),
        "short_transient": DataView(
            "Short-scale transient",
            ["t_s", "power_MWth", "T_fuel_C", "T_cool_C", "rho_total_pcm"],
            "t_s",
            "pwr_short_scale.csv",
            _pwr_short_scale_df,
        ),
        "fuel_cycle": DataView(
            "Fuel cycle (18 months)",
            ["t_days", "B_ppm", "BU_MWd_tU", "P_elec_MW"],
            "t_days",
            "pwr_fuel_cycle.csv",
            _pwr_fuel_cycle_df,
        ),
        "aging_60yr": DataView(
            "60-year material aging",
            ["t_years", "delta_DBTT_C", "eta_SG", "delta_ox_um"],
            "t_years",
            "pwr_aging.csv",
            _pwr_aging_df,
        ),
        "events": DataView(
            "Events vs baseline",
            ["t_days", "P_elec_MW", "power_frac"],
            "t_days",
            "pwr_events.csv",
            _pwr_events_df,
        ),
        "strategic_summary": DataView(
            "60-yr strategic summary (all 5 tracks)",
            ["t_years", "cycle", "B_ppm", "delta_DBTT_C", "eta_SG",
             "P_elec_MW", "cf_pct_annual", "delta_ox_um"],
            "t_years",
            "pwr_strategic_60yr.csv",
            _pwr_strategic_summary_df,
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


def _helion_baseline_window_df() -> pd.DataFrame | None:
    import streamlit as st
    from cache.baseline import ensure_baseline_helion, helion_baseline_window
    from solvers.zoom import helion_window_half_width_years

    anchor = st.session_state.get("zoom_anchor")
    if anchor is None:
        return None
    baseline = ensure_baseline_helion(st.session_state)
    half_w = helion_window_half_width_years(anchor.timescale)
    window = helion_baseline_window(baseline, anchor.t_anchor_years, half_w)
    return pd.DataFrame({
        "t_years": window["t_years"],
        "Z_eff": window["Z_eff"],
        "dpa": window["dpa"],
        "Mdot_He3_g_s": window["Mdot_He3_g_s"],
        "P_elec_MW": window["P_elec_MW"],
    })


def _helion_validity_df() -> pd.DataFrame:
    from ui.physics_docs import VALIDITY_ROWS

    rows = [r for r in VALIDITY_ROWS if r.get("reactor") in ("Helion", "Helion FRC", "Both")]
    return pd.DataFrame(rows)


def get_helion_data_views() -> dict[str, DataView]:
    """Registry of Helion data tables."""
    return {
        "baseline_window": DataView(
            "Baseline @ timeline window",
            ["t_years", "Z_eff", "dpa", "P_elec_MW"],
            "t_years",
            "helion_baseline_window.csv",
            _helion_baseline_window_df,
        ),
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
