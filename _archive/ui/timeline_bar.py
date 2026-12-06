# ui/timeline_bar.py — Global horizontal timeline (mockup-style).

from __future__ import annotations

import streamlit as st

from cache.baseline import interpolate_baseline, interpolate_helion_baseline
from config import HELION_LIFETIME_YEARS, PWR_LIFETIME_YEARS
from solvers.zoom import ZoomAnchor, make_anchor
from ui.timeline import ZOOM_LEVELS


def _decade_ticks(max_years: int) -> list[int]:
    ticks = [0]
    y = 10
    while y <= max_years:
        ticks.append(y)
        y += 10
    if max_years not in ticks:
        ticks.append(max_years)
    return ticks


def render_pwr_timeline_bar(key_prefix: str = "pwr_tl") -> ZoomAnchor:
    """
    Horizontal timeline for PWR; stores anchor and snapshot in session_state.

    Returns:
        ZoomAnchor for the selected plant instant.
    """
    st.markdown('<div class="panel-card"><h4>Timeline</h4>', unsafe_allow_html=True)

    max_y = PWR_LIFETIME_YEARS
    default_y = min(30, max_y)

    year = st.slider(
        "Plant age [years]",
        0,
        max_y,
        default_y,
        key=f"{key_prefix}_year",
        help="Scrub along the 60-year plant lifetime.",
    )

    ticks = _decade_ticks(max_y)
    tick_cols = st.columns(len(ticks))
    for col, t in zip(tick_cols, ticks):
        col.markdown(
            f'<div class="timeline-ticks" style="text-align:center;">Yr {t}</div>',
            unsafe_allow_html=True,
        )

    zoom_level = st.selectbox(
        "Zoom to",
        ZOOM_LEVELS,
        index=0,
        key=f"{key_prefix}_zoom",
    )

    month, day, hour, minute, second = 1, 1, 0, 0, 0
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
    st.session_state["zoom_anchor"] = anchor

    if "baseline_pwr" in st.session_state:
        snap = interpolate_baseline(st.session_state["baseline_pwr"], anchor.t_anchor_years)
        st.session_state["pwr_last_snapshot"] = snap

    st.caption(
        f"**{anchor.timescale.value}** · age **{anchor.t_anchor_years:.3f} yr** · "
        f"Y{year} M{month} D{day} {hour:02d}:{minute:02d}:{second:02d}"
    )
    st.markdown("</div>", unsafe_allow_html=True)
    return anchor


def render_helion_timeline_bar(key_prefix: str = "helion_tl") -> ZoomAnchor:
    """Horizontal timeline for Helion 1-year core lifetime."""
    st.markdown('<div class="panel-card"><h4>Timeline</h4>', unsafe_allow_html=True)

    max_y_int = max(1, int(HELION_LIFETIME_YEARS))
    year = st.slider(
        "Core age [years]",
        0,
        max_y_int,
        0,
        key=f"{key_prefix}_year",
    )

    zoom_level = st.selectbox(
        "Zoom to",
        ZOOM_LEVELS,
        index=0,
        key=f"{key_prefix}_zoom",
    )

    month, day, hour, minute, second = 1, 1, 0, 0, 0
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
    st.session_state["zoom_anchor"] = anchor

    if "baseline_helion" in st.session_state:
        snap = interpolate_helion_baseline(
            st.session_state["baseline_helion"], anchor.t_anchor_years
        )
        st.session_state["helion_last_snapshot"] = snap

    st.caption(
        f"**{anchor.timescale.value}** · age **{anchor.t_anchor_years:.4f} yr** · "
        f"Y{year} M{month} D{day} {hour:02d}:{minute:02d}:{second:02d}"
        + (f" · pulse **{pulse_index}**" if zoom_level in ("Hour", "Minute", "Second") else "")
    )
    st.markdown("</div>", unsafe_allow_html=True)
    return anchor
