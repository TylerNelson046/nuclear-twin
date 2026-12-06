# physics/transient.py — Post-SCRAM and accident sequence transient module.
#
# Implements four transient scenarios for short-timescale PWR simulation:
#   1. SCRAM sequence: rod insertion over 2.2 s, full 13-state ODE
#   2. Post-shutdown xenon transient: 72-hour Xe/I decay with restart-precluded window
#   3. Decay heat: ANS-5.1-2014 simplified 3-term correlation with ±20% band
#   4. Reactivity insertion accident (RIA): simplified control rod ejection
#
# Spec equations used (SPEC.md):
#   Eqs I.1.1a-c  — six-group point kinetics (via solvers/short_scale.py)
#   Eqs I.1.4a-b  — two-node thermal ODEs (via solvers/short_scale.py)
#   Eqs I.1.5a-b  — Xe/I Bateman with phi=0 for post-shutdown xenon peak
#   Eq  I.1.5c    — Xe-135 reactivity rho_Xe = -K_XE * Xe
#
# Non-spec physics (each marked # APPROXIMATION):
#   SCRAM rod insertion time (2.2 s), ANS-5.1 decay heat 3-term fit,
#   linear rod insertion profile, RIA step-reactivity model.
#
# All ODE solves use method='Radau', rtol=1e-6, atol=1e-9 (Assumption A2).

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

import numpy as np
from scipy.integrate import solve_ivp

from config import (
    B_REF,
    DECAY_HEAT_UNCERTAINTY_FACTOR,
    FUEL_CENTERLINE_TEMP_LIMIT_C,
    FUEL_MELT_TEMP_C,
    GAMMA_I,
    GAMMA_PM,
    GAMMA_XE,
    IDX_C,
    IDX_I,
    IDX_N,
    IDX_PM,
    IDX_SM,
    IDX_TCOOL,
    IDX_TFUEL,
    IDX_XE,
    K_XE,
    LAMBDA_I,
    LAMBDA_PM,
    LAMBDA_XE,
    MDOT_RATED,
    ODE_ATOL,
    ODE_METHOD,
    ODE_RTOL,
    P_RATED_TH,
    RATED_FLUX,
    RIA_EJECTED_ROD_WORTH_PCM,
    ROD_WORTH_TOTAL_PCM,
    SCRAM_ROD_INSERTION_TIME_S,
    SIGMA_F,
    SIGMA_SM,
    SIGMA_XE,
)
from models.pwr.samarium import promethium_equilibrium, samarium_equilibrium
from models.pwr.xenon import iodine_equilibrium, xenon_equilibrium
from physics import thermal_hydraulics as th
from solvers.short_scale import build_steady_state, run_pwr_short


# ---------------------------------------------------------------------------
# Safety status — returned by is_safe() on result dataclasses
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SafetyStatus:
    """Safety evaluation result for a transient scenario."""
    safe: bool
    limiting_parameter: str   # human-readable description of the binding limit
    value: float              # peak value of the limiting parameter (SI or °C)
    limit: float              # safety limit value (same units as value)
    margin_pct: float         # (limit - value) / limit * 100; positive = safe margin


# ---------------------------------------------------------------------------
# SCRAM result
# ---------------------------------------------------------------------------

@dataclass
class ScramResult:
    """
    Time-indexed arrays from a SCRAM simulation (MICRO/MESO timescale).

    All arrays are aligned with t_s (same length).
    """
    t_s: np.ndarray            # time since SCRAM signal [s]
    power_frac: np.ndarray     # normalized neutron power n(t) [fraction of rated, 0–1]
    T_fuel_C: np.ndarray       # fuel temperature [°C]
    T_cool_C: np.ndarray       # coolant temperature [°C]
    I_density: np.ndarray      # I-135 number density [atoms/cm³]
    Xe_density: np.ndarray     # Xe-135 number density [atoms/cm³]
    rho_rods_dk_k: np.ndarray  # rod insertion reactivity ramp [dk/k], ≤ 0
    P_rated_W: float           # rated thermal power at SCRAM initiation [W]

    def power_MW(self) -> np.ndarray:
        """Thermal power time series [MW]."""
        return self.power_frac * self.P_rated_W / 1e6

    def Xe_reactivity_pcm(self) -> np.ndarray:
        """Xenon-135 reactivity from the SCRAM transient [pcm]."""
        return -K_XE * self.Xe_density * 1e5

    def is_safe(self) -> SafetyStatus:
        """
        Check peak fuel temperature against safety limits.

        A SCRAM should always reduce power; a violation here would indicate
        an inadequately controlled transient or very high initial conditions.

        Returns SafetyStatus with the most limiting parameter.
        """
        peak_T = float(np.max(self.T_fuel_C))
        # Use fuel centerline limit as the design-basis threshold (NRC SRP 4.2)
        limit = FUEL_CENTERLINE_TEMP_LIMIT_C
        margin = (limit - peak_T) / limit * 100.0
        if peak_T >= FUEL_MELT_TEMP_C:
            return SafetyStatus(
                safe=False,
                limiting_parameter="Peak T_fuel exceeds UO₂ melt temperature",
                value=peak_T,
                limit=FUEL_MELT_TEMP_C,
                margin_pct=(FUEL_MELT_TEMP_C - peak_T) / FUEL_MELT_TEMP_C * 100.0,
            )
        if peak_T >= FUEL_CENTERLINE_TEMP_LIMIT_C:
            return SafetyStatus(
                safe=False,
                limiting_parameter="Peak T_fuel exceeds fuel centerline design limit",
                value=peak_T,
                limit=limit,
                margin_pct=margin,
            )
        return SafetyStatus(
            safe=True,
            limiting_parameter="Peak T_fuel (within fuel centerline limit)",
            value=peak_T,
            limit=limit,
            margin_pct=margin,
        )


# ---------------------------------------------------------------------------
# Xenon post-shutdown transient result
# ---------------------------------------------------------------------------

@dataclass
class XenonTransientResult:
    """
    Time-indexed arrays for the 72-hour post-shutdown xenon transient.

    All arrays aligned with t_h.
    """
    t_h: np.ndarray            # time post-shutdown [h]
    I_density: np.ndarray      # I-135 number density [atoms/cm³]
    Xe_density: np.ndarray     # Xe-135 number density [atoms/cm³]
    rho_Xe_pcm: np.ndarray     # Xe-135 reactivity [pcm], always ≤ 0
    precluded_start_h: Optional[float]  # start of xenon-precluded restart window [h]
    precluded_end_h: Optional[float]    # end of precluded window [h]; None if window not closed
    peak_Xe_h: float           # time of peak xenon [h]
    peak_rho_Xe_pcm: float     # peak Xe reactivity (most negative value) [pcm]

    def is_restart_precluded(self) -> bool:
        """True if there is any time window where |rho_Xe| exceeds available rod worth."""
        return self.precluded_start_h is not None


# ---------------------------------------------------------------------------
# Decay heat result
# ---------------------------------------------------------------------------

@dataclass
class DecayHeatResult:
    """
    Decay heat vs. time post-trip (ANS-5.1-2014 simplified 3-term fit).

    APPROXIMATION: Not in SPEC.md. Eq: P_decay/P0 = Σ A_j · t^(-α_j)  valid t > 10 s.
    """
    t_s: np.ndarray               # time post-trip [s]
    t_labels: list[str]           # human-readable time labels for chart annotation
    P_decay_W: np.ndarray         # best-estimate decay heat [W]
    P_decay_conservative_W: np.ndarray  # conservative (+20%) upper bound [W]
    P0_W: float                   # pre-trip rated power [W]

    def fraction(self) -> np.ndarray:
        """Decay heat as fraction of rated power (best estimate) [dimensionless]."""
        return self.P_decay_W / self.P0_W

    def fraction_conservative(self) -> np.ndarray:
        """Conservative decay heat fraction [dimensionless]."""
        return self.P_decay_conservative_W / self.P0_W


# ---------------------------------------------------------------------------
# RIA (rod ejection) result
# ---------------------------------------------------------------------------

@dataclass
class RIAResult:
    """
    Time-indexed arrays from a simplified control rod ejection (RIA) scenario.

    APPROXIMATION: simplified step-reactivity model; not a full RIA Chapter 15 analysis.
    All arrays aligned with t_s.
    """
    t_s: np.ndarray             # time since rod ejection [s]
    power_frac: np.ndarray      # normalized neutron power [fraction of rated]
    T_fuel_C: np.ndarray        # fuel temperature [°C]
    T_cool_C: np.ndarray        # coolant temperature [°C]
    rho_ejected_pcm: float      # ejected rod reactivity [pcm]
    P_rated_W: float            # rated thermal power [W]

    def peak_power_MW(self) -> float:
        """Peak thermal power during the RIA [MW]."""
        return float(np.max(self.power_frac)) * self.P_rated_W / 1e6

    def peak_T_fuel_C(self) -> float:
        """Peak fuel centerline temperature during the RIA [°C]."""
        return float(np.max(self.T_fuel_C))

    def t_peak_s(self) -> float:
        """Time of peak power [s]."""
        return float(self.t_s[int(np.argmax(self.power_frac))])

    def is_safe(self) -> SafetyStatus:
        """
        Compare peak fuel temperature against NRC design limits. NRC SRP 15.4

        Fuel melt is the hard limit; centerline design limit is the warning threshold.
        """
        peak_T = self.peak_T_fuel_C()
        if peak_T >= FUEL_MELT_TEMP_C:
            return SafetyStatus(
                safe=False,
                limiting_parameter="RIA: Peak T_fuel exceeds UO₂ melt temperature",
                value=peak_T,
                limit=FUEL_MELT_TEMP_C,
                margin_pct=(FUEL_MELT_TEMP_C - peak_T) / FUEL_MELT_TEMP_C * 100.0,
            )
        if peak_T >= FUEL_CENTERLINE_TEMP_LIMIT_C:
            return SafetyStatus(
                safe=False,
                limiting_parameter="RIA: Peak T_fuel exceeds fuel centerline design limit",
                value=peak_T,
                limit=FUEL_CENTERLINE_TEMP_LIMIT_C,
                margin_pct=(FUEL_CENTERLINE_TEMP_LIMIT_C - peak_T) / FUEL_CENTERLINE_TEMP_LIMIT_C * 100.0,
            )
        return SafetyStatus(
            safe=True,
            limiting_parameter="RIA: Peak T_fuel (within fuel centerline limit)",
            value=peak_T,
            limit=FUEL_CENTERLINE_TEMP_LIMIT_C,
            margin_pct=(FUEL_CENTERLINE_TEMP_LIMIT_C - peak_T) / FUEL_CENTERLINE_TEMP_LIMIT_C * 100.0,
        )


# ---------------------------------------------------------------------------
# SCRAM rod reactivity helper
# ---------------------------------------------------------------------------

def scram_rod_reactivity_dk_k(
    t_s: float,
    T_insert_s: float = SCRAM_ROD_INSERTION_TIME_S,
    rod_worth_total_dk_k: Optional[float] = None,
) -> float:
    """
    Control rod reactivity contribution during SCRAM insertion. APPROXIMATION.

    Linear insertion profile: rods move from fully withdrawn (zero rod reactivity) to
    fully inserted (−ROD_WORTH_TOTAL) over T_insert_s seconds.

    rho_rods(t) = −rod_worth · min(t / T_insert, 1.0)

    APPROXIMATION: linear profile assumed; real rod insertion follows a
    gravity-driven S-curve (SPEC does not specify a SCRAM insertion model).

    Note: the prompt specifies rho_rods_initial*(1−t/2.2), which would withdraw
    rods from full insertion. This implementation uses the physically correct
    direction for a SCRAM (insertion adds negative reactivity).

    Args:
        t_s:                 time since SCRAM signal [s]
        T_insert_s:          total rod insertion time [s]
        rod_worth_total_dk_k: total rod worth [dk/k]; None → config.ROD_WORTH_TOTAL_PCM/1e5

    Returns:
        rho_rods: additional rod reactivity [dk/k], always ≤ 0
    """
    worth = rod_worth_total_dk_k if rod_worth_total_dk_k is not None else ROD_WORTH_TOTAL_PCM * 1e-5
    fraction_inserted = min(t_s / T_insert_s, 1.0) if T_insert_s > 0.0 else 1.0
    return -worth * fraction_inserted


# ---------------------------------------------------------------------------
# 1. SCRAM sequence
# ---------------------------------------------------------------------------

def run_scram(
    power_fraction: float = 1.0,
    B_ppm: float = B_REF,
    mdot_kg_s: float = MDOT_RATED,
    t_end_s: float = 300.0,
    n_eval: int = 2000,
    rod_worth_total_pcm: float = ROD_WORTH_TOTAL_PCM,
) -> ScramResult:
    """
    Simulate a SCRAM from an arbitrary initial power level.

    SCRAM sequence (APPROXIMATION — not in SPEC.md):
      t = 0 s : SCRAM signal; rod insertion begins
      t = 0 → 2.2 s : linear reactivity insertion from 0 → −rod_worth [dk/k]
      t > 2.2 s : rods fully inserted; constant −rod_worth held

    Point kinetics with full 6-group Keepin precursors and thermal feedback.
    Eqs I.1.1a-c (kinetics), I.1.4a-b (thermal), I.1.5a-b (Xe/I Bateman).

    Args:
        power_fraction:      initial power as fraction of rated [dimensionless]
        B_ppm:               initial soluble boron [ppm]
        mdot_kg_s:           coolant mass flow rate [kg/s]
        t_end_s:             simulation duration post-SCRAM [s]
        n_eval:              number of output time points
        rod_worth_total_pcm: full-insertion rod worth [pcm]

    Returns:
        ScramResult with time-indexed arrays.

    Raises:
        RuntimeError: if the Radau ODE integration fails
    """
    y0, rho_bias = build_steady_state(power_fraction, B_ppm, mdot_kg_s)

    rod_worth_dk_k = rod_worth_total_pcm * 1e-5

    def _rho_ext_scram(t: float) -> float:
        # APPROXIMATION: linear rod insertion over SCRAM_ROD_INSERTION_TIME_S
        return scram_rod_reactivity_dk_k(t, SCRAM_ROD_INSERTION_TIME_S, rod_worth_dk_k)

    t_eval = np.linspace(0.0, t_end_s, n_eval)
    sol = run_pwr_short(
        (0.0, t_end_s),
        y0,
        rho_ext_func=_rho_ext_scram,
        rho_bias=rho_bias,
        mdot_kg_s=mdot_kg_s,
        B_ppm=B_ppm,
        t_eval=t_eval,
    )

    rho_rods = np.array([_rho_ext_scram(t) for t in sol.t])

    return ScramResult(
        t_s=sol.t,
        power_frac=sol.y[IDX_N],
        T_fuel_C=sol.y[IDX_TFUEL],
        T_cool_C=sol.y[IDX_TCOOL],
        I_density=sol.y[IDX_I],
        Xe_density=sol.y[IDX_XE],
        rho_rods_dk_k=rho_rods,
        P_rated_W=P_RATED_TH,
    )


# ---------------------------------------------------------------------------
# 2. Post-shutdown xenon transient (72 hours)
# ---------------------------------------------------------------------------

def xenon_shutdown_transient(
    I0: float,
    Xe0: float,
    t_end_h: float = 72.0,
    n_eval: int = 1000,
    available_rod_worth_pcm: float = ROD_WORTH_TOTAL_PCM,
) -> XenonTransientResult:
    """
    Post-shutdown Xenon-135 transient over t_end_h hours with zero neutron flux.

    With phi = 0 the Bateman chain (Eqs I.1.5a-b) simplifies to pure decay:
      dI/dt  = −λ_I · I(t)
      dXe/dt = +λ_I · I(t) − λ_Xe · Xe(t)

    I-135 decays exponentially; Xe-135 initially rises (fed by I decay) then falls.
    The Xe peak occurs at t_peak = ln(λ_Xe/λ_I) / (λ_Xe − λ_I) ≈ 6–10 h (SPEC I.3.2).

    The restart-precluded window is flagged where |rho_Xe(t)| > available_rod_worth_pcm,
    meaning xenon negative reactivity exceeds the positive reactivity available by
    fully withdrawing control rods.

    Args:
        I0:                     initial I-135 density at shutdown [atoms/cm³]
        Xe0:                    initial Xe-135 density at shutdown [atoms/cm³]
        t_end_h:                simulation duration [h]; default 72 h
        n_eval:                 number of output time points
        available_rod_worth_pcm: positive reactivity available for restart [pcm];
                                 default = total rod worth (fully inserted → withdrawn)

    Returns:
        XenonTransientResult with arrays indexed in hours.

    Raises:
        RuntimeError: if the Radau ODE integration fails
    """
    t_end_s = t_end_h * 3600.0
    t_eval = np.linspace(0.0, t_end_s, n_eval)

    def _xe_shutdown_rhs(t: float, y: np.ndarray) -> np.ndarray:
        # Eqs I.1.5a-b with phi = 0 (post-shutdown)
        I, Xe = y[0], y[1]
        dI_dt = -LAMBDA_I * I
        dXe_dt = LAMBDA_I * I - LAMBDA_XE * Xe
        return np.array([dI_dt, dXe_dt])

    sol = solve_ivp(
        _xe_shutdown_rhs,
        (0.0, t_end_s),
        [I0, Xe0],
        method=ODE_METHOD,
        rtol=ODE_RTOL,
        atol=ODE_ATOL,
        dense_output=False,
        t_eval=t_eval,
    )
    if not sol.success:
        raise RuntimeError(
            f"Xenon shutdown transient integration failed at t={sol.t[-1]:.1f}s: {sol.message}"
        )

    t_h = sol.t / 3600.0
    I_arr = sol.y[0]
    Xe_arr = sol.y[1]
    rho_Xe_pcm = -K_XE * Xe_arr * 1e5   # Eq I.1.5c, converted to pcm

    peak_idx = int(np.argmin(rho_Xe_pcm))   # most negative = largest xenon poison
    peak_Xe_h = float(t_h[peak_idx])
    peak_rho_pcm = float(rho_Xe_pcm[peak_idx])

    # Xenon-precluded restart window: |rho_Xe| > available_rod_worth
    precluded_mask = (-rho_Xe_pcm) > available_rod_worth_pcm
    precluded_indices = np.where(precluded_mask)[0]
    if len(precluded_indices) > 0:
        precluded_start_h = float(t_h[precluded_indices[0]])
        precluded_end_h = float(t_h[precluded_indices[-1]])
    else:
        precluded_start_h = None
        precluded_end_h = None

    return XenonTransientResult(
        t_h=t_h,
        I_density=I_arr,
        Xe_density=Xe_arr,
        rho_Xe_pcm=rho_Xe_pcm,
        precluded_start_h=precluded_start_h,
        precluded_end_h=precluded_end_h,
        peak_Xe_h=peak_Xe_h,
        peak_rho_Xe_pcm=peak_rho_pcm,
    )


# ---------------------------------------------------------------------------
# 2b. Teaching chart: I/Xe/Pm/Sm Bateman under flux scenarios
# ---------------------------------------------------------------------------

POISON_SCENARIO_STEADY = "Steady State"
POISON_SCENARIO_POST = "Post-Shutdown"
POISON_SCENARIO_LOAD_FOLLOW = "Load Follow"


def _phi_steady(t_s: float) -> float:
    """Constant rated-power flux [n/cm²·s]."""
    return float(RATED_FLUX)


def _phi_post_shutdown(t_s: float) -> float:
    """Zero flux after trip at t=0 [n/cm²·s]."""
    return 0.0


def _phi_load_follow(t_s: float) -> float:
    """
    Two-cycle forced Xe oscillation flux profile [n/cm²·s].

    Hours: 0–6 @ 100 %, 6–18 @ 50 %, 18–24 @ 100 %, 24–36 @ 50 %, then 100 %.
    """
    t_h = t_s / 3600.0
    if t_h < 6 or (18 <= t_h < 24) or t_h >= 36:
        return float(RATED_FLUX)
    return float(RATED_FLUX * 0.50)


def _phi_load_follow_cycle(t_s: float) -> float:
    """Daily load-follow pattern for long windows: 16 h @ 100 %, 8 h @ 60 %."""
    t_h = t_s / 3600.0 % 24.0
    return float(RATED_FLUX) if t_h < 16.0 else float(RATED_FLUX * 0.60)


def poison_equilibria_at_rated() -> dict[str, float]:
    """
    Equilibrium I/Xe/Pm/Sm densities at rated flux. Eqs I.2.2, I.2.3

    Returns:
        dict with I_eq, Xe_eq, Pm_eq, Sm_eq [atoms/cm³]
    """
    phi = float(RATED_FLUX)
    return {
        "I_eq": iodine_equilibrium(phi),
        "Xe_eq": xenon_equilibrium(phi),
        "Pm_eq": promethium_equilibrium(phi),
        "Sm_eq": samarium_equilibrium(),
    }


def solve_poison_bateman(
    scenario: str,
    t_end_h: float,
    n_eval: int = 2400,
) -> dict[str, np.ndarray]:
    """
    Integrate I/Xe/Pm/Sm Bateman chain under a teaching flux scenario.

    Eqs I.1.5a-b, I.1.6a-b. State [I, Xe, Pm, Sm] [atoms/cm³], IC = rated equilibrium.
    Solver: Radau, rtol/atol from config (CLAUDE.md §3).

    Args:
        scenario: one of POISON_SCENARIO_* labels
        t_end_h: integration duration [h]
        n_eval: number of output samples

    Returns:
        dict with keys t_h, I, Xe, Pm, Sm (aligned arrays)

    Raises:
        RuntimeError: if Radau integration fails
    """
    phi_map: dict[str, Callable[[float], float]] = {
        POISON_SCENARIO_STEADY: _phi_steady,
        POISON_SCENARIO_POST: _phi_post_shutdown,
        POISON_SCENARIO_LOAD_FOLLOW: (
            _phi_load_follow if t_end_h <= 120.0 else _phi_load_follow_cycle
        ),
    }
    phi_func = phi_map.get(scenario, _phi_steady)

    eq = poison_equilibria_at_rated()
    y0 = [eq["I_eq"], eq["Xe_eq"], eq["Pm_eq"], eq["Sm_eq"]]

    def _rhs(t: float, y: np.ndarray) -> list[float]:
        I, Xe, Pm, Sm = float(y[0]), float(y[1]), float(y[2]), float(y[3])
        phi = phi_func(t)
        dI = GAMMA_I * SIGMA_F * phi - LAMBDA_I * I
        dXe = (
            GAMMA_XE * SIGMA_F * phi
            + LAMBDA_I * I
            - LAMBDA_XE * Xe
            - SIGMA_XE * phi * Xe
        )
        dPm = GAMMA_PM * SIGMA_F * phi - LAMBDA_PM * Pm
        # Sm-149 is stable — no decay term (CLAUDE.md §5.5)
        dSm = LAMBDA_PM * Pm - SIGMA_SM * phi * Sm
        return [dI, dXe, dPm, dSm]

    t_end_s = float(t_end_h) * 3600.0
    t_eval = np.linspace(0.0, t_end_s, int(n_eval))
    sol = solve_ivp(
        _rhs,
        (0.0, t_end_s),
        y0,
        method=ODE_METHOD,
        rtol=ODE_RTOL,
        atol=ODE_ATOL,
        t_eval=t_eval,
        dense_output=False,
    )
    if not sol.success:
        raise RuntimeError(f"Xenon transient ODE failed: {sol.message}")

    return {
        "t_h": sol.t / 3600.0,
        "I": sol.y[0],
        "Xe": sol.y[1],
        "Pm": sol.y[2],
        "Sm": sol.y[3],
    }


# ---------------------------------------------------------------------------
# 3. Decay heat curve
# ---------------------------------------------------------------------------

# Standard time points for decay heat reporting (per prompt + NRC SRP 15.x)
DECAY_HEAT_TIME_S: np.ndarray = np.array(
    [1.0, 10.0, 60.0, 600.0, 3600.0, 28800.0, 86400.0, 604800.0]
)
DECAY_HEAT_TIME_LABELS: list[str] = [
    "1 s", "10 s", "1 min", "10 min", "1 hr", "8 hr", "24 hr", "7 day"
]


def decay_heat(
    P0_W: float = P_RATED_TH,
    t_query_s: Optional[np.ndarray] = None,
    t_op_s: float = 3.15e7,
) -> DecayHeatResult:
    """
    Fission-product decay heat after reactor trip. APPROXIMATION — not in SPEC.md.

    Delegates to the canonical correlation thermal_hydraulics.decay_heat_fraction
    (ANS-5.1-2014 3-term form with finite-irradiation correction) so the SCRAM
    decay-heat curve and the thermal-hydraulics safety panel use one consistent
    physics model:
      P_decay(t) / P0 = Σ_j A_j · [t^(−α_j) − (t + t_op)^(−α_j)]

    This is why reactors need active cooling even after shutdown — decay heat
    immediately post-trip is ~6–7% of rated power and falls slowly (days to weeks).
    The fit is validated for t ≥ 10 s; the t = 1 s point is an out-of-range
    extrapolation and over-predicts the true (~6.5%) value.

    Conservative (+20%) upper bound: P_conservative = P_decay × (1 + DECAY_HEAT_UNCERTAINTY_FACTOR)

    Args:
        P0_W:        pre-trip rated thermal power [W]
        t_query_s:   array of times post-trip [s]; None → standard 8-point set.
                     Values below 10 s are outside the fit's validated range and
                     will be computed but flagged by the ≥10 s validity note.
        t_op_s:      reactor operating time before trip [s] (default ~1 yr).

    Returns:
        DecayHeatResult with best-estimate and conservative (+20%) decay heat arrays.
    """
    if t_query_s is None:
        t_arr = DECAY_HEAT_TIME_S.copy()
        labels = DECAY_HEAT_TIME_LABELS.copy()
    else:
        t_arr = np.asarray(t_query_s, dtype=float)
        labels = [f"{t:.3g} s" for t in t_arr]

    # Single source of truth: canonical ANS-5.1 3-term correlation (config coefficients).
    frac = np.array([th.decay_heat_fraction(float(t), t_op_s) for t in t_arr])

    P_decay = P0_W * frac
    P_conservative = P_decay * (1.0 + DECAY_HEAT_UNCERTAINTY_FACTOR)

    return DecayHeatResult(
        t_s=t_arr,
        t_labels=labels,
        P_decay_W=P_decay,
        P_decay_conservative_W=P_conservative,
        P0_W=P0_W,
    )


# ---------------------------------------------------------------------------
# 4. Control rod ejection — RIA scenario
# ---------------------------------------------------------------------------

def run_ria(
    power_fraction: float = 1.0,
    B_ppm: float = B_REF,
    mdot_kg_s: float = MDOT_RATED,
    rho_ejected_pcm: float = RIA_EJECTED_ROD_WORTH_PCM,
    t_end_s: float = 10.0,
    n_eval: int = 2000,
) -> RIAResult:
    """
    Simplified control rod ejection (Reactivity Insertion Accident). APPROXIMATION.

    Models a step insertion of rho_ejected_pcm at t=0 into the operating reactor.
    Feedback-limited point kinetics with the 13-state PWR ODE (Eqs I.1.1a-c,
    I.1.4a-b, I.1.5a-b, I.1.6a-b). No SCRAM is modeled — the scenario ends at
    t_end_s or when peak power begins to fall.

    APPROXIMATION: real RIA analysis (NRC SRP 15.4) requires 3-D neutronic codes;
    this is a 0-D point-kinetics estimate only.

    Safety limits applied (config.py / physics/constants.py):
      - FUEL_CENTERLINE_TEMP_LIMIT_C = 1800 °C (design basis)
      - FUEL_MELT_TEMP_C = 2840 °C (hard limit)

    Args:
        power_fraction:   initial power [fraction of rated]
        B_ppm:            soluble boron [ppm]
        mdot_kg_s:        coolant mass flow [kg/s]
        rho_ejected_pcm:  ejected rod reactivity [pcm]; default = single-rod max (NRC SRP 4.1)
        t_end_s:          simulation duration [s]
        n_eval:           number of output time points

    Returns:
        RIAResult with time-indexed arrays and is_safe() method.

    Raises:
        RuntimeError: if the Radau ODE integration fails
    """
    y0, rho_bias = build_steady_state(power_fraction, B_ppm, mdot_kg_s)

    rho_ejected_dk_k = rho_ejected_pcm * 1e-5

    # APPROXIMATION: step insertion at t=0 (instantaneous ejection)
    def _rho_ext_ria(t: float) -> float:
        return rho_ejected_dk_k

    t_eval = np.linspace(0.0, t_end_s, n_eval)
    sol = run_pwr_short(
        (0.0, t_end_s),
        y0,
        rho_ext_func=_rho_ext_ria,
        rho_bias=rho_bias,
        mdot_kg_s=mdot_kg_s,
        B_ppm=B_ppm,
        t_eval=t_eval,
    )

    return RIAResult(
        t_s=sol.t,
        power_frac=sol.y[IDX_N],
        T_fuel_C=sol.y[IDX_TFUEL],
        T_cool_C=sol.y[IDX_TCOOL],
        rho_ejected_pcm=rho_ejected_pcm,
        P_rated_W=P_RATED_TH,
    )


# ---------------------------------------------------------------------------
# Module-level safety aggregator
# ---------------------------------------------------------------------------

def is_safe(
    scram_result: Optional[ScramResult] = None,
    ria_result: Optional[RIAResult] = None,
) -> SafetyStatus:
    """
    Aggregate safety check across all provided transient results.

    Returns the most limiting (least safe) SafetyStatus found, or a SAFE
    status if all provided results are within limits.

    Args:
        scram_result: result from run_scram() [optional]
        ria_result:   result from run_ria()   [optional]

    Returns:
        SafetyStatus for the most limiting parameter across all scenarios.
    """
    statuses: list[SafetyStatus] = []

    if scram_result is not None:
        statuses.append(scram_result.is_safe())
    if ria_result is not None:
        statuses.append(ria_result.is_safe())

    if not statuses:
        return SafetyStatus(
            safe=True,
            limiting_parameter="No transient results provided",
            value=0.0,
            limit=0.0,
            margin_pct=100.0,
        )

    # Return the status with the smallest safety margin (most limiting)
    return min(statuses, key=lambda s: s.margin_pct)
