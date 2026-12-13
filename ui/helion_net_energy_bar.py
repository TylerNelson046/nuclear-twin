# ui/helion_net_energy_bar.py — Net-energy distance bar for Helion results [H-15].
#
# Horizontal stacked bar: recovered energy (green) vs deficit to Q_eng = 1 (red).
# Optional breakdown rows label energy sources (green) and sinks (red) as % of E_cap.

from __future__ import annotations

import math
from dataclasses import dataclass

import plotly.graph_objects as go
import streamlit as st

from physics.helion.gain import CycleEnergyBudget, DualGain
from ui.theme import COLORS, apply_plotly_theme, render_plotly_chart

_MIN_BREAKDOWN_PCT = 0.05  # hide negligible slices in the breakdown rows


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


def build_net_energy_bar_data(
    budget: CycleEnergyBudget,
    gain: DualGain | None = None,
    *,
    always_show_fusion: bool = False,
) -> NetEnergyBarData:
    """Derive chart fractions from the [H-15] cycle budget (and optional DualGain)."""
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
        )

    pct_recovered = min(q_eng, 1.0) * 100.0
    pct_deficit = max(0.0, 1.0 - q_eng) * 100.0
    scale = 100.0 / E_cap

    # The ledger is derived from the authoritative [H-15] budget (single source of
    # truth); ``gain`` is used only for the headline q_eng, which — after the matching
    # compute_dual_gain fix — equals ``budget.Q_eng`` when a gain is supplied.
    part = budget.partition
    stages = budget.stages
    eta = float(budget.eta_recover)          # [H-15] plasma-coupled recovery factor
    eta_circuit = float(budget.eta_circuit)  # [H-15] §3.9 vacuum-field circuit recovery
    w_in = float(stages.W_in)
    w_exp = float(stages.W_exp)
    e_vacuum = float(part.E_vacuum_field)

    e_recov_comp = eta * w_exp
    e_recov_fus = eta * float(stages.E_fus_charged_coupled)  # charged-fusion recovery (tiny in 0D)
    # [H-15] §3.9 (S10): the vacuum/coil field is the LARGEST slice (~94% of E_cap) and is
    # mostly RECOVERABLE on the resonant RLC round-trip — treating it as pure loss is the
    # "(b) vacuum-field unrecoverable" fallacy the spec marks False. Split it into the
    # recovered part (a source) and only the unrecovered remainder (a sink).
    e_recov_circuit = eta_circuit * e_vacuum
    e_vacuum_unrecovered = max(0.0, (1.0 - eta_circuit) * e_vacuum)

    # Partition E_cap into non-overlapping slices that sum to 100% (E_recov_fus tiny in 0D):
    #   E_cap = E_recov_comp + E_recov_circuit                         (recovered sources)
    #         + E_vacuum_unrecovered + E_circuit + (1−η)·W_exp + (W_in − W_exp)   (sinks)
    # The three recovered slices sum to budget.E_recovered = Q_eng·E_cap, so the green
    # source total matches the headline "recovered" fraction exactly.
    e_recovery_ineff = max(0.0, (1.0 - eta) * w_exp)
    e_plasma_gap = max(0.0, w_in - w_exp)  # brems, transport, thermal retention (plasma leg)

    sources: list[EnergyBreakdownItem] = [
        EnergyBreakdownItem("Compression Recovery", e_recov_comp * scale),
        EnergyBreakdownItem("Vacuum / Coil Field Recovery", e_recov_circuit * scale),
        EnergyBreakdownItem("Fusion Recovery", e_recov_fus * scale),
    ]
    sinks: list[EnergyBreakdownItem] = [
        EnergyBreakdownItem("Vacuum / Coil Field (unrecovered)", e_vacuum_unrecovered * scale),
        EnergyBreakdownItem("Circuit Loss", float(part.E_circuit_loss) * scale),
        EnergyBreakdownItem("Recovery Inefficiency", e_recovery_ineff * scale),
        EnergyBreakdownItem("Plasma Cycle Losses", e_plasma_gap * scale),
    ]

    def _keep(items: list[EnergyBreakdownItem]) -> tuple[EnergyBreakdownItem, ...]:
        out: list[EnergyBreakdownItem] = []
        for item in items:
            if item.pct >= _MIN_BREAKDOWN_PCT:
                out.append(item)
            elif always_show_fusion and item.label == "Fusion Recovery":
                # Phase E audit: fusion is material to the story even when ≪ 0.05%.
                out.append(item)
        return tuple(out)

    return NetEnergyBarData(
        q_eng=q_eng,
        pct_recovered=pct_recovered,
        pct_deficit=pct_deficit,
        at_or_above_unity=q_eng >= 1.0,
        sources=_keep(sources),
        sinks=_keep(sinks),
    )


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
        annotation_position="top right",
    )
    fig.update_layout(barmode="stack", showlegend=True)
    fig.update_xaxes(title_text="% of capacitor input", range=[0, max(105.0, data.pct_recovered + data.pct_deficit + 5.0)])
    fig.update_yaxes(showticklabels=False)
    return apply_plotly_theme(fig, height=120)


def _build_breakdown_figure(
    sources: tuple[EnergyBreakdownItem, ...],
    sinks: tuple[EnergyBreakdownItem, ...],
) -> go.Figure:
    """Mini labeled bars — sources (green) above sinks (red)."""
    labels = [item.label for item in sources] + [item.label for item in sinks]
    values = [item.pct for item in sources] + [item.pct for item in sinks]
    colors = [COLORS["green"]] * len(sources) + ["#e74c3c"] * len(sinks)
    fig = go.Figure(
        go.Bar(
            y=labels,
            x=values,
            orientation="h",
            marker=dict(color=colors),
            text=[f"{v:.1f}%" for v in values],
            textposition="outside",
            hovertemplate="%{y}<br>%{x:.2f}% of E_cap<extra></extra>",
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
) -> None:
    """Render the net-energy distance bar and optional energy-ledger breakdown."""
    data = build_net_energy_bar_data(
        budget, gain, always_show_fusion=always_show_fusion,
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

    render_plotly_chart(_build_main_bar_figure(data), use_container_width=True, key=f"{key_prefix}_net_energy_main")

    # Numeric reconciliation: sources + sinks ≈ 100% of E_cap; recovered ≈ Q_eng·100.
    src_sum = sum(s.pct for s in data.sources)
    snk_sum = sum(s.pct for s in data.sinks)
    st.caption(
        f"Ledger reconciliation: sources {src_sum:.4f}% + sinks {snk_sum:.4f}% = "
        f"{src_sum + snk_sum:.4f}% of E_cap; recovered bar {data.pct_recovered:.4f}% "
        f"(Q_eng·100)."
    )

    show_breakdown = st.checkbox(
        "Show energy sources & sinks",
        value=bool(always_show_fusion),
        key=f"{key_prefix}_net_energy_breakdown",
    )
    if show_breakdown and (data.sources or data.sinks):
        render_plotly_chart(
            _build_breakdown_figure(data.sources, data.sinks),
            use_container_width=True,
            key=f"{key_prefix}_net_energy_detail",
        )
