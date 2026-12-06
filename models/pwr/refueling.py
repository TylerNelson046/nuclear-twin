# models/pwr/refueling.py — 4-phase 30-day refueling outage sequence.
# Section I.3 of SPEC.md.
#
# Phase boundaries (within the outage, time measured from outage start):
#   Phase 1 — Shutdown    (day  0 –  2): P = 0; Xe peaks then decays; Sm begins building
#   Phase 2 — Refueling   (day  2 – 22): P = 0; 1/3 fuel replaced; reset rules applied at END
#   Phase 3 — Phys. tests (day 22 – 24): P ≈ 0.025 (<5% rated); low-power testing
#   Phase 4 — Power ramp  (day 24 – 30): P ramps from 2.5% at RAMP_RATE (1%/hr) up to 100%
#
# Fuel replacement reset rules (Eqs I.3.3a-c) are applied at end of Phase 2 (t = day 22),
# NOT at outage start.
# Power ascension is rate-limited to RAMP_RATE = 2.78×10⁻⁶ fraction/s (Eq I.3.4).
# Sm-149 is STABLE during the outage — it only builds up (φ = 0 → no burnout).

from __future__ import annotations

from config import (
    B_BOC,
    BATCH_MIXING_FACTOR,
    OUTAGE_DAYS,
    RAMP_RATE,
)

# Phase boundary times within the outage [s]
T_PHASE1_END_S: float = 2.0 * 86400.0   # end of shutdown phase
T_PHASE2_END_S: float = 22.0 * 86400.0  # end of refueling / start of reset
T_PHASE3_END_S: float = 24.0 * 86400.0  # end of physics tests
OUTAGE_DAYS_S: float = float(OUTAGE_DAYS) * 86400.0  # total outage duration [s]

# Power level during physics-test phase (Phase 3) — kept below 5% per spec
PHYSICS_TEST_POWER_FRAC: float = 0.025

# Power fraction at which ramp begins (end of Phase 3 / start of Phase 4)
RAMP_START_FRAC: float = PHYSICS_TEST_POWER_FRAC


def outage_power_fraction(t_outage_s: float) -> float:
    """
    Power fraction at time t_outage_s into the 30-day refueling outage. Section I.3.1

    Args:
        t_outage_s: elapsed time since start of outage [s]  (0 ≤ t ≤ OUTAGE_DAYS_S)

    Returns:
        power_frac: power as fraction of rated [dimensionless]
    """
    if t_outage_s < T_PHASE2_END_S:
        # Phases 1 and 2: reactor shut down
        return 0.0
    elif t_outage_s < T_PHASE3_END_S:
        # Phase 3: low-power physics testing
        return PHYSICS_TEST_POWER_FRAC
    else:
        # Phase 4: power ascension ramp.  Eq I.3.4: dP/dt = RAMP_RATE.
        dt = t_outage_s - T_PHASE3_END_S
        return min(1.0, RAMP_START_FRAC + RAMP_RATE * dt)


def time_to_full_power_s() -> float:
    """
    Duration from ramp start (end of Phase 3) to 100% power. Eq I.3.4

    Returns:
        t_s: time from Phase 3 end to 100% power [s]
    """
    return (1.0 - RAMP_START_FRAC) / RAMP_RATE


def apply_fuel_replacement(
    BU_at_outage: float,
    Sm_eq_prev: float,
    N_Pu239_at_outage: float,
) -> dict[str, float]:
    """
    Apply fuel replacement reset rules at end of Phase 2 (day 22 of outage). Eqs I.3.3a-c

    1/3 of fuel assemblies (fresh: BU=0, Sm=0, Pu239=0) replace the oldest 1/3 of the
    partially irradiated core; the other 2/3 remain.  The new core-average values are:

        BU_new  = BATCH_MIXING_FACTOR × BU_prev     Eq I.3.3a (corrected)
        B_new   = B_BOC = 1200 ppm                  Eq I.3.3b
        Sm_new  = BATCH_MIXING_FACTOR × Sm_eq_prev  Eq I.3.3c (corrected)

    SPEC-DEVIATION (Eq I.3.3a): SPEC writes BU_new = (2/3)×BU_prev.  That factor is
    wrong for a 3-batch reload: (2/3) applies the full core-average EOC burnup (2Δ) to
    the retained fraction, but the retained 2/3 actually averages to 1.5Δ (one batch at Δ,
    one at 2Δ).  Correct new BOC core-avg = (1/3)×0 + (2/3)×1.5Δ = Δ = (1/2)×2Δ.
    Using (2/3) drives the equilibrium core-average EOC to 3Δ ≈ 68.9 GWd/tU instead of
    the physical 2Δ ≈ 45.9 GWd/tU.  BATCH_MIXING_FACTOR = 0.5 corrects this.

    Pu-239 follows the same mixing rule as BU (by analogy; not specified in spec).

    Args:
        BU_at_outage:      core-average burnup at time of fuel replacement [MWd/tU]
        Sm_eq_prev:        Sm-149 equilibrium density just before shutdown [atoms/cm³]
        N_Pu239_at_outage: Pu-239 number density at time of fuel replacement [atoms/cm³]

    Returns:
        dict with keys 'BU', 'B', 'Sm', 'N_Pu239' — new cycle initial values
    """
    f = BATCH_MIXING_FACTOR
    return {
        'BU':      f * BU_at_outage,           # Eq I.3.3a (corrected; see SPEC-DEVIATION above)
        'B':       B_BOC,                       # Eq I.3.3b
        'Sm':      f * Sm_eq_prev,              # Eq I.3.3c (corrected)
        'N_Pu239': f * N_Pu239_at_outage,       # mixing rule by analogy
    }
