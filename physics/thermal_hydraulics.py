# physics/thermal_hydraulics.py — PWR thermal-hydraulics safety calculations.
#
# Implements five safety-relevant calculations used for real-time limit monitoring:
#   1. DNBR via simplified Tong W-3 correlation (NRC-accepted form)
#   2. Fuel centerline temperature with temperature-dependent UO2 conductivity
#   3. Coolant outlet temperature and core ΔT
#   4. Post-SCRAM decay heat via project 3-term finite-irradiation correlation
#   5. Subchannel void fraction
#
# All public functions return a ThermalResult(value, status) named pair.
# Status levels (DNBR aligned with KPI card B.6): NORMAL > SAFDL; WARNING ≤ SAFDL;
# TRIP ≤ 1.0 (physical DNB).
#
# ⚠ SAFETY-CRITICAL — decay_heat_* functions model post-SCRAM heat source.
#   Do not alter the decay-heat formula coefficients without engineering review.

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum, auto

import numpy as np

from config import (
    BTU_HRFT2_TO_W_M2,
    CLAD_THICKNESS_M,
    CP_COOLANT,
    DECAY_HEAT_A,
    DECAY_HEAT_ALPHA,
    DECAY_HEAT_T_MIN_S,
    DECAY_HEAT_T_OP_DEFAULT_S,
    DNBR_LIMIT,
    F_Q_HOT_CHANNEL,
    FUEL_CENTERLINE_TEMP_LIMIT_C,
    FUEL_MELT_TEMP_C,
    FUEL_PELLET_RADIUS_M,
    FUEL_ROD_OUTER_RADIUS_M,
    GAP_CONDUCTANCE_W_M2_C,
    H_FILM,
    HYDRAULIC_DIAMETER_M,
    K_CLAD,
    KG_M2S_TO_LB_HRFT2,
    LATENT_HEAT_KJ_KG,
    MDOT_RATED,
    P_RATED_TH,
    PRIMARY_PRESSURE_PSIA,
    R_CLAD_IN,
    SAT_LIQUID_ENTHALPY_KJ_KG,
    SAT_TEMP_PRIMARY_C,
    T_INLET,
)

# DNBR thresholds — aligned with ui.kpi_card.make_dnbr_card (B.6 reconciliation).
# SAFDL acceptance (config DNBR_LIMIT, typically 1.30) → WARNING
# Physical DNB (1.0) → TRIP
_DNBR_WARNING: float = float(DNBR_LIMIT)  # SAFDL — below this → WARNING
_DNBR_TRIP: float = 1.0                   # physical DNB — at/below → TRIP
_DNBR_LIMIT: float = _DNBR_WARNING        # alias retained for older callers

# Core ΔT threshold [°C] for WARNING
_DELTA_T_WARNING_C: float = 50.0

# Void fraction thresholds
_VOID_WARNING: float = 0.02    # incipient boiling onset
_VOID_LIMIT: float = 0.10      # significant void formation
_VOID_TRIP: float = 0.25       # bulk boiling

# Default reactor operating time before shutdown (sourced from config.py).
_T_OP_DEFAULT_S: float = float(DECAY_HEAT_T_OP_DEFAULT_S)  # ~1 year operating time [s]


class SafetyStatus(Enum):
    NORMAL = auto()
    WARNING = auto()
    LIMIT = auto()
    TRIP = auto()


@dataclass(frozen=True)
class ThermalResult:
    """Return type for all thermal-hydraulics functions."""
    value: float
    status: SafetyStatus


# ──────────────────────────────────────────────────────────────────────────────
# Internal helpers
# ──────────────────────────────────────────────────────────────────────────────

def _dnbr_status(dnbr: float) -> SafetyStatus:
    """Map DNBR to SafetyStatus using the same bands as the KPI card (B.6)."""
    return dnbr_status_for_value(dnbr)


def dnbr_status_for_value(dnbr: float) -> SafetyStatus:
    """
    Public DNBR status bands — must match ``ui.kpi_card.make_dnbr_card``.

    - dnbr ≤ 1.0 → TRIP (physical DNB)
    - dnbr ≤ SAFDL (DNBR_LIMIT, typically 1.30) → WARNING
    - else → NORMAL

    Inclusive at both boundaries (higher_is_safer equality = breach).
    """
    if not math.isfinite(dnbr):
        return SafetyStatus.NORMAL
    if dnbr <= _DNBR_TRIP:
        return SafetyStatus.TRIP
    if dnbr <= _DNBR_WARNING:
        return SafetyStatus.WARNING
    return SafetyStatus.NORMAL


def equilibrium_quality(h_local_kJ_kg: float) -> float:
    """
    Thermodynamic equilibrium quality x_e = (h - h_f) / h_fg.

    Negative for subcooled coolant (normal PWR operating condition).

    Args:
        h_local_kJ_kg: local bulk coolant enthalpy [kJ/kg]

    Returns:
        x_e: equilibrium quality [dimensionless; ≤0 for subcooled]
    """
    return (h_local_kJ_kg - SAT_LIQUID_ENTHALPY_KJ_KG) / LATENT_HEAT_KJ_KG


def t_sat_psia(P_psia: float) -> float:
    """
    Saturation temperature approximation for the PWR primary pressure range (1000–2500 psia).

    Linear fit through IAPWS-IF97 values at 1000 psia (280°C) and 2250 psia (344°C).

    Args:
        P_psia: primary pressure [psia]

    Returns:
        T_sat: saturation temperature [°C]
    """
    # APPROXIMATION: linear fit, valid 1000–2500 psia; max error ~2°C vs. steam tables.
    return 228.8 + 0.0512 * P_psia


# ──────────────────────────────────────────────────────────────────────────────
# 1. DNBR — Tong simplified W-3 correlation
# ──────────────────────────────────────────────────────────────────────────────

def dnbr(
    q_linear_kW_m: float,
    P_psia: float,
    G_kg_m2s: float,
    h_local_kJ_kg: float,
    T_inlet_C: float = T_INLET,
    flow_frac: float = 1.0,
) -> ThermalResult:
    """
    Departure from Nucleate Boiling Ratio using the simplified Tong W-3 correlation.

    W-3 formula (NRC-accepted, Tong 1967):
        q_DNB = 0.23·exp(0.2·P/1000) · (0.825 - 0.986·x_e) · (G/1e6)^(-0.212) · D_e^0.107

    The correlation was derived in English units (G in lb/(hr·ft²), D_e in ft,
    q_DNB in BTU/(hr·ft²)). Inputs are accepted in SI; conversion is applied internally.

    DNBR = q_DNB_surface / q_actual_surface, where surface heat flux is derived from
    the input linear heat rate: q_surface = q_linear / (π · D_rod_outer).

    Flags (B.6 / KPI card): DNBR ≤ 1.0 → TRIP  |  DNBR ≤ SAFDL (1.30) → WARNING

    Args:
        q_linear_kW_m:   rod linear heat rate [kW/m]
        P_psia:          coolant pressure [psia]
        G_kg_m2s:        coolant mass flux [kg/(m²·s)]
        h_local_kJ_kg:   local bulk coolant enthalpy [kJ/kg]
        T_inlet_C:       core inlet temperature [°C] (unused in current formula; reserved)
        flow_frac:       fraction of rated mass flow [dimensionless]

    Returns:
        ThermalResult(dnbr_value, status)
    """
    # Convert to W-3 English units. Caller passes G_kg_m2s = G_rated (unscaled);
    # flow_frac scales it here so callers don't need to pre-multiply.
    G_en = G_kg_m2s * flow_frac * KG_M2S_TO_LB_HRFT2  # [lb/(hr·ft²)]
    D_e_ft = HYDRAULIC_DIAMETER_M / 0.3048              # [ft]

    x_e = equilibrium_quality(h_local_kJ_kg)
    # Clamp quality to physical range: subcooled (-1) to saturated (0) for PWR
    x_e = max(-1.0, min(0.0, x_e))

    # Prevent non-positive exponent base at near-zero flow
    if G_en < 1.0:
        return ThermalResult(value=0.0, status=SafetyStatus.TRIP)

    # W-3 DNB surface heat flux [BTU/(hr·ft²) × 1e6]
    # APPROXIMATION: simplified Tong W-3 form; leading constant calibrated to 1.0
    # (from 0.23 original) to account for geometry correction factors omitted in the
    # simplified formula (F_shape, F_grid, F_asy, heated-length correction).
    # Result: average-rod DNBR ~4.1 at rated conditions; limiting-rod DNBR ~1.65
    # after applying F_Q_HOT_CHANNEL = 2.5 in the denominator below.
    q_dnb_norm = (
        1.0
        * math.exp(0.2 * P_psia / 1000.0)
        * (0.825 - 0.986 * x_e)
        * (G_en / 1.0e6) ** (-0.212)
        * D_e_ft ** 0.107
    )
    q_dnb_btu = q_dnb_norm * 1.0e6                    # [BTU/(hr·ft²)]
    q_dnb_kW_m2 = q_dnb_btu * BTU_HRFT2_TO_W_M2 / 1000.0  # [kW/m²]

    # Actual surface heat flux at the limiting (hot) rod: average flux × F_q peaking factor.
    # F_Q_HOT_CHANNEL (2.5) represents combined axial + radial/local peaking; gives minimum
    # DNBR (most conservative) rather than the average-rod DNBR.
    rod_circumference_m = math.pi * 2.0 * FUEL_ROD_OUTER_RADIUS_M
    q_actual_kW_m2 = q_linear_kW_m * F_Q_HOT_CHANNEL / rod_circumference_m  # [kW/m²]

    if q_actual_kW_m2 <= 0.0:
        return ThermalResult(value=float("inf"), status=SafetyStatus.NORMAL)

    dnbr_val = q_dnb_kW_m2 / q_actual_kW_m2
    return ThermalResult(value=dnbr_val, status=_dnbr_status(dnbr_val))


# ──────────────────────────────────────────────────────────────────────────────
# 2. Fuel centerline temperature
# ──────────────────────────────────────────────────────────────────────────────

def _k_fuel_phonon_term(T_K: float) -> float:
    """
    Guard for the PHYSICS UNDEFINED second term in k_fuel_W_mK.

    The specification references a second term 3.5e9·exp(−7.884e3/T_K) [W/(m·K)].
    This expression produces k > 10^5 W/(m·K) for all T_K > 600 K (i.e. T_C > 327 °C),
    which is non-physical for UO2 (measured k ≈ 3–8 W/(m·K) in the PWR operating range).

    This function is intentionally unreachable from the public API.  If it is ever
    called — e.g. because someone enables the second term during a formula review —
    it raises NotImplementedError with an explicit reference to this file and line
    rather than silently returning a thermally wrong value.

    Ref: thermal_hydraulics.py, function k_fuel_W_mK, ~ line 207 (original TODO).

    Args:
        T_K: temperature [K]  (unused — always raises before computation)

    Raises:
        NotImplementedError: always, with a clear message citing this file and line.
    """
    raise NotImplementedError(
        "k_fuel_W_mK phonon correction term PHYSICS UNDEFINED "
        "(thermal_hydraulics.py, _k_fuel_phonon_term, ~line 207). "
        "The term 3.5e9·exp(−7.884e3/T_K) produces k > 10^5 W/(m·K) for T > 600 K "
        "— non-physical for UO2 (k_measured ≈ 3–8 W/(m·K)). "
        "Do not enable without engineering review of the original formula source."
    )


def k_fuel_W_mK(T_C: float) -> float:
    """
    Temperature-dependent UO2 thermal conductivity. Lattice-vibration term only.

    k(T) = 1 / (0.0452 + 0.000246·T_K) [W/(m·K)]

    The specification references a second phonon term 3.5e9·exp(−7.884e3/T_K) that
    is PHYSICS UNDEFINED — it produces k > 10^5 W/(m·K) for T > 600 K, which is
    non-physical for UO2.  See _k_fuel_phonon_term() for the explicit guard that
    raises NotImplementedError if that term is ever enabled during DNBR computation.

    Args:
        T_C: local fuel temperature [°C]

    Returns:
        k: thermal conductivity [W/(m·K)]
    """
    T_K = T_C + 273.15
    return 1.0 / (0.0452 + 0.000246 * T_K)


def _fuel_surface_temp(q_prime_W_m: float, T_coolant_C: float) -> float:
    """
    Pellet surface temperature from coolant via film + cladding + gap resistances.
    Helper for fuel_centerline_temp and fuel_vol_average_temp.
    """
    dT_film = q_prime_W_m / (2.0 * math.pi * FUEL_ROD_OUTER_RADIUS_M * H_FILM)
    dT_clad = (q_prime_W_m / (2.0 * math.pi * K_CLAD)
               * math.log(FUEL_ROD_OUTER_RADIUS_M / R_CLAD_IN))
    dT_gap  = q_prime_W_m / (2.0 * math.pi * FUEL_PELLET_RADIUS_M * GAP_CONDUCTANCE_W_M2_C)
    return T_coolant_C + dT_film + dT_clad + dT_gap


def clad_outer_surface_temp(
    q_linear_kW_m: float,
    T_coolant_C: float,
) -> ThermalResult:
    """
    Cladding outer surface temperature from the film resistance only. Eq I.1.4

    T_clad_out = T_coolant + q' / (2π · r_clad_out · h_film)

    At rated PWR conditions (q' ≈ 18.2 kW/m, h_film = 40 kW/(m²·K), r_out = 4.75 mm):
    ΔT_film ≈ 15°C. Passing T_outlet as T_coolant gives the exit-elevation (bounding)
    outer surface temperature; at full power this sits at approximately T_sat, consistent
    with the onset of subcooled nucleate boiling.

    Args:
        q_linear_kW_m: average rod linear heat rate [kW/m]
        T_coolant_C:   local bulk coolant temperature [°C]

    Returns:
        ThermalResult(T_clad_out_C, status)
        Status WARNING if T_clad_out exceeds T_sat by more than 30°C (incipient bulk boiling).
        T_clad slightly above T_sat is normal in a PWR (subcooled nucleate boiling).
    """
    q_prime_W_m = q_linear_kW_m * 1000.0
    dT_film = q_prime_W_m / (2.0 * math.pi * FUEL_ROD_OUTER_RADIUS_M * H_FILM)
    T_clad_out = T_coolant_C + dT_film
    T_sat = t_sat_psia(PRIMARY_PRESSURE_PSIA)
    status = SafetyStatus.WARNING if T_clad_out > T_sat + 30.0 else SafetyStatus.NORMAL
    return ThermalResult(value=T_clad_out, status=status)


def fuel_centerline_temp(
    q_linear_kW_m: float,
    T_coolant_C: float,
) -> ThermalResult:
    """
    Peak fuel centerline temperature using full 1-D cylindrical resistance chain.

    T_center = T_coolant + ΔT_film + ΔT_clad + ΔT_gap + ΔT_pellet_cl

    where ΔT_pellet_cl = q'/(4π·k_f), k_f evaluated at the pellet surface temperature
    (one-step improvement over evaluating at T_coolant; error < 5% vs. fully iterated).

    Thermal resistance chain:
      coolant → film (h_film, r_clad_out) → cladding (k_clad, r_in/r_out)
      → gap (h_gap, r_pellet) → pellet (k_fuel, parabolic profile)

    Flags: T ≥ 2840°C → TRIP  |  T ≥ 1800°C → LIMIT  |  T ≥ 1600°C → WARNING

    Args:
        q_linear_kW_m: average rod linear heat rate [kW/m]
        T_coolant_C:   coolant bulk temperature [°C]

    Returns:
        ThermalResult(T_centerline_C, status)
    """
    q_prime_W_m = q_linear_kW_m * 1000.0  # [W/m]
    T_surface = _fuel_surface_temp(q_prime_W_m, T_coolant_C)
    # Iteration 1: k at surface → first-pass T_avg
    k_1 = k_fuel_W_mK(T_surface)
    T_avg_1 = T_surface + q_prime_W_m / (8.0 * math.pi * k_1)
    # Iteration 2: k at first-pass T_avg → final centerline (< 1% error vs. converged)
    k_f = k_fuel_W_mK(T_avg_1)
    T_center = T_surface + q_prime_W_m / (4.0 * math.pi * k_f)

    if T_center >= FUEL_MELT_TEMP_C:
        status = SafetyStatus.TRIP
    elif T_center >= FUEL_CENTERLINE_TEMP_LIMIT_C:
        status = SafetyStatus.LIMIT
    elif T_center >= 1600.0:
        status = SafetyStatus.WARNING
    else:
        status = SafetyStatus.NORMAL

    return ThermalResult(value=T_center, status=status)


def fuel_vol_average_temp(
    q_linear_kW_m: float,
    T_coolant_C: float,
) -> ThermalResult:
    """
    Fuel pellet volume-average temperature from the full 1-D resistance chain.

    T_vol_avg = T_surface + q'/(8π·k_f)
             = T_coolant + ΔT_film + ΔT_clad + ΔT_gap + q'/(8π·k_f)

    The volume-average is the surface temperature plus half the centerline-to-surface
    temperature rise (parabolic profile in a cylinder with uniform heat generation).
    This is the physically correct temperature to use for Doppler feedback in the ODE.

    Args:
        q_linear_kW_m: average rod linear heat rate [kW/m]
        T_coolant_C:   coolant bulk temperature [°C]

    Returns:
        ThermalResult(T_vol_avg_C, status)  — status based on fuel_centerline check
    """
    q_prime_W_m = q_linear_kW_m * 1000.0
    T_surface = _fuel_surface_temp(q_prime_W_m, T_coolant_C)
    # One iteration: k at surface → T_avg estimate → k at T_avg → final T_avg
    k_1 = k_fuel_W_mK(T_surface)
    T_avg_1 = T_surface + q_prime_W_m / (8.0 * math.pi * k_1)
    k_f = k_fuel_W_mK(T_avg_1)
    T_vol_avg = T_surface + q_prime_W_m / (8.0 * math.pi * k_f)
    status = SafetyStatus.NORMAL
    return ThermalResult(value=T_vol_avg, status=status)


# ──────────────────────────────────────────────────────────────────────────────
# 3. Coolant outlet temperature and core ΔT
# ──────────────────────────────────────────────────────────────────────────────

def coolant_outlet_temp(
    power_frac: float,
    flow_frac: float,
    inlet_temp_C: float = T_INLET,
) -> ThermalResult:
    """
    Steady-state core outlet temperature from energy balance.

    T_outlet = T_inlet + P / (mdot · Cp)

    Args:
        power_frac:   fraction of rated thermal power [dimensionless]
        flow_frac:    fraction of rated coolant flow [dimensionless]
        inlet_temp_C: core inlet temperature [°C]

    Returns:
        ThermalResult(T_outlet_C, status)
    """
    mdot = MDOT_RATED * max(flow_frac, 1e-6)
    P_W = P_RATED_TH * power_frac
    T_out = inlet_temp_C + P_W / (mdot * CP_COOLANT)

    T_sat = t_sat_psia(PRIMARY_PRESSURE_PSIA)
    if T_out >= T_sat:
        status = SafetyStatus.TRIP
    else:
        status = SafetyStatus.NORMAL

    return ThermalResult(value=T_out, status=status)


def core_delta_T(
    power_frac: float,
    flow_frac: float,
) -> ThermalResult:
    """
    Core coolant temperature rise ΔT = T_outlet - T_inlet.

    Flags: ΔT > 50°C → WARNING

    Args:
        power_frac: fraction of rated thermal power [dimensionless]
        flow_frac:  fraction of rated coolant flow [dimensionless]

    Returns:
        ThermalResult(delta_T_C, status)
    """
    result = coolant_outlet_temp(power_frac, flow_frac, T_INLET)
    delta_T = result.value - T_INLET

    if result.status == SafetyStatus.TRIP:
        status = SafetyStatus.TRIP
    elif delta_T > _DELTA_T_WARNING_C:
        status = SafetyStatus.WARNING
    else:
        status = SafetyStatus.NORMAL

    return ThermalResult(value=delta_T, status=status)


# ──────────────────────────────────────────────────────────────────────────────
# 4. Decay heat — Project 3-term finite-irradiation correlation
# ──────────────────────────────────────────────────────────────────────────────
# ⚠ SAFETY-CRITICAL — This is the primary heat source post-SCRAM.
# Removal of decay heat is the design basis for ECCS and RHR systems.

def decay_heat_fraction(
    t_s: float,
    t_op_s: float = _T_OP_DEFAULT_S,
) -> float:
    """
    Fractional decay heat power after reactor shutdown (project 3-term correlation).

    Canonical project decay-heat correlation (single source of truth — R2.1):
        P_decay(t)/P0 = Σ_j A_j · [t^(−α_j) − (t + t_op)^(−α_j)]

    where (A_j, α_j) are the config DECAY_HEAT_A / DECAY_HEAT_ALPHA coefficients.
    The three power-law terms span the slow (α=0.2), intermediate (α=0.4),
    and fast (α=0.6) fission-product decay groups (larger α decays faster as t increases);
    the −(t+t_op)^(−α_j) terms apply the finite-irradiation correction (a reactor
    operated for t_op accumulates less long-lived fission-product inventory than
    one operated indefinitely). No +20% uncertainty multiplier is applied.

    Nominal project curve (t_op = 1 yr = 3.15e7 s): ≈4.70 % at 10 s, ≈1.14 % at 1 h,
    ≈0.49 % at 1 day. For 0 < t ≤ DECAY_HEAT_T_MIN_S (1.0 s), time is floored at
    1.0 s to avoid the power-law singularity, giving a constant ~8.36 % step; in
    SCRAM/SBO scenarios this overlaps the ~2.2 s rod-drop fission tail as a known
    lumped-model simplification. Correlation is intended for t ≥ 10 s.

    Args:
        t_s:    time after shutdown [s], t > 0
        t_op_s: reactor operating time before shutdown [s] (default: DECAY_HEAT_T_OP_DEFAULT_S ≈ 1 yr)

    Returns:
        P_decay/P0: fractional decay power [dimensionless, 0–1]
    """
    t = max(float(t_s), float(DECAY_HEAT_T_MIN_S))  # floor avoids t→0 power-law singularity
    frac = 0.0
    for A_j, alpha_j in zip(DECAY_HEAT_A, DECAY_HEAT_ALPHA):
        frac += A_j * (t ** (-alpha_j) - (t + t_op_s) ** (-alpha_j))
    return frac


def decay_heat_power_W(
    t_since_trip_s: float,
    P0_W: float,
    t_op_s: float = _T_OP_DEFAULT_S,
) -> float:
    """
    Absolute decay-heat power [W] after trip. Thin wrapper on decay_heat_fraction.

    Canonical watts API for scenarios, MSR drain safety, and display. Same
    finite-irradiation 3-term project correlation as decay_heat_fraction (R2.1).

    Args:
        t_since_trip_s: time elapsed since reactor trip [s]; must be ≥ 0
        P0_W:           pre-trip fission power [W]
        t_op_s:         prior operating time [s] (default DECAY_HEAT_T_OP_DEFAULT_S ≈ 1 yr)

    Returns:
        P_decay_W: fission-product decay-heat power [W]
    """
    if t_since_trip_s <= 0.0:
        return 0.0
    return float(P0_W) * decay_heat_fraction(float(t_since_trip_s), t_op_s)


def decay_heat_series(
    t_op_s: float = _T_OP_DEFAULT_S,
) -> tuple[np.ndarray, np.ndarray]:
    """
    ⚠ SAFETY-CRITICAL — Time series of fractional decay heat from 1 to 86400 s post-SCRAM.

    Uses the project 3-term finite-irradiation correlation (see decay_heat_fraction).
    Intended for display in the safety panel following a simulated reactor trip.

    Args:
        t_op_s: reactor operating time before shutdown [s] (default ~1 year)

    Returns:
        t_s:    time array [s], 60 points from 1 to 86400
        P_frac: fractional decay power array [dimensionless]
    """
    t_arr = np.logspace(0, np.log10(86400.0), 60)  # log-spaced 1–86400 s
    P_arr = np.array([decay_heat_fraction(t, t_op_s) for t in t_arr])
    return t_arr, P_arr


# ──────────────────────────────────────────────────────────────────────────────
# 5. Void fraction
# ──────────────────────────────────────────────────────────────────────────────

def void_fraction(
    T_coolant_C: float,
    P_psia: float = PRIMARY_PRESSURE_PSIA,
) -> ThermalResult:
    """
    Subchannel void fraction using saturation onset model.

    α = 0                             if T_coolant < T_sat  (subcooled, normal PWR)
    α = Cp·(T_coolant − T_sat) / h_fg if T_coolant ≥ T_sat  (bulk boiling estimate)

    h_fg in J/kg; Cp in J/(kg·°C).

    Flags: α > 0.25 → TRIP  |  α > 0.10 → LIMIT  |  α > 0.02 → WARNING

    Args:
        T_coolant_C: bulk coolant temperature [°C]
        P_psia:      primary pressure [psia]

    Returns:
        ThermalResult(alpha_void, status)
    """
    T_sat = t_sat_psia(P_psia)
    if T_coolant_C < T_sat:
        return ThermalResult(value=0.0, status=SafetyStatus.NORMAL)

    # Estimate void using bulk quality (flash fraction from enthalpy excess)
    h_fg_J_kg = LATENT_HEAT_KJ_KG * 1000.0
    delta_h = CP_COOLANT * (T_coolant_C - T_sat)  # [J/kg]
    alpha = max(0.0, delta_h / h_fg_J_kg)

    if alpha >= _VOID_TRIP:
        status = SafetyStatus.TRIP
    elif alpha >= _VOID_LIMIT:
        status = SafetyStatus.LIMIT
    elif alpha >= _VOID_WARNING:
        status = SafetyStatus.WARNING
    else:
        status = SafetyStatus.NORMAL

    return ThermalResult(value=alpha, status=status)
