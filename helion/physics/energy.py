# helion/physics/energy.py — Engineering energy balance: Q_eng, P_avg, electrical power.
# Mirrors models/pwr/efficiency.py (Rankine / η_SG) at the Helion level.
# Timescale: DAILY/MONTHLY/YEARLY — diagnostic post-processing, not in ODE RHS.
# Spec refs: Eqs II.2.4a-c (Q_eng, P_elec); Eq II.2.5 (average electrical power).
#
# ── Two distinct gain metrics — do not conflate (see CLAUDE.md audit finding 7) ──
# This module computes the spec's IDEALIZED Q_eng (Eqs II.2.4b-c): it assumes the
# ENTIRE fusion power P_fus passes through the direct-energy-conversion (DEC) chain,
#   E_elec = P_fus·η_direct − P_heat.
# The pulse solver reports a separate, more conservative TRAJECTORY Q_wall
# (helion/modes/single_pulse._trajectory_kpis): there E_elec is integrated from the
# ODE and only the adiabatic-EXPANSION-phase work is run through DEC, not all of P_fus.
# Both agree exactly at η_direct = 0 (Q = −1); they diverge for η_direct > 0, where
# trajectory Q_wall < idealized Q_eng. Use this module for "best-case" engineering
# headroom; use the trajectory KPI for what the pulsed cycle actually recovers.

from __future__ import annotations

from helion.config import E_DHE3_J


def fusion_thermal_power(N_fus_per_pulse: float, r_pulse_hz: float) -> float:
    """
    Time-averaged D-He3 fusion thermal power. Eq II.2.4a

    P_fus = N_fus_per_pulse × E_DHe3 × R_pulse    [W]

    Args:
        N_fus_per_pulse: D-He3 fusion reactions per pulse [reactions]
        r_pulse_hz:      pulse repetition rate [Hz]

    Returns:
        P_fus_W: time-averaged fusion power [W]
    """
    return N_fus_per_pulse * E_DHE3_J * r_pulse_hz


def engineering_gain(
    P_fus_W: float,
    P_heat_W: float,
    eta_direct: float,
) -> float:
    """
    Idealized wall-plug engineering gain Q_eng. Eqs II.2.4b-c

    Q_eng = (P_fus × η_direct − P_heat) / P_heat
          = E_elec / E_heating     [from II.2.4b-c in power form]

    IDEALIZED metric: assumes all of P_fus is available to the DEC chain. The
    pulse solver's trajectory Q_wall is the conservative counterpart (expansion-phase
    DEC only) — see module header. The two coincide at η_direct = 0 (Q_eng = −1).

    ⚠ η_direct is ALWAYS user-supplied (Assumption A11). Never hardcode it.

    Args:
        P_fus_W:    D-He3 fusion power [W]
        P_heat_W:   auxiliary heating (recirculating) power [W]
        eta_direct: user-supplied direct energy conversion efficiency [dimensionless]

    Returns:
        Q_eng: engineering gain [dimensionless] (negative → net power consumer)
    """
    if P_heat_W <= 0.0:
        return float("nan")
    return (P_fus_W * eta_direct - P_heat_W) / P_heat_W


def electrical_power(
    P_fus_W: float,
    eta_direct: float,
    P_heat_W: float,
) -> float:
    """
    Net electrical power delivered to grid. Eqs II.2.4b, II.2.5

    P_elec = P_fus × η_direct − P_heat    [W]

    Positive → net power producer. Negative → net power consumer.

    ⚠ η_direct is ALWAYS user-supplied (Assumption A11). Never hardcode it.

    Args:
        P_fus_W:    total D-He3 fusion power [W]
        eta_direct: direct energy conversion efficiency [dimensionless] (user-supplied, A11)
        P_heat_W:   auxiliary heating power input (recirculated) [W]

    Returns:
        P_elec_W: net electrical power [W]
    """
    return P_fus_W * eta_direct - P_heat_W


def lifetime_power_summary(
    N_D: float,
    N_He3: float,
    T_burn_keV: float,
    r_pulse_hz: float,
    eta_direct: float,
    P_heat_W: float,
    pulse_width_s: float,
) -> dict[str, float]:
    """
    Complete single-point power balance summary for lifetime diagnostics. Eqs II.2.4–II.2.5

    Uses quasi-static burn conditions (no pulse ODE re-run) consistent with
    the long-scale timescale equations (see CLAUDE.md §5.2 DAILY+).

    Args:
        N_D:          plasma deuterium inventory [atoms]  (= 0.5 × n_ref × V_plasma)
        N_He3:        plasma He-3 inventory [atoms]       (= 0.5 × n_ref × V_plasma)
        T_burn_keV:   quasi-static burn temperature [keV]
        r_pulse_hz:   pulse repetition rate [Hz]
        eta_direct:   direct energy conversion efficiency [dimensionless] (user-supplied, A11)
        P_heat_W:     auxiliary heating power [W]
        pulse_width_s: active burn window per pulse [s]

    Returns:
        dict with keys: P_fus_W [W], P_elec_W [W], Q_eng [—],
                        N_fus_per_pulse [reactions], duty [—]
    """
    from helion.physics.fuel import fusions_per_pulse, pulse_duty_fraction

    N_fus_pp = fusions_per_pulse(N_D, N_He3, T_burn_keV, pulse_width_s)
    P_fus    = fusion_thermal_power(N_fus_pp, r_pulse_hz)
    P_elec   = electrical_power(P_fus, eta_direct, P_heat_W)
    Q_eng    = engineering_gain(P_fus, P_heat_W, eta_direct)
    duty     = pulse_duty_fraction(r_pulse_hz, pulse_width_s)

    return {
        "P_fus_W":         P_fus,
        "P_elec_W":        P_elec,
        "Q_eng":           Q_eng,
        "N_fus_per_pulse": N_fus_pp,
        "duty":            duty,
    }
