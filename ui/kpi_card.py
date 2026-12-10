# ui/kpi_card.py — Limit-aware KPI card component for nuclear dashboard.
#
# Each KPICard auto-derives its StatusLevel (NORMAL / WARNING / LIMIT / TRIP) from
# value vs. thresholds, renders a margin bar showing exactly how close to the limit
# the parameter sits, and optionally shows a rate-of-change (delta) indicator.
#
# MARGIN BAR DESIGN
# -----------------
# The bar always maps [display_min=0, display_max] to [left, right].
# A faint gradient on the track background shows all three zones simultaneously:
#
#   lower_is_safer (fuel temp):   [green ── warning ── amber ── limit ── red]
#   higher_is_safer (DNBR):       [red ── limit ── amber ── warning ── green]
#
# A bright solid fill shows the current value position; tick marks at
# warning and limit positions give precise visual anchors.
#
# SPECIAL DISPLAY MODES
# ---------------------
#   "shutdown_margin"  → displays "+X pcm above minimum" framing
#   "k_effective"      → displays deviation from 1.000 ("+0.0020 Δk")
#
# USAGE
# -----
#   from ui.kpi_card import KPICard, render_kpi_grid
#
#   cards = [
#       KPICard("DNBR", value=2.3, unit="—", limit=1.30, warning_threshold=1.50,
#               direction="higher_is_safer",
#               description="Departure from Nucleate Boiling Ratio"),
#       KPICard("Fuel T", value=850.0, unit="°C", limit=1800.0, warning_threshold=1620.0,
#               direction="lower_is_safer", delta=-1.2,
#               description="Peak fuel centerline temperature"),
#   ]
#   render_kpi_grid(cards, cols_desktop=3)

from __future__ import annotations

import html
import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Literal

import streamlit as st

from ui.info_blurbs import blurb


# ─────────────────────────────────────────────────────────────────────────────
# Status level
# ─────────────────────────────────────────────────────────────────────────────

class StatusLevel(str, Enum):
    """Four-tier operational status derived from value vs. thresholds."""
    NORMAL  = "normal"
    WARNING = "warning"
    LIMIT   = "limit"
    TRIP    = "trip"


_STATUS_ICON: dict[StatusLevel, str] = {
    StatusLevel.NORMAL:  "●",
    StatusLevel.WARNING: "▲",
    StatusLevel.LIMIT:   "■",
    StatusLevel.TRIP:    "✕",
}

_STATUS_LABEL: dict[StatusLevel, str] = {
    StatusLevel.NORMAL:  "NORMAL",
    StatusLevel.WARNING: "WARNING",
    StatusLevel.LIMIT:   "LIMIT",
    StatusLevel.TRIP:    "TRIP",
}

# Colors aligned with dark-theme palette (theme.py)
_STATUS_COLOR: dict[StatusLevel, str] = {
    StatusLevel.NORMAL:  "#3dd68c",
    StatusLevel.WARNING: "#f3a033",
    StatusLevel.LIMIT:   "#e74c3c",
    StatusLevel.TRIP:    "#e74c3c",
}


# ─────────────────────────────────────────────────────────────────────────────
# KPICard dataclass
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class KPICard:
    """
    Specification for a single limit-aware KPI card.

    Status, fill fraction, and tick positions are computed automatically
    in __post_init__; do not set them directly.

    Args:
        label:              short name displayed at top of card (e.g. "DNBR")
        value:              current parameter value
        unit:               unit string appended to value display (e.g. "°C", "pcm")
        limit:              hard safety / design limit
        warning_threshold:  softer early-warning threshold (physics-defined or 90% of limit)
        direction:          "higher_is_safer" (DNBR) or "lower_is_safer" (fuel temp)
        description:        one-line plain-English explanation shown at card bottom
        delta:              rate of change per time step (optional); triggers delta indicator
        delta_unit:         unit for the delta label (e.g. "°C/min"); None → same as unit
        display_max:        right edge of margin bar; auto-computed when None
        display_min:        left edge of margin bar for signed ranges; default 0
        display_mode:       "default", "shutdown_margin", or "k_effective"
        help_key:           optional BLURBS key for hover tooltip (falls back to description)
    """

    label:              str
    value:              float
    unit:               str
    limit:              float
    warning_threshold:  float
    direction:          Literal["higher_is_safer", "lower_is_safer"]
    description:        str
    delta:              float | None = None
    delta_unit:         str | None = None
    display_max:        float | None = None
    display_min:        float | None = None
    display_mode:       Literal["default", "shutdown_margin", "k_effective"] = "default"
    help_key:           str | None = None
    show_margin_bar:    bool = True
    compact:            bool = False
    value_override:     str | None = None
    show_footer:        bool = True
    status_override:    StatusLevel | None = None
    # Phase 5.1 — optional override for the printed "limit" line (e.g. DNBR SAFDL 1.30)
    limit_display:      float | None = None
    limit_display_label: str | None = None

    # Derived (set in __post_init__, not user-supplied)
    status:       StatusLevel = field(init=False, repr=False)
    fill_pct:     float       = field(init=False, repr=False)
    warning_pct:  float       = field(init=False, repr=False)
    limit_pct:    float       = field(init=False, repr=False)
    _dmin:        float       = field(init=False, repr=False)
    _dmax:        float       = field(init=False, repr=False)
    _bar_value:   float       = field(init=False, repr=False)

    def __post_init__(self) -> None:
        bar_value, bar_warning, bar_limit = self._resolve_bar_thresholds()
        self._bar_value = bar_value

        # ── display range ─────────────────────────────────────────────────────
        dmin = 0.0 if self.display_min is None else float(self.display_min)
        if self.display_max is not None:
            dmax = float(self.display_max)
        elif self.direction == "lower_is_safer":
            dmax = bar_limit * 1.15 if bar_limit > 0 else max(abs(bar_value), 1.0) * 1.15
        else:
            ref = max(abs(bar_warning), abs(bar_value), abs(bar_limit), 1e-12)
            dmax = ref * 1.35
            if bar_limit < 0:
                dmin = min(dmin, bar_limit * 1.5)

        if dmax <= dmin:
            dmax = dmin + 1.0

        self._dmin = dmin
        self._dmax = dmax

        # ── bar percentages (0 – 100) ─────────────────────────────────────────
        span = self._dmax - self._dmin
        self.fill_pct = max(
            0.0, min(100.0, (bar_value - self._dmin) / span * 100.0),
        )
        self.warning_pct = max(
            0.0, min(100.0, (bar_warning - self._dmin) / span * 100.0),
        )
        self.limit_pct = max(
            0.0, min(100.0, (bar_limit - self._dmin) / span * 100.0),
        )

        # ── status (3-tier — matches margin-bar zone colors) ───────────────────
        self.status = self._status_from_bar(bar_value, bar_warning, bar_limit)
        if self.status_override is not None:
            self.status = self.status_override

    def _resolve_bar_thresholds(self) -> tuple[float, float, float]:
        """Map display value + thresholds to the scalar tracked on the margin bar."""
        if self.display_mode == "k_effective":
            dev = self.value - 1.0
            bar_value = max(0.0, dev)
            bar_warning = max(0.0, self.warning_threshold - 1.0)
            bar_limit = max(0.0, self.limit - 1.0)
            return bar_value, bar_warning, bar_limit
        return self.value, self.warning_threshold, self.limit

    def _status_from_bar(
        self,
        bar_value: float,
        bar_warning: float,
        bar_limit: float,
    ) -> StatusLevel:
        """Derive badge color from the same thresholds that drive the margin bar."""
        if self.direction == "lower_is_safer":
            if bar_value >= bar_limit:
                return StatusLevel.TRIP
            if bar_value >= bar_warning:
                return StatusLevel.WARNING
            return StatusLevel.NORMAL

        if bar_value <= bar_limit:
            return StatusLevel.TRIP
        if bar_value <= bar_warning:
            return StatusLevel.WARNING
        return StatusLevel.NORMAL


# ─────────────────────────────────────────────────────────────────────────────
# CSS (re-injected each Streamlit rerun — prior <style> blocks are not retained)
# ─────────────────────────────────────────────────────────────────────────────

_KPI_CSS = """
<style>
/* ── Responsive KPI grid ───────────────────────────────────────────────── */
.kl-grid {
    display: grid;
    gap: 0.5rem;
    margin-bottom: 0.6rem;
    align-items: stretch;
    overflow: visible;
}
/* minmax(0, 1fr), never a bare 1fr: a bare 1fr track is minmax(AUTO, 1fr), whose auto floor
   is the item's min-content width. A card with a long label or value then refuses to shrink,
   the tracks come out unequal, and the row overflows its container instead of fitting — the
   right-hand cards get clipped. A 0 floor lets every track share the width equally and hands
   overflow back to the card's own ellipsis rules. */
.kl-grid-1 { grid-template-columns: minmax(0, 1fr); }
.kl-grid-2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.kl-grid-3 { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.kl-grid-4 { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.kl-grid-5 { grid-template-columns: repeat(5, minmax(0, 1fr)); }
.kl-grid-6 { grid-template-columns: repeat(6, minmax(0, 1fr)); }

@media (max-width: 900px) {
    .kl-grid-3, .kl-grid-4, .kl-grid-5, .kl-grid-6 {
        grid-template-columns: repeat(2, minmax(0, 1fr));
    }
}
@media (max-width: 600px) {
    .kl-grid { grid-template-columns: 1fr !important; }
    /* Mobile: stack with a clear section header style */
    .kl-card { max-height: none; }
}

/* ── Base card ──────────────────────────────────────────────────────────── */
.kl-card {
    background:    rgba(18,24,32,0.92);
    border:        1px solid #1e2a38;
    border-radius: 7px;
    padding:       0.5rem 0.6rem 0.45rem;
    display:       flex;
    flex-direction: column;
    gap:           0.14rem;
    min-height:    118px;
    height:        100%;
    overflow:      visible;
    position:      relative;
    transition:    border-color 0.25s ease, box-shadow 0.25s ease;
}
.kl-card-compact {
    min-height:    96px;
    padding:       0.42rem 0.55rem 0.38rem;
}

/* ── Status variants ────────────────────────────────────────────────────── */
.kl-normal  { border-color: rgba(61,214,140,0.38); }

.kl-warning {
    border-color: #f3a033;
    animation: kl-pulse 2.2s ease-in-out infinite;
}
@keyframes kl-pulse {
    0%, 100% { box-shadow: 0 0 3px rgba(243,160,51,0.15); }
    50%       { box-shadow: 0 0 10px rgba(243,160,51,0.55); }
}

.kl-limit {
    border-color: #e74c3c !important;
    box-shadow:   0 0 8px rgba(231,76,60,0.35);
}

.kl-trip {
    background:   rgba(231,76,60,0.16) !important;
    border-color: #e74c3c !important;
    box-shadow:   0 0 16px rgba(231,76,60,0.55);
}

/* ── Header row ─────────────────────────────────────────────────────────── */
.kl-header {
    display:         flex;
    justify-content: space-between;
    align-items:     center;
    gap:             0.35rem;
    margin-bottom:   0.05rem;
    min-width:       0;
}
.kl-label {
    font-size:      0.59rem;
    font-weight:    600;
    text-transform: uppercase;
    letter-spacing: 0.11em;
    color:          #7a8fa6;
    white-space:    nowrap;
    overflow:       hidden;
    text-overflow:  ellipsis;
    min-width:      0;
    flex:           1 1 auto;
    display:        inline-flex;
    align-items:    center;
}

/* ── Status badge ───────────────────────────────────────────────────────── */
.kl-badge {
    font-size:      0.52rem;
    font-weight:    700;
    letter-spacing: 0.07em;
    padding:        1px 5px;
    border-radius:  3px;
    white-space:    nowrap;
    flex-shrink:    0;
}
.kl-badge-normal  { background: rgba(61,214,140,0.13); color: #3dd68c; }
.kl-badge-warning { background: rgba(243,160,51,0.15); color: #f3a033; }
.kl-badge-limit   { background: rgba(231,76,60,0.18);  color: #e74c3c; }
.kl-badge-trip    { background: #e74c3c; color: #fff; }

/* ── Value row ──────────────────────────────────────────────────────────── */
/* Phase 5.1 — explicit limit readout under the value */
.kl-limit-readout {
    font-size:   0.62rem;
    color:       #7a8fa6;
    letter-spacing: 0.04em;
    margin-top:  -0.05rem;
    white-space: nowrap;
    overflow:    hidden;
    text-overflow: ellipsis;
}
.kl-limit-readout strong {
    color: #e8eef4;
    font-weight: 600;
}

.kl-value-row {
    display:     flex;
    align-items: baseline;
    gap:         0.18em;
    line-height: 1.05;
}
.kl-number {
    font-size:   1.22rem;
    font-weight: 700;
    font-family: 'Rajdhani', 'Courier New', monospace;
    transition:  color 0.25s ease;
}
.kl-number-normal  { color: #4fd1ed; }
.kl-number-warning { color: #f3a033; }
.kl-number-limit   { color: #e74c3c; }
.kl-number-trip {
    color:     #ff4444;
    animation: kl-flash 0.85s ease-in-out infinite;
}
@keyframes kl-flash {
    0%, 100% { opacity: 1.0; }
    50%       { opacity: 0.25; }
}
.kl-unit {
    font-size: 0.68rem;
    color:     #7a8fa6;
}

/* ── Margin bar ─────────────────────────────────────────────────────────── */
.kl-bar-wrap {
    position:  relative;
    height:    5px;
    margin:    0.1rem 0;
}
.kl-bar-track {
    position:      absolute;
    inset:         0;
    border-radius: 3px;
    overflow:      hidden;
    background:    #1e2a38;
}
/* Gradient guide layer (25% opacity — shows all zones as a subtle hint) */
.kl-bar-guide {
    position: absolute;
    inset:    0;
    opacity:  0.28;
}
/* Bright fill showing current value */
.kl-bar-fill {
    position:       absolute;
    top:            0;
    left:           0;
    height:         100%;
    border-radius:  3px 0 0 3px;
    transition:     width 0.35s ease, background 0.25s ease;
    z-index:        1;
}
/* Threshold tick marks */
.kl-bar-tick {
    position:      absolute;
    top:           -1px;
    width:         2px;
    height:        7px;
    border-radius: 1px;
    z-index:       2;
    opacity:       0.9;
}

/* ── Footer: delta + description ────────────────────────────────────────── */
.kl-footer {
    display:         flex;
    justify-content: space-between;
    align-items:     center;
    margin-top:      0.05rem;
}
.kl-desc {
    font-size:     0.57rem;
    color:         #4e6070;
    white-space:   nowrap;
    overflow:      hidden;
    text-overflow: ellipsis;
    max-width:     72%;
    line-height:   1.2;
}

/* ── Hover info tooltip (title= is unreliable inside Streamlit) ─────────── */
.kl-info-btn {
    display:         inline-flex;
    align-items:     center;
    justify-content: center;
    width:           13px;
    height:          13px;
    border-radius:   50%;
    border:          1px solid #3a5068;
    color:           #7a8fa6;
    font-size:       0.52rem;
    font-weight:     700;
    line-height:     1;
    flex-shrink:     0;
    cursor:          help;
    position:        relative;
    margin-left:     0.25rem;
}
.kl-card:has(.kl-info-btn:hover),
.kl-card:has(.kl-info-btn:focus) {
    z-index: 80;
}
.kl-info-btn:focus .kl-hover-tip,
.kl-info-btn:hover .kl-hover-tip {
    visibility: visible;
    opacity:    1;
}
.kl-hover-tip {
    visibility:      hidden;
    opacity:         0;
    position:        absolute;
    /* Open below + to the right of "?" — away from the left sidebar */
    top:             calc(100% + 6px);
    left:            0;
    bottom:          auto;
    right:           auto;
    width:           220px;
    max-width:       min(220px, calc(100vw - 2rem));
    padding:         0.45rem 0.55rem;
    background:      #141c28;
    border:          1px solid #3a5068;
    border-radius:   6px;
    font-size:       0.68rem;
    font-weight:     400;
    color:           #c5d4e3;
    line-height:     1.35;
    white-space:     normal;
    text-transform:  none;
    letter-spacing:  normal;
    z-index:         10050;
    box-shadow:      0 6px 18px rgba(0,0,0,0.55);
    pointer-events:  none;
    transition:      opacity 0.15s ease;
}
.kl-delta {
    font-size:   0.6rem;
    font-weight: 700;
    flex-shrink: 0;
    white-space: nowrap;
}
.kl-delta-neutral  { color: #7a8fa6; }
.kl-delta-good     { color: #3dd68c; }
.kl-delta-bad      { color: #e74c3c; }

/* ── Special: depleting progress bar (remaining-life variant) ───────────── */
.kl-deplete-track {
    width:         100%;
    height:        4px;
    background:    #1e2a38;
    border-radius: 2px;
    overflow:      hidden;
}
.kl-deplete-fill {
    height:        100%;
    border-radius: 2px;
    transition:    width 0.35s ease;
}
</style>
"""


def _inject_kpi_css() -> None:
    """Inject KPI card CSS on every rerun (Streamlit does not persist prior injections)."""
    st.markdown(_KPI_CSS, unsafe_allow_html=True)


# ─────────────────────────────────────────────────────────────────────────────
# Value formatting helpers
# ─────────────────────────────────────────────────────────────────────────────

def _smart_format(v: float) -> str:
    """Format a float with appropriate precision based on magnitude."""
    a = abs(v)
    if a == 0.0:
        return "0"
    if a >= 10_000:
        return f"{v:,.0f}"
    if a >= 1_000:
        return f"{v:,.0f}"
    if a >= 100:
        return f"{v:.1f}"
    if a >= 10:
        return f"{v:.2f}"
    if a >= 1:
        return f"{v:.3f}"
    return f"{v:.4f}"


def _format_display_value(card: KPICard) -> str:
    """
    Return the formatted value string for the card body.

    Handles special display modes without changing bar / status logic.
    """
    if card.display_mode == "shutdown_margin":
        # "X pcm above minimum" framing — value is already SDM in pcm
        if card.value >= 0:
            return f"+{card.value:,.0f}"
        return f"{card.value:,.0f}"  # negative = below minimum (TRIP condition)

    if card.display_mode == "k_effective":
        # Deviation from criticality: "+0.0020" not "1.0020"
        dev = card.value - 1.0
        return f"{dev:+.4f}"

    if card.value_override is not None:
        return card.value_override

    return _smart_format(card.value)


# ─────────────────────────────────────────────────────────────────────────────
# Gradient and fill helpers
# ─────────────────────────────────────────────────────────────────────────────

_GREEN  = "#3dd68c"
_AMBER  = "#f3a033"
_RED    = "#e74c3c"


def _gradient_css(card: KPICard) -> str:
    """
    Build the CSS linear-gradient string for the track background guide layer.

    lower_is_safer: green → amber (warning) → red (limit) → (past limit)
    higher_is_safer: red → amber (limit) → green (warning) → (safe zone)
    """
    w = card.warning_pct
    l = card.limit_pct

    if card.direction == "lower_is_safer":
        # danger zone grows toward the right
        return (
            f"linear-gradient(to right,"
            f" {_GREEN} 0%, {_GREEN} {w:.1f}%,"
            f" {_AMBER} {w:.1f}%, {_AMBER} {l:.1f}%,"
            f" {_RED}   {l:.1f}%, {_RED}   100%)"
        )
    else:
        # danger zone is on the left; safe zone is on the right
        return (
            f"linear-gradient(to right,"
            f" {_RED}   0%, {_RED}   {l:.1f}%,"
            f" {_AMBER} {l:.1f}%, {_AMBER} {w:.1f}%,"
            f" {_GREEN} {w:.1f}%, {_GREEN} 100%)"
        )


def _fill_color_from_bar(card: KPICard) -> str:
    """Bar fill color aligned to the same green / amber / red zones as the track."""
    fp, wp, lp = card.fill_pct, card.warning_pct, card.limit_pct
    if card.direction == "lower_is_safer":
        if fp >= lp:
            return _RED
        if fp >= wp:
            return _AMBER
        return _GREEN
    if fp <= lp:
        return _RED
    if fp <= wp:
        return _AMBER
    return _GREEN


def _fill_color(status: StatusLevel) -> str:
    """Solid fill color matching current status (legacy helper)."""
    return _STATUS_COLOR[status]


def _bar_display(card: KPICard) -> tuple[float, str, str]:
    """
    Margin-bar fill width, fill color, and track guide gradient.

    When status is TRIP (e.g. supercritical electrical), the bar matches the
    card border — full-width red — instead of the nominal value position.
    """
    if card.status == StatusLevel.TRIP:
        solid = f"linear-gradient(to right, {_RED} 0%, {_RED} 100%)"
        return 100.0, _RED, solid
    if card.status == StatusLevel.LIMIT:
        return card.fill_pct, _RED, _gradient_css(card)
    return card.fill_pct, _fill_color_from_bar(card), _gradient_css(card)


# ─────────────────────────────────────────────────────────────────────────────
# Delta indicator
# ─────────────────────────────────────────────────────────────────────────────

def _delta_html(card: KPICard) -> str:
    """Build the delta indicator HTML, or empty string when delta is None/zero."""
    if card.delta is None:
        return ""
    d = card.delta
    if abs(d) < 1e-12:
        return '<span class="kl-delta kl-delta-neutral">→ stable</span>'

    # Arrow direction
    arrow = "↑" if d > 0 else "↓"
    mag_str = _smart_format(abs(d))
    unit = card.delta_unit if card.delta_unit is not None else card.unit
    label = f"{arrow} {mag_str} {unit}/step"

    # Color: moving toward the limit = bad (red); away = good (green)
    moving_toward = (d > 0 and card.direction == "lower_is_safer") or (
        d < 0 and card.direction == "higher_is_safer"
    )
    css_class = "kl-delta-bad" if moving_toward else "kl-delta-good"
    return f'<span class="kl-delta {css_class}">{label}</span>'


# ─────────────────────────────────────────────────────────────────────────────
# HTML builder
# ─────────────────────────────────────────────────────────────────────────────

def _card_tooltip(card: KPICard) -> str:
    """Hover text for a KPI card — prefers BLURBS help_key over footer description."""
    if card.help_key:
        text = blurb(card.help_key)
        if text:
            return text
    return card.description


def _build_card_html(card: KPICard) -> str:
    """Return the full HTML string for one KPI card."""
    sl  = card.status.value          # "normal" | "warning" | "limit" | "trip"
    icon = _STATUS_ICON[card.status]
    badge_text = f"{icon} {_STATUS_LABEL[card.status]}"
    display_val = _format_display_value(card)
    fill_width, fill_col, gradient = _bar_display(card)
    guide_opacity = "0.55" if card.status == StatusLevel.TRIP else "0.28"
    tip_text = html.escape(_card_tooltip(card))
    compact_cls = " kl-card-compact" if card.compact else ""
    info_btn = (
        f'<span class="kl-info-btn" tabindex="0" aria-label="Info">'
        f'?<span class="kl-hover-tip">{tip_text}</span></span>'
    )

    # Unit label — special overrides for display modes
    unit_label = card.unit
    if card.display_mode == "shutdown_margin":
        unit_label = "pcm above min" if card.value >= 0 else "pcm BELOW min"
    elif card.display_mode == "k_effective":
        unit_label = "Δk"

    show_unit = not (
        card.value_override is not None and card.value_override.lower() == "trip"
    )
    unit_html = f'<span class="kl-unit">{unit_label}</span>' if show_unit else ""

    # Phase 5.1 / R3 grammar: value / named-threshold / status.
    # Suppress when value overridden, or when limit_display_label is "" (informational).
    if card.value_override is not None or card.limit_display_label == "":
        limit_html = ""
    else:
        limit_val = card.limit if card.limit_display is None else float(card.limit_display)
        limit_name = card.limit_display_label or "limit"
        # Near-unity limits (k_eff trip 1.005) need 3 decimals — .2f printed "1.00" (R3.2).
        if 0.5 <= abs(limit_val) < 2.0 and limit_name in {"trip", "limit", "breakeven", "min safe"}:
            limit_txt = f"{limit_val:.3f}"
        elif abs(limit_val) >= 100.0:
            limit_txt = f"{limit_val:.0f}"
        elif abs(limit_val) >= 10.0:
            limit_txt = f"{limit_val:.1f}"
        else:
            limit_txt = f"{limit_val:.2f}"
        limit_html = (
            f'<div class="kl-limit-readout">{html.escape(limit_name)} '
            f'<strong>{limit_txt}</strong>'
            f'{(" " + html.escape(card.unit)) if card.unit and card.unit != "—" else ""}'
            f'</div>'
        )

    bar_html = ""
    if card.show_margin_bar:
        tick1_pct = min(card.warning_pct, card.limit_pct)
        tick2_pct = max(card.warning_pct, card.limit_pct)
        tick1_col = _AMBER if card.warning_pct < card.limit_pct else _RED
        tick2_col = _RED   if card.warning_pct < card.limit_pct else _AMBER
        bar_html = (
            f'<div class="kl-bar-wrap">'
            f'  <div class="kl-bar-track">'
            f'    <div class="kl-bar-guide" style="background:{gradient}; opacity:{guide_opacity};"></div>'
            f'    <div class="kl-bar-fill"'
            f'         style="width:{fill_width:.1f}%; background:{fill_col};"></div>'
            f'  </div>'
            f'  <div class="kl-bar-tick"'
            f'       style="left:{tick1_pct:.1f}%; background:{tick1_col};"></div>'
            f'  <div class="kl-bar-tick"'
            f'       style="left:{min(tick2_pct, 97.0):.1f}%; background:{tick2_col};"></div>'
            f'</div>'
        )

    footer_html = ""
    if card.show_footer:
        footer_html = (
            f'<div class="kl-footer">'
            f'  <span class="kl-desc">{html.escape(card.description)}</span>'
            f'  {_delta_html(card)}'
            f'</div>'
        )

    return (
        f'<div class="kl-card kl-{sl}{compact_cls}">'
        f'  <div class="kl-header">'
        f'    <span class="kl-label">{html.escape(card.label)}{info_btn}</span>'
        f'    <span class="kl-badge kl-badge-{sl}">{badge_text}</span>'
        f'  </div>'
        f'  <div class="kl-value-row">'
        f'    <span class="kl-number kl-number-{sl}">{display_val}</span>'
        f'    {unit_html}'
        f'  </div>'
        f'  {limit_html}'
        f'  {bar_html}'
        f'  {footer_html}'
        f'</div>'
    )


# ─────────────────────────────────────────────────────────────────────────────
# Public render functions
# ─────────────────────────────────────────────────────────────────────────────

def render_kpi_card(card: KPICard) -> None:
    """
    Render a single KPI card inline via st.markdown.

    Use this when placing cards manually inside st.columns().

    Args:
        card: KPICard specification (status auto-derived).
    """
    _inject_kpi_css()
    st.markdown(_build_card_html(card), unsafe_allow_html=True)


def render_kpi_grid(
    cards: list[KPICard],
    cols_desktop: int = 3,
    *,
    compact: bool = False,
) -> None:
    """
    Render a responsive grid of KPI cards.

    Layout collapses from cols_desktop → 2 → 1 at ≤900px and ≤600px breakpoints.
    Cards are emitted in a single st.markdown call for atomic rendering.

    Args:
        cards:        list of KPICard instances to display.
        cols_desktop: number of columns on desktop (1–6).
        compact:      shorter cards without footer descriptions (operating snapshot).
    """
    _inject_kpi_css()
    n = max(1, min(6, cols_desktop))
    parts = [f'<div class="kl-grid kl-grid-{n}">']
    for card in cards:
        if compact and not card.compact:
            card = KPICard(
                card.label, card.value, card.unit, card.limit, card.warning_threshold,
                card.direction, card.description,
                delta=card.delta,
                delta_unit=card.delta_unit,
                display_max=card.display_max,
                display_min=card.display_min,
                display_mode=card.display_mode,
                help_key=card.help_key,
                show_margin_bar=card.show_margin_bar,
                compact=True,
                value_override=card.value_override,
                show_footer=False,
                status_override=card.status_override,
                limit_display=card.limit_display,
                limit_display_label=card.limit_display_label,
            )
        parts.append(_build_card_html(card))
    parts.append("</div>")
    st.markdown("".join(parts), unsafe_allow_html=True)


# ─────────────────────────────────────────────────────────────────────────────
# Electric-power margin bar (η slider — fixed axis)
# ─────────────────────────────────────────────────────────────────────────────

# Must match PWR/MSR sidebar η_thermal slider maximum in app.py.
ETA_THERMAL_SLIDER_MAX = 0.50


def electric_power_display_max_mwe(
    p_rated_th_w: float,
    *,
    headroom: float = 1.1,
) -> float:
    """
    Fixed margin-bar right edge for η-dependent electrical KPIs.

    The displayed MWe value scales with user η, but the bar axis stays anchored to
    full-rated thermal power at the slider maximum η so the fill moves when η changes.

    Args:
        p_rated_th_w: rated thermal power [W]
        headroom:     multiplicative padding past nameplate electric at max η

    Returns:
        display_max for KPICard [MWe]
    """
    return (float(p_rated_th_w) / 1e6) * ETA_THERMAL_SLIDER_MAX * headroom


# ─────────────────────────────────────────────────────────────────────────────
# Factory helpers — common nuclear KPIs
# ─────────────────────────────────────────────────────────────────────────────

# Display clamp for DNBR — post-SCRAM / near-zero power can produce huge ratios.
_DNBR_DISPLAY_CAP: float = 10.0


def make_dnbr_card(
    value: float,
    delta: float | None = None,
    display_max: float | None = None,
    *,
    description: str | None = None,
) -> KPICard:
    """
    KPICard for DNBR (W-3 correlation).  Trip below 1.0 (physical DNB); warn below SAFDL (1.30).

    direction: higher_is_safer. Display value is clamped at ``_DNBR_DISPLAY_CAP``
    (R3.2) so post-SCRAM ratios do not read as five-digit nonsense.

    Args:
        value:       current DNBR [dimensionless]
        delta:       rate of change per timestep (optional)
        display_max: right edge of bar; default = 4.0
        description: optional footer override (thermal-power context)
    """
    from config import DNBR_LIMIT
    raw = float(value)
    capped = min(raw, _DNBR_DISPLAY_CAP) if math.isfinite(raw) else raw
    desc = description or "Departure from Nucleate Boiling Ratio (W-3 approx)"
    if math.isfinite(raw) and raw > _DNBR_DISPLAY_CAP:
        desc = f"{desc} · display capped at {_DNBR_DISPLAY_CAP:g} (raw {raw:.0f})"
    return KPICard(
        label="DNBR",
        value=capped if math.isfinite(capped) else 0.0,
        unit="—",
        limit=1.0,  # physical DNB trip
        warning_threshold=float(DNBR_LIMIT),  # SAFDL acceptance
        direction="higher_is_safer",
        description=desc,
        help_key="dnbr",
        delta=delta,
        display_max=display_max or 4.0,
        # Phase 5.2 — show the 1.30 acceptance limit as the status grammar limit
        limit_display=float(DNBR_LIMIT),
        limit_display_label="SAFDL",
        value_override="∞" if not math.isfinite(raw) else None,
    )


def make_fuel_temp_card(
    value: float,
    delta: float | None = None,
) -> KPICard:
    """
    KPICard for peak fuel centerline temperature.  Limit = 1800 °C, warning = 1620 °C.

    direction: lower_is_safer

    Args:
        value: fuel centerline temperature [°C]
        delta: rate of change [°C/step] (optional)
    """
    from config import FUEL_CENTERLINE_TEMP_LIMIT_C
    return KPICard(
        label="Fuel Temperature (Center)",
        value=value,
        unit="°C",
        limit=FUEL_CENTERLINE_TEMP_LIMIT_C,
        warning_threshold=FUEL_CENTERLINE_TEMP_LIMIT_C * 0.9,
        direction="lower_is_safer",
        description="Peak fuel centerline temperature (Eq I.1.4a)",
        help_key="t_fuel_centerline",
        delta=delta,
    )


def make_coolant_temp_card(
    value: float,
    delta: float | None = None,
) -> KPICard:
    """
    KPICard for coolant outlet temperature vs. saturation margin.

    direction: lower_is_safer  (high T_out risks bulk boiling)

    Args:
        value: coolant outlet temperature [°C]
        delta: rate of change [°C/step] (optional)
    """
    from config import SAT_TEMP_PRIMARY_C
    return KPICard(
        label="T_coolant outlet",
        value=value,
        unit="°C",
        limit=SAT_TEMP_PRIMARY_C,
        warning_threshold=SAT_TEMP_PRIMARY_C - 15.0,
        direction="lower_is_safer",
        description="Coolant outlet vs. saturation temp at primary pressure",
        delta=delta,
    )


def make_boron_for_k1_card(
    B_crit: float | None,
    boron_ppm: float,
    crit_status: str,
    rod_crit: float | None = None,
) -> KPICard:
    """
    KPICard for the boron concentration that would make the core critical (k = 1).

    When no boron solution exists, shows a fallback readout (rod insertion or N/A).

    Args:
        B_crit:      critical boron [ppm]; None if infeasible
        boron_ppm:   current slider boron [ppm]
        crit_status: status string from find_critical_boron()
        rod_crit:    critical rod fraction when boron alone is insufficient
    """
    from config import BORON_MAX_PPM

    if B_crit is not None:
        delta_b = boron_ppm - B_crit
        if abs(delta_b) < 100:
            note = "approximately critical"
        elif abs(delta_b) < 500:
            note = "off-critical"
        else:
            note = "far from critical"
        return KPICard(
            label="Boron for k=1",
            value=B_crit,
            unit="ppm",
            limit=float(BORON_MAX_PPM),
            warning_threshold=float(BORON_MAX_PPM) * 0.9,
            direction="lower_is_safer",
            description=f"Slider {boron_ppm:.0f} ppm · Δ {delta_b:+.0f} · {note}",
            help_key="boron_for_critical",
            show_margin_bar=False,
            compact=True,
        )

    if crit_status == "infeasible_supercritical" and rod_crit is not None:
        return KPICard(
            label="Boron for k=1",
            value=rod_crit * 100.0,
            unit="% rod ins",
            limit=100.0,
            warning_threshold=50.0,
            direction="lower_is_safer",
            description=f"Max boron ({BORON_MAX_PPM:.0f} ppm) still supercritical",
            help_key="boron_for_critical",
            value_override=f"{rod_crit * 100:.1f}",
            show_margin_bar=False,
            compact=True,
        )

    return KPICard(
        label="Boron for k=1",
        value=0.0,
        unit="ppm",
        limit=500.0,
        warning_threshold=100.0,
        direction="lower_is_safer",
        description="Subcritical at 0 ppm — too many absorbers inserted",
        help_key="boron_for_critical",
        value_override="—",
        show_margin_bar=False,
        compact=True,
    )


def make_reactivity_card(
    rho_pcm: float,
    delta: float | None = None,
    status_override: StatusLevel | None = None,
) -> KPICard:
    """
    KPICard for core reactivity (R3 contract — two-sided criticality story).

    Threshold is the **supercritical trip** (+pcm), not a ±band. Deep subcritical
    values are NORMAL (shutdown). Callers should pass ``status_override`` from
    ``_criticality_status_from_rho`` so large negative ρ is never left to the
    one-sided auto-status alone.

    Args:
        rho_pcm: total reactivity [pcm]
        delta:   rate of change [pcm/step] (optional)
        status_override: badge/bar status (required for two-sided honesty)
    """
    from config import K_EFF_TRIP
    trip_pcm = (K_EFF_TRIP - 1.0) / K_EFF_TRIP * 1e5
    return KPICard(
        label="Net Reactivity",
        value=rho_pcm,
        unit="pcm",
        limit=trip_pcm,
        warning_threshold=200.0,
        direction="lower_is_safer",
        description=(
            "Total core reactivity (Eq I.1.1c). Threshold is supercritical trip only — "
            "large negative ρ is shutdown, not a ±band breach."
        ),
        help_key="net_reactivity",
        delta=delta,
        display_max=max(600.0, trip_pcm * 1.25),
        display_min=min(-600.0, float(rho_pcm) * 1.05) if rho_pcm < -50.0 else 0.0,
        status_override=status_override,
        limit_display=trip_pcm,
        limit_display_label="supercritical trip",
    )


def make_keff_card(
    k_eff: float,
    delta: float | None = None,
    status_override: StatusLevel | None = None,
) -> KPICard:
    """
    KPICard for k-effective showing absolute k (R3 — not Δk mislabelled).

    direction: lower_is_safer  (k_eff > trip = supercritical)

    Args:
        k_eff: effective multiplication factor [dimensionless]
        delta: rate of change [Δk/step] (optional)
        status_override: optional badge/bar status aligned with operating snapshot
    """
    from config import K_EFF_TRIP
    return KPICard(
        label="k-effective",
        value=k_eff,
        unit="",
        limit=float(K_EFF_TRIP),
        warning_threshold=1.002,  # ~+200 pcm
        direction="lower_is_safer",
        description="Absolute k_eff; 1.000 = critical (Eq I.1.1c)",
        help_key="k_effective",
        delta=delta,
        display_min=0.90,
        display_max=max(1.02, float(K_EFF_TRIP) * 1.01),
        display_mode="default",
        status_override=status_override,
        limit_display=float(K_EFF_TRIP),
        limit_display_label="trip",
    )


def make_shutdown_margin_card(
    sdm_pcm: float,
    delta: float | None = None,
) -> KPICard:
    """
    KPICard for shutdown margin expressed as pcm above the regulatory minimum.

    direction: higher_is_safer  (SDM must remain positive)

    Args:
        sdm_pcm: shutdown margin above minimum [pcm] (negative = violated)
        delta:   rate of change [pcm/step] (optional)
    """
    from config import SDM_WARNING_PCM, SHUTDOWN_MARGIN_MIN_PCM
    return KPICard(
        label="Shutdown margin",
        value=sdm_pcm,
        unit="pcm",
        limit=0.0,
        warning_threshold=float(SDM_WARNING_PCM),
        direction="higher_is_safer",
        description=f"SDM above NRC minimum ({SHUTDOWN_MARGIN_MIN_PCM:.0f} pcm) (SRP 4.1)",
        delta=delta,
        display_max=float(SDM_WARNING_PCM) * 3.0,
        display_mode="shutdown_margin",
    )


def make_remaining_life_card(
    remaining_years: float,
) -> KPICard:
    """
    KPICard for remaining plant licensed life.

    direction: higher_is_safer  (more years remaining = safer position)

    Args:
        remaining_years: years until license expiration [yr]
    """
    from config import PWR_LIFETIME_YEARS
    return KPICard(
        label="Licensed life remaining",
        value=remaining_years,
        unit="yr",
        limit=0.0,
        warning_threshold=10.0,
        direction="higher_is_safer",
        description="Years until NRC operating license expiration",
        display_max=float(PWR_LIFETIME_YEARS),
    )


def make_informational_card(
    label: str,
    value: float,
    unit: str,
    description: str,
    *,
    display_max: float | None = None,
    help_key: str | None = None,
    show_margin_bar: bool = True,
) -> KPICard:
    """
    KPI card for progress/counter metrics that must not trip on low values.

    Always renders green (NORMAL); margin bar is optional. R3 contract: does not
    print a fake ``limit 0.00`` — the threshold readout is omitted via override.
    """
    dmax = display_max if display_max is not None else max(abs(value), 1.0) * 1.15
    return KPICard(
        label=label,
        value=value,
        unit=unit,
        limit=0.0,
        warning_threshold=0.0,
        direction="higher_is_safer",
        description=description,
        display_max=dmax,
        help_key=help_key,
        show_margin_bar=show_margin_bar,
        status_override=StatusLevel.NORMAL,
        # Empty label → suppress threshold readout (R3: no fake limit 0.00).
        limit_display_label="",
    )


def make_boron_card(
    boron_ppm: float,
    delta: float | None = None,
    *,
    context: Literal["margin", "letdown"] = "margin",
) -> KPICard:
    """
    KPICard for soluble boron concentration.

    context:
        margin   — transient/slider view: low boron reduces reactivity hold-down (warn < 200 ppm)
        letdown  — lifetime/operational: baseline letdown readout; always green at physical values

    Args:
        boron_ppm: dissolved boron concentration [ppm]
        delta:     rate of change [ppm/step] (optional)
        context:   margin vs letdown display semantics
    """
    from config import B_BOC
    if context == "letdown":
        return KPICard(
            label="Boron",
            value=boron_ppm,
            unit="ppm",
            limit=0.0,
            warning_threshold=200.0,
            direction="higher_is_safer",
            description="Operating letdown concentration (Eq I.1.7, I.2.4)",
            help_key="boron_kpi",
            delta=delta,
            display_max=float(B_BOC) * 1.05,
            status_override=StatusLevel.NORMAL,
        )
    return KPICard(
        label="Boron",
        value=boron_ppm,
        unit="ppm",
        limit=0.0,
        warning_threshold=200.0,
        direction="higher_is_safer",
        description="Soluble boron concentration (Eq I.1.7)",
        delta=delta,
        display_max=float(B_BOC) * 1.05,
    )


def make_transient_reactivity_card(
    rho_pcm: float,
    *,
    description: str = "",
) -> KPICard:
    """
    KPICard for net reactivity in short-scale transients.

    Warns/trips on positive supercritical excess only; deep subcritical ρ stays green.
    """
    if rho_pcm > 500.0:
        status = StatusLevel.TRIP
    elif rho_pcm > 200.0:
        status = StatusLevel.WARNING
    else:
        status = StatusLevel.NORMAL
    return KPICard(
        label="Reactivity ρ",
        value=rho_pcm,
        unit="pcm",
        limit=500.0,
        warning_threshold=200.0,
        direction="lower_is_safer",
        description=description or f"Total ρ = {rho_pcm:+.1f} pcm (Eq I.1.1c)",
        display_max=600.0,
        status_override=status,
    )


def make_rpv_embrittlement_card(
    delta_dbtt: float,
) -> KPICard:
    """
    KPICard for RPV embrittlement ΔDBTT.

    direction: lower_is_safer  (high ΔDBTT = brittle vessel = bad)

    Args:
        delta_dbtt: shift in ductile-to-brittle transition temperature [°C]
    """
    return KPICard(
        label="RPV ΔDBTT",
        value=delta_dbtt,
        unit="°C",
        limit=80.0,
        warning_threshold=40.0,
        direction="lower_is_safer",
        description="RPV embrittlement shift (Eqs I.4.1a-b)",
    )


def make_oxide_card(
    delta_ox_um: float,
) -> KPICard:
    """
    KPICard for cladding oxide thickness.

    direction: lower_is_safer

    Args:
        delta_ox_um: cladding oxide thickness [μm]
    """
    from config import DELTA_OX_LIMIT
    return KPICard(
        label="Clad oxide δ_ox",
        value=delta_ox_um,
        unit="μm",
        limit=float(DELTA_OX_LIMIT),
        warning_threshold=float(DELTA_OX_LIMIT) * 0.8,
        direction="lower_is_safer",
        description="Zircaloy-4 oxide thickness (Eqs I.4.3a-b)",
    )


def make_burnup_card(
    bu_mwd_tu: float,
    delta: float | None = None,
) -> KPICard:
    """
    KPICard for fuel cycle burnup.

    direction: lower_is_safer  (burnup < EOC target → still in cycle)

    Args:
        bu_mwd_tu: cycle burnup [MWd/tU]
        delta:     rate of change [MWd/tU per step] (optional)
    """
    from config import BU_EOC_CALIBRATED
    return KPICard(
        label="Cycle burnup",
        value=bu_mwd_tu,
        unit="MWd/tU",
        limit=float(BU_EOC_CALIBRATED),
        warning_threshold=float(BU_EOC_CALIBRATED) * 0.95,
        direction="lower_is_safer",
        description="Fuel cycle burnup vs. EOC target (Eq I.2.1a)",
        delta=delta,
    )


def make_cycle_efficiency_card(
    eta_actual: float,
    *,
    eta_sg: float,
    flow_frac: float = 1.0,
    eta_bol: float | None = None,
) -> KPICard:
    """
    KPICard for overall Rankine cycle efficiency η_actual. Eqs I.2.5a, I.2.5c

    The margin bar spans [0, η_Carnot] (~45 % for nominal PWR temperatures) so
    the fill reflects the true thermodynamic ceiling, not the η_SG component alone.

    Warning / limit ticks are placed relative to the beginning-of-life efficiency
    ``eta_bol`` (95 % / 90 % of BOL), so ageing is judged against the plant's own
    design point rather than an absolute number.  When ``eta_bol`` is None the BOL
    reference falls back to the spec η_Carnot·η_turb·η_gen·η_SG,0 value.

    Args:
        eta_actual: overall thermal-to-electrical efficiency [dimensionless]
        eta_sg:     aged steam-generator lumped factor from baseline [dimensionless]
        flow_frac:  coolant flow fraction for footer context [dimensionless]
        eta_bol:    beginning-of-life overall efficiency anchor [dimensionless];
                    None → spec physics BOL value
    """
    from config import ETA_SG_INIT
    from models.pwr.efficiency import actual_efficiency, carnot_efficiency

    carnot_pct = carnot_efficiency() * 100.0
    bol_pct = (
        float(eta_bol) * 100.0 if eta_bol is not None
        else actual_efficiency(ETA_SG_INIT, 1.0) * 100.0
    )
    eta_pct = eta_actual * 100.0
    if eta_bol is not None:
        desc = (
            f"η = η_BOL×(η_SG/η_SG,0)×flow^0.3 = {bol_pct:.1f}%×"
            f"{eta_sg / ETA_SG_INIT * 100:.0f}%×{flow_frac * 100:.0f}% flow"
        )
    else:
        desc = (
            f"η_actual = η_Carnot×η_turb×η_gen×η_SG "
            f"({eta_sg * 100:.1f}% SG, {flow_frac * 100:.0f}% flow)"
        )
    return KPICard(
        label="Cycle efficiency",
        value=eta_pct,
        unit="%",
        limit=bol_pct * 0.90,
        warning_threshold=bol_pct * 0.95,
        direction="higher_is_safer",
        description=desc,
        help_key="cycle_efficiency",
        display_max=carnot_pct,
    )
