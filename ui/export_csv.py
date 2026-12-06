# ui/export_csv.py — CSV export helpers for simulation time series (Phase 8).
# No physics; serializes solver output dicts for Streamlit download buttons.

from __future__ import annotations

import csv
import io
from typing import Any

import numpy as np
import streamlit as st


def timeseries_to_csv(
    data: dict[str, Any],
    columns: list[str],
    time_key: str = "t_days",
) -> str:
    """
    Build a CSV string from parallel 1-D arrays in a result dict.

    Args:
        data:      simulation result dict (e.g. from run_pwr_long)
        columns:   keys to export (must share length with time_key)
        time_key:  abscissa column name and array key

    Returns:
        csv_text: UTF-8 CSV content
    """
    if time_key not in data:
        raise KeyError(f"time key '{time_key}' not in data")
    t = np.asarray(data[time_key])
    n = len(t)
    buf = io.StringIO()
    writer = csv.writer(buf)
    header = [time_key] + list(columns)
    writer.writerow(header)
    for i in range(n):
        row = [float(t[i])]
        for col in columns:
            if col not in data:
                raise KeyError(f"column '{col}' not in data")
            arr = np.asarray(data[col])
            if len(arr) != n:
                raise ValueError(f"column '{col}' length {len(arr)} != {n}")
            val = arr[i]
            row.append(float(val) if np.isscalar(val) or np.ndim(val) == 0 else val)
        writer.writerow(row)
    return buf.getvalue()


def render_csv_download(
    label: str,
    data: dict[str, Any],
    columns: list[str],
    filename: str,
    *,
    time_key: str = "t_days",
    help_text: str | None = None,
) -> None:
    """
    Streamlit download button for a simulation time series.

    Args:
        label:     button label
        data:      result dict
        columns:   series keys to include
        filename:  suggested download filename (.csv)
        time_key:  time axis key
        help_text: optional tooltip
    """
    try:
        csv_text = timeseries_to_csv(data, columns, time_key=time_key)
    except (KeyError, ValueError) as exc:
        st.warning(f"CSV export unavailable: {exc}")
        return
    st.download_button(
        label=label,
        data=csv_text,
        file_name=filename,
        mime="text/csv",
        help=help_text or "Comma-separated time series from the current simulation",
    )


def render_short_scale_csv(
    sol: Any,
    *,
    filename: str = "short_scale.csv",
    is_pwr: bool = True,
) -> None:
    """
    Export short-scale ODE solution to CSV.

    Args:
        sol:      OdeResult from run_pwr_short
        filename: download filename
        is_pwr:   True for 13-state PWR; False for 8-state Helion pulse vector
    """
    t = sol.t
    if is_pwr:
        from config import IDX_N, IDX_TCOOL, IDX_TFUEL, IDX_XE

        names = ["n", "T_fuel_C", "T_cool_C", "Xe"]
        rows = np.vstack([
            sol.y[IDX_N],
            sol.y[IDX_TFUEL],
            sol.y[IDX_TCOOL],
            sol.y[IDX_XE],
        ])
    else:
        from config import HELION_IDX_N_D, HELION_IDX_N_HE3, HELION_IDX_W

        names = ["W_J", "N_D", "N_He3"]
        rows = np.vstack([
            sol.y[HELION_IDX_W],
            sol.y[HELION_IDX_N_D],
            sol.y[HELION_IDX_N_HE3],
        ])

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["t_s"] + names)
    for i in range(len(t)):
        writer.writerow([float(t[i])] + [float(rows[j, i]) for j in range(rows.shape[0])])
    st.download_button(
        "Download short-scale CSV",
        data=buf.getvalue(),
        file_name=filename,
        mime="text/csv",
    )
