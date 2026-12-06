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

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Literal

import streamlit as st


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
        display_mode:       "default", "shutdown_margin", or "k_effective"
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
    display_mode:       Literal["default", "shutdown_margin", "k_effective"] = "default"

    # Derived (set in __post_init__, not user-supplied)
    status:       StatusLevel = field(init=False, repr=False)
    fill_pct:     float       = field(init=False, repr=False)
    warning_pct:  float       = field(init=False, repr=False)
    limit_pct:    float       = field(init=False, repr=False)
    _dmax:        float       = field(init=False, repr=False)

    def __post_init__(self) -> None:
        # ── display_max ───────────────────────────────────────────────────────
        if self.display_max is not None:
            self._dmax = float(self.display_max)
        elif self.direction == "lower_is_safer":
            # Show 20% headroom past the limit so the bar doesn't slam into the right wall
            self._dmax = self.limit * 1.2 if self.limit > 0 else 100.0
        else:
            # Show a comfortable "normal operating" range to the right of warning
            ref = max(abs(self.warning_threshold), abs(self.value), 1e-12)
            self._dmax = ref * 2.0

        if self._dmax <= 0:
            self._dmax = 1.0

        # ── bar percentages (0 – 100) ─────────────────────────────────────────
        self.fill_pct    = max(0.0, min(100.0, self.value             / self._dmax * 100.0))
        self.warning_pct = max(0.0, min(100.0, self.warning_threshold / self._dmax * 100.0))
        self.limit_pct   = max(0.0, min(100.0, self.limit             / self._dmax * 100.0))

        # ── status (4-tier) ───────────────────────────────────────────────────
        # LIMIT zone = inner half of the warning→limit interval.
        # Using a proportional split avoids degenerate bands when warning ≈ limit
        # (e.g. k-eff where K_EFF_TRIP and warning are microseconds apart).
        #
        # lower_is_safer: NORMAL < warning ≤ WARNING ≤ midpoint < LIMIT < limit ≤ TRIP
        # higher_is_safer: TRIP ≤ limit < LIMIT ≤ midpoint ≤ WARNING < warning ≤ NORMAL
        v, w, lim = self.value, self.warning_threshold, self.limit

        if self.direction == "lower_is_safer":
            # midpoint between warning and limit: LIMIT zone starts here
            wl_mid = w + 0.5 * (lim - w) if lim > w else lim
            if v >= lim:
                self.status = StatusLevel.TRIP
            elif v >= wl_mid:
                self.status = StatusLevel.LIMIT
            elif v >= w:
                self.status = StatusLevel.WARNING
            else:
                self.status = StatusLevel.NORMAL

        else:  # higher_is_safer
            # midpoint between limit and warning: LIMIT zone ends here
            wl_mid = lim + 0.5 * (w - lim) if w > lim else lim
            if v <= lim:
                self.status = StatusLevel.TRIP
            elif v <= wl_mid:
                self.status = StatusLevel.LIMIT
            elif v <= w:
                self.status = StatusLevel.WARNING
            else:
                self.status = StatusLevel.NORMAL


# ─────────────────────────────────────────────────────────────────────────────
# CSS (injected once per session)
# ─────────────────────────────────────────────────────────────────────────────

_KPI_CSS = """
<style>
/* ── Responsive KPI grid ───────────────────────────────────────────────── */
.kl-grid {
    display: grid;
    gap: 0.45rem;
    margin-bottom: 0.6rem;
}
.kl-grid-1 { grid-template-columns: 1fr; }
.kl-grid-2 { grid-template-columns: repeat(2, 1fr); }
.kl-grid-3 { grid-template-columns: repeat(3, 1fr); }
.kl-grid-4 { grid-template-columns: repeat(4, 1fr); }
.kl-grid-5 { grid-template-columns: repeat(5, 1fr); }
.kl-grid-6 { grid-template-columns: repeat(6, 1fr); }

@media (max-width: 900px) {
    .kl-grid-3, .kl-grid-4, .kl-grid-5, .kl-grid-6 {
        grid-template-columns: repeat(2, 1fr);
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
    padding:       0.45rem 0.55rem 0.4rem;
    display:       flex;
    flex-direction: column;
    gap:           0.12rem;
    max-height:    130px;
    overflow:      hidden;
    position:      relative;
    transition:    border-color 0.25s ease, box-shadow 0.25s ease;
}

/* ── Status variants ────────────────────────────────────────────────────── */
.kl-normal  { border-color: #1e2a38; }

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
    margin-bottom:   0.05rem;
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
    max-width:      72%;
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
    """Inject KPI card CSS once per session (idempotent)."""
    if st.session_state.get("_kl_css_injected"):
        return
    st.markdown(_KPI_CSS, unsafe_allow_html=True)
    st.session_state["_kl_css_injected"] = True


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


def _fill_color(status: StatusLevel) -> str:
    """Solid fill color matching current status."""
    return _STATUS_COLOR[status]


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

def _build_card_html(card: KPICard) -> str:
    """Return the full HTML string for one KPI card."""
    sl  = card.status.value          # "normal" | "warning" | "limit" | "trip"
    icon = _STATUS_ICON[card.status]
    badge_text = f"{icon} {_STATUS_LABEL[card.status]}"
    display_val = _format_display_value(card)
    fill_col = _fill_color(card.status)
    gradient = _gradient_css(card)

    # Unit label — special overrides for display modes
    unit_label = card.unit
    if card.display_mode == "shutdown_margin":
        unit_label = "pcm above min" if card.value >= 0 else "pcm BELOW min"
    elif card.display_mode == "k_effective":
        unit_label = "Δk"

    # ── Margin bar HTML ────────────────────────────────────────────────────
    # Two tick marks: warning (amber) and limit (red); left-to-right ordering
    # is determined by which pct is smaller.
    tick1_pct = min(card.warning_pct, card.limit_pct)
    tick2_pct = max(card.warning_pct, card.limit_pct)
    tick1_col = _AMBER if card.warning_pct < card.limit_pct else _RED
    tick2_col = _RED   if card.warning_pct < card.limit_pct else _AMBER

    bar_html = (
        f'<div class="kl-bar-wrap">'
        f'  <div class="kl-bar-track">'
        f'    <div class="kl-bar-guide" style="background:{gradient};"></div>'
        f'    <div class="kl-bar-fill"'
        f'         style="width:{card.fill_pct:.1f}%; background:{fill_col};"></div>'
        f'  </div>'
        f'  <div class="kl-bar-tick"'
        f'       style="left:{tick1_pct:.1f}%; background:{tick1_col};"></div>'
        f'  <div class="kl-bar-tick"'
        f'       style="left:{min(tick2_pct, 97.0):.1f}%; background:{tick2_col};"></div>'
        f'</div>'
    )

    # ── Footer: delta + description ────────────────────────────────────────
    footer_html = (
        f'<div class="kl-footer">'
        f'  <span class="kl-desc">{card.description}</span>'
        f'  {_delta_html(card)}'
        f'</div>'
    )

    return (
        f'<div class="kl-card kl-{sl}">'
        f'  <div class="kl-header">'
        f'    <span class="kl-label">{card.label}</span>'
        f'    <span class="kl-badge kl-badge-{sl}">{badge_text}</span>'
        f'  </div>'
        f'  <div class="kl-value-row">'
        f'    <span class="kl-number kl-number-{sl}">{display_val}</span>'
        f'    <span class="kl-unit">{unit_label}</span>'
        f'  </div>'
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
) -> None:
    """
    Render a responsive grid of KPI cards.

    Layout collapses from cols_desktop → 2 → 1 at ≤900px and ≤600px breakpoints.
    Cards are emitted in a single st.markdown call for atomic rendering.

    Args:
        cards:        list of KPICard instances to display.
        cols_desktop: number of columns on desktop (1–6).
    """
    _inject_kpi_css()
    n = max(1, min(6, cols_desktop))
    parts = [f'<div class="kl-grid kl-grid-{n}">']
    for card in cards:
        parts.append(_build_card_html(card))
    parts.append("</div>")
    st.markdown("".join(parts), unsafe_allow_html=True)


# ─────────────────────────────────────────────────────────────────────────────
# Factory helpers — common nuclear KPIs
# ─────────────────────────────────────────────────────────────────────────────

def make_dnbr_card(
    value: float,
    delta: float | None = None,
    display_max: float | None = None,
) -> KPICard:
    """
    KPICard for DNBR (W-3 correlation).  Limit = 1.30, warning = 1.50.

    direction: higher_is_safer  (DNBR < limit → TRIP)

    Args:
        value:       current DNBR [dimensionless]
        delta:       rate of change per timestep (optional)
        display_max: right edge of bar; default = 4.0
    """
    from config import DNBR_LIMIT
    return KPICard(
        label="DNBR",
        value=value,
        unit="—",
        limit=DNBR_LIMIT,
        warning_threshold=1.50,
        direction="higher_is_safer",
        description="Departure from Nucleate Boiling Ratio (W-3 approx)",
        delta=delta,
        display_max=display_max or 4.0,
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
        label="Fuel T_center",
        value=value,
        unit="°C",
        limit=FUEL_CENTERLINE_TEMP_LIMIT_C,
        warning_threshold=FUEL_CENTERLINE_TEMP_LIMIT_C * 0.9,
        direction="lower_is_safer",
        description="Peak fuel centerline temperature (Eq I.1.4a)",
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


def make_reactivity_card(
    rho_pcm: float,
    delta: float | None = None,
) -> KPICard:
    """
    KPICard for core reactivity.

    direction: lower_is_safer  (positive reactivity → supercritical transient)

    Args:
        rho_pcm: total reactivity [pcm]
        delta:   rate of change [pcm/step] (optional)
    """
    return KPICard(
        label="Reactivity ρ",
        value=rho_pcm,
        unit="pcm",
        limit=500.0,
        warning_threshold=200.0,
        direction="lower_is_safer",
        description="Total core reactivity ρ (Eq I.1.1c)",
        delta=delta,
        display_max=600.0,
    )


def make_keff_card(
    k_eff: float,
    delta: float | None = None,
) -> KPICard:
    """
    KPICard for k-effective showing deviation from 1.000.

    direction: lower_is_safer  (k_eff > limit = supercritical trip)

    Args:
        k_eff: effective multiplication factor [dimensionless]
        delta: rate of change [Δk/step] (optional)
    """
    from config import K_EFF_TRIP
    return KPICard(
        label="k-effective",
        value=k_eff,
        unit="Δk",
        limit=K_EFF_TRIP,
        warning_threshold=1.001,    # warn at +100 pcm supercriticality (10% of trip margin)
        direction="lower_is_safer",
        description="Deviation from criticality; k_eff = 1.000 = critical",
        delta=delta,
        display_max=K_EFF_TRIP * 1.02,
        display_mode="k_effective",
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


def make_boron_card(
    boron_ppm: float,
    delta: float | None = None,
) -> KPICard:
    """
    KPICard for soluble boron concentration.

    direction: higher_is_safer  (higher boron = more negative reactivity margin)

    Args:
        boron_ppm: dissolved boron concentration [ppm]
        delta:     rate of change [ppm/step] (optional)
    """
    from config import B_BOC, BORON_MAX_PPM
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
