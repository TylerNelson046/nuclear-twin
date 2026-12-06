# ui/timeline.py — Multi-timescale zoom navigation (Phase 5).
# Year → Month → Day → Hour → Minute → Second hierarchy for PWR 60-year lifetime.
# Returns a ZoomAnchor; physics runs in solvers/zoom.py (not here).

from __future__ import annotations

import streamlit as st

from config import HELION_LIFETIME_YEARS, PWR_LIFETIME_YEARS
from solvers.zoom import ZoomAnchor, make_anchor


ZOOM_LEVELS = ["Year", "Month", "Day", "Hour", "Minute", "Second"]


def render_pwr_timeline(
    max_years: int = PWR_LIFETIME_YEARS,
    key_prefix: str = "tl",
) -> ZoomAnchor:
    """
    Render cascading time sliders and return the selected zoom anchor.

    Slider visibility follows SPEC Phase 5:
      - Year always visible
      - Month appears at Month zoom and finer
      - Day at Day zoom and finer
      - Hour / Minute / Second at progressively finer zoom

    Args:
        max_years:   maximum plant age [years]
        key_prefix:  Streamlit widget key prefix (avoid collisions across tabs)

    Returns:
        ZoomAnchor with timescale and absolute plant time
    """
    st.subheader("Timescale zoom")
    zoom_level = st.selectbox(
        "Zoom to",
        ZOOM_LEVELS,
        index=0,
        key=f"{key_prefix}_zoom_level",
        help="Finer levels use short-scale kinetics (MESO/MICRO); coarser levels use the 60-yr baseline.",
    )

    year = st.slider(
        "Year",
        0,
        max_years,
        min(30, max_years),
        key=f"{key_prefix}_year",
    )

    month = 1
    day = 1
    hour = 0
    minute = 0
    second = 0

    if zoom_level in ("Month", "Day", "Hour", "Minute", "Second"):
        month = st.slider("Month", 1, 12, 6, key=f"{key_prefix}_month")

    if zoom_level in ("Day", "Hour", "Minute", "Second"):
        day = st.slider("Day", 1, 30, 15, key=f"{key_prefix}_day")

    if zoom_level in ("Hour", "Minute", "Second"):
        hour = st.slider("Hour", 0, 23, 12, key=f"{key_prefix}_hour")

    if zoom_level in ("Minute", "Second"):
        minute = st.slider("Minute", 0, 59, 0, key=f"{key_prefix}_minute")

    if zoom_level == "Second":
        second = st.slider("Second", 0, 59, 0, key=f"{key_prefix}_second")

    anchor = make_anchor(zoom_level, year, month, day, hour, minute, second)

    ts_label = anchor.timescale.value
    st.caption(
        f"**Active timescale:** {ts_label} · "
        f"Plant age **{anchor.t_anchor_years:.3f} yr** "
        f"({anchor.t_anchor_s / 86400:.1f} days) · "
        f"Calendar Y{year} M{month} D{day} {hour:02d}:{minute:02d}:{second:02d}"
    )
    return anchor


def render_helion_timeline(
    max_years: float = HELION_LIFETIME_YEARS,
    key_prefix: str = "htl",
) -> ZoomAnchor:
    """
    Helion 1-year timescale zoom (mirrors PWR hierarchy). Phase 7.

    Pulse selector appears when Hour, Minute, or Second zoom is selected (SPEC).

    Args:
        max_years:   maximum core age [years] (default 1)
        key_prefix:  Streamlit widget key prefix

    Returns:
        ZoomAnchor; pulse_index stored in st.session_state[{key_prefix}_pulse]
    """
    st.subheader("Timescale zoom")
    zoom_level = st.selectbox(
        "Zoom to",
        ZOOM_LEVELS,
        index=0,
        key=f"{key_prefix}_zoom_level",
        help="Finer levels run single-pulse ODE (Phase 6); coarser levels use 1-yr baseline.",
    )

    max_y_int = max(1, int(max_years))
    year = st.slider("Year", 0, max_y_int, 0, key=f"{key_prefix}_year")

    month = 1
    day = 1
    hour = 0
    minute = 0
    second = 0
    pulse_index = 0

    if zoom_level in ("Month", "Day", "Hour", "Minute", "Second"):
        month = st.slider("Month", 1, 12, 6, key=f"{key_prefix}_month")

    if zoom_level in ("Day", "Hour", "Minute", "Second"):
        day = st.slider("Day", 1, 30, 15, key=f"{key_prefix}_day")

    if zoom_level in ("Hour", "Minute", "Second"):
        hour = st.slider("Hour", 0, 23, 12, key=f"{key_prefix}_hour")
        r_pulse = st.session_state.get("helion_r_pulse", 1.0)
        pulses_per_hour = max(1, int(r_pulse * 3600))
        pulse_index = st.slider(
            "Pulse # (within hour)",
            0,
            min(pulses_per_hour - 1, 3600),
            0,
            key=f"{key_prefix}_pulse",
        )

    if zoom_level in ("Minute", "Second"):
        minute = st.slider("Minute", 0, 59, 0, key=f"{key_prefix}_minute")

    if zoom_level == "Second":
        second = st.slider("Second", 0, 59, 0, key=f"{key_prefix}_second")

    anchor = make_anchor(zoom_level, year, month, day, hour, minute, second)
    st.session_state[f"{key_prefix}_pulse_index"] = pulse_index

    st.caption(
        f"**Active timescale:** {anchor.timescale.value} · "
        f"Core age **{anchor.t_anchor_years:.4f} yr** "
        f"({anchor.t_anchor_s / 86400:.2f} days) · "
        f"Y{year} M{month} D{day} {hour:02d}:{minute:02d}:{second:02d}"
        + (f" · pulse **{pulse_index}**" if zoom_level in ("Hour", "Minute", "Second") else "")
    )
    return anchor
