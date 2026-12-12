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
    """Operational status derived from value vs. thresholds (Decision 3 bands for ρ/k)."""
    NORMAL      = "normal"
    WARNING     = "warning"
    LIMIT       = "limit"
    TRIP        = "trip"
    SUBCRITICAL = "subcritical"
    SHUTDOWN    = "shutdown"


class CardKind(str, Enum):
    """
    Card contract kinds (RRepair Phase B / Decision 4).

    safety         — value, unit, printed warn/trip, direction, inclusive boundaries
    performance    — design/target reference; must not masquerade as safety trip
    informational  — value + reference/% ; no safety badge
    """
    SAFETY = "safety"
    PERFORMANCE = "performance"
    INFORMATIONAL = "informational"


_STATUS_ICON: dict[StatusLevel, str] = {
    StatusLevel.NORMAL:      "●",
    StatusLevel.WARNING:     "▲",
    StatusLevel.LIMIT:       "■",
    StatusLevel.TRIP:        "✕",
    StatusLevel.SUBCRITICAL: "▽",
    StatusLevel.SHUTDOWN:    "■",
}

_STATUS_LABEL: dict[StatusLevel, str] = {
    StatusLevel.NORMAL:      "NORMAL",
    StatusLevel.WARNING:     "WARNING",
    StatusLevel.LIMIT:       "LIMIT",
    StatusLevel.TRIP:        "TRIP",
    StatusLevel.SUBCRITICAL: "SUBCRITICAL",
    StatusLevel.SHUTDOWN:    "SHUTDOWN",
}

# Colors aligned with dark-theme palette (theme.py)
_STATUS_COLOR: dict[StatusLevel, str] = {
    StatusLevel.NORMAL:      "#3dd68c",
    StatusLevel.WARNING:     "#f3a033",
    StatusLevel.LIMIT:       "#e74c3c",
    StatusLevel.TRIP:        "#e74c3c",
    StatusLevel.SUBCRITICAL: "#5b9fd4",
    StatusLevel.SHUTDOWN:    "#8a9bb0",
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
    # Phase B — card contract
    kind:               CardKind = CardKind.SAFETY
    reference_value:    float | None = None  # nameplate / rated for informational %
    # Full visible threshold line when dual roles must both print (B2 hidden-threshold rule)
    limit_readout_override: str | None = None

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

        # ── status ────────────────────────────────────────────────────────────
        if self.kind in (CardKind.INFORMATIONAL, CardKind.PERFORMANCE):
            # No safety derivation — badge suppressed / target% in render (B.6).
            self.status = StatusLevel.NORMAL
        else:
            self.status = self._status_from_bar(bar_value, bar_warning, bar_limit)
        if self.status_override is not None and self.kind is CardKind.SAFETY:
            self.status = self.status_override
        elif self.status_override is not None and self.kind is not CardKind.SAFETY:
            # Non-safety kinds ignore TRIP/WARNING overrides (Decision 4 / B.6).
            self.status = StatusLevel.NORMAL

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

/* B.6.5 — at ~1271px, 4–6 columns are too narrow for titles/badges; prefer 3. */
@media (max-width: 1360px) {
    .kl-grid-4, .kl-grid-5, .kl-grid-6 {
        grid-template-columns: repeat(3, minmax(0, 1fr));
    }
}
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
    min-height:    110px;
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

.kl-subcritical {
    border-color: rgba(91,159,212,0.55);
}
.kl-shutdown {
    border-color: rgba(138,155,176,0.55);
}
.kl-info {
    border-color: rgba(122,143,166,0.40);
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
    letter-spacing: 0.06em;
    color:          #7a8fa6;
    white-space:    normal;
    overflow:       visible;
    text-overflow:  clip;
    /* B.6.5 — wrap at word boundaries only; overflow-wrap:anywhere hyphenates mid-word. */
    overflow-wrap:  break-word;
    word-break:     normal;
    hyphens:        none;
    min-width:      0;
    flex:           1 1 auto;
    display:        inline-flex;
    align-items:    center;
    line-height:    1.25;
    padding-right:  0.25rem;
}

/* ── Status badge ───────────────────────────────────────────────────────── */
.kl-badge {
    font-size:      0.52rem;
    font-weight:    700;
    letter-spacing: 0.07em;
    padding:        1px 5px;
    border-radius:  3px;
    /* B.6.5 — wrap badge text at spaces; no mid-word hyphenation at 1271px */
    white-space:    normal;
    text-align:     right;
    max-width:      48%;
    overflow-wrap:  break-word;
    word-break:     normal;
    hyphens:        none;
    flex-shrink:    0;
    line-height:    1.2;
}
.kl-badge-normal      { background: rgba(61,214,140,0.13); color: #3dd68c; }
.kl-badge-warning     { background: rgba(243,160,51,0.15); color: #f3a033; }
.kl-badge-limit       { background: rgba(231,76,60,0.18);  color: #e74c3c; }
.kl-badge-trip        { background: #e74c3c; color: #fff; }
.kl-badge-subcritical { background: rgba(91,159,212,0.18); color: #5b9fd4; }
.kl-badge-shutdown    { background: rgba(138,155,176,0.20); color: #8a9bb0; }
.kl-badge-info        { background: rgba(122,143,166,0.15); color: #9eb0c2; }

/* ── Value row ──────────────────────────────────────────────────────────── */
/* Phase 5.1 — explicit limit readout under the value */
.kl-limit-readout {
    font-size:   0.62rem;
    color:       #7a8fa6;
    letter-spacing: 0.04em;
    margin-top:  -0.05rem;
    /* B.6.5 — wrap dual thresholds at spaces; do not clip; no mid-word hyphenation. */
    white-space: normal;
    overflow:    visible;
    overflow-wrap: break-word;
    word-break:  normal;
    hyphens:     none;
    line-height: 1.25;
    max-width:   100%;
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
.kl-number-normal      { color: #4fd1ed; }
.kl-number-warning     { color: #f3a033; }
.kl-number-limit       { color: #e74c3c; }
.kl-number-subcritical { color: #5b9fd4; }
.kl-number-shutdown    { color: #8a9bb0; }
.kl-number-info        { color: #4fd1ed; }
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
    /* Honesty footers must remain readable — do not ellipsis-hide them. */
    font-size:     0.57rem;
    color:         #4e6070;
    white-space:   normal;
    overflow:      visible;
    max-width:     100%;
    line-height:   1.25;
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
    transition:      opacity 0.12s ease;
}
.kl-info-btn:not(:hover):not(:focus) .kl-hover-tip {
    visibility: hidden !important;
    opacity:    0 !important;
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
    # B5 — collapse signed zero; k_eff-scale values keep extra precision via callers.
    if v == 0.0 or abs(v) < 1e-12:
        return "0"
    a = abs(v)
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

    # B5 — k-effective keeps five decimals (absolute k, not Δk).
    if card.label.startswith("k-effective"):
        return f"{card.value:.5f}"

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
    display_val = _format_display_value(card)
    fill_width, fill_col, gradient = _bar_display(card)
    tip_text = html.escape(_card_tooltip(card))
    compact_cls = " kl-card-compact" if card.compact else ""
    info_btn = (
        f'<span class="kl-info-btn" tabindex="0" aria-label="Info">'
        f'?<span class="kl-hover-tip">{tip_text}</span></span>'
    )

    # Informational / performance: no safety badge (B.6 / Decision 4).
    if card.kind in (CardKind.INFORMATIONAL, CardKind.PERFORMANCE):
        sl = "info"
        ref = card.reference_value
        if ref is None and card.limit_display is not None:
            ref = float(card.limit_display)
        if ref is None and abs(float(card.limit)) > 1e-12:
            ref = float(card.limit)
        ref_name = (card.limit_display_label or "target").lower()
        term_note = (card.description or "").upper()
        if card.value_override in ("N/A", "—") or (
            card.value_override == "0" and "TERMINAT" in term_note
        ):
            badge_text = "TERMINATED" if "TERMINAT" in term_note else "N/A"
        elif "TERMINAT" in term_note or "UNREACHABLE" in term_note:
            badge_text = "TERMINATED" if "TERMINAT" in term_note else "UNREACHABLE"
        elif ref is not None and ref > 0.0:
            pct = 100.0 * float(card.value) / ref
            if abs(pct - 100.0) < 0.05:
                pct = 100.0
            if float(card.value) > ref * (1.0 + 1e-4):
                # "nameplate" / "rated at η" → electrical wording; plain "rated" → target.
                electric_ref = (
                    "nameplate" in ref_name
                    or "rated at" in ref_name
                    or ref_name.strip() in {"rated at η", "rated at eta"}
                )
                above = "ABOVE NAMEPLATE" if electric_ref else "ABOVE TARGET"
                badge_text = f"{above} · {pct:.0f}%"
            else:
                label = "ref" if card.kind is CardKind.INFORMATIONAL else "target"
                badge_text = f"{pct:.0f}% of {label}"
        else:
            badge_text = "INFO" if card.kind is CardKind.INFORMATIONAL else "TARGET"
        guide_opacity = "0.28"
    else:
        sl = card.status.value
        icon = _STATUS_ICON[card.status]
        badge_text = f"{icon} {_STATUS_LABEL[card.status]}"
        guide_opacity = "0.55" if card.status == StatusLevel.TRIP else "0.28"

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

    # Phase 5.1 / R3 / B2 grammar: value / named-threshold / status.
    # Suppress when value overridden, or when limit_display_label is "" (informational empty).
    if card.limit_readout_override:
        limit_html = (
            f'<div class="kl-limit-readout">'
            f'{html.escape(card.limit_readout_override)}</div>'
        )
    elif card.value_override is not None or card.limit_display_label == "":
        limit_html = ""
    elif card.kind is CardKind.SAFETY and card.limit_readout_override is None:
        # B.6 — safety cards print warn and trip on the face.
        warn_v = float(card.warning_threshold)
        trip_v = float(card.limit) if card.limit_display is None else float(card.limit)
        # Prefer explicit dual readout when warn ≠ trip role.
        def _fmt_thr(v: float) -> str:
            # Near-unity (k_eff): enough digits for Decision 3 warn 1.002004
            # (exact +200 pcm → k) vs trip 1.005 — do not round warn to 1.002.
            if 0.5 <= abs(v) < 2.0:
                txt = f"{round(float(v), 6):.6f}".rstrip("0").rstrip(".")
                return txt
            if abs(v) >= 100.0:
                return f"{v:.0f}"
            if abs(v) >= 10.0:
                return f"{v:.1f}"
            return f"{v:.2f}"
        unit_bit = f" {card.unit}" if card.unit and card.unit != "—" else ""
        printed_trip = (
            float(card.limit_display) if card.limit_display is not None else trip_v
        )
        # If limit_display differs from status trip, both already handled via override (DNBR).
        if card.limit_display is not None and abs(float(card.limit_display) - float(card.limit)) > 1e-9:
            limit_html = (
                f'<div class="kl-limit-readout">'
                f'{html.escape(card.limit_display_label or "limit")} '
                f'<strong>{_fmt_thr(float(card.limit_display))}</strong>'
                f'{html.escape(unit_bit)} · warn {_fmt_thr(warn_v)} · trip {_fmt_thr(float(card.limit))}'
                f'{html.escape(unit_bit)}</div>'
            )
        else:
            trip_name = card.limit_display_label or "trip"
            limit_html = (
                f'<div class="kl-limit-readout">'
                f'warn <strong>{_fmt_thr(warn_v)}</strong>{html.escape(unit_bit)} · '
                f'{html.escape(trip_name)} <strong>{_fmt_thr(printed_trip)}</strong>'
                f'{html.escape(unit_bit)}</div>'
            )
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
        compact:      denser card chrome for operating snapshot; honesty footers stay
                      visible (repair-a / A4 — compact must not suppress kl-footer).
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
                # Preserve the card's footer flag (default True). Never force-hide
                # honesty-critical descriptions in compact operating-snapshot grids.
                show_footer=card.show_footer,
                status_override=card.status_override,
                limit_display=card.limit_display,
                limit_display_label=card.limit_display_label,
                kind=card.kind,
                reference_value=card.reference_value,
                limit_readout_override=card.limit_readout_override,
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

def make_dnbr_card(
    value: float,
    delta: float | None = None,
    display_max: float | None = None,
    *,
    description: str | None = None,
) -> KPICard:
    """
    KPICard for DNBR (W-3 correlation) **inside the project validity envelope**.

    Trip at/below 1.0 (physical DNB); warn at/below SAFDL (1.30).
    Phase C: no display cap — out-of-domain / non-finite states must use
    ``make_dnbr_na_card`` instead of printing capped 10.00 as NORMAL.

    Args:
        value:       current DNBR [dimensionless] (finite, in-domain)
        delta:       rate of change per timestep (optional)
        display_max: right edge of bar; default = 4.0
        description: optional footer override (thermal-power context)
    """
    from config import DNBR_LIMIT
    raw = float(value)
    if not math.isfinite(raw):
        # Non-finite must never present as SAFETY NORMAL — callers should N/A.
        return make_dnbr_na_card(reason="non-finite DNBR")
    desc = description or (
        "Departure from Nucleate Boiling Ratio (W-3 approx) · "
        "project envelope only (flow 50–100%, outlet < T_sat, heat > 0)"
    )
    safdl = float(DNBR_LIMIT)
    return KPICard(
        label="DNBR",
        value=raw,
        unit="—",
        limit=1.0,  # physical DNB trip
        warning_threshold=safdl,  # SAFDL acceptance
        direction="higher_is_safer",
        description=desc,
        help_key="dnbr",
        delta=delta,
        display_max=display_max or 4.0,
        limit_display=safdl,
        limit_display_label="SAFDL",
        limit_readout_override=f"SAFDL {safdl:.2f} (warn) · DNB trip 1.00",
        kind=CardKind.SAFETY,
    )


def make_dnbr_na_card(*, reason: str) -> KPICard:
    """
    DNBR not applicable — informational, not a WARNING/TRIP safety badge (B.6).

    Args:
        reason: short validity-domain reason shown on the card face
    """
    from config import DNBR_LIMIT
    return KPICard(
        label="DNBR",
        value=0.0,
        unit="—",
        limit=1.0,
        warning_threshold=float(DNBR_LIMIT),
        direction="higher_is_safer",
        description=f"N/A — {reason}",
        help_key="dnbr",
        show_margin_bar=False,
        value_override="N/A",
        kind=CardKind.INFORMATIONAL,
        limit_display=float(DNBR_LIMIT),
        limit_display_label="SAFDL",
        limit_readout_override=f"SAFDL {float(DNBR_LIMIT):.2f} (warn) · DNB trip 1.00 · N/A",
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




# Decision 3 — illustrative project UI bands [pcm], not plant setpoints.
REACTIVITY_TRIP_PCM = 497.5
REACTIVITY_WARN_PCM = 200.0
REACTIVITY_SUBCRITICAL_PCM = -200.0
REACTIVITY_SHUTDOWN_PCM = -1000.0


def reactivity_status_from_rho_pcm(rho_pcm: float) -> StatusLevel:
    """
    Decision 3 reactivity status bands (project UI bands, not plant setpoints).

    - rho > +497.5 pcm → TRIP
    - +200 < rho ≤ +497.5 → WARNING
    - −200 ≤ rho ≤ +200 → NORMAL
    - −1000 < rho < −200 → SUBCRITICAL
    - rho ≤ −1000 → SHUTDOWN
    """
    if rho_pcm > REACTIVITY_TRIP_PCM:
        return StatusLevel.TRIP
    if rho_pcm > REACTIVITY_WARN_PCM:
        return StatusLevel.WARNING
    if rho_pcm >= REACTIVITY_SUBCRITICAL_PCM:
        return StatusLevel.NORMAL
    if rho_pcm > REACTIVITY_SHUTDOWN_PCM:
        return StatusLevel.SUBCRITICAL
    return StatusLevel.SHUTDOWN


def rho_pcm_from_k_eff(k_eff: float) -> float:
    """Convert k_eff → reactivity [pcm] via ρ = (k−1)/k."""
    k = float(k_eff)
    if k <= 0.0:
        return -1.0e9
    return (k - 1.0) / k * 1e5


def make_reactivity_card(
    rho_pcm: float,
    delta: float | None = None,
    status_override: StatusLevel | None = None,
) -> KPICard:
    """
    KPICard for core reactivity (Decision 3 — explicit criticality states).

    Status comes from ``reactivity_status_from_rho_pcm`` unless overridden.
    Deep negative ρ is SHUTDOWN / SUBCRITICAL — never NORMAL.

    Args:
        rho_pcm: total reactivity [pcm]
        delta:   rate of change [pcm/step] (optional)
        status_override: optional badge override (prefer the Decision 3 function)
    """
    status = (
        status_override
        if status_override is not None
        else reactivity_status_from_rho_pcm(float(rho_pcm))
    )
    return KPICard(
        label="Net Reactivity",
        value=rho_pcm,
        unit="pcm",
        limit=REACTIVITY_TRIP_PCM,
        warning_threshold=REACTIVITY_WARN_PCM,
        direction="lower_is_safer",
        description=(
            "Total core reactivity (Eq I.1.1c). Project UI bands (Decision 3): "
            "TRIP > +497.5 pcm; SHUTDOWN ≤ −1000 pcm — not a ±band around trip."
        ),
        help_key="net_reactivity",
        delta=delta,
        display_max=max(600.0, REACTIVITY_TRIP_PCM * 1.25),
        display_min=min(-600.0, float(rho_pcm) * 1.05) if rho_pcm < -50.0 else 0.0,
        status_override=status,
        limit_display=REACTIVITY_TRIP_PCM,
        limit_display_label="supercritical trip",
        kind=CardKind.SAFETY,
    )


def make_keff_card(
    k_eff: float,
    delta: float | None = None,
    status_override: StatusLevel | None = None,
) -> KPICard:
    """
    KPICard for k-effective showing absolute k (Decision 3 same states as ρ).

    Args:
        k_eff: effective multiplication factor [dimensionless]
        delta: rate of change [Δk/step] (optional)
        status_override: optional badge override
    """
    from config import K_EFF_TRIP
    from physics.pwr_domain import K_EFF_WARN_EXACT

    status = (
        status_override
        if status_override is not None
        else reactivity_status_from_rho_pcm(rho_pcm_from_k_eff(float(k_eff)))
    )
    return KPICard(
        label="k-effective",
        value=k_eff,
        unit="",
        limit=float(K_EFF_TRIP),
        # Decision 3 +200 pcm ↔ exact k = 1/(1−0.002) ≈ 1.002004 (print exact, not 1.002).
        warning_threshold=float(K_EFF_WARN_EXACT),
        direction="lower_is_safer",
        description=(
            "Absolute k_eff; 1.000 = critical (Eq I.1.1c). "
            "Status uses Decision 3 bands via ρ = (k−1)/k. "
            "Printed warn 1.002004 = Decision 3 +200 pcm."
        ),
        help_key="k_effective",
        delta=delta,
        display_min=0.90,
        display_max=max(1.02, float(K_EFF_TRIP) * 1.01),
        display_mode="default",
        status_override=status,
        limit_display=float(K_EFF_TRIP),
        limit_display_label="trip",
        kind=CardKind.SAFETY,
    )


def make_electrical_power_card(
    mwe: float,
    *,
    nameplate_mwe: float,
    eta_thermal: float | None = None,
    description: str = "",
    help_key: str | None = "electrical_power",
    display_max: float | None = None,
    compact: bool = False,
    show_footer: bool = True,
    label: str = "Electrical power",
    rated_label: str = "nameplate",
) -> KPICard:
    """
    Informational electrical-output card (Decision 4).

    No safety badge. Shows value, unit, nameplate/rated reference, and % of reference.
    Above nameplate is labelled — never NORMAL/TRIP.
    """
    ref = float(nameplate_mwe)
    val = max(0.0, float(mwe))
    eta_bit = f" · η={eta_thermal:.0%}" if eta_thermal is not None else ""
    desc = description or (
        f"Electrical output{eta_bit} · {rated_label} {ref:.0f} MWe (informational — not a safety limit)"
    )
    dmax = display_max if display_max is not None else max(ref * 1.35, val * 1.15, 1.0)
    return KPICard(
        label=label,
        value=val,
        unit="MWe",
        limit=ref,
        warning_threshold=ref,
        direction="higher_is_safer",
        description=desc,
        help_key=help_key,
        display_max=dmax,
        compact=compact,
        show_footer=show_footer,
        kind=CardKind.INFORMATIONAL,
        reference_value=ref,
        limit_display=ref,
        limit_display_label=rated_label,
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
    reference_value: float | None = None,
    value_override: str | None = None,
) -> KPICard:
    """
    Informational KPI card — no safety badge (Decision 4 / CardKind.INFORMATIONAL).

    Does not print a fake ``limit 0.00``. Optional ``reference_value`` drives % of ref.
    ``value_override`` is for non-numeric faces (``N/A``, ``—``) only.
    """
    dmax = display_max if display_max is not None else max(abs(value), 1.0) * 1.15
    ref = reference_value
    return KPICard(
        label=label,
        value=value,
        unit=unit,
        limit=float(ref) if ref is not None else 0.0,
        warning_threshold=float(ref) if ref is not None else 0.0,
        direction="higher_is_safer",
        description=description,
        display_max=dmax,
        help_key=help_key,
        show_margin_bar=False if value_override is not None else show_margin_bar,
        kind=CardKind.INFORMATIONAL,
        reference_value=ref,
        value_override=value_override,
        # Empty label → suppress threshold readout when no reference.
        limit_display=float(ref) if ref is not None else None,
        limit_display_label="ref" if ref is not None else "",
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




