# scenarios/library.py — Named PWR transient scenarios.
#
# Each Scenario bundles initial-condition presets and zero-argument factories
# that produce time-varying driver callables for run_pwr_short.
#
# Driver conventions (match solvers/short_scale.py):
#   build_rho_ext()   -> callable t [s] -> rho_ext [dk/k]
#   build_flow_frac() -> callable t [s] -> flow fraction of MDOT_RATED [dimensionless]
#   build_boron()     -> callable t [s] -> boron concentration [ppm]
#
# All magnitudes come from config.py; no literals for physics quantities.
# No Streamlit imports anywhere in this file.

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

from config import (
    B_BOC,
    BETA_TOTAL,
    BORON_DILUTION_FLOOR_PPM,
    BORON_DILUTION_RATE_PPM_PER_S,
    BORON_EVENT_TIME_S,
    LOFA_EVENT_TIME_S,
    LOFA_FLOW_TAU_S,
    LOFA_NATCIRC_FRAC,
    P_RATED_TH,
    REA_EJECT_TIME_S,
    REA_EVENT_TIME_S,
    REA_WORTH_PCM,
    SBO_HEATSINK_DERATE_FRAC,
    SBO_HEATUP_ENABLED,
    SBO_SG_DRYOUT_TAU_S,
    SCRAM_DROP_TIME_S,
    SCRAM_TRIP_TIME_S,
    SCRAM_WORTH_PCM,
    SBO_DURATION_S,
    SBO_EVENT_TIME_S,
)
from models.pwr.thermal import decay_heat_power


# ── Shape primitives ───────────────────────────────────────────────────────────

def _smootherstep(x: float) -> float:
    """
    Ken Perlin's improved smoothstep (C2-continuous) on [0, 1].

    f(x) = 6x^5 − 15x^4 + 10x^3
    f(0)=0, f(1)=1; first and second derivatives are zero at both endpoints.
    Input is clamped to [0, 1] so the function is well-defined for all t.
    """
    x = max(0.0, min(1.0, x))
    return x * x * x * (x * (x * 6.0 - 15.0) + 10.0)


# ── Physical shape functions (pure, no config imports) ─────────────────────────

def _scram_ramp(t: float, t_trip: float, t_drop: float, worth_dk_k: float) -> float:
    """
    SCRAM / SBO rod-insertion reactivity profile. [dk/k]

    Ramps from 0 to worth_dk_k over t_drop seconds (smootherstep), then holds.
    worth_dk_k is negative (rods insert negative reactivity).
    """
    if t < t_trip:
        return 0.0
    return worth_dk_k * _smootherstep((t - t_trip) / t_drop)


def _rea_ramp(t: float, t_event: float, t_eject: float, worth_dk_k: float) -> float:
    """
    Rod ejection reactivity profile. [dk/k]

    Ramps from 0 to worth_dk_k over t_eject seconds (smootherstep), then holds.
    worth_dk_k is positive (ejected rod adds positive reactivity).
    Doppler — not this function — provides the subsequent turnaround.
    """
    if t < t_event:
        return 0.0
    return worth_dk_k * _smootherstep((t - t_event) / t_eject)


def _lofa_coastdown(t: float, t_event: float, tau: float, f_nc: float) -> float:
    """
    Pump coast-down flow fraction. [dimensionless]

    flow_frac(t) = f_nc + (1 − f_nc) · exp(−(t − t_event) / tau)

    Returns 1.0 before the event and asymptotes to f_nc (natural-circulation
    fraction) for t >> t_event.
    """
    if t < t_event:
        return 1.0
    return f_nc + (1.0 - f_nc) * math.exp(-(t - t_event) / tau)


def _boron_drain(
    t: float,
    t_event: float,
    b0_ppm: float,
    rate_ppm_s: float,
    floor_ppm: float,
) -> float:
    """
    Linear boron dilution with concentration floor. [ppm]

    boron(t) = max(floor_ppm, B0 − rate · max(0, t − t_event))

    Returns B0 before the event; decreases linearly at rate_ppm_s after.
    """
    if t < t_event:
        return b0_ppm
    return max(floor_ppm, b0_ppm - rate_ppm_s * (t - t_event))


def _make_decay_heat_func(t_trip_s: float, P0_W: float) -> Callable[[float], float]:
    """
    Return a callable t→P_decay [W] using the project 3-term finite-irradiation correlation.

    Before the trip the function returns 0; after the trip it delegates to
    ``models.pwr.thermal.decay_heat_power`` → finite-irradiation
    ``physics.thermal_hydraulics.decay_heat_fraction`` (R2.1 single model; t_op = 1 yr;
    floored at ~8.36% for 0 < t − t_trip ≤ 1 s).

    Args:
        t_trip_s: simulation time at which the reactor trip occurs [s]
        P0_W:     pre-trip thermal power [W]
    """
    def _f(t: float) -> float:
        t_since = t - t_trip_s
        if t_since <= 0.0:
            return 0.0
        return decay_heat_power(t_since, P0_W)
    return _f


# ── Dataclass ──────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Scenario:
    """
    A named PWR transient scenario.

    Fields
    ------
    name          : machine-readable key (matches SCENARIOS dict key)
    description   : one-sentence operator-facing description
    presets       : initial-condition dict — keys: power_pct [%], rod_worth_pcm [pcm],
                    boron_ppm [ppm], flow_pct [%]
    duration_s    : recommended simulation window [s]
    expected      : one-line expected-behaviour caption for the plot
    build_rho_ext : zero-arg factory → callable t→rho_ext [dk/k]; None if not driven
    build_flow_frac: zero-arg factory → callable t→flow fraction; None if not driven
    build_boron   : zero-arg factory → callable t→boron [ppm]; None if not driven

    Each build_* call returns a fresh closure — safe to run concurrently.

    t_event_s: simulation time of the main transient event [s].  Used by the
    scenario runner to add a fine t_eval window around the event so that fast
    transients (e.g. the REA power peak at t+~100 ms) are fully resolved in
    the output arrays.  Defaults to 0.0 (event at simulation start).
    """
    name: str
    label: str
    description: str
    presets: dict
    duration_s: float
    expected: str
    build_rho_ext: Callable[[], Callable[[float], float]] | None
    build_flow_frac: Callable[[], Callable[[float], float]] | None
    build_boron: Callable[[], Callable[[float], float]] | None
    build_decay_heat: Callable[[], Callable[[float], float]] | None
    build_heatsink_frac: Callable[[], Callable[[float], float]] | None
    t_event_s: float = 0.0   # simulation time of main event [s]; drives fine t_eval window


# ── Shared initial presets ─────────────────────────────────────────────────────
# All five scenarios start from full-power, BOC-critical conditions.
# B_BOC (1200 ppm) gives k≈1 at HFP with rods withdrawn (config.py calibration).

_HFP_PRESETS: dict = {
    "power_pct":      100,
    "rod_worth_pcm":  0.0,
    "boron_ppm":      float(B_BOC),   # 1200 ppm — BOC critical boron [ppm]
    "flow_pct":       100,
}


# ── SCRAM ──────────────────────────────────────────────────────────────────────

def _build_scram_rho_ext() -> Callable[[float], float]:
    """
    SCRAM rod-insertion reactivity ramp. [dk/k]
    Smootherstep over SCRAM_DROP_TIME_S seconds, triggered at SCRAM_TRIP_TIME_S.
    """
    t_trip    = SCRAM_TRIP_TIME_S
    t_drop    = SCRAM_DROP_TIME_S
    worth_dkk = -SCRAM_WORTH_PCM / 1e5   # negative: rods remove reactivity
    return lambda t: _scram_ramp(t, t_trip, t_drop, worth_dkk)


def _build_scram_decay_heat() -> Callable[[float], float]:
    """Project 3-term finite-irradiation decay-heat driver for SCRAM. Trip fires at SCRAM_TRIP_TIME_S. [W]"""
    return _make_decay_heat_func(SCRAM_TRIP_TIME_S, float(P_RATED_TH))


SCRAM = Scenario(
    name="scram",
    label="Reactor Trip (SCRAM)",
    description=(
        "Reactor trip: all available control rods fall in over "
        f"~{SCRAM_DROP_TIME_S:.1f} s (smootherstep), "
        f"inserting {SCRAM_WORTH_PCM:.0f} pcm negative reactivity."
    ),
    presets=dict(_HFP_PRESETS),
    duration_s=300.0,
    expected=(
        "Power collapses to decay-heat level within ~5 s; "
        "decay heat sustains coolant temperature; "
        "Xe-135 builds toward peak over subsequent hours."
    ),
    build_rho_ext=_build_scram_rho_ext,
    build_flow_frac=None,
    build_boron=None,
    build_decay_heat=_build_scram_decay_heat,
    build_heatsink_frac=None,
)


# ── Rod Ejection Accident ──────────────────────────────────────────────────────

def _build_rea_rho_ext() -> Callable[[float], float]:
    """
    REA rod-ejection reactivity ramp. [dk/k]
    Smootherstep over REA_EJECT_TIME_S seconds, triggered at REA_EVENT_TIME_S.
    """
    t_event   = REA_EVENT_TIME_S
    t_eject   = REA_EJECT_TIME_S
    worth_dkk = REA_WORTH_PCM / 1e5      # positive: ejected rod adds reactivity
    return lambda t: _rea_ramp(t, t_event, t_eject, worth_dkk)


REA = Scenario(
    name="rod_ejection",
    label="Control Rod Ejection",
    description=(
        f"Most-reactive single rod ejected in ~{REA_EJECT_TIME_S:.2f} s "
        f"(+{REA_WORTH_PCM:.0f} pcm, β={BETA_TOTAL*1e5:.0f} pcm); "
        "delayed-supercritical excursion — Doppler feedback turns the power around."
        # NOTE: REA_WORTH_PCM = 550 pcm < β = 650 pcm → delayed-supercritical, NOT prompt-critical.
        # Peak net reactivity ≈ +532 pcm; peak power ≈ 5.2× P₀ at ~116 ms post-ejection.
        # A prompt-critical excursion (sub-ms peak) would require ejected worth > β = 650 pcm,
        # which exceeds the NRC SRP 4.1 single-rod limit used in config.py.
    ),
    presets=dict(_HFP_PRESETS),
    duration_s=60.0,
    expected=(
        f"Delayed-supercritical excursion: ejected worth {REA_WORTH_PCM:.0f} pcm < β {BETA_TOTAL*1e5:.0f} pcm; "
        "power rises to ~5× rated over ~100 ms (prompt jump β/(β−ρ)); "
        "Doppler turns excursion around; power settles above initial level."
    ),
    build_rho_ext=_build_rea_rho_ext,
    build_flow_frac=None,
    build_boron=None,
    build_decay_heat=None,
    build_heatsink_frac=None,
    t_event_s=REA_EVENT_TIME_S,
)


# ── LOFA ───────────────────────────────────────────────────────────────────────

def _build_lofa_flow_frac() -> Callable[[float], float]:
    """
    LOFA pump coast-down flow fraction. [dimensionless]
    Exponential decay from 1.0 to LOFA_NATCIRC_FRAC with time constant LOFA_FLOW_TAU_S.
    """
    t_event = LOFA_EVENT_TIME_S
    tau     = LOFA_FLOW_TAU_S
    f_nc    = LOFA_NATCIRC_FRAC
    return lambda t: _lofa_coastdown(t, t_event, tau, f_nc)


LOFA = Scenario(
    name="lofa",
    label="Loss of Forced Flow",
    description=(
        "Loss of forced flow: primary pumps trip at "
        f"t={LOFA_EVENT_TIME_S:.0f} s; "
        f"flow coasts down (τ={LOFA_FLOW_TAU_S:.0f} s) to "
        f"{LOFA_NATCIRC_FRAC*100:.0f}% natural circulation."
    ),
    presets=dict(_HFP_PRESETS),
    duration_s=300.0,
    expected=(
        "Flow drops exponentially; coolant heats; "
        "moderator feedback reduces power to a lower equilibrium."
    ),
    build_rho_ext=None,
    build_flow_frac=_build_lofa_flow_frac,
    build_boron=None,
    build_decay_heat=None,
    build_heatsink_frac=None,
    t_event_s=LOFA_EVENT_TIME_S,
)


# ── Boron Dilution ─────────────────────────────────────────────────────────────

def _build_boron_dilution_boron() -> Callable[[float], float]:
    """
    Linear boron dilution starting from B_BOC [ppm].
    Begins at BORON_EVENT_TIME_S; floors at BORON_DILUTION_FLOOR_PPM.
    """
    t_event   = BORON_EVENT_TIME_S
    b0        = float(B_BOC)
    rate      = BORON_DILUTION_RATE_PPM_PER_S
    floor     = BORON_DILUTION_FLOOR_PPM
    return lambda t: _boron_drain(t, t_event, b0, rate, floor)


BORON_DILUTION = Scenario(
    name="boron_dilution",
    label="Boron Dilution Event",
    description=(
        f"Uncontrolled boron dilution at {BORON_DILUTION_RATE_PPM_PER_S:.3f} ppm/s "
        f"starting at t={BORON_EVENT_TIME_S:.0f} s; "
        "reactor goes supercritical as negative worth is removed."
    ),
    presets=dict(_HFP_PRESETS),
    duration_s=600.0,
    expected=(
        "Boron decreases linearly; positive reactivity ramp drives a slow power rise; "
        "Doppler and moderator feedbacks partially compensate."
    ),
    build_rho_ext=None,
    build_flow_frac=None,
    build_boron=_build_boron_dilution_boron,
    build_decay_heat=None,
    build_heatsink_frac=None,
    t_event_s=BORON_EVENT_TIME_S,
)


# ── Station Blackout ───────────────────────────────────────────────────────────

def _build_sbo_rho_ext() -> Callable[[float], float]:
    """
    SBO SCRAM rod-insertion reactivity ramp. [dk/k]
    SCRAM fires simultaneously with loss of AC at SBO_EVENT_TIME_S.
    Uses SCRAM_WORTH_PCM and SCRAM_DROP_TIME_S (same rods as a manual SCRAM).
    """
    t_trip    = SBO_EVENT_TIME_S
    t_drop    = SCRAM_DROP_TIME_S
    worth_dkk = -SCRAM_WORTH_PCM / 1e5
    return lambda t: _scram_ramp(t, t_trip, t_drop, worth_dkk)


def _build_sbo_flow_frac() -> Callable[[float], float]:
    """
    SBO pump coast-down flow fraction. [dimensionless]
    Loss of all AC cuts all pumps at SBO_EVENT_TIME_S; same coastdown as LOFA.
    """
    t_event = SBO_EVENT_TIME_S
    tau     = LOFA_FLOW_TAU_S     # same rotor inertia — both are pump-trip events
    f_nc    = LOFA_NATCIRC_FRAC
    return lambda t: _lofa_coastdown(t, t_event, tau, f_nc)


def _build_sbo_decay_heat() -> Callable[[float], float]:
    """Project 3-term finite-irradiation decay-heat driver for SBO. Trip fires at SBO_EVENT_TIME_S. [W]"""
    return _make_decay_heat_func(SBO_EVENT_TIME_S, float(P_RATED_TH))


def _build_sbo_heatsink_frac() -> Callable[[float], float]:
    """
    SBO secondary heat-sink capacity fraction. [dimensionless]

    Before blackout: 1.0 (full forced-convection secondary removal).
    At SBO_EVENT_TIME_S: steps to SBO_HEATSINK_DERATE_FRAC (natural-circ only).

    SBO_HEATUP_ENABLED=True (Option B — default):
        Heat-sink decays exponentially after the blackout, modelling steam-generator
        inventory boiloff:
            heatsink(t) = SBO_HEATSINK_DERATE_FRAC * exp(-(t - t_event) / SBO_SG_DRYOUT_TAU_S)
        → asymptotes to zero; coolant continues to heat up through the full window.

    SBO_HEATUP_ENABLED=False (short-term reactivity model):
        Heat-sink held constant at SBO_HEATSINK_DERATE_FRAC; coolant eventually
        re-equilibrates with decaying decay heat (non-physical for long windows).

    APPROXIMATION: exponential dryout time constant not in SPEC.md; set via
    SBO_SG_DRYOUT_TAU_S in config.py (default 1800 s, ~30 min representative).
    """
    t_event = SBO_EVENT_TIME_S
    frac    = SBO_HEATSINK_DERATE_FRAC
    if not SBO_HEATUP_ENABLED:
        return lambda t: 1.0 if t < t_event else frac
    tau = SBO_SG_DRYOUT_TAU_S
    def _degrading(t: float) -> float:
        if t < t_event:
            return 1.0
        return frac * math.exp(-(t - t_event) / tau)
    return _degrading


_SBO_HEATUP_NOTE = (
    f"SG heat-sink decays (τ={SBO_SG_DRYOUT_TAU_S:.0f} s) → core heatup; T_cool crosses T_sat."
    if SBO_HEATUP_ENABLED
    else
    f"Heat-sink fixed at {SBO_HEATSINK_DERATE_FRAC*100:.0f}% (short-term model; set SBO_HEATUP_ENABLED=True for heatup)."
)

SBO = Scenario(
    name="sbo",
    label="Station Blackout",
    description=(
        "Station blackout: loss of all AC at "
        f"t={SBO_EVENT_TIME_S:.0f} s triggers simultaneous SCRAM and pump trip; "
        "natural circulation only. "
        + _SBO_HEATUP_NOTE
    ),
    presets=dict(_HFP_PRESETS),
    duration_s=SBO_DURATION_S,
    expected=(
        "SCRAM + LOFA: fission power collapses within ~5 s. "
        "Decay heat (~4.7% at 10 s → ~1.14% at 1 hr; t_op = 1 yr; floored at ~8.36% for t ≤ 1 s) drives primary heatup. "
        + _SBO_HEATUP_NOTE
        + " T_cool margin to T_sat lost early; thermal model degrades above saturation."
    ),
    build_rho_ext=_build_sbo_rho_ext,
    build_flow_frac=_build_sbo_flow_frac,
    build_boron=None,
    build_decay_heat=_build_sbo_decay_heat,
    build_heatsink_frac=_build_sbo_heatsink_frac,
    t_event_s=SBO_EVENT_TIME_S,
)


# ── Public registry ────────────────────────────────────────────────────────────

SCENARIOS: dict[str, Scenario] = {
    "scram":          SCRAM,
    "rod_ejection":   REA,
    "lofa":           LOFA,
    "boron_dilution": BORON_DILUTION,
    "sbo":            SBO,
}
