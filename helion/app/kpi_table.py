# helion/app/kpi_table.py — Color-coded KPI tables matching PWR dark dashboard theme.

from __future__ import annotations

import math
import re

import streamlit as st

from ui.theme import COLORS, inject_dark_theme

_PLACEHOLDER = "—"

_KPI_TABLE_CSS = """
<style>
.helion-kpi-wrap {
    background: rgba(18, 24, 32, 0.92);
    border: 1px solid #1e2a38;
    border-radius: 8px;
    overflow: hidden;
    margin-bottom: 0.5rem;
    box-shadow: 0 0 12px rgba(79, 209, 237, 0.06);
}
.helion-kpi-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.82rem;
}
.helion-kpi-table thead th {
    font-family: 'Rajdhani', sans-serif;
    font-size: 0.68rem;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: #7a8fa6;
    text-align: left;
    padding: 0.55rem 0.75rem;
    border-bottom: 1px solid #1e2a38;
    background: rgba(10, 14, 20, 0.55);
}
.helion-kpi-table tbody tr {
    border-bottom: 1px solid rgba(30, 42, 56, 0.55);
}
.helion-kpi-table tbody tr:last-child { border-bottom: none; }
.helion-kpi-table tbody tr.helion-kpi-tier td {
    font-family: 'Rajdhani', sans-serif;
    font-size: 0.68rem;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: #4fd1ed;
    padding: 0.7rem 0.75rem 0.35rem;
    border-bottom: 1px solid rgba(79, 209, 237, 0.12);
    background: rgba(10, 14, 20, 0.4);
    font-weight: 600;
}
.helion-kpi-table tbody tr:not(.helion-kpi-tier):hover {
    background: rgba(79, 209, 237, 0.04);
}
.helion-kpi-table td {
    padding: 0.42rem 0.75rem;
    vertical-align: middle;
}
.helion-kpi-name {
    color: #c5d4e3;
    font-weight: 500;
    white-space: nowrap;
}
.helion-kpi-desc {
    color: #7a8fa6;
    font-size: 0.74rem;
    line-height: 1.35;
    max-width: 22rem;
}
.helion-kpi-source {
    color: #4a5d70;
    font-size: 0.7rem;
    font-family: monospace;
    white-space: nowrap;
}
.helion-kpi-unit {
    color: #5a6f82;
    font-size: 0.76rem;
    font-family: monospace;
}
.helion-kpi-val {
    text-align: right;
    font-family: 'Rajdhani', 'Courier New', monospace;
    font-weight: 700;
    font-size: 0.95rem;
}
.helion-val-cyan   { color: #4fd1ed; }
.helion-val-green  { color: #3dd68c; }
.helion-val-warn   { color: #f3a033; }
.helion-val-trip   { color: #e74c3c; }
.helion-val-muted  { color: #5a6f82; font-style: italic; }
</style>
"""


def _inject_kpi_table_css() -> None:
    if st.session_state.get("_helion_kpi_css"):
        return
    inject_dark_theme()
    st.markdown(_KPI_TABLE_CSS, unsafe_allow_html=True)
    st.session_state["_helion_kpi_css"] = True


def _parse_numeric(value: str) -> float | None:
    """Extract leading float from a formatted KPI value string."""
    if not value or value == _PLACEHOLDER:
        return None
    cleaned = value.split("⚠")[0].strip()
    m = re.match(r"^[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", cleaned.replace(",", ""))
    if not m:
        return None
    try:
        return float(m.group())
    except ValueError:
        return None


def _value_class(kpi_name: str, value: str) -> str:
    """Return CSS class for color-coded KPI cells."""
    if value in (_PLACEHOLDER, "N/A"):
        return "helion-val-muted"
    num = _parse_numeric(value)
    if num is None:
        if "⚠" in value:
            return "helion-val-trip"
        return "helion-val-cyan"

    if kpi_name in ("Wall-plug Q", "Scientific Q"):
        if num < 0.0:
            return "helion-val-trip"
        if num < 1.0:
            return "helion-val-warn"
        return "helion-val-green"

    if kpi_name == "Peak β":
        if num > 1.0:
            return "helion-val-trip"
        if num > 0.8:
            return "helion-val-warn"
        return "helion-val-cyan"

    if kpi_name == "Per-pulse Q distribution":
        if "→" in value:
            parts = value.replace("(", "").replace(")", "").split("→")
            for part in parts:
                n = _parse_numeric(part.strip())
                if n is not None and n < 1.0:
                    return "helion-val-warn"
            return "helion-val-cyan"
        if num < 1.0:
            return "helion-val-warn" if num >= 0.0 else "helion-val-trip"
        return "helion-val-green"

    if kpi_name == "LCOE" and "∞" in value:
        return "helion-val-warn"

    if "⚠" in value:
        return "helion-val-trip"

    return "helion-val-cyan"


def render_kpi_table(
    rows: list[tuple[str, str, str]],
    *,
    caption: str | None = None,
    class_overrides: dict[str, str] | None = None,
) -> None:
    """
    Render a styled KPI table.

    Args:
        rows:             list of (KPI name, unit, formatted value string)
        caption:          optional caption below the table
        class_overrides:  optional {kpi_name: css_class} that bypasses _value_class.
                          Used to grey out yield-related KPIs when β > 1.
    """
    _inject_kpi_table_css()
    parts = [
        '<div class="helion-kpi-wrap"><table class="helion-kpi-table">',
        "<thead><tr><th>KPI</th><th>Unit</th><th style='text-align:right'>Value</th></tr></thead>",
        "<tbody>",
    ]
    for name, unit, value in rows:
        css = (class_overrides or {}).get(name) or _value_class(name, value)
        safe_val = value.replace("<", "&lt;").replace(">", "&gt;")
        parts.append(
            f"<tr>"
            f"<td class='helion-kpi-name'>{name}</td>"
            f"<td class='helion-kpi-unit'>{unit}</td>"
            f"<td class='helion-kpi-val {css}'>{safe_val}</td>"
            f"</tr>"
        )
    parts.append("</tbody></table></div>")
    st.markdown("".join(parts), unsafe_allow_html=True)
    if caption:
        st.caption(caption)


def rows_from_registry(
    kpi_list: list[tuple[str, str]],
    computed: dict[str, str],
) -> list[tuple[str, str, str]]:
    """Build render rows from kpi_registry tuples and a computed-value dict."""
    return [
        (name, unit, computed.get(name, _PLACEHOLDER))
        for name, unit in kpi_list
    ]


def fmt_value(v: float, places: int = 3) -> str:
    """Format a scalar KPI value; return placeholder for non-finite."""
    if not math.isfinite(v):
        return _PLACEHOLDER
    return f"{v:.{places}f}"


def fmt_wall_q(q: float, eta_direct: float) -> str:
    """
    Format Wall-plug Q; return 'N/A' when eta_direct=0.

    Q = -1.000 when eta_direct=0 is mathematically correct but misleading —
    it looks like a real physics value rather than 'DEC not exercised'.
    """
    if eta_direct == 0.0:
        return "N/A"
    if not math.isfinite(q):
        return _PLACEHOLDER
    return f"{q:.3f}"


def fmt_recirc_fraction(f: float) -> str:
    """Format recirculating power fraction; avoid placeholder when gross output is zero."""
    if math.isfinite(f):
        return f"{f * 100:.1f}"
    if f == float("inf") or (isinstance(f, float) and math.isnan(f)) or f > 1e6:
        return "∞ (no net output)"
    return _PLACEHOLDER
