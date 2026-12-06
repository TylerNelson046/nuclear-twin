# ui/alarm_panel.py — Plant Alarm System for Nuclear Simulation Dashboard.
# IEC 62682 / ISA-18.2 four-level alarm hierarchy with alarm correlation and grouping.
# Monitors neutronics, thermal-hydraulics, pressure, fuel, and aging parameters.

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

import streamlit as st
import streamlit.components.v1 as _stcv1

from config import (
    ACTIVE_FUEL_HEIGHT_M,
    BU_EOC,
    BU_EOC_CALIBRATED,
    CP_COOLANT,
    DELTA_OX_LIMIT,
    DNBR_LIMIT,
    FUEL_ASSEMBLIES,
    IDX_N,
    IDX_TCOOL,
    IDX_TFUEL,
    K_EFF_TRIP,
    MDOT_RATED,
    PRIMARY_PRESSURE_PSIA,
    SDM_WARNING_PCM,
    SHUTDOWN_MARGIN_MIN_PCM,
    T_INLET,
    pcm,
)

# ─────────────────────────────────────────────────────────────────────────────
# Alarm Level
# ─────────────────────────────────────────────────────────────────────────────

class AlarmLevel(IntEnum):
    ADVISORY = 1  # cyan  — awareness required
    CAUTION  = 2  # amber — operator action expected
    WARNING  = 3  # red   — immediate action required
    TRIP     = 4  # white on red, flashing — automatic protection would actuate


_LABEL = {
    AlarmLevel.ADVISORY: "ADVISORY",
    AlarmLevel.CAUTION:  "CAUTION",
    AlarmLevel.WARNING:  "WARNING",
    AlarmLevel.TRIP:     "TRIP",
}
_COLOR_FG = {
    AlarmLevel.ADVISORY: "#4fd1ed",
    AlarmLevel.CAUTION:  "#f3a033",
    AlarmLevel.WARNING:  "#e74c3c",
    AlarmLevel.TRIP:     "#ffffff",
}
_COLOR_BG = {
    AlarmLevel.ADVISORY: "rgba(79,209,237,0.10)",
    AlarmLevel.CAUTION:  "rgba(243,160,51,0.12)",
    AlarmLevel.WARNING:  "rgba(231,76,60,0.15)",
    AlarmLevel.TRIP:     "rgba(231,76,60,0.55)",
}
_ICON = {
    AlarmLevel.ADVISORY: "ℹ",
    AlarmLevel.CAUTION:  "⚠",
    AlarmLevel.WARNING:  "⛔",
    AlarmLevel.TRIP:     "🚨",
}

# Audio frequencies for each level (Hz, duration_s, waveform)
_AUDIO = {
    AlarmLevel.ADVISORY: (880,  0.15, "sine",     0.25),
    AlarmLevel.CAUTION:  (660,  0.30, "triangle", 0.35),
    AlarmLevel.WARNING:  (440,  0.50, "sawtooth", 0.45),
    AlarmLevel.TRIP:     (330,  1.00, "square",   0.60),
}


# ─────────────────────────────────────────────────────────────────────────────
# Alarm Record
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class AlarmRecord:
    alarm_id:     str
    display_name: str
    value:        float
    limit:        float
    unit:         str
    level:        AlarmLevel
    first_seen:   float = field(default_factory=time.time)
    last_seen:    float = field(default_factory=time.time)
    acknowledged: bool = False
    group:        str | None = None
    action:       str = ""

    def age_str(self) -> str:
        elapsed = time.time() - self.first_seen
        if elapsed < 60:
            return f"{int(elapsed)}s"
        if elapsed < 3600:
            return f"{int(elapsed / 60)}m"
        return f"{int(elapsed / 3600)}h"


# ─────────────────────────────────────────────────────────────────────────────
# Threshold Definitions
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class _ThresholdDef:
    param_id:     str
    display_name: str
    unit:         str
    direction:    str   # "above" | "below"
    advisory:     float | None
    caution:      float | None
    warning:      float | None
    trip:         float | None
    action:       str
    group:        str | None = None


_DEFS: list[_ThresholdDef] = [
    # ── Neutronics ──────────────────────────────────────────────────────────
    _ThresholdDef(
        "keff", "k-effective", "Δk", "above",
        advisory=None, caution=1.002, warning=1.003, trip=K_EFF_TRIP,
        action="Insert control rods. Increase boron. Verify SCRAM readiness.",
        group="NEUTRONICS EXCURSION",
    ),
    _ThresholdDef(
        "sdm", "Shutdown Margin", "pcm", "below",
        advisory=None, caution=float(SDM_WARNING_PCM), warning=1100.0,
        trip=float(SHUTDOWN_MARGIN_MIN_PCM),
        action="Do not withdraw rods. Verify boron. Notify Shift Supervisor.",
    ),
    _ThresholdDef(
        "xe_pcm", "Xenon Reactivity", "pcm", "above",
        advisory=2800.0, caution=3200.0, warning=None, trip=None,
        action="Monitor boron adequacy for Xe peak suppression. Do not exceed boron limit.",
    ),
    # ── Thermal hydraulics ──────────────────────────────────────────────────
    _ThresholdDef(
        "dnbr", "DNBR", "—", "below",
        advisory=None, caution=1.50, warning=1.40, trip=float(DNBR_LIMIT),
        action="Reduce power or increase coolant flow. Verify subchannel conditions.",
        group="THERMAL HYDRAULIC DEGRADATION",
    ),
    _ThresholdDef(
        "t_fuel", "Fuel Centerline T", "°C", "above",
        advisory=None, caution=1600.0, warning=1700.0, trip=1800.0,
        action="Reduce power immediately. Verify coolant flow. Melt onset at 2840°C.",
    ),
    _ThresholdDef(
        "delta_T_core", "Core ΔT", "°C", "above",
        advisory=45.0, caution=50.0, warning=60.0, trip=None,
        action="Verify coolant mass flow. Check for flow blockage or stuck valve.",
        group="THERMAL HYDRAULIC DEGRADATION",
    ),
    # ── Pressure ────────────────────────────────────────────────────────────
    _ThresholdDef(
        "press_hi", "Primary Pressure (Hi)", "psia", "above",
        advisory=None, caution=2300.0, warning=2350.0, trip=2385.0,
        action="Actuate pressurizer spray. Verify PORV/safety valve not stuck open.",
        group="THERMAL HYDRAULIC DEGRADATION",
    ),
    _ThresholdDef(
        "press_lo", "Primary Pressure (Lo)", "psia", "below",
        advisory=None, caution=2150.0, warning=2100.0, trip=1800.0,
        action="Actuate pressurizer heaters. Verify RCS inventory. Initiate ECCS if < 1800 psia.",
        group="THERMAL HYDRAULIC DEGRADATION",
    ),
    # ── Fuel ────────────────────────────────────────────────────────────────
    _ThresholdDef(
        "cycle_bu_pct", "Cycle Burnup", "% of target", "above",
        advisory=95.0, caution=98.0, warning=100.0, trip=None,
        action="Schedule refueling outage. Verify boron concentration trend to EOC.",
    ),
    _ThresholdDef(
        "peak_bu_pct", "Peak Assembly Burnup", "% of limit", "above",
        advisory=90.0, caution=95.0, warning=100.0, trip=None,
        action="Notify fuel management. Initiate early reload planning.",
    ),
    # ── Aging ───────────────────────────────────────────────────────────────
    _ThresholdDef(
        "delta_DBTT", "RPV Embrittlement ΔDBTT", "°C", "above",
        advisory=None, caution=80.0, warning=100.0, trip=None,
        action="Review Appendix G P-T curve limits. Consider flux reduction program.",
    ),
    _ThresholdDef(
        "oxide_um", "Cladding Oxide δ_ox", "μm", "above",
        advisory=None, caution=80.0, warning=90.0, trip=float(DELTA_OX_LIMIT),
        action="Flag assembly for early discharge. Notify fuel performance group.",
    ),
]

_DEF_MAP: dict[str, _ThresholdDef] = {d.param_id: d for d in _DEFS}

# Alarms that together indicate THERMAL HYDRAULIC DEGRADATION
_THD_CORRELATION_IDS = frozenset({"dnbr", "press_lo", "delta_T_core"})

# Number of rods in core (17×17 PWR, 193 assemblies, 264 rods/assembly)
_N_RODS_TOTAL = FUEL_ASSEMBLIES * 264


# ─────────────────────────────────────────────────────────────────────────────
# Parameter extraction
# ─────────────────────────────────────────────────────────────────────────────

def _q_linear_kW_m(power_frac: float) -> float:
    """Average rod linear heat rate from core power fraction [kW/m]."""
    from config import P_RATED_TH
    p_w = P_RATED_TH * max(power_frac, 0.0)
    return p_w / (_N_RODS_TOTAL * ACTIVE_FUEL_HEIGHT_M) / 1000.0


def extract_params(
    snap: dict[str, Any] | None,
    short_sol: Any | None,
    short_comps: dict[str, Any] | None,
    flow_frac: float = 1.0,
    mock_override: dict[str, float] | None = None,
) -> dict[str, float | None]:
    """
    Extract all monitored parameter values from current simulation state.

    Returns dict mapping param_id -> float value (or None if unavailable).
    mock_override is used only by Force Alarm Test.
    """
    from physics.reactivity import shutdown_margin_pcm
    from physics.thermal_hydraulics import dnbr as compute_dnbr, fuel_centerline_temp

    params: dict[str, float | None] = {k: None for k in _DEF_MAP}

    # ── From baseline snapshot ────────────────────────────────────────────
    if snap:
        bu = snap.get("BU", 0.0)
        params["cycle_bu_pct"] = bu / BU_EOC_CALIBRATED * 100.0 if BU_EOC_CALIBRATED > 0 else None
        params["peak_bu_pct"]  = bu / BU_EOC * 100.0 if BU_EOC > 0 else None
        params["delta_DBTT"]   = snap.get("delta_DBTT")

        # Oxide: look up from baseline array if available
        baseline = st.session_state.get("baseline_pwr")
        if baseline and "delta_ox_um" in baseline and "t_years" in baseline:
            import numpy as np
            t_q = float(snap.get("t_years", 0.0))
            params["oxide_um"] = float(
                np.interp(t_q, baseline["t_years"], baseline["delta_ox_um"])
            )

        # SDM — computed at cold shutdown conditions (NRC SRP 4.1).
        # Use Xe=0, Sm=0 (conservative: less poison → lower SDM bound).
        b_ppm = snap.get("B", 1200.0)
        bu_mwdtu = snap.get("BU", 0.0)
        try:
            from config import T_FUEL_REF, T_MOD_REF
            sdm_result = shutdown_margin_pcm(
                T_fuel_C=float(T_FUEL_REF),
                T_mod_C=float(T_MOD_REF),
                void_fraction=0.0,
                B_ppm=float(b_ppm),
                Xe=0.0,
                Sm=0.0,
                burnup_MWdtU=float(bu_mwdtu),
            )
            params["sdm"] = sdm_result.sdm_pcm
        except Exception:
            params["sdm"] = None

    # ── From short-scale transient solution ───────────────────────────────
    if short_sol is not None and short_sol.y.shape[1] > 0:
        n_frac     = float(short_sol.y[IDX_N, -1])
        t_fuel_C   = float(short_sol.y[IDX_TFUEL, -1])
        t_cool_C   = float(short_sol.y[IDX_TCOOL, -1])

        params["t_fuel"]      = t_fuel_C
        params["delta_T_core"] = t_cool_C - T_INLET

        # k-eff from total reactivity
        if short_comps:
            rho_total = float(short_comps.get("total", [0.0])[-1]
                              if hasattr(short_comps.get("total"), "__len__")
                              else short_comps.get("total", 0.0))
            params["keff"] = 1.0 / (1.0 - rho_total) if abs(rho_total) < 0.99 else 1.0
            xe_arr = short_comps.get("xenon", [0.0])
            xe_val = float(xe_arr[-1] if hasattr(xe_arr, "__len__") else xe_arr)
            params["xe_pcm"] = abs(pcm(xe_val))

        # DNBR — uses same approximation as timescale_context.py
        try:
            q_lin   = _q_linear_kW_m(n_frac)
            g_kg    = MDOT_RATED * flow_frac / (0.094 * FUEL_ASSEMBLIES)
            t_mid   = T_INLET + (t_cool_C - T_INLET) * 0.5
            h_local = (CP_COOLANT / 1000.0) * t_mid
            dnbr_res = compute_dnbr(q_lin, PRIMARY_PRESSURE_PSIA, g_kg, h_local, flow_frac=flow_frac)
            params["dnbr"] = dnbr_res.value if math.isfinite(dnbr_res.value) else 99.9
        except Exception:
            params["dnbr"] = None

    # ── Pressure: constant in this model; no dynamic primary pressure ODE ─
    params["press_hi"] = PRIMARY_PRESSURE_PSIA
    params["press_lo"] = PRIMARY_PRESSURE_PSIA

    # ── Live DNBR fallback when no transient solution is available ─────────
    # render_temperature_stack() (ui/plant_state_panel.py) stores the slider-
    # derived DNBR here so alarm evaluation reflects the current power/flow
    # settings even before a simulation has been run.  This avoids creating a
    # parallel alarm system — the value flows through the existing DNBR TRIP path.
    if params.get("dnbr") is None:
        live_dnbr = st.session_state.get("live_dnbr")
        if live_dnbr is not None:
            params["dnbr"] = float(live_dnbr)

    # Apply Force Alarm Test overrides last
    if mock_override:
        params.update(mock_override)

    return params


# ─────────────────────────────────────────────────────────────────────────────
# Alarm evaluation
# ─────────────────────────────────────────────────────────────────────────────

def _eval_level(val: float | None, defn: _ThresholdDef) -> AlarmLevel | None:
    """Return the highest triggered AlarmLevel for this parameter, or None."""
    if val is None:
        return None
    d = defn.direction
    thresholds = [
        (defn.trip,     AlarmLevel.TRIP),
        (defn.warning,  AlarmLevel.WARNING),
        (defn.caution,  AlarmLevel.CAUTION),
        (defn.advisory, AlarmLevel.ADVISORY),
    ]
    for thresh, level in thresholds:
        if thresh is None:
            continue
        if d == "above" and val >= thresh:
            return level
        if d == "below" and val <= thresh:
            return level
    return None


def _limit_for_level(level: AlarmLevel, defn: _ThresholdDef) -> float:
    """Return the threshold value that triggered this alarm level."""
    attr = {
        AlarmLevel.ADVISORY: defn.advisory,
        AlarmLevel.CAUTION:  defn.caution,
        AlarmLevel.WARNING:  defn.warning,
        AlarmLevel.TRIP:     defn.trip,
    }
    return attr[level] or 0.0


def evaluate_alarms(params: dict[str, float | None]) -> list[AlarmRecord]:
    """Evaluate all monitored parameters and return list of active AlarmRecords."""
    records: list[AlarmRecord] = []
    for defn in _DEFS:
        val = params.get(defn.param_id)
        level = _eval_level(val, defn)
        if level is None:
            continue
        records.append(AlarmRecord(
            alarm_id=defn.param_id,
            display_name=defn.display_name,
            value=float(val),
            limit=_limit_for_level(level, defn),
            unit=defn.unit,
            level=level,
            group=defn.group,
            action=defn.action,
        ))
    return records


def _apply_correlations(alarms: list[AlarmRecord]) -> list[AlarmRecord]:
    """
    Group correlated alarms into a single compound alarm where applicable.

    THERMAL HYDRAULIC DEGRADATION: if DNBR low + pressure low + high core ΔT
    are all active, replace them with one compound group alarm at the highest severity.
    """
    active_ids = {a.alarm_id for a in alarms}
    thd_present = _THD_CORRELATION_IDS & active_ids

    if len(thd_present) < 2:
        return alarms

    # Build correlated group alarm from the involved alarms
    thd_alarms = [a for a in alarms if a.alarm_id in thd_present]
    top_level  = max(a.level for a in thd_alarms)
    earliest   = min(a.first_seen for a in thd_alarms)

    group_alarm = AlarmRecord(
        alarm_id="thd_group",
        display_name="THERMAL HYDRAULIC DEGRADATION",
        value=float(len(thd_present)),
        limit=0.0,
        unit="correlated params",
        level=top_level,
        first_seen=earliest,
        last_seen=time.time(),
        group="THERMAL HYDRAULIC DEGRADATION",
        action=(
            "Simultaneous degradation: DNBR margin, coolant ΔT, and/or pressure anomaly. "
            "Reduce power, verify primary inventory, check RCP status. Notify Shift Supervisor."
        ),
    )

    # Return non-THD alarms + group alarm
    rest = [a for a in alarms if a.alarm_id not in thd_present]
    return rest + [group_alarm]


# ─────────────────────────────────────────────────────────────────────────────
# Session state management
# ─────────────────────────────────────────────────────────────────────────────

def _init_alarm_state() -> None:
    if "alarm_active" not in st.session_state:
        st.session_state["alarm_active"] = {}
    if "alarm_history" not in st.session_state:
        st.session_state["alarm_history"] = []
    if "alarm_acknowledged" not in st.session_state:
        st.session_state["alarm_acknowledged"] = set()
    if "alarm_muted" not in st.session_state:
        st.session_state["alarm_muted"] = False
    if "alarm_panel_expanded" not in st.session_state:
        st.session_state["alarm_panel_expanded"] = True
    if "alarm_audio_seen" not in st.session_state:
        st.session_state["alarm_audio_seen"] = set()
    if "alarm_test_level" not in st.session_state:
        st.session_state["alarm_test_level"] = 0


def _update_state(new_alarms: list[AlarmRecord]) -> None:
    """Merge new evaluation results into alarm_active, move cleared alarms to history."""
    active: dict[str, AlarmRecord] = st.session_state["alarm_active"]
    history: list[dict] = st.session_state["alarm_history"]
    acked: set[str] = st.session_state["alarm_acknowledged"]

    new_map = {a.alarm_id: a for a in new_alarms}

    # Move cleared alarms to history
    cleared = [aid for aid in active if aid not in new_map]
    for aid in cleared:
        rec = active.pop(aid)
        history.insert(0, {
            "name": rec.display_name,
            "level": rec.level.name,
            "value": rec.value,
            "unit": rec.unit,
            "cleared_at": time.strftime("%H:%M:%S"),
            "duration": rec.age_str(),
        })

    # Cap history at 20 entries
    st.session_state["alarm_history"] = history[:20]

    # Update or add active alarms; preserve first_seen and acknowledged state
    for aid, rec in new_map.items():
        if aid in active:
            rec.first_seen   = active[aid].first_seen
            rec.acknowledged = active[aid].acknowledged or (aid in acked)
        else:
            acked.discard(aid)  # new alarm clears previous acknowledgement
        active[aid] = rec

    st.session_state["alarm_active"] = active


def _play_new_alarm_audio(new_alarms: list[AlarmRecord]) -> None:
    """Play audio tone for newly triggered alarms not yet heard."""
    if st.session_state.get("alarm_muted"):
        return
    seen: set = st.session_state["alarm_audio_seen"]
    new_ids = {a.alarm_id for a in new_alarms}
    novel = new_ids - seen

    if not novel:
        return

    # Play tone for highest severity new alarm via Web Audio API (iframe container)
    highest = max((a for a in new_alarms if a.alarm_id in novel), key=lambda a: a.level)
    freq, dur, wave, vol = _AUDIO[highest.level]
    js = f"""<!DOCTYPE html><html><body><script>
(function() {{
  try {{
    var ctx = new (window.AudioContext || window.webkitAudioContext)();
    var osc = ctx.createOscillator();
    var gain = ctx.createGain();
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.type = '{wave}';
    osc.frequency.value = {freq};
    gain.gain.setValueAtTime({vol}, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + {dur});
    osc.start(ctx.currentTime);
    osc.stop(ctx.currentTime + {dur});
  }} catch(e) {{}}
}})();
</script></body></html>"""
    try:
        _stcv1.html(js, height=0)
    except Exception:
        pass  # audio is optional; degrade gracefully if API changes
    st.session_state["alarm_audio_seen"] = seen | new_ids


# ─────────────────────────────────────────────────────────────────────────────
# Force Alarm Test mock overrides
# ─────────────────────────────────────────────────────────────────────────────

_TEST_OVERRIDES: dict[int, dict[str, float]] = {
    1: {  # ADVISORY
        "xe_pcm": 2900.0,
        "cycle_bu_pct": 96.0,
        "peak_bu_pct": 91.0,
        "delta_T_core": 46.0,
    },
    2: {  # CAUTION
        "keff": 1.0025,
        "sdm": 1250.0,
        "xe_pcm": 3300.0,
        "dnbr": 1.48,
        "press_hi": 2310.0,
        "cycle_bu_pct": 98.5,
        "delta_DBTT": 85.0,
        "oxide_um": 82.0,
    },
    3: {  # WARNING
        "keff": 1.0033,
        "sdm": 1080.0,
        "dnbr": 1.38,
        "t_fuel": 1720.0,
        "delta_T_core": 62.0,
        "press_hi": 2360.0,
        "press_lo": 2090.0,
        "cycle_bu_pct": 101.0,
        "delta_DBTT": 105.0,
        "oxide_um": 92.0,
    },
    4: {  # TRIP
        "keff": 1.006,
        "sdm": 980.0,
        "dnbr": 1.28,
        "t_fuel": 1810.0,
        "press_hi": 2390.0,
        "press_lo": 1780.0,
        "oxide_um": 101.0,
    },
}


# ─────────────────────────────────────────────────────────────────────────────
# CSS
# ─────────────────────────────────────────────────────────────────────────────

_ALARM_CSS = """
<style>
/* ── Fixed badge (top-right overlay) ─────────────────────────────────────── */
.al-badge-fixed {
    position: fixed;
    top: 62px;
    right: 18px;
    z-index: 9900;
    display: flex;
    gap: 6px;
    pointer-events: none;
}
.al-badge-pill {
    padding: 3px 8px;
    border-radius: 12px;
    font-family: 'Rajdhani', monospace;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.06em;
    border: 1px solid;
    white-space: nowrap;
    pointer-events: none;
}
.al-badge-adv  { color: #4fd1ed; border-color: #4fd1ed; background: rgba(79,209,237,0.12); }
.al-badge-caut { color: #f3a033; border-color: #f3a033; background: rgba(243,160,51,0.12); }
.al-badge-warn { color: #e74c3c; border-color: #e74c3c; background: rgba(231,76,60,0.15); }
.al-badge-trip {
    color: #fff;
    border-color: #e74c3c;
    background: #e74c3c;
    animation: al-trip-flash 0.7s ease-in-out infinite;
}
@keyframes al-trip-flash {
    0%, 100% { opacity: 1.0; }
    50%       { opacity: 0.35; }
}

/* ── Alarm rows ─────────────────────────────────────────────────────────── */
.al-row {
    border-radius: 6px;
    padding: 6px 10px;
    margin-bottom: 4px;
    border-left: 3px solid;
    display: grid;
    grid-template-columns: 18px 1fr auto;
    gap: 6px;
    align-items: center;
}
.al-row-adv  { border-color: #4fd1ed; background: rgba(79,209,237,0.08); }
.al-row-caut { border-color: #f3a033; background: rgba(243,160,51,0.09); }
.al-row-warn { border-color: #e74c3c; background: rgba(231,76,60,0.12); }
.al-row-trip {
    border-color: #e74c3c;
    background: rgba(231,76,60,0.40);
    animation: al-row-trip-pulse 1.4s ease-in-out infinite;
}
@keyframes al-row-trip-pulse {
    0%, 100% { background: rgba(231,76,60,0.40); }
    50%       { background: rgba(231,76,60,0.60); }
}

.al-icon { font-size: 0.9rem; text-align: center; }
.al-body { overflow: hidden; }
.al-name {
    font-family: 'Rajdhani', sans-serif;
    font-size: 0.8rem;
    font-weight: 700;
    letter-spacing: 0.05em;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}
.al-detail {
    font-size: 0.67rem;
    color: #7a8fa6;
    margin-top: 1px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}
.al-value-col {
    text-align: right;
    min-width: 70px;
}
.al-value {
    font-family: 'Rajdhani', monospace;
    font-size: 0.85rem;
    font-weight: 700;
}
.al-age {
    font-size: 0.62rem;
    color: #7a8fa6;
    display: block;
}

/* ── Acknowledged style ────────────────────────────────────────────────── */
.al-acked { opacity: 0.55; }
.al-acked .al-row-trip { animation: none !important; }

/* ── Tooltip ───────────────────────────────────────────────────────────── */
.al-action {
    font-size: 0.67rem;
    color: #a8bccf;
    margin-top: 2px;
    line-height: 1.3;
}

/* ── History rows ───────────────────────────────────────────────────────── */
.al-hist-row {
    display: flex;
    justify-content: space-between;
    padding: 3px 6px;
    font-size: 0.68rem;
    border-bottom: 1px solid #1e2a38;
    color: #7a8fa6;
}
.al-hist-name { color: #a8bccf; font-weight: 600; }
.al-hist-time { color: #4e6070; }
</style>
"""


def _inject_alarm_css() -> None:
    if st.session_state.get("_alarm_css_injected"):
        return
    st.markdown(_ALARM_CSS, unsafe_allow_html=True)
    st.session_state["_alarm_css_injected"] = True


# ─────────────────────────────────────────────────────────────────────────────
# HTML builders
# ─────────────────────────────────────────────────────────────────────────────

def _level_css(level: AlarmLevel) -> str:
    return {
        AlarmLevel.ADVISORY: "adv",
        AlarmLevel.CAUTION:  "caut",
        AlarmLevel.WARNING:  "warn",
        AlarmLevel.TRIP:     "trip",
    }[level]


def _badge_html(active: dict[str, AlarmRecord]) -> str:
    """Build the fixed-position badge pills HTML."""
    if not active:
        return ""
    counts: dict[AlarmLevel, int] = {}
    for r in active.values():
        counts[r.level] = counts.get(r.level, 0) + 1

    pills = []
    for level in sorted(counts, reverse=True):
        n = counts[level]
        css = _level_css(level)
        label = _LABEL[level]
        pills.append(
            f'<span class="al-badge-pill al-badge-{css}">'
            f'{n} {label}</span>'
        )
    return (
        '<div class="al-badge-fixed">'
        + "".join(pills)
        + "</div>"
    )


def _alarm_row_html(rec: AlarmRecord, show_action: bool = True) -> str:
    css   = _level_css(rec.level)
    acked = " al-acked" if rec.acknowledged else ""
    icon  = _ICON[rec.level]
    val_str = f"{rec.value:.3g}" if abs(rec.value) < 1000 else f"{rec.value:,.0f}"
    action_html = (
        f'<div class="al-action">→ {rec.action}</div>'
        if show_action and rec.action else ""
    )
    group_tag = (
        f'<span style="color:#7a8fa6;font-size:0.6rem;margin-left:4px;">'
        f'[{rec.group}]</span>'
        if rec.group else ""
    )
    return (
        f'<div class="al-row al-row-{css}{acked}">'
        f'  <span class="al-icon">{icon}</span>'
        f'  <div class="al-body">'
        f'    <div class="al-name">'
        f'      <span style="color:{_COLOR_FG[rec.level]}">'
        f'        {_LABEL[rec.level]}</span> · {rec.display_name}{group_tag}'
        f'    </div>'
        f'    <div class="al-detail">Value: {val_str} {rec.unit} '
        f'| Limit: {rec.limit:.3g} {rec.unit}</div>'
        f'    {action_html}'
        f'  </div>'
        f'  <div class="al-value-col">'
        f'    <span class="al-value" style="color:{_COLOR_FG[rec.level]}">'
        f'      {val_str}</span>'
        f'    <span class="al-age">{rec.age_str()} ago</span>'
        f'  </div>'
        f'</div>'
    )


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def render_alarm_panel(
    snap: dict | None = None,
    short_sol: Any | None = None,
    short_comps: dict | None = None,
    flow_frac: float = 1.0,
) -> None:
    """
    Evaluate all plant parameters and render the alarm panel.

    Call once per dashboard render, after the header and before the main content.
    The panel shows a fixed badge overlay (always visible) and a collapsible
    full alarm list.

    Args:
        snap:        baseline snapshot from interpolate_baseline (may be None)
        short_sol:   scipy ODE solution from run_pwr_short (may be None)
        short_comps: reactivity components dict (may be None)
        flow_frac:   coolant flow as fraction of rated [dimensionless]
    """
    _init_alarm_state()
    _inject_alarm_css()

    # ── Test mode override ─────────────────────────────────────────────────
    test_level = st.session_state.get("alarm_test_level", 0)
    mock_override = _TEST_OVERRIDES.get(test_level) if test_level > 0 else None

    # ── Evaluate ────────────────────────────────────────────────────────────
    params = extract_params(snap, short_sol, short_comps, flow_frac, mock_override)
    raw_alarms = evaluate_alarms(params)
    alarms = _apply_correlations(raw_alarms)

    # Preserve timestamps and acknowledged flags from previous render
    existing = st.session_state["alarm_active"]
    for a in alarms:
        if a.alarm_id in existing:
            a.first_seen   = existing[a.alarm_id].first_seen
            a.acknowledged = existing[a.alarm_id].acknowledged

    _update_state(alarms)
    _play_new_alarm_audio(alarms)

    active = st.session_state["alarm_active"]
    history = st.session_state["alarm_history"]

    # ── Fixed badge overlay ─────────────────────────────────────────────────
    st.markdown(_badge_html(active), unsafe_allow_html=True)

    # ── Collapsible alarm panel ─────────────────────────────────────────────
    n_active = len(active)
    n_unacked = sum(1 for r in active.values() if not r.acknowledged)

    # Build a compact badge summary for the expander label
    if n_active == 0:
        panel_label = "🟢 PLANT ALARMS — All Normal"
    else:
        worst = max(active.values(), key=lambda r: r.level)
        panel_label = (
            f"{_ICON[worst.level]} PLANT ALARMS "
            f"— {n_active} Active"
            + (f" ({n_unacked} unack'd)" if n_unacked > 0 else "")
        )

    expanded = st.session_state.get("alarm_panel_expanded", True)

    with st.expander(panel_label, expanded=expanded):
        st.session_state["alarm_panel_expanded"] = True  # stays open once touched

        # ── Top controls row ───────────────────────────────────────────────
        ctrl1, ctrl2, ctrl3, ctrl4 = st.columns([2, 2, 2, 2])
        with ctrl1:
            muted = st.session_state["alarm_muted"]
            if st.button(
                "🔇 Muted" if muted else "🔔 Sound On",
                key="alarm_mute_btn",
                use_container_width=True,
            ):
                st.session_state["alarm_muted"] = not muted
                st.rerun()
        with ctrl2:
            if st.button("✓ ACK All", key="alarm_ack_all", use_container_width=True):
                for aid in active:
                    active[aid].acknowledged = True
                st.session_state["alarm_acknowledged"] = set(active.keys())
                st.rerun()
        with ctrl3:
            test_labels = ["▶ Alarm Test OFF", "ADV Test", "CAUT Test", "WARN Test", "TRIP Test"]
            cur = st.session_state["alarm_test_level"]
            next_level = (cur + 1) % 5
            if st.button(
                f"🧪 {test_labels[next_level]}",
                key="alarm_test_btn",
                use_container_width=True,
                help="Cycles through: OFF → ADVISORY → CAUTION → WARNING → TRIP → OFF",
            ):
                st.session_state["alarm_test_level"] = next_level
                st.session_state["alarm_audio_seen"] = set()  # reset so audio plays
                st.rerun()
        with ctrl4:
            if test_level > 0:
                st.markdown(
                    f'<div style="color:#f3a033;font-size:0.75rem;padding-top:8px;">'
                    f'🧪 TEST MODE: {test_labels[test_level]}</div>',
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    f'<div style="color:#3dd68c;font-size:0.75rem;padding-top:8px;">'
                    f'● Live monitoring</div>',
                    unsafe_allow_html=True,
                )

        # ── Active alarms list ─────────────────────────────────────────────
        if not active:
            st.markdown(
                '<div style="color:#3dd68c;font-size:0.85rem;padding:8px 0;">'
                '✓ All monitored parameters within normal bounds.</div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<div style="font-size:0.7rem;color:#7a8fa6;margin-bottom:4px;">'
                'Sorted by severity — Acknowledge silences visual flash, '
                'alarm remains active until parameter returns to normal.</div>',
                unsafe_allow_html=True,
            )

            # Sort: TRIP → WARNING → CAUTION → ADVISORY; unacked first
            sorted_alarms = sorted(
                active.values(),
                key=lambda a: (-a.level, a.acknowledged),
            )

            for rec in sorted_alarms:
                col_alarm, col_ack = st.columns([9, 1])
                with col_alarm:
                    st.markdown(_alarm_row_html(rec), unsafe_allow_html=True)
                with col_ack:
                    if not rec.acknowledged:
                        if st.button(
                            "ACK",
                            key=f"ack_{rec.alarm_id}_{int(rec.first_seen)}",
                            use_container_width=True,
                            help=f"Acknowledge {rec.display_name} alarm",
                        ):
                            active[rec.alarm_id].acknowledged = True
                            st.session_state["alarm_acknowledged"].add(rec.alarm_id)
                            st.rerun()
                    else:
                        st.markdown(
                            '<div style="color:#3dd68c;font-size:0.7rem;text-align:center;'
                            'padding-top:6px;">✓</div>',
                            unsafe_allow_html=True,
                        )

        # ── History log ────────────────────────────────────────────────────
        if history:
            st.markdown(
                '<div style="margin-top:12px;font-size:0.65rem;color:#7a8fa6;'
                'text-transform:uppercase;letter-spacing:0.08em;margin-bottom:4px;">'
                'Alarm History (last 20)</div>',
                unsafe_allow_html=True,
            )
            rows = []
            for h in history:
                level_color = {
                    "ADVISORY": "#4fd1ed",
                    "CAUTION":  "#f3a033",
                    "WARNING":  "#e74c3c",
                    "TRIP":     "#e74c3c",
                }.get(h["level"], "#7a8fa6")
                rows.append(
                    f'<div class="al-hist-row">'
                    f'  <span class="al-hist-name" style="color:{level_color}">'
                    f'    {h["level"][:4]} · {h["name"]}</span>'
                    f'  <span>{h["value"]:.3g} {h["unit"]}</span>'
                    f'  <span class="al-hist-time">cleared {h["cleared_at"]} '
                    f'(active {h["duration"]})</span>'
                    f'</div>'
                )
            st.markdown(
                '<div style="border:1px solid #1e2a38;border-radius:4px;'
                'overflow:hidden;max-height:160px;overflow-y:auto;">'
                + "".join(rows)
                + "</div>",
                unsafe_allow_html=True,
            )
