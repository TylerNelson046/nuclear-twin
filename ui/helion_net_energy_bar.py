# ui/helion_net_energy_bar.py — Net-energy distance bar for Helion results [H-15].
#
# Horizontal stacked bar: recovered energy (green) vs deficit to Q_eng = 1 (red).
# Ledger breakdown: E_cap partition (sources+sinks ≡ 100%) plus fusion recovery
# reported separately (fusion yield is not an E_cap slice).

from __future__ import annotations

import math
from dataclasses import dataclass

import plotly.graph_objects as go
import streamlit as st

from physics.helion.gain import CycleEnergyBudget, DualGain
from ui.theme import COLORS, apply_plotly_theme, render_plotly_chart


@dataclass(frozen=True)
class EnergyBreakdownItem:
    """One labeled slice of the per-pulse energy ledger [% of E_cap]."""

    label: str
    pct: float


@dataclass(frozen=True)
class NetEnergyBarData:
    """Inputs for the net-energy distance chart [H-15]."""

    q_eng: float
    pct_recovered: float
    pct_deficit: float
    at_or_above_unity: bool
    sources: tuple[EnergyBreakdownItem, ...]
    sinks: tuple[EnergyBreakdownItem, ...]
    # Fusion yield recovery — NOT an E_cap partition slice (shown separately).
    fusion_recovery_pct: float
    e_cap_partition_pct: float  # sources + sinks; must be 100 within float noise


def _fmt_ledger_pct(pct: float) -> str:
    """Useful precision for tiny fusion slices (e.g. 9.437e-05%), not 0.0%."""
    ap = abs(float(pct))
    if ap == 0.0:
        return "0%"
    if ap < 0.01:
        return f"{pct:.3e}%"
    if ap < 1.0:
        return f"{pct:.4f}%"
    return f"{pct:.2f}%"


def build_net_energy_bar_data(
    budget: CycleEnergyBudget,
    gain: DualGain | None = None,
    *,
    always_show_fusion: bool = False,
    show_all_terms: bool = False,
) -> NetEnergyBarData:
    """Derive chart fractions from the [H-15] cycle budget (and optional DualGain).

    Denominator is ``E_cap``. The E_cap partition (compression recovery + circuit
    recovery + unrecovered vacuum + circuit loss + recovery inefficiency + plasma
    cycle losses) sums to exactly 100%. Fusion recovery is *additional* recovered
    energy from fusion yield and is **not** added into that partition.
    """
    _ = always_show_fusion  # retained for call-site compat; fusion always tracked
    E_cap = float(budget.E_cap)
    q_eng = float(gain.Q_eng_gross if gain is not None else budget.Q_eng)
    if not math.isfinite(q_eng) or E_cap <= 0.0:
        return NetEnergyBarData(
            q_eng=float("nan"),
            pct_recovered=float("nan"),
            pct_deficit=float("nan"),
            at_or_above_unity=False,
            sources=(),
            sinks=(),
            fusion_recovery_pct=float("nan"),
            e_cap_partition_pct=float("nan"),
        )

    pct_recovered = min(q_eng, 1.0) * 100.0
    pct_deficit = max(0.0, 1.0 - q_eng) * 100.0
    scale = 100.0 / E_cap

    part = budget.partition
    stages = budget.stages
    eta = float(budget.eta_recover)
    eta_circuit = float(budget.eta_circuit)
    w_in = float(stages.W_in)
    w_exp = float(stages.W_exp)
    e_vacuum = float(part.E_vacuum_field)

    e_recov_comp = eta * w_exp
    e_recov_fus = eta * float(stages.E_fus_charged_coupled)
    e_recov_circuit = eta_circuit * e_vacuum
    e_vacuum_unrecovered = max(0.0, (1.0 - eta_circuit) * e_vacuum)
    e_recovery_ineff = max(0.0, (1.0 - eta) * w_exp)
    e_plasma_gap = max(0.0, w_in - w_exp)

    # E_cap partition — must sum to 100% (fusion excluded).
    sources: list[EnergyBreakdownItem] = [
        EnergyBreakdownItem("Compression Recovery", e_recov_comp * scale),
        EnergyBreakdownItem("Vacuum / Coil Field Recovery", e_recov_circuit * scale),
    ]
    sinks: list[EnergyBreakdownItem] = [
        EnergyBreakdownItem("Vacuum / Coil Field (unrecovered)", e_vacuum_unrecovered * scale),
        EnergyBreakdownItem("Circuit Loss", float(part.E_circuit_loss) * scale),
        EnergyBreakdownItem("Recovery Inefficiency", e_recovery_ineff * scale),
        EnergyBreakdownItem("Plasma Cycle Losses", e_plasma_gap * scale),
    ]

    fusion_pct = e_recov_fus * scale
    partition_pct = sum(s.pct for s in sources) + sum(s.pct for s in sinks)

    if show_all_terms:
        out_sources: tuple[EnergyBreakdownItem, ...] = tuple(sources)
        out_sinks: tuple[EnergyBreakdownItem, ...] = tuple(sinks)
    else:
        # Non-exhibit call sites: drop tiny / zero E_cap slices.
        out_sources = tuple(s for s in sources if s.pct >= 0.05)
        out_sinks = tuple(s for s in sinks if s.pct >= 0.05)

    return NetEnergyBarData(
        q_eng=q_eng,
        pct_recovered=pct_recovered,
        pct_deficit=pct_deficit,
        at_or_above_unity=q_eng >= 1.0,
        sources=out_sources,
        sinks=out_sinks,
        fusion_recovery_pct=fusion_pct,
        e_cap_partition_pct=partition_pct,
    )


_BAR_HEIGHT_PX = 230
_BAR_MARGIN_T_PX = 44
_BAR_MARGIN_B_PX = 96
_AXIS_BLOCK_PX = 52   # tick labels + axis title under the plot
_LEGEND_ROW_PX = 28   # one horizontal legend row


def _build_main_bar_figure(data: NetEnergyBarData) -> go.Figure:
    """Headline stacked bar — recovered (green) vs deficit to Q_eng = 1 (red)."""
    fig = go.Figure()
    if data.pct_recovered > 0.0:
        fig.add_trace(
            go.Bar(
                y=["Distance to net energy"],
                x=[data.pct_recovered],
                orientation="h",
                name=f"Recovered ({data.pct_recovered:.1f}%)",
                marker=dict(color=COLORS["green"]),
                text=[f"{data.pct_recovered:.1f}%"],
                textposition="inside",
                insidetextanchor="middle",
                hovertemplate="Recovered: %{x:.1f}% of E_cap<extra></extra>",
            )
        )
    if data.pct_deficit > 0.0:
        fig.add_trace(
            go.Bar(
                y=["Distance to net energy"],
                x=[data.pct_deficit],
                orientation="h",
                name=f"Off target ({data.pct_deficit:.1f}%)",
                marker=dict(color="#e74c3c"),
                text=[f"{data.pct_deficit:.1f}%"],
                textposition="inside",
                insidetextanchor="middle",
                hovertemplate="Off net energy (Q_eng=1): %{x:.1f}%<extra></extra>",
            )
        )
    fig.add_vline(
        x=100.0,
        line=dict(color=COLORS["orange"], width=2, dash="dash"),
        annotation_text="Net energy (Q eng = 1)",
        annotation_position="top left",
    )
    # Legend goes BELOW the axis title (horizontal) so it never collides with the Q_eng = 1
    # annotation. Explicit geometry (px): the plot area is height − t − b; tick labels + axis title
    # need ~_AXIS_BLOCK_PX under it, then the legend row (~_LEGEND_ROW_PX) must still fit inside the
    # bottom margin — a legend placed past the canvas (the earlier y = −0.9 in a 190 px figure) is clipped.
    plot_h = _BAR_HEIGHT_PX - _BAR_MARGIN_T_PX - _BAR_MARGIN_B_PX
    fig.update_layout(
        barmode="stack",
        showlegend=True,
        legend=dict(orientation="h", x=0.0, xanchor="left", y=-_AXIS_BLOCK_PX / plot_h, yanchor="top"),
    )
    fig.update_xaxes(
        title_text="% of capacitor input",
        range=[0, max(105.0, data.pct_recovered + data.pct_deficit + 5.0)],
    )
    fig.update_yaxes(showticklabels=False)
    apply_plotly_theme(fig, height=_BAR_HEIGHT_PX)
    fig.update_layout(margin=dict(t=_BAR_MARGIN_T_PX, b=_BAR_MARGIN_B_PX))
    return fig


def _build_breakdown_figure(
    sources: tuple[EnergyBreakdownItem, ...],
    sinks: tuple[EnergyBreakdownItem, ...],
    *,
    fusion_pct: float | None = None,
) -> go.Figure:
    """Mini labeled bars — E_cap partition sources/sinks; fusion as a separate note bar."""
    labels = [item.label for item in sources] + [item.label for item in sinks]
    values = [item.pct for item in sources] + [item.pct for item in sinks]
    colors = [COLORS["green"]] * len(sources) + ["#e74c3c"] * len(sinks)
    texts = [_fmt_ledger_pct(v) for v in values]
    if fusion_pct is not None and math.isfinite(fusion_pct):
        labels = labels + ["Fusion Recovery (not an E_cap slice)"]
        values = values + [fusion_pct]
        colors = colors + ["#2ecc71"]
        texts = texts + [_fmt_ledger_pct(fusion_pct)]
    fig = go.Figure(
        go.Bar(
            y=labels,
            x=values,
            orientation="h",
            marker=dict(color=colors),
            text=texts,
            textposition="outside",
            hovertemplate="%{y}<br>%{x:.6g}% of E_cap<extra></extra>",
        )
    )
    fig.update_layout(showlegend=False)
    fig.update_xaxes(title_text="% of E_cap")
    height = max(160, 36 * len(labels) + 60)
    return apply_plotly_theme(fig, height=height)


def render_net_energy_bar(
    budget: CycleEnergyBudget,
    gain: DualGain | None = None,
    *,
    key_prefix: str = "helion",
    suppress_headline: bool = False,
    always_show_fusion: bool = False,
    show_all_terms: bool = False,
) -> None:
    """Render the net-energy distance bar and optional energy-ledger breakdown."""
    # Exhibit path: always show every E_cap term + fusion with precision.
    show_all = bool(show_all_terms or always_show_fusion)
    data = build_net_energy_bar_data(
        budget, gain, always_show_fusion=always_show_fusion, show_all_terms=show_all,
    )
    if not math.isfinite(data.q_eng):
        st.warning("Net energy bar unavailable — invalid Q_eng or E_cap.")
        return

    if not suppress_headline:
        if data.at_or_above_unity:
            headline = (
                f"**{data.pct_recovered:.1f}%** of net-energy target recovered "
                f"(Q eng = {data.q_eng:.3f})"
            )
        else:
            headline = (
                f"**{data.pct_deficit:.1f}% off net energy** "
                f"(Q eng = {data.q_eng:.3f})"
            )
        st.markdown(headline)

    render_plotly_chart(
        _build_main_bar_figure(data),
        use_container_width=True,
        key=f"{key_prefix}_net_energy_main",
    )

    src_sum = sum(s.pct for s in data.sources)
    snk_sum = sum(s.pct for s in data.sinks)
    st.caption(
        f"E_cap partition (denominator = E_cap): sources {_fmt_ledger_pct(src_sum)} + "
        f"sinks {_fmt_ledger_pct(snk_sum)} = {_fmt_ledger_pct(data.e_cap_partition_pct)} "
        f"(must be 100%). Fusion recovery {_fmt_ledger_pct(data.fusion_recovery_pct)} "
        f"of E_cap is additional recovered energy from fusion yield — not an E_cap slice. "
        f"Recovered bar {data.pct_recovered:.4f}% = Q_eng·100 "
        f"(= E_cap-sourced recovery + fusion)."
    )

    show_breakdown = st.checkbox(
        "Show energy sources & sinks",
        value=bool(show_all),
        key=f"{key_prefix}_net_energy_breakdown",
    )
    if show_breakdown and (data.sources or data.sinks or math.isfinite(data.fusion_recovery_pct)):
        render_plotly_chart(
            _build_breakdown_figure(
                data.sources, data.sinks, fusion_pct=data.fusion_recovery_pct,
            ),
            use_container_width=True,
            key=f"{key_prefix}_net_energy_detail",
        )
