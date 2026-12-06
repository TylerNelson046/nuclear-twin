# ui/strategic_aging_chart.py — 5-track strategic plant-life timeline chart.
#
# Replaces the individual burnup/power overlay charts in STRATEGIC mode with a
# compact multi-track view covering the full 60-year plant lifetime.
#
# Track 1  Fuel Cycles         — colored operating blocks, outage gaps, cycle labels
# Track 2  Boron [ppm]         — sawtooth with EOC warning zone below 300 ppm
# Track 3  RPV ΔDBTT [°C]      — slow-rising embrittlement + surveillance markers
# Track 4  Capacity Factor [%] — annual bars, color-coded by performance tier
# Track 5  License Status      — operating → renewal → extended → expired bands
#
# Data source: ensure_baseline_pwr() — 60-year PWR long-scale baseline.
# No physics calculated here; display only.

from __future__ import annotations

from typing import Any

import numpy as np
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from config import (
    BU_EOC_CALIBRATED,
    CYCLE_DAYS,
    CYCLE_TOTAL_DAYS,
    OUTAGE_DAYS,
    P_RATED_ELEC,
    PWR_LIFETIME_YEARS,
)
from ui.theme import COLORS, apply_plotly_theme

# ─── Display constants ────────────────────────────────────────────────────────

_BORON_EOC_WARN_PPM  = 300.0    # approaching EOC threshold [ppm]
_RPV_WARN_C          = 80.0     # ΔDBTT warning threshold [°C]
_RPV_LIMIT_C         = 100.0    # ΔDBTT safety limit [°C]  (APPROXIMATION: NRC SRP 50.61 →56 °C practical limit; 100 °C used as chart annotation limit)
_CF_GREEN_PCT        = 92.0     # US fleet average CF [%]  → green above
_CF_AMBER_PCT        = 85.0     # amber below 92 %, red below 85 %
_LICENSE_ORIG_YR     = 40.0     # original operating licence [yr]
_LICENSE_EXT_YR      = 60.0     # extended operating licence [yr]
_LICENSE_RENEWAL_LO  = 35.0     # licence renewal window open [yr]
_LICENSE_RENEWAL_HI  = 42.0     # licence renewal window close [yr]
_SURVEILLANCE_YEARS  = (10, 20, 30, 40)  # RPV capsule pull schedule [yr]

# ─── Data-preparation helpers ─────────────────────────────────────────────────

def _detect_operating_periods(
    baseline: dict[str, Any],
) -> list[tuple[float, float, float, int]]:
    """
    Find contiguous operating blocks (power_frac ≥ 0.5) in the baseline.

    Outage gaps appear as the absence of entries between consecutive blocks.

    Args:
        baseline: full PWR 60-year baseline dict.

    Returns:
        List of (t_start_y, t_end_y, mean_B_ppm, cycle_no) per operating block.
    """
    t_y   = np.asarray(baseline["t_years"])
    pf    = np.asarray(baseline["power_frac"])
    B_arr = np.asarray(baseline["B"])
    cyc   = np.asarray(baseline["cycle"])

    ops   = pf >= 0.5
    diffs = np.diff(ops.astype(int), prepend=0, append=0)
    starts = np.where(diffs ==  1)[0]
    ends   = np.where(diffs == -1)[0]

    periods: list[tuple[float, float, float, int]] = []
    for s, e in zip(starts, ends):
        e_idx = min(e, len(t_y) - 1)
        periods.append((
            float(t_y[s]),
            float(t_y[e_idx]),
            float(np.mean(B_arr[s:e])),
            int(cyc[s]),
        ))
    return periods


def _compute_annual_cf(baseline: dict[str, Any]) -> list[tuple[int, float]]:
    """
    Compute capacity factor for each complete plant-life year from the baseline.

    CF_year = integral(power_frac dt) / year_duration   (Eq I.5.1)

    Args:
        baseline: full PWR baseline dict.

    Returns:
        List of (year_int, cf_pct) for years 0–59; NaN where insufficient data.
    """
    t_y   = np.asarray(baseline["t_years"])
    pf    = np.asarray(baseline["power_frac"])
    t_max = float(t_y[-1])

    result: list[tuple[int, float]] = []
    for yr in range(int(PWR_LIFETIME_YEARS)):
        if yr >= t_max:
            break
        mask = (t_y >= yr) & (t_y < yr + 1)
        if mask.sum() < 2:
            continue
        t_seg  = t_y[mask]
        pf_seg = pf[mask]
        duration = float(t_seg[-1] - t_seg[0])
        if duration < 1e-9:
            continue
        cf = float(np.trapezoid(pf_seg, t_seg) / duration)
        result.append((yr, cf * 100.0))
    return result


def _boron_color(B_ppm: float) -> str:
    """
    Interpolate a fuel-cycle block fill colour from boron concentration.

    High B (BOC, fresh fuel) → blue tint.  Low B (EOC, depleted) → amber tint.
    """
    frac = max(0.0, min(1.0, B_ppm / 1200.0))   # 1.0 = BOC, 0.0 = EOC
    r = int(79  + (243 - 79)  * (1.0 - frac))   # orange at low B, cyan-blue at high
    g = int(209 + (160 - 209) * (1.0 - frac))
    b = int(237 + ( 51 - 237) * (1.0 - frac))
    return f"rgba({r},{g},{b},0.75)"


def _cf_bar_color(cf_pct: float) -> str:
    if cf_pct >= _CF_GREEN_PCT:
        return COLORS["green"]
    if cf_pct >= _CF_AMBER_PCT:
        return COLORS["orange"]
    return "#e74c3c"


# ─── Figure builder ───────────────────────────────────────────────────────────

def _build_strategic_figure(
    baseline: dict[str, Any],
    plant_age_years: float,
) -> go.Figure:
    """
    Assemble the 5-track 60-year strategic timeline Plotly figure.

    Args:
        baseline:         full PWR long-scale baseline dict.
        plant_age_years:  current plant age [yr] → position of cyan cursor.

    Returns:
        Plotly Figure with dark theme applied.
    """
    t_y   = np.asarray(baseline["t_years"])
    B_arr = np.asarray(baseline["B"])
    dbtt  = np.asarray(baseline["delta_DBTT"])
    pf    = np.asarray(baseline["power_frac"])
    t_max = float(t_y[-1])
    cursor = float(np.clip(plant_age_years, 0.0, t_max))

    fig = make_subplots(
        rows=5, cols=1,
        shared_xaxes=True,
        row_heights=[0.16, 0.22, 0.22, 0.22, 0.08],
        vertical_spacing=0.025,
        subplot_titles=[
            "Fuel Cycles",
            "Boron Concentration (ppm)",
            "Reactor Vessel Brittleness (°C)",
            "Annual Capacity Factor (%)",
            "License Status",
        ],
    )

    # ── Track 1: Fuel Cycles ─────────────────────────────────────────────────
    periods = _detect_operating_periods(baseline)

    # Invisible anchor trace so the axis exists and hover works
    fig.add_trace(go.Scatter(
        x=t_y, y=np.zeros(len(t_y)),
        mode="lines", line=dict(width=0),
        hoverinfo="skip", showlegend=False,
    ), row=1, col=1)

    for t_boc, t_eoc, mean_B, cycle_no in periods:
        fill_col = _boron_color(mean_B)
        # Filled rectangle for the operating period
        fig.add_trace(go.Scatter(
            x=[t_boc, t_boc, t_eoc, t_eoc, t_boc],
            y=[0,     1,     1,     0,     0    ],
            fill="toself",
            fillcolor=fill_col,
            mode="lines",
            line=dict(width=0.4, color="rgba(255,255,255,0.25)"),
            hovertemplate=(
                f"<b>Cycle {cycle_no}</b><br>"
                f"BOC: {t_boc:.2f} yr → EOC: {t_eoc:.2f} yr<br>"
                f"Mean boron: {mean_B:.0f} ppm"
                "<extra></extra>"
            ),
            showlegend=False,
        ), row=1, col=1)

        # Cycle number label every 5th cycle
        if cycle_no % 5 == 0:
            t_mid = (t_boc + t_eoc) / 2.0
            fig.add_annotation(
                x=t_mid, y=0.5,
                xref="x1", yref="y1",
                text=f"C{cycle_no}",
                showarrow=False,
                font=dict(color="#ffffff", size=8),
                bgcolor="rgba(0,0,0,0)",
            )

    fig.update_yaxes(
        range=[0, 1], showticklabels=False, showgrid=False, row=1, col=1
    )

    # ── Track 2: Boron [ppm] ─────────────────────────────────────────────────
    # Boron below 300 ppm: amber shaded zone
    fig.add_hrect(
        y0=0.0, y1=_BORON_EOC_WARN_PPM,
        fillcolor="rgba(243,160,51,0.10)", layer="below",
        line_width=0, row=2, col=1,
    )
    # 300 ppm reference
    fig.add_hline(
        y=_BORON_EOC_WARN_PPM, row=2, col=1,
        line=dict(color=COLORS["orange"], width=1, dash="dot"),
        annotation_text="300 ppm — EOC imminent",
        annotation_position="right",
        annotation_font=dict(size=8, color=COLORS["orange"]),
    )
    fig.add_trace(go.Scatter(
        x=t_y, y=B_arr,
        name="Boron [ppm]",
        mode="lines",
        line=dict(color=COLORS["cyan"], width=1.5),
        hovertemplate="<b>Boron</b><br>t = %{x:.2f} yr<br>B = %{y:.0f} ppm<extra></extra>",
    ), row=2, col=1)

    # Current boron value marker
    cur_B = float(np.interp(cursor, t_y, B_arr))
    fig.add_trace(go.Scatter(
        x=[cursor], y=[cur_B],
        mode="markers",
        marker=dict(symbol="circle", size=9, color="#ffffff",
                    line=dict(width=2, color=COLORS["cyan"])),
        hovertemplate=f"<b>Now — Boron: {cur_B:.0f} ppm</b><extra></extra>",
        showlegend=False,
    ), row=2, col=1)

    fig.update_yaxes(title_text="Boron (ppm)", row=2, col=1)

    # ── Track 3: RPV ΔDBTT [°C] ──────────────────────────────────────────────
    # Amber zone: 80–100°C
    fig.add_hrect(
        y0=_RPV_WARN_C, y1=_RPV_LIMIT_C,
        fillcolor="rgba(243,160,51,0.14)", layer="below",
        line_width=0, row=3, col=1,
    )
    # Red limit line at 100°C
    fig.add_hline(
        y=_RPV_LIMIT_C, row=3, col=1,
        line=dict(color="#e74c3c", width=1.5, dash="dash"),
        annotation_text=f"{_RPV_LIMIT_C:.0f} °C limit",
        annotation_position="right",
        annotation_font=dict(size=8, color="#e74c3c"),
    )
    fig.add_trace(go.Scatter(
        x=t_y, y=dbtt,
        name="Brittleness Increase (°C)",
        mode="lines",
        line=dict(color="#e74c3c", width=2),
        hovertemplate="<b>RPV ΔDBTT</b><br>t = %{x:.2f} yr<br>ΔDBTT = %{y:.1f} °C<extra></extra>",
    ), row=3, col=1)

    # Surveillance capsule markers (diamond icons)
    for yr_surv in _SURVEILLANCE_YEARS:
        if yr_surv > t_max:
            break
        dbtt_surv = float(np.interp(float(yr_surv), t_y, dbtt))
        fig.add_trace(go.Scatter(
            x=[float(yr_surv)], y=[dbtt_surv],
            mode="markers+text",
            marker=dict(symbol="diamond", size=10, color="#f1c40f",
                        line=dict(width=1.5, color="#ffffff")),
            text=[f"{yr_surv}yr"],
            textposition="top right",
            textfont=dict(color="#f1c40f", size=7),
            hovertemplate=(
                f"<b>10-yr surveillance capsule @ {yr_surv} yr</b><br>"
                f"ΔDBTT = {dbtt_surv:.1f} °C"
                "<extra></extra>"
            ),
            showlegend=(yr_surv == _SURVEILLANCE_YEARS[0]),
            name="Surveillance capsule",
        ), row=3, col=1)

    # End-of-licence ΔDBTT annotation
    dbtt_eol = float(np.interp(min(float(PWR_LIFETIME_YEARS), t_max), t_y, dbtt))
    fig.add_annotation(
        x=min(float(PWR_LIFETIME_YEARS), t_max), y=dbtt_eol,
        xref="x3", yref="y3",
        text=f"EOL: {dbtt_eol:.1f} °C",
        showarrow=True, arrowhead=2, ax=-40, ay=-20,
        arrowcolor="#e74c3c",
        font=dict(color="#e74c3c", size=8),
        bgcolor="rgba(18,24,32,0.80)",
    )

    # Current ΔDBTT marker
    cur_dbtt = float(np.interp(cursor, t_y, dbtt))
    fig.add_trace(go.Scatter(
        x=[cursor], y=[cur_dbtt],
        mode="markers",
        marker=dict(symbol="circle", size=9, color="#ffffff",
                    line=dict(width=2, color="#e74c3c")),
        hovertemplate=f"<b>Now — ΔDBTT: {cur_dbtt:.1f} °C</b><extra></extra>",
        showlegend=False,
    ), row=3, col=1)

    fig.update_yaxes(title_text="Brittleness (°C)", row=3, col=1)

    # ── Track 4: Annual Capacity Factor [%] ──────────────────────────────────
    annual_cf = _compute_annual_cf(baseline)
    if annual_cf:
        yr_vals, cf_vals = zip(*annual_cf)
        bar_colors = [_cf_bar_color(cf) for cf in cf_vals]
        bar_centers = [yr + 0.5 for yr in yr_vals]
        fig.add_trace(go.Bar(
            x=bar_centers,
            y=list(cf_vals),
            marker_color=bar_colors,
            marker_line_width=0,
            width=0.9,
            hovertemplate="<b>Year %{x:.0f}</b><br>CF = %{y:.1f} %<extra></extra>",
            name="Annual CF",
        ), row=4, col=1)

    # 92 % US fleet average reference
    fig.add_hline(
        y=_CF_GREEN_PCT, row=4, col=1,
        line=dict(color=COLORS["green"], width=1, dash="dot"),
        annotation_text="92% US fleet avg",
        annotation_position="right",
        annotation_font=dict(size=8, color=COLORS["green"]),
    )
    fig.update_yaxes(
        title_text="Capacity Factor (%)", range=[0, 105], row=4, col=1
    )

    # ── Track 5: Licence Status ───────────────────────────────────────────────
    # Green: 0–40yr (original operating period)
    fig.add_trace(go.Scatter(
        x=[0, _LICENSE_ORIG_YR, _LICENSE_ORIG_YR, 0, 0],
        y=[0, 0, 1, 1, 0],
        fill="toself", fillcolor="rgba(61,214,140,0.30)",
        mode="lines", line=dict(width=0),
        hovertemplate="Original licence (0–40 yr)<extra></extra>",
        showlegend=False,
    ), row=5, col=1)

    # Amber: 35–42yr (renewal window — overlapping)
    fig.add_trace(go.Scatter(
        x=[_LICENSE_RENEWAL_LO, _LICENSE_RENEWAL_HI,
           _LICENSE_RENEWAL_HI, _LICENSE_RENEWAL_LO, _LICENSE_RENEWAL_LO],
        y=[0, 0, 1, 1, 0],
        fill="toself", fillcolor="rgba(243,160,51,0.35)",
        mode="lines", line=dict(width=0),
        hovertemplate="Licence renewal window (35–42 yr)<extra></extra>",
        showlegend=False,
    ), row=5, col=1)

    # Red: 40–60yr (extended operation)
    fig.add_trace(go.Scatter(
        x=[_LICENSE_ORIG_YR, min(_LICENSE_EXT_YR, t_max + 0.5),
           min(_LICENSE_EXT_YR, t_max + 0.5), _LICENSE_ORIG_YR, _LICENSE_ORIG_YR],
        y=[0, 0, 1, 1, 0],
        fill="toself", fillcolor="rgba(231,76,60,0.22)",
        mode="lines", line=dict(width=0),
        hovertemplate="Extended operation (40–60 yr)<extra></extra>",
        showlegend=False,
    ), row=5, col=1)

    # Gray: 60yr+ (past licence)
    x_right = max(float(PWR_LIFETIME_YEARS) + 2.0, t_max + 0.5)
    fig.add_trace(go.Scatter(
        x=[float(PWR_LIFETIME_YEARS), x_right, x_right,
           float(PWR_LIFETIME_YEARS), float(PWR_LIFETIME_YEARS)],
        y=[0, 0, 1, 1, 0],
        fill="toself", fillcolor="rgba(100,110,120,0.30)",
        mode="lines", line=dict(width=0),
        hovertemplate="Post-licence (> 60 yr)<extra></extra>",
        showlegend=False,
    ), row=5, col=1)

    # 40-yr and 60-yr vertical markers (licence events)
    for x_lic, label in [
        (_LICENSE_ORIG_YR, "40yr licence expiry"),
        (_LICENSE_EXT_YR,  "60yr extended expiry"),
    ]:
        if x_lic <= t_max + 1.0:
            fig.add_shape(
                type="line",
                x0=x_lic, x1=x_lic, y0=0, y1=1,
                xref="x5", yref="y5",
                line=dict(color="#ffffff", width=1.5, dash="dash"),
            )
            fig.add_annotation(
                x=x_lic, y=0.55,
                xref="x5", yref="y5",
                text=label,
                showarrow=False,
                font=dict(color="#ffffff", size=7),
                bgcolor="rgba(18,24,32,0.70)",
                borderpad=2,
            )

    # "Licence renewal window" annotation
    fig.add_annotation(
        x=(_LICENSE_RENEWAL_LO + _LICENSE_RENEWAL_HI) / 2.0, y=0.30,
        xref="x5", yref="y5",
        text="Renewal\nwindow",
        showarrow=False,
        font=dict(color=COLORS["orange"], size=7),
    )

    fig.update_yaxes(
        range=[0, 1], showticklabels=False, showgrid=False, row=5, col=1
    )

    # ── Shared x-axis configuration ───────────────────────────────────────────
    fig.update_xaxes(
        range=[0.0, float(PWR_LIFETIME_YEARS)],
        tickvals=list(range(0, 65, 5)),
        ticktext=[str(y) for y in range(0, 65, 5)],
        title_text="Plant Age (years)",
        row=5, col=1,     # only label the bottom x-axis
    )
    fig.update_xaxes(showticklabels=False, row=1, col=1)
    fig.update_xaxes(showticklabels=False, row=2, col=1)
    fig.update_xaxes(showticklabels=False, row=3, col=1)
    fig.update_xaxes(showticklabels=False, row=4, col=1)

    # ── Cyan cursor line (spans all rows via paper coordinates) ───────────────
    fig.add_shape(
        type="line",
        x0=cursor, x1=cursor,
        y0=0.0, y1=1.0,
        xref="x5",        # shared x (all xref='x' use the same domain when shared_xaxes=True)
        yref="paper",     # spans full figure height
        line=dict(color=COLORS["cyan"], width=3),
    )

    # Cursor tooltip annotation (top of figure)
    fig.add_annotation(
        x=cursor, y=1.01,
        xref="x5", yref="paper",
        text=(
            f"<b>{cursor:.1f} yr</b><br>"
            f"B={cur_B:.0f} ppm<br>"
            f"ΔDBTT={cur_dbtt:.1f} °C"
        ),
        showarrow=False,
        font=dict(color=COLORS["cyan"], size=9),
        bgcolor="rgba(18,24,32,0.85)",
        bordercolor=COLORS["cyan"],
        borderwidth=1,
        borderpad=4,
    )

    # ── Layout ────────────────────────────────────────────────────────────────
    fig.update_layout(
        title=dict(
            text=(
                "60-Year Plant Life Overview  ·  "
                f"Current age: {cursor:.1f} years"
            ),
            font=dict(color=COLORS["text"], size=11),
        ),
        hovermode="x unified",
        legend=dict(
            orientation="h", x=0.0, y=-0.06,
            font=dict(color=COLORS["muted"], size=9),
            bgcolor="rgba(0,0,0,0)",
        ),
        showlegend=True,
    )

    return apply_plotly_theme(fig, height=700)


# ─── CSV export helper ────────────────────────────────────────────────────────

def strategic_summary_df(baseline: dict[str, Any]) -> "pd.DataFrame | None":
    """
    Build a pandas DataFrame containing all five tracks at yearly resolution.
    Used by the data_registry to back the 'strategic_summary' DataView.

    Args:
        baseline: full PWR baseline dict.

    Returns:
        DataFrame with columns: t_years, B_ppm, delta_DBTT_C, eta_SG,
        P_elec_MW, cf_pct_annual, cycle, delta_ox_um.
    """
    import pandas as pd

    t_y   = np.asarray(baseline["t_years"])
    B_arr = np.asarray(baseline["B"])
    dbtt  = np.asarray(baseline["delta_DBTT"])
    eta   = np.asarray(baseline["eta_SG"])
    pe    = np.asarray(baseline["P_elec_MW"])
    cyc   = np.asarray(baseline["cycle"])
    ox    = np.asarray(baseline["delta_ox_um"])

    annual_cf = _compute_annual_cf(baseline)

    # Down-sample to ~1 point per year (integer years)
    yr_ints = sorted(set(int(y) for y in t_y))
    rows = []
    for yr in yr_ints:
        idx = int(np.argmin(np.abs(t_y - yr)))
        cf_match = next((cf for y, cf in annual_cf if y == yr), float("nan"))
        rows.append({
            "t_years":       round(float(t_y[idx]), 3),
            "cycle":         int(cyc[idx]),
            "B_ppm":         round(float(B_arr[idx]), 1),
            "delta_DBTT_C":  round(float(dbtt[idx]),  2),
            "eta_SG":        round(float(eta[idx]),    4),
            "P_elec_MW":     round(float(pe[idx]),     2),
            "cf_pct_annual": round(cf_match,           2),
            "delta_ox_um":   round(float(ox[idx]),     3),
        })
    return pd.DataFrame(rows)


# ─── Public Streamlit component ───────────────────────────────────────────────

def render_strategic_aging_chart(
    baseline: dict[str, Any],
    plant_age_years: float,
    *,
    key_prefix: str = "strat",
) -> None:
    """
    Render the 5-track 60-year strategic timeline chart.

    Includes a CSV download button exporting all five tracks at yearly resolution.

    Args:
        baseline:         ensure_baseline_pwr() result dict.
        plant_age_years:  current plant age [yr], drives the cyan cursor.
        key_prefix:       Streamlit widget key prefix.
    """
    from ui.info_blurbs import blurb

    st.markdown(
        '<div class="panel-card">'
        "<h4>60-Year Plant Life Overview</h4>",
        unsafe_allow_html=True,
    )
    st.caption(blurb("plant_lifetime_panel"))

    fig = _build_strategic_figure(baseline, plant_age_years)
    st.plotly_chart(fig, use_container_width=True)

    # ── Context caption ────────────────────────────────────────────────────────
    n_cyc = int(baseline.get("n_cycles", 0))
    t_max = float(np.asarray(baseline["t_years"])[-1])
    cycles_per_year = n_cyc / max(t_max, 1.0)
    cycle_length_days = CYCLE_TOTAL_DAYS
    st.caption(
        f"Precomputed {t_max:.0f}-year baseline with {n_cyc} fuel cycles. "
        f"Each cycle is about {cycle_length_days:.0f} days (run plus outage). "
        f"Vertical line marks year {plant_age_years:.1f}."
    )

    # ── CSV export ─────────────────────────────────────────────────────────────
    import io
    df = strategic_summary_df(baseline)
    if df is not None and not df.empty:
        buf = io.StringIO()
        df.to_csv(buf, index=False)
        st.download_button(
            "⬇ Download strategic summary CSV",
            data=buf.getvalue(),
            file_name="pwr_strategic_60yr.csv",
            mime="text/csv",
            key=f"{key_prefix}_dl_csv",
            help=(
                "All five tracks at yearly resolution: boron, ΔDBTT, "
                "η_SG, P_elec, annual CF, cladding oxide."
            ),
        )

    st.markdown("</div>", unsafe_allow_html=True)
