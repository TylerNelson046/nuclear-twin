# ui/data_panel.py — Data table dropdown with CSV export.

from __future__ import annotations

import io

import streamlit as st

from ui.data_registry import DataView, get_helion_data_views, get_pwr_data_views
from ui.info_blurbs import blurb


def render_data_panel(reactor: str) -> None:
    """
    Dropdown to select and display a simulation data table.

    Args:
        reactor: 'PWR' or 'Helion'
    """
    st.caption(blurb("data_panel"))
    views = get_pwr_data_views() if reactor == "PWR" else get_helion_data_views()
    labels = {k: v.label for k, v in views.items()}
    choice = st.selectbox(
        "View data",
        options=list(labels.keys()),
        format_func=lambda k: labels[k],
        key=f"{reactor}_data_view",
        help="Pick a dataset from your last simulation run.",
    )
    view: DataView = views[choice]
    df = view.builder()
    if df is None or df.empty:
        st.info("No data for this view yet. Run the matching simulation mode first.")
        return
    st.dataframe(df, width="stretch", height=280)
    csv_buf = io.StringIO()
    df.to_csv(csv_buf, index=False)
    st.download_button(
        "Download CSV",
        csv_buf.getvalue(),
        file_name=view.csv_name,
        mime="text/csv",
        key=f"{reactor}_dl_{choice}",
    )
