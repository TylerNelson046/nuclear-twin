"""
physics.py — Self-contained PWR steady-state physics calculator.

No UI. No charts. Only math and numpy.
Single entry point: run_pwr(inputs) -> outputs

Physics basis: nuclear_twin_spec_v2.md
  Reactivity balance:   SPEC I.1.1c, I.1.2, I.1.3, I.1.7
  Burnup excess:        calibrated to SPEC I.2.1, I.2.4 (B_BOC=1000 ppm default)
  Xenon/Iodine:         SPEC I.1.5 (equilibrium) + analytic post-shutdown transient
  Samarium/Pm:          SPEC I.1.6 (equilibrium) + analytic post-shutdown buildup
  Thermal hydraulics:   SPEC I.1.4
  Efficiency:           SPEC I.2.5a (η_Carnot × η_turbine × η_generator × η_SG)
  Decay heat:           ANS-5.1-2014 simplified (valid t > 10 s)
"""

import math
import numpy as np

# Unify the static panel with the ODE/config source of truth (single source of
# truth per CLAUDE.md §6): boron worth, boron reference, Sm equilibrium poison,
# and coolant inlet temperature all come from physics.constants — the same values
# config re-exports to models/pwr/kinetics.py and the reactivity bar chart.
# (Import the leaf module, not config, to avoid the config↔physics import cycle.)
try:
    from physics.constants import (
        boron_boc_ppm as _B_REF,
        boron_worth_pcm_per_ppm as _BORON_WORTH_PCM_PER_PPM,
        core_inlet_temp_C as _T_INLET,
        samarium_eq_poison_pcm as _SM_EQ_POISON_PCM,
    )
except ImportError:  # run as a bare script (`python physics/steady_state.py`)
    from constants import (
        boron_boc_ppm as _B_REF,
        boron_worth_pcm_per_ppm as _BORON_WORTH_PCM_PER_PPM,
        core_inlet_temp_C as _T_INLET,
        samarium_eq_poison_pcm as _SM_EQ_POISON_PCM,
    )


# ── Decay constants (SPEC I.1.5, I.1.6) ──────────────────────────────────────
_LAM_XE = 2.09e-5   # Xe-135 decay constant [s⁻¹]
_LAM_I  = 2.87e-5   # I-135 decay constant  [s⁻¹]
_LAM_PM = 3.626e-6  # Pm-149 decay constant [s⁻¹]  (t½ = 53.1 h)

# ── Post-shutdown Xe transient coefficients ───────────────────────────────────
# Analytic solution for Xe(t) after shutdown from full-power equilibrium:
#   Xe(t)/Xe_eq = _XE_C_PLUS * exp(-λ_Xe·t) - _XE_C_MINUS * exp(-λ_I·t)
#
# I_eq/Xe_eq at rated PWR flux (φ ≈ 3.2×10¹³ n/cm²/s):
#   R = γ_I·(λ_Xe + σ_Xe·φ) / [λ_I·(γ_I + γ_Xe)]
#     = 0.0639·(2.09e-5 + 8.32e-5) / [2.87e-5·0.06618] = 3.502
_XE_R      = 3.502
_XE_C_LAM  = _LAM_I / (_LAM_I - _LAM_XE)  # = 3.679
_XE_C_PLUS  = 1.0 + _XE_C_LAM * _XE_R     # = 13.886
_XE_C_MINUS = _XE_C_LAM * _XE_R            # = 12.886
# Peak Xe norm ≈ 1.97× at t ≈ 8.6 h → peak worth ≈ −4928 pcm

# ── Post-shutdown Sm buildup factor ──────────────────────────────────────────
# At shutdown, all Pm-149 converts to stable Sm-149 over ~2 weeks.
# Sm rises from −600 pcm (equilibrium) to −1150 pcm peak (SPEC I.1.6 note).
# Sm(t) = Sm_eq · [1 + _SM_EXTRA · (1 − exp(−λ_Pm·t))]
_SM_EXTRA = (1150.0 / 600.0) - 1.0   # = 0.9167

# ── Fuel excess reactivity calibration — pulled from config to share one formula ──
# config.RHO_EXCESS_BOC_PCM = 15200 pcm (offsets Xe+Sm+boron at BOC, 0-ppm reference).
# config.RHO_EXCESS_SWING_PCM = 12000 pcm (full-cycle boron letdown, 10 pcm/ppm × 1200 ppm).
# SPEC I.2.1, I.2.4.
try:
    from config import (
        RHO_EXCESS_BOC_PCM as _RHO_EXCESS_BOC,
        RHO_EXCESS_SWING_PCM as _RHO_EXCESS_SWING,
        BU_EOC as _BU_EOC,
        R_FC as _R_FC,
    )
except ImportError:  # bare-script fallback
    _RHO_EXCESS_BOC = 2500.0 + _SM_EQ_POISON_PCM + _BORON_WORTH_PCM_PER_PPM * _B_REF  # 15200
    _RHO_EXCESS_SWING = _BORON_WORTH_PCM_PER_PPM * _B_REF  # 12000
    _BU_EOC = 45000.0
    _R_FC = 1.182e-7  # physics-based fallback [°C/W]
_RHO_SM_EQ_PCM = -_SM_EQ_POISON_PCM  # equilibrium Sm worth [pcm] = -700


def run_pwr(inputs: dict) -> dict:
    """
    Compute PWR steady-state reactivity, thermal-hydraulics, and electrical output.

    Args:
        inputs: dict with keys:
            power_fraction        float     0.0–1.0
            control_rod_worth_pcm float     0 to −8000 pcm (negative = inserted)
            boron_ppm             float     0–2000 ppm
            coolant_flow_fraction float     0.0–1.0
            burnup_MWd_tU         float     0–45000 MWd/tU
            time_since_scram_s    float|None  None = running; seconds = post-scram

    Returns:
        dict with keys: k_eff, reactivity_pcm, xenon_pcm, samarium_pcm,
        boron_reactivity_pcm, rod_reactivity_pcm, core_outlet_temp_C,
        core_delta_T_C, fuel_temp_C, thermal_efficiency, electrical_power_MWe,
        decay_heat_fraction, status
    """
    power_fraction     = float(inputs["power_fraction"])
    rod_worth_pcm      = float(inputs["control_rod_worth_pcm"])
    boron_ppm          = float(inputs["boron_ppm"])
    flow_fraction      = float(inputs["coolant_flow_fraction"])
    burnup_MWd_tU      = float(inputs["burnup_MWd_tU"])
    time_since_scram_s = inputs["time_since_scram_s"]

    # ── 1. Reactivity balance ────────────────────────────────────────────────
    # Fuel excess reactivity: +15200 pcm at BOC → +3200 pcm at EOC. SPEC I.2.1
    rho_excess = _RHO_EXCESS_BOC - _RHO_EXCESS_SWING * (burnup_MWd_tU / _BU_EOC)

    # Soluble boron referenced to 0 ppm: rho = -10 pcm/ppm × B, always <= 0. SPEC I.1.7
    rho_boron = -_BORON_WORTH_PCM_PER_PPM * boron_ppm

    # Control rods: user-supplied; negative = inserted = absorbing. SPEC I.1.1c
    rho_rods = rod_worth_pcm

    if time_since_scram_s is None:
        # Equilibrium Xe-135 at current power. SPEC I.2.2
        # Worth scales linearly with power fraction (flux-driven equilibrium).
        rho_xenon = -2500.0 * power_fraction

        # Equilibrium Sm-149: −700 pcm (config, flux-independent). SPEC I.2.3 / I.1.6 note
        rho_samarium = _RHO_SM_EQ_PCM

    else:
        # Post-shutdown transients (assume prior full-power equilibrium)
        t = max(0.0, float(time_since_scram_s))

        # Analytic Xe transient: I-135 continues feeding Xe while burnout term drops.
        # Xe(t)/Xe_eq = C_plus·exp(−λ_Xe·t) − C_minus·exp(−λ_I·t). SPEC I.3.2
        xe_norm  = (_XE_C_PLUS  * math.exp(-_LAM_XE * t)
                    - _XE_C_MINUS * math.exp(-_LAM_I  * t))
        rho_xenon = -2500.0 * xe_norm

        # Sm builds as Pm-149 decays (t½ = 53.1 h): −600 → −1150 pcm over ~2 weeks.
        # SPEC I.3.2, I.1.6 note
        sm_factor    = 1.0 + _SM_EXTRA * (1.0 - math.exp(-_LAM_PM * t))
        rho_samarium = -600.0 * sm_factor

    rho_total_pcm = rho_excess + rho_boron + rho_rods + rho_xenon + rho_samarium

    # k_eff from point kinetics definition: ρ = (k−1)/k  →  k = 1/(1−ρ). SPEC I.1.1c
    rho_dk = rho_total_pcm / 1.0e5
    k_eff  = 1.0 / (1.0 - rho_dk)
    reactivity_pcm = (k_eff - 1.0) / k_eff * 1.0e5

    # ── 2. Thermal-hydraulics ─────────────────────────────────────────────────
    RATED_THERMAL_MW = 3400.0    # MWth
    RATED_FLOW_KG_S  = 17400.0   # kg/s
    CP_WATER_J_KGC   = 5500.0    # J/(kg·°C) at PWR primary conditions. SPEC I.1.4
    INLET_TEMP_C     = _T_INLET  # °C cold-leg temperature (config). SPEC I.1.4

    thermal_power_W  = power_fraction * RATED_THERMAL_MW * 1.0e6
    actual_flow_kg_s = flow_fraction * RATED_FLOW_KG_S

    core_delta_T  = (thermal_power_W / (actual_flow_kg_s * CP_WATER_J_KGC)
                     if actual_flow_kg_s > 0.0 else 0.0)
    outlet_temp_C = INLET_TEMP_C + core_delta_T

    # Fuel volume-average temperature from lumped thermal resistance [°C/W].
    # T_fuel = T_outlet + P·R_FC — consistent with the ODE thermal model (Eq I.1.4a-b).
    # At rated power: T_outlet ≈ 329°C, P·R_FC ≈ 402°C → T_fuel ≈ 731°C.
    fuel_temp_C = outlet_temp_C + thermal_power_W * _R_FC

    # ── 3. Electrical output ──────────────────────────────────────────────────
    # η = η_Carnot × η_turbine × η_generator × η_SG. SPEC I.2.5a
    # η_Carnot = 1 − T_cold/T_hot = 1 − 305/550 = 0.4455
    # η_turbine = 0.88, η_generator = 0.985, η_SG_initial = 0.82
    # Product at design point = 0.316 (verified against SPEC I.2.5a)
    #
    # Small correction for outlet temperature deviation from design (325.5 °C).
    # Flow-efficiency correction per SPEC I.2.5c: η_SG → η_SG × (ṁ/ṁ_rated)^0.3
    flow_sg_factor     = flow_fraction ** 0.3
    thermal_efficiency = (0.316
                          * (1.0 - 0.001 * (outlet_temp_C - 325.5))
                          * flow_sg_factor)
    electrical_power_MWe = power_fraction * RATED_THERMAL_MW * thermal_efficiency

    # ── 4. Decay heat (ANS-5.1-2014 simplified) ───────────────────────────────
    # P_decay/P₀ ≈ 0.066 × t^−0.2  (valid for t > 10 s after shutdown)
    if time_since_scram_s is not None:
        t = float(time_since_scram_s)
        decay_heat_fraction = 0.066 * (t ** -0.2) if t > 0.0 else 0.0
    else:
        decay_heat_fraction = 0.0

    # ── 5. Status ─────────────────────────────────────────────────────────────
    # Deep subcritical (k < 0.9) is physically SAFE (shutdown); not a TRIP.
    # TRIP is reserved for supercritical excursions and thermal limit violations.
    if k_eff > 1.005:
        status = "TRIP"
    elif k_eff > 1.002 or outlet_temp_C > 340.0 or core_delta_T > 50.0:
        status = "WARNING"
    else:
        status = "NORMAL"

    return {
        "k_eff":                  round(k_eff, 6),
        "reactivity_pcm":         round(reactivity_pcm, 2),
        "xenon_pcm":              round(rho_xenon, 2),
        "samarium_pcm":           round(rho_samarium, 2),
        "boron_reactivity_pcm":   round(rho_boron, 2),
        "rod_reactivity_pcm":     round(rho_rods, 2),
        "core_outlet_temp_C":     round(outlet_temp_C, 2),
        "core_delta_T_C":         round(core_delta_T, 2),
        "fuel_temp_C":            round(fuel_temp_C, 2),
        "thermal_efficiency":     round(thermal_efficiency, 5),
        "electrical_power_MWe":   round(electrical_power_MWe, 2),
        "decay_heat_fraction":    round(decay_heat_fraction, 6),
        "status":                 status,
    }


if __name__ == "__main__":
    result = run_pwr({
        "power_fraction": 1.0,
        "control_rod_worth_pcm": 0,
        "boron_ppm": 1000,
        "coolant_flow_fraction": 1.0,
        "burnup_MWd_tU": 0,
        "time_since_scram_s": None,
    })
    for k, v in result.items():
        print(f"{k}: {v}")
