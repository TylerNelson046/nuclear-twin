# physics/reactivity.py — PWR Reactivity Accounting Module.
#
# Provides a per-component reactivity budget for monitoring, display, and safety checks.
# Functions:
#   reactivity_components_pcm()  — signed pcm value for each feedback term
#   reactivity_waterfall_pcm()   — waterfall data for bar-chart visualisation
#   shutdown_margin_pcm()        — SDM under MRSS condition with status flag
#   temperature_defect_pcm()     — hot-full-power vs. cold-zero-power temp defect
#   rod_worth_status()           — total, inserted, available rod worth summary
#   validate_hfp_critical()      — checks rho_total = 0 ± 5 pcm at steady state
#
# Sign convention (positive = more reactive):
#   Doppler, moderator, void  — negative at operating conditions (self-limiting feedback)
#   Boron                     — negative (poison, referenced to 0 ppm; always <= 0)
#   Control rods              — negative when inserted (absorber)
#   Xenon, samarium           — negative (fission-product poisons)
#   Burnup                    — negative (fuel depletion depletes excess reactivity)
#   Excess                    — positive (inherent fuel excess / criticality bias)
#
# All PUBLIC return values are in pcm [dk/k × 10⁵].
# Internal intermediate values use dk/k per CLAUDE.md §7 units convention.
#
# Validation: at hot full power steady state, reactivity_components_pcm(...)['total']
# must equal 0.000 ± 5 pcm when rho_excess_dk_k = rho_bias from build_steady_state().

from __future__ import annotations

import math
from collections import OrderedDict
from dataclasses import dataclass
from enum import Enum, auto

from scipy.optimize import brentq

from config import (
    ALPHA_DOPPLER,
    ALPHA_MOD,
    ALPHA_VOID,
    B_REF,
    BORON_MAX_PPM,
    BORON_WORTH_MAG,
    K_SM,
    K_XE,
    RHO_BURNUP_PCM_PER_MWDTU,
    RHO_EXCESS_BOC_PCM,
    ROD_WORTH_SINGLE_MAX_PCM,
    ROD_WORTH_TOTAL_PCM,
    SDM_WARNING_PCM,
    SHUTDOWN_MARGIN_MIN_PCM,
    T_COLD_ZERO_POWER_C,
    T_FUEL_REF,
    T_MOD_REF,
)
from models.pwr.kinetics import alpha_doppler_pcm_C, alpha_mod_pcm_C


class SDMStatus(Enum):
    """Shutdown margin safety status. Higher SDM = more subcritical = safer."""
    NORMAL = auto()   # SDM >= 1300 pcm
    WARNING = auto()  # 1000 <= SDM < 1300 pcm
    TRIP = auto()     # SDM < 1000 pcm  (NRC SRP 4.1 minimum shutdown margin)


@dataclass(frozen=True)
class SDMResult:
    """Shutdown margin calculation result (all values in pcm)."""
    sdm_pcm: float            # net SDM under MRSS condition [pcm], positive = subcritical
    sdm_gross_pcm: float      # gross SDM before MRSS deduction [pcm]
    mrss_worth_pcm: float     # most-reactive single rod worth deducted [pcm]
    status: SDMStatus


# -----------------------------------------------------------------------
# Internal helpers — not part of the public API
# -----------------------------------------------------------------------

def _rod_worth_s_curve_pcm(rod_fraction: float) -> float:
    """
    Control-rod reactivity via cosine-integral (S-curve) worth model. Eq I.1.1c

    W(f) = W_total · [f − sin(2π·f) / (2π)]   f ∈ [0, 1]

    f = 0 (fully withdrawn) → 0 pcm contribution.
    f = 1 (fully inserted)  → −ROD_WORTH_TOTAL_PCM (maximum absorption).
    Differential worth peaks at f = 0.5 (mid-core, highest neutron importance).

    APPROXIMATION: cosine flux shape assumed uniform; real worth curve is asymmetric.

    Args:
        rod_fraction: insertion fraction [0 = fully withdrawn, 1 = fully inserted]

    Returns:
        rho_rods: rod reactivity contribution [pcm], ≤ 0 (absorbers remove reactivity)
    """
    f = float(max(0.0, min(1.0, rod_fraction)))
    w_magnitude = ROD_WORTH_TOTAL_PCM * (f - math.sin(2.0 * math.pi * f) / (2.0 * math.pi))
    return -w_magnitude  # negative: insertion removes reactivity


def _boron_reactivity_pcm(B_ppm: float) -> float:
    """
    Soluble-boron reactivity referenced to 0 ppm, with nonlinear correction above
    BORON_MAX_PPM. Eq I.1.7

    dRho/dB = -10 pcm/ppm (linear below 2000 ppm).  Above 2000 ppm the marginal
    worth is reduced 10% per 1000 ppm excess (floor 70%) to model self-shielding.
    APPROXIMATION: nonlinear correction empirically motivated (NRC SRP 9.2).

    Return value is always <= 0: boron is a neutron poison.

    Args:
        B_ppm: soluble boron concentration [ppm] (>= 0)

    Returns:
        rho_boron: boron reactivity [pcm], always <= 0
    """
    if B_ppm <= BORON_MAX_PPM:
        rho_dk_k = -BORON_WORTH_MAG * B_ppm
    else:
        # Linear portion up to 2000 ppm
        linear_part_dk_k = -BORON_WORTH_MAG * BORON_MAX_PPM
        excess_ppm = B_ppm - BORON_MAX_PPM
        # APPROXIMATION: 10% worth reduction per 1000 ppm excess; floor at 70%
        nl_factor = max(0.70, 1.0 - 0.10 * excess_ppm / 1000.0)
        rho_dk_k = linear_part_dk_k - BORON_WORTH_MAG * excess_ppm * nl_factor
    return rho_dk_k * 1e5  # dk/k → pcm


# -----------------------------------------------------------------------
# Public API
# -----------------------------------------------------------------------

def reactivity_components_pcm(
    T_fuel_C: float,
    T_mod_C: float,
    void_fraction: float,
    B_ppm: float,
    rod_fraction_inserted: float,
    Xe: float,
    Sm: float,
    burnup_MWdtU: float,
    *,
    rho_excess_dk_k: float = 0.0,
    T_fuel_ref_C: float = T_FUEL_REF,
    T_mod_ref_C: float = T_MOD_REF,
) -> dict[str, float]:
    """
    Per-component reactivity budget. Eq I.1.1c extended with rod S-curve and burnup.

    At hot full power steady state, 'total' equals 0 ± 5 pcm when rho_excess_dk_k
    is set to the rho_bias from build_steady_state() (the fuel excess reactivity
    that criticality-trims Xe/Sm+boron poisons). This satisfies the Phase 1/2 validation.

    Boron worth is referenced to 0 ppm: rho_boron = −10 pcm/ppm × B_ppm, always ≤ 0.
    The corresponding fuel excess at BOC is 15200 pcm (offsets Xe+Sm+boron at B=1200 ppm).

    Args:
        T_fuel_C:              fuel temperature [°C]
        T_mod_C:               moderator (coolant) temperature [°C]
        void_fraction:         core void fraction [dimensionless, 0–1]
        B_ppm:                 soluble boron concentration [ppm]
        rod_fraction_inserted: rod bank insertion [0 = withdrawn, 1 = fully in]
        Xe:                    Xe-135 number density [atoms/cm³]
        Sm:                    Sm-149 number density [atoms/cm³]
        burnup_MWdtU:          fuel burnup since last refueling reset [MWd/tU]
        rho_excess_dk_k:       inherent fuel excess reactivity / criticality bias [dk/k].
                               Pass rho_bias from build_steady_state() to make total = 0
                               at the reference steady state. Default 0.0.
        T_fuel_ref_C:          Doppler reference temperature [°C]
        T_mod_ref_C:           moderator reference temperature [°C]

    Returns:
        dict with keys (all in pcm):
          'fuel_temp'    — Eq I.1.2 Doppler feedback
          'mod_temp'     — Eq I.1.3 moderator temperature feedback
          'void'         — void feedback (zero in single-phase PWR)
          'boron'        — Eq I.1.7 boron worth, always <= 0 (ref to 0 ppm)
          'control_rods' — S-curve rod worth
          'xenon'        — Eq I.1.5c Xe-135 reactivity
          'samarium'     — Eq I.1.6c Sm-149 reactivity
          'burnup'       — linear burnup reactivity (APPROXIMATION)
          'excess'       — fuel inherent excess reactivity / criticality bias
          'total'        — sum of all above components
    """
    # Eq I.1.2 — Doppler (fuel temperature) feedback [dk/k → pcm]; state-dependent α_D
    rho_fuel_temp = alpha_doppler_pcm_C(T_fuel_C, burnup_MWdtU) * (T_fuel_C - T_fuel_ref_C)

    # Eq I.1.3 — Moderator temperature feedback [dk/k → pcm]; state-dependent α_MTC(B)
    rho_mod_temp = alpha_mod_pcm_C(B_ppm, T_mod_C) * (T_mod_C - T_mod_ref_C)

    # Void feedback — zero in normal single-phase PWR operation; retained for completeness
    rho_void = ALPHA_VOID * void_fraction * 1e5

    # Eq I.1.7 — Boron reactivity referenced to 0 ppm (nonlinear above 2000 ppm) [pcm]
    rho_boron = _boron_reactivity_pcm(B_ppm)

    # Control rod S-curve [pcm], ≤ 0
    rho_rods = _rod_worth_s_curve_pcm(rod_fraction_inserted)

    # Eq I.1.5c — Xenon-135 reactivity [dk/k → pcm]
    rho_xenon = -K_XE * Xe * 1e5

    # Eq I.1.6c — Samarium-149 reactivity [dk/k → pcm]
    rho_samarium = -K_SM * Sm * 1e5

    # Burnup reactivity — linear approximation, APPROXIMATION: -0.05 pcm/MWd/tU [pcm]
    rho_burnup = RHO_BURNUP_PCM_PER_MWDTU * burnup_MWdtU

    # Fuel excess reactivity / criticality bias [dk/k → pcm]
    rho_excess = rho_excess_dk_k * 1e5

    total = (
        rho_fuel_temp
        + rho_mod_temp
        + rho_void
        + rho_boron
        + rho_rods
        + rho_xenon
        + rho_samarium
        + rho_burnup
        + rho_excess
    )

    return {
        "fuel_temp": rho_fuel_temp,
        "mod_temp": rho_mod_temp,
        "void": rho_void,
        "boron": rho_boron,
        "control_rods": rho_rods,
        "xenon": rho_xenon,
        "samarium": rho_samarium,
        "burnup": rho_burnup,
        "excess": rho_excess,
        "total": total,
    }


# Waterfall display order (prompt-specified; excess shown separately as the closing bar)
_WATERFALL_ORDER: tuple[str, ...] = (
    "fuel_temp",
    "mod_temp",
    "void",
    "boron",
    "control_rods",
    "xenon",
    "samarium",
    "burnup",
)


def reactivity_waterfall_pcm(
    T_fuel_C: float,
    T_mod_C: float,
    void_fraction: float,
    B_ppm: float,
    rod_fraction_inserted: float,
    Xe: float,
    Sm: float,
    burnup_MWdtU: float,
    *,
    rho_excess_dk_k: float = 0.0,
    T_fuel_ref_C: float = T_FUEL_REF,
    T_mod_ref_C: float = T_MOD_REF,
) -> dict:
    """
    Reactivity waterfall data for a stacked bar-chart. Eq I.1.1c extended.

    Component order (prompt-specified):
      fuel_temp → mod_temp → void → boron → control_rods → xenon → samarium → burnup

    Args:
        (same signature as reactivity_components_pcm)

    Returns:
        dict with:
          'components':  OrderedDict[str, float] — individual pcm per component (prompt order)
          'cumulative':  list[float]             — running sum after each component
          'subtotal':    float                   — sum of the 8 prompt components (excl. excess)
          'excess':      float                   — fuel excess / criticality bias [pcm]
          'grand_total': float                   — total including excess [pcm]
    """
    comps = reactivity_components_pcm(
        T_fuel_C, T_mod_C, void_fraction, B_ppm, rod_fraction_inserted,
        Xe, Sm, burnup_MWdtU,
        rho_excess_dk_k=rho_excess_dk_k,
        T_fuel_ref_C=T_fuel_ref_C,
        T_mod_ref_C=T_mod_ref_C,
    )

    ordered: OrderedDict[str, float] = OrderedDict()
    cumulative: list[float] = []
    running = 0.0
    for key in _WATERFALL_ORDER:
        val = comps[key]
        ordered[key] = val
        running += val
        cumulative.append(running)

    return {
        "components": ordered,
        "cumulative": cumulative,
        "subtotal": running,
        "excess": comps["excess"],
        "grand_total": comps["total"],
    }


def shutdown_margin_pcm(
    T_fuel_C: float,
    T_mod_C: float,
    void_fraction: float,
    B_ppm: float,
    Xe: float,
    Sm: float,
    burnup_MWdtU: float,
    *,
    rho_excess_dk_k: float = 0.0,
) -> SDMResult:
    """
    Shutdown margin under Most Reactive Rod Stuck (MRSS) condition. NRC SRP 4.1

    SDM_gross = −(rho_total_all_rods_in − rho_operating)
    SDM_MRSS  = SDM_gross − ROD_WORTH_SINGLE_MAX_PCM

    Operating reactivity is 0 at steady-state criticality. All rods inserted introduces
    the full rod worth as a negative term; SDM is the resulting subcritical margin (pcm).
    MRSS deducts the highest single-rod worth: the most reactive rod is assumed stuck out.

    Status flags (NRC SRP 4.1 / 10 CFR 50 Appendix A GDC-26):
      NORMAL  : SDM ≥ 1300 pcm
      WARNING : 1000 ≤ SDM < 1300 pcm
      TRIP    : SDM < 1000 pcm

    Args:
        T_fuel_C:        fuel temperature at shutdown state [°C]
        T_mod_C:         moderator temperature [°C]
        void_fraction:   void fraction [dimensionless]
        B_ppm:           boron concentration [ppm]
        Xe:              Xe-135 density [atoms/cm³] (may be shutdown-peak value)
        Sm:              Sm-149 density [atoms/cm³] (builds up after shutdown)
        burnup_MWdtU:    fuel burnup [MWd/tU]
        rho_excess_dk_k: criticality bias from build_steady_state() [dk/k]

    Returns:
        SDMResult with sdm_pcm, sdm_gross_pcm, mrss_worth_pcm, and status.
    """
    comps_all_in = reactivity_components_pcm(
        T_fuel_C, T_mod_C, void_fraction, B_ppm,
        rod_fraction_inserted=1.0,
        Xe=Xe, Sm=Sm,
        burnup_MWdtU=burnup_MWdtU,
        rho_excess_dk_k=rho_excess_dk_k,
    )
    # rho_operating = 0 at critical steady state
    # rho_all_in is strongly negative (rods fully inserted); negate to get positive SDM
    sdm_gross = -comps_all_in["total"]
    sdm = sdm_gross - ROD_WORTH_SINGLE_MAX_PCM

    if sdm < SHUTDOWN_MARGIN_MIN_PCM:
        status = SDMStatus.TRIP
    elif sdm < SDM_WARNING_PCM:
        status = SDMStatus.WARNING
    else:
        status = SDMStatus.NORMAL

    return SDMResult(
        sdm_pcm=sdm,
        sdm_gross_pcm=sdm_gross,
        mrss_worth_pcm=ROD_WORTH_SINGLE_MAX_PCM,
        status=status,
    )


def temperature_defect_pcm(T_cold_C: float = T_COLD_ZERO_POWER_C) -> dict[str, float]:
    """
    Temperature reactivity defect from cold zero-power to hot full-power reference. Eq LF.2

    delta_rho_temp = rho_D(HFP) + rho_mod(HFP) − [rho_D(CZP) + rho_mod(CZP)]
                   = alpha_D·(T_fuel_ref − T_cold) + alpha_mod·(T_mod_ref − T_cold)

    Negative: the reactor is less reactive at hot full power than at cold zero power.
    This defect must be compensated by boron letdown as the reactor heats up from cold.

    Typical values (at T_cold = 20 °C):
      Doppler defect:   ~1600 pcm  (fuel rises from 20 → 600 °C)
      Moderator defect: ~5800 pcm  (moderator rises from 20 → 310 °C)
      Total:            ~7400 pcm  (hot FP is less reactive than cold ZP)

    SPEC note [LF.2]: "ρ_power_defect ≈ −1500 to −2000 pcm" refers to the narrower
    hot-zero-power → hot-full-power power defect, not the full cold-to-HFP range.

    Args:
        T_cold_C: cold zero-power reference temperature [°C] (default: 20 °C)

    Returns:
        dict with keys (all in pcm):
          'doppler_defect':   Doppler (fuel temp) component, negative
          'moderator_defect': moderator temp component, negative
          'total_defect':     sum, negative
          'T_cold_C':         cold reference temperature used [°C]
          'T_fuel_hot_C':     hot full-power fuel reference temperature [°C]
          'T_mod_hot_C':      hot full-power moderator reference temperature [°C]
    """
    # Eq I.1.2 applied between hot and cold states [dk/k → pcm]
    doppler_defect = ALPHA_DOPPLER * (T_FUEL_REF - T_cold_C) * 1e5
    # Eq I.1.3 applied between hot and cold states [dk/k → pcm]
    moderator_defect = ALPHA_MOD * (T_MOD_REF - T_cold_C) * 1e5
    total_defect = doppler_defect + moderator_defect

    return {
        "doppler_defect": doppler_defect,
        "moderator_defect": moderator_defect,
        "total_defect": total_defect,
        "T_cold_C": T_cold_C,
        "T_fuel_hot_C": T_FUEL_REF,
        "T_mod_hot_C": T_MOD_REF,
    }


def rod_worth_status(rod_fraction_inserted: float) -> dict[str, float]:
    """
    Control rod worth accounting at the current insertion fraction.

    Args:
        rod_fraction_inserted: rod bank insertion fraction [0 = withdrawn, 1 = fully in]

    Returns:
        dict with keys:
          'total_worth_pcm':     all-rods-in worth (magnitude) [pcm]
          'inserted_worth_pcm':  worth currently inserted (magnitude) [pcm]
          'available_worth_pcm': additional negative worth available by fully inserting [pcm]
          'fraction_inserted':   clipped insertion fraction [dimensionless]
          'pct_available':       available worth as % of total [%]
    """
    f = float(max(0.0, min(1.0, rod_fraction_inserted)))
    total = ROD_WORTH_TOTAL_PCM
    inserted = abs(_rod_worth_s_curve_pcm(f))   # magnitude
    available = total - inserted
    pct_available = 100.0 * available / total if total > 0.0 else 0.0

    return {
        "total_worth_pcm": total,
        "inserted_worth_pcm": inserted,
        "available_worth_pcm": available,
        "fraction_inserted": f,
        "pct_available": pct_available,
    }


def find_critical_boron(
    T_fuel_C: float,
    T_mod_C: float,
    void_fraction: float,
    rod_fraction_inserted: float,
    Xe: float,
    Sm: float,
    burnup_MWdtU: float,
    *,
    rho_excess_dk_k: float = 0.0,
    T_fuel_ref_C: float = T_FUEL_REF,
    T_mod_ref_C: float = T_MOD_REF,
) -> tuple[float | None, str]:
    """
    Find critical boron concentration (k=1) via root-finding on reactivity_components_pcm(). Eq I.1.7

    Uses the unified reactivity path — no separate reactivity calculation.
    Solves for B_ppm in [0, BORON_MAX_PPM] such that total reactivity = 0.

    Increasing boron → more negative reactivity, so the residual is monotonically
    decreasing in B_ppm; brentq is guaranteed to converge when a root exists.

    Args:
        T_fuel_C:              fuel temperature [°C]
        T_mod_C:               moderator temperature [°C]
        void_fraction:         core void fraction [dimensionless]
        rod_fraction_inserted: control rod insertion [0=withdrawn, 1=fully in]
        Xe:                    Xe-135 number density [atoms/cm³]
        Sm:                    Sm-149 number density [atoms/cm³]
        burnup_MWdtU:          burnup [MWd/tU]
        rho_excess_dk_k:       criticality bias from build_steady_state() [dk/k]
        T_fuel_ref_C:          Doppler reference temperature [°C]
        T_mod_ref_C:           moderator reference temperature [°C]

    Returns:
        (B_crit_ppm, status):
          B_crit_ppm — critical boron [ppm]; None if no physical solution
          status     — "ok"                     : solution in [0, BORON_MAX_PPM]
                       "infeasible_subcritical"  : subcritical even at 0 ppm boron
                       "infeasible_supercritical": supercritical even at BORON_MAX_PPM
    """
    def _residual(B_ppm: float) -> float:
        return reactivity_components_pcm(
            T_fuel_C, T_mod_C, void_fraction, B_ppm, rod_fraction_inserted,
            Xe, Sm, burnup_MWdtU,
            rho_excess_dk_k=rho_excess_dk_k,
            T_fuel_ref_C=T_fuel_ref_C,
            T_mod_ref_C=T_mod_ref_C,
        )["total"]

    _TOL = 0.5  # pcm — boundary tolerance for floating-point near-zero residuals

    rho_at_zero = _residual(0.0)
    rho_at_max = _residual(BORON_MAX_PPM)

    # Handle exact (or near-exact) boundary solutions before calling brentq,
    # which requires strictly opposite signs at the endpoints.
    if abs(rho_at_zero) <= _TOL:
        return 0.0, "ok"
    if abs(rho_at_max) <= _TOL:
        return float(BORON_MAX_PPM), "ok"
    if rho_at_zero < 0.0:
        return None, "infeasible_subcritical"
    if rho_at_max > 0.0:
        return None, "infeasible_supercritical"

    B_crit = brentq(_residual, 0.0, BORON_MAX_PPM, xtol=0.1, rtol=1e-6)
    return float(B_crit), "ok"


def find_critical_rod_fraction(
    T_fuel_C: float,
    T_mod_C: float,
    void_fraction: float,
    B_ppm: float,
    Xe: float,
    Sm: float,
    burnup_MWdtU: float,
    *,
    rho_excess_dk_k: float = 0.0,
    T_fuel_ref_C: float = T_FUEL_REF,
    T_mod_ref_C: float = T_MOD_REF,
) -> tuple[float | None, str]:
    """
    Find critical rod insertion fraction (k=1) via root-finding on reactivity_components_pcm(). Eq I.1.1c

    Fallback when boron alone cannot achieve criticality. Solves for rod_fraction ∈ [0, 1].
    Increasing rod insertion → more negative reactivity (monotonically decreasing residual).

    Args:
        T_fuel_C:       fuel temperature [°C]
        T_mod_C:        moderator temperature [°C]
        void_fraction:  void fraction [dimensionless]
        B_ppm:          soluble boron concentration [ppm]
        Xe:             Xe-135 number density [atoms/cm³]
        Sm:             Sm-149 number density [atoms/cm³]
        burnup_MWdtU:   burnup [MWd/tU]
        rho_excess_dk_k: criticality bias [dk/k]
        T_fuel_ref_C:   Doppler reference temperature [°C]
        T_mod_ref_C:    moderator reference temperature [°C]

    Returns:
        (rod_frac_crit, status):
          rod_frac_crit — critical rod insertion [0–1]; None if no physical solution
          status        — "ok"                     : solution in [0, 1]
                         "infeasible_subcritical"  : subcritical even at rods fully withdrawn
                         "infeasible_supercritical": supercritical even at full insertion
    """
    def _residual(rod_frac: float) -> float:
        return reactivity_components_pcm(
            T_fuel_C, T_mod_C, void_fraction, B_ppm, rod_frac,
            Xe, Sm, burnup_MWdtU,
            rho_excess_dk_k=rho_excess_dk_k,
            T_fuel_ref_C=T_fuel_ref_C,
            T_mod_ref_C=T_mod_ref_C,
        )["total"]

    _TOL = 0.5  # pcm — boundary tolerance for floating-point near-zero residuals

    rho_withdrawn = _residual(0.0)
    rho_full_in = _residual(1.0)

    if abs(rho_withdrawn) <= _TOL:
        return 0.0, "ok"
    if abs(rho_full_in) <= _TOL:
        return 1.0, "ok"
    if rho_withdrawn < 0.0:
        return None, "infeasible_subcritical"
    if rho_full_in > 0.0:
        return None, "infeasible_supercritical"

    rod_frac_crit = brentq(_residual, 0.0, 1.0, xtol=1e-4, rtol=1e-6)
    return float(rod_frac_crit), "ok"


def validate_hfp_critical(
    rho_bias_dk_k: float,
    Xe_eq: float,
    Sm_eq: float,
    B_ppm: float = B_REF,
    T_fuel_C: float = T_FUEL_REF,
    T_mod_C: float = T_MOD_REF,
    rod_fraction_inserted: float = 0.0,
    burnup_MWdtU: float = 0.0,
) -> tuple[bool, float]:
    """
    Validation: rho_total = 0 ± 5 pcm at hot full power steady state. Phase 1/2.

    Uses the solver's criticality bias (rho_bias from build_steady_state) as the
    fuel excess reactivity that compensates equilibrium Xe/Sm poisons.
    At the reference operating point all feedback terms are zero, so the sum is:
      rho_Xe + rho_Sm + rho_excess = 0 (by construction of the bias).

    Args:
        rho_bias_dk_k:         criticality bias from build_steady_state() [dk/k]
        Xe_eq:                 equilibrium Xe-135 density [atoms/cm³]
        Sm_eq:                 equilibrium Sm-149 density [atoms/cm³]
        B_ppm:                 boron concentration [ppm] (default: B_REF = 1200 ppm)
        T_fuel_C:              fuel temperature [°C] (default: T_FUEL_REF)
        T_mod_C:               moderator temperature [°C] (default: T_MOD_REF)
        rod_fraction_inserted: rod insertion fraction [dimensionless] (default: 0)
        burnup_MWdtU:          fuel burnup [MWd/tU] (default: 0)

    Returns:
        (passed, total_pcm):
          passed     — True if |total_pcm| ≤ 5.0
          total_pcm  — computed rho_total [pcm]
    """
    # The ODE total is: rho_static + _RHO_EXCESS_DK_K + rho_bias.
    # _RHO_EXCESS_DK_K is dynamically calibrated in solvers/short_scale to zero the static
    # reactivity at BOC/HFP — it includes HFP Doppler+mod terms not in RHO_EXCESS_BOC_PCM.
    # Lazy import avoids a solver→physics circular dependency while using the correct value.
    from solvers.short_scale import _RHO_EXCESS_DK_K as _rho_excess_ode
    comps = reactivity_components_pcm(
        T_fuel_C, T_mod_C, 0.0, B_ppm, rod_fraction_inserted,
        Xe_eq, Sm_eq, burnup_MWdtU,
        rho_excess_dk_k=_rho_excess_ode + rho_bias_dk_k,
    )
    total = comps["total"]
    passed = abs(total) <= 5.0
    return passed, total
